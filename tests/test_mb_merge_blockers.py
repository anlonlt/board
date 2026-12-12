"""MB (the owner, 2026-12-10: "So shouldn't priority be on what stops anything from merging or causes loops first ?"):
nothing stops a land that should pass, and nothing makes a session redo one by hand.

- I1 (N6): a fresh clone's `--since` picks the suites a kitcore change reaches and says how many it picked by reading.
- I2 (F1): a suite that fails, then passes alone, is recorded once as refs/kit/flaky/<suite>; later it never blocks.
- I3 (F2): what a land cannot run here is owed in the merge's kit-tests note; the next land that can runs and clears it.
- I4 (CA2): no land or verdict that checked nothing.
- I5 (CA5): a checkpoint commits the step's files, never the kit's uncommitted install.
- I6 (DG1): land does not rerun the suites done ran green on the very same merged tree.
- I7 [outside]: two claims at once: the first wins; a suite that fails alone again is the change's failure.

Run via: python3 -m unittest tests.test_mb_merge_blockers -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "scripts"))
from kitcore import suite_lines  # noqa: E402
import run_all_tests as rat  # noqa: E402


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)


def repo_with_origin(t):
    """A clone `w` of a bare origin, with one commit."""
    origin, w = os.path.join(t, "origin.git"), os.path.join(t, "w")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "clone", "-q", origin, w], check=True, capture_output=True)
    for k, v in (("user.name", "t"), ("user.email", "t@t")):
        git(w, "config", k, v)
    Path(w, "a.txt").write_text("a\n")
    git(w, "add", "a.txt")
    git(w, "commit", "-q", "-m", "one")
    git(w, "push", "-q", "origin", "HEAD:main")
    return w


class Temp(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="kit-mb-")
        self.addCleanup(__import__("shutil").rmtree, self.t, True)


# ---------------------------------------------------------------- I1: N6
class SinceCount(Temp):
    def test_I1_fresh_clone_picks_the_redo_suites_and_says_how_many_by_reading(self):
        """On this repo, a fresh worktree (no record of any pass) with a kitcore/redo.py change: the redo suites are
        picked by reading their code, and the list says how many were picked that way."""
        w = os.path.join(self.t, "fresh")
        self.assertEqual(git(str(ROOT), "worktree", "add", "-q", "--detach", w, "HEAD").returncode, 0)
        self.addCleanup(git, str(ROOT), "worktree", "remove", "--force", w)
        f = os.path.join(w, "kit", "kitcore", "redo.py")
        text = open(f, encoding="utf-8").read()
        i = text.index("\n", text.index("def _redo_dir(")) + 1          # one statement inside one function
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(text[:i] + "    _n6_probe = 1\n" + text[i:])
        env = {k: v for k, v in os.environ.items() if not k.startswith("KIT_TESTS_LOG")}
        r = subprocess.run([sys.executable, "scripts/run_all_tests.py", "--list", "--since", "HEAD"], cwd=w,
                           capture_output=True, text=True, env=env, timeout=300)
        rows = [ln for ln in r.stdout.splitlines() if ln.split()[:1] and ln.split()[0].endswith((".py", ".js"))]
        picked = {ln.split()[0] for ln in rows}                  # by a trace (borrowed) or by reading its code
        # cl89 and rf1 run _redo_dir (their traces, or their text in a clone with no trace); cu1_one_pass's trace runs
        # no function of redo.py, so where a trace exists it is rightly not picked
        for t in ("tests/test_cl89_redo.py", "tests/test_rf1_redo_log.py"):
            self.assertIn(t, picked)
        # CT1: an untraced suite the call graph picks is not read; only "by reading" ones are counted
        read = sum(1 for ln in rows if "never passed here; by reading" in ln)
        if read:
            self.assertEqual(len([ln for ln in r.stdout.splitlines() if ln.startswith("%d of %d" % (read, len(rows)))]), 1)
        # CT1 (2026-12-11): with every worktree's traces shared, 37 suites trace into _redo_dir by themselves and the
        # call graph adds 28 untraced ones: 65 of 233; a third still says no kitcore change selects every suite. In a
        # cold clone (land's, a fresh web one) the call graph picks nearly all, and no cap holds (I9's threshold)
        # RED-SCOPE (2026-12-12): the cap judges the suites picked by their trace (names, not a count): an untraced one
        # is the call graph's, which over-reaches by design, so a half-warm store was red (127 of 252)
        self.assertEqual(rat.over_reach(picked, len(rat.suites()), "kit/kitcore/redo.py", rat.load_memo()), "")

    def test_stress_I1_a_cold_trace_store_lifts_the_cap(self):
        """No trace in the store: 232 of 242 picked by the call graph for one kitcore function is no refusal; the
        same count with traces is."""
        self.assertEqual(rat.over_reach(232, 242, "kit/kitcore/redo.py", {}), "")
        warm = {"tests/test_%d.py" % i: {"deps": {"fns": {"kit/kitcore/redo.py": [""]}}} for i in range(rat.WARM_TRACES)}
        warm.update({"tests/test_o%d.py" % i: {"deps": {"files": ["x"]}} for i in range(121)})   # most suites traced
        self.assertEqual(rat.over_reach(232, 242, "kit/kitcore/redo.py", dict(list(warm.items())[:60])), "")  # half-warm
        self.assertIn("232 of 242", rat.over_reach(232, 242, "kit/kitcore/redo.py", warm))
        self.assertEqual(rat.over_reach(65, 242, "kit/kitcore/redo.py", warm), "")

    def test_stress_I1_a_traced_suite_keeps_its_trace(self):
        """A suite with a record of what it reads is chosen by that record, never by reading its code."""
        memo = {"tests/test_x.py": {"deps": {"files": ["kit/kitcore/other.py"], "lists": []}}}
        self.assertEqual(rat.why_since(memo, "tests/test_x.py", ["kit/kitcore/redo.py"]), "")
        self.assertTrue(rat.why_since(memo, "tests/test_x.py", ["kit/kitcore/other.py"]).startswith("touches"))
        self.assertEqual(rat.why_since({}, "tests/test_x.py", ["kit/kitcore/redo.py"]), "never passed here")


# ---------------------------------------------------------------- I2, I7: F1
def flaky_suite(t, fails_first=1):
    """A suite that fails its first `fails_first` runs, then passes (a counter file next to it)."""
    n = os.path.join(t, "count")
    code = ("import os,sys\np=%r\nk=int(open(p).read()) if os.path.exists(p) else 0\nopen(p,'w').write(str(k+1))\n"
            "print('Ran 1 test')\nsys.exit(1 if k < %d else 0)\n" % (n, fails_first))
    p = os.path.join(t, "suite.py")
    Path(p).write_text(code)
    return [sys.executable, p]


class GreenMain:
    """The trunk check: the suite passes there (as a flaky one does once)."""
    sha, times = "ab12cd34ef560000", 2

    def red(self, name, cmd):
        return False


def run_one(name, cmd, flaky, main=None):
    lines = []
    with mock.patch.object(rat, "save_memo", lambda m: None):
        res = rat.run([(name, cmd, None)], {}, None, 1, dict(os.environ), out=lines.append, listen=False,
                      main=main, flaky=flaky)
    return res, "\n".join(lines) + "\n"


class FlakyKnownOnce(Temp):
    def test_I2_a_suite_that_fails_then_passes_alone_is_claimed_once_and_never_blocks(self):
        w = repo_with_origin(self.t)
        name = "tests/test_cl37_usage.py"
        res, text = run_one(name, flaky_suite(self.t), rat.Flaky(w, dict(os.environ), self.t), GreenMain())
        self.assertEqual(res[0][3], "flaky")
        self.assertEqual(suite_lines.parse(text)["flaky"], [name])
        self.assertEqual(suite_lines.parse(text)["failed"], [])
        ref = rat.FLAKY_REF + name
        self.assertTrue(git(w, "ls-remote", "origin", rat.remote_ref(ref)).stdout.strip(), "the claim is on origin")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "S-other"}):
            # a later run, another session: it still runs; failing, it is said known and taken by the first
            Path(self.t, "count").write_text("-5")
            res2, text2 = run_one(name, flaky_suite(self.t, 99), rat.Flaky(w, dict(os.environ), self.t), GreenMain())
        self.assertEqual(res2[0][3], "flaky")
        self.assertIn("known", text2)
        self.assertNotIn("S-other", text2)

    def test_I2_land_with_a_known_flaky_suite_is_not_refused(self):
        """[cross-entry] land's gate reads the runner's FLAKY line: not a failure, said in its notes."""
        from kitcore import landing
        text = (suite_lines.head("FLAKY", "tests/test_a.py", ": " + suite_lines.flaky_words("S1", False)) + "\n"
                + suite_lines.head("PASS", "tests/test_b.py") + "\nSUMMARY: 1 passed, 0 failed\n"
                + suite_lines.list_line("FLAKY", "tests/test_a.py", rat.FLAKY_REF + "tests/test_a.py") + "\n")
        Path(self.t, "out.txt").write_text(text)
        with mock.patch.object(landing, "kit_cfg", lambda: {"land_suites": "cat %s/out.txt" % self.t}), \
                mock.patch.object(landing, "new_suites", lambda w, b: []):
            refused, notes = landing.suites_gate(self.t, "HEAD", {}, "x")
        self.assertEqual(refused, "")
        self.assertTrue(any("tests/test_a.py" in n and "flaky" in n for n in notes), notes)

    def test_I7_two_claims_at_once_the_first_wins(self):
        w = repo_with_origin(self.t)
        w2 = os.path.join(self.t, "w2")
        subprocess.run(["git", "clone", "-q", os.path.join(self.t, "origin.git"), w2], check=True, capture_output=True)
        a, b = rat.Flaky(w, {}, self.t), rat.Flaky(w2, {}, self.t)
        self.assertIsNone(b.known("tests/test_z.py"))      # b read origin before a's claim
        self.assertEqual(a.claim("tests/test_z.py", "S-first"), ("S-first", True))
        b._known = {}                                        # b still believes no one holds it: its push is refused
        self.assertEqual(b.claim("tests/test_z.py", "S-second"), ("S-first", False))

    def test_stress_I7_a_suite_that_fails_alone_again_is_the_changes_failure(self):
        w = repo_with_origin(self.t)
        res, text = run_one("tests/test_y.py", flaky_suite(self.t, 99), rat.Flaky(w, dict(os.environ), self.t), GreenMain())
        self.assertEqual(res[0][1], False)
        self.assertEqual(res[0][3], "")
        self.assertEqual(suite_lines.parse(text)["failed"], ["tests/test_y.py"])
        self.assertEqual(git(w, "ls-remote", "origin", rat.remote_ref(rat.FLAKY_REF) + "*").stdout.strip(), "")


# ---------------------------------------------------------------- I3: F2
from test_landing import Repo  # noqa: E402

NOT_HERE = ("printf '[NOT CHECKED] tests/test_x.py: needs board_copy\\n====\\nSUMMARY: 0 passed, 0 failed, 1 not checked "
            "here (needs: board_copy), 0 unchanged since they passed (0 s)\\n  NOT CHECKED tests/test_x.py: needs board_copy\\n'")


class OwedOnTheMerge(Repo):
    def setUp(self):
        self.conf = dict(Repo.conf, land_suites=NOT_HERE)
        super().setUp()

    def branch(self, name, f, text):
        self.g("checkout", "-q", "-b", name)
        self.put(f, text)
        self.g("push", "-q", "origin", name)
        self.g("checkout", "-q", "main")

    def note(self, ref="origin/main"):
        self.g("fetch", "-q", "origin", "+refs/notes/kit-tests:refs/notes/kit-tests")
        r = self.g("notes", "--ref", "kit-tests", "show", ref)
        return json.loads(r.stdout) if r.returncode == 0 else {}

    def test_I3_a_land_that_cannot_run_a_suite_notes_it_owed_and_lands(self):
        self.branch("fix/x", "docs/x.md", "x\n")
        r = self.run_("landing.py", "land", "--branch", "fix/x")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.note().get("owed"), {"tests/test_x.py": "needs board_copy"})
        # the next land here still cannot run it: the debt is carried, not lost
        self.branch("fix/y", "docs/y.md", "y\n")
        r = self.run_("landing.py", "land", "--branch", "fix/y")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.note().get("owed"), {"tests/test_x.py": "needs board_copy"})


class OwedGate(unittest.TestCase):
    def setUp(self):
        self.w = tempfile.mkdtemp(prefix="kit-mb-owed-")
        self.addCleanup(__import__("shutil").rmtree, self.w, True)
        for f in ("scripts/run_all_tests.py", "tests/test_x.py", "tests/test_r.py", "tests/test_n.py"):
            os.makedirs(os.path.dirname(os.path.join(self.w, f)), exist_ok=True)
            Path(self.w, f).write_text("")

    def gate(self, text, owed):
        from kitcore import landing
        seen = []

        def stream(cmd, cwd, lim, env, say=None):
            seen.append(cmd)
            return 0, text
        with mock.patch.object(landing, "stream", stream):
            left, notes = landing.owed_gate(self.w, "HEAD", owed)
        return left, notes, seen

    def test_I3_the_next_land_that_can_run_it_runs_it_and_green_clears_it(self):
        text = suite_lines.head("PASS", "tests/test_x.py", " (1 tests, 0.1 s)") + "\nSUMMARY: 1 passed, 0 failed\n"
        left, notes, seen = self.gate(text, {"tests/test_x.py": "needs board_copy"})
        self.assertEqual(left, {})
        self.assertIn("test_x.py", seen[0])
        self.assertTrue(any("cleared" in n and "tests/test_x.py" in n for n in notes), notes)

    def test_stress_I3_red_stays_owed_not_runnable_stays_and_a_deleted_suite_clears(self):
        text = (suite_lines.head("FAIL", "tests/test_r.py") + "\n" + suite_lines.head("NOT CHECKED", "tests/test_n.py", ": needs agy")
                + "\nSUMMARY: 0 passed, 1 failed\n" + suite_lines.list_line("FAIL", "tests/test_r.py") + "\n")
        left, notes, seen = self.gate(text, {"tests/test_r.py": "needs board_copy", "tests/test_n.py": "needs agy",
                                             "tests/test_gone.py": "needs agy"})
        self.assertEqual(set(left), {"tests/test_r.py", "tests/test_n.py"})
        self.assertTrue(left["tests/test_r.py"].startswith("red here"))
        self.assertEqual(left["tests/test_n.py"], "needs agy")
        self.assertNotIn("test_gone.py", seen[0])


# ---------------------------------------------------------------- I4: CA2
class CheckedNothing(Temp):
    def gate(self, cfg):
        from kitcore import landing
        with mock.patch.object(landing, "kit_cfg", lambda: cfg), mock.patch.object(landing, "new_suites", lambda w, b: []):
            return landing.suites_gate(self.t, "HEAD", {}, "x")

    def test_I4_land_with_no_runner_and_no_land_suites_is_refused(self):
        refused, _ = self.gate({})
        self.assertIn("land_suites", refused)
        refused, notes = self.gate({"land_suites": "off"})         # set on purpose: lands, and says no test ran
        self.assertEqual(refused, "")
        self.assertTrue(any("off" in n for n in notes), notes)

    def test_I4_reviewed_refuses_an_unknown_review_id_and_a_step_not_complete(self):
        from kitcore import review
        posts = {"s-open": {"status": "in progress", "branch": ""}, "s-done": {"status": "complete", "branch": ""}}
        comments = {"CR-real": {"text": "continue"}}
        writes = []
        hooks = dict(get_post=lambda: posts.get, get_comment=lambda: comments.get,
                     board_write=lambda: (lambda *a, **k: writes.append(a) or True))
        with mock.patch.dict(review._HOOKS, hooks):
            self.assertFalse(review.record("s-open", "continue", "CR-real")["ok"])
            self.assertFalse(review.record("s-done", "continue", "CR-typo")["ok"])
            self.assertEqual(writes, [], "a refused verdict writes nothing")
            self.assertTrue(review.record("s-done", "continue", "CR-real")["ok"])

    def test_I4_trains_close_needs_why_and_no_open_step(self):
        import kit as _kit  # noqa: F401  (scripts/kit.py wires kitcore)
        from kitcore import steps
        posts = {"a": {"part": "A1", "train": "t9", "status": "in progress"}}
        wrote = []
        with mock.patch.object(steps, "_all_posts", lambda db=None: posts), \
                mock.patch.object(steps, "_board_write", lambda *a, **k: wrote.append(a) or True):
            self.assertIn("A1", steps.trains_close("t9", "met")["error"])
            posts["a"]["status"] = "complete"
            self.assertIn("error", steps.trains_close("t9", "  "))
            self.assertEqual(wrote, [])
            self.assertTrue(steps.trains_close("t9", "met")["closed"])

    def test_I4_dones_ok_line_says_how_many_cases_it_proved(self):
        from kitcore import form
        p = {"intent": {"cases": [{"id": "I1"}, {"id": "I2"}, {"id": "I10"}]}}
        text = ("test_I1_x (tests.t.A.test_I1_x) ... ok\ntest_stress_I2_y (tests.t.A.test_stress_I2_y) ... FAIL\n"
                "test_I1_z (tests.t.A.test_I1_z) ... ok\n")
        line = form.cases_line(p, text)
        self.assertTrue(line.startswith("cases: 1 of 3"), line)
        self.assertIn("I10", line.split("not by a run here")[1])        # I1's test never proves I10
        self.assertTrue(form.cases_line({}, text).startswith("0 cases"))

    def test_stress_I4_a_measure_never_records_a_refusals_size(self):
        import cleanup_metrics as cm
        refusal = subprocess.CompletedProcess([], 3, b"READ FIRST: this copy of the Artifact board was not read" * 30, b"")
        with mock.patch.object(cm.subprocess, "run", lambda *a, **k: refusal), \
                mock.patch.object(cm.os.path, "isfile", lambda f: True):
            unread = {}
            sizes = cm._resume_bytes(self.t, unread)
        self.assertTrue(all(v is None for v in sizes.values()), sizes)
        self.assertEqual(set(unread), set(sizes))

    def test_stress_I4_the_seeded_intent_is_still_to_fill(self):
        """mb-intent-1455: the form starts from the post's pieces, and what only the part can say stays a <fill>."""
        from kitcore import form
        it = form.seeded_intent({"title": "T", "subtasks": [{"n": 1, "title": "A piece", "status": "open"},
                                                            {"n": 2, "title": "Done one", "status": "done"}]})
        self.assertIn("A piece", it)
        self.assertNotIn("Done one", it)
        self.assertIn("[outside]", it)
        self.assertTrue(form._BLANK.search(it))


