#!/usr/bin/env python3
"""Second attempt at search distillation: fine-tune one sealed network toward a target distribution over its options.

The first attempt trained on one option a decision, the one search played, and moved the network as often where
search had stayed as where it had departed (docs/edison-distill.md). Here the target at a decision is a distribution:

  --stay anchor   where search stayed, the sealed network's own distribution, so that nothing pulls on those decisions
  --stay onehot   where search stayed, all weight on the network's choice, as in the first attempt
  --shift move    where search departed, the sealed distribution with --strength of its choice's weight moved to search's
  --shift onehot  where search departed, all weight on search's option, as in the first attempt
  --clear Z       search counts as having departed only where its estimated gain exceeds Z of its own errors.
                  Search itself departs above 1. Without --clear every recorded departure counts
  --shift-weight  how much a departure weighs in the loss against a decision where search stayed
  --grow-layers N add N attention layers after the sealed network's own. Each starts as the identity (its two output
                  maps are zero), so the grown network begins as the sealed one, choice for choice and value for value

With --source second the rows are the second attempt's, which carry every option the search compared, and --target lead
trains on all of them at once: the target is the sealed distribution with each compared option's log weight raised by
--beta times its lead over the network's choice. A lead is first shrunk toward zero by how uncertain it is, as
spread^2 / (spread^2 + error^2), where --true-spread is how much true leads vary (0.16 where it was measured, on
positions searched twice). Each held-out layer is then also scored by the mean lead of the option the network plays,
which no game has to be played for (distill2_rows.py).

The value head is held to the sealed network's value, as before. The network after the last epoch is kept: nothing is
chosen on the held-out layer, which is only reported.

    .venv-gpu/bin/python tools/edison/distill/distill2_train.py --net 1702 --rows <build>/rows --output <dir>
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
import distill_train as DT  # noqa: E402  (rows, checkpoints and the learner's minibatch)

T = DT.T
VALUE_COEF, GRAD_NORM, MINIBATCH = 0.5, 0.5, 256
LOW = (0.0, 0.0, 0.0128, 0.0140)  # by the number of other options compared: none, one, two, three


def flat_index(data, selection):
    """Where the options of these decisions sit in the flat arrays, in the order T.make_minibatch lays them out."""
    sizes = data["sizes"][selection]
    return np.repeat(data["offsets"][selection] - np.r_[0, np.cumsum(sizes)[:-1]], sizes) + np.arange(int(sizes.sum()))


def minibatch(data, selection):
    mb = T.make_minibatch(data, selection, MINIBATCH)
    index = flat_index(data, selection)
    target = np.zeros(len(mb["segments"]), dtype=np.float32)
    target[:len(index)] = data["target"][index]
    mb["target"] = target
    return mb


def read(forward, params, data, device):
    """The network's distribution over each decision's options, flat, and its values."""
    import jax
    n = len(data["sizes"])
    probs = np.zeros(int(data["offsets"][-1]), dtype=np.float64)
    values = np.zeros(n)
    order = np.argsort(data["n_rows"], kind="stable")  # like sizes together, so few shapes compile
    for at in range(0, n, MINIBATCH):
        selection = order[at:at + MINIBATCH]
        logits, v = forward(params, jax.device_put(T.make_minibatch(data, selection, MINIBATCH), device))
        index = flat_index(data, selection)
        logits = np.asarray(logits, dtype=np.float64)[:len(index)]
        segment = np.repeat(np.arange(len(selection)), data["sizes"][selection])
        top = np.full(len(selection), -np.inf)
        np.maximum.at(top, segment, logits)
        weight = np.exp(logits - top[segment])
        total = np.zeros(len(selection))
        np.add.at(total, segment, weight)
        probs[index] = weight / total[segment]
        values[selection] = np.asarray(v)[:len(selection)]
    return probs, values


def layers_of(text):
    """"0-3,5-8" is layers 0, 1, 2, 3, 5, 6, 7 and 8."""
    return [layer for piece in text.split(",") for layer in DT.layers_of(piece)]


def lead_targets(data, sealed, beta, spread):
    start, sizes = data["offsets"][:-1], data["sizes"]
    compared = data["deals"] > 0
    shrink = spread ** 2 / (spread ** 2 + data["lead_error"].astype(np.float64) ** 2) if spread > 0 else 1.0
    logit = np.log(np.maximum(sealed, 1e-30)) + beta * np.where(compared, shrink * data["lead"], 0.0)
    weight = np.exp(logit - np.repeat(np.maximum.reduceat(logit, start), sizes))
    target = weight / np.repeat(np.add.reduceat(weight, start), sizes)
    return target.astype(np.float32), np.ones(len(sizes), dtype=np.float32), data["searched"] != data["greedy"]


def departures(data, clear):
    departed = data["searched"] != data["greedy"]
    return departed if clear is None else departed & (data["gain"] > clear * data["gain_error"])


def targets(data, sealed, args):
    """The target distribution, flat, and each decision's weight."""
    if args.target == "lead":
        return lead_targets(data, sealed, args.beta, args.true_spread)
    start = data["offsets"][:-1]
    greedy, searched = start + data["greedy"], start + data["searched"]
    shift = departures(data, args.clear)
    if args.stay == "anchor":
        target = sealed.copy()
    else:
        target = np.zeros_like(sealed)
        target[greedy] = 1.0
    rows = np.nonzero(shift)[0]
    if args.shift == "onehot":
        for row in rows:
            target[data["offsets"][row]:data["offsets"][row + 1]] = 0.0
        target[searched[rows]] = 1.0
    else:
        moved = args.strength * target[greedy[rows]]
        target[greedy[rows]] -= moved
        target[searched[rows]] += moved
    sums = np.add.reduceat(target, start)
    if not np.allclose(sums, 1.0, atol=1e-6) or target.min() < 0:
        raise SystemExit("a target is not a distribution")
    weight = np.where(shift, args.shift_weight, 1.0).astype(np.float32)
    return target.astype(np.float32), weight, shift


