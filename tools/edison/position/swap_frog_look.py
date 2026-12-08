#!/usr/bin/env python3
"""When do tournament players Special Summon Swap Frog from the hand? A count over imported replay logs.

    .venv/bin/python -I tools/edison/position/swap_frog_look.py --matches DIR [--out FILE.json] [--type "Frog Monarch"]

DIR holds <EVENT>/<NN>/{log.txt, meta.json} as import_exports.py writes them (players A and B, no names). The logs
alone are read, by duel_log.py: no engine, no decklist. A replay log shows both players' draws, so each hand is
followed card by card from the events (a card drawn, added or returned comes in; a card summoned, set, activated,
sent or banished from the hand goes out).

Swap Frog can be Special Summoned from the hand by discarding one other WATER monster. Two things are counted, for
players of --type (the deck type the tournament published; default Frog Monarch) and for everyone else apart:

- every such Special Summon: what was discarded, what the hand and Graveyard held just before, and what the player
  did in the rest of the turn (a Tribute Summon, cards sent from the Deck, a monster returned to the hand, an attack);
- every own Main Phase 1 entered with Swap Frog and another WATER monster in hand, whether or not the player then
  Special Summoned it that turn: how often the option was taken, by what else the hand held.

A Level 5 or higher monster Normal Summoned is called a Tribute Summon; "a Monarch" is a card whose name ends in
"Monarch". Nothing here names a player; the output is counts.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import duel_log as L  # noqa: E402

DB = HERE.parents[2] / "assets/locale/en/cards.cdb"
SWAP, TREE = "swap frog", "treeborn frog"


def norm(name):
    return re.sub(r"\s+", " ", (name or "").replace("–", "-").replace("—", "-").replace('"', "").strip().lower())


def card_data():
    """{normalised name: (is a monster, is WATER, level)} from the cards database."""
    db = sqlite3.connect(DB)
    rows = {r[0]: r[1:] for r in db.execute("select id, type, attribute, level from datas")}
    out = {}
    for code, name in db.execute("select id, name from texts"):
        if code in rows:
            kind, attribute, level = rows[code]
            out.setdefault(norm(name), (bool(kind & 1), bool(attribute & 2), level & 0xff))
    return out


class Side:
    def __init__(self):
        self.hand, self.gy, self.M, self.S = Counter(), Counter(), {}, {}

    def copy(self):
        c = Side()
        c.hand, c.gy, c.M, c.S = Counter(self.hand), Counter(self.gy), dict(self.M), dict(self.S)
        return c


def leave(side, place, name):
    zone, at = place
    if zone == "hand":
        if side.hand[name] > 0:
            side.hand[name] -= 1
    elif zone == "gy":
        if side.gy[name] > 0:
            side.gy[name] -= 1
    elif zone in ("M", "S"):
        held = side.M if zone == "M" else side.S
        if held.get(at) == name:
            del held[at]
        else:
            for k, v in list(held.items()):
                if v == name:
                    del held[k]
                    break


def enter(side, place, name):
    zone, at = place
    if zone == "hand":
        side.hand[name] += 1
    elif zone == "gy":
        side.gy[name] += 1
    elif zone == "M":
        side.M[at] = name
    elif zone in ("S", "F"):
        side.S[at if zone == "S" else "F"] = name


def apply(sides, e):
    side, k, name = sides.get(e["actor"]), e["kind"], norm(e.get("card"))
    if side is None:
        return
    if k == "draw":
        side.hand[name] += 1
    elif k == "mill":
        side.gy[name] += 1
    elif k in ("move", "random"):
        leave(side, tuple(e["src"]), name)
        enter(side, tuple(e.get("dst", ("gy", None))), name)
    elif k == "summon" and e["how"] != "flip":
        leave(side, tuple(e["src"]), name)
        enter(side, tuple(e["dst"]), name)
    elif k == "activate" and tuple(e["src"]) != tuple(e["dst"]):
        leave(side, tuple(e["src"]), name)
        enter(side, tuple(e["dst"]), name)
    elif k == "token":
        if e.get("removed"):
            for s in sides.values():
                if s.M.get(e["at"][1]) == "token":
                    del s.M[e["at"][1]]
                    break
        elif "atk" not in e:
            side.M[e["at"][1]] = "token"


def hand_facts(side, data, without=()):
    """What a hand holds besides one Swap Frog and the cards in `without` (the discard, when it has already gone)."""
    hand = Counter(side.hand)
    for name in (SWAP, *without):
        if hand[name] > 0:
            hand[name] -= 1
    names = list(hand.elements())
    high = [n for n in names if data.get(n, (False, False, 0))[0] and data[n][2] >= 5]
    return {"treeborn_in_hand": hand[TREE] > 0, "tribute_monster_in_hand": bool(high), "monarch_in_hand": any(n.endswith("monarch") for n in high),
            "other_water_in_hand": sum(1 for n in names if data.get(n, (False, False, 0))[:2] == (True, True)),
            "second_swap_frog_in_hand": hand[SWAP] > 0}


def game_rows(events, data, only):
    """(summons, chances) of player `only` in one game. A summon: the facts just before it and what followed that turn.
    A chance: an own Main Phase 1 entered with Swap Frog and another WATER monster in hand."""
    other = {"A": "B", "B": "A"}
    sides = {"A": Side(), "B": Side()}
    before = []  # the table before each event
    for e in events:
        before.append({X: s.copy() for X, s in sides.items()})
        apply(sides, e)
    turn_player = {}
    for e in events:
        if e["kind"] == "phase" and e["actor"] in sides:
            turn_player.setdefault(e["turn"], e["actor"])
    by_turn = {}
    for j, e in enumerate(events):
        by_turn.setdefault(e["turn"], []).append(j)

    def rest_of_turn(j, X):
        after = [events[i] for i in by_turn[events[j]["turn"]] if i > j and events[i]["actor"] == X]
        normal = [norm(e["card"]) for e in after if e["kind"] == "summon" and e["how"] == "normal"]
        tribute = [n for n in normal if data.get(n, (False, False, 0))[2] >= 5]
        swap_left = next((e for e in after if e["kind"] == "move" and norm(e["card"]) == SWAP and e["src"][0] == "M"), None)
        return {"tribute_summon_after": bool(tribute), "monarch_summoned_after": any(n.endswith("monarch") for n in tribute),
                "normal_summon_after": bool(normal),
                "sent_from_deck_after": sorted({norm(e["card"]) for e in after if e["kind"] == "move" and e["src"][0] == "deck" and tuple(e.get("dst", ("gy", None)))[0] == "gy"}),
                "returned_to_hand_after": sorted({norm(e["card"]) for e in after if e["kind"] == "move" and e["src"][0] == "M" and tuple(e["dst"])[0] == "hand"}),
                "swap_frog_attacked": any(e["kind"] == "attack" and norm(e["card"]) == SWAP for e in after),
                "swap_frog_left_field_to": None if swap_left is None else tuple(swap_left.get("dst", ("gy", None)))[0]}

    summons, chances, summoned_turns = [], [], set()
    for j, e in enumerate(events):
        X = e["actor"]
        if e["kind"] == "summon" and e["how"] == "special" and norm(e["card"]) == SWAP and e["src"][0] == "hand" and X == only:
            # the discard is the line just before or just after the Summon
            near = [i for i in range(max(0, j - 3), min(len(events), j + 4)) if i != j and events[i]["actor"] == X and events[i]["kind"] == "move"
                    and events[i]["src"][0] == "hand" and tuple(events[i].get("dst", ("gy", None)))[0] == "gy" and events[i]["turn"] == e["turn"]]
            near.sort(key=lambda i: (abs(i - j), i))
            discard = norm(events[near[0]]["card"]) if near else None
            at = min([j] + near[:1])
            mine, theirs = before[at][X], before[at][other[X]]
            earlier = [events[i] for i in by_turn[e["turn"]] if i < at and events[i]["actor"] == X]
            row = {"turn": e["turn"], "own_turn": turn_player.get(e["turn"]) == X, "discard": discard, **hand_facts(mine, data, [discard] if discard else []),
                   "treeborn_in_graveyard": mine.gy[TREE] > 0, "own_monsters": len(mine.M), "opponent_monsters": len(theirs.M), "opponent_backrow": len(theirs.S),
                   "normal_summon_used_before": any(x["kind"] == "summon" and x["how"] in ("normal", "set") and tuple(x["dst"])[0] == "M" for x in earlier),
                   "nth_this_turn": 1 + sum(1 for x in earlier if x["kind"] == "summon" and x["how"] == "special" and norm(x["card"]) == SWAP and x["src"][0] == "hand"),
                   **rest_of_turn(j, X)}
            summons.append(row)
            summoned_turns.add((e["turn"], X))
    for j, e in enumerate(events):
        X = e["actor"]
        if e["kind"] == "phase" and e.get("phase") == "main1" and X == only and turn_player.get(e["turn"]) == X:
            mine, theirs = before[j][X], before[j][other[X]]
            facts = hand_facts(mine, data)
            if mine.hand[SWAP] > 0 and facts["other_water_in_hand"] > 0:
                later = [events[i] for i in by_turn[e["turn"]] if i > j and events[i]["actor"] == X and events[i]["kind"] == "summon" and tuple(events[i]["dst"])[0] == "M"
                         and events[i]["src"][0] == "hand"]
                normal = [norm(x["card"]) for x in later if x["how"] == "normal"]
                did = ("a Tribute Summon" if any(data.get(n, (False, False, 0))[2] >= 5 for n in normal) else "Swap Frog Normal Summoned" if SWAP in normal
                       else "another monster Normal Summoned" if normal else "a monster Set" if any(x["how"] == "set" for x in later) else "no Normal Summon or Set")
                chances.append({"turn": e["turn"], "taken": (e["turn"], X) in summoned_turns, "did": did, **facts, "treeborn_in_graveyard": mine.gy[TREE] > 0,
                                "own_monsters": len(mine.M), "opponent_monsters": len(theirs.M), "opponent_backrow": len(theirs.S)})
    return summons, chances


def share(rows, keep):
    hit = [r for r in rows if keep(r)]
    return {"of": len(rows), "count": len(hit), "share": round(len(hit) / len(rows), 3) if rows else None}


def taken(rows, keep):
    sub = [r for r in rows if keep(r)]
    return {"chances": len(sub), "taken": sum(r["taken"] for r in sub), "share": round(sum(r["taken"] for r in sub) / len(sub), 3) if sub else None}


def why(r):
    """One label a Summon, by what the turn then shows, the first that fits."""
    if r["tribute_summon_after"]:
        return "a Tribute Summon followed that turn"
    if r["returned_to_hand_after"] and r["normal_summon_after"]:
        return "a monster returned to the hand and another Normal Summon"
    if r["discard"] == TREE or TREE in r["sent_from_deck_after"]:
        return "Treeborn Frog put in the Graveyard, no Tribute Summon that turn"
    if r["sent_from_deck_after"]:
        return "another card sent from the Deck, nothing else"
    return "none of these"


def table(summons, chances):
    both = lambda r: r["treeborn_in_hand"] and r["monarch_in_hand"]  # noqa: E731  (the owner's rule)
    return {
        "special_summons_from_hand": len(summons),
        "what_was_discarded": dict(Counter(r["discard"] or "not found beside the Summon" for r in summons).most_common()),
        "what_the_turn_then_shows": dict(Counter(why(r) for r in summons).most_common()),
        "just_before_the_summon": {
            "Treeborn Frog in hand (the discard counted)": share(summons, lambda r: r["treeborn_in_hand"] or r["discard"] == TREE),
            "a Monarch in hand": share(summons, lambda r: r["monarch_in_hand"]),
            "a Level 5 or higher monster in hand": share(summons, lambda r: r["tribute_monster_in_hand"]),
            "both: Treeborn Frog in hand (the discard counted) and a Monarch in hand": share(summons, lambda r: (r["treeborn_in_hand"] or r["discard"] == TREE) and r["monarch_in_hand"]),
            "Treeborn Frog already in the Graveyard": share(summons, lambda r: r["treeborn_in_graveyard"]),
            "no Treeborn Frog in hand or Graveyard": share(summons, lambda r: not (r["treeborn_in_hand"] or r["discard"] == TREE or r["treeborn_in_graveyard"])),
            "the Normal Summon already used": share(summons, lambda r: r["normal_summon_used_before"]),
            "the opponent has no set or face-up Spell or Trap": share(summons, lambda r: r["opponent_backrow"] == 0),
            "on the player's own turn": share(summons, lambda r: r["own_turn"]),
        },
        "after_the_summon_that_turn": {
            "a Tribute Summon": share(summons, lambda r: r["tribute_summon_after"]),
            "of a Monarch": share(summons, lambda r: r["monarch_summoned_after"]),
            "Treeborn Frog sent from the Deck": share(summons, lambda r: TREE in r["sent_from_deck_after"]),
            "a monster returned to the hand": share(summons, lambda r: bool(r["returned_to_hand_after"])),
            "Swap Frog attacked": share(summons, lambda r: r["swap_frog_attacked"]),
        },
        "chances_at_main_phase_1": {
            "all": taken(chances, lambda r: True),
            "Treeborn Frog and a Monarch in hand": taken(chances, both),
            "Treeborn Frog in hand, no Monarch": taken(chances, lambda r: r["treeborn_in_hand"] and not r["monarch_in_hand"]),
            "a Monarch in hand, no Treeborn Frog in hand": taken(chances, lambda r: r["monarch_in_hand"] and not r["treeborn_in_hand"]),
            "neither in hand": taken(chances, lambda r: not r["monarch_in_hand"] and not r["treeborn_in_hand"]),
            "neither in hand, Treeborn Frog in the Graveyard": taken(chances, lambda r: not r["monarch_in_hand"] and not r["treeborn_in_hand"] and r["treeborn_in_graveyard"]),
            "neither in hand, no Treeborn Frog in the Graveyard": taken(chances, lambda r: not r["monarch_in_hand"] and not r["treeborn_in_hand"] and not r["treeborn_in_graveyard"]),
            "a Monarch in hand, Treeborn Frog in the Graveyard": taken(chances, lambda r: r["monarch_in_hand"] and r["treeborn_in_graveyard"]),
            "the opponent has a Spell or Trap on the field": taken(chances, lambda r: r["opponent_backrow"] > 0),
            "the opponent has none": taken(chances, lambda r: r["opponent_backrow"] == 0),
            "the player has no monster": taken(chances, lambda r: r["own_monsters"] == 0),
            "the player has a monster": taken(chances, lambda r: r["own_monsters"] > 0),
            "Treeborn Frog in hand": taken(chances, lambda r: r["treeborn_in_hand"]),
            "no Treeborn Frog in hand": taken(chances, lambda r: not r["treeborn_in_hand"]),
        },
        "what_else_the_turn_shows_when_not_taken": dict(Counter(r["did"] for r in chances if not r["taken"]).most_common()),
        "what_else_the_turn_shows_when_taken": dict(Counter(r["did"] for r in chances if r["taken"]).most_common()),
        "summons_in_a_turn_that_was_not_a_chance_at_main_phase_1_or_were_a_second_one": len(summons) - sum(r["taken"] for r in chances),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--matches", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--type", default="Frog Monarch", help="the published deck type counted apart from the rest")
    args = parser.parse_args()
    data = card_data()
    rows = {"of the type": ([], []), "everyone else": ([], [])}
    games = matches = unread = 0
    for meta_path in sorted(args.matches.glob("*/*/meta.json")):
        meta = json.loads(meta_path.read_text())
        log = meta_path.parent / "log.txt"
        if not log.exists():
            continue
        events, bad = L.read(log.read_text())
        unread += len(bad)
        matches += 1
        types = {X: (((meta.get("lists") or {}).get(X) or {}).get("type") or "") for X in "AB"}
        for number, game in L.games(events).items():
            games += 1
            for X in "AB":
                summons, chances = game_rows(game["events"], data, X)
                key = "of the type" if types[X] == args.type else "everyone else"
                rows[key][0].extend(summons)
                rows[key][1].extend(chances)
    report = {"matches": matches, "games": games, "log_lines_not_read": unread, "type": args.type,
              **{key: table(s, c) for key, (s, c) in rows.items()}}
    text = json.dumps(report, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
