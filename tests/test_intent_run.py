"""CL80: an intent case counts only when a test NAMED for it runs in the post's own check, and a stress test fails
under its breaks. The owner, 2026-11-27 (on CL76's post): "Every part needs to extrapolate, needs to stress test the shit
out of things, needs to get the idea of what I'm saying."

Review CR-cl76-posthoc: CL76's gate matched case ids in the lines a step added to test files, so a file holding only the
comment `# I1 stress I1` passed, `done` never read the post's check, and CL76's own good case (TOPIC_TEST) had `pass`
bodies and called an undefined overlap(). These tests run real checks in throwaway repos, through the same prove_check
and intent_coverage that `done` calls, and replay R6 with real asserting tests. Each test is named for its case of the
CL80 intent (I1..I5) and each case has stress variants written from his intent, not from the mechanism."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import kit  # noqa: E402

UNIT = "python3 -m unittest discover -v -p 'test_*.py'"
CALC_TRUNK = "def add(a, b):\n    return a + b\n"
CALC_STEP = CALC_TRUNK + "\n\ndef mul(a, b):\n    return a * b\n"
# a real test file: each test asserts on the code, named for its case; the stress ones are the out-of-pattern inputs
REAL_TESTS = '''import unittest
import calc


class Mul(unittest.TestCase):
    def test_I1_mul_of_two_numbers(self):
        self.assertEqual(calc.mul(2, 3), 6)

    def test_stress_I1_mul_by_zero_and_negatives(self):
        self.assertEqual(calc.mul(7, 0), 0)
        self.assertEqual(calc.mul(-2, 3), -6)

    def test_I2_add_still_adds(self):
        self.assertEqual(calc.add(2, 2), 4)

    def test_stress_I2_mul_is_not_add(self):
        self.assertNotEqual(calc.mul(2, 3), calc.add(2, 3))
'''
INTENT = ('goal: "mul works"\n- I1: mul multiplies\n- I2: add is untouched\n- I3 [outside]: a hand-only look | manual: open '
          'the page and see 6\nreal: none: a demo\n')


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True)


def post(intent=INTENT, check=UNIT, breaks="revert", **kw):
    it = kit.parse_intent(intent)
    it["at"] = "2000-01-01T00:00:00Z"
    return dict({"_id": "demo", "intent": it, "check": check, "breaks": breaks}, **kw)


class Repo(unittest.TestCase):
    """A trunk with add(); the step's branch adds mul() and the tests it is given."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cl80-")
        self.env = os.environ.pop("KIT_BREAKS_COPY", None)    # this suite runs inside done's own breaks copy too
        self.write("calc.py", CALC_TRUNK)
        self.write(".gitignore", "__pycache__/\n")
        git(self.d, "init", "-q", "-b", "main")
        git(self.d, "add", "-A")
        git(self.d, "commit", "-qm", "trunk")
        git(self.d, "checkout", "-qb", "step")
        self.write("calc.py", CALC_STEP)

    def tearDown(self):
        if self.env is not None:
            os.environ["KIT_BREAKS_COPY"] = self.env
        shutil.rmtree(self.d, ignore_errors=True)
        subprocess.run(["git", "-C", ROOT, "worktree", "prune"], capture_output=True)

    def write(self, rel, text):
        path = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def judge(self, p, tests=None, commit=True):
        """(prove_check errors, intent_coverage errors) of the step, as `done` computes them."""
        if tests is not None:
            self.write("test_calc.py", tests)
        if commit:
            git(self.d, "add", "-A")
            git(self.d, "commit", "-qm", "step")
        runs = {}
        e, _ = kit.prove_check(p, root=self.d, timeout=120, runs=runs)
        return e, kit.intent_coverage(p, runs, root=self.d), runs


