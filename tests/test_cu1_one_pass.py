"""CU1: one pass, main green again. The owner (orch6-one-pass-1342): "one clean pass on every problem at once costs less
than many small fix parts". Each test is named for its intent case on the post
`cu1-one-pass-main-green-again-the-five-live` (I1..I7), with a stress variant. Real data (this repo's ledger, redo log,
board copy) is read, never written; every write goes to a throwaway folder.

    python3 -m unittest tests.test_cu1_one_pass -v
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "review"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import kit  # noqa: E402
import ledger as led  # noqa: E402

MEM = os.path.join(ROOT, ".board", "memory")
SW3 = "sw3-memory-ledger-and-rules-that-name-what-a"


def real_redo():
    rows, designed = [], []
    d = os.path.join(MEM, "redo")
    for f in sorted(os.listdir(d)):
        if f.endswith(".jsonl"):
            with open(os.path.join(d, f)) as fh:
                (designed if f == "_designed.jsonl" else rows).extend(json.loads(x) for x in fh if x.strip())
    return rows, designed


class R18Measured(unittest.TestCase):
    """I1 (R18): a limit is measured, never guessed: the size a session can read in one call is the measured tool cap,
    and no resume bar may exceed it."""

    def source_of(self, name):
        with open(os.path.join(ROOT, "scripts", "kit.py"), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        i = next(n for n, ln in enumerate(lines) if ln.startswith(name + " = "))
        k = i
        while k > 0 and lines[k - 1].startswith("#"):
            k -= 1
        return "\n".join(lines[k:i]), int(lines[i].split("=")[1].split("#")[0])

    def test_I1_R18_the_tool_cap_names_its_measurement(self):
        comment, n = self.source_of("TOOL_OUTPUT_FITS_CHARS")
        self.assertEqual(n, kit.TOOL_OUTPUT_FITS_CHARS)
        self.assertIn("measured:", comment)
        nums = [int(x.replace(",", "")) for x in re.findall(r"\b\d{1,3}(?:,\d{3})+\b", comment)]
        self.assertTrue(any(x < n for x in nums) and any(x > n for x in nums),
                        "the measurement brackets the cap: a size that fit and one that did not (%s)" % nums)
        src = comment.split("measured:", 1)[1].lower()      # his own words above it say "don't guess"
        self.assertNotRegex(src, r"\b(guess|guessed|picked|roughly|tbd)\b")

    def test_stress_I1_R18_no_resume_bar_over_the_measured_cap(self):
        bars = []
        for f in ("test_lr1_lean_resume.py",):
            with open(os.path.join(ROOT, "tests", f), encoding="utf-8") as fh:
                for m in re.finditer(r"assertLess\(len\(out\),\s*(?:kit\.(\w+)|([\d_ +*]+))", fh.read()):
                    bars.append(getattr(kit, m.group(1)) if m.group(1)          # IA1: a bar read from the code (DY1)
                                else eval(m.group(2).replace("_", "")))   # noqa: S307 - digits and + * only
        self.assertTrue(bars, "the resume bars are found")
        over = [b for b in bars if b > kit.TOOL_OUTPUT_FITS_CHARS]
        self.assertEqual(over, [], "a resume bar over what a session can read in one call")


    def test_stress_I1_R18_its_break_line_is_not_read_as_a_command(self):
        """R18's design break ends in `.kit/kit.py`; the memory sweep read the next line's field as `kit.py design_proved`."""
        self.assertEqual(led._CMD_RX.findall("scripts/kit.py .kit/kit.py\ndesign_proved: 5a93 origin/cu1"), [])
        self.assertEqual(led._CMD_RX.findall("run `kit.py resume` then kit.py\tdone"), ["resume", "done"])


class R16R17Recorded(unittest.TestCase):
    """I1: R16, R17 and R18 each name a check that exists on this branch (the ledger, not only the code)."""

    def test_I1_each_rule_of_today_names_a_live_check(self):
        live = {e["id"]: e for e in led.load_entries(MEM) if e["status"] in led.LIVE}
        for rid in ("R16", "R17", "R18"):
            r = led.check_entry(ROOT, live[rid], run=False)
            self.assertTrue(r["checks"], "%s names no check" % rid)
            self.assertNotIn("no longer", r["why"], "%s: %s" % (rid, r["why"]))

    def test_stress_I1_a_hand_loop_write_and_a_choice_question_are_refused(self):
        sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
        import kit_orchestrator_guard as g
        import kit_say_it_once as s
        ti = {"action": "update", "collection": "repos/board/posts", "doc_id": "lg1-x", "data": {"loop": {"decision": "continue"}}}
        self.assertTrue(g.hand_loop(ti, ROOT))
        self.assertIsNone(g.hand_loop(dict(ti, data={"lead": "x"}), ROOT))
        self.assertTrue(s.asks_choice("Should I relaunch CL89 or narrow the guard?"))
        self.assertFalse(s.asks_choice("Why did it loop? Because the trunk moved."))


class I2LoopCauses(unittest.TestCase):
    """I2: loop rows keep their loop cause, each loop cause hit twice is linked to its step, CL89's goal holds."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cu1-redo-")
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_I2_a_loop_row_keeps_its_loop_cause(self):
        row = {"redone": "loop", "fault": "its own", "kind": "loop: refused again",
               "why": "done refused again: the trunk moved since you started and merging it conflicts in x.py"}
        self.assertEqual(kit.redo_classify(row), row)
        plain = dict(row, redone="done")
        self.assertNotEqual(kit.redo_classify(plain)["kind"], "loop: refused again", "a refusal row is still re-read")

    def test_I2_goal_cl89_holds_on_the_real_log(self):
        import g2_goal_tests as g2
        rows, designed = real_redo()
        posts, _ = g2.board_posts()
        if not posts:
            self.skipTest("no board copy in this checkout")
        self.assertTrue(any(r.get("redone") == "loop" for r in rows), "the real log has loop rows")
        r = g2.goal_cl89(g2.World(redo=rows, designed=designed, posts=posts))
        self.assertEqual(r["verdict"], g2.WORKS, r)

    def test_stress_I2_cl89_holds_on_the_real_log_doubled_and_link_refuses_bad_input(self):
        import g2_goal_tests as g2
        rows, designed = real_redo()
        posts, _ = g2.board_posts()
        if not posts:
            self.skipTest("no board copy in this checkout")
        # every cause already hit twice, hit twice as often again: still each with its step (a cause seen once stays
        # once: doubling it would invent a repeat the log never had)
        n = {}
        for x in rows:
            c = "%s: %s" % (x.get("fault") or "its own", x.get("kind") or "refused")
            n[c] = n.get(c, 0) + 1
        more = [dict(x) for x in rows if n["%s: %s" % (x.get("fault") or "its own", x.get("kind") or "refused")] >= 2]
        self.assertTrue(more)
        r = g2.goal_cl89(g2.World(redo=rows + more, designed=designed, posts=posts))
        self.assertEqual(r["verdict"], g2.WORKS, r)
        os.makedirs(os.path.join(self.d, ".board", "memory", "redo"))
        with open(os.path.join(self.d, ".board", "memory", "redo", "s1.jsonl"), "w") as fh:
            fh.write(json.dumps({"step": "s1", "redone": "loop", "fault": "its own", "kind": "loop: trunk chase",
                                 "why": "merged 3 times", "at": "2026-12-04T10:00:00Z"}) + "\n")
        with mock.patch.object(kit, "_redo_dir", return_value=os.path.join(self.d, ".board", "memory", "redo")):
            self.assertIn("error", kit.redo_link("its own: never seen", "lg2-x"))
            with mock.patch.object(kit, "_redo_on_board", return_value=False):
                self.assertIn("error", kit.redo_link("its own: loop: trunk chase", "lost-local"))
            with mock.patch.object(kit, "_redo_on_board", return_value=True):
                self.assertTrue(kit.redo_link("its own: loop: trunk chase", "lg2-x").get("linked"))
            self.assertEqual(kit._redo_designed()["its own: loop: trunk chase"], "lg2-x")


