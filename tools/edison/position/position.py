#!/usr/bin/env python3
"""Load a position from a transcribed game and show it, rank it, or find the seed a random step needs.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/position.py show SCRIPT
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/position.py rank SCRIPT [--round 7] [--budget 64 --depth 48 --max-candidates 4]
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/position.py find-seed SCRIPT --expect "hand 1 14558127" [--expect "grave 0 ..."]

A script replays a game from its opening: `decks`, `order`, `seed`, `top` and `play` lines, described at the top of
edison_position.cpp. The engine produces every piece of turn state itself; the script only fixes what the Decks hold and,
with `seed`, the random streams. A refused line is reported with its number and why, and the tool exits 3.

show prints the board in words (privileged: every hidden card, the Decks top first) and the numbered options of the last
decision with their hex rows, which a `play` line may carry to pin the option.

rank asks a round's three networks (round 7 unless --round says otherwise, exported as try_list.py does) for their policy
over the options and runs the search from the acting seat's view. The search sees only what that seat sees: it deals the
hidden cards from the opponent's list, which it assumes is known.

find-seed puts `seed N` before the last `play`, for N from 98000000 up, until the expectations hold after it: a random step
(a shuffle, a coin, a random discard) made the transcript's outcome, and this finds a stream that makes it too.
  hand S CODE...    seat S's hand holds these cards (as a multiset)
  grave S CODE...   the newest cards of seat S's Graveyard are these (in any order)

A `decks` line may name a .ydk file (relative to the script) instead of a registry list. The list takes the place of a
registry list the script does not use, as try_list.py does, and a list production's legality check refuses is refused here.
Both seats may name the same file (a mirror match): it then takes one registry place.

Environment: EDISON_POSITION_BIN names the binary (default build/forward_model/edison_position under this checkout) and
EDISON_POSITION_OUT the directory for prepared lists, registries, run copies and find-seed trials (default
/home/mada/ygo-agent/build/edison-position). Every file written there is written under a temporary name and renamed into
place, so processes sharing the directory never read a half-written file.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
from collections import Counter  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from pathlib import Path  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/edison/deckbuilder"))
sys.path.insert(0, str(ROOT / "tools/edison/search"))
import try_list as T  # noqa: E402  (native(), legality() and the networks' rounds)
import rank_position as RP  # noqa: E402  (describe())

sc, decks = T.sc, T.decks
BIN = Path(os.environ.get("EDISON_POSITION_BIN") or ROOT / "build/forward_model/edison_position")
OUT = Path(os.environ.get("EDISON_POSITION_OUT") or "/home/mada/ygo-agent/build/edison-position")
SEEDS = (98000000, 98099999)
POSITIONS = {1: "face-up attack", 2: "face-down attack", 4: "face-up defense", 8: "face-down defense"}
NO_NETS = ["--code-list", "v2", "--id-row-sha", "unused"]  # show and find-seed load no network


class Refused(SystemExit):
    pass


def words(line):
    return line.split("#", 1)[0].split()


def publish(path, text):
    """Writes text to path through a temporary file in the same directory and a rename: a reader sees the old file or the
    whole new one, never a part. Concurrent writers of the same content are harmless."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def ydk_text(zones):
    """decks.write_ydk's text, for publish()."""
    with tempfile.TemporaryDirectory() as d:
        decks.write_ydk(Path(d) / "list.ydk", zones)
        return (Path(d) / "list.ydk").read_text()


