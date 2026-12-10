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
        got = kit._steps.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual([(t, ok) for t, _, ok in got], [("agy", True)])
        self.assertEqual(w.calls[0][0], "_train-agy")
        rec = w.calls[0][1]
        self.assertEqual(rec["status"], "closed")
        self.assertEqual(rec["goal"], "agy runs the kit")              # the goal is kept, only the status changes
        self.assertIn("goal met: its 2 steps done", rec["why_closed"])
        self.assertEqual(posts["_train-agy"]["status"], "closed")     # this resume already sees it closed
        text = "\n".join(kit._steps.autoclose_lines(got))
        self.assertIn("## Trains closed (or opened again) by themselves", text)
        self.assertIn("train `agy`: goal met", text)

    def test_stress_I1_a_held_or_planned_step_or_a_due_review_keeps_the_train_open(self):
        posts = steps("hold", 3)
        posts["ho3-hold"]["status"] = "held: waits for the owner"
        posts.update(steps("plan", 3, open_last=1))
        posts.update(steps("odd", 2, status="Complete, landed"))          # a status the kit reads as done, any case
        posts.update(steps("rev", 2))
        w = Writer()
        with mock.patch.object(kit._steps, "review_due", side_effect=lambda q: q.get("part") == "RE2"):
            got = kit._steps.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual(sorted(t for t, _, _ in got), ["odd"])
        self.assertEqual([d for d, _ in w.calls], ["_train-odd"])

    def test_I11_a_train_whose_step_is_under_review_without_a_verdict_stays_open(self):
        # CR-lr1: LR1 itself, complete, its review started at 08:12 with no verdict: its train must not close
        posts = {"lr1-x": {"part": "LR1", "train": "lean-resume", "status": "complete", "column": "info",
                           "created_at": "2026-12-04T06:00:00Z", "review_started": "2026-12-04T08:12:46Z"}}
        w = Writer()
        self.assertEqual(kit._steps.train_close_reason(posts, "lean-resume", now=NOW), "")
        self.assertEqual(kit._steps.trains_autoclose(posts, now=NOW, write=w), [])
        self.assertEqual(w.calls, [])
        posts["lr1-x"]["review"] = "continue"                                # judged: now its goal is met
        self.assertIn("goal met", kit._steps.train_close_reason(posts, "lean-resume", now=NOW))

    def test_stress_I11_a_redirect_a_review_id_alone_or_an_old_cr_marker_keeps_it_open(self):
        base = {"part": "Z1", "train": "z", "status": "complete", "created_at": "2026-12-04T06:00:00Z"}
        for extra in ({"review": "redirect", "review_id": "CR-z"}, {"review_id": "CR-z"}, {"review": "CR-z1"},
                      {"review": "Redirect", "review_started": "x"}):
            posts = {"z1": dict(base, **extra)}
            self.assertEqual(kit._steps.train_close_reason(posts, "z", now=NOW), "", extra)
        for extra in ({"review": "continue", "review_id": "CR-z", "review_started": "x"}, {"review": "stop", "review_id": "CR-z"}, {}):
            posts = {"z1": dict(base, **extra)}
            self.assertIn("goal met", kit._steps.train_close_reason(posts, "z", now=NOW), extra)

    def test_I11_a_train_closed_by_itself_opens_again_when_its_review_redirects(self):
        posts = {"lr1-x": {"part": "LR1", "train": "lean-resume", "status": "complete", "created_at": "2026-12-04T06:00:00Z",
                           "review": "redirect", "review_id": "CR-lr1", "review_started": "2026-12-04T08:12:46Z"},
                 "_train-lean-resume": {"train": "lean-resume", "goal": "g", "status": "closed", "closed_by": "resume",
                                        "why_closed": "by itself: goal met: its 1 step done", "closed_at": "2026-12-04T08:13:00Z"}}
        w = Writer()
        got = kit._steps.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual([(t, ok) for t, _, ok in got], [("lean-resume", True)])
        rec = w.calls[0][1]
        self.assertEqual(rec["status"], "open")
        self.assertNotIn("closed_by", rec)
        self.assertIn("LR1", rec["why_reopened"])
        self.assertEqual(kit._steps.train_check(posts, "lean-resume"), "")       # a step can go on it again
        self.assertIn("reopened", "\n".join(kit._steps.autoclose_lines(got)))

    def test_stress_I11_a_train_closed_by_hand_stays_closed_and_a_reopened_one_is_not_rewritten(self):
        posts = {"c1": {"part": "C1", "train": "cli", "status": "planned", "created_at": "2026-11-20T00:00:00Z"},
                 "_train-cli": {"train": "cli", "status": "closed", "why_closed": "its goal was met"}}
        w = Writer()
        self.assertEqual(kit._steps.trains_autoclose(posts, now=NOW, write=w), [])
        self.assertEqual(w.calls, [])
        posts2 = {"a1": {"part": "A1", "train": "a", "status": "planned", "created_at": "2026-12-04T00:00:00Z"},
                  "_train-a": {"train": "a", "status": "closed", "closed_by": "resume"}}
        kit._steps.trains_autoclose(posts2, now=NOW, write=w)
        self.assertEqual(len(w.calls), 1)
        self.assertEqual(kit._steps.trains_autoclose(posts2, now=NOW, write=w), [])  # open now: nothing more to write
        self.assertEqual(len(w.calls), 1)

    def test_I2_a_train_past_its_size_or_age_with_open_steps_does_not_close_and_is_named(self):
        posts = steps("memory", 13, open_last=1, day="2026-12-03")
        posts.update(steps("old", 3, open_last=1, day="2026-11-24"))
        w = Writer()
        self.assertEqual(kit._steps.trains_autoclose(posts, now=NOW, write=w), [])
        self.assertEqual(w.calls, [])
        named = "\n".join(kit._steps.train_lines(posts, now=NOW))
        self.assertNotIn("train `memory`", named)                       # 13 steps, 1 day: a count names nothing (limit audit)
        self.assertIn("train `old`: open 10.", named)
        self.assertIn("kit.py trains close", named)
        self.assertEqual(kit._steps.train_check(posts, "memory"), "")     # its goal is open: a step goes on it
        self.assertIn("ME13 `me13-memory`", "\n".join(kit._board_facts._train_lines(posts, alive=set())[0]))

    def test_stress_I2_a_big_old_train_with_every_step_done_closes_and_one_open_step_keeps_it(self):
        posts = steps("big", 30, day="2026-11-01")
        self.assertEqual(kit._steps.train_close_reason(posts, "big", now=NOW), "goal met: its 30 steps done")
        self.assertEqual(kit._steps.train_size_reason(posts, "big", now=NOW), "")         # nothing open: nothing to name
        posts["bi30-big"]["status"] = "in progress"
        self.assertEqual(kit._steps.train_close_reason(posts, "big", now=NOW), "")
        self.assertIn("open 33.3 days", kit._steps.train_size_reason(posts, "big", now=NOW))   # its age, never its count
        posts2 = steps("shut", 13, open_last=1)
        posts2["_train-shut"] = {"train": "shut", "status": "closed", "why_closed": "by hand"}
        self.assertEqual(kit._steps.train_close_reason(posts2, "shut", now=NOW), "")
        self.assertEqual(kit._steps.train_size_reason(posts2, "shut", now=NOW), "")       # closed by hand: named no more

    def test_I5_a_closed_train_is_written_once_and_a_train_without_a_record_gets_one(self):
        posts = steps("release", 5)
        w = Writer()
        kit._steps.trains_autoclose(posts, now=NOW, write=w)
        self.assertEqual(len(w.calls), 1)
        rec = w.calls[0][1]
        self.assertEqual((rec["kind"], rec["train"], rec["status"], rec["closed_by"]), ("train", "release", "closed", "resume"))
        self.assertEqual(kit._steps.trains_autoclose(posts, now=NOW, write=w), [])
        self.assertEqual(len(w.calls), 1)

    def test_stress_I5_a_refused_write_says_so_and_is_tried_again(self):
        posts = steps("cn", 1)
        bad = Writer(ok=False)
        got = kit._steps.trains_autoclose(posts, now=NOW, write=bad)
        self.assertEqual(got[0][2], False)
        self.assertNotIn("_train-cn", posts)                                # not marked closed when the board refused
        text = "\n".join(kit._steps.autoclose_lines(got))
        self.assertIn("NOT written", text)
        self.assertIn("kit.py trains close cn", text)
        good = Writer()
        self.assertEqual([t for t, _, ok in kit._steps.trains_autoclose(posts, now=NOW, write=good) if ok], ["cn"])

    def test_I6_outside_a_young_small_train_with_a_forgotten_open_step_stays_open(self):
        posts = steps("small", 2, open_last=1)
        self.assertEqual(kit._steps.train_close_reason(posts, "small", now=NOW), "")
        self.assertEqual(kit._steps.trains_autoclose(posts, now=NOW, write=Writer()), [])
        self.assertIn("SM2 `sm2-small`", "\n".join(kit._board_facts._train_lines(posts, alive=set())[0]))