class I1(Repo):
    """I1: a case counts only when a test named for it ran in the post's check and passed; ids elsewhere never count."""

    def test_I1_named_tests_that_ran_and_passed_count(self):
        e, cov, runs = self.judge(post(), REAL_TESTS)
        self.assertEqual((e, cov), ([], []))
        res = kit.test_results(runs["before"])
        self.assertEqual(sorted(r["status"] for r in res.values()), ["pass"] * 4)

    def test_stress_I1_a_comment_only_file_is_refused(self):
        """the review's own example: `# I1 stress I1` in a test file, no test at all."""
        e, cov, _ = self.judge(post(), "# I1 stress I1\n# I2 stress I2\n")
        self.assertTrue(cov and "names no test" in cov[0], cov)                # nothing ran, so nothing is proved
        # and done refuses the check itself too: on Python 3.12+ unittest exits 5 when no test ran, so the refusal
        # comes before breaks ("NO TESTS RAN"); on older ones the empty run passes and still passes after breaks (CL83)
        self.assertTrue(any("still passes after breaks" in x or ("fails before breaks" in x and "NO TESTS RAN" in x)
                            for x in e), e)

    def test_stress_I1_ids_inside_a_data_literal_are_refused(self):
        """ids in a list a real test reads, in a docstring and in a comment: the test that ran is named for none of them."""
        tests = ('import unittest\nimport calc\nCASES = ["I1", "stress I1", "I2", "stress_I2"]\n\n\n'
                 'class T(unittest.TestCase):\n    def test_cases_listed(self):\n        """I1 stress I1 I2 stress I2"""\n'
                 '        self.assertEqual(len(CASES), 4)  # I1 stress_I1\n        self.assertEqual(calc.mul(2, 3), 6)\n')
        e, cov, _ = self.judge(post(), tests)
        self.assertEqual(e, [])
        self.assertEqual(sorted(x.split()[1] for x in cov), ["I1", "I1", "I2", "I2"], cov)

    def test_stress_I1_a_named_test_the_check_does_not_run_is_refused(self):
        """the tests exist in the repo, but the post's check runs another file: not proved."""
        self.write("other_test_unused.py", "")
        e, cov, _ = self.judge(post(check="python3 -m unittest -v calc"), REAL_TESTS)
        self.assertTrue(cov and "names no test" in cov[0], cov)

    def test_stress_I1_I10_and_I1x_are_not_I1(self):
        out = ("test_I10_other (t.T.test_I10_other) ... ok\ntest_I1x (t.T.test_I1x) ... ok\n"
               "test_stress_I10 (t.T.test_stress_I10) ... ok\n")
        cov = kit.intent_coverage(post(), {"before": out, "after": ""}, root=self.d)
        self.assertTrue(any("no test named I1 ran" in x for x in cov), cov)
        self.assertTrue(any("no stress test named stress_I1 ran" in x for x in cov), cov)

    def test_stress_I1_a_stress_test_alone_is_not_the_plain_case(self):
        """R6 missed the plain case: the stress variant does not stand in for the test of the case itself."""
        out = "test_stress_I1_x (t.T.test_stress_I1_x) ... ok\ntest_I2_a (t.T.test_I2_a) ... ok\ntest_stress_I2_b (t.T.test_stress_I2_b) ... ok\n"
        cov = kit.intent_coverage(post(), {"before": out, "after": ""}, root=self.d)
        self.assertEqual(len(cov), 1, cov)
        self.assertIn("I1 (mul multiplies): no test named I1 ran", cov[0])

    def test_I1_pytest_and_tap_outputs_are_read(self):
        out = ("tests/test_a.py::Mul::test_I1_x PASSED  [ 25%]\ntests/test_a.py::test_stress_I1_y[0] FAILED  [50%]\n"
               "ok 1 - I2 add still adds\nnot ok 2 - stress_I2 mul is not add\nok 3 - stress I2 zero # SKIP later\n")
        res = {r["name"]: r["status"] for r in kit.test_results(out).values()}
        self.assertEqual(res, {"test_I1_x": "pass", "test_stress_I1_y": "fail", "I2 add still adds": "pass",
                               "stress_I2 mul is not add": "fail", "stress I2 zero": "skip"})

    def test_stress_I1_a_docstring_and_printed_output_between_name_and_result(self):
        """unittest -v puts a docstring on its own line, and a test's print() lands before its `ok`."""
        out = ("test_I1_a (t.T.test_I1_a)\nThe first line of its docstring ... hello from the test\nok\n"
               "test_stress_I1_b (t.T.test_stress_I1_b) ... FAIL\n\n"
               "======================================================================\nFAIL: test_stress_I1_b (t.T.test_stress_I1_b)\n")
        res = {r["name"]: r["status"] for r in kit.test_results(out).values()}
        self.assertEqual(res, {"test_I1_a": "pass", "test_stress_I1_b": "fail"})


