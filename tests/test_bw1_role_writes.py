"""BW1: each role writes only its own fields; a refused write is retried at once, pinned to the version the refusal
names; a session never sends a comment it did not write.

The owner, 2026-12-04: "no board write is ever refused or repeated because two roles wrote the same post". What
happened at 08:26: LR1's reviewer pinned its post write to 12 while the post was at 14 (refused), then sent the
orchestrator's acted note as a create with no version. Three causes, each a test below:
  1. a refusal is a tool error: Claude Code runs PostToolUseFailure for it, never PostToolUse, and only PostToolUse was
     wired, so the refusal was never recorded and the next `artifact post` resent the same stale pin;
  2. the live tool's refusal reads "no longer at version 12 ... it is now at version 14": the old parse took 12;
  3. a comment that came in through git (the board server's reconcile) had no read base and counted as made here.

Every ArtifactData call below goes through the real guard and the real hook dispatcher (kit/hook.py, both events), as
on the web; the Artifact is the fake of tests/test_cl91_no_sync_layer.py, refusing with the live tool's own words.

Run via: python3 -m unittest tests.test_bw1_role_writes -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import BOOT, ROOT, TOKEN, api_req, kit  # noqa: E402
import test_cl91_no_sync_layer as t91  # noqa: E402

PRE, PID, URL = t91.PRE, t91.PID, t91.URL
HOOK = ROOT / "kit" / "hook.py"
# the live tool's refusal, word for word (2026-12-04, this step's own probe of its post: pinned to 1, the post at 3)
LIVE_REFUSAL = ("db write failed (version_mismatch): the document is no longer at version %d, the one this write was "
                "pinned to — it is now at version %d; nothing was written. Read it back, re-plan the write against "
                "what it holds now, and pin to that version")


class LiveArtifact(t91.FakeArtifact):
    """The fake Artifact, refusing as the live tool does (a stale pin, or a write to an existing document with none)."""

    def call(self, ti):
        if ti["action"] in ("set", "update"):
            key = "%s/%s" % (ti["collection"], ti["doc_id"])
            cur = self.docs.get(key, (0, None))[0]
            if cur and ti.get("if_version") != cur:
                if ti.get("if_version"):
                    raise t91.Refused(LIVE_REFUSAL % (ti["if_version"], cur))
                raise t91.Refused("db write failed: %s already exists; a write to an existing document needs its "
                                  "if_version; nothing was written" % key)
        return super().call(ti)


def hook(event, ti, resp, cwd):
    """The kit's hook dispatcher as Claude Code runs it: PostToolUse for a reply, PostToolUseFailure for a tool error."""
    data = {"hook_event_name": event, "tool_name": "ArtifactData", "tool_input": ti, "cwd": str(cwd)}
    data.update({"error": resp} if event == "PostToolUseFailure" else {"tool_response": resp})
    r = subprocess.run([sys.executable, "-I", str(HOOK), "web", event], input=json.dumps(data), capture_output=True,
                       text=True, env=dict(os.environ), timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


class Role:
    """One session (part, review or orchestrator): its own local board and its own Artifact folder, one shared Artifact."""

    def __init__(self, case, name, live):
        self.case, self.name, self.live = case, name, live
        self.proj = case.tmp / name
        self.proj.mkdir()
        (self.proj / ".kit").mkdir()
        self.proc = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"), str(self.proj)],
                                     stdout=subprocess.PIPE, text=True)
        case.stack.callback(lambda: (self.proc.terminate(), self.proc.wait(timeout=60), self.proc.stdout.close()))
        self.url = "http://127.0.0.1:" + self.proc.stdout.readline().strip()
        self.art = case.tmp / ("art-" + name)
        self.calls, self.said = [], []

    def __enter__(self):
        self._old = os.environ.get("KIT_ARTIFACT_DIR"), os.environ.get("KIT_BOARD_URL")
        os.environ["KIT_ARTIFACT_DIR"], os.environ["KIT_BOARD_URL"] = str(self.art), self.url
        return self

    def __exit__(self, *a):
        for k, v in zip(("KIT_ARTIFACT_DIR", "KIT_BOARD_URL"), self._old):
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def make(self, ti):
        with self:
            why = t91.guard.board_verdict(ti, str(self.proj), False)
            self.case.assertIsNone(why, "the guard refused a call the kit printed: %s" % why)
            self.calls.append(ti)
            try:
                resp, ev = self.live.call(ti), "PostToolUse"
            except t91.Refused as e:
                resp, ev = str(e), "PostToolUseFailure"
            out = hook(ev, ti, resp, self.proj)
            if "BOARD:" in out:
                self.said.append(out)
            return ev == "PostToolUse"

    def local(self, coll, did, data, sync=True):
        cur = api_req(self.url, "doc/%s/%s" % (coll, did), None, TOKEN) or {}
        api_req(self.url, "db/batch", {"writes": [{"op": "set", "collection": coll, "doc_id": did, "data": data,
                                                   "if_version": cur.get("version", 0)}], "sync": sync}, TOKEN)

    def get(self, coll, did):
        return (api_req(self.url, "doc/%s/%s" % (coll, did), None, TOKEN) or {}).get("data")

    def change(self, **fields):
        self.local("posts", PID, dict(self.get("posts", PID), **fields))

    def read(self):
        with self:
            calls = kit._artifact.read_calls(url=self.url, token=TOKEN)
        for c in calls:
            self.make(c)
        with self:
            return kit._artifact.artifact_ingest(url=self.url, token=TOKEN)

    def post(self, again=False):
        with self:
            txt, calls = kit._artifact.artifact_post(PID, url=self.url, token=TOKEN, again=again)
        return txt, [self.make(c) for c in calls], calls

    def receive(self, comments):
        """Comments another session wrote, arriving here as the board server's sync brings them: through git."""
        repo = self.case.git_copy(comments)
        with self:
            return kit._config_sync.receive(str(repo), url=self.url, branch="board-mirror", token=TOKEN)

    def reconcile(self, comments):
        repo = self.case.git_copy(comments)
        with self:
            return kit._board_git.reconcile(str(repo), url=self.url, token=TOKEN, branch="board-mirror",
                                 db_path=str(self.case.tmp / "none.db"), push=False)


