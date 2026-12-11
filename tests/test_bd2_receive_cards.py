"""BD2: kit.receive into a board server freshly seeded from a mirror never stops on the cards the server derives
itself (_dashboard, _trains), and redo_kind keeps apostrophes without a DeprecationWarning.

Run via: python3 -m unittest tests.test_bd2_receive_cards -v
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
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "kit" / "board"))
import kit  # noqa: E402
import board_server  # noqa: E402

TOKEN = "test-only"
ROWS = [{"key": "A", "name": "Board data", "train": "P-board-data", "state": "running",
         "steps": ["The board travels in git", "Receive seeds a fresh server"]}]


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I8_receive_into_a_fresh_server_seeded_from_this_repo_s_real_mirror": ("git_ref:board-mirror",),
    "test_stress_I8_real_mirror_then_a_newer_card_and_posts_arrive_on_the_rebuilt_server": ("git_ref:board-mirror",),
}


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def card(at, rows=ROWS, title="Where we are"):
    return {"title": title, "column": "info", "rows": rows, "created_at": at, "updated_at": at}


def post(i, at="2026-12-04T10:00:00Z", **kw):
    d = {"title": "Step " + i, "column": "info", "train": "board-data", "part": i.upper(), "status": "in progress",
         "created_at": at, "updated_at": at}
    d.update(kw)
    return d


def real_mirror():
    """This repo's real board, as its board-mirror worktree holds it: (worktree, {post id: doc}) read here, in the test."""
    cfg = json.loads((ROOT / ".kit" / "config.json").read_text(encoding="utf-8"))
    rel = (cfg.get("mirror") or {}).get("path") or "../board-board-mirror"
    wt = (ROOT / rel).resolve()
    if not (wt / "board" / "posts").is_dir():       # a throwaway copy of this checkout: the repo it came from
        for d in (subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                 capture_output=True, text=True).stdout.strip(),
                  subprocess.run(["git", "-C", str(ROOT), "config", "--get", "remote.origin.url"],
                                 capture_output=True, text=True).stdout.strip()):
            if d and os.path.isdir(d):
                base = Path(d).resolve()
                base = base.parent if base.name == ".git" else base
                if ((base / rel).resolve() / "board" / "posts").is_dir():
                    wt = (base / rel).resolve()
                    break
    posts = {}
    for f in sorted((wt / "board" / "posts").glob("*.json")):
        with open(f, encoding="utf-8") as fh:
            posts[f.stem] = json.load(fh)
    return wt, posts


def real_remote(tmp, test):
    wt, posts = real_mirror()
    if len(posts) < 50:
        test.skipTest("no real board-mirror worktree here")
    remote = Path(tmp) / "remote.git"
    git(tmp, "init", "-q", "--bare", "-b", "board-mirror", str(remote))
    git(remote, "fetch", "-q", str(wt), "HEAD:refs/heads/board-mirror")
    return remote, posts


