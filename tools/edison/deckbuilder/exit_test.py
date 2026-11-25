#!/usr/bin/env python3
"""M4 exit test: docs/edison-m4-protocol.md.

Two builds of each of the 13 training lists no builder study touched, by builder.py at the protocol's settings:

  recover     from the list with three planted known cards, a fresh draw
  undamaged   from the list as published

then one evaluation of every original, damaged and built list on seeds no step has read, and the verdict.

  starts      write the 26 starting lists, check each with production legality and count its proposals. No games
  freeze      hash the protocol and every file the test runs into m4-exit-manifest.json. Refuses once a round exists
  build       play both arms round by round until every build is finished (resumable)
  final       play the final evaluation (resumable)
  transfer    the built lists with M1's networks and with the heuristic (resumable)
  analyze     the verdict and the readings
  retry       mark void results so that the next run replays each cell once on its own seeds. Not while a step is playing

--rehearsal runs every step at a small size on two development lists and development seeds, under its own directory
and with no manifest. Its numbers mean nothing.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sqlite3  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/learner")]
import sensitivity as S  # noqa: E402
import screen as X  # noqa: E402
import screen_factors as F  # noqa: E402
import builder as Bd  # noqa: E402
import stage_b as B  # noqa: E402
from stage_a import git, read_journal, repair_journal, sha, text_sha  # noqa: E402
import decks as deck_registry  # noqa: E402

LISTS = (1, 3, 4, 6, 8, 9, 11, 13, 14, 16, 18, 19, 20)  # the training lists no builder study touched
TAG, PLANTED = "m4-exit", 3
CAP = 2                # rounds a build may take
CONFIRM_SEEDS = 24     # seeds a pairing in a round's confirmation; each of the three networks plays them all
FINAL_SEEDS = 24       # the same for the final evaluation
SEEDS = {"recover": (90400000, 90410000), "undamaged": (90600000, 90610000), "final": 90700000, "transfer": 90720000}
RECOVER_BAR, HARM_BAR, HARM_LISTS = -0.02, -0.01, 1
CELL_RESAMPLES = 5000
TRANSFER_GAMES = S.GAMES  # games a pairing for each M1 network in the transfer reading; the heuristic plays three times as many
PREFIX = "exit"
OUT = B.BUILD.parent / "edison-m4-exit"
REPORT = ROOT / "tests/edison/reports/m4-exit/m4-exit.json"
MANIFEST = HERE / "m4-exit-manifest.json"
REHEARSAL = False
WHICH = ("O", "D", "R", "U")  # original, damaged, built from damaged, built from the original
REFUSED = "refused.json"  # under OUT: written when production legality refuses a deck a build wrote
DEPENDS = ("docs/edison-m4-protocol.md", "tools/edison/deckbuilder/exit_test.py", "tools/edison/deckbuilder/builder.py",
           "tools/edison/deckbuilder/screen_factors.py", "tools/edison/deckbuilder/screen.py", "tools/edison/deckbuilder/sensitivity.py",
           "tools/edison/heldout/stage_b.py", "tools/edison/heldout/stage_a.py", "tools/edison/heldout/m3b-checkpoints.json",
           "tools/edison/learner/actor.py", "tools/edison/learner/decks.py", "tools/edison/learner/obs.py", "tools/edison/learner/net.py",
           "tools/edison/learner/codes_v1.txt", "tools/edison/learner/codes_v2.txt", "tools/edison/learner/identity_v2.json",
           "ygoai/edison_policy.py", "assets/edison/legality.json", "assets/edison/corpus/manifest.json",
           "tools/edison/pool_audit/validate_gauntlet.py")
CONSTANTS = ("LISTS", "TAG", "PLANTED", "CAP", "CONFIRM_SEEDS", "FINAL_SEEDS", "SEEDS", "RECOVER_BAR", "HARM_BAR", "HARM_LISTS", "CELL_RESAMPLES", "TRANSFER_GAMES")


def configure(rehearsal):
    """Register the two arms with the builder. A rehearsal shrinks everything and moves to development lists and seeds."""
    global LISTS, CAP, CONFIRM_SEEDS, FINAL_SEEDS, TRANSFER_GAMES, SEEDS, PREFIX, OUT, REPORT, REHEARSAL
    if rehearsal:
        REHEARSAL = True
        LISTS, CAP, CONFIRM_SEEDS, FINAL_SEEDS, TRANSFER_GAMES = (0, 5), 2, 2, 2, 1
        # Blocks 5,000 apart, which a rehearsal's few seeds fit; each arm's second round is 20,000 further on. 89320000 to 89369999.
        SEEDS = {"recover": (89320000, 89325000), "undamaged": (89330000, 89335000), "final": 89360000, "transfer": 89365000}
        PREFIX, OUT = "rehearsal", OUT.parent / "edison-m4-exit-rehearsal"
        REPORT = OUT / "m4-exit.json"
        # A pick from almost no games and a keep rule that keeps anything, so that round 2, the cap and every final deck are exercised.
        F.GAMES, F.MARGIN, Bd.KEEP = 2, 0.0, -1.0
    for arm, start in (("recover", ("damage", TAG, PLANTED)), ("undamaged", ("level", "0"))):
        Bd.STUDIES[f"{PREFIX}-{arm}"] = {"lists": LISTS, "start": start, "screen_seed": SEEDS[arm][0], "confirm_seed": SEEDS[arm][1],
                                         "confirm_seeds": CONFIRM_SEEDS, "cap": CAP, "out": str(OUT / arm), "report": str(OUT / f"builder-{arm}.json")}


def study(arm):
    return Bd.Study(f"{PREFIX}-{arm}")


def pilots():
    """The transfer reading's pilots: {pilot: [(player, games a cell)]}. A pairing owns as many seeds as the heuristic plays."""
    return {"m1": [(f"v1:{k}", TRANSFER_GAMES) for k in B.OPTIMIZERS], "heuristic": [("heuristic", TRANSFER_GAMES * len(B.OPTIMIZERS))]}


