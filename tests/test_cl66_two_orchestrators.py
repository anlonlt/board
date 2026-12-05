"""CL66: two orchestrators each keep their address: a takeover never replaces the other one's.

The owner, 2026-11-27: "Why are you taking over antigravity orchestrator messages?" Two orchestrators can run at once
(agy on a computer, one on the web). Every guide told a new orchestrator to write its own id into
`_orchestrator.session_id`, and the clerk sent the owner's words to that one id: web orchestrator 3 did so at 03:26
and took the Antigravity orchestrator's messages until 03:50.

Now each orchestrator writes its own address with `kit.py address` (one `addr_*` field per runtime and computer), and
the clerk sends words meant for "the orchestrator" to the one that owns the post, else to every live one listed.

Run via: python3 -m unittest tests.test_cl66_two_orchestrators -v
"""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN  # noqa: E402
from test_launch import Base, make_repo  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = _load("cl66_post_gate", ROOT / "kit" / "board" / "post_gate.py")
CLI = _load("cl66_board_cli", ROOT / "kit" / "board" / "board_cli.py")

SESSION_VARS = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_REMOTE_SESSION_ID", "KIT_SESSION_ID", "KIT_DEVICE",
                "CLAUDE_CODE_REMOTE", "KIT_PLATFORM", "ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID", "CLAUDECODE")
AGY = {"KIT_PLATFORM": "agy", "KIT_SESSION_ID": "agy-conv-1", "KIT_DEVICE": "owners-laptop"}
WEB3 = {"KIT_PLATFORM": "web", "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_web3"}
WEB4 = {"KIT_PLATFORM": "web", "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_web4"}
CLI_A = {"KIT_PLATFORM": "cli", "CLAUDE_CODE_SESSION_ID": "cli-a-orch", "KIT_DEVICE": "desk-a"}
CLI_A2 = {"KIT_PLATFORM": "cli", "CLAUDE_CODE_SESSION_ID": "cli-a-orch-2", "KIT_DEVICE": "desk-a"}
CLI_B = {"KIT_PLATFORM": "cli", "CLAUDE_CODE_SESSION_ID": "cli-b-orch", "KIT_DEVICE": "desk-b"}

# The live board's `_orchestrator` on 2026-12-05 (fields that matter): a claim left its own `orchestrator` field (hTv3)
# different from its session_id (gUh8)
LIVE = {"title": "Ask the orchestrator", "column": "info", "part": "orchestrator", "runtime": "claude-web",
        "session_id": "session_01AE1HGgUh8Sv1kgtfVmCydq", "orchestrator": "session_01AE1HGhTv3BZfVoa4KNB3Sk",
        "orchestrator_device": "web", "claimed_at": "2026-12-05T04:30:00Z", "updated_at": "2026-12-05T04:30:00Z"}


def as_session(env):
    clean = {k: v for k, v in os.environ.items() if k not in SESSION_VARS}
    clean.update(env)
    return mock.patch.dict(os.environ, clean, clear=True)


def merge(doc, fields):
    """What an ArtifactData `update` (and the local board's merge) does: top-level fields replaced, the rest kept."""
    out = dict(doc)
    out.update(fields)
    return out


def live_orchestrator_doc():
    """The real local board's `_orchestrator` when this container has it (the live board's copy), else the snapshot."""
    db = ROOT / ".kit" / "board_data" / "board.db"
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        try:
            got = con.execute("select data from docs where collection='posts' and doc_id='_orchestrator'").fetchone()
        finally:
            con.close()
        d = json.loads(got[0]) if got else None
    except Exception:  # noqa: BLE001 - no live copy here: the snapshot
        d = None
    return d if isinstance(d, dict) and d.get("session_id") else dict(LIVE)


class FakeBoard:
    """The board server's routes `_route_thread` reads, over in-memory posts and comments."""

    def __init__(self, posts, comments):
        self.posts, self.comments = posts, comments

    def __call__(self, method, path, body=None, timeout=None):
        if path.startswith("/_api/comments/threads/"):
            tid = urllib.parse.unquote(path.rsplit("/", 1)[1])
            c = next(c for c in self.comments.values() if c.get("thread_id") == tid)
            return {"status": "sent to you — awaiting reply", "text": c.get("text"), "anchor": {"id": c.get("post_id")}}
        if path.startswith("/_api/db/comments?"):
            q = urllib.parse.parse_qs(path.split("?", 1)[1])
            where = json.loads(q["where"][0])
            docs = [{"id": i, "version": 1, "data": c} for i, c in self.comments.items()
                    if all(c.get(f) == v for f, _, v in where)]
            return {"docs": docs}
        if path.startswith("/_api/db/posts/"):
            pid = urllib.parse.unquote(path[len("/_api/db/posts/"):])
            p = self.posts.get(pid)
            return {"exists": p is not None, "data": p or {}}
        raise AssertionError(path)


