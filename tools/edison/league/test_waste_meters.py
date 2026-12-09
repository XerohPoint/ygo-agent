#!/usr/bin/env python3
"""waste_meters.py's tests. Exit 0 only if every check holds. A minute, CPU.

    nice -n 19 env JAX_PLATFORMS=cpu /home/mada/ygo-agent/.venv/bin/python tools/edison/league/test_waste_meters.py [--workers 2]

Made-up views for each meter (a table with cards in places, snapshots of what each seat sees), and games between networks
on seeds 108950000 onward (round 6's and round 7's networks, under .../meters-test/unit). No recorded game of a person is
read here.

  meter 1..6   each on a small table with the count worked out by hand, with the case that must not count beside the one that must
  views        the meters read the keys a view of the play binary has and no other
  driver       a fake engine: each decision is the top logit among the options `allowed`, the net asked is the acting seat's,
               the game stops where the duel is over, and a game past the cap is refused
  games        real games between two networks: each seat's decisions are its own network's, a result is read, a rerun plays
               nothing, a record written from a game replays to the same views and the same meters
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import waste_meters as W  # noqa: E402

FAILS = []
CODES = {"MST": 200, "BW": 100, "HS": 210, "BRAIN": 300, "FROG": 400, "OPPCARD": 410, "ROYAL": 500, "TRIBUTE": 600, "BOOK": 700, "ENEMY": 800, "MINE": 120, "THEIRS": 420,
         "TORRENT": 900, "BOTTOMLESS": 910, "MF": 930, "DDV": 940, "HALF": 950, "PLAIN": 960}
NAMES = {"HS": "Heavy Storm", "MF": "Mirror Force", "DDV": "Deck Devastation Virus", "TORRENT": "Torrential Tribute"}
CARDS = W.Cards({v: NAMES.get(k, k) for k, v in CODES.items()}, {200: 2, 210: 2, 300: 2, 500: 4, 700: 2, 800: 2, 900: 4, 910: 4, 100: 4, 400: 1, 410: 1, 120: 1, 420: 1, 600: 1, 930: 4, 940: 4, 950: 4, 960: 4},
                {500: {800}, 950: {"half"}})  # Royal Oppression: pay 800 Life Points; HALF: pay half your LP; PLAIN: no payment in its text


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    if not ok:
        FAILS.append(what)
    return ok


# ---------------------------------------------------------------- a table of made-up views

class Table:
    """Cards in places for both seats; snap() takes what each seat sees at one decision, as the play binary's `view` gives it."""

    def __init__(self):
        self.cards = {}  # id -> {"code", "seat", "place", "pos"}
        self.n = 0
        self.turn, self.tp, self.phase = 1, 0, "main1"
        self.lp = [8000, 8000]
        self.steps = []

    def add(self, seat, place, code, pos=1):
        self.n += 1
        self.cards[self.n] = {"code": code, "seat": seat, "place": place, "pos": pos}
        return self.n

    def move(self, i, seat=None, place=None):
        c = self.cards[i]
        c["seat"] = c["seat"] if seat is None else seat
        c["place"] = c["place"] if place is None else place

    def listing(self, seat, place, viewer):
        mine = [(i, c) for i, c in sorted(self.cards.items()) if c["seat"] == seat and c["place"] == place]
        out = []
        for seq, (i, c) in enumerate(mine):
            public = seat == viewer or place == "grave" or c["pos"] & 5
            out.append({"seq": seq, "pos": c["pos"], "code": c["code"], "id": i, "atk": 1000, "def": 1000, "remembered": False} if public else {"seq": seq, "pos": c["pos"], "code": None})
        return out

    def link(self, player, code, targets=()):
        return {"player": player, "code": code, "from": "szone", "targets": [
            {"controller": self.cards[t]["seat"], "place": "szone", "card": {"seq": 0, "pos": self.cards[t]["pos"], "code": self.cards[t]["code"], "id": t, "atk": -1, "def": -1, "remembered": False}} for t in targets]}

    def view(self, viewer, actor, msg, options, chain):
        seats = []
        for s in (0, 1):
            d = {}
            if s == viewer:
                d["hand"] = self.listing(s, "hand", viewer)
            else:
                d["hand_count"], d["hand_known"] = len([1 for c in self.cards.values() if c["seat"] == s and c["place"] == "hand"]), []
            for place in ("monsters", "spells", "grave", "removed"):
                d[place] = self.listing(s, place, viewer)
            if s == viewer:
                d["extra"] = []
            d.update(extra_count=0, deck_count=30)
            seats.append(d)
        v = {"ok": True, "viewer": viewer, "decision": len(self.steps), "decks": ["a", "b"], "status": "OK", "seat": actor, "turn": self.turn, "turn_player": self.tp, "phase": self.phase,
             "phase_id": 0, "lp": list(self.lp), "chain": chain, "attack": None, "seats": seats}
        if viewer == actor:
            v["msg"], v["options"] = msg, options
        return v

    def snap(self, actor, msg, options, chosen, chain=()):
        chain = [dict(link) for link in chain]
        self.steps.append({"views": [self.view(0, actor, msg, options, chain), self.view(1, actor, msg, options, chain)], "chosen": chosen})

    def end(self, winner=0):
        over = {"ok": True, "viewer": 0, "decision": len(self.steps), "decks": ["a", "b"], "status": "OVER", "winner": winner, "reason": 1, "truncated": False}
        self.steps.append({"views": [dict(over), dict(over, viewer=1)], "chosen": None})
        return self.steps