def tops(probs, data):
    """Each decision's most likely option."""
    start = data["offsets"][:-1]
    best = np.maximum.reduceat(probs, start)
    hits = np.nonzero(probs == np.repeat(best, data["sizes"]))[0]
    rows = np.searchsorted(data["offsets"], hits, side="right") - 1
    first = np.unique(rows, return_index=True)[1]
    return hits[first] - start


def measure(probs, values, data, sealed):
    """What the network now does on these decisions, against the sealed network and against search."""
    start = data["offsets"][:-1]
    top = tops(probs, data)
    departed = data["searched"] != data["greedy"]
    clear = departed & (data["gain"] > 2 * data["gain_error"])
    faint = departed & ~clear
    stayed = ~departed
    kl = np.add.reduceat(np.where(sealed > 0, sealed * (np.log(np.maximum(sealed, 1e-300)) - np.log(np.maximum(probs, 1e-300))), 0.0), start)
    share = lambda mask, hit: round(float(hit[mask].mean()), 4) if mask.any() else None  # noqa: E731
    scored = {}
    if "lead" in data:  # the second attempt's rows: what the options played gain over the sealed network's, by the search's estimate
        played = start + top
        moved, known = top != data["greedy"], data["deals"][played] > 0
        lead = np.where(moved & known, data["lead"][played], 0.0)
        # The search's last 16 deals go to the network's choice and the one other option that led after the first
        # round (8 deals each of four options, 10 each of three), so an option's recorded lead runs low on average:
        # a lucky start is diluted and an unlucky one is kept whole. LOW is that shortfall for an option taken at
        # random, by how many others were compared, measured on the positions searched twice (docs/edison-distill2.md).
        # An option that nearly always leads has almost none, so for a network that picks good options the true figure
        # lies between the recorded mean and the one with LOW added.
        others = (np.add.reduceat(data["deals"] > 0, start) - (data["deals"][start + data["greedy"]] > 0)).clip(0, 3)
        fair = lead + np.where(moved & known, np.asarray(LOW)[others], 0.0)
        scored = {"mean_lead_a_decision": round(float(lead.mean()), 5), "its_error": round(float(lead.std(ddof=1) / np.sqrt(len(lead))), 5),
                  "mean_lead_a_decision_less_the_searchs_shortfall": round(float(fair.mean()), 5),
                  "leaves_the_sealed_choice": round(float(moved.mean()), 4), "of_those_to_an_option_not_compared": round(float((moved & ~known).sum() / max(1, moved.sum())), 4)}
    if "target" in data:  # how far the network is from what it is trained toward, where the target names another option and overall
        away = np.add.reduceat(np.where(data["target"] > 0, data["target"] * (np.log(np.maximum(data["target"], 1e-300)) - np.log(np.maximum(probs, 1e-300))), 0.0), start)
        elsewhere = tops(data["target"].astype(np.float64), data) != data["greedy"]
        scored.update(divergence_from_the_target=round(float(away.mean()), 5), target_names_another_option=round(float(elsewhere.mean()), 4),
                      divergence_from_the_target_there=round(float(away[elsewhere].mean()), 5) if elsewhere.any() else None,
                      plays_the_targets_option_there=share(elsewhere, top == tops(data["target"].astype(np.float64), data)))
    return {**scored, "rows": len(top), "departures": int(departed.sum()), "departures_with_gain_above_twice_its_error": int(clear.sum()),
            "leaves_the_sealed_choice_where_search_stayed": share(stayed, top != data["greedy"]),
            "leaves_the_sealed_choice_where_search_departed": share(departed, top != data["greedy"]),
            "plays_searchs_option_where_its_gain_was_above_twice_its_error": share(clear, top == data["searched"]),
            "plays_searchs_option_at_the_other_departures": share(faint, top == data["searched"]),
            "weight_on_searchs_option_where_it_departed": round(float(probs[start + data["searched"]][departed].mean()), 4),
            "divergence_from_the_sealed_network_where_search_stayed": round(float(kl[stayed].mean()), 5),
            "value_mse_against_the_original": round(float(((values - data["value"]) ** 2).mean()), 8)}


