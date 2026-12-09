#!/usr/bin/env python3
"""Turn a cleanly followed game into "what's the play?" review positions, with the answers kept apart.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/review.py MATCH_DIR --game N --out DIR
        [--count 20] [--round 7] [--types "Frog Monarch,Vayu Turbo"] [--budget 64 --depth 48 --max-candidates 4]
        [--decisions 3,11,21]

MATCH_DIR holds what match_log.py wrote for game N: gameN.script, gameN.decisions.jsonl, gameN.events.jsonl and
gameN.report.json, with the lists the script's `decks` line names (gameN-seat0.ydk and gameN-seat1.ydk beside it, or
registry lists), and meta.json if there is one (it gives the deck types; --types overrides, the registry names are the
fallback). A game is refused unless its report is "followed, life points equal throughout" and has a replay check (match_log.py
--check) that ended where the matcher did. DIR must be a place git ignores (checked in the repository that holds DIR): it
receives copies of the game's position scripts, so nothing from a real log is written where git would commit it.
--decisions makes positions for exactly those decision indexes (to compare with positions made before), instead of selecting.

Written into DIR:
  positions.md    for the reviewer, who answers before seeing anything else: each position as the acting player saw it
                  (own hand by name; both fields, face-down cards of the opponent as such; both Graveyards and banished;
                  own Extra Deck by name; counts of the opponent's hand, the opponent's Extra Deck and both Decks; life
                  points; revealed cards of the opponent's hand as the loader gives them), the question (for a card to
                  choose, the player's own action it follows, when the decisions just before say so: "just after
                  activating X"; the loader does not expose the engine's select hint), the last public events in
                  plain words, and the lettered options with equivalent ones merged. Nothing of what was played, nothing
                  from a network. The header says the reader is told both deck types, which the player may not have known.
  key.md          for afterwards: what the player did, how the log establishes it (evidence), think time (only when real:
                  evidence "line"), each network's probability for every merged option and their mean, each search's
                  ranking, whether the networks' and the search's top choices equal the player's, the flags
                  involves_unknown_card and list_assumed, and for select_chain and select_effectyn that the position is an
                  engine prompt the player never saw as a prompt (Dueling Book asks nothing).
  positions.json  everything in both, with the script line and the decision index, for a tool that scores answers.
  scripts/        each position's script (the game's script up to that decision) as rank and show were given it.

Options. `serve`'s state is privileged (its code names any card), so an option's card is placed by its spec first: it is
named only when the acting player sees that place (its own cards anywhere, its own Deck's when the decision offers them as
a search shows them, the opponent's face-up cards, the Graveyards); otherwise it is written by place ("the opponent's set
card in S-3", "a card in the opponent's hand"; alike ones get an ordinal, "(#2 of 3)"), and key.md alone says what it
was, marked as not known to the player then. Two options are one when their rows are equal but for the first byte (the
card's slot in the observation), they name the same card, and the cards are in the same place (same controller and
location: hand copies together, Deck copies together; never yours with the opponent's). When one name is in two places
among the options each says where ("Swap Frog from your Deck", "Swap Frog on your field"). Words alone do not merge
(two effects of one card read alike; such options get "(effect N)"); an option written by place is never merged.

Recent events are built from the structured events (gameN.events.jsonl, up to the last event an earlier decision's step
answered) by a rule per kind (say()): the acting player's own events name its cards; an opponent's card is named only
when the event shows it publicly (Summoned face-up, activated, its effect declared, sent to the Graveyard, banished
face-up, a face-up card moved, revealed); a draw, a Set, and a card moved between hidden places (hand, Deck, face-down)
are generic, and so is an opponent's event of a kind with no rule. A face-down card of the other side pointed at or
attacked is not named. Notes (piles viewed, chat) are left out.

Selecting the positions (the rule):
  1. Candidates: decisions of either player of the kinds select_idlecmd, select_battlecmd, select_chain, select_effectyn,
     select_card and select_tribute that the log establishes (match_log's evidence "line", "result" or "only_follows";
     those with "none" are dropped and counted, so a declined prompt is a candidate only when established), with at least
     two distinct merged options. Excluded and counted: every other kind (select_place: zone placement; select_position:
     battle position, which in this card pool is decided by the Summon itself and rarely by a choice worth reviewing;
     select_unselect_card, select_option and the rest), decisions with a single merged option, and confirmations: a
     select_effectyn or select_chain whose only activation is the card the same player chose to activate at the decision
     just before it (same turn and phase), which repeats a click already made. forced_by_log is not used to select: it is
     reported per position.
  2. Each candidate is ranked (below). It is "agreeing" when the networks' top choice, the merged option with the highest
     mean probability over the three networks, is the player's, and "differing" otherwise.
  3. --count positions: half (rounded down) agreeing and the rest differing; when one half has too few candidates the other
     fills the shortfall, and key.md says so. Within each half, spread over the turns: the turns take turns (round robin),
     each giving its candidate with the longest think_seconds first (a candidate without a real think time comes after);
     a turn whose best candidate thought longer goes first in each round. Ties are broken by a generator seeded with
     --seed (98095000).
  4. The positions are shown in the game's order, so the two halves are mixed and a later position cannot reveal an
     earlier one's answer to a reviewer who answers in order.

Checks, reported in positions.json and key.md and fatal if broken: each position is reached by replaying its script in a
process of its own (`serve` for every candidate, `show` again for each position shown) and its table hash equals the
decision's table_before; its options equal the decision's, row for row (and rank's too); and a mechanical name check
(name_check()) over the parts positions.md is made of, whatever built them: card names are matched whole and longest
first (a public "Kuriboh" cannot hide a hidden "Winged Kuriboh", nor is a hidden "Kuriboh" found inside a public "Winged
Kuriboh"); the view may name each card no more often than the player sees copies of it; the question and each option
only their own card, and only one the player sees or is offered; an event line only the cards its event showed, and an
opponent's hidden move none at all (so a hidden copy of a publicly known name is caught there). positions.md must be
made of exactly those parts.

Hidden information: the privileged ops (`order`, `top`, `seed`) build the true duel only. rank evaluates the acting seat's
own observation and searches from its view (position.py rank). The view text is built from `show`'s privileged board by
dropping what the acting player cannot see, and the check above tests it mechanically.

Seeds: 98095000 for the selection's ties; the search of the position for decision k uses 98095001 + k.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from collections import Counter, defaultdict  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import match_log as M  # noqa: E402
import position as P  # noqa: E402

RP = P.RP
KINDS = ("select_idlecmd", "select_battlecmd", "select_chain", "select_effectyn", "select_card", "select_tribute")
CLEAN = M.CLEAN
ESTABLISHED = ("line", "result", "only_follows")  # match_log's evidence classes that establish the player's choice
NONE = "evidence none (the log does not establish the choice)"
INFERRED = "evidence inferred (implied by a line match_log.py read as a shortcut, not stated by the log)"
PROMPTS = ("select_chain", "select_effectyn")  # engine prompts: Dueling Book asks nothing, so the player never saw them as prompts
SEED = 98095000
SEEDS = (98095000, 98095999)
EVENTS_SHOWN = 8
LOOK_AHEAD = 6  # events after the last one shown in which a chain prompt's own activation line is looked for
PHASES = {"draw": "Draw Phase", "standby": "Standby Phase", "main1": "Main Phase 1", "battle": "Battle Phase", "main2": "Main Phase 2", "end": "End Phase"}
ASK = {"select_idlecmd": "choose an action", "select_battlecmd": "choose a Battle Phase action",
       "select_chain": "chain to what has just happened, or not", "select_effectyn": "use an optional effect, or not",
       "select_card": "choose a card", "select_tribute": "choose a Tribute"}
POS = {1: "face-up attack", 2: "face-down attack", 4: "face-up defense", 8: "face-down defense"}
ACTIVATE = 8  # the act byte of an activation (rank_position.ACTS)
OWNER_FIELDS = ("number", "turn", "phase", "msg", "ask", "deciding", "opponent", "view", "recent_events", "options")  # what the reviewer may see first


def refuse_tracked(folder):
    """Only where git ignores it, in the repository that actually holds the folder (match_log.refuse_tracked)."""
    M.refuse_tracked(folder, why="review positions are made from games and stay out of the repository")


# ---------------------------------------------------------------------------------------------------------------- the game
def load(folder, number):
    folder = Path(folder).resolve()
    stem = f"game{number}"
    report = json.loads((folder / f"{stem}.report.json").read_text())
    if report.get("outcome") != CLEAN:
        raise SystemExit(f"{folder.name} game {number}: the report says '{report.get('outcome')}'; only a game {CLEAN} is reviewed")
    rc = report.get("replay_check")
    if not rc or rc.get("status") not in ("OK", "OVER") or rc.get("equal_to_matcher") is not True:
        raise SystemExit(f"{folder.name} game {number}: no replay check that ends where the matcher did ({rc}); run match_log.py with --check")
    events = [json.loads(x) for x in (folder / f"{stem}.events.jsonl").read_text().splitlines() if x.strip()]
    lines = (folder / f"{stem}.script").read_text().splitlines()
    decisions = [json.loads(x) for x in (folder / f"{stem}.decisions.jsonl").read_text().splitlines() if x.strip()]
    at = next(i for i, x in enumerate(lines) if P.words(x)[:1] == ["decks"])
    deck_words = P.words(lines[at])[1:]
    registry = P.decks.registry()
    paths = [(folder / w) if w.endswith(".ydk") else Path(registry[w]) for w in deck_words]
    lines[at] = "decks " + " ".join(str(p) if w.endswith(".ydk") else w for w, p in zip(deck_words, paths))
    extra = [P.decks.parse_ydk(p.read_text())["extra"] for p in paths]
    types = list(deck_words)
    meta = folder / "meta.json"
    if meta.exists():
        m = json.loads(meta.read_text())
        seat_player = {0: report.get("first") or "A"}
        seat_player[1] = "B" if seat_player[0] == "A" else "A"
        types = [((m.get("lists") or {}).get(seat_player[s]) or {}).get("type") or types[s] for s in (0, 1)]
    return {"folder": folder, "number": number, "report": report, "lines": lines, "decisions": decisions, "extra": extra, "types": types, "events": events}


def script_upto(lines, line):
    """The script before the decision's own `play` (1-based line), without the comment and seed that belong to that play."""
    body = lines[:line - 1]
    while body and (body[-1].lstrip().startswith("#") or P.words(body[-1])[:1] == ["seed"]):
        body.pop()
    return body


