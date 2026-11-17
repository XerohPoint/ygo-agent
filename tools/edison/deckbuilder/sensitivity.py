#!/usr/bin/env python3
"""M4 evidence: does network-against-network play see a deck get worse?

Each of the 21 training lists is damaged in four ways, and every version meets every training list in both seats
with the same Stage B network on both sides, on the same seeds as the undamaged list:

  d1, d3, d6  that many Main Deck copies replaced by weak vanilla monsters (nested: d3 holds d1's swaps)
  k3          d3's three copies replaced by cards the networks know by identity, drawn from other training lists

A development study on seeds 89800000-89803527. Nothing here is a test of a predeclared rule.

  build     write the damaged lists and check each with production legality
  run       play the cells (resumable)
  analyze   the summary
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/learner")]
import stage_b as B  # noqa: E402  (the sealed networks and paths)
from stage_a import read_journal, run_tasks, sha  # noqa: E402
import decks as deck_registry  # noqa: E402

OUT = B.BUILD.parent / "edison-m4-2026-11-17/sensitivity"
DECKS = OUT / "decks"
EXTRA = OUT / "decks.json"
JOURNAL = OUT / "cells.jsonl"
REPORT = ROOT / "tests/edison/reports/m4-evidence-2026-11-17/sensitivity.json"
SEED, GAMES = 89800000, 8
LEVELS = ("0", "d1", "d3", "d6", "k3")
DUDS = (60246171, 27288416)  # Soitsu (Level 3, 0/0) and Mokey Mokey (Level 1, 300/100): legal Normal Monsters no list plays
OPTIMIZERS = B.OPTIMIZERS
SEATS = (0, 1)


def training():
    return sorted(deck_registry.registry())


def variant_name(name, level):
    return name if level == "0" else f"s_{name}_{level}"


def variants():
    """{list: {level: (main, extra)}} and what each damaged version swapped. A function of the lists alone."""
    registry = deck_registry.registry()
    zones = {name: deck_registry.parse_ydk(Path(registry[name]).read_text()) for name in training()}
    known = {int(k) for k in json.loads(deck_registry.IDENTITY.read_text())["known"]}
    codes = deck_registry.load_codes()[1]
    code_of = {i: c for i, c in codes.items()}
    known_codes = {code_of[i] for i in known if i in code_of}
    legal = json.loads((ROOT / "assets/edison/legality.json").read_text())
    restricted = {r["code"] for r in legal["restrictions"]}
    out, swaps = {}, {}
    for name in training():
        main, extra = list(zones[name]["main"]), list(zones[name]["extra"])
        rng = random.Random(f"m4-sensitivity:{name}")
        places = rng.sample(range(len(main)), 6)
        others = sorted({c for other in training() if other != name for c in zones[other]["main"]
                         if c in known_codes and c not in restricted and c not in main and c not in extra})
        picks = rng.sample(others, 3)
        out[name], swaps[name] = {"0": (main, extra)}, {}
        for level in LEVELS[1:]:
            new = list(main)
            count = int(level[1:])
            for n, place in enumerate(places[:count]):
                new[place] = DUDS[n % 2] if level[0] == "d" else picks[n]
            out[name][level] = (new, extra)
            swaps[name][level] = [[main[p], new[p]] for p in places[:count]]
    return out, swaps


def legality(path):
    """Production's verdict on one list: the module refuses to load a deck that breaks the pool, a limit or a size.
    The child program is the pool audit's, given code list v2, which holds the whole legal pool."""
    import subprocess
    sys.path.insert(0, str(ROOT / "tools/edison/pool_audit"))
    from validate_gauntlet import CHILD
    code = CHILD % (str(ROOT), str(ROOT / "ygoenv"), str(deck_registry.DB), str(deck_registry.CODES_V2))
    proc = subprocess.run([sys.executable, "-c", code, str(path)], cwd=ROOT / "scripts", capture_output=True, text=True)
    lines = [line for line in proc.stderr.splitlines() if line.strip()]
    return "PRODUCTION_LEGAL" in proc.stdout, (lines[-1][:300] if lines else f"exit {proc.returncode}")


def build():
    made, swaps = variants()
    DECKS.mkdir(parents=True, exist_ok=True)
    paths, illegal = {}, []
    for name, levels in made.items():
        for level, (main, extra) in levels.items():
            if level == "0":
                continue
            path = DECKS / f"{variant_name(name, level)}.ydk"
            path.write_text("\n".join(["#m4 sensitivity", "#main", *map(str, main), "#extra", *map(str, extra), "!side"]) + "\n")
            ok, reason = legality(path)
            if not ok:
                illegal.append((path.name, reason))
            paths[variant_name(name, level)] = str(path)
    if illegal:
        raise SystemExit(f"not production legal: {illegal[:5]}")
    EXTRA.write_text(json.dumps(paths, indent=1) + "\n")
    (OUT / "swaps.json").write_text(json.dumps(swaps, indent=1) + "\n")
    print(json.dumps({"damaged_lists": len(paths), "all_production_legal": True, "example": swaps[training()[0]]}, indent=1))


