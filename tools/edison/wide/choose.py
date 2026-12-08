#!/usr/bin/env python3
"""Choose the cards a wider pilot adds, and the lists it trains on to learn them.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/choose.py --matches DIR [--cards 80] [--cover 2]

DIR is what tools/edison/position/import_exports.py wrote: tournament matches with both decklists, kept outside the
repository. Only counts are taken from it. The lists trained on come from the committed corpus (assets/edison/corpus).

Cards. A match's game 1 is fully known when the networks know every Main and Extra Deck card of both lists; every game
of it is when they know every Side Deck card too. Cards are added one at a time, each time the card that completes the
most matches, a match counting once for its game 1 and once for all its games; ties go to the card more matches hold.

Lists. A card is known by being played: a list must hold it in its Main or Extra Deck. Corpus lists are added one at a
time, each time the list that brings the most chosen cards not yet held by --cover lists, ties to the list with fewer
cards outside the choice, then to the lower id. A card that corpus lists hold only in the Side Deck is reached by a
"sided" list: a corpus list with some of its chosen Side Deck cards added to the Main Deck and nothing taken out, so
it is legal as it stands and at most --main cards. What players take out is not in any source.

Writes tools/edison/wide/cards.json and lists.json, and the sided lists to assets/edison/wide/.
"""
import argparse, json, sqlite3, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for d in ("learner", "deckbuilder"):
    sys.path.insert(0, str(HERE.parent / d))
import decks  # noqa: E402

