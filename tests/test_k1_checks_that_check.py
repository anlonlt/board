"""K1: the kit's checks test what they claim.

P0.5 the plan's silent drops; P0.6 each ledger check fails under its own break; G1 a session's first write to a kit
file names the suites that guard it; OW1 a job's outcome watch, read from each session's transcript.

Run via: python3 -m unittest tests.test_k1_checks_that_check -v
"""
import importlib.util
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


plan_drops = _load("plan_drops", "scripts/plan_drops.py")

STATUS = """### 0.3 Status table

| PR | Title | Author | Verifier | Parallel-safe | Status |
|---|---|---|---|---|---|
| P1.3b | landed | a | b | yes | done |
| P1.5a | review a | a | b | yes | done |
| P1.5b | review b | a | b | yes | done (to verify) |
| P5.2 | pillars | a | b | no | todo |

### 0.4 Jobs
"""


def plan(b_rows, f_rows, sup_rows="| `rm2` a red | P0.3 stops filing RED posts at all |"):
    return STATUS + """
## Appendix B: what happens to each `done` check

| # | Check | Fate |
|---|---|---|
%s

## Appendix C: next

## Appendix F: open board steps

**Built in:** goals.

| Post | Its goal | Built into | The source's Done when |
|---|---|---|---|
%s

**Superseded:** closed.

| Post | Why it is closed |
|---|---|
%s

**Owner questions:** x
""" % (b_rows, f_rows, sup_rows)


class PlanDrops(unittest.TestCase):
    """P0.5 (owner, 2026-12-08): every retire names a reason, every closed row names its source's Done-when items."""

    def test_I1_the_plan_has_no_silent_drop(self):
        with open(os.path.join(ROOT, "docs", "CLEANUP-PLAN.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(plan_drops.drops(text), [])
        self.assertTrue(plan_drops.retire_drops(text) == [] and len(plan_drops.rows(text, "## Appendix B", "## Appendix C")) >= 19)

    def test_I1_a_retire_with_no_reason_is_listed(self):
        text = plan("| 4 | `check_asked` | retire |\n| 6 | `check_intent` | retire (replaced by the audit) |", "")
        got = plan_drops.retire_drops(text)
        self.assertEqual(len(got), 1)
        self.assertIn("check_asked", got[0])

    def test_stress_I1_a_bare_row_id_is_no_reason(self):
        text = plan("| 16 | `check_map` | retire (P3.3) |\n| 17 | `check_reach` | Retire; P3.3. |", "")
        self.assertEqual(len(plan_drops.retire_drops(text)), 2)

    def test_I1_a_closed_row_names_its_done_when(self):
        rows = ("| `bt2` gaps | one fact | P1.3b | |\n"                          # closed, nothing named
                "| `cl74` review | flow | P1.5 | met 1, 2 |\n"                    # closed through P1.5a/b, named
                "| `fb1` bug | fixes | P4.1 + P5.2 | |")                         # open: P5.2 is todo
        got = plan_drops.built_in_drops(plan("", rows))
        self.assertEqual([g.split("`")[1] for g in got], ["bt2"])

    def test_stress_I1_a_row_with_no_column_and_none_without_because(self):
        rows = ("| `cl70` merged | same | P1.3b |\n"
                "| `bt3` batch | writes | P1.3b | none |")
        self.assertEqual(len(plan_drops.built_in_drops(plan("", rows))), 2)

    def test_stress_I1_none_said_for_a_post_that_has_a_list(self):
        rows = "| `cl63` take | runner | P1.3b | none, because its post has no Done-when list |"
        self.assertEqual(plan_drops.built_in_drops(plan("", rows), lists={"cl63": False}), [])
        self.assertEqual(len(plan_drops.built_in_drops(plan("", rows), lists={"cl63": True})), 1)

    def test_stress_I1_a_superseded_row_with_no_reason(self):
        self.assertEqual(len(plan_drops.superseded_drops(plan("", "", "| `rm2` a red | P0.3 |"))), 1)

    def test_I1_the_command_says_each_drop_and_fails(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
            fh.write(plan("| 9 | `record_step_fix` | retire |", "| `bt2` gaps | fact | P1.3b | |"))
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "plan_drops.py"), "--plan", fh.name,
                                "--mirror", ""], capture_output=True, text=True)
        finally:
            os.unlink(fh.name)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stdout.strip().splitlines()), 2)

    def test_I1_real_the_board_copy_agrees_with_the_plan(self):
        """Real data: each "none" the plan says is checked against the post in the board's git copy."""
        with open(os.path.join(ROOT, "docs", "CLEANUP-PLAN.md"), encoding="utf-8") as fh:
            text = fh.read()
        i = text.find("## Appendix F")
        names = [plan_drops.re.findall(r"`([^`]+)`", c[0])[0]
                 for c in plan_drops.rows(text[i:], "**Built in:**", "**Superseded:**")]
        lists = plan_drops.mirror_lists(names)
        if lists is None:
            self.skipTest("no origin/board-mirror in this clone")
        self.assertEqual(plan_drops.built_in_drops(text, lists), [])


