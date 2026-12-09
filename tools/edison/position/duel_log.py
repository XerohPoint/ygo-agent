#!/usr/bin/env python3
"""Read a Dueling Book replay log, as a person copies it from the replay viewer, into events.

    .venv/bin/python tools/edison/position/duel_log.py LOG.txt

A log is one line an action: "[m:ss] NAME: what happened". Dueling Book is a table with no rules engine, so the log
records what the players did with the cards, not what the rules asked of them: there is no line for a prompt declined,
effects are carried out by hand one card at a time, and mistakes and corrections are in it. This module only reads
the lines. Turning them into a game the engine accepts is the loader's work (docs/edison-position-loader.md).

Two layouts are read. One is the viewer's log copied as it stands, with a line of dashes naming each turn. The other is
an export that keeps the acting player's own view and adds what the replay reveals in brackets, puts card names in
quotes, marks chat, and names duels but not turns:

    [0:59] NAME: Set card from hand (2/6) to S-3  [Set "Reckless Greed" from hand (2/6) to S-3]

For that one the bracketed text is taken where there is one, and turns are counted from the turns ended. An export
may also carry a header and both decklists above the log: read_export() takes those apart.

Players are named A and B here, A being whoever takes the first turn of game 1. The names in the log are not kept
anywhere: a log that still carries them is read, and nothing written from it does.

Each event is a dict: t (seconds), game, turn, actor ("A"/"B"), line (in the file), text (the action's words, without the
time or the name), kind and what the kind needs:

  draw      card                         mill      card
  move      card, src, dst, set          a card going from one place to another; src and dst are places
  summon    card, how, src, dst, pos     how: normal, special, flip, set
  activate  card, src, dst               a Spell or Trap from the hand or face-down
  effect    card, src                    "Declared effect of"
  attack    card, src, target, at        target None for a direct attack
  position  card, at, pos                lp        change (signed)
  phase     phase                        end       (the turn ends)
  point     what                         shuffle   what ("deck" or "hand")
  flip      card, at (turned face-up by an attack or effect)      die       rolled
  first, concede, token, counter, random (card, src: a discard at random), reveal, coin (heads), note (everything else)

A move carries random True where the table picked the card ("Randomly added"). The notes "Lost Duel" and "Timed out" are how
the table ends a game nobody conceded. Lines the table itself writes (a player gone and back, a countdown) are dropped.

A place is (zone, index): ("hand", 3), ("M", 3), ("S", 1), ("deck", None), ("top", None), ("bottom", None), ("gy", None), ("extra", None),
("banished", None), ("F", None) for the Field Spell Zone. Cards are given by name, as the log has them.
"""
import re
import sys

PLACE = r"hand(?: \((\d+)/\d+\))?|([MS])-(\d)|Deck|top of [Dd]eck|bottom of deck|GY|Extra Deck|Banished|Field Spell Zone|F-\d"


def place(text):
    m = re.fullmatch(PLACE, text)
    if not m:
        raise ValueError(f"no such place: {text}")
    if text.startswith("hand"):
        return ("hand", int(m.group(1)) if m.group(1) else None)
    if m.group(2):
        return (m.group(2), int(m.group(3)))
    if text.startswith("F"):
        return ("F", None)
    return ({"Deck": "deck", "top of deck": "top", "top of Deck": "top", "bottom of deck": "bottom", "GY": "gy", "Extra Deck": "extra", "Banished": "banished"}[text], None)


