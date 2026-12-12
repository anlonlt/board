"""IA1: every step that was being done is on the trunk, finished against its own post, or said why not.

The owner, 2026-12-04 21:00: "All the parts that were being done, I literally asked Orchestrator 7 or 6 to integrate all
of them. Why are you leaving parts out?" `kit.py integrated` says where each step stands against a ref: on it (the
commit its post names is in the ref, and its branch holds nothing newer the ref lacks), superseded or missing (with the
reason on its post), else "left out". I6 runs it on a board of its own: the live board's rows change with every step
(D21C: a step that moved on turned this suite red), so it never reads them.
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
import kit  # noqa: E402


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
    "test_I4_lw1_draft_and_its_tests_are_in_this_history": ("full_history",),
    "test_stress_I4_lw1_branch_holds_nothing_the_trunk_lacks": ("full_history",),
}


def git(root, *a):
    return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60)


def board_db(path, posts):
    """A board copy of its own: the docs table the kit reads, holding `posts`."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, version INTEGER, data TEXT, updated_at TEXT)")
    for pid, p in posts.items():
        con.execute("INSERT INTO docs VALUES ('posts', ?, 1, ?, '2026-12-12T00:00:00Z')", (pid, json.dumps(p)))
    con.commit()
    con.close()
    return path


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
        self.assertEqual((r["state"], r["commit"]), ("left out", self.r.landed))
        self.assertTrue(r["why"], "left out without a reason")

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


class I6Goal(Fixture):
    """His goal, on a board of its own: of the steps listed, the one whose branch holds work the trunk lacks is left
    out and named; one on the trunk and one said why are not; a step not on the board is left out."""

    def posts(self):
        git(self.r.w, "checkout", "-q", "-b", "done-step")
        self.r.commit("done.txt", "landed work")
        done = self.r.head()
        git(self.r.w, "checkout", "-q", "main")
        git(self.r.w, "merge", "-q", "done-step")
        return {"p-on": {"part": "S1", "branch": "done-step", "landed": done},
                "p-out": {"part": "S2", "branch": "step", "landed": self.r.landed},
                "p-said": {"part": "S3", "integrated": {"state": "missing", "why": "its work was redone elsewhere"}}}

    def test_I6_goal_no_listed_step_is_left_out_on_the_live_board(self):
        posts = self.posts()
        rows = kit._board_facts.integration_report(sorted(posts) + ["p-gone"], posts, "HEAD", root=self.r.w)
        by = {r["post"]: r["state"] for r in rows}
        self.assertEqual(by, {"p-on": "on the trunk", "p-out": "left out", "p-said": "missing", "p-gone": "left out"})
        self.assertTrue(all(r["why"] for r in rows if r["state"] != "on the trunk"), rows)

    def test_stress_I6_goal_the_command_exits_1_naming_a_step_left_out(self):
        """From the command line, on this repo's own history and a board copy of its own: a step on HEAD passes, one
        whose commit HEAD lacks and one not on the board make it exit 1, each named."""
        head = git(ROOT, "rev-parse", "HEAD").stdout.strip()
        on = {"state": "on the trunk", "commit": head, "by": "IA1"}     # RA1 clears a landed stamp with no commit of its own
        db = board_db(os.path.join(self.r.d, "board.db"), {"p-on": {"part": "S1", "integrated": on},
                                                           "p-out": {"part": "S2", "landed": "0" * 40}})
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "integrated", "--db", db,
                            "--ref", "HEAD~0", "p-on", "p-out", "no-such-step-ia1"],
                           capture_output=True, text=True, timeout=300, cwd=ROOT)
        self.assertEqual(r.returncode, 1, r.stdout[-500:] + r.stderr[-500:])
        self.assertIn("p-out", r.stdout)
        self.assertIn("no-such-step-ia1", r.stdout)
        ok = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "integrated", "--db", db,
                             "--ref", "HEAD~0", "p-on"], capture_output=True, text=True, timeout=300, cwd=ROOT)
        self.assertEqual(ok.returncode, 0, ok.stdout[-500:] + ok.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
