"""LQ1 (the owner, 2026-12-10: "didn't you fix that lands with a queue? Did you put it in instead of just telling me?"):
lands never refuse each other, and a land says its real cause.

- I1: two lands at once in one clone both land; the second waits for the first (one line), no gate goes stale.
- I2: the trunk moved during the gate: land merges the new trunk and reruns only what the new commits reach, then pushes.
- I3: land reads the runner's verdict as the runner prints it (kitcore.suite_lines): red on main is said as the cause.
- I4: `launch` never leaves its prompt commit on the local trunk (CA5): the step's branch holds it.
- I5: a docs-only change runs only the suites that read the file; a stale failure elsewhere is not this change's.

Run via: python3 -m unittest tests.test_lq1_lands_queue -v
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "scripts"))
from test_landing import Repo  # noqa: E402
from kitcore import suite_lines  # noqa: E402
import run_all_tests as rat  # noqa: E402

# The runner's own lines from cleanup/BG2-prebake's refused land (2026-12-10, .kit/run/land-bg2.log, the chat)
BG2_RED = ("tests/test_cl30_kit_scripts.py fails on ff579d96f too (rerun alone there 2 times): red on main, not this "
           "change's; the run goes on")


class Lands(Repo):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.t, "gate.log")

    def gate(self, script):
        """land_suites: a shell script run as each land's gate ({base} is the commit its changes are read from)."""
        p = os.path.join(self.t, "gate.sh")
        Path(p).write_text("#!/bin/sh\necho \"$1\" >> %s\n%s\n" % (self.log, script))
        os.chmod(p, 0o755)
        cfg = json.loads(Path(self.d, ".kit", "config.json").read_text())
        cfg["kit"]["land_suites"] = "%s {base}" % p
        Path(self.d, ".kit", "config.json").write_text(json.dumps(cfg))

    def branch(self, name, f, text):
        self.g("checkout", "-q", "-b", name)
        self.put(f, text)
        self.g("push", "-q", "origin", name)
        self.g("checkout", "-q", "main")

    def land(self, br, **env):
        return subprocess.Popen([sys.executable, "-I", os.path.join(self.d, ".kit", "landing.py"), "land", "--branch", br],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=self.d,
                                env=dict(self.env, **env), start_new_session=True)

    def bases(self):
        return Path(self.log).read_text().split() if os.path.exists(self.log) else []

    def mover(self):
        """Another clone that pushes to the trunk, as the orchestrator's launch did (ff579d96f) during BG2's gate."""
        e = self.clone("e")
        return "git -C %s commit -q --allow-empty -m moved && git -C %s push -q origin HEAD:main" % (e, e)


class TwoLandsAtOnce(Lands):
    # D13 deleted the clone's land lock these tests guarded ("lands run side by side"); GC1: each land claims its branch
    # first and a moved trunk is merged again (tests/test_gc1_gates_claims.py)
    def test_I1_two_lands_at_once_both_land(self):
        self.gate("sleep 2")
        self.branch("b1", "one.txt", "1\n")
        self.branch("b2", "two.txt", "2\n")
        p1 = self.land("b1")
        time.sleep(0.5)
        p2 = self.land("b2")
        o1, o2 = p1.communicate(timeout=120)[0], p2.communicate(timeout=120)[0]
        self.assertEqual((p1.returncode, p2.returncode), (0, 0), o1 + o2)
        self.assertTrue(self.has("one.txt") and self.has("two.txt"))
        self.assertLessEqual(len(self.bases()), 3, self.bases())     # side by side: at most one re-merge, never a loop

    def test_stress_I1_three_lands_and_a_crashed_one(self):
        self.gate("sleep 1")
        for i in (1, 2, 3):
            self.branch("c%d" % i, "c%d.txt" % i, "%d\n" % i)
        ps = [self.land("c%d" % i) for i in (1, 2, 3)]
        outs = [p.communicate(timeout=180)[0] for p in ps]
        self.assertEqual([p.returncode for p in ps], [0, 0, 0], outs)
        self.assertTrue(all(self.has("c%d.txt" % i) for i in (1, 2, 3)))
        # a land killed mid-gate holds nothing another branch's land waits on
        self.gate("sleep 30")
        self.branch("c4", "c4.txt", "4\n")
        before = set(os.listdir(tempfile.gettempdir()))
        dead = self.land("c4")
        time.sleep(1.5)
        os.killpg(dead.pid, 9)
        dead.communicate()
        gate = os.path.join(self.t, "gate.sh")
        for pid in subprocess.run(["pgrep", "-f", gate], capture_output=True, text=True).stdout.split():
            try:
                os.killpg(os.getpgid(int(pid)), 9)
            except OSError:
                pass
        for n in set(os.listdir(tempfile.gettempdir())) - before:  # its throwaway tree, which a crash cannot remove
            if n.startswith("kit-land-"):
                __import__("shutil").rmtree(os.path.join(tempfile.gettempdir(), n), True)
        self.g("worktree", "prune")
        self.gate("true")
        self.branch("c5", "c5.txt", "5\n")
        p = self.land("c5")
        o = p.communicate(timeout=60)[0]
        self.assertEqual(p.returncode, 0, o)
        self.assertTrue(self.has("c5.txt"))


