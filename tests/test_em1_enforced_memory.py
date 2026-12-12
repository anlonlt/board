"""EM1: a memory entry is closed only by a check that runs and fails when the problem returns.

The owner, 2026-12-02: "no entry, fix kind or owner rule counts as handled until a named test, hook or refusal exists,
runs in the suites, and fails under a break of the thing it guards. Bookkeeping can never satisfy a gate."

- I1  a design onto a stalled or complete step with no check is open: the gates refuse, `ledger design` refuses it
- I2  a real check that fails under its break is accepted: the theme is enforced, the gates pass
- I3  a check that passes under its break, is on neither main nor the step's branch, or that no suite runs: refused
- I4  a design with no check onto a live step is pending (not handled); a stalled or complete step reopens it at 24 h
- I5  an entry with no --enforced-by is "open"; resume counts open entries by theme
- I6  a proved check deleted from main (and absent from the step's branch) reopens the theme
- I8  the real ledger: "stale board copy" pointed at CL90 is refused; CL90's own test with a real break is accepted

Run via: python3 -m unittest tests.test_em1_enforced_memory -v
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_s = importlib.util.spec_from_file_location("ledger_em1", str(ROOT / "kit" / "ledger.py"))
led = importlib.util.module_from_spec(_s)
_s.loader.exec_module(led)
sys.path.insert(0, str(ROOT / "scripts"))
import kit  # noqa: E402

THEME = "lost write"
GUARD = "import os, sys, unittest\nsys.path.insert(0, os.getcwd())\nimport mod\n\n\nclass Guard(unittest.TestCase):\n" \
        "    def test_value(self):\n        self.assertEqual(mod.f(), 1)\n"
BREAK = "sed -i 's/return 1/return 2/' mod.py"
HOUR = 3600.0
NESTED = {"KIT_BREAKS_COPY": ""}   # run inside done's own breaks copy too: the proof under test must still run


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Repo(unittest.TestCase):
    """A small project in git: mod.py, a test of it the suites run, a script no suite runs; a ledger with three fixes
    of one kind (raised)."""
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name) / "p"
        (self.root / "tests").mkdir(parents=True)
        (self.root / "kit").mkdir()
        (self.root / "mod.py").write_text("def f():\n    return 1\n")
        (self.root / "tests" / "test_guard.py").write_text(GUARD)
        (self.root / "kit" / "extra_test.py").write_text(GUARD)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        git(self.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "start")
        self.m = str(Path(self.t.name) / "memory")                # outside the project: a checkout never moves it
        for s in ("A", "B", "C"):
            led.record_fix(self.m, THEME, "a write lost " + s, s)
        self.now = time.time()

    def commit(self, msg="x"):
        git(self.root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        git(self.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", msg)

    def items(self, steps, now=None):
        return led.open_items(self.m, steps=steps, now=now or self.now, root=str(self.root))

    def state(self, steps, now=None):
        entries = led.load_entries(self.m)
        return led.theme_state(led.theme_members(entries, THEME), steps=steps, now=now or self.now, root=str(self.root))

    def design(self, post, steps, check="", breaks=""):
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.m), \
                mock.patch.object(kit._memory, "design_steps", return_value=steps), mock.patch.dict(os.environ, NESTED):
            return kit._memory.plan_design(THEME, post=post, check=check, breaks=breaks, now=self.now, root=str(self.root))

    def gate(self, steps, cmd="launch"):
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.m), \
                mock.patch.object(kit._memory, "design_steps", return_value=steps), mock.patch.object(kit, "ROOT", str(self.root)), \
                mock.patch.dict(os.environ, {"KIT_TEST": ""}):
            return kit._resume_delta.design_gate(cmd)


class I1StalledDesign(Repo):
    def test_I1_a_design_onto_a_complete_step_with_no_check_is_open_and_refused(self):
        done = {"D-lost": {"complete": True, "active_at": iso(self.now - 50 * HOUR), "branch": "d-lost"}}
        led.mark_designed(self.m, THEME, "D-lost", at=iso(self.now - 30 * HOUR))     # the record alone (bookkeeping)
        st = self.state(done)
        self.assertEqual(st["state"], "open", st)
        self.assertIn("D-lost (complete)", st["why"])
        self.assertEqual([i["theme"] for i in self.items(done)], [THEME])
        for cmd in ("launch", "land", "stop"):
            g = self.gate(done, cmd)
            self.assertIn("NOT %s" % cmd.upper(), g)
            self.assertIn(THEME, g)
        r = self.design("D-lost", done)                                        # the command refuses it too
        self.assertIn("design NOT recorded", r.get("error", ""))
        self.assertIn("is complete", r["error"])

    def test_stress_I1_hand_written_records_never_satisfy_the_gate(self):
        stalled = {"D-lost": {"complete": False, "active_at": iso(self.now - 40 * HOUR), "branch": "d-lost"}}
        led.mark_designed(self.m, THEME, "D-lost", at=iso(self.now - 30 * HOUR))
        self.assertEqual(self.state(stalled)["state"], "open")
        self.assertIn("is stalled", self.design("D-lost", stalled).get("error", ""))
        # a check line written by hand, without its proof: refused by the record itself, and open if forced in
        self.assertIn("error", led.mark_designed(self.m, THEME, "D-lost", check="test:tests/test_guard.py"))
        p = Path(self.m, "ledger.md")
        p.write_text(p.read_text().replace("design: D-lost\n", "design: D-lost\ndesign_check: test:tests/test_guard.py\n"))
        self.assertEqual(self.state(stalled)["state"], "open")
        # a proof line written by hand naming a test that is on no branch: still open
        p.write_text(p.read_text().replace("design_check: test:tests/test_guard.py\n",
                                           "design_check: test:tests/test_gone.py\ndesign_proved: %s main\n"
                                           % git(self.root, "rev-parse", "HEAD")))
        st = self.state(stalled)
        self.assertEqual(st["state"], "open", st)
        self.assertIn("test_gone.py is not on main", st["why"])
        self.assertIn("NOT LAUNCH", self.gate(stalled))


class I2RealCheck(Repo):
    def test_I2_a_real_check_that_fails_under_its_break_is_accepted(self):
        steps = {"D-lost": {"complete": True, "active_at": iso(self.now - 50 * HOUR), "branch": ""}}
        r = self.design("D-lost", steps, check="test:tests/test_guard.py::Guard.test_value", breaks=BREAK)
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(r["state"], "enforced")
        self.assertTrue(r["proved"].endswith(" main"), r["proved"])
        st = self.state(steps)
        self.assertEqual((st["state"], st["check"]), ("enforced", "test:tests/test_guard.py::Guard.test_value"))
        self.assertEqual(self.items(steps), [])
        self.assertEqual(self.gate(steps), "")
        self.assertEqual(led.open_counts(self.m, steps=steps, now=self.now, root=str(self.root)), [])
        text = Path(self.m, "ledger.md").read_text()
        self.assertIn("design_check: test:tests/test_guard.py::Guard.test_value", text)
        self.assertIn("design_breaks: " + BREAK, text)

    def test_stress_I2_a_check_that_survives_its_break_records_nothing(self):
        steps = {"D-lost": {"complete": False, "active_at": iso(self.now), "branch": ""}}
        before = Path(self.m, "ledger.md").read_text()
        for breaks in ("true", "sed -i 's/return 9/return 2/' mod.py", "manual: the review looks"):
            r = self.design("D-lost", steps, check="test:tests/test_guard.py", breaks=breaks)
            self.assertIn("error", r, breaks)
        self.assertIn("still passes after breaks", self.design("D-lost", steps, check="test:tests/test_guard.py",
                                                                 breaks="true")["error"])
        self.assertEqual(Path(self.m, "ledger.md").read_text(), before)
        self.assertIn("go together", self.design("D-lost", steps, check="test:tests/test_guard.py")["error"])


class I3WhereTheCheckLives(Repo):
    def test_I3_a_check_on_no_branch_or_run_by_no_suite_is_refused(self):
        steps = {"D-lost": {"complete": False, "active_at": iso(self.now), "branch": "d-lost"}}
        for check, why in (("test:tests/test_absent.py", "is not on main"),
                           ("test:kit/extra_test.py", "is not run by the suites"),
                           ("test:tests/test_guard.py::Guard.test_other", "has no test_other"),
                           ("review", "names no check")):
            r = self.design("D-lost", steps, check=check, breaks=BREAK)
            self.assertIn(why, r.get("error", ""), check)
        self.assertNotIn("design_check", Path(self.m, "ledger.md").read_text())

    def test_stress_I3_a_check_only_on_the_step_s_branch_counts_for_that_step_alone(self):
        git(self.root, "checkout", "-q", "-b", "d-lost")
        (self.root / "tests" / "test_branch_guard.py").write_text(GUARD)
        self.commit("guard on the step's branch")
        git(self.root, "checkout", "-q", "main")
        other = {"D-lost": {"complete": False, "active_at": iso(self.now), "branch": "elsewhere"}}
        self.assertIn("is not on main", self.design("D-lost", other, check="test:tests/test_branch_guard.py",
                                                    breaks=BREAK).get("error", ""))
        mine = {"D-lost": {"complete": False, "active_at": iso(self.now), "branch": "d-lost"}}
        r = self.design("D-lost", mine, check="test:tests/test_branch_guard.py", breaks=BREAK)
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(r["proved"].endswith(" d-lost"), r["proved"])
        self.assertEqual(self.state(mine)["state"], "enforced")
        self.assertEqual(self.state(other)["state"], "open")          # read on another branch: not there


class I4Pending(Repo):
    def test_I4_a_live_step_is_pending_and_reopens_24h_after_it_completes_without_a_check(self):
        live = {"D-lost": {"complete": False, "active_at": iso(self.now - HOUR), "branch": "d-lost"}}
        r = self.design("D-lost", live)
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(r["state"].startswith("pending"), r)
        st = self.state(live)
        self.assertEqual(st["state"], "pending")
        self.assertEqual(self.items(live), [])                      # the gate lets the work go on
        self.assertEqual(self.gate(live), "")
        counts = led.open_counts(self.m, steps=live, now=self.now, root=str(self.root))
        self.assertEqual([(th, n, s["state"]) for th, n, s in counts], [(THEME, 3, "pending")])   # not handled
        done = {"D-lost": {"complete": True, "active_at": iso(self.now - HOUR), "branch": "d-lost"}}
        self.assertEqual(self.state(done, now=self.now + 23 * HOUR)["state"], "pending")
        later = self.now + 25 * HOUR
        self.assertEqual(self.state(done, now=later)["state"], "open")
        self.assertEqual([i["theme"] for i in self.items(done, now=later)], [THEME])

    def test_stress_I4_a_step_that_stays_live_keeps_it_pending_and_one_that_stalls_reopens(self):
        led.mark_designed(self.m, THEME, "D-lost", at=iso(self.now - 72 * HOUR))
        live = {"D-lost": {"complete": False, "active_at": iso(self.now - 2 * HOUR), "branch": ""}}
        self.assertEqual(self.state(live)["state"], "pending")
        stalled = {"D-lost": {"complete": False, "active_at": iso(self.now - 25 * HOUR), "branch": ""}}
        self.assertEqual(self.state(stalled)["state"], "open")
        self.assertEqual(self.state({})["state"], "open")                                   # unknown step
        self.assertEqual(self.state(None)["state"], "open")                                 # no board: old design
        self.assertEqual(self.state({"D-lost": {"complete": False, "active_at": "", "branch": ""}})["state"], "open")


class I5OpenByDefault(Repo):
    def test_I5_an_entry_with_no_check_is_open_and_resume_counts_them_by_theme(self):
        r = led.observe(self.m, "the board copy went stale", theme="stale copy")
        self.assertEqual(r["entry"]["enforced_by"], "open")
        self.assertIn("enforced_by: open", Path(self.m, "ledger.md").read_text())
        src = kit.source_text()            # P3.4: kit.py and its pieces
        self.assertIn('"--enforced-by", dest="enforced_by", default=""', src)            # the CLI's default: none
        self.assertNotIn('dest="enforced_by", default="review"', src)
        led.observe(self.m, "the board copy went stale again", theme="stale copy")
        lines = led.open_lines(self.m, steps={}, now=self.now, root=str(self.root))
        self.assertIn("## Memory: 5 entries open (no check that runs and fails under a break), by theme", lines[0])
        self.assertIn("- %s: 3 (no check and no design step)" % THEME, lines)
        self.assertIn("- stale copy: 2 (no check and no design step)", lines)
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.m):
            self.assertIn("stale copy: 2", "\n".join(kit._resume_delta._led_call("open_lines", self.m, steps={}, root=str(self.root))))

    def test_stress_I5_review_or_a_missing_check_is_still_open(self):
        led.observe(self.m, "old row", theme="old", enforced_by="review")
        led.observe(self.m, "the owner's rule", kind="rule", quote="never again", theme="his rule",
                    enforced_by="test:tests/test_nowhere.py")
        led.observe(self.m, "the owner's rule again", kind="rule", quote="never again!", theme="his rule",
                    enforced_by="test:tests/test_nowhere.py")
        rows = {th: n for th, n, _ in led.open_counts(self.m, steps={}, now=self.now, root=str(self.root))}
        self.assertEqual(rows.get("old"), 1)
        rules = {r["theme"]: r for r in led.owner_rules(self.m, steps={}, now=self.now, root=str(self.root))}
        self.assertEqual(rules["his rule"]["state"], "open")          # its named test exists nowhere
        self.assertTrue(rules["his rule"]["raised"])
        self.assertIn("his rule", "\n".join(i["theme"] for i in self.items({})))
        led.observe(self.m, "the owner's rule, enforced", kind="rule", quote="never again", theme="other rule",
                    enforced_by="test:tests/test_guard.py")
        rules = {r["theme"]: r for r in led.owner_rules(self.m, steps={}, now=self.now, root=str(self.root))}
        self.assertEqual(rules["other rule"]["state"], "enforced")


class I6CheckDeleted(Repo):
    def test_I6_a_proved_check_deleted_from_main_reopens_the_theme(self):
        steps = {"D-lost": {"complete": True, "active_at": iso(self.now - 50 * HOUR), "branch": ""}}
        self.assertTrue(self.design("D-lost", steps, check="test:tests/test_guard.py", breaks=BREAK).get("ok"))
        self.assertEqual(self.state(steps)["state"], "enforced")
        (self.root / "tests" / "test_guard.py").unlink()
        self.commit("drop the guard")
        st = self.state(steps)
        self.assertEqual(st["state"], "open", st)
        self.assertIn("test_guard.py is not on main", st["why"])
        self.assertIn("NOT LAND", self.gate(steps, "land"))

    def test_stress_I6_deleted_from_main_but_kept_on_the_step_s_branch_stays_enforced(self):
        git(self.root, "branch", "d-lost")
        steps = {"D-lost": {"complete": False, "active_at": iso(self.now), "branch": "d-lost"}}
        self.assertTrue(self.design("D-lost", steps, check="test:tests/test_guard.py", breaks=BREAK).get("ok"))
        (self.root / "tests" / "test_guard.py").unlink()
        self.commit("drop the guard on main")
        self.assertEqual(self.state(steps)["state"], "enforced")
        gone = {"D-lost": {"complete": False, "active_at": iso(self.now), "branch": ""}}
        self.assertEqual(self.state(gone)["state"], "open")


CL90 = "cl90-web-sync-reads-the-versions-artifactdata"
TONIGHT = "77c71635"           # 2026-12-01 23:32: "G2F-CL83 launched; stale board copy assigned to CL90"
CL90_TEST = "test:tests/test_cl90_structured_versions.py"
# P2.6 moved the code from kit/hooks/kit_config.py to kit/kitcore/board_store.py; the check runs on the trunk, which may
# hold either: the break hits whichever file has it
ON_EITHER = "for f in kit/hooks/kit_config.py kit/kitcore/board_store.py; do [ -f $f ] && sed -i '%s' $f; done; true"
CL90_BREAK = ON_EITHER % "s/if did not in saved and coll:/if False:/"


def cl90_step():
    """The board's CL90 (landed, its last own commit 2026-11-30), read from the board when there is one here."""
    try:
        st = kit._memory.design_steps().get(CL90)
    except Exception:  # noqa: BLE001 - no board in this copy: the post as the board held it on 2026-12-02
        st = None
    return st or {"complete": True, "active_at": "2026-11-30T03:04:57Z", "branch": "cl90"}


