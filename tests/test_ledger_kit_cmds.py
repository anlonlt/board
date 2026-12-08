"""The ledger's reference index finds kit.py's commands after P3.4 split kit.py into kitcore pieces."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import ledger  # noqa: E402


class TestLedgerKitCmds(unittest.TestCase):
    def test_commands_found_in_the_pieces(self):
        cmds = ledger.ref_index(ROOT)["cmds"]
        for c in ("resume", "start", "land", "done", "ledger"):
            self.assertIn(c, cmds)


if __name__ == "__main__":
    unittest.main()
