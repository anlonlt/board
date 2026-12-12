"""LG4: the circuit loop guard: a breaker on done, land and step complete, a hop cap and a debounce on messages between
sessions, a cooldown on relaunching a post (kit/kitcore/loop_guard.py).

The owner, chat 2026-12-12: "Implement the file lease and the circuit loop guard." The task's check: three refused
step completes on one head, the fourth refuses in under a second; a new commit closes the breaker; an owner comment
resets the hop count. Each test is named for its case of the intent (I1..I8) and has a stress variant. Every test works
in a temporary clone with a bare origin (nothing here writes the real store: KIT_LOOP_GUARD=1 turns the guard on for
this suite only)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
from kitcore import loop_guard as lg  # noqa: E402
from kitcore import landing as la  # noqa: E402
from kitcore import board_facts as bf  # noqa: E402

PID = "lg9-demo-loop"
BR = "lg9"


def git(cwd, *a):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                        "-c", "init.defaultBranch=main"] + list(a), cwd=cwd, capture_output=True, text=True)
    return r.stdout.strip()


class Repo(unittest.TestCase):
    """A clone with a bare origin, a trunk `main` and the step's branch `lg9`, both pushed."""

    def setUp(self):
        self.env = {k: os.environ.get(k) for k in ("KIT_LOOP_GUARD",)}
        os.environ["KIT_LOOP_GUARD"] = "1"
        self.d = tempfile.mkdtemp(prefix="lg4-")
        self.origin = os.path.join(self.d, "origin.git")
        self.w = os.path.join(self.d, "work")
        git(self.d, "init", "-q", "--bare", self.origin)
        git(self.d, "init", "-q", self.w)
        git(self.w, "remote", "add", "origin", self.origin)
        self.commit("a")
        git(self.w, "push", "-q", "origin", "HEAD:refs/heads/main")
        git(self.w, "checkout", "-q", "-b", BR)
        self.commit("b")
        git(self.w, "push", "-q", "origin", "HEAD:refs/heads/" + BR)
        git(self.w, "fetch", "-q", "origin")
        self.root0 = la.ROOT
        la.ROOT = self.w

    def tearDown(self):
        la.ROOT = self.root0
        la._LAST.clear()
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def commit(self, name):
        with open(os.path.join(self.w, name), "w") as fh:
            fh.write(name + str(time.time()))
        git(self.w, "add", name)
        git(self.w, "commit", "-q", "-m", name)

    def push_branch(self):
        git(self.w, "push", "-q", "origin", "HEAD:refs/heads/" + BR)

    def land(self):
        """The real land entry point, its board reads stubbed; refused after the breaker's point (a fetch that fails
        stands for a red suite: everything a real land does after the breaker is past it)."""
        st = [{"post": PID, "branch": BR, "held": False, "landed": None}]
        with mock.patch.object(la, "steps", return_value=st), mock.patch.object(la, "unshallow", return_value=""), \
                mock.patch.object(la, "kit_cfg", return_value={"trunk_push": True}), \
                mock.patch.object(la, "_fetch", return_value=False), mock.patch.object(la, "write_record"):
            return la.land(PID)

    def complete(self):
        """The real `kit.py step complete` function, its board stubbed; past the breaker it meets the gate ("GATE")."""
        with mock.patch.object(bf._steps, "_all_posts", return_value={PID: {"branch": BR}}), \
                mock.patch.object(bf._guide, "_landing_mod", return_value=la), \
                mock.patch.object(la, "_fetch", return_value=True), \
                mock.patch.object(bf, "step_gate", return_value="GATE"):
            return bf.step_complete(PID)

    def heads(self):
        return lg.heads(self.w, BR, "main")


