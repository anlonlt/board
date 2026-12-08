"""P3.4d: the P3.4c follow-ups. `hook_format` gives the hook table a session installs (no row keyed by the platform's
name but the welcome's display label); on the web the "is this part alive" check reads its own mechanism (CL64's record
and heartbeats), never `claude agents`, which sees only the container; guide.situation asks `message`, not `web`/`cli`;
and no code outside kitcore/platform.py compares a detected platform with a platform's name (B2)."""
import ast
import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kitcore import platform as P  # noqa: E402


def load():
    spec = importlib.util.spec_from_file_location("kit_p34d", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load()


class HookFormat(unittest.TestCase):
    def test_hook_format_is_a_capability_and_agrees_with_hooks(self):
        self.assertEqual(P.CAPABILITIES["hook_format"], ("claude_settings", "agy_hooks", "none"))
        for pl, prof in P.PLATFORM_PROFILES.items():
            with self.subTest(pl):
                self.assertEqual(prof["hooks"], prof["hook_format"] != "none")

    def test_hook_runtime_is_derived_and_the_welcome_is_the_only_label(self):
        self.assertEqual(set(P.LABEL_ROWS), {"welcome_runtime"})
        self.assertIn("hook_runtime", P.ROW_FROM_CAPS)
        self.assertEqual(P.PLATFORM_RULES["hook_runtime"],
                         {"web": "web", "cli": "cli", "agy": "agy", "cloud": None, "arena": None, "generic": None,
                          "agy_web": None, "gemini_tasks": None})

    def test_a_new_platform_with_claude_hooks_and_no_session_api_gets_the_cli_table(self):
        prof = dict(P.PLATFORM_PROFILES["generic"], hooks=True, hook_format="claude_settings")
        self.assertEqual(P.ROW_FROM_CAPS["hook_runtime"](prof), "cli")


class WebLiveness(unittest.TestCase):
    def test_web_reads_its_record_and_heartbeats_cli_keeps_claude_agents(self):
        self.assertEqual(P.PLATFORM_RULES["alive_check"]["web"], "session_record")
        self.assertEqual(P.PLATFORM_RULES["alive_check"]["cli"], "claude_agents")

    def test_web_never_runs_claude_agents(self):
        with mock.patch.object(kit._board_facts, "_claude_agents", side_effect=AssertionError("claude agents on the web")):
            self.assertIsNone(kit._board_facts._alive_for("web"))

    def test_cli_still_asks_claude_agents(self):
        with mock.patch.object(kit._board_facts, "_alive_sessions", return_value={"x-p1"}) as m:
            self.assertEqual(kit._board_facts._alive_for("cli"), {"x-p1"})
            self.assertTrue(m.called)


class Situation(unittest.TestCase):
    def test_was_here_follows_message_not_the_platform_name(self):
        posts_web = {"_orchestrator": {"session_id": "session_01ABC"}}
        posts_cli = {"_orchestrator": {"session_id": "proj-orchestrator"}}
        self.assertNotIn("first", kit._guide.situation(posts_web, {}, platform="web"))
        self.assertNotIn("first", kit._guide.situation(posts_cli, {}, platform="cli"))
        # a profile that messages by session API, under another name, reads the session id the same way
        new = dict(P.PLATFORM_PROFILES["cloud"], message="session_api")
        with mock.patch.dict(P.PLATFORM_PROFILES, {"cloud": new}):
            self.assertNotIn("first", kit._guide.situation(posts_web, {}, platform="cloud"))


# --------------------------------------------------------------------------------------------------- B2: the lint
DETECTORS = {"_platform", "detect", "platform_for", "_platform_for"}
NAMES = set(P.PLATFORMS) | set(P._PLATFORM_ALIASES)
BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "p34d_platform_compare_baseline.json")


def _is_detect(node):
    return isinstance(node, ast.Call) and (
        (isinstance(node.func, ast.Name) and node.func.id in DETECTORS) or
        (isinstance(node.func, ast.Attribute) and node.func.attr in DETECTORS))


def _names_platform(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value in NAMES
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(_names_platform(e) for e in node.elts)
    return False


def hits(path):
    """`file:function` for each comparison of a detected platform with a platform's name."""
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    out = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        bound = {t.id for n in ast.walk(fn) if isinstance(n, ast.Assign) and _is_detect(n.value)
                 for t in n.targets if isinstance(t, ast.Name)}
        for n in ast.walk(fn):
            if isinstance(n, ast.Compare):
                sides = [n.left] + list(n.comparators)
                if any(_is_detect(s) or (isinstance(s, ast.Name) and s.id in bound) for s in sides) and \
                        any(_names_platform(s) for s in sides):
                    out.append("%s:%s" % (os.path.relpath(path, ROOT), fn.name))
    return out


def all_hits():
    found = []
    for top in ("kit", "scripts"):
        for d, subs, fs in os.walk(os.path.join(ROOT, top)):
            subs[:] = [s for s in subs if s not in ("__pycache__", "vendor", "node_modules")]
            for f in fs:
                p = os.path.join(d, f)
                if f.endswith(".py") and os.path.relpath(p, ROOT) != os.path.join("kit", "kitcore", "platform.py"):
                    found += hits(p)
    found += hits(os.path.join(ROOT, "install.py"))
    return sorted(found)


class NoPlatformNameComparisons(unittest.TestCase):
    def test_the_lint_catches_a_comparison(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, dir=ROOT) as fh:
            fh.write("def f(x):\n    pl = _board_git._platform(x)\n    return pl == 'web'\n\n"
                     "def g():\n    return detect() in ('agy', 'cli')\n")
        try:
            self.assertEqual(len(hits(fh.name)), 2)
        finally:
            os.unlink(fh.name)

    def test_no_new_comparison_and_the_baseline_only_shrinks(self):
        with open(BASELINE, encoding="utf-8") as fh:
            allowed = json.load(fh)["allowed"]
        now = all_hits()
        self.assertEqual([h for h in now if h not in allowed], [], "compare a capability (platform.has/caps), not a name")
        self.assertEqual([a for a in allowed if a not in now], [], "a fixed comparison leaves the baseline")


if __name__ == "__main__":
    unittest.main()
