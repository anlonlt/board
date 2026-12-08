"""Pytest only (unittest runs one file per process): a test file that loads a private copy of scripts/kit.py
re-registers kitcore's process-wide hooks to that copy, and every later file whose `kit` is the first copy then reads
the copy's ROOT and board. Each file's hooks are given back when the file ends (P3.4b fix, found by P3.2c)."""
import sys

import pytest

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
    return saved


def _restore(saved):
    for obj, attr, value in saved:
        if attr is None:
            obj.clear()
            obj.update(value)
        else:
            setattr(obj, attr, value)


@pytest.fixture(autouse=True, scope="module")
def _kitcore_hooks_per_file():
    saved = _snapshot()
    yield
    _restore(saved)