def grow(config, params, extra, seed):
    """The same network with extra attention layers that pass their input through unchanged."""
    import dataclasses
    import jax
    import flax
    from net import EdisonNet, dummy_batch
    wide = dataclasses.replace(config, layers=config.layers + extra)
    fresh = flax.core.unfreeze(EdisonNet(wide).init(jax.random.PRNGKey(seed), dummy_batch(wide))["params"])
    old = flax.core.unfreeze(params)
    encoder = "Encoder_0"
    for name, value in old.items():
        if name != encoder:
            fresh[name] = value
    for name, value in old[encoder].items():
        fresh[encoder][name] = value
    for layer in range(config.layers, wide.layers):
        block = fresh[encoder][f"Block_{layer}"]
        block["Attention_0"]["Dense_1"]["kernel"] = np.zeros_like(block["Attention_0"]["Dense_1"]["kernel"])
        block["Dense_1"] = {key: np.zeros_like(value) for key, value in block["Dense_1"].items()}
    return wide, fresh


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--net", type=int, required=True)
    parser.add_argument("--rows", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("first", "second"), default="first", help="the first attempt's rows, under --rows, or the second's")
    parser.add_argument("--train", default="0-8")
    parser.add_argument("--valid", default="9", help="held-out layers. With --source second each is measured apart")
    parser.add_argument("--target", choices=("shift", "lead"), default="shift")
    parser.add_argument("--beta", type=float, default=10.0)
    parser.add_argument("--true-spread", type=float, default=0.16)
    parser.add_argument("--stay", choices=("anchor", "onehot"), default="anchor")
    parser.add_argument("--shift", choices=("move", "onehot"), default="move")
    parser.add_argument("--strength", type=float, default=1.0)
    parser.add_argument("--clear", type=float)
    parser.add_argument("--shift-weight", type=float, default=1.0)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--grow-layers", type=int, default=0)
    parser.add_argument("--start", type=Path, help="the checkpoint to train from, in place of the sealed network: a second round. It is then what the measures call the sealed network")
    parser.add_argument("--second-rows", type=Path, help="with --source second, the rows' directory, in place of the second attempt's own")
    parser.add_argument("--row-net", type=int, help="the network the rows were searched for, as the rows name it, in place of --net")
    parser.add_argument("--another-networks-rows", action="store_true", help="the rows were searched for another network than the one trained: its recorded values are not checked")
    parser.add_argument("--seed", type=int, default=0, help="another order of the training rows: a second run of the same training")
    parser.add_argument("--measure-train", action="store_true", help="measure the training rows after every epoch, not only the last")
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

    held = [] if args.valid == "none" else layers_of(args.valid)
    if set(layers_of(args.train)) & set(held):
        raise SystemExit("the held-out layers are also training layers")
    if (args.target == "lead") > (args.source == "second"):
        raise SystemExit("only the second attempt's rows carry leads")
    stem = args.start or DT.RUNS / f"main-{args.net}/checkpoint-2560"
    config, params, meta, source_sha = DT.load_checkpoint(str(stem))
    if args.source == "second":
        import distill2_rows as R2
        row_net = args.row_net or args.net
        train, rows_used = R2.load_layers(layers_of(args.train), row_net, args.second_rows)
        if not len(train["sizes"]):
            raise SystemExit(f"no rows of network {row_net} in those layers")
        sets = {"train": train}
        for layer in held:
            sets[f"valid-{layer:02d}"], report = R2.load_layers([layer], row_net, args.second_rows)
            rows_used.update(report)
    else:
        (train, rows_used), (valid, valid_rows) = (DT.load(layers_of(text), args.net, args.rows, "search") for text in (args.train, args.valid))
        rows_used.update(valid_rows)
        sets = {"train": train, "valid": valid}
    if args.grow_layers:
        config, params = grow(config, params, args.grow_layers, args.net)
        meta = {**meta, "config": config.dict()}
    device = jax.devices(args.device)[0]
    model = EdisonNet(config)
    optimizer = optax.chain(optax.clip_by_global_norm(GRAD_NORM), optax.adam(args.learning_rate, eps=1e-8))

    def loss_fn(params, mb):
        logits, values = model.apply({"params": params}, mb)
        size = values.shape[0]
        logp = segment_log_softmax(logits, mb["segments"], size)
        cross = jax.ops.segment_sum(jnp.where(mb["target"] > 0, -mb["target"] * logp, 0.0), mb["segments"], num_segments=size + 1)[:size]
        weight = mb["weight"] / jnp.maximum(mb["weight"].sum(), 1e-9)
        value = jnp.sum(weight * (values - mb["return"]) ** 2)
        cross = jnp.sum(weight * cross)
        return cross + VALUE_COEF * 0.5 * value, {"cross_entropy": cross, "value_mse": value}

    @jax.jit
    def step(params, opt_state, mb):
        (_, stats), grads = jax.value_and_grad(loss_fn, has_aux=True)(params, mb)
        updates, opt_state = optimizer.update(grads, opt_state, params)
        return optax.apply_updates(params, updates), opt_state, stats

    forward = jax.jit(lambda params, mb: model.apply({"params": params}, mb))
    params = jax.device_put(jax.tree_util.tree_map(jnp.asarray, params), device)
    opt_state = optimizer.init(params)
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise SystemExit("refusing to overwrite: use a fresh --output")

    sealed = {}
    history = [{"epoch": 0}]
    for name, data in sets.items():
        sealed[name], values = read(forward, params, data, device)
        if args.another_networks_rows:  # hold the value head to the starting network's own value, not to the searched network's
            data["return"] = values.astype(np.float32)
        data["target"], data["weight"], shift = targets(data, sealed[name], args)
        history[0][name] = measure(sealed[name], values, data, sealed[name])
        # The sealed network must give back the value it recorded, or these rows are not what it read.
        if (history[0][name]["value_mse_against_the_original"] > 1e-6 and not args.another_networks_rows) or not history[0][name]["departures"]:
            raise SystemExit(f"the sealed network does not reproduce its recorded values from the {name} rows")
        history[0][name]["decisions_shifted_toward_search"] = int(shift.sum())
    print(json.dumps(history[0]), flush=True)

    rng = np.random.default_rng([args.net, 0xD158] + ([args.seed] if args.seed else []))
    for epoch in range(1, args.epochs + 1):
        sums, batches = {}, 0
        for selection in T.order_epoch(train["n_rows"], MINIBATCH, rng, True):
            params, opt_state, stats = step(params, opt_state, jax.device_put(minibatch(train, selection), device))
            for key, value in stats.items():
                sums[key] = sums.get(key, 0.0) + float(value)
            batches += 1
        record = {"epoch": epoch, "updates": batches, "loss": {k: round(v / batches, 5) for k, v in sums.items()}}
        if not all(np.isfinite(v) for v in record["loss"].values()):
            raise SystemExit("non-finite loss")
        for name, data in sets.items():
            if name != "train" or epoch == args.epochs or args.measure_train:
                record[name] = measure(*read(forward, params, data, device), data, sealed[name])
        history.append(record)
        print(json.dumps(record), flush=True)
    settings = {key: getattr(args, key) for key in ("source", "target", "beta", "true_spread", "stay", "shift", "strength", "clear", "shift_weight", "learning_rate", "epochs", "grow_layers")}
    kept = DT.save(args.output / "kept", params, meta, {"distilled_from": source_sha, "settings": settings})
    summary = {"net": args.net, "source": str(stem), "source_params_sha256": source_sha, "settings": {**settings, "minibatch": MINIBATCH, "value_coef": VALUE_COEF, "grad_norm": GRAD_NORM},
               "train_layers": layers_of(args.train), "valid_layers": held, "rows": rows_used,
               "second_rows": str(args.second_rows) if args.second_rows else None, "row_net": args.row_net, "another_networks_rows": args.another_networks_rows, "seed": args.seed,
               "kept_params_sha256": kept, "history": history}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
