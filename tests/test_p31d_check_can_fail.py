"""P3.1d (audit 2, #5; owner, 2026-12-08): `done` proves a step's check can fail again, inside check 5 (no new check).

After the scoped suites pass, the post's `check` runs on the step's own branch in a throwaway copy, then its `breaks`
is applied and the check must fail (CL9's prove_check, which P3.1a stopped calling). The tests the check printed are
read, and one that passes but proves nothing is refused (CL87's detector, restored in kitcore/hollow.py). Ledger F24
("each proved by a named test that can fail") is enforced here again.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_done_checks as T  # noqa: E402
from test_done_checks import D, git  # noqa: E402

REAL = "import unittest\nimport calc\n\nclass Fix(unittest.TestCase):\n    def test_fix(self):\n        self.assertEqual(calc.v(), 'fixed')\n"
HOLLOW = "import unittest\n\nclass Fix(unittest.TestCase):\n    def test_fix(self):\n        self.assertTrue(True)\n"
CHECK = "python3 -m unittest -v test_fix"
BREAKS = "sed -i s/fixed/broken/ fix.txt"


class CheckCanFail(T.Stubbed):
    def branch_test(self, body):
        git(self.root, "checkout", "-q", "cl99")
        open(os.path.join(self.root, "test_fix.py"), "w").write(body)
        open(os.path.join(self.root, "calc.py"), "w").write("def v():\n    return open('fix.txt').read()\n")
        git(self.root, "add", "test_fix.py", "calc.py")
        git(self.root, "commit", "-qm", "its test")
        git(self.root, "update-ref", "refs/remotes/origin/cl99", "cl99")
        git(self.root, "checkout", "-q", "main")

    def fixes(self):
        rc, txt = self.done()
        return rc, [l for l in txt.splitlines() if l.startswith("  fix: ")], txt

    def test_a_check_that_fails_after_breaks_passes(self):
        self.branch_test(REAL)
        self.post.update(check=CHECK, breaks=BREAKS)
        rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.assertIn("it can fail", txt)

    def test_a_check_that_still_passes_after_breaks_is_refused(self):
        self.branch_test(REAL)
        self.post.update(check=CHECK, breaks="echo nothing > other.txt")
        rc, fx, txt = self.fixes()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("still passes after breaks" in l for l in fx), txt)

    def test_a_check_with_no_breaks_is_refused(self):
        self.branch_test(REAL)
        self.post.update(check=CHECK)
        rc, fx, txt = self.fixes()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any(l.startswith("  fix: breaks: missing") for l in fx), txt)

    def test_a_check_that_fails_before_breaks_is_refused(self):
        self.branch_test(REAL.replace("'fixed'", "'other'"))
        self.post.update(check=CHECK, breaks=BREAKS)
        rc, fx, txt = self.fixes()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("fails before breaks" in l for l in fx), txt)

    def test_CL87_a_test_that_proves_nothing_is_refused(self):
        self.branch_test(HOLLOW)
        self.post.update(check=CHECK, breaks=BREAKS)
        rc, fx, txt = self.fixes()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("proves nothing" in l and "test_fix" in l for l in fx), txt)

    def test_a_manual_check_and_no_check_are_notes(self):
        self.post.update(check="manual: open the page and see the bar", breaks="manual: remove the bar")
        rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.assertIn("check is manual", txt)
        self.post = dict(T.GOOD)
        rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.assertIn("no check on the post", txt)

    def suites_on(self):
        """D13: done runs suites only with kit.done_runs_suites; these tests are about that run, so it is on."""
        cfg = T.kit._posts._kit_config
        return unittest.mock.patch.object(T.kit._posts, "_kit_config", lambda *a, **k: dict(
            cfg(*a, **k) or {}, kit=dict((cfg(*a, **k) or {}).get("kit") or {}, done_runs_suites=True)))

    def test_it_runs_only_once_the_suites_pass(self):
        self.branch_test(REAL)
        self.post.update(check=CHECK, breaks="echo nothing > other.txt")
        with self.suites_on(), unittest.mock.patch.object(D, "suites_green", lambda p, pid, root, timeout=None, out=None: "suites: red on x: fix them"):
            rc, fx, txt = self.fixes()
        self.assertEqual([l[:15] for l in fx], ["  fix: suites: "], txt)

    # P3.9e (the owner, 2026-12-09: "If they test the same thing, they should be cut"): the suites run just before
    # ran the check's own file green, on the same branch: the check is not run again before breaks.
    def suites(self, text):
        def green(p, pid, root, timeout=None, out=None):
            if out is not None:
                out.append(text)
            return ""
        return unittest.mock.patch.object(D, "suites_green", green)

    def test_P39e_a_check_its_suites_just_ran_green_is_not_run_again(self):
        self.branch_test(REAL.replace("'fixed'", "'other'"))       # run on its own, it would fail before breaks
        self.post.update(check=CHECK, breaks=BREAKS)
        with self.suites_on(), self.suites("[PASS] test_fix.py (1 tests, 0.1 s)\ntest_fix (test_fix.Fix.test_fix) ... ok\n"):
            rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.assertIn("not run again before breaks", txt)
        self.assertNotIn("fails before breaks", txt)

    def test_P39e_a_hollow_test_is_still_found_in_the_suites_lines(self):
        self.branch_test(HOLLOW)
        self.post.update(check=CHECK, breaks=BREAKS)
        with self.suites("[PASS] test_fix.py (1 tests, 0.1 s)\ntest_fix (test_fix.Fix.test_fix) ... ok\n"):
            rc, fx, txt = self.fixes()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("proves nothing" in l and "test_fix" in l for l in fx), txt)

    def test_P39e_a_check_the_suites_did_not_run_still_runs(self):
        self.branch_test(REAL.replace("'fixed'", "'other'"))
        self.post.update(check=CHECK, breaks=BREAKS)
        with self.suites("[PASS] tests/test_other.py (3 tests, 0.1 s)\n"):
            rc, fx, txt = self.fixes()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("fails before breaks" in l for l in fx), txt)


if __name__ == "__main__":
    unittest.main()
