"""The runner copied alone (a scratch repo, the suites' own fixtures) has every suite_lines function it calls: its
Fallback is checked against the names run_all_tests.py uses, so a function added to kitcore/suite_lines.py and called
by the runner never crashes that copy again (test_cl85_red_on_main, 2026-12-12: failure_why and flaky_words were missing)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "scripts", "run_all_tests.py")


class FallbackWhole(unittest.TestCase):
    def test_I1_every_name_the_runner_calls_is_on_the_fallback(self):
        used = set(re.findall(r"\bsuite_lines\.(\w+)\(", open(RUNNER, encoding="utf-8").read()))
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "scripts"))
            shutil.copy(RUNNER, os.path.join(d, "scripts", "run_all_tests.py"))
            code = ("import sys; sys.argv=['x']; sys.path.insert(0, %r)\n"
                    "import importlib.util as u\n"
                    "s=u.spec_from_file_location('r', %r); m=u.module_from_spec(s); s.loader.exec_module(m)\n"
                    "print(','.join(n for n in %r if not hasattr(m.suite_lines, n)))"
                    % (os.path.join(d, "scripts"), os.path.join(d, "scripts", "run_all_tests.py"), sorted(used)))
            r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=d, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            self.assertEqual(r.stdout.strip(), "", "the runner's Fallback lacks: %s" % r.stdout.strip())


if __name__ == "__main__":
    unittest.main()
