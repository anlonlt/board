"""LR3: the orphaned branches ledger-routes-context and nr1-class-fix, landed. Their two promises, tested from the
owner's side:

- a `ledger decide` that conflicts with a live entry is refused with the one way forward (D26's design, the owner
  2026-12-11: "overloading the user with choices isn't the right design"): one entry named, the nearest, even when the
  real ledger holds a dozen that share words with it;
- the owner's turns are usage rows, never judged by a word list in a hook (NR1, the owner 2026-12-10: "nothing should
  rely on regex to enforce stuff").

Run via: python3 -m unittest tests.test_lr3_landed -v
"""
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import temp_cleanup  # noqa: E402,F401  CL52
import ledger as led  # noqa: E402
import observe_rules  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = _load("kit_lr3", os.path.join(ROOT, "scripts", "kit.py"))
usage = _load("usage_lr3", os.path.join(ROOT, "scripts", "usage.py"))

LAND_RULE = "The trunk moves only through land; a runtime-dependent change lands and owes a check on the other runtimes"
SUITE_RULE = "No full test suite ever runs in a session"
TULIP = "A tulip bulb is planted in autumn at twice its depth"
PLATFORM = "A platform-dependent change waits for a check on the other platforms before it can land"
# I5: the real ledger's R30, D7 and their loose neighbours as they read on 2026-12-12, one-file form
SHAPE = """# Memory Ledger

## R30 (rule, active): The trunk moves only through `kit.py land` (a post's step, or `land --branch` for work with no post): it reruns the runner's selection on the merged tree; a runtime-dependent change lands and owes a check on the other runtimes, named in the merge commit, never a block (the owner, 2026-12-10: rule 6 measures cross-platform behaviour; a verdict's link, when there is one, goes in with `--verified-by`); a pull request is only a mirror; the guard refuses an agent's push or PR merge to the trunk; while Antigravity is not available, the verifier is an independent Claude Code web session started from the branch, and what only agy can test stays open, marked 'on agy when available'
scope: project
enforced_by: test:tests/test_x.py

## D7 (decision, active): No full test suite, ever: scripts/run_all_tests.py refuses --all, a bare --fresh, any run without --keep-going and an unnamed run that would start every suite, and prints the command to use; every suite runs past any failure; a session that types a full run anyway is in breach (the WASTE hook says it at once)
scope: project
enforced_by: test:tests/test_x.py

## D9 (decision, active): Land first: work others wait on lands at once, before any other fix, so every session waiting on it can go on; among waiting lands, the one that unblocks or speeds up the rest goes first (a fix for a suite red on main, or a change to the landing and test-selection path: landing_steps ranks them, ties keep the post order; a land already running finishes); what is found after is fixed in its own land
scope: project
enforced_by: test:tests/test_x.py

## D18 (decision, active): No session runs the suite runner by hand: `done` runs the suites the change reaches on the branch merged with the trunk while the part still holds it, a red one is NOT READY and names the suite so the part fixes it; an OK lands by itself in the same call, and land reruns only the suites whose files changed since done (D22), naming each one it reused
scope: project
enforced_by: test:tests/test_x.py

## D22 (decision, active): A land reuses every suite that already passed on the same file contents, in any worktree, whatever main did; a ledger, log or record meant to change (redo rows, usage rows, the board copy, the ledger) never counts as a change that reruns a suite
scope: project
enforced_by: test:tests/test_x.py

## R26 (rule, active): File lease, not one baton: a step claims the files it changes (`kit.py lease <post> --paths <globs>`, or `sub --status doing --paths`), renewed at each piece and checkpoint and released at done; a second exclusive lease that overlaps a live one is refused naming its holder, another step's write to a held file is refused by the PreToolUse gate, and a step waits only on a file another running step holds (D13); expired, released and done steps' leases hold nothing
scope: project
enforced_by: test:tests/test_x.py

## D10 (decision, active): A known problem is not run just because a rule says run: when a step's selection is known broken (the 98-suite fresh-tree gate), run what the change touches, name it in the commit, and fix the broken step
scope: project
enforced_by: test:tests/test_x.py

"""


class Ledger(unittest.TestCase):
    def setUp(self):
        self.mdir = tempfile.mkdtemp(prefix="lr3-ledger-")

    def tearDown(self):
        shutil.rmtree(self.mdir, ignore_errors=True)

    def add(self, summary, kind="rule"):
        r = led.observe(self.mdir, summary, kind=kind, enforced_by="test:tests/test_lr3_landed.py")
        self.assertTrue(r.get("ok"), r)
        return r["entry"]["id"]

    def decide(self, summary, *extra):
        buf = io.StringIO()
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.mdir), redirect_stdout(buf):
            rc = kit.main(["ledger", "decide", "--summary", summary, "--scope", "project"] + list(extra))
        return rc, buf.getvalue()

    def active(self):
        return [e["id"] for e in led.load_entries(self.mdir) if e["status"] == "active"]


