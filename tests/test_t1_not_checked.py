"""T1 (the owner, 2026-12-10): a suite declares what it needs; the runner says "not checked here" instead of a pass or
a red on main. Needs are facts the session observes (kitcore.probe.facts) and capability axes, never a platform's name.

Run via: python3 -m unittest tests.test_t1_not_checked -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kitcore import probe  # noqa: E402


class Facts(unittest.TestCase):
    def test_the_new_facts_are_observed_locally(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        f = probe.facts(str(d))
        self.assertEqual((f["board_copy"], f["kit_installed"], f["git_refs"]), (False, False, []))
        (d / ".kit" / "board_data").mkdir(parents=True)
        (d / ".kit" / "board_data" / "board.db").write_text("")
        (d / ".kit" / "kit.py").write_text("")
        git = lambda *a: subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),  # noqa: E731
                                        capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q", "-b", "main")
        git("commit", "-q", "--allow-empty", "-m", "x")
        git("update-ref", "refs/remotes/origin/board-mirror", git("rev-parse", "HEAD"))
        f = probe.facts(str(d))
        self.assertEqual((f["board_copy"], f["kit_installed"], f["git_refs"], f["shallow"]), (True, True, ["board-mirror"], False))
        self.assertEqual(probe.unmet(("board_copy", "git_ref:board-mirror", "git_ref:trunk"), f), ["git_ref:trunk"])
        self.assertEqual(probe.unmet(("cap:board_io=local_http",), f, platform="cli"), [])
        self.assertEqual(probe.unmet(("cap:board_io=local_http",), f, platform="web"), ["cap:board_io=local_http"])
        with self.assertRaises(ValueError):
            probe.unmet(("no_such_fact",), f)

    def test_a_profile_says_what_it_would_lack_from_its_capabilities(self):
        self.assertFalse(probe.profile_facts("web")["board_copy"])
        self.assertTrue(probe.profile_facts("cli")["board_copy"])
        self.assertFalse(probe.profile_facts("arena")["kit_installed"])


class Runner(unittest.TestCase):
    """A fixture repo with the runner and the kit's kitcore (the facts come from probe)."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / ".gitignore").write_text(".kit/run/\n")
        for f in ("run_all_tests.py", "test_trace.py"):
            self.write("scripts/" + f, (ROOT / "scripts" / f).read_text(encoding="utf-8"))
        shutil.copytree(str(ROOT / "kit" / "kitcore"), str(self.d / "kit" / "kitcore"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.write("tests/test_needs.py", """\
            import unittest
            NEEDS = ("board_copy",)


            class T(unittest.TestCase):
                def test(self):
                    self.fail("RAN: it should not have run without a board copy")
            """)
        self.write("tests/test_partly.py", """\
            import os, unittest
            NEEDS_FOR = {"test_real": ("board_copy",)}
            DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".kit", "board_data", "board.db")


            class T(unittest.TestCase):
                def test_plain(self):
                    pass

                def test_real(self):
                    if not os.path.isfile(DB):
                        self.skipTest("not checked here: needs board_copy")
            """)
        self.write("tests/test_plain.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        pass\n")
        for a in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "1"]):
            subprocess.run(["git", "-C", str(self.d)] + a, check=True, capture_output=True)

    def write(self, rel, text):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text), encoding="utf-8")

    def run_(self, *a):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "KIT_TESTS_VERBOSE", "KIT_PLATFORM")}
        env["KIT_DEVICE_JOB"] = "1"
        return subprocess.run([sys.executable, str(self.d / "scripts" / "run_all_tests.py"), *a], capture_output=True,
                              text=True, env=env, timeout=180, cwd=str(self.d))

    def test_an_unmet_need_is_not_checked_not_passed_and_not_rerun_on_main(self):
        r = self.run_("--keep-going", "--main", "HEAD", "test_needs", "test_plain")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("[NOT CHECKED] tests/test_needs.py: needs board_copy", r.stdout)
        self.assertNotIn("RAN:", r.stdout)
        self.assertNotIn("RED ON MAIN", r.stdout)
        self.assertNotIn("[WAIT]", r.stdout)
        self.assertIn("SUMMARY: 1 passed, 0 failed, 1 not checked here (needs: board_copy)", r.stdout)
        self.assertIn("  NOT CHECKED tests/test_needs.py: needs board_copy", r.stdout)
        memo = json.loads((self.d / ".kit" / "run" / "tests.json").read_text())
        self.assertNotIn("tests/test_needs.py", memo, "a suite not checked leaves no record: it stays pending")

    def test_a_met_need_runs_as_usual(self):
        (self.d / ".kit" / "board_data").mkdir(parents=True)
        (self.d / ".kit" / "board_data" / "board.db").write_text("")
        r = self.run_("--keep-going", "--main", "none", "test_needs")
        self.assertIn("[FAIL] tests/test_needs.py", r.stdout)
        self.assertIn("RAN:", r.stdout)
        self.assertNotIn("not checked", r.stdout)

    def test_a_suite_checked_in_part_says_which_part(self):
        r = self.run_("--keep-going", "--main", "none", "test_partly")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("[PASS] tests/test_partly.py", r.stdout)
        self.assertIn("SUMMARY: 1 passed (1 of them in part), 0 failed, 1 not checked here (needs: board_copy)", r.stdout)
        self.assertIn("  PARTLY tests/test_partly.py: test_real needs board_copy", r.stdout)
        memo = json.loads((self.d / ".kit" / "run" / "tests.json").read_text())
        self.assertEqual(memo["tests/test_partly.py"]["partly"], ["board_copy"])
        self.assertNotIn("test_partly", self.run_("--list").stdout, "unchanged and still unmet here: not run again")
        (self.d / ".kit" / "board_data").mkdir(parents=True)
        (self.d / ".kit" / "board_data" / "board.db").write_text("")
        self.assertIn("its needs (board_copy) are met here now", self.run_("--list").stdout)
        r = self.run_("--keep-going", "--main", "none", "test_partly")
        self.assertIn("SUMMARY: 1 passed, 0 failed", r.stdout)
        memo = json.loads((self.d / ".kit" / "run" / "tests.json").read_text())
        self.assertNotIn("partly", memo["tests/test_partly.py"])
        self.assertNotIn("test_partly", self.run_("--list").stdout)

    def test_an_unknown_need_fails_the_suite(self):
        self.write("tests/test_typo.py", "import unittest\nNEEDS = ('board_cpy',)\n\n\nclass T(unittest.TestCase):\n"
                                        "    def test(self):\n        pass\n")
        r = self.run_("--keep-going", "--main", "none", "test_typo")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("unknown need board_cpy", r.stdout)

    def test_as_a_platform_lists_what_it_would_leave_not_checked(self):
        web = self.run_("--list", "--as", "web").stdout
        cli = self.run_("--list", "--as", "cli").stdout
        self.assertIn("tests/test_needs.py", web)
        self.assertNotIn("tests/test_needs.py", cli)
        self.assertIn("board_copy", web)


