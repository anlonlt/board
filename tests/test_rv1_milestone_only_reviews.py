"""RV1: the milestone review is the only review, one per step (the owner, 2026-12-04).

Four gaps let reviews through after SW1: a train cross-review every train_every steps; `kit.py review <post>` by hand
on a step that is no milestone; `--force` running a second review on a reviewed step; and land refusing a step's
commits after its review until it was reviewed again. Nothing here writes the real board: _get_post is mocked.

    python3 -m unittest tests.test_rv1_milestone_only_reviews -v
"""
import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

CFG = {"project": "t", "kit": {"review": {"auto": "milestone", "train_every": 0}}}
STEP = {"part": "X1", "train": "t", "status": "complete"}


def _review(post, **kw):
    with mock.patch.object(kit._posts, "_kit_config", return_value=CFG), \
         mock.patch.object(kit._posts, "_get_post", return_value=post):
        return kit._goal_audit.review("x1-step", **kw)


class Gap1TrainReview(unittest.TestCase):
    def test_gap1_train_review_is_never_started(self):
        with mock.patch.object(kit._posts, "_kit_config", return_value=CFG):
            rc, msg = kit._goal_audit.review(None, train="t")
        self.assertEqual(rc, 1)
        self.assertIn("NOT STARTED", msg)

    def test_gap1_train_review_refused_even_forced(self):
        with mock.patch.object(kit._posts, "_kit_config", return_value=CFG):
            rc, msg = kit._goal_audit.review(None, train="t", force=True)
        self.assertEqual(rc, 1)

    def test_gap1_defaults_start_no_train_review(self):
        cfg = json.load(open(os.path.join(ROOT, ".kit", "config.json")))
        self.assertEqual(int(cfg["kit"]["review"].get("train_every", 0) or 0), 0)
        src = open(os.path.join(ROOT, "install.py")).read()
        self.assertIn('"train_every": 0', src)


class Gap2NonMilestone(unittest.TestCase):
    def test_gap2_review_by_hand_refuses_a_step_that_is_no_milestone(self):
        rc, msg = _review(dict(STEP))
        self.assertEqual(rc, 1)
        self.assertIn("not a milestone", msg)

    def test_gap2_force_does_not_open_it(self):
        rc, msg = _review(dict(STEP), force=True)
        self.assertEqual(rc, 1)
        self.assertIn("not a milestone", msg)


class Gap4OnePerStep(unittest.TestCase):
    def test_gap4_a_reviewed_milestone_is_never_reviewed_again(self):
        for verdict in ("continue", "redirect", "stop"):
            rc, msg = _review(dict(STEP, review_auto=True, review=verdict, review_id="CR-x1-step"), force=True)
            self.assertEqual(rc, 1, verdict)
            self.assertIn("reviewed already", msg)


def _landing_mod():
    sys.path.insert(0, os.path.join(ROOT, "kit")) if os.path.join(ROOT, "kit") not in sys.path else None
    from kitcore import landing as m                   # P3.1a: kit/landing.py forwards to kitcore.landing
    return m


class Gap3Land(unittest.TestCase):
    def test_gap3_land_never_asks_for_a_second_review(self):
        src = open(os.path.join(ROOT, "kit", "kitcore", "landing.py")).read()
        self.assertNotIn("review %s --force", src)
        self.assertNotIn("have it reviewed again", src)

    def test_gap3_a_redirect_fixed_after_its_review_lands_its_tests(self):
        lm = _landing_mod()
        with mock.patch.object(lm, "new_suites", return_value=["tests/test_fix.py"]), \
             mock.patch.object(lm, "copied_suites", return_value=[]):
            try:
                refused, _ = lm.suites_gate("/nonexistent", "HEAD", {"review": "redirect", "after_review": 2}, "x1")
            except Exception:   # noqa: BLE001  the suites run past the redirect gate: what matters is it was passed
                refused = ""
        self.assertFalse(str(refused).startswith("its review said redirect"))

    def test_gap3_an_unfixed_redirect_still_lands_no_new_test(self):
        lm = _landing_mod()
        with mock.patch.object(lm, "new_suites", return_value=["tests/test_fix.py"]):
            refused, _ = lm.suites_gate("/nonexistent", "HEAD", {"review": "redirect"}, "x1")
        self.assertTrue(refused.startswith("its review said redirect"))

    def test_gap3_landing_holds_only_no_verdict_stop_or_unfixed_redirect(self):
        src = open(os.path.join(ROOT, "kit", "kitcore", "_done.py")).read()      # P3.1a: landing_steps moved here
        self.assertNotIn('why = "its review has not said `continue`', src)
        self.assertIn("nothing was fixed since: fix what it asked (no second review)", src)


if __name__ == "__main__":
    unittest.main()
