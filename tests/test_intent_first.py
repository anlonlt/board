"""CL76: every part gets the idea first. The owner, 2026-11-27: "Every part needs to extrapolate, needs to stress test the
shit out of things, needs to get the idea of what I'm saying."

R6 was asked that every new step be measured against every open one; it linked steps by names, `after` and shared files,
wrote 7 fixture cases that all used those links, passed its own tests and its review, and missed the plain case: two steps
on one subject that name nothing in common (M14, then CL75). These tests are written from his intent, case by case
(I1..I7 on the CL76 post), each with a stress variant. CL80 moved the judging of whether each case is tested to the
check's own run (tests/test_intent_run.py, which also replays R6 with real asserting tests)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "r6_post.json")

R6_INTENT = """goal: "every new step is measured against every open one" (owner, 2026-11-26)
- I1: a step that names another (after, waits on) is ranked behind it
- I2: two steps touching the same files never run together
- I3 [outside]: two steps on the same subject that name nothing in common (M14, then CL75) are seen as overlapping
- I9 [goal]: the live board's open steps, ranked against each other (G1: his goal on real data)
real: the live board's open steps, ranked
"""
def r6():
    with open(FIX, encoding="utf-8") as fh:
        p = json.load(fh)
    p["_id"] = "r6-the-next-step-is-the-most-important-one"
    return p


def with_intent(p, text=R6_INTENT, at="2026-11-26T23:00:00Z"):
    it = kit.parse_intent(text)
    it["at"] = at
    it.setdefault("found", []) or it["found"].append("the fixture's own finding")   # an intent after FOUND_SINCE needs one
    it.setdefault("rules", []) or it["rules"].append("AGENTS.md: run the tests")    # and one rule (prompt step 0)
    return dict(p, intent=it)


class Cases(unittest.TestCase):
    def test_I4_not_covered_with_a_reason_needs_no_test(self):
        """I4: a case the plan leaves, with its reason, is accepted without a test."""
        text = R6_INTENT + "- I4: a step on another repo | not covered: no cross-repo board yet (CL56)\n"
        err = kit.check_intent(with_intent(r6(), text), code_at="")
        self.assertEqual(err, [])

    def test_stress_I4_every_case_not_covered_is_refused(self):
        """stress I4: a plan that "honestly" covers none of the cases is a plan that ignores what he meant: refused."""
        text = ('goal: "g"\n- I1: a | not covered: later\n- I2: b | not covered: later\n- I3 [outside]: c | not covered: '
                'later\nreal: none: no data\n')
        err = kit.check_intent(with_intent(r6(), text), code_at="")
        self.assertTrue(any("every case is `not covered`" in e for e in err), err)

    def test_stress_I4_not_covered_without_a_reason_is_refused(self):
        """stress I4: `not covered:` with nothing after it is refused, and the case is not silently skipped."""
        text = R6_INTENT + "- I4: a step on another repo | not covered:\n"
        err = kit.check_intent(with_intent(r6(), text), code_at="")
        self.assertTrue(any("I4 says `not covered` without a reason" in e for e in err), err)

    def test_I5_two_cases_refused(self):
        """I5: fewer than 3 cases is refused."""
        text = 'goal: "x"\n- I1: a\n- I2 [outside]: b\nreal: none: no data\n'
        err = kit.check_intent(with_intent(r6(), text), code_at="")
        self.assertTrue(any("2 case(s); at least 3" in e for e in err), err)

    def test_stress_I5_no_outside_case_no_goal_no_real(self):
        """stress I5: three cases that only restate the task (none [outside]), no goal, no real line: each refused."""
        text = "- I1: a\n- I2: b\n- I3: c\n"
        err = kit.check_intent(with_intent(r6(), text), code_at="")
        self.assertTrue(any("no case marked [outside]" in e for e in err), err)
        self.assertTrue(any("no `goal:` line" in e for e in err), err)
        self.assertTrue(any("no `real:` line" in e for e in err), err)

    def test_stress_I5_duplicate_ids(self):
        """stress I5: two cases with one id would let one test count for both: refused."""
        text = R6_INTENT + "- I3: again\n"
        err = kit.check_intent(with_intent(r6(), text), code_at="")
        self.assertTrue(any("used twice: I3" in e for e in err), err)

    def test_I6_intent_after_code_refused(self):
        """I6: the first code commit is older than the intent: refused."""
        err = kit.check_intent(with_intent(r6(), at="2026-11-27T01:00:00Z"), code_at="2026-11-27T00:10:00+00:00")
        self.assertTrue(any("after the step's first code commit" in e for e in err), err)

    def test_stress_I6_timezones_compared_as_instants(self):
        """stress I6: a commit at 20:30 -04:00 is 00:30Z, after an intent at 00:10Z: accepted (a string compare would refuse)."""
        err = kit.check_intent(with_intent(r6(), at="2026-11-27T00:10:00Z"), code_at="2026-11-26T20:30:00-04:00")
        self.assertEqual(err, [])

    def test_stress_I6_editing_the_intent_keeps_its_first_date(self):
        """stress I6: an intent refined later keeps the date it was first written; the change is dated apart."""
        first = kit.stamp_intent(kit.parse_intent(R6_INTENT), None)
        later = kit.stamp_intent(kit.parse_intent(R6_INTENT + "- I4: more\n"), dict(first, at="2026-11-26T22:00:00Z"))
        self.assertEqual(later["at"], "2026-11-26T22:00:00Z")
        self.assertNotEqual(later["updated_at"], "2026-11-26T22:00:00Z")

    def test_I7_review_asks_first_with_the_cases(self):
        """I7: the review prompt opens with "does it do what he meant", with every case, before any rerun of the bars."""
        p = with_intent(r6())
        brief = kit.review_brief(p, seed=1)
        first = brief.strip().splitlines()[0]
        self.assertIn("does it do what he meant", first)
        for cid in ("I1", "I2", "I3 [outside]"):
            self.assertIn("- %s" % cid, brief)
        self.assertLess(brief.index("I3 [outside]"), brief.index("recheck:"))

    def test_stress_I7_review_of_a_step_with_no_intent_still_asks(self):
        """stress I7: an old step with no intent: the review still asks his meaning first, and says the intent is missing."""
        brief = kit.review_brief(r6(), seed=1)
        self.assertIn("does it do what he meant", brief.strip().splitlines()[0])
        self.assertIn("no intent written", brief)

    def test_stress_I7_every_platform_review_guide_asks_first(self):
        """stress I7: the review guides of agy, claude web and claude-cli ask it before "Does it hold"."""
        for rel in ("kit/consultant.template.md", "kit/claude/consultant.template.md", "kit/claude-cli/consultant.template.md"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                t = fh.read()
            self.assertIn("does it do what he meant?", t, rel)
            self.assertLess(t.index("does it do what he meant?"), t.index("1. **Does"), rel)


class Templates(unittest.TestCase):
    def test_I1_every_part_template_asks_intent_before_code(self):
        """I1: the part prompt on every platform asks the intent first, with the command that sends it."""
        for rel in ("kit/part.template.md", "kit/claude/part.template.md", "kit/claude-cli/part.template.md"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                t = fh.read()
            self.assertIn("Intent first, before any code", t, rel)
            self.assertIn("kit.py intent <POST_ID>", t, rel)
            self.assertIn("[outside]", t, rel)
            self.assertIn("test_stress_I1_", t, rel)

    def test_reflect_every_part_template_asks_reflection_before_the_intent(self):
        """The owner, 2026-12-04: a part reflects (where the goal came from, measure, a reviewer's questions) before it
        writes the intent, on every platform, and the reflection comes before the intent step."""
        for rel in ("kit/part.template.md", "kit/claude/part.template.md", "kit/claude-cli/part.template.md", ".kit/part.md",
                    ".kit/claude-cli/part.md"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                t = fh.read()
            self.assertIn("Reflect before you write the intent", t, rel)
            self.assertIn("measure the problem yourself", t, rel)
            self.assertIn("must instead be a refusal in code", t, rel)
            self.assertLess(t.index("Reflect before you write the intent"), t.index("Intent first, before any code"), rel)

    def test_reflect_an_intent_with_no_found_line_is_refused(self):
        """The owner, 2026-12-04: an intent written from now on with no `- found:` line is refused by intent and done;
        one with a finding passes that check; an intent first written before the rule is judged as it was."""
        base = {"goal": "g", "real": "none: x", "cases": [{"id": "I1", "text": "a"}, {"id": "I2", "text": "b"},
                                                         {"id": "I3", "text": "c", "outside": True}]}
        no = dict(base, at="2026-12-05T00:00:00Z")
        errs = kit.check_intent({"_id": "p", "intent": no}, code_at="")
        self.assertTrue(any("no `- found:` line" in e for e in errs), errs)
        yes = dict(no, found=["resume is 55 KB, 22 KB of it history"])
        self.assertFalse(any("found:" in e for e in kit.check_intent({"_id": "p", "intent": yes}, code_at="")))
        old = dict(base, at="2026-12-01T00:00:00Z")
        self.assertFalse(any("found:" in e for e in kit.check_intent({"_id": "p", "intent": old}, code_at="")))

    def test_stress_reflect_blank_found_lines_do_not_count(self):
        """stress: `- found:` with nothing after it, or only spaces, is no finding."""
        it = kit.parse_intent("goal: g\n- found:   \n- I1: a\n- I2: b\n- I3 [outside]: c\nreal: none: x")
        it["at"] = "2026-12-05T00:00:00Z"
        errs = kit.check_intent({"_id": "p", "intent": it}, code_at="")
        self.assertTrue(any("no `- found:` line" in e for e in errs), errs)

    def test_gate_step0_an_intent_with_no_rule_line_is_refused(self):
        """Step 0: an intent written from now on names the project's rules that bear on the task, or says none and why."""
        it = kit.parse_intent("goal: g\n- found: f\n- I1: a\n- I2: b\n- I3 [outside]: c\nreal: none: x")
        it["at"] = "2026-12-05T00:00:00Z"
        self.assertTrue(any("no `- rule:` line" in e for e in kit.check_intent({"_id": "p", "intent": it}, code_at="")))
        it2 = dict(it, rules=["AGENTS.md: run the tests before committing"])
        self.assertFalse(any("rule:" in e for e in kit.check_intent({"_id": "p", "intent": it2}, code_at="")))
        self.assertEqual(kit.parse_intent("- rule: none: no rule bears")["rules"], ["none: no rule bears"])

    def test_gate_steps1_1a_intent_refused_until_train_and_map_were_read(self):
        """Steps 1 and 1a: `kit.py intent` refuses until this session ran `train` and `map`; each read leaves its mark."""
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"KIT_READ_DIR": d}), \
                mock.patch.object(kit, "whoami", return_value="session_me"):
            self.assertEqual(len(kit.unread_steps()), 2)
            kit.mark_read("train")
            left = kit.unread_steps()
            self.assertEqual(len(left), 1)
            self.assertIn("map", left[0])
            kit.mark_read("map")
            self.assertEqual(kit.unread_steps(), [])

    def test_stress_gate_another_sessions_marks_do_not_count(self):
        """stress: marks left by an earlier session in the same checkout do not open the gate for this one."""
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"KIT_READ_DIR": d}):
            with mock.patch.object(kit, "whoami", return_value="session_old"):
                kit.mark_read("train"); kit.mark_read("map")
            with mock.patch.object(kit, "whoami", return_value="session_new"):
                left = kit.unread_steps()
            self.assertEqual(len(left), 2)
            self.assertTrue(all("another session" in x for x in left))

    def test_stress_reflect_found_lines_are_kept_and_are_not_cases(self):
        """stress: `- found:` lines land in the intent's `found`, never as a case, and a case after them still parses."""
        it = kit.parse_intent("goal: g\n- found: resume is 54 KB, 24 KB of it finished history\n"
                              "* Found: the git check is prose only\n- I1: a case\n- found: late finding\nreal: none: x")
        self.assertEqual(it["found"], ["resume is 54 KB, 24 KB of it finished history", "the git check is prose only",
                                       "late finding"])
        self.assertEqual([c["id"] for c in it["cases"]], ["I1"])
        self.assertEqual(it["cases"][0]["text"], "a case")
        self.assertEqual(kit.parse_intent("goal: g\n- I1: x")["found"], [])

    def test_stress_I1_a_new_form_has_the_intent_section_and_an_old_one_is_refused(self):
        """stress I1: the form made at turn 1 has `## intent`; a form from before CL76 (no such section) is refused by name."""
        self.assertIn("intent", kit.FORM_PARTS)
        old = "".join("## %s\nx\n\n" % k for k in kit.FORM_PARTS if k not in ("intent", "body")) + "## body\nx\n"
        f, err = kit.read_form(old)
        self.assertIsNone(f)
        self.assertIn("form: `## intent` is missing", err)

    def test_stress_I2_a_case_written_over_two_lines_keeps_its_text(self):
        """stress I2: a case that wraps onto a second line is one case, with all its words."""
        it = kit.parse_intent('goal: "g"\n- I1: two steps on one subject\n  that name nothing in common\n- I2 [outside]: b\nreal: r\n')
        self.assertEqual(len(it["cases"]), 2)
        self.assertIn("name nothing in common", it["cases"][0]["text"])
        self.assertTrue(it["cases"][1]["outside"])


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True)


