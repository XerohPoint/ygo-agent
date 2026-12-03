#!/usr/bin/env python3
"""Second attempt at search distillation: rows that carry every option the search compared, and a score read from them.

The first attempt's rows held one fact about a searched decision: the option search played. The search binary built
from this commit also records, for every option it compared, its lead over the network's own choice on the deals both
finished, with the lead's error (edison_search.cpp, "candidates"). These rows keep that, option by option.

A lead estimates how much better an option is than the network's choice, under the search's own rollouts. So rows a
network was not trained on score it without a game being played: the mean lead of the option it would play, counting
its sealed parent's choice as zero. Three things bend that score, and docs/edison-distill2.md sizes them. The search
spends its second round on the option that led after the first, so a recorded lead runs low on average. An option the
search did not compare counts zero, which flatters a network that moves to one. And search's own choice scored this
way on the same rows would be flattered, since search picked it for its lead on those very deals; where a position
was searched twice, the first search's choice is scored on the second's deals.

  labels    play one layer of label games with the candidates recorded (resumable). Layers 0 to 4 are played by the
            search, as in the first attempt. Layers 5 to 9 follow the network while the search watches one seat, so
            their positions are the ones a network without search reaches
  rows      replay a layer and store its rows
  twice     play the twice-searched set: games that follow the network while the search runs at every decision of
            one seat, each played with two search seeds. The positions are the same in both; the deals are not
  collect   replay that set and store its rows, both searches' estimates pooled
  score     NAME=CHECKPOINT ...   each checkpoint's networks on those rows

Seeds: labels 94000000 + 1000 * layer, the twice-searched set 94900000 to 94900419.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import distill as D  # noqa: E402

sc, B, SB = D.sc, D.B, D.SB
OUT = Path(os.environ.get("EDISON_DISTILL2_BUILD", "/home/mada/ygo-agent/build/edison-distill2-2026-12-02")).resolve()
BINARY = D.ROOT / "build/forward_model/edison_search_cand"  # r5's search with the candidates recorded; plays r5's games
FLAT = ("deals", "mean", "lead", "lead_error", "lead_deals")  # one number an option, in the order of "actions"
TWICE_SEED, TWICE_STRIDE = 94900000, 7
LABEL_SEED, LAYERS, NETWORK_LINE_FROM = 94000000, 10, 5
PINNED = D.PINNED


def pinned(where):
    """Every game of the second attempt is played by one binary on one set of scripts, database, lists and networks."""
    built = sc.inputs(BINARY, sc.SCRIPTS)
    mine = {**{key: built.get(key) for key in PINNED}, "nets": {name: built["nets"].get(name) for name in D.NETS}}
    path = OUT / "pin.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(mine, indent=1) + "\n")
    if mine != json.loads(path.read_text()):
        raise SystemExit(f"{where}: not the binary, scripts, database, lists, code list or sealed networks the second attempt began with")


def label_jobs(layer):
    """One layer, laid out as the first attempt's: every ordered pair of different training lists, the search in each
    seat, the searching network rotating by pair and layer and its opponent by thirds of nine layers. 840 games."""
    if not 0 <= layer < LAYERS:
        raise SystemExit("layers are 0 to 9")
    names = D.training()
    pairs = [(a, b) for a in names for b in names if a != b]
    budget, depth, candidates, z = D.SETTING
    mode = int(layer >= NETWORK_LINE_FROM)
    jobs = []
    for p, (a, b) in enumerate(pairs):
        net = D.NETS[(p + layer) % 3]
        opponent = D.NETS[(p + layer + layer // 3) % 3]
        for seat in (0, 1):
            jobs.append([f"M{layer:02d}_{p:03d}_{seat}", a, b, LABEL_SEED + 1000 * layer + p, seat, net, budget, depth, candidates, z, 1, 20000000 + 1000000 * layer + 2 * p + seat, mode, opponent])
    return jobs


def labels(layer, workers, again):
    D.configure()
    pinned("labels")
    here = OUT / "labels" / f"layer-{layer:02d}"
    if again:
        D.replay_killed(here)
    games = sc.play([sc.job_line(*j) for j in label_jobs(layer)], here, workers, binary=BINARY)
    ok = [g for g in games.values() if g.get("status") == "OK"]
    print(json.dumps({"layer": layer, "games": len(games), "void": len(games) - len(ok), "searching_seat_wins": sum(g["winner"] == g["search_seat"] for g in ok),
                      "searched": sum(g["searched"] for g in ok), "departed": sum(g["departed"] for g in ok), "cpu_seconds_a_game": round(sum(g["total_cpu"] for g in ok) / max(1, len(ok)), 1)}))


def layer_part(task):
    here, part, items = task
    rows, dropped = [], []
    for index, job, game in items:
        if game.get("status") != "OK":
            dropped.append([job[0], "void: " + str(game.get("reason"))[:80]])
            continue
        try:
            mine = rows_of(job, game)
        except D.Differs as error:
            dropped.append([job[0], f"differs: {error}"[:120]])
            continue
        for row in mine:
            row.update(net=np.asarray([int(job[5][1:])]), seat=np.asarray([game["search_seat"]]), game=np.asarray([index]), opponent=np.asarray([int(job[13][1:])]))
        rows += mine
    path = Path(here) / f"part-{part:03d}.npz"
    if rows:
        scratch = path.with_name(path.name + ".tmp")
        save(rows, scratch)
        scratch.replace(path)
    return {"part": path.name, "sha256": SB.sha(path) if rows else None, "rows": len(rows), "dropped": dropped}


def layer_rows(layer, workers, jobs=None, source=None, here=None):
    """A layer's games replayed into rows. The second round (distill2_round.py) passes its own jobs and directories."""
    from concurrent.futures import ProcessPoolExecutor
    D.configure()
    jobs = jobs or label_jobs(layer)
    source = source or OUT / "labels" / f"layer-{layer:02d}"
    games = sc.load(source)
    wrong = [j[0] for j in jobs if games.get(j[0], {}).get("job") != D.as_recorded(j)]
    if wrong:
        raise SystemExit(f"{len(wrong)} games of this layer are missing or another job's, such as {wrong[0]}")
    pin = json.loads((OUT / "pin.json").read_text())
    built = json.loads(source.with_suffix(".inputs").read_text())
    if {**{key: built.get(key) for key in PINNED}, "nets": {name: built["nets"].get(name) for name in D.NETS}} != pin:
        raise SystemExit("this layer was played on other inputs than the second attempt's")
    here = here or OUT / "rows" / f"layer-{layer:02d}"
    here.mkdir(parents=True, exist_ok=True)
    for old in list(here.glob("part-*")) + [here / "report.json"]:
        old.unlink(missing_ok=True)
    items = [(i, j, games[j[0]]) for i, j in enumerate(jobs)]
    tasks = [(str(here), n, items[at:at + D.CHUNK]) for n, at in enumerate(range(0, len(items), D.CHUNK))]
    with ProcessPoolExecutor(workers, initializer=D.start_collector) as pool_:
        parts = list(pool_.map(layer_part, tasks))
    dropped = [d for p in parts for d in p["dropped"]]
    report = {"layer": layer, "games": len(jobs), "rows": sum(p["rows"] for p in parts), "dropped": dropped, "parts": {p["part"]: p["sha256"] for p in parts if p["sha256"]}}
    if len(dropped) > D.DROP_LIMIT * len(jobs):
        raise SystemExit(f"too many games dropped: {len(dropped)}, such as {dropped[:3]}")
    (here / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({**report, "dropped": len(dropped), "parts": len(report["parts"])}))


