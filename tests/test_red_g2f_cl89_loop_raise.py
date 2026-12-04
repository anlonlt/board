"""RED-G2F-CL89-REDO-BOARD: a loop's redo row counts like any redo. The owner (CL89): "Isn't that literally a fucking
failure if a session needs to redo stuff and waste tokens": every redo logged with its cause, a cause seen twice becomes a
step. `kit.py loop` (loop_report) wrote its row but never ran the raise, so LG1's "loop: refused again" x2 had no step on
the board and the CL89 goal test said "does not". A throwaway root; the board, checkpoint and post write are stubbed."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

PID = "lg1-any-loop-is-caught"
CAUSE = "its own: loop: refused again"


class Loop(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="red-g2f-cl89-")
        os.makedirs(os.path.join(self.d, ".board", "memory", "redo"))
        self.env = {k: os.environ.pop(k, None) for k in ("KIT_NO_LEDGER", "KIT_NO_REDO", "KIT_POST", "KIT_LOOP")}
        self.board = {PID: {"status": "in progress"}}
        self.handed = []

    def tearDown(self):
        for k, v in self.env.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def loop(self, pid=PID, kind="refused again", raise_fails=False):
        sub = lambda p, t, s="open", **k: self.handed.append((p, t)) or {"post": p}  # noqa: E731
        ck = lambda **k: {"ok": True, "branch": "b", "sha": "abc", "pushed": True}  # noqa: E731
        w = lambda p, f, **k: {"ok": True, "post": p, "data": {}}  # noqa: E731
        patches = [mock.patch.object(kit, "_get_post", side_effect=lambda p, **k: self.board.get(p)),
                   mock.patch.object(kit, "subtask", side_effect=sub),
                   mock.patch.object(kit, "artifact_here", return_value=None),
                   mock.patch.object(kit, "checkpoint", side_effect=ck),
                   mock.patch.object(kit, "_owner_write", side_effect=w)]
        if raise_fails:
            patches.append(mock.patch.object(kit, "redo_raise", side_effect=RuntimeError("board down")))
        for p in patches:
            p.start()
        try:
            return kit.loop_report(pid, kind=kind, why="done refused 3 times", evidence=["a", "b"], root=self.d)
        finally:
            for p in patches:
                p.stop()

    def designed(self):
        return kit._redo_designed(self.d)


class I1(Loop):
    def test_I1_a_loop_reported_twice_is_handed_to_its_step(self):
        self.loop()
        r = self.loop()
        self.assertEqual([(h.get("cause"), h.get("post")) for h in r["raised"]], [(CAUSE, PID)], r["raised"])
        self.assertEqual([p for p, _ in self.handed], [PID])
        self.assertEqual(self.designed().get(CAUSE), PID)
        self.assertIn("cause seen twice: %s -> %s" % (CAUSE, PID), kit.loop_text(r))

    def test_stress_I1_two_loops_of_other_kinds_and_steps_each_count_by_cause(self):
        """Two trunk chases on two different steps are one cause hit twice; a single cycle beside them is not."""
        self.board["cl9-x"] = {"status": "in progress"}
        self.loop(pid="cl9-x", kind="trunk chase")
        self.loop(kind="cycle")
        r = self.loop(kind="trunk chase")
        self.assertEqual([h.get("cause") for h in r["raised"]], ["its own: loop: trunk chase"])
        self.assertEqual(r["raised"][0]["post"], PID, "the last step that hit it, open on the board")
        self.assertNotIn("its own: loop: cycle", self.designed())


class I2(Loop):
    def test_I2_one_loop_raises_nothing(self):
        r = self.loop()
        self.assertEqual(r["raised"], [])
        self.assertEqual(self.handed, [])

    def test_stress_I2_a_kit_loop_once_and_a_redo_off_root_raise_nothing(self):
        self.loop(kind="same refusal")
        os.environ["KIT_NO_REDO"] = "1"
        try:
            r = self.loop(kind="same refusal")
        finally:
            os.environ.pop("KIT_NO_REDO", None)
        self.assertEqual(r["raised"], [])
        self.assertEqual(self.handed, [])


class I3(Loop):
    def test_I3_a_third_loop_is_not_handed_again(self):
        self.loop()
        self.loop()
        r = self.loop()
        self.assertEqual(r["raised"], [])
        self.assertEqual(len(self.handed), 1)

    def test_stress_I3_a_mark_already_on_the_board_from_before_holds(self):
        with open(os.path.join(self.d, ".board", "memory", "redo", "_designed.jsonl"), "w") as fh:
            fh.write(json.dumps({"cause": CAUSE, "post": PID, "handed": True, "at": "2026-12-01T00:00:00Z"}) + "\n")
        self.loop()
        r = self.loop()
        self.assertEqual(r["raised"], [])
        self.assertEqual(self.handed, [])


class I4(Loop):
    def test_I4_a_step_not_on_the_board_is_said_not_handed_and_the_report_still_goes(self):
        self.board = {}
        self.loop()
        r = self.loop()
        self.assertTrue(r["ok"])
        self.assertEqual(r["send"], "Loop: check post %s" % PID)
        self.assertTrue(r["raised"] and r["raised"][0].get("error"), r["raised"])
        self.assertIn("NOT handed", kit.loop_text(r))

    def test_stress_I4_a_raise_that_crashes_never_stops_the_loop_report(self):
        self.loop()
        r = self.loop(raise_fails=True)
        self.assertTrue(r["ok"])
        self.assertEqual(r["send"], "Loop: check post %s" % PID)
        self.assertIn("board down", r["raised"][0]["error"])


class I5(unittest.TestCase):
    """I5 [goal]: the real redo log on main and the board copy: the CL89 goal test works (tests/test_g2f_cl89_redo_board.py)."""

    def test_I5_goal_cl89_works_on_the_real_log(self):
        import test_g2f_cl89_redo_board as t
        r = unittest.TextTestRunner(stream=open(os.devnull, "w")).run(
            unittest.defaultTestLoader.loadTestsFromName("I5.test_I5_goal_cl89_works_on_the_real_log", t))
        self.assertTrue(r.wasSuccessful(), [str(e[1])[-600:] for e in r.failures + r.errors])

    def test_stress_I5_every_loop_row_on_main_with_a_twin_is_handed(self):
        rows, d = [], os.path.join(ROOT, ".board", "memory", "redo")
        for f in sorted(os.listdir(d)):
            if f.endswith(".jsonl") and f != "_designed.jsonl":
                with open(os.path.join(d, f)) as fh:
                    rows += [json.loads(x) for x in fh if x.strip()]
        seen = {}
        for r in rows:
            if r.get("redone") == "loop":
                c = "%s: %s" % (r.get("fault") or "its own", r.get("kind"))
                seen[c] = seen.get(c, 0) + 1
        designed = kit._redo_designed(ROOT)
        self.assertEqual([c for c, n in seen.items() if n >= 2 and c not in designed], [])


if __name__ == "__main__":
    unittest.main()
