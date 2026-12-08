"""RF1: the redo log blames the right side and never goes silent (train redo-log: "Every redo is logged with the right
fault, nowhere silently skipped"). Source: CL89's real-project run on anlonlt/harmonize, 2026-12-04: a board-down
refusal filed as the part's own, nothing written and nothing said for a project copied under /tmp, and refused pushes
never reaching the log since the pre-push hook stopped refusing (854a059d).

Each case of the intent (I1..I6) has its test and an adversarial variant. The project runs are real processes: the
kit and landing copied into a throwaway git project under the temp dir, the way the Harmonize run had it."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402
import save_on_stop as kit_stop  # noqa: E402  (P2.3: the Stop hook's push)

BOARD_DOWN = ("STOP: `kit.py done` cannot start here: cannot read the board: the board server refused or failed "
              "(http://127.0.0.1:8765)")
REDO_ENV = ("KIT_NO_LEDGER", "KIT_NO_REDO", "KIT_ARTIFACT_DIR", "KIT_MIRROR", "KIT_STOP_PUSH")


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True)


def clean_env():
    e = {k: v for k, v in os.environ.items() if k not in REDO_ENV}
    e["PYTHONWARNINGS"] = "ignore"
    return e


class Project(unittest.TestCase):
    """A project copied under the temp dir: its kit, its landing, its memory, its git, a bare origin."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="rf1-")
        self.p = os.path.join(self.t, "proj")
        os.makedirs(os.path.join(self.p, ".kit"))
        os.makedirs(os.path.join(self.p, ".board", "memory"))
        shutil.copy(os.path.join(ROOT, "scripts", "kit.py"), os.path.join(self.p, ".kit", "kit.py"))
        shutil.copytree(os.path.join(ROOT, "kit", "kitcore"), os.path.join(self.p, ".kit", "kitcore"), dirs_exist_ok=True)  # P3.4
        shutil.copy(os.path.join(ROOT, "kit", "landing.py"), os.path.join(self.p, ".kit", "landing.py"))
        git(self.p, "init", "-q", "-b", "work")
        with open(os.path.join(self.p, "a.txt"), "w") as fh:
            fh.write("a\n")
        git(self.p, "add", "-A")
        git(self.p, "commit", "-qm", "a")
        self.bare = os.path.join(self.t, "origin.git")
        git(self.t, "init", "-q", "--bare", self.bare)
        git(self.p, "remote", "add", "origin", self.bare)
        os.makedirs(os.path.join(self.p, ".kit", "run"), exist_ok=True)
        with open(os.path.join(self.p, ".kit", "run", "step"), "w") as fh:
            fh.write("cl89-dry-run\n")
        self.saved = {k: os.environ.pop(k, None) for k in REDO_ENV}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.t, ignore_errors=True)

    def kit(self, *a):
        r = subprocess.run([sys.executable, "-I", os.path.join(self.p, ".kit", "kit.py")] + list(a), cwd=self.p,
                           capture_output=True, text=True, env=clean_env(), timeout=120)
        return r

    def rows(self):
        d = os.path.join(self.p, ".board", "memory", "redo")
        out = []
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            with open(os.path.join(d, f)) as fh:
                out += [json.loads(x) for x in fh if x.strip()]
        return out

    def refuse_pushes(self, on=True):
        h = os.path.join(self.bare, "hooks", "pre-receive")
        if on:
            with open(h, "w") as fh:
                fh.write("#!/bin/sh\necho 'remote: refused by the test' >&2\nexit 1\n")
            os.chmod(h, 0o755)
        elif os.path.exists(h):
            os.remove(h)


