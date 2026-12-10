"""P4.1: the memory's flow runs by itself, after every landing (`distil.run`, called by `landing.land_record`).

1. New entries are filed under a theme (EM3's clustering), at the landing and nowhere else: never at a session's end.
2. A ripe cluster (3 entries of one theme) becomes a proposed principle, committed with the landing; the owner's veto
   (`kit.py ledger veto <id>`) is final: that cluster is never proposed again.
3. An entry with no check wants a fix part; 4. a repeat of an enforced entry wants its check widened. With
   `kit.distil.open_parts` off (the default until P4.4) both are one line in the orchestrator's brief; on, one
   automatic part is open at a time, in the `repairs` train (LA2).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402  (registers kit's globals for the kitcore modules)
from kitcore import distil, landing  # noqa: E402
from kitcore import memory as _mem  # noqa: E402

led = _mem._load_ledger_mod()


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          capture_output=True, text=True, check=True).stdout.strip()


class Flow(unittest.TestCase):
    def setUp(self):
        self.w = tempfile.mkdtemp(prefix="p41-")
        self.addCleanup(shutil.rmtree, self.w, True)
        git(self.w, "init", "-q", "-b", "main")
        self.md = os.path.join(self.w, landing._memory_rel())
        led.init_ledger(self.md)
        git(self.w, "add", "-A")
        git(self.w, "commit", "-qm", "base")
        self.base = git(self.w, "rev-parse", "HEAD")
        git(self.w, "checkout", "-qb", "s1")
        open(os.path.join(self.w, "a.py"), "w").write("x = 1\n")
        git(self.w, "add", "a.py")
        git(self.w, "commit", "-qm", "S1: a change")
        self.tip = git(self.w, "rev-parse", "HEAD")

    def three(self, theme="board write lost", enforced=""):
        ids = []
        for i, s in enumerate(("the board write was lost on a slow link", "a post write vanished after the retry",
                               "the comment write was dropped with no word")):
            r = led.observe(self.md, s, source="T%d" % i, theme=theme, enforced_by=enforced if i == 0 else "")
            ids.append(r["entry"]["id"])
        return ids

    def land(self):
        return landing.land_record(self.w, {"part": "S1"}, "s1-a-change", self.base, self.tip)

    def test_a_landing_with_a_ripe_cluster_writes_the_principle_and_a_commit(self):
        ids = self.three()
        said, sha = self.land()
        prop = [e for e in led.load_entries(self.md) if e["kind"] == "principle"]
        self.assertEqual(len(prop), 1, said)
        self.assertEqual((prop[0]["status"], sorted(prop[0]["subsumes"])), ("proposed", sorted(ids)))
        self.assertTrue(sha, said)
        self.assertIn(prop[0]["id"], git(self.w, "log", "-1", "--format=%B"))
        self.assertEqual(git(self.w, "status", "--porcelain"), "", "the flow's writes are in the landing's commit")
        self.assertTrue([x for x in said if prop[0]["id"] in x and "veto" in x], said)
        said2, sha2 = self.land()
        self.assertEqual(sha2, "", "nothing new: no second proposal, no commit")

    def test_a_veto_is_never_proposed_again(self):
        self.three()
        self.land()
        pid = next(e["id"] for e in led.load_entries(self.md) if e["kind"] == "principle")
        r = distil.veto(self.md, pid, by="c-owner-1")
        self.assertTrue(r.get("ok"), r)
        self.assertFalse([e for e in led.load_entries(self.md) if e["id"] == pid])
        self.assertEqual([e["status"] for e in led.load_archive(self.md) if e["id"] == pid], ["dropped"])
        res = distil.run(self.md)
        self.assertEqual(res["proposed"], [])
        self.assertEqual(distil.veto(self.md, "F1", by="x").get("ok"), False)     # only a proposed principle

    def test_an_entry_with_no_check_wants_a_fix_part_and_is_one_brief_line_while_parts_are_off(self):
        led.observe(self.md, "Every save names what it wrote", kind="rule", source="c1")
        res = distil.run(self.md)
        self.assertEqual([x["id"] for x in res["fix"]], [e["id"] for e in led.load_entries(self.md)])
        lines = distil.brief_lines(self.md, cfg={})
        self.assertEqual(len([x for x in lines if "no check" in x]), 1, lines)
        self.assertIn("open_parts", "\n".join(lines))

    def test_a_repeat_of_an_enforced_entry_wants_its_check_widened(self):
        ids = self.three(theme="race on save", enforced="test:tests/test_x.py::T")
        distil.run(self.md)                      # filed: the first two are the theme, the third its repeat
        r = led.observe(self.md, "the save raced again on the phone", source="T9", theme="race on save")
        res = distil.run(self.md)
        self.assertIn({"id": r["entry"]["id"], "widen": ids[0]}, res["widen"])
        self.assertTrue([x for x in distil.brief_lines(self.md, cfg={}) if "widen the check for %s" % ids[0] in x])

    def test_I6_one_automatic_part_open_at_a_time_in_repairs(self):
        led.observe(self.md, "Every save names what it wrote", kind="rule", source="c1")
        led.observe(self.md, "Every load names what it read", kind="rule", source="c2")
        board, on = {}, {"kit": {"distil": {"open_parts": True}}}
        made = []

        def fake(train, part, title, task):
            pid = "p%d" % (len(made) + 1)
            made.append((train, title))
            board[pid] = {"status": "in progress"}
            return {"post": pid}
        with mock.patch.object(distil, "_open_part", side_effect=fake):
            distil.open_parts(self.md, cfg=on, now=1000000.0, state_dir=self.w, get_post=board.get)
            distil.open_parts(self.md, cfg=on, now=1000000.0 + 30 * 86400, state_dir=self.w, get_post=board.get)
            self.assertEqual(len(made), 1, "the first is still open, however many days later")
            self.assertEqual(made[0][0], "repairs")
            board["p1"]["status"] = "complete"
            distil.open_parts(self.md, cfg=on, now=1000000.0 + 30 * 86400 + 1, state_dir=self.w, get_post=board.get)
            self.assertEqual(len(made), 2, "the first one closed: the next opens at once")
            board["p2"]["status"] = "complete"
            distil.open_parts(self.md, cfg={}, now=1000000.0 + 31 * 86400, state_dir=self.w, get_post=board.get)
            self.assertEqual(len(made), 2, "off: nothing opened")

    def test_stress_I6_a_held_part_still_counts_a_vanished_one_does_not(self):
        led.observe(self.md, "Every save names what it wrote", kind="rule", source="c1")
        board, on = {}, {"kit": {"distil": {"open_parts": True}}}
        made = []

        def fake(train, part, title, task):
            pid = "p%d" % (len(made) + 1)
            made.append(pid)
            board[pid] = {"status": "in progress"}
            return {"post": pid}
        with mock.patch.object(distil, "_open_part", side_effect=fake):
            distil.open_parts(self.md, cfg=on, now=1.0, state_dir=self.w, get_post=board.get)
            board["p1"]["status"] = "held"
            distil.open_parts(self.md, cfg=on, now=2.0, state_dir=self.w, get_post=board.get)
            self.assertEqual(made, ["p1"], "held is not done")
            board["p1"] = {"status": "stalled", "column": "done"}
            distil.open_parts(self.md, cfg=on, now=3.0, state_dir=self.w, get_post=board.get)
            self.assertEqual(made, ["p1", "p2"], "moved to done by the owner: closed")
            del board["p2"]
            distil.open_parts(self.md, cfg=on, now=4.0, state_dir=self.w, get_post=board.get)
            self.assertEqual(made, ["p1", "p2", "p3"], "gone from the board: not open")
            self.assertFalse(hasattr(distil, "PARTS_A_DAY"))

    def test_his_rules_and_decisions_show_in_the_brief_even_with_a_test(self):
        """Step 5: nothing is hidden because a test exists: every active rule and decision title, one line each."""
        led.observe(self.md, "Every save names what it wrote", kind="rule", source="c1", enforced_by="test:tests/test_x.py::T")
        led.observe(self.md, "One board token per machine", kind="decision", source="c2", enforced_by="test:tests/test_y.py::T")
        led.observe(self.md, "A tested observation", source="c3", enforced_by="test:tests/test_z.py::T")
        txt = "\n".join(led.format_resume(self.md, "part"))
        self.assertIn("Every save names what it wrote", txt)
        self.assertIn("One board token per machine", txt)
        self.assertNotIn("A tested observation", txt)

    def test_nothing_is_clustered_at_a_sessions_end(self):
        """The Stop hook and end_session no longer write the memory's routing log (it rode every session's commit)."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("sos_p41", os.path.join(ROOT, "kit", "hooks", "save_on_stop.py"))
        sos = importlib.util.module_from_spec(spec)
        sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
        spec.loader.exec_module(sos)
        self.assertFalse(hasattr(sos, "memory_cluster"))
        spec = importlib.util.spec_from_file_location("es_p41", os.path.join(ROOT, "kit", "end_session.py"))
        es = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(es)
        self.assertFalse(hasattr(es, "memory_cluster"))


if __name__ == "__main__":
    unittest.main()