def _transcript(d, turns):
    """A Claude Code transcript: turns of (prompt, [("text", s) | ("tool", name)])."""
    import json
    p = os.path.join(d, "t.jsonl")
    with open(p, "w", encoding="utf-8") as fh:
        n = 0
        for prompt, blocks in turns:
            fh.write(json.dumps({"type": "user", "timestamp": "2026-12-10T00:00:%02dZ" % n, "message": {"content": prompt}}) + "\n")
            for kind, x in blocks:
                n += 1
                b = {"type": "text", "text": x} if kind == "text" else {"type": "tool_use", "id": "t%d" % n, "name": x, "input": {}}
                fh.write(json.dumps({"type": "assistant", "timestamp": "2026-12-10T00:00:%02dZ" % n, "message": {"content": [b]}}) + "\n")
    return p


def _usage():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import usage
    return usage


SUMMARY = "Done. " + "Here is everything I did and why, step by step. " * 48     # F60's part: 2,293 characters


class SayItOnceLogged(unittest.TestCase):
    """P0.6, F60 re-pointed: a closing summary on a turn the owner did not type is a logged breach (R21: never refused)."""

    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)

    def kinds(self, turns):
        return [b["kind"] for b in _usage().breaches(_transcript(self.d, turns)) if "'·'" in b["kind"]]

    def test_I2_a_part_closing_summary_is_logged(self):
        got = self.kinds([("Your prompt is printed by kit.py start: run it", [("tool", "Bash"), ("text", SUMMARY)])])
        self.assertEqual(len(got), 1)

    def test_I2_a_session_message_answered_with_a_summary_is_logged(self):
        got = self.kinds([("<cross-session-message from=\"o\">check post x</cross-session-message>", [("text", SUMMARY)]),
                          ("<task-notification>done</task-notification>", [("tool", "Bash"), ("text", "·")])])
        self.assertEqual(len(got), 1)

    def test_stress_I2_his_turn_a_dot_and_text_before_a_tool_are_not(self):
        got = self.kinds([("why is the board slow?", [("text", SUMMARY)]),                          # he typed it
                          ("<task-notification>x</task-notification>", [("text", SUMMARY), ("tool", "Bash"), ("text", "·")]),
                          ("[Request interrupted by user]", []),
                          ("Board comment from the owner: ok", [("tool", "Bash"), ("text", "Answered on the board.")])])
        self.assertEqual(got, [])


def _ledger():
    sys.path.insert(0, os.path.join(ROOT, "kit"))
    import ledger
    return ledger


