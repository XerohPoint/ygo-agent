#!/usr/bin/env python3
"""Tests of agree_batch.py's totals, on rows made up here (no game, no log, no network).

    JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/test_agree_batch.py
"""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agree_batch as A  # noqa: E402


def row(msg, options, player, network, search=None, did=("Normal Summon", "Set"), each=None, unknown=False, evidence="line", kind="Frog Monarch", lists=(0, 0)):
    """options: [(words, probability)], lettered A, B, ... in order."""
    letters = [chr(ord("A") + i) for i in range(len(options))]
    return {"msg": msg, "evidence": evidence, "type": kind, "player": player, "network_top": network, "search_top": search or network,
            "player_did": did[0], "network_did": did[1], "each_network_top": each or [network] * 3,
            "search_did": did[1] if (search or network) == network else did[0],
            "options": [{"letter": x, "words": w, "copies": 1, "probability": p, "search_win": 0.5 + 0.1 * i} for i, (x, (w, p)) in enumerate(zip(letters, options))],
            "involves_unknown_card": unknown, "unknown_in_own_list": lists[0], "unknown_in_other_list": lists[1],
            "newly_known_in_own_list": lists[0], "newly_known_in_other_list": lists[1], "search": {"rollouts": 4, "deals_refused": 1}}


def game(rows, offers=()):
    for n, r in enumerate(rows):
        r["decision"] = n
    return {"rows": rows, "decisions": 10 * len(rows), "excluded": {"kind select_place": 2}, "swap_frog_offers": list(offers), "game_sha256": "g", "stamp": "s"}


def check(name, got, want):
    ok = got == want if not isinstance(want, float) else abs(got - want) < 1e-9
    print(("pass" if ok else "FAIL"), name, "" if ok else f"got {got!r}, want {want!r}")
    return ok


