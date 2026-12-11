"""EM5: one rule per topic; enforced lessons leave resume; bare swear words are not logged.

The owner (2026-12-04, chat): "go ahead with the Gemini fixes". The goal: memory keeps one rule per topic and resume
prints only what nothing enforces. Each test is named for its intent case (I1..I6 on the post
`em5-one-rule-per-topic-a-correction-rewrites`); each case has a stress variant. The real ledger is read, never written:
every write goes to a throwaway folder.

    python3 -m unittest tests.test_em5_one_rule_per_topic -v
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEM = os.path.join(ROOT, ".board", "memory")


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(os.path.join(ROOT, rel)))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


led = load("led_em5", "kit/ledger.py")
sig = load("sig_em5", "kit/hooks/observe_rules.py")
K = load("kit_em5", "scripts/kit.py")


def tmp_memory(test):
    d = tempfile.mkdtemp(prefix="em5-")
    test.addCleanup(shutil.rmtree, d, True)
    m = os.path.join(d, ".board", "memory")
    os.makedirs(m)
    return d, m


def live(m):
    return [e for e in led.load_entries(m) if e["status"] in led.LIVE]


class I1OneRulePerTopic(unittest.TestCase):
    """I1: a new rule on a topic that has one rewrites it in place; the old wording goes to the archive."""

    def test_I1_a_correction_on_the_same_theme_rewrites_the_rule(self):
        _, m = tmp_memory(self)
        a = led.observe(m, "A fix goes to the part that knows most", theme="who fixes", kind="decision",
                        enforced_by="test:tests/a.py", quote="first words")
        b = led.observe(m, "A fix goes to the live session that knows most, else a fresh one; never a dead one",
                        theme="who fixes", kind="rule", enforced_by="test:tests/b.py", quote="second words")
        self.assertTrue(b.get("ok"), b)
        self.assertEqual(b["rewrote"], a["entry"]["id"])
        rules = [e for e in live(m) if e["kind"] in led.RULE_KINDS]
        self.assertEqual(len(rules), 1, rules)
        r = rules[0]
        self.assertEqual(r["id"], a["entry"]["id"], "the rule keeps its id")
        self.assertIn("never a dead one", r["summary"])
        self.assertEqual(r["kind"], "decision", "a rule refining a decision keeps it a decision")
        self.assertEqual([k for k, _ in led.check_specs(r["enforced_by"])], ["test", "test"], "both checks kept")
        arch = led.load_archive(m)
        self.assertEqual([(e["id"], e["status"], e["replaced_by"]) for e in arch], [(r["id"] + ".1", "replaced", r["id"])])
        self.assertEqual(arch[0]["summary"], "A fix goes to the part that knows most", "the old wording is archived")
        self.assertTrue(led.check_ledger(m)["ok"])

    def test_I1_refines_names_the_rule_whatever_its_theme(self):
        _, m = tmp_memory(self)
        a = led.observe(m, "Push everything, always, without asking", theme="always push", kind="rule",
                        enforced_by="test:tests/p.py", quote="just push")
        b = led.observe(m, "Push everything without asking, the ledger branch too", theme="ledger push", kind="rule",
                        refines=a["entry"]["id"])
        self.assertEqual(b.get("rewrote"), a["entry"]["id"], b)
        self.assertEqual(len([e for e in live(m) if e["kind"] == "rule"]), 1)
        c = led.observe(m, "Push again, twice", theme="always push", kind="rule", quote="push it, I said")
        self.assertEqual(c.get("archived"), a["entry"]["id"] + ".2", "each rewrite archives the wording it replaces")

    def test_stress_I1_two_live_rules_on_one_topic_are_refused_by_the_check(self):
        """Written by hand (or before EM5): the check names them and the way to merge."""
        _, m = tmp_memory(self)
        e1 = {"id": "R1", "kind": "rule", "status": "active", "summary": "one", "scope": ["project"], "theme": "who fixes",
              "quote": "his words"}
        e2 = dict(e1, id="D1", kind="decision", summary="two", theme="Who-fixes")
        led.save_entries(m, [e1, e2])
        res = led.check_ledger(m)
        self.assertFalse(res["ok"])
        self.assertTrue(any("R1, D1" in x and "one rule per topic" in x for x in res["errors"]), res["errors"])

    def test_stress_I1_a_fields_exact_rows_without_his_words_are_not_merged(self):
        """A principle's field gathers exact rows on one theme on purpose (M7/M8): with no quote and no topic they are
        not corrections, so they stay apart; the first correction on that theme rewrites none of them either."""
        _, m = tmp_memory(self)
        for i, s_ in enumerate(("No link in chat", "Results go on the board", "A claim has a count"), 1):
            led.observe(m, s_, kind="rule", theme="report", entry_id="R%d" % i)
        self.assertEqual(len(live(m)), 3)
        self.assertTrue(led.check_ledger(m)["ok"], "exact rows of a field are not a clash")
        r = led.observe(m, "Never a link in chat, said twice", kind="rule", theme="report", quote="no links in chat!",
                      enforced_by="test:tests/a.py")  # DY1: his rule enters with its check
        self.assertNotIn("rewrote", r)
        r2 = led.observe(m, "Never a link in chat, nor a path", kind="rule", theme="report", quote="no paths either")
        self.assertEqual(r2.get("rewrote"), r["entry"]["id"], "the second correction rewrites the first one")
        self.assertEqual(len(live(m)), 4)

    def test_stress_I1_observations_and_other_topics_are_never_rewritten(self):
        _, m = tmp_memory(self)
        led.observe(m, "Rule one on topic A", theme="topic a", kind="rule", enforced_by="test:tests/a.py")
        led.observe(m, "Rule two on topic B", theme="topic b", kind="rule", enforced_by="test:tests/b.py")
        led.observe(m, "The owner said so", theme="topic a", kind="observation")
        led.observe(m, "No theme rule", kind="rule", enforced_by="test:tests/c.py")
        led.observe(m, "Another no theme rule", kind="rule", enforced_by="test:tests/d.py")
        self.assertEqual(len(live(m)), 5, "an observation, another topic or no topic at all is a new entry")
        bad = led.observe(m, "x", kind="rule", refines="O1")
        self.assertIn("only a rule or a decision", bad.get("error", ""))
        self.assertIn("no live entry", led.observe(m, "x", kind="rule", refines="R99").get("error", ""))


class I2RealLedger(unittest.TestCase):
    """I2: this repo's ledger holds one rule for who fixes a problem found in a step's work."""

    def test_I2_the_fix_who_topic_has_one_live_rule(self):
        es = {e["id"]: e for e in live(MEM)}
        for gone in ("R5", "R11", "R12", "R13"):
            self.assertNotIn(gone, es, "%s is merged into D6" % gone)
        d6 = es["D6"]
        for words in ("fixed at once", "never planned as a new step", "most information", "fresh session",
                      "never a dead conversation"):
            self.assertIn(words, d6["summary"])
        arch = {e["id"]: e for e in led.load_archive(MEM)}
        for gone in ("R5", "R11", "R12", "R13", "D6.1"):
            self.assertEqual(arch[gone].get("replaced_by"), "D6", gone)
        self.assertEqual(led.topic_clashes(led.load_entries(MEM)), [])

    def test_stress_I2_the_real_ledger_check_passes(self):
        res = led.check_ledger(MEM, root=ROOT)
        self.assertEqual(res["errors"], [])


class I3EnforcedLeaveResume(unittest.TestCase):
    """I3: what a hook, test or refusal enforces prints 0 lines; only a count. Unchecked and failing ones still print."""

    LES = [
        {"id": "K1", "title": "enforced one", "files": [], "text": "long text one", "check": "test:tests/x.py"},
        {"id": "K2", "title": "unchecked one", "files": [], "text": "long text two", "check": ""},
        {"id": "K3", "title": "failing one", "files": [], "text": "long text three", "check": "test:tests/y.py"},
        {"id": "K4", "title": "code only", "files": [], "text": "long text four", "check": "code:kit/x.py"},
    ]

    def lines(self):
        def note(root, x, cache=None):
            return {"K2": " (unchecked since 2026-12-01: nothing runs it, not certain)",
                    "K3": " (its check FAILS: red; not certain)"}.get(x["id"], "")
        with mock.patch.object(led, "check_note", side_effect=note), mock.patch.object(led, "read_checks_cache", return_value={}), \
                mock.patch.object(K._memory, "_load_ledger_mod", return_value=led):
            return K._resume_delta._lesson_lines(self.LES)

    def test_I3_an_enforced_lesson_prints_only_in_the_count(self):
        out = "\n".join(self.lines())
        self.assertNotIn("long text one", out)
        self.assertIn("1 lessons a check enforces (K1)", out)
        for t in ("long text two", "long text three", "long text four"):
            self.assertIn(t, out, "an unchecked, failing or code-only lesson still prints")

    def test_I3_an_enforced_ledger_row_prints_0_lines_even_as_a_second_spec(self):
        """R5 was `code:scripts/kit.py#...; test:...` and printed in every part's resume. P4.1 step 5 (plan; m12: his
        design decisions are never silently undone): his rules and decisions show even with a test; any other
        enforced row still prints 0 lines, only the count."""
        _, m = tmp_memory(self)
        led.observe(m, "Kept by a test, named second", kind="observation", theme="t1",
                    enforced_by="code:scripts/kit.py#def design_gate(; test:tests/test_m10_fix_kinds.py::FixKinds")
        led.observe(m, "Kept by nothing that runs", kind="observation", theme="t2", enforced_by="code:kit/x.py")
        led.observe(m, "His rule, kept by a test", kind="rule", theme="t3", enforced_by="test:tests/test_m10_fix_kinds.py::FixKinds")
        out = "\n".join(led.format_resume(m, "part"))
        self.assertNotIn("Kept by a test", out)
        self.assertIn("Kept by nothing that runs", out)
        self.assertIn("His rule, kept by a test", out)
        self.assertIn("+ 1 hook/test-enforced", out)

    def test_stress_I3_the_real_orchestrator_resume_prints_no_enforced_lesson_or_rule(self):
        les = [x for x in K._resume_delta.lessons_for("orchestrator")]
        out = "\n".join(K._resume_delta._lesson_lines(les))
        for x in les:
            if led.is_hook_enforced({"enforced_by": x.get("check")}) and not led.check_note(ROOT, x):
                self.assertNotIn("**%s**" % x["id"], out)
        res = "\n".join(led.format_resume(MEM, "orchestrator", kit_root=ROOT))
        themes = led.load_themes(MEM)                            # M1: a themed entry off the role's start set comes
        later = led.themed_ids(themes) - set(led.start_ids(themes, "orchestrator")) if themes else set()  # just in time
        for e in live(MEM):
            if e["kind"] in ("rule", "decision", "principle"):   # P4.1 step 5, #14: his, shown even with a check
                if e.get("status") == "active" and led._matches_scope(e, "orchestrator") and e["id"] not in later:
                    self.assertIn("**%s**" % e["id"], res, "%s is his and is hidden" % e["id"])
            elif led.is_hook_enforced(e):
                self.assertNotIn("**%s**" % e["id"], res, "%s has a check and still prints" % e["id"])


def answered(root):
    """NR1: a transcript where the session has spoken, so the next prompt is a turn after its message."""
    tp = os.path.join(root, "transcript.jsonl")
    with open(tp, "w", encoding="utf-8") as fh:
        fh.write('{"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}}\n')
    return tp


class HookRoom(unittest.TestCase):
    """A throwaway project the correction hook writes to."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = self.t.name
        os.makedirs(os.path.join(self.root, ".kit"))
        os.makedirs(os.path.join(self.root, ".board", "memory"))
        old = {k: os.environ.get(k) for k in ("KIT_ROLE", "KIT_SIGNAL_DIR", "HARMONIZE_ROLE")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])
        os.environ.pop("HARMONIZE_ROLE", None)
        os.environ["KIT_SIGNAL_DIR"] = self.root
        os.environ["KIT_ROLE"] = "part"

    def entries(self):
        return [e for e in led.load_entries(os.path.join(self.root, ".board", "memory"))
                if str(e.get("theme") or "").endswith("-error")]

    def say(self, prompt, sid="p1"):
        return sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": prompt, "session_id": sid, "cwd": self.root,
                              "transcript_path": answered(self.root)})



