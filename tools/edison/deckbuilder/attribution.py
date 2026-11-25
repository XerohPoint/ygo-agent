#!/usr/bin/env python3
"""M4 evidence: can a deck's own games say which of its cards to cut?

For each game of a list, the cards its pilot held in the opening hand and at any decision are recorded. A card's
mark is the list's win rate in games where it was held minus the rate in games where it was not. The lists are the
sensitivity study's d3 and k3 versions, which each hold three planted bad copies, so the question is whether the
planted cards get the lowest marks.

The games are the sensitivity study's own cells, seeds and networks, replayed through the Python game loop of
tools/edison/search/collect_decisions.py, which keeps every observation. Their winners must equal that study's.

  run       play and record (resumable)
  analyze   the summary
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
import multiprocessing  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/search"), str(ROOT / "tools/edison/learner")]
import sensitivity as S  # noqa: E402
from stage_a import read_journal  # noqa: E402

OUT = S.OUT.parent / "attribution"
JOURNAL = OUT / "cells.jsonl"
REPORT = ROOT / "tests/edison/reports/m4-evidence-2026-11-17/attribution.json"
LEVELS = ("d3", "k3")
HAND, MINE = 2, 0  # card row column 2 is the location id (Hand is 2) and column 4 is 0 for the viewer's own card
STATE = {}


def start():
    """Once per worker process: the certified module with every list, and the three networks."""
    for key, value in {"JAX_PLATFORMS": "cpu", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "TF_CPP_MIN_LOG_LEVEL": "2",
                       "XLA_FLAGS": "--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1"}.items():
        os.environ[key] = value
    sys.path[:0] = [str(ROOT), str(ROOT / "ygoenv")]
    os.chdir(ROOT / "scripts")
    import ygoenv
    from ygoenv.ygopro import init_module
    from actor import MAX_OPTIONS, MAX_STEPS, NetPolicy
    import decks as deck_registry
    import stage_b as B
    decks = {**deck_registry.registry(), **json.loads(S.EXTRA.read_text())}
    init_module(str(deck_registry.DB), str(deck_registry.CODES), {k: str(v) for k, v in decks.items()})
    seal = json.loads(B.SEAL.read_text())
    STATE["nets"] = {int(k): NetPolicy(str(B.RUNS / f"main-{k}/checkpoint-{B.TRAIN['rounds']:04d}"), seal["checkpoints"][k]["params_sha256"]) for k in B.OPTIMIZERS}
    STATE["metadata"] = deck_registry.card_metadata()
    STATE["code"] = deck_registry.load_codes()[1]

    def make_env(cell, count):
        return ygoenv.make("YGOPro-v1", env_type="gymnasium", num_envs=count, num_threads=1, seed=cell["seed"], deck1=cell["deck0"], deck2=cell["deck1"], play_mode="self",
                           player=-1, async_reset=False, greedy_reward=False, oppo_info=False, max_options=MAX_OPTIONS, max_steps=MAX_STEPS, max_episode_steps=MAX_STEPS,
                           timeout=10, verbose=False)
    STATE["make_env"] = make_env


def play(task):
    """One cell: for each game, the winner and what the scored seat held."""
    import collect_decisions as cd
    key, job = task
    name, level, opponent, seat, k = key.split("|")
    seat, k = int(seat), int(k)
    cell = {"index": 0, "deck0": job["deck0"], "deck1": job["deck1"], "seed": job["seed"], "deck0_id": 0, "deck1_id": 0, "policies": (f"net-greedy:{k}", f"net-greedy:{k}")}
    try:
        buffers, finished = cd.play_cell(cell, job["games"], STATE["nets"], STATE["metadata"], len(STATE["metadata"]), STATE["make_env"])
    except Exception as error:  # a contract failure voids the cell, as in actor.py
        return key, {"status": "VOID", "reason": f"{type(error).__name__}: {error}"}
    games = []
    for game in range(job["games"]):
        opening, held = None, set()
        for rec in buffers[game]:
            r = rec[0]
            if int(r["to_play"]) != seat:
                continue
            cards = r["cards"]
            mine = (cards[:, 2] == HAND) & (cards[:, 4] == MINE)
            ids = (cards[mine, 0].astype(np.int32) << 8) + cards[mine, 1]
            now = sorted(STATE["code"][int(i)] for i in ids if i)
            if opening is None:
                opening = now
            held.update(now)
        games.append({"winner": finished[game], "opening": opening or [], "held": sorted(held), "decisions": len(buffers[game])})
    return key, {"status": "PASS", "games": games}


def tasks():
    jobs = S.cells()
    return {key: job for key, job in jobs.items() if key.split("|")[1] in LEVELS}


def run(workers):
    OUT.mkdir(parents=True, exist_ok=True)
    done, _ = read_journal(JOURNAL)
    todo = [(key, job) for key, job in tasks().items() if key not in done]
    with multiprocessing.get_context("spawn").Pool(workers, initializer=start) as pool, JOURNAL.open("a") as journal:
        for key, result in pool.imap_unordered(play, todo, chunksize=1):
            journal.write(json.dumps({"event": "result", "key": key, "result": result}) + "\n")
            journal.flush()
    done, _ = read_journal(JOURNAL)
    print(json.dumps({"cells": len(tasks()), "done": len(done), "void": sum(r["status"] != "PASS" for r in done.values())}))


def marks(rows, cards, which):
    """{card: [games held, win rate held, games not held, win rate not held, difference, z]} for one list's games."""
    out = {}
    won = np.array([r[0] for r in rows], dtype=float)
    for card in cards:
        has = np.array([card in r[which] for r in rows])
        a, b = int(has.sum()), int((~has).sum())
        if a < 20 or b < 20:
            out[card] = [a, None, b, None, None, None]
            continue
        p1, p0 = won[has].mean(), won[~has].mean()
        p = won.mean()
        out[card] = [a, round(float(p1), 4), b, round(float(p0), 4), round(float(p1 - p0), 4), round(float((p1 - p0) / np.sqrt(p * (1 - p) * (1 / a + 1 / b))), 2)]
    return out


