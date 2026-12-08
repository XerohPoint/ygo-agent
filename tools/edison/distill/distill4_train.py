#!/usr/bin/env python3
"""After the loop pilot: one round's training with two things the pilot's recipe leaves out.

The pilot (docs/edison-distill3.md) trained each round on its own two layers of labels and held the value head to the
network's own value. This trainer is distill2_train.py's lead target with two additions:

  --kept DIR:NET:LAYERS   rows of earlier rounds, searched for an ancestor of the network trained, trained on together
                          with its own. Their target is the trained network's present distribution raised by the leads
                          the ancestor's search found, as for its own rows. May be given more than once
  --value search          the value head is trained toward the search's estimate of the network's own choice (the mean
                          of its rollouts, "base" in the rows), in place of being held to the network's own value.
                          Where the search compared nothing it recorded no estimate, and the head is held as before

With neither it is the pilot's training, update for update: run on a pilot round's rows it gives back that round's
network (tested on round 7). Rows of its own (--own) must be the ones the starting network was searched for: the
network has to give back the values they record.

    .venv-gpu/bin/python tools/edison/distill/distill4_train.py --net 1702 --start <round 7>/kept \\
        --own <rows>:441702:80,85 --kept <pilot rows>:431702:70,75 --output <dir>
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill2_train as T2  # noqa: E402  (the lead target, the measures and the learner's minibatch)

DT, T = T2.DT, T2.T


def source(text):
    """"DIR:NET:LAYERS" as (directory, the network the rows name, layers)."""
    where, net, layers = text.rsplit(":", 2)
    return Path(where), int(net), T2.layers_of(layers)


def merge(parts):
    """Several sets of rows as one, in the order given."""
    if len(parts) == 1:
        return parts[0]
    width = max(p["cards"].shape[1] for p in parts)
    out = {}
    for key in parts[0]:
        if key == "offsets":
            continue
        if key == "cards":
            cards = np.zeros((sum(len(p["sizes"]) for p in parts), width, parts[0]["cards"].shape[2]), dtype=parts[0]["cards"].dtype)
            at = 0
            for p in parts:
                cards[at:at + len(p["sizes"]), :p["cards"].shape[1]] = p["cards"]
                at += len(p["sizes"])
            out[key] = cards
        else:
            out[key] = np.concatenate([p[key] for p in parts])
    out["offsets"] = np.r_[0, np.cumsum(out["sizes"])].astype(np.int64)
    return out


def estimated(data):
    """Where the search recorded an estimate of the network's own choice. It did not where it compared nothing."""
    return data["deals"][data["offsets"][:-1] + data["greedy"]] > 0


