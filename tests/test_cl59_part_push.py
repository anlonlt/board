"""CL59 on today's main: a part sends only its own post (and the comments it made under it).

The owner, 2026-11-27 (CL17's session): "How did it have so many failed commands? Was it stupid?" CL17 pulled only its
own post, then `artifact push` diffed the whole local copy against that partial pull and built 330 unpinned writes.
CL59's fix (commit 37f55ab8: `artifact push --post`, a partial pull's read scope) never reached main, and CL91 removed the
pull/load/push layer it patched. What CL59 promised is rewritten here on what replaced that layer, `kit.py artifact
post <id>`: with the same 330 other documents changed in the local copy, a part's post prints only its own writes, and
each of them passes OW1's refusal of foreign writes. (OW1, 2026-12-05.)

Run via: python3 -m unittest tests.test_cl59_part_push -v
"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cl91_no_sync_layer as t91  # noqa: E402
from test_handoff import TOKEN, api_req, kit  # noqa: E402

PID = t91.PID
SEEDED = 330                       # CL17's count: the documents the old push sent without having read them


class PartPush(t91.Session):
    def cl17(self):
        """CL17's copy: its post read from the Artifact; then 330 other posts change in the local copy (a git seed, a
        kit command run over the whole board), and the part edits its post and writes two comments under it."""
        self.started(t91.POST)
        for i in range(SEEDED):
            self.local("posts", "old-%03d" % i, {"title": "old %d" % i, "updated_at": "2026-11-20T00:00:00Z"})
        self.local("posts", PID, dict(self.local_get("posts", PID), lead="CL17's result", updated_at="2026-11-30T04:00:00Z"))
        for c in ("c1", "c2"):
            self.local("comments", c, {"post_id": PID, "text": "mine " + c, "created_at": kit._now_z()})
        self.local("comments", "c-other", {"post_id": "old-001", "text": "under another post", "created_at": kit._now_z()})

    def test_part_post_sends_only_its_post_and_its_comments(self):
        """CL59: 330 changed documents here, 3 writes printed: the post (pinned) and the two comments under it."""
        self.cl17()
        txt, calls = kit.artifact_post(PID, url=self.url, token=TOKEN)
        self.assertEqual(sorted((c["action"], c["doc_id"]) for c in calls),
                         [("set", "c1"), ("set", "c2"), ("update", PID)], txt)
        self.assertEqual([c.get("if_version") for c in calls if c["doc_id"] == PID], [1])
        for c in calls:
            self.assertTrue(c["collection"].endswith(("posts", "comments")))
            self.assertNotIn("old-", c["doc_id"])

    def test_stress_every_printed_write_passes_the_own_post_guard_and_lands(self):
        """CL59 stress: each printed call goes through the real guard, OW1's refusal included, and lands; no other
        document of the live board was written."""
        self.cl17()
        guard = t91.guard
        txt, ok, calls = self.post()
        self.assertTrue(calls and all(ok), txt)
        for c in calls:
            self.assertIsNone(guard.foreign_artifact_write(c, str(self.proj), PID), c)
        written = {k for k, (v, _) in self.live.docs.items() if v > 0}
        self.assertEqual(written, {t91.PRE + "posts/" + PID, t91.PRE + "comments/c1", t91.PRE + "comments/c2"})
        self.assertIn("nothing to send", self.post()[0])


class OwnFields(t91.Session):
    """OW1, the owner (2026-12-05, through the orchestrator at 07:36): "artifact post sends only fields this session
    changed, not every field differing from an old copy". The board's changes log now records the fields of each
    write; a post's write carries only the fields its own session (or the kit's facts, kit-landed) wrote."""

    ME, ORCH = "cse_part_ow1", "cse_orch_ow1"

    def setUp(self):
        super().setUp()
        old = os.environ.get("KIT_ACTOR")
        os.environ["KIT_ACTOR"] = self.ME
        self.addCleanup(lambda: os.environ.pop("KIT_ACTOR", None) if old is None else os.environ.__setitem__("KIT_ACTOR", old))
        self.started(dict(t91.POST, claimed_by="orch-1", note="old"))

    def by(self, actor, fields):
        api_req(self.url, "db/batch", {"writes": [{"op": "update", "collection": "posts", "doc_id": PID, "data": fields}],
                                       "sync": True}, TOKEN, actor=actor)

    def sent(self):
        txt, calls = kit.artifact_post(PID, url=self.url, token=TOKEN)
        mine = [c for c in calls if c["doc_id"] == PID]
        self.assertEqual(len(mine), 1, txt)
        return json.loads(Path(mine[0]["file_path"]).read_text())

    def test_I7_only_the_fields_this_session_wrote_are_sent(self):
        """I7: the orchestrator's fields that came into the local copy (a claim, a loop decision, its status) are not
        sent back by the part; the part's own lead is."""
        self.by(self.ORCH, {"claimed_by": "orch-2", "loop": {"decision": "continue"}, "status": "held"})
        self.by(self.ME, {"lead": "my result"})
        self.assertEqual(set(self.sent()), {"lead", "updated_at"})

    def test_stress_I7_a_field_removed_elsewhere_is_not_deleted_and_kit_facts_go(self):
        """I7 stress: a field another session removed is not sent as a delete; the kit's status fact on the part's own
        post (kit-landed) goes with the part's fields; a field the part wrote and put back is not sent."""
        api_req(self.url, "db/batch", {"writes": [{"op": "set", "collection": "posts", "doc_id": PID,
                                                   "data": {k: v for k, v in self.local_get("posts", PID).items()
                                                            if k != "note"}}], "sync": True}, TOKEN, actor=self.ORCH)
        self.by("kit-landed", {"landed": "1234abcd"})
        self.by(self.ME, {"title": "changed"})
        self.by(self.ME, {"title": t91.POST["title"]})
        sent = self.sent()
        self.assertNotIn("note", sent)
        self.assertEqual(sent.get("landed"), "1234abcd")
        self.assertNotIn("title", sent)

    def test_stress_I7_nothing_of_mine_changed_sends_nothing(self):
        """I7 stress: when only others changed the post here, the part's post sends no write at all."""
        self.by(self.ORCH, {"claimed_by": "orch-3"})
        txt, calls = kit.artifact_post(PID, url=self.url, token=TOKEN)
        self.assertEqual([c for c in calls if c["doc_id"] == PID], [], txt)


if __name__ == "__main__":
    unittest.main()