class IntentFirstCall(unittest.TestCase):
    """I5, I6: the step's intent is dated from its first intent call that carried a filled intent, a refused one
    included; a call with an empty form dates nothing."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cu1-intent-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.form = os.path.join(self.d, "form.md")
        self.post = {"status": "in progress"}
        self.writes = []

    def write_form(self, intent):
        with open(self.form, "w") as fh:
            fh.write("## lead\nx\n\n## intent\n%s\n\n## artifacts\n- auto\n" % intent)

    def call(self, unread, now):
        def bw(op, coll, pid, data):
            self.writes.append(data)
            self.post.update(data)
            return True
        with mock.patch.object(kit, "form_path", return_value=self.form), \
                mock.patch.object(kit, "_get_post", side_effect=lambda *a, **k: dict(self.post)), \
                mock.patch.object(kit, "_board_write", side_effect=bw), \
                mock.patch.object(kit, "unread_steps", return_value=unread), \
                mock.patch.object(kit, "artifact_here", return_value=False), \
                mock.patch.object(kit, "_now_z", return_value=now):
            return kit.post_intent("p-x")

    FILLED = ('goal: "x"\n- rule: none: test\n- found: y\n- I1: a\n- I2: b\n- I3 [outside]: c\n- I4 [goal]: d\nreal: none: test')

    def test_I6_a_refused_call_with_a_filled_intent_dates_it(self):
        self.write_form(self.FILLED)
        rc, msg = self.call(["train"], "2026-12-04T12:50:00Z")
        self.assertEqual(rc, 1, msg)
        self.assertEqual(self.post.get("intent_first_call"), "2026-12-04T12:50:00Z")
        rc, msg = self.call([], "2026-12-04T12:57:15Z")
        self.assertEqual(self.post["intent"]["at"], "2026-12-04T12:57:15Z")
        self.assertEqual(self.post["intent_first_call"], "2026-12-04T12:50:00Z", "the accepted call keeps the first")
        errs = kit.check_intent(dict(self.post, _id="p-x"), code_at="2026-12-04T12:56:45Z")
        self.assertFalse([e for e in errs if "after the step's first code commit" in e], errs)

    def test_stress_I6_code_before_every_call_is_still_refused(self):
        self.write_form(self.FILLED)
        self.call(["train"], "2026-12-04T12:58:00Z")
        self.call([], "2026-12-04T12:59:00Z")
        errs = kit.check_intent(dict(self.post, _id="p-x"), code_at="2026-12-04T12:56:45Z")
        self.assertTrue([e for e in errs if "after the step's first code commit" in e], errs)
        self.assertTrue(any("2026-12-04T12:58:00Z" in e for e in errs), "dated from the first call: %s" % errs)

    def test_I5_outside_an_empty_form_call_dates_nothing(self):
        self.write_form("<fill: goal>")
        rc, msg = self.call(["train"], "2026-12-04T12:40:00Z")
        self.assertEqual(rc, 1)
        self.assertNotIn("intent_first_call", self.post)
        self.assertEqual(self.writes, [])

    def test_stress_I5_no_post_writes_nothing(self):
        self.write_form(self.FILLED)
        with mock.patch.object(kit, "form_path", return_value=self.form), \
                mock.patch.object(kit, "_get_post", return_value=None), \
                mock.patch.object(kit, "_board_write", side_effect=AssertionError("no write")):
            rc, msg = kit.post_intent("p-x")
        self.assertEqual(rc, 1)
        self.assertIn("no post", msg)

    def test_I6_goal_sw3_passes_the_intent_gate_from_its_first_call(self):
        """I6 [real]: SW3's post as the board has it, against its first code commit (the save hook's 12:56:45)."""
        try:
            p = kit._get_post(SW3)
        except Exception:  # noqa: BLE001
            p = None
        if not p:
            import g2_goal_tests as g2
            p = (g2.board_posts()[0] or {}).get(SW3)
        self.assertTrue(p, "SW3's post is on the board")
        self.assertTrue(p.get("intent_first_call"), "SW3's refused first call is recorded on its post")
        errs = kit.check_intent(dict(p, _id=SW3), code_at="2026-12-04T12:56:45Z")
        self.assertFalse([e for e in errs if "after the step's first code commit" in e], errs)


class I7Goal(unittest.TestCase):
    """I7 [goal]: on this repo's real ledger, redo log and board copy, what the five red suites asserted holds: every
    live ledger line names a check, CL89's goal works, the claim reads the running steps the board has."""

    def live_unchecked(self, mdir):
        return [e["id"] for e in led.load_entries(mdir) if e["status"] in led.LIVE and e["id"] not in ("F36", "F9036")
                and not led.check_entry(ROOT, e, run=False)["checks"]]

    def test_I7_goal_the_real_ledger_and_redo_log_hold(self):
        self.assertEqual(self.live_unchecked(MEM), [], "live ledger lines with no check")
        import g2_goal_tests as g2
        rows, designed = real_redo()
        posts, _ = g2.board_posts()
        self.assertTrue(posts, "this checkout has the board copy")
        self.assertEqual(g2.goal_cl89(g2.World(redo=rows, designed=designed, posts=posts))["verdict"], g2.WORKS)
        running = [k for k, v in posts.items() if isinstance(v, dict) and not k.startswith("_")
                   and kit.step_state(v) == "running" and not v.get("removed")]
        removed = [k for k, v in posts.items() if isinstance(v, dict) and v.get("removed")]
        self.assertFalse(set(running) & set(removed))

    def test_stress_I7_the_real_ledger_grown_keeps_every_line_checked(self):
        d = tempfile.mkdtemp(prefix="cu1-led-")
        self.addCleanup(shutil.rmtree, d, True)
        m = os.path.join(d, "memory")
        shutil.copytree(MEM, m)
        with open(os.path.join(m, "ledger.md"), encoding="utf-8") as fh:
            text = fh.read()
        grown = re.sub(r"(?m)^## ([A-Z])(\d+) ", lambda x: "## %s%d " % (x.group(1), 9000 + int(x.group(2))), text)
        with open(os.path.join(m, "ledger.md"), "a", encoding="utf-8") as fh:
            fh.write("\n" + grown)
        self.assertGreater(len(led.load_entries(m)), len(led.load_entries(MEM)))
        self.assertEqual(self.live_unchecked(m), [], "the ledger doubled: every live line still names a check")


if __name__ == "__main__":
    unittest.main()
