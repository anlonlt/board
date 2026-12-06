"""CL85: a suite red on main becomes a step at once, and land never turns main red.

The owner, 2026-11-29: "If there's an error, why wouldn't the orchestrator automatically get a part that notices to fix it
on first notice?" Five suites were red on main that day; every part that met one called it pre-existing and moved on.

Run via: python3 -m unittest tests.test_cl85_red_on_main -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kit  # noqa: E402


def _load_landing():
    spec = importlib.util.spec_from_file_location("kit_landing_cl85", ROOT / "kit" / "landing.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


class Repo(unittest.TestCase):
    """A small repo with the real runner, two libraries and a suite on each."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="kit-cl85-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / ".gitignore").write_text(".kit/run/\n")
        for f in ("run_all_tests.py", "test_trace.py"):
            self.write("scripts/" + f, (ROOT / "scripts" / f).read_text(encoding="utf-8"))
        self.write("lib/a.py", "def a():\n    return 1\n")
        self.write("lib/b.py", "def b():\n    return 2\n")
        self.suite("a", "import a; self.assertEqual(a.a(), 1)")
        self.suite("b", "import b; self.assertEqual(b.b(), 2)")
        aux = Path(tempfile.mkdtemp(prefix="aux85-"))         # made before the run: nothing in it is a stray of the run
        self.addCleanup(shutil.rmtree, aux, True)
        self.calls = aux / "red-calls.txt"
        self.fake_kit = aux / "fake-kit.py"
        self.fake_kit.write_text("import sys\nopen(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\nprint('red on main: planned damage step x')\n"
                                 % str(self.calls))
        self.write(".kit/config.json", json.dumps({"kit": {"red": {"auto_step": True}}}) + "\n")
        self.git("init", "-q", "-b", "main")
        self.commit("main")

    def write(self, rel, text):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text), encoding="utf-8")

    def suite(self, name, line):
        self.write("tests/test_%s.py" % name, "import os, sys, time, unittest\nsys.path.insert(0, os.path.join(os.path.dirname("
                   "os.path.dirname(os.path.abspath(__file__))), 'lib'))\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        %s\n" % line)

    def git(self, *a):
        return subprocess.run(GIT + ["-C", str(self.d)] + list(a), check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def args(self, a):
        """TS1: every run says --keep-going, and names its suites (this small repo has no trunk to diff against, and a
        run that would start every suite unnamed is a full run, refused)."""
        a = list(a)
        if "--keep-going" not in a:
            a.append("--keep-going")
        return a + sorted(p.name for p in (self.d / "tests").glob("test_*.py"))

    def run_(self, *a):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "KIT_TESTS_VERBOSE", "KIT_BREAKS_COPY", "KIT_RED_NO_STEP", "KIT_RED_AUTO_STEP")}
        env["KIT_RED_KIT"] = str(self.fake_kit)
        return subprocess.run([sys.executable, str(self.d / "scripts" / "run_all_tests.py"), "-j", "1"] + self.args(a),
                              capture_output=True, text=True, env=env, timeout=240)

    def red_calls(self):
        # RM1: `red --green` (a suite seen passing on main closes its red step) is no step asked for
        return [c for c in (self.calls.read_text().splitlines() if self.calls.exists() else []) if not c.startswith("red --green")]


