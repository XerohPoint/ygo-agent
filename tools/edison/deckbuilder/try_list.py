#!/usr/bin/env python3
"""Try a list: how does a deck do against the field when these networks pilot both sides?

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/deckbuilder/try_list.py my_deck.ydk

It names the list's cards, says which the networks know by identity, asks production whether the list is legal, and
then plays it, without search, against each of the 21 training lists: both seats, three networks, --seeds seeds a
matchup. The same network pilots both sides. Beside it the 21 lists play each other on other seeds, so that the list's
score can be set among theirs.

What the score is: game 1 only, in the hands of a weak pilot against the same weak pilot. A card the networks do not
know reaches them as its printed numbers, or for a Spell or Trap as nothing but its kind, so a list of unknown cards is
scored on the pilot's ignorance of it. It is not a statement about the deck in a person's hands.

The pilot is a round of the loop pilot's networks (docs/edison-distill3.md), round 7 unless --round says otherwise.
Seeds: 97000000 onward for the list, 97500000 onward for the field's own games. Output goes under
build/edison-try-list/<name>-<first 8 of the list's sha256>/.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sqlite3  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "distill"))
import distill3 as L  # noqa: E402  (the loop pilot's networks)

D, B, SB, sc, decks = L.D, L.B, L.SB, L.sc, L.D.deck_registry
OUT = Path("/home/mada/ygo-agent/build/edison-try-list")
MINE, FIELD = 97000000, 97500000


def cards(zones):
    """Each card of the list: copies, name, kind and whether the networks know it by identity."""
    db = sqlite3.connect(decks.DB)
    names = {r[0]: r[1] for r in db.execute("select id, name from texts")}
    types = {r[0]: r[1] for r in db.execute("select id, type from datas")}
    ids = {code: cid for cid, code in decks.load_codes(decks.CODES_V2)[1].items()}
    known = {int(cid) for cid in json.loads(decks.IDENTITY.read_text())["known"]}
    out = []
    for zone in ("main", "extra"):
        for code, copies in Counter(zones[zone]).items():
            kind = "Monster" if types.get(code, 0) & 1 else "Spell" if types.get(code, 0) & 2 else "Trap" if types.get(code, 0) & 4 else "?"
            out.append({"zone": zone, "code": code, "copies": copies, "name": names.get(code, "not in the database"), "kind": kind, "known": ids.get(code) in known})
    return out


def legality(path):
    """Production's verdict: the module refuses to load a list that breaks the pool, a limit or a size."""
    import subprocess
    sys.path.insert(0, str(D.ROOT / "tools/edison/pool_audit"))
    from validate_gauntlet import CHILD
    code = CHILD % (str(D.ROOT), str(D.ROOT / "ygoenv"), str(decks.DB), str(decks.CODES_V2))
    proc = subprocess.run([sys.executable, "-c", code, str(path)], cwd=D.ROOT / "scripts", capture_output=True, text=True)
    lines = [line for line in proc.stderr.splitlines() if line.strip()]
    return "PRODUCTION_LEGAL" in proc.stdout, (lines[-1][:300] if lines else f"exit {proc.returncode}")


def native(here, r):
    """The sealed networks and round r's, as native files."""
    import shutil
    from export_net import export
    info = D.configure()
    here.mkdir(parents=True, exist_ok=True)
    params = dict(sc.PARAMS_SHA)
    rows = {info[k]["id_row_sha256"] for k in B.OPTIMIZERS}
    for k in B.OPTIMIZERS:
        target = here / f"gauntlet-{k}.ednet"
        if not target.exists():
            shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", target)
        if r:
            summary = json.loads((L.where(r, k) / "summary.json").read_text())
            made = export(str(L.where(r, k) / "kept"), here / f"gauntlet-{L.NUMBER[r]}{k}.ednet", summary["kept_params_sha256"])
            rows.add(made["id_row_sha256"])
            params[f"n{L.NUMBER[r]}{k}"] = made["params_sha256"]
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, here, rows.pop())


def jobs_of(mine, field, r, seeds, field_seeds):
    """The list against each field list, and the field lists against each other, each with what the game measures."""
    net = lambda k: f"n{L.NUMBER[r]}{k}"  # noqa: E731
    list_jobs, field_jobs = [], []
    for o, other in enumerate(field):
        for s in range(seeds):
            for k in B.OPTIMIZERS:
                for seat in (0, 1):
                    a, b = (mine, other) if seat == 0 else (other, mine)  # the first list named plays seat 0
                    list_jobs.append(([f"T_{o:02d}_{s:03d}_{k}_{seat}", a, b, MINE + 1000 * o + s, -1, net(k), 0, 0, 0, 0.0, 1, 0, 0, net(k)], {"other": other, "seed": s, "seat": seat}))
    pairs = [(a, b) for a in field for b in field if a != b]
    for p, (a, b) in enumerate(pairs):
        for s in range(field_seeds):
            for k in B.OPTIMIZERS:
                field_jobs.append(([f"F_{p:03d}_{s:02d}_{k}", a, b, FIELD + 100 * p + s, -1, net(k), 0, 0, 0, 0.0, 1, 0, 0, net(k)], {"lists": (a, b), "pair": p, "seed": s}))
    return list_jobs, field_jobs


