#!/usr/bin/env python3
"""rows_train.py's tests. Exit 0 only if every check holds. Minutes, CPU learner.

    nice -n 19 env JAX_PLATFORMS=cpu /home/mada/ygo-agent/.venv/bin/python tools/edison/wide/test_rows_train.py [--workers 3]

This process runs with the switch off; every part that needs it on runs in a child started through wide_common.env.
The start network is row_worth.py's blank-half-1702 and the trained rows its 112 blanked rows, on the 21 old lists.

  frozen     after three rounds every array but card_id, and every row of card_id outside the 112, is the start's bit
             for bit, in every checkpoint the run left; the trained rows moved. The same for a second run: the 116 new
             rows from widened-1702 on all 72 lists, two rounds
  positions  JAX, through actor.NetPolicy, on positions of games played here (uniform random and Heuristic play, as
             test_wide.py collects them; four pairs of old lists, eight of added lists). The new-rows run: on positions
             holding none of the 116 rows' cards every logit and value equals the start's bit for bit, on positions
             holding a row that moved they differ, on positions holding only rows that never moved they are equal.
             Every position of these games holds a blank-half row (the own Extra Deck is seen, and Stardust Dragon is
             one of the 112), so the blank-half run is only checked to differ
  resume     --stop-after 1 then --resume gives the same parameters, optimizer state and rollouts each round as an
             uninterrupted run; a resume with another configuration is refused
  snapshot   snap-0002 loads under the wide switch, is refused under the narrow map, and has row_worth's summary.json
  schedule   a pure function of configuration and round: the same in two processes, whatever has been run
  seeds      every game seed of the run inside its block and 103900000-103999999; bases outside 101000000-103999999
             and runs that would leave their block are refused
  workers    a worker the trainer starts is under the switch (its environment, and it plays a wide checkpoint); a
             worker started from a narrow process refuses the same checkpoint and voids its cell
  loss       the network make_update sees (RowsModel) gives the start's outputs bit for bit; the step's grad_norm is
             the norm of the trained rows' gradient alone, and Adam's state is the size of the row block
Seeds 103900000 to 103999999 only. Output under /home/mada/ygo-agent/build/edison-wide-2026-12-08/rows-train/test.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wide_common as W  # noqa: E402

BUILD = Path("/home/mada/ygo-agent/build/edison-wide-2026-12-08")
OUT = BUILD / "rows-train" / "test"
START_STEM = BUILD / "row-worth/nets/blank-half-1702/kept"
ROWS_FILE = BUILD / "row-worth/rows.json"
SEED_RUN, SEED_NEW, SEED_COLLECT, SEED_ACTOR = 103900000, 103910000, 103950000, 103960000
TEST_RANGE = (103900000, 103999999)


def start_sha():
    return json.loads((START_STEM.parent / "summary.json").read_text())["kept_params_sha256"]


def child(args, wide=True, check=True, timeout=1800):
    done = subprocess.run([W.CPU_PYTHON, *map(str, args)], env=W.env(wide=wide), capture_output=True, text=True, cwd=W.ROOT, timeout=timeout)
    if check and done.returncode:
        raise RuntimeError(f"{[str(a) for a in args[:3]]} exited {done.returncode}: {done.stdout[-1500:]} {done.stderr[-2500:]}")
    return done.returncode, done.stdout, done.stderr


def train_args(output, workers, *extra):
    return [HERE / "rows_train.py", "--output", output, "--start", START_STEM, "--start-sha", start_sha(), "--rows", "file",
            "--rows-file", ROWS_FILE, "--rows-key", "blank-half", "--lists", "old", "--rounds", "3", "--cells-per-round", "3",
            "--games-per-cell", "2", "--workers", workers, "--learner-cpus", "3", "--seed-base", SEED_RUN, "--snapshot-every", "2",
            "--epochs", "2", *map(str, extra)]


def new_args(output, workers):
    """The 116 new rows from widened-1702 on all 72 lists: two rounds of four cells, half of them focus draws."""
    stem, sha = widened_start()
    return [HERE / "rows_train.py", "--output", output, "--start", stem, "--start-sha", sha, "--rows", "new", "--lists", "all",
            "--focus-fraction", "0.5", "--rounds", "2", "--cells-per-round", "4", "--games-per-cell", "2", "--workers", workers,
            "--learner-cpus", "3", "--seed-base", SEED_NEW, "--snapshot-every", "2", "--epochs", "2"]


def widened_start():
    here = BUILD / "start/widened-1702"
    return here / "kept", json.loads((here / "summary.json").read_text())["kept_params_sha256"]


def load_params(stem):
    import flax
    return flax.serialization.msgpack_restore(Path(f"{stem}.msgpack").read_bytes())


def flat(tree, prefix=()):
    out = {}
    for key, value in tree.items():
        if isinstance(value, dict):
            out.update(flat(value, prefix + (key,)))
        else:
            out[prefix + (key,)] = np.asarray(value)
    return out


# ---------------------------------------------------------------- children (under the switch unless said)

def c_schedule(argv):
    """The schedule of a fixed configuration for every round, as one hash and the first rounds in full."""
    import rows_train as RT
    label, rows = RT.trained_rows("file", ROWS_FILE, "blank-half")
    out = {}
    for lists, focus_fraction, opponents in (("old", 0.0, "league"), ("all", 0.3, "self-past")):
        config = RT.RowsConfig(start_sha="x", rows=label, rows_sha256=RT.rows_digest(rows), n_rows=len(rows), lists=lists,
                               focus_fraction=focus_fraction, opponents=opponents, rounds=200, seed_base=102000000)
        names = RT.list_names(lists)
        focus = RT.focus_lists(config, names, rows)
        rounds = [RT.schedule(config, r, names, focus) for r in range(config.rounds)]
        out[f"{lists}-{opponents}"] = {"sha256": hashlib.sha256(json.dumps(rounds, sort_keys=True).encode()).hexdigest(),
                                       "first": rounds[:2], "distinct_rounds": len({json.dumps(r[0]["deck0"] + r[0]["deck1"] + str(r[0]["seat"])) for r in rounds}),
                                       "focus_lists": len(focus)}
    print(json.dumps(out))


def c_seeds(argv):
    """The run's cells, recomputed from its run.json, and what seed_window refuses."""
    import rows_train as RT
    run = json.loads(Path(argv[0]).read_text())
    config = RT.RowsConfig(**run["config"])
    names, focus = run["lists"], run["lists_holding_a_trained_row"]
    seeds = []
    for r in range(config.rounds):
        for cell in RT.schedule(config, r, names, focus):
            seeds += list(range(cell["seed"], cell["seed"] + cell["games"]))
    refused = {}
    for label, change in (("base below", {"seed_base": 100999999}), ("base above", {"seed_base": 104000000}),
                          ("run past the range", {"seed_base": 103999000, "rounds": 640}),
                          ("run past its block", {"seed_base": 101000000, "rounds": 3200, "cells_per_round": 12, "games_per_cell": 8})):
        try:
            RT.seed_window(RT.RowsConfig(**{**run["config"], **change}))
            refused[label] = False
        except ValueError:
            refused[label] = True
    accepted = {}
    for base in (101000000, 103700000):
        try:
            RT.seed_window(RT.RowsConfig(**{**run["config"], "seed_base": base, "rounds": 640, "cells_per_round": 12, "games_per_cell": 8}))
            accepted[base] = True
        except ValueError:
            accepted[base] = False
    print(json.dumps({"seeds": [min(seeds), max(seeds)], "count": len(seeds), "distinct": len(set(seeds)), "window": list(RT.seed_window(config)),
                      "refused": refused, "accepted_640_rounds": accepted}))


