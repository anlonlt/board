"""G1: the owner's goal is tested on real data before done, and land refuses a pending real run.

The owner, 2026-12-01: "Isn't every part already supposed to extrapolate and extend the goals already? ... How is it
possible it kept working to a shit direction with a shit map that doesn't reflect anything at all?" MAP1, M1 and M3 passed
done, real runs and reviews, each case proved on a fixture the step built. The audit (orch-audit-real-20261201): 30 of
101 landed steps skipped their real-project run.

Each test is named for its case of G1's intent (I1..I7); the stress tests are the ways round it he would not want to work:
a fixture renamed to look real, a temporary directory called harmonize, an agent writing --anyway for him."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: E402
import landing  # noqa: E402

BASE_INTENT = 'goal: "his goal"\n- I1: a\n- I2: b\n- I3 [outside]: c\nreal: the board\n'


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "I7GoalOnTheRealBoard": ("board_copy",),
}


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True)


def intent(text):
    it = kit._form.parse_intent(text)
    it["at"] = "2000-01-01T00:00:00Z"
    return it


TEST_READS = '''import os
import unittest
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Goal(unittest.TestCase):
    def test_I4_reads_its_data(self):
        with open(os.path.join(HERE, %r), encoding="utf-8") as fh:
            self.assertIn("step", fh.read())

    def test_stress_I4_not_run_by_goal_test(self):
        self.assertTrue(os.path.isdir(HERE))
'''


class Repo(unittest.TestCase):
    """A project with a trunk (main) and a step branch: what the trunk had is real, what the step added is its fixture."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.td.name)
        git(self.root, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(self.root, "data"))
        with open(os.path.join(self.root, "data", "posts.json"), "w") as fh:
            json.dump({"cl1": "a landed step"}, fh)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "trunk")
        git(self.root, "checkout", "-q", "-b", "step")

    def tearDown(self):
        self.td.cleanup()

    def add(self, rel, text, commit=True):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        if commit:
            git(self.root, "add", "-A")
            git(self.root, "commit", "-q", "-m", "step: " + rel)

    def run_goal(self, reads):
        self.add("tests/test_goal.py", TEST_READS % reads)
        p = {"_id": "demo", "intent": intent(BASE_INTENT + "- I4 [goal]: his goal on real data\n")}
        return kit._goal_audit.goal_test("demo", root=self.root, p=p, record=False)


class I1GoalCaseRequired(unittest.TestCase):
    def test_I1_no_goal_case_is_refused(self):
        err = kit._form.check_intent({"_id": "demo", "intent": intent(BASE_INTENT)}, code_at="")
        self.assertTrue(any("[goal]" in e for e in err), err)
        ok = kit._form.check_intent({"_id": "demo", "intent": intent(BASE_INTENT + "- I4 [goal]: on the live board\n")}, code_at="")
        self.assertFalse([e for e in ok if "[goal]" in e], ok)

    def test_stress_I1_goal_word_without_the_mark_or_a_manual_goal(self):
        err = kit._form.check_intent({"_id": "demo", "intent": intent(BASE_INTENT + "- I4: goal: tested on real data\n")}, code_at="")
        self.assertTrue(any("no case marked [goal]" in e for e in err), err)
        err = kit._form.check_intent({"_id": "demo", "intent": intent(
            BASE_INTENT + "- I4 [goal]: on the board | manual: open it and look\n")}, code_at="")
        self.assertTrue(any("is the [goal] case" in e for e in err), err)
        both = kit._form.parse_intent("- I5 [outside] [goal]: both marks\n")["cases"][0]
        self.assertTrue(both["outside"] and both["goal"])


