#!/usr/bin/env python3
"""A better start for a new row: held-out known rows filled from printed features, against the network left whole.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/row_init.py make
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/row_init.py play [--workers 15]
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/row_init.py table

The design and the reading are in docs/edison-wide-pilot.md, written before any of these games.

The 112 rows of row_worth.py's blank-half are the held-out ones; the other 113 known rows are what a rule may use.
make   five copies of each widened start network: blank-half (the unknown row), mean, kind-mean, nearest, ridge.
play   each set against the start networks, network k against k, both seats, the 420 ordered pairs of the old lists,
       twelve blocks of seeds (99600000 + 10000 i), without search, by the pinned binary.
table  each set's score; each start's score less blank-half's, game by game, with a 95% range from resampling the
       list pairs; the reading.

`rule(name, table, held, kept, features)` is also what a later tool calls to start the 116 new rows.
EDISON_WIDE_SMOKE=N plays N pairs on one block (99997000) under <run>/smoke.
"""
import os

os.environ.setdefault("EDISON_WIDE_ROUND_BUILD", "/home/mada/ygo-agent/build/edison-wide-2026-12-08/row-init")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sqlite3  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402

W.require_wide()
import row_worth as RW  # noqa: E402  (shares this run's directory: both read EDISON_WIDE_ROUND_BUILD)

R, HOME, sc = RW.R, RW.HOME, RW.sc
BLOCKS = (99997000,) if R.SMOKE else tuple(99600000 + 10000 * i for i in range(12))
SETS = {"blank-half": "64", "mean": "65", "kind-mean": "66", "nearest": "67", "ridge": "68"}
STARTS = ("mean", "kind-mean", "nearest", "ridge")
RIDGE = 1.0
TYPE_BITS = (0x10, 0x20, 0x40, 0x80, 0x200, 0x400, 0x800, 0x1000, 0x2000, 0x4000, 0x10000, 0x20000, 0x40000, 0x80000, 0x100000, 0x200000)
# normal, effect, fusion, ritual, spirit, union, gemini, tuner, synchro, token, quick-play, continuous, equip, field, counter, flip


def printed():
    """{row: (kind, feature vector, archetype codes)} for every row of the code list, from the card database."""
    codes = {i: int(line.split()[0]) for i, line in enumerate((W.LEARNER / "codes_v2.txt").read_text().splitlines(), 1)}
    db = sqlite3.connect(f"file:{W.ROOT / 'assets/locale/en/cards.cdb'}?mode=ro", uri=True)
    out = {}
    for row, code in codes.items():
        got = db.execute("select type, atk, def, level, race, attribute, setcode from datas where id = ?", (code,)).fetchone()
        if got is None:
            continue
        kind_bits, atk, dfn, level, race, attribute, setcode = got
        kind = 0 if kind_bits & 1 else 1 if kind_bits & 2 else 2
        vector = [3.0 * (kind == k) for k in range(3)] + [float(bool(kind_bits & b)) for b in TYPE_BITS]
        vector += [float(bool(attribute & (1 << b))) for b in range(7)] + [float(bool(race & (1 << b))) for b in range(25)]
        vector += [(level & 0xff) / 12.0, max(atk, 0) / 3000.0, max(dfn, 0) / 3000.0] if kind == 0 else [0.0, 0.0, 0.0]
        sets = {(setcode >> (16 * n)) & 0xfff for n in range(4)} - {0}
        out[row] = (kind, np.asarray(vector, dtype=np.float64), sets)
    return out


def rule(name, table, held, kept, features):
    """The rows `held` get, as an array, from the rows `kept` of `table` and the printed features."""
    kept_rows = table[kept].astype(np.float64)
    if name == "mean":
        return np.repeat(kept_rows.mean(0, keepdims=True), len(held), 0)
    kinds = np.asarray([features[r][0] for r in kept])
    if name == "kind-mean":
        return np.stack([kept_rows[kinds == features[r][0]].mean(0) for r in held])
    x_kept = np.stack([features[r][1] for r in kept])
    x_held = np.stack([features[r][1] for r in held])
    if name == "nearest":
        out = []
        for i, r in enumerate(held):
            distance = np.linalg.norm(x_kept - x_held[i], axis=1) - np.asarray([1.0 if features[r][2] & features[k][2] else 0.0 for k in kept])
            out.append(kept_rows[int(np.argmin(distance))])  # ties go to the lowest row
        return np.stack(out)
    if name == "ridge":
        mean_x, mean_y = x_kept.mean(0), kept_rows.mean(0)
        a = x_kept - mean_x
        weights = np.linalg.solve(a.T @ a + RIDGE * np.eye(a.shape[1]), a.T @ (kept_rows - mean_y))
        return (x_held - mean_x) @ weights + mean_y
    raise SystemExit(f"no rule {name}")


def fill(source, expected_sha, output, rows, values, note):
    """A copy of a wide checkpoint whose `rows` are `values`."""
    import flax
    from actor import checkpoint_paths, load_checkpoint
    params_path, meta_path = checkpoint_paths(source)
    meta, raw = json.loads(meta_path.read_text()), params_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha or meta["params_sha256"] != expected_sha:
        raise SystemExit(f"{source} is not the expected checkpoint")
    params = flax.serialization.msgpack_restore(raw)
    table = np.asarray(params["card_id"]).copy()
    table[rows] = np.asarray(values, dtype=table.dtype)
    params["card_id"] = table
    out = flax.serialization.msgpack_serialize(params)
    new_sha = hashlib.sha256(out).hexdigest()
    out_params, out_meta = checkpoint_paths(output)
    out_params.parent.mkdir(parents=True, exist_ok=True)
    out_params.write_bytes(out)
    out_meta.write_text(json.dumps({**meta, "params_sha256": new_sha, "rows_filled_from": {"params_sha256": expected_sha, "checkpoint": str(source),
                                                                                             "rows": len(rows), "rule": note}}, indent=1) + "\n")
    load_checkpoint(output, new_sha)
    return new_sha


