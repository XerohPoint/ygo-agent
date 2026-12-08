#!/usr/bin/env python3
"""The position loader's checks. Seeds 98000000-98099999 only. Each stage prints one JSON line; the exit code is the verdict.

  selftest     the binary's unit checks on constructed duels: numbers, the copy identity class, classify's per-seat skip,
               known-place Deck cards
  refusals     a hex row that is not the option's, an order that is not the list, a top of a card the Deck does not hold,
               numbers too large for their field
  lines        a partial order and a partial top put exactly the cards named on top and keep the rest's order
  same-seed    control: a script with natural duel A's seed and start order and no top is A, byte for byte, to the end
  noop         negative control: with top doing nothing, B must leave A as soon as a Deck is shuffled
  codes        the differential: A natural (production start, random play), B a script with another seed, order = A's start
               and before every play a top per seat that forces A's Deck. Every decision compares the acting seat, the rows,
               every observation byte and every zone, privileged. A random step's divergence is confirmed by giving B A's
               streams for that step; the game then goes on as a transcript would after a find-seed `seed` line.
  ids          the same with B's own cards put in A's places by card id, which shows what code-level top costs
  net          codes with network-greedy play, one network at a time
  replay       each codes game's script, as far as its own lines make B (its random steps met by `seed` lines after the
               start), replayed through `show` in a process of its own, ends in the state the differential's B reached,
               which is A's but for a Deck order a refused top left unforced
  serve        the same scripts fed line by line to `serve` with snapshots, random detours restored away and refused
               lines in between end in the state `show` reaches, with the same pending decision
  serve-lines  serve's refusals before the start (nothing starts, `seed` still sets the start seed), numbers too large,
               a void (forced by the --test-hooks failure) refusing all but restore, drop, and a `seed` line then a restore
  ydk          a .ydk list through prepare(): the registry swap, a mirror match from one file, two files of one name,
               and a list production refuses
  find-seed    a seed is found that makes a random step's result
  rank         a scripted mid-game position ranked by each round 7 network: probabilities sum to 1, estimates come back
  compare      edison_search rank and edison_position rank on one natural position: rows and logits must be equal

  JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/test_position.py [--games 2100] [--workers 4] [--out DIR]

Everything runs under nice 19. Output goes under --out, else $EDISON_POSITION_TESTS, else position.py's OUT/tests
(/home/mada/ygo-agent/build/edison-position/tests unless EDISON_POSITION_OUT says otherwise). The binary is position.py's:
$EDISON_POSITION_BIN, else build/forward_model/edison_position.
"""
import os

os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("JAX_PLATFORMS", "cpu")

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import position as P  # noqa: E402

T, sc, ROOT, BIN = P.T, P.sc, P.ROOT, P.BIN
SEARCH_BIN = ROOT / "build/forward_model/edison_search"
TESTS = Path(os.environ.get("EDISON_POSITION_TESTS") or P.OUT / "tests")
SEED = 98000000  # A's seeds count up from here, B's are 50000 above
NET_SEED = 98010000
REACH_END = 0.9  # share of codes games that must be compared to their end
NOOP_STOP = 0.9  # share of noop games that must stop on an unforced Deck
FAILURES = []


