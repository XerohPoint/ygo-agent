#!/usr/bin/env python3
"""The wide pilot's phase-1 acceptance tests, A to E. Exit 0 only if every one holds. F, the soak, is soak_wide.py.

    nice -n 19 env JAX_PLATFORMS=cpu /home/mada/ygo-agent/.venv/bin/python tools/edison/wide/test_wide.py [--workers 10] [--only A,B,...]

This process runs with the switch off; each part that needs it on starts a child through wide_common.env, and every
child checks which side of the switch it is on before it does anything.

  A  switch off: registry() and load_identity() are what they were (21 lists; identity_v2.json, 800fb1da...), with the
     site directory on PYTHONPATH and without it, and decks has no WIDE
  B  switch on, in a grandchild started as `python x.py` by a wide child, with the CPU and the GPU interpreter: 72 lists,
     the wide map, decks.WIDE. identity_check.py static under the switch. An actor.py worker under the switch plays
     two games of added lists with a widened network. And the ways out: no PYTHONPATH, code list v1, a bad switch
     value, decks.py through run.py, a widened checkpoint under the narrow map, an original under the wide map
  C  identity.py: the file is what build_identity gives on the 72 lists now; no id known under v2 moves or is lost;
     the newly known cards are the 80 chosen and the 36 also known
  D  JAX: each widened network under the wide map against its original under v2, on observations of games of the
     added lists (uniform random and Heuristic play through the certified module): logits and values bitwise equal.
     The negative control, newly known rows zeroed, must differ, and only on observations that hold a newly known id
  E  native: the originals exported under the narrow switch and the widened ones under the wide switch play the
     same seeded games without search on the pinned binary, move for move; the zeroed control must not
Seeds 99900000 to 99999999 only. Output under /home/mada/ygo-agent/build/edison-wide-2026-12-08/test.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wide_common as W  # noqa: E402

OUT = Path("/home/mada/ygo-agent/build/edison-wide-2026-12-08/test")
STARTS = Path("/home/mada/ygo-agent/build/edison-wide-2026-12-08/start")
PINNED_BINARY = "1ab4aac929da2269ef05ae5de4527296bdf9ef2a8f5ab9c11bb4b7bd3434127e"  # build/forward_model/edison_search, as distill2 to 4 pinned it
ROUND8_FILES = {"1702": "980e25e61dd9608445bb0bea68109f453de096594ce1019b29cc506c61206fd9",  # n51<k> in the round-8 games' inputs
                "1703": "9aaeb2d1dd7c80a9ba7f0d1808366ab3802af3e2e59b5d119a3dfd461525715f",
                "1704": "84b6287c4bcc79c560934a281f9a1bbe9059712f1f4771328442e0672ac935c4"}
SEED_COLLECT, SEED_NATIVE, SEED_DRAW, SEED_ACTOR = 99900000, 99920000, 99910000, 99940000
STRIP = ("search_cpu", "total_cpu")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def child(args, wide, python=W.CPU_PYTHON, check=True, extra_env=None):
    """Run this file (or a tool) in a fresh process on one side of the switch. Returns (code, stdout, stderr)."""
    env = W.env(wide=wide)
    env.update(extra_env or {})
    done = subprocess.run([python, *map(str, args)], env=env, capture_output=True, text=True, cwd=W.ROOT)
    if check and done.returncode:
        raise RuntimeError(f"{args[:3]} exited {done.returncode}: {done.stderr[-2000:]}")
    return done.returncode, done.stdout, done.stderr


def last_json(text):
    """The last JSON value printed: a one-line object, or an indented one starting at a line that is "{"."""
    lines = text.strip().splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("{"):
            try:
                return json.loads("\n".join(lines[i:]))
            except ValueError:
                continue
    raise ValueError("no JSON in output")


def starts():
    """{k: (original stem, its sha, widened stem, its sha)}."""
    out = {}
    for k in W.OPTIMIZERS:
        original = W.START / f"kept-all-{k}"
        widened = STARTS / f"widened-{k}"
        summary = json.loads((widened / "summary.json").read_text())
        if summary["source_params_sha256"] != json.loads((original / "summary.json").read_text())["kept_params_sha256"]:
            raise SystemExit(f"{widened} was not widened from {original}")
        out[k] = (original / "kept", summary["source_params_sha256"], widened / "kept", summary["kept_params_sha256"])
    return out


# ---------------------------------------------------------------- children

def c_probe(argv):
    """What decks is in this process, and the same from a grandchild started the ordinary way."""
    sys.path.insert(0, str(W.LEARNER))
    import decks
    reg = decks.registry()
    ident_sha, row_of = decks.load_identity()
    lists = hashlib.sha256()
    for name in sorted(reg):
        lists.update(name.encode() + b"\0" + Path(reg[name]).read_bytes())
    me = {"python": sys.executable, "wide": getattr(decks, "WIDE", None), "lists": sorted(reg), "lists_sha256": lists.hexdigest(),
          "registry_repr_sha256": hashlib.sha256(repr(sorted((k, str(v)) for k, v in reg.items())).encode()).hexdigest(),
          "identity_sha256": ident_sha, "row_of_sha256": hashlib.sha256(row_of.tobytes()).hexdigest(), "identity_path": str(decks.IDENTITY)}
    if argv and argv[0] == "--grandchildren":
        me["grandchildren"] = {}
        for name, python in (("cpu", W.CPU_PYTHON), ("gpu", W.GPU_PYTHON)):
            done = subprocess.run([python, __file__, "--child", "probe"], capture_output=True, text=True)  # inherits this environment
            me["grandchildren"][name] = json.loads(done.stdout) if done.returncode == 0 else {"error": done.stderr[-500:]}
    print(json.dumps(me))


def c_load(argv):
    """Try to load a checkpoint here; print whether it was refused."""
    sys.path.insert(0, str(W.LEARNER))
    import decks
    from actor import load_checkpoint
    try:
        load_checkpoint(argv[0], argv[1])
        print(json.dumps({"wide": getattr(decks, "WIDE", False), "loaded": True}))
    except ValueError as error:
        print(json.dumps({"wide": getattr(decks, "WIDE", False), "loaded": False, "error": str(error)}))


def c_actor(argv):
    """An actor.py worker under the switch: two games of two added lists, a widened network in both seats."""
    W.require_wide()
    import actor
    stem, net_sha, out = argv
    pool = actor.Pool(1, Path(out) / "actor-logs", cell_timeout=600)
    try:
        spec = {"kind": "net", "checkpoint": stem, "sha256": net_sha, "greedy": True, "repeat_guard": True}
        jobs = [{"seed": SEED_ACTOR, "games": 2, "deck0": "w_fl1235s", "deck1": "w_fl84310", "policies": [spec, spec]},
                {"seed": SEED_ACTOR + 10, "games": 2, "deck0": "g_blackwing", "deck1": "w_fl30034s", "policies": [spec, spec]}]
        results = pool.map(jobs)
    finally:
        pool.close()
    print(json.dumps([{"status": r["status"], "duels": len(r.get("duels", [])), "reason": r.get("reason"),
                       "usage_unknown_offered": None if "counters" not in r else int(np.asarray(r["counters"]["usage"])[:, 1, :, 0].sum()),
                       "usage_known_offered": None if "counters" not in r else int(np.asarray(r["counters"]["usage"])[:, 0, :, 0].sum())} for r in results]))


def c_collect(argv):
    """Raw packed observations (ids not yet mapped) of games of the added lists, uniform random and Heuristic play."""
    decks = W.require_wide()
    out, seed = Path(argv[0]), int(argv[1])
    sys.path[:0] = [str(W.ROOT), str(W.ROOT / "ygoenv")]
    os.chdir(W.ROOT / "scripts")
    import ygoenv
    from ygoenv.ygopro import init_module
    from ygoai.edison_policy import Heuristic
    from actor import MAX_OPTIONS, MAX_STEPS
    from obs import OBS_KEYS, audit, normalize_history_turn, pack
    reg = decks.registry()
    init_module(str(decks.DB), str(decks.CODES), {k: str(v) for k, v in reg.items()})
    metadata = decks.card_metadata()
    draw = random.Random(SEED_DRAW)
    names = sorted(reg)
    pairs = []
    for a in decks.WIDE_LISTS:
        b = draw.choice([n for n in names if n != a])
        pairs += [(a, b), (b, a)]
    keep = {k: [] for k in ("cards", "n_rows", "actions", "count", "hist", "decision", "global", "game")}
    games = 0
    for p, (a, b) in enumerate(pairs):
        s = seed + 2 * p
        env = ygoenv.make("YGOPro-v1", env_type="gymnasium", num_envs=2, num_threads=1, seed=s, deck1=a, deck2=b, play_mode="self", player=-1,
                          async_reset=False, greedy_reward=False, oppo_info=False, max_options=MAX_OPTIONS, max_steps=MAX_STEPS,
                          max_episode_steps=MAX_STEPS, timeout=10, verbose=False)
        rng = random.Random(s ^ 0xED150)
        heur = [Heuristic(metadata, s * 2 + seat) for seat in (0, 1)]
        obs, info = env.reset()
        while True:
            ids = np.asarray(info["env_id"])
            order = np.argsort(ids)
            ids = ids[order]
            ob = {k: obs[k][order] for k in OBS_KEYS}
            counts, legal = np.asarray(info["num_options"])[order], np.asarray(info["legal_options"])[order]
            overflow, seats = np.asarray(info["action_overflow"])[order], np.asarray(info["to_play"])[order]
            audit(ob, counts, legal, overflow, len(metadata))
            ob["h_actions_"] = normalize_history_turn(ob["h_actions_"], ob["global_"])
            packed = pack(ob, counts)
            for i in range(len(ids)):
                n = int(packed["n_rows"][i])
                keep["cards"].append(packed["cards"][i, :n].copy())
                keep["n_rows"].append(n)
                keep["actions"].append(packed["actions"][packed["offsets"][i]:packed["offsets"][i + 1]].copy())
                keep["count"].append(int(counts[i]))
                for key in ("hist", "decision", "global"):
                    keep[key].append(packed[key][i].copy())
                keep["game"].append(2 * p + int(ids[i]))
            actions = np.zeros(len(ids), dtype=np.int64)
            for i, (e, c, seat) in enumerate(zip(ids.tolist(), counts.tolist(), seats.tolist())):
                actions[i] = rng.randrange(c) if e == 0 else heur[seat].choose(ob["cards_"][i], ob["global_"][i], ob["actions_"][i, :c])[0]
            obs, _, terminated, truncated, info = env.step(actions, ids)
            if np.any(truncated):
                raise RuntimeError("truncated")
            live = [i for i in range(len(terminated)) if not terminated[i]]
            games += len(terminated) - len(live)
            if not live:
                break
            obs = {k: obs[k][live] for k in OBS_KEYS}
            info = {k: np.asarray(info[k])[live] for k in ("env_id", "num_options", "legal_options", "action_overflow", "to_play")}
    np.savez(out, cards=np.concatenate(keep["cards"]), n_rows=np.asarray(keep["n_rows"]), actions=np.concatenate(keep["actions"]),
             count=np.asarray(keep["count"]), hist=np.stack(keep["hist"]), decision=np.stack(keep["decision"]), glob=np.stack(keep["global"]),
             game=np.asarray(keep["game"]), pairs=np.asarray(pairs))
    print(json.dumps({"games": games, "pairs": len(pairs), "observations": len(keep["n_rows"])}))


def batches(data, size=128):
    """Packed batches as obs.pack returns them, from the collected arrays."""
    row_at = np.r_[0, np.cumsum(data["n_rows"])]
    act_at = np.r_[0, np.cumsum(data["count"])]
    total = len(data["n_rows"])
    for lo in range(0, total, size):
        hi = min(total, lo + size)
        width = int(data["n_rows"][lo:hi].max())
        cards = np.zeros((hi - lo, width, 45), dtype=np.uint8)
        for i in range(lo, hi):
            cards[i - lo, :data["n_rows"][i]] = data["cards"][row_at[i]:row_at[i + 1]]
        yield {"cards": cards, "n_rows": data["n_rows"][lo:hi].copy(), "actions": data["actions"][act_at[lo]:act_at[hi]].copy(),
               "offsets": act_at[lo:hi + 1] - act_at[lo], "hist": data["hist"][lo:hi].copy(), "decision": data["decision"][lo:hi].copy(),
               "global": data["glob"][lo:hi].copy()}


def c_infer(argv):
    """Logits and values of networks on the collected observations, through NetPolicy.infer (which applies this process's map)."""
    side, data_path, out = argv[0], Path(argv[1]), Path(argv[2])
    nets = json.loads(argv[3])  # [[label, stem, sha], ...]
    decks = W.require_wide() if side == "wide" else W.require_narrow()
    import actor
    data = dict(np.load(data_path))
    result = {}
    for label, stem, net_sha in nets:
        policy = actor.NetPolicy(stem, net_sha)
        logits, values = [], []
        for packed in batches(data):
            lg, va = policy.infer(packed)
            logits.append(lg)
            values.append(va)
        result[f"{label}_logits"] = np.concatenate(logits)
        result[f"{label}_values"] = np.concatenate(values)
    np.savez(out, **result)
    print(json.dumps({"side": side, "wide": getattr(decks, "WIDE", False), "nets": [n[0] for n in nets]}))


def c_native(argv):
    """Export these networks on this side of the switch and play the jobs on the pinned binary without search."""
    arm, plan_path, out, workers = argv[0], Path(argv[1]), Path(argv[2]), int(argv[3])
    nets = json.loads(argv[4])  # {k: [stem, sha]}
    decks = W.require_narrow() if arm == "original" else W.require_wide()
    sys.path.insert(0, str(W.ROOT / "tools/edison/search"))
    import search_common as sc
    from export_net import export
    if sha(sc.BIN) != PINNED_BINARY:
        raise SystemExit("build/forward_model/edison_search is not the pinned binary")
    plan = json.loads(plan_path.read_text())
    here = out / arm
    (here / "nets").mkdir(parents=True, exist_ok=True)
    made, rows = {}, set()
    for k, (stem, net_sha) in nets.items():
        made[k] = export(stem, here / "nets" / f"gauntlet-{k}.ednet", net_sha)
        rows.add(made[k]["id_row_sha256"])
    if len(rows) != 1:
        raise SystemExit("the networks carry different identity maps")
    sc.use_code_list_v2({f"n{k}": made[k]["params_sha256"] for k in nets}, here / "nets", rows.pop())
    # The same 72 paths on both sides of the switch: a narrow process's registry() has only the 21, and the binary
    # is told its lists by the registry file alone.
    reg = {**decks.registry(), **{l["name"]: W.ROOT / l["ydk"] for l in json.loads(W.LISTS.read_text())["lists"]}}
    if len(reg) != 72:
        raise SystemExit("expected 72 lists")
    games = {}
    for g, group in enumerate(plan["groups"]):
        sc.REGISTRY = here / f"registry-{g}.txt"
        sc.REGISTRY.write_text("".join(f"{k} {Path(reg[k]).resolve()}\n" for k in sorted(group["lists"])))
        lines = [sc.job_line(*job) for job in group["jobs"]]
        games.update(sc.play(lines, here / f"group-{g}", workers, fresh=True))
    (here / "games.json").write_text(json.dumps(games) + "\n")
    print(json.dumps({"arm": arm, "wide": getattr(decks, "WIDE", False), "games": len(games),
                      "exports": {k: {f: v[f] for f in ("params_sha256", "file_sha256", "id_row_sha256")} for k, v in made.items()}}))


CHILDREN = {"probe": c_probe, "load": c_load, "actor": c_actor, "collect": c_collect, "infer": c_infer, "native": c_native}


# ---------------------------------------------------------------- tests

class Report:
    def __init__(self):
        self.failed, self.data = [], {}

    def check(self, part, name, ok, detail=None):
        print(f"{'pass' if ok else 'FAIL'} {part}: {name}" + (f"  {json.dumps(detail)}" if detail is not None else ""), flush=True)
        if not ok:
            self.failed.append(f"{part}: {name}")


def test_a(r):
    v2 = json.loads((W.LEARNER / "identity_v2.json").read_text())
    plain_env = W.env(wide=False)
    plain = json.loads(subprocess.run([W.CPU_PYTHON, __file__, "--child", "probe"], env=plain_env, capture_output=True, text=True, check=True, cwd=W.ROOT).stdout)
    inert_env = dict(plain_env, PYTHONPATH=str(W.SITE))  # the site directory present, the switch off
    inert = json.loads(subprocess.run([W.CPU_PYTHON, __file__, "--child", "probe"], env=inert_env, capture_output=True, text=True, check=True, cwd=W.ROOT).stdout)
    zero = json.loads(subprocess.run([W.CPU_PYTHON, __file__, "--child", "probe"], env=dict(inert_env, EDISON_WIDE="0"), capture_output=True, text=True, check=True, cwd=W.ROOT).stdout)
    r.check("A", "switch off: 21 lists, the names identity_v2.json was built from", plain["lists"] == sorted(v2["training_lists"]) and len(plain["lists"]) == 21)
    r.check("A", "switch off: load_identity() is identity_v2.json, sha 800fb1da...", plain["identity_sha256"] == W.IDENTITY_V2_SHA == sha(W.LEARNER / "identity_v2.json"))
    r.check("A", "switch off: decks has no WIDE", plain["wide"] is None)
    same = all({k: v for k, v in x.items() if k != "python"} == {k: v for k, v in plain.items() if k != "python"} for x in (inert, zero))
    r.check("A", "the site directory on PYTHONPATH with the switch unset or 0 changes nothing", same)
    r.data["A"] = {"lists": len(plain["lists"]), "identity_sha256": plain["identity_sha256"], "lists_sha256": plain["lists_sha256"]}


def test_b(r, starts_, out):
    lists = json.loads(W.LISTS.read_text())["lists"]
    v2 = json.loads((W.LEARNER / "identity_v2.json").read_text())
    want = sorted(list(v2["training_lists"]) + [l["name"] for l in lists])
    _, text, _ = child([__file__, "--child", "probe", "--grandchildren"], wide=True)
    me = json.loads(text)
    wide_sha = sha(W.IDENTITY_WIDE)
    for who, p in (("wide child", me), ("grandchild, CPU", me["grandchildren"]["cpu"]), ("grandchild, GPU", me["grandchildren"]["gpu"])):
        ok = p.get("wide") is True and p.get("lists") == want and p.get("identity_sha256") == wide_sha
        r.check("B", f"{who} ({p.get('python', '?')}): 72 lists, the wide map, decks.WIDE", ok, None if ok else p)
    code, text, err = child([W.ROOT / "tools/edison/heldout/identity_check.py", "static"], wide=True, check=False)
    static = last_json(text) if code == 0 else {"error": err[-300:]}
    r.check("B", "identity_check.py static under the switch agrees with identity_wide.json for every id", code == 0 and static.get("different") == [] and static.get("identity_sha256") == wide_sha, static)
    k = W.OPTIMIZERS[0]
    _, text, _ = child([__file__, "--child", "actor", str(starts_[k][2]), starts_[k][3], out], wide=True)
    played = json.loads(text)
    r.check("B", "an actor.py worker under the switch plays added lists with a widened network", all(c["status"] == "PASS" and c["duels"] == 2 for c in played), played)
    # The ways out.
    code, _, err = child([HERE / "widen.py", "--start", "--output-dir", out / "never"], wide=False, check=False, extra_env={"EDISON_WIDE": "1"})
    r.check("B", "EDISON_WIDE=1 without the site directory: a wide tool refuses", code != 0 and "switch is off" in err and not (out / "never").exists())
    code, _, err = child(["-c", f"import sys; sys.path.insert(0, {str(W.LEARNER)!r}); import decks"], wide=True, check=False, extra_env={"EDISON_CODE_LIST": "v1"})
    r.check("B", "the switch on code list v1: import decks fails", code != 0 and "EDISON_CODE_LIST=v2" in err)
    code, _, err = child(["-c", "pass"], wide=False, check=False, extra_env={"EDISON_WIDE": "yes", "PYTHONPATH": str(W.SITE)})
    r.check("B", "a switch value other than 1, 0 or unset stops the interpreter", code != 0)
    code, _, err = child([HERE / "run.py", W.LEARNER / "decks.py", "identity"], wide=False, check=False)
    r.check("B", "run.py refuses decks.py as a script", code != 0 and "frozen" in err)
    code, _, err = child(["-c", f"import sys; sys.path.insert(0, {str(W.LEARNER)!r}); import decks; decks.write_codelist_v2()"], wide=True, check=False)
    r.check("B", "the code-list writers refuse under the switch", code != 0 and "not written under it" in err)
    for side, stem, net_sha, what in ((False, starts_[k][2], starts_[k][3], "a widened checkpoint under the narrow map"),
                                      (True, starts_[k][0], starts_[k][1], "an original checkpoint under the wide map")):
        _, text, _ = child([__file__, "--child", "load", stem, net_sha], wide=side)
        got = json.loads(text)
        r.check("B", f"{what} is refused", got["loaded"] is False and "identity map" in got["error"] and got["wide"] == side, got)
    for side, stem, net_sha, what in ((True, starts_[k][2], starts_[k][3], "a widened checkpoint under the wide map"),
                                      (False, starts_[k][0], starts_[k][1], "an original checkpoint under the narrow map")):
        _, text, _ = child([__file__, "--child", "load", stem, net_sha], wide=side)
        r.check("B", f"{what} loads", json.loads(text)["loaded"] is True)
    r.data["B"] = {"lists": len(want), "identity_wide_sha256": wide_sha, "static": static, "actor": played}


def test_c(r):
    code, text, err = child([HERE / "identity.py"], wide=True, check=False)
    rep = last_json(text) if text.strip() else {"error": err[-500:]}
    r.check("C", "identity_wide.json is what build_identity gives on the 72 lists", code == 0, None if code == 0 else rep)
    r.check("C", "every id known under v2 reads the same row under the wide map", rep.get("moved_rows") == [] and rep.get("no_longer_known") == [])
    r.check("C", "for every id, the v2 row of its wide row is its v2 row (wide rows become v2 rows by one lookup)", rep.get("v2_of_wide_row_is_v2_row") is True)
    e = rep.get("expected_cards", {})
    r.check("C", "the newly known cards are exactly the 80 chosen and the 36 also known", e.get("together") == 116 and rep.get("newly_known", {}).get("cards") == 116
            and not (e.get("chosen_not_known") or e.get("also_known_not_known") or e.get("known_but_not_expected")), e)
    r.data["C"] = rep


def any_in(flags, at):
    """Per segment [at[i], at[i+1]): whether any flag is set. Empty segments are False."""
    total = np.r_[0, np.cumsum(flags.astype(np.int64))]
    return total[at[1:]] - total[at[:-1]] > 0


def test_d(r, starts_, out, zero):
    data = out / "observations.npz"
    t0 = time.time()
    _, text, _ = child([__file__, "--child", "collect", data, SEED_COLLECT], wide=True)
    collected = json.loads(text)
    sys.path.insert(0, str(W.LEARNER))
    decks = W.require_narrow()
    _, v2 = decks.load_identity(W.LEARNER / "identity_v2.json")
    _, wide = decks.load_identity(W.IDENTITY_WIDE)
    new_ids = np.nonzero(wide != v2)[0]
    d = dict(np.load(data))
    row_at, act_at = np.r_[0, np.cumsum(d["n_rows"])], np.r_[0, np.cumsum(d["count"])]
    ident = lambda a, c: (a[..., c].astype(np.int32) << 8) + a[..., c + 1]
    in_cards = any_in(np.isin(ident(d["cards"], 0), new_ids), row_at)
    in_actions = any_in(np.isin(ident(d["actions"], 1), new_ids), act_at)
    in_hist = np.isin(ident(d["hist"], 1), new_ids).any(axis=1)
    holds = in_cards | in_actions | in_hist
    seen_new = np.unique(np.r_[ident(d["cards"], 0), ident(d["actions"], 1), ident(d["hist"], 1).ravel()])
    seen_new = np.intersect1d(seen_new, new_ids)
    counts = {"observations": int(len(holds)), "holding_a_newly_known_id": int(holds.sum()), "in_card_rows": int(in_cards.sum()),
              "in_offered_actions": int(in_actions.sum()), "in_own_history": int(in_hist.sum()),
              "newly_known_ids_seen": int(len(seen_new)), "newly_known_ids": int(len(new_ids)), **collected}
    nets_narrow = [[f"o{k}", str(s[0]), s[1]] for k, s in starts_.items()]
    nets_wide = [[f"w{k}", str(s[2]), s[3]] for k, s in starts_.items()] + [[f"z{k}", str(zero[k][0]), zero[k][1]] for k in starts_]
    child([__file__, "--child", "infer", "narrow", data, out / "infer-narrow.npz", json.dumps(nets_narrow)], wide=False)
    child([__file__, "--child", "infer", "wide", data, out / "infer-wide.npz", json.dumps(nets_wide)], wide=True)
    a, b = dict(np.load(out / "infer-narrow.npz")), dict(np.load(out / "infer-wide.npz"))
    for k in starts_:
        for what in ("logits", "values"):
            o, w, z = a[f"o{k}_{what}"], b[f"w{k}_{what}"], b[f"z{k}_{what}"]
            r.check("D", f"{k} {what}: widened under wide == original under v2, bitwise ({len(o)} numbers)",
                    o.shape == w.shape and o.tobytes() == w.tobytes() and np.isfinite(o).all())
            per_obs = np.abs(o - z) > 0
            if what == "logits":
                per_obs = any_in(per_obs, act_at)
            r.check("D", f"{k} {what}: zeroed control differs on observations holding a newly known id, and only there",
                    per_obs.any() and not per_obs[~holds].any(),
                    {"differ": int(per_obs.sum()), "of_holding": int(holds.sum()), "differ_without_a_new_id": int(per_obs[~holds].sum())})
    r.check("D", "thousands of compared observations hold a newly known id", counts["holding_a_newly_known_id"] >= 2000, counts)
    counts["seconds"] = round(time.time() - t0, 1)
    r.data["D"] = counts


def native_plan(out):
    """Six registries of 21 lists. Each added list is in one of them with lists drawn by seed to fill it, and plays two
    opponents from its registry in both seats with each network, the same network in both seats."""
    sys.path.insert(0, str(W.LEARNER))
    lists = [l["name"] for l in json.loads(W.LISTS.read_text())["lists"]]
    old = sorted(json.loads((W.LEARNER / "identity_v2.json").read_text())["training_lists"])
    draw = random.Random(SEED_DRAW + 1)
    added = lists[:]
    draw.shuffle(added)
    chunks = [added[i::6] for i in range(6)]
    groups, seed = [], SEED_NATIVE
    for g, chunk in enumerate(chunks):
        others = sorted(set(old + lists) - set(chunk))
        members = chunk + draw.sample(others, 21 - len(chunk))
        jobs = []
        for a in chunk:
            for b in draw.sample([m for m in members if m != a], 2):
                for d0, d1 in ((a, b), (b, a)):
                    for k in W.OPTIMIZERS:
                        jobs.append([f"t{g}_{len(jobs):03d}_{k}", d0, d1, seed, -1, f"n{k}", 0, 0, 0, 0.0, 1, 0, 0, f"n{k}"])
                    seed += 1
        groups.append({"lists": sorted(members), "jobs": jobs})
    if seed > SEED_NATIVE + 10000:
        raise SystemExit("native seeds overflow their block")
    (out / "native-plan.json").write_text(json.dumps({"groups": groups}, indent=1) + "\n")
    return out / "native-plan.json", sum(len(g["jobs"]) for g in groups)


def test_e(r, starts_, out, zero, workers):
    t0 = time.time()
    plan, n_jobs = native_plan(out)
    arms = {"original": {k: [str(s[0]), s[1]] for k, s in starts_.items()},
            "widened": {k: [str(s[2]), s[3]] for k, s in starts_.items()},
            "zeroed": {k: [str(zero[k][0]), zero[k][1]] for k in starts_}}
    told = {}
    for arm, nets in arms.items():
        _, text, _ = child([__file__, "--child", "native", arm, plan, out / "native", workers, json.dumps(nets)], wide=arm != "original")
        told[arm] = last_json(text)
    games = {arm: json.loads((out / "native" / arm / "games.json").read_text()) for arm in arms}
    strip = lambda g: {k: v for k, v in g.items() if k not in STRIP}
    o, w, z = games["original"], games["widened"], games["zeroed"]
    ok_games = [j for j in o if o[j].get("status") == "OK"]
    r.check("E", f"every planned game was played in each arm ({n_jobs})", all(len(games[a]) == n_jobs for a in arms))
    r.check("E", "the original files are the round-8 games' kept-all files, byte for byte",
            all(told["original"]["exports"][k]["file_sha256"] == ROUND8_FILES[k] for k in W.OPTIMIZERS), {k: told["original"]["exports"][k]["file_sha256"] for k in W.OPTIMIZERS})
    r.check("E", "the two arms carry different identity maps", told["original"]["exports"]["1702"]["id_row_sha256"] != told["widened"]["exports"]["1702"]["id_row_sha256"])
    same = [j for j in o if j in w and strip(o[j]) == strip(w[j])]
    r.check("E", "widened (wide map) and original (v2 map) play identical games: moves, seats, counts, crc, winner", len(same) == n_jobs,
            {"identical": len(same), "of": n_jobs, "ok_games": len(ok_games), "void": n_jobs - len(ok_games)})
    differ = [j for j in o if j in z and (o[j].get("moves"), o[j].get("winner")) != (z[j].get("moves"), z[j].get("winner"))]
    r.check("E", "the zeroed control plays different games", len(differ) > 0, {"different": len(differ), "of": n_jobs})
    winners = {}
    for j in ok_games:
        winners[o[j]["winner"]] = winners.get(o[j]["winner"], 0) + 1
    r.data["E"] = {"games_per_arm": n_jobs, "ok": len(ok_games), "identical": len(same), "zeroed_different": len(differ),
                   "winners": winners, "decisions": sum(o[j].get("decisions", 0) for j in ok_games), "exports": {a: t["exports"] for a, t in told.items()},
                   "seconds": round(time.time() - t0, 1)}


def make_zeroed(starts_, out):
    zero = {}
    for k, (stem, net_sha, _, _) in starts_.items():
        _, text, _ = child([HERE / "widen.py", stem, out / f"zeroed-{k}" / "kept", "--expect-sha", net_sha, "--zero"], wide=True)
        zero[k] = (out / f"zeroed-{k}" / "kept", json.loads(text)["params_sha256"])
    return zero


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--child", nargs=argparse.REMAINDER)
    parser.add_argument("--only", default="A,B,C,D,E")
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    if args.child:
        return CHILDREN[args.child[0]](args.child[1:])
    if os.environ.get("EDISON_WIDE"):
        raise SystemExit("run the tests with the switch off: they turn it on where they need it")
    if args.workers > 10:
        parser.error("at most 10 workers")
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    r = Report()
    parts = set(args.only.split(","))
    starts_ = starts()
    zero = make_zeroed(starts_, args.out) if parts & {"D", "E"} else None
    if "A" in parts:
        test_a(r)
    if "B" in parts:
        test_b(r, starts_, args.out)
    if "C" in parts:
        test_c(r)
    if "D" in parts:
        test_d(r, starts_, args.out, zero)
    if "E" in parts:
        test_e(r, starts_, args.out, zero, args.workers)
    r.data["failed"] = r.failed
    r.data["seconds"] = round(time.time() - started, 1)
    (args.out / f"report-{'-'.join(sorted(parts))}.json").write_text(json.dumps(r.data, indent=1, default=str) + "\n")
    print(json.dumps({"failed": r.failed, "seconds": r.data["seconds"]}))
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
