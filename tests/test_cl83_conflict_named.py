"""CL83: during a stopped merge the save and the checkpoint commit nothing, and still name the file with markers.

CL71 ruled that a save never commits a file with a merge's conflict markers and names it; CL55 made the save and the
checkpoint skip while a git merge is in progress, so the file was never named. The rule now keeps both: nothing is
committed while a merge, rebase or cherry-pick is stopped, and the refusal names each file that still holds markers.
Real git conflicts between two clones, no board server (under 30 s).

Run via: python3 -m unittest tests.test_cl83_conflict_named -v
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_landing import Repo  # noqa: E402


class ConflictNamed(Repo):
    def setUp(self):
        super().setUp()
        self.g("checkout", "-q", "-b", "s1")
        self.put("a.txt", "one\n")
        self.g("push", "-q", "-u", "origin", "s1")

    def theirs(self, f="new.txt", text="theirs\n"):
        """Another clone pushes `f` on main; this one has its own `f`: a real conflict waiting."""
        o = self.clone("other")
        self.put(f, text, d=o)
        self.g("push", "-q", "origin", "main", d=o)
        self.g("fetch", "-q", "origin")

    def merge_conflict(self, f="new.txt"):
        self.put(f, "mine\n")
        self.theirs(f)
        self.assertNotEqual(self.g("merge", "--no-edit", "origin/main").returncode, 0)
        self.assertIn("<<<<<<<", Path(self.d, f).read_text())

    def head(self):
        return self.g("rev-parse", "HEAD").stdout.strip()

    def checkpoint(self):
        r = self.run_("kit.py", "checkpoint", "s1")
        return json.loads(r.stdout.strip().splitlines()[-1])

    # I1: the save hook, a stopped merge: nothing committed, the merge said, the file named
    def test_I1_save_names_the_conflicted_file_during_a_merge(self):
        self.merge_conflict()
        head = self.head()
        r = self.run_("landing.py", "save")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("git merge is in progress", r.stdout)
        self.assertIn("new.txt", r.stdout)
        self.assertIn("conflict markers", r.stdout)
        self.assertEqual(self.head(), head)
        self.assertTrue(Path(self.d, ".git", "MERGE_HEAD").exists())             # the merge is left as it was

    def test_stress_I1_two_files_one_clean_only_the_marked_one_named(self):
        self.put("new.txt", "mine\n")
        self.put("b b.txt", "base\n")
        o = self.clone("other")
        self.put("new.txt", "theirs\n", d=o)
        self.put("clean.txt", "fine\n", d=o)
        self.put("b b.txt", "theirs b\n", d=o)
        self.g("push", "-q", "origin", "main", d=o)
        self.g("fetch", "-q", "origin")
        self.put("b b.txt", "mine b\n")
        self.assertNotEqual(self.g("merge", "--no-edit", "origin/main").returncode, 0)
        r = self.run_("landing.py", "save")
        self.assertIn("new.txt", r.stdout)
        self.assertIn("b b.txt", r.stdout)                                       # a name with a space
        self.assertNotIn("clean.txt", r.stdout)
        self.assertNotIn("calc.py", r.stdout)

    # I2: the checkpoint, the same merge
    def test_I2_checkpoint_names_the_conflicted_file_during_a_merge(self):
        self.merge_conflict()
        head = self.head()
        res = self.checkpoint()
        self.assertFalse(res.get("committed"), res)
        self.assertIn("merge is in progress", res.get("why", ""))
        self.assertIn("new.txt", res.get("why", ""))
        self.assertIn("conflict markers", res.get("why", ""))
        self.assertEqual(res.get("marked"), ["new.txt"])
        self.assertEqual(self.head(), head)

    # I3: resolved in the index (git add) but the markers left in the file
    def test_I3_added_with_markers_still_named(self):
        self.merge_conflict()
        self.g("add", "new.txt")
        self.assertEqual(self.g("diff", "--name-only", "--diff-filter=U").stdout.strip(), "")
        head = self.head()
        r = self.run_("landing.py", "save")
        self.assertIn("new.txt", r.stdout)
        self.assertIn("conflict markers", r.stdout)
        self.assertIn("new.txt", self.checkpoint().get("why", ""))
        self.assertEqual(self.head(), head)

    # I4: a rebase stopped on a conflict, not a merge
    def test_I4_rebase_conflict_named(self):
        self.put("new.txt", "mine\n")
        self.theirs()
        self.assertNotEqual(self.g("rebase", "origin/main").returncode, 0)
        r = self.run_("landing.py", "save")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("git rebase is in progress", r.stdout)
        self.assertIn("new.txt", r.stdout)
        res = self.checkpoint()
        self.assertFalse(res.get("committed"), res)
        self.assertIn("new.txt", res.get("why", ""))

    def test_stress_I4_cherry_pick_conflict_named(self):
        self.put("new.txt", "mine\n")
        self.theirs()
        self.assertNotEqual(self.g("cherry-pick", "origin/main").returncode, 0)
        r = self.run_("landing.py", "save")
        self.assertIn("git cherry-pick is in progress", r.stdout)
        self.assertIn("new.txt", r.stdout)

    # I5: a merge resolved but not committed: nothing committed, no file named
    def test_I5_resolved_merge_names_no_file(self):
        self.merge_conflict()
        self.put("new.txt", "both\n", commit=False)
        self.g("add", "new.txt")
        head = self.head()
        r = self.run_("landing.py", "save")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("git merge is in progress", r.stdout)
        self.assertNotIn("conflict markers", r.stdout)
        res = self.checkpoint()
        self.assertFalse(res.get("committed"), res)
        self.assertEqual(res.get("marked"), [])
        self.assertEqual(self.head(), head)

    def test_stress_I5_a_file_quoting_one_marker_is_not_named(self):
        self.merge_conflict()
        self.put("new.txt", "both\n", commit=False)
        self.g("add", "new.txt")
        self.put("doc.md", "Title\n=======\n<<<<<<< only the opener\n", commit=False)
        r = self.run_("landing.py", "save")
        self.assertNotIn("doc.md", r.stdout)
        self.assertEqual(self.checkpoint().get("marked"), [])


if __name__ == "__main__":
    unittest.main()
