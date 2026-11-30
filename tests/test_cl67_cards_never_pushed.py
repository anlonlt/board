"""CL67: the orchestrator's push never sends the cards; a batch refused on a card alone goes through without it.

The owner, 2026-11-27: "why do you keep getting failed commands? Do you not learn?" Orchestrator 3 had 5 of 9 board
batches refused (version_mismatch), every time on posts/_dashboard or posts/_trains: `kit.py artifact push` put this
copy's cards in every batch, pinned to the version it last read, while kit-cards and the other sessions rewrote them
live. Now a push never sends a card (kit-cards reads the live copy and writes it with its version in one step), a batch
that still carries one and is refused on it alone is sent again without it, and a refusal on a post re-reads only it.

Each case of the step's intent has its test (test_I<n>_...) and an adversarial variant (test_stress_I<n>_...), against
the fake Artifact of CL72's replay, every call through the guard and the PostToolUse hook.

Run via: python3 -m unittest tests.test_cl67_cards_never_pushed -v
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cl72_one_way as t72  # noqa: E402
from test_handoff import TOKEN, api_req, kit  # noqa: E402

PRE, CALL, guard, kc = t72.PRE, t72.CALL, t72.guard, t72.kc
CARDS = ("_dashboard", "_trains")


def load_tests(loader, tests, pattern):
    """Only this file's cases (the base class's own tests run in test_cl72_one_way)."""
    suite = unittest.TestSuite()
    for name in loader.getTestCaseNames(CardsNeverPushed):
        if name.startswith(("test_I", "test_stress_I")):
            suite.addTest(CardsNeverPushed(name))
    return suite


class CardsNeverPushed(t72.OneWay):
    def calls(self, txt):
        return [json.loads(m) for m in CALL.findall(txt)]

    def doc_ids(self, batch):
        return [w["doc_id"] for w in batch["writes"]]

    def rebuild_cards_here(self):
        """This copy rebuilds both cards (the local server, `kit.py cards`, a launch marking a train row)."""
        for did in CARDS:
            self.local("posts/" + did, {"title": did, "column": "info", "updated_at": self.stamp(),
                                        "rows": [{"key": "a", "note": "rebuilt here %d" % self.t}]})

    def kit_cards_rewrites_live(self):
        """kit-cards (or another orchestrator) rewrites both cards on the live board."""
        for did in CARDS:
            self.someone_else_changes(did)()

    def post_and_comment(self, n):
        pid, cid = "cl67-post-%d" % n, "reply-cl67-%d" % n
        self.local("posts/" + pid, {"title": pid, "column": "doing", "updated_at": self.stamp(), "rows": []})
        self.local("comments/" + cid, {"post_id": pid, "text": "comment %d" % n, "from": "orchestrator",
                                       "created_at": self.stamp()})
        return pid, cid

    def conflict_comments(self):
        here = [r["id"] for r in api_req(self.url, "db/comments", token=TOKEN).get("docs") or []]
        live = [k.rsplit("/", 1)[1] for k in self.live.docs if k.startswith(PRE + "comments/")]
        return [c for c in here + live if c.startswith("conflict")]

    def with_old_push(self):
        """A push as an older kit built it: the cards ride the batch."""
        return mock.patch.object(kit, "_generated_card", lambda coll, did: False)

    # ---- I1: the orchestrator's push sends its posts and comments, never a card
    def test_I1_orchestrator_push_sends_no_card(self):
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        pid, cid = self.post_and_comment(1)
        batch = self.until_batch()
        self.assertEqual(sorted(self.doc_ids(batch)), sorted([pid, cid]))
        for c in CARDS:
            self.assertNotIn(c, self.doc_ids(batch))
        self.make(batch)
        self.sync()
        self.assertIn(PRE + "posts/" + pid, self.live.docs)
        self.assertIn(PRE + "comments/" + cid, self.live.docs)
        for c in CARDS:                                                   # the live cards are kit-cards' alone
            self.assertEqual(self.live.docs[PRE + "posts/" + c][1]["rows"][0]["note"], "live")

    def test_stress_I1_two_pushes_race_a_card_rewrite(self):
        """Done 3: two pushes, each racing a kit-cards rewrite of both cards (and a rebuild here), both commit their
        posts and comments; no batch is refused; no card conflict comment is made."""
        self.seed()
        self.sync()
        sent = []
        for n in (1, 2):
            self.rebuild_cards_here()
            sent.append(self.post_and_comment(n))
            self.sync(before_batch=self.kit_cards_rewrites_live)
        self.assertEqual(self.batch_refusals, 0)
        self.assertEqual(self.refused, [], "the guard refused a call the kit printed")
        for pid, cid in sent:
            self.assertIn(PRE + "posts/" + pid, self.live.docs)
            self.assertEqual(self.live.docs[PRE + "comments/" + cid][1]["post_id"], pid)
        self.assertEqual(self.conflict_comments(), [])
        for c in CARDS:
            self.assertEqual(self.live.docs[PRE + "posts/" + c][1].get("owner_note"), "written live meanwhile")
        self.assertEqual(kit.artifact_unsent(url=self.url, token=TOKEN)["changed"], 0)

    # ---- I2: a batch refused on a card alone goes again without it, no re-read
    def test_I2_card_only_refusal_drops_the_card_and_sends_the_rest(self):
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        pid, cid = self.post_and_comment(1)
        with self.with_old_push():
            batch = self.until_batch()
        self.assertIn("_dashboard", self.doc_ids(batch))
        self.someone_else_changes("_dashboard")()
        resp = self.make(batch)
        self.assertIn("_dashboard", resp)                                  # refused, naming the card
        txt, done = kit.artifact_sync(url=self.url, token=TOKEN)
        self.assertFalse(done, txt)
        self.assertIn("posts/_dashboard", txt)                              # named
        calls = self.calls(txt)
        self.assertEqual([c["action"] for c in calls], ["batch"])           # no get, no pin
        self.assertEqual(sorted(self.doc_ids(calls[0])), sorted([pid, cid]))
        self.assertIn("Batch applied", self.make(calls[0]))
        self.assertEqual(self.refused, [])
        txt, done = kit.artifact_sync(url=self.url, token=TOKEN)
        self.assertTrue(done, txt)
        self.assertIn(PRE + "posts/" + pid, self.live.docs)
        self.assertEqual(self.live.docs[PRE + "posts/_dashboard"][1].get("owner_note"), "written live meanwhile")
        self.assertEqual(self.live.docs[PRE + "posts/_trains"][1]["rows"][0]["note"], "live")   # dropped too

    def test_stress_I2_a_batch_of_cards_only_ends_in_sync_without_a_write(self):
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        with self.with_old_push():
            batch = self.until_batch()
        self.assertEqual(sorted(self.doc_ids(batch)), sorted(CARDS))
        self.kit_cards_rewrites_live()
        self.make(batch)
        txt, done = kit.artifact_sync(url=self.url, token=TOKEN)
        self.assertTrue(done, txt)
        self.assertEqual(self.calls(txt), [])
        self.assertIn("posts/_dashboard", txt)
        self.assertIn("posts/_trains", txt)
        for c in CARDS:
            self.assertEqual(self.live.docs[PRE + "posts/" + c][1].get("owner_note"), "written live meanwhile")
        self.assertEqual(self.conflict_comments(), [])

    # ---- I3: a refusal on a post re-reads only that post
    def test_I3_post_refusal_rereads_only_the_refused_post(self):
        self.seed()
        self.sync()
        self.local("posts/seed-1", {"title": "seed 1", "column": "doing", "updated_at": self.stamp(), "note": "here"})
        self.local("posts/seed-2", {"title": "seed 2", "column": "doing", "updated_at": self.stamp(), "note": "here"})
        batch = self.until_batch()
        self.someone_else_changes("seed-1")()
        self.assertIn("seed-1", self.make(batch))
        txt, done = kit.artifact_sync(url=self.url, token=TOKEN)
        self.assertFalse(done, txt)
        self.assertEqual([(c["action"], c["doc_id"]) for c in self.calls(txt)], [("get", "seed-1")])
        for c in self.calls(txt):
            self.make(c)
        self.sync()
        live1 = self.live.docs[PRE + "posts/seed-1"][1]
        self.assertEqual((live1.get("note"), live1.get("owner_note")), ("here", "written live meanwhile"))
        self.assertEqual(self.live.docs[PRE + "posts/seed-2"][1].get("note"), "here")

    def test_stress_I3_a_refusal_naming_nothing_rereads_every_post_but_no_card(self):
        """The reply never reached the hook (a tool error): nothing named, so every post of the batch is re-read;
        a card in it (an older kit's batch) is dropped, not re-read."""
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        self.local("posts/seed-1", {"title": "seed 1", "column": "doing", "updated_at": self.stamp(), "note": "here"})
        self.local("posts/seed-2", {"title": "seed 2", "column": "doing", "updated_at": self.stamp(), "note": "here"})
        with self.with_old_push():
            batch = self.until_batch()
        self.assertIsNone(guard.board_verdict(batch, str(self.proj), True))
        self.someone_else_changes("seed-2")()
        self.live.call(batch)                                              # refused; the hook never saw it
        txt, done = kit.artifact_sync(url=self.url, token=TOKEN)
        self.assertFalse(done, txt)
        self.assertEqual(sorted((c["action"], c["doc_id"]) for c in self.calls(txt)),
                         [("get", "seed-1"), ("get", "seed-2")])
        for c in self.calls(txt):
            self.make(c)
        self.sync()
        self.assertEqual(self.live.docs[PRE + "posts/seed-2"][1].get("owner_note"), "written live meanwhile")
        for c in CARDS:
            self.assertEqual(self.live.docs[PRE + "posts/" + c][1]["rows"][0]["note"], "live")

    def test_stress_I3_a_newer_version_an_older_read_named_is_merged_before_sending(self):
        """The orchestrator, 2026-11-30: posts/_files pinned at 13 forever: a read in an earlier sync named 14 (seen.json),
        the state kept 13, and each batch went out stale. Now the push re-reads it first: no refused batch."""
        self.seed()
        self.sync()
        self.someone_else_changes("seed-1")()                               # live moves to v2
        get = {"action": "get", "url": t72.URL, "collection": PRE + "posts", "doc_id": "seed-1",
               "out_dir": str(self.art / "in")}
        kc.seen_record(str(self.art), get, self.live.call(get))             # an older read named v2 (state keeps v1)
        import time
        time.sleep(1.2)
        self.local("posts/seed-1", {"title": "seed 1", "updated_at": self.stamp(), "note": "here"})
        self.sync()
        self.assertEqual(self.batch_refusals, 0)
        live1 = self.live.docs[PRE + "posts/seed-1"][1]
        self.assertEqual((live1.get("note"), live1.get("owner_note")), ("here", "written live meanwhile"))

    def test_stress_I3_a_lost_refusal_then_another_kit_command_still_rereads(self):
        """The orchestrator, 2026-11-30: kit_docs ledger.md pinned 14 while live was 19, the batch refused, the reply
        lost (a tool error), another kit command rebuilt the batches: sync reprinted 14 with no re-read. Now the
        documents of a batch whose reply never came back committed are re-read before the next one."""
        self.seed()
        self.sync()
        self.local("posts/seed-1", {"title": "seed 1", "updated_at": self.stamp(), "note": "here"})
        batch = self.until_batch()
        self.someone_else_changes("seed-1")()
        self.assertIsNone(guard.board_verdict(batch, str(self.proj), True))
        self.live.call(batch)                                              # refused; no hook saw it
        kc.ledger_record(str(self.art), [], "artifact push", url=t72.URL, step="batch")   # another kit command
        txt, done = kit.artifact_sync(url=self.url, token=TOKEN)
        self.assertFalse(done, txt)
        self.assertEqual([(c["action"], c.get("doc_id")) for c in self.calls(txt)], [("get", "seed-1")])
        for c in self.calls(txt):
            self.make(c)
        self.sync()
        self.assertEqual(self.batch_refusals, 0)
        live1 = self.live.docs[PRE + "posts/seed-1"][1]
        self.assertEqual((live1.get("note"), live1.get("owner_note")), ("here", "written live meanwhile"))

    # ---- I4: a card rebuild is never unsent (Stop and status never ask to send it)
    def test_I4_a_card_rebuild_alone_is_never_unsent(self):
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        self.assertEqual(kit.artifact_unsent(url=self.url, token=TOKEN)["changed"], 0)
        n = len(self.seq)
        self.sync()                                                         # a pull, then in sync: no batch at all
        self.assertEqual([s for s in self.seq[n:] if s[0] == "ArtifactData batch"], [])

    def test_stress_I4_cards_and_a_post_count_one_unsent(self):
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        self.local("posts/seed-3", {"title": "seed 3", "column": "doing", "updated_at": self.stamp()})
        self.assertEqual(kit.artifact_unsent(url=self.url, token=TOKEN)["changed"], 1)

    # ---- I6 (asked by the owner, 2026-11-30, orch-web-cl67-scope-0101, piece 5): the Stop asks for a sync only at a milestone
    def milestones(self):
        return kit.artifact_unsent(url=self.url, token=TOKEN)["milestones"]

    def test_I6_stop_waits_only_at_a_milestone(self):
        self.seed()
        self.sync()
        self.local("posts/seed-1", {"title": "seed 1", "updated_at": self.stamp(), "body": "a form line"})
        r = kit.artifact_unsent(url=self.url, token=TOKEN)
        self.assertEqual((r["changed"], r["milestones"]), (1, []))           # a body edit: the next sync takes it
        self.local("posts/seed-1", {"title": "seed 1", "column": "done", "status": "review", "updated_at": self.stamp()})
        self.assertEqual(self.milestones(), ["posts/seed-1"])                # a Done: the stop asks for it
        self.local("comments/reply-cl67-q", {"post_id": "seed-1", "text": "answer", "created_at": self.stamp()})
        self.assertEqual(self.milestones(), ["comments/reply-cl67-q", "posts/seed-1"])
        self.sync()
        self.assertEqual(self.milestones(), [])

    def test_stress_I6_a_card_an_activity_line_or_a_piece_is_never_a_milestone_a_new_post_is(self):
        self.seed()
        self.sync()
        self.rebuild_cards_here()
        self.local("activity/seed-2", {"what": "running the tests", "at": self.stamp()})
        self.local("posts/seed-2", {"title": "seed 2", "updated_at": self.stamp(), "pieces": [{"n": 1, "status": "done"}]})
        self.assertEqual(self.milestones(), [])
        self.local("posts/q-new", {"title": "a question", "column": "question", "updated_at": self.stamp()})
        self.assertEqual(self.milestones(), ["posts/q-new"])
        self.local("posts/seed-3", {"title": "seed 3", "updated_at": self.stamp(), "session_id": "session_01NEW"})
        self.assertEqual(self.milestones(), ["posts/q-new", "posts/seed-3"])  # a launch

    # ---- I7 (asked, piece 6): a sync that changes one post makes 3 ArtifactData calls or fewer
    def calls_in_one_sync(self):
        n = len(self.seq)
        self.sync()
        return [x[3] for x in self.seq[n:] if x[0].startswith("ArtifactData")]

    def test_I7_a_one_post_sync_makes_three_calls_or_fewer(self):
        self.seed()
        self.sync()
        self.local("posts/seed-4", {"title": "seed 4", "column": "doing", "updated_at": self.stamp()})
        made = self.calls_in_one_sync()
        self.assertLessEqual(len(made), 3, made)
        self.assertFalse(any("kit_docs" in c for c in made), made)
        self.assertEqual(self.live.docs[PRE + "posts/seed-4"][1]["column"], "doing")

    def test_stress_I7_a_kit_doc_to_send_reads_the_files_map_again(self):
        self.seed()
        self.sync()
        self.local("posts/seed-5", {"title": "seed 5", "column": "doing", "updated_at": self.stamp(),
                                    "body": "see `docs/DESIGN-PRINCIPLES.md`"})
        made = self.calls_in_one_sync()
        self.assertTrue(any("kit_docs _index" in c for c in made), made)     # the doc's live version is read first


if __name__ == "__main__":
    unittest.main()