class I1(unittest.TestCase):
    """I1: the board down or unreadable is the kit's fault; the part's own refusals stay its own."""

    def test_I1_board_down_refusal_is_the_kits_fault(self):
        for t in (BOARD_DOWN, "cannot read the board: the board server refused or failed",
                  "the board server is down", "board is unreachable: connection refused",
                  "done: no board server at http://127.0.0.1:8765"):
            self.assertEqual(kit._redo.redo_fault(t), "the kit", t)

    def test_stress_I1_own_labels_still_win_even_when_they_name_the_board(self):
        for t in ("pieces still open: the board server piece, cannot read the board yet",
                  "check: failed: test_board_down", "intent: no `- found:` line"):
            self.assertEqual(kit._redo.redo_fault(t), "its own", t)
        # the cause of a refused-then-passed done is the board outage, not the own refusal that came with it
        st = None
        d = tempfile.mkdtemp(prefix="rf1-i1-")
        try:
            os.makedirs(os.path.join(d, ".board", "memory"))
            with mock.patch.dict(os.environ, {}, clear=False):
                for k in REDO_ENV:
                    os.environ.pop(k, None)
                st = kit._redo.redo_refused("cl89-dry-run", "done", ["check: failed", BOARD_DOWN], root=d, tokens=0)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(st["fault"], "the kit")


class I2(Project):
    """I2: a real project copied under /tmp logs its redo rows."""

    def test_I2_project_under_tmp_writes_its_row(self):
        self.assertEqual(self.kit("redo", "refused", "--cmd", "done", "--post", "cl89-dry-run", "--why", BOARD_DOWN).returncode, 0)
        r = self.kit("redo", "passed", "--cmd", "done", "--post", "cl89-dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = self.rows()
        self.assertEqual(len(rows), 1, r.stdout)
        self.assertEqual((rows[0]["step"], rows[0]["redone"]), ("cl89-dry-run", "done"))

    def test_stress_I2_project_under_tmp_with_its_board_elsewhere_in_tmp(self):
        art = os.path.join(self.t, "elsewhere", "artifact")
        os.makedirs(art)
        e = clean_env()
        e["KIT_ARTIFACT_DIR"] = art
        e["KIT_MIRROR"] = os.path.join(self.t, "board-mirror")
        for act in (["refused", "--why", BOARD_DOWN], ["passed"]):
            subprocess.run([sys.executable, "-I", os.path.join(self.p, ".kit", "kit.py"), "redo", act[0], "--cmd", "done",
                            "--post", "cl89-dry-run"] + act[1:], cwd=self.p, env=e, capture_output=True, timeout=120)
        self.assertEqual(len(self.rows()), 1)


class I3(unittest.TestCase):
    """I3: a unit test's temp board pointing at this repo writes nothing here, and says so."""

    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in REDO_ENV}
        self.t = tempfile.mkdtemp(prefix="rf1-i3-")
        # the temp dir as the kit sees it is this test's own: this repo (wherever it runs, a copy under /tmp included)
        # is then a project outside it, as a real checkout is
        self.tmp = mock.patch.object(kit.tempfile, "gettempdir", return_value=self.t)
        self.tmp.start()
        self.redo_dir = kit._redo._redo_dir()
        self.before = sorted(os.listdir(self.redo_dir)) if os.path.isdir(self.redo_dir) else []
        kit._redo._REDO_SAID.clear()

    def tearDown(self):
        self.tmp.stop()
        for k in REDO_ENV:
            os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.t, ignore_errors=True)
        after = sorted(os.listdir(self.redo_dir)) if os.path.isdir(self.redo_dir) else []
        self.assertEqual(after, self.before, "a test wrote into this repo's redo log")

    def _skipped_and_said(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(kit._redo.redo_refused("rf1-test-only-step", "done", [BOARD_DOWN], tokens=0))
            self.assertIsNone(kit._redo.redo_passed("rf1-test-only-step", "done", tokens=0))
        self.assertIn("redo: no row written:", err.getvalue())
        return err.getvalue()

    def test_I3_temp_artifact_dir_skips_and_says_why(self):
        os.environ["KIT_ARTIFACT_DIR"] = os.path.join(self.t, "artifact")
        self.assertIn("artifact dir", self._skipped_and_said())

    def test_stress_I3_temp_mirror_only_and_env_switch_each_name_their_reason(self):
        os.environ["KIT_MIRROR"] = os.path.join(self.t, "board-mirror")
        self.assertIn("mirror", self._skipped_and_said())
        os.environ.pop("KIT_MIRROR")
        kit._redo._REDO_SAID.clear()
        os.environ["KIT_NO_REDO"] = "1"
        self.assertIn("KIT_NO_REDO is set", self._skipped_and_said())
        # the command line says it too, never a bare {"redo": null}
        e = clean_env()
        e["KIT_NO_REDO"] = "1"
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "redo", "passed", "--cmd", "done",
                            "--post", "rf1-test-only-step"], cwd=ROOT, env=e, capture_output=True, text=True, timeout=120)
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]).get("skipped"), "KIT_NO_REDO is set", r.stdout)


