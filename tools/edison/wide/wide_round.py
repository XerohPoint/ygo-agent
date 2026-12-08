#!/usr/bin/env python3
"""The wider pilot's first round: labels on the widened networks, a `wide` and a `narrow` training, games. Development only.

docs/edison-wide-pilot.md is the design. Every step runs under the wide switch:

    nice -n 19 tools/edison/wide/run.py tools/edison/wide/wide_round.py STEP [--line L] [--workers N] [--replay-killed]

  pairs           the label pairs (seed 99070000) and the game pairs (seed 99071000): 17 registries of 21 lists, each three
                  added lists (each added list in one) and 18 drawn from the other 69; each of the three first in four
                  ordered pairs and second in four, partners from its registry's other 20, no pair twice. 408 ordered pairs.
                  Group B's pairs are the 420 ordered pairs of the 21 old lists, in distill's order
  labels --line L a layer's label games on the three widened start networks (n60<k>), laid out as distill3.label_jobs
                  with r = 9: layer 90 (line 0: the search plays one seat against the same network) and layer 95 (line 1:
                  two networks play, the search watches one seat). Seeds 99080000 and 99085000 onward, one a pair. Resumable;
                  --replay-killed plays a game killed by signal 9 again, once, as distill does
  rows --line L   replay the layer through the certified module and store its rows under the wide map (rows/), and the
                  same rows read through identity_v2 (rows-narrow/: every row r becomes v2[r], exact since v2[wide[id]] ==
                  v2[id] for every id). Each report.json records the identity map's sha
  train           distill4's kept-all recipe, one run a set and network, one at a time on the GPU: `wide` from the widened
                  start networks under the switch on rows/, `narrow` from the original kept-all networks with the switch off
                  on rows-narrow/. Both also train on the rows of rounds 3 to 8 exactly as kept-all did. Then each trained
                  `narrow` network is widened (widen.py) for play, and how far the added cards' rows moved is measured
  play            without search, on the pinned binary, both seats, network k against network k, twelve blocks
                  (99200000 + 10000 i, one seed a pair): A wide v narrow and C1 wide v start, C2 narrow v start on the game
                  pairs; B wide v start on the old 420. narrow and start play widened. First a check that widening the
                  trained narrow networks changes no game
  table           each group's score for its first side, 95% range from resampling list pairs, by network and by block,
                  void games; the doc's reading of A and B; the label layers' totals

EDISON_WIDE_SMOKE=N runs every step on N pairs (half from each of the first two registries), N old pairs and one block,
with seeds in 99970000 to 99999999, under <run>/smoke. The training is the real recipe on the smoke's own rows.
"""
import os

os.environ.setdefault("EDISON_CODE_LIST", "v2")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from pathlib import Path  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wide_common as W  # noqa: E402

for name in ("EDISON_DISTILL4_SMOKE", "EDISON_DISTILL4_BUILD", "EDISON_DISTILL3_SMOKE", "EDISON_DISTILL3_BUILD"):
    if name in os.environ:
        raise SystemExit(f"unset {name}: this reads the pilot's and the round-8 comparison's own rows")
sys.path[:0] = [str(W.ROOT / "tools/edison/distill"), str(W.ROOT / "tools/edison/search"), str(W.LEARNER)]
import distill4 as D4  # noqa: E402  (the kept-all recipe, and through it distill3, distill2_rows, distill)

L, R, D, B, SB, sc = D4.L, D4.R, D4.D, D4.B, D4.SB, D4.sc
SMOKE = int(os.environ.get("EDISON_WIDE_SMOKE", "0"))
RUN = Path(os.environ.get("EDISON_WIDE_ROUND_BUILD", "/home/mada/ygo-agent/build/edison-wide-2026-12-08/round-1")).resolve()
HOME = RUN / "smoke" if SMOKE else RUN
STARTS = Path("/home/mada/ygo-agent/build/edison-wide-2026-12-08/start")  # phase 1's widened kept-all networks
ROUND, FROM = 9, 8
LAYERS = {0: 90, 1: 95}
DRAW = {"labels": 99970000 if SMOKE else 99070000, "games": 99971000 if SMOKE else 99071000}
LABEL_SEED = {0: 99980000 if SMOKE else 99080000, 1: 99985000 if SMOKE else 99085000}
BLOCKS = (99990000,) if SMOKE else tuple(99200000 + 10000 * i for i in range(12))
GROUPS_OF_21, FOCUS, OTHERS, AS_FIRST, AS_SECOND = 17, 3, 18, 4, 4
START, WIDE, NARROW = "60", "61", "62"  # the networks' numbers in the binary's files: n<number><optimizer>
SETS = {"wide": WIDE, "narrow": NARROW}
# group: (first side, second side, which pairs)
PLAY = {"A-wide-narrow": (WIDE, NARROW, "games"), "B-wide-start": (WIDE, START, "old"),
        "C1-wide-start": (WIDE, START, "games"), "C2-narrow-start": (NARROW, START, "games")}
