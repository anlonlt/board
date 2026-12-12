"""R1j: runtime parity. What a runtime keeps to itself becomes a post (N1 a question tool's question, N3 a timer), the
connectors a project never uses are denied at install (O2), the kit's verbs are compared by runtime with each gap named
(O5), and Appendix F's two features are rows of the platform matrix (O7).

Each case of the step's intent has a test named for it (test_I<n>_...) and a stress variant (test_stress_I<n>_...).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)
try:                                         # under breaks (revert) the module is gone: each test fails, not the import
    from kitcore import runtime_posts as rp
except ImportError:
    rp = None
from kitcore import platform as pl, state  # noqa: E402
import stage_gate  # noqa: E402
import observe_rules  # noqa: E402

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
STEP = "x1-some-step"
ASK = {"questions": [{"question": "Which store should the cache use?", "header": "Cache",
                      "options": [{"label": "Memory", "description": "fast, lost on restart"},
                                  {"label": "SQLite (Recommended)", "description": "kept"},
                                  {"label": "Files", "description": ""}], "multiSelect": False}]}
BALANCED = {"kit": {"autonomy": {"level": "balanced"}}}
FULL_AUTO = {"kit": {"autonomy": {"level": "full_auto"}}}
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY"))}


def load_step0():
    """scripts/step0_scan.py itself (a hook's kitcore() puts .kit/ on the path, whose copy may be older)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("step0_scan_r1j", os.path.join(ROOT, "scripts", "step0_scan.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(t):
    if rp is None:
        t.fail("no kit/kitcore/runtime_posts.py")


class Board:
    """A board in memory: what the hooks write, by collection and id."""

    def __init__(self):
        self.docs = {}

    def write(self, root, coll, doc_id, doc):
        self.docs[(coll, doc_id)] = doc
        return True

    def of(self, coll):
        return {i: d for (c, i), d in self.docs.items() if c == coll}


def payload(tool, ti, sid="s-part", resp=None):
    d = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "session_id": sid,
         "transcript_path": "", "cwd": ROOT}
    if resp is not None:
        d["tool_response"] = resp
    return d


# ---------------------------------------------------------------- N1

class N1Questions(unittest.TestCase):
    def ask(self, ti, env, board=None, read=lambda root, pid: {"train": "platforms"} if pid == STEP else None, cfg=None):
        need(self)
        board = board or Board()
        cfg = cfg if cfg is not None else BALANCED
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(stage_gate, "config", lambda data: cfg), \
                mock.patch.object(stage_gate, "part_of", lambda data, st: env.get("KIT_POST", "")), \
                mock.patch.object(stage_gate, "state_path", lambda root, data: os.path.join(self.tmp, "st.json")):
            return stage_gate.ask_verdict(payload("AskUserQuestion", ti), ROOT, read=read, write=board.write), board

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="r1j-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_I1_background_part_question_is_one_post_with_three_choices_and_a_default(self):
        msg, board = self.ask(ASK, dict(CLEAN, KIT_POST=STEP, KIT_ROLE="part"))
        posts = board.of("posts")
        self.assertEqual(len(posts), 1, posts)
        (qid, q), = posts.items()
        self.assertEqual(q["options"], ["Memory", "SQLite", "Files"])
        self.assertEqual(q["default_option"], "SQLite")
        self.assertEqual(q["parent"], STEP)
        self.assertEqual(q["kind"], "question")
        self.assertEqual(q["train"], "platforms")
        self.assertTrue(q["deadline"])
        self.assertEqual(state.view(q), "default")          # a default with its due time: the Default colour
        self.assertIn(qid, msg)                               # refused, naming the post: the part goes on
        self.assertIn("SQLite", msg)

    def test_stress_I1_same_question_again_is_the_same_post_and_odd_inputs(self):
        env = dict(CLEAN, KIT_POST=STEP)
        _, b1 = self.ask(ASK, env)
        _, b2 = self.ask(ASK, env)
        self.assertEqual(set(b1.of("posts")), set(b2.of("posts")))      # asked twice: one post, never two
        odd = {"questions": [
            {"question": "Pick one", "header": "", "options": [{"label": "A"}, {"label": "B"}]},           # no recommended
            {"question": "Only one option", "options": [{"label": "Solo"}]},                                 # not a choice
            {"question": "", "options": [{"label": "X"}, {"label": "Y"}]},                                   # no question
            {"question": "Late default", "options": [{"label": "P"}, {"label": "Q"}, {"label": "R (Recommended)"}],
             "multiSelect": True}]}
        _, b = self.ask(odd, env)
        got = sorted(b.of("posts").values(), key=lambda d: d["title"])
        self.assertEqual([d["title"] for d in got], ["Late default", "Pick one"])
        self.assertEqual(got[0]["default_option"], "R")
        self.assertIn("Several may apply", got[0]["body"])
        self.assertEqual(got[1]["default_option"], "A")
        bad = Board()
        bad.write = lambda *a: False                                      # the board is down
        msg, _ = self.ask(ASK, env, board=bad)
        self.assertIn("kit.py ask", msg)                                  # still refused: a dead dialog is never shown

    def test_I10_full_auto_part_decides_with_the_recommended_option_and_files_nothing(self):
        msg, board = self.ask(ASK, dict(CLEAN, KIT_POST=STEP), cfg=FULL_AUTO)
        self.assertEqual(board.of("posts"), {})                          # the board takes no such question (R17)
        self.assertIn("DECIDE", msg)
        self.assertIn("**SQLite**", msg)                                 # the recommended option, named
        self.assertIn("--needs", msg)

    def test_stress_I10_the_filed_post_passes_the_boards_own_gate(self):
        need(self)
        import importlib.util
        spec = importlib.util.spec_from_file_location("pg_r1j", os.path.join(ROOT, "kit", "board", "post_gate.py"))
        pg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pg)
        qid, q = rp.question_posts(ASK, STEP, now=NOW)[0]
        self.assertIsNone(pg.check_post(qid, q, None, BALANCED)[2])
        self.assertIsNotNone(pg.check_post(qid, q, None, FULL_AUTO)[2])
        _, t, _ = rp.timer_post("ScheduleWakeup", {"delaySeconds": 60, "prompt": "p"}, "s", now=NOW)
        self.assertIsNone(pg.check_post("t-x", t, None, FULL_AUTO)[2])     # a timer is no question: taken on full_auto

    def test_I1_answer_reaches_a_dead_sessions_successor(self):
        need(self)
        qid, q = rp.question_posts(ASK, STEP, session="s-dead", now=NOW)[0]
        posts = {STEP: {"title": "step"}, qid: q}
        open_lines = rp.step_question_lines(posts, {}, STEP, now=NOW)
        self.assertIn("open, default **SQLite**", open_lines[0])
        comments = {"c1": {"post_id": qid, "answer": "Files", "created_at": "2026-12-11T13:00:00Z", "from": "owner"}}
        lines = rp.step_question_lines(posts, comments, STEP, now=NOW)
        self.assertIn("answered **Files**", lines[0])

    def test_stress_I1_successor_sees_default_applied_after_the_deadline_and_latest_answer(self):
        need(self)
        qid, q = rp.question_posts(ASK, STEP, now=NOW, hours=1)[0]
        later = NOW + timedelta(hours=2)
        self.assertIn("the default applies", rp.step_question_lines({qid: q}, {}, STEP, now=later)[0])
        comments = {"a": {"post_id": qid, "answer": "Memory", "created_at": "2026-12-11T13:00:00Z"},
                    "b": {"post_id": qid, "answer": "Files", "created_at": "2026-12-11T14:00:00Z"},
                    "c": {"post_id": "other", "answer": "Nope", "created_at": "2026-12-11T15:00:00Z"}}
        self.assertIn("answered **Files**", rp.step_question_lines({qid: q}, comments, STEP, now=later)[0])
        self.assertEqual(rp.step_question_lines({qid: dict(q, parent="another")}, comments, STEP), [])

    def test_I7_interactive_session_shows_its_dialog_and_records_the_answer_once(self):
        msg, board = self.ask(ASK, dict(CLEAN))                  # no KIT_POST, no part role, not a remote session
        self.assertEqual(msg, "")
        self.assertEqual(board.of("posts"), {})
        b = Board()
        resp = {"questions": ASK["questions"], "answers": {"Which store should the cache use?": "Files"}}
        with mock.patch.object(stage_gate, "part_of", lambda data, st: STEP), \
                mock.patch.object(stage_gate, "state_path", lambda root, data: os.path.join(self.tmp, "st.json")):
            for _ in range(2):
                stage_gate.ask_answered(payload("AskUserQuestion", ASK, sid="s-owner", resp=resp), ROOT, write=b.write)
        cs = b.of("comments")
        self.assertEqual(len(cs), 1, cs)                              # recorded once
        c = next(iter(cs.values()))
        self.assertEqual((c["post_id"], c["answer"]), (STEP, "Files"))

    def test_stress_I7_no_answer_no_comment_and_remote_part_is_unattended(self):
        b = Board()
        with mock.patch.object(stage_gate, "part_of", lambda data, st: STEP), \
                mock.patch.object(stage_gate, "state_path", lambda root, data: os.path.join(self.tmp, "st.json")):
            stage_gate.ask_answered(payload("AskUserQuestion", ASK, resp="the user declined"), ROOT, write=b.write)
            stage_gate.ask_answered(payload("Bash", {"command": "ls"}, resp={"answers": {"x": "y"}}), ROOT, write=b.write)
        self.assertEqual(b.of("comments"), {})
        need(self)
        with mock.patch.object(pl, "is_remote_session", lambda: True):    # a web part: no one at its dialog
            msg, board = self.ask(ASK, dict(CLEAN, KIT_POST=""), board=Board())
        # KIT_POST empty: part_of finds no step, so nothing is filed even remote: never a post under no step
        self.assertEqual(board.of("posts"), {})


class CrossEntry(unittest.TestCase):
    """N1 reached from another entry point: .kit/hook.py's dispatch (the line Claude Code's settings run)."""

    def test_I1_hook_dispatch_refuses_the_dialog_in_a_launched_part(self):
        need(self)
        tmp = tempfile.mkdtemp(prefix="r1j-x-")
        self.addCleanup(shutil.rmtree, tmp, True)
        d = payload("AskUserQuestion", ASK)
        d["cwd"] = tmp
        env = dict(CLEAN, KIT_POST=STEP, KIT_ROLE="part", CLAUDE_PROJECT_DIR=tmp, KIT_HOOK_RUNTIME="cli")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hook.py"), "cli", "PreToolUse"],
                           input=json.dumps(d), capture_output=True, text=True, env=env, cwd=tmp, timeout=60)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("N1", r.stderr)                     # no board in the scratch project: NOT ASKED, with kit.py ask

    def test_stress_I1_hook_dispatch_lets_other_tools_and_interactive_sessions_pass(self):
        tmp = tempfile.mkdtemp(prefix="r1j-x-")
        self.addCleanup(shutil.rmtree, tmp, True)
        d = payload("AskUserQuestion", ASK)
        d["cwd"] = tmp
        env = dict(CLEAN, CLAUDE_PROJECT_DIR=tmp, KIT_HOOK_RUNTIME="cli")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hook.py"), "cli", "PreToolUse"],
                           input=json.dumps(d), capture_output=True, text=True, env=env, cwd=tmp, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("N1", r.stderr)


# ---------------------------------------------------------------- N3

