"""EM6: the swear filter keeps the sentence whole; the enforced-lessons count line names the command that prints them.

The source: EM5's real-project run on harmonize (2026-12-04, its post's `real_project`): "the filter turns \"for fuck's
sake\" into \"for 's sake\"; the count line points at `kit.py lessons`, the command that hides them". Each test is named
for its intent case (I1..I6 on the post `em6-the-swear-filter-keeps-the-sentence-whol`), each case has a stress variant.
The real ledger and lessons are read, never written.

    python3 -m unittest tests.test_em6_swear_phrases -v
"""
import importlib.util
import os
import re
import subprocess
import sys
import unittest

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


sig = load("sig_em6", "kit/hooks/observe_rules.py")   # P2.4: kit_owner_signal is observe.py's owner-signal part
led = load("led_em6", "kit/ledger.py")
K = load("kit_em6", "scripts/kit.py")

SWEARS = ("fuck", "f***", "shit", "damn", "dammit", "god", "christ", "screw", "putain", "merde", "bordel")


def readable(test, out, src):
    """What any filtered sentence must be: no orphan possessive, no lone oath object, no stray punctuation."""
    test.assertTrue(out, "nothing left of %r" % src)
    test.assertNotRegex(out, r"(?:^|\s)['’]s\b", "an orphan possessive in %r" % out)
    test.assertNotRegex(out, r"(?i)\bsakes?\b", out)
    test.assertNotRegex(out, r"(?i)^(?:it|this|that|me|for)\b[ ,]", "a lone oath word starts %r" % out)
    test.assertNotRegex(out, r"(?i),\s*(?:it|this|me)?[.?!]?$", "a dangling tail in %r" % out)
    test.assertNotRegex(out, r"\s[,.?!;:]|  |^[,;: ]|[,;:][.?!]", "stray spacing or punctuation in %r" % out)
    test.assertTrue(out[:1].isupper(), out)
    low = out.lower()
    for w in SWEARS:
        test.assertNotRegex(low, r"(?<![\w*])%s(?![\w*])" % re.escape(w), "%r left in %r" % (w, out))


class I1PossessiveOath(unittest.TestCase):
    """I1: "for X's sake" goes whole: no "'s sake", no dangling "for"."""

    CASES = {
        "For fuck's sake, run the tests before you push.": "Run the tests before you push.",
        "for god's sake stop asking me questions": "Stop asking me questions",
        "For Christ's sake the board is empty again.": "The board is empty again.",
    }

    def test_I1_for_fucks_sake_goes_whole(self):
        for p, want in self.CASES.items():
            got = sig.mistake_of(p)
            self.assertEqual(got, want, p)
            readable(self, got, p)

    def test_stress_I1_spellings_and_positions(self):
        for p in ("For fucks sake the board is empty again", "for f***'s sake stop pushing to main",
                  "You pushed to main again, for fuck’s sake!", "Stop looping for fuck sake, the session is dead.",
                  "for chrissake read the post before you answer", "Run the tests for crying out loud, every time.",
                  "FOR FUCK'S SAKE YOU DELETED THE LEDGER"):
            readable(self, sig.mistake_of(p), p)
        self.assertEqual(sig.mistake_of("I am waiting for Pete to push the branch"), "I am waiting for Pete to push the branch",
                         "a name after `for` without `sake` is not an oath")


class I2OathWithObject(unittest.TestCase):
    """I2: "damn it", "fuck it", "holy shit", "oh my god" go with their object: no lone "it", no ", it." tail."""

    CASES = {
        "You broke the board again, damn it.": "You broke the board again.",
        "Damn it, you pushed to main again.": "You pushed to main again.",
        "Fuck it, just revert the whole change now.": "Just revert the whole change now.",
        "Holy shit you deleted the whole ledger": "You deleted the whole ledger",
        "Oh my god you did it again with the board": "You did it again with the board",
    }

    def test_I2_damn_it_goes_whole(self):
        for p, want in self.CASES.items():
            got = sig.mistake_of(p)
            self.assertEqual(got, want, p)
            readable(self, got, p)

    def test_stress_I2_variants(self):
        for p in ("Goddammit, the tests are red again on main.", "Dammit the review never started.",
                  "God damn it, the board lost my comment.", "Fucking hell, you looped again on the board",
                  "Screw it, revert the whole thing please", "The post is empty, fuck this.", "Oh shit, the push went to main.",
                  "Bloody hell, why is the board still empty?", "You did it again with the ledger, god damn it!!!"):
            readable(self, sig.mistake_of(p), p)


