#!/usr/bin/env python3
"""LG2: `kit.py loop` writes only the board --board-url names (Harmonize, 2026-12-04: it started the config's board on
:8766 instead), and the trunk-chase rule run on this repository's real trunk merges of 2026-12-04."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402
import kit_loop  # noqa: E402

PID = "lg9-demo-step"
NAMED = "http://127.0.0.1:18799"          # the board --board-url names
CONFIG = "http://127.0.0.1:18766"         # the config's own board (Harmonize's :8766)


class FakeBoards:
    """_board_request against boards that answer (`up`) or not: every URL asked is kept."""

    def __init__(self, up):
        self.up, self.asked, self.post = set(up), [], {"title": "demo", "status": "in progress"}

    def __call__(self, url, path, body=None, token=None, method=None):
        self.asked.append(url.rstrip("/"))
        if url.rstrip("/") not in self.up:
            raise OSError("connection refused: %s" % url)
        if path == "health":
            return {"ok": True}
        if path.startswith("doc/posts/"):
            return {"exists": True, "version": 1, "data": dict(self.post)}
        if path == "db/batch":
            self.post = dict(body["writes"][0]["data"])
            return {"ok": True}
        return {}


class Boards(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="lg2-")
        os.makedirs(os.path.join(self.d, ".board", "memory"))
        self.started = mock.MagicMock(name="start_board")
        mod = mock.MagicMock(start_board=self.started)
        self.patches = [mock.patch.object(kit, "local_board_url", return_value=CONFIG),
                        mock.patch.object(kit, "artifact_here", return_value=False),
                        mock.patch.object(kit, "_resolve_board_token", return_value="tok"),
                        mock.patch.object(kit.importlib.util, "module_from_spec", return_value=mod),
                        mock.patch.object(kit.importlib.util, "spec_from_file_location", return_value=mock.MagicMock())]
        for p in self.patches:
            p.start()
        os.environ["KIT_NO_REDO"] = "1"

    def tearDown(self):
        for p in self.patches:
            p.stop()
        os.environ.pop("KIT_NO_REDO", None)
        shutil.rmtree(self.d, ignore_errors=True)

    def boards(self, *up):
        fb = FakeBoards(up)
        p = mock.patch.object(kit, "_board_request", side_effect=fb)
        p.start()
        self.addCleanup(p.stop)
        return fb

    # I1: the named board is up: the report and the decision go there, and only there
    def test_I1_loop_report_and_decide_write_only_the_named_board(self):
        fb = self.boards(NAMED, CONFIG)
        r = kit.loop_report(PID, kind="same call", why="polled 9 times", evidence=["e1"], push=None, url=NAMED, root=self.d)
        self.assertTrue(r.get("ok"), r)
        d = kit.loop_decide(PID, "continue", url=NAMED)
        self.assertTrue(d.get("ok"), d)
        self.assertEqual(fb.post["loop"]["decision"], "continue")
        self.assertEqual(set(fb.asked), {NAMED})
        self.started.assert_not_called()

    def test_stress_I1_named_board_that_stops_answering_mid_report_is_not_replaced_by_the_config_board(self):
        # the named board answers the health check, then refuses the post's write: the checkpoint stamp must not
        # fall back to board_cli, which writes the config's board
        fb = self.boards(NAMED, CONFIG)
        real = kit._board_request.side_effect

        def flaky(url, path, *a, **k):
            if path.startswith("doc/posts/") and url.rstrip("/") == NAMED:
                fb.asked.append(url.rstrip("/"))
                raise OSError("connection reset")
            return real(url, path, *a, **k)
        bw = mock.MagicMock(return_value=True)
        with mock.patch.object(kit, "_board_request", side_effect=flaky), \
                mock.patch.object(kit, "_checkpoint_commit", return_value={"ok": True, "branch": "lg9", "sha": "abc1234",
                                                                         "committed": True, "pushed": True}), \
                mock.patch.object(kit, "_board_write", bw):
            r = kit.loop_report(PID, kind="cycle", push=True, url=NAMED + "/", root=self.d)
        self.assertFalse(r.get("ok"))
        bw.assert_not_called()
        self.assertNotIn(CONFIG, fb.asked)
        self.started.assert_not_called()

    # I2: the named board is down: a clear refusal naming it; no other board started or written
    def test_I2_named_board_down_refuses_and_starts_nothing(self):
        fb = self.boards(CONFIG)
        r = kit.loop_report(PID, kind="same call", push=None, url=NAMED, root=self.d)
        self.assertFalse(r.get("ok"))
        self.assertIn(NAMED, r.get("error", ""))
        self.assertNotIn(CONFIG, fb.asked)
        self.assertFalse(kit._ensure_local_board(NAMED))
        self.started.assert_not_called()

    def test_stress_I2_down_named_board_is_never_replaced_by_the_config_board_nor_by_the_stamp_fallback(self):
        self.boards(CONFIG)
        bw = mock.MagicMock(return_value=True)
        with mock.patch.object(kit, "_checkpoint_commit", return_value={"ok": True, "branch": "lg9", "sha": "abc1234",
                                                                         "committed": True, "pushed": True}), \
                mock.patch.object(kit, "_board_write", bw):
            res = kit.checkpoint(post=PID, push=True, stamp=True, url=NAMED)
        self.assertFalse(kit._ensure_local_board(NAMED + "/"))
        self.started.assert_not_called()
        bw.assert_not_called()
        self.assertFalse(res.get("stamped"))

    # I3: no --board-url: the config's board is still started when down (a web session's own board)
    def test_I3_no_named_board_starts_the_config_board_when_down(self):
        self.boards()
        kit._ensure_local_board(CONFIG)
        self.started.assert_called_once()

    def test_stress_I3_config_board_spelled_localhost_still_counts_as_ours_and_the_stamp_falls_back(self):
        self.boards()
        self.assertTrue(kit._same_board(CONFIG.replace("127.0.0.1", "localhost") + "/", CONFIG))
        self.assertFalse(kit._same_board(NAMED, CONFIG))
        kit._ensure_local_board(CONFIG.replace("127.0.0.1", "localhost") + "/")
        self.started.assert_called_once()
        bw = mock.MagicMock(return_value=True)
        with mock.patch.object(kit, "_checkpoint_commit", return_value={"ok": True, "branch": "lg9", "sha": "abc1234",
                                                                         "committed": True, "pushed": True}), \
                mock.patch.object(kit, "_board_write", bw):
            res = kit.checkpoint(post=PID, push=True, stamp=True)
        bw.assert_called_once()
        self.assertTrue(res.get("stamped"))


def _has(*shas):
    return all(subprocess.run(["git", "-C", ROOT, "cat-file", "-e", s + "^{commit}"], capture_output=True).returncode == 0
               for s in shas)


class RealHistory(unittest.TestCase):
    """This repository's own trunk merges of 2026-12-04, each read at its real commit with the trunk as it was then
    (the merge's second parent): the rule run on real history, not a fixture built for it."""

    def count(self, head, trunk):
        if not _has(head, trunk.rstrip("^2")):
            self.fail("commit %s is not in this clone: fetch deeper (git fetch --deepen 200)" % head)
        d = tempfile.mkdtemp(prefix="lg2-real-")
        self.addCleanup(shutil.rmtree, d, True)
        c = os.path.join(d, "c")
        subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", ROOT, c], check=True, capture_output=True)
        subprocess.run(["git", "-C", c, "update-ref", "refs/remotes/origin/main", trunk], check=True, capture_output=True)
        subprocess.run(["git", "-C", c, "update-ref", "--no-deref", "HEAD", head], check=True, capture_output=True)
        return len(kit_loop.trunk_merges(c, minutes=10 ** 7))

    # I4: lg1 merged the trunk itself twice (7847e4a9 at 11:49, bb3c8084 at 12:05): 2, not the 7 the old rule read
    def test_I4_real_lg1_counts_its_own_two_trunk_merges(self):
        self.assertEqual(self.count("bb3c8084", "bb3c8084^2"), 2)

    def test_stress_I4_real_red_branch_counts_two_though_main_held_six_other_merges(self):
        # red-resume-attached-boar merged the trunk at 11:56 and 12:07; its first-parent line also runs through
        # merges of sw1, lr1 and red-em2 that landed on main
        self.assertEqual(self.count("2e06209a", "2e06209a^2"), 2)

    # I6: the false stop this very session hit at 12:27Z (3 counted): at its real start commit, 0
    def test_I6_real_false_stop_reads_zero_at_this_sessions_start(self):
        self.assertEqual(self.count("072fb69c", "072fb69c"), 0)

    def test_stress_I6_real_lg1_once_landed_reads_zero(self):
        # lg1's own two merges, once its tip is on the trunk, are history, not a chase
        self.assertEqual(self.count("bb3c8084", "bb3c8084"), 0)


if __name__ == "__main__":
    unittest.main()
