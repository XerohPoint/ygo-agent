#!/usr/bin/env python3
"""Play snapshots of a rows-only training run against the start network left whole, on the old lists.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/rows_eval.py NAME --net 1702 \
        --baseline blank-half=/…/row-worth/nets/blank-half-1702 --set lr3e-3@80=/…/rows-train/bh1702-lr3e-3/snap-0080 … [--workers 12]

The design and the reading are in docs/edison-wide-pilot.md ("Can self-play teach a row"), written before these games.

Each directory holds kept.msgpack, kept.json and a summary.json naming kept_params_sha256, as row_worth.py and
rows_train.py write them. Every set, and the baseline, plays the widened start network of --net, both seats, on the
420 ordered pairs of the old lists and twelve blocks of seeds (99730000 + 10000 i), without search, by the pinned
binary: 10,080 games a set. Sets already played are not played again, so the command can be repeated with more
snapshots as a run goes on. The table gives each set's score, its score less the baseline's game by game, each
with a 95% range from resampling the list pairs, and the share of the baseline's loss won back.

Results go under /home/mada/ygo-agent/build/edison-wide-2026-12-08/rows-eval/NAME. EDISON_WIDE_SMOKE=N plays N pairs
on one block (99998000) under NAME/smoke.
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
BLOCKS = (99998000,) if R.SMOKE else tuple(99730000 + 10000 * i for i in range(12))
NUMBER = "7"  # the binary's file number of a set's network is 7<index>: 70 the baseline, 71 on the sets


def given(text):
    label, _, where = text.partition("=")
    here = Path(where)
    return label, (here / "kept", json.loads((here / "summary.json").read_text())["kept_params_sha256"])


def jobs(label, number, k):
    out = []
    for block, seed in enumerate(BLOCKS):
        for p, _, a, b in R.plan_old():
            for seat in (0, 1):
                mine, other = f"n{number}{k}", f"n{R.START}{k}"
                net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                out.append(([f"{label}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                            {"pair": p, "k": k, "seat": seat, "block": block}))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("--net", required=True, choices=R.B.OPTIMIZERS)
    parser.add_argument("--baseline", required=True, help="LABEL=DIR")
    parser.add_argument("--set", action="append", default=[], help="LABEL=DIR; repeat")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.workers > 15:
        parser.error("at most 15 workers")
    import search_study as study
    HOME.mkdir(parents=True, exist_ok=True)
    sets = [given(args.baseline)] + [given(s) for s in args.set]
    if len({label for label, _ in sets}) != len(sets):
        parser.error("two sets share a label")
    record_path = HOME / "sets.json"
    record = json.loads(record_path.read_text()) if record_path.exists() else {}
    old, _, _ = R.lists()
    R.pin(sc.BIN, "games")
    got, report = {}, {"net": args.net, "sets": {}, "less_baseline": {}}
    for index, (label, (stem, sha)) in enumerate(sets):
        slot = record.setdefault(label, {"params_sha256": sha, "number": f"{NUMBER}{len(record)}"})
        if slot["params_sha256"] != sha:
            raise SystemExit(f"{label} was played before as another network")
        record_path.write_text(json.dumps(record, indent=1) + "\n")
        number = slot["number"]
        mine = jobs(label, number, args.net)
        here = HOME / "eval" / label / "old"
        cfg = R.export_all(HOME / "native" / label, {f"n{R.START}{args.net}": R.start_of(args.net), f"n{number}{args.net}": (stem, sha)})
        R.run_groups([{"registry": old, "lines": [sc.job_line(*j) for j, _ in mine], "out": str(here), "binary": str(sc.BIN), "config": cfg, "side": "wide"}],
                     args.workers, slots=1)
        games = R.load_games([here])
        wrong = [j[0] for j, _ in mine if games.get(j[0], {}).get("job") != R.D.as_recorded(j)]
        if wrong:
            raise SystemExit(f"{label}: {len(wrong)} games are missing or another job's, such as {wrong[0]}")
        got[label] = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for j, m in mine if games[j[0]].get("status") == "OK"}
        shown, _ = R.L.summary(got[label], np.random.default_rng([BLOCKS[0], index]))
        report["sets"][label] = {"params_sha256": sha, "games": len(mine), "void": len(mine) - len(got[label]), "all": shown}
        print(f"{label:<22} against the start {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"  void {len(mine) - len(got[label])}", flush=True)
    base_label = sets[0][0]
    base = report["sets"][base_label]["all"]["score"]
    print(f"less {base_label}, game by game:")
    for index, (label, _) in enumerate(sets[1:]):
        shown, _ = R.L.summary(R.D4.P.less(got[label], got[base_label]), np.random.default_rng([BLOCKS[0], 1000 + index]))
        back = (report["sets"][label]["all"]["score"] - base) / (0.5 - base)
        report["less_baseline"][label] = {"all": shown, "share_of_the_loss_won_back": round(back, 3)}
        print(f"{label:<22} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})   won back {100 * back:.0f}% of the loss", flush=True)
    (HOME / "scores.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