def report(name, result, broken=()):
    result = {**result, "broken": list(broken)}
    (TESTS / f"{name}.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({"stage": name, "verdict": "FAIL" if broken else "pass", **result}), flush=True)
    FAILURES.extend(f"{name}: {b}" for b in broken)
    return result


def binary(command, *extra, cwd=None, check=True):
    done = subprocess.run(["nice", "-n", "19", str(BIN), command, "--root", str(ROOT), *extra], cwd=cwd or ROOT / "scripts", capture_output=True, text=True)
    if check and done.returncode != 0:
        raise SystemExit(f"edison_position {command} failed (exit {done.returncode}): {done.stderr[-2000:]}")
    return done


def differential(name, registry, games, workers, variant, policy="random", seed_base=SEED, nets=()):
    """games A/B pairs over every ordered pair of the 21 lists, split over workers processes."""
    here = TESTS / name
    shutil.rmtree(here, ignore_errors=True)
    (here / "scripts").mkdir(parents=True)
    code = list(nets) if nets else P.NO_NETS
    procs = [subprocess.Popen(["nice", "-n", "19", str(BIN), "differential", "--root", str(ROOT), "--registry", str(registry), *code, "--games", str(games),
                               "--worker", str(w), "--workers", str(workers), "--seed-base", str(seed_base), "--variant", variant, "--policy", policy,
                               "--out", str(here / f"out-{w}.jsonl"), "--scripts", str(here / "scripts")], cwd=ROOT / "scripts", stderr=subprocess.PIPE, text=True)
             for w in range(workers)]
    errors = [p.communicate()[1] for p in procs]
    for p, err in zip(procs, errors):
        if p.returncode != 0:
            raise SystemExit(f"{name}: a differential worker failed (exit {p.returncode}): {err[-2000:]}")
    rows = sorted((json.loads(line) for w in range(workers) for line in (here / f"out-{w}.jsonl").read_text().splitlines()), key=lambda r: r["game"])
    if len(rows) != games:
        raise SystemExit(f"{name}: {len(rows)} games written, {games} asked")
    return rows, here


def summary(rows):
    by_class, stops, refusals, first, unseeded = Counter(), Counter(), Counter(), Counter(), Counter()
    for r in rows:
        by_class.update(r["by_class"])
        refusals.update(r["refusals"])
        if r["end"] == "diverged":
            stops[r["class"]] += 1
        if r["first_at"] >= 0:
            first[r["first_class"]] += 1
        if r.get("seeds_not_found"):
            unseeded[r["unseeded_class"]] += 1
    lists = Counter(r["deck0"] for r in rows) + Counter(r["deck1"] for r in rows)
    stopped = [r for r in rows if r["end"] == "diverged"]
    return {"games": len(rows), "lists": len(lists), "decisions_compared": sum(r["compared"] for r in rows),
            "identical_to_end": sum(r["identical"] for r in rows), "compared_to_end": sum(r["end"] in ("done", "cap") for r in rows),
            "random_events_resynced": sum(r["events"] for r in rows), "divergences_by_class": dict(by_class), "first_divergence_by_class": dict(first),
            "stops_by_class": dict(stops), "refusals_by_reason": dict(refusals),
            "seed_lines_written": sum(r.get("seed_lines", 0) for r in rows), "scripts_ending_at_an_unseeded_random_step": dict(unseeded),
            "games_with_other_copies_somewhere": sum(r.get("copies_at", -1) >= 0 for r in rows),
            "stopped": [{k: r[k] for k in ("game", "deck0", "deck1", "seed_a", "at", "field", "class", "detail")} for r in stopped if r["class"] != "copy identity: another copy of the same card in a place"][:40]
            + [{k: r[k] for k in ("game", "deck0", "deck1", "seed_a", "at", "field", "class", "detail")} for r in stopped if r["class"] == "copy identity: another copy of the same card in a place"][:20]}


def judge_codes(rows):
    s = summary(rows)
    broken = []
    if s["lists"] != 21:
        broken.append(f"{s['lists']} lists played, not 21")
    unexplained = s["divergences_by_class"].get("unexplained", 0)
    if unexplained:
        broken.append(f"{unexplained} unexplained divergences")
    if s["compared_to_end"] < REACH_END * len(rows):
        broken.append(f"only {s['compared_to_end']} of {len(rows)} games compared to the end")
    # Every stop says what differed at it, whatever kind of difference it was.
    blind = [r["game"] for r in rows if r["end"] == "diverged" and r["field"] != "play refused" and not r["detail"].split("; at the stop ", 1)[-1].strip()]
    if blind:
        broken.append(f"{len(blind)} stops with no record of what differed, e.g. games {blind[:5]}")
    # A copy identity stop at the options may reorder them, never name another card: where the record holds every option row
    # of both duels, A's rows must be B's in another order.
    other_card = [r["game"] for r in rows if r["end"] == "diverged" and r["class"].startswith("copy identity") and not options_reordered(r["detail"])]
    if other_card:
        broken.append(f"{len(other_card)} copy identity stops whose options name another card, e.g. games {other_card[:5]}")
    return s, broken


def options_reordered(detail):
    """False only when the detail holds every option row of both duels (12 bytes each) and they are not the same rows."""
    m = re.search(r"observation actions; at the stop first differing byte \d+ of (\d+)/(\d+), bytes from (\d+) A: ([0-9a-f]*) \| B: ([0-9a-f]*)", detail)
    if not m or int(m[3]) != 0 or len(m[4]) != 2 * int(m[1]) or len(m[5]) != 2 * int(m[2]):
        return True
    rows = lambda h: sorted(h[i:i + 24] for i in range(0, len(h), 24))  # noqa: E731
    return len(m[4]) % 24 == 0 and rows(m[4]) == rows(m[5])


def stage_selftest(registry):
    """The binary's own unit checks on constructed duels."""
    done = binary("selftest", "--registry", str(registry), *P.NO_NETS, check=False)
    try:
        result = json.loads(done.stdout.splitlines()[-1])
    except (IndexError, ValueError):
        result = {"output": done.stdout[-500:], "stderr": done.stderr[-500:]}
    ok = done.returncode == 0 and result.get("selftest") == "pass"
    return report("selftest", result, [] if ok else [f"exit {done.returncode}: {result}"])


def stage_refusals(registry, script):
    """Scripts that must each be refused at the named line, for the named reason."""
    here = TESTS / "refusals"
    here.mkdir(parents=True, exist_ok=True)
    lines = script.read_text().splitlines()
    play_at = next(i for i, line in enumerate(lines) if line.startswith("play ") and len(line.split()) == 3)
    words = lines[play_at].split()
    bad_row = "f" * len(words[2]) if words[2] != "f" * len(words[2]) else "0" * len(words[2])
    order_line = next(line for line in lines if line.startswith("order 0 "))
    codes0 = Counter(int(x) for x in order_line.split()[2:])
    order_line1 = next(line for line in lines if line.startswith("order 1 "))
    absent = next(int(x) for x in order_line1.split()[2:] if int(x) not in codes0)  # in seat 1's list, not seat 0's
    most = max(codes0, key=codes0.get)
    cases = {
        "hex row": (lines[:play_at] + [f"{words[0]} {words[1]} {bad_row}"], play_at + 1, f"not {bad_row}"),
        "order multiset": (lines[:2] + [f"order 0 {' '.join([str(most)] * (codes0[most] + 1))}"], 3, "does not hold another"),
        "order unknown card": (lines[:2] + [f"order 0 {absent}"], 3, "does not hold another"),
        "top absent card": (lines[:play_at + 1] + [f"top 0 {absent}"], play_at + 2, "does not hold another"),
        "second order": (lines[:4] + [order_line], 5, "a second order"),
        "unknown op": (lines[:2] + ["shuffle 0"], 3, "unknown operation"),
        # numbers too large for their field are refused, never wrapped: 4369465711 is 75498415 + 2^32
        "order code above 2^32": (lines[:2] + ["order 0 4369465711"], 3, "out of range"),
        "top code too large": (lines[:play_at + 1] + ["top 1 99999999999999999999999"], play_at + 2, "out of range"),
        "play index too large": (lines[:play_at] + ["play 99999999999"], play_at + 1, "out of range"),
        "seed of 2^64 or more": (lines[:play_at + 1] + ["seed 18446744073709551616"], play_at + 2, "below 2^64"),
    }
    seen, broken = {}, []
    for name, (body, line, reason) in cases.items():
        path = here / f"{name.replace(' ', '-')}.txt"
        path.write_text("\n".join(body) + "\n")
        done = binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(path), check=False)
        message = done.stderr.strip()
        seen[name] = {"exit": done.returncode, "message": message[:300]}
        if done.returncode != 3 or f"line {line}: REFUSED" not in message or reason not in message:
            broken.append(f"{name}: exit {done.returncode}, '{message[:200]}', wanted line {line} and '{reason}'")
    return report("refusals", {"cases": seen}, broken)


