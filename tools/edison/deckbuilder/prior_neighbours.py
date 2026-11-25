#!/usr/bin/env python3
"""M4 evidence, offline. Does a neighbour prior from the corpus of placed lists rank the true repair of a damaged list?"""
import json, os, sys
os.environ["EDISON_CODE_LIST"] = "v2"
from collections import Counter
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[3]
os.chdir(ROOT)
sys.path[:0] = ["tools/edison/deckbuilder", "tools/edison/learner"]
import sensitivity as S, decks as R
man = json.loads(Path("assets/edison/corpus/manifest.json").read_text())["lists"]
corpus = []
for r in man:
    z = R.parse_ydk((Path("assets/edison/corpus") / r["ydk"]).read_text())
    corpus.append((r["list_id"], r["archetype"], Counter(z["main"])))
made, swaps = S.variants()
names = S.training()
known = {int(k) for k in json.loads(R.IDENTITY.read_text())["known"]}; codes = R.load_codes()[1]
known_codes = {codes[i] for i in known if i in codes}
limit = {r["code"]: r["limit"] for r in json.loads(Path("assets/edison/legality.json").read_text())["restrictions"]}
def overlap(a, b): return sum((a & b).values())
def arch_of(orig):
    best = max(corpus, key=lambda c: overlap(orig, c[2])); return best[1], overlap(orig, best[2])
def prior(deck, pool, k=20):
    sims = sorted(((overlap(deck, c[2]), i) for i, c in enumerate(pool)), reverse=True)[:k]
    wsum = sum(s for s, _ in sims) or 1
    exp = Counter()
    for s, i in sims:
        for c, n in pool[i][2].items(): exp[c] += s * n / wsum
    return exp, sims[0][0]
out = {}
for setting in ("all lists", "no list within 3 cards of the original", "no list of the original's archetype"):
    res = {lv: {"rank": [], "cut": [], "add": [], "top1": [], "nearest": []} for lv in ("d3", "k3")}
    for n in names:
        orig = Counter(made[n]["0"][0]); arch, top = arch_of(orig)
        if setting == "all lists": pool = corpus
        elif setting.startswith("no list within"): pool = [c for c in corpus if sum(orig.values()) - overlap(orig, c[2]) > 3]
        else: pool = [c for c in corpus if c[1] != arch]
        for lv in ("d3", "k3"):
            deck = Counter(made[n][lv][0]); planted = {b for a, b in swaps[n][lv]}; right = Counter(a for a, b in swaps[n][lv])
            exp, nearest = prior(deck, pool)
            cand = []
            for a in deck:
                for b in known_codes:
                    if b == a or deck[b] >= limit.get(b, 3): continue
                    cand.append(((exp[b] - deck[b]) + (deck[a] - exp[a]), a, b))
            cand.sort(reverse=True)
            true = [i for i, (_, a, b) in enumerate(cand) if a in planted and right[b] > 0]
            res[lv]["rank"].append(min(true) if true else 99999)
            res[lv]["cut"].append(np.mean([a in planted for _, a, b in cand[:16]]))
            res[lv]["add"].append(np.mean([right[b] > 0 for _, a, b in cand[:16]]))
            res[lv]["top1"].append(cand[0][1] in planted and right[cand[0][2]] > 0)
            res[lv]["nearest"].append(nearest)
    out[setting] = {lv: {"median_rank_of_best_true_repair": int(np.median(v["rank"])), "lists_with_a_true_repair_in_top_16": int(sum(r < 16 for r in v["rank"])),
                         "lists_whose_top_swap_is_a_true_repair": int(sum(v["top1"])), "share_of_top_16_that_cut_a_planted_card": round(float(np.mean(v["cut"])), 3),
                         "share_of_top_16_that_add_an_original_card": round(float(np.mean(v["add"])), 3), "mean_overlap_with_nearest_list": round(float(np.mean(v["nearest"])), 1)} for lv, v in res.items()}
print(json.dumps(out, indent=1))
Path("tests/edison/reports/m4-evidence-2026-11-17/neighbour-prior.json").write_text(json.dumps(out, indent=1) + "\n")