class TrunkMoved(Lands):
    def test_I2_trunk_moved_lands_on_the_second_pass(self):
        mark = os.path.join(self.t, "moved")
        self.gate("[ -f %s ] || { touch %s; %s; }" % (mark, mark, self.mover()))
        self.branch("b1", "one.txt", "1\n")
        old = self.remote()
        p = self.land("b1")
        o = p.communicate(timeout=120)[0]
        self.assertEqual(p.returncode, 0, o)
        self.assertTrue(self.has("one.txt"))
        b = self.bases()
        self.assertEqual(len(b), 2, b)
        self.assertEqual(b[0], old)                                    # first pass: since the trunk
        self.assertNotEqual(b[1], old)                                 # second: since its own first merge only
        self.g("fetch", "-q", "origin")
        self.assertEqual(self.g("log", "-1", "--format=%s", "origin/main^1").stdout.strip(), "moved")

    def test_stress_I2_a_trunk_that_moves_twice_lands_on_the_third_pass(self):
        # GC1 deleted the two-pass cap this test guarded (the owner: "no retry cap"); a refused push with the trunk
        # still is said once (tests/test_gc1_gates_claims.py::ReMerge)
        n = os.path.join(self.t, "n")
        e = self.clone("e")
        self.gate("c=$(cat %s 2>/dev/null || echo 0); if [ $c -lt 2 ]; then echo $((c+1)) > %s; "
                  "git -C %s commit -q --allow-empty -m moved$c && git -C %s push -q origin HEAD:main; fi" % (n, n, e, e))
        self.branch("b1", "one.txt", "1\n")
        p = self.land("b1")
        o = p.communicate(timeout=120)[0]
        self.assertEqual(p.returncode, 0, o)
        self.assertTrue(self.has("one.txt"))
        self.assertEqual(len(self.bases()), 3)

    def test_stress_I2_a_red_second_pass_refuses_and_says_so(self):
        mark = os.path.join(self.t, "moved")
        self.gate("if [ -f %s ]; then echo '[FAIL] tests/test_x.py (1 s)'; echo SUMMARY: 0 passed, 1 failed; "
                  "echo '  FAIL tests/test_x.py'; exit 1; fi; touch %s; %s" % (mark, mark, self.mover()))
        self.branch("b1", "one.txt", "1\n")
        p = self.land("b1")
        o = p.communicate(timeout=120)[0]
        self.assertEqual(p.returncode, 1, o)
        self.assertIn("tests/test_x.py", o)                             # the suite that failed is the cause
        self.assertEqual(len(self.bases()), 2)
        self.assertFalse(self.has("one.txt"))


def runner_lines(red=True, ok_too=True):
    """The runner's real output: rat.run() on a failing suite, the trunk check saying red there too."""
    class Main:
        sha, times = "ff579d96f0000000", 2

        def red(self, name, cmd):
            return red
    lines = []
    todo = [("tests/test_cl30_kit_scripts.py", [sys.executable, "-c", "import sys; print('boom'); sys.exit(1)"], None)]
    if ok_too:
        todo.append(("tests/test_ok.py", [sys.executable, "-c", "print('Ran 1 test')"], None))
    with mock.patch.object(rat, "save_memo", lambda m: None):
        rat.run(todo, {}, None, 2, dict(os.environ), out=lines.append, listen=False, main=Main())
    return "\n".join(lines) + "\n"


