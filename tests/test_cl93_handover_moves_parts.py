"""CL93: a hand-over moves the outgoing orchestrator's running parts to its successor.

Orchestrator 5 (web) handed over; its claimed parts kept reporting to it and it had to forward each message. The owner,
2026-12-04: "And why are you still receiving messages?" CL49's inheritance read `.kit/run/handover-from.json`, which on
the web stays in the old container: the successor is a new session in a new one. The record now also goes on the
board (`_orchestrator.handover_from`), which travels in git; the successor's resume re-points each running post and
prints the one line each part gets, once.

Run via: python3 -m unittest tests.test_cl93_handover_moves_parts -v
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN  # noqa: E402
from test_launch import POST, TRAINS, Base, api_req, make_repo  # noqa: E402
from test_cl49_orchestrator_owner import as_session  # noqa: E402

OLD = {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_0rch5"}           # the outgoing web orchestrator
NEW = {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_0rch6"}           # its successor, in a fresh container
OLD_ID, NEW_ID = "session_0rch5", "session_0rch6"


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "LiveBoard": ("git_ref:board-mirror",),
}


def owned(part, sid, by=OLD_ID, dev="web", **kw):
    return dict(POST, **dict(dict(part=part, status="in progress", session_id=sid, orchestrator=by, orchestrator_name=by,
                                  orchestrator_device=dev), **kw))


class Handover(Base):
    def seed(self, extra=None):
        repo = make_repo(self.tmp / "repo", {"project": "Board", "board_url": "http://127.0.0.1:8765", "kit": {"runtime": "local"}})
        self.local("posts/_trains", TRAINS)
        self.local("posts/_orchestrator", {"title": "Ask the orchestrator", "column": "info", "session_id": OLD_ID})
        self.local("posts/cl91-a", owned("CL91", "session_partA"))
        self.local("posts/cl92-b", owned("CL92", "session_partB", claimed_at="2026-12-04T10:00:00Z"))
        for pid, p in (extra or {}).items():
            self.local("posts/" + pid, p)
        k = self.kit_in(repo)
        # the successor's container never had the predecessor's file (CL93's cause)
        self.assertFalse(os.path.exists(os.path.join(k.ROOT, k._sessions.HANDOVER_FROM)))
        return k

    def board(self):
        r = api_req(self.url, "db/posts?limit=500", token=TOKEN)
        return {d["id"]: d.get("data") or {} for d in r.get("docs") or []}

    def hand_over(self, k):
        with as_session(OLD):
            r = k._sessions.handover_mark("board-orchestrator", url=self.url, token=TOKEN)
        self.assertTrue(r["ok"], r)
        return r

    def succeed(self, k):
        with as_session(NEW):
            return "\n".join(k._sessions.inherit_lines(self.board(), url=self.url, token=TOKEN))

    def where(self, k, pid):
        posts = self.board()
        with as_session({"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_part"}):
            return k._sessions.step_owner(posts[pid], posts)

    # I1: two claimed parts, a hand-over, a successor in a fresh container: both report to the new id, told once each
    def test_I1_two_claimed_parts_report_to_the_successor_after_a_web_hand_over(self):
        k = self.seed()
        self.assertEqual(self.where(k, "cl92-b")["address"], OLD_ID)
        r = self.hand_over(k)
        self.assertEqual(r["record"]["from"], OLD_ID)
        self.assertEqual(self.board()["_orchestrator"]["handover_from"]["device"], "web")
        out = self.succeed(k)
        for pid in ("cl91-a", "cl92-b"):
            self.assertEqual(self.where(k, pid)["address"], NEW_ID, pid)
            self.assertEqual(self.board()[pid]["inherited_from"], OLD_ID)
            self.assertEqual(self.board()[pid]["owner_told"], NEW_ID)
            self.assertEqual(self.board()[pid]["review_orchestrator"] if "review_orchestrator" in self.board()[pid] else NEW_ID, NEW_ID)
        self.assertIn("send_message to `session_partA`", out)
        self.assertIn("send_message to `session_partB`", out)
        self.assertEqual(out.count("send_message to"), 2)
        self.assertIn("report to %s from now on" % NEW_ID, out)

    def test_stress_I1_a_leftover_file_of_another_device_does_not_hide_the_boards_record(self):
        """The successor's container holds an old handover-from.json of another computer; the board's record still
        moves the web parts, and the foreign file takes nothing."""
        k = self.seed({"cl86-desk": owned("CL86", "desk-part", by="z9-desk", dev="desk")})
        self.hand_over(k)
        os.makedirs(os.path.dirname(os.path.join(k.ROOT, k._sessions.HANDOVER_FROM)), exist_ok=True)
        with open(os.path.join(k.ROOT, k._sessions.HANDOVER_FROM), "w", encoding="utf-8") as fh:
            json.dump({"from": "z9-desk", "device": "desk", "name": "board-orchestrator", "at": "2026-12-04T00:00:00Z"}, fh)
        out = self.succeed(k)
        self.assertIn("nothing inherited", out)
        self.assertEqual(self.where(k, "cl91-a")["address"], NEW_ID)
        self.assertEqual(self.where(k, "cl92-b")["address"], NEW_ID)
        self.assertEqual(self.board()["cl86-desk"]["orchestrator"], "z9-desk")

    # I2: a second resume moves and tells nothing; the record is consumed and who took it stays on the board
    def test_I2_a_second_resume_tells_no_part_again(self):
        k = self.seed()
        self.hand_over(k)
        self.assertEqual(self.succeed(k).count("send_message to"), 2)
        o = self.board()["_orchestrator"]
        self.assertIsNone(o.get("handover_from"))                     # null reads as absent
        self.assertEqual(o["handover_taken"]["by"], NEW_ID)
        self.assertEqual(self.succeed(k), "")

    def test_stress_I2_a_stale_copy_still_carrying_the_record_tells_nobody_twice(self):
        """A copy of the board re-seeded from git before the consumption reached it still holds the record: the posts
        already name the successor, so nothing moves and no part is told again."""
        k = self.seed()
        self.hand_over(k)
        rec = self.board()["_orchestrator"]["handover_from"]
        self.succeed(k)
        posts = self.board()
        posts["_orchestrator"] = dict(posts["_orchestrator"], handover_from=rec)
        with as_session(NEW):
            out = "\n".join(k._sessions.inherit_lines(posts, url=self.url, token=TOKEN))
        self.assertNotIn("send_message to", out)
        self.assertIn("none open", out)

    # I3: a running review moves its owner; a finished step keeps who ran it
    def test_I3_a_running_review_moves_a_done_step_does_not(self):
        k = self.seed({
            "cl90-done": owned("CL90", "done-part", status="done", column="done", review="continue",
                               review_orchestrator=OLD_ID, review_orchestrator_device="web"),
            "cl89-review": owned("CL89", "rev-part", status="done", column="done",
                                 review_orchestrator=OLD_ID, review_orchestrator_name=OLD_ID, review_orchestrator_device="web"),
        })
        self.hand_over(k)
        self.succeed(k)
        b = self.board()
        self.assertEqual(b["cl90-done"]["orchestrator"], OLD_ID)
        self.assertEqual(b["cl90-done"]["review_orchestrator"], OLD_ID)
        self.assertNotIn("inherited_from", b["cl90-done"])
        self.assertEqual(b["cl89-review"]["review_orchestrator"], NEW_ID)
        self.assertEqual(b["cl89-review"]["orchestrator"], OLD_ID)       # the step was run by the old one

    def test_stress_I3_removed_and_pending_parts_move_quietly_or_not_at_all(self):
        k = self.seed({
            "cl88-other": owned("CL88", "gone-part", removed=True),
            "cl87-pending": owned("CL87", "pending-launch"),
        })
        self.hand_over(k)
        out = self.succeed(k)
        b = self.board()
        self.assertEqual(b["cl88-other"]["orchestrator"], OLD_ID)
        self.assertEqual(b["cl87-pending"]["orchestrator"], NEW_ID)     # moved, but no session to message yet
        self.assertNotIn("pending-launch", out)

    # I4: another orchestrator's parts and another device's hand-over are never taken (CL66)
    def test_I4_another_orchestrators_parts_stay_with_it(self):
        k = self.seed({"cl88-other": owned("CL88", "other-part", by="session_antigrav", dev="web"),
                       "cl86-desk": owned("CL86", "desk-part", by=OLD_ID, dev="desk")})
        self.hand_over(k)
        self.succeed(k)
        b = self.board()
        self.assertEqual(b["cl88-other"]["orchestrator"], "session_antigrav")
        self.assertEqual(b["cl86-desk"]["orchestrator"], OLD_ID)
        with as_session({"CLAUDE_CODE_SESSION_ID": "c3-laptop", "KIT_DEVICE": "owners-laptop"}):
            self.hand_over(k)                                             # recorded on the web ...
        k2 = k
        o = self.board()["_orchestrator"]
        self.assertEqual(o["handover_from"]["device"], "web")
        with as_session({"CLAUDE_CODE_SESSION_ID": "c4-laptop", "KIT_DEVICE": "owners-laptop"}):
            out = "\n".join(k2._sessions.inherit_lines(self.board(), url=self.url, token=TOKEN))    # ... read on a laptop
        self.assertIn("nothing inherited", out)

    def test_stress_I4_a_stale_record_or_ones_own_takes_nothing(self):
        k = self.seed()
        self.hand_over(k)
        posts = self.board()
        posts["_orchestrator"]["handover_from"]["at"] = "2026-01-01T00:00:00Z"
        with as_session(NEW):
            out = "\n".join(k._sessions.inherit_lines(posts, url=self.url, token=TOKEN))
        self.assertIn("older than", out)
        self.assertIn("kit.py claim", out)
        self.assertEqual(self.board()["cl91-a"]["orchestrator"], OLD_ID)
        with as_session(OLD):                                             # the outgoing one reads its own record
            self.assertEqual(k._sessions.inherit_lines(self.board(), url=self.url, token=TOKEN), [])
        self.assertEqual(self.board()["cl91-a"]["orchestrator"], OLD_ID)

    def test_I1_handover_py_writes_the_board_record_before_its_last_sync(self):
        src = (ROOT / "kit" / "handover.py").read_text(encoding="utf-8")
        main = src.split("def main():", 1)[1]
        self.assertLess(main.index("board_mark(name)"), main.index("final_board_sync()"))
        self.assertEqual(src, (ROOT / ".kit" / "handover.py").read_text(encoding="utf-8"))


class LiveBoard(unittest.TestCase):
    """I6 [goal]: a hand-over replayed on the live board's git copy (origin/board-mirror), writes captured, never sent."""

    def posts(self):
        names = subprocess.run(["git", "ls-tree", "--name-only", "-r", "origin/board-mirror", "board/posts/"], cwd=ROOT,
                               capture_output=True, text=True).stdout.split()
        if not names:
            self.skipTest("no origin/board-mirror in this clone")
        out = {}
        for n in names:
            raw = subprocess.run(["git", "show", "origin/board-mirror:" + n], cwd=ROOT, capture_output=True, text=True).stdout
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            out[os.path.basename(n)[:-5]] = d.get("data") if isinstance(d.get("data"), dict) else d
        return out

    def test_I6_goal_replay_moves_exactly_the_outgoing_orchestrators_running_posts(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import kit as k
        posts = self.posts()
        o = posts.get("_orchestrator") or {}
        old = str(o.get("session_id") or o.get("orchestrator") or "")
        self.assertTrue(old.startswith("session_"), old)
        expect = {pid for pid, p in posts.items() if not pid.startswith("_") and isinstance(p, dict) and not p.get("removed")
                  and p.get("orchestrator") == old and p.get("orchestrator_device") == "web"
                  and k._state.post_state(p) not in ("done", "closed")}
        done_owned = {pid for pid, p in posts.items() if not pid.startswith("_") and isinstance(p, dict)
                      and p.get("orchestrator") == old and k._state.post_state(p) in ("done", "closed")}
        posts["_orchestrator"] = dict(o, handover_from={"from": old, "device": "web", "name": old, "at": k._steps._now_z()})
        writes = []
        with as_session({"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_replay"}), \
                mock.patch.object(k._sessions, "_owner_write", side_effect=lambda pid, f, **kw: writes.append((pid, f, kw)) or {"ok": True}):
            out = "\n".join(k._sessions.inherit_lines(posts))
        moved = {pid for pid, f, _ in writes if pid != "_orchestrator" and f.get("orchestrator") == "session_replay"}
        # D21: how many running posts the live orchestrator holds is the board's state, not this test's; with none,
        # the replay still moves nothing it should not and consumes the hand-over
        self.assertEqual(moved, expect)
        self.assertFalse(moved & done_owned)
        self.assertTrue(all(kw.get("narrow") for _, _, kw in writes))      # OF1: only the owner fields, pinned
        self.assertIn("_orchestrator", [pid for pid, _, _ in writes])       # consumed
        for pid in expect:
            sid = str(posts[pid].get("session_id") or "")
            if sid and not sid.startswith("pending"):
                self.assertIn("send_message to `%s`" % sid, out)

    def test_stress_I6_the_live_board_replayed_from_another_device_or_a_week_old_record_moves_nothing(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import kit as k
        posts = self.posts()
        o = posts.get("_orchestrator") or {}
        old = str(o.get("session_id") or "")
        for rec in ({"from": old, "device": "owners-laptop", "name": old, "at": k._steps._now_z()},
                    {"from": old, "device": "web", "name": old, "at": "2026-11-01T00:00:00Z"}):
            posts["_orchestrator"] = dict(o, handover_from=rec)
            writes = []
            with as_session({"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_replay"}), \
                    mock.patch.object(k._sessions, "_owner_write", side_effect=lambda pid, f, **kw: writes.append(pid) or {"ok": True}):
                out = "\n".join(k._sessions.inherit_lines(posts))
            self.assertEqual(writes, [], rec)
            self.assertNotIn("send_message to", out)
        # the live board plus two finished copies of the outgoing orchestrator's steps: one with its review still owed
        # (only the review moves), one reviewed (nothing moves)
        posts["zz-owed"] = dict(POST, status="done", column="done", orchestrator=old, orchestrator_device="web",
                                review_orchestrator=old, review_orchestrator_device="web", session_id="session_owed")
        posts["zz-reviewed"] = dict(posts["zz-owed"], review="continue", session_id="session_rev")
        posts["_orchestrator"] = dict(o, handover_from={"from": old, "device": "web", "name": old, "at": k._steps._now_z()})
        got = {}
        with as_session({"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_replay"}), \
                mock.patch.object(k._sessions, "_owner_write", side_effect=lambda pid, f, **kw: got.update({pid: f}) or {"ok": True}):
            k._sessions.inherit_lines(posts)
        self.assertEqual(got["zz-owed"].get("review_orchestrator"), "session_replay")
        self.assertNotIn("orchestrator", got["zz-owed"])
        self.assertNotIn("zz-reviewed", got)


if __name__ == "__main__":
    unittest.main()
