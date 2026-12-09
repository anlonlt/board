"""P4.1b part 2: absent hooks are detected, never assumed; the orchestrator answers the owner only from a fresh read.

- each hook event marks session_dir(sid)/hooks.json (SessionStart, UserPromptSubmit, Stop), through the hooks' own entry
- a kit command checks the marks once a session: no SessionStart mark means the hookless steps, once, with the events
  seen recorded in observed.json; a SessionStart mark means nothing printed
- `kit.py resume` stamps its own read; board_cli's reply (the path agy's board_reply and Claude's replies take) refuses
  an orchestrator's reply on a stale read and lets a part's through; `kit.py artifact post` too
(The "Link for AI" page's hookless steps and its `session_record` submission: tests/test_access.py, Guests.)
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import common, probe  # noqa: E402


def load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_POST", "KIT_RUN_DIR", "KIT_SESSION_ID")}
    env.update(KIT_ACTIVITY="0", KIT_NO_LEDGER="1")
    env.update(extra)
    return env


class Marks(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, ".kit"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self._env = dict(os.environ)
        os.environ.pop("KIT_RUN_DIR", None)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self._env)))

    def marks(self, sid):
        return common.read_json(os.path.join(common.session_dir(sid, self.root), "hooks.json")) or {}

    def hook(self, script, ev, sid):
        env = clean_env(CLAUDE_PROJECT_DIR=self.root, CLAUDE_CODE_SESSION_ID=sid)
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hooks", script)],
                              input=json.dumps({"hook_event_name": ev, "session_id": sid, "cwd": self.root,
                                                "stop_hook_active": True}),
                              capture_output=True, text=True, env=env, cwd=self.root, timeout=60)

    def test_each_hook_event_marks_the_session(self):
        self.hook("stage_gate.py", "SessionStart", "s1")
        self.hook("stage_gate.py", "UserPromptSubmit", "s1")
        self.hook("save_on_stop.py", "Stop", "s1")
        self.assertEqual(set(self.marks("s1")), {"SessionStart", "UserPromptSubmit", "Stop"})

    def test_no_session_start_mark_gives_the_steps_once(self):
        probe.mark_hook(self.root, "s2", "Stop")          # a Stop fired, SessionStart never did (2026-12-08)
        lines = probe.hook_check(self.root, "s2", platform="web")
        text = "\n".join(lines)
        self.assertIn("no SessionStart hook ran", text)
        self.assertIn("events seen: Stop", text)
        self.assertIn("kit.py start", text)
        self.assertIn("end_session.py", text)
        obs = common.read_json(os.path.join(common.session_dir("s2", self.root), "observed.json"))
        self.assertEqual(obs["hook_events"], ["Stop"])
        self.assertIn({"capability": "hooks", "declared": True, "observed": False}, obs["mismatches"])
        self.assertEqual(probe.hook_check(self.root, "s2", platform="web"), [], "once a session")

    def test_a_session_start_mark_prints_nothing(self):
        probe.mark_hook(self.root, "s3", "SessionStart")
        self.assertEqual(probe.hook_check(self.root, "s3", platform="web"), [])
        self.assertEqual(probe.hook_check(self.root, "", platform="web"), [], "no id: nothing to look under")


class FreshRead(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, ".kit"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.run_dir = os.path.join(self.root, "run")

    def cli(self, *args, role=""):
        env = clean_env(KIT_RUN_DIR=self.run_dir, KIT_ROLE=role)
        env.pop("KIT_TEST", None)
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "board", "board_cli.py"),
                               "--url", "http://127.0.0.1:9"] + list(args),
                              capture_output=True, text=True, env=env, cwd=self.root, timeout=60)

    def test_an_orchestrator_reply_needs_a_fresh_read(self):
        r = self.cli("reply", "x", "--text", "hi", "--from", "orchestrator")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("fresh read", r.stderr)
        r = self.cli("comments", "reply", "t1", "--text", "hi", role="orchestrator")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("fresh read", r.stderr)
        os.environ["KIT_RUN_DIR"] = self.run_dir
        try:
            common.stamp_read(self.root)
        finally:
            os.environ.pop("KIT_RUN_DIR", None)
        r = self.cli("reply", "x", "--text", "hi", "--from", "orchestrator")
        self.assertNotIn("fresh read", r.stderr)          # past the check: the board (not running) is what fails now

    def test_an_inbox_that_could_not_be_read_stamps_nothing(self):
        # (a read inbox stamps it: tests/test_arena_out_of_box.py replies as the orchestrator right after `inbox`)
        self.cli("inbox")
        self.assertFalse(os.path.isfile(os.path.join(self.run_dir, "brief", "last")))

    def test_a_part_reply_is_not_checked(self):
        r = self.cli("reply", "x", "--text", "hi", "--from", "CL30")
        self.assertNotIn("fresh read", r.stderr)

    def test_kit_resume_stamps_its_read_and_artifact_post_checks_it(self):
        env = clean_env(KIT_RUN_DIR=self.run_dir, KIT_ROLE="orchestrator")
        kit = os.path.join(ROOT, "scripts", "kit.py")
        r = subprocess.run([sys.executable, "-I", kit, "artifact", "post", "x"], capture_output=True, text=True,
                           env=env, cwd=self.root, timeout=120)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("fresh read", r.stderr)
        subprocess.run([sys.executable, "-I", kit, "resume", "--brief", "--db", os.path.join(self.root, "none.json")],
                       capture_output=True, text=True, env=env, cwd=self.root, timeout=120)
        self.assertTrue(os.path.isfile(os.path.join(self.run_dir, "brief", "last")))
        r = subprocess.run([sys.executable, "-I", kit, "artifact", "post", "x"], capture_output=True, text=True,
                           env=env, cwd=self.root, timeout=120)
        self.assertNotIn("fresh read", r.stderr)


if __name__ == "__main__":
    unittest.main()
