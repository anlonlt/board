"""P0.3 (§ 0.1 rule 9): no rule in .board/memory/ledger.md is silently lost by a deletion or rename.

Uses kit/ledger.py check_ledger() and resolves every active entry's `enforced_by` anchors:
  - hook:<name>                 -> exists in kit/hooks or .kit/hooks
  - test:<file>[::Class[.meth]] -> file exists (and Class/method exists in AST when specified)
  - code:<file>[#text]          -> file exists (and anchor text exists in file when specified)
  - refusal:<file>#<text>       -> file exists and refusal text exists in file
"""
import ast
import importlib.util
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMORY_DIR = ROOT / ".board" / "memory"


def _load_ledger():
    spec = importlib.util.spec_from_file_location("kit_ledger_rules_kept", ROOT / "kit" / "ledger.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _check_test_symbol(path, sym):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parts = sym.split(".")
    nodes = tree.body
    for idx, part in enumerate(parts):
        match = None
        for n in nodes:
            if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == part:
                match = n
                break
        if match is None:
            return False
        if idx + 1 < len(parts):
            nodes = getattr(match, "body", [])
    return True


def find_broken_rules(root=ROOT, memory_dir=MEMORY_DIR):
    ledger = _load_ledger()
    res = ledger.check_ledger(str(memory_dir), root=str(root))
    errors = list(res.get("errors") or [])
    entries = ledger.load_entries(str(memory_dir), kit_root=str(root))
    for e in entries:
        if e.get("status") != "active":
            continue
        eid = e.get("id") or "?"
        for kind, target in ledger.check_specs(e.get("enforced_by")):
            if kind == "test":
                rel, _, sym = target.partition("::")
                p = Path(root) / rel
                if not p.is_file():
                    errors.append("%s: enforced_by test file missing: %s" % (eid, rel))
                elif sym and not (_check_test_symbol(p, sym) if rel.endswith(".py")
                                  else sym.split(".")[-1] in p.read_text(encoding="utf-8", errors="replace")):   # a JS test: by name
                    errors.append("%s: enforced_by test symbol missing: %s::%s" % (eid, rel, sym))
            elif kind in ("code", "refusal"):
                rel, _, anchor = target.partition("#")
                p = Path(root) / rel
                if not p.is_file():
                    errors.append("%s: enforced_by %s file missing: %s" % (eid, kind, rel))
                elif anchor:
                    body = p.read_text(encoding="utf-8", errors="replace")
                    if anchor not in body:
                        errors.append("%s: enforced_by %s anchor missing in %s: %r" % (eid, kind, rel, anchor))
    return errors


class RulesKeptTest(unittest.TestCase):
    def test_every_active_ledger_rule_anchor_exists(self):
        errors = find_broken_rules(ROOT, MEMORY_DIR)
        self.assertEqual(errors, [], "Broken enforced_by rules in .board/memory/ledger.md:\n  " + "\n  ".join(errors))


if __name__ == "__main__":
    unittest.main()
