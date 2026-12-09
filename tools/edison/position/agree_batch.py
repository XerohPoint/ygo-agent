#!/usr/bin/env python3
"""Over the cleanly followed games of a match_batch.py run: how often the networks' move is the player's.

    JAX_PLATFORMS=cpu nice -n 19 .venv/bin/python tools/edison/position/agree_batch.py --batch DIR --out DIR
        [--workers 4] [--round 7 | --net 1702=DIR --net 1703=DIR --net 1704=DIR]
        [--budget 64 --depth 48 --max-candidates 4] [--kinds select_idlecmd] [--limit N] [--table]
    ... agree_batch.py --compare OUT_A OUT_B     the same decisions under two sets of networks, B less A

--batch is match_batch.py's OUT: index.jsonl and <EVENT>/<NN>/game1.* for each game. A game is taken when its index line
says "followed, life points equal throughout" with a replay check that ended where the matcher did. Each taken game is
read in a process of its own (this tool with --game), so one game's failure is that game's and nothing else's: a game
in which any decision cannot be read (the script does not stand at it, a rank fails, the time runs out) is left out
whole and counted. A game already read with this stamp, from the same game files, is not read again. The design and
what the figures can and cannot say are in docs/edison-position-loader.md ("Do the networks play the players'
moves?"), written before the run.

The networks are a round's three (--round, exported as try_list.py does), or three given by --net K=DIR, each DIR a
directory with kept.msgpack, kept.json and a summary.json naming kept_params_sha256, as a training run or
rows_train.py writes a snapshot. Under tools/edison/wide/run.py the given networks are read with the wide map. They
are exported once, by the batch's own process, before any game.

For each game, the decisions are review.py's candidates, by its rule and its code: the kinds select_idlecmd,
select_battlecmd, select_chain, select_effectyn, select_card and select_tribute, established by the log (evidence line,
result or only_follows), with at least two merged options, and not a confirmation of the click just before. For each,
the state before it (read as the whole script goes once through a `serve` process of the game's own) must be the
decision's table hash and options; the script up to the decision is then ranked by the binary's `rank`, a process of
its own for each network in turn, whose options must be the decision's too: the policy over the options from the acting seat's own
observation, and a search from its view (budget 64 unless said; the opponent's list assumed known). Nothing privileged
reaches a network: `rank` gives it the observation production gives it. --workers is the number of games read at
once, each one process at a time.

Written into OUT (private, as --batch is: the scripts quote log lines, so a directory git would commit is refused):
  <EVENT>/<NN>/agree.json  one row a candidate: turn, phase, kind, evidence, the acting player's deck type, the merged
                           options in words with each one's mean probability, the player's option, the networks' top
                           (highest mean probability over the three networks), each network's own top, the search's top
                           (review.judge's vote), what the search could not deal, and the matcher's flags; and every
                           main-phase decision of the script that offers the Special Summon of Swap Frog.
  failures.json            the games left out, each with the last line of its error. Private.
  summary.json             the totals, with no log line, no name of a player and no name of a game: games, candidates,
                           and over the candidates the share where the networks' top is the player's, where the search's
                           top is, the mean probability the networks give the player's option, and what choosing among
                           the merged options at random would score (the mean of 1/options); each with the number of
                           games it comes from and a 95% range from resampling the games (no range under five games);
                           the same for the prompts the player let pass, the prompts the player answered by acting and
                           the player's other moves, by kind, by what the player did (Normal Summon, Activate, Cancel,
                           End turn and so on, from the option's row), by whether a card the networks do not know is
                           among the options, by whether either list holds such a card, by evidence, by the number of
                           options and by deck type; where they differ, counts of (kind, what the player did, what the
                           networks' top would do); at main-phase decisions, whether the player, the networks and the
                           search leave the Main Phase or go on, and the search's estimate of the player's move less
                           its estimate of the networks' top where they differ and both were searched; the Special Summon of Swap Frog from the hand; and the games left
                           out, by cause.
--table prints the totals of what OUT holds and reads nothing new.

--compare reads two OUT directories of the same batch and gives, over the decisions both hold, the second's figures
less the first's (the networks' top is the player's; the probability of the player's option), each with a range from
resampling the games, for all decisions, by part and by whether a list holds a card that the wide map knows and the v2 map does not; the
last line is the player's other moves in the games where a list holds such a card.

Seeds: the search of decision k of a game uses 105000000 + 4000 * (a number below 249 made from the game's event and
match) + k, in 105000000-105999999, allotted to this tool. Two games may share a number: the seed then only repeats a
random stream at another position. A second set of networks searches the same decisions on the same seeds. The policy
uses no seed.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
import collections  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import hashlib  # noqa: E402
import inspect  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import signal  # noqa: E402
from pathlib import Path  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import match_batch as MB  # noqa: E402
import review as RV  # noqa: E402

P = RV.P
if getattr(P.decks, "WIDE", False):
    # The loader's binary takes a registry of exactly 21 lists, two of which a game's own lists replace. Under the wide
    # switch the registry has 72; the 21 old ones serve here. The identity map stays the wide one.
    _added = {e["name"] for e in json.loads((HERE.parent / "wide/lists.json").read_text())["lists"]}
    _old = {k: v for k, v in P.decks.registry().items() if k not in _added}
    if len(_old) != 21:
        raise SystemExit("the wide registry does not hold the 21 old lists")
    P.decks.registry = lambda: dict(_old)
SEEDS = (105000000, 105999999)
PER_GAME = 4000
SWAP = "Special Summon Swap Frog"
PASSED, ACTED, OWN = "prompts the player let pass", "prompts the player answered by acting", "the player's other moves"


def did(row_hex):
    """What an option does, by its row: the act (Normal Summon, Activate, Cancel, ...), the phase it goes to, or a choice."""
    row = bytes.fromhex(row_hex)
    if row[5]:
        return "Finish selecting"
    if 0 < row[7] < len(P.RP.PHASES):
        return P.RP.PHASES[row[7]]
    if 0 < row[4] < len(P.RP.ACTS):
        return P.RP.ACTS[row[4]]
    return "Pass" if row[3] == 2 else "Choose"


MAPS = {"v2": HERE.parent / "learner/identity_v2.json", "wide": HERE.parent / "wide/identity_wide.json"}
LISTS = ("neither list holds one", "only the opponent's list holds one", "the player's own list holds one")


def unknown_in_lists(g, cards):
    """For each identity map, and each seat: how many different cards of its Main and Extra Deck the map does not know."""
    at = next(i for i, x in enumerate(g["lines"]) if P.words(x)[:1] == ["decks"])
    registry = P.decks.registry()
    lists = []
    for word in P.words(g["lines"][at])[1:]:
        zones = P.decks.parse_ydk(Path(word if word.endswith(".ydk") else registry[word]).read_text())
        lists.append({cards.cid.get(c) for c in set(zones["main"]) | set(zones["extra"])})
    out = {}
    for name, path in MAPS.items():
        known = {int(c) for c in json.loads(path.read_text())["known"]}
        out[name] = [sum(1 for c in one if c not in known) for one in lists]
    return out


def lists_known(r):
    return LISTS[2] if r["unknown_in_own_list"] else LISTS[1] if r["unknown_in_other_list"] else LISTS[0]


def lists_new(r):
    """By the cards the wide map knows and the v2 map does not."""
    return LISTS[2] if r["newly_known_in_own_list"] else LISTS[1] if r["newly_known_in_other_list"] else LISTS[0]


def part(r):
    if r["msg"] in RV.PROMPTS:
        return PASSED if r["player_did"] in ("Cancel", "Pass") else ACTED
    return OWN


def swap_offers(ds):
    """Every main-phase decision of the script that offers the Special Summon of Swap Frog, whatever its evidence."""
    out = []
    for d in ds:
        at = [i for i, o in enumerate(d["options"]) if o.get("words") == SWAP] if d["msg"] == "select_idlecmd" else []
        if at:
            out.append({"turn": d["turn"], "seat": d["seat"], "taken": d["chosen"] in at, "established": d["evidence"] in RV.ESTABLISHED})
    return out


# ---------------------------------------------------------------------------------------------------------------- the networks
class Nets:
    """A set of exported networks, as the batch's own process recorded it; ranks one network at a time."""

    def __init__(self, config, budget, depth, max_candidates):
        P.sc.use_code_list_v2(config["params"], Path(config["net_dir"]), config["id_row"])
        self.nets = list(config["names"])
        self.options = ["--budget", str(budget), "--depth", str(depth), "--max-candidates", str(max_candidates)]

    def __call__(self, script, search_seed):
        original, copy, reg = P.prepare(script)
        common = ["--codes-sha", P.sc.CODES_SHA, *P.sc.CODE_ARGS, *self.options, "--search-seed", str(search_seed)]
        return {net: P.run("rank", original, copy, reg, [*P.sc.net_args([net]), *common], nice=True) for net in self.nets}


