#!/usr/bin/env python3
"""Turn a Dueling Book game log into a script for the position loader, by a search the log constrains.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/match_log.py MATCH_DIR --game N [--out DIR] [--check]

MATCH_DIR holds log.txt (players A and B), A.ydk, B.ydk (main, extra, side) and meta.json. Writes, into --out (default
MATCH_DIR): game<N>.script, game<N>.decisions.jsonl, game<N>.report.json, game<N>.events.jsonl (the log's events as
matched, with the indexes the script's comments and the decisions use) and the two lists the script names,
game<N>-seat0.ydk and game<N>-seat1.ydk. --check replays the finished script through `position.py show` in a process of
its own and records the state it ends in. DIR must be a place git ignores, checked in the repository that holds DIR.

How it works. Dueling Book is a table with no rules engine, so a log is what people did with the cards, click by click.
The matcher acts as a referee: it reads everything (both hands, every Deck) and drives the engine through
`edison_position serve` so that the engine's own play goes where the log went.

  Lists. Seat 0 takes the first turn of the game. Game 1 uses the main lists as given. A later game uses the main list
    plus the Side Deck cards seen in that game, less as many main cards never seen in that game (most copies first, then
    name); the report marks it list_assumed and names the swap.
  Tracker. The log's own events replayed in Python give the table after every event: each player's hand, Monster and
    Spell/Trap Zone cards with their faces (and battle positions where the log says), Graveyard, banished cards, Deck count
    and Extra Deck, the turn and the phase, and each player's running life point total.
  Attacks and life points are bound to the path. A step may not take the log past an attack line unless it is that
    attack's declaration (that attacker; and the target the line names is the only target the next choice may take). A step may not take the log past a "Lost/Gained
    N LP" line unless the engine's life points then equal the log's running total there or within the next 8 lines (a
    total typed a little late, or one line for several hits). A step that changes a player's life points where the log
    has no change of that player's, that way, within 8 lines is off the log. The log must end with the engine's life
    points at the log's last total (and with the duel over, won by the player the log leaves above 0, if the log's total
    reaches 0). A duel the engine ends must leave no attack line of the log unmet. When the log's own totals stop
    every path, a second search binds them only before the line that stopped the first; a game it follows is reported
    "followed with a life-point gap" from that line, and its script says so: never clean. A game still not followed
    whose log types a battle's result (the previous attacker or attacked monster leaving its zone) after the next
    attack's declaration is searched once more with those lines moved back before it (late_battle_lines_moved).
  Draw order. Before every decision at which the engine stands on a log state, `top` puts each seat's next draws and mills
    (from the log, as far as its Deck now holds them) on top; `order` sets the opening hands. A `top` the loader refuses is
    tried again at the next decision.
  Choosing. At a decision every option is played one step from a snapshot and the engine's table is compared with the
    tracker's from the current log position on. The engine does in one step what a person did in several clicks, in
    another order, so a step matches if the engine's table equals the log's at some later event (cards as multisets per
    zone, the phase not ahead of the log's next card change, Main Phase 2 allowed where the log never clicked out of
    its Battle Phase, and every battle position the log states equal to the engine's: a position the log names binds).
    A step may not take the log past a "Declared effect of" line of its own player's card when the decision offered that
    card's activation and the step is not it. Matching options come first, the one that matches the
    earliest card change ahead of the log first, then the ones that change nothing (but a step that changes nothing and
    answers a line the log has before its next card change, such as an effect declared, comes first); a few steps in a row may match nothing
    (a chain under way). Ties are broken by the log's next lines (a Normal Summon line fits a Normal Summon option of that
    card); at a yes/no or chain prompt, declining comes before an activation no line of the log names. The search is depth first with snapshots and backs up when no option keeps the game on the log.
  Randomness. When a step's result has the log's shape but other cards (a random discard, a shuffle and a draw in one
    step, the End Phase discard), `seed N` lines (98000001 up) are tried before the play until the engine's result is the
    log's.
  Zones. Dueling Book's M-1..M-5 and S-1..S-5 are taken as the engine's sequences 0..4, for the placement prompts and
    as a late tie-break (which of two like cards to pick). The tables are compared with the zones as multisets, since a
    person can click any free zone and the numbering has not been checked against real logs.

Nothing here is a policy input: the script is replayed by the loader, and only the loader's `rank` reaches a network.
Real logs are private: nothing from them belongs in the repository.

Evidence. Each decision with two options or more records whether the log establishes the option taken (evidence, with
evidence_event): "line", the option answers a log line of its own (its card's Summon, Set, activation, declared effect,
attack, target, the phase it enters, the card picked) at or before the log's next card change, and no option with another
result (another copy of the same card doing the same thing is the same choice) answers that line; "result", its step does
the log's next change and no other option's step stays on the log, or (settled after the search, on the path found) the
first line naming any of the decision's cards in the events its action consumed names the option's card, as the option's
kind of line; "only_follows", every option with another result was tried by the search and could not follow the log;
"none", the choice is the matcher's; "inferred", the step is one a line read as a shortcut implies (see Shortcuts below):
the log does not state it, and evidence_basis keeps the class it would have had. A zone (select_place) is established only by a line, since tables compare zones as
multisets. A pick of several cards in a row (two Tributes, Fusion Materials, two cards added), or a pick whose action
moves another of the decision's cards too, is "none" (evidence_note says why): the log does not say which came first.
At a chain or yes/no prompt the search declines first, since a log does not say at which of several prompts in a row a
card was activated; an activation there is taken only when declining cannot follow the log. think_seconds is given only
with "line": from the player's previous line to it.

Shortcuts. Dueling Book lets a card be dragged anywhere, and people skip places the rules send a card through. When the
log as typed is not followed, it is searched once more with three such habits written out (read_shortcuts): a monster
"Special Summoned from Deck" right after a search is first added to the hand and Summoned from it; a Spell "Sent from
hand to GY" in its player's turn is activated; a monster "Sent from Deck to GY" is first Special Summoned from the Deck
and sent from the field (Substitoad tributing the frog it has just Summoned). And one line typed late is moved back:
Blackwing - Kalut the Moon Shadow "Sent from hand to GY" after a battle's life point line or card moves is read as its
effect in that battle's Damage Step (one event, right after the attack's declaration). And draws typed at the end are left
out (trailing_draws): the other player's "Drew C" lines after the last card change of the turn the log gives up in (people
show the cards they would have drawn next), unless a card the log names in that turn makes that player draw. Each other line becomes two events marked
`shortcut`, with the typed line kept in their text; the table after the second is the typed line's, so the play as typed
is still followed. The second search is taken when it follows the log or gets further. The report lists the lines the
path took so (shortcut_readings). No decision the log only implies through a reading is established: an event written
out for a reading establishes none, and in an action (an idle or battle command and the steps up to the next) in which a
step touched such a line, every decision carries shortcut_reading and is "inferred" where it would have been "result" or
"only_follows"; only a "line" of a typed event stays. A followed game that left out trailing draws took them, and every
decision of the turn they were typed in carries shortcut_reading: "result" and "only_follows" become "inferred" (the end it
was followed to is the log's without those lines), "line" and "none" stay (a line is still typed and answered by the
option alone; no decision answers a draw, and no line is changed by leaving one out). A duel the engine ends in the step that pays Kalut's cost, where
the log's player gives up instead, is reported with duel_ended_on_reading. A game followed as typed is never searched
twice.

The report's outcome is one of: "followed, life points equal throughout" (clean), "followed with a life-point gap"
(life_point_gap names the first event whose total could not be met), "followed to the last card change; the log's last N
lines not met" (end_unmet: attack or life point lines after the log's last card change, or the duel's end, that no path
met), "not followed" (failure names the event reached and the cause; a `serve` that voids the duel is status "void").
Only the first is clean. A battle position the log states is bound, so a game that would need another position is not
followed.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
import copy  # noqa: E402
from collections import Counter  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import duel_log as L  # noqa: E402
import position as P  # noqa: E402

decks, RP = P.decks, P.RP
PHASES = ("draw", "standby", "main1", "battle", "main2", "end")
RANK = {p: i for i, p in enumerate(PHASES)}
ACTS = ("none", "set", "repo", "spsummon", "summon", "mset", "attack", "direct", "activate", "cancel")
START_SEED = 98000000
SEED_FIRST, SEED_LAST = 98000001, 98099999
TOKEN = 1  # no card has code 1
CLEAN = "followed, life points equal throughout"
EVENT_FIELDS = ("t", "turn", "actor", "kind", "text", "card", "code", "src", "dst", "at", "pos", "how", "target", "target_code", "set", "facedown",
                "random", "change", "phase", "what", "shortcut")
NOT_CARDS = {"phase", "end", "lp", "point", "shuffle", "first", "concede", "note", "die", "coin", "counter", "reveal", "attack", "effect"}


# ---------------------------------------------------------------------------------------------------------------- cards
class Cards:
    """Names, kinds and what the networks know by identity, from the cards database and the v2 code list."""

    def __init__(self):
        db = sqlite3.connect(decks.DB)
        self.name = {r[0]: r[1] for r in db.execute("select id, name from texts")}
        self.type = {r[0]: r[1] for r in db.execute("select id, type from datas")}
        self.text = {r[0]: r[1] or "" for r in db.execute("select id, desc from texts")}
        self.by_name = {}
        for code, name in self.name.items():
            self.by_name.setdefault(self.norm(name), []).append(code)
        cid_code = decks.load_codes(decks.CODES_V2)[1]
        self.cid = {int(code): int(cid) for cid, code in cid_code.items()}
        self.code_of_cid = {int(cid): int(code) for cid, code in cid_code.items()}
        self.known = {int(c) for c in json.loads(decks.IDENTITY.read_text())["known"]}

    @staticmethod
    def norm(name):
        return re.sub(r"\s+", " ", name.replace("–", "-").replace("—", "-").replace('"', "").strip().lower())

    def token(self, code):
        return bool(self.type.get(code, 0) & 0x4000)

    def extra_kind(self, code):
        return bool(self.type.get(code, 0) & (0x40 | 0x2000 | 0x800000 | 0x4000000))

    def known_code(self, code):
        return self.cid.get(code) in self.known

    def code(self, name, prefer=()):
        codes = self.by_name.get(self.norm(name), [])
        for c in prefer:
            if c in codes:
                return c
        if not codes:
            raise KeyError(name)
        return min(codes)

    def label(self, code):
        return "Token" if code == TOKEN else self.name.get(code, str(code))


def read_ydk(path):
    return decks.parse_ydk(Path(path).read_text())


# ---------------------------------------------------------------------------------------------------------------- tracker
class Table:
    """The table as the log leaves it. Monster entries [at, code, face_up, pos, owner], Spell/Trap entries [at, code,
    face_up, owner]. A line naming a card that is not where it says is applied where the card is, and noted."""

    def __init__(self, mains, extras):
        self.z = {X: {"hand": Counter(), "M": [], "S": [], "gy": Counter(), "ban": Counter(), "deck": Counter(mains[X]), "extra": Counter(extras[X])} for X in "AB"}
        self.lp = {"A": 8000, "B": 8000}
        self.anomalies = []

    @staticmethod
    def other(X):
        return "B" if X == "A" else "A"

    def _find(self, X, zone, at, code):
        """Where the card is: (player, zone, index or None), the stated place first."""
        piles = {"hand": "hand", "top": "deck", "deck": "deck", "gy": "gy", "banished": "ban", "extra": "extra"}
        order = []
        for Y in (X, self.other(X)):
            if zone in ("M", "S"):
                order += [(Y, zone, at), (Y, zone, None)]
            elif zone in piles:
                order.append((Y, piles[zone], None))
            order += [(Y, z, None) for z in ("hand", "M", "S", "gy", "ban", "extra", "deck")]
        for Y, z, a in order:
            if z in ("M", "S"):
                for n, entry in enumerate(self.z[Y][z]):
                    if entry[1] == code and (a is None or entry[0] == a):
                        return Y, z, n
            elif self.z[Y][z][code] > 0:
                return Y, z, None
        return None

    def take(self, X, place, code, j):
        """Removes the card; returns its owner and its entry (None for a pile), or None if no such card is anywhere."""
        zone, at = place
        found = self._find(X, zone, at, code)
        if not found:
            self.anomalies.append((j, f"no {code} anywhere to move"))
            return None
        Y, z, n = found
        want = {"top": "deck", "banished": "ban"}.get(zone, zone)
        if Y != X or z != want or (z in ("M", "S") and self.z[Y][z][n][0] != at):
            self.anomalies.append((j, f"{code} taken from {Y} {z} instead of {X} {zone} {at}"))
        if z in ("M", "S"):
            entry = self.z[Y][z].pop(n)
            return entry[-1], entry
        self.z[Y][z][code] -= 1
        return Y, None

    def put(self, X, place, code, owner, up=True, pos="ATK"):
        zone, at = place
        if zone == "M":
            self.z[X]["M"].append([at, code, up, None if code == TOKEN else pos, owner])
        elif zone == "S":
            self.z[X]["S"].append([at, code, up, owner])
        elif code != TOKEN:  # a Token leaving the field ceases to exist
            pile = {"hand": "hand", "top": "deck", "deck": "deck", "gy": "gy", "banished": "ban", "extra": "extra"}[zone]
            self.z[owner][pile][code] += 1

    def entry_at(self, X, zone, at, code=None):
        for Y in (X, self.other(X)):
            for entry in self.z[Y][zone]:
                if entry[0] == at and (code is None or entry[1] == code):
                    return entry
            if code is not None:
                for entry in self.z[Y][zone]:
                    if entry[1] == code:
                        return entry
        return None

    def apply(self, e, j):
        X, k, code = e["actor"], e["kind"], e.get("code")
        if k in ("draw", "mill"):
            got = self.take(X, ("deck", None), code, j)
            if got:
                self.put(X, ("hand" if k == "draw" else "gy", None), code, got[0])
        elif k in ("move", "random"):
            dst = e.get("dst", ("gy", None))
            got = self.take(X, e["src"], code, j)
            if got:
                # A face-down card moved on the field stays face-down: from a Spell & Trap Zone to another, or wherever the
                # line says "Set " (a Set monster to another Monster Zone; to a Spell & Trap Zone, which no rule does: kept
                # face-down there as the line says, and noted).
                face_down = got[1] is not None and not got[1][2] and dst[0] in ("M", "S") and ((e["src"][0] == "S" and dst[0] == "S") or e.get("set"))
                if face_down and e["src"][0] == "M" and dst[0] == "S":
                    self.anomalies.append((j, f"Set monster {code} moved into a Spell & Trap Zone"))
                # a monster moved onto the field keeps its position; from a pile its position is not stated (None)
                self.put(X, dst, code, got[0], up=not face_down, pos=got[1][3] if got[1] is not None and dst[0] == "M" else None)
        elif k == "summon":
            if e["how"] == "flip":
                entry = self.entry_at(X, "M", e["src"][1], code)
                if entry:
                    entry[2], entry[3] = True, "ATK"
                else:
                    self.anomalies.append((j, f"no Set {code} to Flip Summon"))
                return
            got = self.take(X, e["src"], code, j)
            if got:
                up = e["how"] != "set"
                self.put(X, e["dst"], code, got[0], up=up, pos="DEF" if e["how"] == "set" else e["pos"])
        elif k == "activate":
            if e["src"][0] == "S" and e["dst"] == e["src"]:
                entry = self.entry_at(X, "S", e["src"][1], code)
                if entry:
                    entry[2] = True
                else:
                    self.anomalies.append((j, f"no Set {code} to activate"))
            else:
                got = self.take(X, e["src"], code, j)
                if got:
                    self.put(X, e["dst"], code, got[0], up=True)
        elif k == "flip":
            entry = self.entry_at(X, e["at"][0], e["at"][1], code)
            if entry:
                entry[2] = True
            else:
                self.anomalies.append((j, f"no Set {code} to flip"))
        elif k == "position":
            entry = self.entry_at(X, e["at"][0], e["at"][1], code)
            if not entry and e["at"][0] == "M":  # a Token is logged by its own name
                entry = self.entry_at(X, "M", e["at"][1], TOKEN)
            if not entry:
                self.anomalies.append((j, f"no {code} to change position"))
            elif e["at"][0] == "M":
                entry[2], entry[3] = (False, "DEF") if e["pos"] == "SET" else (True, e["pos"])
            else:
                entry[2] = e["pos"] != "SET"
        elif k == "token":
            if e.get("removed"):
                for Y in (X, self.other(X)):
                    hits = [n for n, entry in enumerate(self.z[Y]["M"]) if entry[1] == TOKEN]
                    if hits:
                        at = [n for n in hits if self.z[Y]["M"][n][0] == e["at"][1]]
                        self.z[Y]["M"].pop((at or hits)[0])
                        break
                else:
                    self.anomalies.append((j, "no Token to remove"))
            elif "atk" not in e:
                self.put(X, e["at"], TOKEN, X, up=True)
        elif k == "lp":
            self.lp[X] += e["change"]
        elif k == "note" and e.get("control"):
            src, dst = e["control"]
            got = self.take(X, ("M", src), code, j)
            if got:  # the card may have been found in a pile (a line missing before): face-up, position not stated
                entry = got[1]
                self.z[self.other(X)]["M"].append([dst, code, entry[2] if entry else True, entry[3] if entry else None, got[0]])

    # The comparison: cards as multisets per zone, monster positions apart, and the count of each zone.
    @staticmethod
    def _items(c):
        return tuple(sorted((k, v) for k, v in c.items() if v))

    def key(self):
        out = []
        for X in "AB":
            z = self.z[X]
            out.append((self._items(z["hand"]), tuple(sorted((m[1], m[2]) for m in z["M"])), tuple(sorted((s[1], s[2]) for s in z["S"])),
                        self._items(z["gy"]), self._items(z["ban"]), sum(z["deck"].values()), self._items(z["extra"])))
        return tuple(out)

    def positions(self):
        return tuple(tuple(sorted(((m[1], m[2], m[3]) for m in self.z[X]["M"]), key=repr)) for X in "AB")

    def zones(self):
        """Which card is in which numbered zone: a tie-break only (people may click any free zone)."""
        return tuple(frozenset([("M", m[0], m[1]) for m in self.z[X]["M"]] + [("S", c[0], c[1]) for c in self.z[X]["S"]]) for X in "AB")


def engine_zones(st, player_of_seat, cards):
    out = {"A": set(), "B": set()}
    for _cid, code, seat, place, seq, _pos, _owner, _atk, _def in st["cards"]:
        if place == "mzone" and seq < 5:
            out[player_of_seat[seat]].add(("M", seq + 1, TOKEN if cards.token(code) else code))
        elif place == "szone" and seq < 5:
            out[player_of_seat[seat]].add(("S", seq + 1, code))
    return out


def positions_fit(log, engine):
    """The log's monster positions against the engine's, a Token whose position the log never gave fitting any."""
    for a, b in zip(log, engine):
        if len(a) != len(b):
            return False
        rest = list(b)
        for entry in sorted(a, key=lambda m: m[2] is None):
            hit = next((n for n, m in enumerate(rest) if m[:2] == entry[:2] and (entry[2] is None or m[2] == entry[2])), None)
            if hit is None:
                return False
            rest.pop(hit)
    return True


def engine_key(st, player_of_seat, cards):
    """The engine's table in Table.key()'s form, and its monster positions."""
    z = {X: {"hand": Counter(), "M": [], "S": [], "gy": Counter(), "ban": Counter(), "deck": 0, "extra": Counter(), "pos": []} for X in "AB"}
    for _cid, code, seat, place, _seq, pos, _owner, _atk, _def in st["cards"]:
        t = z[player_of_seat[seat]]
        if place == "deck":
            t["deck"] += 1
        elif place == "hand":
            t["hand"][code] += 1
        elif place == "mzone":
            token = cards.token(code)
            c = TOKEN if token else code
            t["M"].append((c, bool(pos & 5)))
            t["pos"].append((c, bool(pos & 5), "ATK" if pos & 3 else "DEF"))
        elif place == "szone":
            t["S"].append((code, bool(pos & 5)))
        elif place == "grave":
            t["gy"][code] += 1
        elif place == "removed":
            t["ban"][code] += 1
        elif place == "extra":
            t["extra"][code] += 1
    key = tuple((Table._items(z[X]["hand"]), tuple(sorted(z[X]["M"])), tuple(sorted(z[X]["S"])), Table._items(z[X]["gy"]), Table._items(z[X]["ban"]), z[X]["deck"],
                 Table._items(z[X]["extra"])) for X in "AB")
    return key, tuple(tuple(sorted(z[X]["pos"], key=repr)) for X in "AB")


def signature(st):
    """A decision as the self-test compares two duels at it: the table (no Deck order below the draws, hands as multisets),
    who acts, the prompt and its option rows."""
    if st["status"] != "OK":
        return [st["table_hash"], "over"]
    return [st["table_hash"], st["seat"], st["msg"], [o["row"] for o in st["options"]]]


def shape(key):
    return tuple((sum(n for _, n in t[0]), len(t[1]), len(t[2]), sum(n for _, n in t[3]), sum(n for _, n in t[4]), t[5], sum(n for _, n in t[6])) for t in key)


_FLAT = {}


def flat(key, faces=True):
    """A table as one multiset of (player, zone, card[, face]) and the Deck counts, for distances. Cached by table."""
    k = (key, faces)
    out = _FLAT.get(k)
    if out is None:
        out = {}
        for p, t in enumerate(key):
            for n in (0, 3, 4, 6):
                for code, count in t[n]:
                    out[(p, n, code)] = out.get((p, n, code), 0) + count
            for n in (1, 2):
                for code, up in t[n]:
                    k2 = (p, n, code, up) if faces else (p, n, code)
                    out[k2] = out.get(k2, 0) + 1
            out[(p, 5)] = t[5]
        if len(_FLAT) > 200000:
            _FLAT.clear()
        _FLAT[k] = out
    return out


def distance(a, b, faces=True):
    """Cards out of place between two tables: the size of each zone's multiset difference, summed, plus the difference of
    the Deck counts. Without faces a card turned face-up where it stands counts as no change."""
    fa, fb = flat(a, faces), flat(b, faces)
    d = 0
    for k, v in fa.items():
        w = fb.get(k, 0)
        d += v - w if v > w else w - v
    for k, w in fb.items():
        if k not in fa:
            d += w
    return d


# ---------------------------------------------------------------------------------------------------------------- shortcuts
SHORTCUT_WINDOW = 12  # log events a Spell used straight from the hand may stay on the engine's table
NO_ZONE = 0  # the zone of a card a line read as a shortcut puts on the field: the line states none (Dueling Book's are 1 to 5)
NOT_ONE_USE = 0x20000 | 0x40000 | 0x80000  # Continuous, Equip, Field: a Spell that stays, so sent from the hand it was discarded
BATTLE_HAND = "Blackwing - Kalut the Moon Shadow"  # sent from the hand as the cost of its effect in the Damage Step
BATTLE_HAND_SIDE = "Blackwing"  # the name its player's battling monster must carry
BATTLE_HAND_WINDOW = 8  # lines after an attack's declaration in which that send is still read as part of the attack
BATTLE_HAND_GAIN = 1400  # the ATK its effect adds: what the damage of the battle grows by


def read_shortcuts(evs, cards, prefer, turn_player):
    """The log with three habits of people's logs written out as the steps the engine takes. Dueling Book lets a card be
    dragged anywhere, so a player often skips a place the rules send the card through:

      deck_to_field      "Special Summoned C from Deck to M-k": C taken from the Deck by a search (Reinforcement of the Army,
                         E - Emergency Call, Black Whirlwind) and Summoned at once, never shown in the hand. Read as
                         "Added C from Deck to hand", then the Summon from the hand (Normal or Special: not stated).
      spell_from_hand    "Sent C from hand to GY", C a Spell that does not stay on the field, in its player's own turn before
                         the End Phase: the Spell used without being put in a zone. Read as activated from the hand, and
                         sent to the Graveyard before that player's next action line (or SHORTCUT_WINDOW lines later).
                         Not read when the send is its player's last action of the turn (only notes, phase lines, a
                         shuffle and that player's other sends from the hand follow before the turn ends): a hand-size
                         discard typed without an End Phase line looks so, and a Spell that changes nothing on the
                         table (Shrink) would follow as an activation the player never made.
      deck_to_graveyard  "Sent C from Deck to GY", C a monster: C Special Summoned from the Deck and sent from the field at
                         once (Substitoad tributing what it has just Summoned, Lonefire Blossom), only the end written.
                         Read as a Special Summon from the Deck (zone NO_ZONE and battle position not stated), then sent
                         from the field.

    A fourth habit is a line typed late rather than a place skipped:

      hand_effect_in_battle  "Sent Blackwing - Kalut the Moon Shadow from hand to GY" after the attack of a battle of its
                         player's Blackwing monster, often typed after that battle's life point line or card moves and
                         just before the other player gives up: Kalut's effect, activated in that battle's Damage Step,
                         the send its cost; no line says "activated". One event marked `shortcut` (part 1 only), moved
                         back to right after the attack's declaration when it was typed later. Only when nothing but
                         life point lines, notes and the two battling monsters leaving their zones stands between,
                         within BATTLE_HAND_WINDOW lines; a Kalut sent after any other line (a phase line: one discarded
                         in Main Phase 2; a cost) stays as typed. The life point rules then decide: the damage with
                         Kalut must be the log's, or end the duel where the log ends (Matcher.ended_in_battle_info).

    Each other line becomes two events that carry `shortcut` (id, kind, part 1 or 2, the line as typed). The table after
    the second is the table after the line as typed, so a game played as the line says (a monster truly Special Summoned
    from the Deck, a Spell truly discarded, a monster truly sent from the Deck) is still followed, past the first. Only a
    second search uses this, after the log as typed was not followed (search_game). Returns the events and, by kind, how
    many lines were written out."""
    out, offered, pending, n = [], Counter(), [], 0
    turn, ended = None, False
    # hand_effect_in_battle: the late line back to its attack. `last`: the latest attack still open (index, where the next
    # such line goes, whose monsters fight, whether a line that matters stands between).
    evs, last, i = list(evs), None, 0
    while i < len(evs):
        e, k = evs[i], evs[i]["kind"]
        src, dst = e.get("src") or (None, None), e.get("dst") or (None, None)
        if k == "attack":
            X = e["actor"]
            last = {"at": i, "next": i + 1, "turn": e["turn"], "late": False, "fought": {(X, e.get("src")), (Table.other(X), e.get("at"))},
                    "side": {X: (e.get("card") or "").startswith(BATTLE_HAND_SIDE), Table.other(X): (e.get("target") or "").startswith(BATTLE_HAND_SIDE)}}
        elif last is not None:
            if e["turn"] != last["turn"] or i - last["at"] > BATTLE_HAND_WINDOW + (last["next"] - last["at"] - 1):
                last = None
            elif k == "move" and e.get("card") == BATTLE_HAND and src[0] == "hand" and dst[0] == "gy" and not e.get("set") and not e.get("random") \
                    and last["side"][e["actor"]]:
                n += 1
                offered["hand_effect_in_battle"] += 1
                at = last["next"] if last["late"] else i
                evs.pop(i)
                # The time of the line it now follows: a moved line keeps the order of time (think_seconds is never negative).
                evs.insert(at, {**e, "t": evs[at - 1]["t"] if at < i else e["t"],
                                "text": f"Sent {e['card']} from hand to GY in the Damage Step of this attack [reading of: {e['text']}]",
                                "shortcut": {"id": n, "kind": "hand_effect_in_battle", "part": 1, "line": e["text"], "typed_lines_later": i - at}})
                last["next"] = at + 1
            elif k in ("note", "point"):
                pass
            elif k == "lp" or (k == "move" and src[0] == "M" and (e["actor"], e.get("src")) in last["fought"]):
                last["late"] = True
            else:
                last = None
        i += 1

    def late(p):
        """A Spell's send placed after later lines takes the time of the line it follows."""
        return {**p[0], "t": out[-1]["t"]} if out and out[-1].get("t") is not None else p[0]

    def flush(mine=None):
        nonlocal pending
        for p in pending:
            if mine is None or p[0]["actor"] == mine:
                out.append(late(p))
        pending = [p for p in pending if mine is not None and p[0]["actor"] != mine]

    def last_action(at):
        """The send at `at` is its player's last action of the turn: up to the turn's end only notes, phase lines, a shuffle
        and that player's other sends from the hand to the Graveyard follow. (A log that stops before the turn ends, by a
        concession or otherwise, has no such end.)"""
        e = evs[at]
        for x in evs[at + 1:]:
            if x["turn"] != e["turn"] or x["kind"] == "end":
                return True
            if x["kind"] in ("phase", "shuffle") or (x["kind"] == "note" and "control" not in x):
                continue
            if x["kind"] == "move" and x["actor"] == e["actor"] and (x.get("src") or (None,))[0] == "hand" and (x.get("dst") or (None,))[0] == "gy" \
                    and not x.get("random"):
                continue
            return False
        return False

    for at, e in enumerate(evs):
        if e["turn"] != turn:
            flush()
            turn, ended = e["turn"], False
        k, X = e["kind"], e["actor"]
        src, dst = e.get("src") or (None, None), e.get("dst") or (None, None)
        code = None
        if k in ("summon", "move") and e.get("card"):
            try:
                code = cards.code(e["card"], prefer[X] + prefer[Table.other(X)])
            except KeyError:
                code = None
        ty = cards.type.get(code, 0) if code else 0
        kind = None
        if k == "summon" and e.get("how") == "special" and src[0] == "deck" and dst[0] == "M" and code:
            kind = "deck_to_field"
        elif k == "move" and code and not e.get("set") and not e.get("random") and dst[0] == "gy":
            if src[0] == "hand" and X == turn_player(e["turn"]) and not ended and ty & 0x2 and not ty & NOT_ONE_USE and not last_action(at):
                kind = "spell_from_hand"
            elif src[0] == "deck" and ty & 0x1:
                kind = "deck_to_graveyard"
        if k in ("summon", "activate", "effect", "attack", "phase", "end", "concede") or kind == "spell_from_hand":
            flush(X)
        if k == "concede":  # the log's last line: nothing is placed after it
            flush()
        if k == "end" or (k == "phase" and e.get("phase") == "end"):
            ended = True
        if "shortcut" in e:  # hand_effect_in_battle: already in its place
            kind = None
        if kind is None:
            out.append(e)
            for p in pending:
                p[1] -= 1
            for p in [p for p in pending if p[1] <= 0]:
                out.append(late(p))
                pending.remove(p)
            continue
        n += 1
        offered[kind] += 1
        base = {x: e[x] for x in e if x not in ("kind", "text", "src", "dst", "how", "pos", "set", "at", "random", "facedown")}
        mark = lambda part: {"id": n, "kind": kind, "part": part, "line": e["text"]}  # noqa: E731
        tail = f" [reading of: {e['text']}]"
        card = e["card"]
        if kind == "deck_to_field":
            one = {**base, "kind": "move", "text": f"Added {card} from Deck to hand" + tail, "src": src, "dst": ("hand", None), "set": False, "shortcut": mark(1)}
            # how "unstated": the typed line says Special Summoned of a card taken from the Deck; from the hand it may be
            # the turn's Normal Summon (Stratos after Reinforcement of the Army) or a Special Summon (Gale after Whirlwind)
            two = {**e, "how": "unstated", "text": f"Summoned {card} from hand to M-{dst[1]} ({e.get('pos')})" + tail, "src": ("hand", None), "shortcut": mark(2)}
        elif kind == "spell_from_hand":
            one = {**base, "kind": "activate", "text": f"Activated {card} from hand" + tail, "src": src, "dst": ("S", NO_ZONE), "shortcut": mark(1)}
            two = {**base, "kind": "move", "text": f"Sent {card} to GY" + tail, "src": ("S", NO_ZONE), "dst": ("gy", None), "set": False, "shortcut": mark(2)}
        else:
            one = {**base, "kind": "summon", "how": "special", "text": f"Special Summoned {card} from Deck" + tail, "src": src, "dst": ("M", NO_ZONE), "pos": None,
                   "shortcut": mark(1)}
            two = {**base, "kind": "move", "text": f"Sent {card} to GY" + tail, "src": ("M", NO_ZONE), "dst": ("gy", None), "set": False, "shortcut": mark(2)}
        out.append(one)
        if kind == "spell_from_hand":
            pending.append([two, SHORTCUT_WINDOW])
        else:
            out.append(two)
    flush()
    return out, dict(offered)