def seeds_after_start(path):
    """The `seed` lines a script holds after its first play: reseeds, not the start seed."""
    lines = [P.words(line) for line in path.read_text().splitlines()]
    first_play = next((i for i, w in enumerate(lines) if w[:1] == ["play"]), len(lines))
    return sum(1 for w in lines[first_play:] if w[:1] == ["seed"])


def stage_replay(registry, rows, here, workers):
    """Each codes script, as far as its own lines make B, replayed by `show` alone must end where the differential's B was,
    and that must be where A was, but for a Deck order a refused top left unforced. Scripts hold `seed` lines after the start
    (a random step met as a transcript meets it), and replaying those is part of the check."""
    def one(r):
        path = here / "scripts" / f"game-{r['game']}.txt"
        done = binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(path), check=False)
        if done.returncode != 0:
            return r["game"], f"exit {done.returncode}: {done.stderr.strip()[:200]}", 0
        got = json.loads(done.stdout)["state_hash"]
        return r["game"], None if got == r["prefix_hash"] else f"state {got}, the differential's B was {r['prefix_hash']}", seeds_after_start(path)
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, rows))
    bad = [(g, why) for g, why, _ in results if why]
    reseeds = {g: n for g, _, n in results}
    broken = [f"{len(bad)} replays did not end in the state the differential's B reached"] if bad else []
    # B equals A at the prefix's end in every zone and both Decks' order, unless a refused top left a Deck's order unforced there
    unlike_a = [{"game": r["game"], "refusals": r["refusals"]} for r in rows if r["prefix_hash"] != r["prefix_a_hash"]]
    unexplained = [u for u, r in zip(unlike_a, [r for r in rows if r["prefix_hash"] != r["prefix_a_hash"]]) if not r.get("prefix_unforced")]
    if unexplained:
        broken.append(f"{len(unexplained)} scripts end where B is not A with every Deck forced, e.g. {unexplained[:3]}")
    mismatch = [r["game"] for r in rows if reseeds.get(r["game"]) is not None and reseeds[r["game"]] != r.get("prefix_seed_lines", 0)]
    if mismatch:
        broken.append(f"{len(mismatch)} scripts hold another number of seed lines than the differential wrote, e.g. games {mismatch[:5]}")
    with_reseeds = sum(1 for n in reseeds.values() if n)
    if not with_reseeds:
        broken.append("no replayed script holds a seed line after the start")
    return report("replay", {"scripts": len(results), "equal_to_differential_b": len(results) - len(bad), "unequal": bad[:20], "prefix_equal_to_a": len(rows) - len(unlike_a),
                             "prefix_not_a": unlike_a[:20], "prefix_not_a_unexplained": len(unexplained), "scripts_with_seed_lines_after_start": with_reseeds,
                             "seed_lines_after_start_replayed": sum(reseeds.values())}, broken)