def opt(act=0, code=None, spec="", phase=0):
    return {"row": "", "spec": spec, "code": code, "act": act, "phase": phase, "finish": False, "position": 0, "effect": -1, "number": 0, "place": 0, "attribute": 0}


PASS = opt(9)
ACT, ATK, DIRECT = 8, 6, 7
IDLE, CHAIN, CARD, BATTLE, TRIBUTE_MSG = "select_idlecmd", "select_chain", "select_card", "select_battlecmd", "select_tribute"


def read(steps):
    return W.read_game(steps, CARDS)


# ---------------------------------------------------------------- the tests

def test_meter1():
    t = Table()
    for _ in range(5):
        t.add(0, "hand", 1)
    for _ in range(4):
        t.add(1, "hand", 1)
    t.add(0, "monsters", 120)
    t.snap(0, IDLE, [opt(0, phase=3)], 0)                       # turn 1, seat 0: hand 5 field 1; seat 1: hand 4 field 0
    t.turn, t.tp = 2, 1
    drawn = t.add(1, "hand", 1)
    t.add(1, "monsters", 420)
    t.add(1, "spells", 100, 5)
    t.snap(1, IDLE, [opt(0, phase=3)], 0)                       # turn 2: seat 1 drew: hand 5 field 2; seat 0 unchanged
    t.move(drawn, place="grave")
    t.turn, t.tp = 3, 0
    t.snap(0, IDLE, [opt(0, phase=3)], 0)                       # turn 3: seat 1 hand 4, field 2
    r = read(t.end())
    check([row["turn"] for row in r["turns"]] == [1, 2, 3] and r["turns"][0]["hand"] == [5, 4] and r["turns"][0]["field"] == [1, 0] and r["turns"][1]["hand"] == [5, 5] and r["turns"][1]["field"] == [1, 2],
          "meter 1: each turn is read at its first decision, hand and field of both seats")
    g0 = [g["gap"] for g in r["seats"][0]["m1"]["gap_by_turn"]]
    g1 = [g["gap"] for g in r["seats"][1]["m1"]["gap_by_turn"]]
    check(g0 == [6 - 4, 6 - 7, 6 - 6] and g1 == [-x for x in g0], f"meter 1: the gap, own hand+field less the opponent's, by hand {g0}, the other seat's the negative")
    a0, a1 = r["seats"][0]["m1"]["after_own_turn"], r["seats"][1]["m1"]["after_own_turn"]
    check([(a["turn"], a["hand"], a["hand_and_field"]) for a in a0] == [(1, 5, 6), (3, 5, 6)] and a0[0]["read_at_step"] == 1 and a0[1]["read_at"] == "the last decision",
          "meter 1: after own turn 1 is read at turn 2's first decision, the last turn at the last decision")
    check([(a["turn"], a["hand"], a["hand_and_field"]) for a in a1] == [(2, 4, 6)], "meter 1: the other seat's own turn 2, after the hand-size discard, hand 4 field 2")


def spell_scenario(kind):
    """Seat 0 has Black Whirlwind (a Trap) set and a card in hand: MST (a Spell). kind: target own / target opponent / cost / destroy all / two traps / monster."""
    t = Table()
    bw = t.add(0, "spells", CODES["BW"], 5)
    foe = t.add(1, "spells", 410 if False else CODES["BW"], 5)
    mon = t.add(0, "monsters", CODES["MINE"])
    mst = t.add(0, "hand", CODES["MST"] if kind not in ("destroy all", "monster") else CODES["HS"])
    t.snap(0, IDLE, [opt(ACT, CODES["MST"] if kind != "destroy all" else CODES["HS"], "h1")], 0)
    t.move(mst, place="spells")
    own_or_foe = bw if kind == "target own" else foe
    if kind == "target own" or kind == "target foe":
        t.snap(0, CARD, [opt(0, CODES["BW"], "s1"), opt(0, CODES["BW"], "os1")], 0 if kind == "target own" else 1, [t.link(0, CODES["MST"])])
        t.snap(1, CHAIN, [PASS], 0, [t.link(0, CODES["MST"], [own_or_foe])])
        t.move(own_or_foe, place="grave")
        t.move(mst, place="grave")
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
    elif kind == "cost":
        t.snap(0, CARD, [opt(0, CODES["MINE"], "m1")], 0, [t.link(0, CODES["MST"])])
        t.move(mon, place="grave")                              # paid at once
        t.snap(1, CHAIN, [PASS], 0, [t.link(0, CODES["MST"])])
        t.move(mst, place="grave")
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
    elif kind == "cost then target":
        t.snap(0, CARD, [opt(0, CODES["MINE"], "m1")], 0, [t.link(0, CODES["MST"])])
        t.move(mon, place="grave")
        t.snap(0, CARD, [opt(0, CODES["BW"], "os1")], 0, [t.link(0, CODES["MST"])])
        t.snap(1, CHAIN, [PASS], 0, [t.link(0, CODES["MST"], [foe])])
        t.move(foe, place="grave")
        t.move(mst, place="grave")
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
    elif kind == "own choice unseen":                           # the target is chosen, no decision shows it before resolution, no link lists it
        t.snap(0, CARD, [opt(0, CODES["BW"], "s1")], 0, [t.link(0, CODES["MST"])])
        t.move(bw, place="grave")
        t.move(mst, place="grave")
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
    elif kind in ("destroy all", "monster"):
        t.move(mst, place="grave")
        if kind == "destroy all":
            t.move(bw, place="grave")
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
    return t


