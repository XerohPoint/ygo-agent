#!/usr/bin/env python3
"""Second attempt at search distillation: a second round. Does labelling the improved network improve it again?

One round moved a network about 3.5 points against the network it started from, whatever the labels were turned into
(docs/edison-distill2.md). A loop is many rounds, so what matters next is whether a round's gain is there to be had
again. Here the round-one networks (the variant lead-b30) are searched and labelled as the sealed ones were, and each
is trained on its own labels with the same settings. A third set, "more", is the round-one network trained the same
way on labels of the sealed network that round one did not use: more training without a new round. Both are trained
twice, on two orders of their rows ("second" and "second-b", "more" and "more-b"), so that the luck of one training
run can be told from the labels.

  labels --layer L   label games on the round-one networks. Layer 10: the search plays one seat. Layer 15: the game
                     follows the network while the search watches one seat. 840 games each (resumable)
  rows --layer L     replay a layer and store its rows
  train              the round-two networks, and the "more" networks
  play               without search, on four blocks of seeds: each trained set against the sealed network and
                     against round one, and round one against the sealed network
  table              the scores

Development only. Nothing here gives a verdict, and the first of the four blocks is the development block the variants
were chosen on. Seeds: labels 94010000 and 94015000 onward; games 93200000 (the development block), 94200000,
94210000 and 94220000 onward, 420 each.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill2 as V  # noqa: E402  (the variants: round one is one of them)
import distill2_rows as R  # noqa: E402

D, B, SB, sc = V.D, V.B, V.SB, V.sc
HOME = R.OUT / "round2"
FIRST = ("lead-b30", "20")  # the round-one variant and its networks' number
SETTINGS = ("--target", "lead", "--beta", "30", "--learning-rate", "3e-4")  # round one's
LAYERS = {10: 0, 15: 1}  # layer: 0 the search plays, 1 the game follows the network
# name: (number, the rows' directory, the number of the network that was searched for them, layers, training seed)
TRAINED = {"second": ("30", HOME / "rows", FIRST[1], "10,15", 0), "more": ("31", R.OUT / "rows", "", "4,9", 0),
           "second-b": ("32", HOME / "rows", FIRST[1], "10,15", 1), "more-b": ("33", R.OUT / "rows", "", "4,9", 1)}
BLOCKS = (93200000, 94200000, 94210000, 94220000)
# group: (side, against), as numbers before the optimizer
GROUPS = {"first-sealed": (FIRST[1], ""), **{f"{name}-{tag}": (number, against) for name, (number, *_) in TRAINED.items() for tag, against in (("sealed", ""), ("first", FIRST[1]))}}


def start_of(k):
    return V.OUT / "train" / f"{FIRST[0]}-{k}"


def native(trained):
    """The sealed networks, round one's and, once trained, the others, as native files in one directory."""
    import shutil
    from export_net import export
    info = D.configure()
    here = HOME / ("native" if trained else "native-labels")
    here.mkdir(parents=True, exist_ok=True)
    params = dict(sc.PARAMS_SHA)
    rows = {info[k]["id_row_sha256"] for k in B.OPTIMIZERS}
    sources = {FIRST[1]: start_of, **({number: (lambda k, name=name: HOME / "train" / f"{name}-{k}") for name, (number, *_) in TRAINED.items()} if trained else {})}
    for k in B.OPTIMIZERS:
        target = here / f"gauntlet-{k}.ednet"
        if not target.exists():
            shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", target)
        if SB.sha(target) != info[k]["file_sha256"]:
            raise SystemExit(f"{target} is not the sealed network's file")
        for number, where in sources.items():
            summary = json.loads((where(k) / "summary.json").read_text())
            made = export(str(where(k) / "kept"), here / f"gauntlet-{number}{k}.ednet", summary["kept_params_sha256"])
            rows.add(made["id_row_sha256"])
            params[f"n{number}{k}"] = made["params_sha256"]
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, here, rows.pop())


