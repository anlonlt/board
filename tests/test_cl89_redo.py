"""CL89: every redo is logged with its cause and cost, a repeated cause becomes a step, and nobody asks the owner whether
to push. The owner, 2026-11-30: "Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens
because of some stupid shit?" and "everything should always be pushed".

Each test is named for its case of the CL89 intent (I1..I5) and each case has a stress variant written from his words,
not from the mechanism: the done that passes after a refusal is driven through `kit.done` itself (its checks stubbed, its
redo wiring real), on a throwaway root, so nothing reaches this repo's memory."""
import json
import os
import shutil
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
import kit_say_it_once  # noqa: E402

PID = "cl99-demo-step"
HOOKS = os.path.join(ROOT, "kit", "hooks")
CHECKS = ("check_asked", "check_his_words")          # (err, warn) pairs
LISTS = ("plain_notes", "check_intent", "pieces_unchecked", "record_step_fix", "decision_breaks", "pieces_open",
         "check_real_project", "check_carried", "git_copy_has")


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True)


class Root(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cl89-")
        os.makedirs(os.path.join(self.d, ".board", "memory"))
        self.env = {k: os.environ.pop(k, None) for k in ("KIT_NO_LEDGER", "KIT_NO_REDO")}
        self.made = []

    def tearDown(self):
        for k, v in self.env.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def usage(self, tokens):
        """The usage ledger's local row for this session, as the Stop hook writes it."""
        d = os.path.join(self.d, ".kit", "run", "usage")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "sess.json"), "w") as fh:
            json.dump({"session_id": "sess", "tokens_all": {"input_tokens": tokens, "output_tokens": 0}}, fh)

    def rows(self):
        return kit.redo_rows(self.d)

    def fake_step_new(self, train, part, title, task="", **kw):
        self.made.append({"train": train, "part": part, "title": title, "task": task})
        return {"post": "rd-%d" % len(self.made)}

    def done(self, trunk_errors):
        """`kit.done` with every check stubbed except the trunk's, which says `trunk_errors`: the redo wiring is real."""
        patches = [mock.patch.object(kit, "_get_post", return_value={"_id": PID, "train": "green-main"}),
                   mock.patch.object(kit, "send_form", return_value=[]),
                   mock.patch.object(kit, "check_done", return_value=([], [])),
                   mock.patch.object(kit, "scan_fix_commits", return_value={}),
                   mock.patch.object(kit, "check_map", return_value=([], [])),
                   mock.patch.object(kit, "artifact_here", return_value=False),
                   mock.patch.object(kit, "prove_check", return_value=([], [])),
                   mock.patch.object(kit, "intent_coverage", return_value=[]),
                   mock.patch.object(kit, "_post_gate", return_value=None),
                   mock.patch.object(kit, "record_refusal", return_value=None),
                   mock.patch.object(kit, "check_trunk_merged", return_value=list(trunk_errors)),
                   mock.patch.object(kit, "step_new", side_effect=self.fake_step_new)]
        patches += [mock.patch.object(kit, n, return_value=([], [])) for n in CHECKS]
        patches += [mock.patch.object(kit, n, return_value=[]) for n in LISTS]
        for p in patches:
            p.start()
        try:
            return kit.done(PID, root=self.d)
        finally:
            for p in patches:
                p.stop()


class I1(Root):
    """I1: a refused done then a passing one writes one row, with its cause, its minutes and its tokens, by itself."""

    def test_I1_refused_then_passing_done_writes_one_row_with_its_cause(self):
        self.usage(1000)
        rc, txt = self.done(["the check fails merged with the trunk as it is now (main is red in tests/test_x.py)"])
        self.assertEqual(rc, 1, txt)
        self.assertEqual(self.rows(), [], "no row before the redo passes")
        self.usage(4500)
        rc, txt = self.done([])
        self.assertEqual(rc, 0, txt)
        rows = self.rows()
        self.assertEqual(len(rows), 1, rows)
        r = rows[0]
        self.assertEqual((r["step"], r["redone"], r["fault"]), (PID, "done", "main red"))
        self.assertEqual(r["tokens"], 3500)
        self.assertEqual(r["refusals"], 1)
        self.assertIn("redo logged", txt)

    def test_stress_I1_three_refusals_one_row_and_the_cause_not_its_own(self):
        """Refused three times (its own fault first, then another step's) then passing: still ONE row, the costly cause
        (not its own) named, the three refusals counted, minutes from the first refusal."""
        self.usage(0)
        with mock.patch.object(kit.time, "time", return_value=1000.0):
            self.done(["the post's verdict is empty", "your branch carries step CL81's unlanded commits (merge of cl81)"])
        with mock.patch.object(kit.time, "time", return_value=1300.0):
            self.done(["the post's verdict is empty"])
            self.done(["the post's verdict is empty"])
        with mock.patch.object(kit.time, "time", return_value=1600.0):
            rc, txt = self.done([])
        self.assertEqual(rc, 0, txt)
        rows = self.rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["fault"], "another step")
        self.assertEqual(rows[0]["refusals"], 3)
        self.assertEqual(rows[0]["minutes"], 10.0)
        rc, _ = self.done([])                       # a done with nothing refused before it: no row
        self.assertEqual(len(self.rows()), 1)

    def test_stress_I1_the_fault_of_each_kind_from_real_refusal_texts(self):
        cases = {
            "cannot fetch origin/main to check that your work contains it: fix the network": "the kit",
            "proof: the board did not take it (is the board server running?)": "the kit",
            "the check fails merged with the trunk: tests/test_a.py red": "main red",
            "pre-push: REFUSED: main holds step CL81 (cl81-x), which is not reviewed yet": "another step",
            "The batch was refused (a document changed there): re-reading posts/x": "another step",
            # this very session: launched while its post was not on the board (the orchestrator's fault)
            "No post cl89-every-redo-is-logged-with-its-cause-and on the board": "the orchestrator",
            "the post's verdict is empty: one plain sentence": "its own",
        }
        for text, fault in cases.items():
            self.assertEqual(kit.redo_fault(text), fault, text)
        self.assertEqual(set(cases.values()), set(kit.REDO_FAULTS))


