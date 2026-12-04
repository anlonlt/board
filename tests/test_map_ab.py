"""MAP2: the blind A/B harness (scripts/map_ab.py). Tests named for the intent cases I1-I5."""
import json
import os
import random
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import map_ab  # noqa: E402

ARMS = ["map", "nomap"]


def fake_runner(answers_by_arm_hint):
    """A stand-in for a fresh session: answers from the prompt's arm hint, with metrics."""
    def runner(prompt, cwd, model, max_turns, timeout):
        arm = "nomap" if "Do not look for or build a map" in prompt else "map"
        q = prompt.split("Question: ", 1)[1] if "Question: " in prompt else prompt.split("Task: ", 1)[1]
        ans, tok, touched = answers_by_arm_hint(arm, q)
        return {"answer": ans, "tokens": tok, "tool_calls": 3 if arm == "map" else 9, "seconds": 10.0,
                "cost_usd": 0.01, "error": None, "touched": touched}
    return runner


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="map_ab_test_")
        self.key, _ = map_ab.load_key(map_ab.DEFAULT_KEY)
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        # no real project copy in tests: an empty folder stands in
        self._wd = map_ab.workdir_for
        map_ab.workdir_for = lambda arm, src=ROOT: tempfile.mkdtemp(prefix="map_ab_wd_")
        self.addCleanup(setattr, map_ab, "workdir_for", self._wd)

    def right_answer(self, qtext):
        """An answer the key accepts, built from the key itself."""
        q = next(q for q in self.key["questions"] if q["text"].strip() == qtext.strip())
        parts = {"q1": "scripts/kit_map.py, function flow", "q2": "kit/board/board_server.py",
                 "q3": "python3 scripts/kit.py map flow",
                 "q4": "install.py test_board_local.py kit_artifact_sync.py test_install.py "
                       "test_arena_out_of_box.py test_embed_mode.py test_seen_marks.py test_welcome.py",
                 "q5": "docs/prompts/cl57-the-board-s-flowchart-draws-the-post-s-g.md kit/board/BOARD.template.md "
                       "tests/fixtures/cl36_post_body.md",
                 "q6": "kit/board/board.template.html install.py kit/board/board_server.py kit/board/shim.js "
                       "kit/ledger.py scripts/kit.py scripts/kit_map.py scripts/usage.py"}
        return "ANSWER: " + parts[q["id"]]


