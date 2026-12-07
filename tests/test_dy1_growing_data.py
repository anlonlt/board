"""DY1: features hold on growing real data. The owner, 2026-12-04: "they use real data, but they don't actually work with
real data, otherwise it would dynamically adjust always without turning red". Each test is named for its intent case on
the post `dy1-features-hold-on-growing-real-data-resum`; each reads the real data (the live board's git copy
origin/board-mirror, this repo's ledger and redo log), copies it to a throwaway folder and grows it there. The real data is
never written.

    python3 -m unittest tests.test_dy1_growing_data -v
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ledger as led  # noqa: E402
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_dy1", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load_kit()
MEM = os.path.join(ROOT, ".board", "memory")
BAR = 20000                                            # LR1's bar, never raised (tests/test_lr1_lean_resume.py I3)
NO_DB = os.path.join(tempfile.gettempdir(), "dy1-no-such-board.db")   # read the folder's files, never this repo's board


def tmpdir(test, prefix="dy1-"):
    d = tempfile.mkdtemp(prefix=prefix)
    test.addCleanup(shutil.rmtree, d, True)
    return d


def live_board(test):
    """The live board's posts and comments, from its git copy (origin/board-mirror)."""
    d = tmpdir(test)
    r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
    if r.returncode != 0:
        test.skipTest("no git copy of the board here (origin/board-mirror)")
    subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
    return kit._load_board_docs(d, db_path=NO_DB)


def grown(test, posts, comments, times, new_trains=False):
    """A folder holding the board `times` over: each post copied under a new id (in its own train, or in a new train per
    copy), each comment copied onto its post's copy."""
    d = tmpdir(test)
    for coll in ("posts", "comments"):
        os.makedirs(os.path.join(d, "board", coll))
    put = lambda coll, i, doc: json.dump(doc, open(os.path.join(d, "board", coll, i + ".json"), "w"))  # noqa: E731
    for k in range(times):
        sfx = "" if k == 0 else "-g%d" % k
        for pid, p in posts.items():
            if not isinstance(p, dict):
                continue
            if k == 0:
                put("posts", pid, p)
                continue
            if pid.startswith("_") and not (pid.startswith("_train-") and new_trains):
                continue
            q = dict(p)
            if new_trains and q.get("train"):
                q["train"] = "%s%s" % (q["train"], sfx)
            if q.get("part"):
                q["part"] = "%s%s" % (q["part"], sfx.upper())
            put("posts", "_train-%s" % q["train"] if pid.startswith("_train-") else pid + sfx, q)
        for cid, c in comments.items():
            if isinstance(c, dict):
                put("comments", cid + sfx, dict(c, post_id=str(c.get("post_id") or "") + (sfx if c.get("post_id") in posts else "")))
    return d


def resume_of(d, budget=None):
    with mock.patch.object(kit, "_board_write", side_effect=AssertionError("a test never writes the board")), \
            mock.patch.object(kit, "NAMED_DB", NO_DB), \
            mock.patch.object(kit, "_attached_boards", return_value=([], [])), \
            mock.patch.object(kit, "RESUME_BYTES", BAR if budget is None else budget):
        return kit.resume(d, alive=set())


SPAN = re.compile(r"`([^`]+)`")


def named(text):
    """Every post id the text names (in a `code` span)."""
    return set(SPAN.findall(text))


def open_items(d):
    """What resume must name, read from the posts themselves (not from a resume): each open step of a train and each
    open question."""
    posts, _ = kit._load_board_docs(d, db_path=NO_DB)
    out = set()
    for pid, p in posts.items():
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
            continue                                       # a removed post is no open work
        st = kit._state.post_state(p)
        if p.get("train") and st not in ("done", "closed"):
            out.add(pid)
        elif p.get("kind") == "question" and st == "you":
            out.add(pid)
    return out


