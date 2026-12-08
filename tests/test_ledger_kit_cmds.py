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

    def test_every_command_in_kits_source_is_found(self):
        # P3.4b: a piece made a module stays kit.py's source (kit.FROM_PIECES); the ledger reads the same files
        import re
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import kit
        src = kit.source_text()
        want = set(re.findall(r"add_parser\(\s*[\"']([a-z][a-z0-9_-]*)[\"']", src))
        want |= set(re.findall(r"argv\[0\]\s*==\s*[\"']([a-z][a-z0-9_-]*)[\"']", src))
        self.assertEqual(sorted(want - ledger.ref_index(ROOT)["cmds"]), [])


if __name__ == "__main__":
    unittest.main()