class BirdsEye(unittest.TestCase):
    def test_I3_each_train_is_its_goal_count_open_steps_and_one_history_line(self):
        posts = steps("b", 14)
        posts["b15-b"] = {"title": "a new one", "part": "B15", "train": "b", "status": "in progress", "column": "info",
                          "created_at": "2026-12-04T01:00:00Z"}
        posts["_train-b"] = {"kind": "train", "train": "b", "goal": "the b goal in one sentence", "status": "open"}
        lines, n = kit._board_facts._train_lines(posts, alive=set())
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
        text = "\n".join(kit._board_facts._train_lines(posts, alive=set())[0])
        self.assertNotIn("history (0", text)                                # nothing done: no history line
        self.assertIn("goal: shut goal · closed to new steps", text)
        self.assertIn("history (13 done): `python3 -I .kit/kit.py train shut --zoom SH14`", text)
        board = {"id": "other", "clone": None, "branches": {}}
        with mock.patch.object(kit._index, "_attached_step_detail", return_value=[]):
            att = "\n".join(kit._board_facts._train_lines(posts, None, h="###", board=board)[0])
        self.assertNotIn("Found so far", att)
        self.assertNotIn("found shut", att)

    def test_I4_resume_says_to_look_up_just_in_time_before_answering_or_acting(self):
        posts = steps("lean", 3, open_last=1)
        with mock.patch.object(kit._compact, "_load_board_docs", return_value=(posts, {})), \
                mock.patch.object(kit._index, "resume", return_value="# Resume\n"), \
                mock.patch.object(kit._index, "_attached_boards", return_value=([], [])), \
                mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("a test never writes the board")):
            out = kit._resume_cmd.resume_role(tempfile.mkdtemp(), "orchestrator", db_path=os.path.join(tempfile.mkdtemp(), "x.db"))
        self.assertIn("## Look it up just in time", out)
        self.assertIn("kit.py find <his words>", out)                  # P4.1b: one search everywhere
        self.assertIn("kit.py train <train> --zoom <part>", out)
        self.assertIn("--grep <PART>", out)
        self.assertLess(out.index("## Look it up just in time"), out.index("## Your start") if "## Your start" in out else len(out))

    def test_stress_I4_a_subordinate_orchestrator_closes_nothing(self):
        posts = steps("done", 2)
        sub = {"active": True, "platform": "cli", "device": "mac", "age_min": 3}
        real_caps = kit._board_git._platform_mod.caps
        with mock.patch.object(kit._compact, "_load_board_docs", return_value=(posts, {})), \
                mock.patch.object(kit._index, "resume", return_value="# Resume\n"), \
                mock.patch.object(kit._index, "_attached_boards", return_value=([], [])), \
                mock.patch.object(kit._board_git._platform_mod, "caps", side_effect=lambda *a, **k: dict(real_caps(*a, **k),
                                                                                         leader="subordinate")), \
                mock.patch.object(kit._board_git, "read_leader", return_value=sub), \
                mock.patch.object(kit._steps, "trains_autoclose", side_effect=AssertionError("a subordinate writes no train")):
            out = kit._resume_cmd.resume_role(tempfile.mkdtemp(), "orchestrator", db_path=os.path.join(tempfile.mkdtemp(), "x.db"))
        self.assertNotIn("Trains closed (or opened again)", out)
        self.assertIn("## Look it up just in time", out)


