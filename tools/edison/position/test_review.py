#!/usr/bin/env python3
"""review.py's test on one of our own engine's duels, never a real log.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/test_review.py [--game 2] [--cap 60] [--count 6]

The duel is played, written as a Dueling Book log and matched exactly as test_match_log.py does (its game numbering, lists
and seeds), into /home/mada/ygo-agent/build/edison-position/tests/review/. review.py then makes --count positions from it
(round 7 networks, a small search budget) and the test checks:
  - positions are produced, each with its replay checks passed (table hash and options) and its name check run, finding
    nothing; every position is a decision the log establishes (evidence other than "none"), and key.md says how many
    were dropped as "none";
  - the key against the truth, not against the decisions file it was made from (that check was circular): the original
    duel's own choice at each position, found by the state before it, is in the option key.md calls played, or leads to the
    same state (at the positions where the original duel stood: the same state, or else the one original decision with the
    same turn, phase, player, kind and option rows; the others are counted);
  - the name check is not blind: a hidden name planted in the view is found; a hidden copy of a public name in an
    opponent's hidden-move line is found; names are whole and longest first (a public "Kuriboh" does not hide a hidden
    "Winged Kuriboh", and a hidden "Kuriboh" is no hit inside a public "Winged Kuriboh");
  - say(): the opponent's Set Field Spell from the hand, face-down banishment from the hand, a card returned, placed or
    moved from the hand to the (top of the) Deck, a Set from the Deck, a card added at random from the Deck and a draw
    name no card and are hidden moves; the same events of the acting player's own name the card; an opponent's event of an
    unknown kind is generic;
  - merging: copies in one place merge; copies in the hand and in the Deck do not, and each says where; a card of yours
    never merges with the opponent's; options written by place that read alike get an ordinal;
  - positions.md holds no answer (no "Played", no percentages), and key.md holds every position's;
  - refused: a game whose report is not clean, a game without a replay check or whose replay check is not equal to the
    matcher's end, and an output folder git would commit from.
Exit 1 when any check fails.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import duel_log as L  # noqa: E402
import match_log as M  # noqa: E402
import position as P  # noqa: E402
import review as R  # noqa: E402
import test_match_log as TM  # noqa: E402

OUT = P.OUT / "tests" / "review"
FAILS = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILS.append(what)


def make_game(game, cap):
    """A clean self-test game: test_match_log.py's game `game` (or the next clean one), into OUT/match/game-N."""
    TM.OUT = OUT / "match"
    TM.OUT.mkdir(parents=True, exist_ok=True)
    empty = TM.OUT / "empty.txt"
    empty.write_text("")
    _, _, reg = P.prepare(empty)
    names = sorted(line.split()[0] for line in Path(reg).read_text().splitlines())
    lists = {}
    for line in Path(reg).read_text().splitlines():
        name, path = line.split()
        z = M.read_ydk(path)
        lists[name] = {"main": z["main"], "extra": z["extra"]}
    for g in range(game, game + 6):
        d0 = names[g % len(names)]
        d1 = names[(g + 1 + (g // len(names)) % (len(names) - 1)) % len(names)]
        row = TM.play_and_match((g, d0, d1, cap, reg, lists))
        print(f"self-test game {g}: {d0} against {d1}: {row.get('class')}")
        if row.get("class") == R.CLEAN:
            return TM.OUT / f"game-{g}", (d0, d1)
    raise SystemExit("no clean game in six")


def parse(text, code):
    """One log line's event as duel_log reads it, as gameN.events.jsonl holds it (places as lists), for player B."""
    for pattern, kind, build in L.RULES:
        m = re.fullmatch(pattern, text)
        if m:
            e = {"kind": kind, "actor": "B", "text": text, "turn": 1, **build(m)}
            e["code"] = code
            return json.loads(json.dumps(e))
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", type=int, default=2)
    ap.add_argument("--cap", type=int, default=60)
    ap.add_argument("--count", type=int, default=6)
    a = ap.parse_args()
    folder, decks = make_game(a.game, a.cap)
    out = OUT / "positions"
    if out.exists():
        shutil.rmtree(out)
    args = argparse.Namespace(match=folder, game=1, out=out, count=a.count, round=7, types=None, seed=R.SEED, budget=16, depth=24, max_candidates=3)
    made = R.review(args)
    ps = made["positions"]
    check(len(ps) == min(a.count, made["candidates"]) and len(ps) > 0, f"{len(ps)} positions made from {made['candidates']} candidates")
    check(all(p["checks"]["table_hash_equal"] and p["checks"]["options_equal"] for p in ps), "every position replayed to the decision's table hash and options")
    check(all(p["checks"]["names_checked"] > 0 and not p["checks"]["name_problems"] for p in ps), "the name check ran on every position and found nothing")
    check(all(p["evidence"] in R.ESTABLISHED for p in ps), "every position is a decision the log establishes")
    md, key = (out / "positions.md").read_text(), (out / "key.md").read_text()
    none = made["excluded"].get("evidence none (the log does not establish the choice)", 0)
    check(f"{none} decisions of the reviewed kinds were dropped as 'none'" in key, f"key.md says how many were dropped as 'none' ({none})")

    # The key against the truth: the original duel's choice at the same state.
    original = [json.loads(x) for x in (folder / "original.jsonl").read_text().splitlines() if x.strip()]
    ds = [json.loads(x) for x in (folder / "game1.decisions.jsonl").read_text().splitlines() if x.strip()]
    truth = []
    for p in ps:
        d = ds[p["decision"]]
        rows = [o["row"] for o in d["options"]]
        # The original's decision at the same point: by the state when the matcher stands in it; else the one decision of
        # the original with this turn, phase, player, kind and option rows (a zone picked otherwise changes every later
        # table hash, not the options).
        same = [o for o in original if o["before"] == d["before_signature"]] or \
               [o for o in original if (o["turn"], o["phase"], o["seat"], o["msg"]) == (d["turn"], d["phase"], d["seat"], d["msg"]) and o["before"][3] == rows]
        if len(same) != 1:
            continue  # the original never stood there, or not once only: not comparable
        o = same[0]
        group = next(g for g in p["options"] if g["letter"] == p["player"])
        truth.append(o["chosen"] in group["indices"] or o["after"] == d["after_signature"])
    check(bool(truth) and all(truth), f"key.md's played option is the original duel's choice (or leads to the same state) in {sum(truth)} of the "
          f"{len(truth)} positions whose state the original stood in ({len(ps) - len(truth)} others)")

    # Not blind.
    p = ps[0]
    shown = P.run("show", *P.prepare(Path(p["script"])), P.NO_NETS, nice=True)
    g = R.load(folder, 1)
    names = P.names_by_code()
    seen, hid = R.board_cards(shown, p["seat"], g["extra"][p["seat"]])
    public = Counter({names[c]: v for c, v in seen.items()})
    hidden = Counter({names[c]: v for c, v in hid.items()})
    universe = set(public) | set(hidden)
    hidden_only = sorted(n for n in hidden if n not in public)
    view = "\n".join(p["view"])
    check(not R.name_check(view, [], [], universe, public, hidden, set()), "the view as made passes")
    check(bool(hidden_only) and bool(R.name_check(view + f"\n- Opponent's hand: {hidden_only[0]}", [], [], universe, public, hidden, set())),
          "a hidden name planted in the view is found")
    both = sorted(n for n in hidden if n in public)
    if both:
        line = (f"Opponent: Returned {both[0]} from the hand to the top of the Deck", [], True)
        check(bool(R.name_check(view, [], [line], universe, public, hidden, set())), f"a hidden copy of a public name in an opponent's hidden move is found")
    else:
        check(bool(R.name_check("", [], [("Opponent: Returned Kuriboh from the hand to the Deck", [], True)], {"Kuriboh"}, Counter(Kuriboh=1), Counter(Kuriboh=1), set())),
              "a hidden copy of a public name in an opponent's hidden move is found (no such name in this game: a made-up one)")
    u = {"Kuriboh", "Winged Kuriboh"}
    check(bool(R.name_check("M-1 Kuriboh; M-2 Winged Kuriboh", [], [], u, Counter(Kuriboh=1), Counter({"Winged Kuriboh": 1}), set())),
          "a public 'Kuriboh' does not hide a hidden 'Winged Kuriboh'")
    check(not R.name_check("M-1 Winged Kuriboh", [], [], u, Counter({"Winged Kuriboh": 1}), Counter(Kuriboh=1), set()),
          "a hidden 'Kuriboh' is no hit inside a public 'Winged Kuriboh'")
    check(R.find_names("Winged Kuriboh and Kuriboh", u) == Counter({"Winged Kuriboh": 1, "Kuriboh": 1}), "names counted whole, each once")

    # say(): the forms that used to pass unchanged.
    code = next(c for c in seen if names.get(c))
    card = names[code]
    forms = [f"Set Field Spell {card} from hand (2/5)", f"Banished {card} from hand (1/4) face-down", f"Returned {card} from hand (3/5) to top of deck",
             f"Placed {card} from hand (2/5) to top of deck", f"Moved {card} from hand (1/3) to Deck", f"Set {card} from Deck to S-2",
             f"Randomly added {card} from Deck to hand", f"Drew {card}"]
    ok_opp, ok_own = [], []
    for text in forms:
        e = parse(text, code)
        if e is None:
            ok_opp.append((text, "not read"))
            continue
        opp, own = R.say(e, False, names), R.say(e, True, names)
        if card in opp[0] or not opp[2]:
            ok_opp.append((text, opp))
        if card not in own[0] or own[2]:
            ok_own.append((text, own))
    check(not ok_opp, f"the opponent's hidden moves name no card and are marked hidden ({len(forms)} forms){': ' + str(ok_opp) if ok_opp else ''}")
    check(not ok_own, f"the same events of the acting player name the card{': ' + str(ok_own) if ok_own else ''}")
    odd = R.say({"kind": "something new", "actor": "B", "text": f"Did a thing to {card}", "card": card, "code": code}, False, names)
    check(card not in odd[0] and odd[2], "an opponent's event of an unknown kind is generic")
    public_ok = R.say(parse(f"Sent {card} from hand (2/5) to GY", code), False, names)
    check(card in public_ok[0] and not public_ok[2], "an opponent's card sent from the hand to the Graveyard is named")

    # Merging across places.
    row = next(o["row"] for d in ds for o in d["options"] if R.card_id(o["row"]) > 1)
    cid = R.card_id(row)
    nm = P.names_by_id()[cid]
    other = f"{(int(row[:2], 16) + 1) % 256:02x}" + row[2:]
    third = f"{(int(row[:2], 16) + 2) % 256:02x}" + row[2:]
    pl = lambda mine, place: {"visible": True, "name": nm, "where": "", "mine": mine, "place": place, "own_deck": place == "deck" and mine}  # noqa: E731
    groups, _ = R.merge([row, other, third], P.names_by_id(), [pl(True, "deck"), pl(True, "deck"), pl(True, "mzone")])
    check(len(groups) == 2 and groups[0]["indices"] == [0, 1] and groups[0]["words"].endswith("from your Deck") and groups[1]["words"].endswith("on your field"),
          f"Deck copies merge; a copy on the field does not, and each says where: {[g['words'] for g in groups]}")
    groups, _ = R.merge([row, other], P.names_by_id(), [pl(True, "hand"), pl(False, "hand")])
    check(len(groups) == 2, "your card never merges with the opponent's")
    hidden_pl = {"visible": False, "name": nm, "where": "a card in the opponent's hand", "mine": False, "place": "hand", "own_deck": False}
    groups, was = R.merge([row, other], P.names_by_id(), [hidden_pl, hidden_pl])
    check(len(groups) == 2 and groups[0]["words"] != groups[1]["words"] and "#1" in groups[0]["words"] and set(was) == {"A", "B"} and nm not in groups[0]["words"] + groups[1]["words"],
          f"options written by place that read alike get an ordinal and no name: {[g['words'] for g in groups]}")

    check("Played" not in md and "%" not in md and all(f"## Position {p['number']}" in md for p in ps), "positions.md shows every position and no answer")
    check(all(f"Played: **{p['player']}." in key for p in ps), "key.md gives every position's answer")
    check("both deck types" in md, "positions.md says the reader is told both deck types")

    # Refusals.
    for what, change in (("a game with a life-point gap", lambda r: r.update(outcome="followed with a life-point gap")),
                         ("a game without a replay check", lambda r: r.pop("replay_check", None)),
                         ("a game whose replay check differs from the matcher's end", lambda r: r["replay_check"].update(equal_to_matcher=False))):
        bad = OUT / "refused"
        if bad.exists():
            shutil.rmtree(bad)
        shutil.copytree(folder, bad)
        report = json.loads((bad / "game1.report.json").read_text())
        change(report)
        (bad / "game1.report.json").write_text(json.dumps(report))
        try:
            R.load(bad, 1)
            check(False, f"{what} is refused")
        except SystemExit:
            check(True, f"{what} is refused")
    tracked = HERE / "review-output-test"
    try:
        R.refuse_tracked(tracked)
        check(False, "an output folder git would commit from is refused")
    except SystemExit:
        check(True, "an output folder git would commit from is refused")
    check(not tracked.exists(), "nothing written there")

    (OUT / "result.json").write_text(json.dumps({"decks": decks, "positions": len(ps), "candidates": made["candidates"], "excluded": made["excluded"],
                                                 "selection": made["selection"], "seconds": made["seconds"], "failures": FAILS}, indent=1) + "\n")
    print(f"{len(FAILS)} failures")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
