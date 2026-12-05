"""M17 (the owner, chat, 2026-11-30: "ignored hooks are logged automatically"): the say-it-once Stop hook that blocks a
closing message too long on a turn the owner did not type writes one row by itself, never by hand (F60 was logged by
hand): `kit.py redo say-once`, one row a turn, with session, role, post and characters vs limit, on Claude Code and on
agy. EM2 keeps the ledger at one live line on the checked theme "say it once"; the redo log counts each block and its
second row hands a piece to the step that hit it last (D6: never a new step).

Each test is named for its intent case (I1..I7 on the post `m17-a-session-that-ignores-the-say-it-once-h`). Every write
goes to a throwaway project; the board is a dead port, never the real one.

    python3 -m unittest -v tests.test_m17_say_once_logged
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "kit", "hooks", "kit_say_it_once.py")
FIX = os.path.join(ROOT, "tests", "fixtures", "cl60")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: E402
import ledger as led  # noqa: E402

DEAD_BOARD = "http://127.0.0.1:9"
LONG = "x" * 2293                       # F60: the part's 2,293-character closing


def project(test, script=True):
    d = tempfile.mkdtemp(prefix="m17-")
    test.addCleanup(shutil.rmtree, d, True)
    os.makedirs(os.path.join(d, ".kit"))
    os.makedirs(os.path.join(d, ".board", "memory"))
    if script is True:
        os.symlink(os.path.join(ROOT, "scripts", "kit.py"), os.path.join(d, ".kit", "kit.py"))
    elif script:
        with open(os.path.join(d, ".kit", "kit.py"), "w") as fh:
            fh.write(script)
    return d


def rows(d):
    out = []
    for p in glob.glob(os.path.join(d, ".board", "memory", "redo", "*.jsonl")):
        with open(p, encoding="utf-8") as fh:
            out += [json.loads(l) for l in fh if l.strip()]
    return out


def claude_tp(d, opener, origin, closing, uid="u1"):
    p = os.path.join(d, "t-%s.jsonl" % uuid.uuid4().hex[:6])
    with open(p, "w") as f:
        f.write(json.dumps({"type": "user", "uuid": uid, "origin": {"kind": origin},
                            "message": {"role": "user", "content": opener}}) + "\n")
        f.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": closing}]}}) + "\n")
    return p


def agy_tp(d, closing, source="SYSTEM", step=0):
    p = os.path.join(d, "agy-%s.jsonl" % uuid.uuid4().hex[:6])
    with open(p, "w") as f:
        f.write(json.dumps({"type": "USER_INPUT", "content": "a message from a session", "source": source,
                            "step_index": step}) + "\n")
        f.write(json.dumps({"type": "PLANNER_RESPONSE", "content": closing}) + "\n")
    return p


class Hook:
    """Runs the real Stop hook in a throwaway project; each test its own session id (the /tmp mark is per session)."""

    def setUp(self):
        self.sid = "m17-%s" % uuid.uuid4().hex[:10]
        self.addCleanup(self.unmark)

    def unmark(self):
        try:
            os.remove(os.path.join(tempfile.gettempdir(), "kit-say-%s" % self.sid))
        except OSError:
            pass

    def stop(self, d, tp, role="part", post="m17-x", agy=False, extra_env=None):
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_POST", "KIT_NO_REDO", "KIT_NO_LEDGER",
                                                               "KIT_CHAT_VERBOSE", "KIT_PROJECT_DIR")}
        env.update(CLAUDE_PROJECT_DIR=d, KIT_BOARD_URL=DEAD_BOARD, KIT_ROLE=role)
        if post:
            env["KIT_POST"] = post
        env.update(extra_env or {})
        pl = ({"hookEventName": "Stop", "conversationId": self.sid, "transcriptPath": tp, "terminationReason": "NO_TOOL_CALL",
               "cwd": d} if agy else {"hook_event_name": "Stop", "session_id": self.sid, "transcript_path": tp, "cwd": d})
        p = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(pl), capture_output=True, text=True, env=env,
                           cwd=ROOT, timeout=60)
        blocked = p.returncode == 2 or '"continue"' in p.stdout
        return blocked, p


class I1OneRow(Hook, unittest.TestCase):
    def test_I1_a_part_closing_2293_characters_adds_one_row_with_who_and_how_long(self):
        d = project(self)
        blocked, _ = self.stop(d, claude_tp(d, "[SYSTEM NOTIFICATION] a timer", "task-notification", LONG))
        self.assertTrue(blocked)
        r = rows(d)
        self.assertEqual(len(r), 1, r)
        self.assertEqual((r[0]["session"], r[0]["role"], r[0]["step"], r[0]["chars"], r[0]["limit"], r[0]["kind"]),
                         (self.sid, "part", "m17-x", 2293, 1, "say it once"))
        self.assertIn("2293 characters (limit 1", r[0]["why"])

    def test_stress_I1_agy_and_text_before_the_dot_are_logged_too(self):
        d = project(self)
        blocked, p = self.stop(d, agy_tp(d, LONG), agy=True)
        self.assertTrue(blocked, p.stdout)
        self.assertEqual([(x["chars"], x["session"]) for x in rows(d)], [(2293, self.sid)])
        self.unmark()
        self.sid += "-b"
        blocked, _ = self.stop(d, claude_tp(d, "<task-notification>done</task-notification>", "task-notification",
                                            "All done, see the post.\n·"))
        self.assertTrue(blocked, "text then a dot is not a lone dot")
        self.assertEqual(sorted(x["chars"] for x in rows(d)), [25, 2293])


class I2OncePerTurn(Hook, unittest.TestCase):
    def test_I2_the_retry_of_the_same_turn_adds_no_second_row(self):
        d = project(self)
        tp = claude_tp(d, "[SYSTEM NOTIFICATION] x", "task-notification", LONG)
        self.assertTrue(self.stop(d, tp)[0])
        self.assertFalse(self.stop(d, tp)[0], "blocked once a turn")
        self.assertEqual(len(rows(d)), 1)

    def test_stress_I2_the_mark_lost_still_one_row_and_a_new_turn_is_a_new_row(self):
        d = project(self)
        tp = claude_tp(d, "[SYSTEM NOTIFICATION] x", "task-notification", LONG)
        self.stop(d, tp)
        self.unmark()                                     # /tmp cleaned: the hook blocks again, the kit writes nothing
        self.assertTrue(self.stop(d, tp)[0])
        self.assertEqual(len(rows(d)), 1, rows(d))
        tp2 = claude_tp(d, "[SYSTEM NOTIFICATION] y", "task-notification", LONG, uid="u2")
        self.assertTrue(self.stop(d, tp2)[0])
        self.assertEqual(sorted(x["turn"] for x in rows(d)), ["u1", "u2"])


class I3NoRow(Hook, unittest.TestCase):
    def test_I3_a_dot_and_the_owner_within_600_add_none(self):
        d = project(self)
        for tp, role in ((claude_tp(d, "[SYSTEM NOTIFICATION] x", "task-notification", "·"), "part"),
                         (claude_tp(d, "why is the board slow?", "human", "y" * 580), "orchestrator")):
            self.assertFalse(self.stop(d, tp, role=role)[0])
        self.assertEqual(rows(d), [])

    def test_stress_I3_owner_over_600_empty_closing_and_agy_dot_add_none(self):
        d = project(self)
        self.assertFalse(self.stop(d, claude_tp(d, "why?", "human", "y" * 2293), role="orchestrator")[0])
        self.assertFalse(self.stop(d, claude_tp(d, "[SYSTEM NOTIFICATION] x", "task-notification", "  "))[0])
        self.assertFalse(self.stop(d, agy_tp(d, "·"), agy=True)[0])
        self.assertEqual(rows(d), [])
        self.assertIn("within the limit", json.dumps(kit.redo_say_once("s", "part", "p", 1, root=d)))


class I4SecondHands(unittest.TestCase):
    def setUp(self):
        self.d = project(self)

    def test_I4_the_second_row_hands_one_piece_to_the_step_that_hit_it_last(self):
        handed = []
        with mock.patch.object(kit, "step_new", side_effect=AssertionError("D6: a new step was made")), \
                mock.patch.object(kit, "_get_post", side_effect=lambda p, **k: {"status": "in progress"}), \
                mock.patch.object(kit, "_all_posts", return_value={}), \
                mock.patch.object(kit, "subtask", side_effect=lambda pid, t, s="open", **k: handed.append((pid, t)) or {"post": pid}):
            a = kit.redo_say_once("s1", "part", "step-a", 2293, turn="t1", root=self.d)
            self.assertEqual(a["raised"], [], "one row is not yet a cause")
            b = kit.redo_say_once("s2", "review", "step-b", 900, turn="t1", root=self.d)
            self.assertEqual([(x["post"], x.get("handed")) for x in b["raised"]], [("step-b", True)])
            c = kit.redo_say_once("s3", "part", "step-c", 700, turn="t1", root=self.d)
            self.assertEqual(c["raised"], [], "handed once, never again")
        self.assertEqual(len(handed), 1)
        self.assertIn("say it once", handed[0][1])

    def test_stress_I4_no_step_is_counted_never_handed_and_classify_keeps_the_kind(self):
        with mock.patch.object(kit, "step_new", side_effect=AssertionError("D6")), \
                mock.patch.object(kit, "_all_posts", return_value={}), \
                mock.patch.object(kit, "_get_post", return_value=None):
            kit.redo_say_once("o1", "orchestrator", "", 1500, turn="a", root=self.d)
            out = kit.redo_say_once("o2", "clerk", "", 1500, turn="a", root=self.d)
        self.assertEqual([x["step"] for x in rows(self.d)], ["board", "board"])
        self.assertIn("D6", out["raised"][0]["error"])
        for r in rows(self.d):
            self.assertEqual(kit.redo_classify(r)["kind"], "say it once", "a closing row keeps its kind")
        causes = kit.redo_causes(root=self.d)
        self.assertEqual([(c["cause"], c["count"]) for c in causes], [("its own: say it once", 2)])


class I5Ledger(unittest.TestCase):
    """EM2: the real ledger's theme "say it once" has its check (F60, the hook): a block adds no ledger line."""

    def test_I5_a_block_on_the_checked_theme_adds_no_ledger_line(self):
        d = project(self)
        shutil.copy(os.path.join(ROOT, ".board", "memory", "ledger.md"), os.path.join(d, ".board", "memory", "ledger.md"))
        m = os.path.join(d, ".board", "memory")
        before = len(led.load_entries(m))
        with mock.patch.object(kit, "_all_posts", return_value={}), mock.patch.object(kit, "_get_post", return_value=None), \
                mock.patch.object(kit, "_load_ledger_mod", return_value=led):
            r = kit.redo_say_once("s1", "part", "p-a", 2293, turn="t", root=d)
        self.assertTrue((r.get("ledger") or {}).get("checked"), r.get("ledger"))
        self.assertEqual(len(led.load_entries(m)), before)

    def test_stress_I5_unchecked_theme_still_gets_its_fix_line(self):
        d = project(self)
        m = os.path.join(d, ".board", "memory")
        with mock.patch.object(kit, "_all_posts", return_value={}), mock.patch.object(kit, "_get_post", return_value=None), \
                mock.patch.object(kit, "_load_ledger_mod", return_value=led):
            r = kit.redo_say_once("s1", "part", "p-a", 2293, turn="t", root=d)
        self.assertEqual([(e["kind"], e["theme"]) for e in led.load_entries(m)], [("fix", "say it once")], r)


