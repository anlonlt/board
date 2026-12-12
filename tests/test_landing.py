"""Work reaches the trunk after its review, and git while it is being done: real repositories, a real board.

Run via: python3 -m unittest tests.test_landing -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_post_gate import BOOT, DEMO_TEST, STEP, TOKEN, api_req, g as gate, load  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ("kit/board/board_cli.py", "kit/board/post_gate.py", "kit/board/board_token.py", "scripts/kit.py", "kit/landing.py", "kit/end_session.py")


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "CarriedOnRealHistory": ("board_copy", "full_history"),
}


class Repo(unittest.TestCase):
    # G1: a demo of landing, not of his goal: its steps' goal case is tested by tests/test_g1_goal_real.py
    # CA2: these demos have no test runner: they land with no test on purpose, said ("off"), never by absence
    conf = {"trunk_push": True, "main_branch": "main", "wip": "push", "review": {"auto": "all", "train_every": 0}, "goal_case": "off",
            "land_suites": "off"}

    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY", "GIT_"))}
        # LD: a land writes the board (a land with no post gets its Done post); in a temp repo that write must not leave
        # a detached mirror-sync worker behind (CL52)
        self.env.update(KIT_NO_LAUNCH="1", GIT_CONFIG_GLOBAL=os.devnull, KIT_BOARD_URL="http://127.0.0.1:9",
                        KIT_MIRROR_SYNC="0")
        self.o = os.path.join(self.t, "o.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.o], check=True)
        self.d = self.clone("d")
        self.put("calc.py", "def add(a, b):\n    return a + b\n")
        self.g("push", "-q", "origin", "main")

    def clone(self, name):
        d = os.path.join(self.t, name)
        subprocess.run(["git", "clone", "-q", self.o, d], capture_output=True)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            self.g("config", k, v, d=d)
        self.g("checkout", "-q", "-B", "main", d=d)
        if self.g("ls-remote", "origin", "main", d=d).stdout:
            self.g("pull", "-q", "origin", "main", d=d)
        os.makedirs(os.path.join(d, ".kit"), exist_ok=True)
        for rel in SCRIPTS:
            shutil.copy(str(ROOT / rel), os.path.join(d, ".kit", Path(rel).name))
        if (ROOT / "kit" / "kitcore").is_dir():
            shutil.copytree(str(ROOT / "kit" / "kitcore"), os.path.join(d, ".kit", "kitcore"), dirs_exist_ok=True)
        Path(d, ".kit", "config.json").write_text(json.dumps({"project": "D", "kit": self.conf}))
        with open(os.path.join(d, ".git", "info", "exclude"), "a") as fh:
            fh.write(".kit/\n")
        return d

    def g(self, *a, d=None, env=None):
        return subprocess.run(["git", "-C", d or self.d] + list(a), capture_output=True, text=True, env=dict(self.env, **(env or {})))

    def put(self, f, text, d=None, commit=True):
        p = Path(d or self.d, f)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        if commit:
            self.g("add", f, d=d)
            self.g("commit", "-qm", f, d=d)

    def run_(self, script, *a, d=None, data=None, **env):
        return subprocess.run([sys.executable, "-I", os.path.join(d or self.d, ".kit", script)] + list(a), capture_output=True, text=True, input=data,
                              env=dict(self.env, **env), cwd=d or self.d, timeout=120)

    def remote(self, ref="main"):
        return (self.g("ls-remote", "origin", "refs/heads/" + ref).stdout.split() or [""])[0]

    def has(self, f, ref="main"):
        self.g("fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        return self.g("cat-file", "-e", "origin/%s:%s" % (ref, f)).returncode == 0


class Board(Repo):
    def setUp(self):
        super().setUp()
        self.srv = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"), os.path.join(self.d, ".kit", "board_data")],
                                    stdout=subprocess.PIPE, text=True, env=self.env)
        self.addCleanup(lambda: (self.srv.kill(), self.srv.wait(), self.srv.stdout.close()))
        self.url = "http://127.0.0.1:%s" % self.srv.stdout.readline().strip()
        self.env.update(KIT_BOARD_URL=self.url, KIT_BOARD_TOKEN=TOKEN)
        self.g("checkout", "-q", "-b", "s1")
        self.put("new.txt", "work\n")
        self.put("test_s1.py", DEMO_TEST)                     # CL76: the step's test of his intent cases
        self.g("push", "-q", "-u", "origin", "s1")
        self.post("s1", dict(STEP, status="in progress", branch="s1"))

    def post(self, pid, d):
        api_req(self.url, "db/posts/" + pid, {"data": d}, token=TOKEN, method="PUT")

    def get(self, pid="s1"):
        return api_req(self.url, "doc/posts/" + pid, token=TOKEN)["data"]

    def patch(self, pid="s1", **f):
        self.post(pid, dict(self.get(pid), **f))

    def complete(self, review=None):
        r = self.run_("kit.py", "done", "s1")
        self.assertIn("OK: s1", r.stdout, r.stdout + r.stderr)
        r = self.run_("kit.py", "step", "complete", "s1")
        self.assertIn('"ok": true', r.stdout, r.stdout + r.stderr)
        if review:
            self.patch(review=review)

    def land(self):
        return self.run_("kit.py", "land", "s1")


class AfterReview(Board):
    def test_a_parts_end_pushes_its_branch_only(self):
        before = self.remote()
        r = self.run_("end_session.py")
        self.assertEqual(r.returncode, 0)
        self.assertIn("s1 is held: it is not complete yet", r.stdout)     # SW1: the real hold, not "its review"
        self.assertEqual(self.remote(), before)
        self.assertEqual(self.remote("s1"), self.g("rev-parse", "HEAD").stdout.strip())

    def test_the_whole_way(self):
        self.assertIn("not complete yet", self.land().stdout)
        self.complete()
        self.assertEqual(self.get()["review_commit"], self.remote("s1"))
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no verdict yet", r.stdout)
        self.patch(review="redirect")
        self.assertIn("said redirect and nothing was fixed since", self.land().stdout)   # RV1: fix it, no 2nd review
        self.assertFalse(self.has("new.txt"))
        self.patch(review="continue")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.has("new.txt"))
        self.assertTrue(self.get().get("landed"))
        self.assertEqual(self.remote("s1"), "")                                  # its branch is gone: all of it is on main
        self.assertIn("already on the trunk", self.land().stdout)
        self.assertEqual(self.g("worktree", "list").stdout.count("\n"), 1)       # nothing left behind

    def test_a_commit_after_the_review_lands_without_a_second_review(self):
        """RV1 (the owner, 2026-12-04): one review per step; a commit after it lands with the suites, never re-reviewed."""
        self.complete("continue")
        self.put("late.txt", "x\n")
        self.g("push", "-q", "origin", "s1")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("--force", r.stdout)
        self.assertTrue(self.has("new.txt"))
        self.assertTrue(self.has("late.txt"))

    def test_a_trunk_merged_in_after_the_review_lands(self):
        self.complete("continue")
        o = self.clone("other")
        self.put("other.txt", "o\n", d=o)
        self.g("push", "-q", "origin", "main", d=o)
        self.g("fetch", "-q", "origin")
        self.g("merge", "-q", "--no-edit", "origin/main")
        self.g("push", "-q", "origin", "s1")
        self.assertEqual(self.land().returncode, 0)
        self.assertTrue(self.has("new.txt") and self.has("other.txt"))

    def test_a_conflict_pushes_nothing(self):
        self.complete("continue")
        o = self.clone("other")
        self.put("new.txt", "theirs\n", d=o)
        self.g("push", "-q", "origin", "main", d=o)
        before = self.remote()
        r = self.land()
        self.assertEqual(r.returncode, 1)
        self.assertIn("conflict with main in new.txt", r.stdout)
        self.assertEqual(self.remote(), before)
        self.assertFalse(self.get().get("landed"))

    def test_two_that_pass_alone_and_fail_together(self):
        """P3.1a: the suites its changes touch run on the merged tree (here `kit.land_suites`, the demo's one test) and
        catch what fails only merged (P3.1h: the post's own check runs there too, after them)."""
        cfg_p = Path(self.d, ".kit", "config.json")
        cfg = json.loads(cfg_p.read_text())
        cfg["kit"]["land_suites"] = "python3 -c \"import calc; assert calc.add(2, 2) == 4\""
        cfg_p.write_text(json.dumps(cfg))
        self.complete("continue")
        o = self.clone("other")
        self.put("calc.py", "def add(a, b):\n    return a - b\n", d=o)
        self.g("push", "-q", "origin", "main", d=o)
        before = self.remote()
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("on the merged tree", r.stdout)
        self.assertEqual(self.remote(), before)

    def test_a_step_with_no_review_lands_at_complete(self):
        self.patch(review_auto=False)
        self.complete()
        self.assertTrue(self.has("new.txt"))
        self.assertTrue(self.get().get("landed"))

    def test_milestone_policy_lands_routine_step_and_holds_flagged_step(self):
        """Under kit.review.auto='milestone', routine steps land at step complete without a per-step review,
        while steps marked review_auto=True still wait for a continue verdict."""
        cfg_p = Path(self.d, ".kit", "config.json")
        cfg = json.loads(cfg_p.read_text())
        cfg["kit"]["review"] = {"auto": "milestone", "train_every": 4}
        cfg_p.write_text(json.dumps(cfg))
        self.complete()
        self.assertTrue(self.has("new.txt"))
        self.assertTrue(self.get().get("landed"))
        # A flagged step (review_auto=True) is held until reviewed
        self.g("checkout", "-q", "main")
        self.g("pull", "-q", "origin", "main")
        self.g("checkout", "-q", "-b", "s2")
        self.put("flagged.txt", "y\n")
        self.g("push", "-q", "origin", "s2")
        self.post("s2", dict(STEP, part="S2", branch="s2", review_auto=True,
                             proof={"key": "k", "branch": "s2", "sha": self.g("rev-parse", "HEAD").stdout.strip(), "passed_at": "2026-05-01T00:00:00Z"}))
        self.run_("kit.py", "step", "complete", "s2")
        self.assertFalse(self.has("flagged.txt"))
        got = {s["post"]: s for s in json.loads(self.run_("kit.py", "landing").stdout)["steps"]}
        self.assertTrue(got["s2"]["held"])

    def test_resume_says_what_is_not_on_the_trunk(self):
        self.complete()
        self.post("s2", dict(STEP, part="S2", status="planned"))
        self.assertIn("no verdict yet", self.run_("kit.py", "resume", "--role", "part", "--post", "s2").stdout)
        self.patch(review="continue")
        self.assertIn("kit.py land s1", self.run_("kit.py", "resume", "--role", "orchestrator").stdout)
        self.land()
        self.assertNotIn("kit.py land s1", self.run_("kit.py", "resume", "--role", "orchestrator").stdout)

    def test_a_step_from_before_the_rule_is_nobodys_to_hold(self):
        self.patch(status="complete")
        got = json.loads(self.run_("kit.py", "landing").stdout)["steps"]
        self.assertEqual([(s["held"], s["ready"]) for s in got], [(False, False)])
        self.patch(status="in progress")
        self.assertTrue(json.loads(self.run_("kit.py", "landing", "--branch", "s1").stdout)["steps"][0]["held"])
        self.assertEqual(json.loads(self.run_("kit.py", "landing", "--branch", "zz").stdout)["steps"], [])


class PostBranch(Board):
    """LB1 (2026-12-11): land merges the branch the post names, never the checkout's (an orchestrator's step complete,
    from its own branch, merged that branch)."""

    def from_another_checkout(self):
        self.patch(review_auto=False)
        self.assertIn("OK: s1", self.run_("kit.py", "done", "s1").stdout)
        self.g("checkout", "-q", "-b", "orch", "origin/main")
        self.put("orch.txt", "the orchestrator's own work\n")
        self.g("push", "-q", "-u", "origin", "orch")
        self.patch(proof=dict(self.get()["proof"], branch="orch"))      # as done wrote it, run on the orchestrator's branch

    def test_I1_a_post_on_branch_x_completed_from_a_checkout_on_y_lands_x(self):
        self.from_another_checkout()
        r = self.run_("kit.py", "step", "complete", "s1")
        self.assertTrue(self.has("new.txt"), r.stdout + r.stderr)
        self.assertFalse(self.has("orch.txt"))
        self.assertTrue(self.get().get("landed"))
        self.assertEqual(self.remote("orch"), self.g("rev-parse", "HEAD").stdout.strip())   # its branch untouched

    def test_I2_a_post_that_names_no_branch_is_refused(self):
        self.from_another_checkout()
        self.patch(branch="")
        before = self.remote()
        self.run_("kit.py", "step", "complete", "s1")
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("s1", r.stdout)
        self.assertEqual(self.remote(), before)
        self.assertFalse(self.get().get("landed"))


class AtDone(Board):
    conf = dict(Board.conf, land="at_done")

    def test_a_steps_branch_never_lands_through_end_session(self):
        # RG1 (P3.1b): `land: at_done` no longer lets end-session merge a step's branch; `kit.py land` is the one way
        before = self.remote()
        r = self.run_("end_session.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("only through `kit.py land s1`", r.stdout)
        self.assertEqual(self.remote(), before)
        self.assertFalse(self.has("new.txt"))
        self.assertEqual(self.remote("s1"), self.g("rev-parse", "HEAD").stdout.strip())


class NoPermission(Board):
    conf = dict(Board.conf, trunk_push=False, land="after_review")

    def test_landing_needs_the_owners_permission(self):
        self.complete("continue")
        self.assertIn("kit.trunk_push", self.land().stdout)
        self.assertFalse(self.has("new.txt"))


class PrePush(Board):
    def setUp(self):
        super().setUp()
        r = self.run_("landing.py", "setup")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "pre-push: set"))

    def to_main(self, *a):
        return self.g("push", *(a or ("origin", "HEAD:main")))

    # The owner, 2026-12-02: "Fucking kill the hook, make sure it dies": pre-push never refuses (reviews are at
    # milestones only). Each case the old gate refused now passes, with nothing said about review or other steps.
    def test_unreviewed_work_passes_whoever_pushes(self):
        r = self.to_main()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("not complete yet", r.stderr)
        self.complete()
        self.put("more.txt", "m\n")
        r = self.to_main()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("not reviewed yet", r.stderr)
        self.assertTrue(self.has("new.txt"))

    def test_other_work_and_a_trunk_that_holds_it_pass(self):
        self.complete("redirect")
        self.g("checkout", "-q", "main")
        self.put("card.txt", "c\n")
        self.assertEqual(self.g("push", "origin", "main").returncode, 0)
        self.g("merge", "-q", "--no-edit", "s1")
        self.assertEqual(self.g("push", "origin", "main").returncode, 0)

    def test_the_hook_itself_says_nothing_and_exits_0(self):
        r = self.run_("landing.py", "pre-push", data="refs/heads/main %s refs/heads/main %s\n" % ("0" * 40, "0" * 40))
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr.strip()), (0, "", ""))

    def test_a_board_that_cannot_be_read_blocks_nobody(self):
        self.complete()
        os.remove(os.path.join(self.d, ".kit", "kit.py"))
        self.assertEqual(self.to_main().returncode, 0)

    def test_a_hook_of_the_projects_own_runs_first(self):
        p = os.path.join(self.d, ".git", "hooks", "pre-push")
        Path(p).write_text("#!/bin/sh\ncat > %s/seen\nexit 3\n" % self.t)
        os.chmod(p, 0o755)
        self.run_("landing.py", "setup")
        self.assertNotEqual(self.g("push", "origin", "s1:refs/heads/zz").returncode, 0)
        self.assertIn("refs/heads/zz", Path(self.t, "seen").read_text())
        Path(p + ".local").write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(self.g("push", "origin", "s1:refs/heads/zz").returncode, 0)
        self.assertEqual(self.run_("landing.py", "setup").stdout.strip(), "pre-push: set")

    def test_a_project_with_its_own_hooks_folder_is_told_not_touched(self):
        os.makedirs(os.path.join(self.d, ".husky"))
        self.g("config", "core.hooksPath", ".husky")
        r = self.run_("landing.py", "setup")
        self.assertEqual(r.returncode, 1)
        self.assertIn("core.hooksPath", r.stdout)
        self.assertEqual(os.listdir(os.path.join(self.d, ".husky")), [])
        Path(self.d, ".husky", "pre-push").write_text("python3 -I .kit/landing.py pre-push\n")
        self.assertEqual(self.run_("landing.py", "setup").returncode, 0)


