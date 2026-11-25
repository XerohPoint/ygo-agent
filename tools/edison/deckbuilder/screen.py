#!/usr/bin/env python3
"""M4 evidence: can play screen many proposed swaps at once?

For four of the sensitivity study's known-card-damaged lists (k3: three good copies replaced by cards from other
lists), the 16 swaps the nearest placed lists propose are tried together. 48 versions of the list each carry a
random compatible handful of the swaps; every version meets every training list in both seats on shared seeds; and
the versions' scores are regressed on which swaps each carried. The question is whether the swaps that undo the
damage get the highest estimates, and whether applying the best three wins back the lost points.

Development seeds: screening 89830000 onward; the repaired lists are then scored on the sensitivity study's seeds,
which the screening never saw.

  build     write the versions and check each with production legality
  run       play the screening cells (resumable)
  analyze   estimates per swap; writes the repaired lists
  confirm   play the repaired lists on the sensitivity study's seeds, and summarize
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/learner")]
import sensitivity as S  # noqa: E402
import stage_b as B  # noqa: E402
from stage_a import read_journal, run_tasks, sha  # noqa: E402
import decks as deck_registry  # noqa: E402

OUT = S.OUT.parent / "screen"
DECKS = OUT / "decks"
EXTRA = OUT / "decks.json"
DESIGN = OUT / "design.json"
JOURNAL = OUT / "cells.jsonl"
CONFIRM = OUT / "confirm.jsonl"
REPORT = ROOT / "tests/edison/reports/m4-evidence-2026-11-17/screen.json"
SEED, GAMES = 89830000, 16
LEVEL, SWAPS, VERSIONS, SHARE, NEIGHBOURS, NEAR = "k3", 16, 48, 0.25, 20, 3
LISTS = (0, 5, 10, 15)  # places in the sorted training lists, fixed before any result
APPLY = 3
SEATS = (0, 1)


def lists():
    names = S.training()
    return [names[i] for i in LISTS]


def corpus():
    rows = json.loads((ROOT / "assets/edison/corpus/manifest.json").read_text())["lists"]
    return [Counter(deck_registry.parse_ydk((ROOT / "assets/edison/corpus" / r["ydk"]).read_text())["main"]) for r in rows]


def overlap(a, b):
    return sum((a & b).values())


def proposals(deck, original, pool):
    """The SWAPS best single-copy swaps by the nearest placed lists: what they play more of than this list, and less of.
    The pool leaves out every list within NEAR cards of the undamaged original, so the answer is not simply looked up."""
    known = {int(k) for k in json.loads(deck_registry.IDENTITY.read_text())["known"]}
    codes = deck_registry.load_codes()[1]
    known_codes = {codes[i] for i in known if i in codes}
    limit = {r["code"]: r["limit"] for r in json.loads((ROOT / "assets/edison/legality.json").read_text())["restrictions"]}
    pool = [c for c in pool if sum(original.values()) - overlap(original, c) > NEAR]
    nearest = sorted(((overlap(deck, c), i) for i, c in enumerate(pool)), reverse=True)[:NEIGHBOURS]
    total = sum(s for s, _ in nearest)
    expect = Counter()
    for s, i in nearest:
        for card, n in pool[i].items():
            expect[card] += s * n / total
    ranked = sorted(((expect[b] - deck[b]) + (deck[a] - expect[a]), a, b) for a in deck for b in known_codes
                    if b != a and deck[b] < limit.get(b, 3))
    return [[a, b] for _, a, b in reversed(ranked[-SWAPS:])], limit


def apply(main, swaps):
    out = list(main)
    for a, b in swaps:
        out[out.index(a)] = b
    return out


def compatible(deck, chosen, swap, limit):
    a, b = swap
    cut = Counter(x for x, _ in chosen)
    add = Counter(y for _, y in chosen)
    return deck[a] - cut[a] + add[a] >= 1 and deck[b] - cut[b] + add[b] < limit.get(b, 3)


def design():
    """For each list: its proposed swaps, which of them undo the damage, and the swaps each version carries. Version 0 carries none."""
    made, planted = S.variants()
    pool = corpus()
    out = {}
    for name in lists():
        main, extra = made[name][LEVEL]
        deck, original = Counter(main), Counter(made[name]["0"][0])
        swaps, limit = proposals(deck, original, pool)
        wrong = {new for _, new in planted[name][LEVEL]}
        right = Counter(old for old, _ in planted[name][LEVEL])
        rng = random.Random(f"m4-screen:{name}")
        versions = [[]]
        while len(versions) < VERSIONS:
            chosen = []
            for n in rng.sample(range(len(swaps)), len(swaps)):
                if rng.random() < SHARE and compatible(deck, [swaps[m] for m in chosen], swaps[n], limit):
                    chosen.append(n)
            if chosen and sorted(chosen) not in versions:
                versions.append(sorted(chosen))
        out[name] = {"swaps": swaps, "undoes_damage": [a in wrong and right[b] > 0 for a, b in swaps], "cuts_planted": [a in wrong for a, _ in swaps],
                     "versions": versions, "main": main, "extra": extra}
    return out


def write_deck(path, main, extra):
    path.write_text("\n".join(["#m4 screen", "#main", *map(str, main), "#extra", *map(str, extra), "!side"]) + "\n")


def check_legal(paths):
    with ThreadPoolExecutor(8) as pool:
        verdicts = list(pool.map(S.legality, paths))
    bad = [(p.name, reason) for p, (ok, reason) in zip(paths, verdicts) if not ok]
    if bad:
        raise SystemExit(f"not production legal: {bad[:5]}")


def build():
    plan = design()
    DECKS.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, d in plan.items():
        for v, chosen in enumerate(d["versions"]):
            path = DECKS / f"v_{name}_{v:02d}.ydk"
            write_deck(path, apply(d["main"], [d["swaps"][n] for n in chosen]), d["extra"])
            paths[f"v_{name}_{v:02d}"] = str(path)
    check_legal([Path(p) for p in paths.values()])
    EXTRA.write_text(json.dumps(paths, indent=1) + "\n")
    DESIGN.write_text(json.dumps(plan, indent=1) + "\n")
    print(json.dumps({name: {"swaps": len(d["swaps"]), "that_undo_damage": sum(d["undoes_damage"]), "that_cut_a_planted_card": sum(d["cuts_planted"]),
                             "versions": len(d["versions"]), "mean_swaps_per_version": round(float(np.mean([len(v) for v in d["versions"]])), 2)} for name, d in plan.items()}, indent=1))


def cells():
    """key -> job. Every version of a list shares a pairing's seeds; the network rotates by opponent."""
    names = S.training()
    plan = json.loads(DESIGN.read_text())
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for i, name in enumerate(lists()):
        for v in range(len(plan[name]["versions"])):
            deck = f"v_{name}_{v:02d}"
            for j, opponent in enumerate(names):
                spec = specs[f"v2:{B.OPTIMIZERS[j % 3]}"]
                for seat in SEATS:
                    out[f"{name}|{v}|{opponent}|{seat}"] = {"deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                                                            "seed": SEED + GAMES * (21 * i + j), "games": GAMES, "policies": [spec, spec]}
    return out


def play(jobs, journal, extra, workers):
    from actor import Pool
    if sha(B.NATIVE) != B.NATIVE_SHA:
        raise SystemExit("the native module is not the certified one")
    os.environ["EDISON_EXTRA_DECKS"] = str(extra)
    done, _ = read_journal(journal)
    pool = Pool(workers, journal.parent / "logs", cell_timeout=1800)
    try:
        run_tasks(pool, list(jobs.items()), journal, done)
    finally:
        pool.close()
    print(json.dumps({"cells": len(jobs), "done": len(done), "void": sum(r.get("status") != "PASS" for r in done.values())}))


def estimates(score, carried, swaps):
    """Least squares of each version's score on the swaps it carries, with a constant. score is version x cell."""
    x = np.zeros((score.shape[0], swaps + 1))
    x[:, -1] = 1
    for v, chosen in enumerate(carried):
        x[v, chosen] = 1
    return np.linalg.lstsq(x, score.mean(axis=1), rcond=None)[0][:-1]


def left_out_error(x, y):
    """Root mean square error predicting each version's score from a fit on the others."""
    errors = []
    for v in range(len(y)):
        rest = np.arange(len(y)) != v
        fit = np.linalg.lstsq(np.column_stack([x[rest], np.ones(rest.sum())]), y[rest], rcond=None)[0]
        errors.append(y[v] - np.append(x[v], 1) @ fit)
    return float(np.sqrt(np.mean(np.square(errors))))


def additivity(score, carried, swaps):
    """Does a version's score follow from the swaps it carries, and does a swap's value split into its cut and its add?"""
    cuts, adds = sorted({a for a, _ in swaps}), sorted({b for _, b in swaps})
    by_swap, by_card = np.zeros((len(carried), len(swaps))), np.zeros((len(carried), len(cuts) + len(adds)))
    for v, chosen in enumerate(carried):
        for n in chosen:
            by_swap[v, n] = 1
            by_card[v, cuts.index(swaps[n][0])] += 1
            by_card[v, len(cuts) + adds.index(swaps[n][1])] += 1
    y = score.mean(axis=1)
    paired = np.mean([(score[v] - score[0]).std(ddof=1) / np.sqrt(score.shape[1]) for v in range(1, len(carried))])
    return {"mean_swaps_per_version": round(float(by_swap.sum(axis=1).mean()), 2), "distinct_cards_cut": len(cuts), "distinct_cards_added": len(adds),
            "left_out_version_error": {"no_model": round(left_out_error(by_swap[:, :0], y), 4), "one_value_per_swap": round(left_out_error(by_swap, y), 4),
                                       "one_value_per_cut_and_per_add": round(left_out_error(by_card, y), 4)},
            "standard_error_of_one_version_against_the_damaged_list": round(float(paired), 4)}


def cuts_ranked_alone(deck, original, pool, wrong):
    """Where the planted cards fall when cuts are ranked on their own: copies in the list minus what the nearest lists play."""
    pool = [c for c in pool if sum(original.values()) - overlap(original, c) > NEAR]
    nearest = sorted(((overlap(deck, c), i) for i, c in enumerate(pool)), reverse=True)[:NEIGHBOURS]
    total = sum(s for s, _ in nearest)
    expect = Counter()
    for s, i in nearest:
        for card, n in pool[i].items():
            expect[card] += s * n / total
    order = [a for _, a in sorted(((deck[a] - expect[a], a) for a in deck), reverse=True)]
    return sorted(order.index(a) + 1 for a in wrong)


def analyze():
    names = S.training()
    made, planted = S.variants()
    pool = corpus()
    kept = json.loads(REPORT.read_text()).get("confirmation_on_the_sensitivity_seeds") if REPORT.exists() else None
    plan = json.loads(DESIGN.read_text())
    results, _ = read_journal(JOURNAL)
    rng = np.random.default_rng(SEED)
    out, repaired = {"games_per_version": 42 * GAMES, "lists": {}}, {}
    for name in lists():
        d = plan[name]
        score = np.zeros((len(d["versions"]), 42))
        for v in range(len(d["versions"])):
            for j, opponent in enumerate(names):
                for seat in SEATS:
                    result = results.get(f"{name}|{v}|{opponent}|{seat}")
                    if result is None or result.get("status") != "PASS":
                        raise SystemExit("cells are missing or void")
                    score[v, 2 * j + seat] = np.mean([duel["winner"] == seat for duel in result["duels"]])
        point = estimates(score, d["versions"], len(d["swaps"]))
        boot = np.array([estimates(score[:, rng.integers(0, 42, 42)], d["versions"], len(d["swaps"])) for _ in range(2000)])
        error = boot.std(axis=0)
        order = list(np.argsort(-point))
        chosen = []
        limit = {r["code"]: r["limit"] for r in json.loads((ROOT / "assets/edison/legality.json").read_text())["restrictions"]}
        for n in order:
            if len(chosen) < APPLY and point[n] > 0 and compatible(Counter(d["main"]), [d["swaps"][m] for m in chosen], d["swaps"][n], limit):
                chosen.append(int(n))
        repaired[name] = {"main": apply(d["main"], [d["swaps"][n] for n in chosen]), "extra": d["extra"], "applied": chosen}
        undo = [n for n, flag in enumerate(d["undoes_damage"]) if flag]
        out["lists"][name] = {
            "games": int(score.size * GAMES), "score_of_the_damaged_list_here": round(float(score[0].mean()), 4), "spread_of_version_scores": round(float(score.mean(axis=1).std()), 4),
            "mean_standard_error_of_a_swap": round(float(error.mean()), 4),
            "swaps": [{"prior_rank": n, "cut": d["swaps"][n][0], "add": d["swaps"][n][1], "undoes_damage": d["undoes_damage"][n], "cuts_planted": d["cuts_planted"][n],
                       "versions_carrying_it": sum(n in v for v in d["versions"]), "estimate": round(float(point[n]), 4), "standard_error": round(float(error[n]), 4),
                       "rank_by_estimate": order.index(n)} for n in range(len(d["swaps"]))],
            "swaps_that_undo_damage": len(undo), "their_ranks_by_estimate": sorted(order.index(n) for n in undo),
            "mean_estimate_of_those": round(float(point[undo].mean()), 4) if undo else None,
            "mean_estimate_of_the_rest": round(float(np.delete(point, undo).mean()), 4),
            "applied": chosen, "applied_that_undo_damage": sum(d["undoes_damage"][n] for n in chosen),
            "sum_of_the_applied_estimates": round(float(point[chosen].sum()), 4),
            "additivity": additivity(score, d["versions"], d["swaps"]),
            "planted_cards_ranks_when_cuts_are_ranked_alone": cuts_ranked_alone(Counter(d["main"]), Counter(made[name]["0"][0]), pool, {new for _, new in planted[name][LEVEL]})}
    (OUT / "repaired.json").write_text(json.dumps(repaired, indent=1) + "\n")
    if kept:  # the confirmation games do not depend on anything recomputed here
        out["confirmation_on_the_sensitivity_seeds"] = kept
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({name: {k: v for k, v in entry.items() if k != "swaps"} for name, entry in out["lists"].items()}, indent=1))


