"""P3.1h (audit 2 round 2, R2): `land` re-proves a step's own check after the merge.

Before P3.1a, `land` reran the post's own `check` on the merged tree when the trunk had moved, and refused "its check
passes on <branch> and fails merged with <trunk>"; P3.1a dropped it with no reason. A step whose check is not a suite
(real data, a script) could land broken by the merge. The rerun is back inside land's "test the merged result" step
(kitcore/landing.py `land`, after `suites_gate`), no new check: a check that fails on the branch alone too cannot run
in a bare checkout and holds nothing (said); a `manual:` check is not rerun.

Real repositories, a real board (tests/test_landing.py's fixture). Run via: python3 -m unittest tests.test_p31h_land_rerun -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_landing import Board  # noqa: E402

BROKEN = "def add(a, b):\n    return a - b\n"


class MergedRerun(Board):
    def trunk_moves(self, f, text):
        o = self.clone("other")
        self.put(f, text, d=o)
        self.g("push", "-q", "origin", "main", d=o)

    def test_I1_a_check_green_alone_and_red_merged_is_refused_and_nothing_is_pushed(self):
        self.complete("continue")
        self.trunk_moves("calc.py", BROKEN)          # the trunk breaks what the step's check proves; no suite covers it
        before = self.remote()
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("its check passes on s1 and fails merged with main", r.stdout)
        self.assertEqual(self.remote(), before, "nothing pushed")
        self.assertFalse(self.get().get("landed"))
        self.assertFalse(self.has("new.txt"))

    def test_I2_a_check_green_merged_lands(self):
        self.complete("continue")
        self.trunk_moves("other.txt", "o\n")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.has("new.txt") and self.has("other.txt"))

    def test_I3_a_check_that_fails_on_its_branch_alone_too_holds_nothing_and_is_said(self):
        self.complete("continue")
        self.patch(check="python3 -c \"import sys; sys.exit(3)\"")      # cannot run in a bare checkout
        self.trunk_moves("other.txt", "o\n")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("cannot run in a bare checkout", r.stdout + r.stderr)
        self.assertTrue(self.has("new.txt"))

    def test_I4_a_manual_check_is_not_rerun(self):
        self.complete("continue")
        self.patch(check="manual: the owner listens to it")
        self.trunk_moves("calc.py", BROKEN)
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bare checkout", r.stdout + r.stderr)


class SuitesRanIt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global _REAL_TREE
        from kitcore import landing
        _REAL_TREE = landing._Tree

    """P3.9e (the owner, 2026-12-09: "If they test the same thing, they should be cut"): land's suites just ran the
    check's own files green on the same merged tree: the check is not run again; anything else still is."""

    def setUp(self):
        from kitcore import landing
        self.L = landing

    def test_which_checks_are_only_a_run_of_test_files(self):
        f = self.L.check_files
        self.assertEqual(f("python3 -m unittest -v tests.test_x"), ["tests/test_x.py"])
        self.assertEqual(f("python3 -m pytest -q tests/test_x.py::C::test_a -k 'a or b'"), ["tests/test_x.py"])
        self.assertEqual(f("node --test ./t/test_page.js"), ["t/test_page.js"])
        for cmd in ("python3 scripts/measure.py", "python3 -m pytest tests/test_x.py && ./real.sh",
                    "python3 tests/test_x.py | tee log", "bash check.sh", "manual: listen", ""):
            self.assertEqual(f(cmd), [], cmd)

    def test_the_check_is_covered_only_when_every_file_passed(self):
        text = "[PASS] tests/test_x.py (3 tests, 1.0 s)\ntest_a (test_x.C.test_a) ... ok\n[FAIL] tests/test_y.py (1 tests)\n"
        self.assertIn("test_a", self.L.suites_ran("python3 -m unittest -v tests.test_x", text))
        self.assertIsNone(self.L.suites_ran("python3 -m pytest tests/test_x.py tests/test_y.py", text))
        self.assertIsNone(self.L.suites_ran("python3 tests/test_z.py", text))
        self.assertIsNone(self.L.suites_ran("python3 tools/check.py", text))

    def test_merged_check_skips_a_check_its_suites_ran_and_runs_one_they_did_not(self):
        calls = []
        real = self.L._check
        self.L._check = lambda cmd, w, lim, **k: (calls.append(cmd), (1, "red"))[1]
        try:
            s = {"check": "python3 -m unittest tests.test_x"}
            ran = "[PASS] tests/test_x.py (3 tests, 1.0 s)\n"
            self.assertEqual(self.L.merged_check(s, "/w", "tip", "head", "p", "br", "main", ran), "")
            self.assertEqual(calls, [], "run again although its suite just passed merged")
            self.L._Tree = _NoTree
            r = self.L.merged_check({"check": "python3 tools/check.py"}, "/w", "tip", "head", "p", "br", "main", ran)
            self.assertEqual(len(calls), 2, "a check that is not one of the suites runs merged, then alone")
            self.assertEqual(r, "")                                 # red alone too: said, not held (I3)
        finally:
            self.L._check = real
            self.L._Tree = _REAL_TREE


class _NoTree:
    def __init__(self, rev, cwd=None):
        pass

    def __enter__(self):
        return "/alone"

    def __exit__(self, *a):
        return False


_REAL_TREE = None


if __name__ == "__main__":
    unittest.main()