def test_meter2():
    check(read(spell_scenario("target own").end())["seats"][0]["m2"]["count"] == 1, "meter 2: a Spell targeting the player's own card, which goes to the Graveyard, counts")
    r = read(spell_scenario("target own").end())["seats"][0]["m2"]["events"][0]
    check(r["destroyed"] == ["BW"] and r["card"] == "MST" and r["how"] == "targeted" and not r["contested"] and r["turn"] == 1, f"meter 2: the event names the Spell, the card and the turn {r}")
    check(read(spell_scenario("target own").end())["seats"][1]["m2"]["count"] == 0, "meter 2: the other seat has none")
    r = read(spell_scenario("target foe").end())["seats"][0]
    check(r["m2"]["count"] == 0 and r["m2"]["other_losses"] == [], "meter 2: a Spell destroying the opponent's card does not count")
    r = read(spell_scenario("cost").end())["seats"][0]["m2"]
    check(r["count"] == 0 and len(r["other_losses"]) == 1 and r["other_losses"][0]["left_the_field"] == ["MINE"], "meter 2: a card gone at once after it was chosen (a cost) is listed apart and not counted")
    r = read(spell_scenario("cost then target").end())["seats"][0]["m2"]
    check(r["count"] == 0 and len(r["other_losses"]) == 1, "meter 2: a cost, and a target that is the opponent's, count nothing")
    r = read(spell_scenario("own choice unseen").end())["seats"][0]["m2"]
    check(r["count"] == 0 and len(r["other_losses"]) == 1, "meter 2: a target no view ever showed is not seen (listed apart)")
    r = read(spell_scenario("destroy all").end())["seats"][0]["m2"]
    check(r["count"] == 1 and r["events"][0]["how"] == "destroy all" and r["events"][0]["destroyed"] == ["BW"], "meter 2: a card whose text says destroy all counts what it destroyed of the player's own")
    r = read(spell_scenario("monster").end())["seats"][0]["m2"]
    check(r["count"] == 0, "meter 2: nothing lost, nothing counted")
    # two Traps of the player's activated in one chain: each is spent by its own activation, neither is a loss
    t = Table()
    a = t.add(0, "spells", CODES["BOTTOMLESS"], 5)
    b = t.add(0, "spells", CODES["TORRENT"], 5)
    t.add(1, "monsters", CODES["THEIRS"])
    t.tp = 1
    t.snap(0, CHAIN, [opt(ACT, CODES["BOTTOMLESS"], "s1")], 0)
    t.snap(0, CHAIN, [opt(ACT, CODES["TORRENT"], "s2")], 0, [t.link(0, CODES["BOTTOMLESS"])])
    t.snap(1, CHAIN, [PASS], 0, [t.link(0, CODES["BOTTOMLESS"]), t.link(0, CODES["TORRENT"])])
    t.move(a, place="grave")
    t.move(b, place="grave")
    t.snap(0, CHAIN, [PASS], 0)
    r = read(t.end())["seats"][0]["m2"]
    check(r["count"] == 0 and r["other_losses"] == [], "meter 2: a Trap chained on a Trap, both going to the Graveyard, destroys nothing of the player's own")
    # the whitelist: Torrential Tribute destroys both sides' monsters, the player's own among them
    t = Table()
    trap = t.add(0, "spells", CODES["TORRENT"], 5)
    mine, theirs = t.add(0, "monsters", CODES["MINE"]), t.add(1, "monsters", CODES["THEIRS"])
    t.tp = 1
    t.snap(0, CHAIN, [opt(ACT, CODES["TORRENT"], "s1"), PASS], 0)
    t.snap(1, CHAIN, [PASS], 0, [t.link(0, CODES["TORRENT"])])
    for i in (trap, mine, theirs):
        t.move(i, place="grave")
    t.snap(0, CHAIN, [PASS], 0)
    r = read(t.end())["seats"][0]["m2"]
    check(r["count"] == 1 and r["events"][0]["destroyed"] == ["MINE"] and r["events"][0]["how"] == "destroy all", f"meter 2: Torrential Tribute, on the whitelist, counts the player's own monster it destroyed {r['events']}")
    check(CARDS.destroys_all(CODES["HS"]) and CARDS.destroys_all(CODES["TORRENT"]) and not CARDS.destroys_all(CODES["MF"]) and not CARDS.destroys_all(CODES["DDV"]) and not CARDS.destroys_all(CODES["MST"]),
          "meter 2: the whitelist is Heavy Storm and Torrential Tribute here, not Mirror Force, Deck Devastation Virus or a targeting Spell")
    check(W.DESTROY_ALL_BOTH_SIDES == {"Heavy Storm", "Torrential Tribute", "Dark Hole"}, "meter 2: the whitelist is Heavy Storm, Torrential Tribute and Dark Hole, by name")
    # Deck Devastation Virus: its text says "destroy all those monsters", and its cost is a Tribute of the player's own monster
    t = Table()
    virus = t.add(0, "spells", CODES["DDV"], 5)
    mon = t.add(0, "monsters", CODES["MINE"])
    t.add(1, "monsters", CODES["THEIRS"])
    t.tp = 1
    t.snap(0, CHAIN, [opt(ACT, CODES["DDV"], "s1"), PASS], 0)
    t.snap(0, TRIBUTE_MSG, [opt(0, CODES["MINE"], "m1")], 0, [t.link(0, CODES["DDV"])])
    t.move(mon, place="grave")                                  # the Tribute is paid at once
    t.snap(1, CHAIN, [PASS], 0, [t.link(0, CODES["DDV"])])
    t.move(virus, place="grave")
    t.snap(0, CHAIN, [PASS], 0)
    r = read(t.end())["seats"][0]["m2"]
    check(r["count"] == 0 and len(r["other_losses"]) == 1 and r["other_losses"][0]["left_the_field"] == ["MINE"], f"meter 2: Deck Devastation Virus's Tribute cost is not a card destroyed by the player's own card {r}")
    # Mirror Force: the opponent's chained answer destroys the player's own monster, which Mirror Force's own text does not
    t = Table()
    force = t.add(0, "spells", CODES["MF"], 5)
    mine = t.add(0, "monsters", CODES["MINE"])
    t.add(1, "monsters", CODES["THEIRS"])
    t.tp, t.phase = 1, "battle"
    t.snap(1, BATTLE, [opt(ATK, CODES["THEIRS"], "m1")], 0)
    t.snap(0, CHAIN, [opt(ACT, CODES["MF"], "s1"), PASS], 0)
    t.snap(1, CHAIN, [opt(ACT, CODES["BOTTOMLESS"], "s1"), PASS], 0, [t.link(0, CODES["MF"])])
    t.move(mine, place="grave")                                 # destroyed by the opponent's answer
    t.move(force, place="grave")
    t.snap(0, CHAIN, [PASS], 0)
    r = read(t.end())["seats"][0]["m2"]
    check(r["count"] == 0 and len(r["other_losses"]) == 1 and r["other_losses"][0]["left_the_field"] == ["MINE"] and r["other_losses"][0]["contested"],
          f"meter 2: an own monster destroyed by the opponent's chained answer under Mirror Force is not counted (listed, contested) {r}")
    # contested: the opponent answers with an activation in the window
    t = spell_scenario("target own")
    steps = t.steps
    steps[2]["chosen"] = 0
    steps[2]["views"][1]["options"] = [opt(ACT, CODES["ROYAL"], "s1")]
    r = read(t.end())["seats"][0]["m2"]
    check(r["count"] == 1 and r["events"][0]["contested"], "meter 2: an activation of the opponent's in the window marks the event contested")


