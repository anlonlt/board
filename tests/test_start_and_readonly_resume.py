"""P3.2b (the owner, 2026-12-08): `resume` only reads; its three writes move to where they belong.

- a part's step branch: `kit.py start --role part` (and the first-prompt hook, which runs it), never `resume`;
- the orchestrator's leader lease: `kit.py start --role orchestrator`, `land` and `done`, never `resume`;
- train close: `land`, never `resume`.

Breaks: put take_step_branch back in resume_role and test_part_resume_leaves_the_checkout_alone fails; leader_claim
back in it and test_orchestrator_resume_claims_no_lease fails; trains_autoclose back in it and
test_orchestrator_resume_closes_no_train fails; drop `start` and the start tests fail; drop land's close and
test_land_closes_the_trains_it_finished fails.

P3.2c (the owner, 2026-12-08): `resume` writes nothing at all. Its five other writes moved too: the checkout's fetch
and the board copy's fetch to `kit.py start` (and SessionStart's `fresh`), the first-resume record and the M5 delta
snapshot to `start`, the facts' board writes to where the facts are made (`facts`, `queue`, `launch`, `land`).
ReadOnly runs the real `.kit/kit.py` in a throwaway project whose origin moved (main, board-mirror) and whose board
has a launched step a dead session left: every `resume` form, both roles, leaves git's refs, shallow file, HEAD and
worktree, the board database and run_dir (session dirs included) byte for byte as they were.

Breaks: put any one of the five back in `resume` and test_every_resume_form_writes_nothing fails.

Run via: python3 -m pytest -q tests/test_start_and_readonly_resume.py
"""
import contextlib
import hashlib
import importlib
import json
import shutil
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
from test_handoff import kit  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit" / "hooks"))


def git(d, *a):
    r = subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, (a, r.stderr)
    return r.stdout.strip()


def run_main(args):
    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
        rc = kit.main(args)
    return rc, o.getvalue()


