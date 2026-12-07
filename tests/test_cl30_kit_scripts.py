#!/usr/bin/env python3
"""CL30: every agent uses the kit's scripts, enforced by hooks (Harmonize docs/KIT-SCRIPTS.md § Gaps, 3138c3f8).

One test class per gap of the prompt, each red on kit main a7ce380 and green after:
  1. the kit guard holds parts and the clerk too: no raw ArtifactData board write where a kit command exists;
  2. a reply to the owner needs a fresh `kit.py resume` whatever the tool (ArtifactData, any board_cli write);
  3. pull + load before resume and the reads; push + sent after local writes (reminder, Stop check, task-train hint);
  4. orchestrator guard holes: tagged launches checked, `kit.py launch` required, its --session-id half reminded;
  5. agy: the board-kit MCP tools obey the brief guard (board_resume stamps, board_reply checks);
  6. the cards reminder (observe.py's cards part since P2.4) is registered (CLI set, and an --update wires a present unwired kit guard);
  7. CLAUDE_CODE_ENABLE_TODO_TOOLS: the web set carries task_sync.py, so the installer sets it;
  8. `artifact push` refuses a copy that was never loaded (CL28's open item).
python3 -m unittest tests.test_cl30_kit_scripts -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "kit" / "hooks"
GUARD = HOOKS / "guard.py"
BOARD_GUARD = HOOKS / "observe.py"      # P2.4: kit_board_guard.py is observe.py's records part
WEB = {"KIT_PLATFORM": "web", "KIT_HOOK_RUNTIME": "web"}   # a web launch (77b37ba0: the guard acts only where Artifact steps run)
BRIEF = HOOKS / "kit_brief_guard.py"
TASK_TRAIN = HOOKS / "task_sync.py"
ART = "https://claude.ai/artifact/X"
CS = "mcp__claude-code-remote__create_session"
WEB = {"KIT_PLATFORM": "web"}   # the Artifact steps are the web's alone (CL51); the test run strips the web markers


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# CL83: the board guard's launch halves are web's alone (PLATFORM_RULES['artifact_steps']); the test runner strips the
# session's own markers (CLAUDE_CODE_REMOTE), so a test of them says its platform instead of borrowing the session's
WEB = {"KIT_PLATFORM": "web"}


def run_hook(hook, proj, data, role=None, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "HARMONIZE_ROLE", "KIT_PROJECT_DIR")}
    env["CLAUDE_PROJECT_DIR"] = str(proj)
    env["TMPDIR"] = str(proj)          # P2.4: observe.py's other parts (cards, signal) keep their marks in the temp dir
    if role:
        env["KIT_ROLE"] = role
    env.update(env_extra or {})
    data = dict({"session_id": "s-" + uuid.uuid4().hex, "cwd": str(proj)}, **data)
    r = subprocess.run([sys.executable, "-I", str(hook)], input=json.dumps(data), capture_output=True, text=True,
                       env=env, timeout=60)
    return r.returncode, r.stdout, r.stderr


def project(artifact=True):
    p = Path(tempfile.mkdtemp(prefix="cl30-"))
    (p / ".kit").mkdir()
    cfg = {"project": "P", "board_url": "http://127.0.0.1:8765", "kit": {"runtime": "local"}}
    if artifact:
        cfg["kit"]["artifact"] = {"url": ART, "prefix": ""}
    (p / ".kit" / "config.json").write_text(json.dumps(cfg))
    return p


class Gap1PartsAndClerk(unittest.TestCase):
    """The guard used to hold the orchestrator alone; a part or the clerk wrote posts and comments by hand."""

    def setUp(self):
        self.p = project()

    def pre(self, ti, role="part", **kw):
        return run_hook(GUARD, self.p, {"hook_event_name": "PreToolUse", "tool_name": "ArtifactData", "tool_input": ti},
                        role=role, **kw)

    def test_what_has_no_kit_command_passes(self):
        out = str(self.p / ".kit" / "run" / "artifact" / "out" / "docs" / "0000.json")
        # CL72: a batch passes only when it is the one the kit printed (tests/test_cl72_one_way.py), a raw `get` never
        for ti in ({"action": "set", "collection": "typing", "doc_id": "cl30-x", "data": {"on": True}},
                   # the clerk's marks: read / waiting note on the owner's comment, the orchestrator's new session id
                   {"action": "update", "collection": "comments", "doc_id": "c1", "data": {"read": True, "read_at": "t"}},
                   {"action": "update", "collection": "comments", "doc_id": "c1", "data": {"waiting_note": "n"}},
                   {"action": "update", "collection": "posts", "doc_id": "_orchestrator",
                    "data": {"session_id": "s", "started_by": "clerk", "started_at": "t"}}):
            self.assertEqual(self.pre(ti, role="clerk")[0], 0, ti)

    def test_a_raw_dump_by_a_part_is_refused(self):
        rc, _, err = self.pre({"action": "list", "collection": "posts", "query": {"limit": 1000}})
        self.assertEqual(rc, 2)
        self.assertIn("out_dir", err)                    # CL91: the one board rule

    def test_subagents_and_the_owner_pass(self):
        ti = {"action": "set", "collection": "posts", "doc_id": "x", "data": {}}
        self.assertEqual(run_hook(GUARD, self.p, {"hook_event_name": "PreToolUse", "tool_name": "ArtifactData",
                                                  "tool_input": ti, "agent_id": "a1"}, role="part")[0], 0)
        self.assertEqual(self.pre(ti, role="owner")[0], 0)


class Gap2ReplyNeedsAFreshResume(unittest.TestCase):
    def setUp(self):
        self.p = project()

    def test_the_web_set_matches_artifact_replies(self):
        inst = load("install_cl30_g2", ROOT / "install.py")
        pre = [m for ev, m, f in inst.CLAUDE_SETTINGS if ev == "PreToolUse" and f == "kit_brief_guard.py"]
        self.assertTrue(pre and "ArtifactData" in pre[0])

    def test_a_reply_written_with_board_cli_set_is_a_reply(self):
        for cmd in ("python3 -I .kit/board_cli.py set comments c7 --data '{\"post_id\":\"p\",\"reply_to\":\"c1\",\"text\":\"ok\"}'",
                    "python3 -I .kit/board_cli.py batch --file w.json --reply-to c1",
                    "python3 -I .kit/board_cli.py reply p --text ok"):
            rc, _, err = run_hook(BRIEF, self.p, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                  "tool_input": {"command": cmd}}, role="orchestrator")
            self.assertEqual(rc, 2, cmd)
            self.assertIn("kit.py resume", err)

    def test_an_artifact_str_replace_of_a_reply(self):
        rc, _, _ = run_hook(BRIEF, self.p, {"hook_event_name": "PreToolUse", "tool_name": "ArtifactData", "tool_input": {
            "action": "set", "collection": "comments", "doc_id": "r", "data": {"reply_to": "c1", "text": "x"}}},
            role="orchestrator")
        self.assertEqual(rc, 2)

    def test_an_update_into_a_present_runtime_widens_the_brief_guard_to_artifact_replies(self):
        t = Path(tempfile.mkdtemp(prefix="cl30-inst-")) / "proj"
        t.mkdir()
        subprocess.run(["git", "init", "-q", str(t)], check=True)
        env = dict(os.environ, KIT_NO_FUNNEL="1", XDG_CONFIG_HOME=tempfile.mkdtemp())
        r = subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), str(t), "--no-cmd", "--quick", "--project",
                            "Proj", "--runtime", "agy", "--cli", "agy"], capture_output=True, text=True, env=env, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cl = t / ".claude" / "hooks" / "kit"
        cl.mkdir(parents=True)
        for h in ("kit_config.py", "kit_brief_guard.py", "guard.py", "guard_rules.py", "observe.py", "observe_rules.py",
                  "task_sync.py", "sessions.py", "save_on_stop.py"):
            (cl / h).write_bytes((HOOKS / h).read_bytes())
        cmd = 'python3 -I "$CLAUDE_PROJECT_DIR/.claude/hooks/kit/%s"'
        # Harmonize's settings.json on 3138c3f8: the brief guard on Bash only, the cards reminder nowhere, no env
        harm = {"hooks": {
            "PreToolUse": [{"matcher": "ArtifactData|mcp__claude-code-remote__create_session",
                            "hooks": [{"type": "command", "command": cmd % "guard.py"}]},
                           {"matcher": "Bash", "hooks": [{"type": "command", "command": cmd % "kit_brief_guard.py"}]}],
            "PostToolUse": [{"matcher": "TaskCreate|TaskUpdate", "hooks": [{"type": "command", "command": cmd % "task_sync.py"}]},
                            {"matcher": "Bash", "hooks": [{"type": "command", "command": cmd % "kit_brief_guard.py"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        st = t / ".claude" / "settings.json"
        st.write_text(json.dumps(harm))
        r = subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), str(t), "--no-cmd", "--update"],
                           capture_output=True, text=True, env=env, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = json.loads(st.read_text())
        brief = [g["matcher"] for g in s["hooks"]["PreToolUse"] if any("kit_brief_guard" in h["command"] for h in g["hooks"])]
        self.assertEqual(len(brief), 1, brief)                                   # widened, not doubled
        self.assertIn("ArtifactData", brief[0])
        self.assertIn("Bash", brief[0])
        # gap 6: the cards reminder, present and unwired, is wired; gap 7: the task tools are on
        cmds = [h["command"] for ev in s["hooks"].values() for g in ev for h in g["hooks"]]
        self.assertTrue(any("observe.py" in c for c in cmds), cmds)   # P2.4: the reminder is a part of observe.py
        self.assertEqual((s.get("env") or {}).get("CLAUDE_CODE_ENABLE_TODO_TOOLS"), "1")
        self.assertIn({"hooks": [{"type": "command", "command": "echo mine"}]}, s["hooks"]["Stop"])
        self.assertFalse(any("save_on_stop.py" in c for c in cmds), "Harmonize's own hand-over stays the only one")


class Gap3FreshCopyAndSentChanges(unittest.TestCase):
    def setUp(self):
        from unittest import mock                        # CL51: the STALE gate and the push are the web's
        e = mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"})
        e.start()
        self.addCleanup(e.stop)
        self.p = project()
        self.art = self.p / ".kit" / "run" / "artifact"

    def kit_env(self):
        env = dict(os.environ, KIT_ARTIFACT_DIR=str(self.art), KIT_ARTIFACT_URL=ART, KIT_ARTIFACT_PREFIX="")
        env.pop("KIT_STALE_OK", None)
        return env

    def test_resume_refuses_a_copy_never_loaded_or_stale(self):
        cfg = self.p / ".kit" / "config.json"
        for cmd in (["resume"], ["post", "x"], ["open"], ["train", "cli"]):
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "--config", str(cfg)] + cmd,
                               capture_output=True, text=True, env=self.kit_env(), timeout=60)
            self.assertEqual(r.returncode, 3, cmd)
            self.assertIn("READ FIRST", r.stdout + r.stderr)        # CL91: the one filtered read, to files
            self.assertIn('"out_dir"', r.stdout)
        self.art.mkdir(parents=True, exist_ok=True)
        (self.art / "seen.json").write_text(json.dumps({"read_at": time.time() - 3600, "versions": {}}))
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "--config", str(cfg), "resume"],
                           capture_output=True, text=True, env=self.kit_env(), timeout=60)
        self.assertEqual(r.returncode, 3)
        self.assertIn("60 min", r.stdout + r.stderr)

    def test_a_fresh_copy_passes_the_gate(self):
        k = load("kit_cl30_g3", ROOT / "scripts" / "kit.py")
        prev_stale = os.environ.pop("KIT_STALE_OK", None)
        if prev_stale is not None:
            self.addCleanup(os.environ.__setitem__, "KIT_STALE_OK", prev_stale)
        os.environ.update(KIT_ARTIFACT_DIR=str(self.art), KIT_ARTIFACT_URL=ART)
        self.addCleanup(os.environ.pop, "KIT_ARTIFACT_DIR", None)
        self.addCleanup(os.environ.pop, "KIT_ARTIFACT_URL", None)
        self.assertIn("not read in this container", k.stale_copy())
        self.art.mkdir(parents=True, exist_ok=True)
        (self.art / "seen.json").write_text(json.dumps({"read_at": time.time(), "versions": {}}))
        self.assertEqual(k.stale_copy(), "")

    def half_launch(self):
        d = self.p / ".kit" / "run" / "launch"
        d.mkdir(parents=True, exist_ok=True)
        (d / "cl30-x.json").write_text(json.dumps({"prompt": "p", "at": time.time(), "called": True, "session_id": "session_01X"}))

class Gap4OrchestratorHoles(unittest.TestCase):
    def setUp(self):
        self.p = project()

    def cs(self, ti):
        return run_hook(GUARD, self.p, {"hook_event_name": "PreToolUse", "tool_name": CS, "tool_input": ti}, role="orchestrator")

    def test_a_tag_no_longer_lets_an_inline_prompt_through(self):
        for tag in ("orchestrator", "board-clerk", "review"):
            rc, _, err = self.cs({"prompt": "Do whatever: " + "x" * 50, "tags": [tag]})
            self.assertEqual(rc, 2, tag)
        for ti in ({"prompt": "Read .kit/claude-cli/orchestrator.md and start as the orchestrator for this repository: "
                              "you are orchestrator 53.", "tags": ["orchestrator"]},
                   {"prompt": "Your prompt is .kit/claude-cli/clerk.md: read it and follow it.", "tags": ["board-clerk"]},
                   {"prompt": "Your prompt is .kit/run/review-cl30.md: read it and do it.", "tags": ["review"]}):
            self.assertEqual(self.cs(ti)[0], 0, ti)

    def test_a_part_starts_only_through_kit_launch(self):
        ti = {"prompt": "Your prompt is docs/prompts/cl30-x.md: read it and do it."}
        rc, _, err = self.cs(ti)
        self.assertEqual(rc, 2)
        self.assertIn("kit.py launch cl30-x", err)
        d = self.p / ".kit" / "run" / "launch"
        d.mkdir(parents=True)
        (d / "cl30-x.json").write_text(json.dumps({"prompt": ti["prompt"], "at": time.time()}))
        self.assertEqual(self.cs(ti)[0], 0)

    def test_after_create_session_the_second_half_is_named(self):
        d = self.p / ".kit" / "run" / "launch"
        d.mkdir(parents=True)
        (d / "cl30-x.json").write_text(json.dumps({"prompt": "Your prompt is docs/prompts/cl30-x.md: read it and do it.",
                                                   "at": time.time()}))
        rc, out, _ = run_hook(BOARD_GUARD, self.p, {"hook_event_name": "PostToolUse", "tool_name": CS, "tool_input": {
            "prompt": "Your prompt is docs/prompts/cl30-x.md: read it and do it."},
            "tool_response": {"session_id": "session_01NEW"}}, role="orchestrator", env_extra=WEB)
        self.assertIn("kit.py launch cl30-x --session-id session_01NEW", out)
        # CL91: the CL30 Stop check is gone with the sync layer: a stop is never blocked by this hook
        rc, out, _ = run_hook(BOARD_GUARD, self.p, {"hook_event_name": "Stop", "stop_hook_active": False}, role="orchestrator",
                              env_extra=WEB)
        self.assertEqual(out.strip(), "")

    def test_kit_launch_on_the_web_leaves_the_mark_the_guard_reads(self):
        k = load("kit_cl30_g4", ROOT / "scripts" / "kit.py")
        k.ROOT = str(self.p)
        k.launch_mark("cl30-x", "Your prompt is docs/prompts/cl30-x.md: read it and do it.")
        self.assertTrue((self.p / ".kit" / "run" / "launch" / "cl30-x.json").is_file())
        k.launch_mark("cl30-x", None)
        self.assertFalse((self.p / ".kit" / "run" / "launch" / "cl30-x.json").exists())


class Gap5AgyMcp(unittest.TestCase):
    def test_board_reply_needs_a_fresh_board_resume(self):
        p = project(artifact=False)
        mcp = load("mcp_cl30", ROOT / "kit" / "board" / "mcp_stdio.py")
        srv = mcp.MCPServer(str(p))
        calls = []
        srv._run_py = lambda script, args: (calls.append(args) or (True, "ok"))
        ok, msg = srv.call_tool("board_reply", {"post_id": "x", "text": "hi", "sender": "orchestrator"})
        self.assertFalse(ok)
        self.assertIn("board_resume", msg)
        self.assertEqual(calls, [])
        self.assertTrue(srv.call_tool("board_resume", {})[0])
        self.assertTrue((p / ".kit" / "run" / "brief" / "last").is_file())
        self.assertTrue(srv.call_tool("board_reply", {"post_id": "x", "text": "hi", "sender": "orchestrator"})[0])
        # a part's reply on its own post is not the orchestrator's
        q = project(artifact=False)
        srv2 = mcp.MCPServer(str(q))
        srv2._run_py = lambda script, args: (True, "ok")
        self.assertTrue(srv2.call_tool("board_reply", {"post_id": "x", "text": "hi", "sender": "CL30"})[0])


class Gap6And7Registration(unittest.TestCase):
    def test_the_sets(self):
        inst = load("install_cl30_g6", ROOT / "install.py")
        # P2.4: the cards reminder and the board records are parts of observe.py, wired everywhere; the reminder runs
        # only on the web (the CLI's board server builds the cards), the records on the web and the CLI
        obs = load("observe_rules_cl30_g6", HOOKS / "observe_rules.py")
        on = {f.__name__: set(r) for ev in obs.ROUTES.values() for f, r in ev}
        self.assertEqual(on["cards_main"], {"web"})
        self.assertEqual(on["records_main"], {"web", "cli"})
        self.assertIn("task_sync.py", [f for _, _, f in inst.CLAUDE_SETTINGS])
        for spec in (inst.CLAUDE_SETTINGS, inst.CLAUDE_CLI_SETTINGS):
            self.assertIn("observe.py", [f for _, _, f in spec])
        self.assertIn("observe.py", inst.HOOKS)

    def test_the_reminder_finds_the_orchestrator_by_its_first_prompt(self):
        p = project()
        tp = p / "t.jsonl"
        tp.write_text(json.dumps({"type": "user", "message": {"content": "Read .kit/claude-cli/orchestrator.md and start "
                                                                         "as the orchestrator"}}) + "\n")
        env = {"CLAUDE_CODE_SESSION_ID": "none-" + uuid.uuid4().hex, "KIT_HOOK_RUNTIME": "web"}
        rc, out, _ = run_hook(HOOKS / "observe.py", p, {"hook_event_name": "UserPromptSubmit",
                                                                   "prompt": "Done. Check post cl30-x.",
                                                                   "transcript_path": str(tp)}, env_extra=env)
        self.assertIn("kit-cards", out)


if __name__ == "__main__":
    unittest.main()
