#!/usr/bin/env python3
"""Checks of the live-duel driver: what a seat is shown, and that a recorded game is a loader script.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/play/test_play.py [--games 40]

Games between the networks on random pairs of the registry's lists (order seeds from --seed on). At every decision:
  1. each seat's view names no card in a place hidden from it unless it carries `remembered` (the true duel's public
     memory), and every unnamed card carries only its place and position. What a view hides is checked against the
     other seat's view, which names its own cards: the two must agree on every place and position;
  2. the opponent's hand in a view is a count and the remembered cards, and those are in the other seat's own hand;
  3. the acting seat's options have words, and a word never names a card the view does not; the other seat's view
     carries neither the options nor the kind of prompt;
  4. an event line names only cards one of the two views it is built from names.
After the game the script is replayed by `position.py show` in a fresh process and must end with the same winner.
"""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import play as G  # noqa: E402

P = G.P
FAILS = []


def check(ok, what):
    if not ok:
        FAILS.append(what)
        print("FAIL", what, flush=True)
    return ok


def named(view, names):
    """The names a view may use: every card it names anywhere, its options' codes, its chain."""
    out = set()
    for s in view["seats"]:
        for place in ("hand", "monsters", "spells", "grave", "removed", "extra"):
            out.update(names.get(c["code"]) for c in s.get(place, []) if c["code"] is not None)
        out.update(names.get(c) for c in s.get("hand_known", []))
    out.update(names.get(link["code"]) for link in view["chain"] if link["code"])
    out.update(names.get(o["code"]) for o in view.get("options", []) if o["code"] is not None)
    return {n for n in out if n}


def check_pair(views, names, where):
    for viewer in (0, 1):
        mine, theirs = views[viewer], views[1 - viewer]
        other = 1 - viewer
        G.check_view(mine)
        seat = mine["seats"][other]
        truth = theirs["seats"][other]  # the other seat's own cards, as it sees them: all named
        for place in ("monsters", "spells"):
            own = {c["seq"]: c for c in truth[place]}
            check(sorted(own) == sorted(c["seq"] for c in seat[place]), f"{where}: seat {viewer} sees other zones than seat {other} has in {place}")
            for c in seat[place]:
                t = own.get(c["seq"])
                if t is None:
                    continue
                check(c["pos"] == t["pos"], f"{where}: a position differs between the views")
                face_down = not (t["pos"] & G.FACE_UP)
                if c["code"] is not None:
                    check(c["code"] == t["code"], f"{where}: seat {viewer} is shown a wrong card")
                    check(not face_down or c.get("remembered"), f"{where}: seat {viewer} is shown seat {other}'s face-down {place[:-1]} with no memory of it")
                else:
                    check(face_down, f"{where}: a face-up card is hidden from seat {viewer}")
        check("hand" not in seat and "extra" not in seat, f"{where}: seat {viewer} is given seat {other}'s hand or Extra Deck as a list")
        check(seat["hand_count"] == len(truth["hand"]), f"{where}: hand count")
        left = [c["code"] for c in truth["hand"]]
        for code in seat["hand_known"]:
            if check(code in left, f"{where}: seat {viewer} is told of a hand card seat {other} does not hold"):
                left.remove(code)
        check(seat["deck_count"] == truth["deck_count"] and seat["extra_count"] == truth["extra_count"], f"{where}: counts")
        check(len(seat["grave"]) == len(truth["grave"]) and all(c["code"] is not None for c in seat["grave"]), f"{where}: Graveyard")


