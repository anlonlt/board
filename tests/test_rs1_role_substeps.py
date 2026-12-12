"""RS1 (the owner, 2026-12-10/11: "how come in a tasklist, the survey substeps (intent, etc.) isn't shown?" and "what
about for an orchestrator, a clerk, and the reviewer?"): every role's stages carry their fixed substeps as tasks.

- I1: a part's stage line names each stage's substeps; a substep task reaches its post as a tick, never as a piece;
  done names a substep skipped or ticked after the next stage started.
- I2: the orchestrator's Takeover substeps (the clerk only when one runs) and Handover's gap check.
- I3: the review's seven stages each with substeps; the clerk's three stages, none.
- I4: the audit read is ticked only by the session's own task, never from a shell.
- I5: done's check gets -v after a plain `-m unittest`.
- I6: the stage line is resume's alone, not in start's brief.
- I8: a piece added to the post after the seed is named at the next prompt, with its survey task.
- I9: Build refuses while the form's intent has no filled case; the hook says it back.
- I12: a part is never given the orchestrator's hand-over (and, D12, never stopped for one).

Run via: python3 -m unittest tests/test_rs1_role_substeps.py -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
from kitcore import posts, resume, stages  # noqa: E402
import task_sync  # noqa: E402

FILLED = ("## intent\ngoal: \"his words\"\n- I1: one case\n- I2: two\n- I3 [outside]: three\nreal: none: x\n\n"
          "## artifacts\n- auto\n")
BLANK = ("## intent\ngoal: \"t\" <fill: his own words>\n- I1: Part <fill: the case>\n- I2: <fill: the case>\n"
         "- I3 [outside]: <fill: a case>\nreal: <fill: x>\n\n## artifacts\n- auto\n")


class Board:
    """A post in memory: record()'s read and write."""

    def __init__(self, post=None):
        self.post = dict(post or {"title": "t"})
        self.writes = []

    def read(self, pid):
        return dict(self.post)

    def write(self, pid, fields):
        self.writes.append(fields)
        self.post.update(fields)
        return True


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="rs1-")
        self.addCleanup(shutil.rmtree, self.root, True)

    def form(self, text, pid="p1"):
        d = os.path.join(self.root, ".kit", "run", "form")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, pid + ".md"), "w", encoding="utf-8") as fh:
            fh.write(text)

    def rec(self, board, name, sub="", done=False, by="task"):
        return stages.record("p1", name, substep=sub, done=done, root=self.root, by=by, read=board.read, write=board.write)


class Part(Tmp):
    def test_I1_the_part_stage_line_names_every_substep_and_a_tick_reaches_the_post(self):
        line = resume.stage_line("part")
        for stage, subs in resume.substeps("part").items():
            self.assertIn(stage + ": ", line)
            for x in subs:
                self.assertIn(x, line)
        self.assertIn("intent", resume.substeps("part")["Survey"])
        self.assertIn("audit read", resume.substeps("part")["Survey"])
        b = Board()
        self.assertEqual(self.rec(b, "survey", "intent", done=True)[0], 0)
        self.assertIn("done", b.post["stage_log"]["survey/intent"])
        self.assertNotIn("stage", b.writes[-1])               # a substep tick never moves the post's stage

    def test_stress_I1_done_names_a_skipped_substep_and_one_ticked_after_the_next_stage(self):
        b = Board()
        for s in ("brief",):
            self.rec(b, s)
            for x in resume.substeps("part")["Brief"]:
                self.rec(b, s, x, done=True)
        self.rec(b, "survey")
        for x in ("the project's rules", "audit read", "restatement scan"):
            self.rec(b, "survey", x, done=True)
        self.form(FILLED)
        self.rec(b, "build")
        b.post["stage_log"]["survey/intent"] = {"done": "2999-01-01T00:00:00Z"}   # ticked after Build began
        errs = stages.order_errors(b.post)
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("'intent'", errs[0])
        self.assertIn("out of order", errs[0])
        del b.post["stage_log"]["survey/intent"]
        errs = stages.order_errors(b.post)
        self.assertTrue(any("skipped" in e and "'intent'" in e for e in errs), errs)
        self.assertEqual(stages.order_errors({"title": "no stage tasks at all"}), [])
        begun_before = {"stage": "check", "stage_log": {"build": {"done": "x"}, "check": {"start": "y"}}}
        self.assertEqual(stages.order_errors(begun_before), [])     # Brief and Survey began before RS1: not judged

    def test_I1_a_substep_task_is_no_piece_and_its_tick_calls_stage_with_the_task_mark(self):
        got, st = [], {"tasks": {}}
        fake = lambda root, args, raw=False, timeout=15, env=None: (got.append((args, env)), (0, "{}"))[1]  # noqa: E731
        with mock.patch.object(task_sync, "kit", fake):
            task_sync.on_piece("/x", st, "TaskCreate", {"subject": "Survey: intent",
                                                         "metadata": {"stage": "survey", "substep": "intent"}},
                               {"task": {"id": "7"}}, "p1")
            task_sync.on_piece("/x", st, "TaskUpdate", {"taskId": "7", "status": "in_progress"}, None, "p1")
            task_sync.on_piece("/x", st, "TaskUpdate", {"taskId": "7", "status": "completed"}, None, "p1")
        self.assertEqual(got, [(["stage", "p1", "survey", "--substep", "intent", "--done"], {"KIT_STAGE_BY": "task"})])
        self.assertEqual(st.get("subs") or {}, {})