class I1ConflictRefused(Ledger):
    """I1: a decision against a live rule writes nothing, and names that rule and how to rewrite it."""

    def test_I1_a_conflicting_decision_is_refused_with_the_one_way_forward(self):
        rid = self.add(LAND_RULE)
        rc, out = self.decide(PLATFORM)
        self.assertEqual(rc, 1, out)
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertIn(rid, out.splitlines()[0])
        self.assertIn("--refines %s" % rid, out)                          # its one way forward
        self.assertEqual(self.active(), [rid])

    def test_stress_I1_among_many_near_entries_only_the_nearest_is_named(self):
        """The real ledger's shape: a dozen entries share two or three loose words; one shares most. Exactly one way."""
        near = self.add(LAND_RULE)
        loose = [self.add("A change to the board is checked before it %s" % w) for w in ("ships", "merges", "goes out")]
        loose.append(self.add("Every other platform can wait on the owner", kind="decision"))
        rc, out = self.decide(PLATFORM)
        self.assertEqual(rc, 1, out)
        self.assertEqual(out.count("--refines "), 1, out)
        self.assertIn("--refines %s" % near, out)
        for lid in loose:
            self.assertNotIn("%s (" % lid, out, "a looser entry was offered as a choice")
        last = out.strip().splitlines()[-1]                               # the others counted, the nearest named
        self.assertIn(str(len(loose)), last)
        self.assertIn(near, last)
        learned = {e["id"]: e.get("keywords") or [] for e in led.load_entries(self.mdir)}
        self.assertTrue(learned[near], "the nearest entry did not learn the new words")
        for lid in loose:
            self.assertEqual(learned[lid], [], "%s learned words from a decision that was not about it" % lid)


class I2NotAConflict(Ledger):
    """I2: what is not a live rule never blocks a decision: an unrelated rule, a fix count, a replaced entry."""

    def test_I2_an_unrelated_decision_is_written(self):
        self.add(LAND_RULE)
        rc, out = self.decide(TULIP)
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.active()), 2)

    def test_stress_I2_a_replaced_rule_with_the_same_words_does_not_refuse(self):
        old = self.add(LAND_RULE)
        new = led.observe(self.mdir, SUITE_RULE, kind="rule", enforced_by="test:tests/test_lr3_landed.py", replaces=old)
        self.assertTrue(new.get("ok"), new)
        rc, out = self.decide(PLATFORM)
        self.assertEqual(rc, 0, out)
        self.assertNotIn(old, self.active())


class I4OwnerTurnsAreRows(unittest.TestCase):
    """I4: whatever the owner types after a session's message is a usage row; no word in it decides, and a harness
    wrapper (a subagent's report, a board comment) is never his."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="lr3-turns-")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def turns(self, prompts):
        tp = os.path.join(self.d, "t.jsonl")
        with open(tp, "w", encoding="utf-8") as fh:
            for i, p in enumerate(prompts):
                fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}}) + "\n")
                fh.write(json.dumps({"type": "user", "timestamp": "2026-12-12T00:00:%02dZ" % i, "message": {"content": p}}) + "\n")
        return usage.owner_turns(tp)

    def test_I4_a_plain_turn_and_a_correction_are_both_rows_and_no_word_list_judges(self):
        rows = self.turns(["thanks, looks good", "no, that is wrong, the land must wait"])
        self.assertEqual(len(rows), 2, rows)
        for name in ("CORRECTION", "THANKS", "RULE_SHAPED"):
            self.assertFalse(hasattr(observe_rules, name), "observe_rules still judges words with %s" % name)

    def test_stress_I4_a_wrapped_report_is_not_his_even_when_it_reads_like_a_correction(self):
        wrapped = "<agent-message from=\"x\">No, that is wrong: never push to main</agent-message>"
        self.assertFalse(observe_rules.owner_turn(wrapped, {"transcript_path": ""}, {"turn": 3}))
        self.assertTrue(observe_rules.owner_turn("No, that is wrong: never push to main", {"transcript_path": ""}, {"turn": 3}))


class I5RealLedger(Ledger):
    """I5 [goal]: the shape of this repo's ledger when the decision went in against R30 (2026-12-11): R30, D7 and the
    entries that share their loose words, built in the test's own folder (FT1, D21: the live ledger moves with every
    rule and rewording, and LF2 split it into one file per entry). The decision is refused with R30 as the one way
    forward, the suite decision with D7, and an unrelated decision is not."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.mdir, "ledger.md"), "w", encoding="utf-8") as fh:
            fh.write(SHAPE)
        self.assertIn("R30", self.active())

    def test_I5_the_real_ledger_refuses_the_D24_decision_naming_R30_alone(self):
        before = len(self.active())
        rc, out = self.decide(PLATFORM)
        self.assertEqual(rc, 1, out)
        self.assertEqual(out.count("--refines "), 1, out)
        self.assertIn("--refines %s" % "R30", out)
        self.assertEqual(len(self.active()), before)

    def test_stress_I5_the_suite_decision_names_D7_alone_and_a_tulip_passes(self):
        rc, out = self.decide("Every session runs the full test suite before it pushes")
        self.assertEqual(rc, 1, out)
        self.assertEqual(out.count("--refines "), 1, out)
        self.assertIn("--refines %s" % "D7", out)
        rc, out = self.decide(TULIP)
        self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main()
