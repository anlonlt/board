"""LR2: the learner subagent runs only on what kit code flags, and turns each flag into a fix item.

The owner, chat 2026-12-12: "when will the learner subagent run?" and "Why are all these being missed?" (context
comments under LR2's post: a promised job with no step is an orphan, named at the top of resume; RS1's audit).
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import learner as L  # noqa: E402

NOW = "2026-12-12T14:00:00Z"


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def rs1_like(**more):
    """RS1 as it landed on 12-12: intent null, 0 of 7 pieces done."""
    p = {"part": "RS1", "train": "know", "title": "Role stages", "status": "complete: landed at e0a9a2b1a",
         "landed": "e0a9a2b1a", "landed_at": "2026-12-12T12:49:24Z", "intent": None, "task": "stages as tasks",
         "subtasks": [{"n": i, "status": "open", "title": "piece %d" % i} for i in range(1, 8)]}
    p.update(more)
    return p


def good(**more):
    p = {"part": "GD1", "train": "know", "title": "Good step", "status": "complete: landed at abc1234",
         "landed": "abc1234", "landed_at": "2026-12-11T10:00:00Z", "intent": "goal: x\n- I1: y",
         "subtasks": [{"n": 1, "status": "done", "title": "a"}, {"n": 2, "status": "open", "title": "b"},
                      {"n": 3, "status": "done", "title": "c"}]}
    p.update(more)
    return p


def open_job(part="ST2", **more):
    p = {"part": part, "train": "know", "title": "Substeps as tasks", "status": "in progress", "subtasks": []}
    p.update(more)
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.md = tempfile.mkdtemp(prefix="lr2-md-")
        self.items, self.comments_written, self.steps, self.proposed = [], [], [], []

    def writers(self):
        return dict(add_item=lambda post, title: self.items.append((post, title)) or {"ok": True},
                    new_step=lambda train, part, title, task, sources: self.steps.append((train, part, title)) or
                    {"post": "%s-new" % part.lower()},
                    write_comment=lambda cid, data: self.comments_written.append((cid, data)),
                    propose=lambda ch: self.proposed.append(ch) or {"ok": True, "proposed": ["G9"]})

    def report(self, flag, fix=None, kind="stage"):
        return {"flag": flag, "why_missed": "success was judged by words in the brief, not by what a fresh session does",
                "evidence": ["intent null at landing 2026-12-12T12:49", "tests only check substep words appear"],
                "change": {"kind": kind, "target": "Survey: intent" if kind != "principle" else "T4",
                           "wording": "the intent names what a fresh session does, and the real run reads its task list"},
                "fix": fix or {"post": "st2"}, "item": "Prove substeps on a fresh session's task list"}


class Flags(Base):
    def test_I1_rs1_is_flagged_by_code_and_resume_prints_the_agent_call(self):
        posts = {"rs1": rs1_like(), "gd1": good(), "st2": open_job()}
        fl = L.flags(self.md, posts, {}, redo=[])
        self.assertEqual([f["id"] for f in fl], ["miss:rs1"])
        self.assertIn("no intent", fl[0]["why"])
        self.assertIn("7 of 7 pieces", fl[0]["why"])
        lines = L.brief_lines(self.md, posts, {}, redo=[])
        self.assertEqual(len(lines), 1)
        self.assertIn("`kit-learner`", lines[0])
        self.assertIn("python3 -I .kit/kit.py learn run", lines[0])
        self.assertIn("miss:rs1", lines[0])

    def test_stress_I1_old_land_and_question_posts_are_not_flagged(self):
        posts = {"old": rs1_like(landed_at="2026-12-01T00:00:00Z"),               # before the learner's start
                 "land-cleanup-x": rs1_like(part="LAND"),                         # a land record, not a step
                 "q-why": rs1_like(kind="question"),
                 "noland": rs1_like(status="in progress", landed_at=""),          # not landed
                 "one": good(intent=None, landed_at="2026-12-11T00:00:00Z", status="complete", part="ONE"),
                 "half": good(part="HF1", subtasks=[{"status": "open"}, {"status": "done"}, {"status": "open"},
                                                    {"status": "done"}])}           # 2 of 4: not more than half
        ids = [f["id"] for f in L.flags(self.md, posts, {}, redo=[])]
        self.assertEqual(ids, ["miss:one"])                                       # only the one with no intent

    def test_I2_a_repeat_cause_is_flagged_once_and_not_after_its_report(self):
        redo = [{"cause": "its own: check", "count": 3, "steps": ["gd1"], "last": "2026-12-11T09:00:00Z", "design": ""},
                {"cause": "its own: map", "count": 1, "steps": ["gd1"], "last": "2026-12-11T09:00:00Z", "design": ""}]
        posts = {"gd1": good(), "st2": open_job()}
        fl = L.flags(self.md, posts, {}, redo=redo)
        self.assertEqual([f["id"] for f in fl], ["repeat:its-own-check"])
        res = L.apply_report(self.md, self.report("repeat:its-own-check"), posts, {}, redo=redo, now=NOW, **self.writers())
        self.assertTrue(res["ok"], res)
        self.assertEqual(L.flags(self.md, posts, {}, redo=redo), [])

    def test_stress_I2_a_cause_already_handed_to_its_step_is_not_relearned(self):
        redo = [{"cause": "its own: check", "count": 8, "steps": ["gd1"], "last": "2026-12-11T09:00:00Z",
                 "design": "rd-check"},
                {"cause": "its own: old", "count": 4, "steps": ["gd1"], "last": "2026-12-01T09:00:00Z", "design": ""}]
        self.assertEqual(L.flags(self.md, {"gd1": good()}, {}, redo=redo), [])

    def test_I3_the_owners_word_after_landing_is_a_correction(self):
        posts = {"gd1": good(), "st2": open_job()}
        cs = {"c1": {"post_id": "gd1", "from": "owner", "created_at": "2026-12-11T12:00:00Z", "text": "this is wrong"},
              "c2": {"post_id": "gd1", "from": "orchestrator", "kind": "context", "created_at": "2026-12-11T13:00:00Z",
                     "text": "Context from the owner (chat): it never ran"}}
        ids = [f["id"] for f in L.flags(self.md, posts, cs, redo=[])]
        self.assertEqual(sorted(ids), ["correction:c1", "correction:c2"])

    def test_stress_I3_words_before_landing_or_not_his_are_no_correction(self):
        posts = {"gd1": good()}
        cs = {"c1": {"post_id": "gd1", "from": "owner", "created_at": "2026-12-11T09:00:00Z", "text": "before"},
              "c2": {"post_id": "gd1", "from": "orchestrator", "created_at": "2026-12-11T12:00:00Z", "text": "the owner said"},
              "c3": {"post_id": "nopost", "from": "owner", "created_at": "2026-12-11T12:00:00Z", "text": "x"}}
        self.assertEqual(L.flags(self.md, posts, cs, redo=[]), [])

    def test_I7_a_miss_with_no_trace_is_filed_by_hand(self):
        posts = {"gd1": good(), "st2": open_job()}
        self.assertEqual(L.flags(self.md, posts, {}, redo=[]), [])
        res = L.file_flag(self.md, "gd1", "its tests read words, not a fresh session", now=NOW)
        self.assertTrue(res["ok"])
        self.assertEqual([f["post"] for f in L.flags(self.md, posts, {}, redo=[])], ["gd1"])
        self.assertFalse(L.file_flag(self.md, "gd1", "")["ok"])                  # a flag says what was missed


class Orphans(Base):
    def test_I4_promised_work_with_no_step_is_named_until_closed(self):
        posts = {"ds1": good(part="DS1", body="### Not done from the comments\n- LF2: one file per entry\n"
                             "- The planning subagent: pillars at each Done\n### Other\n- not this"),
                 "lf2": open_job(part="LF2"),
                 "q-old": {"kind": "question", "status": "open", "created_at": "2026-12-11T04:00:00Z", "deadline": "24h"},
                 "q-new": {"kind": "question", "status": "open", "created_at": "2026-12-12T04:00:00Z", "deadline": "2026-12-15"}}
        o = L.orphans(self.md, posts, now=NOW)
        self.assertEqual(sorted(x["id"] for x in o), ["orphan:ds1:body:2", "orphan:q-old"])
        self.assertIn("planning subagent", [x for x in o if x["post"] == "ds1"][0]["why"])
        lines = L.orphan_lines(self.md, posts, now=NOW)
        self.assertEqual(len(lines), 2)
        self.assertIn("kit.py learn close orphan:q-old", "\n".join(lines))
        L.close(self.md, "orphan:q-old", "planned as step QO1", now=NOW)
        self.assertEqual([x["id"] for x in L.orphans(self.md, posts, now=NOW)], ["orphan:ds1:body:2"])

    def test_stress_I4_a_question_a_step_names_or_closed_is_no_orphan(self):
        posts = {"q-a": {"kind": "question", "status": "open", "created_at": "2026-12-01T00:00:00Z",
                         "deadline": "2026-12-02T00:00:00Z"},
                 "q-b": {"kind": "question", "status": "closed", "column": "done", "created_at": "2026-12-01T00:00:00Z",
                         "deadline": "2026-12-02T00:00:00Z"},
                 "q-c": {"kind": "question", "status": "open", "removed": True, "deadline": "2026-12-02"},
                 "q-d": {"kind": "question", "status": "open", "deadline": "soon"},
                 "st2": open_job(sources=["q-a"])}
        self.assertEqual(L.orphans(self.md, posts, now=NOW), [])


class Run(Base):
    def test_I5_no_flag_no_agent_line_and_no_run(self):
        posts = {"gd1": good(), "st2": open_job()}
        self.assertEqual(L.brief_lines(self.md, posts, {}, redo=[]), [])
        out = tempfile.mkdtemp()
        lines, rc = L.run_lines(self.md, posts, {}, out, redo=[])
        self.assertEqual((lines, rc), (["learn: nothing flagged"], 3))
        self.assertFalse(os.path.exists(os.path.join(out, "brief.md")))           # nothing written: no run

    def test_stress_I5_every_flag_closed_means_no_run_again(self):
        posts = {"rs1": rs1_like(), "st2": open_job()}
        self.assertEqual(len(L.brief_lines(self.md, posts, {}, redo=[])), 1)
        L.close(self.md, "miss:rs1", "audited by hand", now=NOW)
        self.assertEqual(L.brief_lines(self.md, posts, {}, redo=[]), [])
        self.assertEqual(L.run_lines(self.md, posts, {}, tempfile.mkdtemp(), redo=[])[1], 3)

    def test_I6_a_report_opens_the_fix_item_keeps_the_probe_and_closes_the_flag(self):
        posts = {"rs1": rs1_like(), "st2": open_job()}
        cs = {"a1": {"post_id": "lr2", "from": "orchestrator", "text": "RS1 audit (orchestrator 17): intent was null"}}
        out = tempfile.mkdtemp()
        lines, rc = L.run_lines(self.md, posts, cs, out, redo=[], stages={"Survey": ("intent",)},
                                timeline_for=lambda f: ["- 2026-12-12T03:56 391c2b265 RS1: stages"])
        self.assertEqual(rc, 0)
        b = _read(os.path.join(out, "brief.md"))
        for want in ("miss:rs1", "## Its intent", "null", "- st2: Substeps as tasks", "RS1 audit", "391c2b265",
                     "- Survey: intent", "## Write"):
            self.assertIn(want, b)
        res = L.apply_report(self.md, self.report("miss:rs1"), posts, cs, model="haiku", now=NOW, redo=[], **self.writers())
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.items, [("st2", "Prove substeps on a fresh session's task list (learner)")])
        long = dict(self.report("miss:rs1"), item="y" * 110)
        L.close(self.md, "x", "x")
        self.assertLessEqual(len(L.validate(long, {"id": "miss:rs1", "post": "rs1"}, posts) and "x" * 999
                                 or "%s (learner)" % long["item"]), 120)
        cid, data = self.comments_written[0]
        self.assertEqual(data["post_id"], "st2")
        self.assertIn("success was judged by words", data["text"])
        self.assertEqual([p["target"] for p in L.probes(self.md)], ["Survey: intent"])  # IT1 reads it
        self.assertTrue(os.path.isfile(os.path.join(self.md, "learn", "reports", cid + ".json")))
        self.assertEqual(L.flags(self.md, posts, cs, redo=[]), [])

    def test_stress_I6_a_bad_report_writes_nothing_and_the_flag_stays(self):
        posts = {"rs1": rs1_like(), "st2": open_job(), "other": open_job(part="OT1", train="web")}
        bad = [dict(self.report("miss:rs1"), fix={"post": "other"}),                # another train's job (R31)
               dict(self.report("miss:rs1"), fix={"new_step": {"part": "NW1", "title": "x"}}),  # a job is open
               dict(self.report("miss:rs1"), why_missed="short"),
               dict(self.report("miss:rs1"), change={"kind": "edit", "target": "x", "wording": "y"}),
               dict(self.report("miss:rs1"), item="x" * 111),
               dict(self.report("miss:nope"))]
        for data in bad:
            res = L.apply_report(self.md, data, posts, {}, now=NOW, redo=[], **self.writers())
            self.assertFalse(res["ok"], data)
        self.assertEqual((self.items, self.comments_written, self.steps), ([], [], []))
        self.assertEqual([f["id"] for f in L.flags(self.md, posts, {}, redo=[])], ["miss:rs1"])

    def test_I6_no_open_job_on_the_train_plans_a_step_and_a_principle_goes_to_the_owner(self):
        posts = {"rs1": rs1_like()}
        res = L.apply_report(self.md, self.report("miss:rs1", fix={"new_step": {"part": "FX1", "title": "Fix it"}},
                                                  kind="principle"), posts, {}, now=NOW, redo=[], **self.writers())
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.steps, [("know", "FX1", "Fix it")])
        self.assertEqual(self.proposed[0][0]["change"], "reword")                    # waits on his keep or veto
        self.assertEqual(L.probes(self.md), [])


def _db(path, posts, comments):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, version INTEGER, data TEXT, updated_at TEXT)")
    for coll, rows in (("posts", posts), ("comments", comments)):
        for k, v in rows.items():
            c.execute("INSERT INTO docs VALUES (?,?,1,?,?)", (coll, k, json.dumps(v), NOW))
    c.commit()
    c.close()


class CrossEntry(unittest.TestCase):
    def test_I1_cross_entry_kit_learn_run_from_the_command_line(self):
        """[cross-entry] scripts/kit.py learn run, through cli.py and cli_main.py, on a board file."""
        d = tempfile.mkdtemp(prefix="lr2-db-")
        db = os.path.join(d, "board.db")
        _db(db, {"zz9-rs1-like": rs1_like(part="ZZ9", landed_at="2026-12-12T23:59:00Z"), "st2x": open_job(part="SX9")}, {})
        out = os.path.join(d, "out")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "learn", "run", "--db", db,
                            "--out", out], capture_output=True, text=True, timeout=120, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("learn: flag miss:zz9-rs1-like", r.stdout)
        self.assertIn("learn report --file", r.stdout)
        self.assertIn("- st2x: Substeps as tasks", _read(os.path.join(out, "brief.md")))


class RealBoard(unittest.TestCase):
    def test_I8_the_live_board_flags_rs1(self):
        """[goal] the live board copy (when this checkout has one): RS1 is flagged, or closed by its learner report."""
        db = os.path.join(ROOT, ".kit", "board_data", "board.db")
        if not os.path.isfile(db):
            self.skipTest("no board copy here")
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        posts = {k: json.loads(v) for k, v in c.execute("SELECT doc_id, data FROM docs WHERE collection='posts'")}
        c.close()
        if "rs1-role-stages-fixed-substeps-as-tasks-for" not in posts:
            self.skipTest("RS1 is not on this board")
        md = os.path.join(ROOT, ".board", "memory")
        fid = "miss:rs1-role-stages-fixed-substeps-as-tasks-for"
        live = fid in [f["id"] for f in L.flags(md, posts, {}, redo=[])]
        self.assertTrue(live or fid in L.closed_ids(md))
        self.assertIn(fid, [f["id"] for f in L.flags(tempfile.mkdtemp(), posts, {}, redo=[])])


if __name__ == "__main__":
    unittest.main()