class ResumeFits(unittest.TestCase):
    """I1, I5: resume fits its bar by itself as the live board grows; no open step or question is ever dropped."""

    def check_fits(self, d):
        whole = resume_of(d, budget=10 ** 9)               # nothing folded
        out = resume_of(d)
        self.assertLess(len(out.encode("utf-8")), BAR, "resume of a grown board: %d bytes" % len(out.encode("utf-8")))
        must = open_items(d)
        self.assertTrue(must)
        self.assertEqual(sorted(must - named(out)), [], "an open step or question is not named")
        return whole, out

    def test_I1_the_live_board_three_times_over_prints_under_the_bar_with_every_open_step_and_question(self):
        posts, comments = live_board(self)
        d = grown(self, posts, comments, 3)
        whole, out = self.check_fits(d)
        self.assertGreater(len(whole), BAR, "the grown board must really pass the bar unfolded")
        self.assertTrue([p for p in open_items(d) if p.startswith("q-")], "the live board has open questions")
        self.assertIn("folded to fit", out)

    def test_stress_I1_three_times_the_trains_each_copy_a_train_of_its_own(self):
        posts, comments = live_board(self)
        self.check_fits(grown(self, posts, comments, 3, new_trains=True))

    def test_stress_I1_the_live_board_as_it_is_and_doubled_fit_and_a_small_board_is_never_folded(self):
        posts, comments = live_board(self)
        for t in (1, 2):
            self.check_fits(grown(self, posts, comments, t))
        small = "# Resume\n\n## Train x (0/1 done)\n- [ ] X1 `x1-a` a step\n"
        self.assertEqual(kit.resume_fit(small), small)

    def test_I5_outside_open_items_alone_past_the_bar_are_all_still_named(self):
        """[outside] no fold can bring this under the bar without dropping an open step: none is dropped."""
        posts, comments = live_board(self)
        d = grown(self, posts, comments, 12, new_trains=True)
        whole = resume_of(d, budget=10 ** 9)
        out = resume_of(d)
        self.assertEqual(sorted(open_items(d) - named(out)), [])
        self.assertLess(len(out), len(whole), "the fold still shrinks it as far as it can")

    def test_stress_I5_a_fold_never_cuts_inside_an_id(self):
        line = "- [~] AB1 `ab1-a-very-long-post-id-that-goes-on-and-on-and-on-past-sixty-characters-x` " + "word " * 80
        text = "# R\n\n## Train t (0/1 done)\ngoal: g\n" + "\n".join([line] * 300) + "\n"
        out = kit.resume_fit(text, budget=2000)
        self.assertIn("folded to fit", out)
        self.assertEqual(out.count("`ab1-a-very-long-post-id-that-goes-on-and-on-and-on-past-sixty-characters-x`"), 300)