TRAILING_SKIP = ("note", "point", "shuffle", "phase", "lp", "attack", "effect", "end")  # lines no card moves by
# A card whose text makes a player draw: its own player ("Draw 1 card", "draws"), or the other player too.
DRAWS = re.compile(r"\bdraws?\b(?! Phase)", re.I)
DRAWS_OTHER = re.compile(r"\b(?:opponent|each player|both players)\b[^.]*?\bdraws?\b(?! Phase)", re.I)


def trailing_draws(evs, turn_player, cards=None):
    """The draws people type after a game is decided, to show the cards they would have drawn next: the indexes of the
    "Drew C" lines of the player whose turn it is not (D), in the turn of the concession, that stand after that turn's last
    other card change. From the concession back, within its turn, lines no card moves by (TRAILING_SKIP: notes but a
    control change, pointing, shuffles, phase lines, life points, attacks, declared effects, "Ended turn") are passed
    over and D's draws collected; any other line (a card moved, Summoned, Set, activated, flipped, a Token, control taken,
    the turn player's own draw) ends the walk. The engine never draws for D there unless a card makes it, so as typed
    such a line can never be followed.

    A real draw of D's in that turn comes from a card's effect (Card Trooper of D's destroyed, Reckless Greed or Jar of
    Greed activated by D, Dark Bribe or Morphing Jar by the turn player). Left out of the log, such a draw can still be
    followed falsely when the engine stops before the effect resolves, at the trigger or chain prompt, with the table
    then the log's without the draw. So with `cards` nothing is left out when a card whose text makes a player draw is
    named in that turn by a line from the one that ended the walk on (a line of D's naming a card that draws, or of the
    turn player's naming a card that makes the opponent or each player draw), or by any activation or declared effect of
    D's in that turn. What is left: a draw by a card the log never names in that turn (a face-down effect never typed,
    a draw-text the database words otherwise); and without `cards`, no such check is made. Only for a second search,
    after the log as typed was not followed (search_game)."""
    end = next((i for i, e in enumerate(evs) if e["kind"] == "concede"), None)
    if end is None:
        return []
    T = evs[end]["turn"]
    tp = turn_player(T)
    out, i = [], end - 1
    while i >= 0 and evs[i]["turn"] == T:
        e = evs[i]
        if e["kind"] == "draw" and e["actor"] != tp:
            out.append(i)
        elif e["kind"] not in TRAILING_SKIP or (e["kind"] == "note" and "control" in e):
            break
        i -= 1
    if not out or cards is None:
        return sorted(out)

    def text(name):
        try:
            return cards.text.get(cards.code(name), "")
        except KeyError:
            return ""
    D, stop = Table.other(tp), i
    for k, e in enumerate(evs[:end]):
        if e["turn"] != T or e["kind"] == "draw":
            continue
        if not (k >= stop or (e["actor"] == D and e["kind"] in ("activate", "effect"))):
            continue
        for name in (e.get("card"), e.get("target")):
            if name and (DRAWS if e["actor"] == D else DRAWS_OTHER).search(text(name)):
                return []
    return sorted(out)


