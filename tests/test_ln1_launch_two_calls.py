"""LN1: launching a part is one command, two tool calls at most (the owner, 2026-12-05: "Why is it so complicated for
you to launch a part?").

Measured before: LN1's own launch took 5 tool calls (launch refused, step differs + launch --anyway, create_session,
launch --session-id + artifact post, an ArtifactData batch). Now, on the web: `kit.py launch <post> [--differs ...]`
(the post in progress, in git before create_session), then create_session, whose hook records the session id.

- I1: a web launch is 2 tool calls: launch prints exactly one call (create_session), no ArtifactData call, no second
  launch; the hook after create_session records the session id on the post by itself.
- I2: two steps both [start now]: launching either first is not refused for order.
- I3: `launch <post> --differs "..."` writes the differs line and launches in the same call; a wording the circle gate
  refuses is refused once, with the accepted forms, and nothing is launched.
- I5: no write of the orchestrator's: the launch fields reach git before create_session, the part's copy keeps them over
  the older Artifact post, and the part's own write carries them; the hook failing names the one manual command.
- I6 [goal]: the live board's git copy and this repo's real config: every step the queue says start now launches with
  no refusal, in 2 tool calls.

Run via: python3 -m unittest tests.test_ln1_launch_two_calls -v
"""
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_launch as tl  # noqa: E402
import test_lw1_one_board_write as lw1  # noqa: E402
from test_handoff import ROOT, TOKEN  # noqa: E402

HOOKS = ROOT / "kit" / "hooks"
sys.path.insert(0, str(HOOKS))
PROMPT = "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it and do it."
TOOL_CALL = re.compile(r"`(create_session|ArtifactData|invoke_subagent)`|claude-code-remote `(\w+)`|kit\.py launch \S+ --session-id")