class I4Corrections(HookRoom):
    """I4: his turn is logged with the mistake, swearing out, the quote kept. NR1: a bare expletive is his turn too
    (no word decides a row); its summary says only swearing was left, never the swearing."""

    def test_I4_a_bare_expletive_leaves_no_swearing_in_the_summary(self):
        for i, p in enumerate(("fuck", "fucking", "wtf!!!", "You dumb bitch.", "fucking hell", "Are you a fucking idiot or what")):
            self.say(p, sid="s%d" % i)
        es = self.entries()
        self.assertEqual(len(es), 1, es)                                 # EM5: one live row for the role
        self.assertIn("only swearing", es[0]["summary"])
        for w in ("fuck", "wtf", "bitch", "idiot"):
            self.assertNotIn(w, es[0]["summary"].lower())

    def test_I4_the_mistake_is_kept_without_the_swearing(self):
        q = "How the fuck are you looping when you're the only session running ??????"
        self.say(q)
        es = self.entries()
        self.assertEqual(len(es), 1, es)
        self.assertIn("How are you looping when you're the only session running?", es[0]["summary"])
        self.assertNotIn("fuck", es[0]["summary"].lower())
        self.assertIn("the fuck", es[0]["quote"], "his full words stay in the quote")

    def test_stress_I4_the_real_o83_to_o85_messages(self):
        """The three 2026-12-03 messages: the insult sentences are skipped, the sentence that says the mistake is kept."""
        cases = {
            "You fucking bitch. Fix it once. That is it. Stop fucking around like a pussy and fox the fucking thing once.":
                "Fix it once.",
            "So then, cunt, how the fuck do you prevent yourself from being a retarded cunt again ????":
                "So then, how do you prevent yourself from being again?",
            "You dumb bitch. What the fuck are dead conversations being revived for ????":
                "What are dead conversations being revived for?",
        }
        for p, want in cases.items():
            self.assertEqual(sig.mistake_of(p), want, p)
            for w in ("fuck", "cunt", "bitch", "pussy", "retard"):
                self.assertNotIn(w, sig.mistake_of(p).lower())

    def test_stress_I4_no_live_entry_in_the_real_ledger_is_a_swear_word(self):
        for e in live(MEM):
            self.assertTrue(sig.mistake_of(e["summary"]) or e["summary"].strip() == "", "%s: %r" % (e["id"], e["summary"]))
        self.assertFalse(any(e["id"] in ("O83", "O84", "O85") for e in led.load_entries(MEM)), "O83..O85 are archived")



