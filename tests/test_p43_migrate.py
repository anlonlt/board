"""P4.3: `install.py --update` brings an older project's config to today's.

- kit.wip and kit.red.auto_step are removed (no code reads them), each said in one line
- an Artifact board's kit.artifact.primary is set from the board's own _index when the project had none; one it had
  is kept
- landing.save ignores an old kit.wip: the Stop backup always runs (tests/test_landing.py proves it on a clone)
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("install_p43", os.path.join(ROOT, "install.py"))
inst = importlib.util.module_from_spec(_s)
_s.loader.exec_module(inst)


class Migrate(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)

    def run_(self, k):
        said = []
        inst.migrate_config(self.t, k, out=said.append)
        return said

    def test_old_switches_are_removed(self):
        k = {"wip": "off", "red": {"auto_step": True}, "main_branch": "main"}
        said = self.run_(k)
        self.assertEqual(k, {"main_branch": "main"})
        self.assertEqual(len(said), 2, said)
        self.assertEqual(self.run_(k), [], "a second update says nothing")

    def test_primary_comes_from_the_boards_index(self):
        d = os.path.join(self.t, ".kit", "run", "artifact")
        os.makedirs(d)
        with open(os.path.join(d, "index.json"), "w", encoding="utf-8") as fh:
            json.dump({"primary": {"id": "acme/board"}, "repos": []}, fh)
        k = {"artifact": {"url": "https://claude.ai/code/artifact/x"}}
        self.assertIn("acme/board", " ".join(self.run_(k)))
        self.assertEqual(k["artifact"]["primary"], "acme/board")
        k = {"artifact": {"url": "https://claude.ai/code/artifact/x", "primary": "mine/own"}}
        self.assertEqual(self.run_(k), [])
        self.assertEqual(k["artifact"]["primary"], "mine/own")

    def test_no_index_no_guess(self):
        k = {"artifact": {"url": "https://claude.ai/code/artifact/x"}}
        self.assertEqual(self.run_(k), [])
        self.assertNotIn("primary", k["artifact"])


if __name__ == "__main__":
    unittest.main()
