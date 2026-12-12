"""EM2: the ledger's backlog becomes checks. The task: "the ledger is short and every live line is enforced: each
repeated theme has one entry and one check; the owner's rules R5, R6, R7 and decisions D4, D5, D6 each get a test or
hook that fails when broken; one-off observations are archived with the reason". D6, the owner (2026-12-01): "A problem
doesn't add a new part, you get the part with the most info to fix it".

Each test is named for its intent case (I1..I8 on the post `em2-the-ledger-s-backlog-becomes-checks-dupl`) and each
case has a stress variant. The real ledger (.board/memory/ledger.md) is read, never written; every write goes to a
throwaway folder.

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

MEM = os.path.join(ROOT, ".board", "memory")
REVIEW_ONLY_BEFORE = 129            # live entries whose enforced_by was `review` before EM2 (of 134 live)
UNCHECKABLE = {"F36"}               # kept live, honestly unchecked: the review start is still relayed (no kit check yet)
THEMES = ("platform leak", "never hide an error", "git is the one source", "stale board copy", "conflict with the trunk",
          "literal task not intent", "branch carries another step", "orchestrator error", "token waste",
          "redo is logged as a failure")


def live(mdir=MEM):
    return [e for e in led.load_entries(mdir) if e["status"] in led.LIVE]


def em2_moved():
    """The ids EM2's consolidation took out of the live ledger."""
    return {lid for g in em2.GROUPS.values() for lid in g[4]} | set(em2.RETIRE)


def live_successor(eid, mdir=MEM):
    """The live entry `eid` is, or was merged into (its archived copy's replaced_by, followed)."""
    now = {e["id"]: e for e in live(mdir)}
    arch = {e["id"]: e for e in led.load_archive(mdir)}
    seen = set()
    while eid not in now and eid in arch and eid not in seen:
        seen.add(eid)
        eid = arch[eid].get("replaced_by") or ""
    return now[eid]


def tmp_memory(test):
    d = tempfile.mkdtemp(prefix="em2-")
    test.addCleanup(shutil.rmtree, d, True)
    m = os.path.join(d, ".board", "memory")
    os.makedirs(m)
    return d, m


