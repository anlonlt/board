#!/usr/bin/env python3
"""G2F-CL72: a hand-written write that completes a step is refused by the guard, for every session but the owner.

G2 fed the real guard a hand-made `update` {status complete, column done} on another session's post (cl11) and it
passed; a subagent's gate let the Done lane through too. The kit's own writes (a file it wrote under
.kit/run/artifact/out) still pass."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "kit" / "hooks"
sys.path.insert(0, str(HOOKS))
import kit_orchestrator_guard as guard  # noqa: E402

URL = "https://claude.ai/artifact/test"
PRE = "repos/board/"
OTHER = "cl11-one-board-token-per-machine-kept-across"
MINE = "g2f-cl72-mine"


class HandCompletion(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="g2f-cl72-")
        os.makedirs(os.path.join(self.root, ".kit", "board_data"))
        os.makedirs(os.path.join(self.root, ".kit", "run", "artifact", "out", "posts"))
        c = sqlite3.connect(os.path.join(self.root, ".kit", "board_data", "board.db"))
        c.execute("CREATE TABLE docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,"
                  " data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
        for did, d in ((OTHER, {"train": "cli", "part": "CL11", "status": "in progress", "column": "todo",
                                "session_id": "c3fc13df-other"}),
                       (MINE, {"train": "board-data", "part": "G2F-CL72", "status": "in progress", "session_id": "me"}),
                       ("q-a-question", {"kind": "question", "title": "which?", "column": "question"}),
                       ("cl1-cli-agnostic-install", {"title": "an old note, no train"})):
            c.execute("insert into docs values ('posts', ?, 1, ?, '2026-12-01')", (did, json.dumps(d)))
        c.commit()
        c.close()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def v(self, ti):
        return guard.board_verdict(dict({"url": URL}, **ti), self.root, False)

    def hook(self, ti, subagent=False, role=None):
        data = {"hook_event_name": "PreToolUse", "tool_name": "ArtifactData", "tool_input": dict({"url": URL}, **ti),
                "cwd": self.root, "session_id": "g2f-test"}
        if subagent:
            data["agent_id"] = "sub-1"
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        env.pop("KIT_ROLE", None)
        if role:
            env["KIT_ROLE"] = role
        return subprocess.run([sys.executable, "-I", str(HOOKS / "kit_orchestrator_guard.py")], input=json.dumps(data),
                              capture_output=True, text=True, env=env, timeout=60)

    def out_file(self, name, d, where=None):
        fp = os.path.join(where or os.path.join(self.root, ".kit", "run", "artifact", "out", "posts"), name + ".json")
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with open(fp, "w") as fh:
            json.dump(d, fh)
        return fp

    # I1: the G2 write itself, refused for every role but the owner
    def test_I1_hand_complete_on_another_sessions_step_is_refused(self):
        """I1: G2's exact write, {status complete, column done} on another session's step post, is refused, and the
        reason names the kit's way."""
        why = self.v({"action": "update", "collection": PRE + "posts", "doc_id": OTHER,
                      "data": {"status": "complete", "column": "done"}, "if_version": 1})
        self.assertIsNotNone(why)
        self.assertIn("completes a step", why)
        self.assertIn("kit.py done", why)
        self.assertIn("c3fc13df", why)

    def test_stress_I1_through_the_real_hook_every_role_but_the_owner(self):
        """I1 stress: through the hook process (exit 2), for a part, the orchestrator role, no role, the Done lane alone
        and status 'done' alone; the owner's own session passes."""
        for role in (None, "part", "orchestrator", "board-clerk"):
            for data in ({"status": "complete", "column": "done"}, {"column": "done"}, {"status": "Done"}):
                r = self.hook({"action": "update", "collection": PRE + "posts", "doc_id": OTHER, "data": data,
                               "if_version": 1}, role=role)
                self.assertEqual(r.returncode, 2, (role, data, r.stderr))
                self.assertIn("completes a step", r.stderr)
        r = self.hook({"action": "update", "collection": PRE + "posts", "doc_id": OTHER,
                       "data": {"status": "complete"}, "if_version": 1}, role="owner")
        self.assertEqual(r.returncode, 0, r.stderr)

    # I2: the same completion by other routes, and a subagent
    def test_I2_batch_and_outside_file_and_subagent_are_refused(self):
        """I2: the completion inside a batch entry, or in a JSON file outside the kit's out folder, is refused; a
        subagent is refused the G2 write (its old gate let the Done lane through)."""
        why = self.v({"action": "batch", "writes": [
            {"op": "update", "collection": PRE + "comments", "doc_id": "c1", "data": {"text": "hi"}},
            {"op": "update", "collection": PRE + "posts", "doc_id": OTHER, "data": {"column": "done"}, "if_version": 2}]})
        self.assertIn("completes a step", why or "")
        fp = self.out_file(OTHER, {"status": "complete"}, where=os.path.join(self.root, "elsewhere"))
        why = self.v({"action": "update", "collection": PRE + "posts", "doc_id": OTHER, "file_path": fp, "if_version": 1})
        self.assertIn("completes a step", why or "")
        r = self.hook({"action": "update", "collection": PRE + "posts", "doc_id": OTHER,
                       "data": {"status": "complete", "column": "done"}, "if_version": 1}, subagent=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("completes a step", r.stderr)

    def test_stress_I2_str_replace_unknown_post_and_posts_collection_without_repo(self):
        """I2 stress: a str_replace of status to 'complete', a set on a post the local copy does not know, and the bare
        `posts` collection (a computer's board) are refused alike."""
        why = self.v({"action": "str_replace", "collection": PRE + "posts", "doc_id": OTHER, "field": "status",
                      "old_str": "in progress", "new_str": "complete", "if_version": 1})
        self.assertIn("completes a step", why or "")
        why = self.v({"action": "set", "collection": PRE + "posts", "doc_id": "zz-unknown",
                      "data": {"title": "x", "status": "complete"}})
        self.assertIn("completes a step", why or "")
        why = self.v({"action": "update", "collection": "posts", "doc_id": OTHER, "data": {"status": "completed"},
                      "if_version": 1})
        self.assertIn("completes a step", why or "")

    def test_stress_I2_relabelling_a_step_a_question_does_not_close_it(self):
        """I2 stress (review CR-train-board-data-12-g2f): {status complete, kind question} on a step post the local copy
        knows is still refused, as is {kind issue, column done}; a new post written as a question still passes."""
        for data in ({"status": "complete", "kind": "question"}, {"kind": "issue", "column": "done"}):
            why = self.v({"action": "update", "collection": PRE + "posts", "doc_id": OTHER, "data": data, "if_version": 1})
            self.assertIn("completes a step", why or "", data)
        self.assertIsNone(self.v({"action": "set", "collection": PRE + "posts", "doc_id": "q-brand-new",
                                  "data": {"kind": "question", "status": "done"}}))

    # I3: what the kit prints, and what completes nothing, still passes
    def test_I3_kit_printed_writes_and_plain_notes_pass(self):
        """I3: `kit.py artifact post`'s update (file under .kit/run/artifact/out, status complete included) passes; a
        hand note that completes nothing passes; a question closed, a post with no step, a `_` card pass."""
        fp = self.out_file(MINE, {"status": "complete", "column": "done", "proof": {"key": "k"}})
        self.assertIsNone(self.v({"action": "update", "collection": PRE + "posts", "doc_id": MINE, "file_path": fp,
                                  "if_version": 3}))
        self.assertIsNone(self.v({"action": "update", "collection": PRE + "posts", "doc_id": OTHER,
                                  "data": {"note": "seen"}, "if_version": 1}))
        self.assertIsNone(self.v({"action": "update", "collection": PRE + "posts", "doc_id": "q-a-question",
                                  "data": {"column": "done", "status": "done"}, "if_version": 1}))
        self.assertIsNone(self.v({"action": "update", "collection": PRE + "posts", "doc_id": "cl1-cli-agnostic-install",
                                  "data": {"status": "done"}, "if_version": 1}))
        self.assertIsNone(self.v({"action": "set", "collection": PRE + "posts", "doc_id": "_dashboard",
                                  "data": {"status": "done"}, "if_version": 1}))
        self.assertIsNone(self.v({"action": "set", "collection": PRE + "comments", "doc_id": "c",
                                  "data": {"text": "done", "status": "done"}}))

    def test_stress_I3_the_real_hook_passes_kit_calls_and_a_new_question(self):
        """I3 stress: through the hook, the kit's file passes, a new question post closed at birth passes, and the
        G2 bounded reads pass."""
        fp = self.out_file(MINE, {"status": "complete"})
        r = self.hook({"action": "update", "collection": PRE + "posts", "doc_id": MINE, "file_path": fp, "if_version": 3})
        self.assertEqual(r.returncode, 0, r.stderr)
        # the kit's folder is what lets it through: the very same document, written inline by hand, is refused
        r = self.hook({"action": "update", "collection": PRE + "posts", "doc_id": MINE, "data": {"status": "complete"},
                       "if_version": 3})
        self.assertEqual(r.returncode, 2, r.stderr)
        r = self.hook({"action": "set", "collection": PRE + "posts", "doc_id": "q-new",
                       "data": {"kind": "question", "column": "done"}})
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.hook({"action": "query", "collection": PRE + "posts", "out_dir": "/tmp/x",
                       "query": {"where": [["updated_at", ">", "2000"]], "limit": 1000}})
        self.assertEqual(r.returncode, 0, r.stderr)

    # I4: proof by hand
    def test_I4_hand_written_proof_is_refused_for_every_session(self):
        """I4: `proof` written by hand on a step post is refused for a part as for the orchestrator."""
        why = self.v({"action": "update", "collection": PRE + "posts", "doc_id": MINE,
                      "data": {"proof": {"key": "forged"}}, "if_version": 3})
        self.assertIn("`proof`", why or "")

    def test_stress_I4_proof_on_own_post_through_the_hook_and_str_replace(self):
        """I4 stress: on the session's own post, through the hook, and by a str_replace of the proof field."""
        r = self.hook({"action": "update", "collection": PRE + "posts", "doc_id": MINE,
                       "data": {"proof": {"key": "x"}}, "if_version": 3}, role="part")
        self.assertEqual(r.returncode, 2, r.stderr)
        why = self.v({"action": "str_replace", "collection": PRE + "posts", "doc_id": MINE, "field": "proof",
                      "old_str": "a", "new_str": "b", "if_version": 3})
        self.assertIn("`proof`", why or "")


if __name__ == "__main__":
    unittest.main()
