"""NL1: every merge and sync loop killed at its source (the owner, 2026-12-02: "All merge loops must be killed.").

- I1: done never refuses for its own post's copy on the Artifact: it prints the post's one write itself.
- I2: a refused write that names the current version is re-sent once, pinned to it, with the whole post (no get round).
- I3: no test starts a board on the real board's port 8765.
- I4: a part that merged the trunk once is judged on that merge; the trunk moving again never sends it back.
- I5 [outside]: the same done refusal twice is a loop, said as one; a different refusal is not.
- I6 [goal]: this repo's own kit.py and ledger.md changed on two branches: the first lands, the second passes in one pass.

Run via: python3 -m pytest -v tests/test_nl1_no_loops.py
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cl91_no_sync_layer as c91  # noqa: E402
from test_handoff import ROOT, TOKEN, kit  # noqa: E402
import kithome  # noqa: E402

sys.path.insert(0, str(ROOT / "kit"))
import test_guard  # noqa: E402

ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@example.invalid")


def git(cwd, *a, check=True):
    r = subprocess.run(["git", "-C", str(cwd)] + list(a), capture_output=True, text=True, env=ENV, timeout=120)
    if check and r.returncode:
        raise AssertionError("git %s: %s" % (" ".join(a), r.stderr))
    return r


class Posts(c91.Session):
    def setUp(self):
        super().setUp()
        old = os.environ.get("KIT_BOARD_TOKEN")
        self.addCleanup(lambda: os.environ.pop("KIT_BOARD_TOKEN", None) if old is None
                        else os.environ.__setitem__("KIT_BOARD_TOKEN", old))

    def mine(self):
        self.started(c91.POST)
        self.local("posts", c91.PID, dict(self.local_get("posts", c91.PID), lead="my result",
                                          updated_at="2026-11-30T04:00:00Z"))

    def done_cli(self):
        out = io.StringIO()
        os.environ["KIT_BOARD_TOKEN"] = TOKEN                # this test's board, never the real one
        with contextlib.ExitStack() as st:
            st.enter_context(contextlib.redirect_stdout(out))
            for name, val in (("_startup_guard", 0), ("mirror_sync_soon", None), ("check_trunk_merged", []),
                              ("check_carried", []), ("check_real_project", [])):
                st.enter_context(mock.patch.object(kithome.home(kit, name), name, return_value=val))   # done's repo checks
            from kitcore import _done, common                # P3.1a: done's other repo checks (history, secrets, suites)
            from kitcore import cli_main                     # D32: never DL1's re-run with the merged kit, whatever this checkout holds
            for mod, name, val in ((common, "ensure_full_history", ""), (_done, "secrets_in_diff", []), (_done, "suites_green", ""),
                                   (cli_main, "_merged_rerun", None)):
                st.enter_context(mock.patch.object(mod, name, return_value=val))
            rc = kit.main(["done", c91.PID])
        return rc, out.getvalue()

    def test_I1_done_prints_its_post_write_and_never_asks_for_a_resend(self):
        self.mine()
        rc, out = self.done_cli()
        self.assertNotIn("not on the board yet", out)
        calls = [json.loads(x) for x in re.findall(r"^- `ArtifactData` (\{.*\})$", out, re.M)]
        self.assertEqual([(c["action"], c["doc_id"]) for c in calls], [("update", c91.PID)], out)
        self.assertTrue(all(self.make(c) for c in calls))
        rc, out2 = self.done_cli()                           # the write went: a second done asks for nothing
        self.assertNotIn("not on the board yet", out2)
        self.assertIn("nothing to send", out2)

    def test_stress_I1_a_done_refused_for_other_reasons_still_sends_the_post(self):
        self.mine()
        rc, out = self.done_cli()
        self.assertNotEqual(rc, 0)                           # this fixture has no form: done refuses
        self.assertIn("ArtifactData", out)                   # and still prints the post's write: no extra round

    def test_I2_refusal_naming_the_version_is_pinned_to_it_at_once(self):
        self.mine()
        self.live.write(c91.PRE + "posts", c91.PID, {"orchestrator_note": "theirs"}, merge=True)   # now at 2
        txt, ok, calls = self.post()
        self.assertEqual(ok, [False], txt)                   # pinned 1, the Artifact is at 2: refused
        txt, ok, calls = self.post()
        self.assertEqual([(c["action"], c.get("if_version")) for c in calls], [("update", 2)], txt)   # no get
        self.assertEqual(ok, [True])
        live = self.live.docs[c91.PRE + "posts/" + c91.PID][1]
        self.assertEqual((live["lead"], live["orchestrator_note"]), ("my result", "theirs"))

    def test_stress_I2_moved_again_after_the_pinned_resend_stops_never_loops(self):
        self.mine()
        self.live.write(c91.PRE + "posts", c91.PID, {"x": 1}, merge=True)
        self.post()
        self.live.write(c91.PRE + "posts", c91.PID, {"x": 2}, merge=True)   # someone writes again in between
        txt, ok, calls = self.post()
        self.assertEqual(ok, [False], txt)
        txt, ok, calls = self.post()
        self.assertTrue(txt.startswith("REFUSED TWICE"), txt)
        self.assertEqual(calls, [])


class Port(unittest.TestCase):
    def test_port_guard_a_test_board_on_8765_is_refused(self):
        with mock.patch.object(test_guard, "active", return_value=True):
            with self.assertRaises(test_guard.Refused):
                test_guard.check_port(8765)

    def test_port_guard_any_other_port_is_fine_and_the_server_checks_it(self):
        with mock.patch.object(test_guard, "active", return_value=True):
            test_guard.check_port(18765)
        self.assertIn("check_port(port)", (ROOT / "kit" / "board" / "board_server.py").read_text(encoding="utf-8"))


class Loop(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="nl1-redo-")
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_I5_the_same_refusal_twice_is_a_loop(self):
        a = kit._redo.redo_refused("p1", "done", ["pieces still open: 1. x"], root=self.root)
        self.assertFalse(a["loop"])
        b = kit._redo.redo_refused("p1", "done", ["pieces still open: 1. x"], root=self.root)
        self.assertTrue(b["loop"])

    def test_stress_I5_a_different_refusal_is_not_a_loop_numbers_aside_it_is(self):
        kit._redo.redo_refused("p1", "done", ["pieces still open: 1. x"], root=self.root)
        self.assertFalse(kit._redo.redo_refused("p1", "done", ["check fails"], root=self.root)["loop"])
        kit._redo.redo_refused("p2", "done", ["post pinned 9 while it is 17"], root=self.root)
        self.assertTrue(kit._redo.redo_refused("p2", "done", ["post pinned 12 while it is 20"], root=self.root)["loop"])


class Trunk(unittest.TestCase):
    """A scratch clone with a bare origin; the files are this repo's own (I6: real data)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nl1-trunk-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin, self.w = self.tmp / "origin.git", self.tmp / "w"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.tmp, "init", "-q", "-b", "main", str(self.w))
        (self.w / ".kit").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / ".kit/kit.py", self.w / ".kit/kit.py")
        # LF2: the real ledger is one file per entry; the scratch clone holds it as the one text it merges by appending
        (self.w / ".board/memory").mkdir(parents=True, exist_ok=True)
        sys.path.insert(0, str(ROOT / "kit"))
        import ledger as _led
        (self.w / ".board/memory/ledger.md").write_text(_led.ledger_text(str(ROOT / ".board" / "memory")), encoding="utf-8")
        git(self.w, "add", "-A")
        git(self.w, "commit", "-qm", "base")
        git(self.w, "remote", "add", "origin", str(self.origin))
        git(self.w, "push", "-q", "origin", "main")
        self.far = self.line()

    def line(self):
        s = (self.w / ".kit/kit.py").read_text(encoding="utf-8")
        lines = s.splitlines()
        return next(x for x in lines[len(lines) // 2:] if x.strip() and s.count(x) == 1)

    def change(self, branch, tag, base="origin/main"):
        git(self.w, "checkout", "-q", "-B", branch, base)
        p = self.w / ".kit/kit.py"
        p.write_text(p.read_text(encoding="utf-8").replace(self.far, self.far + "  # " + tag, 1), encoding="utf-8")
        with open(self.w / ".board/memory/ledger.md", "a", encoding="utf-8") as fh:
            fh.write("\n## X-%s (lesson, active): from %s\n" % (tag, tag))
        git(self.w, "commit", "-qam", tag)

    def merge(self, side, what):
        """A merge as land makes it: the append files (the ledger) through the kit's own driver, both sides kept."""
        la = kit._guide._landing_mod("_append_driver_args")
        la.ROOT = str(self.w)
        r = subprocess.run(["git", "-C", str(self.w)] + la._append_driver_args(str(self.w)) +
                           ["merge", "-q", "--no-edit", "-X", side, what], capture_output=True, text=True, env=ENV)
        self.assertEqual(r.returncode, 0, r.stderr)

    def land(self, branch):
        git(self.w, "checkout", "-q", "main")
        git(self.w, "reset", "-q", "--hard", "origin/main")
        self.merge("theirs", branch)
        git(self.w, "push", "-q", "origin", "main")

    def judge(self, branch, check=""):
        git(self.w, "checkout", "-q", branch)
        warn = []
        with mock.patch.object(kit._posts, "_kit_config", return_value={"kit": {"main_branch": "main"}}):
            err = kit._redo.check_trunk_merged(root=str(self.w), check=check, warn=warn)
        return err, warn

    def test_I4_merged_once_then_the_trunk_moves_on_the_same_lines(self):
        self.change("b", "b")
        self.change("a1", "a1")
        self.land("a1")
        git(self.w, "checkout", "-q", "b")
        self.merge("ours", "origin/main")   # b's one merge of the trunk
        self.change("a2", "a2")                                                  # the trunk moves again, same line
        self.land("a2")
        err, warn = self.judge("b")
        self.assertEqual(err, [], warn)
        self.assertTrue(any(kit._redo.JUDGED in w for w in warn), warn)

    def test_stress_I4_never_merged_and_conflicting_is_still_sent_to_merge_once(self):
        self.change("b", "b")
        self.change("a1", "a1")
        self.land("a1")
        err, warn = self.judge("b")
        self.assertEqual(len(err), 1, warn)
        self.assertIn("conflicts", err[0])

    def test_stress_I4_merged_once_then_a_newer_trunk_breaks_the_check_is_the_lands(self):
        self.change("b", "b")
        self.change("a1", "a1")
        self.land("a1")
        git(self.w, "checkout", "-q", "b")
        self.merge("ours", "origin/main")
        git(self.w, "checkout", "-q", "-B", "a2", "origin/main")
        (self.w / "BREAK").write_text("x")
        git(self.w, "add", "BREAK")
        git(self.w, "commit", "-qm", "a2")
        self.land("a2")
        err, warn = self.judge("b", check="test ! -e BREAK")
        self.assertEqual(err, [], warn)
        self.assertTrue(any(kit._redo.JUDGED in w for w in warn), warn)

    def test_I6_two_branches_same_real_files_both_pass_in_one_pass(self):
        self.change("a", "a")
        self.change("b", "b")
        self.assertEqual(self.judge("a")[0], [])             # a: on the trunk as it is
        self.land("a")
        git(self.w, "checkout", "-q", "b")
        self.merge("ours", "origin/main")   # b merges once: same lines resolved once
        err, warn = self.judge("b")
        self.assertEqual(err, [], warn)
        self.land("b")
        s = (self.w / ".board/memory/ledger.md").read_text(encoding="utf-8")
        self.assertIn("X-a ", s)
        self.assertIn("X-b ", s)

    def test_stress_I6_three_branches_the_trunk_moving_twice_under_the_last(self):
        """Three branches on the same real lines; the last one merges once, then two more land under it: one pass."""
        for b in ("a", "b", "c"):
            self.change(b, b)
        self.land("a")
        git(self.w, "checkout", "-q", "c")
        self.merge("ours", "origin/main")                    # c's one merge
        self.land("b")                                        # the trunk moves again under c
        self.change("d", "d")
        self.land("d")                                        # and again
        err, warn = self.judge("c")
        self.assertEqual(err, [], warn)
        self.land("c")
        s = (self.w / ".board/memory/ledger.md").read_text(encoding="utf-8")
        for b in ("a", "b", "c", "d"):
            self.assertIn("X-%s " % b, s)


class LedgerLoop(unittest.TestCase):
    """I8: a hook's ledger line alone never makes the Stop hook demand a commit; a real change still does."""

    def setUp(self):
        self.p = Path(tempfile.mkdtemp(prefix="nl1-stop-"))
        self.addCleanup(shutil.rmtree, self.p, True)
        git(self.p, "init", "-q", "-b", "work")
        (self.p / ".board" / "memory" / "redo").mkdir(parents=True)
        for rel in (".board/memory/ledger.md", ".board/memory/redo/x.jsonl", "f.txt"):
            (self.p / rel).write_text("1\n")
        git(self.p, "add", "-A")
        git(self.p, "commit", "-qm", "base")

    def stop(self, turn):
        payload = {"hookEventName": "Stop", "conversationId": "nl1-" + str(self.p.name), "terminationReason": "NO_TOOL_CALL",
                   "lastUserInput": turn, "cwd": str(self.p)}
        r = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hooks" / "save_on_stop.py")], input=json.dumps(payload),
                           capture_output=True, text=True, cwd=str(self.p), timeout=60,
                           env=dict(ENV, KIT_STOP_PUSH="0", CLAUDE_PROJECT_DIR=str(self.p)))
        return json.loads(r.stdout or "{}").get("decision")

    def test_I8_hook_written_ledger_lines_alone_never_demand_a_commit(self):
        for turn in ("t1", "t2", "t3"):                    # every turn a hook adds a line: no turn is blocked
            with open(self.p / ".board/memory/ledger.md", "a") as fh:
                fh.write("## O%s (observation, active): x\n" % turn)
            with open(self.p / ".board/memory/redo/x.jsonl", "a") as fh:
                fh.write("{}\n")
            self.assertEqual(self.stop(turn), "allow")

    def test_stress_I8_a_project_whose_memory_lives_elsewhere_is_not_blocked_either(self):
        (self.p / ".kit").mkdir()
        (self.p / ".kit" / "config.json").write_text(json.dumps({"kit": {"memory_dir": "notes/mem"}}))
        (self.p / "notes" / "mem").mkdir(parents=True)
        (self.p / "notes" / "mem" / "ledger.md").write_text("1\n")
        git(self.p, "add", "-A")
        git(self.p, "commit", "-qm", "mem")
        with open(self.p / "notes/mem/ledger.md", "a") as fh:
            fh.write("## O1 (observation, active): x\n")
        self.assertEqual(self.stop("t1"), "allow")

    def test_stress_I8_a_real_change_beside_the_ledger_still_blocks_once(self):
        with open(self.p / ".board/memory/ledger.md", "a") as fh:
            fh.write("## O9 (observation, active): x\n")
        (self.p / "f.txt").write_text("2\n")
        self.assertEqual(self.stop("t1"), "continue")


if __name__ == "__main__":
    unittest.main()