def events_before(ds, k, events):
    """The log's events before decision k: every event up to the last one an earlier decision's step answered (the
    decisions file gives the indexes; the events are read from gameN.events.jsonl), and then what the decision responds
    to: the other player's activations and declared effects that open the events decision k's own step answered, up to
    the first event of any other kind or of the deciding player (a chain prompt answers the line before it too).

    A chain prompt can also answer an activation the engine has already made whose log line a later decision's step
    answered: the other player's last decision since the deciding player's own was an activation, and no line shown says
    so. Then the first activation or declared-effect line of that card by the other player, within the next few events,
    is shown too. Such a line is public (it names a card being activated) and is of a step already played."""
    d = ds[k]
    upto = max((e for p in ds[:k] for e in p["events"]), default=-1)
    lead = []
    for x in d["events"]:
        e = events[x]
        if e["actor"] == d["player"] or e["kind"] not in ("activate", "effect"):
            break
        lead.append(e)
    if d["msg"] in PROMPTS and not lead:
        for m in range(k - 1, -1, -1):
            p = ds[m]
            if p["seat"] == d["seat"] or p["turn"] != d["turn"]:
                break
            row = bytes.fromhex(p["options"][p["chosen"]]["row"])
            if (M.ACTS[row[4]] if row[4] < len(M.ACTS) else "none") != "activate":
                continue
            words = p["options"][p["chosen"]]["words"]
            before = max((e for q in ds[:m] for e in q["events"]), default=-1)
            told = lambda e: e["actor"] != d["player"] and e["kind"] in ("activate", "effect") and e.get("card") and words.endswith(e["card"])  # noqa: E731
            if not any(told(e) for e in events[before + 1:upto + 1]):
                lead = [e for e in events[upto + 1:upto + 1 + LOOK_AHEAD] if told(e)][:1]
            break
    return events[:upto + 1] + lead


# ---------------------------------------------------------------------------------------------------------------- options
def card_id(row):
    b = bytes.fromhex(row)
    return b[1] * 256 + b[2]


PLACE = {"h": "hand", "m": "mzone", "s": "szone", "g": "grave", "r": "removed", "x": "extra"}
# Where a named card is, when one name is in two places among the options.
WHERE = {"hand": "in {w} hand", "deck": "from {w} Deck", "mzone": "on {w} field", "szone": "on {w} field", "grave": "in {w} Graveyard",
         "removed": "banished ({w})", "extra": "in {w} Extra Deck"}