class I7OneCorrectionEntryPerRole(HookRoom):
    """I7: a second correction of one role rewrites that role's live correction entry instead of adding another (O86, O87
    and O88 were three live entries on `part-error` within four minutes); the earlier wording goes to the archive."""

    def archived(self):
        return [e for e in led.load_archive(os.path.join(self.root, ".board", "memory")) if str(e.get("theme") or "").endswith("-error")]

    def test_I7_three_corrections_leave_one_live_entry_and_two_archived(self):
        for i, p in enumerate(("Why did you skip the intent found part?", "Why did you rush?",
                               "So why did you skip the map too?")):
            self.say(p, sid="s%d" % i)
        es = self.entries()
        self.assertEqual(len(es), 1, [e["id"] for e in es])
        self.assertIn("skip the map too", es[0]["summary"])
        old = self.archived()
        self.assertEqual(sorted(e["id"] for e in old), ["%s.1" % es[0]["id"], "%s.2" % es[0]["id"]])
        self.assertTrue(all(e["replaced_by"] == es[0]["id"] for e in old))
        self.assertTrue(any("intent found part" in e["quote"] for e in old), "the first words stay in the archive")

    def test_stress_I7_another_role_or_a_checked_theme_is_not_rewritten(self):
        self.say("Why did you skip the map?", sid="a")
        os.environ["KIT_ROLE"] = "orchestrator"
        self.say("Why did you launch it twice?", sid="b")
        self.assertEqual(sorted(e["theme"] for e in self.entries()), ["orchestrator-error", "part-error"])
        m = os.path.join(self.root, ".board", "memory")
        led.observe(m, "The orchestrator's errors are refusals", theme="orchestrator-error", kind="fix",
                    enforced_by="test:tests/x.py")
        self.say("Why did you launch it a third time?", sid="c")
        orch = [e for e in self.entries() if e["theme"] == "orchestrator-error"]
        self.assertEqual(sorted(e["kind"] for e in orch), ["fix", "observation"], "a checked theme: nothing added")
        self.assertIn("launch it twice", next(e for e in orch if e["kind"] == "observation")["summary"])
        self.assertEqual(self.archived(), [])

    def test_stress_I7_the_real_ledger_has_one_live_entry_per_role_error_theme(self):
        by = {}
        for e in live(MEM):
            if str(e.get("theme") or "").endswith("-error"):
                by.setdefault(e["theme"], []).append(e["id"])
        self.assertEqual({t: ids for t, ids in by.items() if len(ids) > 1}, {})

