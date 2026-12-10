"""`kit.py redo link` finds its step on the board as the kit reads it (2026-12-09): in a worktree with no board, or
with a stale local board.db, it refused a live post (`cl85`, merged on board-mirror) as "not a live post", and the
link was written by hand. Now a post the local copy lacks is looked up in the board.db + git copy (D4, CL16)."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402
from kitcore import redo  # noqa: E402

LIVE = {"cl85-x": {"id": "cl85-x", "status": "merged"}, "dr-x": {"id": "dr-x", "status": "dropped"},
        "open-x": {"id": "open-x", "status": "in progress"}}


class RedoLinkReadsTheBoard(unittest.TestCase):
    def setUp(self):
        p1 = mock.patch.object(redo._posts, "_get_post", return_value=None)       # the local copy lacks them all
        p2 = mock.patch.object(redo, "_board_as_read", return_value=LIVE)
        p1.start(); p2.start()
        self.addCleanup(p1.stop); self.addCleanup(p2.stop)

    def test_a_post_only_the_git_copy_holds_is_live(self):
        self.assertTrue(redo._redo_on_board("cl85-x"))

    def test_held_dropped_and_unknown_stay_refused(self):
        self.assertFalse(redo._redo_on_board("dr-x"))
        self.assertFalse(redo._redo_on_board("nowhere"))

    def test_open_only_still_refuses_a_closed_one(self):
        self.assertFalse(redo._redo_on_board("cl85-x", open_only=True))
        self.assertTrue(redo._redo_on_board("open-x", open_only=True))

    def test_a_named_db_is_its_own_answer(self):
        self.assertFalse(redo._redo_on_board("cl85-x", db_path="/tmp/some.db"))


if __name__ == "__main__":
    unittest.main()