class I1FourthRefusesAtOnce(Repo):
    def test_I1_fourth_step_complete_on_one_head_refuses_at_once(self):
        for _ in range(3):
            rc, txt = self.land()
            self.assertEqual(rc, 1)
            self.assertNotIn("breaker open", txt)
        t0 = time.time()
        out = self.complete()
        took = time.time() - t0
        self.assertFalse(out["ok"])
        self.assertTrue(out.get("breaker"), out)
        self.assertIn(PID, out["why"])
        st = lg.state(self.w, PID, *self.heads())
        self.assertEqual((st["open"], st["refusals"]), (True, 3))         # 3 refusals in a row on this one head
        self.assertLess(took, 1.0)
        rc, txt = self.land()
        self.assertEqual((rc, la._LAST.get("breaker")), (1, True))        # land refused by the breaker itself
        self.commit("c")
        self.push_branch()                                                # it closes by itself on a new commit
        self.assertFalse(lg.state(self.w, PID, *self.heads())["open"])

    def test_I1_the_opening_is_said_once_on_the_post(self):
        with mock.patch("kitcore.steps._board_write") as w:
            for _ in range(5):
                self.land()
        notes = [c for c in w.call_args_list if "breaker" in (c.args[3] if len(c.args) > 3 else {})]
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0].args[3]["breaker"]["open"])

    def test_stress_I1_refusals_on_other_heads_or_before_the_merge_do_not_count(self):
        self.land()
        self.land()
        self.commit("c")
        self.push_branch()
        self.land()                                    # one on the new head: 2 + 1 are not 3 in a row on one head
        self.assertEqual(self.complete()["why"], "GATE")
        with mock.patch.object(la, "steps", return_value=[{"post": PID, "branch": BR, "held": True, "why": "review"}]), \
                mock.patch.object(la, "unshallow", return_value=""), mock.patch.object(la, "write_record"):
            for _ in range(4):                         # held by its review: refused before the merge, never counted
                la.land(PID)
        self.assertEqual(self.complete()["why"], "GATE")

    def test_stress_I1_rows_another_clone_pushed_open_it_here(self):
        other = os.path.join(self.d, "other")
        subprocess.run(["git", "clone", "-q", "-b", BR, self.origin, other], capture_output=True)
        bh, th = lg.heads(other, BR, "main")
        for _ in range(3):
            lg.record(other, PID, "land", False, bh, th, why="suites red")
        st = lg.state(self.w, PID, *self.heads())
        self.assertTrue(st["open"], st)


class I2NewCommitCloses(Repo):
    def test_I2_a_new_commit_on_the_branch_closes_the_breaker(self):
        for _ in range(3):
            self.land()
        self.assertTrue(self.complete().get("breaker"))
        self.commit("fix")
        self.push_branch()
        self.assertEqual(self.complete()["why"], "GATE")

    def test_stress_I2_a_moved_trunk_or_a_passing_done_closes_it_too(self):
        for _ in range(3):
            self.land()
        bh, th = self.heads()
        self.assertTrue(lg.state(self.w, PID, bh, th)["open"])
        self.assertFalse(lg.state(self.w, PID, bh, "f" * 40)["open"])      # the trunk moved
        lg.record(self.w, PID, "done", True, bh, th)
        self.assertEqual(self.complete()["why"], "GATE")
        for _ in range(2):                                                    # counting starts again after the pass
            self.land()
        self.assertEqual(self.complete()["why"], "GATE")


class I3OwnerResetsHops(Repo):
    def test_I3_an_owner_comment_resets_the_hop_count(self):
        msg = "Done. Check post %s." % PID
        for i in range(lg.HOP_CAP):
            self.assertIsNone(lg.hop_refusal(self.w, "part", "orch", msg + " " * i, head="h", owner_at="", now=1000 + i * 100))
        self.assertIn("hop cap", lg.hop_refusal(self.w, "part", "orch", msg + "!", head="h", owner_at="", now=2000) or "")
        os.makedirs(os.path.join(self.w, ".kit", "run", "artifact", "base", "comments"))
        with open(os.path.join(self.w, ".kit", "run", "artifact", "base", "comments", "c1.json"), "w") as fh:
            json.dump({"from": "owner", "post_id": PID, "text": "go on", "created_at": lg._iso(1950)}, fh)
        self.assertIsNone(lg.hop_refusal(self.w, "part", "orch", msg + "?", head="h", now=2100))

    def test_stress_I3_a_message_he_typed_resets_it_and_a_relayed_one_or_another_post_does_not(self):
        msg = "Done. Check post %s." % PID
        for i in range(lg.HOP_CAP):
            lg.hop_refusal(self.w, "a", "b", msg + str(i), head="h", owner_n=2, owner_at="", now=1000 + i * 100)
        self.assertIsNotNone(lg.hop_refusal(self.w, "a", "b", msg + "x", head="h", owner_n=2, owner_at="", now=2000))
        # an owner comment under ANOTHER post resets nothing
        os.makedirs(os.path.join(self.w, ".kit", "run", "artifact", "base", "comments"))
        with open(os.path.join(self.w, ".kit", "run", "artifact", "base", "comments", "c2.json"), "w") as fh:
            json.dump({"from": "owner", "post_id": "other-post", "text": "hi", "created_at": lg._iso(1990)}, fh)
        self.assertIsNotNone(lg.hop_refusal(self.w, "a", "b", msg + "y", head="h", owner_n=2, now=2050))
        self.assertIsNone(lg.hop_refusal(self.w, "a", "b", msg + "z", head="h", owner_n=3, owner_at="", now=2100))