def twice_jobs():
    """60 games on the network's own line (mode 1), the search watching one seat, each with two search seeds."""
    names = D.training()
    pairs = [(a, b) for a in names for b in names if a != b]
    budget, depth, candidates, z = D.SETTING
    jobs = []
    for n, p in enumerate(range(0, len(pairs), TWICE_STRIDE)):
        a, b = pairs[p]
        for run in (0, 1):
            jobs.append([f"R{run}_{p:03d}_{n % 2}", a, b, TWICE_SEED + p, n % 2, D.NETS[n % 3], budget, depth, candidates, z, 1, 5000000 * (run + 1) + p, 1, D.NETS[n % 3]])
    return jobs


def options_of(entry, cands):
    """A decision's compared options as flat arrays over all its options. Zero deals marks an option not compared."""
    out = {key: np.zeros(entry[1], dtype=np.float32) for key in FLAT}
    for option, deals, mean, lead, error, lead_deals in cands:
        for key, value in zip(FLAT, (deals, mean, lead, error, lead_deals)):
            out[key][option] = value
    return out


def pool(a, b):
    """Two independent searches of one decision. They compare the same options, the ones the network ranks highest."""
    if not np.array_equal(a["deals"] > 0, b["deals"] > 0):
        raise D.Differs("the two searches compared different options")
    n = np.maximum(a["lead_deals"] + b["lead_deals"], 1)
    return {"deals": a["deals"] + b["deals"], "mean": (a["deals"] * a["mean"] + b["deals"] * b["mean"]) / np.maximum(a["deals"] + b["deals"], 1),
            "lead": (a["lead_deals"] * a["lead"] + b["lead_deals"] * b["lead"]) / n,
            "lead_error": np.sqrt((a["lead_deals"] * a["lead_error"]) ** 2 + (b["lead_deals"] * b["lead_error"]) ** 2) / n,
            "lead_deals": a["lead_deals"] + b["lead_deals"]}