def load_hook(name="ln1_board_guard"):
    spec = importlib.util.spec_from_file_location(name, str(HOOKS / "observe_rules.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def calls_named(text):
    """The tool calls a text asks the session to make next: create_session, ArtifactData, a second launch."""
    out = []
    for m in TOOL_CALL.finditer(text or ""):
        out.append(m.group(1) or m.group(2) or "launch --session-id")
    out += ["ArtifactData"] * len(lw1.writes(text))
    return out


def step(part, title, created, files=(), **kw):
    return dict({"part": part, "title": title, "task": title + ".", "train": "t", "status": "planned",
                 "created_at": created, "column": "info"},
                **({"subtasks": [{"n": 1, "title": title, "files": list(files)}]} if files else {}), **kw)


class TwoCalls(tl.Base):
    web_repo = lw1.WebLaunch.web_repo                  # its helpers only: LW1's own tests stay in LW1's suite
    seed = lw1.WebLaunch.seed

    def setUp(self):
        super().setUp()
        os.environ["KIT_LAUNCH_NO_GIT"] = "1"           # the git copy is LN1's own test (I5), never this repo's mirror
        self.addCleanup(lambda: os.environ.pop("KIT_LAUNCH_NO_GIT", None))

    def hook_records(self, k, pid, sid, fail=None):
        """The PostToolUse hook after create_session, its `launch --session-id --recorded` run in this process."""
        hook = load_hook()

        def run(cmd, **kw):
            if fail:
                raise OSError(fail)
            i = cmd.index("launch")
            r = k._launch.launch(cmd[i + 1], url=self.url, token=TOKEN, session_id=cmd[i + 3], recorded="--recorded" in cmd)
            return subprocess.CompletedProcess(cmd, 0 if r.get("ok") else 1, k._launch.launch_text(r), "")
        hook.subprocess = type("FakeSubprocess", (), {"run": staticmethod(run), "SubprocessError": subprocess.SubprocessError})
        os.makedirs(os.path.join(k.ROOT, ".kit"), exist_ok=True)
        Path(k.ROOT, ".kit", "kit.py").touch()
        buf = io.StringIO()
        with redirect_stdout(buf):
            hook.on_create_session(k.ROOT, {"prompt": PROMPT % pid}, {"session_id": sid})
        said = json.loads(buf.getvalue())["hookSpecificOutput"]["additionalContext"] if buf.getvalue().strip() else ""
        return said

    def test_I1_a_web_launch_is_the_command_then_create_session(self):
        k, pid = self.web_repo()
        r = k._launch.launch(pid, url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        text = k._launch.launch_text(r)
        self.assertEqual(calls_named(text), ["create_session"], text)          # call 1 names one call: call 2
        said = self.hook_records(k, pid, "session_01LN1FAKE")
        self.assertTrue(said.startswith("LAUNCHED %s" % pid), said)
        self.assertEqual(calls_named(said), [], said)                          # nothing after create_session
        post = self.local("posts/" + pid)["data"]
        self.assertEqual((post["session_id"], post["status"]), ("session_01LN1FAKE", "in progress"))
        self.assertFalse(os.path.exists(os.path.join(k.ROOT, ".kit", "run", "launch", pid + ".json")))   # mark settled

    def test_stress_I1_retries_and_a_failed_hook_never_add_a_board_write(self):
        k, pid = self.web_repo()
        for _ in range(3):                      # launch run again while create_session hung: never an ArtifactData call
            r = k._launch.launch(pid, url=self.url, token=TOKEN)
            self.assertNotIn("ArtifactData", calls_named(k._launch.launch_text(r) if r.get("ok") else r.get("error", "")))
        said = self.hook_records(k, pid, "session_01LN1FAKE", fail="no python")
        self.assertIn("could not record it", said)                             # the one manual command, named
        self.assertEqual(calls_named(said), ["launch --session-id"], said)
        said = self.hook_records(k, pid, "")                                   # create_session answered no id
        self.assertIn("returned no session id", said)

    def test_I5_the_launch_fields_reach_git_first_and_ride_the_parts_write(self):
        k, pid = self.web_repo()
        order = []
        k._launch.launch_git_copy = lambda wait=True: order.append(("git", wait)) or "sent"
        r = k._launch.launch(pid, url=self.url, token=TOKEN)
        self.assertEqual(order, [("git", True)])                               # waited for, before create_session
        self.assertIn("git copy sent", k._launch.launch_text(r))
        k._launch.launch(pid, url=self.url, token=TOKEN, session_id="session_01PART", recorded=True)
        self.assertEqual(order[-1], ("git", False))
        # the part's container: its base is the older Artifact post (tl.POST), its copy the newer git one
        txt, calls = k._artifact.artifact_post(pid, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls], ["update"], txt)
        sent = json.loads(Path(calls[0]["file_path"]).read_text())
        for f in ("status", "launched_at", "branch", "session_id"):
            self.assertIn(f, sent)
        self.assertEqual(sent["status"], "in progress")

    def test_stress_I5_an_older_artifact_read_never_wipes_the_launch(self):
        k, pid = self.web_repo()
        k._launch.launch(pid, url=self.url, token=TOKEN)
        k._launch.launch(pid, url=self.url, token=TOKEN, session_id="session_01PART", recorded=True)
        d = Path(k._board_git._art_dir()) / "in" / "repos" / "board" / "posts"
        d.mkdir(parents=True, exist_ok=True)
        (d / (pid + ".json")).write_text(json.dumps(dict(tl.POST, updated_at="2026-11-23T00:00:01Z")))
        k._artifact.artifact_ingest(url=self.url, token=TOKEN)
        post = self.local("posts/" + pid)["data"]
        self.assertEqual((post["status"], post["session_id"]), ("in progress", "session_01PART"))
        self.assertTrue(post.get("launched_at"))

    def done_train(self, k, pid):
        for i, part in enumerate(("CL1", "CL10")):
            self.local("posts/done-%d" % i, {"title": "Done %s" % part, "part": part, "train": "cli", "status": "done",
                                             "column": "done", "verdict": "found the thing %s" % part,
                                             "created_at": "2026-11-20T00:00:0%dZ" % i})

    def test_I3_differs_is_written_and_launched_in_the_same_call(self):
        k, pid = self.web_repo()
        self.done_train(k, pid)
        r = k._launch.launch(pid, url=self.url, token=TOKEN)                         # the gate, as before
        self.assertFalse(r["ok"])
        self.assertIn("--differs", r["error"])                                # its fix is one call
        r = k._launch.launch(pid, url=self.url, token=TOKEN, differs="CL10: builds on its finding and launches in one call")
        self.assertTrue(r["ok"], r)
        self.assertIn("CL10", self.local("posts/" + pid)["data"]["differs"])
        self.assertEqual(calls_named(k._launch.launch_text(r)), ["create_session"])

    def test_stress_I3_a_refused_wording_launches_nothing(self):
        k, pid = self.web_repo()
        self.done_train(k, pid)
        for bad in ("   ", "short", "XCL10y and something else that is long enough to pass", "builds on cl1x mostly"):
            r = k._launch.launch(pid, url=self.url, token=TOKEN, differs=bad)
            self.assertFalse(r["ok"], bad)
            self.assertIn("None of them", r["error"])                         # the accepted forms, named
            post = self.local("posts/" + pid)["data"]
            self.assertEqual(post["status"], "planned")
            self.assertNotIn("differs", post)
        r = k._launch.launch(pid, url=self.url, token=TOKEN, differs="None of them: a new path through the launch")
        self.assertTrue(r["ok"], r)


class StartNow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = tl.load_kit("kit_ln1_queue")

    def test_I2_two_start_now_steps_launch_in_either_order(self):
        posts = {"a": step("A1", "First", "2026-11-26T08:00:00Z", files=["a.py"]),
                 "b": step("B1", "Second", "2026-11-26T09:00:00Z", files=["b.py"])}
        rows = {r["id"]: r for r in self.kit._queue_order.queue_rank(posts, areas={})}
        self.assertTrue(rows["a"]["can_start"] and rows["b"]["can_start"])
        self.assertIsNone(self.kit._queue_order.order_problem(posts, "b", areas={}))      # was: "A1 goes first"
        self.assertIsNone(self.kit._queue_order.order_problem(posts, "a", areas={}))

    def test_stress_I2_only_a_real_wait_is_refused_and_it_names_what_to_launch(self):
        posts = {"a": step("A1", "First", "2026-11-26T08:00:00Z", files=["x.py"]),
                 "b": step("B1", "Second", "2026-11-26T09:00:00Z", files=["x.py"]),
                 "c": step("C1", "Third", "2026-11-26T10:00:00Z", files=["c.py"]),
                 "h": step("H1", "Held", "2026-11-26T07:00:00Z", files=["h.py"], held={"why": "the owner waits"}),
                 "d": step("D1", "Fourth", "2026-11-26T11:00:00Z", files=["d.py"])}
        for pid in ("a", "c", "d"):
            self.assertIsNone(self.kit._queue_order.order_problem(posts, pid, areas={}), pid)
        why = self.kit._queue_order.order_problem(posts, "b", areas={})
        self.assertIn("B1 waits", why)
        self.assertIn("launch `a`", why)
        posts["a"].update(status="in progress", session_id="session_01RUN", launched_at="2026-11-26T11:00:00Z")
        self.assertIn("A1 runs", self.kit._queue_order.order_problem(posts, "b", areas={}))
        self.assertIsNone(self.kit._queue_order.order_problem(posts, "c", areas={}))
        for r in self.kit._queue_order.queue_rank(posts, areas={}):                         # the queue and launch agree, row by row
            if not r["held"] and not r["running"]:                              # held: `hold` decides; running: launched
                self.assertEqual(r["can_start"], self.kit._queue_order.order_problem(posts, r["id"], areas={}) is None, r)


def live_posts():
    """The live board's posts as its git copy (origin/board-mirror) holds them: one batch read."""
    ls = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "--name-only", "origin/board-mirror", "board/posts/"],
                        capture_output=True, text=True)
    if ls.returncode != 0:
        return None
    names = [n for n in ls.stdout.split() if n.endswith(".json")]
    p = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch"],
                       input="".join("origin/board-mirror:%s\n" % n for n in names).encode(), capture_output=True)
    posts, out = {}, p.stdout
    for n in names:
        head, out = out.split(b"\n", 1)
        size = int(head.split()[2])
        body, out = out[:size], out[size + 1:]
        try:
            posts[n.rsplit("/", 1)[1][:-5]] = json.loads(body.decode("utf-8"))
        except ValueError:
            pass
    return posts


