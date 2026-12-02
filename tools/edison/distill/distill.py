#!/usr/bin/env python3
"""Search distillation pilot: does a network trained on what search chose play better without search?

M2's search, at its frozen setting, beats the network it searches with by 30 points. This pilot asks whether that
gain can be put back into the network: play search games, train the network to choose what search chose, and see
whether the retrained network, without search, beats the one it started from. docs/edison-distill.md has the plan.

  labels     play one layer of search games on the 21 training lists (resumable)
  collect    replay a layer's games through the certified module and store what the searching network read at each
             searched decision, with what search chose. A game whose replay differs from its record is dropped and counted
  train      fine-tune the three networks on each arm's target, with the GPU environment (distill_train.py)
  play       the evaluation games of a block: dev, or final once the rule in docs/edison-distill.md is committed
  analyze    the block's report
  direction  check that the head-to-head evaluation scores a barely trained network as worse, in both seats

--smoke runs labels, collect and train at a small size under their own directory; the smoke block does so for play
and analyze.

Seeds: labels 93000000 + 1000 * layer, evaluation dev 93200000, evaluation final 93500000, smoke 93900000 to 93919999.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"  # before decks is imported, here or by a module below

import argparse  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/search"), str(ROOT / "tools/edison/learner")]
import stage_b as B  # noqa: E402  (the sealed Stage B networks)
import stage_b_search as SB  # noqa: E402  (their native export, and the search binary)
import search_common as sc  # noqa: E402
import decks as deck_registry  # noqa: E402
import distill_train as DT  # noqa: E402  (its settings; nothing in it runs at import)

OUT = Path(os.environ.get("EDISON_DISTILL_BUILD", "/home/mada/ygo-agent/build/edison-distill-2026-12-01")).resolve()
SETTING = (64, 48, 4, 1.0)  # rollouts, depth, candidates, margin: M2's frozen setting
LABEL_SEED, LAYER_SEEDS, SMOKE_SEED = 93000000, 1000, 93900000
NETS = tuple(f"n{k}" for k in B.OPTIMIZERS)
TRAIN_LAYERS, VALID_LAYERS = "0-8", "9"
SMOKE_LAYERS = ("0", "3")  # trained on and held out in a smoke run. Layer 3's opponents are another network
# An arm is a training target. Its networks are named n<digit><optimizer> in the native binary's files.
ARMS = {"search": "9",   # what search played
        "control": "8"}  # what the network itself would have played: the same rows, updates and settings, with no search in the target
EVAL_SEED = {"dev": 93200000, "final": 93500000, "smoke": 93910000}
GPU_PYTHON = "/home/mada/ygo-agent/.venv-gpu/bin/python"
REPORTS = ROOT / "tests/edison/reports/distill-2026-12-01"
RESAMPLES = 10000
GO_BAR, VOID_LIMIT, DROP_LIMIT = 0.55, 0.01, 0.01
RULE_FILES = ("docs/edison-distill.md", "tools/edison/distill/distill.py", "tools/edison/distill/distill_train.py",
              "tools/edison/search/search_common.py", "tools/edison/search/search_study.py", "tools/edison/search/export_net.py")
PINNED = ("binary", "scripts", "database", "lists", "codes", "code_list")  # of search_common.inputs: what every game of the pilot must share


def training():
    names = sorted(deck_registry.registry())
    if len(names) != 21:
        raise SystemExit("expected the 21 training lists")
    return names


def home(smoke):
    return OUT / "smoke" if smoke else OUT


def label_jobs(layer, smoke=False):
    """One layer: every ordered pair of different training lists, the search in each seat. 840 games.

    The searching network rotates by pair and layer, so each network searches a third of every layer and meets
    every pair over three layers. Its opponent plays without search: the same network in layers 0 to 2, the next
    one in layers 3 to 5, the third in layers 6 to 8, and so on round."""
    names = training()
    pairs = [(a, b) for a in names for b in names if a != b]
    if len(pairs) > LAYER_SEEDS:
        raise SystemExit("a layer has more pairs than seeds")
    budget, depth, candidates, z = SETTING
    base = (SMOKE_SEED if smoke else LABEL_SEED) + LAYER_SEEDS * layer
    jobs = []
    for p, (a, b) in enumerate(pairs):
        net = NETS[(p + layer) % 3]
        opponent = NETS[(p + layer + layer // 3) % 3]
        for seat in (0, 1):
            jobs.append([f"L{layer:02d}_{p:03d}_{seat}", a, b, base + p, seat, net, budget, depth, candidates, z, 1, 1000000 * (layer + 1) + 2 * p + seat, 0, opponent])
    return jobs[::107] if smoke else jobs  # smoke: 8 games, an odd stride so that seats and networks vary


def as_recorded(job):
    """A job as a game file records it."""
    return sc.job_line(*job).rstrip("\n").replace("\t", " ")


def pinned(built, where):
    """Every game of the pilot is played by one binary on one set of card scripts, database, lists and code list, with
    the sealed networks' files as exported. The first call writes them down; a later one must find them unchanged."""
    pin_path = OUT / "pin.json"
    mine = {**{key: built.get(key) for key in PINNED}, "nets": {name: built["nets"].get(name) for name in NETS}}
    if not pin_path.exists():
        pin_path.write_text(json.dumps(mine, indent=1) + "\n")
    pin = json.loads(pin_path.read_text())
    if mine != pin:
        raise SystemExit(f"{where}: not the binary, scripts, database, lists, code list or sealed networks this pilot began with")


