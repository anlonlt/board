#!/usr/bin/env python3
"""BG1: the orchestrator never blocks: land, done and test runs go to the background, a hook refuses the foreground.

Cause: orchestrator 6, 2026-12-04, ran land and the full suite in the foreground and missed the parts' messages twice;
the owner: "Why isn't everything the orchestrator does run in the background so that it's always available?"

The hook (kit_orchestrator_guard.long_call_refusal) refuses, for the orchestrator only, a foreground Bash call that runs
a long call, by the program actually run; the same call with run_in_background passes; a part's call passes. The guides
(`kit.py guide done`, resume's "How you launch") print the background form where PLATFORM_RULES long_calls says so.

Run via: python3 -m unittest tests.test_bg1_background -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "kit" / "hooks"
sys.path.insert(0, str(HOOKS))
import kit_orchestrator_guard as guard  # noqa: E402

LAND = "python3 -I .kit/kit.py land cl11-one-board-token-per-machine-kept-across"
LONG = [
    "python3 -I .kit/kit.py done bg1-x",
    "python3 scripts/run_all_tests.py",
    "python3 scripts/run_all_tests.py --all 2>&1 | tail -20",
    "python3 -I .kit/device.py run --kind tests -- python3 scripts/run_all_tests.py",
    "python3 -m unittest tests.test_bg1_background -v",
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
    "python3 -I .kit/kit.py resume --role orchestrator",
    "echo python3 -I .kit/kit.py land x",
    "cat tests/test_bg1_background.py",
]


def kit_module():
    spec = importlib.util.spec_from_file_location("kit_bg1", ROOT / "scripts" / "kit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hook(tool_input, role, platform="web"):
    """The real entry Claude Code runs: .kit/hook.py <platform> PreToolUse, a Bash call on stdin."""
    data = {"tool_name": "Bash", "session_id": "bg1-test-%s" % uuid.uuid4().hex[:8], "cwd": str(ROOT),
            "tool_input": tool_input}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HARMONIZE_", "CLAUDE_CODE_REMOTE"))}
    env.update({"KIT_TEST": "1", "KIT_ROLE": role, "CLAUDE_PROJECT_DIR": str(ROOT)})
    p = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hook.py"), platform, "PreToolUse"],
                       input=json.dumps(data), capture_output=True, text=True, timeout=60, env=env, cwd=str(ROOT))
    return p.returncode, p.stderr


class Guard(unittest.TestCase):
    def v(self, cmd, bg=None, orch=True):
        ti = {"command": cmd}
        if bg is not None:
            ti["run_in_background"] = bg
        return guard.verdict({"tool_name": "Bash", "tool_input": ti}, str(ROOT), orch)

    def test_I1_foreground_land_from_the_orchestrator_is_refused_with_the_background_form(self):
        why = self.v(LAND)
        self.assertTrue(why, "a foreground kit.py land from the orchestrator must be refused")
        self.assertIn("kit.py land", why)
        self.assertIn("run_in_background: true", why)
        self.assertIn("notification", why)

    def test_stress_I1_land_hidden_behind_cd_env_and_a_pipe_is_still_refused(self):
        for cmd in ("cd /home/user/board && KIT_STALE_OK=1 " + LAND + " 2>&1 | tail -5",
                    "./scripts/kit.py land x", "timeout 900 python3 -u scripts/kit.py land x",
                    "nohup " + LAND + " > /tmp/x.log 2>&1 &", LAND + " &", "(" + LAND + ")"):
            self.assertTrue(self.v(cmd), cmd)
        self.assertTrue(self.v(LAND, bg=False), "run_in_background false is the foreground")

    def test_I2_the_same_call_in_the_background_passes_and_a_part_passes(self):
        self.assertIsNone(self.v(LAND, bg=True))
        self.assertIsNone(self.v(LAND, orch=False), "a part's foreground land passes")
        for cmd in LONG:
            self.assertIsNone(self.v(cmd, bg=True), cmd)
            self.assertIsNone(self.v(cmd, orch=False), cmd)

    def test_stress_I2_a_truthy_string_is_not_the_background_flag(self):
        self.assertTrue(self.v(LAND, bg="true"), "only the boolean true is the background form")

    def test_I3_done_tests_and_step_complete_are_refused_in_the_foreground(self):
        for cmd in LONG:
            self.assertTrue(self.v(cmd), cmd)

    def test_stress_I3_long_call_after_a_short_one_in_the_same_command(self):
        self.assertTrue(self.v("git fetch origin main; python3 -m pytest tests/test_x.py"))
        self.assertTrue(self.v("git status && python3 tests/test_bg1_background.py"))
        self.assertTrue(self.v("ls\npython3 -I .kit/kit.py done p"))

    def test_I4_a_command_that_only_names_them_passes(self):
        for cmd in SHORT:
            self.assertIsNone(self.v(cmd), cmd)

    def test_stress_I4_quoted_or_commented_names_pass(self):
        for cmd in ("git log --grep 'kit.py land' -n 3", "ls  # then python3 -I .kit/kit.py land x",
                    "python3 -c 'print(\"run_all_tests.py\")'", "sed -n 1,5p tests/test_bg1_background.py | head",
                    "printf 'a && python3 scripts/run_all_tests.py'"):
            self.assertIsNone(self.v(cmd), cmd)
        # the same words, run instead of named, are refused: the hook reads the program, not the text
        for named, run in (("ls  # then python3 -I .kit/kit.py land x", "ls; python3 -I .kit/kit.py land x"),
                           ("printf 'a && python3 scripts/run_all_tests.py'", "printf a && python3 scripts/run_all_tests.py")):
            self.assertIsNone(self.v(named), named)
            self.assertTrue(self.v(run), run)

    def test_I6_the_guides_print_the_background_form_on_web_and_cli_only(self):
        kit = kit_module()
        for pl, want in (("web", True), ("cli", True), ("agy", False), ("generic", False)):
            with mock.patch.object(kit, "_platform", lambda p=None, _pl=pl: _pl):
                launch = "\n".join(kit._launch_workflow())
                self.assertEqual("run_in_background: true" in launch, want, pl)
                if want:
                    self.assertIn("kit.py land", launch)
                    self.assertIn("run_all_tests.py", launch)
        with mock.patch.object(kit, "_platform", lambda p=None: "web"):
            done = kit.guide("done")
        self.assertIn("run_in_background: true", done)
        self.assertIn("kit.py done", done)

    def test_stress_I6_every_platform_has_a_long_calls_row_that_agrees_with_the_hook_table(self):
        kit = kit_module()
        sys.path.insert(0, str(ROOT / "kit"))
        import hook as hook_table  # noqa: E402
        rows = kit.PLATFORM_RULES["long_calls"]
        guarded = set()
        for ev, script, matchers, *_ in hook_table.TABLE:
            if ev == "PreToolUse" and script == "kit_orchestrator_guard.py":
                guarded = {pl for pl, m in matchers.items() if "Bash" in str(m)}
        for pl in ("web", "cli", "agy", "cloud", "arena", "generic"):
            self.assertIn(rows[pl], ("background", "foreground"), pl)
            self.assertEqual(rows[pl] == "background", pl in guarded,
                             "%s: the guide says background exactly where the hook refuses the foreground" % pl)


class RealHook(unittest.TestCase):
    """I7 [goal]: this repo's own hook entry, as the live orchestrator's Claude Code calls it."""

    def test_I7_the_real_hook_refuses_the_foreground_land_and_passes_the_background_one(self):
        # this repo's own settings and installed copy, read here: Bash reaches .kit/hook.py, whose table sends it to the
        # installed orchestrator guard on web, and that guard refuses the foreground land
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        pre = settings["hooks"]["PreToolUse"]
        self.assertTrue(any("Bash" in m.get("matcher", "") and ".kit/hook.py" in json.dumps(m) for m in pre))
        spec = importlib.util.spec_from_file_location("kit_hook_installed", ROOT / ".kit" / "hook.py")
        table = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(table)
        self.assertTrue(any(ev == "PreToolUse" and s == "kit_orchestrator_guard.py" and "Bash" in m.get("web", "")
                            for ev, s, m, *_ in table.TABLE))
        spec = importlib.util.spec_from_file_location("kit_guard_installed", ROOT / ".kit" / "hooks" / "kit_orchestrator_guard.py")
        installed = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installed)
        call = lambda ti: installed.verdict({"tool_name": "Bash", "tool_input": ti}, str(ROOT), True)
        self.assertIn("run_in_background: true", call({"command": LAND}) or "")
        self.assertIsNone(call({"command": LAND, "run_in_background": True}))
        self.assertIsNone(installed.verdict({"tool_name": "Bash", "tool_input": {"command": LAND}}, str(ROOT), False))
        rc, err = hook({"command": LAND}, "orchestrator")
        self.assertEqual(rc, 2, err)
        self.assertIn("run_in_background: true", err)
        self.assertNotIn("fraction of the tokens", err)
        rc, err = hook({"command": LAND, "run_in_background": True}, "orchestrator")
        self.assertEqual(rc, 0, err)
        rc, err = hook({"command": LAND}, "part")
        self.assertEqual(rc, 0, err)

    def test_stress_I7_the_real_hook_on_cli_refuses_the_suite_and_passes_a_grep(self):
        rc, err = hook({"command": "python3 scripts/run_all_tests.py --all"}, "orchestrator", "cli")
        self.assertEqual(rc, 2, err)
        rc, err = hook({"command": 'grep -c "run_all_tests.py" AGENTS.md'}, "orchestrator", "cli")
        self.assertEqual(rc, 0, err)


if __name__ == "__main__":
    unittest.main()
