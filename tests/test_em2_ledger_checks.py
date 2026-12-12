"""EM2: the ledger's backlog becomes checks. The task: "the ledger is short and every live line is enforced: each
repeated theme has one entry and one check; the owner's rules R5, R6, R7 and decisions D4, D5, D6 each get a test or
hook that fails when broken; one-off observations are archived with the reason". D6, the owner (2026-12-01): "A problem
doesn't add a new part, you get the part with the most info to fix it".

Each test is named for its intent case (I1..I8 on the post `em2-the-ledger-s-backlog-becomes-checks-dupl`) and each
case has a stress variant. D21C: no test reads this repo's real ledger (a new rule or a rewording there turned this
suite red 11 times), nor a sentence of output: each builds the ledger it needs in a throwaway folder and asserts the
facts its own case makes. What the real ledger must hold is `kit.py ledger`'s check, not a suite's.

    python3 -m unittest tests.test_em2_ledger_checks -v
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "archive"))   # P4.2: ledger_em2_consolidate.py is archived
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402
import ledger as led  # noqa: E402
import guard_rules as kit_say_it_once  # noqa: E402  (P2.2: its Stop rules, now save_on_stop's)
import ledger_em2_consolidate as em2  # noqa: E402

THEMES = ("platform leak", "never hide an error", "git is the one source", "stale board copy", "token waste")


def live(mdir):
    return [e for e in led.load_entries(mdir) if e["status"] in led.LIVE]


def tmp_memory(test):
    d = tempfile.mkdtemp(prefix="em2-")
    test.addCleanup(shutil.rmtree, d, True)
    m = os.path.join(d, ".board", "memory")
    os.makedirs(m)
    return d, m


class I1Themes(unittest.TestCase):
    """I1: every repeated theme has exactly one live entry, and that entry names a check that exists."""

    def test_I1_each_repeated_theme_one_live_entry_with_a_check(self):
        """On a ledger of its own: one entry per theme, each naming a test that exists, reads as checked; a theme said
        twice (singular and plural) is one theme; a check whose file is gone reads as failed, naming its target."""
        d, m = tmp_memory(self)
        os.makedirs(os.path.join(d, "tests"))
        for i, th in enumerate(THEMES):
            with open(os.path.join(d, "tests", "test_t%d.py" % i), "w") as fh:
                fh.write("import unittest\n")
            led.observe(m, "rule %d" % i, theme=th, kind="rule", enforced_by="test:tests/test_t%d.py" % i)
        led.observe(m, "the same theme again", theme="stale board copies", kind="rule",
                    enforced_by="test:tests/test_gone.py")
        by = {}
        for e in live(m):
            by.setdefault(kit._posts.theme_norm(e["theme"]), []).append(e["id"])
        self.assertEqual(sorted(len(v) for v in by.values()), [1] * (len(THEMES) - 1) + [2], by)
        res = {e["theme"]: led.check_entry(d, e, run=False) for e in live(m)}
        for th in THEMES:
            self.assertTrue(res[th]["checks"], th)
            self.assertNotEqual(res[th]["status"], "fail", res[th])
        gone = res["stale board copies"]
        self.assertEqual(gone["status"], "fail", gone)
        self.assertIn("tests/test_gone.py", gone["why"])

    def test_stress_I1_a_refusal_of_a_checked_theme_adds_no_ledger_line(self):
        """The cause of the 17 'stale board copy' lines: each refusal added one. Now the refusal is the check working."""
        d, m = tmp_memory(self)
        stale = "the post is not on the board yet (https://claude.ai/artifact/x): its local copy differs"
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KIT_NO_LEDGER", None)
            kit._posts.record_refusal("s1", stale, root=d)               # nothing checks the theme yet: one line
            self.assertEqual([e["theme"] for e in live(m)], ["stale board copy"])
            led.observe(m, "A post changed only locally is refused", theme="stale board copies", kind="rule",
                        enforced_by="refusal:scripts/kit.py#the post is not on the board yet")
            for s in ("s2", "s3", "s4"):                          # plural theme spelling, three other steps
                kit._posts.record_refusal(s, stale, root=d)
            self.assertEqual(len(live(m)), 2, [e["id"] for e in live(m)])
            kit._posts.record_refusal("s5", "the trunk moved since you started and merging it conflicts in x.py", root=d)
            self.assertEqual(len(live(m)), 3, "an unchecked theme still counts its fix")


class I1Repeats(unittest.TestCase):
    """I1, found live in this step: the WASTE hook wrote one more line on a theme its own check covers, and gave it the
    id of an entry in the archive (O19)."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="em2-sig-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.m = os.path.join(self.t, ".board", "memory")
        os.makedirs(os.path.join(self.t, ".kit"))
        os.makedirs(self.m)
        old = os.environ.get("KIT_SIGNAL_DIR")
        self.addCleanup(lambda: os.environ.pop("KIT_SIGNAL_DIR", None) if old is None else os.environ.__setitem__("KIT_SIGNAL_DIR", old))
        os.environ["KIT_SIGNAL_DIR"] = self.t
        import observe_rules
        self.sig = observe_rules

    def suite_thrice(self):
        self.sig.on_prompt({"prompt": "go", "session_id": "w", "cwd": self.t})
        said = [self.sig.on_tool({"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": "w", "cwd": self.t,
                                  "tool_input": {"command": "python3 -m unittest tests.x"}}) for _ in range(3)]
        return said[-1]

    def test_I1_the_waste_hook_says_it_but_adds_no_line_on_a_checked_theme(self):
        led.observe(self.m, "Waste is said by the hook", theme="token waste", enforced_by="hook:observe.py")
        self.assertIn("WASTE", self.suite_thrice())
        self.assertEqual(len(live(self.m)), 1, [e["summary"][:40] for e in live(self.m)])

    def test_stress_I1_unchecked_theme_still_logged_and_new_ids_skip_the_archive(self):
        led.observe(self.m, "first", entry_id="O1")
        led.observe(self.m, "second", entry_id="O2")
        led.replace(self.m, "O1", "O2")                          # O2 now lives in the archive only
        self.assertIn("WASTE", self.suite_thrice())               # no checked entry on the theme: the line is written
        ids = sorted(e["id"] for e in live(self.m))
        self.assertEqual(ids, ["O1", "O3"], "a new entry took an archived id")