def live_copy(test):
    d = tempfile.mkdtemp()
    r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
    test.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror)")
    subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
    return d


class OnTheLiveBoard(unittest.TestCase):
    """I7: the live board of this repo, its git copy (origin/board-mirror): the trains the 2026-12-04 resume flagged."""

    def test_I7_goal_on_the_live_board_the_flagged_trains_close_and_the_history_leaves(self):
        d = tempfile.mkdtemp()
        r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
        if r.returncode != 0:
            r = subprocess.run(["git", "-C", ROOT, "archive", "FETCH_HEAD"], capture_output=True)
        self.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror): %s" % r.stderr[:200])
        subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
        posts, _ = kit._compact._load_board_docs(d)
        self.assertGreater(len(posts), 50)
        closing = {t: why for t, why, _ in kit._steps.trains_autoclose(dict(posts), now=NOW, write=Writer())}
        for tr, why in closing.items():          # only a train with every step done and judged closes; one it closed
            steps_ = [q for _, q in kit._steps.train_steps(posts, tr)]   # by itself opens again when a step is not
            unfinished = [q for q in steps_ if (not kit._state.is_closed(q)) or kit._steps.review_unjudged(q)]
            if why.startswith("reopened"):
                self.assertTrue(unfinished, tr)
            else:
                self.assertTrue(why.startswith("goal met"), (tr, why))
                self.assertFalse(unfinished, tr)
        for tr in ("board-data", "memory", "runners", "takeover", "reviews", "map", "green-main"):
            if [q for _, q in kit._steps.train_steps(posts, tr) if (not kit._state.is_closed(q))]:
                self.assertNotIn(tr, closing)                                # open steps: never closed by itself
        text = "\n".join(kit._board_facts._train_lines(posts, alive=set())[0])
        self.assertNotIn("Found so far", text)
        self.assertIn("- history (", text)

    def test_I3_size_bar_the_train_part_of_resume_on_the_live_board_is_under_20_kb(self):
        d = live_copy(self)
        posts, _ = kit._compact._load_board_docs(d)
        old = sum(len(ln) + 1 for tr in {kit._steps._norm_train(q.get("train")) for k, q in posts.items() if isinstance(q, dict)
                                         and not k.startswith("_") and q.get("train")} for ln in kit._steps.found_so_far(posts, tr))
        with mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("a test never writes the board")):
            out = kit._index.resume(d, alive=set())
        self.assertGreater(old, 10000)                                     # what the finished steps' lists took
        self.assertLess(len(out), kit._resume_delta.RESUME_MAX_BYTES, "resume's trains and queue on the live board: %d bytes" % len(out))

    def test_stress_I7_live_board_twice_writes_nothing_more_and_no_finished_step_text_stays(self):
        d = tempfile.mkdtemp()
        r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
        self.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror)")
        subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
        posts, _ = kit._compact._load_board_docs(d)
        live = dict(posts)
        w = Writer()
        first = kit._steps.trains_autoclose(live, now=NOW, write=w)
        self.assertEqual(len(w.calls), len(first))
        self.assertEqual(kit._steps.trains_autoclose(live, now=NOW, write=w), [])          # a second resume writes nothing
        self.assertEqual(len(w.calls), len(first))
        text = "\n".join(kit._board_facts._train_lines(posts, alive=set())[0])
        old = [ln for t in {kit._steps._norm_train(q.get("train")) for k, q in posts.items() if isinstance(q, dict)
                            and not k.startswith("_") and q.get("train")} for ln in kit._steps.found_so_far(posts, t)]
        self.assertGreater(sum(map(len, old)), 5000)                               # what the old resume printed
        self.assertFalse([ln for ln in old if ln.startswith("- [x]") and ln in text])