# ---------------------------------------------------------------------------------------------------------------- the game
class Game:
    """One game of a log: its events up to the concession, the lists, and the tracker's table after every event."""

    @staticmethod
    def battle_lines_in_order(evs, near=None):
        """A monster sent from the field by a battle is often typed after the next attack is declared. Such a line (the
        attacker or the attacked monster of the previous attack, leaving the zone it fought from, with no other card change
        between the two attacks) is moved back before the next declaration, so that declaration still binds the step that
        makes it. Returns the events and how many lines were moved. Applied only on a retry, when the log as typed is not
        followed: an effect after the next declaration (Mirror Force) can send the same monsters in the true order. With
        `near` (the furthest event the search reached), only the first such battle at or after near - 2 is changed."""
        evs, moved = list(evs), 0
        last = None  # the latest attack of this turn with no card change since
        i = 0
        while i < len(evs):
            e = evs[i]
            if e["kind"] == "attack":
                if last is not None and last["turn"] == e["turn"] and (near is None or (i >= near - 2 and not moved)):
                    fought = {(last["actor"], last.get("src")), (Table.other(last["actor"]), last.get("at"))}
                    j = i + 1
                    while j < len(evs) and j <= i + 8 and evs[j]["kind"] == "move" and evs[j]["turn"] == e["turn"] \
                            and (evs[j]["actor"], evs[j].get("src")) in fought and evs[j].get("src", ("",))[0] == "M":
                        evs.insert(i, evs.pop(j))
                        moved, i, j = moved + 1, i + 1, j + 1
                last = e
            elif e["kind"] not in NOT_CARDS:
                last = None
            i += 1
        return evs, moved

    def __init__(self, events, number, lists, cards, reorder=False, shortcuts=False):
        self.cards, self.number = cards, number
        game = L.games(events)[number]
        evs = []
        for e in game["events"]:
            evs.append(dict(e))
            if e["kind"] == "concede":
                break
        for e in evs:
            if e["kind"] == "note":
                # control taken: "Moved C from M-k to M2-j", "Moved Set C ..." for a face-down monster (as duel_log reads
                # "Set "). Read before the readings below, which must see it (trailing_draws, read_shortcuts.last_action).
                m = re.fullmatch(r"Moved (Set )?(.+) from M-(\d) to M2-(\d)", e["text"])
                if m:
                    e["card"], e["control"], e["set"] = m[2], (int(m[3]), int(m[4])), bool(m[1])
        self.source = (events, number, lists, cards)
        self.first = game["first"] or "A"
        self.second = Table.other(self.first)
        # People's shortcuts written out (read_shortcuts): only for a second search, after the log as typed was not followed.
        self.shortcuts, self.shortcut_lines = bool(shortcuts), {}
        # Draws typed after the game was decided (trailing_draws), left out: each with the event it stood before.
        self.trailing = []
        if shortcuts:
            drop = trailing_draws(evs, self.turn_player, cards)
            for i in drop:
                after = next(evs[k] for k in range(i + 1, len(evs)) if k not in drop)  # the concession at the latest
                self.trailing.append({"kind": "trailing_draw", "line": evs[i]["text"], "actor": evs[i]["actor"], "turn": evs[i]["turn"], "before": after})
            evs = [e for i, e in enumerate(evs) if i not in set(drop)]
            every = {X: list(lists[X]["main"]) + list(lists[X]["extra"]) + list(lists[X].get("side", [])) for X in "AB"}
            evs, self.shortcut_lines = read_shortcuts(evs, cards, every, self.turn_player)
            if drop:
                self.shortcut_lines = {**self.shortcut_lines, "trailing_draw": len(drop)}
        self.raw_events = list(evs)
        moved_evs, self.late_battle_candidates = self.battle_lines_in_order(evs)
        self.late_battle_lines = 0
        if reorder is not False:  # True: every such battle; a number: only the battle the search was stopped at
            evs, self.late_battle_lines = self.battle_lines_in_order(evs, None if reorder is True else reorder)
        self.player_of_seat = {0: self.first, 1: self.second}
        self.seat_of = {self.first: 0, self.second: 1}
        self.lists = lists
        self.unresolved = []
        prefer = {X: list(lists[X]["main"]) + list(lists[X]["extra"]) + list(lists[X].get("side", [])) for X in "AB"}
        for e in evs:
            for field in ("src", "dst", "at"):  # the Field Spell Zone as the engine's sixth Spell/Trap zone; the Deck's bottom as the Deck
                place = e.get(field)
                if isinstance(place, tuple) and place[:1] == ("F",):
                    e[field] = ("S", 6)
                elif isinstance(place, tuple) and place[:1] == ("bottom",):
                    e[field] = ("deck", None)
            if e["kind"] == "attack" and Cards.norm(e.get("card") or "") == "token":
                # A Token attacks under the word "Token" (Dueling Book names no Token): TOKEN, which a Token's option fits
                # (Matcher.attacker_fits) and no card's does.
                e["code"] = TOKEN
            for field, out in (("card", "code"), ("target", "target_code")):
                if e.get(field) and out not in e:
                    try:
                        e[out] = cards.code(e[field], prefer[e["actor"]] + prefer[Table.other(e["actor"])])
                    except KeyError:
                        try:  # read as a face-down card's "Set " (duel_log), the name may be a card's whole: "Set Rotation"
                            if field != "card" or not e.get("set"):
                                raise
                            e[out] = cards.code("Set " + e[field], prefer[e["actor"]] + prefer[Table.other(e["actor"])])
                            e[field], e["set"] = "Set " + e[field], False  # the whole name, face-up
                        except KeyError:
                            self.unresolved.append(e[field])
                            e[out] = None
        self.events = evs
        self.n = len(evs)
        # Each line read as a shortcut: where its two events stand (a step that lands after the first and not after the
        # second took the reading).
        self.readings = {}
        for j, e in enumerate(evs):
            mark = e.get("shortcut")
            if mark:
                r = self.readings.setdefault(mark["id"], {"id": mark["id"], "kind": mark["kind"], "line": mark["line"], "actor": e["actor"], "turn": e["turn"],
                                                          "code": e.get("code")})
                r["first" if mark["part"] == 1 else "second"] = j
        for r in self.readings.values():
            if r["kind"] == "hand_effect_in_battle":  # one event: taken by the step that passes it (Matcher.record)
                r["second"] = r["first"]
        self.readings = [r for r in self.readings.values() if "first" in r and "second" in r]
        for r in self.trailing:  # where a draw left out stood: before this event (no event of its own, no step takes it)
            r["first"] = next((k for k, e in enumerate(evs) if e is r["before"]), len(evs) - 1)
        # The tables: keys[j] is the table after events[0..j-1].
        t = Table({X: lists[X]["main"] for X in "AB"}, {X: lists[X]["extra"] for X in "AB"})
        self.keys, self.pos, self.lp, self.turn, self.phase, self.at_event_phase = [t.key()], [t.positions()], [dict(t.lp)], [1], [0], []
        self.zones = [t.zones()]
        turn, phase = 1, 0
        for j, e in enumerate(evs):
            if e["turn"] != turn:
                turn, phase = e["turn"], 0
            tp = self.turn_player(turn)
            k = e["kind"]
            if k == "phase":
                phase = RANK[e["phase"]]
            elif k == "end":
                phase = RANK["end"]
            elif k == "attack" and phase < RANK["battle"]:
                phase = RANK["battle"]
            elif e["actor"] == tp and phase < RANK["main1"] and (k in ("summon", "activate") and e.get("src", ("",))[0] == "hand"):
                phase = RANK["main1"]
            self.at_event_phase.append(phase)
            if e.get("code", 0) is None and k not in NOT_CARDS:
                t.anomalies.append((j, f"card name not found: {e.get('card')}"))
            else:
                t.apply(e, j)
            self.keys.append(t.key())
            self.pos.append(t.positions())
            self.zones.append(t.zones())
            self.lp.append(dict(t.lp))
            self.turn.append(turn)
            self.phase.append(phase)
        self.anomalies = t.anomalies
        # The table with the log's coming clean-ups done early: a face-up Spell or Trap the log sends from its zone to the
        # Graveyard within the next few lines of the same turn. People leave a resolved card on the table for a while;
        # the engine sends it at once.
        self.ahead = [None] * (self.n + 1)
        t = Table({X: lists[X]["main"] for X in "AB"}, {X: lists[X]["extra"] for X in "AB"})
        for j in range(self.n + 1):
            if j:
                e = evs[j - 1]
                if not (e.get("code", 0) is None and e["kind"] not in NOT_CARDS):
                    t.apply(e, j - 1)
            soon = [(k, e) for k, e in enumerate(evs[j:j + 16], j) if e["kind"] == "move" and e["src"][0] == "S" and e["dst"][0] == "gy" and not e.get("set")
                    and e["turn"] == self.turn[j]]
            if self.shortcuts:
                # Only a card that stands face-up in a Spell & Trap Zone now: with a line read as a shortcut the engine is
                # often a step behind the log, and a card not yet activated is not cleaned up early. (The search of the log
                # as typed keeps the wider rule it was measured with.)
                soon = [(k, e) for k, e in soon if any(c[1] == e.get("code") and c[2] for Y in "AB" for c in t.z[Y]["S"])]
            if soon:
                early = copy.deepcopy(t)
                for k, e in soon:
                    early.apply(e, k)
                self.ahead[j] = early.key()
        self.changed = [self.keys[j + 1] != self.keys[j] for j in range(self.n)]
        # hi[j]: the phase the log is in at the next card change of the same turn, from the table after event j-1 on.
        self.hi = [RANK["end"]] * (self.n + 1)
        nxt = None
        for j in range(self.n, -1, -1):
            if j < self.n and self.changed[j]:
                nxt = j
            if nxt is not None and self.turn[nxt + 1] == self.turn[j]:
                self.hi[j] = self.at_event_phase[nxt]
            else:
                self.hi[j] = RANK["end"]
        self.next_change = [None] * (self.n + 1)
        nxt = None
        for j in range(self.n, -1, -1):
            if j < self.n and self.changed[j]:
                nxt = j
            self.next_change[j] = nxt
        # The lines the engine must answer in their turn: attacks and life point changes. next_attack[j] / next_lp[j]: the
        # first such event at j or after.
        self.next_attack, self.next_lp, self.next_effect = [None] * (self.n + 1), [None] * (self.n + 1), [None] * (self.n + 1)
        for j in range(self.n - 1, -1, -1):
            self.next_attack[j] = j if evs[j]["kind"] == "attack" else self.next_attack[j + 1]
            self.next_lp[j] = j if evs[j]["kind"] == "lp" else self.next_lp[j + 1]
            self.next_effect[j] = j if evs[j]["kind"] == "effect" and evs[j].get("code") else self.next_effect[j + 1]
        self.first_draw = {}
        for j, e in enumerate(evs):
            if e["kind"] == "draw" and e["actor"] == self.turn_player(e["turn"]):
                self.first_draw.setdefault(e["turn"], j)
        self.path = [0]
        for j in range(self.n):
            self.path.append(self.path[-1] + (distance(self.keys[j], self.keys[j + 1]) if self.changed[j] else 0))
        # The log's last card change, or battle position it states (a position line changes no card in the table's key,
        # but a game that ends before the log's last positions is not followed to its end).
        changes = [j for j in range(self.n) if self.changed[j] or evs[j]["kind"] in ("position", "flip")]
        self.final = (changes[-1] + 1) if changes else 0
        # A log whose life points end at 0 records a duel won by damage: the engine must end the duel too.
        self.ends_by_damage = min(self.lp[-1].values()) <= 0
        # The duel's winner when the log ends by damage: the player whose life points stay above 0.
        self.winner = next((X for X in "AB" if self.lp[-1][X] > 0), None) if self.ends_by_damage else None
        # The player who gives up, when the log ends so: a duel the engine ends must be won by the other.
        self.gave_up = next((e["actor"] for e in reversed(evs) if e["kind"] == "concede"), None)
        self.shapes = [shape(k) for k in self.keys]

    def turn_player(self, turn):
        return self.first if turn % 2 == 1 else self.second

    def turns(self):
        return max((e["turn"] for e in self.events), default=0)


