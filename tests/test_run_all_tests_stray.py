"""A name a live process holds for a moment in the temp folder is not a test's leftover (2026-12-04: CN1 reran done
three times because usage.py's kit-usage-index-*, made and removed by a push running beside the suites, was counted).
Break: drop the second look in stray_after and the first test fails."""
import importlib.util
import os
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("rat_stray", os.path.join(ROOT, "scripts", "run_all_tests.py"))
rat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rat)


class StrayAfter(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="stray-test-")
        self.addCleanup(lambda: [os.remove(os.path.join(self.d, n)) for n in os.listdir(self.d)] and os.rmdir(self.d)
                        or os.path.isdir(self.d) and os.rmdir(self.d))

    def test_a_name_gone_a_moment_later_is_not_left(self):
        p = os.path.join(self.d, "kit-usage-index-abcd1234")
        open(p, "w").close()
        threading.Timer(0.3, os.remove, [p]).start()
        self.assertEqual(rat.stray_after(self.d, set(), settle=1.0), [])

    def test_stress_a_name_still_there_is_left(self):
        open(os.path.join(self.d, "kit-tests-left"), "w").close()
        self.assertEqual(rat.stray_after(self.d, set(), settle=0.2), ["kit-tests-left"])


if __name__ == "__main__":
    unittest.main()
