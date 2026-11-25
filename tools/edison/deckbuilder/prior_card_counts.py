#!/usr/bin/env python3
"""M4 evidence, offline. Does a card-count ridge fit on Stage B's net-against-heuristic scores predict net-against-net scores of the damaged lists?"""
import json, os, sys
os.environ["EDISON_CODE_LIST"] = "v2"; os.environ.setdefault("OMP_NUM_THREADS", "4")
from collections import Counter
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[3]
os.chdir(ROOT)
sys.path[:0] = ["tools/edison/deckbuilder", "tools/edison/learner"]
import sensitivity as S, decks as R
z = np.load("/home/mada/ygo-agent/build/edison-m4-2026-11-17/held.npz")
w, g = z["wins"].astype(float), z["games"].astype(float); held = list(z["held"])
pilot = w[:, :3].sum(axis=(1, 2, 3)) / g[:, :3].sum(axis=(1, 2, 3))
decks = json.loads(Path("/home/mada/ygo-agent/build/edison-stage-b-2026-11-12/extra-decks.json").read_text())
def bag(path, main_only=True):
    zn = R.parse_ydk(Path(path).read_text()); return Counter(zn["main"])
bags = [bag(decks[n]) for n in held]
made, swaps = S.variants()
vocab = sorted({c for b in bags for c in b} | {c for v in made.values() for m, _ in v.values() for c in m}); vi = {c: i for i, c in enumerate(vocab)}
def vec(b):
    x = np.zeros(len(vocab))
    for c, k in b.items(): x[vi[c]] = k
    return x
X = np.array([vec(b) for b in bags]); seen = X.sum(0) > 0
def fit(lam):
    mu, Xm = pilot.mean(), X.mean(0); A = X - Xm
    beta = np.linalg.solve(A.T @ A + lam * np.eye(len(vocab)), A.T @ (pilot - mu)); return mu, Xm, beta
rep = json.load(open("tests/edison/reports/m4-evidence-2026-11-17/sensitivity.json"))
names = S.training(); out = {}
for lam in (3, 10, 30):
    mu, Xm, beta = fit(lam)
    pred = {n: {lv: float(mu + (vec(Counter(made[n][lv][0])) - Xm) @ beta) for lv in S.LEVELS} for n in names}
    meas = rep["per_list"]
    a = np.array([pred[n]["0"] for n in names]); b = np.array([meas[n]["0"] for n in names])
    d = {lv: (np.array([pred[n][lv] - pred[n]["0"] for n in names]), np.array([meas[n][lv] - meas[n]["0"] for n in names])) for lv in S.LEVELS[1:]}
    out[lam] = {"undamaged_lists_pred_vs_measured_r": round(float(np.corrcoef(a, b)[0, 1]), 3),
                "predicted_mean_change": {lv: round(float(p.mean()), 4) for lv, (p, m) in d.items()},
                "change_pred_vs_measured_r_all_levels": round(float(np.corrcoef(np.concatenate([p for p, m in d.values()]), np.concatenate([m for p, m in d.values()]))[0, 1]), 3),
                "k3_change_pred_vs_measured_r": round(float(np.corrcoef(*d["k3"])[0, 1]), 3)}
# where does the true repair rank among single swaps of the k3 and d3 lists?
mu, Xm, beta = fit(10)
known = {int(k) for k in json.loads(R.IDENTITY.read_text())["known"]}; codes = R.load_codes()[1]
known_codes = sorted({codes[i] for i in known if i in codes} & set(vocab))
legal = json.loads(Path("assets/edison/legality.json").read_text()); limit = {r["code"]: r["limit"] for r in legal["restrictions"]}
ranks = {"d3": [], "k3": []}; cut_hits = {"d3": [], "k3": []}
for n in names:
    for lv in ("d3", "k3"):
        main = Counter(made[n][lv][0]); wrong = {b for a, b in swaps[n][lv]}; right = [a for a, b in swaps[n][lv]]
        cand = []
        for a in main:
            for b in known_codes:
                if b == a or main[b] >= limit.get(b, 3): continue
                cand.append((beta[vi[b]] - beta[vi[a]], a, b))
        cand.sort(reverse=True)
        true = [i for i, (_, a, b) in enumerate(cand) if a in wrong and b in right]
        ranks[lv].append(min(true) if true else None)
        cut_hits[lv].append(sum(a in wrong for _, a, b in cand[:16]) / 16)
report = {"fit_on": "747 held-out builds' network-against-heuristic scores, Main Deck card counts", "by_lambda": out, "swap_ranking_at_lambda_10": {}}
for lv in ranks:
    r = [x for x in ranks[lv] if x is not None]
    report["swap_ranking_at_lambda_10"][lv] = {"median_rank_of_best_true_repair": int(np.median(r)), "lists_with_a_true_repair_in_top_16": int(sum(x < 16 for x in r)), "lists": len(ranks[lv]),
                                               "share_of_top_16_that_cut_a_planted_card": round(float(np.mean(cut_hits[lv])), 3)}
report["coefficient_of_the_planted_vanillas"] = [round(float(beta[vi[c]]), 4) for c in S.DUDS]
report["coefficient_sd_over_seen_cards"] = round(float(beta[seen].std()), 4)
print(json.dumps(report, indent=1))
Path("tests/edison/reports/m4-evidence-2026-11-17/card-count-prior.json").write_text(json.dumps(report, indent=1) + "\n")
