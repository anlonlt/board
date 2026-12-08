"""update_board.install_scripts puts kit.py's kitcore next to it, so the installed kit.py starts (P1.1, P3.4)."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "claude"))
import update_board  # noqa: E402


class InstalledKitStarts(unittest.TestCase):
    def test_installed_kit_py_runs(self):
        with tempfile.TemporaryDirectory() as d:
            update_board.install_scripts(d, "http://127.0.0.1:9", "P", kit=ROOT)
            self.assertTrue(os.path.isdir(os.path.join(d, ".kit", "kitcore")))
            env = {k: v for k, v in os.environ.items() if not k.startswith(("KIT_", "CLAUDE"))}
            r = subprocess.run([sys.executable, "-I", os.path.join(d, ".kit", "kit.py"), "--help"],
                               capture_output=True, text=True, env=env, cwd=d, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
