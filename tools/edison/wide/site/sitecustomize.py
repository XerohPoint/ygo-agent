"""The wide switch: with EDISON_WIDE=1 and this directory on PYTHONPATH, `decks` is the wide registry and map.

Python imports the first sitecustomize on sys.path at start, and PYTHONPATH comes before the interpreter's own
directories, so every Python process of a tree that inherits the two variables runs this: children started as
`python some_tool.py`, actor workers, and the GPU interpreter alike. tools/edison/wide/run.py sets both.

With EDISON_WIDE unset nothing here touches any module: the only effect is that the system's own sitecustomize
(Ubuntu's apport hook) is run from here instead of directly. With EDISON_WIDE=1 an import hook waits for the module
named `decks`; after tools/edison/learner/decks.py has run unchanged, it

  - wraps registry() so that it also returns the 51 lists of tools/edison/wide/lists.json, each checked against
    the sha256 recorded there. build_identity, deck_seeds and every caller of registry() see 72 lists;
  - points IDENTITY and load_identity's default at tools/edison/wide/identity_wide.json;
  - makes write_codelist and write_codelist_v2 refuse: the code lists are shared by both maps and never change;
  - sets decks.WIDE = True. A narrow process has no WIDE attribute.

Any other value of EDISON_WIDE, code list v1 under the switch, or a `decks` module that is not a
tools/edison/learner/decks.py with a tools/edison/wide/ beside it, stops the import.
"""
import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)


def _chain():
    """Run the next sitecustomize on sys.path, which this file hides."""
    rest = [p for p in sys.path if p and str(Path(p).resolve()) != _HERE]
    spec = importlib.machinery.PathFinder.find_spec("sitecustomize", rest)
    if spec is not None and spec.loader is not None:
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception:  # the system hook is optional, as site.py treats it
            pass


def _widen(module):
    import hashlib
    import json
    origin = Path(module.__file__).resolve()
    root = origin.parents[3]
    wide = origin.parents[1] / "wide"
    if module.CODE_LIST != "v2":
        raise ImportError("EDISON_WIDE=1 needs EDISON_CODE_LIST=v2: the wide map is a map of code list v2")
    entries = json.loads((wide / "lists.json").read_text())["lists"]
    added = {}
    for entry in entries:
        path = root / entry["ydk"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ImportError(f"wide switch: {path} is not the list lists.json records")
        if entry["name"] in added:
            raise ImportError(f"wide switch: {entry['name']} twice in lists.json")
        added[entry["name"]] = path
    narrow_registry = module.registry

    def registry():
        """Name to .ydk path for the 21 lists and the wide pilot's 51 added ones."""
        decks = narrow_registry()
        if set(decks) & set(added):
            raise ValueError("an added list reuses a registry name")
        return {**decks, **added}

    def refuse(*_args, **_kwargs):
        raise RuntimeError("the wide switch is on: code lists are not written under it")

    module.NARROW_REGISTRY = narrow_registry
    module.registry = registry
    module.WIDE_LISTS = tuple(added)
    module.IDENTITY_V2 = module.IDENTITY
    module.IDENTITY = wide / "identity_wide.json"
    module.load_identity.__defaults__ = (module.IDENTITY,)
    module.write_codelist = module.write_codelist_v2 = refuse
    module.WIDE = True


class _Loader(importlib.abc.Loader):
    def __init__(self, inner):
        self.inner = inner

    def create_module(self, spec):
        return self.inner.create_module(spec)

    def exec_module(self, module):
        self.inner.exec_module(module)
        _widen(module)

    def __getattr__(self, name):
        return getattr(self.inner, name)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name != "decks":
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None:
                break
        else:
            return None
        origin = Path(spec.origin or "").resolve()
        if origin.parts[-4:] != ("tools", "edison", "learner", "decks.py") or not (origin.parents[1] / "wide/lists.json").exists():
            raise ImportError(f"wide switch: the module named decks is {origin}, not a tools/edison/learner/decks.py beside tools/edison/wide")
        spec.loader = _Loader(spec.loader)
        return spec


_chain()
_SWITCH = os.environ.get("EDISON_WIDE")
if _SWITCH == "1":
    if "decks" in sys.modules:
        raise ImportError("wide switch: decks was imported before the switch was installed")
    sys.meta_path.insert(0, _Finder())
elif _SWITCH not in (None, "", "0"):
    raise SystemExit(f"EDISON_WIDE must be 1, 0 or unset, not {_SWITCH!r}")
