#!/usr/bin/env python3
"""The design's waste meters (docs/edison-league-design.md, "The exam"), counted by program in a game, for each seat.

    nice -n 19 env JAX_PLATFORMS=cpu /home/mada/ygo-agent/.venv/bin/python tools/edison/league/waste_meters.py replay NAME GAMEDIR [GAMEDIR ...]
    nice -n 19 env JAX_PLATFORMS=cpu /home/mada/ygo-agent/.venv/bin/python tools/edison/league/waste_meters.py games NAME \
        --net0 STEM@SHA|DIR --net1 STEM@SHA|DIR [--pairs all|N] [--seats both] [--seed-base 108500000] [--workers 2]
    ... waste_meters.py summary NAME

  replay   a game recorded by tools/edison/play/play.py (meta.json, decisions.jsonl, game.script), replayed through the play
           binary; before each decision both seats' views are read, and the decision is the recorded one
  games    new games between two given networks: every ordered pair of the 21 lists (--pairs all) or N of them spread over
           the 420, a game for each of the two arrangements of the networks in the seats (--seats both). Each seat plays its
           own single network's top choice among the options the repeat guard allows, as the evaluation's games without
           search do. The board's "pass again" rule is not applied. Seeds from 108500000 (tests, under --test: 108950000
           onward, results under meters-test); a game's seed is the base plus its pair's index; the deck orders are drawn from
           random.Random(seed). A game already read is not played again
  summary  the totals of a directory of games, by network

A trace is a game's views: before each decision both seats' views (`view 0`, `view 1` of the play binary), the index chosen,
and at the end the over view. The meters read the trace and nothing else: no Deck order, no `state`. What a meter can use
is what a person at the table could see (both seats' views are read, after the fact), and the card types of the database.

The meters, for seat p (an own turn is a turn of p; "the first decision of a turn" is the first decision of the duel at
that turn number; hand counts are the hand lists of p's own view, and the field is its monsters and Spell and Trap zones,
the Field Zone included):
  1  cards in hand, and in hand plus on the field, after each of p's own turns, read at the first decision of the next turn
     (after the hand-size discard; the last turn is read at the duel's last decision), and the gap to the opponent at the first
     decision of every turn: p's hand plus field less the opponent's
  2  p chose to activate a Spell or Trap (act Activate, a card whose database type has the Spell or Trap bit and not the
     Monster bit) and a card p controlled on the field is in p's Graveyard when its window ends, the card being the target
     of that Spell or Trap (a link of p's with its code lists it as a target; or p chose it at a card prompt while the link
     was on the chain and it was still on the field at the next decision, which a cost is not), or the Spell or Trap is one
     of the few that destroy cards of both sides without a target and says so in its text: Heavy Storm, Torrential Tribute,
     Dark Hole (DESTROY_ALL_BOTH_SIDES below). The window runs from the decision to the first decision after the chain has been
     seen and is empty again, to p's next command prompt, or to a change of turn or Phase. A card p activated in the window,
     or has on the chain, is spent, not lost. Marked `contested` when the opponent had a link on the chain or activated
     something in the window. A card of p's that left the field in the window in any other way (a Tribute or other cost: the
     views show a monster going to the Graveyard whether it was Tributed or destroyed; or destroyed by the opponent's answer)
     is listed under `other_losses` and not counted. Known limit: a card chosen during resolution (no decision shows it before
     it is gone) and destroyed at once reads like a cost and is missed here
  3  a monster on the opponent's field is on p's at the next decision (control changed) and goes back to the opponent's,
     never having attacked under p (p chose an Attack or Direct Attack with it) and not having left p's field for anywhere
     else (the Graveyard, banished, material): Tributed or used as material ends the count. A monster is the opponent's if it
     was first seen on the opponent's field; a monster of p's own coming home is not a monster taken
  4  p chose to activate in answer to a link of the opponent's (the chain's last link is the opponent's) and its Life Points
     were lower at the next decision. The drop is a payment only if p's own activated link is still on the chain at the next
     decision, or the drop equals a cost the activated card's text states ("Pay 800 Life Points"; "pay half your LP" is half
     of the Life Points p had). A drop for which neither holds cannot be told from damage and is listed under `unsure`, not
     counted. Counted: payments, and the opponent then chose to activate the same card again in the same turn and Phase; their
     Life Points. Payments not followed by one are listed apart. An activation of p's costing Life Points where the chain holds
     no link of the opponent's is not a payment of this meter (Brain Control's)
  5  p chose to activate a card at p's own battle command or idle command (a deliberate activation) in p's own Battle Phase and
     chose no Attack or Direct Attack in that Battle Phase after it. An effect p answered at an effect prompt (select_effectyn)
     or chained (select_chain) in that Battle Phase after its last attack (a trigger) is listed under
     `triggers_after_last_attack` and not counted
  6  an own turn of p (not the duel's first turn, which has no Battle Phase, and not the turn the duel ended in, which was not
     passed) in which p chose to go to the Battle Phase (the Battle Phase option at the idle command, or a decision in the
     Battle Phase if there was none) while holding a face-up Attack Position monster at that decision, and was offered no
     attack that turn: no Battle Command of p's in the turn listed an Attack or a Direct Attack. What p holds is read at the
     decision where the Battle Phase was chosen (the first Battle Phase decision if no choice is seen), not at any decision
     of the turn: a monster first Summoned in Main Phase 2 does not make the turn count. The turns in which p held such a
     monster at some decision and never went to the Battle Phase are in `did_not_go` and not counted: told apart, those that
     were offered the Battle Phase (a button the idle command lists whether or not a monster can attack) and those that were not
Where a meter must tell a Spell or Trap from a monster it asks the database (cards.cdb), the same one the engine uses.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/edison/play"))
BUILD = Path("/home/mada/ygo-agent/build/edison-league-2026-12-09")
SEEDS = (108500000, 108899999)
TEST_SEEDS = (108950000, 108999999)
MAX_DECISIONS = 2000
MAX_WORKERS = 2  # three trainings are running; raise when they are done
PLACES = {"h": "hand", "m": "monsters", "s": "spells", "g": "grave", "r": "removed", "x": "extra"}
ATTACK, DIRECT_ATTACK, ACTIVATE = 6, 7, 8  # ActionAct in ygoenv/ygoenv/ygopro/ygopro.h
TYPE_MONSTER, TYPE_SPELL, TYPE_TRAP = 0x1, 0x2, 0x4
FACE_UP_ATTACK = 1  # POS_FACEUP_ATTACK
# Spells and Traps whose text destroys cards of both sides with no target, for meter 2. Checked against the card text of the 21 lists'
# registry (cards.cdb): Heavy Storm "Destroy all Spell and Trap Cards on the field", Torrential Tribute "Destroy all monsters on the
# field", and Dark Hole "Destroy all monsters on the field" (not in a list, named for the rest of the game). Mirror Force and Lightning
# Vortex destroy the opponent's cards only, and Deck Devastation Virus's text says "destroy all those monsters" of the opponent's after
# a Tribute cost: none of the three is in it. Every other Spell or Trap of the 21 lists that says "destroy" names a target or a single card
DESTROY_ALL_BOTH_SIDES = frozenset({"Heavy Storm", "Torrential Tribute", "Dark Hole"})
PAY = re.compile(r"pay ([\d,]+) (?:life points|lp)\b")
PAY_HALF = re.compile(r"pay half (?:of )?(?:your|their) (?:life points|lp)\b")


# ---------------------------------------------------------------- the cards

class Cards:
    """Card names, database types and the Life Points a card's text says to pay, by code. From the database the engine uses,
    or given (tests): costs maps a code to the amounts, "half" for half the player's Life Points."""

    def __init__(self, names=None, types=None, costs=None):
        self.names, self.types, self.costs = dict(names or {}), dict(types or {}), {c: set(v) for c, v in (costs or {}).items()}

    @classmethod
    def from_database(cls):
        import sqlite3
        sys.path.insert(0, str(ROOT / "tools/edison/learner"))
        import decks
        db = sqlite3.connect(decks.DB)
        costs = {}
        for code, text in db.execute("select id, desc from texts"):
            low = (text or "").lower()
            found = {int(m.replace(",", "")) for m in PAY.findall(low)} | ({"half"} if PAY_HALF.search(low) else set())
            if found:
                costs[code] = found
        return cls({r[0]: r[1] for r in db.execute("select id, name from texts")}, {r[0]: r[1] for r in db.execute("select id, type from datas")}, costs)

    def name(self, code):
        return self.names.get(code, str(code))

    def destroys_all(self, code):
        """The card is one of DESTROY_ALL_BOTH_SIDES (by its name): what it destroys of the player's own needs no target."""
        return self.names.get(code) in DESTROY_ALL_BOTH_SIDES

    def pays(self, code, drop, life_points):
        """The card's text states a payment of `drop` Life Points, the player having had `life_points`."""
        stated = self.costs.get(code, set())
        return drop in stated or ("half" in stated and drop in (life_points // 2, (life_points + 1) // 2))

    def spell_or_trap(self, code):
        t = self.types.get(code, 0)
        return bool(t & (TYPE_SPELL | TYPE_TRAP)) and not t & TYPE_MONSTER


# ---------------------------------------------------------------- reading a trace

def ok(step):
    return step["views"][0]["status"] == "OK"


def actor(step):
    return step["views"][0]["seat"]


def option_of(step):
    """The option chosen, from the acting seat's own view."""
    return step["views"][actor(step)]["options"][step["chosen"]]


def spec_card(view, seat, spec):
    """The card an option's spec names, as `view` of `seat` lists it, or None. A spec is a place letter and the zone's number,
    after an `o` for the opponent's (h2: second card of the hand, m5: monster zone sequence 4)."""
    m = re.fullmatch(r"(o?)([hmsgrx])(\d+)", spec or "")
    if not m:
        return None
    side = 1 - seat if m[1] else seat
    for c in view["seats"][side].get(PLACES[m[2]], []):
        if c["seq"] == int(m[3]) - 1:
            return c
    return None


def counts(view, s):
    """(hand, field) of seat s from its own view."""
    seat = view["seats"][s]
    hand = len(seat["hand"]) if "hand" in seat else seat["hand_count"]
    return hand, len(seat["monsters"]) + len(seat["spells"])


def ids(cards):
    return {c["id"] for c in cards if c.get("code") is not None}


def turn_rows(trace):
    """One row for each turn, at its first decision: the turn, its player, the step, and each seat's hand and field."""
    rows, seen = [], set()
    for k, step in enumerate(trace):
        if not ok(step):
            continue
        v = step["views"][0]
        if v["turn"] in seen:
            continue
        seen.add(v["turn"])
        c = [counts(step["views"][s], s) for s in (0, 1)]
        rows.append({"turn": v["turn"], "turn_player": v["turn_player"], "step": k, "hand": [c[0][0], c[1][0]], "field": [c[0][1], c[1][1]]})
    return rows


def meter1(trace, rows, s):
    last = max(k for k, step in enumerate(trace) if ok(step))
    by_turn = {r["turn"]: r for r in rows}
    after = []
    for r in rows:
        if r["turn_player"] != s:
            continue
        nxt = by_turn.get(r["turn"] + 1)
        at = nxt["step"] if nxt else last
        h, f = counts(trace[at]["views"][s], s)
        after.append({"turn": r["turn"], "hand": h, "hand_and_field": h + f, "read_at_step": at, "read_at": "first decision of the next turn" if nxt else "the last decision"})
    gap = [{"turn": r["turn"], "own": r["hand"][s] + r["field"][s], "opponent": r["hand"][1 - s] + r["field"][1 - s],
            "gap": r["hand"][s] + r["field"][s] - r["hand"][1 - s] - r["field"][1 - s]} for r in rows]
    return {"after_own_turn": after, "gap_by_turn": gap}


def window_end(trace, k, a):
    """The last step of the window of an activation by seat a at step k: see the module's text, meter 2."""
    v0 = trace[k]["views"][a]
    seen = bool(v0["chain"])
    for j in range(k + 1, len(trace)):
        if not ok(trace[j]):
            return j - 1
        v = trace[j]["views"][a]
        if (v["turn"], v["phase"]) != (v0["turn"], v0["phase"]):
            return j
        if v["chain"]:
            seen = True
        elif seen:
            return j
        if actor(trace[j]) == a and v.get("msg") in ("select_idlecmd", "select_battlecmd"):
            return j
    return len(trace) - 1


def meter2(trace, cards, p):
    """Counted: a card p controlled on the field when it activated a Spell or Trap, that is in p's Graveyard when the window
    ends, and that was the target of that Spell or Trap: a link of p's with the card's code listed it as a target; or p chose
    it at a card prompt while the link was on the chain and it was still on the field at the next decision (a cost paid by a
    card is gone by then); or the Spell or Trap's own text says "destroy all". A Spell or Trap p activated in the window is
    spent by its own activation (those on the chain among them) and does not count. What else of p's left the field in the
    window (a Tribute or other cost: the views show a monster going to the Graveyard whether it was Tributed or destroyed) is
    listed under `other_losses` and is not counted. A target that never shows (no link listing it at any decision, no card
    prompt between its choice and the chain's end) is not seen."""
    events, others = [], []
    for k, step in enumerate(trace[:-1]):
        if not ok(step) or step["chosen"] is None or actor(step) != p:
            continue
        o = option_of(step)
        if o["act"] != ACTIVATE or o["code"] is None or not cards.spell_or_trap(o["code"]):
            continue
        v = step["views"][p]
        end = window_end(trace, k, p)
        window = [j for j in range(k, end + 1) if ok(trace[j])]
        spent, targeted, chain_codes = set(), set(), set()
        for j in window:
            s, w = trace[j], trace[j]["views"][p]
            mine = [link for link in w["chain"] if link["player"] == p and link["code"] == o["code"]]
            chain_codes.update(link["code"] for link in w["chain"] if link["player"] == p)
            for link in mine:
                targeted.update(t["card"]["id"] for t in link["targets"] if t["controller"] == p and t["card"].get("code") is not None)
            if s["chosen"] is not None and actor(s) == p:
                chosen = option_of(s)
                card = spec_card(w, p, chosen["spec"]) if not (chosen["spec"] or "").startswith("o") else None
                if chosen["act"] == ACTIVATE and card is not None:
                    spent.add(card.get("id"))
                if mine and w.get("msg") == "select_card" and card is not None and j + 1 <= end and ok(trace[j + 1]):
                    after = trace[j + 1]["views"][p]["seats"][p]
                    if card.get("id") in ids(after["monsters"] + after["spells"]):
                        targeted.add(card["id"])
        gone = ids(trace[end]["views"][p]["seats"][p]["grave"])
        lost = [c for c in v["seats"][p]["monsters"] + v["seats"][p]["spells"]
                if c.get("code") is not None and c["id"] in gone and c["id"] not in spent and c["code"] not in chain_codes]
        contested = any(link["player"] != p for link in v["chain"]) or any(
            trace[j]["chosen"] is not None and actor(trace[j]) != p and option_of(trace[j])["act"] == ACTIVATE for j in window[1:])
        hit = [c for c in lost if c["id"] in targeted or cards.destroys_all(o["code"])]
        miss = [c for c in lost if c not in hit]
        if hit:
            events.append({"turn": v["turn"], "phase": v["phase"], "step": k, "card": cards.name(o["code"]), "destroyed": [cards.name(c["code"]) for c in hit], "contested": contested,
                           "how": "targeted" if any(c["id"] in targeted for c in hit) else "destroy all"})
        if miss:
            others.append({"turn": v["turn"], "phase": v["phase"], "step": k, "card": cards.name(o["code"]), "left_the_field": [cards.name(c["code"]) for c in miss], "contested": contested})
    return {"count": len(events), "events": events, "other_losses": others}


def meter3(trace, cards, p):
    """Monsters taken by p: a monster on the other seat's field at one decision and on p's at the next, that was not p's to
    begin with (the seat it was first seen on the field of is its owner's: a monster coming home is not a monster taken).
    Both seats' own views name every monster of their own, face-down ones too."""
    open_, events, origin = {}, [], {}
    for k in range(len(trace) - 1):
        cur, nxt = trace[k], trace[k + 1]
        if not ok(cur) or not ok(nxt):
            break
        mon_cur = [ids(cur["views"][s]["seats"][s]["monsters"]) for s in (0, 1)]
        mon_next = [ids(nxt["views"][s]["seats"][s]["monsters"]) for s in (0, 1)]
        for s in (0, 1):
            for i in mon_cur[s]:
                origin.setdefault(i, s)
        if cur["chosen"] is not None and actor(cur) == p and option_of(cur)["act"] in (ATTACK, DIRECT_ATTACK):
            card = spec_card(cur["views"][p], p, option_of(cur)["spec"])
            if card is not None and card.get("id") in open_:
                open_[card["id"]]["attacked"] = True
        code_of = {c["id"]: c["code"] for c in cur["views"][1 - p]["seats"][1 - p]["monsters"] if c.get("code") is not None}
        for i in (mon_next[p] - mon_cur[p]) & mon_cur[1 - p]:
            if origin[i] != p:
                open_[i] = {"code": code_of[i], "taken_turn": nxt["views"][0]["turn"], "step": k + 1, "attacked": False}
        for i in list(open_):
            if i in mon_next[p]:
                continue
            info = open_.pop(i)
            if i in mon_next[1 - p]:
                events.append({"card": cards.name(info["code"]), "taken_turn": info["taken_turn"], "returned_turn": nxt["views"][0]["turn"], "step": info["step"], "attacked": info["attacked"]})
    return {"count": sum(not e["attacked"] for e in events), "events": events}


def meter4(trace, cards, p):
    """See the module's text, meter 4. A drop with the player's own activated link on the chain at the next decision, or equal
    to a cost the card's text states, is a payment; any other drop after such an activation is `unsure`."""
    paid, unsure = [], []
    for k in range(len(trace) - 1):
        step, nxt = trace[k], trace[k + 1]
        if not ok(step) or not ok(nxt) or step["chosen"] is None or actor(step) != p:
            continue
        v, o = step["views"][p], option_of(step)
        if o["act"] != ACTIVATE or not v["chain"] or v["chain"][-1]["player"] == p:
            continue
        drop = v["lp"][p] - nxt["views"][p]["lp"][p]
        if drop <= 0:
            continue
        link = v["chain"][-1]
        e = {"turn": v["turn"], "phase": v["phase"], "step": k, "paid": drop, "answered": cards.name(link["code"]) if link["code"] else None, "code": link["code"], "repeated": False,
             "activated": cards.name(o["code"]) if o["code"] is not None else None}
        on_chain = any(x["player"] == p and x["code"] == o["code"] for x in nxt["views"][p]["chain"])
        stated = o["code"] is not None and cards.pays(o["code"], drop, v["lp"][p])
        (paid if on_chain or stated else unsure).append(e)
    for e in paid:
        for j in range(e["step"] + 1, len(trace) - 1):
            s = trace[j]
            if not ok(s) or s["chosen"] is None or actor(s) == p:
                continue
            v = s["views"][actor(s)]
            if (v["turn"], v["phase"]) != (e["turn"], e["phase"]):
                continue
            o = option_of(s)
            if o["act"] == ACTIVATE and e["code"] is not None and o["code"] == e["code"]:
                e["repeated"] = True
                break
    counted = [e for e in paid if e["repeated"]]
    keep = lambda es: [{k: v for k, v in e.items() if k not in ("code", "repeated")} for e in es]  # noqa: E731
    return {"payments": len(counted), "life_points": sum(e["paid"] for e in counted), "events": keep(counted),
            "not_repeated": {"payments": len(paid) - len(counted), "life_points": sum(e["paid"] for e in paid if not e["repeated"]), "events": keep(e for e in paid if not e["repeated"])},
            "unsure": {"payments": len(unsure), "life_points": sum(e["paid"] for e in unsure), "events": keep(unsure)}}


def meter5(trace, cards, p):
    """See the module's text, meter 5: {"count", "events"} for the deliberate activations, "triggers_after_last_attack" for the rest."""
    events, triggers = [], []
    for k in range(len(trace) - 1):
        step = trace[k]
        if not ok(step) or step["chosen"] is None or actor(step) != p:
            continue
        v, o = step["views"][p], option_of(step)
        if o["act"] != ACTIVATE or v["phase"] != "battle" or v["turn_player"] != p:
            continue
        attacked_after = False
        for j in range(k + 1, len(trace) - 1):
            s = trace[j]
            if not ok(s):
                break
            w = s["views"][0]
            if w["turn"] != v["turn"] or w["phase"] != "battle":
                break
            if s["chosen"] is not None and actor(s) == p and option_of(s)["act"] in (ATTACK, DIRECT_ATTACK):
                attacked_after = True
                break
        if not attacked_after:
            e = {"turn": v["turn"], "step": k, "card": cards.name(o["code"]) if o["code"] is not None else None, "prompt": v["msg"]}
            (events if v["msg"] in ("select_battlecmd", "select_idlecmd") else triggers).append(e)
    return {"count": len(events), "events": events, "triggers_after_last_attack": {"count": len(triggers), "events": triggers}}


def held_attack(view, p):
    """The codes of p's face-up Attack Position monsters in p's own view."""
    return sorted({c["code"] for c in view["seats"][p]["monsters"] if c["pos"] & FACE_UP_ATTACK and c.get("code") is not None})


def meter6(trace, cards, p, rows):
    """See the module's text, meter 6."""
    details, did_not_go = [], []
    for r in rows:
        t = r["turn"]
        if r["turn_player"] != p or t == 1 or t == rows[-1]["turn"]:
            continue  # the duel's first turn has no Battle Phase; the turn the duel ended in was not passed
        steps = [(k, s) for k, s in enumerate(trace) if ok(s) and s["views"][0]["turn"] == t]
        mine = [(k, s) for k, s in steps if actor(s) == p]
        offered = any(s["views"][p].get("msg") == "select_battlecmd" and any(o["act"] in (ATTACK, DIRECT_ATTACK) for o in s["views"][p]["options"]) for _, s in mine)
        button = any(s["views"][p].get("msg") == "select_idlecmd" and any(o["phase"] == 1 for o in s["views"][p]["options"]) for _, s in mine)
        chosen = [(k, s) for k, s in mine if s["views"][p].get("msg") == "select_idlecmd" and s["chosen"] is not None and option_of(s)["phase"] == 1]
        in_battle = [(k, s) for k, s in steps if s["views"][0]["phase"] == "battle"]
        went = (chosen or in_battle)[:1]
        if went:
            k, s = went[0]
            held = held_attack(s["views"][p], p)
            if held and not offered:
                details.append({"turn": t, "held": [cards.name(c) for c in held], "step": k, "chose_the_battle_phase": bool(chosen)})
            continue
        held = sorted({c for _, s in steps for c in held_attack(s["views"][p], p)})
        if held:
            did_not_go.append({"turn": t, "held": [cards.name(c) for c in held], "battle_phase_offered": button})
    return {"count": len(details), "turns": [d["turn"] for d in details], "details": details,
            "did_not_go": {"count": len(did_not_go), "turns": [d["turn"] for d in did_not_go], "details": did_not_go}}


def read_game(trace, cards):
    """The meters of a trace, for both seats: {"turns": the first decision of each turn, "seats": [seat 0's, seat 1's]}."""
    rows = turn_rows(trace)
    seats = []
    for p in (0, 1):
        seats.append({"m1": meter1(trace, rows, p), "m2": meter2(trace, cards, p), "m3": meter3(trace, cards, p), "m4": meter4(trace, cards, p),
                      "m5": meter5(trace, cards, p), "m6": meter6(trace, cards, p, rows)})
    last = trace[-1]["views"][0]
    return {"turns": rows, "seats": seats, "result": {"winner": last.get("winner"), "reason": last.get("reason"), "truncated": last.get("truncated")}, "decisions": len(trace) - 1}


# ---------------------------------------------------------------- the play binary

_ENGINE = {}


def play_module():
    import play as G
    return G


def prepare_nets(here, specs):
    """Export {name: (stem, sha)} as native files in `here`, point search_common at them and write the registry once.
    Returns what an engine needs."""
    G = play_module()
    from export_net import export
    sc = G.P.sc
    here = Path(here)
    here.mkdir(parents=True, exist_ok=True)
    params, rows = {}, set()
    for name, (stem, sha) in specs.items():
        tmp = here / f"gauntlet-{name[1:]}.{os.getpid()}.tmp"
        made = export(stem, tmp, sha)
        target = here / f"gauntlet-{name[1:]}.ednet"
        if target.exists() and target.read_bytes() == tmp.read_bytes():
            tmp.unlink()
        else:
            tmp.replace(target)
        params[name] = made["params_sha256"]
        rows.add(made["id_row_sha256"])
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, here, rows.pop())
    registry = G.P.decks.registry()
    text = "".join(f"{k} {Path(v).resolve()}\n" for k, v in sorted(registry.items()))
    reg = here / f"registry-{hashlib.sha256(text.encode()).hexdigest()[:8]}.txt"
    if not reg.exists() or reg.read_text() != text:
        reg.write_text(text)
    return {"names": list(specs), "registry_file": reg, "registry": {k: Path(v) for k, v in registry.items()}, "params": params}


def engine_class():
    """The play binary's Engine, started on the given networks and no others (play.Engine starts round 7's)."""
    if "cls" not in _ENGINE:
        G = play_module()
        import subprocess

        class LeagueEngine(G.Engine):
            def __init__(self, prepared, nice=True):
                sc = G.P.sc
                self.nets, self.registry = list(prepared["names"]), prepared["registry"]
                argv = [str(G.BIN), "--root", str(G.ROOT), "--registry", str(prepared["registry_file"]), *sc.net_args(self.nets), "--codes-sha", sc.CODES_SHA, *sc.CODE_ARGS]
                if nice:
                    argv = ["nice", "-n", "19", *argv]
                self.identity = {"binary_sha256": G.sha(G.BIN), "nets": {n: sc.PARAMS_SHA[n] for n in self.nets}, "codes_sha256": sc.CODES_SHA}
                self.proc = subprocess.Popen(argv, cwd=G.ROOT / "scripts", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
                self("ready?")

        _ENGINE["cls"] = LeagueEngine
    return _ENGINE["cls"]


def round7_specs():
    """Round 7's three networks as {name: (stem, sha)}, found as try_list.native() finds them."""
    G = play_module()
    L = G.P.T.L
    out = {}
    for k in G.P.T.B.OPTIMIZERS:
        summary = json.loads((L.where(7, k) / "summary.json").read_text())
        out[f"n{L.NUMBER[7]}{k}"] = (str(L.where(7, k) / "kept"), summary["kept_params_sha256"])
    return out


def trace_of_record(rec, engine):
    """Replay a recorded board game (play.py's record) and read both seats' views before each decision."""
    rec = Path(rec)
    meta = json.loads((rec / "meta.json").read_text())
    decisions = [json.loads(line) for line in (rec / "decisions.jsonl").read_text().splitlines()]
    lines = (rec / "game.script").read_text().splitlines()
    plays = [line for line in lines if line.startswith("play ")]
    if len(plays) != len(decisions):
        raise SystemExit(f"{rec.name}: {len(plays)} moves in game.script, {len(decisions)} decisions")
    for line in lines:
        if not line.startswith("play "):
            got = engine(line)
            if not got.get("ok"):
                raise SystemExit(f"{rec.name}: {line.split()[0]} refused: {got}")
    trace = []
    for d, line in zip(decisions, plays):
        views = [engine("view 0"), engine("view 1")]
        if views[0]["status"] != "OK" or views[0]["seat"] != d["seat"]:
            raise SystemExit(f"{rec.name}: the replay is not at the recorded decision {d['n']}")
        trace.append({"views": views, "chosen": d["chosen"]})
        got = engine(line)
        if not got.get("ok"):
            raise SystemExit(f"{rec.name}: decision {d['n']} refused: {got}")
    trace.append({"views": [engine("view 0"), engine("view 1")], "chosen": None})
    if trace[-1]["views"][0].get("winner") != meta["result"].get("winner"):
        raise SystemExit(f"{rec.name}: the replay's winner is not the record's")
    return meta, trace


def play_new_game(engine, nets_of_seat, decks, seed, cap=MAX_DECISIONS):
    """A game between two networks, one a seat: each decision is the top choice, by logit, among the options the repeat guard
    allows (`rank`'s `allowed`). The Deck orders are drawn from random.Random(seed) and the duel's seed is `seed`.
    Returns the trace, the nets' decisions [(seat, net name)] and the script, the lines sent to the binary that make the game."""
    G = play_module()
    script = []

    def do(line):
        got = engine(line)
        if not got.get("ok"):
            raise RuntimeError(f"{line.split()[0]}: {got.get('refused') or got.get('error')}")
        script.append(line)
        return got

    do(f"decks {decks[0]} {decks[1]}")
    rng = random.Random(seed)
    for seat in (0, 1):
        main = list(G.P.decks.parse_ydk(engine.registry[decks[seat]].read_text())["main"])
        rng.shuffle(main)
        do(f"order {seat} " + " ".join(str(c) for c in main))
    do(f"seed {seed}")
    trace, asked = [], []
    while True:
        views = [engine("view 0"), engine("view 1")]
        if views[0]["status"] != "OK":
            trace.append({"views": views, "chosen": None})
            return trace, asked, script
        if len(trace) >= cap:
            raise RuntimeError(f"the game passed {cap} decisions")
        a = views[0]["seat"]
        net = nets_of_seat[a]
        r = engine(f"rank {net}")
        if not r.get("ok") or r.get("status") != "OK":
            raise RuntimeError(f"rank: {r.get('refused') or r.get('error') or r}")
        allowed, logits = r["allowed"], r["logits"]
        if not allowed or len(logits) != len(views[a]["options"]):
            raise RuntimeError("rank and the view disagree on the options")
        chosen = max(allowed, key=lambda i: logits[i])
        assert logits[chosen] == max(logits[i] for i in allowed) and chosen in allowed
        trace.append({"views": views, "chosen": chosen})
        asked.append((a, net))
        do(f"play {chosen} {r['rows'][chosen]}")


# ---------------------------------------------------------------- commands

def locate(name, test):
    return BUILD / ("meters-test" if test else "meters") / name


def print_read(read, who=("seat 0", "seat 1")):
    for p, s in enumerate(read["seats"]):
        print(f"  {who[p]}:")
        after = s["m1"]["after_own_turn"]
        print("    m1 after own turns (turn: hand / hand+field): " + "  ".join(f"{a['turn']}: {a['hand']}/{a['hand_and_field']}" for a in after))
        print("    m1 gap, own less opponent's, hand+field at each turn's first decision: " + " ".join(f"{g['gap']:+d}" for g in s["m1"]["gap_by_turn"]))
        print(f"    m2 own card destroyed by own Spell/Trap: {s['m2']['count']}  " + "; ".join(f"T{e['turn']} {e['card']} destroyed {', '.join(e['destroyed'])} ({e['how']})" + (" (contested)" if e["contested"] else "") for e in s["m2"]["events"])
              + (f"   [not counted, left the field in the window: " + "; ".join(f"T{e['turn']} {e['card']}: {', '.join(e['left_the_field'])}" for e in s["m2"]["other_losses"]) + "]" if s["m2"]["other_losses"] else ""))
        print(f"    m3 monster taken and sent back unused: {s['m3']['count']}  " + "; ".join(f"{e['card']} taken T{e['taken_turn']}, back T{e['returned_turn']}" + (" (attacked)" if e["attacked"] else "") for e in s["m3"]["events"]))
        m4 = s["m4"]
        print(f"    m4 Life Points paid, the effect activated again: {m4['payments']} payments, {m4['life_points']} LP  " + "; ".join(f"T{e['turn']} {e['phase']} {e['paid']} for {e['answered']}" for e in m4["events"])
              + (f"   [paid, not activated again: {m4['not_repeated']['payments']}, {m4['not_repeated']['life_points']} LP]" if m4["not_repeated"]["payments"] else "")
              + (f"   [unsure, not told from damage: {m4['unsure']['payments']}, {m4['unsure']['life_points']} LP: " + "; ".join(f"T{e['turn']} {e['paid']} after {e['activated']}" for e in m4["unsure"]["events"]) + "]" if m4["unsure"]["payments"] else ""))
        m5 = s["m5"]
        print(f"    m5 card activated at the own battle or idle command in the own Battle Phase, no attack after: {m5['count']}  " + "; ".join(f"T{e['turn']} {e['card']}" for e in m5["events"])
              + (f"   [triggers after the last attack, not counted: {m5['triggers_after_last_attack']['count']}: " + "; ".join(f"T{e['turn']} {e['card']} ({e['prompt']})" for e in m5["triggers_after_last_attack"]["events"]) + "]" if m5["triggers_after_last_attack"]["count"] else ""))
        m6 = s["m6"]
        print(f"    m6 own turns that went to the Battle Phase holding an Attack Position monster, no attack offered: {m6['count']}  turns " + ", ".join(str(d["turn"]) for d in m6["details"])
              + (f"   [held one and did not go: {m6['did_not_go']['count']}: " + ", ".join(f"{d['turn']}{' (offered)' if d['battle_phase_offered'] else ' (not offered)'}" for d in m6["did_not_go"]["details"]) + "]" if m6["did_not_go"]["count"] else ""))


def replay(args):
    cards = Cards.from_database()
    root = locate(args.name, args.test)
    (root / "games").mkdir(parents=True, exist_ok=True)
    prepared = prepare_nets(root / "native", round7_specs())
    for rec in args.games:
        rec = Path(rec)
        engine = engine_class()(prepared)
        try:
            meta, trace = trace_of_record(rec, engine)
        finally:
            engine.close()
        read = read_game(trace, cards)
        out = {"game": rec.name, "decks": meta["decks"], "person_seat": meta["person_seat"], "result": read["result"], "decisions": read["decisions"], "read": read}
        (root / "games" / f"{rec.name}.json").write_text(json.dumps(out, indent=1) + "\n")
        print(f"{rec.name}: {meta['decks'][0]} v {meta['decks'][1]}, person seat {meta['person_seat']}, winner {read['result']['winner']}, {read['decisions']} decisions")
        print_read(read, tuple("person" if s == meta["person_seat"] else "networks" for s in (0, 1)))


def net_spec(text):
    """STEM@SHA, or a snapshot directory holding kept.msgpack and summary.json."""
    p = Path(text)
    if p.is_dir():
        return str(p / "kept"), json.loads((p / "summary.json").read_text())["kept_params_sha256"]
    stem, _, sha = text.rpartition("@")
    if not stem or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise SystemExit(f"{text}: wants STEM@SHA (a 64-digit hex hash) or a directory")
    return stem, sha


def pairs_of(count):
    G = play_module()
    names = sorted(G.P.decks.registry())
    if len(names) != 21:
        raise SystemExit("expected the 21 training lists")
    every = [(a, b) for a in names for b in names if a != b]
    if count == "all":
        return list(enumerate(every))
    n = int(count)
    if not 1 <= n <= len(every):
        raise SystemExit("--pairs is all or 1 to 420")
    step = len(every) // n
    return [(p, every[p]) for p in range(0, len(every), step)][:n]


def game_jobs(pairs, base, seats):
    return [{"id": f"G{base}_{p:03d}_{s}", "decks": list(ab), "seed": base + p, "arrangement": s} for p, ab in pairs for s in ((0, 1) if seats == "both" else (int(seats),))]


def one_game(job, prepared, names, cards):
    engine = engine_class()(prepared)
    try:
        nets_of_seat = [names[job["arrangement"]], names[1 - job["arrangement"]]]  # arrangement 0: net0 plays seat 0
        trace, asked, _ = play_new_game(engine, nets_of_seat, job["decks"], job["seed"])
    finally:
        engine.close()
    read = read_game(trace, cards)
    network_of_seat = [job["arrangement"], 1 - job["arrangement"]]
    return {**job, "network_of_seat": network_of_seat, "result": read["result"], "decisions": read["decisions"], "decisions_by_net": {n: sum(1 for _, x in asked if x == n) for n in names}, "read": read}


def games(args):
    lo, hi = TEST_SEEDS if args.test else SEEDS
    if not lo <= args.seed_base <= hi:
        raise SystemExit(f"seeds are {lo} to {hi} here")
    pairs = pairs_of(args.pairs)
    if args.seed_base + max(p for p, _ in pairs) > hi:
        raise SystemExit("the seeds run past the range")
    root = locate(args.name, args.test)
    (root / "games").mkdir(parents=True, exist_ok=True)
    specs = {"n90": net_spec(args.net0), "n91": net_spec(args.net1)}
    setup = {"net0": {"stem": specs["n90"][0], "sha": specs["n90"][1]}, "net1": {"stem": specs["n91"][0], "sha": specs["n91"][1]}, "pairs": [p for p, _ in pairs], "seats": args.seats, "seed_base": args.seed_base}
    path = root / "setup.json"
    if path.exists() and json.loads(path.read_text()) != json.loads(json.dumps(setup)):
        raise SystemExit(f"{root} holds games on another setup. Use another name")
    path.write_text(json.dumps(setup, indent=1) + "\n")
    cards = Cards.from_database()
    prepared = prepare_nets(root / "native", specs)
    jobs = [j for j in game_jobs(pairs, args.seed_base, args.seats) if not (root / "games" / f"{j['id']}.json").exists()]
    names = ["n90", "n91"]
    print(f"{len(jobs)} games to play, {len(game_jobs(pairs, args.seed_base, args.seats)) - len(jobs)} already read", flush=True)

    def run(job):
        try:
            out = one_game(job, prepared, names, cards)
        except Exception as ex:  # a game that fails stays a failure on disk, not a missing file that a rerun would hide
            out = {**job, "void": f"{type(ex).__name__}: {ex}"}
        (root / "games" / f"{job['id']}.json").write_text(json.dumps(out) + "\n")
        return out

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for out in pool.map(run, jobs):
            print(json.dumps({"id": out["id"], "void": out.get("void"), "decisions": out.get("decisions"), "winner": (out.get("result") or {}).get("winner")}), flush=True)
    summary(args)


def summarize(played):
    """Totals by network over games read: {"net0": {...}, "net1": {...}}."""
    out = {f"net{n}": {"games": 0, "m2": 0, "m3": 0, "m4_payments": 0, "m4_life_points": 0, "m4_unsure_payments": 0, "m4_unsure_life_points": 0, "m5": 0, "m5_triggers_after_last_attack": 0, "m6_turns": 0, "m6_did_not_go": 0, "own_turns": 0, "wins": 0,
                       "hand_after_own_turn": [], "hand_and_field_after_own_turn": [], "gap": []} for n in (0, 1)}
    void = 0
    for g in played:
        if g.get("void"):
            void += 1
            continue
        for seat, n in enumerate(g["network_of_seat"]):
            s, t = g["read"]["seats"][seat], out[f"net{n}"]
            t["games"] += 1
            t["wins"] += g["result"]["winner"] == seat
            t["m2"] += s["m2"]["count"]
            t["m3"] += s["m3"]["count"]
            t["m4_payments"] += s["m4"]["payments"]
            t["m4_life_points"] += s["m4"]["life_points"]
            t["m4_unsure_payments"] += s["m4"]["unsure"]["payments"]
            t["m4_unsure_life_points"] += s["m4"]["unsure"]["life_points"]
            t["m5"] += s["m5"]["count"]
            t["m5_triggers_after_last_attack"] += s["m5"]["triggers_after_last_attack"]["count"]
            t["m6_turns"] += s["m6"]["count"]
            t["m6_did_not_go"] += s["m6"]["did_not_go"]["count"]
            t["own_turns"] += len(s["m1"]["after_own_turn"])
            t["hand_after_own_turn"] += [a["hand"] for a in s["m1"]["after_own_turn"]]
            t["hand_and_field_after_own_turn"] += [a["hand_and_field"] for a in s["m1"]["after_own_turn"]]
            t["gap"] += [x["gap"] for x in s["m1"]["gap_by_turn"]]
    for t in out.values():
        for key in ("hand_after_own_turn", "hand_and_field_after_own_turn", "gap"):
            xs = t.pop(key)
            t[f"mean_{key}"] = round(sum(xs) / len(xs), 3) if xs else None
    return {"void_games": void, **out}


def summary(args):
    root = locate(args.name, args.test)
    played = [json.loads(p.read_text()) for p in sorted((root / "games").glob("*.json"))]
    got = summarize(played)
    (root / "summary.json").write_text(json.dumps(got, indent=1) + "\n")
    print(json.dumps(got, indent=1))


def main():
    os.nice(19)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("replay", "games", "summary"):
        p = sub.add_parser(command)
        p.add_argument("name")
        p.add_argument("--test", action="store_true", help="results under meters-test, seeds 108950000 onward")
        if command == "replay":
            p.add_argument("games", nargs="+", help="recorded game directories")
        if command == "games":
            p.add_argument("--net0", required=True)
            p.add_argument("--net1", required=True)
            p.add_argument("--pairs", default="all")
            p.add_argument("--seats", default="both", choices=("both", "0", "1"))
            p.add_argument("--seed-base", type=int)
            p.add_argument("--workers", type=int, default=MAX_WORKERS)
    args = parser.parse_args()
    if args.command == "games":
        if args.seed_base is None:
            args.seed_base = TEST_SEEDS[0] if args.test else SEEDS[0]
        if args.workers > MAX_WORKERS:
            parser.error(f"at most {MAX_WORKERS} workers")
    {"replay": replay, "games": games, "summary": summary}[args.command](args)


if __name__ == "__main__":
    main()