class LedgerBreaks(unittest.TestCase):
    """P0.6 (audit 2 #13): each entry's design_breaks makes its check fail, and the check passes again on the real code
    (the break runs in a throwaway copy); an entry with no design_breaks is listed by `ledger check`."""

    def entries(self):
        return _ledger().load_entries(os.path.join(ROOT, ".board", "memory"))

    def prove(self, spec, breaks):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import kit  # noqa: F401  (kitcore's hooks are wired by kit.py)
        from kitcore import memory
        from kitcore import posts
        # proved on this very commit (a copy of HEAD), never on main: the check is the one this tree holds
        err, _ = posts.prove_check({"check": memory.design_check_command(spec), "breaks": breaks}, root=ROOT, ref="HEAD")
        return "", err

    def test_I2_every_design_breaks_makes_its_check_fail(self):
        proved = [e for e in self.entries() if e["status"] == "active" and str(e.get("design_breaks") or "").strip()]
        self.assertGreaterEqual(len(proved), 6)
        for e in proved:
            spec = e.get("design_check") or e["enforced_by"].split(";")[0].strip()
            _, err = self.prove(spec, e["design_breaks"])
            self.assertEqual(err, [], e["id"])

    def test_I2_the_re_pointed_entries_name_a_proved_check(self):
        by = {e["id"]: e for e in self.entries()}
        for i in ("F24", "F60", "D5"):
            self.assertTrue(str(by[i].get("design_breaks") or "").strip(), i)
            self.assertIn(by[i]["design_check"].split("::")[0], by[i]["enforced_by"], i)

    def test_stress_I2_a_break_the_check_does_not_see_is_refused(self):
        if os.environ.get("KIT_BREAKS_COPY"):
            self.skipTest("inside a breaks copy: prove_check does not nest")
        _, err = self.prove("test:tests/test_k1_checks_that_check.py::SayItOnceLogged", "true")
        self.assertTrue(err)

    def test_I2_an_entry_without_design_breaks_is_listed(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        with open(os.path.join(d, "ledger.md"), "w", encoding="utf-8") as fh:
            fh.write("# Memory Ledger\n\n## F1 (fix, active): a\nscope: project\nenforced_by: test:tests/a.py\n"
                     "design_check: test:tests/a.py\ndesign_breaks: sed -i s/a/b/ a.py\n\n"
                     "## F2 (fix, active): b\nscope: project\nenforced_by: test:tests/b.py\n\n"
                     "## O3 (observation, active): c\nscope: project\nenforced_by: review\n")
        self.assertEqual(_ledger().check_ledger(d)["no_breaks"], ["F2"])

    def test_I2_real_the_ledger_lists_what_is_not_proved(self):
        res = _ledger().check_ledger(os.path.join(ROOT, ".board", "memory"), root=ROOT)
        proved = {e["id"] for e in self.entries() if str(e.get("design_breaks") or "").strip()}
        self.assertTrue(res["no_breaks"])
        self.assertFalse(proved & set(res["no_breaks"]))


class Restated(unittest.TestCase):
    """P0.6, audit 2 #28: a rule restated outside the ledger saying the opposite (CL89's text against D6) is listed."""

    D6 = {"id": "D6", "kind": "decision", "status": "active",
          "summary": "A problem found in a step's work is fixed at once, never only logged and never planned as a new step"}

    def scan(self, *sents):
        return _ledger().restatements([self.D6], ROOT, texts=[("t:%d" % i, s) for i, s in enumerate(sents)])

    def test_I2_a_template_line_against_d6_is_listed(self):
        got = self.scan("A cause seen twice is planned as a new step by the orchestrator.")
        self.assertEqual([(g["rule"], g["where"]) for g in got], [("D6", "t:0")])

    def test_stress_I2_agreeing_quoted_and_unrelated_lines_are_not(self):
        self.assertEqual(self.scan("A problem is never planned as a new step.",
                                   'The owner said "it is planned as a new step" and we refused.',
                                   "Carry on with the next planned step."), [])

    def test_I2_real_ledger_check_reads_the_kit_texts(self):
        res = _ledger().check_ledger(os.path.join(ROOT, ".board", "memory"), root=ROOT)
        self.assertIsInstance(res["restated"], list)
        texts = _ledger().restated_texts(ROOT)
        where = {w.split(":")[0] for w, _ in texts}
        self.assertTrue({"kit/kitcore/index.py", "kit/templates/part.md"} <= where)


class FirstWriteGuards(unittest.TestCase):
    """G1 (PR #12's A1 session, 2026-12-10): any session's first write to a kit file names the suites that guard it, from
    the runner's own reading; never a block. The session runs none of them (D18, the owner 2026-12-10): `land` does, and a
    session that starts the runner itself is a logged breach (R21), as is output piped into a filter (D19)."""

    def setUp(self):
        import tempfile
        from unittest import mock
        self.run = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.run, True)
        env = mock.patch.dict(os.environ, {"KIT_RUN_DIR": self.run})
        env.start()
        self.addCleanup(env.stop)
        for k in ("KIT_POST", "KIT_ROLE"):
            os.environ.pop(k, None)
        sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
        import stage_gate
        self.sg = stage_gate

    def call(self, tool, sid="g1-a", **inp):
        return {"hook_event_name": "PreToolUse", "session_id": sid, "cwd": ROOT, "tool_name": tool, "tool_input": inp}

    def test_I3_a_plain_session_first_kit_write_names_its_suites(self):
        note = self.sg.guards_note(self.call("Edit", file_path=os.path.join(ROOT, "kit", "kitcore", "redo.py")), ROOT)
        runner = _load("rat_g1", "scripts/run_all_tests.py")
        got = runner.guards(["kit/kitcore/redo.py"], ROOT)
        names = {n for n, _ in got}
        self.assertTrue({"tests/test_cl89_redo.py", "tests/test_rf1_redo_log.py"} <= names, sorted(names)[:20])
        self.assertIn(" %d suite(s) " % len(got), note)
        self.assertNotIn("run_all_tests.py --keep-going", note)                       # D18: no run line handed out
        self.assertEqual(self.sg.guards_note(self.call("Edit", file_path=os.path.join(ROOT, "scripts", "kit.py")), ROOT), "")

    def test_stress_I3_not_a_kit_file_and_a_bash_write_to_install(self):
        self.assertEqual(self.sg.guards_note(self.call("Write", file_path=os.path.join(ROOT, "docs", "x.md")), ROOT), "")
        self.assertEqual(self.sg.guards_note(self.call("Write", file_path=os.path.join(ROOT, ".kit", "kitcore", "redo.py")), ROOT), "")
        self.assertEqual(self.sg.guards_note(self.call("Write", file_path="/tmp/kit/x.py"), ROOT), "")
        note = self.sg.guards_note(self.call("Bash", sid="g1-b", command="sed -i 's/a/b/' install.py"), ROOT)
        self.assertIn("install.py", note)
        self.assertIn("suite(s)", note)

    def test_stress_I3_a_new_file_no_suite_reaches_is_said(self):
        note = self.sg.guards_note(self.call("Write", sid="g1-c", file_path=os.path.join(ROOT, "kit", "kitcore", "zz_%s_g1.py" % "fresh")), ROOT)   # a name no suite holds
        self.assertIn("no suite reaches", note)

    def test_I3_cross_entry_the_hook_itself_tells_a_plain_session_and_lets_it_write(self):
        import json
        env = dict(os.environ, KIT_RUN_DIR=self.run)
        env.pop("KIT_POST", None)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hooks", "stage_gate.py")], cwd=ROOT, env=env,
                           input=json.dumps(self.call("Edit", sid="g1-d", file_path=os.path.join(ROOT, "kit", "ledger.py"))),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("kit/ledger.py", ctx)
        self.assertIn("suite(s)", ctx)

    def kinds(self, calls, start):
        import json
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        p = os.path.join(d, "t.jsonl")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n")
            for i, (name, inp) in enumerate(calls):
                fh.write(json.dumps({"type": "assistant", "timestamp": "2026-12-10T00:00:%02dZ" % i, "message": {
                    "content": [{"type": "tool_use", "id": "c%d" % i, "name": name, "input": inp}]}}) + "\n")
        return [b for b in _usage().breaches(p) if b["kind"].startswith(start)]

    def test_I7_d18_a_session_that_runs_the_runner_is_logged(self):
        run = ("Bash", {"command": "python3 scripts/run_all_tests.py --keep-going"})
        edit = ("Edit", {"file_path": ROOT + "/kit/kitcore/redo.py"})
        got = self.kinds([edit, run, edit, run], "a test-runner run")
        self.assertEqual(len(got), 2)
        self.assertEqual({b["rule_id"] for b in got}, {"D18"})
        self.assertEqual(self.kinds([edit, ("Bash", {"command": "python3 scripts/run_all_tests.py --list"})], "a test-runner run"), [])

    def test_I7_d19_output_piped_into_a_filter_is_one_row_with_its_count(self):
        cmds = [("Bash", {"command": "python3 -m unittest tests.test_x 2>&1 | tail -3"}),
                ("Bash", {"command": "git log --oneline | head -5"}), ("Bash", {"command": "ls"})]
        got = self.kinds(cmds, "output filtered")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["rule_id"], "D19")
        self.assertTrue(got[0]["evidence"].startswith("2 command(s)"))

    def test_I7_d20_a_test_run_again_and_again_is_logged_as_d20(self):
        run = ("Bash", {"command": "python3 -m unittest tests.test_cl64_web_liveness"})
        got = self.kinds([run, run, run], "same test rerun")
        self.assertEqual([b["rule_id"] for b in got], ["D20"])
        self.assertEqual(self.kinds([run, run], "same test rerun"), [])

    def test_stress_I7_a_pipe_inside_quoted_text_or_a_heredoc_is_no_filter(self):
        cmds = [("Bash", {"command": "echo 'a | grep b'"}),
                ("Bash", {"command": "python3 - <<'EOF'\nprint('x | head')\nEOF"}), ("Bash", {"command": "grep -n x f.py"})]
        self.assertEqual(self.kinds(cmds, "output filtered"), [])


