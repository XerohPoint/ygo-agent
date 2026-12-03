#!/usr/bin/env python3
"""Search distillation, third attempt: a pilot of a loop. Do rounds of labels keep adding?

One round of labels moved a network about 3.5 points against the network it started from, and a second round added a
little to that (docs/edison-distill2.md). This pilot runs five more rounds with nothing changed and nothing chosen on
the way, and then plays one final block. Its rule is docs/edison-distill3-rule.md, committed before any game here.

A round R (3 to 7) is two layers of 840 label games with the search on the networks of round R-1, the search playing
one seat in the first and watching the network's own game in the second, and then each network of round R-1 trained
on its own rows of those two layers under the settings of rounds one and two. Round one is the variant lead-b30 of
distill2.py; round two is the set "second" of distill2_round.py, its first training run.

  labels --round R --line L   a layer's label games (L 0: the search plays; 1: it watches). Resumable
  rows --round R --line L     replay the layer and store its rows
  train --round R             the three networks of round R
  loop                        every round in turn, each step in its own process; takes up where it stopped
  layers                      each label layer's totals
  final                       the final block: played once, on the rule and the tools as committed
  verdict                     the scores, and the verdict by the rule

No game without search is played before the final block: no round is scored, kept or dropped on the way. The rule
and the tools are committed before the first label game, and what they were then is written down (rule.json). The
rule cannot change after that; a tool can, by a commit, and the final block's record names any that did.
Seeds: labels 95000000 + 1000 * layer onward, where a round's layers are 10 R and 10 R + 5; the final block is eight
blocks of 420 from 95500000, 10000 apart. EDISON_DISTILL3_SMOKE=N runs two rounds on N list pairs with other seeds, in
its own directory, to test the tool.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill2_round as P  # noqa: E402  (rounds one and two)

V, R, D, B, SB, sc = P.V, P.R, P.D, P.B, P.SB, P.sc
SMOKE = int(os.environ.get("EDISON_DISTILL3_SMOKE", "0"))
HOME = Path(os.environ.get("EDISON_DISTILL3_BUILD", "/home/mada/ygo-agent/build/edison-distill3-2026-12-03")).resolve() / ("smoke" if SMOKE else "")
START = 2  # the round the pilot begins from
ROUNDS = (3, 4) if SMOKE else (3, 4, 5, 6, 7)
LAST, MID = ROUNDS[-1], ROUNDS[len(ROUNDS) // 2 - 1]  # 7 and 4
NUMBER = {0: "", 1: P.FIRST[1], 2: P.TRAINED["second"][0], 3: "40", 4: "41", 5: "42", 6: "43", 7: "44"}  # a round's networks are n<NUMBER><optimizer>
SETTINGS = P.SETTINGS
LABEL_SEED = 95900000 if SMOKE else 95000000
FINAL = (95950000,) if SMOKE else tuple(95500000 + 10000 * i for i in range(8))
BAR, LATE_BAR, VOID_LIMIT = 0.53, 0.51, 0.01
# group: (a round, the round it plays). The rule reads the last three; the rest is the curve.
GROUPS = {**{f"r{r}-sealed": (r, 0) for r in range(1, LAST + 1)}, **{f"r{r}-r{r - 1}": (r, r - 1) for r in range(2, LAST + 1)},
          f"r{LAST}-r{START}": (LAST, START), f"r{LAST}-r{MID}": (LAST, MID)}
RULE_GROUPS = (f"r{LAST}-r{START}", f"r{LAST}-r{MID}", f"r{LAST}-sealed", f"r{START}-sealed")
RULE_FILES = ("docs/edison-distill3-rule.md", "tools/edison/distill/distill3.py", "tools/edison/distill/distill2_round.py", "tools/edison/distill/distill2.py",
              "tools/edison/distill/distill2_rows.py", "tools/edison/distill/distill2_train.py", "tools/edison/distill/distill.py", "tools/edison/distill/distill_train.py",
              "tools/edison/search/search_common.py", "tools/edison/search/search_study.py", "tools/edison/search/export_net.py",
              "tools/edison/heldout/stage_b_search.py", "tools/edison/heldout/stage_b.py", "tools/edison/learner/decks.py")


def rule_guard():
    """The rule and the tools are committed before the pilot's first game; what they were is written down once. The
    rule itself must not change after that. A tool may, by a commit: the ones that did are returned, for the report."""
    if SMOKE:
        return None
    if D.git("status", "--porcelain", "--", *RULE_FILES):
        raise SystemExit("commit the rule and the tools first")
    now = {path: SB.sha(D.ROOT / path) for path in RULE_FILES}
    record = HOME / "rule.json"
    if not record.exists():
        HOME.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"commit": D.git("rev-parse", "HEAD"), "files": now}, indent=1) + "\n")
    began = json.loads(record.read_text())
    if began["files"][RULE_FILES[0]] != now[RULE_FILES[0]]:
        raise SystemExit("the rule changed since the pilot's first game")
    return {"commit": began["commit"], "tools_changed_since": sorted(path for path in RULE_FILES if began["files"].get(path) != now[path])}


def where(r, k):
    """The directory of round r's network for an optimizer."""
    if r == 1:
        return P.start_of(k)
    if r == 2:
        return P.HOME / "train" / f"second-{k}"
    return HOME / "train" / f"round-{r}-{k}"