class I3ReadableRest(unittest.TestCase):
    """I3: what is left reads as his sentence: every meaning word kept, in order."""

    def test_I3_meaning_words_all_kept_in_order(self):
        p = "For fuck's sake, run the tests before you push, damn it."
        got = sig.mistake_of(p)
        self.assertEqual(got, "Run the tests before you push.")
        readable(self, got, p)

    def test_stress_I3_mixed_oaths_and_insults_in_one_sentence(self):
        p = "Holy shit, for fuck's sake you dumb bitch, the board is empty again, damn it!!!"
        got = sig.mistake_of(p)
        readable(self, got, p)
        self.assertEqual(got, "The board is empty again!")
        # EM5's own expectations still hold
        self.assertEqual(sig.mistake_of("How the fuck are you looping when you're the only session running ??????"),
                         "How are you looping when you're the only session running?")
        self.assertEqual(sig.mistake_of("You dumb bitch. What the fuck are dead conversations being revived for ????"),
                         "What are dead conversations being revived for?")


class I4FrenchAndLookalikes(unittest.TestCase):
    """I4 [outside]: his French swearing goes the same way; ordinary words that contain a swear are untouched."""

    def test_I4_french_oaths_go(self):
        cases = {
            "Putain, tu as encore cassé le board.": "Tu as encore cassé le board.",
            "Bordel de merde, tu as supprimé le ledger.": "Tu as supprimé le ledger.",
            "Ce putain de board ne marche toujours pas.": "Ce board ne marche toujours pas.",
        }
        for p, want in cases.items():
            got = sig.mistake_of(p)
            self.assertEqual(got, want, p)
            readable(self, got, p)

    def test_stress_I4_lookalikes_untouched(self):
        for p in ("We need to assess the class passage", "The dam broke the whole valley again",
                  "Scunthorpe is the test town for the cockpit build", "Godot is waiting for the sake brewery report",
                  "The bordelaise sauce recipe is in the docs folder"):
            self.assertEqual(sig.mistake_of(p), p, "an ordinary sentence is changed")
        for p, want in {"Nom de dieu, ça fait chier, le board est encore vide.": "Le board est encore vide.",
                        "Merde! Tu as poussé sur main, bordel.": "Tu as poussé sur main.",
                        "C'est un putain de bug, putain.": "C'est un bug."}.items():
            self.assertEqual(sig.mistake_of(p), want, p)


class I5CountLineNamesTheFlag(unittest.TestCase):
    """I5: the count line names `kit.py lessons [--role R] --enforced`, and that command prints every counted lesson."""

    def run_kit(self, *args):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "lessons"] + list(args),
                           cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_I5_the_count_line_names_the_enforced_flag(self):
        out = self.run_kit("--role", "part")
        line = [l for l in out.splitlines() if "lessons a check enforces" in l]
        self.assertEqual(len(line), 1, out)
        self.assertIn("kit.py lessons --role part --enforced", line[0])
        self.assertNotRegex(line[0], r"`kit\.py lessons` lists them", "the line never points at the command that hides them")
        ids = re.search(r"\(([A-Z0-9, ]+)\)", line[0]).group(1).split(", ")
        full = self.run_kit("--role", "part", "--enforced")
        for i in ids:
            self.assertIn("**%s**" % i, full, "%s is counted but `--enforced` does not print it" % i)
        self.assertNotIn("lessons a check enforces", full)

    def test_stress_I5_every_role_and_no_role(self):
        self.assertEqual(K._resume_delta.lessons_enforced_cmd(), "python3 -I .kit/kit.py lessons --enforced")
        for role in ("orchestrator", "part", "review"):
            les = K._resume_delta.lessons_for(role)
            short = "\n".join(K._resume_delta._lesson_lines(les, role))
            full = "\n".join(K._resume_delta._lesson_lines(les, role, True))
            counted = re.search(r"enforces \(([^)]*)\)", short)
            if counted:
                self.assertIn("lessons --role %s --enforced" % role, short)
                for i in counted.group(1).split(", "):
                    self.assertIn("**%s**" % i, full, role)
            self.assertEqual(len([x for x in les]), len([l for l in full.splitlines() if l.startswith("- **")]), role)


class I7VentingIsNeverARule(unittest.TestCase):
    """I7 (the owner, via orchestrator 6): an insult or frustration-only sentence is never logged as a rule; only
    instructions or facts are."""

    VENTS = ("why the fuck are you so slow", "Why are you so fucking useless today?", "What the fuck is wrong with you?",
             "I can't believe this shit again", "Seriously, you never learn.", "You're hopeless.")

    def test_I7_why_the_fuck_are_you_so_slow_is_not_a_rule(self):
        for p in self.VENTS:
            self.assertEqual(sig.mistake_of(p), "", p)

    def test_stress_I7_the_instruction_next_to_the_vent_is_kept(self):
        cases = {"You are so slow. Run the suites in parallel.": "Run the suites in parallel.",
                 "Why the fuck are you so slow? Push after every piece.": "Push after every piece.",
                 "You're hopeless, run the tests before you push.": "Run the tests before you push.",
                 "Run the tests, you are so slow.": "Run the tests.",
                 "Seriously, you never learn, stop pushing to main.": "Stop pushing to main."}
        for p, want in cases.items():
            self.assertEqual(sig.mistake_of(p), want, p)
        self.assertEqual(sig.mistake_of("Why is the board empty?"), "Why is the board empty?", "a fact question stays")



