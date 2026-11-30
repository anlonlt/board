#!/usr/bin/env python3
"""CL87 (the owner's order, review CR-train-reviews-4): the intent gate refused only `pass` and `assert True`, so I2 and
I3 passed with tests that touch nothing of the project (a file exists, `x = True; assert x`, a letter in the file's
name), carried by one other case's failing stress test. Now each case needs a test that reaches the project's code and
its own stress test failing under breaks. The review's probe (scripts/review/CR-train-reviews-4-intent-gate-probe.py)
is test_I7. Run via: python3 -m unittest tests.test_cl87_intent_gate -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_handoff import kit  # noqa: E402

PROBE = '''import os, unittest
class T(unittest.TestCase):
    def test_I1_real(self):
        self.assertEqual(sorted([2, 1]), [1, 2])
    def test_stress_I1_real(self):
        self.assertEqual(sorted([3, 1, 2]), [1, 2, 3])
    def test_I2_unrelated(self):
        self.assertTrue(os.path.exists(__file__))
    def test_stress_I2_unrelated(self):
        x = True
        assert x
    def test_I3_unrelated(self):
        self.assertIn("t", os.path.basename(__file__))
    def test_stress_I3_unrelated(self):
        self.assertTrue(os.sep)
'''
REAL = '''import unittest
import mod
from mod import twice
HELP = mod.add
class T(unittest.TestCase):
    def setUp(self):
        self.f = mod.add
    def test_I1_adds(self):
        self.assertEqual(mod.add(2, 1), 3)
    def test_stress_I1_adds_negative(self):
        self.assertEqual(mod.add(-2, -1), -3)
    def test_I2_twice(self):
        self.assertEqual(twice(4), 8)
    def test_stress_I2_twice_zero(self):
        self.assertEqual(self.f(0, 0), twice(0))
'''


def run_lines(names, failing=()):
    return "".join("%s (tests.test_fake.T.%s) ... %s\n" % (n, n, "FAIL" if n in failing else "ok") for n in names)


def coverage(src, ids, failing_after):
    names = [ln.split("def ", 1)[1].split("(", 1)[0] for ln in src.splitlines() if ln.strip().startswith("def test_")]
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "tests"))
        with open(os.path.join(root, "tests", "test_fake.py"), "w") as fh:
            fh.write(src)
        p = {"intent": {"cases": [{"id": i, "text": "case " + i} for i in ids]},
             "check": "python3 -m unittest discover -s tests -p test_fake.py -v", "breaks": "revert"}
        return kit.intent_coverage(p, {"before": run_lines(names), "after": run_lines(names, failing_after)}, root=root)


class HollowRefused(unittest.TestCase):
    def test_I7_the_reviews_probe_is_refused_each_case_named(self):
        """(asked CR-train-reviews-4) the probe's I2 and I3 no longer pass the gate; each is named with why."""
        err = coverage(PROBE, ("I1", "I2", "I3"), {"test_stress_I1_real"})
        text = "\n".join(err)
        for cid, test in (("I2", "test_I2_unrelated"), ("I2", "test_stress_I2_unrelated"),
                          ("I3", "test_I3_unrelated"), ("I3", "test_stress_I3_unrelated")):
            self.assertIn("intent: %s (case %s)" % (cid, cid), text)
            self.assertIn("%s: it touches nothing of the project" % test, text)
        # and tests that call the project's code, each case with its own failing stress test, pass the gate
        self.assertEqual(coverage(REAL, ("I1", "I2"), {"test_stress_I1_adds_negative", "test_stress_I2_twice_zero"}), [])

    def test_stress_I7_hollow_in_other_shapes(self):
        shapes = {
            "a stdlib import inside": "        import json\n        self.assertEqual(json.loads('1'), 1)",
            "locals from constants": "        a = [1, 2]\n        b = len(a)\n        self.assertEqual(b, 2)",
            "the environment": "        self.assertIsNotNone(os.environ.get('PATH', ''))",
            "a with block on its own file": "        with open(__file__) as fh:\n            self.assertTrue(fh.read())",
            "an assertRaises of a builtin": "        with self.assertRaises(ValueError):\n            int('x')",
        }
        for why, body in shapes.items():
            src = ("import os, unittest\nclass T(unittest.TestCase):\n    def test_I1_x(self):\n%s\n"
                   "    def test_stress_I1_x(self):\n%s\n" % (body, body))
            err = coverage(src, ("I1",), {"test_stress_I1_x"})
            self.assertTrue(any("test_I1_x: it touches nothing of the project" in e for e in err), (why, err))
        # a project import inside the test, a module-level helper, its own class's helper: real
        for body in ("        import mod\n        self.assertEqual(mod.add(1, 1), 2)",
                     "        self.assertEqual(HELP(1, 1), 2)",
                     "        self.assertEqual(self.f(1, 1), 2)"):
            src = ("import unittest\nimport mod\nHELP = mod.add\nclass T(unittest.TestCase):\n    def test_I1_x(self):\n%s\n"
                   "    def test_stress_I1_x(self):\n%s\n" % (body, body))
            self.assertEqual(coverage(src, ("I1",), {"test_stress_I1_x"}), [], body)


class EachCaseItsOwnStress(unittest.TestCase):
    def test_I8_one_failing_stress_test_no_longer_carries_every_case(self):
        err = coverage(REAL, ("I1", "I2"), {"test_stress_I1_adds_negative"})
        self.assertEqual(len(err), 1, err)
        self.assertIn("intent: I2 (case I2): no stress test of it failed under breaks", err[0])
        self.assertIn("still passing: test_stress_I2_twice_zero", err[0])

    def test_stress_I8_an_error_counts_as_failing_a_missing_run_is_named(self):
        names = ["test_I1_adds", "test_stress_I1_adds_negative", "test_I2_twice", "test_stress_I2_twice_zero"]
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "tests"))
            with open(os.path.join(root, "tests", "test_fake.py"), "w") as fh:
                fh.write(REAL)
            p = {"intent": {"cases": [{"id": i, "text": "case " + i} for i in ("I1", "I2")]},
                 "check": "python3 -m unittest discover -s tests -p test_fake.py -v", "breaks": "revert"}
            after = run_lines(names[:2], {"test_stress_I1_adds_negative"}).replace("... FAIL", "... ERROR")
            err = kit.intent_coverage(p, {"before": run_lines(names), "after": after}, root=root)
        self.assertEqual(len(err), 1, err)
        self.assertIn("intent: I2 (case I2)", err[0])
        self.assertIn("none of them ran after breaks", err[0])


if __name__ == "__main__":
    unittest.main()