def export_nets(args, here):
    """Export the round's networks, or the given ones, and return what a game's process needs to use them."""
    if args.net:
        from export_net import export
        given = dict(x.split("=", 1) for x in args.net)
        if sorted(given) != sorted(P.T.B.OPTIMIZERS) or len(given) != len(args.net):
            raise SystemExit(f"one --net for each of {', '.join(P.T.B.OPTIMIZERS)}")
        here.mkdir(parents=True, exist_ok=True)
        params, rows, source = {}, set(), {}
        for k, where in sorted(given.items()):
            source[k] = json.loads((Path(where) / "summary.json").read_text())["kept_params_sha256"]
            made = export(str(Path(where) / "kept"), here / f"gauntlet-9{k}.ednet", source[k])
            params[f"n9{k}"] = made["params_sha256"]
            rows.add(made["id_row_sha256"])
        if len(rows) != 1:
            raise SystemExit("the networks carry different identity maps")
        return {"names": sorted(params), "params": params, "net_dir": str(here), "id_row": rows.pop(), "source": source,
                "map": "wide" if getattr(P.decks, "WIDE", False) else "v2"}
    if getattr(P.decks, "WIDE", False):
        raise SystemExit("a round's networks carry the v2 map: under the wide switch give the networks with --net")
    P.T.native(P.OUT / f"nets-round{args.round}", args.round)
    names = [f"n{P.T.L.NUMBER[args.round]}{k}" for k in P.T.B.OPTIMIZERS]
    return {"names": names, "params": {n: P.sc.PARAMS_SHA[n] for n in names}, "net_dir": str(P.sc.NET_DIR), "id_row": P.sc.CODE_ARGS[-1],
            "source": {"round": args.round}, "map": "v2"}