class PartRepo(unittest.TestCase):
    """A part's checkout on its own branch, lacking the step's saved work on `cl44`."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        git(self.d, "init", "-q", "-b", "main")
        git(self.d, "config", "user.email", "t@t"); git(self.d, "config", "user.name", "t")
        Path(self.d, "a.txt").write_text("base\n"); git(self.d, "add", "."); git(self.d, "commit", "-qm", "base")
        git(self.d, "checkout", "-qb", "cl44")
        Path(self.d, "work.txt").write_text("saved\n"); git(self.d, "add", "."); git(self.d, "commit", "-qm", "saved")
        self.saved = git(self.d, "rev-parse", "cl44")
        git(self.d, "checkout", "-q", "main"); git(self.d, "checkout", "-qb", "part-cl44")
        self.head = git(self.d, "rev-parse", "HEAD")
        self.posts = {"cl44-x": {"part": "CL44", "branch": "cl44", "title": "t", "train": "T", "status": "doing",
                                 "session_id": "old"},
                      "_orchestrator": {"session_id": "o"}}
        self.patches = [mock.patch.object(kit, "ROOT", self.d),
                        mock.patch.object(kit._compact, "_load_board_docs", return_value=(self.posts, {})),
                        mock.patch.object(kit._index, "_attached_boards", return_value=([], [])),
                        mock.patch.object(kit._resume_cmd, "mark_part_branch"),      # never mark this checkout's .kit/run
                        mock.patch.object(kit._index, "resume", return_value="R\n")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def has_saved(self):
        return subprocess.run(["git", "-C", self.d, "merge-base", "--is-ancestor", self.saved, "HEAD"]).returncode == 0

    def test_part_resume_leaves_the_checkout_alone(self):
        out = kit._resume_cmd.resume_role(None, "part", post="cl44-x")
        self.assertEqual(git(self.d, "rev-parse", "HEAD"), self.head)     # nothing merged by a read
        self.assertFalse(self.has_saved())
        self.assertIn("kit.py start --role part --post cl44-x", out)       # and it says what takes the branch

    def test_start_takes_the_part_branch_then_prints_the_brief(self):
        with mock.patch.object(kit._config_sync, "_startup_guard", return_value=None), \
                mock.patch.object(kit._resume_cmd, "resume_brief", return_value="# Brief: part CL44\n") as rb:
            rc, out = run_main(["start", "--role", "part", "--post", "cl44-x"])
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.has_saved())                                  # the step's work brought in
        self.assertIn("# Brief: part CL44", out)
        rb.assert_called_once()
        with mock.patch.object(kit._config_sync, "_startup_guard", return_value=None), \
                mock.patch.object(kit._resume_cmd, "resume_brief", return_value="# Brief: part CL44\n"):
            rc, out2 = run_main(["start", "--role", "part", "--post", "cl44-x"])   # a second run is harmless
        self.assertEqual(rc, 0, out2)
        self.assertNotIn("FIRST", out2)


class Orchestrator(unittest.TestCase):
    def setUp(self):
        self.posts = {"p1": {"part": "P1", "title": "t", "train": "T", "status": "done"},
                      "_train-T": {"train": "T", "goal": "g", "status": "open"},
                      "_orchestrator": {"session_id": "o"}}
        self.claim = mock.MagicMock(return_value={"device": "laptop", "heartbeat": "now", "ttl_minutes": 30,
                                                  "pushed": False})
        self.close = mock.MagicMock(return_value=[("T", "every step done", True)])
        caps = kit._board_git._platform_mod.caps
        self.patches = [mock.patch.object(kit._compact, "_load_board_docs", return_value=(self.posts, {})),
                        mock.patch.object(kit._index, "_attached_boards", return_value=([], [])),
                        mock.patch.object(kit._index, "resume", return_value="R\n"),
                        mock.patch.object(kit._guide, "git_copy_lines", return_value=[]),
                        mock.patch.object(kit._board_git._platform_mod, "caps", side_effect=lambda *a, **kw: dict(caps(*a, **kw), leader="local")),
                        mock.patch.object(kit._board_git, "_may_write_mirror", return_value=True),
                        mock.patch.object(kit._board_git, "leader_claim", self.claim),
                        mock.patch.object(kit._steps, "trains_autoclose", self.close)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def test_orchestrator_resume_claims_no_lease(self):
        kit._resume_cmd.resume_role("m", "orchestrator")
        self.claim.assert_not_called()

    def test_orchestrator_resume_closes_no_train(self):
        kit._resume_cmd.resume_role("m", "orchestrator")
        self.close.assert_not_called()

    def test_start_claims_the_lease_then_prints_the_brief(self):
        with mock.patch.object(kit._config_sync, "_startup_guard", return_value=None), \
                mock.patch.object(kit._resume_cmd, "resume_brief", return_value="# Brief: orchestrator\n"):
            rc, out = run_main(["start", "--role", "orchestrator"])
        self.assertEqual(rc, 0, out)
        self.claim.assert_called_once()
        self.assertIn("lease renewed", out)
        self.assertIn("# Brief: orchestrator", out)

    def test_land_closes_the_trains_it_finished_and_renews_the_lease(self):
        with mock.patch.object(kit._resume_delta, "design_gate", return_value=""), \
                mock.patch.object(kit._config_sync, "_startup_guard", return_value=None), \
                mock.patch.object(kit._board_facts, "_landing", return_value=(0, "LANDED p1")), \
                mock.patch.object(kit._steps, "_all_posts", return_value=dict(self.posts)), \
                mock.patch.object(kit._steps, "autoclose_artifact_lines", return_value=[]), \
                mock.patch.dict(os.environ, {"KIT_ROLE": "orchestrator"}):
            rc, out = run_main(["land", "p1"])
        self.assertEqual(rc, 0, out)
        self.close.assert_called_once()
        self.assertIn("train `T`", out)
        self.claim.assert_called_once()
        with mock.patch.object(kit._resume_delta, "design_gate", return_value=""), \
                mock.patch.object(kit._config_sync, "_startup_guard", return_value=None), \
                mock.patch.object(kit._board_facts, "_landing", return_value=(1, "NOT LANDED p1: red")), \
                mock.patch.object(kit._posts, "record_refusal"), \
                mock.patch.object(kit._steps, "_all_posts", return_value=dict(self.posts)):
            rc, out = run_main(["land", "p1"])
        self.assertEqual(rc, 1, out)
        self.close.assert_called_once()                                   # a refused land closes nothing more



class Hook(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, ".kit"))
        Path(self.d, ".kit", "kit.py").write_text("")
        self.sg = importlib.import_module("stage_gate")

    def run_prompt(self, env, part=""):
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "# Brief\n", "")
        data = {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "hi", "cwd": self.d}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(self.sg, "part_of", return_value=part), \
                mock.patch.object(self.sg.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(self.sg, "run_dir", return_value=self.d):
            first = self.sg.prompt(data, self.d)
            again = self.sg.prompt(data, self.d)
        return seen, first, again

    def test_the_hook_runs_start_for_a_part_once(self):
        seen, first, again = self.run_prompt({"KIT_ROLE": "part"}, part="cl44-x")
        self.assertEqual(len(seen), 1)
        self.assertIn("start", seen[0]); self.assertNotIn("resume", seen[0])
        self.assertEqual(seen[0][-4:], ["--role", "part", "--post", "cl44-x"])
        self.assertIn("# Brief", first); self.assertEqual(again, "")

    def test_the_hook_runs_start_for_the_orchestrator_once(self):
        seen, first, again = self.run_prompt({"KIT_ROLE": "orchestrator"})
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][-3:], ["start", "--role", "orchestrator"])
        self.assertIn("# Brief", first); self.assertEqual(again, "")


class LaunchLine(unittest.TestCase):
    def test_the_launch_line_names_start_and_both_forms_are_read(self):
        line = kit._steps._launch_text("cl44-x")
        self.assertIn("kit.py start --role part --post cl44-x", line)
        self.assertEqual(kit._steps.launch_post(line), "cl44-x")
        old = "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post cl44-x`: run it and do it."
        self.assertEqual(kit._steps.launch_post(old), "cl44-x")              # sessions launched before
        import guard_rules
        import observe_rules
        for t in (line, old):
            self.assertTrue(guard_rules.LAUNCH_RE.match(t), t)
            self.assertTrue(observe_rules.PART_PROMPT.match(t), t)

    def test_the_orchestrator_templates_start_with_start(self):
        raw = (ROOT / "kit" / "templates" / "ORCHESTRATOR.md").read_text(encoding="utf-8")
        self.assertNotIn("Your prompt is one command, `python3 -I .kit/kit.py resume", raw)
        self.assertIn("Your prompt is one command, `python3 -I .kit/kit.py start --role orchestrator`", raw)


if __name__ == "__main__":
    unittest.main()


POST = "ro-fixture-step"
A_POST = {"part": "ROF", "title": "A fixture step", "train": "fixture", "status": "in progress", "column": "info",
          "kind": "step", "task": "## The task\nDo the fixture thing.", "created_at": "2026-11-30T00:00:00Z",
          "session_id": "dead-session", "runner": "claude", "launched_at": "2026-11-30T00:00:00Z", "branch": ""}


def _make_db(path, posts):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,"
              " data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
    for pid, data in posts.items():
        c.execute("INSERT INTO docs VALUES ('posts', ?, 1, ?, '2026-11-30T00:00:00Z')", (pid, json.dumps(data)))
    c.commit()
    c.close()


class _Board(BaseHTTPRequestHandler):
    """The board server, recording every write it is sent (a read gets the fixture's post)."""
    writes = []

    def _answer(self):
        if self.command != "GET":
            n = int(self.headers.get("Content-Length") or 0)
            _Board.writes.append("%s %s %s" % (self.command, self.path, self.rfile.read(n)[:200]))
        doc = {"id": POST, "data": A_POST, "version": 1, "updated_at": "2026-11-30T00:00:00Z"}
        body = json.dumps({"temp": True} if self.path.endswith("/health") else doc if POST in self.path else
                          {"docs": [doc] if "posts" in self.path else []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _answer

    def log_message(self, *a):
        pass


class ReadOnly(unittest.TestCase):
    """P3.2c: the real `.kit/kit.py`, no mock: every resume form reads, and writes nothing anywhere (git, the board
    database, the board server, run_dir), but one file: P4.1b's fresh-read stamp (run_dir/brief/last), which the
    orchestrator's reply needs (`common.stale_read`). The test holds it to that file and checks it is stamped."""

    STAMP = os.path.join(".kit", "run", "brief", "last")

    def setUp(self):
        _Board.writes = []
        self.srv = HTTPServer(("127.0.0.1", 0), _Board)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = tempfile.mkdtemp(prefix="ro-")
        main = self.d = os.path.join(self.base, "main")
        os.makedirs(main)
        for rel in git(str(ROOT), "ls-files", ".kit").split():
            if rel.startswith(".kit/vendor/"):
                continue
            dst = os.path.join(main, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(str(ROOT), rel), dst)
        cfgp = os.path.join(main, ".kit", "config.json")
        with open(cfgp, encoding="utf-8") as fh:
            cfg = json.load(fh)
        cfg["kit"].pop("artifact", None)
        cfg["kit"]["consumers"] = []
        cfg["mirror"]["path"] = "../mirror-none"
        with open(cfgp, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=1)
        Path(main, ".gitignore").write_text(".kit/run/\n.kit/board_data/\n__pycache__/\n")
        git(self.base, "init", "-q", "-b", "main", main)
        git(main, "config", "user.email", "t@t"); git(main, "config", "user.name", "t")
        git(main, "add", "-A"); git(main, "commit", "-qm", "base")
        origin = os.path.join(self.base, "origin.git")
        git(self.base, "clone", "-q", "--bare", main, origin)
        git(main, "remote", "add", "origin", origin)
        empty = git(main, "commit-tree", git(main, "hash-object", "-w", "-t", "tree", "/dev/null"), "-m", "board")
        git(main, "push", "-q", "origin", empty + ":refs/heads/board-mirror")
        git(main, "fetch", "-q", "origin")
        git(main, "branch", "-q", "-u", "origin/main")
        # origin moves after this clone's last fetch: a fetch or a fast-forward would change refs
        other = os.path.join(self.base, "other")
        git(self.base, "clone", "-q", origin, other)
        git(other, "config", "user.email", "t@t"); git(other, "config", "user.name", "t")
        Path(other, "new.txt").write_text("new\n"); git(other, "add", "."); git(other, "commit", "-qm", "newer")
        git(other, "push", "-q", "origin", "main")
        b2 = git(other, "commit-tree", git(other, "hash-object", "-w", "-t", "tree", "/dev/null"), "-p",
                 "origin/board-mirror", "-m", "board 2")
        git(other, "push", "-q", "origin", b2 + ":refs/heads/board-mirror")
        self.db = os.path.join(main, ".kit", "board_data", "board.db")
        _make_db(self.db, {POST: dict(A_POST)})

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def state(self):
        d = self.d
        out = []
        for cmd in (["for-each-ref"], ["rev-parse", "HEAD"], ["status", "--porcelain", "--ignored"],
                    ["stash", "list"]):
            txt = subprocess.run(["git", "-C", d] + cmd, capture_output=True, text=True).stdout
            out.append("\n".join(x for x in txt.splitlines() if "__pycache__" not in x))   # Python's own, not kit's
        files = {}
        for top in (os.path.join(d, ".kit", "run"), os.path.join(d, ".kit", "board_data"),
                    os.path.join(d, ".git", "shallow"), os.path.join(d, ".git", "FETCH_HEAD")):
            if os.path.isfile(top):
                files[top] = hashlib.sha256(Path(top).read_bytes()).hexdigest()
            for r, _, fs in os.walk(top):
                for f in fs:
                    p = os.path.join(r, f)
                    files[os.path.relpath(p, d)] = hashlib.sha256(Path(p).read_bytes()).hexdigest()
        files.pop(self.STAMP, None)                     # P4.1b's stamp: the one write allowed, checked on its own
        return "\n".join(out), files

    def run_kit(self, *args, sid):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KIT_", "CLAUDE", "AGY_"))}
        env.update(KIT_BOARD_URL="http://127.0.0.1:%d" % self.srv.server_port, KIT_NO_BOARD_PUSH="1", KIT_TEST="1", KIT_MIRROR_FETCH="1",
                   KIT_STALE_OK="1", HOME=self.base, CLAUDE_CODE_SESSION_ID=sid)
        r = subprocess.run([sys.executable, "-I", ".kit/kit.py"] + list(args), cwd=self.d, env=env,
                           capture_output=True, text=True, timeout=180)
        return r.returncode, r.stdout + r.stderr

    def test_every_resume_form_writes_nothing(self):
        forms = [["resume"], ["resume", "--role", "orchestrator"], ["resume", "--brief"],
                 ["resume", "--role", "part", "--post", POST], ["resume", "--brief", "--role", "part", "--post", POST],
                 ["resume", "--role", "orchestrator"]]                       # a second one: no delta snapshot either
        stamp = os.path.join(self.d, self.STAMP)
        os.makedirs(os.path.dirname(stamp), exist_ok=True)   # an earlier read's stamp: run_dir exists before, as in use
        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write("2000-01-01T00:00:00Z\n")
        before = self.state()
        for i, args in enumerate(forms):
            with open(stamp, "w", encoding="utf-8") as fh:
                fh.write("2000-01-01T00:00:00Z\n")
            rc, out = self.run_kit(*args, sid="ro-session-%d" % (i % 2))
            with open(stamp, encoding="utf-8") as fh:
                self.assertNotEqual(fh.read(), "2000-01-01T00:00:00Z\n",
                                    "`kit.py %s` did not stamp the fresh read (P4.1b)" % " ".join(args))
            after = self.state()
            changed = sorted(k for k in set(before[1]) | set(after[1]) if before[1].get(k) != after[1].get(k))
            self.assertEqual((after[0], changed, _Board.writes), (before[0], [], []),
                             "`kit.py %s` wrote (rc %s): %s\n%s" % (" ".join(args), rc, changed, out[-1500:]))

    def test_start_makes_the_fetches_resume_no_longer_makes(self):
        old = git(self.d, "rev-parse", "origin/main")
        rc, out = self.run_kit("start", "--role", "orchestrator", sid="ro-start")
        self.assertNotEqual(git(self.d, "rev-parse", "origin/main"), old, out[-1500:])   # the checkout's fetch
        self.assertEqual(git(self.d, "rev-parse", "origin/board-mirror"),
                         git(os.path.join(self.base, "origin.git"), "rev-parse", "board-mirror"), out[-1500:])
