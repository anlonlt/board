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
    def test_every_entry_agents_md_points_to_is_live(self):
        # CA8: the rules live in the ledger; AGENTS.md only points to them. D11: the fact, not a sentence: each id it
        # names is a live entry (R22 was replaced by D18, the owner 2026-12-10, and the pointer moved with it)
        import re
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        import ledger
        live = {e["id"] for e in ledger.load_entries(os.path.join(ROOT, ".board", "memory")) if e["status"] == "active"}
        with open(os.path.join(ROOT, "AGENTS.md"), encoding="utf-8") as fh:
            named = set(re.findall(r"\*\*([A-Z]\d+)\*\*", fh.read()))
        self.assertTrue(named)
        self.assertEqual(sorted(named - live), [])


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



class LandSaysWhy(unittest.TestCase):
    """O3 (the owner, 2026-12-10: "discarding output is a common theme"): land's refusal carries the failing suite's
    own lines, never only its name (12-10: five hand runs to find why post_gate read red)."""

    def test_the_refusal_quotes_the_failure(self):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        from kitcore import landing
        text = ("[PASS] tests/test_a.py (1 s)\n[RED ON MAIN] tests/test_x.py (3 s)\n\n" + "=" * 70 + "\nFAIL: test_y\n" + "-" * 70 + "\n"
                "AssertionError: NOT READY: real_project\n[PASS] tests/test_b.py (1 s)\n" + "=" * 60 + "\nSUMMARY: 2 passed\n")
        said = landing.suite_output(text, ["tests/test_x.py"])
        self.assertIn("AssertionError: NOT READY: real_project", said)
        self.assertNotIn("test_b", said)


class RuntimeFilesAreNoChange(unittest.TestCase):
    def test_the_kits_run_files_touch_no_area(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        subprocess.run(["git", "init", "-q", "-b", "main", d], check=True)
        subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "1"],
                       check=True)
        for rel in (".kit/run/resume/x.json", ".kit/run/artifact/out/p.json", ".kit/board_data/compact.db"):
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            open(os.path.join(d, rel), "w").close()
        subprocess.run(["git", "-C", d, "config", "status.showUntrackedFiles", "all"], check=True)
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        from kitcore import memory
        self.assertEqual(memory.real_project_areas(d), [])


class RealProjectNamesItsEvidence(unittest.TestCase):
    def test_each_area_names_the_file_that_made_it(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        g = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), check=True)  # noqa: E731
        g("init", "-q", "-b", "main")
        g("commit", "-q", "--allow-empty", "-m", "1")
        os.makedirs(os.path.join(d, "kit"))
        open(os.path.join(d, "kit", "resume_x.py"), "w").close()
        g("add", "kit/resume_x.py")
        os.makedirs(os.path.join(d, "kit", "__pycache__"))
        open(os.path.join(d, "kit", "__pycache__", "compact.cpython-313.pyc"), "w").close()
        g("add", "-f", "kit/__pycache__/compact.cpython-313.pyc")
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        from kitcore import memory
        self.assertEqual(memory.real_project_areas(d), ["resume"])
        self.assertIn("kit/resume_x.py", memory.AREA_EVIDENCE["resume"])


class LandsOutputReachesTheChat(unittest.TestCase):
    def test_the_guard_never_offers_a_detached_land(self):
        why = g.long_call_refusal({"command": "python3 -I .kit/kit.py land s1"})
        self.assertIn("run_in_background", why)
        self.assertNotIn("--bg", why)


if __name__ == "__main__":
    unittest.main()