# ---------------------------------------------------------------------------------------------------------------- lists
def seen_copies(events, number, lists, cards):
    """For each player, the most copies of each card that stood outside the Deck at once in this game."""
    probe = Game(events, number, {X: {"main": lists[X]["main"] + lists[X]["side"], "extra": lists[X]["extra"] + lists[X]["side"], "side": []} for X in "AB"}, cards)
    seen = {X: Counter() for X in "AB"}
    t = Table({X: lists[X]["main"] + lists[X]["side"] for X in "AB"}, {X: lists[X]["extra"] for X in "AB"})
    for j, e in enumerate(probe.events):
        t.apply(e, j)
        for X in "AB":
            z = t.z[X]
            out = z["hand"] + z["gy"] + z["ban"] + Counter(m[1] for m in z["M"]) + Counter(s[1] for s in z["S"])
            for Y in "AB":
                for m in t.z[Y]["M"]:
                    if m[-1] == X and Y != X:
                        out[m[1]] += 1
            for code, n in out.items():
                if code != TOKEN and n > seen[X][code]:
                    seen[X][code] = n
    for e in probe.events:  # a card named in any line was seen, even if the tracker could not place it
        if e.get("code") and e.get("code") != TOKEN and e["kind"] in ("draw", "mill", "summon", "activate", "effect", "move", "random", "reveal"):
            seen[e["actor"]][e["code"]] = max(seen[e["actor"]][e["code"]], 1)
    return seen


def game_lists(folder, number, events, cards):
    """Each player's lists for the game: game 1 as given; later games with the side cards seen swapped in by the fixed rule."""
    raw = {X: read_ydk(Path(folder) / f"{X}.ydk") for X in "AB"}
    lists = {X: {"main": list(raw[X]["main"]), "extra": list(raw[X]["extra"]), "side": list(raw[X].get("side", [])), "assumed": False, "added": [], "removed": []} for X in "AB"}
    if number == 1:
        return lists
    seen = seen_copies(events, number, lists, cards)
    for X in "AB":
        main, extra, side = Counter(lists[X]["main"]), Counter(lists[X]["extra"]), Counter(lists[X]["side"])
        added = []
        for code, n in sorted(seen[X].items()):
            have = main[code] + extra[code]
            if n > have and side[code]:
                added += [code] * min(n - have, side[code])
        removed = []
        for code in added:
            pool = extra if cards.extra_kind(code) else main
            unseen = [c for c in pool if pool[c] > 0 and seen[X][c] == 0]
            if not unseen:
                raise SystemExit(f"{X}: no unseen card to side out for {cards.label(code)}")
            out = min(unseen, key=lambda c: (-pool[c], cards.label(c)))
            pool[out] -= 1
            pool[code] += 1
            removed.append(out)
        main_list, extra_list = list(raw[X]["main"]), list(raw[X]["extra"])
        for code, out in zip(added, removed):
            target = extra_list if cards.extra_kind(code) else main_list
            target.remove(out)
            target.append(code)
        lists[X] = {"main": main_list, "extra": extra_list, "side": list(raw[X].get("side", [])), "assumed": True, "added": added, "removed": removed}
        # assumed even with nothing swapped: a player may side in cards that never show
    return lists


# ---------------------------------------------------------------------------------------------------------------- matcher
class Budget(Exception):
    pass


class Exhausted(Exception):
    pass


class Void(Exception):
    """serve answered void: the duel is whatever an engine failure left."""