def stamp(args, config):
    """What a game's rows turn on besides the game's own files: the code that reads a game, the tools it calls, the
    binary, the database, the code list, the identity map, the networks and the search's settings."""
    h = hashlib.sha256()
    for part_ in (read_game, states_at, did, unknown_in_lists, swap_offers, Nets):
        h.update(inspect.getsource(part_).encode())
    for path in (HERE / "review.py", HERE / "position.py", Path(P.RP.__file__), Path(P.BIN), Path(P.decks.DB), Path(P.decks.CODES_V2), Path(P.decks.IDENTITY)):
        data = Path(path).read_bytes()
        h.update(Path(path).name.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    h.update(json.dumps([config["names"], config["params"], config["id_row"]], sort_keys=True).encode())
    kinds = "" if args.kinds == ",".join(RV.KINDS) else "-" + args.kinds.replace("select_", "").replace(",", "+")
    return f"{h.hexdigest()[:16]}-b{args.budget}-d{args.depth}-c{args.max_candidates}{kinds}"


def game_sha(folder):
    """The game's own files, as the matcher wrote them."""
    h = hashlib.sha256()
    for name in ("game1.decisions.jsonl", "game1.script", "game1.report.json", "game1-seat0.ydk", "game1-seat1.ydk"):
        path = Path(folder) / name
        h.update(name.encode() + b"\0" + (path.read_bytes() if path.exists() else b"absent"))
    return h.hexdigest()


def seed_base(event, match):
    return SEEDS[0] + PER_GAME * (int(hashlib.sha256(f"{event}/{match}".encode()).hexdigest()[:8], 16) % 249)


# ---------------------------------------------------------------------------------------------------------------- one game
def states_at(g, out, cuts):
    """The whole script through one `serve` process, op by op: the state it stands in before each cut (a number of
    script lines). The same states as replaying each cut's lines alone, in one pass."""
    path = out / "scripts" / f"whole-{os.getpid()}.script"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(g["lines"]) + "\n")
    original, copy, reg = P.prepare(path)
    states = {}
    try:
        with P.Serve(reg) as s:
            for n, x in enumerate(copy.read_text().splitlines()):
                if n in cuts:
                    states[n] = s("state")
                if n >= max(cuts):
                    break
                if P.words(x):
                    answer = s(" ".join(P.words(x)))
                    if not answer.get("ok"):
                        raise SystemExit(f"{original}: serve refused '{x}': {answer}")
    finally:
        copy.unlink(missing_ok=True)
        path.unlink(missing_ok=True)
    return states


