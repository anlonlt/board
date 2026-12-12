"""CL16: the board travels in git, always current (real repositories, a real board server, a bare origin).

The 2026-11-22 loss: four step posts made while the board server ran with --auto-sync-push never reached
origin/board-mirror. Cause: the delta cursor `db_seq` lived in git (board/sync.json) but counts ONE board.db's changes;
another machine's (or a web session's) higher number made every delta ask for seq > it and write nothing, while the
commit and the push reported success. These tests fail on that code.

Run via: python3 -m unittest tests.test_cl16_board_in_git -v
"""
import json
import re
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "Board": ("board_copy",),
}
SOURCES = (("scripts/kit.py", "kit.py"), ("kit/board/board_server.py", "board_server.py"),
           ("kit/board/board_cli.py", "board_cli.py"), ("kit/end_session.py", "end_session.py"),
           ("kit/handover.py", "handover.py"), ("kit/web_takeover.py", "web_takeover.py"))
SKIP = {"board_data", "run", "__pycache__", "artifact-files"}
TOKEN = "cl16-test-token"
# Resume prints wall-clock ages ("quiet 53 min" on a stalled step, "11d 3h old" on a question): two resumes compared line
# for line must read ONE clock, or a minute ticking over between them is a "difference" (I5 failed 1 run in 3, 12-04).
CLOCK = r"""
import datetime as _dt, runpy, sys, time
T = float(sys.argv[1])
sys.argv = sys.argv[2:]
_real = _dt.datetime

class _Frozen(_real):
    @classmethod
    def now(cls, tz=None):
        return _real.fromtimestamp(T, tz)
    @classmethod
    def utcnow(cls):
        return _real.fromtimestamp(T, _dt.timezone.utc).replace(tzinfo=None)
    @classmethod
    def today(cls):
        return _real.fromtimestamp(T)
_dt.datetime = _Frozen
time.time = lambda: T
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Board(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="cl16-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY", "GIT_"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, KIT_NO_LAUNCH="1", KIT_TEST="1",
                        KIT_TEST_GUARD=str(ROOT / "kit" / "test_guard.py"), KIT_USAGE_SELF="0", KIT_IMPORT_AT_START="0",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.o = os.path.join(self.t, "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.o], check=True)
        self.src = os.path.join(self.t, "src")
        os.makedirs(self.src)
        self.g("init", "-q", "-b", "main")
        shutil.copytree(str(ROOT / ".kit"), os.path.join(self.src, ".kit"), ignore=lambda d, names: [n for n in names if n in SKIP])
        shutil.copy(str(ROOT / "kit" / "test_guard.py"), os.path.join(self.src, ".kit", "test_guard.py"))
        for src, inst in SOURCES:                          # the sources are tested, not an installed copy (recheck 12-01)
            shutil.copy(str(ROOT / src), os.path.join(self.src, ".kit", inst))
        cfg = json.loads(Path(ROOT, ".kit", "config.json").read_text())
        cfg["mirror"] = {"branch": "board-mirror", "path": "../src-mirror", "overlap_hours": 1}
        cfg.pop("board_url", None)
        k = cfg.setdefault("kit", {})
        for key in ("artifact", "artifact_url", "portfolio", "web_env"):
            k.pop(key, None)
            cfg.pop(key, None)
        Path(self.src, ".kit", "config.json").write_text(json.dumps(cfg, indent=1))
        Path(self.src, ".gitignore").write_text(".kit/board_data/\n.kit/run/\n__pycache__/\n")
        self.g("add", "-A")
        self.g("commit", "-qm", "init")
        self.g("remote", "add", "origin", self.o)
        self.g("push", "-q", "origin", "main")
        self.g("push", "-q", "origin", "main:board-mirror")
        self.kit("init", d=self.src)
        self.servers = []
        self.addCleanup(self._stop_servers)

    def _stop_servers(self):
        for p, log in self.servers:
            try:
                os.killpg(p.pid, 9)
            except OSError:
                p.kill()
            p.wait()
            log.close()

    # ------------------------------------------------------------------ helpers
    def g(self, *a, d=None):
        return subprocess.run(["git", "-C", d or self.src] + list(a), capture_output=True, text=True, env=self.env)

    def run_(self, script, *a, d=None, **env):
        d = d or self.src
        return subprocess.run([sys.executable, "-I", os.path.join(d, ".kit", script)] + list(a), capture_output=True,
                              text=True, env=dict(self.env, **env), cwd=d, timeout=180)

    def kit(self, *a, d=None, **env):
        return self.run_("kit.py", *a, d=d, **env)

    def resume_at(self, t, d=None, **env):
        """`kit.py resume` as it reads at the instant t (epoch seconds): the same clock for both sides of a comparison."""
        d = d or self.src
        return subprocess.run([sys.executable, "-I", "-c", CLOCK, str(t), os.path.join(d, ".kit", "kit.py"), "resume"],
                              capture_output=True, text=True, env=dict(self.env, **env), cwd=d, timeout=180)

    def serve(self, d=None, sync="0.2", push=True, **env):
        d = d or self.src
        port = free_port()
        log = open(os.path.join(self.t, "server-%d.log" % port), "w+")
        args = [sys.executable, "-I", os.path.join(d, ".kit", "board_server.py"), "--port", str(port), "--root", d,
                "--token", TOKEN, "--auto-sync-interval", sync] + (["--auto-sync-push"] if push else [])
        p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=dict(self.env, **env), cwd=d,
                             start_new_session=True)       # its pushes (kit.py push, git) stop with it
        self.servers.append((p, log))
        url = "http://127.0.0.1:%d" % port
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        return url, log

    def on_origin(self, pid, timeout=20.0):
        """The post as origin/board-mirror holds it, waiting up to timeout; None if it never arrives."""
        end = time.time() + timeout
        while time.time() < end:
            r = subprocess.run(["git", "-C", self.o, "show", "board-mirror:board/posts/%s.json" % pid], capture_output=True, text=True)
            if r.returncode == 0:
                return json.loads(r.stdout)
            time.sleep(0.2)
        return None

    def foreign_cursor(self, m, seq=9999):
        """sync.json in git as another machine's board left it: a delta cursor far above this board.db's."""
        p = os.path.join(m, "board", "sync.json")
        st = json.loads(Path(p).read_text()) if os.path.exists(p) else {"cursor": "2026-11-22T00:00:00Z", "log": []}
        st.update(db_seq=seq, db_seqs={"another-machine": seq}, cursor=st.get("cursor") or "2026-11-22T00:00:00Z")
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        Path(p).write_text(json.dumps(st))
        self.g("add", "-A", "board", d=m)
        self.g("commit", "-qm", "another machine's sync", d=m)
        self.assertEqual(self.g("push", "-q", "origin", "HEAD:board-mirror", d=m).returncode, 0)

    # ------------------------------------------------------------------ the diagnosis, as tests
    def test_I3_a_step_change_reaches_origin_even_after_another_machines_cursor(self):
        url, log = self.serve()
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN)
        self.assertEqual(self.run_("board_cli.py", "set", "posts", "p-first", "--data", '{"title":"first","column":"info"}', **env).returncode, 0)
        self.assertIsNotNone(self.on_origin("p-first"), "the first write never reached origin/board-mirror")
        self.foreign_cursor(os.path.join(self.t, "src-mirror"))
        r = self.kit("step", "new", "--train", "cli", "--part", "CL97", "--title", "after the other machine",
                     "--task", "do one thing", "--keep-train", "test", **env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        pid = json.loads(r.stdout)["post"]
        got = self.on_origin(pid)
        log.seek(0)
        self.assertIsNotNone(got, "step %s never reached origin/board-mirror (server log: %s)" % (pid, log.read()[-800:]))
        self.assertEqual(got["part"], "CL97")

    def test_stress_I3_a_failed_sync_is_said_in_the_server_log_and_retried(self):
        m = os.path.join(self.t, "src-mirror")
        self.g("checkout", "-q", "--detach", d=m)          # not on board-mirror: the kit refuses to commit there
        url, log = self.serve(KIT_AUTO_SYNC_RETRY_MAX="0.5")
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN)
        self.run_("board_cli.py", "set", "posts", "p-held", "--data", '{"title":"held","column":"info"}', **env)
        text = ""
        for _ in range(60):
            log.seek(0)
            text = log.read()
            if "[auto-sync]" in text and "FAILED" in text:
                break
            time.sleep(0.2)
        self.assertIn("FAILED", text)                       # said, never a quiet success (R8) ...
        self.assertIn("board-mirror", text)                 # ... naming the branch the copy is not on
        self.g("checkout", "-q", "board-mirror", d=m)       # fixed by hand: the retry sends it, with no new write
        self.assertIsNotNone(self.on_origin("p-held"), "the retry never sent the held post")
        for _ in range(30):
            log.seek(0)
            if "recovered" in log.read():
                break
            time.sleep(0.2)
        log.seek(0)
        self.assertIn("recovered", log.read())

    def test_a_refused_commit_is_an_error_not_committed(self):
        m = os.path.join(self.t, "src-mirror")
        hooks = os.path.join(self.t, "hooks")
        os.makedirs(hooks)
        Path(hooks, "pre-commit").write_text("#!/bin/sh\necho refused-by-hook >&2\nexit 1\n")
        os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
        self.g("config", "core.hooksPath", hooks, d=m)
        Path(m, "board", "posts").mkdir(parents=True, exist_ok=True)
        Path(m, "board", "posts", "x.json").write_text('{"title": "x"}\n')
        r = self.kit("sync", os.path.join(m, "board"), "--at", "2026-11-27T00:00:00Z", "--commit", d=self.src)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("refused-by-hook", r.stdout + r.stderr)

    # ------------------------------------------------------------------ the kit's own path (no server auto-sync)
    def test_kit_step_changes_push_the_board_without_the_servers_auto_sync(self):
        url, _ = self.serve(sync="0", push=False)
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN, KIT_MIRROR_SYNC="inline")
        r = self.kit("step", "new", "--train", "cli", "--part", "CL96", "--title", "kit path", "--task", "one thing",
                     "--keep-train", "test", **env)
        pid = json.loads(r.stdout)["post"]
        self.assertEqual(self.on_origin(pid, timeout=5)["status"], "planned")
        self.assertEqual(self.kit("step", "start", pid, **env).returncode, 0)
        self.assertEqual(self.on_origin(pid, timeout=5)["status"], "in progress")
        self.assertIn("pushed", self.kit("mirror-sync", "--final", **env).stdout)

    # ------------------------------------------------------------------ a fresh clone reads the same board
    def test_I2_a_fresh_clone_without_a_local_board_resumes_the_same(self):
        url, _ = self.serve(sync="0.2")
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN)
        for part in ("CL91", "CL92"):
            r = self.kit("step", "new", "--train", "cli", "--part", part, "--title", "step " + part, "--task", "a thing",
                         "--keep-train", "test", **env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            pid = json.loads(r.stdout)["post"]
        self.kit("step", "start", pid, **env)
        for _ in range(100):
            got = self.on_origin(pid, timeout=0.2)
            if got and got.get("status") == "in progress":
                break
        now = time.time()
        self.kit("fresh", **dict(env, KIT_MIRROR_FETCH="1"))   # P3.2c: SessionStart's fetches, which resume no longer makes
        here = self.resume_at(now, **dict(env, KIT_MIRROR_FETCH="1"))
        fresh = os.path.join(self.t, "fresh")
        subprocess.run(["git", "clone", "-q", self.o, fresh], check=True, env=self.env)
        self.assertFalse(os.path.exists(os.path.join(fresh, ".kit", "board_data")))
        # P3.2c: resume reads the copy that is here; SessionStart's `fresh` (or `kit.py start`) fetches it
        self.kit("fresh", d=fresh, KIT_MIRROR_FETCH="1", KIT_BOARD_URL="http://127.0.0.1:9")
        there = self.resume_at(now, d=fresh, KIT_MIRROR_FETCH="1", KIT_BOARD_URL="http://127.0.0.1:9")

        def body(out):
            return "\n".join(l for l in out.splitlines()                # the machine's free memory moves between runs
                             if not l.startswith("(board read from") and "MB free" not in l).strip()
        self.assertIn("CL91", body(here.stdout))
        self.assertEqual(body(here.stdout), body(there.stdout))
        self.assertIn("origin/board-mirror", there.stdout)  # the fresh clone read the git copy (no server: port 9)

    # ------------------------------------------------------------------ G1: his goal, on the real board
    def real_board(self):
        """This machine's real board (.kit/board_data/board.db, the live board's copy), snapshotted into the test clone."""
        real = ROOT / ".kit" / "board_data" / "board.db"
        if not real.is_file():                              # a throwaway worktree (done's check): the repo it belongs to
            common = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                    capture_output=True, text=True).stdout.strip()
            if common:
                real = Path(common).parent / ".kit" / "board_data" / "board.db"
        if not real.is_file():
            self.skipTest("no real board on this machine (.kit/board_data/board.db)")
        import sqlite3
        dst = Path(self.src, ".kit", "board_data", "board.db")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst.unlink()
        src = sqlite3.connect("file:%s?mode=ro" % real, uri=True)
        out = sqlite3.connect(str(dst))
        src.backup(out)                                     # a consistent snapshot, WAL included
        ids = sorted(r[0] for r in src.execute("SELECT doc_id FROM docs WHERE collection='posts'"))
        self.real_comments = sorted(r[0] for r in src.execute("SELECT doc_id FROM docs WHERE collection='comments'"))
        src.close()
        out.close()
        return ids

    def test_I5_goal_the_real_board_through_git_gives_a_fresh_clone_the_same_trains(self):
        ids = self.real_board()
        self.assertGreater(len(ids), 20, "the real board has its posts")
        url, log = self.serve(sync="0.2")
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN)
        r = self.kit("mirror-sync", "--final", KIT_MIRROR_SYNC="inline", **env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = self.on_origin("cl16-the-board-travels-in-git-always-current", timeout=30)
        log.seek(0)
        self.assertIsNotNone(got, "the real board never reached origin/board-mirror: %s" % log.read()[-600:])
        on = set(self.g("ls-tree", "--name-only", "board-mirror", "board/posts/", d=self.o).stdout.split())
        missing = [i for i in ids if "board/posts/%s.json" % i not in on]
        self.assertEqual(missing, [], "real posts not in git")
        now = time.time()
        self.kit("fresh", **dict(env, KIT_MIRROR_FETCH="1"))   # P3.2c: SessionStart's fetches, which resume no longer makes
        here = self.resume_at(now, **dict(env, KIT_MIRROR_FETCH="1"))
        fresh = os.path.join(self.t, "fresh")
        subprocess.run(["git", "clone", "-q", self.o, fresh], check=True, env=self.env)
        self.assertFalse(os.path.exists(os.path.join(fresh, ".kit", "board_data")))
        # P3.2c: resume reads the copy that is here; SessionStart's `fresh` (or `kit.py start`) fetches it
        self.kit("fresh", d=fresh, KIT_MIRROR_FETCH="1", KIT_BOARD_URL="http://127.0.0.1:9")
        there = self.resume_at(now, d=fresh, KIT_MIRROR_FETCH="1", KIT_BOARD_URL="http://127.0.0.1:9")

        def body(out):
            return "\n".join(l for l in out.splitlines()
                             if not l.startswith("(board read from") and "MB free" not in l).strip()
        self.assertIn("origin/board-mirror", there.stdout)
        # CU1: the real board's own posts, whichever resume shows today (CL16 is complete and folds away as it grows)
        self.assertTrue(any(i in body(there.stdout) for i in ids), "the fresh clone's resume shows none of the real posts")
        self.assertEqual(body(here.stdout), body(there.stdout))

    def test_stress_I5_the_real_board_after_another_machine_synced_still_carries_a_change_and_every_comment(self):
        """Adversarial: the real board's copy is in git, then another machine pushes its own sync cursor far above this
        board's; a change made after that to a real post still reaches origin, and none of the real comments is lost."""
        self.real_board()
        url, log = self.serve(sync="0.2")
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN)
        pid = "cl16-the-board-travels-in-git-always-current"
        self.assertEqual(self.kit("mirror-sync", "--final", KIT_MIRROR_SYNC="inline", **env).returncode, 0)
        self.assertIsNotNone(self.on_origin(pid, timeout=30))
        m = os.path.join(self.t, "src-mirror")
        self.g("pull", "-q", "origin", "board-mirror", d=m)
        self.foreign_cursor(m)
        r = self.run_("board_cli.py", "--url", url, "--token", TOKEN, "update", "posts", pid, "--data",
                      json.dumps({"verdict": "STRESS-I5 changed after another machine synced"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.kit("mirror-sync", "--final", KIT_MIRROR_SYNC="inline", **env).returncode, 0)
        got = None
        for _ in range(100):
            got = self.on_origin(pid, timeout=0.2)
            if got and "STRESS-I5" in str(got.get("verdict")):
                break
        log.seek(0)
        self.assertIn("STRESS-I5", str((got or {}).get("verdict")), "the change never reached origin: %s" % log.read()[-600:])
        on = set(self.g("ls-tree", "--name-only", "board-mirror", "board/comments/", d=self.o).stdout.split())
        lost = [c for c in self.real_comments if "board/comments/%s.json" % c not in on]
        self.assertEqual(lost, [], "real comments not in git")

    # ------------------------------------------------------------------ one clock for both reads (the I5 flake, 12-04)
    def stalled_real_board(self, push=True):
        """The real board in git, with CL16's real post put in progress: resume then prints its age ("quiet N min")."""
        self.real_board()
        url, log = self.serve(sync="0.2", push=push)
        env = dict(KIT_BOARD_URL=url, KIT_BOARD_TOKEN=TOKEN)
        pid = "cl16-the-board-travels-in-git-always-current"
        r = self.run_("board_cli.py", "--url", url, "--token", TOKEN, "update", "posts", pid, "--data",
                      json.dumps({"status": "in progress", "session_id": "session_cl16_gone",
                                  "landed": ""}))           # RA1: a landed step still open is flagged, never "quiet"
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.kit("mirror-sync", "--final", KIT_MIRROR_SYNC="inline", **env).returncode, 0)
        got = None
        for _ in range(100):
            got = self.on_origin(pid, timeout=0.2)
            if got and got.get("status") == "in progress":
                break
        self.assertEqual((got or {}).get("status"), "in progress", "the change never reached origin")
        last = time.mktime(time.strptime(got["updated_at"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
        fresh = os.path.join(self.t, "elsewhere", "fresh")  # its own ../src-mirror: only what origin holds
        subprocess.run(["git", "clone", "-q", self.o, fresh], check=True, env=self.env)
        return env, url, pid, last, fresh

    def both(self, env, fresh, t_here, t_there, pause=0.0):
        here = self.resume_at(t_here, **dict(env, KIT_MIRROR_FETCH="1"))
        time.sleep(pause)
        there = self.resume_at(t_there, d=fresh, KIT_MIRROR_FETCH="1", KIT_BOARD_URL="http://127.0.0.1:9")

        def body(out):
            return "\n".join(l for l in out.splitlines()
                             if not l.startswith("(board read from") and "MB free" not in l).strip()
        self.assertIn("origin/board-mirror", there.stdout, there.stderr[-600:])
        return body(here.stdout), body(there.stdout)

    def minutes(self, text, pid="cl16-the-board-travels-in-git-always-current"):
        """The numbers on the test's own post's line of a resume (its age among them), never the words around them."""
        lines = text.splitlines()
        at = [i for i, l in enumerate(lines) if pid in l]
        self.assertTrue(at, "its own post is not in the resume")
        return {int(n) for n in re.findall(r"\d+", " ".join(lines[at[0]:at[0] + 2]).replace(pid, ""))}

    def test_I1_two_reads_on_either_side_of_a_minute_give_the_same_trains(self):
        env, url, pid, last, fresh = self.stalled_real_board()
        t = last + 135 * 60 - 0.5                           # half a second before "quiet 134 min" becomes 135
        here, there = self.both(env, fresh, t, t)
        self.assertIn(134, self.minutes(here), "the read is not at the instant asked")
        self.assertEqual(here, there)

    def test_stress_I1_a_real_second_passes_on_the_boundary_and_the_reads_still_agree(self):
        """Adversarial: the two reads are 1.5 s of wall clock apart, straddling the minute of a stalled step's age; both
        still print the same age, because each reads the instant given, not the wall clock."""
        env, url, pid, last, fresh = self.stalled_real_board()
        t = last + 135 * 60 - 0.5
        here, there = self.both(env, fresh, t, t, pause=1.5)
        self.assertIn(134, self.minutes(here))
        self.assertIn(134, self.minutes(there))
        self.assertEqual(here, there)

    def test_I2_a_real_difference_between_the_copies_still_fails_the_comparison(self):
        env, url, pid, last, fresh = self.stalled_real_board(push=False)
        r = self.run_("board_cli.py", "--url", url, "--token", TOKEN, "update", "posts", pid, "--data",
                      json.dumps({"title": "I2-ONLY-ON-THIS-BOARD"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        t = time.time()                                     # the server no longer pushes: origin lacks the change
        here, there = self.both(env, fresh, t, t)
        self.assertIn("I2-ONLY-ON-THIS-BOARD", here)
        self.assertNotIn("I2-ONLY-ON-THIS-BOARD", there)
        self.assertNotEqual(here, there, "the same clock must not hide a real difference")

    def test_stress_I2_on_the_minute_boundary_one_clock_still_shows_a_real_difference(self):
        """Adversarial: the reads sit on a stalled step's minute boundary, 1.5 s apart, with one clock; a title only on
        this board still separates the two texts, and only that line does."""
        env, url, pid, last, fresh = self.stalled_real_board(push=False)
        r = self.run_("board_cli.py", "--url", url, "--token", TOKEN, "update", "posts", pid, "--data",
                      json.dumps({"title": "I2-ONLY-ON-THIS-BOARD"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        t = last + 135 * 60 - 0.5
        here, there = self.both(env, fresh, t, t, pause=1.5)
        self.assertIn(134, self.minutes(here))
        self.assertIn(134, self.minutes(there))
        diff = [(a, b) for a, b in zip(here.splitlines(), there.splitlines()) if a != b]
        self.assertTrue(diff, "the same clock must not hide a real difference")
        self.assertTrue(all("I2-ONLY-ON-THIS-BOARD" in a for a, b in diff), diff[:3])

    def test_stress_I5_goal_the_real_board_on_a_minute_boundary_gives_the_fresh_clone_the_same_trains(self):
        """His goal on the real board, at its worst instant: a stalled real step's age turns over between the reads."""
        env, url, pid, last, fresh = self.stalled_real_board()
        t = last + 120 * 60 - 0.5                           # the unified 120-minute line where "quiet" first appears
        here, there = self.both(env, fresh, t, t, pause=1.5)
        self.assertIn("CL16", there)
        self.assertNotIn(120, self.minutes(here))
        self.assertEqual(here, there)
        later = self.resume_at(t + 1, **dict(env, KIT_MIRROR_FETCH="1")).stdout
        self.assertIn(120, self.minutes(later), "the instant given is the one read")

    def test_stress_I3_an_hour_later_on_both_sides_the_ages_move_together(self):
        """Adversarial: an hour on, every age has crossed (minutes, hours, the 120-minute stall line); still one text."""
        env, url, pid, last, fresh = self.stalled_real_board()
        t = last + 3 * 3600 + 59.5
        here, there = self.both(env, fresh, t, t)
        self.assertIn(180, self.minutes(here))
        self.assertEqual(here, there)

    # ------------------------------------------------------------------ a write with no server, imported later
    def test_I1_a_write_from_the_git_side_shows_on_the_local_board_after_import(self):
        fresh = os.path.join(self.t, "fresh")
        subprocess.run(["git", "clone", "-q", self.o, fresh], check=True, env=self.env)
        env = dict(KIT_MIRROR_SYNC="inline", KIT_BOARD_URL="http://127.0.0.1:9")   # no board server on this machine
        r = self.run_("board_cli.py", "set", "posts", "p-from-web", "--data",
                      '{"title":"written where no server runs","column":"info"}', d=fresh, **env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("git copy", r.stderr)
        self.assertEqual(self.on_origin("p-from-web", timeout=5)["title"], "written where no server runs")
        got = json.loads(self.run_("board_cli.py", "get", "posts", "p-from-web", d=fresh, **env).stdout)
        self.assertTrue(got["exists"])
        url, log = self.serve(sync="0.2", KIT_IMPORT_AT_START="1")   # the computer's board server starts
        found = None
        for _ in range(100):
            out = self.run_("board_cli.py", "--url", url, "--token", TOKEN, "get", "posts", "p-from-web").stdout
            if out and json.loads(out).get("exists"):
                found = json.loads(out)["data"]
                break
            time.sleep(0.2)
        log.seek(0)
        self.assertIsNotNone(found, "the git-side post never reached the local board (log: %s)" % log.read()[-600:])
        self.assertEqual(found["title"], "written where no server runs")

    # ------------------------------------------------------------------ CR-cl16: a named database reads only itself
    def test_stress_I2_resume_with_db_never_shows_an_owner_comment_from_origin(self):
        m = os.path.join(self.t, "src-mirror")
        Path(m, "board", "posts").mkdir(parents=True, exist_ok=True)
        Path(m, "board", "comments").mkdir(parents=True, exist_ok=True)
        Path(m, "board", "posts", "p-real.json").write_text(json.dumps(
            {"title": "the real board", "column": "info", "created_at": "2026-11-27T01:00:00Z"}))
        Path(m, "board", "comments", "c-owner.json").write_text(json.dumps(
            {"post_id": "p-real", "from": "owner", "text": "LEAK-MARKER-CL16 is this on?", "created_at": "2026-11-27T02:00:00Z"}))
        self.g("add", "-A", "board", d=m)
        self.g("commit", "-qm", "the owner's comment", d=m)
        self.assertEqual(self.g("push", "-q", "origin", "HEAD:board-mirror", d=m).returncode, 0)
        import sqlite3
        db = os.path.join(self.t, "named.db")
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, version INTEGER, data TEXT, updated_at TEXT)")
        c.execute("INSERT INTO docs VALUES ('posts', 'p-named', 1, ?, '2026-11-27T00:00:00Z')",
                  (json.dumps({"title": "named db only", "column": "info", "created_at": "2026-11-27T00:00:00Z"}),))
        c.commit()
        c.close()
        named = self.kit("resume", "--db", db, KIT_MIRROR_FETCH="1")
        self.assertNotIn("LEAK-MARKER-CL16", named.stdout + named.stderr)
        fresh = os.path.join(self.t, "fresh")                  # the control: the project's own read does show it
        subprocess.run(["git", "clone", "-q", self.o, fresh], check=True, env=self.env)
        own = self.kit("resume", d=fresh, KIT_MIRROR_FETCH="1", KIT_BOARD_URL="http://127.0.0.1:9")
        self.assertIn("LEAK-MARKER-CL16", own.stdout)

    # ------------------------------------------------------------------ both sides wrote: per post, newer wins
    def test_stress_I1_both_sides_wrote_the_newer_copy_of_each_post_wins_nothing_lost(self):
        m = os.path.join(self.t, "src-mirror")
        other = os.path.join(self.t, "other")
        subprocess.run(["git", "clone", "-q", "-b", "board-mirror", self.o, other], check=True, env=self.env)

        def put(d, pid, doc, msg):
            Path(d, "board", "posts").mkdir(parents=True, exist_ok=True)
            Path(d, "board", "posts", pid + ".json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
            self.g("add", "-A", "board", d=d)
            self.g("commit", "-qm", msg, d=d)
        put(m, "shared", {"title": "base", "updated_at": "2026-11-27T01:00:00Z"}, "base")
        self.assertEqual(self.g("push", "-q", "origin", "HEAD:board-mirror", d=m).returncode, 0)
        self.g("pull", "-q", "origin", "board-mirror", d=other)
        put(other, "shared", {"title": "theirs, newer", "updated_at": "2026-11-27T03:00:00Z"}, "theirs")
        put(other, "only-theirs", {"title": "t", "updated_at": "2026-11-27T03:00:00Z"}, "theirs 2")
        self.assertEqual(self.g("push", "-q", "origin", "HEAD:board-mirror", d=other).returncode, 0)
        put(m, "shared", {"title": "ours, older", "updated_at": "2026-11-27T02:00:00Z"}, "ours")
        put(m, "only-ours", {"title": "o", "updated_at": "2026-11-27T02:00:00Z"}, "ours 2")
        r = self.kit("mirror-sync", "--final", KIT_MIRROR_SYNC="inline")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on_origin("shared", timeout=2)["title"], "theirs, newer")
        self.assertIsNotNone(self.on_origin("only-ours", timeout=2))
        self.assertIsNotNone(self.on_origin("only-theirs", timeout=2))
        log = self.g("log", "--format=%s", "board-mirror", d=self.o).stdout
        self.assertIn("ours 2", log)                       # never forced: both histories are there
        self.assertIn("theirs 2", log)


if __name__ == "__main__":
    unittest.main()
