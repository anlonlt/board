"""W2j: the web clerk and hand-overs (docs/CLEANUP-PLAN.md § 0.3 rows A1f, H1, H2, W2, CA7).

H1: resume shows, from git alone, the branches not on the trunk and the plan's open rows.
H2: a hand-over reads what its successor will read and stops on a gap.
W2: where the owner talks decides whether a clerk is needed; the board server starts headless.
CA7: the part's clone line is origin as it is; done names the runtime's message tool.
A1f: the web clerk hands itself over at its limit.

Run via: python3 -m unittest tests.test_w2j_handover -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import temp_cleanup  # noqa: E402,F401  CL52
from kitcore import resume as R  # noqa: E402
from kitcore import trunk_gap as G  # noqa: E402

PLAN = """# Plan

### 0.3 Status table

| PR | Title | Author | Verifier | Baton? | Status |
|---|---|---|---|---|---|
| P1 | First, finished | a | b | no | done |
| P2 | Second, finished and to verify | a | b | no | done (to verify by Antigravity) |
| P3 | Third, open | a | b | no | todo |
| P4 | Fourth, built | a | b | no | built (PR #12's branch), to verify on `cli` |
| P5 | Fifth, open | a | b | yes | todo |

### 0.4 Jobs

| PR | Title | Status |
|---|---|---|
| X9 | not the status table | todo |
"""


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_w2j", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *a):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True, check=True, env=env).stdout


def fixture(branches=("feat-a", "feat-b"), landed=("feat-done",), plan=PLAN):
    """A clone of a bare origin: main with the plan; `branches` unlanded, `landed` merged, a wip backup, the mirror."""
    d = tempfile.mkdtemp(prefix="w2j-")
    origin, work = os.path.join(d, "origin.git"), os.path.join(d, "work")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", work], check=True)
    os.makedirs(os.path.join(work, "docs"))
    with open(os.path.join(work, "docs", "CLEANUP-PLAN.md"), "w") as fh:
        fh.write(plan)
    git(work, "add", "-A")
    git(work, "commit", "-qm", "plan")
    git(work, "remote", "add", "origin", origin)
    git(work, "push", "-q", "origin", "main")
    for b in tuple(branches) + tuple(landed) + ("wip/feat-a", "board-mirror", "kit-usage"):
        git(work, "checkout", "-q", "-b", b, "main")
        with open(os.path.join(work, b.replace("/", "_") + ".txt"), "w") as fh:
            fh.write(b)
        git(work, "add", "-A")
        git(work, "commit", "-qm", "work on %s" % b)
        git(work, "push", "-q", "origin", b)
        git(work, "checkout", "-q", "main")
    for b in landed:
        git(work, "merge", "-q", "--no-ff", "-m", "Land %s" % b, b)
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    return work


class H1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = fixture()

    def test_I2_two_unlanded_branches_and_three_open_rows_print_five_lines(self):
        out = G.lines(self.work, "main")
        self.assertEqual(len(out), 5, out)
        self.assertEqual(sorted(x.split("`")[1] for x in out if x.startswith("- branch")), ["feat-a", "feat-b"])
        self.assertEqual([x.split()[3] for x in out if x.startswith("- plan row")], ["P3", "P4", "P5"])
        self.assertTrue(all("work on feat-" in x for x in out if x.startswith("- branch")), out)

    def test_I2_a_landed_branch_and_the_copies_are_not_listed(self):
        names = [b[0] for b in G.branches(self.work, "main")]
        for gone in ("feat-done", "wip/feat-a", "board-mirror", "kit-usage", "main"):
            self.assertNotIn(gone, names)

    def test_I2_the_brief_counts_them(self):
        line = G.count_line(self.work, "main")
        self.assertIn("2 branches", line)
        self.assertIn("3 open plan rows", line)
        out = R.orchestrator({}, gap=line)
        self.assertIn(line, out)
        self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES)

    def test_I2_resume_brief_reaches_git_from_the_command(self):
        """[cross-entry] `kit.py resume --brief --role orchestrator`'s function, on the fixture's clone."""
        kit = load_kit()
        orig = kit._resume_cmd.K
        no_db = os.path.join(tempfile.gettempdir(), "w2j-no-such-board.db")
        board = tempfile.mkdtemp(prefix="w2j-board-")
        for coll in ("posts", "comments"):
            os.makedirs(os.path.join(board, "board", coll))
        with mock.patch.object(kit._resume_cmd, "K", lambda n: self.work if n == "ROOT" else orig(n)), \
                mock.patch.object(kit._config_sync, "NAMED_DB", no_db):
            out = kit._resume_cmd.resume_brief(board, "orchestrator", db_path=no_db)
        self.assertIn("not on the trunk: 2 branches, 3 open plan rows", out)

    def test_stress_I2_many_branches_and_rows_are_counted_past_the_cap(self):
        rows = "".join("| Q%d | row %d | a | b | no | todo |\n" % (i, i) for i in range(40))
        plan = PLAN.replace("| P5 |", rows + "| P5 |")
        work = fixture(branches=tuple("b%02d" % i for i in range(G.SHOWN + 3)), landed=(), plan=plan)
        out = G.lines(work, "main")
        self.assertEqual(sum(x.startswith("- branch") for x in out), G.SHOWN)
        self.assertIn("- 3 more branches: `git branch -r --no-merged origin/main`", out)
        self.assertEqual(sum(x.startswith("- plan row") for x in out), G.SHOWN)
        self.assertIn("- %d more open plan rows: the plan's status table" % (43 - G.SHOWN), out)

    def test_stress_I2_no_origin_and_no_plan_say_nothing(self):
        d = tempfile.mkdtemp(prefix="w2j-bare-")
        subprocess.run(["git", "init", "-q", "-b", "main", d], check=True)
        self.assertEqual(G.lines(d, "main"), [])
        self.assertEqual(G.count_line(d, "main"), "")


if __name__ == "__main__":
    unittest.main()
