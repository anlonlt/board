#!/usr/bin/env python3
"""CL51: a session on a computer never writes to the Artifact.

  1. `kit.py done` never refuses for the Artifact; it checks the post's git copy only where board_io=git_mirror (P3.1a).
  2. No Artifact step on a computer: the STALE gate, launch's batch, the `artifact` command, the task-train hook's push.
  3. `artifact load` never writes an older copy over a newer one (the 20:23Z overwrite of 11 posts of the local board).
python3 -m unittest tests.test_cl51_computer_artifact -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "scripts", "kit.py")
HOOK = os.path.join(ROOT, "kit", "hooks", "task_sync.py")
ART = {"url": "https://claude.ai/artifact/X", "prefix": "repos/board/"}
WEB = {"CLAUDE_CODE_REMOTE": "true"}
GIT_MIRROR = {"KIT_PLATFORM": "cloud"}                    # board_io=git_mirror (kitcore/platform.py)


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_cl51", KIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WEB_MARKERS = ("CLAUDE_CODE_REMOTE", "CLAUDE_CODE_REMOTE_SESSION_ID", "KIT_PLATFORM", "KIT_ARTIFACT_ON_COMPUTER")


def computer():
    # CL83: every marker kit._platform reads as "web" goes, not only CLAUDE_CODE_REMOTE (a web orchestrator's done ran
    # this with CLAUDE_CODE_REMOTE_SESSION_ID set: 6 failures)
    env = {k: v for k, v in os.environ.items() if k not in WEB_MARKERS + ("KIT_STALE_OK",)}
    return mock.patch.dict(os.environ, env, clear=True)


def no_artifact(*a, **k):
    raise AssertionError("an Artifact call on a computer")


def kit_for_done(post, d):
    for k, v in REPORTED.items():
        post.setdefault(k, v)
    kit = load_kit()
    kit._posts._get_post = lambda pid, db_path=None: post
    kit._form.send_form = lambda pid: []
    kit._board_git.attached_board = lambda: dict(ART)                  # the config names an Artifact, as on CL44's computer
    kit._board_git.artifact_url = lambda: ART["url"]
    kit._memory.check_real_project = lambda p, root=None: []
    kit._redo.check_trunk_merged = lambda *a, **kw: []
    kit._posts._post_gate = lambda: None
    kit._board_git._art_dir = lambda: os.path.join(d, "art")
    kit.artifact_push = kit.artifact_pull = kit.artifact_load = no_artifact
    kit._form._mirror_path = lambda: os.path.join(d, "mirror")
    return kit


def quiet_repo_checks(t):
    """P3.1a: done's checks of this repo's own git (history, secrets, suites) are not these tests' (and never run here)."""
    sys.path.insert(0, os.path.join(ROOT, "kit"))
    from kitcore import _done, common
    for mod, name, val in ((common, "ensure_full_history", ""), (_done, "secrets_in_diff", []), (_done, "suites_green", ""),
                           (_done, "needs_code_review", "")):
        p = mock.patch.object(mod, name, return_value=val)
        p.start()
        t.addCleanup(p.stop)


REPORTED = {"audit": {"at": "2026-12-08T00:00:00Z"}, "bars": ["none: nothing measured"],
            "not_checked": ["nothing left unchecked"]}   # P3.1a: done's audit and report checks pass


def write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(doc, fh)