class N3Timers(unittest.TestCase):
    def test_I3_wakeup_is_one_default_post_with_its_time_and_cancel_closes_it(self):
        need(self)
        pid, doc, close = rp.timer_post("ScheduleWakeup", {"delaySeconds": 1200, "prompt": "/loop check CI",
                                                           "reason": "watching CI"}, "s-orch", now=NOW)
        self.assertFalse(close)
        self.assertEqual(doc["due"], "2026-12-11T12:20:00Z")
        self.assertEqual(doc["session_id"], "s-orch")
        self.assertEqual(doc["parent"], "_orchestrator")
        self.assertEqual(state.view(doc), "default")
        pid2, doc2, _ = rp.timer_post("ScheduleWakeup", {"delaySeconds": 60, "prompt": "/loop check CI"}, "s-orch", now=NOW)
        self.assertEqual(pid, pid2)                                    # set again: the same post, its time moved
        self.assertEqual(doc2["due"], "2026-12-11T12:01:00Z")
        pid3, doc3, close3 = rp.timer_post("ScheduleWakeup", {"stop": True}, "s-orch", now=NOW)
        self.assertEqual((pid3, doc3, close3), (pid, None, True))
        c = rp.timer_post("CronCreate", {"cron": "*/30 * * * *", "prompt": "check parts"}, "s-orch", now=NOW,
                          tool_response={"id": "job42"})
        d = rp.timer_post("CronDelete", {"id": "job42"}, "s-orch", now=NOW)
        self.assertEqual(c[0], d[0])
        self.assertTrue(d[2])
        self.assertEqual(c[1]["due"], "*/30 * * * *")

    def test_stress_I3_hook_writes_it_and_odd_calls_write_nothing(self):
        need(self)
        self.assertIsNone(rp.timer_post("ScheduleWakeup", {"delaySeconds": "soon"}, "s", now=NOW))
        self.assertIsNone(rp.timer_post("Bash", {"command": "sleep 5"}, "s", now=NOW))
        self.assertIsNone(rp.timer_post("CronDelete", {}, "s", now=NOW))
        self.assertIsNone(rp.timer_post("CronCreate", {}, "s", now=NOW))
        trig = rp.timer_post("mcp__claude-code-remote__create_trigger", {"name": "nightly", "cron_expression": "0 2 * * *"},
                             "s", now=NOW)
        self.assertEqual(trig[1]["due"], "0 2 * * *")
        writes = []
        d = {"tool_name": "ScheduleWakeup", "tool_input": {"delaySeconds": 300, "prompt": "p"}, "session_id": "s-9",
             "hook_event_name": "PostToolUse"}
        with mock.patch.dict(os.environ, dict(CLEAN, KIT_POST=STEP), clear=True):
            got = observe_rules.timer_note(ROOT, d, write=lambda cmd, i, doc: writes.append((cmd, i, doc)) or True)
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][2]["parent"], STEP)                 # a part's timer sits under its step
        self.assertEqual(got, writes[0][1])
        names = [fn.__name__ for fn, on in observe_rules.ROUTES["PostToolUse"] if "cli" in on and on["cli"] and
                 __import__("re").fullmatch(on["cli"], "CronCreate")]
        self.assertIn("timers_main", names)                          # wired: the hook runs on the timer tools

    def test_I8_takeover_brief_names_an_orphaned_timer(self):
        need(self)
        from kitcore import resume_cmd
        _, doc, _ = rp.timer_post("ScheduleWakeup", {"delaySeconds": 600, "prompt": "/loop watch"}, "s-dead", now=NOW)
        posts = {"t-1": doc}
        lines = resume_cmd.timer_lines(posts, "_orchestrator", "s-new", now=NOW)
        self.assertTrue(any("s-dead" in ln and "re-arm" in ln for ln in lines), lines)
        self.assertEqual(resume_cmd.timer_lines(posts, "_orchestrator", "s-dead", now=NOW), [])   # its own: nothing

    def test_stress_I8_due_closed_and_other_owners(self):
        need(self)
        from kitcore import resume_cmd
        _, doc, _ = rp.timer_post("mcp__claude-code-remote__create_trigger", {"name": "p", "run_at": "2026-12-11T12:01:00Z"},
                                  "s-me", now=NOW)
        later = NOW + timedelta(minutes=5)
        lines = resume_cmd.timer_lines({"t-1": doc}, "_orchestrator", "s-me", now=later)
        self.assertTrue(any("t-1" in ln for ln in lines))                                     # due: listed
        _, wk, _ = rp.timer_post("ScheduleWakeup", {"delaySeconds": 60, "prompt": "p"}, "s-me", now=NOW)
        self.assertEqual(rp.due_timer_lines({"t-w": wk}, now=later), [])                    # a wakeup fires by itself
        self.assertEqual(resume_cmd.timer_lines({"t-1": dict(doc, status="closed")}, "_orchestrator", "s-x", now=later), [])
        self.assertEqual(resume_cmd.timer_lines({"t-1": dict(doc, parent=STEP)}, "_orchestrator", "s-x", now=later), [])
        cron = rp.timer_post("CronCreate", {"cron": "0 * * * *", "prompt": "p"}, "s-me", now=NOW)[1]
        self.assertEqual(rp.due_timer_lines({"t-2": cron}, now=later), [])                 # a schedule is never "due"


class ReviewFindings(unittest.TestCase):
    """The /code-review of the branch (2026-12-11): each finding, a test that fails without its fix."""

    def test_stress_I8_a_live_sessions_timer_is_never_called_gone(self):
        need(self)
        from kitcore import resume_cmd
        _, a, _ = rp.timer_post("CronCreate", {"cron": "*/30 * * * *", "prompt": "check"}, "s-a", now=NOW)
        _, b, _ = rp.timer_post("CronCreate", {"cron": "0 * * * *", "prompt": "other"}, "s-b", now=NOW)
        posts = {"t-a": a, "t-b": b}
        lines = "\n".join(resume_cmd.timer_lines(posts, "_orchestrator", "s-me", now=NOW, alive={"s-a"}))
        self.assertNotIn("t-a", lines)                     # s-a runs: its timer is not re-armed twice
        self.assertIn("t-b", lines)
        self.assertIn("(gone)", lines)
        unknown = "\n".join(resume_cmd.timer_lines(posts, "_orchestrator", "s-me", now=NOW, alive=None))
        self.assertIn("only once its session is gone", unknown)          # no list: never "gone" blindly
        _, w, _ = rp.timer_post("ScheduleWakeup", {"delaySeconds": 60, "prompt": "p"}, "session_web1", now=NOW,
                                hook_session="uuid-1")
        self.assertEqual(rp.orphan_timer_lines({"t-w": w}, "uuid-1", alive=set()), [])   # its own, by either id

    def test_stress_I3_a_cron_cancel_finds_its_post_by_job_and_a_session_end_closes_its_wakeups(self):
        need(self)
        pid, doc, _ = rp.timer_post("CronCreate", {"cron": "*/5 * * * *", "prompt": "p"}, "s", now=NOW,
                                    tool_response={"id": "job-7x"})
        moved = dict(doc, job="job-7x")
        self.assertEqual(rp.close_targets({"t-other-id": moved}, "CronDelete", {"id": "job-7x"}, "s"), ["t-other-id"])
        self.assertEqual(rp._job_id("Scheduled job abc123 for */5 * * * *"), "abc123")
        self.assertEqual(rp._job_id("the id of the job is unknown"), "")                   # no word taken for an id
        _, w, _ = rp.timer_post("ScheduleWakeup", {"delaySeconds": 60, "prompt": "p"}, "s-end", now=NOW)
        self.assertEqual(rp.session_end_targets({"t-w": w, "t-c": doc}, ["s-end"]), ["t-w"])
        writes = []
        d = {"tool_name": "CronDelete", "tool_input": {"id": "job-7x"}, "session_id": "s", "hook_event_name": "PostToolUse"}
        got = observe_rules.timer_note(ROOT, d, write=lambda cmd, i, x: writes.append((cmd, i)) or True,
                                       read=lambda: {"t-other-id": moved})
        self.assertEqual((got, writes), ("t-other-id", [("update", "t-other-id")]))
        ended = observe_rules.timers_end(ROOT, {"session_id": "s-end"}, write=lambda *a: True, read=lambda: {"t-w": w})
        self.assertEqual(ended, ["t-w"])

    def test_stress_I4_turning_the_deny_off_undoes_the_kits_own_lines_only(self):
        need(self)
        s = {"deniedMcpServers": [{"serverName": "mine"}]}
        rp.merge_deny(s, ["claude.ai Google Drive"])
        self.assertEqual(rp.merge_deny(s, [], before=["claude.ai Google Drive"]), 1)
        self.assertEqual(s["deniedMcpServers"], [{"serverName": "mine"}])               # the project's own kept
        self.assertEqual(rp.server_of("mcp__easel"), "easel")                              # a bare server permission
        self.assertEqual(rp.deny_candidates(["mcp__easel__chart"], [rp.server_of("mcp__easel")]), [])
        t = tempfile.mkdtemp(prefix="r1j-o2b-")
        self.addCleanup(shutil.rmtree, t, True)
        for i in range(450):                                                               # past the old 400-file cap
            with open(os.path.join(t, "n%03d.md" % i), "w") as fh:
                fh.write("note %d\n" % i)
        with open(os.path.join(t, "zz.md"), "w") as fh:
            fh.write("https://Docs.Google.com/document/d/1AbCdEfGhIjKlMnOp/edit\n")         # another case
        got = load_step0().detect_connector_deny(t, tools=["mcp__claude_ai_Google_Drive__read"])
        self.assertEqual(got["deny"], [])

    def test_stress_I1_only_the_full_auto_refusal_makes_the_part_decide_and_a_repeat_keeps_the_post(self):
        need(self)
        tmp = tempfile.mkdtemp(prefix="r1j-g-")
        self.addCleanup(shutil.rmtree, tmp, True)
        two = {"questions": [ASK["questions"][0], {"question": "Second?", "options": [{"label": "X"}, {"label": "Y"}]}]}
        board = Board()
        bad = lambda root, qid, doc, cfg: "a title rule" if doc["title"] == "Second?" else ""   # noqa: E731
        with mock.patch.dict(os.environ, dict(CLEAN, KIT_POST=STEP), clear=True), \
                mock.patch.object(stage_gate, "config", lambda data: BALANCED), \
                mock.patch.object(stage_gate, "_gate_error", bad), \
                mock.patch.object(stage_gate, "part_of", lambda data, st: STEP), \
                mock.patch.object(stage_gate, "state_path", lambda root, data: os.path.join(tmp, "st.json")):
            msg = stage_gate.ask_verdict(payload("AskUserQuestion", two), ROOT, read=lambda r, p: None, write=board.write)
            self.assertNotIn("DECIDE", msg)                       # not R17: never "decide on full_auto"
            self.assertEqual(len(board.of("posts")), 1)          # the accepted question is filed
            self.assertIn("a title rule", msg)
            answered = Board()
            stage_gate.ask_verdict(payload("AskUserQuestion", ASK), ROOT, write=answered.write,
                                   read=lambda r, p: {"status": "closed", "answer": "Files", "default_option": "SQLite"})
            self.assertEqual(answered.of("posts"), {})           # asked again: the answered post is not reset

    def test_stress_I7_a_remote_session_the_owner_chats_in_shows_its_dialog(self):
        tmp = tempfile.mkdtemp(prefix="r1j-r-")
        self.addCleanup(shutil.rmtree, tmp, True)
        tr = os.path.join(tmp, "t.jsonl")
        with open(tr, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "please fix the cache"}}) + "\n")
        with mock.patch.dict(os.environ, dict(CLEAN), clear=True), mock.patch.object(pl, "is_remote_session", lambda: True):
            self.assertFalse(stage_gate.unattended({"transcript_path": tr}, ROOT))
            with open(tr, "w") as fh:
                fh.write(json.dumps({"type": "user", "message": {"content": "Your prompt is printed by `python3 -I "
                                     ".kit/kit.py resume --role part --post x1-some-step`"}}) + "\n")
            self.assertTrue(stage_gate.unattended({"transcript_path": tr}, ROOT))


