"""Pytest only (unittest runs one file per process): a test file that loads a private copy of scripts/kit.py
re-registers kitcore's process-wide hooks to that copy, and every later file whose `kit` is the first copy then reads
the copy's ROOT and board. Each file's hooks are given back when the file ends (P3.4b fix, found by P3.2c).
A piece of kit.py made a real kitcore module is one module for the whole process, where each file used to patch its
own copy of kit: its names are given back too when the file ends (P3.4b, option B)."""
import importlib
import sys

import pytest

import temp_cleanup  # noqa: E402,F401  CL52: under pytest (one process) too; the runner loads it for unittest

# (module, attribute): attribute None means the module's `_HOOKS` dict, restored in place.
_REGISTRIES = (
    ("kitcore.landing", None),
    ("kitcore.review", None),
    ("kitcore.board_store", None),
    ("kitcore.common", "_root_getter"),
    ("kitcore.common", "_config_getter"),
    ("kitcore.review", "_CFG_GETTER"),
    ("kitcore.platform", "_ANCESTOR_GETTER"),
)


# kit.py's pieces made real modules (scripts/kit.py FROM_PIECES): a file's `kit._<module>.x = ...` is undone at its end
def _piece_modules():
    import ast
    import os
    import re
    f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "kit.py")
    with open(f, encoding="utf-8") as fh:
        m = re.search(r"^FROM_PIECES = (\{[^}]*\})", fh.read(), re.M)
    return tuple("kitcore." + v for v in ast.literal_eval(m.group(1)).values())


_PIECE_MODULES = _piece_modules()


def _snapshot():
    saved = []
    for name, attr in _REGISTRIES:
        mod = sys.modules.get(name)
        if mod is None:
            continue
        if attr is None:
            saved.append((mod._HOOKS, None, dict(mod._HOOKS)))
        else:
            saved.append((mod, attr, getattr(mod, attr)))
    for name in _PIECE_MODULES:
        mod = sys.modules.get(name)
        if mod is None and "kitcore" in sys.modules:      # imported now, so a patch made later in the file is undone
            try:
                mod = importlib.import_module(name)
            except ImportError:
                mod = None
        if mod is not None:
            saved.append((vars(mod), "__dict__", dict(vars(mod))))
            # a module-level dict filled in place (a cache: board_facts' _agents, compact's _GIT_COPY_CACHE) is one
            # for the process too: its contents are given back as well
            saved += [(v, "__contents__", dict(v)) for v in vars(mod).values() if type(v) is dict]
    return saved


def _restore(saved):
    for obj, attr, value in saved:
        if attr == "__contents__":
            obj.clear()
            obj.update(value)
        elif attr == "__dict__":
            for k in [k for k in obj if k not in value]:
                del obj[k]
            obj.update(value)
        elif attr is None:
            obj.clear()
            obj.update(value)
        else:
            setattr(obj, attr, value)


@pytest.fixture(autouse=True, scope="module")
def _kitcore_hooks_per_file(request):
    saved = _snapshot()
    # Every file is imported at collection, before any test runs: the last file that loaded its own kit.py copy holds
    # the hooks. A file whose `kit` is a copy takes them back for its own tests (cl32's ROOT patch read another copy's).
    k = getattr(request.module, "kit", None)
    if callable(getattr(k, "_register", None)):
        k._register()
    yield
    _restore(saved)


@pytest.fixture(autouse=True)
def _kitcore_hooks_per_test():
    """A test that loads its own copy of kit.py (test_launch's kit_in) registers that copy's globals with landing: K()
    then reads the copy's ROOT and board in every later test of the file, where a piece made a module (step_new, ...)
    used to read its own kit. The registries (not the modules' names: a setUpClass patch stays) are given back per test."""
    saved = [x for x in _snapshot() if x[1] != "__dict__"]
    yield
    _restore(saved)
