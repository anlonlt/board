"""K2: saves, loops and errors said (P2.3b, P2.4b, N5, O3, O4, CA4 of docs/CLEANUP-PLAN.md § 0.3).

Each case of the step's intent has a test named for it (test_I<n>_...) and a stress variant (test_stress_I<n>_...).
"""
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "kit" / "hooks"
OBSERVE = HOOKS / "observe.py"
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY", "GIT_"))}
sys.path.insert(0, str(HOOKS))


def git(cwd, *a, check=True):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),
                          capture_output=True, text=True, check=check)


class Project(unittest.TestCase):
    """A clone with the kit's save in .kit/, its origin a bare repo next to it."""

    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="k2-"))
        self.addCleanup(__import__("shutil").rmtree, self.t, True)
        self.origin = self.t / "origin.git"
        git(self.t, "init", "-q", "--bare", str(self.origin))
        self.p = self.t / "p"
        git(self.t, "init", "-q", "-b", "work", str(self.p))
        (self.p / ".kit").mkdir()
        (self.p / ".kit" / "landing.py").write_bytes((ROOT / "kit" / "landing.py").read_bytes())
        __import__("shutil").copytree(ROOT / "kit" / "kitcore", self.p / ".kit" / "kitcore")
        (self.p / ".kit" / "config.json").write_text(json.dumps({"kit": {"wip": "push"}}))
        (self.p / ".git" / "info" / "exclude").write_text(".kit/\n")
        (self.p / "a.txt").write_text("0\n")
        git(self.p, "add", "a.txt")
        git(self.p, "commit", "-qm", "base")
        git(self.p, "remote", "add", "origin", str(self.origin))
        git(self.p, "push", "-q", "-u", "origin", "work")

    def remote(self, ref):
        return git(self.origin, "rev-parse", "-q", "--verify", ref, check=False).stdout.strip()

    def observe(self, payload, **env):
        return subprocess.run([sys.executable, "-I", str(OBSERVE)], input=json.dumps(payload), capture_output=True,
                              text=True, timeout=60, env=dict(ENV, CLAUDE_PROJECT_DIR=str(self.p), KIT_HOOK_RUNTIME="cli",
                                                              KIT_LOOP="0", **env))

    def edit_payload(self, sid="k2-session"):
        return {"hook_event_name": "PostToolUse", "session_id": sid, "cwd": str(self.p), "tool_name": "Edit",
                "tool_input": {"file_path": str(self.p / "a.txt"), "old_string": "0", "new_string": "1"},
                "tool_response": {"filePath": str(self.p / "a.txt")}}


# ---------------------------------------------------------------- P2.3b: the work-in-progress bound, without the race

