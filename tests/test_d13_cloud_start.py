"""D13: a CLI orchestrator starts a cloud session itself (`launch --web`): `claude --cloud` runs under a pseudo-terminal
and the session id it prints is what the post records. A fake `claude` and `script` stand in; nothing leaves this machine."""
import os
import shutil
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit"))
from kitcore import platform as P  # noqa: E402
from kitcore import launch as L  # noqa: E402


def fake_bin(d, name, body):
    p = os.path.join(d, name)
    with open(p, "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)


class CloudStart(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.d + os.pathsep + self.path
        fake_bin(self.d, "claude", "exit 0")

    def tearDown(self):
        os.environ["PATH"] = self.path
        shutil.rmtree(self.d, ignore_errors=True)

    def test_the_cli_row_says_cli_pty_and_web_says_session_api(self):
        self.assertEqual(P.PLATFORM_RULES["cloud_start"]["cli"], "cli_pty")
        self.assertEqual(P.PLATFORM_RULES["cloud_start"]["web"], "session_api")

    def test_the_session_id_printed_is_returned(self):
        fake_bin(self.d, "script", 'printf "\\033[1m https://claude.ai/code/session_01ABCdefGHIjk?from=cli \\033[0m\\n"')
        sid, why = L.cloud_start({"prompt": "p", "source_revision": "w1j", "outcome_branch": "w1j"})
        self.assertIsNone(why)
        self.assertEqual(sid, "session_01ABCdefGHIjk")

    def test_no_session_id_is_an_error_never_a_quiet_success(self):
        fake_bin(self.d, "script", 'echo "Error: --cloud requires an interactive terminal."')
        sid, why = L.cloud_start({"prompt": "p"})
        self.assertIsNone(sid)
        self.assertTrue(why)


class NeverFromATest(unittest.TestCase):
    def test_a_test_run_never_starts_a_real_cloud_session(self):
        # suites that launch with web=True made real cloud sessions waiting on the owner (2026-12-10)
        self.assertTrue(L._in_tests())


class CarteNamesTheMatrix(unittest.TestCase):
    """D14: the carte says which platform-matrix rows a module reads, so a runtime's behaviour is found as a row."""

    def test_launch_line_names_its_rows(self):
        from kitcore import blueprint as B
        rows = {r["path"]: r for r in B.module_index()}
        self.assertIn("launcher", rows["kit/kitcore/launch.py"]["matrix"])
        self.assertIn("cloud_start", rows["kit/kitcore/launch.py"]["matrix"])
        self.assertEqual(rows["kit/kitcore/blueprint.py"]["matrix"], [])


if __name__ == "__main__":
    unittest.main()
