"""LG1: any loop is caught, measured on the real loops first: the part stops, pushes and hands the decision to the orchestrator.

The owner's train goal (autonomy): "loops and red on main caught and fixed by themselves, the owner asked only for decisions".
Each test is named for its case of the LG1 intent (I1..I9) and has a stress variant written from his words, not from the
mechanism. I9 runs on real data: this repo's redo log and git history, and the calls of 38 real sessions (hashed, in
tests/data/lg1_calls.json.gz, labelled in tests/data/lg1_labels.json)."""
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
try:                    # guarded: without the guard (breaks: revert) each test fails by itself instead of none running
    import kit_loop  # noqa: E402
    import loop_replay  # noqa: E402
except ImportError:
    kit_loop = loop_replay = None

PID = "lg9-demo-step"
T0 = 1_800_000_000.0


def call(tool, t, cmd=None, out="", failed=False, path=None, ti=None):
    """A call as the hook keeps it."""
    if cmd is not None and ti is None:
        ti = {"command": cmd}
    if path is not None and ti is None:
        ti = {"file_path": path}
    return kit_loop.record(tool, ti or {}, out=out, failed=failed, t=t)


def run(calls, merges=None):
    """Feed calls one by one, as the hook does: every loop found, in order."""
    acc, seen, fires = [], set(), []
    for c in calls:
        acc = (acc + [c])[-kit_loop.WINDOW:]
        det = kit_loop.detect(acc, [m for m in (merges or []) if m <= c["t"] + 1], now=c["t"])
        if det and det["sig"] not in seen:
            seen.add(det["sig"])
            fires.append(dict(det, at=c["t"]))
    return fires


def done(t, why, failed=True):
    return call("Bash", t, "python3 -I .kit/kit.py done %s 2>&1 | tail -20" % PID,
                out=("NOT READY: %s\n  fix: %s" % (PID, why)) if failed else "OK: %s follows the post format" % PID, failed=False)


def git(cwd, *a, env=None):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, env=env)


class Guarded(unittest.TestCase):
    def setUp(self):
        if kit_loop is None or loop_replay is None:
            self.fail("no loop guard here (kit/hooks/kit_loop.py, scripts/loop_replay.py)")


class Temp(Guarded):
    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp(prefix="lg1-")
        os.makedirs(os.path.join(self.d, ".board", "memory"))
        self.env = {k: os.environ.pop(k, None) for k in ("KIT_NO_LEDGER", "KIT_NO_REDO", "KIT_POST", "KIT_LOOP")}

    def tearDown(self):
        for k, v in self.env.items():
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)


class I1RefusedAgain(Temp):
    def test_I1_done_refused_three_times_with_nothing_done_between_is_a_loop(self):
        # LG3 (the owner, 2026-12-04: "why is every single session running into a loop?"): done's own count no longer
        # stops a part for changing reasons; only the session's hook does, when nothing was done between (a blind retry)
        why = ["intent: no case marked [goal]", "intent: I1: no stress test of it failed", "breaks: revert has nothing to revert"]
        sts = [kit.redo_refused(PID, "done", [w], root=self.d, now=T0 + i, tokens=0) for i, w in enumerate(why)]
        self.assertEqual([bool(s["loop"]) for s in sts], [False, False, False])
        fires = run([done(T0 + i * 30, w) for i, w in enumerate(why)])
        self.assertEqual([f["kind"] for f in fires], ["refused again"])

    def test_stress_I1_a_pass_between_and_other_commands_are_not_a_loop(self):
        kit.redo_refused(PID, "done", ["intent: a"], root=self.d, now=T0, tokens=0)
        kit.redo_refused(PID, "done", ["breaks: b"], root=self.d, now=T0 + 1, tokens=0)
        with mock.patch.object(kit, "redo_raise", return_value=[]):
            kit.redo_passed(PID, "done", root=self.d, now=T0 + 2, tokens=0)
        st = kit.redo_refused(PID, "done", ["check: c"], root=self.d, now=T0 + 3, tokens=0)
        self.assertFalse(st["loop"])                                   # the pass started a new count
        for cmd in ("sync", "push"):
            self.assertFalse(kit.redo_refused(PID, cmd, ["x refused"], root=self.d, now=T0 + 4, tokens=0)["loop"])
        # the hook: refused, passed, refused, passed... is work, not a loop
        calls = []
        for i in range(4):
            calls += [done(T0 + i * 60, "intent: %d" % i), done(T0 + i * 60 + 30, "", failed=False)]
        self.assertEqual(run(calls), [])
        # and the same refusal twice is still NL1's loop, at once
        self.assertEqual([f["kind"] for f in run([done(T0, "pieces still open: 6"), done(T0 + 60, "pieces still open: 6")])],
                         ["same refusal"])


