#!/usr/bin/env python3
"""Training rows from the players' games: at each decision a clean game's log establishes, what the acting player saw, the
options, and the option the player took, in the array form the search-distillation trainer reads.

    JAX_PLATFORMS=cpu nice -n 19 .venv/bin/python tools/edison/players/player_rows.py --batch DIR [--out DIR] [--workers 3]
        [--limit N] [--game EVENT/NN ...]

--batch is a match_batch.py OUT: index.jsonl and <EVENT>/<NN>/game1.* for each game. A game is taken when its index line
says "followed, life points equal throughout" and its replay check ended where the matcher did (replay OK or OVER,
replay_equal true), as agree_batch.py takes them. The design is docs/edison-players-design.md, stage 0 item 2.

Which decisions become rows. review.py's candidates, by its rule and its code (review.candidates): the kinds
select_idlecmd, select_battlecmd, select_chain, select_effectyn, select_card and select_tribute, whose evidence is in
review.ESTABLISHED ("line", "result", "only_follows"), with two distinct option rows or more, and not a prompt that
confirms the activation chosen just before. A decision labelled "inferred" (implied by a logging habit written out) or
"none" never becomes a row. Then, as agree_batch.py does with the same code, a candidate whose options merge into one
(copies of one card in one place, review.merge) is dropped and counted; so is a select_card that lets more than one card
be chosen (the decision field's maximum above 1), whose first pick follows the matcher's order, not the player's.

How a row is made. The game's whole script goes once through `edison_position rows` (the binary named by
EDISON_POSITION_BIN, default the one built for this tool: build/edison-players/bin/edison_position). At each candidate it
stops where `rank` would stand for that decision (the script up to the decision's `play`, review.script_upto) and gives
the acting seat's observation exactly as fill_observation hands it to the network: the production observation with
oppo_info off. The binary's privileged state at that point is used for checks only: its table hash must be the decision's
table_before, its option rows the decision's, its seat, message and turn the decision's, and the script's line at the
decision must be `play CHOSEN ROW` for the decision's chosen option (the table and options alone do not single out a
decision: a game can stand twice in one table with one set of options). Otherwise the game is left out whole, for one of
the causes in LEFT_OUT. The observation then goes through what distill.py's replay does to search games' observations:
obs.audit (with the production's num_options, legal_options and action_overflow, read by the binary beside the
observation), obs.normalize_history_turn, obs.pack and obs.remap_ids with the v2 identity map. So a row's arrays are the search rows' arrays, field for field and dtype for dtype.

Written into OUT (default /home/mada/ygo-agent/build/edison-players/rows; refused where a git repository would commit it,
since rows are derived from people's games):
  <part>/part-NNN.npz   part is exam, validation or training. Per decision: cards (N,W,45) uint8, n_rows int64, sizes
                        int64, hist (N,16,14) uint8, decision (N,12) int32, global (N,23) uint8, chosen int64 (the player's
                        option index), seat int64 (the acting seat), game int64 (the game's number in this run), turn int64,
                        event (the event code), match int64 (the match number), decision_index int64 (the decision's
                        index in game1.decisions.jsonl), part int64 (the first byte of sha256(event code) mod 4), split
                        (exam for 0, validation for 1, training for 2 and 3), kind (the decision's message, e.g.
                        select_idlecmd), evidence (line, result or only_follows), let_pass bool (a chain or yes/no
                        prompt the player let pass), chosen_shared int64 (0: the chosen option is alone in its merged
                        group; 1: it shares it with options whose cards' rows differ only in zone or Graveyard place; 2:
                        in more than that), unknown_card bool (a card mapped to the identity map's unknown row). Per option, flat in decision order as in
                        the search rows: actions (M,12) uint8, group int64 (the option's merged option in review.merge's
                        order, so copies of one card in one place share a number).
                        Fields of the search rows that come from a network or a search (greedy, value, compared, deals,
                        lead and the rest, net, opponent) are not here.
  report.json           the stamp (binary, this tool, review.py, identity map and code list, by sha256), each part's sha256
                        and rows, the games taken and left out (by cause), and counts: rows by part, kind and evidence;
                        decisions excluded before candidacy by reason; candidates dropped by reason; prompts let pass by
                        evidence; rows whose chosen option shares its group, and of those whose cards differ beyond the
                        zone or Graveyard place; rows with a card mapped to the unknown row.

Nothing from a log line, a player name or a hidden card is written: the arrays are the acting seat's own observation, and
the tracing fields are the event code, match number, decision index, turn and seat.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")
os.environ.setdefault("EDISON_POSITION_BIN", "/home/mada/ygo-agent/build/edison-players/bin/edison_position")
os.environ.setdefault("EDISON_POSITION_OUT", "/home/mada/ygo-agent/build/edison-players/position-out")

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "tools/edison/position"), str(ROOT / "tools/edison/learner")]
import review as RV  # noqa: E402
import obs as OBS  # noqa: E402

P = RV.P
decks = P.decks
OUT = Path("/home/mada/ygo-agent/build/edison-players/rows")
CLEAN = RV.CLEAN
SPLITS = {0: "exam", 1: "validation", 2: "training", 3: "training"}
ROWS_A_PART = 4096
MAX_OPTIONS = OBS.MAX_OPTIONS
PER_DECISION = ("n_rows", "sizes", "hist", "decision", "global", "chosen", "seat", "game", "turn", "event", "match", "decision_index", "part", "split",
                "kind", "evidence", "let_pass", "chosen_shared", "unknown_card")
PER_OPTION = ("actions", "group")


# ---------------------------------------------------------------------------------------------------------------- privacy
def committed_from(path):
    """True if some repository holds this path and does not ignore it (match_batch.committed_from, copied)."""
    path = Path(path).resolve()
    where = next(p for p in (path, *path.parents) if p.is_dir())
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=where, capture_output=True, text=True).stdout.strip()
    return bool(top) and subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=where, capture_output=True).returncode != 0


def refuse_committed(path):
    if committed_from(path):
        raise SystemExit(f"{path}: a git repository would commit this folder; rows from people's games stay out of every repository")


# ---------------------------------------------------------------------------------------------------------------- the split
def part_of(event):
    """The split is by tournament: the first byte of the SHA-256 of the event code, modulo 4."""
    return hashlib.sha256(event.encode()).digest()[0] % 4


def taken(batch):
    """The games a run takes, in (event, match) order: followed cleanly, with a replay check that ended where the matcher did."""
    index = [json.loads(x) for x in (Path(batch) / "index.jsonl").read_text().splitlines() if x.strip()]
    keep = [line for line in index if line.get("outcome") == CLEAN and line.get("replay") in ("OK", "OVER") and line.get("replay_equal") is True]
    return sorted(keep, key=lambda line: (line["event"], line["match"])), len(index)


# ---------------------------------------------------------------------------------------------------------------- the binary
_CACHE = {}


def tables():
    """The names, identity map and code count, once a process."""
    if not _CACHE:
        _CACHE["by_id"] = P.names_by_id()
        _CACHE["names"] = P.names_by_code()
        _CACHE["row_of"] = decks.load_identity()[1]
        _CACHE["n_codes"] = len(decks.card_metadata())
    return _CACHE


def observe_at(lines, cuts, scratch, tag):
    """`edison_position rows` on the whole script: {cut: {"state": ..., "obs": ...}}."""
    scratch.mkdir(parents=True, exist_ok=True)
    path = scratch / f"{tag}-{os.getpid()}.script"
    path.write_text("\n".join(lines) + "\n")
    original, copy, reg = P.prepare(path)
    try:
        argv = ["nice", "-n", "19", str(P.BIN), "rows", "--root", str(P.ROOT), "--registry", str(reg), *P.NO_NETS, "--script", str(copy),
                "--cuts", ",".join(str(c) for c in sorted(set(cuts)))]
        done = subprocess.run(argv, cwd=P.ROOT / "scripts", capture_output=True, text=True, timeout=1800)
    finally:
        copy.unlink(missing_ok=True)
        path.unlink(missing_ok=True)
    if done.returncode != 0:
        raise GameLeftOut(REFUSED)
    out = {}
    for line in done.stdout.splitlines():
        got = json.loads(line)
        out[got["cut"]] = got
    return out


class GameLeftOut(Exception):
    """A game none of whose rows are written: why, one of LEFT_OUT, in words that hold no log text."""


# Why a game is left out whole. Each is reached by a case in test_player_rows.py.
NOT_CLEAN = "the game's report is not a clean game with an equal replay check"
REFUSED = "the binary refused or failed on the script"
NOT_STANDING = "the script does not stand at a decision (table hash or options differ)"
OTHER_DECISION = "the script stands at another seat, kind of decision or turn"
OUT_OF_RANGE = "a decision's chosen option is out of range"
OTHER_PLAY = "the script's play at the decision's line is not the decision's chosen option"
LEFT_OUT = (NOT_CLEAN, REFUSED, NOT_STANDING, OTHER_DECISION, OUT_OF_RANGE, OTHER_PLAY)
# Why a candidate is dropped.
ONE_GROUP = "one merged option (copies of one card in one place)"
MULTI_PICK = "select_card with more than one card to choose: the first pick follows the matcher's order, not the player's"


# ---------------------------------------------------------------------------------------------------------------- one row
def raw_observation(o):
    """The binary's observation as the production module's arrays for one environment (OBS_KEYS), options padded to 256."""
    n = int(o["n_options"])
    field = lambda key, shape: np.frombuffer(bytes.fromhex(o[key]), dtype=np.uint8).reshape(shape).copy()  # noqa: E731
    if not 0 < n <= MAX_OPTIONS:
        raise OBS.ContractError("option count outside 1..256")
    actions = np.zeros((1, MAX_OPTIONS, 12), dtype=np.uint8)
    actions[0, :n] = field("actions", (n, 12))
    return {"cards_": field("cards", (1, OBS.MAX_ROWS, 41)), "global_": field("global", (1, 23)), "actions_": actions,
            "h_actions_": field("history", (1, 16, 14)), "decision_": np.asarray(o["decision"], dtype=np.int32).reshape(1, 12),
            "selection_": field("selection", (1, OBS.MAX_ROWS, 3))}, n


def encode(o, info):
    """One observation as the learner reads it: audited, history turns normalized, packed and identities remapped, as
    distill.replay does for a search game's observation. info is the production info the binary read beside it
    (num_options, legal_options, action_overflow), which the audit checks as it checks the module's."""
    t = tables()
    raw, n = raw_observation(o)
    counts = np.asarray([n])
    if int(info["num_options"]) != n:
        raise OBS.ContractError("num_options is not the observation's option count")
    OBS.audit(raw, counts, np.asarray([int(info["legal_options"])]), np.asarray([bool(info["action_overflow"])]), t["n_codes"])
    norm = dict(raw)
    norm["h_actions_"] = OBS.normalize_history_turn(raw["h_actions_"], raw["global_"])
    packed = OBS.pack(norm, counts)
    OBS.remap_ids(packed, t["row_of"][None, :])
    return {"cards": packed["cards"], "n_rows": packed["n_rows"].astype(np.int64), "actions": packed["actions"], "sizes": np.asarray([n], dtype=np.int64),
            "hist": packed["hist"], "decision": packed["decision"].astype(np.int32), "global": packed["global"]}


