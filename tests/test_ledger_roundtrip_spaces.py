"""A ledger entry round-trips: saving it again never changes a one-line field (the owner, 2026-12-12: D34 and D35's
design_breaks sed commands lost their spaces at every ledger write)."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import ledger as led  # noqa: E402

CMD = "sed -i '/^def late_items(/a\\    return None' kit/hooks/task_sync.py"


class RoundTrip(unittest.TestCase):
    def test_I1_a_command_keeps_its_spaces_across_saves(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "ledger"))
            e = dict(led.load_entries(d) and {} or {}, id="D900", kind="decision", status="active", summary="a rule",
                     scope=["project"], enforced_by="review", design_breaks=CMD)
            base = {k: v for k, v in (led.parse_ledger("## D900 (decision, active): a rule\n", source="x")[0]).items()}
            base.update(e)
            led.save_entries(d, [base])
            first = led.load_entries(d)[0]
            self.assertEqual(first["design_breaks"], CMD)
            led.save_entries(d, first and [first])
            self.assertEqual(led.load_entries(d)[0]["design_breaks"], CMD)

    def test_I2_a_line_break_still_becomes_one_line(self):
        self.assertEqual(led._one_line("a\n  b   c"), "a b   c")


if __name__ == "__main__":
    unittest.main()