class MidTurnSave(Project):
    def _wait_remote(self, ref, timeout=40):
        end = time.time() + timeout
        while time.time() < end:
            got = self.remote(ref)
            if got:
                return got
            time.sleep(0.3)
        return ""

    def test_I1_mid_turn_save_through_the_observe_hook(self):
        """A session cut mid-turn (no Stop ever runs): its uncommitted edit is on origin's wip/<branch>, saved by the
        PostToolUse part of observe.py once wip_minutes passed; the branch and its index are untouched."""
        head = git(self.p, "rev-parse", "HEAD").stdout.strip()
        (self.p / "a.txt").write_text("edited mid-turn\n")
        stamp = self.p / ".kit" / "run" / "wip-last"
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text("0")
        os.utime(stamp, (time.time() - 6 * 60, time.time() - 6 * 60))          # the last save 6 minutes ago
        r = self.observe(self.edit_payload(), KIT_POST="k2-step")
        self.assertEqual(r.returncode, 0, r.stderr)
        sha = self._wait_remote("refs/heads/wip/work")
        self.assertTrue(sha, "the mid-turn save reached origin's wip/work: %s" % (
            (self.p / ".kit" / "run" / "wip-mid-turn.log").read_text() if (self.p / ".kit" / "run" / "wip-mid-turn.log").exists() else ""))
        self.assertEqual(git(self.origin, "show", sha + ":a.txt").stdout, "edited mid-turn\n")
        self.assertEqual(git(self.p, "rev-parse", "HEAD").stdout.strip(), head, "no commit on the branch")
        self.assertEqual(git(self.p, "status", "--porcelain", "--untracked-files=no").stdout.strip(), "M a.txt",
                         "the working index is untouched")

    def test_stress_I1_a_second_call_within_the_bound_saves_nothing(self):
        """Inside wip_minutes no save starts, however many calls come; the first call of a session only starts the clock."""
        import observe_rules as O
        now = time.time()
        self.assertFalse(O.wip_due(str(self.p), now), "the first call starts the clock")
        self.assertFalse(O.wip_due(str(self.p), now + 60))
        self.assertFalse(O.wip_due(str(self.p), now + 4 * 60))
        self.assertTrue(O.wip_due(str(self.p), now + 5 * 60 + 1))
        self.assertFalse(O.wip_due(str(self.p), now + 5 * 60 + 2))
        (self.p / ".kit" / "config.json").write_text(json.dumps({"kit": {"wip_minutes": 1}}))
        self.assertTrue(O.wip_due(str(self.p), now + 6 * 60 + 3))

    def test_stress_I1_fifty_mid_turn_saves_while_the_agent_commits(self):
        """P2.3's recorded race (index.lock), measured on the mid-turn save: 50 saves while the agent adds and commits
        in a loop give 0 index.lock errors, and every commit on the branch is the agent's own."""
        errors = []

        def agent():
            for i in range(120):
                with open(self.p / "a.txt", "a") as fh:
                    fh.write("%d\n" % i)
                (self.p / ("f%d.txt" % i)).write_text("n%d\n" % i)
                for step in (("add", "-A"), ("commit", "-qm", "c%d" % i)):
                    r = git(self.p, *step, check=False)
                    if "index.lock" in r.stderr:
                        errors.append(r.stderr.strip()[:120])
        th = threading.Thread(target=agent)
        th.start()
        env = dict(ENV, KIT_POST="k2-step", GIT_OPTIONAL_LOCKS="0")
        for _ in range(50):
            r = subprocess.run([sys.executable, "-I", str(self.p / ".kit" / "landing.py"), "save", "--mid-turn"],
                               cwd=str(self.p), capture_output=True, text=True, timeout=120, env=env)
            if "index.lock" in r.stdout + r.stderr:
                errors.append((r.stdout + r.stderr).strip()[:120])
        th.join()
        self.assertEqual(errors, [])
        subjects = git(self.p, "log", "--format=%s", "work").stdout.split()
        self.assertTrue(all(re.fullmatch(r"c\d+|base", s) for s in subjects), subjects[:5])
        self.assertTrue(self.remote("refs/heads/wip/work"))


# ---------------------------------------------------------------- P2.4b: LG1's loop kinds, as notices