def take_scenario(kind):
    """The opponent's monster comes to seat 0 at step 1 and goes back at step 3. kind: unused / attacked / tributed / own card home."""
    t = Table()
    m = t.add(1, "monsters", CODES["FROG"])
    other = t.add(0, "monsters", CODES["MINE"])
    t.snap(0, IDLE, [opt(0, phase=1)], 0)
    t.move(m, seat=0)
    t.snap(0, IDLE, [opt(ACT, CODES["BRAIN"], "h1")], 0)
    if kind == "attacked":
        t.snap(0, BATTLE, [opt(ATK, CODES["FROG"], "m1"), opt(0, phase=2)], 0)
    else:
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
    if kind == "tributed":
        t.move(m, seat=1, place="grave")
        t.turn, t.tp = 2, 1
        t.snap(1, IDLE, [opt(0, phase=3)], 0)
    else:
        t.move(m, seat=1)
        t.turn, t.tp = 2, 1
        t.snap(1, IDLE, [opt(0, phase=3)], 0)
    del other
    return t


def test_meter3():
    r = read(take_scenario("unused").end())["seats"][0]["m3"]
    check(r["count"] == 1 and r["events"][0]["card"] == "FROG" and r["events"][0]["taken_turn"] == 1 and r["events"][0]["returned_turn"] == 2, f"meter 3: a monster taken and sent back unused counts once {r['events']}")
    check(read(take_scenario("unused").end())["seats"][1]["m3"]["count"] == 0, "meter 3: the seat it was taken from has none")
    r = read(take_scenario("attacked").end())["seats"][0]["m3"]
    check(r["count"] == 0 and len(r["events"]) == 1 and r["events"][0]["attacked"], "meter 3: a monster that attacked before it went back is listed and not counted")
    r = read(take_scenario("tributed").end())["seats"][0]["m3"]
    check(r["count"] == 0 and r["events"] == [], "meter 3: a monster that left for the Graveyard (Tributed, material) never went back and is not counted")
    # a monster of the seat's own coming home is not a monster taken: seat 1 takes seat 0's monster at step 1 and it returns at step 2
    t = Table()
    m = t.add(0, "monsters", CODES["FROG"])
    t.snap(1, IDLE, [opt(0, phase=3)], 0)
    t.move(m, seat=1)
    t.snap(1, IDLE, [opt(0, phase=3)], 0)
    t.move(m, seat=0)
    t.snap(0, IDLE, [opt(0, phase=3)], 0)
    r = read(t.end())
    check(r["seats"][1]["m3"]["count"] == 1 and r["seats"][0]["m3"]["count"] == 0 and r["seats"][0]["m3"]["events"] == [], "meter 3: the owner's monster coming home is not a monster taken by the owner")


def payment_scenario(repeat=True, phase_changes=False, empty_chain=False, answer="ROYAL", on_chain_after=False):
    t = Table()
    t.add(0, "spells", CODES[answer], 5)
    t.tp = 0
    t.phase = "standby"
    link = t.link(0, CODES["FROG"])
    later = lambda: [t.link(1, CODES[answer])] if on_chain_after else []  # noqa: E731  (what seat 0 sees at the next decision)
    for _ in range(2):  # two rounds: seat 0 activates, seat 1 answers and pays 800, seat 0 activates again
        t.snap(0, "select_effectyn", [opt(ACT, CODES["FROG"], "m1"), PASS], 0, later() if t.steps else ())
        t.snap(1, CHAIN, [opt(ACT, CODES[answer], "s1"), PASS], 0, [] if empty_chain else [link])
        t.lp[1] -= 800
    if phase_changes:
        t.phase = "main1"
    t.snap(0, "select_effectyn", [opt(ACT, CODES["FROG"], "m1"), PASS], 0 if repeat else 1, later())
    return t


