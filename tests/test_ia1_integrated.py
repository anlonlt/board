"""IA1: every step that was being done is on the trunk, finished against its own post, or said why not.

The owner, 2026-12-04 21:00: "All the parts that were being done, I literally asked Orchestrator 7 or 6 to integrate all
of them. Why are you leaving parts out?" `kit.py integrated` says where each step stands against a ref: on it (the
commit its post names is in the ref, and its branch holds nothing newer the ref lacks), superseded or missing (with the
reason on its post), else "left out". I6 runs it on the live board's copy and this repo's real history.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import shutil
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
import kit  # noqa: E402

BOARD_DB = os.path.join(ROOT, ".kit", "board_data", "board.db")

# The task's list (2026-12-04 21:05): post -> the branch it named. 7 had commits ahead of main, 9 none, LW1 an old
# branch of 331 commits, CL93 and CL59 no branch on origin.
AHEAD = {
    "qu1-the-queue-orders-and-runs-steps-by-map-m": "QU1", "of1-the-orchestrator-s-commands-do-not-fail": "OF1",
    "em6-the-swear-filter-keeps-the-sentence-whol": "EM6", "rg2-the-cut-resume-guard-applies-only-to-a-s": "RG2",
    "ms1-every-number-in-the-kit-names-its-measur": "MS1", "dy1-features-hold-on-growing-real-data-resum": "DY1",
    "rf1-the-redo-log-blames-the-right-side-and-n": "RF1",
}
ZERO = ("lg3-a-part-iterating-on-done-is-never-stoppe", "lg2-kit-py-loop-honours-board-url-and-the-tr",
        "bd2-receive-seeds-a-fresh-server-from-the-re", "gt1-goal-test-finds-a-case-s-tests-when-they",
        "gt2-goal-test-counts-a-git-subprocess-on-thi", "ls2-redo-counts-come-just-in-time-not-at-the",
        "sw2-a-part-s-change-reaches-the-commands-ind", "sw3-memory-ledger-and-rules-that-name-what-a")
LW1 = "lw1-one-board-write-per-launch-and-per-new-s"
LW1_DRAFT = "fcad45aceeb05d77f2db7217d3e71daac719b0de"
CL93 = "cl93-a-hand-over-moves-the-outgoing-orchestra"
CL59 = "cl59-a-part-pushes-only-its-own-post-a-pull-n"
CL59_FOLD = "37f55ab8dee0f385510341bc4dfe64b9aea903e5"
ALL = tuple(AHEAD) + ZERO + (LW1, CL93, CL59)


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I6_goal_no_listed_step_is_left_out_on_the_live_board": ("board_copy",),
    "test_stress_I6_goal_the_command_exits_1_naming_a_step_left_out": ("board_copy",),
}


def git(root, *a):
    return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60)


def board_posts():
    """The live board's copy (posts), {} when this checkout has none (DY1: the test holds whatever data there is)."""
    if not os.path.isfile(BOARD_DB):
        return {}
    con = sqlite3.connect("file:%s?mode=ro" % BOARD_DB, uri=True)
    try:
        rows = con.execute("select doc_id, data from docs where collection='posts'").fetchall()
    finally:
        con.close()
    return {pid: json.loads(d) for pid, d in rows}


class Repo:
    """A throwaway repo with an origin: main, and a step branch with work main lacks."""

    def __init__(self):
        self.d = tempfile.mkdtemp(prefix="ia1-")
        self.origin, self.w = os.path.join(self.d, "o.git"), os.path.join(self.d, "w")
        git(self.d, "init", "-q", "--bare", self.origin)
        git(self.d, "clone", "-q", self.origin, self.w)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            git(self.w, "config", k, v)
        self.commit("base.txt", "base")
        git(self.w, "branch", "-M", "main")
        git(self.w, "push", "-q", "origin", "main")
        self.landed = self.head()
        git(self.w, "checkout", "-q", "-b", "step")
        self.commit("step.txt", "newer work")
        git(self.w, "push", "-q", "origin", "step")
        self.tip = self.head()
        git(self.w, "checkout", "-q", "main")
        git(self.w, "fetch", "-q", "origin")

    def commit(self, f, text):
        with open(os.path.join(self.w, f), "w") as fh:
            fh.write(text)
        git(self.w, "add", f)
        git(self.w, "commit", "-q", "-m", text)

    def head(self):
        return git(self.w, "rev-parse", "HEAD").stdout.strip()

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.addCleanup(self.r.close)

    def state(self, p):
        return kit._board_facts.integration_state(p, "HEAD", root=self.r.w)


class I1BranchWork(Fixture):
    def test_I1_a_squashed_integration_names_its_commit_and_is_on_the_trunk(self):
        git(self.r.w, "merge", "-q", "--squash", "origin/step")
        git(self.r.w, "commit", "-q", "-m", "IA1: integrate STEP, squashed")
        sq = self.r.head()
        p = {"part": "S1", "branch": "step", "landed": self.r.landed, "integrated": {"state": "on the trunk", "commit": sq}}
        self.assertEqual(self.state(p)["state"], "on the trunk")
        self.assertTrue(os.path.isfile(os.path.join(self.r.w, "step.txt")))

    def test_stress_I1_landed_once_with_newer_work_on_its_branch_is_left_out(self):
        p = {"part": "S1", "branch": "step", "landed": self.r.landed}      # its old landing is in main: not enough
        r = self.state(p)
        self.assertEqual(r["state"], "left out")
        self.assertIn("1 commit(s) not in HEAD", r["why"])

    def test_stress_I1_a_launch_prompt_is_never_logged_as_the_owner_s_correction(self):
        sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
        import observe_rules as sig
        p = ("Your prompt follows; first commit it to docs/prompts/em6-the-swear-filter-keeps-the-sentence-whol.md on your "
             "branch. You keep doing the wrong thing, why did you push it")
        s = {"turn": 3}                                                    # NR1: after a message of the session
        self.assertFalse(sig.owner_turn(p, {}, s))
        self.assertTrue(sig.owner_turn("You keep doing the wrong thing, why did you push it", {}, s))