class DoneOnAComputer(unittest.TestCase):
    """CL44's part, on a computer, was told by done to push to the Artifact ("the post is not on the board yet")."""

    def setUp(self):
        quiet_repo_checks(self)

    def test_local_done_passes_without_any_artifact_call(self):
        post = {"title": "x", "status": "complete", "verdict": "v", "updated_at": "2026-11-26T20:00:00Z"}
        with tempfile.TemporaryDirectory() as d, computer():
            kit = kit_for_done(post, d)
            write(os.path.join(d, "mirror", "board", "posts", "p1.json"), post)      # in the git copy
            rc, out = kit._goal_audit.done("p1")
            self.assertEqual(rc, 0, out)
            self.assertNotIn("not on the board yet", out)
            self.assertNotIn("artifact push", out)

    def test_mirror_done_keeps_the_post_in_git_when_the_copy_is_behind(self):
        """Appendix B #18 (P3.1a): the git copy is checked only where git carries the board (board_io=git_mirror)."""
        post = {"title": "x", "status": "complete", "verdict": "v"}
        with tempfile.TemporaryDirectory() as d, computer(), mock.patch.dict(os.environ, GIT_MIRROR):
            kit = kit_for_done(post, d)
            f = os.path.join(d, "mirror", "board", "posts", "p1.json")
            write(f, dict(post, status="planned"))
            calls = []
            kit._guide.keep = lambda m, db_path=None: (calls.append(m), write(f, post), ("git copy: kept", True))[2]
            rc, out = kit._goal_audit.done("p1")
            self.assertEqual((rc, len(calls)), (0, 1), out)

    def test_mirror_done_refuses_a_post_git_has_not_got(self):
        post = {"title": "x", "status": "complete", "verdict": "v"}
        with tempfile.TemporaryDirectory() as d, computer(), mock.patch.dict(os.environ, GIT_MIRROR):
            kit = kit_for_done(post, d)
            write(os.path.join(d, "mirror", "board", "posts", "p1.json"), dict(post, status="planned"))
            kit._guide.keep = lambda m, db_path=None: ("git copy: NOT KEPT (no remote)", False)
            rc, out = kit._goal_audit.done("p1")
            self.assertEqual(rc, 1)
            self.assertIn("not in the board's git copy", out)
            self.assertNotIn("Artifact", out.split("NOT READY")[1].split("note:")[0])

    def test_stress_a_computer_with_a_local_board_never_reads_the_git_copy(self):
        post = {"title": "x", "status": "complete", "verdict": "v"}
        with tempfile.TemporaryDirectory() as d, computer():
            kit = kit_for_done(post, d)
            write(os.path.join(d, "mirror", "board", "posts", "p1.json"), dict(post, status="planned"))
            kit._guide.keep = lambda m, db_path=None: self.fail("board_io=local_http: no git copy to keep")
            rc, out = kit._goal_audit.done("p1")
            self.assertEqual(rc, 0, out)

    def test_web_done_never_refuses_for_the_board_copy(self):
        """NL1 (the owner, 2026-12-02: "All merge loops must be killed"): on the web, done no longer refuses with
        "not on the board yet"; `kit.py done` prints the post's own write after it (tests/test_nl1_no_loops.py::Posts)."""
        post = {"title": "x", "status": "complete", "verdict": "v"}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, WEB):
            kit = kit_for_done(post, d)
            rc, out = kit._goal_audit.done("p1")
            self.assertNotIn("not on the board yet", out)
            self.assertNotIn("artifact post p1", out.split("Next:")[0])


class NoArtifactStepOnAComputer(unittest.TestCase):

    def test_stale_gate_never_holds_a_computer(self):
        kit = load_kit()
        kit._board_git.attached_board = lambda: dict(ART)
        with tempfile.TemporaryDirectory() as d:
            kit._board_git._art_dir = lambda: d                          # never read here: on the web, a read comes first
            with computer():
                self.assertEqual(kit._artifact.stale_copy(), "")
            with mock.patch.dict(os.environ, WEB):
                os.environ.pop("KIT_STALE_OK", None)
                self.assertIn("not read in this container", kit._artifact.stale_copy())

    def test_artifact_here_is_none_on_a_computer(self):
        kit = load_kit()
        kit._board_git.attached_board = lambda: dict(ART)
        with computer():
            self.assertIsNone(kit._board_git.artifact_here())
            self.assertFalse(kit._compact._LocalBoard().artifact)
        with mock.patch.dict(os.environ, WEB):
            self.assertEqual(kit._board_git.artifact_here(), ART)

    def test_the_artifact_command_refuses_on_a_computer(self):
        env = {k: v for k, v in os.environ.items() if k not in WEB_MARKERS}
        for action in ("post", "read"):
            r = subprocess.run([sys.executable, "-I", KIT, "artifact", action], capture_output=True, text=True, env=env,
                               cwd=ROOT, timeout=60)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("not on a computer", r.stdout)

    def test_launch_and_adopt_send_nothing_from_a_computer(self):
        src = load_kit().source_text()            # P3.4: kit.py and its pieces
        for marker in ('out["trains"] = tr is not None\n    if _board_git.artifact_here():',   # P3.4b: a module call
                       'out = {"trains": plan, "written": n}\n    if _board_git.artifact_here():'):
            self.assertIn(marker, src)

    def test_task_train_hook_asks_no_push_on_a_computer(self):
        sys.path.insert(0, os.path.dirname(HOOK))
        try:
            spec = importlib.util.spec_from_file_location("kit_task_train_cl51", HOOK)
            hook = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(hook)
        finally:
            sys.path.pop(0)
        with computer():
            self.assertFalse(hook.on_web())
        with mock.patch.dict(os.environ, WEB):
            self.assertTrue(hook.on_web())