class LoopKinds(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="k2-loop-")
        os.makedirs(os.path.join(self.root, ".kit"))
        self.addCleanup(__import__("shutil").rmtree, self.root, True)
        self.env = dict(ENV, KIT_HOOK_RUNTIME="cli", KIT_ACTIVITY="0", KIT_WIP="0", KIT_POST="")

    def hook(self, cmd, out, code, sid="loop-1"):
        data = {"hook_event_name": "PostToolUse", "session_id": sid, "cwd": self.root, "tool_name": "Bash",
                "tool_input": {"command": cmd}, "tool_response": {"stdout": out, "exit_code": code}}
        r = subprocess.run([sys.executable, "-I", str(OBSERVE)], input=json.dumps(data), capture_output=True, text=True,
                           timeout=60, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("permissionDecision", r.stdout, "a notice never refuses a tool")
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else ""

    def test_I2_a_cycle_with_no_edit_gets_one_notice(self):
        said = []
        for i in range(3):
            said.append(self.hook("git push origin k2", "! [rejected] k2 -> k2 (fetch first)\nerror: failed to push", 1))
            said.append(self.hook("git pull --no-rebase origin k2", "Already up to date. %d" % i, 0))
        said.append(self.hook("git push origin k2", "! [rejected] k2 -> k2 (fetch first)", 1))
        loops = [s for s in said if "LOOP (" in s]
        self.assertEqual(len(loops), 1, said)
        self.assertRegex(loops[0], r"LOOP \((?:cycle|same refusal)\)")

    def test_I2_a_kit_command_refused_three_times_with_nothing_between(self):
        said = [self.hook("python3 -I .kit/kit.py done k2-x", "NOT READY k2-x: %s\nfix: the form's lead is empty" % w, 1)
                for w in ("a", "b", "c")]
        self.assertFalse(said[0])
        self.assertTrue(any("LOOP (" in s for s in said[1:]), said)

    def test_stress_I2_edit_between_each_rerun_is_never_a_loop(self):
        said = []
        for i in range(6):
            said.append(self.hook("python3 -m unittest tests.test_x", "FAILED (failures=%d)" % (6 - i), 1))
            data = {"hook_event_name": "PostToolUse", "session_id": "loop-1", "cwd": self.root, "tool_name": "Edit",
                    "tool_input": {"file_path": os.path.join(self.root, "x.py"), "old_string": str(i), "new_string": str(i + 1)},
                    "tool_response": {}}
            subprocess.run([sys.executable, "-I", str(OBSERVE)], input=json.dumps(data), capture_output=True, text=True,
                           timeout=60, env=self.env)
        self.assertFalse([s for s in said if "LOOP (" in s], said)

    def test_I5_the_recorded_loops_replayed(self):
        """His goal on real data: LG1's 79 recorded loops (the redo log, git's trunk chases, 38 session traces) replayed
        on the restored kinds: every one caught at or before it was noticed; at most 1 false fire in 24 normal sessions."""
        sys.path.insert(0, str(ROOT / "scripts" / "archive"))
        import loop_replay
        b = loop_replay.bars()
        self.assertGreaterEqual(b["loops"], 79)
        self.assertEqual(b["missed"], [])
        self.assertLessEqual(b["normal_fired"], 1)
        self.assertEqual(b["normal"], 24)

    def test_stress_I5_the_sessions_alone_match_lg1(self):
        """The hook alone, inside one session, on the 38 hashed traces: 4 of 14 loop sessions caught at or before they
        were noticed and 1 of 24 normal sessions fired, as LG1 measured (scripts/archive/loop_replay.py --bars)."""
        sys.path.insert(0, str(ROOT / "scripts" / "archive"))
        import loop_replay
        sess = loop_replay.replay_calls(loop_replay.load_calls(), loop_replay.load_labels())
        hook = sum(1 for r in sess if r["loop"] and any(r["noticed"] and f["at"] <= r["noticed"] + 1 for f in r["fires"]))
        self.assertEqual((len([r for r in sess if r["loop"]]), hook), (14, 4))
        self.assertEqual(sum(1 for r in sess if r["loop"] is False and r["fires"]), 1)


# ---------------------------------------------------------------- N5: work done by hand again becomes a script

def transcript(path, calls):
    """A Claude Code transcript: one assistant tool_use line and its result per call (name, input)."""
    with open(path, "w", encoding="utf-8") as fh:
        for i, (name, inp) in enumerate(calls):
            fh.write(json.dumps({"type": "assistant", "timestamp": "2026-12-10T10:%02d:00Z" % i,
                                 "message": {"content": [{"type": "tool_use", "id": "t%d" % i, "name": name, "input": inp}]}}) + "\n")
            fh.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i,
                                                                          "content": "ok"}]}}) + "\n")


PR = ("curl -s -X POST -H 'Authorization: token ghp_%s' https://api.github.com/repos/anlonlt/board/pulls "
      "-d '{\"title\": \"%s\", \"head\": \"k%d\"}'")