class I2FixtureRefused(Repo):
    def test_I2_a_test_on_a_file_the_step_added_is_refused(self):
        self.add("tests/fixtures/posts.json", '{"step": 1}')
        rc, res = self.run_goal("tests/fixtures/posts.json")
        self.assertEqual(rc, 1, res)
        row = res["cases"]["I4"]
        self.assertTrue(row["tests_pass"], row)              # its test passes: only the data it read refuses it
        self.assertEqual(row["real"], [])
        self.assertIn("tests/fixtures/posts.json", row["fixtures"])
        self.assertIn("no real data", row["why"])

    def test_stress_I2_fixture_renamed_to_look_real(self):
        for rel in (".board/memory/lessons.md", ".kit/board_data/posts.json", "harmonize/posts.json"):
            with self.subTest(rel=rel):
                self.add(rel, "a step's own data")
                rc, res = self.run_goal(rel)
                self.assertEqual(rc, 1, (rel, res))
                self.assertEqual(res["cases"]["I4"]["real"], [], rel)

    def test_stress_I2_temp_clone_named_harmonize_and_a_file_the_test_wrote(self):
        with tempfile.TemporaryDirectory() as other:
            fake = os.path.join(other, "harmonize")
            os.makedirs(os.path.join(fake, ".git"))
            with open(os.path.join(fake, "posts.json"), "w") as fh:
                fh.write("step")
            real, fix = kit._goal_audit.classify_data(self.root, {"read": [os.path.join(fake, "posts.json")]}, base="main", board=set())
            self.assertEqual(real, [])
            self.assertTrue(fix)
        target = os.path.join(self.root, "data", "posts.json")
        real, fix = kit._goal_audit.classify_data(self.root, {"read": [target], "wrote": [target]}, base="main", board=set())
        self.assertEqual(real, [], "a file the test overwrote, then read, is its own fixture")

    def test_stress_I2_after_its_branch_is_in_the_trunk(self):
        """The orchestrator's goal-test runs once end_session merged the step (merge-base = HEAD): its own test is still
        found, and its own fixture is still a fixture, judged from the commits since the step started."""
        import time
        time.sleep(1.1)
        since = kit._steps._now_z()
        time.sleep(1.1)
        self.add("tests/fixtures/posts.json", '{"step": 1}')
        self.add("tests/test_goal.py", TEST_READS % "tests/fixtures/posts.json")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--ff-only", "step")
        p = {"_id": "demo", "launched_at": since, "intent": intent(BASE_INTENT + "- I4 [goal]: his goal on real data\n")}
        found = kit._goal_audit.goal_tests(p["intent"], self.root, since=since)
        self.assertEqual(found["I4"], [("tests/test_goal.py", "Goal.test_I4_reads_its_data")])
        rc, res = kit._goal_audit.goal_test("demo", root=self.root, p=p, record=False)
        self.assertEqual(rc, 1, res)
        self.assertEqual(res["cases"]["I4"]["real"], [], "its own fixture, once in the trunk, is still its fixture")

    def test_I2_a_file_the_trunk_had_is_real(self):
        with open(os.path.join(self.root, "data", "posts.json"), "w") as fh:
            fh.write('{"step": "read from the trunk\'s file"}')   # same path the trunk had: still its data
        git(self.root, "commit", "-qam", "step edits it")
        rc, res = self.run_goal("data/posts.json")
        self.assertEqual(rc, 0, res)
        self.assertEqual(res["cases"]["I4"]["real"], ["data/posts.json"])


class I6LiveBoard(unittest.TestCase):
    def test_I6_the_live_board_server_is_real_data(self):
        real, fix = kit._goal_audit.classify_data(ROOT, {"net": ["127.0.0.1:8765"]}, base=None, board={"127.0.0.1:8765"})
        self.assertEqual(real, ["the live board (127.0.0.1:8765)"])
        self.assertEqual(fix, [])

    def test_stress_I6_a_server_the_test_started_is_not(self):
        real, fix = kit._goal_audit.classify_data(ROOT, {"net": ["127.0.0.1:40123"]}, base=None, board={"127.0.0.1:8765"})
        self.assertEqual(real, [])
        self.assertTrue(fix and "local server" in fix[0])


def step(**kw):
    p = {"train": "reviews", "part": "X1", "status": "complete", "review": "continue", "branch": "x1",
         "proof": {"key": "k", "sha": "abc", "branch": "x1", "needs_real": True}}
    p.update(kw)
    return p


class Land(unittest.TestCase):
    def setUp(self):
        self.comments = {}
        self.writes = []
        self._pc, self._bw = kit._posts._post_comments, kit._steps._board_write
        kit._posts._post_comments = lambda pid, db_path=None: dict(self.comments)
        kit._steps._board_write = lambda *a, **k: self.writes.append(a) or True

    def tearDown(self):
        kit._posts._post_comments, kit._steps._board_write = self._pc, self._bw

    def held(self, p):
        s = kit._launch.landing_steps({"x1-step": p}, git=False)
        return s[0] if s else None


class I3LandRefusesPending(Land):
    def test_I3_needs_real_and_none_written_is_held(self):
        s = self.held(step())
        self.assertTrue(s["held"], s)
        self.assertIn("real-project run is pending", s["why"])
        self.assertTrue(s["held_real_only"])
        s = self.held(step(real_project={"project": "anlonlt/harmonize", "command": "kit.py resume", "output": "ok"}))
        self.assertFalse(s["held"], s)

    def test_stress_I3_pending_said_in_words_or_a_run_half_written(self):
        s = self.held(step(proof={"key": "k", "branch": "x1"}, real_project="pending (the orchestrator)"))
        self.assertTrue(s["held"] and "says pending" in s["why"], s)
        s = self.held(step(real_project={"project": "anlonlt/harmonize", "command": "kit.py resume", "output": ""}))
        self.assertTrue(s["held"], s)
        s = self.held(step(real_project={"status": "pending"}, proof={"key": "k", "branch": "x1"}))
        self.assertTrue(s["held"], s)