# ---------------------------------------------------------------- O2

TOOLS = ["mcp__claude_ai_Gmail__search_threads", "mcp__claude_ai_Vercel__deploy", "mcp__claude_ai_Google_Drive__read_file",
         "mcp__claude-code-remote__send_message", "mcp__claude-in-chrome__navigate", "mcp__easel__chart", "Bash", "Read"]


class O2Deny(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="r1j-o2-")
        self.addCleanup(shutil.rmtree, self.t, True)

    def test_I4_step0_surveys_and_install_writes_the_deny_keeping_the_projects_own(self):
        need(self)
        step0_scan = load_step0()
        os.makedirs(os.path.join(self.t, "docs"))
        with open(os.path.join(self.t, "docs", "plan.md"), "w") as fh:
            fh.write("Spec: https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit\n")
        got = step0_scan.detect_connector_deny(self.t, tools=TOOLS)
        self.assertEqual(got["deny"], ["claude.ai Gmail", "claude.ai Vercel", "easel"])
        self.assertIn("claude.ai Google Drive", got["kept"])          # the project's doc lives there
        self.assertNotIn("claude-code-remote", got["deny"])           # the kit's own
        self.assertNotIn("claude-in-chrome", got["deny"])             # a browser: the kit's way to read a page
        os.makedirs(os.path.join(self.t, ".claude"))
        with open(os.path.join(self.t, ".claude", "settings.json"), "w") as fh:
            json.dump({"deniedMcpServers": [{"serverName": "claude.ai Vercel"}], "hooks": {"Stop": []}}, fh)
        import install
        log = []
        install.merge_connector_deny(self.t, False, log, got["deny"])
        s = json.load(open(os.path.join(self.t, ".claude", "settings.json")))
        self.assertEqual([e["serverName"] for e in s["deniedMcpServers"]], ["claude.ai Vercel", "claude.ai Gmail", "easel"])
        self.assertIn("hooks", s)                                    # the rest of its settings kept
        self.assertTrue(log)

    def test_stress_I4_no_tools_recorded_denies_nothing_and_merge_never_doubles(self):
        need(self)
        step0_scan = load_step0()
        self.assertEqual(step0_scan.detect_connector_deny(self.t)["deny"], [])     # never a guess
        s = {}
        self.assertEqual(rp.merge_deny(s, ["a", "a", "b"]), 2)
        self.assertEqual(rp.merge_deny(s, ["b", "a"]), 0)
        self.assertEqual(rp.merge_deny({}, []), 0)
        self.assertEqual(rp.server_of("mcp__claude_ai_Google_Calendar__list_events"), "claude.ai Google Calendar")
        self.assertEqual(rp.server_of("TaskCreate"), "")
        import install
        install.merge_connector_deny(self.t, False, [], [])
        self.assertFalse(os.path.exists(os.path.join(self.t, ".claude", "settings.json")))   # nothing to deny: no file
        os.makedirs(os.path.join(self.t, ".claude"))
        with open(os.path.join(self.t, ".claude", "settings.json"), "w") as fh:
            json.dump({"permissions": {"allow": ["mcp__claude_ai_Gmail__search_threads"]}}, fh)
        got = step0_scan.detect_connector_deny(self.t, tools=TOOLS)
        self.assertNotIn("claude.ai Gmail", got["deny"])              # allowed by the project: used


# ---------------------------------------------------------------- O5

class O5Parity(unittest.TestCase):
    def test_I5_every_verb_event_and_feature_has_a_tool_or_a_recorded_line_on_each_runtime(self):
        need(self)
        rows = rp.parity_rows()
        names = [f for f, _ in rows]
        for v in pl.TOOLS["web"]:
            self.assertIn(v, names)                                   # built from the matrix, not a copy of it
        self.assertIn("feature:mcp_link_reader", names)
        self.assertEqual(rp.parity_gaps(rows), [], rp.parity_table(rows))

    def test_stress_I5_a_verb_on_one_runtime_only_is_a_gap(self):
        need(self)
        tools = {rt: dict(v) for rt, v in pl.TOOLS.items()}
        tools["web"]["teleport"] = "Teleport"
        rows = rp.parity_rows(tools=tools, hook_rows={"web": ("Zap",), "cli": (), "agy": ()}, features={"x": ("agy",)})
        gaps = rp.parity_gaps(rows)
        self.assertIn(("teleport", "cli"), gaps)
        self.assertIn(("teleport", "agy"), gaps)
        self.assertIn(("hook:Zap", "agy"), gaps)
        self.assertIn(("feature:x", "web"), gaps)
        self.assertIn("**GAP**", rp.parity_table(rows))

    def test_I9_outside_agy_question_and_timers_are_covered_by_a_recorded_reason_not_a_hook(self):
        need(self)
        self.assertIsNone(pl.tool_pattern("ask", "agy"))
        self.assertIsNone(pl.tool_pattern("scheduled", "agy"))
        by = dict(rp.parity_rows())
        self.assertTrue(by["ask"]["agy"].startswith("equivalent:"))
        self.assertTrue(by["scheduled"]["agy"].startswith("reason:"))
        on_agy = [fn.__name__ for fn, on in observe_rules.ROUTES["PostToolUse"] if "agy" in on]
        self.assertNotIn("timers_main", on_agy)

    def test_stress_I9_parity_command_exits_on_a_gap(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "parity"],
                           capture_output=True, text=True, timeout=120, cwd=ROOT, env=CLEAN)
        self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
        self.assertIn("| feature |", r.stdout)


# ---------------------------------------------------------------- O7

class O7Rows(unittest.TestCase):
    def test_I6_suggest_where_a_step_runs_and_tests_go_to_web_only_when_busy(self):
        need(self)
        self.assertIn("test_overflow", pl.PLATFORM_RULES)
        self.assertIn("runner_options", pl.PLATFORM_RULES)
        self.assertEqual(pl.PLATFORM_RULES["test_overflow"]["cli"], "web")      # can start a cloud session
        self.assertEqual(pl.PLATFORM_RULES["test_overflow"]["agy"], "wait")     # cannot: waits for room
        free = [p for p, _ in pl.suggest_runner(["git", "private"])]
        busy = [p for p, _ in pl.suggest_runner(["git", "private"], busy=True)]
        self.assertEqual(pl.PLATFORM_PROFILES[free[0]]["host"], "local")
        self.assertNotEqual(pl.PLATFORM_PROFILES[busy[0]]["host"], "local")     # D5: the web for a busy computer
        self.assertEqual(sorted(free), sorted(busy))

    def test_stress_I6_needs_nothing_meets_and_unknown_needs(self):
        need(self)
        self.assertEqual(pl.suggest_runner(["user_browser"]), [])               # no profile has the owner's Chrome
        self.assertEqual(pl.suggest_runner(["teleport"]), [])                   # unknown need: nothing suggested blind
        local = [p for p, _ in pl.suggest_runner(["local_files"], busy=True)]
        self.assertTrue(local and all(pl.PLATFORM_PROFILES[p]["host"] == "local" for p in local))
        self.assertNotIn("arena", [p for p, _ in pl.suggest_runner(["private"])])
        for p, row in pl.PLATFORM_RULES["test_overflow"].items():               # never web where no cloud start exists
            if pl.PLATFORM_PROFILES[p].get("cloud_start", "none") == "none":
                self.assertEqual(row, "wait")




import guard_rules  # noqa: E402


class _FakeStore:
    """A board that answers: posts by session, comments written."""
    def __init__(self, posts=None, up=True):
        self.posts, self.up, self.written = dict(posts or {}), up, {}

    def server_docs(self, coll, repo_root=None):
        return dict(self.posts) if self.up else {}

    def write(self, cmd, coll, doc_id, doc, repo_root=None):
        if not self.up:
            return False
        self.written[doc_id] = doc
        return True


class O5hMessages(unittest.TestCase):
    """O5h: a long message is never refused for a retry: its text is a comment, the send its pointer."""

    def send(self, store, args, claude=True, env=None):
        import io
        data = {"tool_name": "SendMessage", "tool_input": args, "session_id": "s-1", "cwd": ROOT}
        if not claude:
            data = {"toolCall": {"name": "send_message", "args": args}}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(guard_rules, "_load_board_store", lambda root: store), \
                mock.patch.dict(os.environ, dict({"KIT_POST": "r1j-x"}, **(env or {})), clear=False), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            rc = guard_rules.send_main(data, claude)
        return rc, out.getvalue(), err.getvalue()

    def test_I11_long_message_becomes_comment_and_pointer(self):
        store = _FakeStore({"p-part": {"session_id": "part-7"}})
        text = "detail " * 60
        rc, out, _ = self.send(store, {"to": "part-7", "message": text})
        self.assertEqual(rc, 0)
        (cid, doc), = store.written.items()
        self.assertEqual(doc["post_id"], "p-part")                   # the receiver's post
        self.assertEqual(doc["text"], text)                          # the whole text, once
        new = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(new["permissionDecision"], "allow")
        msg = new["updatedInput"]["message"]
        self.assertIn(cid, msg)
        self.assertLessEqual(len(msg), guard_rules.MESSAGE_CEILING)
        self.assertEqual(new["updatedInput"]["to"], "part-7")       # the rest of the call kept

    def test_stress_I11_unknown_receiver_goes_under_the_senders_step(self):
        store = _FakeStore({"p-part": {"session_id": "part-7"}})
        rc, out, _ = self.send(store, {"to": "orch", "message": "é" * 5000})
        (doc,) = store.written.values()
        self.assertEqual((rc, doc["post_id"]), (0, "r1j-x"))
        with mock.patch.dict(os.environ, {"KIT_POST": ""}):
            store2 = _FakeStore()
            self.send(store2, {"to": "orch", "message": "y" * 400}, env={"KIT_POST": ""})
        self.assertEqual(list(store2.written.values())[0]["post_id"], "_orchestrator")

    def test_I12_the_same_message_twice_is_one_comment(self):
        store = _FakeStore()
        a = self.send(store, {"to": "o", "message": "z" * 300})[1]
        b = self.send(store, {"to": "o", "message": "z" * 300})[1]
        self.assertEqual(len(store.written), 1)
        self.assertEqual(a, b)
        self.send(store, {"to": "o", "message": "w" * 300})
        self.assertEqual(len(store.written), 2)                      # another text, another comment

    def test_I13_agy_is_told_the_comment_already_written(self):
        store = _FakeStore()
        rc, out, _ = self.send(store, {"Recipient": '"parent"', "Message": "q" * 300}, claude=False)
        v = json.loads(out)
        (cid,) = store.written
        self.assertEqual((rc, v["decision"]), (0, "deny"))
        self.assertIn(cid, v["reason"])
        pointer = v["reason"].split("Send only: ", 1)[1]
        rc2, out2, _ = self.send(store, {"Recipient": '"parent"', "Message": pointer}, claude=False)
        self.assertEqual(json.loads(out2)["decision"], "allow")      # the retry is the pointer alone

    def test_I15_shapes_rewritten_push_question_still_refused(self):
        store = _FakeStore()
        rc, out, _ = self.send(store, {"to": "o", "message": "a\n| x | y |\n"})
        self.assertEqual(rc, 0)
        self.assertEqual(len(store.written), 1)
        rc, _, err = self.send(store, {"to": "o", "message": "Should I push it?"})
        self.assertEqual(rc, 2)
        rc, out, _ = self.send(store, {"to": "o", "message": guard_rules.FORWARD + " x" * 400})
        self.assertEqual((rc, out), (0, ""))                         # the clerk's forward untouched
        self.assertEqual(len(store.written), 1)

    def test_I16_board_down_refuses_and_names_the_comment(self):
        store = _FakeStore(up=False)
        rc, _, err = self.send(store, {"to": "o", "message": "k" * 300})
        self.assertEqual(rc, 2)
        self.assertIn("could not be written", err)
        self.assertRegex(err, r"comment msg-[0-9a-f]{10} under r1j-x")

    def test_I14_web_without_a_local_board_is_the_refusal(self):
        """[outside] on web the board is the Artifact: board_store.write reaches only a local server, so I16's path."""
        self.test_I16_board_down_refuses_and_names_the_comment()