def c_load(argv):
    sys.path.insert(0, str(W.LEARNER))
    import decks
    from actor import load_checkpoint
    try:
        load_checkpoint(argv[0], argv[1])
        print(json.dumps({"wide": getattr(decks, "WIDE", False), "loaded": True}))
    except ValueError as error:
        print(json.dumps({"wide": getattr(decks, "WIDE", False), "loaded": False, "error": str(error)}))


def c_worker(argv):
    """One actor.Pool worker on this side of the switch plays one game with the checkpoint in both seats. Also what a
    worker's environment would be (actor.configure_child_environment), after rows_train's own env update."""
    sys.path.insert(0, str(W.LEARNER))
    import decks
    import actor
    stem, net_sha, out = argv
    wide = getattr(decks, "WIDE", False)
    if wide:
        os.environ.update(W.env())  # what rows_train.main does before its Pool
    child_env = actor.configure_child_environment()
    pool = actor.Pool(1, Path(out) / ("logs-wide" if wide else "logs-narrow"), cell_timeout=600)
    try:
        spec = {"kind": "net", "checkpoint": stem, "sha256": net_sha, "greedy": False}
        result = pool.map([{"seed": SEED_ACTOR + (0 if wide else 10), "games": 1, "deck0": "blackwing", "deck1": "g_frog_otk", "policies": [spec, spec]}])[0]
    finally:
        pool.close()
    print(json.dumps({"wide": wide, "status": result["status"], "reason": result.get("reason"),
                      "child_env": {"EDISON_WIDE": child_env.get("EDISON_WIDE"), "site_first": child_env.get("PYTHONPATH", "").split(os.pathsep)[0] == str(W.SITE)}}))


