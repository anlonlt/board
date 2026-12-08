"""P0.4: characterization tests pinning the four known status & "landed" lies.

Each test is marked @unittest.expectedFailure with the exact reason today's
scattered status/landed parsers disagree. P1.3a and P1.3b will unify them in
kitcore/state.py and turn these four tests green.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kit  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def _load_post_gate():
    spec = importlib.util.spec_from_file_location("kit_post_gate_truth", ROOT / "kit" / "board" / "post_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class StateTruthCharacterization(unittest.TestCase):
    """All 4 contradictions previously pinned in P0.4 are now fixed by kitcore.state (P1.3a/b)."""

    def test_bl1_landed_post_with_old_loop_is_not_shown_as_open_loop(self):
        """BL1: resume must not say both 'loop' and 'landed' for one step."""
        posts = {
            "bl1-step": {
                "part": "BL1",
                "train": "truth",
                "title": "Log breaches from transcript",
                "status": "complete: landed at 123456789",
                "landed": "123456789abcdef",
                "column": "info",
                "loop": {
                    "kind": "done",
                    "at": "2026-12-05T02:00:00Z",
                    "why": "done refused twice",
                    "decision": None,
                    "evidence": ["refusal 1"],
                },
            }
        }
        lines = kit._sessions.loop_lines(posts)
        self.assertEqual(lines, [], "A landed step must not also appear as an open loop in resume")

    def test_em6_rf1_complete_landed_status_is_recognized_as_complete(self):
        """EM6/RF1: a post with status 'complete: landed at <sha>' is recognized as complete."""
        pg = _load_post_gate()
        post = {
            "part": "EM6",
            "train": "memory",
            "title": "Distil repeated failures",
            "status": "complete: landed at abc123456",
            "landed": "abc123456",
            "column": "info",
        }
        self.assertTrue(
            pg.state.is_complete_status(post["status"]),
            "post_gate's vocabulary (kitcore.state) must normalize 'complete: landed at ...' as complete",
        )

    def test_land_does_not_claim_already_on_trunk_when_branch_has_unmerged_own_commits(self):
        """RA1/IG1/CL93/TS1: landed_on_trunk() agrees with trunk_fact() when a step's branch
        has newer unmerged own commits off trunk (without a continue review)."""
        with tempfile.TemporaryDirectory(prefix="kit-state-truth-") as tmp:
            def g(*args):
                return subprocess.run(GIT + ["-C", tmp] + list(args), check=True, capture_output=True, text=True).stdout.strip()

            g("init", "-q", "-b", "main")
            Path(tmp, "a.txt").write_text("base\n", encoding="utf-8")
            g("add", "-A")
            g("commit", "-qm", "base")
            g("checkout", "-q", "-b", "ra1")
            Path(tmp, "a.txt").write_text("ra1 v1\n", encoding="utf-8")
            g("add", "-A")
            g("commit", "-qm", "RA1: first pass")
            first_sha = g("rev-parse", "HEAD")
            g("checkout", "-q", "main")
            g("merge", "--no-ff", "-qm", "Merge branch 'ra1'", "ra1")
            # Now RA1 adds a second commit on its branch that is NOT on main yet
            g("checkout", "-q", "ra1")
            Path(tmp, "a.txt").write_text("ra1 v2\n", encoding="utf-8")
            g("add", "-A")
            g("commit", "-qm", "RA1: follow-up fix not on trunk yet")
            g("checkout", "-q", "main")

            post = {
                "part": "RA1",
                "train": "truth",
                "branch": "ra1",
                "review_commit": first_sha,
                "created_at": "2020-01-01T00:00:00Z",
                "status": "complete",
            }
            with mock.patch.object(kit, "ROOT", tmp), \
                    mock.patch.object(kit._state, "_trunk_ref", lambda root=None: "main"):
                kit._state.forget()
                facts_pass = kit._state.landed(post, root=tmp)                       # what follow_facts reads
                land_reads = kit._state.landed(post, "ra1-step", seen=first_sha)     # what landing_steps reads
                self.assertEqual(facts_pass.commit, "", "the facts pass sees the unmerged commit on branch ra1")
                self.assertEqual(
                    land_reads.commit, "",
                    "land reads the same fact: not landed while own commits are off the trunk (P1.3b: one landed())",
                )
                self.assertEqual(len(land_reads.newer), 1, "the commit after its review is named")

    def test_stall_threshold_agrees_between_train_lines_and_post_fact(self):
        """30-min vs 120-min stall disagreement is gone: both use STALL_MIN=120."""
        ago60 = (datetime.now(timezone.utc) - timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
        post = {
            "part": "ST1",
            "train": "truth",
            "title": "Consistent stall rule",
            "status": "in progress",
            "column": "doing",
            "session_id": "session_web_quiet60",
            "created_at": ago60,
            "updated_at": ago60,
        }
        with mock.patch.object(kit._state.Landed, "_fact", lambda self: ("", "no commit", [])), \
                mock.patch.object(kit._state.Landed, "open", new_callable=mock.PropertyMock, return_value=""), \
                mock.patch.object(kit._board_facts, "_step_location_lines", return_value=[]), \
                mock.patch.object(kit._launch, "relaunch_lines", return_value=[]), \
                mock.patch.object(kit._board_facts, "web_record", return_value={}), \
                mock.patch.object(kit._board_facts, "session_life", return_value=("unknown", "unknown")), \
                mock.patch.object(kit._board_facts, "_launch_traces", return_value=None):
            fact_u = kit._board_facts.post_fact(post, alive=None, record={})
            train_u, _ = kit._board_facts._train_lines({"st1": post}, alive=None)
        self.assertEqual(fact_u.get("state"), "running", "post_fact says running under 120 min")
        self.assertFalse(
            any("quiet 60 min" in ln for ln in train_u),
            "_train_lines must use the same 120-min stall rule as post_fact instead of flagging quiet at 30 min",
        )


class StateVocabularyTests(unittest.TestCase):
    """Unit tests for kitcore.state Status normalization, 5-state § 12 view(), and stalled()."""

    def test_status_normalizes_all_real_board_values(self):
        from kitcore import state
        for raw in ("complete", "completed", "complete: landed at abc123456", "done", "merged", "finished", "checked: ok", "shipped"):
            self.assertEqual(state.status(raw), state.Status.COMPLETE, raw)
            self.assertTrue(state.is_complete(raw), raw)
            self.assertTrue(state.is_closed(raw), raw)
        info = state.parse_status({"status": "complete: landed at abc123456"})
        self.assertEqual(info.kind, state.Status.COMPLETE)
        self.assertEqual(info.landed_at, "abc123456")
        for raw in ("closed", "dropped", "superseded", "abandoned", "archived"):
            self.assertEqual(state.status(raw), state.Status.CLOSED, raw)
            self.assertTrue(state.is_closed(raw), raw)
        for raw in ("held", "held: waits for VR5", "on hold", "paused", "parked"):
            self.assertEqual(state.status(raw), state.Status.HELD, raw)
            self.assertFalse(state.is_closed(raw), raw)
        self.assertEqual(state.status("stalled: no sign for 200 min"), state.Status.STALLED)
        self.assertEqual(state.status("in progress"), state.Status.IN_PROGRESS)
        for raw in ("planned", "open", "ready to merge", "", "waiting for comment"):
            self.assertEqual(state.status(raw), state.Status.PLANNED, raw)

    def test_view_maps_to_five_design_principle_states(self):
        from kitcore import state
        self.assertEqual(state.view({"column": "question", "status": "open"}), "you")
        self.assertEqual(state.view({"column": "question", "default_option": "A", "deadline": "2026-12-07T00:00:00Z"}), "default")
        self.assertEqual(state.view({"column": "info", "status": "in progress"}), "running")
        self.assertEqual(state.view({"column": "info", "status": "stalled: session ended"}), "you")
        self.assertEqual(state.view({"column": "info", "status": "complete: landed at deadbeef"}), "done")
        self.assertEqual(state.view({"column": "info", "status": "planned"}), "later")
        self.assertEqual(state.view({"column": "info", "status": "held: waits for P1.4"}), "later")

    def test_stalled_single_120_min_rule(self):
        from kitcore import state
        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
        p60 = {"status": "in progress", "updated_at": "2026-12-06T11:00:00Z"}
        p130 = {"status": "in progress", "updated_at": "2026-12-06T09:50:00Z"}
        self.assertFalse(state.stalled(p60, now=now, session_state="unknown")[0])
        self.assertTrue(state.stalled(p130, now=now, session_state="unknown")[0])
        self.assertTrue(state.stalled(p60, now=now, session_state="not running")[0])


if __name__ == "__main__":
    unittest.main()
