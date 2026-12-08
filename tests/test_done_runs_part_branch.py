"""done runs a part's check on the part's branch, not on the checkout it is run from (owner, 2026-11-30:
"a part should never have to redo stuff, just because some cunt forgot to update main").
The orchestrator runs done from main; a part's fix lives on its branch. Break: make _part_ref return None and
test_check_runs_on_the_branch fails (the check runs on main, where the file is missing)."""
import importlib.util
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kit_part_ref", os.path.join(ROOT, "scripts", "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)


def git(cwd, *a):
    subprocess.run(["git", "-C", cwd, *a], check=True, capture_output=True)


class DoneRunsPartBranch(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        r = self.r = self.t.name
        git(r, "init", "-q", "-b", "main")
        git(r, "config", "user.email", "t@t")
        git(r, "config", "user.name", "t")
        open(os.path.join(r, "a.txt"), "w").write("a")
        git(r, "add", "a.txt")
        git(r, "commit", "-q", "-m", "base")
        git(r, "checkout", "-q", "-b", "cl99")
        open(os.path.join(r, "fix.txt"), "w").write("fixed")
        git(r, "add", "fix.txt")
        git(r, "commit", "-q", "-m", "part fix")
        git(r, "checkout", "-q", "main")

    def tearDown(self):
        self.t.cleanup()

    def post(self, branch):
        return {"check": "test -f fix.txt", "breaks": "rm fix.txt", "branch": branch}

    def test_check_runs_on_the_branch(self):
        err, notes = kit._posts.prove_check(self.post("cl99"), root=self.r)
        self.assertEqual(err, [], err)
        self.assertTrue(any("cl99" in n for n in notes), notes)

    def test_without_a_branch_it_still_checks_this_checkout(self):
        err, _ = kit._posts.prove_check(self.post(""), root=self.r)
        self.assertTrue(err and "fails before breaks" in err[0], err)

    def test_on_the_branch_itself_no_switch(self):
        git(self.r, "checkout", "-q", "cl99")
        self.assertIsNone(kit._posts._part_ref(self.post("cl99"), root=self.r))

    def test_a_merged_branch_is_checked_on_the_trunk_with_its_later_fixes(self):
        """MAP5, 2026-12-03: origin/map5, merged and 83 commits behind main, failed a test main had fixed since."""
        git(self.r, "merge", "-q", "--no-edit", "cl99")
        open(os.path.join(self.r, "later.txt"), "w").write("trunk fix")
        git(self.r, "add", "later.txt")
        git(self.r, "commit", "-q", "-m", "trunk fix after the merge")
        self.assertIsNone(kit._posts._part_ref(self.post("cl99"), root=self.r))
        p = dict(self.post("cl99"), check="test -f fix.txt && test -f later.txt", breaks="rm later.txt")
        err, _ = kit._posts.prove_check(p, root=self.r)
        self.assertEqual(err, [], err)

    def test_a_merged_branch_breaks_by_reverting_only_its_own_merge(self):
        """`breaks: revert` on a merged step undoes what its merge brought (fix.txt), not the trunk's later commits."""
        git(self.r, "merge", "-q", "--no-ff", "--no-edit", "cl99")
        open(os.path.join(self.r, "later.txt"), "w").write("trunk fix")
        git(self.r, "add", "later.txt")
        git(self.r, "commit", "-q", "-m", "trunk fix after the merge")
        p = dict(self.post("cl99"), check="test -f fix.txt", breaks="revert")
        err, notes = kit._posts.prove_check(p, root=self.r)
        self.assertEqual(err, [], err)
        self.assertTrue(any("merged into it" in n for n in notes), notes)
        p2 = dict(p, check="test -f later.txt")  # the trunk's own later file survives the revert: check keeps passing
        err2, _ = kit._posts.prove_check(p2, root=self.r)
        self.assertTrue(any("still passes after breaks" in e for e in err2), err2)

    def test_a_branch_merged_without_its_own_merge_commit_says_so(self):
        """MAP5: a fast-forwarded branch leaves `revert` nothing to single out: refused with what to write, never a
        revert that undoes nothing."""
        git(self.r, "merge", "-q", "--ff-only", "cl99")
        p = dict(self.post("cl99"), breaks="revert")
        err, _ = kit._posts.prove_check(p, root=self.r)
        self.assertTrue(err and "no merge commit of its own" in err[0], err)

    def test_the_copy_holds_the_local_board_so_a_goal_test_reads_it(self):
        """CL81's I9 skipped in done's copy: "no local board here"."""
        import sqlite3
        os.makedirs(os.path.join(self.r, ".kit", "board_data"))
        c = sqlite3.connect(os.path.join(self.r, ".kit", "board_data", "board.db"))
        c.execute("create table docs (doc_id text)"); c.execute("insert into docs values ('cl81')"); c.commit(); c.close()
        with kit._posts.throwaway_copy(self.r) as w:
            c = sqlite3.connect(os.path.join(w, ".kit", "board_data", "board.db"))
            self.assertEqual(c.execute("select doc_id from docs").fetchall(), [("cl81",)])
            c.close()

    def test_a_landed_branch_has_nothing_to_continue(self):
        """The owner, 2026-12-04: CL81 and CL67 were relaunched with nothing to do."""
        git(self.r, "update-ref", "refs/remotes/origin/main", "main")
        self.assertEqual(kit._launch.nothing_to_continue({}, "cl99", root=self.r), "")           # not merged: work left
        git(self.r, "merge", "-q", "--no-edit", "cl99")
        git(self.r, "update-ref", "refs/remotes/origin/main", "main")
        self.assertIn("already in", kit._launch.nothing_to_continue({}, "cl99", root=self.r))
        gone = {"artifacts": [{"path": "tests/test_gone.py"}]}
        self.assertIn("none of its tests", kit._launch.nothing_to_continue(gone, "other", root=self.r))


if __name__ == "__main__":
    unittest.main()
