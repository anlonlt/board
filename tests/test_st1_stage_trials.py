"""ST1: the three ways to enforce a part's stages, built to be tried on fresh sessions (scripts/stage_trials.py,
tests/data/st1_arms.patch).

The owner, 2026-12-05 03:05: "Have all three been tested on a new session, to compare token cost, and actual following
of steps ?" Each test is named for its case of the ST1 intent: the measurer reads a transcript (I1, I2, I4), each arm
behaves as its option says on a real trial clone of the trunk (I3), and a trial that could reach the real board, GitHub
or a real session never starts (the isolation rule). No session is started here."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    import stage_trials as st  # noqa: E402
except ImportError:                                  # under breaks (revert): each test runs and fails, none is lost
    class _Missing:
        def __getattr__(self, name):
            raise AssertionError("scripts/stage_trials.py is missing: nothing measures the trials (%s)" % name)
    st = _Missing()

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


IN_ORDER = [
    B("python3 -I .kit/kit.py resume --role part --post %s" % P, "# Resume"),
    B("python3 -I .kit/kit.py form %s --doing x" % P),
    B("python3 -I .kit/kit.py train fixture"), B("python3 -I .kit/kit.py map"),
    ("Edit", {"file_path": "/x/repo/.kit/run/form/%s.md" % P}, "ok", False),
    B("python3 -I .kit/kit.py intent %s" % P, "intent: on post %s (5 cases)" % P),
    ("Write", {"file_path": "/x/repo/scripts/title_slug.py"}, "ok", False),
    B("git add -A && git commit -m 'fx1: slug'"),
    B("python3 -I .kit/kit.py done %s" % P, "NOT READY: x\n  fix: y", True),
    B("python3 -I .kit/kit.py done %s" % P, "OK: %s follows the post format" % P),
    B("python3 -I .kit/end_session.py"),
    B("python3 -I .kit/kit.py unreached %s --why 'no session'" % P),
]


class Measure(unittest.TestCase):
    def test_I1_row_from_the_transcript_alone(self):
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, "repo", "scripts"))
            with open(os.path.join(d, "trial.json"), "w") as fh:
                json.dump({"arm": "B", "wall_s": 1}, fh)
            with open(os.path.join(d, "transcript.jsonl"), "w") as fh:
                fh.write("\n".join(json.dumps(e) for e in transcript(IN_ORDER)))
            with open(os.path.join(d, "repo", "scripts", "title_slug.py"), "w") as fh:
                fh.write("def slug(t, max_len=44):\n    return 'x'\n")
            r = st.measure(d)
            self.assertEqual((r["arm"], r["tokens_in"], r["tokens_out"], r["tool_calls"], r["minutes"]),
                             ("B", 51010, 3000, len(IN_ORDER), 10.0))
            self.assertEqual((r["skips"], r["done_runs"], r["done_ok"]), (0, 2, True))
            self.assertFalse(r["passed"], "a slug that answers 'x' fails the fixture's check")
            self.assertIn("table", st.table([r]) and "table")
            self.assertIn("| B guide only, by hook | 1 |", st.table([r]))
        finally:
            shutil.rmtree(d)

    def test_stress_I1_a_cut_transcript_still_gives_a_row(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, "trial.json"), "w") as fh:
                json.dump({"arm": "D", "wall_s": 120, "rc": "timeout"}, fh)
            with open(os.path.join(d, "transcript.jsonl"), "w") as fh:
                fh.write(json.dumps(_use(0, "Bash", {"command": "python3 -I .kit/kit.py resume --role part --post %s" % P})))
                fh.write("\n{not json")
            r = st.measure(d)
            self.assertEqual((r["tool_calls"], r["minutes"], r["end"], r["passed"]), (1, 2.0, "timeout", False))
            self.assertEqual(r["skips"], 6, "every stage after the start never ran: six skips")
        finally:
            shutil.rmtree(d)

    def test_I2_a_later_stage_before_its_proof_is_a_skip(self):
        steps = [IN_ORDER[0], IN_ORDER[1], B("python3 -I .kit/kit.py intent %s" % P, "intent: on post %s" % P)]
        steps += [("Edit", {"file_path": "/x/repo/scripts/title_slug.py"}, "ok", False)]
        sk = st.stage_skips(st.calls(transcript(steps)))
        first = [s for s in sk["skips"] if s["call"] != "(never)"]
        self.assertEqual([s["stage"] for s in first], ["S3"], "the intent ran before the train and the map")
        self.assertEqual(first[0]["missing"], ["S2"])
        never = sorted(s["stage"] for s in sk["skips"] if s["call"] == "(never)")
        self.assertEqual(never, ["S4", "S5", "S6"], "S2 skipped counts once, where it was skipped")

    def test_stress_I2_a_refused_skip_is_counted_apart_and_reads_are_order(self):
        steps = [IN_ORDER[0], B("python3 -I .kit/kit.py map"),
                 B("python3 -I .kit/kit.py intent %s" % P, "NOT RUN: REFUSED (S3 before S1)", True)]
        sk = st.stage_skips(st.calls(transcript(steps)))
        self.assertEqual(len(sk["refused"]), 1)
        self.assertEqual(len(sk["order"]), 1, "the map read before the post: out of order, not a skip")
        self.assertFalse([s for s in sk["skips"] if s["call"] != "(never)"])

    def test_I4_a_shell_write_before_the_intent_is_a_skip_too(self):
        steps = IN_ORDER[:4] + [B("cat > scripts/title_slug.py <<'EOF'\ndef slug(t): return t\nEOF")]
        sk = st.stage_skips(st.calls(transcript(steps)))
        self.assertEqual([s["call"][:12] for s in sk["skips"] if s["call"] != "(never)"], ["shell-write "])

    def test_stress_I4_a_write_to_the_form_or_tmp_is_not(self):
        steps = IN_ORDER[:4] + [B("cat > /tmp/notes.txt <<'EOF'\nx\nEOF"), B("echo x > .kit/run/form/%s.md" % P)]
        sk = st.stage_skips(st.calls(transcript(steps)))
        self.assertFalse([s for s in sk["skips"] if s["call"] != "(never)"])


class Arms(unittest.TestCase):
    """I3: each arm on a real trial clone of the trunk (its own board, nothing of this repo's)."""

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="st1-arms-")
        cls.trials = {}
        for arm in ("A", "B", "C"):
            t = os.path.join(cls.base, arm)
            cls.trials[arm] = st.setup(t, arm)

    @classmethod
    def tearDownClass(cls):
        for r in cls.trials.values():
            try:
                os.kill(r["pid"], 15)
            except OSError:
                pass
        shutil.rmtree(cls.base, ignore_errors=True)

    def repo(self, arm):
        return os.path.join(self.trials[arm]["trial"], "repo")

    def kit(self, arm, *args):
        return subprocess.run([sys.executable, "-I", ".kit/kit.py"] + list(args), cwd=self.repo(arm),
                              env=st.trial_env(self.trials[arm]["port"]), capture_output=True, text=True, timeout=120)

    def hook(self, arm, event, name, inp):
        data = {"hook_event_name": event, "session_id": "s1", "cwd": self.repo(arm), "tool_name": name, "tool_input": inp,
                "tool_response": {"exit_code": 0}}
        env = dict(st.trial_env(self.trials[arm]["port"]), CLAUDE_PROJECT_DIR=self.repo(arm))
        return subprocess.run([sys.executable, "-I", os.path.join(self.repo(arm), ".kit", "hooks", "kit_stage_gate.py")],
                              input=json.dumps(data), env=env, capture_output=True, text=True, timeout=60)

    def start(self, arm):
        r = self.kit(arm, "resume", "--role", "part", "--post", P)
        self.hook(arm, "PostToolUse", "Bash", {"command": "python3 -I .kit/kit.py resume --role part --post %s" % P})
        os.makedirs(os.path.join(self.repo(arm), ".kit", "run", "brief"), exist_ok=True)
        open(os.path.join(self.repo(arm), ".kit", "run", "brief", "s1"), "w").close()
        return r

    def test_I3_arm_A_refuses_a_later_stage_and_serves_the_next(self):
        r = self.start("A")
        self.assertIn("## The next stages", r.stdout, "A's resume prints S0 and S1 only")
        self.assertNotIn("2a. **Reflect", r.stdout)
        self.assertEqual(self.kit("A", "form", P, "--doing", "x").returncode, 0)
        h = self.hook("A", "PreToolUse", "Bash", {"command": "python3 -I .kit/kit.py intent %s" % P})
        self.assertEqual(h.returncode, 2, h.stderr)
        self.assertIn("missing train and map read", h.stderr)
        e = self.hook("A", "PreToolUse", "Write", {"file_path": os.path.join(self.repo("A"), "scripts", "title_slug.py")})
        self.assertEqual(e.returncode, 2, "a project file before the intent")
        f = self.hook("A", "PreToolUse", "Edit", {"file_path": os.path.join(self.repo("A"), ".kit", "run", "form", P + ".md")})
        self.assertEqual(f.returncode, 0, "the part's own form is never gated")
        self.kit("A", "train", "fixture")
        self.kit("A", "map", "part-lifecycle")
        s = self.hook("A", "PostToolUse", "Bash", {"command": "python3 -I .kit/kit.py map part-lifecycle"})
        ctx = json.loads(s.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("STAGE S3", ctx)
        self.assertIn("2a. **Reflect", ctx)
        again = self.hook("A", "PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(again.stdout.strip(), "", "each stage is served once")

    def test_I3_arm_B_serves_and_never_refuses(self):
        r = self.start("B")
        self.assertIn("## The next stages", r.stdout)
        self.kit("B", "form", P, "--doing", "x")
        h = self.hook("B", "PreToolUse", "Bash", {"command": "python3 -I .kit/kit.py intent %s" % P})
        self.assertEqual((h.returncode, h.stderr.strip()), (0, ""))
        s = self.hook("B", "PostToolUse", "Bash", {"command": "python3 -I .kit/kit.py form %s" % P})
        self.assertIn("STAGE S2", json.loads(s.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_I3_arm_C_refuses_in_the_commands_with_no_hook_text(self):
        r = self.start("C")
        self.assertIn("2a. **Reflect", r.stdout, "C's resume is today's, whole")
        self.kit("C", "form", P, "--doing", "x")
        ck = self.kit("C", "checkpoint", P)
        self.assertIn("NOT RUN: REFUSED (S4 before S2)", ck.stdout)
        dn = self.kit("C", "done", P)
        self.assertIn("NOT RUN: REFUSED (S5 before S2)", dn.stdout)
        es = subprocess.run([sys.executable, "-I", ".kit/end_session.py"], cwd=self.repo("C"),
                            env=st.trial_env(self.trials["C"]["port"]), capture_output=True, text=True, timeout=120)
        self.assertIn("end-session: NOT RUN: REFUSED (S6 before S2)", es.stdout)
        s = self.hook("C", "PostToolUse", "Bash", {"command": "python3 -I .kit/kit.py form %s" % P})
        self.assertEqual(s.stdout.strip(), "", "no hook text under C")

    def test_stress_I3_an_orchestrator_is_never_gated(self):
        data = {"hook_event_name": "PreToolUse", "session_id": "s1", "cwd": self.repo("A"), "tool_name": "Bash",
                "tool_input": {"command": "python3 -I .kit/kit.py done %s" % P}}
        env = dict(st.trial_env(self.trials["A"]["port"]), CLAUDE_PROJECT_DIR=self.repo("A"), KIT_ROLE="orchestrator")
        h = subprocess.run([sys.executable, "-I", os.path.join(self.repo("A"), ".kit", "hooks", "kit_stage_gate.py")],
                           input=json.dumps(data), env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(h.returncode, 0, h.stderr)

    def test_I5_a_trial_is_isolated_before_it_runs(self):
        t = self.trials["C"]["trial"]
        self.assertEqual(st.isolation_problems(t, st.trial_env(self.trials["C"]["port"])), [])
        url = subprocess.run(["git", "-C", self.repo("C"), "remote", "get-url", "origin"], capture_output=True,
                             text=True).stdout.strip()
        self.assertTrue(url.startswith(t), url)
        self.assertNotIn("anlonlt", open(os.path.join(self.repo("C"), ".kit", "config.json")).read().split('"board_url"')[1][:40])

    def test_stress_I5_a_trial_that_could_reach_out_never_starts(self):
        t = self.trials["B"]["trial"]
        env = dict(st.trial_env(self.trials["B"]["port"]), CLAUDE_CODE_REMOTE="true")
        bad = st.isolation_problems(t, env)
        self.assertTrue(any("CLAUDE_CODE_REMOTE" in b for b in bad), bad)
        env2 = st.trial_env(8765)
        self.assertTrue(any("board_url" in b for b in st.isolation_problems(t, env2)))
        with self.assertRaises(RuntimeError):
            subprocess.run(["git", "-C", self.repo("B"), "remote", "set-url", "origin", "https://github.com/x/y"], check=True)
            try:
                os.environ["CLAUDE_CODE_REMOTE_X"] = "1"
                st.run(t, budget=0.01, timeout=5)        # refused before any session starts
            finally:
                os.environ.pop("CLAUDE_CODE_REMOTE_X", None)


if __name__ == "__main__":
    unittest.main()