class RunnerVerdict(unittest.TestCase):
    def gate(self, text, rc):
        from kitcore import landing
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        Path(d, "out.txt").write_text(text)
        with mock.patch.object(landing, "kit_cfg", lambda: {"land_suites": "cat %s/out.txt; exit %d" % (d, rc)}), \
                mock.patch.object(landing, "new_suites", lambda w, b: []):
            return landing.suites_gate(d, "HEAD", {}, "x")[0]

    def test_I3_red_on_main_line_is_the_cause(self):
        text = runner_lines()
        self.assertIn(suite_lines.red_line("tests/test_cl30_kit_scripts.py", "ff579d96f", 2).strip(), text)
        v = suite_lines.parse(text)
        self.assertEqual(v["red"], ["tests/test_cl30_kit_scripts.py"])
        self.assertEqual(v["passed"], ["tests/test_ok.py"])
        self.assertEqual(v["failed"], [])
        # BG2: the run stopped after that line (no SUMMARY), exit 1: land said "did not run"; it says the runner's line now
        why = self.gate(text, 1)
        self.assertIn(suite_lines.red_line("tests/test_cl30_kit_scripts.py", "ff579d96f", 2).strip()[:60], why)
        self.assertIn(BG2_RED[:60], self.gate(BG2_RED + "\n", 1))        # the very line BG2's land missed is its cause

    def test_stress_I3_every_shape_the_runner_prints(self):
        own = runner_lines(red=False, ok_too=False)                      # failed here, green on main: this change's
        v = suite_lines.parse(own + "=" * 60 + "\nSUMMARY: 0 passed, 1 failed\n" + suite_lines.list_line("FAIL", "tests/test_cl30_kit_scripts.py") + "\n")
        self.assertEqual((v["failed"], v["red"]), (["tests/test_cl30_kit_scripts.py"], []))
        why = self.gate(own, 1)
        self.assertIn("tests/test_cl30_kit_scripts.py", why)
        self.assertNotIn("ff579d96f", why)                               # not red on main: its own
        # cut before the SUMMARY with nothing failed: said as a stopped runner, never "did not run"
        cut = suite_lines.head("PASS", "tests/test_a.py", " (1 tests, 0.1 s)") + "\n"
        self.assertIn("SUMMARY", self.gate(cut, 1))                       # the cause names the missing SUMMARY
        # files left behind fail the run with no suite named: that is the cause
        self.assertIn("left in /tmp past the suites' own temp folders: x", self.gate(cut + "[FAIL] left in /tmp past the suites' own temp folders: x\nSUMMARY: 1 passed, 1 failed\n", 1))
        # too long, not checked, in part
        t = ("[SLOW] tests/test_s.py (over 9 s: rerun alone)\n" + suite_lines.head("FAIL", "tests/test_s.py", ": over 9 s alone here: too long") +
             "\n" + suite_lines.head("NOT CHECKED", "tests/test_n.py", ": needs board_copy") + "\nSUMMARY: x\n" +
             suite_lines.list_line("NOT CHECKED", "tests/test_n.py", "needs board_copy") + "\n" +
             suite_lines.list_line("PARTLY", "tests/test_p.py", "test_a needs board_copy") + "\n")
        v = suite_lines.parse(t)
        self.assertEqual((v["slow"], v["failed"], v["not_checked"]), (["tests/test_s.py"], [], ["tests/test_n.py"]))
        self.assertEqual(suite_lines.unchecked(t), ["tests/test_n.py (needs board_copy)", "tests/test_p.py (in part: test_a needs board_copy)"])
        self.assertIn("tests/test_s.py", self.gate(t, 1))
        # a red verdict with a full SUMMARY and exit 0 still stops the land, with its line
        self.assertIn(BG2_RED[:60].replace("ff579d96f", "ff579d96f"), self.gate(runner_lines() + "SUMMARY: 1 passed, 0 failed, 1 red on main\n  RED ON MAIN tests/test_cl30_kit_scripts.py\n", 0))


import test_launch as TL  # noqa: E402
import test_cl54_prompt_from_post as CL54  # noqa: E402
from test_launch import TOKEN, git  # noqa: E402