def value_fit(values, data, rows=slice(None)):
    """The value head against the search's estimate of the network's own choice, both from -1 to 1, where there is one."""
    known = estimated(data)[rows]
    v, base = np.asarray(values, dtype=np.float64)[rows][known], data["base"].astype(np.float64)[rows][known]
    return {"value_mse_against_the_search": round(float(((v - base) ** 2).mean()), 5), "value_correlation_with_the_search": round(float(np.corrcoef(v, base)[0, 1]), 4),
            "value_above_the_search": round(float((v - base).mean()), 4), "decisions_with_an_estimate": int(known.sum())}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--net", type=int, required=True)
    parser.add_argument("--start", type=Path, required=True, help="the checkpoint to train from")
    parser.add_argument("--own", required=True, help="DIR:NET:LAYERS, the rows searched for the starting network")
    parser.add_argument("--kept", action="append", default=[], help="DIR:NET:LAYERS, rows searched for an ancestor")
    parser.add_argument("--probe", action="append", default=[], help="DIR:NET:LAYERS, rows only measured: the value head against the search's estimate")
    parser.add_argument("--value", choices=("own", "search"), default="own")
    parser.add_argument("--beta", type=float, default=30.0)
    parser.add_argument("--true-spread", type=float, default=0.16)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="gpu")
    args = parser.parse_args()
    if args.device == "cpu":
        os.environ["JAX_PLATFORMS"] = "cpu"
    else:
        os.environ.setdefault("XLA_FLAGS", "--xla_gpu_exclude_nondeterministic_ops=true")
        os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import jax
    import jax.numpy as jnp
    import optax
    from net import EdisonNet, segment_log_softmax
    import distill2_rows as R2

    config, params, meta, source_sha = DT.load_checkpoint(str(args.start))
    parts, rows_used, counts = [], {}, []
    for text in [args.own, *args.kept]:
        where, net, layers = source(text)
        data, report = R2.load_layers(layers, net, where)
        if not len(data["sizes"]):
            raise SystemExit(f"no rows of network {net} in {text}")
        parts.append(data)
        counts.append(len(data["sizes"]))
        rows_used.update({f"{where}:{layer}": sha for layer, sha in report.items()})
    train = merge(parts)
    own = slice(0, counts[0])
    probes = {}
    for text in args.probe:
        where, net, layers = source(text)
        probes[text], _ = R2.load_layers(layers, net, where)

    device = jax.devices(args.device)[0]
    model = EdisonNet(config)
    optimizer = optax.chain(optax.clip_by_global_norm(T2.GRAD_NORM), optax.adam(args.learning_rate, eps=1e-8))

    def loss_fn(params, mb):  # distill2_train.py's, term for term
        logits, values = model.apply({"params": params}, mb)
        size = values.shape[0]
        logp = segment_log_softmax(logits, mb["segments"], size)
        cross = jax.ops.segment_sum(jnp.where(mb["target"] > 0, -mb["target"] * logp, 0.0), mb["segments"], num_segments=size + 1)[:size]
        weight = mb["weight"] / jnp.maximum(mb["weight"].sum(), 1e-9)
        value = jnp.sum(weight * (values - mb["return"]) ** 2)
        cross = jnp.sum(weight * cross)
        return cross + T2.VALUE_COEF * 0.5 * value, {"cross_entropy": cross, "value_mse": value}

    @jax.jit
    def step(params, opt_state, mb):
        (_, stats), grads = jax.value_and_grad(loss_fn, has_aux=True)(params, mb)
        updates, opt_state = optimizer.update(grads, opt_state, params)
        norm = optax.global_norm(grads)  # reported only: how often the clip, which the two loss terms share, is at work
        return optax.apply_updates(params, updates), opt_state, {**stats, "gradient_norm": norm, "steps_clipped": (norm > T2.GRAD_NORM).astype(jnp.float32)}

    forward = jax.jit(lambda params, mb: model.apply({"params": params}, mb))
    params = jax.device_put(jax.tree_util.tree_map(jnp.asarray, params), device)
    opt_state = optimizer.init(params)
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise SystemExit("refusing to overwrite: use a fresh --output")

    start, values = T2.read(forward, params, train, device)
    # The starting network must give back the value its own rows record, or they are not what it read.
    if float(((values[own] - train["value"][own]) ** 2).mean()) > 1e-6:
        raise SystemExit("the starting network does not reproduce the values its own rows record")
    held = train["value"].astype(np.float32)  # its own rows: the value it recorded, as distill2_train.py holds it
    held[counts[0]:] = values[counts[0]:]     # an ancestor's rows: the starting network's own value there
    # Toward the search's estimate where it recorded one; elsewhere held as before.
    train["return"] = np.where(estimated(train), train["base"], held).astype(np.float32) if args.value == "search" else held
    train["target"], train["weight"], shift = T2.lead_targets(train, start, args.beta, args.true_spread)

    def measured(now_params):
        probs, v = T2.read(forward, now_params, train, device)
        out = {"train": {**T2.measure(probs, v, train, start), **value_fit(v, train), "own_rows": value_fit(v, train, own)}}
        for name, data in probes.items():
            out[f"probe {name}"] = {"rows": len(data["sizes"]), **value_fit(T2.read(forward, now_params, data, device)[1], data)}
        return out

    history = [{"epoch": 0, **measured(params)}]
    history[0]["train"]["decisions_shifted_toward_search"] = int(shift.sum())
    print(json.dumps(history[0]), flush=True)

    rng = np.random.default_rng([args.net, 0xD158] + ([args.seed] if args.seed else []))
    for epoch in range(1, args.epochs + 1):
        sums, batches = {}, 0
        for selection in T.order_epoch(train["n_rows"], T2.MINIBATCH, rng, True):
            params, opt_state, stats = step(params, opt_state, jax.device_put(T2.minibatch(train, selection), device))
            for key, value in stats.items():
                sums[key] = sums.get(key, 0.0) + float(value)
            batches += 1
        record = {"epoch": epoch, "updates": batches, "loss": {k: round(v / batches, 5) for k, v in sums.items()}}
        if not all(np.isfinite(v) for v in record["loss"].values()):
            raise SystemExit("non-finite loss")
        if epoch == args.epochs:
            record.update(measured(params))
        history.append(record)
        print(json.dumps(record), flush=True)
    settings = {"source": "second", "target": "lead", "beta": args.beta, "true_spread": args.true_spread, "learning_rate": args.learning_rate, "epochs": args.epochs,
                "value": args.value, "own": args.own, "kept": args.kept}
    kept = DT.save(args.output / "kept", params, meta, {"distilled_from": source_sha, "settings": settings})
    summary = {"net": args.net, "source": str(args.start), "source_params_sha256": source_sha,
               "settings": {**settings, "minibatch": T2.MINIBATCH, "value_coef": T2.VALUE_COEF, "grad_norm": T2.GRAD_NORM}, "rows": rows_used,
               "rows_own_and_kept": counts, "seed": args.seed, "kept_params_sha256": kept, "history": history}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
