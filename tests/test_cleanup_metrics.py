"""Tests for scripts/cleanup_metrics.py (P0.1)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "cleanup_metrics.py")

REQUIRED_KEYS = {
    "at",
    "commit",
    "kit_py_lines",
    "kitcore_lines",
    "hook_scripts",
    "hook_rows",
    "done_checks",
    "status_functions",
    "resume_bytes",
    "resume_unread",
    "refusals_per_step",
    "red_posts_open",
    "templates",
    "tests",
    "test_words",
    "test_seconds",
}


class CleanupMetricsTest(unittest.TestCase):
    def test_fixture_repo_outputs_all_required_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "scripts"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "kit", "hooks"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "kit", "kitcore"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "kit", "claude"), exist_ok=True)
            os.makedirs(os.path.join(tmp, "tests"), exist_ok=True)
            os.makedirs(os.path.join(tmp, ".board", "memory", "redo"), exist_ok=True)

            with open(os.path.join(tmp, "scripts", "kit.py"), "w", encoding="utf-8") as fh:
                fh.write(
                    "import sys\n"
                    "def _step_open(p): return True\n"
                    "def done(pid):\n"
                    "    err, warn = [], []\n"
                    "    err += ['a']\n"
                    "    err.append('b')\n"
                    "    return 0, ''\n"
                    "if __name__ == '__main__':\n"
                    "    print('brief')\n"
                )
            with open(os.path.join(tmp, "kit", "kitcore", "common.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\ny = 2\n")
            with open(os.path.join(tmp, "kit", "hook.py"), "w", encoding="utf-8") as fh:
                fh.write("TABLE = [('PreToolUse', 'a'), ('Stop', 'b')]\n")
            with open(os.path.join(tmp, "kit", "hooks", "guard.py"), "w", encoding="utf-8") as fh:
                fh.write("# hook\n")
            with open(os.path.join(tmp, "kit", "claude", "part.template.md"), "w", encoding="utf-8") as fh:
                fh.write("# template\n")
            with open(os.path.join(tmp, "tests", "test_sample.py"), "w", encoding="utf-8") as fh:
                fh.write("# test\n")
            with open(os.path.join(tmp, ".board", "memory", "redo", "s1.jsonl"), "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"refusals": 2}) + "\n")
            with open(os.path.join(tmp, ".board", "memory", "redo", "s2.jsonl"), "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"refusals": 6}) + "\n")

            proc = subprocess.run(
                [sys.executable, SCRIPT, "--root", tmp, "--skip-tests"],
                capture_output=True, text=True, check=True,
            )
            data = json.loads(proc.stdout.strip())
            self.assertEqual(set(data.keys()), REQUIRED_KEYS)
            self.assertEqual(data["kit_py_lines"], 9)
            self.assertEqual(data["kitcore_lines"], 2)
            self.assertEqual(data["hook_scripts"], 1)
            self.assertEqual(data["hook_rows"], 2)
            self.assertEqual(data["done_checks"], 3)
            self.assertEqual(data["status_functions"], 1)
            self.assertEqual(data["templates"], 1)
            self.assertEqual(data["tests"], 1)
            self.assertEqual(data["refusals_per_step"]["steps"], 2)
            self.assertEqual(data["refusals_per_step"]["median"], 4.0)
            self.assertIn("orchestrator", data["resume_bytes"])
            self.assertIsNone(data["test_seconds"])

    def test_timing_uses_fresh_with_fixed_words(self):
        with open(SCRIPT, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"--keep-going", "--fresh", *words', src)


if __name__ == "__main__":
    unittest.main()
