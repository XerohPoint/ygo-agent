#!/usr/bin/env python3
"""Second attempt at search distillation: development of the training target.

The first attempt (docs/edison-distill.md) ended NO_GO with a small real gain. This tool tries other training targets
and scores each on the development block, which the first attempt had already read:

  variant NAME NUMBER [trainer options]   train the three networks (distill2_train.py), then play each against the
                                          sealed network it started from and against the other two, without search
  tune NAME [trainer options]             train the three networks on the second attempt's rows and score them on its
                                          held-out layers by the search's own estimates, with no game played
  table                                   every variant played, in the order played

Without --source second among the trainer options a variant trains on the first attempt's rows, layers 0 to 8.

Nothing here gives a verdict. A variant chosen on this block is biased upward on it; the verdict comes from a final
block on seeds nothing has read, under a rule written down before it is played.

A variant's networks are named n<NUMBER><optimizer> in the native binary's files. NUMBER is two digits, 10 to 79.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill as D  # noqa: E402  (the first attempt: its rows, evaluation jobs and scoring)

B, SB, sc = D.B, D.SB, D.sc
OUT = Path(os.environ.get("EDISON_DISTILL2_BUILD", "/home/mada/ygo-agent/build/edison-distill2-2026-12-02")).resolve()
ROWS = D.OUT / "rows"
GROUPS = ("plain-search", "cross-new")  # against the parent, and against the other two sealed networks


def second(extra):
    return any(a == "--source" and b == "second" for a, b in zip(extra, extra[1:])) or "--source=second" in extra


def train(name, extra):
    """Train a variant's three networks, or find them trained already, under these options and no others."""
    import shutil
    import subprocess
    for k in B.OPTIMIZERS:
        out = OUT / "train" / f"{name}-{k}"
        asked = OUT / "train" / f"{name}-{k}.options.json"
        if (out / "summary.json").exists():
            # A run from before the options were kept beside it is taken as it stands; its record is in variants.jsonl.
            if asked.exists() and json.loads(asked.read_text()) != extra:
                raise SystemExit(f"{out} was trained under other options: {' '.join(json.loads(asked.read_text()))}")
            continue
        if out.exists():
            shutil.rmtree(out)  # an unfinished run
        out.parent.mkdir(parents=True, exist_ok=True)
        rows = [] if second(extra) else ["--rows", str(ROWS)]
        command = [D.GPU_PYTHON, str(HERE / "distill2_train.py"), "--net", str(k), *rows, "--output", str(out), *extra]
        asked.write_text(json.dumps(extra) + "\n")
        with (OUT / "train" / f"{name}-{k}.log").open("w") as log:
            subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT, env={key: v for key, v in os.environ.items() if key != "JAX_PLATFORMS"})


def recorded(record, name):
    """The names in one of the two records, and a refusal if this name is in the other: a tuned name is not a played one."""
    other = OUT / ("tuned.jsonl" if record.name == "variants.jsonl" else "variants.jsonl")
    if other.exists() and any(json.loads(line)["variant"] == name for line in other.read_text().splitlines()):
        raise SystemExit(f"{name} is already in {other.name}")
    return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []


def native(name, number):
    """The sealed networks and this variant's, as native files in the variant's own directory."""
    import shutil
    from export_net import export
    info = D.configure()
    here = OUT / "native" / name
    here.mkdir(parents=True, exist_ok=True)
    params = dict(sc.PARAMS_SHA)
    rows = {info[k]["id_row_sha256"] for k in B.OPTIMIZERS}
    for k in B.OPTIMIZERS:
        target = here / f"gauntlet-{k}.ednet"
        if not target.exists():
            shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", target)
        if SB.sha(target) != info[k]["file_sha256"]:
            raise SystemExit(f"{target} is not the sealed network's file")
        summary = json.loads((OUT / "train" / f"{name}-{k}" / "summary.json").read_text())
        made = export(str(OUT / "train" / f"{name}-{k}" / "kept"), here / f"gauntlet-{number}{k}.ednet", summary["kept_params_sha256"])
        rows.add(made["id_row_sha256"])
        params[f"n{number}{k}"] = made["params_sha256"]
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, here, rows.pop())
    D.pinned(sc.inputs(sc.BIN, sc.SCRIPTS), "evaluation")


