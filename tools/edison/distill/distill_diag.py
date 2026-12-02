"""What the distillation pilot's training changed, on the held-out layer, for one network.

    .venv-gpu/bin/python tools/edison/distill/distill_diag.py 1702

Compares the sealed network, its control arm and its search arm on layer 9's rows: how often each leaves the sealed
network's choice, where, and how often the search arm plays search's option where search departed. Also how large
search's estimated gains are against their own errors. Reads the pilot's output directory; plays no game."""
import json, sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["EDISON_CODE_LIST"] = "v2"
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
import numpy as np
import distill_train as DT
import jax
from net import EdisonNet
T = DT.T
O = Path("/home/mada/ygo-agent/build/edison-distill-2026-12-01")
net = int(sys.argv[1])
data, _ = DT.load([9], net, O / "rows", "search")
device = jax.devices()[0]

def tops(stem):
    config, params, meta, sha = DT.load_checkpoint(str(stem))
    model = EdisonNet(config)
    fwd = jax.jit(lambda p, mb: model.apply({"params": p}, mb))
    params = jax.device_put(jax.tree_util.tree_map(jax.numpy.asarray, params), device)
    n = len(data["chosen"]); top = np.zeros(n, dtype=np.int64); ptop = np.zeros(n); plab = {}
    probs = [None] * n
    order = np.argsort(data["n_rows"], kind="stable")
    for at in range(0, n, 256):
        sel = order[at:at + 256]
        mb = T.make_minibatch(data, sel, 256)
        logits, _ = fwd(params, jax.device_put(mb, device)); logits = np.asarray(logits)
        sizes = data["sizes"][sel]; starts = np.r_[0, np.cumsum(sizes)[:-1]]
        for i, row in enumerate(sel):
            l = logits[starts[i]:starts[i] + sizes[i]].astype(np.float64); p = np.exp(l - l.max()); p /= p.sum()
            probs[row] = p; top[row] = int(np.argmax(l))
    return top, probs

orig, p0 = tops(DT.RUNS / f"main-{net}/checkpoint-2560")
ctrl, pc = tops(O / f"train/control-{net}/kept")
srch, ps = tops(O / f"train/search-{net}/kept")
greedy, searched = data["greedy"], data["searched"]
off = data["offsets"]; acts = data["actions"]
def same_features(row, a, b):
    return bool(np.array_equal(acts[off[row] + a], acts[off[row] + b]))
dep = searched != greedy
out = {"rows": len(greedy), "departures": int(dep.sum())}
# rows with a duplicate of the label among the options
dup = np.array([any(same_features(r, int(greedy[r]), j) for j in range(int(data["sizes"][r])) if j != greedy[r]) for r in range(len(greedy))])
out["rows_where_another_option_reads_the_same_as_the_networks_choice"] = round(float(dup.mean()), 4)
for name, top in (("control", ctrl), ("search", srch)):
    moved = top != greedy
    stay = ~dep
    out[name] = {
        "left_the_original_choice": round(float(moved.mean()), 4),
        "of_those_to_an_option_that_reads_the_same": round(float(np.mean([same_features(r, int(top[r]), int(greedy[r])) for r in np.nonzero(moved)[0]])), 4),
        "left_it_where_search_stayed_real_changes_only": round(float(np.mean([moved[r] and not same_features(r, int(top[r]), int(greedy[r])) for r in np.nonzero(stay)[0]])), 4),
        "left_it_where_search_departed_real_changes_only": round(float(np.mean([moved[r] and not same_features(r, int(top[r]), int(greedy[r])) for r in np.nonzero(dep)[0]])), 4),
        "plays_searchs_option_where_search_departed": round(float((top[dep] == searched[dep]).mean()), 4),
        "plays_an_option_reading_the_same_as_searchs_where_it_departed": round(float(np.mean([same_features(r, int(top[r]), int(searched[r])) for r in np.nonzero(dep)[0]])), 4),
        "mean_probability_on_searchs_option_where_it_departed": [round(float(np.mean([p0[r][searched[r]] for r in np.nonzero(dep)[0]])), 4), round(float(np.mean([(pc if name == "control" else ps)[r][searched[r]] for r in np.nonzero(dep)[0]])), 4)],
        "mean_probability_on_the_original_choice_where_search_stayed": [round(float(np.mean([p0[r][greedy[r]] for r in np.nonzero(stay)[0]])), 4), round(float(np.mean([(pc if name == "control" else ps)[r][greedy[r]] for r in np.nonzero(stay)[0]])), 4)],
    }
gain = data["gain"]; err = data["gain_error"]
out["search_gain_where_it_departed"] = {"mean": round(float(gain[dep].mean()), 4), "median": round(float(np.median(gain[dep])), 4), "mean_error": round(float(err[dep].mean()), 4),
    "share_with_gain_above_twice_its_error": round(float((gain[dep] > 2 * err[dep]).mean()), 4)}
big = dep & (gain > 2 * err)
out["search_arm_plays_searchs_option"] = {"gain_above_twice_error": round(float((srch[big] == searched[big]).mean()), 4), "the_other_departures": round(float((srch[dep & ~big] == searched[dep & ~big]).mean()), 4)}
print(json.dumps(out, indent=1))
