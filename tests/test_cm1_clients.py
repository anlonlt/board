"""CM1: agent-hub's clients are capability profiles; install writes the kit's MCP entry for those present; every recorded
call runs with no prompt in acceptEdits; a Done never goes to @parent."""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
from kitcore import platform as P  # noqa: E402
from kitcore import mcp_entry as M  # noqa: E402
from kitcore import allow_audit as A  # noqa: E402

ALLOW = next(ast.literal_eval(n.value) for n in ast.parse((ROOT / "install.py").read_text()).body
             if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ALLOW_RULES")


def install(t, home, *args):
    env = dict(os.environ, KIT_NO_FUNNEL="1", HOME=str(home))
    return subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), str(t), "--no-cmd", "--no-survey", "cm1 test",
                           *args], capture_output=True, text=True, env=env, timeout=600, stdin=subprocess.DEVNULL)


def files(t):
    out = set()
    for d, _, fs in os.walk(t):
        if "/.git" in d + "/" and (d.endswith("/.git") or "/.git/" in d):
            continue
        for f in fs:
            out.add(os.path.relpath(os.path.join(d, f), t))
    return out


class Profiles(unittest.TestCase):
    def test_I1_every_client_states_its_format_and_the_rest_is_unknown(self):
        self.assertEqual(len(P.CLIENTS), 36)
        fmts = [v[4] for v in P.CLIENTS.values()]
        self.assertEqual(fmts.count("json-mcpServers"), 23)        # the page: "Standard json-mcpServers (23 Clients)"
        codex = P.client_caps("codex")
        self.assertEqual(codex["mcp_format"], "toml-codex")
        self.assertIn("hooks", codex["unknown"])
        self.assertEqual(codex["hooks"], P.PLATFORM_PROFILES["generic"]["hooks"])   # generic's, never guessed
        self.assertEqual(P.client_caps("cursor").get("hooks_stated"), "path")

    def test_stress_I1_a_client_marker_never_detects_another(self):
        with tempfile.TemporaryDirectory() as h:
            os.makedirs(os.path.join(h, ".gemini"))                          # neither Gemini CLI's file nor agy's folder
            self.assertEqual(P.detect_clients(home=h), [])
            open(os.path.join(h, ".gemini", "settings.json"), "w").close()
            self.assertEqual([c for c, _ in P.detect_clients(home=h)], ["gemini-cli"])
            os.makedirs(os.path.join(h, ".aws"))                             # Amazon Q is ~/.aws/amazonq, not ~/.aws
            self.assertEqual([c for c, _ in P.detect_clients(home=h)], ["gemini-cli"])
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as proj:
            open(os.path.join(proj, ".mcp.json"), "w").close()               # Claude Code's and CodeBuddy's: names neither
            self.assertEqual(P.detect_clients(home=h, project=proj), [])
            os.makedirs(os.path.join(proj, ".cursor"))
            self.assertEqual([c for c, _ in P.detect_clients(home=h, project=proj)], ["cursor"])


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        b = Path(self.tmp.name)
        self.t, self.bare, self.home, self.empty = b / "t", b / "bare", b / "home", b / "empty"
        for d in (self.t, self.bare, self.home / ".codex", self.empty):
            d.mkdir(parents=True)
        for d in (self.t, self.bare):
            subprocess.run(["git", "init", "-q", str(d)], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_I2_codex_only_fixture_writes_codex_entry_and_nothing_else(self):
        r = install(self.t, self.home, "--clients", "auto")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r0 = install(self.bare, self.empty, "--clients", "auto")
        self.assertEqual(r0.returncode, 0, r0.stdout + r0.stderr)
        self.assertEqual(files(self.t) - files(self.bare), {".codex/config.toml"}, r.stdout)
        toml = (self.t / ".codex" / "config.toml").read_text()
        self.assertIn('[mcp_servers.board-kit]\ncommand = "python3"\nargs = ["-I", ".kit/mcp_stdio.py", "--root", "."]', toml)
        self.assertIn(".codex/config.toml: board-kit MCP server merged in (Codex CLI / IDE, ~/.codex", r.stdout)
        again = install(self.t, self.home, "--update", "--clients", "auto")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual((self.t / ".codex" / "config.toml").read_text(), toml)       # a second install changes nothing

    def test_stress_I2_its_own_servers_are_kept_and_a_temp_target_reads_no_home(self):
        cfg = self.t / ".codex" / "config.toml"
        cfg.parent.mkdir()
        mine = 'model = "o5"\n\n[mcp_servers.mine]\ncommand = "mine"\n\n[mcp_servers.board-kit]\ncommand = "old"\n\n[other]\nx = 1\n'
        cfg.write_text(mine)
        r = install(self.t, self.home, "--clients", "codex")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = cfg.read_text()
        self.assertIn('[mcp_servers.mine]\ncommand = "mine"', out)
        self.assertIn("[other]\nx = 1", out)
        self.assertEqual(out.count("[mcp_servers.board-kit]"), 1)
        self.assertNotIn('command = "old"', out)
        r = install(self.bare, self.home)                                     # no --clients, under the temp folder
        self.assertFalse((self.bare / ".codex").exists(), r.stdout)

    def test_stress_I2_every_format_merges_once_and_a_rerun_changes_nothing(self):
        for fmt in sorted({v[4] for v in P.CLIENTS.values()} - {"remote-mcp", "yaml-goose", "yaml-hermes"}):
            with self.subTest(fmt):
                mine = ('[[mcp_servers]]\nname = "mine"\ncommand = "x"\n' if fmt == "toml-vibe" else
                        '[mcp_servers.mine]\ncommand = "x"\n' if fmt.startswith("toml") else "")
                once = M.render(fmt, mine)
                self.assertEqual(M.render(fmt, once), once)
                self.assertEqual(once.count(M.NAME), 1)
                if mine:
                    self.assertTrue(once.startswith(mine), once)

    def test_I3_user_scoped_and_manual_clients_are_named_with_why(self):
        log = []
        M.write_clients(str(self.t), [("windsurf", "~/.codeium/windsurf"), ("chatgpt", "named"), ("claude", "~/.claude")],
                        False, log)
        self.assertEqual(len(log), 3, log)
        self.assertIn("NOT written: it reads only a user-scoped file (~/.codeium/windsurf/mcp_config.json)", log[0])
        self.assertIn("NOT written: a manual HTTPS connector", log[1])
        self.assertIn("the kit's own runtime there", log[2])
        self.assertEqual(files(self.t) - {f for f in files(self.t) if f.startswith(".git")}, set())

    def test_stress_I3_a_file_it_cannot_read_safely_is_refused_never_rewritten(self):
        kilo = self.t / "kilo.jsonc"
        kilo.write_text('{ // mine\n "mcp": {} }\n')
        log = []
        self.assertEqual(M.write_clients(str(self.t), [("kilo-code", "x")], False, log), [])
        self.assertIn("NOT written: kilo.jsonc is not plain JSON", log[0])
        self.assertEqual(kilo.read_text(), '{ // mine\n "mcp": {} }\n')
        every = [(cid, "x") for cid in P.CLIENTS]
        log = []
        wrote = M.write_clients(str(self.bare), every, False, log)
        # 26 of 36 get the entry: 27 have a project file, Claude Code is reached by its hooks; Trae and Trae CN share one
        self.assertEqual(sum(1 for cid in P.CLIENTS if P.client_project_file(cid)
                             and P.CLIENT_RULES["mcp_entry"][cid] != "none"), 26)
        self.assertEqual(len(wrote), 25, log)
        self.assertEqual(sum("NOT written" in x for x in log), 9, log)
        for rel in wrote:
            text = (self.bare / rel).read_text()
            self.assertIn(".kit/mcp_stdio.py", text, rel)
            if rel.endswith((".json", ".jsonc")):
                json.loads(text)


class Permissions(unittest.TestCase):
    MEASURED = json.loads((ROOT / "tests" / "fixtures" / "cm1_calls.json").read_text())

    def test_I4_every_recorded_call_runs_with_no_prompt_after_install(self):
        self.assertGreaterEqual(len(self.MEASURED["tools"]), 60)
        self.assertGreaterEqual(len(self.MEASURED["commands"]), 300)
        self.assertEqual(A.prompted(self.MEASURED, ALLOW), [])

    def test_stress_I4_the_matcher_still_prompts_for_what_no_rule_names(self):
        bare = ("Bash(python3 -I .kit/kit.py:*)",)
        left = A.prompted(self.MEASURED, bare)
        self.assertIn(("command", "grep x", self.MEASURED["commands"]["grep x"]), left)
        self.assertTrue(any(k == "tool" and c == "Agent" for k, c, _ in left))
        self.assertFalse(A.allowed("Bash(git push origin:*)", "Bash", "git push --force x"))
        self.assertFalse(A.allowed("Bash(git:*)", "Bash", "gitk x"))          # a prefix stops at the word
        self.assertTrue(A.allowed("Bash(python3 tests/:*)", "Bash", "python3 tests/test_x.py"))
        self.assertTrue(A.allowed("mcp__claude-code-remote", "mcp__claude-code-remote__send_message"))
        self.assertFalse(A.allowed("mcp__claude-code-remote", "mcp__claude-code-remotex__send_message"))
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as t:
            subprocess.run(["git", "init", "-q", t], check=True)
            r = install(t, h)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            allow = json.loads((Path(t) / ".claude" / "settings.json").read_text())["permissions"]["allow"]
            self.assertEqual(A.prompted(self.MEASURED, allow), [])


def guard_send(to, msg):
    """The guard's answer to a send, as the agy form prints it (a deny's reason, or nothing)."""
    import contextlib
    import io
    import guard_rules
    data = {"tool_name": "mcp__claude-code-remote__send_message", "tool_input": {"session_id": to, "message": msg},
            "session_id": "s1", "cwd": tempfile.gettempdir()}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        guard_rules.send_main(data, False)
    return buf.getvalue()


class Parent(unittest.TestCase):
    def test_I5_a_done_to_parent_is_refused_and_resume_says_why(self):
        out = guard_send("@parent", "Done. Check post cm1-x.")
        self.assertIn("REFUSED: a Done to `@parent`", out)
        self.assertEqual(P.PLATFORM_RULES["parent_address"]["web"], "creator")
        from kitcore import sessions
        lines = sessions.report_lines("cm1-x", {"orchestrator": "session_B", "orchestrator_device": "web"})
        joined = "\n".join(lines)
        if P.rule("parent_address") == "creator":
            self.assertIn("Never `@parent`", joined)
            self.assertIn("`session_B` owns your step now", joined)
        else:
            self.assertNotIn("@parent", joined)

    def test_stress_I5_a_done_to_the_owner_or_another_message_to_parent_passes(self):
        self.assertNotIn("REFUSED: a Done to `@parent`", guard_send("session_B", "Done. Check post cm1-x."))
        self.assertNotIn("REFUSED: a Done to `@parent`", guard_send("@parent", "Blocked: see post cm1-x."))
        self.assertEqual({pl for pl, v in P.PLATFORM_RULES["parent_address"].items() if v == "creator"}, {"web"})


if __name__ == "__main__":
    unittest.main()
