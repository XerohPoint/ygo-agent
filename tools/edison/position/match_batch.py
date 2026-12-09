#!/usr/bin/env python3
"""Run the matcher over the first games of imported matches, and count how many the engine follows.

    JAX_PLATFORMS=cpu nice -n 19 .venv/bin/python tools/edison/position/match_batch.py --matches DIR --out DIR
        [--workers 4] [--budget 100000] [--timeout 1800] [--first "Frog Monarch,Vayu Turbo"] [--limit N] [--table]

DIR holds <EVENT>/<NN>/{log.txt, A.ydk, B.ydk, meta.json} as import_exports.py writes them (players A and B, no names).
A match is taken when both lists are published and legal and every card either player is seen with in game 1 is in
that player's main list (game1_fit 1.0, nothing off the list): only then is the duel the engine builds the one that
was played. The rest are counted and left alone.

Each game runs `match_log.py MATCH --game 1 --out OUT/<EVENT>/<NN> --check --budget N` in a process of its own, so one
game's crash or time-out is that game's result and nothing else's. A game already run with this stamp is not run again,
so the batch can be stopped and started; --retry runs again the held games that crashed or timed out. The stamp covers
the budget and every file a result turns on except the card scripts: the matcher, the log reader, the loader's client,
try_list.py, rank_position.py, the binary, the card database and the code list. --first puts the matches between those
two deck types at the front. --table prints the totals of what OUT already holds and runs nothing.

OUT is private (the scripts quote log lines): the tool refuses a directory that the repository holding it would
commit. OUT/index.jsonl has one line a game, rewritten whole as games finish; OUT/summary.json the totals: the
matcher's classes (followed with life points equal throughout; followed with a life-point gap; followed to the last
card change with the log's last lines not met; not followed), the replay check, how the clean games' decisions are
established, and the causes of the games not followed.
"""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
MATCHER = HERE / "match_log.py"
CLEAN, GAP, NOT = "followed, life points equal throughout", "followed with a life-point gap", "not followed"
UNMET = "followed to the last card change; the log's last lines not met"  # the matcher's string names how many lines


def stamp(budget):
    """What a result depends on besides the match, as one mark (the card scripts are left out)."""
    sys.path.insert(0, str(HERE))
    import position as P  # the binary, the database and the code list are the ones the matcher itself will use
    h = hashlib.sha256()
    for path in (MATCHER, HERE / "duel_log.py", HERE / "position.py", Path(P.T.__file__), Path(P.RP.__file__), Path(P.BIN),
                 Path(P.decks.DB), Path(P.decks.CODES_V2)):
        data = Path(path).read_bytes()
        h.update(Path(path).name.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    return f"{h.hexdigest()[:16]}-{budget}"


def committed_from(path):
    """True if some repository holds this path and does not ignore it."""
    path = path.resolve()
    where = next(p for p in (path, *path.parents) if p.is_dir())
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=where, capture_output=True, text=True).stdout.strip()
    return bool(top) and subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=where, capture_output=True).returncode != 0


def failed(record):
    return bool(record.get("timed_out") or record.get("returncode"))


def eligible(meta):
    """None if game 1 can be rebuilt exactly, else why not."""
    lists, game = meta.get("lists", {}), meta.get("games", {}).get("1")
    if game is None:
        return "no game 1"
    for seat in "AB":
        one = lists.get(seat) or {}
        if not one.get("published"):
            return "a list is not published"
        if not one.get("legal"):
            return "a list is not legal"
        if one.get("game1_fit") != 1.0 or game.get(f"{seat}_off_main") or game.get(f"{seat}_off_list"):
            return "game 1 shows a card outside a main list"
    return None