class HandRepeats(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import usage
        self.u = usage
        self.d = tempfile.mkdtemp(prefix="k2-n5-")
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.tp = os.path.join(self.d, "t.jsonl")

    def bash(self, cmd):
        return ("Bash", {"command": cmd})

    def test_I3_the_same_pull_request_by_hand_three_times_is_one_breach(self):
        transcript(self.tp, [self.bash(PR % ("a1", "one", 1)), ("Read", {"file_path": "x"}), self.bash(PR % ("b2", "two", 2)),
                             self.bash("git status"), self.bash(PR % ("c3", "three words", 3))])
        rows, shapes = self.u.repeats(self.tp)
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["kind"], "work done by hand again")
        self.assertIn("R34", rows[0]["rule"])
        self.assertEqual(rows[0]["count"], 3)
        self.assertTrue(rows[0]["shape"].startswith("curl"), rows[0])
        self.assertEqual(list(shapes.values()), [3])

    def test_stress_I3_two_different_shapes_are_none(self):
        transcript(self.tp, [self.bash(PR % ("a", "x", 1)), self.bash(PR % ("b", "y", 2)),
                             self.bash("gh pr create --title t --body b"), self.bash("rsync -a kit/ .kit/")])
        self.assertEqual(self.u.repeats(self.tp)[0], [])

    def test_stress_I3_a_script_written_after_the_second_run_closes_it(self):
        transcript(self.tp, [self.bash(PR % ("a", "x", 1)), self.bash(PR % ("b", "y", 2)),
                             ("Write", {"file_path": os.path.join(self.d, "send_pr.py"), "content": "..."}),
                             self.bash("python3 send_pr.py --title z"), self.bash(PR % ("c", "z", 3))])
        self.assertEqual(self.u.repeats(self.tp)[0], [])

    def test_stress_I3_a_heredoc_is_its_first_statements(self):
        a = "python3 - <<'EOF'\nimport json\nd = json.load(open('%s'))\nprint(d['%s'])\nEOF"
        self.assertEqual(self.u.cmd_shape(a % ("a.json", "x")), self.u.cmd_shape(a % ("b.json", "y")))
        self.assertNotEqual(self.u.cmd_shape(a % ("a.json", "x")),
                            self.u.cmd_shape("python3 - <<'EOF'\nimport os\nprint(os.getcwd())\nEOF"))
        self.assertEqual(self.u.cmd_shape("python3 - <<'EOF'\np = 'a.py'\nopen(p, 'w').write('x')\nEOF"), "",
                         "code that writes a file is an edit, not a repeat")
        for scripted in ("python3 -I .kit/kit.py resume", "python3 scripts/run_all_tests.py --keep-going x", "git status",
                         "python3 tools/send_pr.py --title t", "grep -n x y | head"):
            self.assertEqual(self.u.cmd_shape(scripted), "", scripted)

    def test_stress_I3_two_sessions_make_the_third_time(self):
        transcript(self.tp, [self.bash(PR % ("a", "x", 1)), self.bash(PR % ("b", "y", 2))])
        self.assertEqual(self.u.repeats(self.tp)[0], [])
        rows, shapes = self.u.repeats(self.tp, earlier={self.u.cmd_shape(PR % ("z", "q", 9)): 1})
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["sessions"], rows[0]["count"]), (2, 3))

    def test_I3_the_stop_read_logs_it_in_the_usage_row_and_prints_nothing(self):
        """The usage hook (save_on_stop's first part) writes the breach in the row; nothing is printed into the session."""
        root = os.path.join(self.d, "proj")
        os.makedirs(os.path.join(root, ".kit"))
        git(self.d, "init", "-q", root)
        self.tp = os.path.join(self.d, "n5-s1.jsonl")          # a transcript's name is its session's id
        transcript(self.tp, [self.bash(PR % (c, c, i)) for i, c in enumerate("abc")])
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "usage.py"), "--root", root, "hook"],
                           input=json.dumps({"transcript_path": self.tp, "session_id": "n5-s1", "hook_event_name": "Stop"}),
                           capture_output=True, text=True, timeout=120, env=ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "", "never printed into the session")
        row = json.load(open(os.path.join(root, ".kit", "run", "usage", "n5-s1.json")))
        self.assertEqual([b["kind"] for b in row.get("breaches") or []], ["work done by hand again"])
        self.assertEqual(list(row["hand_shapes"].values()), [3])

    def test_I3_the_kit_only_filter_is_gone_from_usage_lines(self):
        sys.path.insert(0, str(ROOT / "kit"))
        from kitcore import distil
        rows = [{"session_id": "s%d" % i, "cmd_seq": [["sh:curl", 0], ["py:stdin", 0], ["sh:curl", 0]]} for i in range(3)]
        lines = distil.usage_lines(root=str(ROOT), rows=rows)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("sh:curl", lines[0])

    def test_I3_both_briefs_carry_the_reflex(self):
        sys.path.insert(0, str(ROOT / "kit"))
        from kitcore import resume
        self.assertIn("scripted before the third (N5", resume.part("p1", {"task": "t", "train": "x"}))
        self.assertIn("scripted before the third (N5", resume.orchestrator({}))

    def test_I5_the_detector_on_this_machine_s_transcripts(self):
        """His goal on real data: the Claude Code transcripts of this computer, read as the Stop read reads them. The
        bar (measured 2026-12-10): of the 60 largest, at least one has a shape run 3+ times by hand (the 12-09 kind),
        and at most half are flagged."""
        import glob
        fs = sorted(glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")), key=os.path.getsize, reverse=True)[:60]
        if len(fs) < 10:
            self.skipTest("SKIP: fewer than 10 Claude Code transcripts on this computer")
        flagged = [f for f in fs if self.u.repeats(f)[0]]
        self.assertGreaterEqual(len(flagged), 1)
        self.assertLessEqual(len(flagged), len(fs) // 2, "the detector flags most sessions: its shapes are too coarse")


# ---------------------------------------------------------------- O3: no output discarded on a failure path

BAD_DEVNULL = """
import subprocess
def rerun(cmd):
    return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0
"""
BAD_UNREAD = """
import subprocess
def land():
    r = subprocess.run(["make"], capture_output=True, text=True)
    if r.returncode:
        return "REFUSED: make failed"
"""
GOOD = """
import subprocess
def land():
    r = subprocess.run(["make"], capture_output=True, text=True)
    if r.returncode:
        return "REFUSED: make failed: " + r.stderr[-300:]
def probe():
    return subprocess.run(["git", "rev-parse", "-q", "--verify", "x"], capture_output=True).returncode == 0
"""


class OutputKept(unittest.TestCase):
    def lint(self, src):
        sys.path.insert(0, str(ROOT / "tests"))
        import test_boundaries
        return test_boundaries.discarded_output(src)

    def test_I4_a_discarded_output_on_a_failure_path_fails_the_lint(self):
        self.assertEqual(len(self.lint(BAD_DEVNULL)), 1)
        self.assertIn("DEVNULL", self.lint(BAD_DEVNULL)[0])
        self.assertEqual(len(self.lint(BAD_UNREAD)), 1)
        self.assertIn("without the output", self.lint(BAD_UNREAD)[0])

    def test_stress_I4_output_said_with_the_failure_or_a_plain_probe_passes(self):
        self.assertEqual(self.lint(GOOD), [])
        aliased = BAD_UNREAD.replace("r = subprocess.run", "res = subprocess.run").replace("r.returncode", "res.returncode")
        self.assertEqual(len(self.lint(aliased)), 1, "the variable's name does not hide it")

    def test_I4_the_rerun_on_main_keeps_its_words_and_the_platform(self):
        """The 12-10 case: a suite red on main too; the run prints the main rerun's last lines and the detected platform,
        which land's refusal carries (suite_output takes the block under the suite's line)."""
        sys.path.insert(0, str(ROOT / "scripts"))
        import run_all_tests as R
        t = Path(tempfile.mkdtemp(prefix="k2-main-"))
        self.addCleanup(__import__("shutil").rmtree, t, True)
        repo = t / "r"
        git(t, "init", "-q", "-b", "main", str(repo))
        (repo / "tests").mkdir()
        (repo / "tests" / "test_a.py").write_text("import sys\nprint('boom on main: the board server refused')\nsys.exit(1)\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "a")
        sha = git(repo, "rev-parse", "HEAD").stdout.strip()
        mc = R.MainCheck(sha, dict(ENV), str(t), root=str(repo), times=1)
        self.addCleanup(mc.close)
        self.assertIs(mc.red("tests/test_a.py", [sys.executable, "tests/test_a.py"]), True)
        said = mc.said("tests/test_a.py")
        self.assertIn("boom on main: the board server refused", said)
        self.assertRegex(said, r"platform detected: \w+")
        sys.path.insert(0, str(ROOT / "kit"))
        from kitcore import landing
        run = "[RED ON MAIN] tests/test_a.py (1.0 s)\nFAIL x\n" + said + "\n  tests/test_a.py fails on main too\n[PASS] b"
        self.assertIn("boom on main", landing.suite_output(run, ["tests/test_a.py"]))
        self.assertIn("platform detected", landing.suite_output(run, ["tests/test_a.py"]))

    def test_stress_I4_a_rerun_that_could_not_start_says_why(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import run_all_tests as R
        t = Path(tempfile.mkdtemp(prefix="k2-main-"))
        self.addCleanup(__import__("shutil").rmtree, t, True)
        mc = R.MainCheck("0" * 40, dict(ENV), str(t), root=str(t))
        mc.tree = str(t)
        (t / "tests").mkdir()
        (t / "tests" / "test_b.py").write_text("")
        self.assertIsNone(mc._once("tests/test_b.py", [str(t / "no-such-program")], str(t)))
        self.assertIn("could not run it on main", mc.last["tests/test_b.py"])
        self.assertIn("could not run it on main", mc.said("tests/test_b.py"))


# ---------------------------------------------------------------- O4: installable by anyone

class NoOtherProjectsCode(unittest.TestCase):
    def test_I7_no_checker_runs_nothing_and_the_way_to_name_one_is_documented(self):
        sys.path.insert(0, str(ROOT / "kit"))
        from kitcore import doctor
        d = tempfile.mkdtemp(prefix="k2-o4-")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        self.assertIsNone(doctor._memory_checker(d, {}, d), "a project with no checker runs nothing")
        self.assertEqual(doctor._memory_checker(d, {"memory_check": "mycheck --tree {root}"}, "/x"), ["mycheck", "--tree", "/x"])
        os.makedirs(os.path.join(d, ".agents", "skills", "memory", "scripts"))
        open(os.path.join(d, ".agents", "skills", "memory", "scripts", "check.py"), "w").close()
        self.assertTrue(doctor._memory_checker(d, {}, d)[-2].endswith("check.py"))
        self.assertIn("kit.memory_check", (ROOT / "README.md").read_text())
        self.assertNotIn("Harmonize", doctor._memory_checker.__doc__)

    def test_stress_I7_no_project_name_in_shipped_code_outside_comments_and_docstrings(self):
        """Code the kit ships (kit/, install.py) names no project: a string literal that says `harmonize` (a path, an
        environment variable) is a project's code; its name stays only in origin comments and docstrings."""
        import ast
        hits = []
        for p in sorted(ROOT.joinpath("kit").rglob("*.py")) + [ROOT / "install.py"]:
            if p.name.startswith("test_"):
                continue
            tree = ast.parse(p.read_text(encoding="utf-8"))
            docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef,
                    ast.AsyncFunctionDef)) and n.body and isinstance(n.body[0], ast.Expr)}
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and \
                        re.search(r"harmonize/|HARMONIZE_|\.config/harmonize", n.value):
                    hits.append("%s:%d" % (p.relative_to(ROOT), n.lineno))
        self.assertEqual(hits, [])

    def test_I7_the_project_role_variable_comes_from_its_config(self):
        import guard_rules
        d = tempfile.mkdtemp(prefix="k2-o4-")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        os.makedirs(os.path.join(d, ".kit"))
        with open(os.path.join(d, ".kit", "config.json"), "w") as fh:
            json.dump({"project": "Harmonize"}, fh)
        self.assertEqual(guard_rules.project_role_var({"cwd": d}), "HARMONIZE_ROLE")
        with open(os.path.join(d, ".kit", "config.json"), "w") as fh:
            json.dump({"project": "my app"}, fh)
        self.assertEqual(guard_rules.project_role_var({"cwd": d}), "MY_APP_ROLE")


# ---------------------------------------------------------------- CA4: text that is true, and exits right

KIT = ROOT / "scripts" / "kit.py"


class TrueText(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "kit"))
        self.d = tempfile.mkdtemp(prefix="k2-ca4-")
        self.addCleanup(__import__("shutil").rmtree, self.d, True)

    def guard(self, cmd):
        os.makedirs(os.path.join(self.d, ".kit"), exist_ok=True)
        data = {"hook_event_name": "PreToolUse", "session_id": "ca4", "cwd": self.d, "tool_name": "Bash",
                "tool_input": {"command": cmd}}
        r = subprocess.run([sys.executable, "-I", str(HOOKS / "guard.py")], input=json.dumps(data), capture_output=True,
                           text=True, timeout=60, env=dict(ENV, CLAUDE_PROJECT_DIR=self.d))
        return r.returncode, r.stderr

    def test_I6_a_push_refusal_has_no_deletion_footer_and_a_deletion_keeps_it(self):
        rc, err = self.guard("git push origin main")
        self.assertEqual(rc, 2, err)
        self.assertIn("REFUSED: a push to the trunk", err)
        self.assertNotIn("deletion", err)
        rc, err = self.guard("rm -rf /home/someone/project")
        self.assertEqual(rc, 2, err)
        self.assertIn("work lost to a deletion cannot be recovered", err)

    def test_stress_I6_a_force_push_and_git_clean_are_deletions(self):
        import guard_rules
        for reason in ("a force push", "git clean", "git reset --hard", "find -delete outside /tmp",
                       "git branch -D (force-deleting a branch)"):
            self.assertTrue(guard_rules.DELETION.search(reason), reason)
        for reason in ("a pull request merged by hand: ...", "git add of a file the config never lets in (.env)"):
            self.assertFalse(guard_rules.DELETION.search(reason), reason)

    def test_I6_hold_says_the_rule_its_reason_failed(self):
        from unittest import mock
        from kitcore import queue_order, config_sync
        with mock.patch.object(config_sync, "_board_request", return_value={"data": {"status": "planned"}}), \
                mock.patch.object(config_sync, "_resolve_board_token", return_value="t"):
            r = queue_order.hold("s1", why="later", url="http://127.0.0.1:1")
        self.assertFalse(r["ok"])
        self.assertIn("at least %d characters" % queue_order.HOLD_WHY_MIN, r["error"])
        self.assertIn('got 5: "later"', r["error"])

    def test_I6_land_on_a_planned_step_says_planned(self):
        from unittest import mock
        from kitcore import landing
        with mock.patch.object(landing, "_kit", return_value=(0, json.dumps({"steps": [], "post_status": "planned"}), "")):
            self.assertIn("s1 is planned, not complete: `kit.py done s1` first", landing.not_landable("s1"))
        with mock.patch.object(landing, "_kit", return_value=(0, json.dumps({"steps": [], "post_status": None}), "")):
            self.assertEqual(landing.not_landable("nope"), "no post nope on this board")

    def test_I6_not_found_exits_1(self):
        r = subprocess.run([sys.executable, "-I", str(KIT), "portfolio"], capture_output=True, text=True, timeout=60,
                           cwd=str(ROOT), env=ENV)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("portfolio: pass", r.stdout)
        from kitcore import cli_main
        self.assertTrue(cli_main.NOT_FOUND.match("no post nope in the copy"))
        self.assertFalse(cli_main.NOT_FOUND.match("s1 · a title · todo"))

    def test_stress_I6_guide_with_an_unknown_case_exits_1_and_lists_the_cases(self):
        r = subprocess.run([sys.executable, "-I", str(KIT), "guide", "nope"], capture_output=True, text=True, timeout=60,
                           cwd=str(ROOT), env=ENV)
        from kitcore import guide
        if not guide.guide_cases():
            self.skipTest("SKIP: no orchestrator guide in this checkout")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("no case nope", r.stdout)
        self.assertIn("done:", r.stdout)

    def test_stress_I6_redo_refused_for_a_post_that_does_not_exist_writes_no_row(self):
        from unittest import mock
        from kitcore import redo, steps
        with mock.patch.object(steps, "_all_posts", return_value={"s1": {"branch": "k2"}}):
            self.assertIsNone(redo._redo_post_for("nope"))
            self.assertEqual(redo._redo_post_for("k2"), "s1")
            self.assertEqual(redo._redo_post_for("s1"), "s1")
        with mock.patch.object(steps, "_all_posts", return_value={}):
            self.assertEqual(redo._redo_post_for("nope"), "nope", "a board that cannot be read refuses nothing")

    def test_I6_bad_json_is_one_line(self):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "board" / "board_cli.py"), "--url", "http://127.0.0.1:9",
                            "--token", "t", "set", "posts", "x", "--data", "notjson"],
                           capture_output=True, text=True, timeout=60, env=ENV)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertRegex(r.stderr.strip(), r"^error: --data is not JSON \(.*\): notjson$")

    def test_stress_I6_no_cut_url_and_no_None(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import plan_to_board
        url = "https://claude.ai/artifact/Ek79" + "a" * 40
        said = plan_to_board.said_whole("x" * 400 + "\nthe board at " + url + " refused")
        self.assertIn(url, said)
        from kitcore import cli_main
        self.assertEqual(cli_main.heartbeat_said(None), "no heartbeat yet")
        self.assertEqual(cli_main.heartbeat_said(3), "heartbeat 3m ago")

    def test_I6_the_index_names_real_paths(self):
        from kitcore import index
        missing = []
        for _, cmd, _ in index.COMMANDS:
            for part in cmd.split(" / "):
                first = part.split()[0] if part.split() else ""
                if first.endswith(".py") and first not in ("install.py",) and not first.startswith("scripts/"):
                    if not (ROOT / ".kit" / first.replace(".kit/", "")).exists():
                        missing.append(part)
                elif first.startswith("scripts/") and not (ROOT / first).exists():
                    missing.append(part)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
