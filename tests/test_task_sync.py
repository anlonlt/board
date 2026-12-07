"""P2.5: kit/hooks/task_sync.py, the task list mirrored onto the board (was kit_task_train.py; its tests were
TaskTrainHook in test_train_and_task_train.py). A pure mirror: TaskCreate makes or adopts the step, in_progress starts
it, deleted drops it; completed changes nothing on the board (the orchestrator runs `kit.py step complete` itself), and
there is no TaskCompleted guard."""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
from test_train_and_task_train import POSTS, ROOT, make_db, rd  # noqa: E402


class TaskSync(unittest.TestCase):
    def setUp(self):
        self.proj = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.proj, ".kit", "board_data"))
        self.db = os.path.join(self.proj, ".kit", "board_data", "board.db")
        make_db(self.db, {"PL2-b": POSTS["PL2-b"]})
        # Stand-in board CLI: applies set/update to the DB and records each call.
        self.log = os.path.join(self.proj, "calls.jsonl")
        with open(os.path.join(self.proj, ".kit", "board_cli.py"), "w") as fh:
            fh.write(
                "import json,sqlite3,sys\n"
                "a=sys.argv[1:]; open(%r,'a').write(json.dumps(a)+'\\n')\n"
                "d=json.loads(a[a.index('--data')+1]); c=sqlite3.connect(%r)\n"
                "r=c.execute(\"SELECT data FROM docs WHERE collection='posts' AND doc_id=?\",(a[2],)).fetchone()\n"
                "if a[0]=='update' and r: d=dict(json.loads(r[0]),**d)\n"
                "c.execute(\"INSERT OR REPLACE INTO docs VALUES ('posts',?,1,?,'x')\",(a[2],json.dumps(d))); c.commit()\n"
                % (self.log, self.db))
        self.tf = os.path.join(self.proj, "t.jsonl")
        os.makedirs(os.path.join(self.proj, ".kit", "claude-cli"))
        _ins_spec = importlib.util.spec_from_file_location("ins_ts", os.path.join(ROOT, "install.py"))
        _ins = importlib.util.module_from_spec(_ins_spec)
        _ins_spec.loader.exec_module(_ins)
        with open(os.path.join(ROOT, "kit", "templates", "part.md")) as src, \
                open(os.path.join(self.proj, ".kit", "claude-cli", "part.md"), "w") as dst:
            dst.write(_ins.render_caps(src.read(), "cli").replace("{{PROJECT}}", "Demo").replace("{{SLUG}}", "demo").replace("{{TALK}}", "English"))
        with open(os.path.join(self.proj, ".kit", "config.json"), "w") as fh:
            json.dump({"project": "Demo", "kit": {"claude_permission_mode": "auto", "review": {"auto": "all", "train_every": 2},
                                                   "claude_cli_roles": {"part": {"model": "inherit"}}}}, fh)
        # the real kit.py (the hook is a thin adapter over `kit.py step`) and the review template; no session starts
        shutil.copy(os.path.join(ROOT, "scripts", "kit.py"), os.path.join(self.proj, ".kit", "kit.py"))
        shutil.copytree(os.path.join(ROOT, "kit", "kitcore"), os.path.join(self.proj, ".kit", "kitcore"))
        with open(os.path.join(ROOT, "kit", "templates", "consultant.md")) as src, \
                open(os.path.join(self.proj, ".kit", "claude-cli", "consultant.md"), "w") as dst:
            dst.write(_ins.render_caps(src.read(), "cli"))
        shutil.copy(os.path.join(ROOT, "kit", "board", "post_gate.py"), os.path.join(self.proj, ".kit", "post_gate.py"))

    def prove(self, pid):
        """What a part's `kit.py done` leaves on its post when it says OK."""
        spec = importlib.util.spec_from_file_location("pg", os.path.join(ROOT, "kit", "board", "post_gate.py"))
        pg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pg)
        p = self.post(pid)
        p["proof"] = {"key": pg.proof_key(p)}
        c = sqlite3.connect(self.db)
        c.execute("UPDATE docs SET data=? WHERE collection='posts' AND doc_id=?", (json.dumps(p), pid))
        c.commit()
        c.close()

    def transcript(self, opener):
        with open(self.tf, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": opener}}) + "\n")

    def call(self, sid, name, ti, tr=None):
        return self.hook(sid, "PostToolUse", {"tool_name": name, "tool_input": ti, "tool_response": tr or {}})

    def hook(self, sid, event, fields, rc=0, **env):
        payload = {"hook_event_name": event, "session_id": sid, "cwd": self.proj, "transcript_path": self.tf, **fields}
        base_env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_CODE_REMOTE", "CLAUDE_CODE_TASK_LIST_ID", "KIT_PLATFORM")}
        if "CLAUDE_CODE_REMOTE" not in env and "KIT_PLATFORM" not in env:
            base_env["KIT_PLATFORM"] = "cli"  # a computer, even in a web session or cloud devbox
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hooks", "task_sync.py")],
                           input=json.dumps(payload), capture_output=True, text=True, timeout=30,
                           env=dict(base_env,
                                    CLAUDE_PROJECT_DIR=self.proj, KIT_NO_LAUNCH="1", KIT_BOARD_URL="http://127.0.0.1:9", **env))
        self.assertEqual(r.returncode, rc, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else ""

    def post(self, pid):
        c = sqlite3.connect(self.db)
        r = c.execute("SELECT data FROM docs WHERE collection='posts' AND doc_id=?", (pid,)).fetchone()
        c.close()
        return json.loads(r[0]) if r else None

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            return [json.loads(x) for x in fh]

    def test_the_first_prompt_is_not_in_the_transcript_yet(self):
        """Live, 2026-11-25: UserPromptSubmit runs before the prompt is written; the role read then must not be kept."""
        for sid, opener, made in (("orch-early", self.ORCH_UP, True), ("part-early", "Your prompt is docs/prompts/x.md: read it and do it.", False)):
            with open(self.tf, "w") as fh:
                fh.write(json.dumps({"type": "queue-operation", "operation": "enqueue", "content": opener}) + "\n")
            self.hook(sid, "UserPromptSubmit", {"prompt": opener})
            self.transcript(opener)
            msg = self.call(sid, "TaskCreate", {"subject": "E1 early", "description": "x", "metadata": {"train": "planner", "part": "E1"}}, {"task": {"id": "1"}})
            self.assertEqual("post e1-early created" in msg, made, msg)

    ORCH_UP = "You are the orchestrator: start as the orchestrator for this repository (you start the board clerk session if none runs)."

    def test_orchestrator_tasks_become_train_steps(self):
        self.transcript("You are the orchestrator: start as the orchestrator for this repository (you start the board clerk session if none runs).")
        sid = "orch-tt-%d" % os.getpid()
        msg = self.call(sid, "TaskCreate", {"subject": "PL4 fit the model", "description": "fit it",
                                            "metadata": {"train": "planner", "part": "PL4", "parent": "PL2"}},
                        {"task": {"id": "1"}})
        self.assertIn("post pl4-fit-the-model created", msg)
        self.assertIn('python3 -I .kit/kit.py launch pl4-fit-the-model', msg)  # CL13: one launch command
        path = os.path.join(self.proj, "docs", "prompts", "pl4-fit-the-model.md")
        self.assertFalse(os.path.exists(path), "CL54: step new writes the post only; the prompt is generated at launch")
        self.assertIn("written once, on the post", msg)
        self.kit_json("step", "prompt", "pl4-fit-the-model", "--db", self.db)        # what launch runs first
        prompt = rd(path)
        self.assertIn("Demo, part PL4: fit the model. Train `planner`, after `PL2`.", prompt)
        self.assertIn("## The task\nfit it", prompt)
        self.assertNotIn("## How you work", prompt)                                # the kit's, printed by resume, never copied in git
        self.assertIn("kit.py resume --role part --post pl4-fit-the-model", prompt)
        self.assertNotIn("<", prompt.replace("<one line", "").replace("<you>", "").replace("<answer>", "").replace("<fill...>", ""))
        p = self.post("pl4-fit-the-model")
        self.assertEqual((p["title"], p["part"], p["train"], p["status"], p["parent"], p["body"]),
                         ("fit the model", "PL4", "planner", "planned", "PL2", "fit it"))
        # a step already on the board is adopted, never duplicated
        msg = self.call(sid, "TaskCreate", {"subject": "PL2 second", "description": "",
                                            "metadata": {"train": "P-planner", "part": "pl2"}}, {"task": {"id": "2"}})
        self.assertIn("PL2-b already exists", msg)
        self.assertEqual(sum(1 for c in self.calls() if c[0] == "set"), 1)
        self.call(sid, "TaskUpdate", {"taskId": "1", "status": "in_progress"})
        self.assertEqual(self.post("pl4-fit-the-model")["status"], "in progress")
        # P2.5: a task completed in the list changes nothing on the board; the hook names the command, and the
        # orchestrator's own `step complete` gates, completes and reviews (or lands)
        msg = self.call(sid, "TaskUpdate", {"taskId": "2", "status": "completed"})
        self.assertIn("kit.py step complete PL2-b", msg)
        self.assertNotEqual(self.post("PL2-b")["status"], "complete")
        self.assertFalse(self.kit_json("step", "complete", "PL2-b", "--db", self.db)["ok"])  # nothing proved it: it stays open
        self.assertNotEqual(self.post("PL2-b")["status"], "complete")
        for pid in ("PL2-b", "pl4-fit-the-model"):
            self.prove(pid)
        self.assertTrue(self.kit_json("step", "complete", "PL2-b", "--db", self.db)["ok"])
        p2 = self.post("PL2-b")
        self.assertEqual((p2["status"], p2["column"]), ("complete", "info"))  # the owner moves it to Done
        res = self.kit_json("step", "complete", "pl4-fit-the-model", "--db", self.db)
        run = os.path.join(self.proj, ".kit", "run")
        # each completed step's review prompt, and no cross review of the train (RV1: the owner, 2026-12-04, only
        # milestone reviews: train_every 2 in this config starts none)
        self.assertEqual(sorted(f for f in os.listdir(run) if f.endswith(".md")), ["CR-PL2-b.md", "CR-pl4-fit-the-model.md"])
        self.assertNotIn("CR-train-planner-2", " ".join(res.get("reviews") or []))
        # a task without train metadata stays the orchestrator's own
        self.assertEqual(self.call(sid, "TaskCreate", {"subject": "tidy notes", "description": "x"}, {"task": {"id": "3"}}), "")

    # ------------------------------------------------ a task list that outlives its orchestrator
    ORCH = "You are the orchestrator: start as the orchestrator for this repository (you start the board clerk session if none runs)."

    def kit_json(self, *a):
        r = subprocess.run([sys.executable, "-I", os.path.join(self.proj, ".kit", "kit.py")] + list(a), capture_output=True, text=True,
                           timeout=30, cwd=self.proj, env=dict({k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"},
                                                               KIT_NO_LAUNCH="1", KIT_BOARD_URL="http://127.0.0.1:9"))
        return json.loads(r.stdout.strip().splitlines()[-1])

    def since(self, day):
        p = os.path.join(self.proj, ".kit", "config.json")
        c = json.loads(rd(p))
        c["kit"]["review"]["since"] = day
        with open(p, "w") as fh:
            json.dump(c, fh)

    def test_hand_over_a_step_finished_while_the_orchestrator_is_replaced_is_still_reviewed(self):
        """The owner: "why does a task list die with an orchestrator?" The first one plans and launches, the part
        finishes, a new orchestrator with an empty list takes over: it is told the step, and its completion reviews it."""
        self.since("2026-01-01")
        self.transcript(self.ORCH)
        self.call("orch-A", "TaskCreate", {"subject": "PL4 fit", "description": "x", "metadata": {"train": "planner", "part": "PL4"}},
                  {"task": {"id": "1"}})
        self.call("orch-A", "TaskUpdate", {"taskId": "1", "status": "in_progress"})
        make_db(self.db, {"pl4-fit": dict(self.post("pl4-fit"), status="complete", session_id="demo-pl4", verdict="It fits.")})
        # the new one: an empty list, another session
        steps = {x["part"]: x for x in self.kit_json("step", "open")["steps"]}
        self.assertEqual((steps["PL4"]["state"], steps["PL2"]["state"]), ("review due", "in progress"))
        seen = subprocess.run([sys.executable, "-I", os.path.join(self.proj, ".kit", "kit.py"), "resume", "--db", self.db], cwd=self.proj,
                              capture_output=True, text=True, timeout=60).stdout
        self.assertIn("- [r] PL4 `pl4-fit`", seen)
        self.assertIn("kit.py step complete pl4-fit", seen)
        told = self.hook("orch-B", "UserPromptSubmit", {"prompt": "go on"})
        self.assertIn("2 open steps", told)
        self.assertIn("PL4 (planner, review due)", told)
        self.call("orch-B", "TaskCreate", {"subject": "PL4 fit", "description": "", "metadata": {"train": "planner", "part": "PL4"}},
                  {"task": {"id": "7"}})
        self.call("orch-B", "TaskCreate", {"subject": "PL2 second", "description": "", "metadata": {"train": "planner", "part": "PL2"}},
                  {"task": {"id": "8"}})
        self.assertEqual(self.hook("orch-B", "UserPromptSubmit", {"prompt": "go on"}), "")      # nothing missing: silent
        self.assertIn("step complete pl4-fit", self.call("orch-B", "TaskUpdate", {"taskId": "7", "status": "completed"}))
        self.assertIn("CR-pl4-fit", " ".join(self.kit_json("step", "complete", "pl4-fit", "--db", self.db).get("reviews") or []))
        self.assertTrue(os.path.isfile(os.path.join(self.proj, ".kit", "run", "CR-pl4-fit.md")))
        self.assertEqual(sum(1 for c in self.calls() if c[0] == "set"), 1)                       # no step made twice

    def test_a_step_reviewed_or_older_than_the_setting_is_not_due_again(self):
        base = {"train": "planner", "status": "complete", "column": "info", "session_id": "s", "verdict": "v"}
        make_db(self.db, {"a1": dict(base, part="A1", created_at="2026-05-01"), "a2": dict(base, part="A2", created_at="2025-05-01"),
                          "a3": dict(base, part="A3", created_at="2026-05-01", review="continue"),
                          "a4": dict(base, part="A4", created_at="2026-05-01", review_started="x"),
                          "a5": dict(base, part="A5", created_at="2026-05-01", review_auto=False),
                          "a6": dict(base, part="A6", created_at="2026-05-01", column="done")})
        due = lambda: [x["part"] for x in self.kit_json("step", "open")["steps"] if x["state"] == "review due"]   # noqa: E731
        self.assertEqual(due(), [])                      # no setting: a project's past is left alone
        self.since("2026-01-01")
        self.assertEqual(due(), ["A1"])

    def test_the_record_outlives_tmp_and_a_shared_list_has_one(self):
        self.transcript(self.ORCH)
        ti = {"subject": "PL2 second", "description": "", "metadata": {"train": "planner", "part": "PL2"}}
        self.hook("orch-D", "PostToolUse", {"tool_name": "TaskCreate", "tool_input": ti, "tool_response": {"task": {"id": "1"}}},
                  CLAUDE_CODE_TASK_LIST_ID="demo-orchestrator", TMPDIR=tempfile.mkdtemp())
        self.assertIn("PL2-b", self.hook("orch-E", "PostToolUse", {
            "tool_name": "TaskUpdate", "tool_input": {"taskId": "1", "status": "completed"}, "tool_response": {}},
            CLAUDE_CODE_TASK_LIST_ID="demo-orchestrator", TMPDIR=tempfile.mkdtemp()))

    def test_the_reminder_is_for_the_orchestrator_and_at_most_twice(self):
        self.transcript("Your prompt is docs/prompts/PL2.md: read it and do it.")
        self.assertEqual(self.hook("part-F", "UserPromptSubmit", {"prompt": "x"}), "")
        self.transcript(self.ORCH)
        self.assertEqual([bool(self.hook("orch-G", "UserPromptSubmit", {"prompt": "x"})) for _ in range(4)], [True, True, False, False])

    def test_a_web_review_is_recorded_once_its_session_exists(self):
        self.since("2026-01-01")
        make_db(self.db, {"w1": {"part": "W1", "train": "planner", "status": "complete", "created_at": "2026-05-01", "session_id": "s"}})
        subprocess.run([sys.executable, "-I", os.path.join(self.proj, ".kit", "kit.py"), "review", "w1", "--session-id", "session_x"],
                       check=True, capture_output=True, cwd=self.proj)
        self.assertEqual(self.post("w1")["review_session"], "session_x")
        self.assertNotIn("W1", [x["part"] for x in self.kit_json("step", "open")["steps"]])

    def test_deleting_removes_only_a_step_not_yet_started(self):
        self.transcript("You are the orchestrator: start as the orchestrator for this repository (you start the board clerk session if none runs).")
        sid = "orch-del-%d" % os.getpid()
        msg = self.call(sid, "TaskCreate", {"subject": "PL5 later", "description": "",
                                            "metadata": {"train": "planner", "part": "PL5", "sources": ["c-123"]}},
                        {"task": {"id": "1"}})
        self.assertIn("pl5-later", msg)
        self.kit_json("step", "prompt", "pl5-later", "--db", self.db)                 # CL54: generated from the post
        self.assertIn("board_cli.py get comments c-123", rd(os.path.join(self.proj, "docs", "prompts", "pl5-later.md")))
        self.call(sid, "TaskCreate", {"subject": "PL2", "description": "",
                                      "metadata": {"train": "planner", "part": "PL2"}}, {"task": {"id": "2"}})
        self.call(sid, "TaskUpdate", {"taskId": "1", "status": "deleted"})
        self.call(sid, "TaskUpdate", {"taskId": "2", "status": "deleted"})
        self.assertTrue(self.post("pl5-later").get("removed"))
        self.assertFalse(self.post("PL2-b").get("removed"))

    def test_other_sessions_are_ignored(self):
        self.transcript("Your prompt is docs/prompts/PL2.md: read it and do it.")
        sid = "part-tt-%d" % os.getpid()
        self.assertEqual(self.call(sid, "TaskCreate", {"subject": "PL6 x", "description": "",
                                                       "metadata": {"train": "planner", "part": "PL6"}},
                                   {"task": {"id": "1"}}), "")
        self.assertEqual(self.calls(), [])

    def test_completed_is_said_never_landed_and_no_event_refuses(self):
        self.transcript(self.ORCH)
        self.call("orch-H", "TaskCreate", {"subject": "PL2 second", "description": "", "metadata": {"train": "planner", "part": "PL2"}},
                  {"task": {"id": "1"}})
        self.prove("PL2-b")
        msg = self.call("orch-H", "TaskUpdate", {"taskId": "1", "status": "completed"})
        self.assertIn("completed in your list only", msg)
        self.assertNotEqual(self.post("PL2-b")["status"], "complete")                         # proved, still not completed
        self.assertFalse(os.path.exists(os.path.join(self.proj, ".kit", "run", "land")))      # no land started
        self.assertEqual(self.hook("orch-H", "TaskCompleted", {"task_id": "1", "task_subject": "PL2 second"}), "")  # rc 0
        with open(os.path.join(self.proj, ".kit", "run", "tasks", "orch-H.json")) as fh:
            self.assertEqual(json.load(fh)["tasks"], {"1": "PL2-b"})                            # the record, under run/tasks

    def test_stress_a_record_kit_task_train_left_is_carried_over(self):
        self.transcript(self.ORCH)
        old = os.path.join(self.proj, ".kit", "run", "task-train")
        os.makedirs(old)
        with open(os.path.join(old, "kit-task-train-orch-I.json"), "w") as fh:
            json.dump({"tasks": {"4": "PL2-b"}, "role": "orchestrator"}, fh)
        self.assertIn("PL2-b", self.call("orch-I", "TaskUpdate", {"taskId": "4", "status": "completed"}))
        self.assertTrue(os.path.isfile(os.path.join(self.proj, ".kit", "run", "tasks", "orch-I.json")))


if __name__ == "__main__":
    unittest.main()
