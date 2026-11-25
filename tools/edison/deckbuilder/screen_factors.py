#!/usr/bin/env python3
"""M4 evidence: one round of the builder, with cuts and adds proposed and screened as separate factors.

The screening study (screen.py) proposed whole swaps and found two faults: one over-played card took most of the
proposals, and versions carried too few swaps for the games to say much. It also found that a swap's value splits
into its cut and its add. This study acts on all three, for eight of the known-card-damaged lists (k3):

  propose   the 8 cards the list plays most above its nearest placed lists (cuts), and the 8 known cards it plays most
            below them (adds), each ranked on its own. Near lists are left out, as in screen.py.
  screen    48 versions; each cuts 2 to 4 of the proposed cuts, one copy each, and adds as many of the proposed adds.
            Every version meets every training list in both seats on shared seeds, 672 games a version. Version score
            is regressed on which cuts and adds it carried; only cut + add sums are identified, which is all a swap needs.
  apply     best cut with best add, second with second, up to 4, while a pair's estimate exceeds twice its standard error.
  confirm   the repaired list on the sensitivity study's seeds, which no screening used, with all three networks.

--level picks the starting lists: k3 (the default, as first run), d3 (three copies replaced by vanilla monsters) or 0
(the undamaged lists, where the question is whether a round finds anything better). d3 and 0 use a revised proposer:
a card can be proposed for more than one copy, and alternate-artwork ids count as the card they picture. The k3 round
was run without either and keeps that so it reproduces. Its fault: two lists play Foolish Burial under an artwork id
most placed lists do not use, so the proposer took it for over-played and offered it as a cut.

Development seeds 89840000 to 89842687 (k3), 89850000 to 89852687 (d3), 89860000 to 89862687 (0). Nothing here is a
test of a predeclared rule.

  build     write the versions and check each with production legality
  run       play the screening cells (resumable)
  analyze   estimates; writes the repaired lists
  confirm   play the repaired lists on the sensitivity study's seeds, and summarize
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/learner")]
import sensitivity as S  # noqa: E402
import screen as X  # noqa: E402
import stage_b as B  # noqa: E402
from stage_a import read_journal  # noqa: E402
import decks as deck_registry  # noqa: E402

GAMES = 16
CUTS, ADDS, VERSIONS, NEIGHBOURS, NEAR = 8, 8, 48, 20, 3
SEEDS = {"k3": 89840000, "d3": 89850000, "0": 89860000}


def use(level):
    """Point the module at one starting level. k3 keeps the names and the proposer it was first run with."""
    global LEVEL, TAG, REVISED, SEED, OUT, DECKS, EXTRA, DESIGN, JOURNAL, CONFIRM, REPORT
    LEVEL, TAG, REVISED, SEED = level, "" if level == "k3" else level, level != "k3", SEEDS[level]
    suffix = "" if level == "k3" else f"-{level}"
    OUT = S.OUT.parent / f"screen-factors{suffix}"
    DECKS, EXTRA, DESIGN, JOURNAL, CONFIRM = OUT / "decks", OUT / "decks.json", OUT / "design.json", OUT / "cells.jsonl", OUT / "confirm.jsonl"
    REPORT = ROOT / f"tests/edison/reports/m4-evidence-2026-11-17/screen-factors{suffix}.json"


use("k3")
SIZES = (2, 3, 4)  # how many cuts, and as many adds, a version carries
TRIES = 200        # random designs drawn; the one that measures a swap best is kept
LISTS = (0, 2, 5, 7, 10, 12, 15, 17)  # places in the sorted training lists, fixed before any result; four are screen.py's
APPLY, MARGIN = 4, 2.0
SEATS = (0, 1)


def lists():
    names = S.training()
    return [names[i] for i in LISTS]


def expected(deck, original, pool):
    """Copies of each card in the 20 nearest placed lists, weighted by shared cards, leaving out lists near the original."""
    pool = [c for c in pool if sum(original.values()) - X.overlap(original, c) > NEAR]
    nearest = sorted(((X.overlap(deck, c), i) for i, c in enumerate(pool)), reverse=True)[:NEIGHBOURS]
    total = sum(s for s, _ in nearest)
    expect = Counter()
    for s, i in nearest:
        for card, n in pool[i].items():
            expect[card] += s * n / total
    return expect


def propose(deck, expect, known, limit):
    """Cards to cut and known cards to add, one copy to a place. The revised proposer makes a card's second copy a
    proposal of its own, scored one lower than its first."""
    most = 3 if REVISED else 1
    cuts = [a for _, a, _ in sorted(((deck[a] - expect[a] - n, a, n) for a in deck for n in range(min(deck[a], most))), reverse=True)[:CUTS]]
    adds = [b for _, b, _ in sorted(((expect[b] - deck[b] - n, b, n) for b in expect if b in known and b not in cuts
                                     for n in range(min(limit.get(b, 3) - deck[b], most))), reverse=True)[:ADDS]]
    return cuts, adds


def matrix(versions, cuts, adds):
    x = np.zeros((len(versions), cuts + adds))
    for v, (out, into) in enumerate(versions):
        x[v, list(out)] = 1
        x[v, [cuts + j for j in into]] = 1
    return x


def swap_variance(versions, cuts, adds):
    """Mean variance of a cut + add estimate, in units of one version's noise."""
    a = np.column_stack([matrix(versions, cuts, adds), np.ones(len(versions))])
    p = np.linalg.pinv(a.T @ a)
    return float(np.mean([p[i, i] + p[cuts + j, cuts + j] + 2 * p[i, cuts + j] for i in range(cuts) for j in range(adds)]))


