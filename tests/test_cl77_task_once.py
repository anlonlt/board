#!/usr/bin/env python3
"""CL77: a part reads its task once.

The launch line names only `kit.py resume --role part --post <post>` (no docs/prompts/<post>.md to open first); resume
prints each task line once (pieces cut from the task are numbers pointing into it); `train` skips the reader's own step;
a freshly launched part is not told its own session is "another session", nor warned about the branch its launch is
about to create. Each test is named for the intent case it proves (I1..I5) and has an adversarial `test_stress_` twin.
"""
import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_handoff import ROOT, kit  # noqa: E402

HOOKS = Path(ROOT) / "kit" / "hooks"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


board_guard = _load("cl77_board_guard", HOOKS / "observe_rules.py")   # P2.4: the board records part of observe.py
orch_guard = _load("cl77_orch_guard", HOOKS / "guard.py")
task_train = _load("cl77_task_train", HOOKS / "task_sync.py")
say_once = _load("cl77_say_once", HOOKS / "guard_rules.py")   # P2.2: LAUNCH_RE moved with the Stop rules
usage = _load("cl77_usage", Path(ROOT) / "scripts" / "usage.py")

PID = "cl99-read-once"
NOBRANCH = "zz-cl77-no-such-branch-here"
TASK = ("Measured on CL98: a part reads its task four times.\n"
        "1. The launch prompt names only resume, never the prompt file.\n"
        "2. Resume prints the task once, the pieces as numbers.\n"
        "3. Train skips the part's own step.\n"
        "Check: a fixture launch; fails on main.")


def part_of_every_hook(prompt):
    """The post each launch reader finds in `prompt` (None: not a part's launch)."""
    m = board_guard.PART_PROMPT.match(prompt)
    tt = (task_train.PART_POST.search(prompt) or task_train.PART_POST_ARG.search(prompt)) if task_train.PART_OPEN.match(prompt) else None
    um = usage.PART_PROMPT.search(prompt)
    return {"board_guard": (m.group(1) or m.group(2)) if m else None,
            "orchestrator_guard": orch_guard.part_of(prompt),
            "task_train": tt.group(1) if tt else None,
            "say_it_once": bool(say_once.LAUNCH_RE.match(prompt)),
            "usage": (um.group(1) or um.group(2)) if um else None,
            "kit": kit._steps.launch_post(prompt)}


class LaunchLine(unittest.TestCase):
    def test_I1_launch_names_only_resume_and_every_hook_reads_it(self):
        text = kit._steps._launch_text("docs/prompts/%s.md" % PID)
        self.assertNotIn(".md", text)
        self.assertNotIn("docs/prompts", text)
        self.assertIn("python3 -I .kit/kit.py start --role part --post %s" % PID, text)   # P3.2b: start, not resume
        self.assertEqual(part_of_every_hook(text), {"board_guard": PID, "orchestrator_guard": PID, "task_train": PID,
                                                    "say_it_once": True, "usage": PID, "kit": PID})
        # the CLI launch line carries the same text (backticks escaped for the shell), no file either
        with mock.patch.object(kit._board_git, "_rule", side_effect=lambda k, cli=None: "claude_bg" if k == "launcher" else ()):
            line = kit._steps._launch_line("CL99", PID, cli="cli")        # the bare `claude --bg` line (no post to launch)
        self.assertNotIn("docs/prompts", line)
        self.assertIn("start --role part --post %s" % PID, line)
        self.assertEqual(usage.classify({"branch": "cl99", "first_prompt": text})[1], "CL99")

    def test_stress_I1_extra_words_kept_lookalikes_refused(self):
        # the web launch appends a sentence; the hooks still find the post
        text = kit._steps._launch_text(PID) + " Never attach a repo: the real-project run is the orchestrator's."
        got = part_of_every_hook(text)
        self.assertEqual((got["board_guard"], got["orchestrator_guard"], got["task_train"], got["kit"]), (PID,) * 4)
        self.assertTrue(got["say_it_once"])
        # a prompt that only looks like it (another command, no --post) is not a part's launch
        for fake in ("Your prompt is printed by `rm -rf /`: run it and do it.",
                     "Your prompt is printed by `python3 -I .kit/kit.py resume --role orchestrator`: run it.",
                     "Please run `python3 -I .kit/kit.py resume --role part --post %s`" % PID):
            self.assertIsNone(board_guard.PART_PROMPT.match(fake), fake)
            self.assertIsNone(orch_guard.part_of(fake), fake)
            self.assertIsNone(kit._steps.launch_post(fake), fake)
        # the inline fallback (the board could not be pushed) keeps the extra words, drops the launch line
        inl = kit._checkout._inline_prompt(text, "docs/prompts/%s.md" % PID, "BODY")
        self.assertIn("Never attach a repo", inl)
        self.assertNotIn("printed by", inl)

    def test_I5_old_launch_form_still_read(self):
        old = "Your prompt is docs/prompts/%s.md: run `python3 -I .kit/kit.py resume --role part --post %s`, which prints it, and do it." % (PID, PID)
        got = part_of_every_hook(old)
        self.assertEqual(got, {"board_guard": PID, "orchestrator_guard": PID, "task_train": PID, "say_it_once": True,
                               "usage": PID, "kit": PID})

    def test_stress_I5_old_form_quoted_or_short(self):
        for old in ("Your prompt is docs/prompts/%s.md: read it and do it." % PID,
                    "Your prompt is `docs/prompts/%s.md`: read it and do it." % PID):
            self.assertEqual(kit._steps.launch_post(old), PID, old)
            self.assertTrue(task_train.PART_OPEN.match(old), old)
            self.assertEqual(usage.PART_PROMPT.search(old).group(1), PID)
        self.assertEqual(orch_guard.part_of("Your prompt is docs/prompts/%s.md: read it and do it." % PID), PID)