class Orchestrator(unittest.TestCase):
    def test_I2_takeover_has_its_substeps_and_the_clerk_only_when_one_runs(self):
        on = resume.substeps("orchestrator", clerk=True)
        off = resume.substeps("orchestrator", clerk=False)
        self.assertEqual([x for x in on["Takeover"] if x != "clerk"], list(off["Takeover"]))   # the clerk added, alone
        self.assertIn("clerk", on["Takeover"])
        self.assertEqual(on["Handover"], ("gap check",))
        line = resume.stage_line("orchestrator")
        for sub in off["Takeover"]:                                       # the line names each of its substeps
            self.assertIn(sub, line)

    def test_stress_I2_no_clerk_substep_when_the_owner_talks_in_chat(self):
        off = resume.substeps("orchestrator", clerk=False)
        self.assertNotIn("clerk", off["Takeover"])
        line = resume.stage_line("orchestrator", clerk=False)
        self.assertNotIn("clerk", line)
        for sub in off["Takeover"]:
            self.assertIn(sub, line)


class Review(Tmp):
    def test_I3_every_review_stage_has_substeps_and_the_clerk_none(self):
        subs = resume.substeps("review")
        self.assertEqual(list(subs), list(resume.ROLE_STAGES["review"]))
        self.assertEqual(resume.substeps("clerk"), {})
        self.assertNotIn("substep", resume.stage_line("clerk"))

    def test_stress_I3_a_review_stage_with_spaces_and_an_unknown_substep(self):
        b = Board()
        self.assertEqual(self.rec(b, "does the done hold", "its breaks", done=True)[0], 0)
        rc, res = self.rec(b, "does the done hold", "the intent")
        self.assertEqual(rc, 1)
        self.assertIn("no substep", res["error"])
        self.assertEqual(self.rec(b, "nonsense")[0], 1)


class AuditRead(Tmp):
    def test_I4_the_audit_read_is_ticked_by_the_task_hook(self):
        b = Board()
        self.assertEqual(self.rec(b, "survey", "audit read", done=True, by="task")[0], 0)

    def test_stress_I4_a_shell_or_a_script_cannot_tick_the_audit_read(self):
        b = Board()
        for by in ("", "script", "TASK "):
            rc, res = self.rec(b, "survey", "Audit Read", done=True, by=by)
            self.assertEqual(rc, 1)
            self.assertIn("refused", res["error"])
        self.assertEqual(b.writes, [])


class Verbose(unittest.TestCase):
    def test_I5_a_plain_unittest_check_runs_verbose(self):
        cmd = "python3 -m unittest tests/test_x.py"
        got = posts.verbose_check(cmd).split()
        self.assertEqual(got, cmd.split()[:3] + ["-v"] + cmd.split()[3:])    # -v right after unittest, the rest kept

    def test_stress_I5_an_already_verbose_check_and_a_chain_are_kept_right(self):
        for kept in ("python3 -m unittest -v t.py", "python3 -m unittestx a.py", "python3 -m unittest b.py --verbose"):
            self.assertEqual(posts.verbose_check(kept), kept)               # already verbose, or not unittest
        a, b = "python3 -I -m unittest a.py", "python3 -m unittest b.py --verbose"
        self.assertEqual(posts.verbose_check(a + " && " + b), posts.verbose_check(a) + " && " + b)   # each part alone
        self.assertIn("-v", posts.verbose_check(a).split())


