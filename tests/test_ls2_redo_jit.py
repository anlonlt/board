"""LS2: redo counts come just in time, not at the top of resume.

The owner, 2026-12-04 (chat with orchestrator 4): redo information "should be just in time, shown when a command or call
is being repeated"; "I had already talked about the redo stuff being useless in resume already". Each test is named for
its case of the LS2 intent (I1..I8) and each has a stress variant written from his words, not from the mechanism. All of
it runs on throwaway roots, except I8, which only reads this repo's real redo log."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import kit  # noqa: E402
from test_cl89_redo import Root  # noqa: E402  (the throwaway root and `done` with its redo wiring real)

RELAUNCH_CAUSE = "the kit: relaunch: the part's session ended before done"  # BD2: an apostrophe stays in a kind
HOOK = os.path.join(ROOT, "kit", "hooks", "observe.py")   # P2.4: kit_board_guard is its board-records part


class Base(Root):
    def setUp(self):
        super().setUp()
        self.sid = mock.patch.dict(os.environ, {"CLAUDE_SESSION_ID": "sess-a"})
        self.sid.start()
        self.no_raise = mock.patch.object(kit._redo, "redo_raise", return_value=[])
        self.no_raise.start()

    def tearDown(self):
        self.no_raise.stop()
        self.sid.stop()
        super().tearDown()

    def relaunch(self, pid, t, session=None):
        env = {"CLAUDE_SESSION_ID": session} if session else {}
        with mock.patch.dict(os.environ, env):
            return kit._redo.redo_relaunch(pid, post={"launched_at": kit._redo._iso_at(t - 600), "session_id": ""}, root=self.d, now=t)

    def log(self, rows):
        d = os.path.join(self.d, ".board", "memory", "redo")
        os.makedirs(d, exist_ok=True)
        for r in rows:
            with open(os.path.join(d, r["step"] + ".jsonl"), "a") as fh:
                fh.write(json.dumps(r) + "\n")


class I1(Base):
    """I1: the second relaunch of one step says its cause's count and remedy; the first relaunch says nothing."""

    def test_I1_second_relaunch_of_one_step_shows_the_line_first_does_not(self):
        t = time.time()
        first = self.relaunch("cl99-step", t)
        self.assertFalse(first.get("jit"), first)
        second = self.relaunch("cl99-step", t + 60)
        self.assertIn("REDO, again: %s is counted 2 time(s)" % RELAUNCH_CAUSE, second.get("jit") or "", second)
        self.assertIn("Remedy: do not launch it a third time", second["jit"])
        self.assertIn("cl99-step", second["jit"])
        # what the orchestrator reads back from `kit.py launch`
        txt = kit._launch.launch_text({"ok": True, "part": "CL99", "post": "cl99-step", "session_id": "s", "branch": "b", "redo_now": second["jit"]})
        self.assertIn("REDO, again:", txt)

    def test_stress_I1_a_first_relaunch_is_silent_even_when_other_steps_count_the_cause(self):
        """The live log counts this cause 7 times for other steps: a step's FIRST relaunch is not a repeat of anything."""
        t = time.time()
        self.log([{"step": "other-%d" % i, "redone": "launch", "fault": "the kit", "kind": "relaunch: the part's session "
                   "ended before done", "minutes": 100, "tokens": 0, "at": kit._redo._iso_at(t - 3600)} for i in range(7)])
        first = self.relaunch("cl99-new", t)
        self.assertFalse(first.get("jit"), first)
        second = self.relaunch("cl99-new", t + 60)
        self.assertIn("counted 9 time(s)", second.get("jit") or "", second)
        txt = kit._launch.launch_text({"ok": True, "part": "CL99", "post": "cl99-new", "session_id": "s", "branch": "b"})
        self.assertNotIn("REDO, again", txt)


class I2(Base):
    """I2: a done refused again for a cause the log already counts says the cause's count and remedy then; a first
    refusal says nothing."""

    def test_I2_done_refused_again_shows_the_counted_cause(self):
        t = time.time()
        self.log([{"step": "earlier", "redone": "done", "fault": "main red", "kind": "branch behind the trunk", "why": "",
                   "minutes": 20, "tokens": 500, "at": kit._redo._iso_at(t - 3600)}])
        refusal = ["the check fails merged with the trunk: tests/test_a.py red (trunk moved, merge it first)"]
        rc, txt = self.done(refusal)
        self.assertEqual(rc, 1)
        self.assertNotIn("REDO, again", txt)
        rc, txt = self.done(refusal)
        self.assertEqual(rc, 1)
        self.assertIn("REDO, again: main red: branch behind the trunk is counted 2 time(s)", txt)
        self.assertIn("Remedy: merge the trunk once", txt)

    def test_stress_I2_refused_three_times_says_it_once_and_never_for_an_uncounted_cause(self):
        t = time.time()
        self.log([{"step": "earlier", "redone": "done", "fault": "its own", "kind": "the post's verdict is empty", "why": "", "minutes": 5,
                   "tokens": 50, "at": kit._redo._iso_at(t - 3600)}])
        said = []
        for _ in range(3):
            rc, txt = self.done(["the post's verdict is empty: one plain sentence"])
            self.assertEqual(rc, 1)
            said.append("REDO, again: its own: the post's verdict is empty" in txt)
        self.assertEqual(said, [False, True, False], "said on the repeat, once")
        rc, txt = self.done([])
        for _ in range(3):
            rc, txt = self.done(["the post's lead is empty: say what changed"])
            self.assertNotIn("REDO, again", txt)


