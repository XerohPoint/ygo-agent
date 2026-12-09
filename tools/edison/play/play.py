#!/usr/bin/env python3
"""A live duel between a person and the networks, on the position loader's true duel, recorded as a loader script.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/play/play.py selfplay --decks frog_monarch blackwing [--games 2] [--view-seat 0]

This module is the game: it starts `edison_play`, deals both Decks, asks the networks for the moves of their seat, and
turns what the person's seat may know into a view and a list of events. board.py serves it to a browser. `selfplay`
plays whole games with the networks on both seats and checks the views on the way, as a test of everything here.

Hidden information. The binary's `view SEAT` is the only source of what a person is shown, and it names a card only
where that seat may know it (edison_play.cpp states the rule). Nothing else from the binary reaches the person: `rank`
answers, option rows of the networks' seat and the Deck orders stay in this process and in the game's record. Events
are differences between two views of the person's seat, so an event cannot name a card the views do not.

The record (EDISON_PLAY_OUT, default /home/mada/ygo-agent/build/edison-play/games/<start time>-<n>/, never committed):
  game.script       decks, both Deck orders, the start seed and every `play INDEX HEXROW`: `position.py show` replays it
  decisions.jsonl   one line a decision: seat, who chose, the options' rows, the choice; for the networks each one's
                    probabilities, for the person the seconds taken and the words shown
  notes.jsonl       what the person wrote during the game, with the decision it was written at
  meta.json         lists, seats, seeds, networks, the binary's and this file's hashes, the result

Seeds: start seeds 98200000-98299999, Deck orders from Python's random.Random(order_seed) with order_seed recorded.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/edison/position"))
import position as P  # noqa: E402

BIN = Path(os.environ.get("EDISON_PLAY_BIN") or ROOT / "build/edison-play/edison_play")
OUT = Path(os.environ.get("EDISON_PLAY_OUT") or "/home/mada/ygo-agent/build/edison-play")
SEEDS = (98200000, 98299999)
ROUND = 7
FACE_UP = 5  # POS_FACEUP_ATTACK | POS_FACEUP_DEFENSE
POSITION = {1: "ATK", 2: "face-down ATK", 4: "DEF", 8: "face-down DEF"}
PHASE = {"draw": "Draw Phase", "standby": "Standby Phase", "main1": "Main Phase 1", "battle": "Battle Phase", "main2": "Main Phase 2", "end": "End Phase"}
PLACE = {"h": "hand", "m": "monsters", "s": "spells", "g": "grave", "r": "removed", "x": "extra"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Engine:
    """`edison_play` on the registry's lists with a round's three networks loaded. One process holds one duel."""

    def __init__(self, nice=False):
        # The networks' files are exported into this tool's own folder, and the export and the binary's reading of them
        # are held under one lock: the exporter rewrites a file in place, and a reader in another process would see half.
        import fcntl
        OUT.mkdir(parents=True, exist_ok=True)
        self._lock = open(OUT / "nets.lock", "w")
        fcntl.flock(self._lock, fcntl.LOCK_EX)
        try:
            self._start(nice)
        finally:
            fcntl.flock(self._lock, fcntl.LOCK_UN)
            self._lock.close()

    def _start(self, nice):
        P.T.native(OUT / f"nets-round{ROUND}", ROUND)
        self.nets = [f"n{P.T.L.NUMBER[ROUND]}{k}" for k in P.T.B.OPTIMIZERS]
        registry = P.decks.registry()
        text = "".join(f"{k} {Path(v).resolve()}\n" for k, v in sorted(registry.items()))
        reg = OUT / f"registry-{hashlib.sha256(text.encode()).hexdigest()[:8]}.txt"
        OUT.mkdir(parents=True, exist_ok=True)
        if not reg.exists() or reg.read_text() != text:
            tmp = reg.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(text)
            tmp.replace(reg)
        self.registry = {k: Path(v) for k, v in registry.items()}
        argv = [str(BIN), "--root", str(ROOT), "--registry", str(reg), *P.sc.net_args(self.nets), "--codes-sha", P.sc.CODES_SHA, *P.sc.CODE_ARGS]
        if nice:
            argv = ["nice", "-n", "19", *argv]
        self.identity = {"binary_sha256": sha(BIN), "nets": {n: P.sc.PARAMS_SHA[n] for n in self.nets}, "round": ROUND, "codes_sha256": P.sc.CODES_SHA}
        self.proc = subprocess.Popen(argv, cwd=ROOT / "scripts", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self("ready?")  # answered (as an unknown op) only once the networks are loaded

    def __call__(self, line):
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        out = self.proc.stdout.readline()
        if not out:
            raise RuntimeError(f"edison_play died on '{line.split()[0]}': {self.proc.stderr.read()[-2000:]}")
        return json.loads(out)

    def close(self):
        if self.proc.poll() is None:
            try:
                self("quit")
            except (RuntimeError, BrokenPipeError):
                pass
            self.proc.wait(timeout=30)


# ---------------------------------------------------------------- words for a person, from a view only
def zone(kind, seq):
    return "Field Zone" if kind == "S" and seq == 5 else f"{kind}-{seq + 1}"


def whose(p, viewer, cap=False):
    w = "your" if p == viewer else "the opponent's"
    return w.capitalize() if cap else w


def who(p, viewer):
    return "You" if p == viewer else "Opponent"


def cards_of(view):
    """Every card the view shows, as {id: (seat, place, seq, pos, code)} for named cards, and the unnamed ones as a
    set of (seat, place, seq, pos)."""
    named, unnamed = {}, set()
    for p, s in enumerate(view["seats"]):
        for place in ("hand", "monsters", "spells", "grave", "removed", "extra"):
            for c in s.get(place, []):
                if c["code"] is None:
                    unnamed.add((p, place, c["seq"], c["pos"]))
                else:
                    named[c["id"]] = (p, place, c["seq"], c["pos"], c["code"])
    return named, unnamed


def spot(p, place, seq, viewer):
    if place == "monsters":
        return f"{whose(p, viewer)} {zone('M', seq)}"
    if place == "spells":
        return f"{whose(p, viewer)} {zone('S', seq)}"
    return {"hand": f"{whose(p, viewer)} hand", "grave": f"{whose(p, viewer)} Graveyard", "removed": "the banished cards", "extra": f"{whose(p, viewer)} Extra Deck",
            "deck": f"{whose(p, viewer)} Deck"}.get(place, "another place")


def shown_card(entry, viewer, names):
    """Words for a {controller, place, card} of a view (an attacker, a target)."""
    c, p = entry["card"], entry["controller"]
    place = {"mzone": "monsters", "szone": "spells"}.get(entry["place"], entry["place"])
    if c["code"] is not None:
        return f"{names.get(c['code'], c['code'])} ({spot(p, place, c['seq'], viewer)})" if place in ("monsters", "spells") else f"{names.get(c['code'], c['code'])} in {spot(p, place, c['seq'], viewer)}"
    if place == "monsters":
        return f"the face-down monster in {whose(p, viewer)} {zone('M', c['seq'])}"
    if place == "spells":
        return f"the set card in {whose(p, viewer)} {zone('S', c['seq'])}"
    return f"a card in {spot(p, place, c['seq'], viewer)}"


def events(before, after, viewer, names):
    """What changed between two views of one seat, as lines. Built from the views alone."""
    out = []
    if after["status"] == "OVER":
        w = after["winner"]
        return [("The duel is over: " + ("you win." if w == viewer else "the opponent wins." if w in (0, 1) else "no winner."))]
    if before is None or before["status"] != "OK":
        return out
    name = lambda code: names.get(code, str(code))  # noqa: E731
    if after["turn"] != before["turn"]:
        out.append(f"— Turn {after['turn']}: {whose(after['turn_player'], viewer)} turn —")
    if after["phase"] != before["phase"] or after["turn"] != before["turn"]:
        out.append(PHASE.get(after["phase"], after["phase"]) + ".")
    was, was_unnamed = cards_of(before)
    now, now_unnamed = cards_of(after)
    for cid, (p, place, seq, pos, code) in now.items():
        old = was.get(cid)
        if old is None:
            # A card the viewer could not name before: drawn or searched by the viewer, or the opponent's card now public.
            if place == "hand":
                out.append(f"{who(p, viewer)} " + ("added " if p == viewer else "showed ") + f"{name(code)}" + (" to your hand." if p == viewer else " in the hand."))
            elif place == "monsters":
                out.append(f"{who(p, viewer)}: {name(code)} appears in {zone('M', seq)} ({POSITION.get(pos, pos)}).")
            elif place == "spells":
                out.append(f"{who(p, viewer)}: {name(code)} is face-up in {zone('S', seq)}." if pos & FACE_UP else f"{who(p, viewer)}: {name(code)} is known in {zone('S', seq)} (set).")
            elif place == "grave":
                out.append(f"{name(code)} goes to {whose(p, viewer)} Graveyard.")
            elif place == "removed":
                out.append(f"{name(code)} is banished ({whose(p, viewer)}).")
            continue
        op, oplace, oseq, opos, _ = old
        if (op, oplace) == (p, place):
            if place in ("monsters", "spells") and pos != opos:
                if not (opos & FACE_UP) and pos & FACE_UP:
                    out.append(f"{name(code)} in {spot(p, place, seq, viewer)} is turned face-up ({POSITION.get(pos, pos)}).")
                elif opos & FACE_UP and not (pos & FACE_UP):
                    out.append(f"{name(code)} in {spot(p, place, seq, viewer)} is turned face-down.")
                else:
                    out.append(f"{name(code)} in {spot(p, place, seq, viewer)} changes to {POSITION.get(pos, pos)}.")
            elif place in ("monsters", "spells") and seq != oseq:
                out.append(f"{name(code)} moves to {spot(p, place, seq, viewer)}.")
            continue
        src = spot(op, oplace, oseq, viewer)
        if place == "monsters":
            verb = "is Set" if not (pos & FACE_UP) else "is Summoned" if oplace != "monsters" else "moves"
            out.append(f"{who(p, viewer)}: {name(code)} {verb} from {src} to {zone('M', seq)} ({POSITION.get(pos, pos)}).")
        elif place == "spells":
            verb = "is Set" if not (pos & FACE_UP) else "is activated" if oplace == "hand" else "is placed"
            out.append(f"{who(p, viewer)}: {name(code)} {verb} from {src} in {zone('S', seq)}.")
        elif place == "grave":
            out.append(f"{name(code)} goes from {src} to {whose(p, viewer)} Graveyard.")
        elif place == "removed":
            out.append(f"{name(code)} is banished from {src}.")
        elif place == "hand":
            out.append(f"{name(code)} returns from {src} to {whose(p, viewer)} hand.")
        elif place == "extra":
            out.append(f"{name(code)} returns from {src} to {whose(p, viewer)} Extra Deck.")
    for cid, (p, place, seq, pos, code) in was.items():
        if cid not in now:
            out.append(f"{name(code)} leaves {spot(p, place, seq, viewer)}" + (" (returned to the Deck, or no longer known)." if place != "monsters" and place != "spells" else "."))
    for (p, place, seq, pos) in sorted(now_unnamed - was_unnamed):
        if place == "monsters":
            out.append(f"{who(p, viewer)}: a monster is face-down in {zone('M', seq)} ({POSITION.get(pos, pos)}).")
        elif place == "spells":
            out.append(f"{who(p, viewer)}: a card is set in {zone('S', seq)}.")
        elif place == "removed":
            out.append(f"{who(p, viewer)}: a card is banished face-down.")
    for p in (0, 1):
        a, b = before["seats"][p], after["seats"][p]
        if p != viewer and a["hand_count"] != b["hand_count"]:
            out.append(f"Opponent's hand: {a['hand_count']} → {b['hand_count']} cards.")
        if a["deck_count"] != b["deck_count"]:
            out.append(f"{whose(p, viewer, cap=True)} Deck: {a['deck_count']} → {b['deck_count']} cards.")
        if before["lp"][p] != after["lp"][p]:
            d = after["lp"][p] - before["lp"][p]
            out.append(f"{who(p, viewer)} " + ("lose" if d < 0 else "gain") + ("" if p == viewer else "s") + f" {abs(d)} life points ({after['lp'][p]}).")
    if len(after["chain"]) > len(before["chain"]) or (after["chain"] and after["chain"] != before["chain"] and len(after["chain"]) == len(before["chain"])):
        for link in after["chain"][len(before["chain"]) if len(after["chain"]) > len(before["chain"]) else 0:]:
            line = f"{who(link['player'], viewer)} activate" + ("" if link["player"] == viewer else "s") + f" {name(link['code']) if link['code'] else 'an effect'}"
            if link["targets"]:
                line += ", targeting " + " and ".join(shown_card(t, viewer, names) for t in link["targets"])
            out.append(line + ".")
    if after["attack"] and after["attack"] != before["attack"]:
        atk, target = after["attack"]["attacker"], after["attack"]["target"]
        out.append(f"{shown_card(atk, viewer, names)} attacks " + (shown_card(target, viewer, names) if target else "directly") + ".")
    return out


def option_place(spec, seat):
    """Where an option's card is, from its spec: (controller, place, seq) or None. Places are public."""
    if not spec:
        return None
    ctrl, rest = seat, spec
    if rest.startswith("o"):
        ctrl, rest = 1 - seat, rest[1:]
    m = re.fullmatch(r"([hmsgrx]?)(\d+)([a-z]?)", rest)
    if not m or m[3]:
        return None
    return (ctrl, PLACE.get(m[1], "deck"), int(m[2]) - 1)


