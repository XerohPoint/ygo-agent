#!/usr/bin/env python3
"""Widen a network: give it the wide identity map, with every newly known card's row a copy of the unknown row.

    tools/edison/wide/run.py tools/edison/wide/widen.py SOURCE_STEM OUTPUT_STEM [--expect-sha SHA]
    tools/edison/wide/run.py tools/edison/wide/widen.py --start [--output DIR]

A newly known id is one that reads the unknown row under identity_v2.json and a row of its own under the wide map.
For each, params["card_id"][wide row] = params["card_id"][unknown row]; every other number is the source's, bit for
bit. Under the wide map the widened network then reads, for every id, exactly the vector the source read under v2,
so its outputs are the source's on every position. Nothing is trained.

The source must be a code list v2 checkpoint on identity_v2.json; its params sha256 is checked against its own meta
and, with --expect-sha, against the caller's. The output's meta is the source's with the wide identity sha, the new
params sha, and "widened_from" (the source's params sha and path). --zero writes the negative control instead: the
newly known rows set to zero, which must change outputs. --start widens the round-8 comparison's three kept-all
networks into OUTPUT_DIR/widened-<optimizer>/kept, with a summary.json beside each, as the distill tools expect.

Runs under the wide switch only, and checks the result loads through actor.load_checkpoint under it.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402

DEFAULT_OUT = Path("/home/mada/ygo-agent/build/edison-wide-2026-12-08/start")


def new_rows(decks):
    """(rows newly read, unknown row, the v2 map, the wide map), checked."""
    _, v2 = decks.load_identity(decks.IDENTITY_V2)
    wide_sha, wide = decks.load_identity(W.IDENTITY_WIDE)
    unknown = len(v2) - 1
    if len(wide) != len(v2) or wide[-1] != unknown:
        raise SystemExit("the two maps are not of one code list")
    changed = np.nonzero(wide != v2)[0]
    if np.any(v2[changed] != unknown) or np.any(wide[changed] == unknown):
        raise SystemExit("an id known under identity_v2 reads another row under the wide map")
    rows = np.unique(wide[changed])
    if np.isin(rows, v2).any():
        raise SystemExit("a newly known row is one the v2 map already reads")
    return rows, unknown, v2, wide, wide_sha


def widen(source, output, expected_sha=None, zero=False):
    import flax
    decks = W.require_wide()
    from actor import CHECKPOINT_FORMAT, checkpoint_paths, load_checkpoint
    params_path, meta_path = checkpoint_paths(source)
    meta = json.loads(meta_path.read_text())
    raw = params_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if meta.get("format") != CHECKPOINT_FORMAT or sha != meta["params_sha256"] or (expected_sha and sha != expected_sha):
        raise SystemExit(f"{source} is not the expected code list v2 checkpoint")
    if meta["identity_sha256"] != W.IDENTITY_V2_SHA or meta["codes_sha256"] != decks.load_codes(decks.CODES_V2)[0]:
        raise SystemExit(f"{source} is not on code list v2 and identity_v2.json")
    rows, unknown, _, _, wide_sha = new_rows(decks)
    params = flax.serialization.msgpack_restore(raw)
    table = np.asarray(params["card_id"])
    if table.shape[0] != meta["config"]["n_codes"] + 2 or table.dtype != np.float32:
        raise SystemExit("unexpected identity table")
    table = table.copy()
    table[rows] = 0.0 if zero else table[unknown]
    params["card_id"] = table
    out = flax.serialization.msgpack_serialize(params)
    new_sha = hashlib.sha256(out).hexdigest()
    out_params, out_meta = checkpoint_paths(output)
    out_params.parent.mkdir(parents=True, exist_ok=True)
    if out_params.resolve().parent == params_path.resolve().parent:
        raise SystemExit("the output goes beside the source; write it elsewhere")
    out_params.write_bytes(out)
    record = {**meta, "params_sha256": new_sha, "identity_sha256": wide_sha,
              "widened_from": {"params_sha256": sha, "checkpoint": str(Path(source)), "identity_sha256": meta["identity_sha256"],
                               "rows_set": len(rows), "rows_set_to": "zero (negative control)" if zero else "the unknown row"}}
    out_meta.write_text(json.dumps(record, indent=1) + "\n")
    load_checkpoint(output, new_sha)  # fails closed unless the wide map is the one in force
    return {"source_params_sha256": sha, "params_sha256": new_sha, "identity_sha256": wide_sha, "rows_set": len(rows), "zero": zero}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", nargs="?")
    parser.add_argument("output", nargs="?")
    parser.add_argument("--expect-sha")
    parser.add_argument("--zero", action="store_true", help="the negative control: newly known rows set to zero")
    parser.add_argument("--start", action="store_true", help="the three kept-all networks of the round-8 comparison")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.start:
        out = {}
        for k in W.OPTIMIZERS:
            here = W.START / f"kept-all-{k}"
            expected = json.loads((here / "summary.json").read_text())["kept_params_sha256"]
            target = args.output_dir / f"widened-{k}"
            made = widen(here / "kept", target / "kept", expected)
            (target / "summary.json").write_text(json.dumps({"net": int(k), "source": str(here / "kept"), "source_params_sha256": made["source_params_sha256"],
                                                             "kept_params_sha256": made["params_sha256"], "identity_sha256": made["identity_sha256"],
                                                             "widened_rows": made["rows_set"]}, indent=1) + "\n")
            out[k] = made
        print(json.dumps(out, indent=1))
    else:
        if not (args.source and args.output):
            parser.error("SOURCE and OUTPUT, or --start")
        print(json.dumps(widen(args.source, args.output, args.expect_sha, args.zero), indent=1))


if __name__ == "__main__":
    main()
