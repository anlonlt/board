#!/usr/bin/env python3
"""kit: a git copy of the board (kit version in anlonlt/board; origin anlonlt/harmonize scripts/kit.py; names in --config)

kit: a git copy of the board, and the lookups agents ask of it (part BD9, the kit's first step; docs/WORKFLOW-KIT.md).

The copy lives in a worktree of the branch `board-mirror`, NEVER on `main` (review CR-WF1: 2.5 MB and a commit per
sync would land in every session's merge). Default place: `../board-mirror` next to the repository (`--mirror` or
$KIT_MIRROR to change). Layout: board/posts/<id>.json, board/comments/<id>.json (the fields as the board stores them,
keys sorted), board/sync.json (the cursor and a log of syncs).

    python3 -I scripts/kit.py init                      # the worktree (from origin/board-mirror, else a new orphan branch)
    python3 -I scripts/kit.py sync DIR --at ISO [--full] [--commit]
    python3 -I scripts/kit.py sync-db [--db PATH] [--at ISO] [--full] [--commit]
    python3 -I scripts/kit.py receive [--board-url URL] [--token TOK] [--branch B]
    python3 -I scripts/kit.py publish [--board-url URL] [--token TOK] [--branch B] [--db PATH] [--at ISO]
    python3 -I scripts/kit.py diff DUMP [--window ISO ISO]
    python3 -I scripts/kit.py post <id> [--head N]
    python3 -I scripts/kit.py open [--since ISO]
    python3 -I scripts/kit.py since <ISO>
    python3 -I scripts/kit.py session <post>
    python3 -I scripts/kit.py reads [--at ISO]         # prints the board reads one sync needs
    python3 -I scripts/kit.py welcome [--runtime agy|claude-cli|claude|arena|generic] [--post]

STATE SEMANTICS:
- Comment `read` / `read_at` represents "delivered/read by the watching agent (e.g. agy clerk)", independent of the
  owner's `board-seen` UI dots. Non-watching runtimes (e.g. embedded preview / Arena) leave `delivered: false` until
  a watching runtime or manual `receive` processes them.
- Owner seen-state (`data/users/owner/board-seen`) is exported to `board/seen/owner.json` by `sync-db` and reconciled
  by `receive` using monotonic max-timestamp deep-merge so two devices/runtimes never lose read state.

THE SYNC (one way, board -> git). DIR holds what ArtifactData reads saved with `out_dir` (DIR/posts/*.json,
DIR/comments/*.json). `kit reads` prints them: every post (`list`, posts carry no reliable update stamp: 12 of 173), and
the comments whose created_at, read_at, delivered_at, arrived_at or updated_at is within the last hour before the
previous sync (the overlap: a session's typed stamp can lag the truth by minutes, CR-WF1 found one 4 min before the
comment it answers; his read marks come within 1.5 min of his comment, measured on 1,286 comments 2026-11-20).
The `version` of a document is not in the saved files and cannot be filtered on, so changes are found by those
stamps, not by version. Not found by a sync: a field written later WITHOUT a stamp more than an hour after the last
stamp (`became_post`, a `read` flip without read_at, the 7 such are from 11-12), and a deleted comment. The gate
(`kit diff` against a full dump) is what says whether that matters.
`sync --at` is the time taken BEFORE the reads (the next cursor); `--full` means DIR is a full dump (comments not
in it are removed). Posts are always replaced in full.

`kit diff DUMP` compares the copy with a full dump, every field of every post and comment, and exits 1 on any
difference. `--window A B` (the minutes the two reads spanned) names a difference whose document carries a stamp
inside it a race (it was written between the reads), counted apart; it still exits 1.

`kit open` counts as scripts/answer-delay.py does (its is_his / is_answer): his comment with words, answered by a
session comment with `reply_to` his doc_id or thread id, else one on the same post from his minute. One fix: an
answer without reply_to does not answer his comment that has no thread_id (answer-delay lets it: 1 of 398).
"""
import argparse
import re
import glob
import fnmatch
import importlib.util
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
try:
    import fcntl
except ImportError:
    fcntl = None

def _test_guard():
    """CL48: in a test run (KIT_TEST set) a write to a board, a mirror or a remote outside a temp folder is refused
    (kit/test_guard.py, every git command checked first); None outside a test run."""
    if not os.environ.get("KIT_TEST"):
        return None
    if sys.modules.get("kit_test_guard"):
        return sys.modules["kit_test_guard"]
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    for f in [os.path.join(d, "test_guard.py") for d in (here, os.path.join(here, "..", "kit"), os.path.join(here, ".."))] + \
            [os.environ.get("KIT_TEST_GUARD") or ""]:     # a test's hand-made copy of a few scripts: the runner's
        if f and os.path.isfile(f):
            spec = importlib.util.spec_from_file_location("kit_test_guard", f)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["kit_test_guard"] = mod
            spec.loader.exec_module(mod)
            mod.install()
            return mod
    raise SystemExit("KIT_TEST: REFUSED: test_guard.py is not next to %s: a test run writes nothing without it" % __file__)


