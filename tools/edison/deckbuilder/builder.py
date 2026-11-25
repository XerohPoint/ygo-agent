#!/usr/bin/env python3
"""M4 deck builder, stage 1: repeated rounds over known cards, each gated by play on seeds its screening did not use.

One round, for each list still being built:

  build     propose 8 cuts and 8 adds from the nearest placed lists (screen_factors.py's revised proposer), write 48
            versions that each carry 2 to 4 of each, and check every version with production legality
  screen    every version meets every training list in both seats on shared seeds, 672 games a version, the retrained
            network rotating by opponent and playing both sides
  pick      regress version score on the cuts and adds carried; pair best cut with best add, up to 4 pairs, while a
            pair's estimate exceeds twice its standard error. That is the candidate
  confirm   the candidate and the current list on a second block of seeds with all three networks, 1,008 games each
            unless the study names another size.
            The candidate replaces the current list only if the whole 95% range of its gain is above zero. A list
            whose round picks nothing, or whose candidate is not confirmed, is finished.

A study names its starting lists and two seed blocks 10,000 apart, one for screening and one for confirmation. Round n
uses 10,000 seeds from each, starting 20,000 * (n - 1) further on, so no two rounds and no two steps share a seed. The
proposer never sees a placed list within 3 Main Deck cards of a study list's original.

The 95% range resamples a list's 42 pairing cells. Both seats of a pairing share seeds, so the cells might not be
independent; on the 24 confirmations of screen_factors.py the two seats' changes correlate at -0.02 and resampling the
21 opponents instead gives the same standard error (ratio 0.97), so cells are kept.

dev-k3-second's first round compared the bound with zero unrounded. Two lists had a bound of exactly zero: floating-point
residue accepted Hero Frog (4e-18) and refused Frog Monarch (-1e-17). The bound is now rounded to six places first, which
refuses both; that round's record stands as played.

The studies named in this file are development studies. exit_test.py adds the two studies of the predeclared exit test.

  python tools/edison/deckbuilder/builder.py STUDY init
  python tools/edison/deckbuilder/builder.py STUDY build | screen | pick | confirm     (one round, in this order)
  python tools/edison/deckbuilder/builder.py STUDY report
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
import screen_factors as F  # noqa: E402
import stage_b as B  # noqa: E402
from stage_a import read_journal  # noqa: E402
import decks as deck_registry  # noqa: E402

F.REVISED = True  # artwork ids count as one card, and a second copy can be proposed
BLOCK = 10000     # seeds a round owns in each of a study's two blocks
MIN_FACTORS = 4   # fewer proposed cuts or adds than this cannot fill 48 distinct versions
KEEP = 0.0        # a candidate is kept when the lower end of its gain's 95% range is above this
SEATS = (0, 1)

# start: where round 1's lists come from. ("level", x) is the sensitivity study's version x of each list;
# ("screen_factors", x) is the list screen_factors.py --level x ended with, so that this study's first round is a second;
# ("damage", tag, count) is a fresh draw of count planted cards. A study may also name "out", "report", "confirm_seeds"
# and "cap". exit_test.py adds the exit test's two studies.
STUDIES = {
    "dev-k3-second": {"lists": F.LISTS, "start": ("screen_factors", "k3"), "screen_seed": 89880000, "confirm_seed": 89890000},
}


class Study:
    def __init__(self, name):
        self.name, self.spec = name, STUDIES[name]
        self.out = Path(self.spec["out"]) if "out" in self.spec else S.OUT.parent / "builder" / name
        self.state_path = self.out / "state.json"
        self.report = Path(self.spec["report"]) if "report" in self.spec else ROOT / f"tests/edison/reports/m4-evidence-2026-11-17/builder-{name}.json"
        self.confirm_seeds = self.spec.get("confirm_seeds", S.GAMES)  # seeds a pairing; every network plays them all
        self.cap = self.spec.get("cap")                               # rounds a list may take, or None
        training = S.training()
        self.lists = [training[i] for i in self.spec["lists"]]

    def state(self):
        return json.loads(self.state_path.read_text())

    def save(self, state):
        fresh = self.state_path.with_suffix(".new")
        fresh.write_text(json.dumps(state, indent=1) + "\n")
        fresh.replace(self.state_path)

    def seed(self, block, n, offset, games):
        """The first seed of a cell in round n. A round's cells must stay inside the 10,000 seeds it owns."""
        if not (0 <= offset and offset + games <= BLOCK):
            raise SystemExit("a cell would leave its round's seed block")
        return self.spec[block] + 2 * BLOCK * (n - 1) + offset

    def round_dir(self, n):
        return self.out / f"round-{n:02d}"

    def active(self, state):
        return [name for name in self.lists if state["lists"][name]["building"]]


