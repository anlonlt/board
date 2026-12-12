#!/usr/bin/env python3
"""R5: Every rule that differs by platform says where it applies, checked by a test.

Verifies:
  1. `_platform()` is the one answer to "where does this session run" (web, cli, agy, arena, generic),
     detected from environment and parent process (faked as in a real agy run) and NEVER inferred from config.
  2. `PLATFORM_RULES` declares every platform-dependent rule across all 5 platforms; `_rule()` refuses unknown rows,
     hook.TABLE agrees with the table (cards reminder only where cards == "agent", etc.), and an AST audit of
     scripts/kit.py refuses any ad-hoc platform check outside the table.
  3. `resume`, `done`, `launch` and `step_new` run under all 5 platforms (with an Artifact URL and consumers in config)
     and match `PLATFORM_RULES` on every row.
  4. All part and orchestrator guide templates state that a change made for one platform names its row in PLATFORM_RULES.

Run via: python3 -m unittest tests.test_platform_matrix -v
"""
import ast
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
KIT_PATH = ROOT / "scripts" / "kit.py"

sys.path.insert(0, str(ROOT / "tests"))
from test_launch import POST, TRAINS, Base, make_repo  # noqa: E402
from test_handoff import TOKEN  # noqa: E402

PLATFORM_ENV_VARS = (
    "KIT_PLATFORM", "KIT_CLI", "KIT_EMBED_PREVIEW", "LMARENA", "ARENA_SANDBOX",
    "CLAUDE_CODE_REMOTE", "CLAUDE_CODE_REMOTE_SESSION_ID",
    "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_PROJECT_DIR",
    "AGY_PID", "ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID",
    "ANTIGRAVITY_AGENTAPI_EXE", "ANTIGRAVITY_APP_DATA_DIR",
    "KIT_STALE_OK", "KIT_ARTIFACT_ON_COMPUTER", "KIT_ARTIFACT_RECONCILE_LOCAL",
    "KIT_HOST", "AGY_WEB", "AGY_REMOTE", "KIT_REMOTE", "JULES_SESSION_ID", "CODEX_CLOUD_TASK_ID",   # PL1: host probe
)