def configure():
    """search_common on the sealed networks and the training lists."""
    info = SB.configure()
    OUT.mkdir(parents=True, exist_ok=True)
    decks = deck_registry.registry()
    sc.REGISTRY = OUT / "registry.txt"
    text = "".join(f"{k} {Path(decks[k]).resolve()}\n" for k in training())
    if not sc.REGISTRY.exists() or sc.REGISTRY.read_text() != text:
        sc.REGISTRY.write_text(text)
    return info


def replay_killed(here):
    """A worker killed by signal 9 leaves a void file that a resume would keep: the owner stopping a run to use the
    machine, or the binary's one-hour limit when the machine is loaded. The game is a function of its job, so it is
    played again on the same seed, once, and listed beside its games. Void a second time, or void for any other
    reason, it stands."""
    log = here.parent / f"{here.name}.killed.jsonl"
    before = {json.loads(line)["id"] for line in log.read_text().splitlines()} if log.exists() else set()
    for path in sorted(here.glob("*.json")):
        game = json.loads(path.read_text())
        if game.get("status") == "VOID" and game.get("reason") == "worker ended with status 9" and game["id"] not in before:
            with log.open("a") as out:
                out.write(json.dumps({"id": game["id"], "reason": game["reason"]}) + "\n")
            path.unlink()


def replayed(here):
    log = here.parent / f"{here.name}.killed.jsonl"
    return [json.loads(line)["id"] for line in log.read_text().splitlines()] if log.exists() else []


def labels(layer, workers, smoke, again=False):
    configure()
    pinned(sc.inputs(sc.BIN, sc.SCRIPTS), "labels")
    jobs = label_jobs(layer, smoke)
    if again:
        replay_killed(home(smoke) / "labels" / f"layer-{layer:02d}")
    games = sc.play([sc.job_line(*j) for j in jobs], home(smoke) / "labels" / f"layer-{layer:02d}", workers)
    ok = [g for g in games.values() if g.get("status") == "OK"]
    print(json.dumps({"layer": layer, "games": len(games), "void": len(games) - len(ok), "search_wins": sum(g["winner"] == g["search_seat"] for g in ok),
                      "searched": sum(g["searched"] for g in ok), "departed": sum(g["departed"] for g in ok), "fell_back": sum(g["fell_back"] for g in ok),
                      "cpu_seconds_a_game": round(sum(g["total_cpu"] for g in ok) / max(1, len(ok)), 1)}))


# ---------------------------------------------------------------- from games to training rows

LOG = ("decision", "count", "compared", "greedy", "chosen", "value", "base", "best", "gain", "gain_error", "key")
ROW_KEYS = ("n_rows", "actions", "sizes", "hist", "decision", "global", "chosen", "greedy", "compared", "value", "base", "best", "gain", "gain_error",
            "game", "seat", "outcome", "net", "opponent")
CHUNK = 40  # games a part file


class Differs(Exception):
    """A replay that is not the recorded game."""


def start_collector():
    """In each collecting process: the certified module on the training lists, from the directory its card scripts are read from."""
    global ENV
    sys.path[:0] = [str(ROOT), str(ROOT / "ygoenv")]
    os.chdir(sc.SCRIPTS)
    import ygoenv
    from ygoenv.ygopro import init_module, ygopro_ygoenv
    if SB.sha(ygopro_ygoenv.__file__) != B.NATIVE_SHA:
        raise SystemExit("the native module is not the certified one")
    decks = deck_registry.registry()
    init_module(str(deck_registry.DB), str(deck_registry.CODES), {k: str(decks[k]) for k in training()})
    ENV = ygoenv


