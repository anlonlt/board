"""K1: the kit's checks test what they claim.

P0.5 the plan's silent drops; P0.6 each ledger check fails under its own break; G1 a session's first write to a kit
file names the suites that guard it; OW1 a job's outcome watch, read from each session's transcript.

Run via: python3 -m unittest tests.test_k1_checks_that_check -v
"""
import importlib.util
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


plan_drops = _load("plan_drops", "scripts/plan_drops.py")

STATUS = """### 0.3 Status table

| PR | Title | Author | Verifier | Parallel-safe | Status |
|---|---|---|---|---|---|
| P1.3b | landed | a | b | yes | done |
| P1.5a | review a | a | b | yes | done |
| P1.5b | review b | a | b | yes | done (to verify) |
| P5.2 | pillars | a | b | no | todo |

### 0.4 Jobs
"""


def plan(b_rows, f_rows, sup_rows="| `rm2` a red | P0.3 stops filing RED posts at all |"):
    return STATUS + """
## Appendix B: what happens to each `done` check

| # | Check | Fate |
|---|---|---|
%s

## Appendix C: next

## Appendix F: open board steps

**Built in:** goals.

| Post | Its goal | Built into | The source's Done when |
|---|---|---|---|
%s

**Superseded:** closed.

| Post | Why it is closed |
|---|---|
%s

**Owner questions:** x
""" % (b_rows, f_rows, sup_rows)


class PlanDrops(unittest.TestCase):
    """P0.5 (owner, 2026-12-08): every retire names a reason, every closed row names its source's Done-when items."""

    def test_I1_the_plan_has_no_silent_drop(self):
        with open(os.path.join(ROOT, "docs", "CLEANUP-PLAN.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(plan_drops.drops(text), [])
        self.assertTrue(plan_drops.retire_drops(text) == [] and len(plan_drops.rows(text, "## Appendix B", "## Appendix C")) >= 19)

    def test_I1_a_retire_with_no_reason_is_listed(self):
        text = plan("| 4 | `check_asked` | retire |\n| 6 | `check_intent` | retire (replaced by the audit) |", "")
        got = plan_drops.retire_drops(text)
        self.assertEqual(len(got), 1)
        self.assertIn("check_asked", got[0])

    def test_stress_I1_a_bare_row_id_is_no_reason(self):
        text = plan("| 16 | `check_map` | retire (P3.3) |\n| 17 | `check_reach` | Retire; P3.3. |", "")
        self.assertEqual(len(plan_drops.retire_drops(text)), 2)

    def test_I1_a_closed_row_names_its_done_when(self):
        rows = ("| `bt2` gaps | one fact | P1.3b | |\n"                          # closed, nothing named
                "| `cl74` review | flow | P1.5 | met 1, 2 |\n"                    # closed through P1.5a/b, named
                "| `fb1` bug | fixes | P4.1 + P5.2 | |")                         # open: P5.2 is todo
        got = plan_drops.built_in_drops(plan("", rows))
        self.assertEqual([g.split("`")[1] for g in got], ["bt2"])

    def test_stress_I1_a_row_with_no_column_and_none_without_because(self):
        rows = ("| `cl70` merged | same | P1.3b |\n"
                "| `bt3` batch | writes | P1.3b | none |")
        self.assertEqual(len(plan_drops.built_in_drops(plan("", rows))), 2)

    def test_stress_I1_none_said_for_a_post_that_has_a_list(self):
        rows = "| `cl63` take | runner | P1.3b | none, because its post has no Done-when list |"
        self.assertEqual(plan_drops.built_in_drops(plan("", rows), lists={"cl63": False}), [])
        self.assertEqual(len(plan_drops.built_in_drops(plan("", rows), lists={"cl63": True})), 1)

    def test_stress_I1_a_superseded_row_with_no_reason(self):
        self.assertEqual(len(plan_drops.superseded_drops(plan("", "", "| `rm2` a red | P0.3 |"))), 1)

    def test_I1_the_command_says_each_drop_and_fails(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
            fh.write(plan("| 9 | `record_step_fix` | retire |", "| `bt2` gaps | fact | P1.3b | |"))
        try:
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "plan_drops.py"), "--plan", fh.name,
                                "--mirror", ""], capture_output=True, text=True)
        finally:
            os.unlink(fh.name)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stdout.strip().splitlines()), 2)

    def test_I1_real_the_board_copy_agrees_with_the_plan(self):
        """Real data: each "none" the plan says is checked against the post in the board's git copy."""
        with open(os.path.join(ROOT, "docs", "CLEANUP-PLAN.md"), encoding="utf-8") as fh:
            text = fh.read()
        i = text.find("## Appendix F")
        names = [plan_drops.re.findall(r"`([^`]+)`", c[0])[0]
                 for c in plan_drops.rows(text[i:], "**Built in:**", "**Superseded:**")]
        lists = plan_drops.mirror_lists(names)
        if lists is None:
            self.skipTest("no origin/board-mirror in this clone")
        self.assertEqual(plan_drops.built_in_drops(text, lists), [])


if __name__ == "__main__":
    unittest.main()