class I6Goal(unittest.TestCase):
    """I6 [goal]: on this repo's memory, the orchestrator's resume prints no enforced lesson nor enforced rule, and the
    ledger has one live rule on the fix-who topic."""

    def test_I6_the_orchestrator_resume_on_this_repo(self):
        out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "resume", "--role", "orchestrator",
                              "--full"], cwd=ROOT, capture_output=True, text=True, timeout=300,
                             env=dict(os.environ, KIT_STALE_OK="1")).stdout
        self.assertIn("## Lessons for the orchestrator", out)
        block = out.split("## Lessons for the orchestrator", 1)[1].split("\n## ", 1)[0]
        for lid in ("K1", "K2", "K4", "K5", "K6", "K8", "K9"):
            self.assertNotIn("**%s**" % lid, block)
        self.assertIn("lessons a check enforces", block)
        self.assertNotIn("**R5**", out)                   # replaced, archived
        self.assertIn("**D6**", out)                      # P4.1 step 5: his decision shows though a test keeps it

    def test_stress_I6_a_new_rule_on_the_real_topic_rewrites_d6(self):
        """A copy of the real memory: the next correction on 'who fixes' rewrites D6, never adds an R."""
        d = tempfile.mkdtemp(prefix="em5-real-")
        self.addCleanup(shutil.rmtree, d, True)
        m = os.path.join(d, "memory")
        shutil.copytree(MEM, m)
        res = led.observe(m, "A fix found in review goes back to that review's live session", kind="rule",
                          topic="who fixes a problem found in a step's work", enforced_by="test:tests/z.py")
        self.assertEqual(res.get("rewrote"), "D6", res)
        self.assertEqual(led.topic_clashes(led.load_entries(m)), [])


if __name__ == "__main__":
    unittest.main()
