"""TS1: no full suite, ever.

The owner, 2026-12-05 (chat): "running a full test suite is punishable by death. The suite command doesn't work if keep
going is not added to it. Ever."

scripts/run_all_tests.py refuses --all, a bare --fresh, any run without --keep-going and an unnamed run that would start
every suite, and prints the command to use; land's own call keeps working; a run stops at its first failure and resumes there (D31); the
texts a session reads say --keep-going and never --all; the WASTE hook counts a full run as a breach the first time; the
rule is in the ledger with this file as its check.
"""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import run_all_tests as rat  # noqa: E402
import observe_rules as sig  # noqa: E402  (P2.4: the owner-signal part of observe.py)

RUNNER = os.path.join(ROOT, "scripts", "run_all_tests.py")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _landing():
    """P3.1a: kit/landing.py forwards to kitcore.landing."""
    sys.path.insert(0, os.path.join(ROOT, "kit")) if os.path.join(ROOT, "kit") not in sys.path else None
    from kitcore import landing
    return landing


def main_of(argv):
    """(exit code, what it printed): the runner's main in this process, the device queue and any suite start barred
    (a refusal must come before both)."""
    out = io.StringIO()
    barred = mock.patch.object(rat, "through_device", side_effect=AssertionError("reached the device queue"))
    no_run = mock.patch.object(rat, "run", side_effect=AssertionError("a suite was started"))
    with barred, no_run, contextlib.redirect_stdout(out):
        rc = rat.main(list(argv))
    return rc, out.getvalue()


def cli(*argv):
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_TESTS_VERBOSE", "PYTHONPATH")}
    return subprocess.run([sys.executable, RUNNER] + list(argv), capture_output=True, text=True, env=env, timeout=120)


class I1FullRunRefused(unittest.TestCase):
    def test_I1_all_is_refused_with_the_command_to_use(self):
        r = cli("--all")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("REFUSED: a full run never runs", r.stdout)
        self.assertIn("punishable by death", r.stdout)
        self.assertIn("python3 scripts/run_all_tests.py --keep-going", r.stdout)
        self.assertNotIn("[PASS]", r.stdout)

    def test_stress_I1_every_spelling_of_a_full_run_is_refused_before_the_device_queue(self):
        for argv in (["--all", "--keep-going"], ["--keep-going", "-j", "3", "--all"], ["--al", "--keep-going"],
                     ["--fresh"], ["--fresh", "--keep-going"], ["--fresh", "--keep-going", "-j", "2"],
                     ["--all", "--list"], ["--all", "--since", "HEAD", "--keep-going"], ["--all", "--keep-going", "cl85"]):
            rc, out = main_of(argv)
            self.assertEqual(rc, 2, argv)
            self.assertIn("REFUSED: a full run never runs", out, argv)
            self.assertNotIn("--all", out.split("Run the suites", 1)[1], "the command to use never says --all: %r" % argv)


class I2KeepGoingRequired(unittest.TestCase):
    def test_I2_a_run_without_keep_going_is_refused_and_named_back_with_it(self):
        for argv in ([], ["cl85"], ["--since", "HEAD"], ["-j", "1", "rm1", "lf1"]):
            rc, out = main_of(argv)
            self.assertEqual(rc, 2, argv)
            self.assertIn("--keep-going is required", out, argv)
            self.assertIn("python3 scripts/run_all_tests.py --keep-going" + "".join(" " + w for w in argv), out, argv)

    def test_stress_I2_list_and_clean_still_read_and_keep_going_with_names_passes_the_gate(self):
        a = rat.argparse.Namespace(all=False, fresh=False, words=[], keep_going=False, list=True)
        self.assertEqual(rat.refusal(a, ["--list"]), "", "--list runs no suite: it stays a read")
        a = rat.argparse.Namespace(all=False, fresh=True, words=["cl85"], keep_going=True, list=False)
        self.assertEqual(rat.refusal(a, ["--fresh", "--keep-going", "cl85"]), "", "--fresh with names is no full run")
        a = rat.argparse.Namespace(all=False, fresh=False, words=[], keep_going=False, list=False)
        self.assertTrue(rat.refusal(a, []))
        d = tempfile.mkdtemp(prefix="ts1-clean-")
        self.addCleanup(shutil.rmtree, d, True)
        r = cli("--clean", "--root", d)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("REFUSED", r.stdout)