def read_game(args):
    """The rows of one game, into --out-game/agree.json."""
    t0 = time.time()
    out = args.out_game.resolve()
    RV.refuse_tracked(out)
    out.mkdir(parents=True, exist_ok=True)
    mine = game_sha(args.game)
    g = RV.load(args.game, 1)
    ds = g["decisions"]
    if len(ds) >= PER_GAME:
        raise SystemExit("more decisions than a game's search seeds")
    types = dict(zip("AB", (None if t == "None" else t for t in args.types.split("|"))))
    by_id, names = P.names_by_id(), P.names_by_code()
    cands, excluded, _ = RV.candidates(ds, by_id)
    kinds = args.kinds.split(",")
    excluded["a kind this run does not read"] += sum(ds[k]["msg"] not in kinds for k in cands)
    cands = [k for k in cands if ds[k]["msg"] in kinds]
    unknown = unknown_in_lists(g, RV.M.Cards())
    config = json.loads(args.nets_config.read_text())
    ranker = Nets(config, args.budget, args.depth, args.max_candidates)
    mine_map, new = unknown[config["map"]], [a - b for a, b in zip(unknown["v2"], unknown["wide"])]
    rows = []
    cut = {k: len(RV.script_upto(g["lines"], ds[k]["line"])) for k in cands}
    states = states_at(g, out, set(cut.values())) if cands else {}
    for k in cands:
        d = ds[k]
        # A name of this process's own: the run copy position.py makes is named by the script's name and text.
        script = out / "scripts" / f"decision-{k:03d}-{os.getpid()}.script"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("\n".join(g["lines"][:cut[k]]) + "\n")
        _, copy, _ = P.prepare(script)
        try:
            st = states[cut[k]]
            if st.get("table_hash") != d["table_before"] or [o["row"] for o in st["options"]] != [o["row"] for o in d["options"]]:
                raise SystemExit(f"decision {k}: the script does not stand at the decision (table hash or options differ)")
            groups, _ = RV.merge([o["row"] for o in d["options"]], by_id, RV.option_places(st, names))
            if len(groups) < 2:
                excluded["one merged option (copies of one card in one place)"] += 1
                continue
            ranked = ranker(script, args.seed_base + k)
            for net, r in ranked.items():
                if r.get("status") != "OK" or [o["row"] for o in r["options"]] != [o["row"] for o in d["options"]]:
                    raise SystemExit(f"decision {k}: rank by {net} did not stand at the decision's options")
                if r.get("net_errors"):
                    raise SystemExit(f"decision {k}: rank by {net} reports a network error")
        finally:
            copy.unlink(missing_ok=True)
            script.unlink(missing_ok=True)
        j = RV.judge(ranked, groups)
        does = {x["letter"]: did(d["options"][x["indices"][0]]["row"]) for x in groups}
        wins = {x["option"]: x["mean_win"] for x in j["search_ranking"]}  # an option's estimate, the mean over the networks that searched it
        rows.append({"decision": k, "turn": d["turn"], "phase": d["phase"], "seat": d["seat"], "msg": d["msg"], "evidence": d["evidence"],
                     "type": types.get(d["player"]), "player": RV.group_of(groups, d["chosen"]), "network_top": j["network_top"],
                     "search_top": j["search_top"], "player_did": does[RV.group_of(groups, d["chosen"])], "network_did": does[j["network_top"]],
                     "search_did": does[j["search_top"]],
                     "each_network_top": [n["network_choice"] for n in j["networks"].values()],
                     "options": [{"letter": x["letter"], "words": x["words"], "copies": len(x["indices"]), "probability": j["mean_probability"][x["letter"]],
                                  "search_win": wins.get(x["letter"])} for x in groups],
                     "involves_unknown_card": d["involves_unknown_card"], "unknown_in_own_list": mine_map[d["seat"]],
                     "unknown_in_other_list": mine_map[1 - d["seat"]], "newly_known_in_own_list": new[d["seat"]],
                     "newly_known_in_other_list": new[1 - d["seat"]], "list_assumed": d["list_assumed"], "forced_by_log": d["forced_by_log"],
                     "think_seconds": d["think_seconds"],
                     "search": {x: sum(r.get(x, 0) for r in ranked.values()) for x in ("rollouts", "deals_ok", "deals_refused", "worlds_void", "truncated")}})
    if (out / "scripts").exists() and not any((out / "scripts").iterdir()):
        (out / "scripts").rmdir()
    result = {"stamp": args.stamp, "game_sha256": mine, "decisions": len(ds), "candidates": len(rows), "excluded": dict(excluded), "networks": ranker.nets,
              "seconds": round(time.time() - t0, 1), "swap_frog_offers": swap_offers(ds), "rows": rows}
    P.publish(out / "agree.json", json.dumps(result, indent=1) + "\n")
    return 0


# ---------------------------------------------------------------------------------------------------------------- the totals
RESAMPLES = 2000
FEW = 5  # under this many games a range from resampling them says nothing, and none is given
NAMES = ("networks_top_is_the_players", "search_top_is_the_players", "probability_of_the_players_option", "choosing_at_random")


def measures(rows):
    """Sums over candidate rows: (candidates, networks' top is the player's, the search's top is, probability of the
    player's option, 1/options)."""
    out = np.zeros(5)
    for r in rows:
        p = next(o["probability"] for o in r["options"] if o["letter"] == r["player"])
        out += (1, r["network_top"] == r["player"], r["search_top"] == r["player"], p, 1 / len(r["options"]))
    return out


def resampled(sums, rng):
    """Sums of the games drawn again with replacement, RESAMPLES times; draws with no row are dropped."""
    draws = sums[rng.integers(0, len(sums), size=(RESAMPLES, len(sums)))].sum(axis=1)
    return draws[draws[:, 0] > 0]


def shares(by_game, keep, rng):
    """The four shares over the rows keep() takes, each with a 95% range from resampling the games that have such rows."""
    sums = np.array([measures([r for r in rows if keep(r)]) for rows in by_game])
    sums = sums[sums[:, 0] > 0] if len(sums) else sums
    if not len(sums):
        return {"candidates": 0}
    total = sums.sum(axis=0)
    draws = resampled(sums, rng) if len(sums) >= FEW else None
    out = {"candidates": int(total[0]), "games": len(sums)}
    for i, name in enumerate(NAMES, 1):
        out[name] = {"share": float(total[i] / total[0]),
                     "range": [float(x) for x in np.percentile(draws[:, i] / draws[:, 0], [2.5, 97.5])] if draws is not None else None}
    return out