def replay(job, game):
    """One search game again through the certified module on its recorded moves. Returns the searched decisions as the
    network reads them. Every observation's bytes, the seat and the option count at every step, the winner and the length
    must equal the record."""
    import zlib
    import numpy as np
    from actor import MAX_OPTIONS, MAX_STEPS
    from dump_format import RECORD
    from obs import OBS_KEYS, audit, normalize_history_turn, pack, remap_ids
    row_of = deck_registry.load_identity()[1]
    n_codes = len(deck_registry.card_metadata())
    moves, seats, counts = game["moves"], game["seats"], game["counts"]
    log = {int(row[0]): dict(zip(LOG, row)) for row in game["log"]}
    env = ENV.make("YGOPro-v1", env_type="gymnasium", num_envs=1, num_threads=1, seed=job[3], deck1=job[1], deck2=job[2], play_mode="self", player=-1,
                   async_reset=False, greedy_reward=False, oppo_info=False, max_options=MAX_OPTIONS, max_steps=MAX_STEPS, max_episode_steps=MAX_STEPS, timeout=10, verbose=False)
    obs, info = env.reset()
    crc, step, rows = 0, 0, []
    while True:
        raw = {key: obs[key] for key in OBS_KEYS}
        count, seat = int(info["num_options"][0]), int(info["to_play"][0])
        audit(raw, np.asarray(info["num_options"]), np.asarray(info["legal_options"]), np.asarray(info["action_overflow"]), n_codes)
        if step >= len(moves) or seat != seats[step] or count != counts[step]:
            raise Differs(f"step {step}: seat or option count")
        rec = np.zeros(1, dtype=RECORD)
        for field, key in (("cards", "cards_"), ("selection", "selection_"), ("actions", "actions_"), ("hist", "h_actions_"), ("decision", "decision_"), ("global", "global_")):
            rec[field] = raw[key][0]
            crc = zlib.crc32(rec[0][field][:count].tobytes() if field == "actions" else rec[0][field].tobytes(), crc)
        if step in log:
            entry = log[step]
            if seat != game["search_seat"] or entry["count"] != count or entry["chosen"] != moves[step]:
                raise Differs(f"step {step}: the search log")
            norm = dict(raw)
            norm["h_actions_"] = normalize_history_turn(raw["h_actions_"], raw["global_"])
            packed = pack(norm, np.asarray([count]))
            remap_ids(packed, row_of[None, :])
            rows.append({"cards": packed["cards"], "n_rows": packed["n_rows"], "actions": packed["actions"], "sizes": np.asarray([count]), "hist": packed["hist"],
                         "decision": packed["decision"], "global": packed["global"], **{k: np.asarray([entry[k]]) for k in LOG[2:10]}})
        obs, _, terminated, truncated, info = env.step(np.asarray([moves[step]], dtype=np.int64), np.asarray([0], dtype=np.int32))
        step += 1
        if truncated[0]:
            raise Differs("truncated")
        if terminated[0]:
            break
    if crc != game["crc"] or int(info["winner"][0]) != game["winner"] or step != game["decisions"] or len(rows) != len(log):
        raise Differs("crc, winner, length or searched count")
    return rows


def collect_part(task):
    """One part file. Only a replay that differs from its record is dropped: any other failure stops the collection."""
    import numpy as np
    here, part, items = task
    rows, dropped, used = [], [], 0
    for index, job, game in items:
        if game.get("status") != "OK":
            dropped.append([job[0], "void: " + str(game.get("reason"))[:80]])
            continue
        try:
            mine = replay(job, game)
        except Differs as error:
            dropped.append([job[0], f"differs: {error}"[:120]])
            continue
        used += 1
        outcome = 1.0 if game["winner"] == game["search_seat"] else (-1.0 if game["winner"] in (0, 1) else 0.0)
        for row in mine:
            row.update(game=np.asarray([index]), seat=np.asarray([game["search_seat"]]), outcome=np.asarray([outcome]),
                       net=np.asarray([int(job[5][1:])]), opponent=np.asarray([int(job[13][1:])]))
        rows += mine
    path = Path(here) / f"part-{part:03d}.npz"
    sha = None
    if rows:
        width = max(r["cards"].shape[1] for r in rows)
        cards = np.zeros((len(rows), width, 45), dtype=np.uint8)
        for i, r in enumerate(rows):
            cards[i, :r["cards"].shape[1]] = r["cards"][0]
        scratch = path.with_name(path.name + ".tmp")  # not a name the trainer reads
        with scratch.open("wb") as out:
            np.savez(out, cards=cards, **{key: np.concatenate([r[key] for r in rows]) for key in ROW_KEYS})
        scratch.replace(path)
        sha = SB.sha(path)
    return {"part": path.name, "sha256": sha, "games": used, "rows": len(rows), "dropped": dropped}