class I2Cycle(Temp):
    def sync(self, t):
        return call("Bash", t, "python3 -I .kit/kit.py artifact sync --post %s 2>&1 | tail -4" % PID, out="Sent: 0 writes")

    def batch(self, t, v):
        return call("ArtifactData", t, ti={"action": "batch", "writes": [{"doc_id": PID, "if_version": v}]},
                    out="db batch write failed (version_mismatch): nothing was written", failed=True)

    def test_I2_sync_write_refused_sync_goes_round_whatever_its_inputs(self):
        calls = []
        for i in range(3):
            calls += [self.sync(T0 + i * 20), call("Read", T0 + i * 20 + 5, path="/x/%d.json" % i), self.batch(T0 + i * 20 + 10, 9 + i)]
        fires = run(calls)
        self.assertTrue(fires)                    # the same write refused 3 times is caught at the third, as a refusal or a cycle
        self.assertIn(fires[0]["kind"], ("cycle", "refused again", "same refusal"))
        self.assertEqual(fires[0]["at"], T0 + 50)

    def test_stress_I2_pull_merge_push_refused_with_varying_messages(self):
        calls = []
        for i in range(3):
            t = T0 + i * 40
            calls += [call("Bash", t, "git fetch -q origin main"),
                      call("Bash", t + 5, "git merge --no-edit -m 'take trunk %d' origin/main" % i, out="Merge made"),
                      call("Bash", t + 10, "git push -u origin lg9", failed=True,
                           out=["! [rejected] lg9 (fetch first)", "! [remote rejected] lg9 (stale info)", "error: failed to push some refs"][i])]
        self.assertIn("cycle", [f["kind"] for f in run(calls)])
        # an edit in each round is an attempt, not a loop
        calls = []
        for i in range(4):
            t = T0 + i * 40
            calls += [call("Edit", t, path="/r/kit.py"), call("Bash", t + 5, "git push -u origin lg9",
                                                              out="! [rejected] lg9 (fetch first)", failed=True)]
        self.assertEqual([f for f in run(calls) if f["kind"] == "cycle"], [])