def lists():
    names = S.training()
    return [names[i] for i in LISTS]


def names_of(cards):
    db = sqlite3.connect(str(deck_registry.DB))
    return {int(c): (db.execute("select name from texts where id = ?", (int(c),)).fetchone() or [str(c)])[0] for c in cards}


# ---------------------------------------------------------------------------------------------------------------------
# Freezing


def corpus_sha():
    rows = json.loads((ROOT / "assets/edison/corpus/manifest.json").read_text())["lists"]
    return text_sha("\n".join(sha(ROOT / "assets/edison/corpus" / r["ydk"]) for r in rows))


def training_sha():
    registry = deck_registry.registry()
    return text_sha("\n".join(f"{name} {sha(Path(registry[name]))}" for name in S.training()))


def start_lists():
    """The 26 starting lists as the two states hold them."""
    out = {}
    for arm in ("recover", "undamaged"):
        state = study(arm).state()
        out[arm] = {name: {"start": e["start"], "extra": e["extra"], "original": e["original"], "planted": e.get("planted", [])} for name, e in state["lists"].items()}
    return out


def inputs():
    """Everything the test runs or reads, as stage_b.py's manifest took it: the simulator, its database and card scripts,
    the Python around it, the lists, the settings and the 26 starts. The networks are bound by the Stage B seal, a hashed file."""
    lua = hashlib.sha256()
    for path in sorted((ROOT / "scripts/script").resolve().glob("*.lua")):
        lua.update(path.name.encode() + b"\0" + path.read_bytes())
    wrapper = hashlib.sha256()
    for path in sorted((ROOT / "ygoenv/ygoenv").rglob("*.py")) + sorted((ROOT / "ygoai").glob("*.py")):
        wrapper.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes())
    return {"files": {path: sha(ROOT / path) for path in DEPENDS}, "corpus_lists_sha256": corpus_sha(), "training_lists_sha256": training_sha(),
            "native": sha(B.NATIVE), "database": sha(deck_registry.DB), "lua_scripts": lua.hexdigest(), "python_packages": wrapper.hexdigest(),
            "versions": B.versions(B.PYTHON), "networks_under": str(B.BUILD), "results_under": str(OUT),
            "starts_sha256": text_sha(json.dumps(start_lists(), sort_keys=True)),
            "constants": json.loads(json.dumps({name: globals()[name] for name in CONSTANTS})),
            "builder": {"cuts": F.CUTS, "adds": F.ADDS, "versions": F.VERSIONS, "neighbours": F.NEIGHBOURS, "near": F.NEAR, "sizes": list(F.SIZES),
                        "games": F.GAMES, "apply": F.APPLY, "margin": F.MARGIN, "block": Bd.BLOCK, "min_factors": Bd.MIN_FACTORS, "keep": Bd.KEEP}}


