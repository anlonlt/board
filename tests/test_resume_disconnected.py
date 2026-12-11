"""The owner, 2026-12-11: "can you fix resume so disconnected sessions show as not running". A list_sessions row,
recorded by the PostToolUse hook from each list_sessions reply, decides a part's life in resume: disconnected or idle is
not running (with its relaunch line), a disconnected one even when it wrote minutes ago, a running one is running, and
with no record resume says it did not check."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kit_disc", os.path.join(ROOT, "scripts", "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
bf = kit._board_facts
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import observe_rules  # noqa: E402  the PostToolUse hook's code


def ago(mins):
    return (datetime.now(timezone.utc) - timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ")


def step(part, sess):
    return {"title": "step %s" % part, "part": part, "train": "t", "status": "in progress", "column": "info",
            "session_id": sess, "created_at": ago(400), "updated_at": ago(300), "launched_at": ago(400),
            "heartbeat": ago(300)}


class Resume(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        for p in (mock.patch.object(bf, "web_sessions_path", return_value=os.path.join(d, "web-sessions.json")),
                  mock.patch.object(bf, "_launch_traces", return_value=None),
                  mock.patch.object(bf, "_step_location_lines", return_value=[]),
                  mock.patch.object(kit._posts, "_kit_config", return_value={"project": "proj"})):
            p.start()
            self.addCleanup(p.stop)

    def record(self, rows):
        """list_sessions' result as the MCP tool prints it."""
        rc, msg = bf.sessions_record(json.dumps({"ccr": {"data": rows, "has_more": False}}))
        self.assertEqual(rc, 0, msg)

    def resume(self, pid, post):
        out, _ = bf._train_lines({pid: post}, None)       # a web orchestrator: no `claude agents` to ask
        return next(l for l in out if "`%s`" % pid in l), "\n".join(out)

    def test_disconnected_bridge_session_is_not_running_and_relaunched(self):
        when = ago(200)
        self.record([{"id": "session_01OLD", "title": "proj-d1", "created_at": ago(900), "updated_at": ago(800),
                      "session_status": "SESSION_STATUS_ARCHIVED", "status_bucket": "SESSION_STATUS_BUCKET_COMPLETED",
                      "environment_kind": "bridge"},
                     {"id": "session_01DDD", "title": "proj-d1", "created_at": ago(400), "updated_at": when,
                      "session_status": "SESSION_STATUS_IDLE", "status_bucket": "SESSION_STATUS_BUCKET_BLOCKED",
                      "connection_status": "disconnected", "environment_kind": "bridge"}])
        post = step("D1", "1ae5ae5d-6b03-4389-8030-ad0e0a3d5cbe")     # the CLI's own id, as the post holds it
        state, life = bf.session_life(post, None)
        self.assertEqual(state, "not running")
        self.assertIn(when[:16].replace("T", " "), life)
        line, text = self.resume("d1-x", post)
        self.assertIn(life, line)
        self.assertIn("launch d1-x --continue", text)

    def test_idle_cloud_session_is_not_running(self):
        self.record([{"id": "session_01III", "session_status": "SESSION_STATUS_IDLE",
                      "status_bucket": "SESSION_STATUS_BUCKET_REVIEW_READY", "environment_kind": "anthropic_cloud"}])
        self.assertEqual(bf.session_life(step("I1", "session_01III"), None)[0], "not running")
        self.assertIn("launch i1-x --continue", self.resume("i1-x", step("I1", "session_01III"))[1])

    def test_running_cloud_session_is_running(self):
        self.record([{"id": "session_01RRR", "session_status": "SESSION_STATUS_RUNNING",
                      "status_bucket": "SESSION_STATUS_BUCKET_WORKING", "environment_kind": "anthropic_cloud"}])
        post = step("R1", "session_01RRR")
        self.assertEqual(bf.session_life(post, None)[0], "running")
        self.assertNotIn("launch r1-x --continue", self.resume("r1-x", post)[1])

    def test_disconnected_wins_over_a_heartbeat_5_min_ago(self):
        self.record([{"id": "session_01HB5", "session_status": "SESSION_STATUS_IDLE",
                      "status_bucket": "SESSION_STATUS_BUCKET_BLOCKED", "connection_status": "disconnected",
                      "environment_kind": "bridge"}])
        post = dict(step("H5", "session_01HB5"), heartbeat=ago(5))
        self.assertEqual(bf.heartbeat_mins(post), 5)
        self.assertEqual(bf.session_life(post, None)[0], "not running")
        self.assertIn("launch h5-x --continue", self.resume("h5-x", post)[1])

    def hook(self, name, resp):
        """observe.py's PostToolUse for one call, as Claude Code sends it."""
        payload = {"hook_event_name": "PostToolUse", "session_id": "orch-1", "cwd": tempfile.mkdtemp(),
                   "tool_name": name, "tool_input": {"children": True}, "tool_response": resp}
        with mock.patch.dict(os.environ, {"KIT_HOOK_RUNTIME": "web", "KIT_WIP": "0"}), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            observe_rules.main()
        self.assertNotIn("sessions failed", out.getvalue())

    def test_the_hook_records_list_sessions_by_itself(self):
        rows = [{"id": "session_01AUT", "title": "proj-a1", "session_status": "SESSION_STATUS_IDLE",
                 "status_bucket": "SESSION_STATUS_BUCKET_BLOCKED", "connection_status": "disconnected",
                 "environment_kind": "bridge", "created_at": ago(300), "updated_at": ago(90)}]
        post = step("A1", "session_01AUT")
        self.assertEqual(bf.session_life(post, None)[0], "unknown")
        self.hook("mcp__claude-code-remote__list_sessions", {"ccr": {"data": rows, "has_more": False}})
        self.assertEqual(bf.session_life(post, None)[0], "not running")
        self.assertIn("launch a1-x --continue", self.resume("a1-x", post)[1])
        one = dict(rows[0], id="session_01GET", session_status="SESSION_STATUS_RUNNING",
                   status_bucket="SESSION_STATUS_BUCKET_WORKING", connection_status="connected")
        self.hook("mcp__claude-code-remote__get_session", [{"type": "text", "text": json.dumps({"ccr": one})}])
        self.assertEqual(bf.session_life(step("G1", "session_01GET"), None)[0], "running")
        self.assertEqual(bf.session_life(post, None)[0], "not running", "get_session adds to the list's record")

    def test_no_record_is_not_checked_never_running(self):
        for sess in ("session_01NNN", "0618e46c-a560-473f-b78e-9eb695e00bb5"):
            post = step("N1", sess)
            state, life = bf.session_life(post, None)
            self.assertEqual(state, "unknown", sess)
            self.assertIn("list_sessions", life, sess)
            line, _ = self.resume("n1-x", post)
            self.assertIn(life, line)


if __name__ == "__main__":
    unittest.main()
