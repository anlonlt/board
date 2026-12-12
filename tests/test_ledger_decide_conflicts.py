"""`kit.py ledger decide` refuses a decision that conflicts with a live entry: no entry is written, the first line names
each conflict, and the one way forward is to rewrite it (2026-12-11: D24 went in against R30, its conflict buried in JSON).
The old entry learns the new words (`keywords:`), so the next search with them finds it."""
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

    def test_a_conflicting_decision_writes_no_entry_and_names_one_way_first(self):
        rc, out = self.decide()
        self.assertEqual(rc, 1)
        first = out.splitlines()[0]
        self.assertTrue(first.startswith("REFUSED"), out)
        self.assertIn("%s (%s)" % (self.rid, RULE), first)
        self.assertIn("test:tests/test_ledger_decide_conflicts.py", out)        # the check of the rule it met
        self.assertIn("--refines %s" % self.rid, out)                           # its one way forward
        for menu in ("--replaces", "--keeps"):
            self.assertNotIn(menu, out)
        self.assertEqual(self.ids(), [self.rid], "a refused decision wrote an entry")

    def test_after_a_refusal_the_old_entry_carries_the_new_words_and_a_search_finds_it(self):
        self.assertEqual(led.search(led.load_entries(self.mdir), "platform"), [])
        self.decide()
        old = led.load_entries(self.mdir)[0]
        self.assertTrue({"platform", "wait"} <= set(old["keywords"]), old)
        self.assertIn("keywords: ", open(led.ledger_path(self.mdir)).read())
        self.assertEqual([e["id"] for e in led.search(led.load_entries(self.mdir), "platforms")], [self.rid])
        from kitcore import find as _find
        none = {"phrase": "platforms", "hits": [], "searched": [], "more": {}}
        buf = io.StringIO()
        with mock.patch.object(_find, "find", return_value=none), \
                mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.mdir), redirect_stdout(buf):
            rc = kit.main(["find", "platforms"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("%s: %s" % (self.rid, RULE), buf.getvalue())

    def test_replaces_passes(self):
        rc, out = self.decide("--replaces", self.rid)
        self.assertEqual(rc, 0, out)
        self.assertNotIn(self.rid, self.ids())

    def test_refines_rewrites_it_and_its_old_words_still_find_it(self):
        rc, out = self.decide("--refines", self.rid)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ids(), [self.rid])
        e = led.load_entries(self.mdir)[0]
        self.assertEqual(e["summary"], DECISION)
        old_words = "trunk runtimes"                                            # from RULE, its old summary
        self.assertEqual([x["id"] for x in led.search([e], old_words)], [self.rid])


class Words(unittest.TestCase):
    def test_a_plural_or_verb_s_is_one_word(self):
        self.assertEqual(led._keywords("lands land runtimes runtime"), {"land", "runtime"})
        old = {"id": "R1", "kind": "rule", "status": "active", "scope": ["project"], "summary": "A runtime lands first",
               "keywords": ["platform"]}
        self.assertEqual([c["id"] for c in led.find_conflicts([old], "the platforms land", ["project"])], ["R1"])


if __name__ == "__main__":
    unittest.main()