def damage(made, name, tag, count):
    """The list with count Main Deck places given known, unrestricted cards it does not play, taken from the other
    training lists. A function of the lists, the tag and the count. An artwork counts as the card it pictures."""
    base = F.artwork_base()
    codes = deck_registry.load_codes()[1]
    known = {codes[int(k)] for k in json.loads(deck_registry.IDENTITY.read_text())["known"] if int(k) in codes}
    restricted = {base.get(r["code"], r["code"]) for r in json.loads((ROOT / "assets/edison/legality.json").read_text())["restrictions"]}
    main, extra = made[name]["0"]
    held = {base.get(c, c) for c in main + extra}
    others = sorted({c for other in made if other != name for c in made[other]["0"][0]
                     if c in known and base.get(c, c) not in restricted and base.get(c, c) not in held})
    rng = random.Random(f"{tag}:{name}")
    places, picks = rng.sample(range(len(main)), count), rng.sample(others, count)
    new = list(main)
    for place, pick_ in zip(places, picks):
        new[place] = pick_
    return new, [[main[place], new[place]] for place in places]


def init(study):
    made, _ = S.variants()
    kind, level = study.spec["start"][:2]
    if kind == "screen_factors":
        F.use(level)
        ended = json.loads((F.OUT / "repaired.json").read_text())
        F.REVISED = True
    lists = {}
    for name in study.lists:
        planted = []
        if kind == "screen_factors":
            main, extra = ended[name]["main"], ended[name]["extra"]
        elif kind == "damage":
            (main, planted), extra = damage(made, name, level, study.spec["start"][2]), made[name]["0"][1]
        else:
            main, extra = made[name][level]
        lists[name] = {"main": main, "extra": extra, "original": made[name]["0"][0], "start": list(main), "building": True, "rounds": []}
        if kind == "damage":
            lists[name]["planted"] = planted
    study.out.mkdir(parents=True, exist_ok=True)
    if study.state_path.exists():
        raise SystemExit("this study has a state already")
    study.save({"study": study.name, "rounds_done": 0, "lists": lists})
    print(json.dumps({"study": study.name, "lists": len(lists), "start": study.spec["start"]}))


class Proposer:
    """Cuts and adds for a list from the nearest placed lists, an artwork counted as the card it pictures. pool[k] is the
    corpus manifest's k-th list."""

    def __init__(self):
        self.base = F.artwork_base()
        self.pool = [self.count(c.elements()) for c in X.corpus()]
        codes = deck_registry.load_codes()[1]
        self.known = {self.base.get(codes[int(k)], codes[int(k)]) for k in json.loads(deck_registry.IDENTITY.read_text())["known"] if int(k) in codes}
        self.limit = {self.base.get(r["code"], r["code"]): r["limit"] for r in json.loads((ROOT / "assets/edison/legality.json").read_text())["restrictions"]}

    def count(self, cards):
        out = Counter()
        for card, copies in Counter(cards).items():
            out[self.base.get(card, card)] += copies
        return out

    def __call__(self, main, original, deny=()):
        """deny: places in the pool to leave out, beyond the lists near the original that are always left out."""
        pool = [c for k, c in enumerate(self.pool) if k not in deny] if deny else self.pool
        deck = self.count(main)
        cuts, adds = F.propose(deck, F.expected(deck, self.count(original), pool), self.known, self.limit)
        held = Counter(main)  # a cut names the id the list holds, which may be an artwork's
        for i, a in enumerate(cuts):
            cuts[i] = next(c for c in main if self.base.get(c, c) == a and held[c] > 0)
            held[cuts[i]] -= 1
        return cuts, adds


def build(study):
    state = study.state()
    n = state["rounds_done"] + 1
    here = study.round_dir(n)
    if (here / "design.json").exists():
        raise SystemExit(f"round {n} is built already")
    if not study.active(state):
        raise SystemExit("every list is finished")
    (here / "decks").mkdir(parents=True, exist_ok=True)
    proposer = Proposer()
    plan, paths = {}, {}
    for name in study.active(state):
        entry = state["lists"][name]
        main = entry["main"]
        cuts, adds = proposer(main, entry["original"])
        if min(len(cuts), len(adds)) < MIN_FACTORS:
            entry["building"] = False
            entry["rounds"].append({"round": n, "applied": [], "accepted": False, "reason": "too few proposals to screen"})
            continue
        versions, spread = F.draw_versions(f"{study.name}:{n}:{name}", len(cuts), len(adds))
        plan[name] = {"cuts": cuts, "adds": adds, "versions": versions, "swap_variance_in_version_noise": round(spread, 4), "main": main, "extra": entry["extra"]}
        for v, (out, into) in enumerate(versions):
            deck_name = f"b_{study.name}_{n}_{name}_{v:02d}"
            path = here / "decks" / f"{deck_name}.ydk"
            X.write_deck(path, F.apply(main, [cuts[i] for i in out], [adds[j] for j in into]), entry["extra"])
            paths[deck_name] = str(path)
    X.check_legal([Path(p) for p in paths.values()])
    (here / "decks.json").write_text(json.dumps(paths, indent=1) + "\n")
    study.save(state)  # records any list that had too few proposals, before the design that leaves it out exists
    (here / "design.json").write_text(json.dumps(plan, indent=1) + "\n")
    print(json.dumps({"round": n, "lists": len(plan), "versions": len(paths), "all_production_legal": True}))