def evaluate(name, number, workers, block="dev"):
    import numpy as np
    native(name, number)
    D.ARMS = {"search": str(number)}
    jobs = D.eval_jobs(block)
    rng = np.random.default_rng(D.EVAL_SEED[block])
    out = {"variant": name, "number": number, "block": block}
    for group in GROUPS:
        games = sc.play([sc.job_line(*j) for j, _ in jobs[group]], OUT / "eval" / block / name / group, workers)
        scored = D.group_scores(jobs[group], games)
        shown, _ = D.blocks_summary(D.by_block(scored), rng)
        out[group] = {**shown, "void": len(jobs[group]) - len(scored),
                      "by_network": {k: D.blocks_summary(D.by_block(scored, lambda meta: meta["k"] == k), rng)[0]["score"] for k in B.OPTIMIZERS}}
    return out


def variant(name, number, extra, workers):
    if not 10 <= number <= 79:
        raise SystemExit("a variant's number is 10 to 79")
    record = OUT / "variants.jsonl"
    done = recorded(record, name)
    if any((v["variant"] == name) != (v["number"] == number) for v in done):
        raise SystemExit("that name or number belongs to another variant")
    train(name, extra)
    out = evaluate(name, number, workers)
    out.update(held_out(name), options=extra)
    if not any(v["variant"] == name for v in done):
        with record.open("a") as log:
            log.write(json.dumps(out) + "\n")
    show(out)


def held_out(name):
    """What each of a variant's networks does on its held-out layers after its last epoch."""
    out = {"held_out": {}}
    for k in B.OPTIMIZERS:
        summary = json.loads((OUT / "train" / f"{name}-{k}" / "summary.json").read_text())
        if out.setdefault("settings", summary["settings"]) != summary["settings"] or out.setdefault("train_layers", summary["train_layers"]) != summary["train_layers"]:
            raise SystemExit(f"{name}: the three networks were not trained under the same settings")
        out["held_out"][k] = {key: value for key, value in summary["history"][-1].items() if key.startswith("valid")}
    return out


def offline(v):
    """A line for each held-out layer: the three networks' mean, and for a lead its error over their rows together."""
    lines = []
    held = {k: ({"valid": h} if "rows" in h else h) for k, h in v["held_out"].items()}  # the first variants recorded one layer, unnamed
    for layer in sorted(next(iter(held.values()))):
        rows = [held[k][layer] for k in held]
        mean = lambda key: sum((r[key] or 0.0) * r["rows"] for r in rows) / sum(r["rows"] for r in rows)  # noqa: E731
        line = (f"moved where stayed {100 * mean('leaves_the_sealed_choice_where_search_stayed'):.1f}%  "
                f"search's option: clear {100 * mean('plays_searchs_option_where_its_gain_was_above_twice_its_error'):.1f}% "
                f"other {100 * mean('plays_searchs_option_at_the_other_departures'):.1f}%")
        if "mean_lead_a_decision" in rows[0]:
            error = sum((r["its_error"] * r["rows"]) ** 2 for r in rows) ** 0.5 / sum(r["rows"] for r in rows)
            line = (f"lead a decision {mean('mean_lead_a_decision'):.4f} +-{error:.4f}  leaves {100 * mean('leaves_the_sealed_choice'):.1f}% "
                    f"(not compared {100 * mean('of_those_to_an_option_not_compared'):.1f}%)  " + line)
        lines.append(f"  {layer:<9} {line}")
    return lines


def show(v):
    if "plain-search" in v:
        head, cross = v["plain-search"], v["cross-new"]
        played = (f"parent {100 * head['score']:.1f} ({100 * head['range'][0]:.1f}-{100 * head['range'][1]:.1f})  "
                  f"others {100 * cross['score']:.1f} ({100 * cross['range'][0]:.1f}-{100 * cross['range'][1]:.1f})  ")
    else:
        played = ""
    print(f"{v['variant']:<22} {played}{' '.join(v['options'])}")
    print("\n".join(offline(v)), flush=True)


def tune(name, extra):
    extra = ["--source", "second", *extra]
    record = OUT / "tuned.jsonl"
    done = [v["variant"] for v in recorded(record, name)]
    train(name, extra)
    out = {"variant": name, **held_out(name), "options": extra}
    if name not in done:
        with record.open("a") as log:
            log.write(json.dumps(out) + "\n")
    show(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("variant", "tune", "table"))
    parser.add_argument("name", nargs="?")
    parser.add_argument("number", nargs="?", type=int)
    parser.add_argument("--workers", type=int, default=15)
    args, extra = parser.parse_known_args()
    if args.command == "variant":
        variant(args.name, args.number, extra, args.workers)
    elif args.command == "tune":
        tune(args.name, extra)
    else:
        for record in ("variants.jsonl", "tuned.jsonl"):
            if (OUT / record).exists():
                for line in (OUT / record).read_text().splitlines():
                    show(json.loads(line))


if __name__ == "__main__":
    main()