def pairs():
    names = D.training()
    every = [(a, b) for a in names for b in names if a != b]
    return every[::len(every) // SMOKE][:SMOKE] if SMOKE else every


def layer_of(r, line):
    if r not in ROUNDS or line not in (0, 1):
        raise SystemExit(f"rounds are {ROUNDS[0]} to {LAST}, lines 0 and 1")
    return 10 * r + 5 * line


def native(name, rounds):
    """The sealed networks and these rounds', as native files in a directory of their own."""
    import shutil
    from export_net import export
    info = D.configure()
    here = HOME / "native" / name
    here.mkdir(parents=True, exist_ok=True)
    params = dict(sc.PARAMS_SHA)
    rows = {info[k]["id_row_sha256"] for k in B.OPTIMIZERS}
    for k in B.OPTIMIZERS:
        target = here / f"gauntlet-{k}.ednet"
        if not target.exists():
            shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", target)
        if SB.sha(target) != info[k]["file_sha256"]:
            raise SystemExit(f"{target} is not the sealed network's file")
        for r in rounds:
            summary = json.loads((where(r, k) / "summary.json").read_text())
            made = export(str(where(r, k) / "kept"), here / f"gauntlet-{NUMBER[r]}{k}.ednet", summary["kept_params_sha256"])
            rows.add(made["id_row_sha256"])
            params[f"n{NUMBER[r]}{k}"] = made["params_sha256"]
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, here, rows.pop())


def label_jobs(r, line):
    """A layer of round r, on the networks of round r-1. Line 0: the search plays one seat against the same network
    without it. Line 1: two of the three networks play and the search watches one seat, the other seat's network two
    on from the watched one, as in round two. The network a list pair falls to moves on by one each round."""
    layer = layer_of(r, line)
    budget, depth, candidates, z = D.SETTING
    nets = [f"n{NUMBER[r - 1]}{k}" for k in B.OPTIMIZERS]
    jobs = []
    for p, (a, b) in enumerate(pairs()):
        net, opponent = (nets[(p + r) % 3],) * 2 if line == 0 else (nets[(p + r + 1) % 3], nets[(p + r) % 3])
        for seat in (0, 1):
            jobs.append([f"M{layer:02d}_{p:03d}_{seat}", a, b, LABEL_SEED + 1000 * layer + p, seat, net, budget, depth, candidates, z, 1,
                         20000000 + 1000000 * layer + 2 * p + seat, line, opponent])
    return jobs


def totals(layer, games):
    ok = [g for g in games.values() if g.get("status") == "OK"]
    return {"layer": layer, "games": len(games), "void": len(games) - len(ok), "searching_seat_wins": sum(g["winner"] == g["search_seat"] for g in ok),
            "searched": sum(g["searched"] for g in ok), "departed": sum(g["departed"] for g in ok), "cpu_seconds_a_game": round(sum(g["total_cpu"] for g in ok) / max(1, len(ok)), 1)}


def labels(r, line, workers, again):
    layer = layer_of(r, line)
    rule_guard()
    native(f"round-{r}", [r - 1])
    R.pinned("the loop's labels")
    here = HOME / "labels" / f"layer-{layer:02d}"
    if again:
        D.replay_killed(here)
    games = sc.play([sc.job_line(*j) for j in label_jobs(r, line)], here, workers, binary=R.BINARY)
    print(json.dumps(totals(layer, games)), flush=True)


def rows(r, line, workers):
    layer = layer_of(r, line)
    R.layer_rows(layer, workers, label_jobs(r, line), HOME / "labels" / f"layer-{layer:02d}", HOME / "rows" / f"layer-{layer:02d}")