# ---------------------------------------------------------------- I5: CA5
class CheckpointStepFiles(Repo):
    def test_I5_a_checkpoint_commits_the_steps_files_not_the_uncommitted_kit_install(self):
        ex = os.path.join(self.d, ".git", "info", "exclude")
        Path(ex).write_text(Path(ex).read_text().replace(".kit/\n", ""))     # the install is there, not committed, not ignored
        self.g("checkout", "-q", "-b", "s1")
        self.put("calc.py", "def add(a, b):\n    return b + a\n", commit=False)
        self.put("notes/new.md", "the step's new file\n", commit=False)
        r = self.run_("kit.py", "checkpoint", "--message", "t")
        files = self.g("show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(sorted(files), ["calc.py", "notes/new.md"], r.stdout + r.stderr)
        self.assertTrue(self.g("status", "--porcelain", "--", ".kit/").stdout.strip(), "the install stays, untouched")

    def test_stress_I5_a_project_that_committed_its_kit_keeps_its_new_kit_files_in_the_checkpoint(self):
        ex = os.path.join(self.d, ".git", "info", "exclude")
        Path(ex).write_text(Path(ex).read_text().replace(".kit/\n", ""))
        self.g("add", ".kit/config.json")
        self.g("commit", "-qm", "the kit's config, committed")
        self.g("checkout", "-q", "-b", "s2")
        self.put(".kit/new_helper.py", "x = 1\n", commit=False)
        self.run_("kit.py", "checkpoint", "--message", "t")
        files = self.g("show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertIn(".kit/new_helper.py", files)


# ---------------------------------------------------------------- I6: DG1
GREEN = suite_lines.head("PASS", "tests/test_a.py", " (2 tests, 0.1 s)") + "\nSUMMARY: 1 passed, 0 failed, 0 unchanged since they passed (1 s)\n"


class OneGatePerChange(Temp):
    def setUp(self):
        super().setUp()
        self.w = repo_with_origin(self.t)
        self.base = git(self.w, "rev-parse", "HEAD").stdout.strip()
        Path(self.w, "b.txt").write_text("b\n")
        git(self.w, "add", "b.txt")
        git(self.w, "commit", "-q", "-m", "the step")

    def land_gate(self, base=None):
        from kitcore import landing
        mark = os.path.join(self.t, "ran")
        with mock.patch.object(landing, "kit_cfg", lambda: {"land_suites": "touch %s; echo 'SUMMARY: 1 passed, 0 failed'" % mark}), \
                mock.patch.object(landing, "new_suites", lambda w, b: []):
            refused, notes = landing.suites_gate(self.w, base or self.base, {}, "x")
        return refused, notes, os.path.exists(mark)

    def test_I6_land_after_done_on_the_same_tree_does_not_run_the_suites_again(self):
        from kitcore import landing
        self.assertTrue(landing.gate_record(self.w, self.base, GREEN))
        refused, notes, ran = self.land_gate()
        self.assertEqual(refused, "")
        self.assertFalse(ran, "the suites ran a second time on the very tree done checked")
        self.assertTrue(any("not run again" in n for n in notes), notes)

    def test_stress_I6_another_tree_another_trunk_or_a_red_done_runs_them(self):
        from kitcore import landing
        self.assertTrue(landing.gate_record(self.w, self.base, GREEN))
        self.assertTrue(self.land_gate(base="0" * 40)[2], "a trunk that moved: the suites run")
        Path(self.w, "c.txt").write_text("c\n")
        git(self.w, "add", "c.txt")
        git(self.w, "commit", "-q", "-m", "after done")
        self.assertTrue(self.land_gate()[2], "a tree done never saw: the suites run")
        red = suite_lines.head("FAIL", "tests/test_a.py") + "\nSUMMARY: 0 passed, 1 failed\n"
        self.assertFalse(landing.gate_record(self.w, self.base, red))
        Path(self.w, "a.txt").write_text("dirty\n")
        self.assertFalse(landing.gate_record(self.w, self.base, GREEN), "work not committed is not the tree land merges")


# ---------------------------------------------------------------- I1 (D10): function-level selection from the traces
class FunctionLevel(Temp):
    def repo(self):
        w = repo_with_origin(self.t)
        Path(w, "mod.py").write_text("A = 1\n\n\ndef f():\n    return 1\n\n\ndef g():\n    return 2\n")
        git(w, "add", "mod.py")
        git(w, "commit", "-q", "-m", "mod")
        return w, git(w, "rev-parse", "HEAD").stdout.strip()

    def test_I1_a_one_function_change_picks_only_the_suites_whose_trace_ran_it(self):
        w, base = self.repo()
        Path(w, "mod.py").write_text("A = 1\n\n\ndef f():\n    return 1\n\n\ndef g():\n    return 3\n")
        fns = rat.changed_fns(base, w)
        self.assertEqual(fns, {"mod.py": {"g"}})
        memo = {"tests/test_f.py": {"deps": {"files": ["mod.py"], "fns": {"mod.py": ["", "f"]}, "lists": []}},
                "tests/test_g.py": {"deps": {"files": ["mod.py"], "fns": {"mod.py": ["", "g"]}, "lists": []}}}
        self.assertEqual(rat.why_since(memo, "tests/test_f.py", ["mod.py"], fns), "")
        self.assertTrue(rat.why_since(memo, "tests/test_g.py", ["mod.py"], fns))

    def test_stress_I1_blank_lines_and_a_new_constant_are_not_a_module_wide_change(self):
        w, base = self.repo()
        Path(w, "mod.py").write_text("A = 1\nNEW = 2\n\n\n# a note\n\ndef f():\n    return 1\n\n\ndef g():\n    return 2\n\n\n"
                                     "def h():\n    return NEW\n")
        self.assertEqual(rat.changed_fns(base, w), {"mod.py": {"NEW", "h"}})
        Path(w, "mod.py").write_text("import os\nA = 1\n\n\ndef f():\n    return 1\n\n\ndef g():\n    return 2\n")
        self.assertEqual(rat.changed_fns(base, w), {"mod.py": {""}}, "real top-level code is every importer's")

    def test_stress_I1_a_fresh_worktree_borrows_the_main_checkouts_trace_never_its_pass(self):
        w, _ = self.repo()
        os.makedirs(os.path.join(w, ".kit", "run"))
        Path(w, ".kit", "run", "tests.json").write_text(json.dumps({"tests/test_g.py": {"deps": {"files": ["mod.py"]},
                                                                                        "stamps": {"x": "1"}}}))
        wt = os.path.join(self.t, "wt")
        git(w, "worktree", "add", "-q", "--detach", wt, "HEAD")
        got = rat.main_checkout_memo(wt)
        self.assertEqual(list(got), ["tests/test_g.py"])
        self.assertEqual(rat.main_checkout_memo(w), {}, "the main checkout borrows from no one")


class FlakyStillRuns(Temp):
    def test_stress_I2_a_known_flaky_suite_is_still_run_and_a_pass_is_a_pass(self):
        w = repo_with_origin(self.t)
        a = rat.Flaky(w, {}, self.t)
        a.claim("tests/test_k.py", "S-first")
        Path(self.t, "count").write_text("5")                    # passes now
        res, text = run_one("tests/test_k.py", flaky_suite(self.t), rat.Flaky(w, {}, self.t), GreenMain())
        self.assertEqual(res[0][1], True, "never skipped: it ran and passed")
        self.assertEqual(suite_lines.parse(text)["passed"], ["tests/test_k.py"])


# ---------------------------------------------------------------- I9 [goal]: on this repo
class GoalOnThisRepo(unittest.TestCase):
    def test_I9_goal_a_one_function_change_here_is_matched_by_function(self):
        """This repo, as it is: a change inside steps.trains_close is that function, not every steps.py reader."""
        w = tempfile.mkdtemp(prefix="kit-mb-goal-")
        self.addCleanup(__import__("shutil").rmtree, w, True)
        wt = os.path.join(w, "t")
        self.assertEqual(git(str(ROOT), "worktree", "add", "-q", "--detach", wt, "HEAD").returncode, 0)
        self.addCleanup(git, str(ROOT), "worktree", "remove", "--force", wt)
        f = os.path.join(wt, "kit", "kitcore", "steps.py")
        text = Path(f).read_text()
        Path(f).write_text(text.replace('    t = _norm_train(train)\n    posts = _all_posts(db_path)\n    if not posts and',
                                        '    t = _norm_train(train)  # goal probe\n    posts = _all_posts(db_path)\n    if not posts and', 1))
        self.assertEqual(rat.changed_fns("HEAD", wt), {"kit/kitcore/steps.py": {"trains_close"}})

    def test_stress_I9_goal_the_real_traces_name_far_fewer_suites_than_import_the_module(self):
        memo = rat.main_checkout_memo(str(ROOT)) or rat._read_json(rat.MEMO)
        importers = rat.traced_into("kit/kitcore/steps.py", memo)
        if len(importers) < rat.WARM_TRACES:
            self.skipTest("not checked here: no traces of this repo's suites in this clone")
        ran = [k for k in importers if rat.why_since(memo, k, ["kit/kitcore/steps.py"], {"kit/kitcore/steps.py": {"trains_close"}})]
        self.assertLess(len(ran), len(importers) // 2, (len(ran), len(importers)))


if __name__ == "__main__":
    unittest.main()