class LedgerRefuses(unittest.TestCase):
    """I2, I4: an owner's rule enters the ledger only with its check or a live planned step."""

    def mem(self):
        d = tmpdir(self)
        m = os.path.join(d, ".board", "memory")
        shutil.copytree(MEM, m)
        return d, m

    def test_I2_his_rule_with_no_check_is_refused_and_with_a_check_it_is_taken(self):
        _, m = self.mem()
        before = len(led.load_entries(m))
        r = led.observe(m, "R16-like: the orchestrator works around a broken guard", quote="Why are you not listening to rules ?",
                        kind="rule", theme="a new theme for dy1", source="chat")
        self.assertIn("REFUSED", r.get("error", ""))
        self.assertEqual(len(led.load_entries(m)), before, "a refused rule wrote a line")
        r = led.observe(m, "R16-like: the orchestrator works around a broken guard", quote="Why are you not listening to rules ?",
                        kind="rule", theme="a new theme for dy1", source="chat",
                        enforced_by="test:tests/test_dy1_growing_data.py::LedgerRefuses")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(len(led.load_entries(m)), before + 1)

    def test_stress_I2_open_review_blank_refused_a_rewrite_keeps_its_check_a_planned_step_only_when_live(self):
        _, m = self.mem()
        for spec in ("open", "review", "", "  ", "OPEN"):
            r = led.observe(m, "his rule %r" % spec, quote="say it once", kind="rule", theme="dy1 stress", enforced_by=spec)
            self.assertIn("REFUSED", r.get("error", ""), spec)
        self.assertTrue(led.observe(m, "an observation", kind="observation", theme="dy1 obs").get("ok"))
        e = led.observe(m, "first", quote="his words", kind="rule", theme="dy1 rw",
                        enforced_by="refusal:kit/board/post_gate.py#full_auto")
        self.assertTrue(e.get("ok"), e)
        r = led.observe(m, "second", quote="his words again", kind="rule", theme="dy1 rw", refines=e["entry"]["id"])
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(led.check_specs(r["entry"]["enforced_by"]))
        self.assertTrue(led.observe(m, "planned", quote="his words", kind="rule", theme="dy1 planned",
                                    planned="dy1-features-hold-on-growing-real-data-resum").get("ok"))
        a = argparse.Namespace(post="no-such-step", enforced_by="", quote="his words", source="", scope=None, theme="dy1 p2",
                               because="", rejected="", replaces="", refines="", topic="", db=NO_DB)
        with mock.patch.object(kit, "design_steps", return_value={}):
            r = kit.observe_rule(led, m, "planned on a missing step", "rule", a)
        self.assertIn("missing", r.get("error", ""))

    def test_I4_the_real_ledger_grown_through_its_write_keeps_every_live_line_checked(self):
        """I4: his live rules said again and new rules of his with no check: rewritten in place or refused, never a new
        open line; R16, R17 and R18 name their checks."""
        _, m = self.mem()
        rules = [e for e in led.load_entries(m) if e["status"] == "active" and e["kind"] == "rule" and e.get("quote")]
        self.assertTrue({"R16", "R17", "R18"} <= {e["id"] for e in rules})
        for e in rules:
            for _ in range(2):
                r = led.observe(m, e["summary"], quote=e["quote"], kind="rule", theme=e.get("theme", ""), topic=e.get("topic", ""))
                self.assertTrue(r.get("ok") or "REFUSED" in r.get("error", ""), r)
            led.observe(m, e["summary"] + " (said anew)", quote="a new rule of his", kind="rule", theme="dy1 grows %s" % e["id"])
        for e in led.load_entries(m):
            if e["status"] in led.LIVE and e["id"] not in ("F36",):
                self.assertTrue(led.check_specs(e.get("enforced_by")), "%s names no check" % e["id"])

    def test_stress_I4_r16_r17_r18_checks_exist_on_this_checkout(self):
        live = {e["id"]: e for e in led.load_entries(MEM) if e["status"] in led.LIVE}
        for rid in ("R16", "R17", "R18"):
            r = led.check_entry(ROOT, live[rid], run=False)
            self.assertTrue(r["checks"], rid)
            self.assertNotIn("no longer", r["why"], "%s: %s" % (rid, r["why"]))


