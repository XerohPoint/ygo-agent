#!/usr/bin/env python3
"""Rows-only league self-play PPO: teach chosen rows of a network's identity table, and change nothing else.

    nice -n 19 tools/edison/wide/run.py [--gpu] tools/edison/wide/rows_train.py --output DIR \
        --start STEM --start-sha SHA (--rows new | --rows-file JSON --rows-key KEY) --lists old|all [options]

Under the wide switch only. It starts from a wide checkpoint and trains only the rows of params["card_id"] named by
--rows: `new` is the 116 rows the wide map reads and identity_v2.json did not (widen.new_rows); a file and key name
any other set, such as row_worth.py's rows.json and "blank-half". Every other number of the network, the value head
included, is the start's, bit for bit: the optimizer's parameters are the row block alone, and a checkpoint is the
start's arrays with that block written into those rows. Every save re-reads the file and refuses to go on unless
every other array and every other row is the start's exactly. So a position that holds none of these cards gets the
start's outputs exactly, and lists that hold none of them cannot be changed.

The PPO is tools/edison/learner/train.py's, imported, not copied: make_optimizer, make_update (its loss), update_round,
compute_gae, load_rollouts, make_minibatch, order_epoch, policy_specs, save_checkpoint, provenance, actor.Pool. The
network make_update sees is a thin wrapper whose parameters are the row block; it writes the block into the start's
table (passed in each minibatch, so it is an argument of the compiled step, never a constant) and runs the network.
Gradients exist for the block only, so global-norm clipping is over the trained rows' gradient only, and Adam's state
is the size of the block.

Lists: `old` the 21 training lists, `all` the 72 of the wide registry. Each round's cells are drawn as train.py's
"gauntlet" deck set draws them, by seed_base and round alone; with probability --focus-fraction a cell's first list
is drawn from the lists that hold one of the trained rows' cards in their Main or Extra Deck. The opponents are
train.py's league thirds (heuristic, a past snapshot, self) or, with --opponents self-past, halves without the
heuristic. The league's first member is the start network. Seeds: seed_base onward, a block of 300000 at most, all
inside 101000000 to 103999999; tests use 103900000 to 103999999.

Output: run.json, plan.json (the cells each list gets over the planned rounds), state.json, rounds.jsonl, the current
checkpoint-NNNN and optimizer-NNNN.msgpack, every league checkpoint, and per snapshot snap-NNNN/{kept.msgpack,
kept.json, summary.json}, the layout row_worth.py's made() reads. --resume and --stop-after as in train.py.
"""
import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wide_common as W  # noqa: E402

decks = W.require_wide()  # puts tools/edison/learner on sys.path
import train as T  # noqa: E402
import widen  # noqa: E402

SEED_RANGE = (101000000, 103999999)
SEED_BLOCK = 300000  # train.py's schedule: a run uses seed_base .. seed_base + 299999
SOURCE_FILES = ("rows_train.py", "wide_common.py", "widen.py", "identity_wide.json", "lists.json", "site/sitecustomize.py")


