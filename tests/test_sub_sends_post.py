"""The owner (2026-12-01): a finished piece of a part is on the board at once, never only in the part's copy
until `done` (MAP2 kept 7 runs' results local for hours)."""
import contextlib
import importlib.util
import io
import os
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load():
    spec = importlib.util.spec_from_file_location("kit_sub_post", ROOT / "scripts" / "kit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SubSendsPost(unittest.TestCase):
    def run_sub(self, status, artifact=True, error=None):
        kit = load()
        sent = []
        kit._guide.subtask = lambda *a, **k: {"error": error} if error else {"ok": True, "post": "p1"}
        kit._board_git.artifact_here = lambda: artifact
        kit._artifact.artifact_post = lambda pid, **k: (sent.append(pid) or "- `ArtifactData` {\"action\": \"update\"}\n", None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"KIT_STALE_OK": "1"}):
            rc = kit.main(["sub", "p1", "piece one", "--status", status])
        return rc, out.getvalue(), sent

    def test_a_piece_marked_done_prints_its_posts_write(self):
        rc, out, sent = self.run_sub("done")
        self.assertEqual(rc, 0, out)
        self.assertEqual(sent, ["p1"])
        self.assertIn("ArtifactData", out)

    def test_stress_doing_no_artifact_or_an_error_sends_nothing(self):
        self.assertEqual(self.run_sub("doing")[2], [])
        self.assertEqual(self.run_sub("done", artifact=False)[2], [])
        rc, _, sent = self.run_sub("done", error="no such piece")
        self.assertEqual((rc, sent), (1, []))


if __name__ == "__main__":
    unittest.main()
