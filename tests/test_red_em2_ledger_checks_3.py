#!/usr/bin/env python3
"""RED-EM2-LEDGER-CHECKS-3: the owner's rules R16 and R17 each get a check, so main's ledger test is green again.

R16 (the owner, 2026-12-04): "So why are you skipping over the broken loop guard instead of fixing it ? Isn't it supposed
to be a rule ?" -> the guard refuses a hand-written `loop` on a post (the incident: a raw ArtifactData update of LG1's
loop decision instead of `kit.py loop --decide`).
R17 (the owner, 2026-12-04): "Why the fuck are you asking be the question??? Are you not on fucking auto mode ????" ->
under full_auto the stop hook refuses a closing message that asks him to choose what the session decides itself.

Tests are named for the intent cases on the post `red-em2-ledg-red-on-main-tests-test-em2-ledger-checks-3`.

    python3 -m unittest tests.test_red_em2_ledger_checks_3 -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import guard  # noqa: E402
import guard_rules as say  # noqa: E402  (P2.2: the Stop rules of kit_say_it_once, now save_on_stop's)
import ledger as led  # noqa: E402

MEM = os.path.join(ROOT, ".board", "memory")
PRE = "repos/board/"
PID = "lg1-any-loop-is-caught-measured-on-the-real"
DECISION = {"loop": {"kind": "trunk chase", "decision": "continue", "note": "false positive"}}
FULL = {"kit": {"autonomy": {"level": "full_auto", "auto_defaults": True, "carry_on": True}}}
BAL = {"kit": {"autonomy": {"level": "balanced"}}}
GATED = {"kit": {"autonomy": {"level": "gated"}}}
INCIDENT = ("Two ways forward: relaunch CL89 with the guard narrowed, or narrow the guard myself first. "
            "Should I relaunch CL89 or narrow the guard?")


def tmp_root(test):
    d = tempfile.mkdtemp(prefix="red-em2-3-")
    test.addCleanup(shutil.rmtree, d, True)
    os.makedirs(os.path.join(d, ".kit", "run", "artifact", "out", "posts"))
    return d


# NR1: what the question touches decides, read on the board: CL89 is this orchestrator's step, K2 another's
POSTS = {"cl89": {"id": "cl89-x", "part": "CL89", "orchestrator": "o1", "launched_at": "2026-12-04T10:00:00Z"},
         "k2": {"id": "k2-x", "part": "K2", "orchestrator": "o2", "launched_at": "2026-12-10T10:00:00Z"}}


def verdict(text, cfg, human=True):
    with mock.patch.object(say, "config", return_value=cfg), mock.patch.object(say, "board_posts", return_value=POSTS), \
            mock.patch.dict(os.environ, {"KIT_ROLE": "orchestrator"}):
        return say.closing_reason(text, {"session_id": "o1"})


class I1HandLoop(unittest.TestCase):
    """I1: a hand-written loop decision is refused for every session, whatever the write op."""

    def test_I1_raw_update_of_a_loop_decision_is_refused(self):
        root = tmp_root(self)
        why = guard.board_verdict({"action": "update", "collection": PRE + "posts", "doc_id": PID, "data": DECISION}, root)
        self.assertIsNotNone(why)
        self.assertIn("kit.py loop", why)
        self.assertIn("R16", why)

    def test_stress_I1_every_write_shape_is_refused(self):
        root = tmp_root(self)
        hand = os.path.join(root, "my-decision.json")             # a file the kit did not write
        with open(hand, "w", encoding="utf-8") as fh:
            json.dump(dict(DECISION, title="x"), fh)
        shapes = [
            {"action": "set", "collection": "posts", "doc_id": PID, "data": dict(DECISION, title="t")},
            {"action": "update", "collection": PRE + "posts", "doc_id": PID, "file_path": hand},
            {"action": "str_replace", "collection": PRE + "posts", "doc_id": PID, "field": "loop", "old_str": "pending",
             "new_str": "continue"},
            {"action": "batch", "writes": [
                {"op": "update", "collection": PRE + "comments", "doc_id": "c1", "data": {"text": "ok"}},
                {"op": "update", "collection": PRE + "posts", "doc_id": PID, "data": DECISION}]},
        ]
        for ti in shapes:
            self.assertIsNotNone(guard.board_verdict(ti, root), ti)
        # a subagent is held to it too (the subagent path of main())
        self.assertIsNotNone(guard.hand_loop(shapes[0], root))


class I4KitWritesPass(unittest.TestCase):
    """I4 [outside]: the kit's own write of the post (a file under .kit/run/artifact/out) and writes without `loop` pass;
    under balanced or gated a question in chat is still his session's to ask; a question asking nothing of him passes."""

    def test_I4_kit_written_post_file_with_a_loop_passes(self):
        root = tmp_root(self)
        fp = os.path.join(root, ".kit", "run", "artifact", "out", "posts", PID + ".json")
        with open(fp, "w", encoding="utf-8") as fh:
            json.dump(dict(DECISION, title="t"), fh)
        with mock.patch.object(guard, "kit_roots", return_value=[root]):
            self.assertIsNone(guard.board_verdict({"action": "update", "collection": PRE + "posts", "doc_id": PID,
                                                   "file_path": fp}, root))
        self.assertIsNone(guard.board_verdict({"action": "update", "collection": PRE + "posts", "doc_id": PID,
                                               "data": {"body": "the loop is explained here"}}, root))
        self.assertIsNone(guard.board_verdict({"action": "update", "collection": PRE + "posts", "doc_id": "_dashboard",
                                               "data": {"loop": {}}}, root))

    def test_I4_balanced_and_gated_still_ask(self):
        self.assertIsNone(verdict(INCIDENT, BAL))
        self.assertIsNone(verdict(INCIDENT, GATED))

    def test_stress_I4_questions_that_ask_nothing_of_him_pass_under_full_auto(self):
        for t in ("Why did it loop? Because main's own merges were counted.",
                  "Fixed. What was wrong? The guard counted the trunk's merges.",
                  "Why should I trust a guard that counts main's merges? It no longer does: fixed in kit.py.",
                  "Done: the guard is narrowed and CL89 is relaunched.",
                  "·"):
            self.assertIsNone(verdict(t, FULL), t)


