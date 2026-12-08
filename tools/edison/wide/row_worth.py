#!/usr/bin/env python3
"""What a learned row is worth: known cards made to read the unknown row, against the same network left whole.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/row_worth.py make
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/row_worth.py play [--workers 15]
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/row_worth.py table

The design and the reading are in docs/edison-wide-pilot.md, written before any of these games.

make   for each widened start network, two copies: blank-all (each of the 225 rows identity_v2.json knows becomes a
       copy of the unknown row) and blank-half (112 of them, drawn once by seed 99072000). Every other number is
       the source's. A copy that reads no card differently is refused.
play   each set against the start networks, network k against k, both seats, the 420 ordered pairs of the old
       lists, twelve blocks of seeds (99400000 + 10000 i), without search, by the pinned binary.
table  each set's score with a 95% range from resampling the list pairs, by network and by block, and the reading.

EDISON_WIDE_SMOKE=N plays N pairs on one block (99996000) under <run>/smoke.
"""
import os

os.environ.setdefault("EDISON_WIDE_ROUND_BUILD", "/home/mada/ygo-agent/build/edison-wide-2026-12-08/row-worth")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402

W.require_wide()
import wide_round as R  # noqa: E402

HOME, sc = R.HOME, R.sc
HALF_SEED = 99072000
BLOCKS = (99996000,) if R.SMOKE else tuple(99400000 + 10000 * i for i in range(12))
SETS = {"blank-all": "63", "blank-half": "64"}  # the networks' numbers in the binary's files, beside wide_round's 60 to 62


def chosen():
    """{set: sorted rows blanked}: rows of identity_v2.json's known cards."""
    meta = json.loads((W.LEARNER / "identity_v2.json").read_text())
    rows = sorted(set(meta["known"].values()))
    if len(rows) != 225 or meta["unknown_row"] in rows:
        raise SystemExit("expected the 225 rows of identity_v2.json")
    half = sorted(int(r) for r in np.random.default_rng(HALF_SEED).choice(rows, size=len(rows) // 2, replace=False))
    return {"blank-all": rows, "blank-half": half}


def blank(source, expected_sha, output, rows):
    """A copy of a wide checkpoint whose `rows` are copies of its unknown row."""
    import flax
    from actor import checkpoint_paths, load_checkpoint
    params_path, meta_path = checkpoint_paths(source)
    meta, raw = json.loads(meta_path.read_text()), params_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha or meta["params_sha256"] != expected_sha:
        raise SystemExit(f"{source} is not the expected checkpoint")
    params = flax.serialization.msgpack_restore(raw)
    table = np.asarray(params["card_id"]).copy()
    unknown = meta["config"]["n_codes"] + 1
    if table.shape[0] != unknown + 1:
        raise SystemExit("unexpected identity table")
    differ = int(np.any(table[rows] != table[unknown], axis=-1).sum())
    if differ != len(rows):
        raise SystemExit(f"{len(rows) - differ} of the rows to blank already equal the unknown row")
    table[rows] = table[unknown]
    params["card_id"] = table
    out = flax.serialization.msgpack_serialize(params)
    new_sha = hashlib.sha256(out).hexdigest()
    out_params, out_meta = checkpoint_paths(output)
    out_params.parent.mkdir(parents=True, exist_ok=True)
    out_params.write_bytes(out)
    out_meta.write_text(json.dumps({**meta, "params_sha256": new_sha, "blanked_from": {"params_sha256": expected_sha, "checkpoint": str(source),
                                                                                         "rows_set_to_the_unknown_row": len(rows)}}, indent=1) + "\n")
    load_checkpoint(output, new_sha)
    return new_sha


def made(name, k):
    here = HOME / "nets" / f"{name}-{k}"
    return here / "kept", json.loads((here / "summary.json").read_text())["kept_params_sha256"]


def make_step():
    rows = chosen()
    R.write_once(HOME / "rows.json", {"half_seed": HALF_SEED, **{name: r for name, r in rows.items()}}, "the rows blanked")
    for name in SETS:
        for k in R.B.OPTIMIZERS:
            stem, start_sha = R.start_of(k)
            here = HOME / "nets" / f"{name}-{k}"
            new_sha = blank(stem, start_sha, here / "kept", rows[name])
            R.write_once(here / "summary.json", {"net": int(k), "source": str(stem), "source_params_sha256": start_sha, "kept_params_sha256": new_sha,
                                                 "rows_blanked": len(rows[name])}, "a blanked network")
            print(name, k, new_sha, len(rows[name]), flush=True)


def jobs():
    """{set: [(job, meta)]}, wide_round's layout for the old pairs."""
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
    nets.update({f"n{number}{k}": made(name, k) for name, number in SETS.items() for k in R.B.OPTIMIZERS})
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
    report, raws = {"sets": {}}, {}
    for n, (name, mine) in enumerate(jobs().items()):
        games = R.load_games([HOME / "eval" / name / "old"])
        wrong = [j[0] for j, _ in mine if games.get(j[0], {}).get("job") != R.D.as_recorded(j)]
        if wrong:
            raise SystemExit(f"{name}: {len(wrong)} games are missing or another job's, such as {wrong[0]}")
        got = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for j, m in mine if games[j[0]].get("status") == "OK"}
        rng = np.random.default_rng([BLOCKS[0], n])
        shown, raws[name] = R.L.summary(got, rng)
        entry = {"games": len(mine), "void": len(mine) - len(got), "all": shown,
                 "by_network": {k: R.L.summary(got, rng, lambda key, k=k: key[1] == k)[0]["score"] for k in R.B.OPTIMIZERS},
                 "by_block": [R.L.summary(got, rng, lambda key, b=b: key[0] == b)[0]["score"] for b in range(len(BLOCKS))]}
        report["sets"][name] = entry
        print(f"{name:<11} against the start {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"   by network {' '.join(f'{100 * x:.1f}' for x in entry['by_network'].values())}   by block {' '.join(f'{100 * x:.1f}' for x in entry['by_block'])}"
              f"   void {entry['void']} of {entry['games']}", flush=True)
    _, _, half_high = raws["blank-half"]
    _, _, all_high = raws["blank-all"]
    report["reading"] = ("rows are worth teaching faster" if half_high < 0.49 else "rows carry little" if all_high >= 0.49 else "between")
    print("reading (docs/edison-wide-pilot.md):", report["reading"])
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
