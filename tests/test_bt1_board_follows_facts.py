"""BT1: the board never lies: a post's status follows the facts, written by the kit as they happen.

The owner, 2026-12-05 (chat): "The board needs to reflect the current state of work, otherwise what does the board
serve? [...] The board should not be slowing down the work, the board should not be limiting the work, the board should
not be lying either." On that day 17 steps whose work was on main still read "in progress", the queue counted them as
running and refused EM3 and IA2. Now: work on the trunk (any way) -> "complete: landed at <commit>"; a session dead with
its work not on the trunk -> "stalled: ..." naming its branch; a live session -> "in progress". The queue reads that.
I8 runs it on the live board's copy against this repo's origin/main.
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
import kit  # noqa: E402

BOARD_DB = os.path.join(ROOT, ".kit", "board_data", "board.db")
CREATED = "2026-01-01T00:00:00Z"            # every fixture commit is made after the post


def load_gate():
    spec = importlib.util.spec_from_file_location("bt1_post_gate", os.path.join(ROOT, "kit", "board", "post_gate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = load_gate()


def git(root, *a):
    return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60)


class Repo:
    """A throwaway repo with an origin: main, plus helpers to make a step branch."""

    def __init__(self):
        self.d = tempfile.mkdtemp(prefix="bt1-")
        self.origin, self.w = os.path.join(self.d, "o.git"), os.path.join(self.d, "w")
        git(self.d, "init", "-q", "--bare", self.origin)
        git(self.d, "clone", "-q", self.origin, self.w)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            git(self.w, "config", k, v)
        self.commit("base.txt", "base")
        git(self.w, "branch", "-M", "main")
        self.push("main")

    def commit(self, f, msg):
        with open(os.path.join(self.w, f), "a") as fh:
            fh.write(msg + "\n")
        git(self.w, "add", f)
        git(self.w, "commit", "-q", "-m", msg)
        return self.head()

    def head(self):
        return git(self.w, "rev-parse", "HEAD").stdout.strip()

    def push(self, br):
        git(self.w, "push", "-q", "-f", "origin", br)
        git(self.w, "fetch", "-q", "origin")

    def branch(self, name, *msgs, base="main"):
        git(self.w, "checkout", "-q", "-B", name, base)
        for m in msgs:
            self.commit(name + ".txt", m)
        self.push(name)
        tip = self.head()
        git(self.w, "checkout", "-q", "main")
        return tip

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


def ago(mins):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ")


def step(**kw):
    p = {"part": "S1", "train": "t", "title": "a step", "status": "in progress", "session_id": "loc-1",
         "created_at": CREATED, "branch": "step"}
    p.update(kw)
    return p


class Facts(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.writes = []
        kit._MERGES.clear()
        self.patches = [mock.patch.object(kit, "ROOT", self.r.w),
                        mock.patch.object(kit, "_post_gate", return_value=GATE),
                        mock.patch.object(kit, "_kit_config", return_value={}),
                        mock.patch.object(kit, "artifact_url", return_value=""),
                        mock.patch.object(kit, "_board_write", side_effect=lambda *a, **k: self.writes.append((a, k)) or True)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        kit._MERGES.clear()
        self.r.close()

    def follow(self, posts, alive=frozenset(), record=None):
        return kit.follow_facts(posts, alive=set(alive) if alive is not None else None, record=record)

    # I1: squashed into another step by an integration
    def test_I1_a_squashed_integration_reads_complete_landed_with_its_commit(self):
        self.r.branch("step", "work 1", "work 2")
        sq = self.r.commit("squash.txt", "IA1: squash S1 in")
        self.r.push("main")
        posts = {"s1": step(integrated={"state": "on the trunk", "commit": sq, "by": "ia1"})}
        ch = self.follow(posts, alive={"loc-1"})        # even with its session alive: the work is in
        self.assertEqual(posts["s1"]["status"], kit.LANDED_STATUS + sq[:9])
        self.assertEqual(posts["s1"]["landed"], sq)
        self.assertEqual(kit.step_state(posts["s1"]), "done")
        self.assertEqual(ch[0]["state"], "landed")
        (a, k), = self.writes
        self.assertEqual(a[:3], ("update", "posts", "s1"))
        self.assertEqual(k["env"]["KIT_ACTOR"], kit.LANDED_ACTOR)     # no session owns the kit's word
        self.assertIsNone(GATE.check_proof("s1", dict(step(), **a[3]), step()))   # the gate takes it, no proof

    def test_stress_I1_an_integrated_commit_the_trunk_lacks_is_not_landed(self):
        side = self.r.branch("side", "a history origin/main never got")     # GT1/LW1 on 2026-12-05
        self.r.branch("step", "work")
        posts = {"s1": step(integrated={"state": "on the trunk", "commit": side, "by": "ia1"})}
        self.follow(posts)                              # session dead
        self.assertTrue(posts["s1"]["status"].startswith(kit.STALLED_STATUS), posts["s1"]["status"])
        self.assertIn("branch step", posts["s1"]["status"])
        self.assertNotIn("landed", {k for k, v in posts["s1"].items() if v})

    # I2: merged by hand
    def test_I2_a_hand_merged_branch_reads_complete_at_its_tip(self):
        tip = self.r.branch("step", "work")
        git(self.r.w, "merge", "-q", "--ff-only", "step")
        self.r.push("main")
        posts = {"s1": step(checkpoint={"sha": tip, "at": "2026-01-02T00:00:00Z"})}
        self.follow(posts)
        self.assertEqual(posts["s1"]["status"], kit.LANDED_STATUS + tip[:9])

    def test_stress_I2_a_no_ff_merge_naming_the_branch_counts_with_no_stamp_at_all(self):
        m = self.r.branch("step", "work")              # the merged commit: its branch's tip, as landed_on_trunk says
        git(self.r.w, "merge", "-q", "--no-ff", "-m", "Merge branch 'step'", "step")
        self.r.commit("later.txt", "the trunk moves on")
        self.r.push("main")
        git(self.r.w, "push", "-q", "origin", "--delete", "step")     # its branch gone: only the merge says it
        git(self.r.w, "branch", "-q", "-D", "step")
        git(self.r.w, "fetch", "-q", "--prune", "origin")
        posts = {"s1": step()}
        self.follow(posts)
        self.assertEqual(posts["s1"]["status"], kit.LANDED_STATUS + m[:9])

    def test_stress_I2_a_branch_at_another_step_s_trunk_commit_with_its_own_checkpoint_elsewhere_is_not_landed(self):
        mine = self.r.branch("mine", "unpushed work of its own")       # RED-BOARD-TOKEN on 2026-12-05
        other = self.r.commit("other.txt", "Land SW2")
        self.r.push("main")
        self.r.branch("step")                                          # its branch points at SW2's land
        posts = {"s1": step(checkpoint={"sha": mine})}
        self.assertEqual(kit.trunk_fact(posts["s1"]), ("", "its checkpoint %s is not on the trunk" % mine[:9]))
        self.follow(posts)
        self.assertTrue(posts["s1"]["status"].startswith("stalled"), posts["s1"]["status"])
        self.assertNotEqual(posts["s1"].get("landed"), other)

    def test_stress_I1_a_held_step_whose_work_is_on_the_trunk_reads_complete(self):
        tip = self.r.branch("step", "work")                            # CL8 on 2026-12-05, found by orchestrator 9
        git(self.r.w, "merge", "-q", "--ff-only", "step")
        self.r.push("main")
        posts = {"s1": step(status="held: waits for X", checkpoint={"sha": tip}),
                 "s2": step(part="S2", branch="s2", status="held: the owner decides")}
        self.r.branch("s2", "unlanded")
        self.follow(posts)
        self.assertEqual(posts["s1"]["status"], kit.LANDED_STATUS + tip[:9])
        self.assertEqual(posts["s2"]["status"], "held: the owner decides")        # held and not landed: untouched

    # I3: dead session, work on its branch
    def test_I3_a_dead_session_reads_stalled_with_its_branch_and_the_queue_offers_it(self):
        tip = self.r.branch("step", "work")
        posts = {"s1": step(checkpoint={"sha": tip, "at": "2026-01-02T00:00:00Z"}),
                 "s2": step(part="S2", branch="s2", session_id="loc-2", heartbeat=kit._now_z())}
        before = {r["id"]: r["running"] for r in kit.queue_rank(posts, modules={})}
        self.assertTrue(before["s1"])                  # the lie this step removes
        self.follow(posts, alive={"loc-2"})
        st = posts["s1"]["status"]
        self.assertTrue(st.startswith("stalled: its session ended"), st)
        self.assertIn("branch step", st)
        self.assertIn(tip[:9], st)
        rows = {r["id"]: r for r in kit.queue_rank(posts, modules={})}
        self.assertFalse(rows["s1"]["running"])
        self.assertTrue(rows["s2"]["running"])
        self.assertTrue(rows["s1"]["can_start"] or rows["s1"]["waits"])  # offered again: relaunch from its branch

    def test_stress_I3_a_web_session_the_record_says_failed_reads_stalled(self):
        self.r.branch("step", "work")
        rec = {"at": kit._now_z(), "sessions": {"session_X": {"bucket": "failed"}}}
        posts = {"s1": step(session_id="session_X", heartbeat=ago(45))}      # quiet 45 min, and the record says failed
        self.follow(posts, alive=None, record=rec)
        self.assertTrue(posts["s1"]["status"].startswith("stalled: its session ended"), posts["s1"]["status"])
        lines = "\n".join(kit.queue_lines(posts, modules={}))
        self.assertNotIn("[running]", lines)

    # I4: a stalled step whose session comes back
    def test_I4_a_stalled_step_whose_part_writes_again_reads_in_progress(self):
        self.r.branch("step", "work")
        posts = {"s1": step(status="stalled: its session ended", session_id="session_Y", heartbeat=kit._now_z())}
        self.follow(posts, alive=None, record=None)
        self.assertEqual(posts["s1"]["status"], "in progress")
        self.assertEqual(kit.step_state(posts["s1"]), "running")

    def test_stress_I4_a_quiet_web_part_under_two_hours_is_not_declared_dead(self):
        self.r.branch("step", "work")
        hb = ago(kit.STALL_MIN - 20)
        posts = {"s1": step(session_id="session_Z", heartbeat=hb)}
        ch = self.follow(posts, alive=None, record=None)
        self.assertEqual(ch, [])                        # unknown and recent: left in progress, nothing written
        self.assertEqual(posts["s1"]["status"], "in progress")
        posts["s1"]["heartbeat"] = ago(kit.STALL_MIN + 5)
        self.follow(posts, alive=None, record=None)
        self.assertTrue(posts["s1"]["status"].startswith("stalled: no sign of its session"), posts["s1"]["status"])

    # I5 [outside]: a just-launched step at the trunk's prompt commit
    def test_I5_a_new_branch_at_the_trunk_prompt_commit_is_not_complete(self):
        pc = self.r.commit("docs.txt", "prompt(S1): generated from post s1")
        self.r.push("main")
        self.r.branch("step")                          # launched: its branch is the trunk's tip
        posts = {"s1": step(landed=pc, heartbeat=kit._now_z(), session_id="session_N")}
        ch = self.follow(posts, alive=None)
        self.assertEqual(posts["s1"]["status"], "in progress")
        self.assertEqual(posts["s1"]["landed"], "")     # BT1's own launch stamp: cleared
        self.assertIn("cleared", ch[0]["to"])
        self.assertEqual(kit.landed_on_trunk("step", "", posts["s1"]), ("", []))

    def test_stress_I5_a_branch_at_a_trunk_commit_older_than_the_post_is_not_its_work(self):
        old = self.r.head()                             # made before the post: not the step's
        self.r.branch("step")
        posts = {"s1": step(created_at="2999-01-01T00:00:00Z", checkpoint={"sha": old}, heartbeat=kit._now_z(),
                            session_id="session_N")}
        self.follow(posts, alive=None)
        self.assertEqual(posts["s1"]["status"], "in progress")
        self.assertEqual(kit.trunk_fact(posts["s1"])[0], "")

    # I6: landed once, newer work on its branch
    def test_I6_landed_once_with_newer_work_follows_its_session(self):
        first = self.r.branch("step", "work 1")
        git(self.r.w, "merge", "-q", "--ff-only", "step")
        self.r.push("main")
        self.r.branch("step", "work 2", base="step")
        posts = {"s1": step(landed=first, heartbeat=kit._now_z(), session_id="session_E")}
        self.follow(posts, alive=None)
        self.assertEqual(posts["s1"]["status"], "in progress")
        self.assertEqual(kit.step_state(posts["s1"]), "running")

    def test_stress_I6_landed_once_newer_work_and_a_dead_session_is_stalled_not_complete(self):
        first = self.r.branch("step", "work 1")
        git(self.r.w, "merge", "-q", "--ff-only", "step")
        self.r.push("main")
        self.r.branch("step", "work 2", base="step")
        posts = {"s1": step(landed=first)}
        self.follow(posts)
        st = posts["s1"]["status"]
        self.assertTrue(st.startswith("stalled"), st)
        self.assertIn("1 commit(s) not on the trunk", st)


class Gate(unittest.TestCase):
    # I7: the kit's word passes the gate only with its commit
    def test_I7_complete_landed_needs_its_landed_commit_not_a_proof(self):
        old = step()
        self.assertIsNone(GATE.check_proof("s1", dict(old, status="complete: landed at abc123456", landed="abc123456"), old))
        why = GATE.check_proof("s1", dict(old, status="complete: landed at abc123456"), old)
        self.assertIn("landed", why or "")

    def test_stress_I7_plain_complete_with_a_landed_commit_still_needs_done(self):
        old = step()
        self.assertIsNotNone(GATE.check_proof("s1", dict(old, status="complete", landed="abc"), old))
        self.assertIsNotNone(GATE.check_proof("s1", dict(old, status="Complete: Landed at x"), old))


def board_posts():
    if not os.path.isfile(BOARD_DB):
        return {}
    con = sqlite3.connect("file:%s?mode=ro" % BOARD_DB, uri=True)
    try:
        rows = con.execute("select doc_id, data from docs where collection='posts'").fetchall()
    finally:
        con.close()
    return {pid: json.loads(d) for pid, d in rows}


class Goal(unittest.TestCase):
    """I8 [goal]: the live board's copy against this repo's origin/main, nothing written."""

    def setUp(self):
        self.posts = board_posts()
        if not self.posts:
            self.skipTest("no copy of the live board in this checkout")
        kit._MERGES.clear()
        self.p = mock.patch.object(kit, "_board_write", side_effect=AssertionError("the goal test writes nothing"))
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_I8_goal_no_post_left_in_progress_has_its_work_on_the_trunk(self):
        kit.follow_facts(self.posts, alive=None, write=False)
        tref = kit._trunk_ref()
        left = [pid for pid, p in self.posts.items() if not pid.startswith("_") and isinstance(p, dict)
                and kit.step_state(p) == "running"
                and kit.integration_state(p, tref)["state"] == "on the trunk"]
        self.assertEqual(left, [], "in progress yet on the trunk: %s" % left)

    def test_stress_I8_goal_the_queue_lists_no_dead_session_as_running(self):
        kit.follow_facts(self.posts, alive=None, write=False)
        for r in kit.queue_rank(self.posts, modules={}):
            if r["running"]:
                f = kit.post_fact(self.posts[r["id"]], alive=None)
                self.assertEqual(f["state"], "running", "%s counted running: %s" % (r["id"], f))


if __name__ == "__main__":
    unittest.main()
