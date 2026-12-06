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
    """Pin the 4 known contradictions that P1.3a/P1.3b must eliminate."""

    @unittest.expectedFailure
    def test_bl1_landed_post_with_old_loop_is_not_shown_as_open_loop(self):
        """BL1: resume says both 'loop' and 'landed' for one step.
        Today loop_lines() only skips status in ('dropped', 'done'), so a step with
        status 'complete: landed at <sha>' and an old pending loop still appears in Loops."""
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
        lines = kit.loop_lines(posts)
        self.assertEqual(lines, [], "A landed step must not also appear as an open loop in resume")

    @unittest.expectedFailure
    def test_em6_rf1_complete_landed_status_is_recognized_as_complete(self):
        """EM6/RF1: a post with status 'complete: landed at <sha>' is reported 'not complete yet'.
        Today post_gate.is_complete() only matches exact ('complete', 'completed', 'done')."""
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
            pg.is_complete(post),
            "post_gate.is_complete() must normalize 'complete: landed at ...' as complete",
        )

    @unittest.expectedFailure
    def test_land_does_not_claim_already_on_trunk_when_branch_has_unmerged_own_commits(self):
        """RA1/IG1/CL93/TS1: landed_on_trunk() disagrees with trunk_fact() when a step's branch
        was merged earlier (or reviewed commit is on trunk) and has newer own commits off trunk:
        landed_on_trunk() still returns non-empty sha so land() says 'already on the trunk'."""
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
                    mock.patch.object(kit, "_trunk_ref", return_value="main"):
                kit._LANDED_TRUE.clear()
                tf_commit, _ = kit.trunk_fact(post, root=tmp)
                lot_commit, _ = kit.landed_on_trunk("ra1", first_sha, p=post, pid="ra1-step")
                self.assertEqual(tf_commit, "", "trunk_fact sees unmerged commit on branch ra1")
                self.assertEqual(
                    lot_commit, "",
                    "landed_on_trunk must agree with trunk_fact and not report landed while own commits are off trunk",
                )

    @unittest.expectedFailure
    def test_stall_threshold_agrees_between_train_lines_and_post_fact(self):
        """30-min vs 120-min stall disagreement: at 60 min quiet with a dead/unknown session,
        _train_lines marks the step 'stalled' (30-min rule) while post_fact (STALL_MIN=120) does not."""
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
        with mock.patch.object(kit, "trunk_fact", return_value=("", "no commit")), \
                mock.patch.object(kit, "landed_open", return_value=""), \
                mock.patch.object(kit, "_step_location_lines", return_value=[]), \
                mock.patch.object(kit, "relaunch_lines", return_value=[]), \
                mock.patch.object(kit, "web_record", return_value={}), \
                mock.patch.object(kit, "session_life", return_value=("not running", "not running")), \
                mock.patch.object(kit, "_launch_traces", return_value=None):
            fact = kit.post_fact(post, alive=set(), record={})
            train_out, _ = kit._train_lines({"st1": post}, alive=set())
            train_says_stalled = any("stalled" in ln.lower() for ln in train_out)
            fact_says_stalled = (fact.get("state") == "stalled")
            # Notice: when session_life says "unknown" (web, no fresh record), post_fact uses STALL_MIN=120 (running at 60m)
            # while _train_lines uses 30 min ("quiet 60 min"). Verify with unknown session life where the 30 vs 120 split hits:
            with mock.patch.object(kit, "session_life", return_value=("unknown", "unknown")):
                fact_u = kit.post_fact(post, alive=None, record={})
                train_u, _ = kit._train_lines({"st1": post}, alive=None)
            self.assertEqual(fact_u.get("state"), "running", "post_fact says running under 120 min")
            # Neither view should flag quiet/stalled under the single 120-min threshold
            self.assertFalse(
                any("quiet 60 min" in ln for ln in train_u),
                "_train_lines must use the same 120-min stall rule as post_fact instead of flagging quiet at 30 min",
            )


if __name__ == "__main__":
    unittest.main()