class I2(Repo):
    """I2: at least one stress test is seen failing under breaks; `revert` keeps the step's tests and undoes its code."""

    def test_I2_revert_keeps_the_tests_and_a_stress_test_fails(self):
        e, cov, runs = self.judge(post(), REAL_TESTS)
        self.assertEqual((e, cov), ([], []))
        after = {r["name"]: r["status"] for r in kit.test_results(runs["after"]).values()}
        self.assertEqual(after["test_stress_I1_mul_by_zero_and_negatives"], "fail", runs["after"][-800:])
        self.assertEqual(after["test_I2_add_still_adds"], "pass")       # the trunk's add() came back, not removed
        with open(os.path.join(self.d, "calc.py")) as fh:
            self.assertIn("def mul", fh.read(), "the work itself is never touched")

    def test_stress_I2_stress_tests_that_pass_on_the_broken_work_are_refused(self):
        """breaks plants a fault only the plain test sees: every stress test still passes, so none tested his intent."""
        tests = REAL_TESTS.replace("self.assertEqual(calc.mul(7, 0), 0)\n        self.assertEqual(calc.mul(-2, 3), -6)",
                                   "self.assertEqual(calc.add(-1, 1), 0)").replace(
                                   "self.assertNotEqual(calc.mul(2, 3), calc.add(2, 3))", "self.assertEqual(calc.add(0, 0), 0)")
        breaks = "sed -i 's/return a [*] b/return 5/' calc.py"
        e, cov, _ = self.judge(post(breaks=breaks), tests)
        self.assertEqual(e, [])
        # CL87: each case its own failing stress test, so each case whose stress tests all pass is named
        i1 = [x for x in cov if x.startswith("intent: I1 ")]
        self.assertEqual(len(i1), 1, cov)
        self.assertIn("no stress test of it failed under breaks", i1[0])
        self.assertIn("still passing: test_stress_I1", i1[0])

    def test_stress_I2_breaks_that_deletes_the_tests_is_refused(self):
        """a breaks that removes the test file makes nothing fail that he meant: refused, by prove_check or by coverage."""
        e, cov, _ = self.judge(post(breaks="rm test_calc.py"), REAL_TESTS)
        self.assertTrue(e or cov, "a breaks that deletes the tests must not pass")
        self.assertTrue(any("still passes after breaks" in x for x in e) or any("none of them ran after breaks" in x for x in cov), (e, cov))

    def test_stress_I2_manual_breaks_cannot_show_a_stress_test_fail(self):
        e, cov, _ = self.judge(post(breaks="manual: the review breaks mul"), REAL_TESTS)
        self.assertEqual(e, [])
        self.assertTrue(cov and "breaks is manual" in cov[0], cov)

    def test_stress_I2_revert_with_only_tests_changed_says_so(self):
        git(self.d, "checkout", "-q", "--", "calc.py")
        tests = ("import unittest\nimport calc\n\n\nclass T(unittest.TestCase):\n    def test_I1_add(self):\n"
                 "        self.assertEqual(calc.add(1, 2), 3)\n")
        e, cov, _ = self.judge(post(), tests)
        self.assertTrue(any("nothing to revert (no change but tests" in x for x in e), e)

    def test_stress_I2_run_all_tests_prints_each_test_and_keeps_going_when_done_runs_it(self):
        """the kit's own runner: verbose names and every suite run when done sets KIT_TESTS_VERBOSE."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("rat", os.path.join(ROOT, "scripts", "run_all_tests.py"))
        rat = importlib.util.module_from_spec(spec)
        old = os.environ.get("KIT_TESTS_VERBOSE")
        try:
            os.environ["KIT_TESTS_VERBOSE"] = "1"
            spec.loader.exec_module(rat)
            cmd = dict((n, c) for n, c, _ in rat.suites())["tests/test_intent_run.py"]
            self.assertIn("-v", cmd)
            self.assertNotIn("-f", cmd)
        finally:
            if old is None:
                os.environ.pop("KIT_TESTS_VERBOSE", None)
            else:
                os.environ["KIT_TESTS_VERBOSE"] = old
        with open(os.path.join(ROOT, "scripts", "run_all_tests.py"), encoding="utf-8") as fh:
            src = fh.read()
        # TS1: keep going is no longer switched on by KIT_TESTS_VERBOSE: every run goes past a failure, and a run without
        # --keep-going is refused (a check that calls the runner names it)
        self.assertNotIn("stopped = True", src)
        self.assertIn("--keep-going is required", src)

    def test_I2_is_test_file(self):
        for rel in ("tests/test_x.py", "test_calc.py", "kit/board/test_page.js", "a/b_test.go", "x.spec.ts", "tests/fixtures/r6.json"):
            self.assertTrue(kit.is_test_file(rel), rel)
        for rel in ("scripts/run_all_tests.py", "calc.py", "attestation.py", ".kit/test_guard.py", "docs/test_plan.md"):
            self.assertFalse(kit.is_test_file(rel), rel)


class I3(Repo):
    """I3: a hand-only case is covered by `| manual: <what the review does>`; a step all manual is allowed."""

    def test_I3_a_manual_case_needs_no_test(self):
        it = kit.parse_intent(INTENT)
        self.assertEqual(it["cases"][2]["manual"], "open the page and see 6")
        self.assertEqual(it["cases"][2]["text"], "a hand-only look")
        e, cov, _ = self.judge(post(), REAL_TESTS)                       # I3 has no test at all: fine
        self.assertEqual((e, cov), ([], []))

    def test_stress_I3_a_step_whose_every_case_is_manual_is_allowed(self):
        """a Microsoft 365 step: no dummy test file, a manual check, every case done by hand."""
        text = ('goal: "the mail merge sends"\n- I1: Outlook shows 3 drafts | manual: open Outlook, see 3 drafts\n'
                '- I2: names are right | manual: read each draft\n- I3 [outside]: an empty row | manual: add one, see no draft\n'
                'real: the owner\'s mailbox\n')
        p = post(text, check="manual: open Outlook and see 3 drafts", breaks="manual: remove a row and see 2")
        self.assertEqual(kit.check_intent(p, root=self.d, code_at=""), [])
        self.assertEqual(kit.intent_coverage(p, {}, root=self.d), [])

    def test_stress_I3_manual_without_what_the_review_does_is_refused(self):
        p = post(INTENT.replace("| manual: open the page and see 6", "| manual:"))
        err = kit.check_intent(p, root=self.d, code_at="")
        self.assertTrue(any("I3 says `manual:` without what the review does" in x for x in err), err)

    def test_stress_I3_a_manual_check_covers_the_cases_it_names_only(self):
        text = 'goal: "g"\n- I1: a\n- I2: b\n- I3 [outside]: c | manual: look\nreal: none: x\n'
        p = post(text, check="manual: open the board; I1: see the badge", breaks="manual: remove it")
        cov = kit.intent_coverage(p, {}, root=self.d)
        self.assertEqual(len(cov), 1, cov)
        self.assertTrue(cov[0].startswith("intent: I2: the check is manual"), cov)


class I4(Repo):
    """I4 [outside]: a test that runs and passes yet proves nothing does not count."""

    def test_I4_a_pass_body_is_refused(self):
        tests = REAL_TESTS.replace("    def test_I1_mul_of_two_numbers(self):\n        self.assertEqual(calc.mul(2, 3), 6)",
                                   "    def test_I1_mul_of_two_numbers(self):\n        \"\"\"I1: mul multiplies\"\"\"\n        pass")
        e, cov, _ = self.judge(post(), tests)
        self.assertEqual(e, [])
        self.assertEqual(len(cov), 1, cov)
        self.assertIn("I1 (mul multiplies): its test proves nothing (test_I1_mul_of_two_numbers: a `pass` body)", cov[0])

    def test_stress_I4_an_intent_that_restates_the_task_with_assert_true_is_refused(self):
        tests = REAL_TESTS.replace("self.assertNotEqual(calc.mul(2, 3), calc.add(2, 3))", "assert True\n        self.assertTrue(True)")
        tests = tests.replace("self.assertEqual(calc.add(2, 2), 4)", "self.assertEqual(1, 1)")
        e, cov, _ = self.judge(post(), tests)
        self.assertEqual(e, [])
        self.assertEqual(sorted(x.split()[1] for x in cov), ["I2", "I2"], cov)
        self.assertTrue(all("only constant assertions" in x for x in cov), cov)

    def test_stress_I4_a_skipped_test_is_refused(self):
        """my own case: a test named for I1 that the runner skips ran nothing."""
        tests = REAL_TESTS.replace("    def test_I1_mul_of_two_numbers", "    @unittest.skip('later')\n    def test_I1_mul_of_two_numbers")
        e, cov, _ = self.judge(post(), tests)
        self.assertEqual(e, [])
        self.assertTrue(cov and "its test ran but did not pass (test_I1_mul_of_two_numbers skipped)" in cov[0], cov)

    def test_stress_I4_a_test_that_calls_a_helper_still_counts(self):
        """no false refusal: a test whose assertions live in a helper is a real test."""
        tests = REAL_TESTS.replace("    def test_I1_mul_of_two_numbers(self):\n        self.assertEqual(calc.mul(2, 3), 6)",
                                   "    def check(self, a, b, want):\n        self.assertEqual(calc.mul(a, b), want)\n\n"
                                   "    def test_I1_mul_of_two_numbers(self):\n        self.check(2, 3, 6)")
        e, cov, _ = self.judge(post(), tests)
        self.assertEqual((e, cov), ([], []))

    def test_stress_I4_pytest_style_module_functions_are_judged_too(self):
        self.write("tests/test_p.py", "def test_I1_x():\n    pass\n\ndef test_stress_I1_y():\n    assert 2 * 3 == 6\n")
        res = kit.test_results("tests/test_p.py::test_I1_x PASSED\ntests/test_p.py::test_stress_I1_y PASSED\n")
        got = kit.hollow_tests(res, root=self.d)
        self.assertEqual(got["tests/test_p.py::test_I1_x"], "a `pass` body")
        # CL87: `assert 2 * 3 == 6` touches nothing of the project: hollow too
        self.assertIn("touches nothing of the project", got["tests/test_p.py::test_stress_I1_y"])


class I5(Repo):
    """I5: each refusal names the case and why; the review prompt states the same rule on every platform."""

    def test_I5_each_refusal_names_its_case_and_why(self):
        out = ("test_I1_a (t.T.test_I1_a) ... FAIL\ntest_stress_I1_b (t.T.test_stress_I1_b) ... ok\n"
               "test_I2_a (t.T.test_I2_a) ... ok\n")
        cov = kit.intent_coverage(post(), {"before": out}, root=self.d)
        self.assertEqual(cov, ["intent: I1 (mul multiplies): its test ran but did not pass (test_I1_a failed)",
                               "intent: I2 (add is untouched): no stress test named stress_I2 ran in the post's check (a test "
                               "counts when the check runs it: name it test_stress_I2_..., not a comment or an id in data)"])

    def test_stress_I5_the_review_brief_states_the_rule_and_the_manual_cases(self):
        brief = kit.review_brief(post(), seed=1)
        self.assertIn("I3 [outside]: a hand-only look (manual, do it by hand: open the page and see 6)", brief)
        self.assertIn("ran in the post's check and passed", brief)
        self.assertLess(brief.index("does it do what he meant"), brief.index("ran in the post's check"))

    def test_stress_I5_every_platform_says_it_part_and_review(self):
        for rel in ("kit/part.template.md", "kit/claude/part.template.md", "kit/claude-cli/part.template.md"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                t = fh.read()
            self.assertIn("test_stress_I1_...", t, rel)
            self.assertIn("| manual: <what the review does>", t, rel)
            self.assertIn("`revert` keeps your tests", t, rel)
        for rel in ("kit/consultant.template.md", "kit/claude/consultant.template.md", "kit/claude-cli/consultant.template.md"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                t = fh.read()
            self.assertIn("ran in the post's check and passed and a stress test failed under breaks", t, rel)

    def test_stress_I5_done_judges_coverage_from_the_run(self):
        import inspect
        src = inspect.getsource(kit.done)
        self.assertIn("runs=runs", src)
        self.assertIn("intent_coverage(", src)
        self.assertFalse(hasattr(kit, "step_tests_added"), "CL76's text match is gone")


class ThroughDone(unittest.TestCase):
    """real: the whole `kit.py done`, as a part runs it, on a demo project with the kit installed (test_breaks_cheap's)."""

    def setUp(self):
        import test_breaks_cheap as cheap
        self.demo = type("D", (cheap.Demo,), {"runTest": lambda s: None})()
        self.demo.setUp()
        self.cheap = cheap

    def tearDown(self):
        self.demo.tearDown()

    def done(self, tests, **kw):
        with open(os.path.join(self.demo.repo, "test_calc.py"), "w") as fh:
            fh.write(tests)
        git(self.demo.repo, "add", "-A")
        git(self.demo.repo, "commit", "-qm", "the step's tests")
        it = kit.parse_intent(INTENT)
        it["at"] = "2000-01-01T00:00:00Z"
        return self.demo.done(self.cheap.post(intent=it, check=UNIT, **kw))

    def test_I1_done_says_OK_for_named_tests_that_ran_and_a_stress_test_that_failed(self):
        rc, out = self.done(REAL_TESTS)
        self.assertEqual(rc, 0, out)
        self.assertIn("fails after breaks", out)

    def test_stress_I1_done_refuses_the_comment_only_file_naming_each_case(self):
        rc, out = self.done("# I1 stress I1 I2 stress I2\nimport unittest\n\n\nclass T(unittest.TestCase):\n"
                            "    def test_mul(self):\n        import calc\n        self.assertEqual(calc.mul(2, 3), 6)\n")
        self.assertEqual(rc, 1, out)
        self.assertIn("I1 (mul multiplies): no test named I1 ran in the post's check", out)
        self.assertIn("I2 (add is untouched): no stress test named stress_I2 ran", out)


# ---------------------------------------------------------------- real: R6 replayed with real asserting tests
R6_INTENT = """goal: "every new step is measured against every open one" (owner, 2026-11-26)
- I1: a step that names another (after, waits on) is ranked behind it
- I2: two steps touching the same files never run together
- I3 [outside]: two steps on the same subject that name nothing in common (M14, then CL75) are seen as overlapping
real: the live board's open steps, ranked
"""
# what R6 should have built: a measure of two steps against each other, with the plain case (one subject, no shared name)
OVERLAP_TRUNK = "def overlap(a, b):\n    return False\n"
OVERLAP = '''import re

STOP = {"the", "a", "an", "of", "to", "what", "each", "only", "is", "and", "says", "on", "that", "it", "be"}


def words(text):
    return {w[:6] for w in re.findall(r"[a-z]+", str(text).lower()) if w not in STOP and len(w) > 2}


def overlap(a, b):
    """Two steps overlap when they wait on each other, share a file, or speak of the same subject."""
    if a.get("id") in b.get("after", []) or b.get("id") in a.get("after", []):
        return True
    if set(a.get("files", [])) & set(b.get("files", [])):
        return True
    return len(words(a.get("title")) & words(b.get("title"))) >= 2
'''
OVERLAP_TESTS = '''import unittest
from rank import overlap

M14 = {"id": "M14", "title": "the usage ledger says what each review finds", "files": ["ledger.py"]}
CL75 = {"id": "CL75", "title": "review findings: what a review finds that a test cannot", "files": ["kit.py"]}


class Overlap(unittest.TestCase):
    def test_I1_a_named_wait_overlaps(self):
        self.assertTrue(overlap({"id": "A", "title": "x"}, {"id": "B", "title": "y", "after": ["A"]}))

    def test_stress_I1_a_wait_either_way(self):
        self.assertTrue(overlap({"id": "B", "title": "y", "after": ["A"]}, {"id": "A", "title": "x"}))

    def test_I2_shared_files_overlap(self):
        self.assertTrue(overlap({"id": "A", "title": "x", "files": ["kit.py"]}, {"id": "B", "title": "y", "files": ["kit.py"]}))

    def test_stress_I2_unrelated_steps_do_not(self):
        self.assertFalse(overlap({"id": "A", "title": "landing page colors", "files": ["a.css"]},
                                 {"id": "B", "title": "install on windows", "files": ["install.py"]}))

    def test_I3_same_subject_no_shared_names(self):
        self.assertTrue(overlap(M14, CL75))

    def test_stress_I3_same_subject_reworded_still_overlaps(self):
        self.assertTrue(overlap({"id": "X", "title": "what reviews find, in the ledger"}, M14))
'''


class RealR6(Repo):
    """real: R6's post as it was is refused case by case; the same task with real asserting tests passes, and its stress
    test fails under breaks."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(ROOT, "tests", "fixtures", "r6_post.json"), encoding="utf-8") as fh:
            self.r6 = json.load(fh)
        self.r6["_id"] = "r6-the-next-step-is-the-most-important-one"
        self.write("rank.py", OVERLAP_TRUNK)
        git(self.d, "add", "-A")
        git(self.d, "commit", "-qm", "the trunk's overlap: none")
        git(self.d, "branch", "-f", "main", "HEAD")
        self.write("rank.py", OVERLAP)

    def r6_with(self, **kw):
        it = kit.parse_intent(R6_INTENT)
        it["at"] = "2026-11-26T23:00:00Z"
        return dict(self.r6, intent=it, **kw)

    def test_I1_real_r6_as_it_was_names_no_case(self):
        """R6's own tests (tests/test_queue_rank.py, run verbose as its check would): every case refused by id."""
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_queue_rank.py", "-v"],
                           cwd=ROOT, capture_output=True, text=True, timeout=300,
                           env={k: v for k, v in os.environ.items() if k != "KIT_BREAKS_COPY"})
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertTrue(kit.test_results(r.stdout + r.stderr), "R6's tests ran and were read")
        cov = kit.intent_coverage(self.r6_with(), {"before": r.stdout + r.stderr}, root=ROOT)
        for cid in ("I1", "I2", "I3"):
            self.assertTrue(any(x.startswith("intent: %s " % cid) and "no test named %s ran" % cid in x for x in cov), (cid, cov))

    def test_stress_I1_real_r6_with_cl76s_topic_test_is_refused(self):
        """CL76's own good case (TOPIC_TEST: `pass` bodies, an undefined overlap()) passed its gate; here it is refused."""
        topic = ("def test_same_subject_no_shared_names():   # I3, stress I3\n    assert overlap('a', 'b')\n"
                 "def test_named_wait():                      # I1, stress I1\n    pass\n"
                 "def test_same_files():                      # I2, stress I2\n    pass\n")
        e, cov, _ = self.judge(self.r6_with(check=UNIT, breaks="revert"), topic)
        self.assertTrue(e or cov, "CL76's TOPIC_TEST must not pass")

    def test_I3_real_r6_with_real_asserting_tests_passes_and_its_stress_fails_under_breaks(self):
        e, cov, runs = self.judge(self.r6_with(check=UNIT, breaks="revert"), OVERLAP_TESTS)
        self.assertEqual(e, [], runs.get("before", "")[-800:])
        # CL87 (the owner's order): each case its own failing stress test. I2's ("unrelated steps do not overlap") passes
        # on the trunk too, so under revert it is the one case named; I1 and I3 pass the gate
        self.assertEqual([x.split(" (", 1)[0] for x in cov], ["intent: I2"], cov)
        self.assertIn("no stress test of it failed under breaks", cov[0])
        after = {r["name"]: r["status"] for r in kit.test_results(runs["after"]).values()}
        self.assertEqual(after["test_stress_I3_same_subject_reworded_still_overlaps"], "fail")
        self.assertEqual(after["test_stress_I2_unrelated_steps_do_not"], "pass")   # the trunk's "never overlaps" says no too

    def test_stress_I3_real_r6_with_only_links_tested_misses_the_plain_case(self):
        """R6's mistake, replayed: the links are tested, the same-subject case is not: refused by its id."""
        tests = OVERLAP_TESTS.split("    def test_I3_same_subject")[0]
        e, cov, _ = self.judge(self.r6_with(check=UNIT, breaks="revert"), tests)
        self.assertEqual(e, [])
        self.assertTrue(any(x.startswith("intent: I3 ") and "no test named I3 ran" in x for x in cov), cov)


if __name__ == "__main__":
    unittest.main()
