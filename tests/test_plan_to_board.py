"""T1 part 2: the cleanup plan onto the board (scripts/plan_to_board.py) and `land` moving a landed job to Done.

Run via: python3 -m unittest tests.test_plan_to_board -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_handoff import BOOT, ROOT, TOKEN, api_req  # noqa: E402

PLAN = textwrap.dedent("""\
    # Plan

    ### 0.3 Status table

    | PR | Title | Author | Verifier | Baton? | Status |
    |---|---|---|---|---|---|
    | P0.1 | Metrics baseline | Antigravity | Claude Code | no | done |
    | P0.2 | Board hygiene | Antigravity | owner | no | todo |
    | P1.1 | The core | Antigravity | Claude Code | yes | todo |
    | A1 | The Artifact tool | Claude Code | Antigravity | no | todo |
    | A2 | Left out | Claude Code | Antigravity | no | todo |
    {big}

    ### 0.4 Jobs

    | Track | Goal |
    |---|---|
    | base | The base holds |

    | Job | Track | Title | Rows |
    |---|---|---|---|
    | J1 | base | Hygiene and core | P0.2, P1.1, A1 |
    | J2 | base | Seven rows | {bigids} |
    | J3 | base | Holds a done row | P0.1 |

    ## 4. The phases

    #### P0.2 Board hygiene

    Clean the board.
    1. a numbered line inside the entry

    ### Phase 1: the core

    - **A1 The Artifact tool:** measured on the real board.

    ## Appendix F: open board steps

    **Built in:** the step's goal becomes part of a cleanup PR.

    | Post | Its goal | Built into |
    |---|---|---|
    | `bt2` one landed fact | same | P0.1 (`state.landed`) |
    | `cl70` open fact | same | P1.1 |
    | `dup` two posts start so | same | P1.1 |
    | `ghost` no such post | same | P1.1 |

    **Superseded:** the plan removes the mechanism.

    | Post | Why it is closed |
    |---|---|
    | `gt1` goal-test | `goal_test` is retired (Appendix B) |
    | all 22 `Red on main: …` posts | P0.2 rechecks each |
    """)
BIG = [("B%d" % i) for i in range(1, 8)]
PLAN_TEXT = PLAN.format(big="\n".join("| %s | Big %s | C | A | no | todo |" % (b, b) for b in BIG), bigids=", ".join(BIG))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        (self.d / ".kit").mkdir()
        for rel in ("kit/board/board_cli.py", "kit/board/post_gate.py", "kit/board/board_token.py", "scripts/kit.py"):
            shutil.copy(str(ROOT / rel), str(self.d / ".kit" / Path(rel).name))
        shutil.copytree(str(ROOT / "kit" / "kitcore"), str(self.d / ".kit" / "kitcore"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.d / ".kit" / "config.json").write_text(json.dumps({"project": "D", "kit": {
            "autonomy": {"level": "full_auto"}, "review": {"auto": "off"}, "goal_case": "off"}}))
        (self.d / ".gitignore").write_text(".kit/\n")
        (self.d / "docs").mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY"))}
        self.plan(PLAN_TEXT, "the plan", init=True)
        self.sha = self.git("rev-parse", "HEAD").strip()
        self.srv = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"), str(self.d / ".kit" / "board_data")],
                                    stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(lambda: (self.srv.kill(), self.srv.wait(), self.srv.stdout.close()))
        self.url = "http://127.0.0.1:%s" % self.srv.stdout.readline().strip()
        self.env = dict(env, KIT_BOARD_URL=self.url, KIT_BOARD_TOKEN=TOKEN, KIT_NO_LAUNCH="1")
        for pid in ("bt2-one-landed-fact", "cl70-open-fact", "dup-a", "dup-b", "gt1-goal-test"):
            api_req(self.url, "db/posts/" + pid, {"data": {"title": pid, "column": "info", "status": "open"}}, token=TOKEN,
                    method="PUT", gate="")

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),
                              capture_output=True, text=True, check=True).stdout

    def plan(self, text, msg, init=False):
        if init:
            self.git("init", "-q", "-b", "main")
        (self.d / "docs" / "CLEANUP-PLAN.md").write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    def run_(self, *a):
        return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "archive" / "plan_to_board.py"), "--root", str(self.d)] + list(a),
                              capture_output=True, text=True, env=self.env, timeout=600)

    def posts(self):
        r = subprocess.run([sys.executable, "-I", str(self.d / ".kit" / "board_cli.py"), "list", "posts", "--all"],
                           capture_output=True, text=True, env=self.env, cwd=str(self.d), timeout=60)
        return {d["id"]: d["data"] for d in json.loads(r.stdout)["docs"]}


class PlanToBoard(Fixture):
    def test_the_dry_run_prints_a_few_jobs_never_one_per_row_and_writes_nothing(self):
        before = self.posts()
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = r.stdout
        self.assertIn('kit.py trains new base --goal "The base holds"', out)
        self.assertEqual(out.count("kit.py step new "), 2, "one job for three open rows, one for seven")
        self.assertIn("--part J1", out)
        self.assertIn("--part J2", out)                   # 7 items: a job (limit audit, 2026-12-10: no item count)
        self.assertNotIn("at most", out)
        self.assertIn("job J3: left out (done rows: P0.1)", out)
        self.assertIn("row A2: open and in no job of § 0.4", out)
        self.assertIn("hide bt2-one-landed-fact (superseded_by docs/CLEANUP-PLAN.md P0.1)", out)
        self.assertIn("hide cl70-open-fact (superseded_by j1-hygiene-and-core)", out)
        self.assertEqual(self.posts(), before, "a dry run writes nothing")

    def test_apply_twice_is_idempotent_rows_are_items_and_unsure_lines_are_listed(self):
        r = self.run_("--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = self.posts()
        jobs = {q["part"]: (pid, q) for pid, q in p.items() if q.get("plan_rows")}
        self.assertEqual(sorted(jobs), ["J1", "J2"])
        pid, j1 = jobs["J1"]
        self.assertEqual([x["title"] for x in j1["subtasks"]], ["P0.2: Board hygiene", "P1.1: The core", "A1: The Artifact tool"])
        self.assertIn("Clean the board.", j1["body"])
        self.assertIn("verifier owner", j1["body"])
        self.assertEqual(j1["status"], "planned")
        self.assertEqual(sum(1 for q in p.values() if q.get("kind") == "train"), 1)
        self.assertEqual(p["cl70-open-fact"].get("superseded_by"), pid)
        self.assertTrue(p["bt2-one-landed-fact"].get("removed"))
        for keep in ("dup-a", "dup-b", "gt1-goal-test"):
            self.assertFalse(p[keep].get("removed"), keep)
        for said in ("`dup`: several posts", "`ghost`: no such post", "`gt1`: closed by ''", "not one post's id"):
            self.assertIn(said, r.stdout)
        again = self.run_("--apply")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("0 change(s)", again.stdout)
        self.assertEqual(self.posts(), p, "a second --apply changes nothing")
        t = self.run_("--table").stdout
        self.assertIn("| P0.1 | Metrics baseline | Antigravity | Claude Code | no | done |", t)
        self.assertIn("| P1.1 | The core | Antigravity | Claude Code | yes | open, item of %s (planned) |" % pid, t)
        self.assertIn("| A2 | Left out | Claude Code | Antigravity | no | todo (not on the board) |", t)


class LandMovesToDone(Fixture):
    def test_a_landed_job_leaves_updates_for_done(self):
        api_req(self.url, "db/posts/s1", {"data": {"title": "s1", "train": "t", "part": "S1", "column": "info",
                                                   "status": "in progress"}}, token=TOKEN, method="PUT", gate="")
        r = subprocess.run([sys.executable, "-I", str(self.d / ".kit" / "kit.py"), "landing", "--post", "s1", "--mark", self.sha],
                           capture_output=True, text=True, env=self.env, cwd=str(self.d), timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s1 = self.posts()["s1"]
        self.assertEqual((s1["landed"], s1["column"]), (self.sha, "done"))
        self.assertTrue(s1["done_at"])


from test_landing import Board  # noqa: E402


class LandBranchMarksItsJob(Board):
    conf = dict(Board.conf, land_suites="off")

    def test_land_branch_with_post_moves_that_job_to_done(self):
        self.g("checkout", "-q", "main")
        r = self.run_("landing.py", "land", "--branch", "s1", "--post", "s1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        head = self.g("rev-parse", "origin/main").stdout.strip()
        s1 = self.get("s1")
        self.assertEqual((s1.get("landed"), s1.get("column")), (head, "done"), r.stdout)
        self.assertIn("job s1: landed, in Done", r.stdout)


if __name__ == "__main__":
    unittest.main()
