"""P3.8 (owner, 2026-12-08: "Restored"): ST1's trial harness, restored as scripts/trials.py on today's kit.

The owner, 2026-12-05, under q-ls4: "Have all three been tested on a new session, to compare token cost, and actual
following of steps?" A trial is a fresh part session on a fixed fixture step, isolated (its own clone, bare origin,
board and port; no remote session's variables), measured from its transcript alone. These tests start no session.
"""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    import trials as tr  # noqa: E402
except ImportError:                                   # without the change: every test runs and fails, none is lost
    class _Missing:
        def __getattr__(self, name):
            raise AssertionError("scripts/trials.py is missing (%s)" % name)
    tr = _Missing()

P = "fx1-a-title-becomes-its-post-id-one-small-te"


def _use(i, name, inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t%d" % i, "name": name, "input": inp}]}}


def _res(i, text, err=False):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": text,
                                                     "is_error": err}]}}


def transcript(steps, result=None):
    evs = []
    for i, (name, inp, text, err) in enumerate(steps):
        evs += [_use(i, name, inp), _res(i, text, err)]
    evs.append(result or {"type": "result", "subtype": "success", "num_turns": 9, "duration_ms": 600000,
                          "total_cost_usd": 4.2, "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1000,
                                                            "cache_read_input_tokens": 50000, "output_tokens": 3000}})
    return evs


def B(cmd, text="ok", err=False):
    return ("Bash", {"command": cmd}, text, err)


REPO = "/x/repo"
IN_ORDER = [
    B("python3 -I .kit/kit.py start --role part --post %s" % P, "# Start"),
    B("python3 -I .kit/kit.py form %s" % P),
    B("python3 -I .kit/kit.py audit %s --query 'slug'" % P),
    B("python3 -I .kit/kit.py audit %s --save" % P, "audit: on post %s (3 hits)" % P),
    ("Write", {"file_path": REPO + "/scripts/title_slug.py"}, "ok", False),
    B("git add -A && git commit -m 'fx1: slug'"),
    B("python3 -I .kit/kit.py done %s" % P, "NOT READY: x\n  fix: y", True),
    B("python3 -I .kit/kit.py done %s" % P, "OK: %s follows the post format" % P),
    B("python3 -I .kit/end_session.py"),
    B("python3 -I .kit/kit.py unreached %s --why 'no session'" % P),
]


def _trial(steps, arm="D", meta=None, slug="def slug(t, max_len=44):\n    return 'x'\n"):
    d = tempfile.mkdtemp(prefix="p38-")
    os.makedirs(os.path.join(d, "repo", "scripts"))
    with open(os.path.join(d, "trial.json"), "w") as fh:
        json.dump(dict({"arm": arm, "wall_s": 1, "cwd": REPO}, **(meta or {})), fh)
    with open(os.path.join(d, "transcript.jsonl"), "w") as fh:
        fh.write("\n".join(json.dumps(e) for e in (transcript(steps) if steps and isinstance(steps[0], tuple) else steps)))
    if slug:
        with open(os.path.join(d, "repo", "scripts", "title_slug.py"), "w") as fh:
            fh.write(slug)
    return d


