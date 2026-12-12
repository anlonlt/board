"""SW3: memory, ledger and rules that name what a part fixed are closed or flagged by themselves.

The owner, 2026-12-04: "Memory that names something a part already fixed is noise that steers sessions wrong." The sweep
(kit/ledger.py `sweep`, run by `kit.py lessons check` and by the stop hook, no model call, no test run) closes a live
rule, observation or fix whose check passes into the archive with the commit that brought its check, flags what names a
file, function, `kit.py` command or config key that no longer exists (the ledger, its archive, the lessons, the hooks'
and guides' rules, the workflow file), lists the unchecked, and says an archived fix whose check fails again.
The fixture is a small kit-shaped git repo in a temp dir; the real repo is only read (close=False).
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_ledger():
    spec = importlib.util.spec_from_file_location("ledger_sw3", os.path.join(ROOT, "kit", "ledger.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


L = load_ledger()

LEDGER = """# Memory Ledger

## O1 (observation, active): The launch wrote the Trains card from a stale copy
scope: project
enforced_by: code:scripts/kit.py#def real_func
created_at: 2026-12-01T00:00:00Z

## R2 (rule, active): A broken guard is fixed, never worked around
scope: project
enforced_by: code:scripts/kit.py#def real_func
theme: broken guard
quote: why are you skipping the guard
created_at: 2026-12-01T00:00:00Z

## R3 (rule, active): The guard was worked around again
scope: project
enforced_by: code:scripts/kit.py#def other_func
theme: broken guard
created_at: 2026-12-02T00:00:00Z

## O4 (observation, active): The part ran `kit.py vanished --now` and edited scripts/gone.py by hand
scope: project
enforced_by: open
quote: it named `scripts/quoted_gone.py` then
created_at: 2026-12-03T00:00:00Z

## D5 (decision, active): The board travels in git
scope: project
enforced_by: code:scripts/kit.py#def real_func
because: one source
created_at: 2026-12-01T00:00:00Z

## O8 (observation, active): A test-checked fix
scope: project
enforced_by: test:tests/test_fix.py::Fixed.test_ok
created_at: 2026-12-01T00:00:00Z
"""

ARCHIVE = """# Memory archive (replaced entries, each with its successor)

