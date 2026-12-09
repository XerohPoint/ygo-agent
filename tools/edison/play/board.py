#!/usr/bin/env python3
"""A board in the browser for a person to play the networks.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/play/board.py [--port 8765]

Then open http://localhost:8765 in a browser on this computer. One game at a time. The server listens on 127.0.0.1
only. Each game is recorded as play.py describes (EDISON_PLAY_OUT/games/<start time>/), outside the repository.

What the page is given: `edison_play view` for the person's seat, the person's options in words, the event log built
from those views, and the name, type and text of the cards the view names (nothing about a card it does not name).
The networks' moves are made by play.Game.networks_play; their probabilities and option rows go to the record only.

  GET  /              the page (board.html)
  GET  /api/state     the game as the person may know it; ?log=N gives the log from line N
  POST /api/new       {"you": LIST, "opponent": LIST, "first": "you"|"opponent"|"random", "search": 0|64|512}
  POST /api/play      {"index": I, "decision": N}    N counts the person's own decisions as the page saw it, so a late
                                                     click is refused
  POST /api/note      {"text": "..."}                kept with the decision it was written at
  POST /api/concede   {}
  POST /api/settings  {"auto_place": bool, "pace": seconds}
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import random
import sqlite3
import sys
import threading
import time
import traceback
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import play as G  # noqa: E402

P = G.P
SEARCH_SEEDS = 106000000  # 106000000-106999999: the search's seeds in games against a person
TYPE_BITS = [(0x1, "Monster"), (0x2, "Spell"), (0x4, "Trap"), (0x10, "Normal"), (0x20, "Effect"), (0x40, "Fusion"), (0x80, "Ritual"), (0x200, "Spirit"), (0x400, "Union"),
             (0x800, "Gemini"), (0x1000, "Tuner"), (0x2000, "Synchro"), (0x4000, "Token"), (0x10000, "Quick-Play"), (0x20000, "Continuous"), (0x40000, "Equip"),
             (0x80000, "Field"), (0x100000, "Counter"), (0x200000, "Flip"), (0x400000, "Toon")]
ATTRIBUTES = {1: "EARTH", 2: "WATER", 4: "FIRE", 8: "WIND", 16: "LIGHT", 32: "DARK", 64: "DIVINE"}
RACES = ["Warrior", "Spellcaster", "Fairy", "Fiend", "Zombie", "Machine", "Aqua", "Pyro", "Rock", "Winged Beast", "Plant", "Insect", "Thunder", "Dragon", "Beast",
         "Beast-Warrior", "Dinosaur", "Fish", "Sea Serpent", "Reptile", "Psychic", "Divine-Beast", "Creator God", "Wyrm", "Cyberse"]
PROMPT = {"select_idlecmd": "Your move", "select_battlecmd": "Battle Phase: attack or move on", "select_chain": "Respond?", "select_effectyn": "Activate this effect?",
          "select_yesno": "Yes or no?", "select_card": "Choose a card", "select_tribute": "Choose what to Tribute", "select_position": "Choose a battle position",
          "select_place": "Choose a zone", "select_option": "Choose one", "select_unselect_card": "Choose cards", "select_sum": "Choose cards (a total is needed)",
          "announce_number": "Choose a number", "select_counter": "Choose counters", "sort_card": "Choose the order", "announce_attrib": "Choose an Attribute"}


class Table:
    """The one game being played, and the thread that makes the networks' moves.

    The page is never given the live game. It is given the last published snapshot, and a snapshot is published only
    when the person is asked to decide, when the game is over, and after a move of the networks that changed something
    the person can see. So the page cannot tell whether the networks were asked anything in between: a prompt the
    networks decline (which the engine puts only to a seat that holds something to respond with) leaves no trace in
    what is published or in when. With a search this does not hold for time: the search takes a moment on every
    choice of the networks, and a pause can be noticed.
    """

    def __init__(self):
        self.lock = threading.RLock()        # the game and the engine
        self.shown = threading.Lock()        # the published snapshot
        self.game, self.engine, self.game_id, self.error = None, None, None, None
        self.snapshot = None
        self.settings = {"auto_place": True, "pace": 0.7}
        self.names, self.by_id = P.names_by_code(), P.names_by_id()
        self.lists = sorted(P.decks.registry())
        db = sqlite3.connect(P.decks.DB)
        self.cards = {}
        for code, name, desc, kind, atk, dfn, level, race, attribute in db.execute(
                "select t.id, t.name, t.desc, d.type, d.atk, d.def, d.level, d.race, d.attribute from texts t join datas d on d.id = t.id"):
            kinds = [w for bit, w in TYPE_BITS if kind & bit]
            self.cards[code] = {"name": name, "text": desc, "kinds": kinds, "atk": atk, "def": dfn, "level": level & 0xff,
                                "race": next((RACES[i] for i in range(len(RACES)) if race == 1 << i), ""), "attribute": ATTRIBUTES.get(attribute, "")}
        self.worker = None

    def new(self, you, opponent, first, search):
        with self.lock:
            if you not in self.lists or opponent not in self.lists:
                raise ValueError("no such list")
            seat = {"you": 0, "opponent": 1}.get(first)
            if seat is None:
                seat = random.SystemRandom().randrange(2)
            decks = [you, opponent] if seat == 0 else [opponent, you]
            order_seed = random.SystemRandom().randrange(1 << 62)
            how = None
            if search:
                how = {"budget": int(search), "depth": 48, "candidates": 4, "seed": SEARCH_SEEDS + 4000 * (order_seed % 249)}
            game_id = time.strftime("%Y%m%d-%H%M%S")
            engine = G.Engine()
            try:
                game = G.Game(engine, decks, person=seat, order_seed=order_seed, search=how, out=G.OUT / "games" / game_id, names=self.names, by_id=self.by_id)
            except Exception:
                engine.close()
                raise
            # The new game stands: the old one is put away only now.
            if self.game is not None and not self.game.over:
                self.game.abandoned = True
                self.game.over = True
                self.game.save()
            if self.engine is not None:
                self.engine.close()
            self.engine, self.game, self.game_id, self.error = engine, game, game_id, None
            game.asked_at = time.time()
            game.save()
            with self.shown:
                self.snapshot = None
            self.kick()

    def kick(self):
        with self.lock:
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(target=self.run, daemon=True)
                self.worker.start()

    def run(self):
        """Make every move that is not the person's choice: the networks' decisions, the person's forced ones, and
        zone choices when the person left those to the table. Publish as the class says."""
        while True:
            with self.lock:
                game = self.game
                if game is None:
                    return
                if game.over:
                    self.publish()
                    return
                before, changed = len(game.log), False
                try:
                    turn = game.to_act()
                    if turn == "networks":
                        game.networks_play()
                        changed = len(game.log) > before
                        if changed and not game.over and game.to_act() == "networks":
                            self.publish()
                    else:
                        opts = game.view["options"]
                        if len(opts) == 1 or (self.settings["auto_place"] and game.view["msg"] == "select_place"):
                            game.person_plays(0, auto=True)
                        else:
                            self.publish()
                            return
                except Exception as ex:  # noqa: BLE001  (the page must hear that it failed; the detail stays on this side)
                    print(f"game {self.game_id}: {type(ex).__name__}: {ex}", file=sys.stderr, flush=True)
                    traceback.print_exc()
                    self.error = "The game stopped on an error. What was played is kept in the record; the server's own log has the detail."
                    game.over = True
                    game.save()
                    self.publish()
                    return
                pace = self.settings["pace"]
            if changed and pace:
                time.sleep(pace)

    def play(self, index, decision):
        with self.lock:
            game = self.game
            if game is None or game.over or game.to_act() != "person":
                raise ValueError("it is not your decision")
            if decision != game.own:
                raise ValueError("the game has moved on since that click")
            game.person_plays(int(index))
            self.kick()

    def publish(self):
        """Put the game as the person may know it where the page reads it. Called with the game's lock held."""
        game = self.game
        view = json.loads(json.dumps(game.view))  # a copy for the page
        waiting = not game.over and game.to_act() == "person"
        codes = set()
        if view["status"] == "OK":
            # What the page has no use for, or must not have: card ids; the options as the binary gives them (their specs
            # carry Deck places; the page gets words); and, unless the person is the one asked, who is asked and what.
            view.pop("options", None)
            view.pop("decision", None)
            if not waiting:
                view.pop("seat", None)
                view.pop("msg", None)
            for s in view["seats"]:
                codes.update(s.get("hand_known", []))
                for place in ("hand", "monsters", "spells", "grave", "removed", "extra"):
                    for c in s.get(place, []):
                        c.pop("id", None)
                        if c["code"] is not None:
                            codes.add(c["code"])
            for entry in [t for link in view["chain"] for t in link["targets"]] + [x for x in (view["attack"] or {}).values() if x]:
                entry["card"].pop("id", None)
                if entry["card"]["code"] is not None:
                    codes.add(entry["card"]["code"])
            codes.update(link["code"] for link in view["chain"] if link["code"])
        else:
            view = {"status": "OVER"}
        options = game.options() if waiting else []
        codes.update(o["code"] for o in options if o["code"] is not None)
        mine = game.person
        snap = {"id": self.game_id, "you": mine, "lists": {"you": game.decks[mine], "opponent": game.decks[1 - mine]}, "over": game.over, "result": game.result(),
                "to_act": "person" if waiting else None, "decision": game.own, "view": view, "options": options,
                "prompt": self.prompt(game, options) if waiting else None,
                "log": list(game.log), "search": game.search,
                "last_choice": next((d["words"][d["chosen"]] for d in reversed(game.decisions) if d["by"] == "person" and not d.get("auto")), None),
                "cards": {str(c): self.cards.get(c, {"name": str(c), "text": "", "kinds": []}) for c in codes}}
        with self.shown:
            self.snapshot = snap

    @staticmethod
    def prompt(game, options):
        v = game.view
        # The only cards the engine asks a player to pick from their own hand in their own End Phase with nothing on the
        # chain are the ones over the hand limit.
        if (v["msg"] == "select_card" and v["phase"] == "end" and v["turn_player"] == game.person and not v["chain"]
                and options and all(o["at"] and o["at"]["place"] == "hand" and o["at"]["seat"] == game.person for o in options)):
            return "End Phase: discard for hand size"
        return PROMPT.get(v.get("msg"), v.get("msg"))

    def state(self, log_from=0):
        with self.shown:
            snap = self.snapshot
            out = {"lists": self.lists, "settings": dict(self.settings), "game": None, "error": self.error}
            if snap is not None:
                out["game"] = {**snap, "log": snap["log"][log_from:], "log_from": log_from, "log_length": len(snap["log"])}
            return out


