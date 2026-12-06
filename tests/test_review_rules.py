"""P1.5b review rules: one case per Appendix F review step (CL75, RV1, CL74, CL65)."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))
from kitcore import review  # noqa: E402

CFG_MILESTONE = {"project": "Board", "kit": {"review": {"auto": "milestone", "train_every": 0}}}


class ReviewRulesP15bTest(unittest.TestCase):
    def test_cl75_no_review_on_plain_step_but_yes_for_milestone_manual_or_cross_pillar(self):
        """CL75: plain step gets no review; milestone, audit manual case, or cross-pillar touch triggers review."""
        plain = {"part": "S1", "train": "t", "pillar": "store", "audit": {"queries": ["foo"], "hits": 2, "pillars": ["store"]}}
        self.assertFalse(review.needs_review(plain, cfg=CFG_MILESTONE))
        self.assertEqual(review.needs_review_reason(plain, cfg=CFG_MILESTONE), "")

        milestone = dict(plain, review_auto=True)
        self.assertTrue(review.needs_review(milestone, cfg=CFG_MILESTONE))
        self.assertEqual(review.needs_review_reason(milestone, cfg=CFG_MILESTONE), "milestone")

        manual = dict(plain, audit={"queries": ["foo"], "manual": ["check 390px phone layout"]})
        self.assertTrue(review.needs_review(manual, cfg=CFG_MILESTONE))
        self.assertEqual(review.needs_review_reason(manual, cfg=CFG_MILESTONE), "manual case in audit")

        cross = dict(plain, pillar="store", audit={"queries": ["foo"], "pillars": ["store", "landing"]})
        self.assertTrue(review.needs_review(cross, cfg=CFG_MILESTONE))
        self.assertEqual(review.needs_review_reason(cross, cfg=CFG_MILESTONE), "cross-pillar touch")

    def test_rv1_review_brief_reads_inputs_from_audit_not_intent(self):
        """RV1: when audit is present, review_brief draws from audit rather than legacy intent."""
        post = {
            "part": "S2",
            "audit": {
                "queries": ["check_write_scope"],
                "hits": ["board_store.py:131"],
                "classes": {"change": 1},
                "tests": ["test_board_scope.py [cross-entry]"],
                "manual": ["verify desktop drawer"],
            },
            "intent": {"goal": "LEGACY INTENT SHOULD NOT APPEAR"},
        }
        txt = review.review_brief(post, seed=1)
        self.assertIn("audit queries: check_write_scope", txt)
        self.assertIn("audit tests: test_board_scope.py [cross-entry]", txt)
        self.assertIn("verify desktop drawer", txt)
        self.assertNotIn("LEGACY INTENT SHOULD NOT APPEAR", txt)

    def test_cl74_done_starts_own_review_redirect_goes_to_part_only_continue_reaches_orchestrator(self):
        """CL74: done starts review for eligible step; redirect routes to part; continue reaches orchestrator."""
        post = {
            "part": "M1",
            "review_auto": True,
            "session_id": "sess-part-1",
            "orchestrator": "sess-orch-1",
        }
        started_ids = []
        res = review.start_from_done("m1-step", post, start_fn=lambda pid: (started_ids.append(pid) or 0, "started"), cfg=CFG_MILESTONE)
        self.assertTrue(res["started"])
        self.assertEqual(started_ids, ["m1-step"])

        # Already started: idempotent
        res2 = review.start_from_done("m1-step", dict(post, review_started="2026-12-06T00:00:00Z"), start_fn=lambda pid: (0, "started"), cfg=CFG_MILESTONE)
        self.assertFalse(res2["started"])

        r_red = review.route_verdict(post, "redirect")
        self.assertEqual(r_red["target"], "part")
        self.assertEqual(r_red["session_id"], "sess-part-1")
        self.assertFalse(r_red["notify_orchestrator"])

        r_cont = review.route_verdict(post, "continue")
        self.assertEqual(r_cont["target"], "orchestrator")
        self.assertEqual(r_cont["session_id"], "sess-orch-1")
        self.assertTrue(r_cont["notify_orchestrator"])
        self.assertEqual(r_cont["action"], "land")

    def test_cl65_record_commit_and_land_verifies_exact_commit(self):
        """CL65: review.record(commit) stamps post & comment, and commit_matches_review checks that exact commit."""
        writes = []
        head = "abcdef1234567890abcdef1234567890abcdef12"
        post = {"part": "M2", "branch": "step/m2", "session_id": "s-part", "orchestrator": "s-orch"}
        fake_git = mock.MagicMock(returncode=0, stdout=head + "\n")
        with mock.patch.object(review.common, "git", return_value=fake_git):
            old_hooks = dict(review._HOOKS)
            try:
                review.register_hooks(
                    get_post=lambda: (lambda pid: post),
                    get_comment=lambda: (lambda cid: {}),
                    post_comments=lambda: (lambda pid: {}),
                    board_write=lambda: (lambda cmd, coll, did, data, env=None: writes.append((cmd, coll, did, data)) or True),
                )
                out = review.record("m2-step", "continue", "CR-m2-step", commit=head)
            finally:
                review._HOOKS.update(old_hooks)
        self.assertTrue(out["ok"])
        self.assertEqual(out["review_commit"], head)
        self.assertEqual(out["route"]["target"], "orchestrator")
        self.assertEqual(writes[0][1:3], ("posts", "m2-step"))
        self.assertEqual(writes[0][3]["review_commit"], head)
        self.assertEqual(writes[1][1:3], ("comments", "CR-m2-step"))
        self.assertEqual(writes[1][3]["commit"], head)

        stamped = dict(post, review_commit=head)
        self.assertTrue(review.commit_matches_review(stamped, head)["ok"])
        self.assertFalse(review.commit_matches_review(stamped, "0000000000000000000000000000000000000000")["ok"])


if __name__ == "__main__":
    unittest.main()
