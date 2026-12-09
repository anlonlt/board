"""P4.0 (owner, 2026-12-08; audit 1): fix kinds and found work are recorded again, at the landing.

P3.1a deleted M10's records at `done` (`record_step_fix`, `scan_fix_commits`) and M19's `found_work` with no reason;
P4.1's "repeated fixes become checks" reads exactly that record. No `done` check comes back (rule 3): `land` writes the
landing's one batch into the ledger in the merged tree, committed before the push (`landing.land_record`):
- the post's `fixes` (`<kind>: <what was broken>`) and each branch commit's `Fix-kind:` line: one fix of its kind each,
  once per source; a commit that says it fixes a bug without its kind is said, not refused;
- each line of found work (handoff, not_checked, body) that no step on the board holds: an observation with its post.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402  (registers kit's globals for the kitcore modules)
from kitcore import landing, sessions  # noqa: E402
from kitcore import memory as _mem  # noqa: E402

led = _mem._load_ledger_mod()


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          capture_output=True, text=True, check=True).stdout.strip()


class LandRecord(unittest.TestCase):
    """A merged tree `w`: the trunk with a ledger; the step's branch with a fix commit, merged."""

    def setUp(self):
        self.w = tempfile.mkdtemp(prefix="p40-")
        self.addCleanup(shutil.rmtree, self.w, True)
        git(self.w, "init", "-q", "-b", "main")
        self.md = os.path.join(self.w, landing._memory_rel())
        led.init_ledger(self.md)
        git(self.w, "add", "-A")
        git(self.w, "commit", "-qm", "base")
        self.base = git(self.w, "rev-parse", "HEAD")
        git(self.w, "checkout", "-qb", "fx1")
        open(os.path.join(self.w, "a.py"), "w").write("x = 1\n")
        git(self.w, "add", "a.py")
        git(self.w, "commit", "-qm", "FX1: the save no longer races\n\nFix-kind: two writers race")
        open(os.path.join(self.w, "b.py"), "w").write("y = 1\n")
        git(self.w, "add", "b.py")
        git(self.w, "commit", "-qm", "fix the crash on start")
        self.tip = git(self.w, "rev-parse", "HEAD")
        self.post = {"part": "FX1", "fixes": "silent error: the board write failed with no word"}

    def fixes(self):
        return [e for e in led.load_entries(self.md) if e["kind"] == "fix"]

    def record(self, post=None, parts=("FX1", "QU2")):
        return landing.land_record(self.w, post or self.post, "fx1-the-save", self.base, self.tip, parts=parts)

    def test_I1_the_posts_fixes_and_the_commits_fix_kinds_are_each_one_fix(self):
        said, sha = self.record()
        kinds = sorted(led.kind_key(e["theme"]) for e in self.fixes())
        self.assertEqual(kinds, sorted([led.kind_key("silent error"), led.kind_key("two writers race")]), said)
        self.assertTrue(sha, said)
        self.assertEqual(git(self.w, "log", "-1", "--format=%s"), "memory: fx1-the-save's fixes and found work, recorded at its landing (P4.0)")
        self.assertEqual(git(self.w, "status", "--porcelain"), "", "the batch is committed in the merged tree")

    def test_I2_a_fix_is_recorded_once_per_source(self):
        self.record()
        said, sha = self.record()
        self.assertEqual(len(self.fixes()), 2)
        self.assertEqual(sha, "", "nothing new: no second commit")

    def test_I3_a_commit_that_fixes_with_no_kind_is_said_not_refused(self):
        said, _ = self.record()
        self.assertTrue([x for x in said if "without its kind" in x], said)

    def test_I4_found_work_no_step_holds_is_an_observation_with_its_post(self):
        post = dict(self.post, handoff="next: measure the race on the phone\nQU2 holds the queue part\n"
                                       "follow-up: the docs | not a step: the owner said no")
        said, _ = self.record(post)
        found = [e for e in led.load_entries(self.md) if e["kind"] == "observation" and "found work" in e["summary"]]
        self.assertEqual(len(found), 1, said)
        self.assertIn("measure the race", found[0]["summary"])
        self.assertEqual(found[0]["source"], "fx1-the-save")

    def test_I5_a_step_id_not_on_the_board_is_found_work(self):
        rows = sessions.found_work({"handoff": "ZZ9 should take the rest"}, {"FX1"})
        self.assertEqual(len(rows), 1)
        self.assertIn("ZZ9", rows[0]["why"])

    def test_stress_no_board_read_records_no_found_work(self):
        post = dict(self.post, handoff="QU2 holds the rest")
        self.record(post, parts=())
        self.assertFalse([e for e in led.load_entries(self.md) if "found work" in e.get("summary", "")])

    def test_stress_nothing_to_record_writes_nothing(self):
        said, sha = landing.land_record(self.w, {"part": "FX1"}, "fx1", self.tip, self.tip, parts=("FX1",))
        self.assertEqual((said, sha), ([], ""))


if __name__ == "__main__":
    unittest.main()
