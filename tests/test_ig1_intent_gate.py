"""IG1: a part cannot write code before its intent is on its post. Each test is named for its intent case on the post
`ig1-a-part-cannot-write-code-before-its-inte` (I1..I8), with a stress variant. Fixtures live in throwaway folders; the
real-data case (I8) runs the real hook entry of this repo (`.kit/hook.py cli PreToolUse`, as .claude/settings.json does)
against the local board; it writes only its own state file, removed after.

    python3 -m unittest tests.test_ig1_intent_gate -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402
try:                                                  # under breaks (revert) the hook is gone: each test fails, not the import
    import kit_intent_gate as gate  # noqa: E402
except ImportError:
    gate = None

PID = "p-x"
IG1_POST = "ig1-a-part-cannot-write-code-before-its-inte"
WITH = {"intent": {"goal": "his words", "cases": [{"id": "I1", "text": "a"}], "at": "2026-12-05T05:00:00Z"}}


def need_gate(t):
    if gate is None:
        t.fail("no intent gate hook (kit/hooks/kit_intent_gate.py)")


class Fixture(unittest.TestCase):
    def setUp(self):
        need_gate(self)
        self.root = tempfile.mkdtemp(prefix="ig1-gate-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, ".kit", "run", "form"))
        os.makedirs(os.path.join(self.root, "scripts"))
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_POST")}
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.reads = 0

    def transcript(self, first):
        path = os.path.join(self.root, "t-%s.jsonl" % uuid.uuid4().hex[:6])
        with open(path, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": first}}) + "\n")
        return path

    def part(self, pid=PID):
        return self.transcript("Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it." % pid)

    def call(self, tool, ti, tp, post=None, sid="s1"):
        def read(root, pid):
            self.reads += 1
            return post
        data = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "transcript_path": tp,
                "session_id": sid, "cwd": self.root}
        return gate.decide(data, root=self.root, read=read)

    def edit(self, rel, tp, post=None, tool="Edit", sid="s1"):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        return self.call(tool, {key: os.path.join(self.root, rel)}, tp, post, sid)


class I1Refused(Fixture):
    def test_I1_a_parts_edit_of_scripts_kit_py_with_no_intent_is_refused(self):
        msg, why = self.edit("scripts/kit.py", self.part(), post={})
        self.assertEqual(why, "no intent")
        self.assertIn("python3 -I .kit/kit.py intent %s" % PID, msg, "the refusal names the one command")
        self.assertIn(".kit/run/form/%s.md" % PID, msg)

    def test_stress_I1_every_write_tool_and_a_relative_path_is_refused(self):
        tp = self.part()
        for tool in ("Write", "MultiEdit", "NotebookEdit"):
            msg, why = self.edit("scripts/kit.py", tp, post={}, tool=tool, sid="s-" + tool)
            self.assertEqual(why, "no intent", tool)
        msg, why = self.call("Edit", {"file_path": "scripts/../kit/x.py"}, tp, post={}, sid="s-rel")
        self.assertEqual(why, "no intent")
        # an intent with no cases, or no goal, is no intent
        for thin in ({"intent": {"goal": "x", "cases": []}}, {"intent": {"goal": "", "cases": [{"id": "I1"}]}},
                     {"intent": "text"}):
            msg, why = self.edit("scripts/kit.py", tp, post=thin, sid="s-thin")
            self.assertEqual(why, "no intent", thin)

    def test_I1_agy_gets_a_deny_decision(self):
        tp = self.part()
        data = {"hookEventName": "PreToolUse", "toolCall": {"name": "edit_file", "args": {"TargetFile": "scripts/kit.py"}},
                "transcriptPath": tp, "conversationId": "c1", "cwd": self.root}
        msg, why = gate.decide(data, root=self.root, read=lambda r, p: {})
        self.assertEqual(why, "no intent")


class I2After(Fixture):
    def test_I2_after_kit_py_intent_the_same_edit_passes(self):
        tp = self.part()
        self.assertEqual(self.edit("scripts/kit.py", tp, post={})[1], "no intent")
        msg, why = self.edit("scripts/kit.py", tp, post=WITH)
        self.assertEqual((msg, why), ("", "intent on the post"))

    def test_stress_I2_seen_once_no_board_read_on_each_edit(self):
        tp = self.part()
        self.edit("scripts/kit.py", tp, post=WITH)
        n = self.reads
        for i in range(5):
            self.assertEqual(self.edit("scripts/k%d.py" % i, tp, post=None)[1], "intent seen")
        self.assertEqual(self.reads, n, "the board is read once, then remembered")
        # another step's session does not inherit it
        self.assertEqual(self.edit("scripts/kit.py", self.part("p-y"), post={}, sid="s2")[1], "no intent")


class I3NeverRefused(Fixture):
    def test_I3_orchestrator_review_and_plain_sessions_are_never_refused(self):
        cases = {
            "orchestrator": self.transcript("You are the orchestrator. `python3 -I .kit/kit.py resume --role orchestrator`"),
            "review": self.transcript("Your prompt is printed by `python3 -I .kit/kit.py resume --role review --post CR-p-x`"),
            "plain": self.transcript("fix the typo in README"),
        }
        for name, tp in cases.items():
            msg, why = self.edit("scripts/kit.py", tp, post={}, sid="s-" + name)
            self.assertEqual(msg, "", name)
            self.assertEqual(why, "not a part", name)

    def test_stress_I3_a_review_named_like_a_part_and_an_orchestrator_role_are_not_gated(self):
        tp = self.transcript("Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post CR-p-x`")
        self.assertEqual(self.edit("scripts/kit.py", tp, post={}, sid="r")[1], "not a part")
        with mock.patch.dict(os.environ, {"KIT_ROLE": "orchestrator"}):
            self.assertEqual(self.edit("scripts/kit.py", self.part(), post={}, sid="o")[1], "not a part")


class I4Free(Fixture):
    def test_I4_the_form_kit_run_docs_prompts_and_outside_files_are_writable(self):
        tp = self.part()
        for rel in (".kit/run/form/%s.md" % PID, ".kit/run/notes.txt", "docs/prompts/%s.md" % PID):
            self.assertEqual(self.edit(rel, tp, post={}), ("", "no code written"), rel)
        out = os.path.join(tempfile.gettempdir(), "ig1-scratch.txt")
        self.assertEqual(self.call("Write", {"file_path": out}, tp, post={}), ("", "no code written"))
        self.assertEqual(self.call("Bash", {"command": "echo x > %s" % out}, tp, post={}), ("", "no code written"))

    def test_stress_I4_a_path_that_escapes_kit_run_is_code(self):
        tp = self.part()
        self.assertEqual(self.edit(".kit/run/../kit.py", tp, post={})[1], "no intent")
        self.assertEqual(self.edit("docs/prompts-old/x.md", tp, post={})[1], "no intent")
        self.assertEqual(self.edit(".kit/runner.py", tp, post={})[1], "no intent")


class I5Bash(Fixture):
    WRITES = ["echo hi > scripts/x.py", "printf x >> kit/a.py", "cat foo | tee scripts/a.py", "sed -i 's/a/b/' scripts/kit.py",
              "cp /tmp/a.py scripts/a.py", "python3 -c \"open('scripts/k.py', 'w').write('x')\"", "git apply fix.diff",
              "cat > kit/x.py <<'EOF'\nprint(1 > 2)\nEOF", "mv a.py b.py", "touch tests/test_new.py",
              "python3 - <<'EOF'\nfrom pathlib import Path\nPath('scripts/z.py').write_text('x')\nEOF"]
    READS = ["cat scripts/kit.py", "grep -n x scripts/kit.py | head", "git log --oneline > /dev/null 2>&1",
             "python3 -I .kit/kit.py intent p-x", "git commit -m 'a > b and c'", "git apply --check fix.diff",
             "python3 scripts/run_all_tests.py > /tmp/ig1-out.txt", "ls -la", "echo 'x > y'"]

    def test_I5_a_file_writing_bash_on_code_is_refused_a_reading_one_is_not(self):
        tp = self.part()
        for c in self.WRITES:
            self.assertEqual(self.call("Bash", {"command": c}, tp, post={})[1], "no intent", c)
        for c in self.READS:
            self.assertEqual(self.call("Bash", {"command": c}, tp, post={}), ("", "no code written"), c)

    def test_stress_I5_odd_shapes(self):
        self.assertEqual(gate.bash_targets("FOO=1 sed -i -e s/a/b/ f.py g.py"), ["f.py", "g.py"])
        self.assertEqual(gate.bash_targets("cmd 2>&1 >/dev/null"), [])
        self.assertEqual(gate.bash_targets("echo x>f.py"), ["f.py"])
        self.assertEqual(gate.bash_targets('echo x > "out.py"'), ["out.py"])
        self.assertEqual(gate.bash_targets("cp -t scripts a.py b.py"), ["scripts"])
        self.assertEqual(gate.bash_targets("patch -p1 < fix.diff"), ["?"])
        self.assertEqual(gate.bash_targets("patch --dry-run -p1 < fix.diff"), [])
        tp = self.part()
        self.assertEqual(self.call("Bash", {"command": "patch -p1 < fix.diff"}, tp, post={})[1], "no intent")


class I7Outside(Fixture):
    def test_I7_a_program_that_writes_files_is_not_seen_by_the_hook(self):
        """[outside], not covered: the hook sees the command, not what a program does; done's check_intent judges it."""
        tp = self.part()
        self.assertEqual(self.call("Bash", {"command": "python3 tools/gen.py"}, tp, post={}), ("", "no code written"))
        errs = kit.check_intent({"_id": PID}, code_at="2026-12-05T02:00:00Z")
        self.assertTrue(any(e.startswith("intent: missing") for e in errs), errs)


