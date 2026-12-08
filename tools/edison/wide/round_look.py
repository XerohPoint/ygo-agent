#!/usr/bin/env python3
"""Two descriptive looks at a finished wide round. Neither is part of the reading stated in docs/edison-wide-pilot.md.

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/round_look.py split OUT.json
    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/wide/run.py tools/edison/wide/round_look.py rows OUT.json

split  each group's score by whose list its first side pilots: an added list against an old one, an old one against
       an added one, an added one against an added one. Every pair is played from both seats, so the first two lines
       are the same pairs seen from either side, and the deck decides most of them: compare a line of one group with
       100 less the other line, not with 50.
rows   how far the newly known cards' rows are from the unknown row after training, beside how far apart two cards
       known all along sit.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402

W.require_wide()
import wide_round as R  # noqa: E402


def split(out):
    import search_study as study
    jobs, _ = R.eval_jobs()
    lists = {p: (a, b) for p, _, a, b in R.plan("games")[0]}
    added = lambda name: name.startswith("w_")  # noqa: E731

    def kind(key):
        mine, theirs = lists[key[2]][key[3]], lists[key[2]][1 - key[3]]
        return f"{'added' if added(mine) else 'old'} v {'added' if added(theirs) else 'old'}"

    report = {}
    for group, (_, _, pairs) in R.PLAY.items():
        if pairs != "games":
            continue
        games = R.load_games(R.group_dirs(group))
        got = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for _, j, m in jobs[group] if games[j[0]].get("status") == "OK"}
        report[group] = {}
        for n, name in enumerate(("added v old", "old v added", "added v added")):
            shown, _ = R.L.summary(got, np.random.default_rng([R.BLOCKS[0], 100 + n]), lambda key, name=name: kind(key) == name)
            report[group][name] = shown
            print(f"{group:<18} its first side pilots {name:<14} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})"
                  f"  games {shown['games']}  pairs {shown['blocks']}")
    Path(out).write_text(json.dumps(report, indent=1) + "\n")


def rows(out):
    import decks
    import flax.serialization
    _, v2 = decks.load_identity(decks.IDENTITY_V2)
    _, wide = decks.load_identity()
    v2, wide = np.asarray(v2), np.asarray(wide)
    unknown = int(v2.max())
    new = sorted({int(w) for w, v in zip(wide, v2) if v == unknown and w != unknown})
    old = sorted({int(v) for v in v2 if v != unknown})
    table = lambda stem: np.asarray(flax.serialization.msgpack_restore(Path(stem).with_suffix(".msgpack").read_bytes())["card_id"])  # noqa: E731
    apart = lambda a, b: np.linalg.norm(a - b, axis=-1)  # noqa: E731
    mid = lambda x: round(float(np.median(x)), 4)  # noqa: E731
    report = {"newly_known_rows": len(new), "rows_known_before": len(old)}
    for k in R.B.OPTIMIZERS:
        start, after, narrow = table(R.start_of(k)[0]), table(R.trained("wide", k)[0]), table(R.trained("narrow", k, widened=True)[0])
        each = np.linalg.norm(start[old][:, None] - start[old][None], axis=-1)
        report[str(k)] = {
            "old_rows_apart_median": mid(each[np.triu_indices(len(old), 1)]),
            "old_row_to_its_nearest_median": mid(np.sort(each + 1e9 * np.eye(len(old)), axis=1)[:, 0]),
            "old_rows_moved_by_the_round_median": mid(apart(after[old], start[old])),
            "new_rows_moved_by_the_round_median": mid(apart(after[new], start[new])),
            "new_rows_moved_by_the_round_most": round(float(apart(after[new], start[new]).max()), 4),
            "new_rows_from_the_unknown_row_after_median": mid(apart(after[new], after[unknown])),
            "unknown_row_moved_wide": round(float(apart(after[unknown], start[unknown])), 4),
            "unknown_row_moved_narrow": round(float(apart(narrow[unknown], start[unknown])), 4)}
        print(k, json.dumps(report[str(k)]))
    Path(out).write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    {"split": split, "rows": rows}[sys.argv[1]](sys.argv[2])