def stage_serve(registry, rows, here, games=24):
    """serve against show: each codes script, fed one line at a time with snapshots taken along the way, detours of random
    options restored away, and refused lines in between, must end in the state `show` reaches on the script in one go, with
    the same pending decision and options; a restore must give back exactly the state its snapshot took."""
    import random
    picked = [r for r in rows if r["compared"] > 40][:games]
    broken, checked = [], []
    for r in picked:
        path = here / "scripts" / f"game-{r['game']}.txt"
        lines = [line for line in path.read_text().splitlines() if line.strip()]
        shown = json.loads(binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(path)).stdout)
        rng = random.Random(r["game"])
        plays = [i for i, line in enumerate(lines) if line.startswith("play ")]
        cuts = sorted(rng.sample(plays, min(3, len(plays))))
        with P.Serve(registry) as s:
            linear = None
            with P.Serve(registry) as t:  # the same lines with no snapshot at all, for the pending decision
                for line in lines:
                    t(line)
                linear = t("state")
            handles, at = [], 0
            for cut in cuts:
                for line in lines[at:cut]:
                    out = s(line)
                    if not out.get("ok") and not line.startswith("top "):
                        broken.append(f"game {r['game']}: '{line[:40]}' refused in serve: {out}")
                at = cut
                h = s("snapshot")["handle"]
                handles.append((h, s("hash"), s("state")))
                # refusals change nothing
                before = s("hash")
                for bad in ("top 0 1", "play 999", "restore 999999", "order 0 1"):
                    if s(bad).get("ok"):
                        broken.append(f"game {r['game']}: '{bad}' was not refused")
                if s("hash") != before:
                    broken.append(f"game {r['game']}: a refused line changed the duel")
                # a detour of random options, then back
                for _ in range(rng.randrange(1, 15)):
                    st = s("state")
                    if st["status"] != "OK":
                        break
                    s(f"play {rng.randrange(len(st['options']))}")
                s(f"restore {h}")
                if s("hash") != handles[-1][1] or s("state") != handles[-1][2]:
                    broken.append(f"game {r['game']}: restore {h} did not give back its snapshot")
            # back to the first snapshot, and the rest of the script from there
            if handles:
                s(f"restore {handles[0][0]}")
                at = cuts[0]
            for line in lines[at:]:
                s(line)
            final, state = s("hash"), s("state")
        same = final["state_hash"] == shown["state_hash"] and final["table_hash"] == shown["table_hash"]
        if not same:
            broken.append(f"game {r['game']}: serve ends in {final}, show in {shown['state_hash']}/{shown['table_hash']}")
        if state != linear:
            broken.append(f"game {r['game']}: the pending decision after snapshots and restores differs from a linear serve run")
        checked.append({"game": r["game"], "lines": len(lines), "snapshots": len(handles), "same_as_show": same})
    return report("serve", {"scripts": len(checked), "same_as_show": sum(c["same_as_show"] for c in checked), "checked": checked[:8]}, broken)


def stage_find_seed(registry, rows, here):
    """A prefix ending before a random step: an option whose outcome depends on the seed, an expectation from one seed, and
    find-seed must find a seed meeting it (that seed or one before it)."""
    target = 98000040
    for r in rows:
        if r["first_class"] not in ("random: Deck shuffle and Deck use inside one step", "random: hand shuffle", "random: coin, die or random pick"):
            continue
        base = (here / "scripts" / f"game-{r['game']}.txt").read_text().splitlines()
        shown = json.loads(binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(here / "scripts" / f"game-{r['game']}.txt")).stdout)
        if shown["status"] != "OK":
            continue
        seat = shown["seat"]
        for option in range(len(shown["options"])):
            boards = []
            for seed in (target, target + 1):
                path = TESTS / f"find-seed-{seed}.txt"
                path.write_text("\n".join(base + [f"seed {seed}", f"play {option}"]) + "\n")
                boards.append(json.loads(binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(path)).stdout)["board"])
            if not boards[0] or not boards[1]:
                continue
            for p in (seat, 1 - seat):
                hands = [sorted(c["code"] for c in b["seats"][p]["hand"]) for b in boards]
                if hands[0] != hands[1]:
                    script = TESTS / "find-seed.txt"
                    script.write_text("\n".join(base + [f"play {option}"]) + "\n")
                    expect = f"hand {p} " + " ".join(map(str, hands[0]))
                    t0 = time.time()
                    done = subprocess.run([sys.executable, str(Path(__file__).with_name("position.py")), "find-seed", str(script), "--expect", expect, "--start", str(target - 30),
                                           "--tries", "60"], capture_output=True, text=True)
                    found = [int(w) for w in done.stdout.split() if w.isdigit() and len(w) == 8][:1]
                    ok = done.returncode == 0 and found and target - 30 <= found[0] <= target
                    result = {"game": r["game"], "option": option, "expect": expect, "found": found[0] if found else None, "seconds": round(time.time() - t0, 1),
                              "output": done.stdout.strip()[:300]}
                    return report("find-seed", result, [] if ok else [f"find-seed did not find a seed at or before {target}: {done.stdout[:200]} {done.stderr[-300:]}"])
    return report("find-seed", {}, ["no prefix with a seed-dependent hand was found to test on"])


