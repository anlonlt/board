"""P5.1c (`map3`): the carte measured blind (scripts/carte_ab.py). Tests named for the intent cases I1-I5, ported
from MAP2's tests/test_map_ab.py (git show 681f55d00^:tests/test_map_ab.py)."""
import glob
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import carte_ab  # noqa: E402

BOARD_KEY = os.path.join(ROOT, "scripts", "carte_ab_board_key.json")
# Harmonize's keys live in Harmonize (private), not in this public repo (owner, 2026-12-10): checked when its checkout is
# here ($CARTE_AB_HARMONIZE_KEYS, default ~/harmonize-kitupd's docs/board/carte-ab-2026-12-09), else skipped
HZ_DIR = os.environ.get("CARTE_AB_HARMONIZE_KEYS") or os.path.expanduser("~/harmonize-kitupd/docs/board/carte-ab-2026-12-09")
HZ_KEY = os.path.join(HZ_DIR, "carte_ab_harmonize_key.json")
HZ_V1_KEY = os.path.join(HZ_DIR, "carte_ab_harmonize_v1_key.json")
ARMS = ["nocarte", "carte", "oracle"]
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@example.invalid")


def fake_project(d):
    """A small committed project: one module, carte notes, a key and a harness copy that must never reach a trial."""
    os.makedirs(os.path.join(d, "app"), exist_ok=True)
    os.makedirs(os.path.join(d, ".board"), exist_ok=True)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    os.makedirs(os.path.join(d, "docs", "cleanup", "carte-ab-2026-12-09"), exist_ok=True)
    files = {"app/server.py": '"""The board server: serves the page on port 8765."""\n\ndef serve():\n    return 1\n',
             ".board/carte-notes.md": "# Carte notes\n- a trap\n",
             "scripts/carte_ab.py": "# harness\n", "scripts/carte_ab_board_key.json": "{}\n",
             "docs/cleanup/carte-ab-2026-12-09/result.json": "{}\n", "CLAUDE.md": "settings\n",
             "CARTE.md": "a stale carte committed by hand\n"}
    for rel, text in files.items():
        with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
            f.write(text)
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "fake"]):
        subprocess.run(["git"] + args, cwd=d, env=ENV, capture_output=True, check=True)
    return d


def arm_of_session(prompt, cwd):
    if "Do not look for or build a map" in prompt:
        return "nocarte"
    with open(os.path.join(cwd, carte_ab.CARTE_FILE), encoding="utf-8") as f:
        return "oracle" if carte_ab.ORACLE_HEAD in f.read() else "carte"


def fake_runner(answer_for, seen=None):
    """A stand-in for a fresh session: answers by the arm its prompt and folder show, with metrics."""
    def runner(prompt, cwd, model, max_turns, timeout):
        arm = arm_of_session(prompt, cwd)
        if seen is not None:
            seen.append((arm, prompt, sorted(os.listdir(cwd))))
        q = prompt.split("Question: ", 1)[1] if "Question: " in prompt else prompt.split("Task: ", 1)[1]
        ans, touched = answer_for(arm, q.strip())
        return {"answer": ans, "tokens": {"nocarte": 3000, "carte": 2000, "oracle": 1000}[arm], "tool_calls": 4,
                "seconds": 10.0, "cost_usd": 0.01, "model": "claude-haiku-test", "error": None, "touched": touched}
    return runner


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cab_test_")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.proj = fake_project(os.path.join(self.d, "proj"))
        carte_ab.BASE_DIR = os.path.join(self.d, "bases")
        os.makedirs(carte_ab.BASE_DIR)
        self.addCleanup(carte_ab.clean_bases)
        self.addCleanup(setattr, carte_ab, "BASE_DIR", None)
        self.key, _ = carte_ab.load_key(BOARD_KEY)
        self.oracle = {q["text"].strip(): q["oracle"] for q in self.key["questions"]}

    def planned(self, name="run", seed=7, **kw):
        out = os.path.join(self.d, name)
        carte_ab.plan(out, self.proj, kw.pop("key", BOARD_KEY), seed=seed, carte_text=kw.pop("carte_text", "carte\n"), **kw)
        return out


