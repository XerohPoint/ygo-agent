#!/usr/bin/env python3
"""The value head on the players' games: does it tell the winner before the last turns? A description; nothing is trained.

    JAX_PLATFORMS=cpu nice -n 19 .venv/bin/python tools/edison/players/value_describe.py --batch BATCH --rows OUT
        [--nets 1702,1703,1704] [--splits training,validation] [--out FILE]

--batch is the match_batch.py run the rows were written from, --rows player_rows.py's OUT. The design is
docs/edison-players-design.md, stage 0 item 3.

What is read. Each row is a decision of one player in a clean game, with what that player saw. The value head of each of
round 7's networks is run on the row in Python (test_player_rows.python_outputs, the forward pass the parity check holds
to the binary's own) and the three are averaged: the networks' estimate, from the acting player's side, between -1 and 1.
The game's winner is the log's: the player whose life points stay above 0 when the log ends by damage, else the player
who did not give up. A game whose log gives neither is left out and counted. Only the part files of the splits named are
opened; the exam part is not read unless --splits names it: this description informs a design choice, and the exam part
is kept for the measure after training. (test_player_rows.networks exports round 7's networks into the build folder as
the parity check does: the one thing this tool writes besides --out.)

The measure is separation: the chance that a winner's decision has a higher score than a loser's, ties counted half
(0.5: the score cannot tell them). It does not depend on how many of the decisions are the winner's, which a share of
"signs called right" would: the winner makes most of the last turn's decisions. It is given for four scores:
  the head         the networks' estimate
  card gap         the acting player's hand and field less the opponent's (public counts of the observation's global row)
  life point gap   the acting player's life points less the opponent's
  turn player      1 when the acting player is the turn player
The last three are things the head is given; they say how much of the head's separation is no more than counting.
Decisions are grouped by turns left: the game's last turn holding any decision of the script, less the decision's turn
(the log's own last turn would not do: a concession is often typed at the start of a turn in which nothing is played).
For each group: the four separations over its decisions, with 95% ranges from resampling the games; the mean estimate at
the winner's and at the loser's decisions and the winner's share of the decisions; and "within games", the mean over the
games in which both players decide in the group of the head's separation inside that game, which no difference between
games can make. The head's separation is also given by card-gap class (the other scores mean nothing inside one class).
Control: winner and loser swapped in a random half of the games, drawn CONTROL_DRAWS times; the head's separation over
all decisions must then centre on 0.5, and the spread of the draws says how far from 0.5 chance alone reaches.

The output holds totals only: no log line, no name of a player, no name of a game.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import player_rows as PR  # noqa: E402
import test_player_rows as TP  # noqa: E402

LEFT = ((0, 0, "the last turn"), (1, 1, "1 turn left"), (2, 3, "2 or 3 left"), (4, 6, "4 to 6 left"), (7, 99, "7 or more left"))
GAPS = ((-99, -3, "3 or more behind"), (-2, -1, "1 or 2 behind"), (0, 0, "level"), (1, 2, "1 or 2 ahead"), (3, 99, "3 or more ahead"))
SCORES = ("head", "card_gap", "life_point_gap", "turn_player")
RESAMPLES = 1000
CONTROL_DRAWS = 400
SEED = 109900200  # resampling and the control's draws only; no duel is played


def winner_of(folder):
    """(the log's winner as a seat, or None; the last turn in which the script holds a decision)."""
    report = json.loads((folder / "game1.report.json").read_text())
    seat_of = {report["first"]: 0, ("B" if report["first"] == "A" else "A"): 1}
    last = max(json.loads(line)["turn"] for line in (folder / "game1.decisions.jsonl").read_text().splitlines())
    if report.get("log_ends_by_damage"):
        alive = [x for x, lp in report["life_points"]["log_at_end"].items() if lp > 0]
        if len(alive) == 1:
            return seat_of[alive[0]], last
    gave_up = None
    for line in (folder / "game1.events.jsonl").read_text().splitlines():
        e = json.loads(line)
        if e["kind"] == "concede":
            gave_up = e["actor"]
    if gave_up is None:
        return None, last
    return 1 - seat_of[gave_up], last


def separation(score, won):
    """The chance a winner's decision scores above a loser's, ties counted half (the area under the ROC curve)."""
    a, b = score[won], score[~won]
    if not len(a) or not len(b):
        return None
    _, inverse, counts = np.unique(np.r_[a, b], return_inverse=True, return_counts=True)
    ranks = (np.cumsum(counts) - (counts - 1) / 2)[inverse]  # mean rank over ties
    return float((ranks[:len(a)].sum() - len(a) * (len(a) + 1) / 2) / (len(a) * len(b)))


def measures(scores, won, idx):
    """The separations of each score over the rows idx, and the head's means."""
    w = won[idx]
    out = {"decisions": int(len(idx))}
    if not len(idx):
        return out
    for name in SCORES:
        out[name] = separation(scores[name][idx], w)
    head = scores["head"][idx]
    out["winner_mean"] = float(head[w].mean()) if w.any() else None
    out["loser_mean"] = float(head[~w].mean()) if (~w).any() else None
    out["winner_share_of_decisions"] = float(w.mean())
    return out


def ranged(select, scores, won, game, rng):
    """measures over the selected rows, 95% ranges from resampling the games, and the head's separation within games."""
    out = measures(scores, won, np.nonzero(select)[0])
    games = np.unique(game[select])
    out["games"] = int(len(games))
    rows = {g: np.nonzero(select & (game == g))[0] for g in games}
    inside = [x for x in (separation(scores["head"][r], won[r]) for r in rows.values()) if x is not None]
    out["within_games"] = {"games": len(inside), "head": float(np.mean(inside)) if inside else None}
    if len(games) < 5:
        return out
    draws = {name: [] for name in SCORES}
    for _ in range(RESAMPLES):
        m = measures(scores, won, np.concatenate([rows[g] for g in rng.choice(games, len(games))]))
        for name in SCORES:
            if m.get(name) is not None:
                draws[name].append(m[name])
    out["range"] = {name: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for name, v in draws.items() if v}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", type=Path, required=True)
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--nets", default="1702,1703,1704")
    ap.add_argument("--splits", default="training,validation")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    splits = args.splits.split(",")
    paths, _ = PR.parts_of(args.rows.resolve())
    data = PR.load([p for p in paths if p.parent.name in splits])  # the other parts' files are not opened
    if not set(np.unique(data["split"]).tolist()) <= set(splits):
        raise SystemExit("a part file holds rows of another split")
    n = len(data["sizes"])
    info = TP.networks(args.nets.split(","))
    head = np.mean([TP.python_outputs(data, net["stem"], net["kept_params_sha256"])[1] for net in info.values()], axis=0)

    keys = [(str(e), int(m)) for e, m in zip(data["event"], data["match"])]
    known = {key: winner_of(args.batch.resolve() / key[0] / f"{key[1]:02d}") for key in sorted(set(keys))}
    number = {key: i for i, key in enumerate(sorted(known))}
    game = np.asarray([number[k] for k in keys])
    has = np.asarray([known[k][0] is not None for k in keys])
    won = np.asarray([known[k][0] == int(s) for k, s in zip(keys, data["seat"])])
    left = np.asarray([known[k][1] - int(t) for k, t in zip(keys, data["turn"])])
    # the global row: 0,1 and 2,3 the acting player's and the opponent's life points (high and low byte); 7 the acting player is the
    # turn player; 8..14 the acting player's Deck, hand, Monster Zones, Spell/Trap Zones, Graveyard, banished, Extra; 15..21 the opponent's
    g = data["global"].astype(np.int64)
    gap = g[:, 9] + g[:, 10] + g[:, 11] - g[:, 16] - g[:, 17] - g[:, 18]
    scores = {"head": head, "card_gap": gap.astype(np.float64),
              "life_point_gap": (g[:, 0] * 256 + g[:, 1] - g[:, 2] * 256 - g[:, 3]).astype(np.float64), "turn_player": g[:, 7].astype(np.float64)}

    rng = np.random.default_rng(SEED)
    out = {"rows": int(n), "splits": splits, "networks": sorted(info), "games": len(known),
           "games_with_no_winner_in_the_log": sum(1 for v in known.values() if v[0] is None),
           "estimate_range_seen": [float(head.min()), float(head.max())], "estimate_mean": float(head.mean()),
           "turns_left_below_zero": int(np.sum(left[has] < 0))}
    out["all"] = ranged(has, scores, won, game, rng)
    out["by_turns_left"] = {name: ranged(has & (left >= lo) & (left <= hi), scores, won, game, rng) for lo, hi, name in LEFT}
    by_gap = {}
    for lo, hi, name in GAPS:
        m = ranged(has & (gap >= lo) & (gap <= hi), scores, won, game, rng)
        by_gap[name] = {"decisions": m["decisions"], "games": m["games"], "head": m.get("head"), "head_range": m.get("range", {}).get("head"),
                        "winner_mean": m.get("winner_mean"), "loser_mean": m.get("loser_mean"), "within_games": m["within_games"]}
    out["head_by_card_gap"] = by_gap
    # control: winner and loser swapped in a random half of the games
    every = np.nonzero(has)[0]
    drawn = []
    for _ in range(CONTROL_DRAWS):
        flip = rng.permutation(len(known)) % 2 == 0
        drawn.append(separation(head[every], np.where(flip[game], ~won, won)[every]))
    out["control_winner_swapped_in_half_the_games"] = {"draws": CONTROL_DRAWS, "head_mean": float(np.mean(drawn)),
                                                       "head_range": [float(np.percentile(drawn, 2.5)), float(np.percentile(drawn, 97.5))]}

    text = json.dumps(out, indent=1)
    if args.out:
        PR.refuse_committed(args.out.resolve().parent)
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
