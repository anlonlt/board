"""P2.3: save_on_stop.py, the one Stop / PreCompact / SessionEnd hook, and the only hook that writes git.

- One Stop does, in one process: the work in progress saved and pushed (kit_wip's crash backup, waited for), the
  branch's commits pushed (kit_stop), the stop refused once a turn while tracked files are changed (R6).
- Accept (the plan): 50 Stop events while the agent commits in a loop give 0 index.lock errors. Measured 2026-12-07 on
  this container: without GIT_OPTIONAL_LOCKS=0 in the hook, 5 errors in 7 runs of 50 (`git status` refreshes the index
  under index.lock); with it, 0 in 9 runs.
- Its other parts keep their own suites, retargeted: sw3 (memory sweep), rf1 (the push's redo log), nl1 (hook-written
  lines never demand a commit), cl62 (start-now gate), cl89 (it pushes), m12/m13 (hand-over), cl37 (usage row), cl55.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "kit" / "hooks" / "save_on_stop.py"
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY", "GIT_"))}


def git(cwd, *a, check=True):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),
                          capture_output=True, text=True, check=check)


class Project(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="sos-"))
        self.addCleanup(__import__("shutil").rmtree, self.t, True)
        self.origin = self.t / "origin.git"
        git(self.t, "init", "-q", "--bare", str(self.origin))
        self.p = self.t / "p"
        git(self.t, "init", "-q", "-b", "work", str(self.p))
        (self.p / ".kit").mkdir()
        (self.p / ".kit" / "landing.py").write_bytes((ROOT / "kit" / "landing.py").read_bytes())
        __import__("shutil").copytree(ROOT / "kit" / "kitcore", self.p / ".kit" / "kitcore")   # P3.1a: landing.py forwards to it
        (self.p / ".kit" / "config.json").write_text(json.dumps({"kit": {"wip": "push"}}))
        (self.p / ".git" / "info" / "exclude").write_text(".kit/\n")
        (self.p / "a.txt").write_text("0\n")
        git(self.p, "add", "a.txt")
        git(self.p, "commit", "-qm", "base")
        git(self.p, "remote", "add", "origin", str(self.origin))
        git(self.p, "push", "-q", "-u", "origin", "work")

    def stop(self, turn, **env):
        payload = {"hookEventName": "Stop", "conversationId": "sos-" + self.t.name, "terminationReason": "NO_TOOL_CALL",
                   "lastUserInput": turn, "cwd": str(self.p)}
        r = subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(payload), capture_output=True, text=True,
                           timeout=120, env=dict(ENV, CLAUDE_PROJECT_DIR=str(self.p), **env))
        return r

    def remote(self, ref):
        return git(self.origin, "rev-parse", "-q", "--verify", ref, check=False).stdout.strip()


class OneStop(Project):
    def test_one_stop_saves_pushes_and_refuses_once(self):
        (self.p / "b.txt").write_text("mine\n")
        git(self.p, "add", "b.txt")
        git(self.p, "commit", "-qm", "b")                                   # committed, not pushed
        (self.p / "a.txt").write_text("1\n")                                # changed, not committed
        r = self.stop("t1")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "continue", out)                  # agy: refused once, with the reason
        self.assertIn("1 tracked files changed and not committed", out["reason"])
        self.assertEqual(self.remote("refs/heads/work"), git(self.p, "rev-parse", "HEAD").stdout.strip())   # pushed
        self.assertTrue(self.remote("refs/heads/wip/work"), "the work in progress is on origin before the hook returns")
        self.assertEqual(json.loads(self.stop("t1").stdout)["decision"], "allow")                      # once a turn
        self.assertEqual(git(self.p, "status", "--porcelain", "--untracked-files=no").stdout.strip(), "M a.txt")  # never committed for it

    def test_the_hook_takes_no_optional_lock(self):
        self.assertIn('os.environ["GIT_OPTIONAL_LOCKS"] = "0"', HOOK.read_text())


class NoLockRace(Project):
    def test_fifty_stops_while_the_agent_commits(self):
        errors = []

        def agent():
            for i in range(120):
                with open(self.p / "a.txt", "a") as fh:
                    fh.write("%d\n" % i)
                (self.p / ("f%d.txt" % i)).write_text("n%d\n" % i)
                for step in (("add", "-A"), ("commit", "-qm", "c%d" % i)):
                    r = git(self.p, *step, check=False)
                    if "index.lock" in r.stderr:
                        errors.append(r.stderr.strip()[:120])
        th = threading.Thread(target=agent)
        th.start()
        for i in range(50):
            r = self.stop("t%d" % i)
            if "index.lock" in r.stdout + r.stderr:
                errors.append("hook: " + (r.stdout + r.stderr).strip()[:120])
        th.join()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
