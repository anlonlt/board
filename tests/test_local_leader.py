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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kithome  # noqa: E402
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import temp_cleanup  # noqa: E402,F401


def _keep_names(tc, k):
    """P3.4b: kit's former pieces (kit.FROM_PIECES) are each one module for the process, where a test used to set
    names on its own copy of kit: the names a test sets on them are given back when the test ends."""
    for mod in [getattr(k, "_" + m) for m in k.FROM_PIECES.values()]:
        saved = dict(vars(mod))
        tc.addCleanup(lambda mod=mod, saved=saved: [setattr(mod, n, v) for n, v in saved.items() if vars(mod).get(n) is not v])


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
        _keep_names(self, self.kit)
        self.kit._form._mirror_path = lambda: self.m
        self.kit._TEST_GUARD = None

    def test_leader_claim_status_release_and_ttl_expiry(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            self.assertFalse(self.kit._board_git.local_leader_active(self.m))
            claimed = self.kit._board_git.leader_claim(self.m, session_id="agy-orch-1", active_parts=2, push=False, platform="agy")
            self.assertTrue(claimed["active"])
            self.assertEqual(claimed["active_parts"], 2)
            st = self.kit._board_git.read_leader(self.m)
            self.assertTrue(st["active"])
            self.assertEqual(st["session_id"], "agy-orch-1")
            # Past TTL -> stale and inactive
            future = datetime.now(timezone.utc) + timedelta(minutes=st["ttl_minutes"] + 5)
            st_old = self.kit._board_git.read_leader(self.m, now=future)
            self.assertFalse(st_old["active"])
            self.assertTrue(st_old["stale"])
            # Explicit release -> inactive + artifact_sync_due
            rel = self.kit._board_git.leader_release(self.m, push=False)
            self.assertFalse(rel["active"])
            self.assertTrue(rel["artifact_sync_due"])
            self.assertFalse(self.kit._board_git.local_leader_active(self.m))

    def test_web_artifact_here_paused_while_local_part_runs_and_resumes_on_release(self):
        art = {"url": "https://claude.ai/artifact/TEST123", "prefix": "repos/board/"}
        _keep_names(self, self.kit)
        self.kit._board_git.attached_board = lambda: dict(art)
        posts = {"c1": {"part": "C1", "status": "in progress", "runner": "claude-cli"}}
        self.kit._steps._all_posts = lambda db_path=None: posts
        # Active local lease + a running local part pauses Artifact writes on web
        self.kit._board_git.leader_claim(self.m, session_id="agy-1", push=False, platform="agy")
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            os.environ.pop("KIT_FORCE_ARTIFACT", None)
            self.assertIsNone(self.kit._board_git.artifact_here())
            # Explicit handoff override works
            os.environ["KIT_FORCE_ARTIFACT"] = "1"
            self.assertEqual(self.kit._board_git.artifact_here(), art)
            os.environ.pop("KIT_FORCE_ARTIFACT", None)
            # the owner's rule: no more local parts running -> the Artifact is written again
            posts["c1"]["status"] = "complete"
            self.assertEqual(self.kit._board_git.artifact_here(), art)
            posts["c1"]["status"] = "in progress"
            self.assertIsNone(self.kit._board_git.artifact_here())
            # Releasing leader re-enables Artifact on web
            self.kit._board_git.leader_release(self.m, push=False)
            self.assertEqual(self.kit._board_git.artifact_here(), art)

    def test_web_resume_shows_subordinate_banner_when_local_leads(self):
        self.kit._board_git.leader_claim(self.m, session_id="agy-1", push=False, platform="agy")
        _keep_names(self, self.kit)
        self.kit._compact._load_board_docs = lambda m, db_path=None: ({}, {})
        self.kit._steps._all_posts = lambda db_path=None: {}
        self.kit._index.resume = lambda *a, **kw: "# Resume\n"
        self.kit._index._attached_boards = lambda: ([], [])
        self.kit._queue_order.stale_handover_lines = lambda p, c: []
        self.kit._resume_delta.alarm_lines = lambda: ([], [])
        self.kit._artifact.web_env_state = lambda p, c: ("", "")
        self.kit._board_facts.land_lines = lambda p: []
        self.kit._guide.git_copy_lines = lambda m, db_path=None: []
        self.kit._guide.split_lines = lambda p: []
        self.kit._steps.train_lines = lambda p: []
        self.kit._guide.start_lines = lambda p, c, s: []
        self.kit._sessions.inherit_lines = lambda p: []
        self.kit._sessions.unreached_lines = lambda p: []
        self.kit._guide.owner_lines = lambda: []
        self.kit._guide.autonomy_lines = lambda *a, **k: []
        self.kit._memory._launch_workflow = lambda: []
        self.kit._resume_cmd.audit_lines = lambda: []
        self.kit._resume_delta.lessons_for = lambda r: []
        self.kit._resume_delta.memory_line = lambda: ""
        self.kit._memory._principle_lines = lambda r: []
        self.kit._resume_delta._refused_lines = lambda: []
        self.kit._memory.memory_check_text = lambda: []
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            txt = self.kit._resume_cmd.resume_role(self.m, "orchestrator")
        self.assertIn("Subordinate mode: local orchestrator leads", txt)
        self.assertIn("Do NOT overwrite `_orchestrator.session_id`", txt)
        self.assertIn("Artifact", txt)

    def test_web_launch_refuses_local_runner_and_overlapping_local_step(self):
        self.kit._board_git.leader_claim(self.m, session_id="agy-1", push=False, platform="agy")
        local_post = {"part": "A9", "title": "Local step", "status": "planned", "runner": "agy", "task": "Edit `scripts/kit.py`."}
        running_local = {"part": "A8", "title": "Running local", "status": "in progress", "runner": "agy", "task": "Edit `scripts/kit.py`."}
        overlap_web = {"part": "W1", "title": "Overlap web", "status": "planned", "runner": "claude-web", "task": "Also edit `scripts/kit.py`."}
        disjoint_web = {"part": "W2", "title": "Disjoint web", "status": "planned", "runner": "claude-web", "task": "Edit `docs/unrelated.md`."}
        posts_map = {"a9": local_post, "w1": overlap_web, "w2": disjoint_web}
        _keep_names(self, self.kit)
        self.kit._launch._my_person = lambda u, t: (None, {})
        self.kit._config_sync._board_request = lambda url, path, token=None, **kw: (
            {"exists": True, "data": posts_map[path.split("/")[-1]]}
            if path.startswith("doc/posts/") and path.split("/")[-1] in posts_map
            else {"exists": False}
        )
        self.kit._checkout._launch_posts = lambda p: {"a8": running_local, "w1": overlap_web, "w2": disjoint_web}
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            r1 = self.kit._launch.launch("a9", web=True, post_file=None)
            self.assertFalse(r1["ok"])
            self.assertIn("assigned to local runner 'agy'", r1["error"])
            r2 = self.kit._launch.launch("w1", web=True, post_file=None)
            self.assertFalse(r2["ok"])
            self.assertIn("shares files", r2["error"])
            self.assertIn("scripts/kit.py", r2["error"])
            # Disjoint unclaimed web step passes the local-leader guard and reaches prompt sync
            self.kit._steps.sync_step_prompt = lambda *a, **kw: {"error": "reached_prompt_sync"}
            r3 = self.kit._launch.launch("w2", web=True, post_file=None)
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
        self.kit._config_sync.sync_db(self.m, db_path=db, at="2026-11-27T20:00:00Z", full=True, no_cards=True)
        # Leader's _trains untouched; web post w1 written
        self.assertEqual(json.loads(Path(self.m, "board", "posts", "_trains.json").read_text()), leader_trains)
        self.assertEqual(json.loads(Path(self.m, "board", "posts", "w1.json").read_text()), post_w)



def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _stub_resume(kit, posts=None):
    """resume_role's other sections, stubbed: the lease lines are what these tests read."""
    kit._compact._load_board_docs = lambda m, db_path=None: (dict(posts or {}), {})
    kit._steps._all_posts = lambda db_path=None: dict(posts or {})
    kit._index.resume = lambda *a, **kw: "# Resume\n"
    kit._index._attached_boards = lambda: ([], [])
    for name in ("stale_handover_lines", "land_lines", "split_lines", "train_lines", "inherit_lines", "unreached_lines"):
        setattr(kithome.home(kit, name), name, lambda *a, **kw: [])
    kit._resume_delta.alarm_lines = lambda: ([], [])
    kit._artifact.web_env_state = lambda p, c: ("", "")
    kit._guide.git_copy_lines = lambda m, db_path=None: []
    kit._guide.start_lines = lambda p, c, s: []
    for name in ("owner_lines", "autonomy_lines", "_launch_workflow", "audit_lines", "_refused_lines", "memory_check_text"):
        setattr(kithome.home(kit, name), name, lambda *a, **kw: [])
    kit._resume_delta.lessons_for = lambda r: []
    kit._resume_delta.memory_line = lambda: ""
    kit._memory._principle_lines = lambda r: []


def _git(cwd, *a):
    r = subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True)
    if r.returncode:
        raise AssertionError("git %s: %s" % (" ".join(a), r.stderr))
    return r.stdout


