"""Trains as the orchestrator's task list: scripts/kit.py (train, resume). The hook's tests (kit_task_train.py, now
kit/hooks/task_sync.py) moved to tests/test_task_sync.py (P2.5)."""
import importlib.util
import json
import os
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def make_db(path, posts):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL"
                 " DEFAULT 1, data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
    now = datetime.now(timezone.utc).isoformat()
    for pid, p in posts.items():
        conn.execute("INSERT OR REPLACE INTO docs VALUES ('posts', ?, 1, ?, ?)", (pid, json.dumps(p), now))
    conn.commit()
    conn.close()


POSTS = {
    "PL1-a": {"title": "first", "part": "PL1", "train": "planner", "column": "done", "created_at": "2026-01-01",
              "check": "python3 bench.py --n 50", "handoff": "use out/model.bin"},
    "PL2-b": {"title": "second", "part": "PL2", "train": "planner", "column": "info", "status": "in progress",
              "created_at": "2026-01-02", "session_id": "demo-pl2"},
    "PL3-c": {"title": "third", "part": "PL3", "train": "planner", "column": "info", "status": "planned",
              "created_at": "2026-01-03"},
    "OLD1-x": {"title": "finished", "part": "OLD1", "train": "old", "column": "done", "created_at": "2025-12-01"},
}