class LaunchOffTrunk(TL.Base):
    seed = CL54.PromptFromPost.seed
    fake_claude = TL.Launch.fake_claude

    def test_I4_launch_leaves_the_local_trunk_clean(self):
        repo = self.seed({"project": "Board", "kit": {"runtime": "local", "main_branch": "main"}})
        git(repo, "checkout", "-q", "-B", "main")
        before = git(repo, "rev-parse", "HEAD").strip()
        self.fake_claude()
        k = self.kit_in(repo)
        r = k._launch.launch("cl99-launch-me", url=self.url, token=TOKEN, web=False, gate=False)
        self.assertTrue(r["ok"], r)
        self.assertNotIn("prompt_on_trunk", r)
        self.assertEqual(git(repo, "rev-parse", "HEAD").strip(), before)          # the trunk did not move
        self.assertEqual(git(repo, "status", "--porcelain", "--untracked-files=no"), "")
        self.assertFalse((repo / "docs" / "prompts" / "cl99-launch-me.md").exists() and
                         "Make the launch" in (repo / "docs" / "prompts" / "cl99-launch-me.md").read_text())
        wt = Path(r["worktree"])
        self.assertIn("Make the launch write the prompt", (wt / "docs" / "prompts" / "cl99-launch-me.md").read_text())
        self.assertTrue(git(wt, "log", "-1", "--format=%s").startswith("prompt(CL99)"))

    def test_stress_I4_a_failed_start_leaves_no_worktree_branch_or_trunk_commit(self):
        repo = self.seed({"project": "Board", "kit": {"runtime": "local", "main_branch": "main"}})
        git(repo, "checkout", "-q", "-B", "main")
        before = git(repo, "rev-parse", "HEAD").strip()
        bindir = self.tmp / "bin"
        bindir.mkdir(exist_ok=True)
        (bindir / "claude").write_text("#!/bin/sh\necho 'Workspace not trusted' >&2\nexit 1\n")
        (bindir / "claude").chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": "%s:%s" % (bindir, os.environ.get("PATH", ""))}):
            k = self.kit_in(repo)
            r = k._launch.launch("cl99-launch-me", url=self.url, token=TOKEN, web=False, gate=False)
        self.assertFalse(r["ok"], r)
        self.assertEqual(git(repo, "rev-parse", "HEAD").strip(), before)
        self.assertEqual(git(repo, "branch", "--list", r["branch"]).strip(), "")
        self.assertFalse(os.path.isdir(os.path.join(repo, ".claude", "worktrees", r["branch"])))


class RunsSideBySide(unittest.TestCase):
    def test_I1_another_runs_work_folder_is_not_left_by_this_one(self):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        os.mkdir(os.path.join(d, "kit-tests-mz7ftqj7"))            # k2's land gate, beside LQ1's run (2026-12-10)
        os.mkdir(os.path.join(d, "kit-land-abc"))
        os.mkdir(os.path.join(d, "kit-done-6baqeliy"))                # another session's done, beside it
        open(os.path.join(d, "kit-tests-left"), "w").close()           # a file a suite left: still its fault
        self.assertEqual(rat.stray_after(d, set(), settle=0.1), ["kit-tests-left"])


class LiveLog(unittest.TestCase):
    def test_I3_every_run_names_its_live_log_first_and_a_pipe_hides_nothing(self):
        r = subprocess.run("%s %s --keep-going --fresh n6_since_static | tail -3" % (sys.executable, ROOT / "scripts" / "run_all_tests.py"),
                           shell=True, capture_output=True, text=True, timeout=600, cwd=str(ROOT),
                           env={k: v for k, v in os.environ.items() if k != "KIT_TESTS_LOG"})
        log = None
        for f in sorted((ROOT / ".kit" / "run" / "test-runs").glob("*.log"), key=lambda p: p.stat().st_mtime)[::-1]:
            if "n6_since_static" in f.read_text():
                log = f
                break
        self.assertIsNotNone(log, r.stdout)
        text = log.read_text()
        self.assertTrue(text.strip().splitlines()[-1].startswith(("SUMMARY", "1 folder", "0 folder")) or "SUMMARY:" in text, text[-500:])
        self.assertIn(suite_lines.head("PASS", "tests/test_n6_since_static.py"), text)       # the lines `tail -3` cut are in the log


sys.path.insert(0, str(ROOT / "kit" / "hooks"))
import guard_rules  # noqa: E402
import observe_rules  # noqa: E402,F401
import stage_gate  # noqa: E402


class GuardReadsVariables(unittest.TestCase):
    """The guard refused LQ1's `D=/tmp/x && rm -rf $D`; a sed script's `;` made TR's words "7, of, 11" files."""

    def test_I1_a_variable_the_command_sets_is_its_path(self):
        self.assertIsNone(guard_rules.check("D=/tmp/lq1-x && rm -rf $D"))
        self.assertIsNone(guard_rules.check("D=/tmp/lq1-x; rm -rf ${D}/a"))
        self.assertEqual(stage_gate.bash_targets('f=.kit/run/form/tr.md; sed -i "s/^- 7 of 11 x; 0 rest/- 8/; s/a/b/" $f'),
                         [".kit/run/form/tr.md"])

    def test_stress_I1_an_unknown_or_outside_variable_is_still_refused(self):
        self.assertTrue(guard_rules.check("rm -rf $LQ1_UNSET_NAME"))
        self.assertTrue(guard_rules.check("D=/home/x && rm -rf $D"))
        self.assertTrue(guard_rules.check("D=$(pwd) && rm -rf $D"))
        self.assertIn("kit/x.py", stage_gate.bash_targets("f=kit/x.py; echo 'a; b' > $f"))