def rows_of(job, game, second=None):
    """One game's searched decisions as the network read them, with every compared option's estimate.

    A mode 1 game follows the network, so its recorded moves are the network's and its log holds what search would have
    played. D.replay checks a log against the moves, so it is shown the moves; the search's own choice is put back after."""
    shown = game if job[12] == 0 else {**game, "log": [[*row[:4], game["moves"][row[0]], *row[5:]] for row in game["log"]]}
    rows = D.replay(job, shown)
    if not (len(rows) == len(game["log"]) == len(game["candidates"])):
        raise D.Differs("searched decisions and their candidates")
    for index, (row, entry, (decision, cands)) in enumerate(zip(rows, game["log"], game["candidates"])):
        if decision != entry[0]:
            raise D.Differs("a candidate list is not its decision's")
        flat = options_of(entry, cands)
        row["chosen"] = np.asarray([entry[4]])
        if second is not None:
            other = second["log"][index]
            if other[:2] != entry[:2] or other[3] != entry[3] or second["moves"] != game["moves"]:
                raise D.Differs("the second search saw another game")
            row["first"] = {key: value.copy() for key, value in flat.items()}
            row["second_chosen"] = np.asarray([other[4]])
            row["second"] = options_of(other, second["candidates"][index][1])
            flat = pool(flat, row["second"])
        row.update(flat)
    return rows


def collect_task(task):
    job, game, second = task
    rows = rows_of(job, game, second)
    for row in rows:
        row.update(net=np.asarray([int(job[5][1:])]), seat=np.asarray([game["search_seat"]]))
    return rows


def save(rows, path):
    width = max(r["cards"].shape[1] for r in rows)
    cards = np.zeros((len(rows), width, 45), dtype=np.uint8)
    for i, r in enumerate(rows):
        cards[i, :r["cards"].shape[1]] = r["cards"][0]
    keys = [k for k in rows[0] if k not in ("cards", "first", "second")]
    out = {key: np.concatenate([r[key] for r in rows]) for key in keys}
    for run in ("first", "second"):
        if run in rows[0]:
            out.update({f"{run}_{key}": np.concatenate([r[run][key] for r in rows]) for key in ("lead", "lead_deals")})
    with Path(path).open("wb") as handle:
        np.savez(handle, cards=cards, **out)


