#!/usr/bin/env python3
"""P3.1g (BG1 restored, the owner 2026-12-08: "Refuse again"): the orchestrator never waits in the foreground.

Cause: orchestrator 6, 2026-12-04, ran land and the full suite in the foreground and missed the parts' messages twice;
the owner: "Why isn't everything the orchestrator does run in the background so that it's always available?"

The guard (kit/hooks/guard_rules.py `long_call_refusal`, run by bash_main for a Claude Code Bash call) refuses, for the
orchestrator only, a foreground call that runs a long call (`kit.py land`, `kit.py done`, `kit.py step complete`
without --land-bg, end_session.py, run_all_tests.py, `device.py run --kind tests`, a test suite), read from the program
actually run; the refusal names the background form (`run_in_background: true`, and `--bg` for land and done). The
same call with run_in_background, or `land/done --bg` (P3.1b's detached run), passes; a part's call passes. The guides
(`kit.py guide done`, resume's "How you launch") print the background form where PLATFORM_RULES long_calls says so:
where the runtime reads Claude's settings (hook_format claude_settings), the hook that refuses runs.

Ported from origin/bg1 (tests/test_bg1_background.py) onto today's guard (P2.1) and pieces (P3.4b).
Run via: python3 -m unittest tests.test_p31g_long_calls -v
"""
import json
import os
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
sys.path.insert(0, str(ROOT / "kit"))
import guard  # noqa: E402
from kitcore import board_git, guide as guide_mod, memory  # noqa: E402

LAND = "python3 -I .kit/kit.py land cl11-one-board-token-per-machine-kept-across"
LONG = [
    "python3 -I .kit/kit.py done bg1-x",
    "python3 scripts/run_all_tests.py",
    "python3 scripts/run_all_tests.py --all 2>&1 | tail -20",
    "python3 -I .kit/device.py run --kind tests -- python3 scripts/run_all_tests.py",
    "python3 -m unittest tests.test_p31g_long_calls -v",
    "pytest -q tests",
    "node kit/board/test_page_ux.js",
    "python3 kit/board/test_board_local.py",
    "python3 -I .kit/kit.py step complete bg1-x",
    "python3 -I .kit/end_session.py",
]
SHORT = [
    'grep -n "kit.py land" scripts/kit.py',
    'git commit -m "run_all_tests.py fixed, kit.py done works"',
    "python3 -I .kit/kit.py guide done",
    "python3 -I .kit/kit.py done --help",
    "python3 -I .kit/kit.py step complete bg1-x --land-bg",
    "python3 -I .kit/kit.py land bg1-x --bg",
    "python3 -I .kit/kit.py done bg1-x --bg",
    "python3 -I .kit/kit.py resume --role orchestrator",
    "echo python3 -I .kit/kit.py land x",
    "cat tests/test_p31g_long_calls.py",
]


def refusal(cmd, bg=None):
    ti = {"command": cmd}
    if bg is not None:
        ti["run_in_background"] = bg
    return guard.long_call_refusal(ti)


def hook(tool_input, role, platform="web"):
    """The real entry Claude Code runs: kit/hook.py <platform> PreToolUse, a Bash call on stdin."""
    data = {"tool_name": "Bash", "session_id": "p31g-test-%s" % uuid.uuid4().hex[:8], "cwd": str(ROOT),
            "tool_input": tool_input}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HARMONIZE_", "CLAUDE_CODE_REMOTE", "KIT_"))}
    env.update({"KIT_TEST": "1", "KIT_ROLE": role, "CLAUDE_PROJECT_DIR": str(ROOT)})
    p = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hook.py"), platform, "PreToolUse"],
                       input=json.dumps(data), capture_output=True, text=True, timeout=60, env=env, cwd=str(ROOT))
    return p.returncode, p.stderr


def hook_out(tool_input, role, platform="web"):
    """As hook(), with what the hook printed on stdout (its PreToolUse JSON)."""
    data = {"tool_name": "Bash", "session_id": "p31g-test-%s" % uuid.uuid4().hex[:8], "cwd": str(ROOT),
            "tool_input": tool_input}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HARMONIZE_", "CLAUDE_CODE_REMOTE", "KIT_"))}
    env.update({"KIT_TEST": "1", "KIT_ROLE": role, "CLAUDE_PROJECT_DIR": str(ROOT)})
    p = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hook.py"), platform, "PreToolUse"],
                       input=json.dumps(data), capture_output=True, text=True, timeout=60, env=env, cwd=str(ROOT))
    return p.returncode, p.stdout + p.stderr