# ---------------------------------------------------------------------------------------------------------------- one game
def game_rows(folder, event, match, game, scratch):
    """(rows, counts) of one game. counts: excluded (before candidacy, by reason), dropped (candidates, by reason),
    candidates. Raises GameLeftOut when the script does not stand at a decision."""
    t = tables()
    try:
        g = RV.load(folder, 1)
    except SystemExit:
        raise GameLeftOut(NOT_CLEAN) from None
    ds = g["decisions"]
    if any(not 0 <= d["chosen"] < len(d["options"]) for d in ds):
        raise GameLeftOut(OUT_OF_RANGE)
    cands, excluded, _ = RV.candidates(ds, t["by_id"])
    counts = {"decisions": len(ds), "excluded": dict(excluded), "candidates": len(cands), "dropped": Counter()}
    if not cands:
        return [], counts
    cut = {k: len(RV.script_upto(g["lines"], ds[k]["line"])) for k in cands}
    seen = observe_at(g["lines"], cut.values(), scratch, f"{event}-{match}")
    part = part_of(event)
    rows = []
    for k in cands:
        d, got = ds[k], seen[cut[k]]  # the binary answers every cut or refuses
        st, o = got["state"], got.get("obs")
        rows_of = [x["row"] for x in d["options"]]
        # The table hash and options do not single a decision out (a game can stand twice in one table with one set of
        # options); the play at the decision's line, below, does.
        if st.get("status") != "OK" or o is None or st.get("table_hash") != d["table_before"] or [x["row"] for x in st["options"]] != rows_of \
                or o["actions"] != "".join(rows_of):
            raise GameLeftOut(NOT_STANDING)
        # Not the play count: a prompt with one option is played by the script and not recorded as a decision.
        if st["seat"] != d["seat"] or st["msg"] != d["msg"] or st["turn"] != d["turn"]:
            raise GameLeftOut(OTHER_DECISION)
        play = P.words(g["lines"][d["line"] - 1]) if 0 < d["line"] <= len(g["lines"]) else []
        if play != ["play", str(d["chosen"]), rows_of[d["chosen"]]] or any(P.words(x) for x in g["lines"][cut[k]:d["line"] - 1] if P.words(x)[:1] != ["seed"]):
            raise GameLeftOut(OTHER_PLAY)
        row, why = decision_row(st, o, got["info"])
        if row is None:
            counts["dropped"][why] += 1
            continue
        chosen_group = row["group"] == row["group"][d["chosen"]]
        row.update(let_pass=np.asarray([d["msg"] in RV.PROMPTS and did(rows_of[d["chosen"]]) in ("Cancel", "Pass")]),
                   chosen_shared=np.asarray([shared(row, chosen_group)], dtype=np.int64), unknown_card=np.asarray([has_unknown(row)]))
        row.update(chosen=np.asarray([d["chosen"]], dtype=np.int64), seat=np.asarray([d["seat"]], dtype=np.int64), game=np.asarray([game], dtype=np.int64),
                   turn=np.asarray([d["turn"]], dtype=np.int64), event=np.asarray([event]), match=np.asarray([int(match)], dtype=np.int64),
                   decision_index=np.asarray([k], dtype=np.int64), part=np.asarray([part], dtype=np.int64), split=np.asarray([SPLITS[part]]),
                   kind=np.asarray([d["msg"]]), evidence=np.asarray([d["evidence"]]))
        rows.append(row)
    return rows, counts


