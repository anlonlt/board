"""CN1: every batch starts with a canary and stops itself when broken. Tests named for the intent cases I1-I7."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
try:
    import canary  # noqa: E402
except ImportError:  # the work undone (breaks): each test then fails on its own, by name
    canary = None
import guard as kit_guard  # noqa: E402
import run_all_tests  # noqa: E402


def _load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def items(n_per_kind, kinds=("a", "b")):
    return [{"id": "%s%d" % (k, i), "kind": k} for i in range(n_per_kind) for k in kinds]


def runner(bad=(), flagged=(), missing=()):
    ran = []

    def run_item(it):
        ran.append(it["id"])
        return {"error": "boom" if it["id"] in bad else None,
                "flags": {"contaminated": ["read .board/map"]} if it["id"] in flagged else {},
                "outputs": [] if it["id"] in missing else ["out/%s.json" % it["id"]],
                "sample": "touched out/%s.json" % it["id"]}
    return run_item, ran


EXPECT = lambda it: {"outputs": ["out/%s.json" % it["id"]]}  # noqa: E731


class TestI1CanaryStops(unittest.TestCase):
    def test_I1_a_broken_first_item_stops_the_batch_after_the_canary(self):
        run_item, ran = runner(bad={"b0"})
        with self.assertRaises(canary.Stopped) as cm:
            canary.run_batch(items(10), run_item, kind=lambda i: i["kind"], out=None)
        self.assertEqual(ran, ["a0", "b0"])                     # one per kind, nothing else started
        self.assertEqual(cm.exception.phase, "canary")
        text = str(cm.exception)
        self.assertIn("STOPPED at the canary", text)
        self.assertIn("b0", text)
        self.assertIn("error: boom", text)
        self.assertIn("sample: touched out/a0.json", text)      # what each canary touched, for a reviewer

    def test_stress_I1_a_flag_or_a_missing_output_stops_it_too_and_a_crash_is_an_error(self):
        for kw in ({"flagged": {"a0"}}, {"missing": {"a0"}}):
            run_item, ran = runner(**kw)
            per = {}
            with self.assertRaises(canary.Stopped) as cm:
                canary.run_batch(items(5), lambda it: (per.update({it["id"]: 1}), run_item(it))[1],
                                 kind=lambda i: i["kind"], expect={"outputs": ["out/a0.json"]} if "missing" in kw else None,
                                 out=None)
            self.assertEqual(ran, ["a0", "b0"], kw)
            self.assertRegex(str(cm.exception), "flag contaminated: read .board/map|missing output: out/a0.json")

        def crash(it):
            raise RuntimeError("no such file")
        with self.assertRaisesRegex(canary.Stopped, "RuntimeError: no such file"):
            canary.run_batch(items(3), crash, kind=lambda i: i["kind"], out=None)
        # the canary is the first item OF EACH KIND, wherever it sits in the order
        mixed = [{"id": "a0", "kind": "a"}, {"id": "a1", "kind": "a"}, {"id": "a2", "kind": "a"}, {"id": "z0", "kind": "z"}]
        run_item, ran = runner(bad={"z0"})
        with self.assertRaises(canary.Stopped):
            canary.run_batch(mixed, run_item, kind=lambda i: i["kind"], out=None)
        self.assertEqual(ran, ["a0", "z0"])


class TestI2SoundAndThreshold(unittest.TestCase):
    def test_I2_a_sound_batch_runs_to_the_end(self):
        run_item, ran = runner()
        rep = canary.run_batch(items(6), run_item, kind=lambda i: i["kind"], out=None)
        self.assertEqual(len(ran), 12)
        self.assertEqual((rep["ran"], rep["bad"], rep["stopped"]), (12, 0, None))
        self.assertEqual([r["id"] for r in rep["canary"]], ["a0", "b0"])

    def test_stress_I2_a_batch_that_goes_bad_later_stops_at_the_threshold_not_at_one_stray(self):
        # one stray error in 12 (8%) passes; errors from the 5th item on stop it once over 25% after 4
        run_item, ran = runner(bad={"a3"})
        canary.run_batch(items(6), run_item, kind=lambda i: i["kind"], out=None)
        self.assertEqual(len(ran), 12)
        run_item, ran = runner(bad={"a2", "b2", "a3", "b3", "a4", "b4"})
        with self.assertRaises(canary.Stopped) as cm:
            canary.run_batch(items(6), run_item, kind=lambda i: i["kind"], out=None)
        self.assertEqual(cm.exception.phase, "threshold")
        self.assertLess(len(ran), 12)
        self.assertIn("STOPPED by the threshold", str(cm.exception))
        run_item, ran = runner(bad={"a1"})
        with self.assertRaises(canary.Stopped):
            canary.run_batch(items(6), run_item, kind=lambda i: i["kind"], out=None, max_bad=1)
        self.assertEqual(ran, ["a0", "b0", "a1"])


class TestI4TestRunner(unittest.TestCase):
    def suites(self, fail=()):
        mk = lambda n: [sys.executable, "-c", "import sys; sys.exit(%d)" % (1 if n in fail else 0)]  # noqa: E731
        names = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "kit/board/test_x.py", "kit/board/test_p.js"]
        out = []
        for n in names:
            out.append((n, mk(n), None))
        return out

    def run_suites(self, todo):
        lines = []
        saved = run_all_tests.save_memo
        run_all_tests.save_memo = lambda memo: None
        try:
            results = run_all_tests.run(todo, {}, None, 4, dict(os.environ), out=lines.append, listen=False)
        finally:
            run_all_tests.save_memo = saved
        return results, lines

    def test_I4_the_test_runner_holds_no_suite_behind_a_canary(self):
        # TS1 (the owner, 2026-12-05): no suite waits behind a canary (D31: a failure stops the run); the canary stays for batches
        # (kit.py batch run, map_ab), never for the suites
        self.assertFalse(hasattr(run_all_tests, "canary_order"))
        results, lines = self.run_suites(self.suites(fail={"tests/test_a.py"}))
        self.assertEqual({r[0] for r in results}, {n for n, _, _ in self.suites()})
        self.assertFalse(any(l.startswith("canary: ") for l in lines))

    def test_stress_I4_failures_of_every_kind_still_let_every_suite_run(self):
        results, _ = self.run_suites(self.suites())
        self.assertEqual(len(results), 5)
        bad = {"tests/test_a.py", "kit/board/test_x.py", "kit/board/test_p.js"}
        results, _ = self.run_suites(self.suites(fail=bad))
        self.assertEqual(len(results), 5)                     # D31: each has a result; the first failure stops the run
        self.assertTrue({r[0] for r in results if r[1] is False} <= bad)
        self.assertTrue(all(r[3] == "not-run" for r in results if r[1] is None))


class TestI5Guard(unittest.TestCase):
    LOOPS = ['for i in 1 2 3; do claude -p "q $i"; done',
             'seq 10 | xargs -I{} claude -p {}',
             'while read l; do timeout 600 claude -p "$l" --model haiku; done < qs.txt',
             'claude -p a & claude -p b & claude -p c & claude -p d',
             'for q in a b; do agy --print "$q"; done']

    def test_I5_the_guard_refuses_a_raw_loop_of_claude_p_and_names_kit_py_batch(self):
        for c in self.LOOPS:
            self.assertTrue(kit_guard.batch_refusal(c), c)
        msg = kit_guard.canary_message(kit_guard.batch_refusal(self.LOOPS[0]))
        self.assertIn("kit.py batch run", msg)
        self.assertIsNone(kit_guard.batch_refusal("python3 -I .kit/kit.py batch run items.json"))
        self.assertIsNone(kit_guard.batch_refusal("claude -p 'one question'"))

    def test_stress_I5_nested_quoted_and_unrelated_loops(self):
        self.assertTrue(kit_guard.batch_refusal('bash -c "for q in a b; do claude -p $q; done"'))
        self.assertTrue(kit_guard.batch_refusal("cat qs | parallel -j4 /usr/local/bin/claude --print {}"))
        self.assertIsNone(kit_guard.batch_refusal('for f in *.py; do echo $f; done; claude -p x'))
        self.assertIsNone(kit_guard.batch_refusal('git commit -m "for i in x; do claude -p y; done"'))
        self.assertIsNone(kit_guard.batch_refusal("for i in 1 2; do claude --version; done"))

    def test_I5_xargs_sh_c_and_find_exec_loops_are_refused(self):
        # CN1 review, miss 2: the usual fan-outs that need a substitution, through a shell or find
        for c in ["seq 5 | xargs -P4 -n1 sh -c 'claude -p \"task $0\"'",
                  "ls briefs | xargs -I{} bash -c 'claude -p \"$(cat briefs/{})\"'",
                  "ls briefs | xargs -I {} /bin/bash -c 'timeout 600 claude --print < briefs/{}'",
                  "cat qs | parallel -j4 sh -c 'claude -p {}'",
                  "find briefs -name '*.md' -exec claude -p {} \\;",
                  "find briefs -type f -execdir sh -c 'claude -p \"$1\"' _ {} +",
                  "eval 'for i in 1 2 3; do claude -p hi; done'",
                  "for i in 1 2; do npx -y @anthropic-ai/claude-code -p hi; done"]:
            self.assertTrue(kit_guard.batch_refusal(c), c)

    def test_stress_I5_only_the_command_run_waives_a_word_in_a_prompt_never_does(self):
        for c in ['for i in 1 2 3 4 5; do claude -p "read canary.py"; done',
                  'echo kit.py batch; for i in 1 2; do claude -p x; done',
                  'for i in 1 2; do claude -p "use kit.py batch run" ; done',
                  "seq 3 | xargs -n1 sh -c 'claude -p \"see scripts/canary.py\"'"]:
            self.assertTrue(kit_guard.batch_refusal(c), c)
        for c in ["python3 -I .kit/kit.py batch run items.json",
                  "KIT_X=1 python3 scripts/canary.py run items.json",
                  "./.kit/kit.py batch run items.json --after 2",
                  "sh -c 'claude -p one'",                                   # one session, not a loop
                  "find . -name '*.py' -exec grep -l 'claude -p' {} \\;",   # find of files that mention it
                  "seq 3 | xargs -n1 sh -c 'echo $0'"]:
            self.assertIsNone(kit_guard.batch_refusal(c), c)

    # CN1 review 2: every shape its script tried, as one table (refused / let through)
    REVIEW2_REFUSE = [
        "seq 3 | xargs -P 4 -n 1 claude -p",
        "seq 3 | xargs -n1 -I {} claude -p {}",
        "xargs -a list -n1 claude -p",
        "seq 3 | xargs -n1 -I{} env FOO=1 claude -p {}",
        "bash -lc 'for i in 1 2 3; do claude -p x; done'",
        "while read q; do claude -p \"$q\"; done < qs",
        "parallel claude -p ::: a b c d",
        "for i in 1 2 3; do (claude -p x &); done",
        "python3 -I .kit/kit.py batch run x.json && for i in 1 2 3 4; do claude -p x; done",
        "claude -p a & claude -p b & claude -p c & claude -p d & wait",
        "for i in $(seq 5); do command claude -p x; done",
        "for i in 1 2; do nohup claude -p x & done",
        "until false; do claude --print x; done",
        "for i in 1 2 3; do ~/.local/bin/claude -p x; done",
    ]
    REVIEW2_ALLOW = ["claude -p hi", "grep -rn 'claude -p' docs | head", "for f in *.md; do wc -l $f; done",
                     "python3 -I .kit/kit.py batch run items.json"]

    def test_I5_separated_option_values_env_after_xargs_and_combined_shell_flags_are_refused(self):
        for c in self.REVIEW2_REFUSE[:5]:                     # the five that got through on 8c07cc98e
            self.assertTrue(kit_guard.batch_refusal(c), c)

    def test_I5_the_review_s_whole_table_of_shapes(self):
        for c in self.REVIEW2_REFUSE:
            self.assertTrue(kit_guard.batch_refusal(c), c)
        for c in self.REVIEW2_ALLOW:
            self.assertIsNone(kit_guard.batch_refusal(c), c)

    def test_stress_I5_each_command_s_own_option_arity(self):
        # parallel -k takes no value (the next word is the command), timeout -k does; -ec/-xc are -c too
        for c in ["cat qs | parallel -k claude -p {}", "seq 3 | parallel -j 4 -k claude -p",
                  "for i in 1 2; do timeout -k 5 600 claude -p x; done", "for i in 1 2; do nice -n 5 claude -p x; done",
                  "seq 3 | xargs --max-procs 4 -L 1 env -u X A=1 claude -p", "sh -ec 'while true; do claude -p x; done'",
                  "seq 3 | xargs -P 2 -I % /bin/sh -xc 'claude -p %'"]:
            self.assertTrue(kit_guard.batch_refusal(c), c)
        for c in ["timeout -k 5 600 claude -p x", "sudo -u bob claude -p x", "seq 3 | xargs -P 4 -n 1 echo claude -p",
                  "bash -lc 'claude -p once'", "seq 3 | xargs -n 1 sh -c 'echo $0'"]:
            self.assertIsNone(kit_guard.batch_refusal(c), c)

    def test_I5_parallel_s_quoted_command_and_command_arguments_are_refused(self):
        # CN1 review 3: GNU parallel runs its quoted command, or its ::: arguments when it has no command, in a shell
        for c in ["seq 4 | parallel -j4 'claude -p {}'",
                  "parallel -j 4 \"claude -p {}\" ::: a b c d",
                  "parallel ::: 'claude -p a' 'claude -p b' 'claude -p c' 'claude -p d'"]:
            self.assertTrue(kit_guard.batch_refusal(c), c)
        self.assertIsNone(kit_guard.batch_refusal("parallel -j 4 gzip ::: a b"))

    def test_I5_the_review_3_shapes_script_finds_no_miss_on_this_checkout(self):
        script = os.path.join(ROOT, "scripts", "review", "CR-cn1-every-batch-starts-with-a-canary-and-sto-3-guard-shapes.py")
        r = subprocess.run([sys.executable, "-I", script, ROOT], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-1000:])
        self.assertIn("0 misses of 25", r.stdout)

    def test_stress_I5_parallel_with_options_separators_and_harmless_quoted_commands(self):
        for c in ["parallel --jobs 4 -k -- 'timeout 600 claude --print {}' ::: a b",
                  "parallel -j2 ::: 'echo hi' 'claude -p x'",
                  "ls | parallel 'agy -p \"$(cat {})\"'"]:
            self.assertTrue(kit_guard.batch_refusal(c), c)
        for c in ["parallel 'gzip -9 {}' ::: a b", "parallel ::: 'echo a' 'echo b'",
                  "echo \"parallel 'claude -p {}'\"", "parallel -j 4 wc -l ::: 'claude -p' notes"]:
            self.assertIsNone(kit_guard.batch_refusal(c), c)

    def test_I5_a_fourth_sub_agent_in_one_burst_is_refused_without_a_canary(self):
        d = tempfile.mkdtemp(prefix="cn1_burst_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        t = 1000.0
        for k in range(3):
            self.assertIsNone(kit_guard.burst_refusal("s1", d, now=t + k))
        why = kit_guard.burst_refusal("s1", d, now=t + 3)
        self.assertIn("sub-agent 4 of one burst without the canary", why)
        # another session is counted apart
        self.assertIsNone(kit_guard.burst_refusal("s2", d, now=t + 3))
        # after the canary burst came back (a gap), a burst of ten goes through
        for k in range(10):
            self.assertIsNone(kit_guard.burst_refusal("s1", d, now=t + 300 + k), k)

    def test_stress_I5_the_hook_refuses_through_its_real_entry_and_a_canary_expires(self):
        d = tempfile.mkdtemp(prefix="cn1_hook_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        os.makedirs(os.path.join(d, ".kit"))
        hook = os.path.join(ROOT, "kit", "hooks", "guard.py")
        env = dict(os.environ, CLAUDE_PROJECT_DIR=d)
        env.pop("KIT_PROJECT_DIR", None)

        def call(payload):
            return subprocess.run([sys.executable, hook], input=json.dumps(payload), capture_output=True, text=True,
                                  env=env, cwd=d, timeout=30)
        p = call({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "x", "cwd": d,
                  "tool_input": {"command": "for i in $(seq 20); do claude -p \"trial $i\"; done"}})
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("kit.py batch run", p.stderr)
        codes = [call({"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": "x", "cwd": d,
                       "tool_input": {"subagent_type": "general-purpose", "prompt": "p"}}).returncode for _ in range(4)]
        self.assertEqual(codes, [0, 0, 0, 2])
        # a canary burst older than two hours proves nothing any more
        self.assertIsNone(kit_guard.burst_refusal("old", d, now=0.0))
        self.assertIn("without the canary", "".join(
            str(kit_guard.burst_refusal("old", d, now=10000.0 + k) or "") for k in range(4)))


class TestKitBatchCommand(unittest.TestCase):
    def test_I1_kit_py_batch_run_stops_a_shell_batch_at_its_canary(self):
        d = tempfile.mkdtemp(prefix="cn1_cli_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        its = [{"id": "a%d" % i, "kind": "a", "cmd": "echo a%d > a%d.txt" % (i, i), "outputs": ["a%d.txt" % i]} for i in range(3)]
        its.insert(1, {"id": "b0", "kind": "b", "cmd": "echo b0", "outputs": ["never.txt"]})
        p = os.path.join(d, "items.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(its, fh)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "batch", "run", p,
                            "--report", os.path.join(d, "r.json")], capture_output=True, text=True, cwd=d, timeout=60)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("missing output: never.txt", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(d, "a1.txt")))   # the rest never started
        self.assertEqual(_load(os.path.join(d, "r.json"))["stopped"], "canary")


if __name__ == "__main__":
    unittest.main()
