#!/usr/bin/env python3
"""The board's server, played through HTTP by a client that clicks at random.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/play/test_board.py [--games 12] [--port 8791]

It starts board.py on its own port with its own record folder, plays whole games, and checks every state the page
would be given:
  - no card id anywhere, no option rows or specs, no global decision count;
  - unless the person is asked to decide: no options, and no word of who is asked or what;
  - a Deck card among the options has no place in the Deck;
  - every card the view names has an entry in `cards`, and `cards` has no entry the view and options do not name;
  - a click sent with an old decision number is refused.
After each game the recorded script is replayed by `position.py show` and must end with the recorded winner.
Every fourth game the networks play with the small search.
"""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
FAILS = []


def check(ok, what):
    if not ok and what not in FAILS:
        FAILS.append(what)
        print("FAIL", what, flush=True)
    return ok


def keys_of(x, found):
    if isinstance(x, dict):
        found.update(x)
        for v in x.values():
            keys_of(v, found)
    elif isinstance(x, list):
        for v in x:
            keys_of(v, found)


def named_codes(game):
    out = set()
    v = game["view"]
    if v["status"] == "OK":
        for s in v["seats"]:
            out.update(s.get("hand_known", []))
            for place in ("hand", "monsters", "spells", "grave", "removed", "extra"):
                out.update(c["code"] for c in s.get(place, []) if c["code"] is not None)
        for link in v["chain"]:
            if link["code"]:
                out.add(link["code"])
            out.update(t["card"]["code"] for t in link["targets"] if t["card"]["code"] is not None)
        for x in (v["attack"] or {}).values():
            if x and x["card"]["code"] is not None:
                out.add(x["card"]["code"])
    out.update(o["code"] for o in game["options"] if o["code"] is not None)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--games", type=int, default=12)
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--seed", type=int, default=20261208)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    out = Path(tempfile.mkdtemp(prefix="edison-board-test-"))
    server = subprocess.Popen([sys.executable, str(HERE / "board.py"), "--port", str(args.port)], env={**os.environ, "EDISON_PLAY_OUT": str(out), "JAX_PLATFORMS": "cpu"},
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)

    def get(path):
        return json.load(urllib.request.urlopen(base + path, timeout=120))

    def post(path, body, headers=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **(headers or {})})
        try:
            return 200, json.load(urllib.request.urlopen(req, timeout=120))
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    try:
        for _ in range(120):
            try:
                get("/api/state")
                break
            except OSError:
                time.sleep(0.25)
        check(post("/api/settings", {"pace": 0, "auto_place": True})[0] == 200, "settings")
        check(post("/api/settings", {"pace": 0}, {"Origin": "http://example.com"})[0] == 403, "a post from another site's page is not refused")
        check(post("/api/settings", {"pace": 0}, {"Host": "example.com"})[0] == 403, "a request under another host name is not refused")
        rng = random.Random(args.seed)
        lists = get("/api/state")["lists"]
        states = clicks = 0
        for g in range(args.games):
            search = 64 if g % 4 == 3 else 0
            code, _ = post("/api/new", {"you": rng.choice(lists), "opponent": rng.choice(lists), "first": rng.choice(["you", "opponent"]), "search": search})
            check(code == 200, f"game {g}: new game refused")
            start, game, stale_tried = time.time(), None, False
            while time.time() - start < 600:
                s = get("/api/state")
                game = s["game"]
                if s["error"]:
                    check(False, f"game {g}: the server reports an error")
                    break
                if game is None:
                    time.sleep(0.01)
                    continue
                states += 1
                found = set()
                keys_of(game["view"], found)
                check(not found & {"id", "row", "spec", "options", "decision"}, f"game {g}: the view carries {sorted(found & {'id', 'row', 'spec', 'options', 'decision'})}")
                found = set()
                keys_of(game["options"], found)
                check(found <= {"index", "words", "code", "at", "seat", "place", "seq"}, f"game {g}: an option carries {sorted(found)}")
                if game["to_act"] != "person":
                    check(not game["options"] and game["prompt"] is None, f"game {g}: options are given while the person is not asked")
                    check("seat" not in game["view"] and "msg" not in game["view"], f"game {g}: the page is told who is asked, or what")
                for o in game["options"]:
                    if o["at"] and o["at"]["place"] == "deck":
                        check(o["at"]["seq"] is None, f"game {g}: a Deck option carries its place in the Deck")
                named = {str(c) for c in named_codes(game)}
                check(named == set(game["cards"]), f"game {g}: the card texts sent are not exactly the cards named")
                check(all("name" in c and not c["name"].isdigit() for c in game["cards"].values()), f"game {g}: a named card has no text entry")
                if game["over"]:
                    break
                if game["to_act"] == "person":
                    check(len(game["options"]) > 1, f"game {g}: the person is asked with one option")
                    if not stale_tried and game["decision"] > 0:
                        stale_tried = True
                        check(post("/api/play", {"index": 0, "decision": game["decision"] - 1})[0] == 400, f"game {g}: a stale click is taken")
                    code, answer = post("/api/play", {"index": rng.randrange(len(game["options"])), "decision": game["decision"]})
                    clicks += 1
                    check(code == 200, f"game {g}: a click is refused: {answer}")
                    # The next published state must be a later one.
                    for _ in range(60000):
                        nxt = get("/api/state")["game"]
                        if nxt["over"] or nxt["decision"] > game["decision"] or nxt["log_length"] > game["log_length"]:
                            break
                        time.sleep(0.005)
                else:
                    time.sleep(0.005)
            else:
                check(False, f"game {g}: not over in ten minutes")
            record = out / "games" / game["id"]
            meta = json.loads((record / "meta.json").read_text())
            done = subprocess.run([sys.executable, str(HERE.parent / "position" / "position.py"), "show", str(record / "game.script"), "--json"], capture_output=True, text=True,
                                  env={**os.environ, "EDISON_POSITION_BIN": os.environ.get("EDISON_PLAY_BIN") or str(HERE.parents[2] / "build/edison-play/edison_play")})
            if check(done.returncode == 0, f"game {g}: the loader refuses the record"):
                shown = json.loads(done.stdout)
                check(shown["status"] == "OVER" and shown.get("winner") == meta["result"].get("winner"), f"game {g}: the replay ends otherwise than the game did")
            print(f"game {g}: {game['lists']} search {search}: {game['result']}, {meta['decisions']} decisions, {clicks} clicks so far, {time.time() - start:.1f}s", flush=True)
            time.sleep(1.05)  # game ids are start times to the second
        print("PASS" if not FAILS else f"FAIL: {len(FAILS)} kinds of failure", f"over {args.games} games, {states} states read, {clicks} clicks")
    finally:
        server.terminate()
        try:
            server.wait(timeout=20)
        except subprocess.TimeoutExpired:
            server.kill()
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