def stage_rank(registry, rows, here, nets):
    """One scripted mid-game position, ranked by each network through the loader."""
    pick = next(r for r in rows if r["compared"] > 60 and (here / "scripts" / f"game-{r['game']}.txt").exists())
    lines = (here / "scripts" / f"game-{pick['game']}.txt").read_text().splitlines()
    plays = [i for i, line in enumerate(lines) if line.startswith("play ")]
    for cut in plays[len(plays) // 2:]:
        script = TESTS / "rank.txt"
        script.write_text("\n".join(lines[:cut]) + "\n")
        shown = json.loads(binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(script)).stdout)
        if shown["status"] == "OK" and len(shown["options"]) > 1:
            break
    out, broken = {}, []
    for name, args in nets.items():
        res = json.loads(binary("rank", "--registry", str(registry), *args, "--script", str(script), "--budget", "64", "--depth", "48", "--max-candidates", "4").stdout)
        logits = [o["logit"] for o in res["options"]]
        searched = [o for o in res["options"] if o["deals"]]
        out[name] = {"options": len(logits), "logits": [round(x, 4) for x in logits], "searched": len(searched), "rollouts": res["rollouts"],
                     "chosen": res["chosen"], "greedy": res["greedy"], "estimates": [round((o["mean"] + 1) / 2, 3) for o in searched]}
        if len(logits) != len(shown["options"]) or not all(math.isfinite(x) for x in logits):
            broken.append(f"{name}: {len(logits)} logits for {len(shown['options'])} options, or one not finite")
        if not searched or not all(-1 <= o["mean"] <= 1 and math.isfinite(o["error"]) for o in searched):
            broken.append(f"{name}: no estimates")
    # The probabilities a reader is shown are position.py rank's printed ones: each network's must sum to 100% as printed
    # (one decimal each), over exactly the position's options.
    done = subprocess.run([sys.executable, str(Path(__file__).with_name("position.py")), "rank", str(script), "--round", "7", "--budget", "16", "--depth", "16",
                           "--max-candidates", "2"], capture_output=True, text=True)
    printed, current = {}, None
    for line in done.stdout.splitlines():
        if line.startswith("n") and ": network's own estimate" in line:
            current = line.split(":", 1)[0]
            printed[current] = []
        elif current and line.strip().startswith("policy"):
            printed[current].append(float(line.split()[1].rstrip("%")))
    if done.returncode != 0 or set(printed) != set(nets):
        broken.append(f"position.py rank printed networks {sorted(printed)}, wanted {sorted(nets)} (exit {done.returncode}: {done.stderr[-300:]})")
    for name, probs in printed.items():
        n = len(shown["options"])
        if len(probs) != n or abs(sum(probs) - 100) > 0.05 * n + 1e-9 or any(p < 0 for p in probs):
            broken.append(f"{name}: printed probabilities {probs} do not sum to 100% over the {n} options")
    for name in out:
        out[name]["printed_probabilities"] = printed.get(name)
    return report("rank", {"game": pick["game"], "decision": shown["decision"], "seat": shown["seat"], "nets": out}, broken)


def show_json(registry, path):
    done = binary("show", "--registry", str(registry), *P.NO_NETS, "--script", str(path), check=False)
    if done.returncode != 0:
        return None, done.stderr.strip()[:300]
    return json.loads(done.stdout), None


def stage_lines(registry, script):
    """A partial order puts the codes named on top of the list's own order; a partial top puts the codes named next in the
    Deck, each taking its topmost copy, and keeps the rest in their relative order."""
    here = TESTS / "lines"
    here.mkdir(parents=True, exist_ok=True)
    lines = script.read_text().splitlines()
    decks_line = next(line for line in lines if P.words(line)[:1] == ["decks"])
    names = P.words(decks_line)[1:]
    registry_lists = dict(line.split() for line in Path(registry).read_text().splitlines())
    broken, result = [], {}
    # partial order: three codes from the end of seat 0's list
    listed = P.decks.parse_ydk(Path(registry_lists[names[0]]).read_text())["main"]
    named = listed[-3:]
    rest = list(listed)
    for code in named:
        rest.remove(code)
    expected = named + rest
    path = here / "partial-order.txt"
    path.write_text("\n".join([decks_line, "order 0 " + " ".join(map(str, named))]) + "\n")
    shown, why = show_json(registry, path)
    if shown is None:
        broken.append(f"partial order refused: {why}")
    else:
        seat = shown["board"]["seats"][0]
        drawn = len(expected) - seat["deck_count"]
        result["partial_order"] = {"named": named, "drawn": drawn}
        if seat["deck"] != expected[drawn:]:
            broken.append(f"partial order: seat 0's Deck is {seat['deck'][:8]}..., wanted {expected[drawn:drawn + 8]}...")
        if sorted(c["code"] for c in seat["hand"]) != sorted(expected[:drawn]):
            broken.append("partial order: seat 0's hand is not the order's head")
    # partial top: after one of the script's first plays, two codes from the bottom of seat 1's Deck go on top
    plays = [i for i, line in enumerate(lines) if P.words(line)[:1] == ["play"]]
    tried = []
    for play_at in plays[:10]:
        path = here / "before-top.txt"
        path.write_text("\n".join(lines[:play_at + 1]) + "\n")
        shown, why = show_json(registry, path)
        if shown is None or shown["status"] != "OK":
            tried.append(why or "over")
            continue
        deck = shown["board"]["seats"][1]["deck"]
        codes = [deck[-1], deck[-2]]
        rest = list(deck)
        for code in codes:
            rest.remove(code)  # the topmost copy of each
        path = here / "partial-top.txt"
        path.write_text("\n".join(lines[:play_at + 1] + ["top 1 " + " ".join(map(str, codes))]) + "\n")
        after, why = show_json(registry, path)
        if after is None:
            tried.append(why)  # refused here (the Deck's order held): try after the next play
            continue
        result["partial_top"] = {"after_line": play_at + 1, "named": codes, "deck_count": len(deck), "refused_before": tried}
        if after["board"]["seats"][1]["deck"] != codes + rest:
            broken.append("partial top: seat 1's Deck is not the codes named and then the rest in their order")
        if after["board"]["seats"][0]["deck"] != shown["board"]["seats"][0]["deck"]:
            broken.append("partial top: the other seat's Deck moved")
        break
    else:
        broken.append(f"partial top: no position took it: {tried}")
    return report("lines", result, broken)