class RedOnMain(Repo):
    def test_P03_default_auto_step_off_prints_red_on_main_without_filing_step(self):
        self.write(".kit/config.json", json.dumps({"kit": {}}) + "\n")
        self.write("lib/b.py", "def b():\n    return 3\n")
        main = self.commit("b red on main, auto_step default off")
        self.write("lib/a.py", "def a():\n    return 0 + 1\n")
        self.commit("branch")
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("[RED ON MAIN] tests/test_b.py", r.stdout)
        self.assertEqual(self.red_calls(), [], "default kit.red.auto_step=false must create no RED post")

    def test_I2_a_suite_red_on_main_becomes_one_step_and_the_run_goes_on(self):
        self.write("lib/b.py", "def b():\n    return 3\n")            # main itself breaks b
        main = self.commit("b red on main")
        self.write("lib/a.py", "def a():\n    return 0 + 1\n")       # the branch's own change
        self.commit("branch")
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("[RED ON MAIN] tests/test_b.py", r.stdout)
        self.assertIn("[PASS] tests/test_a.py", r.stdout)
        self.assertIn("1 red on main", r.stdout)
        self.assertNotIn("stopped at the first failure", r.stdout)
        self.assertEqual(self.red_calls(), ["red tests/test_b.py --main " + main], "exactly one step asked for, for that suite")

    def test_stress_I2_red_first_then_every_other_suite_still_runs_and_an_own_break_still_fails(self):
        for n in ("c", "d", "e"):
            self.suite(n, "self.assertTrue(True)")
        self.write("lib/b.py", "def b():\n    return 3\n")
        main = self.commit("b red on main")
        # the red suite runs first (failed last time is not known: alphabetical makes a, b, ...); an own break in e
        self.suite("e", "self.assertEqual(1, 2, 'OWN')")
        self.commit("branch breaks e")
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("[RED ON MAIN] tests/test_b.py", r.stdout)
        self.assertIn("[FAIL] tests/test_e.py", r.stdout)
        for n in ("a", "c", "d"):
            self.assertIn("[PASS] tests/test_%s.py" % n, r.stdout)
        self.assertEqual(self.red_calls(), ["red tests/test_b.py --main " + main], "e is the branch's: no step for it")

    def test_I4_a_suite_red_only_on_the_branch_fails_the_run_makes_no_step_and_the_rest_still_runs(self):
        main = self.git("rev-parse", "HEAD")
        self.write("lib/b.py", "def b():\n    return 5\n")
        self.suite("z", "self.assertTrue(True)")
        self.commit("branch breaks b")
        r = self.run_("--main", main)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("[FAIL] tests/test_b.py", r.stdout)
        self.assertNotIn("RED ON MAIN", r.stdout)
        self.assertIn("[PASS] tests/test_z.py", r.stdout, "TS1: a failure never stops the others")
        self.assertNotIn("stopped at the first failure", r.stdout)
        self.assertEqual(self.red_calls(), [])

    def test_stress_I4_a_failing_suite_main_does_not_have_is_the_branchs(self):
        main = self.git("rev-parse", "HEAD")
        self.suite("new", "self.assertEqual(1, 2)")
        self.commit("branch adds a red suite")
        r = self.run_("--main", main, "--keep-going")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("[FAIL] tests/test_new.py", r.stdout)
        self.assertNotIn("RED ON MAIN", r.stdout)
        self.assertEqual(self.red_calls(), [])

    def test_stress_I2_no_main_rerun_in_a_breaks_copy(self):
        self.write("lib/b.py", "def b():\n    return 3\n")
        main = self.commit("b red on main")
        env = dict(os.environ, KIT_BREAKS_COPY="1", KIT_RED_KIT=str(self.fake_kit))
        env.pop("KIT_TESTS_VERBOSE", None)
        r = subprocess.run([sys.executable, str(self.d / "scripts" / "run_all_tests.py"), "-j", "1"] + self.args(["--main", main]),
                           capture_output=True, text=True, env=env, timeout=240)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("RED ON MAIN", r.stdout)
        self.assertEqual(self.red_calls(), [], "a fault planted by done's breaks is never a step")


class OneStep(unittest.TestCase):
    """kit.py red: one open step per red suite, never a second."""

    def setUp(self):
        self.posts = {"_train-green-main": {"kind": "train", "train": "green-main", "goal": "g", "status": "open"}}

        def write(cmd, coll, pid, data, env=None):
            if cmd == "set":
                self.posts[pid] = dict(data)
            else:
                self.posts.setdefault(pid, {}).update(data)
            return True
        self.p = [mock.patch.object(kit, "_all_posts", side_effect=lambda *a, **k: self.posts),
                  mock.patch.object(kit, "_board_write", side_effect=write),
                  mock.patch.object(kit, "_write_step_prompt", return_value=("docs/prompts/x.md", True)),
                  mock.patch.object(kit, "_git_run", return_value=subprocess.CompletedProcess([], 0, "", ""))]
        for x in self.p:
            x.start()
        self.addCleanup(lambda: [x.stop() for x in self.p])

    def steps(self):
        return {k: v for k, v in self.posts.items() if not k.startswith("_")}

    def test_I3_a_second_sighting_adds_no_second_step(self):
        r1 = kit.red_step("tests/test_b.py", "abc1234def")
        self.assertNotIn("error", r1)
        self.assertFalse(r1["adopted"])
        p = self.posts[r1["post"]]
        self.assertEqual((p["status"], p["train"], p["red_on_main"]), ("planned", "green-main", "tests/test_b.py"))
        self.assertIn("red on main", p["damage"])
        self.assertEqual(p.get("kind"), "bug")
        r2 = kit.red_step("tests/test_b.py", "fff0000")
        self.assertTrue(r2["adopted"])
        self.assertEqual(r2["post"], r1["post"])
        self.assertEqual(len(self.steps()), 1)

    def test_stress_I3_a_closed_one_or_a_lookalike_suite_does_not_count(self):
        r1 = kit.red_step("tests/test_b.py")
        r_bb = kit.red_step("tests/test_bb.py")
        self.assertNotEqual(r1["post"], r_bb["post"], "a suite whose name only starts the same is another suite")
        self.posts[r1["post"]]["status"] = "complete"
        r3 = kit.red_step("tests/test_b.py")
        self.assertFalse(r3["adopted"], "the old one is done: red again is a new step")
        self.assertNotEqual(r3["post"], r1["post"])
        self.assertNotEqual(self.posts[r3["post"]]["part"].lower(), self.posts[r1["post"]]["part"].lower())
        self.posts[r3["post"]]["status"] = "dropped"
        self.assertFalse(kit.red_step("tests/test_b.py")["adopted"])
        self.assertEqual(sorted(s for _, s, _ in kit.red_steps(self.posts)), ["tests/test_b.py", "tests/test_bb.py"])

    def test_I5_the_orchestrators_resume_lists_red_on_main_first(self):
        self.posts["cl1-x"] = {"title": "Other work", "part": "CL1", "train": "green-main", "status": "in progress", "created_at": "2026-11-01T00:00:00Z"}
        r = kit.red_step("tests/test_b.py")
        with mock.patch.object(kit, "_load_board_docs", return_value=(self.posts, {})):
            text = kit.resume(None, alive=set(), now=None)
        self.assertIn("## Red on main", text)
        head = text.index("## Red on main")
        self.assertIn(r["post"], text[head:head + 400])
        self.assertLess(head, text.index("CL1"), "above every train")

    def test_stress_I5_a_closed_red_step_is_not_listed(self):
        r = kit.red_step("tests/test_b.py")
        self.posts[r["post"]]["status"] = "complete"
        self.assertEqual(kit.red_main_lines(self.posts), [])
        self.posts["old"] = {"title": "Red on main: tests/test_q.py", "status": "planned", "train": "t"}   # an older post, by its title
        self.assertIn("tests/test_q.py", "\n".join(kit.red_main_lines(self.posts)))


