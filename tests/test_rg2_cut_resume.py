#!/usr/bin/env python3
"""RG2: the cut-resume guard applies only to a session's first resume and to a takeover.

The owner, 2026-12-04: "it was only for truncated resumes at the start of an orchestrator session or a hand-over, and it
keeps getting in the way." kit_brief_guard.py refuses a `kit.py resume` cut by a pipe or a redirect only when the
session has no resume stamp yet, or when it is the session's first `resume --role orchestrator` (a takeover).
python3 -m unittest tests.test_rg2_cut_resume -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "kit", "hooks", "kit_brief_guard.py")
INSTALLED = os.path.join(ROOT, ".kit", "hooks", "kit_brief_guard.py")

CUTS = ("python3 -I .kit/kit.py resume 2>&1 | tail -40",
        "python3 -I .kit/kit.py resume --role part --post p1 | head -150",
        "cd x && python3 -I .kit/kit.py resume --full 2>&1 | grep -i cl81",
        "python3 -I .kit/kit.py resume > /dev/null")
ORCH_CUTS = ("python3 -I .kit/kit.py resume --role orchestrator | head -150",
             "python3 -I .kit/kit.py resume --role orchestrator 2>&1 | tail -40",
             "python3 -I .kit/kit.py resume --role=orchestrator | grep LS1")


def run(hook_path, payload, proj, role=None):
    env = dict(os.environ)
    env.pop("KIT_ROLE", None)
    env.pop("CLAUDE_PROJECT_DIR", None)
    if role:
        env["KIT_ROLE"] = role
    return subprocess.run([sys.executable, "-I", hook_path], input=json.dumps(dict(payload, cwd=proj)),
                          capture_output=True, text=True, timeout=30, env=env)


def pre(cmd, sid="s1"):
    p = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}}
    if sid:
        p["session_id"] = sid
    return p


def post(cmd, sid="s1", exit_code=0):
    p = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
         "tool_response": {"stdout": "# Resume", "exit_code": exit_code}}
    if sid:
        p["session_id"] = sid
    return p


class CutResume(unittest.TestCase):
    hook_path = HOOK

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = self.tmp.name
        os.makedirs(os.path.join(self.proj, ".kit"))
        with open(os.path.join(self.proj, ".kit", "config.json"), "w") as fh:
            json.dump({"kit": {"runtime": "claude"}}, fh)

    def tearDown(self):
        self.tmp.cleanup()

    def pre(self, cmd, sid="s1", role=None):
        return run(self.hook_path, pre(cmd, sid), self.proj, role)

    def ran(self, cmd, sid="s1", exit_code=0):
        return run(self.hook_path, post(cmd, sid, exit_code), self.proj)

    # I1: the first resume of a session, cut, is refused for every role
    def test_I1_first_resume_cut_is_refused_for_every_role(self):
        for cmd in CUTS + ORCH_CUTS:
            for role in ("orchestrator", "part", None):
                r = self.pre(cmd, role=role)
                self.assertEqual(r.returncode, 2, (cmd, role, r.stderr))
                self.assertIn("read whole", r.stderr)
                self.assertIn("first", r.stderr)

    def test_stress_I1_a_failed_resume_or_another_sessions_stamp_does_not_count(self):
        # a resume that stopped non-zero (exit 3: board reads first) never read the brief: still the first one
        self.ran("python3 -I .kit/kit.py resume", exit_code=3)
        self.assertEqual(self.pre(CUTS[0]).returncode, 2)
        # another session's stamp is not this session's
        self.ran("python3 -I .kit/kit.py resume", sid="s-other")
        self.assertEqual(self.pre(CUTS[0]).returncode, 2)
        # a command that only mentions resume is not a resume that ran
        self.ran("python3 -I .kit/kit.py train lean-start")
        self.assertEqual(self.pre(CUTS[1]).returncode, 2)
        # the boundary: the very same cut runs once this session read its resume whole
        self.ran("python3 -I .kit/kit.py resume")
        self.assertEqual(self.pre(CUTS[1]).returncode, 0)

    # I2: once the session read its resume whole, later ones may be piped
    def test_I2_later_resume_may_be_piped(self):
        self.ran("python3 -I .kit/kit.py resume --role part --post p1")
        for cmd in CUTS:
            r = self.pre(cmd)
            self.assertEqual(r.returncode, 0, (cmd, r.stderr))

    def test_stress_I2_whole_resume_and_other_commands_always_pass(self):
        for cmd in ("python3 -I .kit/kit.py resume --role orchestrator", "python3 -I .kit/kit.py resume 2>&1",
                    "python3 -I .kit/kit.py train cli | head -5", "python3 -I .kit/kit.py resume; git log | tail -3"):
            self.assertEqual(self.pre(cmd).returncode, 0, cmd)
        # a piped later resume also stamps, so the guard keeps letting the session through
        self.ran("python3 -I .kit/kit.py resume")
        self.ran(CUTS[0])
        self.assertEqual(self.pre(CUTS[2]).returncode, 0)

    # I3: a takeover: the session's first `--role orchestrator` resume is read whole, later ones may be piped
    def test_I3_takeover_first_orchestrator_resume_is_read_whole(self):
        self.ran("python3 -I .kit/kit.py resume --role part --post p1")
        for cmd in ORCH_CUTS:
            r = self.pre(cmd, role="part")
            self.assertEqual(r.returncode, 2, (cmd, r.stderr))
        self.ran("python3 -I .kit/kit.py resume --role orchestrator")
        for cmd in ORCH_CUTS + CUTS:
            r = self.pre(cmd, role="orchestrator")
            self.assertEqual(r.returncode, 0, (cmd, r.stderr))

    def test_stress_I3_orchestrator_stamp_is_per_session_and_not_set_by_a_failed_run(self):
        self.ran("python3 -I .kit/kit.py resume --role orchestrator", sid="s-old-orch")
        self.ran("python3 -I .kit/kit.py resume")
        self.assertEqual(self.pre(ORCH_CUTS[0]).returncode, 2)
        self.ran("python3 -I .kit/kit.py resume --role orchestrator", exit_code=1)
        self.assertEqual(self.pre(ORCH_CUTS[1]).returncode, 2)
        # `--role orchestrator` named after another command is still a takeover resume
        self.assertEqual(self.pre("cd /x && python3 -I .kit/kit.py resume --full --role orchestrator | tail").returncode, 2)
        # the boundary: after its own whole orchestrator resume, the same cut runs
        self.ran("python3 -I .kit/kit.py resume --role orchestrator")
        self.assertEqual(self.pre("cd /x && python3 -I .kit/kit.py resume --full --role orchestrator | tail").returncode, 0)

    # I4: no session id: a first resume cannot be told from a later one, so a cut one stays refused
    def test_I4_no_session_id_stays_refused(self):
        self.ran("python3 -I .kit/kit.py resume", sid=None)
        r = self.pre(CUTS[0], sid=None)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_stress_I4_agy_payload_without_id_is_denied_in_json(self):
        with open(os.path.join(self.proj, ".kit", "config.json"), "w") as fh:
            json.dump({"kit": {"runtime": "agy"}}, fh)
        ran = {"hookEventName": "PostToolUse",
               "toolCall": {"name": "run_command", "args": {"CommandLine": "python3 -I .kit/kit.py resume"}}}
        run(self.hook_path, ran, self.proj)
        cut = {"hookEventName": "PreToolUse",
               "toolCall": {"name": "run_command", "args": {"CommandLine": CUTS[0]}}}
        r = run(self.hook_path, cut, self.proj)
        self.assertEqual(json.loads(r.stdout)["decision"], "deny")
        # with an id, agy behaves like Claude Code: after a whole resume a cut one is allowed
        ran["conversationId"] = cut["conversationId"] = "c1"
        run(self.hook_path, ran, self.proj)
        self.assertEqual(json.loads(run(self.hook_path, cut, self.proj).stdout)["decision"], "allow")


FAKE_KIT = """import os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "argv.log"), "a") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
def read(n, d=""):
    try:
        return open(os.path.join(here, n)).read()
    except OSError:
        return d
