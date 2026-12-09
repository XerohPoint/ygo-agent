#!/usr/bin/env python3
"""The matcher's self-test on our own games: does match_log.py recover a duel from a log of it?

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/test_match_log.py [--games 240] [--workers 4] [--cap 160]
        [--drop-declared 0.3] [--shortcuts]
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/test_match_log.py --unit

Real logs are private and stay out of the repository, so the logs here are rendered from duels our own engine plays.
Each game: a duel over two of the 21 training lists, a start order shuffled by a seeded generator and seeded random legal
options, played through `edison_position serve` for at most --cap decisions and cut after the last step that moved a card
(or played to its end). Its state changes between decisions are written as a Dueling Book log in the dialect duel_log.py
reads (A is seat 0): opening draws, draws and mills with card names, Normal/Special/Flip Summons and Sets, Spells and Traps
activated, effects declared, cards sent, banished, returned and added, attacks, battle positions, Tokens, phases, "Ended
turn" and life point changes. The matcher then reads that log with the two lists, under its own seed, and must:

  - follow the log to its end, and its script, replayed by `show` in a process of its own, must end in the original duel's
    state (table_hash: every zone with its numbered place and battle position, the Graveyard, banished and Extra Deck
    piles in order, life points, turn, phase and the kind of decision pending; the Decks' contents but not their order,
    and the hands as multisets, which no log can fix). Where it does not, the result names the difference: cards, life
    points, or only the order of a pile (which of two like cards left a Graveyard, which a log line does not say);
  - recover the original's decisions: at each decision with more than one option where both duels stand in the same
    state, the same option index, or another option whose result is the same state and the same next decision.

Each game is put in one of the matcher's classes: followed with life points equal throughout (clean), followed with a
life-point gap (from the event named), followed to the last card change with the log's last lines not met, not followed
(the event reached and the cause); and, for the followed ones, whether the script ends in the original's exact state.

Pass or fail (exit 1 on fail):
  - a clean game's script must end in the original's cards (zones as multisets), life points and battle positions;
  - among aligned decisions whose evidence (match_log.py) is not "none", at least 99.5% must be the original's option or
    an equivalent (one that leads to the same state, or another copy of the same card in the same place); the summary
    gives the exact share and every exception;
  - the clean games must not fall below CLEAN_FLOOR, set from this round's run (per --drop-declared rate).
--drop-declared leaves out that share of "Declared effect of" lines (a seeded draw per line, from the original's seed),
as people often do; its output goes to tests/match-dropN/.

Within one step, a card action whose step also left the phase (the engine passed the single-option prompts after it) is
written before the phase lines, as a person logs it; a phase option's step enters the phase first.

What the rendering does not exercise: a person's clicks out of the engine's order (costs after effects, a spell left on the
table, a trap logged after "Ended turn"), misclicks and corrections, phases stepped back and forth, life points typed late
or wrong, Tokens and stats changed by hand, lines a person leaves out (it renders every card movement and every phase),
"Shuffled deck" lines, and Dueling Book's own zone numbering (zones are written as the engine numbers them). It writes a
Spell that resolves within one step as sent from the hand to the Graveyard, cards drawn after a shuffle in the same step
as "Added ... from Deck" and the cards shuffled in as returned to the top, the step that ends a duel by damage as the
loser's life points going to 0 (without that step's card moves), and an attack on the only monster there as an attack on
it. Within one engine step its lines come in a fixed order, which may differ from the engine's internal order; that much
reordering is exercised.

--shortcuts tests the matcher's second search (match_log.read_shortcuts). The originals are steered a little toward the
plays people shortcut (a monster a search adds is Normal Summoned at once; a monster Special Summoned from the Deck is
used for the next activation), by a seeded stream of its own, and the rendered log is then rewritten as people type it:
"Added C from Deck to hand" and C's Normal Summon right after become "Special Summoned C from Deck to M-k (ATK)"; a Spell
activated from the hand and sent to the Graveyard before its player's next action becomes "Sent C from hand to GY"; a
monster Special Summoned from the Deck and sent from its zone with no card change between becomes "Sent C from Deck to
GY". The same pass-or-fail rules hold (a clean game ends in the original's cards; established decisions are the
original's), with no floor on the clean games (the steered sample is its own), and one more: no decision may be
established as a "line" by a line the matcher read as a shortcut. Output goes to tests/match-shortcuts/. --unit checks
read_shortcuts and the tables it gives on a small written log, without the engine.

Output under /home/mada/ygo-agent/build/edison-position/tests/match/. Seeds: originals 98060000 on (start and play),
the matcher's own 98000000 and its seed search 98000001 on.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import duel_log as L  # noqa: E402
import match_log as M  # noqa: E402
import position as P  # noqa: E402

RP_words = P.RP.describe
# Set from this round's runs (Dec 8): 184 of 240 clean with every line, 184 with 30% of "Declared effect" lines left out;
# the floor leaves a little room for the search's budget on a slower machine.
CLEAN_FLOOR = {0.0: 180, 0.3: 180}
SHARE_FLOOR = 0.995

OUT = P.OUT / "tests" / "match"
SEED = 98060000
PHASE_LINE = {"standby": "Entered Standby Phase", "main1": "Entered Main Phase 1", "battle": "Entered Battle Phase", "main2": "Entered Main Phase 2",
              "end": "Entered End Phase"}


# ---------------------------------------------------------------------------------------------------------------- original
def play_original(serve, deck0, deck1, seed, cap, lists, habits=False):
    """A seeded random duel through serve: [(state before, option, state after)], cut after the last step that moved a card.
    With habits, a stream of its own steers some choices toward the plays people shortcut in their logs: a monster a pick
    has just added from the Deck is Normal Summoned at once when offered (4 times in 5); a monster just Special Summoned
    from the Deck is followed by an activation (3 times in 5) and picked for it when the next prompt offers it."""
    rng = random.Random(seed)
    steer = random.Random(seed * 7919 + 13)
    added, summoned = {}, {}  # per seat: card ids just added to the hand by a pick; just Special Summoned from the Deck
    serve(f"seed {seed}")
    serve(f"decks {deck0} {deck1}")
    for seat, name in enumerate((deck0, deck1)):
        order = list(lists[name]["main"])
        rng.shuffle(order)
        serve(f"order {seat} " + " ".join(map(str, order)))
    st = serve("state")
    steps = []
    while st["status"] == "OK" and len(steps) < cap:
        i, seat = None, st["seat"]
        if habits:
            acts = [M.ACTS[o["act"]] if o["act"] < len(M.ACTS) else "none" for o in st["options"]]
            if st["msg"] == "select_idlecmd":
                fresh = [k for k, o in enumerate(st["options"]) if acts[k] == "summon" and o["card"] in added.get(seat, ())]
                used = [k for k, o in enumerate(st["options"]) if acts[k] == "activate"]
                if fresh and steer.random() < 0.8:
                    i = steer.choice(fresh)
                elif summoned.get(seat) and used and steer.random() < 0.6:
                    i = steer.choice(used)
                else:
                    summoned.pop(seat, None)
                added.pop(seat, None)
            elif st["msg"] in ("select_card", "select_tribute") and summoned.get(seat):
                fresh = [k for k, o in enumerate(st["options"]) if o["card"] in summoned[seat]]
                if fresh:
                    i = steer.choice(fresh)
        if i is None:
            i = rng.randrange(len(st["options"]))
        out = serve(f"play {i} {st['options'][i]['row']}")
        if not out.get("ok"):
            raise SystemExit(f"original refused its own play: {out}")
        after = serve("state")
        steps.append((st, i, after))
        if habits and after["status"] == "OK":
            if after["turn"] != st["turn"]:
                added, summoned = {}, {}
            else:
                was = {c[0]: c for c in st["cards"]}
                for c in after["cards"]:
                    b = was.get(c[0])
                    if b is None or b[3] != "deck" or c[2] != seat or not M.CARDS().type.get(c[1], 0) & 0x1:
                        continue
                    if c[3] == "hand" and st["msg"] == "select_card" and st["options"][i]["card"] == c[0]:
                        added.setdefault(seat, set()).add(c[0])
                    elif c[3] == "mzone":
                        summoned.setdefault(seat, set()).add(c[0])
        st = after
    if st["status"] == "OK":
        moved = [k for k, (a, _, b) in enumerate(steps) if places(a) != places(b)]
        steps = steps[:moved[-1] + 1] if moved else []
    return steps


def places(st):
    return sorted(tuple(c[:6]) for c in st.get("cards", []))


# ---------------------------------------------------------------------------------------------------------------- the log
class Renderer:
    """Writes a duel's steps as a Dueling Book log, A being seat 0."""

    def __init__(self, cards, drop_declared=0.0, rng=None):
        self.cards = cards
        self.lines, self.clock = [], 0
        self.drop_declared, self.rng = drop_declared, rng or random.Random(0)
        self.declared_dropped = 0

    def say(self, seat, text):
        self.clock += 1
        self.lines.append(f"[{self.clock // 60}:{self.clock % 60:02d}] {'AB'[seat]}: {text}")

    def name(self, code):
        return self.cards.label(code)

    @staticmethod
    def by_id(st):
        return {c[0]: c for c in st.get("cards", [])}

    def where(self, c, st):
        """A card's place in the log's words: (cardid, code, seat, place, seq, pos, ...)."""
        place, seq = c[3], c[4]
        if place == "hand":
            n = sum(1 for d in st["cards"] if d[2] == c[2] and d[3] == "hand")
            return f"hand ({seq + 1}/{n})"
        return {"mzone": f"M-{seq + 1}", "szone": f"S-{seq + 1}", "grave": "GY", "removed": "Banished", "extra": "Extra Deck", "deck": "Deck"}[place]

    def opening(self, st):
        self.lines.append("---------(Game 1 - Turn 1)---------")
        self.say(0, "Chose to go first")
        hands = {s: sorted((c for c in st["cards"] if c[2] == s and c[3] == "hand"), key=lambda c: c[4]) for s in (0, 1)}
        for c in hands[1]:
            self.say(1, f"Drew {self.name(c[1])}")
        for c in hands[0]:
            self.say(0, f"Drew {self.name(c[1])}")
        self.phases(st["turn_player"], "draw", st["phase"])

    def phases(self, seat, frm, to):
        order = M.PHASES
        for p in order[order.index(frm) + 1:order.index(to) + 1]:
            if p in PHASE_LINE:
                self.say(seat, PHASE_LINE[p])

    def step(self, st, i, after, pending):
        """The lines for one engine step. pending carries an attack whose target is chosen at the next decision."""
        o = st["options"][i]
        seat = st["seat"]
        act = M.ACTS[o["act"]] if o["act"] < len(M.ACTS) else "none"
        before_ids, after_ids = self.by_id(st), self.by_id(after) if after["status"] == "OK" else {}
        # Declarations from the option itself.
        if pending.get("attack") and st["msg"] == "select_card" and seat == pending["seat"] and o["card"] in before_ids:
            a, t = pending.pop("attack"), before_ids[o["card"]]
            self.say(seat, f"Attacked {self.name(t[1])} in {self.where(t, st)} with {self.name(a[1])} in {self.where(a, st)}")
        pending.pop("attack", None)
        card = before_ids.get(o["card"]) if o["card"] >= 0 else None
        if act == "direct" and card:
            self.say(seat, f"Attacked directly with {self.name(card[1])} in {self.where(card, st)}")
        elif act == "attack" and card:
            targets = [c for c in st["cards"] if c[2] != seat and c[3] == "mzone"]
            if after["status"] == "OK" and after["msg"] == "select_card" and after["seat"] == seat:
                pending["attack"], pending["seat"] = card, seat  # the target is chosen next
            elif len(targets) == 1:  # the engine did not ask: the only monster there is
                self.say(seat, f"Attacked {self.name(targets[0][1])} in {self.where(targets[0], st)} with {self.name(card[1])} in {self.where(card, st)}")
        elif act == "activate" and card and not (card[3] == "hand" and self.spell_or_trap(card[1])) and not (card[3] == "szone" and not card[5] & 5) \
                and not self.drop():  # people often carry out an effect without declaring it
            self.say(seat, f"Declared effect of {self.name(card[1])} {'from' if card[3] in ('hand', 'grave', 'removed', 'deck', 'extra') else 'in'} {self.where(card, st)}")
        if after["status"] != "OK":
            self.life(st, after)
            return
        turned = after["turn"] != st["turn"]
        advanced = not turned and M.RANK[after["phase"]] > M.RANK[st["phase"]]
        # A card action whose step also left the phase (the engine passed the single-option prompts after it) was done in
        # the phase it was chosen in: its lines come before the phase lines, as a person logs them. A phase option's
        # step enters the phase first.
        action_first = advanced and not o.get("phase") and not o.get("finish")
        if advanced and not action_first:
            self.phases(st["turn_player"], st["phase"], after["phase"])
        moves = self.moves(st, after, before_ids, after_ids, o, act, turned)
        for line in moves["before"]:
            self.say(*line)
        self.life(st, after)
        if turned:
            self.say(st["turn_player"], "Ended turn")
            self.lines.append(f"---------(Game 1 - Turn {after['turn']})---------")
            self.say(after["turn_player"], "Entered Draw Phase")
            for line in moves["draws"]:
                self.say(*line)
            self.phases(after["turn_player"], "draw", after["phase"])
        else:
            for line in moves["draws"]:
                self.say(*line)
        for line in moves["after"]:
            self.say(*line)
        if action_first:
            self.phases(st["turn_player"], st["phase"], after["phase"])

    def drop(self):
        if self.drop_declared and self.rng.random() < self.drop_declared:
            self.declared_dropped += 1
            return True
        return False

    def spell_or_trap(self, code):
        return bool(self.cards.type.get(code, 0) & 6)

    def life(self, st, after):
        if after["status"] != "OK":
            # The step that ends a duel leaves no table to read; a win by damage is logged as the loser's life points
            # going to 0 (the step's own card moves, a monster destroyed in that battle, are not rendered).
            if after.get("reason") == 1 and after.get("winner") in (0, 1):
                loser = 1 - after["winner"]
                self.say(loser, f"Lost {st['lp'][loser]} LP")
            return
        for s in (0, 1):
            d = after["lp"][s] - st["lp"][s]
            if d:
                self.say(s, f"{'Gained' if d > 0 else 'Lost'} {abs(d)} LP")

    def moves(self, st, after, before_ids, after_ids, o, act, turned):
        out = {"before": [], "draws": [], "after": []}
        tops = {}
        for s in (0, 1):
            deck = sorted((c for c in st["cards"] if c[2] == s and c[3] == "deck"), key=lambda c: -c[4])
            tops[s] = [c[0] for c in deck]
        chosen = o["card"]
        leaving = {s: [cid for cid in tops[s] if cid not in after_ids or after_ids[cid][3] != "deck"] for s in (0, 1)}
        drawn = set()
        for s in (0, 1):
            k = 0
            for cid in tops[s]:
                if cid in leaving[s] and cid != chosen and after_ids.get(cid, [None] * 4)[3] in ("hand", "grave"):
                    k += 1
                    drawn.add(cid)
                else:
                    break
        lines = []  # (priority, seat, text)
        from_top = []
        for cid, b in before_ids.items():
            a = after_ids.get(cid)
            if a is None:
                if self.cards.token(b[1]) and b[3] == "mzone":
                    lines.append((1, b[2], f"Removed Token from {self.where(b, st)}"))
                continue
            if tuple(a[2:6]) == tuple(b[2:6]) or (a[2] == b[2] and a[3] == b[3] and a[3] not in ("mzone", "szone")):
                continue  # a pile renumbered around a card that did not move
            name, seat, src, dst = self.name(b[1]), b[2], self.where(b, st), self.where(a, after)
            up = bool(a[5] & 5)
            kind = None
            if b[3] == "deck" and cid in drawn:
                line = f"Drew {name}" if a[3] == "hand" else f"Milled {name} from top of deck"
                # In the order they left the Deck, top first: the engine's own order (Solar Recharge draws two, then
                # sends the next two).
                # A step that ends a turn: the new turn player's draw is the new turn's, the rest (an End Phase mill) the old one's.
                where = ("draws" if a[3] == "hand" and a[2] == after["turn_player"] else "before") if turned else "after"
                from_top.append((tops[b[2]].index(cid), where, (a[2], line)))
                continue
            if b[3] == a[3] and b[4] == a[4] and b[2] == a[2]:  # same place: a face or a position changed
                if a[3] == "mzone":
                    if not b[5] & 5 and up:
                        line = f"Flip Summoned Set {name} in {src}" if act == "repo" and o["card"] == cid else f"Flipped Set {name} in {src}"
                    elif not up:
                        line = f"Set {name} in {src}"
                    else:
                        line = f"Changed {name} in {src} to {'ATK' if a[5] & 3 else 'DEF'}"
                elif a[3] == "szone" and up:
                    line = f"Activated Set {name} in {src}"
                elif a[3] == "szone":
                    line = f"Set {name} in {src}"
                else:
                    continue
                lines.append((2, seat, line))
                continue
            if a[3] == "mzone" and a[2] != b[2] and b[3] == "mzone":
                lines.append((2, seat, f"Moved {name} from {src} to M2-{a[4] + 1}"))
                continue
            if a[3] == "mzone":
                if self.cards.token(a[1]):
                    continue
                pos = "ATK" if a[5] & 3 else "DEF"
                if not up:
                    line = f"Set {name} from {src} to {dst}"
                elif act == "summon" and o["card"] == cid:
                    line = f"Normal Summoned {name} from {src} to {dst}"
                elif b[3] == "removed":
                    line = f"Special Summoned banished {name} (1/1) to {dst} ({pos})"
                else:
                    line = f"Special Summoned {name} from {src} to {dst} ({pos})"
                lines.append((3, a[2], line))
                continue
            if a[3] == "szone":
                if not up:
                    line = f"Set {name} from {src} to {dst}"
                elif b[3] == "hand":
                    line = f"Activated {name} from {src} to {dst}"
                else:
                    line = f"Placed {name} from {src} to {dst}"
                lines.append((3, a[2], line))
                continue
            if a[3] == "grave":
                setd = b[3] in ("szone", "mzone") and not b[5] & 5
                line = f"Sent {'Set ' if setd else ''}{name} from {src} to GY"
                kind = 1 if b[3] in ("hand", "mzone") else 4
            elif a[3] == "removed":
                line, kind = f"Banished {name} from {src}", 1
            elif a[3] == "hand":
                line = f"Returned {name} from {src} to hand" if b[3] in ("mzone", "szone") else f"Added {name} from {src} to hand"
                kind = 5
            elif a[3] == "deck":
                line, kind = f"Returned {name} from {src} to top of deck", 5
            elif a[3] == "extra":
                line, kind = f"Returned {name} from {src} to Extra Deck", 5
            else:
                continue
            lines.append((kind, seat, line))
        for cid, a in after_ids.items():
            if cid not in before_ids and a[3] == "mzone":
                lines.append((3, a[2], f"Summoned a token in {self.where(a, after)}"))
            elif cid in before_ids and self.cards.token(a[1]) and a[3] == "mzone" and before_ids[cid][3] != "mzone":
                lines.append((3, a[2], f"Summoned a token in {self.where(a, after)}"))
        for _, where, line in sorted(from_top, key=lambda x: x[0]):
            out[where].append(line)
        lines.sort(key=lambda x: x[0])
        out["before" if turned else "after"] += [(s, t) for _, s, t in lines]
        return out