def played():
    return any(OUT.glob("*/round-*")) or (OUT / "final").exists() or (OUT / "transfer").exists()


def freeze():
    if REHEARSAL:
        raise SystemExit("a rehearsal has no manifest")
    if sha(B.NATIVE) != B.NATIVE_SHA:
        raise SystemExit("the native module is not the certified one")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("commit everything first: the manifest names one commit")
    if played():
        raise SystemExit("rounds or results exist already: a test that has begun can't be frozen again")
    MANIFEST.write_text(json.dumps({"commit": git("rev-parse", "HEAD"), "inputs": inputs()}, indent=1) + "\n")
    print(json.dumps({"commit": git("rev-parse", "HEAD"), "manifest": str(MANIFEST.relative_to(ROOT))}))


def check_frozen():
    """Before every batch of games and before the analysis: nothing tracked is uncommitted, and every file, list and
    setting is what the committed manifest names. HEAD is not pinned to the manifest's commit, since content is what is
    hashed; a later commit that touches none of it changes nothing the test runs."""
    if REHEARSAL:
        return
    if not MANIFEST.exists() or git("status", "--porcelain", "--", str(MANIFEST.relative_to(ROOT))):
        raise SystemExit("no committed manifest: freeze, and commit the manifest alone")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("uncommitted changes")
    then, now = json.loads(MANIFEST.read_text())["inputs"], inputs()
    changed = sorted(k for k in now if k != "files" and now[k] != then[k]) + sorted(p for p in now["files"] if now["files"][p] != then["files"].get(p))
    if changed:
        raise SystemExit(f"changed since the manifest: {changed}")


# ---------------------------------------------------------------------------------------------------------------------
# Building


def starts():
    """Create both arms' states, check the 26 starts with production legality and count what the proposer offers each."""
    for arm in ("recover", "undamaged"):
        if not study(arm).state_path.exists():
            Bd.init(study(arm))
    here = OUT / "starts"
    here.mkdir(parents=True, exist_ok=True)
    proposer, paths, out = Bd.Proposer(), [], {}
    for arm, per in start_lists().items():
        for name, e in per.items():
            path = here / f"{arm}_{name}.ydk"
            X.write_deck(path, e["start"], e["extra"])
            paths.append(path)
            cuts, adds = proposer(e["start"], e["original"])
            planted = [new for _, new in e["planted"]]
            out[f"{arm}|{name}"] = {"cuts": len(cuts), "adds": len(adds), "planted": planted, "differs_from_the_original_by": sum((Counter(e["original"]) - Counter(e["start"])).values())}
    X.check_legal(paths)
    few = sorted(k for k, v in out.items() if min(v["cuts"], v["adds"]) < Bd.MIN_FACTORS)
    print(json.dumps({"starts": len(paths), "all_production_legal": True, "starts_with_too_few_proposals": few, "per_start": out}, indent=1))


def legal_or_record(step, st):
    """Run a step that writes decks. Production legality refusing one of them fails the test: the refusal is recorded for
    the analysis, and the build stops for good."""
    try:
        step(st)
    except SystemExit as stop:
        if str(stop).startswith("not production legal"):
            (OUT / REFUSED).write_text(json.dumps({"study": st.name, "round": st.state()["rounds_done"] + 1, "refusal": str(stop)}, indent=1) + "\n")
        raise


