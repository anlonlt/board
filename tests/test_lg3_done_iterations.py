"""LG3: a part iterating on done is never stopped as a loop, and done fills its own breaks.

The owner, 2026-12-04: "why is every single session running into a loop?" Each test is named for its case of the LG3
intent (I1..I6) and has a stress variant. I6 runs on real data: the loop records today's stops wrote on the live board
(its local copy, .kit/board_data/board.db, posts' `loop` evidence).

P2.4: kit_loop.py went with its detector (observe.py catches exact repeats only, tests/test_observe.py); what
stays here is the kit's own count of done's refusals and done's start commit."""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402

# T1: I6 reads the local copy of the live board; where there is none (a web session) it is not checked here
NEEDS_FOR = {"test_I6_the_kit_count_on_todays_loop_records": ("board_copy",)}
PID = "lg9-demo-step"
T0 = 1_800_000_000.0
BOARD_DB = os.path.join(ROOT, ".kit", "board_data", "board.db")


def git(cwd, *a, env=None):
    e = dict(os.environ, **(env or {}))
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, env=e)


class Guarded(unittest.TestCase):
    def setUp(self):
        if not hasattr(kit._posts, "start_commit") or not hasattr(kit._redo, "redo_refused"):
            self.fail("no LG3 rules here")


class Temp(Guarded):
    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp(prefix="lg3-")
        os.makedirs(os.path.join(self.d, ".board", "memory"))
        self.env = {k: os.environ.pop(k, None) for k in ("KIT_NO_LEDGER", "KIT_NO_REDO", "KIT_POST", "KIT_LOOP",
                                                           "KIT_BREAKS_COPY")}   # done runs this check inside a breaks copy

    def tearDown(self):
        for k, v in self.env.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def kit_run(self, refusals):
        """done's own count, across sessions: one redo_refused per refusal (each a list of items)."""
        return [bool(kit._redo.redo_refused(PID, "done", r, root=self.d, now=T0 + i, tokens=0)["loop"]) for i, r in enumerate(refusals)]


class I1NewItemEachRound(Temp):
    def test_I1_done_refused_for_a_new_item_each_round_with_edits_between_is_never_stopped(self):
        items = ["intent: I3 has no stress test", "check: test_x fails", "goal: I6 FAIL"]
        self.assertEqual(self.kit_run([[x] for x in items + ["verdict: plain words"]]), [False] * 4)

    def test_stress_I1_warnings_first_kit_commands_as_fixes_and_six_rounds_never_stop(self):
        self.assertEqual(self.kit_run([["intent: I%d (case %d) no stress test" % (i, i)] if i % 2 else ["check: test_%s fails" % "abcdef"[i]]
                                       for i in range(6)]), [False] * 6)


class I2SameRefusalBack(Temp):
    def test_I2_the_same_refusal_after_the_edit_meant_to_fix_it_stops_at_once(self):
        self.assertEqual(self.kit_run([["pieces still open: 6"], ["pieces still open: 6"]]), [False, True])

    def test_stress_I2_an_item_fixed_then_back_still_stops(self):
        # fix A breaks B, fix B brings A back
        self.assertEqual(self.kit_run([["check: A"], ["check: B"], ["check: A"]]), [False, False, True])


class I3ShrinkingList(Temp):
    def test_I3_several_items_fixed_one_per_round_is_progress_not_a_loop(self):
        a, b, c = "intent: written after the code", "breaks: still passes", "goal: I6 FAIL"
        self.assertEqual(self.kit_run([[a, b, c], [a, c], [a]]), [False, False, False])

    def test_stress_I3_shrinking_while_the_items_left_carry_new_numbers_and_hashes(self):
        rounds = [["proof: version 41 at 1a2b3c4d", "check: 3 failed", "intent: I2 x"],
                  ["proof: version 42 at 9f8e7d6c", "check: 2 failed"],
                  ["proof: version 43 at 0011aa22"]]
        self.assertEqual(self.kit_run(rounds), [False, False, False])


