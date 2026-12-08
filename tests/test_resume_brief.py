"""P3.2: resume's brief is the baton (kit/kitcore/resume.py): at most BRIEF_BYTES on any board, no folding, and every
status it prints is `state.status` of that post. Replaces test_red_lr1_lean_resume_3 and the folding tests of DY1."""
import importlib.util
import os
import json
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import temp_cleanup  # noqa: E402,F401  CL52
from kitcore import resume as R  # noqa: E402
from kitcore import state  # noqa: E402


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_brief", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load_kit()
LINE = re.compile(r"^- `([^`]+)` (\S+) · ")
LONG = "a title that goes on " * 20


def board(n=200):
    """A fixture board past any old bar: n steps of every status, questions, held and blocked steps, long titles."""
    posts = {"_orchestrator": {"session_id": "x"}}
    kinds = ["planned", "in progress", "held: waits on the owner", "stalled: no session", "complete", "closed",
             "complete: landed at abcdef1", "doing", "blocked"]
    for i in range(n):
        posts["s%d" % i] = {"title": "%d %s" % (i, LONG), "part": "S%d" % i, "train": "t%d" % (i % 30),
                            "status": kinds[i % len(kinds)], "column": "info",
                            "blocked_by": ("s%d" % (i + 1)) if i % 7 == 0 else ""}
    for i in range(40):
        posts["q-%d" % i] = {"title": "question %d %s" % (i, LONG), "kind": "question", "column": "question",
                             "status": "open"}
    return posts


def comments(n=60):
    return ["c%d on s%d, his 2026-12-08 10:%02d: %s" % (i, i, i % 60, LONG) for i in range(n)]


def statuses(text):
    return [(m.group(1), m.group(2)) for m in map(LINE.match, text.splitlines()) if m]


class Brief(unittest.TestCase):
    def test_brief_fits_and_every_status_is_states(self):
        posts = board()
        out = R.orchestrator(posts, open_comments=comments(), ready=["s4", "s6", "s13", "s22", "s31", "s40", "s49"])
        self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES, len(out.encode("utf-8")))
        got = statuses(out)
        self.assertTrue(got)
        for pid, st in got:
            self.assertEqual(st, state.status(posts[pid]), pid)
        for head in ("Questions waiting on the owner (40)", "The owner's unanswered comments (60)", "Ready to land (7)",
                     "Held or blocked ("):
            self.assertIn(head, out)
        self.assertNotIn("folded", out)

    def test_stress_brief_on_a_tiny_and_a_huge_board(self):
        for posts, cs in (({}, []), (board(2000), comments(500))):
            out = R.orchestrator(posts, open_comments=cs, ready=list(posts)[:50])
            self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES)
            for pid, st in statuses(out):
                self.assertEqual(st, state.status(posts[pid]), pid)

    def test_stress_blocked_by_reads_parts_and_ignores_unknown_names(self):
        posts = {"a": {"title": "A", "status": "planned", "blocked_by": "B1"},
                 "b": {"title": "B", "part": "B1", "status": "in progress"},
                 "c": {"title": "C", "status": "planned", "blocked_by": ["nobody"]},
                 "d": {"title": "D", "status": "planned", "blocked_by": "e"},
                 "e": {"title": "E", "status": "complete"}}
        out = R.orchestrator(posts)
        self.assertIn("- `a` planned · A · waits on B1", out)
        self.assertNotIn("`c`", out)
        self.assertNotIn("`d`", out)

    def test_part_brief_fits_with_its_task_goal_modules_principles_and_audit(self):
        p = {"title": "T", "part": "X1", "train": "t", "status": "in progress", "task": LONG * 10}
        out = R.part("x1", p, train_goal=LONG * 5, modules=["kit/kitcore/m%d.py" % i for i in range(20)],
                     principles=["- **D%d**: %s" % (i, LONG) for i in range(40)])
        self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES, len(out.encode("utf-8")))
        for word in ("task: ", "train goal: ", "modules: `kit/kitcore/m0.py`", "principles:", "audit: not saved"):
            self.assertIn(word, out)
        self.assertIn("status %s" % state.status(p), out)
        p["audit"] = {"at": "2026-12-08T10:00:00Z", "hits": [1, 2]}
        self.assertIn("audit: saved 2026-12-08T10:00:00Z (2 hits)", R.part("x1", p))

    def test_full_prints_one_section_or_the_whole(self):
        text = "# Resume\n## Train a (0/1 done)\n- x\n### sub\n- y\n## Open questions (1)\n- q\n"
        self.assertEqual(R.full(text), text)
        self.assertEqual(R.full(text, "train a"), "## Train a (0/1 done)\n- x\n### sub\n- y\n")
        self.assertEqual(R.full(text, "## Open"), "## Open questions (1)\n- q\n")
        self.assertIn("No section", R.full(text, "nothing"))

    def test_folding_is_gone(self):
        for name in ("resume_fit", "RESUME_BYTES", "RESUME_FOLD_NOTE", "_fold_item", "_fold_rank"):
            self.assertFalse(hasattr(kit, name), name)


class Wired(unittest.TestCase):
    """[cross-entry] the brief reaches a part through the hook at its first prompt, and the orchestrator through
    `kit.py resume --brief` on a folder board."""

    def test_the_hook_injects_the_part_brief_once(self):
        import stage_gate
        with mock.patch.object(stage_gate, "part_of", return_value="x1"), \
                mock.patch.object(stage_gate, "part_brief", return_value="# Brief: part X1") as pb, \
                mock.patch.object(stage_gate, "state_path", return_value=os.path.join(tempfile.mkdtemp(prefix="brief-"), "s.json")):
            out = stage_gate.prompt({"prompt": "go"}, ROOT)
        self.assertTrue(out.startswith("# Brief: part X1"), out)
        self.assertIn("STAGE 1", out)
        pb.assert_called_once_with(ROOT, "x1")

    def test_resume_brief_reads_a_folder_board(self):
        d = tempfile.mkdtemp(prefix="brief-")
        for coll in ("posts", "comments"):
            os.makedirs(os.path.join(d, "board", coll))
        for pid, p in board(120).items():
            with open(os.path.join(d, "board", "posts", pid + ".json"), "w") as fh:
                json.dump(p, fh)
        no_db = os.path.join(tempfile.gettempdir(), "brief-no-such-board.db")
        with mock.patch.object(kit._config_sync, "NAMED_DB", no_db), \
                mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("the brief never writes")):
            out = kit._resume_cmd.resume_brief(d, "orchestrator", db_path=no_db)
            part = kit._resume_cmd.resume_brief(d, "part", post="s1", db_path=no_db)
        self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES)
        self.assertIn("Questions waiting on the owner (40)", out)
        self.assertIn("post `s1`", part)
        self.assertLessEqual(len(part.encode("utf-8")), R.BRIEF_BYTES)


if __name__ == "__main__":
    unittest.main()