def build(workers):
    if (OUT / REFUSED).exists():
        raise SystemExit("production legality refused a deck: the test has failed and is not resumed. Run analyze")
    for arm in ("recover", "undamaged"):
        st = study(arm)
        while st.active(st.state()):
            n = st.state()["rounds_done"] + 1
            here = st.round_dir(n)
            check_frozen()
            if not (here / "design.json").exists():
                legal_or_record(Bd.build, st)
            jobs = Bd.screen_cells(st, n)
            if jobs:
                X.play(jobs, here / "cells.jsonl", here / "decks.json", workers)
            check_frozen()
            if not (here / "pick.json").exists():
                legal_or_record(Bd.pick, st)
            jobs = Bd.confirm_cells(st, n)
            if jobs:
                X.play(jobs, here / "confirm.jsonl", here / "confirm-decks.json", workers)
            Bd.accept(st)
        Bd.report(st)


def retry():
    """Mark every void result as void in its journal, in one atomic rewrite, so that the reader no longer counts it and the
    next run replays the cell on its own seeds. A cell marked before is not replayed again: the test is INCOMPLETE. Run
    this only while no step is playing, since a journal being appended to would lose what is written meanwhile."""
    marked = {}
    for journal in sorted(OUT.rglob("*.jsonl")):
        repair_journal(journal)
        results, _ = read_journal(journal)
        void = {key for key, result in results.items() if result.get("status") != "PASS"}
        if not void:
            continue
        entries = [json.loads(line) for line in journal.read_text().splitlines() if line]
        twice = sorted(void & {e["key"] for e in entries if e["event"] == "void"})
        if twice:
            raise SystemExit(f"INCOMPLETE: void twice in {journal}: {twice[:5]}")
        for e in entries:
            if e["event"] == "result" and e["key"] in void:
                e["event"] = "void"
        fresh = journal.with_name(journal.name + ".new")
        fresh.write_text("".join(json.dumps(e) + "\n" for e in entries))
        fresh.replace(journal)
        marked[str(journal.relative_to(OUT))] = sorted(void)
    print(json.dumps({"marked_void": marked}, indent=1))


def voids():
    """Cells replayed after a void result, by journal."""
    out = {}
    for journal in sorted(OUT.rglob("*.jsonl")):
        keys = sorted(json.loads(line)["key"] for line in journal.read_text().splitlines() if line.startswith('{"event": "void"'))
        if keys:
            out[str(journal.relative_to(OUT))] = keys
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Final evaluation


def finals():
    """{list: {which: main}}, the Extra Deck, and which decks are another's twin and so are not played twice."""
    recover, undamaged = study("recover").state(), study("undamaged").state()
    if study("recover").active(recover) or study("undamaged").active(undamaged):
        raise SystemExit("a build is not finished")
    base, out = F.artwork_base(), {}
    for name in lists():
        r, u = recover["lists"][name], undamaged["lists"][name]
        if u["start"] != r["original"] or u["extra"] != r["extra"]:
            raise SystemExit(f"{name}: the two arms do not share an original")
        mains = {"O": r["original"], "D": r["start"], "R": r["main"], "U": u["main"]}
        same = {which: sorted(base.get(c, c) for c in main) for which, main in mains.items()}  # the same cards, artworks aside
        twin = {"R": "D" if same["R"] == same["D"] else None, "U": "O" if same["U"] == same["O"] else None}
        out[name] = {"mains": mains, "extra": r["extra"], "twin": twin}
    return out


def write_finals():
    here = OUT / "final/decks"
    here.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, entry in finals().items():
        for which in WHICH:
            path = here / f"x_{name}_{which}.ydk"
            X.write_deck(path, entry["mains"][which], entry["extra"])
            paths[f"x_{name}_{which}"] = str(path)
    X.check_legal([Path(p) for p in paths.values()])
    (OUT / "final/decks.json").write_text(json.dumps(paths, indent=1) + "\n")
    return OUT / "final/decks.json"


