"""G2F-CL89: CL89 on its goal. The owner: "Isn't that literally a fucking failure if a session needs to redo stuff and
waste tokens": every redo logged with its cause, a cause seen twice handed to a step on the board (D6, kept by EM5: never a new one). The goal test found 4 causes hit
twice whose step was not on the board (rd-* posts made on a web part's local copy only, or held) and 3 refused board
writes filed as conflicts with the trunk. Each test is named for its intent case; nothing here touches this repo's memory
or board (a throwaway root, the board stubbed)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

BATCH = "the batch was refused because a document changed there (another writer): The batch was refused (a document " \
        "changed there): re-reading posts/cl92-a-conflict-only-in-the-ledger-or-the-map"
STALE = "the post is not on the board yet (https://claude.ai/artifact/x): its local copy differs from what the Artifact " \
        "last had. Run `python3 -I .kit/kit.py artifact post cl16-the-board-travels-in-git-always-current`"
TRUNK = "the trunk moved since you started and merging it conflicts in .board/map-added.json: merge it yourself"


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I5_goal_cl89_works_on_the_real_log": ("board_copy",),
}


class Root(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="g2f-cl89-")
        self.redo = os.path.join(self.d, ".board", "memory", "redo")
        os.makedirs(self.redo)
        self.env = {k: os.environ.pop(k, None) for k in ("KIT_NO_LEDGER", "KIT_NO_REDO")}
        self.board = {}                            # post id -> post: the board as _get_post sees it
        self.handed = []

    def tearDown(self):
        for k, v in self.env.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def rows(self, step, *rows):
        with open(os.path.join(self.redo, step + ".jsonl"), "a") as fh:
            for r in rows:
                fh.write(json.dumps(dict({"step": step, "redone": "done", "minutes": 1, "tokens": 10,
                                          "at": "2026-12-01T00:00:00Z"}, **r)) + "\n")

    def mark(self, cause, post):
        with open(os.path.join(self.redo, "_designed.jsonl"), "a") as fh:
            fh.write(json.dumps({"cause": cause, "post": post, "at": "2026-11-30T00:00:00Z"}) + "\n")

    def raise_(self, artifact=False):
        sub = lambda pid, t, s="open", **k: self.handed.append((pid, t)) or {"post": pid}  # noqa: E731
        with mock.patch.object(kit._posts, "_get_post", side_effect=lambda p, **k: self.board.get(p)), \
                mock.patch.object(kit._guide, "subtask", side_effect=sub), \
                mock.patch.object(kit._board_git, "artifact_here", return_value="https://claude.ai/artifact/x" if artifact else None):
            return kit._redo.redo_raise(root=self.d)


class D6Family(Root):
    """D6 through EM5 (the owner, 2026-12-09: "Go ahead"): a cause seen twice whose every hitter is closed (gt1, closed as
    superseded in P0.2) goes to the live step already holding a cause of the same kind, the one with the most on it;
    never a new step, never dropped."""

    def test_a_cause_whose_hitters_are_closed_goes_to_the_live_holder_of_its_kind(self):
        self.board = {"gt1-x": {"status": "superseded by CLEANUP-PLAN"}, "em5-y": {"status": "in progress"},
                      "cn1-z": {"status": "in progress"}}
        self.rows("gt1-x", {"redone": "launch", "fault": "its own", "kind": "relaunch: its session ended min after start"},
                  {"redone": "launch", "fault": "its own", "kind": "relaunch: its session ended min after start"})
        self.mark("the kit: relaunch: session ended before done", "em5-y")
        self.mark("its own: form", "cn1-z")
        out = self.raise_()
        self.assertEqual([(x.get("cause"), x.get("post")) for x in out],
                         [("its own: relaunch: its session ended min after start", "em5-y")], out)
        self.assertEqual([p for p, _ in self.handed], ["em5-y"])

    def test_with_no_live_holder_of_its_kind_it_is_said_never_made_a_step(self):
        self.board = {"gt1-x": {"status": "superseded by CLEANUP-PLAN"}, "cn1-z": {"status": "in progress"}}
        self.rows("gt1-x", {"redone": "launch", "fault": "its own", "kind": "relaunch: its session ended min after start"},
                  {"redone": "launch", "fault": "its own", "kind": "relaunch: its session ended min after start"})
        self.mark("its own: form", "cn1-z")
        out = self.raise_()
        self.assertEqual(len(out), 1)
        self.assertIn("error", out[0])
        self.assertEqual(self.handed, [])

class I1(Root):
    """I1: a cause hit twice whose mark points at a step not on the board is raised again, to a step that is."""

    def test_I1_a_mark_to_a_lost_local_post_is_raised_again_to_a_step_on_the_board(self):
        self.board = {"cl92-a": {"status": "in progress"}}
        self.rows("cl92-a", {"why": STALE, "fault": "the orchestrator", "kind": "stale board copy"},
                  {"why": STALE, "fault": "the orchestrator", "kind": "stale board copy"})
        self.mark("the orchestrator: stale board copy", "rd-stale-boa-redo-twice-the-orchestrator-stale-board")
        out = self.raise_()
        self.assertEqual([(x.get("cause"), x.get("post")) for x in out],
                         [("the orchestrator: stale board copy", "cl92-a")], out)
        self.assertEqual([p for p, _ in self.handed], ["cl92-a"])
        designed = kit._redo._redo_designed(self.d)
        self.assertEqual(designed["the orchestrator: stale board copy"], "cl92-a")

    def test_stress_I1_held_marks_merge_branches_and_web_sends(self):
        """A mark at a HELD post (rd-relaunch-..., held for D6) counts for nothing; an open hitter wins over a landed one;
        a merge branch is nobody, the step its refusal names is; on the web each hand says how it reaches the board."""
        self.board = {"rd-relaunch-x": {"status": "held: D6, a problem goes back to the step that has it"},
                      "cl16-a": {"status": "in progress"}, "cl67-b": {"status": "merged"},
                      "lw1-one-board-write-per": {"status": "in progress"}}
        rel = {"redone": "launch", "fault": "the kit", "kind": "relaunch: the part s session ended before done",
               "why": "the part's session ended before done"}
        self.rows("cl16-a", rel)
        self.rows("cl67-b", rel)
        self.mark("the kit: relaunch: the part s session ended before done", "rd-relaunch-x")
        carry = "pre-push: REFUSED: branch merge-all carries step LW1's unlanded work (`lw1-one-board-write-per`, branch lw1)"
        self.rows("merge-all", {"why": carry, "redone": "push"}, {"why": carry, "redone": "push"})
        out = {x["cause"]: x for x in self.raise_(artifact=True)}
        self.assertEqual(out["the kit: relaunch: the part s session ended before done"]["post"], "cl16-a",
                         "the open step, not the merged one that hit it last")
        self.assertEqual(out["another step: branch carries another step"]["post"], "lw1-one-board-write-per")
        for x in out.values():
            self.assertEqual(x["send"], "python3 -I .kit/kit.py artifact post %s" % x["post"])
        self.assertEqual(self.raise_(), [], "handed once: not again")
        self.assertNotIn("merge-all", [p for p, _ in self.handed])


class I2(Root):
    """I2: a refused board write is its own kind, never a conflict with the trunk, new rows and old ones alike."""

    def test_I2_a_refused_batch_is_a_board_write_not_a_trunk_conflict(self):
        self.assertEqual(kit._redo.redo_kind(BATCH), kit._posts.BOARD_WRITE_REFUSED)
        self.assertEqual(kit._redo.redo_fault(BATCH), "another step")
        self.assertEqual(kit._redo.redo_kind(TRUNK), "conflict with the trunk")
        self.assertEqual(kit._redo.redo_kind(STALE), "stale board copy")
        self.assertEqual(kit._redo.redo_fault(STALE), "the orchestrator")
        self.assertIn("batch", kit._posts.BOARD_WRITE_REFUSED, "the goal test reads a refused batch by its kind")

    def test_stress_I2_old_rows_reclassified_in_place_and_labels_beat_their_detail(self):
        """The rows main already holds: a batch filed as a trunk conflict, a stale copy filed as a trunk conflict, and
        'pieces still open' whose piece text quotes a conflict: reclassify rewrites them; a relaunch row is kept."""
        piece = "pieces still open: 5. Goal test says works for CL83 (a merge that conflicts), done."
        self.rows("g2f-x", {"why": BATCH, "fault": "another step", "kind": "conflict with the trunk"},
                  {"why": STALE, "fault": "another step", "kind": "conflict with the trunk"},
                  {"why": piece, "fault": "another step", "kind": "conflict with the trunk"},
                  {"why": TRUNK, "fault": "another step", "kind": "conflict with the trunk"},
                  {"redone": "launch", "why": "the part's session ended before done", "fault": "the kit",
                   "kind": "relaunch: the part s session ended before done"},
                  {"redone": "watch", "why": "OW1: watch `x` passed 0 of 1 sessions (pass mark 3)", "fault": "its own",
                   "kind": "watch failed"})
        self.assertEqual(kit._redo.redo_reclassify(self.d), {"g2f-x.jsonl": 3})
        got = [(r["fault"], r["kind"]) for r in kit._redo.redo_rows(self.d)]
        self.assertEqual(got, [("another step", kit._posts.BOARD_WRITE_REFUSED), ("the orchestrator", "stale board copy"),
                               ("its own", "pieces still open"), ("another step", "conflict with the trunk"),
                               ("the kit", "relaunch: the part s session ended before done"),
                               ("its own", "watch failed")])
        self.assertEqual(kit._redo.redo_reclassify(self.d), {}, "a second run changes nothing")


class I3(Root):
    """I3: a cause handed to a step on the board is not handed again."""

    def test_I3_a_mark_on_the_board_holds(self):
        # landed after its rows: nothing came back since (rows after it are D27's class fix, test_d27_class_fix)
        self.board = {"m15-a": {"status": "merged", "landed_at": "2026-12-02T00:00:00Z"}, "cl89-b": {"status": "in progress"}}
        self.rows("cl89-b", {"why": BATCH}, {"why": BATCH})
        self.mark("another step: " + kit._posts.BOARD_WRITE_REFUSED, "m15-a")
        self.assertEqual(self.raise_(), [])
        self.assertEqual(self.handed, [])

    def test_stress_I3_unclassified_rows_still_find_their_mark(self):
        """Rows logged under the old kind count under the new one at read time, so they meet the new kind's mark and
        are not handed a second time under the old name."""
        self.board = {"m15-a": {"status": "in progress"}}
        self.rows("m15-a", {"why": BATCH, "kind": "conflict with the trunk"}, {"why": BATCH, "kind": "conflict with the trunk"})
        self.mark("another step: " + kit._posts.BOARD_WRITE_REFUSED, "m15-a")
        self.assertEqual(self.raise_(), [])
        causes = [c["cause"] for c in kit._redo.redo_causes(self.d)]
        self.assertEqual(causes, ["another step: " + kit._posts.BOARD_WRITE_REFUSED])


class I5(unittest.TestCase):
    """I5 [goal]: on this repo's real redo log and its board copy, every cause hit twice has a step on the board and no
    refused board write is filed under another kind (the goal test's own count, scripts/archive/g2_goal_tests.py)."""

    def real(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "archive"))
        import g2_goal_tests as g2
        rows, designed = [], []
        # the log as this commit holds it, never the working copy that this machine's sessions append to (D20)
        names = subprocess.run(["git", "ls-tree", "--name-only", "HEAD", ".board/memory/redo/"], cwd=ROOT,
                               capture_output=True, text=True, check=True).stdout.split()
        for f in sorted(names):
            if f.endswith(".jsonl"):
                text = subprocess.run(["git", "show", "HEAD:" + f], cwd=ROOT, capture_output=True, text=True,
                                      check=True).stdout
                (designed if os.path.basename(f) == "_designed.jsonl" else rows).extend(
                    json.loads(x) for x in text.splitlines() if x.strip())
        import argparse     # the board as the kit reads it (board.db + git copy, D4), not a stale board.db alone (as cu1, 6ac4675ff)
        posts, _ = kit._compact._load_board_docs(kit._config_sync.mirror_dir(argparse.Namespace(mirror=None)))
        return g2, g2.World(redo=rows, designed=designed, posts=posts)

    def test_I5_goal_cl89_works_on_the_real_log(self):
        g2, w = self.real()
        if not w.posts:
            self.skipTest("no board copy in this checkout (.kit/board_data/board.db)")
        r = g2.goal_cl89(w)
        self.assertEqual(r["verdict"], g2.WORKS, r)

    def test_stress_I5_no_row_of_the_real_log_is_a_batch_filed_elsewhere(self):
        g2, w = self.real()
        wrong = [r for r in w.redo if g2.BATCH.search(str(r.get("why") or "")) and "batch" not in str(r.get("kind") or "")
                 and r.get("kind") != kit._posts.BOARD_WRITE_REFUSED]
        self.assertEqual(wrong, [])
        stale = [r for r in w.redo if r.get("why") and kit._redo.redo_classify(r) != r]
        self.assertEqual(stale, [], "every row is classified as the kit names it now")


if __name__ == "__main__":
    unittest.main()
