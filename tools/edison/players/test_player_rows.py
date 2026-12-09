#!/usr/bin/env python3
"""The row writer's three checks: parity with the binary's `rank`, the acting seat's view only, and the label rule.

    JAX_PLATFORMS=cpu nice -n 19 .venv/bin/python tools/edison/players/test_player_rows.py [--workers 3]
    JAX_PLATFORMS=cpu nice -n 19 .venv/bin/python tools/edison/players/test_player_rows.py --parity-batch BATCH --rows OUT
        [--nets 1702] [--workers 3] [--limit N] [--every N]

The default run uses synthetic material only, made by our own engine here; no log of a person's game is read, and
everything it writes goes to EDISON_PLAYERS_TEST_OUT (default /home/mada/ygo-agent/build/edison-players/tests), outside
the repository. Exit 1 on any failure.

  privacy  player_rows refuses an output folder a git repository would commit (this file's own folder).
  label    A synthetic batch: seeded random duels through `edison_position serve`, each written as the matcher writes a
           game (game1.script, game1.decisions.jsonl, a clean game1.report.json with an equal replay check), with every
           decision given an evidence label from line, result, only_follows, inferred and none by a seeded draw; and two
           games the writer must not take (not followed; a replay check that is not equal). The rule is written out here
           on its own (KINDS, ALLOWED, distinct options, the confirmation prompt, select_card of one pick), not read from
           review.py or the writer: the rows must be exactly the decisions it expects, the counts by label and of prompts
           let pass must be its own, and each label must occur among the reviewed kinds, so that the rule is exercised.
           Each row's chosen option is the one the script played there, and part and split follow the event code.
  left out Copies of a clean synthetic game with one thing wrong (the chosen index, the decision's line, its table hash,
           an option row, its seat, a chosen index out of range, a script the binary refuses, a replay check not equal),
           and one game with two decisions in one table with one set of options whose lines are swapped: each must be
           left out for its own cause, every cause must be reached, and the unchanged copy must be written.
  parity   For every row of the synthetic batch: the network's option probabilities computed in Python from the written
           row (round 7's checkpoints, loaded as distill_train.py loads them, code list v2) against the probabilities from
           the logits the binary's `rank` gives at the same decision (the script up to the decision, the exported native
           network). Every option within TOLERANCE, the value within VALUE_TOLERANCE, and rank's option rows the decision's.
           Rank runs on the loader's standard binary unless --rank-bin says otherwise, so the rows of one binary are
           checked against another's network inputs.
  view     Positions built by script, played to turn 7. Seat 1 (the opponent) holds other cards in hand, Sets another
           Trap (one it is prompted to chain to seat 0's Summon, the premise is checked) and another monster face-down,
           and both Decks' unseen cards are in another order: every row of seat 0 must be byte for byte the same, its raw
           observation too, among them rows with a full history of 16 entries. The same with a reseed and a `top` of the
           opponent's Deck put before seat 0's decision; and for MST's target among the opponent's two Set cards (two
           copies of one card in one duel): rows the same up to the target choice (the destroyed card is then seen in the
           Graveyard), the hidden options name no card and are not merged. Controls
           compared row by row, which must differ: seat 0's own hand holds another card; the opponent keeps its monster
           in hand (its hand one card larger); seat 1 Normal Summons another monster face-up; and seat 0 attacks the Set
           monster, after which (and not before) the flipped card is seen.

--parity-batch runs the parity check over every row of a real run (OUT written by player_rows.py from BATCH) and prints
the worst differences and any decision that fails; it writes nothing.

Seeds: 109900000 to 109900099 for the synthetic duels' start and their random choices, 109900100 to 109900199 for the
view check's Deck orders and duels.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from collections import Counter, defaultdict  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import player_rows as PR  # noqa: E402

RV, P, decks = PR.RV, PR.P, PR.decks
TEST_OUT = Path(os.environ.get("EDISON_PLAYERS_TEST_OUT") or "/home/mada/ygo-agent/build/edison-players/tests")
SEED, VIEW_SEED = 109900000, 109900100
LABELS = ("line", "result", "only_follows", "inferred", "none")
TOLERANCE = 1e-4        # on each option's probability
VALUE_TOLERANCE = 1e-4  # on the value head
ROUND = 7
RANK_BIN = P.ROOT / "build/forward_model/edison_position"  # the loader's standard binary


PREPARE = threading.Lock()  # decks.registry() (in position.prepare and review.load) rewrites its generated lists under a name made from the process id: one thread at a time


def prepare(path):
    with PREPARE:
        return P.prepare(path)


class Failed(Exception):
    pass


def check(ok, what):
    if not ok:
        raise Failed(what)


# ---------------------------------------------------------------------------------------------------------------- synthetic games
def lists():
    return {name: decks.parse_ydk(Path(path).read_text()) for name, path in decks.registry().items()}


def write_game(folder, lines, decisions, clean=True, equal=True, truth=None):
    folder.mkdir(parents=True, exist_ok=True)
    if truth is not None:  # what this check knows of the game besides the matcher's files
        (folder / "truth.json").write_text(json.dumps(truth) + "\n")
    (folder / "game1.script").write_text("\n".join(lines) + "\n")
    (folder / "game1.decisions.jsonl").write_text("".join(json.dumps(d) + "\n" for d in decisions))
    (folder / "game1.events.jsonl").write_text("")
    report = {"outcome": RV.CLEAN if clean else "not followed", "replay_check": {"status": "OK", "equal_to_matcher": equal}}
    (folder / "game1.report.json").write_text(json.dumps(report, indent=1) + "\n")


def random_game(reg, deck0, deck1, seed, cap, by_name):
    """A seeded random duel through serve, as the matcher would write it: (script lines, decisions with labels drawn)."""
    rng, draw = random.Random(seed), random.Random(seed + 50)
    lines = ["# a synthetic duel for test_player_rows.py", f"seed {seed}", f"decks {deck0} {deck1}"]
    for seat, name in enumerate((deck0, deck1)):
        order = list(by_name[name]["main"])
        rng.shuffle(order)
        lines.append(f"order {seat} " + " ".join(map(str, order)))
    decisions = []
    with P.Serve(reg) as serve:
        for line in lines:
            if P.words(line):
                check(serve(line).get("ok"), f"serve refused {line}")
        st = serve("state")
        while st["status"] == "OK" and len(decisions) < cap:
            i = rng.randrange(len(st["options"]))
            lines.append(f"play {i} {st['options'][i]['row']}")
            decisions.append({"seat": st["seat"], "player": "AB"[st["seat"]], "turn": st["turn"], "phase": st["phase"], "msg": st["msg"],
                              "options": [{"row": o["row"], "words": P.RP.describe(o["row"], {})} for o in st["options"]], "chosen": i,
                              "events": [], "evidence": draw.choice(LABELS), "evidence_event": None, "think_seconds": None, "list_assumed": False,
                              "forced_by_log": False, "involves_unknown_card": False, "shortcut_reading": False, "table_before": st["table_hash"],
                              "line": len(lines)})
            check(serve(" ".join(P.words(lines[-1]))).get("ok"), "serve refused its own play")
            st = serve("state")
    return lines, decisions, {"picks": selection_maxima(lines, [d["line"] - 1 for d in decisions])}


def selection_maxima(lines, cuts):
    """The most cards each decision lets be chosen (the observation's decision field, column 5), read from the binary
    directly rather than through the writer."""
    path = write_script(TEST_OUT / "scripts" / f"maxima-{threading.get_ident()}.script", lines)
    _, copy, reg = prepare(path)
    try:
        done = subprocess.run([str(P.BIN), "rows", "--root", str(P.ROOT), "--registry", str(reg), *P.NO_NETS, "--script", str(copy),
                               "--cuts", ",".join(map(str, sorted(set(cuts))))], cwd=P.ROOT / "scripts", capture_output=True, text=True)
    finally:
        copy.unlink(missing_ok=True)
        path.unlink(missing_ok=True)
    check(done.returncode == 0, f"rows refused the synthetic script: {done.stderr[-300:]}")
    at = {json.loads(x)["cut"]: json.loads(x) for x in done.stdout.splitlines()}
    return [int(at[c]["obs"]["decision"][5]) for c in cuts]


def synthetic_batch(here, workers):
    """Four clean games, one not followed and one whose replay check is not equal, under event codes of their own."""
    if here.exists():
        shutil.rmtree(here)
    by_name = lists()
    names = sorted(by_name)
    _, _, reg = P.prepare(write_script(TEST_OUT / "probe.script", [f"decks {names[0]} {names[1]}"]))
    jobs = [("SYNA", "01", names[3], names[7], 0, True, True), ("SYNA", "02", names[12], names[1], 1, True, True),
            ("SYNB", "01", names[19], names[5], 2, True, True), ("SYNC", "03", names[9], names[16], 3, True, True),
            ("SYND", "01", names[2], names[4], 4, False, True), ("SYND", "02", names[6], names[8], 5, True, False)]

    def one(job):
        event, match, a, b, n, clean, equal = job
        lines, decisions, truth = random_game(reg, a, b, SEED + n, 140, by_name)
        write_game(here / event / match, lines, decisions, clean, equal, truth)
        return {"event": event, "match": match, "types": [a, b], "outcome": RV.CLEAN if clean else "not followed", "replay": "OK", "replay_equal": equal}

    with ThreadPoolExecutor(workers) as pool:
        index = list(pool.map(one, jobs))
    (here / "index.jsonl").write_text("".join(json.dumps(x) + "\n" for x in index))
    return here


def write_script(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------------------------------------------------------- label
# The rule, written out here on its own so that the check does not read the writer's or review.py's code for it.
KINDS = ("select_idlecmd", "select_battlecmd", "select_chain", "select_effectyn", "select_card", "select_tribute")
ALLOWED = ("line", "result", "only_follows")
ACTIVATE, CANCEL = 8, 9


def card_of(row):
    return row[1] * 256 + row[2]


def distinct_options(d):
    """Options that differ by more than which slot holds a named card."""
    return len({b[1:] if card_of(b) > 1 else b for b in (bytes.fromhex(o["row"]) for o in d["options"])})


def confirms(ds, k):
    """A chain or yes/no prompt whose only activation is the card the same seat chose to activate just before."""
    d = ds[k]
    if d["msg"] not in ("select_chain", "select_effectyn") or k == 0:
        return False
    p = ds[k - 1]
    if (p["seat"], p["turn"], p["phase"]) != (d["seat"], d["turn"], d["phase"]):
        return False
    prev = bytes.fromhex(p["options"][p["chosen"]]["row"])
    acts = {card_of(b) for b in (bytes.fromhex(o["row"]) for o in d["options"]) if b[4] == ACTIVATE}
    return prev[4] == ACTIVATE and acts == {card_of(prev)}


def expected_rows(ds, picks):
    """(decision indexes that must become rows, those left out only for a select_card of more than one pick)."""
    keep, multi = [], []
    for k, d in enumerate(ds):
        if d["msg"] in KINDS and d["evidence"] in ALLOWED and distinct_options(d) >= 2 and not confirms(ds, k):
            (multi if d["msg"] == "select_card" and picks[k] > 1 else keep).append(k)
    return keep, multi


def let_pass(d):
    row = bytes.fromhex(d["options"][d["chosen"]]["row"])
    return d["msg"] in ("select_chain", "select_effectyn") and (row[4] == CANCEL or (row[3] == 2 and not row[4] and not row[5] and not row[7]))


def game_files(folder):
    ds = [json.loads(x) for x in (folder / "game1.decisions.jsonl").read_text().splitlines()]
    return ds, (folder / "game1.script").read_text().splitlines(), json.loads((folder / "truth.json").read_text())


def label_check(batch, out, data):
    """The rows are exactly the decisions this check's own rule expects, each labelled line, result or only_follows."""
    expected, multi, by_label, passed, seen_labels = set(), 0, Counter(), Counter(), Counter()
    index = [json.loads(x) for x in (batch / "index.jsonl").read_text().splitlines()]
    clean = [x for x in index if x["outcome"] == RV.CLEAN and x["replay_equal"] is True]
    check(sorted(f"{g['event']}/{g['match']}" for g in clean) == ["SYNA/01", "SYNA/02", "SYNB/01", "SYNC/03"], "the clean games are not the four expected")
    for g in clean:
        ds, _, truth = game_files(batch / g["event"] / g["match"])
        seen_labels.update(d["evidence"] for d in ds if d["msg"] in KINDS)
        keep, gone = expected_rows(ds, truth["picks"])
        multi += len(gone)
        for k in keep:
            expected.add((g["event"], int(g["match"]), k))
            by_label[ds[k]["evidence"]] += 1
            passed[ds[k]["evidence"]] += let_pass(ds[k])
    for label in ("line", "result", "only_follows", "inferred", "none"):
        check(seen_labels[label] > 0, f"no decision of a reviewed kind is labelled {label}: the rule is not exercised")
    got = {(str(e), int(m), int(k)) for e, m, k in zip(data["event"], data["match"], data["decision_index"])}
    check(len(got) == len(data["event"]), "a decision has two rows")
    check(got == expected, f"{len(got - expected)} rows the rule does not expect, {len(expected - got)} expected rows missing")
    check(Counter(map(str, data["evidence"])) == by_label, f"rows by label {Counter(map(str, data['evidence']))}, expected {dict(by_label)}")
    check(Counter(str(e) for e, p in zip(data["evidence"], data["let_pass"]) if p) == +passed, "prompts let pass, by label")
    report = json.loads((out / "report.json").read_text())
    check(report["candidates_dropped"].get(PR.MULTI_PICK, 0) == multi, f"select_card of several picks: report {report['candidates_dropped']}, expected {multi}")
    check(multi > 0, "no select_card of several picks among the expected decisions: that rule is not exercised")
    # The chosen option is the one the script played; part and split follow the event code.
    for i, (e, m, k) in enumerate(zip(data["event"], data["match"], data["decision_index"])):
        ds, lines, _ = game_files(batch / str(e) / f"{int(m):02d}")
        d = ds[int(k)]
        check(P.words(lines[d["line"] - 1]) == ["play", str(int(data["chosen"][i])), d["options"][int(data["chosen"][i])]["row"]] and int(data["chosen"][i]) == d["chosen"],
              f"row {i}: chosen is not the play")
        part = hashlib.sha256(str(e).encode()).digest()[0] % 4
        check(int(data["part"][i]) == part and str(data["split"][i]) == {0: "exam", 1: "validation"}.get(part, "training"), f"row {i}: part")
        check(str(data["kind"][i]) == d["msg"] and int(data["seat"][i]) == d["seat"] and int(data["turn"][i]) == d["turn"], f"row {i}: kind, seat or turn")
    return {"rows": len(got), "rows_by_label": dict(by_label), "labels_among_reviewed_kinds": dict(seen_labels), "select_card_several_picks_left_out": multi,
            "prompts_let_pass_by_label": dict(passed)}


# ---------------------------------------------------------------------------------------------------------------- left out
def left_out_check(batch, here, workers):
    """Every way a game is left out whole, each reached by a copy of a clean synthetic game with one thing wrong, and an
    unchanged copy that is written."""
    if here.exists():
        shutil.rmtree(here)
    src = batch / "SYNA" / "01"
    ds, lines, truth = game_files(src)
    keep, _ = expected_rows(ds, truth["picks"])
    k, k2 = keep[0], next(j for j in keep[1:] if ds[j]["table_before"] != ds[keep[0]]["table_before"])
    alt = next(i for i, o in enumerate(ds[k]["options"]) if o["row"] != ds[k]["options"][ds[k]["chosen"]]["row"])
    cases = {"00": (None, lambda ds, lines, rep: None)}

    def case(match, cause, change):
        cases[match] = (cause, change)

    case("01", PR.OTHER_PLAY, lambda ds, lines, rep: ds[k].update(chosen=alt))
    case("02", PR.NOT_STANDING, lambda ds, lines, rep: ds[k].update(line=ds[k2]["line"]))
    case("03", PR.NOT_STANDING, lambda ds, lines, rep: ds[k].update(table_before="0" * 16))
    case("04", PR.NOT_STANDING, lambda ds, lines, rep: ds[k]["options"][0].update(row=ds[k]["options"][0]["row"][:-2] + ("01" if ds[k]["options"][0]["row"][-2:] != "01" else "02")))
    case("05", PR.OTHER_DECISION, lambda ds, lines, rep: ds[k].update(seat=1 - ds[k]["seat"]))
    case("06", PR.OUT_OF_RANGE, lambda ds, lines, rep: ds[k].update(chosen=len(ds[k]["options"]) + 3))
    case("07", PR.REFUSED, lambda ds, lines, rep: lines.append("play 999"))
    case("08", PR.NOT_CLEAN, lambda ds, lines, rep: rep["replay_check"].update(equal_to_matcher=False))
    index = []
    for match, (cause, change) in cases.items():
        gds, glines, gtruth = game_files(src)
        rep = json.loads((src / "game1.report.json").read_text())
        change(gds, glines, rep)
        write_game(here / "BADA" / match, glines, gds, truth=gtruth)
        (here / "BADA" / match / "game1.report.json").write_text(json.dumps(rep, indent=1) + "\n")
        index.append({"event": "BADA", "match": match, "outcome": RV.CLEAN, "replay": "OK", "replay_equal": True})
    # Two decisions of one game in one table with one set of options, seat, kind and turn, and different choices: the
    # table hash and options cannot tell them apart, the play at the line can. Decision a is given b's line.
    glines, gds, (a, b) = twin_game()
    gds[a]["line"] = gds[b]["line"]
    write_game(here / "BADA" / "09", glines, gds)
    index.append({"event": "BADA", "match": "09", "outcome": RV.CLEAN, "replay": "OK", "replay_equal": True})
    cases["09"] = (PR.OTHER_PLAY, None)
    (here / "index.jsonl").write_text("".join(json.dumps(x) + "\n" for x in index))
    report = PR.run(here, here / "rows", workers, log=lambda *a, **kw: None)
    got = report["games_left_out"]
    for match, (cause, _) in cases.items():
        check(got.get(f"BADA/{match}") == cause, f"BADA/{match}: left out for '{got.get(f'BADA/{match}')}', expected '{cause}'")
    check(set(got.values()) == set(PR.LEFT_OUT), "a cause of leaving a game out is not reached")
    check(report["games_written"] == 1, "the unchanged copy is not written")
    return {"games": len(cases), "left_out": dict(Counter(got.values())), "written": report["games_written"],
            "twin_decisions": [a, b]}


TRAP_STUN = 59616123  # a Trap the opponent can chain at any time: its prompts come back in one table with one set of options


def twin_game():
    """A duel in which seat 1 Sets Trap Stun, lets its chain prompt pass, and activates it when the same prompt comes back
    in the same table and turn: (script lines, decisions as the matcher writes them, all labelled line, (a, b))."""
    by_name = lists()
    deck0, deck1 = "frog_monarch", "g_gladiator_beast"
    hand1 = [TRAP_STUN, *[c for c in dict.fromkeys(by_name[deck1]["main"]) if c != TRAP_STUN][:5]]
    head, _ = view_scripts(by_name, deck0, deck1, {"hand0": by_name[deck0]["main"][:9], "hand1": hand1, "shuffle": SEED + 60})
    _, _, reg = prepare(write_script(TEST_OUT / "probe.script", [f"decks {deck0} {deck1}"]))
    lines, decisions, seen, twin = list(head), [], {}, None
    with P.Serve(reg) as serve:
        for line in lines:
            check(serve(line).get("ok"), f"serve refused {line}")
        st = serve("state")
        while st["status"] == "OK" and len(decisions) < 120 and (twin is None or len(decisions) < twin[1] + 5):
            rows = [bytes.fromhex(o["row"]) for o in st["options"]]
            pick = None
            if st["seat"] == 1 and st["msg"] == "select_idlecmd":
                hit = [i for i, r in enumerate(rows) if r[4] == 1 and r[1] * 256 + r[2] == id_of(TRAP_STUN)]
                pick = hit[0] if hit else None
            if st["seat"] == 1 and st["msg"] == "select_chain" and twin is None:
                key = (st["table_hash"], tuple(o["row"] for o in st["options"]), st["turn"])
                act = [i for i, r in enumerate(rows) if r[4] == 8]
                if key in seen and act:
                    pick, twin = act[0], (seen[key], len(decisions))
                seen.setdefault(key, len(decisions))
            if pick is None:
                for want in (1, 2, 3):
                    hit = [i for i, r in enumerate(rows) if r[7] == want]
                    if hit:
                        pick = hit[0]
                        break
            if pick is None:
                hit = [i for i, r in enumerate(rows) if r[4] == 9]
                pick = hit[0] if hit else 0
            lines.append(f"play {pick} {st['options'][pick]['row']}")
            if len(rows) > 1:
                decisions.append({"seat": st["seat"], "player": "AB"[st["seat"]], "turn": st["turn"], "phase": st["phase"], "msg": st["msg"],
                                  "options": [{"row": o["row"], "words": P.RP.describe(o["row"], {})} for o in st["options"]], "chosen": pick,
                                  "events": [], "evidence": "line", "evidence_event": None, "think_seconds": None, "list_assumed": False,
                                  "forced_by_log": False, "involves_unknown_card": False, "shortcut_reading": False, "table_before": st["table_hash"],
                                  "line": len(lines)})
            check(serve(lines[-1]).get("ok"), "serve refused a play")
            st = serve("state")
    check(twin is not None, "no chain prompt of the opponent came back in one table with one set of options")
    a, b = twin
    check(all(decisions[a][x] == decisions[b][x] for x in ("table_before", "options", "seat", "turn", "msg")) and decisions[a]["chosen"] != decisions[b]["chosen"],
          "the twin decisions are not alike")
    return lines, decisions, twin


# ---------------------------------------------------------------------------------------------------------------- parity
def networks(nets):
    """Round 7's networks: exported native files for rank (as position.py rank and agree_batch.py export them) and the
    checkpoints for Python. The exported files are compared with distill3's own native export of the same round."""
    P.T.native(P.OUT / f"nets-round{ROUND}", ROUND)
    out = {}
    for k in nets:
        name = f"n{P.T.L.NUMBER[ROUND]}{k}"
        path = P.sc.NET_DIR / f"gauntlet-{name[1:]}.ednet"
        final = P.T.L.HOME / "native" / "final" / path.name
        stem = P.T.L.where(ROUND, k) / "kept"
        summary = json.loads((P.T.L.where(ROUND, k) / "summary.json").read_text())
        out[k] = {"name": name, "stem": stem, "kept_params_sha256": summary["kept_params_sha256"], "exported": str(path),
                  "exported_sha256": PR.sha(path), "distill3_final": str(final), "distill3_final_sha256": PR.sha(final) if final.exists() else None,
                  "native_params_sha256": P.sc.PARAMS_SHA[name]}
        out[k]["same_file_as_distill3_final"] = out[k]["exported_sha256"] == out[k]["distill3_final_sha256"]
    return out


def python_outputs(data, stem, expected_sha):
    """Each row's option probabilities and value from the checkpoint, through the learner's own minibatch and forward pass."""
    import jax
    from actor import load_checkpoint
    from net import EdisonNet
    import train as T
    config, params, _, _ = load_checkpoint(str(stem), expected_sha)
    model = EdisonNet(config)
    forward = jax.jit(lambda p, mb: model.apply({"params": p}, mb))
    n = len(data["sizes"])
    full = dict(data)
    for key in ("logp", "advantage", "return", "weight"):
        full[key] = np.zeros(n, dtype=np.float32)
    probs, values = [None] * n, np.zeros(n)
    order = np.argsort(data["n_rows"], kind="stable")
    size = 64
    for at in range(0, n, size):
        sel = order[at:at + size]
        mb = T.make_minibatch(full, sel, size)
        logits, value = forward(params, mb)
        logits, value = np.asarray(logits, dtype=np.float64), np.asarray(value, dtype=np.float64)
        starts = np.r_[0, np.cumsum(data["sizes"][sel])[:-1]]
        for i, row in enumerate(sel):
            x = logits[starts[i]:starts[i] + data["sizes"][row]]
            e = np.exp(x - x.max())
            probs[row] = e / e.sum()
            values[row] = value[i]
    return probs, values


def rank_outputs(batch, data, nets, binary, workers, log=print):
    """For each row and network: rank's probabilities (softmax of its logits), value and option rows, at the decision."""
    by_game = defaultdict(list)
    for i, (e, m) in enumerate(zip(data["event"], data["match"])):
        by_game[(str(e), f"{int(m):02d}")].append(i)
    scratch = P.OUT / "players-parity"
    results = {}

    def game(key):
        with PREPARE:  # review.load reads decks.registry() too
            g = RV.load(batch / key[0] / key[1], 1)
        out = {}
        for i in by_game[key]:
            k = int(data["decision_index"][i])
            path = write_script(scratch / f"{key[0]}-{key[1]}-{k}.script", RV.script_upto(g["lines"], g["decisions"][k]["line"]))
            _, copy, reg = prepare(path)
            try:
                for net in nets.values():
                    argv = ["nice", "-n", "19", str(binary), "rank", "--root", str(P.ROOT), "--registry", str(reg), "--script", str(copy),
                            *P.sc.net_args([net["name"]]), "--codes-sha", P.sc.CODES_SHA, *P.sc.CODE_ARGS,
                            "--budget", "1", "--depth", "1", "--max-candidates", "1", "--search-seed", "1"]
                    done = subprocess.run(argv, cwd=P.ROOT / "scripts", capture_output=True, text=True)
                    if done.returncode != 0:
                        out[(i, net["name"])] = {"error": f"rank exit {done.returncode}"}
                        continue
                    r = json.loads(done.stdout.splitlines()[-1])
                    x = np.asarray([o["logit"] for o in r["options"]], dtype=np.float64)
                    e = np.exp(x - x.max())
                    out[(i, net["name"])] = {"probs": e / e.sum(), "value": r["network_value"], "rows": [o["row"] for o in r["options"]], "seat": r["seat"],
                                             "want_rows": [o["row"] for o in g["decisions"][k]["options"]]}
            finally:
                copy.unlink(missing_ok=True)
                path.unlink(missing_ok=True)
        return out

    with ThreadPoolExecutor(workers) as pool:
        for n, got in enumerate(pool.map(game, sorted(by_game)), 1):
            results.update(got)
            if n % 10 == 0 or n == len(by_game):
                log(f"rank: {n} of {len(by_game)} games", flush=True)
    return results


def rows_at(data, idx):
    """The rows idx of loaded data: per-option fields gathered by the offsets."""
    idx = np.asarray(idx, dtype=np.int64)
    flat = np.concatenate([np.arange(data["offsets"][i], data["offsets"][i + 1]) for i in idx]) if len(idx) else np.zeros(0, dtype=np.int64)
    out = {k: (v[flat] if k in PR.PER_OPTION else v[idx]) for k, v in data.items() if k != "offsets"}
    out["offsets"] = np.r_[0, np.cumsum(out["sizes"])].astype(np.int64)
    return out


def parity(batch, out, nets, binary, workers, limit=None, every=None, log=print):
    paths, _ = PR.parts_of(out)
    data = PR.load(paths)
    if every:  # a sample: every Nth row, in the order the parts hold them
        data = rows_at(data, range(0, len(data["sizes"]), every))
    if limit and limit < len(data["sizes"]):  # the first rows only
        data = rows_at(data, range(limit))
    info = networks(nets)
    ranked = rank_outputs(batch, data, info, binary, workers, log)
    worst = {"probability": 0.0, "value": 0.0}
    worst_at, failures = {}, []
    for k, net in info.items():
        probs, values = python_outputs(data, net["stem"], net["kept_params_sha256"])
        for i in range(len(probs)):
            where = f"{data['event'][i]}/{int(data['match'][i]):02d} decision {int(data['decision_index'][i])}"
            r = ranked.get((i, net["name"]))
            if r is None or "error" in r:
                failures.append(f"{where} {net['name']}: {r and r['error']}")
                continue
            if r["rows"] != r["want_rows"] or r["seat"] != int(data["seat"][i]):
                failures.append(f"{where} {net['name']}: rank stands at other options or seat")
                continue
            if len(r["probs"]) != len(probs[i]):
                failures.append(f"{where} {net['name']}: option counts differ")
                continue
            dp, dv = float(np.max(np.abs(r["probs"] - probs[i]))), abs(float(r["value"]) - float(values[i]))
            for name, d in (("probability", dp), ("value", dv)):
                if d > worst[name]:
                    worst[name], worst_at[name] = d, f"{where} {net['name']}"
            if dp > TOLERANCE or dv > VALUE_TOLERANCE:
                failures.append(f"{where} {net['name']}: probability off by {dp:.3g}, value by {dv:.3g}")
    return {"rows": len(data["sizes"]), "games": len({(str(e), int(m)) for e, m in zip(data["event"], data["match"])}), "networks": info,
            "rank_binary": str(binary), "rank_binary_sha256": PR.sha(binary), "rows_binary_sha256": PR.sha(P.BIN),
            "worst": worst, "worst_at": worst_at, "tolerance": {"probability": TOLERANCE, "value": VALUE_TOLERANCE},
            "failures": len(failures), "failure_examples": failures[:20]}


# ---------------------------------------------------------------------------------------------------------------- view only
MIRROR_FORCE, SOLEMN_JUDGMENT = 44095762, 41420027


def kinds_of(name, by_name):
    """Two Spells or Traps that are Set into a Spell/Trap Zone, two monsters of Level 4 or lower, from one list."""
    db = sqlite3.connect(decks.DB)
    main = sorted(set(by_name[name]["main"]))
    kind = {c: db.execute("select type, level from datas where id = ?", (c,)).fetchone() for c in main}
    spells = [c for c in main if kind[c][0] & 0x4 and not kind[c][0] & 0x100000] + [c for c in main if kind[c][0] & 0x2 and not kind[c][0] & 0x80000]
    monsters = [c for c in main if kind[c][0] & 0x1 and not kind[c][0] & (0x40 | 0x80 | 0x2000 | 0x800000) and (kind[c][1] & 0xff) <= 4]
    return spells, monsters


def view_scripts(by_name, deck0, deck1, variant):
    """The opening of a duel. variant: {"hand0": seat 0's top cards (its hand and draws to turn 5), "hand1": seat 1's top
    6 with the cards it plays first, "shuffle": a seed for the unseen rest of both Decks}."""
    rng = random.Random(variant["shuffle"])
    orders = []
    for seat, (name, top) in enumerate(((deck0, variant["hand0"]), (deck1, variant["hand1"]))):
        rest = list(by_name[name]["main"])
        for c in top:
            rest.remove(c)
        rng.shuffle(rest)
        orders.append(f"order {seat} " + " ".join(map(str, list(top) + rest)))
    return [f"seed {VIEW_SEED}", f"decks {deck0} {deck1}", *orders], orders


def id_of(code):
    return {c: i for i, c in decks.load_codes()[1].items()}[code]


MST = 5318639  # Mystical Space Typhoon, in seat 0's list


def play_view(reg, head, plan):
    """Plays a duel by a fixed rule and returns (script lines, cuts of seat 0's decisions with two options or more,
    marks {"target": the cut index of the MST target choice, "attack": of the attack}, the opponent's chain and yes/no
    prompts). plan: "seat1" [(act, card)] played in order at seat 1's turn-2 Main Phase; "seat0" steps of seat 0's turn
    3 in order (summon: the first Normal Summon; mst: activate MST and target the opponent's first card; battle; attack:
    the first attack); "insert": lines put before seat 0's first decision of turn 3; "turns": play to the end of this
    turn. Otherwise: seat 0 Sets a card when it can (not MST), each seat goes on to the next phase when it can, Cancel at a chain, otherwise the first option."""
    lines, cuts, marks, prompted = list(head), [], {}, 0
    seat1, seat0, insert = list(plan["seat1"]), list(plan.get("seat0", ["summon"])), list(plan.get("insert", []))
    with P.Serve(reg) as serve:
        for line in lines:
            check(serve(line).get("ok"), f"serve refused {line}")
        st = serve("state")
        while st["status"] == "OK" and st["turn"] <= plan.get("turns", 3) and len(lines) < 400:
            if insert and st["seat"] == 0 and st["turn"] == 3 and len(st["options"]) > 1:
                for line in insert:
                    check(serve(line).get("ok"), f"serve refused {line}")
                    lines.append(line)
                insert = []
                st = serve("state")
            rows = [bytes.fromhex(o["row"]) for o in st["options"]]
            pick = None
            if st["seat"] == 0 and st["turn"] == 3 and seat0:
                step = seat0[0]
                want = {"summon": lambda r: st["msg"] == "select_idlecmd" and r[4] == 4,
                        "mst": lambda r: st["msg"] == "select_idlecmd" and r[4] == 8 and r[1] * 256 + r[2] == id_of(MST),
                        "target": lambda r: st["msg"] == "select_card",
                        "battle": lambda r: st["msg"] == "select_idlecmd" and r[7] == 1,
                        "attack": lambda r: st["msg"] == "select_battlecmd" and r[4] == 6}[step]
                hit = [i for i, r in enumerate(rows) if want(r) and (step != "target" or st["options"][i].get("spec", "").startswith("o"))]
                if hit:
                    pick = hit[0]
                    seat0.pop(0)
                    if step == "mst":
                        seat0.insert(0, "target")
                    if step in ("target", "attack"):
                        marks[step] = len(cuts)
            if st["seat"] == 1 and st["turn"] == 2 and st["msg"] == "select_idlecmd" and seat1:
                act, card = seat1[0]
                hit = [i for i, r in enumerate(rows) if r[4] == act and r[1] * 256 + r[2] == id_of(card)]
                check(hit, f"seat 1 is not offered to play {card} as act {act}")
                pick = hit[0]
                seat1.pop(0)
            if pick is None and st["seat"] == 0 and st["msg"] == "select_idlecmd":
                # Seat 0 Sets what it can, its own cards being the same in every duel but the own-hand control: its own
                # history (the observation's 16 entries are the acting seat's own actions) grows past 16.
                hit = [i for i, r in enumerate(rows) if (r[4] == 1 and r[1] * 256 + r[2] != id_of(MST)) or r[4] == 5]
                pick = hit[0] if hit else None
            if pick is None:  # through the Battle Phase and Main Phase 2 to the end of the turn: more history
                for want in (1, 2, 3):
                    hit = [i for i, r in enumerate(rows) if r[7] == want]
                    if hit:
                        pick = hit[0]
                        break
            if pick is None:
                hit = [i for i, r in enumerate(rows) if r[4] == 9]
                pick = hit[0] if hit else 0
            if st["seat"] == 0 and len(rows) > 1:
                cuts.append(len(lines))
            if st["seat"] == 1 and st["msg"] in ("select_chain", "select_effectyn"):
                prompted += 1
            lines.append(f"play {pick} {st['options'][pick]['row']}")
            check(serve(lines[-1]).get("ok"), "serve refused a play")
            st = serve("state")
    check(not seat1 and not seat0 and not insert, f"the plan was not played out: seat 1 {seat1}, seat 0 {seat0}, insert {insert}")
    return lines, cuts, marks, prompted


def view_rows(here, name, lines, cuts):
    """Seat 0's rows at the cuts, and the raw observations, through the writer's own code."""
    seen = PR.observe_at(lines, cuts, here, name)
    out = []
    for c in cuts:
        st, o = seen[c]["state"], seen[c]["obs"]
        check(st["seat"] == 0, "a cut is not seat 0's decision")
        row, why = PR.decision_row(st, o, seen[c]["info"])
        raw, _ = PR.raw_observation(o)
        out.append({"row": row, "why": why, "raw": {k: v.tobytes() for k, v in raw.items()}, "arrays": raw, "options": st["options"]})
    return out


def same_row(x, y):
    if x["raw"] != y["raw"] or (x["row"] is None) != (y["row"] is None):
        return False
    return x["row"] is None or all(np.array_equal(x["row"][k], y["row"][k]) and x["row"][k].dtype == y["row"][k].dtype for k in x["row"])


def same(a, b):
    return len(a) == len(b) and all(same_row(x, y) for x, y in zip(a, b))


def differing(a, b):
    """Aligned rows whose content differs; the two must have the same decisions in number."""
    check(len(a) == len(b), f"a control's duels have {len(a)} and {len(b)} decisions of seat 0: they cannot be compared row by row")
    return [i for i, (x, y) in enumerate(zip(a, b)) if not same_row(x, y)]


def opponent_places(x):
    """How many of the opponent's cards seat 0's observation lists, by location column."""
    cards = x["arrays"]["cards_"][0]
    used = cards[:, 2] > 0
    return Counter(int(v) for v in cards[used & (cards[:, 4] == 1), 2])


def full_history(x):
    return int((x["arrays"]["h_actions_"][0].any(axis=1)).sum()) == 16


def view_check(here):
    by_name = lists()
    deck0, deck1 = "frog_monarch", "g_gladiator_beast"
    spells, monsters = kinds_of(deck1, by_name)
    TRAP_STUN = 59616123  # three copies in the opponent's list: two Set copies of one card
    # Mirror Force cannot answer a Summon and Solemn Judgment can: in B the opponent has a prompt to let pass when seat 0
    # Summons, in A it has none. Seat 0 must not be able to tell.
    main1 = by_name[deck1]["main"]
    check({MIRROR_FORCE, SOLEMN_JUDGMENT} <= set(main1) and main1.count(TRAP_STUN) >= 2 and len(monsters) >= 2 and MST in by_name[deck0]["main"],
          "the lists lack the cards the view check plays")
    m0, m1 = monsters[0], monsters[1]
    others = [c for c in dict.fromkeys(main1) if c not in (MIRROR_FORCE, SOLEMN_JUDGMENT, TRAP_STUN, m0, m1)]
    mine = [c for c in by_name[deck0]["main"] if c != MST]
    rng = random.Random(VIEW_SEED + 1)
    rng.shuffle(mine)
    hand0 = [MST, *mine[:8]]  # seat 0's hand and its draws to turn 7, the same in every duel but the own-hand control
    kind0 = monsters_of(deck0, by_name)
    swap = next(c for c in mine[8:] if c not in hand0 and (c in kind0) == (hand0[1] in kind0))  # seat 0 holds it in place of its second card
    _, _, reg = P.prepare(write_script(here / "probe.script", [f"decks {deck0} {deck1}"]))
    SET, SET_MONSTER, SUMMON = 1, 5, 4
    a_hand, b_hand = [MIRROR_FORCE, m0, *others[:4]], [SOLEMN_JUDGMENT, m1, *others[4:8]]
    base = {"hand0": hand0, "hand1": a_hand, "shuffle": VIEW_SEED + 2, "seat1": [(SET, MIRROR_FORCE), (SET_MONSTER, m0)], "turns": 7}
    variants = {
        "A": base,
        "B": {**base, "hand1": b_hand, "shuffle": VIEW_SEED + 3, "seat1": [(SET, SOLEMN_JUDGMENT), (SET_MONSTER, m1)]},
        "top and seed": {**base, "insert": [f"seed {VIEW_SEED + 50}", f"top 1 {others[9]} {others[8]}"]},
        "own hand": {**base, "hand0": [MST, swap, *hand0[2:]]},
        "opponent hand size": {**base, "seat1": [(SET, MIRROR_FORCE)]},
        "summon A": {**base, "seat1": [(SET, MIRROR_FORCE), (SUMMON, m0)], "turns": 3},
        "summon B": {**base, "hand1": [MIRROR_FORCE, m1, *others[:4]], "seat1": [(SET, MIRROR_FORCE), (SUMMON, m1)], "turns": 3},
        "mst A": {**base, "hand1": [MIRROR_FORCE, SOLEMN_JUDGMENT, m0, *others[:3]], "seat1": [(SET, MIRROR_FORCE), (SET, SOLEMN_JUDGMENT), (SET_MONSTER, m0)],
                  "seat0": ["summon", "mst"], "turns": 3},
        "mst B": {**base, "hand1": [TRAP_STUN, TRAP_STUN, m0, *others[4:7]], "shuffle": VIEW_SEED + 3, "seat1": [(SET, TRAP_STUN), (SET, TRAP_STUN), (SET_MONSTER, m0)],
                  "seat0": ["summon", "mst"], "turns": 3},
        "flip A": {**base, "seat0": ["summon", "battle", "attack"], "turns": 3},
        "flip B": {**base, "hand1": [MIRROR_FORCE, m1, *others[:4]], "seat1": [(SET, MIRROR_FORCE), (SET_MONSTER, m1)], "seat0": ["summon", "battle", "attack"], "turns": 3},
    }
    check(len(set(others[:4]) & set(others[4:8])) < 4, "the two hidden hands are the same")
    got, prompted, marks = {}, {}, {}
    for name, v in variants.items():
        head, _ = view_scripts(by_name, deck0, deck1, v)
        lines, cuts, marks[name], prompted[name] = play_view(reg, head, v)
        check(len(cuts) >= 3, f"{name}: seat 0 has too few decisions")
        got[name] = view_rows(here, name.replace(" ", "-"), lines, cuts)
    out = {"seat0_decisions": {k: len(v) for k, v in got.items()}, "seat1_prompts": prompted}
    # Hidden changes: rows byte for byte the same.
    check(prompted["A"] == 0 and prompted["B"] > 0, f"premise: the opponent has no prompt in A and one or more in B, not {prompted['A']} and {prompted['B']}")
    check(same(got["A"], got["B"]), "seat 0's rows change when only the opponent's hidden cards, its prompts and the Decks' unseen order change")
    full = sum(full_history(x) for x in got["A"])
    check(full > 0, "no row of A has a full history of 16 entries: the history's overflow is not exercised")
    out["identical_A_B"] = {"rows": len(got["A"]), "with_16_history_entries": full}
    check(same(got["A"], got["top and seed"]), "seat 0's rows change when a reseed and the opponent's Deck order are put before its decision")
    out["identical_top_and_seed"] = len(got["top and seed"])
    k = marks["mst A"].get("target")
    check(k is not None and k == marks["mst B"].get("target"), "seat 0 did not choose MST's target in both duels")
    # Up to and at the target choice; MST then destroys the card and the Graveyard shows it.
    check(same(got["mst A"][:k + 1], got["mst B"][:k + 1]), "seat 0's rows change when the opponent's Set cards are other cards (two copies of one card in B)")
    for name in ("mst A", "mst B"):
        x = got[name][k]
        hidden = [i for i, o in enumerate(x["options"]) if (o.get("spec") or "").startswith("os")]
        check(len(hidden) >= 2 and x["row"] is not None, f"{name}: MST's target choice does not offer two Set cards of the opponent")
        check(all(not x["arrays"]["actions_"][0, i, 1] and not x["arrays"]["actions_"][0, i, 2] for i in hidden), f"{name}: a hidden Set card's option names its card")
        check(len({int(x["row"]["group"][i]) for i in hidden}) == len(hidden), f"{name}: two hidden Set cards are merged into one option")
    out["mst_target"] = {"hidden_options": len(hidden), "identical_rows_to_the_target": k + 1,
                         "differing_after_MST_resolves": len([i for i in differing(got["mst A"], got["mst B"]) if i > k])}
    # Controls: visible changes, compared row by row.
    for a, b, what in (("A", "own hand", "seat 0's own hand"), ("A", "opponent hand size", "the opponent's hand size"),
                       ("summon A", "summon B", "the opponent's face-up monster")):
        diff = differing(got[a], got[b])
        check(diff, f"control: seat 0's rows do not change with {what}")
        out[f"rows_differing_{b.replace(' ', '_')}"] = f"{len(diff)} of {len(got[a])}"
    size = [i for i, (x, y) in enumerate(zip(got["A"], got["opponent hand size"])) if opponent_places(x) != opponent_places(y)]
    diffs = {tuple(sorted((opponent_places(got["opponent hand size"][i]) - opponent_places(got["A"][i])).items())) for i in size}
    check(size and all(len(d) == 1 for d in diffs), f"control: the opponent's kept card is not one more card in one place of seat 0's view ({diffs})")
    # A flipped card: the same until the attack flips it, then seen.
    k = marks["flip A"].get("attack")
    check(k is not None and k == marks["flip B"].get("attack"), "seat 0 did not attack in both duels")
    diff = differing(got["flip A"], got["flip B"])
    check(diff and min(diff) > k, f"flipped card: rows differ at {diff}, the attack is decision {k}")
    out["flip"] = {"identical_before_and_at_attack": k + 1, "differing_after": len(diff)}
    return out


def monsters_of(name, by_name):
    return set(kinds_of(name, by_name)[1])


# ---------------------------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--parity-batch", type=Path, help="a real batch: run the parity check over --rows")
    ap.add_argument("--rows", type=Path, help="player_rows.py's OUT for --parity-batch")
    ap.add_argument("--nets", default="1702", help="round 7's networks to check, comma separated")
    ap.add_argument("--rank-bin", type=Path, default=RANK_BIN if RANK_BIN.exists() else P.BIN)
    ap.add_argument("--limit", type=int, help="--parity-batch: the first N rows only")
    ap.add_argument("--every", type=int, help="--parity-batch: every Nth row only (row 0, N, 2N, ...)")
    ap.add_argument("--only", choices=("view",), help="run this check alone")
    args = ap.parse_args()
    workers = max(1, min(args.workers, 3))
    nets = args.nets.split(",")
    if args.parity_batch:
        result = parity(args.parity_batch.resolve(), args.rows.resolve(), nets, args.rank_bin, workers, args.limit, args.every)
        print(json.dumps(result, indent=1, default=str))
        return 1 if result["failures"] else 0
    results, failed = {}, []
    TEST_OUT.mkdir(parents=True, exist_ok=True)
    PR.refuse_committed(TEST_OUT)

    def run(name, fn):
        try:
            results[name] = fn()
            print(f"PASS {name}: {json.dumps(results[name], default=str)}", flush=True)
        except Failed as why:
            failed.append(name)
            print(f"FAIL {name}: {why}", flush=True)

    def privacy():
        try:
            PR.run(TEST_OUT / "none", HERE / "rows-must-not-be-here", log=lambda *a, **k: None)
        except SystemExit as why:
            check("would commit" in str(why), f"refused for another reason: {why}")
            check(not (HERE / "rows-must-not-be-here").exists(), "the refused folder was made")
            return {"refused": True}
        raise Failed("an output folder inside the repository was accepted")

    if args.only == "view":
        run("view", lambda: view_check(TEST_OUT / "view"))
        return 1 if failed else 0
    run("privacy", privacy)
    batch = synthetic_batch(TEST_OUT / "batch", workers)
    out = TEST_OUT / "rows"
    report = PR.run(batch, out, workers, log=lambda *a, **k: None)
    data = PR.load(PR.parts_of(out)[0])
    run("label", lambda: label_check(batch, out, data))
    run("left out", lambda: left_out_check(batch, TEST_OUT / "left-out", workers))
    run("parity", lambda: (lambda r: (check(r["failures"] == 0, f"{r['failures']} failures, such as {r['failure_examples'][:3]}"), r)[1])(
        parity(batch, out, ["1702", "1703", "1704"], args.rank_bin, workers, log=lambda *a, **k: None)))
    run("view", lambda: view_check(TEST_OUT / "view"))
    print(json.dumps({"rows_written": report["rows"], "games_written": report["games_written"], "failed": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
