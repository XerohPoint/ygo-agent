#!/usr/bin/env python3
"""Play networks whose new rows were taught by rows_train.py against their twins, on pairs holding an added list.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/rows_new_eval.py NAME --at LABEL \
        --run 1702=/…/rows-train/new-1702/snap-1920 --run 1703=… --run 1704=… [--workers 12]

The design and the reading are in docs/edison-wide-pilot.md ("The new rows, taught by self-play"), written before
these games.

Each --run directory holds kept.msgpack, kept.json and a summary.json naming kept_params_sha256, as rows_train.py
writes a snapshot. The twin of network k is its widened start (wide_round.start_of), whose new rows are copies of the
unknown row. Two steps, both by the pinned binary without search:

- the check: on 24 pairs of old lists, both orders, the taught network in both seats plays the same games, record for
  record, as its twin in both seats (seeds 104900000 onward). A rows-only training cannot change a game that shows no
  new card, and no old list holds one; this is that claim, played. A difference stops the tool.
- the games: the taught network against its twin, both seats, on the first round's 408 ordered pairs that hold an
  added list (its 17 registries, pairs-games.json, the draw of seed 99071000) and twelve blocks of seeds
  (104000000 + 10000 i), 29,376 games for the three networks. The table gives the score with a 95% range from
  resampling the list pairs, by network, by block, and by whether the taught network pilots an added or an old list.

LABEL names the moment (such as r1920); a label already played is read, not played again, and must be the same
networks. Results go under /home/mada/ygo-agent/build/edison-wide-2026-12-08/rows-eval/NAME. EDISON_WIDE_SMOKE=N plays
N pairs on one block (99994000) and four check pairs under NAME/smoke.
"""
import argparse
import json
import os
from pathlib import Path
import sys

NAME = next((a for a in sys.argv[1:] if not a.startswith("-")), "unnamed")
os.environ["EDISON_WIDE_ROUND_BUILD"] = f"/home/mada/ygo-agent/build/edison-wide-2026-12-08/rows-eval/{NAME}"

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402

W.require_wide()
import wide_round as R  # noqa: E402

HOME, sc = R.HOME, R.sc
BLOCKS = (99994000,) if R.SMOKE else tuple(104000000 + 10000 * i for i in range(12))
CHECK_SEED = 99994500 if R.SMOKE else 104900000
CHECK_PAIRS = 4 if R.SMOKE else 24
NUMBER = "8"  # the binary's file number of a label's taught networks is 8<index of the label>
PAIRS = Path(__file__).resolve().parents[3] / "tests/edison/reports/wide-2026-12-08/pairs-games.json"


def given(text):
    k, _, where = text.partition("=")
    here = Path(where)
    return k, (here / "kept", json.loads((here / "summary.json").read_text())["kept_params_sha256"])


def pairs_file():
    """The first round's draw of the pairs, under this tool's own home (wide_round.plan reads it there)."""
    drawn = R.draw(R.DRAW["games"])
    if not R.SMOKE and drawn != json.loads(PAIRS.read_text()):
        raise SystemExit("the draw of seed 99071000 is not the first round's pairs")
    R.write_once(HOME / "pairs-games.json", drawn, "pairs")