class I1Themes(unittest.TestCase):
    """I1: every repeated theme has exactly one live entry, and that entry names a check that exists."""

    def test_I1_each_repeated_theme_one_live_entry_with_a_check(self):
        by = {}
        for e in live():
            if e.get("theme"):
                by.setdefault(kit._posts.theme_norm(e["theme"]), []).append(e["id"])
        for th in THEMES:
            self.assertEqual(len(by.get(kit._posts.theme_norm(th), [])), 1, (th, by.get(kit._posts.theme_norm(th))))
        dup = {k: v for k, v in by.items() if len(v) > 1}
        self.assertEqual(dup, {}, "two live entries on one theme")
        for e in live():
            if e["id"] in UNCHECKABLE:
                continue
            r = led.check_entry(ROOT, e, run=False)
            self.assertTrue(r["checks"], "%s names no check" % e["id"])
            self.assertNotIn("no longer", r["why"], "%s: %s" % (e["id"], r["why"]))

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
    """I2: every entry taken out of the live ledger is in the archive with its successor and the reason."""

    def test_I2_every_archived_entry_has_its_successor_and_reason(self):
        arch = {e["id"]: e for e in led.load_archive(MEM)}
        ids = {e["id"] for e in live()}
        moved = [(lid, wid) for wid, g in em2.GROUPS.items() for lid in g[4]] + [(i, "") for i in em2.RETIRE]
        self.assertGreaterEqual(len(moved), 100)
        for lid, wid in moved:
            self.assertIn(lid, arch, "%s is neither live nor archived: lost" % lid)
            self.assertNotIn(lid, ids, "%s is still live" % lid)
            a = arch[lid]
            self.assertEqual(a.get("replaced_by") or "", wid, lid)
            self.assertIn("EM2: ", a.get("because") or "", "%s archived without its reason" % lid)
            if wid:                         # live, or merged since into a live rule (EM5: R5 into D6)
                self.assertIn(live_successor(wid)["id"], ids, "%s points to %s, not live" % (lid, wid))
            self.assertTrue(a.get("summary"), "%s lost its words" % lid)

    def test_stress_I2_the_run_is_repeatable_and_idempotent_on_a_rebuilt_copy(self):
        """Rebuild the ledger as it was (archived entries live again), run the consolidation twice: the same live ids,
        and the second run moves nothing."""
        d, m = tmp_memory(self)
        arch = [dict(e, status="active", replaced_by="", because=(e.get("because") or "").split(" | EM2: ")[0].replace("EM2: ", "")
                     if "EM2: " in (e.get("because") or "") else e.get("because"))
                for e in led.load_archive(MEM) if "EM2: " in (e.get("because") or "") and e["id"] in em2_moved()]
        # EM5 merged rules later (R5, R11..R13 into D6): live again here, they are left out of the comparison
        later = [dict(e, status="active", replaced_by="") for e in led.load_archive(MEM)
                 if not ("EM2: " in (e.get("because") or "") and e["id"] in em2_moved()) and not re.search(r"\.\d+$", e["id"])]
        led.save_entries(m, live() + arch + later)
        before = len(led.load_entries(m))
        r1 = em2.apply(m)
        self.assertEqual(r1["before"], before)
        gone = {e["id"] for e in later}
        self.assertEqual(sorted(e["id"] for e in live(m) if e["id"] not in gone), sorted(e["id"] for e in live()))
        self.assertEqual(em2.apply(m)["archived"], 0)
        self.assertEqual(len(led.load_archive(m)), len(arch))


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
        r6 = next(e for e in live() if e["id"] == "R6")
        specs = dict(led.check_specs(r6["enforced_by"]))
        self.assertEqual(specs.get("test"), "tests/test_em2_ledger_checks.py::I3AsksPush")   # P2.2: the Stop pass is save_on_stop.py's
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
        self.assertEqual(handed[0][0], "step-b")
        self.assertIn("never a third redo", handed[0][1])
        with mock.patch.object(kit._guide, "subtask", side_effect=AssertionError("handed twice")), \
                mock.patch.object(kit._posts, "_get_post", side_effect=lambda p, **k: {"status": "in progress"}):
            self.assertEqual(kit._redo.redo_raise(root=d), [], "once handed, never again")

    def test_stress_I4_no_step_named_ledger_design_without_post_and_the_alarm_wording(self):
        d, m = tmp_memory(self)
        self.rows(d, ["board", "board"])                         # nobody by name: said, never a step
        with mock.patch.object(kit._step_new, "step_new", side_effect=AssertionError("D6: a new step was made")):
            out = kit._redo.redo_raise(root=d)
            self.assertIn("D6", out[0]["error"])
            with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=m):
                for i in range(3):
                    led.record_fix(m, "platform leak", "leak %d" % i, "s%d" % i)
                r = kit._memory.plan_design("platform leak", train="green-main")
                self.assertIn("REFUSED (D6)", r["error"])
                first, _ = kit._resume_delta.alarm_lines()
        self.assertTrue(first, "three fixes of one kind are still raised")
        self.assertFalse(any("--train" in l for l in first), first)
        self.assertTrue(any("knows most" in l for l in first), first)


class I5Port(unittest.TestCase):
    """I5: a test's board server never binds the real board's port 8765."""

    def env(self):
        return dict(os.environ, KIT_TEST="1", KIT_TEST_GUARD=os.path.join(ROOT, "kit", "test_guard.py"))

    def test_I5_a_test_run_refuses_port_8765_and_takes_a_free_one(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("em2_guard", os.path.join(ROOT, "kit", "test_guard.py"))
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        with mock.patch.dict(os.environ, {"KIT_TEST": "1"}):
            with self.assertRaises(SystemExit) as c:
                g.check_port(8765)
            self.assertIn("real board's port 8765", str(c.exception.code))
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
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("real board's port 8765", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(d, ".kit", "board_data", "board.db")))
        code = ("import sys;sys.path.insert(0,%r);import web_takeover as w;w.port=lambda:8765;"
                "w.healthy=lambda p:(_ for _ in ()).throw(AssertionError('probed'));print(w.start_board())"
                % os.path.join(ROOT, "kit"))
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60, env=self.env(), cwd=d)
        self.assertIn("DID NOT START", r.stdout, r.stdout + r.stderr)
        self.assertIn("real board's port 8765", r.stdout)


