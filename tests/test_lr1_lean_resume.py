"""LR1: resume is a bird's-eye view, the rest is looked up just in time, trains close by themselves (scripts/kit.py:
train_close_reason, trains_autoclose, autoclose_lines, jit_lines, _train_lines). Each test is named for an intent case."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = "2026-12-04T07:00:00Z"


def load():
    spec = importlib.util.spec_from_file_location("kit_lr1", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load()


def steps(train, n, status="complete", day="2026-12-03", open_last=0, prefix=None):
    """n steps of a train, the last `open_last` of them planned."""
    p = prefix or train[:2].upper()
    out = {}
    for i in range(1, n + 1):
        st = "planned" if i > n - open_last else status
        out["%s%d-%s" % (p.lower(), i, train)] = {"title": "step %d of %s" % (i, train), "part": "%s%d" % (p, i),
                                                   "train": train, "status": st, "column": "info",
                                                   "created_at": "%sT%02d:00:00Z" % (day, i % 24),
                                                   "verdict": "found %s %d" % (train, i), "body": "the body of %d" % i}
    return out


class Writer:
    def __init__(self, ok=True):
        self.ok, self.calls = ok, []

    def __call__(self, doc_id, rec):
        self.calls.append((doc_id, dict(rec)))
        return self.ok


class TrainsCloseByThemselves(unittest.TestCase):
    def test_I1_a_train_whose_steps_are_all_done_closes_by_itself(self):
        posts = steps("agy", 2)
        posts["_train-agy"] = {"kind": "train", "train": "agy", "goal": "agy runs the kit", "status": "open"}
        w = Writer()
        got = kit.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual([(t, ok) for t, _, ok in got], [("agy", True)])
        self.assertEqual(w.calls[0][0], "_train-agy")
        rec = w.calls[0][1]
        self.assertEqual(rec["status"], "closed")
        self.assertEqual(rec["goal"], "agy runs the kit")              # the goal is kept, only the status changes
        self.assertIn("goal met: its 2 steps done", rec["why_closed"])
        self.assertEqual(posts["_train-agy"]["status"], "closed")     # this resume already sees it closed
        text = "\n".join(kit.autoclose_lines(got))
        self.assertIn("## Trains closed by themselves", text)
        self.assertIn("train `agy`: goal met", text)

    def test_stress_I1_a_held_or_planned_step_or_a_due_review_keeps_the_train_open(self):
        posts = steps("hold", 3)
        posts["ho3-hold"]["status"] = "held: waits for the owner"
        posts.update(steps("plan", 3, open_last=1))
        posts.update(steps("odd", 2, status="Complete, landed"))          # a status the kit reads as done, any case
        posts.update(steps("rev", 2))
        w = Writer()
        with mock.patch.object(kit, "review_due", side_effect=lambda q: q.get("part") == "RE2"):
            got = kit.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual(sorted(t for t, _, _ in got), ["odd"])
        self.assertEqual([d for d, _ in w.calls], ["_train-odd"])

    def test_I2_a_train_past_its_size_or_age_closes_to_new_steps_and_keeps_its_open_steps(self):
        posts = steps("memory", 13, open_last=1, day="2026-12-03")
        posts.update(steps("old", 3, open_last=1, day="2026-11-24"))
        w = Writer()
        got = dict((t, why) for t, why, _ in kit.trains_autoclose(posts, now=NOW, write=w))
        self.assertIn("several goals: 13 steps (at most 12)", got["memory"])
        self.assertIn("its 1 open step stays", got["memory"])
        self.assertIn("several goals: open 10.", got["old"])
        refused = kit.train_check(posts, "memory")
        self.assertIn("train memory is closed", refused)
        self.assertIn("kit.py trains new", refused)
        lines, n = kit._train_lines(posts, alive=set())
        text = "\n".join(lines)
        self.assertIn("ME13 `me13-memory`", text)                         # the open step is still listed
        self.assertEqual(n, 2)

    def test_stress_I2_exactly_at_the_limits_stays_open(self):
        posts = steps("edge", 12, open_last=2, day="2026-12-01")        # 12 steps, 4.0 days or less: one goal still
        posts["ed1-edge"]["created_at"] = "2026-11-30T07:00:00Z"
        self.assertEqual(kit.train_close_reason(posts, "edge", now=NOW), "")
        posts["ed1-edge"]["created_at"] = "2026-11-30T06:59:00Z"        # a minute past 4 days
        self.assertIn("open 4.0 days", kit.train_close_reason(posts, "edge", now=NOW))
        posts2 = steps("big", 13, open_last=1)
        posts2["_train-big"] = {"train": "big", "status": "closed", "why_closed": "by hand"}
        self.assertEqual(kit.train_close_reason(posts2, "big", now=NOW), "")   # closed already: nothing to do

    def test_I5_a_closed_train_is_written_once_and_a_train_without_a_record_gets_one(self):
        posts = steps("release", 5)
        w = Writer()
        kit.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual(len(w.calls), 1)
        rec = w.calls[0][1]
        self.assertEqual((rec["kind"], rec["train"], rec["status"], rec["closed_by"]), ("train", "release", "closed", "resume"))
        self.assertEqual(kit.trains_autoclose(posts, now=NOW, write=w), [])
        self.assertEqual(len(w.calls), 1)

    def test_stress_I5_a_refused_write_says_so_and_is_tried_again(self):
        posts = steps("cn", 1)
        bad = Writer(ok=False)
        got = kit.trains_autoclose(posts, now=NOW, write=bad)
        self.assertEqual(got[0][2], False)
        self.assertNotIn("_train-cn", posts)                                # not marked closed when the board refused
        text = "\n".join(kit.autoclose_lines(got))
        self.assertIn("NOT written", text)
        self.assertIn("kit.py trains close cn", text)
        good = Writer()
        self.assertEqual([t for t, _, ok in kit.trains_autoclose(posts, now=NOW, write=good) if ok], ["cn"])

    def test_I6_outside_a_young_small_train_with_a_forgotten_open_step_stays_open(self):
        posts = steps("small", 2, open_last=1)
        self.assertEqual(kit.train_close_reason(posts, "small", now=NOW), "")
        self.assertEqual(kit.trains_autoclose(posts, now=NOW, write=Writer()), [])
        self.assertIn("SM2 `sm2-small`", "\n".join(kit._train_lines(posts, alive=set())[0]))


class BirdsEye(unittest.TestCase):
    def test_I3_each_train_is_its_goal_count_open_steps_and_one_history_line(self):
        posts = steps("b", 14)
        posts["b15-b"] = {"title": "a new one", "part": "B15", "train": "b", "status": "in progress", "column": "info",
                          "created_at": "2026-12-04T01:00:00Z"}
        posts["_train-b"] = {"kind": "train", "train": "b", "goal": "the b goal in one sentence", "status": "open"}
        lines, n = kit._train_lines(posts, alive=set())
        text = "\n".join(lines)
        self.assertIn("## Train b (14/15 done)", text)
        self.assertIn("goal: the b goal in one sentence", text)
        self.assertIn("- history (14 done): `python3 -I .kit/kit.py train b --zoom B15`", text)
        self.assertNotIn("found b", text)                                   # no finished step's verdict
        self.assertNotIn("Found so far", text)
        self.assertLess(len(text), 900)

    def test_stress_I3_an_attached_board_a_closed_train_and_a_train_with_nothing_done(self):
        posts = steps("fresh", 2, open_last=2)
        posts.update(steps("shut", 14, open_last=1))
        posts["_train-shut"] = {"train": "shut", "goal": "shut goal", "status": "closed"}
        text = "\n".join(kit._train_lines(posts, alive=set())[0])
        self.assertNotIn("history (0", text)                                # nothing done: no history line
        self.assertIn("goal: shut goal · closed to new steps", text)
        self.assertIn("history (13 done): `python3 -I .kit/kit.py train shut --zoom SH14`", text)
        board = {"id": "other", "clone": None, "branches": {}}
        with mock.patch.object(kit, "_attached_step_detail", return_value=[]):
            att = "\n".join(kit._train_lines(posts, None, h="###", board=board)[0])
        self.assertNotIn("Found so far", att)
        self.assertNotIn("found shut", att)

    def test_I4_resume_says_to_look_up_just_in_time_before_answering_or_acting(self):
        posts = steps("lean", 3, open_last=1)
        with mock.patch.object(kit, "_load_board_docs", return_value=(posts, {})), \
                mock.patch.object(kit, "resume", return_value="# Resume\n"), \
                mock.patch.object(kit, "_attached_boards", return_value=([], [])), \
                mock.patch.object(kit, "_board_write", side_effect=AssertionError("a test never writes the board")):
            out = kit.resume_role(tempfile.mkdtemp(), "orchestrator", db_path=os.path.join(tempfile.mkdtemp(), "x.db"))
        self.assertIn("## Look it up just in time", out)
        self.assertIn("kit.py search <his words>", out)
        self.assertIn("kit.py train <train> --zoom <part>", out)
        self.assertIn("--grep <PART>", out)
        self.assertLess(out.index("## Look it up just in time"), out.index("## Your start") if "## Your start" in out else len(out))

    def test_stress_I4_a_subordinate_orchestrator_closes_nothing(self):
        posts = steps("done", 2)
        sub = {"active": True, "platform": "cli", "device": "mac", "age_min": 3}
        real_rule = kit._rule
        with mock.patch.object(kit, "_load_board_docs", return_value=(posts, {})), \
                mock.patch.object(kit, "resume", return_value="# Resume\n"), \
                mock.patch.object(kit, "_attached_boards", return_value=([], [])), \
                mock.patch.object(kit, "_rule", side_effect=lambda name, *a, **k: "subordinate" if name == "leader_role"
                                  else real_rule(name, *a, **k)), \
                mock.patch.object(kit, "read_leader", return_value=sub), \
                mock.patch.object(kit, "trains_autoclose", side_effect=AssertionError("a subordinate writes no train")):
            out = kit.resume_role(tempfile.mkdtemp(), "orchestrator", db_path=os.path.join(tempfile.mkdtemp(), "x.db"))
        self.assertNotIn("Trains closed by themselves", out)
        self.assertIn("## Look it up just in time", out)


class OnTheLiveBoard(unittest.TestCase):
    """I7: the live board of this repo, its git copy (origin/board-mirror): the trains the 2026-12-04 resume flagged."""

    def test_I7_goal_on_the_live_board_the_flagged_trains_close_and_the_history_leaves(self):
        d = tempfile.mkdtemp()
        r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
        if r.returncode != 0:
            r = subprocess.run(["git", "-C", ROOT, "archive", "FETCH_HEAD"], capture_output=True)
        self.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror): %s" % r.stderr[:200])
        subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
        posts, _ = kit._load_board_docs(d)
        self.assertGreater(len(posts), 50)
        closing = {t: why for t, why, _ in kit.trains_autoclose(dict(posts), now=NOW, write=Writer())}
        flagged = {"board-data", "memory", "runners", "takeover", "reviews", "map", "green-main"}
        still = {t for t in flagged if not (kit.train_record(posts, t) or {}).get("status") == "closed"}
        self.assertTrue(still <= set(closing), "flagged and not closing: %s" % sorted(still - set(closing)))
        for t in still:
            self.assertTrue(closing[t].startswith("several goals"), (t, closing[t]))
        text = "\n".join(kit._train_lines(posts, alive=set())[0])
        self.assertNotIn("Found so far", text)
        self.assertIn("- history (", text)

    def test_stress_I7_live_board_twice_writes_nothing_more_and_no_finished_step_text_stays(self):
        d = tempfile.mkdtemp()
        r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
        self.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror)")
        subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
        posts, _ = kit._load_board_docs(d)
        live = dict(posts)
        w = Writer()
        first = kit.trains_autoclose(live, now=NOW, write=w)
        self.assertEqual(len(w.calls), len(first))
        self.assertEqual(kit.trains_autoclose(live, now=NOW, write=w), [])          # a second resume writes nothing
        self.assertEqual(len(w.calls), len(first))
        text = "\n".join(kit._train_lines(posts, alive=set())[0])
        old = [ln for t in {kit._norm_train(q.get("train")) for k, q in posts.items() if isinstance(q, dict)
                            and not k.startswith("_") and q.get("train")} for ln in kit.found_so_far(posts, t)]
        self.assertGreater(sum(map(len, old)), 5000)                               # what the old resume printed
        self.assertFalse([ln for ln in old if ln.startswith("- [x]") and ln in text])


if __name__ == "__main__":
    unittest.main()