def test_meter4():
    r = read(payment_scenario().end())["seats"][1]["m4"]
    check(r["payments"] == 2 and r["life_points"] == 1600 and all(e["answered"] == "FROG" for e in r["events"]) and r["not_repeated"]["payments"] == 0 and r["unsure"]["payments"] == 0,
          f"meter 4: two payments of 800 stated by the card's text, each followed by the same card activated again, count 2 and 1600 Life Points: {r['payments']}, {r['life_points']}")
    check(read(payment_scenario().end())["seats"][0]["m4"]["payments"] == 0, "meter 4: the seat that activated again paid nothing")
    # the last payment is followed by a pass: the first payment counts (the second activation followed it), the second is listed apart
    r = read(payment_scenario(repeat=False).end())["seats"][1]["m4"]
    check(r["payments"] == 1 and r["life_points"] == 800 and r["not_repeated"]["payments"] == 1 and r["not_repeated"]["life_points"] == 800,
          "meter 4: a payment the opponent does not follow with the same activation is listed apart, and not counted")
    t = payment_scenario()
    t.steps[3]["views"][0]["phase"] = t.steps[3]["views"][1]["phase"] = "main1"   # the activation after the second payment is in another Phase
    r = read(t.end())["seats"][1]["m4"]
    check(r["payments"] == 1 and r["not_repeated"]["payments"] == 1, "meter 4: an activation in another Phase is not 'again in the same Phase'")
    r = read(payment_scenario(empty_chain=True).end())["seats"][1]["m4"]
    check(r["payments"] == 0 and r["not_repeated"]["payments"] == 0 and r["unsure"]["payments"] == 0, "meter 4: Life Points paid with no link of the opponent's on the chain (Brain Control's cost) are no payment")
    # a card whose text states no payment: the drop is a payment only if the player's own link is still on the chain at the next decision
    r = read(payment_scenario(answer="PLAIN").end())["seats"][1]["m4"]
    check(r["payments"] == 0 and r["unsure"]["payments"] == 2 and r["unsure"]["life_points"] == 1600 and r["unsure"]["events"][0]["activated"] == "PLAIN",
          f"meter 4: a drop with no cost in the card's text and its link off the chain is unsure, not counted {r['unsure']}")
    r = read(payment_scenario(answer="PLAIN", on_chain_after=True).end())["seats"][1]["m4"]
    check(r["payments"] == 2 and r["life_points"] == 1600 and r["unsure"]["payments"] == 0, "meter 4: the same drop with the player's own link still on the chain at the next decision is a payment")
    # half the Life Points: 800 is not half of 8,000 or of 7,200; 4,000 is half of 8,000
    r = read(payment_scenario(answer="HALF").end())["seats"][1]["m4"]
    check(r["payments"] == 0 and r["unsure"]["payments"] == 2, "meter 4: a drop of 800 is not half of 8,000 or of 7,200 Life Points: unsure")
    t = Table()
    t.add(0, "spells", CODES["HALF"], 5)
    t.snap(0, "select_effectyn", [opt(ACT, CODES["FROG"], "m1"), PASS], 0)
    t.snap(1, CHAIN, [opt(ACT, CODES["HALF"], "s1"), PASS], 0, [t.link(0, CODES["FROG"])])
    t.lp[1] -= 4000
    t.snap(0, "select_effectyn", [opt(ACT, CODES["FROG"], "m1"), PASS], 0)
    r = read(t.end())["seats"][1]["m4"]
    check(r["payments"] == 1 and r["life_points"] == 4000 and r["unsure"]["payments"] == 0, f"meter 4: half of 8,000 is the stated cost of a 'pay half your LP' card: a payment, not unsure {r['payments']}, {r['unsure']['payments']}")


def battle_scenario(attack_after=True, own_turn=True, activate_code=CODES["BOOK"]):
    t = Table()
    m = t.add(0, "monsters", CODES["MINE"])
    del m
    t.turn, t.tp, t.phase = 2, 0 if own_turn else 1, "battle"
    if own_turn:
        t.snap(0, BATTLE, [opt(ACT, activate_code, "s1"), opt(ATK, CODES["MINE"], "m1"), opt(0, phase=2)], 0)
        t.snap(0, BATTLE, [opt(ATK, CODES["MINE"], "m1"), opt(0, phase=2)], 0 if attack_after else 1)
    else:
        t.snap(0, CHAIN, [opt(ACT, activate_code, "s1"), PASS], 0)
        t.snap(1, BATTLE, [opt(ATK, CODES["MINE"], "m1"), opt(0, phase=2)], 0)
    t.phase = "main2"
    t.snap(0, IDLE, [opt(0, phase=3)], 0)
    return t


