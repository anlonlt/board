"""install.py refuses a sparse checkout (2026-12-09): Harmonize's clone is sparse, so a worktree of it had 1,044 of its
2,827 tracked files off disk, .gitattributes among them; the kit's append wrote that file anew and the commit would have
wiped the project's own merge=union lines. R8: never a quiet success on a tree the kit cannot see whole."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import install  # noqa: E402


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, check=True).stdout


class Sparse(unittest.TestCase):
    def repo(self):
        d = tempfile.mkdtemp(prefix="kit-sparse-")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        git(d, "init", "-q")
        git(d, "config", "user.email", "t@t")
        git(d, "config", "user.name", "t")
        with open(os.path.join(d, ".gitattributes"), "w") as fh:
            fh.write("docs/DATA.md merge=union\n")
        os.makedirs(os.path.join(d, "src"))
        with open(os.path.join(d, "src", "a.py"), "w") as fh:
            fh.write("x = 1\n")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "init")
        return d

    def test_a_full_checkout_hides_nothing(self):
        self.assertEqual(install.sparse_hidden(self.repo()), [])

    def test_a_sparse_checkout_is_refused_and_named(self):
        d = self.repo()
        git(d, "sparse-checkout", "set", "--no-cone", "/src/")
        self.assertFalse(os.path.exists(os.path.join(d, ".gitattributes")))
        self.assertEqual(install.sparse_hidden(d), [".gitattributes"])
        with self.assertRaises(SystemExit) as e:
            install.main([d, "--update", "--dry-run"])
        self.assertIn("sparse checkout", str(e.exception))
        self.assertIn(".gitattributes", str(e.exception))
        self.assertIn("sparse-checkout disable", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(d, ".gitattributes")), "nothing written")

    def test_not_a_git_tree_is_not_sparse(self):
        d = tempfile.mkdtemp(prefix="kit-nogit-")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        self.assertEqual(install.sparse_hidden(d), [])


if __name__ == "__main__":
    unittest.main()