class I4HopCap(Repo):
    def test_I4_the_seventh_message_between_two_sessions_about_one_post_is_refused(self):
        msg = "Gaps under your post %s." % PID
        got = [lg.hop_refusal(self.w, "orch", "part", msg + str(i), head="h", owner_at="", now=1000 + i * 100) for i in range(7)]
        self.assertEqual(got[:6], [None] * 6)
        self.assertIsNotNone(got[6])
        self.assertIn(PID, got[6])
        sent = [r for r in lg._rows(self.w, "_hops") if r.get("to") == "part" and r.get("post") == PID]
        self.assertEqual(len(sent), lg.HOP_CAP)                           # the refused seventh is not recorded as sent
        # another pair, another post, or a new commit: not touched
        self.assertIsNone(lg.hop_refusal(self.w, "orch", "part2", msg, head="h", owner_at="", now=3000))
        self.assertIsNone(lg.hop_refusal(self.w, "orch", "part", "Done. Check post other-step.", head="h", owner_at="", now=3000))
        self.assertIsNone(lg.hop_refusal(self.w, "orch", "part", msg + "n", head="h2", owner_at="", now=3000))

    def test_I4_guard_refuses_the_seventh_send_through_the_hook(self):
        import guard_rules
        os.makedirs(os.path.join(self.w, "kit", "kitcore"))
        shutil.copy(os.path.join(ROOT, "kit", "kitcore", "loop_guard.py"), os.path.join(self.w, "kit", "kitcore"))
        codes = []
        for i in range(7):
            data = {"session_id": "sess-part", "tool_name": "mcp__claude-code-remote__send_message",
                    "tool_input": {"session_id": "sess-orch", "message": "Done. Check post %s. %d" % (PID, i)}}
            with mock.patch.dict(os.environ, {"KIT_PROJECT_DIR": self.w}), mock.patch("sys.stderr"):
                with mock.patch.object(lg, "DEBOUNCE_S", 0):
                    codes.append(guard_rules.send_main(data, True))
        self.assertEqual(codes, [0] * 6 + [2])

    def test_stress_I4_the_guard_hook_process_refuses_it_too(self):
        os.makedirs(os.path.join(self.w, "kit", "kitcore"))
        shutil.copy(os.path.join(ROOT, "kit", "kitcore", "loop_guard.py"), os.path.join(self.w, "kit", "kitcore"))
        env = dict(os.environ, KIT_PROJECT_DIR=self.w, KIT_LOOP_GUARD="1")
        codes = []
        for i in range(8):
            data = {"session_id": "sess-part", "tool_name": "mcp__claude-code-remote__send_message",
                    "tool_input": {"session_id": "sess-orch", "message": "Done. Check post %s. round %d" % (PID, i)}}
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hooks", "guard.py")], input=json.dumps(data),
                               capture_output=True, text=True, env=env)
            codes.append(r.returncode)
        self.assertEqual(codes[:6], [0] * 6)
        self.assertEqual(codes[6:], [2, 2])


class I5Cooldown(Repo):
    def test_I5_a_relaunch_inside_the_cooldown_is_refused_and_passes_after(self):
        self.assertIsNone(lg.launch_refusal(self.w, PID, head="h1", now=1000))
        self.assertIn("cooldown", lg.launch_refusal(self.w, PID, head="h1", now=1000 + lg.COOLDOWN_S - 1) or "")
        self.assertIsNone(lg.launch_refusal(self.w, PID, head="h1", now=1000 + lg.COOLDOWN_S + 1))

    def test_stress_I5_launches_on_one_head_hit_the_hop_cap_and_other_posts_pass(self):
        got = [lg.launch_refusal(self.w, PID, head="h1", now=1000 + i * 60) for i in range(lg.HOP_CAP + 1)]
        self.assertEqual(got[:lg.HOP_CAP], [None] * lg.HOP_CAP)
        self.assertIsNotNone(got[lg.HOP_CAP])
        self.assertNotIn("cooldown", got[lg.HOP_CAP])                     # the hop cap refused it, not the cooldown
        self.assertEqual(len([r for r in lg._rows(self.w, "_launches") if r.get("post") == PID]), lg.HOP_CAP)
        self.assertIsNone(lg.launch_refusal(self.w, "other-post", head="h1", now=1001))
        self.assertIsNone(lg.launch_refusal(self.w, PID, head="h2", now=9000))

    def test_stress_I5_kit_launch_refuses_inside_the_cooldown(self):
        from kitcore import launch as ln
        with mock.patch.object(ln, "K", side_effect=lambda k: self.w if k == "ROOT" else ""), \
                mock.patch.object(ln._config_sync, "_board_request", return_value={"exists": True, "data": {"part": "LG9"}}), \
                mock.patch.object(ln._config_sync, "_resolve_board_token", return_value=""), \
                mock.patch.object(ln._board_git, "local_board_url", return_value="http://127.0.0.1:1"):
            lg.launch_refusal(self.w, PID, head="", now=time.time())
            out = ln.launch(PID, web=True)
        self.assertFalse(out["ok"])
        self.assertIn("cooldown", out["error"])

    def test_stress_I5_a_launch_that_failed_is_never_counted(self):
        from kitcore import launch as ln
        with mock.patch.object(ln, "K", side_effect=lambda k: self.w if k == "ROOT" else ""), \
                mock.patch.object(ln._config_sync, "_board_request", return_value={"exists": True, "data": {"part": "LG9"}}), \
                mock.patch.object(ln._config_sync, "_resolve_board_token", return_value=""), \
                mock.patch.object(ln._board_git, "local_board_url", return_value="http://127.0.0.1:1"), \
                mock.patch.object(ln, "step_holder", return_value="held by another session"), \
                mock.patch.object(la, "ROOT", self.root0):
            out = ln.launch(PID, web=True)
            again = ln.launch(PID, web=True)
        self.assertFalse(out["ok"])
        self.assertNotIn("cooldown", again.get("error") or "")
        self.assertEqual([r for r in lg._rows(self.w, "_launches") if r.get("post") == PID], [])


