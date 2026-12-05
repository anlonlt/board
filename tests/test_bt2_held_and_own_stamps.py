"""BT2: held steps follow the facts too, and only a step's own work on the trunk lands it.

The train's goal (board-truth): "The board says what git says: every post's status follows the step's own commits on the
trunk, held or not." BT1 left three gaps, found on the live board 2026-12-05: a held post was never read (CL8 stayed held
for days with its work on main); a landed stamp counted though it held none of the step's work (RA1: 8 of 14); the real
board run was never made. Measured here: a web clone starts shallow (326 of 1982 trunk commits), so a stamp there reads
false though it is true: the history is deepened first, or nothing is judged. I6 runs it on the live board's copy.
"""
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
import kit  # noqa: E402
from test_bt1_board_follows_facts import GATE, Repo, board_posts, git  # noqa: E402

CREATED = "2026-01-01T00:00:00Z"


def step(**kw):
    p = {"part": "S1", "train": "t", "title": "a step", "status": "in progress", "session_id": "loc-1",
         "created_at": CREATED, "launched_at": CREATED, "branch": "s1"}
    p.update(kw)
    return p


def fresh_caches():
    for c in (kit._MERGES, kit._LANDED_TRUE, kit._HISTORY, kit._TRUNK_NAMED, kit._STAMPS, kit._TRUNK_LINE):
        c.clear()


