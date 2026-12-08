"""P2.2: Stage 1 is a hard block. A part's first code edit is refused until `kit.py audit <post> --save` has put on its
post the `rg` hits of the code it touches, each classed, and its tests (one [cross-entry]); `stage_gate.py` is the
hook that refuses, and says the one command.

    KIT_ROLE=owner python3 scripts/run_all_tests.py --keep-going test_stage_gate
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
    import stage_gate as gate  # noqa: E402
except ImportError:
    gate = None

PID = "p-x"
AUDITED = {"audit": {"queries": ["mul"], "hits": 2, "classes": {"change": 1, "helper": 1, "out": 0},
                     "tests": ["test_mul [cross-entry]"], "at": "2026-12-07T09:00:00Z"}}


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True)


def need_gate(t):
    if gate is None:
        t.fail("no stage gate hook (kit/hooks/stage_gate.py)")


# ---------------------------------------------------------------- kit.py audit

class Audit(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="stage-audit-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, "src", "calc.py"), "w") as fh:
            fh.write("def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n")
        with open(os.path.join(self.root, "src", "use.py"), "w") as fh:
            fh.write("from calc import mul\nprint(mul(2, 3))\n")
        with open(os.path.join(self.root, ".gitignore"), "w") as fh:
            fh.write(".kit/run/\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.writes = []
        for p in (mock.patch.object(kit, "ROOT", self.root),
                  mock.patch.object(kit._posts, "_get_post", lambda pid, db_path=None: {"title": pid}),
                  mock.patch.object(kit._steps, "_board_write", lambda *a, **k: self.writes.append(a) or True)):
            p.start()
            self.addCleanup(p.stop)

    def form(self):
        with open(kit._goal_audit.audit_path(PID), encoding="utf-8") as fh:
            return fh.read()

    def fill(self, cls="change", tests="- test_mul_from_cli [cross-entry]\n"):
        t = self.form().replace("| ??? |", "| %s |" % cls)
        t = t.split("## tests")[0] + "## tests\n" + tests
        with open(kit._goal_audit.audit_path(PID), "w", encoding="utf-8") as fh:
            fh.write(t)

    def test_the_hits_come_from_rg_one_line_each(self):
        rc, msg = kit._goal_audit.audit(PID, ["\\bmul\\b"])
        self.assertEqual(rc, 0, msg)
        hits = [l for l in self.form().splitlines() if " | ??? | " in l]
        self.assertEqual(sorted(l.split(" | ")[0] for l in hits), ["src/calc.py:5", "src/use.py:1", "src/use.py:2"])
        self.assertNotIn(".kit/run", self.form().split("## hits")[1].split("## tests")[0], "the form itself is not a hit")

    def test_save_refuses_an_unclassed_hit_and_a_missing_cross_entry_test(self):
        kit._goal_audit.audit(PID, ["\\bmul\\b"])
        rc, msg = kit._goal_audit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("3 hit(s) not classed", msg)
        self.fill(tests="- test_mul\n")
        rc, msg = kit._goal_audit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("no test marked [cross-entry]", msg)
        t = self.form().replace("| change |", "| maybe |")
        with open(kit._goal_audit.audit_path(PID), "w", encoding="utf-8") as fh:
            fh.write(t)
        self.assertIn("not classed", kit._goal_audit.audit(PID, save=True)[1])
        self.assertEqual(self.writes, [], "nothing on the post while refused")

    def test_save_puts_the_audit_on_the_post(self):
        kit._goal_audit.audit(PID, ["\\bmul\\b"])
        self.fill()
        rc, msg = kit._goal_audit.audit(PID, save=True)
        self.assertEqual(rc, 0, msg)
        (cmd, coll, pid, data), = self.writes
        self.assertEqual((cmd, coll, pid), ("update", "posts", PID))
        a = data["audit"]
        self.assertEqual((a["queries"], a["hits"], a["classes"]["change"]), (["\\bmul\\b"], 3, 3))
        self.assertEqual(a["tests"], ["test_mul_from_cli [cross-entry]"])
        self.assertTrue(a["at"])

    def test_save_refuses_hits_that_no_longer_match_rg_except_in_files_edited_here(self):
        kit._goal_audit.audit(PID, ["\\bmul\\b"])
        self.fill()
        with open(os.path.join(self.root, "src", "more.py"), "w") as fh:     # a new file: edited here, so it may differ
            fh.write("mul = 1\n")
        self.assertEqual(kit._goal_audit.audit(PID, save=True)[0], 0)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "more")                              # committed: no longer this checkout's edit
        rc, msg = kit._goal_audit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("1 new, 0 gone (first: src/more.py", msg)

    def test_a_second_query_keeps_the_classes_written(self):
        kit._goal_audit.audit(PID, ["\\bmul\\b"])
        self.fill(cls="helper")
        kit._goal_audit.audit(PID, ["\\bmul\\b", "\\badd\\b"])
        f = self.form()
        self.assertEqual(f.count("| helper |"), 3)
        self.assertEqual(f.count("| ??? |"), 1, "the new query's hit waits for its class")

    def test_no_query_and_no_form_are_refused_with_the_command(self):
        self.assertIn("--query", kit._goal_audit.audit(PID, [])[1])
        rc, msg = kit._goal_audit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("kit.py audit %s --query" % PID, msg)


# ---------------------------------------------------------------- stage_gate.py (the IG1 cases, gating on the audit)

class Fixture(unittest.TestCase):
    def setUp(self):
        need_gate(self)
        self.root = tempfile.mkdtemp(prefix="stage-gate-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, ".kit", "run", "form"))
        os.makedirs(os.path.join(self.root, "scripts"))
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_POST", "KIT_RUN_DIR")}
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


class Refused(Fixture):
    def test_a_parts_first_code_edit_with_no_audit_is_refused_in_4_lines_naming_the_command(self):
        msg, why = self.edit("scripts/kit.py", self.part(), post={})
        self.assertEqual(why, "no audit")
        self.assertLessEqual(len(msg.splitlines()), 4, msg)
        self.assertIn("python3 -I .kit/kit.py audit %s --query '<rg pattern>'" % PID, msg)
        self.assertIn("python3 -I .kit/kit.py audit %s --save" % PID, msg)

    def test_every_write_tool_a_relative_path_and_an_unsaved_audit_are_refused(self):
        tp = self.part()
        for tool in ("Write", "MultiEdit", "NotebookEdit"):
            self.assertEqual(self.edit("scripts/kit.py", tp, post={}, tool=tool, sid="s-" + tool)[1], "no audit", tool)
        self.assertEqual(self.call("Edit", {"file_path": "scripts/../kit/x.py"}, tp, post={}, sid="s-rel")[1], "no audit")
        for thin in ({"audit": {"queries": ["x"]}}, {"audit": "text"}, {"intent": {"goal": "g", "cases": [{"id": "I1"}]}}):
            self.assertEqual(self.edit("scripts/kit.py", tp, post=thin, sid="s-thin")[1], "no audit", thin)

    def test_agy_gets_a_deny_decision(self):
        tp = self.part()
        data = {"hookEventName": "PreToolUse", "toolCall": {"name": "edit_file", "args": {"TargetFile": "scripts/kit.py"}},
                "transcriptPath": tp, "conversationId": "c1", "cwd": self.root}
        self.assertEqual(gate.decide(data, root=self.root, read=lambda r, p: {})[1], "no audit")


class After(Fixture):
    def test_after_audit_save_the_same_edit_passes(self):
        tp = self.part()
        self.assertEqual(self.edit("scripts/kit.py", tp, post={})[1], "no audit")
        self.assertEqual(self.edit("scripts/kit.py", tp, post=AUDITED), ("", "audit on the post"))

    def test_seen_once_no_board_read_on_each_edit_and_not_inherited(self):
        tp = self.part()
        self.edit("scripts/kit.py", tp, post=AUDITED)
        n = self.reads
        for i in range(5):
            self.assertEqual(self.edit("scripts/k%d.py" % i, tp, post=None)[1], "audit seen")
        self.assertEqual(self.reads, n, "the board is read once, then remembered")
        self.assertEqual(self.edit("scripts/kit.py", self.part("p-y"), post={}, sid="s2")[1], "no audit")

    def test_the_board_unreadable_lets_the_edit_through(self):
        self.assertEqual(self.edit("scripts/kit.py", self.part(), post=None), ("", "board unreadable"))


class NeverRefused(Fixture):
    def test_orchestrator_review_and_plain_sessions(self):
        cases = {
            "orchestrator": self.transcript("You are the orchestrator. `python3 -I .kit/kit.py resume --role orchestrator`"),
            "review": self.transcript("Your prompt is printed by `python3 -I .kit/kit.py resume --role review --post CR-p-x`"),
            "plain": self.transcript("fix the typo in README"),
        }
        for name, tp in cases.items():
            self.assertEqual(self.edit("scripts/kit.py", tp, post={}, sid="s-" + name), ("", "not a part"), name)
        tp = self.transcript("Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post CR-p-x`")
        self.assertEqual(self.edit("scripts/kit.py", tp, post={}, sid="r")[1], "not a part")
        with mock.patch.dict(os.environ, {"KIT_ROLE": "orchestrator"}):
            self.assertEqual(self.edit("scripts/kit.py", self.part(), post={}, sid="o")[1], "not a part")


class Free(Fixture):
    def test_kit_run_docs_prompts_and_outside_files_are_writable(self):
        tp = self.part()
        for rel in (".kit/run/form/%s.audit.md" % PID, ".kit/run/notes.txt", "docs/prompts/%s.md" % PID):
            self.assertEqual(self.edit(rel, tp, post={}), ("", "no code written"), rel)
        out = os.path.join(tempfile.gettempdir(), "stage-scratch.txt")
        self.assertEqual(self.call("Write", {"file_path": out}, tp, post={}), ("", "no code written"))
        self.assertEqual(self.call("Bash", {"command": "echo x > %s" % out}, tp, post={}), ("", "no code written"))

    def test_a_path_that_escapes_kit_run_is_code(self):
        tp = self.part()
        for rel in (".kit/run/../kit.py", "docs/prompts-old/x.md", ".kit/runner.py"):
            self.assertEqual(self.edit(rel, tp, post={})[1], "no audit", rel)


class Bash(Fixture):
    WRITES = ["echo hi > scripts/x.py", "printf x >> kit/a.py", "cat foo | tee scripts/a.py", "sed -i 's/a/b/' scripts/kit.py",
              "cp /tmp/a.py scripts/a.py", "python3 -c \"open('scripts/k.py', 'w').write('x')\"", "git apply fix.diff",
              "cat > kit/x.py <<'EOF'\nprint(1 > 2)\nEOF", "mv a.py b.py", "touch tests/test_new.py",
              "python3 - <<'EOF'\nfrom pathlib import Path\nPath('scripts/z.py').write_text('x')\nEOF"]
    READS = ["cat scripts/kit.py", "grep -n x scripts/kit.py | head", "git log --oneline > /dev/null 2>&1",
             "python3 -I .kit/kit.py audit p-x --query mul", "git commit -m 'a > b and c'", "git apply --check fix.diff",
             "python3 scripts/run_all_tests.py > /tmp/stage-out.txt", "ls -la", "echo 'x > y'"]

    def test_a_file_writing_bash_on_code_is_refused_a_reading_one_is_not(self):
        tp = self.part()
        for c in self.WRITES:
            self.assertEqual(self.call("Bash", {"command": c}, tp, post={})[1], "no audit", c)
        for c in self.READS:
            self.assertEqual(self.call("Bash", {"command": c}, tp, post={}), ("", "no code written"), c)

    def test_odd_shapes(self):
        self.assertEqual(gate.bash_targets("FOO=1 sed -i -e s/a/b/ f.py g.py"), ["f.py", "g.py"])
        self.assertEqual(gate.bash_targets("cmd 2>&1 >/dev/null"), [])
        self.assertEqual(gate.bash_targets("echo x>f.py"), ["f.py"])
        self.assertEqual(gate.bash_targets('echo x > "out.py"'), ["out.py"])
        self.assertEqual(gate.bash_targets("cp -t scripts a.py b.py"), ["scripts"])
        self.assertEqual(gate.bash_targets("patch -p1 < fix.diff"), ["?"])
        self.assertEqual(gate.bash_targets("patch --dry-run -p1 < fix.diff"), [])

    def test_a_program_that_writes_files_is_not_seen(self):
        """Outside: the hook sees the command, not what a program does."""
        self.assertEqual(self.call("Bash", {"command": "python3 tools/gen.py"}, self.part(), post={}), ("", "no code written"))


class Stages(Fixture):
    def prompt(self, tp, sid="s1", text="Your prompt is printed by ..."):
        return gate.prompt({"hook_event_name": "UserPromptSubmit", "session_id": sid, "transcript_path": tp,
                            "prompt": text, "cwd": self.root}, self.root)

    def test_a_parts_first_prompt_gets_the_stage1_brief_once(self):
        tp = self.part()
        b = self.prompt(tp)
        self.assertIn("STAGE 1 (Survey), step %s" % PID, b)
        self.assertIn("kit.py audit %s --save" % PID, b)
        self.assertEqual(self.prompt(tp), "", "once a session")
        self.assertEqual(self.prompt(self.transcript("fix the typo"), sid="s2"), "", "not a part: nothing")

    def test_a_web_parts_brief_comes_from_its_first_prompt_when_the_transcript_is_empty(self):
        tp = os.path.join(self.root, "empty.jsonl")
        open(tp, "w").close()
        b = self.prompt(tp, text="Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post p-web`: run it.")
        self.assertIn("step p-web", b)

    def post_tool(self, cmd, out, sid="s1", read=None):
        data = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
                "tool_response": {"stdout": out}, "session_id": sid, "cwd": self.root}
        return gate.post_tool(data, self.root, read=read or (lambda r, p: None))

    def test_stage2_guide_once_after_a_passed_audit_save(self):
        cmd = "python3 -I .kit/kit.py audit %s --save" % PID
        self.assertEqual(self.post_tool(cmd, "audit refused:\n  no test"), "")
        g = self.post_tool(cmd, "audit: on post %s (3 hits: ...). Code edits are open." % PID)
        self.assertEqual(len(g.splitlines()), 5, g)
        self.assertIn("STAGE 2 (Build), step %s" % PID, g)
        self.assertEqual(self.post_tool(cmd, "audit: on post %s (3 hits)" % PID), "", "once")
        self.assertEqual(self.post_tool("python3 -I .kit/kit.py audit %s --query x" % PID, "audit: 3 hits", sid="s3"), "")

    def test_agy_sends_no_output_the_post_says(self):
        cmd = "python3 -I .kit/kit.py audit %s --save" % PID
        self.assertEqual(self.post_tool(cmd, "", sid="a1", read=lambda r, p: {}), "")
        self.assertIn("STAGE 2", self.post_tool(cmd, "", sid="a2", read=lambda r, p: AUDITED))

    def test_a_resume_stamps_the_brief_mcp_board_reply_reads(self):
        self.post_tool("python3 -I .kit/kit.py resume --role orchestrator", "# Resume")
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".kit", "run", "brief", "last")))


class Hook(unittest.TestCase):
    """The scripted part session, end to end through the hook entry (`python3 -I .kit/hook.py <rt> <Event>`), on each
    runtime: refused at the first edit, allowed after the audit is on the post."""

    def run_hook(self, root, rt, ev, data, env):
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hook.py"), rt, ev], input=json.dumps(data),
                              capture_output=True, text=True, env=env, cwd=root, timeout=60)

    def test_a_scripted_part_is_refused_then_allowed_on_each_runtime(self):
        need_gate(self)
        root = tempfile.mkdtemp(prefix="stage-hook-")
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, ".kit"))
        board = os.path.join(root, "post.json")
        cli = ("import json, sys\nd = json.load(open(%r))\nprint(json.dumps({'data': d}))\n" % board)
        with open(os.path.join(root, ".kit", "board_cli.py"), "w") as fh:
            fh.write(cli)
        tp = os.path.join(root, "t.jsonl")
        with open(tp, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content":
                     "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it." % PID}}) + "\n")
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_POST", "KIT_RUN_DIR")}
        env.update(KIT_ACTIVITY="0", KIT_NO_LEDGER="1", CLAUDE_PROJECT_DIR=root)
        for rt in ("web", "cli", "agy"):
            with open(board, "w") as fh:
                json.dump({}, fh)
            sid = "hook-%s-%s" % (rt, uuid.uuid4().hex[:6])
            if rt == "agy":
                data = {"hookEventName": "PreToolUse", "conversationId": sid, "transcriptPath": tp, "cwd": root,
                        "toolCall": {"name": "edit_file", "args": {"TargetFile": os.path.join(root, "app.py")}}}
            else:
                data = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "session_id": sid, "cwd": root,
                        "transcript_path": tp, "tool_input": {"file_path": os.path.join(root, "app.py")}}
            r = self.run_hook(root, rt, "PreToolUse", data, env)
            if rt == "agy":
                out = json.loads(r.stdout.strip().splitlines()[-1])
                self.assertEqual(out.get("decision"), "deny", r.stdout + r.stderr)
                self.assertIn("kit.py audit %s --save" % PID, out.get("reason", ""))
            else:
                self.assertEqual(r.returncode, 2, rt + r.stdout + r.stderr)
                self.assertIn("kit.py audit %s --save" % PID, r.stderr)
            with open(board, "w") as fh:
                json.dump(AUDITED, fh)
            r = self.run_hook(root, rt, "PreToolUse", data, env)
            self.assertEqual(r.returncode, 0, rt + r.stdout + r.stderr)
            self.assertNotIn("NOT YET", r.stdout + r.stderr, rt)

    def test_the_gate_is_wired_in_every_runtime(self):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        import hook
        for rt in ("web", "cli"):
            for t in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"):
                self.assertIn(t, [x for r in hook.rows(rt, "PreToolUse") if r[2] == "stage_gate.py" for x in r[1].split("|")])
        self.assertTrue(any(r[2] == "stage_gate.py" and r[3] for r in hook.rows("agy", "PreToolUse")), "a guard on agy")
        for rt, evs in (("web", ("SessionStart", "UserPromptSubmit", "PostToolUse")),
                        ("agy", ("SessionStart", "PreInvocation", "PostInvocation", "PostToolUse"))):
            for ev in evs:
                self.assertTrue(any(r[2] == "stage_gate.py" for r in hook.rows(rt, ev)), (rt, ev))


if __name__ == "__main__":
    unittest.main()
