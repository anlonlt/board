"""P2.2: Stage 1 is a hard block. A part's first code edit is refused until `kit.py audit <post> --save` has put on its
post the `rg` hits of the code it touches, each classed, and its tests (one [cross-entry]); `stage_gate.py` is the
hook that refuses, and says the one command.

    KIT_ROLE=owner python3 scripts/run_all_tests.py --keep-going test_stage_gate
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402
try:                                                  # under breaks (revert) the hook is gone: each test fails, not the import
    import stage_gate as gate  # noqa: E402
except ImportError:
    gate = None

PID = "p-x"
AUDITED = {"audit": {"queries": ["mul"], "hits": 2, "classes": {"change": 1, "helper": 1, "out": 0},
                     "tests": ["test_mul [cross-entry]"], "at": "2026-12-07T09:00:00Z"}}


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True)


def need_gate(t):
    if gate is None:
        t.fail("no stage gate hook (kit/hooks/stage_gate.py)")


# ---------------------------------------------------------------- kit.py audit

class Audit(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="stage-audit-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, "src", "calc.py"), "w") as fh:
            fh.write("def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n")
        with open(os.path.join(self.root, "src", "use.py"), "w") as fh:
            fh.write("from calc import mul\nprint(mul(2, 3))\n")
        with open(os.path.join(self.root, ".gitignore"), "w") as fh:
            fh.write(".kit/run/\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.writes = []
        for p in (mock.patch.object(kit, "ROOT", self.root),
                  mock.patch.object(kit, "_get_post", lambda pid, db_path=None: {"title": pid}),
                  mock.patch.object(kit, "_board_write", lambda *a, **k: self.writes.append(a) or True)):
            p.start()
            self.addCleanup(p.stop)

    def form(self):
        with open(kit.audit_path(PID), encoding="utf-8") as fh:
            return fh.read()

    def fill(self, cls="change", tests="- test_mul_from_cli [cross-entry]\n"):
        t = self.form().replace("| ??? |", "| %s |" % cls)
        t = t.split("## tests")[0] + "## tests\n" + tests
        with open(kit.audit_path(PID), "w", encoding="utf-8") as fh:
            fh.write(t)

    def test_the_hits_come_from_rg_one_line_each(self):
        rc, msg = kit.audit(PID, ["\\bmul\\b"])
        self.assertEqual(rc, 0, msg)
        hits = [l for l in self.form().splitlines() if " | ??? | " in l]
        self.assertEqual(sorted(l.split(" | ")[0] for l in hits), ["src/calc.py:5", "src/use.py:1", "src/use.py:2"])
        self.assertNotIn(".kit/run", self.form().split("## hits")[1].split("## tests")[0], "the form itself is not a hit")

    def test_save_refuses_an_unclassed_hit_and_a_missing_cross_entry_test(self):
        kit.audit(PID, ["\\bmul\\b"])
        rc, msg = kit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("3 hit(s) not classed", msg)
        self.fill(tests="- test_mul\n")
        rc, msg = kit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("no test marked [cross-entry]", msg)
        t = self.form().replace("| change |", "| maybe |")
        with open(kit.audit_path(PID), "w", encoding="utf-8") as fh:
            fh.write(t)
        self.assertIn("not classed", kit.audit(PID, save=True)[1])
        self.assertEqual(self.writes, [], "nothing on the post while refused")

    def test_save_puts_the_audit_on_the_post(self):
        kit.audit(PID, ["\\bmul\\b"])
        self.fill()
        rc, msg = kit.audit(PID, save=True)
        self.assertEqual(rc, 0, msg)
        (cmd, coll, pid, data), = self.writes
        self.assertEqual((cmd, coll, pid), ("update", "posts", PID))
        a = data["audit"]
        self.assertEqual((a["queries"], a["hits"], a["classes"]["change"]), (["\\bmul\\b"], 3, 3))
        self.assertEqual(a["tests"], ["test_mul_from_cli [cross-entry]"])
        self.assertTrue(a["at"])

    def test_save_refuses_hits_that_no_longer_match_rg_except_in_files_edited_here(self):
        kit.audit(PID, ["\\bmul\\b"])
        self.fill()
        with open(os.path.join(self.root, "src", "more.py"), "w") as fh:     # a new file: edited here, so it may differ
            fh.write("mul = 1\n")
        self.assertEqual(kit.audit(PID, save=True)[0], 0)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "more")                              # committed: no longer this checkout's edit
        rc, msg = kit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("1 new, 0 gone (first: src/more.py", msg)

    def test_a_second_query_keeps_the_classes_written(self):
        kit.audit(PID, ["\\bmul\\b"])
        self.fill(cls="helper")
        kit.audit(PID, ["\\bmul\\b", "\\badd\\b"])
        f = self.form()
        self.assertEqual(f.count("| helper |"), 3)
        self.assertEqual(f.count("| ??? |"), 1, "the new query's hit waits for its class")

    def test_no_query_and_no_form_are_refused_with_the_command(self):
        self.assertIn("--query", kit.audit(PID, [])[1])
        rc, msg = kit.audit(PID, save=True)
        self.assertEqual(rc, 1)
        self.assertIn("kit.py audit %s --query" % PID, msg)


if __name__ == "__main__":
    unittest.main()