class RealSuites(unittest.TestCase):
    def run_(self, *a):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "KIT_PLATFORM")}
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "run_all_tests.py"), *a], capture_output=True,
                              text=True, env=env, timeout=180, cwd=str(ROOT))

    def test_lg3_on_web_is_not_checked_and_on_cli_it_is(self):
        web = self.run_("--list", "--as", "web").stdout
        cli = self.run_("--list", "--as", "cli").stdout
        self.assertRegex(web, r"tests/test_lg3_done_iterations\.py.*board_copy")
        self.assertNotRegex(cli, r"tests/test_lg3_done_iterations\.py")

    def test_lg3_here_skips_its_real_board_case_instead_of_failing(self):
        r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_lg3_done_iterations.I6RealBoard", "-v"],
                           capture_output=True, text=True, cwd=str(ROOT), timeout=180)
        if (ROOT / ".kit" / "board_data" / "board.db").is_file():
            self.assertEqual(r.returncode, 0, r.stderr)
        else:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("skipped 'not checked here: needs board_copy'", r.stderr)


from test_landing import Repo  # noqa: E402


class LandBranch(Repo):
    FAKE = ("printf '[NOT CHECKED] tests/test_x.py: needs board_copy\\n====\\nSUMMARY: 0 passed, 0 failed, 1 not checked "
            "here (needs: board_copy), 0 unchanged since they passed (0 s)\\n  NOT CHECKED tests/test_x.py: needs board_copy\\n'")

    def setUp(self):
        self.conf = dict(Repo.conf, land_suites=self.FAKE)
        super().setUp()

    def branch(self, name, f, text):
        self.g("checkout", "-q", "-b", name)
        self.put(f, text)
        self.g("push", "-q", "origin", name)
        self.g("checkout", "-q", "main")

    def test_land_branch_writes_what_was_not_checked_and_asks_for_a_verdict(self):
        self.branch("fix/x", "docs/x.md", "x\n")
        before = self.remote()
        r = self.run_("landing.py", "land", "--branch", "fix/x")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not checked here", r.stdout)
        self.assertIn("--verified-by", r.stdout)
        self.assertEqual(self.remote(), before)
        r = self.run_("landing.py", "land", "--branch", "fix/x", "--verified-by", "https://example.invalid/v")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        msg = self.g("log", "-1", "--format=%B", "origin/main").stdout
        self.assertIn("Not checked here: tests/test_x.py (needs board_copy)", msg)
        self.assertIn("verified by: https://example.invalid/v", msg)


if __name__ == "__main__":
    unittest.main()