_TEST_GUARD = _test_guard()


# D34: run from the merged tree's kit (kitcore/merged_kit.py), it works on the repository that started it
ROOT = os.environ.get("KIT_REPO_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.realpath(__file__))
_KITCORE_PARENT = _HERE if os.path.isdir(os.path.join(_HERE, "kitcore")) else os.path.join(os.path.dirname(_HERE), "kit")
if not os.path.isdir(os.path.join(_KITCORE_PARENT, "kitcore")) and os.environ.get("KIT_TEST_GUARD"):
    _tg_dir = os.path.dirname(os.path.realpath(os.environ["KIT_TEST_GUARD"]))
    if os.path.isdir(os.path.join(_tg_dir, "kitcore")):
        _KITCORE_PARENT = _tg_dir
if os.path.isdir(os.path.join(_KITCORE_PARENT, "kitcore")) and _KITCORE_PARENT not in sys.path:
    sys.path.insert(0, _KITCORE_PARENT)
from kitcore import common as _common  # noqa: E402
from kitcore import state as _state  # noqa: E402
from kitcore import board_store as _board_store  # noqa: E402
from kitcore import welcome as _welcome  # noqa: E402
from kitcore import review as _review  # noqa: E402
from kitcore import landing as _landing_core  # noqa: E402
from kitcore import cli as _cli  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import doctor as _doctor  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import checkout as _checkout  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import queue_order as _queue_order  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import goal_audit as _goal_audit  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import form as _form  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import step_new as _step_new  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import resume_delta as _resume_delta  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import memory as _memory  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import launch as _launch  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import resume_cmd as _resume_cmd  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import redo as _redo  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import sessions as _sessions  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import config_sync as _config_sync  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import compact as _compact  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import board_facts as _board_facts  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import artifact as _artifact  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import index as _index  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import guide as _guide  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import board_git as _board_git  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import posts as _posts  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import steps as _steps  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import cli_main as _cli_main  # noqa: E402  (P3.4b: a former piece, now a module)
from kitcore import resume as _resume_core  # noqa: E402

CONFIG = {}
BRANCH = _common.BRANCH
STAMPS = _common.STAMPS
OVERLAP = _common.OVERLAP


def _register():
    """kitcore's process-wide hooks point at this copy of kit.py (tests/conftest.py calls it again per test file)."""
    _common.register_root_getter(lambda: ROOT)
    _common.register_config_getter(lambda: CONFIG)
    _review.register_config_getter(lambda: _posts._kit_config())
    _landing_core.register_hooks(kit_main=lambda: main, kit_globals=lambda: globals())
    _board_store.register_hooks(test_guard=_TEST_GUARD)   # kit.py's guard; configure() sets kit's globals: both live here (P3.4b)
    _review.register_hooks(
        get_post=lambda: _posts._get_post,
        get_comment=lambda: _posts._get_comment,
        post_comments=lambda: _posts._post_comments,
        board_write=lambda: _steps._board_write,
        record_refusal=lambda: _posts.record_refusal,
        refusal_kind=lambda: _posts.refusal_kind,
        needs_review=lambda: _launch._step_needs_review,
    )


_register()


def configure(path):
    """--config config/<project>.json: the mirror's branch, path, overlap and the stamps a sync reads by."""
    global CONFIG, BRANCH, STAMPS, OVERLAP
    CONFIG = _common.configure(path)
    BRANCH, STAMPS, OVERLAP = _common.BRANCH, _common.STAMPS, _common.OVERLAP


FROM_PIECES = {"cli_parser": "cli", "doctor": "doctor", "checkout": "checkout", "queue": "queue_order", "goal_audit": "goal_audit", "form": "form", "step_new": "step_new", "resume_delta": "resume_delta", "memory": "memory", "launch": "launch", "resume": "resume_cmd", "redo": "redo", "sessions": "sessions", "config_sync": "config_sync", "compact": "compact", "board_facts": "board_facts", "artifact": "artifact", "index": "index", "guide": "guide", "board_git": "board_git", "posts": "posts", "steps": "steps", "cli": "cli_main"}   # P3.4b: each piece of kit.py (P3.4) -> the real kitcore module it became (still kit.py's source)


def source_text():
    """kit.py's whole source: this file, then the kitcore modules its pieces became (P3.4b)."""
    parts = []
    mods = [os.path.join(_KITCORE_PARENT, "kitcore", "%s.py" % m) for m in FROM_PIECES.values()]
    for f in [os.path.abspath(__file__)] + mods:
        with open(f, encoding="utf-8") as fh:
            parts.append(fh.read())
    return "\n".join(parts)


def main(argv=None):
    """kit.py's command line: the dispatch is kitcore/cli_main.py, its parser kitcore/cli.py (P3.4b)."""
    return _cli_main.main(argv)


if __name__ == "__main__":
    sys.exit(main())
