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
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cl91_no_sync_layer as t91  # noqa: E402
from test_handoff import TOKEN, kit  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