def route(posts, comment):
    c = dict(comment, thread_id="t1")
    return CLI._route_thread(FakeBoard(posts, {"c1": c}), "t1")


def two():
    """`_orchestrator` with both orchestrators' addresses: agy wrote first, then web orchestrator 3."""
    o = {"title": "Ask", "session_id": "agy-conv-1"}
    o = merge(o, G.address_fields(o, "agy-conv-1", "agy", "owners-laptop", "board-orchestrator", "2026-11-27T02:31:00Z"))
    o = merge(o, G.address_fields(o, "session_web3", "web", "web", "session_web3", "2026-11-27T03:26:00Z"))
    return o


class Fields(unittest.TestCase):
    def test_I1_web_takeover_replaces_only_the_web_entry(self):
        o = two()
        before = dict(o["addr_agy_owners-laptop"])
        f = G.address_fields(o, "session_web4", "web", "web", "session_web4", "2026-11-27T03:50:00Z")
        self.assertEqual(set(f), {"addr_web"}, "a web takeover writes the web's entry and nothing else of agy's")
        o2 = merge(o, f)
        self.assertEqual(o2["addr_agy_owners-laptop"], before)
        self.assertEqual(o2["addr_web"]["session_id"], "session_web4")
        self.assertEqual(o2["session_id"], "agy-conv-1", "session_id named the agy one, live: it stays")
        self.assertEqual(G.orchestrator_targets("_orchestrator", o2, o2), ["agy-conv-1", "session_web4"])

    def test_stress_I1_a_takeover_written_from_a_stale_read_keeps_the_newer_agy_entry(self):
        # the web orchestrator read `_orchestrator` before agy wrote its address; its write lands after
        stale = {"title": "Ask", "session_id": "session_web3",
                 "addr_web": {"session_id": "session_web3", "platform": "web", "device": "web"}}
        f = G.address_fields(stale, "session_web4", "web", "web", "session_web4", "2026-11-27T03:50:00Z")
        now = merge(stale, G.address_fields(stale, "agy-conv-1", "agy", "owners-laptop", "", "2026-11-27T03:40:00Z"))
        landed = merge(now, f)
        self.assertEqual(landed["addr_agy_owners-laptop"]["session_id"], "agy-conv-1")
        self.assertEqual(sorted(a["session_id"] for a in G.orchestrator_addresses(landed)), ["agy-conv-1", "session_web4"])

    def test_I2_a_board_from_before_keeps_the_agy_id_as_its_own_entry(self):
        o = {"title": "Ask", "session_id": "agy-conv-1", "updated_at": "2026-11-27T02:31:00Z"}
        f = G.address_fields(o, "session_web3", "web", "web", "session_web3", "2026-11-27T03:26:00Z")
        o2 = merge(o, f)
        self.assertEqual(o2["session_id"], "agy-conv-1")
        self.assertEqual(o2["addr_legacy"]["session_id"], "agy-conv-1")
        self.assertEqual(G.orchestrator_targets("_orchestrator", o2, o2), ["agy-conv-1", "session_web3"])

    def test_stress_I2_a_lone_old_web_id_is_the_web_predecessor_and_is_replaced(self):
        o = {"title": "Ask", "session_id": "session_web2"}
        o2 = merge(o, G.address_fields(o, "session_web3", "web", "web", "", "2026-11-27T03:26:00Z"))
        self.assertEqual(o2["session_id"], "session_web3")
        self.assertNotIn("addr_legacy", o2)
        self.assertEqual(G.orchestrator_targets("_orchestrator", o2, o2), ["session_web3"])
        # and before any address was written, the lone id is still a target (never dropped)
        self.assertEqual(G.orchestrator_targets("_orchestrator", o, o), ["session_web2"])

    def test_I5_two_computers_cli_orchestrators_are_two_addresses(self):
        o = {"title": "Ask"}
        o = merge(o, G.address_fields(o, "cli-a-orch", "cli", "desk-a", "board-orchestrator", "t1"))
        o = merge(o, G.address_fields(o, "cli-b-orch", "cli", "desk-b", "board-orchestrator", "t2"))
        self.assertEqual({a["key"] for a in G.orchestrator_addresses(o)}, {"addr_cli_desk-a", "addr_cli_desk-b"})
        self.assertEqual(o["session_id"], "cli-a-orch", "the second computer never takes the first one's session_id")

    def test_stress_I5_a_successor_on_the_same_computer_replaces_its_own_only(self):
        o = {"title": "Ask"}
        for sid, dev, at in (("cli-a-orch", "desk-a", "t1"), ("cli-b-orch", "desk-b", "t2"), ("cli-a-orch-2", "desk-a", "t3")):
            o = merge(o, G.address_fields(o, sid, "cli", dev, "", at))
        self.assertEqual(sorted(a["session_id"] for a in G.orchestrator_addresses(o)), ["cli-a-orch-2", "cli-b-orch"])
        self.assertEqual(o["session_id"], "cli-a-orch-2", "session_id named its own predecessor: it moves")
        self.assertNotEqual(G.address_key("cli", "Desk A"), G.address_key("cli", "desk-b"))

    def test_I6_a_released_address_is_no_longer_sent_to(self):
        o = two()
        o2 = merge(o, G.address_fields(o, "agy-conv-1", "agy", "owners-laptop", "", "t9", release=True))
        self.assertTrue(o2["addr_agy_owners-laptop"]["released_at"])
        self.assertEqual(G.orchestrator_targets("_orchestrator", o2, o2), ["session_web3"])
        self.assertEqual(o2["session_id"], "session_web3", "session_id passes to the orchestrator still live")

    def test_stress_I6_a_new_orchestrator_takes_a_released_session_id(self):
        o = two()
        o = merge(o, G.address_fields(o, "session_web3", "web", "web", "", "t9", release=True))
        self.assertEqual(o["session_id"], "agy-conv-1")
        o = merge(o, G.address_fields(o, "agy-conv-1", "agy", "owners-laptop", "", "t10", release=True))
        self.assertEqual(o["session_id"], "")
        o = merge(o, G.address_fields(o, "session_web5", "web", "web", "", "t11"))
        self.assertEqual(o["session_id"], "session_web5")
        self.assertEqual(G.orchestrator_targets("_orchestrator", o, o), ["session_web5"])