def draw_versions(name, cuts, adds):
    """Version 0 carries nothing. The rest are the best of TRIES random designs, a function of the list's name alone."""
    rng = random.Random(f"m4-screen-factors:{name}")
    best = None
    for _ in range(TRIES):
        versions, seen = [((), ())], {((), ())}
        while len(versions) < VERSIONS:
            k = min(rng.choice(SIZES), cuts, adds)
            v = (tuple(sorted(rng.sample(range(cuts), k))), tuple(sorted(rng.sample(range(adds), k))))
            if v not in seen:
                seen.add(v)
                versions.append(v)
        spread = swap_variance(versions, cuts, adds)
        if best is None or spread < best[0]:
            best = (spread, versions)
    return best[1], best[0]


def apply(main, cuts, adds):
    out = list(main)
    for a, b in zip(cuts, adds):
        out[out.index(a)] = b
    return out


def artwork_base():
    """{alternate-artwork id: the id of the card it pictures}. Production counts the two as one card."""
    import sqlite3
    rows = sqlite3.connect(str(deck_registry.DB)).execute("select id,alias from datas")
    return {code: alias for code, alias in rows if deck_registry.is_artwork(code, alias)}


def design():
    made, planted = S.variants()
    base = artwork_base() if REVISED else {}

    def count(cards):
        out = Counter()
        for card, n in Counter(cards).items():
            out[base.get(card, card)] += n
        return out

    pool = [count(c.elements()) for c in X.corpus()]
    known = {int(k) for k in json.loads(deck_registry.IDENTITY.read_text())["known"]}
    codes = deck_registry.load_codes()[1]
    known = {base.get(codes[i], codes[i]) for i in known if i in codes}
    limit = {base.get(r["code"], r["code"]): r["limit"] for r in json.loads((ROOT / "assets/edison/legality.json").read_text())["restrictions"]}
    out = {}
    for name in lists():
        main, extra = made[name][LEVEL]
        deck, original = count(main), count(made[name]["0"][0])
        cuts, adds = propose(deck, expected(deck, original, pool), known, limit)
        held = Counter(main)  # a cut names the id the list holds, which may be an artwork's
        for n, a in enumerate(cuts):
            cuts[n] = next(c for c in main if base.get(c, c) == a and held[c] > 0)
            held[cuts[n]] -= 1
        versions, spread = draw_versions(name, len(cuts), len(adds))
        wrong = {new for _, new in planted[name].get(LEVEL, [])}  # an undamaged list has neither
        right = {old for old, _ in planted[name].get(LEVEL, [])}
        out[name] = {"cuts": cuts, "adds": adds, "cut_is_planted": [a in wrong for a in cuts], "add_was_replaced": [b in right for b in adds],
                     "planted": sorted(wrong), "replaced": sorted(right), "versions": versions, "swap_variance_in_version_noise": round(spread, 4),
                     "main": main, "extra": extra}
    return out


def build():
    plan = design()
    DECKS.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, d in plan.items():
        for v, (out, into) in enumerate(d["versions"]):
            path = DECKS / f"f{TAG}_{name}_{v:02d}.ydk"
            X.write_deck(path, apply(d["main"], [d["cuts"][i] for i in out], [d["adds"][j] for j in into]), d["extra"])
            paths[f"f{TAG}_{name}_{v:02d}"] = str(path)
    X.check_legal([Path(p) for p in paths.values()])
    EXTRA.write_text(json.dumps(paths, indent=1) + "\n")
    DESIGN.write_text(json.dumps(plan, indent=1) + "\n")
    print(json.dumps({name: {"cuts": len(d["cuts"]), "planted_among_them": f'{sum(d["cut_is_planted"])} of {len(d["planted"])}',
                             "adds": len(d["adds"]), "replaced_cards_among_them": f'{sum(d["add_was_replaced"])} of {len(d["replaced"])}',
                             "versions": len(d["versions"]), "swap_variance_in_version_noise": d["swap_variance_in_version_noise"]} for name, d in plan.items()}, indent=1))