STRIP = ("search_cpu", "total_cpu")
LABEL_BINARY_SHA = "eefde9516151447bf615801fd09cd68580f95528205ae58ae4920f8ac0614f23"  # build/forward_model/edison_search_cand, distill4's labels
GAME_BINARY_SHA = "1ab4aac929da2269ef05ae5de4527296bdf9ef2a8f5ab9c11bb4b7bd3434127e"   # build/forward_model/edison_search, distill2 to 4's games


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def log(*what):
    print(time.strftime("%H:%M:%S"), *what, flush=True)


def write_once(path, value, what):
    """Write value as JSON, or check that the file holds exactly it: a run's files are never another run's."""
    path = Path(path)
    if path.exists():
        if json.loads(path.read_text()) != json.loads(json.dumps(value)):
            raise SystemExit(f"{path} holds another run's {what}. Use another directory")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=1) + "\n")
    return value


# ---------------------------------------------------------------- lists and pairs

def lists():
    """(the 21 old names, the 51 added names, every name), from the files, whatever side of the switch this is on."""
    old = sorted(json.loads((W.LEARNER / "identity_v2.json").read_text())["training_lists"])
    added = [l["name"] for l in json.loads(W.LISTS.read_text())["lists"]]
    if len(old) != 21 or len(added) != 51 or set(old) & set(added):
        raise SystemExit("expected 21 old and 51 added lists")
    return old, added, sorted(old + added)


def paths():
    """Name to .ydk path for all 72, the same on both sides of the switch."""
    sys.path.insert(0, str(W.LEARNER))
    import decks
    reg = {**decks.registry(), **{l["name"]: W.ROOT / l["ydk"] for l in json.loads(W.LISTS.read_text())["lists"]}}
    if len(reg) != 72:
        raise SystemExit("expected 72 lists")
    return reg


def draw(seed):
    """17 registries. In each, every one of its three added lists is first in four ordered pairs and second in four."""
    old, added, every = lists()
    rng = random.Random(seed)
    order = added[:]
    rng.shuffle(order)
    groups, seen = [], set()  # no ordered pair twice in the whole plan, across registries too
    for g in range(GROUPS_OF_21):
        focus = order[FOCUS * g:FOCUS * (g + 1)]
        members = focus + rng.sample(sorted(set(every) - set(focus)), OTHERS)
        pairs = []
        for a in focus:
            rest = sorted(m for m in members if m != a)
            for b in rng.sample([m for m in rest if (a, m) not in seen], AS_FIRST):
                seen.add((a, b))
                pairs.append([a, b, a])
            for b in rng.sample([m for m in rest if (m, a) not in seen], AS_SECOND):
                seen.add((b, a))
                pairs.append([b, a, a])
        groups.append({"lists": sorted(members), "focus": focus, "pairs": pairs})
    return {"seed": seed, "groups": groups}


def old_pairs():
    old, _, _ = lists()
    return [[a, b] for a in old for b in old if a != b]  # distill.training()'s order


def plan(kind):
    """[(global pair index, group, a, b)] of the labels or games, the smoke's selection if this is one, and the groups."""
    data = json.loads((HOME / f"pairs-{kind}.json").read_text())
    if data["seed"] != DRAW[kind]:
        raise SystemExit(f"pairs-{kind}.json was drawn by another seed")
    out, p = [], 0
    for g, group in enumerate(data["groups"]):
        for a, b, _ in group["pairs"]:
            out.append((p, g, a, b))
            p += 1
    if SMOKE:
        half = math.ceil(SMOKE / 2)
        out = [x for x in out if x[1] == 0][:half] + [x for x in out if x[1] == 1][:SMOKE - half]
    return out, data["groups"]


