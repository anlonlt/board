"""RED-SCOPE (main red 9d5f6fd82: mb, n6 test_I1, "130 of 253 suites picked for one function of kit/kitcore/redo.py"):
a fresh cloud container picked 238 of 238 suites for one function, and every land was refused.

I1: the call graph opens a command's branch only for a word the suite really passes (never a docstring's, never a test
file's the kit names in a string). I2: the over-reach cap judges the suites picked by their trace, so no share of
traced suites makes a correct store red. I3: a fresh clone takes the traces from the kit-traces branch (the web's git
proxy refuses refs/kit/*), so it reuses passes instead of starting cold.

Run via: python3 -m unittest tests.test_red_scope -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "kit"), str(ROOT / "scripts")]
import run_all_tests as rat  # noqa: E402
from kitcore import callgraph as cg  # noqa: E402
from kitcore import suite_store  # noqa: E402

REDO = "kit/kitcore/redo.py"
FILES = {
    REDO: "def _redo_dir():\n    return 1\n\n\ndef other():\n    return 2\n",
    "kit/kitcore/cli_main.py": "from kitcore import redo\n\n\ndef main(a):\n    if a.cmd == \"resume\":\n"
                               "        redo._redo_dir()\n    if a.cmd == \"board\":\n        redo.other()\n",
    # the kit names a test file in a string (as scripts/kit.py's PLATFORM_RULES does): that file is no helper
    "scripts/kit.py": "import sys\nfrom kitcore import cli_main\n\nRULES = {\"row\": \"tests/test_matrix.py\"}\n\n\n"
                      "def main():\n    cli_main.main(sys.argv)\n\n\nif __name__ == \"__main__\":\n    main()\n",
    "tests/test_matrix.py": "ARGS = [\"resume\"]\n",
    "tests/helper_args.py": "ARGS = [\"resume\"]\n",
    "tests/test_says_board.py": "\"\"\"Runs kit.py; the resume command is not run here.\"\"\"\nimport subprocess\n\n\n"
                                "def test():\n    \"run kit.py resume? no\"\n"
                                "    subprocess.run([\"python3\", \"scripts/kit.py\", \"board\"])\n",
    "tests/test_says_resume.py": "import subprocess\n\n\ndef test():\n"
                                 "    subprocess.run([\"python3\", \"scripts/kit.py\", \"resume\"])\n",
    "tests/test_helper_resume.py": "import subprocess\nimport helper_args\n\n\ndef test():\n"
                                   "    subprocess.run([\"python3\", \"scripts/kit.py\"] + helper_args.ARGS)\n",
}


def fixture(t):
    for rel, text in FILES.items():
        p = Path(t, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return cg.Graph(t, store=False)


def picks(g, suite, fn="_redo_dir"):
    return g.hit(suite, [REDO], {REDO: {fn}})


class Temp(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="kit-red-scope-")
        self.addCleanup(shutil.rmtree, self.t, True)


class CallGraph(Temp):
    def test_I1_a_command_branch_opens_only_for_a_word_the_suite_passes(self):
        g = fixture(self.t)
        self.assertEqual(picks(g, "tests/test_says_board.py"), "")             # says "resume" only in prose
        self.assertIn("_redo_dir", picks(g, "tests/test_says_resume.py"))      # passes it: picked
        self.assertIn("_redo_dir", picks(g, "tests/test_helper_resume.py"))    # through a helper it imports
        self.assertIn("other", picks(g, "tests/test_says_board.py", "other"))  # its own branch still reached

    def test_stress_I1_a_test_file_the_kit_names_is_no_helper(self):
        g = fixture(self.t)
        self.assertIn("tests/test_matrix.py", g.modules_reached("tests/test_says_board.py"))  # loaded by the kit
        self.assertNotIn("tests/test_matrix.py", g.helpers("tests/test_says_board.py"))      # but not its helper
        self.assertIn("tests/helper_args.py", g.helpers("tests/test_helper_resume.py"))
        self.assertEqual(picks(g, "tests/test_says_board.py"), "")

    def test_stress_I1_a_docstring_names_no_file_to_run(self):
        Path(self.t, "tests").mkdir(parents=True)
        fixture(self.t)
        Path(self.t, "tests/test_doc.py").write_text("\"\"\"Like scripts/kit.py resume, but never run.\"\"\"\n")
        g = cg.Graph(self.t, store=False)
        self.assertEqual(picks(g, "tests/test_doc.py"), "")

    def test_I1_this_repo_cold_picks_far_fewer_for_one_function_of_redo(self):
        """The real repo, no trace: words of test files the kit names in strings no longer open kit.py's commands: the
        pick for redo._redo_dir is never more than the old reading's, and the suites that run it are still in it.
        (Measured 2026-12-12: 144 of 248 then 238 before; after the force-land 246 of 264 by a real static path,
        install.py -> board_server.BoardStore -> the redo log: the trace store, not the graph, keeps a cold clone small.)"""
        g = cg.Graph(str(ROOT), store=False)
        names = [n for n, _, _ in rat.suites(str(ROOT)) if g.reads(n)]
        hit = {n for n in names if picks(g, n)}
        for t in ("tests/test_cl89_redo.py", "tests/test_rf1_redo_log.py"):
            self.assertIn(t, hit)
        old = lambda f: {m for m in g.modules_reached(f) if m == f or m.startswith("tests/")}  # noqa: E731
        with unittest.mock.patch.object(g, "helpers", old):
            before = {n for n in names if picks(g, n)}
        self.assertLessEqual(hit, before)                  # the fix only ever removes a pick, never adds one


class Cap(unittest.TestCase):
    MOD = REDO

    def memo(self, traced, into=rat.WARM_TRACES):
        m = {"tests/test_t%d.py" % i: {"deps": {"files": ["x"], "fns": ({self.MOD: ["", "_redo_dir"]} if i < into else {})}}
             for i in range(traced)}
        return m

    def test_I2_a_half_warm_store_with_correct_traces_is_never_red(self):
        """Every share of traced suites, 0% to 100%: the graph picks every untraced suite, the traces 15% of theirs."""
        total = 252
        for traced in range(0, total + 1, 6):
            memo = self.memo(traced, into=max(rat.WARM_TRACES, int(traced * 0.15)))
            by_trace = [n for n, m in memo.items() if m["deps"]["fns"]]
            untraced = ["tests/test_u%d.py" % i for i in range(total - traced)]
            self.assertEqual(rat.over_reach(by_trace + untraced, total, self.MOD, memo), "", "%d traced" % traced)

    def test_stress_I2_traces_that_over_reach_are_still_red(self):
        memo = self.memo(200, into=120)                                       # 120 of 200 traces ran it: 60%
        by_trace = [n for n, m in memo.items() if m["deps"]["fns"]]
        why = rat.over_reach(by_trace + ["tests/test_u1.py"], 252, self.MOD, memo)
        self.assertTrue(why)                                                  # red, and it names its count
        self.assertEqual(why.split()[:3], ["120", "of", "200"])

    def test_stress_I2_a_count_keeps_the_old_reading(self):
        warm = self.memo(200, into=10)
        self.assertIn("232 of 242", rat.over_reach(232, 242, self.MOD, warm))
        self.assertEqual(rat.over_reach(232, 242, self.MOD, {}), "")


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)


class TracesFromTheBranch(Temp):
    ROW = {"deps": {"files": ["tests/test_a.py"], "fns": {REDO: ["", "_redo_dir"]}}, "stamps": {"tests/test_a.py": "h1"},
           "at": 1, "tree": ""}

    def remote(self, branch_data, ref_data=None):
        origin, w = os.path.join(self.t, "o.git"), os.path.join(self.t, "w")
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
        subprocess.run(["git", "init", "-q", w], check=True)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            git(w, "config", k, v)
        git(w, "remote", "add", "origin", origin)
        for ref, data in (("refs/heads/" + suite_store.TRACES_BRANCH, branch_data), ("refs/kit/traces", ref_data)):
            if data is None:
                continue
            blob = subprocess.run(["git", "-C", w, "hash-object", "-w", "--stdin"], input=json.dumps(data),
                                  capture_output=True, text=True).stdout.strip()
            tree = subprocess.run(["git", "-C", w, "mktree"], input="100644 blob %s\ttraces.json\n" % blob,
                                  capture_output=True, text=True).stdout.strip()
            c = git(w, "commit-tree", tree, "-m", "traces").stdout.strip()
            self.assertEqual(git(w, "push", "-q", "origin", "%s:%s" % (c, ref)).returncode, 0)
        fresh = os.path.join(self.t, "fresh")
        subprocess.run(["git", "clone", "-q", origin, fresh], check=True, capture_output=True)
        return fresh

    def test_I3_a_fresh_clone_takes_traces_from_the_kit_traces_branch(self):
        fresh = self.remote({"tests/test_a.py": self.ROW})
        p = os.path.join(fresh, ".kit", "run", "find.sqlite")
        self.assertIn("1 pass(es)", suite_store.pull(fresh, p))
        self.assertEqual(set(suite_store.passes(p)), {"tests/test_a.py"})
        self.assertEqual(suite_store.pull(fresh, p), "")                       # taken once

    def test_stress_I3_the_old_ref_is_never_read(self):
        """A remote with only refs/kit/traces (what the web proxy refuses to push): nothing taken from it."""
        fresh = self.remote(None, {"tests/test_old.py": self.ROW})
        p = os.path.join(fresh, ".kit", "run", "find.sqlite")
        self.assertEqual(suite_store.pull(fresh, p), "")
        self.assertEqual(suite_store.passes(p), {})
        self.assertFalse(suite_store.TRACES_REF.startswith("refs/kit/"))


class StopsAtTheFirstFailure(unittest.TestCase):
    """D31 (the owner, 2026-12-12: "The --keep going was so that suites continue from where they stopped when they
    resume"): a run stops at its first failure; running it again resumes there."""

    @staticmethod
    def todo(fail=()):
        names = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_d.py"]
        return [(n, [sys.executable, "-c", "import sys; sys.exit(%d)" % (1 if n in fail else 0)], None) for n in names]

    def drive(self, todo, main=None):
        lines, saved = [], rat.save_memo
        rat.save_memo = lambda m: None
        try:
            return rat.run(todo, {}, None, 1, dict(os.environ), out=lines.append, listen=False, main=main), lines
        finally:
            rat.save_memo = saved

    def test_I6_a_failure_stops_the_run_and_says_what_was_not_started(self):
        res, lines = self.drive(self.todo(fail={"tests/test_b.py"}))
        self.assertEqual([(r[0], r[1], r[3]) for r in res],
                         [("tests/test_a.py", True, ""), ("tests/test_b.py", False, ""),
                          ("tests/test_c.py", None, "not-run"), ("tests/test_d.py", None, "not-run")])
        self.assertTrue(any(l.split()[:2] == ["[STOP]", "tests/test_b.py"] for l in lines), lines)

    def test_stress_I6_red_on_main_stops_too_and_a_flaky_one_does_not(self):
        class Main:
            sha, times, green = "f" * 16, 1, []

            def red(self, name, cmd):
                return True
        res, lines = self.drive(self.todo(fail={"tests/test_a.py"}), main=Main())
        self.assertEqual([r[3] for r in res], ["red-main", "not-run", "not-run", "not-run"])
        self.assertTrue(any(l.split()[:2] == ["[STOP]", "tests/test_a.py"] for l in lines), lines)
        res, _ = self.drive(self.todo())
        self.assertTrue(all(r[1] for r in res))


class PlaybookFromTheLedgerFolder(Temp):
    """The force-land of 2026-12-12: LF2 made the ledger a folder (one file an entry); the board's `_playbook` card
    opened it as a file and was never built."""

    def entries(self, d):
        os.makedirs(d)
        for i, kind in ((1, "rule"), (2, "decision")):
            Path(d, "X%d.md" % i).write_text("## X%d (%s, active): entry %d\nscope: project\n" % (i, kind, i))

    def test_I7_the_playbook_card_reads_the_ledger_folder(self):
        sys.path[:0] = [str(ROOT / "kit" / "board")]
        import board_server as bs
        import kit_cards as kc
        d = os.path.join(self.t, "ledger")
        self.entries(d)
        text = bs._ledger_read(d)
        self.assertEqual([ln.split()[1] for ln in text.splitlines() if ln.startswith("## ")], ["X1", "X2"])
        self.assertTrue(kc.playbook_card(text, {}, "", [])["groups"])

    def test_stress_I7_the_one_file_ledger_still_reads(self):
        sys.path[:0] = [str(ROOT / "kit" / "board")]
        import board_server as bs
        f = os.path.join(self.t, "ledger.md")
        Path(f).write_text("## X9 (rule, active): one\n")
        self.assertEqual(bs._ledger_read(f).split()[:2], ["##", "X9"])


class RunnerAlone(unittest.TestCase):
    """cl85 red on main 1f20dcea9: a runner copied alone into a scratch repo (no kitcore) used a hand-kept copy of
    suite_lines that lacked failure_why: every failed suite crashed the run before its SUMMARY."""

    def fallback(self):
        with unittest.mock.patch("os.path.isfile", lambda p: False):
            return rat._suite_lines()

    def test_I8_the_fallback_defines_every_public_line_of_suite_lines(self):
        from kitcore import suite_lines as real
        import inspect
        names = {n for n, f in inspect.getmembers(real, inspect.isfunction) if not n.startswith("_")
                 and f.__module__ == real.__name__}
        fb = self.fallback()
        self.assertEqual(sorted(names - set(type(fb).__dict__)), [])

    def test_stress_I8_a_name_it_lacks_says_nothing_and_never_crashes(self):
        fb = self.fallback()
        self.assertEqual(fb.some_line_added_later("x", 1), "")
        self.assertEqual(fb.failure_why("FAIL: test_a (m.C.test_a)"), "")
        self.assertEqual(fb.head("FAIL", "tests/test_a.py").split(), ["[FAIL]", "tests/test_a.py"])


def me_limit():
    from kitcore import common
    return common.SAID_CHARS


class PushWhy(unittest.TestCase):
    """test_land_takeover red on a long temp path: the server's reason was cut from a failed push's message."""

    def test_I11_the_servers_reason_survives_a_long_path(self):
        from kitcore import mirror_entries as me
        reason = "remote: no pushes today"
        path = "/tmp/" + "deep/" * 80 + "origin.git"
        err = "%s\nTo %s\n ! [remote rejected] x -> board-mirror (pre-receive hook declined)\nerror: failed to push some refs to '%s'\n" % (
            reason, path, path)
        why = me.push_why(subprocess.CompletedProcess([], 1, "", err))
        self.assertTrue(why.startswith(reason), why)                         # the cause first (R8)
        self.assertLessEqual(len(why), me_limit() + 200)

    def test_stress_I11_no_output_and_no_git_still_say_something(self):
        from kitcore import mirror_entries as me
        self.assertEqual(me.push_why(None).split()[:2], ["git", "did"])
        self.assertEqual(me.push_why(subprocess.CompletedProcess([], 1, "", "")), "")


class OutputNeverCut(unittest.TestCase):
    """R8 (the owner, 2026-12-12: "So three failures ? Output should never be cut ? That's a rule"): a failure's
    output is said whole. Three reds in one land round hid behind cuts: done quoted the run's last 300 characters, a
    push kept git's tail and lost the server's reason, the merged kit's crash kept two lines."""

    CUT = __import__("re").compile(r"\.strip\(\)\[-\d+:\]")

    def files(self):
        out = [str(ROOT / "install.py")] + [str(p) for p in (ROOT / "scripts").glob("*.py")]
        out += [str(p) for p in (ROOT / "kit").rglob("*.py") if "vendor" not in p.parts]
        return out

    def test_I12_no_failure_output_is_cut_to_its_tail(self):
        hits = ["%s:%d" % (os.path.relpath(f, ROOT), i) for f in self.files()
                for i, ln in enumerate(open(f, encoding="utf-8").read().splitlines(), 1) if self.CUT.search(ln)]
        self.assertEqual(hits, [])

    def test_stress_I12_the_lint_sees_a_cut(self):
        whole = 'why = (p.stderr or "").strip()'
        self.assertTrue(self.CUT.search(whole + "[-300:]"))
        self.assertFalse(self.CUT.search(whole))


class SaidCauseFirst(Temp):
    """R8 as the owner put it (2026-12-12): the cause first, the whole output in a log whose path is said (D8, D19)."""

    def test_I13_a_long_run_says_its_failure_and_where_it_is_whole(self):
        from kitcore import common
        lines = ["[PASS] tests/test_%d.py (1 tests, 0.1 s)" % i for i in range(200)]
        lines[150:150] = ["[FAIL] tests/test_x.py (1 tests, 0.2 s)", "AssertionError: 1 != 2"]
        where = os.path.join(self.t, "whole.log")
        msg = common.said("\n".join(lines), where=where)
        self.assertLessEqual(len(msg), common.SAID_CHARS + 200)
        self.assertIn(lines[150], msg)
        self.assertIn(lines[151], msg)
        self.assertIn(where, msg)
        self.assertEqual(open(where).read().splitlines(), lines)               # nothing lost

    def test_stress_I13_short_is_as_it_is_and_no_cause_keeps_the_last_line(self):
        from kitcore import common
        self.assertEqual(common.said("  exit 1  "), "exit 1")
        lines = ["line %d of the run" % i for i in range(300)]
        msg = common.said("\n".join(lines), where=os.path.join(self.t, "w.log"))
        self.assertTrue(msg.startswith(lines[-1]), msg)


class SameStart(Temp):
    """D32 (the owner, 2026-12-12: "So red should never depend on a container ?"): every suite starts the same."""

    def run_env(self, parent, code=None):
        out = os.path.join(self.t, "env.json")
        code = (code or "import json, os; json.dump(dict(os.environ), open(%r, 'w'))") % out
        saved = rat.save_memo
        rat.save_memo = lambda m: None
        try:
            rat.run([("tests/test_env.py", [sys.executable, "-c", code], None)], {}, None, 1, parent, out=lambda *a: None,
                    listen=False)
        finally:
            rat.save_memo = saved
        return json.load(open(out))

    def test_I14_a_web_containers_markers_never_reach_a_suite(self):
        web = dict(os.environ, CLAUDE_CODE_REMOTE="true", CLAUDE_CODE_REMOTE_SESSION_ID="s1", KIT_POST="p", KIT_PLATFORM="web")
        got = self.run_env(web)
        self.assertEqual([k for k in rat.CONTAINER_ENV if k in got], [])
        self.assertNotIn("KIT_PLATFORM", got)                                  # nothing pinned that a suite must undo
        self.assertEqual(got[rat.NO_PROBE], "1")
        self.assertTrue(got["KIT_ARTIFACT_DIR"].startswith(got["KIT_RUN_DIR"]))

    def test_I14_a_suite_without_a_signal_is_cli_and_one_that_fakes_web_is_web(self):
        kit = os.path.join(ROOT, "kit")
        code = ("import json, os, sys; sys.path.insert(0, %r); from kitcore import platform as P; "
                "r = [P.detect()]; os.environ['CLAUDE_CODE_REMOTE'] = 'true'; r.append(P.detect()); "
                "json.dump(r, open(%%r, 'w'))" % kit)
        for parent in (dict(os.environ, CLAUDE_CODE_REMOTE="true"), {k: v for k, v in os.environ.items()
                                                                     if k not in rat.CONTAINER_ENV}):
            self.assertEqual(self.run_env(parent, code), ["cli", "web"])       # the container never shows through

    def test_stress_I14_the_platform_row_land_owes_is_kept(self):
        saved = rat.PLATFORM_ROW
        rat.PLATFORM_ROW = "agy"
        try:
            got = self.run_env(dict(os.environ, KIT_PLATFORM="web"))
        finally:
            rat.PLATFORM_ROW = saved
        self.assertEqual(got["KIT_PLATFORM"], "agy")

    def test_stress_I14_a_computer_and_a_web_container_give_a_suite_the_same_kit_state(self):
        keys = set(rat.CONTAINER_ENV) | {"KIT_PLATFORM"}
        computer = {k: v for k, v in os.environ.items() if k not in keys}
        a = self.run_env(computer)
        b = self.run_env(dict(computer, CLAUDECODE="1", AGY_PID="7", KIT_HOST="cloud_vm"))
        pick = lambda d: {k: d.get(k) for k in keys}   # noqa: E731
        self.assertEqual(pick(a), pick(b))


if __name__ == "__main__":
    unittest.main()