def run_one(match, out, budget, timeout, mark):
    out.mkdir(parents=True, exist_ok=True)
    began = time.time()
    record = {"stamp": mark, "returncode": None, "timed_out": False}
    try:
        done = subprocess.run([sys.executable, str(MATCHER), str(match), "--game", "1", "--out", str(out), "--check", "--budget", str(budget)],
                              capture_output=True, text=True, timeout=timeout)
        record["returncode"] = done.returncode
        if done.returncode:
            record["error"] = done.stderr.strip().splitlines()[-1][:300] if done.stderr.strip() else "no message"
    except subprocess.TimeoutExpired:
        record["timed_out"] = True
    record["seconds"] = round(time.time() - began, 1)
    (out / "batch.json").write_text(json.dumps(record) + "\n")
    return record


def result(match_meta, out):
    """One index line from what a game's folder holds."""
    record = json.loads((out / "batch.json").read_text())
    line = {"event": match_meta["event"], "match": out.name, "types": [match_meta["lists"][s].get("type") for s in "AB"],
            "turns_in_log": match_meta["games"]["1"].get("turns"), "seconds": record["seconds"]}
    report_path = out / "game1.report.json"
    if record["timed_out"] or record["returncode"] or not report_path.exists():
        line.update(outcome="no result", cause="timed out" if record["timed_out"] else record.get("error", "no report"))
        return line
    report = json.loads(report_path.read_text())
    outcome = UNMET if report["outcome"].startswith("followed to the last card change") else report["outcome"]
    line.update(outcome=outcome, end_lines_not_met=len((report.get("end_unmet") or {}).get("lines") or []) or None, evidence=report.get("evidence"), decisions=report.get("decisions_recovered"), engine_steps=report.get("engine_steps"),
                turns_followed=report.get("turns_followed"), replay=(report.get("replay_check") or {}).get("status"),
                replay_equal=(report.get("replay_check") or {}).get("equal_to_matcher"),
                late_battle_lines_moved=report.get("late_battle_lines_moved"), life_point_gap=report.get("life_point_gap"),
                # None: followed as typed (or not searched a second time); else how many lines the path took as people's shortcuts
                shortcut_lines_taken=(report.get("shortcut_readings") or {}).get("taken"), shortcut_kinds_taken=(report.get("shortcut_readings") or {}).get("taken_by_kind"),
                duel_end_reproduced=report.get("duel_end_reproduced"), log_ends_by_damage=report.get("log_ends_by_damage"),
                # True: the engine's last step paid Kalut's cost and ended the duel where the log's player gives up (the report has the facts)
                duel_ended_on_reading=report.get("duel_ended_on_reading"),
                # True: the engine's own step ended the duel where the log does not end by damage (its player gives up,
                # the engine's winner being the other; or it just stops): an end the log never types
                duel_ended_by_the_engine=report.get("duel_ended_by_the_engine"))
    if outcome == NOT:
        failure = report.get("failure") or {}
        line.update(cause=report.get("status"), event_reached=failure.get("event") if isinstance(failure, dict) else None)
    return line


