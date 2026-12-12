"""N6/D10 (the owner, 2026-12-10: "shouldn't priority be on what stops anything from merging or causes loops first ?"):
`run_all_tests.py --since` matches the functions a suite's trace ran, not whole files, and a fresh worktree borrows the
main checkout's traces; the run says how many it picked by reading their code.

Run via: python3 -m unittest tests.test_n6_function_level -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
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
