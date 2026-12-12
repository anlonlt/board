"""P3.2d: LS1 and CL66, never merged (audit 2, #10, #11), ported from origin/ls1 and origin/cl66 onto today's modules.

LS1: a session taking the board over opens its `resume --role orchestrator` with the latest hand-over comment in full
and the claim (`kit.py claim _orchestrator`), before anything else; the board's holder is the newer of `session_id` and
a claim's `orchestrator` (`sessions.board_orchestrator`), which `step_owner` and `situation` read. (LS1's I3, the
first own resume whole after web_takeover ran one, holds since P3.2c: `resume` writes no snapshot.)

CL66 (the owner, 2026-11-27: "Why are you taking over antigravity orchestrator messages?"): each orchestrator keeps its
own address on `_orchestrator` (`addr_<runtime>[_<device>]`, post_gate.address_fields, `kit.py address`); the clerk
sends words meant for "the orchestrator" to the post's owner, else to every live address (`target_session_ids`);
usage.py and the hooks' role read count every listed address.

Run via: python3 -m unittest tests.test_p32d_ls1_cl66 -v
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit"))
from kitcore import guide as guide_mod, sessions  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = _load("p32d_post_gate", ROOT / "kit" / "board" / "post_gate.py")
CLI = _load("p32d_board_cli", ROOT / "kit" / "board" / "board_cli.py")

OLD, NEW = "session_01OLDorch4xxxxxxxxxxxx", "session_01NEWorch5xxxxxxxxxxxx"
HANDOVER = ("Hand-over: context reset at 380k; the next orchestrator takes over in a moment.\n"
            "Open with the owner: (1) CL81 and LW1 work on main.\n\n(2) CN1: do not relaunch.")
POSTS = {
    "_orchestrator": {"title": "Ask the orchestrator", "column": "info", "session_id": OLD, "device": "web",
                      "created_at": "2026-11-20T02:50:36Z", "handed_over_at": "2026-12-04T06:25:00Z"},
    "ls9-step": {"part": "LS9", "train": "lean-start", "title": "a step", "column": "info", "status": "in progress",
                 "session_id": "session_part", "created_at": "2026-12-04T08:00:00Z"},
}
COMMENTS = {
    "orch3-handover-older": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": "2026-12-02T03:25:00Z",
                             "text": "Hand-over: an older one, superseded."},
    "orch3-handover-0905": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": "2026-12-04T09:01:51Z",
                            "text": HANDOVER},
    "orch3-status": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": "2026-12-04T09:02:00Z",
                     "text": "Status: two parts running."},
}


def clone(d):
    return json.loads(json.dumps(d))


def merge(doc, fields):
    out = dict(doc)
    out.update(fields)
    return out


def two():
    """`_orchestrator` with both orchestrators' addresses: agy wrote first, then web orchestrator 3."""
    o = {"title": "Ask", "session_id": "agy-conv-1"}
    o = merge(o, G.address_fields(o, "agy-conv-1", "agy", "owners-laptop", "board-orchestrator", "2026-11-27T02:31:00Z"))
    o = merge(o, G.address_fields(o, "session_web3", "web", "web", "session_web3", "2026-11-27T03:26:00Z"))
    return o


class Store:
    """The local board's merge (`_checkout._local_update`) over an in-memory store."""

    def __init__(self, posts):
        self.posts = clone(posts)

    def __call__(self, url, token, coll, did, fields):
        if did not in self.posts:
            return None
        d = self.posts[did]
        fields = fields(dict(d)) if callable(fields) else fields
        for k, v in fields.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
        return dict(d)


def as_me(sid, device="web"):
    me = {"orchestrator": sid, "orchestrator_name": sid, "orchestrator_device": device}
    return mock.patch.object(sessions, "orchestrator_here", return_value=me)


def board_patches(store, artifact=False):
    return [mock.patch.object(sessions._checkout, "_local_update", side_effect=store),
            mock.patch.object(sessions._config_sync, "_resolve_board_token", return_value="t"),
            mock.patch.object(sessions._board_git, "local_board_url", return_value="http://127.0.0.1:9"),
            mock.patch.object(sessions._board_git, "artifact_here", return_value=artifact)]