def did(row_hex):
    """What an option does, by its row (agree_batch.did): Cancel and Pass are a prompt let pass."""
    row = bytes.fromhex(row_hex)
    if row[5]:
        return "Finish selecting"
    if 0 < row[7] < len(P.RP.PHASES):
        return P.RP.PHASES[row[7]]
    if 0 < row[4] < len(P.RP.ACTS):
        return P.RP.ACTS[row[4]]
    return "Pass" if row[3] == 2 else "Choose"


SEQUENCE_COLUMN = 3  # a card row's zone or Graveyard place (ygopro.h _set_obs_card_)


def shared(row, chosen_group):
    """0: the chosen option is alone in its merged group. 1: it shares it with options whose cards' rows are the same but
    for the zone or Graveyard place. 2: the cards' rows differ in more than that (another copy that is not the same)."""
    at = np.nonzero(chosen_group)[0]
    if len(at) < 2:
        return 0
    cards = row["cards"][0, :, :41]
    pointed = [int(row["actions"][i, 0]) for i in at]
    keep = [c for c in range(41) if c != SEQUENCE_COLUMN]
    first = cards[pointed[0] - 1, keep] if pointed[0] else None
    for p in pointed[1:]:
        if (p == 0) != (pointed[0] == 0) or (p and not np.array_equal(cards[p - 1, keep], first)):
            return 2
    return 1