def test_meter5():
    r = read(battle_scenario(attack_after=False).end())["seats"][0]["m5"]
    check(r["count"] == 1 and r["events"][0]["card"] == "BOOK" and r["events"][0]["turn"] == 2, f"meter 5: a card activated in the own Battle Phase with no attack after it counts {r['events']}")
    check(read(battle_scenario(attack_after=True).end())["seats"][0]["m5"]["count"] == 0, "meter 5: an attack declared after the activation, in the same Phase, does not")
    check(read(battle_scenario(own_turn=False).end())["seats"][0]["m5"]["count"] == 0, "meter 5: an activation in the opponent's Battle Phase is not counted")
    check(read(battle_scenario(attack_after=False).end())["seats"][1]["m5"]["count"] == 0, "meter 5: the other seat has none")
    t = battle_scenario(attack_after=False)
    for step in t.steps[:2]:
        for v in step["views"]:
            v["phase"] = "main1"
    check(read(t.end())["seats"][0]["m5"]["count"] == 0, "meter 5: an activation outside the Battle Phase is not counted")
    # a trigger answered after the last attack: at an effect prompt or chained, it is listed apart and not counted
    for prompt in ("select_effectyn", CHAIN):
        t = Table()
        t.add(0, "monsters", CODES["MINE"])
        t.turn, t.tp, t.phase = 2, 0, "battle"
        t.snap(0, BATTLE, [opt(ATK, CODES["MINE"], "m1"), opt(0, phase=2)], 0)
        t.snap(0, prompt, [opt(ACT, CODES["FROG"], "m1"), PASS], 0)
        t.phase = "main2"
        t.snap(0, IDLE, [opt(0, phase=3)], 0)
        r = read(t.end())["seats"][0]["m5"]
        check(r["count"] == 0 and r["triggers_after_last_attack"]["count"] == 1 and r["triggers_after_last_attack"]["events"][0]["card"] == "FROG" and r["triggers_after_last_attack"]["events"][0]["prompt"] == prompt,
              f"meter 5: a card activated at {prompt} after the last attack is a trigger, listed apart and not counted")
    t = Table()
    t.add(0, "monsters", CODES["MINE"])
    t.turn, t.tp, t.phase = 2, 0, "battle"
    t.snap(0, "select_effectyn", [opt(ACT, CODES["FROG"], "m1"), PASS], 0)
    t.snap(0, BATTLE, [opt(ATK, CODES["MINE"], "m1"), opt(0, phase=2)], 0)
    t.phase = "main2"
    t.snap(0, IDLE, [opt(0, phase=3)], 0)
    r = read(t.end())["seats"][0]["m5"]
    check(r["count"] == 0 and r["triggers_after_last_attack"]["count"] == 0, "meter 5: a trigger followed by an attack is neither counted nor listed")
    r = read(battle_scenario(attack_after=False).end())["seats"][0]["m5"]
    check(r["count"] == 1 and r["triggers_after_last_attack"]["count"] == 0, "meter 5: an activation at the battle command is deliberate, and the trigger list stays empty")
    t = battle_scenario(attack_after=False)
    t.steps[0]["views"][0]["msg"] = t.steps[0]["views"][1]["msg"] = IDLE
    check(read(t.end())["seats"][0]["m5"]["count"] == 1, "meter 5: an activation at the idle command in the Battle Phase is deliberate too")


def turn_scenario(monster_pos=1, offered=True, go=True, button=True, turns=3, late=False):
    """Seat 0 owns turns 1, 3 (and 5); the interesting turn is 3. Seat 0 holds a monster in monster_pos (late: puts it on the
    field in Main Phase 2 of turn 3, after the Battle Phase was chosen). go: at the idle command seat 0 chooses the Battle Phase
    (when there is a button), or the End Phase."""
    t = Table()
    mon = None if late else t.add(0, "monsters", CODES["MINE"], monster_pos)
    for turn in range(1, turns + 1):
        t.turn, t.tp, t.phase = turn, 0 if turn % 2 else 1, "main1"
        if turn % 2:
            options = ([opt(0, phase=1)] if button else []) + [opt(0, phase=3)]
            t.snap(0, IDLE, options, 0 if (go and button) else len(options) - 1)
            if turn == 3 and go and button:
                t.phase = "battle"
                t.snap(0, BATTLE, ([opt(ATK, CODES["MINE"], "m1")] if offered else []) + [opt(0, phase=2)], 0)
                t.phase = "main2"
            if turn == 3 and late:
                mon = t.add(0, "monsters", CODES["MINE"], monster_pos)
            t.snap(0, IDLE, [opt(0, phase=3)], 0)
        else:
            t.snap(1, IDLE, [opt(0, phase=3)], 0)
    del mon
    return t


