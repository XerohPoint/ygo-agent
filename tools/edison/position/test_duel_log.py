#!/usr/bin/env python3
"""The log reader on a made-up export: awkward names, an unpublished list, and every kind of line it claims to read.

    .venv/bin/python tools/edison/position/test_duel_log.py

Nothing here comes from a real game. The two names are invented to hold what real names were found to hold: a colon,
quotes, brackets, a comma, a leading number.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import duel_log as DL  # noqa: E402

ONE, TWO = '12 Frogs, Jr', 'Na:me "x" (y)'
HEADER = f"""Made-up Open 1 (MUO1) - Edison format
Date: 2026-01-01
Round: Final
Match: {ONE} vs {TWO}
Winner: {ONE}
Deck types (Format Library): {ONE} = Frog Monarch, {TWO} = Anti-Meta
DuelingBook names in log: {TWO}, {ONE}
Replay: none

==================== DECK LISTS ====================

{ONE} - Frog Monarch (1st) - https://example.invalid/decks/1
MAIN DECK (4)
Monsters (3)
3 Treeborn Frog
Spells (1)
1 Pot of Avarice
EXTRA DECK (1)
1 Stardust Dragon
SIDE DECK (2)
2 Pulling the Rug
{TWO} - Anti-Meta
(Deck list not published on Format Library for this event.)