def swap_frog(games, rng):
    """The Special Summon of Swap Frog from the hand, where a main-phase decision offers it: over every such decision
    of the scripts, and over the candidates, which alone were ranked."""
    offers = [g.get("swap_frog_offers", []) for g in games]
    flat = [o for g in offers for o in g]
    turns = [{(o["turn"], o["seat"]) for o in g} for g in offers]
    turns_taken = [{(o["turn"], o["seat"]) for o in g if o["taken"]} for g in offers]
    sums = []
    given, given_taken, given_passed = [], [], []
    for g in games:
        n = taken = top = 0
        for r in g["rows"]:
            option = next((o for o in r["options"] if o["words"] == SWAP), None) if r["msg"] == "select_idlecmd" else None
            if option is None:
                continue
            took = r["player"] == option["letter"]
            n, taken, top = n + 1, taken + took, top + (r["network_top"] == option["letter"])
            given.append(option["probability"])
            (given_taken if took else given_passed).append(option["probability"])
        sums.append((n, taken, top))
    sums = np.array([x for x in sums if x[0]], dtype=float).reshape(-1, 3)
    mean = lambda x: float(np.mean(x)) if x else None  # noqa: E731
    out = {"every_main_phase_decision_that_offers_it": {
               "games": sum(1 for g in offers if g), "decisions": len(flat), "taken": sum(o["taken"] for o in flat),
               "taken_and_established": sum(o["taken"] and o["established"] for o in flat),
               "not_taken_and_established": sum(not o["taken"] and o["established"] for o in flat),
               "turns_of_a_player": sum(len(t) for t in turns), "turns_in_which_it_was_taken": sum(len(t) for t in turns_taken)},
           "candidates": {"games": len(sums), "offered": int(sums[:, 0].sum()), "taken_by_the_player": int(sums[:, 1].sum()),
                          "the_networks_top": int(sums[:, 2].sum()), "mean_probability_the_networks_give_it": mean(given),
                          "when_the_player_took_it": mean(given_taken), "when_the_player_did_not": mean(given_passed)}}
    if len(sums) >= FEW:
        draws = resampled(sums, rng)
        for name, i in (("taken_by_the_player", 1), ("the_networks_top", 2)):
            out["candidates"][f"{name}_share_range"] = [float(x) for x in np.percentile(draws[:, i] / draws[:, 0], [2.5, 97.5])]
    return out


STOPS = ("End turn", "Go to Battle Phase")


def stop_or_go_on(rows, who="network_did", name="the networks"):
    """Main-phase decisions: does the player leave the Main Phase (end the turn or go to the Battle Phase), and would
    the networks' top (or the search's)?"""
    out = collections.Counter()
    for r in rows:
        if r["msg"] == "select_idlecmd" and who in r:
            out[("the player leaves the Main Phase" if r["player_did"] in STOPS else "the player goes on") + ", "
                + (f"{name} would leave" if r[who] in STOPS else f"{name} would go on")] += 1
    return dict(out)


def search_judgment(by_game, rng):
    """Main-phase decisions where the networks' top is not the player's move and the search tried both: the search's
    estimate of the player's move less its estimate of the networks' top, in points of winning chance; and how often
    the player's move has the higher estimate."""
    out = {}
    for name, leaves in (("the player leaves the Main Phase", True), ("the player goes on", False)):
        sums = []
        for rows in by_game:
            n = total = higher = unsearched = 0
            for r in rows:
                if r["msg"] != "select_idlecmd" or (r["player_did"] in STOPS) != leaves or r["network_top"] == r["player"]:
                    continue
                win = {o["letter"]: o.get("search_win") for o in r["options"]}
                if win[r["player"]] is None or win[r["network_top"]] is None:
                    unsearched += 1
                    continue
                n, total, higher = n + 1, total + win[r["player"]] - win[r["network_top"]], higher + (win[r["player"]] > win[r["network_top"]])
            sums.append((n, total, higher, unsearched))
        sums = np.array(sums, dtype=float).reshape(-1, 4)
        not_tried = int(sums[:, 3].sum())
        sums = sums[sums[:, 0] > 0]
        if not len(sums):
            out[name] = {"decisions": 0, "one_of_the_two_not_searched": not_tried}
            continue
        total = sums.sum(axis=0)
        draws = resampled(sums, rng) if len(sums) >= FEW else None
        out[name] = {"decisions": int(total[0]), "games": len(sums), "one_of_the_two_not_searched": not_tried,
                     "players_move_less_networks_top": {"mean": float(total[1] / total[0]),
                                                        "range": [float(x) for x in np.percentile(draws[:, 1] / draws[:, 0], [2.5, 97.5])] if draws is not None else None},
                     "players_move_has_the_higher_estimate": {"share": float(total[2] / total[0]),
                                                              "range": [float(x) for x in np.percentile(draws[:, 2] / draws[:, 0], [2.5, 97.5])] if draws is not None else None}}
    return out