def option_places(st, names):
    """For each option of a serve state: None (no card), or the card's place as the acting seat sees it: {visible, name,
    where, mine, place}. `state` is privileged (its code names any card): a name is used only when the place is one the
    acting seat sees: its own cards anywhere (its own Deck's only when the decision offers them, as a search shows them),
    the opponent's face-up cards, Graveyards. Otherwise the option is written by its place."""
    seat, out = st["seat"], []
    for o in st["options"]:
        spec = o.get("spec") or ""
        if not spec:
            out.append(None)
            continue
        ctrl, rest = seat, spec
        if rest.startswith("o"):
            ctrl, rest = 1 - seat, rest[1:]
        m = re.fullmatch(r"([hmsgrx]?)(\d+)([a-z]?)", rest)
        if not m:
            out.append({"visible": False, "name": None, "where": "a card", "mine": ctrl == seat, "place": "unknown", "own_deck": False})
            continue
        place, i = PLACE.get(m[1], "deck"), int(m[2]) - 1
        c = next((c for c in st["cards"] if c[2] == ctrl and c[3] == place and c[4] == i), None)
        face_up = c is not None and bool(c[5] & 5)
        visible = not m[3] and (ctrl == seat or place == "grave" or (place in ("hand", "mzone", "szone", "removed") and face_up))
        mine = "your" if ctrl == seat else "the opponent's"
        where = {"hand": f"a card in {mine} hand", "mzone": f"{mine} face-down monster in M-{i + 1}",
                 "szone": f"{mine} set card in " + ("the Field Zone" if i == 5 else f"S-{i + 1}"), "grave": f"a card in {mine} Graveyard",
                 "removed": f"{mine} face-down banished card", "extra": f"a card in {mine} Extra Deck", "deck": f"a card in {mine} Deck"}[place]
        if m[3]:
            where = f"an Xyz Material of {mine} monster in M-{i + 1}"
            place = "material"
        out.append({"visible": visible, "name": names.get(o["code"]) if o["code"] > 0 else None, "where": where, "own_deck": ctrl == seat and place == "deck",
                    "mine": ctrl == seat, "place": place})
    return out


BATTLE_OR_END = "Go to Battle Phase, or end the turn (from here the turn is ended through the Battle Phase)"


def reworded(words):
    """rank_position's words, where a person would misread them: "Attack X" is X attacking, not X attacked."""
    for old, new in (("Direct attack ", "Attack directly with "), ("Attack ", "Attack with ")):
        if words.startswith(old):
            return new + words[len(old):]
    return words


def after_battle(ds, k):
    """What the player who chose to go to the Battle Phase at decision k then did there, from the decisions that follow:
    "attacked", "did not attack", or None when they do not say."""
    d = ds[k]
    for p in ds[k + 1:]:
        if p["turn"] != d["turn"]:
            return "did not attack"
        if p["seat"] == d["seat"] and p["msg"] == "select_battlecmd":
            row = bytes.fromhex(p["options"][p["chosen"]]["row"])
            act = M.ACTS[row[4]] if row[4] < len(M.ACTS) else "none"
            return "attacked" if act in ("attack", "direct") else "did not attack" if act == "none" else None
    return None


def merge(rows, by_id, places):
    """Merged options: [{letter, words, indices}] in the order of their first option, and {letter: what a hidden option's
    card was} for the key. Two options merge only when their rows are equal but for the card's slot, they name the same
    card, and the cards are in the same place (same controller and location: hand copies together, Deck copies together);
    never a card of yours with one of the opponent's. When one name is in two places among the options, each says where
    ("Swap Frog from your Deck", "Swap Frog on your field"). Options written by place that read alike get an ordinal."""
    groups, keys, hidden_was = [], {}, {}
    for i, row in enumerate(rows):
        pl = places[i]
        if pl and not pl["visible"]:
            key, words = f"alone {i}", None
        else:
            named = pl["name"] if pl else (by_id.get(card_id(row)) if card_id(row) > 1 else None)
            where = (pl["mine"], pl["place"]) if pl else None
            key = (row[2:], named, where) if named else f"alone {i}"
            if key in keys:
                groups[keys[key]]["indices"].append(i)
                continue
            words = reworded(RP.describe(row, {card_id(row): named} if named else {}))
            if not named and bytes.fromhex(row)[3] in (3, 4):
                words = "a card not named (outside the code list)"
        if words is None:
            base = reworded(RP.describe(row, {}))
            words = pl["where"] if bytes.fromhex(row)[3] in (3, 4) else f"{base} ({pl['where']})"
            hidden_was[len(groups)] = pl["name"]
        keys[key] = len(groups)
        groups.append({"words": words, "indices": [i], "row": row, "place": pl, "by_place": pl is not None and not pl["visible"]})
    # One name in two places: say where each is.
    places_of = defaultdict(set)
    for g in groups:
        if not g["by_place"] and g["place"]:
            places_of[g["words"]].add((g["place"]["mine"], g["place"]["place"] if g["place"]["place"] != "szone" else "mzone"))
    for g in groups:
        pl = g["place"]
        if not g["by_place"] and pl and len(places_of[g["words"]]) > 1 and pl["place"] in WHERE:
            g["words"] += " " + WHERE[pl["place"]].format(w="your" if pl["mine"] else "the opponent's")
    seen = Counter(g["words"] for g in groups)
    for g in groups:
        if seen[g["words"]] > 1 and not g["by_place"]:
            g["words"] += f" (effect {bytes.fromhex(g['row'])[6]})"
    # Options written by place that still read alike: an ordinal, in the engine's order.
    seen, nth = Counter(g["words"] for g in groups), Counter()
    for g in groups:
        if seen[g["words"]] > 1:
            nth[g["words"]] += 1
            g["words"] += f" (#{nth[g['words']]} of {seen[g['words']]})"
    # This engine offers no "End turn" from a Main Phase 1 in which the Battle Phase can be entered: the turn is ended
    # through it. A person who would end the turn must be able to find that among the options.
    if not any(g["words"] == "End turn" for g in groups):
        for g in groups:
            if g["words"] == "Go to Battle Phase":
                g["words"] = BATTLE_OR_END
    for n, g in enumerate(groups):
        g["letter"] = letter(n)
        del g["row"], g["place"], g["by_place"]
    return groups, {groups[n]["letter"]: was for n, was in hidden_was.items()}


def serve_state(script):
    """The script replayed op by op in a `serve` process of its own, and the state it stands in."""
    original, copy, reg = P.prepare(script)
    with P.Serve(reg) as s:
        for x in copy.read_text().splitlines():
            if P.words(x):
                out = s(" ".join(P.words(x)))
                if not out.get("ok"):
                    raise SystemExit(f"{original}: serve refused '{x}': {out}")
        return s("state")


def letter(n):
    return chr(ord("A") + n) if n < 26 else "A" + chr(ord("A") + n - 26)


def group_of(groups, index):
    return next(g["letter"] for g in groups if index in g["indices"])


def confirmation(ds, k, by_id):
    """A yes/no or chain prompt whose only activation is the card the same player chose to activate just before."""
    d = ds[k]
    if d["msg"] not in ("select_effectyn", "select_chain") or k == 0:
        return False
    p = ds[k - 1]
    if (p["seat"], p["turn"], p["phase"]) != (d["seat"], d["turn"], d["phase"]):
        return False
    prev = bytes.fromhex(p["options"][p["chosen"]]["row"])
    acts = {card_id(o["row"]) for o in d["options"] if bytes.fromhex(o["row"])[4] == ACTIVATE}
    return prev[4] == ACTIVATE and acts == {prev[1] * 256 + prev[2]}