def train(r):
    import shutil
    import subprocess
    if r not in ROUNDS:
        raise SystemExit(f"rounds are {ROUNDS[0]} to {LAST}")
    rule_guard()
    for k in B.OPTIMIZERS:
        out = where(r, k)
        command = [D.GPU_PYTHON, str(HERE / "distill2_train.py"), "--net", str(k), "--start", str(where(r - 1, k) / "kept"), "--source", "second", "--second-rows", str(HOME / "rows"),
                   "--row-net", f"{NUMBER[r - 1]}{k}", "--train", f"{layer_of(r, 0)},{layer_of(r, 1)}", "--valid", "none", *SETTINGS, "--seed", "0", "--output", str(out)]
        asked = HOME / "train" / f"round-{r}-{k}.command.json"
        if (out / "summary.json").exists():
            if json.loads(asked.read_text()) != command:
                raise SystemExit(f"{out} was trained by another command")
            continue
        if out.exists():
            shutil.rmtree(out)  # an unfinished run
        out.parent.mkdir(parents=True, exist_ok=True)
        asked.write_text(json.dumps(command) + "\n")
        with (HOME / "train" / f"round-{r}-{k}.log").open("w") as log:
            subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT, env={key: v for key, v in os.environ.items() if key != "JAX_PLATFORMS"})
        # On its own training rows, against the choice of the network they were searched for: a sign of life, not a result.
        last = json.loads((out / "summary.json").read_text())["history"][-1]["train"]
        print(f"round {r}", k, json.dumps({key: last[key] for key in ("rows", "leaves_the_sealed_choice", "mean_lead_a_decision", "divergence_from_the_target")}), flush=True)


def loop(workers):
    """Every round in turn. Each step is its own process, since a round's networks are set for the binary once a process.
    A layer whose rows are stored is done: its games are not touched again. Until then a game whose worker was killed
    is played again, once (distill.replay_killed)."""
    import subprocess
    import time
    rule_guard()

    def step(*args):
        print(time.strftime("%Y-%m-%d %H:%M:%S"), *args, flush=True)
        subprocess.run([sys.executable, str(Path(__file__).resolve()), *args, "--workers", str(workers)], check=True)

    for r in ROUNDS:
        if all((where(r, k) / "summary.json").exists() for k in B.OPTIMIZERS):
            continue
        for line in (0, 1):
            if not (HOME / "rows" / f"layer-{layer_of(r, line):02d}" / "report.json").exists():
                step("labels", "--round", str(r), "--line", str(line), "--replay-killed")
                step("rows", "--round", str(r), "--line", str(line))
        step("train", "--round", str(r))
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "every round is trained", flush=True)


def layers():
    for r in ROUNDS:
        for line in (0, 1):
            here = HOME / "labels" / f"layer-{layer_of(r, line):02d}"
            if here.exists():
                print(json.dumps({"round": r, "line": line, **totals(layer_of(r, line), sc.load(here))}), flush=True)


def eval_jobs():
    """{group: [(job, what it measures)]}: without search, every ordered pair of different training lists, both seats,
    each of the three networks, one seed a pair and block, the same in every group."""
    groups = {}
    for group, (side, against) in GROUPS.items():
        jobs = []
        for block, seed in enumerate(FINAL):
            for p, (a, b) in enumerate(pairs()):
                for k in B.OPTIMIZERS:
                    for seat in (0, 1):
                        mine, other = f"n{NUMBER[side]}{k}", f"n{NUMBER[against]}{k}"
                        net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                        jobs.append(([f"{group}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                     {"pair": p, "k": k, "seat": seat, "block": block}))
        groups[group] = jobs
    return groups


def final_guard(starting):
    """The final block is played on the rule and the tools as committed, and read on the same. What it began on is
    written beside its games once and must still hold. Nothing here can stop a second final block in another
    directory: that it is played once is this pilot's undertaking."""
    if SMOKE:
        return None
    since = rule_guard()
    now = {"files": {path: SB.sha(D.ROOT / path) for path in RULE_FILES}}
    record = HOME / "eval" / "final.json"
    if not record.exists():
        if not starting:
            raise SystemExit("the final block has not been played")
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"commit": D.git("rev-parse", "HEAD"), "the_pilot_began_on": since, **now}, indent=1) + "\n")
    began = json.loads(record.read_text())
    if began["files"] != now["files"]:
        raise SystemExit("the rule or a tool changed since the final block began")
    return began


def final(workers, again):
    missing = [f"round {r}, {k}" for r in ROUNDS for k in B.OPTIMIZERS if not (where(r, k) / "summary.json").exists()]
    if missing:
        raise SystemExit(f"not trained yet: {missing[0]}")
    native("final", range(1, LAST + 1))
    D.pinned(sc.inputs(sc.BIN, sc.SCRIPTS), "evaluation")
    final_guard(True)  # only once everything it needs is there
    for group, jobs in eval_jobs().items():
        if again:
            D.replay_killed(HOME / "eval" / group)
        games = sc.play([sc.job_line(*j) for j, _ in jobs], HOME / "eval" / group, workers)
        print(json.dumps({"group": group, "games": len(games), "void": sum(g.get("status") != "OK" for g in games.values())}), flush=True)