def suites(fail=()):
    return [(n, [sys.executable, "-c", "import sys; sys.exit(%d)" % (1 if n in fail else 0)], None)
            for n in ("tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "kit/board/test_x.py", "kit/board/test_p.js")]


def drive(todo, memo=None):
    lines, memo = [], {} if memo is None else memo
    with mock.patch.object(rat, "save_memo", lambda m: None):
        results = rat.run(todo, memo, None, 2, dict(os.environ), out=lines.append, listen=False)
    return results, lines, memo


class I3StopsAtTheFirstFailure(unittest.TestCase):
    """D31 (the owner, 2026-12-12: "The --keep going was so that suites continue from where they stopped when they
    resume ?"; 2026-11-24: "if the suite fails, it should stop immediately where it failed"): TS1 read --keep-going as
    "run past every failure"; a run stops at its first failure, and the same command resumes there."""

    def test_I3_the_first_failure_starts_no_other_suite(self):
        results, lines, memo = drive(suites(fail={"tests/test_a.py"}))
        self.assertEqual({r[0] for r in results}, {n for n, _, _ in suites()})     # each has a result
        ran = {r[0] for r in results if r[3] != "not-run"}
        self.assertEqual(ran, {"tests/test_a.py", "tests/test_b.py"})            # the two started at once (-j 2)
        stop = [l for l in lines if l.startswith("[STOP]")]
        self.assertEqual(len(stop), 1, lines)                                       # one stop line, naming the red one
        self.assertIn("tests/test_a.py", stop[0])
        self.assertIn(str(sum(1 for r in results if r[3] == "not-run")), stop[0])  # and how many it did not start
        self.assertTrue(memo["tests/test_a.py"]["failed"], "a failure is never remembered as a pass")
        self.assertNotIn("tests/test_c.py", memo)                                  # never started

    def test_stress_I3_failures_of_every_kind_and_unittest_failfast_is_gone(self):
        bad = {"tests/test_a.py", "kit/board/test_x.py", "kit/board/test_p.js", "tests/test_c.py"}
        results, _, _ = drive(suites(fail=bad))
        self.assertEqual(len(results), 5)
        self.assertEqual({r[0] for r in results if r[1] is False}, {"tests/test_a.py"})
        self.assertEqual({r[0] for r in results if r[3] == "not-run"}, {"tests/test_c.py", "kit/board/test_x.py",
                                                                        "kit/board/test_p.js"})
        results, _, _ = drive(suites())                                            # all green: nothing stops
        self.assertEqual({r[0] for r in results if r[1]}, {n for n, _, _ in suites()})
        with mock.patch.dict(os.environ, {"KIT_TESTS_VERBOSE": ""}):
            for name, cmd, _ in rat.suites():
                if name.startswith("tests/"):
                    self.assertNotIn("-f", cmd, "unittest -f stops a suite at its first failing test: %s" % name)


class I4CallersSayKeepGoing(unittest.TestCase):
    def test_I4_lands_call_passes_the_gate_and_the_parts_command_says_keep_going(self):
        la = _landing()
        cmd = la.suites_cmd(ROOT, "HEAD")
        self.assertIn("--since HEAD", cmd)
        self.assertIn("--keep-going", cmd)
        argv = cmd.split("run_all_tests.py", 1)[1].split()
        a = rat.argparse.Namespace(all=False, fresh=False, words=[], keep_going="--keep-going" in argv, list=False)
        self.assertEqual(rat.refusal(a, argv), "")
        kit = _load("ts1_kit", os.path.join(ROOT, "scripts", "kit.py"))
        tc = kit._memory._test_command()
        self.assertIn("run_all_tests.py --keep-going", tc)
        self.assertNotIn("--all", tc)

    def test_stress_I4_step_drops_recheck_and_the_commands_table_never_run_a_plain_or_full_suite(self):
        kit = _load("ts1_kit2", os.path.join(ROOT, "scripts", "kit.py"))
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "SUMMARY: 1 passed, 0 failed", "")
        with mock.patch.object(kit.subprocess, "run", fake_run):
            self.assertTrue(kit._step_new._suite_green("tests/test_cl85_red_on_main.py", root=ROOT))
        self.assertIn("--keep-going", seen[0])
        self.assertNotIn("--all", seen[0])
        row = next(l for l in kit.source_text().splitlines()      # P3.4: kit.py and its kitcore pieces
                   if re.match(r'\("tests", "(?:scripts/)?run_all_tests\.py', l.strip()))     # CA4: its real path
        self.assertIn("--keep-going", row)
        self.assertNotIn("[--all]", row)


class I5HookBreach(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ts1-hook-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, ".board", "memory"))
        self.state = tempfile.mkdtemp(prefix="ts1-hook-state-")
        self.addCleanup(shutil.rmtree, self.state, True)
        self.observed = []
        p1 = mock.patch.object(sig, "_observe", lambda data, summary, quote, theme, **k: self.observed.append((theme, summary)))
        p2 = mock.patch.object(sig, "_theme_checked", lambda data, theme: False)
        p3 = mock.patch.dict(os.environ, {"KIT_SIGNAL_DIR": self.state})
        for p in (p1, p2, p3):
            p.start()
            self.addCleanup(p.stop)

    def bash(self, cmd, sid="s1"):
        return sig.on_tool({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
                            "session_id": sid, "cwd": self.root})

    def test_I5_a_full_run_is_a_breach_the_first_time(self):
        said = self.bash("cd /x && python3 scripts/run_all_tests.py --all 2>&1 | tail -5")
        self.assertIn("a full run of the suites", said)
        self.assertIn("breach", said)
        self.assertEqual([t for t, _ in self.observed], ["full-suite"])
        said = self.bash("python3 -m unittest discover -s tests", sid="s2")
        self.assertIn("a full run of the suites", said)

    def test_stress_I5_what_is_and_is_not_a_full_run(self):
        full = ["python3 scripts/run_all_tests.py", "timeout 900 python3 scripts/run_all_tests.py -j 4",
                "python3 -I .kit/device.py run --kind tests -- python3 scripts/run_all_tests.py",
                "python3 scripts/run_all_tests.py --fresh --keep-going -j 2", "python3 scripts/run_all_tests.py --keep-going --all",
                "KIT_X=1 python3 -m unittest discover -s tests -v", "python3 scripts/run_all_tests.py cl85"]
        fine = ["python3 scripts/run_all_tests.py --keep-going", "python3 scripts/run_all_tests.py --keep-going cl85 rm1",
                "python3 scripts/run_all_tests.py --list", "python3 scripts/run_all_tests.py --clean --yes",
                "python3 scripts/run_all_tests.py --fresh --keep-going cl85", "grep -n run_all_tests scripts/kit.py",
                "python3 -m unittest discover -s tests -p test_ts1_no_full_suite.py", "git add scripts/run_all_tests.py",
                "python3 scripts/run_all_tests.py --keep-going --since origin/main --main none --max-seconds 600",
                "`kit_owner_signal.py`: a full run (`run_all_tests.py --all`, or `unittest discover` with no `-p`)",
                "echo python3 scripts/run_all_tests.py --all"]
        for c in full:
            self.assertTrue(sig.full_run(c), c)
        for c in fine:
            self.assertFalse(sig.full_run(c), c)
        self.assertEqual(sig._keys({"tool_name": "Bash", "tool_input": {"command": "python3 scripts/run_all_tests.py --list"}}), [],
                         "--list is a read: no suite run, no waste")