class Gaming(unittest.TestCase):
    """I6: when the step's code began, read from git (whether its cases are tested is judged from the check's run: CL80,
    tests/test_intent_run.py)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cl76-")
        git(self.d, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(self.d, "tests"))
        with open(os.path.join(self.d, "tests", "test_old.py"), "w") as fh:
            fh.write("# I1 stress I1: on the trunk before the step\n")
        with open(os.path.join(self.d, "app.py"), "w") as fh:
            fh.write("x = 1\n")
        os.makedirs(os.path.join(self.d, "kit", "hooks"))       # IG1: a trunk with the intent gate: a late intent is refused
        open(os.path.join(self.d, "kit", "hooks", "kit_intent_gate.py"), "w").close()
        git(self.d, "add", "-A")
        git(self.d, "commit", "-qm", "trunk")
        git(self.d, "checkout", "-qb", "step")

    def tearDown(self):
        subprocess.run(["rm", "-rf", self.d])

    def write(self, rel, text, commit=True):
        path = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as fh:
            fh.write(text)
        if commit:
            git(self.d, "add", "-A")
            git(self.d, "commit", "-qm", rel)

    def test_I6_first_code_commit_is_read_from_git(self):
        """I6: the step's first commit that touches code is found; one touching only docs/ is not code."""
        self.assertIsNone(kit.first_code_commit_at(self.d))
        self.write("docs/plan.md", "plan\n")
        self.assertIsNone(kit.first_code_commit_at(self.d))
        self.write("app.py", "y = 2\n")
        at = kit.first_code_commit_at(self.d)
        self.assertTrue(at)
        err = kit.check_intent(with_intent(r6(), at="2999-01-01T00:00:00Z"), root=self.d)
        self.assertTrue(any("after the step's first code commit" in e for e in err), err)

    def test_pre_cl76_branch_not_retroactively_blocked_by_timestamp(self):
        """A mid-flight step whose first code commit predated CL76 (no check_intent in kit.py at its parent)
        is not permanently blocked by the retroactive timestamp check once it backfills intent + tests."""
        d = os.path.join(self.d, "pre_cl76")
        os.makedirs(os.path.join(d, "scripts"))
        os.makedirs(os.path.join(d, "tests"))
        git(d, "init", "-q", "-b", "main")
        with open(os.path.join(d, "scripts", "kit.py"), "w") as fh:
            fh.write("# pre-CL76 kit\ndef done(): pass\n")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "trunk pre-cl76")
        git(d, "checkout", "-qb", "m9")
        with open(os.path.join(d, "app.py"), "w") as fh:
            fh.write("x = 1\n")
        with open(os.path.join(d, "tests", "test_m9.py"), "w") as fh:
            fh.write("def test_I1_x():\n    assert 2 * 3 == 6\n")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "m9 work before cl76")
        err = kit.check_intent(with_intent(r6(), at="2999-01-01T00:00:00Z"), root=d)
        self.assertEqual(err, [])