class PartAndRelaunchAndPage(unittest.TestCase):
    def test_I8_a_part_sees_its_train_from_above_not_the_finished_steps_text(self):
        posts = steps("b", 14)
        posts["b15-b"] = {"title": "new", "part": "B15", "train": "b", "status": "in progress", "created_at": "2026-12-04T05:00:00Z"}
        posts["_train-b"] = {"train": "b", "goal": "the b goal", "status": "open"}
        text = "\n".join(kit._steps.part_train_lines(posts, "b15-b", posts["b15-b"]))
        self.assertIn("## Your train b (14 of 15 done)", text)
        self.assertIn("- goal: the b goal", text)
        self.assertIn("`python3 -I .kit/kit.py train b --zoom B15`", text)
        self.assertIn("--sections <PART>", text)
        self.assertNotIn("found b", text)
        self.assertLess(len(text), 600)

    def test_stress_I8_no_train_a_lone_step_and_twenty_done_steps(self):
        self.assertEqual(kit._steps.part_train_lines({}, "x", {"part": "X1"}), [])
        lone = {"l1-x": {"part": "L1", "train": "lone", "status": "planned"}}
        text = "\n".join(kit._steps.part_train_lines(lone, "l1-x", lone["l1-x"]))
        self.assertIn("(0 of 1 done)", text)
        self.assertNotIn("what they found", text)
        many = steps("m", 40)
        many["m41-m"] = {"part": "M41", "train": "m", "status": "planned"}
        text = "\n".join(kit._steps.part_train_lines(many, "m41-m", many["m41-m"]))
        self.assertLess(len(text), 700)                                      # 40 done steps: still a few lines
        self.assertIn("M40", text)
        self.assertNotIn("M28,", text)                                       # only the last twelve are named

    def test_I9_continuing_a_step_whose_post_or_git_says_landed_is_refused(self):
        self.assertIn("its post says complete", kit._launch.nothing_to_continue({"status": "complete"}, "no-such-branch-lr1"))
        sha = subprocess.run(["git", "-C", ROOT, "rev-parse", "origin/main~3"], capture_output=True, text=True).stdout.strip()
        got = kit._launch.nothing_to_continue({"status": "in progress", "landed": sha}, "no-such-branch-lr1")
        self.assertIn("landed", got)
        self.assertIn(sha[:8], got)

    def test_stress_I9_a_landed_field_git_does_not_confirm_is_not_trusted(self):
        self.assertEqual(kit._launch.nothing_to_continue({"status": "in progress", "landed": "0123456789abcdef0123"}, "no-such-branch-lr1"), "")
        self.assertEqual(kit._launch.nothing_to_continue({"status": "in progress", "landed": "not a sha"}, "no-such-branch-lr1"), "")
        self.assertEqual(kit._launch.nothing_to_continue({"status": "stalled: its session ended"}, "no-such-branch-lr1"), "")
        # a post that says done in its own words, with a landed field git cannot confirm: refused on the post's word
        got = kit._launch.nothing_to_continue({"status": "Merged, see main", "landed": "0123456789abcdef0123"}, "no-such-branch-lr1")
        self.assertIn("its post says Merged", got)

    def test_I10_on_an_artifact_board_the_closed_trains_print_their_writes(self):
        call = '- `ArtifactData` {"action": "update", "doc_id": "_train-%s"}'
        fake = lambda pid: ("# Your post\n\n" + call % pid[7:] + "\n\nThen: nothing", [{}])
        with mock.patch.object(kit._board_git, "artifact_url", return_value="https://claude.ai/artifact/X"):
            text = "\n".join(kit._steps.autoclose_artifact_lines([("agy", "goal met", True), ("cn", "goal met", False)], post=fake))
        self.assertIn("## Send the closed trains to the board page", text)
        self.assertIn('"doc_id": "_train-agy"', text)
        self.assertNotIn("_train-cn", text)                                  # not written locally: nothing to send

    def test_stress_I10_no_artifact_a_get_first_and_a_refusal(self):
        with mock.patch.object(kit._board_git, "artifact_url", return_value=""):
            self.assertEqual(kit._steps.autoclose_artifact_lines([("agy", "goal met", True)], post=lambda p: ("x", [])), [])
        get = lambda pid: ('- `ArtifactData` {"action": "get", "doc_id": "%s"}' % pid, [{}])
        def boom(pid):
            raise kit._config_sync.Conflict("no local board")
        with mock.patch.object(kit._board_git, "artifact_url", return_value="https://claude.ai/artifact/X"):
            text = "\n".join(kit._steps.autoclose_artifact_lines([("agy", "goal met", True)], post=get))
            self.assertIn("then `python3 -I .kit/kit.py artifact post _train-agy`", text)
            text = "\n".join(kit._steps.autoclose_artifact_lines([("agy", "goal met", True)], post=boom))
            self.assertIn("no write printed (no local board)", text)