class LS1Takeover(unittest.TestCase):
    def test_I1_a_takeover_opens_with_the_handover_in_full_then_the_claim(self):
        lines = sessions.takeover_lines(clone(POSTS), clone(COMMENTS), NEW)
        out = "\n".join(lines)
        self.assertTrue(lines[0].startswith("## First: you take over from `%s`" % OLD), lines[:3])
        self.assertIn("comment `orch3-handover-0905`", out)
        for ln in HANDOVER.splitlines():
            self.assertIn(("> " + ln) if ln.strip() else ">", lines)
        self.assertNotIn("an older one, superseded", out)
        self.assertNotIn("Status: two parts running", out)
        claim = out.index("python3 -I .kit/kit.py claim _orchestrator")
        self.assertLess(out.index("Open with the owner"), claim)
        self.assertIn("ArtifactData", out[claim:claim + 400])

    def test_stress_I1_a_newer_claim_holds_the_board_an_older_one_does_not(self):
        p = clone(POSTS)
        p["_orchestrator"].update(orchestrator="session_orch4", claimed_at="2026-12-04T09:03:35Z")
        self.assertEqual(sessions.board_orchestrator(p["_orchestrator"]), "session_orch4")
        self.assertTrue(sessions.takeover_lines(p, COMMENTS, NEW)[0].startswith("## First: you take over from `session_orch4`"))
        self.assertEqual(sessions.takeover_lines(p, COMMENTS, "session_orch4"), [])
        p["_orchestrator"].update(claimed_at="2026-12-01T00:00:00Z")
        self.assertEqual(sessions.board_orchestrator(p["_orchestrator"]), OLD)
        self.assertEqual(sessions.takeover_lines({"_orchestrator": {}}, COMMENTS, NEW), [])
        self.assertEqual(sessions.takeover_lines({}, COMMENTS, NEW), [])

    def test_I4_the_holder_gets_no_block_and_its_resume_carries_it_first(self):
        self.assertEqual(sessions.takeover_lines(clone(POSTS), COMMENTS, OLD), [])
        src = (ROOT / "kit" / "kitcore" / "resume_cmd.py").read_text(encoding="utf-8")
        i_take, i_stale = src.find("takeover_lines("), src.find("stale_handover_lines(posts, comments)")
        self.assertGreater(i_take, 0, "resume_role prints the takeover block")
        self.assertLess(i_take, i_stale, "before every other First block")

    def test_I6_no_handover_comment_says_so_and_the_owners_words_are_never_taken_for_it(self):
        c = {k: v for k, v in clone(COMMENTS).items() if "handover" not in k}
        text = "\n".join(sessions.takeover_lines(clone(POSTS), c, NEW))
        self.assertIn("No hand-over comment under `_orchestrator`", text)
        self.assertIn("kit.py claim _orchestrator", text)
        c = {"his": {"post_id": "_orchestrator", "from": "owner", "created_at": "2026-12-04T10:00:00Z",
                     "text": "Hand-over now please."},
             "elsewhere": {"post_id": "ls9-step", "from": "orchestrator", "created_at": "2026-12-04T10:01:00Z",
                           "text": "Hand-over: on the wrong post."},
             "clerk": {"post_id": "_orchestrator", "from": "clerk", "created_at": "2026-12-04T10:02:00Z",
                       "text": "Hand-over noted."},
             "bold": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": "2026-12-03T10:00:00Z",
                      "text": "**Hand-over** (orchestrator 2): the real one."}}
        self.assertEqual(sessions.latest_handover(c)[0], "bold")
        self.assertIsNone(sessions.latest_handover({k: v for k, v in c.items() if k != "bold"}))

    def test_I2_claim_orchestrator_makes_the_board_this_sessions(self):
        store = Store(POSTS)
        ps = board_patches(store)
        with as_me(NEW), ps[0], ps[1], ps[2], ps[3]:
            r = sessions.claim("_orchestrator")
        self.assertTrue(r["ok"], r)
        o = store.posts["_orchestrator"]
        self.assertEqual((o["session_id"], o["device"]), (NEW, "web"))
        self.assertEqual(sessions.board_orchestrator(o), NEW)
        self.assertEqual(sessions.takeover_lines(store.posts, COMMENTS, NEW), [])
        self.assertEqual(sessions.step_owner(store.posts["ls9-step"], store.posts)["address"], NEW)
        self.assertIn("the board is yours", sessions.owner_text("claim", r))

    def test_stress_I2_step_owner_and_situation_follow_a_newer_claim(self):
        p = clone(POSTS)
        p["_orchestrator"].update(orchestrator="session_orch4", orchestrator_device="web", claimed_at="2026-12-04T09:03:35Z")
        self.assertEqual(sessions.step_owner(p["ls9-step"], p)["address"], "session_orch4")
        self.assertIn("same", guide_mod.situation(p, {"welcome-claude-1": {}}, "session_orch4", platform="web"))
        self.assertIn("takeover", guide_mod.situation(p, {"welcome-claude-1": {}}, NEW, platform="web"))


