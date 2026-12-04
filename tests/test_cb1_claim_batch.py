"""CB1: `kit.py claim` takes several posts (or --all-running) and prints ONE read and ONE batch write.

The owner, 2026-12-04 (chat): "is batch command not supposed to be done automatically?" -- orchestrator 5 claiming
5 parts cost 5 reads and a batch it built by hand. Done when: a test claims 5 posts and gets exactly 1 read and
1 batch call printed.

Played as tests/test_cl91_no_sync_layer.py plays a web session: a real local board server, a fake Artifact database
(here also with the `in` filter, its 30-value limit, and atomic pinned batches), the real guard and the real
PostToolUse record (kit_config.seen_record) for every call the kit prints.

Run via: python3 -m unittest tests.test_cb1_claim_batch -v
"""
import argparse
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import TOKEN, kit  # noqa: E402
from test_cl91_no_sync_layer import PRE, FakeArtifact, Refused, Session  # noqa: E402


class BatchArtifact(FakeArtifact):
    """FakeArtifact plus what CB1 uses: a query `where [field, "in", [...]]` (at most 30 values, as the live board
    answers where_in_too_long) and `batch`: every pin checked first, all or nothing."""

    def call(self, ti):
        act = ti["action"]
        if act == "query" and any(w[1] == "in" for w in (ti.get("query") or {}).get("where") or []):
            items = []
            for key, (v, data) in sorted(self.docs.items()):
                coll, did = key.rsplit("/", 1)
                if coll != ti["collection"]:
                    continue
                ok = True
                for f, op, val in ti["query"]["where"]:
                    if op == "in":
                        if len(val) > 30:
                            raise Refused("db read failed (invalid_argument): where_in_too_long")
                        ok = ok and data.get(f) in val
                if ok:
                    items.append((did, v, data))
            files = []
            for did, v, data in items[:ti["query"].get("limit") or 100]:
                p = Path(ti["out_dir"]) / ti["collection"] / (did + ".json")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(data))
                files.append({"id": did, "path": str(p), "version": v})
            return {"db_read": {"op": act, "collection": ti["collection"], "saved": {"files": files},
                                "docs": [{"id": f["id"], "version": f["version"]} for f in files]}}
        if act == "batch":
            ws = ti["writes"]
            assert 1 <= len(ws) <= 50, "a batch holds 1 to 50 writes"
            for w in ws:
                key = "%s/%s" % (w["collection"], w["doc_id"])
                cur = self.docs.get(key, (0, None))[0]
                if cur and w.get("if_version") != cur:
                    raise Refused('Batch refused, nothing written: "%s" has changed since; its current version is %d.'
                                  % (key, cur))
            results = []
            for w in ws:
                data = json.loads(Path(w["file_path"]).read_text())
                v = self.write(w["collection"], w["doc_id"], data, merge=w["op"] == "update")
                results.append({"op": w["op"], "collection": w["collection"], "doc_id": w["doc_id"], "version": v})
            return {"db_write": {"op": "batch", "committed": True, "results": results}}
        return super().call(ti)


def step(i, **kw):
    return dict({"title": "step %d" % i, "status": "in progress", "column": "info", "train": "t", "part": "S%d" % i,
                 "created_at": "2026-12-01T00:00:%02dZ" % i, "updated_at": "2026-12-01T01:00:00Z"}, **kw)


