"""The runner's shared pass register (the orchestrator's item on K1, 2026-12-10): a pass any worktree of this clone
records, keyed by the hashes of the files its trace read, counts in every other worktree whose files match.

Run via: python3 -m unittest tests.test_runner_register -v
"""
import importlib.util
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SharedPasses(unittest.TestCase):
    """The orchestrator's item (2026-12-10): a fresh worktree picked 136 suites, borrowing only what main's suites read.
    A pass goes into one register in the clone's git common dir, keyed by the hashes of the files its trace read; every
    worktree reads it back."""

    def setUp(self):
        import tempfile
        from unittest import mock
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.R = _load("rat_reg", "scripts/run_all_tests.py")
        self.reg = os.path.join(self.d, "kit-tests.json")
        p = mock.patch.object(self.R, "register_path", lambda root=None: self.reg)
        p.start()
        self.addCleanup(p.stop)
        self.tree = os.path.join(self.d, "tree")
        os.makedirs(self.tree)
        with open(os.path.join(self.tree, "a.py"), "w") as fh:
            fh.write("x = 1\n")
        self.deps = {"files": ["a.py"], "lists": []}

    def test_I6_a_pass_in_one_worktree_counts_in_another_on_the_same_files(self):
        st = self.R.stamps(self.deps, self.R.Files(self.tree))
        self.R.register_pass("tests/test_a.py", self.deps, st)
        self.R._REG.clear()
        self.assertTrue(self.R.register_hit("tests/test_a.py", self.R.Files(self.tree)))
        self.assertEqual(self.R.why({}, "tests/test_a.py", self.R.Files(self.tree)), "")       # no record here at all
        self.assertEqual(self.R.why({"tests/test_a.py": {"failed": True}}, "tests/test_a.py", self.R.Files(self.tree)),
                         "failed last time")                                                     # a failure here still runs

    def test_I6_land_since_reads_the_shared_trace_when_its_tree_has_none(self):
        # 2026-12-11: land's /tmp tree has no record, so --since called every suite "never passed here" (43 for a
        # one-function fix); the store's trace decides instead
        st = self.R.stamps(self.deps, self.R.Files(self.tree))
        self.R.register_pass("tests/test_a.py", self.deps, st)
        self.R._REG.clear()
        self.assertEqual(self.R.why_since({}, "tests/test_a.py", {"b.py"}), "")
        self.assertNotEqual(self.R.why_since({}, "tests/test_a.py", {"a.py"}), "")
        self.assertEqual(self.R.why_since({}, "tests/test_none.py", {"a.py"}), "never passed here")

    def test_stress_I6_changed_contents_and_another_suite_do_not_count(self):
        st = self.R.stamps(self.deps, self.R.Files(self.tree))
        for i in range(6):                                       # older passes roll off, the newest stays
            self.R.register_pass("tests/test_a.py", self.deps, dict(st, extra=str(i)) if i < 5 else st)
        self.R._REG.clear()
        self.assertLessEqual(len(self.R.register_read()["tests/test_a.py"]), self.R.REGISTER_KEEP)
        self.assertFalse(self.R.register_hit("tests/test_b.py", self.R.Files(self.tree)))
        with open(os.path.join(self.tree, "a.py"), "w") as fh:
            fh.write("x = 2\n")
        self.assertFalse(self.R.register_hit("tests/test_a.py", self.R.Files(self.tree)))

    def test_I6_cross_entry_two_worktrees_name_one_register(self):
        self.R2 = _load("rat_reg2", "scripts/run_all_tests.py")
        repo = os.path.join(self.d, "repo")
        git = lambda *a, cwd=repo: subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True)  # noqa: E731
        os.makedirs(repo)
        git("init", "-q")
        git("-c", "user.email=k@x", "-c", "user.name=k", "commit", "-q", "--allow-empty", "-m", "x")
        git("worktree", "add", "-q", os.path.join(self.d, "wt"))
        a, b = self.R2.register_path(repo), self.R2.register_path(os.path.join(self.d, "wt"))
        self.assertEqual(a, b)
        self.assertTrue(a.endswith(os.path.join(".kit", "run", "find.sqlite")))     # CT1: the find index's store


if __name__ == "__main__":
    unittest.main()
