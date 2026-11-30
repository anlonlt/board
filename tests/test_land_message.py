"""The land merge says "reviewed" only when a review said continue (CR-train-reviews-4, 2026-11-30).
Break: make land_message always return ", reviewed" and test_no_review_is_said fails."""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("landing_under_test", os.path.join(ROOT, "kit", "landing.py"))
landing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(landing)


class LandMessage(unittest.TestCase):
    def test_continue_is_reviewed(self):
        self.assertEqual(landing.land_message({"part": "CL1", "review": "continue"}, "cl1-x"), "Land CL1 (cl1-x), reviewed")

    def test_no_review_is_said(self):
        self.assertEqual(landing.land_message({"part": "CL1", "review": ""}, "cl1-x"), "Land CL1 (cl1-x), no review")
        self.assertNotIn("reviewed", landing.land_message({"part": "CL1"}, "cl1-x"))

    def test_other_verdict_is_named(self):
        self.assertTrue(landing.land_message({"review": "redirect"}, "p").endswith("review said redirect"))


if __name__ == "__main__":
    unittest.main()