def cells():
    """key -> job. Every version of a list shares a pairing's seeds; the network rotates by opponent."""
    names = S.training()
    plan = json.loads(DESIGN.read_text())
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for i, name in enumerate(lists()):
        for v in range(len(plan[name]["versions"])):
            deck = f"f{TAG}_{name}_{v:02d}"
            for j, opponent in enumerate(names):
                spec = specs[f"v2:{B.OPTIMIZERS[j % 3]}"]
                for seat in SEATS:
                    out[f"{name}|{v}|{opponent}|{seat}"] = {"deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                                                            "seed": SEED + GAMES * (21 * i + j), "games": GAMES, "policies": [spec, spec]}
    return out


def fit(x, y):
    return np.linalg.lstsq(np.column_stack([x, np.ones(len(y))]), y, rcond=None)[0][:-1]


def analyze():
    names = S.training()
    plan = json.loads(DESIGN.read_text())
    results, _ = read_journal(JOURNAL)
    rng = np.random.default_rng(SEED)
    kept = json.loads(REPORT.read_text()).get("confirmation_on_the_sensitivity_seeds") if REPORT.exists() else None
    out, repaired = {"games_per_version": 42 * GAMES, "lists": {}}, {}
    for name in lists():
        d = plan[name]
        nc, na = len(d["cuts"]), len(d["adds"])
        score = np.zeros((len(d["versions"]), 42))
        for v in range(len(d["versions"])):
            for j, opponent in enumerate(names):
                for seat in SEATS:
                    result = results.get(f"{name}|{v}|{opponent}|{seat}")
                    if result is None or result.get("status") != "PASS":
                        raise SystemExit("cells are missing or void")
                    score[v, 2 * j + seat] = np.mean([duel["winner"] == seat for duel in result["duels"]])
        x = matrix(d["versions"], nc, na)
        point = fit(x, score.mean(axis=1))
        boot = np.array([fit(x, score[:, rng.integers(0, 42, 42)].mean(axis=1)) for _ in range(2000)])
        # Only cut + add sums mean anything. For the tables each cut is shown with the average add, and each add with the average cut.
        cut_value, add_value = point[:nc] + point[nc:].mean(), point[nc:] + point[:nc].mean()
        cut_error = (boot[:, :nc] + boot[:, nc:].mean(axis=1, keepdims=True)).std(axis=0)
        add_error = (boot[:, nc:] + boot[:, :nc].mean(axis=1, keepdims=True)).std(axis=0)
        by_cut, by_add = list(np.argsort(-point[:nc])), list(np.argsort(-point[nc:]))
        chosen = []
        for i, j in zip(by_cut[:APPLY], by_add[:APPLY]):
            estimate, error = point[i] + point[nc + j], (boot[:, i] + boot[:, nc + j]).std()
            if estimate <= MARGIN * error:
                break
            chosen.append({"cut": d["cuts"][i], "add": d["adds"][j], "estimate": round(float(estimate), 4), "standard_error": round(float(error), 4),
                           "cut_is_planted": d["cut_is_planted"][i], "add_was_replaced": d["add_was_replaced"][j]})
        repaired[name] = {"main": apply(d["main"], [c["cut"] for c in chosen], [c["add"] for c in chosen]), "extra": d["extra"]}
        pairs = np.array([[(boot[:, i] + boot[:, nc + j]).std() for j in range(na)] for i in range(nc)])
        out["lists"][name] = {
            "games": int(score.size * GAMES), "score_of_the_damaged_list_here": round(float(score[0].mean()), 4), "spread_of_version_scores": round(float(score.mean(axis=1).std()), 4),
            "swaps_covered": nc * na, "mean_standard_error_of_a_swap": round(float(pairs.mean()), 4),
            "left_out_version_error": round(X.left_out_error(x, score.mean(axis=1)), 4),
            "cuts": [{"card": d["cuts"][i], "planted": d["cut_is_planted"][i], "versions_carrying_it": int(x[:, i].sum()), "value_with_the_average_add": round(float(cut_value[i]), 4),
                      "standard_error": round(float(cut_error[i]), 4), "rank": by_cut.index(i) + 1} for i in range(nc)],
            "adds": [{"card": d["adds"][j], "was_replaced": d["add_was_replaced"][j], "versions_carrying_it": int(x[:, nc + j].sum()), "value_with_the_average_cut": round(float(add_value[j]), 4),
                      "standard_error": round(float(add_error[j]), 4), "rank": by_add.index(j) + 1} for j in range(na)],
            "planted_cards": len(d["planted"]), "planted_cards_proposed_as_cuts": sum(d["cut_is_planted"]),
            "ranks_of_planted_cards_among_the_cuts": sorted(by_cut.index(i) + 1 for i in range(nc) if d["cut_is_planted"][i]),
            "replaced_cards": len(d["replaced"]), "replaced_cards_proposed_as_adds": sum(d["add_was_replaced"]),
            "ranks_of_replaced_cards_among_the_adds": sorted(by_add.index(j) + 1 for j in range(na) if d["add_was_replaced"][j]),
            "applied": chosen, "sum_of_the_applied_estimates": round(float(sum(c["estimate"] for c in chosen)), 4),
            "applied_cuts_that_are_planted": sum(c["cut_is_planted"] for c in chosen), "applied_adds_that_were_replaced": sum(c["add_was_replaced"] for c in chosen)}
    (OUT / "repaired.json").write_text(json.dumps(repaired, indent=1) + "\n")
    if kept:  # the confirmation games do not depend on anything recomputed here
        out["confirmation_on_the_sensitivity_seeds"] = kept
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({name: {k: v for k, v in entry.items() if k not in ("cuts", "adds", "applied")} for name, entry in out["lists"].items()}, indent=1))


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
                    deck = f"rf{TAG}_{name}"
                    out[f"{name}|r|{opponent}|{seat}|{k}"] = {"deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                                                              "seed": S.SEED + S.GAMES * (21 * i + j), "games": S.GAMES, "policies": [specs[f"v2:{k}"], specs[f"v2:{k}"]]}
    return out


def confirm(workers):
    repaired = json.loads((OUT / "repaired.json").read_text())
    paths = {}
    for name, d in repaired.items():
        path = DECKS / f"rf{TAG}_{name}.ydk"
        X.write_deck(path, d["main"], d["extra"])
        paths[f"rf{TAG}_{name}"] = str(path)
    X.check_legal([Path(p) for p in paths.values()])
    extra = OUT / "repaired-decks.json"
    extra.write_text(json.dumps(paths, indent=1) + "\n")
    jobs = confirm_cells()
    X.play(jobs, CONFIRM, extra, workers)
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
            for level, source in {"r": results, "0": before, LEVEL: before}.items():
                result = source[f"{name}|{level}|{opponent}|{seat}|{k}"]
                if result.get("status") != "PASS":
                    raise SystemExit("cells are missing or void")
                cell[level].append(np.mean([duel["winner"] == int(seat) for duel in result["duels"]]))
        r, o, d = (np.array(cell[x]) for x in ("r", "0", LEVEL))
        gain = [(r - d)[rng.integers(0, len(r), len(r))].mean() for _ in range(5000)]
        short = [(r - o)[rng.integers(0, len(r), len(r))].mean() for _ in range(5000)]
        entry = report["lists"][name]
        summary[name] = {"games_each": len(r) * S.GAMES, "undamaged": round(float(o.mean()), 4), "damaged": round(float(d.mean()), 4), "repaired": round(float(r.mean()), 4),
                         "repaired_minus_damaged": round(float((r - d).mean()), 4), "range": [round(float(np.percentile(gain, 2.5)), 4), round(float(np.percentile(gain, 97.5)), 4)],
                         "repaired_minus_undamaged": round(float((r - o).mean()), 4), "range_against_undamaged": [round(float(np.percentile(short, 2.5)), 4), round(float(np.percentile(short, 97.5)), 4)],
                         "applied": len(entry["applied"]), "sum_of_the_applied_estimates": entry["sum_of_the_applied_estimates"]}
    report["confirmation_on_the_sensitivity_seeds"] = summary
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("build", "run", "analyze", "confirm"))
    parser.add_argument("--workers", type=int, default=15)
    parser.add_argument("--level", choices=sorted(SEEDS), default="k3")
    args = parser.parse_args()
    use(args.level)
    if args.command == "build":
        build()
    elif args.command == "run":
        X.play(cells(), JOURNAL, EXTRA, args.workers)
    elif args.command == "analyze":
        analyze()
    else:
        confirm(args.workers)


if __name__ == "__main__":
    main()
