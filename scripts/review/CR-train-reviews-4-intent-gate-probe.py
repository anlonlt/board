"""CR-train-reviews-4: does CL80's intent gate accept tests that are named for a case but test nothing about it?

Usage: python3 -I scripts/review/CR-train-reviews-4-intent-gate-probe.py [path/to/kit.py]
Builds a throwaway tests/test_fake.py: I1 has a real test and a real stress test (the one that fails under breaks);
I2 and I3 are "covered" by tests that assert a file exists / `x = True; assert x` / a name contains a letter.
Prints what kit.intent_coverage() says. Result on origin/main 5f6c3acd: ACCEPTED (a constant-only assert is refused).
"""
import importlib.util, os, sys, tempfile

kitpath = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "kit.py")
spec = importlib.util.spec_from_file_location("kit", kitpath)
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)

FAKE = '''import os, unittest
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
names = ["test_I1_real", "test_stress_I1_real", "test_I2_unrelated", "test_stress_I2_unrelated",
         "test_I3_unrelated", "test_stress_I3_unrelated"]
before = "".join("%s (tests.test_fake.T.%s) ... ok\n" % (n, n) for n in names)
after = before.replace("test_stress_I1_real) ... ok", "test_stress_I1_real) ... FAIL")   # only I1's stress breaks
with tempfile.TemporaryDirectory() as root:
    os.makedirs(os.path.join(root, "tests"))
    with open(os.path.join(root, "tests", "test_fake.py"), "w") as fh:
        fh.write(FAKE)
    p = {"intent": {"cases": [{"id": i, "text": "case " + i} for i in ("I1", "I2", "I3")]},
         "check": "python3 -m unittest discover -s tests -p test_fake.py -v", "breaks": "revert"}
    print("I2, I3 backed by unrelated tests; one stress test (I1) breaks ->",
          kit.intent_coverage(p, {"before": before, "after": after}, root=root) or "ACCEPTED")
