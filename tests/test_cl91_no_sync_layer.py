"""CL91: the Artifact without the sync layer: plain ArtifactData calls, a light guard, each session writes its own post
pinned to its reply's version.

The owner's design (2026-11-29/30): "replace the kit's Artifact sync layer (pull/load/reconcile/sync/pins/printed-call
guard) with the plain ArtifactData calls plus a light guard. Today it cost hours: every web session synced a board the
owner was not even opening, and stale pins blocked CL67, CL81, CL87."

The session below is played against a fake Artifact database (versions, pinned writes refused as tool errors, out_dir
saves) and a real local board server; every call it makes goes through the real guard (kit_orchestrator_guard.py) and
the real PostToolUse record (kit_config.seen_record), as on the web. Each test names the intent case it covers.

Run via: python3 -m unittest tests.test_cl91_no_sync_layer -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import BOOT, ROOT, TOKEN, api_req, kit  # noqa: E402

HOOKS = ROOT / "kit" / "hooks"
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "kit"))
from kitcore import board_store as kc  # noqa: E402  P2.6: was the hooks' kit_config.py


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load("kit_orchestrator_guard_cl91", HOOKS / "guard.py")
URL = "https://claude.ai/artifact/TESTBOARD"
PRE = "repos/board/"
PID = "cl91-test-step"


class Refused(Exception):
    pass


class FakeArtifact:
    """The Artifact's database as ArtifactData answers: a write to an existing document needs its version, a stale one
    is refused (a tool error naming the current version), `update` merges ({"__delete__": true} removes a field)."""

    def __init__(self):
        self.docs = {}

    def write(self, coll, did, data, merge=False):
        key = "%s/%s" % (coll, did)
        v, old = self.docs.get(key, (0, None))
        new = dict(old or {}) if merge else {}
        for k, x in data.items():
            if isinstance(x, dict) and x.get("__delete__"):
                new.pop(k, None)
            else:
                new[k] = x
        self.docs[key] = (v + 1, new)
        return v + 1

    def call(self, ti):
        act = ti["action"]
        if act in ("get", "list", "query"):
            items = []
            for key, (v, data) in sorted(self.docs.items()):
                coll, did = key.rsplit("/", 1)
                if coll != ti["collection"] or (act == "get" and did != ti["doc_id"]):
                    continue
                ok = True
                for f, op, val in (ti.get("query") or {}).get("where") or []:
                    x = data.get(f)
                    ok = ok and (x == val if op in ("==", "eq") else (x is not None and str(x) > str(val)))
                if ok:
                    items.append((did, v, data))
            files = []
            for did, v, data in items:
                p = Path(ti["out_dir"]) / ti["collection"] / (did + ".json")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(data))
                files.append({"id": did, "path": str(p), "version": v})
            return {"db_read": {"op": act, "collection": ti["collection"], "saved": {"files": files},
                                "docs": [{"id": d, "version": v} for d, v, _ in items]}}
        if act in ("set", "update"):
            key = "%s/%s" % (ti["collection"], ti["doc_id"])
            cur = self.docs.get(key, (0, None))[0]
            if cur and ti.get("if_version") != cur:
                raise Refused('Write refused, nothing written: "%s" has changed since; its current version is %d.' % (key, cur)
                              if ti.get("if_version") else "A write to an existing document carries no if_version: refused.")
            data = json.loads(Path(ti["file_path"]).read_text()) if ti.get("file_path") else ti["data"]
            v = self.write(ti["collection"], ti["doc_id"], data, merge=act == "update")
            return {"db_write": {"op": act, "collection": ti["collection"], "doc_id": ti["doc_id"], "version": v}}
        raise AssertionError("not a call a session makes here: %s" % act)


class Session(unittest.TestCase):
    """A web session: a local board seeded from git, the fake Artifact, the guard and the hook."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.proc = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"), str(self.proj)],
                                     stdout=subprocess.PIPE, text=True)
        stack.callback(lambda: (self.proc.terminate(), self.proc.wait(timeout=60), self.proc.stdout.close()))
        self.url = "http://127.0.0.1:" + self.proc.stdout.readline().strip()
        self.art = self.tmp / "art"
        env = {"KIT_ARTIFACT_DIR": str(self.art), "KIT_ARTIFACT_PREFIX": PRE, "KIT_ARTIFACT_URL": URL,
               "KIT_BOARD_URL": self.url, "KIT_PLATFORM": "web", "KIT_STALE_OK": None}
        for k, v in env.items():
            old = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
            self.addCleanup(lambda k=k, old=old: os.environ.pop(k, None) if old is None else os.environ.__setitem__(k, old))
        self.live = FakeArtifact()
        self.calls = []

    # ---- the session's gestures
    def local(self, coll, did, data):
        """A write on the local copy that keeps its stamps (a git seed, or a kit command's own updated_at)."""
        cur = api_req(self.url, "doc/%s/%s" % (coll, did), None, TOKEN) or {}
        api_req(self.url, "db/batch", {"writes": [{"op": "set", "collection": coll, "doc_id": did, "data": data,
                                                   "if_version": cur.get("version", 0)}], "sync": True}, TOKEN)

    def local_get(self, coll, did):
        return (api_req(self.url, "doc/%s/%s" % (coll, did), None, TOKEN) or {}).get("data")

    def make(self, ti):
        """One ArtifactData call as Claude Code makes it: the PreToolUse guard, the tool, the PostToolUse record."""
        why = guard.board_verdict(ti, str(self.proj), False)
        self.assertIsNone(why, "the guard refused a call the kit printed: %s" % why)
        self.calls.append(ti)
        try:
            resp, err = self.live.call(ti), False
        except Refused as e:
            resp, err = str(e), True
        kc.seen_record(str(self.art), ti, resp, error=err)
        return not err

    def post(self, pid=PID, again=False):
        txt, calls = kit._artifact.artifact_post(pid, url=self.url, token=TOKEN, again=again)
        return txt, [self.make(c) for c in calls], calls

    def read(self):
        for c in kit._artifact.read_calls(url=self.url, token=TOKEN):
            self.make(c)
        return kit._artifact.artifact_ingest(url=self.url, token=TOKEN)

    def started(self, data):
        """The post on the Artifact (the orchestrator made it) and in git; the session's first read takes it in."""
        self.live.write(PRE + "posts", PID, dict(data))
        self.local("posts", PID, dict(data, updated_at="2026-11-01T00:00:00Z"))
        self.read()