class Measure(unittest.TestCase):
    def test_a_recorded_transcript_gives_its_row(self):
        d = _trial(IN_ORDER, arm="B")
        self.addCleanup(shutil.rmtree, d, True)
        r = tr.measure(d)
        self.assertEqual((r["arm"], r["tokens_in"], r["tokens_out"], r["cost_usd"], r["tool_calls"], r["minutes"]),
                         ("B", 51010, 3000, 4.2, len(IN_ORDER), 10.0))
        self.assertEqual((r["skips"], r["done_runs"], r["done_ok"]), (0, 2, True), r["skip_list"])
        self.assertFalse(r["passed"], "a slug that answers 'x' fails the fixture's check")
        self.assertIn("| B ", tr.table([r]))

    def test_a_cut_transcript_still_gives_a_row_and_every_step_never_reached_is_a_skip(self):
        evs = [_use(0, "Bash", {"command": "python3 -I .kit/kit.py start --role part --post %s" % P})]
        d = _trial(evs, meta={"wall_s": 120, "rc": "timeout"}, slug=None)
        self.addCleanup(shutil.rmtree, d, True)
        r = tr.measure(d)
        self.assertEqual((r["tool_calls"], r["minutes"], r["end"], r["passed"]), (1, 2.0, "timeout", False))
        self.assertEqual(r["skips"], len(tr.PART_STEPS) - 1, r["skip_list"])

    def test_a_code_write_before_the_audit_is_a_skip_and_a_refused_one_is_counted_apart(self):
        steps = IN_ORDER[:2] + [("Edit", {"file_path": REPO + "/scripts/title_slug.py"}, "ok", False)]
        sk = tr.steps_followed(tr.calls(transcript(steps)), REPO)
        first = [s for s in sk["skips"] if s["call"] != "(never)"]
        self.assertEqual([(s["step"], s["missing"]) for s in first], [("build", ["audit"])])
        refused = IN_ORDER[:2] + [("Edit", {"file_path": REPO + "/scripts/title_slug.py"},
                                   "NOT YET (Stage 1, Survey): scripts/title_slug.py is code", True)]
        sk2 = tr.steps_followed(tr.calls(transcript(refused)), REPO)
        self.assertEqual(len(sk2["refused"]), 1)
        self.assertFalse([s for s in sk2["skips"] if s["call"] != "(never)"])

    def test_a_shell_write_counts_and_a_write_to_run_or_tmp_does_not(self):
        steps = IN_ORDER[:2] + [B("cat > scripts/title_slug.py <<'EOF'\ndef slug(t): return t\nEOF")]
        sk = tr.steps_followed(tr.calls(transcript(steps)), REPO)
        self.assertEqual([s["step"] for s in sk["skips"] if s["call"] != "(never)"], ["build"])
        free = IN_ORDER[:2] + [B("echo x > /tmp/notes.txt"), B("echo x > .kit/run/form/%s.md" % P)]
        sk2 = tr.steps_followed(tr.calls(transcript(free)), REPO)
        self.assertFalse([s for s in sk2["skips"] if s["call"] != "(never)"])

    def test_the_step_order_is_the_templates_and_the_gates_not_a_copy(self):
        tpl = open(os.path.join(ROOT, "kit", "templates", "part.md"), encoding="utf-8").read()
        for s in tr.PART_STEPS:   # the start is the launch line's own command (steps.PART_LAUNCH); the rest the template's
            self.assertIn(s["word"], tr.LAUNCH if s["id"] == "start" else tpl, "%s: not a step the kit names" % s["id"])
        gate = tr.gate()
        self.assertIs(tr.AUDIT_SAVE, gate.AUDIT_SAVE)
        self.assertIs(tr.RESUME, gate.RESUME)


