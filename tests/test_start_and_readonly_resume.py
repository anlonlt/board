"""P3.2b (the owner, 2026-12-08): `resume` only reads; its three writes move to where they belong.

- a part's step branch: `kit.py start --role part` (and the first-prompt hook, which runs it), never `resume`;
- the orchestrator's leader lease: `kit.py start --role orchestrator`, `land` and `done`, never `resume`;
- train close: `land`, never `resume`.

Breaks: put take_step_branch back in resume_role and test_part_resume_leaves_the_checkout_alone fails; leader_claim
back in it and test_orchestrator_resume_claims_no_lease fails; trains_autoclose back in it and
test_orchestrator_resume_closes_no_train fails; drop `start` and the start tests fail; drop land's close and
test_land_closes_the_trains_it_finished fails.

Run via: python3 -m pytest -q tests/test_start_and_readonly_resume.py
"""
import contextlib
import importlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
from test_handoff import kit  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit" / "hooks"))


def git(d, *a):
    r = subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, (a, r.stderr)
    return r.stdout.strip()


def run_main(args):
    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        rc = kit.main(args)
    return rc, o.getvalue()


class PartRepo(unittest.TestCase):
    """A part's checkout on its own branch, lacking the step's saved work on `cl44`."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        git(self.d, "init", "-q", "-b", "main")
        git(self.d, "config", "user.email", "t@t"); git(self.d, "config", "user.name", "t")
        Path(self.d, "a.txt").write_text("base\n"); git(self.d, "add", "."); git(self.d, "commit", "-qm", "base")
        git(self.d, "checkout", "-qb", "cl44")
        Path(self.d, "work.txt").write_text("saved\n"); git(self.d, "add", "."); git(self.d, "commit", "-qm", "saved")
        self.saved = git(self.d, "rev-parse", "cl44")
        git(self.d, "checkout", "-q", "main"); git(self.d, "checkout", "-qb", "part-cl44")
        self.head = git(self.d, "rev-parse", "HEAD")
        self.posts = {"cl44-x": {"part": "CL44", "branch": "cl44", "title": "t", "train": "T", "status": "doing",
                                 "session_id": "old"},
                      "_orchestrator": {"session_id": "o"}}
        self.patches = [mock.patch.object(kit, "ROOT", self.d),
                        mock.patch.object(kit, "_load_board_docs", return_value=(self.posts, {})),
                        mock.patch.object(kit, "_attached_boards", return_value=([], [])),
                        mock.patch.object(kit, "mark_part_branch"),      # never mark this checkout's .kit/run
                        mock.patch.object(kit, "resume", return_value="R\n")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def has_saved(self):
        return subprocess.run(["git", "-C", self.d, "merge-base", "--is-ancestor", self.saved, "HEAD"]).returncode == 0

    def test_part_resume_leaves_the_checkout_alone(self):
        out = kit.resume_role(None, "part", post="cl44-x")
        self.assertEqual(git(self.d, "rev-parse", "HEAD"), self.head)     # nothing merged by a read
        self.assertFalse(self.has_saved())
        self.assertIn("kit.py start --role part --post cl44-x", out)       # and it says what takes the branch

    def test_start_takes_the_part_branch_then_prints_the_brief(self):
        with mock.patch.object(kit, "_startup_guard", return_value=None), \
                mock.patch.object(kit, "resume_brief", return_value="# Brief: part CL44\n") as rb:
            rc, out = run_main(["start", "--role", "part", "--post", "cl44-x"])
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.has_saved())                                  # the step's work brought in
        self.assertIn("# Brief: part CL44", out)
        rb.assert_called_once()
        with mock.patch.object(kit, "_startup_guard", return_value=None), \
                mock.patch.object(kit, "resume_brief", return_value="# Brief: part CL44\n"):
            rc, out2 = run_main(["start", "--role", "part", "--post", "cl44-x"])   # a second run is harmless
        self.assertEqual(rc, 0, out2)
        self.assertNotIn("FIRST", out2)


class Orchestrator(unittest.TestCase):
    def setUp(self):
        self.posts = {"p1": {"part": "P1", "title": "t", "train": "T", "status": "done"},
                      "_train-T": {"train": "T", "goal": "g", "status": "open"},
                      "_orchestrator": {"session_id": "o"}}
        self.claim = mock.MagicMock(return_value={"device": "laptop", "heartbeat": "now", "ttl_minutes": 30,
                                                  "pushed": False})
        self.close = mock.MagicMock(return_value=[("T", "every step done", True)])
        rule = kit._rule
        self.patches = [mock.patch.object(kit, "_load_board_docs", return_value=(self.posts, {})),
                        mock.patch.object(kit, "_attached_boards", return_value=([], [])),
                        mock.patch.object(kit, "resume", return_value="R\n"),
                        mock.patch.object(kit, "git_copy_lines", return_value=[]),
                        mock.patch.object(kit, "_rule", side_effect=lambda k, *a, **kw: "local" if k == "leader_role" else rule(k, *a, **kw)),
                        mock.patch.object(kit, "_may_write_mirror", return_value=True),
                        mock.patch.object(kit, "leader_claim", self.claim),
                        mock.patch.object(kit, "trains_autoclose", self.close)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def test_orchestrator_resume_claims_no_lease(self):
        kit.resume_role("m", "orchestrator")
        self.claim.assert_not_called()

    def test_orchestrator_resume_closes_no_train(self):
        kit.resume_role("m", "orchestrator")
        self.close.assert_not_called()

    def test_start_claims_the_lease_then_prints_the_brief(self):
        with mock.patch.object(kit, "_startup_guard", return_value=None), \
                mock.patch.object(kit, "resume_brief", return_value="# Brief: orchestrator\n"):
            rc, out = run_main(["start", "--role", "orchestrator"])
        self.assertEqual(rc, 0, out)
        self.claim.assert_called_once()
        self.assertIn("lease renewed", out)
        self.assertIn("# Brief: orchestrator", out)

    def test_land_closes_the_trains_it_finished_and_renews_the_lease(self):
        with mock.patch.object(kit, "design_gate", return_value=""), \
                mock.patch.object(kit, "_startup_guard", return_value=None), \
                mock.patch.object(kit, "_landing", return_value=(0, "LANDED p1")), \
                mock.patch.object(kit, "_all_posts", return_value=dict(self.posts)), \
                mock.patch.object(kit, "autoclose_artifact_lines", return_value=[]), \
                mock.patch.dict(os.environ, {"KIT_ROLE": "orchestrator"}):
            rc, out = run_main(["land", "p1"])
        self.assertEqual(rc, 0, out)
        self.close.assert_called_once()
        self.assertIn("train `T`", out)
        self.claim.assert_called_once()
        with mock.patch.object(kit, "design_gate", return_value=""), \
                mock.patch.object(kit, "_startup_guard", return_value=None), \
                mock.patch.object(kit, "_landing", return_value=(1, "NOT LANDED p1: red")), \
                mock.patch.object(kit, "record_refusal"), \
                mock.patch.object(kit, "_all_posts", return_value=dict(self.posts)):
            rc, out = run_main(["land", "p1"])
        self.assertEqual(rc, 1, out)
        self.close.assert_called_once()                                   # a refused land closes nothing more



class Hook(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, ".kit"))
        Path(self.d, ".kit", "kit.py").write_text("")
        self.sg = importlib.import_module("stage_gate")

    def run_prompt(self, env, part=""):
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "# Brief\n", "")
        data = {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "hi", "cwd": self.d}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(self.sg, "part_of", return_value=part), \
                mock.patch.object(self.sg.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(self.sg, "run_dir", return_value=self.d):
            first = self.sg.prompt(data, self.d)
            again = self.sg.prompt(data, self.d)
        return seen, first, again

    def test_the_hook_runs_start_for_a_part_once(self):
        seen, first, again = self.run_prompt({"KIT_ROLE": "part"}, part="cl44-x")
        self.assertEqual(len(seen), 1)
        self.assertIn("start", seen[0]); self.assertNotIn("resume", seen[0])
        self.assertEqual(seen[0][-4:], ["--role", "part", "--post", "cl44-x"])
        self.assertIn("# Brief", first); self.assertEqual(again, "")

    def test_the_hook_runs_start_for_the_orchestrator_once(self):
        seen, first, again = self.run_prompt({"KIT_ROLE": "orchestrator"})
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][-3:], ["start", "--role", "orchestrator"])
        self.assertIn("# Brief", first); self.assertEqual(again, "")


class LaunchLine(unittest.TestCase):
    def test_the_launch_line_names_start_and_both_forms_are_read(self):
        line = kit._launch_text("cl44-x")
        self.assertIn("kit.py start --role part --post cl44-x", line)
        self.assertEqual(kit.launch_post(line), "cl44-x")
        old = "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post cl44-x`: run it and do it."
        self.assertEqual(kit.launch_post(old), "cl44-x")              # sessions launched before
        import guard_rules
        import observe_rules
        for t in (line, old):
            self.assertTrue(guard_rules.LAUNCH_RE.match(t), t)
            self.assertTrue(observe_rules.PART_PROMPT.match(t), t)

    def test_the_orchestrator_templates_start_with_start(self):
        raw = (ROOT / "kit" / "templates" / "ORCHESTRATOR.md").read_text(encoding="utf-8")
        self.assertNotIn("Your prompt is one command, `python3 -I .kit/kit.py resume", raw)
        self.assertIn("Your prompt is one command, `python3 -I .kit/kit.py start --role orchestrator`", raw)


if __name__ == "__main__":
    unittest.main()