class TrainAndResume(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = load("kit_mod", os.path.join(ROOT, "scripts", "kit.py"))
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "board.db")
        make_db(cls.db, POSTS)

    def ctx(self, target, zoom=None):
        return json.loads(self.kit._resume_cmd.train_context(self.tmp, target, zoom=zoom, db_path=self.db, as_json=True))

    def test_name_starting_with_p_is_not_stripped(self):
        # lstrip("p-") turned "p-planner" into "lanner" and matched nothing
        self.assertEqual(len(self.ctx("planner")["steps"]), 3)
        self.assertEqual(len(self.ctx("P-planner")["steps"]), 3)

    def test_zoom_before_first_post_does_not_borrow_a_sibling(self):
        z = self.ctx("planner", zoom="PL9")["zoom"]
        self.assertEqual(z["part"], "PL9")
        self.assertIn("no post yet", z["title"])
        self.assertEqual(z["comments"], [])

    def test_check_and_handoff(self):
        steps = {s["part"]: s for s in self.ctx("planner")["steps"]}
        self.assertEqual(steps["PL1"]["check"], "python3 bench.py --n 50")
        txt = self.kit._resume_cmd.train_context(self.tmp, "planner", db_path=self.db, level="sections")
        self.assertIn("check: `python3 bench.py --n 50`", txt)
        self.assertIn("*Handoff:* use out/model.bin", txt)

    def test_resume_lists_active_trains_and_live_sessions(self):
        out = self.kit._index.resume(self.tmp, db_path=self.db, alive={"other-session"}, cli="claude")
        self.assertIn("## Train planner (1/3 done)", out)
        self.assertNotIn("Train old", out)  # every step done: not active
        self.assertIn("[~] PL2 `PL2-b` second · in progress · session demo-pl2 (not running)", out)
        self.assertIn("[ ] PL3 `PL3-c` third · planned, not launched", out)
        self.assertIn("Rebuild your task list", out)
        out2 = self.kit._index.resume(self.tmp, db_path=self.db, alive={"demo-pl2"}, cli="claude")
        self.assertIn("session demo-pl2 (running)", out2)
        out_agy = self.kit._index.resume(self.tmp, db_path=self.db, alive={"demo-pl2"}, cli="agy")
        self.assertIn("Resume in agy", out_agy)
        self.assertIn("manage_subagents", out_agy)
        self.assertIn("kit.py step", out_agy)
        mcp = load("mcp_stdio_t", os.path.join(ROOT, "kit", "board", "mcp_stdio.py"))
        names = {t["name"] for t in mcp.TOOLS}
        self.assertTrue({"board_step_new", "board_step_update", "board_resume", "board_train"} <= names)
        srv = mcp.MCPServer(ROOT)
        # CL30: this repo's board is an Artifact board; resume reads its copy only once loaded (fresh): a copy never
        # loaded is refused (the gate), a loaded one answers
        art = tempfile.mkdtemp()
        old = os.environ.get("KIT_ARTIFACT_DIR")
        os.environ["KIT_ARTIFACT_DIR"] = art
        self.addCleanup(lambda: os.environ.pop("KIT_ARTIFACT_DIR", None) if old is None
                        else os.environ.__setitem__("KIT_ARTIFACT_DIR", old))
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "board_resume", "arguments": {"cli": "agy"}}}
        if self.kit._board_git.attached_board():
            # CL44 item 1: a local session (kit.mode local) reads the local board, the gate is the web's
            local = srv.handle(call)
            self.assertNotIn("READ FIRST", local["result"]["content"][0]["text"])
            old_remote = os.environ.get("CLAUDE_CODE_REMOTE")
            os.environ["CLAUDE_CODE_REMOTE"] = "true"
            try:
                stale = srv.handle(call)
            finally:
                if old_remote is None:
                    os.environ.pop("CLAUDE_CODE_REMOTE", None)
                else:
                    os.environ["CLAUDE_CODE_REMOTE"] = old_remote
            self.assertTrue(stale["result"]["isError"])
            self.assertIn("not read in this container", stale["result"]["content"][0]["text"])
        from datetime import datetime, timezone
        with open(os.path.join(art, "state.json"), "w") as fh:
            json.dump({"loaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "versions": {}}, fh)
        resp = srv.handle(call)
        self.assertFalse(resp["result"]["isError"])
        self.assertIn("Resume in agy", resp["result"]["content"][0]["text"])


class TrainDepths(unittest.TestCase):
    """The train at the depth a session needs, and the launch that shows what was already found."""

    @classmethod
    def setUpClass(cls):
        cls.kit = load("kit_mod_depth", os.path.join(ROOT, "scripts", "kit.py"))
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "board.db")
        long = "line of the body. " * 400
        cls.posts = {"b%d" % i: {"title": "step %d" % i, "part": "B%d" % i, "train": "b", "status": "complete", "column": "info",
                                 "created_at": "2026-01-%02d" % i, "verdict": "found number %d" % i, "bars": ["bar%d of 9" % i],
                                 "check": "check%d.py" % i, "breaks": "breaks%d" % i, "artifacts": ["out/a%d" % i], "handoff": "next%d" % i,
                                 "issues": ["issue%d" % i], "body": long} for i in range(1, 15)}
        cls.posts["b15"] = {"title": "a new one", "part": "B15", "train": "b", "status": "planned", "created_at": "2026-02-01", "body": "x"}
        make_db(cls.db, cls.posts)
        conn = sqlite3.connect(cls.db)
        conn.execute("INSERT INTO docs VALUES ('comments', 'c1', 1, ?, 'x')", (json.dumps(
            {"post_id": "b3", "from": "owner", "text": "his words " * 100, "created_at": "2026-01-04T00:00"}),))
        conn.commit()
        conn.close()

    def view(self, **kw):
        return self.kit._resume_cmd.train_context(self.tmp, "b", db_path=self.db, **kw)

    def test_brief_is_two_lines_a_step_and_far_smaller(self):
        brief, sections = self.view(), self.view(level="sections")
        self.assertIn("- [x] B3 `b3` step 3\n  found number 3 · next: next3\n", brief)
        self.assertNotIn("bar3 of 9", brief)
        self.assertLess(len(brief.split("## Current Focus")[0]), 0.62 * len(sections.split("## Current Focus")[0]))

    def test_sections_are_the_seven_fields_of_the_steps_asked_for(self):
        out = self.view(level="sections", only=["B3"])
        for x in ("found number 3", "bar3 of 9", "out/a3", "issue3", "check3.py", "breaks3", "next3"):
            self.assertIn(x, out)
        self.assertNotIn("B4", out)
        self.assertNotIn("Current Focus", out)
        self.assertIn("no step ZZ", self.view(level="sections", only=["zz"]).replace("zz", "ZZ"))

    def test_full_is_uncut(self):
        out = self.view(level="full", only=["b3"])
        self.assertIn(self.posts["b3"]["body"].strip(), out)
        self.assertIn(("his words " * 100).strip(), out)
        self.assertNotIn("found number 4", out)

    def test_every_view_ticks_the_same_steps(self):
        out = self.kit._index.resume(self.tmp, db_path=self.db, alive=set())
        self.assertIn("## Train b (14/15 done)", out)
        self.assertEqual(sum(x.startswith("- [x]") for x in self.view().splitlines()), 14)
        steps = json.loads(self.view(as_json=True))["steps"]
        self.assertEqual(sum(s["box"] == "[x]" for s in steps), 14)

    def test_resume_carries_what_was_found(self):
        # LR1: the orchestrator's resume is a bird's-eye view: no finished step's text, one line pointing to it
        out = self.kit._index.resume(self.tmp, db_path=self.db, alive=set())
        self.assertNotIn("Found so far", out)
        self.assertNotIn("found number 14", out)
        self.assertIn("- history (14 done): `python3 -I .kit/kit.py train b --zoom B15`", out)
        part = self.kit._resume_cmd.resume_role(self.tmp, "part", post="b15", db_path=self.db)
        self.assertIn("## Your train b (14 of 15 done)", part)          # LR1: the part's train from above too
        self.assertIn("`python3 -I .kit/kit.py train b --zoom B15`", part)
        self.assertNotIn("found number 3", part)

    def test_a_part_sees_what_waits_on_the_owner_on_its_train(self):
        q = {"column": "question", "status": "open"}
        posts = dict(self.posts, q1=dict(q, title="Ours: which bar?", train="B"), q2=dict(q, title="Another: buy a run?", body="B15 waits on this", train="zz"),
                     q3=dict(q, title="Not ours", train="zz", body="B150 and XB15"), q4=dict(q, title="Answered", train="b", status="done"))
        got = "\n".join(self.kit._board_facts.train_questions(posts, "b15", posts["b15"]))
        self.assertIn("Ours: which bar?", got)
        self.assertIn("Another: buy a run?", got)
        self.assertNotIn("Not ours", got)
        self.assertNotIn("Answered", got)

    def gate(self, text=None, **post):
        path = os.path.join(self.tmp, "prompt.md")
        with open(path, "w") as fh:
            fh.write("the prompt\n" + (("\n" + self.kit._index.CIRCLE_HEAD + "\n" + text + "\n") if text else ""))
        return self.kit._index.circle_gate(self.posts, "b15", dict(self.posts["b15"], **post), path)

    def test_a_launch_shows_every_conclusion_and_asks_what_differs(self):
        why = self.gate()
        for i in range(1, 15):
            self.assertIn("- B%d: found number %d" % (i, i), why)      # every one: the circle shares no words with what it repeats
        for bad in ("short", "It is different from everything that was done before", "Builds on B99, which does not exist at all"):
            self.assertIsNotNone(self.gate(bad), bad)
        self.assertIsNone(self.gate("Builds on B9 and B12 (keeps the chord weight); adds the step from its own last note."))
        self.assertIsNone(self.gate("None of them bears on this: it is the settings page only."))
        self.assertIsNone(self.gate(None, differs="Departs from B4: the tune no longer decides the voice."))

    def test_a_step_already_started_or_a_young_train_is_not_asked(self):
        self.assertIsNone(self.gate(session_id="s"))
        self.assertIsNone(self.gate(launched_at="x"))
        few = {k: self.posts[k] for k in ("b1", "b15")}
        self.assertIsNone(self.kit._index.circle_gate(few, "b15", self.posts["b15"], "/nowhere"))


class PostFormat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = load("kit_mod2", os.path.join(ROOT, "scripts", "kit.py"))
        cls.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(cls.root, "out"))
        open(os.path.join(cls.root, "out", "report.html"), "w").close()

    def good(self, **kw):
        p = {"verdict": "The parser reads 48 of 50 files.", "bars": ["48 of 50 files parsed", "latency 80 ms (bar <= 100 ms)"],
             "artifacts": ["out/report.html", "/_blob/abc"], "not_checked": ["files over 1 GB"],
             "check": "python3 parse.py --all", "breaks": "rm data/sample.csv", "handoff": "use out/parsed.json", "body": "For you: nothing to do."}
        p.update(kw)
        return p

    def test_a_good_post_passes(self):
        self.assertEqual(self.kit._posts.check_done(self.good(), root=self.root), ([], []))

    def test_each_rule(self):
        err, warn = self.kit._posts.check_done(self.good(verdict="", not_checked=[], bars=[], artifacts=["out/missing.png"],
                                                  body="x" * 1600), root=self.root)
        text = " | ".join(err)
        for what in ("verdict: missing", "not_checked: missing", "bars: missing", "out/missing.png does not exist"):
            self.assertIn(what, text)
        # a long body is the result itself, on the board: a nudge, never an error
        self.assertNotIn("body", text)
        self.assertIn("body: 1600 characters", " ".join(warn))
        err, warn = self.kit._posts.check_done(self.good(bars=["it works", "41 takes"], check=""), root=self.root)
        self.assertIn("has no number", " ".join(err))
        self.assertIn("no denominator", " ".join(warn))
        self.assertIn("check: missing", " ".join(err))
        self.assertEqual(self.kit._posts.check_done(self.good(bars=["none: a design step, nothing measured"], check="manual: read it against his words", breaks="manual: drop one"),
                                             root=self.root)[0], [])
        self.assertIn("240", " ".join(self.kit._posts.check_done(self.good(verdict="v" * 300), root=self.root)[0]))

    def test_a_body_that_repeats_its_doc_is_flagged(self):
        lines = ["line %d of the report, long enough to count as a real sentence here" % i for i in range(4)]
        with open(os.path.join(self.root, "out", "report.md"), "w") as fh:
            fh.write("# Report\n" + "\n".join(lines) + "\n")
        _, warn = self.kit._posts.check_done(self.good(body="See `out/report.md § Report`.\n" + "\n".join(lines[:3])), root=self.root)
        self.assertIn("3 lines repeat out/report.md", " ".join(warn))
        _, warn = self.kit._posts.check_done(self.good(body="See `out/report.md § Report`."), root=self.root)
        self.assertNotIn("repeat", " ".join(warn))

    def test_review_prompt_is_filled_and_started_once(self):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, ".kit", "claude-cli"))
        os.makedirs(os.path.join(root, ".kit", "board_data"))
        make_db(os.path.join(root, ".kit", "board_data", "board.db"), POSTS)
        _ins_spec = importlib.util.spec_from_file_location("ins_tr", os.path.join(ROOT, "install.py"))
        _ins = importlib.util.module_from_spec(_ins_spec)
        _ins_spec.loader.exec_module(_ins)
        with open(os.path.join(ROOT, "kit", "templates", "consultant.md")) as src, \
                open(os.path.join(root, ".kit", "claude-cli", "consultant.md"), "w") as dst:
            dst.write(_ins.render_caps(src.read(), "cli"))
        with open(os.path.join(root, ".kit", "config.json"), "w") as fh:
            json.dump({"project": "Demo", "kit": {"claude_cli_roles": {"consultant": {"model": "opus"}}}}, fh)
        old_root, old_env = self.kit.ROOT, os.environ.get("KIT_BOARD_URL")
        self.kit.ROOT = root
        os.environ["KIT_BOARD_URL"] = "http://127.0.0.1:9"
        _need = mock.patch.object(self.kit._launch, "_step_needs_review", return_value=True)   # RV1: a milestone step
        _need.start()
        self.addCleanup(_need.stop)
        try:
            # cli= says where it runs: the launcher is otherwise picked from the session that runs the suite (inside
            # agy it is agy; with no claude on PATH there is none), and this test is about the prompt.
            rc, out = self.kit._goal_audit.review("PL2-b", dry_run=True, cli="claude")
            self.assertEqual(rc, 0)
            self.assertIn("claude --bg -n demo-review-pl2-b --permission-mode auto --model opus", out)
            self.assertIn("The step `PL2-b` (part PL2, train `planner`) is complete", out)
            self.assertNotIn("<POST_ID>", out)
            self.assertNotIn("<REVIEW_ID>", out)
            rc, out = self.kit._goal_audit.review(None, train="planner", dry_run=True, cli="claude")
            self.assertEqual(rc, 1)                                   # RV1: no train cross review
            self.assertIn("NOT STARTED: no train cross-review", out)
            # started once: a prompt already written is not started again
            os.makedirs(os.path.join(root, ".kit", "run"))
            open(os.path.join(root, ".kit", "run", "CR-PL2-b.md"), "w").close()
            self.assertIn("already started", self.kit._goal_audit.review("PL2-b")[1])
            # agy parity: review uses .kit/consultant.md and `agy --mode auto -p`
            with open(os.path.join(ROOT, "kit", "templates", "consultant.md")) as src, \
                    open(os.path.join(root, ".kit", "consultant.md"), "w") as dst:
                dst.write(_ins.render_caps(src.read(), "agy"))
            rc_a, out_a = self.kit._goal_audit.review("PL2-b", dry_run=True, force=True, cli="agy")
            self.assertEqual(rc_a, 0)
            self.assertIn("agy --mode auto -p", out_a)
            self.assertIn("send_message", out_a)
            self.assertNotIn("<POST_ID>", out_a)
            # agy parity: _launch_line points at kit.py launch <post> and _write_step_prompt uses .kit/part.md
            with open(os.path.join(ROOT, "kit", "templates", "part.md")) as src, \
                    open(os.path.join(root, ".kit", "part.md"), "w") as dst:
                dst.write(_ins.render_caps(src.read(), "agy").replace("{{PROJECT}}", "Demo").replace("{{TALK}}", "English"))
            rel, made = self.kit._steps._write_step_prompt("pl9-agy", {"part": "PL9", "title": "agy step", "train": "planner", "body": "do it"}, [], cli="agy")
            self.assertTrue(made)
            ptxt = "\n".join(self.kit._steps.part_prompt("pl9-agy", {"part": "PL9", "title": "agy step", "train": "planner"}, cli="agy"))
            self.assertIn("do it", ptxt)
            self.assertIn("conversationId", ptxt)
            self.assertIn("send_message", ptxt)
            self.assertIn("device.py run", ptxt)
            launch_a = self.kit._steps._launch_line("PL9", rel, cli="agy")
            self.assertEqual(launch_a, "python3 -I .kit/kit.py launch pl9-agy")
            self.assertIn("invoke_subagent", self.kit._steps._launch_line("PL9", "no-post", cli="agy"))
        finally:
            self.kit.ROOT = old_root
            if old_env is None:
                os.environ.pop("KIT_BOARD_URL", None)
            else:
                os.environ["KIT_BOARD_URL"] = old_env


if __name__ == "__main__":
    unittest.main()