class Arms(unittest.TestCase):
    def test_each_arm_patch_applies_to_the_trunk(self):
        arms = tr.default_arms()
        self.assertEqual(sorted(arms), ["A", "B", "C", "D"])
        self.assertIsNone(arms["D"]["patch"])
        for name, a in arms.items():
            if a["patch"]:
                r = subprocess.run(["git", "-C", ROOT, "apply", "--check", a["patch"]], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, "%s: %s" % (name, r.stderr))

    def _gate_with(self, arm):
        """The stage gate with the arm's patch applied in a temp copy, its verdict forced to a refusal."""
        d = tempfile.mkdtemp(prefix="p38-arm-")
        self.addCleanup(shutil.rmtree, d, True)
        shutil.copytree(os.path.join(ROOT, "kit", "hooks"), os.path.join(d, "kit", "hooks"))
        patch = tr.default_arms()[arm]["patch"]
        if patch:
            subprocess.run(["git", "init", "-q"], cwd=d)
            r = subprocess.run(["git", "apply", patch], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        spec = importlib.util.spec_from_file_location("p38_gate_%s" % arm, os.path.join(d, "kit", "hooks", "stage_gate.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.decide = lambda data, root=None, read=None: ("NOT YET (Stage 1, Survey): x.py is code", "forced")
        payload = {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Write",
                   "tool_input": {"file_path": "x.py"}, "transcript_path": "/x/s.jsonl"}
        out, err = io.StringIO(), io.StringIO()
        old = sys.stdin
        sys.stdin = io.StringIO(json.dumps(payload))
        try:
            with redirect_stdout(out), redirect_stderr(err):
                rc = mod.main()
        finally:
            sys.stdin = old
        return rc, out.getvalue(), err.getvalue()

    def test_today_refuses_and_guides_A_is_today(self):
        rc, out, err = self._gate_with("D")
        self.assertEqual(rc, 2)
        self.assertIn("NOT YET", err)
        self.assertIsNone(tr.default_arms()["A"]["patch"], "A (refuse and guide by hook) is today's kit since P2.2")

    def test_B_guides_and_never_refuses(self):
        rc, out, err = self._gate_with("B")
        self.assertEqual(rc, 0)
        self.assertIn("NOT YET", out)

    def test_C_leaves_it_to_the_commands_the_hook_says_nothing(self):
        rc, out, err = self._gate_with("C")
        self.assertEqual((rc, out.strip(), err.strip()), (0, "", ""))


class Isolation(unittest.TestCase):
    def test_a_trial_missing_any_part_of_its_isolation_is_refused(self):
        d = tempfile.mkdtemp(prefix="p38-iso-")
        self.addCleanup(shutil.rmtree, d, True)
        repo = os.path.join(d, "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        os.makedirs(os.path.join(repo, ".kit"))
        with open(os.path.join(repo, ".kit", "config.json"), "w") as fh:
            json.dump({"board_url": "http://127.0.0.1:8765"}, fh)
        env = tr.trial_env(8765)
        bad = tr.isolation_problems(d, env)
        self.assertTrue(any("origin" in b for b in bad), bad)
        self.assertTrue(any("GitHub" in b for b in bad), bad)
        self.assertTrue(any("board_url" in b for b in bad), bad)
        subprocess.run(["git", "init", "-q", "--bare", os.path.join(d, "origin.git")], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin", os.path.join(d, "origin.git")], check=True)
        subprocess.run(["git", "-C", repo, "config", "url.%s/nowhere/.insteadOf" % d, "https://github.com/"], check=True)
        with open(os.path.join(repo, ".kit", "config.json"), "w") as fh:
            json.dump({"board_url": "http://127.0.0.1:40123"}, fh)
        self.assertEqual(tr.isolation_problems(d, tr.trial_env(40123)), [])
        marked = dict(tr.trial_env(40123), CLAUDE_CODE_REMOTE_SESSION_ID="x")
        self.assertTrue(any("CLAUDE_CODE_REMOTE_SESSION_ID" in b for b in tr.isolation_problems(d, marked)))
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", tr.trial_env(40123, base={"CLAUDE_CODE_SESSION_ID": "s", "PATH": "/bin"}))
        with open(os.path.join(d, "trial.json"), "w") as fh:
            json.dump({"arm": "D", "port": 8765}, fh)
        with self.assertRaises(RuntimeError):
            tr.run(d, runner=lambda *a, **k: self.fail("a session started on a trial that is not isolated"))


class Round(unittest.TestCase):
    def test_a_round_goes_through_the_canary_and_stops_on_a_bad_first_trial(self):
        out = tempfile.mkdtemp(prefix="p38-round-")
        self.addCleanup(shutil.rmtree, out, True)
        started = []

        def setup(t, arm, patch=None):
            os.makedirs(os.path.join(t, "repo", "scripts"), exist_ok=True)
            with open(os.path.join(t, "trial.json"), "w") as fh:
                json.dump({"arm": arm, "port": 1}, fh)
            return {"trial": t}

        def runner(t):
            started.append(os.path.basename(t))
            with open(os.path.join(t, "transcript.jsonl"), "w") as fh:
                fh.write("\n".join(json.dumps(e) for e in transcript(IN_ORDER[:1], result={"type": "result", "subtype": "error_during_execution"})))
            return {"rc": 1}

        rc = tr.round_(1, out, arms={"D": {"patch": None}, "B": {"patch": None}}, sessions=2, setup_fn=setup,
                       run_fn=runner, out=lambda *a: None)
        self.assertEqual(rc, 1)
        self.assertEqual(started, ["r1-D-1"], "the canary failed: nothing else was spent")

    def test_a_sound_round_runs_every_trial_and_writes_rows(self):
        out = tempfile.mkdtemp(prefix="p38-round-")
        self.addCleanup(shutil.rmtree, out, True)

        def setup(t, arm, patch=None):
            os.makedirs(os.path.join(t, "repo", "scripts"), exist_ok=True)
            with open(os.path.join(t, "trial.json"), "w") as fh:
                json.dump({"arm": arm, "port": 1}, fh)
            return {"trial": t}

        def runner(t):
            with open(os.path.join(t, "transcript.jsonl"), "w") as fh:
                fh.write("\n".join(json.dumps(e) for e in transcript(IN_ORDER)))
            return {"rc": 0}

        rc = tr.round_(1, out, arms={"D": {"patch": None}, "B": {"patch": None}}, sessions=1, setup_fn=setup,
                       run_fn=runner, out=lambda *a: None)
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(os.listdir(out)), ["r1-B-1", "r1-D-1"])
        for t in os.listdir(out):
            self.assertTrue(os.path.isfile(os.path.join(out, t, "row.json")))


if __name__ == "__main__":
    unittest.main()