def load(paths, net=None):
    """Rows from these files, one network's if asked, in the layout the learner's minibatch reads."""
    parts = []
    for path in paths:
        with np.load(path) as data:
            parts.append({key: data[key] for key in data.files})
    width = max(p["cards"].shape[1] for p in parts)
    sizes = np.concatenate([p["sizes"] for p in parts])
    flat_keys = [key for key in parts[0] if key != "cards" and sum(len(p[key]) for p in parts) == int(sizes.sum()) != len(sizes)]
    merged = {key: np.concatenate([p[key] for p in parts]) for key in parts[0] if key != "cards"}
    cards = np.zeros((len(sizes), width, 45), dtype=np.uint8)
    at = 0
    for p in parts:
        cards[at:at + len(p["sizes"]), :p["cards"].shape[1]] = p["cards"]
        at += len(p["sizes"])
    keep = np.arange(len(sizes)) if net is None else np.nonzero(merged["net"] == net)[0]
    starts = np.r_[0, np.cumsum(sizes)[:-1]]
    flat = np.repeat(starts[keep] - np.r_[0, np.cumsum(sizes[keep])[:-1]], sizes[keep]) + np.arange(int(sizes[keep].sum()))
    out = {"cards": cards[keep]}
    for key, value in merged.items():
        out[key] = value[flat] if key in flat_keys else value[keep]
    out["offsets"] = np.r_[0, np.cumsum(out["sizes"])].astype(np.int64)
    n = len(keep)
    out["searched"] = out["chosen"].copy()
    out["return"] = out["value"].astype(np.float32)  # the value head is held to the value the sealed network gave
    for key in ("logp", "advantage"):
        out[key] = np.zeros(n, dtype=np.float32)
    out["weight"] = np.ones(n, dtype=np.float32)
    return out


def load_layers(layers, net, root=None):
    """A network's rows from these label layers, each part checked against its layer's report."""
    import hashlib
    paths, reports = [], {}
    for layer in layers:
        here = Path(root or OUT / "rows") / f"layer-{layer:02d}"
        if not (here / "report.json").exists():
            raise SystemExit(f"layer {layer} has no rows yet")
        raw = (here / "report.json").read_bytes()
        reports[str(layer)] = hashlib.sha256(raw).hexdigest()
        parts = json.loads(raw)["parts"]
        if sorted(parts) != sorted(p.name for p in here.glob("part-*")):
            raise SystemExit(f"layer {layer}: the part files are not the ones its report lists")
        for name, sha in sorted(parts.items()):
            if SB.sha(here / name) != sha:
                raise SystemExit(f"layer {layer}: {name} is not the file its report lists")
            paths.append(here / name)
    return load(paths, net), reports


def twice(workers):
    D.configure()
    games = sc.play([sc.job_line(*j) for j in twice_jobs()], OUT / "twice/games", workers, binary=BINARY)
    print(json.dumps({"games": len(games), "void": sum(g.get("status") != "OK" for g in games.values())}))


def collect(workers):
    from concurrent.futures import ProcessPoolExecutor
    D.configure()
    jobs = twice_jobs()
    games = sc.load(OUT / "twice/games")
    wrong = [j[0] for j in jobs if games.get(j[0], {}).get("job") != D.as_recorded(j) or games[j[0]].get("status") != "OK"]
    if wrong:
        raise SystemExit(f"{len(wrong)} games are missing, void or another job's, such as {wrong[0]}")
    tasks = [(first, games[first[0]], games[second[0]]) for first, second in zip(jobs[0::2], jobs[1::2])]
    with ProcessPoolExecutor(workers, initializer=D.start_collector) as pool_:
        rows = [row for part in pool_.map(collect_task, tasks) for row in part]
    save(rows, OUT / "twice/rows.npz")
    print(json.dumps({"games": len(tasks), "rows": len(rows)}))