class I2ChatChoice(unittest.TestCase):
    """I2: under full_auto a closing message that asks him to choose is refused, his own chat too."""

    def test_I2_the_incident_is_refused_under_full_auto(self):
        why = verdict(INCIDENT, FULL)
        self.assertEqual(why, say.ASK_CHOICE_REASON)
        self.assertIn("kit.py ask --needs", why)

    def test_stress_I2_other_shapes_and_french_are_refused(self):
        # NR1: any wording, any language: a question that names a step of its own is refused
        for t in ("I found two fixes for CL89. Which one do you want?",
                  "Want me to relaunch CL89 now?",
                  "CL89: A or B?",
                  "Pick A or B for CL89?",
                  "Relaunch or narrow CL89, your call?",
                  "Je relance CL89 ou je corrige la garde ?",
                  "Dois-je relancer CL89 ?"):
            self.assertEqual(verdict(t, FULL), say.ASK_CHOICE_REASON, t)
            self.assertEqual(verdict(t, FULL, human=False), say.ASK_CHOICE_REASON, t)

    def test_stress_I2_a_choice_on_what_is_not_its_own_is_his(self):
        # NR1 (2026-12-10): it asked whether to stop sessions it had not started, and was told to do it
        for t in ("Should I stop K2? I did not start it.", "Should I relaunch a step?", "Which one do you want?"):
            self.assertIsNone(verdict(t, FULL), t)

    def test_stress_I2_full_auto_read_from_each_config_spelling(self):
        for cfg in ({"kit": {"autonomy": {"carry_on": True}}}, {"kit": {"autonomy": {"auto_defaults": True}}},
                    {"kit": {"autonomy": {"level": "full_auto"}}}):
            self.assertEqual(verdict(INCIDENT, cfg), say.ASK_CHOICE_REASON, cfg)


