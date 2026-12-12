"""DL1 (the owner, 2026-12-12: "There was literally discussion about done running relevant tests, part applying general
fixing, and then automatically running land that tests only what changed between the two"): done runs the suites the
change reaches on the branch merged with the trunk, a red one is NOT READY and named; an OK lands by itself; land
reruns only what changed since done and names what it reused; D18 says so. With its two pieces: LQ2 (the land queue
puts red-on-main fixes first, a narrower landing path, stale red posts not ready) and D33 (one form for his order)."""
import io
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
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
sys.path.insert(0, str(ROOT / "scripts"))
from test_landing import Repo  # noqa: E402
from kitcore import suite_lines, owner_order  # noqa: E402
from kitcore import welcome  # noqa: E402


def _ledger():
    import ledger
    return ledger


def _install():
    import importlib.util
    spec = importlib.util.spec_from_file_location("install_dl1", str(ROOT / "install.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# a "runner" for the merged tree: red only when the branch's file and the trunk's new file are both there
BOTH_RED = ("if [ -f mine.txt ] && [ -f theirs.txt ]; then echo '  FAIL tests/test_both.py'; exit 1; fi; "
            "echo 'SUMMARY: 1 passed, 0 failed, 0 unchanged since they passed (0 s)'")


class DoneRunsMergedSuites(Repo):
    """I1: done runs the reached suites on the branch merged with the trunk; a red one is NOT READY, named."""

    def gate(self):
        from kitcore import _done, landing
        with mock.patch.object(landing, "kit_cfg", lambda: {"land_suites": BOTH_RED}):
            return _done.suites_green({"branch": "s1"}, "s1", self.d)

    def branch_and_moved_trunk(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("mine.txt", "mine\n")
        self.g("push", "-q", "origin", "s1")
        other = self.clone("o")
        self.put("theirs.txt", "theirs\n", d=other)
        self.g("push", "-q", "origin", "main", d=other)
        self.g("fetch", "-q", "origin")

    def test_I1_done_runs_the_suites_by_default_and_install_turns_an_old_off_on(self):
        from kitcore import _done
        self.assertTrue(_done.runs_suites({}))                                   # no setting: on (DL1)
        self.assertTrue(_done.runs_suites({"kit": {}}))
        self.assertFalse(_done.runs_suites({"kit": {"done_runs_suites": False}}))
        inst = _install()
        self.assertIs(inst.DEFAULT_KIT["done_runs_suites"], True)
        k, said = {"done_runs_suites": False}, []
        inst.migrate_config(self.t, k, out=said.append)                         # D13's old off, turned on once (D35)
        self.assertIs(k["done_runs_suites"], True)
        self.assertTrue(any("done_runs_suites" in x for x in said), said)
        cfg = json.loads((ROOT / ".kit" / "config.json").read_text())
        self.assertTrue(_done.runs_suites(cfg))                                  # this repo's own config

    def test_stress_I1_a_suite_red_only_on_the_merged_tree_is_not_ready_and_named(self):
        self.branch_and_moved_trunk()
        said = self.gate()
        self.assertTrue(said)                                                   # refused, the branch alone is green
        self.assertIn("s1", said)
        self.assertIn("tests/test_both.py", said)                               # the suite, named

    def test_stress_I1_a_set_false_is_kept_by_install(self):
        k = {"done_runs_suites": False, "done_runs_suites_set": True}
        _install().migrate_config(self.t, k, out=lambda *_: None)
        self.assertIs(k["done_runs_suites"], False)

    def test_I1_the_branch_alone_green_passes(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("mine.txt", "mine\n")
        self.g("push", "-q", "origin", "s1")
        self.assertEqual(self.gate(), "")


class DoneLandsItself(Repo):
    """I2: an OK done pushes and lands in the same call, and done's answer holds land's (the session waits for it)."""

    def call(self, landed):
        from kitcore import _done, landing
        calls = []
        with mock.patch.dict(os.environ, {"KIT_DONE_LAND": "1"}), \
                mock.patch.object(landing, "land", lambda pid: calls.append(pid) or landed):
            return _done.land_after_done("s1", self.d), calls

    def test_I2_an_ok_done_lands_and_says_lands_answer(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("new.txt", "work\n")
        said, calls = self.call((0, "land s1: landed at abc1234"))
        self.assertEqual(calls, ["s1"])
        self.assertIn("landed at abc1234", said)

    def test_stress_I2_a_refused_land_is_said_as_it_is(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("new.txt", "work\n")
        said, calls = self.call((1, "land s1: NOT LANDED: suite(s) its changes touch fail on the merged tree"))
        self.assertEqual(calls, ["s1"])
        self.assertIn("NOT LANDED", said)
        self.put("calc.py", "changed\n", commit=False)                          # work not committed: no land at all
        said, calls = self.call((0, "landed"))
        self.assertEqual(calls, [])
        self.assertIn("committed", said)                                        # it says why: nothing committed


RUN = ("[PASS] tests/test_c.py (1 tests, 0.1 s)\n" + "=" * 60 + "\n"
       "SUMMARY: 1 passed, 0 failed, 2 unchanged since they passed (1 s)\n" +
       suite_lines.list_line("REUSED", "tests/test_a.py", suite_lines.REUSED_WHY) + "\n" +
       suite_lines.list_line("REUSED", "tests/test_b.py", suite_lines.REUSED_WHY) + "\n")


class LandReusesDone(unittest.TestCase):
    """I3: land reruns only what changed since done (D22) and names each suite it did not run again."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("rat_dl1", str(ROOT / "scripts" / "run_all_tests.py"))
        self.R = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.R)

    def listing(self, picks, since=True):
        """The runner's --list on these picks: {suite: '' reused | why it runs | None not reached}."""
        out = io.StringIO()
        suites = [(n, ["true"]) for n in picks]
        with mock.patch.object(self.R, "suites", lambda: suites), \
                mock.patch.object(self.R, "pick_since", lambda memo, n, *a, **k: picks[n]), \
                mock.patch.object(self.R, "why", lambda memo, n, files: picks[n]), \
                mock.patch.object(self.R, "load_memo", lambda: {}), mock.patch("sys.stdout", out):
            self.R.main(["--list"] + (["--since", "HEAD"] if since else []))
        return out.getvalue()

    def test_I3_the_runner_names_each_reused_suite_and_land_says_them(self):
        text = self.listing({"tests/test_a.py": "", "tests/test_b.py": "changed: kit/x.py", "tests/test_c.py": None})
        v = suite_lines.parse(text)
        self.assertEqual(v["reused"], ["tests/test_a.py"])                       # reached, passed on these files
        self.assertNotIn("test_c", text)                                         # not reached: not said at all
        from kitcore import landing
        notes = landing.reused_notes(suite_lines.parse(RUN))
        self.assertEqual(len(notes), 1)
        for suite in ("tests/test_a.py", "tests/test_b.py"):                   # each reused suite named, under D22
            self.assertIn(suite, notes[0])
        self.assertIn("D22", notes[0])

    def test_stress_I3_land_reads_the_reused_lines_from_the_runner_it_ran(self):
        from kitcore import landing
        with tempfile.TemporaryDirectory() as w:
            subprocess.run(["git", "init", "-q", w], check=True)
            for k, v in (("user.name", "t"), ("user.email", "t@t")):
                subprocess.run(["git", "-C", w, "config", k, v], check=True)
            Path(w, "a.txt").write_text("a\n")
            subprocess.run(["git", "-C", w, "add", "-A"], check=True)
            subprocess.run(["git", "-C", w, "commit", "-qm", "a"], check=True)
            base = subprocess.run(["git", "-C", w, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
            Path(w, "run.txt").write_text(RUN)
            with mock.patch.object(landing, "kit_cfg", lambda: {"land_suites": "cat run.txt"}), \
                    mock.patch.object(landing, "gate_seen", lambda *a: None), mock.patch("sys.stdout", io.StringIO()):
                refused, notes = landing.suites_gate(w, base, {}, "s1", out=[])
        self.assertEqual(refused, "")
        self.assertTrue(any("D22" in n and "tests/test_b.py" in n for n in notes), notes)

    def test_I7_outside_no_record_of_dones_run_here_reuses_nothing(self):
        # land in another container: no pass recorded there; the reached suite runs and nothing is called reused
        text = self.listing({"tests/test_a.py": "never passed here; it names kit/x.py"})
        self.assertEqual(suite_lines.parse(text)["reused"], [])
        self.assertIn("never passed here", text)

    def test_stress_I7_a_plain_run_lists_no_reused_lines(self):
        text = self.listing({"tests/test_a.py": "", "tests/test_b.py": "changed: kit/x.py"}, since=False)
        self.assertEqual(suite_lines.parse(text)["reused"], [])


class D18Says(unittest.TestCase):
    """I4: the ledger's D18 is this rule (EM5: one rule per topic), and its check names tests that exist."""

    def entry(self):
        """D18 as the kit reads it (FT1, D21: its check, never its words, which any rewording changes)."""
        led = _ledger()
        return led.resolve(led.load_entries(welcome._resolve_memory_dir(repo_root=str(ROOT))), "D18")

    def test_I4_d18_says_done_runs_the_merged_suites_and_land_reruns_what_changed(self):
        e = self.entry()
        self.assertEqual((e["kind"], e["status"]), ("decision", "active"))
        named = [x.strip() for x in e["enforced_by"].split(";")]
        for cls in (DoneRunsMergedSuites, LandReusesDone):                      # its check is this file's two cases
            self.assertIn("test:tests/test_dl1_done_land.py::%s" % cls.__name__, named)
        self.assertTrue(e["quote"].strip())                                     # his words are on it

    def test_stress_I4_every_test_d18_names_exists(self):
        tests = [x.strip()[len("test:"):] for x in self.entry()["enforced_by"].split(";") if x.strip().startswith("test:")]
        self.assertGreaterEqual(len(tests), 2)
        for t in tests:
            path, _, name = t.partition("::")
            src = (ROOT / path).read_text()
            for part in name.split("."):
                self.assertTrue(("class %s(" % part) in src or ("def %s(" % part) in src, t)
        import ast
        from kitcore import resume_cmd
        tree = ast.parse(Path(resume_cmd.__file__).read_text())
        lines = [n.elts for n in ast.walk(tree) if isinstance(n, ast.List) and any(
            isinstance(x, ast.Constant) and x.value == "## Your tests" for x in n.elts)]
        self.assertEqual(len(lines), 1)                                          # the part's "Your tests" lines
        said = " ".join(ast.literal_eval(x) for x in lines[0] if isinstance(x, (ast.Constant, ast.BinOp)))
        self.assertIn("kit.py done", said)                                       # done runs them, under D18
        self.assertIn("D18", said)


class LandQueue(unittest.TestCase):
    """I5 (LQ2): red-on-main fixes first, a narrower landing path, stale red posts not ready."""

    def test_I5_a_red_fix_ranks_above_a_landing_path_change(self):
        from kitcore import _done
        rows = [{"post": "a-path", "landed": ""}, {"post": "b-plain", "landed": ""}, {"post": "c-red", "landed": ""}]
        files = {"a-path": ["scripts/run_all_tests.py"], "b-plain": ["docs/x.md"], "c-red": ["tests/test_red.py"]}
        fns = {"a-path": {"scripts/run_all_tests.py": {"why_since"}}}
        for r in rows:
            r["rank"], r["first"] = _done.rank(r["post"], files[r["post"]], {"test_red": ["p"]}, fns.get(r["post"]))
        self.assertEqual([r["post"] for r in _done.land_order(rows)], ["c-red", "a-path", "b-plain"])

    def test_stress_I5_a_docstring_edit_in_the_runner_is_no_landing_path_change(self):
        from kitcore import _done
        with tempfile.TemporaryDirectory() as d:
            g = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),  # noqa: E731
                                          check=True, capture_output=True, text=True)
            g("init", "-q", "-b", "main")
            os.makedirs(os.path.join(d, "scripts"))
            src = '"""the runner."""\n\n\ndef pick_since(x):\n    return x\n\n\ndef usage_text():\n    return "a"\n'
            Path(d, "scripts", "run_all_tests.py").write_text(src)
            g("add", "-A")
            g("commit", "-qm", "base")
            g("checkout", "-q", "-b", "words")
            Path(d, "scripts", "run_all_tests.py").write_text(src.replace('"a"', '"b"').replace("the runner", "The runner"))
            g("commit", "-qam", "words")
            f = "scripts/run_all_tests.py"
            fns = _done.changed_functions(d, "main", "words", f)
            self.assertEqual(fns, {"usage_text"})
            self.assertEqual(_done.unblocks("x", [f], {}, {f: fns}), "")          # not how land selects suites
            g("checkout", "-q", "-b", "select", "main")
            Path(d, "scripts", "run_all_tests.py").write_text(src.replace("return x", "return not x"))
            g("commit", "-qam", "select")
            fns = _done.changed_functions(d, "main", "select", f)
            self.assertIn("pick_since", _done.unblocks("x", [f], {}, {f: fns}))

    def test_I5_a_red_post_whose_suite_is_green_on_main_is_not_a_fix(self):
        from kitcore import _done
        p = {"title": "Red on main: tests/test_red.py", "red_on_main": "tests/test_red.py"}
        self.assertTrue(_done.stale_red(p, {"tests/test_red.py"}, str(ROOT), git=False))   # green on main: stale
        self.assertEqual(_done.stale_red(p, set(), str(ROOT), git=False), "")
        self.assertEqual(_done.stale_red({"title": "Something else"}, {"tests/test_red.py"}, str(ROOT), git=False), "")
        p["created_at"] = "2026-12-04T11:10:47Z"                                 # a pass on the trunk after it was filed
        self.assertTrue(_done.stale_red(p, {"tests/test_red.py": "2026-12-09T01:31:28-05:00"}, str(ROOT), git=False))
        # a pass from before it was filed is the green it broke, not a fix
        self.assertEqual(_done.stale_red(p, {"tests/test_red.py": "2026-12-04T06:00:00-05:00"}, str(ROOT), git=False), "")

    def test_stress_I5_a_red_post_for_a_suite_gone_from_the_trunk_is_not_a_fix(self):
        from kitcore import _done
        p = {"red_on_main": "tests/test_no_such_suite_dl1.py"}
        self.assertIn("tests/test_no_such_suite_dl1.py", _done.stale_red(p, set(), str(ROOT), git=True))
        here = {"red_on_main": "tests/test_landing_order.py"}
        self.assertEqual(_done.stale_red(here, set(), str(ROOT), git=True), "")


class GuardOneForm(unittest.TestCase):
    """I6 (D33): one form for his order: `--said`, one minimum, one record, the guard and the kit commands alike."""

    def run_guard(self, typed, command):
        import guard_rules
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        tp = os.path.join(d, "t.jsonl")
        Path(tp).write_text(json.dumps({"type": "user", "message": {"role": "user", "content": typed}}) + "\n")
        data = {"tool_name": "Bash", "tool_input": {"command": command}, "transcript_path": tp, "session_id": "s1", "cwd": d}
        err = io.StringIO()
        with mock.patch.object(guard_rules, "project_dir", return_value=d), mock.patch("sys.stderr", err), \
                mock.patch("sys.stdout", io.StringIO()), mock.patch.object(guard_rules, "capacity_refusal", return_value=None), \
                mock.patch.object(guard_rules, "long_call_refusal", return_value=None):
            rc = guard_rules.bash_main(data, True)
        rec = Path(d, ".kit", "run", "owner-asked.jsonl")
        return rc, err.getvalue(), (rec.read_text().splitlines() if rec.exists() else [])

    def test_I6_guard_takes_said_from_the_hook_entry(self):
        typed = "please delete the branches already in main"
        rc, err, rec = self.run_guard(typed, 'git push origin --delete cl1 # --said "delete the branches already in main"')
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(rec[0])["said"], "delete the branches already in main")

    def test_stress_I6_the_old_form_is_refused_and_names_the_one_form(self):
        typed = "please delete the branches already in main"
        rc, err, rec = self.run_guard(typed, "git push origin --delete cl1 # owner said: delete the branches already in main")
        self.assertEqual((rc, rec), (2, []))
        self.assertIn("D33", err)                                                # refused, naming the one form's rule
        rc, err, rec = self.run_guard("something else entirely, nothing of it", 'git push origin --delete cl1 # --said "delete the branches already in main"')
        self.assertEqual((rc, rec), (2, []))                                     # words he did not type

    def test_I6_words_are_read_the_same_in_every_form(self):
        merge, drop = "merge everything now", "drop the x branch now"            # his words, read back whole
        self.assertEqual(owner_order.words('kit.py land --all --said "%s"' % merge), merge)
        self.assertEqual(owner_order.words("git branch -D x # --said '%s'" % drop), drop)
        self.assertEqual(owner_order.words("git branch -D x # --said %s" % drop), drop)
        self.assertEqual(owner_order.words("kit.py claim _orchestrator --said=takeover"), "takeover")
        self.assertIsNone(owner_order.words("git branch -D x"))
        self.assertEqual(owner_order.refusal(merge), "")
        self.assertIn("12", owner_order.refusal("yes do it"))                   # refused, naming the minimum

    def test_stress_I6_a_kit_command_takes_the_same_minimum_and_record(self):
        from kitcore import cli_main
        with tempfile.TemporaryDirectory() as d:
            a = type("A", (), {"cmd": "land", "said": "yes do it"})()
            self.assertIn("12", cli_main._said_refused(a, d))
            self.assertFalse(Path(d, ".kit", "run", "owner-asked.jsonl").exists())
            a.said = "merge everything that is ready"
            self.assertEqual(cli_main._said_refused(a, d), "")
            row = json.loads(Path(d, ".kit", "run", "owner-asked.jsonl").read_text().splitlines()[0])
            self.assertEqual((row["guard"], row["said"]), ("kit.py land", "merge everything that is ready"))


KITPY = ("import os, sys\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nfrom kitcore import landing\n"
         "open(os.path.join(os.environ['KIT_REPO_ROOT'], 'out.txt'), 'w').write(' '.join(sys.argv[1:]) + ' ' + landing.go())\n")
LANDING = "def go():\n    from kitcore import newmod\n    return newmod.X\n"


class MergedKit(unittest.TestCase):
    """I8, I9 (D34, the owner 2026-12-12: "Done and land both run kit from merged tree"): land and done re-run with the
    merged tree's kit; a crash of that kit is NOT LANDED / NOT READY, never a success."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        self.g("init", "-q", "-b", "main")
        self.put(".kit/kit.py", KITPY)
        self.put(".kit/kitcore/__init__.py", "")
        self.put(".kit/kitcore/landing.py", LANDING)            # the trunk's kit lacks kitcore/newmod.py
        self.g("add", "-A")
        self.g("commit", "-qm", "trunk")

    def g(self, *a):
        return subprocess.run(["git", "-C", self.d, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),
                              capture_output=True, text=True)

    def put(self, rel, text):
        os.makedirs(os.path.dirname(os.path.join(self.d, rel)), exist_ok=True)
        Path(self.d, rel).write_text(text)

    def branch(self, name, newmod):
        self.g("checkout", "-q", "-b", name, "main")
        self.put(".kit/kitcore/newmod.py", newmod)
        self.g("add", "-A")
        self.g("commit", "-qm", name)
        tip = self.g("rev-parse", "HEAD").stdout.strip()
        self.g("checkout", "-q", "main")                        # land is started from the trunk checkout
        return tip

    def run_it(self, tip, word="NOT LANDED"):
        from kitcore import merged_kit
        said = []
        env = {k: v for k, v in os.environ.items() if k not in (merged_kit.ENV, merged_kit.ROOT_ENV)}
        with mock.patch.dict(os.environ, env, clear=True):
            got = merged_kit.run(["land", "s1"], self.d, "main", tip, word=word, say=said.append)
        return got, said

    def test_I8_a_module_only_the_branch_has_runs_from_the_merged_kit(self):
        x = "landed from the merged kit"
        tip = self.branch("s1", "X = %r\n" % x)
        got, said = self.run_it(tip)
        self.assertEqual(got, (0, "merged"), said)
        self.assertEqual(Path(self.d, "out.txt").read_text(), "land s1 " + x)   # the branch's module ran, on this repo
        self.assertTrue(any(tip[:9] in ln and "D34" in ln for ln in said), said)  # it says which kit it ran

    def test_stress_I8_the_same_kit_or_a_conflict_runs_here(self):
        from kitcore import merged_kit
        here = self.g("rev-parse", "HEAD").stdout.strip()
        self.assertIsNone(self.run_it(here)[0])                 # the kit running is the merged one: no re-run
        self.put(".kit/kitcore/landing.py", "def go():\n    return 'trunk'\n")
        self.g("commit", "-qam", "trunk moves")
        self.g("checkout", "-q", "-b", "s2", "HEAD~1")
        self.put(".kit/kitcore/landing.py", "def go():\n    return 'branch'\n")
        self.g("commit", "-qam", "conflict")
        tip = self.g("rev-parse", "HEAD").stdout.strip()
        self.g("checkout", "-q", "main")
        self.assertEqual(merged_kit.merged_tree(self.d, "main", tip), "")
        self.assertIsNone(self.run_it(tip)[0])                  # land says the conflict itself
        with mock.patch.dict(os.environ, {merged_kit.ENV: "x"}):
            self.assertIsNone(merged_kit.run(["land", "s1"], self.d, "main", tip))   # never re-run twice

    def test_I9_a_broken_import_in_the_merged_kit_is_not_landed(self):
        tip = self.branch("s1", "X = (\n")
        got, said = self.run_it(tip)
        self.assertEqual(got, (1, "crashed"))
        self.assertTrue(any("NOT LANDED" in x and "SyntaxError" in x for x in said), said)
        self.assertEqual(Path(self.d, "out.txt").read_text() if Path(self.d, "out.txt").exists() else "", "")   # it wrote nothing

    def test_stress_I9_a_crash_of_this_checkouts_kit_is_not_landed_either(self):
        from kitcore import board_facts, guide
        class Broken:
            @staticmethod
            def main(args):
                raise ImportError("No module named 'kitcore.loop_guard'")
        with mock.patch.object(guide, "_landing_mod", lambda need=None: Broken):
            rc, txt = board_facts._landing("land", "s1")
        self.assertEqual(rc, 1)
        self.assertIn("NOT LANDED", txt)
        self.assertIn("loop_guard", txt)
        from kitcore import merged_kit
        self.assertTrue(merged_kit.crashed(1, "Traceback (most recent call last):\n  ImportError"))
        self.assertFalse(merged_kit.crashed(1, "land s1: NOT LANDED: a suite"))


if __name__ == "__main__":
    unittest.main()