class I6DoneNeverStopped(Repo):
    def test_I6_done_refused_again_and_again_is_never_refused_by_the_breaker(self):
        bh, th = self.heads()
        for _ in range(6):
            lg.record(self.w, PID, "done", False, bh, th, why="intent: I3 has no stress test")
        self.assertIsNone(lg.refusal(self.w, PID, bh, th, "done"))
        self.assertIsNotNone(lg.refusal(self.w, PID, bh, th, "land"))

    def test_stress_I6_the_done_function_counts_but_never_refuses(self):
        from kitcore import _done
        bh, th = self.heads()
        with mock.patch.object(_done.L, "trunk", return_value="main"):
            for _ in range(4):
                _done._done_loop_row(PID, {"branch": BR}, self.w, ["check: test_x fails"])
            self.assertTrue(lg.state(self.w, PID, bh, th)["open"])
            _done._done_loop_row(PID, {"branch": BR}, self.w, [])
        self.assertFalse(lg.state(self.w, PID, bh, th)["open"])


class I7Debounce(Repo):
    def test_I7_the_same_message_twice_within_the_window_is_refused(self):
        msg = "Done. Check post %s." % PID
        self.assertIsNone(lg.hop_refusal(self.w, "a", "b", msg, head="h", owner_at="", now=1000))
        self.assertIn("debounce", lg.hop_refusal(self.w, "a", "b", msg, head="h", owner_at="", now=1010) or "")
        self.assertIsNone(lg.hop_refusal(self.w, "a", "b", msg, head="h", owner_at="", now=1000 + lg.DEBOUNCE_S + 1))

    def test_stress_I7_whitespace_does_not_hide_a_duplicate_and_another_receiver_is_free(self):
        msg = "Done. Check post %s." % PID
        lg.hop_refusal(self.w, "a", "b", msg, head="h", owner_at="", now=1000)
        self.assertIsNotNone(lg.hop_refusal(self.w, "a", "b", "  Done.   Check post %s.\n" % PID, head="h", owner_at="", now=1005))
        self.assertIsNone(lg.hop_refusal(self.w, "a", "c", msg, head="h", owner_at="", now=1005))


class I8TonightReplayed(Repo):
    def test_I8_tonights_rounds_the_fourth_land_refuses_at_once(self):
        """DS1 and RS1: a Done, a full land refused, the part told, Done again, three rounds each on one head."""
        for post in ("ds1-distillation-subagent-themes-hold-2-3-pr", "rs1-role-stages-fixed-substeps-as-tasks-for"):
            global PID
            old, PID = PID, post
            try:
                for _ in range(3):
                    rc, txt = self.land()
                    self.assertNotIn("breaker open", txt)
                t0 = time.time()
                rc, txt = self.land()
                self.assertLess(time.time() - t0, 1.0)
                self.assertEqual((rc, la._LAST.get("breaker")), (1, True))
                self.assertIn(post, txt)
                self.assertEqual(lg.state(self.w, post, *self.heads())["refusals"], 3)
            finally:
                PID = old

    def test_stress_I8_guard_off_where_asked(self):
        os.environ["KIT_LOOP_GUARD"] = "off"
        for _ in range(5):
            rc, txt = self.land()
        self.assertNotIn("breaker", txt)


if __name__ == "__main__":
    unittest.main()
