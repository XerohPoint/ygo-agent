#!/usr/bin/env python3
"""Fine-tune one sealed Stage B network on what search chose. Run with the GPU environment's Python.

Rows come from distill.py collect: each is one decision the searching network faced, as it read it, with the option
search played. The loss is cross-entropy on that option, plus a term holding the value head to the value the original
network gave, so that this pilot changes the policy and leaves the value's meaning alone.

A fixed number of epochs; after each, the held-out layer is scored and the network is saved. The epoch kept is the one
with the highest held-out agreement with the target, the earliest on a tie.

--target control trains on the option the network itself would have played, with everything else the same. It shows what
this much fine-tuning does when the target holds nothing from search. Its kept epoch is given with --keep-epoch, the one
the search arm of the same network kept, so that the two arms differ in the target alone.

  distill_train.py --net 1702 --target search --train 0-8 --valid 9 --output DIR
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "tools/edison/learner")]
import decks as deck_registry  # noqa: E402
from actor import checkpoint_paths, load_checkpoint  # noqa: E402
import train as T  # noqa: E402  (row merging, minibatches and epoch order, as the league trainer has them)

OUT = Path(os.environ.get("EDISON_DISTILL_BUILD", "/home/mada/ygo-agent/build/edison-distill-2026-12-01"))
RUNS = Path(os.environ.get("EDISON_STAGE_B_BUILD", "/home/mada/ygo-agent/build/edison-stage-b-2026-11-12")) / "runs"
SETTINGS = {"learning_rate": 3e-4, "minibatch": 256, "epochs": 8, "value_coef": 0.5, "grad_norm": 0.5}


def layers_of(text):
    low, _, high = text.partition("-")
    return list(range(int(low), int(high or low) + 1))


def load(layers, net, rows_dir, target):
    """A network's rows from these layers. Only the games that network searched. label is the option trained on."""
    paths, reports = [], {}
    for layer in layers:
        here = rows_dir / f"layer-{layer:02d}"
        if not (here / "report.json").exists():
            raise SystemExit(f"layer {layer} is not collected")
        raw = (here / "report.json").read_bytes()
        reports[str(layer)] = hashlib.sha256(raw).hexdigest()
        parts = json.loads(raw)["parts"]
        if sorted(parts) != sorted(p.name for p in here.glob("part-*")):
            raise SystemExit(f"layer {layer}: the part files are not the ones its report lists")
        for name, sha in sorted(parts.items()):
            if hashlib.sha256((here / name).read_bytes()).hexdigest() != sha:
                raise SystemExit(f"layer {layer}: {name} is not the file its report lists")
            paths.append(here / name)
    data = T.load_rollouts([str(p) for p in paths])
    keep = np.nonzero(data["net"] == net)[0]
    if not len(keep):
        raise SystemExit(f"network {net} has no rows in layers {layers}")
    out = {"cards": data["cards"][keep]}
    sizes = data["sizes"][keep]
    starts = data["offsets"][keep]
    flat = np.repeat(starts - np.r_[0, np.cumsum(sizes)[:-1]], sizes) + np.arange(int(sizes.sum()))
    out["actions"] = data["actions"][flat]
    for key in data:
        if key not in ("cards", "actions", "offsets"):
            out[key] = data[key][keep]
    out["offsets"] = np.r_[0, np.cumsum(sizes)].astype(np.int64)
    n = len(keep)
    # What T.make_minibatch carries besides the observation: the value target, and a weight that is 1 for a real row.
    out["searched"] = out["chosen"].copy()
    out["chosen"] = out["searched"] if target == "search" else out["greedy"].copy()  # T.make_minibatch reads the label from "chosen"
    out["return"] = out["value"].astype(np.float32)
    out["weight"] = np.ones(n, dtype=np.float32)
    out["logp"] = np.zeros(n, dtype=np.float32)
    out["advantage"] = np.zeros(n, dtype=np.float32)
    return out, reports


