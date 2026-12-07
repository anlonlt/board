"""M13: every hook that decides "is this the orchestrator?" reads the role one way.

CR-m12 (2026-11-27): kit_orchestrator_guard cached "other" at its first call, so a takeover later in the session was
never seen; kit_task_train re-read only after 200 KB of growth. The six role-deciding hooks:
save_on_stop (hand-over at the limit), kit_session_start (compaction notice), kit_task_train (task list -> posts),
kit_orchestrator_guard, kit_brief_guard, kit_cards_reminder.

Each case is a session as the hooks see it: they are asked at its first calls (a no is cached where a hook caches),
then the session goes on (its transcript is appended to, the board may change) and they are asked again.

Run via: python3 -m unittest tests.test_m13_one_role -v
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "kit" / "hooks"
QUESTION = "Are there any posts for a Claude code web runners?"          # M12's fixture: 9919b5f1's first words
TAKEOVER = "cd /home/user/board && python3 -I .kit/kit.py resume --role orchestrator"
PART_PROMPT = "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post m13-x`: run it and do it."
SIX = ("save_on_stop", "kit_session_start", "kit_task_train", "guard", "kit_brief_guard",
       "kit_cards_reminder")


def _load(name):
    sys.path.insert(0, str(HOOKS))
    try:
        # P2.4: the cards reminder is a part of observe.py now
        sp = importlib.util.spec_from_file_location(name, HOOKS / ({"kit_cards_reminder": "observe_rules"}.get(name, name) + ".py"))
        mod = importlib.util.module_from_spec(sp)
        sys.modules[name] = mod
        sp.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(HOOKS))


def _usage(total):
    return {"input_tokens": 2, "output_tokens": 50, "cache_read_input_tokens": total - 2000,
            "cache_creation_input_tokens": 1998}


class Session:
    """A Claude Code session on disk: its transcript (appended to as it goes) in a project with a local board."""

    def __init__(self, d, prompt, env=None):
        self.d, self.sid, self.env, self.n = d, "m13-" + uuid.uuid4().hex[:12], dict(env or {}), 0
        self.root = os.path.join(d, self.sid)
        os.makedirs(os.path.join(self.root, ".kit", "board_data"))
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.tp = os.path.join(d, self.sid + ".jsonl")
        self.tokens = 30000
        self._write([{"type": "user", "message": {"role": "user", "content": prompt}},
                     {"type": "assistant", "message": {"id": "a0", "model": "claude-opus-5-5", "usage": _usage(30000),
                                                       "content": [{"type": "text", "text": "Looking."}]}}])
        self.st = {"tasks": {}}                                     # kit_task_train's per-session state file

    def _write(self, events):
        with open(self.tp, "a") as fh:
            for e in events:
                e.update(sessionId=self.sid, cwd="/home/user", gitBranch="HEAD", timestamp="2026-11-26T21:06:00Z")
                fh.write(json.dumps(e) + "\n")

    def run(self, cmd, out="ok", text=None):
        """One Bash call and its result (an assistant text first when given); context rises 8k a call."""
        self.n += 1
        self.tokens += 8000
        content = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "tool_use", "id": "t%d" % self.n, "name": "Bash", "input": {"command": cmd}}]
        self._write([{"type": "assistant", "message": {"id": "m%d" % self.n, "model": "claude-opus-5-5",
                                                       "usage": _usage(self.tokens), "content": content}},
                     {"type": "user", "toolUseResult": {}, "message": {"role": "user", "content": [
                         {"type": "tool_result", "tool_use_id": "t%d" % self.n, "content": out}]}}])

    def pad(self, kb):
        """Ordinary work: `cat` calls whose results add about `kb` KB to the transcript."""
        for _ in range(max(1, kb // 50)):
            self.run("cat kit/board/server.py", out="x = 1  # ordinary code\n" * 2200)

    def end(self, peak):
        self.tokens = peak
        self._write([{"type": "assistant", "message": {"id": "e%d" % self.n, "model": "claude-opus-5-5",
                                                       "usage": _usage(peak), "content": [{"type": "text", "text": "."}]}}])

    def name_orchestrator(self, sid):
        """The board's `_orchestrator` post names `sid` (a hand-over, or a successor named after its first calls)."""
        db = os.path.join(self.root, ".kit", "board_data", "board.db")
        con = sqlite3.connect(db)
        con.execute("create table if not exists docs (collection text, doc_id text, data text)")
        con.execute("delete from docs where collection='posts' and doc_id='_orchestrator'")
        con.execute("insert into docs values ('posts', '_orchestrator', ?)", (json.dumps({"session_id": sid}),))
        con.commit()
        con.close()
        st = os.stat(db)
        os.utime(db, (st.st_atime, st.st_mtime + 2))                  # a later write on a coarse-clock file system

    def payload(self, event):
        return {"hook_event_name": event, "session_id": self.sid, "transcript_path": self.tp, "cwd": self.root}