class DoneRefuses(unittest.TestCase):
    """real: `done` itself calls the intent check (not only the helper)."""

    def test_I1_done_calls_check_intent(self):
        import inspect
        src = inspect.getsource(kit.done)
        self.assertIn("check_intent(", src)

    def test_stress_I1_kit_commands_lists_intent(self):
        out = kit.commands_text("intent")
        self.assertIn("kit.py intent <post>", out)


if __name__ == "__main__":
    unittest.main()


class FirstCodeOnThePartsBranch(unittest.TestCase):
    """The owner, 2026-12-04: LS1 and QU1 were refused 'intent after the first code commit' for 4205a12a, another step's
    commit on main, because done ran from the orchestrator's main and read main's history since the launch."""

    def git(self, *a, env=None):
        return subprocess.run(["git", "-C", self.d] + list(a), capture_output=True, text=True, check=True,
                              env=dict(os.environ, **(env or {})))

    def commit(self, path, at):
        with open(os.path.join(self.d, path), "w") as fh:
            fh.write(at)
        self.git("add", path)
        self.git("commit", "-q", "-m", path, env={"GIT_COMMITTER_DATE": at, "GIT_AUTHOR_DATE": at})

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.commit("base.py", "2026-12-04T11:00:00Z")
        self.git("branch", "ls1")
        self.commit("other_step.py", "2026-12-04T11:08:18Z")         # another step lands on main after the launch
        self.git("checkout", "-q", "ls1")
        self.commit("ls1.py", "2026-12-04T11:11:51Z")                # the part's own first code, after its intent
        self.git("checkout", "-q", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def test_from_main_the_parts_own_first_commit_counts(self):
        p = {"_id": "ls1-x", "branch": "ls1", "started_at": "2026-12-04T11:05:00Z"}
        self.assertEqual(kit._part_ref(p, self.d), "ls1")
        head = kit._part_ref(p, self.d)
        self.assertEqual(kit._iso_utc(kit.first_code_commit_at(self.d, p["started_at"], head=head)),
                         kit._iso_utc("2026-12-04T11:11:51Z"))
        # the old reading (main's HEAD) is what refused LS1 and QU1
        self.assertEqual(kit._iso_utc(kit.first_code_commit_at(self.d, p["started_at"])), kit._iso_utc("2026-12-04T11:08:18Z"))


class ClaimTheOrchestratorPost(unittest.TestCase):
    """The owner, 2026-12-04: QU1 sent its Done to the retired orchestrator: `claim _orchestrator` wrote the orchestrator
    fields but left session_id, the address a part falls back to when its own post names no owner."""

    def test_claim_of_the_orchestrator_post_moves_its_session_id(self):
        me = {"orchestrator": "s-new", "orchestrator_name": "s-new", "orchestrator_device": "web"}
        seen = {}
        def write(pid, fields, **kw):
            seen.update(fields)
            return {"ok": False}
        with mock.patch.object(kit, "orchestrator_here", return_value=me), mock.patch.object(kit, "_owner_write", write):
            kit.claim("_orchestrator")
        self.assertEqual(seen.get("session_id"), "s-new")
        seen.clear()
        with mock.patch.object(kit, "orchestrator_here", return_value=me), mock.patch.object(kit, "_owner_write", write):
            kit.claim("some-step")
        self.assertNotIn("session_id", seen)                 # a step's own session stays its part's