_STRINGS = {}


def description(o, by_id_code):
    """The effect or question an option names, as the card's own text for it (texts.str1..16) or the table's own
    prompt text (ygopro.h's system strings). None when the option names neither."""
    effect = o.get("effect", -1)
    if effect <= 0:
        return None
    row = bytes.fromhex(o["row"])
    code = by_id_code.get(row[1] * 256 + row[2])
    if not _STRINGS:
        _STRINGS["system"] = {int(m[1]): m[2] for m in re.finditer(r'^\s*\{(\d+), "((?:[^"\\]|\\.)*)"\},?\s*$', (ROOT / "ygoenv/ygoenv/ygopro/ygopro.h").read_text(), re.M)}
        import sqlite3
        db = sqlite3.connect(P.decks.DB)
        _STRINGS["cards"] = {r[0]: r[1:] for r in db.execute("select id, " + ", ".join(f"str{i}" for i in range(1, 17)) + " from texts")}
    if effect >= 10010 and code in _STRINGS["cards"] and effect - 10010 < 16:
        return _STRINGS["cards"][code][effect - 10010] or None
    if effect < 10010:
        return _STRINGS["system"].get(effect)
    return None


SIMPLE = {"Cancel chain": "Pass (do not respond)", "Cancel effect yes/no": "No", "Cancel yes/no": "No", "Finish selecting": "Done selecting"}