POST = {"title": "CL91 test step", "status": "in progress", "column": "todo", "train": "green-main", "part": "CL91",
        "updated_at": "2026-11-30T03:00:00Z"}


class NoSyncLayer(Session):
    def test_I1_start_form_and_post_in_four_calls(self):
        """I1: a web part starts, forms its post and writes it with one pinned call: two filtered reads, one update;
        no pull of the whole board, no reconcile, no batch, nothing of anyone else's written."""
        self.live.write(PRE + "posts", "other-step", {"title": "someone else's", "updated_at": "2026-11-30T02:00:00Z"})
        self.started(POST)
        reads = list(self.calls)
        self.assertEqual(len(reads), 2)
        for c in reads:
            self.assertEqual(c["action"], "query")
            self.assertTrue(c["out_dir"] and c["query"].get("where") and c["query"].get("limit"))
        self.local("posts", PID, dict(self.local_get("posts", PID), lead="the new lead", updated_at="2026-11-30T04:00:00Z"))
        txt, ok, calls = self.post()
        self.assertEqual(ok, [True], txt)
        self.assertEqual([(c["action"], c["doc_id"], c.get("if_version")) for c in calls], [("update", PID, 1)])
        self.assertEqual(set(json.loads(Path(calls[0]["file_path"]).read_text())), {"lead", "updated_at"})
        self.assertEqual(self.live.docs[PRE + "posts/" + PID][1]["lead"], "the new lead")
        self.assertEqual(self.live.docs[PRE + "posts/other-step"][0], 1)            # never written by this session
        self.assertEqual(len(self.calls), 3)
        self.assertIn("nothing to send", self.post()[0])                            # landed: nothing left

    def test_stress_I1_new_post_and_own_comment_without_any_read_version(self):
        """I1 stress: a post whose version is not known here is read first (one get, "No document"), then goes as a
        create, and a reply made here under it goes with it; a comment from git older than this container's first read is never re-sent."""
        self.local("comments", "old-c", {"post_id": PID, "text": "from git", "created_at": "2026-10-01T00:00:00Z"})
        self.read()                                                                  # an empty board: nothing new
        self.local("posts", PID, dict(POST, updated_at="2026-11-30T05:00:00Z"))
        self.local("comments", "reply-1", {"post_id": PID, "text": "mine", "created_at": kit._steps._now_z()})
        txt, ok, calls = self.post()
        self.assertEqual([(c["action"], c["doc_id"]) for c in calls], [("get", PID)], txt)   # read first, never blind
        txt, ok, calls = self.post()
        self.assertEqual(ok, [True, True], txt)
        self.assertEqual([(c["action"], c["doc_id"], c.get("if_version")) for c in calls],
                         [("set", PID, None), ("set", "reply-1", None)])
        self.assertNotIn(PRE + "comments/old-c", self.live.docs)

    def test_a_post_made_here_goes_as_a_create_with_no_read_first(self):
        """The owner, 2026-12-02: a step planned in this container (step new marks it) costs one write, not a read
        and a write; a clash with a post already on the Artifact is refused there and re-read, never overwritten."""
        self.read()
        self.local("posts", PID, dict(POST, updated_at="2026-11-30T05:00:00Z"))
        kit._artifact.mark_new_post(PID)
        txt, ok, calls = self.post()
        self.assertEqual(ok, [True], txt)
        self.assertEqual([(c["action"], c["doc_id"], c.get("if_version")) for c in calls], [("set", PID, None)])
        self.assertEqual(len(self.live.docs[PRE + "posts/" + PID][1]) > 0, True)

    def test_stress_I1_a_leftover_file_is_no_read_and_an_empty_answer_is(self):
        """I1 stress (found on the real run, 2026-11-30): a file the old layer left in the read folder (kit_docs/_index)
        never counts as a read of the board; a read the session made that matched nothing does."""
        left = self.art / "in" / "repos" / "board" / "kit_docs" / "_index.json"
        left.parent.mkdir(parents=True)
        left.write_text("{}")
        self.assertEqual(kit._artifact.artifact_ingest(url=self.url, token=TOKEN), {"taken": 0, "merged": 0})
        self.assertIn("not read in this container", kit._artifact.read_due())
        self.read()                                                                  # an empty board: two empty answers
        self.assertEqual(kit._artifact.read_due(), "")

    def test_stress_I1_the_printed_read_that_matched_nothing_counts_and_nothing_else_does(self):
        """I1 stress (found on a web session, 2026-12-11): resume printed READ FIRST, both queries matched nothing, no
        file was saved, and resume said "not read in this container" again and again. The reply hook records the printed
        read, an empty one (even one the tool calls an error) included; a get of one post, a narrower query or one
        collection alone does not make the copy fresh."""
        calls = kit._artifact.read_calls(url=self.url, token=TOKEN)
        art = str(self.art)
        empty = "No documents matched the query; nothing was saved."
        kc.seen_record(art, {"action": "get", "url": URL, "collection": PRE + "posts", "doc_id": "p1",
                             "out_dir": calls[0]["out_dir"]}, {"db_read": {"op": "get", "found": False}})
        later = json.loads(json.dumps(calls[0]))
        later["query"]["where"][0][2] = "2999-01-01T00:00:00Z"                       # reads less than the printed read
        kc.seen_record(art, later, empty)
        narrow = json.loads(json.dumps(calls[1]))
        narrow["query"]["where"].append(["post_id", "==", "p1"])
        kc.seen_record(art, narrow, empty)
        kc.seen_record(art, calls[0], empty, error=True)                            # posts: matched nothing
        self.assertIn("not read in this container", kit._artifact.read_due())       # comments not read yet
        kc.seen_record(art, calls[1], {"db_read": {"op": "query", "collection": calls[1]["collection"], "docs": [],
                                                   "saved": {"files": []}}})
        self.assertEqual(kit._artifact.read_due(), "")
        self.assertEqual(kit._artifact.artifact_ingest(url=self.url, token=TOKEN), {"taken": 0, "merged": 0})
        self.assertEqual(kit._artifact.read_due(), "")                               # the take-in leaves it read
        marks = kc.seen_read(art)["read_mark"]
        self.assertEqual(sorted(marks), ["comments", "posts"])                       # the marks stay
        # the MCP form of the same read (db_query, wrapped by the harness) counts the same way
        with open(os.path.join(art, kc.SEEN), "w") as fh:
            json.dump({"read_mark": marks, "read_asked": time.time()}, fh)
        for c in calls:
            m = kit._artifact.mcp_query_of(c)
            kc.seen_record(art, {"action": "query", "collection": m["collection"],
                                 "mcp_call": {"tool_name": "db_query", "tool_input": m}}, '{"docs": [], "nextCursor": ""}')
        self.assertEqual(kit._artifact.read_due(), "")

    def test_stress_I1_a_no_document_get_is_answered_even_as_an_error(self):
        """I1 stress: `artifact post` asks for one get of a post not known here; the tool says "No document" (here as a
        tool error): the reply is recorded as absent, so the next `artifact post` sends the create, never the get again."""
        self.read()
        self.local("posts", PID, dict(POST, updated_at="2026-11-30T05:00:00Z"))
        txt, calls = kit._artifact.artifact_post(PID, url=self.url, token=TOKEN)
        self.assertEqual([(c["action"], c["doc_id"]) for c in calls], [("get", PID)], txt)
        kc.seen_record(str(self.art), calls[0], 'No document "%s" in %s.' % (PID, calls[0]["collection"]), error=True)
        txt, ok, calls = self.post()
        self.assertEqual([(c["action"], c["doc_id"]) for c in calls], [("set", PID)], txt)
        self.assertEqual(ok, [True], txt)

    def test_stress_I1_the_reply_hook_sees_every_board_reply(self):
        """I1 stress: the settings line of PostToolUse names no matcher narrower than its hooks: observe.py runs on every
        tool, so the ArtifactData reply reaches the record (a `Bash|TaskCreate|TaskUpdate` matcher kept it out)."""
        hook = _load("kit_hook_table_cl91", ROOT / "kit" / "hook.py")
        for rt in hook.RUNTIMES:                 # every row's tools are covered by its event's line (ANY: no matcher)
            for ev in hook.events(rt):
                line = hook.tools(rt, ev)
                for _, on, f, _, _ in hook.rows(rt, ev):
                    if line is not None:
                        self.assertIsNotNone(on, "%s %s: %s runs on every call, the line only on %s" % (rt, ev, f, line))
                        self.assertLessEqual(set(on.split("|")), set(line.split("|")), "%s %s %s" % (rt, ev, f))
        for rt in ("web", "cli"):
            self.assertIsNone(hook.tools(rt, "PostToolUse"))
            self.assertIsNone(hook.tools(rt, "PostToolUseFailure"))
            self.assertIn("ArtifactData", hook.tools(rt, "PreToolUse"))
        s = json.loads((ROOT / ".claude" / "settings.json").read_text())
        self.assertFalse([g for g in s["hooks"]["PostToolUse"] if ".kit/hook.py" in json.dumps(g) and g.get("matcher")])

    def test_I2_pinned_write_after_another_sessions_write_rereads_and_lands(self):
        """I2: the orchestrator wrote my post since my read: my pinned write is refused, the kit re-reads that one
        document, and the retry lands with my field and theirs both kept."""
        self.started(POST)
        self.local("posts", PID, dict(self.local_get("posts", PID), lead="mine", updated_at="2026-11-30T04:00:00Z"))
        self.live.write(PRE + "posts", PID, {"review_orchestrator": "orch-2", "updated_at": "2026-11-30T04:30:00Z"},
                        merge=True)                                                  # the other session: v2
        txt, ok, _ = self.post()
        self.assertEqual(ok, [False], txt)                                           # refused: pinned to v1
        # NL1: the refusal named v2: the retry goes pinned to it at once, no re-read round
        txt, ok, calls = self.post()
        self.assertEqual(ok, [True], txt)
        self.assertEqual((calls[0]["action"], calls[0]["if_version"]), ("update", 2))
        v, live = self.live.docs[PRE + "posts/" + PID]
        self.assertEqual((v, live["lead"], live["review_orchestrator"]), (3, "mine", "orch-2"))

    def test_stress_I2_their_field_is_never_erased_by_my_older_copy(self):
        """I2 stress: they changed a field I never touched AND removed another; my retry sends only my own field, so
        their value stands and the removed field does not come back."""
        self.started(dict(POST, note="to be removed", owner_field="old"))
        self.local("posts", PID, dict(self.local_get("posts", PID), lead="mine", updated_at="2026-11-30T04:00:00Z"))
        self.live.write(PRE + "posts", PID, {"owner_field": "new", "note": {"__delete__": True}}, merge=True)
        self.post()
        txt, ok, calls = self.post()                                                 # NL1: pinned at once
        self.assertEqual(ok, [True], txt)
        sent = json.loads(Path(calls[0]["file_path"]).read_text())
        self.assertNotIn("owner_field", sent)
        live = self.live.docs[PRE + "posts/" + PID][1]
        self.assertEqual((live["owner_field"], live["lead"], "note" in live), ("new", "mine", False))

    def test_I3_refused_twice_stops_and_again_rereads_once_more(self):
        """I3: a second refusal after the re-read stops with the one command to run (retried once, never a loop);
        `--again` re-reads once more and lands."""
        self.started(POST)
        self.local("posts", PID, dict(self.local_get("posts", PID), lead="mine", updated_at="2026-11-30T04:00:00Z"))
        self.live.write(PRE + "posts", PID, {"x": 1}, merge=True)
        self.post()                                                                  # refused at v2
        self.live.write(PRE + "posts", PID, {"x": 2}, merge=True)                    # they write again in between
        txt, ok, _ = self.post()                                                     # NL1: pinned to v2 at once: refused
        self.assertEqual(ok, [False])
        txt, ok, calls = self.post()
        self.assertTrue(txt.startswith("REFUSED TWICE"), txt)
        self.assertEqual(calls, [])
        self.assertIn("--again", txt)
        txt, ok, calls = self.post(again=True)                                       # NL1: pinned to the version named
        self.assertEqual([c["action"] for c in calls], ["update"])
        self.assertEqual(ok, [True], txt)
        self.assertEqual(self.live.docs[PRE + "posts/" + PID][1]["x"], 2)

    def test_stress_I3_nothing_left_by_an_earlier_session_refuses_a_call(self):
        """I3 stress: the files the old layer kept (printed.json, pending.json, state.json) from an earlier session,
        even naming other calls, refuse nothing: the guard reads none of them, and the post still lands."""
        self.art.mkdir(parents=True, exist_ok=True)
        for f in ("printed.json", "pending.json", "state.json"):
            (self.art / f).write_text(json.dumps({"v": 3, "at": time.time(), "by": "artifact sync", "ids": ["x/y"],
                                                  "calls": [{"shape": {"action": "get"}, "input": {}, "used": None}],
                                                  "versions": {"posts/" + PID: 99}}))
        self.started(POST)
        self.local("posts", PID, dict(self.local_get("posts", PID), lead="mine", updated_at="2026-11-30T04:00:00Z"))
        txt, ok, calls = self.post()
        self.assertEqual(ok, [True], txt)
        self.assertEqual(calls[0]["if_version"], 1)
        for name in ("artifact_sync", "artifact_pull", "artifact_load", "artifact_reconcile", "artifact_pin",
                     "artifact_sent", "artifact_push"):
            self.assertFalse(hasattr(kit, name), "%s is still in the kit" % name)
        self.assertFalse(hasattr(kc, "ledger_match"))


