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


if __name__ == "__main__":
    unittest.main()