class LoopCauses(unittest.TestCase):
    """I3, I6: a loop seen twice is a redo cause handed to a step; CL89's goal holds on the real log, and on it doubled."""

    def real(self, times=1):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "review"))
        import g2_goal_tests as g2
        rows, designed = [], []
        d = os.path.join(MEM, "redo")
        for f in sorted(os.listdir(d)):
            if f.endswith(".jsonl"):
                with open(os.path.join(d, f)) as fh:
                    (designed if f == "_designed.jsonl" else rows).extend(json.loads(x) for x in fh if x.strip())
        posts, _ = g2.board_posts()
        return g2, g2.World(redo=rows * times, designed=designed, posts=posts)

    def test_I3_a_loop_row_keeps_its_kind_and_the_kit_counts_it_as_the_goal_does(self):
        row = {"step": "x", "redone": "loop", "fault": "the kit", "kind": "loop: same refusal", "why": ": "}
        self.assertEqual(kit.redo_classify(row), row)
        row2 = {"step": "x", "redone": "loop", "fault": "its own", "kind": "loop: trunk chase",
                "why": "the trunk merged into this branch 3 times in 45 min: merge of the trunk at 11:50"}
        self.assertEqual(kit.redo_classify(row2)["kind"], "loop: trunk chase")
        _, w = self.real()
        cause = lambda r: "%s: %s" % (r.get("fault") or "its own", r.get("kind") or "refused")  # noqa: E731
        goal = {c for c in {cause(r) for r in w.redo if r.get("redone") == "loop"}
                if sum(1 for r in w.redo if cause(r) == c) >= 2}
        self.assertTrue(goal)
        kit_causes = {c["cause"] for c in kit.redo_causes(ROOT) if c["count"] >= 2}
        self.assertLessEqual(goal, kit_causes, "a loop cause the goal counts that the kit does not")

    def test_stress_I3_a_loop_reported_twice_is_handed_to_its_step(self):
        d = tmpdir(self)
        redo = os.path.join(d, ".board", "memory", "redo")
        os.makedirs(redo)
        handed = []
        board = {"ab1-a-step-on-the-board": {"status": "in progress", "title": "a"}}
        with mock.patch.object(kit, "_get_post", side_effect=lambda p, db_path=None: board.get(p)), \
                mock.patch.object(kit, "subtask", side_effect=lambda t, piece, st, db_path=None: handed.append((t, piece)) or {"ok": True}), \
                mock.patch.object(kit, "_redo_dir", side_effect=lambda root=None: redo), \
                mock.patch.object(kit, "_owner_write", return_value={"ok": True, "data": {}}), \
                mock.patch.object(kit, "artifact_here", return_value=False), \
                mock.patch.object(kit, "_redo_off", return_value=False):
            first = kit.loop_report("ab1-a-step-on-the-board", kind="same refusal", why="done refused 3 times", push=None, root=d)
            self.assertFalse(first.get("raised"))
            second = kit.loop_report("ab1-a-step-on-the-board", kind="same refusal", why="done refused 3 times", push=None, root=d)
        self.assertEqual([x.get("post") for x in second.get("raised") or []], ["ab1-a-step-on-the-board"], second)
        self.assertEqual(len(handed), 1)
        self.assertIn("loop: same refusal", handed[0][1])

    def test_I6_goal_cl89_works_on_the_real_log_and_on_it_doubled(self):
        """The real log as it is, then a copy of it doubled: the kit's own raise hands each newly twice-seen cause to a
        step on the live board (nothing made by hand), and CL89's goal holds on what it wrote."""
        g2, w = self.real(1)
        if not w.posts:
            self.skipTest("no board copy in this checkout (.kit/board_data/board.db)")
        self.assertEqual(g2.goal_cl89(w)["verdict"], g2.WORKS, g2.goal_cl89(w))
        d = tmpdir(self)
        redo = os.path.join(d, "redo")
        shutil.copytree(os.path.join(MEM, "redo"), redo)
        for f in os.listdir(redo):
            if f.endswith(".jsonl") and not f.startswith("_"):
                text = open(os.path.join(redo, f)).read()
                open(os.path.join(redo, f), "w").write(text + ("" if text.endswith("\n") else "\n") + text)
        posts = w.posts
        with mock.patch.object(kit, "_redo_dir", side_effect=lambda root=None: redo), \
                mock.patch.object(kit, "_get_post", side_effect=lambda p, db_path=None: posts.get(p)), \
                mock.patch.object(kit, "subtask", return_value={"ok": True}), \
                mock.patch.object(kit, "artifact_here", return_value=False):
            raised = kit.redo_raise(root=d)
        rows, designed = [], []
        for f in sorted(os.listdir(redo)):
            if f.endswith(".jsonl"):
                with open(os.path.join(redo, f)) as fh:
                    (designed if f == "_designed.jsonl" else rows).extend(json.loads(x) for x in fh if x.strip())
        self.assertEqual(len(rows), 2 * len(w.redo))
        r = g2.goal_cl89(g2.World(redo=rows, designed=designed, posts=posts))
        self.assertEqual(r["verdict"], g2.WORKS, (raised, r))

    def test_stress_I6_the_four_red_goal_tests_pass_on_the_real_data(self):
        """I6 [goal]: lr1 I3, em2 I1, red-em2 I1 and g2f-cl89 I5, as main runs them."""
        names = ["tests.test_lr1_lean_resume.OnTheLiveBoard.test_I3_size_bar_the_train_part_of_resume_on_the_live_board_is_under_20_kb",
                 "tests.test_em2_ledger_checks.I1Themes.test_I1_each_repeated_theme_one_live_entry_with_a_check",
                 "tests.test_red_em2_behind_trunk.BehindTheTrunk.test_I1_a_behind_the_trunk_refusal_adds_no_ledger_line",
                 "tests.test_g2f_cl89_redo_board.I5.test_I5_goal_cl89_works_on_the_real_log"]
        r = subprocess.run([sys.executable, "-m", "unittest"] + names, cwd=ROOT, capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