def stage_serve_lines(registry, script, rows, here):
    """serve's refusals before the start, numbers too large, a void and what it allows, drop, and a seed line then a restore."""
    lines = [line for line in script.read_text().splitlines() if line.strip()]
    head = [line for line in lines if P.words(line)[:1] in (["decks"], ["order"])]
    play_ends = [i + 1 for i, line in enumerate(lines) if P.words(line)[:1] == ["play"]]  # the script up to and with each play
    broken, result = [], {}

    def expect(out, ok, what, void=False):
        if bool(out.get("ok")) != ok or bool(out.get("void")) != void:
            broken.append(f"{what}: {out}")
        return out

    # Before the start: refused lines start nothing, so `seed` still sets the start seed.
    with P.Serve(registry) as s:
        expect(s("play 0"), False, "play before decks")
        for line in head:
            expect(s(line), True, f"'{line[:30]}'")
        for bad in ("play 99", "play 99999999999", "top 0 4369465711", "top 1 1", "top 0", "seed 99999999999999999999999", "state now"):
            expect(s(bad), False, f"'{bad}' before the start")
            out = s("seed 98097000")
            if out != {"ok": True, "seed": "start"}:
                broken.append(f"after a refused '{bad}' before the start, seed answered {out}: the duel started")
        st = expect(s("state"), True, "state starts the duel")
        result["line_after_refusals"] = st.get("line")
        if st.get("line") != len(head) + 7:  # the lines taken: the head and the seven seeds
            broken.append(f"refused lines moved the line counter: line {st.get('line')}")
        out = s("seed 98097001")
        if out != {"ok": True, "seed": "reseed"}:
            broken.append(f"seed after the start answered {out}")
    # The same start seed set before the start gives the same duel as a script with that seed line.
    with P.Serve(registry) as s, P.Serve(registry) as t:
        for line in head:
            s(line)
        s("play 99")  # refused, and must not have started the duel on the default seed
        s("seed 98097002")
        t("seed 98097002")
        for line in head:
            t(line)
        if s("hash") != t("hash"):
            broken.append("a refused play before the start changed which duel the start seed makes")
    # Numbers too large, after the start: plain refusals, not void, nothing changed.
    with P.Serve(registry) as s:
        for line in lines[:play_ends[2]]:
            if P.words(line)[:1] != ["top"]:  # a top the differential found refused is refused here too
                expect(s(line), True, f"'{line[:30]}'")
            else:
                s(line)
        before, state = s("hash"), s("state")
        for bad in ("play 99999999999", "restore 99999999999", "drop 99999999999", "seed 999999999999999999999999", "top 1 99999999999999999999999",
                    "order 0 4369465711", "top 0 4369465711", "play 2147483648", "snapshot 1"):
            expect(s(bad), False, f"'{bad}'")
        if s("hash") != before or s("state") != state:
            broken.append("a refused number changed the duel or the line counter")
    # A void, forced by the test hook: everything but restore, drop and quit is refused until a restore.
    with P.Serve(registry, extra=["--test-hooks"]) as s, P.Serve(registry) as linear:
        for line in lines[:play_ends[2]]:
            s(line)
            linear(line)
        h = s("snapshot")["handle"]
        kept = s("state")
        expect(s("test-void 0"), False, "test-void", void=True)
        for line in ("play 0", "top 0 1", "seed 5", "state", "hash", "snapshot", "# a comment", "order 0 1"):
            expect(s(line), False, f"'{line}' after a void", void=True)
        expect(s("drop 999"), False, "drop of no snapshot after a void")
        expect(s(f"restore {h}"), True, "restore after a void")
        if s("state") != kept:
            broken.append("restore after a void did not give back the snapshot's state")
        for line in lines[play_ends[2]:play_ends[5]]:
            out = s(line)
            if P.words(line)[:1] != ["top"]:
                expect(out, True, f"'{line[:30]}' after the restore")
            linear(line)
        if s("hash") != linear("hash"):
            broken.append("after a void and a restore, the duel differs from a linear run")
        result["void"] = "refused all but restore and drop, then followed a linear run"
    # drop: a dropped snapshot is gone.
    with P.Serve(registry) as s:
        for line in head:
            s(line)
        h = s("snapshot")["handle"]
        expect(s(f"drop {h}"), True, "drop")
        expect(s(f"restore {h}"), False, "restore of a dropped snapshot")
        expect(s(f"drop {h}"), False, "drop of a dropped snapshot")
    # A seed line, then a restore: the restore gives back the streams as they were, and the seed line is repeatable. Done at
    # a codes script's own reseed (a random step the differential met with a seed line).
    seeded = []
    for r in rows:
        if r.get("prefix_seed_lines"):
            body = [line for line in (here / "scripts" / f"game-{r['game']}.txt").read_text().splitlines() if line.strip()]
            starts = [i for i, w in enumerate(map(P.words, body)) if w[:1] == ["play"]]
            at = next((i for i, w in enumerate(map(P.words, body)) if w[:1] == ["seed"] and starts and i > starts[0]), None)
            if at is not None and P.words(body[at + 1])[:1] == ["play"]:
                seeded.append((r["game"], body, at))
        if len(seeded) >= 3:
            break
    if not seeded:
        broken.append("no codes script with a seed line after the start to test a restore on")
    for game, body, at in seeded:
        with P.Serve(registry) as s, P.Serve(registry) as linear:
            for line in body[:at]:
                s(line)
            h = s("snapshot")["handle"]
            expect(s(body[at]), True, f"game {game}: '{body[at]}'")
            if s(body[at]).get("seed") != "reseed":
                broken.append(f"game {game}: a seed line after the start did not answer reseed")
            expect(s(body[at + 1]), True, f"game {game}: the seeded play")
            seeded_hash = s("hash")
            expect(s(f"restore {h}"), True, "restore")
            out = s(body[at + 1])
            unseeded_hash = s("hash") if out.get("ok") else None
            expect(s(f"restore {h}"), True, "restore")
            s(body[at])
            s(body[at + 1])
            if s("hash") != seeded_hash:
                broken.append(f"game {game}: the seed line and play after a restore did not repeat")
            for line in body[:at + 2]:
                linear(line)
            if linear("hash") != seeded_hash:
                broken.append(f"game {game}: snapshot, seed, play differs from the same lines run straight")
            result.setdefault("seed_then_restore", []).append({"game": game, "line": at + 1, "seed_changed_the_step": unseeded_hash != seeded_hash})
    return report("serve-lines", result, broken)