def summary(games):
    """games: {key: agree.json's content}. Counts and shares only."""
    ordered = [g for _, g in sorted(games.items())]
    by_game = [g["rows"] for g in ordered]
    rng = np.random.default_rng(SEEDS[0])
    rows = [r for g in by_game for r in g]
    kind_of = lambda r: r["type"] or "not named"  # noqa: E731
    types = [t for t, _ in collections.Counter(kind_of(r) for r in rows).most_common(10)]
    width = lambda r: "2" if len(r["options"]) == 2 else "3 or 4" if len(r["options"]) <= 4 else "5 or more"  # noqa: E731
    excluded = sum((collections.Counter(g["excluded"]) for g in ordered), collections.Counter())
    search = collections.Counter()
    for r in rows:
        search.update(r.get("search") or {})
    return {"games": len(by_game), "decisions": sum(g["decisions"] for g in ordered), "excluded": dict(excluded),
            "all": shares(by_game, lambda r: True, rng),
            "by_part": {name: shares(by_game, lambda r, name=name: part(r) == name, rng) for name in (PASSED, ACTED, OWN)},
            "by_what_the_player_did": {a: shares(by_game, lambda r, a=a: r["player_did"] == a, rng)
                                       for a, _ in collections.Counter(r["player_did"] for r in rows).most_common()},
            "where_they_differ": [{"kind": k, "the_player": a, "the_networks_top": b, "decisions": n} for (k, a, b), n in collections.Counter(
                (r["msg"], r["player_did"], r["network_did"]) for r in rows if r["network_top"] != r["player"]).most_common(25)],
            "main_phase_stop_or_go_on": stop_or_go_on(rows),
            "main_phase_stop_or_go_on_by_the_search": stop_or_go_on(rows, "search_did", "the search"),
            "main_phase_the_searchs_judgment": search_judgment(by_game, rng),
            "by_kind": {m: shares(by_game, lambda r, m=m: r["msg"] == m, rng) for m in RV.KINDS},
            "by_whether_a_card_the_networks_do_not_know_is_involved": {str(f): shares(by_game, lambda r, f=f: r["involves_unknown_card"] == f, rng) for f in (False, True)},
            "by_whether_a_list_holds_a_card_the_networks_do_not_know": {w: shares(by_game, lambda r, w=w: lists_known(r) == w, rng) for w in LISTS},
            "by_evidence": {e: shares(by_game, lambda r, e=e: r["evidence"] == e, rng) for e in RV.ESTABLISHED},
            "by_number_of_options": {w: shares(by_game, lambda r, w=w: width(r) == w, rng) for w in ("2", "3 or 4", "5 or more")},
            "by_deck_type_of_the_player": {t: shares(by_game, lambda r, t=t: kind_of(r) == t, rng) for t in types},
            "all_three_networks_top_is_the_players": sum(all(x == r["player"] for x in r["each_network_top"]) for r in rows),
            "search_top_is_the_networks_top": sum(r["search_top"] == r["network_top"] for r in rows),
            "search_totals": dict(search),
            "special_summon_of_swap_frog_from_the_hand": swap_frog(ordered, rng)}


def cause(why):
    """A failure's class, for the summary: no text of the error."""
    for mark, name in (("timed out", "timed out"), ("does not stand at the decision", "the script does not stand at a decision"),
                       ("did not stand", "a rank does not stand at a decision"), ("network error", "a rank reports a network error"),
                       ("serve died", "the engine's process ended"), ("REFUSED", "the engine refused a line"), ("the report says", "the game is not one to read")):
        if mark in why:
            return name
    return "other"


def cell(x, k, signed=False):
    """A share in points with its range; a difference (signed) with two decimals."""
    f = "+6.2f" if signed else "5.1f"
    if x[k]["range"] is None:
        return f"{100 * x[k]['share']:{f}} (few games)"
    return f"{100 * x[k]['share']:{f}} ({100 * x[k]['range'][0]:{f[0] if signed else ''}.{f[-2]}f} to {100 * x[k]['range'][1]:{f[0] if signed else ''}.{f[-2]}f})"


def show(s):
    def line(name, x):
        if not x.get("candidates"):
            return f"  {name:38s} none"
        return (f"  {name:38s} {x['candidates']:6d} in {x['games']:3d} games  networks {cell(x, NAMES[0])}  search {cell(x, NAMES[1])}  "
                f"probability {cell(x, NAMES[2])}  at random {cell(x, NAMES[3])}")

    print(f"{s['games']} games, {s['decisions']} decisions; excluded {s['excluded']}")
    print(line("all candidates", s["all"]))
    for title in ("by_part", "by_what_the_player_did", "by_kind", "by_whether_a_card_the_networks_do_not_know_is_involved",
                  "by_whether_a_list_holds_a_card_the_networks_do_not_know", "by_evidence", "by_number_of_options", "by_deck_type_of_the_player"):
        print(title.replace("_", " "))
        for name, x in s[title].items():
            print(line(name, x))
    print("where they differ (kind, the player, the networks' top): " + "; ".join(
        f"{x['decisions']} {x['kind'][7:]} {x['the_player']} / {x['the_networks_top']}" for x in s["where_they_differ"][:12]))
    print("main phase:", json.dumps(s["main_phase_stop_or_go_on"]))
    print("main phase, the search:", json.dumps(s["main_phase_stop_or_go_on_by_the_search"]))
    print("main phase, the search's judgment:", json.dumps(s["main_phase_the_searchs_judgment"]))
    print("all three networks' top is the player's:", s["all_three_networks_top_is_the_players"], " search top is the networks' top:", s["search_top_is_the_networks_top"])
    print("search:", json.dumps(s["search_totals"]))
    print("Special Summon of Swap Frog from the hand:", json.dumps(s["special_summon_of_swap_frog_from_the_hand"], indent=1))


# ---------------------------------------------------------------------------------------------------------------- two sets
def held_games(out):
    """{EVENT/NN: agree.json} of an OUT directory, each with the stamp its summary names."""
    out = Path(out)
    mark = json.loads((out / "summary.json").read_text())["stamp"]
    games = {}
    for path in sorted(out.glob("*/*/agree.json")):
        got = json.loads(path.read_text())
        if got.get("stamp") == mark:
            games[f"{path.parent.parent.name}/{path.parent.name}"] = got
    return games


