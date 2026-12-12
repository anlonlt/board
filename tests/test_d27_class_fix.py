"""D27 (the owner, 2026-12-11): "A fix names the class its failure belongs to and fixes the class at its shared code path,
not the one case; a second failure in a class already fixed means the first fix was narrow: the class fix replaces it,
never a third narrow one." The redo log's check: a cause back after a step fixed it (a `link` row, or a handed step that
landed) is handed on as a class fix naming the earlier fixes and their commits; `done` on that step wants the class and
the shared path it fixed. Nothing here touches this repo's memory or board (a throwaway root, the board stubbed)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402,F401
from kitcore import _done, form, redo  # noqa: E402

CAUSE = "the orchestrator: stale board copy"


class D27ClassFix(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="d27-")
        self.redo = os.path.join(self.d, ".board", "memory", "redo")
        os.makedirs(self.redo)
        self.env = {k: os.environ.pop(k, None) for k in ("KIT_NO_LEDGER", "KIT_NO_REDO")}
        self.board = {"cl16-board-in-git": {"status": "complete: landed", "landed": "a1b2c3d4e5f60718",
                                            "landed_at": "2026-12-02T00:00:00Z"},
                      "bd2-receive-cards": {"status": "in progress"}}
        self.handed, self.written = [], []

    def tearDown(self):
        for k, v in self.env.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def rows(self, step, at, n=1):
        with open(os.path.join(self.redo, step + ".jsonl"), "a") as fh:
            for _ in range(n):
                fh.write(json.dumps({"step": step, "redone": "done", "minutes": 1, "tokens": 10, "at": at,
                                     "fault": "the orchestrator", "kind": "stale board copy"}) + "\n")

    def mark(self, post, at="2026-12-01T00:00:00Z", **k):
        with open(os.path.join(self.redo, "_designed.jsonl"), "a") as fh:
            fh.write(json.dumps(dict({"cause": CAUSE, "post": post, "at": at}, **k)) + "\n")

    def raise_(self):
        sub = lambda pid, t, s="open", **k: self.handed.append((pid, t)) or {"post": pid}  # noqa: E731
        bw = lambda op, coll, pid, doc, **k: self.written.append((pid, doc)) or True  # noqa: E731
        with mock.patch.object(redo._posts, "_get_post", side_effect=lambda p, **k: self.board.get(p)), \
                mock.patch.object(redo._guide, "subtask", side_effect=sub), \
                mock.patch.object(redo._steps, "_board_write", side_effect=bw), \
                mock.patch.object(redo._board_git, "artifact_here", return_value=None):
            return redo.redo_raise(root=self.d)

    def test_d27_a_cause_back_after_its_fix_is_handed_as_a_class_fix_naming_the_earlier_fixes(self):
        self.rows("cl16-board-in-git", "2026-12-01T00:00:00Z", 2)       # hit twice, handed to CL16, which landed
        self.mark("cl16-board-in-git")
        self.rows("bd2-receive-cards", "2026-12-05T00:00:00Z")          # back after CL16 landed
        out = self.raise_()
        self.assertEqual([x.get("post") for x in out], ["bd2-receive-cards"], out)
        cf = out[0]["class_fix"]
        for words in ("class fix (D27)", CAUSE, "cl16-board-in-git (a1b2c3d4e)", "shared code path", "replacing"):
            self.assertIn(words, cf)
        self.assertTrue(self.handed[0][1].startswith(redo.CLASS_FIX_PIECE), self.handed)
        pid, doc = self.written[0]
        self.assertEqual((pid, doc["class_fix"]["fixes"][0]["post"]), ("bd2-receive-cards", "cl16-board-in-git"))
        self.assertEqual(self.raise_(), [], "handed once: its class fix is open, not handed again")

    def test_stress_d27_a_link_is_a_fix_an_open_hand_off_is_not_and_rows_before_the_fix_do_not_count(self):
        self.board["cl91-x"] = {"status": "in progress"}
        self.rows("bd2-receive-cards", "2026-12-01T00:00:00Z", 2)
        self.mark("bd2-receive-cards")                                  # handed, still open: no fix yet
        self.rows("bd2-receive-cards", "2026-12-05T00:00:00Z")
        self.assertEqual(self.raise_(), [])
        self.mark("cl91-x", at="2026-12-06T00:00:00Z", linked=True)     # linked after the last row: not back yet
        self.assertEqual(self.raise_(), [])
        self.rows("bd2-receive-cards", "2026-12-07T00:00:00Z")          # back after the link
        out = self.raise_()
        self.assertEqual(len(out), 1, out)
        self.assertIn("cl91-x (no commit on the post)", out[0]["class_fix"])

    def test_d27_done_refuses_a_class_fix_without_the_class_and_passes_with_it(self):
        p = {"verdict": "v", "bars": ["b"], "not_checked": ["n"],
             "class_fix": {"text": redo.class_fix_text(CAUSE, [{"post": "cl16-board-in-git", "commit": "a1b2c3d4e"}])}}
        miss = lambda q: [e for e in _done.report_missing(q, "p", files=[]) if "class" in e]  # noqa: E731
        got = miss(p)
        self.assertEqual(len(got), 1, got)
        self.assertIn("cl16-board-in-git (a1b2c3d4e)", got[0])
        self.assertIn("## class", got[0])
        self.assertTrue(miss(dict(p, **{"class": "stale board copy"})), "a class with no shared path is not enough")
        self.assertEqual(miss(dict(p, **{"class": "stale board copy: kitcore.board_git read path"})), [])
        self.assertEqual(miss(dict(p, body="### Fix\nclass: stale board copy: board_git._read_board")), [])
        piece = dict(p, class_fix=None, subtasks=[{"n": 1, "title": redo.CLASS_FIX_PIECE + ": x", "status": "done"}])
        self.assertTrue(miss(piece), "the piece alone is a hand-off too")
        self.assertEqual(miss({"verdict": "v", "bars": ["b"], "not_checked": ["n"]}), [], "no hand-off, no class asked")

    def test_d27_the_form_carries_class_to_the_post(self):
        text = ("## lead\nl\n## verdict\nv\n## bars\n- b\n## asked\n(nothing)\n## intent\nx\n## artifacts\n- a.py\n"
                "## not_checked\n- n\n## check\nc\n## breaks\nrevert\n## handoff\nh\n"
                "## class\nstale board copy: kitcore.board_git read path\n## body\nb\n")
        with mock.patch.object(form, "_memory_dir", return_value=self.d):
            f, err = form.read_form(text)
        self.assertEqual(err, [])
        self.assertEqual(f["class"], "stale board copy: kitcore.board_git read path")


if __name__ == "__main__":
    unittest.main()
