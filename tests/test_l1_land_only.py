"""L1 (the owner, 2026-12-10): the trunk moves only through `kit.py land`. Phases 0-4 bypassed it with direct commits
and pushes to main, and PRs were a second record beside the board; a hook now refuses an agent's push or PR merge to
the trunk, and `kit.py land --branch` gates work that has no post.

Run via: python3 -m unittest tests.test_l1_land_only -v
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import guard_rules as g  # noqa: E402


def refused(cmd, trunk="main", cwd=None):
    return g.check(cmd, trunk=trunk, cwd=cwd)


class TrunkPushRefused(unittest.TestCase):
    def test_pushes_to_the_trunk(self):
        for cmd in ("git push origin main", "git push origin HEAD:main", "git push origin x:refs/heads/main",
                    "git push -u origin main", "git push origin refs/heads/main", "cd /r && git push origin main",
                    "git -C /r push origin main", "git push --all origin", "git push --mirror origin"):
            self.assertTrue(refused(cmd), cmd)
            self.assertIn("kit.py land", refused(cmd), cmd)

    def test_trunk_name_from_config(self):
        self.assertTrue(refused("git push origin trunk", trunk="trunk"))
        self.assertIsNone(refused("git push origin main", trunk="trunk"))

    def test_bare_push_on_the_trunk(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, ".git"))
        with open(os.path.join(d, ".git", "HEAD"), "w") as fh:
            fh.write("ref: refs/heads/main\n")
        self.assertTrue(refused("git push", cwd=d))
        self.assertTrue(refused("git push origin", cwd=d))
        with open(os.path.join(d, ".git", "HEAD"), "w") as fh:
            fh.write("ref: refs/heads/feature\n")
        self.assertIsNone(refused("git push", cwd=d))

    def test_other_branches_pass(self):
        for cmd in ("git push origin feature", "git push -u origin cleanup/A1-artifact-tool",
                    "git push origin HEAD:refs/heads/mainline", "git push origin wip/main-fix", "git status"):
            self.assertIsNone(refused(cmd), cmd)

    def test_pr_merges(self):
        for cmd in ("python3 -I scripts/gh_pr.py merge 9", "gh pr merge 9 --merge",
                    "gh api -X PUT repos/o/r/pulls/9/merge -f merge_method=merge",
                    "gh api -X PUT repos/o/r/pulls/9/ccr/auto_merge -f merge_method=squash"):
            self.assertTrue(refused(cmd), cmd)
        for cmd in ("python3 -I scripts/gh_pr.py show 9", "gh api repos/o/r/pulls/9", "gh api repos/o/r/pulls/9/files"):
            self.assertIsNone(refused(cmd), cmd)


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_landing import Repo  # noqa: E402


class LandBranch(Repo):
    conf = dict(Repo.conf, land_suites="off")

    def branch(self, name, f, text):
        self.g("checkout", "-q", "-b", name)
        self.put(f, text)
        self.g("push", "-q", "origin", name)
        self.g("checkout", "-q", "main")

    def land(self, *a):
        return self.run_("landing.py", "land", "--branch", *a)

    def test_a_branch_with_no_post_lands_with_its_gate_in_the_merge(self):
        self.branch("fix/docs", "docs/note.md", "a note\n")
        r = self.land("fix/docs", "--title", "a note")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("land --branch fix/docs: on main", r.stdout)
        self.assertTrue(self.has("docs/note.md"))
        msg = self.g("log", "-1", "--format=%B", "origin/main").stdout
        self.assertIn("Land fix/docs: a note", msg)
        self.assertIn("Gate (the runner's own selection on the merged tree): suites: off", msg)
        self.assertEqual(self.remote("fix/docs"), "")          # GC1: a landed branch is dropped from origin

    def test_runtime_dependent_lands_and_owes_its_check(self):
        # the owner, 2026-12-10: rule 6 measures cross-platform behaviour; it never blocks a land
        self.branch("fix/hook", "kit/hooks/x.py", "X = 1\n")
        r = self.land("fix/hook")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("owed a check on the other runtimes", r.stdout)
        msg = self.g("log", "-1", "--format=%B", "origin/main").stdout
        self.assertIn("Runtime-dependent (kit/hooks/x.py): owed a check on the other runtimes", msg)
        self.branch("fix/hook2", "kit/hooks/y.py", "Y = 1\n")
        r = self.land("fix/hook2", "--verified-by", "https://example.invalid/pr/1#v")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        msg = self.g("log", "-1", "--format=%B", "origin/main").stdout
        self.assertIn("verified by: https://example.invalid/pr/1#v", msg)

    def test_the_trunk_itself_is_refused(self):
        r = self.land("main")
        self.assertEqual(r.returncode, 1)
        self.assertIn("other than the trunk", r.stdout)


if __name__ == "__main__":
    unittest.main()