class DoneLands(Repo):
    """D9: a done that says OK pushes the step's branch and lands it in the same call."""

    def call(self, landed=(0, "landed")):
        from kitcore import _done, landing
        calls = []
        with mock.patch.dict(os.environ, {"KIT_DONE_LAND": "1"}), \
                mock.patch.object(landing, "land", lambda pid: calls.append(pid) or landed):
            said = _done.land_after_done("s1", self.d)
        return said, calls

    def test_I1_an_ok_done_pushes_and_lands(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("new.txt", "work\n")
        said, calls = self.call()
        self.assertEqual(calls, ["s1"])
        self.assertEqual(self.remote("s1"), self.g("rev-parse", "HEAD").stdout.strip())   # pushed before the land

    def test_stress_I1_uncommitted_work_or_the_trunk_lands_nothing(self):
        said, calls = self.call()                                     # on main: nothing to land
        self.assertEqual((said, calls), ("", []))
        self.g("checkout", "-q", "-b", "s1")
        self.put("calc.py", "changed\n", commit=False)
        said, calls = self.call()
        self.assertEqual(calls, [])
        self.assertEqual(self.remote("s1"), "")                       # nothing pushed either


class DoneGateSinceTrunk(Repo):
    """LQ1's done picked 98 suites: its branch's diff from an old base carried the trunk's own later changes."""

    def gate(self):
        from kitcore import _done, landing
        log = os.path.join(self.t, "base.log")
        with mock.patch.object(landing, "kit_cfg", lambda: {"land_suites": "echo {base} >> %s" % log}):
            said = _done.suites_green({"branch": "s1"}, "s1", self.d)
        return said, Path(log).read_text().split() if os.path.exists(log) else []

    def test_I3_dones_gate_reads_since_the_trunk_as_it_is_now(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("mine.txt", "mine\n")
        self.g("push", "-q", "origin", "s1")
        other = self.clone("o")
        self.put("theirs.py", "X = 1\n", d=other)
        self.g("push", "-q", "origin", "main", d=other)
        self.g("fetch", "-q", "origin")
        said, bases = self.gate()
        self.assertEqual(said, "")
        self.assertEqual(bases, [self.remote("main")])                  # not where s1 left main

    def test_stress_I3_a_branch_on_the_current_trunk_reads_since_it(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("mine.txt", "mine\n")
        self.g("push", "-q", "origin", "s1")
        self.g("fetch", "-q", "origin")
        said, bases = self.gate()
        self.assertEqual(bases, [self.remote("main")])


class LandBranchPost(unittest.TestCase):
    def test_I1_land_branch_takes_its_post(self):
        from kitcore import cli, cli_main
        a = cli.kit_parser(["part"], ["x"], ["cli"]).parse_args(["land", "--branch", "b1", "--post", "p1"])
        self.assertEqual((a.branch, a.job), ("b1", "p1"))
        seen = []
        with mock.patch.object(cli_main._board_facts, "_landing", lambda *x: seen.append(x) or (0, "")), \
                mock.patch.object(cli_main._sessions, "still_working_refusal", lambda *a, **k: ""):   # not this repo's live board (D17)
            cli_main.main(["land", "--branch", "b1", "--post", "p1"])
        self.assertIn("p1", seen[0])                                    # reaches landing.land_branch's post


class LandNamedSuites(unittest.TestCase):
    """D10: a land with --suites runs those on the merged tree: no `land_suites: off` a save could carry to the trunk."""

    def gate(self, words):
        from kitcore import landing
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        Path(d, "scripts").mkdir()
        Path(d, "scripts", "run_all_tests.py").write_text(
            "import sys\nopen(%r, 'w').write(' '.join(sys.argv[1:]))\nprint('SUMMARY: 1 passed, 0 failed')\n" % os.path.join(d, "argv"))
        with mock.patch.object(landing, "kit_cfg", lambda: {}), mock.patch.object(landing, "new_suites", lambda w, b: []):
            why = landing.suites_gate(d, "abc123", {}, "x", words=words)[0]
        return why, Path(d, "argv").read_text().split()

    def test_I2_named_suites_run_instead_of_the_selection(self):
        why, argv = self.gate("lq1 done_checks")
        self.assertEqual(why, "")
        self.assertIn("lq1", argv)
        self.assertIn("done_checks", argv)
        self.assertNotIn("--since", argv)

    def test_stress_I2_no_names_keeps_the_runners_selection(self):
        why, argv = self.gate("")
        self.assertIn("--since", argv)


class PlannedPieces(unittest.TestCase):
    """D8: next items stay on the post as planned pieces; they never hold done or the land."""

    def test_I1_a_planned_piece_does_not_hold_done(self):
        from kitcore import guide
        p = {"subtasks": [{"title": "a", "status": "done"}, {"title": "next thing", "status": "planned"}]}
        self.assertEqual(guide.pieces_holding(p), [])
        self.assertEqual([x["title"] for x in guide.pieces_open(p)], ["next thing"])   # still listed as next
        self.assertIn("planned", guide.SUB_STATES)

    def test_stress_I1_open_and_doing_pieces_still_hold_it(self):
        from kitcore import guide
        p = {"subtasks": [{"title": "a", "status": "open"}, {"title": "b", "status": "doing"}, {"title": "c", "status": "planned"}]}
        self.assertEqual([x["title"] for x in guide.pieces_holding(p)], ["a", "b"])


class TasksFollowTheStep(Repo):
    """LQ1's tasks stopped reaching its post after its session restarted on another branch: the recorded step decides."""

    def post_of(self, prompt):
        import task_sync
        Path(self.d, "t.jsonl").write_text(json.dumps({"type": "user", "message": {"content": prompt}}) + "\n")
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_POST", "KIT_ROLE")}
        with mock.patch.dict(os.environ, env, clear=True):
            return task_sync.part_post({"cwd": self.d, "transcript_path": os.path.join(self.d, "t.jsonl")}, {})

    def test_I4_a_restarted_session_on_another_branch_finds_its_post(self):
        os.makedirs(os.path.join(self.d, ".kit", "run"), exist_ok=True)
        Path(self.d, ".kit", "run", "step").write_text("lq1-lands-x\n")
        self.g("checkout", "-q", "-b", "ledger-words")
        self.assertEqual(self.post_of("You were stopped by the orchestrator by mistake mid-work. Carry on."), "lq1-lands-x")

    def test_stress_I4_no_recorded_step_falls_back_as_before(self):
        self.assertEqual(self.post_of("hello"), "")


class RulesFromChat(unittest.TestCase):
    """His rules said in chat reached no ledger until he asked twice. NR1 (2026-12-10) and the owner (2026-12-11: "You've
    put in rule ledger what belongs in post context"): on a turn he typed, the hook points to the router, never judging
    his words and never naming the ledger; an agent's or another session's message gets nothing."""

    def test_I6_a_turn_he_typed_is_pointed_to_the_router(self):
        import observe_rules
        hint = observe_rules.rule_hint("Aren't you supposed to land it immediately, then do anything else after", role="")
        self.assertIn("kit.py where", hint)
        self.assertNotIn("ledger decide", hint)
        self.assertEqual(observe_rules.rule_hint("How many suits ?", role="orchestrator"), hint, "no word decides")

    def test_stress_I6_a_relayed_comment_an_agent_or_a_background_session_gets_none(self):
        import observe_rules
        for p in ("Board comment from the owner: you should always x", "",
                  "<agent-message from=\"agent-1\">You must never push to main.</agent-message>",
                  "Another Claude session sent a message: the owner should always land first."):
            self.assertEqual(observe_rules.rule_hint(p, role=""), "", p)
        self.assertEqual(observe_rules.rule_hint("you should always land first", role="part"), "")


class KitInFailureLogs(Repo):
    """The owner, 2026-12-10: "track kit version in use and in the failure logs to know what causes what"."""

    def test_I7_a_redo_row_names_the_kit_it_ran_under(self):
        from kitcore import common, redo
        Path(self.d, ".kit", "manifest.json").write_text(json.dumps({"_kit_commit": "abc123def456 2026-12-10T00:00:00Z"}))
        self.assertEqual(common.kit_commit(self.d), "abc123def456")
        row = redo._redo_write({"step": "s1"}, root=self.d)
        self.assertEqual(row["kit"], "abc123def456")

    def test_stress_I7_no_manifest_and_no_kit_history_is_empty_not_an_error(self):
        from kitcore import common
        self.assertEqual(common.kit_commit(self.d), "")


class TaskListStartsFromThePost(unittest.TestCase):
    """W3: a part's empty task list is given its post's open pieces once, at its first prompt."""

    POST = {"subtasks": [{"title": "land it", "status": "done"}, {"title": "fix the gate", "status": "doing"},
                         {"title": "after the land", "status": "planned"}]}

    def test_I7_an_empty_list_gets_the_posts_open_pieces_once(self):
        import task_sync
        st = {"tasks": {}}
        said = task_sync.seed_hint("/x", st, "p1", read=lambda: self.POST)
        self.assertIn("fix the gate", said)
        self.assertIn("after the land", said)
        self.assertNotIn("land it (", said)                          # a done piece is not handed back
        self.assertIsNone(task_sync.seed_hint("/x", st, "p1", read=lambda: self.POST))   # once a session

    def test_stress_I7_a_list_that_has_tasks_or_a_post_with_nothing_open_gets_none(self):
        import task_sync
        self.assertIsNone(task_sync.seed_hint("/x", {"tasks": {"1": "p1"}}, "p1", read=lambda: self.POST))
        self.assertIsNone(task_sync.seed_hint("/x", {"tasks": {}}, "p1", read=lambda: {"subtasks": [{"title": "a", "status": "done"}]}))
        self.assertIsNone(task_sync.seed_hint("/x", {"tasks": {}}, "p1", read=lambda: (_ for _ in ()).throw(ValueError())))


class GateStreams(unittest.TestCase):
    """A background land showed nothing until its gate ended: each line is said as it comes."""

    def test_I3_the_first_line_is_said_before_the_run_ends(self):
        from kitcore import landing
        seen = []
        t0 = time.monotonic()
        rc, text = landing.stream("echo first; sleep 1.5; echo last", ".", 30, dict(os.environ),
                                  say=lambda ln: seen.append((ln.strip(), time.monotonic() - t0)))
        self.assertEqual((rc, text), (0, "first\nlast\n"))
        self.assertLess(seen[0][1], 1.0)                                # not held until the end
        self.assertGreater(seen[1][1], 1.0)

    def test_stress_I3_a_run_past_its_limit_is_stopped_with_what_it_said(self):
        from kitcore import landing
        t0 = time.monotonic()
        rc, text = landing.stream("echo a; sleep 20; echo b", ".", 1, dict(os.environ), say=lambda ln: None)
        self.assertIsNone(rc)
        self.assertEqual(text, "a\n")
        self.assertLess(time.monotonic() - t0, 10)


class FailuresLogged(unittest.TestCase):
    """The owner, 2026-12-10: "Were all your failures automatically logged ?": LQ1's matched none of the 3 kinds."""

    def transcript(self, events):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        f = os.path.join(d, "t.jsonl")
        lines = []
        for i, (kind, x) in enumerate(events):
            if kind == "prompt":
                lines.append({"type": "user", "message": {"content": x}})
            elif kind == "text":
                lines.append({"type": "assistant", "message": {"content": [{"type": "text", "text": x}]}})
            elif kind == "bash":
                cmd, out, bg = x
                lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t%d" % i, "name": "Bash",
                                                                            "input": {"command": cmd, "run_in_background": bg}}]}})
                lines.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": out}]}})
        Path(f).write_text("\n".join(json.dumps(x) for x in lines) + "\n")
        return [b["kind"] for b in rat_usage().breaches(f)]

    def test_I5_lq1s_four_kinds_are_found(self):
        kinds = self.transcript([
            ("prompt", "Aren't you supposed to land it immediately, then do anything else after"),
            ("text", "You're right. Fixing all three now."),
            ("prompt", "next question please"),
            ("bash", ("ps -eo pid,args | grep '[k]it.py land' | awk '{print $1}' | xargs -r kill", "Exit code 144", False)),
            ("bash", ("python3 scripts/run_all_tests.py --keep-going lq1 | tail -3", "SUMMARY", False)),
        ])
        for k in ("his rule not recorded", "said, not done", "a kill that matched its own command",
                  "a test run's output hidden by a pipe"):
            self.assertIn(k, kinds)

    def test_stress_I5_the_same_turns_done_right_log_nothing(self):
        kinds = self.transcript([
            ("prompt", "Aren't you supposed to land it immediately, then do anything else after"),
            ("text", "Recording it, then landing."),
            ("bash", ("python3 -I .kit/kit.py ledger decide --summary land first", "ok", False)),
            ("text", "Landed."),
            ("bash", ("python3 scripts/run_all_tests.py --keep-going lq1 > log 2>&1; tail -3 log", "SUMMARY", True)),
            ("bash", ("kill 4242", "", False)),
        ])
        lq1 = {"his rule not recorded", "said, not done", "a kill that matched its own command",
               "a test run's output hidden by a pipe"}
        self.assertEqual([k for k in kinds if k in lq1], [])


