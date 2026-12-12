"""FL1: a step's file lease (R26 rewritten: file lease, not one baton). The owner, chat 2026-12-12: "Rewrite or retire
r26. Implement the file lease and the circuit loop guard." A step claims the paths it changes (globs) in a file on
board-mirror (kitcore/land_claims.py on kitcore/mirror_entries.py, claims/lease/<post>.json); a second exclusive lease overlapping a live one is refused naming the
holder; stage_gate.py's PreToolUse refuses another step's write to a held file (Edit, Write, NotebookEdit, a Bash
redirect, sed -i, cp/mv/rm, git checkout --); expired, released and done steps' leases hold nothing; the queue's file
wait reads the leases.

Run via: python3 tests/test_fl1_file_lease.py
"""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
from test_landing import Repo  # noqa: E402
from kitcore import land_claims as lc  # noqa: E402
from kitcore import queue_order  # noqa: E402
import stage_gate  # noqa: E402

A, B = "a1-step-a", "b1-step-b"


class Base(Repo):
    def setUp(self):
        super().setUp()
        self.e = self.clone("e")                      # a second session's clone: the other step
        for k in ("KIT_POST", "KIT_ROLE", "KIT_SESSION_ID"):
            p = mock.patch.dict(os.environ, {}, clear=False)
            p.start()
            self.addCleanup(p.stop)
            os.environ.pop(k, None)

    def take(self, d, post, paths, **kw):
        return lc.lease(d, post, paths, **kw)

    def bash(self, d, cmd, post=""):
        data = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": d,
                "session_id": "s-" + (post or "none")}
        with mock.patch.dict(os.environ, {"KIT_POST": post} if post else {}):
            return stage_gate.lease_decide(data, d, read_done=lambda p: False)

    def tool(self, d, name, args, post=""):
        data = {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": args, "cwd": d, "session_id": "s-x"}
        with mock.patch.dict(os.environ, {"KIT_POST": post} if post else {}):
            return stage_gate.lease_decide(data, d, read_done=lambda p: False)


class Lease(Base):
    def test_I1_overlapping_globs_second_refused(self):
        ok, txt = self.take(self.e, A, ["kit/*.py"])
        self.assertTrue(ok, txt)
        ok, txt = self.take(self.d, B, ["kit/hook.py"])
        self.assertFalse(ok)
        self.assertIn("REFUSED", txt)
        self.assertIn(A, txt)                         # the holder is named
        self.assertIn("kit/*.py", txt)
        self.assertEqual([c["post"] for c in lc.leases(self.d, fetch=0)], [A])

    def test_stress_I1_double_star_and_two_pushed_at_once(self):
        self.assertTrue(self.take(self.e, A, ["kit/**"])[0])
        self.assertFalse(self.take(self.d, B, ["kit/hooks/deep/x.py"])[0])
        self.assertFalse(self.take(self.d, B, ["**/x.py"])[0])
        # two steps whose first read saw nothing: both push; the later one (by `since`) withdraws, one holder remains
        self.assertTrue(lc.release_lease(self.e, A))
        real = lc.leases
        first = {"n": 0}

        def blind(root, now=None, done=None, fetch=lc.LEASE_FETCH_S):
            first["n"] += 1
            return [] if first["n"] == 1 else real(root, now, done, fetch)
        self.assertTrue(self.take(self.e, A, ["tests/t.py"])[0])
        time.sleep(1.1)
        with mock.patch.object(lc, "leases", side_effect=blind):
            ok, txt = self.take(self.d, B, ["tests/*.py"])
        self.assertFalse(ok, txt)
        self.assertIn(A, txt)
        self.assertEqual([c["post"] for c in lc.leases(self.d, fetch=0)], [A])
        # a step that held files already and raced on new ones keeps what it held
        self.assertTrue(self.take(self.d, B, ["docs/b.md"])[0])
        first["n"] = 0
        with mock.patch.object(lc, "leases", side_effect=lambda root, now=None, done=None, fetch=60: (
                [c for c in real(root, now, done, fetch) if c["post"] == B] if first.update(n=first["n"] + 1) or
                first["n"] == 1 else real(root, now, done, fetch))):
            self.assertFalse(self.take(self.d, B, ["tests/*.py"])[0])
        held = {c["post"]: c["paths"] for c in lc.leases(self.d, fetch=0)}
        self.assertEqual(held.get(B), ["docs/b.md"])

    def test_I3_disjoint_file_same_folder_allowed(self):
        self.assertTrue(self.take(self.e, A, ["kit/a.py"])[0])
        ok, txt = self.take(self.d, B, ["kit/b.py"])
        self.assertTrue(ok, txt)
        self.assertEqual(sorted(c["post"] for c in lc.leases(self.d, fetch=0)), [A, B])
        self.assertEqual(self.bash(self.d, "sed -i s/x/y/ kit/b.py", post=B)[0], "")

    def test_stress_I3_patterns_that_never_meet(self):
        for a, b in (("kit/*.py", "kit/*.md"), ("kit/a*", "kit/b*"), ("kit/*.py", "kit/sub/x.py"),
                     ("kit/a.py", "kit/a.pyc"), ("kit/**/x.py", "docs/x.py"), ("kit/hook.py", "kit/hooks")):
            self.assertFalse(lc.overlap(a, b), (a, b))
        for a, b in (("kit/*.py", "kit/hook.py"), ("kit/**", "kit"), ("**", "a/b/c"), ("kit/a*", "kit/*b"),
                     ("kit/**/x.py", "kit/x.py"), ("kit/[ab].py", "kit/a.py")):
            self.assertTrue(lc.overlap(a, b), (a, b))
        self.assertTrue(self.take(self.e, A, ["kit/*.py"], mode="shared")[0])
        self.assertTrue(self.take(self.d, B, ["kit/hook.py"], mode="shared")[0])     # two shared leases may overlap
        self.assertEqual(self.bash(self.d, "sed -i s/x/y/ kit/hook.py")[0], "")        # a shared lease refuses no write

    def test_I4_expired_does_not_block_and_heartbeat_renews(self):
        self.assertTrue(self.take(self.e, A, ["kit/hook.py"], ttl=1)[0])
        time.sleep(1.2)
        ok, txt = self.take(self.d, B, ["kit/hook.py"])
        self.assertTrue(ok, txt)
        # the holder's heartbeat keeps its lease live past the first expiry, with the same paths
        t0 = time.time()
        self.assertTrue(self.take(self.e, A, ["docs/x.md"], ttl=60)[0])
        self.assertTrue(lc.renew(self.e, A, ttl=3600))
        c = next(c for c in lc.leases(self.d, fetch=0) if c["post"] == A)
        self.assertGreater(lc._epoch(c["expires"]), t0 + 3000)
        self.assertEqual(c["paths"], ["docs/x.md"])

    def test_stress_I4_released_and_just_expired_hold_nothing(self):
        self.assertTrue(self.take(self.e, A, ["kit/hook.py"], ttl=100)[0])
        self.assertTrue(self.bash(self.d, "echo x > kit/hook.py")[0])
        later = time.time() + 101
        self.assertEqual(lc.leases(self.d, now=later, fetch=0), [])
        self.assertTrue(lc.release_lease(self.e, A))
        self.assertEqual(lc.leases(self.d, fetch=0), [])
        self.assertTrue(self.take(self.d, B, ["kit/hook.py"])[0])
        self.assertFalse(lc.renew(self.e, A))                            # a released lease is not renewed

    def test_I5_done_step_lease_dropped(self):
        self.assertTrue(self.take(self.e, A, ["kit/hook.py"])[0])
        data = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "tool_input": {"file_path": "kit/hook.py"},
                "cwd": self.d}
        self.assertTrue(stage_gate.lease_decide(data, self.d, read_done=lambda p: False)[0])     # A's step still open
        self.assertEqual(stage_gate.lease_decide(data, self.d, read_done=lambda p: p == A)[0], "")
        ok, txt = self.take(self.d, B, ["kit/hook.py"], done=lambda p: p == A)
        self.assertTrue(ok, txt)

    def test_stress_I5_cli_lease_list_and_release(self):
        rc, txt = lc.lease_text(self.e, A, paths=["kit/hook.py"])
        self.assertEqual(rc, 0, txt)
        rc, txt = lc.lease_text(self.d, B, paths=["kit/*"])
        self.assertEqual(rc, 1)
        self.assertIn(A, txt)
        rc, txt = lc.lease_text(self.d, "", show=True)
        self.assertIn(A, txt)
        self.assertEqual(lc.lease_text(self.e, A, release_it=True)[0], 0)
        self.assertEqual(lc.lease_text(self.d, B, paths=["kit/*"])[0], 0)
        self.assertEqual(lc.lease_text(self.e, A)[0], 1)                 # nothing to renew