TABLE = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Only this computer's own page: the Host must be this server by a local name, and so must a POST's Origin."""
        port = self.server.server_address[1]
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if self.headers.get("Host") not in hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in hosts}

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "refused"})
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            return self.send(200, (HERE / "board.html").read_bytes(), "text/html")
        if url.path == "/api/state":
            try:
                n = int(parse_qs(url.query).get("log", ["0"])[0])
            except ValueError:
                n = 0
            return self.send(200, TABLE.state(max(0, n)))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.local():
            return self.send(403, {"error": "refused"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= 65536:
                return self.send(400, {"error": "bad length"})
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                return self.send(400, {"error": "a JSON object is wanted"})
            path = urlparse(self.path).path
            if path == "/api/new":
                TABLE.new(body.get("you"), body.get("opponent"), body.get("first", "random"), int(body.get("search") or 0) if int(body.get("search") or 0) in (0, 64, 512) else 0)
            elif path == "/api/play":
                TABLE.play(int(body["index"]), int(body["decision"]))
            elif path == "/api/note":
                text = str(body.get("text", "")).strip()[:4000]
                with TABLE.lock:
                    if TABLE.game is not None and text:
                        TABLE.game.note(text)
            elif path == "/api/concede":
                with TABLE.lock:
                    if TABLE.game is not None and not TABLE.game.over:
                        TABLE.game.concede()
                        TABLE.publish()
            elif path == "/api/settings":
                with TABLE.lock:
                    if "auto_place" in body:
                        TABLE.settings["auto_place"] = bool(body["auto_place"])
                    if "pace" in body:
                        TABLE.settings["pace"] = min(3.0, max(0.0, float(body["pace"])))
                TABLE.kick()
            else:
                return self.send(404, {"error": "not found"})
            self.send(200, {"ok": True})
        except (ValueError, KeyError, TypeError) as ex:
            self.send(400, {"error": str(ex)})
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            self.send(500, {"error": "the server failed on that; its own log has the detail"})


def main():
    global TABLE
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    TABLE = Table()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"board ready: http://localhost:{args.port}  (games are recorded under {G.OUT / 'games'})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if TABLE.engine is not None:
            TABLE.engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
