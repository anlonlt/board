"""P3.1a: `done` keeps 8 checks (kitcore/_done.py). The owner, 2026-12-08, kept four ledger entries, re-pointed here:

F24: a step is proved on its audit (`kit.py audit <post> --save`, P2.2): done refuses a post with none, naming the
     command (the audit itself: tests/test_stage_gate.py::Audit).
F40: a refusal of each of done's 8 checks, and of `land`, is still counted by its kind: each reaches the redo log
     under a kind of its own, and the kinds the ledger counts (DONE_COUNTED_KINDS) reach `record_refusal`.
O12: done's "scoped suites green" runs on the step's own branch, never on the caller's checkout (the orchestrator
     runs done from main, the part's fix is on its branch).

Run via: KIT_ROLE=owner python3 scripts/run_all_tests.py --keep-going done_checks
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kithome  # noqa: E402
from kitcore import _done as D  # noqa: E402
from kitcore import common  # noqa: E402
from kitcore import landing as L  # noqa: E402

PID = "p3-x"
GOOD = {"title": "x", "branch": "cl99", "audit": {"at": "2026-12-08T00:00:00Z"}, "verdict": "It works.",
        "bars": ["none: nothing measured"], "not_checked": ["nothing left unchecked"]}


def home(name):
    return kithome.home(kit, name)


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def repo(t):
    """main with a.txt; branch cl99 adds fix.txt; main checked out; origin/main and origin/cl99 set."""
    r = tempfile.mkdtemp(prefix="done-checks-")
    t.addCleanup(shutil.rmtree, r, True)
    git(r, "init", "-q", "-b", "main")
    open(os.path.join(r, "a.txt"), "w").write("a")
    git(r, "add", "a.txt")
    git(r, "commit", "-qm", "base")
    git(r, "update-ref", "refs/remotes/origin/main", "main")
    git(r, "checkout", "-qb", "cl99")
    open(os.path.join(r, "fix.txt"), "w").write("fixed")
    git(r, "add", "fix.txt")
    git(r, "commit", "-qm", "the part's fix")
    git(r, "update-ref", "refs/remotes/origin/cl99", "cl99")
    git(r, "checkout", "-q", "main")
    return r


class Stubbed(unittest.TestCase):
    """done() with the board, the trunk and the slow checks stubbed: one check at a time can be made to refuse."""

    def setUp(self):
        env = mock.patch.dict(os.environ)       # P0.6: its fixture is its own repo, so a breaks copy around it changes nothing
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("KIT_BREAKS_COPY", None)
        self.root = repo(self)
        self.post = dict(GOOD)
        self.refused, self.counted = [], []
        k = {"_get_post": lambda pid, db_path=None: (dict(self.post) if self.post is not None else None),
             "send_form": lambda pid: [], "check_trunk_merged": lambda root, check, warn: [],
             "check_carried": lambda root, pid: [], "check_real_project": lambda p, root=None: [],
             "artifact_here": lambda: True, "pieces_open": lambda p: [], "pieces_unchecked": lambda p: [],
             "_post_gate": lambda: None, "_rule": lambda name, pl=None: "none",
             "redo_refused": lambda pid, cmd, err, root=None: self.refused.append(list(err)),
             "redo_passed": lambda *a, **kw: None,
             "record_refusal": lambda pid, e, kind=None, root=None: self.counted.append(e)}
        for name, f in k.items():
            p = mock.patch.object(home(name), name, f)
            p.start()
            self.addCleanup(p.stop)
        for mod, name, f in ((D, "suites_green", lambda p, pid, root, timeout=None, out=None: ""),
                             (D, "secrets_in_diff", lambda p, root, warn=None: []),
                             (common, "ensure_full_history", lambda root=None, timeout=900: "")):
            p = mock.patch.object(mod, name, f)
            p.start()
            self.addCleanup(p.stop)

    def done(self):
        return D.done(PID, root=self.root)


class F24AuditRequired(Stubbed):
    def test_F24_done_refuses_a_post_with_no_audit_and_names_the_command(self):
        self.post.pop("audit")
        rc, txt = self.done()
        self.assertEqual(rc, 1, txt)
        self.assertIn("audit: none on the post", txt)
        self.assertIn("kit.py audit %s" % PID, txt)
        self.post["audit"] = {"at": "2026-12-08T00:00:00Z"}
        rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.assertIn("OK: %s is done" % PID, txt)

    def test_stress_F24_an_audit_without_its_time_is_no_audit(self):
        for a in ({}, {"at": ""}, {"at": "   "}, "2026-12-08", None, ["at"]):
            self.post["audit"] = a
            rc, txt = self.done()
            self.assertEqual(rc, 1, (a, txt))
            self.assertIn("audit:", txt)


class F40RefusalsCounted(Stubbed):
    """Each check refused alone: the redo log gets it under a kind of its own; the counted kinds reach the ledger."""

    def refuse(self, check):
        if check == "post":
            self.post = None
        elif check == "audit":
            self.post.pop("audit")
        elif check == "history":
            return mock.patch.object(common, "ensure_full_history", lambda root=None, timeout=900: "a shallow clone")
        elif check == "trunk":
            return mock.patch.object(kit._redo, "check_trunk_merged", lambda root, check, warn: [
                "the trunk moved under the branch: merge it first: `git merge origin/main`"])
        elif check == "suites":
            # D13: done runs suites only with kit.done_runs_suites (land runs them); this check is counted when it is on
            import contextlib
            cfg = kit._posts._kit_config
            on = lambda *a, **k: dict(cfg(*a, **k) or {}, kit=dict((cfg(*a, **k) or {}).get("kit") or {}, done_runs_suites=True))  # noqa: E731
            stack = contextlib.ExitStack()
            stack.enter_context(mock.patch.object(kit._posts, "_kit_config", on))
            stack.enter_context(mock.patch.object(D, "suites_green", lambda p, pid, root, timeout=None, out=None:
                                                  "suites: red on %s's branch (tests/test_a.py): fix them" % pid))
            return stack
        elif check == "secrets":
            return mock.patch.object(D, "secrets_in_diff", lambda p, root, warn=None: ["secrets: a token in a.txt:1; then `git commit --amend`"])
        elif check == "pieces":
            return mock.patch.object(kit._guide, "pieces_open", lambda p: [{"n": 1, "title": "the second half"}])
        elif check == "report":
            self.post.pop("verdict")
        return mock.patch.dict(os.environ, {})

    def test_F40_each_of_the_8_checks_is_counted_under_its_own_kind(self):
        self.assertEqual(D.DONE_CHECKS, ("post", "audit", "history", "trunk", "suites", "secrets", "pieces", "report"))
        kinds = {}
        for check in D.DONE_CHECKS:
            self.post, self.refused, self.counted = dict(GOOD), [], []
            with self.refuse(check):
                rc, txt = self.done()
            self.assertEqual(rc, 1, (check, txt))
            self.assertEqual(len(self.refused), 1, (check, self.refused))
            self.assertEqual(len(self.refused[0]), 1, "only %s refused: %r" % (check, self.refused[0]))
            kinds[check] = kit._redo.redo_kind(self.refused[0][0])
        self.assertEqual(len(set(kinds.values())), 8, kinds)
        for check in ("audit", "history", "suites", "secrets", "pieces", "report"):
            self.assertIn(check, kinds[check], kinds)
        self.assertEqual(kinds["trunk"], "branch behind the trunk")

    def test_stress_F40_the_ledger_counted_kinds_reach_record_refusal_and_the_rest_do_not(self):
        with self.refuse("trunk"):
            self.done()
        self.assertEqual(len(self.counted), 1, self.counted)
        self.assertIn(kit._posts.refusal_kind(self.counted[0]), kit._posts.DONE_COUNTED_KINDS)
        self.counted = []
        with self.refuse("secrets"):
            self.done()
        self.assertEqual(self.counted, [], "a kind the ledger does not count is in the redo log only")

    def test_F40_a_refused_land_is_counted_by_its_kind(self):
        got = []
        with mock.patch.object(kit._board_facts, "_landing", lambda *a: (1, "land p3-x: NOT LANDED: conflict with main in a.txt")), \
                mock.patch.object(kit._posts, "record_refusal", lambda pid, text, kind=None, root=None: got.append((pid, text))), \
                mock.patch.object(kit._resume_delta, "design_gate", lambda cmd: ""), \
                mock.patch.object(kit._config_sync, "_startup_guard", lambda a, m: 0), \
                mock.patch.object(kit._sessions, "still_working_refusal", lambda *a, **k: ""), \
                mock.patch.object(sys, "stdout", new=open(os.devnull, "w")):
            rc = kit.main(["land", PID])
        self.assertEqual(rc, 1)
        self.assertEqual([g[0] for g in got], [PID])
        self.assertEqual(kit._posts.refusal_kind(got[0][1]), "conflict with the trunk")


class O12SuitesOnTheStepsBranch(unittest.TestCase):
    def setUp(self):
        self.root = repo(self)
        p = mock.patch.object(L, "kit_cfg", lambda: {"land_suites": "test -f fix.txt"})
        p.start()
        self.addCleanup(p.stop)

    def test_O12_the_suites_run_on_the_steps_branch_not_the_callers_main(self):
        self.assertFalse(os.path.exists(os.path.join(self.root, "fix.txt")), "the caller is on main")
        self.assertEqual(D.step_ref({"branch": "cl99"}, self.root), "origin/cl99")
        self.assertEqual(D.suites_green({"branch": "cl99"}, PID, self.root), "")
        red = D.suites_green({}, PID, self.root)                     # no branch named: this checkout, where it is red
        self.assertIn("suites: red on %s's branch" % PID, red)
        self.assertEqual(git(self.root, "worktree", "list").count("\n"), 0, "the throwaway tree is gone")

    def test_stress_O12_from_a_detached_main_and_the_branch_only_on_origin(self):
        git(self.root, "checkout", "-q", "--detach", "main")
        git(self.root, "branch", "-D", "cl99")                       # the part pushed it; this clone has origin's only
        self.assertEqual(D.step_ref({"branch": "cl99"}, self.root), "origin/cl99")
        self.assertEqual(D.suites_green({"branch": "cl99", "proof": {"branch": "main"}}, PID, self.root), "")
        self.assertEqual(D.step_ref({"branch": "gone"}, self.root), "")

    def test_stress_O12_on_the_branch_itself_it_runs_in_place(self):
        git(self.root, "checkout", "-q", "cl99")
        with mock.patch.object(L, "_Tree", side_effect=AssertionError("no copy when the branch is checked out")):
            self.assertEqual(D.suites_green({"branch": "cl99"}, PID, self.root), "")


if __name__ == "__main__":
    unittest.main()