def final_cells():
    names = S.training()
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for i, (name, entry) in enumerate(finals().items()):
        for which in WHICH:
            if entry["twin"].get(which):
                continue
            for j, opponent in enumerate(names):
                for seat in F.SEATS:
                    for k in B.OPTIMIZERS:
                        out[f"{name}|{which}|{opponent}|{seat}|{k}"] = {
                            "deck0": f"x_{name}_{which}" if seat == 0 else opponent, "deck1": opponent if seat == 0 else f"x_{name}_{which}",
                            "seed": SEEDS["final"] + FINAL_SEEDS * (21 * i + j), "games": FINAL_SEEDS, "policies": [specs[f"v2:{k}"], specs[f"v2:{k}"]]}
    return out


def transfer_cells():
    names = S.training()
    specs = B.specs_from_seal(json.loads(B.SEAL.read_text()))
    out = {}
    for i, (name, entry) in enumerate(finals().items()):
        for which in ("O", "R", "U"):
            if which == "U" and entry["twin"]["U"]:
                continue
            for j, opponent in enumerate(names):
                for seat in F.SEATS:
                    for pilot, players in pilots().items():
                        for player, games in players:
                            out[f"{name}|{which}|{opponent}|{seat}|{pilot}|{player}"] = {
                                "deck0": f"x_{name}_{which}" if seat == 0 else opponent, "deck1": opponent if seat == 0 else f"x_{name}_{which}",
                                "seed": SEEDS["transfer"] + TRANSFER_GAMES * len(B.OPTIMIZERS) * (21 * i + j), "games": games, "policies": [specs[player], specs[player]]}
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Analysis


def above(value, bar):
    """Bounds are compared after rounding to six places, so that floating-point residue never decides a line. Every bound
    reaches here unrounded; the report's four-place figures are for reading."""
    return round(float(value), 6) > bar


def cell_scores(results, name, which, players, games):
    """A deck's win rate in each of its 42 pairing cells, over every player given. games: what each player's cell must hold."""
    out = []
    for opponent in S.training():
        for seat in F.SEATS:
            wins = total = 0
            for player in players:
                key = f"{name}|{which}|{opponent}|{seat}|{player}"
                result = results.get(key)
                if result is None or result.get("status") != "PASS" or len(result["duels"]) != games[player]:
                    raise SystemExit(f"INCOMPLETE: a cell is missing, void or short: {key}")
                wins += sum(duel["winner"] == seat for duel in result["duels"])
                total += len(result["duels"])
            out.append(wins / total)
    return np.array(out)


def spread(diff, rng):
    """A list's difference and its 95% range, resampling its pairing cells. Unrounded."""
    boot = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(CELL_RESAMPLES)]
    return float(diff.mean()), float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))


def over_lists(values):
    """An arm's figure: the mean over lists and its 95% range by Student's t, the lists being the sample. Unrounded."""
    from scipy import stats
    values = np.array(values)
    half = stats.t.ppf(0.975, len(values) - 1) * values.std(ddof=1) / np.sqrt(len(values))
    return float(values.mean()), float(values.mean() - half), float(values.mean() + half)


def shown(triple):
    return {"difference": round(triple[0], 4), "range": [round(triple[1], 4), round(triple[2], 4)]}


def differences(results, games, rng, pairs):
    """Per list and for the arm, each named difference between two of a list's decks. A deck that was not played because
    it is another's twin reads its twin's cells; the journal holds one of the two. games: {player: games a cell}.
    Returns what the report shows, and the unrounded figures the verdict reads."""
    per, means, raw = {}, {}, {}
    final = finals()
    used = sorted({w for pair in pairs.values() for w in pair})
    for name, entry in final.items():
        score = {}
        for which in used:
            twin = entry["twin"].get(which)
            source = twin if twin in used else which  # the transfer reading has no D, and plays R itself
            score[which] = cell_scores(results, name, source, list(games), games)
        per[name] = {w: round(float(s.mean()), 4) for w, s in score.items()}
        for label, (a, b) in pairs.items():
            raw[name, label] = spread(score[a] - score[b], rng)
            per[name][label] = shown(raw[name, label])
    for label in pairs:
        raw[label] = over_lists([raw[name, label][0] for name in final])
        means[label] = {"mean": round(raw[label][0], 4), "range": [round(raw[label][1], 4), round(raw[label][2], 4)],
                        "lists_with_a_range_above_zero": sum(above(raw[name, label][1], 0) for name in final),
                        "lists_with_a_range_below_zero": sum(above(-raw[name, label][2], 0) for name in final)}
    return per, means, raw