class CL66Fields(unittest.TestCase):
    def test_I1_web_takeover_replaces_only_the_web_entry(self):
        o = two()
        before = dict(o["addr_agy_owners-laptop"])
        f = G.address_fields(o, "session_web4", "web", "web", "session_web4", "2026-11-27T03:50:00Z")
        self.assertEqual(set(f), {"addr_web"})
        o2 = merge(o, f)
        self.assertEqual(o2["addr_agy_owners-laptop"], before)
        self.assertEqual(o2["session_id"], "agy-conv-1")
        self.assertEqual(G.orchestrator_targets("_orchestrator", o2, o2), ["agy-conv-1", "session_web4"])

    def test_stress_I1_a_takeover_written_from_a_stale_read_keeps_the_newer_agy_entry(self):
        stale = {"title": "Ask", "session_id": "session_web3",
                 "addr_web": {"session_id": "session_web3", "platform": "web", "device": "web"}}
        f = G.address_fields(stale, "session_web4", "web", "web", "session_web4", "t5")
        now = merge(stale, G.address_fields(stale, "agy-conv-1", "agy", "owners-laptop", "", "t4"))
        landed = merge(now, f)
        self.assertEqual(sorted(a["session_id"] for a in G.orchestrator_addresses(landed)), ["agy-conv-1", "session_web4"])

    def test_I2_a_board_from_before_keeps_the_other_runtimes_id_as_its_own_entry(self):
        o = {"title": "Ask", "session_id": "agy-conv-1", "updated_at": "t1"}
        o2 = merge(o, G.address_fields(o, "session_web3", "web", "web", "", "t2"))
        self.assertEqual(o2["session_id"], "agy-conv-1")
        self.assertEqual(o2["addr_legacy"]["session_id"], "agy-conv-1")
        o = {"title": "Ask", "session_id": "session_web2"}
        self.assertEqual(G.orchestrator_targets("_orchestrator", o, o), ["session_web2"])
        o2 = merge(o, G.address_fields(o, "session_web3", "web", "web", "", "t2"))
        self.assertEqual((o2["session_id"], G.orchestrator_targets("_orchestrator", o2, o2)), ("session_web3", ["session_web3"]))

    def test_I5_two_computers_and_a_successor_on_one(self):
        o = {"title": "Ask"}
        for sid, dev, at in (("cli-a-orch", "desk-a", "t1"), ("cli-b-orch", "desk-b", "t2")):
            o = merge(o, G.address_fields(o, sid, "cli", dev, "", at))
        self.assertEqual(o["session_id"], "cli-a-orch")
        o = merge(o, G.address_fields(o, "cli-a-orch-2", "cli", "desk-a", "", "t3"))
        self.assertEqual(sorted(a["session_id"] for a in G.orchestrator_addresses(o)), ["cli-a-orch-2", "cli-b-orch"])
        self.assertEqual(o["session_id"], "cli-a-orch-2")

    def test_I6_a_released_address_is_no_longer_sent_to(self):
        o = merge(two(), G.address_fields(two(), "agy-conv-1", "agy", "owners-laptop", "", "t9", release=True))
        self.assertEqual(G.orchestrator_targets("_orchestrator", o, o), ["session_web3"])
        self.assertEqual(o["session_id"], "session_web3")


class FakeBoard:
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
            return {"docs": [{"id": i, "version": 1, "data": c} for i, c in self.comments.items()
                             if all(c.get(f) == v for f, _, v in where)]}
        if path.startswith("/_api/db/posts/"):
            p = self.posts.get(urllib.parse.unquote(path[len("/_api/db/posts/"):]))
            return {"exists": p is not None, "data": p or {}}
        raise AssertionError(path)