def render(steps, cards, drop_declared=0.0, rng=None):
    r = Renderer(cards, drop_declared, rng)
    r.opening(steps[0][0])
    pending = {}
    for st, i, after in steps:
        r.step(st, i, after, pending)
    return "\n".join(r.lines) + "\n", r.declared_dropped


LINE = re.compile(r"(\[\d+:\d\d\]) ([AB]): (.*)")
ACTION = ("Normal Summoned", "Special Summoned", "Flip Summoned", "Set ", "Activated", "Declared effect", "Attacked", "Entered", "Ended")


def shorten(text, cards):
    """The rendered log with three of people's shortcuts typed in (see the module's words on --shortcuts): the text and how
    many lines of each kind were rewritten."""
    lines = text.splitlines()
    parsed = [LINE.fullmatch(x) for x in lines]
    drop, new, counts = set(), {}, Counter()

    def one_use_spell(name):
        try:
            ty = cards.type.get(cards.code(name), 0)
        except KeyError:
            return False
        return bool(ty & 0x2) and not ty & M.NOT_ONE_USE

    for i, at in enumerate(parsed):
        if not at or i in drop or i in new:
            continue
        who, body = at[2], at[3]
        m = re.fullmatch(r"Added (.+) from Deck to hand", body)
        if m:
            for j in range(i + 1, min(len(lines), i + 8)):
                if not parsed[j] or j in drop or j in new:
                    break
                b = parsed[j][3]
                mj = re.fullmatch(r"Normal Summoned (.+) from hand \(\d+/\d+\) to (M-\d)", b)
                if parsed[j][2] == who and mj and mj[1] == m[1]:
                    drop.add(i)
                    new[j] = f"Special Summoned {m[1]} from Deck to {mj[2]} (ATK)"
                    counts["deck_to_field"] += 1
                    break
                if not (parsed[j][2] == who and re.fullmatch(r"Sent .+ from S-\d to GY", b)) and not b.startswith(("Shuffled", "Declared effect")):
                    break
            continue
        m = re.fullmatch(r"Activated (.+) from hand (\(\d+/\d+\)) to (S-\d)", body)
        if m and one_use_spell(m[1]):
            for j in range(i + 1, min(len(lines), i + 1 + M.SHORTCUT_WINDOW)):
                if not parsed[j] or j in drop or j in new:
                    break
                b = parsed[j][3]
                if parsed[j][2] == who and b == f"Sent {m[1]} from {m[3]} to GY":
                    new[i] = f"Sent {m[1]} from hand {m[2]} to GY"
                    drop.add(j)
                    counts["spell_from_hand"] += 1
                    break
                if m[1] in b or (parsed[j][2] == who and b.startswith(ACTION)):
                    break
            continue
        m = re.fullmatch(r"Special Summoned (.+) from Deck to (M-\d) \((ATK|DEF)\)", body)
        if m:
            for j in range(i + 1, min(len(lines), i + 6)):
                if not parsed[j] or j in drop or j in new:
                    break
                b = parsed[j][3]
                if parsed[j][2] == who and b == f"Sent {m[1]} from {m[2]} to GY":
                    new[i] = f"Sent {m[1]} from Deck to GY"
                    drop.add(j)
                    counts["deck_to_graveyard"] += 1
                    break
                if not b.startswith("Declared effect"):
                    break
    out = []
    for i, x in enumerate(lines):
        if i in drop:
            continue
        out.append(f"{parsed[i][1]} {parsed[i][2]}: {new[i]}" if i in new else x)
    return "\n".join(out) + "\n", dict(counts)