def stalled(pid, part, train, sha="", status="in progress", sess="session_web"):
    """A web step whose session is gone, with its post's checkpoint."""
    p = {"title": "step %s" % part, "part": part, "train": train, "status": status, "session_id": sess,
         "created_at": "2026-12-04T01:00:00Z", "updated_at": "2026-12-04T01:00:00Z"}
    if sha:
        p["checkpoint"] = {"sha": sha, "branch": pid, "at": "2026-12-04T01:00:00Z", "pushed": True}
    return p


def branch_at(sha):
    return lambda pid, p, skip_wt=None: ["  branch `origin/%s` · last checkpoint `%s` (2026-12-04 01:00): checkpoint: save" % (pid, sha)]


def trains_text(posts, loc, alive=frozenset()):
    with mock.patch.object(kit._board_facts, "_step_location_lines", side_effect=loc), \
            mock.patch.object(kit._board_facts, "_launch_traces", return_value=None):
        return "\n".join(kit._board_facts._train_lines(posts, alive=set(alive))[0])


class SaidOnce(unittest.TestCase):
    """RED-LR1: the live board's resume grew past its 20,000-byte bar; what each step or train repeated is said once."""

    def test_I1_a_checkpoint_that_is_the_branch_tip_is_shown_once(self):
        posts = {"s1-a": stalled("s1-a", "S1", "a", sha="abc12345")}
        text = trains_text(posts, branch_at("abc12345"))
        self.assertEqual(text.count("abc12345"), 1, text)
        self.assertIn("last checkpoint `abc12345` on `s1-a`", text)                   # the line that says pushed stays
        self.assertIn("pushed", text)

    def test_stress_I1_a_newer_branch_a_short_sha_and_a_running_session(self):
        posts = {"s1-a": stalled("s1-a", "S1", "a", sha="abc12345")}
        text = trains_text(posts, branch_at("fff00000"))                             # the branch moved on: both said
        self.assertIn("fff00000", text)
        self.assertIn("abc12345", text)
        text = trains_text(posts, branch_at("abc1234"))                              # 7 against 8 characters: one
        self.assertNotIn("branch `origin/s1-a`", text)
        posts = {"s1-a": stalled("s1-a", "S1", "a", sha="abc12345", sess="11111111-2222-3333-4444-555555555555")}
        text = trains_text(posts, branch_at("abc12345"), alive={"11111111-2222-3333-4444-555555555555"})
        self.assertIn("branch `origin/s1-a`", text)                                  # running: no relaunch block,
        self.assertNotIn("relaunch:", text)                                          # so the branch line stays

    def test_I2_the_web_caveat_is_said_once_and_each_step_keeps_its_relaunch(self):
        posts = {"s%d-a" % i: stalled("s%d-a" % i, "S%d" % i, "a", sha="abc%05d" % i) for i in range(1, 4)}
        text = trains_text(posts, lambda pid, p, skip_wt=None: [])
        self.assertEqual(text.count("list_sessions says its session failed"), 1, text)
        for i in range(1, 4):
            self.assertIn("relaunch: `python3 -I .kit/kit.py launch s%d-a --continue`" % i, text)

    def test_stress_I2_ten_stalled_steps_over_three_trains(self):
        posts = {}
        for i in range(10):
            pid = "s%d-%s" % (i, "abc"[i % 3])
            posts[pid] = stalled(pid, "S%d" % i, "abc"[i % 3])
        text = trains_text(posts, lambda pid, p, skip_wt=None: [])
        self.assertEqual(text.count("list_sessions says its session failed"), 1)
        self.assertEqual(text.count("relaunch: `"), 10)
        self.assertNotIn("confirmed ended", text)

    def test_I3_each_train_keeps_its_history_line_the_advice_is_said_once(self):
        posts = {}
        for t in ("a", "b", "c"):
            posts.update(steps(t, 3, open_last=1, prefix=t.upper()))
        text = trains_text(posts, lambda pid, p, skip_wt=None: [])
        for t in ("a", "b", "c"):
            self.assertIn("- history (2 done): `python3 -I .kit/kit.py train %s --zoom" % t, text)
        self.assertEqual(text.count("before you act on that train"), 1, text)

    def test_stress_I3_twelve_trains_one_note_and_no_open_train_no_note(self):
        posts = {}
        for i in range(12):
            t = "t%02d" % i
            posts.update(steps(t, 4, open_last=1, prefix="T%02d" % i))
        text = trains_text(posts, lambda pid, p, skip_wt=None: [])
        hist = [ln for ln in text.splitlines() if ln.startswith("- history (")]
        self.assertEqual(len(hist), 12)
        self.assertFalse([ln for ln in hist if "not now" in ln or len(ln) > 90], hist)
        self.assertEqual(text.count("not now"), 1)
        self.assertEqual(trains_text(steps("a", 3), lambda pid, p, skip_wt=None: []), "")

    def test_I4_a_held_reason_and_a_queue_line_are_cut_short(self):
        posts = steps("a", 1, open_last=1)
        posts["a1-a"]["status"] = "held: " + "the owner said so " * 20
        text = trains_text(posts, lambda pid, p, skip_wt=None: [])
        line = [ln for ln in text.splitlines() if ln.startswith("- [h]")][0]
        self.assertLess(len(line), 200, line)
        long_ = ["1. A1 `a1` [running] " + "x" * 300, "2. B1 `b1` [held: why] " + "y" * 300,
                 "3. C1 `c1` [waits: A1 first] " + "z" * 300, "(5 more)"]
        with mock.patch.object(kit._queue_order, "queue_lines", return_value=long_):
            q = kit._queue_order._resume_queue({})
        self.assertTrue(all(len(ln) <= 120 for ln in q[2:]), q)
        self.assertTrue(q[2].startswith("3. C1"), q)
        self.assertIn("(1 running and 1 held, under their trains)", q)

    def test_stress_I4_the_queue_command_keeps_the_whole_line(self):
        rows = [{"place": 1, "part": "A1", "id": "a1", "running": False, "held": "", "can_start": True, "waits": [],
                 "why": "w" * 300}]
        with mock.patch.object(kit._queue_order, "queue_rank", return_value=rows):
            self.assertGreater(len(kit._queue_order.queue_lines({})[0]), 300)
            self.assertEqual(kit._queue_order._resume_queue({})[2:], [kit._index._short(kit._queue_order.queue_lines({})[0], 120)])
        with mock.patch.object(kit._queue_order, "queue_rank", return_value=[]):
            self.assertEqual(kit._queue_order._resume_queue({})[2:], ["No open step."])

    def test_I6_goal_the_live_board_resume_is_under_the_bar_with_each_note_once(self):
        d = live_copy(self)
        with mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("a test never writes the board")):
            out = kit._index.resume(d, alive=set())
        self.assertLess(len(out), kit._resume_delta.RESUME_MAX_BYTES, len(out))
        self.assertLessEqual(out.count("list_sessions says its session failed"), 1)
        self.assertNotIn("confirmed ended", out)
        self.assertEqual(out.count("before you act on that train"), 1)

    def test_stress_I6_the_live_board_with_five_more_stalled_steps_stays_under_the_bar(self):
        d = live_copy(self)
        posts, _ = kit._compact._load_board_docs(d)
        extra = {"zz%d-green-main" % i: dict(stalled("zz%d" % i, "ZZ%d" % i, "green-main", sha="abc%05d" % i),
                                             title="a red suite on main number %d, as the green-main train plans them" % i)
                 for i in range(5)}
        real = kit._compact._load_board_docs
        with mock.patch.object(kit._compact, "_load_board_docs", side_effect=lambda *a, **k: (dict(real(*a, **k)[0], **extra),
                                                                                      real(*a, **k)[1])), \
                mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("a test never writes the board")):
            out = kit._index.resume(d, alive=set())
        self.assertIn("ZZ4", out)
        self.assertLess(len(out), kit._resume_delta.RESUME_MAX_BYTES + 5 * 400, len(out))     # each new stalled step costs under 400 bytes


if __name__ == "__main__":
    unittest.main()