class Router(unittest.TestCase):
    def test_I3_words_under_orchestrator_go_to_both(self):
        o = two()
        r = route({"_orchestrator": o}, {"post_id": "_orchestrator", "text": "who runs what?", "from": "owner"})
        self.assertEqual(r["target_role"], "orchestrator")
        self.assertEqual(sorted(r["target_session_ids"]), ["agy-conv-1", "session_web3"])

    def test_stress_I3_a_like_on_a_post_nobody_owns_and_a_claim_mark_on_orchestrator(self):
        o = merge(two(), {"orchestrator": "session_web3"})       # a claim's mark on `_orchestrator` itself (the live board)
        posts = {"_orchestrator": o, "old-step": {"title": "x", "part": "OLD1"}}
        r = route(posts, {"post_id": "old-step", "like": True, "text": "\U0001f44d Like: he approves this"})
        self.assertEqual(r["kind"], "like")
        self.assertEqual(sorted(r["target_session_ids"]), ["agy-conv-1", "session_web3"])
        r = route(posts, {"post_id": "_orchestrator", "text": "hello"})
        self.assertEqual(sorted(r["target_session_ids"]), ["agy-conv-1", "session_web3"])

    def test_I4_a_like_on_an_agy_owned_post_goes_to_agy_only(self):
        o = merge(two(), G.address_fields(two(), "session_web4", "web", "web", "", "t5"))   # even after a web takeover
        posts = {"_orchestrator": o, "cl99": {"part": "CL99", "orchestrator": "agy-conv-1", "session_id": "part-99"}}
        r = route(posts, {"post_id": "cl99", "like": True, "text": "\U0001f44d Like: he approves this"})
        self.assertEqual(r["target_session_ids"], ["agy-conv-1"])
        self.assertEqual(r["target_session_id"], "agy-conv-1")
        r = route(posts, {"post_id": "cl99", "answer": "B", "text": "Answer: B"})
        self.assertEqual(r["target_session_ids"], ["agy-conv-1"])

    def test_stress_I4_at_o_and_the_split_and_words_for_the_part(self):
        o = merge(two(), {"split": {"agy-conv-1": ["CL98"]}})
        posts = {"_orchestrator": o, "cl99": {"part": "CL99", "orchestrator": "agy-conv-1", "session_id": "part-99"},
                 "cl98": {"part": "CL98", "session_id": "part-98"}, "cl97": {"part": "CL97"}}
        self.assertEqual(route(posts, {"post_id": "cl99", "text": "@o look"})["target_session_ids"], ["agy-conv-1"])
        self.assertEqual(route(posts, {"post_id": "cl97", "text": "anyone?"})["target_session_ids"],
                         ["agy-conv-1", "session_web3"])
        r = route(posts, {"post_id": "cl98", "like": True, "text": "\U0001f44d Like: he approves this"})
        self.assertEqual(r["target_session_ids"], ["agy-conv-1"], "the split gives CL98 to agy")
        r = route(posts, {"post_id": "cl99", "text": "fix the title"})
        self.assertEqual((r["target_role"], r["target_session_ids"]), ("part", ["part-99"]), "words for the part stay the part's")