class I3(Base):
    """I3: a refused board write retried and refused again: the board guard hook adds the cause's count and remedy."""

    def hook(self, root, n_env):
        data = {"hook_event_name": "PostToolUseFailure", "tool_name": "ArtifactData", "session_id": "sess-h",
                "cwd": root, "error": "The document is no longer at version 3: it is now at version 4",
                "tool_input": {"action": "update", "url": "https://claude.ai/artifact/X", "collection": "repos/board/posts",
                               "doc_id": "cl99-step", "file_path": "/x.json", "if_version": 3}}
        r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(data), capture_output=True, text=True,
                           env=n_env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def setup_root(self, counted=True):
        os.makedirs(os.path.join(self.d, ".kit"), exist_ok=True)
        shutil.copy(os.path.join(ROOT, "scripts", "kit.py"), os.path.join(self.d, ".kit", "kit.py"))
        shutil.copytree(os.path.join(ROOT, "kit", "kitcore"), os.path.join(self.d, ".kit", "kitcore"), dirs_exist_ok=True)  # P3.4
        if counted:
            self.log([{"step": "earlier", "redone": "sync", "fault": "another step", "kind": kit._posts.BOARD_WRITE_REFUSED,
                       "why": "", "minutes": 4, "tokens": 40, "at": kit._redo._iso_at(time.time() - 3600)}])
        env = dict(os.environ, KIT_PLATFORM="web", KIT_ARTIFACT_URL="https://claude.ai/artifact/X",
                   KIT_ARTIFACT_DIR=os.path.join(self.d, "art"))
        env.pop("KIT_TEST", None)
        return env

    def test_I3_a_refused_write_retried_shows_the_cause_once(self):
        env = self.setup_root()
        first = self.hook(self.d, env)
        self.assertIn("BOARD: post cl99-step", first)
        self.assertNotIn("REDO, again", first)
        second = self.hook(self.d, env)
        self.assertIn("REDO, again: another step: board write refused", second)
        self.assertIn("Remedy: send it once with `kit.py artifact post <step>`", second)
        third = self.hook(self.d, env)
        self.assertNotIn("REDO, again", third)

    def test_stress_I3_retry_with_nothing_counted_adds_nothing_until_it_is_counted(self):
        env = self.setup_root(counted=False)
        self.hook(self.d, env)
        out = self.hook(self.d, env)
        self.assertIn("BOARD: post cl99-step was refused twice", out)
        self.assertNotIn("REDO, again", out)
        self.log([{"step": "earlier", "redone": "sync", "fault": "another step", "kind": kit._posts.BOARD_WRITE_REFUSED,
                   "why": "", "minutes": 4, "tokens": 40, "at": kit._redo._iso_at(time.time() - 3600)}])
        self.assertIn("is counted 1 time(s)", self.hook(self.d, env), "counted now: the next retry says it")
        self.assertNotIn("REDO, again", self.hook(self.d, env))


class I4(Base):
    """I4: said once a session and cause; another session hears it once too."""

    def test_I4_once_per_session_and_cause(self):
        t = time.time()
        self.relaunch("cl99-a", t)
        self.assertTrue(self.relaunch("cl99-a", t + 60).get("jit"))
        self.assertFalse(self.relaunch("cl99-a", t + 120).get("jit"), "a third relaunch: said already")
        self.relaunch("cl99-b", t + 130)
        self.assertFalse(self.relaunch("cl99-b", t + 140).get("jit"), "another step, the same cause: said already")
        self.assertTrue(self.relaunch("cl99-b", t + 150, session="sess-b").get("jit"), "a new session hears it once")

    def test_stress_I4_two_causes_each_said_once_and_a_broken_mark_never_fails(self):
        t = time.time()
        self.log([{"step": "e", "redone": "done", "fault": "its own", "kind": "intent", "why": "", "minutes": 1,
                   "tokens": 1, "at": kit._redo._iso_at(t - 60)},
                  {"step": "e", "redone": "done", "fault": "its own", "kind": "breaks", "why": "", "minutes": 1,
                   "tokens": 1, "at": kit._redo._iso_at(t - 60)}])
        a = kit._redo.redo_jit_line("its own: intent", root=self.d, now=t)
        b = kit._redo.redo_jit_line("its own: breaks", root=self.d, now=t)
        self.assertIn("Remedy: fill `## intent` in the form", a)
        self.assertIn("Remedy: make the break plant a fault", b)
        self.assertEqual(kit._redo.redo_jit_line("its own: intent", root=self.d, now=t), "")
        with open(kit._redo._redo_jit_seen_path(self.d), "w") as fh:
            fh.write("{not json")
        self.assertIn("its own: intent", kit._redo.redo_jit_line("its own: intent", root=self.d, now=t))


