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


class LandReuse(unittest.TestCase):
    """D22 (the owner, 2026-12-11): a land reuses every suite that already passed on the same file contents, in any
    worktree; a log or ledger row meant to change never reruns one. Two lands' selections (--since), in two trees."""

    def setUp(self):
        import tempfile
        from unittest import mock
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.R = _load("rat_d22", "scripts/run_all_tests.py")
        reg = os.path.join(self.d, "store.sqlite")
        p = mock.patch.object(self.R, "register_path", lambda root=None: reg)
        p.start()
        self.addCleanup(p.stop)
        # what each suite's trace read: test_a a kit function, the ledger, a redo log and the redo folder's names
        self.deps = {
            "tests/test_a.py": {"files": ["tests/test_a.py", ".board/memory/ledger.md", ".board/memory/redo/k1.jsonl"],
                                "fns": {"kit/x.py": ["", "f"]}, "lists": [".board/memory/redo"]},
            "tests/test_b.py": {"files": ["tests/test_b.py"], "fns": {"kit/y.py": ["", "g"]}, "lists": []},
        }

    def tree(self, name, extra=None):
        """A land's merged tree: the same kit and tests, and the given files written over them."""
        w = os.path.join(self.d, name)
        files = {"kit/x.py": "def f():\n    return 1\n", "kit/y.py": "def g():\n    return 2\n",
                 "tests/test_a.py": "import x\n", "tests/test_b.py": "import y\n",
                 ".board/memory/ledger.md": "## D1 (decision, active): one\n", ".board/memory/redo/k1.jsonl": "{}\n"}
        files.update(extra or {})
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(w, rel)), exist_ok=True)
            with open(os.path.join(w, rel), "w") as fh:
                fh.write(text)
        return self.R.Files(w)

    def land(self, files, changed, fns=None):
        """The suites a land on this tree runs: its own --since pick, with no record in its tree (a fresh /tmp tree)."""
        self.R._REG.clear()
        return {n for n in self.deps if self.R.pick_since({}, n, files, changed, fns)}

    def passed(self, files):
        """The land ran them green: each pass goes into the shared store, as the runner writes it."""
        for n, deps in self.deps.items():
            self.R.register_pass(n, deps, self.R.stamps(deps, files, n))

    def test_I1_second_land_after_a_redo_row_and_a_ledger_line_reruns_nothing(self):
        self.passed(self.tree("w0", {"kit/x.py": "def f():\n    return 0\n"}))      # the trunk's last land
        first = self.tree("w1")
        self.assertEqual(self.land(first, ["kit/x.py"], {"kit/x.py": {"f"}}), {"tests/test_a.py"})
        self.passed(first)
        # the next land: only a redo row, a new redo log and a ledger line changed since
        second = self.tree("w2", {".board/memory/redo/k1.jsonl": "{}\n{\"row\": 2}\n", ".board/memory/redo/w2j.jsonl": "{}\n",
                                  ".board/memory/ledger.md": "## D1 (decision, active): one\n## D2 (decision, active): two\n"})
        logs = [".board/memory/redo/k1.jsonl", ".board/memory/redo/w2j.jsonl", ".board/memory/ledger.md"]
        self.assertEqual(self.land(second, logs), set())
        # a re-land of the same change (the trunk moved by those rows only): its suite passed on these contents already
        self.assertEqual(self.land(second, ["kit/x.py"] + logs, {"kit/x.py": {"f"}}), set())

    def test_I1_a_real_code_change_reruns_its_suites(self):
        self.passed(self.tree("w1"))
        third = self.tree("w3", {"kit/x.py": "def f():\n    return 3\n"})
        self.assertEqual(self.land(third, ["kit/x.py"], {"kit/x.py": {"f"}}), {"tests/test_a.py"})
        self.R._REG.clear()
        self.assertTrue(self.R.why({}, "tests/test_a.py", third))         # its own pass on other contents is not reused
        self.assertEqual(self.R.why({}, "tests/test_b.py", third), "")

    def test_stress_I1_a_suite_that_checks_the_real_ledger_still_reruns_on_it(self):
        n = "tests/test_em2_ledger_checks.py"          # TR2: its own text names the ledger (READS_RECORDS is gone)
        self.deps = {n: {"files": [n, ".board/memory/ledger.md"], "fns": {}, "lists": []}}
        self.passed(self.tree("w1", {n: "x\n"}))
        moved = self.tree("w2", {n: "x\n", ".board/memory/ledger.md": "## D2 (decision, active): two\n"})
        self.assertEqual(self.land(moved, [".board/memory/ledger.md"]), {n})


if __name__ == "__main__":
    unittest.main()