def stage_ydk(registry_lists):
    """A .ydk in `decks` through prepare(): it takes one unused registry place, a mirror match from one file takes one, two
    files with one name take two, and a list production refuses is refused."""
    here = TESTS / "ydk"
    shutil.rmtree(here, ignore_errors=True)
    (here / "a").mkdir(parents=True)
    (here / "b").mkdir(parents=True)
    source = Path(registry_lists["blackwing"]).read_text()
    zones = P.decks.parse_ydk(source)
    (here / "mylist.ydk").write_text(source)
    (here / "a" / "list.ydk").write_text(source)
    other = P.decks.parse_ydk(Path(registry_lists["frog_monarch"]).read_text())
    (here / "b" / "list.ydk").write_text(P.ydk_text(other))
    illegal = {**zones, "main": zones["main"] + [zones["main"][0]] * 3}  # four or more copies of one card
    (here / "illegal.ydk").write_text(P.ydk_text(illegal))
    cases = {
        "one list": ("decks mylist.ydk frog_monarch", ["x_mylist", "frog_monarch"], 0),
        "mirror from one file": ("decks mylist.ydk mylist.ydk", ["x_mylist", "x_mylist"], 0),
        "two files of one name": ("decks a/list.ydk b/list.ydk", None, 0),
        "illegal list": ("decks illegal.ydk frog_monarch", None, 3),
    }
    broken, result = [], {}
    for name, (line, want, code) in cases.items():
        script = here / f"{name.replace(' ', '-')}.txt"
        script.write_text(line + "\n")
        done = subprocess.run([sys.executable, str(Path(__file__).with_name("position.py")), "show", str(script), "--json"], capture_output=True, text=True)
        result[name] = {"exit": done.returncode, "stderr": done.stderr.strip()[-200:]}
        if done.returncode != code:
            broken.append(f"{name}: exit {done.returncode}, wanted {code}: {done.stderr.strip()[-300:]}")
            continue
        if code == 3:
            if "not legal in production" not in done.stderr:
                broken.append(f"{name}: refused for another reason: {done.stderr.strip()[-200:]}")
            continue
        shown = json.loads(done.stdout)
        result[name]["decks"] = shown["decks"]
        _, _, reg = P.prepare(script)
        held = dict(line.split() for line in reg.read_text().splitlines())
        if len(held) != 21:
            broken.append(f"{name}: the registry holds {len(held)} lists, not 21")
        if want and shown["decks"] != want:
            broken.append(f"{name}: decks {shown['decks']}, wanted {want}")
        if name == "two files of one name" and (shown["decks"][0] == shown["decks"][1] or not all(d in held for d in shown["decks"])):
            broken.append(f"{name}: the two lists were not kept apart: {shown['decks']}")
        if name == "two files of one name":
            mains = [P.decks.parse_ydk(Path(held[d]).read_text())["main"] for d in shown["decks"]]
            if sorted(mains[0]) != sorted(zones["main"]) or sorted(mains[1]) != sorted(other["main"]):
                broken.append(f"{name}: a seat got the other file's list")
    return report("ydk", result, broken)


