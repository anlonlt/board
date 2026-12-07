"""P3.7 tests: Glossary UI screen labels in strings.en.json + board.template.html,
and CLI aliases (`kit.py job`, `track`, `tracks`, `item`, `blueprint`, `playbook`, `inspect`, `inspected`, `backup`)
with zero wire-key changes and full backward compatibility for existing commands.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


class TestGlossaryP37(unittest.TestCase):
    def test_ui_labels_in_strings_en_json_use_plain_glossary_words(self):
        rows = json.loads((ROOT / "kit" / "board" / "strings.en.json").read_text(encoding="utf-8"))
        en_set = {r["en"] for r in rows}
        for want in (
            "To do",
            "Waiting for you",
            "Updates",
            "Done",
            "Goals",
            "All goals",
            "Only the goals still moving",
            "Main AI",
            "Ask the Main AI",
            "Main AI changes",
            "Approve",
            "Approved",
            "Search posts or a task",
            "Filter by remote helper",
            "Show or hide the done tasks",
            "Reopen task",
            "Mark task Done",
        ):
            self.assertIn(want, en_set, "Missing P3.7 plain UI label in strings.en.json: %r" % want)

        for retired in ("Decisions", "All trains", "Only the trains still moving", "Ask the orchestrator", "Orchestrator changes", "Trains"):
            self.assertNotIn(retired, en_set, "Retired UI label still in strings.en.json: %r" % retired)

        # Wire keys and protocol literals remain unchanged in board.template.html
        html = (ROOT / "kit" / "board" / "board.template.html").read_text(encoding="utf-8")
        for keep in ('key: "todo"', 'key: "question"', 'key: "info"', 'key: "done"', '"_orchestrator"', '["trains", "Goals"]'):
            self.assertIn(keep, html, "Wire key/protocol literal altered: %r" % keep)

    def test_cli_aliases_registered_and_blueprint_matches_carte(self):
        import kit
        cmds = kit.parser_commands_src((ROOT / "scripts" / "kit.py").read_text(encoding="utf-8"))
        pairs = {
            "job": "step",
            "track": "train",
            "tracks": "trains",
            "item": "sub",
            "blueprint": "carte",
            "playbook": "ledger",
            "inspect": "review",
            "inspected": "reviewed",
            "backup": "save",
        }
        for alias, canon in pairs.items():
            self.assertIn(canon, cmds, "Canonical command missing: %r" % canon)
            self.assertIn(alias, cmds, "P3.7 CLI alias missing: %r" % alias)
            self.assertEqual(cmds[alias], cmds[canon], "Alias %r actions mismatch %r" % (alias, canon))

        # Live CLI parity: `kit.py blueprint` == `kit.py carte`, `kit.py playbook check` == `kit.py ledger check`
        r_carte = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "carte"], cwd=str(ROOT), capture_output=True, text=True, timeout=30)
        r_bp = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "blueprint"], cwd=str(ROOT), capture_output=True, text=True, timeout=30)
        self.assertEqual(r_carte.returncode, 0, r_carte.stderr)
        self.assertEqual(r_bp.returncode, 0, r_bp.stderr)
        self.assertEqual(r_bp.stdout, r_carte.stdout)

        r_pb = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "playbook", "check"], cwd=str(ROOT), capture_output=True, text=True, timeout=30)
        self.assertEqual(r_pb.returncode, 0, r_pb.stderr)
        self.assertTrue(json.loads(r_pb.stdout).get("ok"))


if __name__ == "__main__":
    unittest.main()