def route(posts, comment):
    return CLI._route_thread(FakeBoard(posts, {"c1": dict(comment, thread_id="t1")}), "t1")


class CL66Router(unittest.TestCase):
    def test_I3_words_under_orchestrator_go_to_both(self):
        r = route({"_orchestrator": two()}, {"post_id": "_orchestrator", "text": "who runs what?", "from": "owner"})
        self.assertEqual(r["target_role"], "orchestrator")
        self.assertEqual(sorted(r["target_session_ids"]), ["agy-conv-1", "session_web3"])

    def test_I4_a_like_on_an_agy_owned_post_goes_to_agy_only_and_words_for_the_part_stay_its(self):
        posts = {"_orchestrator": merge(two(), {"split": {"agy-conv-1": ["CL98"]}}),
                 "cl99": {"part": "CL99", "orchestrator": "agy-conv-1", "session_id": "part-99"},
                 "cl98": {"part": "CL98", "session_id": "part-98"}}
        r = route(posts, {"post_id": "cl99", "like": True, "text": "\U0001f44d Like: he approves this"})
        self.assertEqual((r["target_session_id"], r["target_session_ids"]), ("agy-conv-1", ["agy-conv-1"]))
        r = route(posts, {"post_id": "cl98", "like": True, "text": "\U0001f44d Like: he approves this"})
        self.assertEqual(r["target_session_ids"], ["agy-conv-1"])
        r = route(posts, {"post_id": "cl99", "text": "fix the title"})
        self.assertEqual((r["target_role"], r["target_session_ids"]), ("part", ["part-99"]))


class CL66Command(unittest.TestCase):
    def address(self, store, sid, platform, device):
        ps = board_patches(store)
        with as_me(sid, device), ps[0], ps[1], ps[2], ps[3]:
            return sessions.address(platform=platform)

    def test_I1_kit_py_address_web_takeover_leaves_the_agy_entry(self):
        store = Store({"_orchestrator": {"title": "Ask", "session_id": "agy-conv-1"}})
        r = self.address(store, "agy-conv-1", "agy", "owners-laptop")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["key"], "addr_agy_owners-laptop")
        for sid in ("session_web3", "session_web4"):
            r = self.address(store, sid, "web", "web")
        o = store.posts["_orchestrator"]
        self.assertEqual(o["addr_agy_owners-laptop"]["session_id"], "agy-conv-1")
        self.assertEqual(o["addr_web"]["session_id"], "session_web4")
        self.assertEqual(o["session_id"], "agy-conv-1")
        self.assertIn("addr_web", sessions.address_text(r))

    def test_stress_I1_no_id_writes_nothing_and_the_command_is_wired(self):
        store = Store({"_orchestrator": {"title": "Ask", "session_id": "agy-conv-1"}})
        with mock.patch.object(sessions, "orchestrator_here", return_value={}):
            self.assertFalse(sessions.address(platform="web")["ok"])
        self.assertEqual(store.posts["_orchestrator"], {"title": "Ask", "session_id": "agy-conv-1"})
        import subprocess
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "address", "--help"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--release", r.stdout)

    def test_I1_situation_and_the_guides(self):
        o = two()
        self.assertIn("same", guide_mod.situation({"_orchestrator": o}, {}, session="agy-conv-1", platform="web"))
        self.assertIn("same", guide_mod.situation({"_orchestrator": o}, {}, session="session_web3", platform="web"))
        self.assertIn("takeover", guide_mod.situation({"_orchestrator": o}, {}, session="session_web4", platform="web"))
        text = (ROOT / "kit" / "templates" / "orchestrator.md").read_text(encoding="utf-8")
        self.assertIn("kit.py address", text)
        self.assertNotIn("`update` it with `{session_id: <your id>}`", text)
        self.assertIn("target_session_ids", (ROOT / "kit" / "templates" / "clerk.md").read_text(encoding="utf-8"))