class SixHooks:
    """What each of the six hooks decides of a session, through its own entry where it has one."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.mods = {n: _load(n) for n in ("save_on_stop", "kit_task_train", "guard",
                                           "kit_brief_guard", "kit_cards_reminder")}

    def _env(self, s):
        e = {k: v for k, v in os.environ.items()
             if k not in ("KIT_ROLE", "HARMONIZE_ROLE", "KIT_SESSION_NAME", "CLAUDE_CODE_SESSION_ID",
                          "CLAUDE_CODE_TASK_LIST_ID", "CLAUDE_CODE_REMOTE", "KIT_POST")}
        e.update(CLAUDE_PROJECT_DIR=s.root, TMPDIR=self.tmp, **s.env)
        return e

    def _sub(self, hook, s, payload):
        out = subprocess.run([sys.executable, "-I", str(HOOKS / hook)], input=json.dumps(payload), capture_output=True,
                             text=True, env=self._env(s), cwd=s.root, timeout=60).stdout
        return out

    def ask(self, s):
        """{hook: True when it says orchestrator}. pre_compact: its Stop past 380k blocks with the hand-over (its
        once-flag cleared); session_start: its compaction notice names the orchestrator's hand-over."""
        out = {}
        flag = os.path.join(self.tmp, "kit-handover-%s.flag" % s.sid)
        if os.path.exists(flag):
            os.remove(flag)
        s.end(max(s.tokens, 400000))
        stop = self._sub("save_on_stop.py", s, dict(s.payload("Stop"), stop_hook_active=False)).strip()
        out["save_on_stop"] = bool(stop) and json.loads(stop).get("decision") == "block" and \
            "handover.py --role orchestrator" in json.loads(stop).get("reason", "")
        if os.path.exists(flag):
            os.remove(flag)
        note = self._sub("kit_session_start.py", s, dict(s.payload("SessionStart"), source="compact"))
        out["kit_session_start"] = "handover.py --role orchestrator" in note
        with mock.patch.dict(os.environ, self._env(s), clear=True), mock.patch.object(tempfile, "tempdir", self.tmp), \
                mock.patch.object(self.mods["kit_cards_reminder"], "MARK", os.path.join(self.tmp, "no-mark")):
            out["kit_task_train"] = self.mods["kit_task_train"].is_orchestrator(s.payload("PostToolUse"), s.st)
            for n in ("guard", "kit_brief_guard", "kit_cards_reminder"):
                out[n] = bool(self.mods[n].is_orchestrator(s.payload("PreToolUse")))
        return out


def count(said):
    return sum(1 for n in SIX if said.get(n))