def rat_usage():
    import usage
    return usage


class BreachLogRead(Repo):
    """FL1 (k1-fl1b-1620): the breaches the usage rows hold, read by distil: a rule broken 3 times is a fix item; his rule
    not recorded is a ledger draft; one line reaches the orchestrator."""

    def rows(self, rows, day="2026-12-10"):
        self.g("checkout", "-q", "--orphan", "kit-usage")
        self.g("rm", "-rqf", ".")
        self.put("usage/%s.jsonl" % day, "".join(json.dumps(r) + "\n" for r in rows))
        self.g("push", "-q", "origin", "kit-usage")
        self.g("checkout", "-q", "main")
        self.g("fetch", "-q", "origin", "+refs/heads/kit-usage:refs/remotes/origin/kit-usage")

    def test_I6_a_rule_broken_three_times_and_his_unrecorded_rule_are_said(self):
        import datetime
        from kitcore import distil
        b = lambda k, e="x": {"kind": k, "evidence": e}
        self.rows([{"session_id": "s1", "breaches": [b("said, not done")] * 2 + [b("his rule not recorded", "always land first")]},
                   {"session_id": "s2", "breaches": [{"kind": "said, not done", "rule_id": "D9", "evidence": "y"}]}])
        lines = distil.breach_lines(self.d, today=datetime.date(2026, 12, 10))
        self.assertTrue(any(ln.startswith("D9 broken 3 times in 2 sessions") for ln in lines), lines)
        self.assertTrue(any("always land first" in ln for ln in lines), lines)

    def test_stress_I6_below_three_or_no_usage_branch_says_nothing_about_it(self):
        import datetime
        from kitcore import distil
        d20 = lambda day: [ln for ln in distil.breach_lines(self.d, today=day) if ln.startswith("D20 ")]   # its own rule's line
        self.assertEqual(d20(datetime.date(2026, 12, 10)), [])   # no kit-usage branch
        self.rows([{"session_id": "s1", "breaches": [{"kind": "same test rerun", "evidence": "x"}] * 2}])
        self.assertEqual(d20(datetime.date(2026, 12, 10)), [])
        self.assertEqual(d20(datetime.date(2026, 12, 30)), [])  # out of the week


