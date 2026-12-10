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
    """A behaviour row computed from capability values (D1, P3.4c), never a declared capability."""
    def test_not_a_declared_capability(self):
        self.assertNotIn("clerk_start", P.CAPABILITIES)
        for prof in P.PLATFORM_PROFILES.values():
            self.assertNotIn("clerk_start", prof)

    def test_values(self):
        row = P.PLATFORM_RULES["clerk_start"]
        self.assertEqual(row["web"], "clerk_starts_orchestrator")   # the Artifact's comment wake; clerk template
        self.assertEqual(row["cli"], "orchestrator_starts_clerk")   # claude --bg -n <slug>-clerk
        self.assertEqual(row["agy"], "orchestrator_starts_clerk")   # invoke_subagent Board Clerk
        for pl in ("cloud", "arena", "generic", "agy_web", "gemini_tasks"):
            self.assertEqual(row[pl], "none", pl)

    def test_follows_capabilities_not_names(self):
        fn = P.ROW_FROM_CAPS["clerk_start"]
        web = dict(P.PLATFORM_PROFILES["web"])
        self.assertEqual(fn(web), "clerk_starts_orchestrator")
        web["board_io"] = "local_http"                             # a web runtime with a local board: no Artifact wake
        self.assertEqual(fn(web), "none")


if __name__ == "__main__":
    unittest.main()