## C7 (observation, closed): The cards were rebuilt from a stale list
scope: project
enforced_by: code:scripts/kit.py#def rebuilt_live
closed_by: abc1234 2026-11-30 (code:scripts/kit.py#def rebuilt_live)
closed_at: 2026-11-30

## R9 (rule, replaced): An old rule naming scripts/long_gone.py
scope: project
enforced_by: code:scripts/long_gone.py#x
replaced_by: R2
"""

LESSONS = """# The kit's lessons

## K1: A check under the wrong class
roles: part
check: test:tests/test_fix.py::Fixed.test_m
Text.

## K2: A lesson nothing runs
roles: part
Reuse `real_func()` and `kit.py resume`; never `gone_helper()`. The key `kit.memory.review_days` holds, `kit.nope_key.x` does not.
"""

KIT_PY = '''import argparse
def real_func():
    return {"memory": {"review_days": 30}}
def other_func():
    pass
def main():
    sp = argparse.ArgumentParser().add_subparsers()
    sp.add_parser("resume")
    sp.add_parser("lessons")
'''

TEST_FIX = '''import os, unittest
class Fixed(unittest.TestCase):
    def test_ok(self):
        open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "RAN"), "w").write("x")
class Moved(unittest.TestCase):
    def test_m(self):
        pass
'''

HOOK = '''import sys
def main():
    print("Run `kit.py resume` first; never `kit.py vanished`. Read `kit/part.template.md`.", file=sys.stderr)
    x = "kit.py and install.py"   # code, not a printed rule
'''

GUIDE = """# Part guide
Put pictures in `docs/<part>/pic.png`, write `docs/report.html` for him, never a `docs/*.md` of your own.
Read `kit/gone_guide.py` before a change. Runtime files: `.kit/run/form/x.md`. `kit.py and install.py` are the kit.
"""

WORKFLOW = """# Workflow
- runners: `kit.py resume` on each machine; the backup script is `scripts/missing.sh`
"""


def git(root, *a):
    return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="sw3-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        r = self.root
        files = {
            "install.py": "# the installer\n",
            "kit/hooks/kit_demo.py": HOOK,
            "kit/part.template.md": GUIDE,
            "kit/lessons.md": LESSONS,
            "kit/ledger.py": open(os.path.join(ROOT, "kit", "ledger.py"), encoding="utf-8").read(),
            "kit/hooks/save_on_stop.py": open(os.path.join(ROOT, "kit", "hooks", "save_on_stop.py"), encoding="utf-8").read(),
            "kit/hooks/sessions.py": open(os.path.join(ROOT, "kit", "hooks", "sessions.py"), encoding="utf-8").read(),
            "kit/hooks/guard_rules.py": open(os.path.join(ROOT, "kit", "hooks", "guard_rules.py"), encoding="utf-8").read(),
            "scripts/kit.py": KIT_PY,
            "tests/test_fix.py": TEST_FIX,
            ".board/memory/ledger.md": LEDGER,
            ".board/memory/archive/ledger.md": ARCHIVE,
            ".board/memory/workflow.md": WORKFLOW,
        }
        for rel, text in files.items():
            p = os.path.join(r, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
        git(r, "init", "-q")
        git(r, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        git(r, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "fixture")
        self.head = git(r, "rev-parse", "--short", "HEAD").stdout.strip()
        self.mem = os.path.join(r, ".board", "memory")

    def sweep(self, close=True, cache=None):
        return L.sweep(self.mem, self.root, close=close, cache=cache if cache is not None else {})

    def live(self):
        return {e["id"]: e for e in L.load_entries(self.mem)}

    def archived(self):
        return {e["id"]: e for e in L.load_archive(self.mem)}

    def dead_names(self, res):
        return {d["name"] for d in res["dead"]}


class I1Closed(Fixture):
    def test_I1_a_rule_fixed_in_code_is_closed_with_its_commit(self):
        res = self.sweep()
        self.assertIn("O1", [c["id"] for c in res["closed"]])
        self.assertNotIn("O1", self.live())                      # resume and the file hints read the live ledger only
        a = self.archived()["O1"]
        self.assertEqual(a["status"], "closed")
        self.assertTrue(a["closed_by"].startswith(self.head), a["closed_by"])     # the commit that brought its check
        self.assertIn("code:scripts/kit.py#def real_func", a["closed_by"])
        self.assertTrue(a["closed_at"])
        self.assertIn("CLOSED: O1", "\n".join(L.sweep_lines(res)))

    def test_stress_I1_the_theme_holder_and_the_design_stay(self):
        res = self.sweep()
        closed = {c["id"] for c in res["closed"]}
        self.assertNotIn("R2", closed)                           # EM2: the theme's one checked entry holds the theme
        self.assertIn("R3", closed)                              # a second checked row of that theme is closed
        self.assertNotIn("D5", closed)                           # a decision is the design, not a fixed problem
        self.assertIn("R2", self.live())
        self.assertIn("D5", self.live())

    def test_stress_I1_a_test_check_never_run_here_is_not_closed(self):
        res = self.sweep(cache={})
        self.assertNotIn("O8", [c["id"] for c in res["closed"]])     # no result: not proved fixed
        bad = {"entries": {"O8": {"status": "fail", "why": "x", "check": "test:tests/test_fix.py::Fixed.test_ok"}}}
        res = self.sweep(cache=bad)
        self.assertNotIn("O8", [c["id"] for c in res["closed"]])
        self.assertIn("O8", self.live())
        good = {"entries": {"O8": {"status": "ok", "why": "", "check": "test:tests/test_fix.py::Fixed.test_ok"}}}
        res = self.sweep(cache=good)
        self.assertIn("O8", [c["id"] for c in res["closed"]])        # the last run passed with that very check

    def test_stress_I1_close_false_moves_nothing(self):
        before = open(os.path.join(self.mem, "ledger.md"), encoding="utf-8").read()
        res = self.sweep(close=False)
        self.assertTrue(res["closed"])
        self.assertEqual(open(os.path.join(self.mem, "ledger.md"), encoding="utf-8").read(), before)


class I2Dead(Fixture):
    def test_I2_dead_names_are_flagged_where_they_are(self):
        res = self.sweep()
        names = self.dead_names(res)
        self.assertIn("scripts/gone.py", names)                  # a ledger row names a gone file
        self.assertIn("kit.py vanished", names)                  # ... and a gone command (bare, with its flag)
        self.assertIn("kit/gone_guide.py", names)                # a guide
        self.assertIn("scripts/missing.sh", names)               # the workflow file
        self.assertIn("gone_helper()", names)                    # a lesson names a gone function
        self.assertIn("kit.nope_key.x", names)                   # ... and a config key no code reads
        hook = [d for d in res["dead"] if d["where"].startswith("kit/hooks/kit_demo.py")]
        self.assertEqual([d["name"] for d in hook], ["kit.py vanished"])   # the rule a hook prints
        o4 = [d for d in res["dead"] if d["id"] == "O4"]
        self.assertTrue(all(d["where"].startswith(".board/memory/ledger.md:") for d in o4))
        self.assertIn("O4", self.live())                         # flagged, never moved
        self.assertIn("DEAD NAME", "\n".join(L.sweep_lines(res)))

    def test_stress_I2_no_false_alarms(self):
        names = self.dead_names(self.sweep())
        for ok in ("docs/<part>/pic.png", "docs/report.html", "docs/*.md", ".kit/run/form/x.md", "kit.py and",
                   "scripts/quoted_gone.py", "kit/part.template.md", "real_func()", "kit.py resume", "kit.memory.review_days",
                   "scripts/long_gone.py"):
            self.assertNotIn(ok, names)                          # placeholders, a project's file, runtime files, prose,
        idx = L.ref_index(self.root)                             # the owner's quote, what exists, replaced history
        self.assertEqual(L.dead_refs(idx, "See `kit.py and install.py` and kit.py is the kit."), [])
        self.assertEqual(L.dead_refs(idx, "`kit/hooks/kit_demo.py::main` and `kit/hooks/kit_demo.py::nothing_here`"),
                         [("function", "kit/hooks/kit_demo.py::nothing_here", "kit/hooks/kit_demo.py defines no nothing_here")])


class I3Unchecked(Fixture):
    def test_I3_entries_with_no_check_are_listed(self):
        res = self.sweep()
        ids = {u["id"] for u in res["unchecked"]}
        self.assertIn("O4", ids)
        self.assertIn("K2", ids)                                 # a lesson with no check
        self.assertNotIn("R2", ids)
        self.assertIn("UNCHECKED: O4", "\n".join(L.sweep_lines(res)))

    def test_stress_I3_a_kit_lesson_with_a_passing_check_stays(self):
        with open(os.path.join(self.root, "kit", "lessons.md"), "a", encoding="utf-8") as fh:
            fh.write("\n## K3: Checked\nroles: part\ncheck: code:scripts/kit.py#def real_func\nText.\n")
        self.sweep()
        self.assertIn("## K3: Checked", open(os.path.join(self.root, "kit", "lessons.md"), encoding="utf-8").read())


class I4StopHook(Fixture):
    def stop(self, sid="s1"):
        env = dict(os.environ, KIT_STOP_PUSH="0", CLAUDE_PROJECT_DIR=self.root)
        env.pop("KIT_MEMORY_SWEEP", None)
        data = {"hook_event_name": "Stop", "session_id": sid, "cwd": self.root}
        return subprocess.run([sys.executable, "-I", os.path.join(self.root, "kit", "hooks", "save_on_stop.py")],
                              input=json.dumps(data), capture_output=True, text=True, timeout=60)

    def test_I4_the_stop_hook_closes_and_says_only_what_changed(self):
        r = self.stop("a1")
        self.assertEqual(r.returncode, 0, r.stderr)              # the moved rows never make the stop demand a commit
        # the owner, 2026-12-12: "Can it save silently without alerting you every time ?": a row closed is kept, not said
        self.assertNotIn("CLOSED: O1", r.stdout)
        self.assertIn("CLOSED: O1", open(os.path.join(self.root, ".kit", "run", "memory-sweep.txt"), encoding="utf-8").read())
        self.assertNotIn("O1", self.live())
        r2 = self.stop("a2")
        self.assertEqual((r2.returncode, r2.stdout.strip()), (0, ""))      # nothing new: nothing said

    def test_stress_I4_a_stop_never_runs_a_test(self):
        self.stop("b1")
        self.assertFalse(os.path.exists(os.path.join(self.root, "tests", "RAN")))   # the test would leave this file
        os.makedirs(os.path.join(self.mem, "lessons"), exist_ok=True)     # untracked: the stop does not ask for a commit
        with open(os.path.join(self.mem, "lessons", "k4.md"), "w", encoding="utf-8") as fh:
            fh.write("## K4: New\nroles: part\nNames `kit.py gone_too`.\n")
        r = self.stop("b2")                                      # a new dead name after the first stop: said once
        msg = json.loads(r.stdout)["systemMessage"]
        self.assertIn("kit.py gone_too", msg)
        self.assertNotIn("CLOSED: O1", msg)
        self.assertEqual(self.stop("b3").stdout.strip(), "")


class I5WrongClass(Fixture):
    def test_I5_a_method_under_the_wrong_class_is_a_dead_check(self):
        res = self.sweep()
        k1 = [f for f in res["failing"] if f["id"] == "K1"]
        self.assertEqual(len(k1), 1)
        self.assertIn("it is in Moved now", k1[0]["why"])
        self.assertIn("DEAD CHECK: K1", "\n".join(L.sweep_lines(res)))

    def test_stress_I5_the_real_k5_spec_reads_as_gone_not_failing(self):
        old = "tests/test_launch.py::AttachedBoardFromConfig.test_web_launch_writes_the_post_trains_and_the_artifact_batch"
        r = L.run_check(ROOT, "test", old, run=False)
        self.assertEqual(r["status"], "gone")
        self.assertIn("it is in Launch now", r["why"])
        self.assertEqual(L.run_check(ROOT, "test", old.replace("AttachedBoardFromConfig", "Launch"), run=False)["status"], "present")


class I6ComeBack(Fixture):
    def test_I6_an_archived_fix_whose_check_fails_again_comes_back(self):
        res = self.sweep()
        self.assertEqual([b["id"] for b in res["back"]], ["C7"])
        self.assertIn("COME BACK: C7", "\n".join(L.sweep_lines(res)))

    def test_stress_I6_replaced_history_and_a_closed_row_that_holds_are_quiet(self):
        with open(os.path.join(self.root, "scripts", "kit.py"), "a", encoding="utf-8") as fh:
            fh.write("def rebuilt_live():\n    pass\n")
        res = self.sweep()
        self.assertEqual(res["back"], [])                        # C7's check holds again
        self.assertNotIn("R9", [b["id"] for b in res["back"]])   # a replaced row is history, its check is not run
        self.assertNotIn("scripts/long_gone.py", self.dead_names(res))


class I7RealRepo(unittest.TestCase):
    """The goal on this repo's own memory, hooks and guides: read only (close=False)."""

    def test_I7_real_memory_hooks_and_guides(self):
        res = L.sweep(os.path.join(ROOT, ".board", "memory"), ROOT, close=False)
        self.assertEqual(res["dead"], [], "\n".join(L.sweep_lines(res)))
        self.assertNotIn("K5", [f["id"] for f in res["failing"]])
        self.assertNotIn("K3", [u["id"] for u in res["unchecked"]])
        self.assertEqual(res["back"], [])

    def test_stress_I7_k5_and_k3_checks_pass_for_real(self):
        les = open(os.path.join(ROOT, "kit", "ledger.md"), encoding="utf-8").read()       # the kit's lessons: its ledger layer
        checks = dict((i, b) for i, _, b in L._split_entries(les))
        for lid in ("K3", "K5"):
            spec = [l.split(":", 1)[1].strip() for l in checks[lid].splitlines() if l.startswith("enforced_by:")]
            self.assertTrue(spec, lid)
            for kind, target in L.check_specs(spec[0]):
                self.assertEqual(L.run_check(ROOT, kind, target, run=True)["status"], "ok", (lid, target))


if __name__ == "__main__":
    unittest.main()