def label_jobs(layer):
    """One layer, laid out as the first round's, on the round-one networks."""
    if layer not in LAYERS:
        raise SystemExit("layers are 10 and 15")
    names = D.training()
    pairs = [(a, b) for a in names for b in names if a != b]
    budget, depth, candidates, z = D.SETTING
    nets = [f"n{FIRST[1]}{k}" for k in B.OPTIMIZERS]
    jobs = []
    for p, (a, b) in enumerate(pairs):
        net, opponent = nets[(p + layer) % 3], nets[(p + layer + layer // 3) % 3]
        for seat in (0, 1):
            jobs.append([f"M{layer:02d}_{p:03d}_{seat}", a, b, R.LABEL_SEED + 1000 * layer + p, seat, net, budget, depth, candidates, z, 1,
                         20000000 + 1000000 * layer + 2 * p + seat, LAYERS[layer], opponent])
    return jobs


def labels(layer, workers, again):
    native(False)
    R.pinned("round two labels")
    here = HOME / "labels" / f"layer-{layer:02d}"
    if again:
        D.replay_killed(here)
    games = sc.play([sc.job_line(*j) for j in label_jobs(layer)], here, workers, binary=R.BINARY)
    ok = [g for g in games.values() if g.get("status") == "OK"]
    print(json.dumps({"layer": layer, "games": len(games), "void": len(games) - len(ok), "searching_seat_wins": sum(g["winner"] == g["search_seat"] for g in ok),
                      "searched": sum(g["searched"] for g in ok), "departed": sum(g["departed"] for g in ok), "cpu_seconds_a_game": round(sum(g["total_cpu"] for g in ok) / max(1, len(ok)), 1)}))


def train():
    import shutil
    import subprocess
    for name, (number, rows, searched, layers, seed) in TRAINED.items():
        for k in B.OPTIMIZERS:
            out = HOME / "train" / f"{name}-{k}"
            command = [D.GPU_PYTHON, str(HERE / "distill2_train.py"), "--net", str(k), "--start", str(start_of(k) / "kept"), "--source", "second", "--second-rows", str(rows),
                       "--row-net", f"{searched}{k}", "--train", layers, "--valid", "none", *SETTINGS, "--seed", str(seed), "--output", str(out)]
            if not searched:
                command.append("--another-networks-rows")  # labels of the sealed network, trained on from round one's
            asked = HOME / "train" / f"{name}-{k}.command.json"
            if (out / "summary.json").exists():
                if json.loads(asked.read_text()) != command:
                    raise SystemExit(f"{out} was trained by another command")
                continue
            if out.exists():
                shutil.rmtree(out)  # an unfinished run
            out.parent.mkdir(parents=True, exist_ok=True)
            asked.write_text(json.dumps(command) + "\n")
            with (HOME / "train" / f"{name}-{k}.log").open("w") as log:
                subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT, env={key: v for key, v in os.environ.items() if key != "JAX_PLATFORMS"})
            # On its own training rows, and against the choice of the network the rows were searched for: a sign of life, not a result.
            last = json.loads((out / "summary.json").read_text())["history"][-1]["train"]
            print(name, k, json.dumps({key: last[key] for key in ("rows", "leaves_the_sealed_choice", "mean_lead_a_decision", "divergence_from_the_target")}), flush=True)


def eval_jobs():
    """{group: [(job, what it measures)]}: without search, every ordered pair of different training lists, both seats,
    each of the three networks, one seed a pair and block shared by every group."""
    names = D.training()
    pairs = [(a, b) for a in names for b in names if a != b]
    groups = {}
    for group, (side, against) in GROUPS.items():
        jobs = []
        for block, seed in enumerate(BLOCKS):
            for p, (a, b) in enumerate(pairs):
                for k in B.OPTIMIZERS:
                    for seat in (0, 1):
                        mine, other = f"n{side}{k}", f"n{against}{k}"
                        net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                        jobs.append(([f"{group}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                     {"pair": p, "k": k, "seat": seat, "block": block}))
        groups[group] = jobs
    return groups


def scores():
    """{group: {(block, k, pair, seat): the side's score}} from the games on disk."""
    import search_study as study
    out = {}
    for group, jobs in eval_jobs().items():
        games = sc.load(HOME / "eval" / group)
        out[group] = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for j, m in jobs if games.get(j[0], {}).get("status") == "OK"}
    return out


def summary(values, rng, keep=lambda key: True):
    """A mean with its 95% range from resampling the list pairs."""
    by_pair = {}
    for key, value in values.items():
        if keep(key):
            by_pair.setdefault(key[2], []).append(value)
    return D.blocks_summary(by_pair, rng)[0]


def pooled(got, kind, tag):
    """Both training runs of a kind ("second" or "more") in one set of games, against the sealed network or round one."""
    return {(*key, run): value for run in ("", "-b") for key, value in got[f"{kind}{run}-{tag}"].items()}


def less(a, b):
    """a less b, game by game: the same seed, lists, seat and optimizer in both. b may lack a's training run."""
    return {key: value - b[key if key in b else key[:4]] for key, value in a.items() if (key if key in b else key[:4]) in b}


def table():
    import numpy as np
    rng = np.random.default_rng(BLOCKS[1])
    got = scores()
    wanted = eval_jobs()
    report = {}

    def line(name, values):
        report[name] = {"all": summary(values, rng), "by_network": {k: summary(values, rng, lambda key, k=k: key[1] == k)["score"] for k in B.OPTIMIZERS},
                        "by_block": [summary(values, rng, lambda key, b=b: key[0] == b)["score"] for b in range(len(BLOCKS))]}
        s = report[name]["all"]
        if s["score"] is None:
            print(f"{name:<44} no games yet")
            return
        show = lambda x: "none" if x is None else f"{100 * x:.1f}"  # noqa: E731
        print(f"{name:<44} {100 * s['score']:6.2f} ({100 * s['range'][0]:.2f} to {100 * s['range'][1]:.2f})  games {s['games']}"
              f"   by network {' '.join(show(x) for x in report[name]['by_network'].values())}   by block {' '.join(show(x) for x in report[name]['by_block'])}", flush=True)

    for group, values in got.items():
        line(group, values)
        report[group]["void"] = len(wanted[group]) - len(values)
    first = got["first-sealed"]
    second, more = pooled(got, "second", "sealed"), pooled(got, "more", "sealed")
    print("the three numbers, both training runs together:")
    line("1 second against first", pooled(got, "second", "first"))
    line("2 second less first, against sealed", less(second, first))
    line("3 second less more, against sealed", less(second, more))
    print("beside them:")
    line("more against first", pooled(got, "more", "first"))
    line("more less first, against sealed", less(more, first))
    line("second less more, against first", less(pooled(got, "second", "first"), pooled(got, "more", "first")))
    for run in ("", "-b"):
        # "alone" keeps a single run's line from taking the name, and the place in scores.json, of the line for both runs
        line(f"second{run} alone less first, against sealed", less(got[f"second{run}-sealed"], first))
        line(f"more{run} alone less first, against sealed", less(got[f"more{run}-sealed"], first))
    line("second less second-b, against sealed", less(got["second-sealed"], got["second-b-sealed"]))
    line("more less more-b, against sealed", less(got["more-sealed"], got["more-b-sealed"]))
    (HOME / "scores.json").write_text(json.dumps(report, indent=1) + "\n")


def play(workers):
    native(True)
    D.pinned(sc.inputs(sc.BIN, sc.SCRIPTS), "evaluation")
    for group, jobs in eval_jobs().items():
        sc.play([sc.job_line(*j) for j, _ in jobs], HOME / "eval" / group, workers)
    table()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("labels", "rows", "train", "play", "table"))
    parser.add_argument("--layer", type=int, default=10)
    parser.add_argument("--replay-killed", action="store_true", help="labels: a game whose worker was killed by signal 9 is played again, once, and listed")
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "labels":
        labels(args.layer, args.workers, args.replay_killed)
    elif args.command == "rows":
        R.layer_rows(args.layer, args.workers, label_jobs(args.layer), HOME / "labels" / f"layer-{args.layer:02d}", HOME / "rows" / f"layer-{args.layer:02d}")
    elif args.command == "train":
        train()
    elif args.command == "play":
        play(args.workers)
    else:
        D.configure()
        table()


if __name__ == "__main__":
    main()