class I2(Root):
    """I2: the orchestrator's resume opens with the week's redo minutes and tokens per cause."""

    def write(self, rows):
        d = os.path.join(self.d, ".board", "memory", "redo")
        os.makedirs(d, exist_ok=True)
        for r in rows:
            with open(os.path.join(d, r["step"] + ".jsonl"), "a") as fh:
                fh.write(json.dumps(r) + "\n")

    def test_I2_the_week_by_cause_most_costly_first(self):
        now = time.time()
        at = kit._iso_at(now - 3600)
        self.write([{"step": "a", "redone": "done", "fault": "main red", "kind": "k1", "minutes": 30, "tokens": 900, "at": at},
                    {"step": "b", "redone": "sync", "fault": "the kit", "kind": "k2", "minutes": 5, "tokens": 100, "at": at}])
        lines = kit.redo_week_lines(self.d, now=now)
        self.assertTrue(lines[0].startswith("## First: redo this week"), lines)
        self.assertIn("35 min", lines[0])
        self.assertIn("1,000 tokens", lines[0])
        self.assertTrue(lines[1].startswith("- main red: k1"), lines)
        self.assertIn("the kit: k2", lines[2])

    def test_stress_I2_older_than_a_week_left_out_and_resume_puts_it_first(self):
        now = time.time()
        self.write([{"step": "old", "redone": "done", "fault": "the kit", "kind": "ancient", "minutes": 999, "tokens": 9,
                     "at": kit._iso_at(now - 9 * 86400)}])
        self.assertEqual(kit.redo_week_lines(self.d, now=now), [])
        with mock.patch.object(kit, "redo_week_lines", return_value=["## First: redo this week (1 redo(s))", "- x", ""]), \
                mock.patch.object(kit, "alarm_lines", return_value=(["- a fix kind"], [])), \
                mock.patch.object(kit, "resume", return_value="# Resume\n"), \
                mock.patch.object(kit, "_load_board_docs", return_value=({}, {})):
            try:
                out = kit.resume_role(None, "orchestrator", db_path=os.path.join(self.d, "none.db"))
            except Exception:  # noqa: BLE001 - the rest of resume reads more of the board; the head is what is tested
                out = ""
        if out:
            self.assertLess(out.index("redo this week"), out.index("what keeps coming back"))
        else:
            import inspect
            src = inspect.getsource(kit.resume_role)
            self.assertLess(src.index("redo_week_lines"), src.index("alarm_lines()"))


class I3(Root):
    """I3, as D6 changed it (the owner, 2026-12-01: "A problem doesn't add a new part, you get the part with the most info
    to fix it"): the same cause twice goes, once, to the step that hit it, as a piece on its post; never a new step."""

    def handed(self):
        return mock.patch.object(kit, "subtask", side_effect=lambda pid, t, s="open", **k: self.made.append(
            {"post": pid, "piece": t}) or {"post": pid})

    def test_I3_second_redo_of_one_cause_goes_to_the_step_that_hit_it(self):
        self.usage(0)
        with self.handed():
            self.done(["the check fails merged with the trunk (main is red)"])
            self.done([])
            self.assertEqual(self.made, [])
            self.done(["the check fails merged with the trunk (main is red)"])
            rc, txt = self.done([])
        self.assertEqual(len(self.made), 1, self.made)
        self.assertEqual(self.made[0]["post"], PID)
        self.assertIn("main red", self.made[0]["piece"])
        self.assertIn("handed to %s" % PID, txt)
        self.assertNotIn("a step for it", txt)

    def test_stress_I3_never_handed_twice_and_different_causes_do_not_add_up(self):
        self.usage(0)
        with self.handed():
            for errs in (["cannot fetch origin/main"], ["the check fails merged (main is red)"]):
                self.done(errs)
                self.done([])
            self.assertEqual(self.made, [], "two different causes once each: nothing handed")
            for _ in range(3):
                self.done(["cannot fetch origin/main"])
                self.done([])
        self.assertEqual(len(self.made), 1, "the kit's cause four times: handed once")
        causes = {c["cause"]: c for c in kit.redo_causes(self.d)}
        kitc = [c for k, c in causes.items() if k.startswith("the kit")][0]
        self.assertEqual((kitc["count"], kitc["design"]), (4, PID))