class I5QuestionPost(unittest.TestCase):
    """I5: the one legal way to ask under full_auto, a question post naming what only he can give, still passes."""

    def test_I5_question_post_with_needs_passes_under_full_auto(self):
        sys.path.insert(0, os.path.join(ROOT, "kit", "board"))
        import post_gate as g
        q = {"column": "question", "title": "Which voice?", "default_option": "A", "options": ["A", "B"]}
        self.assertIsNone(g.check_post("q-voice", dict(q, needs="taste"), None, FULL)[2])
        self.assertIsNotNone(g.check_post("q-voice", q, None, FULL)[2])

    def test_stress_I5_the_chat_refusal_leads_to_the_question_post_way(self):
        """A refused chat question must name the one legal way, and that way must pass the post gate for each need."""
        sys.path.insert(0, os.path.join(ROOT, "kit", "board"))
        import post_gate as g
        why = verdict("Which voice do you prefer for CL89, A or B?", FULL)     # NR1: a choice on its own step
        self.assertIn("kit.py ask --needs", why)
        q = {"column": "question", "title": "Which voice?", "default_option": "A", "options": ["A", "B"]}
        for n in g.NEEDS:
            self.assertIsNone(g.check_post("q-voice", dict(q, needs=n), None, FULL)[2], n)


class I3LedgerNamesIt(unittest.TestCase):
    """I3: R16 and R17 each name a check that exists, on the real ledger."""

    def entry(self, eid):
        return [e for e in led.load_entries(MEM) if e["id"] == eid][0]

    def test_I3_r16_and_r17_name_live_checks(self):
        for eid in ("R16", "R17"):
            e = self.entry(eid)
            self.assertIn(e["status"], led.LIVE)
            r = led.check_entry(ROOT, e, run=False)
            self.assertTrue(r["checks"], eid)
            self.assertNotIn("no longer", r["why"], (eid, r["why"]))
            self.assertIn("test_red_em2_ledger_checks_3", " ".join(r["checks"]), eid)

    def test_stress_I3_the_named_tests_exist_here(self):
        for eid, cls in (("R16", "I1HandLoop"), ("R17", "I2ChatChoice")):
            self.assertIn("::" + cls, led.entry_check_value(self.entry(eid)), eid)
            self.assertTrue(hasattr(sys.modules[__name__], cls), cls)


class I6Goal(unittest.TestCase):
    """I6 [goal]: the red suite passes on this repo's real ledger."""

    def test_I6_em2_ledger_checks_I1_and_I8_pass_on_the_real_ledger(self):
        """The red suite's two failing cases, read in this process on this repo's real ledger: every live entry names a
        check that exists (I1), and no rule of his said once is without one (I8)."""
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import kit
        entries = led.load_entries(MEM)
        live = [e for e in entries if e["status"] in led.LIVE]
        self.assertTrue(any(e["id"] == "R16" for e in live) and any(e["id"] == "R17" for e in live))
        for e in live:
            if e["id"] == "F36":                                 # honestly unchecked (test_em2_ledger_checks.UNCHECKABLE)
                continue
            r = led.check_entry(ROOT, e, run=False)
            self.assertTrue(r["checks"], "%s names no check" % e["id"])
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=MEM):
            first, then = kit._resume_delta.alarm_lines()
        self.assertEqual([l for l in first + then if "no check" in l or "nothing enforces" in l], [], first + then)

    def test_stress_I6_resume_alarms_name_neither_r16_nor_r17(self):
        """The orchestrator's resume, read on the real ledger: no line says R16 or R17 has no check."""
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import kit
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=MEM):
            first, then = kit._resume_delta.alarm_lines()
        self.assertEqual([l for l in first + then if "(R16)" in l or "(R17)" in l], [], first + then)


if __name__ == "__main__":
    unittest.main()
