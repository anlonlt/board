"""P3.4b: an attached clone with no local board database is read from its board-mirror branch.

9d77ad8bb folded `_read_mirror_board`'s local git(*args) helper as if it were kit's git(m, *args), so
`git("fetch", ...)` ran in a directory named "fetch" and the read returned nothing, silently.

Breaks: call common.git with cwd= the subcommand again (or drop text=False on the archive) and the clone reads empty."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402


def run(cwd, *a):
    subprocess.run(["git", "-C", cwd] + list(a), check=True, capture_output=True, timeout=60)


class ReadMirrorBoard(unittest.TestCase):
    def test_a_clone_without_a_database_reads_its_mirror_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone = os.path.join(tmp, "clone")
            os.makedirs(os.path.join(clone, "board", "posts"))
            run(clone, "init", "-q", "-b", "main")
            with open(os.path.join(clone, "board", "posts", "P1-a.json"), "w", encoding="utf-8") as fh:
                json.dump({"title": "one", "status": "planned"}, fh)
            run(clone, "add", "-A")
            run(clone, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "board")
            run(clone, "branch", "board-mirror")
            got = kit._index._read_mirror_board(clone)
        self.assertIn("P1-a", got["posts"])
        self.assertEqual(got["posts"]["P1-a"].get("title"), "one")


if __name__ == "__main__":
    unittest.main()