def screen_cells(study, n):
    names = S.training()
    plan = json.loads((study.round_dir(n) / "design.json").read_text())
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for name in plan:
        i = study.lists.index(name)
        for v in range(len(plan[name]["versions"])):
            deck = f"b_{study.name}_{n}_{name}_{v:02d}"
            for j, opponent in enumerate(names):
                spec = specs[f"v2:{B.OPTIMIZERS[j % 3]}"]
                for seat in SEATS:
                    out[f"{name}|{v}|{opponent}|{seat}"] = {"deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                                                            "seed": study.seed("screen_seed", n, F.GAMES * (21 * i + j), F.GAMES), "games": F.GAMES, "policies": [spec, spec]}
    return out


def pick(study):
    state = study.state()
    n = state["rounds_done"] + 1
    here = study.round_dir(n)
    names = S.training()
    if (here / "confirm.jsonl").exists():
        raise SystemExit(f"round {n}'s candidates are being confirmed already; its pick stands")
    plan = json.loads((here / "design.json").read_text())
    results, _ = read_journal(here / "cells.jsonl")
    rng = np.random.default_rng(study.seed("screen_seed", n, 0, 0))
    out, paths = {}, {}
    for name, d in plan.items():
        nc = len(d["cuts"])
        score = np.zeros((len(d["versions"]), 42))
        for v in range(len(d["versions"])):
            for j, opponent in enumerate(names):
                for seat in SEATS:
                    result = results.get(f"{name}|{v}|{opponent}|{seat}")
                    if result is None or result.get("status") != "PASS":
                        raise SystemExit("screening cells are missing or void")
                    score[v, 2 * j + seat] = np.mean([duel["winner"] == seat for duel in result["duels"]])
        x = F.matrix(d["versions"], nc, len(d["adds"]))
        point = F.fit(x, score.mean(axis=1))
        boot = np.array([F.fit(x, score[:, rng.integers(0, 42, 42)].mean(axis=1)) for _ in range(2000)])
        by_cut, by_add = list(np.argsort(-point[:nc])), list(np.argsort(-point[nc:]))
        chosen = []
        for i, j in zip(by_cut[:F.APPLY], by_add[:F.APPLY]):
            estimate, error = point[i] + point[nc + j], (boot[:, i] + boot[:, nc + j]).std()
            if estimate <= F.MARGIN * error:
                break
            chosen.append({"cut": d["cuts"][i], "add": d["adds"][j], "estimate": round(float(estimate), 4), "standard_error": round(float(error), 4)})
        candidate = F.apply(d["main"], [c["cut"] for c in chosen], [c["add"] for c in chosen])
        out[name] = {"score_of_the_current_list_here": round(float(score[0].mean()), 4), "left_out_version_error": round(X.left_out_error(x, score.mean(axis=1)), 4),
                     "cuts": [{"card": d["cuts"][i], "value": round(float(point[i] + point[nc:].mean()), 4), "rank": by_cut.index(i) + 1} for i in range(nc)],
                     "adds": [{"card": d["adds"][j], "value": round(float(point[nc + j] + point[:nc].mean()), 4), "rank": by_add.index(j) + 1} for j in range(len(d["adds"]))],
                     "applied": chosen, "sum_of_the_applied_estimates": round(float(sum(c["estimate"] for c in chosen)), 4), "candidate": candidate}
        if chosen:
            for which, main in (("current", d["main"]), ("candidate", candidate)):
                deck_name = f"b_{study.name}_{n}_{name}_{which}"
                path = here / "decks" / f"{deck_name}.ydk"
                X.write_deck(path, main, d["extra"])
                paths[deck_name] = str(path)
    X.check_legal([Path(p) for p in paths.values()])
    (here / "confirm-decks.json").write_text(json.dumps(paths, indent=1) + "\n")
    (here / "pick.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({name: {"applied": len(e["applied"]), "sum_of_the_applied_estimates": e["sum_of_the_applied_estimates"]} for name, e in out.items()}, indent=1))


def confirm_cells(study, n):
    names = S.training()
    picked = json.loads((study.round_dir(n) / "pick.json").read_text())
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for name, entry in picked.items():
        if not entry["applied"]:
            continue
        i = study.lists.index(name)
        for which in ("current", "candidate"):
            deck = f"b_{study.name}_{n}_{name}_{which}"
            for j, opponent in enumerate(names):
                for seat in SEATS:
                    for k in B.OPTIMIZERS:
                        out[f"{name}|{which}|{opponent}|{seat}|{k}"] = {
                            "deck0": deck if seat == 0 else opponent, "deck1": opponent if seat == 0 else deck,
                            "seed": study.seed("confirm_seed", n, study.confirm_seeds * (21 * i + j), study.confirm_seeds), "games": study.confirm_seeds,
                            "policies": [specs[f"v2:{k}"], specs[f"v2:{k}"]]}
    return out


def accept(study):
    """Read the confirmation games, decide each list, and close the round."""
    state = study.state()
    n = state["rounds_done"] + 1
    here = study.round_dir(n)
    names = S.training()
    picked = json.loads((here / "pick.json").read_text())
    results, _ = read_journal(here / "confirm.jsonl")
    rng = np.random.default_rng(study.seed("confirm_seed", n, 0, 0))
    for name, entry in picked.items():
        record = {"round": n, "applied": entry["applied"], "sum_of_the_applied_estimates": entry["sum_of_the_applied_estimates"]}
        if entry["applied"]:
            cell = {}
            for which in ("current", "candidate"):
                rows = []
                for opponent in names:
                    for seat in SEATS:
                        duels = []
                        for k in B.OPTIMIZERS:
                            result = results.get(f"{name}|{which}|{opponent}|{seat}|{k}")
                            if result is None or result.get("status") != "PASS":
                                raise SystemExit("confirmation cells are missing or void")
                            duels += [duel["winner"] == seat for duel in result["duels"]]
                        rows.append(np.mean(duels))
                cell[which] = np.array(rows)
            diff = cell["candidate"] - cell["current"]
            boot = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(5000)]
            low, high = float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
            record.update({"current": round(float(cell["current"].mean()), 4), "candidate": round(float(cell["candidate"].mean()), 4),
                           "confirmed_gain": round(float(diff.mean()), 4), "range": [round(low, 4), round(high, 4)], "accepted": round(low, 6) > KEEP})  # a bound of zero is not above it
        else:
            record["accepted"] = False
        listed = state["lists"][name]
        listed["rounds"].append(record)
        if record["accepted"]:
            listed["main"] = entry["candidate"]
        if not record["accepted"] or (study.cap is not None and n >= study.cap):
            listed["building"] = False
    state["rounds_done"] = n
    study.save(state)
    print(json.dumps({name: state["lists"][name]["rounds"][-1] for name in picked}, indent=1))


def report(study):
    state = study.state()
    base = F.artwork_base()

    def count(cards):  # an artwork id is the card it pictures
        return Counter(base.get(card, card) for card in cards)

    out = {"study": study.name, "start": study.spec["start"], "rounds_done": state["rounds_done"], "lists": {}}
    for name, entry in state["lists"].items():
        changed = sum((count(entry["start"]) - count(entry["main"])).values())
        out["lists"][name] = {"rounds": entry["rounds"], "still_building": entry["building"], "cards_changed_from_the_start": changed,
                              "cards_differing_from_the_original": sum((count(entry["original"]) - count(entry["main"])).values()), "main": entry["main"]}
    study.report.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({name: {k: v for k, v in e.items() if k != "main"} for name, e in out["lists"].items()}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("study", choices=sorted(STUDIES))
    parser.add_argument("command", choices=("init", "build", "screen", "pick", "confirm", "report"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    study = Study(args.study)
    if args.command == "init":
        init(study)
    elif args.command == "build":
        build(study)
    elif args.command == "screen":
        n = study.state()["rounds_done"] + 1
        X.play(screen_cells(study, n), study.round_dir(n) / "cells.jsonl", study.round_dir(n) / "decks.json", args.workers)
    elif args.command == "pick":
        pick(study)
    elif args.command == "confirm":
        n = study.state()["rounds_done"] + 1
        jobs = confirm_cells(study, n)
        if jobs:
            X.play(jobs, study.round_dir(n) / "confirm.jsonl", study.round_dir(n) / "confirm-decks.json", args.workers)
        accept(study)
    else:
        report(study)


if __name__ == "__main__":
    main()
