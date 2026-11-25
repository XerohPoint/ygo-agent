#!/usr/bin/env python3
"""M4 evidence: can the networks' value head stand in for games when a deck changes by a few cards?

No game is played. For each version of each training list (the sensitivity study's), many duels are dealt and the
three networks' value at the first decision is read, in the deals where the list's player moves first: an opening hand
and nothing else. Two questions:

  1. Does the mean value fall when the deck is damaged, in step with the measured fall in win rate?
  2. Regressing value on which cards are in the hand gives each card a mark. Do the planted cards get the lowest?

Each version uses one pool of 64 duels seeded from 89820000 and reset 64 times, so every version sees the same deals.

  run       deal and evaluate (resumable per deck)
  analyze   the summary
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"

import argparse  # noqa: E402
import json  # noqa: E402
import multiprocessing  # noqa: E402
from pathlib import Path  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / "tools/edison/heldout"), str(ROOT / "tools/edison/search"), str(ROOT / "tools/edison/learner")]
import sensitivity as S  # noqa: E402
import attribution as A  # noqa: E402

OUT = S.OUT.parent / "critic"
REPORT = ROOT / "tests/edison/reports/m4-evidence-2026-11-17/critic.json"
SEED, DEALS, BATCH = 89820000, 4096, 64
OPPONENT = "g_vayu_turbo"  # never seen at the first decision: it only has to be a list


def evaluate(deck):
    """values[deal, network] at the first decision, and the hand, for one list in seat 0."""
    from obs import OBS_KEYS, audit, normalize_history_turn, pack
    path = OUT / f"{deck}.json"
    if path.exists():
        return deck
    nets, code = A.STATE["nets"], A.STATE["code"]
    values, hands = [], []
    # One pool, reset again and again: each reset deals fresh duels from the pool's seeded streams, the same for every
    # version of a list. A new pool per batch is never freed, and 64 of them per deck ran the first attempt out of memory.
    env = A.STATE["make_env"]({"seed": SEED, "deck0": deck, "deck1": OPPONENT}, BATCH)
    for _ in range(0, DEALS, BATCH):
        obs, info = env.reset()
        order = np.argsort(np.asarray(info["env_id"]))
        raw = {key: obs[key][order] for key in OBS_KEYS}
        counts = np.asarray(info["num_options"])[order]
        first = np.asarray(info["to_play"])[order] == 0  # the duel decides who goes first; keep the deals where this list does
        audit(raw, counts, np.asarray(info["legal_options"])[order], np.asarray(info["action_overflow"])[order], len(A.STATE["metadata"]))
        norm = dict(raw)
        norm["h_actions_"] = normalize_history_turn(raw["h_actions_"], raw["global_"])
        row = []
        for k in sorted(nets):
            packed = pack({key: norm[key].copy() for key in OBS_KEYS}, counts)
            row.append(nets[k].infer(packed)[1])
        values.append(np.stack(row, axis=1)[first])
        cards = raw["cards_"]
        for g in np.flatnonzero(first):
            mine = (cards[g, :, 2] == A.HAND) & (cards[g, :, 4] == A.MINE)
            ids = (cards[g, mine, 0].astype(np.int32) << 8) + cards[g, mine, 1]
            hands.append(sorted(code[int(i)] for i in ids if i))
    values = np.concatenate(values)
    path.write_text(json.dumps({"deck": deck, "dealt": DEALS, "values": np.round(values, 5).tolist(), "hands": hands}) + "\n")
    return deck


def run(workers):
    OUT.mkdir(parents=True, exist_ok=True)
    decks = [S.variant_name(name, level) for name in S.training() for level in S.LEVELS]
    with multiprocessing.get_context("spawn").Pool(workers, initializer=A.start) as pool:
        for n, deck in enumerate(pool.imap_unordered(evaluate, decks, chunksize=1)):
            pass
    print(json.dumps({"decks": len(decks), "deals_each": DEALS}))


def analyze():
    names = S.training()
    made, swaps = S.variants()
    measured = json.loads(S.REPORT.read_text())["per_list"]
    data = {(name, level): json.loads((OUT / f"{S.variant_name(name, level)}.json").read_text()) for name in names for level in S.LEVELS}
    mean = {key: float(np.mean(d["values"])) for key, d in data.items()}
    out = {"lists": len(names), "deals_per_version": DEALS, "mean_deals_kept_where_the_list_moves_first": round(float(np.mean([len(d["values"]) for d in data.values()])), 1), "hand_sizes": sorted({len(h) for d in data.values() for h in d["hands"]}),
           "value_is": "tanh output for the player to move, -1 to 1; half of a change is a change in win probability if the head were exact", "levels": {}}
    value_change, rate_change = [], []
    for level in S.LEVELS[1:]:
        dv = np.array([mean[n, level] - mean[n, "0"] for n in names])
        dr = np.array([measured[n][level] - measured[n]["0"] for n in names])
        se = np.array([np.sqrt(np.var(np.mean(data[n, level]["values"], axis=1)) / len(data[n, level]["values"]) + np.var(np.mean(data[n, "0"]["values"], axis=1)) / len(data[n, "0"]["values"])) for n in names])
        out["levels"][level] = {"mean_value_change": round(float(dv.mean()), 4), "half_of_it_as_win_rate": round(float(dv.mean() / 2), 4), "measured_win_rate_change": round(float(dr.mean()), 4),
                                "lists_whose_value_fell": int((dv < 0).sum()), "correlation_with_measured_change_across_lists": round(float(np.corrcoef(dv, dr)[0, 1]), 3),
                                "standard_error_of_one_lists_value_change": round(float(se.mean()), 4)}
        value_change += list(dv)
        rate_change += list(dr)
    out["correlation_of_value_change_with_measured_change_all_versions"] = round(float(np.corrcoef(value_change, rate_change)[0, 1]), 3)
    base = np.array([mean[n, "0"] for n in names])
    out["undamaged_lists_value_against_measured_score"] = round(float(np.corrcoef(base, [measured[n]["0"] for n in names])[0, 1]), 3)
    # card marks: least squares of value on how many copies of each card are in the hand
    summary = {}
    for level in ("d3", "k3"):
        lowest_k, lowest_5, total, chance, planted_marks, other_marks = 0, 0, 0, [], [], []
        per_list = {}
        for name in names:
            d = data[name, level]
            cards = sorted({c for h in d["hands"] for c in h})
            index = {c: i for i, c in enumerate(cards)}
            x = np.zeros((len(d["hands"]), len(cards)))
            for g, hand in enumerate(d["hands"]):
                for c in hand:
                    x[g, index[c]] += 1
            y = np.mean(d["values"], axis=1)
            beta = np.linalg.lstsq(np.column_stack([x - x.mean(0), np.ones(len(y))]), y, rcond=None)[0][:-1]
            planted = {new for _, new in swaps[name][level]}
            order = [c for _, c in sorted((beta[index[c]], c) for c in cards)]
            ranks = sorted(order.index(c) for c in planted if c in index)
            per_list[name] = {"planted_ranks_from_the_bottom": ranks, "cards": len(cards), "planted_marks": {str(c): round(float(beta[index[c]]), 4) for c in sorted(planted) if c in index}}
            lowest_k += sum(r < len(planted) for r in ranks)
            lowest_5 += sum(r < 5 for r in ranks)
            total += len(planted)
            chance.append(5 / len(cards))
            planted_marks += [float(beta[index[c]]) for c in planted if c in index]
            other_marks += [float(beta[index[c]]) for c in cards if c not in planted]
        summary[level] = {"planted_cards": total, "planted_among_the_lowest_k_where_k_is_the_number_planted": lowest_k, "planted_among_the_lowest_5": lowest_5,
                          "chance_share_in_lowest_5": round(float(np.mean(chance)), 3), "mean_mark_of_planted": round(float(np.mean(planted_marks)), 4),
                          "mean_mark_of_the_rest": round(float(np.mean(other_marks)), 4), "per_list": per_list}
    out["card_marks"] = summary
    REPORT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: (v if k != "card_marks" else {lv: {a: b for a, b in s.items() if a != "per_list"} for lv, s in v.items()}) for k, v in out.items()}, indent=1))
    for level in ("d3", "k3"):
        print(level, [v["planted_ranks_from_the_bottom"] for v in summary[level]["per_list"].values()])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "analyze"))
    parser.add_argument("--workers", type=int, default=15)
    args = parser.parse_args()
    run(args.workers) if args.command == "run" else analyze()


if __name__ == "__main__":
    main()
