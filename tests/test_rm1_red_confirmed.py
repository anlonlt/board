"""RM1: a red on main is confirmed on a clean main before it becomes a step, and closes itself when main is green.

The owner's task, 2026-12-04: "run_all_tests MainCheck reruns a failing suite once, in the part's env, beside other
suites: a slow suite (cl16, ~85 s) flakes and files a red step. Confirm twice, alone, on a clean origin/main worktree
before record_red. An open red step whose suite passes on main closes itself (at resume or the next main check). step
drop's recheck says it is running the suite (up to 1800 s) instead of looking hung." That day tests/test_cl16_board_in_git.py
filed four red steps; two were dropped by hand as green again within hours.

Break (revert): MainCheck runs the suite once, beside the others, in the run's env; nothing closes a red step; step drop
says nothing first. test_I1, test_I2, test_I3, test_I5 and test_I6 then fail.

P3.1a (2026-12-08): the run files no red step and asks the board to close none (record_red, close_red are gone); a
red confirmed on main is named and stops `land`. The confirmation on a clean main and the notes on main's commit stay.

Run via: python3 -m unittest tests.test_rm1_red_confirmed -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import kit  # noqa: E402
import run_all_tests as rat  # noqa: E402
from test_cl85_red_on_main import Repo  # noqa: E402  (the small repo with the real runner and a fake kit.py)


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I8_a_real_suite_is_rechecked_on_the_real_origin_main_and_found_green": ("git_ref:trunk",),
    "test_stress_I8_a_hostile_part_env_does_not_turn_a_real_green_suite_red_on_main": ("git_ref:trunk",),
}


def counted(log, fail_until, extra=""):
    """A suite line that appends one line to `log` per run and fails while it has run fewer than `fail_until` times."""
    return ("p = %r; open(p, 'a').write('run\\n'); %s; self.assertGreater(len(open(p).read().splitlines()), %d)"
            % (str(log), extra or "pass", fail_until))


class Confirmed(Repo):
    def setUp(self):
        super().setUp()
        self.aux = Path(tempfile.mkdtemp(prefix="aux-rm1-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.aux, True))

    def all_calls(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def steps(self):
        return [c for c in self.all_calls() if not c.startswith("red --green")]

    def greens(self):
        return [c for c in self.all_calls() if c.startswith("red --green")]

    def main_with_b(self, line):
        self.suite("b", line)
        return self.commit("main: b as main has it")

    def branch_breaks_b(self, more=()):
        self.suite("b", "self.assertEqual(1, 2, 'the branch breaks b')")
        for n, line in more:
            self.suite(n, line)
        self.commit("branch")

    # I1: a flake on main (fails once, passes the second time) files no step; the branch's failure still fails the run
    def test_I1_a_flake_on_main_files_no_red_step(self):
        log = self.aux / "main-runs.txt"
        main = self.main_with_b(counted(log, 1))
        self.branch_breaks_b()
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("[FAIL] tests/test_b.py", r.stdout)
        self.assertNotIn("RED ON MAIN", r.stdout)
        self.assertEqual(self.steps(), [], "a flake on main is no red step")
        self.assertEqual(len(log.read_text().splitlines()), 2, "rerun a second time on main after the first failure there")

    def test_stress_I1_a_flake_among_parallel_suites_files_nothing_and_runs_main_twice_only(self):
        log = self.aux / "main-runs.txt"
        main = self.main_with_b(counted(log, 1))
        self.branch_breaks_b([("c", "time.sleep(1)"), ("d", "self.assertTrue(True)")])
        r = self.run_("--main", main, "-j", "3", "--keep-going")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.steps(), [])
        self.assertEqual(len(log.read_text().splitlines()), 2)
        # D31: c ran beside b and finishes; d was queued when b failed: not started, said by the run's [STOP] line
        self.assertIn("[PASS] tests/test_c.py", r.stdout)
        self.assertNotIn("[PASS] tests/test_d.py", r.stdout)
        self.assertTrue(any(ln.split()[:2] == ["[STOP]", "tests/test_b.py"] for ln in r.stdout.splitlines()), r.stdout)

    # I2: the recheck on main starts only once no other suite runs
    def _slow(self, flag):
        return "import pathlib; f = pathlib.Path(%r); f.write_text('x'); time.sleep(4); f.unlink()" % str(flag)

    def _seen(self, flags, out):
        return ("import pathlib; open(%r, 'a').write(' '.join(sorted(p.name for p in pathlib.Path(%r).glob('*.on'))) + '|\\n'); "
                "self.assertEqual(1, 2)" % (str(out), str(flags)))

    def test_I2_the_main_recheck_waits_until_no_other_suite_runs(self):
        flags, seen = self.aux / "flags", self.aux / "seen.txt"
        flags.mkdir()
        self.suite("c", self._slow(flags / "c.on"))
        main = self.main_with_b(self._seen(flags, seen))
        self.branch_breaks_b()
        r = self.run_("--main", main, "-j", "3", "--keep-going")   # a, b and c start together
        self.assertIn("[WAIT] tests/test_b.py", r.stdout, "b failed while c ran: its recheck waits")
        lines = seen.read_text().splitlines()
        self.assertEqual(lines, ["|", "|"], "both reruns on main saw no other suite running: %r" % lines)
        self.assertIn("[RED ON MAIN] tests/test_b.py", r.stdout)
        self.assertIn("[PASS] tests/test_c.py", r.stdout)

    def test_stress_I2_three_slow_suites_at_once_and_none_runs_beside_the_recheck(self):
        flags, seen = self.aux / "flags", self.aux / "seen.txt"
        flags.mkdir()
        for n in ("c", "d", "e"):
            self.suite(n, self._slow(flags / ("%s.on" % n)))
        main = self.main_with_b(self._seen(flags, seen))
        self.branch_breaks_b([("f", "self.assertTrue(True)"), ("g", "self.assertTrue(True)")])
        r = self.run_("--main", main, "-j", "4", "--keep-going")
        self.assertEqual(seen.read_text().splitlines(), ["|", "|"], r.stdout)
        # D31: the suites running beside b finish; those queued when it failed are not started (the run stops there)
        started = [n for n in ("c", "d", "e", "f", "g") if "[PASS] tests/test_%s.py" % n in r.stdout]
        self.assertTrue(started and started == ["c", "d", "e", "f", "g"][:len(started)], r.stdout)
        self.assertLess(len(started), 5, r.stdout)
        self.assertTrue(any(ln.split()[:2] == ["[STOP]", "tests/test_b.py"] for ln in r.stdout.splitlines()), r.stdout)
        self.assertEqual(self.steps(), [], "P3.1a: no red step is filed")

    # I3: the recheck runs in a clean worktree of main, without the part's session variables
    def _env_probe(self, out):
        return ("import json, pathlib; json.dump({'env': sorted(k for k in os.environ if k.startswith('KIT_') or k == 'PYTHONPATH'), "
                "'cwd': os.getcwd(), 'dirty': pathlib.Path('lib/dirty.txt').exists(), 'guard': os.environ.get('KIT_TEST_GUARD', '')}, open(%r, 'w')); "
                "self.assertEqual(1, 2)" % str(out))

    def test_I3_the_main_recheck_sees_none_of_the_parts_session(self):
        out = self.aux / "env.json"
        main = self.main_with_b(self._env_probe(out))
        self.branch_breaks_b()
        self.write("lib/dirty.txt", "the part's own uncommitted file\n")
        env = {"KIT_BOARD_URL": "http://127.0.0.1:8765", "KIT_ROLE": "part", "KIT_PART_STRAY": "1",
               "PYTHONPATH": str(self.aux)}
        r = self._run_env(env, "--main", main)
        d = json.loads(out.read_text())
        # orch15: main's own runner reruns it there, and sets its own run's guards (log, run dir, its test guard)
        own = set(rat.MAIN_KEEP) | {"KIT_RUN_DIR", "KIT_TESTS_LOG", "KIT_TEST_GUARD", "KIT_PLATFORM", "KIT_ARTIFACT_DIR"}  # D32: same start
        self.assertEqual([k for k in d["env"] if k not in own], [], "only the runs' own guards: %r" % d)
        self.assertIn("KIT_TEST", d["env"])
        self.assertFalse(d["dirty"], "main's clean worktree, not the part's checkout")
        self.assertNotEqual(os.path.realpath(d["cwd"]), os.path.realpath(str(self.d)))
        self.assertIn("[RED ON MAIN]", r.stdout)

    def test_stress_I3_lookalike_guard_names_and_a_token_are_still_dropped(self):
        env = {"KIT_TEST_EXTRA": "1", "KIT_BOARD_TOKEN": "t", "KIT_TESTS_VERBOSE": "", "KIT_TEST_GUARD": "/elsewhere/guard.py",
               "KIT_BINX": "1", "PYTHONPATH": "/x", "HOME": "/h", "PATH": "/usr/bin"}
        tree = str(self.aux)
        e = rat.main_env(dict(env, KIT_TEST="1", KIT_BIN_DIR="/b", KIT_JOBS_DIR="/j", KIT_NO_FUNNEL="1"), tree)
        self.assertEqual(sorted(k for k in e if k.startswith("KIT_")), ["KIT_BIN_DIR", "KIT_JOBS_DIR", "KIT_NO_FUNNEL", "KIT_TEST"])
        self.assertNotIn("PYTHONPATH", e)
        self.assertEqual((e["HOME"], e["PATH"]), ("/h", "/usr/bin"), "the rest of the environment is kept")
        (self.aux / "kit").mkdir()
        (self.aux / "kit" / "test_guard.py").write_text("")
        self.assertEqual(rat.main_env({"KIT_TEST_GUARD": "/elsewhere"}, tree)["KIT_TEST_GUARD"], str(self.aux / "kit" / "test_guard.py"),
                         "main's own guard, never the part's")

    def _run_env(self, extra, *a):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "KIT_TESTS_VERBOSE", "KIT_BREAKS_COPY", "KIT_RED_NO_STEP")}
        env.update(extra, KIT_RED_KIT=str(self.fake_kit))
        return subprocess.run([sys.executable, str(self.d / "scripts" / "run_all_tests.py"), "-j", "1"] + self.args(a),
                              capture_output=True, text=True, env=env, timeout=240)

    # I4: really red on main (both times) is named, files no step (P3.1a), and the run goes on
    def test_I4_red_twice_on_main_is_named_and_files_no_step(self):
        log = self.aux / "main-runs.txt"
        main = self.main_with_b(counted(log, 99))
        self.branch_breaks_b()
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("rerun alone there 2 times", r.stdout)
        self.assertIn("[RED ON MAIN] tests/test_b.py", r.stdout)
        self.assertEqual(self.steps(), [])
        self.assertEqual(len(log.read_text().splitlines()), 2)

    def test_stress_I4_a_red_on_main_is_noted_failed_on_mains_commit(self):
        main = self.main_with_b("self.assertEqual(1, 2)")
        self.git("notes", "--ref", rat.NOTES_REF, "add", "-m", json.dumps({"passed": {"tests/test_b.py": 1}}), main)
        self.branch_breaks_b()
        self.run_("--main", main)
        n = json.loads(self.git("notes", "--ref", rat.NOTES_REF, "show", main))
        self.assertNotIn("tests/test_b.py", n["passed"], "an older pass on the same commit no longer closes its step")
        self.assertIn("tests/test_b.py", n["failed"])

    # I5 (run side): a run on main's own commit notes what passed there, and asks the board for nothing (P3.1a)
    def test_I5_a_run_on_mains_own_commit_notes_what_passed_and_closes_nothing(self):
        main = self.git("rev-parse", "HEAD")
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.all_calls(), [], "no `red` call: close_red is gone")
        n = json.loads(self.git("notes", "--ref", rat.NOTES_REF, "show", main))
        self.assertIn("tests/test_b.py", n["passed"])


class ClosesItself(unittest.TestCase):
    """I5 (board side): an open red step whose suite has passed on main's commit closes itself at resume."""

    def setUp(self):
        self.writes, self.saved = [], kit._steps._board_write
        kit._steps._board_write = lambda *a, **k: self.writes.append(a) or True
        self.addCleanup(lambda: setattr(kit._steps, "_board_write", self.saved))
        self.posts = {
            "red-b": {"title": "Red on main: tests/test_b.py", "red_on_main": "tests/test_b.py", "status": "in progress",
                      "created_at": "2026-12-04T08:00:00Z"},
            "red-c": {"title": "Red on main: tests/test_c.py", "red_on_main": "tests/test_c.py", "status": "planned",
                      "created_at": "2026-12-04T09:00:00Z"}}

    def repo(self, passed, on_main=True):
        d = tempfile.mkdtemp(prefix="kit-rm1-")
        self.addCleanup(lambda: __import__("shutil").rmtree(d, True))
        g = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", d]
        subprocess.run(g[:5] + ["init", "-q", d], check=True)
        subprocess.run(g + ["commit", "-q", "--allow-empty", "-m", "main"], check=True)
        sha = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if on_main:
            subprocess.run(g + ["update-ref", "refs/remotes/origin/main", sha], check=True)
        else:
            subprocess.run(g + ["commit", "-q", "--allow-empty", "-m", "newer main"], check=True)
            subprocess.run(g + ["update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
        subprocess.run(g + ["notes", "--ref", kit._step_new.RED_NOTES_REF, "add", "-m", json.dumps({"passed": {s: 1 for s in passed}}), sha], check=True)
        return d

    def test_I5_resume_closes_the_red_step_whose_suite_passed_on_main(self):
        d = self.repo(["tests/test_b.py", "tests/test_a.py"])
        saved = kit.ROOT
        kit.ROOT = d
        self.addCleanup(lambda: setattr(kit, "ROOT", saved))
        lines = kit._step_new.red_main_lines(self.posts)
        self.assertTrue(any("closed by itself" in x and "red-b" in x for x in lines), lines)
        self.assertTrue(self.posts["red-b"].get("removed"))
        self.assertEqual([w[2] for w in self.writes], ["red-b"])
        self.assertTrue(any("`red-c`" in x for x in lines), "still red: listed, kept open")
        again = kit._step_new.red_main_lines(self.posts)
        self.assertFalse(any("closed by itself" in x for x in again), "a second resume closes nothing new")
        self.assertEqual(len(self.writes), 1)

    def test_stress_I5_a_pass_noted_on_an_older_commit_or_a_lookalike_suite_closes_nothing(self):
        d = self.repo(["tests/test_b.py"], on_main=False)    # noted on a commit that is no longer origin/main
        self.assertEqual(kit._step_new.red_close_green(self.posts, root=d), [])
        d2 = self.repo(["tests/test_bb.py", "test_b.py"])
        self.assertEqual(kit._step_new.red_close_green(self.posts, root=d2), [])
        self.assertEqual(self.writes, [])
        self.assertEqual(kit._step_new.red_close_green(self.posts, ["tests/test_c.py"], "abc1234def"), [("red-c", "tests/test_c.py")])
        self.assertIn("abc1234de", self.writes[0][3]["result"])


class DropSaysWhatItRuns(unittest.TestCase):
    """I6: step drop's recheck says which suite it runs, where, and how long it may take, before it runs it."""

    def setUp(self):
        self.said, self.order = [], []
        self.saved = (kit._steps._all_posts, kit._steps._board_write, kit._step_new._suite_green)
        self.post = {"status": "in progress", "session_id": "s1", "red_on_main": "tests/test_cl16_board_in_git.py"}
        kit._steps._all_posts = lambda db_path=None: {"r1": self.post}
        kit._steps._board_write = lambda *a, **k: True
        kit._step_new._suite_green = lambda suite, root=None: self.order.append(("ran", list(self.said))) or False
        self.addCleanup(lambda: setattr(kit._steps, "_all_posts", self.saved[0]) or setattr(kit._steps, "_board_write", self.saved[1])
                        or setattr(kit._step_new, "_suite_green", self.saved[2]))

    def test_I6_step_drop_says_it_is_running_the_suite_first(self):
        r = kit._step_new.step_drop("r1", say=self.said.append)
        self.assertFalse(r["ok"])
        self.assertEqual(len(self.said), 1, self.said)
        self.assertIn("tests/test_cl16_board_in_git.py", self.said[0])
        self.assertIn("1800 s", self.said[0])
        self.assertEqual(self.order, [("ran", self.said)], "said before the suite ran, not after")

    def test_stress_I6_a_plain_step_or_a_closed_red_step_says_nothing(self):
        self.post.update(status="dropped")
        kit._step_new.step_drop("r1", say=self.said.append)
        self.post.clear(); self.post.update(status="planned")
        kit._step_new.step_drop("r1", say=self.said.append)
        self.assertEqual((self.said, self.order), ([], []))

    def test_stress_I6_the_cli_prints_it_on_stderr(self):
        e = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import kit; kit._steps._all_posts = lambda db_path=None: "
                            "{'r1': {'status': 'in progress', 'red_on_main': 'tests/test_x.py'}}; kit._step_new._suite_green = lambda s, root=None: False; "
                            "kit._step_new.step_drop('r1')" % str(ROOT / "scripts")], capture_output=True, text=True, timeout=60)
        self.assertIn("rechecking tests/test_x.py", e.stderr)
        self.assertIn("not hung", e.stderr)


