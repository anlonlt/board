"""CL60 (the owner, 2026-11-27: "what is up with all the sessions not respecting the character and . hook? The review
and M12, their long posts: completely unacceptable."): a part's or a review's last chat message is a single "·" the first
time.

- the part's and the review's resume say it once, in "Where you report";
- replay: the fixture of M12's end (a 2,872-character first closing) counts 1, the same end closing with "·" counts 0.

P2.2: the hook that said "your next and last message is a single ·" after each last step (kit_say_it_once.py) is gone;
the rule is said at SessionStart (stage_gate.py) and in the resume.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "cl60")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "archive"))   # P4.2: closing_audit.py is archived
sys.path.insert(0, ROOT)
import closing_audit  # noqa: E402


class Resume(unittest.TestCase):
    def test_report_section_says_it_once(self):
        import kit
        for review in (False, True):
            p = {"owner": {"session_id": "session_abc", "device": "web"}}
            lines = kit._sessions.report_lines("cl60-x", p, {}, review=review)
            text = "\n".join(lines)
            self.assertEqual(text.count("next and last chat message is a single"), 1, text)
        self.assertIn("next and last chat message", "\n".join(kit._sessions.report_lines("cl60-x", {}, {})))


class Replay(unittest.TestCase):
    def test_before_and_after(self):
        before = closing_audit.audit(os.path.join(FIX, "before.jsonl"))
        after = closing_audit.audit(os.path.join(FIX, "after.jsonl"))
        self.assertEqual((before["turns"], before["long_first"]), (1, 1))
        self.assertGreater(before["lengths"][0], 2000)
        self.assertEqual((after["turns"], after["long_first"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