class Matcher:
    U = 4            # steps in a row that may match no log table
    NEAR = 8         # at most this many cards out of place in such a step
    WINDOW = 160     # log events ahead a step may jump
    STALL = 60       # steps in a row without the log position moving
    SEEDS = {2: 400, 4: 6000, 6: 12000, 99: 400}  # seeds tried for one random step, by the cards it has out of place
    # when a hand is off (one card drawn after a shuffle is about 1 in 35, two about 1 in 600, three about 1 in 6000);
    # 400 otherwise, and for a step further off than three cards drawn
    MAX_PLAYS = 250000
    HANDLES = 120
    FINAL_PLAYS = 3000  # engine steps spent looking for the damage that ends a duel, once the log's last card change is reached

    def __init__(self, game, serve, deck_names, script_decks, log=print):
        self.g, self.s, self.cards, self.log = game, serve, game.cards, log
        self.deck_names, self.script_decks = deck_names, script_decks
        self.plays = self.seed_trials = self.seeds_used = self.top_refusals = self.backups = self.rebuilds = self.seed_searches = 0
        self.top_refusal_reasons = Counter()
        self.script = []   # (kind, text): kind in head, top, seed, comment, play
        self.decisions = []
        self.stack = []
        self.best = {"ptr": -1}
        self.live = []
        self.result = None
        self.debug = None
        self.ptr_now = 0
        self._from, self._span = None, {}
        self.at_final, self.win_missing = None, False
        self.lp_from = 10 ** 9   # life point lines from this event on are not bound (a second pass after the log's totals proved unreachable)
        self.lp_blocked = None   # the furthest life point line that stopped a step (its total could not be met there)
        self.lp_gap = None       # the event from which the script's life points leave the log's
        self.end_unmet = None    # the log's last lines (attacks, life points, the win) the engine did not do
        self.void_line = None
        self.trials = {}
        self.used, self.at_final_used = [], []   # (script index of the play, reading id): steps that took a shortcut reading
        # Every step of the path: (script index, prompt, turn, whether it touched a line read as a shortcut, the log position it
        # started from, the one it reached). mark_inferred, ended_in_battle_info.
        self.steps, self.at_final_steps = [], []
        self.ended_on_reading = None  # the step that ended the duel on a reading (ended_in_battle_info), with its script index

    # -- serve helpers
    def ok(self, line):
        out = self.s(line)
        if not out.get("ok"):
            raise SystemExit(f"serve refused '{line}': {out}")
        return out

    def state(self):
        return self.s("state")

    def snapshot(self):
        h = self.ok("snapshot")["handle"]
        self.live.append(h)
        return h

    def drop(self, h):
        if h in self.live:
            self.live.remove(h)
            self.s(f"drop {h}")

    # -- the log side
    def order_lines(self):
        lines = []
        for seat in (0, 1):
            X = self.g.player_of_seat[seat]
            left = Counter(self.g.lists[X]["main"])
            codes = []
            for e in self.g.events:
                if e["actor"] == X and e["kind"] in ("draw", "mill") and e.get("code"):
                    if left[e["code"]] <= 0:
                        break
                    left[e["code"]] -= 1
                    codes.append(e["code"])
            lines.append(f"order {seat} " + " ".join(map(str, codes)))
        return lines

    def top_lines(self, st, ptr):
        """For each seat, its next draws and mills from the log after ptr, as far as its Deck now holds them. Other cards
        the log takes from the Deck (searched, banished, summoned) go in their turn too: a card drawn and used in one
        step is often logged as taken from the Deck, and a card a search picks leaves the order of the rest as it was."""
        lines = []
        for seat in (0, 1):
            X = self.g.player_of_seat[seat]
            deck = Counter(c[1] for c in st["cards"] if c[2] == seat and c[3] == "deck")
            codes = []
            for e in self.g.events[ptr:]:
                from_deck = e["kind"] in ("draw", "mill") or (e["kind"] in ("move", "summon") and (e.get("src") or ("",))[0] == "deck")
                if e["actor"] == X and from_deck and e.get("code"):
                    if deck[e["code"]] <= 0:
                        break
                    deck[e["code"]] -= 1
                    codes.append(e["code"])
            if codes:
                lines.append(f"top {seat} " + " ".join(map(str, codes)))
        return lines

    def judge(self, st, ptr, exact_only=False, upto=None):
        """Where the engine's table stands against the log from ptr on: (tier, j, distance, same_shape). Tier 0: the cards,
        the battle positions the log states and the phase as the log has them at event j; 2: the same with the phase
        tolerated (or the turn ahead); 3: no log table matches, j is the nearest and distance the cards out of place; 9: the
        engine ended the game where the log did not (attack lines left, or another winner). (Tier 1, positions off, is no
        longer produced: a position the log states binds.)"""
        g = self.g
        if st["status"] == "OVER":
            rest = [e for e in g.events[ptr:] if e["kind"] not in NOT_CARDS]
            attacks = [e for e in g.events[ptr:] if e["kind"] == "attack"]
            # The log's winner: by damage, or the player who did not give up. (A log that stops with neither leaves it
            # open; write_outputs reports every duel the engine ended where the log does not end by damage.)
            want = g.winner or (Table.other(g.gave_up) if g.gave_up else None)
            winner_ok = want is None or st.get("winner") == g.seat_of[want]
            return (0, g.n, 0, True, True) if (ptr >= g.final or not rest) and not attacks and winner_ok else (9, ptr, 99, False, False)
        key, pos = engine_key(st, g.player_of_seat, self.cards)
        eturn, ephase = st["turn"], RANK[st["phase"]]
        best = None
        for j in range(ptr, min(ptr + self.WINDOW, g.n, g.n if upto is None else upto) + 1):
            tj = g.turn[j]
            if tj > eturn + 1:
                break
            early = False
            if g.keys[j] != key:
                if g.ahead[j] != key:
                    continue
                early = True
            if tj == eturn:
                exact_turn = True
                # Not ahead of the log's phase at its next card change; but Main Phase 2 where the log, its Battle Phase
                # done, never clicked into Main Phase 2 (its attacks are bound apart, below).
                if ephase > g.hi[j] and not (g.hi[j] == RANK["battle"] and ephase == RANK["main2"]):
                    continue
            elif tj == eturn + 1 and ephase == RANK["end"] and j <= g.first_draw.get(tj, g.n):
                exact_turn = False
            elif tj == eturn - 1 and g.phase[j] == RANK["end"] and ephase <= RANK["standby"]:
                exact_turn = False
            else:
                continue
            # A battle position the log states (a Summon in ATK or DEF, a Set, a change, a flip) must be the engine's.
            if not positions_fit(g.pos[j], pos):
                continue
            # 0 exact, 2 the phase or the turn only tolerated, or clean-ups done early (1, positions off, is no longer a match)
            tier = 2 if early or not exact_turn or ephase != g.phase[j] else 0
            if best is None or tier < best[0]:
                best = (tier, j, 0, True, True)
                if tier == 0:
                    break
        if best or exact_only:
            return best or (3, ptr, 10 ** 6, False, False)
        # No log table matches. The nearest one ahead; whether one of the same shape is near (a random event: the right
        # number of cards in each place, other cards); and whether the engine's table lies between the log's at ptr and a
        # later one, having done part of the log's changes and nothing else (an action resolved in another click order).
        sh = shape(key)
        base = distance(g.keys[ptr], key, faces=False)
        # A Set card turned face-up where it stands (an activation under way) is a change too, though not a move.
        turned = not base and distance(g.keys[ptr], key) > 0
        if self._from != ptr:
            self._from, self._span = ptr, {}
        near, shaped, between = (10 ** 6, ptr), 10 ** 6, None
        for j in range(ptr, min(ptr + 40, g.n) + 1):
            if abs(g.turn[j] - eturn) > 1:
                continue
            d = distance(g.keys[j], key)
            if d < near[0]:
                near = (d, j)
            if g.shapes[j] == sh and d < shaped:
                shaped = d
            if j not in self._span:
                self._span[j] = distance(g.keys[ptr], g.keys[j], faces=False)
            if (base or turned) and base + distance(g.keys[j], key, faces=False) == self._span[j] and (between is None or d < between[0]):
                between = (d, j)
        d, j = between or near
        return (3, j, d, shaped <= 6, between is not None)

    def upcoming(self, ptr, limit=60):
        g = self.g
        out = []
        turn = g.turn[min(ptr, g.n)]
        for e in g.events[ptr:ptr + limit]:
            if e["turn"] > turn + 1:
                break
            out.append(e)
        return out

    def option_code(self, o):
        if o["code"] > 0:
            return o["code"]
        return self.cards.code_of_cid.get(o["cid"]) if o["cid"] > 1 else None

    def attacker_fits(self, o, e):
        """The option's card is the attacker the log's attack line e names: the same card, or for a line that names a Token
        ("Token", code TOKEN) any Token (a card of the Token type). A Token's option fits no line naming a card, and an
        option whose card is unknown fits none."""
        code = self.option_code(o)
        if code is None or e.get("code") is None:
            return False
        return code == e["code"] or (e["code"] == TOKEN and self.cards.token(code))

    def hint(self, st, o, up):
        """How well an option fits the log's next lines: the position of the first line it answers (lower is better)."""
        X = self.g.player_of_seat[st["seat"]]
        msg = st["msg"]
        act = ACTS[o["act"]] if o["act"] < len(ACTS) else "none"
        code = self.option_code(o)

        def first(pred, own=True):
            for n, e in enumerate(up):
                if (not own or e["actor"] == X) and pred(e):
                    return n
            return None

        if o["finish"]:
            return 900
        if act == "cancel":
            return 500
        if o["phase"]:
            want = {1: "battle", 2: "main2", 3: "end"}[o["phase"]]
            n = first(lambda e: (e["kind"] == "phase" and e["phase"] == want) or (want == "end" and e["kind"] == "end") or (want == "battle" and e["kind"] == "attack"))
            return 600 if n is None else n
        # A position or a zone: the offset of the line that states it when this option is what it states, else 450 (no
        # line of its own; the option that fits comes first either way).
        if msg == "select_position":
            n = first(lambda e: e.get("code") == code and e["kind"] in ("summon", "position"))
            if n is None:
                return 450
            want = up[n].get("pos")
            return n if (want == "ATK" and o["position"] == 1) or (want == "DEF" and o["position"] == 4) or (want == "SET" and o["position"] in (2, 8)) else 450
        if msg in ("select_place", "select_disfield"):
            n = first(lambda e: e["kind"] in ("summon", "activate", "move", "token") and (e.get("dst") or e.get("at") or ("", 0))[0] in ("M", "S"))
            if n is None:
                return 450
            zone, at = up[n].get("dst") or up[n].get("at")
            if not at:  # a line read as a shortcut states no zone
                return 450
            want = at if zone == "M" else 7 + at
            return n if o["place"] == want else 450
        if code:
            kinds = {
                "summon": lambda e: e["kind"] == "summon" and e["how"] == "normal",
                "mset": lambda e: e["kind"] == "summon" and e["how"] == "set" and e["dst"][0] == "M",
                "set": lambda e: e["kind"] == "summon" and e["how"] == "set" and e["dst"][0] == "S",
                "spsummon": lambda e: e["kind"] == "summon" and e["how"] == "special",
                # a Set card sent from its zone straight to the Graveyard is how many people log an activation
                "activate": lambda e: e["kind"] in ("activate", "effect") or (e["kind"] == "move" and e["src"][0] == "S"),
                "repo": lambda e: e["kind"] == "position" or (e["kind"] == "summon" and e["how"] == "flip"),
                "attack": lambda e: e["kind"] == "attack",
                "direct": lambda e: e["kind"] == "attack" and e["target"] is None,
            }
            if act in ("attack", "direct"):
                n = first(lambda e: kinds[act](e) and self.attacker_fits(o, e))
            elif act in kinds:
                n = first(lambda e: e.get("code") == code and kinds[act](e))
                if n is None and act == "activate" and msg in ("select_effectyn", "select_chain", "select_yesno"):
                    # People often carry out an effect without declaring it: a yes may fit when the log's next card change
                    # is this player's own, but with no line for it, it comes after declining (500). An activation whose
                    # resolution does the log's next card changes is ranked ahead by its result, not by this.
                    k = self.g.next_change[self.ptr_now] if self.ptr_now <= self.g.n else None
                    if k is not None and self.g.events[k]["actor"] == X and self.g.turn[k] == st["turn"]:
                        return 550
            else:  # a card to pick: any line naming it, by anyone, as the card or as an attack's target
                n = first(lambda e: e.get("code") == code or e.get("target_code") == code, own=False)
            return 700 if n is None else n
        return 800

    # -- the search
    def try_option(self, i, o, seed, ptr, exact_only=False, before=None):
        """Plays option i (after `seed` when given) from where the duel stands: (tier, j, distance, same_shape, between,
        state) or None."""
        if self.plays >= self.MAX_PLAYS:
            raise Budget()
        if seed is not None:
            self.ok(f"seed {seed}")
        if self.target_mismatch(before, o, ptr):
            return None
        self.plays += 1
        out = self.s(f"play {i} {o['row']}")
        if not out.get("ok"):  # refused, or void: every caller restores a snapshot before the next op
            return None
        after = self.state()
        judged = self.bound_judge(after, o, ptr, exact_only, before["seat"], before)
        if judged[0] == 9 and self.ended_in_battle(before, o, after, ptr):
            judged = (0, self.g.n, 0, True, True)
        if judged[0] == 9:
            return None
        if self.lp_unlogged(before, after, ptr, judged[1]):
            # Off the log by its life points: not a match, nor a step to take off the log; but the same cards with other
            # life points may be a random step (a random discard's damage) for the seed search.
            judged = (3, judged[1], max(judged[2], 1), judged[0] <= 2 or judged[3], False)
        return (*judged, after)

    def ended_in_battle(self, before, o, after, ptr):
        return self.ended_in_battle_info(before, o, after, ptr) is not None

    def ended_in_battle_info(self, before, o, after, ptr):
        """The engine ended the duel in a battle with one card line of the log still ahead: followed all the same (the facts
        returned, else None) when that line is the cost of a hand effect read into this battle (read_shortcuts,
        hand_effect_in_battle), the step is that card's activation by its player from a table that is the log's, no attack
        line is left, and the engine's loser is the player who gives up in the log. (The engine shows no table once the
        duel is over; the step's one card change before the damage is that cost.) The engine's battle is the log's: the
        path's last battle command is the declaration that took the log past that attack's line. Life points: the engine's before the
        step are the log's there; the log's life point lines still ahead are all the loser's losses; and when the log
        types that damage, it plus BATTLE_HAND_GAIN for each such effect of the winner in this battle is at least the
        loser's life points (the damage that ended the duel is the attack's with the effect; the log, whose player gave
        up, shows the attack's own). With no damage typed, that the damage ends the duel is the engine's word."""
        g = self.g
        if not g.shortcuts or after.get("status") != "OVER" or before is None or before.get("status") != "OK":
            return None
        rest = [k for k in range(ptr, g.n) if g.events[k]["kind"] not in NOT_CARDS]
        if len(rest) != 1 or (g.events[rest[0]].get("shortcut") or {}).get("kind") != "hand_effect_in_battle" or any(e["kind"] == "attack" for e in g.events[ptr:]):
            return None
        e = g.events[rest[0]]
        act = ACTS[o["act"]] if o["act"] < len(ACTS) else "none"
        if act != "activate" or self.option_code(o) != e["code"] or before["seat"] != g.seat_of[e["actor"]]:
            return None
        gave_up = [x["actor"] for x in g.events if x["kind"] == "concede"]
        if not gave_up or after.get("winner") != g.seat_of[Table.other(gave_up[-1])]:
            return None
        loser, winner = gave_up[-1], Table.other(gave_up[-1])
        key, _ = engine_key(before, g.player_of_seat, self.cards)
        if key not in (g.keys[ptr], g.ahead[ptr]) or not before.get("lp"):
            return None
        lp = {g.player_of_seat[seat]: before["lp"][seat] for seat in (0, 1)}
        if lp != g.lp[ptr]:
            return None
        attack = next((k for k in range(ptr - 1, -1, -1) if g.events[k]["kind"] == "attack"), None)
        if attack is None or g.events[attack]["turn"] != e["turn"]:
            return None
        # The battle the engine stands in is that attack: the path's last battle command is the step that took the log
        # past its line (an attack the log does not have, made after it, ends no duel here).
        battle = next((s for s in reversed(self.steps) if s[1] == "select_battlecmd"), None)
        if battle is None or len(battle) < 6 or not battle[4] <= attack < battle[5]:
            return None
        typed = [x for x in g.events[ptr:] if x["kind"] == "lp"]
        if any(x["actor"] != loser or x["change"] >= 0 for x in typed):
            return None
        effects = sum(1 for x in g.events[attack + 1:] if (x.get("shortcut") or {}).get("kind") == "hand_effect_in_battle" and x["actor"] == winner)
        damage = -sum(x["change"] for x in typed) if typed else None
        if damage is not None and damage + BATTLE_HAND_GAIN * effects < lp[loser]:
            return None
        return {"event": rest[0], "line": f"{e['actor']}: {e['shortcut']['line']}", "attack_event": attack, "gives_up": loser,
                "life_points_before_the_step": lp, "log_life_points_there": dict(g.lp[ptr]), "damage_the_log_types": damage,
                "hand_effects_of_the_winner_in_the_battle": effects, "gain_each": BATTLE_HAND_GAIN,
                "lethal_by_the_log": None if damage is None else True}

    def target_mismatch(self, st, o, ptr):
        """The attack target the log names: at the prompt that picks the target of the attack just declared (every option an
        opponent's monster), the option must be the log's target."""
        g = self.g
        k = ptr - 1
        if not (0 <= k < g.n) or g.events[k]["kind"] != "attack" or not g.events[k].get("target_code"):
            return False
        if st.get("msg") != "select_card" or st.get("phase") != "battle" or st["seat"] != g.seat_of[g.events[k]["actor"]]:
            return False
        if not all((x.get("spec") or "").startswith("om") for x in st["options"]):
            return False
        return self.option_code(o) != g.events[k]["target_code"]

    def effect_cap(self, o, ptr, seat, before):
        """The log's next "Declared effect of C" line of this player, when this decision offers C's activation and the option
        is not it: the step may not take the log past that line (declining, or doing something else, contradicts it). A line
        typed after the effect's own card changes is passed by the activation itself."""
        g = self.g
        k = g.next_effect[ptr] if ptr < g.n else None
        if k is None or before is None:
            return None
        e = g.events[k]
        if g.seat_of[e["actor"]] != seat:
            return None
        acts = lambda x: ACTS[x["act"]] if x["act"] < len(ACTS) else "none"  # noqa: E731
        offered = any(acts(x) == "activate" and self.option_code(x) == e["code"] for x in before["options"])
        mine = acts(o) == "activate" and self.option_code(o) == e["code"]
        return k if offered and not mine else None

    def bound_judge(self, after, o, ptr, exact_only, seat, before=None):
        """judge, with the log's attacks and life points bound to the path. A step may not take the log past an attack line
        unless it is that attack's declaration (that attacker), which takes the log just past the line; and it may not take the
        log past a life point line unless the engine's life points are then the log's running total there or within the next
        8 lines (a total typed a little late)."""
        g = self.g
        upto = self.effect_cap(o, ptr, seat, before)
        k = g.next_attack[ptr] if ptr < g.n else None
        if k is not None:
            e = g.events[k]
            act = ACTS[o["act"]] if o["act"] < len(ACTS) else "none"
            nxt = g.next_change[ptr]
            # that attacker, a direct attack where the log's is direct and an attack on a monster where it names one
            if act == ("direct" if e.get("target") is None else "attack") and self.attacker_fits(o, e) and g.seat_of[e["actor"]] == seat \
                    and (nxt is None or nxt > k) and (upto is None or upto > k):
                # Just past this attack's line, and not past the next attack's.
                later = g.next_attack[k + 1] if k + 1 < g.n else None
                judged = self.judge(after, k + 1, exact_only, later)
                if judged[0] <= 2:
                    return self.lp_bound(after, o, ptr, judged, exact_only, later, start=k + 1)
            upto = k if upto is None else min(upto, k)
        judged = self.judge(after, ptr, exact_only, upto)
        return self.lp_bound(after, o, ptr, judged, exact_only, upto)

    def lp_bound(self, after, o, ptr, judged, exact_only, upto=None, start=None):
        g = self.g
        if judged[0] > 2 or after.get("status") != "OK" or not after.get("lp"):
            return judged
        j = judged[1]
        passed = [k for k in range(ptr, j) if g.events[k]["kind"] == "lp" and k < self.lp_from]
        if not passed or self.lp_met(after, passed[-1]):
            return judged
        self.lp_blocked = max(self.lp_blocked or -1, passed[0])
        if self.debug:
            self.log(f"        life points {after['lp']} do not meet line {passed[-1]}: log {[g.lp[m] for m in range(passed[-1] + 1, min(g.n, passed[-1] + 9) + 1)][:3]}")
        cap = passed[0] if upto is None else min(upto, passed[0])
        start = ptr if start is None else start
        if cap < start:
            return (3, start, 1, False, False)
        return self.judge(after, start, exact_only, cap)

    def lp_unlogged(self, before, after, ptr, j):
        """A step that changes a player's life points where the log has no life point change of that player, in that
        direction, within 8 lines of where the step takes it (damage or a cost the log never shows), is off the log. The
        totals themselves are checked when the log passes its life point lines (a typed line may sum several hits)."""
        g = self.g
        if after.get("status") != "OK" or not after.get("lp") or after["lp"] == before.get("lp") or ptr >= self.lp_from:
            return False
        nxt = g.next_change[ptr] if g.next_change[ptr] is not None else ptr
        stop = min(g.n, max(j, nxt) + 9, self.lp_from)
        for seat in (0, 1):
            change = after["lp"][seat] - before["lp"][seat]
            if not change:
                continue
            X = g.player_of_seat[seat]
            if not any(g.events[k]["kind"] == "lp" and g.events[k]["actor"] == X and (g.events[k]["change"] > 0) == (change > 0)
                       for k in range(ptr, stop)):
                if self.debug:
                    self.log(f"        life points {before['lp']} -> {after['lp']}: no such change in the log's next lines")
                return True
        return False

    def lp_met(self, st, k):
        """The engine's life points equal the log's running total after its life point line k, or a few lines later."""
        g = self.g
        want = {g.player_of_seat[seat]: st["lp"][seat] for seat in (0, 1)}
        return any(g.lp[m] == want for m in range(k + 1, min(g.n, k + 9) + 1))

    def lp_end_ok(self, st, ptr):
        """The log's life point lines from ptr on are met by the engine's life points (no more lines, or the last total)."""
        g = self.g
        rest = [k for k in range(ptr, g.n) if g.events[k]["kind"] == "lp" and k < self.lp_from]
        if not rest or st.get("status") != "OK":
            return True
        want = {g.player_of_seat[seat]: st["lp"][seat] for seat in (0, 1)}
        return want == g.lp[g.n] or want == g.lp[rest[-1] + 1]

    def evaluate(self, st, h, ptr, unmatched, stall):
        """Every option one step from snapshot h, in the order to try them: [(key, index, seed, judged)], where seed is None,
        a number, or ("search", cards out of place) for a seed search still to run. Also returns the last trial, for reuse."""
        up = self.upcoming(ptr)
        self.ptr_now = ptr
        nxt = self.g.next_change[ptr] if ptr <= self.g.n else None
        # A new action (an idle or battle command) may not leave the log while it is already off it: out-of-order clicks are
        # tolerated inside one action's resolution, not across actions.
        new_action = st["msg"] in ("select_idlecmd", "select_battlecmd")
        exact, shaped, loose, last = [], [], [], None
        self.trials = {}  # option -> None, or its unseeded trial: tier, j, the state it leads to, the log line it answers
        for i, o in enumerate(st["options"]):
            if i:
                self.ok(f"restore {h}")
            res = self.try_option(i, o, None, ptr, before=st)
            last = (i, res)
            if self.debug:
                self.log(f"      try [{i}] {RP.describe(o['row'], self.debug)} -> {res[:5] if res else None}")
            if res is None:
                self.trials[i] = None
                continue
            tier, j, d, same, between, after = res
            hint = self.hint(st, o, up)
            self.trials[i] = {"tier": tier, "j": j, "sig": json.dumps(signature(after)), "hint": hint}
            lp_miss = self.lp_miss(after, j if tier <= 2 else ptr)
            zone_miss = self.zone_miss(after, j if tier <= 2 else ptr)
            # The order: steps that do the log's next changes; a step off the log that does what the log's next lines
            # name for this very card; steps that change nothing; steps that match only by a coincidence; random steps
            # to seed; other steps off the log.
            if tier <= 2:
                group = self.group(ptr, j)
                rank = {0: 0, 1: 2, 2: 3}[group]
                prompt = st["msg"] in ("select_chain", "select_effectyn")
                act = ACTS[o["act"]] if o["act"] < len(ACTS) else "none"
                if group == 1 and hint < 450 and nxt is not None and ptr + hint < nxt and not prompt:
                    # A step that changes no card but answers a line the log has before its next card change (an effect
                    # declared, an attack, a battle position) comes before the steps that go straight to that change.
                    rank = -1
                key = (1 if tier == 2 else 0, rank, lp_miss, tier, j if group == 0 else 0, zone_miss, hint, i)
                if prompt and act == "cancel":
                    # Declining comes first at a chain or yes/no prompt, even when the log has the activation's line: a
                    # log does not say at which of several prompts in a row a card was activated, and the same line may
                    # be answered at the next one. An activation is taken only when declining cannot follow the log.
                    key = (-1, -2, lp_miss, tier, 0, zone_miss, hint, i)
                exact.append((key, i, None, (tier, j, d)))
            else:
                if same and d > 0 and not unmatched:  # a seed changes cards, not phases; and only from a step on the log
                    # Many seeds only for a step whose result has a hand off (cards drawn after a shuffle).
                    shaped.append(((4, d, hint, 0, 0, 0, 0, i), i, ("search", d, 0, self.hands_only(after, j)), (tier, j, d)))
                if between and unmatched + 1 <= self.U and d <= self.NEAR and stall + 1 <= self.STALL and not (new_action and unmatched):
                    loose.append(((0, 1, lp_miss, 3, d, zone_miss, hint, i) if hint <= 8 else (5, lp_miss, d, zone_miss, hint, 0, 0, i), i, None, (tier, j, d)))
        shaped.sort(key=lambda a: a[0])
        loose.sort(key=lambda a: a[0])
        exact = sorted(exact + [a for a in loose if a[0][0] == 0], key=lambda a: a[0])
        loose = [a for a in loose if a[0][0] != 0]
        if self.debug:
            by_id = self.debug
            self.log(f"node ptr {ptr} u{unmatched} s{stall} seat {st['seat']} {st['msg']} t{st['turn']} {st['phase']} next {self.g.events[ptr]['text'] if ptr < self.g.n else '-'}")
            for a in exact + shaped + loose:
                self.log(f"    [{a[1]}] {RP.describe(st['options'][a[1]]['row'], by_id)} key {a[0]} seed {a[2]}")
        return exact + shaped[:2] + loose[:2], last

    def lp_miss(self, st, j):
        """0 when the engine's life points after a step are the log's at its position j or within the next 8 lines (people
        type life points a little late), else 1. Only a tie-break: a log whose life points are wrong misses for every option."""
        if st.get("status") != "OK" or not st.get("lp"):
            return 0
        g = self.g
        want = {g.player_of_seat[seat]: st["lp"][seat] for seat in (0, 1)}
        return 0 if any(g.lp[k] == want for k in range(min(j, g.n), min(g.n, j + 8) + 1)) else 1

    def hands_only(self, st, j):
        key, _ = engine_key(st, self.g.player_of_seat, self.cards)
        want = self.g.keys[min(j, self.g.n)]
        return any(a[0] != b[0] for a, b in zip(key, want))  # a hand is off: cards drawn (perhaps after a shuffle)

    def zone_miss(self, st, j):
        """Cards the engine has in another numbered zone than the log at j (Dueling Book M-k and S-k as sequence k-1)."""
        if st.get("status") != "OK":
            return 0
        g = self.g
        mine = engine_zones(st, g.player_of_seat, self.cards)
        return sum(len(mine[X] - g.zones[min(j, g.n)][k]) for k, X in enumerate("AB"))

    def group(self, ptr, j):
        """0: the step did the log's next card changes; 1: it changed nothing the log shows; 2: its table equals a later one
        of the log only because the log's cards went out and came back in between (a coincidence to try last)."""
        g = self.g
        nxt = g.next_change[ptr] if ptr <= g.n else None
        if nxt is None or j <= nxt:
            return 1
        return 0 if g.path[j] - g.path[ptr] == distance(g.keys[ptr], g.keys[j]) else 2

    def seed_search(self, node, i, d, start=0):
        o = node["st"]["options"][i]
        self.seed_searches += 1
        n, best = start - 1, None
        for n in range(start, next(v for k, v in sorted(self.SEEDS.items()) if d <= k)):
            seed = SEED_FIRST + n
            self.ok(f"restore {node['handle']}")
            self.seed_trials += 1
            res = self.try_option(i, o, seed, node["ptr"], exact_only=True, before=node["st"])
            if res and res[0] <= 2 and (best is None or res[1] > best[1][1]):
                best = (seed, res, n)
                if not self.amid_deck_moves(res[1]):
                    break
                # The match stops amid the log's moves between hand and Deck (a few of the cards drawn after a shuffle
                # happen to be the log's first ones): look on for a seed that does them all.
        if best:
            self.seeds_used += 1
        if self.debug:
            self.log(f"    seed search for [{i}] at ptr {node['ptr']} (d {d}): {f'seed {best[0]} to j {best[1][1]}' if best else 'none'} in {n + 1 - start}")
        return best

    def amid_deck_moves(self, j):
        g = self.g
        if j >= g.n:
            return False
        e = g.events[j]
        return e["kind"] in ("draw", "move") and (e.get("src") or ("",))[0] in ("deck", "hand") and (e.get("dst") or ("",))[0] in ("hand", "top", "deck")

    def rebuild(self, node):
        """A node whose snapshot was dropped: replay the script from the nearest kept snapshot below it."""
        self.rebuilds += 1
        at = self.stack.index(node)
        base = next((n for n in reversed(self.stack[:at]) if n["handle"] is not None), None)
        h, start = (base["handle"], base["script_len"]) if base else (self.root, self.root_len)
        self.ok(f"restore {h}")
        for kind, text in self.script[start:node["script_len"]]:
            if kind in ("top", "seed", "play"):
                self.ok(text)
        node["handle"] = self.snapshot()
        self.keep_handles()

    def keep_handles(self):
        kept = [n for n in self.stack if n["handle"] is not None]
        while len(kept) > self.HANDLES:
            victim = kept.pop(0)
            self.drop(victim["handle"])
            victim["handle"] = None

    def run(self):
        g = self.g
        t0 = time.time()
        head = [f"seed {START_SEED}", "decks " + " ".join(self.script_decks)] + self.order_lines()
        self.script += [("head", line) for line in head]
        self.ok(f"seed {START_SEED}")
        self.ok("decks " + " ".join(self.deck_names))
        for line in head[2:]:
            self.ok(line)
        st = self.state()
        self.root = self.snapshot()
        self.root_len = len(self.script)
        tier, ptr, d, _, _ = self.judge(st, 0)
        if tier > 2:
            self.best = {"ptr": 0, "fail_state": st}
            return self.finish(False, None, 0, "opening", t0)
        unmatched = stall = 0
        status = None
        try:
            while True:
                if ptr > self.best["ptr"]:
                    self.best = {"ptr": ptr, "state": st, "fail_state": st}
                if st["status"] == "OVER" or (ptr >= g.final and unmatched == 0 and not g.ends_by_damage and self.lp_end_ok(st, ptr)
                                              and g.next_attack[min(ptr, g.n)] is None):
                    status = "followed"
                    break
                if ptr >= g.final and unmatched == 0 and self.at_final is None:
                    # The log's last card change is reached but not its last lines (attacks, life points, the duel won by
                    # damage); the search goes on for them, and falls back to this point if the engine will not do them.
                    self.at_final = (list(self.script), list(self.decisions), st, ptr, self.plays)
                    self.at_final_used = list(self.used)
                    self.at_final_steps = list(self.steps)
                if self.at_final and self.plays - self.at_final[4] > self.FINAL_PLAYS:
                    raise Exhausted()
                tops = []
                if unmatched == 0:
                    for line in self.top_lines(st, ptr):
                        out = self.s(line)
                        if out.get("void"):  # the duel is whatever the failure left: nothing more is asked of it
                            raise Void(line)
                        if out.get("ok"):
                            tops.append(line)
                        else:
                            self.top_refusals += 1
                            self.top_refusal_reasons[out.get("refused", "?")[:90]] += 1
                    if tops:
                        st = self.state()
                self.script += [("top", line) for line in tops]
                h = self.snapshot()
                node = {"handle": h, "ptr": ptr, "unmatched": unmatched, "stall": stall, "script_len": len(self.script), "st": st, "decisions_len": len(self.decisions)}
                alts, last = self.evaluate(st, h, ptr, unmatched, stall)
                node["alts"], node["all"], node["trials"], node["tried"] = alts, list(alts), self.trials, []
                if not alts:
                    self.drop(h)
                    if ptr >= self.best.get("fail_ptr", -1):
                        self.best["fail_ptr"], self.best["fail_state"] = ptr, st
                    st, ptr, unmatched, stall = self.backup()
                    continue
                if len(st["options"]) == 1 and len(alts) == 1 and alts[0][2] is None and last[1] is not None:
                    # One option and it keeps to the log: no node to come back to.
                    self.drop(h)
                    tier, j, d, _, _, after = last[1]
                    self.record(st, 0, ptr, j if tier <= 2 else ptr, None, alts, single=True, after=after, node=None, landed=j if tier <= 2 else None)
                    st, ptr, unmatched, stall = (after, j, 0, 0 if j > ptr else stall + 1) if tier <= 2 else (after, ptr, unmatched + 1, stall + 1)
                    continue
                self.stack.append(node)
                self.keep_handles()
                st, ptr, unmatched, stall = self.take(node)
        except Budget:
            status = "budget"
        except Exhausted:
            status = "exhausted"
        except Void as void:
            status = "void"
            self.void_line = str(void)
        if status not in ("followed", "void") and self.at_final:
            self.script, self.decisions, st, ptr, _ = self.at_final
            self.used = self.at_final_used
            self.steps = self.at_final_steps
            self.ended_on_reading = None
            status, self.win_missing = "followed", True
            # The cards are all followed, but not the log's last lines: its attacks, life points or win by damage.
            self.end_unmet = {"from_event": ptr, "lines": [k for k in range(ptr, g.n) if g.events[k]["kind"] in ("attack", "lp")],
                              "duel_won_by_damage": g.ends_by_damage}
        if self.lp_from < 10 ** 9 and status == "followed":
            self.lp_gap = min(self.lp_gap if self.lp_gap is not None else 10 ** 9, self.lp_from)
        return self.finish(status == "followed", st if status == "followed" else None, ptr, status, t0)

    def take(self, node):
        """Plays the node's next alternative from its snapshot; returns the new (state, ptr, unmatched, stall)."""
        while True:
            if not node["alts"]:
                return self.backup()
            key, i, seed, (tier, j, d) = node["alts"].pop(0)
            if node["handle"] is None:
                self.rebuild(node)
            if isinstance(seed, tuple):
                _, spread, start, hands = seed
                found = self.seed_search(node, i, spread if hands else 2, start)
                if not found:
                    continue
                seed, res, n = found
                # Another seed may match too (a draw can match a log table by coincidence): if this one leads nowhere, the
                # search goes on from the next seed before the node's other alternatives.
                # The first match may have stopped short of the log's draws, so a step off in the hands alone gets the most seeds.
                node["alts"].insert(0, (key, i, ("search", 99 if hands else spread, n + 1, hands), (tier, j, d)))
                tier, j, d = res[:3]
                node["seeded"] = True
            self.ok(f"restore {node['handle']}")
            del self.script[node["script_len"]:]
            del self.decisions[node["decisions_len"]:]
            self.used = [u for u in self.used if u[0] < node["script_len"]]
            self.steps = [u for u in self.steps if u[0] < node["script_len"]]
            self.ended_on_reading = None
            o = node["st"]["options"][i]
            res = self.try_option(i, o, seed, node["ptr"], before=node["st"])
            if res is None or res[0] != tier or (tier <= 2 and res[1] != j):
                raise SystemExit(f"option {i} did not repeat its trial: {res and res[:5]} against {(tier, j, d)}")
            after = res[5]
            ptr = node["ptr"]
            self.record(node["st"], i, ptr, j if tier <= 2 else ptr, seed, node["all"], single=False, after=after, node=node, tier=tier,
                        landed=j if tier <= 2 else None)
            node["tried"].append(i)
            if tier <= 2:
                return after, j, 0, 0 if j > ptr else node["stall"] + 1
            return after, ptr, node["unmatched"] + 1, node["stall"] + 1

    def backup(self):
        while self.stack:
            node = self.stack[-1]
            if node["alts"]:
                self.backups += 1
                return self.take(node)
            self.stack.pop()
            if node["handle"] is not None:
                self.drop(node["handle"])
        raise Exhausted()

    def took_reading(self, after, landed):
        """The shortcut readings a step that lands on log position `landed` is inside of: past the first of the reading's two
        events and not past the second, so the engine stands in the place the typed line skipped (the card in the hand,
        the monster on the field; for a Spell used from the hand, the Spell face-up in its zone, since a table with the
        Spell already in the Graveyard matches there too)."""
        g, out = self.g, []
        if landed is None or not g.readings:
            return out
        for r in g.readings:
            if not r["first"] < landed <= r["second"]:
                continue
            if r["kind"] == "spell_from_hand":
                if not after or after.get("status") != "OK":
                    continue
                key, _ = engine_key(after, g.player_of_seat, self.cards)
                if (r["code"], True) not in key["AB".index(r["actor"])][2]:
                    continue
            out.append(r["id"])
        return out

    def activates_reading(self, st, o, ptr):
        """The spell_from_hand reading this option takes: the activation from the hand, by the reading's player in its
        turn, of the Spell whose send is read as a shortcut, with the log not yet past the reading's first event and no
        typed activation of that card between. The step itself may stop at the zone prompt before the card moves, or
        resolve the Spell at once and land past the reading: where it lands does not say it."""
        g = self.g
        if not g.readings or spec_place(o.get("spec"))[:2] != ("", "h") or (ACTS[o["act"]] if o["act"] < len(ACTS) else "none") != "activate":
            return []
        C, X = self.option_code(o), g.player_of_seat[st["seat"]]
        for r in sorted(g.readings, key=lambda r: r["first"]):
            if r["kind"] == "spell_from_hand" and r["actor"] == X and r["code"] == C and r["first"] >= ptr and r["turn"] == st["turn"]:
                typed = any(e["kind"] == "activate" and e.get("code") == C and e["actor"] == X and "shortcut" not in e for e in g.events[ptr:r["first"]])
                return [] if typed else [r["id"]]
        return []

    def mark_inferred(self):
        """After the search and settle_evidence: no decision the log only implies through a line read as a shortcut stays
        established. An action (an idle or battle command and every step up to the next one, or the turn's end) in which
        any step touched such a line (record) is the reading's: its decisions carry shortcut_reading, and those that are
        "result" or "only_follows" become "inferred", evidence_basis keeping the class. So does any decision whose
        evidence_event is an event written out for a reading. A "line" of a typed event stays: the log states it.
        A followed game that left out draws typed at its end (trailing_draws) took them all: the end it was followed to
        is the log's without them, so every step of the turn they were typed in touched the reading. Its decisions carry
        shortcut_reading and their "result" or "only_follows" becomes "inferred"; a "line" stays a line (the typed line
        it answers is the log's own; no option answers a draw, so none is established by one left out) and "none" none."""
        g = self.g
        if not g.shortcuts:
            return
        touched, action, hit, turn = set(), [], False, None
        for index, msg, t, inside in [s[:4] for s in self.steps] + [(None, "select_idlecmd", None, False)]:
            if msg in ("select_idlecmd", "select_battlecmd") or t != turn:
                if hit:
                    touched.update(action)
                action, hit, turn = [], False, t
            action.append(index)
            hit = hit or inside
        if g.trailing and (self.result or {}).get("followed"):
            last = {r["turn"] for r in g.trailing}
            touched.update(s[0] for s in self.steps if s[2] in last)
        for d in self.decisions:
            if d["evidence"] == "none":  # unsettle_picks took back what settle_evidence gave
                d.pop("evidence_basis", None)
            k = d.get("evidence_event")
            written = k is not None and "shortcut" in g.events[k]
            if not (written or d.get("shortcut_reading") or d["script_index"] in touched):
                continue
            d["shortcut_reading"] = True
            if d["evidence"] in ("result", "only_follows") or (d["evidence"] == "line" and written):
                d["evidence_basis"], d["evidence"], d["think_seconds"] = d["evidence"], "inferred", None
                d["evidence_note"] = "implied by a line read as a shortcut; the log does not state this step"

    def record(self, st, i, ptr, j, seed, alts, single, after=None, node=None, tier=None, landed=None):
        if seed is not None:
            self.script.append(("seed", f"seed {seed}"))
        g = self.g
        X = g.player_of_seat[st["seat"]]
        options = st["options"]
        answered = [k for k in range(ptr, min(j, g.n)) if g.events[k]["kind"] != "note"]
        words = "; ".join(f"{k} {g.events[k]['actor']}: {g.events[k]['text']}" for k in answered)  # whole: never cut inside a name
        self.script.append(("comment", f"# {X} {st['msg']}, turn {st['turn']} {st['phase']}" + (f" | log {words}" if words else "")))
        self.script.append(("play", f"play {i} {options[i]['row']}"))
        took = self.took_reading(after, landed)
        if landed is not None:  # a line moved back to its attack: the step that passes it paid that cost in the Damage Step
            took += [r["id"] for r in g.readings if r["kind"] == "hand_effect_in_battle" and ptr <= r["first"] < landed]
        took += [n for n in self.activates_reading(st, options[i], ptr) if n not in took]
        self.used += [(len(self.script) - 1, n) for n in took]
        # The step touches a line read as a shortcut: it enters the place the typed line skipped, starts from it, or takes
        # the log past an event written out for it (also when it does what the line says as typed: the decision is then
        # established by no line of the log as it stands in the events).
        inside = bool(took) or bool(self.took_reading(st, ptr)) or any("shortcut" in g.events[k] for k in range(ptr, min(j, g.n)))
        self.steps.append((len(self.script) - 1, st["msg"], st["turn"], inside, ptr, j))
        if after is not None and after.get("status") == "OVER":
            info = self.ended_in_battle_info(st, options[i], after, ptr)
            self.ended_on_reading = dict(info, script_index=len(self.script) - 1) if info else None
        if single or len(options) < 2:
            return
        evidence, line = self.evidence(node, i, ptr, j, tier, after)
        think = None
        if evidence == "line":
            # From the player's previous line to the line this choice answers.
            prev = next((g.events[k]["t"] for k in range(line - 1, -1, -1) if g.events[k]["actor"] == X and g.events[k]["kind"] != "note"), None)
            think = g.events[line]["t"] - prev if prev is not None else None
        exact = {a[1] for a in alts if a[3][0] <= 2}
        codes = [self.option_code(o) for o in options]
        acts = [ACTS[o["act"]] if o["act"] < len(ACTS) else "none" for o in options]
        self.decisions.append({"script_index": len(self.script) - 1, "seat": st["seat"], "player": X, "turn": st["turn"], "phase": st["phase"], "msg": st["msg"],
                               "options": [o["row"] for o in options], "chosen": i, "events": answered, "evidence": evidence, "evidence_event": line,
                               "think_seconds": think, "list_assumed": bool(g.lists[X]["assumed"]), "forced_by_log": exact == {i},
                               "options_matching_log": sorted(exact), "involves_unknown_card": any(c and not self.cards.known_code(c) for c in codes),
                               "seed": seed, "shortcut_reading": inside,
                               "table_before": st["table_hash"], "before_signature": signature(st),
                               "after_signature": signature(after) if after else None,
                               "_code": codes[i], "_codes": codes, "_places": [spec_place(o.get("spec")) for o in options], "_acts": [a if not (o["phase"] or o["finish"]) else "none" for a, o in zip(acts, options)]})

    def evidence(self, node, i, ptr, j, tier, after):
        """Whether the log establishes the option taken, and how: ("line", event) when it answers a log line of its own (its
        card's Summon, Set, activation, declared effect, attack, the phase it enters, the card picked) at or before the log's
        next card change, and no other option with another result answers that line; ("result", None) when its step stays on
        the log and no option with another result does; ("only_follows", None) when every option with another result was
        tried by the search and could not follow the log, or could not stay on it at all; else ("none", None): several
        options with other results fit, and the choice is the matcher's."""
        if node is None or tier is None:
            return "none", None
        place = node["st"]["msg"] in ("select_place", "select_disfield")  # zones compare as multisets: only a line states one
        g, trials = self.g, node["trials"]
        mine = json.dumps(signature(after)) if after else None
        opts = node["st"]["options"]
        # Another copy of the same card in the same place doing the same thing is the same choice.
        other = {k: t for k, t in trials.items() if k != i and not same_choice(opts[k], opts[i]) and (t is None or t["sig"] != mine)}
        nxt = g.next_change[ptr] if ptr <= g.n else None

        def line_of(t):
            if t is None or t["tier"] > 2 or t["hint"] >= 450:
                return None
            k = ptr + t["hint"]
            if k >= g.n:
                return None
            ok = k < max(t["j"], ptr) or (nxt is not None and k <= nxt) or (nxt is None and k < g.n)
            return k if ok else None

        mine_t = dict(trials.get(i) or {}, tier=min(tier, 2), j=j)
        k = line_of(mine_t) if trials.get(i) else None
        if tier > 2 and k is not None and (nxt is None or k > nxt):
            k = None  # a step off the log answers a line only before the log's next card change
        # A line read as a shortcut (read_shortcuts) is the matcher's reading of what was typed, not a line of the log: it
        # establishes a choice by its result or by what follows, never as a line of its own.
        if k is not None and "shortcut" not in g.events[k] and not any(line_of(t) == k for t in other.values()):
            return "line", k
        if tier > 2 or place:
            return "none", None
        if not any(t is not None and t["tier"] <= 2 for t in other.values()):
            return "result", None
        offered = {a[1] for a in node["all"]}
        if all(t is None or kk in node["tried"] or (t["tier"] > 2 and kk not in offered) for kk, t in other.items()):
            return "only_follows", None
        return "none", None

    PICKS = ("select_card", "select_tribute", "select_unselect_card", "select_sum")

    def action_events(self, n):
        """The log events of decision n's action: from the first event after those earlier decisions answered to the last
        one answered before the next idle or battle command (or the turn's end), single-option steps included."""
        ds = self.decisions
        start = max((e for d in ds[:n] for e in d["events"]), default=-1) + 1
        end = start - 1
        for m in range(n, len(ds)):
            if m > n and (ds[m]["msg"] in ("select_idlecmd", "select_battlecmd") or ds[m]["turn"] != ds[n]["turn"]):
                break
            end = max([end] + ds[m]["events"])
        return [k for k in range(start, end + 1) if self.g.events[k]["kind"] != "note"]

    def unsettle_picks(self):
        """Picks of several cards in a row (two Tributes, two cards to add, Fusion Materials): the log names them all as one
        action and does not say which was picked first, so no pick of such a run is established: a run of pick prompts of
        one player, or a pick whose action (the events consumed up to the next idle or battle command) moves another of
        the decision's cards too (or names it as an attack's target)."""
        ds, g = self.decisions, self.g
        for n, d in enumerate(ds):
            if d["msg"] not in self.PICKS or d["evidence"] == "none" or not d.get("_codes"):
                continue
            i, codes = d["chosen"], d["_codes"]
            others = {c for k, c in enumerate(codes) if c and c != codes[i]}
            chunk = self.action_events(n)
            # Only a line that moves one of those cards counts: the card whose effect asks for the pick is named by its
            # own Summon and declaration in the same action, which says nothing of the pick.
            if any((g.events[k]["kind"] in ("move", "random", "mill") and g.events[k].get("code") in others) or g.events[k].get("target_code") in others
                   for k in chunk):
                d["evidence"], d["evidence_event"], d["think_seconds"] = "none", None, None
                d["evidence_note"] = "another of its cards is named in the same action"
        n = 0
        while n < len(ds):
            m = n
            while m + 1 < len(ds) and ds[n]["msg"] in self.PICKS and (ds[m + 1]["msg"], ds[m + 1]["seat"], ds[m + 1]["turn"], ds[m + 1]["phase"]) == \
                    (ds[n]["msg"], ds[n]["seat"], ds[n]["turn"], ds[n]["phase"]) and \
                    len(set(ds[m + 1]["options"]) & set(ds[m]["options"])) * 2 >= len(ds[m + 1]["options"]):
                m += 1
            if m > n:
                for d in ds[n:m + 1]:
                    if d["evidence"] != "none":
                        d["evidence"], d["evidence_event"], d["think_seconds"] = "none", None, None
                        d["evidence_note"] = "one of several picks in a row"
            n = m + 1

    def settle_evidence(self):
        """After the search, on the path it found: a decision still without evidence is established by its result
        ("result", event) when the option names a card and, in the events its action consumed (this decision's and those up
        to the next idle or battle command, in the same turn), the first line naming any of the decision's cards names that
        card, as the option's kind of line (a Summon for a Summon, a Set for a Set, no Summon from the hand for an
        activation), and no other option with another row names it. A tribute or a cost logged before a Summon is no line
        of an option's card, so the Summon's own line decides. Declining names no card and is never settled this way.
        An event written out for a line read as a shortcut (read_shortcuts) establishes nothing: when it is that first
        line, the decision is "inferred" (evidence_basis "result"), what the reading implies."""
        g, ds = self.g, self.decisions
        for n, d in enumerate(ds):
            if d["evidence"] != "none" or d.get("_code") is None:
                continue
            i, codes, rows = d["chosen"], d["_codes"], d["options"]
            C = codes[i]
            if not C or d["_acts"][i] == "cancel":
                continue
            same_code = [k for k in range(len(rows)) if k != i and codes[k] == C and (rows[k][2:] != rows[i][2:] or d["_places"][k] != d["_places"][i])]
            others = {codes[k] for k in range(len(rows)) if codes[k] and codes[k] != C}
            chunk = self.action_events(n)
            first = next((k for k in sorted(set(chunk)) if g.events[k].get("code") in others | {C} or g.events[k].get("target_code") in others | {C}), None)
            if first is None:
                continue
            e = g.events[first]
            if e.get("code") != C and e.get("target_code") != C:
                continue
            def fits(act):
                if act == "none":  # a card picked: any line naming it, by anyone
                    return True
                if e.get("code") != C or e["actor"] != d["player"]:
                    return False
                summon = e["kind"] == "summon"
                return {"summon": summon and e.get("how") == "normal", "mset": summon and e.get("how") == "set",
                        "set": summon and e.get("how") == "set", "spsummon": summon and e.get("how") == "special",
                        "repo": e["kind"] == "position" or (summon and e.get("how") == "flip"),
                        "activate": e["kind"] in ("activate", "effect", "move") or (summon and e.get("how") == "special"),
                        "attack": e["kind"] == "attack" and e.get("target") is not None,
                        "direct": e["kind"] == "attack" and e.get("target") is None}.get(act, False)
            # The line must be the option's kind, and no other option of the same card (another effect, another kind) fits it.
            if not fits(d["_acts"][i]) or any(fits(d["_acts"][k]) for k in same_code):
                continue
            if "shortcut" in e:
                d["evidence"], d["evidence_basis"], d["evidence_event"], d["shortcut_reading"] = "inferred", "result", first, True
                d["evidence_note"] = "implied by a line read as a shortcut; the log does not state this step"
                continue
            d["evidence"], d["evidence_event"] = "result", first

    def finish(self, followed, st, ptr, status, t0):
        self.result = {"followed": followed, "status": status, "ptr": ptr, "seconds": round(time.time() - t0, 1), "final_state": st}
        return self.result