def _resume(posts, post=PID, env=None):
    env = dict(env or {})
    with mock.patch.object(kit._compact, "_load_board_docs", return_value=(json.loads(json.dumps(posts)), {})), \
            mock.patch.object(kit._index, "_attached_boards", return_value=([], [])), \
            mock.patch.object(kit._resume_cmd, "mark_part_branch"), \
            mock.patch.object(kit._guide, "pieces_file"), \
            mock.patch.dict(os.environ, env, clear=False):
        for k in ("CLAUDE_CODE_REMOTE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "KIT_SESSION_ID", "KIT_POST"):
            if k not in env:
                os.environ.pop(k, None)
        return kit._resume_cmd.resume_role(None, "part", post=post)


def _post(**kw):
    p = {"title": "A part reads its task once", "part": "CL99", "train": "cl77-fixture", "status": "in progress",
         "task": TASK, "subtasks": kit._guide.task_pieces(TASK), "repo": "anlonlt/board"}
    p.update(kw)
    return p


class TaskOnce(unittest.TestCase):
    def test_I2_resume_holds_each_task_line_once(self):
        out = _resume({"_orchestrator": {"session_id": "orch-1"}, PID: _post(differs="CL99 changes the launch line itself.")})
        for line in TASK.splitlines():
            self.assertEqual(out.count(line), 1, "task line %r printed %d times" % (line, out.count(line)))
        self.assertEqual(out.count("A part reads its task once"), 1, "the title twice")
        self.assertEqual(out.count(kit._index.CIRCLE_HEAD), 1, "what this does differently twice")
        self.assertEqual(out.count("CL99 changes the launch line itself."), 1)
        self.assertIn("the task's numbered lines above: [ ] 1 · [ ] 2 · [ ] 3", out)
        for piece in kit._guide.task_pieces(TASK):                     # a piece's title is not a second copy of its line
            self.assertNotIn(". " + piece["title"], out.split("## Its pieces", 1)[1])

    def test_stress_I2_added_piece_keeps_title_done_marks_shown(self):
        rows = kit._guide.task_pieces(TASK)
        rows[1]["status"] = "done"
        rows.append({"n": 4, "title": "Measure tokens with kit.py usage", "status": "doing"})
        task = TASK.replace("2. Resume prints", "2) Resume prints")    # the ")" numbering is a task line too
        out = _resume({PID: _post(task=task, subtasks=rows)})
        pieces = out.split("## Its pieces", 1)[1]
        self.assertIn("[ ] 1 · [x] 2 · [ ] 3", pieces)
        self.assertIn("- [~] 4. Measure tokens with kit.py usage", pieces)   # not in the task: its title stays
        for line in task.splitlines():
            self.assertEqual(out.count(line), 1, line)
        # a piece whose number names no task line (the task was rewritten) keeps its title
        rows2 = [{"n": 7, "title": "Left from an older task", "status": "open", "from": "task"}]
        self.assertIn("- [ ] 7. Left from an older task", _resume({PID: _post(subtasks=rows2)}))


class TrainSkipsOwn(unittest.TestCase):
    POSTS = {
        PID: {"title": "own step", "part": "CL99", "train": "fx", "status": "in progress", "created_at": "2026-11-01",
              "body": "OWN BODY = the task " + TASK, "check": "own-check"},
        "cl98-earlier": {"title": "earlier step", "part": "CL98", "train": "fx", "status": "complete", "created_at": "2026-10-01",
                         "body": "EARLIER BODY", "check": "earlier-check", "bars": ["3 of 4"]},
    }

    def ctx(self, **kw):
        with mock.patch.object(kit._compact, "_load_board_docs", return_value=(json.loads(json.dumps(self.POSTS)), {})):
            return kit._resume_cmd.train_context(None, "fx", **kw)

    def test_I3_train_sections_skips_own_step(self):
        out = self.ctx(level="sections", only=("CL99",), me=PID)
        self.assertNotIn("own-check", out)
        self.assertNotIn("OWN BODY", out)
        self.assertIn("is your own step", out)
        other = self.ctx(level="sections", only=("CL98",), me=PID)
        self.assertIn("earlier-check", other)
        self.assertIn("3 of 4", other)

    def test_stress_I3_zoom_and_full_on_own_step(self):
        z = self.ctx(zoom="CL99", me=PID)
        self.assertNotIn("OWN BODY", z)
        self.assertNotIn(TASK.splitlines()[1], z)
        full = self.ctx(level="full", only=("CL99", "CL98"), me=PID)
        self.assertNotIn("OWN BODY", full)
        self.assertIn("EARLIER BODY", full)
        allsec = self.ctx(level="sections", me=PID)          # every step's sections: own one is a pointer
        self.assertNotIn("own-check", allsec)
        self.assertIn("earlier-check", allsec)
        # another reader (the orchestrator, no own step) still sees the step whole
        self.assertIn("OWN BODY", self.ctx(zoom="CL99"))
        self.assertIn("own-check", self.ctx(level="sections", only=("CL99",)))


WARN_SESSION = "names another session"
WARN_BRANCH = "no such branch"


class FalseAlarms(unittest.TestCase):
    def test_I4_fresh_web_launch_prints_neither_warning(self):
        out = _resume({PID: _post(session_id="session_01ABCfresh", branch=NOBRANCH)},
                      env={"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_01ABCfresh", "CLAUDE_CODE_SESSION_ID": "4a7d-uuid"})
        self.assertNotIn(WARN_SESSION, out)
        self.assertNotIn(WARN_BRANCH, out)
        self.assertNotIn("## FIRST", out)
        self.assertIn("`git checkout -b %s`" % NOBRANCH, out)

    def test_I4_fresh_cli_launch_name_is_its_own(self):
        name = "%s-%s" % (kit._posts._slug(kit._posts._kit_config().get("project") or "project"), kit._posts._slug("CL99", 24))
        out = _resume({PID: _post(session_id=name, branch=NOBRANCH)},
                      env={"CLAUDE_CODE_SESSION_ID": "0f0f-real-uuid", "KIT_POST": PID})
        self.assertNotIn(WARN_SESSION, out)
        self.assertNotIn(WARN_BRANCH, out)

    def test_stress_I4_another_session_or_saved_work_still_warns(self):
        env = {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_01ABCfresh"}
        # another session's id: both warnings (its branch may hold work this checkout lacks)
        out = _resume({PID: _post(session_id="session_01OTHER", branch=NOBRANCH, status="in progress")}, env=env)
        self.assertIn(WARN_SESSION, out)
        self.assertIn(WARN_BRANCH, out)
        # own session, but a checkpoint was saved on that branch: the branch is not new, so warn
        out = _resume({PID: _post(session_id="session_01ABCfresh", branch=NOBRANCH,
                                  checkpoint={"commit": "abc1234", "at": "2026-11-30T00:00:00Z"})}, env=env)
        self.assertIn(WARN_BRANCH, out)
        self.assertNotIn(WARN_SESSION, out)
        # the CLI launch name without KIT_POST (a session started by hand) is not proof it is this one
        name = "%s-%s" % (kit._posts._slug(kit._posts._kit_config().get("project") or "project"), kit._posts._slug("CL99", 24))
        out = _resume({PID: _post(session_id=name, branch=NOBRANCH)}, env={"CLAUDE_CODE_SESSION_ID": "0f0f-real-uuid"})
        self.assertIn(WARN_SESSION, out)
        self.assertIn(WARN_BRANCH, out)


if __name__ == "__main__":
    unittest.main()
