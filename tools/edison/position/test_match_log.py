#!/usr/bin/env python3
"""The matcher's self-test on our own games: does match_log.py recover a duel from a log of it?

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/test_match_log.py [--games 240] [--workers 4] [--cap 160]
        [--drop-declared 0.3]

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
def play_original(serve, deck0, deck1, seed, cap, lists):
    """A seeded random duel through serve: [(state before, option, state after)], cut after the last step that moved a card."""
    rng = random.Random(seed)
    serve(f"seed {seed}")
    serve(f"decks {deck0} {deck1}")
    for seat, name in enumerate((deck0, deck1)):
        order = list(lists[name]["main"])
        rng.shuffle(order)
        serve(f"order {seat} " + " ".join(map(str, order)))
    st = serve("state")
    steps = []
    while st["status"] == "OK" and len(steps) < cap:
        i = rng.randrange(len(st["options"]))
        out = serve(f"play {i} {st['options'][i]['row']}")
        if not out.get("ok"):
            raise SystemExit(f"original refused its own play: {out}")
        after = serve("state")
        steps.append((st, i, after))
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
    here = out / f"game-{game}"
    here.mkdir(parents=True, exist_ok=True)
    cards = M.CARDS()
    t0 = time.time()
    seed = SEED + game
    with P.Serve(reg) as serve:
        steps = play_original(serve, deck0, deck1, seed, cap, lists_by_name)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=240)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cap", type=int, default=160, help="decisions of the original at most")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--drop-declared", type=float, default=0.0, help="share of 'Declared effect' lines left out of the logs (seeded)")
    args = parser.parse_args()
    if args.workers > 4:
        raise SystemExit("at most 4 processes")
    out = OUT if not args.drop_declared else OUT.parent / f"match-drop{round(100 * args.drop_declared)}"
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
        jobs.append((g, d0, d1, args.cap, reg, lists, args.drop_declared, str(out)))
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
    floor = CLEAN_FLOOR.get(args.drop_declared, 0)
    verdict = []
    if breaks:
        verdict.append(f"{len(breaks)} clean games end in other cards, life points or battle positions than the original")
    if share < SHARE_FLOOR:
        verdict.append(f"established decisions equal to the original's: {share:.4f} < {SHARE_FLOOR}")
    if clean < floor:
        verdict.append(f"clean games {clean} < floor {floor}")
    summary = {"verdict": "FAIL" if verdict else "pass", "broken": verdict, "drop_declared": args.drop_declared,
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
