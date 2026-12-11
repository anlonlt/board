"""V6: the owner-fields contract. The fields the owner sees (OWNER_FIELDS) are each written by the board store and each
drawn by the page; the 100-odd bookkeeping keys of a post are not listed and not policed.

The store half is here; the page half is kit/board/test_page_home.js (test_I12_each_owner_field_drawn), whose
OWNER_FIELDS list must equal this one: a field dropped from either side fails.

Run via: python3 -m unittest tests.test_owner_fields -v
"""
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["KIT_NO_FUNNEL"] = "1"

OWNER_FIELDS = ("view_state", "stage", "items", "waits_on", "title", "lead", "train", "default_option", "due", "options",
                "review", "subtasks", "runner")
COMPUTED = ("view_state", "items", "waits_on")        # the store computes these (V1); the rest it keeps as written


def _server():
    spec = importlib.util.spec_from_file_location("owner_fields_board_server", str(ROOT / "kit" / "board" / "board_server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


POST = {"title": "Pick a port", "lead": "The board needs a port.", "train": "web", "part": "W9", "column": "question",
        "options": ["8765", "8800"], "default_option": "8765", "due": "2026-12-12T10:00:00Z", "stage": "build",
        "review": "continue", "runner": "claude-web", "after": ["W8"],
        "subtasks": [{"n": 1, "title": "Read", "status": "done"}, {"n": 2, "title": "Pick", "status": "doing"}]}


class OwnerFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(cls.d, ".kit", "board_data"))
        cls.store = _server().BoardStore(os.path.join(cls.d, ".kit", "board_data"))

    @classmethod
    def tearDownClass(cls):
        cls.store.conn.close()
        shutil.rmtree(cls.d, True)

    def test_I12_store_writes_each_owner_field(self):
        self.store.set_doc("posts", "w9", dict(POST))
        d = self.store.get_doc("posts", "w9")["data"]
        missing = [k for k in OWNER_FIELDS if d.get(k) in (None, "", [])]
        self.assertEqual(missing, [], d)
        self.assertEqual(d["view_state"], "default")
        self.assertEqual(d["items"], {"done": 1, "total": 2, "now": "Pick"})
        self.assertEqual([w["ref"] for w in d["waits_on"] if w["kind"] == "step"], ["W8"])

    def test_stress_I12_a_merge_keeps_every_owner_field_and_a_stale_one_is_rewritten(self):
        self.store.set_doc("posts", "w9", dict(POST))
        self.store.update_doc("posts", "w9", {"view_state": "done", "items": {"done": 9, "total": 9}, "body": "more text"})
        d = self.store.get_doc("posts", "w9")["data"]
        self.assertEqual([k for k in OWNER_FIELDS if d.get(k) in (None, "", [])], [])
        self.assertEqual(d["view_state"], "default")                  # a caller's stale state never wins
        self.assertEqual(d["items"]["total"], 2)

    def test_stress_I12_the_page_contract_lists_the_same_fields(self):
        js = (ROOT / "kit" / "board" / "test_page_home.js").read_text(encoding="utf-8")
        m = re.search(r"const OWNER_FIELDS = \[([^\]]*)\]", js)
        self.assertIsNotNone(m, "test_page_home.js has no OWNER_FIELDS list")
        self.assertEqual(tuple(re.findall(r"'([a-z_]+)'", m.group(1))), OWNER_FIELDS)
        self.assertTrue(set(COMPUTED) <= set(OWNER_FIELDS))


if __name__ == "__main__":
    unittest.main()