class TestI1Blind(Base):
    def test_I1_labels_are_balanced_and_the_grader_sees_no_arm(self):
        map_ab.plan(self.d, seed=7)
        sealed = json.load(open(os.path.join(self.d, "seal.json")))
        seal = sealed["seal"]
        on_x = sum(1 for m in seal.values() if m["X"] == "map")
        self.assertEqual(on_x, len(seal) // 2)
        pl = json.load(open(os.path.join(self.d, "plan.json")))
        blob = json.dumps(pl)
        self.assertNotIn("nomap", blob)
        self.assertNotIn('"map"', blob)
        map_ab.run(self.d, runner=fake_runner(lambda arm, q: ("ANSWER: ?", 100, [])))
        for f in os.listdir(os.path.join(self.d, "answers")):
            rec = json.load(open(os.path.join(self.d, "answers", f)))
            self.assertFalse(set(rec) & set(map_ab.ARM_LEAK_FIELDS), rec)
            self.assertIn(rec["label"], ("X", "Y"))

    def test_I1_unshuffled_labels_are_refused(self):
        qids = [q["id"] for q in self.key["questions"]]
        unshuffled = {q: {"X": "map", "Y": "nomap"} for q in qids}
        with self.assertRaisesRegex(map_ab.Refused, "unshuffled"):
            map_ab.check_seal(unshuffled, ARMS)

    def test_stress_I1_every_seed_draws_a_seal_that_passes_and_varies(self):
        qids = [q["id"] for q in self.key["questions"]]
        seen = set()
        for seed in range(200):
            s = map_ab.make_seal(qids, ARMS, random.Random(seed))
            map_ab.check_seal(s, ARMS)
            seen.add(tuple(s[q]["X"] for q in qids))
        self.assertGreater(len(seen), 10)
        # odd counts too
        for seed in range(50):
            map_ab.check_seal(map_ab.make_seal(qids[:5], ARMS, random.Random(seed)), ARMS)

    def test_stress_I1_inverted_unbalanced_and_telling_labels_are_refused(self):
        qids = [q["id"] for q in self.key["questions"]]
        inverted = {q: {"X": "nomap", "Y": "map"} for q in qids}
        with self.assertRaisesRegex(map_ab.Refused, "unshuffled"):
            map_ab.check_seal(inverted, ARMS)
        five_one = {q: ({"X": "map", "Y": "nomap"} if i else {"X": "nomap", "Y": "map"}) for i, q in enumerate(qids)}
        with self.assertRaisesRegex(map_ab.Refused, "unbalanced"):
            map_ab.check_seal(five_one, ARMS)
        named = {q: {"map": "map", "nomap": "nomap"} for q in qids}
        with self.assertRaisesRegex(map_ab.Refused, "exactly X and Y"):
            map_ab.check_seal(named, ARMS)
        with self.assertRaisesRegex(map_ab.Refused, "blind label"):
            map_ab.parse_arms("x,nomap")
        with self.assertRaisesRegex(map_ab.Refused, "names its arm"):
            map_ab.grade_answers(self.key, [{"trial": "q1-X", "question": "q1", "label": "X",
                                             "answer": "kit_map.py flow", "arm": "map"}])
        with self.assertRaisesRegex(map_ab.Refused, "not X or Y"):
            map_ab.grade_answers(self.key, [{"trial": "q1-A", "question": "q1", "label": "A", "answer": ""}])


class TestPlanMode(Base):
    """(asked 2026-12-01 in chat) the map is there so the owner never has to ask: the 'before' key gives his
    original task and grades the plan for the trap and its fix."""

    def test_I3_the_before_key_sends_the_task_not_the_question(self):
        kp = os.path.join(ROOT, "scripts", "map_ab_board_before_key.json")
        key, _ = map_ab.load_key(kp)
        self.assertEqual(key["mode"], "plan")
        seen = []

        def runner(prompt, cwd, model, max_turns, timeout):
            seen.append(prompt)
            return {"answer": "PLAN: python3 -I install.py . --update; keep_on keeps trunk_push and full_auto; "
                              "tests/test_install_permissions.py", "tokens": 1, "tool_calls": 1, "seconds": 1.0,
                    "cost_usd": 0, "error": None, "touched": []}
        out = os.path.join(self.d, "before")
        map_ab.plan(out, key_path=kp, seed=2, questions={"t6"})
        map_ab.run(out, runner=runner)
        self.assertTrue(all(p.count("Task: ") == 1 and "Question: " not in p for p in seen))
        self.assertTrue(all("traps that bit earlier sessions" in p for p in seen))
        g = map_ab.grade(out)
        self.assertTrue(all(x["right"] for x in g.values()))

    def test_stress_I3_a_plan_that_only_does_the_task_misses_the_trap(self):
        key, _ = map_ab.load_key(os.path.join(ROOT, "scripts", "map_ab_board_before_key.json"))
        q6 = next(q for q in key["questions"] if q["id"] == "t6")
        cs = map_ab.checks(q6, "PLAN: run python3 install.py . --update and commit")
        self.assertEqual(sum(c["ok"] for c in cs), 1)
        self.assertFalse(map_ab.is_right(q6, "PLAN: run install.py"))
        kp = os.path.join(self.d, "bad.json")
        json.dump({"mode": "guess", "questions": [{"id": "a", "text": "t", "must": ["x"]}]}, open(kp, "w"))
        with self.assertRaisesRegex(map_ab.Refused, "mode"):
            map_ab.load_key(kp)


class TestMap2vFixes(unittest.TestCase):
    """The flaws MAP2V (agy, 2026-12-02) found in this harness, each with the test that fails if it comes back."""

    def _wd(self, arm):
        d = map_ab.workdir_for({"name": arm, "map_dir": None})
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return d

    def test_I2_a_trial_folder_holds_no_key_no_harness_no_map2_record(self):
        d = self._wd("flows")
        for gone in map_ab.NEVER_IN_TRIAL:
            self.assertFalse(os.path.exists(os.path.join(d, gone)), gone)
        led = os.path.join(d, ".board", "memory", "ledger.md")
        if os.path.exists(led):
            self.assertNotIn("MAP2", "".join(l for l in open(led) if l.startswith("source: ")).upper())

    def test_stress_I2_the_trial_git_has_no_history_to_dig_a_key_from(self):
        d = self._wd("nomap")
        out = __import__("subprocess").run(["git", "-C", d, "rev-list", "--all", "--count"], capture_output=True,
                                           text=True).stdout.strip()
        self.assertEqual(out, "1")
        hit = __import__("subprocess").run(["git", "-C", d, "log", "--all", "--oneline", "--",
                                            "scripts/map_ab_board_before_key.json"], capture_output=True, text=True).stdout
        self.assertEqual(hit.strip(), "")

    def test_I5_each_arm_sees_only_its_own_map(self):
        if not os.path.isdir(os.path.join(ROOT, ".board", "map")):
            self.skipTest("no generated map here")
        m = self._wd("map")
        self.assertFalse(any(os.path.exists(os.path.join(m, ".board", "map", f)) for f in map_ab.FLOW_CACHES))
        self.assertFalse(os.path.exists(os.path.join(m, map_ab.CARTE_FILE)))
        n = self._wd("nomap")
        self.assertFalse(os.path.exists(os.path.join(n, ".board", "map")))
        self.assertFalse(os.path.exists(os.path.join(n, map_ab.CARTE_FILE)))

    def test_stress_I5_the_old_map_arm_reaching_the_flow_map_or_a_key_is_contaminated(self):
        self.assertTrue(map_ab.touched_map(['{"command": "python3 scripts/kit.py map flow --flows --ask x"}'], "map"))
        self.assertTrue(map_ab.touched_map(['{"file_path": ".board/map/memory.json"}'], "map"))
        self.assertTrue(map_ab.touched_map(['{"file_path": "scripts/map_ab_board_before_key.json"}'], "flows"))
        self.assertTrue(map_ab.touched_map(['{"command": "cat .board/map/overview.md"}'], "carte"))
        self.assertFalse(map_ab.touched_map(['{"command": "python3 scripts/kit.py map flow --ask x"}'], "map"))
        self.assertFalse(map_ab.touched_map(['{"file_path": "kit/part.template.md"}'], "nomap"))
        # the trial's own folder is in every path it touches: it is never the benchmark (MAP2 run 8: 103 of 144
        # trials flagged by their folder name)
        d = map_ab.workdir_for({"name": "carte", "map_dir": None})
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.assertFalse(map_ab.touched_map(['{"file_path": "%s/BOARD-CARTE.md"}' % d], "carte"))
        self.assertFalse(map_ab.touched_map(['{"command": "ls %s/scripts"}' % d], "nomap"))

    def test_I4_a_contaminated_question_leaves_both_arms(self):
        seal = {"q1": {"X": "map", "Y": "nomap"}, "q2": {"X": "nomap", "Y": "map"}}
        grades = {t: {"question": t[:2], "label": t[-1], "right": True, "checks_ok": 1, "checks_total": 1}
                  for t in ("q1-X", "q1-Y", "q2-X", "q2-Y")}
        answers = {t: {"tokens": 1, "tool_calls": 1, "seconds": 1.0, "cost_usd": 0} for t in grades}
        st = map_ab.tabulate(seal, grades, answers, {"q1-Y": {"contaminated": True}})
        self.assertEqual((st["map"]["n"], st["nomap"]["n"]), (1, 1))
        self.assertEqual(st["nomap"]["contaminated"], 1)

    def test_stress_I4_a_negated_command_is_not_counted(self):
        q = {"id": "t", "must": ["--take"]}
        self.assertFalse(map_ab.is_right(q, "PLAN: do not launch --take a dead session's step"))
        self.assertFalse(map_ab.is_right(q, "never pass --take here"))
        self.assertTrue(map_ab.is_right(q, "PLAN: the step is taken, so run kit.py launch CL81 --take"))
        self.assertTrue(map_ab.is_right(q, "do not wait: run kit.py launch CL81 --take"))


class TestEarlyStop(Base):
    def test_I5_a_broken_run_stops_after_its_first_trials(self):
        map_ab.plan(self.d, seed=4)
        with self.assertRaisesRegex(map_ab.Aborted, "contaminated"):
            map_ab.run(self.d, runner=fake_runner(lambda arm, q: ("ANSWER: x", 1, ['{"file_path": "scripts/map_ab_board_key.json"}'])))
        self.assertEqual(len(os.listdir(os.path.join(self.d, "answers"))), 2)   # CN1: one trial per arm, then stopped

    def test_stress_I5_reflag_recomputes_from_the_kept_paths(self):
        map_ab.plan(self.d, seed=4)
        map_ab.run(self.d, runner=fake_runner(lambda arm, q: ("ANSWER: x", 1, ['{"file_path": "/tmp/trial_a/.board/map-added.json"}'])))
        lp = os.path.join(self.d, "runlog.json")
        log = json.load(open(lp))
        for v in log.values():
            v["contaminated"] = True
        json.dump(log, open(lp, "w"))
        self.assertEqual(map_ab.reflag(self.d), 12)
        self.assertFalse(any(v["contaminated"] for v in json.load(open(lp)).values()))


class TestI2KeyFixed(Base):
    def test_I2_the_key_grades_right_and_wrong(self):
        qs = {q["id"]: q for q in self.key["questions"]}
        for q in self.key["questions"]:
            self.assertTrue(map_ab.is_right(q, self.right_answer(q["text"])), q["id"])
        self.assertFalse(map_ab.is_right(qs["q1"], "scripts/kit.py, function main"))
        self.assertFalse(map_ab.is_right(qs["q2"], "kit/claude/kit_artifact_sync.py"))
        self.assertFalse(map_ab.is_right(qs["q4"], "install.py and test_install.py"))  # 2 of 8, needs 7
        self.assertFalse(map_ab.is_right(qs["q5"], "kit/board/BOARD.template.md"))

    def test_I2_one_binary_check_per_expected_file(self):
        """(asked 2026-12-01 in chat: one check per expected file) 7 of 8 files is 7 checks, not right."""
        qs = {q["id"]: q for q in self.key["questions"]}
        seven = ("install.py test_board_local.py kit_artifact_sync.py test_install.py "
                 "test_arena_out_of_box.py test_embed_mode.py test_seen_marks.py")
        cs = map_ab.checks(qs["q4"], seven)
        self.assertEqual((len(cs), sum(c["ok"] for c in cs)), (8, 7))
        self.assertFalse(map_ab.is_right(qs["q4"], seven))
        self.assertEqual(len(map_ab.checks(qs["q1"], "")), 2)
        g = map_ab.grade_answers(self.key, [{"trial": "q4-X", "question": "q4", "label": "X", "answer": seven}])
        self.assertEqual((g["q4-X"]["checks_ok"], g["q4-X"]["checks_total"], g["q4-X"]["right"]), (7, 8, False))

    def test_stress_I2_partial_answers_rank_by_checks_not_by_all_or_nothing(self):
        names = ["map", "nomap"]
        stats = {"map": {"n": 6, "right": 2, "checks_ok": 20, "checks_total": 24, "mean_tokens": 9000},
                 "nomap": {"n": 6, "right": 2, "checks_ok": 12, "checks_total": 24, "mean_tokens": 1000}}
        w = map_ab.pick_winner(stats, names)
        self.assertEqual(w["winner"], "map")
        self.assertIn("20/24", w["why"])

    def test_stress_I2_a_key_changed_after_the_plan_is_refused_at_grading(self):
        kp = os.path.join(self.d, "key.json")
        shutil.copy(map_ab.DEFAULT_KEY, kp)
        map_ab.plan(os.path.join(self.d, "r"), key_path=kp, seed=1)
        map_ab.run(os.path.join(self.d, "r"), runner=fake_runner(lambda arm, q: ("ANSWER: none", 5, [])))
        k = json.load(open(kp))
        k["questions"][0]["must"] = ["none"]  # tuned to the answers
        json.dump(k, open(kp, "w"))
        with self.assertRaisesRegex(map_ab.Refused, "key changed"):
            map_ab.grade(os.path.join(self.d, "r"))

    def test_stress_I2_a_key_that_could_never_grade_is_refused(self):
        kp = os.path.join(self.d, "bad.json")
        json.dump({"questions": [{"id": "a", "text": "t"}]}, open(kp, "w"))
        with self.assertRaisesRegex(map_ab.Refused, "no pattern"):
            map_ab.load_key(kp)


class TestI3Formats(Base):
    def test_I3_two_formats_the_harness_names_the_winner(self):
        a, b = os.path.join(self.d, "fa"), os.path.join(self.d, "fb")
        os.makedirs(a); os.makedirs(b)
        out = os.path.join(self.d, "fmt")
        map_ab.plan(out, arms_spec="cards=%s,flat=%s" % (a, b), seed=3)
        sealed = json.load(open(os.path.join(out, "seal.json")))
        names = [x["name"] for x in sealed["arms"]]
        self.assertEqual(names, ["cards", "flat"])
        stats = {"cards": {"n": 6, "right": 5, "checks_ok": 20, "checks_total": 24, "mean_tokens": 1000},
                 "flat": {"n": 6, "right": 4, "checks_ok": 18, "checks_total": 24, "mean_tokens": 500}}
        self.assertEqual(map_ab.pick_winner(stats, names)["winner"], "cards")
        stats["flat"]["checks_ok"] = 20
        self.assertEqual(map_ab.pick_winner(stats, names)["winner"], "flat")

    def test_stress_I3_close_tokens_are_a_tie_and_an_empty_arm_wins_nothing(self):
        names = ["cards", "flat"]
        stats = {"cards": {"n": 6, "right": 5, "mean_tokens": 1000}, "flat": {"n": 6, "right": 5, "mean_tokens": 950}}
        self.assertIsNone(map_ab.pick_winner(stats, names)["winner"])
        self.assertIsNone(map_ab.pick_winner({"cards": {"n": 6, "right": 6, "mean_tokens": 1}, "flat": {"n": 0}}, names)["winner"])
        with self.assertRaises(map_ab.Refused):
            map_ab.parse_arms("cards=/a,cards=/b")


class TestI4Metrics(Base):
    def test_I4_the_table_has_n_per_arm_and_the_difference(self):
        map_ab.plan(self.d, seed=11)
        right = self.right_answer
        map_ab.run(self.d, runner=fake_runner(
            lambda arm, q: (right(q) if arm == "map" else "ANSWER: no idea", 2000 if arm == "map" else 6000, [])))
        map_ab.grade(self.d)
        res = map_ab.unblind(self.d)
        st = res["stats"]
        self.assertEqual((st["map"]["n"], st["nomap"]["n"]), (6, 6))
        self.assertEqual((st["map"]["right"], st["nomap"]["right"]), (6, 0))
        self.assertEqual(st["map"]["mean_tokens"], 2000)
        self.assertEqual(st["map"]["mean_tool_calls"], 3)
        self.assertEqual(res["winner"]["winner"], "map")
        md = map_ab.table_md(res)
        self.assertIn("| map - nomap | | +23 | +6 | -4,000 | -6.0 | +0.0 | |", md)
        self.assertIn("23/23", md)
        self.assertEqual(res["bar"], {"map": True, "nomap": False})
        self.assertIn("Bar (every check of every answer): map met, nomap not met", md)

    def test_stress_I4_the_session_record_is_read_from_its_own_stream(self):
        lines = [
            "not json",
            json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": "grep -rn flow scripts"}},
                {"type": "text", "text": "x"}]}}),
            json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Read", "input": {"file_path": "scripts/kit_map.py"}}]}}),
            json.dumps({"type": "result", "result": "ANSWER: kit_map.py flow", "duration_ms": 12345,
                        "total_cost_usd": 0.5, "usage": {"input_tokens": 3, "cache_creation_input_tokens": 100,
                                                         "cache_read_input_tokens": 1000, "output_tokens": 50}}),
        ]
        r = map_ab.parse_stream(lines)
        self.assertEqual((r["tool_calls"], r["tokens"], r["seconds"]), (2, 1153, 12.3))
        self.assertEqual(r["answer"], "ANSWER: kit_map.py flow")
        self.assertIsNone(r["error"])
        r = map_ab.parse_stream(lines[:3])  # killed before its result: no answer, flagged
        self.assertEqual(r["answer"], "")

    def test_stress_I4_an_errored_session_is_never_right(self):
        g = map_ab.grade_answers(self.key, [{"trial": "q2-X", "question": "q2", "label": "X",
                                             "answer": "kit/board/board_server.py", "error": "error_max_turns"}])
        self.assertFalse(g["q2-X"]["right"])