def answered(root):
    """NR1: a transcript where the session has spoken, so the next prompt is a turn after its message."""
    tp = os.path.join(root, "transcript.jsonl")
    with open(tp, "w", encoding="utf-8") as fh:
        fh.write('{"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}}\n')
    return tp


class I7Hook(unittest.TestCase):
    """I7 through the real hook: a vent-only prompt leaves no vent in the ledger (NR1: it is his turn, still a row)."""

    def test_I7_the_hook_logs_no_vent(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".kit")); os.makedirs(os.path.join(root, ".board", "memory"))
            old = {k: os.environ.get(k) for k in ("KIT_ROLE", "KIT_SIGNAL_DIR", "HARMONIZE_ROLE")}
            try:
                os.environ.pop("HARMONIZE_ROLE", None)
                os.environ["KIT_SIGNAL_DIR"] = root
                os.environ["KIT_ROLE"] = "part"
                for i, p in enumerate(I7VentingIsNeverARule.VENTS):
                    sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": p, "session_id": "v%d" % i, "cwd": root,
                                   "transcript_path": answered(root)})
                es = [e for e in led.load_entries(os.path.join(root, ".board", "memory")) if str(e.get("theme") or "").endswith("-error")]
                self.assertEqual(len(es), 1, es)
                got = es[0]["summary"].split(": ", 1)[1]
                self.assertTrue("only swearing" in got or not sig._vents(got.strip('"')), got)
            finally:
                for k, v in old.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


class I7EntryIsTheRule(unittest.TestCase):
    """I7 [goal]: what reaches the ledger is the rule or fact alone, a sentence a check can be written against."""

    def test_I7_the_real_corrections_keep_only_a_rule_or_fact(self):
        """His real corrections in this repo's ledger and its archive: what each keeps is never a vent or a swear."""
        quotes = [e.get("quote") for e in led.load_entries(MEM) + led.load_archive(MEM)
                  if str(e.get("theme") or "").endswith("-error") and e.get("quote")]
        self.assertGreater(len(quotes), 0, "no real correction found in .board/memory")
        for q in quotes:
            got = sig.mistake_of(q)
            if got:
                self.assertFalse(sig._vents(got), "%r kept a vent: %r" % (q[:80], got))
                for w in ("fuck", "shit", "cunt", "bitch", "'s sake"):
                    self.assertNotIn(w, got.lower(), q[:80])

    def test_stress_I7_the_ledger_entry_is_the_rule_not_the_vent(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".kit")); os.makedirs(os.path.join(root, ".board", "memory"))
            old = {k: os.environ.get(k) for k in ("KIT_ROLE", "KIT_SIGNAL_DIR", "HARMONIZE_ROLE")}
            try:
                os.environ.pop("HARMONIZE_ROLE", None)
                os.environ["KIT_SIGNAL_DIR"] = root
                os.environ["KIT_ROLE"] = "part"
                sig.on_prompt({"hook_event_name": "UserPromptSubmit", "session_id": "r1", "cwd": root,
                               "transcript_path": answered(root), "prompt": "Why the fuck are you so slow? For fuck's sake, push after every piece, damn it."})
                es = [e for e in led.load_entries(os.path.join(root, ".board", "memory")) if str(e.get("theme") or "").endswith("-error")]
                self.assertEqual(len(es), 1, es)
                self.assertIn('"Push after every piece."', es[0]["summary"])
                for w in ("slow", "fuck", "sake", "damn", ", it"):
                    self.assertNotIn(w, es[0]["summary"].lower())
            finally:
                for k, v in old.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


class I6RealData(unittest.TestCase):
    """I6 [goal]: this repo's real lessons and ledger."""

    def test_I6_the_real_part_resume_count_line_points_where_they_are(self):
        les = K._resume_delta.lessons_for("part", ["scripts/kit.py", "kit/hooks/observe_rules.py"])
        short = "\n".join(K._resume_delta._lesson_lines(les, "part"))
        m = re.search(r"enforces \(([^)]*)\): not repeated here; `([^`]+)` prints them", short)
        self.assertTrue(m, short)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py")] + m.group(2).split()[3:],
                           cwd=ROOT, capture_output=True, text=True, timeout=120)
        for i in m.group(1).split(", "):
            self.assertIn("**%s**" % i, r.stdout, "the command the line names does not print %s" % i)

    def test_stress_I6_the_real_review_lessons_print_whole_under_the_flag(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "lessons", "--role", "review", "--enforced"],
                           cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        for x in K._resume_delta.lessons_for("review"):
            self.assertIn("**%s**" % x["id"], r.stdout)

    def test_stress_I6_no_live_ledger_entry_reads_mangled(self):
        for e in led.load_entries(MEM):
            if e["status"] not in led.LIVE:
                continue
            got = sig.mistake_of(e["summary"])
            self.assertNotRegex(got, r"(?:^|\s)['’]s\b|, (?:it|this)\.$", "%s: %r" % (e["id"], got))


if __name__ == "__main__":
    unittest.main()