class I2Archive(unittest.TestCase):
    """I2: every entry taken out of the live ledger is in the archive with its successor and the reason, on a ledger
    of its own and a consolidation plan of its own (EM2's real groups are a past run's record)."""

    GROUPS = {"W1": ("rule", "the one rule of its theme", "a theme", "test:tests/test_w1.py", ["L1", "L2"], "said again")}
    RETIRE = {"L3": "nothing can check it"}

    def ledger(self):
        d, m = tmp_memory(self)
        for i in ("W1", "L1", "L2", "L3", "K1"):
            led.observe(m, "entry %s" % i, entry_id=i, kind="rule")
        plan = mock.patch.multiple(em2, GROUPS=self.GROUPS, RETIRE=self.RETIRE, CHECKS={})
        plan.start()
        self.addCleanup(plan.stop)
        return m

    def test_I2_every_archived_entry_has_its_successor_and_reason(self):
        m = self.ledger()
        r = em2.apply(m)
        self.assertEqual((r["before"], r["after"], r["archived"]), (5, 2, 3))
        arch = {e["id"]: e for e in led.load_archive(m)}
        self.assertEqual(sorted(e["id"] for e in live(m)), ["K1", "W1"])
        for lid, wid in (("L1", "W1"), ("L2", "W1"), ("L3", "")):
            self.assertEqual(arch[lid].get("replaced_by") or "", wid, lid)
            self.assertTrue((arch[lid].get("because") or "").startswith("EM2: "), arch[lid])
            self.assertEqual(arch[lid]["summary"], "entry %s" % lid, "%s lost its words" % lid)
        w1 = next(e for e in live(m) if e["id"] == "W1")
        self.assertEqual((w1["theme"], w1["enforced_by"]), ("a theme", "test:tests/test_w1.py"))

    def test_stress_I2_the_run_is_repeatable_and_idempotent_on_a_rebuilt_copy(self):
        """Run twice: the second moves nothing and keeps the archive as it was; an entry's own reason is kept before
        EM2's."""
        m = self.ledger()
        led.save_entries(m, [dict(e, because="its own reason") if e["id"] == "L1" else e for e in led.load_entries(m)])
        em2.apply(m)
        once = sorted((e["id"], e.get("replaced_by")) for e in led.load_archive(m))
        self.assertEqual(em2.apply(m)["archived"], 0)
        self.assertEqual(sorted((e["id"], e.get("replaced_by")) for e in led.load_archive(m)), once)
        l1 = next(e for e in led.load_archive(m) if e["id"] == "L1")
        self.assertEqual(l1["because"].split(" | ")[0], "its own reason")
        self.assertIn("EM2: ", l1["because"])


