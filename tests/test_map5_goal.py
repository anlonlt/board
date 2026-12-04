"""MAP5 I7 [goal], on this repo: board's own routes on the map, and (MAP6, which folded map-added.json into the domain
modules and removed the --flows scraper) every module's pipe resolving by name, kit.py's commands named as `cmd:` anchors."""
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
        import map_modules as mm
        mods = mm.load_all(ROOT)
        pipes = [p for m in mods.values() for p in m["pipes"]]
        self.assertGreater(len(pipes), 60, "the old map-added links, as pipes")
        res = mm.Resolver(ROOT)
        for p in pipes:
            for end in ("from", "to", "check"):
                if p.get(end):
                    r = res.resolve(p[end])
                    self.assertTrue(r["ok"], "%s: %s" % (p[end], r["why"]))

    def test_I7_goal_kit_py_commands_named_on_the_map(self):
        import map_modules as mm
        cmds = {a for m in mm.load_all(ROOT).values() for _, a in mm.anchors_of(m) if a.startswith("cmd:kit.py ")}
        for c in ("cmd:kit.py done", "cmd:kit.py resume", "cmd:kit.py checkpoint", "cmd:kit.py land", "cmd:kit.py map"):
            self.assertIn(c, cmds)
            self.assertTrue(mm.resolve(ROOT, c)["ok"], c)
        r = subprocess.run([sys.executable, "-I", KIT, "map", "flow", "scripts/kit.py", "--flows"], cwd=ROOT,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 2, "the --flows scraper is gone (MAP6)")


if __name__ == "__main__":
    unittest.main()