class I6NeverFails(Hook, unittest.TestCase):
    def test_I6_no_kit_script_the_block_still_happens(self):
        d = project(self, script=False)
        self.assertTrue(self.stop(d, claude_tp(d, "[SYSTEM NOTIFICATION] x", "task-notification", LONG))[0])
        self.assertEqual(rows(d), [])

    def test_stress_I6_a_crashing_kit_script_never_breaks_the_block(self):
        d = project(self, script="import sys\nraise SystemExit('boom')\n")
        blocked, p = self.stop(d, claude_tp(d, "[SYSTEM NOTIFICATION] x", "task-notification", LONG))
        self.assertTrue(blocked)
        self.assertIn("SAY IT ONCE", p.stderr)
        d2 = project(self)
        self.unmark()
        self.assertTrue(self.stop(d2, claude_tp(d2, "[SYSTEM NOTIFICATION] x", "task-notification", LONG),
                                  extra_env={"KIT_NO_REDO": "1"})[0])
        self.assertEqual(rows(d2), [], "a switch that says no row is obeyed")
        d3 = project(self)                                 # the board down (a dead port): the row is still written
        self.unmark()
        blocked, p = self.stop(d3, claude_tp(d3, "[SYSTEM NOTIFICATION] x", "task-notification", LONG))
        self.assertTrue(blocked)
        self.assertEqual([x["chars"] for x in rows(d3)], [2293], "the board down never loses the row")