class Base(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.writes = []
        fresh_caches()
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
        fresh_caches()
        self.r.close()

    def follow(self, posts, alive=frozenset()):
        return kit.follow_facts(posts, alive=set(alive) if alive is not None else None)

    def merge(self, br, msg=None):
        git(self.r.w, "merge", "-q", "--no-ff", "-m", msg or ("Merge branch '%s'" % br), "origin/" + br)
        self.r.push("main")
        return self.r.head()

    def prompt(self, part="S1"):
        sha = self.r.commit("prompts.txt", "prompt(%s): generated from post s1" % part)
        self.r.push("main")
        return sha


class Held(Base):
    # I1: a held step whose own work is on the trunk reads complete: landed (CL8 at c5fefc19)
    def test_I1_a_held_step_with_its_work_on_the_trunk_reads_landed(self):
        tip = self.r.branch("s1", "S1: the work", "S1: done OK")
        m = self.merge("s1")
        posts = {"s1": step(status="held: waits for the owner's Mac", checkpoint={"sha": tip})}
        ch = self.follow(posts)
        self.assertEqual(kit.step_state(posts["s1"]), "done")
        self.assertTrue(posts["s1"]["status"].startswith(kit.LANDED_STATUS), posts["s1"]["status"])
        self.assertIn(posts["s1"]["landed"], (tip, m))
        self.assertEqual([c["state"] for c in ch], ["landed"])
        (a, k), = self.writes
        self.assertEqual(k["env"]["KIT_ACTOR"], kit.LANDED_ACTOR)
        self.assertIsNone(GATE.check_proof("s1", dict(posts["s1"]), step(status="held: x")))

    def test_stress_I1_a_held_step_whose_branch_is_only_the_trunk_stays_held(self):
        self.prompt()
        git(self.r.w, "branch", "-f", "s1", "main")
        self.r.push("s1")                            # launched, nothing of its own: its tip is the trunk's prompt commit
        posts = {"s1": step(status="held: waits")}
        self.assertEqual(self.follow(posts), [])
        self.assertEqual(posts["s1"]["status"], "held: waits")
        self.assertEqual(self.writes, [])

    # I2: a held step with no own commit on the trunk stays held, a dead session never makes it stalled
    def test_I2_a_held_step_with_work_off_the_trunk_stays_held(self):
        tip = self.r.branch("s1", "S1: half the work")
        posts = {"s1": step(status="held: a false red", checkpoint={"sha": tip}, session_id="gone")}
        self.assertEqual(self.follow(posts, alive=set()), [])
        self.assertEqual(posts["s1"]["status"], "held: a false red")
        self.assertEqual(self.writes, [])

    def test_stress_I2_a_held_step_quiet_for_days_with_no_branch_stays_held(self):
        posts = {"s1": step(status="on hold: the owner decides", branch="", session_id="", launched_at=CREATED)}
        self.assertEqual(self.follow(posts, alive=None), [])
        self.assertEqual(kit.step_state(posts["s1"]), "held")


class Stamps(Base):
    # I3: a stamp holding none of the step's own work is undone, complete posts included
    def test_I3_a_complete_post_stamped_at_its_prompt_commit_is_restamped_at_its_own_work(self):
        pr = self.prompt()
        tip = self.r.branch("s1", "S1: the work", "S1: done OK")
        self.merge("s1")
        posts = {"s1": step(status="complete", landed=pr, proof={"sha": tip})}
        self.assertFalse(kit.stamp_holds_own("s1", posts["s1"], pr))
        ch = self.follow(posts)
        self.assertEqual(posts["s1"]["landed"], tip)
        self.assertEqual(posts["s1"]["status"], "complete")           # his completion stays; only the stamp lied
        self.assertIn("re-set at its own commit", ch[0]["to"])
        (a, k), = self.writes
        self.assertEqual(set(a[3]), {"landed", "landed_by", "landed_at"})
        self.assertIsNone(GATE.check_proof("s1", dict(posts["s1"]), step(status="complete", landed=pr, proof={"sha": tip})))

    def test_stress_I3_a_stamp_at_another_steps_commit_that_mentions_it_is_cleared(self):
        other = self.r.commit("memory.txt", "memory: ledger lines from closing S1, S2")      # M19's on 2026-12-03
        self.r.push("main")
        self.r.branch("s1", "S1: work never merged")
        posts = {"s1": step(status=kit.LANDED_STATUS + other[:9], landed=other)}
        ch = self.follow(posts)
        self.assertEqual(posts["s1"]["landed"], "")
        self.assertTrue(posts["s1"]["status"].startswith(kit.STALLED_STATUS), posts["s1"]["status"])
        self.assertEqual(len(ch), 1)

    # I4: a true landing stamp is kept as written
    def test_I4_a_land_merge_naming_the_step_and_a_merge_holding_its_checkpoint_are_kept(self):
        tip = self.r.branch("s1", "S1: the work")
        land = self.merge("s1", "Land S1 (s1-a-step), reviewed")
        self.r.branch("s2", "S2: other work")
        later = self.merge("s2", "Merge remote-tracking branch 'origin/main' into s2")
        posts = {"s1": step(status="complete", landed=land),
                 "s1b": step(part="S1B", status="complete", landed=later, checkpoint={"sha": tip}, branch="s1")}
        self.assertTrue(kit.stamp_holds_own("s1", posts["s1"], land))
        self.assertTrue(kit.stamp_holds_own("s1b", posts["s1b"], later))   # its history holds the step's checkpoint
        self.assertEqual(self.follow(posts), [])
        self.assertEqual(self.writes, [])

    def test_stress_I4_a_longer_name_is_not_its_own_but_an_integration_squash_is(self):
        p = step(part="LR1", status="complete")
        self.assertFalse(kit.own_subject("RED-LR1-LEAN-RESUME-3: redo piece closed", p))
        self.assertFalse(kit.own_subject("LR1-X: another step", p))
        self.assertTrue(kit.own_subject("LR1: redo log", p))
        self.assertTrue(kit.own_subject("Land LR1 (lr1-...), reviewed", p))
        self.assertTrue(kit.own_subject("checkpoint(lr1-post): saved by the save hook", p, "lr1-post"))
        self.assertFalse(kit.own_subject("checkpoint(lr1-post-2): saved", p, "lr1-post"))
        sq = self.r.commit("sq.txt", "IA1: integrate S1 (a step) from branch s1, squashed")
        self.r.push("main")
        posts = {"s1": step(status=kit.LANDED_STATUS + sq[:9], landed=sq, branch="",
                            integrated={"state": "on the trunk", "commit": sq, "by": "ia1"})}
        self.assertTrue(kit.stamp_holds_own("s1", posts["s1"], sq))
        self.follow(posts)
        self.assertEqual(posts["s1"]["landed"], sq)


class Shallow(Base):
    """I5 [outside]: a web session's clone is shallow: an old commit reads off the trunk though it is on it."""

    def shallow_clone(self):
        tip = self.r.branch("s1", "S1: the work")
        land = self.merge("s1", "Land S1 (s1-a-step), reviewed")
        for i in range(4):
            self.r.commit("later.txt", "later %d" % i)
        self.r.push("main")
        sh = os.path.join(self.r.d, "shallow")
        git(self.r.d, "clone", "-q", "--depth", "1", "-b", "main", "file://" + self.r.origin, sh)
        git(sh, "fetch", "-q", "--depth", "1", "origin", "s1:refs/remotes/origin/s1")
        self.assertEqual(git(sh, "rev-parse", "--is-shallow-repository").stdout.strip(), "true")
        return sh, tip, land

    def test_I5_outside_a_shallow_clone_is_deepened_before_any_stamp_is_judged(self):
        sh, tip, land = self.shallow_clone()
        git(sh, "fetch", "-q", "--depth", "1", "origin", land)        # the stamp's object is here, its history is not
        self.assertNotEqual(git(sh, "merge-base", "--is-ancestor", land, "origin/main").returncode, 0)
        posts = {"s1": step(status="complete", landed=land, checkpoint={"sha": tip})}
        with mock.patch.object(kit, "ROOT", sh):
            fresh_caches()
            ch = kit.follow_facts(posts, alive=set())
        self.assertEqual(git(sh, "rev-parse", "--is-shallow-repository").stdout.strip(), "false")
        self.assertEqual(ch, [])
        self.assertEqual(posts["s1"]["landed"], land)
        self.assertEqual(self.writes, [])

    def test_stress_I5_outside_a_clone_that_cannot_be_deepened_judges_nothing(self):
        sh, tip, land = self.shallow_clone()
        git(sh, "fetch", "-q", "--depth", "1", "origin", land)
        git(sh, "remote", "set-url", "origin", os.path.join(self.r.d, "gone.git"))     # no origin to deepen from
        pr = git(sh, "rev-parse", "origin/main").stdout.strip()
        posts = {"s1": step(status="complete", landed=land, checkpoint={"sha": tip}),
                 "s2": step(part="S2", status="complete", landed=pr, branch="s2")}
        with mock.patch.object(kit, "ROOT", sh):
            fresh_caches()
            self.assertIsNone(kit.landed_stamp_true("s1", posts["s1"]))
            ch = kit.follow_facts(posts, alive=set())
        self.assertEqual(posts["s1"]["landed"], land)
        self.assertEqual(posts["s2"]["landed"], pr)
        self.assertEqual(self.writes, [])
        self.assertEqual([c["part"] for c in ch], ["BT2"])
        self.assertIn("landed stamps not checked", ch[0]["to"])
        self.assertNotIn("ArtifactData", "\n".join(kit.facts_lines(ch)))


class Goal(unittest.TestCase):
    """I6 [goal]: the live board's copy against this repo's origin/main, its whole history, nothing written."""

    def setUp(self):
        self.posts = board_posts()
        if not self.posts:
            self.skipTest("no copy of the live board in this checkout")
        fresh_caches()
        self.patches = [mock.patch.object(kit, "_board_write", side_effect=AssertionError("the goal test writes nothing")),
                        mock.patch.object(kit, "_stamps_save", lambda root=None: None)]
        for p in self.patches:
            p.start()
        full, why = kit.deepen_history()
        if not full:
            self.skipTest(why)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        fresh_caches()

    def steps(self):
        g = kit._post_gate()
        return {pid: p for pid, p in self.posts.items() if not pid.startswith("_") and isinstance(p, dict)
                and not p.get("removed") and g.is_step(p)}

    def test_I6_goal_every_landed_stamp_on_the_board_holds_its_steps_own_work(self):
        bad = [(pid, str(p.get("part")), str(p.get("landed"))[:9]) for pid, p in sorted(self.steps().items())
               if p.get("landed") and kit.stamp_fact(pid, p)]
        self.assertEqual(bad, [], "stamps holding none of the step's own work: %s" % bad)

    def test_stress_I6_goal_no_held_step_has_its_own_work_on_the_trunk(self):
        held = [(pid, kit.trunk_fact(p)) for pid, p in sorted(self.steps().items()) if kit.step_state(p) == "held"]
        landed = [(pid, c[:9], how) for pid, (c, how) in held if c]
        self.assertEqual(landed, [], "held yet on the trunk: %s" % landed)
        changes = [c for c in kit.follow_facts(dict(self.steps()), alive=None, write=False) if c["state"] == "stamp"]
        self.assertEqual(changes, [], "the board's stamps the facts still change: %s" % [c["part"] for c in changes])


if __name__ == "__main__":
    unittest.main()
