#!/usr/bin/env python3
"""Build or check the wide identity map, tools/edison/wide/identity_wide.json.

    tools/edison/wide/run.py tools/edison/wide/identity.py [--write]

The map is made by decks.build_identity and decks.write_identity themselves, unchanged, on the 72 lists the wide
switch gives registry(). Before anything is written, every id known under identity_v2.json must read the same row
under the new map: stored training rows hold rows, not card ids. If one moves, this stops and names it.
Without --write it only checks that the file on disk is what the rule gives now, and prints the counts.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402


def compare(decks):
    """{counts and lists}: the wide map against identity_v2, from the files on disk."""
    _, v2 = decks.load_identity(decks.IDENTITY_V2)
    _, wide = decks.load_identity(W.IDENTITY_WIDE)
    return describe(decks, v2, wide)


def describe(decks, v2, wide):
    unknown = len(v2) - 1
    _, codes = decks.load_codes(decks.CODES_V2)
    db = sqlite3.connect(decks.DB)
    data = {r[0]: (r[1], r[2]) for r in db.execute("select id, alias, type from datas")}
    name = dict(db.execute("select id, name from texts"))
    base = lambda code: data[code][0] if decks.is_artwork(code, data[code][0]) else code
    known_v2 = np.nonzero((v2 != 0) & (v2 != unknown))[0]
    known_wide = np.nonzero((wide != 0) & (wide != unknown))[0]
    moved = [int(i) for i in known_v2 if wide[i] != v2[i]]
    lost = [int(i) for i in known_v2 if wide[i] == unknown]
    new = [int(i) for i in known_wide if v2[i] == unknown]
    token = lambda i: bool(data[codes[i]][1] & decks.TYPE_TOKEN)
    new_cards = sorted({base(codes[i]) for i in new if not token(i)})
    new_tokens = [i for i in new if token(i)]
    lists = json.loads(W.LISTS.read_text())
    chosen = {c["code"] for c in json.loads(W.CARDS.read_text())["cards"]}
    also = set(lists["also_known"])
    expected_names = {name[c] for c in chosen} | also
    got_names = {name[c] for c in new_cards}
    return {
        "v2": {"known_ids": len(known_v2), "rows": len(set(v2[known_v2].tolist()))},
        "wide": {"known_ids": len(known_wide), "rows": len(set(wide[known_wide].tolist()))},
        "moved_rows": [{"id": i, "code": codes[i], "name": name[codes[i]], "v2_row": int(v2[i]), "wide_row": int(wide[i])} for i in moved],
        "no_longer_known": lost,
        # For every id, the v2 row of its wide row is its v2 row: rows stored under the wide map become rows under v2 by
        # one lookup, the way phase 2's narrow set reads the new rows.
        "v2_of_wide_row_is_v2_row": bool(np.array_equal(v2[wide], v2)),
        "newly_known": {"ids": len(new), "rows": len(set(wide[new].tolist())), "cards": len(new_cards),
                        "card_rows": len({int(wide[i]) for i in new if not token(i)}), "token_ids": len(new_tokens),
                        "token_rows": len({int(wide[i]) for i in new_tokens}),
                        "token_names": sorted({name[codes[i]] for i in new_tokens})},
        "expected_cards": {"chosen": len(chosen), "also_known": len(also), "together": len(expected_names),
                           "chosen_not_known": sorted(name[c] for c in chosen if name[c] not in got_names),
                           "also_known_not_known": sorted(also - got_names),
                           "known_but_not_expected": sorted(got_names - expected_names)},
        "new_ids": new}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    decks = W.require_wide()
    if decks.digest(decks.IDENTITY_V2) != W.IDENTITY_V2_SHA:
        raise SystemExit("identity_v2.json is not the one the networks were trained on")
    if args.write:
        codes, ids, row_of, played, tokens = decks.build_identity()
        _, v2 = decks.load_identity(decks.IDENTITY_V2)
        wide = np.full_like(v2, len(v2) - 1)
        wide[0] = 0
        for code, target in row_of.items():
            wide[ids[code]] = ids[target]
        report = describe(decks, v2, wide)
        if report["moved_rows"] or report["no_longer_known"]:
            print(json.dumps({k: report[k] for k in ("moved_rows", "no_longer_known")}, indent=1))
            raise SystemExit("an id known under identity_v2 reads another row under the wide map: nothing written")
        decks.write_identity()  # to decks.IDENTITY, which the switch points at identity_wide.json
    elif not W.IDENTITY_WIDE.exists():
        raise SystemExit("no wide map yet: run with --write")
    else:
        # The file must be what the rule gives now.
        codes, ids, row_of, played, tokens = decks.build_identity()
        _, wide = decks.load_identity()
        again = np.full_like(wide, len(wide) - 1)
        again[0] = 0
        for code, target in row_of.items():
            again[ids[code]] = ids[target]
        if not np.array_equal(again, wide):
            raise SystemExit("identity_wide.json is not what build_identity gives on the 72 lists now")
    report = compare(decks)
    report["identity_wide_sha256"] = decks.digest(W.IDENTITY_WIDE)
    shown = {k: v for k, v in report.items() if k != "new_ids"}
    print(json.dumps(shown, indent=1))
    if report["moved_rows"] or report["no_longer_known"] or not report["v2_of_wide_row_is_v2_row"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