class Once(unittest.TestCase):
    def test_I6_the_stage_line_is_not_in_the_briefs(self):
        brief = resume.part("p1", {"part": "P1", "task": "t"})
        for role, text in (("part", brief), ("orchestrator", resume.orchestrator({}))):
            head = resume.stage_line(role).split(",")[0]                  # the stage line's own opening
            self.assertTrue(head)
            self.assertNotIn(head, text, role)

    def test_stress_I6_resume_prints_the_stages_with_their_substeps(self):
        src = (ROOT / "kit" / "kitcore" / "resume_cmd.py").read_text(encoding="utf-8")
        at = src.index('"## Your stages"')
        self.assertIn("substeps(role", src[at:at + 400])


class LateItems(unittest.TestCase):
    def post(self, *titles):
        return {"subtasks": [{"n": i + 1, "title": t, "status": "open"} for i, t in enumerate(titles)]}

    def test_I8_a_piece_added_later_is_named_with_its_survey_task(self):
        st = {"tasks": {}}
        first = task_sync.seed_hint("/x", st, "p1", read=lambda: self.post("a", "b"))
        self.assertIn("a (open)", first)
        self.assertIsNone(task_sync.seed_hint("/x", st, "p1", read=lambda: self.post("a", "b")))
        late = task_sync.seed_hint("/x", st, "p1", read=lambda: self.post("a", "b", "HD1: a hold names a condition"))
        self.assertIn("HD1: a hold names a condition", late)
        self.assertIn("survey_of", late)
        self.assertIn("addBlockedBy", late)
        self.assertNotIn("a (open)", late)

    def test_stress_I8_a_session_seeded_before_the_baseline_is_not_told_every_piece_is_late(self):
        st = {"tasks": {}, "seeded": True}                        # RS1's own session, 2026-12-12: 14 pieces called late
        self.assertIsNone(task_sync.seed_hint("/x", st, "p1", read=lambda: self.post("a", "b")))
        late = task_sync.seed_hint("/x", st, "p1", read=lambda: self.post("a", "b", "c"))
        self.assertIn("c (open)", late)
        self.assertNotIn("a (open)", late)

    def test_stress_I8_a_piece_already_a_task_is_not_named_again(self):
        st = {"tasks": {}, "seeded": True, "subs": {"3": "c"}, "pieces_seen": ["a"]}
        self.assertIsNone(task_sync.seed_hint("/x", st, "p1", read=lambda: self.post("a", "c")))
        st2 = {"tasks": {}, "seeded": True}
        got, fake = [], lambda root, args, raw=False, timeout=15, env=None: got.append(args)  # noqa: E731
        with mock.patch.object(task_sync, "kit", fake):          # a late item's survey task is no piece
            task_sync.on_piece("/x", st2, "TaskCreate", {"subject": "Survey: x", "metadata": {"survey_of": "x"}},
                               {"task": {"id": "9"}}, "p1")
        self.assertEqual(got, [])


class BuildGate(Tmp):
    def test_I9_build_starts_once_the_intent_has_its_cases(self):
        self.form(FILLED)
        b = Board()
        rc, res = self.rec(b, "build")
        self.assertEqual(rc, 0, res)
        self.assertEqual(b.post["stage"], "build")

    def test_stress_I9_build_is_refused_on_a_blank_or_missing_intent_and_the_hook_says_it(self):
        b = Board()
        rc, res = self.rec(b, "build")                         # no form, no intent on the post
        self.assertEqual(rc, 1)
        self.assertIn("IG2", res["error"])
        self.form(BLANK)
        rc, res = self.rec(b, "build")
        self.assertEqual(rc, 1)
        self.assertIn("IG2", res["error"])                      # a blank form: refused the same, for its cases
        self.assertIn("I1", res["error"])
        self.assertEqual(b.writes, [])
        self.assertEqual(self.rec(b, "build", done=True)[0], 0)  # its end is never refused
        out = json.dumps({"error": res["error"]})
        with mock.patch.object(task_sync, "kit", lambda root, args, raw=False, timeout=15, env=None: (1, out)):
            said = task_sync.stage_call("/x", "p1", "build")
        self.assertIn("IG2", said)