class I4BreaksFilled(Temp):
    def repo(self):
        r = os.path.join(self.d, "repo")
        os.makedirs(r)
        old = {"GIT_COMMITTER_DATE": "2026-12-04T10:00:00+00:00", "GIT_AUTHOR_DATE": "2026-12-04T10:00:00+00:00"}
        git(r, "init", "-q", "-b", "main")
        open(os.path.join(r, "base.txt"), "w").write("base")
        git(r, "add", ".")
        git(r, "commit", "-q", "-m", "trunk", env=old)
        self.start = git(r, "rev-parse", "HEAD").stdout.strip()
        git(r, "checkout", "-q", "-b", "lg9")
        for name, when in (("fix.txt", "2026-12-04T11:00:00+00:00"), ("more.txt", "2026-12-04T12:00:00+00:00")):
            open(os.path.join(r, name), "w").write(name)
            git(r, "add", name)
            git(r, "commit", "-q", "-m", name, env={"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when})
        git(r, "checkout", "-q", "main")
        git(r, "merge", "-q", "--ff-only", "lg9")         # a web part: its work fast-forwarded, no merge commit of its own
        return r

    def post(self, **kw):
        return dict({"branch": "lg9", "check": "test -f fix.txt", "breaks": "revert", "status": "in progress"}, **kw)

    def test_I4_a_web_part_with_a_bare_revert_gets_the_commit_it_started_from(self):
        r = self.repo()
        err, notes = kit._posts.prove_check(self.post(start_commit=self.start), root=r)
        self.assertEqual(err, [], err)
        self.assertTrue(any(self.start[:12] in n for n in notes), notes)     # the kit filled the commit it started from
        # no recorded start: found from its launch time
        err, notes = kit._posts.prove_check(self.post(launched_at="2026-12-04T10:30:00Z"), root=r)
        self.assertEqual(err, [], err)
        self.assertTrue(any(self.start[:12] in n for n in notes), notes)

    def test_I4_a_branch_already_on_the_trunk_with_only_tests_after_reverts_from_its_start(self):
        r = self.repo()                                    # K1, PL (2026-12-10): end_session put the work on main,
        git(r, "checkout", "-q", "lg9")                    # then the branch got a commit of tests only
        os.makedirs(os.path.join(r, "tests"), exist_ok=True)
        open(os.path.join(r, "tests", "test_fix.py"), "w").write("x = 1\n")
        git(r, "add", ".")
        git(r, "commit", "-q", "-m", "tests")
        git(r, "checkout", "-q", "main")
        err, notes = kit._posts.prove_check(self.post(start_commit=self.start), root=r)
        self.assertEqual(err, [], err)                     # reverted from its start: no refusal of any kind
        self.assertTrue(any(self.start[:12] in n for n in notes), notes)

    def test_stress_I4_a_relaunch_keeps_the_first_start_and_form_never_moves_it(self):
        r = self.repo()
        # relaunched after its first commit: started_at is late, the recorded start still covers fix.txt
        p = self.post(start_commit=self.start, started_at="2026-12-04T11:30:00Z")
        err, notes = kit._posts.prove_check(p, root=r)
        self.assertEqual(err, [], err)
        self.assertEqual(kit._posts.start_commit(p, root=r), self.start)
        # launched_at (first launch) wins over a later started_at when nothing was recorded
        self.assertEqual(kit._posts.start_commit(self.post(launched_at="2026-12-04T10:30:00Z", started_at="2026-12-04T11:30:00Z"),
                                          root=r), self.start)
        # a start that is HEAD itself (nothing to revert) or not in this history is never used
        head = git(r, "rev-parse", "HEAD").stdout.strip()
        self.assertIsNone(kit._posts.start_commit(self.post(start_commit=head), root=r))
        self.assertIsNone(kit._posts.start_commit(self.post(start_commit="deadbeefdeadbeef"), root=r))
        # form --doing records the start once and never overwrites it
        for had, expect in (({}, True), ({"start_commit": self.start}, False)):
            seen = []
            with mock.patch.object(kit._posts, "_get_post", return_value=dict({"part": "LG9"}, **had)), \
                    mock.patch.object(kit._steps, "_board_write", side_effect=lambda *a, **k: seen.append(a[3]) or True), \
                    mock.patch.object(kit._guide, "pieces_file", return_value=None), \
                    mock.patch.object(kit._form, "form_path", return_value=os.path.join(self.d, "f.md")):
                open(os.path.join(self.d, "f.md"), "w").write("x")
                kit._form.form(PID, doing="starting")
            self.assertEqual("start_commit" in seen[0], expect, seen)


class I6RealBoard(Guarded):
    """His goal on real data: the loop records today's stops wrote on the live board, replayed through the new rules."""
    FALSE = ("gt2-", "sw2-", "em6-", "ms1-", "bd2-", "red-lr1-lean-red-on-main-tests-test-lr1-lean-resume-p-3",
             "red-cl64-web-")
    REAL = ("red-board-to",)   # SW3's record was redecided (fix-kit) and its evidence cleared since; I2 holds its case

    def loops(self):
        if not os.path.isfile(BOARD_DB):
            self.skipTest("not checked here: needs board_copy")
        con = sqlite3.connect("file:%s?mode=ro" % BOARD_DB, uri=True)
        try:
            rows = con.execute("select doc_id, data from docs where collection='posts'").fetchall()
        finally:
            con.close()
        out = {}
        for pid, data in rows:
            loop = (json.loads(data) or {}).get("loop")
            if isinstance(loop, dict) and loop.get("evidence") and loop.get("kind") in ("refused again", "same refusal"):
                out[pid] = loop["evidence"]
        return out

    def test_I6_the_kit_count_on_todays_loop_records(self):
        loops = self.loops()
        d = tempfile.mkdtemp(prefix="lg3-real-")
        try:
            os.makedirs(os.path.join(d, ".board", "memory"))
            for pid, ev in loops.items():
                if not pid.startswith(self.FALSE + self.REAL):
                    continue
                items = [re.sub(r"^\d\d:\d\d:\d\d .*? -> (?:NOT READY: )?(?:fix: )?", "", x) for x in ev
                         if not re.match(r"^\d\d:\d\d:\d\d ", x) or "kit.py done" in x]
                fired = [bool(kit._redo.redo_refused(pid, "done", [i], root=d, now=T0 + n, tokens=0)["loop"]) for n, i in enumerate(items)]
                if pid.startswith(self.FALSE):
                    self.assertFalse(any(fired), (pid, items))
                else:
                    self.assertTrue(any(fired), (pid, items))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
