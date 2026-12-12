"""A board read through the MCP data tools (db_query, db_get, db_list), which have no `out_dir`: the harness hands it
to the hooks as ArtifactData with the tool's own input under `mcp_call` (seen 2026-12-03). The guard refused every
such read ("no out_dir, no where nor limit"), so a web orchestrator without the ArtifactData tool could not hear the
owner. Now: bounded is enough, and the reply hook saves the documents where out_dir would.
Break: make board_store.mcp_input return None and the first test fails."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import board_store as kc  # noqa: E402  P2.6: was the hooks' kit_config.py


def wrapped(coll, **mcp):
    """The shape the probe recorded for mcp__claude-artifacts__db_query."""
    return {"url": "https://claude.ai/artifact/x", "action": "query", "collection": coll,
            "mcp_call": {"tool_name": "mcp__claude-artifacts__db_query", "tool_input": dict(slug="x", collection=coll, **mcp)}}


class McpRead(unittest.TestCase):
    def test_a_bounded_mcp_query_passes_without_out_dir(self):
        ti = wrapped("repos/board/comments", where=[{"field": "created_at", "op": ">", "value": "2026-12-03"}], limit=100)
        self.assertIsNone(kc.read_refusal(ti))

    def test_stress_an_unbounded_mcp_query_is_still_refused(self):
        why = kc.read_refusal(wrapped("repos/board/posts"))
        self.assertTrue(why and "where" in why and "out_dir" not in why, why)

    def test_stress_a_plain_artifactdata_read_still_needs_out_dir(self):
        why = kc.read_refusal({"action": "query", "collection": "repos/board/posts", "query": {"limit": 5}})
        self.assertTrue(why and "out_dir" in why, why)

    def test_the_reply_s_documents_are_saved_where_out_dir_puts_them(self):
        with tempfile.TemporaryDirectory() as base:
            ti = wrapped("repos/board/comments", limit=10)
            text = ('{"count": 2, "nextCursor": ""}\n<untrusted-document-ab>\n'
                    '{"id": "c1", "data": {"body": "yes"}, "version": 3, "updatedAt": "2026-12-03T23:00:00Z"}\n'
                    '{"id": "../evil", "data": {}, "version": 1}\n</untrusted-document-ab>')
            d = kc.seen_record(base, ti, [{"type": "text", "text": text}])
            path = os.path.join(base, "in", "repos", "board", "comments", "c1.json")
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), {"id": "c1", "version": 3, "data": {"body": "yes"}})
            self.assertEqual(d["versions"]["repos/board/comments/c1"]["version"], 3)
            self.assertFalse(os.path.exists(os.path.join(base, "in", "repos", "board", "evil.json")))

    def test_the_docs_object_reply_is_saved_too(self):
        with tempfile.TemporaryDirectory() as base:
            text = json.dumps({"docs": [{"id": "p1", "data": {"title": "t"}, "version": 7}], "nextCursor": "", "slug": "s"})
            kc.seen_record(base, wrapped("repos/board/posts", limit=5), text)
            self.assertTrue(os.path.isfile(os.path.join(base, "in", "repos", "board", "posts", "p1.json")))

    def test_the_printed_read_names_the_db_query_form_too(self):
        ks = importlib.util.spec_from_file_location("kit_mcp", os.path.join(ROOT, "scripts", "kit.py"))
        kit = importlib.util.module_from_spec(ks)
        ks.loader.exec_module(kit)
        c = {"action": "query", "url": "u", "collection": "repos/board/posts",
             "query": {"where": [["updated_at", ">", "2026-12-03"]], "limit": 1000}, "out_dir": "/x"}
        m = kit._artifact.mcp_query_of(c)
        self.assertEqual(m["where"], [{"field": "updated_at", "op": ">", "value": "2026-12-03"}])
        self.assertIsNone(kc.read_refusal(wrapped(m["collection"], **{k: v for k, v in m.items() if k not in ("slug", "collection")})))
        # D32: a checkout whose board tool is not known yet prints both forms, whatever this container has used
        with mock.patch.object(kit._artifact._board_store, "forms_read", lambda *a, **k: {}):
            self.assertIn("db_query", kit._artifact.calls_text([c], "again"))


if __name__ == "__main__":
    unittest.main()
