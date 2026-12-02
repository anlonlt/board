"""BOARD-CARTE.md stays true: generated from the kit's guides, code and ledger, never edited by hand."""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CarteDuBoard(unittest.TestCase):
    def test_the_committed_carte_matches_the_code_guides_and_ledger(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "carte_du_board.py")],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_it_holds_the_three_parts_and_no_benchmark_record(self):
        t = open(os.path.join(ROOT, "BOARD-CARTE.md"), encoding="utf-8").read()
        for h in ("## 0 ·", "## 1 ·", "## 2 ·"):
            self.assertIn(h, t)
        self.assertNotIn("map_ab", t)
        self.assertNotIn("MAP2", t)


if __name__ == "__main__":
    unittest.main()
