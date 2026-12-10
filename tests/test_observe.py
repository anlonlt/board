"""P2.4: kit/hooks/observe.py, the one watching hook. Its loop breaker catches exact repeats only (the plan, P2.4):
the same call failing the same way REPEAT times in a row, said once, with no lockout. Replaces LG1/LG3's tests of
kit_loop.py's other kinds (refused again, cycles, trunk chase, relaunches), which went with it; LG2 keeps the board
`kit.py loop` writes to."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402
HOOK = os.path.join(ROOT, "kit", "hooks", "observe.py")
spec = importlib.util.spec_from_file_location("observe_rules", os.path.join(ROOT, "kit", "hooks", "observe_rules.py"))
obs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(obs)


def bash(cmd, out="", code=0, sid="s1"):
    return {"hook_event_name": "PostToolUse", "session_id": sid, "tool_name": "Bash", "tool_input": {"command": cmd},
            "tool_response": {"stdout": out, "exit_code": code}}


class Temp(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="observe-")
        os.makedirs(os.path.join(self.root, ".kit"))
        self.addCleanup(shutil.rmtree, self.root, True)
        env = mock.patch.dict(os.environ, {"KIT_POST": ""})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("KIT_POST")

    def call(self, data, ev="PostToolUse", claude=True):
        return obs.observe_call(self.root, data, ev, claude)

    def fails(self, n, cmd="pytest t.py", out="FAILED t.py::a - assert 1 == 2"):
        return [self.call(bash(cmd, out, 1)) for _ in range(n)]


class I1Repeat(Temp):
    def test_I1_the_same_call_failing_the_same_way_five_times_is_said_once_on_the_fifth(self):
        import loop_kinds
        said = self.fails(obs.REPEAT + 2)
        third = loop_kinds.SAME_FAIL - 1                 # P2.4b: LG1's same refusal is said first, as a notice
        self.assertEqual([i for i, s in enumerate(said) if s], [third, obs.REPEAT - 1])
        self.assertIn("LOOP (same refusal)", said[third])
        self.assertIn("LOOP (repeat)", said[obs.REPEAT - 1])

    def test_stress_I1_errors_differing_only_in_numbers_times_and_temp_paths_are_the_same_error(self):
        outs = ["error at 12:0%d in /tmp/x%d/a.py, commit abc123%d" % (i, i, i) + "f" * 4 for i in range(obs.REPEAT)]
        said = [self.call(bash("make", o, 2)) for o in outs]
        self.assertTrue(said[-1])


class I2NotALoop(Temp):
    def test_I2_edit_and_rerun_until_green_is_never_stopped(self):
        said = []
        for i in range(8):                       # the test fails, the code is edited, the test runs again
            said.append(self.call(bash("pytest t.py", "FAILED", 1)))
            said.append(self.call({"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "Edit",
                                   "tool_input": {"file_path": "a.py", "old_string": str(i), "new_string": str(i + 1)},
                                   "tool_response": {"success": True}}))
        self.assertFalse(any(said))

    def test_stress_I2_another_error_successes_and_long_reads_reset_or_never_count(self):
        self.fails(obs.REPEAT - 1)
        self.assertFalse(self.call(bash("pytest t.py", "FAILED t.py::b - other", 1)))     # another error: a new run
        self.assertFalse(any(self.fails(obs.REPEAT - 1)))
        self.assertFalse(self.call(bash("pytest t.py", "1 passed", 0)))                     # a pass resets
        self.assertFalse(any(self.fails(obs.REPEAT - 1)))
        self.assertFalse(any(self.call(bash("cat big.txt", "x" * 5000, 0)) for _ in range(20)))  # repeats that succeed


class I3Said(Temp):
    def test_I3_a_part_is_told_to_run_kit_loop_and_its_evidence_is_kept_for_it(self):
        os.environ["KIT_POST"] = "a1-step"
        said = self.fails(obs.REPEAT)[-1]
        self.assertIn("kit.py loop a1-step --kind repeat", said)
        with open(os.path.join(self.root, ".kit", "run", "loop", "post-a1-step.json")) as fh:
            det = json.load(fh)
        self.assertEqual((det["kind"], det["post"], len(det["evidence"])), ("repeat", "a1-step", obs.REPEAT))

    def test_stress_I3_no_post_is_told_to_change_approach_and_nothing_is_locked(self):
        said = self.fails(obs.REPEAT)[-1]
        self.assertIn("Change the approach", said)
        self.assertNotIn("kit.py loop", said)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".kit", "run", "loop", "post-.json")))
        self.assertFalse(self.call(bash("ls", "a", 0)))           # the next call goes through: no lockout


class I4Record(Temp):
    def test_I4_every_call_writes_one_line(self):
        self.fails(3)
        self.call(bash("ls", "a", 0))
        with open(os.path.join(self.root, ".kit", "run", "observe", "s1.jsonl")) as fh:
            lines = [json.loads(x) for x in fh]
        self.assertEqual([x["exit"] for x in lines], [1, 1, 1, 0])
        self.assertEqual(len({x["key"] for x in lines}), 2)
        self.assertEqual({x["err"] for x in lines[:3]} | {lines[3]["err"]}, {lines[0]["err"], ""})


class I5Hook(Temp):
    def run_hook(self, data, rt):
        env = dict(os.environ, KIT_HOOK_RUNTIME=rt, KIT_ACTIVITY="0")
        env.pop("CLAUDE_PROJECT_DIR", None)
        r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(dict(data, cwd=self.root)), env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_I5_claude_gets_the_line_as_context_on_the_fifth_failure(self):
        outs = [self.run_hook(dict(bash("false", "boom", 1), hook_event_name="PostToolUseFailure", error="boom"), "cli")
                for _ in range(obs.REPEAT)]
        import loop_kinds
        third = loop_kinds.SAME_FAIL - 1                 # P2.4b: LG1's same refusal, a notice before the repeat
        self.assertNotIn("LOOP", "".join(outs[:third] + outs[third + 1:-1]))
        self.assertIn("LOOP (same refusal)", json.loads(outs[third])["hookSpecificOutput"]["additionalContext"])
        self.assertIn("LOOP (repeat)", json.loads(outs[-1])["hookSpecificOutput"]["additionalContext"])

    def test_stress_I5_agy_gets_it_injected_at_the_end_of_the_invocation(self):
        call = {"hookEventName": "PostToolUse", "conversationId": "c1",
                "toolCall": {"name": "run_command", "args": {"command": "false"}},
                "tool_response": {"output": "boom", "exitCode": 1}}
        for _ in range(obs.REPEAT):
            self.assertNotIn("LOOP", self.run_hook(call, "agy"))
        out = self.run_hook({"hookEventName": "PostInvocation", "conversationId": "c1"}, "agy")
        self.assertIn("LOOP (repeat)", out)
        self.assertNotIn("LOOP", self.run_hook({"hookEventName": "PostInvocation", "conversationId": "c1"}, "agy"))


class I6Parts(unittest.TestCase):
    def test_I6_a_part_that_fails_is_said_and_never_stops_the_others(self):
        def boom():
            raise RuntimeError("x")

        def fine():
            print(json.dumps({"hookSpecificOutput": {"additionalContext": "ok"}}))

        with mock.patch.dict(obs.ROUTES, {"Stop": [(boom, obs.ALL), (fine, obs.ALL)]}), \
                mock.patch.dict(os.environ, {"KIT_HOOK_RUNTIME": "cli"}), \
                mock.patch.object(sys, "stdin", __import__("io").StringIO(json.dumps({"hook_event_name": "Stop"}))), \
                mock.patch.object(sys, "stdout", __import__("io").StringIO()) as out:
            obs.main()
        o = json.loads(out.getvalue())
        self.assertEqual(o["hookSpecificOutput"]["additionalContext"], "ok")
        self.assertIn("boom failed: RuntimeError", o["systemMessage"])

    def test_stress_I6_each_event_runs_only_the_parts_of_its_runtime_and_tools(self):
        self.assertEqual([f.__name__ for f, on in obs.ROUTES["UserPromptSubmit"] if "agy" in on], [])
        self.assertEqual([f.__name__ for f, _ in obs.ROUTES["PostInvocation"]], ["loop_main"])
        cards = [on for f, on in obs.ROUTES["PostToolUse"] if f is obs.cards_main][0]
        self.assertEqual(sorted(cards), ["web"])


class I7KitLoop(Temp):
    """What the stopped part runs, and what the orchestrator reads (LG1's I6 and I7, kept)."""
    PID = "lg9-demo-step"

    def test_I7_kit_loop_writes_the_evidence_checkpoints_pushes_and_prints_the_one_line(self):
        os.makedirs(os.path.join(self.root, ".kit", "run", "loop"), exist_ok=True)
        with open(os.path.join(self.root, ".kit", "run", "loop", "post-%s.json" % self.PID), "w") as fh:
            json.dump({"kind": "repeat", "why": "the same Bash call failed the same way 5 times", "evidence": ["a", "b"]}, fh)
        os.makedirs(os.path.join(self.root, ".board", "memory"), exist_ok=True)
        writes, cks = [], []
        fake_ck = lambda **k: cks.append(k) or {"ok": True, "branch": "lg9", "sha": "abc1234", "pushed": True}  # noqa: E731
        fake_w = lambda pid, f, **k: writes.append((pid, f)) or {"ok": True, "post": pid, "data": {"orchestrator": "session_O"}}  # noqa: E731
        with mock.patch.object(kit._guide, "checkpoint", side_effect=fake_ck), mock.patch.object(kit._sessions, "_owner_write", side_effect=fake_w), \
                mock.patch.object(kit._redo, "_redo_off", return_value=True):
            r = kit._sessions.loop_report(self.PID, root=self.root)
        self.assertTrue(cks[0]["push"] and cks[0]["stamp"] and cks[0]["on_step_branch"])
        self.assertEqual(writes[0][1]["loop"]["kind"], "repeat")
        self.assertEqual(writes[0][1]["loop"]["decision"], "pending")
        self.assertEqual(r["send"], "Loop: check post %s" % self.PID)
        self.assertIn('"Loop: check post %s"' % self.PID, kit._sessions.loop_text(r))

    def test_stress_I7_resume_lists_open_loops_only_and_unknown_kinds_say_read_the_evidence(self):
        lp = {"kind": "something new", "why": "?", "decision": "pending", "evidence": ["call at 09:10"]}
        posts = {"a-1": {"loop": dict(lp, decision="wait")}, "b-2": {"status": "dropped", "loop": lp}, "c-3": {"loop": lp}}
        text = "\n".join(kit._sessions.loop_lines(posts))
        self.assertNotIn("a-1", text)
        self.assertNotIn("b-2", text)
        self.assertIn("read the evidence", text)
        self.assertIn("call at 09:10", text)
        self.assertIn("kit.py loop c-3 --decide", text)
        self.assertIn(("loops", "Loops: parts stopped, waiting for your decision"), kit._resume_delta.RESUME_SECTIONS)
        self.assertFalse(kit._sessions.loop_decide(self.PID, "retry-forever")["ok"])


if __name__ == "__main__":
    unittest.main()
