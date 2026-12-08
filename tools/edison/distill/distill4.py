#!/usr/bin/env python3
"""After the loop pilot: can a round's training be changed so that the step stops shrinking? Development only.

The pilot's verdict was GO, and the step a round adds grew smaller toward its end (docs/edison-distill3.md). Here one
more round of labels is taken, on the round-7 networks, and trained on in four ways:

  same      the pilot's recipe: the round's own two layers, the value head held to the network's own value
  kept-all  the same, with the rows of rounds 3 to 7 trained on again beside the new ones
  kept-two  the same, with the rows of rounds 6 and 7 only
  value     the pilot's rows, the value head trained toward the search's estimate of the network's own choice

  labels --line L   a layer's label games on the round-7 networks (0: the search plays; 1: it watches). Resumable
  rows --line L     replay the layer and store its rows
  train             the four sets of three networks
  play              without search, on twelve blocks of seeds: each set against round 7 and against the sealed
                    network, and each of the three changed sets against "same"
  table             the scores

Nothing here gives a verdict. How it is read is in docs/edison-distill4.md, written before the games.
Seeds: labels 96080000 and 96085000 onward; games 96200000 onward, twelve blocks of 420, 10000 apart.
EDISON_DISTILL4_SMOKE=N runs it on N list pairs and one block, with other seeds, in its own directory.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill3 as L  # noqa: E402  (the pilot: its rounds' networks and rows)

P, R, D, B, SB, sc = L.P, L.R, L.D, L.B, L.SB, L.sc
SMOKE = int(os.environ.get("EDISON_DISTILL4_SMOKE", "0"))
HOME = Path(os.environ.get("EDISON_DISTILL4_BUILD", "/home/mada/ygo-agent/build/edison-distill4-2026-12-07")).resolve() / ("smoke" if SMOKE else "")
PILOT = L.HOME  # the real pilot's directory, also in a smoke run
if L.SMOKE or "EDISON_DISTILL3_BUILD" in os.environ:
    raise SystemExit("this reads the pilot's own networks and rows: unset EDISON_DISTILL3_SMOKE and EDISON_DISTILL3_BUILD")
ROUND, FROM = 8, 7
LAYERS = {0: 80, 1: 85}  # line: layer
LABEL_SEED = 96900000 if SMOKE else 96000000
BLOCKS = (96950000,) if SMOKE else tuple(96200000 + 10000 * i for i in range(12))
# set: (number, rounds whose rows are kept beside the new ones, what the value head is trained toward)
SETS = {"same": ("50", (), "own"), "kept-all": ("51", (3, 4, 5, 6, 7), "own"), "kept-two": ("52", (6, 7), "own"), "value": ("53", (), "search")}
NUMBER = {**L.NUMBER, **{name: number for name, (number, *_) in SETS.items()}}
# group: (a side, what it plays), as keys of NUMBER
GROUPS = {**{f"{name}-{tag}": (name, against) for name in SETS for tag, against in (("r7", FROM), ("sealed", 0))}, **{f"{name}-same": (name, "same") for name in SETS if name != "same"}}


def pairs():
    names = D.training()
    every = [(a, b) for a in names for b in names if a != b]
    return every[::len(every) // SMOKE][:SMOKE] if SMOKE else every


def where(name, k):
    return HOME / "train" / f"{name}-{k}"


def native(name, sets):
    """The sealed networks, round 7's and these sets', as native files in a directory of their own."""
    import shutil
    from export_net import export
    info = D.configure()
    here = HOME / "native" / name
    here.mkdir(parents=True, exist_ok=True)
    params = dict(sc.PARAMS_SHA)
    rows = {info[k]["id_row_sha256"] for k in B.OPTIMIZERS}
    sources = {NUMBER[FROM]: lambda k: L.where(FROM, k), **{NUMBER[s]: (lambda k, s=s: where(s, k)) for s in sets}}
    for k in B.OPTIMIZERS:
        target = here / f"gauntlet-{k}.ednet"
        if not target.exists():
            shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", target)
        if SB.sha(target) != info[k]["file_sha256"]:
            raise SystemExit(f"{target} is not the sealed network's file")
        for number, source in sources.items():
            summary = json.loads((source(k) / "summary.json").read_text())
            made = export(str(source(k) / "kept"), here / f"gauntlet-{number}{k}.ednet", summary["kept_params_sha256"])
            rows.add(made["id_row_sha256"])
            params[f"n{number}{k}"] = made["params_sha256"]
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, here, rows.pop())


def label_jobs(line):
    """A layer on the round-7 networks, laid out as the pilot's rounds were (distill3.label_jobs)."""
    layer, r = LAYERS[line], ROUND
    budget, depth, candidates, z = D.SETTING
    nets = [f"n{NUMBER[FROM]}{k}" for k in B.OPTIMIZERS]
    jobs = []
    for p, (a, b) in enumerate(pairs()):
        net, opponent = (nets[(p + r) % 3],) * 2 if line == 0 else (nets[(p + r + 1) % 3], nets[(p + r) % 3])
        for seat in (0, 1):
            jobs.append([f"M{layer:02d}_{p:03d}_{seat}", a, b, LABEL_SEED + 1000 * layer + p, seat, net, budget, depth, candidates, z, 1,
                         20000000 + 1000000 * layer + 2 * p + seat, line, opponent])
    return jobs


