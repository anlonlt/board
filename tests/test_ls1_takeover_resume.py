"""LS1: resume --role orchestrator opens with the hand-over and the claim (scripts/kit.py: takeover_lines,
latest_handover, board_orchestrator, claim, resume_delta; kit/web_takeover.py: cmd_start's resume).

A new orchestrator's first resume carries what it needs to take over, so its launch prompt is only the one command:
1. a session whose `_orchestrator` names another session gets, first, the latest hand-over comment in full and the
   claim line (`kit.py claim _orchestrator`, which writes `session_id` and prints the Artifact write);
2. the first resume a session runs itself is whole, even after web_takeover.py ran one.
Each test is named for an intent case of the step's post.

python3 -m unittest tests.test_ls1_takeover_resume -v
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
from test_handoff import ROOT, kit  # noqa: E402

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("kit_ls1_takeover", str(ROOT / "kit" / "web_takeover.py"))
web_takeover = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(web_takeover)

T0 = datetime(2026, 12, 4, 9, 3, tzinfo=timezone.utc)
T1 = datetime(2026, 12, 4, 9, 20, tzinfo=timezone.utc)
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


def make_db(path, posts, comments):
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, data TEXT, PRIMARY KEY (collection, doc_id))")
    for coll, docs in (("posts", posts), ("comments", comments)):
        for k, v in docs.items():
            con.execute("INSERT INTO docs VALUES (?, ?, ?)", (coll, k, json.dumps(v)))
    con.commit()
    con.close()


def orchestrator_resume(posts, comments, session, leader=None):
    """resume_role's orchestrator text on a fixture board: the parts that read git, the ledger or a server are stubbed;
    what LS1 adds and where it sits is real."""
    real_rule = kit._rule
    stubs = {"_load_board_docs": mock.Mock(return_value=(clone(posts), clone(comments))),
             "_attached_boards": mock.Mock(return_value=([], [])),
             "_rule": mock.Mock(side_effect=lambda k, *a: "subordinate" if k == "leader_role" and leader else
                                ("none" if k == "leader_role" else real_rule(k, *a))),
             "read_leader": mock.Mock(return_value=leader or {}),
             "local_parts_running": mock.Mock(return_value=[]),
             "redo_week_lines": mock.Mock(return_value=["## First: redo this week (1 redo(s))", "- x", ""]),
             "unacted_reviews": mock.Mock(return_value=[]),
             "alarm_lines": mock.Mock(return_value=([], [])),
             "resume": mock.Mock(return_value="# Resume\n- the trains\n"),
             "web_env_state": mock.Mock(return_value=(None, "")),
             "land_lines": mock.Mock(return_value=[]), "git_copy_lines": mock.Mock(return_value=[]),
             "trains_autoclose": mock.Mock(return_value=[]), "split_lines": mock.Mock(return_value=[]),
             "train_lines": mock.Mock(return_value=[]), "jit_lines": mock.Mock(return_value=[]),
             "start_lines": mock.Mock(return_value=[]), "inherit_lines": mock.Mock(return_value=[]),
             "unreached_lines": mock.Mock(return_value=[]), "promised_lines": mock.Mock(return_value=[]),
             "audit_lines": mock.Mock(return_value=[]), "memory_line": mock.Mock(return_value=""),
             "_led_call": mock.Mock(return_value=[]), "_lesson_lines": mock.Mock(return_value=[]),
             "lessons_for": mock.Mock(return_value=[]), "_principle_lines": mock.Mock(return_value=[]),
             "_refused_lines": mock.Mock(return_value=[]), "memory_check_text": mock.Mock(return_value=[]),
             "first_resume_lines": mock.Mock(return_value=[]), "trunk_messages": mock.Mock(return_value=[])}
    with mock.patch.multiple(kit, **stubs):
        return kit.resume_role(None, "orchestrator", db_path="/nonexistent/ls1.db", session=session)


class Takeover(unittest.TestCase):
    def test_I1_a_takeover_resume_opens_with_the_handover_in_full_then_the_claim(self):
        out = orchestrator_resume(POSTS, COMMENTS, NEW)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("## First: you take over from `%s`" % OLD), lines[:3])
        self.assertIn("comment `orch3-handover-0905`", out)
        for ln in HANDOVER.splitlines():                       # in full, every line, the blank one kept
            self.assertIn(("> " + ln) if ln.strip() else ">", lines)
        self.assertNotIn("an older one, superseded", out)        # the latest only
        self.assertNotIn("Status: two parts running", out)       # a status note is not a hand-over
        claim = out.index("python3 -I .kit/kit.py claim _orchestrator")
        self.assertLess(out.index("Open with the owner"), claim)
        self.assertLess(claim, out.index("redo this week"))      # before every other "First" block
        self.assertLess(claim, out.index("# Resume"))
        self.assertIn("ArtifactData", out[claim:claim + 400])    # the Artifact write it needs is named

    def test_stress_I1_a_claim_older_than_the_handover_is_no_holder_and_a_newer_one_is(self):
        p = clone(POSTS)
        # orchestrator 4's claim of 09:03 wrote only `orchestrator`: the board is ITS, and a session 5 takes over from it
        p["_orchestrator"].update(orchestrator="session_orch4", claimed_at="2026-12-04T09:03:35Z")
        out = orchestrator_resume(p, COMMENTS, NEW)
        self.assertTrue(out.startswith("## First: you take over from `session_orch4`"), out[:200])
        self.assertEqual(orchestrator_resume(p, COMMENTS, "session_orch4").find("you take over"), -1)
        # a claim from before the last hand-over does not hold the board: session_id does
        p["_orchestrator"].update(claimed_at="2026-12-01T00:00:00Z")
        self.assertTrue(orchestrator_resume(p, COMMENTS, NEW).startswith("## First: you take over from `%s`" % OLD))
        # an empty board post, or none at all: no block and no crash
        self.assertEqual(kit.takeover_lines({"_orchestrator": {}}, COMMENTS, NEW), [])
        self.assertEqual(kit.takeover_lines({}, COMMENTS, NEW), [])

    def test_I4_the_session_the_board_names_gets_no_takeover_block(self):
        out = orchestrator_resume(POSTS, COMMENTS, OLD)
        self.assertNotIn("you take over", out)
        self.assertNotIn("claim _orchestrator", out)
        self.assertTrue(out.startswith("## First: redo this week"), out[:120])

    def test_stress_I4_a_subordinate_under_an_active_local_leader_gets_no_claim(self):
        out = orchestrator_resume(POSTS, COMMENTS, NEW, leader={"active": True, "platform": "cli", "device": "mac",
                                                                "age_min": 2})
        self.assertIn("Subordinate mode", out)
        self.assertNotIn("claim _orchestrator", out)
        self.assertNotIn("you take over", out)
        # the same board and session with no local leader: the claim is there, so it is the lease that leaves it out
        self.assertIn("claim _orchestrator", orchestrator_resume(POSTS, COMMENTS, NEW))

    def test_I6_no_handover_comment_says_so_and_still_claims(self):
        c = {k: v for k, v in clone(COMMENTS).items() if "handover" not in k}
        lines = kit.takeover_lines(clone(POSTS), c, NEW)
        text = "\n".join(lines)
        self.assertIn("No hand-over comment under `_orchestrator`", text)
        self.assertIn("kit.py claim _orchestrator", text)

    def test_stress_I6_the_owners_words_or_a_handover_elsewhere_are_never_taken_for_it(self):
        c = {"his": {"post_id": "_orchestrator", "from": "owner", "created_at": "2026-12-04T10:00:00Z",
                     "text": "Hand-over now please, and say what is open."},
             "elsewhere": {"post_id": "ls9-step", "from": "orchestrator", "created_at": "2026-12-04T10:01:00Z",
                           "text": "Hand-over: on the wrong post."},
             "clerk": {"post_id": "_orchestrator", "from": "clerk", "created_at": "2026-12-04T10:02:00Z",
                       "text": "Hand-over noted."},
             "bold": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": "2026-12-03T10:00:00Z",
                      "text": "**Hand-over** (orchestrator 2): the real one."}}
        got = kit.latest_handover(c)
        self.assertEqual(got[0], "bold")
        text = "\n".join(kit.takeover_lines(clone(POSTS), c, NEW))
        self.assertIn("the real one", text)
        self.assertNotIn("now please", text)
        self.assertIsNone(kit.latest_handover({k: v for k, v in c.items() if k != "bold"}))


class Claim(unittest.TestCase):
    def board(self, posts):
        store = clone(posts)

        def update(url, token, coll, did, fields):
            if did not in store:
                return None
            d = store[did]
            for k, v in fields.items():
                if v is None:
                    d.pop(k, None)
                else:
                    d[k] = v
            return dict(d)
        return store, update

    def claim(self, posts, pid="_orchestrator", artifact=False):
        store, update = self.board(posts)
        me = {"orchestrator": NEW, "orchestrator_name": NEW, "orchestrator_device": "web"}
        with mock.patch.object(kit, "orchestrator_here", return_value=me), \
                mock.patch.object(kit, "_local_update", side_effect=update), \
                mock.patch.object(kit, "_resolve_board_token", return_value="t"), \
                mock.patch.object(kit, "local_board_url", return_value="http://127.0.0.1:9"), \
                mock.patch.object(kit, "artifact_here", return_value=artifact), \
                mock.patch.object(kit, "artifact_post", return_value=("- `ArtifactData` {\"action\": \"update\"}\n", 1)):
            return kit.claim(pid), store

    def test_I2_claim_orchestrator_writes_session_id_and_the_board_is_then_this_sessions(self):
        r, store = self.claim(POSTS)
        self.assertTrue(r["ok"], r)
        o = store["_orchestrator"]
        self.assertEqual(o["session_id"], NEW)
        self.assertEqual(o["orchestrator"], NEW)
        self.assertEqual(kit.board_orchestrator(o), NEW)
        # the next resume of this session has no takeover block; a part with no owner on its post reports here
        self.assertEqual(kit.takeover_lines(store, COMMENTS, NEW), [])
        self.assertEqual(kit.step_owner(store["ls9-step"], store)["address"], NEW)
        self.assertIn("situation", dir(kit))
        with mock.patch.object(kit, "_platform", return_value="web"):
            self.assertIn("same", kit.situation(store, COMMENTS, NEW, platform="web"))
        self.assertIn("the board is yours", kit.owner_text("claim", r))

    def test_stress_I2_the_web_claim_prints_its_artifact_write_and_a_step_claim_keeps_its_session(self):
        r, store = self.claim(POSTS, artifact=True)
        self.assertIn("ArtifactData", kit.owner_text("claim", r))
        self.assertEqual(store["_orchestrator"]["session_id"], NEW)       # the write it prints carries session_id
        self.assertEqual(r["data"]["session_id"], NEW)
        # claiming a step never moves that step's own session (the part's address)
        r, store = self.claim(POSTS, pid="ls9-step")
        self.assertTrue(r["ok"], r)
        self.assertEqual(store["ls9-step"]["session_id"], "session_part")
        self.assertEqual(store["ls9-step"]["orchestrator"], NEW)
        self.assertEqual(store["_orchestrator"]["session_id"], OLD)


class FirstResumeIsWhole(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.db = os.path.join(self.root, "board.db")
        os.makedirs(os.path.join(self.root, ".kit"))
        make_db(self.db, POSTS, COMMENTS)
        self.patches = [mock.patch.object(kit, "ROOT", self.root),
                        mock.patch.object(kit, "_attached_boards", return_value=([], []))]
        for p in self.patches:
            p.start()
        self.addCleanup(self.tmp.cleanup)
        for p in self.patches:
            self.addCleanup(p.stop)

    def delta(self, role="orchestrator", now=T1, env=None):
        with mock.patch.dict(os.environ, env or {}):
            os.environ.pop("KIT_RESUME_NO_SNAPSHOT", None) if not env else None
            return kit.resume_delta(None, role=role, session=NEW, db_path=self.db, cli="claude", now=now, alive=set())

    def takeover_run(self):
        """kit/web_takeover.py's cmd_start, everything stubbed but the resume it runs: that call goes to resume_delta
        with the environment web_takeover gives it."""
        seen = {}

        def sh(args, timeout=120, cwd=None, env=None):
            if args[-1] == "resume":
                seen["env"] = env
                with mock.patch.dict(os.environ, env or {}, clear=bool(env)):
                    kit.resume_delta(None, role=None, session=NEW, db_path=self.db, cli="claude", now=T0, alive=set())
                return 0, "# Resume"
            return 0, ""
        with mock.patch.multiple(web_takeover, sh=sh, git_identity=mock.Mock(), start_board=mock.Mock(return_value=""),
                                 ensure_mirror_worktree=mock.Mock(), owns_board=mock.Mock(return_value=(True, "")),
                                 artifact_board=mock.Mock(return_value=False),
                                 continuation=mock.Mock(return_value="")), \
                mock.patch("builtins.print"):
            web_takeover.cmd_start()
        return seen

    def test_I3_after_web_takeover_ran_resume_the_sessions_first_own_resume_is_whole(self):
        seen = self.takeover_run()
        self.assertEqual((seen.get("env") or {}).get("KIT_RESUME_NO_SNAPSHOT"), "1")
        self.assertIsNone(self.delta())                            # whole, not "nothing new since 09:03"
        out = self.delta()                                         # its second: a delta, as before
        self.assertTrue(out and out.startswith("Resume: nothing new since 09:20"), out)

    def test_stress_I3_a_roleless_resume_of_the_session_is_no_base_for_the_orchestrator_one(self):
        # even when the session (or a tool without the flag) ran `kit.py resume` itself, `--role orchestrator` is whole
        self.assertIsNone(self.delta(role=None, now=T0))
        self.assertIsNone(self.delta(role="orchestrator"))
        self.assertIsNotNone(self.delta(role="orchestrator"))
        # a run with the flag writes no snapshot at all
        sid_state = kit.resume_state_path(NEW, "orchestrator")
        os.remove(sid_state)
        with mock.patch.dict(os.environ, {"KIT_RESUME_NO_SNAPSHOT": "1"}):
            self.assertIsNone(kit.resume_delta(None, role="orchestrator", session=NEW, db_path=self.db, cli="claude",
                                               now=T0, alive=set()))
        self.assertFalse(os.path.exists(sid_state))


class RealBoard(unittest.TestCase):
    @staticmethod
    def real():
        db = ROOT / ".kit" / "board_data" / "board.db"
        if not db.is_file():
            raise unittest.SkipTest("no board copy in this clone (web_takeover.py makes one)")
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        try:
            posts = {d: json.loads(x) for d, x in con.execute("SELECT doc_id, data FROM docs WHERE collection='posts'")}
            comments = {d: json.loads(x) for d, x in con.execute("SELECT doc_id, data FROM docs WHERE collection='comments'")}
        finally:
            con.close()
        if "_orchestrator" not in posts:
            raise unittest.SkipTest("the board copy has no _orchestrator post")
        return posts, comments

    def test_stress_I7_on_the_real_board_its_holder_gets_no_block_and_a_claim_moves_every_unowned_report(self):
        posts, comments = self.real()
        holder = kit.board_orchestrator(posts["_orchestrator"])
        self.assertNotIn("you take over", orchestrator_resume(posts, comments, holder))
        # a claim on (a copy of) the real board: session_id and the claim agree, and each open step with no owner of its
        # own now reports to the claimer, never to the session the board named before
        store = Claim().board(posts)[0]
        r, store = Claim.claim(Claim(), store)
        self.assertTrue(r["ok"], r)
        self.assertEqual(store["_orchestrator"]["session_id"], NEW)
        unowned = [pid for pid, p in store.items() if isinstance(p, dict) and not pid.startswith("_")
                   and not p.get("orchestrator") and not p.get("removed")]
        self.assertTrue(unowned, "the real board has steps from before CL49")
        for pid in unowned:
            self.assertEqual(kit.step_owner(store[pid], store)["address"], NEW, pid)
        self.assertEqual(kit.takeover_lines(store, comments, NEW), [])

    def test_I7_the_real_board_copy_opens_a_fresh_sessions_resume_with_its_handover_and_the_claim(self):
        """[goal] this clone's board (the copy read from the Artifact at turn 1): a fresh session id taking over."""
        db = ROOT / ".kit" / "board_data" / "board.db"
        if not db.is_file():
            self.skipTest("no board copy in this clone (web_takeover.py makes one)")
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        try:
            posts = {d: json.loads(x) for d, x in con.execute("SELECT doc_id, data FROM docs WHERE collection='posts'")}
            comments = {d: json.loads(x) for d, x in con.execute("SELECT doc_id, data FROM docs WHERE collection='comments'")}
        finally:
            con.close()
        if "_orchestrator" not in posts:
            self.skipTest("the board copy has no _orchestrator post")
        h = kit.latest_handover(comments)
        self.assertIsNotNone(h, "the real board has hand-overs under _orchestrator")
        out = orchestrator_resume(posts, comments, "session_ls1_fresh_takeover")
        holder = kit.board_orchestrator(posts["_orchestrator"])
        self.assertTrue(out.startswith("## First: you take over from `%s`" % holder), out[:300])
        first = str(h[1].get("text") or "").splitlines()[0]
        self.assertIn("> " + first, out)
        self.assertLess(out.index(first), out.index("kit.py claim _orchestrator"))


if __name__ == "__main__":
    unittest.main()