class OneRole(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.d = self._d.name
        self.tmp = os.path.join(self.d, "tmp")
        os.makedirs(self.tmp)
        self.hooks = SixHooks(self.tmp)

    def tearDown(self):
        self._d.cleanup()

    def session(self, prompt=QUESTION, env=None):
        return Session(self.d, prompt, env)

    def first_calls(self, s, times=2):
        """The hooks answer at the session's first calls: not the orchestrator (a no each caches)."""
        for i in range(times):
            s.run("ls" if i % 2 == 0 else "git status")
            self.assertEqual(count(self.hooks.ask(s)), 0, "before any takeover no hook says orchestrator")

    # I1: answered "no" at its first calls, then `kit.py resume --role orchestrator`: 6 of 6 now say orchestrator
    def test_I1_takeover_after_cached_no_reads_orchestrator_in_six(self):
        """(CR-m12) M12's takeover fixture: an owner question first, the hooks say no, then the takeover."""
        s = self.session()
        self.first_calls(s)
        s.run(TAKEOVER)
        said = self.hooks.ask(s)
        self.assertEqual(said, {n: True for n in SIX}, "6 of 6 say orchestrator: %s" % said)

    def test_stress_I1_small_takeover_after_big_work_launched_as_part(self):
        """A 300 KB session launched with KIT_ROLE=part, asked many times as it grew; the takeover adds a few hundred
        bytes (well under the 200 KB re-read), then a launch: 6 of 6."""
        s = self.session(env={"KIT_ROLE": "part"})
        s.pad(300)
        self.first_calls(s, times=3)
        s.pad(100)
        self.assertEqual(count(self.hooks.ask(s)), 0)
        s.run(TAKEOVER, text="Taking over as the orchestrator.")
        s.run("python3 -I .kit/kit.py launch m13")
        said = self.hooks.ask(s)
        self.assertEqual(said, {n: True for n in SIX}, said)

    # I2: the board's `_orchestrator` post names the session after its first calls
    def test_I2_named_by_the_orchestrator_post_after_first_calls(self):
        s = self.session("Run `python3 -I .kit/kit.py resume` and tell me where things stand.")
        self.first_calls(s)
        s.name_orchestrator(s.sid)
        s.run("git log --oneline -3")
        said = self.hooks.ask(s)
        self.assertEqual(said, {n: True for n in SIX}, said)

    def test_stress_I2_named_while_the_transcript_did_not_grow(self):
        """The post first names another session (still no), then this one, with not a byte added to the transcript
        between the cached no and the question."""
        s = self.session()
        self.first_calls(s)
        s.name_orchestrator("someone-else-" + uuid.uuid4().hex[:6])
        self.assertEqual(count(self.hooks.ask(s)), 0, "another session named: still no")
        s.name_orchestrator(s.sid)
        said = self.hooks.ask(s)
        self.assertEqual(said, {n: True for n in SIX}, said)

    # I3: a question-only session and a part stay "no" in all six, also past 200 KB of ordinary work
    def test_I3_question_and_part_stay_other_past_200kb(self):
        q = self.session()
        self.first_calls(q)
        q.pad(450)
        self.assertEqual(count(self.hooks.ask(q)), 0, "a question session never reads orchestrator")
        p = self.session(PART_PROMPT, env={"KIT_ROLE": "part"})
        p.run("python3 -I .kit/kit.py resume --role part --post m13-x")
        self.assertEqual(count(self.hooks.ask(p)), 0)
        p.pad(450)
        self.assertEqual(count(self.hooks.ask(p)), 0, "a part never reads orchestrator")

    def test_stress_I3_part_that_reads_the_orchestrator_words(self):
        """A part that reads the `_orchestrator` post, cats orchestrator.md and talks of the orchestrator (marks a
        re-read looks for) while the board names another session: 0 of 6."""
        p = self.session(PART_PROMPT, env={"KIT_ROLE": "part"})
        p.name_orchestrator("the-real-orchestrator")
        p.run("python3 -I .kit/kit.py resume --role part --post m13-x")
        self.assertEqual(count(self.hooks.ask(p)), 0)
        p.run("python3 -I .kit/board_cli.py get posts _orchestrator", text="I report to the orchestrator.")
        p.run("cat .kit/orchestrator.md")
        p.name_orchestrator("the-real-orchestrator-2")
        self.assertEqual(count(self.hooks.ask(p)), 0, "0 of 6")


if __name__ == "__main__":
    unittest.main()