LIVE_TEXTS = ("AGENTS.md", "README.md", "CLAUDE.md", "kit/templates/AGENTS.md", "kit/templates/orchestrator.md",
              "kit/templates/ORCHESTRATOR.md", "scripts/kit.py", ".kit/kit.py",
              "kit/landing.py", "kit", ".kit", "scripts", ".claude", "install.py", "docs/DESIGN-PRINCIPLES.md",
              "docs/WHAT-NOT-TO-BREAK.md")   # docs/prompts/ are past steps' prompts as they were launched: history
RUN_RX = re.compile(r"run_all_tests\.py\b([^\n`\"')]*)")


def bad_runs(text):
    """The run_all_tests invocations in a text that run a full suite or a run without --keep-going (TS1)."""
    bad = []
    for m in RUN_RX.finditer(text):
        args = m.group(1).split("#", 1)[0]               # a shell comment after the command is no argument
        if "--all" in args.split() or re.search(r"\[--all\]", args):
            bad.append(m.group(0).strip())
        elif re.search(r"python3?\s+(?:-I\s+)?\S*$", text[max(0, m.start() - 60):m.start()].split("\n")[-1]) and not re.search(
                r"--keep-going|--list|--clean", args):
            bad.append(m.group(0).strip())
    return bad


def live_files():
    for rel in LIVE_TEXTS:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            yield rel, p
        elif os.path.isdir(p):
            for d, _, fs in os.walk(p):
                for f in fs:
                    if f.endswith((".md", ".py", ".json")) and "__pycache__" not in d and "/run/" not in d + "/" \
                            and f != "test_ts1_no_full_suite.py":
                        yield os.path.relpath(os.path.join(d, f), ROOT), os.path.join(d, f)