def c_collect(argv):
    """Raw packed observations (ids not yet mapped) of games played by uniform random and Heuristic seats, as
    test_wide.py's collector does: four pairs of old lists and eight of added lists."""
    decks = W.require_wide()
    out, seed = Path(argv[0]), int(argv[1])
    sys.path[:0] = [str(W.ROOT), str(W.ROOT / "ygoenv")]
    os.chdir(W.ROOT / "scripts")
    import ygoenv
    from ygoenv.ygopro import init_module
    from ygoai.edison_policy import Heuristic
    from actor import MAX_OPTIONS, MAX_STEPS
    from obs import OBS_KEYS, audit, normalize_history_turn, pack
    reg = decks.registry()
    init_module(str(decks.DB), str(decks.CODES), {k: str(v) for k, v in reg.items()})
    metadata = decks.card_metadata()
    draw = random.Random(seed)
    old = sorted(decks.NARROW_REGISTRY())
    added = sorted(decks.WIDE_LISTS)
    pairs = [tuple(draw.sample(old, 2)) for _ in range(4)] + [tuple(draw.sample(added, 2)) for _ in range(8)]
    keep = {k: [] for k in ("cards", "n_rows", "actions", "count", "hist", "decision", "global")}
    for p, (a, b) in enumerate(pairs):
        s = seed + 2 * p
        env = ygoenv.make("YGOPro-v1", env_type="gymnasium", num_envs=2, num_threads=1, seed=s, deck1=a, deck2=b, play_mode="self", player=-1,
                          async_reset=False, greedy_reward=False, oppo_info=False, max_options=MAX_OPTIONS, max_steps=MAX_STEPS,
                          max_episode_steps=MAX_STEPS, timeout=10, verbose=False)
        rng = random.Random(s ^ 0xED150)
        heur = [Heuristic(metadata, s * 2 + seat) for seat in (0, 1)]
        obs, info = env.reset()
        while True:
            ids = np.asarray(info["env_id"])
            order = np.argsort(ids)
            ids = ids[order]
            ob = {k: obs[k][order] for k in OBS_KEYS}
            counts, legal = np.asarray(info["num_options"])[order], np.asarray(info["legal_options"])[order]
            overflow, seats = np.asarray(info["action_overflow"])[order], np.asarray(info["to_play"])[order]
            audit(ob, counts, legal, overflow, len(metadata))
            ob["h_actions_"] = normalize_history_turn(ob["h_actions_"], ob["global_"])
            packed = pack(ob, counts)
            for i in range(len(ids)):
                n = int(packed["n_rows"][i])
                keep["cards"].append(packed["cards"][i, :n].copy())
                keep["n_rows"].append(n)
                keep["actions"].append(packed["actions"][packed["offsets"][i]:packed["offsets"][i + 1]].copy())
                keep["count"].append(int(counts[i]))
                for key in ("hist", "decision", "global"):
                    keep[key].append(packed[key][i].copy())
            actions = np.zeros(len(ids), dtype=np.int64)
            for i, (e, c, seat) in enumerate(zip(ids.tolist(), counts.tolist(), seats.tolist())):
                actions[i] = rng.randrange(c) if e == 0 else heur[seat].choose(ob["cards_"][i], ob["global_"][i], ob["actions_"][i, :c])[0]
            obs, _, terminated, truncated, info = env.step(actions, ids)
            if np.any(truncated):
                raise RuntimeError("truncated")
            live = [i for i in range(len(terminated)) if not terminated[i]]
            if not live:
                break
            obs = {k: obs[k][live] for k in OBS_KEYS}
            info = {k: np.asarray(info[k])[live] for k in ("env_id", "num_options", "legal_options", "action_overflow", "to_play")}
    np.savez(out, cards=np.concatenate(keep["cards"]), n_rows=np.asarray(keep["n_rows"]), actions=np.concatenate(keep["actions"]),
             count=np.asarray(keep["count"]), hist=np.stack(keep["hist"]), decision=np.stack(keep["decision"]), glob=np.stack(keep["global"]))
    print(json.dumps({"pairs": len(pairs), "observations": len(keep["n_rows"])}))