def prepare(script):
    """The script as the binary runs it, and the registry it runs on: a .ydk in `decks` takes the place of an unused list."""
    script = Path(script).resolve()
    lines = script.read_text().splitlines()
    registry = decks.registry()
    at = next((i for i, line in enumerate(lines) if words(line)[:1] == ["decks"]), None)
    if at is not None and len(words(lines[at])) == 3:
        named = words(lines[at])[1:]
        free = [k for k in sorted(registry) if k not in named]
        placed = {}  # resolved .ydk path -> registry name, so a mirror match from one file takes one place
        for n, word in enumerate(named):
            if not word.endswith(".ydk"):
                continue
            path = (script.parent / word).resolve()
            if path in placed:
                named[n] = placed[path]
                continue
            if not path.exists():
                raise Refused(f"{script} line {at + 1}: REFUSED: no file {path}")
            text = path.read_text()
            zones = decks.parse_ydk(text)
            name = "x_" + "".join(c if c.isalnum() else "_" for c in path.stem).lower()
            digest = hashlib.sha256(text.encode()).hexdigest()[:8]
            if name in registry or name in named:  # two files with one stem, or a stem that is a registry name: keep them apart
                name = f"{name}_{digest}"
            copy = publish(OUT / "lists" / f"{name}-{digest}.ydk", ydk_text({**zones, "side": []}))  # production discards the Side Deck
            legal, why = T.legality(copy)
            if not legal:
                raise Refused(f"{script} line {at + 1}: REFUSED: {path.name} is not legal in production: {why}")
            if not free:
                raise Refused(f"{script} line {at + 1}: REFUSED: no registry list left to replace")
            del registry[free.pop(0)]
            registry[name] = str(copy)
            named[n] = placed[path] = name
        lines[at] = "decks " + " ".join(named)
    text = "".join(f"{k} {Path(v).resolve()}\n" for k, v in sorted(registry.items()))
    reg = OUT / f"registry-{hashlib.sha256(text.encode()).hexdigest()[:8]}.txt"
    if not reg.exists() or reg.read_text() != text:
        publish(reg, text)
    body = "\n".join(lines) + "\n"
    copy = OUT / "run" / f"{script.stem}-{hashlib.sha256(body.encode()).hexdigest()[:12]}.txt"
    if not copy.exists() or copy.read_text() != body:
        publish(copy, body)
    return script, copy, reg


def run(command, original, copy, reg, extra=(), nice=False):
    """The binary on the prepared script. A refusal is reported against the original script and exits 3."""
    argv = [str(BIN), command, "--root", str(ROOT), "--registry", str(reg), "--script", str(copy), *extra]
    if nice:
        argv = ["nice", "-n", "19", *argv]
    done = subprocess.run(argv, cwd=ROOT / "scripts", capture_output=True, text=True)
    if done.returncode == 3:
        raise Refused(done.stderr.strip().replace(str(copy), str(original)))
    if done.returncode != 0:
        raise SystemExit(f"edison_position failed (exit {done.returncode}): {done.stderr.strip()[-2000:]}")
    return json.loads(done.stdout.splitlines()[-1])