def plan_old():
    every = old_pairs()
    out = [(p, 0, a, b) for p, (a, b) in enumerate(every)]
    if SMOKE:
        out = out[::len(out) // SMOKE][:SMOKE]
    return out


def pairs_step():
    old, added, every = lists()
    for kind in ("labels", "games"):
        value = draw(DRAW[kind])
        write_once(HOME / f"pairs-{kind}.json", value, f"{kind} pairs")
        flat = [tuple(x[:2]) for g in value["groups"] for x in g["pairs"]]
        if len(flat) != len(set(flat)) or len(flat) != GROUPS_OF_21 * FOCUS * (AS_FIRST + AS_SECOND):
            raise SystemExit("a pair twice, or not 408 pairs")
        in_one = {}
        for g, group in enumerate(value["groups"]):
            if len(set(group["lists"])) != 21:
                raise SystemExit("a registry is not 21 lists")
            for a in group["focus"]:
                in_one.setdefault(a, []).append(g)
            for a, b, _ in group["pairs"]:
                if a not in group["lists"] or b not in group["lists"]:
                    raise SystemExit("a pair outside its registry")
        if sorted(in_one) != sorted(added) or any(len(v) != 1 for v in in_one.values()):
            raise SystemExit("an added list is not the focus of exactly one registry")
        focus_first = {a: sum(x[0] == a and x[2] == a for g in value["groups"] for x in g["pairs"]) for a in added}
        focus_second = {a: sum(x[1] == a and x[2] == a for g in value["groups"] for x in g["pairs"]) for a in added}
        if set(focus_first.values()) != {AS_FIRST} or set(focus_second.values()) != {AS_SECOND}:
            raise SystemExit("an added list is not first four times and second four times as a focus")
        first = {n: sum(a == n for a, _ in flat) for n in every}
        second = {n: sum(b == n for _, b in flat) for n in every}
        registries = {n: sum(n in g["lists"] for g in value["groups"]) for n in every}
        print(f"{kind}: seed {value['seed']}, {len(flat)} ordered pairs in {len(value['groups'])} registries of 21; every added list the focus of one "
              f"registry, first 4 and second 4 times as a focus")
        print("  appearances (first + second, registries) of each list:")
        for group_name, names in (("added", added), ("old", old)):
            shown = "  ".join(f"{n} {first[n]}+{second[n]} ({registries[n]})" for n in names)
            print(f"  {group_name}: {shown}")
        tally = lambda names: sorted({first[n] + second[n] for n in names})  # noqa: E731
        print(f"  pairs an added list is in: {tally(added)}; an old list: {tally(old)}; old lists in no pair: "
              f"{sorted(n for n in old if not first[n] + second[n])}")
    print(f"old: {len(old_pairs())} ordered pairs of the 21 old lists (group B)")


# ---------------------------------------------------------------- networks and the binary

def wide_id_row():
    import decks
    return hashlib.sha256(decks.load_identity()[1].astype("<f4").tobytes()).hexdigest()


def start_of(k):
    """Phase 1's widened kept-all network k: (stem, params sha), checked against its source."""
    here = STARTS / f"widened-{k}"
    summary = json.loads((here / "summary.json").read_text())
    source = json.loads((W.START / f"kept-all-{k}" / "summary.json").read_text())["kept_params_sha256"]
    if summary["source_params_sha256"] != source:
        raise SystemExit(f"{here} was not widened from the round-8 comparison's kept-all {k}")
    return here / "kept", summary["kept_params_sha256"]


def trained(name, k, widened=False):
    """(stem, params sha) of a finished training run, or its widened copy."""
    here = HOME / "train" / (f"{name}-{k}-widened" if widened else f"{name}-{k}")
    if not (here / "summary.json").exists():
        raise SystemExit(f"{here} is not trained yet")
    return here / "kept", json.loads((here / "summary.json").read_text())["kept_params_sha256"]


def sources(numbers):
    out = {}
    for k in B.OPTIMIZERS:
        for number in numbers:
            out[f"n{number}{k}"] = start_of(k) if number == START else trained("wide", k) if number == WIDE else trained("narrow", k, widened=True)
    return out


def export_all(here, nets):
    """Export {name: (stem, sha)} under the wide map to here. Returns the binary's net config."""
    from export_net import export
    W.require_wide()
    here.mkdir(parents=True, exist_ok=True)
    params, rows = {}, set()
    for name, (stem, net_sha) in nets.items():
        made = export(str(stem), here / f"gauntlet-{name[1:]}.ednet", net_sha)
        rows.add(made["id_row_sha256"])
        params[name] = made["params_sha256"]
    if rows != {wide_id_row()}:
        raise SystemExit("the networks do not all carry the wide map")
    return {"params": params, "net_dir": str(here), "id_row": rows.pop()}


def pin(binary, where):
    """One binary, scripts, database and code list for each kind of game in this run."""
    scripts = hashlib.sha256()
    for path in sorted((sc.SCRIPTS / "script").resolve().glob("*.lua")):
        scripts.update(path.name.encode() + b"\0" + path.read_bytes())
    mine = {"binary": sha(binary), "scripts": scripts.hexdigest(), "database": sha(W.ROOT / "assets/locale/en/cards.cdb"),
            "codes": sha(W.LEARNER / "codes_v2.txt"), "identity": sha(W.IDENTITY_WIDE)}
    want = LABEL_BINARY_SHA if Path(binary).name == "edison_search_cand" else GAME_BINARY_SHA
    if mine["binary"] != want:
        raise SystemExit(f"{binary} is not the pinned binary")
    record = HOME / f"pin-{Path(binary).name}.json"
    if not record.exists():
        write_once(record, mine, "pin")
    if json.loads(record.read_text()) != mine:
        raise SystemExit(f"{where}: not the binary, scripts, database, code list or map this run began with")


def run_groups(tasks, workers, slots):
    """Each task {"registry": [names], "lines": [...], "out": dir, "binary": path, "config": {...}, "side": "wide"|"narrow"} in a
    child process of its own (search_common's settings are a process's), up to `slots` at once, workers shared out."""
    from concurrent.futures import ThreadPoolExecutor
    reg = paths()
    slots = max(1, min(slots, len(tasks)))
    each = max(1, workers // slots)

    def one(task):
        out = Path(task["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        registry = out.with_suffix(".registry.txt")
        text = "".join(f"{n} {Path(reg[n]).resolve()}\n" for n in sorted(task["registry"]))
        if len(task["registry"]) != 21:
            raise SystemExit("a registry is not 21 lists")
        if registry.exists() and registry.read_text() != text:
            raise SystemExit(f"{registry} holds another registry")
        registry.write_text(text)
        spec = out.with_suffix(".spec.json")
        spec.write_text(json.dumps({**task, "registry": str(registry), "workers": each}) + "\n")
        done = subprocess.run([W.CPU_PYTHON, str(Path(__file__).resolve()), "_play", str(spec)], env=W.env(wide=task["side"] == "wide"),
                              capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f"{out}: {done.stderr[-1500:]}")
        return json.loads(done.stdout.strip().splitlines()[-1])

    with ThreadPoolExecutor(slots) as pool:
        return list(pool.map(one, tasks))


def child_play(spec_path):
    """In a child: one registry's games."""
    task = json.loads(Path(spec_path).read_text())
    W.require_wide() if task["side"] == "wide" else W.require_narrow()
    cfg = task["config"]
    sc.use_code_list_v2(cfg["params"], Path(cfg["net_dir"]), cfg["id_row"])
    sc.REGISTRY = Path(task["registry"])
    games = sc.play(task["lines"], Path(task["out"]), task["workers"], binary=Path(task["binary"]))
    print(json.dumps({"out": task["out"], "games": len(games), "void": sum(g.get("status") != "OK" for g in games.values())}))


def load_games(dirs):
    games = {}
    for here in dirs:
        games.update(sc.load(here))
    return games


# ---------------------------------------------------------------- labels and rows

def label_jobs(line):
    """distill3.label_jobs' layout with r = 9, on the global pair index p. Returns {group: [job, ...]}."""
    layer = LAYERS[line]
    budget, depth, candidates, z = D.SETTING
    nets = [f"n{START}{k}" for k in B.OPTIMIZERS]
    pairs, _ = plan("labels")
    out = {}
    for p, g, a, b in pairs:
        net, opponent = (nets[(p + ROUND) % 3],) * 2 if line == 0 else (nets[(p + ROUND + 1) % 3], nets[(p + ROUND) % 3])
        for seat in (0, 1):
            out.setdefault(g, []).append([f"M{layer:02d}_{p:03d}_{seat}", a, b, LABEL_SEED[line] + p, seat, net, budget, depth, candidates, z, 1,
                                          20000000 + 1000000 * layer + 2 * p + seat, line, opponent])
    return out


def labels_step(line, workers, again):
    W.require_wide()
    layer = LAYERS[line]
    cfg = export_all(HOME / "native" / "labels", sources([START]))
    pin(R.BINARY, "labels")
    _, groups = plan("labels")
    tasks = []
    for g, jobs in label_jobs(line).items():
        here = HOME / "labels" / f"layer-{layer:02d}" / f"group-{g:02d}"
        if again and here.exists():
            D.replay_killed(here)
        tasks.append({"registry": groups[g]["lists"], "lines": [sc.job_line(*j) for j in jobs], "out": str(here), "binary": str(R.BINARY),
                      "config": cfg, "side": "wide"})
    told = run_groups(tasks, workers, slots=3)
    games = load_games(Path(t["out"]) for t in tasks)
    print(json.dumps({**L.totals(layer, games), "groups": len(told)}), flush=True)


def layer_jobs(line):
    """Every job of a layer in one list, ordered by pair: a game's index in it is the rows' game number."""
    return [j for _, jobs in sorted(label_jobs(line).items()) for j in jobs]


def collector_init():
    """distill.start_collector, on all 72 lists: the certified module, from the scripts' directory."""
    W.require_wide()
    sys.path[:0] = [str(W.ROOT), str(W.ROOT / "ygoenv")]
    os.chdir(sc.SCRIPTS)
    import ygoenv
    from ygoenv.ygopro import init_module, ygopro_ygoenv
    if SB.sha(ygopro_ygoenv.__file__) != B.NATIVE_SHA:
        raise SystemExit("the native module is not the certified one")
    import decks
    init_module(str(decks.DB), str(decks.CODES), {k: str(v) for k, v in decks.registry().items()})
    D.ENV = ygoenv


def rows_step(line, workers):
    from concurrent.futures import ProcessPoolExecutor
    decks = W.require_wide()
    layer = LAYERS[line]
    jobs = layer_jobs(line)
    source = HOME / "labels" / f"layer-{layer:02d}"
    pins = json.loads((HOME / f"pin-{R.BINARY.name}.json").read_text())
    games = {}
    for here in sorted(source.glob("group-*")):
        if not here.is_dir():
            continue
        built = json.loads(here.with_suffix(".inputs").read_text())
        if {k: built[k] for k in ("binary", "scripts", "database")} != {k: pins[k] for k in ("binary", "scripts", "database")}:
            raise SystemExit(f"{here} was played on other inputs than this run's")
        games.update(sc.load(here))
    wrong = [j[0] for j in jobs if games.get(j[0], {}).get("job") != D.as_recorded(j)]
    if wrong:
        raise SystemExit(f"{len(wrong)} games of this layer are missing or another job's, such as {wrong[0]}")
    here = HOME / "rows" / f"layer-{layer:02d}"
    here.mkdir(parents=True, exist_ok=True)
    for old in list(here.glob("part-*")) + [here / "report.json"]:
        old.unlink(missing_ok=True)
    items = [(i, j, games[j[0]]) for i, j in enumerate(jobs)]
    tasks = [(str(here), n, items[at:at + D.CHUNK]) for n, at in enumerate(range(0, len(items), D.CHUNK))]
    with ProcessPoolExecutor(workers, initializer=collector_init) as pool:
        parts = list(pool.map(R.layer_part, tasks))
    dropped = [d for p in parts for d in p["dropped"]]
    if len(dropped) > D.DROP_LIMIT * len(jobs) and not SMOKE:
        raise SystemExit(f"too many games dropped: {len(dropped)}, such as {dropped[:3]}")
    identity_sha, wide = decks.load_identity()
    report = {"layer": layer, "games": len(jobs), "rows": sum(p["rows"] for p in parts), "dropped": dropped,
              "parts": {p["part"]: p["sha256"] for p in parts if p["sha256"]}, "identity_sha256": identity_sha, "identity": "wide"}
    (here / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({**report, "dropped": len(dropped), "parts": len(report["parts"])}), flush=True)
    narrow_rows(layer, here, report)


def narrow_rows(layer, wide_dir, wide_report):
    """The same rows as the narrow networks read them: every stored row r becomes v2[r]."""
    import decks
    _, v2 = decks.load_identity(decks.IDENTITY_V2)
    _, wide = decks.load_identity()
    if not np.array_equal(v2[wide], v2):
        raise SystemExit("a wide row does not read as its ids' v2 row")
    here = HOME / "rows-narrow" / f"layer-{layer:02d}"
    here.mkdir(parents=True, exist_ok=True)
    for old in list(here.glob("part-*")) + [here / "report.json"]:
        old.unlink(missing_ok=True)
    allowed = np.unique(v2)
    parts, changed = {}, 0
    for name in sorted(wide_report["parts"]):
        if sha(wide_dir / name) != wide_report["parts"][name]:
            raise SystemExit(f"{wide_dir / name} is not the file its report lists")
        with np.load(wide_dir / name) as data:
            out = {key: data[key] for key in data.files}
        for key, col in (("cards", 0), ("actions", 1), ("hist", 1)):
            table = out[key]
            ids = (table[..., col].astype(np.int32) << 8) + table[..., col + 1]
            new = v2[ids]
            changed += int((new != ids).sum())
            if not np.isin(new, allowed).all():
                raise SystemExit("a converted row is not one identity_v2 reads")
            table[..., col], table[..., col + 1] = new >> 8, new & 255
        scratch = here / (name + ".tmp")
        with scratch.open("wb") as handle:
            np.savez(handle, **out)
        scratch.replace(here / name)
        parts[name] = sha(here / name)
    report = {**{k: wide_report[k] for k in ("layer", "games", "rows", "dropped")}, "parts": parts, "identity_sha256": W.IDENTITY_V2_SHA,
              "identity": "v2", "converted_from_report_sha256": sha(wide_dir / "report.json"), "identities_changed": changed}
    (here / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({"narrow_rows": layer, "rows": report["rows"], "identities_changed": changed}), flush=True)


# ---------------------------------------------------------------- training

def kept_rows(k):
    """The kept-all recipe's rows of rounds 3 to 8, latest first, each with the report sha kept-all trained on."""
    summary = json.loads((W.START / f"kept-all-{k}" / "summary.json").read_text())
    texts = [summary["settings"]["own"], *summary["settings"]["kept"]]  # round 8, then 7 to 3
    for text in texts:
        where, _, layers = text.rsplit(":", 2)
        for layer in layers.split(","):
            report = Path(where) / f"layer-{int(layer):02d}" / "report.json"
            if sha(report) != summary["rows"][f"{where}:{layer}"]:
                raise SystemExit(f"{report} is not the rows kept-all {k} trained on")
    return texts


def command(name, k):
    layers = f"{LAYERS[0]},{LAYERS[1]}"
    rows = HOME / ("rows" if name == "wide" else "rows-narrow")
    start = start_of(k)[0] if name == "wide" else W.START / f"kept-all-{k}" / "kept"
    if L.SETTINGS[:2] != ("--target", "lead"):
        raise SystemExit("the pilot's settings are not the lead target's")
    out = [D.GPU_PYTHON, str(D4.HERE / "distill4_train.py"), "--net", str(k), "--start", str(start), "--own", f"{rows}:{START}{k}:{layers}", "--value", "own",
           *L.SETTINGS[2:], "--epochs", "4", "--seed", "0"]
    for text in kept_rows(k):
        out += ["--kept", text]
    for layer in (80, 85):  # round 8's rows, by line: measured as kept-all measured round 7's
        out += ["--probe", f"{D4.HOME / 'rows'}:44{k}:{layer}"]
    return out + ["--output", str(HOME / "train" / f"{name}-{k}")]


def check_rows_identity(name):
    want = sha(W.IDENTITY_WIDE) if name == "wide" else W.IDENTITY_V2_SHA
    for layer in LAYERS.values():
        report = HOME / ("rows" if name == "wide" else "rows-narrow") / f"layer-{layer:02d}" / "report.json"
        if not report.exists():
            raise SystemExit(f"{report} is not written yet")
        if json.loads(report.read_text()).get("identity_sha256") != want:
            raise SystemExit(f"{report} was not stored under the map the {name} set reads")


def train_step():
    W.require_wide()
    for name in SETS:
        check_rows_identity(name)
        for k in B.OPTIMIZERS:
            out, asked = HOME / "train" / f"{name}-{k}", HOME / "train" / f"{name}-{k}.command.json"
            want = command(name, k)
            if (out / "summary.json").exists():
                if json.loads(asked.read_text()) != want:
                    raise SystemExit(f"{out} was trained by another command")
                continue
            if out.exists():
                shutil.rmtree(out)  # an unfinished run
            out.parent.mkdir(parents=True, exist_ok=True)
            asked.write_text(json.dumps(want) + "\n")
            env = {key: v for key, v in W.env(wide=name == "wide").items() if key != "JAX_PLATFORMS"}
            log("training", name, k)
            with (HOME / "train" / f"{name}-{k}.log").open("w") as handle:
                subprocess.run(want, check=True, stdout=handle, stderr=subprocess.STDOUT, env=env)
            history = json.loads((out / "summary.json").read_text())["history"]
            last = history[-1]["train"]
            shown = {key: last[key] for key in ("rows", "leaves_the_sealed_choice", "mean_lead_a_decision", "divergence_from_the_target")}
            print(name, k, history[-1]["updates"], json.dumps(shown), flush=True)
    for k in B.OPTIMIZERS:
        stem, net_sha = trained("narrow", k)
        target = HOME / "train" / f"narrow-{k}-widened"
        if not (target / "summary.json").exists() or json.loads((target / "summary.json").read_text())["source_params_sha256"] != net_sha:
            done = subprocess.run([W.CPU_PYTHON, str(HERE / "widen.py"), str(stem), str(target / "kept"), "--expect-sha", net_sha],
                                  env=W.env(wide=True), capture_output=True, text=True, check=True)
            made = json.loads(done.stdout)
            (target / "summary.json").write_text(json.dumps({"net": int(k), "source": str(stem), "source_params_sha256": net_sha, "kept_params_sha256": made["params_sha256"],
                                                             "identity_sha256": made["identity_sha256"], "widened_rows": made["rows_set"]}, indent=1) + "\n")
    told = moved()
    print(json.dumps(told, indent=1), flush=True)
    if any(not told[k]["moved_in_wide"] or told[k]["moved_but_not_seen"] for k in B.OPTIMIZERS):
        raise SystemExit("an added card's row did not move in `wide`, or one moved that no row reads")


def moved():
    """How the added cards' rows moved in training: in `wide` from the unknown row they started as, against the rows seen in its own
    rows; and `wide` against `narrow` widened. A row no training row reads gets no gradient, so it must stay where it was."""
    import flax
    import decks
    _, v2 = decks.load_identity(decks.IDENTITY_V2)
    _, wide = decks.load_identity()
    new_rows = np.unique(wide[wide != v2])
    seen = {k: set() for k in B.OPTIMIZERS}  # the added cards' rows each network's own new rows read
    for layer in LAYERS.values():
        for part in sorted((HOME / "rows" / f"layer-{layer:02d}").glob("part-*.npz")):
            with np.load(part) as data:
                for k in B.OPTIMIZERS:
                    mine = data["net"] == int(f"{START}{k}")
                    flat = np.repeat(mine, data["sizes"])
                    for ids in ((data["cards"][mine][..., 0].astype(np.int32) << 8) + data["cards"][mine][..., 1],
                                (data["actions"][flat][:, 1].astype(np.int32) << 8) + data["actions"][flat][:, 2],
                                (data["hist"][mine][..., 1].astype(np.int32) << 8) + data["hist"][mine][..., 2]):
                        seen[k] |= set(np.intersect1d(np.unique(ids), new_rows).tolist())
    table = lambda stem: np.asarray(flax.serialization.msgpack_restore(Path(stem).with_suffix(".msgpack").read_bytes())["card_id"])  # noqa: E731
    out = {"newly_known_rows": len(new_rows)}
    for k in B.OPTIMIZERS:
        start, after = table(start_of(k)[0]), table(trained("wide", k)[0])
        narrow = table(trained("narrow", k, widened=True)[0])
        moved_rows = {int(r) for r in new_rows if not np.array_equal(start[r], after[r])}
        apart = [int(r) for r in new_rows if not np.array_equal(after[r], narrow[r])]
        first = [json.loads((HOME / "train" / f"{name}-{k}" / "summary.json").read_text())["history"][0] for name in SETS]
        out[k] = {"seen_in_its_new_rows": len(seen[k]), "moved_in_wide": len(moved_rows), "moved_but_not_seen": sorted(moved_rows - seen[k]),
                  "seen_but_not_moved": sorted(seen[k] - moved_rows), "wide_apart_from_narrow": len(apart),
                  "mean_distance_wide_to_narrow": round(float(np.abs(after[new_rows] - narrow[new_rows]).mean()), 6),
                  "narrow_unknown_row_moved": bool(not np.array_equal(table(W.START / f"kept-all-{k}" / "kept")[-1], narrow[-1])),
                  "wide_and_narrow_measured_alike_before_training": first[0] == first[1]}
    (HOME / "train" / "moved.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


# ---------------------------------------------------------------- games

def eval_jobs():
    """{group: [(registry index or "old", job, meta)]}."""
    games, groups = plan("games")
    out = {}
    for group, (side, against, kind) in PLAY.items():
        pairs = games if kind == "games" else plan_old()
        jobs = []
        for block, seed in enumerate(BLOCKS):
            for p, g, a, b in pairs:
                for k in B.OPTIMIZERS:
                    for seat in (0, 1):
                        mine, other = f"n{side}{k}", f"n{against}{k}"
                        net, opponent = (mine, other) if seat == 0 else (other, mine)  # without search the binary gives seat 0 to net
                        jobs.append((g if kind == "games" else "old", [f"{group}_{block}_{k}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                                     {"pair": p, "k": k, "seat": seat, "block": block}))
        out[group] = jobs
    return out, groups


def group_dirs(group):
    jobs, _ = eval_jobs()
    return sorted({HOME / "eval" / group / (f"reg-{g:02d}" if g != "old" else "old") for g, _, _ in jobs[group]})


def widening_check(workers):
    """The trained narrow networks under the narrow switch against themselves, and their widened copies under the wide switch:
    the same games, move for move."""
    from export_net import export
    games, groups = plan("games")
    first = [x for x in games if x[1] == games[0][1]][:8 if SMOKE else 24]
    jobs = [[f"W_{k}_{p:03d}_{order}", *((a, b) if order == 0 else (b, a)), BLOCKS[0] + 5000 + p, -1, f"n{NARROW}{k}", 0, 0, 0, 0.0, 1, 0, 0, f"n{NARROW}{k}"]
            for p, _, a, b in first for k in B.OPTIMIZERS for order in (0, 1)]  # the same network in both seats, both orders of the lists
    lines = [sc.job_line(*j) for j in jobs]
    # Narrow: exported in a child with the switch off.
    narrow_dir = HOME / "native" / "check-narrow"
    spec = {k: [str(trained("narrow", k)[0]), trained("narrow", k)[1]] for k in B.OPTIMIZERS}
    done = subprocess.run([W.CPU_PYTHON, str(Path(__file__).resolve()), "_export_narrow", str(narrow_dir), json.dumps(spec)], env=W.env(wide=False),
                          capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(done.stderr[-1500:])
    narrow_cfg = json.loads(done.stdout.strip().splitlines()[-1])
    wide_cfg = export_all(HOME / "native" / "check-wide", {f"n{NARROW}{k}": trained("narrow", k, widened=True) for k in B.OPTIMIZERS})
    if narrow_cfg["id_row"] == wide_cfg["id_row"]:
        raise SystemExit("the two exports carry the same map")
    reg = groups[games[0][1]]["lists"]
    tasks = [{"registry": reg, "lines": lines, "out": str(HOME / "check" / side), "binary": str(sc.BIN), "config": cfg, "side": side}
             for side, cfg in (("narrow", narrow_cfg), ("wide", wide_cfg))]
    run_groups(tasks, workers, slots=2)
    a, b = sc.load(HOME / "check" / "narrow"), sc.load(HOME / "check" / "wide")
    strip = lambda g: {k: v for k, v in g.items() if k not in STRIP}  # noqa: E731
    same = sum(j[0] in a and j[0] in b and strip(a[j[0]]) == strip(b[j[0]]) for j in jobs)
    report = {"games": len(jobs), "identical": same, "void": sum(a[j[0]].get("status") != "OK" for j in jobs if j[0] in a)}
    write_once(HOME / "check" / "report.json", report, "widening check")
    print(json.dumps({"widening_check": report}), flush=True)
    if same != len(jobs):
        raise SystemExit("widening a trained narrow network changed a game")


def child_export_narrow(here, spec):
    W.require_narrow()
    from export_net import export
    import decks
    here = Path(here)
    here.mkdir(parents=True, exist_ok=True)
    params, rows = {}, set()
    for k, (stem, net_sha) in json.loads(spec).items():
        made = export(stem, here / f"gauntlet-{NARROW}{k}.ednet", net_sha)
        params[f"n{NARROW}{k}"] = made["params_sha256"]
        rows.add(made["id_row_sha256"])
    if len(rows) != 1 or decks.load_identity()[0] != W.IDENTITY_V2_SHA:
        raise SystemExit("not the v2 map")
    print(json.dumps({"params": params, "net_dir": str(here), "id_row": rows.pop()}))


def play_step(workers, again):
    W.require_wide()
    widening_check(workers)
    cfg = export_all(HOME / "native" / "games", sources([START, WIDE, NARROW]))
    pin(sc.BIN, "games")
    jobs, groups = eval_jobs()
    old, _, _ = lists()
    for group in PLAY:
        tasks = []
        for g in sorted({g for g, _, _ in jobs[group]}, key=str):
            here = HOME / "eval" / group / (f"reg-{g:02d}" if g != "old" else "old")
            if again and here.exists():
                D.replay_killed(here)
            tasks.append({"registry": groups[g]["lists"] if g != "old" else old, "lines": [sc.job_line(*j) for gg, j, _ in jobs[group] if gg == g],
                          "out": str(here), "binary": str(sc.BIN), "config": cfg, "side": "wide"})
        told = run_groups(tasks, workers, slots=3)
        print(json.dumps({"group": group, "games": sum(t["games"] for t in told), "void": sum(t["void"] for t in told)}), flush=True)
    table_step()


def table_step():
    import search_study as study
    W.require_wide()
    jobs, _ = eval_jobs()
    got, report = {}, {"groups": {}}
    for group in PLAY:
        games = load_games(group_dirs(group))
        for here in group_dirs(group):
            nets = json.loads(here.with_suffix(".inputs").read_text())["nets"]
            for name, file_sha in nets.items():
                if file_sha != sha(HOME / "native" / "games" / f"gauntlet-{name[1:]}.ednet"):
                    raise SystemExit(f"{here} was played with other network files than the ones exported now")
        wrong = [j[0] for _, j, _ in jobs[group] if games.get(j[0], {}).get("job") != D.as_recorded(j)]
        if wrong:
            raise SystemExit(f"{group}: {len(wrong)} games are missing or another job's, such as {wrong[0]}")
        got[group] = {(m["block"], m["k"], m["pair"], m["seat"]): study.score(games[j[0]], m["seat"]) for _, j, m in jobs[group] if games[j[0]].get("status") == "OK"}
        report["groups"][group] = {"games": len(jobs[group]), "void": len(jobs[group]) - len(got[group]),
                                   "replayed_after_a_killed_worker": sum(len(D.replayed(here)) for here in group_dirs(group))}
    raws, count = {}, [0]

    def line(name, values):
        rng = np.random.default_rng([BLOCKS[0], count[0]])
        count[0] += 1
        shown, raws[name] = L.summary(values, rng)
        entry = report["groups"].setdefault(name, {})
        entry.update(all=shown, by_network={k: L.summary(values, rng, lambda key, k=k: key[1] == k)[0]["score"] for k in B.OPTIMIZERS},
                     by_block=[L.summary(values, rng, lambda key, b=b: key[0] == b)[0]["score"] for b in range(len(BLOCKS))])
        show = lambda x: "none" if x is None else f"{100 * x:.1f}"  # noqa: E731
        void = f"   void {entry['void']} of {entry['games']}" if "void" in entry else ""
        print(f"{name:<34} {100 * shown['score']:6.2f} ({100 * shown['range'][0]:.2f} to {100 * shown['range'][1]:.2f})  games {shown['games']}"
              f"   by network {' '.join(show(x) for x in entry['by_network'].values())}   by block {' '.join(show(x) for x in entry['by_block'])}{void}", flush=True)

    for group, values in got.items():
        line(group, values)
    print("beside them, game by game:")
    line("C1 less C2 (wide less narrow, against start)", D4.P.less(got["C1-wide-start"], got["C2-narrow-start"]))
    _, a_low, a_high = raws["A-wide-narrow"]
    _, _, b_high = raws["B-wide-start"]
    report["reading"] = {"A": "knowing the cards helps" if a_low > 0.5 else "it does not" if a_high < 0.5 else "not shown",
                         "B": "the old lists are harmed" if b_high < 0.5 else "the old lists are not harmed"}
    print("reading (docs/edison-wide-pilot.md):", json.dumps(report["reading"]))
    report["labels"] = {}
    for line_, layer in LAYERS.items():
        here = HOME / "labels" / f"layer-{layer:02d}"
        if here.exists():
            report["labels"][layer] = L.totals(layer, load_games(sorted(p for p in here.glob("group-*") if p.is_dir())))
            print("labels", json.dumps(report["labels"][layer]), flush=True)
    moved_path = HOME / "train" / "moved.json"
    if moved_path.exists():
        report["moved"] = json.loads(moved_path.read_text())
    (HOME / "scores.json").write_text(json.dumps(report, indent=1) + "\n")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "_play":
        return child_play(sys.argv[2])
    if len(sys.argv) > 1 and sys.argv[1] == "_export_narrow":
        return child_export_narrow(sys.argv[2], sys.argv[3])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("pairs", "labels", "rows", "train", "play", "table"))
    parser.add_argument("--line", type=int, choices=(0, 1), default=0)
    parser.add_argument("--replay-killed", action="store_true", help="labels, play: a game whose worker was killed by signal 9 is played again, once, and listed")
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    W.require_wide()
    if args.workers > 15:
        parser.error("at most 15 workers")
    HOME.mkdir(parents=True, exist_ok=True)
    if args.step == "pairs":
        pairs_step()
    elif args.step == "labels":
        labels_step(args.line, args.workers, args.replay_killed)
    elif args.step == "rows":
        rows_step(args.line, args.workers)
    elif args.step == "train":
        train_step()
    elif args.step == "play":
        play_step(args.workers, args.replay_killed)
    else:
        table_step()


if __name__ == "__main__":
    main()
