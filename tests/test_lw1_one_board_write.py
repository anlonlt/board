"""LW1: a launch and a new step each cost one board write (the owner, 2026-12-02).

- I1: a web launch writes nothing to the Artifact before create_session answered; one pinned update with --session-id.
- I2: a step planned with `step new` here goes as one create, with no read first.
- I3 [outside]: that id is already on the Artifact: the create is refused, re-read, sent pinned; nothing overwritten.
- I4: the kit-copy merge test picks a far line of kit.py that is never blank nor repeated.
- I5 [goal]: this repo's real config and its real post from the board's git copy: launch costs one write.

Run via: python3 -m unittest tests.test_lw1_one_board_write -v
"""
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cl91_no_sync_layer as c91  # noqa: E402
import test_g2f_cl83_kit_copy_merge as g2f  # noqa: E402
import test_launch as tl  # noqa: E402
from test_handoff import ROOT, TOKEN, kit  # noqa: E402

CALL = re.compile(r"^- `ArtifactData` (\{.*\})$", re.M)


def writes(text):
    return [json.loads(x) for x in CALL.findall(text or "")]


class WebLaunch(tl.Base):
    def web_repo(self, config=None, post=None, versions=None):
        repo = self.seed(config or {"project": "Board", "board_url": "http://127.0.0.1:8765", "kit": {
            "runtime": "local", "github": "anlonlt/board", "artifact": {"url": tl.ART_URL, "prefix": "repos/board/"}}},
            post=post)
        os.environ["CLAUDE_CODE_REMOTE"] = "true"
        k = self.kit_in(repo)
        pid = "cl99-launch-me"
        for did, data in ((pid, post or tl.POST), ("_trains", tl.TRAINS)):
            base = Path(k._board_git._base_path("posts", did))
            base.parent.mkdir(parents=True, exist_ok=True)
            base.write_text(json.dumps(data))
        art = Path(k._board_git._art_dir())
        art.mkdir(parents=True, exist_ok=True)
        (art / "seen.json").write_text(json.dumps({"versions": versions or {
            "repos/board/posts/" + pid: {"version": 2, "at": time.time()},
            "repos/board/posts/_trains": {"version": 7, "at": time.time()}}, "read_at": time.time()}))
        return k, pid

    def seed(self, config, post=None):
        repo = tl.make_repo(self.tmp / "repo", config)
        self.local("posts/cl99-launch-me", dict(post or tl.POST))
        self.local("posts/_trains", dict(tl.TRAINS))
        return repo

    def test_I1_web_launch_writes_once_and_only_with_the_session_id(self):
        k, pid = self.web_repo()
        r = k._launch.launch(pid, url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        self.assertIn("create_session", r)
        self.assertEqual(writes(r.get("post_calls")) + writes(k._launch.launch_text(r)), [])    # nothing before the id
        r2 = k._launch.launch(pid, url=self.url, token=TOKEN, session_id="session_01FAKE")
        self.assertTrue(r2["ok"], r2)
        w = writes(r2.get("post_calls"))
        self.assertEqual([(c["action"], c["doc_id"], c.get("if_version")) for c in w], [("update", pid, 2)])

    def test_stress_I1_a_launch_retried_before_create_session_still_writes_nothing(self):
        k, pid = self.web_repo()
        r = k._launch.launch(pid, url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        self.assertEqual(writes(r.get("post_calls")), [])
        for _ in range(3):                                   # the session ran launch again while create_session hung
            r = k._launch.launch(pid, url=self.url, token=TOKEN)     # refused (taken) or not: never a board write
            self.assertEqual(writes(r.get("post_calls")) + writes(k._launch.launch_text(r) if r.get("ok") else ""), [])
        r2 = k._launch.launch(pid, url=self.url, token=TOKEN, session_id="session_01FAKE")
        self.assertEqual(len(writes(r2.get("post_calls"))), 1)

    def test_I5_this_repo_real_config_and_post_cost_one_write(self):
        """The goal on real data: this repo's own .kit/config.json and LW1's own post as the board's git copy holds it."""
        cfg = json.loads((ROOT / ".kit" / "config.json").read_text())
        raw = subprocess.run(["git", "-C", str(ROOT), "show",
                              "origin/board-mirror:board/posts/lw1-one-board-write-per-launch-and-per-new-s.json"],
                             capture_output=True, text=True)
        self.assertEqual(raw.returncode, 0, "the board's git copy (origin/board-mirror) is not fetched: " + raw.stderr)
        real = json.loads(raw.stdout)
        post = {k: v for k, v in real.items() if k not in ("session_id", "launched_at", "branch")}
        post.update(status="planned", part="CL99", train=real.get("train") or "enforced-memory")
        cfg = dict(cfg, board_url="http://127.0.0.1:8765")
        k, pid = self.web_repo(config=cfg, post=post)
        self.assertEqual(k._board_git.artifact_url(), cfg["kit"]["artifact"]["url"])
        r = k._launch.launch(pid, url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        r2 = k._launch.launch(pid, url=self.url, token=TOKEN, session_id="session_01REAL")
        total = writes(r.get("post_calls")) + writes(r2.get("post_calls"))
        self.assertEqual(len(total), 1, total)
        live = c91.FakeArtifact()
        live.docs["repos/board/posts/" + pid] = (2, dict(post))
        live.call(total[0])                                   # pinned to the version read: the Artifact takes it
        self.assertEqual(live.docs["repos/board/posts/" + pid][1]["session_id"], "session_01REAL")


class NewStep(c91.Session):
    def plan(self):
        old = os.environ.get("KIT_BOARD_TOKEN")
        os.environ["KIT_BOARD_TOKEN"] = TOKEN                 # board_cli talks to this test's board, never the real one
        self.addCleanup(lambda: os.environ.pop("KIT_BOARD_TOKEN", None) if old is None
                        else os.environ.__setitem__("KIT_BOARD_TOKEN", old))
        self.read()                                           # the container's first read (an empty board)
        self.local("posts", "_trains", {"title": "Trains", "column": "info", "rows": [],
                                        "created_at": "2026-11-01T00:00:00Z"})
        r = kit._step_new.step_new("enforced-memory", "LW9", "A planned step", task="1. do the thing", review=False,
                         keep_train="test", keep_whole="test")
        self.assertNotIn("error", r, r)
        return r["post"]

    def test_I2_step_new_here_is_one_create_with_no_read(self):
        pid = self.plan()
        n = len(self.calls)
        txt, ok, calls = self.post(pid)
        self.assertEqual([(c["action"], c["doc_id"], c.get("if_version")) for c in calls], [("set", pid, None)], txt)
        self.assertEqual(ok, [True])
        self.assertEqual(len(self.calls) - n, 1)              # one write, no get before it

    def test_stress_I2_a_post_never_marked_new_is_still_read_first(self):
        """The mark is what skips the read: a post that came here from git (not made here) is read before a write."""
        self.read()
        self.local("posts", c91.PID, dict(c91.POST, updated_at="2026-11-30T05:00:00Z"))
        txt, ok, calls = self.post()
        self.assertEqual([(c["action"], c["doc_id"]) for c in calls], [("get", c91.PID)], txt)

    def test_I3_an_id_already_on_the_artifact_is_refused_reread_and_pinned(self):
        pid = self.plan()
        self.live.write(c91.PRE + "posts", pid, {"title": "made elsewhere", "owner_note": "keep me"})
        txt, ok, calls = self.post(pid)
        self.assertEqual(ok, [False], txt)                   # the blind create is refused by the Artifact
        txt, ok, calls = self.post(pid)
        self.assertEqual([(c["action"], c["doc_id"]) for c in calls], [("get", pid)], txt)
        self.read_files_in()
        txt, ok, calls = self.post(pid)
        self.assertEqual(ok, [True], txt)
        self.assertEqual(calls[0]["action"], "update")
        self.assertIsNotNone(calls[0].get("if_version"))
        self.assertEqual(self.live.docs[c91.PRE + "posts/" + pid][1].get("owner_note"), "keep me")

    def test_stress_I3_the_clash_never_turns_into_an_unpinned_overwrite(self):
        pid = self.plan()
        self.live.write(c91.PRE + "posts", pid, {"title": "made elsewhere"})
        for _ in range(4):
            txt, ok, calls = self.post(pid)
            for c in calls:
                if c["action"] in ("set", "update") and c["doc_id"] == pid:
                    self.assertTrue(c.get("if_version") or c["action"] == "set", c)
            if calls and calls[0]["action"] == "get":
                self.read_files_in()
        sets = [c for c in self.calls if c["action"] == "set" and c.get("doc_id") == pid]
        self.assertEqual(len(sets), 1)                        # one blind create tried, never a second

    def read_files_in(self):
        kit._artifact.artifact_ingest(url=self.url, token=TOKEN)


class FarLine(unittest.TestCase):
    def test_I4_far_line_of_this_kit_py_is_unique_and_not_blank(self):
        s = (ROOT / ".kit" / "kit.py").read_text(encoding="utf-8")
        far = g2f.far_line(s)
        self.assertTrue(far.strip())
        self.assertEqual(s.count(far), 1)
        self.assertGreater(s.index(far), len(s) // 3)

    def test_stress_I4_blank_and_repeated_middle_lines_are_skipped(self):
        text = "#!/usr/bin/env python3\n" + "x = 1\n" * 5 + "\n\n" + "    return out\n" * 3 + "y = 2\n" + "    return out\n"
        far = g2f.far_line(text)
        self.assertEqual(far, "y = 2")


if __name__ == "__main__":
    unittest.main()