def score_rows(top, data):
    """The mean lead of the options played, the sealed network's choice counting zero. An option the search did not
    compare has no estimate: it counts zero and its share is reported."""
    start = data["offsets"][:-1]
    moved = top != data["greedy"]
    played = start + top
    known = data["deals"][played] > 0
    lead = np.where(moved & known, data["lead"][played], 0.0)
    return {"decisions": len(top), "leaves_the_sealed_choice": round(float(moved.mean()), 4), "of_those_to_an_option_not_compared": round(float((moved & ~known).sum() / max(1, moved.sum())), 4),
            "mean_lead_a_decision": round(float(lead.mean()), 5), "its_error": round(float(lead.std(ddof=1) / np.sqrt(len(lead))), 5),
            "mean_lead_where_it_left": round(float(lead[moved & known].mean()), 4) if (moved & known).any() else None}


def reference(data):
    """What the search itself gains on these rows: the first search's choice, scored on the second search's deals."""
    start = data["offsets"][:-1]
    first = start + data["chosen"]
    moved = data["chosen"] != data["greedy"]
    lead = np.where(moved, data["second_lead"][first], 0.0)
    both = start + np.asarray([np.argmax(np.where(data["deals"][a:b] > 0, data["lead"][a:b], -np.inf)) for a, b in zip(data["offsets"][:-1], data["offsets"][1:])])
    best = np.maximum(data["lead"][both], 0.0)
    return {"decisions": len(moved), "search_leaves_the_sealed_choice": round(float(moved.mean()), 4), "search_mean_lead_a_decision": round(float(lead.mean()), 5),
            "its_error": round(float(lead.std(ddof=1) / np.sqrt(len(lead))), 5),
            "best_pooled_option_mean_lead_a_decision_flattered": round(float(best.mean()), 5)}


def score(named, device="gpu"):
    """named: {name: {optimizer: checkpoint stem}}. Every network on the twice-searched rows of its own parent."""
    os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import jax
    import distill2_train as T2
    from net import EdisonNet
    dev = jax.devices(device)[0]
    data = {int(k): load([OUT / "twice/rows.npz"], int(k)) for k in B.OPTIMIZERS}
    print("search", json.dumps(reference(load([OUT / "twice/rows.npz"]))), flush=True)
    for name, stems in named.items():
        tops, pooled = [], []
        for k, stem in stems.items():
            config, params, _, _ = T2.DT.load_checkpoint(str(stem))
            model = EdisonNet(config)
            forward = jax.jit(lambda p, mb, model=model: model.apply({"params": p}, mb))
            probs, _ = T2.read(forward, jax.device_put(jax.tree_util.tree_map(jax.numpy.asarray, params), dev), data[int(k)], dev)
            tops.append(T2.tops(probs, data[int(k)]))
            pooled.append(data[int(k)])
        merged = {key: np.concatenate([d[key] for d in pooled]) for key in ("greedy", "deals", "lead", "sizes")}
        merged["offsets"] = np.r_[0, np.cumsum(merged["sizes"])].astype(np.int64)
        print(name, json.dumps(score_rows(np.concatenate(tops), merged)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("labels", "rows", "twice", "collect", "score"))
    parser.add_argument("--layer", type=int, default=0)
    parser.add_argument("--replay-killed", action="store_true", help="labels: a game whose worker was killed by signal 9 is played again, once, and listed")
    parser.add_argument("named", nargs="*", help="score: NAME=DIRECTORY-PATTERN with {k} for the optimizer, or NAME=sealed")
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    if args.command == "labels":
        labels(args.layer, args.workers, args.replay_killed)
    elif args.command == "rows":
        layer_rows(args.layer, args.workers)
    elif args.command == "twice":
        twice(args.workers)
    elif args.command == "collect":
        collect(args.workers)
    else:
        named = {}
        for item in args.named:
            name, pattern = item.split("=", 1)
            named[name] = {k: (T_RUNS() / f"main-{k}/checkpoint-2560" if pattern == "sealed" else Path(pattern.format(k=k))) for k in B.OPTIMIZERS}
        score(named)


def T_RUNS():
    import distill_train as DT
    return DT.RUNS


if __name__ == "__main__":
    main()