class SharedPasses(unittest.TestCase):
    """The orchestrator's item (2026-12-10): a fresh worktree picked 136 suites, borrowing only what main's suites read.
    A pass goes into one register in the clone's git common dir, keyed by the hashes of the files its trace read; every
    worktree reads it back."""

    def setUp(self):
        import tempfile
        from unittest import mock
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.R = _load("rat_reg", "scripts/run_all_tests.py")
        self.reg = os.path.join(self.d, "kit-tests.json")
        p = mock.patch.object(self.R, "register_path", lambda root=None: self.reg)
        p.start()
        self.addCleanup(p.stop)
        self.tree = os.path.join(self.d, "tree")
        os.makedirs(self.tree)
        with open(os.path.join(self.tree, "a.py"), "w") as fh:
            fh.write("x = 1\n")
        self.deps = {"files": ["a.py"], "lists": []}

    def test_I6_a_pass_in_one_worktree_counts_in_another_on_the_same_files(self):
        st = self.R.stamps(self.deps, self.R.Files(self.tree))
        self.R.register_pass("tests/test_a.py", self.deps, st)
        self.R._REG.clear()
        self.assertTrue(self.R.register_hit("tests/test_a.py", self.R.Files(self.tree)))
        self.assertEqual(self.R.why({}, "tests/test_a.py", self.R.Files(self.tree)), "")       # no record here at all
        self.assertEqual(self.R.why({"tests/test_a.py": {"failed": True}}, "tests/test_a.py", self.R.Files(self.tree)),
                         "failed last time")                                                     # a failure here still runs

    def test_stress_I6_changed_contents_and_another_suite_do_not_count(self):
        st = self.R.stamps(self.deps, self.R.Files(self.tree))
        for i in range(6):                                       # older passes roll off, the newest stays
            self.R.register_pass("tests/test_a.py", self.deps, dict(st, extra=str(i)) if i < 5 else st)
        self.R._REG.clear()
        self.assertLessEqual(len(self.R.register_read()["tests/test_a.py"]), self.R.REGISTER_KEEP)
        self.assertFalse(self.R.register_hit("tests/test_b.py", self.R.Files(self.tree)))
        with open(os.path.join(self.tree, "a.py"), "w") as fh:
            fh.write("x = 2\n")
        self.assertFalse(self.R.register_hit("tests/test_a.py", self.R.Files(self.tree)))

    def test_I6_cross_entry_two_worktrees_name_one_register(self):
        self.R2 = _load("rat_reg2", "scripts/run_all_tests.py")
        repo = os.path.join(self.d, "repo")
        git = lambda *a, cwd=repo: subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True)  # noqa: E731
        os.makedirs(repo)
        git("init", "-q")
        git("-c", "user.email=k@x", "-c", "user.name=k", "commit", "-q", "--allow-empty", "-m", "x")
        git("worktree", "add", "-q", os.path.join(self.d, "wt"))
        a, b = self.R2.register_path(repo), self.R2.register_path(os.path.join(self.d, "wt"))
        self.assertEqual(a, b)
        self.assertTrue(a.endswith(os.path.join(".kit", "run", "find.sqlite")))     # CT1: the find index's store