def collect(layer, workers, smoke):
    from concurrent.futures import ProcessPoolExecutor
    configure()
    jobs = label_jobs(layer, smoke)
    source = home(smoke) / "labels" / f"layer-{layer:02d}"
    pinned(json.loads(source.with_suffix(".inputs").read_text()), f"layer {layer}'s games")
    games = sc.load(source)
    missing = [j[0] for j in jobs if j[0] not in games]
    if missing:
        raise SystemExit(f"{len(missing)} games of this layer are not played yet")
    other = [j[0] for j in jobs if games[j[0]].get("job") != as_recorded(j)]
    if other:
        raise SystemExit(f"{len(other)} games were played on other jobs than this layer's, such as {other[0]}")
    here = home(smoke) / "rows" / f"layer-{layer:02d}"
    here.mkdir(parents=True, exist_ok=True)
    for old in list(here.glob("part-*")) + [here / "report.json"]:
        old.unlink(missing_ok=True)
    items = [(i, j, games[j[0]]) for i, j in enumerate(jobs)]
    tasks = [(str(here), n, items[at:at + CHUNK]) for n, at in enumerate(range(0, len(items), CHUNK))]
    with ProcessPoolExecutor(workers, initializer=start_collector) as pool:
        parts = list(pool.map(collect_part, tasks))
    dropped = [d for p in parts for d in p["dropped"]]
    report = {"layer": layer, "games": len(jobs), "games_used": sum(p["games"] for p in parts), "rows": sum(p["rows"] for p in parts),
              "dropped": dropped, "parts": {p["part"]: p["sha256"] for p in parts if p["sha256"]}}
    shown = {**report, "dropped": len(dropped), "first_dropped": dropped[:3], "parts": len(report["parts"])}
    if len(dropped) > DROP_LIMIT * len(jobs) and not smoke:
        raise SystemExit(f"too many games dropped, so the layer is not usable: {json.dumps(shown)}")
    (here / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(shown))


# ---------------------------------------------------------------- training

def layers(smoke):
    return (SMOKE_LAYERS if smoke else (TRAIN_LAYERS, VALID_LAYERS))


def finished_run(smoke, arm, k, epochs=None):
    """A finished training run's summary, if it is this pilot's: this arm from the sealed network, on these layers as they
    are now collected, at the pilot's settings. Anything else stops here, so that no other network is evaluated by mistake."""
    run = home(smoke) / "train" / f"{arm}-{k}"
    if not (run / "summary.json").exists():
        return None
    summary = json.loads((run / "summary.json").read_text())
    train_layers, valid_layers = (DT.layers_of(text) for text in layers(smoke))
    want = {"net": int(k), "target": arm, "train_layers": train_layers, "valid_layers": valid_layers,
            "settings": {**DT.SETTINGS, **({"epochs": epochs} if smoke and epochs else {})},
            "source_params_sha256": json.loads(B.SEAL.read_text())["checkpoints"][k]["params_sha256"],
            "rows": {str(layer): SB.sha(home(smoke) / "rows" / f"layer-{layer:02d}" / "report.json") for layer in train_layers + valid_layers}}
    if smoke and not epochs:
        want.pop("settings")
    wrong = [key for key, value in want.items() if summary.get(key) != value]
    if wrong:
        raise SystemExit(f"{run} is a finished run on other {', '.join(wrong)}. Move it away to train again")
    if SB.sha(run / "kept.msgpack") != summary["kept_params_sha256"] or summary["history"][summary["kept_epoch"]].get("params_sha256") != summary["kept_params_sha256"]:
        raise SystemExit(f"{run}: the kept network is not the one its summary names")
    return summary