class Serve:
    """`edison_position serve` on a registry: script ops one at a time, state, snapshot, restore, drop, hash. A refused op
    returns its answer with ok false and leaves the duel as it was; an engine failure returns void true, after which only
    restore, drop and quit are taken until a restore."""

    def __init__(self, reg, nice=True, extra=()):
        argv = [str(BIN), "serve", "--root", str(ROOT), "--registry", str(reg), *NO_NETS, *extra]
        if nice:
            argv = ["nice", "-n", "19", *argv]
        self.proc = subprocess.Popen(argv, cwd=ROOT / "scripts", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self.calls = 0

    def __call__(self, line):
        self.calls += 1
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        out = self.proc.stdout.readline()
        if not out:
            raise SystemExit(f"edison_position serve died on '{line}': {self.proc.stderr.read()[-2000:]}")
        return json.loads(out)

    def close(self):
        if self.proc.poll() is None:
            try:
                self("quit")
            except (SystemExit, BrokenPipeError):
                pass
            self.proc.wait(timeout=30)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def names_by_code():
    db = sqlite3.connect(decks.DB)
    return {r[0]: r[1] for r in db.execute("select id, name from texts")}


def names_by_id():
    """What describe() takes: the observation's card ids under the networks' code list."""
    return {cid: meta["name"] for cid, meta in decks.card_metadata().items()}


def board_words(shown, names):
    if shown["status"] == "OVER":
        return [f"The duel is over: winner seat {shown['winner']}."]
    b = shown["board"]
    name = lambda code: names.get(code, str(code))  # noqa: E731
    out = [f"{shown['decks'][0]} (seat 0) vs {shown['decks'][1]} (seat 1). Turn {b['turn']}, seat {b['turn_player']}'s, {b['phase']}. "
           f"Life points {b['lp'][0]} / {b['lp'][1]}."]
    for p, s in enumerate(b["seats"]):
        out.append(f"seat {p}:")
        out.append("  hand: " + (", ".join(name(c["code"]) + ("" if not c["face_up"] else " (revealed)") for c in s["hand"]) or "none"))
        for m in s["monsters"]:
            out.append(f"  monster zone {m['sequence']}: {name(m['code'])}, {POSITIONS.get(m['position'], m['position'])}, ATK {m['attack']} DEF {m['defense']}")
        for m in s["spells"]:
            out.append(f"  spell/trap zone {m['sequence']}: {name(m['code'])}, {'face-up' if m['face_up'] else 'set'}")
        out.append("  Graveyard (oldest first): " + (", ".join(name(c) for c in s["graveyard"]) or "none"))
        out.append("  banished: " + (", ".join(name(c["code"]) + ("" if c["face_up"] else " (face-down)") for c in s["banished"]) or "none"))
        out.append(f"  Extra Deck: {s['extra_count']} cards" + (", face-up: " + ", ".join(name(c) for c in s["extra_face_up"]) if s["extra_face_up"] else ""))
        out.append(f"  Deck ({s['deck_count']}, top first): " + ", ".join(name(c) for c in s["deck"]))
    return out


def show(args):
    original, copy, reg = prepare(args.script)
    shown = run("show", original, copy, reg, NO_NETS)
    if args.json:
        print(json.dumps(shown, indent=1))
        return 0
    print("\n".join(board_words(shown, names_by_code())))
    if shown["status"] == "OK":
        by_id = names_by_id()
        print(f"decision {shown['decision']} (script line {shown['line']}): seat {shown['seat']} to act, {shown['msg']}")
        for i, row in enumerate(shown["options"]):
            print(f"  [{i:2d}] {row}  {RP.describe(row, by_id)}")
    print(f"state hash {shown['state_hash']}")
    return 0


def rank(args):
    original, copy, reg = prepare(args.script)
    T.native(OUT / f"nets-round{args.round}", args.round)  # sets sc's networks, code list and identity row
    nets = [f"n{T.L.NUMBER[args.round]}{k}" for k in T.B.OPTIMIZERS]
    options = ["--budget", str(args.budget), "--depth", str(args.depth), "--max-candidates", str(args.max_candidates), "--search-seed", str(args.search_seed)]
    common = ["--codes-sha", sc.CODES_SHA, *sc.CODE_ARGS, *options]
    with ThreadPoolExecutor(len(nets)) as pool:
        results = list(pool.map(lambda net: run("rank", original, copy, reg, [*sc.net_args([net]), *common], nice=True), nets))
    if args.json:
        print(json.dumps(dict(zip(nets, results)), indent=1))
        return 0
    if results[0]["status"] == "OVER":
        print(f"The duel is over: winner seat {results[0]['winner']}.")
        return 0
    by_id = names_by_id()
    first = results[0]
    print(f"decision {first['decision']}: seat {first['seat']} to act. Round {args.round} networks; search budget {args.budget}, depth {args.depth}, "
          f"at most {args.max_candidates or 'all'} candidates. The search assumes the opponent's list is known.")
    for net, out in zip(nets, results):
        logits = [o["logit"] for o in out["options"]]
        top = max(logits)
        z = sum(math.exp(x - top) for x in logits)
        print(f"\n{net}: network's own estimate {100 * (out['network_value'] + 1) / 2:.1f}% for seat {out['seat']}; "
              f"{out['rollouts']} rollouts, {out['deals_ok']} deals, {out['deals_refused']} refused, {out['worlds_void']} void")
        ranked = sorted(out["options"], key=lambda o: -((o["mean"] + 1) / 2 if o["deals"] else -1))
        for o in ranked:
            p = math.exp(o["logit"] - top) / z
            if not o["deals"]:
                win = "   not searched"
            elif o["deals"] > 1:
                win = f"{50 * (o['mean'] + 1):5.1f}% ±{100 * 1.96 * o['error'] / 2:4.1f}"
            else:
                win = f"{50 * (o['mean'] + 1):5.1f}% ± ?  "
            marks = ("  search" if o["option"] == out["chosen"] else "") + ("  network" if o["option"] == out["greedy"] else "")
            print(f"  policy {100 * p:5.1f}%  search {win}  [{o['option']:2d}] {RP.describe(o['row'], by_id)}{marks}")
    return 0


def expectation(text):
    w = text.replace(",", " ").split()
    if len(w) < 3 or w[0] not in ("hand", "grave") or w[1] not in ("0", "1") or not all(x.isdigit() for x in w[2:]):
        raise SystemExit(f"--expect '{text}': want 'hand SEAT CODE...' or 'grave SEAT CODE...'")
    return w[0], int(w[1]), [int(x) for x in w[2:]]


def holds(shown, expects):
    if not shown.get("board"):
        return False
    for kind, seat, codes in expects:
        s = shown["board"]["seats"][seat]
        if kind == "hand" and Counter(codes) - Counter(c["code"] for c in s["hand"]):
            return False
        if kind == "grave" and (len(s["graveyard"]) < len(codes) or Counter(s["graveyard"][len(s["graveyard"]) - len(codes):]) != Counter(codes)):
            return False
    return True


def find_seed(args):
    expects = [expectation(e) for e in args.expect]
    original, copy, reg = prepare(args.script)
    lines = copy.read_text().splitlines()
    last = max((i for i, line in enumerate(lines) if words(line)[:1] == ["play"]), default=None)
    if last is None:
        raise SystemExit("find-seed needs a play line: the seed goes before the last one")
    if last > 0 and words(lines[last - 1])[:1] == ["seed"]:
        raise SystemExit(f"line {last} already seeds the last play; remove it to search again")
    first, end = args.start, min(args.start + args.tries, SEEDS[1] + 1)
    if first < SEEDS[0] or first >= end:
        raise SystemExit(f"seeds must stay in {SEEDS[0]}-{SEEDS[1]}")
    trials = OUT / "find-seed"
    trials.mkdir(parents=True, exist_ok=True)

    def attempt(n):
        path = trials / f"{copy.stem}-{os.getpid()}-{n}.txt"  # two find-seeds of one script must not share a trial file
        path.write_text("\n".join(lines[:last] + [f"seed {n}"] + lines[last:]) + "\n")
        try:
            shown = run("show", original, path, reg, NO_NETS, nice=True)
        finally:
            path.unlink(missing_ok=True)
        return n, holds(shown, expects)

    with ThreadPoolExecutor(args.workers) as pool:
        for chunk in range(first, end, 4 * args.workers):
            for n, ok in pool.map(attempt, range(chunk, min(chunk + 4 * args.workers, end))):
                if ok:
                    print(f"seed {n} holds every expectation: insert 'seed {n}' before line {last + 1} of {original}")
                    if args.write:
                        body = original.read_text().splitlines()
                        body.insert(last, f"seed {n}")
                        original.write_text("\n".join(body) + "\n")
                        print(f"written into {original}")
                    return 0
    print(f"no seed in {first}-{end - 1} holds the expectations")
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("show")
    p.add_argument("script")
    p.add_argument("--json", action="store_true", help="the binary's JSON instead of words")
    p = sub.add_parser("rank")
    p.add_argument("script")
    p.add_argument("--round", type=int, default=T.L.LAST, help="which round's networks: 0 the sealed ones, 1 to 7 the loop's")
    p.add_argument("--budget", type=int, default=64)
    p.add_argument("--depth", type=int, default=48)
    p.add_argument("--max-candidates", type=int, default=4)
    p.add_argument("--search-seed", type=int, default=1)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("find-seed")
    p.add_argument("script")
    p.add_argument("--expect", action="append", required=True, help="'hand SEAT CODE...' or 'grave SEAT CODE...'; repeat for more")
    p.add_argument("--start", type=int, default=SEEDS[0])
    p.add_argument("--tries", type=int, default=400)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--write", action="store_true", help="insert the seed line into the script itself")
    args = parser.parse_args()
    try:
        return {"show": show, "rank": rank, "find-seed": find_seed}[args.command](args)
    except Refused as refused:
        print(refused.code, file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
