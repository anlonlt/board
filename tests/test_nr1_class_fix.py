"""NR1's class (the owner, 2026-12-10: "nothing should rely on regex to enforce stuff"), the sites S1j missed:
observe_rules' RULE_SHAPED (told sessions "The owner states a rule" on agents' reports), guard_rules' ASK_PUSH_RE and
post_gate's STEP_STATE, each replaced by a structural signal; and the router's new first question for the owner's
design of a job (2026-12-11: "You've put in rule ledger what belongs in post context").

Run via: python3 -m unittest tests.test_nr1_class_fix -v
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "kit", "board"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import guard_rules  # noqa: E402
import observe_rules  # noqa: E402
import post_gate  # noqa: E402
from kitcore import memory_router  # noqa: E402
import test_asks_push_cases as cases  # noqa: E402


class RuleHintByItsWrapper(unittest.TestCase):
    """The UserPromptSubmit hook, as Claude Code calls it: the context it adds, or none."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="nr1-hint-")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def said(self, prompt, role=""):
        data = {"hook_event_name": "UserPromptSubmit", "prompt": prompt, "session_id": "nr1", "cwd": self.d}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"KIT_ROLE": role, "KIT_SIGNAL_DIR": self.d}), \
                mock.patch("sys.stdin", io.StringIO(json.dumps(data))), redirect_stdout(out):
            observe_rules.signal_main()
        got = out.getvalue().strip()
        return json.loads(got)["hookSpecificOutput"]["additionalContext"] if got else ""

    def test_an_agent_message_gets_no_rule_hint(self):
        for p in ('<agent-message from="a1">Done. Sessions must never push to main; the owner should always land.</agent-message>',
                  "Another Claude session sent a message (session_01x): you should always run the suites first."):
            self.assertEqual(self.said(p), "", p)

    def test_an_owner_prompt_gets_the_structural_reminder(self):
        hint = self.said("Make the board's header blue and put the search on the left")      # no rule word in it
        self.assertIn("kit.py where", hint)
        self.assertNotIn("ledger decide", hint)
        self.assertNotIn("The owner states a rule", hint)
        self.assertEqual(self.said("Sessions should never push to main"), hint, "the words change nothing")
        self.assertEqual(self.said("Sessions should never push to main", role="part"), "", "a background session's prompt")


class AsksPushByGit(unittest.TestCase):
    """A message between sessions (send_main): a question with commits unpushed is refused; pushed, it goes."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="nr1-send-")
        self.p = cases.repo(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def send(self, msg):
        data = {"tool_name": "SendMessage", "tool_input": {"message": msg}, "cwd": self.p}
        out = io.StringIO()
        with redirect_stdout(out):
            guard_rules.send_main(data, False)
        return json.loads(out.getvalue())["decision"]

    def test_a_question_with_the_work_unpushed_is_refused_whatever_it_asks(self):
        self.assertEqual(self.send("Should I start CL90 next?"), "deny")
        self.assertEqual(self.send("Done. Check post cl90."), "allow")
        cases.git(self.p, "push", "-q", "origin", "work")
        self.assertEqual(self.send("Want me to push this?"), "allow")


class StepStateByItsNames(unittest.TestCase):
    """post_gate: an agent's comment under _orchestrator naming two steps on the board is a hand-over line (CL62)."""

    parts = staticmethod(lambda: {"M1", "M2", "M3"})

    def why(self, text, parts=None):
        return post_gate.check_comment("c", {"post_id": "_orchestrator", "from": "orchestrator", "text": text},
                                       parts=parts or self.parts)

    def test_two_steps_named_are_refused_whatever_the_verb(self):
        self.assertIn("hand-over line", self.why("M2 and M3 wait on M1") or "")
        self.assertIn("hand-over line", self.why("M2 then M3, once M1 is in") or "")      # no "wait" word in it

    def test_stress_ids_that_are_no_steps_and_one_step_pass(self):
        self.assertIsNone(self.why("Per R6 and NR1 I pushed it."))                         # ledger ids, not steps
        self.assertIsNone(self.why("M2 is waiting on the review."))                        # one step: its own news
        self.assertIsNone(self.why('He said "M2 waits on M1".'))                           # quoted words


class OwnerTurnByStructure(unittest.TestCase):
    """CORRECTION/THANKS gone: a row is his typed turn after a message of the session, whatever its words."""

    def test_a_turn_after_a_message_is_a_row_and_the_words_decide_nothing(self):
        d = tempfile.mkdtemp(prefix="nr1-turn-")
        self.addCleanup(shutil.rmtree, d, True)
        tp = os.path.join(d, "t.jsonl")
        with open(tp, "w") as fh:
            fh.write('{"type": "user", "message": {"content": "go"}}\n')
        self.assertFalse(observe_rules.owner_turn("Why did you push it?", {"transcript_path": tp}), "no message yet")
        with open(tp, "a") as fh:
            fh.write('{"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}}\n')
        for p in ("Why did you push it?", "thanks", "Make the header blue"):
            self.assertTrue(observe_rules.owner_turn(p, {"transcript_path": tp}), p)
        self.assertFalse(observe_rules.owner_turn('<agent-message from="a">Why did you push it?</agent-message>',
                                                  {"transcript_path": tp}))
        self.assertFalse(hasattr(observe_rules, "CORRECTION") or hasattr(observe_rules, "THANKS"))


class RouterAsksForAJobsContext(unittest.TestCase):
    def test_a_job_design_goes_to_its_post_and_a_rule_with_a_check_to_the_ledger(self):
        w = lambda s: (memory_router.where(s) or ("none",))[0]  # noqa: E731
        self.assertEqual(w("the owner's design for the board page: what to build and how the header looks"), "context")
        self.assertEqual(w("a rule for every session, with a check that enforces it"), "rule")
        ids = [r[0] for r in memory_router.ROUTES]
        self.assertLess(ids.index("context"), ids.index("rule"), "asked before the ledger's question")
        self.assertIn("Context from the owner (chat, <date>), for this job's intent, not a rule",
                      dict((r[0], r[3]) for r in memory_router.ROUTES)["context"])


if __name__ == "__main__":
    unittest.main()