def compare(first, second):
    """Over the decisions both hold, the second's figures less the first's, with ranges from resampling the games."""
    a, b = held_games(first), held_games(second)
    both = sorted(set(a) & set(b))
    wrong = [k for k in both if a[k]["game_sha256"] != b[k]["game_sha256"]]
    if wrong:
        raise SystemExit(f"{len(wrong)} games were read from different game files in the two")
    rng = np.random.default_rng(SEEDS[0] + 1)
    pairs = []  # a game: [(row of the first, row of the second)]
    for k in both:
        mine = {r["decision"]: r for r in b[k]["rows"]}
        pairs.append([(r, mine[r["decision"]]) for r in a[k]["rows"] if r["decision"] in mine and mine[r["decision"]]["player"] == r["player"]])
    prob = lambda r: next(o["probability"] for o in r["options"] if o["letter"] == r["player"])  # noqa: E731

    def figures(keep):
        sums = np.array([[sum(1 for x, y in g if keep(x)), sum((y["network_top"] == y["player"]) - (x["network_top"] == x["player"]) for x, y in g if keep(x)),
                          sum(prob(y) - prob(x) for x, y in g if keep(x)), sum(x["network_top"] == x["player"] for x, y in g if keep(x)),
                          sum(prob(x) for x, y in g if keep(x)), sum(x["network_top"] != y["network_top"] for x, y in g if keep(x))] for g in pairs], dtype=float).reshape(-1, 6)
        sums = sums[sums[:, 0] > 0]
        if not len(sums):
            return {"decisions": 0}
        total = sums.sum(axis=0)
        draws = resampled(sums, rng) if len(sums) >= FEW else None
        out = {"decisions": int(total[0]), "games": len(sums), "the_first": {"networks_top_is_the_players": float(total[3] / total[0]),
                                                                              "probability_of_the_players_option": float(total[4] / total[0])},
               "the_two_tops_differ": int(total[5])}
        for i, name in ((1, "networks_top_is_the_players"), (2, "probability_of_the_players_option")):
            out[name] = {"share": float(total[i] / total[0]),
                         "range": [float(x) for x in np.percentile(draws[:, i] / draws[:, 0], [2.5, 97.5])] if draws is not None else None}
        return out

    return {"games_in_both": len(both), "games_only_in_the_first": len(set(a) - set(b)), "games_only_in_the_second": len(set(b) - set(a)),
            "all": figures(lambda r: True),
            "by_part": {name: figures(lambda r, name=name: part(r) == name) for name in (PASSED, ACTED, OWN)},
            "by_whether_a_list_holds_a_card_only_the_wide_map_knows": {w: figures(lambda r, w=w: lists_new(r) == w) for w in LISTS},
            "the_players_other_moves_by_the_same": {w: figures(lambda r, w=w: part(r) == OWN and lists_new(r) == w) for w in LISTS},
            "the_players_other_moves_where_a_list_holds_one": figures(lambda r: part(r) == OWN and lists_new(r) != LISTS[0])}


def show_compare(c):
    def line(name, x):
        if not x.get("decisions"):
            return f"  {name:38s} none"
        return (f"  {name:38s} {x['decisions']:6d} in {x['games']:3d} games  networks' top is the player's {100 * x['the_first'][NAMES[0]]:5.1f}, the second less the first "
                f"{cell(x, NAMES[0], True)}  probability {100 * x['the_first'][NAMES[2]]:5.1f}, {cell(x, NAMES[2], True)}  tops differ {x['the_two_tops_differ']}")

    print(f"{c['games_in_both']} games in both, {c['games_only_in_the_first']} only in the first, {c['games_only_in_the_second']} only in the second")
    print(line("all decisions", c["all"]))
    for title in ("by_part", "by_whether_a_list_holds_a_card_only_the_wide_map_knows", "the_players_other_moves_by_the_same"):
        print(title.replace("_", " "))
        for name, x in c[title].items():
            print(line(name, x))
    print(line("other moves, a list holds one", c["the_players_other_moves_where_a_list_holds_one"]))