# ---------------------------------------------------------------------------------------------------------------- one game
def one_game(job):
    try:
        return play_and_match(job)
    except Exception as ex:  # noqa: BLE001 -- one broken game must not stop the run; it is counted as a failure of the test
        import traceback
        return {"game": job[0], "deck0": job[1], "deck1": job[2], "outcome": "test error", "detail": traceback.format_exc()[-800:]}


def play_and_match(job):
    game, deck0, deck1, cap, reg, lists_by_name = job[:6]
    drop_declared, out = (job[6], Path(job[7])) if len(job) > 6 else (0.0, OUT)
    shortcuts = len(job) > 8 and job[8]
    here = out / f"game-{game}"
    here.mkdir(parents=True, exist_ok=True)
    cards = M.CARDS()
    t0 = time.time()
    seed = SEED + game
    with P.Serve(reg) as serve:
        steps = play_original(serve, deck0, deck1, seed, cap, lists_by_name, habits=shortcuts)
    result = {"game": game, "deck0": deck0, "deck1": deck1, "seed": seed, "steps": len(steps)}
    if not steps:
        return {**result, "outcome": "empty"}
    final = steps[-1][2]
    original = [{"before": M.signature(st), "chosen": i, "after": M.signature(after), "options": len(st["options"])} for st, i, after in steps if len(st["options"]) > 1]
    with open(here / "original.jsonl", "w") as f:  # the original's decisions, for a reader chasing a failure
        for st, i, after in steps:
            f.write(json.dumps({"turn": st["turn"], "phase": st["phase"], "seat": st["seat"], "msg": st["msg"], "options": len(st["options"]), "chosen": i,
                                "row": st["options"][i]["row"], "before": M.signature(st), "after": M.signature(after)}) + "\n")
    text, dropped = render(steps, cards, drop_declared, random.Random(seed))  # the original's seed, for its own stream
    if shortcuts:
        (here / "log-as-rendered.txt").write_text(text)
        text, result["lines_rewritten"] = shorten(text, cards)
    (here / "log.txt").write_text(text)
    result["declared_lines_dropped"] = dropped
    events, unread = L.read(text)
    result.update(lines=len(text.splitlines()), unread=len(unread), multi_option_decisions=len(original), over=final["status"] == "OVER")
    if unread:
        result["unread_examples"] = [line for _, line in unread[:3]]
    lists = {X: {"main": lists_by_name[name]["main"], "extra": lists_by_name[name]["extra"], "side": [], "assumed": False, "added": [], "removed": []}
             for X, name in (("A", deck0), ("B", deck1))}
    try:
        g = M.Game(events, 1, lists, cards)
    except Exception as ex:  # noqa: BLE001
        return {**result, "outcome": "tracker error", "detail": repr(ex)[:300]}
    result["tracker_anomalies"] = len(g.anomalies)
    m, extra = M.search_game(g, reg, [deck0, deck1], [deck0, deck1], budget=60000, log=lambda *a: None)
    g = m.g  # the events as searched: a retry may have moved late battle lines
    report = M.write_outputs(m, g, here, "game1", lists, extra)
    result["evidence"] = report.get("evidence")
    result["shortcut_readings"] = report.get("shortcut_readings")
    # A line the matcher read as a shortcut establishes no decision as a "line".
    result["line_evidence_from_a_shortcut_line"] = sum(1 for d in m.decisions if d["evidence"] == "line" and d.get("evidence_event") is not None
                                                       and "shortcut" in g.events[d["evidence_event"]])
    # A decision inside a reading (the step a shortcut implies) is "inferred" or "none" unless a typed line of its own states it.
    result["reading_decisions_by_evidence"] = dict(Counter(d["evidence"] for d in m.decisions if d.get("shortcut_reading")))
    result["inferred_outside_a_reading"] = sum(1 for d in m.decisions if d["evidence"] == "inferred" and not d.get("shortcut_reading"))
    # Counted from the events and decisions as written (not from the matcher's own mark): established on a written-out event.
    result["established_on_a_written_out_event"] = established_on_written(m.decisions, g.events, {r["turn"] for r in M.readings_taken(m, g) if r["kind"] == "trailing_draw"})
    result["duel_ended_on_reading"] = report.get("duel_ended_on_reading")
    # The three classes: followed with life points equal throughout, followed with a life-point gap, not followed.
    result.update(**{"class": report["outcome"], "life_point_gap": report["life_point_gap"], "second_search": bool(extra),
                     "late_battle_lines_moved": g.late_battle_lines})
    result.update(engine_steps=m.plays, seeds_needed=sum(1 for kind, _ in m.script if kind == "seed"), backups=m.backups, seconds=round(time.time() - t0, 1))
    if not m.result["followed"]:
        f = report.get("failure", {})
        return {**result, "outcome": "not followed", "status": m.result["status"], "failure_class": f.get("class"), "failure_event": f.get("event"),
                "engine_decision": f.get("engine_decision"), "ptr": m.best.get("ptr"), "events": g.n}
    # The script in a process of its own must end where the original did.
    shown = subprocess.run(["nice", "-n", "19", str(P.BIN), "show", "--root", str(P.ROOT), "--registry", str(reg), *P.NO_NETS, "--script", str(here / "game1.script")],
                           cwd=P.ROOT / "scripts", capture_output=True, text=True)
    if shown.returncode != 0:
        return {**result, "outcome": "script refused", "detail": shown.stderr[-300:]}
    shown = json.loads(shown.stdout)
    # A duel ended by other than damage (a Deck out, the step cap) ends in a step whose result the log cannot show: then the
    # script must end where that last step was chosen.
    reference = final
    if final["status"] != "OK" and shown["status"] == "OK" and not (final.get("reason") == 1 and final.get("winner") in (0, 1)):
        reference = steps[-1][0]
        result["final_reference"] = "the state the original's last step was chosen in (its end, not by damage, is in no log)"
    same_state = shown["table_hash"] == reference["table_hash"]
    # As match_log.py --check records it (review.py refuses a game without it).
    report["replay_check"] = {"status": shown["status"], "state_hash": shown.get("state_hash"), "table_hash": shown.get("table_hash"),
                              "equal_to_matcher": shown.get("table_hash") == (m.result["final_state"] or {}).get("table_hash")}
    (here / "game1.report.json").write_text(json.dumps(report, indent=1) + "\n")
    # Decisions: align the matcher's choices with the original's where both stand in one state.
    mine = [{"before": None, "chosen": d["chosen"], "after": d.get("after_signature"), "table": d["table_before"], "sig": d.get("before_signature"),
             "evidence": d["evidence"], "msg": d["msg"], "rows": d["options"], "turn": d["turn"], "places": d.get("_places")} for d in m.decisions]
    counts, established, exceptions = Counter(), Counter(), []
    k = 0
    for d in original:
        found = None
        for n in range(k, min(k + 12, len(mine))):
            if mine[n]["sig"] == d["before"]:
                found = n
                break
        if found is None:
            counts["not aligned"] += 1
            continue
        k = found + 1
        if mine[found]["chosen"] == d["chosen"]:
            verdict = "identical"
        elif mine[found]["after"] == d["after"]:
            verdict = "equivalent"
        elif d["chosen"] < len(mine[found]["rows"]) and mine[found]["rows"][d["chosen"]][2:] == mine[found]["rows"][mine[found]["chosen"]][2:] and \
                mine[found]["places"] and mine[found]["places"][d["chosen"]] == mine[found]["places"][mine[found]["chosen"]]:
            verdict = "equivalent"  # another copy of the same card in the same place, doing the same thing
        else:
            verdict = "different"
        counts[verdict] += 1
        ev = mine[found]["evidence"]
        established[(ev, verdict)] += 1
        if ev != "none" and verdict == "different":
            by_id = P.names_by_id()
            rows = mine[found]["rows"]
            exceptions.append({"game": game, "decision": found, "turn": mine[found]["turn"], "msg": mine[found]["msg"], "evidence": ev,
                               "matcher": RP_words(rows[mine[found]["chosen"]], by_id), "original": RP_words(rows[d["chosen"]], by_id) if d["chosen"] < len(rows) else None})
    result.update(outcome="followed" if same_state else "followed, other final state", final_table_equal=same_state, decisions=dict(counts),
                  decisions_by_evidence={f"{e} {v}": n for (e, v), n in sorted(established.items())}, evidence_exceptions=exceptions,
                  script_state=shown["table_hash"], original_state=reference["table_hash"])
    if not same_state:
        diff = result["final_difference"] = final_difference(reg, here / "game1.script", reference)
        # What a clean game may not differ in: the cards in each place (zones as multisets), life points, battle positions.
        result["final_breaks"] = [k for k in ("cards", "life_points", "battle_positions") if diff.get(k)]
        if set(diff) == {"original_only", "script_only", "pile_order_differs"} and not diff["original_only"] and not diff["script_only"] and diff["pile_order_differs"]:
            # The same cards in the same places; only which copy left a pile differs, which a log line does not say.
            result["outcome"] = "followed, same cards, pile order differs"
    return result


