"""Tests for local-leader precedence, web-subordinate git-only mode, and Artifact sync on release.

Run via: python3 -m unittest tests.test_local_leader -v
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import temp_cleanup  # noqa: E402,F401


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class LocalLeaderWorkflow(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="kit-leader-")
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.d]))
        self.m = os.path.join(self.d, "mirror")
        os.makedirs(os.path.join(self.m, "board", "posts"), exist_ok=True)
        os.makedirs(os.path.join(self.m, "board", "comments"), exist_ok=True)
        self.kit = load_mod("kit_leader_test", ROOT / "scripts" / "kit.py")
        self.kit._mirror_path = lambda: self.m
        self.kit._TEST_GUARD = None
        env = mock.patch.dict(os.environ, {"KIT_LEADER_MARK": os.path.join(self.d, "leader-claim.json")}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for v in ("KIT_LOCAL_LEADER", "KIT_FORCE_ARTIFACT", "KIT_PLATFORM"):
            os.environ.pop(v, None)

    def test_leader_claim_status_release_and_ttl_expiry(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KIT_LOCAL_LEADER", None)
            self.assertFalse(self.kit.local_leader_active(self.m))
            claimed = self.kit.leader_claim(self.m, session_id="agy-orch-1", active_parts=2, push=False, platform="agy")
            self.assertTrue(claimed["active"])
            self.assertEqual(claimed["active_parts"], 2)
            st = self.kit.read_leader(self.m)
            self.assertTrue(st["active"])
            self.assertEqual(st["session_id"], "agy-orch-1")
            # Past TTL -> stale and inactive
            future = datetime.now(timezone.utc) + timedelta(minutes=st["ttl_minutes"] + 5)
            st_old = self.kit.read_leader(self.m, now=future)
            self.assertFalse(st_old["active"])
            self.assertTrue(st_old["stale"])
            # Explicit release -> inactive + artifact_sync_due
            rel = self.kit.leader_release(self.m, push=False)
            self.assertFalse(rel["active"])
            self.assertTrue(rel["artifact_sync_due"])
            self.assertFalse(self.kit.local_leader_active(self.m))

    def test_web_artifact_here_paused_while_local_leads_and_resumes_on_release(self):
        art = {"url": "https://claude.ai/artifact/TEST123", "prefix": "repos/board/"}
        self.kit.attached_board = lambda: dict(art)
        real_rule = self.kit._rule
        self.kit._rule = lambda name, cli=None: True if name == "artifact_steps" else real_rule(name, cli)
        # Active local lease with a local part running pauses Artifact writes on web
        self.kit.leader_claim(self.m, session_id="agy-1", push=False, platform="agy")
        Path(self.m, "board", "posts", "a1.json").write_text(json.dumps({"part": "A1", "status": "in progress", "runner": "agy"}))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}, clear=False):
            os.environ.pop("KIT_LOCAL_LEADER", None)
            os.environ.pop("KIT_FORCE_ARTIFACT", None)
            self.assertIsNone(self.kit.artifact_here())
            # Explicit handoff override works
            os.environ["KIT_FORCE_ARTIFACT"] = "1"
            self.assertEqual(self.kit.artifact_here(), art)
            os.environ.pop("KIT_FORCE_ARTIFACT", None)
            # Releasing leader re-enables Artifact on web
            self.kit.leader_release(self.m, push=False)
            self.assertEqual(self.kit.artifact_here(), art)

    def test_web_resume_shows_subordinate_banner_when_local_leads(self):
        self.kit.leader_claim(self.m, session_id="agy-1", push=False, platform="agy")
        self.kit._load_board_docs = lambda m, db_path=None: ({}, {})
        self.kit._all_posts = lambda db_path=None: {}
        self.kit.resume = lambda *a, **kw: "# Resume\n"
        self.kit._attached_boards = lambda: ([], [])
        self.kit.stale_handover_lines = lambda p, c: []
        self.kit.alarm_lines = lambda: ([], [])
        self.kit.web_env_state = lambda p, c: ("", "")
        self.kit.land_lines = lambda p: []
        self.kit.git_copy_lines = lambda m, db_path=None: []
        self.kit.split_lines = lambda p: []
        self.kit.train_lines = lambda p: []
        self.kit.start_lines = lambda p, c, s: []
        self.kit.inherit_lines = lambda p: []
        self.kit.unreached_lines = lambda p: []
        self.kit.owner_lines = lambda: []
        self.kit.autonomy_lines = lambda: []
        self.kit._launch_workflow = lambda: []
        self.kit.audit_lines = lambda: []
        self.kit.lessons_for = lambda r: []
        self.kit.memory_line = lambda: ""
        self.kit._principle_lines = lambda r: []
        self.kit._refused_lines = lambda: []
        self.kit.memory_check_text = lambda: []
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}, clear=False):
            os.environ.pop("KIT_LOCAL_LEADER", None)
            txt = self.kit.resume_role(self.m, "orchestrator")
        self.assertIn("Subordinate mode: local orchestrator leads", txt)
        self.assertIn("Do NOT overwrite `_orchestrator.session_id`", txt)
        self.assertIn("Artifact", txt)

    def test_web_launch_refuses_local_runner_and_overlapping_local_step(self):
        self.kit.leader_claim(self.m, session_id="agy-1", push=False, platform="agy")
        local_post = {"part": "A9", "title": "Local step", "status": "planned", "runner": "agy", "task": "Edit `scripts/kit.py`."}
        running_local = {"part": "A8", "title": "Running local", "status": "in progress", "runner": "agy", "task": "Edit `scripts/kit.py`."}
        overlap_web = {"part": "W1", "title": "Overlap web", "status": "planned", "runner": "claude-web", "task": "Also edit `scripts/kit.py`."}
        disjoint_web = {"part": "W2", "title": "Disjoint web", "status": "planned", "runner": "claude-web", "task": "Edit `docs/unrelated.md`."}
        posts_map = {"a9": local_post, "w1": overlap_web, "w2": disjoint_web}
        self.kit._my_person = lambda u, t: (None, {})
        self.kit._board_request = lambda url, path, token=None, **kw: (
            {"exists": True, "data": posts_map[path.split("/")[-1]]}
            if path.startswith("doc/posts/") and path.split("/")[-1] in posts_map
            else {"exists": False}
        )
        self.kit._launch_posts = lambda p: {"a8": running_local, "w1": overlap_web, "w2": disjoint_web}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}, clear=False):
            os.environ.pop("KIT_LOCAL_LEADER", None)
            r1 = self.kit.launch("a9", web=True, post_file=None)
            self.assertFalse(r1["ok"])
            self.assertIn("assigned to local runner 'agy'", r1["error"])
            r2 = self.kit.launch("w1", web=True, post_file=None)
            self.assertFalse(r2["ok"])
            self.assertIn("shares files", r2["error"])
            self.assertIn("scripts/kit.py", r2["error"])
            # Disjoint unclaimed web step passes the local-leader guard and reaches prompt sync
            self.kit.sync_step_prompt = lambda *a, **kw: {"error": "reached_prompt_sync"}
            r3 = self.kit.launch("w2", web=True, post_file=None)
            self.assertEqual(r3.get("error"), "reached_prompt_sync")

    def test_sync_db_no_cards_preserves_leader_cards(self):
        db = os.path.join(self.d, "board.db")
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, version INT, data TEXT, updated_at TEXT, PRIMARY KEY (collection, doc_id))")
        conn.execute("CREATE TABLE changes (seq INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT, doc_id TEXT, op TEXT, version INT, at TEXT)")
        leader_trains = {"title": "Trains", "rows": [{"part": "LOCAL"}]}
        web_trains = {"title": "Trains", "rows": [{"part": "WEB_STALE"}]}
        post_w = {"title": "Web step", "status": "in progress"}
        Path(self.m, "board", "posts", "_trains.json").write_text(json.dumps(leader_trains))
        conn.execute("INSERT INTO docs VALUES ('posts', '_trains', 1, ?, '2026-11-27T20:00:00Z')", (json.dumps(web_trains),))
        conn.execute("INSERT INTO docs VALUES ('posts', 'w1', 1, ?, '2026-11-27T20:00:00Z')", (json.dumps(post_w),))
        conn.commit()
        conn.close()
        self.kit.sync_db(self.m, db_path=db, at="2026-11-27T20:00:00Z", full=True, no_cards=True)
        # Leader's _trains untouched; web post w1 written
        self.assertEqual(json.loads(Path(self.m, "board", "posts", "_trains.json").read_text()), leader_trains)
        self.assertEqual(json.loads(Path(self.m, "board", "posts", "w1.json").read_text()), post_w)

    def test_web_takeover_owns_board_allows_git_push_when_local_leads(self):
        wt = load_mod("wt_leader_test", ROOT / "kit" / "web_takeover.py")
        wt.ROOT = self.d
        wt.KIT = os.path.join(self.d, ".kit")
        os.makedirs(wt.KIT, exist_ok=True)
        Path(wt.KIT, "config.json").write_text(json.dumps({
            "kit": {"artifact": {"url": "https://claude.ai/artifact/X", "prefix": "repos/board/"}}
        }))
        Path(wt.KIT, "kit.py").write_text((ROOT / "scripts" / "kit.py").read_text())
        cfg = json.loads(Path(wt.KIT, "config.json").read_text())
        cfg["mirror"] = {"path": self.m}
        Path(wt.KIT, "config.json").write_text(json.dumps(cfg))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true", "KIT_PLATFORM": "web"}, clear=False):
            for v in ("CLAUDE_PROJECT_DIR", "KIT_ROLE", "KIT_NO_BOARD_PUSH", "KIT_ATTACHED_CLONE"):
                os.environ.pop(v, None)
            self.assertFalse(wt.owns_board()[0])
            self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
            self.assertTrue(wt.owns_board()[0])



def _stub_resume(kit):
    """resume_role with everything but the leader lines stubbed (the leader code is what runs)."""
    kit._load_board_docs = lambda m, db_path=None: ({}, {})
    kit._all_posts = lambda db_path=None: {}
    kit.resume = lambda *a, **kw: "# Resume\n"
    kit._attached_boards = lambda: ([], [])
    for name, val in (("stale_handover_lines", lambda p, c: []), ("alarm_lines", lambda: ([], [])),
                      ("web_env_state", lambda p, c: ("", "")), ("land_lines", lambda p: []),
                      ("git_copy_lines", lambda m, db_path=None: []), ("split_lines", lambda p: []),
                      ("train_lines", lambda p: []), ("start_lines", lambda p, c, s: []), ("inherit_lines", lambda p: []),
                      ("unreached_lines", lambda p: []), ("owner_lines", lambda: []), ("autonomy_lines", lambda: []),
                      ("_launch_workflow", lambda: []), ("audit_lines", lambda: []), ("lessons_for", lambda r: []),
                      ("memory_line", lambda: ""), ("_principle_lines", lambda r: []), ("_refused_lines", lambda: []),
                      ("memory_check_text", lambda: [])):
        setattr(kit, name, val)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class CL82LocalLeads(unittest.TestCase):
    """CL82: the local orchestrator leads, CLI included; its parts stay protected after its lease lapses."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="kit-cl82-")
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.d]))
        self.m = os.path.join(self.d, "mirror")
        os.makedirs(os.path.join(self.m, "board", "posts"), exist_ok=True)
        self.kit = load_mod("kit_cl82_test", ROOT / "scripts" / "kit.py")
        self.kit._mirror_path = lambda: self.m
        self.kit._TEST_GUARD = None
        self.mark = os.path.join(self.d, "leader-claim.json")
        env = mock.patch.dict(os.environ, {"KIT_LEADER_MARK": self.mark}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for v in ("KIT_LOCAL_LEADER", "KIT_FORCE_ARTIFACT", "KIT_PLATFORM"):
            os.environ.pop(v, None)
        self.lf = Path(self.m, "board", "leader.json")

    def lease(self):
        return json.loads(self.lf.read_text()) if self.lf.exists() else None

    def put_post(self, pid, post):
        Path(self.m, "board", "posts", pid + ".json").write_text(json.dumps(post))

    # I1: a CLI orchestrator's resume alone claims, and renews, the lease
    def test_I1_cli_resume_writes_fresh_lease_and_renews_it(self):
        _stub_resume(self.kit)
        self.assertIsNone(self.lease())
        txt = self.kit.resume_role(self.m, "orchestrator", cli="cli", session="cli-orch-1")
        doc = self.lease()
        self.assertEqual(doc["leader"], "local")
        self.assertEqual(doc["platform"], "cli")
        self.assertEqual(doc["session_id"], "cli-orch-1")
        self.assertTrue(self.kit.read_leader(self.m)["active"])
        self.assertIn("holds the lease", txt)
        self.assertTrue(os.path.isfile(self.mark), "the claim is marked for this checkout's end-session")
        # 50 minutes later the lease is old; the next resume renews it, keeping started_at
        doc["heartbeat"] = _iso(datetime.now(timezone.utc) - timedelta(minutes=50))
        self.lf.write_text(json.dumps(doc))
        self.kit.resume_role(self.m, "orchestrator", cli="cli", session="cli-orch-1")
        doc2 = self.lease()
        self.assertEqual(doc2["started_at"], doc["started_at"])
        later = datetime.now(timezone.utc) + timedelta(minutes=30)       # 80 min after the first claim: still leading
        self.assertTrue(self.kit.read_leader(self.m, now=later)["active"])

    def test_stress_I1_expired_lease_of_another_session_is_taken_by_agy_resume(self):
        _stub_resume(self.kit)
        old = datetime.now(timezone.utc) - timedelta(hours=3)
        self.lf.write_text(json.dumps({"leader": "local", "platform": "cli", "session_id": "dead", "started_at": _iso(old),
                                       "heartbeat": _iso(old), "ttl_minutes": 60}))
        self.assertFalse(self.kit.read_leader(self.m)["active"])
        self.put_post("p1", {"part": "P1", "status": "in progress", "runner": "agy", "task": "x"})
        self.kit._load_board_docs = lambda m, db_path=None: ({"p1": json.loads(Path(self.m, "board", "posts", "p1.json").read_text())}, {})
        self.kit.resume_role(self.m, "orchestrator", cli="agy", session="agy-2")
        doc = self.lease()
        self.assertTrue(self.kit.read_leader(self.m)["active"])
        self.assertEqual(doc["session_id"], "agy-2")
        self.assertNotEqual(doc["started_at"], _iso(old), "a lapsed lease starts a new lead")
        self.assertEqual(doc["active_parts"], 1)

    # I2: a web session never takes the lead
    def test_I2_web_claim_is_refused_and_writes_nothing(self):
        with self.assertRaises(self.kit.LeaderRefused):
            self.kit.leader_claim(self.m, session_id="session_web", push=False, platform="web")
        self.assertIsNone(self.lease())
        self.assertFalse(os.path.isfile(self.mark))

    def test_stress_I2_web_resume_and_other_platforms_never_touch_a_local_lease(self):
        _stub_resume(self.kit)
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        before = self.lf.read_text()
        for pl in ("web", "arena", "generic"):
            with self.assertRaises(self.kit.LeaderRefused):
                self.kit.leader_claim(self.m, session_id="x", push=False, platform=pl)
        txt = self.kit.resume_role(self.m, "orchestrator", cli="web")
        self.assertEqual(self.lf.read_text(), before)
        self.assertIn("Subordinate mode", txt)
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web", "KIT_MIRROR": self.m}, clear=False):
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "leader", "claim", "--no-push"],
                               capture_output=True, text=True, cwd=self.d, timeout=120)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused", r.stdout)
        self.assertEqual(self.lf.read_text(), before)

    # I3: a crashed local orchestrator's running parts stay protected
    def _launch_setup(self, running_runner="claude-cli", in_mirror_only=False):
        running = {"part": "C1", "title": "Running local", "status": "in progress", "runner": running_runner,
                   "task": "Edit `scripts/kit.py`."}
        overlap = {"part": "W1", "title": "Overlap", "status": "planned", "runner": "claude-web", "task": "Also edit `scripts/kit.py`."}
        disjoint = {"part": "W2", "title": "Disjoint", "status": "planned", "runner": "claude-web", "task": "Edit `docs/other.md`."}
        posts = {"w1": overlap, "w2": disjoint}
        self.kit._my_person = lambda u, t: (None, {})
        self.kit._board_request = lambda url, path, token=None, **kw: (
            {"exists": True, "data": posts[path.split("/")[-1]]} if path.startswith("doc/posts/") and path.split("/")[-1] in posts
            else {"exists": False})
        if in_mirror_only:
            self.put_post("c1", running)
            self.kit._launch_posts = lambda p: {"w1": overlap, "w2": disjoint}
        else:
            self.kit._launch_posts = lambda p: {"c1": running, "w1": overlap, "w2": disjoint}
        self.kit.sync_step_prompt = lambda *a, **kw: {"error": "reached_prompt_sync"}

    def test_I3_expired_lease_running_cli_step_still_refuses_overlapping_web_launch(self):
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        self.lf.write_text(json.dumps({"leader": "local", "platform": "cli", "session_id": "crashed",
                                       "started_at": _iso(old), "heartbeat": _iso(old), "ttl_minutes": 60}))
        self.assertFalse(self.kit.local_leader_active(self.m))
        self._launch_setup()
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            r1 = self.kit.launch("w1", web=True, post_file=None)
            r2 = self.kit.launch("w2", web=True, post_file=None)
        self.assertFalse(r1["ok"])
        self.assertIn("shares files", r1["error"])
        self.assertIn("C1", r1["error"])
        self.assertEqual(r2.get("error"), "reached_prompt_sync")

    def test_stress_I3_no_lease_at_all_running_step_known_only_to_git(self):
        self._launch_setup(running_runner="agy", in_mirror_only=True)
        self.assertIsNone(self.lease())
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            r1 = self.kit.launch("w1", web=True, post_file=None)
        self.assertFalse(r1["ok"])
        self.assertIn("shares files", r1["error"])
        # the guard is the leader_role row: a local launcher (cli) is not subordinate and is not refused by it
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "cli"}, clear=False):
            r3 = self.kit.launch("w1", web=True, post_file=None, cli="cli")
        self.assertNotIn("shares files", str(r3.get("error")))

    # I4: the sync is due once on sign-out or when no local part runs, and cleared after the reconcile
    def test_I4_sign_out_makes_sync_due_once_and_the_flag_clears(self):
        art = {"url": "https://claude.ai/artifact/T", "prefix": "repos/board/"}
        self.kit.attached_board = lambda: dict(art)
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        self.put_post("c1", {"part": "C1", "status": "in progress", "runner": "claude-cli", "updated_at": _iso(datetime.now(timezone.utc))})
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            self.assertFalse(self.kit.leader_sync_state(self.m)["due"])
            self.assertIsNone(self.kit.artifact_here(), "paused while a local part runs")
            self.kit.leader_release(self.m, push=False)
            self.assertFalse(os.path.isfile(self.mark))
            st = self.kit.leader_sync_state(self.m)
            self.assertTrue(st["due"])
            self.assertIn("signed out", st["why"])
            self.assertTrue(self.kit.leader_sync_done(self.m, push=False))
            self.assertFalse(self.lease()["artifact_sync_due"])
            self.assertFalse(self.kit.leader_sync_state(self.m)["due"])
            self.assertFalse(self.kit.leader_sync_done(self.m, push=False), "asked once, not again")

    def test_stress_I4_no_local_part_runs_while_lease_held_is_due_once_then_again_after_local_work(self):
        art = {"url": "https://claude.ai/artifact/T", "prefix": "repos/board/"}
        self.kit.attached_board = lambda: dict(art)
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        self.put_post("c1", {"part": "C1", "status": "done", "runner": "claude-cli", "updated_at": "2026-11-30T01:00:00Z"})
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            st = self.kit.leader_sync_state(self.m)
            self.assertTrue(st["due"])
            self.assertEqual(st["why"], "no local part runs")
            self.assertEqual(self.kit.artifact_here(), art, "the Artifact opens for the one due reconcile")
            self.assertTrue(self.kit.leader_sync_done(self.m, push=False))
            self.assertTrue(self.kit.read_leader(self.m)["active"], "clearing keeps the local lease")
            self.assertFalse(self.kit.leader_sync_state(self.m)["due"])
            self.assertIsNone(self.kit.artifact_here())
            self.put_post("c2", {"part": "C2", "status": "done", "runner": "agy", "updated_at": "2099-01-01T00:00:00Z"})
            self.assertTrue(self.kit.leader_sync_state(self.m)["due"], "new local work: due once more")

    def test_I4_orchestrator_stop_renews_while_a_local_part_runs_and_releases_when_none(self):
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        self.put_post("c1", {"part": "C1", "status": "in progress", "runner": "claude-cli"})
        self.assertEqual(self.kit.leader_turn(self.m, push=False, platform="cli"), "renewed")
        self.assertEqual(self.lease()["active_parts"], 1)
        self.put_post("c1", {"part": "C1", "status": "done", "runner": "claude-cli"})
        self.assertEqual(self.kit.leader_turn(self.m, push=False, platform="cli"), "released")
        self.assertTrue(self.lease()["artifact_sync_due"])
        self.assertFalse(os.path.isfile(self.mark))

    def test_stress_I4_stop_on_web_or_without_this_checkout_s_claim_does_nothing(self):
        self.lf.write_text(json.dumps({"leader": "local", "platform": "cli", "session_id": "other-machine",
                                       "started_at": _iso(datetime.now(timezone.utc)), "heartbeat": _iso(datetime.now(timezone.utc)),
                                       "ttl_minutes": 60}))
        before = self.lf.read_text()
        self.assertEqual(self.kit.leader_turn(self.m, push=False, platform="cli"), "", "no claim made here")
        Path(self.mark).write_text("{}")
        self.assertEqual(self.kit.leader_turn(self.m, push=False, platform="web"), "", "the web never releases")
        self.assertEqual(self.lf.read_text(), before)

    def test_I4_end_session_releases_the_orchestrator_s_claim_but_a_part_s_end_does_not(self):
        root = os.path.join(self.d, "proj")
        os.makedirs(os.path.join(root, ".kit"))
        Path(root, ".kit", "kit.py").write_text((ROOT / "scripts" / "kit.py").read_text())
        Path(root, ".kit", "config.json").write_text(json.dumps({"mirror": {"path": self.m}}))
        es = load_mod("es_cl82_test", ROOT / "kit" / "end_session.py")
        es.ROOT = root
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        with mock.patch.dict(os.environ, {"KIT_ROLE": "part", "KIT_PLATFORM": "cli"}, clear=False):
            self.assertIsNone(es.release_leader())
        self.assertTrue(self.kit.read_leader(self.m)["active"])
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "cli", "CLAUDE_CODE_SESSION_ID": "someone-else"}, clear=False):
            os.environ.pop("KIT_ROLE", None)
            self.assertIsNone(es.release_leader(), "another session's end leaves this claim")
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "cli", "CLAUDE_CODE_SESSION_ID": "cli-1", "KIT_TEST": ""}, clear=False):
            os.environ.pop("KIT_ROLE", None)
            said = es.release_leader()
        self.assertIn("released", said or "")
        self.assertFalse(self.kit.read_leader(self.m)["active"])
        self.assertTrue(self.lease()["artifact_sync_due"])

    # I5: web_takeover follows the real leader.json, never KIT_LOCAL_LEADER
    def _wt(self):
        wt = load_mod("wt_cl82_test", ROOT / "kit" / "web_takeover.py")
        wt.ROOT = self.d
        wt.KIT = os.path.join(self.d, ".kit")
        os.makedirs(wt.KIT, exist_ok=True)
        Path(wt.KIT, "config.json").write_text(json.dumps({
            "kit": {"artifact": {"url": "https://claude.ai/artifact/X", "prefix": "repos/board/"}}, "mirror": {"path": self.m}}))
        Path(wt.KIT, "kit.py").write_text((ROOT / "scripts" / "kit.py").read_text())
        return wt

    def test_I5_web_takeover_reads_real_leader_json_not_env(self):
        wt = self._wt()
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true", "KIT_PLATFORM": "web", "KIT_LOCAL_LEADER": "0"}, clear=False):
            for v in ("CLAUDE_PROJECT_DIR", "KIT_ROLE", "KIT_NO_BOARD_PUSH", "KIT_ATTACHED_CLONE"):
                os.environ.pop(v, None)
            st = wt.leader_state()
            self.assertTrue(st["active"])
            self.assertEqual(st["role"], "subordinate")
            self.assertTrue(wt.owns_board()[0], "git-only while the local lease in leader.json is fresh")

    def test_stress_I5_env_says_local_but_leader_json_is_stale(self):
        wt = self._wt()
        old = datetime.now(timezone.utc) - timedelta(hours=5)
        self.lf.write_text(json.dumps({"leader": "local", "platform": "cli", "started_at": _iso(old), "heartbeat": _iso(old),
                                       "ttl_minutes": 60}))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true", "KIT_PLATFORM": "web", "KIT_LOCAL_LEADER": "1"}, clear=False):
            for v in ("CLAUDE_PROJECT_DIR", "KIT_ROLE", "KIT_NO_BOARD_PUSH", "KIT_ATTACHED_CLONE"):
                os.environ.pop(v, None)
            self.assertFalse(wt.leader_state()["active"])
            self.assertFalse(wt.owns_board()[0])
        # a local session (cli row) is never "subordinate git-only", fresh lease or not
        self.kit.leader_claim(self.m, session_id="cli-1", push=False, platform="cli")
        wt2 = self._wt()
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "cli"}, clear=False):
            os.environ.pop("CLAUDE_CODE_REMOTE", None)
            self.assertFalse(wt2._subordinate_git_only())

    # I6: a refused lease push rewrites only leader.json on top of the remote
    def _git(self, cwd, *a):
        r = subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def _two_mirrors(self):
        bare = os.path.join(self.d, "remote.git")
        self._git(self.d, "init", "-q", "--bare", bare)
        seed = os.path.join(self.d, "seed")
        self._git(self.d, "init", "-q", "-b", "board-mirror", seed)
        os.makedirs(os.path.join(seed, "board", "posts"))
        Path(seed, "board", "posts", "p.json").write_text('{"title": "base"}\n')
        for c in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "seed"),
                  ("remote", "add", "origin", bare), ("push", "-q", "origin", "board-mirror")):
            self._git(seed, *c)
        a, b = os.path.join(self.d, "a"), os.path.join(self.d, "b")
        for x in (a, b):
            self._git(self.d, "clone", "-q", "-b", "board-mirror", bare, x)
        return bare, a, b

    def test_I6_refused_lease_push_puts_only_leader_json_on_the_remote(self):
        bare, a, b = self._two_mirrors()
        Path(b, "board", "posts", "p.json").write_text('{"title": "from the web"}\n')
        self._git(b, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "web post")
        self._git(b, "push", "-q", "origin", "board-mirror")
        res = self.kit.leader_claim(a, session_id="cli-1", push=True, platform="cli")
        self.assertTrue(res["pushed"])
        self._git(b, "fetch", "-q", "origin")
        self.assertEqual(self._git(b, "show", "origin/board-mirror:board/posts/p.json"), '{"title": "from the web"}')
        lease = json.loads(self._git(b, "show", "origin/board-mirror:board/leader.json"))
        self.assertEqual(lease["session_id"], "cli-1")

    def test_stress_I6_local_unpushed_post_edit_never_rides_on_the_lease_push(self):
        bare, a, b = self._two_mirrors()
        Path(a, "board", "posts", "p.json").write_text('{"title": "stale local copy"}\n')
        self._git(a, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "local stale edit")
        Path(b, "board", "posts", "p.json").write_text('{"title": "from the web"}\n')
        Path(b, "board", "posts", "q.json").write_text('{"title": "new web post"}\n')
        self._git(b, "add", "-A")
        self._git(b, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "web posts")
        self._git(b, "push", "-q", "origin", "board-mirror")
        self.assertTrue(self.kit.leader_claim(a, session_id="cli-1", push=True, platform="cli")["pushed"])
        self._git(b, "fetch", "-q", "origin")
        self.assertEqual(self._git(b, "show", "origin/board-mirror:board/posts/p.json"), '{"title": "from the web"}')
        self.assertEqual(self._git(b, "show", "origin/board-mirror:board/posts/q.json"), '{"title": "new web post"}')
        changed = self._git(b, "diff", "--name-only", "origin/board-mirror~1", "origin/board-mirror")
        self.assertEqual(changed, "board/leader.json")


if __name__ == "__main__":
    unittest.main()