class I8RealLedger(unittest.TestCase):
    """This repo's real ledger and the real CL90 step: tonight's case (2026-12-01 23:32, 77c71635: "stale board copy
    assigned to CL90")."""
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.m = self.t.name
        # the real ledger as it stood when the orchestrator assigned the theme to CL90 (later designs move on)
        r = subprocess.run(["git", "-C", str(ROOT), "show", TONIGHT + ":.board/memory/ledger.md"], capture_output=True, text=True)
        if r.returncode == 0:
            Path(self.m, "ledger.md").write_text(r.stdout, encoding="utf-8")
        else:                                                     # a clone without that commit: today's ledger
            Path(self.m, "ledger.md").write_text(led.ledger_text(str(ROOT / ".board" / "memory")), encoding="utf-8")   # LF2
        self.steps = {CL90: cl90_step()}
        self.now = led._ts("2026-12-02T01:30:00Z")

    def design(self, **kw):
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.m), \
                mock.patch.object(kit._memory, "design_steps", return_value=self.steps), mock.patch.dict(os.environ, NESTED):
            return kit._memory.plan_design("stale board copy", post=CL90, now=self.now, root=str(ROOT), **kw)

    def stale(self):
        return next((i for i in led.open_items(self.m, steps=self.steps, now=self.now, root=str(ROOT))
                     if i["theme"] == "stale board copy"), None)

    def test_I8_real_ledger_refuses_stale_board_copy_on_cl90_and_accepts_cl90_s_test(self):
        self.assertEqual(led.step_phase(self.steps[CL90], self.now), "complete")
        it = self.stale()
        self.assertIsNotNone(it)
        self.assertIn(CL90, it["what"])
        self.assertIn("no check that fails under a break appeared in 24 h", it["what"])
        self.assertIn("is complete", self.design().get("error", ""))           # bookkeeping again: refused
        r = self.design(check=CL90_TEST, breaks=CL90_BREAK)
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(r["state"], "enforced")
        self.assertIsNone(self.stale())
        st = led.theme_state(led.theme_members(led.load_entries(self.m), "stale board copy"), steps=self.steps,
                             now=self.now, root=str(ROOT))
        self.assertEqual((st["state"], st["check"]), ("enforced", CL90_TEST))

    def test_stress_I8_cl90_s_test_with_a_break_it_does_not_see_is_refused(self):
        r = self.design(check=CL90_TEST, breaks=ON_EITHER % "s/nothing-here/x/")
        self.assertIn("still passes after breaks", r.get("error", ""))
        self.assertIsNotNone(self.stale())
        r = self.design(check="test:tests/test_cl90_structured_versions.py::NoSuchCase", breaks=CL90_BREAK)
        self.assertIn("has no NoSuchCase", r.get("error", ""))
        self.assertIsNotNone(self.stale())