def batches(data, size=128):
    row_at = np.r_[0, np.cumsum(data["n_rows"])]
    act_at = np.r_[0, np.cumsum(data["count"])]
    total = len(data["n_rows"])
    for lo in range(0, total, size):
        hi = min(total, lo + size)
        width = int(data["n_rows"][lo:hi].max())
        cards = np.zeros((hi - lo, width, 45), dtype=np.uint8)
        for i in range(lo, hi):
            cards[i - lo, :data["n_rows"][i]] = data["cards"][row_at[i]:row_at[i + 1]]
        yield {"cards": cards, "n_rows": data["n_rows"][lo:hi].copy(), "actions": data["actions"][act_at[lo]:act_at[hi]].copy(),
               "offsets": act_at[lo:hi + 1] - act_at[lo], "hist": data["hist"][lo:hi].copy(), "decision": data["decision"][lo:hi].copy(),
               "global": data["glob"][lo:hi].copy()}


def c_infer(argv):
    """Logits and values through actor.NetPolicy (which applies the wide map), on identical batches for each network."""
    W.require_wide()
    import actor
    data_path, out = Path(argv[0]), Path(argv[1])
    nets = json.loads(argv[2])
    data = dict(np.load(data_path))
    result = {}
    for label, stem, net_sha in nets:
        policy = actor.NetPolicy(stem, net_sha)
        logits, values = [], []
        for packed in batches(data):
            lg, va = policy.infer(packed)
            logits.append(lg)
            values.append(va)
        result[f"{label}_logits"] = np.concatenate(logits)
        result[f"{label}_values"] = np.concatenate(values)
    np.savez(out, **result)
    print(json.dumps({"nets": [n[0] for n in nets]}))