def has_unknown(row):
    """A card the networks do not know (mapped to the identity map's unknown row) in the row's cards, options or history."""
    unknown = len(tables()["row_of"]) - 1
    ids = lambda a, col: (a[..., col].astype(np.int64) << 8) + a[..., col + 1]  # noqa: E731
    n = int(row["n_rows"][0])
    return bool((ids(row["cards"][0, :n], 0) == unknown).any() or (ids(row["actions"], 1) == unknown).any() or (ids(row["hist"][0], 1) == unknown).any())


def decision_row(st, o, info):
    """(the row's arrays and its options' merged groups, None) or (None, why it is dropped). st is the binary's privileged
    state at the decision, used only to merge copies of one card in one place (review.merge, as agree_batch.py does)."""
    t = tables()
    if st["msg"] == "select_card" and int(o["decision"][5]) > 1:  # the selection's maximum (ygopro.h _set_obs_decision)
        return None, MULTI_PICK
    groups, _ = RV.merge([x["row"] for x in st["options"]], t["by_id"], RV.option_places(st, t["names"]))
    if len(groups) < 2:
        return None, ONE_GROUP
    group = np.zeros(len(st["options"]), dtype=np.int64)
    for n, x in enumerate(groups):
        group[x["indices"]] = n
    try:
        row = encode(o, info)
    except OBS.ContractError as error:
        return None, f"the observation breaks the contract: {error}"
    row["group"] = group
    return row, None


