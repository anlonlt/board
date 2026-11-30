"""CL90: web sync reads the versions ArtifactData really returns, so a pinned update to an existing post goes through
the first time; and resume's landed stamp is written under no session's id.

Review CR-train-board-data-12 (redirect): on a real web session `artifact sync` could not update an existing document.
The PostToolUse hook (`kit_config.seen_record`) got the reply as an object and read no version from it, so the next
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
from test_handoff import TOKEN, api_req, kit  # noqa: E402
import test_cl72_one_way as one_way  # noqa: E402
import test_cl79_stop_counts_mine as cl79  # noqa: E402

kc = one_way.kc
PRE, URL = one_way.PRE, one_way.URL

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


class StructuredArtifact(one_way.FakeArtifact):
    """The fake Artifact of CL72, answering with the reply objects the tool returns today. Its versions move by STEP
    (other writers, the server's own bookkeeping): only a version read from the reply is right, never a guess."""
    STEP = 3

    def put(self, coll, did, data):
        v = self.docs.get("%s/%s" % (coll, did), (0, None))[0] + self.STEP
        self.docs["%s/%s" % (coll, did)] = (v, data)
        return v

    def call(self, ti):
        act = ti["action"]
        if act in ("get", "list", "query"):
            if act == "get":
                key = "%s/%s" % (ti["collection"], ti["doc_id"])
                items = [(key, self.docs[key])] if key in self.docs else []
            else:
                where = (ti.get("query") or {}).get("where") or []
                items = []
                for key, (v, data) in sorted(self.docs.items()):
                    if key.rsplit("/", 1)[0] != ti["collection"]:
                        continue
                    ok = True
                    for f, op, val in where:
                        x = data.get(f)
                        ok = ok and (x == val if op in ("==", "eq") else (x is not None and str(x) > str(val))
                                     if op == ">" else True)
                    if ok:
                        items.append((key, (v, data)))
            files = []
            for key, (v, data) in items:
                coll, did = key.rsplit("/", 1)
                p = Path(ti["out_dir"]) / coll / (did + ".json")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(data))
                files.append({"id": did, "path": str(p), "bytes": p.stat().st_size, "version": v})
            rd = {"op": act, "collection": ti["collection"],
                  "docs": [{"id": k.rsplit("/", 1)[1], "data": {}, "version": v} for k, (v, _) in items],
                  "saved": {"dir": str(Path(ti["out_dir"]) / ti["collection"]), "files": files, "skipped": []}}
            if act == "get":
                rd.update(doc_id=ti["doc_id"], found=bool(items))
            return {"db_read": rd}
        if act == "batch":
            for i, w in enumerate(ti["writes"]):
                key = "%s/%s" % (w["collection"], w["doc_id"])
                cur = self.docs.get(key, (0, None))[0]
                if cur and w.get("if_version") != cur:
                    raise Refused("version_mismatch: writes[%d] %s has changed since; its current version is %d"
                                           " — the whole batch wrote nothing" % (i, key, cur))
            res = []
            for w in ti["writes"]:
                data = json.loads(Path(w["file_path"]).read_text()) if w.get("file_path") else w.get("data")
                res.append({"op": w["op"], "collection": w["collection"], "doc_id": w["doc_id"],
                            "version": self.put(w["collection"], w["doc_id"], data)})
            return {"written": {"url": URL}, "owned": True, "db_write": {"op": "batch", "committed": True, "results": res}}
        raise AssertionError(act)