class CL82LocalLeaderLeads(unittest.TestCase):
    """CL82: the owner (2026-11-27): "one of them is local (ex. CLI orchestrator), it and its board takes precedence
    and the web orchestrator just assigns tasks not already taken by the cli orchestrator, and posts and updates are
    just pushed to the git (and the artifact is updated only when no more parts are running or the CLI orchestrator
    signs out)"."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="kit-cl82-")
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.d]))
        self.m = os.path.join(self.d, "mirror")
        os.makedirs(os.path.join(self.m, "board", "posts"), exist_ok=True)
        self.kit = load_mod("kit_cl82_test", ROOT / "scripts" / "kit.py")
        _keep_names(self, self.kit)
        self.kit._form._mirror_path = lambda: self.m
        self.kit._TEST_GUARD = None
        self.kit._steps._all_posts = lambda db_path=None: {}
        self.lf = os.path.join(self.m, "board", "leader.json")

    def lease(self):
        return json.loads(Path(self.lf).read_text())

    def write_lease(self, minutes_ago, **kw):
        t = _iso(datetime.now(timezone.utc) - timedelta(minutes=minutes_ago))
        doc = dict({"leader": "local", "platform": "cli", "device": "penguin", "session_id": "cli-orch",
                    "started_at": t, "heartbeat": t, "ttl_minutes": 60, "artifact_sync_due": False}, **kw)
        Path(self.lf).write_text(json.dumps(doc))
        return doc

    # ---- I1: a CLI `start` claims, a later `start` renews; `resume` only reads (P3.2b/P3.2c, the owner's choice)
    def start(self, role, cli, session):
        return "\n".join(self.kit._resume_cmd.start_setup(self.m, role, cli=cli, session=session))

    def test_I1_cli_start_writes_fresh_lease(self):
        _stub_resume(self.kit)
        self.assertFalse(os.path.exists(self.lf))
        self.kit._resume_cmd.resume_role(self.m, "orchestrator", cli="cli", session="cli-orch")
        self.assertFalse(os.path.exists(self.lf), "resume writes nothing (P3.2c)")
        txt = self.start("orchestrator", "cli", "cli-orch")
        doc = self.lease()
        self.assertEqual((doc["leader"], doc["platform"], doc["session_id"]), ("local", "cli", "cli-orch"))
        self.assertTrue(self.kit._board_git.read_leader(self.m)["active"])
        self.assertIn("Leader: local, this orchestrator", txt)
        # agy alike: the same row, no template step
        os.unlink(self.lf)
        self.start("orchestrator", "agy", "agy-orch")
        self.assertEqual(self.lease()["platform"], "agy")

    def test_stress_I1_expired_lease_renewed_by_start(self):
        _stub_resume(self.kit)
        old = self.write_lease(180)
        self.assertFalse(self.kit._board_git.read_leader(self.m)["active"])
        self.start("orchestrator", "cli", "cli-orch")
        doc = self.lease()
        self.assertNotEqual(doc["heartbeat"], old["heartbeat"])
        self.assertNotEqual(doc["started_at"], old["started_at"])      # a new lease period, not the lapsed one's
        self.assertTrue(self.kit._board_git.read_leader(self.m)["active"])
        # renewing a fresh lease keeps its start, moves its heartbeat
        fresh = self.write_lease(30)
        self.start("orchestrator", "cli", "cli-orch")
        doc = self.lease()
        self.assertEqual(doc["started_at"], fresh["started_at"])
        self.assertGreater(doc["heartbeat"], fresh["heartbeat"])
        # a part's resume never claims
        os.unlink(self.lf)
        self.kit._resume_cmd.resume_role(self.m, "part", cli="cli", session="part-1") if "part" in self.kit._resume_delta.ROLES else None
        self.assertFalse(os.path.exists(self.lf))

    # ---- I2: the web cannot lead
    def test_I2_web_claim_refused(self):
        before = self.write_lease(5, session_id="cli-orch")
        got = self.kit._board_git.leader_claim(self.m, session_id="session_web", push=False, platform="web")
        self.assertFalse(got["ok"])
        self.assertIn("refused", got["error"])
        self.assertEqual(self.lease(), before)
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            rc = self.kit.main(["--mirror", self.m, "leader", "claim", "--no-push"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.lease(), before)

    def test_stress_I2_web_resume_and_other_rows_never_claim(self):
        _stub_resume(self.kit)
        self.kit._resume_cmd.resume_role(self.m, "orchestrator", cli="web", session="session_web")
        self.assertFalse(os.path.exists(self.lf))
        for pl in ("arena", "generic"):
            self.assertFalse(self.kit._board_git.leader_claim(self.m, push=False, platform=pl)["ok"])
        self.assertFalse(os.path.exists(self.lf))
        # the web's stop never touches a lease
        self.write_lease(5)
        before = self.lease()
        self.assertEqual(self.kit._board_git.leader_turn(self.m, posts={}, session="session_web", push=False, platform="web")["action"], "none")
        self.assertEqual(self.lease(), before)

    # ---- I3: a crashed local orchestrator's parts stay protected
    def _launch_web(self, pid, posts_map, running):
        _keep_names(self, self.kit)
        self.kit._launch._my_person = lambda u, t: (None, {})
        self.kit._config_sync._board_request = lambda url, path, token=None, **kw: (
            {"exists": True, "data": posts_map[path.split("/")[-1]]}
            if path.startswith("doc/posts/") and path.split("/")[-1] in posts_map else {"exists": False})
        self.kit._checkout._launch_posts = lambda p: dict(running, **posts_map)
        self.kit._steps.sync_step_prompt = lambda *a, **kw: {"error": "reached_prompt_sync"}
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": "web"}, clear=False):
            return self.kit._launch.launch(pid, web=True, post_file=None)

    def test_I3_expired_lease_running_cli_step_refuses_overlapping_web_launch(self):
        self.write_lease(240)                        # lapsed 3 hours ago: the orchestrator crashed
        self.assertTrue(self.kit._board_git.read_leader(self.m)["stale"])
        running = {"c9": {"part": "C9", "status": "in progress", "runner": "claude-cli", "task": "Edit `scripts/kit.py`."}}
        posts_map = {"w1": {"part": "W1", "status": "planned", "task": "Also edit `scripts/kit.py`."},
                     "w2": {"part": "W2", "status": "planned", "task": "Edit `docs/unrelated.md`."}}
        r = self._launch_web("w1", posts_map, running)
        self.assertFalse(r["ok"])
        self.assertIn("shares files", r["error"])
        self.assertIn("lease lapsed", r["error"])
        self.assertEqual(self._launch_web("w2", posts_map, running).get("error"), "reached_prompt_sync")

    def test_stress_I3_no_lease_at_all_and_kit_copy_paths(self):
        # no leader.json ever written; the running part names .kit/kit.py, the web step scripts/kit.py: the same file
        running = {"c9": {"part": "C9", "status": "in progress", "runner": "cli", "task": "Edit `.kit/kit.py`."}}
        posts_map = {"w1": {"part": "W1", "status": "planned", "task": "Edit `scripts/kit.py`."}}
        r = self._launch_web("w1", posts_map, running)
        self.assertFalse(r["ok"])
        self.assertIn("C9", r["error"])
        # a finished local part protects nothing
        running["c9"]["status"] = "complete"
        self.assertEqual(self._launch_web("w1", posts_map, running).get("error"), "reached_prompt_sync")

    # ---- I4: web_takeover reads the real leader.json
    def _wt_project(self, posts):
        proj = os.path.join(self.d, "proj")
        kit_dir = os.path.join(proj, ".kit")
        os.makedirs(kit_dir)
        os.symlink(str(ROOT / "scripts" / "kit.py"), os.path.join(kit_dir, "kit.py"))
        Path(kit_dir, "config.json").write_text(json.dumps({
            "board_url": "http://127.0.0.1:9", "mirror": {"path": self.m},
            "kit": {"artifact": {"url": "https://claude.ai/artifact/X", "prefix": "repos/board/"}}}))
        for pid, p in posts.items():
            Path(self.m, "board", "posts", pid + ".json").write_text(json.dumps(p))
        wt = load_mod("wt_cl82_%d" % len(os.listdir(self.d)), ROOT / "kit" / "web_takeover.py")
        wt.ROOT, wt.KIT = proj, kit_dir
        return wt

    def _wt_env(self, **extra):
        env = {"KIT_PLATFORM": "web", "CLAUDE_CODE_REMOTE": "true"}
        env.update(extra)
        return mock.patch.dict(os.environ, env, clear=False)

    def test_I4_web_takeover_reads_real_leader_json(self):
        wt = self._wt_project({"c1": {"part": "C1", "status": "in progress", "runner": "claude-cli"}})
        self.write_lease(3)
        with self._wt_env():
            for v in ("CLAUDE_PROJECT_DIR", "KIT_ROLE", "KIT_NO_BOARD_PUSH", "KIT_ATTACHED_CLONE", "KIT_HOST_ROOT"):
                os.environ.pop(v, None)
            st = wt._leader_state()
            self.assertEqual(st.get("role"), "subordinate", st)
            self.assertTrue(st["active"] and st["paused"], st)
            self.assertEqual(st["local_running"], ["c1"])
            self.assertTrue(wt._subordinate())
            self.assertTrue(wt.owns_board()[0])

    def test_stress_I4_env_switch_ignored_and_stale_lease_not_leading(self):
        wt = self._wt_project({})
        with self._wt_env(KIT_LOCAL_LEADER="1"):        # 42ea6682's switch: no file, so no leader
            for v in ("CLAUDE_PROJECT_DIR", "KIT_ROLE", "KIT_NO_BOARD_PUSH", "KIT_ATTACHED_CLONE", "KIT_HOST_ROOT"):
                os.environ.pop(v, None)
            self.assertFalse(wt._subordinate())
            self.assertTrue(wt.owns_board()[0])          # CL91: git is the record: an Artifact board saves to git too
            wt._LEADER.clear()
            self.write_lease(120)                          # lapsed
            self.assertFalse(wt._subordinate())
            wt._LEADER.clear()
            self.write_lease(1)
            self.assertTrue(wt._subordinate())

    # ---- I5: sign-out / no local part runs -> one sync, then the flag clears
    def test_I5_signout_sync_due_flag_clears(self):
        self.kit._board_git.leader_claim(self.m, session_id="cli-orch", push=False, platform="cli")
        self.kit._board_git.leader_release(self.m, push=False)
        st = self.kit._board_git.artifact_sync_state(self.m, posts={})
        self.assertTrue(st["due"])
        self.assertIn("signed out", st["why"])
        self.kit._board_git.leader_synced(self.m, sig=st["sig"], push=False)
        self.assertFalse(self.lease()["artifact_sync_due"])
        self.assertFalse(self.kit._board_git.artifact_sync_state(self.m, posts={})["due"])

    def test_stress_I5_no_local_part_runs_once_per_occasion(self):
        posts = {"c1": {"part": "C1", "status": "in progress", "runner": "claude-cli", "updated_at": "2026-11-29T10:00:00Z"}}
        self.kit._board_git.leader_claim(self.m, session_id="cli-orch", push=False, platform="cli")
        st = self.kit._board_git.artifact_sync_state(self.m, posts=posts)
        self.assertTrue(st["paused"])
        self.assertFalse(st["due"])
        posts["c1"].update(status="complete", updated_at="2026-11-29T11:00:00Z")   # the last local part ended
        st = self.kit._board_git.artifact_sync_state(self.m, posts=posts)
        self.assertTrue(st["due"])
        self.assertIn("no local part runs", st["why"])
        self.kit._board_git.leader_synced(self.m, sig=st["sig"], push=False)
        self.assertFalse(self.kit._board_git.artifact_sync_state(self.m, posts=posts)["due"])     # once
        # the orchestrator renews (its resume) without new local work: still not due again
        self.kit._board_git.leader_claim(self.m, session_id="cli-orch", push=False, platform="cli")
        self.assertFalse(self.kit._board_git.artifact_sync_state(self.m, posts=posts)["due"])
        # a new local part ran and ended: due again
        posts["c2"] = {"part": "C2", "status": "complete", "runner": "agy", "updated_at": "2026-11-29T12:00:00Z"}
        self.assertTrue(self.kit._board_git.artifact_sync_state(self.m, posts=posts)["due"])
        # a later sign-out is its own occasion, though the idle one was synced
        self.kit._board_git.leader_synced(self.m, sig=self.kit._board_git.artifact_sync_state(self.m, posts=posts)["sig"], push=False)
        self.kit._board_git.leader_release(self.m, push=False)
        self.assertTrue(self.kit._board_git.artifact_sync_state(self.m, posts=posts)["due"])

    def test_I5_orchestrator_stop_renews_while_part_runs_releases_when_none(self):
        posts = {"c1": {"part": "C1", "status": "in progress", "runner": "claude-cli"}}
        self.write_lease(30, session_id="cli-orch")
        got = self.kit._board_git.leader_turn(self.m, posts=posts, session="cli-orch", push=False, platform="cli")
        self.assertEqual(got["action"], "renewed")
        self.assertLess(self.kit._board_git.read_leader(self.m)["age_min"], 1)
        posts["c1"]["status"] = "complete"
        got = self.kit._board_git.leader_turn(self.m, posts=posts, session="cli-orch", push=False, platform="cli")
        self.assertEqual(got["action"], "released")
        self.assertTrue(self.lease()["artifact_sync_due"])

    def test_stress_I5_end_session_releases_only_its_own_lease(self):
        self.write_lease(5, session_id="cli-orch")
        before = self.lease()
        self.assertEqual(self.kit.main(["--mirror", self.m, "leader", "release", "--mine", "--session", "part-7", "--no-push"]), 0)
        self.assertEqual(self.lease(), before)                     # a part's end_session: untouched
        self.assertEqual(self.kit._board_git.leader_turn(self.m, posts={}, session="part-7", push=False, platform="cli")["action"], "none")
        self.assertEqual(self.kit.main(["--mirror", self.m, "leader", "release", "--mine", "--session", "cli-orch", "--no-push"]), 0)
        self.assertEqual(self.lease()["leader"], "none")
        self.assertTrue(self.lease()["artifact_sync_due"])

    # ---- I7: a refused lease push rewrites leader.json only
    def _repos(self):
        origin = os.path.join(self.d, "origin.git")
        _git(self.d, "init", "-q", "--bare", origin)
        seed = os.path.join(self.d, "seed")
        _git(self.d, "clone", "-q", origin, seed)
        _git(seed, "checkout", "-q", "-b", "board-mirror")
        os.makedirs(os.path.join(seed, "board", "posts"))
        Path(seed, "board", "posts", "p1.json").write_text('{"v": "seed"}\n')
        _git(seed, "add", "-A")
        _git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "seed")
        _git(seed, "push", "-q", "origin", "board-mirror")
        subprocess.run(["rm", "-rf", self.m])
        _git(self.d, "clone", "-q", "-b", "board-mirror", origin, self.m)
        return origin, seed

    def _remote_file(self, origin, path):
        r = subprocess.run(["git", "-C", origin, "show", "board-mirror:" + path], capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def test_I7_refused_lease_push_rewrites_only_leader_json(self):
        origin, seed = self._repos()
        # the web session pushes a newer p1
        Path(seed, "board", "posts", "p1.json").write_text('{"v": "web"}\n')
        _git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "web")
        _git(seed, "push", "-q", "origin", "board-mirror")
        # this copy has an older, unpushed p1 of its own
        Path(self.m, "board", "posts", "p1.json").write_text('{"v": "local-old"}\n')
        _git(self.m, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "local")
        got = self.kit._board_git.leader_claim(self.m, session_id="cli-orch", push=True, platform="cli")
        self.assertTrue(got["pushed"], got)
        self.assertEqual(self._remote_file(origin, "board/posts/p1.json"), '{"v": "web"}\n')
        self.assertEqual(json.loads(self._remote_file(origin, "board/leader.json"))["session_id"], "cli-orch")

    def test_stress_I7_remote_moved_lease_and_new_post_both_kept(self):
        origin, seed = self._repos()
        Path(seed, "board", "leader.json").write_text('{"leader": "none", "released_at": "2026-11-29T00:00:00Z"}\n')
        Path(seed, "board", "posts", "p2.json").write_text('{"v": "new on the web"}\n')
        _git(seed, "add", "-A")
        _git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "web2")
        _git(seed, "push", "-q", "origin", "board-mirror")
        Path(self.m, "board", "posts", "p1.json").write_text('{"v": "local-old"}\n')
        _git(self.m, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "local")
        got = self.kit._board_git.leader_release(self.m, push=True)
        self.assertTrue(got["pushed"], got)
        self.assertEqual(self._remote_file(origin, "board/posts/p2.json"), '{"v": "new on the web"}\n')
        self.assertEqual(self._remote_file(origin, "board/posts/p1.json"), '{"v": "seed"}\n')
        self.assertTrue(json.loads(self._remote_file(origin, "board/leader.json"))["artifact_sync_due"])


if __name__ == "__main__":
    unittest.main()