def candidates(ds, by_id):
    """(the candidate decisions, Counter of the reasons the others were excluded, {decision: its reason})."""
    keep, reasons = [], {}
    for k, d in enumerate(ds):
        if d["msg"] not in KINDS:
            reasons[k] = f"kind {d['msg']}"
        elif "evidence" not in d:
            raise SystemExit("the decisions file has no evidence field: match the game again with this match_log.py")
        elif d["evidence"] == "inferred":
            reasons[k] = INFERRED
        elif d["evidence"] not in ESTABLISHED:
            reasons[k] = NONE
        elif len({o["row"][2:] if card_id(o["row"]) > 1 else o["row"] for o in d["options"]}) < 2:
            reasons[k] = "one merged option (copies of one card)"
        elif confirmation(ds, k, by_id):
            reasons[k] = "confirms the activation chosen just before"
        else:
            keep.append(k)
    return keep, Counter(reasons.values()), reasons


# ---------------------------------------------------------------------------------------------------------------- engine
def write_script(out, k, body):
    path = out / "scripts" / f"decision-{k:03d}.script"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(body) + "\n")
    return path


class Ranker:
    def __init__(self, round_, budget, depth, max_candidates):
        P.T.native(P.OUT / f"nets-round{round_}", round_)  # the round's networks, code list and identity row
        self.nets = [f"n{P.T.L.NUMBER[round_]}{k}" for k in P.T.B.OPTIMIZERS]
        self.round = round_
        self.options = ["--budget", str(budget), "--depth", str(depth), "--max-candidates", str(max_candidates)]

    def __call__(self, script, search_seed):
        original, copy, reg = P.prepare(script)
        common = ["--codes-sha", P.sc.CODES_SHA, *P.sc.CODE_ARGS, *self.options, "--search-seed", str(search_seed)]
        with ThreadPoolExecutor(len(self.nets)) as pool:
            results = list(pool.map(lambda net: P.run("rank", original, copy, reg, [*P.sc.net_args([net]), *common], nice=True), self.nets))
        return dict(zip(self.nets, results))


def judge(ranked, groups):
    """Per network: probability and search result of each merged option; the means; the top choices."""
    per_net = {}
    for net, out in ranked.items():
        logits = [o["logit"] for o in out["options"]]
        top = max(logits)
        z = sum(math.exp(x - top) for x in logits)
        prob, win = {}, {}
        for g in groups:
            prob[g["letter"]] = sum(math.exp(out["options"][i]["logit"] - top) / z for i in g["indices"])
            searched = [out["options"][i] for i in g["indices"] if out["options"][i]["deals"]]
            if searched:
                best = max(searched, key=lambda o: o["mean"])
                win[g["letter"]] = {"win": (best["mean"] + 1) / 2, "error": 1.96 * best["error"] / 2 if best["deals"] > 1 else None, "deals": best["deals"]}
        per_net[net] = {"probability": prob, "search": win, "search_choice": group_of(groups, out["chosen"]), "network_choice": group_of(groups, out["greedy"]),
                        "network_value": out["network_value"], "rollouts": out["rollouts"], "deals_ok": out["deals_ok"], "deals_refused": out["deals_refused"],
                        "worlds_void": out["worlds_void"]}
    mean = {g["letter"]: sum(n["probability"][g["letter"]] for n in per_net.values()) / len(per_net) for g in groups}
    network_top = max(groups, key=lambda g: mean[g["letter"]])["letter"]
    wins = {g["letter"]: [n["search"][g["letter"]]["win"] for n in per_net.values() if g["letter"] in n["search"]] for g in groups}
    ranking = sorted((x for x in wins if wins[x]), key=lambda x: -sum(wins[x]) / len(wins[x]))
    votes = Counter(n["search_choice"] for n in per_net.values())
    most = max(votes.values())
    tied = [x for x in votes if votes[x] == most]
    search_top = min(tied, key=lambda x: ranking.index(x) if x in ranking else len(ranking))
    return {"networks": per_net, "mean_probability": mean, "network_top": network_top, "search_votes": dict(votes), "search_top": search_top,
            "search_ranking": [{"option": x, "mean_win": sum(wins[x]) / len(wins[x]), "networks_searched": len(wins[x])} for x in ranking]}


