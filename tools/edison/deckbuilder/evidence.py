#!/usr/bin/env python3
"""M4 evidence from games already played: the held-out block of the M3 Stage B test (747 builds, each against the 21
training lists in both seats). No new game is played.

  extract   read the test's chunks into one array: wins[build, column, opponent, seat] of 4 games
  analyze   how repeatable a build's score is, how the retrained and baseline networks agree, how far the pilot
            changes a build's score, whether tournament placement relates to it, and how well card counts predict it

Usage: evidence.py extract|analyze. The array goes to build/edison-m4-2026-11-17/held.npz and the summary to
tests/edison/reports/m4-evidence-2026-11-17/existing-games.json.
"""
import gzip
import glob
import json
import os
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "4")
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
BUILD = Path("/home/mada/ygo-agent/build")
D = str(BUILD / "edison-stage-b-2026-11-12/stage-b-91b27ba9e1d934bc")
ARRAY = BUILD / "edison-m4-2026-11-17/held.npz"
REPORT = ROOT / "tests/edison/reports/m4-evidence-2026-11-17/existing-games.json"
LISTS = json.loads((ROOT / "tools/edison/heldout/stage-b-lists.json").read_text())

HELD = sorted(r["name"] for r in LISTS["lists"])
TRAINING = sorted(LISTS["training_lists"])
COLS = [("pilot", "1702"), ("pilot", "1703"), ("pilot", "1704"), ("face", "1702"), ("face", "1703"), ("face", "1704"), ("mirror", "heuristic"),
        ("base", "1702"), ("base", "1703"), ("base", "1704")]
def one(path):
    out = []
    for row in json.load(gzip.open(path))["rows"]:
        if row["block"] != "held": continue
        wins = sum(d["winner"] == row["seat"] for d in row["duels"])
        steps = sum(d["steps"] for d in row["duels"])
        out.append((row["list"], row["arm"], row["policy"], row["opponent"], row["seat"], wins, len(row["duels"]), steps))
    return out



def extract():
    held, training = HELD, TRAINING
    with Pool(8) as p: parts = p.map(one, sorted(glob.glob(D + "/chunk-*.json.gz")))
    ARRAY.parent.mkdir(parents=True, exist_ok=True)
    w = np.zeros((len(held), len(COLS), len(training), 2), dtype=np.int16); g = np.zeros_like(w); st = np.zeros(w.shape, dtype=np.int32)
    hi = {n: i for i, n in enumerate(held)}; ti = {n: i for i, n in enumerate(training)}; ci = {c: i for i, c in enumerate(COLS)}
    policies = set()
    for part in parts:
        for lst, arm, pol, opp, seat, wins, games, steps in part:
            policies.add((arm, pol))
            key = ci.get((arm, pol if arm != "mirror" else "heuristic"))
            if key is None: continue
            w[hi[lst], key, ti[opp], seat] += wins; g[hi[lst], key, ti[opp], seat] += games; st[hi[lst], key, ti[opp], seat] += steps
    print(sorted(policies)); print(g.min(), g.max(), w.sum(), g.sum())
    np.savez(ARRAY, wins=w, games=g, steps=st, held=np.array(held), training=np.array(training), cols=np.array([f"{a}:{b}" for a, b in COLS]))


