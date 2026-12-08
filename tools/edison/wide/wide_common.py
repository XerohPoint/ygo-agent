"""Shared by the wide pilot's tools: the switch's environment, and the check that a process is under it."""
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SITE = HERE / "site"
LEARNER = ROOT / "tools/edison/learner"
IDENTITY_WIDE = HERE / "identity_wide.json"
LISTS = HERE / "lists.json"
CARDS = HERE / "cards.json"
CPU_PYTHON = "/home/mada/ygo-agent/.venv/bin/python"
GPU_PYTHON = "/home/mada/ygo-agent/.venv-gpu/bin/python"
IDENTITY_V2_SHA = "800fb1dab816fc098a86c4781ac190946ae2a9b2305b935f0560008cf1e15839"
START = Path("/home/mada/ygo-agent/build/edison-distill4-2026-12-07/train")  # the round-8 comparison's kept-all networks
OPTIMIZERS = ("1702", "1703", "1704")


def env(base=None, wide=True):
    """An environment for a child process: the switch on (or explicitly off), code list v2."""
    out = dict(os.environ if base is None else base)
    parts = [p for p in out.get("PYTHONPATH", "").split(os.pathsep) if p and Path(p).resolve() != SITE]
    if wide:
        out["PYTHONPATH"] = os.pathsep.join([str(SITE)] + parts)
        out["EDISON_WIDE"] = "1"
    else:
        if parts:
            out["PYTHONPATH"] = os.pathsep.join(parts)
        else:
            out.pop("PYTHONPATH", None)
        out.pop("EDISON_WIDE", None)
    if out.get("EDISON_CODE_LIST", "v2") != "v2":
        raise SystemExit("the wide pilot runs on code list v2")
    out["EDISON_CODE_LIST"] = "v2"
    return out


def require_wide():
    """Import decks and refuse to go on unless the switch is on in this process. Returns the module."""
    if str(LEARNER) not in sys.path:
        sys.path.insert(0, str(LEARNER))
    import decks
    if not getattr(decks, "WIDE", False) or os.environ.get("EDISON_WIDE") != "1":
        raise SystemExit("this is wide work and the wide switch is off: run it through tools/edison/wide/run.py")
    if Path(decks.IDENTITY).resolve() != IDENTITY_WIDE or len(decks.registry()) != 72:
        raise SystemExit("the wide switch is on but decks is not the wide registry and map")
    return decks


def require_narrow():
    if str(LEARNER) not in sys.path:
        sys.path.insert(0, str(LEARNER))
    import decks
    if getattr(decks, "WIDE", False) or os.environ.get("EDISON_WIDE"):
        raise SystemExit("this is narrow work and the wide switch is on")
    return decks