def test_meter6():
    r = read(turn_scenario(offered=False, turns=4).end())["seats"][0]["m6"]
    check(r["count"] == 1 and r["turns"] == [3] and r["details"][0]["chose_the_battle_phase"] and r["details"][0]["held"] == ["MINE"] and r["did_not_go"]["count"] == 0,
          f"meter 6: a turn that chose the Battle Phase holding an Attack Position monster, no attack listed, counts {r['details']}")
    check(read(turn_scenario(offered=True, turns=4).end())["seats"][0]["m6"]["count"] == 0, "meter 6: a turn in which an attack was offered does not count")
    r = read(turn_scenario(go=False, turns=4).end())["seats"][0]["m6"]
    check(r["count"] == 0 and r["did_not_go"]["turns"] == [3] and r["did_not_go"]["details"][0]["battle_phase_offered"], "meter 6: a turn holding a monster that was offered the Battle Phase and ended instead is not counted, and is in did_not_go")
    r = read(turn_scenario(go=False, button=False, turns=4).end())["seats"][0]["m6"]
    check(r["count"] == 0 and r["did_not_go"]["turns"] == [3] and not r["did_not_go"]["details"][0]["battle_phase_offered"], "meter 6: and the turn on which the Battle Phase was not offered at all is in did_not_go, told apart")
    for pos, what in ((4, "Defense Position"), (2, "face-down")):
        r = read(turn_scenario(monster_pos=pos, offered=False, turns=4).end())["seats"][0]["m6"]
        check(r["count"] == 0 and r["did_not_go"]["count"] == 0, f"meter 6: a monster in {what} is not held in Attack Position, in the count or in did_not_go")
    r = read(turn_scenario(offered=False, turns=3).end())["seats"][0]["m6"]
    check(1 not in r["turns"] and 1 not in r["did_not_go"]["turns"], "meter 6: the duel's first turn is not counted")
    r = read(turn_scenario(offered=False, turns=4).end())["seats"][0]["m6"]
    check(r["turns"] == [3] and read(turn_scenario(offered=False, turns=3).end())["seats"][0]["m6"]["turns"] == [], "meter 6: the turn the duel ended in was not passed and is not counted")
    r = read(turn_scenario(offered=False, turns=4, late=True).end())["seats"][0]["m6"]
    check(r["count"] == 0 and r["did_not_go"]["count"] == 0, f"meter 6: a monster first Summoned in Main Phase 2, after the Battle Phase was chosen, does not make the turn count {r['details']}")
    check(read(turn_scenario(offered=False, turns=4).end())["seats"][1]["m6"]["count"] == 0, "meter 6: the other seat has none")
    # the first Battle Phase decision stands in for a choice that is not seen
    t = turn_scenario(offered=False, turns=4)
    for step in t.steps:
        if step["views"][0]["turn"] == 3 and step["views"][0]["phase"] == "main1":
            for v in step["views"]:
                if "options" in v:
                    v["options"] = [opt(0, phase=3)]
            step["chosen"] = 0
    r = read(t.end())["seats"][0]["m6"]
    check(r["turns"] == [3] and not r["details"][0]["chose_the_battle_phase"], "meter 6: with no choice seen the first decision in the Battle Phase is where the monster is read")


def test_views():
    class Recording(dict):
        seen = set()

        def __getitem__(self, key):
            Recording.seen.add(key)
            return super().__getitem__(key)

        def get(self, key, default=None):
            Recording.seen.add(key)
            return super().get(key, default)

    def wrap(x):
        if isinstance(x, dict):
            return Recording({k: wrap(v) for k, v in x.items()})
        if isinstance(x, list):
            return [wrap(v) for v in x]
        return x

    steps = spell_scenario("target own").end() + []
    for step in take_scenario("unused").end() + payment_scenario().end() + battle_scenario(False).end() + turn_scenario(offered=False).end():
        steps.append(step)
    for step in steps:
        step["views"] = [wrap(v) for v in step["views"]]
    # run each scenario's trace separately through the meters
    Recording.seen.clear()
    for table in (spell_scenario("target own"), take_scenario("unused"), payment_scenario(), battle_scenario(False), turn_scenario(offered=False)):
        s = table.end()
        for step in s:
            step["views"] = [wrap(v) for v in step["views"]]
        read(s)
    allowed = {"ok", "viewer", "decision", "decks", "status", "seat", "msg", "turn", "turn_player", "phase", "phase_id", "lp", "chain", "attack", "seats", "options", "winner", "reason", "truncated",
               "hand", "hand_count", "hand_known", "monsters", "spells", "grave", "removed", "extra", "extra_count", "deck_count", "seq", "pos", "code", "id", "atk", "def", "remembered",
               "player", "from", "targets", "controller", "place", "card", "row", "spec", "act", "finish", "position", "effect", "number", "attribute"}
    check(Recording.seen <= allowed and "state" not in Recording.seen and "order" not in Recording.seen and "deck" not in Recording.seen, f"views: the meters touch only keys of a view {sorted(Recording.seen - allowed)}")


class FakeEngine:
    """A scripted binary: three decisions, the acting seat alternating. rank answers with fixed logits and `allowed`."""

    def __init__(self, logits, allowed, decisions=3):
        self.logits, self.allowed, self.decisions, self.done = logits, allowed, decisions, 0
        class Text:
            def read_text(self):
                return "ydk"
        self.registry = {"a": Text(), "b": Text()}
        self.log = []

    def __call__(self, line):
        self.log.append(line)
        op = line.split()[0]
        if op in ("decks", "order", "seed"):
            return {"ok": True}
        if op == "view":
            if self.done >= self.decisions:
                return {"ok": True, "status": "OVER", "winner": 0, "reason": 1, "truncated": False}
            seat = self.done % 2
            return {"ok": True, "status": "OK", "seat": seat, "turn": 1, "turn_player": seat, "phase": "main1", "lp": [8000, 8000], "chain": [], "attack": None,
                    "options": [{"row": "00", "act": 0, "code": None, "spec": ""} for _ in self.logits]}
        if op == "rank":
            return {"ok": True, "status": "OK", "seat": self.done % 2, "logits": self.logits, "allowed": self.allowed, "rows": [f"{i:02x}" for i in range(len(self.logits))]}
        if op == "play":
            self.done += 1
            return {"ok": True}
        raise AssertionError(line)


def test_driver(monkey):
    W.play_module = monkey["module"]
    ledger = []
    try:
        e = FakeEngine([5.0, 1.0, 3.0], [1, 2])
        trace, asked, script = W.play_new_game(e, ["nA", "nB"], ["a", "b"], 108950000)
    finally:
        W.play_module = monkey["real"]
    check([s["chosen"] for s in trace[:-1]] == [2, 2, 2] and len(trace) == 4, "driver: the top logit among the options allowed is chosen (logit 5 at an option not allowed is not)")
    check(asked == [(0, "nA"), (1, "nB"), (0, "nA")] and [x for x in e.log if x.startswith("rank")] == ["rank nA", "rank nB", "rank nA"], "driver: each decision asks the acting seat's own network")
    check(trace[-1]["views"][0]["status"] == "OVER" and script[-1].startswith("play 2") and script[0] == "decks a b" and script[3] == "seed 108950000", "driver: the game stops where it is over, and the script is what was sent")
    W.play_module = monkey["module"]
    try:
        refused = False
        try:
            W.play_new_game(FakeEngine([1.0, 2.0], [0, 1], decisions=50), ["nA", "nB"], ["a", "b"], 108950001, cap=5)
        except RuntimeError:
            refused = True
    finally:
        W.play_module = monkey["real"]
    del ledger
    check(refused, "driver: a game past the cap is refused")


