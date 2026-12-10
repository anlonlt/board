"""T2 follow-ups (the owner, 2026-12-10: "definitely change the rule about full suites before commit so that a literal
application never wastes test reruns for small changes"; "are there any problems similar to this"): the full gate is
never asked per commit, the guard lets a run that runs nothing through, and the Stop hook waits for a test run going on
instead of asking for a commit before it ends.

Run via: python3 -m unittest tests.test_t2_no_waste -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import guard_rules as g  # noqa: E402
import save_on_stop as s  # noqa: E402


class TheRule(unittest.TestCase):
    def test_the_ledger_says_the_full_gate_is_never_per_commit(self):
        # CA8: the rule lives in the ledger (R22); AGENTS.md only points to it
        with open(os.path.join(ROOT, ".board", "memory", "ledger.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("never `--since` per commit", text)
        with open(os.path.join(ROOT, "AGENTS.md"), encoding="utf-8") as fh:
            self.assertIn("R22", fh.read())


class GuardLetsAListThrough(unittest.TestCase):
    def test_list_runs_nothing_so_it_may_run_in_the_foreground(self):
        for cmd in ("python3 scripts/run_all_tests.py --list", "python3 scripts/run_all_tests.py --list --as web",
                    "python3 scripts/run_all_tests.py --clean"):
            self.assertIsNone(g.long_call_refusal({"command": cmd}), cmd)
        for cmd in ("python3 scripts/run_all_tests.py --keep-going", "python3 scripts/run_all_tests.py --clean --yes"):
            self.assertTrue(g.long_call_refusal({"command": cmd}), cmd)


class StopWaitsForARunningGate(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.jobs = os.path.join(self.d, "jobs")
        os.makedirs(self.jobs)
        self.repo = os.path.join(self.d, "repo")
        git = lambda *a: subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),  # noqa: E731
                                        capture_output=True, text=True, check=True)
        os.makedirs(os.path.join(self.repo, "scripts"))
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        shutil.copy(os.path.join(ROOT, "scripts", "device.py"), os.path.join(self.repo, "scripts", "device.py"))
        with open(os.path.join(self.repo, "a.txt"), "w") as fh:
            fh.write("a\n")
        git("add", "-A")
        git("commit", "-qm", "1")
        with open(os.path.join(self.repo, "a.txt"), "w") as fh:
            fh.write("b\n")
        self.env = dict(os.environ, KIT_JOBS_DIR=self.jobs)

    def verdict(self):
        old = dict(os.environ)
        os.environ.update(self.env)
        try:
            return s.commit_verdict({}, self.repo)
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_a_dirty_tree_asks_for_a_commit(self):
        reason, _ = self.verdict()
        self.assertIn("not committed", reason or "")

    def test_a_test_run_going_on_in_this_repo_is_waited_for(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        with open(os.path.join(self.jobs, "j.json"), "w") as fh:
            json.dump({"pid": p.pid, "kind": "tests", "need_mb": 1,
                       "cmd": "%s %s/scripts/run_all_tests.py --keep-going" % (sys.executable, self.repo)}, fh)
        reason, note = self.verdict()
        self.assertNotIn("not committed", reason or "")
        self.assertIn("a test run is going", note)


if __name__ == "__main__":
    unittest.main()