def scores(built):
    """{group: {(block, k, pair, seat): the side's score}} from the games on disk, and what is to be told of each group.
    Every game must be there, played on its own job and on the inputs and networks as they are now."""
    import search_study as study
    out, told = {}, {}
    for group, jobs in eval_jobs().items():
        here = HOME / "eval" / group
        if not here.with_suffix(".inputs").exists() or json.loads(here.with_suffix(".inputs").read_text()) != built:
            raise SystemExit(f"{group} is not played, or was played with other networks or inputs than the ones now trained")
        games = sc.load(here)
        missing = [j[0] for j, _ in jobs if j[0] not in games]
        if missing:
            raise SystemExit(f"{group}: {len(missing)} games are not played")
        other = [j[0] for j, _ in jobs if games[j[0]].get("job") != D.as_recorded(j)]
        if other:
            raise SystemExit(f"{group}: {len(other)} games were played on other jobs, such as {other[0]}")
        out[group] = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for j, m in jobs if games[j[0]].get("status") == "OK"}
        told[group] = {"games": len(jobs), "void": len(jobs) - len(out[group]), "replayed_after_a_killed_worker": D.replayed(here),
                       "attempts": sum(json.loads(line).get("event") == "start" for line in here.with_suffix(".attempts").read_text().splitlines())}
    return out, told


def summary(values, rng, keep=lambda key: True):
    """A mean with its 95% range from resampling the ordered list pairs: what is shown, and (mean, low, high) unrounded."""
    by_pair = {}
    for key, value in values.items():
        if keep(key):
            by_pair.setdefault(key[2], []).append(value)
    return D.blocks_summary(by_pair, rng)


def decide(one, two, three, void):
    """The rule of docs/edison-distill3-rule.md. Each of one, two, three is (mean, low, high); void is the largest void share of a group it reads."""
    if void > VOID_LIMIT:
        return "NO_VERDICT"
    if one[1] > BAR and two[1] > LATE_BAR and three[1] > 0.0:
        return "GO"
    if one[2] < BAR:
        return "NO_GO"
    return "UNCLEAR"


def verdict():
    import numpy as np
    began = final_guard(False)
    native("final", range(1, LAST + 1))
    got, told = scores(sc.inputs(sc.BIN, sc.SCRIPTS))
    report = {"began": began, "groups": {}}
    raws = {}

    def line(name, values, title=None):
        """Each line is resampled once, on draws of its own, and shown wherever it is shown from that one reading."""
        if name not in raws:
            rng = np.random.default_rng([FINAL[0], len(raws)])
            shown, raws[name] = summary(values, rng)
            report["groups"][name] = {"all": shown, "by_network": {k: summary(values, rng, lambda key, k=k: key[1] == k)[0]["score"] for k in B.OPTIMIZERS},
                                      "by_block": [summary(values, rng, lambda key, b=b: key[0] == b)[0]["score"] for b in range(len(FINAL))]}
        entry = report["groups"][name]
        shown = entry["all"]
        show = lambda x: "none" if x is None else f"{100 * x:.1f}"  # noqa: E731
        print(f"{title or name:<44} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"   by network {' '.join(show(x) for x in entry['by_network'].values())}   by block {' '.join(show(x) for x in entry['by_block'])}", flush=True)
        return raws[name]

    for group, values in got.items():
        line(group, values)
        report["groups"][group].update(told[group])
    print("the three numbers of the rule:")
    one = line(f"r{LAST}-r{START}", got[f"r{LAST}-r{START}"], f"1 round {LAST} against round {START}")
    two = line(f"r{LAST}-r{MID}", got[f"r{LAST}-r{MID}"], f"2 round {LAST} against round {MID}")
    three = line(f"3 round {LAST} less round {START}, against sealed", P.less(got[f"r{LAST}-sealed"], got[f"r{START}-sealed"]))
    void = max(told[g]["void"] / told[g]["games"] for g in RULE_GROUPS)
    report["rule"] = {"bar": BAR, "late_bar": LATE_BAR, "void_limit": VOID_LIMIT, "largest_void_share": round(void, 5), "one": one, "two": two, "three": three,
                      "verdict": decide(one, two, three, void)}
    print("verdict:", report["rule"]["verdict"], flush=True)
    (HOME / "verdict.json").write_text(json.dumps(report, indent=1) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("labels", "rows", "train", "loop", "layers", "final", "verdict"))
    parser.add_argument("--round", type=int, default=ROUNDS[0])
    parser.add_argument("--line", type=int, default=0)
    parser.add_argument("--replay-killed", action="store_true", help="labels, final: a game whose worker was killed by signal 9 is played again, once, and listed")
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "labels":
        labels(args.round, args.line, args.workers, args.replay_killed)
    elif args.command == "rows":
        rows(args.round, args.line, args.workers)
    elif args.command == "train":
        train(args.round)
    elif args.command == "loop":
        loop(args.workers)
    elif args.command == "layers":
        layers()
    elif args.command == "final":
        final(args.workers, args.replay_killed)
    else:
        verdict()


if __name__ == "__main__":
    main()