def train(smoke, epochs):
    """The search arm first: the control keeps the same epoch as the search arm of its network, so the two differ in the target alone."""
    import shutil
    import subprocess
    here = home(smoke)
    (here / "train").mkdir(parents=True, exist_ok=True)
    train_layers, valid_layers = layers(smoke)
    for arm in ARMS:
        for k in B.OPTIMIZERS:
            out = here / "train" / f"{arm}-{k}"
            summary = finished_run(smoke, arm, k, epochs)
            if summary is None:
                if out.exists():
                    shutil.rmtree(out)  # an unfinished run
                command = [GPU_PYTHON, str(HERE / "distill_train.py"), "--net", str(k), "--target", arm, "--rows", str(here / "rows"), "--output", str(out),
                           "--train", train_layers, "--valid", valid_layers] + (["--epochs", str(epochs)] if smoke and epochs else [])
                if arm == "control":
                    command += ["--keep-epoch", str(finished_run(smoke, "search", k, epochs)["kept_epoch"])]
                with (here / "train" / f"{arm}-{k}.log").open("w") as log:
                    # The trainer picks its own device: a caller that keeps JAX on the CPU must not pass that on.
                    subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT, env={key: v for key, v in os.environ.items() if key != "JAX_PLATFORMS"})
                summary = finished_run(smoke, arm, k, epochs)
            if arm == "control" and summary["kept_epoch"] != finished_run(smoke, "search", k, epochs)["kept_epoch"]:
                raise SystemExit(f"control {k} kept another epoch than the search arm")
            print(json.dumps({"arm": arm, "net": k, "kept_epoch": summary["kept_epoch"], "before": summary["history"][0]["valid"], "kept": summary["history"][summary["kept_epoch"]]["valid"]}))


# ---------------------------------------------------------------- evaluation

def native_nets(smoke, epochs=None):
    """The sealed networks and every trained one as native files in one directory, and search_common pointed at them.
    An export is a function of its checkpoint, so writing one again changes nothing; a directory of games played with
    other files refuses to resume, and analyze compares what each group was played with against these."""
    import shutil
    from export_net import export
    info = configure()
    native = home(smoke) / "native"
    native.mkdir(parents=True, exist_ok=True)
    params = dict(sc.PARAMS_SHA)
    rows = {info[k]["id_row_sha256"] for k in B.OPTIMIZERS}
    kept = {}
    for k in B.OPTIMIZERS:
        target = native / f"gauntlet-{k}.ednet"
        if not target.exists():
            shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", target)
        if SB.sha(target) != info[k]["file_sha256"]:
            raise SystemExit(f"{target} is not the sealed network's file")
        for arm, digit in ARMS.items():
            summary = finished_run(smoke, arm, k, epochs)
            if summary is None:
                raise SystemExit(f"{arm} {k} is not trained")
            kept.setdefault(k, summary["kept_epoch"])  # the search arm comes first
            if summary["kept_epoch"] != kept[k]:
                raise SystemExit(f"control {k} kept another epoch than its search arm")
            made = export(str(home(smoke) / "train" / f"{arm}-{k}" / "kept"), native / f"gauntlet-{digit}{k}.ednet", summary["kept_params_sha256"])
            rows.add(made["id_row_sha256"])
            params[f"n{digit}{k}"] = made["params_sha256"]
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2(params, native, rows.pop())
    built = sc.inputs(sc.BIN, sc.SCRIPTS)
    pinned(built, "evaluation")
    return built


