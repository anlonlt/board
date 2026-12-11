"""P4.1c (R19): every breach of a rule the session was given, matched in its transcript at Stop (usage.py's read),
logged with the session's row and never printed into the session.

- a suite rerun on the same suites with nothing changed, a test file run 3 times with nothing changed, a run killed at
  its timeout: each is one breach with its rule
- a change between two runs, or two runs of different suites, is no breach
- record() puts them in the row (the kit-usage branch keeps it) and prints nothing
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("usage_p41c", os.path.join(ROOT, "scripts", "usage.py"))
usage = importlib.util.module_from_spec(_s)
_s.loader.exec_module(usage)

SUITE = "python3 scripts/run_all_tests.py --keep-going usage"
# the kinds this suite's cases make; other rules log their own rows from the same calls (D21: check these, not the total)
OWN = {"suite rerun with nothing changed", "a test run's output hidden by a pipe", "same test rerun",
       "test run killed at its timeout"}


def own(found):
    return [b for b in found if b["kind"] in OWN]


def write(path, calls):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "user", "sessionId": "s1", "message": {"role": "user", "content": "go"}}) + "\n")
        for i, (name, inp, out) in enumerate(calls):
            fh.write(json.dumps({"type": "assistant", "timestamp": "2026-12-09T08:00:%02dZ" % i, "message": {
                "role": "assistant", "content": [{"type": "tool_use", "id": "t%d" % i, "name": name, "input": inp}]}}) + "\n")
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t%d" % i, "content": out}]}}) + "\n")


def bash(cmd, out="ok"):
    return ("Bash", {"command": cmd}, out)


class Breaches(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.tp = os.path.join(self.d, "t.jsonl")

    def kinds(self, calls):
        write(self.tp, calls)
        return [b["kind"] for b in own(usage.breaches(self.tp))]

    def test_each_breach_is_matched_to_its_rule(self):
        write(self.tp, [bash(SUITE), bash(SUITE + " 2>&1 | tail -5")])
        b = {x["kind"]: x for x in own(usage.breaches(self.tp))}
        # LQ1: the rerun is piped into tail in the foreground too: its output hidden, a breach of its own (the owner)
        self.assertIn("suite rerun with nothing changed", b)
        self.assertIn("a test run's output hidden by a pipe", b)
        self.assertEqual(b["suite rerun with nothing changed"]["rule_id"], "D18")
        self.assertIn("same test rerun", self.kinds([bash("python3 -m pytest tests/test_x.py")] * 3))
        self.assertIn("test run killed at its timeout",
                      self.kinds([bash("timeout 60 " + SUITE, "Exit code 124\nTerminated")]))

    def test_a_change_or_another_suite_is_no_breach(self):
        self.assertEqual(self.kinds([bash(SUITE), ("Edit", {"file_path": "/r/kit/x.py"}, "ok"), bash(SUITE)]), [])
        self.assertEqual(self.kinds([bash(SUITE), bash("python3 scripts/run_all_tests.py --keep-going probe")]), [])
        self.assertEqual(self.kinds([bash("python3 -m pytest tests/test_x.py")] * 2), [])
        self.assertEqual(self.kinds([bash(SUITE.replace("--keep-going usage", "--keep-going --list usage"))] * 2), [])

    def test_record_logs_them_in_the_row_and_prints_nothing(self):
        os.makedirs(os.path.join(self.d, ".kit"))
        write(self.tp, [bash(SUITE), bash(SUITE)])
        out = io.StringIO()
        env = dict(os.environ)
        os.environ["KIT_RUN_DIR"] = os.path.join(self.d, "run")
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                row = usage.record(self.d, self.tp, conf={"push": False})
        finally:
            os.environ.clear()
            os.environ.update(env)
        self.assertIn("suite rerun with nothing changed", [b["kind"] for b in row["breaches"]])
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