P = f"({PLACE})"
RULES = [  # (pattern, kind, builder). The first that matches the whole line wins. Numbered groups: PLACE holds 3 of its own
    (r"Chose to go first", "first", lambda m: {}),
    (r"Drew a card", "draw", lambda m: {"card": None}),  # an export line with nothing revealed
    (r"Drew (.+)", "draw", lambda m: {"card": m[1]}),
    (r"Milled (.+) from top of deck", "mill", lambda m: {"card": m[1]}),
    (r"Entered (Draw|Standby|Battle|End) Phase", "phase", lambda m: {"phase": m[1].lower()}),
    (r"Entered Main Phase ([12])", "phase", lambda m: {"phase": "main" + m[1]}),
    (r"Ended turn", "end", lambda m: {}),
    (rf"Normal Summoned (.+) from {P} to {P}", "summon", lambda m: {"card": m[1], "how": "normal", "src": place(m[2]), "dst": place(m[6]), "pos": "ATK"}),
    (rf"Special Summoned (.+) from {P} to {P} \((ATK|DEF)\)", "summon", lambda m: {"card": m[1], "how": "special", "src": place(m[2]), "dst": place(m[6]), "pos": m[10]}),
    (rf"Special Summoned banished (.+) \(\d+/\d+\) to {P} \((ATK|DEF)\)", "summon", lambda m: {"card": m[1], "how": "special", "src": ("banished", None), "dst": place(m[2]), "pos": m[6]}),
    (rf"Set Field Spell (.+) from {P}", "summon", lambda m: {"card": m[1], "how": "set", "src": place(m[2]), "dst": ("F", None), "pos": "SET"}),
    (rf"Activated Field Spell Set (.+) in {P}", "activate", lambda m: {"card": m[1], "src": place(m[2]), "dst": place(m[2])}),
    (rf"Activated Field Spell (.+) from {P}", "activate", lambda m: {"card": m[1], "src": place(m[2]), "dst": ("F", None)}),
    (rf"Flipped Set (.+) in {P}", "flip", lambda m: {"card": m[1], "at": place(m[2])}),  # turned face-up by an attack or an effect
    (rf"Set (.+) in {P}", "position", lambda m: {"card": m[1], "at": place(m[2]), "pos": "SET"}),  # turned face-down where it stands
    (rf"Flip Summoned Set (.+) in {P}", "summon", lambda m: {"card": m[1], "how": "flip", "src": place(m[2]), "dst": place(m[2]), "pos": "ATK"}),
    (rf"Set (.+) from {P} to {P}", "summon", lambda m: {"card": m[1], "how": "set", "src": place(m[2]), "dst": place(m[6]), "pos": "SET"}),
    (rf"Activated Set (.+) in {P}", "activate", lambda m: {"card": m[1], "src": place(m[2]), "dst": place(m[2])}),
    (rf"Activated (.+) from {P} to {P}", "activate", lambda m: {"card": m[1], "src": place(m[2]), "dst": place(m[6])}),
    (rf"Activated (.+) in {P}", "activate", lambda m: {"card": m[1], "src": place(m[2]), "dst": place(m[2])}),  # already face-up
    (r"Declared effect of banished (.+) \(\d+/\d+\)", "effect", lambda m: {"card": m[1], "src": ("banished", None)}),
    (rf"Declared effect of (.+) (?:in|from) {P}", "effect", lambda m: {"card": m[1], "src": place(m[2])}),
    (rf"Randomly sent (.+) from {P} to GY", "random", lambda m: {"card": m[1], "src": place(m[2])}),
    (r"Sent banished (.+) \(\d+/\d+\) to GY", "move", lambda m: {"card": m[1], "src": ("banished", None), "dst": ("gy", None), "set": False}),
    (r"Returned banished (.+) \(\d+/\d+\) to (hand|top of deck|bottom of deck|Extra Deck|Deck)", "move", lambda m: {"card": m[1], "src": ("banished", None), "dst": place(m[2]), "set": False}),
    (r"Randomly added (.+) from Deck to hand", "move", lambda m: {"card": m[1], "src": ("deck", None), "dst": ("hand", None), "set": False, "random": True}),
    (rf"Sent (Set )?(.+) from {P} to GY", "move", lambda m: {"card": m[2], "src": place(m[3]), "dst": ("gy", None), "set": bool(m[1])}),
    (rf"Banished (Set )?(.+) from {P} face-down", "move", lambda m: {"card": m[2], "src": place(m[3]), "dst": ("banished", None), "set": bool(m[1]), "facedown": True}),
    (rf"Banished (Set )?(.+) from {P}", "move", lambda m: {"card": m[2], "src": place(m[3]), "dst": ("banished", None), "set": bool(m[1])}),
    # "Set " names a face-down card, as in a send or a banish ("Returned Set C from M-3 to hand": Mind Control's monster, a
    # Set card bounced); the card is C. (The one card whose own name begins "Set ", Set Rotation, is not Edison's; and
    # match_log.Game reads the name whole again when C is no card.)
    (rf"Returned (Set )?(.+) from {P} to (hand|top of deck|bottom of deck|Extra Deck)", "move", lambda m: {"card": m[2], "src": place(m[3]), "dst": place(m[7]), "set": bool(m[1])}),
    (rf"Added (.+) from {P} to hand", "move", lambda m: {"card": m[1], "src": place(m[2]), "dst": ("hand", None), "set": False}),
    (rf"Placed (.+) from {P} to {P}", "move", lambda m: {"card": m[1], "src": place(m[2]), "dst": place(m[6]), "set": False}),
    (rf"Moved (Set )?(.+) from {P} to {P}", "move", lambda m: {"card": m[2], "src": place(m[3]), "dst": place(m[7]), "set": bool(m[1])}),
    (rf"Attacked directly with (.+) in {P}", "attack", lambda m: {"card": m[1], "src": place(m[2]), "target": None, "at": None}),
    (rf"Attacked (.+) in {P} with (.+) in {P}", "attack", lambda m: {"card": m[6], "src": place(m[7]), "target": m[1], "at": place(m[2])}),
    (r"(Lost|Gained) (\d+) LP", "lp", lambda m: {"change": int(m[2]) * (1 if m[1] == "Gained" else -1)}),
    (rf'Changed (.+) in {P} to (ATK|DEF)', "position", lambda m: {"card": m[1].strip('"'), "at": place(m[2]), "pos": m[6]}),
    (rf"Summoned a token in {P}", "token", lambda m: {"at": place(m[1])}),
    (rf'Changed stats of (.+) in {P} to (\d+|\?)/(\d+|\?)', "token", lambda m: {"at": place(m[2]), "atk": None if m[6] == "?" else int(m[6]), "def": None if m[7] == "?" else int(m[7])}),
    (rf"Removed Token from {P}", "token", lambda m: {"at": place(m[1]), "removed": True}),
    (rf"Removed a counter from (.+) in {P} \(now (\d+)\)", "counter", lambda m: {"card": m[1], "at": place(m[2]), "count": int(m[6])}),
    (r"Rolled a die \((\d)\)", "die", lambda m: {"rolled": int(m[1])}),
    (r"Flipped a coin \((heads|tails)\)", "coin", lambda m: {"heads": m[1] == "heads"}),
    (rf"Placed a counter on (.+) in {P} \(now (\d+)\)", "counter", lambda m: {"card": m[1], "at": place(m[2]), "count": int(m[6])}),
    (r"Pointed at (.+)", "point", lambda m: {"what": m[1]}),
    (r"Shuffled (deck|hand)", "shuffle", lambda m: {"what": m[1]}),
    (rf"Revealed (.+) from {P}", "reveal", lambda m: {"card": m[1], "src": place(m[2])}),
    (r"Admitted defeat", "concede", lambda m: {}),
]
# Looking at piles, pauses, permissions asked and given, siding, chat, leaving: kept as notes, with their text.
NOTE = r'Won Rock-Paper-Scissors|: (?:Back to )?RPS|Went offline|Rejoined duel|Lost Duel|Timed out|Signaled Keep Going|Stop(?:ped)? Signaling OK|Offered a rematch|Accepted the rematch offer|Offered a draw|Showed deck|Viewed .+|Stopped viewing .+|Thinking|Signaled OK|Requested .+|Granted permission|Denied permission.*|Showed hand|Finished siding|Resumed siding|Left duel|Lost connection|Entered Draw Phase again|Moved .+ to M\d-\d|".*"|\(chat\) .*'
LINE = re.compile(r"\[(\d+):(\d\d)\] (?:([^:\"(]+): )?(.+)")
STAMP = re.compile(r"\[(\d+):(\d\d)\] (.+)")
HEAD = re.compile(r"-+\((?:Game (\d+) - )?Turn (\d+)\)-+")
DUEL = re.compile(r"=== Duel (\d+) ===")
REVEALED = re.compile(r".*?\s\s\[(.+)\]")