POST = {"title": "BW1 test step", "status": "in progress", "column": "todo", "train": "board-writes", "part": "BW1",
        "updated_at": "2026-12-04T08:00:00Z"}


class RoleWrites(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        env = {"KIT_ARTIFACT_PREFIX": PRE, "KIT_ARTIFACT_URL": URL, "KIT_PLATFORM": "web", "KIT_STALE_OK": None}
        for k, v in env.items():
            old = os.environ.get(k)
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            self.addCleanup(lambda k=k, old=old: os.environ.pop(k, None) if old is None else os.environ.__setitem__(k, old))
        self.live = LiveArtifact()
        self.n_git = 0

    def role(self, name, post=POST):
        r = Role(self, name, self.live)
        r.local("posts", PID, dict(post, updated_at="2026-11-01T00:00:00Z"))     # its git seed, older than the Artifact
        return r

    def git_copy(self, comments):
        """A git copy of the board (branch board-mirror, pushed to an origin) holding these comments."""
        self.n_git += 1
        base = self.tmp / ("git%d" % self.n_git)
        origin, m = base / "origin.git", base / "m"
        run = lambda *a, cwd=None: subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True)  # noqa: E731
        run("git", "init", "-q", "--bare", str(origin))
        run("git", "init", "-q", "-b", "board-mirror", str(m))
        for cid, data in comments.items():
            p = m / "board" / "comments" / (cid + ".json")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(data))
        run("git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A", cwd=m)
        run("git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "board", cwd=m)
        run("git", "remote", "add", "origin", str(origin), cwd=m)
        run("git", "push", "-q", "origin", "board-mirror", cwd=m)
        return m

    def started(self, *roles, post=POST):
        self.live.write(PRE + "posts", PID, dict(post))
        for r in roles:
            r.read()

    def other_writes(self, **fields):
        """Another session's write of the post on the Artifact (an update of its own fields)."""
        self.live.write(PRE + "posts", PID, fields, merge=True)

    def writes(self, role):
        return [c for c in role.calls if c["action"] in ("set", "update")]

    # ---- I1: the stale pin, refused, goes again at once pinned to the version the refusal named
    def test_I1_stale_pin_refused_then_retried_at_once_pinned_to_the_named_version(self):
        review = self.role("review")
        self.started(review)
        review.change(review_verdict="continue")
        self.other_writes(fix="the part's fix")                                    # v2
        self.other_writes(acted="the orchestrator's note")                         # v3: the post is two ahead
        txt, ok, calls = review.post()
        self.assertEqual((ok, calls[0].get("if_version")), ([False], 1), txt)
        seen = json.loads((review.art / "seen.json").read_text())
        self.assertEqual(seen["refused"][PRE + "posts/" + PID]["current"], 3)    # recorded from PostToolUseFailure
        self.assertIn("pinned to version 3", "".join(review.said))               # said at once, by the hook
        txt, ok, calls = review.post()
        self.assertEqual([(c["action"], c.get("if_version")) for c in calls], [("update", 3)], txt)  # no re-read
        self.assertEqual(ok, [True])
        live = self.live.docs[PRE + "posts/" + PID][1]
        self.assertEqual((live["review_verdict"], live["fix"], live["acted"]),
                         ("continue", "the part's fix", "the orchestrator's note"))
        self.assertEqual(len(self.writes(review)), 2)
        self.assertIn("nothing to send", review.post()[0])

    def test_stress_I1_a_refusal_naming_only_the_stale_pin_is_never_taken_for_the_current_version(self):
        """The live refusal names the stale pin first: 12 must never become the pin of the retry (the old parse took
        the first "version N"); a refusal that names no current version reads that one document once."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "kit"))
        from kitcore import board_store as kc   # P2.6: was kit_config
        ti = {"action": "update", "url": URL, "collection": PRE + "posts", "doc_id": PID, "if_version": 12}
        d = kc.seen_record(str(self.tmp / "a"), ti, LIVE_REFUSAL % (12, 14), error=True)
        self.assertEqual(d["refused"][PRE + "posts/" + PID]["current"], 14)
        d = kc.seen_record(str(self.tmp / "b"), ti, "db write failed (version_mismatch): the document is no longer at "
                           "version 12; nothing was written", error=True)
        self.assertIsNone(d["refused"][PRE + "posts/" + PID]["current"])
        review = self.role("review")
        self.started(review)
        review.change(review_verdict="continue")
        self.other_writes(acted="x")
        txt, ok, calls = review.post()
        self.assertEqual(ok, [False])
        # the hook saw the failure and recorded it: the retry is never the same stale pin again
        txt, ok, calls = review.post()
        self.assertNotEqual(calls[0].get("if_version"), 1, txt)

    # ---- I2: a comment another role wrote, come through git, is never sent by this session
    def test_I2_a_comment_another_role_wrote_that_came_through_git_is_never_sent(self):
        review = self.role("review")
        self.started(review)
        acted = {"post_id": PID, "from": "orchestrator", "text": "Acted on CR-x", "created_at": kit._steps._now_z()}
        self.live.write(PRE + "comments", "acted-x", dict(acted))                   # the orchestrator wrote it there
        self.assertEqual(review.receive({"acted-x": acted})["applied"], 1)         # the server's sync brings it here
        review.local("comments", "CR-mine", {"post_id": PID, "from": "consultant", "text": "continue",
                                             "created_at": kit._steps._now_z()}, sync=False)
        review.change(review_verdict="continue")
        txt, ok, calls = review.post()
        self.assertEqual(ok, [True, True], txt)
        self.assertEqual(sorted(c["doc_id"] for c in calls), sorted([PID, "CR-mine"]))
        self.assertEqual(self.live.docs[PRE + "comments/acted-x"][0], 1)          # never written by this session

    def test_stress_I2_the_reconcile_path_and_a_same_second_comment(self):
        """The board server syncs through `kit.py reconcile` every 15 s: a comment it adds is someone else's even when
        it carries the very second of one made here."""
        part = self.role("part")
        self.started(part)
        now = kit._steps._now_z()
        theirs = {"post_id": PID, "from": "orchestrator", "text": "theirs", "created_at": now}
        part.local("comments", "mine", {"post_id": PID, "from": "part", "text": "mine", "created_at": now}, sync=False)
        part.reconcile({"theirs": theirs})
        self.assertEqual(part.get("comments", "theirs")["text"], "theirs")
        txt, ok, calls = part.post()
        self.assertEqual([c["doc_id"] for c in calls], ["mine"], txt)
        self.assertNotIn(PRE + "comments/theirs", self.live.docs)

    # ---- I3: a refused comment create is never sent again
    def test_I3_a_refused_comment_create_is_never_sent_again(self):
        part = self.role("part")
        self.started(part)
        c = {"post_id": PID, "from": "part", "text": "mine", "created_at": kit._steps._now_z()}
        part.local("comments", "dup", dict(c), sync=False)
        self.live.write(PRE + "comments", "dup", dict(c))                           # already there (a lost reply)
        txt, ok, calls = part.post()
        self.assertEqual(ok, [False], txt)
        self.assertIn("never sends it again", "".join(part.said))
        txt, ok, calls = part.post()
        self.assertEqual(calls, [], txt)
        self.assertEqual(self.live.docs[PRE + "comments/dup"][0], 1)

    def test_stress_I3_changed_here_after_its_refusal_still_never_resent(self):
        part = self.role("part")
        self.started(part)
        c = {"post_id": PID, "from": "part", "text": "mine", "created_at": kit._steps._now_z()}
        part.local("comments", "dup", dict(c), sync=False)
        self.live.write(PRE + "comments", "dup", dict(c))
        part.post()
        self.assertIn("do not retry it by hand", "".join(part.said))              # nor the session by hand
        part.local("comments", "dup", dict(c, read=True), sync=False)              # the clerk marks it read here
        for _ in range(3):
            self.assertEqual(part.post()[2], [])
        self.assertEqual(sum(1 for x in part.calls if x.get("doc_id") == "dup"), 1)

    # ---- I4: three roles, their own fields, in a race
    def test_I4_part_review_and_orchestrator_race_every_field_lands_two_calls_each_at_most(self):
        part, review, orch = self.role("part"), self.role("review"), self.role("orch")
        self.started(part, review, orch)
        part.change(lead="the part's lead")
        review.change(review_verdict="continue")
        orch.change(acted="noted")
        for r in (part, review, orch):                                              # each writes as soon as it can
            txt, ok, _ = r.post()
            if ok != [True]:
                txt, ok, calls = r.post()
                self.assertEqual(ok, [True], txt)
                self.assertEqual(calls[0]["action"], "update")
        live = self.live.docs[PRE + "posts/" + PID][1]
        self.assertEqual((live["lead"], live["review_verdict"], live["acted"]), ("the part's lead", "continue", "noted"))
        self.assertEqual(live["title"], POST["title"])
        for r in (part, review, orch):
            self.assertLessEqual(len(self.writes(r)), 2, r.name)
            self.assertFalse([c for c in r.calls if c["action"] == "get"], r.name)   # never a re-read

    def test_stress_I4_a_write_lands_between_the_refusal_and_the_retry_stops_never_loops(self):
        part, review = self.role("part"), self.role("review")
        self.started(part, review)
        review.change(review_verdict="continue")
        self.other_writes(acted="1")
        self.assertEqual(review.post()[1], [False])
        self.other_writes(acted="2")                                                # lands before the retry
        self.assertEqual(review.post()[1], [False])
        txt, ok, calls = review.post()
        self.assertIn("REFUSED TWICE", txt)
        self.assertEqual(calls, [])                                                 # stops: no third blind write
        txt, ok, calls = review.post(again=True)
        while calls and calls[0]["action"] == "get":
            txt, ok, calls = review.post()
        self.assertEqual(ok, [True], txt)
        live = self.live.docs[PRE + "posts/" + PID][1]
        self.assertEqual((live["review_verdict"], live["acted"]), ("continue", "2"))

    # ---- I6 [goal]: the real LR1 post and the orchestrator's real acted note, from the board's git copy
    def _real(self, path):
        """The real document, from this repo's own board (.kit/board_data/board.db, the copy web_takeover seeds from the
        board's git copy and keeps current); none there: the board's git copy itself (board-mirror)."""
        import sqlite3
        coll, did = path.split("/")[1], path.rsplit("/", 1)[1][:-5]
        db = ROOT / ".kit" / "board_data" / "board.db"
        if db.is_file():
            conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
            try:
                row = conn.execute("SELECT data FROM docs WHERE collection=? AND doc_id=?", (coll, did)).fetchone()
            finally:
                conn.close()
            if row:
                return json.loads(row[0])
        r = subprocess.run(["git", "-C", str(ROOT), "show", "origin/board-mirror:" + path], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, "this repo's board has no %s (run `python3 -I .kit/web_takeover.py`): %s"
                         % (path, r.stderr))
        return json.loads(r.stdout)

    def test_I6_goal_the_real_lr1_post_and_acted_note_replayed_no_write_refused_twice_or_repeated(self):
        lr1 = self._real("board/posts/lr1-resume-is-a-bird-s-eye-view-the-rest-is.json")
        acted = self._real("board/comments/acted-cr-lr1-resume-is-a-bird-s-eye-view-the-r-082516.json")
        cr = self._real("board/comments/CR-lr1-resume-is-a-bird-s-eye-view-the-rest-is-2.json")
        self.assertEqual(acted.get("from"), "orchestrator")
        before = dict(lr1, verdict=None)
        before.pop("verdict")
        review = self.role("review", post=before)
        self.live.write(PRE + "posts", PID, dict(before))
        for _ in range(11):                                                         # the post at 12 when the review read it
            self.live.write(PRE + "posts", PID, {}, merge=True)
        review.read()
        self.other_writes(fix_commit="LR1's own fix")                              # 13: the part
        self.other_writes(acted=acted["text"][:80])                                # 14: the orchestrator's note
        self.live.write(PRE + "comments", "acted-cr", dict(acted))
        review.receive({"acted-cr": dict(acted, post_id=PID)})                      # its note arrives here through git
        review.local("comments", "CR-2", dict(cr, post_id=PID, created_at=kit._steps._now_z()), sync=False)
        review.change(verdict="continue")
        txt, ok, calls = review.post()
        self.assertEqual(calls[0].get("if_version"), 12)
        txt, ok2, calls2 = review.post()
        self.assertEqual(ok2[0], True, txt)
        self.assertEqual(calls2[0].get("if_version"), 14)
        sent = [c["doc_id"] for c in review.calls if c["action"] in ("set", "update")]
        self.assertNotIn("acted-cr", sent)                                          # never the orchestrator's note
        self.assertEqual(sent.count("CR-2"), 1)                                     # its own, once
        self.assertEqual(sent.count(PID), 2)                                        # refused once, then landed
        live = self.live.docs[PRE + "posts/" + PID][1]
        self.assertEqual((live["verdict"], live["fix_commit"], live["title"]), ("continue", "LR1's own fix", lr1["title"]))
        seen = json.loads((review.art / "seen.json").read_text())
        self.assertFalse([k for k, v in seen["refused"].items() if int(v.get("n") or 0) >= 2])

    def test_stress_I6_real_documents_the_note_stamped_after_the_first_read_through_reconcile(self):
        """The real LR1 documents again, harder: the orchestrator's note carries a stamp after the review's first read
        (the time rule alone would send it) and arrives through the server's reconcile, while the part and the
        orchestrator both write the post before the review's first write."""
        lr1 = self._real("board/posts/lr1-resume-is-a-bird-s-eye-view-the-rest-is.json")
        acted = self._real("board/comments/acted-cr-lr1-resume-is-a-bird-s-eye-view-the-r-082516.json")
        cr = self._real("board/comments/CR-lr1-resume-is-a-bird-s-eye-view-the-rest-is-2.json")
        review = self.role("review", post=lr1)
        self.started(review, post=lr1)
        note = dict(acted, post_id=PID, created_at=kit._steps._now_z())
        self.other_writes(fix_commit="LR1's own fix")
        self.other_writes(acted=note["text"][:80])
        self.live.write(PRE + "comments", "acted-cr", dict(note))
        review.reconcile({"acted-cr": note})
        self.assertEqual(review.get("comments", "acted-cr")["from"], "orchestrator")
        review.local("comments", "CR-2", dict(cr, post_id=PID, created_at=kit._steps._now_z()), sync=False)
        review.change(verdict=cr.get("verdict") or "continue")
        for _ in range(3):
            review.post()
        sent = [c["doc_id"] for c in review.calls if c["action"] in ("set", "update")]
        self.assertEqual((sent.count(PID), sent.count("CR-2"), sent.count("acted-cr")), (2, 1, 0), sent)
        self.assertEqual(self.live.docs[PRE + "comments/acted-cr"][0], 1)
        live = self.live.docs[PRE + "posts/" + PID][1]
        self.assertEqual((live["fix_commit"], live["acted"][:10], live["title"]), ("LR1's own fix", note["text"][:10], lr1["title"]))


if __name__ == "__main__":
    unittest.main()