def split():
    chosen = RW.chosen()
    held = chosen["blank-half"]
    kept = sorted(set(chosen["blank-all"]) - set(held))
    return held, kept


def make_step():
    import flax
    from actor import checkpoint_paths
    held, kept = split()
    features = printed()
    if any(r not in features for r in held + kept):
        raise SystemExit("a known row's card is not in the database")
    R.write_once(HOME / "rows.json", {"half_seed": RW.HALF_SEED, "held_out": held, "kept": kept}, "the split")
    report = {}
    for k in R.B.OPTIMIZERS:
        stem, start_sha = R.start_of(k)
        table = np.asarray(flax.serialization.msgpack_restore(checkpoint_paths(stem)[0].read_bytes())["card_id"])
        unknown = table.shape[0] - 1
        truth = table[held].astype(np.float64)
        for name in SETS:
            values = np.repeat(table[unknown][None], len(held), 0) if name == "blank-half" else rule(name, table, held, kept, features)
            here = HOME / "nets" / f"{name}-{k}"
            new_sha = fill(stem, start_sha, here / "kept", held, values, name)
            R.write_once(here / "summary.json", {"net": int(k), "source": str(stem), "source_params_sha256": start_sha, "kept_params_sha256": new_sha,
                                                 "rows_filled": len(held), "rule": name}, "a filled network")
            report[f"{name}-{k}"] = {"params_sha256": new_sha, "median_distance_to_the_true_row": round(float(np.median(np.linalg.norm(values - truth, axis=1))), 4)}
            print(name, k, new_sha[:16], report[f"{name}-{k}"]["median_distance_to_the_true_row"], flush=True)
    (HOME / "made.json").write_text(json.dumps(report, indent=1) + "\n")


def jobs():
    out = {}
    for name, number in SETS.items():
        out[name] = []
        for block, seed in enumerate(BLOCKS):
            for p, _, a, b in R.plan_old():
                for k in R.B.OPTIMIZERS:
                    for seat in (0, 1):
                        mine, other = f"n{number}{k}", f"n{R.START}{k}"
                        net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                        out[name].append(([f"{name}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                          {"pair": p, "k": k, "seat": seat, "block": block}))
    return out


def play_step(workers):
    nets = {f"n{R.START}{k}": R.start_of(k) for k in R.B.OPTIMIZERS}
    nets.update({f"n{number}{k}": RW.made(name, k) for name, number in SETS.items() for k in R.B.OPTIMIZERS})
    cfg = R.export_all(HOME / "native" / "games", nets)
    if len(set(cfg["params"].values())) != len(nets):
        raise SystemExit("two of the networks are the same")
    R.pin(sc.BIN, "games")
    old, _, _ = R.lists()
    for name, mine in jobs().items():
        told = R.run_groups([{"registry": old, "lines": [sc.job_line(*j) for j, _ in mine], "out": str(HOME / "eval" / name / "old"), "binary": str(sc.BIN),
                              "config": cfg, "side": "wide"}], workers, slots=1)
        print(json.dumps({"set": name, "games": sum(t["games"] for t in told), "void": sum(t["void"] for t in told)}), flush=True)
    table_step()


def table_step():
    import search_study as study
    report, got, count = {"sets": {}, "less_blank_half": {}}, {}, [0]

    def line(label, values, where):
        rng = np.random.default_rng([BLOCKS[0], count[0]])
        count[0] += 1
        shown, raw = R.L.summary(values, rng)
        entry = {"all": shown, "by_network": {k: R.L.summary(values, rng, lambda key, k=k: key[1] == k)[0]["score"] for k in R.B.OPTIMIZERS}}
        where[label] = entry
        print(f"{label:<28} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"   by network {' '.join(f'{100 * x:.1f}' for x in entry['by_network'].values())}", flush=True)
        return raw

    for name, mine in jobs().items():
        games = R.load_games([HOME / "eval" / name / "old"])
        wrong = [j[0] for j, _ in mine if games.get(j[0], {}).get("job") != R.D.as_recorded(j)]
        if wrong:
            raise SystemExit(f"{name}: {len(wrong)} games are missing or another job's, such as {wrong[0]}")
        got[name] = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for j, m in mine if games[j[0]].get("status") == "OK"}
        line(f"{name} against the start", got[name], report["sets"])
        report["sets"][f"{name} against the start"]["void"] = len(mine) - len(got[name])
    print("less blank-half, game by game:")
    report["reading"] = {}
    for name in STARTS:
        _, low, _ = line(f"{name} less blank-half", R.D4.P.less(got[name], got["blank-half"]), report["less_blank_half"])
        report["reading"][name] = "worth using" if low > 0.025 else "not shown"
    print("reading (docs/edison-wide-pilot.md):", json.dumps(report["reading"]))
    made = HOME / "made.json"
    if made.exists():
        report["made"] = json.loads(made.read_text())
    (HOME / "scores.json").write_text(json.dumps(report, indent=1) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("make", "play", "table"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.workers > 15:
        parser.error("at most 15 workers")
    HOME.mkdir(parents=True, exist_ok=True)
    {"make": make_step, "play": lambda: play_step(args.workers), "table": table_step}[args.step]()


if __name__ == "__main__":
    main()
