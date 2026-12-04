#!/usr/bin/env python3
"""Loop pilot, after its verdict: do the rounds' gains hold against networks that are not their own ancestors?

Every group of the final block (distill3.py) sets a network against the sealed network it descends from, or against
an earlier round of itself. Here rounds 1, 2, 4 and 7 play the other two sealed networks, without search, on four new
blocks of 420 seeds (95600000, 95610000, 95620000, 95630000): every ordered pair of the training lists, both seats,
three networks, two opponents: 20,160 games a round. The sealed networks play each other on the same seeds, as the
level a round is measured from.

This was written and played after the verdict was read. It is not part of the rule and changes nothing in it.

  play     the games
  table    the scores
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill3 as L  # noqa: E402

D, B, sc = L.D, L.B, L.sc
HOME = L.HOME / "cross"
BLOCKS = tuple(95600000 + 10000 * i for i in range(4))
ROUNDS = (0, 1, 2, 4, 7)  # 0: the sealed networks themselves


def eval_jobs():
    groups = {}
    for r in ROUNDS:
        jobs = []
        for block, seed in enumerate(BLOCKS):
            for p, (a, b) in enumerate(L.pairs()):
                for k in B.OPTIMIZERS:
                    for j in B.OPTIMIZERS:
                        if j == k:
                            continue
                        for seat in (0, 1):
                            mine, other = f"n{L.NUMBER[r]}{k}", f"n{j}"
                            net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                            jobs.append(([f"x{r}_{block}_{k}_{j}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                         {"pair": p, "k": k, "j": j, "seat": seat, "block": block}))
        groups[f"r{r}-others"] = jobs
    return groups


def play(workers):
    L.native("final", range(1, L.LAST + 1))
    D.pinned(sc.inputs(sc.BIN, sc.SCRIPTS), "evaluation")
    for group, jobs in eval_jobs().items():
        games = sc.play([sc.job_line(*j) for j, _ in jobs], HOME / group, workers)
        print(json.dumps({"group": group, "games": len(games), "void": sum(g.get("status") != "OK" for g in games.values())}), flush=True)


def table():
    import numpy as np
    import search_study as study
    got, report = {}, {}
    for group, jobs in eval_jobs().items():
        games = sc.load(HOME / group)
        wrong = [j[0] for j, _ in jobs if games.get(j[0], {}).get("job") != D.as_recorded(j)]
        if wrong:
            raise SystemExit(f"{group}: {len(wrong)} games are missing or another job's")
        got[group] = {(m["block"], m["k"], m["pair"], m["seat"], m["j"]): study.score(games[j[0]], m["seat"]) for j, m in jobs if games[j[0]].get("status") == "OK"}
        report[group] = {"void": len(jobs) - len(got[group])}

    def line(name, values, n):
        rng = np.random.default_rng([BLOCKS[0], n])
        shown, _ = L.summary(values, rng)
        report.setdefault(name, {}).update(all=shown, by_network={k: L.summary(values, rng, lambda key, k=k: key[1] == k)[0]["score"] for k in B.OPTIMIZERS})
        print(f"{name:<40} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"   by network {' '.join(f'{100 * x:.1f}' for x in report[name]['by_network'].values())}", flush=True)

    for n, (group, values) in enumerate(got.items()):
        line(group, values, n)
    base = got["r0-others"]
    for n, r in enumerate(ROUNDS[1:]):
        mine = got[f"r{r}-others"]
        line(f"round {r} less sealed, against the others", {key: value - base[key] for key, value in mine.items() if key in base}, 100 + n)
    (HOME / "scores.json").write_text(json.dumps(report, indent=1) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("play", "table"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "play":
        play(args.workers)
    else:
        D.configure()
    table()


if __name__ == "__main__":
    main()