class Carried(Repo):
    """CL81: a part is refused only for work it TOOK from another open step (a merge's other parent, or a commit that
    step's post names as its own on the part's line), never for its own. Real repositories, `carried()` itself."""

    def setUp(self):
        super().setUp()
        self.g("checkout", "-q", "-b", "a", "main")
        self.put("a1.txt", "a1\n")
        self.g("push", "-q", "-u", "origin", "a")
        self.g("checkout", "-q", "-b", "b", "main")
        self.put("b1.txt", "b1\n")
        self.g("push", "-q", "-u", "origin", "b")
        self.g("checkout", "-q", "a")
        self.got = [{"post": "pa", "part": "A", "branch": "a"}, {"post": "pb", "part": "B", "branch": "b"}]

    def la(self):
        import importlib.util
        name = "landing_cl81_%d" % id(self)
        spec = importlib.util.spec_from_file_location(name, os.path.join(self.d, ".kit", "landing.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def sha(self, ref="HEAD"):
        return self.g("rev-parse", ref).stdout.strip()

    def carried(self, branch="a", own="pa", got=None):
        return self.la().carried(self.sha(branch), branch, own, self.got if got is None else got, skip_branches=(branch,))

    def on(self, br):
        self.g("checkout", "-q", br)

    def push(self, br):
        self.assertEqual(self.g("push", "-q", "origin", br).returncode, 0)

    # I1: A merges open B: refused, naming B and the merge
    def test_I1_merging_an_open_step_is_refused(self):
        self.g("merge", "-q", "--no-edit", "b")
        f = self.carried()
        self.assertEqual([x["post"] for x in f], ["pb"])
        self.assertEqual(f[0]["merge"], self.sha())
        self.assertIn("carries step B's unlanded work", self.la().carried_text(f, "a", "pa"))

    def test_stress_I1_merge_buried_under_later_commits_and_a_trunk_merge(self):
        self.g("merge", "-q", "--no-edit", "b")
        self.put("a2.txt", "a2\n")
        self.on("main")
        self.put("m2.txt", "m2\n")
        self.push("main")
        self.on("a")
        self.g("merge", "-q", "--no-edit", "main")
        self.put("a3.txt", "a3\n")
        self.assertEqual([x["post"] for x in self.carried()], ["pb"])

    def test_stress_I1_merge_of_b_after_b_merged_a(self):
        self.on("b")
        self.g("merge", "-q", "--no-edit", "a")
        self.put("b2.txt", "b2\n")
        self.push("b")
        self.on("a")
        self.g("merge", "-q", "--no-edit", "b")          # takes b1 and b2 back with A's own commit
        self.assertEqual([x["post"] for x in self.carried()], ["pb"])

    # I2: A merges only main: passes
    def test_I2_merging_the_trunk_passes(self):
        self.on("main")
        self.put("m2.txt", "m2\n")
        self.push("main")
        self.on("a")
        self.g("merge", "-q", "--no-edit", "main")
        self.assertEqual(self.carried(), [])

    def test_stress_I2_trunk_merged_while_b_also_merged_that_trunk(self):
        self.on("main")
        self.put("m2.txt", "m2\n")
        self.push("main")
        self.on("b")
        self.g("merge", "-q", "--no-edit", "main")
        self.push("b")
        self.on("a")
        self.g("merge", "-q", "--no-edit", "main")
        self.assertEqual(self.carried(), [])

    # I3: A built on B after B landed: passes
    def test_I3_built_on_a_landed_step_passes(self):
        self.on("main")
        self.g("merge", "-q", "--no-edit", "b")
        self.push("main")
        self.on("a")
        self.g("merge", "-q", "--no-edit", "main")
        self.assertEqual(self.carried(), [])
        self.assertEqual(self.carried(got=[dict(self.got[1], landed="x")] + self.got[:1]), [])

    def test_stress_I3_branch_restarted_from_the_trunk_holding_b(self):
        self.on("main")
        self.g("merge", "-q", "--no-edit", "b")
        self.push("main")
        self.g("checkout", "-q", "-B", "a", "main")
        self.put("a2.txt", "a2\n")
        self.assertEqual(self.carried(got=self.got + [dict(self.got[1], commit=self.sha("b"))]), [])

    # I4: B merged A, then A pushes: passes (CR-cl78-posthoc: CL78 named A's own commit)
    def test_I4_b_merged_a_then_a_pushes(self):
        self.on("b")
        self.g("merge", "-q", "--no-edit", "a")
        self.push("b")
        self.on("a")
        self.put("a2.txt", "a2\n")
        self.assertEqual(self.carried(), [])

    def test_stress_I4_b_merged_a_and_recorded_its_merge_as_its_commit(self):
        self.on("b")
        self.g("merge", "-q", "--no-edit", "a")
        self.push("b")
        got = [self.got[0], dict(self.got[1], commit=self.sha("b"), seen=self.sha("b"))]
        self.on("a")
        self.put("a2.txt", "a2\n")
        self.assertEqual(self.carried(got=got), [])

    # I5: B branched off A: A passes
    def test_I5_b_branched_off_a(self):
        self.g("checkout", "-q", "-B", "b", "a")
        self.put("b1.txt", "b1 again\n")
        self.g("push", "-q", "-f", "origin", "b")
        self.on("a")
        self.assertEqual(self.carried(), [])
        self.put("a2.txt", "a2\n")
        self.assertEqual(self.carried(), [])

    def test_stress_I5_b_branched_off_a_with_no_commit_of_its_own_yet(self):
        self.g("push", "-q", "-f", "origin", "a:b")
        self.g("fetch", "-q", "origin")
        self.g("branch", "-f", "b", "a")
        self.assertEqual(self.carried(), [])

    # I6: B's commit cherry-picked into A: allowed (a new commit of A's own: the refusal's own way out (3))
    def test_I6_a_cherry_picked_commit_of_b_is_allowed(self):
        self.on("b")
        self.put("b2.txt", "b2\n")
        self.push("b")
        self.on("a")
        self.assertEqual(self.g("cherry-pick", self.sha("b")).returncode, 0)
        self.assertEqual(self.carried(), [])

    def test_stress_I6_every_commit_of_b_cherry_picked_still_allowed(self):
        self.on("b")
        self.put("b2.txt", "b2\n")
        self.push("b")
        self.on("a")
        self.assertEqual(self.g("cherry-pick", "main..b").returncode, 0)
        self.assertEqual(self.carried(), [])

    # I7: A merges its own diverged remote while B branched off A: passes
    def test_I7_a_merges_its_own_diverged_remote(self):
        other = self.clone("d2")
        self.g("checkout", "-q", "-b", "a", "origin/a", d=other)
        self.put("a2.txt", "a2 from the other clone\n", d=other)
        self.g("push", "-q", "origin", "a", d=other)
        self.g("checkout", "-q", "-B", "b", "origin/a", d=other)
        self.put("b1.txt", "b1 on a\n", d=other)
        self.g("push", "-q", "-f", "origin", "b", d=other)
        self.put("a3.txt", "a3 here\n")
        self.g("fetch", "-q", "origin")
        self.g("branch", "-f", "b", "origin/b")
        self.g("merge", "-q", "--no-edit", "origin/a")
        self.assertEqual(self.carried(), [])

    def test_stress_I7_diverged_remote_merge_does_not_hide_a_merge_of_b(self):
        self.g("merge", "-q", "--no-edit", "b")
        self.assertEqual([x["post"] for x in self.carried()], ["pb"])
        self.put("a2.txt", "a2\n")
        self.g("merge", "-q", "--no-edit", "origin/a")
        self.assertEqual([x["post"] for x in self.carried()], ["pb"])

    # I1 by a fast-forward: A moved onto open B with no merge commit at all
    def test_I1_fast_forward_onto_an_open_step_is_refused(self):
        self.on("b")
        self.g("merge", "-q", "--no-edit", "a")
        self.push("b")
        self.on("a")
        self.assertIn("Fast-forward", self.g("merge", "--no-edit", "b").stdout)
        self.assertEqual([x["post"] for x in self.carried()], ["pb"])

    def test_stress_I1_first_push_of_a_branch_built_on_an_open_step(self):
        self.g("checkout", "-q", "-b", "c", "b")
        self.put("c1.txt", "c1\n")
        self.assertEqual([x["post"] for x in self.carried("c", "pc", self.got + [{"post": "pc", "branch": "c"}])], ["pb"])

    # I8 [outside]: B's work reached A's remote by a push that skipped the hook (a clone without it, --no-verify):
    # at done only B's post naming a commit on A's line tells it
    def test_I8_taken_past_the_hook_is_found_by_the_commit_b_names(self):
        self.g("reset", "-q", "--hard", "b")
        self.put("a1.txt", "a1 on b\n")
        self.g("push", "-q", "-f", "--no-verify", "origin", "a")
        self.assertEqual(self.carried(), [])              # git alone: B's commit looks like A's own line (as in I5)
        got = [self.got[0], dict(self.got[1], commit=self.sha("b"))]
        self.assertEqual([x["post"] for x in self.carried(got=got)], ["pb"])

    def test_stress_I8_named_commit_by_short_sha_under_more_work(self):
        self.on("b")
        self.put("b2.txt", "b2\n")
        self.push("b")
        self.on("a")
        self.g("reset", "-q", "--hard", "b")
        self.put("a1.txt", "a1 on b\n")
        self.g("push", "-q", "-f", "--no-verify", "origin", "a")
        got = [self.got[0], dict(self.got[1], seen=self.sha("b~1")[:9])]
        f = self.carried(got=got)
        self.assertEqual([(x["post"], x["n"]) for x in f], [("pb", 1)])


class CarriedOnRealHistory(unittest.TestCase):
    """CL81's [goal] case (I9), on real data: the board's own post for CL81 (its landed commit and branch) and this repo's
    real history. B is the real commit that merged CL81's branch (its Land merge); the trunk is what main was just before
    it. A (cl81) is never refused for its own work that B took; a branch that merged cl81 while it was open is."""
    POST = "cl81-a-part-is-refused-only-for-work-it-took"

    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import kit as K
        post = (K._steps._all_posts() or {}).get(self.POST)
        if not isinstance(post, dict):
            self.skipTest("no board here, or CL81's post is not on it (no local copy, no board server)")
        self.a = str(post.get("landed") or (post.get("proof") or {}).get("sha") or "")
        self.branch = str(post.get("branch") or "")
        self.assertTrue(self.a and self.branch, "the board's CL81 post names its landed commit and branch")

        def git(*a, d=str(ROOT)):
            return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)
        if git("cat-file", "-t", self.a).stdout.strip() != "commit":
            self.skipTest("CL81's commit is not in this clone (shallow)")
        self.land = ""
        for ln in git("rev-list", "--merges", "--parents", "HEAD").stdout.splitlines():
            ps = ln.split()
            if len(ps) >= 3 and ps[2] == self.a:
                self.land, self.trunk = ps[0], ps[1]
                break
        if not self.land:
            self.skipTest("CL81's land merge is not in this clone")
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.d = os.path.join(self.t, "r")
        subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(ROOT), self.d], capture_output=True, check=True)
        os.makedirs(os.path.join(self.d, ".kit"))
        Path(self.d, ".kit", "config.json").write_text(json.dumps({"kit": {"main_branch": "main"}}))
        self.git = lambda *a: git(*a, d=self.d)
        self.ref("main", self.trunk)                     # the trunk as it was before CL81 landed
        self.ref(self.branch, self.a)                    # A: CL81's real branch, as proved
        self.ref("b", self.land)                         # B: the real commit that merged A

    def ref(self, br, sha):
        self.assertEqual(self.git("update-ref", "refs/remotes/origin/" + br, sha).returncode, 0)

    def la(self):
        import importlib.util
        old = os.environ.get("KIT_LANDING_ROOT")
        os.environ["KIT_LANDING_ROOT"] = self.d
        try:
            spec = importlib.util.spec_from_file_location("landing_real_%d" % id(self), str(ROOT / "kit" / "landing.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
        finally:
            if old is None:
                os.environ.pop("KIT_LANDING_ROOT", None)
            else:
                os.environ["KIT_LANDING_ROOT"] = old
        return m

    def got(self):
        return [{"post": self.POST, "part": "CL81", "branch": self.branch}, {"post": "pb", "part": "B", "branch": "b"}]

    # I9 [goal]: on the real history, CL81 itself is not refused for its own work that B merged
    def test_I9_real_cl81_is_not_refused_for_its_own_work_b_merged(self):
        la = self.la()
        self.assertGreater(len(self.git("rev-list", self.a, "^origin/main").stdout.split()), 0, "CL81 had work above the trunk")
        self.assertEqual(la.carried(self.a, self.branch, self.POST, self.got(), skip_branches=(self.branch,)), [])

    def test_stress_I9_real_b_merging_open_cl81_is_refused_naming_it(self):
        la = self.la()
        f = la.carried(self.land, "b", "pb", self.got(), skip_branches=("b",))
        self.assertEqual([x["post"] for x in f], [self.POST])
        self.assertEqual(f[0]["merge"], self.land)


class PrePushCarried(Board):
    """CL81 through git's own hook and the board: the same function refuses what was taken, passes what is its own."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.run_("landing.py", "setup").returncode, 0)
        self.g("checkout", "-q", "-b", "s2", "main")
        self.put("s2.txt", "s2\n")
        self.assertEqual(self.g("push", "-q", "-u", "origin", "s2").returncode, 0)
        self.post("s2", dict(STEP, status="in progress", branch="s2"))

    def test_I1_prepush_passes_a_merge_of_an_open_step(self):
        """Pre-push never refuses (the owner, 2026-12-02); `land` still refuses carried work (Carried, above)."""
        self.g("checkout", "-q", "s1")
        self.g("merge", "-q", "--no-edit", "s2")
        r = self.g("push", "origin", "s1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("carries step", r.stderr)

    def test_I4_prepush_passes_either_side_of_a_merge(self):
        self.g("merge", "-q", "--no-edit", "s1")
        r = self.g("push", "origin", "s2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.g("checkout", "-q", "s1")
        self.put("more.txt", "more\n")
        self.assertEqual(self.g("push", "origin", "s1").returncode, 0)


class Save(Repo):
    def setUp(self):
        super().setUp()
        self.g("checkout", "-q", "-b", "s1")
        self.put("a.txt", "one\n")
        self.g("push", "-q", "-u", "origin", "s1")

    def save(self, d=None):
        return self.run_("landing.py", "save", d=d).stdout.strip()

    def state(self):
        return (self.g("rev-parse", "HEAD").stdout, self.g("status", "--porcelain").stdout, self.g("diff", "--cached").stdout,
                self.g("symbolic-ref", "HEAD").stdout)

    def test_save_skips_while_merge_is_in_progress(self):
        """CL55/stabilize: landing.py save never commits or checkpoints while MERGE_HEAD exists."""
        merge_head = Path(self.d, ".git", "MERGE_HEAD")
        merge_head.write_text(self.g("rev-parse", "HEAD").stdout.strip() + "\n")
        try:
            r = self.run_("landing.py", "save")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("git merge is in progress", r.stdout)
        finally:
            merge_head.unlink(missing_ok=True)

    def test_all_of_it_and_nothing_touched(self):
        self.put("a.txt", "two\n", commit=False)
        self.put("untracked.txt", "u\n", commit=False)
        self.put("staged.txt", "s\n", commit=False)
        self.g("add", "staged.txt")
        self.put("sub/é ü.txt", "e\n", commit=False)
        os.remove(os.path.join(self.d, "calc.py"))
        before = self.state()
        self.assertIn("on origin/wip/s1", self.save())
        self.assertEqual(self.state(), before)
        for f in ("untracked.txt", "staged.txt", "sub/é ü.txt"):
            self.assertTrue(self.has(f, "wip/s1"), f)
        self.assertFalse(self.has("calc.py", "wip/s1"))
        self.assertEqual(self.g("show", "origin/wip/s1:a.txt").stdout, "two\n")
        self.assertEqual(self.remote("s1"), before[0].strip())                   # the branch itself did not move

    def test_secrets_big_and_ignored_files_stay_here(self):
        self.put(".gitignore", "ign.txt\n")
        for f in (".env", "x.pem", "deploy/service-credentials.json", "ign.txt", "my.keystore", ".env.local", "ID_RSA"):
            self.put(f, "s3cret\n", commit=False)
        self.put("big.bin", "x" * (2 * 1024 * 1024 + 1), commit=False)
        self.put("ok.txt", "ok\n", commit=False)
        self.save()
        got = self.g("ls-tree", "-r", "--name-only", "origin/wip/s1").stdout.split()
        self.assertEqual(sorted(got), [".gitignore", "a.txt", "calc.py", "ok.txt"])

    def test_saves_chain_and_are_never_forced(self):
        self.put("a.txt", "two\n", commit=False)
        self.save()
        first = self.remote("wip/s1")
        self.assertIn(first[:9], self.save())                                    # nothing new: the same save
        self.put("a.txt", "three\n", commit=False)
        self.save()
        second = self.remote("wip/s1")
        self.assertNotEqual(first, second)
        self.assertEqual(self.g("merge-base", "--is-ancestor", first, second).returncode, 0)

    def test_two_clones_on_one_branch_lose_nothing(self):
        o = self.clone("other")
        self.g("fetch", "-q", "origin", d=o)
        self.g("checkout", "-q", "s1", d=o)
        self.put("theirs.txt", "t\n", d=o, commit=False)
        self.save(d=o)
        theirs = self.remote("wip/s1")
        self.put("ours.txt", "o\n", commit=False)
        self.assertIn("on origin/wip/s1", self.save())
        self.g("fetch", "-q", "origin", "+refs/heads/wip/s1:refs/remotes/origin/wip/s1")
        self.assertEqual(self.g("merge-base", "--is-ancestor", theirs, self.remote("wip/s1")).returncode, 0)
        self.assertEqual(len(self.g("rev-list", "--parents", "-1", self.remote("wip/s1")).stdout.split()), 3)    # ours and theirs
        self.assertTrue(self.has("ours.txt", "wip/s1"))

    def test_nothing_to_save(self):
        self.assertIn("all of it is committed", self.save())
        self.assertEqual(self.remote("wip/s1"), "")

    def test_a_commit_not_pushed_is_saved(self):
        self.put("b.txt", "b\n")
        self.save()
        self.assertTrue(self.has("b.txt", "wip/s1"))

    def test_the_trunk_saves_under_the_sessions_name(self):
        self.g("checkout", "-q", "main")
        self.put("m.txt", "m\n", commit=False)
        self.run_("landing.py", "save", CLAUDE_CODE_SESSION_ID="abc-12345678")
        self.assertTrue(self.has("m.txt", "wip/main-12345678"))

    def test_the_next_session_finds_it(self):
        self.put("a.txt", "two\n", commit=False)
        os.remove(os.path.join(self.d, "calc.py"))
        self.save()
        o = self.clone("other")
        self.g("fetch", "-q", "origin", d=o)
        self.g("checkout", "-q", "s1", d=o)
        line = self.run_("landing.py", "wip", "s1", d=o).stdout
        self.assertIn("unfinished work saved", line)
        cmd = line.split("`git ")[1].split("`")[0].split()
        self.assertEqual(self.g(*cmd, d=o).returncode, 0)
        self.assertEqual(Path(o, "a.txt").read_text(), "two\n")
        self.assertFalse(Path(o, "calc.py").exists())
        self.assertEqual(self.run_("landing.py", "wip", "nope", d=o).stdout, "")

    def conf_(self, **k):
        Path(self.d, ".kit", "config.json").write_text(json.dumps({"kit": dict(self.conf, **k)}))

    def test_auto_pushes_a_public_repo_too(self):
        self.put("a.txt", "two\n", commit=False)
        self.conf_(wip="auto")                                                   # CL55: not known to be private, pushed all the same
        self.assertIn("on origin/wip/s1", self.save())
        self.conf_(wip="off")                                                    # P4.3: kit.wip is read no more
        self.put("a.txt", "three\n", commit=False)
        self.assertIn("on origin/wip/s1", self.save())


class Hook(Repo):
    def fire(self, **k):
        """P2.3: the save runs in save_on_stop.py, at Stop only, waited for (never on PostToolUse, never in the background)."""
        r = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hooks" / "save_on_stop.py")], capture_output=True, text=True,
                           timeout=120, input=json.dumps(dict({"hook_event_name": "Stop", "session_id": "s", "cwd": self.d}, **k)),
                           env=dict(self.env, CLAUDE_PROJECT_DIR=self.d, KIT_STOP_PUSH="0"))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def saved(self, secs=15):
        end = time.time() + secs
        while time.time() < end:
            if self.remote("wip/s1"):
                return True
            time.sleep(0.2)
        return False

    def test_at_stop(self):
        self.g("checkout", "-q", "-b", "s1")
        self.put("x.txt", "x\n", commit=False)
        self.fire()
        self.assertTrue(self.saved(1))                                          # done before the hook returns

    def test_never_after_an_edit(self):
        hook = load("hook_l2", "kit/hook.py")
        for rt in hook.RUNTIMES:
            self.assertNotIn("save_on_stop.py", [r[2] for r in hook.rows(rt, "PostToolUse")], rt)

class WebReview(Board):
    def _write_web_consultant(self):
        ins = load("ins_l", "install.py")
        txt = ins.render_caps((ROOT / "kit" / "templates" / "consultant.md").read_text(encoding="utf-8"), "web")
        Path(os.path.join(self.d, ".kit", "consultant.md")).write_text(txt, encoding="utf-8")

    def test_its_prompt_is_on_a_branch_a_cloud_session_can_read(self):
        self._write_web_consultant()
        self.env.pop("KIT_NO_LAUNCH")
        self.env["CLAUDE_CODE_REMOTE"] = "true"
        before = (self.g("status", "--porcelain").stdout, self.g("rev-parse", "HEAD").stdout)
        self.run_("kit.py", "done", "s1")
        out = self.run_("kit.py", "step", "complete", "s1").stdout
        self.assertIn('\\"source_revision\\": \\"review-s1\\"', out)
        self.assertIn("docs/prompts/CR-s1.md", out)
        self.assertTrue(self.has("docs/prompts/CR-s1.md", "review-s1"))
        self.assertTrue(self.has("new.txt", "review-s1"))                        # and the work it reviews
        self.assertEqual((self.g("status", "--porcelain").stdout, self.g("rev-parse", "HEAD").stdout), before)
        og = load("og_l", "kit/hooks/guard.py")
        self.assertIsNone(og.launch_verdict({"prompt": "Your prompt is docs/prompts/CR-s1.md: read it and do it.", "tags": ["review"]}, self.d))
        self.patch(review="continue")
        self.land()
        self.assertFalse(self.has("docs/prompts/CR-s1.md"))                      # the prompt never reaches the trunk
        self.assertTrue(self.has("new.txt"))
        self.assertEqual(self.remote("review-s1"), "")

    def test_a_push_that_is_refused_is_said(self):
        self._write_web_consultant()
        self.env.pop("KIT_NO_LAUNCH")
        self.env["CLAUDE_CODE_REMOTE"] = "true"
        self.g("remote", "set-url", "--push", "origin", os.path.join(self.t, "nowhere"))
        self.assertIn("could not be pushed to a branch", self.run_("kit.py", "review", "s1").stdout)


class Told(unittest.TestCase):
    def test_the_guard_no_longer_guards_a_dead_hook(self):
        # SW1: the kit's pre-push refuses nothing since 854a059d, so going round it is not refused either
        kg = load("kg_l", "kit/hooks/guard.py")
        for c in ("git push --no-verify origin feature", "git -c core.hooksPath=/dev/null push origin feature",
                  "git config core.hooksPath /dev/null", "git push origin feature", "git config core.hooksPath",
                  "git config user.name x"):
            self.assertIsNone(kg.verdict(c.split()), c)
        self.assertIsNotNone(kg.verdict("git push --force origin main".split()))
        # L1 (the owner, 2026-12-10): the trunk moves only through `kit.py land`, which pushes from its own process
        self.assertIn("kit.py land", kg.verdict("git push origin main".split()) or "")

    def test_wired_everywhere(self):
        hook = load("hook_l", "kit/hook.py")
        for rt in hook.RUNTIMES:
            self.assertIn("save_on_stop.py", [r[2] for r in hook.rows(rt, "Stop")], rt)      # P2.3: kit_wip's save, at Stop


if __name__ == "__main__":
    unittest.main()