@dataclass(frozen=True)
class RowsConfig:
    """Field names are train.TrainConfig's where they mean the same thing: train.py's functions read them."""
    start_sha: str = ""
    rows: str = ""                      # "new" or "<file>#<key>"
    rows_sha256: str = ""               # of the sorted row list, as JSON
    n_rows: int = 0
    lists: str = "old"                  # old | all
    focus_fraction: float = 0.0
    opponents: str = "league"           # league | self-past
    optimizer_seed: int = 1702
    rounds: int = 640
    games_per_cell: int = 8
    seed_base: int = SEED_RANGE[0]
    cells_per_round: int = 12
    snapshot_every: int = 4
    learning_rate: float = 3e-4
    minibatch: int = 256
    epochs: int = 4
    clip: float = 0.2
    entropy: float = 0.01
    value_coef: float = 0.5
    grad_norm: float = 0.5
    kl_stop: float = 0.03
    gae_lambda: float = 0.95
    row_grouping: bool = True

    def hash(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


# ---------------------------------------------------------------- rows and lists

def rows_digest(rows):
    return hashlib.sha256(json.dumps(sorted(int(r) for r in rows)).encode()).hexdigest()


def trained_rows(rows_arg, rows_file=None, rows_key=None):
    """(source label, sorted rows), checked against the wide map: every row is a known card's own row."""
    import numpy as np
    _, row_of = decks.load_identity()
    unknown = len(row_of) - 1
    if rows_arg == "new":
        if rows_file or rows_key:
            raise SystemExit("--rows new takes no --rows-file or --rows-key")
        rows, label = [int(r) for r in widen.new_rows(decks)[0]], "new"
    elif rows_arg == "file":
        if not (rows_file and rows_key):
            raise SystemExit("--rows file needs --rows-file and --rows-key")
        rows, label = [int(r) for r in json.loads(Path(rows_file).read_text())[rows_key]], f"{Path(rows_file).resolve()}#{rows_key}"
    else:
        raise SystemExit("--rows is new or file")
    rows = sorted(rows)
    own = set(int(r) for r in np.unique(row_of[(row_of != 0) & (row_of != unknown)]))
    if not rows or len(set(rows)) != len(rows):
        raise SystemExit("the rows to train are empty or repeat")
    if not set(rows) <= own:
        raise SystemExit(f"{len(set(rows) - own)} rows to train are not a known card's row under the wide map (or are 0 or the unknown row)")
    return label, rows


def list_names(which):
    if which == "old":
        names = sorted(decks.NARROW_REGISTRY())
        if names != sorted(json.loads((W.LEARNER / "identity_v2.json").read_text())["training_lists"]) or len(names) != 21:
            raise SystemExit("the old lists are not identity_v2.json's 21")
        return names
    if which == "all":
        return sorted(decks.registry())
    raise SystemExit("--lists is old or all")


def holdings(names, rows):
    """{list: sorted trained rows it holds in its Main or Extra Deck}, through the code list and the wide map."""
    import numpy as np
    _, codes = decks.load_codes()
    id_of = {code: cid for cid, code in codes.items()}
    _, row_of = decks.load_identity()
    wanted = set(rows)
    reg = decks.registry()
    out = {}
    for name in names:
        zones = decks.parse_ydk(Path(reg[name]).read_text())
        read = {int(row_of[id_of[c]]) for c in zones["main"] + zones["extra"] if c in id_of}
        out[name] = sorted(read & wanted)
    return out


def focus_lists(config, names, rows):
    return sorted(n for n, held in holdings(names, rows).items() if held)


# ---------------------------------------------------------------- schedule

def seed_window(config):
    """(first, last) seed the configured rounds use; refuses anything outside the run's block or the range."""
    if not SEED_RANGE[0] <= config.seed_base <= SEED_RANGE[1]:
        raise ValueError(f"seed base {config.seed_base} is outside {SEED_RANGE[0]}-{SEED_RANGE[1]}")
    last = config.seed_base + config.rounds * config.cells_per_round * config.games_per_cell - 1
    if last > min(config.seed_base + SEED_BLOCK - 1, SEED_RANGE[1]):
        raise ValueError(f"the run's seeds would reach {last}, past its block or {SEED_RANGE[1]}")
    return config.seed_base, last


def league_size(config, round_index):
    """The start network plus a snapshot after every snapshot_every rounds already played."""
    return 1 + round_index // config.snapshot_every


def schedule(config, round_index, names, focus):
    """All cells of one round: a pure function of the configuration and the round number (names and focus are
    themselves functions of the configuration). Results never enter it. "past" is an index into the league."""
    import numpy as np
    games = config.games_per_cell
    per_round = config.cells_per_round * games
    round_seed = config.seed_base + round_index * per_round
    _, last = seed_window(config)
    if not 0 <= round_index < config.rounds or round_seed + per_round - 1 > last:
        raise ValueError("Schedule leaves its seed block")
    # train.schedule's gauntlet draw: an ordered pair of distinct lists and the learner's seat, by seed_base and round.
    rng = np.random.default_rng([config.seed_base, round_index, 0x6A75])
    cells = []
    for _ in range(config.cells_per_round):
        pick_focus = rng.random() < config.focus_fraction
        pool = focus if pick_focus else names
        first = pool[int(rng.integers(len(pool)))]
        others = [n for n in names if n != first]
        second = others[int(rng.integers(len(others)))]
        cells.append((first, second, int(rng.integers(2)), bool(pick_focus)))
    rows = []
    for index, (deck0, deck1, seat, focused) in enumerate(cells):
        if config.opponents == "league":
            kind = ("heuristic", "past", "self")[(index + round_index) % 3]  # train.schedule's rotating thirds
        elif config.opponents == "self-past":
            kind = ("past", "self")[(index + round_index) % 2]
        else:
            raise ValueError("--opponents is league or self-past")
        row = {"round": round_index, "cell": index, "deck0": deck0, "deck1": deck1, "seat": seat, "opponent": kind,
               "seed": round_seed + index * games, "games": games, "focus": focused}
        if kind == "past":
            pick = np.random.default_rng([config.optimizer_seed, round_index, index, 0x70])
            row["past"] = int(pick.integers(league_size(config, round_index)))
        rows.append(row)
    return rows


def plan(config, names, focus, rows, held):
    """Cells per list over every planned round, overall and with the learner piloting it, and the same per trained
    row (cells where the learner pilots a list holding it), so starvation shows before any game."""
    import numpy as np
    cells = {n: 0 for n in names}
    piloted = {n: 0 for n in names}
    focused = 0
    for r in range(config.rounds):
        for row in schedule(config, r, names, focus):
            cells[row["deck0"]] += 1
            cells[row["deck1"]] += 1
            focused += row["focus"]
            decks_ = (row["deck0"], row["deck1"])
            for seat in ((0, 1) if row["opponent"] == "self" else (row["seat"],)):
                piloted[decks_[seat]] += 1
    per_row = {r: 0 for r in rows}
    for name, held_rows in held.items():
        for r in held_rows:
            per_row[r] += piloted[name]
    counts = np.asarray(list(per_row.values()))
    total = config.rounds * config.cells_per_round
    return {"rounds": config.rounds, "cells": total, "cells_with_a_focus_draw": focused,
            "cells_with_a_list_holding_a_trained_row": sum(1 for r in range(config.rounds) for row in schedule(config, r, names, focus)
                                                           if row["deck0"] in focus or row["deck1"] in focus),
            "lists": len(names), "lists_holding_a_trained_row": len(focus),
            "cells_per_list": cells, "learner_pilots_per_list": piloted,
            "trained_rows_held_by_no_list": sorted(r for r in rows if not any(r in h for h in held.values())),
            "learner_pilot_cells_per_trained_row": {"min": int(counts.min()), "median": float(np.median(counts)),
                                                    "max": int(counts.max()), "rows_with_none": int((counts == 0).sum())}}


def print_plan(p):
    c = sorted(p["cells_per_list"].items(), key=lambda kv: kv[1])
    print(f"plan: {p['rounds']} rounds, {p['cells']} cells; {p['lists_holding_a_trained_row']} of {p['lists']} lists hold a trained row; "
          f"{p['cells_with_a_list_holding_a_trained_row']} cells hold such a list ({p['cells_with_a_focus_draw']} by a focus draw)", flush=True)
    print("cells per list, fewest first: " + ", ".join(f"{n} {k}" for n, k in c), flush=True)
    print(f"learner-piloted cells per trained row: {json.dumps(p['learner_pilot_cells_per_trained_row'])}; "
          f"trained rows no list holds: {len(p['trained_rows_held_by_no_list'])}", flush=True)


# ---------------------------------------------------------------- the network seen by make_update

class RowsModel:
    """What train.make_update calls `model`: parameters are the (rows, id_dim) block, and every other number comes
    from mb["frozen"], the start's parameters, an argument of the compiled step. The block replaces those rows of
    the start's table and the real network runs. The gradient of the loss exists for the block only."""

    def __init__(self, model, rows):
        import numpy as np
        self.model, self.rows = model, np.asarray(rows, dtype=np.int32)

    def full(self, block, frozen):
        return {**frozen, "card_id": frozen["card_id"].at[self.rows].set(block)}

    def apply(self, variables, mb, **kwargs):
        batch = {k: v for k, v in mb.items() if k != "frozen"}
        return self.model.apply({"params": self.full(variables["params"], mb["frozen"])}, batch, **kwargs)


def compose(start, rows, block):
    """The full parameters: the start's arrays, with the block written into those rows of a copy of its table."""
    import numpy as np
    table = np.array(start["card_id"], copy=True)
    table[np.asarray(rows)] = np.asarray(block, dtype=table.dtype)
    return {**start, "card_id": table}


def frozen_violations(start, params, rows):
    """Every way params differs from start outside the trained rows; empty means bit-identical there."""
    import numpy as np
    from flax.traverse_util import flatten_dict
    a, b = flatten_dict(start), flatten_dict(params)
    bad = []
    if set(a) != set(b):
        return [f"parameter names differ: {sorted(set(a) ^ set(b))[:4]}"]
    mask = np.ones(np.asarray(start["card_id"]).shape[0], dtype=bool)
    mask[np.asarray(rows)] = False
    for key in sorted(a):
        x, y = np.asarray(a[key]), np.asarray(b[key])
        if x.dtype != y.dtype or x.shape != y.shape:
            bad.append(f"{'/'.join(key)}: dtype or shape")
        elif key == ("card_id",):
            if x[mask].tobytes() != y[mask].tobytes():
                bad.append(f"card_id: {int(np.any(x[mask] != y[mask], axis=1).sum())} untrained rows differ")
            if not np.isfinite(y[~mask]).all():
                bad.append("card_id: a trained row is not finite")
        elif x.tobytes() != y.tobytes():
            bad.append(f"{'/'.join(key)}: differs")
    return bad


def row_distances(block, start, rows, reference=None):
    import numpy as np
    block = np.asarray(block, dtype=np.float64)
    table = np.asarray(start["card_id"], dtype=np.float64)
    summary = lambda d: {"median": round(float(np.median(d)), 5), "max": round(float(d.max()), 5)}
    from_start = np.linalg.norm(block - table[rows], axis=1)
    out = {"from_start": summary(from_start), "from_unknown": summary(np.linalg.norm(block - table[-1], axis=1)),
           "moved": int((from_start > 0).sum())}
    if reference is not None:
        out["from_reference"] = summary(np.linalg.norm(block - np.asarray(reference, dtype=np.float64), axis=1))
    return out


def touching(data, rows):
    """(learner decisions whose input holds a trained row anywhere it reads one, distinct trained rows seen).
    Rollouts hold rows, not ids: the actor stores what the network read."""
    import numpy as np
    flag = np.zeros(1 << 16, dtype=bool)
    flag[np.asarray(rows)] = True
    ident = lambda a, c: (a[..., c].astype(np.int32) << 8) + a[..., c + 1]
    n = len(data["chosen"])
    width = data["cards"].shape[1]
    card_rows = ident(data["cards"], 0) * (np.arange(width)[None, :] < data["n_rows"][:, None])
    act_rows = ident(data["actions"], 1)
    hist_rows = ident(data["hist"], 1)
    in_cards = flag[card_rows].any(axis=1)
    in_hist = flag[hist_rows].any(axis=1)
    hit = np.r_[0, np.cumsum(flag[act_rows].astype(np.int64))]
    in_actions = hit[data["offsets"][1:]] - hit[data["offsets"][:-1]] > 0
    seen = np.unique(np.r_[card_rows.ravel(), act_rows, hist_rows.ravel()])
    return int((in_cards | in_hist | in_actions).sum()), int(flag[seen].sum()), n


# ---------------------------------------------------------------- saving

def save(stem, block, ctx, extra):
    """A checkpoint through train.save_checkpoint, then re-read: refuses to go on unless it loads under the wide
    map and every number outside the trained rows is the start's."""
    import flax
    from actor import checkpoint_paths, load_checkpoint
    params = compose(ctx["start"], ctx["rows"], block)
    lineage = {k: ctx["start_meta"][k] for k in ("distilled_from", "widened_from", "blanked_from", "rows_filled_from", "rows_trained_from")
               if k in ctx["start_meta"]}
    sha = T.save_checkpoint(stem, params, ctx["config"], ctx["net_config"],
                            {**extra, "rows_trained_from": {"params_sha256": ctx["config"].start_sha, "checkpoint": str(ctx["start_stem"]),
                                                            "rows": len(ctx["rows"]), "rows_source": ctx["config"].rows,
                                                            "rows_sha256": ctx["config"].rows_sha256, "round": extra["round"],
                                                            "start_lineage": lineage}})
    raw = checkpoint_paths(stem)[0].read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        raise RuntimeError(f"{stem}: the file is not what was written")
    bad = frozen_violations(ctx["start"], flax.serialization.msgpack_restore(raw), ctx["rows"])
    if bad:
        raise RuntimeError(f"{stem}: numbers outside the trained rows changed: {bad[:5]}")
    _, _, meta, _ = load_checkpoint(stem, sha)  # fails closed unless the wide map is in force
    if meta["identity_sha256"] != decks.load_identity()[0]:
        raise RuntimeError("the checkpoint does not name the wide map")
    return sha


def snapshot(output, round_number, current, ctx):
    """snap-NNNN/{kept.msgpack, kept.json, summary.json}: hard links to the league checkpoint, and row_worth's summary."""
    from actor import checkpoint_paths
    here = output / f"snap-{round_number:04d}"
    here.mkdir(exist_ok=True)
    for source, target in zip(checkpoint_paths(current["stem"]), checkpoint_paths(here / "kept")):
        target.unlink(missing_ok=True)
        try:
            os.link(source, target)
        except OSError:
            shutil.copyfile(source, target)
    summary = {"net": ctx["config"].optimizer_seed, "source": str(ctx["start_stem"]), "source_params_sha256": ctx["config"].start_sha,
               "kept_params_sha256": current["sha256"], "identity_sha256": decks.load_identity()[0], "round": round_number,
               "rows_trained": len(ctx["rows"]), "rows_source": ctx["config"].rows, "checkpoint": current["stem"]}
    (here / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


# ---------------------------------------------------------------- run

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--start", type=Path, help="stem of a wide checkpoint (STEM.msgpack, STEM.json)")
    parser.add_argument("--start-sha")
    parser.add_argument("--rows", dest="rows_arg", choices=("new", "file"))
    parser.add_argument("--rows-file", type=Path)
    parser.add_argument("--rows-key")
    parser.add_argument("--reference", type=Path, help="optional: a network whose rows are logged as a target distance (the intact network, for the blank-half check)")
    parser.add_argument("--reference-sha")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--learner-device", default="cpu", choices=("cpu", "gpu"))
    parser.add_argument("--learner-cpus", type=int, default=8, help="Affinity size for the learner on CPU")
    parser.add_argument("--learner-cpu-offset", type=int, default=0)
    parser.add_argument("--worker-python", help="Interpreter for actors, when the learner runs in a GPU environment")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", type=int)
    parser.add_argument("--keep-rollouts", action="store_true")
    parser.add_argument("--max-void-fraction", type=float, default=0.01)
    parser.add_argument("--plan-only", action="store_true", help="print the plan and exit, writing nothing")
    for name, kind in (("lists", str), ("focus_fraction", float), ("opponents", str), ("optimizer_seed", int), ("rounds", int),
                       ("games_per_cell", int), ("seed_base", int), ("cells_per_round", int), ("snapshot_every", int),
                       ("learning_rate", float), ("minibatch", int), ("epochs", int), ("clip", float), ("entropy", float),
                       ("value_coef", float), ("grad_norm", float), ("kl_stop", float), ("gae_lambda", float),
                       ("row_grouping", lambda v: v == "1")):
        parser.add_argument("--" + name.replace("_", "-"), type=kind, dest=name, default=None)
    return parser.parse_args(argv)


def build_config(args, label, rows):
    defaults = RowsConfig()
    given = {name: getattr(args, name, None) for name in defaults.__dataclass_fields__}
    if given["lists"] is None:
        raise SystemExit("--lists old or --lists all")
    if given["focus_fraction"] is None:
        # 0 for both. With --lists old every list holds a blanked row. With --rows new --lists all, 51 of the 72 lists
        # hold a new row, so uniform draws already put one in 91% of cells (7,023 of 7,680 over 640 rounds) and the
        # learner pilots a list holding a given new row in 121 to 1,133 cells (median 272). A focus fraction of 0.5
        # raises that median by a tenth (to 298) and the minimum from 121 to 132, and pays for it with the 21 old
        # lists, the field the added lists most need to learn to meet. --plan-only prints these numbers for any F.
        given["focus_fraction"] = 0.0
    values = {name: given[name] if given[name] is not None else getattr(defaults, name) for name in defaults.__dataclass_fields__}
    values.update(start_sha=args.start_sha, rows=label, rows_sha256=rows_digest(rows), n_rows=len(rows))
    config = RowsConfig(**values)
    if config.lists not in ("old", "all") or config.opponents not in ("league", "self-past"):
        raise SystemExit("--lists is old or all; --opponents is league or self-past")
    if not 0.0 <= config.focus_fraction <= 1.0 or config.snapshot_every < 1 or config.rounds < 1:
        raise SystemExit("bad --focus-fraction, --snapshot-every or --rounds")
    try:
        seed_window(config)
    except ValueError as error:
        raise SystemExit(str(error))
    return config


@contextmanager
def affinity(cpus):
    """Run the block with this thread's CPU affinity set to cpus: workers forked inside it inherit cpus, not the
    learner's narrower set (train.py forks its workers after narrowing, which confines them to the learner's CPUs)."""
    before = os.sched_getaffinity(0)
    os.sched_setaffinity(0, cpus)
    try:
        yield
    finally:
        os.sched_setaffinity(0, before)


def main(argv=None):
    args = parse_args(argv)
    if not (args.start and args.start_sha):
        raise SystemExit("--start and --start-sha")
    label, rows = trained_rows(args.rows_arg, args.rows_file, args.rows_key)
    config = build_config(args, label, rows)
    names = list_names(config.lists)
    held = holdings(names, rows)
    focus = sorted(n for n, h in held.items() if h)
    if not focus:
        raise SystemExit("no list of the chosen set holds a trained row's card: these rows would never be read")
    p = plan(config, names, focus, rows, held)
    print_plan(p)
    if args.plan_only:
        return
    full_cpus = os.sched_getaffinity(0)
    if args.learner_device == "cpu":
        os.environ["JAX_PLATFORMS"] = "cpu"
        from bench import physical_cpus
        os.sched_setaffinity(0, physical_cpus(args.learner_cpus + args.learner_cpu_offset)[args.learner_cpu_offset:])
    else:
        os.environ.setdefault("XLA_FLAGS", "--xla_gpu_exclude_nondeterministic_ops=true")
        os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    # Every worker is a child of this process and takes its environment (actor.configure_child_environment copies
    # os.environ). Make the switch explicit in it, so the workers read the wide registry and map whichever
    # interpreter they are; a worker without it refuses a wide checkpoint and voids its cell.
    os.environ.update(W.env())
    import flax
    import jax
    import numpy as np
    from actor import Pool, checkpoint_paths, load_checkpoint
    from net import EdisonNet

    net_config, start, start_meta, _ = load_checkpoint(args.start, args.start_sha)
    start = {k: v for k, v in start.items()}
    if not net_config.unknown_row or np.asarray(start["card_id"]).shape[0] != net_config.n_codes + 2:
        raise SystemExit("the start is not a code list v2 network with an unknown row")
    if start_meta["identity_sha256"] != decks.load_identity()[0]:
        raise SystemExit("the start does not name the wide map")
    reference = None
    if args.reference:
        _, ref, _, _ = load_checkpoint(args.reference, args.reference_sha)
        reference = np.asarray(ref["card_id"])[rows]
    output = args.output.resolve()
    device = jax.devices(args.learner_device)[0]
    model = RowsModel(EdisonNet(net_config), rows)
    optimizer = T.make_optimizer(config)
    step = T.make_update(model, optimizer, config)
    frozen = jax.device_put(start, device)

    def rows_step(block, opt_state, mb):
        return step(block, opt_state, {**mb, "frozen": frozen})

    ctx = {"start": start, "start_meta": start_meta, "start_stem": Path(args.start).resolve(), "rows": rows, "config": config, "net_config": net_config}
    prov = {**T.provenance(), "wide_sources": {name: T.digest(HERE / name) for name in SOURCE_FILES},
            "start": {"stem": str(Path(args.start).resolve()), "params_sha256": args.start_sha}}
    state_path = output / "state.json"
    if args.resume:
        run = json.loads((output / "run.json").read_text())
        state = json.loads(state_path.read_text())
        if run["config"] != asdict(config):
            raise ValueError("Resume with a different configuration")
        for key, value in prov.items():
            if key != "git_commit" and run["provenance"][key] != value:
                raise ValueError(f"Resume with different provenance: {key}")
        stem = output / f"checkpoint-{state['round']:04d}"
        raw = checkpoint_paths(stem)[0].read_bytes()
        if hashlib.sha256(raw).hexdigest() != state["current"]["sha256"]:
            raise ValueError("Checkpoint does not match saved state")
        params = flax.serialization.msgpack_restore(raw)
        bad = frozen_violations(start, params, rows)
        if bad:
            raise ValueError(f"the saved checkpoint differs from the start outside the trained rows: {bad[:5]}")
        block = jax.device_put(np.asarray(params["card_id"])[rows], device)
        opt_raw = (output / f"optimizer-{state['round']:04d}.msgpack").read_bytes()
        if hashlib.sha256(opt_raw).hexdigest() != state["optimizer_sha256"]:
            raise ValueError("Optimizer state does not match saved state")
        opt_state = jax.device_put(flax.serialization.from_bytes(optimizer.init(block), opt_raw), device)
    else:
        if output.exists() and any(output.iterdir()):
            raise ValueError("Refusing to overwrite: use a fresh --output or --resume")
        output.mkdir(parents=True, exist_ok=True)
        (output / "run.json").write_text(json.dumps(
            {"config": asdict(config), "config_hash": config.hash(), "provenance": prov, "rows": rows, "lists": names,
             "lists_holding_a_trained_row": focus, "workers": args.workers, "learner_device": args.learner_device,
             "learner_cpus": args.learner_cpus, "seeds": list(seed_window(config)),
             "reference": None if not args.reference else {"stem": str(args.reference), "params_sha256": args.reference_sha}}, indent=1) + "\n")
        (output / "plan.json").write_text(json.dumps(p, indent=1) + "\n")
        block = jax.device_put(np.asarray(start["card_id"])[rows], device)
        opt_state = optimizer.init(block)
        sha = save(output / "checkpoint-0000", block, ctx, {"round": 0, "duels": 0})
        if sha != args.start_sha:
            # Not an error: msgpack's layout may differ from the start file's, while every number is the start's.
            print(f"round 0 checkpoint {sha[:16]} holds the start's numbers exactly (the file differs from the start's)", flush=True)
        current = {"stem": str(output / "checkpoint-0000"), "sha256": sha}
        state = {"round": 0, "current": current, "league": [current], "duels": 0, "void_games": 0,
                 "optimizer_sha256": None, "seconds": 0.0}
        print(f"trained rows {len(rows)} of {np.asarray(start['card_id']).shape[0]}, {len(rows) * net_config.id_dim} numbers", flush=True)
    stop_at = min(config.rounds, args.stop_after or config.rounds)
    pool = None
    rollout_dir = output / "rollouts"
    rollout_dir.mkdir(exist_ok=True)
    try:
        with (output / "rounds.jsonl").open("a", buffering=1) as log:
            for round_index in range(state["round"], stop_at):
                if pool is None:
                    with affinity(full_cpus):
                        pool = Pool(args.workers, output / "logs", python=args.worker_python)
                started = time.perf_counter()
                cells = schedule(config, round_index, names, focus)
                if len(state["league"]) != league_size(config, round_index):
                    raise RuntimeError("the league is not the size the schedule assumes")
                jobs = []
                for row in cells:
                    if "past" in row:
                        row["past"] = state["league"][row["past"]]
                    policies, collect = T.policy_specs(row, state["current"])
                    jobs.append({"seed": row["seed"], "games": row["games"], "deck0": row["deck0"], "deck1": row["deck1"],
                                 "policies": policies, "collect": collect,
                                 "rollout": str(rollout_dir / f"round-{round_index:04d}-cell-{row['cell']:03d}.npz")})
                results = pool.map(jobs)
                collected = time.perf_counter()
                wrong_side = [res for res in results if res["status"] != "PASS" and "identity map" in str(res.get("reason"))]
                if wrong_side:
                    raise RuntimeError(f"a worker refused the wide checkpoint, so it is not under the wide switch: {wrong_side[0].get('reason')}")
                void = [(row, res) for row, res in zip(cells, results) if res["status"] != "PASS"]
                void_games = sum(row["games"] for row, _ in void)
                state["void_games"] += void_games
                state["duels"] += sum(row["games"] for row, res in zip(cells, results) if res["status"] == "PASS")
                if state["void_games"] > args.max_void_fraction * max(state["duels"] + state["void_games"], 96):
                    raise RuntimeError(f"Too many voided games: {state['void_games']}; last: {void[-1][1] if void else None}")
                passed = [(row, res, job) for row, res, job in zip(cells, results, jobs) if res["status"] == "PASS"]
                data = T.load_rollouts([job["rollout"] for _, res, job in passed if "rollout_sha256" in res])
                touched, rows_seen, learner_decisions = touching(data, rows)
                learn_start = time.perf_counter()
                block, opt_state, history = T.update_round(rows_step, block, opt_state, data, config, round_index, device)
                block_host = np.asarray(jax.device_get(block))
                if not np.isfinite(block_host).all():
                    raise RuntimeError("a trained row is not finite")
                learned = time.perf_counter()
                stem = output / f"checkpoint-{round_index + 1:04d}"
                sha = save(stem, block_host, ctx, {"round": round_index + 1, "duels": state["duels"]})
                opt_raw = flax.serialization.to_bytes(jax.device_get(opt_state))
                (output / f"optimizer-{round_index + 1:04d}.msgpack").write_bytes(opt_raw)
                current = {"stem": str(stem), "sha256": sha}
                league = state["league"]
                if (round_index + 1) % config.snapshot_every == 0:
                    league = [*league, current]
                previous_round = state["round"]
                state.update(round=round_index + 1, current=current, league=league,
                             optimizer_sha256=hashlib.sha256(opt_raw).hexdigest(),
                             seconds=state["seconds"] + time.perf_counter() - started)
                T.write_state(output, state)
                if (round_index + 1) % config.snapshot_every == 0 or round_index + 1 == config.rounds:
                    snapshot(output, round_index + 1, current, ctx)
                if previous_round > 0:
                    old = output / f"checkpoint-{previous_round:04d}"
                    if not any(member["stem"] == str(old) for member in league) and previous_round % 32 != 0:
                        for suffix in (".msgpack", ".json"):
                            old.with_suffix(suffix).unlink(missing_ok=True)
                    (output / f"optimizer-{previous_round:04d}.msgpack").unlink(missing_ok=True)
                saved = time.perf_counter()
                wins = {}
                total_decisions = 0
                for row, res, _ in passed:
                    total_decisions += res["counters"]["decisions"]
                    if row["opponent"] == "self":
                        continue
                    tally = wins.setdefault(row["opponent"], [0, 0, 0])
                    for duel in res["duels"]:
                        tally[0] += duel["winner"] == row["seat"]
                        tally[1] += duel["winner"] == 2
                        tally[2] += 1
                distances = row_distances(block_host, start, rows, reference)
                record = {"round": round_index + 1, "duels": state["duels"], "void_games": void_games,
                          "void_reasons": [res.get("reason") for _, res in void],
                          "learner_results": {k: {"wins": v[0], "draws": v[1], "games": v[2], "win_rate": round(v[0] / max(v[2], 1), 4)}
                                              for k, v in sorted(wins.items())},
                          "learner_decisions": learner_decisions, "decisions": total_decisions,
                          "learner_decisions_reading_a_trained_row": touched, "trained_rows_seen": rows_seen,
                          "rows": distances,
                          "rollout_sha256": [res.get("rollout_sha256") for _, res, _ in passed],
                          "params_sha256": sha, "optimizer_sha256": state["optimizer_sha256"],
                          "acting_seconds": round(collected - started, 2), "learning_seconds": round(learned - learn_start, 2),
                          "saving_seconds": round(saved - learned, 2), "wall_seconds": round(time.perf_counter() - started, 2),
                          "updates": sum(h["updates"] for h in history), "history": history}
                log.write(json.dumps(record) + "\n")
                if not args.keep_rollouts:
                    for _, _, job in passed:
                        Path(job["rollout"]).unlink(missing_ok=True)
                last = history[-1]
                print(f"round {round_index + 1}/{config.rounds} duels {state['duels']} "
                      f"{ {k: f'{v[0]}/{v[2]}' for k, v in wins.items()} } decisions {total_decisions} learner {learner_decisions} "
                      f"(trained row {touched}, rows seen {rows_seen}) act {collected - started:.1f}s learn {learned - learn_start:.1f}s "
                      f"({record['updates']}u, {len(history)} ep) H {last['entropy']:.3f} kl {last['approx_kl']:.4f} "
                      f"vmse {last['value_mse']:.3f} rows from start {distances['from_start']['median']:.4f}/{distances['from_start']['max']:.4f} "
                      f"from unknown {distances['from_unknown']['median']:.4f}"
                      + (f" from reference {distances['from_reference']['median']:.4f}" if reference is not None else "")
                      + f" void {void_games}", flush=True)
    finally:
        if pool:
            pool.close()


if __name__ == "__main__":
    main()
