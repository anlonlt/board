#!/usr/bin/env python3
"""M19: any role's correction is logged, and found work is planned before done.

F82 (MAP2, 2026-12-02): a part found work, wrote it in chat and in its post, and planned none of it until the owner
asked; nothing logged it, because the kit's two catches (kit_owner_signal.py's corrections, promised_steps) were for
the orchestrator only.

I1: the owner's correction of a part, a review, the clerk is logged with the role (kit/hooks/kit_owner_signal.py).
I2: done refuses a handoff that names unplanned work; it passes once the work is a step, or marked `| not a step:`.
I3: promised_steps lists a part's or a review's promise, not only the orchestrator's.
I4: ids that are never steps and steps already on the board are no unplanned work; code and quotes are not read.
I6 [goal]: on the live board, MAP2's own unplanned lines are named (F82's source).
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit" / "hooks"))


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sig = load("sig_m19", "kit/hooks/kit_owner_signal.py")
K = load("kit_m19", "scripts/kit.py")
NOW = datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc)


def _z(h, m=0):
    return datetime(2026, 12, 2, h, m, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Ledger(unittest.TestCase):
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
        self.led = load("led_m19", "kit/ledger.py")

    def entries(self):
        return [e for e in self.led.load_entries(os.path.join(self.root, ".board", "memory"))
                if str(e.get("theme") or "").endswith("-error")]

    def say(self, prompt, role, sid):
        os.environ["KIT_ROLE"] = role
        return sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": prompt, "session_id": sid, "cwd": self.root})


class I1Corrections(_Ledger):
    def test_I1_a_part_s_correction_is_logged_with_its_role(self):
        self.say("Why didn't you plan the survey you found? You wrote it and planned nothing.", "part", "p1")
        es = self.entries()
        self.assertEqual(len(es), 1, es)
        e = es[0]
        self.assertEqual(e.get("theme"), "part-error")
        self.assertIn("corrected the part", e.get("summary"))
        self.assertIn("(part)", str(e.get("source")))
        self.assertIn("session p1", str(e.get("source")))
        self.assertIn("planned nothing", e.get("quote"))

    def test_I1_review_clerk_and_orchestrator_each_get_their_role(self):
        self.say("Why did you skip the diff? I already told you.", "review", "r1")
        self.say("Why didn't you forward it? How many times...", "clerk", "c1")
        self.say("Why did I have to tell you?", "orchestrator", "o1")
        themes = sorted(e.get("theme") for e in self.entries())
        self.assertEqual(themes, ["clerk-error", "orchestrator-error", "review-error"])

    def test_stress_I1_a_theme_with_a_checked_live_entry_gets_no_second_one(self):
        """EM2, 2026-12-03: O83, O84, O85 each sat beside F27 (orchestrator error, checked) and turned the ledger test red."""
        self.led.observe(os.path.join(self.root, ".board", "memory"), "The orchestrator's repeated errors are refusals",
                         theme="orchestrator error", kind="fix", enforced_by="test:tests/test_m19_found_work.py")
        n = len(self.entries())
        self.say("Why did you loop again? I already told you.", "orchestrator", "o2")
        self.assertEqual(len(self.entries()), n, self.entries())

    def test_stress_I1_no_role_named_not_typed_or_plain_gives_the_right_count(self):
        os.environ.pop("KIT_ROLE", None)
        sig.on_prompt({"prompt": "Why didn't you plan it?", "session_id": "x1", "cwd": self.root})
        self.assertEqual([e.get("theme") for e in self.entries()], ["session-error"])     # a role nothing names: still logged
        self.say("Board comment from the owner on post m19: \"why did you stop\"", "part", "p2")
        self.say("[SYSTEM NOTIFICATION - NOT USER INPUT] why did you stop", "part", "p2")
        self.say("Your prompt is printed by kit.py resume: why did you ... no, run it", "part", "p2")
        self.say("thanks", "part", "p2")
        self.say("Run the tests and push.", "review", "r2")
        self.say("Look:\n```\nwhy did the stupid test fail\n```\nmerge it.", "clerk", "c2")
        self.assertEqual(len(self.entries()), 1)
        self.say("Why did I have to tell you again?", "part", "p3")
        self.say("Why did I have to tell you again?", "part", "p3")                    # the same prompt twice: once
        self.assertEqual(len(self.entries()), 2)


POSTS = {"m19-x": {"train": "memory", "part": "M19", "title": "found work", "created_at": _z(1)},
         "map3-y": {"train": "map", "part": "MAP3", "title": "a better survey", "created_at": _z(2)},
         "cl91-z": {"train": "t", "part": "CL91", "title": "artifact", "created_at": _z(0)},
         "r7-w": {"train": "t", "part": "R7", "title": "runner", "created_at": _z(0)}}


def post(**kw):
    p = {"part": "M19", "train": "memory", "handoff": "", "not_checked": ["nothing left unchecked"], "body": ""}
    p.update(kw)
    return p


class I2DoneRefuses(unittest.TestCase):
    def test_I2_a_handoff_that_names_unplanned_work_is_refused(self):
        p = post(handoff="- `kit.py map flow`: the map as flows\n- next: a better survey of the map readers, then the same test")
        rows = K.found_work(p, POSTS)
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["field"], "handoff")
        self.assertIn("better survey", rows[0]["line"])
        err = K.found_work_errors(p, "m19-x", posts=POSTS, root=tempfile.gettempdir())
        self.assertEqual(len(err), 1)
        self.assertIn("found work not planned", err[0])
        self.assertIn("step new", err[0])
        self.assertIn("not a step", err[0])

    def test_I2_it_passes_once_planned_or_marked(self):
        planned = post(handoff="- next: a better survey of the map readers (MAP3), then the same test")
        self.assertEqual(K.found_work(planned, POSTS), [])
        self.assertEqual(K.found_work_errors(planned, "m19-x", posts=POSTS, root=tempfile.gettempdir()), [])
        marked = post(handoff="- next: a better survey of the map readers | not a step: the owner dropped it on 2026-12-02")
        self.assertEqual(K.found_work(marked, POSTS), [])

    def test_I2_not_checked_and_body_are_read_too(self):
        p = post(not_checked=["the agy runner post with the raw results is not made yet"],
                 body="### Reading\n- Test still to do: a blind A/B on the owner's own requests\n- We should measure the valves.")
        fields = sorted(r["field"] for r in K.found_work(p, POSTS))
        self.assertEqual(fields, ["body", "body", "not_checked"])

    def test_stress_I2_a_dropped_step_named_is_history_not_found_work(self):
        """2026-12-04: CL67 dropped as obsolete (removed) turned a handoff line naming it into a false alarm."""
        posts = dict(POSTS, **{"map4-x": {"part": "MAP4", "status": "dropped", "removed": True}})
        self.assertEqual(K.found_work(post(body="- MAP4 takes the game's measure from here"), posts), [])

    def test_stress_I2_an_unknown_part_name_alone_is_found_work(self):
        p = post(body="- MAP4 takes the game's measure from here")         # no "next", no "should": a part not on the board
        rows = K.found_work(p, POSTS)
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("MAP4", rows[0]["why"])
        p = post(handoff="NEXT: Valves on every link.")                    # any case
        self.assertEqual(len(K.found_work(p, POSTS)), 1)
        p = post(handoff=["- to do: the readers for Power BI", "- todo: documents"])  # a list field
        self.assertEqual(len(K.found_work(p, POSTS)), 2)
        p = post(handoff="- next: a survey | not a step:")                 # an empty reason is no reason
        self.assertEqual(len(K.found_work(p, POSTS)), 1)


class I3Promises(unittest.TestCase):
    def test_I3_a_part_s_and_a_review_s_promise_are_listed(self):
        comments = {"a": {"post_id": "map2-x", "from": "part", "created_at": _z(3), "text": "Found it. I'll add a step for the valves."},
                    "b": {"post_id": "m16-x", "from": "consultant", "kind": "review", "created_at": _z(4),
                          "text": "Good work. We will plan a step to survey the readers."},
                    "c": {"post_id": "x", "from": "MAP2", "created_at": _z(4, 30), "text": "I'll add MAP9 next."}}
        rows = K.promised_steps({}, comments, now=NOW)
        self.assertEqual(sorted(r["who"] for r in rows), ["MAP2", "consultant", "part"])
        lines = K.promised_lines({}, comments, now=NOW)
        self.assertTrue(any("(part)" in x and "valves" in x for x in lines), lines)

    def test_I3_a_part_s_promise_in_its_own_post_is_listed(self):
        posts = {"note-1": {"from": "part", "created_at": _z(3), "title": "MAP2 notes", "body": "I'll write a step for the readers."}}
        self.assertEqual(len(K.promised_steps(posts, {}, now=NOW)), 1)

    def test_stress_I3_the_owner_the_kit_and_planned_promises_are_not_listed(self):
        comments = {"o": {"post_id": "x", "from": "owner", "created_at": _z(3), "text": "I will add a step for that myself."},
                    "k": {"post_id": "x", "from": "kit", "created_at": _z(3), "text": "I'll add a step for the conflict."},
                    "f": {"post_id": "x", "from": "kit", "kind": "conflict", "created_at": _z(3), "text": "we'll add a step"},
                    "p": {"post_id": "x", "from": "part", "created_at": _z(3), "text": "I'll add MAP3 for it."},
                    "q": {"post_id": "x", "from": "part", "created_at": _z(3), "text": "`I'll add a step` is the old phrasing."},
                    "old": {"post_id": "x", "from": "part", "created_at": "2026-11-20T00:00:00Z", "text": "I'll add a step for X."}}
        self.assertEqual(K.promised_steps(POSTS, comments, now=NOW), [])
        # narrowed to one author, as M16 called it
        comments = {"a": {"post_id": "x", "from": "part", "created_at": _z(3), "text": "I'll add a step for the valves."}}
        self.assertEqual(K.promised_steps({}, comments, now=NOW, author="orchestrator"), [])


    def test_stress_I3_a_part_s_promise_in_odd_wording_is_listed_with_who(self):
        comments = {"a": {"post_id": "map2-x", "from": "MAP2", "created_at": _z(5),
                          "text": "Valves found.\nNEXT, I WILL QUEUE MAP12"},
                    "b": {"post_id": "map2-x", "from": "review", "created_at": _z(5), "text": "We'd also propose a step: readers for documents."}}
        rows = K.promised_steps(POSTS, comments, now=NOW)
        self.assertEqual(sorted(r["who"] for r in rows), ["MAP2", "review"], rows)


class I4NotWork(unittest.TestCase):
    def test_I4_ledger_ids_intent_cases_and_board_steps_are_not_work(self):
        p = post(body="- F82 is the source; K4 and D4 hold; I1 and I3 pass; built on CL91 and R7\n- M19 itself is this step",
                 not_checked=["nothing left unchecked"])
        self.assertEqual(K.found_work(p, POSTS, ledger_ids={"F82", "K4", "D4"}), [])

    def test_I4_a_ledger_id_that_is_also_a_step_letter_is_not_work(self):
        p = post(body="- see R12 in the ledger for why")                    # R12: a ledger entry, no step R12
        self.assertEqual(len(K.found_work(p, POSTS)), 1)
        self.assertEqual(K.found_work(p, POSTS, ledger_ids={"R12"}), [])
        lid = K._ledger_ids(str(ROOT))
        self.assertIn("F82", lid)                                           # the real ledger's ids are read

    def test_stress_I4_code_quotes_links_and_nothing_to_do_are_not_read(self):
        p = post(body="For you: nothing to do. Nothing for you to do now.\n"
                      "```\nnext: MAP7 should add the readers\n```\n"
                      "> next: the owner's quoted line\n"
                      "- the rule says `next: X` in a code span\n"
                      "- he said \"you should already plan it\" and we did\n"
                      "- [MAP8 notes](https://x.test/MAP8)",
                 handoff="- the check should pass on main", not_checked=["nothing left unchecked"])
        self.assertEqual(K.found_work(p, POSTS), [])


MAP2_HANDOFF_20261202 = ("- `python3 -I scripts/map_ab.py plan|run|grade|unblind`: any two map formats\n"
                         "- next: entries from the role guides (what a part or orchestrator runs first), then the same test")
MAP2_NOT_CHECKED_20261202 = ["the agy runner post with every script, the chat log and the raw results is not made yet",
                             "Test still to do: a blind A/B on the owner's own requests about the game"]


class I6Goal(unittest.TestCase):
    def test_I6_map2_on_the_live_board_has_its_unplanned_lines_named(self):
        db = ROOT / ".kit" / "board_data" / "board.db"
        if not db.is_file():
            self.skipTest("no local copy of the live board here (.kit/board_data/board.db)")
        posts = K._all_posts(db_path=str(db))
        mp = next((p for p in posts.values() if str(p.get("part") or "").upper() == "MAP2" and not p.get("removed")), None)
        if mp is None:
            self.skipTest("the live board has no MAP2 post")
        if "next:" not in str(mp.get("handoff") or ""):   # MAP5: MAP2 since planned those lines (its handoff says `planned:`)
            mp = dict(mp, handoff=MAP2_HANDOFF_20261202, not_checked=MAP2_NOT_CHECKED_20261202)
        rows = K.found_work(mp, posts, K._ledger_ids(str(ROOT)))
        lines = " | ".join(r["line"] for r in rows)
        self.assertIn("next: entries from the role guides", lines)
        self.assertIn("still to do", lines)
        # and a landed step whose post plans nothing new stays quiet: no false alarm on CL91
        cl = next((p for p in posts.values() if str(p.get("part") or "").upper() == "CL91"), None)
        if cl is not None:
            self.assertEqual(K.found_work(cl, posts, K._ledger_ids(str(ROOT))), [])
        # every role's comments on the live board are read: nothing raises, every row has who said it
        for r in K.promised_steps(posts, K._all_comments(db_path=str(db)), days=60):
            self.assertTrue(r.get("who"))


class I6GoalStress(unittest.TestCase):
    def test_stress_I6_map2_reworded_and_as_a_list_is_still_caught(self):
        db = ROOT / ".kit" / "board_data" / "board.db"
        posts = K._all_posts(db_path=str(db)) if db.is_file() else {}
        mp = next((dict(p) for p in posts.values() if str(p.get("part") or "").upper() == "MAP2" and not p.get("removed")), None)
        if mp is None:   # a copy without the board (a fresh clone): MAP2's own lines as the live board had them, 2026-12-02
            posts = dict(POSTS)
            mp = {"part": "MAP2", "handoff": MAP2_HANDOFF_20261202, "not_checked": MAP2_NOT_CHECKED_20261202}
        elif "next:" not in str(mp.get("handoff") or ""):   # MAP5: MAP2 since planned them
            mp = dict(mp, handoff=MAP2_HANDOFF_20261202, not_checked=MAP2_NOT_CHECKED_20261202)
        mp["handoff"] = [x.replace("next:", "NEXT :") for x in str(mp.get("handoff") or "").splitlines()]
        mp["body"] = ""
        rows = K.found_work(mp, posts, K._ledger_ids(str(ROOT)))
        self.assertEqual(sorted({r["field"] for r in rows}), ["handoff", "not_checked"], rows)


if __name__ == "__main__":
    unittest.main()
