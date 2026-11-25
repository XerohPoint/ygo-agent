#!/usr/bin/env python3
"""M4 evidence: does a built list's gain hold for a pilot that took no part in building it?

The eight lists one builder round made from undamaged known lists (screen_factors.py --level 0) were chosen and
confirmed with the retrained Stage B networks on both sides. Here each built list and its original meet every training
list in both seats, on shared seeds, with two other pilots on both sides:

  m1          M1's networks, the three optimizers, 8 games a cell each
  heuristic   the scripted heuristic, 24 games a cell

1,008 games a list and pilot. Development seeds 89870000 to 89879071.

  run       play the cells (resumable)
  analyze   the summary
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/learner")]
import sensitivity as S  # noqa: E402
import screen as X  # noqa: E402
import screen_factors as F  # noqa: E402
import stage_b as B  # noqa: E402
from stage_a import read_journal  # noqa: E402

F.use("0")
OUT = S.OUT.parent / "transfer"
JOURNAL = OUT / "cells.jsonl"
REPORT = ROOT / "tests/edison/reports/m4-evidence-2026-11-17/transfer.json"
SEED = 89870000
PILOTS = {"m1": [(f"v1:{k}", S.GAMES) for k in B.OPTIMIZERS], "heuristic": [("heuristic", S.GAMES * len(B.OPTIMIZERS))]}
DECKS = ("original", "built")
STEP = S.GAMES * len(B.OPTIMIZERS)  # seeds a pairing owns: the heuristic's cell plays this many games


def cells():
    """key -> job. A list's original and built versions, and every pilot, share a pairing's seeds."""
    names = S.training()
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for name in F.lists():
        i = names.index(name)
        for which in DECKS:
            deck = name if which == "original" else f"rf0_{name}"
            for j, opponent in enumerate(names):
                for seat in F.SEATS:
                    for pilot, players in PILOTS.items():
                        for player, games in players:
                            out[f"{name}|{which}|{opponent}|{seat}|{pilot}|{player}"] = {
                                "deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                                "seed": SEED + STEP * (21 * i + j), "games": games, "policies": [specs[player], specs[player]]}
    return out


def analyze():
    names = S.training()
    jobs = cells()
    results, _ = read_journal(JOURNAL)
    same = json.loads(F.REPORT.read_text())["confirmation_on_the_sensitivity_seeds"]
    rng = np.random.default_rng(SEED)
    out = {"games_per_list_and_pilot": 42 * S.GAMES * len(B.OPTIMIZERS), "pilots": {}}
    for pilot, players in PILOTS.items():
        per, change = {}, []
        for name in F.lists():
            score = {}
            for which in DECKS:
                cell = []
                for opponent in names:
                    for seat in F.SEATS:
                        wins = games = 0
                        for player, _ in players:
                            result = results.get(f"{name}|{which}|{opponent}|{seat}|{pilot}|{player}")
                            if result is None or result.get("status") != "PASS":
                                raise SystemExit("cells are missing or void")
                            wins += sum(duel["winner"] == seat for duel in result["duels"])
                            games += len(result["duels"])
                        cell.append(wins / games)
                score[which] = np.array(cell)
            diff = score["built"] - score["original"]
            boot = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(5000)]
            per[name] = {"original": round(float(score["original"].mean()), 4), "built": round(float(score["built"].mean()), 4), "change": round(float(diff.mean()), 4),
                         "range": [round(float(np.percentile(boot, 2.5)), 4), round(float(np.percentile(boot, 97.5)), 4)],
                         "change_with_the_building_pilot": same[name]["repaired_minus_undamaged"]}
            change.append(diff.mean())
        change = np.array(change)
        boot = [change[rng.integers(0, len(change), len(change))].mean() for _ in range(10000)]
        built_with = np.array([same[name]["repaired_minus_undamaged"] for name in F.lists()])
        out["pilots"][pilot] = {"mean_change": round(float(change.mean()), 4), "range_over_lists": [round(float(np.percentile(boot, 2.5)), 4), round(float(np.percentile(boot, 97.5)), 4)],
                                "lists_that_rose": int((change > 0).sum()), "lists_with_a_range_above_zero": sum(v["range"][0] > 0 for v in per.values()),
                                "lists_with_a_range_below_zero": sum(v["range"][1] < 0 for v in per.values()),
                                "mean_change_with_the_building_pilot": round(float(built_with.mean()), 4),
                                "correlation_with_the_building_pilots_change": round(float(np.corrcoef(change, built_with)[0, 1]), 3), "per_list": per}
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "analyze"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "run":
        OUT.mkdir(parents=True, exist_ok=True)
        X.play(cells(), JOURNAL, F.OUT / "repaired-decks.json", args.workers)
    else:
        analyze()


if __name__ == "__main__":
    main()