class ClaimBatch(Session):
    def setUp(self):
        super().setUp()
        self.live = BatchArtifact()
        for k, v in {"KIT_SESSION_ID": "session_orch5", "CLAUDE_CODE_REMOTE_SESSION_ID": None}.items():
            old = os.environ.get(k)
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            self.addCleanup(lambda k=k, old=old: os.environ.pop(k, None) if old is None else os.environ.__setitem__(k, old))

    # ---- helpers
    def seed(self, n, read=True, **kw):
        """n posts on the Artifact and in git; read=True: this container read them (their versions are known)."""
        ids = []
        for i in range(n):
            pid = "s%02d-step" % i
            self.live.write(PRE + "posts", pid, step(i, **kw))
            self.local("posts", pid, step(i, **dict(kw, updated_at="2026-11-01T00:00:00Z")))  # git's older copy
            ids.append(pid)
        if read:
            self.read()
            self.calls.clear()
        return ids

    def run_calls(self, calls):
        return [self.make(c) for c in calls]

    def printed(self, txt):
        """The ArtifactData calls a text tells the session to make (one line each)."""
        return [json.loads(line.split("`ArtifactData` ", 1)[1]) for line in txt.splitlines()
                if line.startswith("- `ArtifactData` ")]

    def claim(self, ids):
        r = kit.claim_many(ids, url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        txt = kit.owner_text("claim", r)
        return txt, self.printed(txt)

    def live_post(self, pid):
        return self.live.docs[PRE + "posts/" + pid]

    # ---- I1: the owner's bar
    def test_I1_claim_five_known_posts_prints_exactly_one_batch(self):
        """I1 (asked orch5-owner-cb1-20261204): five posts read at turn 1: one batch of five pinned updates, no read."""
        ids = self.seed(5)
        txt, calls = self.claim(ids)
        self.assertEqual([c["action"] for c in calls], ["batch"], txt)
        ws = calls[0]["writes"]
        self.assertEqual(sorted(w["doc_id"] for w in ws), ids)
        self.assertTrue(all(w["op"] == "update" and w["if_version"] == 1 for w in ws), ws)
        self.assertEqual(self.run_calls(calls), [True])
        for pid in ids:
            v, d = self.live_post(pid)
            self.assertEqual((v, d["orchestrator"], d["review_orchestrator"]), (2, "session_orch5", "session_orch5"))
        for pid in ids:                                       # each part is still told, once per post
            self.assertIn("claimed post %s" % pid, txt)
        self.assertIn("nothing to send", kit.artifact_posts(ids, url=self.url, token=TOKEN)[0])

    def test_I1_fresh_container_claims_five_in_one_read_and_one_batch(self):
        """I1, the owner's 'done when': versions unknown here: exactly 1 read and 1 batch printed for the 5 claims."""
        ids = self.seed(5, read=False)
        txt, calls = self.claim(ids)
        self.assertEqual([c["action"] for c in calls], ["query"], txt)
        self.assertEqual(calls[0]["query"]["where"][0][:2], ["created_at", "in"])
        self.assertEqual(len(calls[0]["query"]["where"][0][2]), 5)
        self.assertEqual(self.run_calls(calls), [True])
        txt2, calls2 = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls2], ["batch"], txt2)
        self.assertEqual(self.run_calls(calls2), [True])
        self.assertEqual(len(self.calls), 2)                  # 1 read + 1 batch, never one call per post
        for pid in ids:
            self.assertEqual(self.live_post(pid)[1]["orchestrator"], "session_orch5")

    def test_stress_I1_mixed_known_unknown_new_and_shared_stamps(self):
        """I1 stress: two known posts go at once in the batch; three unknown ones (two sharing one created_at, one
        not on the Artifact at all) are read in ONE query; after it, the missing one goes as a create, no second read."""
        known = self.seed(2)
        extra = []
        for i, ca in ((10, "2026-12-01T00:00:50Z"), (11, "2026-12-01T00:00:50Z")):
            pid = "x%02d-step" % i
            self.live.write(PRE + "posts", pid, step(i, created_at=ca))
            self.local("posts", pid, step(i, created_at=ca))
            extra.append(pid)
        self.local("posts", "x12-new", step(12, created_at="2026-12-01T00:00:59Z"))    # not on the Artifact
        extra.append("x12-new")
        txt, calls = self.claim(known + extra)
        self.assertEqual([c["action"] for c in calls], ["query", "batch"], txt)
        self.assertEqual(sorted(calls[0]["query"]["where"][0][2]), ["2026-12-01T00:00:50Z", "2026-12-01T00:00:59Z"])
        self.assertEqual(sorted(w["doc_id"] for w in calls[1]["writes"]), known)
        self.assertEqual(self.run_calls(calls), [True, True])
        txt2, calls2 = kit.artifact_posts(extra, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls2], ["batch"], txt2)
        ops = {w["doc_id"]: (w["op"], w.get("if_version")) for w in calls2[0]["writes"]}
        self.assertEqual(ops, {"x10-step": ("update", 1), "x11-step": ("update", 1), "x12-new": ("set", None)})
        self.assertEqual(self.run_calls(calls2), [True])
        self.assertEqual(self.live_post("x12-new")[1]["orchestrator"], "session_orch5")

    def test_stress_I1_a_read_printed_but_not_made_never_becomes_a_blind_write(self):
        """I1 stress: the session skipped the printed read: the next run asks for the read again, never sends a
        create over posts that exist on the Artifact."""
        ids = self.seed(3, read=False)
        _, calls = self.claim(ids)
        self.assertEqual([c["action"] for c in calls], ["query"])
        txt, calls2 = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls2], ["query"], txt)

    # ---- I2: --all-running
    def test_I2_all_running_claims_every_running_step_in_one_batch(self):
        """I2: --all-running takes the running steps only (not done, held or planned), all in one batch."""
        ids = self.seed(3)
        for pid, st in (("d-done", "done"), ("h-held", "held"), ("p-planned", "planned")):
            self.live.write(PRE + "posts", pid, step(40, status=st))
            self.local("posts", pid, step(40, status=st, updated_at="2026-11-01T00:00:00Z"))
        self.read()
        self.calls.clear()
        running = kit.running_posts(self.url, TOKEN)
        self.assertEqual(running, ids)
        txt, calls = self.claim(running)
        self.assertEqual([c["action"] for c in calls], ["batch"], txt)
        self.assertEqual(self.run_calls(calls), [True])
        self.assertNotIn("orchestrator", self.live_post("d-done")[1])

    def test_stress_I2_no_running_step_claims_nothing_and_prints_no_call(self):
        """I2 stress: an empty board: refused with why, no call printed."""
        self.read()
        self.assertEqual(kit.running_posts(self.url, TOKEN), [])
        r = kit.claim_many([], url=self.url, token=TOKEN)
        self.assertFalse(r["ok"])
        self.assertIn("no post to claim", kit.owner_text("claim", r))
        self.assertEqual(self.printed(kit.owner_text("claim", r)), [])

    # ---- I3: artifact post with several ids; one post unchanged
    def test_I3_artifact_post_several_is_one_batch_and_one_post_stays_one_update(self):
        """I3: `artifact post a b c` sends one batch; a single post prints its one plain pinned update (CL91)."""
        ids = self.seed(3)
        for pid in ids:
            self.local("posts", pid, dict(step(int(pid[1:3])), lead="new", updated_at="2026-12-02T00:00:00Z"))
        txt, calls = kit.artifact_posts(ids[:1], url=self.url, token=TOKEN)
        self.assertEqual([(c["action"], c.get("if_version")) for c in calls], [("update", 1)], txt)
        self.assertIn("# Your post %s to the Artifact: 1 call(s)" % ids[0], txt)
        self.run_calls(calls)
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls], ["batch"], txt)
        self.assertEqual(sorted(w["doc_id"] for w in calls[0]["writes"]), ids[1:])   # the first one has landed
        self.assertEqual(self.run_calls(calls), [True])

    def test_stress_I3_an_existing_comment_never_blocks_the_posts_batch(self):
        """I3 stress: replies made here go as their own creates after the one posts batch; one already on the Artifact
        is refused alone (never sent again) while the batch lands; a comment from git is never sent."""
        ids = self.seed(2)
        self.local("comments", "old-c", {"post_id": ids[0], "text": "from git", "created_at": "2026-10-01T00:00:00Z"})
        self.local("comments", "my-1", {"post_id": ids[0], "text": "mine", "created_at": kit._now_z()})
        self.local("comments", "my-2", {"post_id": ids[1], "text": "mine too", "created_at": kit._now_z()})
        self.live.write(PRE + "comments", "my-2", {"post_id": ids[1], "text": "there already"})
        txt, calls = self.claim(ids)
        self.assertEqual([(c["action"], c.get("doc_id")) for c in calls],
                         [("batch", None), ("set", "my-1"), ("set", "my-2")], txt)
        self.assertEqual(sorted(w["doc_id"] for w in calls[0]["writes"]), ids)
        self.assertEqual(self.run_calls(calls), [True, True, False])
        self.assertEqual([self.live_post(p)[0] for p in ids], [2, 2])
        self.assertNotIn(PRE + "comments/old-c", self.live.docs)
        self.assertIn("nothing to send", kit.artifact_posts(ids, url=self.url, token=TOKEN)[0])

    # ---- I4: the Artifact's limits
    def test_I4_thirty_one_unknown_posts_two_reads_and_sixty_writes_two_batches(self):
        """I4: 31 unknown posts: 2 queries (30 + 1), never 31; then 31 writes go in 1 batch; 60 known: 2 batches."""
        ids = self.seed(31, read=False)
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls], ["query", "query"], txt)
        self.assertEqual([len(c["query"]["where"][0][2]) for c in calls], [30, 1])
        self.assertEqual(self.run_calls(calls), [True, True])
        r = kit.claim_many(ids, url=self.url, token=TOKEN)
        calls = self.printed(r["post_calls"])
        self.assertEqual([c["action"] for c in calls], ["batch"])
        self.assertEqual(len(calls[0]["writes"]), 31)

    def test_stress_I4_fifty_one_writes_are_a_batch_of_fifty_and_one_update(self):
        """I4 stress: exactly at the limits: 30 stamps in one read; 51 writes: one batch of 50 and one plain update."""
        self.assertEqual(len(kit.read_calls_for([("p%d" % i, {"created_at": "c%d" % i}) for i in range(30)])), 1)
        calls = [{"action": "update", "url": "u", "collection": PRE + "posts", "doc_id": "p%d" % i, "file_path": "f",
                  "if_version": 1} for i in range(51)]
        out = kit.batch_calls(calls)
        self.assertEqual([c["action"] for c in out], ["batch", "update"])
        self.assertEqual(len(out[0]["writes"]), 50)
        self.assertEqual(kit.batch_calls(calls[:1]), calls[:1])

    # ---- I5: a refused batch
    def test_I5_refused_batch_rereads_in_one_read_and_lands_keeping_their_field(self):
        """I5: another session wrote one post since the read: the whole batch is refused (nothing written); the next
        `artifact post` re-reads them in one read, and the retry lands with their field kept."""
        ids = self.seed(4)
        self.live.write(PRE + "posts", ids[2], {"lead": "theirs"}, merge=True)           # v2 there
        _, calls = self.claim(ids)
        self.assertEqual(self.run_calls(calls), [False])
        self.assertEqual([self.live_post(p)[0] for p in ids], [1, 1, 2, 1])               # nothing written
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls], ["query"], txt)
        self.assertEqual(self.run_calls(calls), [True])
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls], ["batch"], txt)
        self.assertEqual(self.run_calls(calls), [True])
        d = self.live_post(ids[2])[1]
        self.assertEqual((d["lead"], d["orchestrator"]), ("theirs", "session_orch5"))
        self.assertEqual(len(self.calls), 3)             # batch refused, 1 read, 1 batch

    def test_stress_I5_refused_again_after_the_reread_stops_and_the_comment_still_lands(self):
        """I5 stress: a post refused again after the re-read stops with why (nothing sent for it, no loop); the
        comment made here under the other post lands on the first try, the refused batch never holds it back."""
        ids = self.seed(2)
        self.local("comments", "my-1", {"post_id": ids[0], "text": "mine", "created_at": kit._now_z()})
        self.live.write(PRE + "posts", ids[1], {"lead": "theirs"}, merge=True)
        _, calls = self.claim(ids)
        self.assertEqual([c["action"] for c in calls], ["batch", "set"])
        self.assertEqual(self.run_calls(calls), [False, True])
        self.assertIn(PRE + "comments/my-1", self.live.docs)
        _, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)                     # the re-read
        self.assertEqual([c["action"] for c in calls], ["query"])
        self.run_calls(calls)
        self.live.write(PRE + "posts", ids[1], {"lead": "theirs again"}, merge=True)       # and again, meanwhile
        _, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual(self.run_calls(calls), [False])
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertIn("REFUSED TWICE: post %s" % ids[1], txt)
        self.assertNotIn(ids[1], json.dumps(calls))

    # ---- I6: his goal on the real board (this repo's board, from its git copy)
    def real_posts(self):
        posts, _ = kit._load_board_docs(kit.mirror_dir(argparse.Namespace(mirror=None)))
        posts = {k: v for k, v in (posts or {}).items() if isinstance(v, dict) and not k.startswith("_")}
        self.assertTrue(posts, "this repo's board copy (board-mirror) is here")
        return posts

    def put_real(self, posts):
        for pid, d in posts.items():
            self.live.write(PRE + "posts", pid, dict(d))
            self.local("posts", pid, dict(d))

    def test_I6_goal_real_board_claim_all_running_is_one_read_and_one_batch(self):
        """I6 [goal] (asked orch5-owner-cb1-20261204): the real board's running steps (as the git copy has them),
        claimed with --all-running in a container that has not read them: 1 read, then 1 batch, every post written."""
        real = self.real_posts()
        # RED-CB1: a running step is in progress, not removed from the board and not held (the real board removed
        # and held red-board-to-... at 13:18 with its status left "in progress": the expectation must skip it too)
        running = sorted(k for k, v in real.items() if kit.step_state(v) == "running" and not v.get("removed")
                         and not v.get("held"))
        self.assertGreaterEqual(len(running), 2, "the real board has several running steps")
        self.put_real(real)
        got = kit.running_posts(self.url, TOKEN)
        self.assertEqual(got, running)
        txt, calls = self.claim(got)
        self.assertEqual([c["action"] for c in calls], ["query"] * -(-len({real[k].get("created_at") for k in running}) // 30), txt)
        self.assertEqual(self.run_calls(calls), [True] * len(calls))
        txt, calls2 = kit.artifact_posts(got, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls2], ["batch"], txt)
        self.assertEqual(self.run_calls(calls2), [True])
        for pid in running:
            self.assertEqual(self.live_post(pid)[1]["orchestrator"], "session_orch5")

    def test_stress_I6_every_real_post_at_once_takes_reads_of_30_and_batches_of_50(self):
        """I6 stress: every post of the real board at once (far over 30 and 50): ceil(n/30) reads, ceil(n/50) batches,
        never one call per post; the live board's `in` limit is never exceeded."""
        real = self.real_posts()
        ids = sorted(real)
        self.put_real(real)
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        stamps = {real[k].get("created_at") for k in ids if real[k].get("created_at")}
        nostamp = [k for k in ids if not real[k].get("created_at")]
        self.assertEqual(sum(c["action"] == "query" for c in calls), -(-len(stamps) // 30), txt[:500])
        self.assertEqual(sum(c["action"] == "get" for c in calls), len(nostamp))
        self.assertEqual(self.run_calls(calls), [True] * len(calls))
        for pid in ids:
            self.local("posts", pid, dict(self.local_get("posts", pid), lead="claimed", updated_at="2026-12-05T00:00:00Z"))
        txt, calls = kit.artifact_posts(ids, url=self.url, token=TOKEN)
        self.assertEqual([c["action"] for c in calls], ["batch"] * (len(ids) // 50) + (["update"] if len(ids) % 50 == 1 else
                         ["batch"] if len(ids) % 50 else []), txt[:500])
        self.assertEqual(self.run_calls(calls), [True] * len(calls))
        self.assertTrue(all(self.live_post(p)[1]["lead"] == "claimed" for p in ids))


    # ---- RED-CB1: what turned this suite red on main (a removed, held post whose status still said in progress)
    def all_running(self, posts):
        for pid, d in posts.items():
            self.local("posts", pid, d)
        return kit.running_posts(self.url, TOKEN)

    def test_I1_removed_in_progress_post_is_not_running(self):
        """I1: a post removed from the board while its status still says in progress is never a running step."""
        got = self.all_running({"a-live": step(1), "b-gone": step(2, removed=True)})
        self.assertEqual(got, ["a-live"])

    def test_stress_I1_removed_and_held_mix_on_the_real_board_shape(self):
        """I1 stress: the real red-board-to post's shape (removed, held dict, status "in progress") next to plain
        running steps, a removed done post and a removed string flag: only the plain running steps are taken."""
        held = {"at": "2026-12-04T13:13:29Z", "by": "session_x", "why": "not confirmed on a clean main"}
        got = self.all_running({"r1": step(1), "r2": step(2), "gone-held": step(3, removed=True, held=held),
                                "gone-done": step(4, removed=True, status="done"), "gone-str": step(5, removed="yes")})
        self.assertEqual(got, ["r1", "r2"])

    def test_I2_held_post_written_back_to_in_progress_is_not_claimed(self):
        """I2: a step held by `kit.py hold` (its reason in `held`) whose status was later written back to
        "in progress" is not taken by claim --all-running."""
        held = {"at": "2026-12-04T13:13:29Z", "by": "session_x", "why": "filed by a run on a branch, not on main"}
        got = self.all_running({"run": step(1), "held-but-in-progress": step(2, held=held)})
        self.assertEqual(got, ["run"])

    def test_stress_I2_held_as_text_and_empty_hold(self):
        """I2 stress: a hold written by hand as text counts; an empty hold (no reason, or a released one) does not."""
        got = self.all_running({"held-text": step(1, held="paused by the owner"),
                                "empty-hold": step(2, held={"why": "  "}), "no-hold": step(3, held=None)})
        self.assertEqual(got, ["empty-hold", "no-hold"])

if __name__ == "__main__":
    unittest.main()
