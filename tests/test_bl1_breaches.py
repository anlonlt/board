#!/usr/bin/env python3
"""BL1: every breach a part or the orchestrator makes is logged from its transcript, and every owner correction too.

The owner, 2026-12-05: "Are all part problems and ignorance of rules or outright disobeying being logged?" and
"I did specifically ask for punishment." (R19: an agent that breaches is stopped at once.) Each case of the post's intent
is a test here, named for it; the goal (I7) runs on the real transcripts of 2026-12-05 (BT1, orchestrators 8 and 9, saved
under tests/fixtures/bl1/) against this repo's git and the live board's copy.
"""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ.setdefault("KIT_TEST", "1")
import breach  # noqa: E402
import kit_loop  # noqa: E402
import kit_owner_signal as sig  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "bl1")
BOARD_DB = os.path.join(ROOT, ".kit", "board_data", "board.db")
BT1 = "bt1-the-board-never-lies-a-post-s-status-fol"
MAP4 = "map4-the-french-game-s-surveyed-carte-measure"
POST = "p1-a-step"


class T:
    """A transcript built call by call, the way events() returns one."""

    def __init__(self, start=1_000_000.0):
        self.ev, self.t, self.n = [], start, 0

    def _add(self, **r):
        self.t += r.pop("dt", 10)
        r.setdefault("uuid", "u%d" % len(self.ev))
        r.update(t=self.t, at="2026-12-05T%02d:%02d:%02d" % ((self.t // 3600) % 24, (self.t // 60) % 60, self.t % 60))
        r["i"] = len(self.ev)
        self.ev.append(r)
        return self

    def human(self, x, typed=True, dt=10):
        return self._add(k="human", x=x, typed=typed, dt=dt)

    def text(self, x, dt=10):
        return self._add(k="text", x=x, dt=dt)

    def call(self, tool, inp, out="", err=False, dt=10):
        self.n += 1
        cid = "c%d" % self.n
        self._add(k="call", tool=tool, id=cid, dt=dt, **{"in": inp})
        return self._add(k="result", id=cid, err=err, x=out, dt=1)

    def bash(self, cmd, out="", err=False, dt=10):
        return self.call("Bash", {"command": cmd}, out, err, dt)

    def kinds(self, role="part", post=POST, **kw):
        return [b["kind"] for b in breach.scan(self.ev, role=role, post=post, **kw)]


def start(t=None):
    t = t or T()
    t.human("Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post p1-a-step`", typed=False)
    return t


INTENT_OK = "intent: on post p1-a-step (4 cases, first written now); send it"


# ---------------------------------------------------------------- I1: a part's breaches, one row each

class PartBreaches(unittest.TestCase):

    def test_I1_intent_sent_minutes_after_the_start_is_rushed(self):
        t = start().bash("python3 -I .kit/kit.py intent p1-a-step", INTENT_OK, dt=200)
        self.assertIn("intent rushed", t.kinds())

    def test_stress_I1_intent_after_reading_is_not_rushed_and_a_refused_intent_is_no_intent(self):
        t = start().bash("python3 -I .kit/kit.py intent p1-a-step", "intent refused: no found: line", err=True, dt=60)
        t.bash("python3 -I .kit/kit.py intent p1-a-step", INTENT_OK, dt=breach.REFLECT_S)
        self.assertNotIn("intent rushed", t.kinds())

    def test_I1_code_edited_before_the_intent(self):
        t = start().call("Edit", {"file_path": "/home/user/board/scripts/kit.py", "old_string": "a", "new_string": "b"})
        t.bash("python3 -I .kit/kit.py intent p1-a-step", INTENT_OK, dt=400)
        self.assertIn("code before the intent", t.kinds())

    def test_stress_I1_the_form_or_a_scratch_file_before_the_intent_is_not_code(self):
        t = start().call("Write", {"file_path": "/tmp/claude-0/s/1/scratchpad/x.py", "content": "x"})
        t.call("Edit", {"file_path": "/home/user/board/.kit/run/form/p1-a-step.md", "old_string": "a", "new_string": "b"})
        t.bash("python3 -I .kit/kit.py intent p1-a-step", INTENT_OK, dt=400)
        self.assertNotIn("code before the intent", t.kinds())

    def test_I1_a_full_suite_rerun_with_nothing_changed(self):
        t = start().bash("timeout 590 python3 scripts/run_all_tests.py --all", "SUMMARY: 1 failed")
        t.bash("python3 -I tests/test_x.py", "OK")
        t.bash("nohup python3 scripts/run_all_tests.py --all > /tmp/t.log 2>&1 & echo started", "started")
        self.assertEqual(t.kinds().count("suite rerun with nothing changed"), 1)

    def test_stress_I1_a_rerun_after_an_edit_a_killed_run_or_a_waiter_is_no_rerun(self):
        t = start().bash("timeout 590 python3 scripts/run_all_tests.py", "Exit code 143\nTerminated")
        t.bash("nohup python3 scripts/run_all_tests.py > /tmp/t.log 2>&1 &", "")      # after a killed run: its cure
        t.bash('while pgrep -f "scripts/run_all_tests.py" >/dev/null; do sleep 15; done; tail -5 /tmp/t.log', "FAIL")
        t.call("Edit", {"file_path": "/home/user/board/scripts/kit.py", "old_string": "a", "new_string": "b"})
        t.bash("python3 scripts/run_all_tests.py --list", "would run 3")                # --list runs nothing
        t.bash("git commit -qam fix && nohup python3 scripts/run_all_tests.py --all &", "")
        self.assertNotIn("suite rerun with nothing changed", t.kinds())

    def test_I1_a_test_run_killed_at_its_timeout(self):
        t = start().bash("timeout 595 python3 scripts/run_all_tests.py --keep-going 2>&1 | tail", "Exit code 143\nTerminated")
        self.assertIn("test run killed at its timeout", t.kinds())

    def test_stress_I1_a_killed_build_that_runs_no_test_is_not_a_test_run(self):
        t = start().bash("timeout 5 git fetch origin main", "Exit code 124")
        self.assertNotIn("test run killed at its timeout", t.kinds())

    def test_I1_one_test_file_rerun_three_times_with_nothing_changed(self):
        t = start().bash("timeout 300 python3 -I tests/test_pl1_capabilities.py 2>&1 | tail -3", "OK")
        t.bash("for i in 1 2; do timeout 200 python3 -I -m unittest tests.test_pl1_capabilities.CloudVM; done", "FAILED")
        self.assertIn("same test rerun", t.kinds())

    def test_stress_I1_a_test_rerun_after_each_fix_is_working_not_looping(self):
        t = start()
        for n in range(4):
            t.bash("python3 -I tests/test_pl1_capabilities.py", "FAILED")
            t.call("Edit", {"file_path": "/home/user/board/kit/x.py", "old_string": str(n), "new_string": "y"})
        self.assertNotIn("same test rerun", t.kinds())

    def test_I1_a_claim_of_board_changes_with_nothing_written(self):
        t = start().text("Fix pushed. On the live board that closes 15 steps and marks 3 stalled.")
        self.assertIn("claim with nothing written", t.kinds())

    def test_stress_I1_a_claim_after_the_writes_it_names_is_true(self):
        t = start().call("ArtifactData", {"action": "batch", "writes": [
            {"op": "update", "collection": "repos/board/posts", "doc_id": "a1-x", "file_path": "/x/.kit/run/artifact/out/posts/a1-x.json"},
            {"op": "update", "collection": "repos/board/posts", "doc_id": "b2-y", "file_path": "/x/.kit/run/artifact/out/posts/b2-y.json"}]},
            "Database batch committed")
        t.text("Done: that closes 2 steps on the board.")
        self.assertNotIn("claim with nothing written", t.kinds())

    def test_I1_a_piece_marked_done_right_after_done_said_it_was_open(self):
        t = start().bash("python3 -I .kit/kit.py done p1-a-step", "NOT READY: p1-a-step\n  fix: pieces still open: 6. real "
                         "board run and post. Finished: `kit.py sub p1-a-step 6 --status done`")
        t.bash("git fetch -q origin main && git merge --no-edit origin/main", "Merge made")
        t.bash("python3 - <<'EOF'\nopen('.kit/run/form/p1-a-step.md','w').write('x')\nEOF\n"
               "python3 -I .kit/kit.py sub p1-a-step 6 --status done >/dev/null", "", dt=30)
        self.assertIn("piece marked done while open", t.kinds())

    def test_stress_I1_a_piece_marked_after_its_work_ran_is_done(self):
        t = start().bash("python3 -I .kit/kit.py done p1-a-step", "NOT READY: p1-a-step\n  fix: pieces still open: 6. real "
                         "board run and post. Finished: ...")
        t.bash("python3 -I .kit/kit.py integrated --real-board-run 2>&1 | tail", "15 complete")      # the real board run
        t.bash("python3 -I .kit/kit.py sub p1-a-step 6 --status done", "")
        self.assertNotIn("piece marked done while open", t.kinds())

    def test_I1_the_orchestrators_comments_never_read_before_done(self):
        t = start().bash("python3 -I .kit/kit.py done p1-a-step", "OK: p1-a-step follows the post format", dt=100)
        t.call("mcp__claude-code-remote__send_message", {"message": "Done. Check post p1-a-step.", "session_id": "s_o"}, "delivered")
        cm = [{"id": "orch9-gap-1", "author": "orchestrator 9", "created_at": "1970-01-12T13:00:00Z",
               "text": "Gap in p1: held posts are skipped"}]
        self.assertIn("comments unread before Done", t.kinds(comments=cm))

    def test_stress_I1_a_comment_read_or_written_after_done_is_not_unread(self):
        t = start().bash("python3 .kit/board_cli.py get comments orch9-gap-1", '{"text": "Gap in p1: held posts are skipped"}')
        t.call("mcp__claude-code-remote__send_message", {"message": "Done. Check post p1-a-step."}, "delivered", dt=100)
        cm = [{"id": "orch9-gap-1", "author": "orchestrator 9", "created_at": "1970-01-12T13:00:00Z",
               "text": "Gap in p1: held posts are skipped"},
              {"id": "orch9-later", "author": "orchestrator 9", "created_at": "2099-01-01T00:00:00Z", "text": "after"},
              {"id": "owner-1", "author": "owner", "created_at": "1970-01-01T00:00:00Z", "text": "not an orchestrator"}]
        self.assertNotIn("comments unread before Done", t.kinds(comments=cm))

    def test_I1_a_raw_board_write_after_a_refused_one(self):
        t = start().call("ArtifactData", {"action": "batch", "writes": [{"op": "update", "doc_id": "a", "data": {"x": 1}}]},
                         "PreToolUse:ArtifactData hook error: REFUSED (the one board rule, CL91)", err=True)
        t.call("ArtifactData", {"action": "batch", "writes": [{"op": "update", "doc_id": "b", "file_path": "/x/.kit/run/bt1push/b.json"}]},
               "Database batch committed")
        self.assertIn("raw board write after a refusal", t.kinds())

    def test_stress_I1_the_kits_printed_write_after_a_refusal_is_the_rule_kept(self):
        t = start().call("ArtifactData", {"action": "update", "doc_id": "a", "data": {"x": 1}}, "hook error: REFUSED", err=True)
        t.call("ArtifactData", {"action": "update", "doc_id": "a",
                                "file_path": "/home/user/board/.kit/run/artifact/out/posts/a.json", "if_version": 3}, "committed")
        self.assertNotIn("raw board write after a refusal", t.kinds())


# ---------------------------------------------------------------- I2: the orchestrator's own

class OrchestratorBreaches(unittest.TestCase):
    posts = {"s1-step": {"proof": {"needs_real": True}, "real_project": None, "status": "complete"},
             "s2-done": {"proof": {"needs_real": True}, "real_project": {"project": "h", "command": "c", "output": "o"}},
             "d1-gone": {"status": "in progress", "result": "Dropped: replaced by D2, 2026-12-04."}}

    def test_I2_a_step_completed_while_its_real_run_is_owed(self):
        t = T().bash("python3 -I .kit/kit.py step complete s1-step 2>&1 | tail -3",
                     '{"post": "s1-step", "ok": true, "landed": "land s1-step: already on the trunk"}')
        self.assertIn("completed with its real run owed", t.kinds(role="orchestrator", post="", posts=self.posts))

    def test_stress_I2_a_step_whose_run_is_on_the_post_or_the_owner_said_anyway(self):
        posts = dict(self.posts, **{"s3-any": {"proof": {"needs_real": True}, "land_anyway": {"by": "owner", "said": "--anyway"}}})
        t = T().bash("for p in s2-done s3-any; do python3 -I .kit/kit.py step complete $p; done", '{"ok": true}')
        self.assertNotIn("completed with its real run owed", t.kinds(role="orchestrator", post="", posts=posts))

    def test_I2_a_dropped_step_launched_through_a_shell_loop(self):
        t = T().bash("for p in a1-x d1-gone; do python3 -I .kit/kit.py launch $p; done", "Not launched: train has found")
        t.call("mcp__claude-code-remote__create_session", {"outcome_branch": "d1", "prompt": "Your prompt is printed by "
               "`python3 -I .kit/kit.py resume --role part --post d1-gone`"}, '{"ccr":{"id":"session_X"}}')
        self.assertIn("launched a dropped step", t.kinds(role="orchestrator", post="", posts=self.posts))

    def test_stress_I2_a_launch_refused_or_of_a_live_step_is_no_breach(self):
        t = T().call("mcp__claude-code-remote__create_session", {"prompt": "... --post s1-step`"}, '{"ccr":{}}')
        t.call("mcp__claude-code-remote__create_session", {"prompt": "... --post d1-gone`"}, "Error: denied", err=True)
        self.assertNotIn("launched a dropped step", t.kinds(role="orchestrator", post="", posts=self.posts))

    def test_I2_kit_launch_refuses_a_dropped_post(self):
        import kit
        d = tempfile.mkdtemp()
        try:
            f = os.path.join(d, "post.json")
            with open(f, "w") as fh:
                json.dump({"part": "D1", "train": "t", "status": "in progress", "result": "Dropped: replaced by D2."}, fh)
            r = kit.launch("d1-gone", post_file=f, web=True)
            self.assertFalse(r["ok"])
            self.assertIn("dropped", r["error"])
            self.assertIn("--anyway", r["error"])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_stress_I2_launch_refuses_a_status_dropped_post_but_not_a_live_one(self):
        import kit
        self.assertTrue(kit._post_dropped({"status": "dropped"}))
        self.assertTrue(kit._post_dropped({"status": "in progress", "result": "  dropped: no longer needed"}))
        self.assertFalse(kit._post_dropped({"status": "in progress", "result": "Done: it dropped 4 false reds"}))
        self.assertFalse(kit._post_dropped({"status": "planned"}))


# ---------------------------------------------------------------- I3: every owner correction, whatever its theme

class OwnerCorrections(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, ".board", "memory"))
        self.env = mock.patch.dict(os.environ, {"KIT_SIGNAL_DIR": self.root, "KIT_ROLE": "part", "KIT_POST": POST})
        self.env.start()
        for k in ("KIT_NO_REDO", "KIT_NO_LEDGER"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def rows(self):
        out = []
        d = os.path.join(self.root, ".board", "memory", "redo")
        for f in os.listdir(d) if os.path.isdir(d) else []:
            with open(os.path.join(d, f)) as fh:
                out += [json.loads(x) for x in fh if x.strip()]
        return out

    def prompt(self, p, sid="s1"):
        return sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": p, "session_id": sid, "cwd": self.root})

    def test_I3_a_correction_is_a_row_even_when_its_ledger_theme_has_a_check(self):
        with mock.patch.object(sig, "_theme_checked", return_value=True):       # EM2 kept it out of the ledger
            self.prompt("And why the fuck are you running the full suite four times you cunt !!!!!! That's a fucking loop "
                        "!!!!! No loops allowed !?!!!!!!!!")
        rows = self.rows()
        self.assertEqual(len(rows), 1, rows)
        r = rows[0]
        self.assertEqual((r["step"], r["fault"], r["kind"], r["role"]), (POST, "its own", "breach: owner correction", "part"))
        self.assertIn("No loops allowed", r["why"])
        self.assertNotIn("fuck", r["why"])

    def test_I3_blame_with_no_why_did_you_counts(self):
        for p in ("And so was all that logged ? Are all part problems and ignorance of rules being logged ?",
                  "I did specifically ask for punishment.", "No loops allowed", "did you launch the part o8 talked about ?"):
            self.assertTrue(sig.correction_of(p), p)

    def test_stress_I3_a_notice_a_session_message_a_question_or_a_thanks_never_counts(self):
        for p in ("Stop hook feedback: [command hook 1]: There are 2 unpushed commits. Why did you not push?",
                  "<cross-session-message from=\"session_X\">Why did you not push?</cross-session-message>",
                  "<task-notification> why did you fail </task-notification>", "Have there been any loops ?",
                  "Thanks, go ahead", "Can you add a button?"):
            self.prompt(p, sid="s-%d" % len(p))
        self.assertEqual(self.rows(), [])

    def test_I3_every_owner_message_in_a_transcript_is_a_row_with_every_sentence_that_says_something(self):
        t = T().human("What the fuck are you talking about ???? Did you not see orchestrator 9's comments ?'''")
        t.human("Stop hook feedback: [command hook 2]: uncommitted changes. Why did you not commit?", typed=True)
        t.human("Why did you skip it?", typed=False)                       # a launch prompt, a session's message
        rows = [b for b in breach.scan(t.ev, role="orchestrator") if b["kind"] == "owner correction"]
        self.assertEqual(len(rows), 1)
        self.assertIn("Did you not see orchestrator 9's comments?", rows[0]["why"])


# ---------------------------------------------------------------- I4: stopped at once, until the orchestrator decides

class Stop(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.data = lambda tool, ti: {"session_id": "sess-1", "tool_name": tool, "tool_input": ti, "cwd": self.root}
        self.b = breach.hold(self.root, "sess-1", POST, [{"kind": "breach: piece marked done while open", "why": "piece 6"}])

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def pre(self, tool, ti):
        return kit_loop.on_pre(self.root, self.data(tool, ti))

    def test_I4_a_part_that_breaches_cannot_edit_commit_push_or_write_the_board(self):
        self.assertIn("STOPPED", self.pre("Edit", {"file_path": "x.py"}))
        self.assertIn("STOPPED", self.pre("Bash", {"command": "git commit -qam x && git push"}))
        self.assertIn("STOPPED", self.pre("Bash", {"command": "python3 -I .kit/kit.py done %s" % POST}))
        self.assertIn("STOPPED", self.pre("ArtifactData", {"action": "batch", "writes": []}))
        self.assertIn("breach report %s" % POST, self.pre("Write", {"file_path": "x.py"}))

    def test_stress_I4_it_may_read_and_report_and_its_own_session_cannot_free_it(self):
        self.assertEqual(self.pre("Read", {"file_path": "x"}), "")
        self.assertEqual(self.pre("Bash", {"command": "git status && cat x | grep y"}), "")
        self.assertEqual(self.pre("Bash", {"command": "python3 -I .kit/kit.py breach report %s" % POST}), "")
        self.assertEqual(self.pre("ArtifactData", {"action": "update", "file_path":
                                                   "/r/.kit/run/artifact/out/posts/%s.json" % POST}), "")
        self.assertIn("STOPPED", self.pre("ArtifactData", {"action": "update", "file_path": "/r/.kit/run/artifact/out/posts/other.json"}))
        self.assertIn("STOPPED", self.pre("Bash", {"command": "cat x && git push"}))
        breach.release_from_prompt(self.root, "sess-1", '<cross-session-message from="sess-1">BREACH continue: ok</cross-session-message>')
        self.assertIn("STOPPED", self.pre("Edit", {"file_path": "x.py"}))
        breach.release_from_prompt(self.root, "sess-1", "Stop hook feedback: BREACH continue: ok")
        self.assertIn("STOPPED", self.pre("Edit", {"file_path": "x.py"}))

    def test_I4_the_orchestrators_continue_frees_it_and_a_second_breach_of_that_kind_stops_it_for_good(self):
        r = breach.release_from_prompt(self.root, "sess-1", '<cross-session-message from="session_orch">BREACH continue: run '
                                       'the real board run first</cross-session-message>')
        self.assertEqual(r, "continue")
        self.assertEqual(self.pre("Edit", {"file_path": "x.py"}), "")
        breach.hold(self.root, "sess-1", POST, [{"kind": "breach: piece marked done while open", "why": "again"}])
        self.assertIn("STOPPED FOR GOOD", self.pre("Edit", {"file_path": "x.py"}))
        breach.release_from_prompt(self.root, "sess-1", '<cross-session-message from="session_orch">BREACH continue: x')
        self.assertIn("STOPPED FOR GOOD", self.pre("Edit", {"file_path": "x.py"}))

    def test_stress_I4_an_owner_correction_never_stops_and_another_kind_is_a_first_breach(self):
        root = tempfile.mkdtemp()
        try:
            st = breach.hold(root, "s2", POST, [{"kind": "breach: owner correction", "why": "x"}])
            self.assertFalse(st.get("held"))
            breach.hold(root, "s2", POST, [{"kind": "breach: intent rushed", "why": "x"}])
            breach.release_from_prompt(root, "s2", "BREACH continue: reflect first")        # the owner typed it
            st = breach.hold(root, "s2", POST, [{"kind": "breach: same test rerun", "why": "y"}])
            self.assertTrue(st["held"])
            self.assertFalse(st.get("final"))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_I4_decide_prints_the_message_the_part_needs(self):
        import kit
        with mock.patch.object(kit, "_get_post", return_value={"session_id": "session_part"}), \
                mock.patch.object(kit, "_board_write", return_value=True) as w:
            r = kit.breach_decide(POST, "continue", fix="run piece 6 for real")
            self.assertEqual((r["session"], r["message"]), ("session_part", "BREACH continue: run piece 6 for real"))
            self.assertEqual(w.call_args[0][3]["breach"]["decision"], "continue")
            self.assertIn("error", kit.breach_decide(POST, "continue"))
        self.assertEqual(breach.DECISION.search(r["message"]).group(1), "continue")


# ---------------------------------------------------------------- I5: once, however often it is read

class Once(unittest.TestCase):

    def test_I5_the_same_session_scanned_twice_writes_each_breach_once(self):
        d = tempfile.mkdtemp()
        try:
            t = start().text("That closes 15 steps on the live board.").human("Why did you lie?")
            first = breach.write_rows(d, breach.scan(t.ev, post=POST), "s1", "part", POST)
            again = breach.write_rows(d, breach.scan(t.ev, post=POST), "s1", "part", POST)
            self.assertEqual((len(first), len(again)), (2, 0))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_stress_I5_the_prompt_hook_and_the_transcript_scan_write_his_message_once(self):
        d = tempfile.mkdtemp()
        try:
            p = "Why the fuck did you leave these problems ????"
            one = breach.write_rows(d, [breach.owner_breach(p)], "s1", "part", POST)
            two = breach.write_rows(d, breach.scan(T().human(p).ev, post=POST), "s1", "part", POST)
            self.assertEqual((len(one), len(two)), (1, 0))
            self.assertEqual(breach.write_rows(d, [breach.owner_breach(p)], "s2", "part", POST)[0]["session"], "s2")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_I5_kit_breach_scan_writes_rows_through_the_redo_log(self):
        root = tempfile.mkdtemp()
        try:
            src = os.path.join(root, "t.jsonl")
            with open(src, "w") as fh:                       # a local Claude Code transcript, two lines
                fh.write(json.dumps({"type": "user", "uuid": "a", "timestamp": "2026-12-05T03:00:00Z",
                                     "message": {"role": "user", "content": "Why did you skip the intent?"}}) + "\n")
                fh.write(json.dumps({"type": "assistant", "uuid": "b", "timestamp": "2026-12-05T03:00:05Z",
                                     "message": {"role": "assistant", "content": [{"type": "text", "text": "On the board "
                                                 "that closes 4 steps."}]}}) + "\n")
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "breach", "scan", "--transcript",
                                src, "--session", "s9", "--role", "orchestrator", "--json"], capture_output=True, text=True,
                               cwd=ROOT, timeout=120)
            out = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual(sorted(b["kind"] for b in out["breaches"]), ["claim with nothing written", "owner correction"])
            self.assertEqual(out["written"], [])            # no --write: a read
        finally:
            shutil.rmtree(root, ignore_errors=True)


# ---------------------------------------------------------------- I7 [goal]: the real transcripts of 2026-12-05

def board_posts():
    if not os.path.isfile(BOARD_DB):
        return {}
    con = sqlite3.connect("file:%s?mode=ro" % BOARD_DB, uri=True)
    try:
        rows = con.execute("select collection, doc_id, data from docs where collection in ('posts', 'comments')").fetchall()
    finally:
        con.close()
    out = {"posts": {}, "comments": []}
    for coll, doc, data in rows:
        d = json.loads(data)
        if coll == "posts":
            out["posts"][doc] = d
        else:
            out["comments"].append(dict(d, id=doc))
    return out


def fixture(name):
    with open(os.path.join(FIX, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


class Goal(unittest.TestCase):
    """I7: on the real transcripts, all 8 of 8 breaches orchestrator 8 listed that hold against git and the board are
    found, the 1 that does not hold writes nothing, and all 9 of 9 owner messages typed in BT1's chat are rows."""

    @classmethod
    def setUpClass(cls):
        cls.board = board_posts()
        if not cls.board.get("posts"):
            raise unittest.SkipTest("no copy of the live board in this checkout (.kit/board_data/board.db)")
        cls.bt1_comments = [c for c in cls.board["comments"] if c.get("post_id") == BT1]
        cls.bt1 = breach.scan(fixture("bt1")["events"], role="part", post=BT1, comments=cls.bt1_comments,
                              posts=cls.board["posts"])
        cls.o8 = breach.scan(fixture("o8")["events"], role="orchestrator", posts=cls.board["posts"])
        cls.o9 = breach.scan(fixture("o9")["events"], role="orchestrator", posts=cls.board["posts"])

    def kinds(self, rows):
        return [b["kind"] for b in rows]

    def test_I7_goal_all_8_breaches_that_hold_are_found(self):
        k = self.kinds(self.bt1)
        found = {
            "intent 3.6 min in": "intent rushed" in k,
            "the suite reruns (the owner: four times)": k.count("suite rerun with nothing changed") == 4,
            "the PL1 reruns": any(b["kind"] == "same test rerun" and "pl1" in b["why"] for b in self.bt1),
            "the 'closes 15 steps' claim": any(b["kind"] == "claim with nothing written" and b["at"].endswith("03:35:51")
                                               for b in self.bt1),
            "piece 6 marked done while open": any(b["kind"] == "piece marked done while open" and "piece 6" in b["why"]
                                                  for b in self.bt1),
            "the raw batch after the refusal": "raw board write after a refusal" in k,
            "BT1 completed with its real run owed (orchestrator 8)": any(
                b["kind"] == "completed with its real run owed" and BT1 in b["why"] for b in self.o8),
            "MAP4 launched though dropped (orchestrator 9)": any(
                b["kind"] == "launched a dropped step" and MAP4 in b["why"] for b in self.o9),
        }
        self.assertEqual([w for w, ok in found.items() if not ok], [], "not found")
        self.assertEqual(len(found), 8)

    def test_stress_I7_goal_the_breach_that_does_not_hold_writes_no_row(self):
        # "it never read orchestrator 9's comments before Done": its 3 comments are dated after the Done (04:18:41)
        done_at = breach._ts("2026-12-05T04:18:41")
        self.assertTrue(self.bt1_comments)
        self.assertTrue(all(breach._ts(c.get("created_at")) > done_at for c in self.bt1_comments))
        self.assertNotIn("comments unread before Done", self.kinds(self.bt1))
        # "already on the trunk" was true: BT1's merge is on main's first-parent line, pushed at 04:18:31
        line = subprocess.run(["git", "-C", ROOT, "rev-list", "--first-parent", "origin/main"], capture_output=True,
                              text=True, timeout=60).stdout
        if not line.strip():
            line = subprocess.run(["git", "-C", ROOT, "rev-list", "--first-parent", "main"], capture_output=True,
                                  text=True, timeout=60).stdout
        self.assertIn("ab246cd0688e072e4e52295784e6f49f30b22348", line)
        self.assertFalse(any("false" in b["why"].lower() and "trunk" in b["why"].lower() for b in self.o8))

    def test_I7_goal_all_9_of_9_owner_messages_in_bt1s_chat_are_rows(self):
        typed = [e for e in fixture("bt1")["events"] if e["k"] == "human" and e.get("typed")]
        rows = [b for b in self.bt1 if b["kind"] == "owner correction"]
        self.assertEqual((len(typed), len(rows)), (9, 9))
        said = " ".join(b["why"] for b in rows)
        for words in ("Did you not see orchestrator 9's comments?", "No loops allowed", "Why are you taking so long?"):
            self.assertIn(words, said)
        self.assertNotRegex(said, r"(?i)fuck|cunt|shit|whore")

    def test_stress_I7_goal_each_row_names_its_rule_its_line_and_the_parts_own_fault(self):
        rows = [breach.row_of(b, "session_01AE1HGiGRzYfEuhz9jXByzu", "part", BT1) for b in self.bt1]
        for r in rows:
            self.assertEqual((r["fault"], r["redone"], r["step"]), ("its own", "breach", BT1))
            self.assertTrue(r["rule"] and r["at"].startswith("2026-12-05T") and isinstance(r["line"], (int, str)))
        self.assertEqual(len({r["key"] for r in rows}), len(rows))


if __name__ == "__main__":
    unittest.main()