class SyncPinned(one_way.OneWay):
    """`kit.py artifact sync` end to end against the structured fake: an update to an existing post goes through first
    time, twice in a row."""

    def setUp(self):
        super().setUp()
        self.live = StructuredArtifact()
        self.errors = []

    def make(self, ti, before=None):
        why = one_way.guard.board_verdict(ti, str(self.proj), True)
        if why:
            self.refused.append((ti, why))
            return None
        if before:
            before()
        try:
            resp, err = self.live.call(ti), False
        except Refused as e:                     # a refused batch: a tool error, its text to the hook
            resp, err = str(e), True
            self.errors.append(resp)
            self.batch_refusals += 1
        kc.seen_record(str(self.art), ti, resp, error=err)
        return resp

    def edit(self, did, n):
        self.local("posts/" + did, {"title": did, "column": "doing", "updated_at": self.stamp(),
                                     "rows": [{"key": "a", "note": "edit %d" % n}]})

    def test_I2_an_existing_post_updated_twice_goes_through_first_time(self):
        """I2 (asked CR-train-board-data-12): a post that exists on the live board, edited here and synced, then edited
        and synced again: each batch is pinned to the version the last reply named and none is refused."""
        self.live.put(PRE + "posts", "cl90-x", {"title": "cl90-x", "updated_at": "2026-11-27T02:00:00Z"})
        self.sync()
        for n in (1, 2):
            self.edit("cl90-x", n)
            self.sync()
            self.assertEqual(self.live.docs[PRE + "posts/cl90-x"][1]["rows"][0]["note"], "edit %d" % n)
        self.assertEqual(self.errors, [])
        self.assertEqual(self.batch_refusals, 0)
        self.assertEqual(self.refused, [])

    def test_stress_I2_many_posts_and_comments_two_rounds_no_refusal(self):
        """I2 stress: five existing posts and their comments, versions moving by 3, two edit rounds: never refused."""
        for i in range(5):
            self.live.put(PRE + "posts", "cl90-p%d" % i, {"title": "p%d" % i, "updated_at": "2026-11-27T02:00:00Z"})
            self.live.put(PRE + "comments", "c90-%d" % i, {"post_id": "cl90-p%d" % i, "text": "c",
                                                          "created_at": "2026-11-27T02:00:00Z"})
        self.sync()
        for n in (1, 2):
            for i in range(5):
                self.edit("cl90-p%d" % i, n)
                self.local("comments/c90-%d" % i, {"post_id": "cl90-p%d" % i, "text": "c %d" % n,
                                                    "created_at": "2026-11-27T02:00:00Z"})
            self.sync()
        self.assertEqual(self.errors, [])
        for i in range(5):
            self.assertEqual(self.live.docs[PRE + "posts/cl90-p%d" % i][1]["rows"][0]["note"], "edit 2")
            self.assertEqual(self.live.docs[PRE + "comments/c90-%d" % i][1]["text"], "c 2")


class LandedStamp(cl79.StopCountsMine):
    """resume's mark_landed on the CL79 board: the stamp is on the copy, no session owns it."""

    def landed(self):
        s = {"post": cl79.POST, "landed": "abc1234def", "newer": []}
        if os.environ.get("KIT_BOARD_TOKEN") != TOKEN:         # board_cli, which mark_landed runs, reads it there
            old = os.environ.get("KIT_BOARD_TOKEN")
            os.environ["KIT_BOARD_TOKEN"] = TOKEN
            self.addCleanup(lambda: os.environ.pop("KIT_BOARD_TOKEN", None) if old is None
                            else os.environ.__setitem__("KIT_BOARD_TOKEN", old))
        self.assertTrue(kit.mark_landed(s))
        return api_req(self.url, "doc/posts/" + cl79.POST, None, TOKEN)

    def test_I4_a_session_that_only_reads_owns_no_post(self):
        """I4 (asked CR-train-board-data-12): after resume's landed stamp the stop count is 0, and the stamp is there."""
        self.load_all()
        self.assertEqual(self.status(), 0)
        doc = self.landed()
        self.assertEqual((doc.get("data") or doc).get("landed"), "abc1234def")
        self.assertEqual(self.status(), 0)
        actors = [c["actor"] for c in self.changes() if c["doc_id"] == cl79.POST and c["op"] == "update"]
        self.assertTrue(actors and all(not kit.change_is_mine(c, cl79.ME) for c in self.changes()
                                       if c["doc_id"] == cl79.POST and c["op"] == "update"), actors)

    def test_stress_I4_a_web_session_id_still_owns_nothing_but_its_own_edit_counts(self):
        """I4 stress: the session is named by the web's own variable (no KIT_ACTOR), resume stamps twice: still 0; then
        the session edits its post itself: exactly 1."""
        os.environ.pop("KIT_ACTOR", None)
        os.environ["CLAUDE_CODE_REMOTE_SESSION_ID"] = "session_cl90web"
        self.addCleanup(os.environ.pop, "CLAUDE_CODE_REMOTE_SESSION_ID", None)
        self.load_all()
        self.landed()
        self.landed()
        self.assertEqual(self.status(), 0)
        api_req(self.url, "doc/posts/" + cl79.POST, {"data": {"title": "mine now", "updated_at": "2026-11-30T03:00:00Z"}},
                TOKEN, "PUT", actor="session_cl90web")
        self.assertEqual(self.status(), 1)


_own_tests_only(SyncPinned, one_way.OneWay)
_own_tests_only(LandedStamp, cl79.StopCountsMine)


if __name__ == "__main__":
    unittest.main()