==================== DUEL LOG ====================
Text in [brackets] is what the replay reveals.
"""
# (line after the time and name, kind, fields that must match). Card names are quoted where the export quotes them.
LINES = [
    ("Won Rock-Paper-Scissors", "note", {}),
    ("Chose to go first", "first", {}),
    ('Drew a card  [Drew "Treeborn Frog"]', "draw", {"card": "Treeborn Frog"}),
    ("Drew a card", "draw", {"card": None}),
    ("Entered Standby Phase", "phase", {"phase": "standby"}),
    ("Entered Main Phase 1", "phase", {"phase": "main1"}),
    ('Normal Summoned "Swap Frog" from hand (2/6) to M-3', "summon", {"how": "normal", "src": ("hand", 2), "dst": ("M", 3)}),
    ('Special Summoned "Treeborn Frog" from GY to M-2 (DEF)', "summon", {"how": "special", "src": ("gy", None), "pos": "DEF"}),
    ('Special Summoned banished "Necro Gardna" (1/2) to M-1 (ATK)', "summon", {"src": ("banished", None), "dst": ("M", 1)}),
    ('Set card from hand (2/5) to S-3  [Set "Reckless Greed" from hand (2/5) to S-3]', "summon", {"how": "set", "card": "Reckless Greed", "dst": ("S", 3)}),
    ('Flip Summoned Set "Ryko, Lightsworn Hunter" in M-4', "summon", {"how": "flip", "card": "Ryko, Lightsworn Hunter"}),
    ('Flipped Set "Spirit Reaper" in M-4', "flip", {"at": ("M", 4)}),
    ('Set "Swap Frog" in M-3', "position", {"pos": "SET", "at": ("M", 3)}),
    ('Changed "Swap Frog" in M-3 to DEF', "position", {"pos": "DEF"}),
    ('Activated Set "Reckless Greed" in S-3', "activate", {"src": ("S", 3), "dst": ("S", 3)}),
    ('Activated "Pot of Avarice" from hand (1/4) to S-2', "activate", {"src": ("hand", 1), "dst": ("S", 2)}),
    ('Activated "Black Whirlwind" in S-1', "activate", {"src": ("S", 1)}),
    ('Set Field Spell card from hand (3/4)  [Set Field Spell "Geartown" from hand (3/4)]', "summon", {"how": "set", "card": "Geartown", "dst": ("F", None)}),
    ('Activated Field Spell Set "Geartown" in Field Spell Zone', "activate", {"card": "Geartown", "src": ("F", None)}),
    ('Activated Field Spell "Necrovalley" from hand (1/3)', "activate", {"card": "Necrovalley", "dst": ("F", None)}),
    ('Sent Set "Geartown" from Field Spell Zone to GY', "move", {"src": ("F", None), "dst": ("gy", None), "set": True}),
    ('Declared effect of "Swap Frog" in M-3', "effect", {"src": ("M", 3)}),
    ('Declared effect of "Treeborn Frog" from GY', "effect", {"src": ("gy", None)}),
    ('Declared effect of banished "Necro Gardna" (1/2)', "effect", {"src": ("banished", None)}),
    ('Sent "Dupe Frog" from Deck to GY', "move", {"src": ("deck", None), "dst": ("gy", None), "set": False}),
    ('Sent banished "Blackwing - Vayu the Emblem of Honor" (1/1) to GY', "move", {"card": "Blackwing - Vayu the Emblem of Honor", "src": ("banished", None), "dst": ("gy", None)}),
    ('Banished "Dupe Frog" from GY', "move", {"dst": ("banished", None)}),
    ('Banished "Brain Control" from Deck face-down', "move", {"card": "Brain Control", "facedown": True}),
    ('Banished "Pot of Avarice" from top of Deck', "move", {"src": ("top", None)}),
    ('Returned "Swap Frog" from M-3 to hand', "move", {"dst": ("hand", None)}),
    ('Returned "Des Frog" from GY to bottom of deck', "move", {"dst": ("bottom", None)}),
    ('Returned banished "Swap Frog" (1/3) to top of deck', "move", {"src": ("banished", None), "dst": ("top", None)}),
    ('Returned banished "Heavy Storm" (1/3) to hand', "move", {"dst": ("hand", None)}),
    ('Added "Substitoad" from Deck to hand', "move", {"src": ("deck", None), "dst": ("hand", None)}),
    ('Randomly added card from Deck to hand  [Randomly added "Supervise" from Deck to hand]', "move", {"card": "Supervise", "random": True}),
    ('Randomly sent "Dupe Frog" from hand (2/3) to GY', "random", {"src": ("hand", 2)}),
    ('Moved "Deck Devastation Virus" from S-2 to F-1', "move", {"dst": ("F", None)}),
    ('Milled "Necro Gardna" from top of deck', "mill", {"card": "Necro Gardna"}),
    ("Entered Battle Phase", "phase", {"phase": "battle"}),
    ('Attacked directly with "Swap Frog" in M-3', "attack", {"target": None}),
    ('Attacked "Sangan" in M-2 with "Swap Frog" in M-3', "attack", {"card": "Swap Frog", "target": "Sangan", "at": ("M", 2)}),
    ("Lost 1000 LP", "lp", {"change": -1000}),
    ("Gained 500 LP", "lp", {"change": 500}),
    ("Summoned a token in M-5", "token", {"at": ("M", 5)}),
    ('Changed stats of "Tragoedia" in M-1 to 1200/?', "token", {"atk": 1200, "def": None}),
    ("Removed Token from M-5", "token", {"removed": True}),
    ('Placed a counter on "Deck Devastation Virus" in Field Spell Zone (now 2)', "counter", {"count": 2, "at": ("F", None)}),
    ('Removed a counter from "Gladiator Beast War Chariot" in S-1 (now 0)', "counter", {"count": 0}),
    ("Rolled a die (4)", "die", {"rolled": 4}),
    ("Flipped a coin (tails)", "coin", {"heads": False}),
    ('Pointed at Set card in S-3  [Pointed at Set "Starlight Road" in S-3]', "point", {"what": "Set Starlight Road in S-3"}),
    ("Shuffled deck", "shuffle", {"what": "deck"}),
    ('Revealed "Dupe Frog" from hand (1/2)', "reveal", {"card": "Dupe Frog"}),
    ('(chat) hello: "quoted", ok', "note", {}),
    ("Signaled Keep Going", "note", {}),
    ("Went offline", "note", {}),
    ("Offered a draw", "note", {}),
    ("Entered End Phase", "phase", {"phase": "end"}),
    ("Ended turn", "end", {}),
    ("Timed out", "note", {}),
    ("Lost Duel", "note", {}),
    ("Admitted defeat", "concede", {}),
]
DROPPED = ["[0:01] {ONE} hosted a match duel", "[0:02] Accepted {TWO} into duel", "[0:03] : RPS", "[5:00] Duelingbook: The game can resume",
           "{TWO}: Countdown", "[5:01] someone else: Watcher message - nice", "[5:02] A Judge paused the game"]


def build():
    out, seconds = [HEADER], 10
    out += [line.format(ONE=ONE, TWO=TWO) for line in DROPPED[:3]]
    out.append("=== Duel 1 ===")
    for k, (line, _, _) in enumerate(LINES):
        seconds += 7
        out.append(f"[{seconds // 60}:{seconds % 60:02d}] {(TWO, ONE)[k % 2] if k > 1 else TWO}: {line}")
        if k == 30:
            out += [line.format(ONE=ONE, TWO=TWO) for line in DROPPED[3:]]
    return "\n".join(out) + "\n"


def main():
    failures = []

    def check(what, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + what + (f": {detail}" if detail and not ok else ""))
        if not ok:
            failures.append(what)

    text = build()
    events, unread = DL.read(text)
    check("the two names are found whatever they hold", sorted(DL._actors(text)) == sorted([ONE, TWO]), DL._actors(text))
    check("no line is left unread", not unread, unread[:3])
    played = [e for e in events if e["text"] != ": RPS"]
    check("one event a line, the table's and watchers' lines dropped", len(played) == len(LINES), f"{len(played)} events for {len(LINES)} lines")
    for e, (line, kind, fields) in zip(played, LINES):
        wrong = {k: (e.get(k), v) for k, v in fields.items() if e.get(k) != v}
        if e["kind"] != kind or wrong:
            check(f"line reads as {kind}: {line[:60]}", False, f"kind {e['kind']}, {wrong}")
    check("every line reads as its kind with its fields", not any(f.startswith("line reads") for f in failures))
    check("actors are A and B only, A the one who goes first", {e["actor"] for e in events} <= {"A", "B", None} and played[1]["actor"] == "A")
    check("no name survives in any event", not any(name in str(e) for e in events for name in (ONE, TWO)))
    check("turns are counted from turns ended", [e["turn"] for e in played if e["kind"] in ("end", "concede")] == [1, 2], [e["turn"] for e in played][-4:])
    fields, lists = DL.read_export(text)
    check("both list headers are found", [(l["name"], l["type"], l["published"]) for l in lists] == [(ONE, "Frog Monarch", True), (TWO, "Anti-Meta", False)],
          [(l["type"], l["published"]) for l in lists])
    check("the published list's cards are read", lists[0]["main"] == ["Treeborn Frog"] * 3 + ["Pot of Avarice"] and lists[0]["extra"] == ["Stardust Dragon"]
          and lists[0]["side"] == ["Pulling the Rug"] * 2, lists[0])
    try:
        DL.read_export(text.replace("MAIN DECK (4)", "MAIN DECK (5)"))
        check("a list shorter than it says is refused", False)
    except ValueError:
        check("a list shorter than it says is refused", True)
    try:
        DL.read(text.replace(f"[5:01] someone else: Watcher message - nice", "[5:01] someone else: Ended turn"))
        check("a third person acting is refused", False)
    except ValueError:
        check("a third person acting is refused", True)
    # the copied layout written back from the events reads the same
    body, at = [], None
    for e in events:
        if (e["game"], e["turn"]) != at:
            at = (e["game"], e["turn"])
            body.append(f"---------(Game {at[0]} - Turn {at[1]})---------")
        body.append(f"[{e['t'] // 60}:{e['t'] % 60:02d}] " + (f"{e['actor']}: " if e["actor"] else "") + e["text"])
    again, unread = DL.read("\n".join(body) + "\n")
    key = lambda e: (e["kind"], e["actor"], e["game"], e["turn"])
    check("the log written back from its events reads the same", not unread and [key(e) for e in again] == [key(e) for e in events])
    print(f"{len(LINES)} kinds of line; {len(failures)} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