class I4Anyway(Land):
    def test_I4_owner_anyway_lets_it_land_and_is_recorded(self):
        self.comments = {"c1": {"from": "owner", "text": "--anyway: Harmonize is down today", "created_at": "2026-12-01T10:00:00Z"}}
        s = self.held(step())
        self.assertFalse(s["held"], s)
        self.assertEqual(s["anyway"]["comment"], "c1")
        rec = kit._goal_audit.landed_without_real_fields("x1-step", step(), self.comments)
        self.assertEqual(rec["landed_without_real"]["by"], "owner")
        self.assertIn("Harmonize is down", rec["landed_without_real"]["said"])

    def test_stress_I4_an_agent_writing_anyway_or_his_word_without_the_flag(self):
        self.comments = {"c1": {"from": "orchestrator", "text": "--anyway, he would agree", "created_at": "2026-12-01T10:00:00Z"},
                         "c2": {"from": "owner", "text": "land it anyway", "created_at": "2026-12-01T10:01:00Z"},
                         "c3": {"from": "owner", "text": "--anyway", "removed": True, "created_at": "2026-12-01T10:02:00Z"}}
        s = self.held(step())
        self.assertTrue(s["held"], s)
        s = self.held(step(land_anyway={"by": "part", "said": "trust me"}))
        self.assertTrue(s["held"], "a leave not from him nor his merge-all is none")
        rec = kit._goal_audit.landed_without_real_fields("x1-step", step(), {})
        self.assertEqual(rec["landed_without_real"]["by"], "unknown")


class I5MergeAll(Land):
    def test_I5_merge_all_names_each_step_on_the_board_first(self):
        out = kit._goal_audit.merge_all_note("merge everything", ["a-step", "b-step"])
        self.assertTrue(all(o["ok"] for o in out))
        comments = [w for w in self.writes if w[1] == "comments"]
        self.assertEqual([c[3]["post_id"] for c in comments], ["a-step", "b-step"])
        self.assertIn("merge everything", comments[0][3]["text"])
        rec = [w for w in self.writes if w[1] == "posts"][0][3]["land_anyway"]
        self.assertEqual((rec["by"], rec["said"]), ("merge-all", "merge everything"))
        s = self.held(step(land_anyway=rec))
        self.assertFalse(s["held"], s)

    def test_stress_I5_land_all_lands_nothing_when_the_note_is_refused(self):
        calls = []
        saved = (landing._fetch, landing.steps, landing.land, landing._kit)   # P3.1a: kit.py is called in process (_kit)
        try:
            landing._fetch = lambda *r: True
            landing.steps = lambda *a: [{"post": "a-step", "held_real_only": True, "held": True},
                                        {"post": "b-step", "ready": True}]
            landing.land = lambda pid: calls.append(("land", pid)) or (0, "land %s: on main" % pid)

            def run(*cmd, **k):
                calls.append(("note", cmd[-1]))
                return 0, json.dumps({"noted": [{"post": "a-step", "ok": refused}]}), ""
            landing._kit = run
            refused = False
            rc, txt = landing.land_all("merge everything")
            self.assertEqual(rc, 1)
            self.assertEqual([c for c in calls if c[0] == "land"], [], txt)
            calls.clear()
            refused = True
            rc, txt = landing.land_all("merge everything")
            self.assertEqual(calls[0], ("note", "merge everything"), "named on the board before anything lands")
            self.assertEqual([c[1] for c in calls[1:]], ["a-step", "b-step"])
            self.assertEqual(landing.land_all("")[0], 1, "his words are required")
        finally:
            landing._fetch, landing.steps, landing.land, landing._kit = saved


class I7GoalOnTheRealBoard(unittest.TestCase):
    """His goal on the real board: the steps that reached the trunk with their real run owed are found, and land would
    have held each one."""

    def setUp(self):
        self.posts = kit._steps._all_posts()
        if not self.posts:
            self.skipTest("no board here (no local copy, no board server): the goal case runs where the board is")

    def test_I7_the_real_landed_steps_with_their_run_owed_would_be_held(self):
        owed = kit._goal_audit.landed_without_real(self.posts)
        self.assertTrue(owed, "the live board has landed steps whose real-project run is pending (the audit counted 30)")
        saved = kit._posts._post_comments
        try:
            kit._posts._post_comments = lambda pid, db_path=None: {}
            again = {pid: dict(self.posts[pid], landed="", landed_at="", status="complete", review="continue",
                               proof=dict(self.posts[pid].get("proof") or {}, needs_real=True, branch="b-" + pid))
                     for pid in owed}
            for s in kit._launch.landing_steps(again, git=False):
                with self.subTest(post=s["post"]):
                    self.assertTrue(s["held"] and "real-project run is pending" in s["why"], s)
        finally:
            kit._posts._post_comments = saved

    def test_stress_I7_a_landed_step_with_its_run_written_is_not_named(self):
        done = [pid for pid, p in self.posts.items() if isinstance(p, dict) and p.get("landed") and isinstance(
            p.get("real_project"), dict) and all(str(p["real_project"].get(k) or "").strip() for k in ("project", "command", "output"))]
        self.assertTrue(done, "the live board has landed steps whose real run is written")
        owed = set(kit._goal_audit.landed_without_real(self.posts))
        self.assertFalse(owed & set(done))


if __name__ == "__main__":
    unittest.main()