class I8Goal(unittest.TestCase):
    """I8 [goal]: this repo's real hook entry and its local board."""

    def hook(self, pid, sid):
        need_gate(self)
        d = tempfile.mkdtemp(prefix="ig1-goal-")
        self.addCleanup(shutil.rmtree, d, True)
        tp = os.path.join(d, "t.jsonl")
        with open(tp, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content":
                     "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it." % pid}}) + "\n")
        self.addCleanup(lambda: os.path.exists(gate._state_path(ROOT, {"session_id": sid})) and
                        os.remove(gate._state_path(ROOT, {"session_id": sid})))
        data = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": sid, "cwd": ROOT, "transcript_path": tp,
                "tool_input": {"file_path": os.path.join(ROOT, "scripts", "kit.py"), "old_string": "a", "new_string": "b"}}
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_POST")}
        env.update(KIT_ACTIVITY="0", KIT_NO_LEDGER="1", CLAUDE_PROJECT_DIR=ROOT)
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "hook.py"), "cli", "PreToolUse"],
                              input=json.dumps(data), capture_output=True, text=True, env=env, cwd=ROOT, timeout=60)

    def test_I8_goal_the_real_hook_refuses_then_lets_through(self):
        with open(os.path.join(ROOT, ".claude", "settings.json")) as fh:
            line = json.dumps(json.load(fh)["hooks"]["PreToolUse"])
        self.assertIn("NotebookEdit", line, "settings.json routes NotebookEdit to the hooks")
        need_gate(self)
        if gate.read_post(ROOT, IG1_POST) is None:
            self.skipTest("no local board server here")
        none = "ig1-goal-no-intent-%s" % uuid.uuid4().hex[:8]
        r = self.hook(none, "ig1-goal-" + uuid.uuid4().hex[:8])
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("python3 -I .kit/kit.py intent %s" % none, r.stderr)
        r = self.hook(IG1_POST, "ig1-goal-" + uuid.uuid4().hex[:8])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("NOT YET", r.stderr)

    def test_stress_I8_the_hook_is_wired_in_every_runtime(self):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        import hook
        for rt in ("web", "cli"):
            for t in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"):
                self.assertIn(t, [x for r in hook.rows(rt, "PreToolUse") if r[2] == "kit_intent_gate.py" for x in r[1].split("|")])
        self.assertTrue(any(r[2] == "kit_intent_gate.py" and r[3] for r in hook.rows("agy", "PreToolUse")), "a guard on agy")


if __name__ == "__main__":
    unittest.main()