# ---------------------------------------------------------------------------------------------------------------- selection
def select(cands, info, count, rng):
    """cands: decision indices; info[k] = {agree, turn, think}. Returns (chosen indices, note on the halves)."""
    halves = {True: [k for k in cands if info[k]["agree"]], False: [k for k in cands if not info[k]["agree"]]}
    want = {True: count // 2, False: count - count // 2}
    short = {h: max(0, want[h] - len(halves[h])) for h in halves}
    want[True] += short[False]
    want[False] += short[True]
    want = {h: min(want[h], len(halves[h])) for h in halves}
    tie = {k: rng.random() for k in cands}
    chosen = []
    for h in (True, False):
        by_turn = defaultdict(list)
        for k in halves[h]:
            by_turn[info[k]["turn"]].append(k)
        for t in by_turn:
            by_turn[t].sort(key=lambda k: (-(info[k]["think"] if info[k]["think"] is not None else -1), tie[k]))
        picked = []
        while len(picked) < want[h]:
            turns = sorted((t for t in by_turn if by_turn[t]),
                           key=lambda t: (-(info[by_turn[t][0]]["think"] if info[by_turn[t][0]]["think"] is not None else -1), tie[by_turn[t][0]]))
            for t in turns:
                if len(picked) == want[h]:
                    break
                picked.append(by_turn[t].pop(0))
        chosen += picked
    note = {"agreeing_candidates": len(halves[True]), "differing_candidates": len(halves[False]), "agreeing_chosen": want[True], "differing_chosen": want[False],
            "filled": ("the differing half was short by %d; the agreeing half filled it" % short[False]) if short[False] else
                      ("the agreeing half was short by %d; the differing half filled it" % short[True]) if short[True] else None}
    return sorted(chosen), note


# ---------------------------------------------------------------------------------------------------------------- the view
def zone(kind, seq):
    if kind == "S" and seq == 5:
        return "Field Zone"
    return f"{kind}-{seq + 1}"


def own_extra_now(extra_list, seat_board):
    """The acting player's own Extra Deck by name: the list less the Extra Deck cards now elsewhere, when the count agrees."""
    left = Counter(extra_list)
    out_there = Counter([m["code"] for m in seat_board["monsters"]] + list(seat_board["graveyard"]) + [c["code"] for c in seat_board["banished"]])
    for code in list(left):
        left[code] -= min(left[code], out_there[code])
    now = list((+left).elements())
    return now if len(now) == seat_board["extra_count"] else None


def count(n):
    return f"{n} card" + ("" if n == 1 else "s")


def view(shown, seat, extra_list, names, types):
    b = shown["board"]
    me, opp = b["seats"][seat], b["seats"][1 - seat]
    nm = lambda c: names.get(c, str(c))  # noqa: E731
    lines = [f"Life points: you {b['lp'][seat]}, opponent {b['lp'][1 - seat]}."]
    hand = sorted(nm(c["code"]) for c in me["hand"])
    lines.append(f"Your hand ({len(hand)}): " + ("; ".join(hand) or "none") + ".")

    def field(s, mine):
        out = []
        for m in sorted(s["monsters"], key=lambda m: m["sequence"]):
            down = m["position"] in (2, 8)
            if down and not mine:
                out.append(f"{zone('M', m['sequence'])} a face-down monster ({POS.get(m['position'])})")
            else:
                out.append(f"{zone('M', m['sequence'])} {nm(m['code'])} ({POS.get(m['position'], m['position'])}" + ("" if down else f", ATK {m['attack']} DEF {m['defense']}") + ")")
        for c in sorted(s["spells"], key=lambda c: c["sequence"]):
            if not c["face_up"] and not mine:
                out.append(f"{zone('S', c['sequence'])} a set card")
            else:
                out.append(f"{zone('S', c['sequence'])} {nm(c['code'])} ({'face-up' if c['face_up'] else 'set'})")
        return "; ".join(out) or "empty"

    def banished(s, mine):
        return "; ".join(nm(c["code"]) + ("" if c["face_up"] else " (face-down)") if (c["face_up"] or mine) else "a face-down card" for c in s["banished"]) or "none"

    lines.append("Your field: " + field(me, True) + ".")
    lines.append("Your Graveyard (oldest first): " + ("; ".join(nm(c) for c in me["graveyard"]) or "none") + ".")
    lines.append("Your banished cards: " + banished(me, True) + ".")
    mine_extra = own_extra_now(extra_list, me)
    lines.append(f"Your Extra Deck ({me['extra_count']}): " + ("; ".join(sorted(nm(c) for c in mine_extra)) if mine_extra is not None else "its list is in your Deck list") + ".")
    lines.append(f"Your Deck: {count(me['deck_count'])}.")
    shown_hand = [nm(c["code"]) for c in opp["hand"] if c["face_up"]]
    lines.append(f"Opponent's hand: {count(len(opp['hand']))}" + (f", of which revealed: {'; '.join(sorted(shown_hand))}" if shown_hand else "") + ".")
    lines.append("Opponent's field: " + field(opp, False) + ".")
    lines.append("Opponent's Graveyard (oldest first): " + ("; ".join(nm(c) for c in opp["graveyard"]) or "none") + ".")
    lines.append("Opponent's banished cards: " + banished(opp, False) + ".")
    lines.append(f"Opponent's Extra Deck: {count(opp['extra_count'])}" + (", face-up: " + "; ".join(nm(c) for c in opp["extra_face_up"]) if opp["extra_face_up"] else "") + ".")
    lines.append(f"Opponent's Deck: {count(opp['deck_count'])}.")
    return lines


def board_cards(shown, seat, extra_list):
    """Counter(code) of the cards the acting player sees (each card once) and of the cards hidden from it (the opponent's
    hand but for revealed cards, its face-down cards, both Decks)."""
    b = shown["board"]
    me, opp = b["seats"][seat], b["seats"][1 - seat]
    hidden = [c["code"] for c in opp["hand"] if not c["face_up"]]
    hidden += [m["code"] for m in opp["monsters"] if m["position"] in (2, 8)]
    hidden += [c["code"] for c in opp["spells"] if not c["face_up"]]
    hidden += [c["code"] for c in opp["banished"] if not c["face_up"]]
    hidden += list(me["deck"]) + list(opp["deck"])
    public = [c["code"] for c in me["hand"]] + [m["code"] for m in me["monsters"]] + [c["code"] for c in me["spells"]] + [c["code"] for c in me["banished"]]
    public += [c["code"] for c in opp["hand"] if c["face_up"]] + [m["code"] for m in opp["monsters"] if m["position"] not in (2, 8)]
    public += [c["code"] for c in opp["spells"] if c["face_up"]] + [c["code"] for c in opp["banished"] if c["face_up"]]
    public += list(me["graveyard"]) + list(opp["graveyard"]) + list(opp["extra_face_up"])
    mine_extra = own_extra_now(extra_list, me)
    public += list(mine_extra) if mine_extra is not None else list(extra_list)
    return Counter(public), Counter(hidden)


def find_names(text, universe):
    """Every whole card name in the text, longest first, each place counted once: Counter(name). A name inside a longer
    one ('Kuriboh' in 'Winged Kuriboh') is the longer name only, and a public short name cannot hide a longer one."""
    found = Counter()
    for name in sorted(universe, key=len, reverse=True):
        text, n = re.subn(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", "\x00", text)
        found[name] += n
    return +found


def name_check(view_text, named_parts, lines, universe, public, hidden, offered):
    """The mechanical backstop over what the reviewer is shown, whatever built it. view_text: the board as the acting
    player sees it; named_parts: [(text, the names it may hold)] for the question and each option; lines: the recent
    events as [(text, the names the event showed, hidden move)]. public, hidden: Counter(name) of the cards the acting
    player sees and of those it cannot see; offered: names of its own Deck's cards the decision offers (as a search shows
    them). Names are matched whole and longest first. The problems:
      - in the view, a name more often than the player sees copies of it (a hidden copy of a public name included);
      - in the question or an option, a name other than its own, or one the player neither sees nor is offered;
      - in an event line, a name the event did not show; in an opponent's hidden move, any name at all (even one public
        elsewhere)."""
    problems = []
    for n, k in find_names(view_text, universe).items():
        if k > public.get(n, 0):
            problems.append(f"'{n}' in the view {k} time(s), with {public.get(n, 0)} public" + (" (a hidden copy)" if n in hidden else ""))
    for text, allowed in named_parts:
        found = set(find_names(text, universe))
        if found - set(allowed):
            problems.append(f"names not its own in '{text}': {sorted(found - set(allowed))}")
        if {n for n in found if n not in public and n not in offered}:
            problems.append(f"a name the player neither sees nor is offered in '{text}': {sorted(n for n in found if n not in public and n not in offered)}")
    for text, allowed, hidden_move in lines:
        found = set(find_names(text, universe))
        if hidden_move and found:
            problems.append(f"names in an opponent's hidden move '{text}': {sorted(found)}")
        elif found - set(allowed):
            problems.append(f"names the event did not show in '{text}': {sorted(found - set(allowed))}")
    return problems


def ask_text(ds, k, by_id):
    """The question, and for a card to choose what it follows when the decisions say it: the acting player's own action
    just before (an activation, a Summon, an attack), with no activation of the other player's between. The engine's own
    select hint is not given by the loader. Returns (text, the name it holds or None)."""
    d = ds[k]
    base = ASK.get(d["msg"], d["msg"])
    if d["msg"] not in ("select_card", "select_tribute", "select_unselect_card"):
        return base, None
    for m in range(k - 1, max(-1, k - 8), -1):
        p = ds[m]
        if p["turn"] != d["turn"]:
            break
        row = bytes.fromhex(p["options"][p["chosen"]]["row"])
        act = M.ACTS[row[4]] if row[4] < len(M.ACTS) else "none"
        if p["seat"] != d["seat"]:
            if act == "activate":
                break  # the other player's activation since: what this choice is for is not certain
            continue
        if act in ("activate", "summon", "mset", "spsummon", "attack", "direct", "set"):
            name = by_id.get(row[1] * 256 + row[2])
            if not name:
                return base, None
            # What the player did just before; whether the pick is its cost, a Tribute or an effect it set off, the
            # decisions do not say (only a Tribute prompt says it is one).
            done = {"activate": f"activating {name}", "summon": f"the Normal Summon of {name}", "mset": f"the Set of {name}",
                    "set": f"the Set of {name}", "spsummon": f"the Special Summon of {name}", "attack": f"the attack of {name}",
                    "direct": f"the attack of {name}"}[act]
            what = f"for {done}" if d["msg"] == "select_tribute" else f"just after {done}"
            return f"{base}, {what}", name
        if act not in ("none",):
            break
    return base, None


# ---------------------------------------------------------------------------------------------------------------- events
def where(p):
    """A log place ([zone, index]) in words."""
    zone, i = (p or [None, None])[:2]
    return {"hand": "the hand", "deck": "the Deck", "top": "the top of the Deck", "bottom": "the bottom of the Deck", "gy": "the Graveyard",
            "extra": "the Extra Deck", "banished": "banishment", "F": "the Field Zone",
            # no index (None or 0): a line match_log.py read as a shortcut states no zone
            "M": f"M-{i}" if i else "a Monster Zone", "S": f"S-{i}" if i else "a Spell & Trap Zone"}.get(zone, "somewhere")


HIDDEN_PLACES = ("hand", "deck", "top", "bottom", "extra")


def say(e, mine, names):
    """One log event as the acting player saw it: (line, allowed names, hidden move), or None for a note (piles viewed,
    chat, signals). Built from the structured event by a rule per kind: the acting player's own events name its cards; an
    opponent's card is named only when the event shows it publicly (Summoned face-up, activated, declared, sent to the
    Graveyard, banished face-up, a face-up card moved, revealed); otherwise the line is generic: a draw, a Set, a card
    moved between hidden places (the hand, the Deck, face-down). A face-down card of the other side pointed at or attacked
    is never named. An opponent's event of a kind not listed is written generically."""
    k = e["kind"]
    who = "You" if mine else "Opponent"
    card = names.get(e.get("code")) or e.get("card") or "a card"
    target = names.get(e.get("target_code")) or e.get("target")
    src, dst = e.get("src"), e.get("dst")

    def out(text, allowed=(), hidden=False):
        return f"{who}: {text}", [x for x in allowed if x], hidden and not mine

    if k == "note":
        return None
    if k in ("phase", "end", "shuffle", "first", "concede", "die", "coin", "lp"):
        return out(e["text"])
    if k == "draw":
        return out(f"Drew {card}", [card]) if mine else out("Drew a card", hidden=True)
    if k == "mill":
        return out(f"Milled {card} from the top of the Deck", [card])
    if k == "summon":
        how = e.get("how")
        if how == "set":
            what = "a monster" if (dst or [""])[0] == "M" else "a card"
            return out(f"Set {card} from {where(src)} to {where(dst)}", [card]) if mine else out(f"Set {what} from {where(src)} to {where(dst)}", hidden=True)
        verb = {"normal": "Normal Summoned", "special": "Special Summoned", "flip": "Flip Summoned"}.get(how, "Summoned")
        return out(f"{verb} {card} from {where(src)} to {where(dst)}" + (f" ({e['pos']})" if e.get("pos") in ("ATK", "DEF") else ""), [card])
    if k == "activate":
        return out(f"Activated {card} in {where(dst)}" if dst and dst[0] in ("M", "S", "F") else f"Activated {card}", [card])
    if k == "effect":
        return out(f"Declared the effect of {card} in {where(src)}", [card])
    if k == "flip":
        return out(f"{card} in {where(e.get('at'))} was turned face-up", [card])
    if k == "position":
        return out(f"Turned {card} in {where(e.get('at'))} face-down" if e.get("pos") == "SET" else f"Changed {card} in {where(e.get('at'))} to {e.get('pos')}", [card])
    if k == "random":
        return out(f"Sent {card} from {where(src)} to the Graveyard at random", [card])
    if k == "reveal":
        return out(f"Revealed {card} from {where(src)}", [card])
    if k == "attack":
        if target is None and e.get("target") is None:
            return out(f"Attacked directly with {card}", [card])
        down = str(e.get("target") or "").startswith("Set ")
        if mine and down:
            return out(f"Attacked the face-down monster in {where(e.get('at'))} with {card}", [card])
        return out(f"Attacked {target} in {where(e.get('at'))} with {card}", [card, target])
    if k == "point":
        what = e.get("what") or ""
        m = re.fullmatch(r"(Set )?(.+?) in ([MS]-\d)", what)
        if not m or m[1]:
            return out("Pointed at a set card" + (f" in {m[3]}" if m else ""))
        return out(f"Pointed at {m[2]} in {m[3]}", [m[2]])
    if k == "token":
        return out(re.sub(r" \(\d+/\d+\)", "", e["text"]) if e["text"].startswith(("Summoned a token", "Removed Token")) else "Changed a token's stats")
    if k == "counter":
        return out(f"{'Placed' if 'Placed' in e['text'] else 'Removed'} a counter on {card} in {where(e.get('at'))}", [card])
    if k == "move":
        verb = e["text"].split(" ", 1)[0]
        s0, d0 = (src or [None])[0], (dst or [None])[0]
        src_public = s0 in ("gy", "banished") or (s0 in ("M", "S", "F") and not e.get("set"))
        dst_public = d0 == "gy" or (d0 == "banished" and not e.get("facedown"))
        down = " face-down" if e.get("facedown") else ""
        if mine or ((src_public or dst_public) and not e.get("random")):
            return out(f"{verb} {card} from {where(src)} to {where(dst)}{down}", [card])
        return out(f"{verb} a card from {where(src)} to {where(dst)}{down}", hidden=True)
    if mine:
        return out(re.sub(r" \(\d+/\d+\)", "", e["text"]), [card])
    return out(f"did something the log calls '{k}'", hidden=True)


# ---------------------------------------------------------------------------------------------------------------- outputs
def position_text(p):
    out = [f"## Position {p['number']}", "",
           f"Turn {p['turn']}, {PHASES.get(p['phase'], p['phase'])}. {p['deciding']} to decide: {p['ask']}.", ""]
    out += [f"- {x}" for x in p["view"]]
    out += ["", "Recent events (oldest first):"]
    out += [f"- {x}" for x in p["recent_events"]] or ["- none"]
    out += ["", "Options:"]
    out += [f"- **{g['letter']}.** {g['words']}" + (f" (x{len(g['indices'])})" if len(g["indices"]) > 1 else "") for g in p["options"]]
    out += ["", "Your answer: ____", ""]
    return out


def key_text(p, nets):
    j = p["judged"]
    did = next(g for g in p["options"] if g["letter"] == p["player"])
    out = [f"## Position {p['number']}  (decision {p['decision']}, script line {p['script_line']})", "",
           f"Played: **{p['player']}. {did['words']}**. Established by the log: {p['evidence']}" + (f" (event {p['evidence_event']})" if p.get("evidence_event") is not None else "") +
           f". Think time: {str(p['think_seconds']) + ' s' if p['think_seconds'] is not None else 'not known (only a choice the log answers by a line of its own has one)'}.",
           *([f"In the Battle Phase the player then {p['then']}." + (" That is: the player ended the turn." if p["then"] == "did not attack" else "")] if p.get("then") else []),
           *([f"Note: an engine prompt ({p['msg']}). Dueling Book asks nothing here, so the player never saw this as a prompt: "
              "the choice is what the player did, or did not do, at that point."] if p["msg"] in PROMPTS else []),
           f"Networks' top (mean of three): {j['network_top']} ({'equals' if p['network_equals_player'] else 'differs from'} the player). "
           f"Search's top (vote of three): {j['search_top']} ({'equals' if p['search_equals_player'] else 'differs from'} the player).",
           f"Flags: involves_unknown_card {p['involves_unknown_card']}, list_assumed {p['list_assumed']}, forced_by_log {p['forced_by_log']}.", "",
           "| option | " + " | ".join(f"{n} p" for n in nets) + " | mean p | " + " | ".join(f"{n} search" for n in nets) + " |",
           "|---|" + "---|" * (2 * len(nets) + 1)]
    for g in p["options"]:
        x = g["letter"]
        cells = [f"{100 * j['networks'][n]['probability'][x]:.1f}%" for n in nets]
        wins = []
        for n in nets:
            s = j["networks"][n]["search"].get(x)
            wins.append("-" if not s else f"{100 * s['win']:.1f}%" + (f" ±{100 * s['error']:.1f}" if s["error"] is not None else ""))
        mark = " (played)" if x == p["player"] else ""
        if x in p["key_hidden_options"]:
            mark += f" [was {p['key_hidden_options'][x]}; not known to the player then]"
        out.append(f"| {x}. {g['words']}{mark} | " + " | ".join(cells) + f" | {100 * j['mean_probability'][x]:.1f}% | " + " | ".join(wins) + " |")
    out += ["", "Search ranking (mean win over the networks that searched it): " +
            (", ".join(f"{r['option']} {100 * r['mean_win']:.1f}% ({r['networks_searched']})" for r in j["search_ranking"]) or
             "none (no option was searched: each search kept its network's choice)"), ""]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("match", type=Path)
    ap.add_argument("--game", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--round", type=int, default=7)
    ap.add_argument("--types", help="the two deck types, seat 0 first, comma separated")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--budget", type=int, default=64)
    ap.add_argument("--depth", type=int, default=48)
    ap.add_argument("--max-candidates", type=int, default=4)
    ap.add_argument("--decisions", type=lambda x: [int(v) for v in x.split(",")], help="make positions for exactly these decision indexes "
                    "(each still a candidate by the rule; the others are listed with the reason), instead of selecting --count")
    args = ap.parse_args()
    review(args)
    return 0


def review(args, log=print):
    t0 = time.time()
    out = args.out.resolve()
    refuse_tracked(out)
    if not SEEDS[0] <= args.seed <= SEEDS[1]:
        raise SystemExit(f"--seed must be in {SEEDS[0]}-{SEEDS[1]}")
    g = load(args.match, args.game)
    if args.types:
        g["types"] = [x.strip() for x in args.types.split(",")]
    ds = g["decisions"]
    if len(ds) > SEEDS[1] - SEEDS[0] - 1:
        raise SystemExit("more decisions than search seeds")
    out.mkdir(parents=True, exist_ok=True)
    by_id, names = P.names_by_id(), P.names_by_code()
    cands, excluded, reasons = candidates(ds, by_id)
    requested = sorted(set(getattr(args, "decisions", None) or []))
    if requested:
        # Exactly these decisions (to compare with positions made before), each one still a candidate by the rule.
        cands = [k for k in cands if k in requested]
    log(f"{len(ds)} decisions, {len(cands)} candidates; excluded {dict(excluded)}")

    ranker = Ranker(args.round, args.budget, args.depth, args.max_candidates)
    ranked, info, groups_of, places_of, hidden_of = {}, {}, {}, {}, {}
    for k in list(cands):
        d = ds[k]
        script = write_script(out, k, script_upto(g["lines"], d["line"]))
        st = serve_state(script)
        if st.get("table_hash") != d["table_before"] or [o["row"] for o in st["options"]] != [o["row"] for o in d["options"]]:
            raise SystemExit(f"decision {k}: the script does not stand at the decision (table hash or options differ)")
        places_of[k] = option_places(st, names)
        groups_of[k], hidden_of[k] = merge([o["row"] for o in d["options"]], by_id, places_of[k])
        if len(groups_of[k]) < 2:
            excluded["one merged option (copies of one card in one place)"] += 1
            reasons[k] = "one merged option (copies of one card in one place)"
            cands.remove(k)
            continue
        ranked[k] = ranker(script, SEEDS[0] + 1 + k)
        for net, r in ranked[k].items():
            if r.get("status") != "OK" or [o["row"] for o in r["options"]] != [o["row"] for o in d["options"]]:
                raise SystemExit(f"decision {k}: rank by {net} did not stand at the decision's options")
        j = judge(ranked[k], groups_of[k])
        info[k] = {"agree": j["network_top"] == group_of(groups_of[k], d["chosen"]), "turn": d["turn"], "think": d["think_seconds"], "judged": j}
    log(f"ranked {len(cands)} candidates in {time.time() - t0:.0f} s")

    if requested:
        chosen = list(cands)
        note = {"agreeing_candidates": sum(info[k]["agree"] for k in cands), "differing_candidates": sum(not info[k]["agree"] for k in cands),
                "agreeing_chosen": sum(info[k]["agree"] for k in cands), "differing_chosen": sum(not info[k]["agree"] for k in cands),
                "filled": None, "requested": {k: ("made" if k in cands else reasons.get(k, "no such decision")) for k in requested}}
    else:
        chosen, note = select(cands, info, args.count, random.Random(args.seed))
    positions = []
    for n, k in enumerate(chosen, 1):
        d = ds[k]
        seat = d["seat"]
        script = out / "scripts" / f"decision-{k:03d}.script"
        original, copy, reg = P.prepare(script)
        shown = P.run("show", original, copy, reg, P.NO_NETS, nice=True)  # a process of its own
        checks = {"table_hash_equal": shown.get("table_hash") == d["table_before"], "options_equal": shown.get("options") == [o["row"] for o in d["options"]],
                  "rank_options_equal": True}
        groups = groups_of[k]
        mine_seen, opp_hidden = board_cards(shown, seat, g["extra"][seat])
        public = Counter({names.get(c, str(c)): v for c, v in mine_seen.items()})
        hidden = Counter({names.get(c, str(c)): v for c, v in opp_hidden.items()})
        offered = {pl["name"] for pl in places_of[k] if pl and pl["visible"] and pl["own_deck"] and pl["name"]}
        board = view(shown, seat, g["extra"][seat], names, g["types"])
        ask, ask_name = ask_text(ds, k, by_id)
        recent, lines = [], []
        for e in events_before(ds, k, g["events"]):
            said = say(e, e["actor"] == d["player"], names)
            if said:
                lines.append(said)
        lines = lines[-EVENTS_SHOWN:]
        recent = [x[0] for x in lines]
        universe = set(public) | set(hidden) | {names.get(e.get(f), "") for e in g["events"] for f in ("code", "target_code") if e.get(f)} | \
            {pl["name"] for pl in places_of[k] if pl and pl["name"]}
        universe = {x for x in universe if x and not x.isdigit()}
        named_parts = [(ask, [ask_name] if ask_name else []), (g["types"][0], []), (g["types"][1], [])]
        for grp in groups:
            pl = places_of[k][grp["indices"][0]]
            named_parts.append((grp["words"], [pl["name"]] if pl and pl["visible"] and pl["name"] else [by_id.get(card_id(d["options"][grp["indices"][0]]["row"]))] if not pl else []))
        j = info[k]["judged"]
        player = group_of(groups, d["chosen"])
        order = "going first" if seat == 0 else "going second"
        positions.append({
            "number": n, "decision": k, "script_line": d["line"], "script": str(script), "turn": d["turn"], "phase": d["phase"], "seat": seat, "msg": d["msg"],
            "ask": ask, "evidence": d["evidence"], "evidence_event": d.get("evidence_event"),
            "deciding": f"{g['types'][seat]} ({order})", "opponent": f"{g['types'][1 - seat]}", "view": board, "recent_events": recent, "options": groups,
            "player": player, "player_option_index": d["chosen"], "think_seconds": d["think_seconds"], "half": "agreeing" if info[k]["agree"] else "differing",
            "network_equals_player": j["network_top"] == player, "search_equals_player": j["search_top"] == player, "judged": j,
            "involves_unknown_card": d["involves_unknown_card"], "list_assumed": d["list_assumed"], "forced_by_log": d["forced_by_log"],
            "options_matching_log": d["options_matching_log"], "table_before": d["table_before"], "checks": checks,
            "key_hidden_options": hidden_of[k],
            "then": after_battle(ds, k) if next(grp for grp in groups if grp["letter"] == player)["words"] in ("Go to Battle Phase", BATTLE_OR_END) else None})
        # The check reads the parts positions.md and the reviewer's fields of positions.json are made of, one by one; and
        # that positions.md's text is exactly those parts.
        found = name_check("\n".join(board), named_parts, lines, universe, public, hidden, offered)
        text = "\n".join(position_text(positions[-1]))
        made_of = [*board, ask, *recent, *(grp["words"] for grp in groups)]
        if any(x not in text for x in made_of):
            found.append("positions.md holds text the check did not read")
        checks.update(name_problems=found, names_checked=len(universe), event_lines=len(lines),
                      opponent_hidden_moves=sum(1 for x in lines if x[2]))
        if not (checks["table_hash_equal"] and checks["options_equal"]) or found:
            raise SystemExit(f"decision {k}: a check failed: {checks}")
    nets = ranker.nets
    seconds = round(time.time() - t0)
    folder = g["folder"]
    head = {"match": folder.name, "game": args.game, "types": g["types"], "decisions": len(ds), "candidates": len(cands), "excluded": dict(excluded),
            "selection": note, "count": len(positions), "round": args.round, "networks": nets,
            "search": {"budget": args.budget, "depth": args.depth, "max_candidates": args.max_candidates, "seeds": f"{SEEDS[0] + 1} + decision"},
            "selection_seed": args.seed, "seconds": seconds}
    (out / "positions.json").write_text(json.dumps({**head, "positions": positions}, indent=1) + "\n")

    md = [f"# What's the play? {g['types'][0]} against {g['types'][1]}, game {args.game}", "",
          f"{len(positions)} positions from one game, in the game's order. Answer each before reading the next: a later position "
          "can show what was played earlier. Each is shown as the player to act saw it: the opponent's hand, set cards and both "
          "Decks only as counts, unless a card was revealed. Lists of cards are separated by semicolons. Equivalent options (copies of one card in one place doing the same "
          "thing) are merged; (xN) says how many. You are told both deck types, which the player may not have known at the "
          "first turn.", ""]
    for p in positions:
        md += position_text(p)
    (out / "positions.md").write_text("\n".join(md) + "\n")

    agree_net = sum(p["network_equals_player"] for p in positions)
    agree_search = sum(p["search_equals_player"] for p in positions)
    key = [f"# Key: {g['types'][0]} against {g['types'][1]}, game {args.game}", "",
           f"Networks: round {args.round}, {', '.join(nets)}; probabilities are each network's policy over the options, summed over "
           f"merged options. Search: position.py rank with budget {args.budget}, depth {args.depth}, at most {args.max_candidates} "
           "candidates, once per network, from the acting player's view (the opponent's list assumed known); '-' is an option that "
           "search did not try.", "",
           f"Selection: {len(cands)} candidates of {len(ds)} decisions (excluded: {', '.join(f'{v} {k}' for k, v in sorted(excluded.items()))}). "
           f"Agreeing (networks' top choice = the player's) {note['agreeing_chosen']} of {note['agreeing_candidates']} candidates, "
           f"differing {note['differing_chosen']} of {note['differing_candidates']}." + (f" Note: {note['filled']}." if note["filled"] else ""),
           f"Networks' top equals the player's in {agree_net} of {len(positions)}; the search's top in {agree_search}. "
           f"Positions with a card the networks do not know: {sum(p['involves_unknown_card'] for p in positions)}; with an assumed list: "
           f"{sum(p['list_assumed'] for p in positions)}.",
           f"Candidates are decisions the log establishes (evidence line, result or only_follows); "
           f"{excluded.get('evidence none (the log does not establish the choice)', 0)} decisions of the reviewed kinds were dropped as 'none'.",
           "Checks: every position replayed in a process of its own to the decision's table hash, with its options row for row; "
           "no card name in what positions.md shows but those the acting player saw (names matched whole, longest first, and "
           "counted against the copies it saw).", ""]
    for p in positions:
        key += key_text(p, nets)
    (out / "key.md").write_text("\n".join(key) + "\n")
    log(f"{len(positions)} positions in {seconds} s: {out / 'positions.md'}, {out / 'key.md'}, {out / 'positions.json'}")
    return {**head, "positions": positions}


if __name__ == "__main__":
    raise SystemExit(main())