def plain(what):
    """One line's action in the copied log's words: what the replay reveals where the export gives it, names without quotes."""
    if what.startswith(('"', "(chat)")):
        return what
    shown = REVEALED.fullmatch(what)
    return (shown[1] if shown else what).replace('"', "")


def read(text):
    """The events of a log, and the lines it could not read. The match's set-up lines, which name the players, and what watchers
    said are dropped."""
    events, unread, names, game, turn, counted = [], [], {}, 1, 0, False
    known = []
    if "= DUEL LOG =" in text:  # an export: the log follows its header and decklists
        known = sorted(_actors(text), key=len, reverse=True)
        text = "\n" * (text[:text.index("= DUEL LOG =")].count("\n") + 1) + text[text.index("= DUEL LOG ="):].split("\n", 1)[1]
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(("Text in [brackets]", "--- Siding")):
            continue
        head, duel = HEAD.fullmatch(line), DUEL.fullmatch(line)
        if head:
            game, turn = int(head[1] or 1), int(head[2])
            continue
        if duel:  # no line names a turn in this layout: the first begins here and each turn ended begins the next
            game, turn, counted = int(duel[1]), 1, True
            continue
        m = STAMP.fullmatch(line)
        if not m:
            if not line.endswith(": Countdown"):  # the table counting a slow player down: it carries no time
                unread.append((number, line))
            continue
        # a name may hold any character, a colon or a quote among them: an export says which two names act, and those are
        # taken as they stand. Without that, a name is whatever comes before the first colon.
        who = next((n for n in known if m[3].startswith(n + ": ")), None)
        if who is not None:
            what = plain(m[3][len(who) + 2:])
        else:
            who, what = LINE.fullmatch(line)[3], plain(LINE.fullmatch(line)[4])
        if re.fullmatch(r".+ hosted .+|Accepted .+ into duel|(?:.+: )?Watcher message .*|.+ (?:paused|resumed) the game", what) or (who and who not in known and who.lower() == "duelingbook"):
            continue  # not the duel: set-up, people watching, and the table's own lines
        event = {"t": 60 * int(m[1]) + int(m[2]), "game": game, "turn": turn, "actor": who, "line": number, "text": what}
        if re.fullmatch(NOTE, what):
            event.update(kind="note", text=what)
        else:
            for pattern, kind, build in RULES:
                found = re.fullmatch(pattern, what)
                if found:
                    event.update(kind=kind, **build(found))
                    break
            else:
                unread.append((number, what))  # without the name of whoever acted
                continue
        events.append(event)
        if counted and event["kind"] == "end":
            turn += 1
    # A is whoever takes the first turn of game 1. A log without actors (the viewer's plain copy) leaves them None.
    first = next((e["actor"] for e in events if e["kind"] == "first"), None)
    for e in events:
        if e["actor"] is not None:
            names.setdefault(e["actor"], "A" if e["actor"] == first else "B")
            e["actor"] = names[e["actor"]]
    if len(set(names.values())) != len(names):
        raise ValueError("more than two players act in this log")
    return events, unread