def analyze():
    z = np.load(ARRAY)
    w, g = z["wins"].astype(float), z["games"].astype(float)
    held = list(z["held"])
    L = {r["name"]: r for r in LISTS["lists"]}
    M = {("h_" + r["list_id"]): r for r in json.loads((ROOT / "assets/edison/corpus/manifest.json").read_text())["lists"]}
    arch = np.array([L[n]["archetype"] for n in held])
    rng = np.random.default_rng(1)

    def rate(cols, cells=None):
        ww, gg = w[:, cols].sum(1), g[:, cols].sum(1)          # build x opp x seat
        if cells is not None: ww, gg = ww.reshape(len(held), -1)[:, cells], gg.reshape(len(held), -1)[:, cells]
        return ww.reshape(len(held), -1).sum(1) / gg.reshape(len(held), -1).sum(1)
    P, F, MI, B = [0, 1, 2], [3, 4, 5], [6], [7, 8, 9]
    pilot, face, mirror, base = rate(P), rate(F), rate(MI), rate(B)
    def demean(x):
        out = x.copy()
        for a in set(arch): out[arch == a] -= x[arch == a].mean()
        return out
    big = np.array([Counter(arch)[a] >= 10 for a in arch])
    def corr(x, y): return float(np.corrcoef(x, y)[0, 1])
    def spear(x, y):
        rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y)); return corr(rx, ry)
    def split_half(cols, within=False, reps=200):
        rs = []
        for _ in range(reps):
            perm = rng.permutation(42); a, b = rate(cols, perm[:21]), rate(cols, perm[21:])
            if within: a, b = demean(a)[big], demean(b)[big]
            r = corr(a, b); rs.append(2 * r / (1 + r))
        return float(np.mean(rs))
    out = {}
    out["builds"] = len(held); out["archetypes_with_10_or_more"] = int(len({a for a in arch[big]})); out["builds_in_them"] = int(big.sum())
    out["sd_of_build_rates"] = {k: round(float(v.std()), 4) for k, v in (("pilot", pilot), ("base", base), ("mirror", mirror), ("face", face))}
    out["sd_within_archetype"] = {k: round(float(demean(v)[big].std()), 4) for k, v in (("pilot", pilot), ("base", base), ("mirror", mirror), ("face", face))}
    out["sampling_se_per_build"] = {"pilot_504_games": round(float(np.sqrt(pilot * (1 - pilot) / 504).mean()), 4), "mirror_168_games": round(float(np.sqrt(mirror * (1 - mirror) / 168).mean()), 4)}
    out["reliability_split_half"] = {k: round(split_half(c), 3) for k, c in (("pilot", P), ("base", B), ("mirror", MI), ("face", F))}
    out["reliability_within_archetype"] = {k: round(split_half(c, True), 3) for k, c in (("pilot", P), ("base", B), ("mirror", MI), ("face", F))}
    out["one_optimizer_reliability"] = {"pilot_1702": round(split_half([0]), 3), "within": round(split_half([0], True), 3)}
    out["between_optimizers_pilot"] = {"1702_1703": round(corr(rate([0]), rate([1])), 3), "1702_1704": round(corr(rate([0]), rate([2])), 3), "within_1702_1703": round(corr(demean(rate([0]))[big], demean(rate([1]))[big]), 3)}
    out["pilot_vs_base"] = {"pearson": round(corr(pilot, base), 3), "spearman": round(spear(pilot, base), 3), "within_archetype": round(corr(demean(pilot)[big], demean(base)[big]), 3)}
    out["pilot_vs_mirror"] = {"pearson": round(corr(pilot, mirror), 3), "within_archetype": round(corr(demean(pilot)[big], demean(mirror)[big]), 3)}
    out["pilot_vs_being_faced"] = {"pearson": round(corr(pilot, 1 - face), 3), "within_archetype": round(corr(demean(pilot)[big], demean(1 - face)[big]), 3)}
    out["mirror_vs_being_faced"] = {"pearson": round(corr(mirror, 1 - face), 3), "within_archetype": round(corr(demean(mirror)[big], demean(1 - face)[big]), 3)}
    # placement
    pct = np.array([min(a["placement"] / max(a["event_size"], 1) for a in M[n]["appearances"]) if n in M else np.nan for n in held])
    size = np.array([max(a["event_size"] for a in M[n]["appearances"]) if n in M else np.nan for n in held])
    best = np.array([min(a["placement"] for a in M[n]["appearances"]) if n in M else np.nan for n in held])
    ok = ~np.isnan(pct)
    out["placement"] = {"builds_with_one": int(ok.sum()), "pilot_vs_placement_share_spearman": round(spear(pilot[ok], -pct[ok]), 3),
                        "within_archetype": round(corr(demean(pilot)[big & ok], demean(-pct)[big & ok]), 3),
                        "winners_first_place": int((best == 1).sum()), "pilot_first_place": round(float(pilot[best == 1].mean()), 4), "pilot_others": round(float(pilot[best > 1].mean()), 4),
                        "mirror_first_place": round(float(mirror[best == 1].mean()), 4), "mirror_others": round(float(mirror[best > 1].mean()), 4)}
    # surrogate: card counts -> pilot rate
    decks = json.loads((BUILD / "edison-stage-b-2026-11-12/extra-decks.json").read_text())
    def cards(name):
        c = Counter()
        for line in open(decks[name]):
            line = line.strip()
            if line and line[0].isdigit(): c[int(line)] += 1
        return c
    bags = [cards(n) for n in held]
    vocab = sorted({c for b in bags for c in b}); vi = {c: i for i, c in enumerate(vocab)}
    X = np.zeros((len(held), len(vocab)))
    for i, b in enumerate(bags):
        for c, k in b.items(): X[i, vi[c]] = k
    def ridge_cv(y, folds, lam):
        pred = np.zeros(len(y))
        for f in set(folds):
            tr, te = folds != f, folds == f
            mu = y[tr].mean(); Xm = X[tr].mean(0)
            A = X[tr] - Xm
            beta = np.linalg.solve(A.T @ A + lam * np.eye(X.shape[1]), A.T @ (y[tr] - mu))
            pred[te] = mu + (X[te] - Xm) @ beta
        return pred
    folds_random = rng.integers(0, 10, len(held))
    folds_arch = np.array([sorted(set(arch)).index(a) for a in arch])
    sur = {"cards": len(vocab)}
    for target, y in (("pilot", pilot), ("base", base), ("mirror", mirror)):
        for name, folds in (("random_10_fold", folds_random), ("leave_archetype_out", folds_arch)):
            best_r = None
            for lam in (3, 10, 30):
                p = ridge_cv(y, folds, lam)
                r2 = 1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()
                if best_r is None or r2 > best_r[1]: best_r = (lam, r2, corr(y, p), spear(y, p), corr(demean(y)[big], demean(p)[big]))
            sur[f"{target}/{name}"] = {"lambda": best_r[0], "r2": round(best_r[1], 3), "pearson": round(best_r[2], 3), "spearman": round(best_r[3], 3), "within_archetype_pearson": round(best_r[4], 3)}
    # archetype-mean baseline under random folds
    p = np.zeros(len(held))
    for f in set(folds_random):
        tr, te = folds_random != f, folds_random == f
        means = {a: pilot[tr & (arch == a)].mean() if (tr & (arch == a)).any() else pilot[tr].mean() for a in set(arch)}
        p[te] = [means[a] for a in arch[te]]
    sur["pilot/archetype_mean_baseline_random_10_fold"] = {"r2": round(1 - ((pilot - p) ** 2).sum() / ((pilot - pilot.mean()) ** 2).sum(), 3), "pearson": round(corr(pilot, p), 3)}
    out["surrogate_ridge_on_card_counts"] = sur
    # throughput: decisions per game
    st = z["steps"].astype(float)
    out["decisions_per_game"] = {"pilot": round(float(st[:, P].sum() / g[:, P].sum()), 1), "mirror": round(float(st[:, MI].sum() / g[:, MI].sum()), 1)}
    print(json.dumps(out, indent=1)); REPORT.parent.mkdir(parents=True, exist_ok=True); REPORT.write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    {"extract": extract, "analyze": analyze}[sys.argv[1]]()