class LedgerWords(unittest.TestCase):
    def test_I5_an_unquoted_theme_is_recorded_not_lost(self):
        from kitcore import cli
        a = cli.kit_parser(["part"], ["x"], ["cli"]).parse_args(
            ["ledger", "decide", "--summary", "land", "first", "--theme", "land", "first", "--scope", "project"])
        self.assertEqual((a.summary, a.theme, a.scope), ("land first", "land first", "project"))


class DocsLine(unittest.TestCase):
    def test_I5_a_docs_line_runs_only_the_suites_that_read_it(self):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        Path(d, "tests").mkdir()
        Path(d, "tests", "test_mentions.py").write_text("# reads nothing: names docs/CLEANUP-PLAN.md in a comment\n")
        Path(d, "tests", "test_reads.py").write_text("open('docs/CLEANUP-PLAN.md')\n")
        changed = ["docs/CLEANUP-PLAN.md"]
        memo = {"tests/test_reads.py": {"deps": {"files": ["docs/CLEANUP-PLAN.md", "tests/test_reads.py"]}},
                "tests/test_stale.py": {"deps": {"files": ["kit/x.py"]}, "failed": True}}
        self.assertTrue(rat.why_since(memo, "tests/test_reads.py", changed).startswith("touches: docs/CLEANUP-PLAN.md"))
        self.assertEqual(rat.why_since(memo, "tests/test_stale.py", changed), "")      # failed elsewhere: not this change's
        self.assertEqual(rat.static_hit("tests/test_mentions.py", changed, root=d), "")  # a mention is no dependency

    def test_stress_I5_a_code_change_still_reaches_its_suites(self):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        Path(d, "tests").mkdir()
        Path(d, "tests", "test_m.py").write_text("import landing\n")
        self.assertEqual(rat.static_hit("tests/test_m.py", ["kit/kitcore/landing.py"], root=d), "names landing.py")
        memo = {"tests/test_stale.py": {"deps": {"files": ["kit/x.py"]}, "failed": True},
                "tests/test_new.py": {"failed": True}}
        self.assertEqual(rat.why_since(memo, "tests/test_stale.py", ["kit/x.py"]), "touches: kit/x.py")
        self.assertEqual(rat.why_since(memo, "tests/test_new.py", ["docs/a.md"]), "never passed here")  # its text decides
        self.assertEqual(rat.why_since(memo, "tests/test_stale.py", ["tests/test_stale.py"]), "changed: tests/test_stale.py")


if __name__ == "__main__":
    unittest.main()
