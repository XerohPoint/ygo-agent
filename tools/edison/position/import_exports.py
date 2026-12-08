#!/usr/bin/env python3
"""Turn a folder of exported matches into logs and decklist files with the players named A and B.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/import_exports.py --raw DIR --out DIR [--legal]

An export is one match as text: a header, the two decklists where the tournament published them, and the Dueling Book
replay log (duel_log.py describes it). DIR for --raw holds one folder an event, one file a match. For each match this writes

    OUT/<EVENT>/<NN>/log.txt     the log again in the copied layout, A being whoever goes first in game 1. Chat is blanked
    OUT/<EVENT>/<NN>/A.ydk B.ydk the published lists, each given to the seat whose game-1 draws it holds
    OUT/<EVENT>/<NN>/meta.json   deck types, list sizes, cards the networks do not know, and for each game who went first,
                                 turns, plays, how it ended, and cards drawn that are not on the main list (sided in)

and OUT/summary.json, and prints the totals. --legal also asks production whether each distinct list is legal.

Exports carry the players' names. They are read to tell the two lists apart and to find the winner, and nothing written
holds them. Both DIRs belong where git does not commit from (build/ is ignored): OUT is emptied first.
"""
import argparse, hashlib, json, re, shutil, sqlite3, subprocess, sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
HERE = Path(__file__).resolve().parent
for d in ("position", "deckbuilder", "distill"):
    sys.path.insert(0, str(HERE.parent / d))
import duel_log as DL, try_list as TL  # noqa: E402
decks = TL.decks
OUT, LEGAL = None, False
PLAYS = ("summon", "activate", "effect", "attack", "end")
key = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
_tables = {}


def tables():
    if not _tables:
        db = sqlite3.connect(decks.DB)
        ids = {code: cid for cid, code in decks.load_codes(decks.CODES_V2)[1].items()}
        by_name = {}
        for code, name in db.execute("select id, name from texts"):
            by_name.setdefault(name, []).append(code)
        corpus = json.loads((HERE.parents[2] / "assets/edison/corpus/manifest.json").read_text())["lists"]
        types = {a["archetype_source"] for l in corpus for a in l["appearances"]} | {l["archetype_source"] for l in corpus} | {"Other"}
        _tables.update(types=types, ids=ids, by_name=by_name, known={int(c) for c in json.loads(decks.IDENTITY.read_text())["known"]})
    return _tables


def code_of(name):
    t = tables()
    c = sorted(t["by_name"].get(name, []), key=lambda c: (c not in t["ids"], c))  # the printing the engine's list holds, lowest first
    return c[0] if c else None