class Mirror:
    """A bare remote holding a board-mirror branch, a writer clone, and a project clone a server is seeded from."""

    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.remote = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "board-mirror", str(self.remote))
        self.w = self.tmp / "writer"
        git(self.tmp, "clone", "-q", str(self.remote), str(self.w))
        git(self.w, "checkout", "-q", "-b", "board-mirror")
        self.server = None

    def commit(self, docs, msg="mirror"):
        for rel, data in docs.items():
            p = self.w / "board" / (rel + ".json")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        git(self.w, "add", "-A")
        git(self.w, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", msg)
        git(self.w, "push", "-q", "origin", "HEAD:board-mirror")

    def start(self):
        """A freshly started server, seeded from the mirror (what web_takeover does)."""
        self.proj = self.tmp / "proj"
        git(self.tmp, "clone", "-q", "-b", "board-mirror", str(self.remote), str(self.proj))
        self.server, self.store = board_server.start_server(str(self.proj), port=0, token=TOKEN)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        self.seeded = board_server.seed_from_mirror(str(self.proj), self.store, branch="board-mirror")
        return self

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            with_close = getattr(self.store, "conn", None)
            if with_close is not None:
                with_close.close()

    def receive(self):
        return kit._config_sync.receive(str(self.proj), url=self.url, branch="board-mirror", token=TOKEN)

    def doc(self, coll, did):
        return self.store.get_doc(coll, did)

    def put_local(self, coll, did, data):
        """A write the board makes itself (not from git): a post write rebuilds the cards on this server."""
        return self.store.batch_ops([{"op": "set", "collection": coll, "doc_id": did, "data": data}])



def LATER():
    """A card newer than the server's own rebuild, which stamps the real now: a fixed date stops being newer once the
    calendar passes it (these read 2026-12-05)."""
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

_NO_LEDGER_BEFORE = None


def setUpModule():
    """No ledger or redo row from this file's tests, for this file only: set at import, the switch stayed on for every
    later file of one pytest run (collection imports them all) and nl1/lg3's redo tests read None."""
    global _NO_LEDGER_BEFORE
    _NO_LEDGER_BEFORE = os.environ.get("KIT_NO_LEDGER")
    os.environ.setdefault("KIT_NO_LEDGER", "1")


def tearDownModule():
    if _NO_LEDGER_BEFORE is None:
        os.environ.pop("KIT_NO_LEDGER", None)
    else:
        os.environ["KIT_NO_LEDGER"] = _NO_LEDGER_BEFORE


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.m = Mirror(self._tmp.name)
        self.addCleanup(self.m.stop)

    def seed_with_cards(self, n_posts=3):
        docs = {"posts/" + "s%d" % i: post("s%d" % i) for i in range(n_posts)}
        docs["posts/_dashboard"] = card("2026-12-04T09:00:00Z")
        docs["posts/_trains"] = card("2026-12-04T09:00:00Z", title="Trains")
        self.m.commit(docs)
        self.m.start()
        # the server's own rebuild (it runs on every post write): its cards are not git's any more
        self.m.put_local("posts", "local-only", post("local-only", at="2026-12-04T09:30:00Z"))


class TestReceiveDerivedCards(Base):
    def test_I1_fresh_seeded_server_receives_with_no_conflict_on_the_cards(self):
        self.seed_with_cards()
        res = self.m.receive()
        self.assertEqual(res["status"], "received")
        self.assertIn(self.m.doc("posts", "s1")["data"]["title"], ("Step s1",))

    def test_stress_I1_fresh_server_whose_cards_the_server_rewrote_still_receives(self):
        self.seed_with_cards(n_posts=12)
        for i in range(5):                                   # many rebuilds: the card's version far past git's
            self.m.put_local("posts", "x%d" % i, post("x%d" % i, at="2026-12-04T09:4%d:00Z" % i))
        self.assertGreater(self.m.doc("posts", "_dashboard")["version"], 1)
        self.assertEqual(self.m.receive()["status"], "received")
        self.assertEqual(self.m.receive()["status"], "up to date")      # the receipt was written

    def test_I2_posts_and_a_newer_card_in_one_receive_never_409(self):
        self.seed_with_cards()
        self.assertEqual(self.m.receive()["status"], "received")
        newer = card(LATER(), rows=ROWS + [dict(ROWS[0], key="B", name="Green main")])
        self.m.commit({"posts/a-new-step": post("a-new-step", at="2026-12-05T07:00:00Z"), "posts/_dashboard": newer})
        res = self.m.receive()
        self.assertEqual(res["status"], "received")
        self.assertEqual(self.m.doc("posts", "a-new-step")["data"]["title"], "Step a-new-step")
        self.assertEqual(self.m.doc("posts", "_dashboard")["data"], newer)

    def test_stress_I2_card_sorted_before_many_post_writes_still_lands_and_never_409(self):
        self.seed_with_cards()
        self.m.receive()
        newer_d = card(LATER(), rows=ROWS + [dict(ROWS[0], key="C", name="Reviews")])
        newer_t = card(LATER(), rows=ROWS, title="Trains, newer")
        docs = {"posts/b%02d" % i: post("b%02d" % i, at="2026-12-05T07:%02d:00Z" % i) for i in range(15)}
        docs.update({"posts/_dashboard": newer_d, "posts/_trains": newer_t})
        self.m.commit(docs)
        res = self.m.receive()
        self.assertEqual(res["status"], "received")
        self.assertEqual(self.m.doc("posts", "_dashboard")["data"], newer_d)
        self.assertEqual(self.m.doc("posts", "_trains")["data"], newer_t)

    def test_I3_an_older_card_from_git_never_replaces_the_board_s_newer_one(self):
        self.seed_with_cards()
        self.m.receive()
        mine = self.m.doc("posts", "_dashboard")["data"]
        self.m.commit({"posts/_dashboard": card("2026-12-01T00:00:00Z", rows=ROWS + [dict(ROWS[0], key="Z")])})
        self.assertEqual(self.m.receive()["status"], "received")
        self.assertEqual(self.m.doc("posts", "_dashboard")["data"], mine)

    def test_stress_I3_a_card_dated_the_same_second_keeps_the_board_s_copy(self):
        self.seed_with_cards()
        self.m.receive()
        mine = self.m.doc("posts", "_dashboard")["data"]
        same = card(mine.get("updated_at") or "2026-12-04T09:30:00Z", rows=ROWS + [dict(ROWS[0], key="Y")])
        self.m.commit({"posts/_dashboard": same})
        self.m.receive()
        self.assertEqual(self.m.doc("posts", "_dashboard")["data"], mine)

    def test_I4_a_newer_empty_card_never_replaces_a_full_one(self):
        self.seed_with_cards()
        self.m.receive()
        mine = self.m.doc("posts", "_dashboard")["data"]
        self.assertTrue(mine.get("rows"))
        self.m.commit({"posts/_dashboard": card("2026-12-09T00:00:00Z", rows=[])})
        self.assertEqual(self.m.receive()["status"], "received")
        self.assertEqual(self.m.doc("posts", "_dashboard")["data"], mine)

    def test_stress_I4_a_newer_placeholder_card_never_replaces_a_full_one(self):
        self.seed_with_cards()
        self.m.receive()
        mine = self.m.doc("posts", "_dashboard")["data"]
        ph = [{"key": "A", "name": "State — nothing yet", "steps": []}, {"key": "B", "name": "x", "steps": []}]
        self.m.commit({"posts/_dashboard": card("2026-12-09T00:00:00Z", rows=ph)})
        self.m.receive()
        self.assertEqual(self.m.doc("posts", "_dashboard")["data"], mine)

    def test_I5_a_real_divergence_on_an_ordinary_post_still_stops_receive(self):
        self.seed_with_cards()
        self.m.receive()
        self.m.put_local("posts", "s1", post("s1", title="Edited here", at="2026-12-05T00:00:00Z"))
        self.m.commit({"posts/s1": post("s1", title="Edited in git", at="2026-12-05T00:00:01Z")})
        with self.assertRaisesRegex(kit._config_sync.Conflict, "Divergent record: board/posts/s1.json"):
            self.m.receive()

    def test_stress_I5_a_post_named_like_a_card_is_not_a_card(self):
        self.seed_with_cards()
        self.m.receive()
        self.m.put_local("posts", "_dashboard-old", card("2026-12-05T00:00:00Z", title="here"))
        self.m.commit({"posts/_dashboard-old": card("2026-12-06T00:00:00Z", title="git")})
        with self.assertRaisesRegex(kit._config_sync.Conflict, "Divergent record: board/posts/_dashboard-old.json"):
            self.m.receive()


class TestRedoKind(unittest.TestCase):
    def test_I6_redo_kind_keeps_apostrophes(self):
        self.assertEqual(kit._redo.redo_kind("the part's session ended before done: cl16"), "the part's session ended before done")
        self.assertEqual(kit._redo.redo_kind("don't push it"), "don't push it")

    def test_stress_I6_no_deprecation_warning_and_quotes_still_dropped(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import kit; "
                "print(kit._redo.redo_kind(\"it's 'some quoted words' here: x\"))")
        r = subprocess.run([sys.executable, "-I", "-W", "error", "-c", code, str(ROOT / "scripts")],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertNotIn("DeprecationWarning", r.stderr)
        self.assertEqual(r.stdout.strip(), "it's here")

    def test_stress_I6_committed_redo_rows_use_one_spelling(self):
        d = ROOT / ".board" / "memory" / "redo"
        if not d.is_dir():
            self.skipTest("no redo rows in this checkout")
        for f in d.glob("*.jsonl"):
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.assertNotIn("the part s session", json.loads(line).get("kind") or "", f.name)


class TestRealMirror(unittest.TestCase):
    def test_I8_receive_into_a_fresh_server_seeded_from_this_repo_s_real_mirror(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote, posts = real_remote(tmp, self)
            m = Mirror.__new__(Mirror)
            m.tmp, m.remote, m.server = Path(tmp), remote, None
            try:
                m.start()
                self.assertGreater(m.seeded["imported"], 100)
                res = m.receive()
                self.assertEqual(res["status"], "received", res)
                bare = kit._config_sync._bare_post      # V1: less the owner fields the server derives onto each post
                for pid, doc in posts.items():          # every real post is on the server as git has it
                    if pid not in kit._config_sync.DERIVED_CARDS and not doc.get("removed"):
                        self.assertEqual(bare(m.doc("posts", pid)["data"]), bare(doc), pid)
                live = ROOT / ".kit" / "run" / "artifact" / "base" / "posts"     # the live board, as this checkout read it
                ids = []
                for f in sorted(live.glob("*.json")) if live.is_dir() else []:
                    with open(f, encoding="utf-8") as fh:
                        ids.append(kit._artifact._doc_data(json.load(fh)).get("title") and f.stem)
                shared = [i for i in ids if i and i in posts and i not in kit._config_sync.DERIVED_CARDS]
                for pid in shared:                       # each live post git also carries reached the fresh server
                    self.assertTrue(m.doc("posts", pid)["exists"], pid)
            finally:
                m.stop()

    def test_stress_I8_real_mirror_then_a_newer_card_and_posts_arrive_on_the_rebuilt_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote, posts = real_remote(tmp, self)
            m = Mirror.__new__(Mirror)
            m.tmp, m.remote, m.server = Path(tmp), remote, None
            m.w = Path(tmp) / "writer"
            git(tmp, "clone", "-q", "-b", "board-mirror", str(remote), str(m.w))
            try:
                m.start()
                self.assertEqual(m.receive()["status"], "received")
                m.put_local("posts", "zz-local", post("zz-local", at="2099-01-01T00:00:00Z"))   # the server rebuilds again
                newer = dict(posts["_dashboard"], updated_at="2099-01-02T00:00:00Z")           # the real card, newer
                m.commit({"posts/a-bd2-new": post("a-bd2-new", at="2099-01-02T00:00:00Z"), "posts/_dashboard": newer})
                self.assertEqual(m.receive()["status"], "received")
                self.assertEqual(m.doc("posts", "_dashboard")["data"], newer)
                self.assertEqual(m.doc("posts", "a-bd2-new")["data"]["title"], "Step a-bd2-new")
            finally:
                m.stop()


if __name__ == "__main__":
    unittest.main()