def c_loss(argv):
    """RowsModel against the plain network, and one step of make_update on a minibatch of the run's own rollouts."""
    import jax
    import jax.numpy as jnp
    import optax
    import rows_train as RT
    import train as T
    from actor import load_checkpoint
    from net import EdisonNet
    run_dir = Path(argv[0])
    run = json.loads((run_dir / "run.json").read_text())
    config = RT.RowsConfig(**run["config"])
    rows = run["rows"]
    net_config, start, _, _ = load_checkpoint(START_STEM, start_sha())
    model = EdisonNet(net_config)
    rows_model = RT.RowsModel(model, rows)
    data = T.load_rollouts(sorted(run_dir.glob("rollouts/round-0000-*.npz")))
    advantages, returns, weights = T.compute_gae(data, config.gae_lambda)
    data.update(advantage=(advantages - advantages.mean()) / max(advantages.std(), 1e-8), weight=weights)
    data["return"] = returns
    selection = np.arange(min(len(data["chosen"]), config.minibatch))
    mb = T.make_minibatch(data, selection, config.minibatch)
    frozen = jax.device_put(start)
    block = jnp.asarray(np.asarray(start["card_id"])[rows])
    plain_logits, plain_values = jax.jit(lambda p, b: model.apply({"params": p}, b))(frozen, {k: v for k, v in mb.items()})
    rows_logits, rows_values = jax.jit(lambda blk, b: rows_model.apply({"params": blk}, b))(block, {**mb, "frozen": frozen})
    same = np.asarray(plain_logits).tobytes() == np.asarray(rows_logits).tobytes() and np.asarray(plain_values).tobytes() == np.asarray(rows_values).tobytes()
    optimizer = T.make_optimizer(config)
    step = T.make_update(rows_model, optimizer, config)
    opt_state = optimizer.init(block)
    # What make_update hands its optimizer: an optimizer that keeps the gradient it is given in its state.
    def record():
        def init(params):
            return {"g": jax.tree_util.tree_map(jnp.zeros_like, params)}

        def update(updates, state, params=None):
            return jax.tree_util.tree_map(jnp.zeros_like, updates), {"g": updates}
        return optax.GradientTransformation(init, update)
    recorder = record()
    probe = T.make_update(rows_model, recorder, config)
    _, kept, stats = probe(block, recorder.init(block), {**mb, "frozen": frozen})
    grads = jax.tree_util.tree_leaves(kept["g"])
    seen = {"norm": float(np.sqrt(sum(float(np.sum(np.asarray(g, dtype=np.float64) ** 2)) for g in grads))),
            "leaves": [tuple(g.shape) for g in grads]}
    new_block, new_state, stats2 = step(block, opt_state, {**mb, "frozen": frozen})
    leaves = [tuple(x.shape) for x in jax.tree_util.tree_leaves(new_state) if hasattr(x, "shape") and x.ndim > 0]
    print(json.dumps({"rows_model_equals_plain": bool(same), "grad_norm_stat": float(stats["grad_norm"]), "grad_norm_input": float(seen["norm"]),
                      "gradient_leaves": [list(s) for s in seen["leaves"]], "adam_state_leaves": [list(s) for s in leaves],
                      "block_shape": list(block.shape), "grad_norm_step": float(stats2["grad_norm"]),
                      "clipped_to": config.grad_norm, "moved": float(jnp.abs(new_block - block).max())}))


CHILDREN = {"schedule": c_schedule, "seeds": c_seeds, "load": c_load, "worker": c_worker, "collect": c_collect, "infer": c_infer, "loss": c_loss}


# ---------------------------------------------------------------- checks

class Report:
    def __init__(self):
        self.failed, self.data = [], {}

    def check(self, name, ok, detail=None):
        print(f"{'pass' if ok else 'FAIL'} {name}" + (f"  {json.dumps(detail, default=str)}" if detail is not None else ""), flush=True)
        if not ok:
            self.failed.append(name)


def holds_rows(data, rows):
    """Per observation: whether any id it shows (card rows, offered actions, own history) reads one of rows."""
    sys.path.insert(0, str(W.LEARNER))
    wide_map = json.loads(W.IDENTITY_WIDE.read_text())
    row_of = np.full(wide_map["unknown_row"] + 1, wide_map["unknown_row"], dtype=np.int64)
    row_of[0] = 0
    for cid, row in wide_map["known"].items():
        row_of[int(cid)] = row
    flag = np.zeros(len(row_of), dtype=bool)
    flag[np.asarray(rows)] = True
    ident = lambda a, c: (a[..., c].astype(np.int64) << 8) + a[..., c + 1]
    row_at, act_at = np.r_[0, np.cumsum(data["n_rows"])], np.r_[0, np.cumsum(data["count"])]

    def any_in(f, at):
        total = np.r_[0, np.cumsum(f.astype(np.int64))]
        return total[at[1:]] - total[at[:-1]] > 0
    return (any_in(flag[row_of[ident(data["cards"], 0)]], row_at) | any_in(flag[row_of[ident(data["actions"], 1)]], act_at)
            | flag[row_of[ident(data["hist"], 1)]].any(axis=1))


def frozen_check(start_stem, rows, stems):
    """[(stem, what)] for every array or untrained row of a checkpoint that is not the start's, bit for bit."""
    start = flat(load_params(start_stem))
    mask = np.ones(start[("card_id",)].shape[0], dtype=bool)
    mask[rows] = False
    bad = []
    for stem in stems:
        got = flat(load_params(stem))
        if set(got) != set(start):
            bad.append((str(stem), "names"))
            continue
        for key, value in start.items():
            other = got[key]
            if value.dtype != other.dtype or value.shape != other.shape:
                bad.append((str(stem), "/".join(key) + " dtype or shape"))
            elif key == ("card_id",):
                if value[mask].tobytes() != other[mask].tobytes():
                    bad.append((str(stem), "card_id outside the rows"))
            elif value.tobytes() != other.tobytes():
                bad.append((str(stem), "/".join(key)))
    return start, bad


