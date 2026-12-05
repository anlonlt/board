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
import part_stages as ps  # noqa: E402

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
        self.assertGreaterEqual(len(rows), 40)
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


class Slice(unittest.TestCase):
    def test_I3_every_section_and_how_item_belongs_to_one_stage(self):
        sl = ps.slice_resume(SAMPLE)
        self.assertEqual(sl["orphans"], [])
        self.assertEqual(sum(sl["stages"].values()), sum(
            len(v) if isinstance(v, str) else v for v in ps.sections(SAMPLE).values()))
        items = [i for s in ps.STAGES for i in s[4]]
        self.assertEqual(len(items), len(set(items)))                         # no item in two stages
        self.assertEqual(set(items), {"0", "1", "1a", "2", "2a", "2b", "2c", "2d", "3", "3b", "3c", "4", "5"})

    def test_stress_I3_a_new_section_or_item_resume_grows_is_reported_not_dropped(self):
        grown = SAMPLE.replace("5. **Then stay available:**", "6. **A new rule** text\n5. **Then stay available:**")
        grown += "\n## A section nobody planned\n- text\n"
        sl = ps.slice_resume(grown)
        self.assertIn("how:6", sl["orphans"])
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


if __name__ == "__main__":
    unittest.main()
