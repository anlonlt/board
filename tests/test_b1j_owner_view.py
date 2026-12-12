"""B1j: the owner's view (docs/CLEANUP-PLAN.md § 0.3 rows W1, W3, CA3).

W1: `kit.py status` prints in his words what waits on him (with its default and due time), what runs (stage, items n
of m), what is next per goal and the last landings; `--agent <role>` prints what that role reads first.
W3: his ways per platform, asked once (`kit.py prefs`); `status --since-last` shows only what changed.
CA3: resume/train ask the board at local_board_url() whether it answers, never only whether board.db is here;
web_takeover starts no second server beside the board KIT_BOARD_URL names.

Run via: python3 -m unittest tests.test_b1j_owner_view -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import temp_cleanup  # noqa: E402,F401  CL52
from kitcore import board_store as BS  # noqa: E402
from kitcore import owner_view as OV  # noqa: E402

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)

POSTS = {
    "q-merge": {"column": "question", "kind": "question", "title": "Merge the two lanes?", "default_option": "Yes, merge",
                "deadline": "24h", "created_at": "2026-12-11T10:00:00Z", "updated_at": "2026-12-11T10:00:00Z"},
    "q-open": {"column": "question", "kind": "question", "title": "Which colour for done?",
               "created_at": "2026-12-11T09:00:00Z", "updated_at": "2026-12-11T09:00:00Z"},
    "q-word": {"column": "question", "kind": "question", "title": "Rename the lead?", "default_option": "Keep it",
               "deadline": "tomorrow", "created_at": "2026-12-11T09:00:00Z"},
    "a1-run": {"part": "A1", "title": "A1 The store", "status": "in progress", "stage": "build", "train": "web",
               "column": "info", "created_at": "2026-12-10T09:00:00Z", "updated_at": "2026-12-11T11:00:00Z",
               "subtasks": [{"n": 1, "status": "done"}, {"n": 2, "status": "open"}, {"n": 3, "status": "open"}]},
    "a2-next": {"part": "A2", "title": "A2 The reader", "status": "todo", "train": "web", "column": "info",
                "created_at": "2026-12-10T10:00:00Z", "updated_at": "2026-12-10T10:00:00Z"},
    "a3-stop": {"part": "A3", "title": "A3 The writer", "status": "stalled", "train": "web", "column": "info",
                "created_at": "2026-12-09T10:00:00Z", "updated_at": "2026-12-09T10:00:00Z"},
    "a0-done": {"part": "A0", "title": "A0 The plan", "status": "done", "column": "done", "train": "web",
                "landed_at": "2026-12-10T18:00:00Z", "verdict": "Built: the plan is on the board.",
                "created_at": "2026-12-08T10:00:00Z", "updated_at": "2026-12-10T18:00:00Z"},
    "_train-web": {"goal": "The board works on the web", "status": "open"},
}


def lines(**kw):
    return OV.status_lines(json.loads(json.dumps(POSTS)), now=NOW, **kw)


class Status(unittest.TestCase):
    def test_I1_status_prints_each_state(self):
        out = "\n".join(lines())
        self.assertIn("[default applies by itself] Merge the two lanes?", out)
        self.assertIn('12-12 10:00 UTC (in 22 h), default "Yes, merge"', out)          # 24h after it was asked
        self.assertIn("[waits on you] Which colour for done? · no default: needs your answer", out)
        self.assertIn("[waits on you] A3 The writer: stopped", out)
        self.assertIn("[running] A1 The store · stage build, items 1 of 3", out)
        self.assertIn("[later] The board works on the web: next: A2 The reader (1 running)", out)
        self.assertIn("[done] 12-10 A0 The plan · Built: the plan is on the board.", out)
        for head in ("## Waits on you (4)", "## Running (1)", "## Next, per goal (1)", "## Last landings (1)"):
            self.assertIn(head, out)

    def test_stress_I1_a_passed_due_and_a_large_board_stay_short(self):
        posts = json.loads(json.dumps(POSTS))
        for i in range(200):
            posts["r%03d" % i] = {"part": "R%d" % i, "title": "R%d step" % i, "status": "in progress", "train": "t%d" % (i % 30),
                                  "column": "info", "created_at": "2026-12-10T09:00:00Z"}
            posts["_train-t%d" % (i % 30)] = {"goal": "Goal %d" % (i % 30)}
        out = OV.status_lines(posts, now=datetime(2026, 12, 13, tzinfo=timezone.utc))
        self.assertLess(len(out), 40)                                                   # W1's bar
        self.assertIn("passed: applies at the lead's next turn", "\n".join(out))
        self.assertTrue(any(ln.startswith("- ") and "more:" in ln for ln in out))      # the rest counted, never cut silently

    def test_I6_a_word_deadline_is_said_not_guessed(self):
        out = "\n".join(lines())
        self.assertIn("Rename the lead? · no due time on the board", out)
        self.assertIsNone(OV.due_at({"deadline": "tomorrow", "created_at": "2026-12-11T09:00:00Z"}))
        self.assertEqual(OV.due_at({"deadline": "2026-12-12T08:00:00Z"}), datetime(2026, 12, 12, 8, tzinfo=timezone.utc))

    def test_I2_since_last_shows_only_what_changed(self):
        since = datetime(2026, 12, 11, 10, 30, tzinfo=timezone.utc)
        out = "\n".join(lines(since=since))
        self.assertIn("what changed since 12-11 10:30 UTC", out)
        self.assertIn("A1 The store", out)                       # updated 11:00
        self.assertNotIn("Merge the two lanes?", out)            # asked 10:00, unchanged since
        self.assertNotIn("A0 The plan", out)

    def test_stress_I2_nothing_changed_twice_says_no_goal(self):
        # the orchestrator's real run on harmonize: since-last run twice still listed 6 next lines
        out = lines(since=datetime(2026, 12, 11, 11, 30, tzinfo=timezone.utc))
        nxt = out[out.index("## Next, per goal (0)"):] if "## Next, per goal (0)" in out else None
        self.assertIsNotNone(nxt, out)
        self.assertNotIn("The board works on the web", "\n".join(out))

    def test_stress_I2_seen_mark_round_trips(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(OV.last_seen(d))
            OV.mark_seen(d, now=NOW)
            self.assertEqual(OV.last_seen(d), NOW)

    def test_I2_agent_prints_the_role_brief_cross_entry(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "status", "--agent", "orchestrator"],
                           capture_output=True, text=True, timeout=120, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("# Brief: orchestrator"), r.stdout[:200])


class Prefs(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.d.name})
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.d.cleanup()

    def test_I3_his_ways_per_platform_asked_once(self):
        self.assertFalse(OV.prefs_asked("web"))
        ok, _ = OV.prefs_set("web", talk="chat", view="page")
        self.assertTrue(ok)
        self.assertTrue(OV.prefs_asked("web"))
        self.assertFalse(OV.prefs_asked("cli"))                  # another platform is asked on its own
        self.assertEqual(OV.prefs_for("web"), {"talk": "chat", "view": "page", "clerk": False})
        OV.prefs_set("cli", talk="board")
        self.assertTrue(OV.prefs_for("cli")["clerk"])            # the clerk only where he talks on the board
        self.assertEqual(OV.prefs_path(), os.path.join(self.d.name, "board-kit", "prefs.json"))

    def test_I3_the_wizard_records_them_once_cross_entry(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import twrp_wizard
        s = dict(twrp_wizard.default_selections({}), runtime="agy", talk_in="board")
        self.assertIn("talk board", twrp_wizard.record_prefs(s))
        self.assertEqual(twrp_wizard.record_prefs(dict(s, talk_in="chat")), "")    # never asked twice
        self.assertEqual(OV.prefs_for("agy")["talk"], "board")

    def test_stress_I3_a_wrong_value_records_nothing(self):
        ok, msg = OV.prefs_set("web", talk="email")
        self.assertFalse(ok)
        self.assertIn("talk=email", msg)
        self.assertFalse(OV.prefs_asked("web"))
        os.makedirs(os.path.dirname(OV.prefs_path()), exist_ok=True)
        with open(OV.prefs_path(), "w") as fh:
            fh.write("not json")
        self.assertEqual(OV.prefs_for("web"), {})                # a broken file reads as never asked


class _Board(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/_api/health"):
            body = {"ok": True, "temp": True}
        elif self.path.startswith("/_api/db/posts"):
            body = {"docs": [{"id": "s1-served", "data": {"title": "S1 served", "status": "in progress"}}]}
        else:
            body = {"docs": []}
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)


class OneBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _Board)
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_I5_resume_asks_the_board(self):
        with mock.patch.dict(os.environ, {"KIT_BOARD_URL": self.url}):
            self.assertTrue(BS.board_answers())
            self.assertEqual(BS.server_docs("posts"), {"s1-served": {"title": "S1 served", "status": "in progress"}})
        self.assertFalse(BS.board_answers("http://127.0.0.1:9"))
        env = {k: v for k, v in os.environ.items() if k != "KIT_BOARD_URL"}
        with mock.patch.dict(os.environ, dict(env, KIT_TEST="1"), clear=True):
            self.assertFalse(BS.board_answers())                 # a test run never reads the real board by chance

    def test_stress_I5_a_checkout_with_no_board_db_reads_the_server(self):
        spec = importlib.util.spec_from_file_location("kit_b1j", os.path.join(ROOT, "scripts", "kit.py"))
        kit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kit)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"KIT_BOARD_URL": self.url}):
            old = kit.ROOT
            kit.ROOT = d                                         # a worktree: no .kit/board_data/board.db
            try:
                posts, _ = kit._compact._load_board_docs(os.path.join(d, "board-mirror"))
            finally:
                kit.ROOT = old
        self.assertIn("s1-served", posts)
        self.assertIn(self.url, kit._compact.board_source_line())

    def test_I5_web_takeover_starts_nothing_beside_the_named_board(self):
        spec = importlib.util.spec_from_file_location("wt_b1j", os.path.join(ROOT, "kit", "web_takeover.py"))
        wt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wt)
        with mock.patch.dict(os.environ, {"KIT_BOARD_URL": self.url}):
            self.assertEqual(wt.port(), self.srv.server_address[1])
            self.assertTrue(wt.healthy(wt.port()))               # start_board answers "already running": none started

    def test_stress_I5_a_named_board_that_does_not_answer_is_never_started_here(self):
        spec = importlib.util.spec_from_file_location("wt_b1j2", os.path.join(ROOT, "kit", "web_takeover.py"))
        wt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wt)
        with mock.patch.dict(os.environ, {"KIT_BOARD_URL": "http://127.0.0.1:9"}):
            self.assertIn("DID NOT START", wt.start_board())


if __name__ == "__main__":
    unittest.main()
