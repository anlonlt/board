"""LS4: a part's session mapped stage by stage (scripts/part_stages.py, which changes nothing).

The owner, 2026-12-05: "would it be possible to try and map out every part of a part's conversation to see in what
sequence every hook should happen? Like, at what turn is that possible?" Each test is named for its case of the LS4
intent; I6 reads the live board's resume for this step."""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    import part_stages as ps  # noqa: E402
except ImportError:                                  # under breaks (revert): each test runs and fails, none is lost
    class _Missing:
        def __getattr__(self, name):
            raise AssertionError("scripts/part_stages.py is missing: no stage map (%s)" % name)
    ps = _Missing()

POST = "ls4-map-a-part-s-session-stage-by-stage-whic"

SAMPLE = """# Resume: part X (post `x`)
status in progress

## Where to work
Repo r, branch b.

## The task
The owner said a thing.

## How you work
0. **Rules first** text
1. **Context, not a summary** text
1a. **The map** text
2. **Turn 1** text
2a. **Reflect** text text text text
2b. **What he asked** text
2c. **Checkpoints** text
2d. **Your branch** text
3. **Your result is one file:** text
3b. **Confirm the map** text
3c. **Update the module** text
4. **Done:** text
5. **Then stay available:** text

## Your post now
- nothing

## Where you report
- orchestrator

## Its pieces (0 of 5 done)
- [ ] 1

## Your train t (1 of 7 done)
- goal

## Your tests
- run them
"""


class Hooks(unittest.TestCase):
    def test_I1_every_hook_in_the_table_has_a_role_in_the_map(self):
        rows = ps.hooks()
        self.assertGreaterEqual(len(rows), 20)          # Phase 2 merges hooks: 26 rows after P2.4 (37 after P2.3, 40 before P2.1)
        self.assertEqual(ps.unmapped(rows), [])
        self.assertIn("kit_session_start.py", {f for _e, f, _o, _g in rows})

    def test_stress_I1_a_hook_added_to_the_table_without_a_map_line_is_caught(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, ".kit"))
        with open(os.path.join(ROOT, ".kit", "hook.py"), encoding="utf-8") as fh:
            src = fh.read()
        src = src.replace("TABLE = [\n", 'TABLE = [\n    ("Stop", "kit_new_thing.py", {"web": ANY}, PLAIN, 50),\n', 1)
        with open(os.path.join(tmp, ".kit", "hook.py"), "w", encoding="utf-8") as fh:
            fh.write(src)
        self.assertEqual(ps.unmapped(ps.hooks(tmp)), ["kit_new_thing.py"])