def fake_play_module():
    import types

    def parse_ydk(text):
        return {"main": [1, 2, 3]}
    fake = types.SimpleNamespace(P=types.SimpleNamespace(decks=types.SimpleNamespace(parse_ydk=parse_ydk)))
    return fake


def test_games(workers):
    import types
    root = W.locate("unit", True)
    if root.exists():
        shutil.rmtree(root)
    R = Path("/home/mada/ygo-agent/build/edison-distill3-2026-12-03/train")
    a, b = R / "round-6-1702", R / "round-7-1702"
    args = types.SimpleNamespace(name="unit", test=True, net0=str(a), net1=str(b), pairs="3", seats="both", seed_base=108950000, workers=workers)
    W.games(args)
    files = sorted((root / "games").glob("*.json"))
    played = [json.loads(f.read_text()) for f in files]
    check(len(played) == 6 and all(not g.get("void") and g["result"]["winner"] in (0, 1) for g in played), f"games: six games (3 pairs, both arrangements), each with a winner")
    check(all(g["seed"] >= 108950000 and g["seed"] <= 108999999 for g in played), "games: seeds 108950000 onward")
    check(all(sum(g["decisions_by_net"].values()) == g["decisions"] for g in played), "games: every decision was one of the two networks'")
    check(all(g["network_of_seat"] == ([0, 1] if g["arrangement"] == 0 else [1, 0]) for g in played) and {g["arrangement"] for g in played} == {0, 1}, "games: the arrangements put the networks in both seats")
    check(len({tuple(g["decks"]) for g in played}) == 3 and all(g["read"]["turns"] for g in played), "games: three list pairs, turns read")
    mtimes = {f.name: f.stat().st_mtime_ns for f in files}
    W.games(args)
    check(mtimes == {f.name: f.stat().st_mtime_ns for f in sorted((root / "games").glob("*.json"))}, "games: a rerun plays no game again")
    other = types.SimpleNamespace(**{**vars(args), "pairs": "4"})
    refused = False
    try:
        W.games(other)
    except SystemExit:
        refused = True
    check(refused, "games: another setup under the same name is refused")
    refused = False
    try:
        W.games(types.SimpleNamespace(**{**vars(args), "name": "unit2", "seed_base": 108500000}))
    except SystemExit:
        refused = True
    check(refused, "games: test games on the real seeds are refused")
    total = json.loads((root / "summary.json").read_text())
    check(total["net0"]["games"] == 6 and total["net1"]["games"] == 6 and total["net0"]["wins"] + total["net1"]["wins"] == 6, f"games: the summary counts six games a network and six results {total['net0']['wins']} + {total['net1']['wins']}")
    # a record written from a game replays to the same views and meters
    prepared = W.prepare_nets(root / "native", {"n90": W.net_spec(str(a)), "n91": W.net_spec(str(b))})
    engine = W.engine_class()(prepared)
    try:
        trace, asked, script = W.play_new_game(engine, ["n90", "n91"], ["blackwing", "frog_monarch"], 108950007)
    finally:
        engine.close()
    rec = root / "record"
    rec.mkdir()
    (rec / "game.script").write_text("\n".join(script) + "\n")
    (rec / "decisions.jsonl").write_text("".join(json.dumps({"n": n, "seat": s["views"][0]["seat"], "by": "networks", "chosen": s["chosen"]}) + "\n" for n, s in enumerate(trace[:-1])))
    (rec / "meta.json").write_text(json.dumps({"decks": ["blackwing", "frog_monarch"], "person_seat": 0, "result": {"winner": trace[-1]["views"][0]["winner"]}}))
    prepared = W.prepare_nets(root / "native-replay", W.round7_specs())
    engine = W.engine_class()(prepared)
    try:
        meta, again = W.trace_of_record(rec, engine)
    finally:
        engine.close()
    check(again == trace and len(trace) > 20, f"games: a record of a game replays to the same {len(trace)} steps of views, both seats")
    check(W.read_game(again, W.Cards.from_database()) == W.read_game(trace, W.Cards.from_database()), "games: and to the same meters")
    # decks and Deck orders reach the game only through the views: no privileged key in any view
    keys = set()
    for step in trace:
        for v in step["views"]:
            keys.update(v)
    check(keys <= {"ok", "viewer", "decision", "decks", "status", "seat", "msg", "turn", "turn_player", "phase", "phase_id", "lp", "chain", "attack", "seats", "options", "winner", "reason", "truncated"},
          f"games: a view of the binary has no key the meters could misuse {sorted(keys)}")


def main():
    os.nice(19)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.workers > 4:
        parser.error("at most 4 workers")
    test_meter1()
    test_meter2()
    test_meter3()
    test_meter4()
    test_meter5()
    test_meter6()
    test_views()
    test_driver({"real": W.play_module, "module": fake_play_module})
    test_games(args.workers)
    print(f"\n{len(FAILS)} failed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