def build_readings():
    """What each build did: rounds, games, changes, planted cards, and how far screened estimates overstate."""
    out, cards = {}, set()
    base = F.artwork_base()

    def count(main):
        return Counter(base.get(c, c) for c in main)

    for arm in ("recover", "undamaged"):
        st = study(arm)
        state = st.state()
        for name, e in state["lists"].items():
            planted = Counter(new for _, new in e.get("planted", []))
            proposed, games, checked = Counter(), 0, 0
            for n in range(1, state["rounds_done"] + 1):
                here = st.round_dir(n)
                if not (here / "design.json").exists():
                    continue
                design = json.loads((here / "design.json").read_text()).get(name)
                if design:
                    proposed.update(set(design["cuts"]) & set(planted))
                    games += len(design["versions"]) * 42 * F.GAMES
                    checked += len(design["versions"])
            rounds = []
            for r in e["rounds"]:
                if r["applied"]:
                    games += 2 * 42 * CONFIRM_SEEDS * len(B.OPTIMIZERS)
                    checked += 2
                rounds.append({k: r.get(k) for k in ("round", "applied", "sum_of_the_applied_estimates", "confirmed_gain", "range", "accepted", "reason")})
                cards.update(c for a in r["applied"] for c in (a["cut"], a["add"]))
            kept = [a for r in e["rounds"] if r["accepted"] for a in r["applied"]]
            left = sum((count(e["main"]) & count(planted.elements())).values())
            out[f"{arm}|{name}"] = {
                "rounds": rounds, "games": games, "decks_checked": checked,
                "stopped_by_the_cap": bool(e["rounds"]) and e["rounds"][-1]["accepted"] and e["rounds"][-1]["round"] >= CAP,
                "cards_changed_from_the_start": sum((count(e["start"]) - count(e["main"])).values()),
                "cards_differing_from_the_original": sum((count(e["original"]) - count(e["main"])).values()),
                "planted": sum(planted.values()), "planted_proposed_as_cuts": len(proposed),
                "planted_picked": len({a["cut"] for r in e["rounds"] for a in r["applied"] if a["cut"] in planted}), "planted_cut_and_kept": sum(a["cut"] in planted for a in kept),
                "planted_left_in_the_built_list": left, "cuts_kept": [a["cut"] for a in kept], "adds_kept": [a["add"] for a in kept]}
    return out, cards


def archetype_denied():
    """No games: what the proposer offers a damaged start when every placed list of the list's own archetype is denied.
    A list's archetype is that of the placed list sharing most Main Deck cards with its original."""
    proposer, out = Bd.Proposer(), {}
    rows = json.loads((ROOT / "assets/edison/corpus/manifest.json").read_text())["lists"]
    for name, e in start_lists()["recover"].items():
        original = proposer.count(e["original"])
        archetype = rows[max(range(len(rows)), key=lambda k: (X.overlap(original, proposer.pool[k]), -k))]["archetype"]
        deny = {k for k, row in enumerate(rows) if row["archetype"] == archetype}
        planted, replaced = {new for _, new in e["planted"]}, {proposer.base.get(old, old) for old, _ in e["planted"]}
        row = {"archetype": archetype, "placed_lists_denied": len(deny)}
        for label, denied in (("as_tested", set()), ("archetype_denied", deny)):
            cuts, adds = proposer(e["start"], e["original"], denied)
            row[label] = {"planted_offered_as_cuts": len(planted & set(cuts)), "replaced_offered_as_adds": len(replaced & set(adds))}
        out[name] = row
    return out