class I2AlreadyOnMain(Fixture):
    def test_I2_a_step_0_ahead_reads_on_the_trunk_by_its_landed_commit(self):
        git(self.r.w, "merge", "-q", "origin/step")
        p = {"part": "S2", "branch": "step", "landed": self.r.tip}
        r = self.state(p)
        self.assertEqual((r["state"], r["commit"]), ("on the trunk", self.r.tip))

    def test_stress_I2_a_landed_commit_the_ref_lacks_or_unknown_is_left_out(self):
        self.assertEqual(self.state({"part": "S2", "landed": self.r.tip})["state"], "left out")
        self.assertEqual(self.state({"part": "S2", "landed": "0" * 40})["state"], "left out")
        self.assertEqual(self.state({"part": "S2"})["state"], "left out")


class I3SaidWhy(Fixture):
    def test_I3_missing_or_superseded_with_a_reason_is_said_not_left_out(self):
        for st in ("missing", "superseded"):
            r = self.state({"part": "S3", "integrated": {"state": st, "why": "no commit on any branch"}})
            self.assertEqual((r["state"], r["why"]), (st, "no commit on any branch"))

    def test_stress_I3_a_mark_with_no_reason_is_refused_and_reads_left_out(self):
        self.assertEqual(self.state({"part": "S3", "integrated": {"state": "missing", "why": " "}})["state"], "left out")
        with mock.patch.object(kit._steps, "_all_posts", return_value={"p": {"part": "S3"}}), \
                mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("refused before any write")):
            ok, txt = kit._board_facts.integrated_write("p", "IA1", "missing", why="")
            self.assertFalse(ok)
            self.assertIn("says why", txt)
            ok, txt = kit._board_facts.integrated_write("p", "IA1", "on the trunk", commit="0" * 40)
            self.assertFalse(ok)
            ok, txt = kit._board_facts.integrated_write("p", "IA1", "gone", why="x")
            self.assertFalse(ok)


class I4OldBranch(unittest.TestCase):
    """LW1: never merged whole by this pass; its draft (fcad45ac) and its tests are on the trunk, and its branch holds
    nothing the trunk lacks (it read 331 ahead in the task's count of 21:05; fetched whole it is 0 ahead)."""

    def test_I4_lw1_draft_and_its_tests_are_in_this_history(self):
        self.assertEqual(git(ROOT, "merge-base", "--is-ancestor", LW1_DRAFT, "HEAD").returncode, 0)
        for t in ("tests/test_launch.py", "tests/test_cl91_no_sync_layer.py"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, t)), t)

    def test_stress_I4_lw1_branch_holds_nothing_the_trunk_lacks(self):
        tip = git(ROOT, "rev-parse", "-q", "--verify", "refs/remotes/origin/lw1^{commit}").stdout.strip()
        if not tip:
            self.skipTest("origin/lw1 is not fetched here (landed and dropped)")
        self.assertEqual(git(ROOT, "rev-list", "--count", tip, "^HEAD").stdout.strip(), "0")
        p = {"part": "LW1", "branch": "lw1", "landed": tip}
        self.assertEqual(kit._board_facts.integration_state(p, "HEAD", root=ROOT)["state"], "on the trunk")


class I6Goal(unittest.TestCase):
    """His goal on real data: the live board's copy of each step the task listed, against this repo's history."""

    def test_I6_goal_no_listed_step_is_left_out_on_the_live_board(self):
        posts = board_posts()
        present = [p for p in ALL if p in posts]
        if not present:
            self.skipTest("no local copy of the live board here")
        rows = kit._board_facts.integration_report(present, posts, "HEAD", root=ROOT)
        self.assertEqual([(r["post"], r["why"]) for r in rows if r["state"] == "left out"], [])
        by = {r["post"]: r for r in rows}
        for pid in set(AHEAD) & set(present):                    # each integrated by its own commit, never its old landing
            self.assertTrue((posts[pid].get("integrated") or {}).get("commit"), pid)
        if CL93 in by:
            self.assertIn(by[CL93]["state"], ("missing", "superseded", "on the trunk"))
        if CL59 in by:
            self.assertEqual(git(ROOT, "merge-base", "--is-ancestor", CL59_FOLD, "HEAD").returncode, 0)

    def test_stress_I6_goal_the_command_exits_1_naming_a_step_left_out(self):
        posts = board_posts()
        if not posts:
            self.skipTest("no local copy of the live board here")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "integrated", "--db", BOARD_DB,
                            "--ref", "HEAD~0"] + [p for p in ALL if p in posts] + ["no-such-step-ia1"],
                           capture_output=True, text=True, timeout=300, cwd=ROOT)
        self.assertEqual(r.returncode, 1, r.stdout[-500:] + r.stderr[-500:])
        self.assertIn("left out: no-such-step-ia1", r.stdout)


if __name__ == "__main__":
    unittest.main()