class Hook(Base):
    def setUp(self):
        super().setUp()
        self.assertTrue(self.take(self.e, A, ["kit/hook.py", "docs/*.md"])[0])

    def test_I2_sed_i_on_held_file_refused(self):
        msg, why = self.bash(self.d, "sed -i 's/a/b/' kit/hook.py", post=B)
        self.assertEqual(why, "held")
        self.assertIn(A, msg)
        self.assertIn("kit/hook.py", msg)
        self.assertEqual(self.bash(self.e, "sed -i 's/a/b/' kit/hook.py", post=A)[0], "")   # the holder's own write

    def test_stress_I2_every_write_form(self):
        for cmd in ("echo x > kit/hook.py", "printf x >> docs/plan.md", "cp /tmp/x kit/hook.py", "mv kit/hook.py y.py",
                    "git mv docs/a.md z.md", "rm -f kit/hook.py", "git checkout HEAD~1 -- kit/hook.py",
                    "git restore kit/hook.py", "cd . && tee kit/hook.py < /dev/null", "f=kit/hook.py; sed -i s/a/b/ $f",
                    "perl -pi -e s/a/b/ docs/x.md", "truncate -s 0 kit/hook.py"):
            self.assertTrue(self.bash(self.d, cmd, post=B)[0], cmd)
        for cmd in ("cat kit/hook.py", "sed -n 1p kit/hook.py", "git checkout -b x", "echo 'a > kit/hook.py'",
                    "cp kit/hook.py /tmp/x", "echo x > docs/sub/a.md", "echo x > kit/hooks.py"):
            self.assertEqual(self.bash(self.d, cmd, post=B)[0], "", cmd)
        for name, args in (("Edit", {"file_path": os.path.join(self.d, "kit", "hook.py")}),
                           ("Write", {"file_path": "docs/new.md"}), ("NotebookEdit", {"notebook_path": "docs/n.md"}),
                           ("MultiEdit", {"file_path": "kit/hook.py"})):
            self.assertTrue(self.tool(self.d, name, args, post=B)[0], name)
        self.assertEqual(self.tool(self.d, "Edit", {"file_path": "kit/other.py"}, post=B)[0], "")
        self.assertEqual(self.tool(self.d, "Read", {"file_path": "kit/hook.py"}, post=B)[0], "")

    def test_I8_real_hook_entry_refuses_another_steps_edit(self):
        # [cross-entry]: the runtime's own way in, kit/hook.py web PreToolUse, on a second clone that never saw the lease
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": "fl1-test",
                   "tool_input": {"file_path": os.path.join(self.d, "kit", "hook.py"), "old_string": "a", "new_string": "b"},
                   "cwd": self.d}
        run = os.path.join(self.t, "run")
        sys.path.insert(0, str(ROOT / "kit" / "hooks"))
        import stage_gate
        with mock.patch.dict(os.environ, {"KIT_RUN_DIR": run}):
            for sid, post in (("fl1-b", B), ("fl1-a", A)):     # both parts past Stage 1 (their audit seen), where the gate
                for root in (self.d, self.e):                  # keeps it: per session and per project (KIT_RUN_DIR)
                    sp = stage_gate.state_path(root, {"session_id": sid})
                    os.makedirs(os.path.dirname(sp), exist_ok=True)
                    Path(sp).write_text(json.dumps({"audit_ok": post}))
        payload["session_id"] = "fl1-b"
        env = dict(self.env, KIT_POST=B, KIT_RUN_DIR=run)
        r = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hook.py"), "web", "PreToolUse"], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd=self.d, timeout=60)
        self.assertEqual(r.returncode, 2, (r.stdout, r.stderr))
        self.assertIn(A, r.stderr)
        self.assertIn("file lease", r.stderr)
        env["KIT_POST"], payload["session_id"] = A, "fl1-a"   # the holder's own session: allowed
        payload["cwd"] = self.e
        payload["tool_input"]["file_path"] = os.path.join(self.e, "kit", "hook.py")
        r = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hook.py"), "web", "PreToolUse"], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd=self.e, timeout=60)
        self.assertNotIn("file lease", r.stderr)
        self.assertEqual(r.returncode, 0, (r.stdout, r.stderr))