# ---------------------------------------------------------------------------------------------------------------- outputs
def spec_place(spec):
    """An option's place without its index: ("o" or "", the zone letter or "deck", Xyz Material or not)."""
    m = re.fullmatch(r"(o?)([hmsgrx]?)(\d+)([a-z]?)", spec or "")
    return (m[1], m[2] or "deck", bool(m[4])) if m else (spec or "",)


def same_choice(a, b):
    """Two options of one decision are one choice: rows equal but for the card's slot, in the same place (controller and
    location: two copies in the hand, two in the Deck; never one in the hand and one in the Deck)."""
    return a["row"][2:] == b["row"][2:] and spec_place(a.get("spec")) == spec_place(b.get("spec"))


def describe_option(o, by_id):
    return RP.describe(o["row"], by_id) if o.get("row") else ""


def classify_failure(m, game):
    """Why the search could not go past the furthest log position it reached: the next card change there, and what the
    engine offered at the decision it stood at."""
    g, cards = game, game.cards
    ptr = m.best.get("ptr", 0)
    st = m.best.get("fail_state") or m.best.get("state")
    k = g.next_change[ptr] if ptr <= g.n else None
    out = {"event_index": k, "turn": g.turn[ptr] if ptr <= g.n else None}
    if k is not None:
        e = g.events[k]
        out["event"] = f"{e['actor']}: {e['text']}"
        out["event_kind"] = e["kind"]
    if st and st.get("status") == "OK":
        by_id = P.names_by_id()
        out["engine_decision"] = {"seat": st["seat"], "player": g.player_of_seat[st["seat"]], "msg": st["msg"], "turn": st["turn"], "phase": st["phase"],
                                  "options": [describe_option(o, by_id) for o in st["options"]][:40]}
        codes = {m.option_code(o) for o in st["options"]}
        if k is not None and g.events[k].get("code"):
            out["card_offered"] = g.events[k]["code"] in codes
    if m.result["status"] == "void":
        out["class"] = "serve voided the duel (an engine failure)"
    elif m.result["status"] == "budget":
        out["class"] = "search budget exhausted"
    elif k is not None and g.events[k]["kind"] in ("random", "die") or (k is not None and any(e["kind"] in ("random", "die") for e in g.events[k:k + 3])):
        out["class"] = "no seed found within the budget (a random step)"
    elif k is not None and g.events[k]["kind"] in ("summon", "activate", "effect", "attack", "position"):
        out["class"] = "the engine does not offer what the player did" if not out.get("card_offered") else "the engine offers the card but its result is not the log's"
    else:
        out["class"] = "the engine's table leaves the log's (a card the engine handles differently, a table error, or a missing line)"
    return out


