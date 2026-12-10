"""A1f: the web clerk is the kit's, on Haiku at low effort, and the platform matrix says who starts whom.

Found 2026-12-10 (docs/cleanup/artifact-tool-2026-12-10.md): the web clerks BC1-BC32 ran on Haiku only because
Harmonize's own scripts/next-clerk.py said so; the kit's `handover.py --role clerk` built a web `create_session` call
with no `model`, so a clerk it started ran on the caller's model (Opus). The terminal path already passes `--model`.

Run via: python3 -m unittest tests.test_a1f_web_clerk -v
"""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))
spec = importlib.util.spec_from_file_location("kit_handover_a1f", ROOT / "kit" / "handover.py")
handover = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handover)
from kitcore import platform as P   # noqa: E402


class WebCall(unittest.TestCase):
    def test_clerk_on_haiku_low_by_default(self):
        call = handover.web_call("clerk", "demo-clerk", 2, "prompt", {}, {})
        self.assertEqual(call["model"], "haiku")
        self.assertEqual(call["effort"], "low")
        self.assertEqual(call["tags"], ["board-clerk"])

    def test_clerk_model_from_config(self):
        k = {"claude_cli_roles": {"clerk": {"model": "sonnet", "effort": "medium"}}}
        call = handover.web_call("clerk", "demo-clerk", 2, "prompt", {}, k)
        self.assertEqual((call["model"], call["effort"]), ("sonnet", "medium"))

    def test_orchestrator_inherits(self):
        call = handover.web_call("orchestrator", "demo-orchestrator", 3, "prompt", {}, {})
        self.assertNotIn("model", call)          # inherit = no model on the call
        self.assertNotIn("effort", call)
        self.assertEqual(call["tags"], ["orchestrator"])

    def test_environment_kept(self):
        k = {"web_env": {"on": True, "environment_id": "env_x"}}
        self.assertEqual(handover.web_call("clerk", "d", 2, "p", {}, k)["environment_id"], "env_x")


class WhoStartsWhom(unittest.TestCase):
    def test_axis_declared(self):
        self.assertIn("clerk_start", P.CAPABILITIES)
        for pl, prof in P.PLATFORM_PROFILES.items():
            self.assertIn(prof["clerk_start"], P.CAPABILITIES["clerk_start"], pl)

    def test_values(self):
        rows = P.PLATFORM_PROFILES
        self.assertEqual(rows["web"]["clerk_start"], "clerk_starts_orchestrator")   # clerk template, ORCH_IDLE
        self.assertEqual(rows["cli"]["clerk_start"], "orchestrator_starts_clerk")   # claude --bg -n <slug>-clerk
        self.assertEqual(rows["agy"]["clerk_start"], "orchestrator_starts_clerk")   # invoke_subagent Board Clerk
        self.assertEqual(rows["cloud"]["clerk_start"], "none")


if __name__ == "__main__":
    unittest.main()