def m12_end(d):
    """The real M12 end (tests/fixtures/cl60/before.jsonl) as the Stop hook first saw it: up to its long closing, before
    the hook's feedback and the "\u00b7" retry the fixture also holds."""
    p = os.path.join(d, "m12-end.jsonl")
    with open(os.path.join(FIX, "before.jsonl"), encoding="utf-8") as src, open(p, "w", encoding="utf-8") as out:
        for line in src:
            if "Stop hook feedback" in line:
                break
            out.write(line)
    return p


class I7Goal(Hook, unittest.TestCase):
    """I7 [goal]: the real M12 end (tests/fixtures/cl60) through the real hook: its 2,872-character first closing is 1 row,
    the same end closing with a dot is 0, and its retry (the fixture's own next lines) adds none."""

    def test_I7_the_real_m12_end_logs_one_row_and_its_dot_end_none(self):
        d = project(self)
        self.assertTrue(self.stop(d, m12_end(d), post="m12-x")[0])
        self.assertFalse(self.stop(d, os.path.join(FIX, "before.jsonl"), post="m12-x")[0], "its retry closed with a dot")
        self.unmark()
        self.assertFalse(self.stop(d, os.path.join(FIX, "after.jsonl"), post="m12-x")[0])
        r = rows(d)
        self.assertEqual(len(r), 1, r)
        self.assertGreater(r[0]["chars"], 2000)
        self.assertEqual(r[0]["step"], "m12-x")

    def test_I7_goal_on_this_repos_real_memory_one_row_one_cause_no_ledger_line(self):
        """This repo's own memory (its ledger, where F60 was logged by hand, and its redo log), read here: the real M12
        closing's block adds 1 row and 1 count to the cause, 0 ledger lines, and hands nothing on a first row."""
        sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
        import kit_say_it_once as say
        d = project(self)
        m = os.path.join(d, ".board", "memory")
        real = os.path.join(ROOT, ".board", "memory")
        shutil.copy(os.path.join(real, "ledger.md"), os.path.join(m, "ledger.md"))
        if os.path.isdir(os.path.join(real, "redo")):
            shutil.copytree(os.path.join(real, "redo"), os.path.join(m, "redo"))
        f60 = [e for e in led.load_entries(m) if "2,293-character" in e["summary"]]
        self.assertEqual([e["theme"] for e in f60], ["say it once"], "F60, logged by hand, is the theme's one line")
        before_rows, before_lines = len(rows(d)), len(led.load_entries(m))
        chars = len(say.closing_text(m12_end(d)).strip())
        self.assertGreater(chars, 2000)
        with mock.patch.object(kit, "_all_posts", return_value={}), mock.patch.object(kit, "_get_post", return_value=None), \
                mock.patch.object(kit, "_load_ledger_mod", return_value=led), \
                mock.patch.object(kit, "subtask", side_effect=AssertionError("one row is not a cause yet")):
            r = kit.redo_say_once("m12-session", "part", "m12-x", chars, turn="u7", root=d)
        self.assertEqual(len(rows(d)), before_rows + 1)
        self.assertEqual(len(led.load_entries(m)), before_lines, "EM2: no second line on a checked theme")
        self.assertTrue(r["ledger"]["checked"])
        cause = [c for c in kit.redo_causes(root=d) if c["cause"] == "its own: say it once"]
        self.assertEqual([c["count"] for c in cause], [1])

    def test_stress_I7_the_same_end_replayed_twice_is_still_one_row(self):
        d = project(self)
        for _ in range(3):
            self.unmark()
            self.stop(d, m12_end(d), post="m12-x")
        self.assertEqual(len(rows(d)), 1)


if __name__ == "__main__":
    unittest.main()