def cells():
    """key -> job. Every version of a list, every network and both seats of a pairing share its seeds."""
    names = training()
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for i, name in enumerate(names):
        for level in LEVELS:
            deck = variant_name(name, level)
            for j, opponent in enumerate(names):
                for seat in SEATS:
                    for k in OPTIMIZERS:
                        out[f"{name}|{level}|{opponent}|{seat}|{k}"] = {
                            "deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                            "seed": SEED + GAMES * (21 * i + j), "games": GAMES, "policies": [specs[f"v2:{k}"], specs[f"v2:{k}"]]}
    return out


def run(workers):
    from actor import Pool
    if sha(B.NATIVE) != B.NATIVE_SHA:
        raise SystemExit("the native module is not the certified one")
    if not EXTRA.exists():
        raise SystemExit("run build first")
    os.environ["EDISON_EXTRA_DECKS"] = str(EXTRA)
    jobs = cells()
    done, _ = read_journal(JOURNAL)
    pool = Pool(workers, OUT / "logs", cell_timeout=1800)
    try:
        run_tasks(pool, list(jobs.items()), JOURNAL, done)
    finally:
        pool.close()
    print(json.dumps({"cells": len(jobs), "done": len(done), "void": sum(r.get("status") != "PASS" for r in done.values())}))


def analyze():
    names = training()
    jobs = cells()
    results, unresolved = read_journal(JOURNAL)
    shape = (len(names), len(LEVELS), len(names), 2, len(OPTIMIZERS))
    wins, games = np.zeros(shape), np.zeros(shape)
    void, draws = 0, 0
    for key in jobs:
        name, level, opponent, seat, k = key.split("|")
        result = results.get(key)
        if result is None or result.get("status") != "PASS":
            void += 1
            continue
        at = (names.index(name), LEVELS.index(level), names.index(opponent), int(seat), OPTIMIZERS.index(k))
        wins[at] = sum(d["winner"] == int(seat) for d in result["duels"])
        games[at] = len(result["duels"])
        draws += sum(d["winner"] not in (0, 1) for d in result["duels"])
    if void:
        raise SystemExit(f"{void} cells are missing or void")
    score = wins.sum(axis=(2, 3, 4)) / games.sum(axis=(2, 3, 4))  # list x level
    by_net = wins.sum(axis=(2, 3)) / games.sum(axis=(2, 3))        # list x level x net
    rng = np.random.default_rng(89800000)
    out = {"lists": len(names), "cells": len(jobs), "games": int(games.sum()), "draws": draws, "games_per_list_and_level": int(games[0, 0].sum()),
           "undamaged_mean": round(float(score[:, 0].mean()), 4), "levels": {}, "per_list": {}}
    for n, level in enumerate(LEVELS[1:], 1):
        diff = score[:, n] - score[:, 0]
        boot = [diff[rng.integers(0, len(names), len(names))].mean() for _ in range(10000)]
        out["levels"][level] = {"mean_change": round(float(diff.mean()), 4), "low": round(float(np.percentile(boot, 2.5)), 4), "high": round(float(np.percentile(boot, 97.5)), 4),
                                "lists_that_fell": int((diff < 0).sum()), "largest_fall": round(float(diff.min()), 4), "largest_rise": round(float(diff.max()), 4),
                                "by_network": {k: round(float((by_net[:, n, m] - by_net[:, 0, m]).mean()), 4) for m, k in enumerate(OPTIMIZERS)}}
    for i, name in enumerate(names):
        out["per_list"][name] = {level: round(float(score[i, n]), 4) for n, level in enumerate(LEVELS)}
    # How sure one deck's score is: the spread a list's 21 pairings and 2 seats leave in its own mean, at these many games.
    cell = wins.sum(axis=4) / games.sum(axis=4)                    # list x level x opponent x seat, 24 games each
    se = cell.reshape(len(names), len(LEVELS), -1).std(axis=2, ddof=1) / np.sqrt(42)
    out["standard_error_of_one_score"] = {"games": int(games[0, 0].sum()), "mean": round(float(se.mean()), 4)}
    # A paired difference uses the same seeds and opponents, so it is tighter than two separate scores.
    pair = (cell[:, 1:] - cell[:, :1]).reshape(len(names), len(LEVELS) - 1, -1)
    out["standard_error_of_one_paired_change"] = {"games_each": int(games[0, 0].sum()), "mean": round(float((pair.std(axis=2, ddof=1) / np.sqrt(42)).mean()), 4)}
    matrix = wins[:, 0].sum(axis=(2, 3)) / games[:, 0].sum(axis=(2, 3))  # list x opponent, undamaged
    out["undamaged_matrix"] = {"lists": names, "rows_are_the_list_scored": [[round(float(v), 3) for v in row] for row in matrix],
                               "seat0_rate_all_games": round(float(wins[:, 0, :, 0].sum() / games[:, 0, :, 0].sum()), 4)}
    out["unresolved_attempts"] = int(sum(unresolved.values()))
    out["swaps"] = json.loads((OUT / "swaps.json").read_text())
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("per_list", "undamaged_matrix", "swaps")}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("build", "run", "analyze"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "build":
        build()
    elif args.command == "run":
        run(args.workers)
    else:
        analyze()


if __name__ == "__main__":
    main()