def eval_jobs(block):
    """The evaluation games of a block, by group: {group: [(job, what it measures)]}.

    Without search, on every ordered pair of different training lists, one seed a pair shared by every group, network and
    seat. "side" is the network whose score a game gives, "seat" where it sat, "against" the sealed network it met:
      plain-search, plain-control   each trained network against the network it started from. 2,520 games an arm
      cross-new    each search-trained network against each of the other two sealed networks. 5,040 games
      cross-old    the sealed network it started from, in its place in those same games. 5,040 games, which are 2,520
                   played twice and scored once for each side: two sealed networks meeting is the same game whichever
                   is called the parent. So this group's score over all three networks is a half by construction, and
                   the gain over all three is cross-new less a half; a single network's gain is not so fixed
    With search at the frozen setting, on the 168 neighbouring pairs, the search in each seat, one seed a pair shared by
    the groups, the network rotating by pair. 336 games each, scored for the searching seat:
      s-old-old   the sealed network searching, against itself without search: M2's comparison on these seeds
      s-new-old   the search-trained network searching, against the sealed one without search
      s-new-new   the search-trained network searching, against itself without search
      s-old-new   the sealed network searching, against the search-trained network without search"""
    names = training()
    seed = EVAL_SEED[block]
    pairs = [(a, b) for a in names for b in names if a != b]
    groups = {}

    def meet(tag, p, a, b, side, against, k, seat):
        """One game without search: side sits in seat, against sits in the other. Without search the binary gives seat 0 to net and seat 1 to opponent_net."""
        net, opponent = (side, against) if seat == 0 else (against, side)
        return ([f"{tag}_{k}_{against[1:]}_{p:03d}_{seat}", a, b, seed + p, -1, net, 0, 0, 0, 0.0, 1, 0, 0, opponent],
                {"pair": p, "k": k, "side": side, "against": against, "seat": seat})

    for arm, digit in ARMS.items():
        groups[f"plain-{arm}"] = [meet(f"p{digit}", p, a, b, f"n{digit}{k}", f"n{k}", k, seat) for p, (a, b) in enumerate(pairs) for k in B.OPTIMIZERS for seat in (0, 1)]
    digit = ARMS["search"]
    for tag, prefix in (("cross-new", digit), ("cross-old", "")):
        groups[tag] = [meet(f"x{prefix or '0'}", p, a, b, f"n{prefix}{k}", f"n{other}", k, seat)
                       for p, (a, b) in enumerate(pairs) for k in B.OPTIMIZERS for other in B.OPTIMIZERS if other != k for seat in (0, 1)]
    budget, depth, candidates, z = SETTING
    for tag, searcher, opponent in (("s-old-old", "", ""), ("s-new-old", digit, ""), ("s-new-new", digit, digit), ("s-old-new", "", digit)):
        jobs = []
        for p, (a, b) in enumerate(sc.neighbour_pairs(names)):
            k = B.OPTIMIZERS[p % 3]
            for seat in (0, 1):
                jobs.append(([f"{tag}_{p:03d}_{seat}", a, b, seed + 1000 + p, seat, f"n{searcher}{k}", budget, depth, candidates, z, 1, 7000000 + 2 * p + seat, 0, f"n{opponent}{k}"],
                             {"pair": p, "k": k, "side": f"n{searcher}{k}", "against": f"n{opponent}{k}", "seat": seat}))
        groups[tag] = jobs
    if block == "smoke":
        groups = {name: jobs[::len(jobs) // 6 + 1][:6] for name, jobs in groups.items()}  # an odd stride, so seats and networks vary
    return groups


def git(*args):
    import subprocess
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def final_guard(here, starting):
    """The final block is played on the rule and the tool as committed, and analysed on the same. What it began on is
    written beside its games once and must still hold. Nothing here can stop a second final block in another directory:
    that it is played once is this pilot's undertaking, and the report counts each group's attempts."""
    if git("status", "--porcelain", "--", *RULE_FILES):
        raise SystemExit("commit the rule and this tool before the final block")
    now = {"files": {path: SB.sha(ROOT / path) for path in RULE_FILES}}
    record = here / "final.json"
    if not record.exists():
        if not starting:
            raise SystemExit("the final block has not been played")
        record.write_text(json.dumps({"commit": git("rev-parse", "HEAD"), **now}, indent=1) + "\n")
    began = json.loads(record.read_text())
    if began["files"] != now["files"]:
        raise SystemExit("the rule or the tool changed since the final block began")
    return began


def play(block, workers, again, epochs):
    smoke = block == "smoke"
    here = home(smoke) / "eval" / block
    here.mkdir(parents=True, exist_ok=True)
    if block == "final":
        final_guard(here, True)
    native_nets(smoke, epochs)
    for name, jobs in eval_jobs(block).items():
        if again:
            replay_killed(here / name)
        games = sc.play([sc.job_line(*j) for j, _ in jobs], here / name, workers)
        print(json.dumps({"group": name, "games": len(games), "void": sum(g.get("status") != "OK" for g in games.values())}), flush=True)


def blocks_summary(scores, rng):
    """scores: {block: [number, ...]}. The mean over all the numbers, with a 95% range from resampling blocks.
    Returns what is shown, rounded, and (mean, low, high) unrounded for a rule to read."""
    import numpy as np
    keys = sorted(scores)
    if not keys:
        return {"games": 0, "blocks": 0, "score": None, "range": [None, None]}, (float("nan"),) * 3
    sums = np.asarray([sum(scores[k]) for k in keys], dtype=float)
    counts = np.asarray([len(scores[k]) for k in keys], dtype=float)
    draws = rng.integers(0, len(keys), (RESAMPLES, len(keys)))
    means = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    raw = (float(sums.sum() / counts.sum()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))
    return {"games": int(counts.sum()), "blocks": len(keys), "score": round(raw[0], 4), "range": [round(raw[1], 4), round(raw[2], 4)]}, raw


def group_scores(jobs, games):
    """[(what the job measures, the score of its side)] for the games that finished."""
    import search_study as study
    return [(meta, study.score(games[job[0]], meta["seat"])) for job, meta in jobs if games[job[0]].get("status") == "OK"]


def by_block(scored, keep=lambda meta: True):
    out = {}
    for meta, score in scored:
        if keep(meta):
            out.setdefault(meta["pair"], []).append(score)
    return out


def analyze(block, epochs):
    import numpy as np
    smoke = block == "smoke"
    here = home(smoke) / "eval" / block
    began = final_guard(here, False) if block == "final" else None
    built = native_nets(smoke, epochs)
    groups = eval_jobs(block)
    rng = np.random.default_rng(EVAL_SEED[block])
    out = {"block": block, "began_on": began, "games": {}, "void": {}, "void_reasons": {}, "attempts": {}, "plain": {}, "cross": {}, "search": {}}
    out["replayed_after_a_killed_worker"] = {name: replayed(here / name) for name in groups if replayed(here / name)}
    scored, raw = {}, {}
    for name, jobs in groups.items():
        if json.loads((here / name).with_suffix(".inputs").read_text()) != built:
            raise SystemExit(f"{name} was played with other networks or inputs than the ones now trained")
        games = sc.load(here / name)
        missing = [j[0] for j, _ in jobs if j[0] not in games]
        if missing:
            raise SystemExit(f"{name}: {len(missing)} games are not played")
        other = [j[0] for j, _ in jobs if games[j[0]].get("job") != as_recorded(j)]
        if other:
            raise SystemExit(f"{name}: {len(other)} games were played on other jobs, such as {other[0]}")
        void = [games[j[0]] for j, _ in jobs if games[j[0]].get("status") != "OK"]
        out["games"][name], out["void"][name] = len(jobs), len(void)
        for game in void:
            reason = str(game.get("reason"))[:60]
            out["void_reasons"][f"{name}: {reason}"] = out["void_reasons"].get(f"{name}: {reason}", 0) + 1
        out["attempts"][name] = sum(json.loads(line)["event"] == "start" for line in (here / name).with_suffix(".attempts").read_text().splitlines())
        scored[name] = group_scores(jobs, games)
    if (here / "killed.jsonl").exists():
        out["killed_and_replayed"] = len((here / "killed.jsonl").read_text().splitlines())
    for arm in ARMS:
        mine = scored[f"plain-{arm}"]
        shown, raw[arm] = blocks_summary(by_block(mine), rng)
        out["plain"][arm] = {"all": shown}
        for k in B.OPTIMIZERS:
            out["plain"][arm][k], raw[arm, k] = blocks_summary(by_block(mine, lambda meta: meta["k"] == k), rng)
        out["plain"][arm]["by_seat"] = {str(s): blocks_summary(by_block(mine, lambda meta: meta["seat"] == s), rng)[0]["score"] for s in (0, 1)}
    # Against the other two sealed networks: the search-trained network's score less its parent's, on the same pair, seat and opponent.
    old = {(m["pair"], m["k"], m["against"], m["seat"]): s for m, s in scored["cross-old"]}
    gain = [(m, s - old[m["pair"], m["k"], m["against"], m["seat"]]) for m, s in scored["cross-new"] if (m["pair"], m["k"], m["against"], m["seat"]) in old]
    out["cross"]["new"] = blocks_summary(by_block(scored["cross-new"]), rng)[0]
    out["cross"]["old"] = blocks_summary(by_block(scored["cross-old"]), rng)[0]
    out["cross"]["new_minus_old"], raw["cross"] = blocks_summary(by_block(gain), rng)
    for k in B.OPTIMIZERS:
        out["cross"][f"new_minus_old_{k}"] = blocks_summary(by_block(gain, lambda meta: meta["k"] == k), rng)[0]
    for tag in ("s-old-old", "s-new-old", "s-new-new", "s-old-new"):
        ok = [g for g in sc.load(here / tag).values() if g.get("status") == "OK" and g["id"] in {j[0] for j, _ in groups[tag]}]
        out["search"][tag] = {**blocks_summary(by_block(scored[tag]), rng)[0],
                              "left_the_networks_choice": round(sum(g["departed"] for g in ok) / max(1, sum(g["searched"] for g in ok)), 4),
                              "cpu_seconds_a_game": round(sum(g["total_cpu"] for g in ok) / max(1, len(ok)), 1)}
    # The search-trained network searching against the sealed one searching is not played: one seat searches in this binary.
    # Each met the sealed network without search on the same seeds and seats, so their difference is paired.
    base = {(m["pair"], m["seat"]): s for m, s in scored["s-old-old"]}
    paired = [(m, s - base[m["pair"], m["seat"]]) for m, s in scored["s-new-old"] if (m["pair"], m["seat"]) in base]
    out["search"]["new_searching_minus_old_searching_against_the_sealed_network"] = blocks_summary(by_block(paired), rng)[0]
    read = ("plain-search", "plain-control", "cross-new", "cross-old")  # the groups the rule reads
    worst = max(out["void"][name] / out["games"][name] for name in read)
    out["rule"] = {"go_bar": GO_BAR, "void_limit": VOID_LIMIT, "largest_void_share_in_a_group_the_rule_reads": round(worst, 4),
                   "1_lower_end_above_the_bar": bool(raw["search"][1] > GO_BAR),
                   "2_every_network_above_half": bool(all(raw["search", k][0] > 0.5 for k in B.OPTIMIZERS)),
                   "3_control_range_wholly_below_the_search_arms": bool(raw["control"][2] < raw["search"][1]),
                   "4_gain_against_the_other_networks_wholly_above_zero": bool(raw["cross"][1] > 0)}
    if worst > VOID_LIMIT or any(np.isnan(v) for value in raw.values() for v in value):
        verdict = "INCOMPLETE"
    elif all(out["rule"][key] for key in out["rule"] if key[0] in "1234"):
        verdict = "GO"
    elif raw["search"][2] < GO_BAR:
        verdict = "NO_GO"
    else:
        verdict = "UNCLEAR"
    out["verdict"] = verdict if block == "final" else f"development only ({verdict})"
    if not smoke:
        REPORTS.mkdir(parents=True, exist_ok=True)
        (REPORTS / f"evaluation-{block}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def direction(workers):
    """The evaluation must be able to say that a network is worse. A barely trained network, round 32 of 2,560 of the
    same run, takes the trained network's place against the sealed one on a sample of the head-to-head jobs."""
    from export_net import export
    import shutil
    import numpy as np
    info = configure()
    k = B.OPTIMIZERS[0]
    digit = ARMS["search"]
    native = home(True) / "direction-native"
    native.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SB.NETS / f"gauntlet-{k}.ednet", native / f"gauntlet-{k}.ednet")
    weak = export(str(B.RUNS / f"main-{k}/checkpoint-0032"), native / f"gauntlet-{digit}{k}.ednet")
    sc.use_code_list_v2({f"n{k}": info[k]["params_sha256"], f"n{digit}{k}": weak["params_sha256"]}, native, weak["id_row_sha256"])
    jobs = [(j, m) for j, m in eval_jobs("final")["plain-search"] if m["k"] == k][::7]
    jobs = [([*j[:3], EVAL_SEED["smoke"] + 5000 + n // 2, *j[4:]], m) for n, (j, m) in enumerate(jobs)]
    games = sc.play([sc.job_line(*j) for j, _ in jobs], home(True) / "direction", workers, fresh=True)
    scored = group_scores(jobs, games)
    result, raw = blocks_summary(by_block(scored), np.random.default_rng(1))
    by_seat = {s: [score for meta, score in scored if meta["seat"] == s] for s in (0, 1)}
    result.update(void=len(jobs) - len(scored), weak_network_wins_by_its_seat={str(s): f"{sum(v):g} of {len(v)}" for s, v in by_seat.items()},
                  verdict="PASS" if raw[2] < 0.25 and all(v and sum(v) < len(v) / 4 for v in by_seat.values()) else "FAIL")
    print(json.dumps(result, indent=1))
    if result["verdict"] != "PASS":
        raise SystemExit("the evaluation did not show a barely trained network as worse")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("labels", "collect", "train", "play", "analyze", "direction"))
    parser.add_argument("--layer", type=int, default=0)
    parser.add_argument("--workers", type=int, default=15)
    parser.add_argument("--smoke", action="store_true", help="labels, collect and train at a small size, under their own directory")
    parser.add_argument("--block", choices=tuple(EVAL_SEED), default="dev")
    parser.add_argument("--epochs", type=int, default=0, help="with the smoke run only: fewer epochs")
    parser.add_argument("--replay-killed", action="store_true", help="labels and play: a game whose worker was killed by signal 9 is played again, once, and listed")
    args = parser.parse_args()
    smoke_epochs = args.epochs if (args.smoke or args.block == "smoke") else None
    if args.epochs and smoke_epochs is None and args.command in ("train", "play", "analyze"):
        raise SystemExit("--epochs is for the smoke run")
    if args.command == "labels":
        labels(args.layer, args.workers, args.smoke, args.replay_killed)
    elif args.command == "collect":
        collect(args.layer, args.workers, args.smoke)
    elif args.command == "train":
        train(args.smoke, smoke_epochs)
    elif args.command == "play":
        play(args.block, args.workers, args.replay_killed, smoke_epochs)
    elif args.command == "direction":
        direction(args.workers)
    else:
        analyze(args.block, smoke_epochs)


if __name__ == "__main__":
    main()
