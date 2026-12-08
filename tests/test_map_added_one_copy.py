"""P3.3c (4): hand-added external entries have one home, workflow.md's added sources (`kit.py carte add`); the reader
of the retired .board/map-added.json (nothing wrote it since MAP6) is gone, so a stale file never reaches the scan."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import _map_code, _map_workflow, carte_entries, map_scan  # noqa: E402


class OneHome(unittest.TestCase):
    def test_the_old_reader_is_gone(self):
        for mod in (_map_code, _map_workflow, map_scan):
            for name in ("load_added", "load_added_from", "ADDED_REL"):
                self.assertFalse(hasattr(mod, name), "%s.%s" % (mod.__name__, name))

    def test_a_stale_map_added_file_does_not_reach_the_scan(self):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, ".board"))
            with open(os.path.join(t, ".board", "map-added.json"), "w") as fh:
                json.dump({"things": [{"id": "svc:x", "check": {"exists": "x"}, "links": [{"to": "svc:y"}]}]}, fh)
            self.assertEqual(carte_entries.load(t)["things"], [])
            self.assertNotIn("svc:x", json.dumps(map_scan.check_external(t, network=False)))


if __name__ == "__main__":
    unittest.main()