class Refusal(unittest.TestCase):
    def test_I1_foreground_land_is_refused_with_the_background_form(self):
        why = refusal(LAND)
        self.assertTrue(why, "a foreground kit.py land must be refused")
        self.assertIn("kit.py land", why)
        self.assertIn("run_in_background: true", why)
        self.assertNotIn("--bg", why, "never the detached --bg form: its output reached no chat (2026-12-10, O3)")
        self.assertIn("notification", why)

    def test_stress_I1_land_hidden_behind_cd_env_and_a_pipe_is_still_refused(self):
        for cmd in ("cd /home/user/board && KIT_STALE_OK=1 " + LAND + " 2>&1 | tail -5",
                    "./scripts/kit.py land x", "timeout 900 python3 -u scripts/kit.py land x",
                    "nohup " + LAND + " > /tmp/x.log 2>&1 &", LAND + " &", "(" + LAND + ")"):
            self.assertTrue(refusal(cmd), cmd)
        self.assertTrue(refusal(LAND, bg=False), "run_in_background false is the foreground")
        self.assertTrue(refusal(LAND, bg="true"), "only the boolean true is the background flag")

    def test_I2_the_same_call_in_the_background_passes(self):
        self.assertIsNone(refusal(LAND, bg=True))
        for cmd in LONG:
            self.assertIsNone(refusal(cmd, bg=True), cmd)

    def test_I3_done_tests_and_step_complete_are_refused_in_the_foreground(self):
        for cmd in LONG:
            self.assertTrue(refusal(cmd), cmd)
        self.assertNotIn("--bg", refusal("pytest -q tests"), "a suite has no --bg form: only run_in_background")

    def test_stress_I3_a_long_call_after_a_short_one_in_the_same_command(self):
        self.assertTrue(refusal("git fetch origin main; python3 -m pytest tests/test_x.py"))
        self.assertTrue(refusal("git status && python3 tests/test_p31g_long_calls.py"))
        self.assertTrue(refusal("ls\npython3 -I .kit/kit.py done p"))

    def test_I4_a_command_that_only_names_them_passes(self):
        for cmd in SHORT:
            self.assertIsNone(refusal(cmd), cmd)

    def test_stress_I4_quoted_or_commented_names_pass_and_the_same_words_run_are_refused(self):
        for cmd in ("git log --grep 'kit.py land' -n 3", "ls  # then python3 -I .kit/kit.py land x",
                    "python3 -c 'print(\"run_all_tests.py\")'", "sed -n 1,5p tests/test_p31g_long_calls.py | head",
                    "printf 'a && python3 scripts/run_all_tests.py'"):
            self.assertIsNone(refusal(cmd), cmd)
        for run in ("ls; python3 -I .kit/kit.py land x", "printf a && python3 scripts/run_all_tests.py"):
            self.assertTrue(refusal(run), run)


class Guides(unittest.TestCase):
    def test_I6_the_guides_print_the_background_form_where_the_hook_refuses(self):
        for pl, want in (("web", True), ("cli", True), ("agy", False), ("generic", False)):
            with mock.patch.object(board_git, "_platform", lambda p=None, _pl=pl: _pl):
                launch = "\n".join(memory._launch_workflow())
            self.assertEqual("run_in_background: true" in launch, want, pl)
            if want:
                self.assertIn("kit.py land", launch)
                self.assertIn("run_all_tests.py", launch)
        # guide("done") reads platform.rule, which calls platform.detect itself: pin both, or agy's row decides it
        with mock.patch.object(board_git, "_platform", lambda p=None: "web"), \
                mock.patch.object(board_git._platform_mod, "detect", lambda p=None: p or "web"):
            done = guide_mod.guide("done")
        self.assertIn("run_in_background: true", done)
        self.assertIn("kit.py done", done)

    def test_stress_I6_the_long_calls_row_agrees_with_the_guard_s_hook_table(self):
        import hook as hook_table  # noqa: E402  (kit/hook.py)
        rows = board_git.PLATFORM_RULES["long_calls"]
        runtimes = board_git.PLATFORM_RULES["hook_runtime"]
        guarded = set()
        for ev, script, matchers, *_ in hook_table.TABLE:
            if ev == "PreToolUse" and script == "guard.py":
                guarded = {rt for rt, m in matchers.items() if "Bash" in str(m).split("|")}
        for pl in board_git.PLATFORMS:
            self.assertIn(rows[pl], ("background", "foreground"), pl)
            self.assertEqual(rows[pl] == "background", runtimes[pl] in guarded,
                             "%s: the guide says background exactly where the guard reads Bash" % pl)


class RealHook(unittest.TestCase):
    """I7: this repo's own hook entry, as the live orchestrator's Claude Code calls it."""

    def test_I7_the_real_hook_backgrounds_every_session_s_foreground_land(self):
        # D8 / D15: prebaked, never refused: the same call comes back with run_in_background set, for any role
        for role in ("orchestrator", "part"):
            rc, out = hook_out({"command": LAND}, role)
            self.assertEqual(rc, 0, out)
            ui = json.loads(out)["hookSpecificOutput"]["updatedInput"]
            self.assertIs(ui["run_in_background"], True)
            self.assertEqual(ui["command"], LAND)
        rc, out = hook_out({"command": LAND, "run_in_background": True}, "orchestrator")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("updatedInput", out)

    def test_stress_I7_the_real_hook_on_cli_refuses_the_suite_and_passes_a_grep(self):
        rc, out = hook_out({"command": "python3 scripts/run_all_tests.py --all"}, "orchestrator", "cli")
        self.assertEqual(rc, 0, out)            # D8: backgrounded, not refused (the runner itself refuses --all, D7)
        self.assertIs(json.loads(out)["hookSpecificOutput"]["updatedInput"]["run_in_background"], True)
        rc, err = hook({"command": 'grep -c "run_all_tests.py" AGENTS.md'}, "orchestrator", "cli")
        self.assertEqual(rc, 0, err)


if __name__ == "__main__":
    unittest.main()