class Stage(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.run_dir = os.path.join(self.root, ".kit", "run")
        for d in ("brief", "form", "read"):
            os.makedirs(os.path.join(self.run_dir, d))

    def touch(self, *parts, data=""):
        with open(os.path.join(self.run_dir, *parts), "w", encoding="utf-8") as fh:
            fh.write(data)

    def test_I2_each_file_the_kit_writes_moves_the_session_one_stage_on(self):
        post = {"id": "p"}
        self.assertEqual(ps.stage_of(self.root, "s", post), "S0")
        self.touch("brief", "s", data="2026-12-05T00:00:00Z")
        self.assertEqual(ps.stage_of(self.root, "s", post), "S1")
        self.touch("form", "p.md")
        self.assertEqual(ps.stage_of(self.root, "s", post), "S2")
        self.touch("read", "train.json", data=json.dumps({"session": "s"}))
        self.assertEqual(ps.stage_of(self.root, "s", post), "S2")          # the map not read yet
        self.touch("read", "map.json", data=json.dumps({"session": "s"}))
        self.assertEqual(ps.stage_of(self.root, "s", post), "S3")
        post["intent"] = {"at": "2026-12-05T00:01:00Z"}
        self.assertIn(ps.stage_of(self.root, "s", post), ("S4", "S5"))
        post["done_at"] = "2026-12-05T01:00:00Z"
        self.assertEqual(ps.stage_of(self.root, "s", post), "S6")
        post["reported_at"] = "2026-12-05T01:01:00Z"
        self.assertEqual(ps.stage_of(self.root, "s", post), "S7")

    def test_stress_I2_out_of_order_files_name_the_earliest_stage_left(self):
        self.touch("brief", "s")
        self.touch("form", "p.md")
        # another session read the train and the map; a done_at with no intent (a hand-edited post)
        self.touch("read", "train.json", data=json.dumps({"session": "other"}))
        self.touch("read", "map.json", data="not json")
        post = {"id": "p", "done_at": "2026-12-05T01:00:00Z", "intent": "a string, not a dict"}
        self.assertEqual(ps.stage_of(self.root, "s", post), "S2")
        self.touch("read", "train.json", data=json.dumps({"session": "s"}))
        self.touch("read", "map.json", data=json.dumps({"session": "s"}))
        self.assertEqual(ps.stage_of(self.root, "s", post), "S3")         # done_at never skips the intent


class Gate(unittest.TestCase):
    """I7 (asked orch8-ls4-scope-0215): "ensure that no part ever skips a step of its process"."""

    def test_I7_each_skip_seen_in_real_parts_is_refused_with_the_missing_proof(self):
        # IA1, LG3: intent before the train and the map were read
        self.assertIn("train and map", ps.gate("S2", "python3 -I .kit/kit.py intent p"))
        # code before the intent
        self.assertIn("intent", ps.gate("S3", "git commit -m wip"))
        self.assertIsNotNone(ps.gate("S3", "Edit"))
        # done before a commit; the Done message and end_session before done OK
        self.assertIn("commit", ps.gate("S4", "python3 -I .kit/kit.py done p"))
        self.assertIn("done said OK", ps.gate("S5", "python3 -I .kit/end_session.py"))
        self.assertIsNotNone(ps.gate("S5", "send_message Done. Check post p."))
        # in order, nothing is refused
        for cur, cmd in [("S1", "kit.py form p"), ("S2", "kit.py train t"), ("S3", "kit.py intent p"),
                         ("S4", "git commit -m x"), ("S5", "kit.py done p"), ("S6", "end_session.py")]:
            self.assertIsNone(ps.gate(cur, cmd), (cur, cmd))

    def test_stress_I7_a_jump_over_several_stages_names_every_missing_proof_and_reads_stay_free(self):
        r = ps.gate("S1", "python3 -I .kit/end_session.py")
        for s in ("S1", "S2", "S3", "S4", "S5"):
            self.assertIn(ps.PROOF[s], r)
        # reading code, running tests, the board's own reads and the map check's sibling `map <domain>` reads
        for cmd in ("cat scripts/kit.py", "python3 scripts/run_all_tests.py", "git log --oneline", "Read"):
            self.assertIsNone(ps.gate("S0", cmd), cmd)
        self.assertEqual(ps.stage_of_command("kit.py map --check part-lifecycle"), "S5")
        self.assertEqual(ps.stage_of_command("kit.py map part-lifecycle"), "S2")


class Roles(unittest.TestCase):
    """I8/I9 (asked orch8-ls4-scope-0215): "see to what extent that same process could happen for an orchestrator, or a
    runner, etc." and "list every step a part has skipped before"."""

    def test_I8_every_role_has_ordered_stages_each_with_its_proof_and_gate(self):
        self.assertEqual(set(ps.ROLE_STAGES), {"part", "orchestrator", "review", "runner", "clerk"})
        for role, rows in ps.ROLE_STAGES.items():
            self.assertGreaterEqual(len(rows), 6, role)
        bad, text_only = ps.role_gaps()
        self.assertEqual(bad, [])
        self.assertGreaterEqual(text_only["orchestrator"], 4)   # the stages no code gates today are counted, not hidden
        self.assertEqual([s for s, _p, _g in ps.ROLE_STAGES["part"]], ps.STAGE_IDS)

    def test_stress_I8_a_stage_with_no_proof_or_no_gate_is_reported(self):
        roles = {"runner": [("arm", "", "text only"), ("pull", "files", ""), ("ok", "x", "text only, partly")]}
        bad, text_only = ps.role_gaps(roles)
        self.assertEqual(bad, [("runner", "arm"), ("runner", "pull")])
        self.assertEqual(text_only["runner"], 2)

    def test_I9_every_recorded_skip_sits_in_a_stage_of_its_role(self):
        self.assertEqual(ps.skip_problems(), [])
        self.assertGreaterEqual(len(ps.SKIPS), 30)
        self.assertEqual({r for r, *_ in ps.SKIPS} - set(ps.ROLE_STAGES), set())
        # the skips no code gates today are named, so the build can start from them
        ungated = [s for s in ps.SKIPS if "text only" in s[4]]
        self.assertGreaterEqual(len(ungated), 5)

    def test_stress_I9_a_skip_in_a_stage_its_role_does_not_have_is_caught(self):
        odd = [("part", "S9", "x", 1, "text only"), ("clerk", "launch", "y", 1, "text only"),
               ("ghost", "S1", "z", 1, "text only")]
        self.assertEqual(len(ps.skip_problems(odd)), 3)


class IntentGate(unittest.TestCase):
    """I10 (asked orch8-intent-gap-0330): the intent stage let cases shrink to the instance (DY1, EM5)."""

    def test_I10_the_real_dy1_and_em5_intents_are_refused_and_a_counted_goal_passes(self):
        dy1 = "- I6 [goal]: the four red goal tests pass on the live board\n- I2: resume fits its budget"
        em5 = ("- I8 [goal]: one rule per topic on the real ledger\n"
               "- I5: two differently-worded rules on one topic | not covered: needs judgment")
        self.assertTrue(any("does not count the whole set" in r for r in ps.intent_gaps(dy1)))
        r = ps.intent_gaps(em5)
        self.assertTrue(any("does not count" in x for x in r) and any("names no step" in x for x in r), r)
        ok = ("- I6 [goal]: every test that reads live data (23 of 23) adjusts to the data as it grows\n"
              "- I5: judged contradictions | not covered: step BT1 covers it")
        self.assertEqual(ps.intent_gaps(ok), [])

    def test_stress_I10_a_goal_tag_in_another_case_or_a_count_of_the_instance_is_not_enough(self):
        # [goal] quoted inside another case is not a goal case; "the 4 red tests" counts the instance, not the set
        self.assertIn("no [goal] case", ps.intent_gaps("- I10: the [goal] case must count\n- I2: x"))
        self.assertTrue(ps.intent_gaps("- I6 [goal]: the 4 red tests pass"))
        self.assertTrue(ps.intent_gaps("- I1 [goal]: all of them | not covered: later"))
        # this step's own intent passes its own rule
        path = os.path.join(ROOT, ".kit", "run", "form", POST + ".md")
        form = ""
        if os.path.isfile(path):                 # the form lives in the part's own clone only
            with open(path, encoding="utf-8") as fh:
                form = fh.read()
        if "## intent" in form:
            self.assertEqual(ps.intent_gaps(form.split("## intent", 1)[1].split("\n## ", 1)[0]), [])


class Slice(unittest.TestCase):
    def test_I3_every_section_and_how_item_belongs_to_one_stage(self):
        sl = ps.slice_resume(SAMPLE)
        self.assertEqual(sl["orphans"], [])
        self.assertEqual(sum(sl["stages"].values()), sum(
            len(v) if isinstance(v, str) else v for v in ps.sections(SAMPLE).values()))
        items = [i for s in ps.STAGES for i in s[4]]
        self.assertEqual(len(items), len(set(items)))                         # no item in two stages
        # the web brief's items, plus 6 (heavy commands through the device) that the computer's brief adds
        self.assertEqual(set(items), {"0", "1", "1a", "2", "2a", "2b", "2c", "2d", "3", "3b", "3c", "4", "5", "6"})

    def test_stress_I3_a_new_section_or_item_resume_grows_is_reported_not_dropped(self):
        grown = SAMPLE.replace("5. **Then stay available:**", "7. **A new rule** text\n5. **Then stay available:**")
        grown += "\n## A section nobody planned\n- text\n"
        sl = ps.slice_resume(grown)
        self.assertIn("how:7", sl["orphans"])
        self.assertIn("A section nobody planned", sl["orphans"])

    def test_I4_the_first_stage_alone_is_at_most_a_third_of_a_full_resume(self):
        with open(os.path.join(ROOT, "tests", "data", "ls4_resume_part.txt"), encoding="utf-8") as fh:
            text = fh.read()
        sl = ps.slice_resume(text)
        first = sl["stages"]["S0"] + sl["stages"]["S1"]
        self.assertGreater(sl["total"], 15000)
        self.assertLessEqual(first * 3, sl["total"])

    def test_stress_I4_a_resume_with_only_the_how_block_still_splits(self):
        how = SAMPLE.split("## How you work")[1].split("\n## ")[0]
        sl = ps.slice_resume("## How you work" + how)
        self.assertEqual(sl["orphans"], [])
        self.assertGreater(sl["stages"]["S3"], 0)
        self.assertGreater(sl["stages"]["S6"], 0)


class Agy(unittest.TestCase):
    def test_I5_agy_has_a_stage_carrier_other_than_posttooluse(self):
        rows = ps.hooks()
        self.assertGreaterEqual(len(ps.agy_carriers(rows)), 3)
        self.assertNotIn("agy", {r for ev, _f, on, _g in rows if ev == "PostToolUseFailure" for r in on})

    def test_stress_I5_a_table_without_postinvocation_leaves_agy_with_no_carrier(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, ".kit"))
        with open(os.path.join(ROOT, ".kit", "hook.py"), encoding="utf-8") as fh:
            src = "".join(ln for ln in fh.read().splitlines(True) if '("PostInvocation"' not in ln)
        with open(os.path.join(tmp, ".kit", "hook.py"), "w", encoding="utf-8") as fh:
            fh.write(src)
        self.assertEqual(ps.agy_carriers(ps.hooks(tmp)), [])
        self.assertGreaterEqual(len(ps.hooks(tmp)), 20)       # P2.4: 26 rows less PostInvocation; the rest of the table still reads