class I6GoalOnThisRepo(unittest.TestCase):
    def test_I6_no_live_text_tells_a_session_to_run_a_full_or_plain_suite(self):
        found = []
        for rel, p in live_files():
            with open(p, encoding="utf-8", errors="replace") as fh:
                found += ["%s: %s" % (rel, b) for b in bad_runs(fh.read())]
        self.assertEqual(found, [])
        # P2.4: the ledger half of this test went (it read the live ledger); the ledger check holds the entry

    def test_stress_I6_the_scanner_catches_each_old_spelling_and_the_runners_own_help_passes_it(self):
        # the texts printed to a session at run time, not only files: the runner's --help and the part's test command
        self.assertEqual(bad_runs(rat.__doc__), [], rat.__doc__)
        self.assertIn("--keep-going", rat.__doc__)
        kit = _load("ts1_kit3", os.path.join(ROOT, "scripts", "kit.py"))
        self.assertEqual(bad_runs(kit._memory._test_command()), [])
        for t in ("python3 scripts/run_all_tests.py --all", "   python3 scripts/run_all_tests.py          # --list: what",
                  "run `python3 scripts/run_all_tests.py` and confirm", "run_all_tests.py [--all] | --clean",
                  "-- python3 scripts/run_all_tests.py (0 failed"):
            self.assertTrue(bad_runs(t), t)
        for t in ("python3 scripts/run_all_tests.py --keep-going", "python3 scripts/run_all_tests.py --list",
                  "(scripts/run_all_tests.py writes .kit/run/tests.json)", "run_all_tests.py --keep-going [words] | --list"):
            self.assertEqual(bad_runs(t), [], t)

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "protocol.file.allow=always"]


class I7NeverOnAShallowClone(unittest.TestCase):
    """The owner, added to TS1 (via the orchestrator, 2026-12-05): a shallow clone is forbidden too; the kit refuses to
    run tests or land on one: it unshallows first or stops."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="ts1-shallow-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.origin = os.path.join(self.d, "origin")
        subprocess.run(GIT + ["init", "-q", "-b", "main", self.origin], check=True)
        for i in range(3):
            with open(os.path.join(self.origin, "f.txt"), "w") as fh:
                fh.write("%d\n" % i)
            subprocess.run(GIT + ["-C", self.origin, "add", "-A"], check=True)
            subprocess.run(GIT + ["-C", self.origin, "commit", "-qm", "c%d" % i], check=True)
        self.clone = os.path.join(self.d, "clone")
        subprocess.run(GIT + ["clone", "-q", "--depth", "1", "file://" + self.origin, self.clone], check=True)

    def shallow(self):
        return subprocess.run(["git", "-C", self.clone, "rev-parse", "--is-shallow-repository"], capture_output=True,
                              text=True).stdout.strip()

    def test_I7_a_shallow_clone_is_made_whole_before_any_test_runs(self):
        self.assertEqual(self.shallow(), "true")
        self.assertEqual(rat.unshallow(self.clone), "")
        self.assertEqual(self.shallow(), "false")
        la = _landing()
        self.assertEqual(la.unshallow(self.clone), "", "a whole clone: land goes on")

    def test_stress_I7_a_shallow_clone_that_cannot_be_made_whole_stops_tests_and_land(self):
        shutil.rmtree(self.origin)                      # origin gone: the unshallow fails
        why = rat.unshallow(self.clone)
        self.assertIn("shallow clone", why)
        self.assertEqual(self.shallow(), "true")
        # the runner, copied into the shallow clone, refuses to start a suite there
        os.makedirs(os.path.join(self.clone, "scripts"))
        os.makedirs(os.path.join(self.clone, "tests"))
        shutil.copy(RUNNER, os.path.join(self.clone, "scripts", "run_all_tests.py"))
        with open(os.path.join(self.clone, "tests", "test_x.py"), "w") as fh:
            fh.write("import unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        pass\n")
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_TESTS_VERBOSE", "PYTHONPATH")}
        r = subprocess.run([sys.executable, os.path.join(self.clone, "scripts", "run_all_tests.py"), "--keep-going", "test_x"],
                           capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("shallow clone is forbidden", r.stdout)
        self.assertNotIn("[PASS]", r.stdout)
        la = _landing()
        with mock.patch.object(la, "ROOT", self.clone), mock.patch.object(la, "steps", side_effect=AssertionError("read the board")):
            rc, txt = la.land("some-step")
        self.assertEqual(rc, 1)
        self.assertIn("NOT LANDED", txt)
        self.assertIn("shallow clone is forbidden", txt)


if __name__ == "__main__":
    unittest.main()