def one(args):
    event, number, path, home = args
    out = {"event": event, "n": number, "status": "ok", "notes": []}
    try:
        text = Path(path).read_text(errors="replace").replace("\r", "")
        events, unread = DL.read(text)
        out["unread"] = len(unread)
        fields, lists = DL.read_export(text)
        g = DL.games(events)
        if not events or 1 not in g or g[1]["first"] is None:
            out["status"] = "no usable log"
            return out
        home = Path(home)
        home.mkdir(parents=True, exist_ok=True)
        meta = {"event": event, "round": fields.get("Round"), "date": fields.get("Date"), "lists": {}, "games": {}}
        # the log again from its events, in the copied layout, players as A and B, nothing anyone typed
        said = [l["name"] for l in lists] + DL._actors(text)
        names = {key(n) for n in said}
        whole = [re.compile(r"(?<!\w)" + re.escape(n.strip().lower()) + r"(?!\w)") for n in said if n.strip()]  # for names too short or too odd for key()
        body, at = [], None
        for e in events:
            if (e["game"], e["turn"]) != at:
                at = (e["game"], e["turn"])
                body.append(f"---------(Game {at[0]} - Turn {at[1]})---------")
            what = e["text"]
            if e["kind"] == "note" and (what.startswith(('"', "(chat)")) or any(len(n) >= 3 and n in key(what) for n in names) or any(w.search(what.lower()) for w in whole)):
                what = '"..."'
            body.append(f"[{e['t'] // 60}:{e['t'] % 60:02d}] {e['actor']}: {what}" if e["actor"] else f"[{e['t'] // 60}:{e['t'] % 60:02d}] {what}")
        joined = "\n".join(body) + "\n"
        again, un2 = DL.read(joined)
        same = [(e["kind"], e["actor"], e["game"], e["turn"]) for e in again] == [(e["kind"], e["actor"], e["game"], e["turn"]) for e in events]
        if un2 or not same:
            out["notes"].append("the rewritten log does not read back the same: log not written")
        else:
            (home / "log.txt").write_text("# Dueling Book replay log from an export. Players are A (first in game 1) and B. Not for the repository.\n" + joined)
        out["digest"] = hashlib.sha256(joined.encode()).hexdigest()[:16]
        # lists: which seat a list belongs to is settled by the cards that seat drew in game 1
        drawn = {s: [e["card"] for e in g[1]["events"] if e["kind"] == "draw" and e["actor"] == s and e["card"]] for s in "AB"}
        fit = lambda l, s: sum(c in l["main"] for c in drawn[s]) / max(1, len(drawn[s]))
        seats = {}
        have = [l for l in lists if l["published"]]
        if len(lists) == 2 and len(have) == 2:
            a = 0 if fit(lists[0], "A") + fit(lists[1], "B") >= fit(lists[0], "B") + fit(lists[1], "A") else 1
            seats = {"A": lists[a], "B": lists[1 - a]}
        elif len(lists) == 2 and len(have) == 1:
            s = "A" if fit(have[0], "A") >= fit(have[0], "B") else "B"
            other = lists[1] if lists[0] is have[0] else lists[0]
            seats = {s: have[0], "AB"[s == "A"]: other}
        elif len(lists) == 2:  # neither published: the header's order against the names in the log cannot be trusted, so types only
            out["notes"].append("neither list published")
        out["published"] = len(have)
        win = fields.get("Winner")
        t = tables()
        for seat, l in sorted(seats.items()):
            if win and key(l["name"]) == key(win):
                meta["winner"] = seat
            # a deck type is written only if it is one the committed corpus already names: a header is split by guess,
            # and nothing a guess could cut from a player's name is written
            info = {"type": l["type"] if l["type"] in t["types"] else "", "published": l["published"]}
            if info["type"] != l["type"]:
                out["notes"].append("a deck type the corpus does not name: left blank")
            if l["published"]:
                zones, missing = {}, []
                for zone in ("main", "extra", "side"):
                    codes = [code_of(n) for n in l[zone]]
                    missing += sorted({n for n, c in zip(l[zone], codes) if c is None})
                    zones[zone] = [c for c in codes if c is not None]
                blind = {n: c for n, c in Counter(l["main"]).items() if t["ids"].get(code_of(n)) not in t["known"]}
                info.update(main=len(l["main"]), extra=len(l["extra"]), side=len(l["side"]), names_not_in_database=missing, main_copies_not_known=sum(blind.values()),
                            not_known=blind, game1_fit=round(fit(l, seat), 3), sha=hashlib.sha256(json.dumps(zones, sort_keys=True).encode()).hexdigest()[:12])
                if not missing:
                    decks.write_ydk(home / f"{seat}.ydk", zones)
            meta["lists"][seat] = info
        for n, x in g.items():
            kinds = Counter(e["kind"] for e in x["events"])
            texts = Counter(e["text"] for e in x["events"] if e["kind"] == "note")
            end = "conceded" if kinds["concede"] else "lost" if texts["Lost Duel"] else "timed out" if texts["Timed out"] else "no ending logged"
            game = {"first": x["first"], "turns": max(e["turn"] for e in x["events"]), "plays": sum(kinds[k] for k in PLAYS), "end": end}
            for s, l in seats.items():
                if l["published"]:
                    seen = Counter(e["card"] for e in x["events"] if e["actor"] == s and e["kind"] in ("draw", "mill") and e["card"])
                    game[f"{s}_off_main"] = sorted(c for c in seen if c not in l["main"])
                    game[f"{s}_off_list"] = sorted(c for c in seen if c not in l["main"] and c not in l["side"])
            meta["games"][n] = game
        (home / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
        out.update(meta=meta, events=len(events))
    except Exception as error:  # one bad file must not stop the rest; the reason is kept
        out["status"] = f"error: {type(error).__name__}: {str(error)[:160]}"
    return out


def legal(path):
    ok, why = TL.legality(Path(path))
    return ok, None if ok else (why or "")[:200]  # the reason is the child's last stderr line, which for a legal list is only noise


def main():
    global OUT, LEGAL
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", required=True, type=Path, help="a folder of event folders of exported matches")
    ap.add_argument("--out", required=True, type=Path, help="where the matches are written; emptied first")
    ap.add_argument("--legal", action="store_true", help="ask production whether each distinct list is legal")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    OUT, LEGAL = args.out.resolve(), args.legal
    repo = HERE.parents[2]
    for folder in (OUT, args.raw.resolve()):  # inside the repository only where git ignores it, as it does build/
        if (repo == folder or repo in folder.parents) and subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", str(folder)]).returncode != 0:
            sys.exit(f"{folder} is a place git would commit from: exports and what is made from them are kept out of the repository")
    if OUT.exists() and any(OUT.iterdir()) and not (OUT / "summary.json").exists():
        sys.exit(f"{OUT} holds something other than an earlier import: not emptied")
    jobs = []
    for folder in sorted(p for p in args.raw.iterdir() if p.is_dir()):
        for number, path in enumerate(sorted(folder.glob("*.txt")), 1):
            jobs.append((folder.name, number, str(path), str(OUT / folder.name / f"{number:02d}")))
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    with Pool(args.workers) as pool:
        results = pool.map(one, jobs, chunksize=8)
        ok = [r for r in results if r["status"] == "ok"]
        if LEGAL:
            first = {}
            for r in ok:
                for seat, l in r["meta"]["lists"].items():
                    if l.get("sha") and not l["names_not_in_database"]:
                        first.setdefault(l["sha"], str(OUT / r["event"] / f"{r['n']:02d}" / f"{seat}.ydk"))
            verdict = dict(zip(first, pool.map(legal, first.values(), chunksize=4)))
            for r in ok:
                for l in r["meta"]["lists"].values():
                    if l.get("sha") in verdict:
                        l["legal"], l["why"] = verdict[l["sha"]]
                (OUT / r["event"] / f"{r['n']:02d}" / "meta.json").write_text(json.dumps(r["meta"], indent=1) + "\n")
    (OUT / "summary.json").write_text(json.dumps(results, indent=1) + "\n")
    print("files", len(results), "events", len({r["event"] for r in results}), dict(Counter(r["status"][:70] for r in results)))
    print("log lines read", sum(r["events"] for r in ok), "unread", sum(r.get("unread", 0) for r in results), "| identical logs", len(ok) - len({r["digest"] for r in ok}))
    print("matches by lists published", dict(Counter(r["published"] for r in ok)))
    games = [(r, n, x) for r in ok for n, x in r["meta"]["games"].items()]
    print("games", len(games), "turns", sum(x["turns"] for _, _, x in games), "plays", sum(x["plays"] for _, _, x in games), "| ended:", dict(Counter(x["end"] for _, _, x in games)),
          "| games a match", dict(Counter(len(r["meta"]["games"]) for r in ok)), "| no first player", sum(x["first"] is None for _, _, x in games))
    both = [r for r in ok if r["published"] == 2]
    usable = lambda r: not any(l.get("names_not_in_database") for l in r["meta"]["lists"].values())
    exact = [r for r in both if usable(r) and not r["meta"]["games"][1].get("A_off_main") and not r["meta"]["games"][1].get("B_off_main")]
    print("two-list matches", len(both), "| game 1 fits both main lists", len(exact), "| games in two-list matches", sum(len(r["meta"]["games"]) for r in both),
          "| plays in them", sum(x["plays"] for r in both for x in r["meta"]["games"].values()), "| game-1 plays in exact", sum(r["meta"]["games"][1]["plays"] for r in exact))
    seat_fit = Counter(round(l["game1_fit"], 1) for r in ok for l in r["meta"]["lists"].values() if l["published"])
    print("published lists", sum(seat_fit.values()), "game-1 fit", sorted(seat_fit.items()))
    later = [(r, n, x) for r in both for n, x in r["meta"]["games"].items() if n != 1]
    print("later games in two-list matches", len(later), "| with a card off both main and side:", sum(bool(x.get("A_off_list") or x.get("B_off_list")) for _, _, x in later),
          "| side cards seen in", sum(bool(x.get("A_off_main") or x.get("B_off_main")) for _, _, x in later))
    off = Counter(c for r in both for n, x in r["meta"]["games"].items() for s in "AB" for c in x.get(f"{s}_off_list", []))
    print("cards drawn on neither the main nor the side list:", sum(off.values()), off.most_common(8))
    missing = Counter(n for r in ok for l in r["meta"]["lists"].values() for n in l.get("names_not_in_database", []))
    print("card names not in the database:", dict(missing.most_common(12)))
    types = Counter(l["type"] for r in ok for l in r["meta"]["lists"].values())
    print("deck types", len(types), "seats", sum(types.values()), types.most_common(30))
    pairs = Counter(" v ".join(sorted(l["type"] for l in r["meta"]["lists"].values())) for r in both)
    print("two-list pairings", len(pairs), pairs.most_common(15))
    blind = Counter()
    for r in ok:
        for l in r["meta"]["lists"].values():
            blind.update(l.get("not_known", {}))
    clean = [r for r in both if all(l["main_copies_not_known"] == 0 for l in r["meta"]["lists"].values())]
    few = [r for r in both if all(l["main_copies_not_known"] <= 3 for l in r["meta"]["lists"].values())]
    print("two-list matches with no unknown main card:", len(clean), "games", sum(len(r["meta"]["games"]) for r in clean), "| at most 3 a list:", len(few), "games", sum(len(r["meta"]["games"]) for r in few))
    print("distinct unknown main cards", len(blind), "copies", sum(blind.values()), blind.most_common(40))
    lists = {l["sha"]: l for r in ok for l in r["meta"]["lists"].values() if l.get("sha")}
    print("distinct published lists", len(lists), "| main sizes", sorted(Counter(l["main"] for l in lists.values()).items()))
    if LEGAL:
        print("legal", sum(bool(l.get("legal")) for l in lists.values()), "of", sum("legal" in l for l in lists.values()), "| not legal:", Counter(l.get("why", "")[:90] for l in lists.values() if l.get("legal") is False).most_common(8))
    print("dates", min(r["meta"]["date"] for r in ok if r["meta"]["date"]), "to", max(r["meta"]["date"] for r in ok if r["meta"]["date"]))
    print("notes", dict(Counter(n[:70] for r in results for n in r.get("notes", []))))
    for r in results:
        if r["status"] != "ok":
            print("  ", r["event"], r["n"], r["status"])


if __name__ == "__main__":
    main()