class Real(unittest.TestCase):
    def test_I6_goal_the_live_resume_for_this_step_splits_with_no_orphan(self):
        text = ps.real_resume(POST)
        if "## How you work" not in text:
            self.skipTest("no board copy in this clone (resume printed no part brief)")
        sl = ps.slice_resume(text)
        self.assertEqual(sl["orphans"], [], sl["orphans"])
        first = sl["stages"]["S0"] + sl["stages"]["S1"]
        self.assertLess(first, sl["total"] / 2)
        for sid in ("S2", "S3", "S4", "S6"):
            self.assertGreater(sl["stages"][sid], 0, sid)

    def test_I6_every_state_section_the_kit_can_print_for_a_part_is_claimed(self):
        # resume prints some sections only on some board states (orchestrator 8, 2026-12-05: I6 red on main when the
        # step's branch was brought in): every such title in the kit's source belongs to a stage, whatever the state
        import re
        with open(os.path.join(ROOT, "scripts", "kit.py"), encoding="utf-8") as fh:
            src = fh.read()
        titles = set(re.findall(r"[\"'](## (?:FIRST|First|Your step|Started from your step|This step names)[^\"'%(]*)", src))
        self.assertGreaterEqual(len(titles), 5)
        for t in titles:
            sl = ps.slice_resume(t + "\n- a line\n")
            self.assertEqual(sl["orphans"], [], t)

    def test_stress_I6_a_section_the_live_resume_grows_is_caught_not_counted_in_a_stage(self):
        # what happened while LS4 ran: main added "Waiting on the owner, on this train" to resume; the live test caught it
        text = ps.real_resume(POST)
        if "## How you work" not in text:
            self.skipTest("no board copy in this clone (resume printed no part brief)")
        grown = text + "\n## A section main adds tomorrow\n- a line every part now reads\n"
        sl = ps.slice_resume(grown)
        self.assertEqual(sl["orphans"], ["A section main adds tomorrow"])
        before = ps.slice_resume(text)["stages"]
        for sid in ps.STAGE_IDS:                 # the last section gains the joining newline, nothing else moves
            self.assertLessEqual(abs(sl["stages"][sid] - before[sid]), 1, sid)


if __name__ == "__main__":
    unittest.main()