def _actors(text):
    """The two names an export says act in its log. Its header gives them with a comma between, and a name may hold a comma:
    the split taken is the one whose two halves both act in the log."""
    head, _, log = text.partition("= DUEL LOG =")
    given = re.search(r"^DuelingBook names in log: (.+)$", head, re.M)
    if not given:
        return []
    parts = given[1].strip().split(", ")
    splits = [(", ".join(parts[:k]), ", ".join(parts[k:])) for k in range(1, len(parts))]
    for pair in splits:
        if all(f"] {name}: " in log for name in pair):
            return list(pair)
    return list(splits[0]) if splits else [given[1].strip()]


SECTION = re.compile(r"(MAIN|EXTRA|SIDE) DECK \((\d+)\)")
UNPUBLISHED = "(Deck list not published"


def read_export(text):
    """An export's header and decklists: ({field: value}, [{"name", "type", "published", "main", "extra", "side"}]), cards by
    name, one entry a copy. A player whose list the site does not publish has published False and no cards. The names in it
    are the players' and are for telling the two lists apart only."""
    text = text.replace("\r", "")
    top, _, rest = text.partition("= DECK LISTS =")
    body = rest.split("= DUEL LOG =")[0]
    fields = dict(line.split(": ", 1) for line in top.splitlines()[1:] if ": " in line)
    fields["event"] = top.splitlines()[0].strip()
    lists, zone = [], None
    lines = [line.strip("= ").rstrip() for line in body.splitlines()]
    lines = [line for line in lines if line]
    for at, line in enumerate(lines):
        after = lines[at + 1] if at + 1 < len(lines) else ""
        section, card = SECTION.fullmatch(line), re.fullmatch(r"(\d+) (.+)", line)
        # a list begins with "NAME - TYPE (placing) - link": known by what follows it, since a name can look like anything
        if (SECTION.fullmatch(after) and after.startswith("MAIN")) or after.startswith(UNPUBLISHED):
            # split at " - ": the last part that is not a link is taken as the type. A name that itself holds " - " under a
            # header with no type would leave a piece of the name there, so whoever writes a type anywhere must check it
            # against a list of real deck types first (import_exports.py does)
            parts = [part for part in line.split(" - ") if not part.startswith("http")]
            name, kind = (" - ".join(parts[:-1]), re.sub(r" \(.*\)$", "", parts[-1].strip())) if len(parts) > 1 else (line, "")
            lists.append({"name": name.strip(), "type": kind, "published": not after.startswith(UNPUBLISHED),
                          "main": [], "extra": [], "side": [], "stated": {}})
            zone = None
        elif section:
            zone = section[1].lower()
            lists[-1]["stated"][zone] = int(section[2])
        elif card and zone:
            lists[-1][zone] += [card[2]] * int(card[1])
    for one in lists:
        for zone, count in one.pop("stated").items():
            if len(one[zone]) != count:
                raise ValueError(f"a list's {zone} holds {len(one[zone])} cards where the export says {count}")
    return fields, lists


def games(events):
    """Events by game, each with who takes its first turn and the two opening hands."""
    out = {}
    for e in events:
        out.setdefault(e["game"], {"first": None, "opening": {"A": [], "B": []}, "events": []})["events"].append(e)
    for game in out.values():
        game["first"] = next((e["actor"] for e in game["events"] if e["kind"] == "first"), None)
        for e in game["events"]:  # the hands are dealt before anything else happens: five draws each
            if e["kind"] == "draw" and e["actor"] and len(game["opening"][e["actor"]]) < 5 and e["turn"] == 1:
                game["opening"][e["actor"]].append(e["card"])
            elif e["kind"] not in ("draw", "first", "note"):
                break
    return out


def main():
    from collections import Counter
    events, unread = read(open(sys.argv[1]).read())
    print(f"{len(events)} events, {len(unread)} lines not read")
    for number, line in unread:
        print(f"  line {number}: {line}")
    for number, game in games(events).items():
        kinds = Counter(e["kind"] for e in game["events"])
        print(f"game {number}: {game['first']} first, {max(e['turn'] for e in game['events'])} turns, " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()))
        for seat in "AB":
            print(f"  {seat} opens with: {', '.join(game['opening'][seat])}")


if __name__ == "__main__":
    main()
