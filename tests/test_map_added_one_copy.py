"""P3.3 open point 2: `load_added` (hand-added external entries, .board/map-added.json) has one copy, in _map_code."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import _map_code, map_scan  # noqa: E402


class OneCopy(unittest.TestCase):
    def test_map_scan_uses_the_one_in_map_code(self):
        self.assertIs(map_scan.load_added, _map_code.load_added)
        self.assertIs(map_scan.load_added_from, _map_code.load_added_from)

    def test_a_hand_added_entry_still_reaches_the_scan(self):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, ".board"))
            with open(os.path.join(t, ".board", "map-added.json"), "w") as fh:
                json.dump({"things": [{"id": "svc:x", "links": [{"to": "svc:y"}]}]}, fh)
            got = map_scan.load_added(t)
        self.assertEqual([x["id"] for x in got["things"]], ["svc:x"])
        self.assertEqual(got["links"][0]["from"], "svc:x")


if __name__ == "__main__":
    unittest.main()
