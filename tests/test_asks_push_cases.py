"""CR-train-green-main-4: the push-question refusal catches push questions (English and French) and never an ordinary
question (it runs in the owner's own chat too). The review's 11 cases. Break: restore the old ASK_PUSH_RE and
test_cases fails (5 of 11 wrong)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "hooks"))
import kit_say_it_once as k  # noqa: E402

CASES = [
    (True, "Want me to push this?"),
    (True, "Should I push the branch to origin?"),
    (True, "Je pousse sur main ?"),
    (True, "Tu veux que je fasse le push ?"),
    (True, "Ready for me to push?"),
    (True, "Push it?"),
    (False, "Any thoughts on the merge strategy?"),
    (False, "What did the review say on the commit message?"),
    (False, "Can I see the landing page?"),
    (False, "Do you want me to explain how land works?"),
    (False, "I pushed it. Next: should we add a test?"),
]


class AsksPush(unittest.TestCase):
    def test_cases(self):
        wrong = [(w, t) for w, t in CASES if k.asks_push(t) != w]
        self.assertEqual(wrong, [])


if __name__ == "__main__":
    unittest.main()