CORPUS = ROOT / "assets/edison/corpus"
SIDED = ROOT / "assets/edison/wide"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--matches", required=True, type=Path)
    ap.add_argument("--cards", type=int, default=80)
    ap.add_argument("--cover", type=int, default=2, help="lists that should hold each chosen card")
    ap.add_argument("--main", type=int, default=44, help="the largest Main Deck a list may have, sided or not")
    ap.add_argument("--legal", action="store_true", help="ask production whether each sided list is legal")
    ap.add_argument("--replace", action="store_true", help="write the choice over the one already made. Never once networks are built on it")
    args = ap.parse_args()
    if getattr(decks, "WIDE", False):
        sys.exit("run this without the wide switch: it chooses against the cards the networks knew before widening")
    chosen_before = (HERE / "lists.json").exists()
    if chosen_before and not args.replace:
        print("a choice is already written: this run compares with it and writes nothing (--replace to write)")
    import tempfile
    sided_dir = Path(tempfile.mkdtemp()) if chosen_before and not args.replace else SIDED
    ids = {code: cid for cid, code in decks.load_codes(decks.CODES_V2)[1].items()}
    known = {int(c) for c in json.loads(decks.IDENTITY.read_text())["known"]}
    db = sqlite3.connect(decks.DB)
    name = dict(db.execute("select id, name from texts"))
    alias = dict(db.execute("select id, alias from datas"))
    base = lambda c: alias[c] if alias.get(c) and decks.is_artwork(c, alias[c]) else c
    new = lambda codes: {base(c) for c in codes if ids.get(c) not in known}
    zones = lambda p: decks.parse_ydk(Path(p).read_text())

    # --- cards
    rows = [r for r in json.loads((args.matches / "summary.json").read_text()) if r["status"] == "ok" and r["published"] == 2]
    game1, every = [], []
    for r in rows:
        home = args.matches / r["event"] / f"{r['n']:02d}"
        a, b = zones(home / "A.ydk"), zones(home / "B.ydk")
        game1.append(new(a["main"] + a["extra"] + b["main"] + b["extra"]))
        every.append(new(sum(a.values(), []) + sum(b.values(), [])))
    outside = sorted({c for s in every for c in s if c not in ids})
    left1, left2 = [set(s) for s in game1], [set(s) for s in every]
    before = (sum(not s for s in left1), sum(not s for s in left2))
    chosen = []
    while len(chosen) < args.cards:
        pool = {c for s in left2 for c in s if c in ids}
        if not pool:
            break
        c = max(pool, key=lambda c: (sum(s == {c} for s in left1) + sum(s == {c} for s in left2), sum(c in s for s in left1) + sum(c in s for s in left2), -c))
        chosen.append(c)
        for s in left1 + left2:
            s.discard(c)
    after = (sum(not s for s in left1), sum(not s for s in left2))
    target = set(chosen)

    # --- lists
    corpus = [l for l in json.loads((CORPUS / "manifest.json").read_text())["lists"] if l["production_legal"]]
    held = {c: 0 for c in target}
    wanted = lambda cards: sum(held[c] < args.cover for c in cards)

    def options(l):
        """This list as it stands, and with the chosen Side Deck cards that are least held added, up to --main cards."""
        z = zones(CORPUS / l["ydk"])
        plain = new(z["main"] + z["extra"])
        out = [(wanted(plain & target), l["list_id"], False, plain & target, len(plain - target), [])] if plain & target and len(z["main"]) <= args.main else []
        side = sorted({base(c) for c in z["side"] if base(c) in target and ids.get(c) not in known and held[base(c)] < args.cover}, key=lambda c: (held[c], c))
        add = []
        for card in side:
            copies = [c for c in z["side"] if base(c) == card]
            if len(z["main"]) + len(add) + len(copies) <= args.main:
                add += copies
        if add:
            both = new(z["main"] + z["extra"] + add)
            out.append((wanted(both & target), l["list_id"], True, both & target, len(both - target), add))
        return out

    picked, used = [], set()
    while True:
        open_ = [o for l in corpus if l["list_id"] not in used for o in options(l) if o[0]]
        if not open_:
            break
        o = max(open_, key=lambda o: (o[0], not o[2], -o[4], -int(o[1][2:])))  # most still wanted; as it stands before sided
        picked.append(o)
        used.add(o[1])
        for c in o[3]:
            held[c] += 1
    by_id = {l["list_id"]: l for l in corpus}
    sided_dir.mkdir(parents=True, exist_ok=True)
    for stale in sided_dir.glob("*.ydk"):
        stale.unlink()
    lists, brought = [], set()
    for _, lid, sided, cards, extra, add in picked:
        l, z = by_id[lid], zones(CORPUS / by_id[lid]["ydk"])
        entry = {"name": f"w_{lid}" + ("s" if sided else ""), "corpus": lid, "archetype": l["archetype"], "sided": sided, "main": len(z["main"]) + len(add),
                 "chosen": sorted(name[c] for c in cards), "outside_the_choice": extra}
        if sided:
            path = sided_dir / f"{lid}s.ydk"
            rest = list(z["side"])
            for c in add:
                rest.remove(c)
            decks.write_ydk(path, {"main": z["main"] + add, "extra": z["extra"], "side": rest})
            entry.update(ydk=str((SIDED / path.name).relative_to(ROOT)), added_from_side=sorted(name[c] for c in add), sha256=decks.digest(path))
            if args.legal:
                import try_list
                entry["legal"], why = try_list.legality(path)
                if not entry["legal"]:
                    entry["why"] = why[:200]
            brought |= new(z["main"] + z["extra"] + add)
        else:
            entry.update(ydk=str((CORPUS / l["ydk"]).relative_to(ROOT)), sha256=decks.digest(CORPUS / l["ydk"]))
            brought |= new(z["main"] + z["extra"])
        lists.append(entry)
    cards = [{"code": c, "name": name[c], "matches_game1": sum(c in s for s in game1), "matches_any_game": sum(c in s for s in every),
              "lists": held[c]} for c in chosen]
    cards_text = (json.dumps({
        "note": "Cards the wider pilot adds, in the order chosen. Counts are of tournament matches with both lists published.",
        "matches": len(rows), "fully_known_before": {"game1": before[0], "every_game": before[1]},
        "fully_known_after": {"game1": after[0], "every_game": after[1]},
        "fully_known_with_all_the_lists_bring": {"game1": sum(not (s1 - brought - target) for s1 in game1), "every_game": sum(not (s2 - brought - target) for s2 in every)},
        "outside_code_list": [name[c] for c in outside], "cards": cards}, indent=1) + "\n")
    lists_text = (json.dumps({
        "note": "Lists added to the 21 training lists. A sided list is a corpus list with its chosen Side Deck cards added to the Main Deck.",
        "cover": args.cover, "largest_main": args.main, "lists": lists,
        "also_known": sorted(name[c] for c in brought - target)}, indent=1) + "\n")
    if sided_dir is SIDED:
        (HERE / "cards.json").write_text(cards_text)
        (HERE / "lists.json").write_text(lists_text)
    else:
        strip = lambda text: [{k: v for k, v in l.items() if k not in ("legal", "why")} for l in json.loads(text)["lists"]]
        same = json.loads(cards_text) == json.loads((HERE / "cards.json").read_text()) and strip(lists_text) == strip((HERE / "lists.json").read_text())
        print("the same choice as the one written" if same else "NOT the choice that is written")
        if not same:
            sys.exit(1)
    print(f"matches {len(rows)} | fully known, game 1: {before[0]} -> {after[0]} | every game: {before[1]} -> {after[1]} | cards {len(chosen)}")
    print(f"lists {len(lists)} ({sum(l['sided'] for l in lists)} sided) | chosen cards held by fewer than {args.cover} lists: "
          f"{sorted((name[c], n) for c, n in held.items() if n < args.cover)}")
    print(f"cards outside the choice these lists also bring: {len(brought - target)} | main sizes {sorted(l['main'] for l in lists)}")
    print(f"fully known with those too, game 1: {sum(not (s1 - brought - target) for s1 in game1)} | every game: {sum(not (s2 - brought - target) for s2 in every)}")
    from collections import Counter
    print("archetypes", Counter(l["archetype"] for l in lists).most_common())
    if args.legal:
        print("sided lists legal:", sum(bool(l.get("legal")) for l in lists if l["sided"]), "of", sum(l["sided"] for l in lists))


if __name__ == "__main__":
    main()
