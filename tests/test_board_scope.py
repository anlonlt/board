"""P0.3 (§ 3.4): repo scope on the shared Artifact board and prefixed kit_cards safety checks.

Covers § 3.4 test cases 1, 2, 3, 4, 5, 7, 8:
  (1) Attached repo (prefix repos/board/) writing posts/_dashboard is refused by kit & guard hook.
  (2) Attached repo writing repos/harmonize/posts/x is refused.
  (3) Primary repo writing root posts/x is allowed.
  (4) Primary repo writing repos/board/posts/x is refused.
  (5) Missing prefix with kit.artifact.primary != repo refuses every write.
  (7) Cards built under a prefix read the prefixed out_dir, and the safety check fires (including 0 posts).
  (8) Reads of another repo's posts are allowed.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
import kit  # noqa: E402
import guard  # noqa: E402

KIT_CARDS = ROOT / "kit" / "board" / "kit_cards.py"
ART_URL = "https://claude.ai/artifact/TESTSHARED"


def _write_cfg(d, kit_cfg, project="Board"):
    p = Path(d) / ".kit" / "config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"project": project, "kit": kit_cfg}), encoding="utf-8")


class BoardScopeTest(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        for k in ("KIT_ARTIFACT_URL", "KIT_ARTIFACT_PREFIX", "KIT_ROLE"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env.stop()

    def _attached_cfg(self):
        return {"project": "Board", "kit": {"github": "anlonlt/board", "artifact": {"url": ART_URL, "prefix": "repos/board/"}}}

    def _primary_cfg(self):
        return {"project": "Harmonize", "kit": {"github": "anlonlt/harmonize", "artifact": {"url": ART_URL, "primary": "harmonize"}}}

    def _missing_prefix_cfg(self):
        return {"project": "Board", "kit": {"github": "anlonlt/board", "artifact": {"url": ART_URL}}}

    def test_case1_attached_repo_writing_root_dashboard_is_refused(self):
        cfg = self._attached_cfg()
        why = kit._board_git.check_write_scope("posts", cfg)
        self.assertIsNotNone(why)
        self.assertIn("repos/board/", why)

        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, cfg["kit"], "Board")
            ti = {"action": "set", "collection": "posts", "doc_id": "_dashboard", "data": {"rows": []}}
            self.assertIsNotNone(guard.scope_verdict(ti, d))
            # Subagent (kit-cards) is also refused via hook main()
            payload = {"tool_name": "ArtifactData", "tool_input": ti, "agent_type": "kit-cards", "cwd": d}
            r = subprocess.run(
                [sys.executable, "-I", str(ROOT / "kit" / "hooks" / "guard.py")],
                input=json.dumps(payload), capture_output=True, text=True,
                env={k: v for k, v in os.environ.items() if k != "KIT_ARTIFACT_PREFIX"},
            )
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("repo scope violation", r.stderr)

    def test_case2_attached_repo_writing_other_repo_is_refused(self):
        cfg = self._attached_cfg()
        self.assertIsNotNone(kit._board_git.check_write_scope("repos/harmonize/posts", cfg))
        self.assertIsNone(kit._board_git.check_write_scope("repos/board/posts", cfg))

        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, cfg["kit"], "Board")
            ti_bad = {"action": "set", "collection": "repos/harmonize/posts", "doc_id": "x", "data": {}}
            ti_ok = {"action": "set", "collection": "repos/board/posts", "doc_id": "_dashboard", "data": {}}
            self.assertIsNotNone(guard.scope_verdict(ti_bad, d))
            self.assertIsNone(guard.scope_verdict(ti_ok, d))

    def test_case3_and_4_primary_repo_writes_root_and_refuses_attached(self):
        cfg = self._primary_cfg()
        self.assertIsNone(kit._board_git.check_write_scope("posts", cfg))
        self.assertIsNone(kit._board_git.check_write_scope("kit_repos", cfg))
        self.assertIsNotNone(kit._board_git.check_write_scope("repos/board/posts", cfg))

        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, cfg["kit"], "Harmonize")
            self.assertIsNone(guard.scope_verdict({"action": "set", "collection": "posts", "doc_id": "x", "data": {}}, d))
            self.assertIsNotNone(guard.scope_verdict({"action": "set", "collection": "repos/board/posts", "doc_id": "x", "data": {}}, d))

    def test_case5_missing_prefix_and_not_primary_refuses_every_write(self):
        cfg = self._missing_prefix_cfg()
        sc = kit._board_git.scope(cfg)
        self.assertFalse(sc["ok"])
        self.assertIsNotNone(kit._board_git.check_write_scope("posts", cfg))

        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, cfg["kit"], "Board")
            with mock.patch.object(kit, "ROOT", d):
                with self.assertRaises(ValueError):
                    kit._board_git.attached_board()
                rc, msg = kit._steps.cards_plan(out_dir=d)
                self.assertEqual(rc, 2)
                self.assertIn("REFUSED", msg)
            self.assertIsNotNone(guard.scope_verdict({"action": "set", "collection": "posts", "doc_id": "x", "data": {}}, d))

    def test_case7_prefixed_kit_cards_reads_prefixed_dir_and_guards_empty_or_zero_posts(self):
        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, {"github": "anlonlt/board", "artifact": {"url": ART_URL, "prefix": "repos/board/"}}, "Board")
            pdir = Path(d) / "out" / "repos" / "board" / "posts"
            pdir.mkdir(parents=True)
            # Existing non-empty _dashboard at prefixed path, with 0 real posts -> MUST REFUSE!
            (pdir / "_dashboard.json").write_text(json.dumps({"rows": [{"name": "Keep me", "steps": ["real step"]}]}))
            dash_out = Path(d) / "dash.json"
            trains_out = Path(d) / "trains.json"
            r = subprocess.run(
                [sys.executable, "-I", str(KIT_CARDS), "--board", str(Path(d) / "out"),
                 "--prefix", "repos/board/", "--write", str(dash_out), "--trains", str(trains_out)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("SAFETY REFUSAL", r.stderr)
            self.assertIn("0 posts", r.stderr)

            # Now add a real post under the prefixed dir -> succeeds and builds trains from prefixed dir!
            (pdir / "p1.json").write_text(json.dumps({"part": "P1", "train": "t1", "column": "doing", "status": "in progress", "title": "Real step"}))
            r2 = subprocess.run(
                [sys.executable, "-I", str(KIT_CARDS), "--board", str(Path(d) / "out"),
                 "--prefix", "repos/board/", "--write", str(dash_out), "--trains", str(trains_out)],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            tr = json.loads(trains_out.read_text())
            self.assertTrue(any(row.get("part") == "P1" for row in tr["rows"]), tr)

    def test_case8_reads_of_other_repo_are_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, self._attached_cfg()["kit"], "Board")
            for act in ("get", "list", "query"):
                ti = {"action": act, "collection": "repos/harmonize/posts", "doc_id": "x"}
                self.assertIsNone(guard.scope_verdict(ti, d))

    def test_case6_primary_disagrees_with_index_refuses_writes(self):
        cfg = self._primary_cfg()  # claims primary="harmonize"
        wrong_index = {"primary": {"name": "OtherRepo"}, "repos": []}
        sc = kit._board_git.scope(cfg, index=wrong_index)
        self.assertFalse(sc["ok"])
        self.assertIn("otherrepo", sc["error"])
        self.assertIsNotNone(kit._board_git.check_write_scope("posts", cfg, index=wrong_index))

        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, cfg["kit"], "Harmonize")
            idx_path = Path(d) / ".kit" / "run" / "artifact" / "in" / "kit_repos" / "_index.json"
            idx_path.parent.mkdir(parents=True, exist_ok=True)
            idx_path.write_text(json.dumps({"data": wrong_index}), encoding="utf-8")
            ti = {"action": "set", "collection": "posts", "doc_id": "x", "data": {}}
            why = guard.scope_verdict(ti, d)
            self.assertIsNotNone(why)
            self.assertIn("repo scope violation", why)
            self.assertIn("otherrepo", why)

    def test_plan_artifact_records_under_run_dir_and_checks_scope(self):
        kit_dir = str(ROOT / "kit")
        if kit_dir not in sys.path:
            sys.path.insert(0, kit_dir)
        from kitcore import board_store
        cfg = self._attached_cfg()
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"KIT_RUN_DIR": d}):
                out = board_store.plan_artifact(
                    [{"action": "set", "collection": "repos/board/posts", "doc_id": "_dashboard"}],
                    tag="p14-check", cfg=cfg,
                )
                self.assertTrue(out.startswith(os.path.join(d, "artifact", "out")))
                self.assertTrue(os.path.isfile(out))
                with self.assertRaises(ValueError):
                    board_store.plan_artifact(
                        [{"action": "set", "collection": "posts", "doc_id": "_dashboard"}],
                        tag="bad", cfg=cfg,
                    )

    def test_artifact_sync_assets_repo_and_boards_ownership(self):
        sync = ROOT / "kit" / "claude" / "kit_artifact_sync.py"
        with tempfile.TemporaryDirectory() as d:
            _write_cfg(d, self._attached_cfg()["kit"], "Board")
            up = Path(d) / "uploaded.json"
            up.write_text(json.dumps({"docs/img.png": "abc123"}), encoding="utf-8")
            out_a = Path(d) / "out_assets"
            r = subprocess.run(
                [sys.executable, "-I", str(sync), "assets", "--repo", d, "--uploaded", str(up), "--out", str(out_a)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            batch = json.loads((out_a / "batch-assets-01.json").read_text(encoding="utf-8"))
            self.assertEqual(batch[0]["collection"], "repos/board/kit_docs")

            out_b = Path(d) / "out_boards"
            r2 = subprocess.run(
                [sys.executable, "-I", str(sync), "boards", "--repo", d, "--out", str(out_b)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(r2.returncode, 0)
            self.assertIn("REFUSED", r2.stderr)

    def test_cards_plan_in_this_repo_scopes_all_calls_to_repos_board(self):
        rc, txt = kit._steps.cards_plan(out_dir="/tmp/demo-cards")
        self.assertEqual(rc, 0, txt)
        self.assertIn('"collection": "repos/board/posts"', txt)
        self.assertNotIn('"collection": "posts"', txt)


if __name__ == "__main__":
    unittest.main()