def check(label, runs, workers):
    """The taught networks and their twins, each against itself on old lists: the same games."""
    old, _, _ = R.lists()
    every = R.old_pairs()
    chosen = every[::len(every) // CHECK_PAIRS][:CHECK_PAIRS]
    jobs = [[f"O_{k}_{p:03d}_{order}", *((a, b) if order == 0 else (b, a)), CHECK_SEED + p, -1, f"n{R.START}{k}", 0, 0, 0, 0.0, 1, 0, 0, f"n{R.START}{k}"]
            for p, (a, b) in enumerate(chosen) for k in runs for order in (0, 1)]
    lines = [sc.job_line(*j) for j in jobs]
    # Both sides under the twin's file name, so the records can be compared whole.
    twin = R.export_all(HOME / "native" / label / "check-twin", {f"n{R.START}{k}": R.start_of(k) for k in runs})
    taught = R.export_all(HOME / "native" / label / "check-taught", {f"n{R.START}{k}": runs[k] for k in runs})
    if twin["params"] == taught["params"]:
        raise SystemExit("the taught networks are the twins")
    tasks = [{"registry": old, "lines": lines, "out": str(HOME / "check" / label / side), "binary": str(sc.BIN), "config": cfg, "side": "wide"}
             for side, cfg in (("twin", twin), ("taught", taught))]
    R.run_groups(tasks, workers, slots=2)
    a, b = sc.load(HOME / "check" / label / "twin"), sc.load(HOME / "check" / label / "taught")
    strip = lambda g: {k: v for k, v in g.items() if k not in R.STRIP}  # noqa: E731
    same = sum(j[0] in a and j[0] in b and strip(a[j[0]]) == strip(b[j[0]]) for j in jobs)
    report = {"games": len(jobs), "identical": same, "void": sum(a[j[0]].get("status") != "OK" for j in jobs if j[0] in a)}
    print(json.dumps({"old_lists_check": report}), flush=True)
    if same != len(jobs):
        raise SystemExit("teaching the new rows changed a game between two old lists")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("--at", required=True, help="a label for this moment of the runs, such as r1920")
    parser.add_argument("--run", action="append", required=True, help="NETWORK=DIR; once a network")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.workers > 15:
        parser.error("at most 15 workers")
    if not args.at.isalnum():
        parser.error("--at is letters and digits")
    import search_study as study
    runs = dict(given(r) for r in args.run)
    if sorted(runs) != sorted(R.B.OPTIMIZERS) or len(args.run) != len(runs):
        parser.error(f"one --run for each of {', '.join(R.B.OPTIMIZERS)}")
    HOME.mkdir(parents=True, exist_ok=True)
    pairs_file()
    record_path = HOME / "labels.json"
    record = json.loads(record_path.read_text()) if record_path.exists() else {}
    slot = record.setdefault(args.at, {"params_sha256": {k: runs[k][1] for k in sorted(runs)}, "number": f"{NUMBER}{len(record)}"})
    if slot["params_sha256"] != {k: runs[k][1] for k in sorted(runs)}:
        raise SystemExit(f"{args.at} was played before with other networks")
    record_path.write_text(json.dumps(record, indent=1) + "\n")
    number = slot["number"]
    R.pin(sc.BIN, "games")
    report = {"at": args.at, "params_sha256": slot["params_sha256"], "old_lists_check": check(args.at, runs, args.workers)}

    games, groups = R.plan("games")
    jobs = []
    for block, seed in enumerate(BLOCKS):
        for p, g, a, b in games:
            for k in sorted(runs):
                for seat in (0, 1):
                    mine, other = f"n{number}{k}", f"n{R.START}{k}"
                    net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                    jobs.append((g, [f"{args.at}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                 {"pair": p, "k": k, "seat": seat, "block": block}))
    nets = {f"n{R.START}{k}": R.start_of(k) for k in runs}
    nets.update({f"n{number}{k}": runs[k] for k in runs})
    cfg = R.export_all(HOME / "native" / args.at / "games", nets)
    dirs, tasks = [], []
    for g in sorted({g for g, _, _ in jobs}):
        here = HOME / "eval" / args.at / f"reg-{g:02d}"
        dirs.append(here)
        tasks.append({"registry": groups[g]["lists"], "lines": [sc.job_line(*j) for gg, j, _ in jobs if gg == g], "out": str(here),
                      "binary": str(sc.BIN), "config": cfg, "side": "wide"})
    R.run_groups(tasks, args.workers, slots=3)
    played = R.load_games(dirs)
    wrong = [j[0] for _, j, _ in jobs if played.get(j[0], {}).get("job") != R.D.as_recorded(j)]
    if wrong:
        raise SystemExit(f"{len(wrong)} games are missing or another job's, such as {wrong[0]}")
    got = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(played[j[0]], m["seat"]) for _, j, m in jobs if played[j[0]].get("status") == "OK"}
    rng = np.random.default_rng([BLOCKS[0], int(number)])
    shown, (_, low, high) = R.L.summary(got, rng)
    named = {p: (a, b) for p, _, a, b in games}
    _, added, _ = R.lists()

    def kind(key):  # the taught network pilots the pair's first list from seat 0 and its second from seat 1
        mine, theirs = named[key[2]][key[3]], named[key[2]][1 - key[3]]
        return f"{'added' if mine in added else 'old'} v {'added' if theirs in added else 'old'}"

    report.update(games=len(jobs), void=len(jobs) - len(got), all=shown,
                  by_network={k: R.L.summary(got, rng, lambda key, k=k: key[1] == k)[0] for k in sorted(runs)},
                  by_block=[R.L.summary(got, rng, lambda key, b=b: key[0] == b)[0]["score"] for b in range(len(BLOCKS))],
                  by_what_the_taught_network_pilots={name: R.L.summary(got, rng, lambda key, name=name: kind(key) == name)[0]
                                                     for name in ("added v old", "old v added", "added v added")},
                  reading="the rows are taught" if low > 0.5 else "the teaching harms" if high < 0.5 else "not shown")
    show = lambda s: f"{100 * s['score']:6.2f} ({100 * s['range'][0]:.2f} to {100 * s['range'][1]:.2f})"  # noqa: E731
    print(f"{args.at}: taught against twin {show(shown)}  games {shown['games']}  void {report['void']}")
    print("  by network " + "  ".join(f"{k} {show(v)}" for k, v in report["by_network"].items()))
    print("  by block " + " ".join(f"{100 * x:.1f}" for x in report["by_block"]))
    print("  the taught network pilots " + "  ".join(f"{name} {show(v)}" for name, v in report["by_what_the_taught_network_pilots"].items()))
    print("reading (docs/edison-wide-pilot.md):", report["reading"], flush=True)
    (HOME / f"scores-{args.at}.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