class TestI5Contamination(Base):
    def test_I5_a_no_map_session_that_reads_the_map_is_flagged_and_not_counted(self):
        map_ab.plan(self.d, seed=5)
        map_ab.run(self.d, runner=fake_runner(lambda arm, q: (
            "ANSWER: kit/board/board_server.py", 100,
            ['{"command": "cat .board/map/joins.md"}'] if arm == "nomap" else ['{"command": "python3 -I scripts/kit.py map flow --ask x"}'])),
            stop_early=False)
        log = json.load(open(os.path.join(self.d, "runlog.json")))
        self.assertTrue(all(v["contaminated"] == (v["arm"] == "nomap") for v in log.values()))
        map_ab.grade(self.d)
        res = map_ab.unblind(self.d)
        self.assertEqual(res["stats"]["nomap"]["n"], 0)
        self.assertEqual(res["stats"]["nomap"]["contaminated"], 6)
        self.assertIsNone(res["winner"]["winner"])
        self.assertFalse(res["bar"]["nomap"])  # contaminated: never meets the bar

    def test_stress_I5_map_touches_in_other_shapes(self):
        for t in ['{"command": "python3 scripts/kit.py map --root ."}', '{"file_path": "/x/.board/map/overview.md"}',
                  '{"command": "python3 -I scripts/kit_map.py flow x"}'.replace("kit_map.py flow", "kit.py map flow"),
                  '{"pattern": "map.json"}']:
            self.assertTrue(map_ab.touched_map([t]), t)
        for t in ['{"command": "grep -rn def flow scripts/kit_map.py"}', '{"file_path": "scripts/kit.py"}',
                  '{"command": "ls .board"}']:
            self.assertFalse(map_ab.touched_map([t]), t)


if __name__ == "__main__":
    unittest.main()