class WebProxy(Base):
    """A web session's git proxy answers 403 to any push but a branch's (refs/kit/* refused, measured 2026-12-12 on this
    repo). Every claim (lease, land, fix, flaky) is a file on board-mirror, a branch: the same on every platform (the
    owner, 2026-12-12: "so that computers and web session use the same thing")."""
    REFUSE = "#!/bin/sh\nwhile read old new ref; do case \"$ref\" in refs/heads/*) ;; *) exit 1 ;; esac; done\n"

    def setUp(self):
        super().setUp()
        hook = Path(self.o, "hooks", "pre-receive")
        hook.write_text(self.REFUSE)
        hook.chmod(0o755)

    def test_I9_web_lease_is_a_file_on_board_mirror_and_refuses_the_other_step(self):
        self.assertNotEqual(self.g("push", "-q", "origin", "main:refs/kit/lease/x").returncode, 0)   # the proxy, as on the web
        ok, txt = lc.lease(self.e, A, ["kit/hook.py"])
        self.assertTrue(ok, txt)
        self.assertIn(lc.LEASE + A + ".json", self.g("ls-tree", "-r", "--name-only", "origin/board-mirror", d=self.e).stdout)
        ok, txt = lc.lease(self.d, B, ["kit/*.py"])
        self.assertFalse(ok, txt)
        self.assertIn(A, txt)
        self.assertIn(A, self.bash(self.d, "sed -i s/a/b/ kit/hook.py", post=B)[0])
        self.assertEqual(self.bash(self.e, "sed -i s/a/b/ kit/hook.py", post=A)[0], "")

    def test_I9_land_and_fix_claims_use_the_same_files(self):
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": "lander-1"}):
            ok, h = lc.claim(self.e, lc.LAND, "fl1", ends="2999-01-01T00:00:00Z")
        self.assertTrue(ok, h)
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": "lander-2"}):
            ok, h = lc.claim(self.d, lc.LAND, "fl1", ends="2999-01-01T00:00:00Z")
        self.assertFalse(ok)
        self.assertEqual(h["who"], "lander-1")
        self.assertEqual([c["who"] for c in lc.claims(self.d, lc.LAND)], ["lander-1"])
        self.assertIn("yours", lc.fix_claim_text(self.e, "tests/test_x.py", why="red twice")[1])
        self.assertIn("taken by", lc.fix_claim_text(self.d, "tests/test_x.py")[1])
        self.assertEqual(len(lc.fix_lines(self.d)), 1)
        names = lc.mirror_names(self.d, "claims/")
        self.assertEqual(names, [lc.FIX + "tests/test_x.py.json", lc.LAND + "fl1.json"])
        # the board's posts on the same branch are left as they were: one claim commit changes only its file
        log = self.g("log", "--format=%s", "--name-only", "origin/board-mirror", d=self.d).stdout
        self.assertNotIn("board/", log)

    def test_stress_I9_two_writers_at_once_and_a_branch_that_moved(self):
        # another session saved board-mirror in between (a post): the claim lands on top of it, the post kept
        other = self.clone("o2")
        self.g("checkout", "-q", "--orphan", "board-mirror", d=other)
        Path(other, "board", "posts").mkdir(parents=True)
        Path(other, "board", "posts", "p.json").write_text("{}\n")
        self.g("add", "-A", d=other)
        self.g("commit", "-q", "-m", "a post", d=other)
        lc._me.fetch(self.e)                                   # e read the branch before the post was pushed
        self.assertEqual(self.g("push", "-q", "origin", "board-mirror", d=other).returncode, 0)
        ok, txt = lc.lease(self.e, A, ["kit/hook.py"])
        self.assertTrue(ok, txt)
        tree = self.g("ls-tree", "-r", "--name-only", "origin/board-mirror", d=self.e).stdout
        self.assertIn("board/posts/p.json", tree)
        self.assertIn(lc.LEASE + A + ".json", tree)
        # two creates of one file: the second meets "exists" and reads the holder
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": "s1"}):
            self.assertTrue(lc.claim(self.e, lc.FIX, "k")[0])
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": "s2"}), \
                mock.patch.object(lc, "_top", side_effect=[(-1, "", None), lc._top(self.d, lc.FIX, "k")]):
            ok, h = lc.claim(self.d, lc.FIX, "k")
        self.assertFalse(ok)
        self.assertEqual(h["who"], "s1")
        self.assertTrue(lc.release_lease(self.e, A))
        self.assertEqual(lc.leases(self.d, fetch=0), [])