# ---------------------------------------------------------------------------------------------------------------- the batch
def run_game(argv, timeout):
    """One game in a process group of its own, so that a time-out ends its engine processes too. Returns why it failed."""
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        _, err = proc.communicate(timeout=timeout)
        return (err.strip().splitlines() or ["no message"])[-1][:300] if proc.returncode else None
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        return "timed out"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--round", type=int, default=7)
    ap.add_argument("--net", action="append", help="K=DIR, once a network, instead of a round's")
    ap.add_argument("--budget", type=int, default=64)
    ap.add_argument("--depth", type=int, default=48)
    ap.add_argument("--max-candidates", type=int, default=4)
    ap.add_argument("--kinds", default=",".join(RV.KINDS), help="the kinds of decision to read, comma separated (all of the rule's unless said)")
    ap.add_argument("--limit", type=int, help="read at most this many games now")
    ap.add_argument("--timeout", type=int, default=3600, help="seconds a game at most")
    ap.add_argument("--table", action="store_true", help="print the totals of what OUT holds; read nothing")
    ap.add_argument("--compare", nargs=2, type=Path, metavar=("OUT_A", "OUT_B"), help="two OUT directories: the second's figures less the first's")
    ap.add_argument("--game", type=Path, help=argparse.SUPPRESS)  # one game's folder: what the batch runs in a process of its own
    ap.add_argument("--out-game", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--types", help=argparse.SUPPRESS)
    ap.add_argument("--seed-base", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--stamp", help=argparse.SUPPRESS)
    ap.add_argument("--nets-config", type=Path, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.compare:
        c = compare(*args.compare)
        show_compare(c)
        print(json.dumps(c))
        return 0
    if set(args.kinds.split(",")) - set(RV.KINDS):
        ap.error(f"--kinds: of {', '.join(RV.KINDS)}")
    if args.game:
        if not SEEDS[0] <= args.seed_base <= SEEDS[1] - PER_GAME + 1:
            ap.error("--seed-base outside this tool's seeds")
        return read_game(args)
    if not args.batch or not args.out:
        ap.error("--batch and --out")
    if MB.committed_from(args.out):
        ap.error("--out is a directory git would commit from")
    args.out.mkdir(parents=True, exist_ok=True)
    nets_path = args.out / "nets.json"
    if args.table:
        if not nets_path.exists():
            ap.error("--table: OUT holds no run")
        config = json.loads(nets_path.read_text())
    else:
        config = export_nets(args, args.out / "nets")
        if nets_path.exists() and {k: json.loads(nets_path.read_text()).get(k) for k in ("params", "id_row")} != {k: config[k] for k in ("params", "id_row")}:
            ap.error("OUT holds a run of other networks")
        P.publish(nets_path, json.dumps(config, indent=1) + "\n")
    mark = stamp(args, config)
    if args.table and (args.out / "summary.json").exists() and json.loads((args.out / "summary.json").read_text()).get("stamp") != mark:
        ap.error("--table: OUT was read with another stamp (other settings, or another version of the tool); its summary is left as it is")
    index = [json.loads(x) for x in (args.batch / "index.jsonl").read_text().splitlines() if x.strip()]
    taken = [l for l in index if l["outcome"] == MB.CLEAN and l.get("replay") in ("OK", "OVER") and l.get("replay_equal") is True]
    print(f"{len(index)} games in the batch, {len(taken)} followed cleanly with an equal replay check; stamp {mark}", flush=True)

    def held(line):
        path = args.out / line["event"] / line["match"] / "agree.json"
        if path.exists():
            got = json.loads(path.read_text())
            if got.get("stamp") == mark and got.get("game_sha256") == game_sha(args.batch / line["event"] / line["match"]):
                return got
        return None

    games = {(l["event"], l["match"]): held(l) for l in taken}
    todo = [l for l in taken if games[(l["event"], l["match"])] is None]
    failures_path = args.out / "failures.json"
    failures = json.loads(failures_path.read_text()) if failures_path.exists() else {}
    failures = {k: v for k, v in failures.items() if v.get("stamp") == mark and tuple(k.split("/")) in games and games[tuple(k.split("/"))] is None}
    if not args.table and todo:
        now = todo[:args.limit] if args.limit else todo

        def one(line):
            here = args.out / line["event"] / line["match"]
            argv = [sys.executable, str(Path(__file__).resolve()), "--game", str(args.batch / line["event"] / line["match"]), "--out-game", str(here),
                    "--types", "|".join(str(t) for t in line["types"]), "--seed-base", str(seed_base(line["event"], line["match"])), "--stamp", mark,
                    "--nets-config", str(nets_path), "--kinds", args.kinds, "--budget", str(args.budget), "--depth", str(args.depth), "--max-candidates", str(args.max_candidates)]
            why = run_game(argv, args.timeout)
            if why:
                shutil.rmtree(here / "scripts", ignore_errors=True)
            return line, why

        with ThreadPoolExecutor(args.workers) as pool:
            for n, (line, why) in enumerate(pool.map(one, now), 1):
                key = (line["event"], line["match"])
                if why:
                    failures[f"{key[0]}/{key[1]}"] = {"stamp": mark, "why": why}
                else:
                    failures.pop(f"{key[0]}/{key[1]}", None)
                    games[key] = held(line)
                if n % 10 == 0 or n == len(now):
                    print(f"{n} of {len(now)} read, {len(failures)} left out", flush=True)
    P.publish(failures_path, json.dumps(failures, indent=1) + "\n")
    read = {f"{k[0]}/{k[1]}": g for k, g in games.items() if g is not None}
    s = summary(read)
    s.update(stamp=mark, networks={k: config[k] for k in ("names", "params", "source", "map")},
             search={"budget": args.budget, "depth": args.depth, "max_candidates": args.max_candidates},
             games_followed_cleanly=len(taken), games_not_read=len(taken) - len(read),
             games_left_out_by_cause=dict(collections.Counter(cause(v["why"]) for v in failures.values())))
    (args.out / "summary.json").write_text(json.dumps(s, indent=1) + "\n")
    show(s)
    if failures:
        print(f"{len(failures)} games left out {s['games_left_out_by_cause']}; see {failures_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