def place_words(n):
    return f"Monster Zone {n}" if 1 <= n <= 5 else f"Spell & Trap Zone {n - 7}" if 8 <= n <= 12 else "Field Zone" if n == 13 else f"zone {n}"


def option_words(view, o, names, by_id, by_id_code=None):
    """One option of the viewer's own decision in words. The row is the viewer's own observation; the code is given by
    the view only for a card the viewer may know."""
    import rank_position as RP
    import review as R
    words = R.reworded(RP.describe(o["row"], by_id))
    words = SIMPLE.get(words, words)
    if view["msg"] == "select_place" and o.get("place"):
        return place_words(o["place"])
    said = description(o, by_id_code) if by_id_code else None
    if said and "%" in said:  # a table string with blanks to fill: the plain words say it better
        said = None
    if said and view["msg"] in ("select_yesno", "select_effectyn") and words != "No":
        words = f"Yes: {said}"
    elif said and view["msg"] == "select_option":
        words = said
    elif said and said not in ("default",) and view["msg"] in ("select_idlecmd", "select_chain", "select_battlecmd") and words.startswith("Activate"):
        words = f"{words} [{said}]"
    at = option_place(o["spec"], view["seat"])
    if at is None:
        return words
    ctrl, place, seq = at
    viewer = view["viewer"]
    if o["code"] is None:
        where = {"monsters": f"the face-down monster in {whose(ctrl, viewer)} {zone('M', seq)}", "spells": f"the set card in {whose(ctrl, viewer)} {zone('S', seq)}",
                 "hand": f"a card in {whose(ctrl, viewer)} hand", "removed": f"{whose(ctrl, viewer)} face-down banished card"}.get(place, f"a card in {whose(ctrl, viewer)} {place}")
        return f"{words} — {where}" if where not in words else words
    card = names.get(o["code"], str(o["code"]))
    where = {"monsters": f"{whose(ctrl, viewer)} {zone('M', seq)}", "spells": f"{whose(ctrl, viewer)} {zone('S', seq)}", "hand": f"{whose(ctrl, viewer)} hand",
             "grave": f"{whose(ctrl, viewer)} Graveyard", "removed": "banished", "extra": f"{whose(ctrl, viewer)} Extra Deck", "deck": f"{whose(ctrl, viewer)} Deck"}[place]
    if card not in words:
        words = f"{words}: {card}" if words else card
    return f"{words} ({where})"


