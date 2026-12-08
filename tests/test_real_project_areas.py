"""real_project_areas: since P3.4 kit's code is in kit/kitcore/, so a function the branch changes there names its area
(compact, install, resume, hook, artifact) as one in scripts/kit.py did; a real-project run is owed for it."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402


def git(cwd, *a):
    subprocess.run(["git", "-C", cwd] + list(a), check=True, capture_output=True, text=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid"))


class AreasFromKitcore(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rpa-")
        self.addCleanup(lambda: subprocess.run(["rm", "-r", "--", self.d]))
        git(self.d, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(self.d, "kit", "kitcore"))
        self.f = os.path.join(self.d, "kit", "kitcore", "x.py")
        with open(self.f, "w") as fh:
            fh.write("def other():\n    return 1\n")
        git(self.d, "add", ".")
        git(self.d, "commit", "-qm", "base")
        git(self.d, "update-ref", "refs/remotes/origin/main", "HEAD")

    def test_a_function_changed_in_kitcore_names_its_area(self):
        with open(self.f, "a") as fh:
            fh.write("\n\ndef compact_rows():\n    return 2\n")
        self.assertIn("compact", kit._memory.real_project_areas(self.d))

    def test_stress_a_change_with_no_area_word_names_none(self):
        with open(self.f, "a") as fh:
            fh.write("\n\ndef plain_rows():\n    return 2\n")
        self.assertEqual(kit._memory.real_project_areas(self.d), [])


if __name__ == "__main__":
    unittest.main()
