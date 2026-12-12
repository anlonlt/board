"""D9: among waiting lands, the one that unblocks or speeds up the rest goes first: a fix for a suite red on main, or a
change to the landing path. Ordinary steps keep their order."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: E402
from kitcore import _done  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def step(part, **kw):
    p = {"train": "order", "part": part, "status": "complete", "review": "continue", "branch": part.lower(),
         "proof": {"key": "k", "sha": "abc", "branch": part.lower()}}
    p.update(kw)
    return p


class LandingOrder(unittest.TestCase):
    def setUp(self):
        self._pc, self._bw = kit._posts._post_comments, kit._steps._board_write
        kit._posts._post_comments = lambda pid, db_path=None: {}
        kit._steps._board_write = lambda *a, **k: True

    def tearDown(self):
        kit._posts._post_comments, kit._steps._board_write = self._pc, self._bw

    def test_runner_change_and_red_fix_rank_ahead_ordinary_steps_keep_their_order(self):
        # LQ2 (the owner, 2026-12-12): a red-on-main fix ranks above a landing-path change, which ranks above the rest
        rows = [{"post": p, "landed": ""} for p in ("a-step", "b-runner", "c-step", "d-red", "e-step")]
        files = {"a-step": ["kit/kitcore/posts.py"], "b-runner": ["scripts/run_all_tests.py"], "c-step": [],
                 "d-red": ["tests/test_red_one.py"], "e-step": ["docs/x.md"]}
        fns = {"b-runner": {"scripts/run_all_tests.py": {"pick_since"}}}
        red = {"test_red_one": ["red-post"]}
        for r in rows:
            r["rank"], r["first"] = _done.rank(r["post"], files[r["post"]], red, fns.get(r["post"]))
        got = [r["post"] for r in _done.land_order(rows)]
        self.assertEqual(got, ["d-red", "b-runner", "a-step", "c-step", "e-step"])
        self.assertIn("scripts/run_all_tests.py", rows[1]["first"])
        self.assertIn("test_red_one", rows[3]["first"])

    def test_every_landing_path_file_ranks_first(self):
        for f in _done.LANDING_PATH:
            with self.subTest(f=f):
                fn = _done._SELECT[os.path.basename(f)][0]
                self.assertTrue(_done.unblocks("x", [f], {}, {f: {fn}}))
                self.assertEqual(_done.unblocks("x", [f], {}, {f: {"not_a_selecting_function"}}), "")   # LQ2: narrower
        self.assertEqual(_done.unblocks("x", ["kit/kitcore/posts.py"], {}), "")

    def test_the_red_on_main_step_itself_lands_first_in_the_landing_list(self):
        posts = {"a-step": step("A1"), "b-step": step("B1"),
                 "z-red": step("Z1", title="Red on main: test_red_one", red_on_main="tests/test_red_one.py")}
        got = kit._launch.landing_steps(posts, git=False)
        self.assertEqual([s["post"] for s in got], ["z-red", "a-step", "b-step"])
        self.assertIn("test_red_one", got[0]["first"])
        self.assertEqual([s["first"] for s in got[1:]], ["", ""])

    def test_two_red_posts_for_one_suite_both_land_first(self):
        posts = {"a-step": step("A1"), "r1": step("R1", red_on_main="tests/test_red_one.py"),
                 "r2": step("R2", red_on_main="tests/test_red_one.py")}
        got = [s["post"] for s in kit._launch.landing_steps(posts, git=False)]
        self.assertEqual(got, ["r1", "r2", "a-step"])

    def test_a_dropped_red_post_no_longer_counts(self):
        posts = {"r": step("R1", red_on_main="tests/test_red_one.py", status="dropped", removed=True)}
        self.assertEqual(_done.red_suites(posts), {})

    def test_branch_files_are_what_the_branch_changes_since_the_trunk(self):
        with tempfile.TemporaryDirectory() as tmp:
            def g(*a):
                subprocess.run(GIT + list(a), cwd=tmp, check=True, capture_output=True)
            g("init", "-q", "-b", "main")
            os.makedirs(os.path.join(tmp, "scripts"))
            write(os.path.join(tmp, "a.txt"), "a\n")
            g("add", "."); g("commit", "-qm", "base")
            g("checkout", "-qb", "b1")
            write(os.path.join(tmp, "scripts", "run_all_tests.py"), "def pick_since(x):\n    return x\n")
            g("add", "."); g("commit", "-qm", "runner")
            g("checkout", "-q", "main")
            write(os.path.join(tmp, "a.txt"), "b\n")
            g("commit", "-qam", "main moves")
            files = _done._branch_files(step("B1"), tmp)
            self.assertEqual(files, ["scripts/run_all_tests.py"])
            self.assertTrue(_done.unblocks("b1-step", files, {}, _done._branch_fns(step("B1"), tmp, files)))   # LQ2


if __name__ == "__main__":
    unittest.main()