AUDIT = {"audit": {"queries": ["x"], "hits": 1, "classes": {"change": 1}, "tests": ["t [cross-entry]"], "at": "2026-12-11T00:00:00Z"}}


class IntentBeforeCode(unittest.TestCase):
    """I19: code waits for the intent's cases on the post; cases written only in the form are sent there by the gate."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="r1j-intent-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, ".kit", "run", "form"))
        os.makedirs(os.path.join(self.root, "kit"))
        self.data = {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(self.root, "kit", "x.py")},
                     "cwd": self.root, "session_id": "s-intent-%s-%d" % (self._testMethodName, os.getpid())}
        self.form = sys.modules.get("kitcore.form") or __import__("kitcore.form", fromlist=["form"])

    def gate(self, post, writes=None):
        def kitcore(root, name):
            return self.form if name == "form" else None
        w = writes if writes is not None else []
        with mock.patch.dict(os.environ, {"KIT_POST": "p-i"}), \
                mock.patch("sessions.kitcore", kitcore), \
                mock.patch.object(stage_gate, "_write_doc", lambda *a, **k: w.append((a, k)) or True):
            return stage_gate.decide(self.data, self.root, read=lambda r, p: post)

    def test_I19_audit_without_intent_is_not_yet(self):
        msg, why = self.gate(dict(AUDIT))
        self.assertEqual(why, "no intent")
        self.assertIn("## intent", msg)

    def test_I19_intent_in_the_form_is_sent_and_the_edit_passes(self):
        with open(os.path.join(self.root, ".kit", "run", "form", "p-i.md"), "w") as fh:
            fh.write("## intent\ngoal: \"g\"\n- I1: one\n- I2: two\n- I3 [outside]: three\n\n## artifacts\n")
        writes = []
        msg, why = self.gate(dict(AUDIT), writes)
        self.assertEqual(msg, "")
        (args, kw), = writes
        self.assertEqual(len(kw["data"]["intent"]["cases"]), 3)

    def test_I19_a_board_that_cannot_take_the_intent_never_traps_the_part(self):
        with open(os.path.join(self.root, ".kit", "run", "form", "p-i.md"), "w") as fh:
            fh.write("## intent\n- I1: one\n- I2: two\n- I3 [outside]: three\n")

        def kitcore(root, name):
            return self.form if name == "form" else None
        with mock.patch.dict(os.environ, {"KIT_POST": "p-i"}), mock.patch("sessions.kitcore", kitcore), \
                mock.patch.object(stage_gate, "_write_doc", lambda *a, **k: False):
            self.assertEqual(stage_gate.decide(self.data, self.root, read=lambda r, p: dict(AUDIT))[0], "")

    def test_stress_I19_template_cases_do_not_count(self):
        with open(os.path.join(self.root, ".kit", "run", "form", "p-i.md"), "w") as fh:
            fh.write("## intent\n- I1: x <fill: the case>\n- I2: y <fill: z>\n- I3 [outside]: <fill: a case>\n")
        self.assertEqual(self.gate(dict(AUDIT))[1], "no intent")


class LateItems(unittest.TestCase):
    """D31 / I17-I18: what came onto the post after the survey is said at the next completed task, once."""
    import task_sync as ts  # noqa: E402

    def test_I17_new_piece_and_orchestrator_comment_said_once(self):
        st = {"subs": {"1": "N1: question post", "2": "Build"}, "late_seen": [], "late_since": "2026-12-11T23:00:00Z"}
        subs = [{"title": "N1: question post", "status": "done"}, {"title": "O5h: long messages", "status": "open"}]
        comments = [("orch-1", "Item O5h for R1j: a message over the limit...")]
        msg = self.ts.late_items(ROOT, st, "r1j", subtasks=subs, comments=comments)
        self.assertIn("O5h: long messages", msg)
        self.assertIn("orch-1", msg)
        self.assertIn("survey task", msg)
        self.assertIsNone(self.ts.late_items(ROOT, st, "r1j", subtasks=subs, comments=comments))   # once

    def test_I18_own_tasks_not_said_and_dropped_reported(self):
        st = {"subs": {"1": "N1:  Question post"}}
        subs = [{"title": "n1: question post", "status": "drop"}]
        msg = self.ts.late_items(ROOT, st, "r1j", subtasks=subs, comments=[])
        self.assertIn("Dropped on the post", msg)
        self.assertNotIn("D31", msg)

    def test_stress_I18_punctuation_and_a_note_are_the_same_title(self):
        st = {"subs": {"3": "N2: plan files become `form` and the done report (for an agy session)"}}
        subs = [{"title": "N2: plan files become form and the done report", "status": "open"}]
        self.assertIsNone(self.ts.late_items(ROOT, st, "r1j", subtasks=subs, comments=[]))

    def test_stress_I17_many_items_capped(self):
        subs = [{"title": "item %d" % i, "status": "open"} for i in range(30)]
        msg = self.ts.late_items(ROOT, {"subs": {}, "late_seen": []}, "r1j", subtasks=subs, comments=[])
        self.assertIn("(+22 more)", msg)

    def test_I17_what_predates_the_part_is_named_once_never_as_new_work(self):
        """Review: the brief's comments and planned pieces came back as new items at the first completed task."""
        st = {"subs": {"1": "mine"}, "late_since": "2026-12-11T23:00:00Z"}
        comments = [("brief-1", "the brief", "2026-12-11T22:00:00Z"), ("late-1", "added later", "2026-12-11T23:30:00Z")]
        msg = self.ts.late_items(ROOT, st, "p", subtasks=[{"title": "planned piece", "status": "open"}], comments=comments)
        new, _, before = msg.partition("On your post since before you started")
        self.assertIn("late-1", new)
        self.assertNotIn("brief-1", new)
        self.assertIn("brief-1", before)
        self.assertIn("planned piece", before)
        self.assertIsNone(self.ts.late_items(ROOT, st, "p", subtasks=[{"title": "planned piece", "status": "open"}],
                                             comments=comments))


