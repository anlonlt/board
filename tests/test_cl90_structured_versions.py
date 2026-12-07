"""CL90: web sync reads the versions ArtifactData really returns, so a pinned update to an existing post goes through
the first time; and resume's landed stamp is written under no session's id.

Review CR-train-board-data-12 (redirect): on a real web session `artifact sync` could not update an existing document.
The PostToolUse hook (`kit_config.seen_record`, kitcore/board_store.py since P2.6) got the reply as an object and read no version from it, so the next
batch went out unpinned and was refused. And `kit.py resume` stamped "landed" on steps found on the trunk under the
calling session's id, so a session that only read the board owned two posts and its Stop was blocked.

The replies below are the shapes this web session's own transcript holds (2026-11-30): `{"db_read": {"docs": [...],
"saved": {"files": [...]}}}` for a read, `{"written": ..., "db_write": {"op": "batch", "committed": true, "results":
[...]}}` for a batch. Each test names the intent case it covers (I1..I4).

Run via: python3 -m unittest tests.test_cl90_structured_versions -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "kit" / "hooks"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "kit"))
from kitcore import board_store as kc  # noqa: E402  P2.6: was the hooks' kit_config.py

PRE, URL = "repos/board/", "https://claude.ai/artifact/TESTBOARD"
# CL91: the sync layer these replies once fed (artifact sync, its pins, the stop count) is gone; the PostToolUse record
# of each reply's version stays, and `kit.py artifact post` pins its write to it (tests/test_cl91_no_sync_layer.py)

# copied from this session's transcript (the toolUseResult of a real ArtifactData get), only the paths moved
REAL_READ = {"db_read": {"op": "get", "collection": "repos/board/posts", "doc_id": "_trains", "found": True,
                         "docs": [{"id": "_trains", "data": {}, "version": 90, "updatedAt": "2026-11-30T00:53:19.990847Z"}],
                         "saved": {"dir": "OUT/repos/board/posts",
                                   "files": [{"id": "_trains", "path": "OUT/repos/board/posts/_trains.json", "bytes": 38130,
                                              "version": 90, "updatedAt": "2026-11-30T00:53:19.990847Z"}],
                                   "skipped": []}}}
REAL_BATCH = {"written": {"url": "https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf"}, "owned": True,
              "db_write": {"op": "batch", "committed": True,
                           "results": [{"op": "set", "collection": "repos/board/activity",
                                        "doc_id": "cl90-web-sync-reads-the-versions-artifactdata", "version": 2}]}}


class Refused(Exception):
    """A refused batch: the tool answers with an error (its text), not a reply object."""


def _own_tests_only(cls, base):
    """Keep only this class's own tests: a base's tests run in their own suite, not again here."""
    for name in dir(base):
        if name.startswith("test") and name not in cls.__dict__:
            setattr(cls, name, None)
    return cls


def _real_read(out):
    return json.loads(json.dumps(REAL_READ).replace("OUT", out))


class Replies(unittest.TestCase):
    """The hook alone, fed the real reply objects."""

    def test_I1_real_read_reply_records_the_version(self):
        """I1: the read reply exactly as the tool returns it records the version of the saved document."""
        with tempfile.TemporaryDirectory() as base:
            ti = {"action": "get", "url": URL, "collection": PRE + "posts", "doc_id": "_trains", "out_dir": base}
            d = kc.seen_record(base, ti, _real_read(base))
            self.assertEqual(d["versions"][PRE + "posts/_trains"]["version"], 90)

    def test_stress_I1_docs_without_a_saved_file_are_recorded(self):
        """I1 stress: a read with no out_dir (docs only, no saved files) and a query whose second document was skipped:
        each returned document's version is recorded all the same, under the reply's collection."""
        with tempfile.TemporaryDirectory() as base:
            ti = {"action": "get", "url": URL, "collection": PRE + "posts", "doc_id": "p1"}
            resp = {"db_read": {"op": "get", "collection": PRE + "posts", "doc_id": "p1", "found": True,
                                "docs": [{"id": "p1", "data": {"title": "x"}, "version": 17}]}}
            d = kc.seen_record(base, ti, resp)
            self.assertEqual(d["versions"][PRE + "posts/p1"]["version"], 17)
            q = {"action": "query", "url": URL, "collection": PRE + "comments", "out_dir": base,
                 "query": {"where": [["post_id", "==", "p1"]]}}
            path = os.path.join(base, PRE + "comments", "c1.json")
            resp = {"db_read": {"op": "query", "collection": PRE + "comments",
                                "docs": [{"id": "c1", "data": {}, "version": 3}, {"id": "c2", "data": {}, "version": 5}],
                                "saved": {"dir": os.path.dirname(path),
                                          "files": [{"id": "c1", "path": path, "bytes": 9, "version": 3}],
                                          "skipped": [{"id": "c2", "why": "too large"}]}}}
            d = kc.seen_record(base, q, resp)
            self.assertEqual(d["versions"][PRE + "comments/c1"]["version"], 3)
            self.assertEqual(d["versions"][PRE + "comments/c2"]["version"], 5)
            # "found": false names no version and writes none
            d = kc.seen_record(base, dict(ti, doc_id="gone"), {"db_read": {"op": "get", "doc_id": "gone", "found": False}})
            self.assertNotIn(PRE + "posts/gone", d["versions"])

    def test_I2_real_batch_reply_records_each_new_version(self):
        """I2: the committed batch reply (db_write.results) records each document's new version, and the batch is ok."""
        with tempfile.TemporaryDirectory() as base:
            ti = {"action": "batch", "url": URL, "writes": [
                {"op": "set", "collection": "repos/board/activity", "doc_id": "cl90-web-sync-reads-the-versions-artifactdata",
                 "file_path": "/x/0000.json", "if_version": 1}]}
            d = kc.seen_record(base, ti, REAL_BATCH)
            self.assertEqual(d["versions"]["repos/board/activity/cl90-web-sync-reads-the-versions-artifactdata"]["version"], 2)
            self.assertTrue(list(d["batches"].values())[0]["ok"])

    def test_I2_text_batch_reply_records_each_new_version(self):
        """I2: the same reply as the text the model sees records the same versions."""
        with tempfile.TemporaryDirectory() as base:
            ti = {"action": "batch", "url": URL, "writes": [
                {"op": "update", "collection": PRE + "posts", "doc_id": "p1", "file_path": "/x/0000.json", "if_version": 4},
                {"op": "set", "collection": PRE + "comments", "doc_id": "c1", "file_path": "/x/0001.json"}]}
            text = ('Database batch committed atomically — 2 writes; who can read them follows the page\'s access rules:\n'
                    '- update "repos/board/posts"/"p1" (version 5)\n- set "repos/board/comments"/"c1" (version 1)\n')
            d = kc.seen_record(base, ti, text)
            self.assertEqual(d["versions"][PRE + "posts/p1"]["version"], 5)
            self.assertEqual(d["versions"][PRE + "comments/c1"]["version"], 1)

    def test_I3_batch_reply_not_committed_is_a_refusal(self):
        """I3: a structured batch reply that says committed: false is not ok, and records no version."""
        with tempfile.TemporaryDirectory() as base:
            ti = {"action": "batch", "url": URL, "writes": [
                {"op": "update", "collection": PRE + "posts", "doc_id": "p1", "file_path": "/x/0000.json", "if_version": 4}]}
            resp = {"db_write": {"op": "batch", "committed": False,
                                 "results": [{"op": "update", "collection": PRE + "posts", "doc_id": "p1", "version": 9}]}}
            d = kc.seen_record(base, ti, resp)
            self.assertFalse(list(d["batches"].values())[0]["ok"])
            self.assertNotIn(PRE + "posts/p1", d["versions"])

    def test_stress_I3_a_refused_id_in_a_committed_reply_stays_ok(self):
        """I3 stress: a post id holding 'refused' in a committed reply is no refusal (b8864c16 kept)."""
        with tempfile.TemporaryDirectory() as base:
            did = "cl81-a-part-is-refused-only-for-work-it-took"
            ti = {"action": "batch", "url": URL, "writes": [
                {"op": "update", "collection": PRE + "posts", "doc_id": did, "file_path": "/x/0000.json", "if_version": 5}]}
            resp = {"db_write": {"op": "batch", "committed": True,
                                 "results": [{"op": "update", "collection": PRE + "posts", "doc_id": did, "version": 6}]}}
            d = kc.seen_record(base, ti, resp)
            self.assertTrue(list(d["batches"].values())[0]["ok"])
            self.assertEqual(d["versions"][PRE + "posts/" + did]["version"], 6)


if __name__ == "__main__":
    unittest.main()