def totals(lines, skipped):
    by = collections.Counter(l["outcome"] for l in lines)
    clean = [l for l in lines if l["outcome"] == CLEAN]
    pairs = collections.Counter()
    for l in lines:
        pairs[(" v ".join(sorted(str(t) for t in l["types"])), l["outcome"] == CLEAN)] += 1
    table = {}
    for (pair, ok), n in pairs.items():
        table.setdefault(pair, [0, 0])[0 if ok else 1] += n
    return {"games_run": len(lines), "outcomes": dict(by), "not_taken": dict(skipped),
            "clean_with_replay_check_equal": sum(1 for l in clean if l.get("replay") in ("OK", "OVER") and l.get("replay_equal")),
            "clean_only_with_shortcut_lines": sum(1 for l in clean if l.get("shortcut_lines_taken")),
            "clean_from_the_second_search_with_no_line_taken": sum(1 for l in clean if l.get("shortcut_lines_taken") == 0),
            # by kind (deck_to_field, spell_from_hand, deck_to_graveyard, hand_effect_in_battle, trailing_draw): the lines the
            # clean games took, and how many clean games took at least one of that kind
            "clean_shortcut_lines_taken_by_kind": dict(sum((collections.Counter(l.get("shortcut_kinds_taken") or {}) for l in clean), collections.Counter())),
            "clean_games_by_shortcut_kind_taken": dict(collections.Counter(k for l in clean for k in (l.get("shortcut_kinds_taken") or {}))),
            "clean_with_the_duel_ended_on_a_reading": sum(1 for l in clean if l.get("duel_ended_on_reading")),
            "clean_with_the_duel_ended_by_the_engine": sum(1 for l in clean if l.get("duel_ended_by_the_engine")),
            "decisions_in_clean_games": sum(l.get("decisions") or 0 for l in clean),
            "how_the_clean_games_decisions_are_established": dict(sum((collections.Counter(l.get("evidence") or {}) for l in clean), collections.Counter())),
            "causes_of_not_followed": dict(collections.Counter(str(l.get("cause")) for l in lines if l["outcome"] in (NOT, "no result"))),
            "clean_and_other_by_deck_types": {k: v for k, v in sorted(table.items(), key=lambda kv: -sum(kv[1]))},
            "seconds_of_matching": round(sum(l["seconds"] for l in lines))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--matches", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--budget", type=int, default=100000, help="engine steps a search pass, as match_log.py --budget")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds a game at most")
    parser.add_argument("--first", default="", help="two deck types, comma separated: their matches go first")
    parser.add_argument("--limit", type=int, help="run at most this many games now")
    parser.add_argument("--table", action="store_true", help="print the totals of what OUT holds; run nothing")
    parser.add_argument("--retry", action="store_true", help="run again the held games that crashed or timed out")
    args = parser.parse_args()
    if committed_from(args.out):
        parser.error("--out is a directory git would commit from")
    args.out.mkdir(parents=True, exist_ok=True)
    mark = stamp(args.budget)
    first = {t.strip() for t in args.first.split(",") if t.strip()}
    todo, held, skipped = [], [], collections.Counter()
    for meta_path in sorted(args.matches.glob("*/*/meta.json")):
        meta = json.loads(meta_path.read_text())
        why = eligible(meta)
        if why:
            skipped[why] += 1
            continue
        match, out = meta_path.parent, args.out / meta_path.parent.parent.name / meta_path.parent.name
        done = out / "batch.json"
        record = json.loads(done.read_text()) if done.exists() else {}
        if record.get("stamp") == mark and not (args.retry and not args.table and failed(record)):
            held.append((meta, out))
        else:
            front = bool(first) and {meta["lists"][s].get("type") for s in "AB"} == first
            todo.append((0 if front else 1, str(match), meta, match, out))
    todo.sort(key=lambda x: x[:2])
    print(f"{len(held)} games held from an earlier run, {len(todo)} to run, {sum(skipped.values())} matches not taken {dict(skipped)}; stamp {mark}", flush=True)
    lines = [result(meta, out) for meta, out in held]

    def write_index():
        rows = sorted(lines, key=lambda l: (l["event"], l["match"]))
        tmp = args.out / "index.jsonl.tmp"
        tmp.write_text("".join(json.dumps(l) + "\n" for l in rows))
        tmp.replace(args.out / "index.jsonl")

    if not args.table:
        now = todo[:args.limit] if args.limit else todo

        def one(item):
            _, _, meta, match, out = item
            run_one(match, out, args.budget, args.timeout, mark)
            return result(meta, out)

        with ThreadPoolExecutor(args.workers) as pool:
            for n, line in enumerate(pool.map(one, now), 1):
                lines.append(line)
                write_index()
                if n % 10 == 0 or n == len(now):
                    by = collections.Counter(l["outcome"] for l in lines)
                    print(f"{n} of {len(now)} run: " + ", ".join(f"{v} {k}" for k, v in by.most_common()), flush=True)
        write_index()
    summary = totals(lines, skipped)
    summary["stamp"] = mark
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "clean_and_other_by_deck_types"}, indent=1))
    print("by deck types (clean, other):")
    for pair, (ok, other) in list(summary["clean_and_other_by_deck_types"].items())[:25]:
        print(f"  {ok:4d} {other:4d}  {pair}")


if __name__ == "__main__":
    main()