def engine_end(m, g, final, ended):
    """The report's duel_ended_by_the_engine and duel_end_by_the_engine (see write_outputs)."""
    if not m.result["followed"]:
        return {"duel_ended_by_the_engine": None, "duel_end_by_the_engine": None}
    over = (final or {}).get("status") == "OVER" and not g.ends_by_damage and not ended
    won = (final or {}).get("winner")
    return {"duel_ended_by_the_engine": over,
            "duel_end_by_the_engine": {"winner": g.player_of_seat.get(won), "gives_up_in_the_log": g.gave_up} if over else None}


def readings_taken(m, game):
    """The lines read as shortcuts that the path took, in the order taken; a followed game took every draw it left out at
    the end (trailing_draws)."""
    taken = []
    for _, n in sorted(m.used):
        if n not in taken:
            taken.append(n)
    readings = [r for n in taken for r in game.readings if r["id"] == n]
    if m.result["followed"]:
        readings += game.trailing
    return readings


def write_outputs(m, game, out_dir, stem, lists, extra_report):
    out_dir = Path(out_dir)
    lines, line_of = [], {}
    head = [f"# Matched from a Dueling Book log by match_log.py: game {game.number}, seat 0 = {game.first}, seat 1 = {game.second}.",
            "# Every `play` answers the log events quoted above it (index: actor: words). Deck order and seeds are the only privileged inputs."]
    if m.result["followed"] and m.end_unmet is not None:
        head.append(f"# NOT CLEAN: followed to the log's last card change; its last {len(m.end_unmet['lines'])} lines from event "
                    f"{m.end_unmet['from_event']} (attacks, life points" + (", the win by damage" if m.end_unmet["duel_won_by_damage"] else "") + ") not met.")
    if m.result["followed"] and m.lp_gap is not None:
        e = game.events[m.lp_gap] if m.lp_gap < game.n else None
        head.append(f"# NOT CLEAN: life points in the log cannot be met from event {m.lp_gap}" + (f" ({e['actor']}: {e['text']})" if e else "") +
                    "; positions after it have other life points than the game played.")
    readings = readings_taken(m, game)
    if game.shortcuts:
        head.append(f"# The log as typed was not followed. Searched again with people's shortcuts written out (match_log.read_shortcuts): "
                    f"{len(readings)} line(s) taken so; they are marked [reading of: ...] and listed in the report.")
    # The duel ended on a reading: the script's last play is the step ended_in_battle_info let through.
    plays = [n for n, (kind, _) in enumerate(m.script) if kind == "play"]
    ended = m.ended_on_reading if m.result["followed"] and m.ended_on_reading and plays and m.ended_on_reading["script_index"] == plays[-1] else None
    if ended:
        head.append(f"# The duel ends on a reading: the last play pays the cost of {ended['line']} and its damage ends the duel; the log shows "
                    + (f"{ended['damage_the_log_types']} damage" if ended["damage_the_log_types"] is not None else "no damage") + " and then its player gives up.")
    lines += head
    for n, (kind, text) in enumerate(m.script):
        lines.append(text)
        line_of[n] = len(lines)
    (out_dir / f"{stem}.script").write_text("\n".join(lines) + "\n")
    by_id = P.names_by_id()
    if m.result["followed"]:
        m.settle_evidence()
        m.unsettle_picks()
    # A step a shortcut reading implies (the monster put in the hand and Summoned from it, the Spell activated, the monster
    # Special Summoned and then sent, Kalut's effect) is not what the log states: unless a typed line of its own
    # establishes it ("line"), it is "inferred", with the class it would have had as evidence_basis.
    m.mark_inferred()
    with open(out_dir / f"{stem}.decisions.jsonl", "w") as f:
        for d in m.decisions:
            row = {x: v for x, v in d.items() if not x.startswith("_")}
            row["line"] = line_of[row.pop("script_index")]
            row["options"] = [{"row": r, "words": RP.describe(r, by_id)} for r in row["options"]]
            f.write(json.dumps(row) + "\n")
    # The game's events as matched (the indexes the script's comments and the decisions use), for readers such as review.py.
    with open(out_dir / f"{stem}.events.jsonl", "w") as f:
        for k, e in enumerate(game.events):
            f.write(json.dumps({"index": k, **{x: e[x] for x in EVENT_FIELDS if x in e}}) + "\n")
    g = game
    final = m.result["final_state"]
    turns_followed = (final["turn"] if final and final.get("status") == "OK" else g.turn[min(m.result["ptr"], g.n)]) if m.result["followed"] else g.turn[min(m.best.get("ptr", 0), g.n)]
    lp_log = g.lp[g.n]
    if not m.result["followed"]:
        outcome = "not followed"
    elif m.end_unmet is not None:
        outcome = f"followed to the last card change; the log's last {len(m.end_unmet['lines'])} lines not met"
    elif m.lp_gap is not None:
        outcome = "followed with a life-point gap"
    else:
        outcome = CLEAN
    gap = None
    if m.result["followed"] and m.lp_gap is not None:
        e = g.events[m.lp_gap] if m.lp_gap < g.n else None
        gap = {"event": m.lp_gap, "line": f"{e['actor']}: {e['text']}" if e else None, "turn": g.turn[min(m.lp_gap, g.n)],
               "note": f"life points in the log cannot be met from event {m.lp_gap}"}
    report = {
        "game": g.number, "first": g.first, "outcome": outcome, "life_point_gap": gap, "end_unmet": m.end_unmet,
        "evidence": dict(Counter(d["evidence"] for d in m.decisions)),
        "followed_to_end": m.result["followed"], "status": m.result["status"],
        "turns_in_log": g.turns(), "turns_followed": turns_followed, "events": g.n, "log_position_reached": m.result["ptr"] if m.result["followed"] else m.best.get("ptr"),
        "decisions_recovered": len(m.decisions), "plays_in_script": sum(1 for k, _ in m.script if k == "play"),
        "engine_steps": m.plays, "seed_searches": m.seed_searches, "seed_trials": m.seed_trials, "seeds_needed": sum(1 for kind, _ in m.script if kind == "seed"), "seeds_found": m.seeds_used, "top_refusals": m.top_refusals,
        "top_refusal_reasons": dict(m.top_refusal_reasons), "backups": m.backups, "rebuilds": m.rebuilds, "seconds": m.result["seconds"],
        "lists": {X: {"seat": g.seat_of[X], "assumed": lists[X]["assumed"], "added": [game.cards.label(c) for c in lists[X]["added"]],
                      "removed": [game.cards.label(c) for c in lists[X]["removed"]]} for X in "AB"},
        "late_battle_lines_moved": g.late_battle_lines,
        "tracker_anomalies": len(g.anomalies), "tracker_anomaly_examples": [f"{j}: {why}" for j, why in g.anomalies[:12]],
        "unresolved_names": sorted(set(g.unresolved)),
        "life_points": {"log_at_end": lp_log, "engine": (final or {}).get("lp")} if m.result["followed"] else None,
        "life_point_lines_blocking": m.lp_blocked,
        "log_ends_by_damage": g.ends_by_damage,
        "duel_end_reproduced": (final or {}).get("status") == "OVER" if m.result["followed"] else None,
        # True: the engine's last step both paid the cost of a line read as a shortcut (Kalut) and ended the duel, where
        # the log shows the attack's own damage, or none, and then its player gives up (duel_end_on_reading: the facts).
        "duel_ended_on_reading": bool(ended) if m.result["followed"] else None,
        "duel_end_on_reading": {x: v for x, v in ended.items() if x != "script_index"} if ended else None,
        # True: the engine's own step ended the duel (damage, most often) where the log does not end by damage: its player
        # gives up (the engine's winner is then the other, Matcher.judge) or it just stops. The log types no such end, so
        # the duel's last step is the engine's word (duel_end_by_the_engine: who won, who gave up in the log).
        **engine_end(m, g, final, ended),
        "zone_numbering": "M-k and S-k taken as engine sequence k-1 for placement prompts; tables compared with zones as multisets",
        # Lines of the log read as people's shortcuts (only in a second search, after the log as typed was not followed):
        # how many of each kind the log has, and the ones the path found took (None: the log was searched as typed only).
        "shortcut_readings": {"lines_offered": g.shortcut_lines, "taken": len(readings), "taken_by_kind": dict(Counter(r["kind"] for r in readings)),
                              "lines": [{"event": r["first"], "turn": r["turn"], "kind": r["kind"], "line": f"{r['actor']}: {r['line']}"} for r in readings]}
        if g.shortcuts else None,
        **extra_report,
    }
    if m.void_line:
        report["void"] = m.void_line
    if not m.result["followed"]:
        report["failure"] = classify_failure(m, game)
    (out_dir / f"{stem}.report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


def refuse_tracked(path, why="it would hold lines of a private log"):
    """Refuse a place git would commit from: the repository that contains the path (whichever it is, not only this
    worktree's) must ignore it, as build/ is ignored."""
    path = Path(path).resolve()
    here = path
    while not here.exists():
        here = here.parent
    if not here.is_dir():
        here = here.parent
    top = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode != 0:
        return  # in no repository
    if subprocess.run(["git", "-C", top.stdout.strip(), "check-ignore", "-q", str(path)]).returncode != 0:
        raise SystemExit(f"{path} is a place git would commit from ({top.stdout.strip()}): refused, {why}")


def prepare_lists(out_dir, stem, game, lists):
    """The per-game .ydk files beside the script and the registry they run on."""
    out_dir = Path(out_dir)
    names = []
    for seat in (0, 1):
        X = game.player_of_seat[seat]
        path = out_dir / f"{stem}-seat{seat}.ydk"
        decks.write_ydk(path, {"main": lists[X]["main"], "extra": lists[X]["extra"], "side": []})
        names.append(path.name)
    stub = out_dir / f"{stem}.lists.txt"
    stub.write_text("decks " + " ".join(names) + "\n")
    _, copy, reg = P.prepare(stub)
    registry_names = P.words(copy.read_text().splitlines()[0])[1:]
    stub.unlink()
    return names, registry_names, reg


def match_game(folder, number, out_dir=None, check=False, log=print, events=None, lists=None, budget=None, debug=False):
    folder = Path(folder)
    out_dir = Path(out_dir or folder)
    refuse_tracked(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cards = CARDS()
    if events is None:
        events, unread = L.read((folder / "log.txt").read_text())
    if lists is None:
        lists = game_lists(folder, number, events, cards)
    game = Game(events, number, lists, cards)
    stem = f"game{number}"
    names, registry_names, reg = prepare_lists(out_dir, stem, game, lists)
    m, extra = search_game(game, reg, registry_names, names, budget, log, debug)
    game = m.g  # the events as searched: a retry may have moved late battle lines
    report = write_outputs(m, game, out_dir, stem, lists, extra)
    if check and m.result["followed"]:
        original, copy, reg2 = P.prepare(out_dir / f"{stem}.script")
        shown = P.run("show", original, copy, reg2, P.NO_NETS, nice=True)
        report["replay_check"] = {"status": shown["status"], "state_hash": shown["state_hash"], "table_hash": shown.get("table_hash"),
                                  "turn": (shown.get("board") or {}).get("turn"), "equal_to_matcher": shown.get("table_hash") == (m.result["final_state"] or {}).get("table_hash")}
        (out_dir / f"{stem}.report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report, m, game


def log_reached(m):
    """How many lines of the log as typed the search got past (a line read as a shortcut counts once, when both of its
    events are passed), for comparing a search of the log as typed with one of the log with shortcuts written out."""
    g = m.g
    ptr = m.result["ptr"] if m.result["followed"] else m.best.get("ptr", 0)
    return sum(1 for e in g.events[:ptr] if e.get("shortcut", {}).get("part", 2) == 2)


def search_game(game, reg, registry_names, names, budget=None, log=print, debug=False):
    """The search of the log as typed (search_as_typed); when that is not followed and the log has lines people type as
    shortcuts (read_shortcuts), one more search of the log with those lines written out. The second is taken when it
    follows the log, or gets further into it; the report says which lines were read so (shortcut_readings) and what the
    first search reached. A game followed as typed is never searched twice, so its script does not depend on this."""
    m, extra = search_as_typed(game, reg, registry_names, names, budget, log, debug)
    if m.result["followed"] or game.shortcuts:
        return m, extra
    wider = Game(*game.source, shortcuts=True)
    if not wider.shortcut_lines:
        return m, extra
    m2, extra2 = search_as_typed(wider, reg, registry_names, names, budget, log, debug)
    typed = {"status": m.result["status"], "log_lines_reached": log_reached(m), "engine_steps": m.plays}
    if m2.result["followed"] or log_reached(m2) > log_reached(m):
        m2.plays += m.plays
        extra2["search_as_typed"] = typed
        return m2, extra2
    extra["shortcut_search"] = {"followed": False, "status": m2.result["status"], "log_lines_reached": log_reached(m2), "engine_steps": m2.plays,
                                "lines_offered": m2.g.shortcut_lines}
    m.plays += m2.plays
    return m, extra


def search_as_typed(game, reg, registry_names, names, budget=None, log=print, debug=False):
    """The search, and a second one when the log's life points stopped the first: (matcher, report extras)."""
    def attempt(lp_from=None):
        with P.Serve(reg) as serve:
            m = Matcher(game, serve, registry_names, names, log=log)
            if budget:
                m.MAX_PLAYS = budget
            if debug:
                m.debug = P.names_by_id()
            if lp_from is not None:
                m.lp_from = lp_from
            m.run()
        return m

    m = attempt()
    extra = {}
    if not m.result["followed"] and m.lp_blocked is not None:
        # The log's own life point totals may be wrong (typed by hand). A second search binds them only before the line that
        # stopped the first; if it follows the log, the game is followed with a life-point gap from that line, never clean.
        second = attempt(m.lp_blocked)
        extra["first_search"] = {"status": m.result["status"], "log_position_reached": m.best.get("ptr"), "engine_steps": m.plays,
                                 "life_point_line_blocking": m.lp_blocked}
        if second.result["followed"]:
            second.plays += m.plays
            m = second
    near = m.best.get("ptr", 0)
    if not m.result["followed"] and not game.late_battle_lines and Game.battle_lines_in_order(game.raw_events, near)[1]:
        # A battle's line typed after the next attack is declared, where the search stopped: one more search, with that
        # battle's lines moved back (see Game.battle_lines_in_order). The report counts the lines moved.
        game = Game(*game.source, reorder=near, shortcuts=game.shortcuts)
        third, more = search_as_typed(game, reg, registry_names, names, budget, log, debug)
        extra.setdefault("first_search", {"status": m.result["status"], "log_position_reached": m.best.get("ptr"),
                                          "engine_steps": m.plays, "life_point_line_blocking": m.lp_blocked})
        extra["late_battle_lines_search"] = {"followed": third.result["followed"], **more}
        if third.result["followed"]:
            third.plays += m.plays
            m = third
    return m, extra


_CARDS = None


def CARDS():
    global _CARDS
    if _CARDS is None:
        _CARDS = Cards()
    return _CARDS


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("match", type=Path)
    parser.add_argument("--game", type=int, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", action="store_true", help="replay the script through position.py show")
    parser.add_argument("--budget", type=int, help="engine steps at most")
    parser.add_argument("--debug", action="store_true", help="print every decision's ordered options")
    args = parser.parse_args()
    report, _, _ = match_game(args.match, args.game, args.out, args.check, budget=args.budget, debug=args.debug)
    summary = {k: report[k] for k in ("game", "followed_to_end", "status", "turns_in_log", "turns_followed", "decisions_recovered", "seeds_needed", "engine_steps", "seconds")}
    if "failure" in report:
        summary["failure"] = report["failure"]
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