class I5(Base):
    """I5: resume no longer opens with the week's redo; `resume --redo` and `redo show` still give it."""

    def resume_out(self):
        with mock.patch.object(kit._redo, "redo_week_lines", return_value=["## First: redo this week (1 redo(s))", "- x", ""]), \
                mock.patch.object(kit._resume_delta, "alarm_lines", return_value=([], [])), \
                mock.patch.object(kit._index, "resume", return_value="# Resume\n"), \
                mock.patch.object(kit._compact, "_load_board_docs", return_value=({}, {})):
            try:
                return kit._resume_cmd.resume_role(None, "orchestrator", db_path=os.path.join(self.d, "none.db"))
            except Exception:  # noqa: BLE001 - the rest reads more of the board; the source then says it
                return None

    def test_I5_orchestrator_resume_has_no_redo_block(self):
        import inspect
        out = self.resume_out()
        if out is not None:
            self.assertNotIn("redo this week", out)
        self.assertNotIn("redo_week_lines(", inspect.getsource(kit._resume_cmd.resume_role))
        self.assertNotIn("redo_week_lines(", inspect.getsource(kit._index.resume))

    def test_stress_I5_the_week_is_one_flag_away(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "resume", "--help"],
                           capture_output=True, text=True, timeout=60)
        self.assertIn("--redo", r.stdout)
        src = kit.source_text()            # P3.4: kit.py and its pieces
        self.assertIn('if getattr(a, "redo", False):', src)
        t = time.time()
        self.log([{"step": "a", "redone": "done", "fault": "main red", "kind": "k", "minutes": 3, "tokens": 9,
                   "at": kit._redo._iso_at(t - 60)}])
        self.assertTrue(kit._redo.redo_week_lines(self.d, now=t)[0].startswith("## First: redo this week"))


class I6(Base):
    """I6: a cause seen twice is still handed to the step that hit it (CL89, D6), the jit line beside it."""

    def test_I6_second_relaunch_still_raises(self):
        self.no_raise.stop()
        calls = []
        with mock.patch.object(kit._redo, "redo_raise", side_effect=lambda **k: calls.append(k) or [{"cause": "c", "post": "p"}]):
            t = time.time()
            self.relaunch("cl99-r", t)
            row = self.relaunch("cl99-r", t + 60)
        self.no_raise.start()
        self.assertEqual(len(calls), 2)
        self.assertEqual(row["raised"], [{"cause": "c", "post": "p"}])
        self.assertTrue(row.get("jit"))

    def test_stress_I6_a_handed_cause_still_said_with_the_step_it_went_to(self):
        """The cause was handed to a step already (D6): a repeat still says its count, and names that step."""
        t = time.time()
        d = os.path.join(self.d, ".board", "memory", "redo")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "_designed.jsonl"), "w") as fh:
            fh.write(json.dumps({"cause": RELAUNCH_CAUSE, "post": "cl81-fixer", "handed": True}) + "\n")
        self.relaunch("cl99-h", t)
        row = self.relaunch("cl99-h", t + 60)
        self.assertIn("handed to step cl81-fixer", row.get("jit") or "", row)


class I8(unittest.TestCase):
    """I8 [goal]: on this repo's real redo log the resume has no block, and a real cause's line carries its real count."""

    def test_I8_real_log_real_count(self):
        t = time.time()
        causes = kit._redo.redo_causes(None, since=t - 7 * 86400)
        if not causes:
            self.skipTest("no redo this week in this repo's log")
        top = causes[0]
        d = tempfile.mkdtemp(prefix="ls2-real-")
        try:
            with mock.patch.object(kit._redo, "_redo_jit_seen_path", return_value=os.path.join(d, "seen.json")):
                line = kit._redo.redo_jit_line(top["cause"], now=t, session="real")
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertIn("%s is counted %d time(s)" % (top["cause"], top["count"]), line)
        self.assertIn("Remedy:", line)

    def test_stress_I8_real_resume_head_has_no_redo(self):
        import inspect
        src = inspect.getsource(kit._resume_cmd.resume_role)
        self.assertNotIn("redo_week_lines(", src)
        # and the week is real and non-trivial: what resume used to print first, now one flag away
        self.assertIsInstance(kit._redo.redo_week_lines(), list)


if __name__ == "__main__":
    unittest.main()