class Queue(unittest.TestCase):
    POSTS = {
        A: {"train": "t", "part": "A1", "status": "in progress", "title": "A step", "task": "Rework the guard."},
        B: {"train": "t", "part": "B1", "status": "open", "title": "B step", "task": "Change kit/hooks/stage_gate.py."},
        "c1-step-c": {"train": "t", "part": "C1", "status": "open", "title": "C step",
                      "task": "Change kit/kitcore/posts.py and the guard."},
    }

    def rank(self, held):
        with mock.patch.object(queue_order, "_leases_now", return_value=held):
            return {r["id"]: r for r in queue_order.queue_rank(self.POSTS, areas={}, modules={}, pillars={})}

    def test_I6_queue_waits_on_a_leased_file_only(self):
        rows = self.rank({A: ["kit/hooks/stage_gate.py"]})
        self.assertFalse(rows[B]["can_start"], rows[B])
        self.assertIn("lease kit/hooks/stage_gate.py", "; ".join(rows[B]["waits"]))
        self.assertTrue(rows["c1-step-c"]["can_start"], rows["c1-step-c"])

    def test_stress_I6_the_lease_not_the_text_decides(self):
        posts = dict(self.POSTS)
        posts[A] = dict(posts[A], task="Change kit/kitcore/posts.py.")            # its text names C's file
        self.POSTS, keep = posts, self.POSTS
        try:
            rows = self.rank({A: ["kit/hooks/*.py"]})
            self.assertTrue(rows["c1-step-c"]["can_start"], rows["c1-step-c"])    # the text guess is not read
            self.assertFalse(rows[B]["can_start"], rows[B])
            rows = self.rank({})                                                   # no lease: the guess, as before
            self.assertFalse(rows["c1-step-c"]["can_start"], rows["c1-step-c"])
        finally:
            self.POSTS = keep


if __name__ == "__main__":
    unittest.main()
