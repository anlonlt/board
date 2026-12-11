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


def load_handover():
    spec = importlib.util.spec_from_file_location("handover_w2j", os.path.join(ROOT, "kit", "handover.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BRIEF_OK = "# Brief: orchestrator\n- **R6**: Everything is pushed\n## Ready to land (0)\n"
FULL_OK = "# Resume\n## Work not on the trunk yet\n- branch `w2j` (2026-12-10): H1\n- `ship-x` planned · Ship X\n"


def fake_run(brief=BRIEF_OK, full=FULL_OK, rcb=0, rcf=0):
    return lambda args: (rcb, brief) if "--brief" in args else (rcf, full)


class H2(unittest.TestCase):
    ho = load_handover()

    def test_I3_an_open_task_the_board_lacks_stops_the_handover_and_is_named(self):
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(), tasks=["Ship X", "Fix the clerk: its wake"],
                                      branch=("w2j", True))
        self.assertEqual(gaps, ["open task not on the board: Fix the clerk: its wake"])

    def test_I3_a_brief_over_3000_bytes_stops_it(self):
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(brief=BRIEF_OK + "x" * 3000), tasks=[],
                                      branch=("", True))
        self.assertEqual(len(gaps), 1, gaps)
        self.assertIn("over its 3000", gaps[0])
        self.assertEqual(self.ho.BRIEF_BYTES, R.BRIEF_BYTES)

    def test_I3_a_clean_session_hands_over(self):
        self.assertEqual(self.ho.successor_gaps("orchestrator", run=fake_run(), tasks=["Ship X"], branch=("w2j", True)), [])

    def test_stress_I3_failed_reads_no_rules_a_long_read_and_an_unpushed_branch_are_each_named(self):
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(rcb=2, brief="boom"), tasks=[], branch=("", True))
        self.assertTrue(any("--brief" in g and "exit 2" in g for g in gaps), gaps)
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(brief="# Brief\n"), tasks=[], branch=("", True))
        self.assertTrue(any("none of the owner's rules" in g for g in gaps), gaps)
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(full="x" * 30001), tasks=[], branch=("", True))
        self.assertTrue(any("30001 characters" in g for g in gaps), gaps)
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(), tasks=[], branch=("w9", False))
        self.assertEqual(gaps, ["branch `w9` has commits not on origin: push it"])
        gaps = self.ho.successor_gaps("orchestrator", run=fake_run(), tasks=[], branch=("w9", True))
        self.assertEqual(gaps, ["branch `w9` is not in the resume"])

    def test_stress_I3_the_clerk_needs_no_rules_and_reads_this_sessions_task_files(self):
        home = tempfile.mkdtemp(prefix="w2j-home-")
        d = os.path.join(home, ".claude", "tasks", "list-1")
        os.makedirs(d)
        for i, (s, st) in enumerate((("Ship X", "in_progress"), ("Old", "completed"), ("Gone", "deleted"))):
            with open(os.path.join(d, "%d.json" % i), "w") as fh:
                json.dump({"id": str(i), "subject": s, "status": st}, fh)
        self.assertEqual(self.ho.open_tasks(env={"CLAUDE_CODE_TASK_LIST_ID": "list-1"}, home=home), ["Ship X"])
        self.assertEqual(self.ho.successor_gaps("clerk", run=fake_run(brief="# Brief\n"), tasks=[], branch=("", True)), [])

    def run_main(self, brief):
        """[cross-entry] `handover.py --role orchestrator --dry-run` on the web, its resume a stub kit.py."""
        t = tempfile.mkdtemp(prefix="w2j-ho-")
        os.makedirs(os.path.join(t, ".kit"))
        with open(os.path.join(ROOT, "kit", "handover.py")) as src, open(os.path.join(t, ".kit", "handover.py"), "w") as dst:
            dst.write(src.read())
        with open(os.path.join(t, ".kit", "kit.py"), "w") as fh:
            fh.write("import sys\nprint(%r if '--brief' in sys.argv else %r)\n" % (brief, FULL_OK))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_"))}
        env.update(CLAUDE_CODE_REMOTE="true", HOME=t)
        return subprocess.run([sys.executable, "-I", os.path.join(t, ".kit", "handover.py"), "--role", "orchestrator",
                               "--dry-run"], capture_output=True, text=True, env=env, cwd=t, timeout=60)

    def test_I3_handover_py_stops_on_a_gap_and_goes_on_without_one(self):
        r = self.run_main(BRIEF_OK + "y" * 3100)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("STOPPED", r.stderr)
        self.assertNotIn("create_session", r.stdout)
        r = self.run_main(BRIEF_OK)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("create_session", r.stdout)


class CA7(unittest.TestCase):
    kit = load_kit()

    def test_I5_a_local_or_gitlab_origin_is_cloned_as_it_is(self):
        for repo in ("/tmp/x/o.git", "https://gitlab.com/me/proj.git", "git@gitlab.com:me/proj.git"):
            line = self.kit._steps.step_where({"branch": "w9", "repo": repo})
            self.assertIn("git clone -b w9 %s && cd " % repo, line)
            self.assertNotIn("github.com", line.replace(repo, ""))

    def test_I5_owner_name_is_github(self):
        line = self.kit._steps.step_where({"branch": "w9", "repo": "anlonlt/board"})
        self.assertIn("git clone -b w9 https://github.com/anlonlt/board && cd board", line)

    def test_I5_done_names_the_runtimes_message_tool_from_platform(self):
        from kitcore import platform as P
        got = {pl: P.message_tool(pl) for pl in ("web", "cli", "agy", "cloud", "generic")}
        self.assertEqual(got, {"web": "send_message", "cli": "SendMessage", "agy": "send_message", "cloud": "", "generic": ""})
        for pl in P.PLATFORMS:
            self.assertEqual(bool(P.message_tool(pl)), P.PLATFORM_PROFILES[pl]["message"] != "none", pl)

    def test_stress_I5_an_https_github_url_and_no_repo(self):
        line = self.kit._steps.step_where({"branch": "w9", "repo": "https://github.com/a/b"})
        self.assertIn("git clone -b w9 https://github.com/a/b && cd b", line)
        self.assertEqual(self.kit._steps.step_where({"branch": "w9"}),
                         "Branch `w9` of this repo: `git fetch origin w9 && git checkout w9`.")


if __name__ == "__main__":
    unittest.main()