class LiveBoard(TwoCalls):
    def test_I6_every_start_now_step_of_the_live_board_launches_unrefused_in_two_calls(self):
        posts = live_posts()
        self.assertTrue(posts, "the board's git copy (origin/board-mirror) is not fetched")
        k = tl.load_kit("kit_ln1_live")
        # a throwaway copy where nothing runs and nothing is held (a hold is the owner's board state, e.g. the cleanup's
        # freeze, not the code under test): every open step that can start does
        for q in posts.values():
            if isinstance(q, dict) and (k._state.post_state(q) == "running" or k._queue_order.step_hold(q)):
                q.update(status="planned")
                for f in ("session_id", "launched_at", "held"):
                    q.pop(f, None)
        ranked = k._queue_order.queue_rank(posts)
        rows = [r for r in ranked if r["can_start"]]
        self.assertTrue(rows, "the live board has no start-now step to measure")
        for r in ranked:                                                        # the queue and launch agree on all of it
            if not r["held"] and not r["running"]:
                self.assertEqual(k._queue_order.order_problem(posts, r["id"]) is None, r["can_start"], r)
        for r in rows:
            self.assertIsNone(k._queue_order.order_problem(posts, r["id"]), r["part"])
            gate = k._index.circle_gate(posts, r["id"], posts[r["id"]], "/nonexistent")
            if gate:                                                            # its fix is the launch call itself
                self.assertIn("kit.py launch %s --differs" % r["id"], gate)
        # one of them through the whole web launch with this repo's real config: 2 calls
        cfg = json.loads((ROOT / ".kit" / "config.json").read_text())
        real = dict(posts[rows[0]["id"]], part="CL99")
        for f in ("session_id", "launched_at", "branch", "differs"):
            real.pop(f, None)
        kk, pid = self.web_repo(config=dict(cfg, board_url="http://127.0.0.1:8765"), post=real)
        r = kk._launch.launch(pid, url=self.url, token=TOKEN, differs="None of them: measured as LN1's goal on the live board")
        self.assertTrue(r["ok"], r)
        self.assertEqual(calls_named(kk._launch.launch_text(r)), ["create_session"])
        said = self.hook_records(kk, pid, "session_01LIVE")
        self.assertEqual(calls_named(said), [], said)

    def test_stress_I6_the_live_board_as_it_runs_and_a_bad_differs_on_a_real_post(self):
        """The live board as it is (its running steps kept): the queue and launch still agree on every open, unheld
        step; and a real post launched with a wording the gate refuses is refused with nothing written."""
        posts = live_posts()
        self.assertTrue(posts, "the board's git copy (origin/board-mirror) is not fetched")
        k = tl.load_kit("kit_ln1_live_as_is")
        for r in k._queue_order.queue_rank(posts):
            if not r["held"] and not r["running"]:
                self.assertEqual(k._queue_order.order_problem(posts, r["id"]) is None, r["can_start"], r)
        cfg = json.loads((ROOT / ".kit" / "config.json").read_text())
        real = dict(posts["ln1-launching-a-part-is-one-command-two-tool"], part="CL99", train="cli", status="planned")
        for f in ("session_id", "launched_at", "branch", "differs"):
            real.pop(f, None)
        kk, pid = self.web_repo(config=dict(cfg, board_url="http://127.0.0.1:8765"), post=real)
        self.done_train(kk, pid)
        r = kk._launch.launch(pid, url=self.url, token=TOKEN, differs="it is different, trust me, very different indeed")
        self.assertFalse(r["ok"], r)
        self.assertEqual(self.local("posts/" + pid)["data"]["status"], "planned")
        self.assertNotIn("differs", self.local("posts/" + pid)["data"])


if __name__ == "__main__":
    unittest.main()
