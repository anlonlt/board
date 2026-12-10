"""H3: the hand-over note, said once.

The owner, 2026-12-10: "a function where an orchestrator can hand over by writing only what isn't in resume and
wouldn't be fixed by updating the board, so that it would be printed by the resume function automatically into the
next orchestrator's context once, then forgotten from resume until it hands over itself, and does the same routine".

`kit.py handover-mark --note-file F` keeps the outgoing orchestrator's note in its hand-over record
(`_orchestrator.handover_from`: note, note_from, note_at). The successor's resume prints it at the top under one
heading; its `kit.py start` prints it once more and marks it read (note_read_by, note_read_at): resume writes nothing
(P3.2c). handover.py passes `<memory>/state/orchestrator.md` as the note when it holds anything, then empties it.

Run via: python3 -m unittest tests.test_h3_handover_note -v
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN  # noqa: E402
from test_launch import TRAINS, Base, api_req, make_repo  # noqa: E402
from test_cl49_orchestrator_owner import as_session  # noqa: E402

OLD = {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_0rch8"}
NEW = {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_0rch9"}
OLD_ID, NEW_ID = "session_0rch8", "session_0rch9"
NOTE = "A web clone is shallow: `git fetch --unshallow origin` before trusting a red."
HEADING = "## The hand-over note from"


class Note(Base):
    def seed(self):
        repo = make_repo(self.tmp / "repo", {"project": "Board", "board_url": "http://127.0.0.1:8765", "kit": {"runtime": "local"}})
        self.local("posts/_trains", TRAINS)
        self.local("posts/_orchestrator", {"title": "Ask the orchestrator", "column": "info", "session_id": OLD_ID})
        return self.kit_in(repo)

    def board(self):
        r = api_req(self.url, "db/posts?limit=500", token=TOKEN)
        return {d["id"]: d.get("data") or {} for d in r.get("docs") or []}

    def hand_over(self, k, note=""):
        with as_session(OLD):
            r = k._sessions.handover_mark("board-orchestrator", url=self.url, token=TOKEN, note=note)
        self.assertTrue(r["ok"], r)
        return r

    def resume(self, k, who=NEW):
        with as_session(who):
            return "\n".join(k._sessions.note_lines(self.board()))

    def start(self, k):
        with as_session(NEW):
            return "\n".join(k._sessions.note_take(url=self.url, token=TOKEN))

    def test_a_note_written_at_hand_over_is_in_the_successors_resume_once_gone_after_its_start(self):
        k = self.seed()
        self.hand_over(k, NOTE)
        rec = self.board()["_orchestrator"]["handover_from"]
        self.assertEqual((rec["note"], rec["note_from"]), (NOTE, OLD_ID))
        self.assertTrue(rec["note_at"])
        out = self.resume(k)
        self.assertEqual(out.count(HEADING), 1, out)
        self.assertIn(NOTE, out)
        self.assertEqual(self.resume(k, OLD), "")                       # the outgoing one never reads its own note
        with as_session(NEW):                                            # the inheritance consumes the record ...
            k._sessions.inherit_lines(self.board(), url=self.url, token=TOKEN)
        self.assertIn(NOTE, self.resume(k))                              # ... the note stays until start
        got = self.start(k)
        self.assertIn(NOTE, got)                                         # start says it, once
        o = self.board()["_orchestrator"]
        self.assertEqual(o["handover_taken"]["note_read_by"], NEW_ID)
        self.assertEqual(self.resume(k), "")                             # gone from resume
        self.assertEqual(self.start(k), "")                              # and from a second start

    def test_a_hand_over_with_no_note_prints_nothing(self):
        k = self.seed()
        self.hand_over(k)
        self.assertNotIn("note", self.board()["_orchestrator"]["handover_from"])
        self.assertEqual(self.resume(k), "")
        self.assertEqual(self.start(k), "")
        self.hand_over(k, "   \n")                                       # blank is no note
        self.assertEqual(self.resume(k), "")

    def test_a_second_hand_over_replaces_the_note(self):
        k = self.seed()
        self.hand_over(k, "first note")
        with as_session(NEW):
            k._sessions.inherit_lines(self.board(), url=self.url, token=TOKEN)
        self.hand_over(k, "second note")
        out = self.resume(k)
        self.assertIn("second note", out)
        self.assertNotIn("first note", out)
        self.assertEqual(out.count(HEADING), 1)
        self.hand_over(k)                                                # a third, with none: nothing left to say
        self.assertEqual(self.resume(k), "")
        self.assertEqual(self.start(k), "")

    def test_start_says_the_note_and_resume_prints_it_first(self):
        k = self.seed()
        with mock.patch.object(k._sessions, "note_take", return_value=["NOTE-LINE"]), \
                mock.patch.object(k._resume_cmd, "lease_lines", return_value=[]):
            self.assertEqual(k._resume_cmd.start_setup(None, "orchestrator"), ["NOTE-LINE"])
        src = (ROOT / "kit" / "kitcore" / "resume_cmd.py").read_text(encoding="utf-8")
        body = src.split("def resume_role(", 1)[1]
        self.assertLess(body.index("_sessions.note_lines(posts)"), body.index("hook_limits_line()"))


class HandoverPy(Base):
    def load(self, root):
        spec = importlib.util.spec_from_file_location("handover_h3", str(ROOT / "kit" / "handover.py"))
        h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(h)
        h.ROOT = str(root)
        os.makedirs(os.path.join(root, ".kit"), exist_ok=True)
        Path(root, ".kit", "kit.py").write_text("", encoding="utf-8")
        return h

    def test_the_state_file_goes_as_the_note_then_is_emptied(self):
        root = self.tmp / "r"
        h = self.load(root)
        state = root / ".board" / "memory" / "state" / "orchestrator.md"
        state.parent.mkdir(parents=True)
        state.write_text(NOTE + "\n", encoding="utf-8")
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, calls[-1] and rc[0], stdout="handover-mark: ok", stderr="")
        rc = [1]
        with mock.patch.object(h.subprocess, "run", side_effect=run):
            h.board_mark("board-orchestrator", h.state_note())
        self.assertIn("--note-file", calls[-1])
        self.assertEqual(state.read_text(encoding="utf-8"), NOTE + "\n")   # not written: the note stays
        rc[0] = 0
        with mock.patch.object(h.subprocess, "run", side_effect=run):
            h.board_mark("board-orchestrator", h.state_note())
        self.assertEqual(calls[-1][calls[-1].index("--note-file") + 1], str(state))
        self.assertEqual(state.read_text(encoding="utf-8"), "")          # said once: emptied
        self.assertEqual(h.state_note(), "")                             # an empty file is no note
        with mock.patch.object(h.subprocess, "run", side_effect=run):
            h.board_mark("board-orchestrator", h.state_note())
        self.assertNotIn("--note-file", calls[-1])

    def test_the_texts_say_the_note_not_a_file_the_successor_reads(self):
        for rel in ("kit/templates/orchestrator.md", "kit/templates/ORCHESTRATOR.md", "kit/hooks/save_on_stop.py"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("Your prompt is {{MEMORY_DIR}}/state/orchestrator.md", src, rel)
            self.assertNotIn("Your prompt is %s/state/orchestrator.md", src, rel)
            self.assertIn("resume does not show", src, rel)
            self.assertIn("never noted", src, rel)                        # the owner: the board fixes the rest