class TestI1Blind(Base):
    def test_I1_labels_are_balanced_and_the_grader_sees_no_arm(self):
        out = self.planned()
        sealed = json.load(open(os.path.join(out, "seal.json")))
        n = len(sealed["seal"])
        for arm in ARMS:
            for lb in "XYZ":
                c = sum(1 for m in sealed["seal"].values() if m[lb] == arm)
                self.assertIn(c, (n // 3, -(-n // 3)), (arm, lb))
        blob = json.dumps(json.load(open(os.path.join(out, "plan.json")))["trials"])
        for arm in ARMS:
            self.assertNotIn(arm, blob)
        carte_ab.run(out, runner=fake_runner(lambda arm, q: ("ANSWER: ?", [])))
        for f in os.listdir(os.path.join(out, "answers")):
            rec = json.load(open(os.path.join(out, "answers", f)))
            self.assertFalse(set(rec) & set(carte_ab.ARM_LEAK_FIELDS), rec)
            self.assertIn(rec["label"], ("X", "Y", "Z"))

    def test_I1_unshuffled_labels_are_refused(self):
        qids = [q["id"] for q in self.key["questions"]]
        unshuffled = {q: {"X": "nocarte", "Y": "carte", "Z": "oracle"} for q in qids}
        with self.assertRaisesRegex(carte_ab.Refused, "unshuffled"):
            carte_ab.check_seal(unshuffled, ARMS)

    def test_stress_I1_every_seed_draws_a_seal_that_passes_and_varies(self):
        qids = [q["id"] for q in self.key["questions"]]
        seen = set()
        for seed in range(200):
            s = carte_ab.make_seal(qids, ARMS, random.Random(seed))
            carte_ab.check_seal(s, ARMS)
            seen.add(tuple(s[q]["X"] for q in qids))
        self.assertGreater(len(seen), 10)
        for k in (2, 4, 5, 7):   # counts that do not divide by three, and two arms
            for seed in range(30):
                carte_ab.check_seal(carte_ab.make_seal(qids[:k], ARMS, random.Random(seed)), ARMS)
                carte_ab.check_seal(carte_ab.make_seal(qids[:k], ARMS[:2], random.Random(seed)), ARMS[:2])

    def test_stress_I1_unbalanced_and_telling_labels_are_refused(self):
        qids = [q["id"] for q in self.key["questions"]][:6]
        rot = [{"X": "nocarte", "Y": "carte", "Z": "oracle"}, {"X": "carte", "Y": "oracle", "Z": "nocarte"}]
        lopsided = {q: dict(rot[0] if i < 5 else rot[1]) for i, q in enumerate(qids)}
        with self.assertRaisesRegex(carte_ab.Refused, "unbalanced"):
            carte_ab.check_seal(lopsided, ARMS)
        named = {q: {"nocarte": "nocarte", "carte": "carte", "oracle": "oracle"} for q in qids}
        with self.assertRaisesRegex(carte_ab.Refused, "labels must be exactly"):
            carte_ab.check_seal(named, ARMS)
        twice = {q: {"X": "carte", "Y": "carte", "Z": "oracle"} for q in qids}
        with self.assertRaisesRegex(carte_ab.Refused, "every arm"):
            carte_ab.check_seal(twice, ARMS)
        with self.assertRaisesRegex(carte_ab.Refused, "blind label"):
            carte_ab.parse_arms("x,nocarte")
        with self.assertRaisesRegex(carte_ab.Refused, "the arms are"):
            carte_ab.parse_arms("map,nocarte")
        with self.assertRaisesRegex(carte_ab.Refused, "names its arm"):
            carte_ab.grade_answers(self.key, [{"trial": "t1-X", "question": "t1", "label": "X", "answer": "", "arm": "carte"}])
        with self.assertRaisesRegex(carte_ab.Refused, "not one of"):
            carte_ab.grade_answers(self.key, [{"trial": "t1-A", "question": "t1", "label": "A", "answer": ""}])


class TestI2Key(Base):
    def test_I2_each_keys_oracle_line_passes_its_own_checks_and_a_bare_plan_does_not(self):
        for kp in (BOARD_KEY,) + tuple(k for k in (HZ_KEY, HZ_V1_KEY) if os.path.isfile(k)):
            key, _ = carte_ab.load_key(kp)
            self.assertGreaterEqual(len(key["questions"]), 10, kp)
            for q in key["questions"]:
                self.assertTrue(carte_ab.is_right(q, q["oracle"]), (kp, q["id"]))
                self.assertFalse(carte_ab.is_right(q, "ANSWER: I would read the code and do it."), (kp, q["id"]))
        self.assertEqual(carte_ab.load_key(BOARD_KEY)[0]["mode"], "plan")
        if os.path.isfile(HZ_KEY) and os.path.isfile(HZ_V1_KEY):
            self.assertEqual(carte_ab.load_key(HZ_KEY)[0]["mode"], "plan")
            self.assertEqual(carte_ab.load_key(HZ_V1_KEY)[0]["mode"], "answer")

    def test_stress_I2_the_board_keys_files_still_exist_on_this_commit(self):
        """The cleanup moved and deleted files (P5.1c fixed t6, t10, t12): a path an oracle line names must exist."""
        missing = []
        for q in self.key["questions"]:
            for path in re.findall(r"(?<![\w/.])((?:\.kit|kit|scripts)/[\w./-]+\.(?:py|js|html)|install\.py)", q["oracle"]):
                if not os.path.exists(os.path.join(ROOT, path)):
                    missing.append("%s: %s" % (q["id"], path))
        self.assertEqual(missing, [])

    def test_stress_I2_one_check_per_item_and_a_negated_command_is_not_counted(self):
        t6 = next(q for q in self.key["questions"] if q["id"] == "t6")
        cs = carte_ab.checks(t6, "PLAN: run python3 install.py . --update and commit")
        self.assertEqual((len(cs), sum(c["ok"] for c in cs)), (5, 1))
        q = {"id": "t", "must": ["--take"]}
        self.assertFalse(carte_ab.is_right(q, "PLAN: do not launch --take a dead session's step"))
        self.assertTrue(carte_ab.is_right(q, "do not wait: run kit.py launch CL81 --take"))

    def test_stress_I2_a_key_changed_after_the_plan_is_refused_at_grading(self):
        kp = os.path.join(self.d, "key.json")
        shutil.copy(BOARD_KEY, kp)
        out = self.planned(key=kp)
        carte_ab.run(out, runner=fake_runner(lambda arm, q: ("ANSWER: none", [])))
        k = json.load(open(kp))
        k["questions"][0]["must"] = ["none"]   # tuned to the answers
        json.dump(k, open(kp, "w"))
        with self.assertRaisesRegex(carte_ab.Refused, "key changed"):
            carte_ab.grade(out)
        kp2 = os.path.join(self.d, "bad.json")
        json.dump({"questions": [{"id": "a", "text": "t"}]}, open(kp2, "w"))
        with self.assertRaisesRegex(carte_ab.Refused, "no pattern"):
            carte_ab.load_key(kp2)
        json.dump({"questions": [{"id": "a", "text": "t", "must": ["x"]}]}, open(kp2, "w"))
        with self.assertRaisesRegex(carte_ab.Refused, "no oracle line"):
            carte_ab.plan(os.path.join(self.d, "r2"), self.proj, kp2, carte_text="c\n")


class TestI3TrialCopy(Base):
    def test_I3_each_arm_sees_only_its_own_carte_and_nothing_of_the_benchmark(self):
        out = self.planned()
        seen = []
        carte_ab.run(out, runner=fake_runner(lambda arm, q: ("ANSWER: x", []), seen), only={"t1"})
        arms = {a: files for a, _, files in seen}
        self.assertEqual(sorted(arms), sorted(ARMS))
        for arm, files in arms.items():
            self.assertNotIn("CLAUDE.md", files)
            self.assertEqual(("CARTE.md" in files), arm != "nocarte", arm)
        prompts = {a: p for a, p, _ in seen}
        self.assertEqual(prompts["carte"], prompts["oracle"])   # the oracle reads the carte's words: only its file differs
        self.assertIn("Task: ", prompts["nocarte"])

    def test_stress_I3_the_trial_folder_holds_no_key_no_harness_one_commit(self):
        for arm, text in (("nocarte", None), ("carte", "the carte\n")):
            d = carte_ab.workdir_for(arm, self.proj, text)
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
            for gone in ("scripts/carte_ab.py", "scripts/carte_ab_board_key.json", "docs/cleanup/carte-ab-2026-12-09",
                         "CLAUDE.md"):
                self.assertFalse(os.path.exists(os.path.join(d, gone)), (arm, gone))
            self.assertTrue(os.path.exists(os.path.join(d, "app", "server.py")))
            count = subprocess.run(["git", "-C", d, "rev-list", "--all", "--count"], capture_output=True, text=True).stdout
            self.assertEqual(count.strip(), "1")
            notes = os.path.exists(os.path.join(d, carte_ab.NOTES_REL))
            self.assertEqual(notes, arm != "nocarte", arm)   # kit.py carte prints the notes: they are the carte's
            carte = os.path.join(d, carte_ab.CARTE_FILE)
            if arm == "nocarte":
                self.assertFalse(os.path.exists(carte))          # a CARTE.md the project committed is gone too
            else:
                self.assertEqual(open(carte, encoding="utf-8").read(), text)

    def test_stress_I3_a_trial_cannot_change_what_the_next_one_reads(self):
        a = carte_ab.workdir_for("carte", self.proj, "the carte\n")
        self.addCleanup(shutil.rmtree, a, ignore_errors=True)
        try:                                                        # refused, or (as root) written to its own copy
            with open(os.path.join(a, "app", "server.py"), "a") as fh:
                fh.write("# changed by a trial\n")
        except PermissionError:
            pass
        os.remove(os.path.join(a, carte_ab.CARTE_FILE))             # its own folder: a removal stays in it
        b = carte_ab.workdir_for("carte", self.proj, "the carte\n")
        self.addCleanup(shutil.rmtree, b, ignore_errors=True)
        self.assertEqual(open(os.path.join(b, carte_ab.CARTE_FILE)).read(), "the carte\n")
        self.assertNotIn("changed by a trial", open(os.path.join(b, "app", "server.py")).read())
        st = subprocess.run(["git", "-C", b, "status", "--porcelain"], capture_output=True, text=True)
        self.assertEqual((st.returncode, st.stdout), (0, ""))
        self.assertEqual(len(glob.glob(os.path.join(carte_ab.BASE_DIR, "trialbase_*.ok"))), 1)   # built once
        self.assertEqual(carte_ab.clean_bases(), 1)

    def test_stress_I3_the_carte_is_what_kit_py_carte_prints_and_the_oracle_adds_every_trap(self):
        text = carte_ab.draw_carte(self.proj)
        self.assertIn("app/server.py", text)
        self.assertIn("The board server: serves the page on port 8765.", text)
        self.assertIn("a trap", text)                          # the carte notes, printed after the index
        self.assertNotIn("stale carte", text)
        o = carte_ab.oracle_text(text, self.key)
        self.assertTrue(o.startswith(text.rstrip("\n")))
        self.assertEqual(o.count("\n- "), len(self.key["questions"]) + text.count("\n- "))


class TestI4Gap(Base):
    def test_I4_the_table_has_n_per_arm_and_the_gap_to_the_oracle(self):
        out = self.planned()
        oracle = self.oracle
        carte_right = set(list(oracle)[:6])

        def answer(arm, q):
            if arm == "oracle" or (arm == "carte" and q in carte_right):
                return "PLAN: " + oracle[q], []
            return "PLAN: read the code and do it", []
        carte_ab.run(out, runner=fake_runner(answer))
        carte_ab.grade(out)
        res = carte_ab.unblind(out)
        st = res["stats"]
        self.assertEqual([st[a]["n"] for a in ARMS], [12, 12, 12])
        self.assertEqual((st["oracle"]["right"], st["carte"]["right"], st["nocarte"]["right"]), (12, 6, 0))
        self.assertEqual(st["carte"]["mean_tokens"], 2000)
        self.assertGreater(res["gap"]["closed"], 0.3)
        self.assertLess(res["gap"]["closed"], 0.7)
        self.assertEqual(res["models"], ["claude-haiku-test"])
        md = carte_ab.table_md(res)
        self.assertIn("| oracle | 12 | 51/51 (100%) | 12 |", md)
        self.assertIn("Gap to the oracle:", md)

    def test_stress_I4_map3s_own_numbers_do_not_meet_the_bar(self):
        """MAP2 run 11 (Haiku, blind): no map 56-59%, carte 68%, oracle 89%: about a third of the gap, not half."""
        st = {"nocarte": {"rate": 0.57}, "carte": {"rate": 0.68}, "oracle": {"rate": 0.89}}
        g = carte_ab.gap(st)
        self.assertFalse(g["met"])
        self.assertAlmostEqual(g["closed"], 0.344, places=3)
        st["carte"]["rate"] = 0.74
        self.assertTrue(carte_ab.gap(st)["met"])
        st["oracle"]["rate"] = 0.5
        self.assertIsNone(carte_ab.gap(st)["closed"])           # an oracle no better than no carte: nothing to close
        self.assertIsNone(carte_ab.gap({"nocarte": {"rate": 0.5}, "carte": {"rate": 0.6}})["closed"])
        counts = {"nocarte": {"checks_ok": 89, "checks_total": 96, "rate": 0.9271},
                  "carte": {"checks_ok": 92, "checks_total": 96, "rate": 0.9583},
                  "oracle": {"checks_ok": 95, "checks_total": 96, "rate": 0.9896}}
        self.assertEqual(carte_ab.gap(counts)["closed"], 0.5)    # Harmonize's pool: half from the counts, not 0.4992
        self.assertTrue(carte_ab.gap(counts)["met"])

    def test_stress_I4_a_contaminated_question_leaves_every_arm_and_runs_pool(self):
        seal = {"q1": {"X": "nocarte", "Y": "carte", "Z": "oracle"}, "q2": {"X": "carte", "Y": "oracle", "Z": "nocarte"}}
        grades = {"%s-%s" % (q, lb): {"question": q, "label": lb, "right": True, "checks_ok": 2, "checks_total": 2}
                  for q in seal for lb in "XYZ"}
        answers = {t: {"tokens": 1, "tool_calls": 1, "seconds": 1.0, "cost_usd": 0.5} for t in grades}
        st = carte_ab.tabulate(seal, grades, answers, {"q1-X": {"contaminated": True}})
        self.assertEqual([st[a]["n"] for a in ARMS], [1, 1, 1])
        self.assertEqual(st["nocarte"]["contaminated"], 1)
        self.assertEqual(st["carte"]["dropped"], 1)
        dirs = []
        for i in range(2):
            out = self.planned("p%d" % i, seed=i)
            carte_ab.run(out, runner=fake_runner(lambda arm, q: ("PLAN: " + self.oracle[q] if arm == "oracle" else "PLAN: x", [])))
            carte_ab.grade(out)
            dirs.append(out)
        res = carte_ab.pool(dirs)
        self.assertEqual(res["stats"]["oracle"]["n"], 24)
        self.assertEqual(res["stats"]["oracle"]["checks_ok"], 102)
        self.assertEqual(res["gap"]["closed"], 0.0)
        self.assertAlmostEqual(res["stats"]["carte"]["cost_usd"], 0.24)

    def test_stress_I4_the_session_record_is_read_from_its_own_stream(self):
        lines = [
            "not json",
            json.dumps({"type": "system", "subtype": "init", "model": "claude-haiku-x"}),
            json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": "grep -rn serve app"}},
                {"type": "text", "text": "x"}]}}),
            json.dumps({"type": "result", "result": "ANSWER: app/server.py", "duration_ms": 12345, "total_cost_usd": 0.5,
                        "usage": {"input_tokens": 3, "cache_creation_input_tokens": 100,
                                  "cache_read_input_tokens": 1000, "output_tokens": 50}}),
        ]
        r = carte_ab.parse_stream(lines)
        self.assertEqual((r["tool_calls"], r["tokens"], r["seconds"], r["model"]), (1, 1153, 12.3, "claude-haiku-x"))
        self.assertEqual(r["answer"], "ANSWER: app/server.py")
        self.assertEqual(carte_ab.parse_stream(lines[:3])["answer"], "")
        g = carte_ab.grade_answers(self.key, [{"trial": "t6-X", "question": "t6", "label": "X",
                                               "answer": self.key["questions"][5]["oracle"], "error": "error_max_turns"}])
        self.assertFalse(g["t6-X"]["right"])                     # an errored session is never right