class Land(Repo):
    """landing.suites_gate: the merged tree (here: the branch checked out) against the trunk's commit."""

    def setUp(self):
        super().setUp()
        self.la = _load_landing()
        self.la.ROOT = str(self.d)               # no board here: a red-on-main sighting records nothing
        self.base = self.git("rev-parse", "HEAD")

    def gate(self, s=None):
        os.environ.pop("KIT_RED_KIT", None)
        with mock.patch.dict(os.environ, {"KIT_TESTS_VERBOSE": "", "KIT_BREAKS_COPY": ""}):
            return self.la.suites_gate(str(self.d), self.base, s or {}, "p")

    def test_I1_a_landing_that_breaks_another_suite_is_refused(self):
        self.write("lib/b.py", "def b():\n    return 7\n")      # its own check (suite a) still passes
        self.commit("step breaks b")
        refused, _ = self.gate()
        self.assertIn("tests/test_b.py", refused)
        self.assertIn("green on the trunk", refused)

    def test_stress_I1_a_suite_already_red_on_the_trunk_does_not_hold_the_landing(self):
        self.write("lib/b.py", "def b():\n    return 3\n")
        self.base = self.commit("trunk: b red")
        # TS1: a suite with no record here runs only when it names a changed file: the step touches b (still red) and a
        self.write("lib/b.py", "def b():\n    return 1 + 2\n")
        self.write("lib/a.py", "def a():\n    return 2 - 1\n")
        self.commit("step changes a and b")
        refused, notes = self.gate()
        self.assertEqual(refused, "")
        self.assertIn("tests/test_b.py", " ".join(notes))
        # and a break hidden behind a non-test file is still caught
        self.write("lib/a.py", "def a():\n    return 9\n")
        self.commit("step breaks a too")
        refused, _ = self.gate()
        self.assertIn("tests/test_a.py", refused)
        self.assertNotIn("tests/test_b.py", refused)

    def test_I6_a_redirected_step_lands_no_new_suite(self):
        self.suite("extra", "self.assertTrue(1)")
        self.commit("adds a suite")
        refused, _ = self.gate({"review": "redirect"})
        self.assertIn("redirect", refused)
        self.assertIn("tests/test_extra.py", refused)
        self.assertEqual(self.gate({"review": "continue"})[0], "")

    def test_stress_I6_a_redirected_step_without_a_new_suite_is_not_refused_for_it(self):
        self.write("lib/a.py", "def a():\n    return 1 * 1\n")
        self.commit("only code")
        self.assertEqual(self.gate({"review": "redirect"})[0], "")

    def test_I6_a_suite_over_the_limit_alone_is_refused(self):
        self.suite("slow", "time.sleep(6)")
        self.commit("a slow suite")
        (self.d / ".kit").mkdir(exist_ok=True)
        (self.d / ".kit" / "config.json").write_text(json.dumps({"kit": {"suite_max_s": 2}}))
        refused, _ = self.gate()
        self.assertIn("over 2 s alone", refused)
        self.assertIn("tests/test_slow.py", refused)

    def test_I6_a_new_suite_that_only_repeats_tests_is_flagged(self):
        self.write("tests/test_copy.py", (self.d / "tests" / "test_a.py").read_text())
        self.commit("a copied suite")
        refused, notes = self.gate()
        self.assertEqual(refused, "")
        self.assertIn("tests/test_copy.py", " ".join(notes))
        self.assertIn("tests/test_a.py", " ".join(notes))

    def test_stress_I6_a_new_suite_with_one_new_test_is_not_flagged(self):
        self.write("tests/test_mix.py", (self.d / "tests" / "test_a.py").read_text()
                   + "\n    def test_more(self):\n        self.assertEqual(2, 2)\n")
        self.commit("a suite with something new")
        refused, notes = self.gate()
        self.assertEqual(refused, "")
        self.assertNotIn("test_mix", " ".join(notes))


if __name__ == "__main__":
    unittest.main()