def game_task(task):
    folder, event, match, game, scratch = task
    try:
        rows, counts = game_rows(folder, event, match, game, Path(scratch))
        return event, match, rows, counts, None
    except GameLeftOut as why:
        return event, match, [], None, str(why)


# ---------------------------------------------------------------------------------------------------------------- files
def stack(rows):
    """Rows as one part's arrays: cards padded to the widest, per-decision fields stacked, per-option fields flat."""
    width = max(r["cards"].shape[1] for r in rows)
    cards = np.zeros((len(rows), width, 45), dtype=np.uint8)
    for i, r in enumerate(rows):
        cards[i, :r["cards"].shape[1]] = r["cards"][0]
    out = {"cards": cards}
    for key in PER_DECISION + PER_OPTION:
        out[key] = np.concatenate([r[key] for r in rows])
    return out


def save(rows, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + ".tmp")
    with scratch.open("wb") as handle:
        np.savez(handle, **stack(rows))
    scratch.replace(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(paths):
    """Parts as one set of arrays, with offsets over the flat per-option fields (as distill2_rows.load lays them out)."""
    parts = []
    for path in paths:
        with np.load(path) as data:
            parts.append({key: data[key] for key in data.files})
    width = max(p["cards"].shape[1] for p in parts)
    n = sum(len(p["sizes"]) for p in parts)
    cards = np.zeros((n, width, 45), dtype=np.uint8)
    at = 0
    for p in parts:
        cards[at:at + len(p["sizes"]), :p["cards"].shape[1]] = p["cards"]
        at += len(p["sizes"])
    out = {"cards": cards}
    for key in parts[0]:
        if key != "cards":
            out[key] = np.concatenate([p[key] for p in parts])
    out["offsets"] = np.r_[0, np.cumsum(out["sizes"])].astype(np.int64)
    return out


def parts_of(out):
    """The part files a report lists, each checked against its sha256."""
    out = Path(out)
    report = json.loads((out / "report.json").read_text())
    paths = []
    for name, entry in sorted(report["parts"].items()):
        path = out / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise SystemExit(f"{path} is not the file its report lists")
        paths.append(path)
    return paths, report


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stamp():
    return {"binary": str(P.BIN), "binary_sha256": sha(P.BIN), "player_rows_sha256": sha(__file__), "review_sha256": sha(Path(RV.__file__)),
            "position_sha256": sha(Path(P.__file__)), "obs_sha256": sha(Path(OBS.__file__)), "identity_sha256": decks.load_identity()[0],
            "codes_sha256": decks.load_codes()[0]}


# ---------------------------------------------------------------------------------------------------------------- the run
def run(batch, out, workers=3, limit=None, only=None, log=print):
    batch, out = Path(batch).resolve(), Path(out).resolve()
    refuse_committed(out)
    games, in_index = taken(batch)
    if only:
        games = [g for g in games if f"{g['event']}/{g['match']}" in only]
    if limit:
        games = games[:limit]
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("*/part-*.npz")) + [out / "report.json"]:
        old.unlink(missing_ok=True)
    scratch = P.OUT / "players-scripts"
    tasks = [(str(batch / g["event"] / g["match"]), g["event"], g["match"], n, str(scratch)) for n, g in enumerate(games)]
    by_split = {name: [] for name in ("exam", "validation", "training")}
    left_out, per_game = {}, []
    excluded, dropped = Counter(), Counter()
    candidates = decisions = 0
    with ProcessPoolExecutor(max(1, min(workers, 3))) as pool:
        for n, (event, match, rows, counts, why) in enumerate(pool.map(game_task, tasks), 1):
            key = f"{event}/{match}"
            if why:
                left_out[key] = why
            else:
                decisions += counts["decisions"]
                candidates += counts["candidates"]
                excluded.update(counts["excluded"])
                dropped.update(counts["dropped"])
                by_split[SPLITS[part_of(event)]].extend(rows)
                per_game.append({"game": key, "part": part_of(event), "split": SPLITS[part_of(event)], "decisions": counts["decisions"],
                                 "candidates": counts["candidates"], "rows": len(rows)})
            if n % 10 == 0 or n == len(tasks):
                log(f"{n} of {len(tasks)} games read, {len(left_out)} left out", flush=True)
    parts = {}
    for name, rows in by_split.items():
        for at in range(0, len(rows), ROWS_A_PART):
            chunk = rows[at:at + ROWS_A_PART]
            rel = f"{name}/part-{at // ROWS_A_PART:03d}.npz"
            parts[rel] = {"sha256": save(chunk, out / rel), "rows": len(chunk)}
    every = [r for rows in by_split.values() for r in rows]
    report = {"stamp": stamp(), "batch": str(batch), "games_in_index": in_index, "games_taken": len(games), "games_written": len(per_game),
              "games_left_out": left_out, "games_left_out_by_cause": dict(Counter(left_out.values())),
              "decisions": decisions, "candidates": candidates, "rows": len(every),
              "rows_by_split": {name: len(rows) for name, rows in by_split.items()},
              "games_by_split": dict(Counter(g["split"] for g in per_game)),
              "rows_by_kind": dict(Counter(str(r["kind"][0]) for r in every).most_common()),
              "rows_by_evidence": dict(Counter(str(r["evidence"][0]) for r in every).most_common()),
              "excluded_before_candidacy": dict(excluded.most_common()), "candidates_dropped": dict(dropped.most_common()),
              "prompts_let_pass_by_evidence": dict(Counter(str(r["evidence"][0]) for r in every if r["let_pass"][0]).most_common()),
              "prompts_answered_by_acting": sum(1 for r in every if str(r["kind"][0]) in RV.PROMPTS and not r["let_pass"][0]),
              "chosen_option_shares_its_group": sum(1 for r in every if r["chosen_shared"][0]),
              "of_those_cards_differ_beyond_the_zone_or_graveyard_place": sum(1 for r in every if r["chosen_shared"][0] == 2),
              "rows_with_a_card_mapped_to_the_unknown_row": sum(1 for r in every if r["unknown_card"][0]),
              "parts": parts, "games": per_game}
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--workers", type=int, default=3, help="games read at once, at most 3")
    ap.add_argument("--limit", type=int, help="the first N games taken")
    ap.add_argument("--game", action="append", help="EVENT/NN: only these games")
    args = ap.parse_args()
    report = run(args.batch, args.out, args.workers, args.limit, set(args.game or ()))
    print(json.dumps({k: v for k, v in report.items() if k not in ("games", "parts", "games_left_out")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