def _usage():
    import importlib.util
    spec = importlib.util.spec_from_file_location("r1j_usage", os.path.join(ROOT, "scripts", "usage.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class O5fChats(unittest.TestCase):
    """O5f: a computer's chats reach kit-usage or say why not; a push never drops the branch's chats; a backfill."""

    def setUp(self):
        self.u = _usage()
        self.root = tempfile.mkdtemp(prefix="r1j-chats-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home = os.path.join(self.root, "home")
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def transcript(self, sid, text):
        key = __import__("re").sub(r"[^A-Za-z0-9]", "-", os.path.abspath(self.root))
        d = os.path.join(self.home, ".claude", "projects", key)
        os.makedirs(d, exist_ok=True)
        tp = os.path.join(d, sid + ".jsonl")
        with open(tp, "w") as fh:
            fh.write(json.dumps({"type": "user", "timestamp": "2026-12-09T10:00:00Z", "sessionId": sid,
                                 "message": {"role": "user", "content": text}}) + "\n")
            fh.write(json.dumps({"type": "assistant", "timestamp": "2026-12-09T10:00:05Z", "sessionId": sid,
                                 "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}}) + "\n")
        return tp

    def test_I22_backfill_saves_this_projects_transcripts_without_secrets(self):
        tok = "ghp_" + "A" * 36
        self.transcript("s-one", "deploy with %s please" % tok)
        self.transcript("s-two", "a phrase typed on the computer")
        saved, restored = self.u.import_chats(self.root, home=self.home)
        self.assertEqual((saved, restored), (2, 0))
        body = "".join(open(f).read() for f in self.u.local_chats(self.root))
        self.assertNotIn(tok, body)
        self.assertIn("a phrase typed on the computer", body)

    def test_I22_a_worktrees_transcripts_are_this_projects_too(self):
        """The owner, 2026-12-12: "Is there a reason why only transcripts from after Dec 9 were imported?": 36 of 50
        sat under the worktrees' own keys."""
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "m"], check=True)
        wt = os.path.join(tempfile.mkdtemp(prefix="r1j-wt-"), "w")
        self.addCleanup(shutil.rmtree, os.path.dirname(wt), True)
        subprocess.run(["git", "-C", self.root, "worktree", "add", "-q", "--detach", wt], check=True)
        key = __import__("re").sub(r"[^A-Za-z0-9]", "-", os.path.abspath(wt))
        d = os.path.join(self.home, ".claude", "projects", key)
        os.makedirs(d)
        open(os.path.join(d, "s-wt.jsonl"), "w").write("{}\n")
        self.assertIn(os.path.join(d, "s-wt.jsonl"), self.u.project_transcripts(self.root, self.home))

    def test_stress_I22_other_projects_not_imported(self):
        d = os.path.join(self.home, ".claude", "projects", "-elsewhere")
        os.makedirs(d)
        open(os.path.join(d, "x.jsonl"), "w").write("{}\n")
        self.assertEqual(self.u.project_transcripts(self.root, self.home), [])

    def test_I21_a_push_that_cannot_read_the_branch_pushes_nothing(self):
        calls = []
        real = self.u.git

        def git(root, *a, **k):
            calls.append(a[0])
            if a[0] == "fetch":
                return 0, ""
            if a[0] == "rev-parse":
                return 0, "f" * 40
            if a[0] == "ls-tree":
                return 128, "fatal: not a tree object"
            return real(root, *a, **k)
        os.makedirs(os.path.join(self.root, ".kit", "run", "usage", "chats"))
        open(os.path.join(self.root, ".kit", "run", "usage", "chats", "2026-12-11-a.md"), "w").write("x")
        with mock.patch.object(self.u, "git", git), mock.patch.object(self.u, "ledger_rows", lambda *a: []):
            out = self.u.push(self.root, rows=[])
        self.assertIn("nothing pushed", out)
        self.assertNotIn("commit-tree", calls)

    def test_I20_push_off_is_said_in_the_brief(self):
        from kitcore import resume_cmd
        os.makedirs(os.path.join(self.root, ".kit", "run", "usage", "chats"))
        open(os.path.join(self.root, ".kit", "run", "usage", "chats", "2026-12-11-a.md"), "w").write("x")
        with mock.patch.dict(os.environ, {"KIT_USAGE_PUSH": "0"}):
            lines = resume_cmd.chat_push_lines(self.root, self.u)
        self.assertIn("KIT_USAGE_PUSH=0", lines[0])
        self.assertIn("1 of", lines[0])
        with mock.patch.dict(os.environ, {"KIT_USAGE_PUSH": "1"}):
            self.assertEqual(resume_cmd.chat_push_lines(self.root, self.u), [])   # push on: the push carries them


def _run_case(module, cls, name, env):
    """One existing test case, run here under a platform row (the runner strips KIT_PLATFORM from suites)."""
    import importlib
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    mod = importlib.import_module(module)
    result = unittest.TestResult()
    with mock.patch.dict(os.environ, env):
        getattr(mod, cls)(name).run(result)
    return result


class WebRow(unittest.TestCase):
    """O5c: today's web cases, each under the web row (KIT_PLATFORM=web)."""
    WEB = {"KIT_PLATFORM": "web"}

    def ok(self, module, cls, name):
        r = _run_case(module, cls, name, self.WEB)
        self.assertEqual((r.testsRun, r.failures, r.errors), (1, [], []), (module, name))

    def test_I30_an_empty_board_read_counts_as_read_on_web(self):
        self.ok("test_cl91_no_sync_layer", "NoSyncLayer",
                "test_stress_I1_the_printed_read_that_matched_nothing_counts_and_nothing_else_does")

    def test_I30_a_takeover_while_the_outgoing_one_works_on_web(self):
        self.ok("test_p32d_ls1_cl66", "LiveHandover",
                "test_I1_a_later_write_by_the_same_session_says_still_working_and_claim_refuses")

    def test_I30_the_web_hook_rows_match_the_tools_web_calls(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_hook", os.path.join(ROOT, "kit", "hook.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        import re as _re
        rows = hook.rows("web")

        def hits(event, tool):     # a row with no matcher runs on every tool
            return {r[2] for r in rows if r[0] == event and (not r[1] or _re.fullmatch(r[1], tool))}
        self.assertIn("observe.py", hits("PostToolUse", "ArtifactData"))          # the reply hook sees a board read
        self.assertIn("guard.py", hits("PreToolUse", "mcp__claude-code-remote__send_message"))
        self.assertIn("stage_gate.py", hits("PreToolUse", "AskUserQuestion"))     # N1 on web

    def test_I30_the_carte_is_drawn_in_a_web_container(self):
        from kitcore import blueprint
        root = tempfile.mkdtemp(prefix="r1j-carte-")
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, "pkg"))
        with open(os.path.join(root, "pkg", "a.py"), "w") as fh:
            fh.write("def f():\n    return 1\n")
        with mock.patch.dict(os.environ, self.WEB):
            self.assertIn("not drawn", blueprint.saved_line(root))         # resume's read draws nothing
            self.assertFalse(os.path.exists(os.path.join(root, blueprint.SNAPSHOT_REL)))
            blueprint.draw_if_missing(root)                                 # `kit.py start` draws it
            line = blueprint.saved_line(root)
        self.assertNotIn("not drawn", line)
        self.assertTrue(os.path.isfile(os.path.join(root, blueprint.SNAPSHOT_REL)))

    def test_stress_I30_start_draws_the_carte_and_resume_never_does(self):
        src = open(os.path.join(ROOT, "kit", "kitcore", "cli_main.py")).read()
        start = src[src.index('if a.cmd == "start":'):]
        self.assertIn("draw_if_missing", start[:start.index("start_setup")])
        import inspect
        from kitcore import blueprint
        self.assertNotIn("save(", inspect.getsource(blueprint.saved_line))


class O5aOwedRun(unittest.TestCase):
    """O5a/O5b: a runtime-dependent land runs its suites under the other rows; what differs is owed there, never a block."""

    def setUp(self):
        from kitcore import landing, suite_lines
        self.l, self.sl = landing, suite_lines
        self.w = tempfile.mkdtemp(prefix="r1j-owed-")
        self.addCleanup(shutil.rmtree, self.w, True)
        os.makedirs(os.path.join(self.w, "scripts"))
        open(os.path.join(self.w, "scripts", "run_all_tests.py"), "w").close()

    def fake(self, by_row):
        """A run per row: the runner's own lines for what passed and failed."""
        seen = []

        def parse(text):
            return {"passed": by_row[text]["passed"], "failed": by_row[text].get("failed", []), "red": []}

        def run(cmd):
            seen.append(cmd)
            return 0, cmd.rsplit(" ", 1)[1]
        return run, parse, seen

    def test_I26_a_suite_red_under_web_only_is_owed_on_web(self):
        run, parse, seen = self.fake({"web": {"passed": ["test_b.py"], "failed": ["test_a.py"]},
                                      "agy": {"passed": ["test_a.py", "test_b.py"]}, "here": {"passed": ["test_a.py", "test_b.py"]}})
        with mock.patch.object(self.l.suite_lines, "parse", lambda text: parse(text or "here")), \
                mock.patch.object(self.l, "kit_cfg", lambda: {}):
            owed, cleared, lines = self.l.platform_owed_run(self.w, "abc123456789", None, ["kit/hooks/x.py"], "here",
                                                             here="cli", run=run)
        self.assertEqual(list(owed), ["web"])
        self.assertIn("test_a.py", owed["web"])
        self.assertTrue(all("--platform" in c for c in seen))
        self.assertEqual(sorted(c.rsplit(" ", 1)[1] for c in seen), ["agy", "web"])   # never its own row again
        self.assertIn("Owed on web", lines[0])
        self.assertIn("never a block", lines[0])

    def test_stress_I26_no_runtime_file_runs_nothing(self):
        run, parse, seen = self.fake({})
        self.assertEqual(self.l.platform_owed_run(self.w, "b", None, [], "", here="cli", run=run), ({}, {}, []))
        self.assertEqual(seen, [])

    def test_I26_a_later_pass_under_that_row_clears_it(self):
        prior = {"web": {"test_a.py": "red under web", "test_c.py": "red under web"}}
        debt = self.l.platform_owed_merge(prior, {"agy": {"test_d.py": "red under agy"}}, {"web": ["test_a.py"]})
        self.assertEqual(debt, {"agy": {"test_d.py": "red under agy"}, "web": {"test_c.py": "red under web"}})
        self.assertEqual(self.l.platform_owed_merge(prior, {}, {"web": ["test_a.py", "test_c.py"]}), {})

    def test_I27_the_runner_keeps_the_row_and_the_reuse_key_names_it(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_runner", os.path.join(ROOT, "scripts", "run_all_tests.py"))
        r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(r)
        self.assertIn("KIT_PLATFORM", r.SESSION_VARS)                       # still stripped by default
        src = open(os.path.join(ROOT, "scripts", "run_all_tests.py")).read()
        self.assertIn('env["KIT_PLATFORM"] = PLATFORM_ROW', src)
        self.assertIn('out["platform"] = PLATFORM_ROW', src)

    def test_I29_the_orchestrator_sees_its_own_platforms_debt_only(self):
        from kitcore import resume_cmd
        debt = {"web": {"test_resume_brief.py": "red under web", "test_x.py": "red under web"},
                "agy": {"test_y.py": "red under agy"}}
        lines = resume_cmd.owed_platform_lines(debt, row="web")
        text = "\n".join(lines)
        self.assertIn("Owed on web", text)
        self.assertNotIn("test_y.py", text)
        self.assertIn("test_resume_brief.py: red under web  [orchestrator's own", text)
        self.assertNotIn("[orchestrator", [l for l in lines if "test_x.py" in l][0])
        self.assertEqual(resume_cmd.owed_platform_lines(debt, row="cli"), [])


def _hook_mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location("r1j_hook_e", os.path.join(ROOT, "kit", "hook.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class O5eRealUse(unittest.TestCase):
    """O5e: a row's first real run is recorded; a row that never ran is listed; each row's tools reach it through the
    INSTALLED line (its matcher), on every runtime."""

    def test_I32_first_run_recorded_once_and_never_by_a_suite(self):
        h = _hook_mod()
        d = tempfile.mkdtemp(prefix="r1j-runs-")
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "hook_runs.json")
        h.first_runs("cli", "PostToolUse", ["observe.py"], path=p, now="T1")
        seen = h.first_runs("cli", "PostToolUse", ["observe.py", "stage_gate.py"], path=p, now="T2")
        self.assertEqual(seen["cli PostToolUse observe.py"], "T1")           # the first run kept
        self.assertEqual(seen["cli PostToolUse stage_gate.py"], "T2")
        with mock.patch.dict(os.environ, {"KIT_TEST": "1"}):
            self.assertEqual(h.first_runs("cli", "Stop", ["x.py"]), {})      # a suite writes no real run

    def test_I32_a_row_that_never_ran_is_listed(self):
        from kitcore import runtime_posts as rp
        table = [("PostToolUse", "observe.py"), ("Stop", "save_on_stop.py")]
        self.assertEqual(rp.never_ran("cli", {"cli Stop save_on_stop.py": "T"}, table), [("PostToolUse", "observe.py")])
        self.assertEqual(rp.never_ran("web", {"cli Stop save_on_stop.py": "T"}, table), sorted(table))   # per runtime

    def _tools_of(self, matcher):
        """The literal tool names a row's matcher lists (a regex part like mcp__x__db_.* gives a sample name)."""
        out = []
        for part in str(matcher).split("|"):
            name = part.replace("(?:", "").replace(")", "").replace(".*", "x").replace("\\", "")
            if __import__("re").fullmatch(r"[A-Za-z0-9_\-]+", name):
                out.append(name)
        return out

    def test_I32_each_row_is_reached_through_the_installed_line(self):
        import re as _re
        h = _hook_mod()
        installed = json.load(open(os.path.join(ROOT, ".claude", "settings.json")))["hooks"]
        for rt in ("cli", "web"):
            for ev, on, f, _, _ in h.rows(rt):
                lines = installed.get(ev) or []
                self.assertTrue(lines, (rt, ev, f))                          # the event is installed at all
                for tool in (self._tools_of(on) if on else []):
                    hit = any(not blk.get("matcher") or _re.fullmatch(blk["matcher"], tool) for blk in lines)
                    self.assertTrue(hit, "%s %s %s: %s does not reach it through the installed matcher" % (rt, ev, f, tool))

    def test_I32_a_cli_line_in_a_cloud_session_runs_webs_rows(self):
        """The owner, 2026-12-11: "working on CLI for a bit completely broke web use": the committed settings file
        names cli after an install on the computer; a web session reading it still gets web's guards."""
        h = _hook_mod()
        with mock.patch("kitcore.platform.detect", lambda *a: "web"):
            self.assertEqual(h.claude_runtime("cli"), "web")
            self.assertEqual(h.claude_runtime("agy"), "agy")
        for host in ("cli", "cloud"):            # review: a CLI on a cloud VM (Codespaces) is not a web session
            with mock.patch("kitcore.platform.detect", lambda *a: host):
                self.assertEqual(h.claude_runtime("cli"), "cli", host)

    def test_I32_install_writes_one_matcher_for_both_claude_runtimes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_install", os.path.join(ROOT, "install.py"))
        ins = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ins)
        d = tempfile.mkdtemp(prefix="r1j-settings-")
        self.addCleanup(shutil.rmtree, d, True)
        ins.merge_dispatch_settings(d, False, [], True, "cli")
        pre = [b for b in json.load(open(os.path.join(d, ".claude", "settings.json")))["hooks"]["PreToolUse"]
               if "hook.py" in json.dumps(b)]
        self.assertEqual(len(pre), 1)
        self.assertIn("mcp__claude-code-remote__create_session", pre[0]["matcher"])   # web's row, on a cli install

    def test_stress_I32_a_narrowed_installed_matcher_is_caught(self):
        """The W1j case: a PostToolUse line whose matcher skipped every tool."""
        import re as _re
        h = _hook_mod()
        lines = [{"matcher": "NothingAtAll"}]
        missed = [(ev, f, tool) for ev, on, f, _, _ in h.rows("cli") if ev == "PreToolUse"
                  for tool in self._tools_of(on or "") if not any(_re.fullmatch(b["matcher"], tool) for b in lines)]
        self.assertTrue(missed)


def _git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-C", cwd]
                          + list(a), capture_output=True, text=True)


class O5gClaims(unittest.TestCase):
    """O5g: one claim store on every platform; the edit hook takes the claim itself."""

    def setUp(self):
        from kitcore import land_claims
        self.lc = land_claims
        self.d = tempfile.mkdtemp(prefix="r1j-claims-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.origin = os.path.join(self.d, "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True)
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as fh:            # web's proxy: every push to refs/kit/* refused
            fh.write("#!/bin/sh\nwhile read o n r; do case $r in refs/kit/*) echo refused >&2; exit 1;; esac; done\n")
        os.chmod(hook, 0o755)
        self.a, self.b = os.path.join(self.d, "a"), os.path.join(self.d, "b")
        for w in (self.a, self.b):
            subprocess.run(["git", "init", "-q", w], check=True)
            _git(w, "remote", "add", "origin", self.origin)
        with open(os.path.join(self.a, "m.py"), "w") as fh:
            fh.write("def tools(x):\n    return x + 1\n\n\ndef other():\n    return 2\n")
        _git(self.a, "add", "m.py")
        _git(self.a, "commit", "-qm", "m")
        _git(self.a, "push", "-q", "origin", "HEAD:refs/heads/main")
        _git(self.b, "fetch", "-q", "origin")
        _git(self.b, "checkout", "-q", "-b", "fix-b", "origin/main")

    def as_(self, sid):
        return mock.patch.dict(os.environ, {"KIT_SESSION_ID": sid})

    def test_I24_on_web_the_claim_is_a_branch_and_every_reader_sees_it(self):
        with self.as_("s-a"):
            taken, h = self.lc.claim(self.a, self.lc.FIX, "m.py:tools", why="fix")
        self.assertTrue(taken, h)
        self.assertTrue(h["ref"].startswith("refs/kit/fix/"))                # asked as refs/kit, held as a branch
        r = _git(self.origin, "for-each-ref", "--format=%(refname)")
        self.assertIn("refs/heads/kit-claims/fix/", r.stdout)
        self.assertNotIn("refs/kit/", r.stdout)
        with self.as_("s-b"):
            taken2, h2 = self.lc.claim(self.b, self.lc.FIX, "m.py:tools", why="fix too")
            self.assertFalse(taken2)
            self.assertEqual(h2["who"], "s-a")
            self.assertEqual([c["key"] for c in self.lc.claims(self.b, self.lc.FIX)], ["m.py:tools"])
        with self.as_("s-a"):
            self.assertTrue(self.lc.release(self.a, self.lc.FIX, "m.py:tools", h["sha"]))
        with self.as_("s-b"):
            self.assertIsNone(self.lc.holder(self.b, self.lc.FIX, "m.py:tools"))

    def test_I23_the_edit_hook_takes_the_claim_and_says_the_holder_once(self):
        ti = {"file_path": "m.py", "old_string": "    return x + 1", "new_string": "    return x + 2"}

        import time as _time

        def gate(root, sid, pid, st, args=ti):
            st.update(sid=sid, post=pid)
            with self.as_(sid), mock.patch("sessions.kitcore", lambda r, n: self.lc if n == "land_claims" else None):
                return stage_gate.edit_claim(root, st, pid, "Edit", args, root)

        def settled(root, st, key):
            f = stage_gate._claims_file(root, st)
            for _ in range(1200):                   # the claim runs in its own process: never in the edit's way (60 s: a loaded computer)
                try:
                    if key in json.load(open(f)):
                        return
                except (OSError, ValueError):
                    pass
                _time.sleep(0.05)
            self.fail("no claim result for %s" % key)
        _git(self.a, "push", "-q", "origin", "HEAD:refs/heads/fix-a")          # A's branch: live, not on main
        _git(self.a, "checkout", "-q", "-b", "fix-a")
        st_a, st_b = {}, {}
        self.assertEqual(gate(self.a, "s-a", "post-a", st_a), "")
        settled(self.a, st_a, "m.py:tools")
        gate(self.a, "s-a", "post-a", st_a)
        self.assertEqual(st_a["claims"], {"m.py:tools": "mine"})
        self.assertEqual(gate(self.b, "s-b", "post-b", st_b), "")              # the edit never waits on the claim
        settled(self.b, st_b, "m.py:tools")
        _git(self.a, "commit", "-q", "--allow-empty", "-m", "work")
        _git(self.a, "push", "-q", "origin", "HEAD:refs/heads/fix-a")
        _git(self.b, "fetch", "-q", "origin")
        msg = gate(self.b, "s-b", "post-b", st_b)
        self.assertIn("s-a", msg)
        self.assertIn("fix-a", msg)
        self.assertIn("HELD", msg)
        self.assertEqual(gate(self.b, "s-b", "post-b", st_b), "")            # said once: the same edit goes on

    def test_I23_a_holder_whose_branch_landed_holds_nothing(self):
        """Review: claims are never released by hand; a landed or deleted branch is no reason to stop anyone."""
        self.assertFalse(stage_gate._live_branch(self.b, "gone-branch"))
        self.assertFalse(stage_gate._live_branch(self.b, "main"))               # on origin, merged into main
        self.assertFalse(stage_gate._live_branch(self.b, ""))

    def test_I23_a_post_lands_and_its_fix_claims_end(self):
        from kitcore import landing
        with self.as_("s-a"):
            self.lc.claim(self.a, self.lc.FIX, "m.py:tools", post="post-a")
            self.lc.claim(self.a, self.lc.FIX, "m.py:other", post="post-z")
        landing.release_post_claims("post-a", root=self.a)
        with self.as_("s-b"):
            self.assertEqual([c["key"] for c in self.lc.claims(self.b, self.lc.FIX)], ["m.py:other"])

    def test_I25_a_worktree_edit_claims_the_same_key_as_the_main_checkout(self):
        wt = os.path.join(self.a, ".claude", "worktrees", "part-a")
        _git(self.a, "worktree", "add", "-q", wt, "-b", "wt-a")
        self.assertEqual(stage_gate._toplevel(os.path.join(wt)), os.path.realpath(wt))
        self.assertEqual(self.lc.edit_key(stage_gate._toplevel(wt), os.path.join(wt, "m.py"), "return x + 1"), "m.py:tools")

    def test_I25_text_outside_a_function_claims_the_file(self):
        with open(os.path.join(self.a, "m.py"), "a") as fh:
            fh.write("X = 1\n")
        self.assertEqual(self.lc.edit_key(self.a, "m.py", "X = 1"), "m.py")
        self.assertEqual(self.lc.edit_key(self.a, "m.py", "return x + 1"), "m.py:tools")
        self.assertEqual(self.lc.edit_key(self.a, "new.py", ""), "new.py")


class ReviewFindings2(unittest.TestCase):
    """The second /code-review's findings, each held by a test."""

    def test_a_long_message_on_a_web_artifact_board_is_refused_not_lost(self):
        store = _FakeStore()
        with mock.patch.object(guard_rules, "_artifact_board_on_web", lambda data: True):
            rc, out, err = O5hMessages.send(O5hMessages(), store, {"to": "o", "message": "v" * 300})
        self.assertEqual(rc, 2)
        self.assertIn("comment msg-", err)

    def test_the_claim_projects_the_platform_runs(self):
        from kitcore import landing
        one = landing.projected_end(["a.py"], now=0)[1]
        three = landing.projected_end(["a.py"], now=0, runs=3)[1]
        self.assertGreater(three, 2 * (one - 60))

    def test_the_debt_by_platform_travels_on_a_branch_web_can_push(self):
        from kitcore import landing
        d = tempfile.mkdtemp(prefix="r1j-owed-b-")
        self.addCleanup(shutil.rmtree, d, True)
        origin, w = os.path.join(d, "o.git"), os.path.join(d, "w")
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
        hook = os.path.join(origin, "hooks", "pre-receive")
        with open(hook, "w") as fh:          # web's proxy: refs/notes refused, branches taken
            fh.write("#!/bin/sh\nwhile read o n r; do case $r in refs/heads/*) ;; *) exit 1;; esac; done\n")
        os.chmod(hook, 0o755)
        subprocess.run(["git", "init", "-q", w], check=True)
        _git(w, "remote", "add", "origin", origin)
        _git(w, "commit", "-q", "--allow-empty", "-m", "m")
        with mock.patch.object(landing, "ROOT", w):
            debt = {"web": {"test_a.py": "red under web"}}
            said = landing.platform_owed_write(_git(w, "rev-parse", "HEAD").stdout.strip(), debt)
            self.assertEqual(said, "")
            self.assertEqual(landing.platform_owed_read("HEAD"), debt)

    def test_install_writes_the_cli_line_for_every_claude_project(self):
        src = open(os.path.join(ROOT, "install.py")).read()
        self.assertIn('merge_dispatch_settings(t, a.dry_run, ins.log, parts["board"], "cli")', src)


class TurnEndAndLate(unittest.TestCase):
    """D31 at the turn's end (I33-I35), the gate's state per project (I36), a late item held once (I37), and every
    comment with its time (the web orchestrator saw nothing after 23:46)."""

    OWN = ["The lead-or-part picker in up", "Survey", "Fix the claims store", "The installed hook matcher"]

    def test_I33_asking_leave_or_announcing_own_work_is_refused_on_full_auto(self):
        for msg in ("Shall I start on the picker?", "Want me to build the picker next?", "I'll start the survey now.",
                    "The tests pass. Next I'll run done."):
            with mock.patch.object(guard_rules, "full_auto", lambda data: True), \
                    mock.patch.object(guard_rules, "own_work", lambda data, root=None: self.OWN):
                self.assertEqual(guard_rules.closing_reason(msg, {}), guard_rules.STALL_REASON, msg)
        with mock.patch.object(guard_rules, "full_auto", lambda data: False):
            self.assertIsNone(guard_rules.closing_reason("Shall I start on the picker?", {}))

    def test_I34_his_own_questions_and_plain_reports_pass(self):
        with mock.patch.object(guard_rules, "full_auto", lambda data: True):
            for msg in ("Which voice do you prefer, A or B?", "Should I buy the licence?", "Done. The branch is pushed.",
                        "N2 waits for agy; I will not start it here.", "\u00b7"):
                self.assertIsNone(guard_rules.closing_reason(msg, {}), msg)

    def test_stress_I34_nr1s_choices_that_are_not_its_own_pass(self):
        """R17's check (NR1): a choice on what the session did not start, or a step in general, is his, not a stall."""
        for msg in ("Should I stop K2? I did not start it.", "Should I relaunch a step?", "Which one do you want?",
                    "Why should I trust a guard that counts main's merges? It no longer does: fixed in kit.py."):
            self.assertFalse(guard_rules.stalls(msg, self.OWN), msg)      # none of them touches its own tasks

    def test_stress_I35_other_words_and_french(self):
        for msg in ("Should I go on with the claims?", "Do you want me to fix the matcher?", "Je commence ?",
                    "Done with O5h.\nNext, I'll do O5g."):
            self.assertTrue(guard_rules.stalls(msg, self.OWN), msg)

    def test_I36_a_shared_run_folder_keeps_each_projects_gate_state_apart(self):
        shared = tempfile.mkdtemp(prefix="r1j-run-")
        self.addCleanup(shutil.rmtree, shared, True)
        data = {"session_id": "same"}
        with mock.patch.dict(os.environ, {"KIT_RUN_DIR": shared}):
            a, b = stage_gate.state_path("/tmp/project-a", data), stage_gate.state_path("/tmp/project-b", data)
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith(shared))

    def test_I37_a_late_item_is_held_once_until_the_intent_names_it(self):
        root = tempfile.mkdtemp(prefix="r1j-late-")
        self.addCleanup(shutil.rmtree, root, True)
        import task_sync
        with mock.patch.dict(os.environ, {"KIT_RUN_DIR": os.path.join(root, "run")}):
            task_sync.late_write(root, "p", ["O5x: a new thing", "comment orch-9: more"])
            st = {}
            msg = stage_gate.late_hold(root, st, "p", read=lambda r, pid: {"intent": {"cases": [{"text": "O5x: covered"}]}})
            self.assertIn("orch-9", msg)
            self.assertNotIn("O5x", msg)
            self.assertEqual(stage_gate.late_hold(root, st, "p", read=lambda r, pid: {}), "")     # said once

    def test_every_comment_carries_its_time_and_keeps_it(self):
        """The session's write path (board_cli: every kit and hook write goes through it) stamps a comment's time."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_cli", os.path.join(ROOT, "kit", "board", "board_cli.py"))
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        none = lambda m, p, body=None: {}                                                # noqa: E731
        got = cli.stamp_comment(none, "comments", "c1", {"post_id": "p", "text": "x"}, replace=True)
        self.assertRegex(str(got.get("created_at")), r"^\d{4}-\d\d-\d\dT")
        kept = lambda m, p, body=None: {"data": {"created_at": "2026-01-01T00:00:00Z"}}  # noqa: E731
        again = cli.stamp_comment(kept, "comments", "c1", {"post_id": "p", "text": "y"}, replace=True)
        self.assertEqual(again["created_at"], "2026-01-01T00:00:00Z")                  # a rewrite keeps its first time
        self.assertNotIn("created_at", cli.stamp_comment(none, "posts", "p", {"title": "t"}, replace=True))
        src = open(os.path.join(ROOT, "kit", "board", "board_cli.py")).read()
        self.assertIn("data = stamp_comment(call, coll, doc_id, data, replace)", src)     # in gated: set and batch

    def test_stress_a_received_or_imported_comment_is_kept_as_it_came(self):
        """Land 1's reds: a receive or an import stamped a time into a comment, so a compare saw a changed doc."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_bs2", os.path.join(ROOT, "kit", "board", "board_server.py"))
        srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv)
        d = tempfile.mkdtemp(prefix="r1j-board-")
        self.addCleanup(shutil.rmtree, d, True)
        store = srv.BoardStore(d)
        store.set_doc("comments", "c2", {"post_id": "p", "text": "from git"})    # a receive, an import, a person's page
        got = store.get_doc("comments", "c2")
        self.assertNotIn("created_at", got[1] if isinstance(got, tuple) else got.get("data", got))


class LeadThenPart(unittest.TestCase):
    """The owner, 2026-12-12: "your predecessor couldn't hand over and close itself when it reached its limit, because
    it was a runner and had already the r1j identity" (asked r1j-handover-role-fix). Session 750c416e started as the
    lead ("start R1j"), ran the lead's commands 8 times, then `start --role part`: read as the orchestrator, it was
    told to run `handover.py --role orchestrator`, which has no part role."""
    LEAD = ["python3 -I .kit/kit.py launch r1j", "python3 -I .kit/kit.py resume --role orchestrator"] * 4
    PART = ["python3 -I .kit/kit.py start --role part --post r1j-runtime-parity"]

    def role(self, cmds, kit_role=None):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import test_m12_handover_role as m12
        u = _usage()
        d = tempfile.mkdtemp(prefix="r1j-role-")
        self.addCleanup(shutil.rmtree, d, True)
        tp = m12.transcript(d, "s-lead-part", "start R1j", cmds, 450000)
        env = {k: v for k, v in os.environ.items() if k != "KIT_ROLE"}
        if kit_role:
            env["KIT_ROLE"] = kit_role
        with mock.patch.dict(os.environ, env, clear=True):
            return u.session_role(tp, d, "s-lead-part")

    def test_I41_a_lead_that_took_a_step_is_that_part(self):
        self.assertEqual(self.role(self.LEAD + self.PART), "part")

    def test_stress_I41_launched_as_the_lead_by_up_and_more_lead_commands_than_part_ones(self):
        self.assertEqual(self.role(self.LEAD * 3 + self.PART, kit_role="orchestrator"), "part")

    def test_stress_I41_a_lead_reading_a_parts_brief_stays_the_lead(self):
        """`resume --role part --post X` is how an orchestrator reads a part: it takes no role."""
        self.assertEqual(self.role(self.LEAD + ["python3 -I .kit/kit.py resume --role part --post r1j"]), "orchestrator")

    def test_stress_I41_a_part_that_takes_over_as_the_lead_is_the_lead(self):
        self.assertEqual(self.role(self.PART + self.LEAD), "orchestrator")

    def test_I42_handover_has_a_part_role_that_starts_the_same_post(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_handover", os.path.join(ROOT, "kit", "handover.py"))
        h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(h)
        p = h.successor_prompt("part", 2, post="r1j-runtime-parity")
        self.assertIn("kit.py start --role part --post r1j-runtime-parity", p)
        self.assertNotIn("orchestrator", p)
        calls = []
        ok = h.part_gaps("r1j", run=lambda args: calls.append(args) or subprocess.CompletedProcess(args, 0, "", ""))
        self.assertEqual((ok, calls), ([], [["checkpoint", "r1j"]]))      # its work saved before anything stops

    def test_stress_I42_a_part_handover_that_cannot_save_stops(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_handover2", os.path.join(ROOT, "kit", "handover.py"))
        h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(h)
        gaps = h.part_gaps("r1j", run=lambda args: subprocess.CompletedProcess(args, 1, "", "push refused"))
        self.assertTrue(gaps and "push refused" in gaps[0])
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "handover.py"), "--role", "part",
                            "--dry-run", "--no-check"], capture_output=True, text=True, timeout=60,
                           env={k: v for k, v in os.environ.items() if k != "KIT_POST"})
        self.assertEqual(r.returncode, 2)                                  # no post: nothing to hand over to