# the 20:23Z overwrite, reduced: the local board's newer posts and the Artifact's older copies
LOCAL = {
    "cl43": {"title": "CL43", "status": "complete", "column": "done", "verdict": "shipped", "updated_at": "2026-11-26T19:40:00Z"},
    "cl32": {"title": "CL32", "status": "complete", "verdict": "ok", "updated_at": "2026-11-26T18:00:00Z"},
    "cl16": {"title": "CL16", "status": "planned", "train": "board-data", "updated_at": "2026-11-26T17:00:00Z"},
    "_prefs": {"lang": "en", "updated_at": "2026-11-26T16:00:00Z"},
}
ARTIFACT = {
    "cl43": {"title": "CL43", "status": "planned", "column": "info", "updated_at": "2026-11-25T10:00:00Z", "only_there": 1},
    "cl32": {"title": "CL32", "status": "in progress", "updated_at": "2026-11-25T10:00:00Z"},
    "cl16": {"title": "CL16", "status": "planned", "train": "old-train", "updated_at": "2026-11-24T10:00:00Z"},
    "_prefs": {"lang": "fr", "updated_at": "2026-11-20T10:00:00Z"},
    "cl99": {"title": "new there", "status": "planned", "updated_at": "2026-11-26T21:00:00Z"},
}


class LoadKeepsTheNewerCopy(unittest.TestCase):

    def test_keep_newer_rules(self):
        kit = load_kit()
        out = kit._artifact.keep_newer(ARTIFACT["cl43"], LOCAL["cl43"])
        self.assertEqual((out["status"], out["column"], out["verdict"]), ("complete", "done", "shipped"))
        self.assertEqual(out["only_there"], 1)                  # a field this copy lacks is taken
        newer_there = dict(LOCAL["cl32"], status="in progress", updated_at="2026-11-27T00:00:00Z", note="n")
        out = kit._artifact.keep_newer(newer_there, LOCAL["cl32"])
        self.assertEqual((out["note"], out["status"]), ("n", "complete"))   # newer there, but a status never lowered

    def test_an_older_artifact_loaded_over_a_newer_local_board_changes_nothing(self):
        kit = load_kit()
        board = {k: json.loads(json.dumps(v)) for k, v in LOCAL.items()}
        writes = []

        def req(url, path, body=None, token=None, method=None):
            if path.startswith("doc/posts/"):
                did = path.split("/")[-1]
                return {"exists": did in board, "data": board.get(did), "version": 1}
            if path == "db/batch":
                for w in body["writes"]:
                    writes.append(w["doc_id"])
                    board[w["doc_id"]] = w["data"]
                return {}
            if path.startswith("db/"):
                return {"docs": [{"id": k, "data": v} for k, v in board.items()] if path.startswith("db/posts") else []}
            return {}

        with tempfile.TemporaryDirectory() as d:
            kit._artifact._ensure_local_board = lambda url: True
            kit._config_sync._resolve_board_token = lambda t: "t"
            kit._config_sync._board_request = req
            kit._board_git._art_dir = lambda: os.path.join(d, "art")
            kit._load_blobs = lambda url, token, in_dir: (0, [])
            kit._load_attached = lambda url, token, in_dir: {}
            in_dir = os.path.join(d, "in")
            for did, doc in ARTIFACT.items():
                write(os.path.join(in_dir, "repos", "board", "posts", did + ".json"), doc)
            kit._board_git._art_prefix = lambda: "repos/board/"
            kit._artifact.artifact_ingest(url="http://127.0.0.1:1", in_dir=in_dir)
        for did, doc in LOCAL.items():
            for k, v in doc.items():
                self.assertEqual(board[did][k], v, "%s.%s went back" % (did, k))
        self.assertEqual(board["cl99"]["title"], "new there")       # a post only the Artifact has still comes in
        self.assertNotIn("cl32", writes)                             # nothing to write: the local copy stands


if __name__ == "__main__":
    unittest.main()
