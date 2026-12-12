"""P3.1b: the landing features of the open steps, one case each.

- BG1: `kit.py land --bg` / `done --bg` run detached; the result is a file under run_dir()/land/ that the next resume
  shows once. Nothing is triggered by a task checkbox.
- RG1: end-session on a step's branch (or in a part's session) pushes the branch only; `kit.py land` is the one way
  onto the trunk.
- R8: the queue reads `blocked_by`: a prerequisite that is complete but not landed holds the step, and launch refuses it.
- CL63: `launch --take` sets the step's runner and records whose it was.

No real suite runs here: land and done are never run on this repo; the detached run is a stand-in script.

Run via: python3 -m unittest tests.test_landing_features -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_landing as _landing  # noqa: E402  (modules, not classes: their own cases are not collected again here)
import test_launch as _launch  # noqa: E402

POST, TOKEN = _launch.POST, _launch.TOKEN

ROOT = Path(__file__).resolve().parent.parent


def load_kit(name="kit_landing_features"):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / "scripts" / "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def step(part, status="planned", created="2026-12-01T10:00:00Z", **kw):
    d = {"part": part, "title": part, "task": "", "train": "t", "status": status, "created_at": created, "column": "info"}
    d.update(kw)
    return d


class BG1Background(unittest.TestCase):
    def setUp(self):
        self.kit = load_kit()
        self.t = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.t, True))
        p = mock.patch.dict(os.environ, {"KIT_RUN_DIR": os.path.join(self.t, "run")})
        p.start()
        self.addCleanup(p.stop)
        self.lc = self.kit._landing_core

    def test_bg1_the_detached_run_leaves_its_result_and_resume_says_it_once(self):
        fake = Path(self.t, "kit.py")          # stands in for kit.py: records its args where BG1 told it to
        fake.write_text("import json, os, sys\njson.dump({'cmd': sys.argv[1], 'post': sys.argv[2], 'rc': 0, 'ok': True, "
                        "'text': 'landed s1', 'at': 'now'}, open(os.environ['KIT_BG_RESULT'], 'w'))\n")
        proc, path = self.lc.bg_start("land", "s1", str(fake), self.t)
        self.assertEqual(path, os.path.join(self.t, "run", "land", "s1.json"))
        for _ in range(100):                    # signal: the stand-in writes one small file; 10 s is far past it
            if os.path.isfile(path):
                break
            time.sleep(0.1)
        lines = self.lc.bg_lines(self.t)
        self.assertIn("## Background results (shown once)", lines)
        self.assertTrue(any(x.startswith("- land s1: ok") and "landed s1" in x for x in lines), lines)
        self.assertEqual(self.lc.bg_lines(self.t), [])            # once
        # in the detached run, the command's own result is what lands in the file
        with mock.patch.dict(os.environ, {"KIT_BG_RESULT": path}):
            self.lc.bg_record("done", "s1", 1, "NOT DONE: s1\nreport: verdict missing")
        self.assertEqual(json.load(open(path))["rc"], 1)
        failed = self.lc.bg_lines(self.t)
        self.assertTrue(any("FAILED (rc 1)" in x for x in failed), failed)
        self.assertIn("    NOT DONE: s1", failed, "a failure is said whole, not its last line (O3)")
        self.assertIsNone(self.lc.bg_record("done", "s1", 0, ""))   # not a background run: nothing written

    def test_bg1_land_bg_starts_the_detached_run_and_lands_nothing_here(self):
        with mock.patch.object(self.lc, "bg_start", return_value=(4242, os.path.join(self.t, "run", "land", "s1.json"))) as bs, \
                mock.patch.object(self.kit._board_facts, "_landing") as la, mock.patch.object(self.kit._config_sync, "_startup_guard", return_value=0), \
                mock.patch.object(self.kit._resume_delta, "design_gate", return_value=""), \
                mock.patch.object(self.kit._sessions, "still_working_refusal", return_value=""):   # not this repo's live board (D17)
            rc = self.kit.main(["land", "s1", "--bg"])
        self.assertEqual(rc, 0)
        la.assert_not_called()
        self.assertEqual(bs.call_args[0][:2], ("land", "s1"))


class RG1PartBranch(_landing.Board):
    conf = dict(_landing.Board.conf, land="at_done")    # the mode that used to merge at end-session

    def test_rg1_a_parts_end_session_pushes_its_branch_and_never_merges(self):
        before = self.remote()
        r = self.run_("end_session.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing merged", r.stdout)
        self.assertEqual(self.remote(), before)
        self.assertEqual(self.remote("s1"), self.g("rev-parse", "HEAD").stdout.strip())
        # a part's session on a branch no step names: pushed, never merged either
        self.g("checkout", "-q", "-b", "scratch")
        self.put("other.txt", "x\n")
        r = self.run_("end_session.py", KIT_ROLE="part")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("only through `kit.py land <post>`", r.stdout)
        self.assertEqual(self.remote(), before)


class R8BlockedBy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = load_kit("kit_landing_features_r8")

    def test_r8_a_prerequisite_done_but_not_landed_holds_the_step(self):
        posts = {"a": step("A", status="complete"), "b": step("B", blocked_by=["A"])}
        row = {r["part"]: r for r in self.kit._queue_order.queue_rank(posts, areas={}, modules={})}["B"]
        self.assertFalse(row["can_start"])
        self.assertIn("A has not landed (its blocked_by)", row["waits"])
        self.assertIn("A has not landed", self.kit._queue_order.order_problem(posts, "b", areas={}, modules={}))
        landed = dict(posts, a=step("A", status="complete: landed at abc123", landed="abc123"))
        self.assertTrue({r["part"]: r for r in self.kit._queue_order.queue_rank(landed, areas={}, modules={})}["B"]["can_start"])
        self.assertIsNone(self.kit._queue_order.order_problem(landed, "b", areas={}, modules={}))
        dropped = dict(posts, a=step("A", status="closed: dropped"))      # a dropped prerequisite holds nothing
        self.assertTrue({r["part"]: r for r in self.kit._queue_order.queue_rank(dropped, areas={}, modules={})}["B"]["can_start"])


class CL63Take(_launch.Base):
    seed, fake_claude = _launch.Launch.seed, _launch.Launch.fake_claude   # the helpers, not Launch's own cases

    def test_cl63_a_takeover_sets_the_runner_and_says_whose_it_was(self):
        repo = self.seed({"project": "Board", "board_url": "x", "kit": {"runtime": "local"}})
        self.local("posts/cl99-launch-me", dict(POST, status="in progress", runner="agy", session_id="old-session",
                                                branch="cl99", launched_at="2026-12-01T00:00:00Z"))
        self.fake_claude()
        k = self.kit_in(repo)
        r = k._launch.launch("cl99-launch-me", url=self.url, token=TOKEN, web=False, gate=False, take=True)
        self.assertTrue(r["ok"], r)
        p = self.local("posts/cl99-launch-me")["data"]
        self.assertEqual(p["runner"], "claude-cli")
        self.assertEqual((p["taken"]["from"], p["taken"]["session"], p["taken"]["by"]), ("agy", "old-session", "claude-cli"))
        self.assertEqual(r["taken_from"], "agy")


if __name__ == "__main__":
    unittest.main()
