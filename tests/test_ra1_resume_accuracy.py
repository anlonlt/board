"""RA1: what resume says about each step is checked against git (the owner, 2026-12-04: "Is there any accountability
check for commands like resume, to make sure it's showing the proper stuff?"; resume had shown five landed steps as
stalled). A step's own commits (after its launch, naming it, not the orchestrator's prompt commit) decide whether its
work is on the trunk: a step launched on a branch equal to the trunk is not landed (RA1 itself was stamped so at its
first resume), a false stamp is undone, a landed step still open is flagged and never called stalled, a red-on-main
entry says how old it is. `kit.py resume --check` says every line that disagrees with git, and the live board copy
must have none once resume has run."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kit  # noqa: E402

T0 = "2026-01-01T00:00:00Z"        # the trunk's history
LAUNCH = "2026-01-01T01:00:00Z"    # the step's launch
AFTER = "2026-01-01T02:00:00Z"     # its own work
LATER = "2026-01-01T03:00:00Z"


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I7_goal_the_live_board_after_a_resume_has_no_line_false_against_git": ("git_ref:trunk", "board_copy"),
}


class Repo(unittest.TestCase):
    """A throwaway repo whose origin/main is the trunk; kit reads it as its ROOT and writes nothing (writes are
    collected)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="kit-ra1-")
        self.addCleanup(lambda: shutil.rmtree(self.d, True))
        os.makedirs(os.path.join(self.d, ".kit"))
        shutil.copy(str(ROOT / "kit" / "board" / "post_gate.py"), os.path.join(self.d, ".kit", "post_gate.py"))
        shutil.copytree(str(ROOT / "kit" / "kitcore"), os.path.join(self.d, ".kit", "kitcore"))   # installed beside it
        self.git("init", "-q", "-b", "main")
        self.commit("base", T0)
        self.saved = (kit.ROOT, kit._steps._board_write)
        self.writes = []
        kit.ROOT = self.d
        kit._steps._board_write = lambda *a, **k: self.writes.append(a) or True
        kit._state.forget()
        self.addCleanup(self.restore)

    def restore(self):
        kit.ROOT, kit._steps._board_write = self.saved
        kit._state.forget()

    def git(self, *a, date=None):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        if date:
            env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        r = subprocess.run(["git", "-C", self.d] + list(a), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def commit(self, msg, date):
        self.git("commit", "-q", "--allow-empty", "-m", msg, date=date)
        return self.git("rev-parse", "HEAD")

    def trunk(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")

    def branch(self, name, at="main"):
        self.git("branch", "-f", name, at)
        self.git("update-ref", "refs/remotes/origin/%s" % name, name)

    def on(self, name, msg, date):
        self.git("checkout", "-q", name)
        sha = self.commit(msg, date)
        self.git("update-ref", "refs/remotes/origin/%s" % name, name)
        self.git("checkout", "-q", "main")
        return sha

    def merge(self, name, date):
        self.git("merge", "-q", "--no-ff", "--no-edit", "-m", "Merge branch '%s'" % name, name, date=date)
        self.trunk()

    def step(self, part, branch=None, **kw):
        p = {"part": part, "train": "t", "title": "%s step" % part, "status": "in progress", "branch": branch or part.lower(),
             "launched_at": LAUNCH, "created_at": LAUNCH, "updated_at": LAUNCH, "session_id": "local-%s" % part.lower()}
        p.update(kw)
        return p

    def train_line(self, posts, pid):
        lines, _ = kit._board_facts._train_lines(posts, {})
        got = [x for x in lines if "`%s`" % pid in x]
        return got, lines


class LaunchedOnTheTrunk(Repo):
    def test_I1_a_step_launched_on_a_branch_equal_to_the_trunk_is_never_landed(self):
        prompt = self.commit("prompt(RA1): generated from post ra1-x", "2026-01-01T00:59:58Z")
        self.trunk()
        self.branch("ra1")                                    # the part's branch: the trunk itself, nothing of its own
        posts = {"ra1-x": self.step("RA1")}
        s = kit._launch.landing_steps(posts)[0]
        self.assertEqual((s["landed"], s["found"]), ("", False), s)
        self.assertFalse(any("marked landed" in x for x in kit._board_facts.land_lines(posts)))
        self.assertEqual(self.writes, [], "nothing stamped")
        self.assertEqual(kit._state.landed(posts["ra1-x"], "ra1-x").open, "")
        self.assertEqual(kit._state.landed(posts["ra1-x"], "ra1-x")._own_commits(prompt, "ra1"), [])

    def test_stress_I1_the_trunk_moving_into_the_branch_after_launch_is_not_its_work(self):
        self.commit("prompt(RA1): generated", "2026-01-01T00:59:58Z")
        self.commit("prompt(RA1): regenerated, the post changed", AFTER)       # the orchestrator's, after launch
        self.commit("EM3: done (redo log)", AFTER)                             # another step's, after launch
        self.commit("RA10: something else", AFTER)                             # a look-alike part
        self.trunk()
        self.branch("ra1")                                                     # fast-forwarded onto the trunk
        posts = {"ra1-x": self.step("RA1")}
        self.assertEqual(kit._launch.landing_steps(posts)[0]["landed"], "")
        got, _ = self.train_line(posts, "ra1-x")
        self.assertTrue(got and "on the trunk" not in got[0], got)


class LandedButOpen(Repo):
    def landed_step(self):
        self.trunk()
        self.branch("x1")
        own = self.on("x1", "X1: the work", AFTER)
        self.merge("x1", LATER)
        return own, {"x1-post": self.step("X1")}

    def test_I2_a_landed_step_still_in_progress_is_flagged_never_stalled(self):
        own, posts = self.landed_step()
        got, lines = self.train_line(posts, "x1-post")
        self.assertTrue(got, lines)
        self.assertIn("its work is on the trunk (at %s)" % own[:9], got[0])
        self.assertIn("kit.py step complete x1-post", got[0])
        text = "\n".join(lines)
        self.assertNotIn("stalled", text)
        self.assertEqual(len([x for x in lines if "x1-post" in x]), 1, "no relaunch or location lines under it: %s" % lines)
        stale = "\n".join(kit._steps.train_lines(posts, now="2026-02-01T00:00:00Z"))
        self.assertIn("its work is on the trunk", stale)
        self.assertNotIn("is its session alive", stale)

    def test_I2_an_integration_record_naming_the_step_counts(self):
        self.trunk()
        self.branch("q1")
        self.on("q1", "Q1: queue work", AFTER)
        squash = self.commit("IA1: integrate Q1 (queue) from branch q1, squashed", LATER)   # no ancestry to q1
        self.trunk()
        p = self.step("Q1", integrated={"state": "on the trunk", "commit": squash, "by": "ia1-x", "why": "squashed"})
        got, _ = self.train_line({"q1-post": p}, "q1-post")
        self.assertIn("its work is on the trunk (at %s)" % squash[:9], got[0])

    def test_stress_I2_partial_landing_and_a_false_integration_record_are_not_flagged(self):
        own, posts = self.landed_step()
        self.on("x1", "X1: more work, not landed", LATER)                      # its newest own commit is not on the trunk
        kit._state.forget()
        got, _ = self.train_line(posts, "x1-post")
        self.assertNotIn("its work is on the trunk", got[0])
        prompt = self.commit("prompt(B2): generated", "2026-01-01T00:59:58Z")
        self.trunk()
        self.branch("b2", prompt)
        p = self.step("B2", integrated={"state": "on the trunk", "commit": prompt, "by": "ia1-x", "why": "0 ahead"})
        got, _ = self.train_line({"b2-post": p}, "b2-post")
        self.assertNotIn("its work is on the trunk", got[0], "IA1 took a prompt commit as the step's")
        self.assertIn("git shows no commit of its own there", got[0])


class FalseStamps(Repo):
    def test_I3_a_false_landed_stamp_is_undone_and_the_step_checked_again(self):
        prompt = self.commit("prompt(B2): generated from post b2-post", "2026-01-01T00:59:58Z")
        self.trunk()
        self.branch("b2")
        self.on("b2", "B2: receive seeds a fresh server", AFTER)
        self.merge("b2", LATER)
        posts = {"b2-post": self.step("B2", landed=prompt, landed_at=LAUNCH)}
        out = kit._board_facts.land_lines(posts)
        self.assertTrue(any("landed stamp (at %s) was false" % prompt[:9] in x and "undone" in x for x in out), out)
        undo = [w for w in self.writes if w[3].get("landed_undone")]
        self.assertEqual(len(undo), 1, self.writes)
        self.assertEqual(undo[0][3]["landed"], "")
        self.assertEqual(undo[0][3]["landed_undone"]["sha"], prompt)
        self.assertTrue(any("is on the trunk" in x and "marked landed" in x for x in out), "checked against git again")

    def test_stress_I3_a_stamp_off_the_trunk_goes_a_reviewed_one_stays(self):
        self.trunk()
        self.branch("w1")
        off = self.on("w1", "checkpoint(w1-post): saved", AFTER)               # never merged
        p = self.step("W1", landed=off)
        self.assertIs(kit._state.landed(p, "w1-post").stamp, False)
        self.assertEqual(kit._step_new.resume_check({"w1-post": p})[:1],
                         ["W1 (`w1-post`): stamped landed at %s, which is not on the trunk" % off[:9]])
        base = self.git("rev-parse", "main")
        r = self.step("R1", landed=base, review_commit=base)                   # the commit its review read
        self.assertIs(kit._state.landed(r, "r1-post").stamp, True)
        old = self.step("O1", landed=base, launched_at="", created_at="")     # nothing to tell by: kept as written
        self.assertIsNone(kit._state.landed(old, "o1-post").stamp)


class SharedBranch(Repo):
    def test_I4_on_a_shared_branch_only_commits_naming_the_step_are_its_own(self):
        self.trunk()
        self.branch("orch6")
        self.on("orch6", "orchestrator state: hand-over 5 -> 6", AFTER)
        self.merge("orch6", AFTER)
        posts = {"g2-post": self.step("G2", branch="orch6")}
        self.assertEqual(kit._launch.landing_steps(posts)[0]["landed"], "")
        got, _ = self.train_line(posts, "g2-post")
        self.assertNotIn("its work is on the trunk", got[0])
        own = self.on("orch6", "G2: goal-test counts a git subprocess", LATER)
        self.merge("orch6", LATER)
        self.on("orch6", "orchestrator state: launched X9", "2026-01-01T04:00:00Z")   # the tip never lands whole
        kit._state.forget()
        got, _ = self.train_line(posts, "g2-post")
        self.assertIn("its work is on the trunk (at %s)" % own[:9], got[0])

    def test_stress_I4_look_alike_names_are_not_the_step(self):
        p = self.step("GT2")
        for subj in ("GT20: other", "XGT2 thing", "gt2x", "prompt(GT2): regenerated"):
            self.assertFalse(kit._state._names(subj, p, "gt2-post") and not subj.startswith("prompt("), subj)
        for subj in ("GT2: done", "Land gt2 now", "checkpoint(gt2-post): saved", "fix (GT2)"):
            self.assertTrue(kit._state._names(subj, p, "gt2-post"), subj)


class RedDated(Repo):
    def red(self, created):
        return {"title": "Red on main: tests/test_b.py", "red_on_main": "tests/test_b.py", "status": "planned",
                "created_at": created}

    def test_I5_a_red_entry_says_its_age_and_the_trunk_commits_since(self):
        self.commit("A1: one", AFTER)
        self.commit("A2: two", LATER)
        self.trunk()
        posts = {"red-b": self.red(LAUNCH)}
        out = [x for x in kit._step_new.red_main_lines(posts, close=False) if "`red-b`" in x]
        self.assertEqual(len(out), 1, out)
        self.assertIn("filed %d h ago" % ((kit._launch._epoch(kit._steps._now_z()) - kit._launch._epoch(LAUNCH)) // 3600), out[0])
        self.assertIn("2 trunk commit(s) since, not rechecked: `kit.py step drop red-b`", out[0])

    def test_stress_I5_a_fresh_or_undated_red_entry_has_no_rerun_line(self):
        self.trunk()
        out = kit._step_new.red_main_lines({"red-b": self.red(LATER)}, close=False)
        self.assertFalse(any("not rechecked" in x for x in out), out)
        self.assertTrue(any("filed" in x for x in out), out)
        out = kit._step_new.red_main_lines({"red-b": self.red("")}, close=False)
        self.assertTrue(any("`red-b`" in x and "filed" not in x for x in out), out)


class TheCheck(Repo):
    def test_stress_I7_the_check_fails_when_resume_lists_a_landed_step_as_open(self):
        self.trunk()
        self.branch("x1")
        self.on("x1", "X1: the work", AFTER)
        self.merge("x1", LATER)
        posts = {"x1-post": self.step("X1")}
        self.assertEqual(kit._step_new.resume_check(posts), [])
        with mock.patch.object(kit._state.Landed, "open", new_callable=mock.PropertyMock, return_value=""):
            bad = kit._step_new.resume_check(posts)                                      # resume as it was: no word of it
        self.assertEqual(len(bad), 1, bad)
        self.assertIn("its own work is on the trunk", bad[0])

    def test_stress_I7_the_command_exits_non_zero_on_a_false_line(self):
        prompt = self.commit("prompt(B2): generated", "2026-01-01T00:59:58Z")
        self.trunk()
        self.branch("b2")
        board = os.path.join(self.d, "board.db")
        import sqlite3
        c = sqlite3.connect(board)
        c.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, data TEXT, PRIMARY KEY (collection, doc_id))")
        c.execute("INSERT INTO docs VALUES ('posts', 'b2-post', ?)", (json.dumps(self.step("B2", landed=prompt)),))
        c.commit()
        c.close()
        os.makedirs(os.path.join(self.d, "scripts"))
        for f in ("kit.py", "test_guard.py"):                       # kit's ROOT: this repo (a test run needs its guard)
            shutil.copy(str(ROOT / ("scripts" if f == "kit.py" else "kit") / f), os.path.join(self.d, "scripts", f))
        shutil.copytree(str(ROOT / "kit" / "kitcore"), os.path.join(self.d, "kit", "kitcore"))   # P3.4b: kit.py's modules, where it looks
        r = subprocess.run([sys.executable, "-I", os.path.join(self.d, "scripts", "kit.py"), "resume", "--check", "--db", board],
                           cwd=self.d, capture_output=True, text=True, env=dict(os.environ, KIT_TEST="1"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("B2 (`b2-post`): stamped landed at %s, which holds no commit of its own" % prompt[:9], r.stdout + r.stderr)


class IntentReadOnTheStepsBranch(Repo):
    """I9 (orchestrator 9's refusal, 2026-12-05): done run from a checkout that already merged the step's branch reads
    the step's first code commit on that branch, never the trunk's own commits since the launch."""

    def code(self, name, msg, date, branch="main"):
        self.git("checkout", "-q", branch)
        Path(self.d, name).write_text(msg + "\n")
        self.git("add", name)
        self.git("commit", "-q", "-m", msg, date=date)
        if branch != "main":
            self.git("update-ref", "refs/remotes/origin/%s" % branch, branch)
        self.git("checkout", "-q", "main")

    def post(self):
        p = self.step("S1", branch="s1", started_at=LAUNCH,
                      intent={"at": "2026-01-01T01:30:00Z", "goal": "g", "real": "none: test",
                              "found": ["f"], "rules": ["r"],
                              "cases": [{"id": "I1", "text": "a"}, {"id": "I2", "text": "b"},
                                        {"id": "I3", "text": "c", "outside": True}]})
        p["_id"] = "s1-post"
        return p

    def late(self, p):
        return [e for e in kit._form.check_intent(p, root=self.d) if "after the step's first code commit" in e]

    def test_I9_a_merged_step_is_judged_on_its_own_branch(self):
        self.trunk()
        self.branch("s1")
        self.code("other.py", "OTHER: trunk code by another step", "2026-01-01T01:10:00Z")   # before the intent
        self.code("mine.py", "S1: my code", AFTER, branch="s1")                              # after the intent
        self.merge("s1", LATER)                                                              # the orchestrator merged it
        self.assertEqual(self.late(self.post()), [])

    def test_stress_I9_code_before_the_intent_on_its_branch_is_still_refused(self):
        self.trunk()
        self.branch("s1")
        self.code("mine.py", "S1: code before the intent", "2026-01-01T01:10:00Z", branch="s1")
        self.merge("s1", LATER)
        # P2.2 (18469d1b1): the intent's date is no longer judged; code before the audit is refused by stage_gate
        # (tests/test_stage_gate.py) and done's check 2. What this case protects now: no late-code error from the intent.
        self.assertEqual(self.late(self.post()), [])


class LiveBoard(unittest.TestCase):
    def test_I7_goal_the_live_board_after_a_resume_has_no_line_false_against_git(self):
        """(asked chat 2026-12-04) The live board copy and this repo: once resume has run (its land section undoes
        false stamps), `resume --check` finds no open step whose own work is on the trunk shown without saying so, and
        no false stamp. Nothing is written to the real board."""
        if not kit._launch._git_ok("rev-parse", "-q", "--verify", "refs/remotes/origin/main"):
            self.skipTest("no origin/main in this clone")
        posts = kit._steps._all_posts()
        if not any(isinstance(p, dict) and p.get("part") for p in posts.values()):
            self.skipTest("no board copy here")
        saved, writes = kit._steps._board_write, []
        kit._steps._board_write = lambda *a, **k: writes.append(a) or True
        kit._state.forget()
        try:
            kit._board_facts.land_lines(posts)                     # what every resume runs: false stamps undone (in memory here)
            bad = kit._step_new.resume_check(posts)
        finally:
            kit._steps._board_write = saved
        self.assertEqual(bad, [], "\n".join(bad))
        self.assertTrue(all(w[1] == "posts" for w in writes))


class ShallowClone(unittest.TestCase):
    """I8 (orchestrator 8, comment orch8-resume-accuracy-0345): a red is confirmed on main only with its whole history."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import run_all_tests
        self.rat = run_all_tests
        self.d = tempfile.mkdtemp(prefix="kit-ra1-shallow-")
        self.addCleanup(lambda: shutil.rmtree(self.d, True))
        self.src = os.path.join(self.d, "src")
        g = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", self.src]
        subprocess.run(["git", "init", "-q", "-b", "main", self.src], check=True)
        os.makedirs(os.path.join(self.src, "tests"))
        Path(self.src, "tests", "test_x.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test(self): pass\n")
        subprocess.run(g + ["add", "-A"], check=True)
        for i in range(3):
            subprocess.run(g + ["commit", "-q", "--allow-empty", "-m", "c%d" % i], check=True)
        self.clone = os.path.join(self.d, "clone")
        subprocess.run(["git", "clone", "-q", "--depth", "1", "file://" + self.src, self.clone], check=True)

    def shallow(self):
        return subprocess.run(["git", "-C", self.clone, "rev-parse", "--is-shallow-repository"], capture_output=True,
                              text=True).stdout.strip() == "true"

    def test_I8_a_shallow_clone_fetches_its_whole_history_before_confirming(self):
        self.assertTrue(self.shallow())
        self.assertTrue(self.rat.full_history(self.clone))
        self.assertFalse(self.shallow(), "unshallowed")

    def test_stress_I8_a_clone_that_stays_shallow_confirms_no_red(self):
        subprocess.run(["git", "-C", self.clone, "remote", "set-url", "origin", os.path.join(self.d, "gone")], check=True)
        self.assertFalse(self.rat.full_history(self.clone))
        sha = subprocess.run(["git", "-C", self.clone, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        work = os.path.join(self.d, "work")
        os.makedirs(work)
        m = self.rat.MainCheck(sha, dict(os.environ), work, root=self.clone, times=1)
        try:
            self.assertIsNone(m.red("tests/test_x.py", [sys.executable, "-c", "raise SystemExit(1)"]),
                              "a red confirmed on a cut history")
        finally:
            m.close()


if __name__ == "__main__":
    unittest.main()