class Handover(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="rs1-ho-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.tp = os.path.join(self.root, "t.jsonl")
        with open(self.tp, "w") as fh:
            fh.write("")

    def run_hook(self, briefed, tokens, sid="s1"):
        import save_on_stop
        import stage_gate
        data = {"session_id": sid, "transcript_path": self.tp}
        with mock.patch.object(save_on_stop, "inspect_claude_transcript", return_value=(tokens, "orchestrator")), \
                mock.patch.object(save_on_stop, "session_role", return_value="orchestrator"), \
                mock.patch.object(save_on_stop, "config", return_value={"kit": {}}), \
                mock.patch.object(save_on_stop.tempfile, "gettempdir", return_value=self.root), \
                mock.patch.dict(os.environ, {"KIT_RUN_DIR": os.path.join(self.root, "run")}):
            path2 = stage_gate.state_path(self.root, data)
            os.makedirs(os.path.dirname(path2), exist_ok=True)
            with open(path2, "w") as fh:
                json.dump({"briefed": briefed} if briefed else {}, fh)
            return save_on_stop.claude_handover(data, self.root)

    def test_I12_a_part_whose_transcript_reads_orchestrator_is_never_given_its_hand_over(self):
        self.assertIsNone(self.run_hook("p-step", 390000))         # D12: a part runs to done, never stopped

    def test_stress_I12_a_review_or_a_plain_orchestrator_at_the_limit_is_still_handed_over(self):
        out = self.run_hook("CR-p-step", 390000)                 # a review's post is no part: read as before
        self.assertIn("handover.py", out["reason"])
        self.assertIn("orchestrator", out["reason"])
        env = {k: v for k, v in os.environ.items() if k != "KIT_POST"}
        env["KIT_ROLE"] = "orchestrator"                         # a plain orchestrator: no part record, its role
        with mock.patch.dict(os.environ, env, clear=True):
            out = self.run_hook("", 390000, sid="s2")
        self.assertIn("handover.py", out["reason"])
        self.assertIn("orchestrator", out["reason"])


class ClassFix(unittest.TestCase):
    """D27 handed to RS1: "branch carries another step" (CL78, LW1, then RS1 launched from orch14-allow-test)."""

    def test_I15_a_part_launched_from_the_launchers_branch_starts_from_the_trunk(self):
        from kitcore import launch
        self.assertEqual(launch.start_ref("orch14-allow-test", "rs1", "main", True), "main")

    def test_stress_I15_the_trunk_its_own_branch_a_detached_head_and_no_pushed_trunk_stay(self):
        from kitcore import launch
        self.assertEqual(launch.start_ref("main", "rs1", "main", True), "main")
        self.assertEqual(launch.start_ref("rs1", "rs1", "main", True), "rs1")
        self.assertEqual(launch.start_ref("HEAD", "rs1", "main", True), "HEAD")
        self.assertEqual(launch.start_ref("work", "cl99", "main", False), "work")   # no origin/main: as before
        import ast
        tree = ast.parse((ROOT / "kit" / "kitcore" / "launch.py").read_text(encoding="utf-8"))
        calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertIn("start_ref", calls)                                 # the launch itself goes through it


class CrossEntry(Tmp):
    def test_I1_task_sync_main_records_a_substep_through_the_hook_payload(self):
        """The hook's own entry (stdin payload, as Claude Code sends it), down to the `kit.py stage` call."""
        got = []
        fake = lambda root, args, raw=False, timeout=15, env=None: (got.append((args, env)), (0, "{}"))[1]  # noqa: E731
        payloads = [
            {"hook_event_name": "PostToolUse", "tool_name": "TaskCreate", "session_id": "rs1-x",
             "tool_input": {"subject": "Survey: audit read", "metadata": {"stage": "survey", "substep": "audit read"}},
             "tool_response": {"task": {"id": "4"}}, "cwd": self.root},
            {"hook_event_name": "PostToolUse", "tool_name": "TaskUpdate", "session_id": "rs1-x",
             "tool_input": {"taskId": "4", "status": "completed"}, "cwd": self.root},
        ]
        import io
        with mock.patch.object(task_sync, "kit", fake), mock.patch.dict(os.environ, {"KIT_POST": "p1"}), \
                mock.patch.object(task_sync, "project_dir", return_value=self.root), \
                mock.patch.object(task_sync, "own_step", return_value=("p1", "")):
            for pl in payloads:
                with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(pl))):
                    task_sync.main()
        self.assertEqual(got, [(["stage", "p1", "survey", "--substep", "audit read", "--done"], {"KIT_STAGE_BY": "task"})])

    def test_stress_I4_the_cli_refuses_the_audit_read_from_a_shell(self):
        env = dict(os.environ, KIT_STAGE_BY="", KIT_TEST="1", KIT_BOARD_URL="http://127.0.0.1:9")
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "stage", "p-none", "survey",
                            "--substep", "audit read", "--done"], capture_output=True, text=True, timeout=60, env=env,
                           cwd=str(ROOT))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused", r.stdout)


if __name__ == "__main__":
    unittest.main()