def labels(line, workers, again):
    native("labels", [])
    R.pinned("the round's labels")
    here = HOME / "labels" / f"layer-{LAYERS[line]:02d}"
    if again:
        D.replay_killed(here)
    games = sc.play([sc.job_line(*j) for j in label_jobs(line)], here, workers, binary=R.BINARY)
    print(json.dumps(L.totals(LAYERS[line], games)), flush=True)


def rows(line, workers):
    layer = LAYERS[line]
    R.layer_rows(layer, workers, label_jobs(line), HOME / "labels" / f"layer-{layer:02d}", HOME / "rows" / f"layer-{layer:02d}")


def command(name, k):
    number, kept, value = SETS[name]
    start, layers = L.where(FROM, k) / "kept", f"{LAYERS[0]},{LAYERS[1]}"
    if name == "same":  # the pilot's own trainer and command
        return [D.GPU_PYTHON, str(HERE / "distill2_train.py"), "--net", str(k), "--start", str(start), "--source", "second", "--second-rows", str(HOME / "rows"),
                "--row-net", f"{NUMBER[FROM]}{k}", "--train", layers, "--valid", "none", *L.SETTINGS, "--seed", "0", "--output", str(where(name, k))]
    if L.SETTINGS[:2] != ("--target", "lead"):
        raise SystemExit("the pilot's settings are not the lead target's")
    out = [D.GPU_PYTHON, str(HERE / "distill4_train.py"), "--net", str(k), "--start", str(start), "--own", f"{HOME / 'rows'}:{NUMBER[FROM]}{k}:{layers}", "--value", value,
           *L.SETTINGS[2:], "--epochs", "4", "--seed", "0"]
    for r in sorted(kept, reverse=True):  # the latest first
        out += ["--kept", f"{PILOT / 'rows'}:{NUMBER[r - 1]}{k}:{10 * r},{10 * r + 5}"]
    for line in (0, 1):  # round 7's rows, apart by line: where they are not trained on, the value head is measured on them
        out += ["--probe", f"{PILOT / 'rows'}:{NUMBER[FROM - 1]}{k}:{10 * FROM + 5 * line}"]
    return out + ["--output", str(where(name, k))]


def train():
    import shutil
    import subprocess
    for name in SETS:
        for k in B.OPTIMIZERS:
            out, asked = where(name, k), HOME / "train" / f"{name}-{k}.command.json"
            if (out / "summary.json").exists():
                if json.loads(asked.read_text()) != command(name, k):
                    raise SystemExit(f"{out} was trained by another command")
                continue
            if out.exists():
                shutil.rmtree(out)  # an unfinished run
            out.parent.mkdir(parents=True, exist_ok=True)
            asked.write_text(json.dumps(command(name, k)) + "\n")
            with (HOME / "train" / f"{name}-{k}.log").open("w") as log:
                subprocess.run(command(name, k), check=True, stdout=log, stderr=subprocess.STDOUT, env={key: v for key, v in os.environ.items() if key != "JAX_PLATFORMS"})
            last = json.loads((out / "summary.json").read_text())["history"][-1]
            shown = {key: last["train"][key] for key in ("rows", "leaves_the_sealed_choice", "mean_lead_a_decision", "divergence_from_the_target")}
            shown.update({key: value for key, value in last["train"].items() if key.startswith("value_")})
            print(name, k, last["updates"], json.dumps(shown), flush=True)


