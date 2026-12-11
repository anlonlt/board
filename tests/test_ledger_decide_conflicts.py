"""`kit.py ledger decide` refuses a decision that conflicts with a live entry: nothing is written, and the first line of
its output names each conflict (2026-12-11: D24 went in against R30 because the conflict sat in JSON past a `tail`)."""
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import temp_cleanup  # noqa: E402,F401  CL52
import ledger as led  # noqa: E402


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_decide_conflicts", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load_kit()
RULE = "The trunk moves only through land; a runtime-dependent change lands and owes a check on the other runtimes"
DECISION = "A platform-dependent change waits for a check on the other platforms before it can land"


class DecideRefusesConflicts(unittest.TestCase):
    def setUp(self):
        self.mdir = tempfile.mkdtemp(prefix="decide-conflicts-")
        r = led.observe(self.mdir, RULE, kind="rule", enforced_by="test:tests/test_ledger_decide_conflicts.py")
        self.assertTrue(r.get("ok"), r)
        self.rid = r["entry"]["id"]

    def decide(self, *extra):
        buf = io.StringIO()
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.mdir), redirect_stdout(buf):
            rc = kit.main(["ledger", "decide", "--summary", DECISION, "--scope", "project"] + list(extra))
        return rc, buf.getvalue()

    def ids(self):
        return [e["id"] for e in led.load_entries(self.mdir) if e["status"] == "active"]

    def test_a_conflicting_decision_writes_nothing_and_says_so_first(self):
        before = open(led.ledger_path(self.mdir)).read()
        rc, out = self.decide()
        self.assertEqual(rc, 1)
        first = out.splitlines()[0]
        self.assertTrue(first.startswith("REFUSED"), out)
        self.assertIn("%s (%s)" % (self.rid, RULE), first)
        for way in ("--refines %s" % self.rid, "--replaces %s" % self.rid, "--keeps %s" % self.rid):
            self.assertIn(way, out)
        self.assertEqual(open(led.ledger_path(self.mdir)).read(), before, "a refused decision wrote the ledger")

    def test_keeps_both_stand(self):
        rc, out = self.decide("--keeps", self.rid, "--because", "both hold")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.ids()), 2)
        d = [e for e in led.load_entries(self.mdir) if e["kind"] == "decision"][0]
        self.assertEqual(d["keeps"], [self.rid])
        self.assertEqual(led.check_ledger(self.mdir).get("errors") or [], [])

    def test_replaces_retires_it(self):
        rc, out = self.decide("--replaces", self.rid)
        self.assertEqual(rc, 0, out)
        self.assertNotIn(self.rid, self.ids())

    def test_refines_rewrites_it(self):
        rc, out = self.decide("--refines", self.rid)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ids(), [self.rid])
        self.assertEqual(led.load_entries(self.mdir)[0]["summary"], DECISION)


class SameWord(unittest.TestCase):
    def test_runtime_is_platform_and_lands_is_land(self):
        self.assertEqual(led._keywords("runtimes runtime platforms lands"), {"platform", "land"})
        old = {"id": "R1", "kind": "rule", "status": "active", "scope": ["project"], "summary": "A runtime lands first"}
        self.assertEqual([c["id"] for c in led.find_conflicts([old], "the platform land waits", ["project"])], ["R1"])


if __name__ == "__main__":
    unittest.main()
