"""P3.1f (audit 2, #7; owner, 2026-12-08): a landed stamp is the step's own work, and a "built into PX" note is proved.

Audit 2 found ls1 "complete" at a merge of the trunk into sw1, st1 "complete: landed at" EM3's commit, and cl66, bg1
and r9 "held: built into PX" while none of their branch's functions are on the trunk. `kit.py facts` (follow_facts)
now corrects each, with the reason, from git alone:
- a stamp (the `landed` field, or "landed at <sha>" in the status) is false when none of the branch's own commits is in
  it (ancestry or `git cherry` patch id), its subject does not name the step, and none of the functions the branch adds
  is on the trunk (a squash landing keeps its functions, so it is never called false);
- a "built into PX" note is unproved when PX is not done on the trunk: its post not complete, or its row in the trunk's
  plan table not done (P3.9, owner 2026-12-09: proved on the plan, never by counting the old branch's function names;
  a simpler rewrite read as "not built", `ow1`).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import stamps  # noqa: E402

LAUNCH = "2020-01-01T00:00:00Z"


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          capture_output=True, text=True, check=True).stdout.strip()


class Repo(unittest.TestCase):
    """main with core.py; branch `xs1` adds def xs_feature in xs.py (2 commits); main moves on with other work."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="p31f-")
        self.addCleanup(shutil.rmtree, self.d, True)
        git(self.d, "init", "-q", "-b", "main")
        self.put("core.py", "def core():\n    return 1\n")
        git(self.d, "commit", "-qm", "base")
        git(self.d, "checkout", "-qb", "xs1")
        self.put("xs.py", "def xs_feature():\n    return 2\n")
        git(self.d, "commit", "-qm", "XS1: the feature")
        self.put("xs.py", "def xs_feature():\n    return 3\n\n\ndef xs_helper():\n    return 4\n")
        git(self.d, "commit", "-qm", "XS1: its helper")
        git(self.d, "checkout", "-q", "main")
        self.put("other.py", "def other():\n    return 5\n")
        git(self.d, "commit", "-qm", "EM3: other work")
        self.other = git(self.d, "rev-parse", "HEAD")
        self.post = {"part": "XS1", "branch": "xs1", "launched_at": LAUNCH, "created_at": LAUNCH}

    def put(self, rel, txt):
        with open(os.path.join(self.d, rel), "w") as fh:
            fh.write(txt)
        git(self.d, "add", rel)

    def check(self, post=None, posts=None):
        return stamps.check(post or self.post, "xs1-the-feature", root=self.d, trunk="main", posts=posts)

    def plan(self, status):
        os.makedirs(os.path.join(self.d, "docs"), exist_ok=True)
        self.put("docs/CLEANUP-PLAN.md", "| PR | Title | Status |\n|---|---|---|\n| P3.4 | the pieces | %s |\n" % status)
        git(self.d, "commit", "-qm", "plan: P3.4 " + status)

    def test_a_stamp_at_another_steps_commit_is_corrected_with_its_reason(self):
        self.post.update(status="complete: landed at " + self.other[:9])
        f = self.check()
        self.assertIsNotNone(f)
        self.assertTrue(f["fields"]["status"].startswith("stalled: its landed stamp %s held none of its own work" % self.other[:9]), f)
        self.assertIn("0 of 2 commits of xs1", f["fields"]["status"])
        self.assertEqual(f["fields"]["landed"], "")
        self.assertEqual(f["fields"]["landed_undone"]["sha"], self.other[:9])

    def test_the_landed_field_is_read_too(self):
        self.post.update(status="complete", landed=self.other)
        self.assertIsNotNone(self.check())

    def test_a_real_merge_holds_its_own_work(self):
        git(self.d, "merge", "-q", "--no-ff", "-m", "Land XS1 (xs1)", "xs1")
        self.post.update(status="complete: landed at " + git(self.d, "rev-parse", "--short=9", "HEAD"))
        self.assertIsNone(self.check())

    def test_a_stamp_found_true_is_not_read_again_until_its_branch_moves(self):
        """P3.9: facts runs on every queue, launch and land; a true stamp is kept in BT2's cache for its branch's tip."""
        git(self.d, "merge", "-q", "--no-ff", "-m", "Land XS1 (xs1)", "xs1")
        self.post.update(status="complete: landed at " + git(self.d, "rev-parse", "--short=9", "HEAD"))
        self.assertIsNone(self.check())
        calls, real = [], stamps._git
        stamps._git = lambda *a, **k: (calls.append(a[1]), real(*a, **k))[1]
        try:
            self.assertIsNone(self.check())
            self.assertNotIn("log", calls, "the branch was read again")
            git(self.d, "checkout", "-q", "xs1")
            self.put("xs3.py", "x = 3\n")
            git(self.d, "commit", "-qm", "XS1: more")
            git(self.d, "checkout", "-q", "main")
            self.check()
            self.assertIn("log", calls, "a moved branch is read again")
        finally:
            stamps._git = real

    def test_stress_a_squash_landing_with_its_functions_is_never_false(self):
        git(self.d, "merge", "-q", "--squash", "xs1")
        git(self.d, "commit", "-qm", "integrate several steps")
        self.post.update(status="complete: landed at " + git(self.d, "rev-parse", "--short=9", "HEAD"))
        self.assertIsNone(self.check())

    def test_stress_a_cherry_picked_patch_counts_as_its_own(self):
        first = git(self.d, "rev-parse", "xs1~1")
        git(self.d, "cherry-pick", first)
        self.post.update(status="complete: landed at " + git(self.d, "rev-parse", "--short=9", "HEAD"))
        self.assertIsNone(self.check())

    def test_built_into_a_step_not_done_on_the_trunk_is_unproved(self):
        self.plan("todo")
        self.post.update(status="held: built into P3.4 (sessions.py)")
        f = self.check()
        self.assertIsNotNone(f)
        st = f["fields"]["status"]
        self.assertTrue(st.startswith("held: not built into P3.4: not done on the trunk (the plan: todo)"), st)
        self.assertIn("branch xs1", st)

    def test_built_into_a_step_done_in_the_plan_stands(self):
        self.plan("done (to verify by Antigravity)")
        self.post.update(status="held: built into P3.4 (sessions.py)")
        self.assertIsNone(self.check())

    def test_ow1_a_simpler_rewrite_with_none_of_the_old_names_stands(self):
        """ow1: PX rebuilt the feature in its own simpler form; not one of the old branch's function names is on the trunk."""
        self.put("simpler.py", "def one_feature():\n    return 9\n")
        git(self.d, "commit", "-qm", "P3.4: the feature, simpler")
        self.plan("done")
        self.post.update(status="held: built into P3.4")
        self.assertIsNone(self.check())

    def test_built_into_a_step_whose_post_is_complete_stands(self):
        self.post.update(status="held: built into P3.4")
        board = {"p34-pieces": {"part": "P3.4", "status": "complete: landed at abc1234"}}
        self.assertIsNone(self.check(posts=board))
        board["p34-pieces"]["status"] = "in progress"
        self.assertIn("its post: in progress", self.check(posts=board)["fields"]["status"])

    def test_stress_no_branch_no_launch_or_an_open_step_is_left_alone(self):
        self.assertIsNone(self.check(dict(self.post, status="in progress")))
        self.assertIsNone(self.check({"part": "XS1", "status": "complete: landed at " + self.other[:9]}))
        self.assertIsNone(self.check(dict(self.post, branch="nope", status="complete: landed at " + self.other[:9])))

    def test_stress_already_corrected_is_not_rewritten(self):
        self.post.update(status="complete: landed at " + self.other[:9])
        self.post.update(self.check()["fields"])
        self.assertIsNone(self.check())


    def test_stress_another_steps_checkpoint_on_the_branch_is_not_its_work(self):
        git(self.d, "merge", "-q", "--no-ff", "-m", "Merge remote-tracking branch 'origin/main' into the feature", "xs1")
        landed = git(self.d, "rev-parse", "--short=9", "HEAD")
        git(self.d, "checkout", "-q", "xs1")
        git(self.d, "merge", "-q", "main")
        self.put("stray.py", "x = 1\n")
        git(self.d, "commit", "-qm", "checkpoint(ls4-another-step): saved by the save hook")
        git(self.d, "checkout", "-q", "main")
        self.post.update(status="complete: landed at " + landed)
        self.assertIsNone(self.check())

    def test_stress_the_old_names_on_the_trunk_do_not_prove_a_built_into(self):
        """Names prove nothing either way: the trunk defines every function of the branch, PX is still todo."""
        self.put("rebuilt.py", "def xs_feature():\n    return 9\n\n\ndef xs_helper():\n    return 9\n")
        git(self.d, "commit", "-qm", "P3.4: rebuilt")
        self.plan("todo")
        self.post.update(status="held: built into P3.4")
        self.assertIn("not built into P3.4: not done on the trunk", self.check()["fields"]["status"])

    def test_stress_built_into_two_steps_needs_both_done(self):
        os.makedirs(os.path.join(self.d, "docs"), exist_ok=True)
        self.put("docs/CLEANUP-PLAN.md", "| PR | Title | Status |\n|---|---|---|\n| P3.4 | a | done |\n| P5.1 | b | todo |\n")
        git(self.d, "commit", "-qm", "plan")
        self.post.update(status="held: built into P5.1 + P3.4 (survey + carte)")
        self.assertIn("not done on the trunk (P5.1: the plan: todo)", self.check()["fields"]["status"])
        self.post.update(status="held: built into P3.4 + P3.4")
        self.assertIsNone(self.check())

    def test_stress_a_step_nobody_names_is_unproved(self):
        self.post.update(status="held: built into ZZ9")
        self.assertIn("neither the board nor the plan names it", self.check()["fields"]["status"])

    def test_stress_other_steps_commits_on_a_shared_branch_are_not_its_work(self):
        git(self.d, "merge", "-q", "--no-ff", "-m", "Merge remote-tracking branch 'origin/main' into the feature", "xs1")
        landed = git(self.d, "rev-parse", "--short=9", "HEAD")
        git(self.d, "checkout", "-q", "xs1")
        git(self.d, "merge", "-q", "main")
        for msg in ("R7: prompt (another step)", "review CR-r5-2: its mutation script"):
            self.put("other_%d.py" % len(msg), "x = 1\n")
            git(self.d, "commit", "-qm", msg)
        git(self.d, "checkout", "-q", "main")
        self.post.update(status="complete: landed at " + landed)
        self.assertIsNone(self.check())
        old = dict(self.post, launched_at="2999-01-01T00:00:00Z", created_at="2999-01-01T00:00:00Z")
        self.assertIsNone(self.check(old), "a commit made before the step was launched is not its own")


    def test_stress_on_a_branch_not_named_for_it_only_commits_naming_it_count(self):
        git(self.d, "branch", "-m", "xs1", "feat/shared")
        self.post.update(branch="feat/shared", status="complete: landed at " + self.other[:9])
        f = self.check()
        self.assertIsNotNone(f, "XS1's own commits name it: its false stamp is still found")
        git(self.d, "checkout", "-q", "feat/shared")
        git(self.d, "reset", "-q", "--soft", "HEAD~2")
        git(self.d, "commit", "-qm", "board_server: gzip responses")
        git(self.d, "checkout", "-q", "main")
        self.assertIsNone(self.check(), "a shared branch's commit that names no step is nobody's own work")

    def test_stress_a_checkpoint_made_after_the_stamp_is_newer_work_not_a_false_stamp(self):
        git(self.d, "merge", "-q", "--no-ff", "-m", "Merge remote-tracking branch 'origin/main' into the feature", "xs1")
        landed = git(self.d, "rev-parse", "--short=9", "HEAD")
        git(self.d, "checkout", "-q", "xs1")
        git(self.d, "merge", "-q", "main")
        self.put("later.py", "def later_on():\n    return 1\n")
        r = subprocess.run(["git", "-C", self.d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                            "commit", "-qm", "checkpoint(xs1-the-feature): saved by the save hook"], capture_output=True, text=True,
                           env=dict(os.environ, GIT_COMMITTER_DATE="2090-01-01T00:00:00Z",
                                    GIT_AUTHOR_DATE="2090-01-01T00:00:00Z"))
        self.assertEqual(r.returncode, 0, r.stderr)
        git(self.d, "checkout", "-q", "main")
        self.post.update(status="complete: landed at " + landed)
        self.assertIsNone(self.check())


    def test_a_stamp_older_than_the_steps_launch_is_false(self):
        """st1: stamped at EM3's commit, made before st1 was launched: every commit of st1's is later."""
        git(self.d, "checkout", "-q", "xs1")
        self.put("xs.py", "def xs_feature():\n    return 30\n")
        r = subprocess.run(["git", "-C", self.d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                            "commit", "-qm", "XS1: the real work"], capture_output=True, text=True,
                           env=dict(os.environ, GIT_COMMITTER_DATE="2090-01-01T00:00:00Z", GIT_AUTHOR_DATE="2090-01-01T00:00:00Z"))
        self.assertEqual(r.returncode, 0, r.stderr)
        git(self.d, "checkout", "-q", "main")
        self.post.update(status="complete: landed at " + self.other[:9], launched_at="2080-01-01T00:00:00Z")
        f = self.check()
        self.assertIsNotNone(f)
        self.assertIn("made before the step was launched", f["fields"]["status"])

    def test_facts_writes_the_correction_with_its_reason(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import kit  # noqa: F401  (registers kit's globals for the kitcore modules)
        from kitcore import board_facts
        self.post.update(status="complete: landed at " + self.other[:9], title="the feature")
        posts = {"xs1-the-feature": dict(self.post)}
        ch = board_facts.follow_facts(posts, alive={}, write=False, root=self.d, deepen=False)
        hit = [c for c in ch if c["post"] == "xs1-the-feature"]
        self.assertEqual(len(hit), 1, ch)
        self.assertEqual(hit[0]["state"], "stamp")
        self.assertIn("held none of its own work", hit[0]["to"])
        self.assertTrue(posts["xs1-the-feature"]["status"].startswith("stalled: its landed stamp"))


    def test_facts_reads_a_held_built_into_note_too(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import kit  # noqa: F401
        from kitcore import board_facts
        self.plan("todo")
        self.post.update(status="held: built into P3.4 (sessions.py)", title="the feature", train="t")
        ch = board_facts.follow_facts({"xs1-the-feature": dict(self.post)}, alive={}, write=False, root=self.d, deepen=False)
        self.assertTrue([c for c in ch if c["state"] == "stamp" and "not built into P3.4" in c["to"]], ch)


if __name__ == "__main__":
    unittest.main()