def spread(values, groups, rng, resamples=5000):
    """A mean with its 95% range from resampling the groups the values fall in."""
    import numpy as np
    keys = sorted(set(groups))
    index = {key: n for n, key in enumerate(keys)}
    sums, counts = np.zeros(len(keys)), np.zeros(len(keys))
    for value, group in zip(values, groups):
        sums[index[group]] += value
        counts[index[group]] += 1
    draws = rng.integers(0, len(keys), (resamples, len(keys)))
    means = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    return float(sums.sum() / counts.sum()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def main():
    import hashlib
    import numpy as np
    import search_study as study
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("list", type=Path, help="a .ydk file")
    parser.add_argument("--name", help="what to call it; the file's name without this")
    parser.add_argument("--round", type=int, default=L.LAST, help="which round's networks pilot: 0 the sealed ones, 1 to 7 the loop's")
    parser.add_argument("--seeds", type=int, default=40, help="seeds a matchup: each is played by three networks in both seats")
    parser.add_argument("--field-seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()

    text = args.list.read_text()
    zones = decks.parse_ydk(text)
    name = "x_" + "".join(c if c.isalnum() else "_" for c in (args.name or args.list.stem)).lower()
    here = OUT / f"{name}-{hashlib.sha256(text.encode()).hexdigest()[:8]}-round{args.round}"
    here.mkdir(parents=True, exist_ok=True)
    copy = here / f"{name}.ydk"
    decks.write_ydk(copy, {**zones, "side": []})  # production discards the Side Deck; game 1 only

    listed = cards(zones)
    main = [c for c in listed if c["zone"] == "main"]
    print(f"{name}: Main {len(zones['main'])}, Extra {len(zones['extra'])}, Side {len(zones['side'])} (not played)")
    for c in listed:
        print(f"  {c['zone']:<5} {c['copies']}x {c['name']:<36} {c['kind']:<7} {'known' if c['known'] else 'NOT KNOWN to the networks'}")
    unknown = sum(c["copies"] for c in main if not c["known"])
    print(f"the networks know {sum(c['known'] for c in listed)} of its {len(listed)} cards; {unknown} of {len(zones['main'])} Main Deck copies are cards they do not know")
    legal, why = legality(copy)
    print("production:", "legal" if legal else f"NOT LEGAL: {why}", flush=True)
    if not legal:
        raise SystemExit(1)

    native(here / "nets", args.round)
    field = D.training()
    registry = decks.registry()
    list_jobs, field_jobs = jobs_of(name, field, args.round, args.seeds, args.field_seeds)

    def play(tag, jobs, lists):
        """The search binary reads a registry of exactly 21 lists, so the list takes the place of one it does not meet there."""
        sc.REGISTRY = here / f"registry-{tag}.txt"
        sc.REGISTRY.write_text("".join(f"{k} {Path(copy if k == name else registry[k]).resolve()}\n" for k in lists))
        return sc.play([sc.job_line(*j) for j, _ in jobs], here / tag, args.workers)

    played = play("list-a", [(j, m) for j, m in list_jobs if m["other"] != field[0]], [name, *field[1:]])
    played.update(play("list-b", [(j, m) for j, m in list_jobs if m["other"] == field[0]], [field[0], name, *field[2:]]))
    among = play("field", field_jobs, field)

    rng = np.random.default_rng(MINE)
    rows, values, groups = {}, [], []
    for job, meta in list_jobs:
        score = study.score(played[job[0]], meta["seat"])
        if score is not None:
            rows.setdefault(meta["other"], []).append(score)
            values.append(score)
            groups.append((meta["other"], meta["seed"]))
    void = len(list_jobs) - len(values)
    overall = spread(values, groups, rng)
    # every matchup weighs the same in the field's own scores, as in the list's
    of_field = {}
    for job, meta in field_jobs:
        game = among[job[0]]
        if game.get("status") == "OK":
            a, b = meta["lists"]
            of_field.setdefault(a, {}).setdefault(b, []).append(study.score(game, 0))
            of_field.setdefault(b, {}).setdefault(a, []).append(study.score(game, 1))
    standing = {a: float(np.mean([np.mean(v) for v in others.values()])) for a, others in of_field.items()}
    by_matchup = float(np.mean([np.mean(v) for v in rows.values()]))
    report = {"list": name, "round": args.round, "cards": listed, "main_copies_not_known": unknown, "legal": legal, "games": len(values), "void": void,
              "score": overall, "score_matchups_weighed_alike": by_matchup, "against": {other: [float(np.mean(v)), len(v)] for other, v in rows.items()}, "field": standing}
    (here / "report.json").write_text(json.dumps(report, indent=1) + "\n")

    print(f"\nagainst the field, round {args.round} networks piloting both sides: {100 * overall[0]:.1f}% ({100 * overall[1]:.1f} to {100 * overall[2]:.1f}), {len(values)} games, {void} void")
    print("by matchup (a matchup's own range is about 8 points either way at 240 games):")
    for other, v in sorted(rows.items(), key=lambda kv: -np.mean(kv[1])):
        print(f"  {other:<22} {100 * np.mean(v):5.1f}%  {len(v)} games")
    below = sum(score < by_matchup for score in standing.values())
    print(f"\nthe field's lists against each other, same pilot ({sum(len(v) for o in of_field.values() for v in o.values()) // 2} games):")
    for other, score in sorted(standing.items(), key=lambda kv: -kv[1]):
        print(f"  {other:<22} {100 * score:5.1f}%")
    print(f"this list, matchups weighed alike: {100 * by_matchup:.1f}%, above {below} of the field's {len(standing)} lists")
    print(f"written to {here / 'report.json'}")


if __name__ == "__main__":
    main()