def final_difference(reg, script, final):
    """Where the script's end differs from the original's: cards outside the Deck, as (name, controller, place, zone, position)."""
    with P.Serve(reg) as serve:
        for line in script.read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                serve(line)
        st = serve("state")
    cards = M.CARDS()

    def bag(s):
        return Counter((cards.label(c[1]), c[2], c[3], c[4] if c[3] in ("mzone", "szone") else -1, c[5]) for c in s.get("cards", []) if c[3] != "deck")
    a, b = bag(final), bag(st)
    out = {"original_only": sorted(map(list, (a - b).elements())), "script_only": sorted(map(list, (b - a).elements()))}

    def places(s):  # cards per controller and place, zones as multisets
        return Counter((cards.label(c[1]), c[2], c[3]) for c in s.get("cards", []) if c[3] != "deck")

    def positions(s):  # battle positions of monsters other than Tokens (a Token's position is not stated)
        return Counter((cards.label(c[1]), c[2], "ATK" if c[5] & 3 else "DEF", bool(c[5] & 5)) for c in s.get("cards", [])
                       if c[3] == "mzone" and not cards.token(c[1]))
    out["cards"] = places(final) != places(st)
    out["life_points"] = final.get("lp") != st.get("lp")
    out["battle_positions"] = not out["cards"] and positions(final) != positions(st)
    for key in ("status", "lp", "turn", "phase", "msg", "seat"):
        if final.get(key) != st.get(key):
            out[key] = [final.get(key), st.get(key)]

    def piles(s):  # the order of each pile that keeps one (the hash reads it)
        return {f"{c[2]} {place}": [cards.label(x[1]) for x in sorted((x for x in s["cards"] if x[3] == place and x[2] == c[2]), key=lambda x: x[4])]
                for c in s.get("cards", []) for place in ("grave", "removed", "extra")}
    pa, pb = piles(final), piles(st)
    out["pile_order_differs"] = {k: [pa[k], pb[k]] for k in sorted(set(pa) & set(pb)) if pa[k] != pb[k] and sorted(pa[k]) == sorted(pb[k])}
    return out


UNIT_LOG = """---------(Game 1 - Turn 1)---------
[0:01] A: Chose to go first
[0:02] B: Drew Black Whirlwind
[0:03] B: Drew Bottomless Trap Hole
[0:04] B: Drew Mirror Force
[0:04] B: Drew Shrink
[0:05] A: Drew Reinforcement of the Army
[0:06] A: Drew Pot of Avarice
[0:07] A: Drew Heavy Storm
[0:08] A: Drew E - Emergency Call
[0:09] A: Drew Brain Control
[0:10] A: Entered Standby Phase
[0:11] A: Entered Main Phase 1
[0:12] A: Sent Reinforcement of the Army from hand (1/5) to GY
[0:13] A: Special Summoned Elemental HERO Stratos from Deck to M-3 (ATK)
[0:14] A: Sent Treeborn Frog from Deck to GY
[0:15] A: Sent E - Emergency Call from hand (3/4) to GY
[0:16] A: Added Elemental HERO Stratos from Deck to hand
[0:17] A: Shuffled deck
[0:18] A: Set Heavy Storm from hand (2/4) to S-2
[0:19] A: Entered End Phase
[0:20] A: Sent Pot of Avarice from hand (1/3) to GY
[0:21] A: Ended turn
---------(Game 1 - Turn 2)---------
[0:22] B: Entered Draw Phase
[0:23] B: Entered Standby Phase
[0:24] B: Entered Main Phase 1
[0:25] A: Sent Brain Control from hand (1/2) to GY
[0:26] B: Sent Black Whirlwind from hand (1/3) to GY
[0:27] B: Sent Bottomless Trap Hole from hand (1/2) to GY
[0:27] B: "..."
[0:28] B: Sent Shrink from hand (1/1) to GY
[0:28] B: Ended turn
---------(Game 1 - Turn 3)---------
[0:29] A: Entered Draw Phase
[0:30] A: Drew Blackwing - Shura the Blue Flame
[0:31] A: Entered Standby Phase
[0:32] A: Entered Main Phase 1
[0:33] A: Added Blackwing - Kalut the Moon Shadow from Deck to hand
[0:34] A: Added Blackwing - Kalut the Moon Shadow from Deck to hand
[0:35] A: Added Blackwing - Kalut the Moon Shadow from Deck to hand
[0:36] A: Normal Summoned Blackwing - Shura the Blue Flame from hand (2/5) to M-2
[0:37] A: Entered Battle Phase
[0:38] A: Attacked directly with Elemental HERO Stratos in M-3
[0:39] B: Lost 1800 LP
[0:40] A: Sent Blackwing - Kalut the Moon Shadow from hand (2/4) to GY
[0:41] A: Attacked directly with Blackwing - Shura the Blue Flame in M-2
[0:42] B: "..."
[0:43] B: Lost 1800 LP
[0:44] A: Sent Blackwing - Kalut the Moon Shadow from hand (2/3) to GY
[0:45] A: Entered Main Phase 2
[0:47] A: Sent Blackwing - Kalut the Moon Shadow from hand (2/2) to GY
[0:48] A: Ended turn
"""