class I3AsksPush(unittest.TestCase):
    """I3 (R6): a session that asks him a question with its work unpushed is caught by the hook R6 names (NR1: by the
    question's mark and git's count, never by its words)."""

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        import test_asks_push_cases as cases
        self.d = tempfile.mkdtemp(prefix="em2-i3-")
        self.cases, self.p = cases, cases.repo(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_I3_r6_names_the_hook_and_the_hook_refuses_a_push_question(self):
        # the hook R6 names is there (P2.2: the Stop pass is save_on_stop.py's); which entry names it is the ledger's
        self.assertEqual(led.run_check(ROOT, "hook", "save_on_stop.py")["status"], "ok")
        v = kit_say_it_once.closing_reason("Done. Want me to push this?", {"cwd": self.p})
        self.assertTrue(v, "the stop hook let a push question through")

    def test_stress_I3_his_language_and_paraphrases(self):
        asks = ["Shall I push now?", "OK to push?", "Je peux pousser ?", "Puis-je pousser la branche ?", "On pousse ?"]
        fine = ["Pushed to origin/em2.", "Je pousse, puis je lance les tests."]
        data = {"cwd": self.p}
        self.assertEqual([t for t in asks if not kit_say_it_once.asks_push(t, data)], [])
        self.assertEqual([t for t in fine if kit_say_it_once.asks_push(t, data)], [])
        self.cases.git(self.p, "push", "-q", "origin", "work")
        self.assertEqual([t for t in asks if kit_say_it_once.asks_push(t, data)], [], "pushed: nothing left to ask about")


class D6NoNewStep(unittest.TestCase):
    """I4 (D6): a redo cause seen twice, or a kind of fix that repeats, goes to the step that knows most, never a new step."""

    def rows(self, root, steps, fault="main red", kind="done refused"):
        d = os.path.join(root, ".board", "memory", "redo")
        os.makedirs(d, exist_ok=True)
        for i, s in enumerate(steps):
            with open(os.path.join(d, "%s.jsonl" % s), "a") as fh:
                fh.write(json.dumps({"step": s, "fault": fault, "kind": kind, "minutes": 3, "tokens": 10,
                                     "at": "2026-12-01T0%d:00:00Z" % i}) + "\n")

    def test_I4_redo_twice_goes_to_the_step_that_hit_it(self):
        d, _ = tmp_memory(self)
        self.rows(d, ["step-a", "step-b"])
        handed = []
        # G2F-CL89: the step it goes to is a post of the board (a lost local post is nobody to hand it to)
        with mock.patch.object(kit._step_new, "step_new", side_effect=AssertionError("D6: a new step was made")), \
                mock.patch.object(kit._posts, "_get_post", side_effect=lambda p, **k: {"status": "in progress"}), \
                mock.patch.object(kit._guide, "subtask", side_effect=lambda pid, t, s="open", **k: handed.append((pid, t)) or {"post": pid}):
            out = kit._redo.redo_raise(root=d)
        self.assertEqual([(o["post"], o.get("handed")) for o in out], [("step-b", True)])
        self.assertEqual([h[0] for h in handed], ["step-b"])
        self.assertTrue(handed[0][1], "handed with no words")
        with mock.patch.object(kit._guide, "subtask", side_effect=AssertionError("handed twice")), \
                mock.patch.object(kit._posts, "_get_post", side_effect=lambda p, **k: {"status": "in progress"}):
            self.assertEqual(kit._redo.redo_raise(root=d), [], "once handed, never again")

    def test_stress_I4_no_step_named_ledger_design_without_post_and_the_alarm_wording(self):
        d, m = tmp_memory(self)
        self.rows(d, ["board", "board"])                         # nobody by name: said, never a step
        with mock.patch.object(kit._step_new, "step_new", side_effect=AssertionError("D6: a new step was made")):
            out = kit._redo.redo_raise(root=d)
            self.assertTrue(out[0].get("error"), out)
            with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=m):
                for i in range(3):
                    led.record_fix(m, "platform leak", "leak %d" % i, "s%d" % i)
                r = kit._memory.plan_design("platform leak", train="green-main")
                self.assertTrue(r.get("error"), r)
                self.assertFalse(r.get("post"), r)
                first, _ = kit._resume_delta.alarm_lines()
        self.assertTrue(any("platform leak" in l for l in first), "three fixes of one kind are still raised")
        self.assertFalse(any("--train" in l for l in first), first)