def analyze():
    check_frozen()
    out = {"bars": {"recovers": RECOVER_BAR, "does_no_harm": HARM_BAR, "lists_allowed_below_their_original": HARM_LISTS},
           "games_per_deck": 42 * FINAL_SEEDS * len(B.OPTIMIZERS), "void_cells_replayed": voids()}
    if (OUT / REFUSED).exists():
        # A build stopped on a deck production legality refused. The test has failed; nothing else is evaluated.
        out = {"verdict": "M4_EXIT_NOT_MET", "lines": {"repairs": None, "recovers": None, "does_no_harm": None, "legal": False},
               "refused_by_production_legality": json.loads((OUT / REFUSED).read_text()), **out}
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(out, indent=1) + "\n")
        print(json.dumps(out, indent=1))
        return
    final = finals()
    results, _ = read_journal(OUT / "final/cells.jsonl")
    rng = np.random.default_rng(SEEDS["final"])
    per, means, raw = differences(results, {str(k): FINAL_SEEDS for k in B.OPTIMIZERS}, rng, {"R-D": ("R", "D"), "R-O": ("R", "O"), "U-O": ("U", "O"), "D-O": ("D", "O")})
    builds, cards = build_readings()

    paths = [Path(p) for p in json.loads((OUT / "final/decks.json").read_text()).values()] + sorted((OUT / "starts").glob("*.ydk"))
    for arm in ("recover", "undamaged"):
        paths += sorted(study(arm).out.glob("round-*/decks/*.ydk"))
    try:
        X.check_legal(paths)  # every deck any step wrote is here
        refused = None
    except SystemExit as stop:
        refused = str(stop)

    lines = {
        "repairs": above(raw["R-D"][1], 0),
        "recovers": above(raw["R-O"][1], RECOVER_BAR),
        "does_no_harm": above(raw["U-O"][1], HARM_BAR) and means["U-O"]["lists_with_a_range_below_zero"] <= HARM_LISTS,
        "legal": refused is None}
    out = {"verdict": "M4_EXIT_MET" if all(lines.values()) else "M4_EXIT_NOT_MET", "lines": lines, **out,
           "decks_checked_by_production_legality": len(paths), "refused_by_production_legality": refused,
           "arms": means, "per_list": per, "builds": builds, "archetype_denied_proposer": archetype_denied()}
    if (OUT / "transfer/cells.jsonl").exists():
        moved, _ = read_journal(OUT / "transfer/cells.jsonl")
        out["transfer"] = {}
        for pilot, with_ in pilots().items():
            try:  # a reading: a missing or void cell here leaves the verdict standing
                t_per, t_means, _ = differences(moved, {f"{pilot}|{player}": games for player, games in with_}, rng, {"R-O": ("R", "O"), "U-O": ("U", "O")})
                out["transfer"][pilot] = {"arms": t_means, "per_list": t_per}
            except SystemExit as stop:
                out["transfer"][pilot] = {"incomplete": str(stop)}
    out["card_names"] = {str(c): n for c, n in names_of(cards | {c for e in final.values() for m in e["mains"].values() for c in m}).items()}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("per_list", "builds", "card_names", "transfer", "archetype_denied_proposer")}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("starts", "freeze", "build", "final", "transfer", "analyze", "retry"))
    parser.add_argument("--workers", type=int, default=15)
    parser.add_argument("--rehearsal", action="store_true")
    args = parser.parse_args()
    configure(args.rehearsal)
    if args.command == "starts":
        starts()
    elif args.command == "freeze":
        freeze()
    elif args.command == "build":
        build(args.workers)
    elif args.command == "final":
        check_frozen()
        (OUT / "final").mkdir(parents=True, exist_ok=True)
        X.play(final_cells(), OUT / "final/cells.jsonl", write_finals(), args.workers)
    elif args.command == "transfer":
        check_frozen()
        (OUT / "transfer").mkdir(parents=True, exist_ok=True)
        X.play(transfer_cells(), OUT / "transfer/cells.jsonl", write_finals(), args.workers)
    elif args.command == "analyze":
        analyze()
    else:
        retry()


if __name__ == "__main__":
    main()
