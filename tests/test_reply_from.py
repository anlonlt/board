#!/usr/bin/env python3
"""A reply says who wrote it: `board_cli.py reply` with no --from signs as the post's part when this session owns the
post, never as the orchestrator; a reply to a post that does not exist is refused, naming the post a comment id
belongs to.

2026-12-10: part R2j answered the orchestrator's comment with `reply <comment id> --text ...`. The default `--from
orchestrator` signed it as the orchestrator (so the orchestrator's fresh-read guard refused the part), and the comment
id taken as a post id put the reply under no post at all. The owner: "It's either a you problem, or a board problem -
either way, fix it".
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_m16_orchestrator_errors import Board  # noqa: E402

PART_SESSION = "68719a8f-0000-0000-0000-000000000000"


class ReplyFrom(Board):
    def setUp(self):
        super().setUp()
        self.put("posts", "r2j-x", {"title": "x", "train": "t", "part": "R2j", "column": "info",
                                    "session_id": PART_SESSION})
        self.put("comments", "c-orch", {"post_id": "r2j-x", "from": "orchestrator", "text": "Stop your done.",
                                        "created_at": "2026-12-10T16:22:21Z"})

    def replies(self):
        import json
        docs = json.loads(self.cli("list", "comments", "--limit", "500").stdout)["docs"]
        return [d["data"] for d in docs if str(d["id"]).startswith("reply-")]

    def test_I1_a_part_replying_on_its_own_post_signs_as_the_part(self):
        r = self.cli("reply", "r2j-x", "--reply-to", "c-orch", "--text", "Stopped.",
                     env={"CLAUDE_CODE_SESSION_ID": PART_SESSION})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([(x["post_id"], x["from"]) for x in self.replies()], [("r2j-x", "R2j")])

    def test_stress_I1_a_comment_id_as_the_post_is_refused_and_named(self):
        r = self.cli("reply", "c-orch", "--text", "Stopped.", env={"CLAUDE_CODE_SESSION_ID": PART_SESSION})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("r2j-x", r.stderr)                    # the post the comment is on
        r = self.cli("reply", "no-such-post", "--text", "x", env={"CLAUDE_CODE_SESSION_ID": PART_SESSION})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(self.replies(), [])

    def test_stress_I1_another_session_still_defaults_to_the_orchestrator(self):
        (self.d / ".kit" / "run" / "brief").mkdir(parents=True)        # the orchestrator read the board first
        (self.d / ".kit" / "run" / "brief" / "last").write_text("2026-12-10T00:00:00Z\n")
        r = self.cli("reply", "r2j-x", "--reply-to", "c-orch", "--text", "ok", env={"CLAUDE_CODE_SESSION_ID": "orch-1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x["from"] for x in self.replies()], ["orchestrator"])
        r = self.cli("reply", "r2j-x", "--text", "mine", "--from", "R2j", env={"CLAUDE_CODE_SESSION_ID": "orch-1"})
        self.assertEqual(r.returncode, 0, r.stderr)                     # an explicit --from is kept as given
        self.assertEqual(sorted(x["from"] for x in self.replies()), ["R2j", "orchestrator"])


if __name__ == "__main__":
    unittest.main()