LQ1_SEED = "first TaskCreate 3 | role part | sessions 3 | pass 3 | item lq1-seed"


class OutcomeWatch(unittest.TestCase):
    """OW1 (the owner, 2026-12-10): a job names its outcome watch at Done; each session's end evaluates the open ones;
    resume prints only a failed one; a failure reopens its item (redo row); N passes close it silently."""

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        from kitcore import watch
        self.w = watch

    def test_I4_the_lq1_seed_watch_reads_and_judges_a_session(self):
        w, why = self.w.parse(LQ1_SEED)
        self.assertEqual(why, "")
        self.assertEqual((w["role"], w["sessions"], w["pass"], w["item"]), ("part", 3, 3, "lq1-seed"))
        self.assertTrue(self.w.evaluate(w, ["Bash", "TaskCreate", "Read"]))
        self.assertFalse(self.w.evaluate(w, ["Bash", "Read", "Bash", "TaskCreate"]))
        nb, _ = self.w.parse("no-breach said, not done | role any | sessions 2")
        self.assertTrue(self.w.evaluate(nb, [], [{"kind": "same test rerun"}]))
        self.assertFalse(self.w.evaluate(nb, [], [{"kind": "said, not done"}]))

    def test_stress_I4_lines_that_do_not_read_and_none(self):
        for bad in ("first TaskCreate", "count Bash 3", "first TaskCreate 3 | role robot", "first X 3 | sessions none"):
            self.assertTrue(self.w.parse(bad)[1], bad)
        self.assertEqual(self.w.parse("none: a doc change, nothing a session shows"), (None, ""))
        self.assertEqual(self.w.parse("first X 3 | sessions 2 | pass 5")[0]["pass"], 2)    # never above the sessions

    def test_I4_the_form_puts_the_watch_on_the_post(self):
        import tempfile
        from unittest import mock
        from kitcore import form
        md = tempfile.mkdtemp()                                   # its own memory dir: no pillars.md, so no contribution asked
        self.addCleanup(__import__("shutil").rmtree, md, True)
        patch = mock.patch.object(form, "_memory_dir", return_value=md)
        patch.start()
        self.addCleanup(patch.stop)
        parts = {k: "x" for k in form.FORM_PARTS}
        parts.update(asked="(nothing)", intent="goal: x", artifacts="- a.py", bars="- 1 of 1")
        text = "".join("## %s\n%s\n\n" % (k, v) for k, v in parts.items() if k != "body")
        f, err = form.read_form(text + "## watch\n`%s`\n\n## body\nb\n" % LQ1_SEED)
        self.assertEqual(err, [])
        self.assertEqual(f["watch"]["query"], "first TaskCreate 3")
        self.assertTrue(f["watch"]["since"])
        f, err = form.read_form(text + "## watch\n%s\n\n## body\nb\n" % form.WATCH_FILL)          # left blank: asked, not refused
        self.assertEqual(err, [])
        self.assertNotIn("watch", f)
        self.assertTrue(form.read_form(text + "## watch\nfirst TaskCreate\n\n## body\nb\n")[1])

    def test_I4_cross_entry_a_session_end_row_holds_the_result(self):
        import tempfile
        from unittest import mock
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        p = _transcript(d, [("Your prompt is printed by kit.py start", [("tool", "Bash"), ("tool", "TaskCreate"), ("text", "·")])])
        usage = _usage()
        w, _ = self.w.parse(LQ1_SEED)
        with mock.patch.object(self.w, "open_watches", lambda root, ref=None: [("lq1-x", w), ("orch-y", dict(w, role="orchestrator"))]), \
                mock.patch.object(usage, "save_local", lambda root, row: None):
            row = usage.record(d, p, role="part", session_id="s-1")
        self.assertEqual(row.get("watches"), {"lq1-x": True})

    def rows(self, *oks, pid="lq1-x", since="2026-12-10T00:00:00Z"):
        return [{"watches": {pid: ok}, "ended": "2026-12-11T0%d:00:00Z" % i} for i, ok in enumerate(oks)] + \
               [{"watches": {pid: False}, "ended": "2026-12-09T00:00:00Z"}]                     # before it was set: ignored

    def test_I4_three_passes_close_it_silently_a_failure_is_one_line(self):
        w = dict(self.w.parse(LQ1_SEED)[0], since="2026-12-10T00:00:00Z")
        self.assertEqual(self.w.tally("lq1-x", w, self.rows(True, True, True))["state"], "passed")
        self.assertEqual(self.w.tally("lq1-x", w, self.rows(True, True))["state"], "open")
        self.assertEqual(self.w.tally("lq1-x", w, self.rows(True, False))["state"], "failed")      # 3 of 3 can no longer pass
        posts = {"lq1-x": {"watch": w}, "ok-y": {"watch": dict(w)}}
        rows = self.rows(True, False) + [{"watches": {"ok-y": True}, "ended": "2026-12-11T0%d:00:00Z" % i} for i in range(3)]
        lines = self.w.failed_lines(posts, rows)
        self.assertEqual(len(lines), 1)
        self.assertIn("lq1-x", lines[0])

    def test_stress_I4_settle_reopens_once_and_writes_the_redo_row(self):
        w = dict(self.w.parse(LQ1_SEED)[0], since="2026-12-10T00:00:00Z")
        posts = {"lq1-x": {"watch": w}, "ok-y": {"watch": dict(w)}, "open-z": {"watch": dict(w)}}
        rows = self.rows(False) + [{"watches": {"ok-y": True}, "ended": "2026-12-11T0%d:00:00Z" % i} for i in range(3)]
        wrote, opened, redo = {}, [], []
        got = self.w.settle(posts, rows, write=lambda pid, f: wrote.update({pid: f}),
                            reopen=lambda pid, item, why: opened.append((pid, item)), redo=redo.append)
        self.assertEqual(sorted(got), [("lq1-x", "failed"), ("ok-y", "passed")])
        self.assertEqual(opened, [("lq1-x", "lq1-seed")])
        self.assertEqual([r["step"] for r in redo], ["lq1-x"])
        self.assertTrue(wrote["ok-y"]["watch"]["closed"])
        posts = {k: dict(v, **wrote.get(k, {})) for k, v in posts.items()}
        self.assertEqual(self.w.settle(posts, rows, write=lambda *a: None, reopen=opened.append, redo=redo.append), [])
        self.assertEqual(len(opened), 1)                                                         # once, never again

    def test_I4_real_the_board_copy_is_read(self):
        got = self.w.open_watches(ROOT)
        self.assertIsInstance(got, list)
        self.assertTrue(all(w.get("query") for _, w in got))


if __name__ == "__main__":
    unittest.main()