class D5ShortTests(unittest.TestCase):
    """I6 (D5, D4): no suite runs past 10 minutes, whatever is asked; git stays the one source of the board."""

    def test_I6_every_run_caps_a_suite_at_ten_minutes(self):
        import run_all_tests as rat
        self.assertEqual(rat.SUITE_LIMIT, 600)
        self.assertEqual(rat.suite_limit(0), 600)
        self.assertEqual(rat.suite_limit(30), 30)
        self.assertEqual(rat.suite_limit(3600), 600, "D5: a longer limit asked is still 10 min")
        d4 = next(e for e in live() if e["id"] == "D4")
        tests = [t for k, t in led.check_specs(d4["enforced_by"]) if k == "test"]
        self.assertTrue(any("test_cl16_board_in_git.py" in t for t in tests), d4["enforced_by"])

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
            for i in range(3):
                led.record_fix(m, "silent error", "the push failed without a word (%d)" % i, "s%d" % i)
            gate = kit._resume_delta.design_gate("launch")
            self.assertIn("NOT LAUNCH", gate)
            self.assertIn("silent error", gate)
            led.record_fix(m, "silent error", "logged once more", "s9")      # logging it again opens nothing
            self.assertIn("NOT LAUNCH", kit._resume_delta.design_gate("launch"))
            self.assertIn("REFUSED (D6)", kit._memory.plan_design("silent error")["error"])   # nor a new step
            r = kit._memory.plan_design("silent error", post="a-step-long-complete")         # nor a name with no check
            self.assertIn("NOT recorded", r.get("error", ""))
            self.assertIn("NOT LAUNCH", kit._resume_delta.design_gate("launch"))
        r5 = live_successor("R5")          # EM5 merged R5 into the one rule of its topic (D6): its check went with it
        self.assertIn("def design_gate(", r5["enforced_by"])


class I8Goal(unittest.TestCase):
    """I8 [goal]: on this repo's real ledger, the orchestrator's resume shows no owner rule or decision without a check,
    and review-only live entries dropped by at least 80% (from 129)."""

    def test_I8_real_ledger_no_unchecked_rule_or_decision_and_review_only_down_80(self):
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=MEM):
            first, then = kit._resume_delta.alarm_lines()
        self.assertEqual([l for l in first + then if "no check" in l or "nothing enforces" in l], [], first + then)
        for e in live():
            if e["kind"] in ("rule", "decision"):
                self.assertTrue(led.check_specs(e["enforced_by"]), "%s (%s) has no check" % (e["id"], e["kind"]))
        review_only = [e["id"] for e in live() if not led.check_specs(e.get("enforced_by"))]
        self.assertLessEqual(len(review_only), REVIEW_ONLY_BEFORE // 5, review_only)

    def test_stress_I8_the_alarm_still_says_an_unchecked_decision_added_to_a_copy(self):
        """The count above is not blind: the same reader names a decision added without a check."""
        d, m = tmp_memory(self)
        shutil.copy(os.path.join(MEM, "ledger.md"), os.path.join(m, "ledger.md"))
        led.observe(m, "Every page is phone first", kind="decision", quote="phone first", because="the owner")
        led.observe(m, "Never ask him to run a command", kind="rule", quote="never ask me to run anything",
                    planned="a-step-that-stalled")     # DY1: only a planned step lets his rule in with no check
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=m):
            first, then = kit._resume_delta.alarm_lines()
        self.assertTrue(any("has no check" in l and "phone first" in l for l in then), then)
        self.assertTrue(any("never ask me to run anything" in l for l in then), then)


if __name__ == "__main__":
    unittest.main()
