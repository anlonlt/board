"""M15 (ledger R3, R4: never hide an error): a command a session starts from says what failed and exits non-zero.

R4, the owner's case (2026-11-26): an agy part's sandbox hid git and the board, `resume` printed the task and exited 0,
and the part redid saved work. Every case here runs the real commands (`.kit/kit.py` from scripts/kit.py,
`.kit/end_session.py` from kit/end_session.py) in a throwaway checkout, as a session would: no mock.

Run via: python3 -m unittest tests.test_m15_startup_errors -v
"""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POST = "m15-fixture-step"
# what the real checkout runs, from its sources (the rest of .kit/ is the installed copy, checked by its own tests)
SOURCES = {".kit/kit.py": "scripts/kit.py", ".kit/end_session.py": "kit/end_session.py"}


def git(d, *a, check=True):
    r = subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)
    if check:
        assert r.returncode == 0, (a, r.stderr)
    return r


def read_json(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(p, d):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)


def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_db(path, posts=None, table=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    if table:
        c.execute("CREATE TABLE docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,"
                  " data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
        for pid, data in (posts or {}).items():
            c.execute("INSERT INTO docs VALUES ('posts', ?, 1, ?, '2026-11-30T00:00:00Z')", (pid, json.dumps(data)))
    else:
        c.execute("CREATE TABLE other (x)")
    c.commit()
    c.close()


A_POST = {"part": "M15F", "title": "A fixture step", "train": "fixture", "status": "open", "column": "info",
          "kind": "step", "task": "## The task\nDo the fixture thing.", "created_at": "2026-11-30T00:00:00Z"}


class StartupErrors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="m15-base-")
        main = os.path.join(cls.base, "main")
        os.makedirs(main)
        tracked = git(ROOT, "ls-files", ".kit").stdout.split()
        for rel in tracked:
            if rel.startswith(".kit/vendor/"):
                continue
            dst = os.path.join(main, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, SOURCES.get(rel, rel)), dst)
        cfg = read_json(os.path.join(main, ".kit", "config.json"))
        cfg["kit"].pop("artifact", None)                    # a computer's own board, unless a case attaches one
        cfg["kit"]["consumers"] = []
        cfg["mirror"]["path"] = "../mirror-none"
        write_json(os.path.join(main, ".kit", "config.json"), cfg)
        with open(os.path.join(main, ".gitignore"), "w") as fh:
            fh.write(".kit/run/\n.kit/board_data/\n__pycache__/\n")
        git(cls.base, "init", "-q", "-b", "main", main)
        git(main, "config", "user.email", "t@t"); git(main, "config", "user.name", "t")
        git(main, "add", "-A"); git(main, "commit", "-qm", "base")
        git(cls.base, "clone", "-q", "--bare", main, os.path.join(cls.base, "origin.git"))
        git(main, "remote", "add", "origin", os.path.join(cls.base, "origin.git"))
        empty = git(main, "commit-tree", git(main, "hash-object", "-w", "-t", "tree", "/dev/null").stdout.strip(),
                    "-m", "board").stdout.strip()
        git(main, "push", "-q", "origin", empty + ":refs/heads/board-mirror")   # git holds a copy: a board exists
        git(main, "fetch", "-q", "origin")
        shim = os.path.join(cls.base, "bin")
        os.makedirs(shim)
        with open(os.path.join(shim, "git"), "w") as fh:     # what agy's sandbox showed: git, with no repository
            fh.write("#!/bin/sh\necho 'fatal: not a git repository (or any of the parent directories): .git' >&2\nexit 128\n")
        os.chmod(os.path.join(shim, "git"), 0o755)
        cls.shim = shim

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="m15-")
        shutil.copytree(self.base, self.tmp, dirs_exist_ok=True, symlinks=True)
        self.d = os.path.join(self.tmp, "main")
        self.db = os.path.join(self.d, ".kit", "board_data", "board.db")

    def run_kit(self, *args, cwd=None, no_git=False, script=".kit/kit.py", extra=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KIT_", "CLAUDE"))}
        env.update(KIT_BOARD_URL="http://127.0.0.1:%d" % closed_port(), KIT_NO_BOARD_PUSH="1", KIT_TEST="1",
                   HOME=self.tmp, **(extra or {}))
        if no_git:
            env["PATH"] = self.shim + os.pathsep + env.get("PATH", "")
        r = subprocess.run([sys.executable, "-I", script] + list(args), cwd=cwd or self.d, env=env, capture_output=True,
                           text=True, timeout=180)
        return r.returncode, r.stdout + r.stderr

    def healthy(self):
        make_db(self.db, {POST: A_POST})

    def assertStops(self, rc, out, *said):
        self.assertNotEqual(rc, 0, out)
        for s in said:
            self.assertIn(s, out)
        self.assertNotIn("Do the fixture thing", out)        # no task printed as if all were well
        self.assertNotIn("No train has an open step", out)
        self.assertNotIn("nothing new since", out)

    # I1: R4 replayed for real ------------------------------------------------------------------------------------
    def r4_worktree(self):
        wt = os.path.join(self.tmp, "wt")
        git(self.d, "worktree", "add", "-q", "-b", "m15f", wt)
        os.rename(os.path.join(self.d, ".git"), os.path.join(self.d, ".git-hidden-by-the-sandbox"))
        return wt

    def test_I1_r4_part_in_a_worktree_whose_git_is_hidden_with_no_board(self):
        wt = self.r4_worktree()
        rc, out = self.run_kit("resume", "--role", "part", "--post", POST, cwd=wt)
        self.assertStops(rc, out, "STOP", "git does not work", "cannot read the board", "BypassSandbox")

    def test_stress_I1_the_orchestrator_in_the_same_hidden_worktree_stops_too(self):
        wt = self.r4_worktree()
        make_db(os.path.join(wt, ".kit", "board_data", "board.db"), {POST: A_POST})   # the board answers, git does not
        for args in (["resume", "--role", "orchestrator"], ["resume"]):
            rc, out = self.run_kit(*args, cwd=wt)
            self.assertStops(rc, out, "git does not work")

    # I2: the orchestrator's start with no board --------------------------------------------------------------------
    def test_I2_orchestrator_resume_with_no_board_says_it(self):
        for args in (["resume"], ["resume", "--role", "orchestrator"]):
            rc, out = self.run_kit(*args)
            self.assertStops(rc, out, "STOP", "cannot read the board", "refused or failed")

    def test_stress_I2_the_short_form_nothing_new_since_never_hides_it(self):
        self.healthy()
        rc, out = self.run_kit("resume", "--role", "orchestrator")
        self.assertEqual(rc, 0, out)
        rc, out = self.run_kit("resume", "--role", "orchestrator")      # the short form, when nothing moved
        self.assertEqual(rc, 0, out)
        with open(self.db, "w") as fh:
            fh.write("the board went away")
        rc, out = self.run_kit("resume", "--role", "orchestrator")
        self.assertStops(rc, out, "cannot read the board")

    # I3: a refused read is said, never an empty board ----------------------------------------------------------------
    def test_I3_a_database_that_is_not_one_is_named_with_its_error(self):
        os.makedirs(os.path.dirname(self.db), exist_ok=True)
        with open(self.db, "w") as fh:
            fh.write("garbage, not sqlite")
        rc, out = self.run_kit("resume", "--role", "orchestrator")
        self.assertStops(rc, out, ".kit/board_data/board.db cannot be read", "file is not a database")

    def test_stress_I3_a_database_without_its_table(self):
        make_db(self.db, table=False)
        rc, out = self.run_kit("resume")
        self.assertStops(rc, out, "board.db cannot be read", "no such table: docs")

    # I4: launch, done, land, artifact sync ---------------------------------------------------------------------------
    def test_I4_launch_done_land_with_no_board_name_the_board_not_a_missing_post(self):
        for args in (["launch", POST], ["done", POST], ["land", POST]):
            rc, out = self.run_kit(*args)
            self.assertStops(rc, out, "STOP", "cannot read the board")
            self.assertNotIn("no such step", out)
            self.assertNotIn("no post %s" % POST, out)

    def test_stress_I4_git_broken_with_the_board_answering(self):
        self.healthy()
        for args in (["launch", POST], ["done", POST], ["land", POST]):
            rc, out = self.run_kit(*args, no_git=True)
            self.assertStops(rc, out, "git does not work")

    def test_stress_I4_artifact_post_says_no_board_before_printing_calls(self):
        cfg_p = os.path.join(self.d, ".kit", "config.json")
        cfg = read_json(cfg_p)
        cfg["kit"]["artifact"] = {"url": "https://claude.ai/artifact/FIXTURE", "prefix": "repos/fixture/"}
        write_json(cfg_p, cfg)
        rc, out = self.run_kit("artifact", "post", POST, extra={"KIT_ARTIFACT_ON_COMPUTER": "1"})
        self.assertNotEqual(rc, 0, out)
        self.assertIn("no local board", out)
        self.assertNotIn("ArtifactData", out)                # no call made for a load that cannot happen

    # I5: end_session -------------------------------------------------------------------------------------------------
    def test_I5_end_session_with_git_hidden_says_so_and_pushes_nothing(self):
        rc, out = self.run_kit("--branch-only", script=".kit/end_session.py", no_git=True)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("git does not work", out)
        self.assertIn("Nothing was pushed", out)

    def test_stress_I5_a_board_it_cannot_read_at_landing_is_said(self):
        git(self.d, "checkout", "-qb", "feature")
        with open(os.path.join(self.d, "f.txt"), "w") as fh:
            fh.write("x")
        git(self.d, "add", "f.txt"); git(self.d, "commit", "-qm", "work")
        rc, out = self.run_kit(script=".kit/end_session.py")
        self.assertIn("cannot tell whether feature is held", out)   # SW1: the hold, not only a review
        self.assertIn("cannot read the board", out)

    # I6: no false alarm ----------------------------------------------------------------------------------------------
    def test_I6_a_working_checkout_and_board_start_as_before(self):
        self.healthy()
        for args in (["resume"], ["resume", "--role", "orchestrator"]):
            rc, out = self.run_kit(*args)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("STOP", out)

    def test_stress_I6_a_new_project_with_no_board_anywhere_yet_starts(self):
        git(self.d, "update-ref", "-d", "refs/remotes/origin/board-mirror")    # nothing says a board exists
        for args in (["resume"], ["resume", "--role", "orchestrator"]):
            rc, out = self.run_kit(*args)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("STOP", out)

    def test_stress_I2_a_clone_whose_board_is_only_in_git_says_so(self):
        rc, out = self.run_kit("resume", "--role", "orchestrator")
        self.assertStops(rc, out, "cannot read the board", "THIS CLONE HAS NO BOARD YET")

    def test_stress_I6_an_empty_new_board_is_a_board_not_an_error(self):
        make_db(self.db, {})                                # readable, no post yet, no server running
        rc, out = self.run_kit("resume", "--role", "orchestrator")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("STOP", out)


if __name__ == "__main__":
    unittest.main()