def eval_jobs():
    """{group: [(job, what it measures)]}: without search, every ordered pair of different training lists, both seats,
    each of the three networks, one seed a pair and block, the same in every group."""
    groups = {}
    for group, (side, against) in GROUPS.items():
        jobs = []
        for block, seed in enumerate(BLOCKS):
            for p, (a, b) in enumerate(pairs()):
                for k in B.OPTIMIZERS:
                    for seat in (0, 1):
                        mine, other = f"n{NUMBER[side]}{k}", f"n{NUMBER[against]}{k}"
                        net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                        jobs.append(([f"{group}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                     {"pair": p, "k": k, "seat": seat, "block": block}))
        groups[group] = jobs
    return groups


def play(workers, again):
    native("games", list(SETS))
    D.pinned(sc.inputs(sc.BIN, sc.SCRIPTS), "evaluation")
    for group, jobs in eval_jobs().items():
        if again:
            D.replay_killed(HOME / "eval" / group)
        games = sc.play([sc.job_line(*j) for j, _ in jobs], HOME / "eval" / group, workers)
        print(json.dumps({"group": group, "games": len(games), "void": sum(g.get("status") != "OK" for g in games.values())}), flush=True)
    table()


def value_fits():
    """{set: {optimizer: {layer of round 7: {"before", "after"}}}}: the value head against the search's estimate on round 7's
    rows, as the trainings recorded it. "same" is trained by the pilot's trainer, which does not record it; its head is
    held, so it stands where round 7's does, which is every set's "before"."""
    out = {}
    for name in SETS:
        if name == "same":
            continue
        out[name] = {}
        for k in B.OPTIMIZERS:
            history = json.loads((where(name, k) / "summary.json").read_text())["history"]
            out[name][k] = {key.rsplit(":", 1)[1]: {"before": history[0][key], "after": history[-1][key]} for key in history[0] if key.startswith("probe ")}
    return out


def table():
    import numpy as np
    import search_study as study
    native("games", list(SETS))
    built = sc.inputs(sc.BIN, sc.SCRIPTS)
    got, report = {}, {}
    for group, jobs in eval_jobs().items():
        here = HOME / "eval" / group
        if not here.with_suffix(".inputs").exists() or json.loads(here.with_suffix(".inputs").read_text()) != built:
            raise SystemExit(f"{group} is not played, or was played with other networks or inputs than the ones now trained")
        games = sc.load(here)
        wrong = [j[0] for j, _ in jobs if games.get(j[0], {}).get("job") != D.as_recorded(j)]
        if wrong:
            raise SystemExit(f"{group}: {len(wrong)} games are missing or another job's")
        got[group] = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for j, m in jobs if games[j[0]].get("status") == "OK"}
        report[group] = {"void": len(jobs) - len(got[group]), "replayed_after_a_killed_worker": D.replayed(here)}
    print("void games:", {group: told["void"] for group, told in report.items() if told["void"]} or "none")
    count = [0]

    def line(name, values):
        rng = np.random.default_rng([BLOCKS[0], count[0]])
        count[0] += 1
        shown, _ = L.summary(values, rng)
        report.setdefault(name, {}).update(all=shown, by_network={k: L.summary(values, rng, lambda key, k=k: key[1] == k)[0]["score"] for k in B.OPTIMIZERS},
                                           by_block=[L.summary(values, rng, lambda key, b=b: key[0] == b)[0]["score"] for b in range(len(BLOCKS))])
        print(f"{name:<40} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"   by network {' '.join(f'{100 * x:.1f}' for x in report[name]['by_network'].values())}   by block {' '.join(f'{100 * x:.1f}' for x in report[name]['by_block'])}", flush=True)

    for group, values in got.items():
        line(group, values)
    print("each changed set less \"same\", game by game:")
    for name in SETS:
        if name != "same":
            for tag in ("r7", "sealed"):
                line(f"{name} less same, against {tag}", P.less(got[f"{name}-{tag}"], got[f"same-{tag}"]))
    print("the value head against the search's estimate on round 7's rows, before and after (mean squared distance; value above the search):")
    report["value_fits"] = value_fits()
    for name, nets in report["value_fits"].items():
        for k, layers in nets.items():
            print(f"  {name:<9} {k}  " + "   ".join(f"layer {layer}: {fit['before']['value_mse_against_the_search']:.4f} to {fit['after']['value_mse_against_the_search']:.4f}; "
                                                    f"{fit['before']['value_above_the_search']:+.3f} to {fit['after']['value_above_the_search']:+.3f}" for layer, fit in layers.items()), flush=True)
    (HOME / "scores.json").write_text(json.dumps(report, indent=1) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("labels", "rows", "train", "play", "table"))
    parser.add_argument("--line", type=int, choices=(0, 1), default=0)
    parser.add_argument("--replay-killed", action="store_true", help="labels, play: a game whose worker was killed by signal 9 is played again, once, and listed")
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "labels":
        labels(args.line, args.workers, args.replay_killed)
    elif args.command == "rows":
        rows(args.line, args.workers)
    elif args.command == "train":
        train()
    elif args.command == "play":
        play(args.workers, args.replay_killed)
    else:
        table()


if __name__ == "__main__":
    main()