class TestI5Contamination(Base):
    def test_I5_a_no_carte_session_that_draws_the_carte_is_flagged_and_its_question_dropped(self):
        out = self.planned()
        carte_ab.run(out, runner=fake_runner(lambda arm, q: (
            "PLAN: x", ['{"command": "python3 -I .kit/kit.py carte"}'] if arm == "nocarte" else [])), stop_early=False)
        log = json.load(open(os.path.join(out, "runlog.json")))
        self.assertTrue(all(v["contaminated"] == (v["arm"] == "nocarte") for v in log.values()))
        carte_ab.grade(out)
        res = carte_ab.unblind(out)
        self.assertEqual([res["stats"][a]["n"] for a in ARMS], [0, 0, 0])
        self.assertEqual(res["stats"]["nocarte"]["contaminated"], 12)
        self.assertIsNone(res["gap"]["closed"])

    def test_stress_I5_what_counts_as_a_touch(self):
        for t, arm in (('{"command": "python3 scripts/kit.py carte"}', "nocarte"), ('{"file_path": "CARTE.md"}', "nocarte"),
                       ('{"command": "python3 .kit/kit.py blueprint --root ."}', "nocarte"),
                       ('{"file_path": "scripts/carte_ab_board_key.json"}', "carte"),
                       ('{"command": "cat scripts/carte_ab.py"}', "oracle")):
            self.assertTrue(carte_ab.touched_forbidden([t], arm), (t, arm))
        for t, arm in (('{"command": "cat CARTE.md"}', "carte"), ('{"file_path": "kit/kitcore/blueprint.py"}', "nocarte"),
                       ('{"command": "ls .board"}', "nocarte")):
            self.assertFalse(carte_ab.touched_forbidden([t], arm), (t, arm))
        d = carte_ab.workdir_for("nocarte", self.proj)       # the trial's own folder is in every path it touches
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.assertFalse(carte_ab.touched_forbidden(['{"command": "ls %s/scripts"}' % d], "nocarte"))

    def test_I5_a_broken_run_stops_after_its_canary(self):
        out = self.planned()
        with self.assertRaisesRegex(carte_ab.Aborted, "contaminated"):
            carte_ab.run(out, runner=fake_runner(lambda arm, q: ("PLAN: x", ['{"file_path": "scripts/carte_ab_board_key.json"}'])))
        self.assertEqual(len(os.listdir(os.path.join(out, "answers"))), 3)   # CN1: one trial per arm, then stopped

    def test_stress_I5_reflag_recomputes_from_the_kept_paths(self):
        out = self.planned()
        carte_ab.run(out, runner=fake_runner(lambda arm, q: ("PLAN: x", ['{"file_path": "/tmp/trial_a/README.md"}'])))
        lp = os.path.join(out, "runlog.json")
        log = json.load(open(lp))
        for v in log.values():
            v["contaminated"] = True
        json.dump(log, open(lp, "w"))
        self.assertEqual(carte_ab.reflag(out), 36)
        self.assertFalse(any(v["contaminated"] for v in json.load(open(lp)).values()))

    def test_stress_I5_a_trial_session_inherits_no_marker_and_reaches_no_board(self):
        base = {"PATH": "/bin", "HOME": "/h", "CLAUDE_CODE_SESSION_ID": "s", "KIT_BOARD_URL": "http://127.0.0.1:8765",
                "ANTHROPIC_API_KEY": "k", "SOMETHING": "x"}
        env = carte_ab.trial_env(base)
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", env)
        self.assertNotIn("SOMETHING", env)
        self.assertEqual(env["KIT_BOARD_URL"], carte_ab.DEAD_BOARD)
        self.assertEqual(env["ANTHROPIC_API_KEY"], "k")


if __name__ == "__main__":
    unittest.main()