def one_game(g, pair, order_seed, names, by_id):
    engine = G.Engine(nice=True)
    out = Path(tempfile.mkdtemp(prefix="edison-play-test-"))
    stats = {"decisions": 0, "remembered": 0, "events": 0, "discards": 0}
    try:
        game = G.Game(engine, pair, person=0, order_seed=order_seed, names=names, by_id=by_id, out=out)
        all_names = set(names.values())
        while not game.over and len(game.decisions) < 4000:
            views = [engine("view 0"), engine("view 1")]
            where = f"game {g} decision {len(game.decisions)}"
            if views[0]["status"] != "OK":
                break
            check_pair(views, names, where)
            stats["remembered"] += sum(1 for v in views for s in v["seats"] for place in ("monsters", "spells") for c in s[place] if c.get("remembered"))
            stats["remembered"] += sum(len(s.get("hand_known", [])) for v in views for s in v["seats"])
            actor = views[0]["seat"]
            check("msg" in views[actor] and "options" in views[actor], f"{where}: the acting seat is not given its prompt")
            check("msg" not in views[1 - actor] and "options" not in views[1 - actor], f"{where}: the other seat is told what the acting seat is asked")
            allowed = named(views[actor], names)
            for o in views[actor]["options"]:
                words = G.option_words(views[actor], o, names, by_id, game.by_id_code)
                check(bool(words), f"{where}: an option with no words")
                # The row is the acting seat's own observation, so a card it names is one that seat is shown; the view's
                # code must agree with it when both name a card.
                row = bytes.fromhex(o["row"])
                seen = by_id.get(row[1] * 256 + row[2])
                if o["code"] is not None and seen:
                    check(names.get(o["code"]) == seen, f"{where}: the view and the observation name different cards for one option")
                # A card being Summoned is in no place yet: its position prompt names it, and it is the acting seat's own
                # Summon (from its hand, Deck or Extra Deck, or of a card in a Graveyard), or a Token.
                if o["code"] is None and seen and views[actor]["msg"] != "select_position":
                    check(seen in allowed, f"{where}: an option's row names {seen}, which the view does not show ({views[actor]['msg']}, spec '{o['spec']}')")
            v = views[actor]
            if v["msg"] == "select_card" and v["phase"] == "end" and not v["chain"] and all(o["spec"].startswith("h") for o in v["options"]):
                stats["discards"] += 1
                check(actor == 0 and v["turn_player"] == 0, f"{where}: the seat that was not given the choice is asked to discard for hand size")
            before, log_from = game.view, len(game.log)
            # Seat 0 is the "person" here, so game.view is seat 0's view; its decisions are made by the networks' rule too.
            if game.to_act() == "person":
                ranked = [engine(f"rank {n}") for n in engine.nets]
                best = max(ranked[0]["allowed"], key=lambda i: sum(r["logits"][i] for r in ranked))
                game.person_plays(best)
            else:
                game.networks_play()
            stats["decisions"] += 1
            may = named(before, names) | (named(game.view, names) if game.view["status"] == "OK" else set())
            for line in game.log[log_from:]:
                stats["events"] += 1
                for n in all_names:
                    if len(n) > 3 and n in line and n not in may:
                        # A longer name that contains this one may be the one meant.
                        if not any(n != m and n in m and m in line for m in may):
                            check(False, f"{where}: an event names {n}, which neither view shows")
        game.save()
        # The play binary is the loader too, built from the same source, and knows every op this driver writes.
        done = subprocess.run([sys.executable, str(P.HERE / "position.py"), "show", str(out / "game.script"), "--json"], capture_output=True, text=True,
                              env={**os.environ, "EDISON_POSITION_BIN": str(G.BIN)})
        if check(done.returncode == 0, f"game {g}: the loader refuses the recorded script: {done.stderr.strip()[-300:]}"):
            shown = json.loads(done.stdout)
            if game.result().get("winner") is not None or game.over:
                check(shown["status"] == "OVER" and shown.get("winner") == game.result().get("winner"), f"game {g}: the replay ends otherwise than the game did")
        return stats, game.result()
    finally:
        engine.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--games", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261208)
    args = parser.parse_args()
    names, by_id = P.names_by_code(), P.names_by_id()
    lists = sorted(P.decks.registry())
    rng = random.Random(args.seed)
    total = {"decisions": 0, "remembered": 0, "events": 0, "discards": 0}
    for g in range(args.games):
        pair = [rng.choice(lists), rng.choice(lists)]
        stats, result = one_game(g, pair, args.seed * 1000 + g, names, by_id)
        for k in total:
            total[k] += stats[k]
        if (g + 1) % 10 == 0 or g + 1 == args.games:
            print(f"{g + 1} of {args.games} games: {total}, {len(FAILS)} failures", flush=True)
    check(total["discards"] > 0 or args.games < 20, "no End Phase discard was ever put to the seat that chooses it")
    print("PASS" if not FAILS else f"FAIL: {len(FAILS)} checks", f"over {args.games} games, {total['decisions']} decisions, {total['events']} event lines; "
          f"{total['remembered']} card-views named from memory")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