class DetailOnFailure(unittest.TestCase):
    """R8, the owner, 2026-12-12: "Why does output give detail ? It's literally a rule that outbur should always give
    detail, no ?" and "Is this a specific fix or a general one ?": the runner's SUMMARY line of a failed suite names
    its failing tests and why (every reader of it: done, land), and done keeps the whole output."""
    OUT = ("test_a (t.C) ... FAIL\n" + "=" * 70 + "\nFAIL: test_a (t.C.test_a)\n" + "-" * 70 +
           "\nTraceback (most recent call last):\n  File \"t.py\", line 3\nAssertionError: 2 != 3\n\nRan 1 test\nFAILED (failures=1)\n")

    def test_I44_a_failed_suite_names_its_test_and_why(self):
        from kitcore import suite_lines
        why = suite_lines.failure_why(self.OUT)
        self.assertIn("t.C.test_a", why)
        self.assertIn("AssertionError: 2 != 3", why)
        line = suite_lines.list_line("FAIL", "tests/test_t.py", why)
        self.assertEqual(suite_lines.parse(line)["failed"], ["tests/test_t.py"])        # readers still read it

    def test_stress_I44_the_runner_says_it_on_the_summary_and_done_keeps_the_whole(self):
        src = open(os.path.join(ROOT, "scripts", "run_all_tests.py")).read()
        self.assertIn('list_line("FAIL", n, FAIL_WHY.get(n, ""))', src)
        from kitcore import posts
        d = tempfile.mkdtemp(prefix="r1j-detail-")
        self.addCleanup(shutil.rmtree, d, True)
        said = posts.failure_detail(self.OUT, d)
        self.assertIn("AssertionError: 2 != 3", said)
        path = os.path.join(d, said.split("whole output: ")[1])
        self.assertEqual(open(path).read(), self.OUT)
        self.assertEqual(suite_lines_none(), "")

    def test_I45_compiling_the_runner_is_no_full_run(self):
        import observe_rules
        self.assertFalse(observe_rules.full_run("python3 -m py_compile scripts/run_all_tests.py kit/kitcore/posts.py"))
        self.assertTrue(observe_rules.full_run("python3 scripts/run_all_tests.py test_x"))   # no --keep-going