def analyze():
    names = S.training()
    made, swaps = S.variants()
    results, _ = read_journal(JOURNAL)
    actor, _ = read_journal(S.JOURNAL)
    todo = tasks()
    if any(key not in results or results[key]["status"] != "PASS" for key in todo):
        raise SystemExit("cells are missing or void")
    differing = sum([g["winner"] for g in results[key]["games"]] != [d["winner"] for d in actor[key]["duels"]] for key in todo)
    out = {"cells": len(todo), "games": sum(len(results[key]["games"]) for key in todo), "cells_whose_winners_differ_from_the_sensitivity_run": differing, "levels": {}}
    for level in LEVELS:
        table = {"held": [], "opening": []}
        per_list = {}
        for name in names:
            rows = []
            for key in todo:
                n, lv, _, seat, _ = key.split("|")
                if n == name and lv == level:
                    rows += [(g["winner"] == int(seat), set(g["opening"]), set(g["held"])) for g in results[key]["games"]]
            deck = made[name][level][0]
            cards = sorted(set(deck))
            planted = {new for _, new in swaps[name][level]}
            entry = {"games": len(rows), "distinct_cards": len(cards), "planted": sorted(planted)}
            for which, index in (("opening", 1), ("held", 2)):
                m = marks(rows, cards, index)
                scored = sorted((v[4], c) for c, v in m.items() if v[4] is not None)
                order = [c for _, c in scored]
                ranks = sorted(order.index(c) for c in planted if c in order)
                entry[which] = {"planted_ranks_from_the_bottom": ranks, "scored_cards": len(order),
                                "planted": {str(c): m[c] for c in sorted(planted)}}
                # how many of the planted cards are among the k lowest marks, for k = number planted and for 5
                table[which].append((sum(r < len(planted) for r in ranks), sum(r < 5 for r in ranks), len(planted), len(order),
                                     float(np.mean([m[c][4] for c in planted if m[c][4] is not None] or [np.nan])),
                                     float(np.mean([v[4] for c, v in m.items() if c not in planted and v[4] is not None]))))
            per_list[name] = entry
        summary = {}
        for which, rows in table.items():
            a = np.array(rows)
            summary[which] = {"planted_cards": int(a[:, 2].sum()), "planted_among_the_lowest_k_where_k_is_the_number_planted": int(a[:, 0].sum()),
                              "planted_among_the_lowest_5": int(a[:, 1].sum()), "mean_distinct_cards_scored": round(float(a[:, 3].mean()), 1),
                              "chance_share_in_lowest_5": round(float((5 / a[:, 3]).mean()), 3),
                              "mean_mark_of_planted": round(float(np.nanmean(a[:, 4])), 4), "mean_mark_of_the_rest": round(float(a[:, 5].mean()), 4)}
        out["levels"][level] = {"summary": summary, "per_list": per_list}
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"cells": out["cells"], "games": out["games"], "cells_whose_winners_differ_from_the_sensitivity_run": differing,
                      **{level: out["levels"][level]["summary"] for level in LEVELS}}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "analyze"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    run(args.workers) if args.command == "run" else analyze()


if __name__ == "__main__":
    main()