class I3TrunkChase(Temp):
    def test_I3_the_trunk_merged_in_three_times_within_two_hours(self):
        c = call("Bash", T0 + 3600, "git merge origin/main", out="Merge made")
        det = kit_loop.detect([c], [T0, T0 + 1800, T0 + 3600], now=T0 + 3600)
        self.assertEqual(det["kind"], "trunk chase")
        # from a real git repo: three merges of main into the branch
        d = self.d
        git(d, "init", "-q", "-b", "main")
        open(os.path.join(d, "a"), "w").write("0")
        git(d, "add", "a")
        git(d, "commit", "-qm", "base")
        git(d, "checkout", "-qb", "lg9")
        for i in range(3):
            git(d, "checkout", "-q", "main")
            open(os.path.join(d, "m%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "trunk %d" % i)
            git(d, "checkout", "-q", "lg9")
            open(os.path.join(d, "b%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "work %d" % i)
            git(d, "merge", "--no-edit", "-q", "main", "-m", "Merge branch 'main' into lg9")
        self.assertEqual(len(kit_loop.trunk_merges(d)), 3)

    def test_stress_I3_spread_out_or_another_branch_is_not_a_chase(self):
        c = call("Bash", T0 + 4 * 3600, "git merge origin/main", out="Merge made")
        self.assertIsNone(kit_loop.detect([c], [T0, T0 + 2 * 3600, T0 + 4 * 3600], now=T0 + 4 * 3600))
        d = self.d
        git(d, "init", "-q", "-b", "main")
        open(os.path.join(d, "a"), "w").write("0")
        git(d, "add", "a")
        git(d, "commit", "-qm", "base")
        git(d, "checkout", "-qb", "lg9")
        for i in range(3):
            git(d, "checkout", "-qb", "side%d" % i, "main")
            open(os.path.join(d, "s%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "side %d" % i)
            git(d, "checkout", "-q", "lg9")
            git(d, "merge", "--no-edit", "-q", "side%d" % i)
        self.assertEqual(kit_loop.trunk_merges(d), [])


    def test_stress_I3_trunk_merges_of_other_branches_landed_on_main_do_not_count(self):
        # CL64, 2026-12-04: branches that merged main and then landed on main by fast-forward brought their
        # "Merge ... main into X" commits into main's first-parent line; one merge of main into CL64 then read as three
        d = self.d
        git(d, "init", "-q", "-b", "main")
        open(os.path.join(d, "a"), "w").write("0")
        git(d, "add", "a")
        git(d, "commit", "-qm", "base")
        for i in range(2):
            git(d, "checkout", "-qb", "other%d" % i, "main")
            open(os.path.join(d, "o%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "other %d" % i)
            git(d, "checkout", "-q", "main")
            open(os.path.join(d, "t%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "trunk %d" % i)
            git(d, "checkout", "-q", "other%d" % i)
            git(d, "merge", "--no-edit", "-q", "main", "-m", "Merge remote-tracking branch 'origin/main' into other%d" % i)
            git(d, "checkout", "-q", "main")
            git(d, "merge", "-q", "--ff-only", "other%d" % i)
        git(d, "checkout", "-qb", "cl64")      # CL64 starts from a main that already holds those merges
        open(os.path.join(d, "c"), "w").write("c")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "cl64 work")
        git(d, "checkout", "-q", "main")
        open(os.path.join(d, "t9"), "w").write("9")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "trunk 9")
        git(d, "checkout", "-q", "cl64")
        git(d, "merge", "--no-edit", "-q", "main", "-m", "Merge remote-tracking branch 'origin/main' into cl64")
        self.assertEqual(len(kit_loop.trunk_merges(d)), 1)

    def test_stress_I3_a_stale_trunk_ref_still_counts_only_merges_into_this_branch(self):
        # orchestrator 6, 2026-12-04: a web part merges main by URL, its origin/main ref stays at its clone; once its
        # branch fast-forwarded onto main, other branches' merges sat on its first-parent line and RF1, RG2 and
        # RED-EM2-3 all stopped on the same three merges (11:45, 11:56, 12:07) that were never theirs
        d = self.d
        git(d, "init", "-q", "-b", "main")
        open(os.path.join(d, "a"), "w").write("0")
        git(d, "add", "a")
        git(d, "commit", "-qm", "base")
        git(d, "branch", "stale")                        # the part's trunk ref, frozen at its clone
        for i in range(3):
            git(d, "checkout", "-qb", "other%d" % i, "main")
            open(os.path.join(d, "o%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "other %d" % i)
            git(d, "checkout", "-q", "main")
            open(os.path.join(d, "t%d" % i), "w").write(str(i))
            git(d, "add", "-A")
            git(d, "commit", "-qm", "trunk %d" % i)
            git(d, "checkout", "-q", "other%d" % i)
            git(d, "merge", "--no-edit", "-q", "main", "-m", "Merge remote-tracking branch 'origin/main' into other%d" % i)
            git(d, "checkout", "-q", "main")
            git(d, "merge", "-q", "--ff-only", "other%d" % i)
        git(d, "checkout", "-qb", "rf1")
        git(d, "branch", "-f", "main", "stale")          # main/origin-main as the part sees it: stale
        self.assertEqual(kit_loop.trunk_merges(d), [])
        open(os.path.join(d, "r"), "w").write("r")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "rf1 work")
        git(d, "checkout", "-q", "other2")
        open(os.path.join(d, "t9"), "w").write("9")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "trunk 9")
        git(d, "checkout", "-q", "rf1")
        git(d, "merge", "--no-edit", "-q", "other2", "-m", "Merge branch 'main' of https://github.com/x/y into rf1")
        self.assertEqual(len(kit_loop.trunk_merges(d)), 1)

class I4Relaunch(Temp):
    def test_I4_a_step_relaunched_twice_in_a_day_is_a_loop(self):
        p = {"launched_at": kit._iso_at(T0 - 600), "train": "t"}
        with mock.patch.object(kit, "redo_raise", return_value=[]):
            r1 = kit.redo_relaunch(PID, post=p, root=self.d, now=T0)
            r2 = kit.redo_relaunch(PID, post=p, root=self.d, now=T0 + 5)
        self.assertNotIn("loop", r1)
        self.assertEqual(r2["loop"]["kind"], "relaunch")
        self.assertIn("2 times", r2["loop"]["why"])

    def test_stress_I4_relaunches_days_apart_and_other_steps_are_not(self):
        with mock.patch.object(kit, "redo_raise", return_value=[]):
            kit.redo_relaunch(PID, post={"launched_at": kit._iso_at(T0 - 600)}, root=self.d, now=T0)
            kit.redo_relaunch("lg8-other", post={"launched_at": kit._iso_at(T0 - 600)}, root=self.d, now=T0 + 10)
            r = kit.redo_relaunch(PID, post={"launched_at": kit._iso_at(T0)}, root=self.d, now=T0 + 30 * 3600)
        self.assertNotIn("loop", r)


class I5Normal(Temp):
    def test_I5_edit_and_rerun_tests_until_green_is_never_stopped(self):
        calls = []
        for i in range(8):
            t = T0 + i * 60
            calls += [call("Edit", t, path="/r/kit/hooks/kit_loop.py"),
                      call("Bash", t + 20, "python3 -m unittest tests/test_lg1_loop_guard.py",
                           out="FAILED (failures=1)" if i < 7 else "OK", failed=i < 7)]
        self.assertEqual(run(calls), [])

    def test_stress_I5_one_board_write_retry_as_the_kit_says_and_long_reads(self):
        calls = []
        for i in range(4):                     # each write refused once, retried pinned to the version named, passes
            t = T0 + i * 100
            calls += [call("ArtifactData", t, ti={"action": "update", "doc_id": PID, "if_version": i},
                           out="version_mismatch: now at %d" % (i + 1), failed=True),
                      call("ArtifactData", t + 10, ti={"action": "update", "doc_id": PID, "if_version": i + 1},
                           out="Database update committed")]
        for i in range(30):                    # reading many files, grepping: never a loop
            calls.append(call("Bash", T0 + 1000 + i, "grep -n loop kit/hooks/f%d.py" % i, out="12: loop"))
        self.assertEqual(run(calls), [])


class I6PartStops(Temp):
    def payload(self, ev, name, ti, error=None, resp=None):
        d = {"hook_event_name": ev, "tool_name": name, "tool_input": ti, "session_id": "s-lg1", "cwd": self.d}
        if error is not None:
            d["error"] = error
        if resp is not None:
            d["tool_response"] = resp
        return d

    def hook(self, data):
        os.environ["CLAUDE_PROJECT_DIR"] = self.d
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hooks", "kit_loop.py")], input=json.dumps(data),
                           capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=self.d))
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def test_I6_a_part_in_a_loop_is_stopped_until_it_reports(self):
        os.environ["KIT_POST"] = PID
        cmd = {"command": "python3 -I .kit/kit.py done %s" % PID}
        said = [self.hook(self.payload("PostToolUseFailure", "Bash", cmd, error="Exit code 1\nNOT READY: %s\n  fix: %s" % (PID, w)))
                for w in ("intent: a", "breaks: b", "check: c")]
        ctx = said[-1]["hookSpecificOutput"]["additionalContext"]
        self.assertIn("LOOP (refused again)", ctx)
        self.assertIn("kit.py loop %s" % PID, ctx)
        self.assertEqual(said[0], {})
        deny = self.hook(self.payload("PreToolUse", "Edit", {"file_path": "/x.py"}))
        self.assertEqual(deny["hookSpecificOutput"]["permissionDecision"], "deny")
        loop_cmd = {"command": 'python3 -I .kit/kit.py loop %s --kind "refused again"' % PID}   # OF1: as the line says
        self.assertIn(loop_cmd["command"].split(".kit/", 1)[1], ctx)
        self.assertEqual(self.hook(self.payload("PreToolUse", "Bash", loop_cmd)), {})
        self.assertEqual(self.hook(self.payload("PreToolUse", "mcp__claude-code-remote__send_message", {"message": "Loop: check post"})), {})
        self.hook(self.payload("PostToolUse", "Bash", loop_cmd, resp={"stdout": "loop on %s: refused again" % PID}))
        self.assertEqual(self.hook(self.payload("PreToolUse", "Edit", {"file_path": "/x.py"})), {})
        found = json.load(open(os.path.join(self.d, ".kit", "run", "loop", "post-%s.json" % PID)))
        self.assertEqual(found["kind"], "refused again")

    def test_stress_I6_reporting_or_deciding_a_loop_never_counts_as_a_refusal(self):
        # LG1 on itself: `kit.py loop --decide` printed "refused again" and the guard counted it as a fourth refusal
        out = "loop on %s: refused again (done refused 3 times), decision continue\n  evidence: NOT READY: x" % PID
        calls = [done(T0, "intent: a"), done(T0 + 30, "breaks: b"),
                 call("Bash", T0 + 60, "python3 -I .kit/kit.py loop %s --decide continue" % PID, out=out)]
        self.assertFalse(calls[-1]["fail"])
        self.assertEqual(run(calls), [])

    def test_stress_I6_not_a_part_is_told_never_stopped_and_loop_report_writes_and_pushes(self):
        cmd = {"command": "git status"}
        for _ in range(kit_loop.SAME_CALL):
            out = self.hook(self.payload("PostToolUse", "Bash", cmd, resp={"stdout": "On branch lg9"}))
        self.assertIn("LOOP (same call)", out["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("kit.py loop", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.hook(self.payload("PreToolUse", "Edit", {"file_path": "/x.py"})), {})
        # kit.py loop: kind + evidence on the post, branch checkpointed with push, the one line for the orchestrator
        os.makedirs(os.path.join(self.d, ".kit", "run", "loop"), exist_ok=True)
        json.dump({"kind": "cycle", "why": "sync -> write refused, 3 times round", "evidence": ["a", "b"]},
                  open(os.path.join(self.d, ".kit", "run", "loop", "post-%s.json" % PID), "w"))
        writes, cks = [], []
        fake_ck = lambda **k: cks.append(k) or {"ok": True, "branch": "lg9", "sha": "abc1234", "pushed": True}  # noqa: E731
        fake_w = lambda pid, f, **k: writes.append((pid, f)) or {"ok": True, "post": pid, "data": {"orchestrator": "session_O"}}  # noqa: E731
        with mock.patch.object(kit, "checkpoint", side_effect=fake_ck), mock.patch.object(kit, "_owner_write", side_effect=fake_w), \
                mock.patch.object(kit, "_redo_off", return_value=True):
            r = kit.loop_report(PID, root=self.d)
        self.assertTrue(cks[0]["push"] and cks[0]["stamp"] and cks[0]["on_step_branch"])
        self.assertEqual(writes[0][1]["loop"]["kind"], "cycle")
        self.assertEqual(writes[0][1]["loop"]["decision"], "pending")
        self.assertEqual(r["send"], "Loop: check post %s" % PID)
        self.assertIn('"Loop: check post %s"' % PID, kit.loop_text(r))


class I7Orchestrator(Temp):
    def test_I7_resume_lists_open_loops_with_kind_evidence_and_decision(self):
        posts = {PID: {"part": "LG9", "status": "in progress", "loop": {"kind": "trunk chase", "why": "merged 3 times in 50 min",
                                                                         "at": "2026-12-04T10:00:00Z", "evidence": ["merge at 09:10"],
                                                                         "decision": "pending"}}}
        text = "\n".join(kit.loop_lines(posts))
        self.assertIn("LOOP trunk chase", text)
        self.assertIn("wait for the running steps", text)
        self.assertIn("merge at 09:10", text)
        self.assertIn("kit.py loop %s --decide" % PID, text)
        self.assertIn(("loops", "Loops: parts stopped, waiting for your decision"), kit.RESUME_SECTIONS)

    def test_stress_I7_decided_dropped_and_unknown_kinds(self):
        lp = {"kind": "something new", "why": "?", "decision": "pending"}
        posts = {"a-1": {"loop": dict(lp, decision="wait")}, "b-2": {"status": "dropped", "loop": lp}, "c-3": {"loop": lp}}
        text = "\n".join(kit.loop_lines(posts))
        self.assertNotIn("a-1", text)
        self.assertNotIn("b-2", text)
        self.assertIn("read the evidence", text)
        self.assertFalse(kit.loop_decide(PID, "retry-forever")["ok"])


class I9RealLoops(Guarded):
    """His goal on real data: this repo's redo log, its git history and 38 real sessions."""

    def test_I9_new_guard_catches_90_percent_of_real_loops_and_fires_at_most_once_on_20_normal_sessions(self):
        b = loop_replay.bars()
        self.assertGreaterEqual(b["loops"], 40)
        self.assertGreaterEqual(b["caught"] / b["loops"], 0.9, b["missed"])
        self.assertGreaterEqual(b["normal"], 20)
        self.assertLessEqual(b["normal_fired"], 1, b["normal_fired_ids"])
        self.assertLess(b["nl1"], b["caught"])                 # the old guards missed most of them

    def test_stress_I9_a_loop_put_into_a_real_normal_session_is_caught_where_it_starts(self):
        calls = loop_replay.load_calls()
        labels = loop_replay.load_labels()
        sid = next(s for s, lab in sorted(labels.items()) if lab.get("loop") is False and len(calls.get(s, [])) > 50)
        real = [dict(c, t=loop_replay.ts(c["t"]), cmd="", out="") for c in calls[sid]]
        mid = len(real) // 2
        t = real[mid]["t"]
        inj = [dict(done(t + i, w), t=t + i) for i, w in enumerate(("intent: a", "breaks: b", "check: c"))]
        fires = run(real[:mid] + inj)
        self.assertTrue(any(f["kind"] == "refused again" and f["at"] == t + 2 for f in fires), fires)
        self.assertEqual(run(real[:mid]), [])


if __name__ == "__main__":
    unittest.main()