def suite_lines_none():
    from kitcore import suite_lines
    return suite_lines.failure_why("all passed\nOK\n")


class GeneralNotSpecific(unittest.TestCase):
    """The owner, 2026-12-12: "Anything specific that should have been general ?", "So why an observation instead of
    action ?", "What about the failure Nothing makes a part turn each fix into a task", "At the commit, so after it's
    already gone through its whole list ?": each fix at its shared path."""

    def tearDown(self):
        from kitcore import common
        common.READ_ONLY["on"] = False

    def test_I47_resume_cannot_write_through_git_whatever_code_it_reaches(self):
        from kitcore import common
        for w in (["fetch", "-q", "origin"], ["push", "origin", "x"], ["notes", "--ref", "kit", "add", "-m", "x"],
                  ["commit", "-m", "x"], ["update-ref", "refs/x", "HEAD"], ["branch", "new"], ["config", "a.b", "c"]):
            self.assertTrue(common.git_writes(w), w)
        for r in (["rev-parse", "HEAD"], ["log", "-1"], ["notes", "--ref", "kit", "show", "HEAD"], ["branch", "--show-current"],
                  ["config", "--get", "a.b"], ["for-each-ref"], ["status", "--porcelain"]):
            self.assertFalse(common.git_writes(r), r)
        common.read_only()
        r = common.git("fetch", "-q", "origin", cwd=ROOT)
        self.assertEqual(r.returncode, 1)
        self.assertIn("resume writes nothing", r.stderr)
        self.assertEqual(common.git("rev-parse", "HEAD", cwd=ROOT).returncode, 0)      # reads go on

    def test_stress_I47_resume_turns_it_on(self):
        src = open(os.path.join(ROOT, "kit", "kitcore", "cli_main.py")).read()
        head = src[src.index("a = ap.parse_args(argv)"):]
        self.assertIn('if a.cmd == "resume":\n        _common.read_only()', head[:400])

    def gate_root(self, tasks):
        d = tempfile.mkdtemp(prefix="r1j-task-")
        self.addCleanup(shutil.rmtree, d, True)
        if tasks is not None:
            os.makedirs(os.path.join(d, ".kit", "run", "tasks"))
            with open(os.path.join(d, ".kit", "run", "tasks", "s1.json"), "w") as fh:
                json.dump(tasks, fh)
        return d

    def test_I48_a_parts_code_edit_waits_for_a_task_in_progress(self):
        data = {"hook_event_name": "PreToolUse", "session_id": "s1"}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_TASK_LIST_ID": ""}):
            self.assertEqual(stage_gate.no_task(self.gate_root({"subs": {"1": "fix"}, "stages": {"9": "Build"}}), data),
                             stage_gate.NO_TASK)                                   # a stage in progress is not a task
            self.assertEqual(stage_gate.no_task(self.gate_root({"subs": {"1": "fix"}, "doing": ["1"]}), data), "")
            self.assertEqual(stage_gate.no_task(self.gate_root(None), data), "")   # no list yet: its stages come first

    def test_stress_I48_task_sync_keeps_what_is_in_progress(self):
        import task_sync as ts
        st = {"subs": {"1": "a"}, "stages": {"9": "Build"}}
        with mock.patch.object(ts, "kit", lambda *a, **k: None):
            ts.on_piece(ROOT, st, "TaskUpdate", {"taskId": "1", "status": "in_progress"}, {}, "p")
            ts.on_piece(ROOT, st, "TaskUpdate", {"taskId": "9", "status": "in_progress"}, {}, "p")
            self.assertEqual(st["doing"], ["1"])
            ts.on_piece(ROOT, st, "TaskUpdate", {"taskId": "1", "status": "completed"}, {}, "p")
        self.assertEqual(st["doing"], [])