def confirm_cells():
    """The repaired lists on the sensitivity study's cells: its seeds, all three networks."""
    names = S.training()
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for name in lists():
        i = names.index(name)
        for j, opponent in enumerate(names):
            for seat in SEATS:
                for k in B.OPTIMIZERS:
                    deck = f"r_{name}"
                    out[f"{name}|r|{opponent}|{seat}|{k}"] = {"deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                                                              "seed": S.SEED + S.GAMES * (21 * i + j), "games": S.GAMES, "policies": [specs[f"v2:{k}"], specs[f"v2:{k}"]]}
    return out


def confirm(workers):
    repaired = json.loads((OUT / "repaired.json").read_text())
    paths = {}
    for name, d in repaired.items():
        path = DECKS / f"r_{name}.ydk"
        write_deck(path, d["main"], d["extra"])
        paths[f"r_{name}"] = str(path)
    check_legal([Path(p) for p in paths.values()])
    extra = OUT / "repaired-decks.json"
    extra.write_text(json.dumps(paths, indent=1) + "\n")
    jobs = confirm_cells()
    play(jobs, CONFIRM, extra, workers)
    results, _ = read_journal(CONFIRM)
    before, _ = read_journal(S.JOURNAL)
    report = json.loads(REPORT.read_text())
    rng = np.random.default_rng(S.SEED)
    summary = {}
    for name in lists():
        cell = {"r": [], "0": [], LEVEL: []}
        for key in jobs:
            n, _, opponent, seat, k = key.split("|")
            if n != name:
                continue
            for level, source in (("r", results), ("0", before), (LEVEL, before)):
                result = source[f"{name}|{level}|{opponent}|{seat}|{k}"]
                if result.get("status") != "PASS":
                    raise SystemExit("cells are missing or void")
                cell[level].append(np.mean([duel["winner"] == int(seat) for duel in result["duels"]]))
        r, o, d = (np.array(cell[x]) for x in ("r", "0", LEVEL))
        gain = [(r - d)[rng.integers(0, len(r), len(r))].mean() for _ in range(5000)]
        short = [(r - o)[rng.integers(0, len(r), len(r))].mean() for _ in range(5000)]
        summary[name] = {"games_each": len(r) * S.GAMES, "undamaged": round(float(o.mean()), 4), "damaged": round(float(d.mean()), 4), "repaired": round(float(r.mean()), 4),
                         "repaired_minus_damaged": round(float((r - d).mean()), 4), "range": [round(float(np.percentile(gain, 2.5)), 4), round(float(np.percentile(gain, 97.5)), 4)],
                         "repaired_minus_undamaged": round(float((r - o).mean()), 4), "range_against_undamaged": [round(float(np.percentile(short, 2.5)), 4), round(float(np.percentile(short, 97.5)), 4)],
                         "applied_that_undo_damage": report["lists"][name]["applied_that_undo_damage"], "applied": len(report["lists"][name]["applied"])}
    report["confirmation_on_the_sensitivity_seeds"] = summary
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("build", "run", "analyze", "confirm"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "build":
        build()
    elif args.command == "run":
        play(cells(), JOURNAL, EXTRA, args.workers)
    elif args.command == "analyze":
        analyze()
    else:
        confirm(args.workers)


if __name__ == "__main__":
    main()