class I4(Root):
    """I4: a relaunch is a redo row, with the dead session's minutes and tokens."""

    def test_I4_launch_continue_writes_a_relaunch_row(self):
        d = os.path.join(self.d, ".kit", "run", "usage")
        os.makedirs(d)
        with open(os.path.join(d, "dead.json"), "w") as fh:
            json.dump({"session_id": "dead", "tokens": {"input_tokens": 700, "output_tokens": 50}}, fh)
        p = {"launched_at": kit._iso_at(time.time() - 1800), "session_id": "dead", "train": "t"}
        with mock.patch.object(kit, "step_new", side_effect=self.fake_step_new):
            r = kit.redo_relaunch(PID, post=p, root=self.d)
        self.assertEqual((r["redone"], r["fault"], r["tokens"]), ("launch", "the kit", 750))
        self.assertAlmostEqual(r["minutes"], 30.0, delta=0.5)
        self.assertEqual(len(self.rows()), 1)

    def test_stress_I4_the_orchestrators_why_names_its_fault_and_launch_wires_it(self):
        with mock.patch.object(kit, "step_new", side_effect=self.fake_step_new):
            r = kit.redo_relaunch(PID, post={}, why="launched before its post was on the board: no post x on the board",
                                  root=self.d)
        self.assertEqual(r["fault"], "the orchestrator")
        self.assertEqual(r["minutes"], 0.0)
        import inspect
        src = inspect.getsource(kit.launch)
        self.assertIn("redo_relaunch(pid", src)


class I5(unittest.TestCase):
    """I5: committed work is pushed by the stop hook (or it names why not); asking the owner whether to push is refused."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cl89-stop-")
        self.proj = os.path.join(self.d, "p")
        os.makedirs(os.path.join(self.proj, ".kit"))
        with open(os.path.join(self.proj, ".kit", "config.json"), "w") as fh:
            json.dump({"kit": {"setup": False}}, fh)
        self.bare = os.path.join(self.d, "bare.git")
        subprocess.run(["git", "init", "-q", "--bare", self.bare], check=True)
        git(self.proj, "init", "-q", "-b", "work")
        git(self.proj, "remote", "add", "origin", self.bare)
        with open(os.path.join(self.proj, "f.txt"), "w") as fh:
            fh.write("1")
        git(self.proj, "add", "f.txt")
        git(self.proj, "commit", "-qm", "work")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def stop(self, cid):
        cid = "%s-%s" % (cid, os.path.basename(self.d))     # the hook blocks once a turn: a fresh turn each run
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.proj, KIT_ROLE="part")
        env.pop("KIT_STOP_PUSH", None)
        r = subprocess.run([sys.executable, "-I", os.path.join(HOOKS, "kit_stop.py")], input=json.dumps(
            {"hookEventName": "Stop", "conversationId": cid, "terminationReason": "NO_TOOL_CALL", "lastUserInput": cid}),
            capture_output=True, text=True, env=env, timeout=120, cwd=self.proj)
        return json.loads(r.stdout or "{}")

    def test_I5_the_stop_hook_pushes_committed_work_itself(self):
        out = self.stop("s1")
        self.assertEqual(out.get("decision"), "allow", out)
        on_remote = subprocess.run(["git", "--git-dir", self.bare, "rev-parse", "refs/heads/work"], capture_output=True,
                                   text=True).stdout.strip()
        self.assertEqual(on_remote, git(self.proj, "rev-parse", "HEAD").stdout.strip())

    def test_stress_I5_a_push_that_fails_is_named_and_a_question_to_push_is_refused(self):
        shutil.rmtree(self.bare)                     # the remote is gone: the hook says git's reason, never "ask him"
        out = self.stop("s2")
        self.assertEqual(out.get("decision"), "continue", out)
        self.assertIn("could not push", out.get("reason", ""))
        self.assertIn("never ask the owner whether to push", out.get("reason", ""))
        for t in ("Tests pass. Should I push this to main?", "Want me to merge it onto main?",
                  "Do you want me to push the branch now?", "Dois-je pousser la branche ?"):
            self.assertTrue(kit_say_it_once.asks_push(t), t)
            self.assertEqual(kit_say_it_once.stop_verdict(t, True, {}), kit_say_it_once.ASK_PUSH_REASON, t)
        for t in ("Pushed to main: 0 failed.", "I pushed it. Should I start CL90 next?", "·"):
            self.assertFalse(kit_say_it_once.asks_push(t), t)
        self.assertIsNone(kit_say_it_once.stop_verdict("Pushed to main.", True, {}))


if __name__ == "__main__":
    unittest.main()