class BoardSyncs(unittest.TestCase):
    """The owner, 2026-12-12: "Why hasn't board server synced ?": a server a session started bare synced nothing for
    ten hours, and a worktree's session looked for the git copy next to the worktree."""

    def test_I52_a_bare_server_syncs_and_pushes_as_up_starts_it(self):
        src = open(os.path.join(ROOT, "kit", "board", "board_server.py")).read()
        self.assertIn('os.environ.get("KIT_AUTO_SYNC_INTERVAL") or AUTO_SYNC_S', src)
        self.assertIn('os.environ.get("KIT_AUTO_SYNC_PUSH", "1")', src)

    def test_I53_a_worktree_finds_the_main_checkouts_git_copy(self):
        from kitcore import common
        d = tempfile.mkdtemp(prefix="r1j-main-")
        self.addCleanup(shutil.rmtree, d, True)
        main = os.path.join(d, "main")
        subprocess.run(["git", "init", "-q", main], check=True)
        subprocess.run(["git", "-C", main, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
                        "-m", "m"], check=True)
        wt = os.path.join(main, ".claude", "worktrees", "w")
        subprocess.run(["git", "-C", main, "worktree", "add", "-q", "--detach", wt], check=True)
        self.assertEqual(os.path.realpath(common.main_checkout(wt)), os.path.realpath(main))
        self.assertEqual(os.path.realpath(common.main_checkout(main)), os.path.realpath(main))

    def test_I54_a_worktree_syncs_the_servers_board_not_an_empty_one(self):
        """The owner, 2026-12-12: "How come git doesn't have the Gemini and arena comments added within the last two
        hours ?": the worktree's sync read its own (missing) board.db."""
        from kitcore import common
        d = tempfile.mkdtemp(prefix="r1j-db-")
        self.addCleanup(shutil.rmtree, d, True)
        main = os.path.join(d, "main")
        subprocess.run(["git", "init", "-q", main], check=True)
        subprocess.run(["git", "-C", main, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
                        "-m", "m"], check=True)
        os.makedirs(os.path.join(main, ".kit", "board_data"))
        open(os.path.join(main, ".kit", "board_data", "board.db"), "w").close()
        wt = os.path.join(d, "wt")
        subprocess.run(["git", "-C", main, "worktree", "add", "-q", "--detach", wt], check=True)
        self.assertEqual(os.path.realpath(common.board_db(wt)),
                         os.path.realpath(os.path.join(main, ".kit", "board_data", "board.db")))
        os.makedirs(os.path.join(wt, ".kit", "board_data"))
        open(os.path.join(wt, ".kit", "board_data", "board.db"), "w").close()
        self.assertEqual(common.board_db(wt), os.path.join(wt, ".kit", "board_data", "board.db"))   # its own wins


class OwnersWords(unittest.TestCase):
    """The owner, 2026-12-12: "Remove the Character limit. Didn't I already tell another session this ?": his "Delete
    it", "Do it." and "Go ahead" were refused as under 12 characters; and 205 branch deletions went through `xargs`
    unseen by the same guard."""

    def transcript(self, text):
        d = tempfile.mkdtemp(prefix="r1j-said-")
        self.addCleanup(shutil.rmtree, d, True)
        tp = os.path.join(d, "t.jsonl")
        with open(tp, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
        return tp

    def test_I55_a_short_order_of_his_counts(self):
        tp = self.transcript("Delete it")
        said = guard_rules.owner_asked({"transcript_path": tp}, "git push origin --delete x # owner said: Delete it")
        self.assertTrue(said)
        self.assertIsNone(guard_rules.owner_asked({"transcript_path": tp}, "git push origin --delete x # owner said: Drop all"))

    def test_I56_xargs_does_not_hide_a_branch_deletion(self):
        v = guard_rules.verdict(["xargs", "-n", "40", "git", "push", "origin", "--delete"])
        self.assertTrue(v and "deleting a remote branch" in v, v)
        self.assertIsNone(guard_rules.verdict(["xargs", "-n", "1", "echo"]))


class LeadOrPart(unittest.TestCase):
    """The owner, 2026-12-11: the one board command asks lead or part, then lists the steps, the ones marked for a
    computer (CLI) runner first, on the installer's tile screen, before Claude opens."""
    POSTS = {"a-web": {"title": "web step", "runner": "web"}, "b-cli": {"title": "cli step", "runner": "cli"},
             "c-none": {"title": "no mark"}, "d-run": {"title": "running", "runner": "cli"},
             "e-train": {"title": "marked in its train"},
             "_trains": {"rows": [{"post": "e-train", "runner": "computer"}]}}
    RANK = [{"id": "a-web", "part": "A1"}, {"id": "c-none", "part": "C1"}, {"id": "d-run", "part": "D1", "running": True},
            {"id": "b-cli", "part": "B1"}, {"id": "e-train", "part": "E1", "can_start": False, "waits": {"a-web": "x"}}]

    def test_cli_marked_steps_first_then_the_queue_order_running_ones_left_out(self):
        from kitcore import pick
        ids = [r[0] for r in pick.steps(self.POSTS, self.RANK)]
        self.assertEqual(ids, ["b-cli", "e-train", "a-web", "c-none"])
        rows = {r[0]: r for r in pick.steps(self.POSTS, self.RANK)}
        self.assertEqual(rows["b-cli"][2], "CLI")
        self.assertIn("waits: a-web", rows["e-train"][3])

    def test_the_choice_reaches_up_as_lines_it_sources(self):
        from kitcore import pick
        d = tempfile.mkdtemp(prefix="r1j-pick-")
        self.addCleanup(shutil.rmtree, d, True)
        out = os.path.join(d, "pick")

        class Tiles:
            def __init__(self, choice):
                self.choice, self.seen = choice, None

            def run_tiles(self, title, sub, sections, initial, go, hint, on_pick):
                self.seen = sections
                return dict(initial, **self.choice)
        t = Tiles({"role": "part", "post": "b-cli", "confirmed": True})
        rc, said = pick.pick(d, self.POSTS, out=out, tiles=t, rank=self.RANK)
        self.assertEqual((rc, said), (0, "pick: part b-cli"))
        self.assertEqual([k for k, _, _ in t.seen], ["role", "post"])
        r = subprocess.run(["bash", "-c", ". %s; echo $KIT_PICK_ROLE:$KIT_PICK_POST" % shlex_quote(out)],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "part:b-cli")
        rc, said = pick.pick(d, self.POSTS, out=out, tiles=Tiles({"confirmed": False}), rank=self.RANK)
        self.assertEqual((rc, said), (1, "pick: cancelled"))
        rc, said = pick.pick(d, self.POSTS, out=out, tiles=Tiles({"role": "lead", "confirmed": True}), rank=self.RANK)
        self.assertEqual(open(out).read(), "KIT_PICK_ROLE=lead\nKIT_PICK_POST=''\n")

    def test_held_steps_are_listed_last_and_said(self):
        from kitcore import pick
        rank = self.RANK + [{"id": "f-held", "part": "F1", "held": True}]
        rows = pick.steps(dict(self.POSTS, **{"f-held": {"title": "held", "runner": "cli"}}), rank)
        self.assertEqual(rows[-1][0], "f-held")
        self.assertIn("held", rows[-1][3])

    def test_stress_no_tile_screen_or_no_step_is_lead(self):
        from kitcore import pick
        d = tempfile.mkdtemp(prefix="r1j-pick2-")
        self.addCleanup(shutil.rmtree, d, True)
        with mock.patch.object(pick, "_tiles", lambda root: None):
            self.assertEqual(pick.pick(d, {}, rank=[])[1], "pick: the tile screen is not installed here: lead")
        self.assertEqual(pick.sections({}, [])[1][2][0][0], "")

    def test_up_starts_the_picked_part_with_the_part_prompt(self):
        src = open(os.path.join(ROOT, "kit", "up")).read()
        self.assertIn('pick --out "$PICK_FILE"', src)
        self.assertIn("export KIT_ROLE=part KIT_POST=", src)
        prompt = "Your prompt is printed by `python3 -I .kit/kit.py start --role part --post b-cli`: run it and do what it says."
        self.assertTrue(guard_rules.PART_PROMPT.match(prompt))           # a remote part is known by this line too
        self.assertIn("kit.py start --role part --post ${KIT_PICK_POST}", src)

    def test_the_installer_keeps_its_screen(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("r1j_twrp", os.path.join(ROOT, "scripts", "twrp_wizard.py"))
        w = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(w)
        seen = {}

        def fake(title, sub, sections, initial, go, hint, on_pick):
            seen.update(title=title, keys=[k for k, _, _ in sections], go=go)
            st = dict(initial)
            on_pick(st, "autonomy", "x", True)
            return st
        with mock.patch.object(w, "run_tiles", fake), mock.patch.object(w, "push_default", lambda p, a: "pushed"):
            st = w.run_curses_gui({"project_name": "p"}, {"palette": "a"})
        self.assertIn("INSTALLER", seen["title"])
        self.assertEqual(seen["keys"], ["palette", "autonomy", "runtime", "cli", "scope"])
        self.assertEqual(st["trunk_push"], "pushed")


def shlex_quote(s):
    import shlex
    return shlex.quote(s)


class PiecesStillOpen(unittest.TestCase):
    """I39-I40 (D27 class `pieces still open`): a kit-written piece and the part's task for it in other words."""
    PIECE = ("Class fix (D27): its own: check, back after red-resume-a-red-on-main-tests-test-resume-attached-b, "
             "ct1-carte-and-traces-untraced-suites-picked: name its class and fix it at the shared code path")

    def run_sub(self, rows, title):
        from kitcore import guide
        post = {"id": "p", "subtasks": [dict(r) for r in rows]}
        wrote = {}
        with mock.patch.object(guide._posts, "_get_post", lambda pid, db_path=None: post), \
                mock.patch.object(guide._steps, "_board_write", lambda *a: wrote.update(a[3]) or True):
            res = guide.subtask("p", title, status="done", known=True)
        return res, wrote.get("subtasks") or post["subtasks"]

    def test_I39_the_task_in_its_own_words_closes_the_kits_piece(self):
        res, rows = self.run_sub([{"n": 7, "title": self.PIECE, "status": "open", "from": "task"}],
                                 "Class fix (D27): its own: check, back after red-resume and ct1 fixes: name its class "
                                 "and fix it at the shared path")
        self.assertEqual(rows[0]["status"], "done", res)
        self.assertEqual(len(rows), 1)                                    # no second piece made

    def test_I40_two_close_pieces_take_neither(self):
        twin = self.PIECE.replace("check", "breaks")
        res, rows = self.run_sub([{"n": 7, "title": self.PIECE, "status": "open"},
                                  {"n": 8, "title": twin, "status": "open"}],
                                 "Class fix (D27): its own: back after red-resume and ct1 fixes: name its class")
        self.assertEqual([r["status"] for r in rows if r["n"] in (7, 8)], ["open", "open"])

    def test_I37_an_item_with_punctuation_is_named_by_its_words(self):
        root = tempfile.mkdtemp(prefix="r1j-late2-")
        self.addCleanup(shutil.rmtree, root, True)
        import task_sync
        with mock.patch.dict(os.environ, {"KIT_RUN_DIR": os.path.join(root, "run")}):
            task_sync.late_write(root, "p", ["Class fix (D27): its own: pieces still open"])
            intent = {"cases": [{"text": "Class fix (D27): its own: pieces still open: matched by words"}]}
            self.assertEqual(stage_gate.late_hold(root, {}, "p", read=lambda r, pid: {"intent": intent}), "")


if __name__ == "__main__":
    unittest.main()