def main():
    results = []
    # The act of an option, from its row: byte 3 the prompt, 4 the act, 5 finish, 7 the phase.
    results.append(check("did: Normal Summon", A.did("000001010400000000000000"), "Normal Summon"))
    results.append(check("did: Cancel", A.did("000000020900000000000000"), "Cancel"))
    results.append(check("did: the phase comes before the act", A.did("000000010000000300000000"), "End turn"))
    results.append(check("did: a card chosen", A.did("000005030000000000000000"), "Choose"))
    results.append(check("did: finish", A.did("000000030001000000000000"), "Finish selecting"))

    swap = [("Special Summon Swap Frog", 0.6), ("Normal Summon Swap Frog", 0.3), ("End turn", 0.1)]
    one = game([
        row("select_idlecmd", swap, "B", "A", search="B", did=("Normal Summon", "Special Summon")),          # offered, passed; search agrees
        row("select_idlecmd", swap, "A", "A", did=("Special Summon", "Special Summon")),                      # offered, taken
        row("select_chain", [("Cancel chain", 0.25), ("Activate Torrential Tribute", 0.75)], "A", "B", did=("Cancel", "Activate"), evidence="result"),
        row("select_chain", [("Cancel chain", 0.25), ("Activate Torrential Tribute", 0.75)], "B", "B", did=("Activate", "Activate")),
    ], offers=[{"turn": 3, "seat": 0, "taken": False, "established": True}, {"turn": 3, "seat": 0, "taken": True, "established": True},
               {"turn": 5, "seat": 0, "taken": True, "established": False}])
    two = game([
        row("select_idlecmd", [("End turn", 0.5), ("Set monster", 0.5), ("Set Mirror Force", 0.0), ("Activate Pot of Avarice", 0.0), ("Go to Battle Phase", 0.0)],
            "A", "A", did=("End turn", "End turn"), each=["A", "A", "B"], unknown=True, kind="Vayu Turbo", lists=(3, 1)),
        row("select_idlecmd", [("Special Summon Swap Frog on your field", 0.9), ("End turn", 0.1)], "B", "A", did=("End turn", "Special Summon"), lists=(0, 2)),  # not from the hand
    ])
    s = A.summary({"E/01": one, "E/02": two})
    results.append(check("games", s["games"], 2))
    results.append(check("decisions", s["decisions"], 60))
    results.append(check("excluded", s["excluded"], {"kind select_place": 4}))
    results.append(check("candidates", s["all"]["candidates"], 6))
    results.append(check("networks' top is the player's", s["all"]["networks_top_is_the_players"]["share"], 3 / 6))
    results.append(check("search's top is the player's", s["all"]["search_top_is_the_players"]["share"], 4 / 6))
    results.append(check("probability of the player's option", s["all"]["probability_of_the_players_option"]["share"], (0.3 + 0.6 + 0.25 + 0.75 + 0.5 + 0.1) / 6))
    results.append(check("choosing at random", s["all"]["choosing_at_random"]["share"], (1 / 3 + 1 / 3 + 1 / 2 + 1 / 2 + 1 / 5 + 1 / 2) / 6))
    results.append(check("prompts let pass", (s["by_part"][A.PASSED]["candidates"], s["by_part"][A.PASSED]["networks_top_is_the_players"]["share"]), (1, 0.0)))
    results.append(check("prompts answered by acting", (s["by_part"][A.ACTED]["candidates"], s["by_part"][A.ACTED]["networks_top_is_the_players"]["share"]), (1, 1.0)))
    results.append(check("the player's other moves", s["by_part"][A.OWN]["candidates"], 4))
    results.append(check("by what the player did", {k: v["candidates"] for k, v in s["by_what_the_player_did"].items()},
                         {"Normal Summon": 1, "Special Summon": 1, "Cancel": 1, "Activate": 1, "End turn": 2}))
    results.append(check("by kind: a kind with no candidate", s["by_kind"]["select_tribute"], {"candidates": 0}))
    results.append(check("by unknown card", (s["by_whether_a_card_the_networks_do_not_know_is_involved"]["True"]["candidates"],
                                             s["by_whether_a_card_the_networks_do_not_know_is_involved"]["False"]["candidates"]), (1, 5)))
    results.append(check("by the lists", {k: v["candidates"] for k, v in s["by_whether_a_list_holds_a_card_the_networks_do_not_know"].items()},
                         {"neither list holds one": 4, "only the opponent's list holds one": 1, "the player's own list holds one": 1}))
    results.append(check("by evidence", (s["by_evidence"]["line"]["candidates"], s["by_evidence"]["result"]["candidates"], s["by_evidence"]["only_follows"]), (5, 1, {"candidates": 0})))
    results.append(check("by number of options", {k: v["candidates"] for k, v in s["by_number_of_options"].items()}, {"2": 3, "3 or 4": 2, "5 or more": 1}))
    results.append(check("by deck type", {k: v["candidates"] for k, v in s["by_deck_type_of_the_player"].items()}, {"Frog Monarch": 5, "Vayu Turbo": 1}))
    results.append(check("where they differ", sorted((x["kind"], x["the_player"], x["the_networks_top"], x["decisions"]) for x in s["where_they_differ"]),
                         sorted([("select_idlecmd", "Normal Summon", "Special Summon", 1), ("select_chain", "Cancel", "Activate", 1), ("select_idlecmd", "End turn", "Special Summon", 1)])))
    results.append(check("main phase: leave or go on", s["main_phase_stop_or_go_on"],
                         {"the player goes on, the networks would go on": 2, "the player leaves the Main Phase, the networks would leave": 1,
                          "the player leaves the Main Phase, the networks would go on": 1}))
    results.append(check("main phase, the search", s["main_phase_stop_or_go_on_by_the_search"],
                         {"the player goes on, the search would go on": 2, "the player leaves the Main Phase, the search would leave": 1,
                          "the player leaves the Main Phase, the search would go on": 1}))
    jd = s["main_phase_the_searchs_judgment"]
    # One decision where the player goes on and the networks' top is another move (player B 0.6, top A 0.5); one where the player leaves (B 0.6, top A 0.5).
    results.append(check("the search's judgment: the player goes on", (jd["the player goes on"]["decisions"], round(jd["the player goes on"]["players_move_less_networks_top"]["mean"], 9),
                                                                      jd["the player goes on"]["players_move_has_the_higher_estimate"]["share"]), (1, 0.1, 1.0)))
    results.append(check("the search's judgment: the player leaves", (jd["the player leaves the Main Phase"]["decisions"],
                                                                     round(jd["the player leaves the Main Phase"]["players_move_less_networks_top"]["mean"], 9)), (1, 0.1)))
    results.append(check("all three networks", s["all_three_networks_top_is_the_players"], 2))
    results.append(check("search's top is the networks' top", s["search_top_is_the_networks_top"], 5))
    frog = s["special_summon_of_swap_frog_from_the_hand"]
    cand, every = frog["candidates"], frog["every_main_phase_decision_that_offers_it"]
    results.append(check("Swap Frog: offered, taken, networks' top", (cand["games"], cand["offered"], cand["taken_by_the_player"], cand["the_networks_top"]), (1, 2, 1, 2)))
    results.append(check("Swap Frog: probability", (cand["mean_probability_the_networks_give_it"], cand["when_the_player_took_it"], cand["when_the_player_did_not"]), (0.6, 0.6, 0.6)))
    results.append(check("Swap Frog: no range from one game", "taken_by_the_player_share_range" in cand, False))
    results.append(check("Swap Frog: every decision of the scripts", every, {"games": 1, "decisions": 3, "taken": 2, "taken_and_established": 1,
                                                                             "not_taken_and_established": 1, "turns_of_a_player": 2, "turns_in_which_it_was_taken": 2}))
    results.append(check("no range under five games", s["all"]["networks_top_is_the_players"]["range"], None))
    results.append(check("games of a slice", (s["all"]["games"], s["by_part"][A.PASSED]["games"]), (2, 1)))
    results.append(check("search totals", s["search_totals"], {"rollouts": 24, "deals_refused": 6}))
    results.append(check("a deck type not named", list(A.summary({"E/01": game([row("select_idlecmd", swap, "A", "A", kind=None)])})["by_deck_type_of_the_player"]), ["not named"]))
    results.append(check("causes", [A.cause(x) for x in ("timed out", "decision 3: the script does not stand at the decision (table hash or options differ)",
                                                          "edison_position serve died on 'x':", "KeyError: 'row'")],
                         ["timed out", "the script does not stand at a decision", "the engine's process ended", "other"]))
    # Ranges: seven games, each one decision; the networks' top is the player's in four.
    seven = {f"E/{n:02d}": game([row("select_idlecmd", swap, "A", "A" if n < 4 else "B")]) for n in range(7)}
    r7 = A.summary(seven)["all"]["networks_top_is_the_players"]
    results.append(check("a range from seven games", r7["share"] == 4 / 7 and r7["range"] is not None and 0 <= r7["range"][0] < 4 / 7 < r7["range"][1] <= 1, True))
    results.append(check("no game", A.summary({})["all"], {"candidates": 0}))
    results.append(check("the same rows give the same ranges", json.dumps(A.summary({"E/01": one, "E/02": two})) == json.dumps(s), True))
    results.append(check("a seed base in the tool's seeds", all(A.SEEDS[0] <= A.seed_base("E", f"{n:02d}") <= A.SEEDS[1] - A.PER_GAME + 1 for n in range(500)), True))
    # Two sets of networks on the same six games: the second's top is the player's in one game more, and it gives the
    # player's option 0.1 more everywhere.
    two_opts = lambda p: [("Normal Summon Swap Frog", p), ("End turn", 1 - p)]  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        for name, tops, p_ in (("a", "AABBBB", 0.4), ("b", "AAABBB", 0.5)):
            for n, top in enumerate(tops):
                here = Path(tmp) / name / "E" / f"{n:02d}"
                here.mkdir(parents=True)
                (here / "agree.json").write_text(json.dumps(game([row("select_idlecmd", two_opts(p_), "A", top, lists=(n % 2, 0))])))
            (Path(tmp) / name / "summary.json").write_text(json.dumps({"stamp": "s"}))
        stale = Path(tmp) / "b" / "E" / "09"
        stale.mkdir()
        (stale / "agree.json").write_text(json.dumps({**game([row("select_idlecmd", two_opts(0.9), "A", "A")]), "stamp": "another"}))
        c = A.compare(Path(tmp) / "a", Path(tmp) / "b")
    results.append(check("compare: games", (c["games_in_both"], c["games_only_in_the_first"], c["games_only_in_the_second"]), (6, 0, 0)))
    results.append(check("compare: decisions and tops that differ", (c["all"]["decisions"], c["all"]["the_two_tops_differ"]), (6, 1)))
    results.append(check("compare: the first", c["all"]["the_first"]["networks_top_is_the_players"], 2 / 6))
    results.append(check("compare: top, the second less the first", c["all"]["networks_top_is_the_players"]["share"], 1 / 6))
    results.append(check("compare: probability, the second less the first", abs(c["all"]["probability_of_the_players_option"]["share"] - 0.1) < 1e-9, True))
    low, high = c["all"]["probability_of_the_players_option"]["range"]
    results.append(check("compare: a constant difference has a range of one point", abs(low - 0.1) < 1e-9 and abs(high - 0.1) < 1e-9, True))
    results.append(check("compare: by the lists", {k: v["decisions"] for k, v in c["by_whether_a_list_holds_a_card_only_the_wide_map_knows"].items()},
                         {"neither list holds one": 3, "only the opponent's list holds one": 0, "the player's own list holds one": 3}))
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