class I8GoalTestAfterLanding(unittest.TestCase):
    """The orchestrator's goal-test runs after end_session merged the step into the trunk: the step's own [goal] test is
    still found (its merge-base is HEAD itself, so its files are those of its commits since it started)."""
    def test_I8_goal_test_finds_the_step_s_test_once_its_branch_is_in_the_trunk(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tests").mkdir()
            (root / "a.py").write_text("x = 1\n")
            git(root, "init", "-q", "-b", "main")
            g = ["-c", "user.email=t@t", "-c", "user.name=t"]
            git(root, *g, "add", "-A")
            git(root, *g, "commit", "-q", "-m", "start", "--date", "2026-12-01T00:00:00Z")
            git(root, "checkout", "-q", "-b", "step")
            (root / "tests" / "test_step.py").write_text(
                "import unittest\n\n\nclass G(unittest.TestCase):\n    def test_I8_real(self):\n        pass\n")
            git(root, *g, "add", "-A")
            env = dict(os.environ, GIT_COMMITTER_DATE="2026-12-02T01:00:00Z")
            subprocess.run(["git", "-C", str(root)] + g + ["commit", "-q", "-m", "step", "--date", "2026-12-02T01:00:00Z"],
                           check=True, env=env)
            git(root, "checkout", "-q", "main")
            git(root, *g, "merge", "-q", "--ff-only", "step")
            git(root, "checkout", "-q", "step")
            it = {"cases": [{"id": "I8", "goal": True, "text": "his goal"}]}
            with mock.patch.object(kit._form, "_intent_cases", return_value=it["cases"]):
                self.assertEqual(kit._goal_audit.goal_tests(it, str(root)), {"I8": []})          # before: nothing of the step's
                found = kit._goal_audit.goal_tests(it, str(root), since="2026-12-02T00:30:00Z")
            self.assertEqual(found, {"I8": [("tests/test_step.py", "G.test_I8_real")]})

    def test_a_step_half_merged_mid_step_still_finds_its_earlier_goal_test(self):
        """BW1, 2026-12-04: end_session merged the step's first half into the trunk; the step went on with a new test file;
        its merge-base moved to that merge, and the goal-test saw only the new file (its I6 test was 'not found')."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tests").mkdir()
            (root / "a.py").write_text("x = 1\n")
            git(root, "init", "-q", "-b", "main")
            g = ["-c", "user.email=t@t", "-c", "user.name=t"]

            def commit(msg, when):
                git(root, *g, "add", "-A")
                subprocess.run(["git", "-C", str(root)] + g + ["commit", "-q", "-m", msg, "--date", when], check=True,
                               env=dict(os.environ, GIT_COMMITTER_DATE=when))
            commit("start", "2026-12-01T00:00:00Z")
            git(root, "checkout", "-q", "-b", "step")
            (root / "tests" / "test_first.py").write_text(
                "import unittest\n\n\nclass G(unittest.TestCase):\n    def test_I8_real(self):\n        pass\n")
            commit("first half", "2026-12-02T01:00:00Z")
            git(root, "checkout", "-q", "main")
            git(root, *g, "merge", "-q", "--ff-only", "step")                   # end_session lands the first half
            git(root, "checkout", "-q", "step")
            (root / "tests" / "test_second.py").write_text(
                "import unittest\n\n\nclass H(unittest.TestCase):\n    def test_I9_more(self):\n        pass\n")
            commit("second half", "2026-12-02T02:00:00Z")
            it = {"cases": [{"id": "I8", "goal": True, "text": "his goal"}]}
            with mock.patch.object(kit._form, "_intent_cases", return_value=it["cases"]):
                found = kit._goal_audit.goal_tests(it, str(root), since="2026-12-02T00:30:00Z", branch="step")
            self.assertEqual(found, {"I8": [("tests/test_first.py", "G.test_I8_real")]})


if __name__ == "__main__":
    unittest.main()