class Guard(unittest.TestCase):
    """I4: the one board rule, every role."""

    def v(self, ti):
        return guard.board_verdict(dict({"url": URL}, **ti), "/nonexistent", False)

    def test_I4_a_read_without_out_dir_is_refused(self):
        """I4: a get, list or query of the board with no out_dir is refused; a list or query with out_dir but neither
        a where nor a limit is refused; with both, it passes; writes are not policed."""
        self.assertIn("out_dir", self.v({"action": "get", "collection": PRE + "posts", "doc_id": "p"}))
        self.assertIn("where", self.v({"action": "list", "collection": PRE + "posts", "out_dir": "/tmp/x"}))
        self.assertIsNone(self.v({"action": "get", "collection": PRE + "posts", "doc_id": "p", "out_dir": "/tmp/x"}))
        self.assertIsNone(self.v({"action": "query", "collection": PRE + "comments", "out_dir": "/tmp/x",
                                  "query": {"where": [["post_id", "==", "p"]]}}))
        self.assertIsNone(self.v({"action": "list", "collection": PRE + "posts", "out_dir": "/tmp/x", "query": {"limit": 5}}))
        for w in ({"action": "set", "collection": PRE + "posts", "doc_id": "p", "data": {"a": 1}},
                  {"action": "update", "collection": PRE + "posts", "doc_id": "other", "data": {"a": 1}, "if_version": 3},
                  {"action": "batch", "writes": [{"op": "set", "collection": PRE + "comments", "doc_id": "c", "data": {}}]}):
            self.assertIsNone(self.v(w))

    def test_stress_I4_the_hook_refuses_with_exit_2_and_spares_other_databases(self):
        """I4 stress: through the real hook process (stdin JSON, exit 2), for a part as for anyone: a query of an
        attached board's comments with a limit but no out_dir is refused; a read of another database passes, and so
        does the next page of a list (its cursor)."""
        def run(ti):
            data = {"hook_event_name": "PreToolUse", "tool_name": "ArtifactData", "tool_input": dict({"url": URL}, **ti),
                    "cwd": str(ROOT)}
            return subprocess.run([sys.executable, "-I", str(HOOKS / "guard.py")], input=json.dumps(data),
                                  capture_output=True, text=True, env=dict(os.environ, KIT_ROLE="part"), timeout=60)
        r = run({"action": "query", "collection": "repos/harmonize/comments", "query": {"limit": 1000}})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("out_dir", r.stderr)
        self.assertEqual(run({"action": "list", "collection": "decks"}).returncode, 0)
        self.assertEqual(run({"action": "list", "collection": PRE + "posts", "out_dir": "/tmp/x",
                              "query": {"cursor": "abc"}}).returncode, 0)


if __name__ == "__main__":
    unittest.main()
