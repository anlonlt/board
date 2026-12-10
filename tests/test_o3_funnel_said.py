"""O3 (R8; the owner, 2026-11-22/26/27: "why does this keep breaking?"): a funnel failure is said with its cause, on
stderr once per cause and in <run>/funnel.log every time, never swallowed."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "board"))
import board_server as bs  # noqa: E402


class FunnelSaid(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="o3-")
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        bs._FUNNEL_SAID.clear()
        p = mock.patch.dict(os.environ, {"KIT_RUN_DIR": self.d})
        p.start(); self.addCleanup(p.stop)

    def log(self):
        path = os.path.join(self.d, "funnel.log")
        return open(path).read() if os.path.exists(path) else ""

    def test_taken_says_nothing(self):
        with mock.patch.object(bs.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="", stderr="")):
            self.assertEqual(bs._take_funnel(8765), "")
        self.assertEqual(self.log(), "")

    def test_a_refusal_is_said_with_tailscales_words(self):
        err = io.StringIO()
        with mock.patch.object(bs.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="", stderr="Funnel not available; HTTPS disabled")), \
                mock.patch.object(sys, "stderr", err):
            why = bs._take_funnel(8765)
        self.assertIn("exited 1", why)
        self.assertIn("HTTPS disabled", err.getvalue())
        self.assertIn("HTTPS disabled", self.log())

    def test_no_tailscale_and_a_hang_are_said(self):
        with mock.patch.object(bs.subprocess, "run", side_effect=FileNotFoundError()):
            self.assertIn("not installed", bs._take_funnel(8765))
        with mock.patch.object(bs.subprocess, "run", side_effect=subprocess.TimeoutExpired("tailscale", 15)):
            self.assertIn("did not answer", bs._take_funnel(8765))

    def test_the_console_once_the_log_every_time(self):
        err = io.StringIO()
        with mock.patch.object(bs.subprocess, "run", side_effect=FileNotFoundError()), mock.patch.object(sys, "stderr", err):
            bs._take_funnel(8765); bs._take_funnel(8765); bs._take_funnel(8765)
        self.assertEqual(err.getvalue().count("not installed"), 1)
        self.assertEqual(self.log().count("not installed"), 3)


if __name__ == "__main__":
    unittest.main()