class I5Port(unittest.TestCase):
    """I5: a test's board server never binds the real board's port 8765."""

    def env(self):
        return dict(os.environ, KIT_TEST="1", KIT_TEST_GUARD=os.path.join(ROOT, "kit", "test_guard.py"))

    def guard(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("em2_guard", os.path.join(ROOT, "kit", "test_guard.py"))
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        return g

    def refusal(self):
        """The guard's own refusal of 8765, as it words it today (the test never fixes the words)."""
        with mock.patch.dict(os.environ, {"KIT_TEST": "1"}):
            with self.assertRaises(SystemExit) as c:
                self.guard().check_port(8765)
        return str(c.exception.code)

    def test_I5_a_test_run_refuses_port_8765_and_takes_a_free_one(self):
        g = self.guard()
        with mock.patch.dict(os.environ, {"KIT_TEST": "1"}):
            with self.assertRaises(SystemExit) as c:
                g.check_port(8765)
            self.assertIn("8765", str(c.exception.code))
            g.check_port(18765)
            g.check_port("8765x")                                # not a port: nothing to refuse
        with mock.patch.dict(os.environ, {"KIT_TEST": ""}):
            g.check_port(8765)                                   # outside a test run: the real board may

    def test_stress_I5_board_server_and_takeover_refuse_8765_before_binding(self):
        """Run the real board_server.py on 8765 in a test run: it must refuse by the guard's words, not fail on 'address
        in use' (the real board may hold the port here); web_takeover's start_board says DID NOT START."""
        d = tempfile.mkdtemp(prefix="em2-srv-")
        self.addCleanup(shutil.rmtree, d, True)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "board", "board_server.py"), "--port", "8765",
                            "--root", d], capture_output=True, text=True, timeout=60, env=self.env(), cwd=d)
        said = self.refusal()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(said, r.stdout + r.stderr)                 # the guard's refusal, not 'address in use'
        self.assertFalse(os.path.exists(os.path.join(d, ".kit", "board_data", "board.db")))
        code = ("import sys;sys.path.insert(0,%r);import web_takeover as w;w.port=lambda:8765;"
                "w.healthy=lambda p:(_ for _ in ()).throw(AssertionError('probed'));print(w.start_board())"
                % os.path.join(ROOT, "kit"))
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60, env=self.env(), cwd=d)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)    # refused before any probe: `healthy` was never called
        self.assertIn(said, r.stdout)


class D5ShortTests(unittest.TestCase):
    """I6 (D5, D4): no suite runs past 10 minutes, whatever is asked; git stays the one source of the board."""

    def test_I6_every_run_caps_a_suite_at_ten_minutes(self):
        import run_all_tests as rat
        self.assertEqual(rat.SUITE_LIMIT, 600)
        self.assertEqual(rat.suite_limit(0), 600)
        self.assertEqual(rat.suite_limit(30), 30)
        self.assertEqual(rat.suite_limit(3600), 600, "D5: a longer limit asked is still 10 min")

    def test_stress_I6_garbage_limits_and_a_suite_past_the_cap_is_stopped(self):
        import run_all_tests as rat
        for g in ("abc", None, -5, "600.5", float("inf")):
            self.assertLessEqual(rat.suite_limit(g), 600, g)
        sleeper = os.path.join(tempfile.mkdtemp(prefix="em2-slow-"), "test_slow.py")
        self.addCleanup(shutil.rmtree, os.path.dirname(sleeper), True)
        with open(sleeper, "w") as fh:
            fh.write("import time\ntime.sleep(30)\n")
        # the cap reaches run(): a 30 s suite under a 1 s cap is stopped "slow" (then rerun alone, then "too long")
        self.assertEqual(_run_one(rat, sleeper, max_s=rat.suite_limit(1)), "slow")