class OnTheRealRepo(unittest.TestCase):
    """I8 [goal]: this repo's real origin/main and the live board copy."""

    def test_I8_a_real_suite_is_rechecked_on_the_real_origin_main_and_found_green(self):
        sha = rat.main_ref(str(ROOT))
        if not sha:
            self.skipTest("no origin/main here")
        work = tempfile.mkdtemp(prefix="kit-tests-rm1-")
        self.addCleanup(lambda: __import__("shutil").rmtree(work, True))
        env = dict(os.environ, KIT_TEST="1", KIT_ROLE="part", KIT_PART_STRAY="1")
        check = rat.MainCheck(sha, env, work, root=str(ROOT))
        self.addCleanup(check.close)
        name = "tests/test_red_step_drop.py"
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", os.path.basename(name), "-f"]
        if not os.path.exists(os.path.join(check._tree(), name)):
            self.skipTest("origin/main has no %s" % name)
        self.assertIs(check.red(name, cmd), False)
        self.assertEqual(check.runs, [(name, False)], "passed the first time: no second run")
        self.assertEqual(check.green, [name])

    def test_stress_I8_a_hostile_part_env_does_not_turn_a_real_green_suite_red_on_main(self):
        """The part's variables that would break the suite (a bogus PYTHONPATH shadowing the stdlib, a board URL, a
        role) never reach the rerun on the real origin/main; a suite main lacks is the branch's, never run there."""
        sha = rat.main_ref(str(ROOT))
        if not sha:
            self.skipTest("no origin/main here")
        work = tempfile.mkdtemp(prefix="kit-tests-rm1-")
        self.addCleanup(lambda: __import__("shutil").rmtree(work, True))
        bogus = os.path.join(work, "shadow")
        os.makedirs(bogus)
        with open(os.path.join(bogus, "unittest.py"), "w") as fh:
            fh.write("raise SystemExit(3)\n")
        env = dict(os.environ, KIT_TEST="1", PYTHONPATH=bogus, KIT_BOARD_URL="http://127.0.0.1:1", KIT_ROLE="clerk")
        check = rat.MainCheck(sha, env, work, root=str(ROOT))
        self.addCleanup(check.close)
        name = "tests/test_red_step_drop.py"
        if not os.path.exists(os.path.join(check._tree(), name)):
            self.skipTest("origin/main has no %s" % name)
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", os.path.basename(name), "-f"]
        self.assertIs(check.red(name, cmd), False)
        self.assertIs(check.red("tests/test_rm1_not_on_main_xyz.py", cmd), False)
        self.assertEqual(check.runs, [(name, False)])

    def test_I8_the_live_boards_open_red_steps_are_checked_against_mains_record(self):
        posts = kit._steps._all_posts(None)
        rows = kit._step_new.red_steps(posts)
        sha, passed = kit._step_new._main_green(str(ROOT))
        writes, saved = [], kit._steps._board_write
        kit._steps._board_write = lambda *a, **k: writes.append(a) or True
        self.addCleanup(lambda: setattr(kit._steps, "_board_write", saved))
        closed = kit._step_new.red_close_green(posts, root=str(ROOT))
        self.assertEqual(sorted(c[0] for c in closed), sorted(pid for pid, suite, _ in rows if suite in passed))
        self.assertEqual(len(writes), len(closed), "no write to the board in a test but the stubbed one")


if __name__ == "__main__":
    unittest.main()
