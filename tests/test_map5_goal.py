"""MAP5 I7 [goal], on this repo: board's own routes on the map, every map-added thing a connected pipe whose check
holds, and `kit.py map flow scripts/kit.py --flows` listing kit.py's commands (the stress variants are in test_map.py)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit_map  # noqa: E402

KIT = os.path.join(ROOT, "scripts", "kit.py")


def _routes(d):
    return {j["route"]: j for j in d["joins"]}


class Map5Goal(unittest.TestCase):
    def test_I7_goal_board_routes_on_the_map_and_every_added_thing_joined(self):
        out = tempfile.mkdtemp(prefix="kitmap-map5-")
        try:
            d, _ = kit_map.build(ROOT, out, run_gens=False)
            board = [j for j in d["joins"] if j["handler"] == "kit/board/board_server.py" and "/_api/" in j["path"]]
            self.assertGreaterEqual(len(board), 40, len(board))
            j = _routes(d)
            self.assertIn("file:kit/board/board_cli.py", {c.rsplit(":", 1)[0] and "file:" + c.rsplit(":", 1)[0]
                                                          for c in j["route:POST /_api/db/batch"]["callers"]})
            self.assertIn("file:kit/board/shim.js", {"file:" + c.rsplit(":", 1)[0] for c in j["route:GET /_api/me"]["callers"]})
        finally:
            shutil.rmtree(out, ignore_errors=True)
        added = kit_map.load_added(ROOT)
        self.assertGreater(len(added["things"]), 30)
        self.assertEqual(kit_map.unlinked(added, ROOT, {t["id"] for t in d["things"] if not t.get("added")}), [])
        cache = {}
        for ln in added["links"]:
            if not ln["check"].get("probe"):
                self.assertIsNone(kit_map.run_check(ROOT, ln["check"], cache), (ln["from"], ln["to"]))

    def test_I7_goal_kit_py_lists_its_commands(self):
        r = subprocess.run([sys.executable, "-I", KIT, "map", "flow", "scripts/kit.py", "--flows"], cwd=ROOT,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("NO FLOW", r.stdout)
        m = re.search(r"COMMANDS in scripts/kit.py \((\d+)\)", r.stdout)
        self.assertTrue(m and int(m.group(1)) >= 40, r.stdout[:400])
        for cmd in ("kit.py checkpoint:", "kit.py ask:"):
            self.assertIn(cmd, r.stdout)
        r = subprocess.run([sys.executable, "-I", KIT, "map", "flow", "kit/board/board_server.py", "--flows"], cwd=ROOT,
                           capture_output=True, text=True, timeout=300)
        self.assertIn("ROUTES in kit/board/board_server.py", r.stdout)


if __name__ == "__main__":
    unittest.main()