sys.stdout.write(read("resume.out"))
sys.exit(int(read("resume.rc", "0") or 0))
"""
CHANGED = "# Resume: what changed since 12:00 UTC (the whole: `kit.py resume --role orchestrator --full`)\n\n## Questions\n- new: Q9 Which name? (`q9`), open\n"
SAME = "Resume: nothing new since 12:00 UTC (the whole: `kit.py resume --role orchestrator --full`).\n"
REPLY = {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "ArtifactData",
         "tool_input": {"action": "set", "collection": "comments", "doc_id": "o5-x",
                        "data": {"from": "orchestrator", "post_id": "_orchestrator", "reply_to": "c1", "text": "Done."}}}


class ReplyRule(unittest.TestCase):
    """The 15-minute rule made useful (asked orch5-owner-rg2-scope-20261204): a reply is refused only when the board
    changed since the session's last resume, and the refusal carries the delta."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = self.tmp.name
        os.makedirs(os.path.join(self.proj, ".kit"))
        with open(os.path.join(self.proj, ".kit", "config.json"), "w") as fh:
            json.dump({"kit": {"runtime": "claude"}}, fh)
        with open(os.path.join(self.proj, ".kit", "kit.py"), "w") as fh:
            fh.write(FAKE_KIT)

    def tearDown(self):
        self.tmp.cleanup()

    def board(self, out, rc=0):
        with open(os.path.join(self.proj, ".kit", "resume.out"), "w") as fh:
            fh.write(out)
        with open(os.path.join(self.proj, ".kit", "resume.rc"), "w") as fh:
            fh.write(str(rc))

    def resumed(self, minutes_ago=0):
        run(HOOK, post("python3 -I .kit/kit.py resume --role orchestrator"), self.proj)
        st = os.path.join(self.proj, ".kit", "run", "brief", "s1")
        t = os.path.getmtime(st) - minutes_ago * 60
        os.utime(st, (t, t))

    def reply(self, payload=REPLY):
        return run(HOOK, payload, self.proj, role="orchestrator")

    def calls(self):
        try:
            with open(os.path.join(self.proj, ".kit", "argv.log")) as fh:
                return fh.read().splitlines()
        except OSError:
            return []

    # I7: nothing changed on the board: the reply goes, however long ago the resume was (no clock)
    def test_I7_nothing_new_the_reply_goes_whatever_the_clock(self):
        self.board(SAME)
        self.resumed(minutes_ago=90)
        r = self.reply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), ["resume --role orchestrator --session s1"])

    def test_stress_I7_never_resumed_is_refused_without_reading_the_board(self):
        self.board(SAME)
        r = self.reply()
        self.assertEqual(r.returncode, 2)
        self.assertIn("never", r.stderr)
        self.assertEqual(self.calls(), [])
        # another session's resume is not this one's
        run(HOOK, post("python3 -I .kit/kit.py resume --role orchestrator", sid="s-other"), self.proj)
        self.assertEqual(self.reply().returncode, 2)
        # the boundary: this session's own resume, long ago, with nothing new since: the reply goes
        self.resumed(minutes_ago=300)
        self.assertEqual(self.reply().returncode, 0)

    # I8: the board changed: refused once, with the delta itself, and the retry goes with no rerun of resume
    def test_I8_board_changed_refused_with_the_delta_then_the_retry_goes(self):
        self.board(CHANGED)
        self.resumed(minutes_ago=1)
        r = self.reply()
        self.assertEqual(r.returncode, 2)
        self.assertIn("board changed since your last resume", r.stderr)
        self.assertIn("Q9 Which name?", r.stderr)
        self.board(SAME)                       # the hook's own read saved the snapshot: the next delta is empty
        self.assertEqual(self.reply().returncode, 0)

    def test_stress_I8_board_cli_reply_and_batch_and_agy_are_judged_the_same(self):
        self.board(CHANGED)
        self.resumed()
        cli = {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Bash",
               "tool_input": {"command": "python3 -I .kit/board_cli.py reply _orchestrator c1 --text 'hi'"}}
        self.assertEqual(self.reply(cli).returncode, 2)
        self.board(SAME)
        self.assertEqual(self.reply(cli).returncode, 0)
        # a part's reply is never judged (no board read at all)
        n = len(self.calls())
        self.assertEqual(run(HOOK, REPLY, self.proj, role="part").returncode, 0)
        self.assertEqual(len(self.calls()), n)

    # I9: the delta cannot be read (resume stops non-zero, e.g. the Artifact board unread): the clock decides
    def test_I9_unreadable_delta_falls_back_to_the_clock(self):
        self.board("READ FIRST", rc=3)
        self.resumed(minutes_ago=2)
        self.assertEqual(self.reply().returncode, 0)

    def test_stress_I9_unreadable_delta_and_an_old_resume_is_refused(self):
        self.board("", rc=1)
        self.resumed(minutes_ago=40)
        r = self.reply()
        self.assertEqual(r.returncode, 2)
        self.assertIn("min ago", r.stderr)
        # the boundary: the same old resume, a board that reads and shows nothing new: the reply goes
        self.board(SAME)
        self.assertEqual(self.reply().returncode, 0)

    # I10: a chat answer: on a turn the owner typed, the delta is put in the orchestrator's context (no refusal)
    def test_I10_owner_turn_gets_the_delta_in_context(self):
        self.board(CHANGED)
        self.resumed()
        r = run(HOOK, {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "where are we?"},
                self.proj, role="orchestrator")
        self.assertEqual(r.returncode, 0)
        self.assertIn("BOARD since your last resume", r.stdout)
        self.assertIn("Q9 Which name?", r.stdout)

    def test_stress_I10_no_context_when_nothing_new_not_typed_or_not_orchestrator(self):
        self.resumed()
        self.board(SAME)
        owner = {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "where are we?"}
        self.assertEqual(run(HOOK, owner, self.proj, role="orchestrator").stdout.strip(), "")
        self.board(CHANGED)
        notice = dict(owner, prompt="<cross-session-message from-session=\"x\">Done. Check post p.</cross-session-message>")
        self.assertEqual(run(HOOK, notice, self.proj, role="orchestrator").stdout.strip(), "")
        self.assertEqual(run(HOOK, owner, self.proj, role="part").stdout.strip(), "")
        # the boundary: the owner's own turn, as orchestrator, gets it
        self.assertIn("Q9", run(HOOK, owner, self.proj, role="orchestrator").stdout)


