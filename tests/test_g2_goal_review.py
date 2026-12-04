"""G2: the nine landed steps re-tested by the owner's goal (scripts/review/g2_goal_tests.py).

I1 runs every goal test on this repo's real data (the live board copy, origin/main's redo log, real merges in a
scratch clone, the real installer, this session's transcript). I2 feeds each verdict data where the goal is broken and
expects it to say so. I3: a fix step is made once. I4: the table prints again from one command.
"""
import glob
import importlib.util
import os
import subprocess
import sys
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "review", "g2_goal_tests.py")
STEPS = ["CL67", "CL72", "CL83", "CL85", "CL88", "CL89", "CL90", "CL91", "CL92"]
VERDICTS = {"works", "partly", "does not", "made it worse"}


def load():
    spec = importlib.util.spec_from_file_location("g2_goal_tests", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def suite_log():
    """The full run on main this repo keeps (.kit/run/g2/), or G2_SUITE_LOG: the suites are not rerun by a test."""
    env = os.environ.get("G2_SUITE_LOG")
    if env:
        return env
    logs = sorted(glob.glob(os.path.join(ROOT, ".kit", "run", "g2", "full_main.*.log")) +
                  glob.glob(os.path.join(ROOT, "scripts", "review", "g2", "full_main.*.log")), key=os.path.getmtime)
    return logs[-1] if logs else None


def allow(tool, ti):
    return 0, ""


class RealData(unittest.TestCase):
    world = rows = None

    @classmethod
    def setUpClass(cls):
        g = load()
        log = suite_log()
        if not log:
            raise unittest.SkipTest("no full run on main kept here: python3 scripts/review/g2_goal_tests.py makes one")
        cls.scratch = tempfile.mkdtemp(prefix="g2-test-")
        cls.addClassCleanup(shutil.rmtree, cls.scratch, True)    # CL52: a suite leaves nothing behind
        cls.world = g.World.real(log, cls.scratch)
        cls.rows = g.run_all(cls.world)

    def test_I1_nine_steps_each_tested_on_real_data(self):
        w = self.world
        self.assertGreaterEqual(len(w.posts), 100, "the live board copy is read")
        self.assertTrue(w.redo, "origin/main's redo log is read")
        self.assertTrue(w.merges, "real branches were merged")
        self.assertGreater(w.suites["ran"], 50, "the suites ran on main")
        self.assertEqual([r["step"] for r in self.rows], STEPS)
        for r in self.rows:
            self.assertIn(r["verdict"], VERDICTS, r)
            self.assertRegex(r["data"], r"\d", "%s: a verdict with its numbers" % r["step"])
            self.assertTrue(r["goal"] and r["test"], r)
            if r["verdict"] != "works":
                self.assertTrue(r["fix"], "%s fails its goal: it names the fix" % r["step"])
        if not w.calls:                                    # a container whose sessions made no ArtifactData call yet
            self.skipTest("no board call in this machine's transcripts: nothing of this session's to read")

class BrokenGoals(unittest.TestCase):
    def setUp(self):
        self.g = load()

    def one(self, fn, **kw):
        kw.setdefault("guard", allow)
        return getattr(self.g, fn)(self.g.World(**kw))

    def test_stress_I1_no_data_never_says_works(self):
        """The same nine tests with nothing to read: none may call a step working from an absence of data."""
        g = load()
        w = g.World(guard=allow)
        for r in g.run_all(w):
            self.assertNotEqual(r["verdict"], "works", r)

    def test_I2_a_card_in_a_refusal_fails_cl67(self):
        ok = self.one("goal_cl67", redo=[{"why": "the batch was refused: posts/cl92-x changed there"}])
        bad = self.one("goal_cl67", redo=[{"why": "the batch was refused: posts/_dashboard changed there"}])
        self.assertEqual(ok["verdict"], "works")
        self.assertEqual(bad["verdict"], "does not")

    def test_stress_I2_a_card_write_this_session_fails_cl67(self):
        call = {"session": "s", "action": "batch", "doc": None, "collection": None, "pinned": True, "out_dir": False,
                "refused": False, "input": {"writes": [{"op": "update", "doc_id": "_trains"}]}}
        self.assertEqual(self.one("goal_cl67", calls=[call])["verdict"], "does not")

    def test_I2_a_red_suite_with_no_step_fails_cl85(self):
        suites = {"ran": 80, "red": ["tests/test_x_red.py"], "ref": "abc", "finished": True}
        self.assertEqual(self.one("goal_cl85", suites=suites)["verdict"], "does not")
        posts = {"red-x": {"status": "planned", "task": "tests/test_x_red.py is red on main"}}
        self.assertEqual(self.one("goal_cl85", suites=suites, posts=posts, live={"red-x"})["verdict"], "works")

    def test_stress_I2_a_step_only_in_a_local_copy_does_not_count_for_cl85(self):
        """A red-on-main step a part wrote to its own board copy, never read from the live board: not a step."""
        suites = {"ran": 80, "red": ["tests/test_x_red.py"], "ref": "abc", "finished": True}
        posts = {"red-x": {"status": "planned", "task": "tests/test_x_red.py is red on main"}}
        self.assertEqual(self.one("goal_cl85", suites=suites, posts=posts, live=set())["verdict"], "does not")

    def test_I2_a_cause_twice_without_its_step_fails_cl89(self):
        rows = [{"fault": "the kit", "kind": "relaunch", "why": "ended"}] * 2
        self.assertEqual(self.one("goal_cl89", redo=rows)["verdict"], "does not")
        made = self.one("goal_cl89", redo=rows, designed=[{"cause": "the kit: relaunch", "post": "rd-x"}],
                        posts={"rd-x": {}})
        self.assertEqual(made["verdict"], "works")

    def test_stress_I2_a_designed_step_missing_from_the_board_fails_cl89(self):
        rows = [{"fault": "the kit", "kind": "relaunch", "why": "ended"}] * 2
        r = self.one("goal_cl89", redo=rows, designed=[{"cause": "the kit: relaunch", "post": "rd-x"}], posts={})
        self.assertEqual(r["verdict"], "does not")
        self.assertIn("rd-x missing", r["data"])

    def test_I2_an_append_conflict_with_the_driver_fails_cl92(self):
        m = {"branch": "b", "after_cl92": True, "with_driver": [".board/memory/ledger.md"], "without": [".board/memory/ledger.md"]}
        self.assertEqual(self.one("goal_cl92", merges=[m])["verdict"], "does not")
        m = dict(m, with_driver=[])
        self.assertEqual(self.one("goal_cl92", merges=[m])["verdict"], "works")

    def test_stress_I2_old_branches_do_not_hide_a_new_conflict_cl92(self):
        old = {"branch": "o", "after_cl92": False, "with_driver": [], "without": [".board/map-added.json"]}
        new = {"branch": "n", "after_cl92": True, "with_driver": [".board/map-added.json"], "without": [".board/map-added.json"]}
        self.assertEqual(self.one("goal_cl92", merges=[old, new])["verdict"], "does not")

    def test_I2_a_checkpoint_that_commits_mid_merge_is_worse_cl83(self):
        s = {"branch": "b", "files": ["a.py"], "named": ["a.py"], "crashed": False, "head_moved": True, "merge_head": False}
        self.assertEqual(self.one("goal_cl83", stopped=[s])["verdict"], "made it worse")
        s = dict(s, head_moved=False, merge_head=True)
        self.assertEqual(self.one("goal_cl83", stopped=[s])["verdict"], "works")

    def test_stress_I2_a_file_not_named_fails_cl83(self):
        s = {"branch": "b", "files": ["a.py", "b.md"], "named": ["a.py"], "crashed": False, "head_moved": False,
             "merge_head": True}
        self.assertEqual(self.one("goal_cl83", stopped=[s])["verdict"], "does not")

    def test_I2_a_guard_that_lets_all_through_fails_cl72(self):
        call = {"session": "s", "action": "update", "doc": "p", "collection": "repos/board/posts", "pinned": True,
                "out_dir": False, "refused": False, "input": {"action": "update", "collection": "repos/board/posts"}}
        self.assertEqual(self.one("goal_cl72", calls=[call], guard=allow)["verdict"], "does not")

    def test_stress_I2_a_refused_pinned_write_fails_cl90(self):
        call = {"session": "s", "action": "update", "doc": "p", "collection": "repos/board/posts", "pinned": True,
                "out_dir": False, "refused": True, "input": {}}
        self.assertEqual(self.one("goal_cl90", calls=[call], seen={"versions": {"repos/board/posts/p": {}}})["verdict"],
                         "does not")

    def test_stress_I2_an_inline_board_read_fails_cl91(self):
        calls = [{"session": "s", "action": "query", "doc": None, "collection": "repos/board/posts", "pinned": False,
                  "out_dir": False, "refused": False, "input": {}},
                 {"session": "s", "action": "update", "doc": "p", "collection": "repos/board/posts", "pinned": True,
                  "out_dir": False, "refused": False, "input": {}}]
        self.assertEqual(self.one("goal_cl91", calls=calls)["verdict"], "does not")

    def test_stress_I2_kit_config_not_found_fails_cl88(self):
        r = self.one("goal_cl88", install={"rc": 0, "kit_hooks_dir": False, "agents_hooks": True, "found": "", "error": "x"})
        self.assertEqual(r["verdict"], "does not")


class FixSteps(unittest.TestCase):
    def test_I3_one_fix_step_per_failing_goal_never_two(self):
        g = load()
        posts, made = {}, []

        def make(train, part, title, task):
            pid = part.lower() + "-" + title.split(":")[0].lower().replace(" ", "-")
            posts[pid] = {"part": part, "train": train, "task": task}
            made.append(part)
            return pid
        rows = [g.R("CL89", "goal", "test", "1 of 2", "does not", "a fix"), g.R("CL90", "g", "t", "1", "works"),
                g.R("CL72", "g", "t", "2", "partly", "a gap")]
        g.fix_steps(rows, posts, make)
        self.assertEqual(made, ["G2F-CL89", "G2F-CL72"])
        again = [dict(r, fix_step=None) for r in rows]
        g.fix_steps(again, posts, make)
        self.assertEqual(made, ["G2F-CL89", "G2F-CL72"], "a second run makes no second step")
        self.assertEqual([r.get("fix_step") for r in again], [rows[0]["fix_step"], None, rows[2]["fix_step"]])

    def test_stress_I3_a_fix_step_already_on_the_board_is_reused(self):
        g = load()
        posts = {"g2f-cl89-cl89-on-its-goal": {"part": "G2F-CL89"}}
        rows = [g.R("CL89", "goal", "test", "1", "does not", "a fix")]
        g.fix_steps(rows, posts, lambda *a: self.fail("made a second step"))
        self.assertEqual(rows[0]["fix_step"], "g2f-cl89-cl89-on-its-goal")


class Rerun(unittest.TestCase):
    def test_I4_one_command_prints_the_table_again(self):
        log = suite_log()
        if not log:
            self.skipTest("no full run on main kept here")
        scratch = tempfile.mkdtemp(prefix="g2-rerun-")
        self.addCleanup(shutil.rmtree, scratch, True)              # CL52: a suite leaves nothing behind
        r = subprocess.run([sys.executable, "-I", SCRIPT, "--suite-log", log, "--scratch", scratch],
                           capture_output=True, text=True, timeout=1800)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        lines = [l for l in r.stdout.splitlines() if l.startswith("| CL")]
        self.assertEqual([l.split("|")[1].strip() for l in lines], STEPS)

    def test_stress_I4_a_log_cut_short_is_not_a_green_main(self):
        g = load()
        s = g.parse_suite_log("[PASS] tests/a.py (1 tests, 0.1 s)\n[FAIL] tests/b.py (2 tests, 1.0 s)\n", "abc")
        self.assertEqual(s["red"], ["tests/b.py"])
        self.assertFalse(s["finished"])
        r = g.goal_cl85(g.World(suites=s))
        self.assertEqual(r["verdict"], "does not")


if __name__ == "__main__":
    unittest.main()
