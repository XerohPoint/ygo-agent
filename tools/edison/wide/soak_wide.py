#!/usr/bin/env python3
"""Crash soak of the wide pilot's 51 added lists, by tools/edison/corpus/soak.py's method. Seeds 99050000 onward.

    nice -n 19 tools/edison/wide/run.py tools/edison/wide/soak_wide.py --output DIR [--workers 10]

The method is soak.py's, through its own run_batch and soak_worker.py: the certified production module, one process a
batch so a native abort costs one duel and is recorded with its last decisions, and three policies with no network
(uniform random legal play, the audit's eager rule, the frozen rule-based Heuristic). Repeat r of a pair swaps seats
when r is odd and uses policy (uniform, eager, heuristic)[(r // 2) % 3], as soak.py does. Each list is played as it
stands, Side Deck included as production parses it (soak.py's --stage main).

What differs from soak.py: the lists are the 72 of the wide registry rather than the corpus manifest; each added list
plays --opponents lists drawn by seed from the other 71 (added ones included), --per-pair duels each; the code list is
code list v2, the one the networks and the search binary run on; and the seed block is the wide pilot's.

Writes summary.json, per_list.json (each added list's duels counted where it is either side), crashes.json,
diagnostics.json and non_ok.json to DIR. Exit 0 only if every duel finished ok with no diagnostic line.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import re
import sqlite3
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wide_common as W  # noqa: E402

sys.path.insert(0, str(W.ROOT / "tools/edison/corpus"))
import soak  # noqa: E402  (its run_batch, markers and policies)

SEED_FIRST, SEED_LAST = 99050000, 99069999
TEST_SEEDS = (99900000, 99999999)  # a probe of the tool


def plan(names, added, opponents, per_pair, seed):
    draw = random.Random(SEED_FIRST)
    duels = []
    for a in added:
        for b in draw.sample([n for n in names if n != a], opponents):
            for repeat in range(per_pair):
                first, second = (b, a) if repeat % 2 else (a, b)
                duels.append({"id": str(seed), "seed": seed, "deck0": first, "deck1": second,
                              "policy": soak.POLICIES[(repeat // 2) % 3], "lists": [first, second], "home": a})
                seed += 1
    return duels, seed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=SEED_FIRST)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--batch", type=int, default=20)
    parser.add_argument("--opponents", type=int, default=12)
    parser.add_argument("--per-pair", type=int, default=18)
    parser.add_argument("--only", nargs="*", help="these added lists only (a probe)")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.workers > 10:
        parser.error("at most 10 workers on this machine")
    decks = W.require_wide()
    registry = decks.registry()
    added = list(decks.WIDE_LISTS)
    if args.only:
        added = [a for a in added if a in set(args.only)]
    duels, next_seed = plan(sorted(registry), added, args.opponents, args.per_pair, args.seed)
    if not any(low <= args.seed and next_seed - 1 <= high for low, high in ((SEED_FIRST, SEED_LAST), TEST_SEEDS)):
        parser.error(f"soak seeds stay inside {SEED_FIRST}-{SEED_LAST}, or {TEST_SEEDS[0]}-{TEST_SEEDS[1]} for a probe")
    zones = {name: decks.parse_ydk(Path(path).read_text()) for name, path in registry.items()}
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    batches = [duels[i:i + args.batch] for i in range(0, len(duels), args.batch)]
    started = time.time()
    finished, crashes, lines, chosen = [], [], [], Counter()
    with ThreadPoolExecutor(args.workers) as runner:
        futures = [runner.submit(soak.run_batch, i, out, batch, zones, args.timeout, decks.CODES_V2.resolve(), (W.ROOT / "scripts").resolve())
                   for i, batch in enumerate(batches)]
        for n, future in enumerate(futures):
            done, crashed, output, picks = future.result()
            chosen.update(picks)
            finished += done
            crashes += crashed
            lines += output
            if n % 50 == 0:
                print(f"batch {n}/{len(batches)} finished {len(finished)} crashes {len(crashes)} {time.time() - started:.0f}s", flush=True)
    db = sqlite3.connect(decks.DB)
    card_name = dict(db.execute("select id, name from texts"))
    by_id = {d["id"]: d for d in duels}
    per_list = defaultdict(lambda: {"duels": 0, "as_home": 0, "ok": 0, "void": Counter(), "crash": Counter(), "diagnostics": 0,
                                    "decisions": 0, "seat0": 0, "seat1": 0, "implicated": Counter()})

    def count(name, duel):
        row = per_list[name]
        row["duels"] += 1
        row["as_home"] += duel["home"] == name
        row["seat0" if duel["lists"][0] == name else "seat1"] += 1
        return row

    for record in finished:
        duel = by_id[record["id"]]
        for name in set(duel["lists"]):
            row = count(name, duel)
            row["decisions"] += record["steps"]
            if record["status"] == "ok":
                row["ok"] += 1
            else:
                row["void"][record["status"]] += 1
    for crash in crashes:
        duel = by_id[crash["duel"]]
        cards = [card_name.get(step.get("c"), str(step.get("c"))) for step in crash["last"] if step.get("c")]
        crash["cards_last_chosen"] = cards
        for name in set(duel["lists"]):
            row = count(name, duel)
            row["crash"][crash["signature"]] += 1
            row["implicated"].update(cards[-3:])
    crashed = {c["duel"] for c in crashes}
    diagnostics = []
    for duel_id, text in lines:
        if any(m.lower() in text.lower() for m in soak.MARKERS):
            named = [card_name[int(n)] for n in re.findall(r"\b(\d{5,9})\b", text) if int(n) in card_name]
            duel = by_id.get(duel_id)
            diagnostics.append({"duel": duel_id, "line": text, "lists": duel["lists"] if duel else None, "policy": duel["policy"] if duel else None,
                                "crashed_duel": duel_id in crashed, "cards_named": named})
            for name in set(duel["lists"]) if duel else ():
                per_list[name]["diagnostics"] += 1
                per_list[name]["implicated"].update(named)
    statuses = Counter(r["status"] for r in finished)
    violations = Counter()
    for record in finished:
        violations.update(record.get("violations", {}))
    added_rows = {name: per_list[name] for name in added}
    # How often each card the pilot adds was chosen (summoned, set, activated, attacked with), by any policy.
    wide = json.loads(W.CARDS.read_text())["cards"]
    alias = dict(db.execute("select id, alias from datas"))
    base = lambda c: alias[c] if alias.get(c) and decks.is_artwork(c, alias[c]) else c
    used = Counter()
    for key, n in chosen.items():
        code, act = key.split(":")
        used[base(int(code))] += n
    added_cards = {c["name"]: used[c["code"]] for c in wide}
    summary = {"first_seed": args.seed, "last_seed": next_seed - 1, "added_lists": len(added), "registry_lists": len(registry),
               "opponents": args.opponents, "per_pair": args.per_pair, "workers": args.workers, "code_list": str(decks.CODES_V2.relative_to(W.ROOT)),
               "codes_sha256": decks.digest(decks.CODES_V2), "native_module_sha256": decks.digest(W.ROOT / "ygoenv/ygoenv/ygopro/ygopro_ygoenv.cpython-310-x86_64-linux-gnu.so"),
               "planned": len(duels), "finished": len(finished), "statuses": dict(statuses),
               "by_policy": dict(Counter(by_id[r["id"]]["policy"] for r in finished)),
               "crashes": len(crashes), "crash_signatures": dict(Counter(c["signature"] for c in crashes).most_common()),
               "diagnostic_lines": len(diagnostics), "contract_violations": dict(violations),
               "decisions": sum(r["steps"] for r in finished),
               "fewest_duels_of_an_added_list": min((r["duels"] for r in added_rows.values()), default=0),
               "fewest_in_one_seat": min((min(r["seat0"], r["seat1"]) for r in added_rows.values()), default=0),
               "opponent_lists_met": len({n for d in duels for n in d["lists"]}),
               "chosen_cards_never_chosen": sorted(name for name, n in added_cards.items() if not n),
               "chosen_cards_fewest_choices": sorted(added_cards.items(), key=lambda kv: kv[1])[:10],
               "elapsed_seconds": round(time.time() - started, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    (out / "chosen_cards.json").write_text(json.dumps(added_cards, indent=0) + "\n")
    (out / "crashes.json").write_text(json.dumps(crashes, indent=0) + "\n")
    (out / "diagnostics.json").write_text(json.dumps(diagnostics, indent=0) + "\n")
    (out / "non_ok.json").write_text(json.dumps([{**{k: r[k] for k in ("id", "status", "steps", "max_repeat")}, "lists": by_id[r["id"]]["lists"],
                                                  "policy": by_id[r["id"]]["policy"]} for r in finished if r["status"] != "ok"], indent=0) + "\n")
    (out / "per_list.json").write_text(json.dumps({k: {**v, "void": dict(v["void"]), "crash": dict(v["crash"]), "implicated": dict(v["implicated"].most_common(10))}
                                                   for k, v in sorted(per_list.items())}, indent=0) + "\n")
    print(json.dumps(summary, indent=1))
    clean = not crashes and not diagnostics and not violations and set(statuses) <= {"ok"} and len(finished) == len(duels)
    print("SOAK: " + ("CLEAN" if clean else "NEEDS REVIEW"))
    return 0 if clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
