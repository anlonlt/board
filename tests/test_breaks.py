"""Checks that must be able to fail: a post's `check` and its `breaks`, as the train view shows them.

P3.1a (2026-12-08): `kit.py done` no longer runs the post's check and breaks (DemoStep went with it): done runs the
scoped suites of the step's branch, plus `boundaries` (tests/test_done_checks.py)."""
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "scripts", "kit.py")

# the planted fault: add() subtracts (a python one-liner, so it runs the same on Linux and macOS, unlike sed -i)
PLANT = "python3 -c \"p='calc.py'; open(p,'w').write(open(p).read().replace('a + b', 'a - b'))\""
CAN_FAIL = "python3 -c \"import calc; assert calc.add(2, 2) == 4\""


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(args),
                          cwd=cwd, capture_output=True, text=True, check=True)


# CL76: a demo step written the new way: his intent first. CL80: its cases are done by hand (`manual:`), so this demo of
# the other gates needs no named tests (the tests-ran gate, intent_coverage, was retired from done in P3.1a)
_M = "run the demo's check and see it pass"
DEMO_INTENT = {"goal": "\"the demo works\"", "real": "none: a demo", "at": "2000-01-01T00:00:00Z",
               "cases": [{"id": "I1", "text": "a", "outside": False, "not_covered": None, "manual": _M},
                         {"id": "I2", "text": "b", "outside": False, "not_covered": None, "manual": _M},
                         {"id": "I3", "text": "c", "outside": True, "not_covered": None, "manual": _M}]}


def post(**kw):
    p = {"title": "demo", "part": "DM1", "train": "demo", "column": "info",
         "verdict": "add() adds two numbers.", "bars": ["4 of 4 sums right"], "artifacts": ["calc.py"],
         "not_checked": ["floats"], "check": CAN_FAIL, "breaks": PLANT, "handoff": "use calc.add",
         "body": "For you: nothing to do.", "intent": DEMO_INTENT, "started_at": "2000-01-01T00:00:00Z"}
    p.update(kw)
    return p


class TrainShowsBreaks(unittest.TestCase):
    def test_breaks_line_in_the_train_view(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("kit_breaks", KIT)
        kit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kit)
        tmp = tempfile.mkdtemp()
        try:
            db = os.path.join(tmp, "board.db")
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL "
                         "DEFAULT 1, data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
            conn.execute("INSERT INTO docs VALUES ('posts', 'DM1-a', 1, ?, '2026-01-01')",
                         (json.dumps(dict(post(), created_at="2026-01-01")),))
            conn.commit()
            conn.close()
            txt = kit._resume_cmd.train_context(tmp, "demo", db_path=db, level="sections")
            self.assertIn("*Breaks:* " + PLANT, txt)
            steps = json.loads(kit._resume_cmd.train_context(tmp, "demo", db_path=db, as_json=True))["steps"]
            self.assertEqual(steps[0]["breaks"], PLANT)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