class CL66Roles(unittest.TestCase):
    def board(self, orch):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / ".kit" / "board_data").mkdir(parents=True)
        con = sqlite3.connect(str(d / ".kit" / "board_data" / "board.db"))
        con.execute("create table docs (collection text, doc_id text, data text)")
        con.execute("insert into docs values ('posts', '_orchestrator', ?)", (json.dumps(orch),))
        con.commit()
        con.close()
        return d

    def test_I7_an_orchestrator_out_of_session_id_is_still_the_orchestrator(self):
        u = _load("p32d_usage", ROOT / "scripts" / "usage.py")
        root = self.board(two())
        self.assertEqual(u.orchestrator_sessions(str(root)), {"agy-conv-1", "session_web3"})
        row = {"session_id": "session_web3"}
        u.role_of(row, str(root))
        self.assertTrue(row.get("is_orchestrator"))

    def test_stress_I7_a_released_one_is_not_and_the_hook_sees_the_new_address(self):
        u = _load("p32d_usage2", ROOT / "scripts" / "usage.py")
        o = merge(two(), G.address_fields(two(), "session_web3", "web", "web", "", "t9", release=True))
        root = self.board(o)
        self.assertEqual(u.orchestrator_sessions(str(root)), {"agy-conv-1"})
        sys.path.insert(0, str(ROOT / "kit" / "hooks"))
        try:
            hs = _load("p32d_hook_sessions", ROOT / "kit" / "hooks" / "sessions.py")
        finally:
            sys.path.pop(0)
        db = root / ".kit" / "board_data" / "board.db"
        self.assertEqual(hs._named_orchestrator(str(root), os.path.getmtime(db)), "agy-conv-1")
        root2 = self.board(two())
        db2 = root2 / ".kit" / "board_data" / "board.db"
        self.assertIn("session_web3", hs._named_orchestrator(str(root2), os.path.getmtime(db2)).split())