def established_on_written(decisions, events, trailing_turns=()):
    """Decisions the log would be said to establish (line, result, only_follows) though they rest on an event written out
    for a line read as a shortcut: the evidence_event is one, or the step answered one without a typed line of its own;
    and a "result" or "only_follows" in a turn whose draws a followed game left out (trailing_turns: the turns of the
    trailing_draw lines it took), which no event shows. Read from the events and the decisions as written, not from the
    matcher's own shortcut_reading mark. Must be 0."""
    def written(k):
        return k is not None and "shortcut" in events[k]
    return sum(1 for d in decisions if d["evidence"] in ("line", "result", "only_follows")
               and (written(d.get("evidence_event")) or (d["evidence"] != "line" and any(written(k) for k in d["events"]))
                    or (d["evidence"] != "line" and d["turn"] in trailing_turns)))


def unit_shortcuts():
    """read_shortcuts on a written log: which lines are read, where their two events go, and the tables they give."""
    cards = M.CARDS()
    code = cards.code
    lists = {"A": ["Reinforcement of the Army", "Pot of Avarice", "Heavy Storm", "E - Emergency Call", "Brain Control", "Elemental HERO Stratos",
                   "Elemental HERO Stratos", "Treeborn Frog", "Blackwing - Shura the Blue Flame", "Blackwing - Kalut the Moon Shadow",
                   "Blackwing - Kalut the Moon Shadow", "Blackwing - Kalut the Moon Shadow"],
             "B": ["Black Whirlwind", "Bottomless Trap Hole", "Mirror Force", "Shrink"]}
    lists = {X: {"main": [code(n) for n in names], "extra": [], "side": [], "assumed": False, "added": [], "removed": []} for X, names in lists.items()}
    events, unread = L.read(UNIT_LOG)
    typed = M.Game(events, 1, lists, cards)
    wide = M.Game(events, 1, lists, cards, shortcuts=True)
    fails = 0

    def check(what, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(f"{'ok  ' if ok else 'FAIL'}  {what}" + (f": {detail}" if detail and not ok else ""))

    check("the written log is read whole", not unread and not typed.anomalies, f"{unread} {typed.anomalies}")
    check("the log as typed has no line read as a shortcut", typed.shortcut_lines == {} and not typed.readings and not any("shortcut" in e for e in typed.events))
    check("five lines are read: two Spells from the hand, one monster from the Deck to the field, one from the Deck to the Graveyard, one Kalut typed late",
          wide.shortcut_lines == {"spell_from_hand": 2, "deck_to_field": 1, "deck_to_graveyard": 1, "hand_effect_in_battle": 1}, str(wide.shortcut_lines))
    check("each of the first four becomes two events, the late line one", wide.n == typed.n + 4 and sum(1 for e in wide.events if "shortcut" in e) == 9
          and len(wide.readings) == 5, f"{wide.n} {typed.n}")
    check("the tracker places every card", not wide.anomalies, str(wide.anomalies))
    texts = [e["text"] for e in wide.events]
    kept = ["Sent Pot of Avarice from hand (1/3) to GY", "Sent Brain Control from hand (1/2) to GY", "Sent Black Whirlwind from hand (1/3) to GY",
            "Sent Bottomless Trap Hole from hand (1/2) to GY"]
    check("not read: a Spell sent in the End Phase, in the other player's turn, a Continuous Spell, a Trap", all(t in texts for t in kept))
    check("not read: a Spell sent as its player's last action before the turn ends, with no End Phase line (a hand-size discard looks so)",
          "Sent Shrink from hand (1/1) to GY" in texts and not any(r["code"] == code("Shrink") for r in wide.readings))
    it = iter(range(wide.n + 1))
    tables = [k for n, k in enumerate(typed.keys) if not n or k != typed.keys[n - 1]]  # a line that changes no card repeats a table
    check("every table of the log as typed is still there, in order (a Spell's own clean-up may come early, as for any face-up Spell)",
          all(any(k in (wide.keys[j], wide.ahead[j]) for j in it) for k in tables))
    check("the last table and the life points are the same", wide.keys[-1] == typed.keys[-1] and wide.lp[-1] == typed.lp[-1])
    by = {}
    for r in wide.readings:
        by.setdefault(r["kind"], []).append(r)
    stratos, frog, rota, ecall = code("Elemental HERO Stratos"), code("Treeborn Frog"), code("Reinforcement of the Army"), code("E - Emergency Call")
    r = by["deck_to_field"][0]
    check("a monster dragged from the Deck to the field is first in the hand", dict(wide.keys[r["first"] + 1][0][0]).get(stratos) == 1 and r["second"] == r["first"] + 1
          and (stratos, True) in wide.keys[r["second"] + 1][0][1])
    check("its Summon keeps the position the line states", (stratos, True, "ATK") in wide.pos[r["second"] + 1][0])
    r = by["deck_to_graveyard"][0]
    check("a monster sent from the Deck is first on the field, its position and zone not stated",
          (frog, True) in wide.keys[r["first"] + 1][0][1] and (frog, True, None) in wide.pos[r["first"] + 1][0] and wide.events[r["first"]]["dst"] == ("M", M.NO_ZONE)
          and dict(wide.keys[r["second"] + 1][0][3]).get(frog) == 1 and not wide.keys[r["second"] + 1][0][1][1:])
    first, second = sorted(by["spell_from_hand"], key=lambda r: r["first"])
    check("a Spell used from the hand is first face-up in a zone", first["code"] == rota and (rota, True) in wide.keys[first["first"] + 1][0][2])
    check("and is sent before its player's next action line (here the Summon right after)", first["second"] == first["first"] + 1)
    between = [wide.events[k]["text"] for k in range(second["first"] + 1, second["second"])]
    check("or after the lines of its effect (the card added, the shuffle), before the next action", second["code"] == ecall
          and between == ["Added Elemental HERO Stratos from Deck to hand", "Shuffled deck"] and wide.events[second["second"] + 1]["text"].startswith("Set Heavy Storm"),
          str(between))
    check("the events say what was typed", all(e["shortcut"]["line"] in UNIT_LOG and e["text"].endswith(f"[reading of: {e['shortcut']['line']}]")
                                                for e in wide.events if "shortcut" in e))
    check("the shortcut mark is written with the events", "shortcut" in M.EVENT_FIELDS)
    r = by["hand_effect_in_battle"][0]
    j = r["first"]
    check("a Kalut typed after its Blackwing's battle is moved back to right after the attack's declaration, before the life point line",
          wide.events[j - 1]["text"] == "Attacked directly with Blackwing - Shura the Blue Flame in M-2" and r["second"] == j
          and r["line"] == "Sent Blackwing - Kalut the Moon Shadow from hand (2/3) to GY"
          and [e["kind"] for e in wide.events[j + 1:j + 4]] == ["note", "lp", "phase"], str([e["text"] for e in wide.events[j - 1:j + 4]]))
    check("a moved line takes the time of the line it follows; a Spell's late send that of the line before it",
          all(a["t"] <= b["t"] for a, b in zip(wide.events, wide.events[1:]) if a.get("t") is not None and b.get("t") is not None))
    check("not moved: a Kalut sent after the attack of a monster that is no Blackwing, and one sent after a phase line (in Main Phase 2)",
          "Sent Blackwing - Kalut the Moon Shadow from hand (2/4) to GY" in texts and "Sent Blackwing - Kalut the Moon Shadow from hand (2/2) to GY" in texts
          and wide.events[texts.index("Sent Blackwing - Kalut the Moon Shadow from hand (2/4) to GY") - 1]["kind"] == "lp")
    m = M.Matcher(wide, None, [], [])
    check("a step that lands inside a reading took it; one that lands past it did not",
          m.took_reading(None, by["deck_to_field"][0]["second"]) == [by["deck_to_field"][0]["id"]] and m.took_reading(None, by["deck_to_field"][0]["second"] + 1) == []
          and m.took_reading(None, None) == [])
    # Evidence: no decision is established by an event written out for a reading, nor inside an action that touched one.
    r = by["deck_to_field"][0]
    typed_add = next(k for k, e in enumerate(wide.events) if e["text"] == "Added Elemental HERO Stratos from Deck to hand")

    def decision(index, events, evidence="none", event=None, card=stratos, msg="select_card"):
        return {"script_index": index, "player": "A", "seat": 0, "turn": 1, "phase": "main1", "msg": msg, "options": ["00aa", "00bb"], "chosen": 0, "events": events,
                "evidence": evidence, "evidence_event": event, "think_seconds": 3 if evidence == "line" else None, "shortcut_reading": False,
                "_code": card, "_codes": [card, frog], "_places": [("", "deck", False)] * 2, "_acts": ["none", "none"]}

    m.decisions = [decision(1, [r["first"]]),                                  # 0: the pick of the monster the reading puts in the hand
                   decision(3, [], "result", msg="select_idlecmd"),            # 1: an idle command whose action goes through the reading
                   decision(5, [r["second"]], "only_follows", msg="select_place"),
                   decision(7, [], "result", msg="select_idlecmd"),            # 3: an action no reading touches
                   decision(9, [typed_add], "line", typed_add)]                # 4: a typed line, in an action a reading touches
    m.steps = [(1, "select_card", 1, True), (3, "select_idlecmd", 1, False), (5, "select_place", 1, True), (7, "select_idlecmd", 1, False),
               (8, "select_idlecmd", 1, False), (9, "select_card", 1, False), (10, "select_place", 1, True)]
    m.settle_evidence()
    check("a decision settled by an event written out for a reading is inferred, not result",
          (m.decisions[0]["evidence"], m.decisions[0].get("evidence_basis"), m.decisions[0]["shortcut_reading"]) == ("inferred", "result", True), str(m.decisions[0]))
    m.mark_inferred()
    check("in an action a step of which touched a reading, result and only_follows become inferred, the idle command that began it too",
          [(d["evidence"], d.get("evidence_basis"), d["shortcut_reading"]) for d in m.decisions[1:3]] == [("inferred", "result", True), ("inferred", "only_follows", True)],
          str([(d["evidence"], d.get("evidence_basis")) for d in m.decisions]))
    check("an action no reading touched keeps its evidence; a typed line stays a line inside one",
          (m.decisions[3]["evidence"], m.decisions[3]["shortcut_reading"]) == ("result", False)
          and (m.decisions[4]["evidence"], m.decisions[4]["shortcut_reading"], m.decisions[4]["think_seconds"]) == ("line", True, 3), str(m.decisions[3:]))
    m.decisions = [decision(1, [], "result", r["first"]), decision(2, [], "line", r["first"])]
    m.steps = [(1, "select_card", 1, False), (2, "select_card", 1, False)]
    m.mark_inferred()
    check("whatever set it, an evidence_event that is a written-out event leaves the decision inferred",
          [(d["evidence"], d["evidence_basis"], d["shortcut_reading"], d["think_seconds"]) for d in m.decisions] == [("inferred", "result", True, None), ("inferred", "line", True, None)])
    check("no established decision is left on a written-out event", established_on_written(m.decisions, wide.events) == 0)
    import review as R
    check("a place with no zone is worded without a number", R.where(["M", M.NO_ZONE]) == "a Monster Zone" and R.where(["S", M.NO_ZONE]) == "a Spell & Trap Zone"
          and R.where(["M", 3]) == "M-3")
    print(f"{fails} failures")
    return (1 if fails else 0) | unit_readers()


# A written log (no real one): face-down cards returned and moved, control of a Set monster taken, a Token's attack, and
# draws of the player who gives up typed after the game is decided.
READER_LOG = """---------(Game 1 - Turn 1)---------
[0:01] A: Chose to go first
[0:02] A: Drew Sangan
[0:02] A: Drew Mirror Force
[0:02] A: Drew Set Rotation
[0:02] A: Drew Card Trooper
[0:02] A: Drew Pot of Avarice
[0:03] B: Drew Mind Control
[0:03] B: Drew Scapegoat
[0:03] B: Drew Book of Moon
[0:03] B: Drew Brain Control
[0:03] B: Drew Treeborn Frog
[0:04] A: Entered Main Phase 1
[0:05] A: Set Sangan from hand (1/5) to M-1
[0:06] A: Moved Set Sangan from M-1 to M-3
[0:06] A: Set Mirror Force from hand (1/4) to S-2
[0:07] A: Moved Set Mirror Force from S-2 to S-4
[0:08] A: Set Set Rotation from hand (1/3) to S-1
[0:09] A: Activated Set Set Rotation in S-1
[0:10] A: Returned Set Rotation from S-1 to hand
[0:11] A: Ended turn
---------(Game 1 - Turn 2)---------
[0:12] B: Drew Gorz the Emissary of Darkness
[0:13] B: Entered Main Phase 1
[0:14] B: Activated Mind Control from hand (1/6) to S-3
[0:15] A: Moved Set Sangan from M-3 to M2-2
[0:16] B: Sent Mind Control from S-3 to GY
[0:17] B: Returned Set Sangan from M-2 to hand
[0:18] B: Activated Scapegoat from hand (1/5) to S-3
[0:19] B: Summoned a token in M-1
[0:20] B: Sent Scapegoat from S-3 to GY
[0:21] B: Entered Battle Phase
[0:22] B: Attacked directly with Token in M-1
[0:23] B: Ended turn
---------(Game 1 - Turn 3)---------
[0:24] A: Drew Card Trooper
[0:25] B: Drew Treeborn Frog
[0:26] A: Entered Main Phase 1
[0:27] A: Normal Summoned Card Trooper from hand (1/6) to M-3
[0:28] A: Entered Battle Phase
[0:29] A: Attacked Token in M-1 with Card Trooper in M-3
[0:30] B: Removed Token from M-1
[0:31] A: Drew Elemental HERO Stratos
[0:32] B: Drew Treeborn Frog
[0:33] B: Pointed at Treeborn Frog
[0:34] B: Drew Dark Hole
[0:35] B: Admitted defeat
"""
# A Spell sent from the hand with only a control change and the turn's end after it (read: not the turn's last action);
# without the control change it is (not read). And a Set monster moved into a Spell & Trap Zone.
LAST_LOG = """---------(Game 1 - Turn 1)---------
[0:01] A: Chose to go first
[0:02] A: Drew Sangan
[0:02] A: Drew Pot of Avarice
[0:02] A: Drew Card Trooper
[0:02] A: Drew Mirror Force
[0:02] A: Drew Set Rotation
[0:03] A: Entered Main Phase 1
[0:04] A: Normal Summoned Card Trooper from hand (1/5) to M-1
[0:05] A: Set Sangan from hand (1/4) to M-2
[0:06] A: Moved Set Sangan from M-2 to S-4
[0:07] A: Sent Pot of Avarice from hand (1/3) to GY
[0:08] A: Moved Card Trooper from M-1 to M2-1
[0:09] A: Ended turn
"""


def unit_readers():
    """The reader's "Set " on returned and moved cards and on control taken, a Token's attack, trailing_draws, and the
    end of a conceded duel the engine reaches by itself."""
    import types
    cards = M.CARDS()
    code = cards.code
    names = {"A": ["Sangan", "Mirror Force", "Set Rotation", "Card Trooper", "Card Trooper", "Pot of Avarice", "Elemental HERO Stratos"],
             "B": ["Mind Control", "Scapegoat", "Book of Moon", "Brain Control", "Treeborn Frog", "Treeborn Frog", "Treeborn Frog",
                   "Gorz the Emissary of Darkness", "Dark Hole"]}
    lists = {X: {"main": [code(n) for n in v], "extra": [], "side": [], "assumed": False, "added": [], "removed": []} for X, v in names.items()}
    events, unread = L.read(READER_LOG)
    typed = M.Game(events, 1, lists, cards)
    wide = M.Game(events, 1, lists, cards, shortcuts=True)
    fails = 0

    def check(what, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(f"{'ok  ' if ok else 'FAIL'}  {what}" + (f": {detail}" if detail and not ok else ""))

    def at(text, g=typed):
        return next(k for k, e in enumerate(g.events) if e["text"] == text)

    sangan, mirror, rotation, sheep, trooper = code("Sangan"), code("Mirror Force"), code("Set Rotation"), code("Sheep Token"), code("Card Trooper")
    A, B = typed.seat_of["A"], typed.seat_of["B"]
    # The one name not found is the Token attacked (a target names no card; targets are read as before).
    check("the reader's log is read whole, every name found but a Token target's, every card placed", not unread and typed.unresolved == ["Token"]
          and not typed.anomalies and not wide.anomalies,
          f"{unread} {typed.unresolved} {typed.anomalies} {wide.anomalies}")
    # 1. "Set " names a face-down card in returned and moved lines and in a control note
    k = at("Returned Set Sangan from M-2 to hand")
    e = typed.events[k]
    check("'Returned Set C': the card is C, face-down", (e["kind"], e["card"], e["code"], e["set"]) == ("move", "Sangan", sangan, True), str(e))
    check("and it goes to its owner's hand from the zone of the player who controls it", dict(typed.keys[k + 1][0][0]).get(sangan) == 1
          and not typed.keys[k + 1][1][1], str(typed.keys[k + 1]))
    k = at("Moved Set Sangan from M-1 to M-3")
    check("'Moved Set C' from a Monster Zone to another: still face-down, in defense", (sangan, False) in typed.keys[k + 1][0][1]
          and (sangan, False, "DEF") in typed.pos[k + 1][0], f"{typed.keys[k + 1][0][1]} {typed.pos[k + 1][0]}")
    k = at("Moved Set Sangan from M-3 to M2-2")
    e = typed.events[k]
    check("'Moved Set C from M-k to M2-j' is control taken of C, face-down", (e["kind"], e["card"], e["control"], e["set"]) == ("note", "Sangan", (3, 2), True)
          and (sangan, False) in typed.keys[k + 1][1][1] and not typed.keys[k + 1][0][1], str(e))
    k = at("Moved Set Mirror Force from S-2 to S-4")
    check("'Moved Set C' between Spell & Trap Zones: C, still face-down", (typed.events[k]["card"], typed.events[k]["set"]) == ("Mirror Force", True)
          and (mirror, False) in typed.keys[k + 1][0][2], str(typed.keys[k + 1][0][2]))
    k = at("Returned Set Rotation from S-1 to hand")
    check("not stripped where the whole name is the card's: 'Returned Set Rotation' (face-up) is Set Rotation, not 'Rotation', and not face-down",
          (typed.events[k]["card"], typed.events[k]["code"], typed.events[k]["set"]) == ("Set Rotation", rotation, False)
          and dict(typed.keys[k + 1][0][0]).get(rotation) == 1, str(typed.events[k]))
    plain, _ = L.read("[0:01] A: Returned Mirror Force from S-2 to top of deck\n[0:02] A: Moved Sangan from M-1 to M-4")
    check("a line with no 'Set ' reads as before: the name whole, not face-down", [(e["card"], e["set"], e["dst"]) for e in plain]
          == [("Mirror Force", False, ("top", None)), ("Sangan", False, ("M", 4))], str(plain))
    small = {"A": {**lists["A"]}, "B": {**lists["B"]}}
    last_events, unread2 = L.read(LAST_LOG)
    last = M.Game(last_events, 1, small, cards, shortcuts=True)
    k = at("Moved Set Sangan from M-2 to S-4", last)
    check("a Set monster moved into a Spell & Trap Zone: kept face-down there as the line says, and noted as an anomaly", not unread2
          and (sangan, False) in last.keys[k + 1][0][2] and any("moved into a Spell & Trap Zone" in why for _, why in last.anomalies), str(last.anomalies))
    # 2. a Token's attack
    k = at("Attacked directly with Token in M-1")
    check("a Token's attack line: code TOKEN, its attacker no unresolved name", typed.events[k]["code"] == M.TOKEN and typed.unresolved.count("Token") == 1)
    m = M.Matcher(typed, None, [], [])
    opt = lambda c: {"code": c, "cid": 0}  # noqa: E731
    token_line, trooper_line = typed.events[k], typed.events[at("Attacked Token in M-1 with Card Trooper in M-3")]
    check("a Token's option fits the Token's attack line", m.attacker_fits(opt(sheep), token_line))
    check("no card's option fits a Token's attack line, an unknown card's none", not m.attacker_fits(opt(trooper), token_line) and not m.attacker_fits(opt(0), token_line))
    check("a Token's option fits no line naming a card; that card's option fits it", not m.attacker_fits(opt(sheep), trooper_line) and m.attacker_fits(opt(trooper), trooper_line))
    check("an attack line whose name is not found fits no option", not m.attacker_fits(opt(trooper), {**trooper_line, "code": None})
          and not m.attacker_fits(opt(0), {**trooper_line, "code": None}))
    # bound_judge and hint use it: the Token's direct attack passes its line; a card's attack does not
    direct = M.ACTS.index("direct")
    calls = []
    m.judge = lambda st, ptr, exact_only=False, upto=None: (calls.append((ptr, upto)), (0, ptr, 0, True, True))[1]  # noqa: E731
    m.lp_bound = lambda after, o, ptr, judged, exact_only, upto=None, start=None: judged  # noqa: E731
    got = m.bound_judge({"status": "OK"}, {"act": direct, "code": sheep, "cid": 0}, k, False, B, None)
    check("bound_judge: a Token's direct attack is the declaration of the Token's attack line, and takes the log just past it",
          calls[:1] == [(k + 1, typed.next_attack[k + 1] if k + 1 < typed.n else None)] and got[1] == k + 1, str(calls))
    calls.clear()
    m.bound_judge({"status": "OK"}, {"act": direct, "code": trooper, "cid": 0}, k, False, B, None)
    check("bound_judge: another card's direct attack may not pass the Token's attack line", calls == [(k, k)], str(calls))
    up = typed.events[k - 2:k + 2]
    battle = {"seat": B, "msg": "select_battlecmd"}
    hint = lambda c: m.hint(battle, {"finish": False, "act": direct, "phase": 0, "code": c, "cid": 0}, up)  # noqa: E731
    check("hint: the Token's direct attack is ranked by the attack line it answers; another card's is not",
          hint(sheep) == 2 and hint(trooper) == 700, f"{hint(sheep)} {hint(trooper)}")
    # 3. draws typed after the game is decided
    texts = [e["text"] for e in wide.events]
    check("the log as typed keeps every draw and reads none so", typed.shortcut_lines == {} and not typed.trailing and "Drew Dark Hole" in [e["text"] for e in typed.events])
    check("the second search leaves out the two draws of the player who gives up after the turn's last card change",
          wide.shortcut_lines == {"trailing_draw": 2} and [r["line"] for r in wide.trailing] == ["Drew Treeborn Frog", "Drew Dark Hole"]
          and wide.n == typed.n - 2 and "Drew Dark Hole" not in texts, f"{wide.shortcut_lines} {[r['line'] for r in wide.trailing]}")
    check("each stands before the line that followed it (the pointing, the concession)",
          [wide.events[r["first"]]["kind"] for r in wide.trailing] == ["point", "concede"] and all(r["actor"] == "B" and r["turn"] == 3 for r in wide.trailing))
    check("kept: the turn player's draw that ends the walk, the other player's draw before a card change, a draw in an earlier turn",
          [e["actor"] for e in wide.events if e["kind"] == "draw" and e["turn"] >= 2] == ["B", "A", "B", "A"], str([e["text"] for e in wide.events if e["kind"] == "draw" and e["turn"] >= 2]))
    check("the tables up to the dropped lines are the log's as typed", wide.keys[:wide.trailing[0]["first"] + 1] == typed.keys[:wide.trailing[0]["first"] + 1])
    tp = lambda t: "A" if t % 2 else "B"  # noqa: E731

    def ev(*rows):
        return [{"turn": t, "actor": a, "kind": kd, "text": "", **({"card": c} if c else {}), **extra} for t, a, kd, c, extra in rows]
    check("none when a card change stands between the draw and the concession",
          M.trailing_draws(ev((3, "A", "summon", None, {}), (3, "B", "draw", None, {}), (3, "A", "move", None, {}), (3, "B", "concede", None, {})), tp) == [])
    check("none with no concession", M.trailing_draws(ev((3, "A", "summon", None, {}), (3, "B", "draw", None, {})), tp) == [])
    check("the walk stops at the turn's start: a draw typed in the turn before is no trailing draw",
          M.trailing_draws(ev((2, "B", "draw", None, {}), (3, "B", "concede", None, {})), tp) == [])
    check("a control change ends the walk", M.trailing_draws(ev((3, "B", "draw", None, {}), (3, "A", "note", "Sangan", {"control": (1, 1)}),
                                                                  (3, "B", "concede", None, {})), tp) == [])
    trooper_d = ev((3, "B", "move", "Card Trooper", {}), (3, "B", "draw", None, {}), (3, "B", "concede", None, {}))
    check("a draw of a card of the drawing player's that draws (its Card Trooper sent to the Graveyard) is not left out; without the card texts it would be",
          M.trailing_draws(trooper_d, tp, cards) == [] and M.trailing_draws(trooper_d, tp) == [1])
    check("nor after its Reckless Greed, nor after the turn player's Dark Bribe (the opponent draws)",
          M.trailing_draws(ev((3, "B", "activate", "Reckless Greed", {}), (3, "B", "draw", None, {}), (3, "B", "draw", None, {}), (3, "B", "concede", None, {})), tp, cards) == []
          and M.trailing_draws(ev((3, "A", "activate", "Dark Bribe", {}), (3, "B", "draw", None, {}), (3, "B", "concede", None, {})), tp, cards) == [])
    check("still left out after the turn player's own Card Trooper (its draw is that player's)",
          M.trailing_draws(ev((3, "A", "move", "Card Trooper", {}), (3, "A", "attack", "Sangan", {}), (3, "B", "draw", None, {}), (3, "B", "concede", None, {})), tp, cards) == [2])
    check("read_shortcuts.last_action sees a control change: a Spell sent from the hand before one is read as activated",
          last.shortcut_lines.get("spell_from_hand") == 1, str(last.shortcut_lines))
    no_control = M.Game(L.read(LAST_LOG.replace("[0:08] A: Moved Card Trooper from M-1 to M2-1\n", ""))[0], 1, small, cards, shortcuts=True)
    check("without the control change the send is the turn's last action, not read", not no_control.shortcut_lines.get("spell_from_hand"), str(no_control.shortcut_lines))

    def decision(index, turn, evidence):
        return {"script_index": index, "player": "A", "seat": 0, "turn": turn, "phase": "main1", "msg": "select_idlecmd", "options": ["00aa", "00bb"],
                "chosen": 0, "events": [], "evidence": evidence, "evidence_event": None, "think_seconds": None, "shortcut_reading": False}

    m = M.Matcher(wide, None, [], [])
    m.used = []
    for followed, want in ((False, [("result", False), ("only_follows", False), ("line", False), ("none", False)]),
                           (True, [("result", False), ("inferred", True), ("line", True), ("none", True)])):
        m.decisions = [decision(1, 2, "result"), decision(3, 3, "only_follows"), decision(5, 3, "line"), decision(7, 3, "none")]
        m.steps = [(1, "select_idlecmd", 2, False, 0, 1), (3, "select_idlecmd", 3, False, 1, 2), (5, "select_idlecmd", 3, False, 2, 3), (7, "select_card", 3, False, 3, 3)]
        m.result = {"followed": followed}
        taken = {r["turn"] for r in M.readings_taken(m, wide) if r["kind"] == "trailing_draw"}
        before = established_on_written(m.decisions, wide.events, taken)
        m.mark_inferred()
        got = [(d["evidence"], d["shortcut_reading"]) for d in m.decisions]
        if followed:
            check("followed: the draws left out are taken and listed (readings_taken)", [r["line"] for r in M.readings_taken(m, wide)] == ["Drew Treeborn Frog", "Drew Dark Hole"])
            check("followed: in the draws' turn result and only_follows become inferred, a line and a none stay, all carry shortcut_reading; an earlier turn's keep theirs",
                  got == want, str(got))
            check("established_on_written counts an established result in that turn before mark_inferred, none after",
                  before == 1 and established_on_written(m.decisions, wide.events, taken) == 0, f"{before}")
        else:
            check("not followed: the draws are not taken, no decision changes", got == want and M.readings_taken(m, wide) == [], str(got))
    # 4. the end of a conceded duel the engine reaches by itself: the winner must be the player who did not give up
    m = M.Matcher(typed, None, [], [])
    check("the log's player who gives up is known", typed.gave_up == "B" and typed.winner is None)
    check("an engine end won by the player who did not give up follows; one won by the player who gives up is refused",
          m.judge({"status": "OVER", "winner": A}, typed.n)[0] == 0 and m.judge({"status": "OVER", "winner": B}, typed.n)[0] == 9)
    done = types.SimpleNamespace(result={"followed": True})
    check("such an end is reported: duel_ended_by_the_engine, with who won and who gave up in the log",
          M.engine_end(done, typed, {"status": "OVER", "winner": A}, None) == {"duel_ended_by_the_engine": True,
                                                                              "duel_end_by_the_engine": {"winner": "A", "gives_up_in_the_log": "B"}})
    check("not when the engine's duel goes on, nor when it ended on a reading, nor when not followed",
          M.engine_end(done, typed, {"status": "OK"}, None)["duel_ended_by_the_engine"] is False
          and M.engine_end(done, typed, {"status": "OVER", "winner": A}, {"line": "x"})["duel_ended_by_the_engine"] is False
          and M.engine_end(types.SimpleNamespace(result={"followed": False}), typed, None, None)["duel_ended_by_the_engine"] is None)
    print(f"{fails} failures (readers)")
    return 1 if fails else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=240)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cap", type=int, default=160, help="decisions of the original at most")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--drop-declared", type=float, default=0.0, help="share of 'Declared effect' lines left out of the logs (seeded)")
    parser.add_argument("--shortcuts", action="store_true", help="steer the originals toward the plays people shortcut and rewrite the logs as people type them")
    parser.add_argument("--unit", action="store_true", help="check read_shortcuts on a small written log; no engine")
    args = parser.parse_args()
    if args.unit:
        return unit_shortcuts()
    if args.workers > 4:
        raise SystemExit("at most 4 processes")
    if args.shortcuts and args.drop_declared:
        raise SystemExit("--shortcuts and --drop-declared are run apart")
    out = OUT if not args.drop_declared else OUT.parent / f"match-drop{round(100 * args.drop_declared)}"
    if args.shortcuts:
        out = OUT.parent / "match-shortcuts"
    out.mkdir(parents=True, exist_ok=True)
    empty = OUT / "empty.txt"
    empty.write_text("")
    _, _, reg = P.prepare(empty)
    names = sorted(line.split()[0] for line in Path(reg).read_text().splitlines())
    lists = {}
    for line in Path(reg).read_text().splitlines():
        name, path = line.split()
        z = M.read_ydk(path)
        lists[name] = {"main": z["main"], "extra": z["extra"]}
    jobs = []
    for g in range(args.first, args.first + args.games):
        d0 = names[g % len(names)]
        d1 = names[(g + 1 + (g // len(names)) % (len(names) - 1)) % len(names)]
        jobs.append((g, d0, d1, args.cap, reg, lists, args.drop_declared, str(out), args.shortcuts))
    t0 = time.time()
    rows = []
    with open(out / "results.jsonl", "w") as f, ProcessPoolExecutor(args.workers) as pool:
        for row in pool.map(one_game, jobs):
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
    outcomes = Counter(r["outcome"] for r in rows)
    classes = Counter(r.get("class", r["outcome"]) for r in rows)
    exact_by_class = Counter(r.get("class") for r in rows if r["outcome"] == "followed")
    decisions = Counter()
    for r in rows:
        decisions.update(r.get("decisions", {}))
    failures = Counter(f"{r.get('status')}: {r.get('failure_class')}" for r in rows if r["outcome"] == "not followed")
    evidence, by_evidence, exceptions = Counter(), Counter(), []
    for r in rows:
        evidence.update(r.get("evidence") or {})
        by_evidence.update(r.get("decisions_by_evidence") or {})
        exceptions += r.get("evidence_exceptions") or []
    est = {k: v for k, v in by_evidence.items() if not k.startswith("none ")}
    est_total = sum(est.values())
    est_equal = sum(v for k, v in est.items() if not k.endswith(" different"))
    share = est_equal / est_total if est_total else 1.0
    clean = classes.get(M.CLEAN, 0)
    breaks = [{"game": r["game"], "breaks": r["final_breaks"], "difference": r.get("final_difference")} for r in rows
              if r.get("class") == M.CLEAN and r.get("final_breaks")]
    floor = 0 if args.shortcuts else CLEAN_FLOOR.get(args.drop_declared, 0)
    verdict = []
    line_from_shortcut = sum(r.get("line_evidence_from_a_shortcut_line") or 0 for r in rows)
    if line_from_shortcut:
        verdict.append(f"{line_from_shortcut} decisions established as a line by a line read as a shortcut")
    inside = Counter()
    for r in rows:
        inside.update(r.get("reading_decisions_by_evidence") or {})
    stated = sum(r.get("established_on_a_written_out_event") or 0 for r in rows)
    if stated:
        verdict.append(f"{stated} decisions established (line, result or only_follows) on an event written out for a line read as a shortcut")
    outside = sum(r.get("inferred_outside_a_reading") or 0 for r in rows)
    if outside:
        verdict.append(f"{outside} decisions inferred outside any reading")
    if breaks:
        verdict.append(f"{len(breaks)} clean games end in other cards, life points or battle positions than the original")
    if share < SHARE_FLOOR:
        verdict.append(f"established decisions equal to the original's: {share:.4f} < {SHARE_FLOOR}")
    if clean < floor:
        verdict.append(f"clean games {clean} < floor {floor}")
    rewritten, taken = Counter(), Counter()
    for r in rows:
        rewritten.update(r.get("lines_rewritten") or {})
        taken.update((r.get("shortcut_readings") or {}).get("taken_by_kind") or {})
    with_lines = [r for r in rows if r.get("lines_rewritten")]
    second = [r for r in rows if r.get("shortcut_readings") is not None]
    shortcut_summary = {"lines_rewritten_by_kind": dict(rewritten), "games_with_a_rewritten_line": len(with_lines),
                        "rewritten_games_clean": sum(1 for r in with_lines if r.get("class") == M.CLEAN),
                        "rewritten_games_clean_and_ending_in_the_originals_state": sum(1 for r in with_lines if r.get("class") == M.CLEAN and r["outcome"] == "followed"),
                        "games_reported_from_the_second_search": len(second),
                        "second_search_games_clean": sum(1 for r in second if r.get("class") == M.CLEAN),
                        "readings_taken_by_kind": dict(taken), "line_evidence_from_a_shortcut_line": line_from_shortcut,
                        "established_on_a_written_out_event": stated,
                        "decisions_inside_a_reading_by_evidence": dict(inside),
                        "inferred_decisions_against_the_original": {k: v for k, v in sorted(by_evidence.items()) if k.startswith("inferred ")}} if args.shortcuts else None
    summary = {"verdict": "FAIL" if verdict else "pass", "broken": verdict, "drop_declared": args.drop_declared, "shortcuts": shortcut_summary,
               "declared_lines_dropped": sum(r.get("declared_lines_dropped", 0) for r in rows),
               "evidence": dict(evidence), "aligned_decisions_by_evidence": dict(sorted(by_evidence.items())),
               "established_equal_share": round(share, 5), "established_aligned": est_total, "established_different": est_total - est_equal,
               "evidence_exceptions": exceptions, "clean_final_breaks": breaks, "clean_floor": floor,
               "games": len(rows), "lists": len({r["deck0"] for r in rows} | {r["deck1"] for r in rows}), "classes": dict(classes),
               "exact_final_state_by_class": dict(exact_by_class), "outcomes": dict(outcomes),
               "followed_to_end_same_state": outcomes.get("followed", 0), "original_decisions_with_choice": sum(r.get("multi_option_decisions", 0) for r in rows),
               "decisions_in_followed_games": dict(decisions), "failures_by_class": dict(failures),
               "games_ended_by_a_win": sum(1 for r in rows if r.get("over")), "unread_lines": sum(r.get("unread", 0) for r in rows),
               "tracker_anomalies": sum(r.get("tracker_anomalies", 0) for r in rows), "seeds_needed": sum(r.get("seeds_needed", 0) for r in rows),
               "engine_steps": sum(r.get("engine_steps", 0) for r in rows), "minutes": round((time.time() - t0) / 60, 1),
               "not_followed": [{k: r.get(k) for k in ("game", "deck0", "deck1", "outcome", "status", "failure_class", "failure_event", "ptr", "events", "final_difference")} for r in rows
                                if r["outcome"] != "followed"][:60]}
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 1 if verdict else 0


if __name__ == "__main__":
    raise SystemExit(main())