def _run_one(rat, path, max_s):
    """Drive run_all_tests.run on one hand-made suite (its own command), the way main() does."""
    import time
    name = os.path.basename(path)
    suite = (name, [sys.executable, "-I", path], [])
    out = []
    t0 = time.monotonic()
    results = rat.run([suite], {}, rat.Files(), 1, dict(os.environ), out.append, listen=False, max_s=max_s)
    if time.monotonic() - t0 > 25:
        return "waited"
    return next((r[3] for r in results), "none")


class R5FoundBugsFixed(unittest.TestCase):
    """R5: a kit bug found is fixed (or handed to a step), never only logged: a kind fixed three times with nobody on it
    stops launch and land."""

    def test_R5_three_logged_fixes_block_launch_and_logging_never_opens_it(self):
        d, m = tmp_memory(self)
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=m):
            with mock.patch.dict(os.environ, {"KIT_TEST": ""}):
                self.assertEqual(kit._resume_delta.design_gate("launch"), "", "nothing logged yet: no gate")
            for i in range(3):
                led.record_fix(m, "silent error", "the push failed without a word (%d)" % i, "s%d" % i)
            gate = kit._resume_delta.design_gate("launch")
            self.assertIn("silent error", gate)                           # the gate names the kind it stops on
            led.record_fix(m, "silent error", "logged once more", "s9")      # logging it again opens nothing
            self.assertIn("silent error", kit._resume_delta.design_gate("launch"))
            self.assertTrue(kit._memory.plan_design("silent error").get("error"))   # nor a new step (D6)
            r = kit._memory.plan_design("silent error", post="a-step-long-complete")  # nor a name with no check
            self.assertTrue(r.get("error"), r)
            self.assertIn("silent error", kit._resume_delta.design_gate("launch"))


class I8Goal(unittest.TestCase):
    """I8 [goal]: the orchestrator's resume shows no owner rule or decision without a check, and names one added
    without, on a ledger of its own (the real ledger's state is `kit.py ledger`'s check, read at run time)."""

    def ledger(self):
        d, m = tmp_memory(self)
        led.observe(m, "Every rule names its check", kind="rule", quote="each rule its check",
                    enforced_by="test:tests/test_em2_ledger_checks.py::I8Goal")    # the kit's own file: it is there
        led.observe(m, "Git is the one source", kind="decision", quote="git is the source", enforced_by="hook:guard.py")
        return d, m

    def alarm(self, m):
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=m):
            first, then = kit._resume_delta.alarm_lines()
        return first + then

    def test_I8_real_ledger_no_unchecked_rule_or_decision_and_review_only_down_80(self):
        d, m = self.ledger()
        for e in live(m):
            self.assertTrue(led.check_specs(e["enforced_by"]), e["id"])
        said = self.alarm(m)
        self.assertFalse([l for l in said if "each rule its check" in l or "git is the source" in l], said)

    def test_stress_I8_the_alarm_still_says_an_unchecked_decision_added_to_a_copy(self):
        """The reader above is not blind: it names a decision added without a check, and a rule let in unchecked."""
        d, m = self.ledger()
        led.observe(m, "Every page is phone first", kind="decision", quote="phone first", because="the owner")
        led.observe(m, "Never ask him to run a command", kind="rule", quote="never ask me to run anything",
                    planned="a-step-that-stalled")     # DY1: only a planned step lets his rule in with no check
        said = self.alarm(m)
        self.assertTrue(any("phone first" in l for l in said), said)
        self.assertTrue(any("never ask me to run anything" in l for l in said), said)
        self.assertFalse([l for l in said if "each rule its check" in l], said)


if __name__ == "__main__":
    unittest.main()
