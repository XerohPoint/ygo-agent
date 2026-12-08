#!/usr/bin/env python3
"""Run any existing tool under the wide switch: the 72-list registry and the wide identity map.

    tools/edison/wide/run.py [--python PATH | --gpu] TOOL.py [ARGS ...]

Sets EDISON_WIDE=1, puts tools/edison/wide/site first on PYTHONPATH and EDISON_CODE_LIST=v2, then replaces itself
with `PYTHON TOOL.py ARGS`. PYTHON is the CPU environment unless --python or --gpu says otherwise. Every Python child
the tool starts inherits the switch. See tools/edison/wide/site/sitecustomize.py for what the switch changes.

tools/edison/learner/decks.py itself is refused: run as a script it writes the frozen code lists and identity_v2.json.
"""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wide_common as W  # noqa: E402


def main(argv):
    python = W.CPU_PYTHON
    while argv and argv[0] in ("--python", "--gpu"):
        if argv[0] == "--gpu":
            python, argv = W.GPU_PYTHON, argv[1:]
        else:
            python, argv = argv[1], argv[2:]
    if not argv or argv[0].startswith("-"):
        raise SystemExit(__doc__)
    tool = Path(argv[0]).resolve()
    if tool == (W.LEARNER / "decks.py").resolve():
        raise SystemExit("decks.py as a script writes frozen files; it is not run under the wide switch")
    os.execve(python, [python, str(tool), *argv[1:]], W.env())


if __name__ == "__main__":
    main(sys.argv[1:])