# Realistic environment + parent process ("_ancestor") fixtures for each platform.
# `agy` fakes a real agy run: ANTIGRAVITY_AGENT=1 + ANTIGRAVITY_CONVERSATION_ID + parent process `agy` (no AGY_PID).
PLATFORM_FIXTURES = {
    "web": ({"CLAUDE_CODE_REMOTE": "true", "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_web01"}, None),
    "cli": ({"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "cli-sess-01", "KIT_DEVICE": "dev-box"}, "claude"),
    "agy": ({"ANTIGRAVITY_AGENT": "1", "ANTIGRAVITY_CONVERSATION_ID": "agy-conv-01", "KIT_DEVICE": "dev-box"}, "agy"),
    # PL1: a cloud VM with no runtime the kit knows (Jules, Codex cloud)
    "cloud": ({"JULES_SESSION_ID": "jules-01"}, None),
    # P3.4e: Antigravity Web (a cloud devbox): agy's own markers, on a host that is a cloud VM
    "agy_web": ({"ANTIGRAVITY_AGENT": "1", "AGY_WEB": "1"}, None),
    "arena": ({"KIT_EMBED_PREVIEW": "1"}, None),
    "generic": ({}, None),
}

ART = {"url": "https://claude.ai/artifact/TEST", "prefix": "repos/board/"}

# Functions allowed to read raw platform env vars or inspect _platform() directly in scripts/kit.py.
# Any OTHER function branching on a platform env var, _is_web(), _active_cli(), _ancestor(), or `_platform() == "..."`
# must instead declare a row in PLATFORM_RULES and read it through _rule(...).
RAW_ENV_ALLOWLIST = {
    "_platform", "_norm_platform", "_truthy_env", "_ancestor", "_is_web", "_active_cli", "_rule", "_runtime_label",
    "whoami", "checkout_fresh_once", "_usage_self", "main",
}
DIRECT_PLATFORM_ALLOWLIST = {
    "_platform", "_is_web", "_active_cli", "_rule", "_launcher", "my_device", "held_lines", "_runtime_label",
}
GUARDED_ENV_KEYS = {
    "CLAUDE_CODE_REMOTE", "CLAUDECODE", "AGY_PID",
    "ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID",
    "KIT_PLATFORM", "KIT_EMBED_PREVIEW", "LMARENA", "ARENA_SANDBOX",
}

# Pinned literal copy of scripts/kit.py::PLATFORM_RULES (CR-r5-every-rule-that-differs-by-platform-says-2 / R7):
# any change to a platform-rules row requires editing this pinned table on purpose.
_EXPECTED_OWNER_PAGE = "read, look at pictures and documents, play audio, Like, tap an answer, comment under a post"
_EXPECTED_OWNER_ASK = "A question for him is a question post with its options, a default and a deadline: one tap answers it and reaches you."
EXPECTED_PLATFORM_RULES = {
    "artifact_steps": {
        "web": True,
        "cli": False,
        "agy": False,
        "cloud": False,
        "arena": False,
        "generic": False,
    },
    "leader_role": {
        "web": "subordinate",
        "cli": "local",
        "agy": "local",
        "cloud": "worker_only",
        "arena": "none",
        "generic": "none",
    },
    "stale_gate": {
        "web": True,
        "cli": False,
        "agy": False,
        "cloud": False,
        "arena": False,
        "generic": False,
    },
    "device_cap_gate": {
        "web": False,
        "cli": True,
        "agy": True,
        "cloud": False,
        "arena": False,
        "generic": False,
    },
    "real_project_run": {
        "web": "orchestrator",
        "cli": "part",
        "agy": "part",
        "cloud": "orchestrator",
        "arena": "computer",
        "generic": "computer",
    },
    "cards": {
        "web": "agent",
        "cli": "server",
        "agy": "server",
        "cloud": "server",
        "arena": "server",
        "generic": "server",
    },
    "launcher": {
        "web": "create_session",
        "cli": "claude_bg",
        "agy": "invoke_subagent",
        "cloud": "self",
        "arena": "self",
        "generic": "self",
    },
    # D13: how a session starts a cloud session (the CLI's `claude --cloud` under a pseudo-terminal)
    "cloud_start": {
        "web": "session_api",
        "cli": "cli_pty",
        "agy": "none",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    "reply_format": {
        "web": "claude_remote",
        "cli": "claude_cli",
        "agy": "agy",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    # BG1 / P3.1g: the orchestrator's land, done and test runs: background where the runtime reads Claude's settings
    # (run_in_background exists and the guard refuses the foreground: hook.py's web and cli tables)
    # FL1: another step's file lease refuses a write in stage_gate.py's PreToolUse row; on agy it is owed (R30)
    "file_lease": {
        "web": "pretooluse_guard",
        "cli": "pretooluse_guard",
        "agy": "owed",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    "long_calls": {
        "web": "background",
        "cli": "background",
        "agy": "foreground",
        "cloud": "foreground",
        "arena": "foreground",
        "generic": "foreground",
    },
    "hook_runtime": {
        "web": "web",
        "cli": "cli",
        "agy": "agy",
        "cloud": None,
        "arena": None,
        "generic": None,
    },
    # O7 (R1j): a test run goes to web only when this computer is busy and a cloud session can be started (ledger D5)
    "test_overflow": {"web": "wait", "cli": "web", "agy": "wait", "cloud": "wait", "arena": "wait", "generic": "wait",
                      "agy_web": "wait", "gemini_tasks": "wait"},
    # O7 (R1j): where a step can be started from each platform, in suggest_runner's order
    # CM1: the kit's MCP entry is written where the runtime reads one (agy); Claude Code is reached by its hooks
    "mcp_entry": {"web": "none", "cli": "none", "agy": "json-mcpServers", "cloud": "none", "arena": "none",
                  "generic": "none", "agy_web": "none", "gemini_tasks": "none"},
    # CM1 piece 2: @parent names the creating session only where sessions start through the session API
    "parent_address": {"web": "creator", "cli": "none", "agy": "none", "cloud": "none", "arena": "none",
                       "generic": "none", "agy_web": "none", "gemini_tasks": "none"},
    "runner_options": {"web": ("web", "self"), "cli": ("computer", "web", "self"), "agy": ("computer", "self"),
                       "cloud": ("self",), "arena": ("self",), "generic": ("self",), "agy_web": ("self",),
                       "gemini_tasks": ("self",)},
    "task_list": {
        "web": "claude_tasks",
        "cli": "claude_tasks",
        "agy": "agy_step",
        "cloud": "step_cli",
        "arena": "step_cli",
        "generic": "step_cli",
    },
    "alive_check": {
        "web": "session_record",          # P3.4d: a web part is seen by CL64's record and heartbeats, not `claude agents`
        "cli": "claude_agents",
        "agy": "subagents",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    "part_template": {
        "web": ("claude-web/part.md", "claude-cli/part.md", "part.md"),
        "cli": ("claude-cli/part.md", "part.md", "claude-web/part.md"),
        "agy": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "cloud": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "arena": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "generic": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
    },
    "orchestrator_guide": {
        "web": ("claude-web/orchestrator.md", "claude-cli/takeover.md", "orchestrator.md"),
        "cli": ("claude-cli/orchestrator.md", "orchestrator.md"),
        "agy": ("orchestrator.md",),
        "cloud": ("orchestrator.md",),
        "arena": ("orchestrator.md",),
        "generic": ("orchestrator.md",),
    },
    "consultant_template": {
        "web": ("claude-cli/consultant.md", "consultant.md"),
        "cli": ("claude-cli/consultant.md", "consultant.md"),
        "agy": ("consultant.md", "claude-cli/consultant.md"),
        "cloud": ("consultant.md", "claude-cli/consultant.md"),
        "arena": ("consultant.md", "claude-cli/consultant.md"),
        "generic": ("consultant.md", "claude-cli/consultant.md"),
    },
    "checkout_refetch": {
        "web": False,
        "cli": True,
        "agy": True,
        "cloud": False,
        "arena": True,
        "generic": True,
    },
    # CA1: attach on a computer says the clone's own error, never the web's add_repo call
    "attach_way": {
        "web": "add_repo", "cli": "clone", "agy": "clone", "cloud": "clone", "arena": "clone", "generic": "clone",
    },
    # TR1: the trace store is kept on a computer, fresh on a cloud VM (its traces come from refs/kit/traces)
    "trace_store": {
        "web": "fresh", "cli": "kept", "agy": "kept", "cloud": "fresh", "arena": "fresh", "generic": "kept",
    },
    "welcome_runtime": {
        "web": "claude",
        "cli": "claude-cli",
        "agy": "agy",
        "cloud": "cloud",
        "arena": "arena",
        "generic": "generic",
    },
    "owner_surface": {
        "web": (
            ["on the board page, usually from his phone: " + _EXPECTED_OWNER_PAGE],
            ["run a command, open a file of this container, attach a repository or approve a tool for you"],
            _EXPECTED_OWNER_ASK,
        ),
        "cli": (
            ["on the board page (this computer, or his phone over his private network): " + _EXPECTED_OWNER_PAGE,
             "type in the orchestrator's terminal, only when he is at the computer"],
            ["see a path under /tmp or in a part's worktree, or answer in a part's chat"],
            _EXPECTED_OWNER_ASK,
        ),
        "agy": (
            ["on the board page (this computer, or his phone over his private network): " + _EXPECTED_OWNER_PAGE,
             "type in the agy terminal, only when he is at the computer"],
            ["see a path under /tmp or in a subagent's worktree, or answer in a subagent's chat"],
            _EXPECTED_OWNER_ASK,
        ),
        "cloud": (
            ["on the board page, usually from his phone: " + _EXPECTED_OWNER_PAGE],
            ["run a command, open a file of this cloud machine, attach a repository or answer in this session's chat"],
            _EXPECTED_OWNER_ASK,
        ),
        "arena": (["type in this chat while a turn runs; use the embedded board"], [], ""),
        "generic": (["use the board page"], [], ""),
    },
    # A1f: who starts whom, from board_io, spawn and owner_terminal
    "clerk_start": {
        "web": "clerk_starts_orchestrator", "cli": "orchestrator_starts_clerk", "agy": "orchestrator_starts_clerk",
        "cloud": "none", "arena": "none", "generic": "none", "agy_web": "none", "gemini_tasks": "none",
    },
}
# P3.4e: Antigravity web (`agy_web`) keeps `cloud`'s values, today's behaviour there, until a real run measures them;
# only its welcome label is its own name
for _row in EXPECTED_PLATFORM_RULES.values():
    _row["agy_web"] = _row["cloud"]
EXPECTED_PLATFORM_RULES["welcome_runtime"]["agy_web"] = "agy_web"
# P3.4e: Gemini Tasks (R2's measurement) is new: its column is what its profile gives, its own values checked in
# tests/test_p34e_probes.py GeminiTasks; the eight platforms' other columns stay the literal table above
sys.path.insert(0, str(ROOT / "kit"))
from kitcore import platform as _P  # noqa: E402
for _name, _row in EXPECTED_PLATFORM_RULES.items():
    _row["gemini_tasks"] = (_P.ROW_FROM_CAPS[_name](_P.PLATFORM_PROFILES["gemini_tasks"]) if _name in _P.ROW_FROM_CAPS
                            else "gemini_tasks")


def load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_platform(kit_mod, env_extra=None, ancestor=None):
    """Context manager: clean platform env vars, apply `env_extra`, and fake parent process `_ancestor`."""
    clean = {k: v for k, v in os.environ.items() if k not in PLATFORM_ENV_VARS}
    if env_extra:
        clean.update(env_extra)
    p_env = mock.patch.dict(os.environ, clean, clear=True)
    fn = lambda name: bool(ancestor and name == ancestor)  # noqa: E731
    cms = [p_env, mock.patch.object(kit_mod._board_git, "_ancestor", side_effect=fn)]
    pmod = getattr(kit_mod._board_git, "_platform_mod", None)
    if pmod is not None:
        cms.append(mock.patch.object(pmod, "_check_ancestor", side_effect=fn))
    return _Combined(*cms)


class _Combined:
    def __init__(self, *cms):
        self.cms = cms

    def __enter__(self):
        return [cm.__enter__() for cm in self.cms]

    def __exit__(self, *exc):
        for cm in reversed(self.cms):
            cm.__exit__(*exc)


def audit_platform_rules_source(src, declared_rows):
    """AST auditor: returns a list of violations where code branches on a platform without a row in PLATFORM_RULES."""
    tree = ast.parse(src)
    issues = []
    platform_literals = {"web", "cli", "agy", "cloud", "arena", "generic"}

    def visit_fn(fn_name, node):
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                fn = child.func
                fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                # 1. Every _rule("...") must name a declared row in PLATFORM_RULES
                if fname == "_rule" and child.args:
                    arg0 = child.args[0]
                    if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                        if arg0.value not in declared_rows:
                            issues.append("line %d (%s): _rule(%r) has no row in PLATFORM_RULES" % (child.lineno, fn_name, arg0.value))
                # 2. Direct calls to _is_web / _active_cli / _ancestor outside allowlist
                if fname in ("_is_web", "_active_cli", "_ancestor") and fn_name not in DIRECT_PLATFORM_ALLOWLIST:
                    issues.append("line %d (%s): direct call to %s(); declare a row in PLATFORM_RULES and read _rule()" % (
                        child.lineno, fn_name, fname))
                # 3. Direct reads of platform-detection env vars outside allowlist
                if fn_name not in RAW_ENV_ALLOWLIST and fname in ("get", "_truthy_env"):
                    if child.args and isinstance(child.args[0], ast.Constant) and child.args[0].value in GUARDED_ENV_KEYS:
                        issues.append("line %d (%s): direct platform env check %r; use PLATFORM_RULES + _rule()" % (
                            child.lineno, fn_name, child.args[0].value))
            # 4. Direct comparison `_platform(...) == "web"` (or `in (...)`) outside allowlist
            if isinstance(child, ast.Compare) and fn_name not in DIRECT_PLATFORM_ALLOWLIST:
                left = child.left
                is_plat = isinstance(left, ast.Call) and isinstance(left.func, ast.Name) and left.func.id == "_platform"
                if is_plat:
                    for comp in child.comparators:
                        if isinstance(comp, ast.Constant) and comp.value in platform_literals:
                            issues.append("line %d (%s): direct _platform() == %r; add a row in PLATFORM_RULES" % (
                                child.lineno, fn_name, comp.value))
                        elif isinstance(comp, (ast.Tuple, ast.List, ast.Set)):
                            vals = {e.value for e in comp.elts if isinstance(e, ast.Constant)}
                            if vals & platform_literals:
                                issues.append("line %d (%s): direct _platform() in %r; add a row in PLATFORM_RULES" % (
                                    child.lineno, fn_name, sorted(vals)))

    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            visit_fn(node.name, node)
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef):
                    visit_fn("%s.%s" % (node.name, sub.name), sub)
    return issues


class PlatformDetection(unittest.TestCase):
    """Piece 1: _platform() is the one answer to where this session runs, never inferred from config."""

    def setUp(self):
        self.kit = load_mod("kit_pm_det", KIT_PATH)

    def test_platform_never_reads_config(self):
        traps = [
            {"board_url": "https://claude.ai/artifact/X", "kit": {"runtime": "claude", "cli": "claude", "artifact": ART}},
            {"board_url": "http://127.0.0.1:8765", "kit": {"runtime": "agy", "cli": "agy", "artifact": ART}},
            {"board_url": "http://127.0.0.1:8765", "kit": {"runtime": "arena"}},
            {"board_url": "http://127.0.0.1:8765", "kit": {"runtime": "local", "cli": "agy"}},
        ]
        for cfg in traps:
            with mock.patch.object(self.kit._posts, "_kit_config", return_value=cfg), \
                    mock.patch.object(self.kit, "CONFIG", cfg):
                # Clean env + no matching parent process -> always "generic", regardless of config
                with fake_platform(self.kit, {}, ancestor=None):
                    self.assertEqual(self.kit._board_git._platform(), "generic", cfg)
                # Every platform fixture resolves to itself regardless of config
                for pl, (env, anc) in PLATFORM_FIXTURES.items():
                    with fake_platform(self.kit, env, ancestor=anc):
                        self.assertEqual(self.kit._board_git._platform(), pl, (pl, cfg))

    def test_platform_env_and_parent_process_signals(self):
        cases = [
            ("web", {"CLAUDE_CODE_REMOTE": "true"}, None),
            ("web", {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_abc"}, None),
            ("web", {"CLAUDE_CODE_REMOTE": "true"}, "agy"),                 # web wins over agy ancestor
            ("cli", {"CLAUDECODE": "1"}, None),
            ("cli", {"CLAUDE_CODE_SESSION_ID": "s1"}, None),
            ("cli", {"CLAUDE_PID": "99"}, None),
            ("cli", {"CLAUDE_PROJECT_DIR": "/tmp"}, None),
            ("cli", {"KIT_CLI": "claude"}, None),
            ("cli", {}, "claude"),                                          # parent process claude
            ("cli", {"CLAUDECODE": "1"}, "agy"),                            # explicit CLAUDECODE wins over agy ancestor (e17e953)
            ("agy", {"AGY_PID": "1234"}, None),
            ("agy", {"ANTIGRAVITY_AGENT": "1"}, None),                      # real agy session without AGY_PID
            ("agy", {"ANTIGRAVITY_CONVERSATION_ID": "conv-1"}, None),
            ("agy", {"KIT_CLI": "agy"}, None),
            ("agy", {}, "agy"),                                             # parent process agy alone (no env vars)
            ("arena", {"KIT_EMBED_PREVIEW": "1"}, None),
            ("arena", {"LMARENA": "1"}, None),
            ("arena", {"ARENA_SANDBOX": "1"}, None),
            ("generic", {}, None),
            ("generic", {"KIT_PLATFORM": "generic"}, "agy"),                # explicit KIT_PLATFORM wins
        ]
        for want, env, anc in cases:
            with fake_platform(self.kit, env, ancestor=anc):
                self.assertEqual(self.kit._board_git._platform(), want, (want, env, anc))


class TableContract(unittest.TestCase):
    """Piece 2 & Piece 3: PLATFORM_RULES schema, hook parity, and AST refusal of un-rowed rules."""

    def setUp(self):
        self.kit = load_mod("kit_pm_tbl", KIT_PATH)
        self.hook = load_mod("hook_pm_tbl", ROOT / "kit" / "hook.py")

    def test_every_row_declares_every_platform(self):
        expected_platforms = set(self.kit._board_git.PLATFORMS)
        self.assertEqual(expected_platforms, {"web", "cli", "agy", "cloud", "arena", "generic", "agy_web", "gemini_tasks"})
        required_rows = {
            "artifact_steps", "stale_gate", "device_cap_gate", "real_project_run",
            "cards", "launcher", "reply_format", "hook_runtime",
            "task_list", "alive_check", "part_template", "orchestrator_guide",
            "consultant_template", "checkout_refetch", "welcome_runtime", "owner_surface",
        }
        self.assertTrue(required_rows <= set(self.kit._board_git.PLATFORM_RULES), required_rows - set(self.kit._board_git.PLATFORM_RULES))
        for name, row in self.kit._board_git.PLATFORM_RULES.items():
            self.assertEqual(set(row.keys()), expected_platforms, "row %r must declare every platform" % name)

    def test_platform_rules_matches_expected_literal_table(self):
        self.assertEqual(self.kit._board_git.PLATFORM_RULES, EXPECTED_PLATFORM_RULES)

    def test_unknown_rule_is_refused(self):
        with self.assertRaises(KeyError):
            self.kit._board_git._rule("unregistered_platform_rule")

    def test_hook_table_and_cards_agent_agree_with_platform_rules(self):
        sp = importlib.util.spec_from_file_location("observe_rules_pm", ROOT / "kit" / "hooks" / "observe_rules.py")
        obs = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(obs)
        hook_rts = {r for r in self.kit._board_git.PLATFORM_RULES["hook_runtime"].values() if r}
        self.assertEqual(set(self.hook.RUNTIMES), hook_rts)
        for pl in self.kit._board_git.PLATFORMS:
            rt = self.kit._board_git.PLATFORM_RULES["hook_runtime"][pl]
            cards = self.kit._board_git.PLATFORM_RULES["cards"][pl]
            if rt is None:
                continue
            # Leak #8: the cards reminder belongs ONLY where cards == "agent" (web), never CLI or agy (P2.4: it is
            # observe.py's cards part, run on the runtimes its routes name)
            cards_on = {r for ev in obs.ROUTES.values() for f, on in ev if f is obs.cards_main for r in on}
            self.assertIn("observe.py", {r[2] for r in self.hook.rows(rt)}, rt)
            self.assertEqual(rt in cards_on, cards == "agent", (pl, rt, cards))
        # Leak #7 (106bba6): web's kit-cards agent template stays shipped
        self.assertTrue((ROOT / "kit" / "claude" / "kit-cards.md").is_file())

    def test_no_unrowed_platform_checks_in_kit_py(self):
        src = self.kit.source_text()      # P3.4: kit.py and its pieces and modules, not the 200-line loader
        issues = audit_platform_rules_source(src, set(self.kit._board_git.PLATFORM_RULES))
        self.assertEqual(issues, [], "\n".join(issues))

    def test_auditor_refuses_new_unrowed_rules(self):
        bad_snippets = [
            'def foo():\n    if _platform() == "web":\n        return 1\n',
            'def foo():\n    if os.environ.get("CLAUDE_CODE_REMOTE"):\n        return 1\n',
            'def foo():\n    if _is_web():\n        return 1\n',
            'def foo():\n    return _rule("brand_new_unregistered_row")\n',
        ]
        for snippet in bad_snippets:
            self.assertTrue(audit_platform_rules_source(snippet, set(self.kit._board_git.PLATFORM_RULES)),
                            "auditor failed to refuse: %s" % snippet)


class ResumeMatrix(unittest.TestCase):
    """Runs resume, stale_copy, and resume_role across all 5 platforms and compares against PLATFORM_RULES."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name)
        (self.root / ".kit" / "claude-web").mkdir(parents=True)
        (self.root / ".kit" / "claude-cli").mkdir(parents=True)
        # Render real part & orchestrator templates so rendered outputs reflect real kit content
        _ins_spec = importlib.util.spec_from_file_location("ins_pm", str(ROOT / "install.py"))
        _ins = importlib.util.module_from_spec(_ins_spec)
        _ins_spec.loader.exec_module(_ins)
        _part_raw = (ROOT / "kit" / "templates" / "part.md").read_text(encoding="utf-8")
        _orch_raw = (ROOT / "kit" / "templates" / "orchestrator.md").read_text(encoding="utf-8")
        (self.root / ".kit" / "part.md").write_text(_ins.render_caps(_part_raw, "agy"))
        (self.root / ".kit" / "claude-cli" / "part.md").write_text(_ins.render_caps(_part_raw, "cli"))
        (self.root / ".kit" / "claude-web" / "part.md").write_text(_ins.render_caps(_part_raw, "web"))
        (self.root / ".kit" / "orchestrator.md").write_text(_ins.render_caps(_orch_raw, "agy"))
        (self.root / ".kit" / "claude-cli" / "orchestrator.md").write_text(_ins.render_caps(_orch_raw, "cli"))
        (self.root / ".kit" / "claude-web" / "orchestrator.md").write_text(_ins.render_caps(_orch_raw, "web"))
        # Trap config: names an Artifact URL, consumers, and cli=agy
        self.cfg = {
            "project": "Board",
            "board_url": "http://127.0.0.1:8765",
            "kit": {
                "runtime": "local",
                "cli": "agy",
                "artifact": dict(ART),
                "consumers": [{"github": "anlonlt/harmonize"}],
            },
        }
        (self.root / ".kit" / "config.json").write_text(json.dumps(self.cfg))
        for a in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"]):
            subprocess.run(["git", "-C", str(self.root)] + a, check=True, capture_output=True)
        self.db = str(self.root / ".kit" / "board.db")
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, version INTEGER, data TEXT, updated_at TEXT)")
        self.posts = {
            "_orchestrator": {"session_id": "orch-dev-1", "device": "dev-box"},
            "r5-step": {
                "title": "Matrix step", "part": "R5", "train": "runners", "column": "info",
                "status": "in progress", "session_id": "part-1", "branch": "r5",
                "orchestrator": "orch-dev-1", "orchestrator_name": "board-orchestrator", "orchestrator_device": "dev-box",
                "created_at": "2026-11-26T10:00:00Z", "body": "do it",
            },
        }
        for pid, doc in self.posts.items():
            con.execute("INSERT INTO docs VALUES ('posts', ?, 1, ?, '2026-11-26T10:00:00Z')", (pid, json.dumps(doc)))
        con.commit()
        con.close()
        self.kit = load_mod("kit_pm_res", KIT_PATH)
        self.kit.ROOT = str(self.root)
        self.kit.CONFIG = dict(self.cfg)

    def test_resume_stale_and_roles_match_table_on_every_platform(self):
        for pl, (env, anc) in PLATFORM_FIXTURES.items():
            with self.subTest(pl), fake_platform(self.kit, env, ancestor=anc), \
                    mock.patch.object(self.kit._posts, "_kit_config", return_value=self.cfg), \
                    mock.patch.object(self.kit._board_git, "_art_dir", return_value=str(self.root / "art")), \
                    mock.patch.object(self.kit._board_facts, "_alive_sessions", return_value=set()) as m_alive, \
                    mock.patch.object(self.kit._index, "_attached_boards", return_value=([], [])), \
                    mock.patch.object(self.kit._resume_cmd, "take_step_branch", return_value=[]), \
                    mock.patch.object(self.kit._memory, "real_project_areas", return_value=["resume"]):
                self.assertEqual(self.kit._board_git._platform(), pl)
                # 1. STALE gate matches PLATFORM_RULES['stale_gate']
                stale = self.kit._artifact.stale_copy()
                self.assertEqual("not read in this container" in stale, self.kit._board_git.PLATFORM_RULES["stale_gate"][pl], (pl, stale))
                # 2. resume() footer & alive check match PLATFORM_RULES['task_list'] and ['alive_check']
                res = self.kit._index.resume(str(self.root / "m"), db_path=self.db)
                self.assertEqual(m_alive.called, self.kit._board_git.PLATFORM_RULES["alive_check"][pl] == "claude_agents", pl)
                tlist = self.kit._board_git.PLATFORM_RULES["task_list"][pl]
                self.assertEqual("TaskCreate" in res, tlist == "claude_tasks", (pl, res))
                self.assertEqual("Resume in agy" in res, tlist == "agy_step", (pl, res))
                self.assertEqual("no session can be started here" in res, tlist == "step_cli", (pl, res))
                # 3. resume_role('orchestrator') workflow matches launcher, artifact_steps, cards
                orch = self.kit._resume_cmd.resume_role(str(self.root / "m"), "orchestrator", db_path=self.db)
                lmode = self.kit._board_git.PLATFORM_RULES["launcher"][pl]
                self.assertEqual("`create_session` call" in orch, lmode == "create_session", pl)
                self.assertEqual("starts `claude --bg`" in orch, lmode == "claude_bg", pl)
                self.assertEqual("prints the `invoke_subagent` call" in orch, lmode == "invoke_subagent", pl)
                self.assertEqual("no session can be started here" in orch, lmode == "self", pl)
                self.assertEqual("ArtifactData update launch prints" in orch, self.kit._board_git.PLATFORM_RULES["artifact_steps"][pl], pl)
                self.assertEqual("rebuild with the `kit-cards` agent" in orch, self.kit._board_git.PLATFORM_RULES["cards"][pl] == "agent", pl)
                # 4. resume_role('part') matches part_template, real_project_run, reply_format
                part = self.kit._resume_cmd.resume_role(str(self.root / "m"), "part", post="r5-step", db_path=self.db)
                self.assertEqual("kit.py artifact post" in part, self.kit._board_git.PLATFORM_RULES["artifact_steps"][pl], pl)
                rp_mode = self.kit._board_git.PLATFORM_RULES["real_project_run"][pl]
                self.assertEqual("ArtifactData get" in part, rp_mode == "orchestrator", pl)
                self.assertEqual("done refuses without it" in part, rp_mode == "part", pl)
                rfmt = self.kit._board_git.PLATFORM_RULES["reply_format"][pl]
                where = part.split("## Where you report", 1)[1].split("\n## ", 1)[0]
                self.assertEqual("`SendMessage`" in where, rfmt in ("claude_cli", "claude_remote"), (pl, where))
                self.assertEqual("`send_message` to `orch-dev-1`" in where, rfmt == "agy", (pl, where))
                self.assertEqual("no inter-session message tool" in where, rfmt == "none", (pl, where))


def quiet_repo_checks(t):
    """P3.1a: done's checks of this repo's own git (history, secrets, suites) are not these tests' (and never run here)."""
    from kitcore import _done, common
    for mod, name, val in ((common, "ensure_full_history", ""), (_done, "secrets_in_diff", []), (_done, "suites_green", ""),
                           (_done, "needs_code_review", "")):
        p = mock.patch.object(mod, name, return_value=val)
        p.start()
        t.addCleanup(p.stop)


REPORTED = {"audit": {"at": "2026-12-08T00:00:00Z"}, "bars": ["none: nothing measured"],
            "not_checked": ["nothing left unchecked"]}   # P3.1a: done's audit and report checks pass


class DoneMatrix(unittest.TestCase):
    """Runs done() across all 5 platforms and compares artifact push, real_project_run, and reply_format to the table."""

    def setUp(self):
        quiet_repo_checks(self)

    def _make_kit(self, post, d):
        for k, v in REPORTED.items():
            post.setdefault(k, v)
        kit = load_mod("kit_pm_done", KIT_PATH)

        def put(obj, name, val):                       # the kitcore modules are shared: given back after the test
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        put(kit._posts, "_get_post", lambda pid, db_path=None: post)
        put(kit._form, "send_form", lambda pid: [])
        put(kit._board_git, "attached_board", lambda: dict(ART))
        put(kit._board_git, "artifact_url", lambda: ART["url"])
        put(kit._memory, "real_project_areas", lambda root=None, base=None: ["resume"])
        put(kit._memory, "consumers", lambda extra=None: [{"github": "anlonlt/harmonize", "name": "harmonize"}])
        put(kit._redo, "check_trunk_merged", lambda *a, **kw: [])
        put(kit._posts, "_post_gate", lambda: None)
        put(kit._board_git, "_art_dir", lambda: os.path.join(d, "art"))
        put(kit._form, "_mirror_path", lambda: os.path.join(d, "mirror"))
        return kit

    def test_done_matches_table_on_every_platform(self):
        post_no_rp = {"title": "x", "status": "complete", "verdict": "v", "updated_at": "2026-11-26T20:00:00Z"}
        post_with_rp = dict(post_no_rp, real_project={
            "project": "anlonlt/harmonize", "command": "python3 -I .kit/kit.py resume", "output": "ok",
        })
        for pl, (env, anc) in PLATFORM_FIXTURES.items():
            with self.subTest(pl + "-missing-rp"), tempfile.TemporaryDirectory() as d:
                kit = self._make_kit(post_no_rp, d)
                mp = Path(d) / "mirror" / "board" / "posts"
                mp.mkdir(parents=True)
                (mp / "p1.json").write_text(json.dumps(post_no_rp))
                with fake_platform(kit, env, ancestor=anc):
                    rc, out = kit._goal_audit.done("p1")
                    art = kit._board_git.PLATFORM_RULES["artifact_steps"][pl]
                    rp_mode = kit._board_git.PLATFORM_RULES["real_project_run"][pl]
                    # NL1 (the owner: "All merge loops must be killed"): done never refuses for the Artifact copy, on
                    # any platform (the CLI prints the post's own write after it); missing real_project refuses iff "part"
                    self.assertEqual(rc, 1 if rp_mode == "part" else 0, (pl, out))
                    self.assertNotIn("not on the board yet", out, (pl, out))
                    # real_project wording matches PLATFORM_RULES['real_project_run']
                    self.assertEqual("a part never attaches a repo (CL38)" in out, rp_mode == "orchestrator", (pl, out))
                    self.assertEqual("pending: the orchestrator runs it" in out, rp_mode == "orchestrator", (pl, out))
                    self.assertEqual("fix: real_project:" in out, rp_mode == "part", (pl, out))
                    self.assertEqual("scratch local clone or read-only" in out, rp_mode == "part", (pl, out))
                    self.assertEqual("in a local clone" in out, rp_mode == "computer", (pl, out))
            with self.subTest(pl + "-with-rp"), tempfile.TemporaryDirectory() as d:
                kit = self._make_kit(post_with_rp, d)
                mp = Path(d) / "mirror" / "board" / "posts"
                mp.mkdir(parents=True)
                (mp / "p1.json").write_text(json.dumps(post_with_rp))
                with fake_platform(kit, env, ancestor=anc):
                    rc, out = kit._goal_audit.done("p1")
                    self.assertEqual(rc, 0, (pl, out))                # NL1: no Artifact gate on done
                    self.assertNotIn("real_project:", out, (pl, out))
                    # Next messaging tool matches PLATFORM_RULES['reply_format'] when done passes
                    if True:
                        rfmt = kit._board_git.PLATFORM_RULES["reply_format"][pl]
                        self.assertEqual("SendMessage" in out, rfmt == "claude_cli", (pl, out))
                        self.assertEqual("send_message" in out, rfmt in ("claude_remote", "agy"), (pl, out))
                        self.assertEqual("is complete on the board" in out, rfmt == "none", (pl, out))

    def test_real_project_part_mode_refuses_done(self):
        """R4: on a computer (cli/agy), done refuses missing or incomplete real_project with how to run it;
        passes once real_project is recorded; on web, done keeps 'pending: the orchestrator runs it'."""
        base_post = {"title": "x", "status": "complete", "verdict": "v"}
        good_rp = {"project": "anlonlt/harmonize", "command": "python3 -I .kit/kit.py resume", "output": "ok"}
        for pl in ("cli", "agy"):
            for label, post, want_rc in (
                ("missing", base_post, 1),
                ("incomplete", dict(base_post, real_project={"project": "anlonlt/harmonize", "command": "c"}), 1),
                ("complete", dict(base_post, real_project=good_rp), 0),
            ):
                with self.subTest((pl, label)), tempfile.TemporaryDirectory() as d:
                    kit = self._make_kit(post, d)
                    mp = Path(d) / "mirror" / "board" / "posts"
                    mp.mkdir(parents=True)
                    (mp / "p1.json").write_text(json.dumps(post))
                    with fake_platform(kit, *PLATFORM_FIXTURES[pl]):
                        rc, out = kit._goal_audit.done("p1")
                        self.assertEqual(rc, want_rc, (pl, label, out))
                        if want_rc:
                            self.assertIn("fix: real_project:", out)
                            self.assertIn("scratch local clone or read-only", out)
                            self.assertIn("never push", out)
                            self.assertIn('{"project", "command", "output"}', out)
                            self.assertNotIn("pending: the orchestrator runs it", out)
                        else:
                            self.assertIn("OK: p1", out)
                            self.assertNotIn("real_project:", out)
        # Web done with real_project missing (and artifact copy synced) succeeds with pending note for orchestrator
        with self.subTest("web-pending"), tempfile.TemporaryDirectory() as d:
            kit = self._make_kit(base_post, d)
            bp = Path(d) / "art" / "base" / "posts"
            bp.mkdir(parents=True)
            (bp / "p1.json").write_text(json.dumps(base_post))
            with fake_platform(kit, *PLATFORM_FIXTURES["web"]):
                rc, out = kit._goal_audit.done("p1")
                self.assertEqual(rc, 0, out)
                self.assertIn("OK: p1", out)
                self.assertIn("note: real_project:", out)
                self.assertIn("pending: the orchestrator runs it", out)
                self.assertNotIn("fix: real_project:", out)


class LaunchAndStepNewMatrix(Base):
    """Runs step_new and launch under all 5 platforms against a real local board and compares against PLATFORM_RULES."""

    def setUp(self):
        super().setUp()
        self.cfg = {
            "project": "Board",
            "board_url": self.url,
            "kit": {
                "runtime": "local",
                "cli": "agy",
                "artifact": dict(ART),
                "consumers": [{"github": "anlonlt/harmonize"}],
            },
        }
        self.repo = make_repo(self.tmp / "repo", self.cfg)
        for rel in ("kit/board/board_cli.py", "kit/board/board_token.py", "kit/board/post_gate.py"):
            shutil.copy(str(ROOT / rel), str(self.repo / ".kit" / Path(rel).name))
        if not (self.repo / ".kit" / "kitcore").exists():          # post_gate reads kitcore.state, installed beside it
            shutil.copytree(str(ROOT / "kit" / "kitcore"), str(self.repo / ".kit" / "kitcore"))
        _ins_spec = importlib.util.spec_from_file_location("ins_pm2", str(ROOT / "install.py"))
        _ins = importlib.util.module_from_spec(_ins_spec)
        _ins_spec.loader.exec_module(_ins)
        _part_raw = (ROOT / "kit" / "templates" / "part.md").read_text(encoding="utf-8")
        (self.repo / ".kit" / "part.md").write_text(_ins.render_caps(_part_raw, "agy"))
        (self.repo / ".kit" / "claude-cli").mkdir(exist_ok=True)
        (self.repo / ".kit" / "claude-cli" / "part.md").write_text(_ins.render_caps(_part_raw, "cli"))
        (self.repo / ".kit" / "claude-web").mkdir(exist_ok=True)
        (self.repo / ".kit" / "claude-web" / "part.md").write_text(_ins.render_caps(_part_raw, "web"))
        os.environ["KIT_BOARD_URL"] = self.url
        os.environ["KIT_BOARD_TOKEN"] = TOKEN
        self.local("posts/_trains", dict(TRAINS, trains={"cli": {"goal": "matrix test train", "created_at": "2026-11-26T00:00:00Z"}}))
        self.local("posts/_orchestrator", {"title": "Ask", "column": "info", "session_id": "orch-1"})
        # Seed a lower-priority running step touching scripts/kit.py so step_new with --damage emits next_pause
        self.local("posts/p0-running", {
            "title": "low feature", "part": "P0", "train": "cli", "column": "info",
            "status": "in progress", "session_id": "sess-p0", "kind": "feature",
            "body": "edit scripts/kit.py for feature", "task": "edit scripts/kit.py for feature",
            "created_at": "2026-11-26T00:00:00Z",
        })
        self.bindir_claude = self.tmp / "bin-claude"
        self.bindir_claude.mkdir()
        (self.bindir_claude / "claude").write_text("#!/bin/sh\nexit 0\n")
        (self.bindir_claude / "claude").chmod(0o755)
        for real in ("git", "sh", "env"):
            src = shutil.which(real)
            if src:
                os.symlink(src, self.bindir_claude / real)
        self.bindir_agy = self.tmp / "bin-agy"
        self.bindir_agy.mkdir()
        self.agy_claude_marker = self.tmp / "agy-claude-called.log"
        (self.bindir_agy / "agy").write_text("#!/bin/sh\nexit 0\n")
        (self.bindir_agy / "agy").chmod(0o755)
        (self.bindir_agy / "claude").write_text("#!/bin/sh\necho called > %s\nexit 0\n" % self.agy_claude_marker)
        (self.bindir_agy / "claude").chmod(0o755)
        for real in ("git", "sh", "env"):
            src = shutil.which(real)
            if src:
                os.symlink(src, self.bindir_agy / real)
        self.bindir_empty = self.tmp / "bin-empty"
        self.bindir_empty.mkdir()
        for real in ("git", "sh", "env"):
            src = shutil.which(real)
            if src:
                os.symlink(src, self.bindir_empty / real)

    def test_step_new_matches_table_on_every_platform(self):
        k = self.kit_in(self.repo)
        for idx, (pl, (env, anc)) in enumerate(PLATFORM_FIXTURES.items(), 1):
            with self.subTest(pl), fake_platform(k, env, ancestor=anc):
                r = k._step_new.step_new("cli", "PM%d" % idx, "matrix check %s" % pl, task="fix scripts/kit.py",
                               damage="lost data (owner)")
                self.assertNotIn("error", r, r)
                lmode = k._board_git.PLATFORM_RULES["launcher"][pl]
                if lmode in ("create_session", "claude_bg", "invoke_subagent"):
                    self.assertIn("kit.py launch", r["launch"], pl)
                    self.assertNotIn("step prompt", r["launch"], pl)
                else:
                    self.assertIn("work on a branch of its own", r["launch"], pl)
                    self.assertNotIn("invoke_subagent", r["launch"], pl)
                    self.assertNotIn("claude --bg", r["launch"], pl)
                rfmt = k._board_git.PLATFORM_RULES["reply_format"][pl]
                np = r.get("next_pause") or ""
                self.assertEqual("SendMessage" in np, rfmt == "claude_cli", (pl, np))
                self.assertEqual("claude-code-remote" in np, rfmt == "claude_remote", (pl, np))
                self.assertEqual("to its conversation" in np, rfmt == "agy", (pl, np))
                self.assertEqual("no inter-session message" in np, rfmt == "none", (pl, np))
                self.local("posts/" + r["post"], {"title": "done", "removed": True})

    def test_launch_matches_table_on_every_platform(self):
        k = self.kit_in(self.repo)
        for idx, (pl, (env, anc)) in enumerate(PLATFORM_FIXTURES.items(), 1):
            pid = "cl99-launch-me"
            self.local("posts/" + pid, dict(POST, part="CL99", status="planned", runner="claude-web", session_id=None, launched_at=None))
            pushed = []

            def fake_push(*a, **kw):
                pushed.append(pl)
                return "", []

            # Give CLI fake `claude`, agy fake `agy` (+ trap `claude`), arena/generic empty PATH
            path_dir = str(self.bindir_claude) if pl == "cli" else (str(self.bindir_agy) if pl == "agy" else str(self.bindir_empty))
            with self.subTest(pl), fake_platform(k, dict(env, PATH=path_dir), ancestor=anc), \
                    mock.patch.object(k._artifact, "artifact_post", side_effect=fake_push), \
                    mock.patch.object(k._steps, "_device", return_value=None):
                r = k._launch.launch(pid, url=self.url, token=TOKEN, gate=True, reset=True, anyway="matrix test")
                lmode = k._board_git.PLATFORM_RULES["launcher"][pl]
                art = k._board_git.PLATFORM_RULES["artifact_steps"][pl]
                if lmode == "create_session":
                    self.assertTrue(r["ok"], r)
                    self.assertIn("create_session", r)
                    self.assertIn("Never attach a repo", r["create_session"]["prompt"])
                    self.assertIn("their real-project run is yours (CL38)", k._launch.launch_text(r))
                    self.assertEqual(r["runner"], "claude-web")
                    self.assertEqual(self.local("posts/" + pid)["data"]["runner"], "claude-web")
                    # LN1: no write of the orchestrator's at all: the part's own first write carries the post
                    self.assertEqual(pushed, [])
                    self.assertIn("the part's own first write", r.get("post_deferred", ""))
                elif lmode == "claude_bg":
                    self.assertTrue(r["ok"], r)
                    self.assertIn("worktree", r)
                    self.assertIn("the part runs its real-project check", k._launch.launch_text(r))
                    self.assertNotIn("their real-project run is yours", k._launch.launch_text(r))
                    self.assertEqual(r["runner"], "claude-cli")
                    self.assertEqual(self.local("posts/" + pid)["data"]["runner"], "claude-cli")
                    self.assertEqual(pushed, [])
                elif lmode == "invoke_subagent":
                    self.assertTrue(r["ok"], r)
                    self.assertIn("invoke_subagent", r)
                    ltxt = k._launch.launch_text(r)
                    self.assertIn("invoke_subagent(", ltxt)
                    self.assertIn("the part runs its real-project check", ltxt)
                    self.assertNotIn("their real-project run is yours", ltxt)
                    self.assertEqual(r["runner"], "agy")
                    self.assertEqual(self.local("posts/" + pid)["data"]["runner"], "agy")
                    self.assertFalse(self.agy_claude_marker.exists())
                    self.assertEqual(pushed, [])
                else:
                    # arena / generic without launcher: loud refusal, never an OSError, never touches Artifact
                    self.assertFalse(r["ok"], r)
                    self.assertIn("NOT STARTED", r["error"])
                    self.assertEqual(pushed, [])
                self.assertFalse(pushed, pl)      # web defers its one write to --session-id; elsewhere nothing goes

    def test_agy_launch_without_agy_on_path_refuses_loudly(self):
        k = self.kit_in(self.repo)
        pid = "cl99-launch-me"
        self.local("posts/" + pid, dict(POST, part="CL99", status="planned", runner="claude-web", session_id=None, launched_at=None))
        env, anc = PLATFORM_FIXTURES["agy"]
        # Even with `claude` on PATH, agy without `agy` refuses loudly and never spawns `claude --bg`
        with fake_platform(k, dict(env, PATH=str(self.bindir_claude)), ancestor=anc), \
                mock.patch.object(k._steps, "_device", return_value=None):
            r = k._launch.launch(pid, url=self.url, token=TOKEN, gate=False, reset=True, anyway="matrix test")
        self.assertFalse(r["ok"], r)
        self.assertIn("NOT STARTED", r["error"])
        self.assertEqual(self.local("posts/" + pid)["data"]["status"], "planned")


class EveryClientIsAProfile(unittest.TestCase):
    """CM1: each of agent-hub's 36 clients is a profile whose rows come from its capabilities, like a platform's."""

    def test_I1_each_client_profile_has_every_axis_and_every_row(self):
        self.assertEqual(len(_P.CLIENTS), 36)
        for cid in _P.CLIENTS:
            c = _P.client_caps(cid)
            for ax, vals in _P.CAPABILITIES.items():
                with self.subTest(client=cid, axis=ax):
                    self.assertIn(c[ax], vals)
            for name, fn in _P.ROW_FROM_CAPS.items():
                self.assertEqual(_P.CLIENT_RULES[name][cid], fn(c), (cid, name))

    def test_stress_I1_a_client_with_the_kits_runtime_gets_that_runtimes_rows(self):
        for cid, runtime in (("claude", "cli"), ("antigravity", "agy")):
            for name in _P.ROW_FROM_CAPS:
                self.assertEqual(_P.CLIENT_RULES[name][cid], EXPECTED_PLATFORM_RULES[name][runtime], (cid, name))


if __name__ == "__main__":
    unittest.main()