def stage_compare(registry, nets):
    """edison_search on a natural position against the loader on a script for it: the same seed, and another seed."""
    deck0, deck1, seed = "blackwing", "frog_monarch", 98090000
    natural = json.loads(binary("natural", "--registry", str(registry), *P.NO_NETS, "--deck0", deck0, "--deck1", deck1, "--seed", str(seed), "--moves", "60",
                                "--policy-seed", str(seed)).stdout)
    name, args = next(iter(nets.items()))
    search = ["--budget", "64", "--depth", "16", "--max-candidates", "4", "--search-seed", "1"]
    done = subprocess.run(["nice", "-n", "19", str(SEARCH_BIN), "rank", "--root", str(ROOT), "--registry", str(registry), *args, "--deck0", deck0, "--deck1", deck1, "--seed", str(seed),
                           "--moves", ",".join(map(str, natural["moves"])) or ",", *search], cwd=ROOT / "scripts", capture_output=True, text=True, check=True)
    reference = json.loads(done.stdout)
    result, broken = {"net": name, "decision": reference["decision"], "moves": len(natural["moves"])}, []
    for tag, script_seed in (("same seed", seed), ("other seed", seed + 1)):
        script = TESTS / f"compare-{script_seed}.txt"
        script.write_text("\n".join([f"seed {script_seed}", f"decks {deck0} {deck1}", "order 0 " + " ".join(map(str, natural["order"][0])),
                                     "order 1 " + " ".join(map(str, natural["order"][1]))] + [f"play {m}" for m in natural["moves"]]) + "\n")
        mine = json.loads(binary("rank", "--registry", str(registry), *args, "--script", str(script), *search).stdout)
        rows_equal = [o["row"] for o in mine["options"]] == [o["row"] for o in reference["options"]]
        logits_equal = [o["logit"] for o in mine["options"]] == [o["logit"] for o in reference["options"]]
        estimates_equal = [(o["deals"], o["mean"], o["error"]) for o in mine["options"]] == [(o["deals"], o["mean"], o["error"]) for o in reference["options"]]
        result[tag] = {"rows_equal": rows_equal, "logits_equal": logits_equal, "value_equal": mine["network_value"] == reference["network_value"],
                       "estimates_equal": estimates_equal, "chosen": [mine["chosen"], reference["chosen"]],
                       "means": [[round(o["mean"], 4) for o in mine["options"]], [round(o["mean"], 4) for o in reference["options"]]]}
        if not (rows_equal and logits_equal):
            broken.append(f"{tag}: rows or logits differ from edison_search")
        if tag == "same seed" and not estimates_equal:
            broken.append("same seed: the search's estimates differ from edison_search's")
    return report("compare", result, broken)


def main():
    global TESTS
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=2100, help="codes games, random play; 420 covers every ordered pair of lists once")
    parser.add_argument("--controls", type=int, default=420, help="games for same-seed, noop and ids each")
    parser.add_argument("--net-games", type=int, default=210, help="codes games with network play, per network")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=None, help="where the stages write (default: $EDISON_POSITION_TESTS or position.py's OUT/tests)")
    args = parser.parse_args()
    if args.workers > 4:
        raise SystemExit("at most 4 processes")
    if args.out:
        TESTS = args.out.resolve()
    TESTS.mkdir(parents=True, exist_ok=True)
    print(json.dumps({"binary": str(BIN), "tests": str(TESTS), "out": str(P.OUT)}), flush=True)
    started = time.time()
    empty = TESTS / "empty.txt"  # a script with no decks line: the training registry as it stands
    empty.write_text("")
    _, _, registry = P.prepare(empty)
    T.native(P.OUT / "nets-round7", 7)
    nets = {f"n{T.L.NUMBER[7]}{k}": [*sc.net_args([f"n{T.L.NUMBER[7]}{k}"]), "--codes-sha", sc.CODES_SHA, *sc.CODE_ARGS] for k in T.B.OPTIMIZERS}
    stage_selftest(registry)

    rows, _ = differential("same-seed", registry, args.controls, args.workers, "same-seed")
    s = summary(rows)
    report("same-seed", s, [] if s["identical_to_end"] == len(rows) else [f"only {s['identical_to_end']} of {len(rows)} games identical to the end"])

    rows, _ = differential("noop", registry, args.controls, args.workers, "noop")
    s = summary(rows)
    unforced = s["stops_by_class"].get("Deck order not forced (top disabled)", 0)
    report("noop", s, [] if unforced >= NOOP_STOP * len(rows) else [f"the negative control passed: only {unforced} of {len(rows)} games stopped on an unforced Deck"])

    codes, codes_here = differential("codes", registry, args.games, args.workers, "codes")
    report("codes", *judge_codes(codes))

    rows, _ = differential("ids", registry, args.controls, args.workers, "ids")
    report("ids", *judge_codes(rows))

    for k, (name, net) in enumerate(nets.items()):
        rows, _ = differential(f"net-{name}", registry, args.net_games, args.workers, "codes", policy="net", seed_base=NET_SEED + 1000 * k, nets=net)
        report(f"net-{name}", *judge_codes(rows))

    stage_replay(registry, codes, codes_here, args.workers)
    stage_serve(registry, codes, codes_here)
    first_script = codes_here / "scripts" / f"game-{codes[0]['game']}.txt"
    stage_refusals(registry, first_script)
    stage_lines(registry, first_script)
    long_script = next(path for path in (codes_here / "scripts" / f"game-{r['game']}.txt" for r in codes)
                       if sum(P.words(line)[:1] == ["play"] for line in path.read_text().splitlines()) >= 10)
    stage_serve_lines(registry, long_script, codes, codes_here)
    stage_ydk(dict(line.split() for line in Path(registry).read_text().splitlines()))
    stage_find_seed(registry, codes, codes_here)
    stage_rank(registry, codes, codes_here, nets)
    stage_compare(registry, nets)

    print(json.dumps({"verdict": "FAIL" if FAILURES else "pass", "failures": FAILURES, "minutes": round((time.time() - started) / 60, 1)}))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