def make_functions(model, optimizer, value_coef):
    import jax
    import jax.numpy as jnp
    import optax
    from net import segment_log_softmax

    def loss_fn(params, mb):
        logits, values = model.apply({"params": params}, mb)
        size = values.shape[0]
        logp = segment_log_softmax(logits, mb["segments"], size)[mb["chosen_flat"]]
        weight = mb["weight"] / jnp.maximum(mb["weight"].sum(), 1e-9)
        residual = values - mb["return"]
        cross = jnp.sum(weight * -logp)
        value = jnp.sum(weight * residual ** 2)
        return cross + value_coef * 0.5 * value, {"cross_entropy": cross, "value_mse": value}

    def step(params, opt_state, mb):
        (_, stats), grads = jax.value_and_grad(loss_fn, has_aux=True)(params, mb)
        updates, opt_state = optimizer.update(grads, opt_state, params)
        return optax.apply_updates(params, updates), opt_state, stats

    def forward(params, mb):
        logits, values = model.apply({"params": params}, mb)
        size = values.shape[0]
        return logits, segment_log_softmax(logits, mb["segments"], size)[mb["chosen_flat"]], values

    return jax.jit(step), jax.jit(forward)


def score(forward, params, data, minibatch, device):
    """How the network chooses on these rows: its top option against search's choice and against the original network's."""
    import jax
    n = len(data["chosen"])
    top = np.zeros(n, dtype=np.int64)
    logp = np.zeros(n)
    values = np.zeros(n)
    order = np.argsort(data["n_rows"], kind="stable")  # like sizes together, so few shapes compile
    for at in range(0, n, minibatch):
        selection = order[at:at + minibatch]
        mb = T.make_minibatch(data, selection, minibatch)
        logits, lp, v = forward(params, jax.device_put(mb, device))
        logits = np.asarray(logits)
        sizes = data["sizes"][selection]
        starts = np.r_[0, np.cumsum(sizes)[:-1]]
        for i, row in enumerate(selection):
            top[row] = int(np.argmax(logits[starts[i]:starts[i] + sizes[i]]))
        logp[selection] = np.asarray(lp)[:len(selection)]
        values[selection] = np.asarray(v)[:len(selection)]
    departed = data["searched"] != data["greedy"]
    return {"rows": n, "departures": int(departed.sum()),
            "agrees_with_the_target": round(float((top == data["chosen"]).mean()), 4),
            "agrees_with_search": round(float((top == data["searched"]).mean()), 4),
            "agrees_with_search_where_it_departed": round(float((top[departed] == data["searched"][departed]).mean()), 4),
            "agrees_with_search_where_it_stayed": round(float((top[~departed] == data["searched"][~departed]).mean()), 4),
            "plays_the_original_choice_where_search_departed": round(float((top[departed] == data["greedy"][departed]).mean()), 4),
            "cross_entropy": round(float(-logp.mean()), 4),
            "value_mse_against_the_original": round(float(((values - data["value"]) ** 2).mean()), 8)}