def checkpoints(*dirs):
    return sorted(p.with_suffix("") for d in dirs for p in list(d.glob("checkpoint-*.msgpack")) + list(d.glob("snap-*/kept.msgpack")))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--child", nargs=argparse.REMAINDER)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.child:
        if args.child[0] not in ("load", "worker"):
            W.require_wide()
        return CHILDREN[args.child[0]](args.child[1:])
    if os.environ.get("EDISON_WIDE"):
        raise SystemExit("run the tests with the switch off: they turn it on where they need it")
    if args.workers > 6:
        parser.error("at most 6 workers")
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    started = time.time()
    r = Report()
    sha0 = start_sha()
    rows = json.loads(ROWS_FILE.read_text())["blank-half"]
    me = Path(__file__).resolve()

    # The runs: one uninterrupted, one stopped after a round and resumed.
    straight, broken = OUT / "straight", OUT / "broken"
    t0 = time.time()
    child(train_args(straight, args.workers, "--keep-rollouts"))
    child(train_args(broken, args.workers, "--stop-after", "1"))
    child(train_args(broken, args.workers, "--resume"))
    newrun = OUT / "new"
    child(new_args(newrun, args.workers))
    r.data["run_seconds"] = round(time.time() - t0, 1)
    a = [json.loads(line) for line in (straight / "rounds.jsonl").read_text().splitlines()]
    b = [json.loads(line) for line in (broken / "rounds.jsonl").read_text().splitlines()]

    # resume
    same = len(a) == len(b) == 3 and all(x[k] == y[k] for x, y in zip(a, b) for k in ("params_sha256", "optimizer_sha256", "rollout_sha256"))
    r.check("resume: --stop-after 1 then --resume equals the uninterrupted run, every round (parameters, optimizer, rollouts)", same,
            {"rounds": [len(a), len(b)], "final": a[-1]["params_sha256"][:16] if a else None})
    code, _, err = child(train_args(broken, args.workers, "--resume", "--learning-rate", "0.003"), check=False)
    r.check("resume: another configuration is refused", code != 0 and "different configuration" in err)
    r.check("the runs played every game, none void", all(x["void_games"] == 0 for x in a + b) and a[-1]["duels"] == 18)

    # frozen
    stems = checkpoints(straight, broken)
    start, bad = frozen_check(START_STEM, rows, stems)
    r.check(f"frozen (blank-half): every array but card_id, and every untrained row, bit-identical to the start in all {len(stems)} checkpoints",
            not bad and len(stems) >= 8, bad[:5])
    final = flat(load_params(straight / "checkpoint-0003"))[("card_id",)]
    moved = np.any(final[rows] != start[("card_id",)][rows], axis=1)
    r.check("frozen (blank-half): the trained rows moved", int(moved.sum()) >= 20, {"moved": int(moved.sum()), "of": len(rows),
            "median_distance": float(np.median(np.linalg.norm(final[rows] - start[("card_id",)][rows], axis=1)))})
    new_rows = json.loads((newrun / "run.json").read_text())["rows"]
    wstem, wsha = widened_start()
    stems = checkpoints(newrun)
    wstart, bad = frozen_check(wstem, new_rows, stems)
    r.check(f"frozen (new rows): the same, from widened-1702 with the 116 new rows on all 72 lists, in all {len(stems)} checkpoints",
            not bad and len(new_rows) == 116 and len(stems) >= 3, bad[:5])
    new_final = flat(load_params(newrun / "checkpoint-0002"))[("card_id",)]
    new_moved = np.any(new_final[new_rows] != wstart[("card_id",)][new_rows], axis=1)
    r.check("frozen (new rows): the trained rows moved", int(new_moved.sum()) >= 10, {"moved": int(new_moved.sum()), "of": len(new_rows)})

    # snapshot
    snap = straight / "snap-0002"
    summary = json.loads((snap / "summary.json").read_text())
    meta = json.loads((snap / "kept.json").read_text())
    _, text, _ = child([me, "--child", "load", snap / "kept", summary["kept_params_sha256"]], wide=True)
    wide_load = json.loads(text)
    _, text, _ = child([me, "--child", "load", snap / "kept", summary["kept_params_sha256"]], wide=False)
    narrow_load = json.loads(text)
    r.check("snapshot: snap-0002 loads under the wide switch", wide_load == {"wide": True, "loaded": True}, wide_load)
    r.check("snapshot: snap-0002 is refused under the narrow map", narrow_load["loaded"] is False and "identity map" in narrow_load["error"], narrow_load)
    rt = meta.get("rows_trained_from", {})
    r.check("snapshot: summary.json and kept.json carry what evaluation and lineage need",
            summary["kept_params_sha256"] == meta["params_sha256"] == a[1]["params_sha256"] and rt.get("params_sha256") == sha0
            and rt.get("rows") == 112 and rt.get("round") == 2 and meta["identity_sha256"] == hashlib.sha256(W.IDENTITY_WIDE.read_bytes()).hexdigest(),
            {"summary": summary, "rows_trained_from": {k: v for k, v in rt.items() if k != "start_lineage"}})

    # schedule
    outs = [json.loads(child([me, "--child", "schedule"])[1]) for _ in range(2)]
    r.check("schedule: the same in two processes, for two configurations and 200 rounds", outs[0] == outs[1],
            {k: v["sha256"][:16] for k, v in outs[0].items()})
    r.check("schedule: rounds differ from one another", all(v["distinct_rounds"] > 100 for v in outs[0].values()),
            {k: v["distinct_rounds"] for k, v in outs[0].items()})
    first = outs[0]["old-league"]["first"][0]
    r.check("schedule: league thirds and the start network as the only league member at round 0",
            [c["opponent"] for c in first[:3]] == ["heuristic", "past", "self"] and all(c.get("past", 0) == 0 for c in first))

    # seeds
    _, text, _ = child([me, "--child", "seeds", straight / "run.json"])
    seeds = json.loads(text)
    lo, hi = seeds["seeds"]
    r.check("seeds: every game seed of the run inside its block and the tests' range", seeds["window"][0] <= lo and hi <= seeds["window"][1]
            and TEST_RANGE[0] <= lo and hi <= TEST_RANGE[1] and seeds["count"] == seeds["distinct"] == 18, seeds)
    r.check("seeds: bases outside 101000000-103999999 and runs leaving their block are refused", all(seeds["refused"].values()), seeds["refused"])
    r.check("seeds: a 640-round run of 12 cells of 8 fits from 101000000 and from 103700000", all(seeds["accepted_640_rounds"].values()), seeds["accepted_640_rounds"])
    _, text, _ = child([me, "--child", "seeds", newrun / "run.json"])
    seeds_new = json.loads(text)
    lo, hi = seeds_new["seeds"]
    r.check("seeds: the new-rows run's game seeds too", seeds_new["window"][0] <= lo and hi <= seeds_new["window"][1] and TEST_RANGE[0] <= lo
            and hi <= TEST_RANGE[1] and seeds_new["count"] == seeds_new["distinct"] == 16, {k: seeds_new[k] for k in ("seeds", "window", "count")})
    code, _, err = child([HERE / "rows_train.py", "--output", OUT / "never", "--start", START_STEM, "--start-sha", sha0, "--rows", "file",
                          "--rows-file", ROWS_FILE, "--rows-key", "blank-half", "--lists", "old", "--seed-base", "99000000"], check=False)
    r.check("seeds: the trainer refuses a base outside the range before doing anything", code != 0 and "outside" in err and not (OUT / "never").exists())

    # workers
    _, text, _ = child([me, "--child", "worker", START_STEM, sha0, OUT], wide=True)
    wide_worker = json.loads(text)
    _, text, _ = child([me, "--child", "worker", START_STEM, sha0, OUT], wide=False)
    narrow_worker = json.loads(text)
    r.check("workers: a worker started from a wide process has the switch and plays a wide checkpoint",
            wide_worker["status"] == "PASS" and wide_worker["child_env"] == {"EDISON_WIDE": "1", "site_first": True}, wide_worker)
    r.check("workers: a worker started from a narrow process refuses the wide checkpoint (fails closed)",
            narrow_worker["status"] != "PASS" and "identity map" in str(narrow_worker["reason"]), narrow_worker)
    r.check("workers: the trainer's own workers played the wide checkpoints (every round collected rollouts)",
            all(x["learner_decisions"] > 0 for x in a))

    # loss
    _, text, _ = child([me, "--child", "loss", straight])
    loss = json.loads(text)
    r.check("loss: RowsModel with the start's rows gives the plain network's logits and values bit for bit", loss["rows_model_equals_plain"], loss)
    r.check("loss: the gradient make_update clips is the row block's alone, and grad_norm is its norm",
            loss["gradient_leaves"] == [loss["block_shape"]] and abs(loss["grad_norm_stat"] - loss["grad_norm_input"]) <= 1e-6 * max(1.0, loss["grad_norm_input"])
            and abs(loss["grad_norm_step"] - loss["grad_norm_stat"]) <= 1e-6 * max(1.0, loss["grad_norm_stat"]))
    r.check("loss: Adam's state is the size of the row block", loss["adam_state_leaves"] == [loss["block_shape"]] * 2, loss["adam_state_leaves"])

    # positions: the new-rows run, since every position of these lists holds a blank-half row (the own Extra Deck is
    # visible, and Stardust Dragon is one of the 112). Games of two old lists hold no new card, games of added lists do.
    t0 = time.time()
    data_path = OUT / "observations.npz"
    child([me, "--child", "collect", data_path, SEED_COLLECT])
    new_log = [json.loads(line) for line in (newrun / "rounds.jsonl").read_text().splitlines()]
    nets = [["start", str(wstem), wsha], ["trained", str(newrun / "checkpoint-0002"), new_log[-1]["params_sha256"]],
            ["bstart", str(START_STEM), sha0], ["btrained", str(straight / "checkpoint-0003"), a[-1]["params_sha256"]]]
    child([me, "--child", "infer", data_path, OUT / "infer.npz", json.dumps(nets)])
    d = dict(np.load(data_path))
    got = dict(np.load(OUT / "infer.npz"))
    act_at = np.r_[0, np.cumsum(d["count"])]

    def differ(x, y):
        logits = got[f"{x}_logits"] != got[f"{y}_logits"]
        total = np.r_[0, np.cumsum(logits.astype(np.int64))]
        return (total[act_at[1:]] - total[act_at[:-1]] > 0) | (got[f"{x}_values"] != got[f"{y}_values"])
    holds = holds_rows(d, new_rows)
    holds_moved = holds_rows(d, [row for row, m in zip(new_rows, new_moved) if m])
    diff = differ("start", "trained")
    counts = {"observations": int(len(holds)), "holding_none": int((~holds).sum()), "holding_a_moved_row": int(holds_moved.sum()),
              "differ_holding_none": int(diff[~holds].sum()), "differ_holding_a_moved_row": int(diff[holds_moved].sum()),
              "differ_holding_only_unmoved_rows": int(diff[holds & ~holds_moved].sum())}
    r.check("positions (new rows): holding none of the trained rows' cards, every logit and value equals the start's bit for bit",
            (~holds).sum() >= 200 and not diff[~holds].any() and np.isfinite(got["trained_logits"]).all(), counts)
    r.check("positions (new rows): holding a row that moved, outputs differ (nearly all of them)",
            holds_moved.sum() >= 200 and diff[holds_moved].mean() >= 0.9, counts)
    r.check("positions (new rows): holding only rows that never moved, outputs equal", not diff[holds & ~holds_moved].any(), counts)
    b_holds = holds_rows(d, rows)
    b_diff = differ("bstart", "btrained")
    counts["blank_half"] = {"holding_none": int((~b_holds).sum()), "differ": int(b_diff.sum()), "of": int(len(b_diff))}
    counts["seconds"] = round(time.time() - t0, 1)
    r.check("positions (blank-half): every position holds a blanked row and every output moved", bool(b_holds.all()) and b_diff.mean() >= 0.9,
            counts["blank_half"])
    r.data["positions"] = counts

    r.data["failed"] = r.failed
    r.data["seconds"] = round(time.time() - started, 1)
    (OUT / "report.json").write_text(json.dumps(r.data, indent=1, default=str) + "\n")
    print(json.dumps({"failed": r.failed, "seconds": r.data["seconds"]}))
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