def _z(minutes_ago):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class LiveHandover(unittest.TestCase):
    """Orchestrator 12 (2026-12-11) posted its hand-over and kept landing for 20 minutes; resume told 13 "you take
    over" and 13 landed the same branches. Resume and claim now see the outgoing one still at work."""

    def board(self, later=True):
        posts = clone(POSTS)
        posts["_orchestrator"].update(started_at=_z(300), handed_over_at=_z(300))
        comments = {"orch12-handover-2215": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": _z(25),
                                             "text": "Hand-over: context reset at 381k; the next orchestrator takes over in a moment."}}
        if later:                                     # the same session writes the board after its hand-over
            comments["orch12-landed"] = {"post_id": "d9-unblockers-first", "from": "orchestrator", "session_id": OLD,
                                         "created_at": _z(3), "text": "Landed d9-unblockers-first."}
        return posts, comments

    def patches(self, claims=(), leader=None):
        return [mock.patch.object(sessions._land_claims, "claims", return_value=list(claims)),
                mock.patch.object(sessions._board_git, "read_leader", return_value=leader or {})]

    def run_with(self, fn, claims=(), leader=None):
        ps = self.patches(claims, leader)
        with ps[0], ps[1]:
            return fn()

    def test_I1_a_later_write_by_the_same_session_says_still_working_and_claim_refuses(self):
        posts, comments = self.board()
        w = self.run_with(lambda: sessions.still_working(posts, comments, NEW))
        self.assertEqual(w["holder"], OLD)
        lines = sessions.takeover_lines(posts, comments, NEW, working=w)
        out = "\n".join(lines)
        self.assertTrue(lines[0].startswith("## First: the outgoing orchestrator `%s` is STILL WORKING" % OLD), lines[:2])
        self.assertIn("comment `orch12-landed`", out)
        self.assertIn("Meanwhile you MAY", out)
        self.assertLess(out.index("STILL WORKING"), out.index("you take over from"))
        store = Store(posts)
        ps = board_patches(store)
        with as_me(NEW), ps[0], ps[1], ps[2], ps[3], \
                mock.patch.object(sessions, "board_docs_at", return_value=(posts, comments)):
            r = self.run_with(lambda: sessions.claim("_orchestrator"))
            self.assertFalse(r["ok"], r)
            self.assertIn("still working", r["error"])
            self.assertEqual(store.posts["_orchestrator"]["session_id"], OLD, "nothing written")
            no = self.run_with(lambda: sessions.still_working_refusal("land", posts, comments, NEW))
            self.assertIn("land: NOT DONE", no)
            r = self.run_with(lambda: sessions.claim("_orchestrator", said="take the board now"))   # D17
            self.assertTrue(r["ok"], r)
        self.assertIsNone(self.run_with(lambda: sessions.still_working(posts, comments, OLD)), "never for itself")

    def test_stress_I1_an_open_land_claim_or_its_heartbeat_is_still_working_a_land_commit_is_not(self):
        posts, comments = self.board(later=False)
        claim = {"who": "cse_" + OLD.split("_", 1)[1], "at": _z(40), "key": "fix-b4-library", "ref": "refs/kit/land/fix-b4-library",
                 "ends": _z(-30)}
        w = self.run_with(lambda: sessions.still_working(posts, comments, NEW), claims=[claim])
        self.assertIn("is landing `fix-b4-library`", w["acts"][0][1])
        w = self.run_with(lambda: sessions.still_working(posts, comments, NEW), leader={"session_id": OLD, "heartbeat": _z(5)})
        self.assertIn("renewed its leader lease", w["acts"][0][1])
        old = self.run_with(lambda: sessions.still_working(posts, comments, NEW), leader={"session_id": OLD, "heartbeat": _z(24)})
        self.assertIsNone(old, "a last act past STILL_WORKING_MIN: it has stopped")
        self.assertNotIn("lands", sessions.outgoing_acts.__code__.co_varnames,
                         "a trunk `Land` commit names no session: the successor's own lands are never the outgoing one's")
        other = dict(claim, who="session_someone_else")
        self.assertIsNone(self.run_with(lambda: sessions.still_working(posts, comments, NEW), claims=[other]))

    def test_I2_no_later_write_is_the_takeover_as_before(self):
        posts, comments = self.board(later=False)
        self.assertIsNone(self.run_with(lambda: sessions.still_working(posts, comments, NEW)))
        lines = sessions.takeover_lines(posts, comments, NEW, working=None)
        self.assertTrue(lines[0].startswith("## First: you take over from `%s`" % OLD), lines[:2])
        self.assertNotIn("STILL WORKING", "\n".join(lines))
        store = Store(posts)
        ps = board_patches(store)
        with as_me(NEW), ps[0], ps[1], ps[2], ps[3], \
                mock.patch.object(sessions, "board_docs_at", return_value=(posts, comments)):
            r = self.run_with(lambda: sessions.claim("_orchestrator"))
        self.assertTrue(r["ok"], r)
        self.assertEqual(store.posts["_orchestrator"]["session_id"], NEW)

    def test_stress_I2_a_hand_over_older_than_the_holders_claim_was_its_predecessors(self):
        posts, comments = self.board()
        posts["_orchestrator"].update(orchestrator=NEW, claimed_at=_z(10))     # 13 claimed after 12's hand-over
        self.assertIsNone(sessions.handed_over(posts, comments))
        posts, comments = self.board()                # 2026-12-11: 12's hand-over came after 13's claim, signed by 12
        posts["_orchestrator"].update(session_id=NEW, started_at=_z(60))
        comments["orch12-handover-2215"]["session_id"] = OLD
        comments["orch13-own"] = {"post_id": "_orchestrator", "session_id": NEW, "created_at": _z(1), "text": "13 at work."}
        self.assertIsNone(sessions.handed_over(posts, comments), "the holder (13) never handed over")
        posts, comments = self.board(later=False)
        posts["_orchestrator"][sessions.HANDOVER_KEY] = {"from": OLD, "at": _z(30)}   # CL93: handover.py's record
        self.assertIn("_orchestrator.handover_from", sessions.handed_over(posts, {})[1])
        for cmd in ("land", "claim _orchestrator"):
            self.assertEqual(sessions.still_working_refusal(cmd, posts, comments, NEW, said="his words"), "")
        self.assertEqual(sessions.still_working_refusal("land", {}, {}, NEW), "", "a board with no hand-over: never refused")
        with mock.patch.object(sessions._land_claims, "claims", side_effect=AssertionError("git read with no hand-over")):
            self.assertIsNone(sessions.still_working({"_orchestrator": {"session_id": "o"}}, {}, NEW))


if __name__ == "__main__":
    unittest.main()