# ---------------------------------------------------------------- one game
class Game:
    def __init__(self, engine, decks, person=None, order_seed=None, start_seed=None, search=None, out=None, names=None, by_id=None):
        self.e, self.decks, self.person, self.search = engine, list(decks), person, search
        self.names = names or P.names_by_code()
        self.by_id = by_id or P.names_by_id()
        self.by_id_code = {cid: meta["code"] for cid, meta in P.decks.card_metadata().items()}
        self.order_seed = order_seed if order_seed is not None else random.SystemRandom().randrange(1 << 62)
        self.start_seed = start_seed if start_seed is not None else random.Random(self.order_seed).randrange(SEEDS[0], SEEDS[1] + 1)
        if not SEEDS[0] <= self.start_seed <= SEEDS[1]:
            raise ValueError(f"start seeds stay in {SEEDS[0]}-{SEEDS[1]}")
        self.lines, self.decisions, self.notes, self.log = [], [], [], []
        self.view, self.over, self.void, self.asked_at = None, False, None, None
        self.own = 0  # the person's own decisions so far: the only count of decisions the person is given
        self.out = out
        rng = random.Random(self.order_seed)
        self._do(f"decks {self.decks[0]} {self.decks[1]}")
        for seat in (0, 1):
            main = list(P.decks.parse_ydk(self.e.registry[self.decks[seat]].read_text())["main"])
            rng.shuffle(main)
            self._do(f"order {seat} " + " ".join(str(c) for c in main))
        self._do(f"seed {self.start_seed}")
        # The person chooses which card to discard for hand size at the end of their turn. The networks' seat keeps the
        # rule of every game they were trained on: the environment discards at random.
        if self.person is not None:
            self._do(f"discard_choice {self.person}")
        self._look(first=True)

    def _do(self, line):
        got = self.e(line)
        if not got.get("ok"):
            if got.get("void"):
                self.void, self.over = got.get("error") or got.get("refused"), True
                self.log.append("The engine failed on this move. The game is void and ends here.")
                self.save()
            raise RuntimeError(f"{line.split()[0]}: {got.get('refused') or got.get('error')}")
        self.lines.append(line)
        return got

    def _look(self, first=False):
        """Read the person's view (or seat 0's when the networks play both seats) and log what changed."""
        seat = self.person if self.person is not None else 0
        view = self.e(f"view {seat}")
        if first and view["status"] == "OK":
            self.log.append(f"— Turn {view['turn']}: {whose(view['turn_player'], seat)} turn —")
        self.log += events(self.view, view, seat, self.names)
        self.view = view
        if view["status"] == "OVER":
            self.over = True
        return view

    def to_act(self):
        """'person', 'networks' or None when the duel is over."""
        if self.over:
            return None
        if self.person is not None and self.view["seat"] == self.person:
            return "person"
        return "networks"

    def options(self):
        """The person's options in words, when the person is to act."""
        if self.to_act() != "person":
            return []
        out = []
        for i, o in enumerate(self.view["options"]):
            at = option_place(o["spec"], self.view["seat"])
            # A Deck card's place in the Deck is not the person's to know: the option says "your Deck" and no more.
            out.append({"index": i, "words": option_words(self.view, o, self.names, self.by_id, self.by_id_code), "code": o["code"],
                        "at": None if at is None else {"seat": at[0], "place": at[1], "seq": None if at[1] == "deck" else at[2]}})
        return out

    def _play(self, index, row, record):
        self._do(f"play {index} {row}")
        self.decisions.append(record)
        self._look()
        self.asked_at = time.time()
        self.save()

    def person_plays(self, index, auto=False):
        if self.to_act() != "person":
            raise ValueError("it is not the person's decision")
        opts = self.view["options"]
        if not 0 <= index < len(opts):
            raise ValueError("no such option")
        words = [o["words"] for o in self.options()]
        self.own += 1
        self._play(index, opts[index]["row"], {"n": len(self.decisions), "seat": self.person, "by": "person", "msg": self.view["msg"], "turn": self.view["turn"],
                                                 "phase": self.view["phase"], "rows": [o["row"] for o in opts], "words": words, "chosen": index, "auto": auto,
                                                 "seconds": None if self.asked_at is None or auto else round(time.time() - self.asked_at, 1)})

    def networks_play(self):
        """One decision of the networks' seat: the option the three networks give the highest mean probability, among
        those the repeat guard allows; or the search's choice when a search is asked for.

        One exception to the guard. The engine may ask a seat "respond?" twice with nothing changed in what the seat
        sees (two windows of one phase). The guard, made to stop loops, then takes away the pass it has already seen,
        and what is left is to activate something: in games between the networks that was 2.0% of all decisions, each
        a card or a cost spent because of the guard and not by the networks' choice. Passing a response window
        cannot loop, so here the networks pass again, as they did at the same sight a moment before."""
        if self.to_act() != "networks":
            raise ValueError("it is not the networks' decision")
        ranked = [self.e(f"rank {n}") for n in self.e.nets]
        for r in ranked:
            if not r.get("ok"):
                raise RuntimeError(f"rank: {r.get('refused') or r.get('error')}")
        first = ranked[0]
        count, allowed = len(first["logits"]), first["allowed"]
        probs = []
        for r in ranked:
            top = max(r["logits"])
            z = sum(math.exp(x - top) for x in r["logits"])
            probs.append([math.exp(x - top) / z for x in r["logits"]])
        mean = [sum(p[i] for p in probs) / len(probs) for i in range(count)]
        chosen = max(allowed, key=lambda i: mean[i])
        record = {"n": len(self.decisions), "seat": first["seat"], "by": "networks", "rows": first["rows"], "allowed": allowed,
                  "probabilities": {n: [round(x, 5) for x in p] for n, p in zip(self.e.nets, probs)}, "networks_top": chosen}
        again = self._pass_again(first["seat"], allowed)
        if again is not None:
            record["passed_again"] = True
            chosen = again
        elif self.search and count > 1:
            s = self.e(f"search {self.e.nets[0]} {self.search['budget']} {self.search['depth']} {self.search['candidates']} {self.search['seed'] + len(self.decisions)}")
            if not s.get("ok"):
                raise RuntimeError(f"search: {s.get('refused') or s.get('error')}")
            record["search"] = {k: s[k] for k in ("chosen", "greedy", "rollouts", "deals_ok", "deals_refused", "worlds_void", "means")}
            chosen = s["chosen"]
        record["chosen"] = chosen
        self._play(chosen, first["rows"][chosen], record)

    def _pass_again(self, seat, allowed):
        """The index of "pass" when this is a response prompt and the repeat guard has taken the pass away; else None."""
        import rank_position as RP
        view = self.view if self.view.get("seat") == seat and "options" in self.view else self.e(f"view {seat}")
        if view.get("msg") != "select_chain":
            return None
        for i, o in enumerate(view["options"]):
            if RP.describe(o["row"], self.by_id) == "Cancel chain":
                return i if i not in allowed else None
        return None

    def note(self, text):
        self.notes.append({"decision": len(self.decisions), "turn": self.view.get("turn") if self.view else None, "text": text, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
        self.save()

    def concede(self):
        """The person gives the game up. The engine has no such move: the game stops here and is recorded so."""
        self.conceded, self.over = True, True
        self.log.append("You conceded.")
        self.save()

    def result(self):
        if self.void:
            return {"over": True, "void": True}
        if getattr(self, "abandoned", False):
            return {"over": True, "abandoned": True}
        if getattr(self, "conceded", False):
            return {"over": True, "conceded_by": "person", "winner": None if self.person is None else 1 - self.person}
        if not self.over:
            return {"over": False}
        return {"over": True, "winner": self.view.get("winner"), "reason": self.view.get("reason"), "truncated": self.view.get("truncated")}

    def save(self):
        if self.out is None:
            return
        self.out.mkdir(parents=True, exist_ok=True)

        def put(name, text):
            tmp = self.out / (name + ".tmp")
            tmp.write_text(text)
            tmp.replace(self.out / name)

        put("game.script", "\n".join(self.lines) + "\n")
        put("decisions.jsonl", "".join(json.dumps(d) + "\n" for d in self.decisions))
        put("notes.jsonl", "".join(json.dumps(d) + "\n" for d in self.notes))
        put("meta.json", json.dumps({"decks": self.decks, "person_seat": self.person, "order_seed": self.order_seed, "start_seed": self.start_seed, "search": self.search,
                                     **self.e.identity, "play_py_sha256": sha(__file__), "result": self.result(), "void": self.void,
                                     "decisions": len(self.decisions)}, indent=1) + "\n")


# ---------------------------------------------------------------- self-play, as a test
def check_view(view, privileged_names=None):
    """A view's own consistency: every unnamed card has no id, no stats; counts are counts."""
    for p, s in enumerate(view["seats"]):
        for place in ("hand", "monsters", "spells", "grave", "removed", "extra"):
            for c in s.get(place, []):
                if c["code"] is None and set(c) != {"seq", "pos", "code"}:
                    raise AssertionError(f"an unnamed card carries more than its place: {sorted(c)}")
        if p != view["viewer"] and ("hand" in s or "extra" in s):
            raise AssertionError("the opponent's hand or Extra Deck is listed")


def selfplay(args):
    names, by_id = P.names_by_code(), P.names_by_id()
    for g in range(args.games):
        engine = Engine(nice=True)  # one process a duel: the binary holds one
        try:
            rng = random.Random(args.seed + g)
            game = Game(engine, args.decks if g % 2 == 0 else args.decks[::-1], person=None, order_seed=rng.randrange(1 << 62), names=names, by_id=by_id,
                        out=(OUT / "selfplay" / f"{args.seed + g}") if args.save else None)
            t, shown = time.time(), 0
            while not game.over and len(game.decisions) < 4000:
                for seat in (0, 1):
                    v = engine(f"view {seat}")
                    check_view(v)
                    if v["status"] == "OK" and v["seat"] == seat:
                        for o in v["options"]:
                            option_words(v, o, names, by_id, game.by_id_code)
                game.networks_play()
                if args.show and len(game.log) > shown:
                    print("\n".join(game.log[shown:]))
                    shown = len(game.log)
            print(f"game {g}: {game.decks[0]} v {game.decks[1]}: {game.result()} after {len(game.decisions)} decisions, {len(game.log)} log lines, {time.time() - t:.1f}s", flush=True)
        finally:
            engine.close()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("selfplay")
    p.add_argument("--decks", nargs=2, default=["frog_monarch", "blackwing"])
    p.add_argument("--games", type=int, default=2)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--show", action="store_true", help="print the event log as seat 0 sees it")
    p.add_argument("--save", action="store_true")
    args = parser.parse_args()
    return selfplay(args)


if __name__ == "__main__":
    sys.exit(main())
