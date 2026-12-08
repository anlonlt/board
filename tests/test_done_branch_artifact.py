"""done accepts an artifact committed on the part's branch, not only in the working tree (CL77, 2026-11-30).

The orchestrator runs `kit.py done` from its own checkout of main; a part's new test file lives on its branch
until it lands. Break: drop the `_on_branch` fallback in check_done and the first test fails.
"""
import importlib.util
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kit_under_test", os.path.join(ROOT, "scripts", "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True)


class DoneBranchArtifact(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.tmp.name
        git(r, "init", "-q", "-b", "main")
        git(r, "config", "user.email", "t@t")
        git(r, "config", "user.name", "t")
        open(os.path.join(r, "a.txt"), "w").write("a")
        git(r, "add", "a.txt")
        git(r, "commit", "-q", "-m", "base")
        git(r, "checkout", "-q", "-b", "cl99")
        os.makedirs(os.path.join(r, "tests"))
        open(os.path.join(r, "tests", "test_new.py"), "w").write("x = 1\n")
        git(r, "add", "tests/test_new.py")
        git(r, "commit", "-q", "-m", "part work")
        git(r, "checkout", "-q", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def errs(self, branch):
        p = {"verdict": "ok", "bars": ["1 of 1"], "not_checked": ["nothing left unchecked"],
             "artifacts": ["tests/test_new.py"], "branch": branch}
        err, _ = kit._posts.check_done(p, root=self.tmp.name)
        return [e for e in err if e.startswith("artifacts:")]

    def test_file_on_part_branch_counts(self):
        self.assertEqual(self.errs("cl99"), [])

    def test_file_nowhere_still_refused(self):
        self.assertEqual(len(self.errs("main")), 1)
        self.assertEqual(len(self.errs("")), 1)


if __name__ == "__main__":
    unittest.main()