class Command(Base):
    """`kit.py address` on a real local board server, as one session or another."""

    def seed(self, orch):
        repo = make_repo(self.tmp / "repo", {"project": "Board", "board_url": "http://127.0.0.1:8765", "kit": {"runtime": "local"}})
        self.local("posts/_orchestrator", orch)
        k = self.kit_in(repo)
        return k

    def orch(self):
        return self.local("posts/_orchestrator")["data"]

    def test_I1_kit_py_address_web_takeover_leaves_the_agy_entry(self):
        k = self.seed({"title": "Ask the orchestrator", "column": "info", "session_id": "agy-conv-1"})
        with as_session(AGY):
            r = k.address(url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["key"], "addr_agy_owners-laptop")
        for env in (WEB3, WEB4):
            with as_session(env):
                r = k.address(url=self.url, token=TOKEN)
            self.assertTrue(r["ok"], r)
        o = self.orch()
        self.assertEqual(o["addr_agy_owners-laptop"]["session_id"], "agy-conv-1")
        self.assertEqual(o["addr_web"]["session_id"], "session_web4")
        self.assertEqual(o["session_id"], "agy-conv-1")
        self.assertIn("addr_web", k.address_text(r))

    def test_I1_your_start_says_a_takeover_is_of_its_own_runtime(self):
        o = two()
        with as_session(WEB4):
            k = self.seed(o)
            self.assertIn("takeover", k.situation({"_orchestrator": o}, {"welcome-web-1": {}}, session="session_web4"))
            self.assertIn("same", k.situation({"_orchestrator": o}, {"welcome-web-1": {}}, session="session_web3"))
        only_agy = {"title": "Ask", "session_id": "agy-conv-1",
                    "addr_agy_owners-laptop": {"session_id": "agy-conv-1", "platform": "agy"}}
        with as_session(WEB4):
            self.assertEqual(k.situation({"_orchestrator": only_agy}, {}, session="session_web4"), ["first", "takeover"],
                             "a board run elsewhere: the web's first session here (its address joins, the agy one stays)")
            self.assertEqual(k.situation({"_orchestrator": o}, {}, session="agy-conv-1"), ["first", "same"],
                             "a session listed under any address is the same one, not a takeover")
        for rel in ("kit/claude/orchestrator.template.md", "kit/orchestrator.template.md", "kit/claude-cli/orchestrator.template.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("kit.py address", text, rel)
            self.assertNotIn('{"session_id":"', text, rel)
            self.assertNotIn("`update` it with `{session_id: <your id>}`", text, rel)

    def test_stress_I1_no_id_writes_nothing(self):
        k = self.seed({"title": "Ask", "session_id": "agy-conv-1"})
        with as_session({"KIT_PLATFORM": "web"}):
            r = k.address(url=self.url, token=TOKEN)
        self.assertFalse(r["ok"])
        self.assertEqual(self.orch(), {"title": "Ask", "session_id": "agy-conv-1"})

    def test_I8_goal_the_live_orchestrator_doc_keeps_both_addresses(self):
        live = live_orchestrator_doc()
        web_sid = live["session_id"]
        k = self.seed(live)
        with as_session(AGY):
            self.assertTrue(k.address(url=self.url, token=TOKEN)["ok"])
        with as_session(WEB4):                                   # the next web orchestrator takes over
            self.assertTrue(k.address(url=self.url, token=TOKEN)["ok"])
        o = self.orch()
        self.assertEqual(o["addr_agy_owners-laptop"]["session_id"], "agy-conv-1")
        self.assertEqual(o["addr_web"]["session_id"], "session_web4")
        self.assertNotIn(web_sid, [a["session_id"] for a in G.orchestrator_addresses(o)] if web_sid.startswith("session_") else [])
        posts = {"_orchestrator": o, "cl99": {"part": "CL99", "orchestrator": "agy-conv-1", "session_id": "part-99"}}
        self.assertEqual(sorted(route(posts, {"post_id": "_orchestrator", "text": "hi"})["target_session_ids"]),
                         ["agy-conv-1", "session_web4"])
        self.assertEqual(route(posts, {"post_id": "cl99", "like": True, "text": "\U0001f44d Like: he approves this"})
                         ["target_session_ids"], ["agy-conv-1"])

    def test_stress_I8_the_live_doc_s_claim_mark_never_narrows_and_a_stale_agy_write_keeps_web(self):
        live = live_orchestrator_doc()
        # agy computes its address from the live doc as it was; the web successor lands first
        agy = G.address_fields(live, "agy-conv-1", "agy", "owners-laptop", "", "t1")
        k = self.seed(live)
        with as_session(WEB4):
            self.assertTrue(k.address(url=self.url, token=TOKEN)["ok"])
        landed = merge(self.orch(), agy)
        ids = sorted(a["session_id"] for a in G.orchestrator_addresses(landed))
        self.assertIn("agy-conv-1", ids)
        self.assertIn("session_web4", ids)
        posts = {"_orchestrator": landed}
        r = route(posts, {"post_id": "_orchestrator", "like": True, "text": "\U0001f44d Like: he approves this"})
        self.assertNotEqual(r["target_session_ids"], [live.get("orchestrator")], "a claim's mark on Ask never narrows it")
        self.assertIn("agy-conv-1", r["target_session_ids"])


class Roles(unittest.TestCase):
    def board(self, orch):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        (d / ".kit" / "board_data").mkdir(parents=True)
        con = sqlite3.connect(str(d / ".kit" / "board_data" / "board.db"))
        con.execute("create table docs (collection text, doc_id text, data text)")
        con.execute("insert into docs values ('posts', '_orchestrator', ?)", (json.dumps(orch),))
        con.commit()
        con.close()
        return d

    def test_I7_an_orchestrator_out_of_session_id_is_still_the_orchestrator(self):
        u = _load("cl66_usage", ROOT / "scripts" / "usage.py")
        root = self.board(two())
        self.assertEqual(u.orchestrator_sessions(str(root)), {"agy-conv-1", "session_web3"})
        row = {"session_id": "session_web3"}
        u.role_of(row, str(root))
        self.assertTrue(row.get("is_orchestrator"))

    def test_stress_I7_a_released_one_is_not_and_the_hook_sees_the_new_address(self):
        u = _load("cl66_usage2", ROOT / "scripts" / "usage.py")
        o = two()
        o = merge(o, G.address_fields(o, "session_web3", "web", "web", "", "t9", release=True))
        root = self.board(o)
        self.assertEqual(u.orchestrator_sessions(str(root)), {"agy-conv-1"})
        sys.path.insert(0, str(ROOT / "kit" / "hooks"))
        try:
            pc = _load("cl66_pre_compact", ROOT / "kit" / "hooks" / "kit_pre_compact.py")
        finally:
            sys.path.pop(0)
        named = pc._named_orchestrator(str(root), os.path.getmtime(root / ".kit" / "board_data" / "board.db"))
        self.assertEqual(named, "agy-conv-1")
        root2 = self.board(two())
        named2 = pc._named_orchestrator(str(root2), os.path.getmtime(root2 / ".kit" / "board_data" / "board.db"))
        self.assertIn("session_web3", named2.split())


if __name__ == "__main__":
    unittest.main()