def save(stem, params, meta, extra):
    import flax
    import jax
    raw = flax.serialization.msgpack_serialize(jax.tree_util.tree_map(np.asarray, jax.device_get(params)))
    sha = hashlib.sha256(raw).hexdigest()
    params_path, meta_path = checkpoint_paths(stem)
    params_path.write_bytes(raw)
    meta_path.write_text(json.dumps({**meta, "params_sha256": sha, **extra}, indent=1) + "\n")
    return sha


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--net", type=int, required=True)
    parser.add_argument("--target", choices=("search", "control"), default="search")
    parser.add_argument("--train", default="0-8")
    parser.add_argument("--valid", default="9")
    parser.add_argument("--rows", type=Path, default=OUT / "rows")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="gpu", choices=("gpu", "cpu"))
    parser.add_argument("--epochs", type=int, default=SETTINGS["epochs"])
    parser.add_argument("--keep-epoch", type=int, help="keep this epoch whatever the held-out layer says")
    args = parser.parse_args()
    if (args.target == "control") != bool(args.keep_epoch) or not 0 <= (args.keep_epoch or 0) <= args.epochs:
        raise SystemExit("the control arm, and only it, is told which epoch to keep")
    if args.device == "cpu":
        os.environ["JAX_PLATFORMS"] = "cpu"
    else:
        # Without the flag, repeated GPU runs differ from the first update. The desktop shares this card's memory.
        os.environ.setdefault("XLA_FLAGS", "--xla_gpu_exclude_nondeterministic_ops=true")
        os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import jax
    import optax
    from net import EdisonNet
    settings = {**SETTINGS, "epochs": args.epochs}
    stem = RUNS / f"main-{args.net}/checkpoint-2560"
    config, params, meta, source_sha = load_checkpoint(str(stem))
    (train, train_rows), (valid, valid_rows) = load(layers_of(args.train), args.net, args.rows, args.target), load(layers_of(args.valid), args.net, args.rows, args.target)
    if set(layers_of(args.train)) & set(layers_of(args.valid)):
        raise SystemExit("the held-out layers are also training layers")
    device = jax.devices(args.device)[0]
    model = EdisonNet(config)
    optimizer = optax.chain(optax.clip_by_global_norm(settings["grad_norm"]), optax.adam(settings["learning_rate"], eps=1e-8))
    step, forward = make_functions(model, optimizer, settings["value_coef"])
    params = jax.device_put(jax.tree_util.tree_map(lambda x: jax.numpy.asarray(x), params), device)
    opt_state = optimizer.init(params)
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise SystemExit("refusing to overwrite: use a fresh --output")
    history = [{"epoch": 0, "train": score(forward, params, train, settings["minibatch"], device), "valid": score(forward, params, valid, settings["minibatch"], device)}]
    print(json.dumps(history[0]), flush=True)
    # The original network must reproduce its own recorded choice and value from the stored rows, or the rows are not what
    # it read. The value is the sharp check: it reads the whole observation and must match exactly. The recorded choice
    # skips options the repeat guard forbade, which a row does not show, so some disagreement is expected where search
    # stayed: about 2% over a layer, up to 5% in a sample of a hundred rows.
    for name in ("train", "valid"):
        start = history[0][name]
        good = (start["departures"] > 0 and start["plays_the_original_choice_where_search_departed"] >= 0.97
                and start["agrees_with_search_where_it_stayed"] >= 0.90 and start["value_mse_against_the_original"] <= 1e-6)
        if not good:
            raise SystemExit(f"the original network does not reproduce its recorded choices and values from the {name} rows")
    rng = np.random.default_rng([args.net, 0xD157])
    shas = {}
    for epoch in range(1, settings["epochs"] + 1):
        sums, batches = {}, 0
        for selection in T.order_epoch(train["n_rows"], settings["minibatch"], rng, True):
            params, opt_state, stats = step(params, opt_state, jax.device_put(T.make_minibatch(train, selection, settings["minibatch"]), device))
            for key, value in stats.items():
                sums[key] = sums.get(key, 0.0) + float(value)
            batches += 1
        record = {"epoch": epoch, "updates": batches, "loss": {k: round(v / batches, 4) for k, v in sums.items()},
                  "train": score(forward, params, train, settings["minibatch"], device), "valid": score(forward, params, valid, settings["minibatch"], device)}
        if not all(np.isfinite(v) for v in record["loss"].values()):
            raise SystemExit("non-finite loss")
        shas[epoch] = save(args.output / f"epoch-{epoch:02d}", params, meta, {"distilled_from": source_sha, "target": args.target, "epoch": epoch})
        record["params_sha256"] = shas[epoch]
        history.append(record)
        print(json.dumps(record), flush=True)
    best = history[args.keep_epoch] if args.keep_epoch else max(history[1:], key=lambda r: (r["valid"]["agrees_with_the_target"], -r["epoch"]))
    for suffix in (".msgpack", ".json"):
        (args.output / f"kept{suffix}").write_bytes((args.output / f"epoch-{best['epoch']:02d}{suffix}").read_bytes())
    summary = {"net": args.net, "target": args.target, "source": str(stem), "source_params_sha256": source_sha, "settings": settings, "train_layers": layers_of(args.train),
               "valid_layers": layers_of(args.valid), "rows": {**train_rows, **valid_rows}, "kept_epoch": best["epoch"],
               "kept_epoch_was_given": bool(args.keep_epoch), "kept_params_sha256": best["params_sha256"],
               "codes_sha256": deck_registry.load_codes()[0], "history": history}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({"kept_epoch": best["epoch"], "valid": best["valid"]}))


if __name__ == "__main__":
    main()
