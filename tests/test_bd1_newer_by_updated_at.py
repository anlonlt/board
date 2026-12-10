"""BD1: reconcile, a save (sync-db, mirror-sync) and every board merge keep the newer copy of a post by its own
updated_at, and a save writes to git only what this board changed.

The 2026-12-04 loss: QU1's launch (in progress, its session) went back to its planned copy. Boards that had seeded
from board-mirror before the launch reached git saved their whole board: the stale planned QU1 (no updated_at at all)
got a fresh commit time; this board's server, its push refused, ran `kit.py reconcile`, which took git's copy because
the commit that last touched the file was newer than this board's write. These tests replay it on real board servers,
real git repositories and a bare origin; they fail on that code.

Run via: python3 -m unittest tests.test_bd1_newer_by_updated_at -v
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, Replica, TOKEN, api_req, git, kit  # noqa: E402

sys.path.insert(0, str(ROOT / "kit" / "board"))
import board_server  # noqa: E402

QU1 = "qu1-the-queue-orders-and-runs-steps-by-map-m"
PUSH_ENV = {"KIT_NO_BOARD_PUSH": "", "KIT_ROLE": "", "KIT_ATTACHED_CLONE": "", "CLAUDE_PROJECT_DIR": str(ROOT)}


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I7_goal_the_real_qu1_keeps_its_launch_through_a_stale_save_and_a_reconcile": ("git_ref:board-mirror",),
    "test_stress_I7_the_real_stale_copy_committed_last_does_not_win_a_reconcile": ("git_ref:board-mirror",),
}


def on_origin(remote, path):
    r = subprocess.run(["git", "-C", str(remote), "show", "board-mirror:board/%s.json" % path], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


class Boards(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(mock.patch.dict(os.environ, PUSH_ENV))
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.remote = self.root / "remote.git"
        git(self.root, "init", "-q", "--bare", "-b", "board-mirror", str(self.remote))
        seed = self.root / "seed"
        git(self.root, "clone", "-q", str(self.remote), str(seed))
        git(seed, "-c", "user.name=seed", "-c", "user.email=seed@example.invalid", "commit", "-q", "--allow-empty", "-m", "Empty")
        git(seed, "push", "-q", "origin", "HEAD:board-mirror")

    def board(self, name):
        return Replica(self.root / name, self.remote, self.stack)

    def save(self, r, tries=6):
        """The board's save, as web_takeover save and the server's auto-sync do it (kit.py mirror-sync)."""
        for _ in range(tries):
            res = kit._board_git.mirror_sync_now(str(r.mirror), db_path=str(r.db), branch="board-mirror", no_cards=False)
            if res.get("ok") and res.get("pushed"):
                return res
            time.sleep(0.2)
        self.fail("the save never reached origin: %s" % res)

    def reconcile(self, r):
        return kit._board_git.reconcile(str(r.mirror), url=r.url, token=TOKEN, branch="board-mirror", db_path=str(r.db))

    def update(self, r, path, data):
        return api_req(r.url, "doc/" + path, {"data": data}, TOKEN, "PATCH")

    def planned_qu1(self, a, doc=None):
        a.write("posts/" + QU1, doc or {"title": "The queue", "column": "info", "train": "t", "part": "QU1", "status": "planned"})
        a.publish()

    # ------------------------------------------------------------------ I1: today's case
    def replay(self, launched=None, stale=None):
        """A launches QU1; B seeds before the launch reaches git and saves its whole board; A's push is refused and
        A reconciles. Returns (a, b)."""
        a = self.board("A")
        self.planned_qu1(a, stale)
        self.update(a, "posts/" + QU1, launched or {"status": "in progress", "session_id": "s-qu1"})
        time.sleep(1.1)
        b = self.board("B")                      # seeded from git, QU1 still planned there: after A's launch
        self.save(a)                             # the launch reaches git
        git(b.mirror, "pull", "-q", "--ff-only", "origin", "board-mirror")   # B's git copy holds the launch, its board not
        b.write("posts/B1", {"title": "B's own step", "column": "info", "updated_at": kit._config_sync.zstamp(kit.datetime.now(kit.timezone.utc))})
        self.save(b)                             # B saves its whole board
        self.reconcile(b)                        # and B's web takeover reconciles (sync-db full + commit + push)
        self.update(a, "posts/A2", {"title": "A goes on"})
        self.save(a)                             # A's push: refused if B pushed meanwhile, merged post by post
        self.reconcile(a)                        # A's server, its push refused, reconciles
        return a, b

    def test_I1_a_launched_step_stays_in_progress_after_a_board_seeded_before_it_saves(self):
        a, _ = self.replay()
        here = a.get("posts/" + QU1)["data"]
        self.assertEqual((here.get("status"), here.get("session_id")), ("in progress", "s-qu1"), here)
        git_copy = on_origin(self.remote, "posts/" + QU1)
        self.assertEqual((git_copy.get("status"), git_copy.get("session_id")), ("in progress", "s-qu1"), git_copy)

    def test_stress_I1_no_stale_copy_of_the_launched_step_is_ever_committed(self):
        a, b = self.replay()
        # every commit in origin's history that touched QU1 after the launch carries the launch (none put planned back)
        log = git(self.root, "-C", str(self.remote), "log", "--format=%H", "board-mirror", "--", "board/posts/%s.json" % QU1).split()
        seen = [json.loads(git(self.root, "-C", str(self.remote), "show", "%s:board/posts/%s.json" % (h, QU1))) for h in log]
        launched_at = [i for i, d in enumerate(seen) if d.get("status") == "in progress"]
        self.assertTrue(launched_at, seen)
        self.assertTrue(all(d.get("status") == "in progress" for d in seen[:max(launched_at) + 1]),
                        [d.get("status") for d in seen])
        # B's board took the launch at its reconcile (git's copy is the newer one), and its next save has nothing stale
        self.reconcile(b)
        self.assertEqual(b.get("posts/" + QU1)["data"].get("status"), "in progress")

    # ------------------------------------------------------------------ I2: a real edit still gets through
    def test_I2_what_the_other_board_really_changed_reaches_git_and_this_board(self):
        a, b = self.replay()
        self.assertEqual(on_origin(self.remote, "posts/B1")["title"], "B's own step")
        self.assertEqual(a.get("posts/B1")["data"]["title"], "B's own step")
        time.sleep(1.1)
        self.update(b, "posts/" + QU1, {"status": "complete"})      # B now really changes QU1 (newer updated_at)
        self.save(b)
        self.reconcile(a)
        self.assertEqual(a.get("posts/" + QU1)["data"]["status"], "complete")
        self.assertEqual(on_origin(self.remote, "posts/" + QU1)["status"], "complete")

    def test_stress_I2_an_untouched_copy_is_not_sent_but_a_touched_one_is(self):
        a = self.board("A")
        a.write("posts/P", {"title": "base", "updated_at": "2026-12-04T10:00:00Z"})
        a.write("posts/Q", {"title": "base", "updated_at": "2026-12-04T10:00:00Z"})
        a.publish()
        self.update(a, "posts/P", {"title": "A's edit"})              # stamped, not in git yet
        time.sleep(1.1)
        b = self.board("B")                                           # seeds P's old copy, after A's edit
        self.save(a)
        git(b.mirror, "pull", "-q", "--ff-only", "origin", "board-mirror")
        self.update(b, "posts/Q", {"title": "B's edit"})              # touched here: stamped now
        self.save(b)
        self.assertEqual(on_origin(self.remote, "posts/Q")["title"], "B's edit")
        self.assertEqual(on_origin(self.remote, "posts/P")["title"], "A's edit")
        changed = git(self.root, "-C", str(self.remote), "show", "--name-only", "--format=", "board-mirror").split()
        self.assertNotIn("board/posts/P.json", changed)

    # ------------------------------------------------------------------ I3: a missing updated_at never wins
    def test_I3_a_copy_without_updated_at_never_replaces_one_with_it(self):
        o = json.dumps({"title": "launched", "updated_at": "2026-12-04T11:07:03Z"})
        t = json.dumps({"title": "planned"})
        self.assertEqual(json.loads(kit._board_git._merge_json_side("board/posts/x.json", o, t))["title"], "launched")
        self.assertEqual(json.loads(kit._board_git._merge_json_side("board/posts/x.json", t, o))["title"], "launched")
        self.assertEqual(kit._config_sync.newer_doc({"title": "x"}, {"updated_at": "2000-01-01T00:00:00Z"}), -1)
        # the replay with the stale copy exactly as the 11:07 commits held it: no updated_at at all
        a, _ = self.replay(stale={"title": "The queue", "column": "info", "part": "QU1", "status": "planned"})
        self.assertEqual(a.get("posts/" + QU1)["data"]["status"], "in progress")

    def test_stress_I3_a_stale_unstamped_copy_pushed_straight_to_git_is_not_taken(self):
        a = self.board("A")
        self.planned_qu1(a)
        self.update(a, "posts/" + QU1, {"status": "in progress", "session_id": "s-qu1"})
        self.save(a)
        other = self.root / "other"
        git(self.root, "clone", "-q", "-b", "board-mirror", str(self.remote), str(other))
        stale = {"title": "The queue", "column": "info", "train": "t", "part": "QU1", "status": "planned"}
        Path(other, "board", "posts", QU1 + ".json").write_text(json.dumps(stale, indent=1, sort_keys=True) + "\n")
        time.sleep(1.1)                                              # its commit is the newest one in git
        git(other, "-c", "user.name=o", "-c", "user.email=o@x", "commit", "-qam", "a stale board's save")
        git(other, "push", "-q", "origin", "HEAD:board-mirror")
        r = self.reconcile(a)
        self.assertEqual(a.get("posts/" + QU1)["data"]["status"], "in progress", r)
        self.assertEqual(on_origin(self.remote, "posts/" + QU1)["status"], "in progress")

    # ------------------------------------------------------------------ I4: 7 boards save at once
    def seven(self):
        a = self.board("B0")
        a.write("posts/S", {"title": "a step", "part": "S1", "status": "planned"})
        for i in range(1, 7):
            a.write("posts/P%d" % i, {"title": "base %d" % i, "updated_at": "2026-12-04T10:00:00Z"})
        a.publish()
        self.update(a, "posts/S", {"status": "in progress", "session_id": "s-launch"})
        time.sleep(1.1)
        boards = [a] + [self.board("B%d" % i) for i in range(1, 7)]   # seeded after the launch, before it is in git
        self.save(a)
        for r in boards[1:]:
            git(r.mirror, "pull", "-q", "--ff-only", "origin", "board-mirror")
        for i, r in enumerate(boards[1:], 1):
            self.update(r, "posts/P%d" % i, {"title": "board %d's change" % i})
        errors = []

        def go(r):
            try:
                self.save(r, tries=12)
            except BaseException as e:  # noqa: BLE001 - said by the test
                errors.append("%s: %s" % (r.root.name, e))
        ts = [threading.Thread(target=go, args=(r,)) for r in boards]
        for t in ts:
            t.start()
        for t in ts:
            t.join(300)
        self.assertEqual(errors, [])
        for r in boards:                                             # each reconciles (refused pushes, the server)
            self.reconcile(r)
        return boards

    def test_I4_seven_boards_saving_at_once_keep_every_change_and_the_launch(self):
        boards = self.seven()
        for i in range(1, 7):
            self.assertEqual(on_origin(self.remote, "posts/P%d" % i)["title"], "board %d's change" % i)
        s = on_origin(self.remote, "posts/S")
        self.assertEqual((s["status"], s.get("session_id")), ("in progress", "s-launch"))
        for r in boards:
            d = r.get("posts/S")["data"]
            self.assertEqual((d["status"], d.get("session_id")), ("in progress", "s-launch"), r.root.name)

    def test_stress_I4_after_seven_saves_every_board_holds_every_change(self):
        boards = self.seven()
        log = git(self.root, "-C", str(self.remote), "log", "--format=%H", "board-mirror", "--", "board/posts/S.json").split()
        seen = [json.loads(git(self.root, "-C", str(self.remote), "show", "%s:board/posts/S.json" % h)) for h in log]
        last = max(i for i, d in enumerate(seen) if d.get("status") == "in progress")
        self.assertEqual([d["status"] for d in seen[:last + 1]], ["in progress"] * (last + 1))   # never put back
        for r in boards:
            self.reconcile(r)
            for i in range(1, 7):
                self.assertEqual(r.get("posts/P%d" % i)["data"]["title"], "board %d's change" % i, r.root.name)

    # ------------------------------------------------------------------ I5: the seed from diverged branches
    def diverged(self, local_doc, origin_doc):
        """A checkout whose local board-mirror and origin/board-mirror diverged; the local commit is the newer one."""
        co = self.root / "co"
        git(self.root, "clone", "-q", "-b", "board-mirror", str(self.remote), str(co))
        for k, v in (("user.name", "t"), ("user.email", "t@x")):
            git(co, "config", k, v)
        up = self.root / "up"
        git(self.root, "clone", "-q", "-b", "board-mirror", str(self.remote), str(up))
        Path(up, "board", "posts").mkdir(parents=True)
        Path(up, "board", "posts", "D.json").write_text(json.dumps(origin_doc))
        git(up, "add", "-A")
        env = dict(os.environ, GIT_COMMITTER_DATE="2026-12-04T09:00:00Z", GIT_AUTHOR_DATE="2026-12-04T09:00:00Z")
        subprocess.run(["git", "-C", str(up), "-c", "user.name=u", "-c", "user.email=u@x", "commit", "-qm", "origin's"],
                       check=True, env=env)
        git(up, "push", "-q", "origin", "HEAD:board-mirror")
        Path(co, "board", "posts").mkdir(parents=True)
        Path(co, "board", "posts", "D.json").write_text(json.dumps(local_doc))
        git(co, "add", "-A")
        env = dict(os.environ, GIT_COMMITTER_DATE="2026-12-04T12:00:00Z", GIT_AUTHOR_DATE="2026-12-04T12:00:00Z")
        subprocess.run(["git", "-C", str(co), "commit", "-qm", "local, committed later"], check=True, env=env)
        store = board_server.BoardStore(str(co / ".kit" / "board_data"))
        info = board_server.seed_from_mirror(str(co), store, branch="board-mirror")
        self.assertIn("+", info["ref"] or "", info)                  # it did combine both branches
        return store

    def test_I5_a_seed_from_diverged_branches_takes_the_newer_updated_at_not_the_newer_commit(self):
        store = self.diverged({"title": "stale", "updated_at": "2026-12-04T08:00:00Z"},
                              {"title": "newer", "updated_at": "2026-12-04T11:00:00Z"})
        self.assertEqual(store.get_doc("posts", "D")["data"]["title"], "newer")
        rows = store.conn.execute("SELECT actor FROM changes WHERE collection='posts' AND doc_id='D'").fetchall()
        self.assertTrue(rows and all(kit._config_sync.change_is_sync(a) for (a,) in rows), rows)   # a seed is not a change here
        self.assertEqual(kit._config_sync.changed_here(store.conn, 0), set())

    def test_stress_I5_an_unstamped_copy_committed_later_loses_the_seed(self):
        store = self.diverged({"title": "planned, no stamp"}, {"title": "launched", "updated_at": "2026-12-04T11:00:00Z"})
        self.assertEqual(store.get_doc("posts", "D")["data"]["title"], "launched")

    # ------------------------------------------------------------------ I7: the real board's QU1
    def real_qu1(self):
        cfg = json.loads((ROOT / ".kit" / "config.json").read_text())
        wt = (ROOT / ((cfg.get("mirror") or {}).get("path") or "../board-board-mirror")).resolve()
        for live_file in (ROOT / ".kit" / "run" / "artifact" / "base" / "posts" / (QU1 + ".json"),   # the live board, as read here
                          wt / "board" / "posts" / (QU1 + ".json")):                               # its git copy's worktree
            if live_file.is_file():
                with open(live_file, encoding="utf-8") as fh:
                    live = json.load(fh)
                if live.get("status") == "in progress":
                    return live, self.stale_of(live)
        ref = "refs/remotes/origin/board-mirror"
        if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "-q", ref], capture_output=True).returncode:
            subprocess.run(["git", "-C", str(ROOT), "fetch", "-q", "origin", "+board-mirror:" + ref], capture_output=True)
        r = subprocess.run(["git", "-C", str(ROOT), "show", "%s:board/posts/%s.json" % (ref, QU1)], capture_output=True, text=True)
        if r.returncode:
            self.skipTest("this repo's board-mirror is not here")
        live = json.loads(r.stdout)
        if live.get("status") != "in progress":
            # the incident's qu1 (in progress, launched) from the git copy's history: the live post has moved on since
            # (complete), and the replay is of that day, not of whatever the board holds now
            log = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%H", ref, "--", "board/posts/%s.json" % QU1],
                                 capture_output=True, text=True).stdout.split()
            for sha in log:
                old = subprocess.run(["git", "-C", str(ROOT), "show", "%s:board/posts/%s.json" % (sha, QU1)],
                                     capture_output=True, text=True)
                if old.returncode == 0 and json.loads(old.stdout).get("status") == "in progress":
                    live = json.loads(old.stdout)
                    break
        return live, self.stale_of(live)

    def stale_of(self, live):
        """The stale copy the 11:07 saves committed (1abc994b), else the same made from the live one."""
        st = subprocess.run(["git", "-C", str(ROOT), "show", "1abc994b:board/posts/%s.json" % QU1], capture_output=True, text=True)
        stale = json.loads(st.stdout) if st.returncode == 0 else dict(
            {k: v for k, v in live.items() if k not in ("updated_at", "session_id", "launched_at")}, status="planned")
        return stale

    def test_I7_goal_the_real_qu1_keeps_its_launch_through_a_stale_save_and_a_reconcile(self):
        live, stale = self.real_qu1()
        self.assertEqual(live.get("status"), "in progress")
        self.assertNotEqual(stale.get("status"), live.get("status"))
        a, _ = self.replay(launched=live, stale=stale)
        here = a.get("posts/" + QU1)["data"]
        self.assertEqual((here["status"], here.get("session_id"), here.get("updated_at")),
                         (live["status"], live.get("session_id"), live.get("updated_at")))
        self.assertEqual(on_origin(self.remote, "posts/" + QU1).get("session_id"), live.get("session_id"))

    def test_stress_I7_the_real_stale_copy_committed_last_does_not_win_a_reconcile(self):
        live, stale = self.real_qu1()
        a = self.board("A")
        a.write("posts/" + QU1, live)
        a.publish()
        other = self.root / "other"
        git(self.root, "clone", "-q", "-b", "board-mirror", str(self.remote), str(other))
        Path(other, "board", "posts", QU1 + ".json").write_text(json.dumps(stale, indent=1, sort_keys=True) + "\n")
        time.sleep(1.1)
        git(other, "-c", "user.name=o", "-c", "user.email=o@x", "commit", "-qam", "1abc994b replayed")
        git(other, "push", "-q", "origin", "HEAD:board-mirror")
        self.reconcile(a)
        self.assertEqual(a.get("posts/" + QU1)["data"].get("session_id"), live.get("session_id"))
        self.assertEqual(on_origin(self.remote, "posts/" + QU1).get("status"), live.get("status"))


if __name__ == "__main__":
    unittest.main()