class I4(Project):
    """I4: a push the kit makes and the remote refuses is remembered; the next one that passes writes one row."""

    def test_I4_stop_hook_push_refused_then_passing_writes_a_push_row(self):
        self.refuse_pushes(True)
        pushed, why = kit_stop.push(self.p)
        self.assertFalse(pushed)
        self.assertTrue(os.path.isfile(os.path.join(self.p, ".kit", "run", "redo", "cl89-dry-run.push.json")), why)
        self.assertEqual(self.rows(), [])
        self.refuse_pushes(False)
        pushed, _ = kit_stop.push(self.p)
        self.assertTrue(pushed)
        rows = self.rows()
        self.assertEqual([(r["step"], r["redone"]) for r in rows], [("cl89-dry-run", "push")])
        self.assertIn("refused by the test", rows[0]["why"])

    def test_stress_I4_end_session_push_and_an_ordinary_push_logs_nothing(self):
        pushed, _ = kit_stop.push(self.p)                # nothing refused before: no row, no pending file
        self.assertTrue(pushed)
        self.assertEqual(self.rows(), [])
        self.assertFalse(os.path.isdir(os.path.join(self.p, ".kit", "run", "redo")) and
                         os.listdir(os.path.join(self.p, ".kit", "run", "redo")))
        # end_session's push, refused 5 times then passing (its own retries sleep: no sleep here)
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        import end_session
        self.refuse_pushes(True)
        git(self.p, "commit", "-q", "--allow-empty", "-m", "b")
        with mock.patch.object(end_session, "ROOT", self.p), mock.patch.object(end_session.time, "sleep"), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(end_session.push("origin", "work"))
            self.refuse_pushes(False)
            self.assertTrue(end_session.push("origin", "work"))
        rows = self.rows()
        self.assertEqual([(r["redone"], r["refusals"]) for r in rows], [("push", 1)])
        self.assertEqual(rows[0]["fault"], "its own")


class I6(Project):
    """I6 [goal]: CL89's dry run on a project under /tmp: done refused twice for the board, then passed: one row, the
    kit's fault, and `redo show` lists it."""

    def harmonize_refusal(self):
        """The refusal Harmonize's CL89 run met, read from the board itself: CL89's post, its real_project (the local
        board, else its Artifact copy); a checkout with no board copy (a throwaway copy) falls back to its words."""
        import sqlite3
        db = os.path.join(ROOT, ".kit", "board_data", "board.db")
        out = ""
        if os.path.isfile(db):
            c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
            try:
                for (data,) in c.execute("select data from docs where collection='posts' and doc_id like 'cl89-every-redo%'"):
                    out += str((json.loads(data).get("real_project") or {}).get("output") or "")
            finally:
                c.close()
        m = __import__("re").search(r"cannot read the board: the board server refused or failed", out)
        return ("STOP: `kit.py done` cannot start here ... " + m.group(0)) if m else BOARD_DOWN

    def test_I6_harmonize_dry_run_shape_logs_one_row_blamed_on_the_kit(self):
        why = self.harmonize_refusal()
        self.assertEqual(kit._redo.redo_fault(why), "the kit", why)
        for _ in range(2):
            self.kit("redo", "refused", "--cmd", "done", "--post", "cl89-dry-run", "--why", why)
        r = self.kit("redo", "passed", "--cmd", "done", "--post", "cl89-dry-run")
        row = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual((row.get("fault"), row.get("refusals")), ("the kit", 2), r.stdout + r.stderr)
        show = self.kit("redo", "show").stdout
        self.assertIn("the kit:", show)
        self.assertNotIn("No redo", show)

    def test_stress_I6_a_second_passed_without_refusal_says_why_no_row(self):
        r = self.kit("redo", "passed", "--cmd", "done", "--post", "cl89-dry-run")
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIsNone(out.get("redo"))
        self.assertTrue(out.get("why") or out.get("skipped"), out)
        self.assertEqual(self.rows(), [])


if __name__ == "__main__":
    unittest.main()
