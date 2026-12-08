"""RED-EM2-LEDGER-CHECKS-2: a refusal of `done` counted by its kind never turns EM2 red on main.

7f1878c3 (RED-LR1's done) wrote ledger entry F99, `enforced_by: open`, theme "branch behind the trunk": done refused a
branch behind the trunk, record_refusal found no live entry of that theme naming a check (F84, the same theme, had been
archived into F47, "conflict with the trunk"), so it added one, and tests/test_em2_ledger_checks.py went red. RED-LR1
then gave F99 its check in place; these tests keep every kind done counts that way, so the next one cannot repeat it. The real ledger is read, never written: each write
goes to a throwaway copy.

    python3 -m unittest tests.test_red_em2_behind_trunk -v
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import kit  # noqa: E402
import ledger as led  # noqa: E402

MEM = os.path.join(ROOT, ".board", "memory")
F99 = ("the trunk moved since you started and your check fails merged with it (exit 1): /how-to/capture-warnings.html "
       "=========================== short test summary info ============================ FAILED te")


def live(mdir):
    return [e for e in led.load_entries(mdir) if e["status"] in led.LIVE]


def copy_of_real_memory(test):
    d = tempfile.mkdtemp(prefix="red-em2-")
    test.addCleanup(shutil.rmtree, d, True)
    shutil.copytree(MEM, os.path.join(d, ".board", "memory"))
    return d, os.path.join(d, ".board", "memory")


class BehindTheTrunk(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("KIT_NO_LEDGER", None)

    def test_I1_a_behind_the_trunk_refusal_adds_no_ledger_line(self):
        d, m = copy_of_real_memory(self)
        self.assertEqual(kit._posts.refusal_kind(F99), "branch behind the trunk")
        before = sorted(e["id"] for e in live(m))
        r = kit._posts.record_refusal("some-step", F99, root=d)
        self.assertTrue(r and r.get("checked"), r)
        self.assertEqual(sorted(e["id"] for e in live(m)), before, "the refusal wrote a ledger line")
        for e in live(m):
            if e["id"] in ("F36",):              # EM2's one honestly unchecked entry
                continue
            self.assertTrue(led.check_specs(e.get("enforced_by")), "%s names no check" % e["id"])

    def test_stress_I1_every_wording_of_behind_the_trunk_and_many_steps_add_nothing(self):
        d, m = copy_of_real_memory(self)
        before = len(live(m))
        texts = [F99, "the trunk moved since you started and done could not merge it in a throwaway copy (boom)",
                 "merge it first: origin/main is ahead", "your check fails merged with origin/main (exit 2)"]
        for i, t in enumerate(texts * 3):
            kit._posts.record_refusal("step-%d" % i, t, root=d)
        self.assertEqual(len(live(m)), before)
        # the guard is the checked entry, not a silent record_refusal: with it gone the same refusal is logged again
        led.replace(m, "F47", [e["id"] for e in live(m) if kit._posts.theme_norm(e.get("theme")) == "branch behind the trunk"][0])
        kit._posts.record_refusal("step-x", F99, root=d)
        new = [e for e in live(m) if e.get("source") == "step-x"]
        self.assertEqual([(e["theme"], e["enforced_by"]) for e in new], [("branch behind the trunk", "open")],
                         "the theme's entry was archived: its refusal must be counted again")


class CountedKinds(unittest.TestCase):
    def test_I2_each_kind_done_counts_has_one_live_checked_entry(self):
        by = {}
        for e in live(MEM):
            by.setdefault(kit._posts.theme_norm(e.get("theme")), []).append(e)
        self.assertIn("branch behind the trunk", kit._posts.DONE_COUNTED_KINDS)
        for kind in kit._posts.DONE_COUNTED_KINDS:
            got = by.get(kit._posts.theme_norm(kind), [])
            self.assertEqual(len(got), 1, (kind, [e["id"] for e in got]))
            self.assertTrue(kit._posts.theme_checked(led, MEM, kind), "%s: no live entry names its check" % kind)
            r = led.check_entry(ROOT, got[0], run=False)
            self.assertTrue(r["checks"], kind)
            self.assertNotIn("no longer", r["why"], "%s: %s" % (kind, r["why"]))

    def test_stress_I2_other_spellings_of_a_counted_kind_find_the_same_entry(self):
        for kind in kit._posts.DONE_COUNTED_KINDS:
            for spelt in (kind.title(), kind.replace(" ", "-") + ".", "  %s  " % kind.upper()):
                e = kit._posts.theme_checked(led, MEM, spelt)
                self.assertTrue(e, spelt)
                self.assertEqual(e["id"], kit._posts.theme_checked(led, MEM, kind)["id"], spelt)


class Goal(unittest.TestCase):
    def test_I4_the_real_ledger_passes_em2_again(self):
        import test_em2_ledger_checks as em2t
        res = unittest.TextTestRunner(stream=open(os.devnull, "w"), verbosity=0).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(em2t.I1Themes))
        self.assertTrue(res.wasSuccessful(), [str(f[1]).strip().splitlines()[-1] for f in res.failures + res.errors])

    def test_stress_I4_after_many_refusals_of_every_counted_kind_the_ledger_still_passes_em2(self):
        d, m = copy_of_real_memory(self)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KIT_NO_LEDGER", None)
            for i in range(3):
                for t in (F99, "the post is not on the board yet: its local copy differs",
                          "your branch carries another step: cl1"):
                    kit._posts.record_refusal("stress-%d" % i, t, root=d)
        bad = [e["id"] for e in live(m) if e["id"] != "F36" and not led.check_specs(e.get("enforced_by"))]
        self.assertEqual(bad, [], "live entries with no check after the refusals")


if __name__ == "__main__":
    unittest.main()