class RealRepo(unittest.TestCase):
    """I6 [goal]: this repo's installed hook on its own .kit/run/brief: a fresh session's cut resume is refused, a later
    one in the same session runs."""

    def test_I6_installed_hook_on_this_repo(self):
        if not os.path.isfile(INSTALLED):
            self.skipTest("no installed .kit hook in this checkout")
        sid = "rg2-test-" + uuid.uuid4().hex[:8]
        stamps = [os.path.join(ROOT, ".kit", "run", "brief", sid + s) for s in ("", ".orchestrator")]
        try:
            self.assertEqual(run(INSTALLED, pre(CUTS[0], sid), ROOT).returncode, 2)
            run(INSTALLED, post("python3 -I .kit/kit.py resume --role orchestrator", sid), ROOT)
            self.assertEqual(run(INSTALLED, pre(CUTS[0], sid), ROOT).returncode, 0)
            self.assertEqual(run(INSTALLED, pre(ORCH_CUTS[0], sid), ROOT).returncode, 0)
            self.assertEqual(run(INSTALLED, pre(CUTS[0], sid + "-new"), ROOT).returncode, 2)
        finally:
            for p in stamps:
                try:
                    os.remove(p)
                except OSError:
                    pass

    def test_stress_I6_installed_hook_a_failed_resume_and_an_unnamed_session_stay_refused(self):
        if not os.path.isfile(INSTALLED):
            self.skipTest("no installed .kit hook in this checkout")
        sid = "rg2-stress-" + uuid.uuid4().hex[:8]
        stamp = os.path.join(ROOT, ".kit", "run", "brief", sid)
        try:
            run(INSTALLED, post("python3 -I .kit/kit.py resume", sid, exit_code=3), ROOT)
            self.assertEqual(run(INSTALLED, pre(CUTS[0], sid), ROOT).returncode, 2)
            run(INSTALLED, post("python3 -I .kit/kit.py resume", None), ROOT)
            self.assertEqual(run(INSTALLED, pre(CUTS[0], None), ROOT).returncode, 2)
            run(INSTALLED, post("python3 -I .kit/kit.py resume", sid), ROOT)
            self.assertEqual(run(INSTALLED, pre(CUTS[0], sid), ROOT).returncode, 0)
        finally:
            try:
                os.remove(stamp)
            except OSError:
                pass


    def test_I11_real_resume_delta_lets_a_reply_through_on_this_board(self):
        """The real `kit.py resume` on this repo's board: right after a whole orchestrator resume, nothing is new, so
        the reply goes with no clock and no rerun."""
        kp = os.path.join(ROOT, ".kit", "kit.py")
        if not (os.path.isfile(INSTALLED) and os.path.isfile(kp)):
            self.skipTest("no installed kit in this checkout")
        sid = "rg2-real-" + uuid.uuid4().hex[:8]
        files = [os.path.join(ROOT, ".kit", "run", "brief", sid),
                 os.path.join(ROOT, ".kit", "run", "resume", "orchestrator-%s.json" % sid)]
        env = dict(os.environ, KIT_ROLE="orchestrator")
        try:
            r = subprocess.run([sys.executable, "-I", kp, "resume", "--role", "orchestrator", "--session", sid],
                               cwd=ROOT, capture_output=True, text=True, timeout=120, env=env)
            if r.returncode != 0:
                self.skipTest("resume cannot read this board here: exit %d" % r.returncode)
            run(INSTALLED, post("python3 -I .kit/kit.py resume --role orchestrator", sid), ROOT)
            reply = dict(REPLY, session_id=sid)
            got = run(INSTALLED, reply, ROOT, role="orchestrator")
            self.assertEqual(got.returncode, 0, got.stderr[:800])
        finally:
            for p in files:
                try:
                    os.remove(p)
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main()
