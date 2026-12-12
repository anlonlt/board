"""BW1b: a part's write of its own post (R14: a plain overwrite, no pins) never removes a field another role owns.

2026-12-12 04:2x and 04:37: DS1's part ran `kit.py done` on its post from a board whose copy predated the
orchestrator's `real_project`; the done made its copy the newer one, its save (mirror-sync) wrote it whole over git's
(board-mirror cf5c1980c dropped `real_project`, `review_commit`, the orchestrator's address), the orchestrator's board
took it whole at its reconcile, and land refused "its run on a real project is pending" (board_facts.step_gate).
BW1 (2026-12-05) had only fixed the version pins; R14 then made the part's write a plain overwrite, and every place
two copies of a post meet (sync-db, the per-post merge, reconcile, receive, the Artifact delta and ingest) still took
the newer copy whole. config_sync.keep_owned now keeps every field of OTHER_ROLE_POST_FIELDS a copy lacks.

These replay it on real board servers, real git repositories and a bare origin; they fail on the code before BW1b.

Run via: python3 -m unittest tests.test_bw1b_role_fields -v
"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import git, kit  # noqa: E402
import test_bd1_newer_by_updated_at as bd1  # noqa: E402  (module import: its TestCases are not run again here)

DS1 = "ds1-distillation-subagent-themes-hold-2-3-pr"
RUN = [{"project": "anlonlt/harmonize", "command": "kit.py ledger group due", "output": "due: false"}]
ORCH = {"real_project": RUN, "real_project_why": "recheck kept", "orchestrator": "session_orch",
        "orchestrator_name": "session_orch", "orchestrator_device": "web", "review_commit": "43a4b5a21"}


class PartDoneKeepsOrchestratorFields(unittest.TestCase):
    board, save, reconcile, update = bd1.Boards.board, bd1.Boards.save, bd1.Boards.reconcile, bd1.Boards.update

    def setUp(self):
        bd1.Boards.setUp(self)
        self.orch = self.board("orch")
        self.orch.write("posts/" + DS1, {"title": "DS1", "column": "info", "part": "DS1", "status": "in progress",
                                         "updated_at": "2026-12-12T03:40:00Z"})
        self.orch.publish()
        self.part = self.board("part")              # the part's board: seeded before the orchestrator's run
        time.sleep(1.1)
        self.update(self.orch, "posts/" + DS1, ORCH)   # the orchestrator writes its run on the real project
        self.save(self.orch)
        time.sleep(1.1)
        git(self.part.mirror, "pull", "-q", "--ff-only", "origin", "board-mirror")
        # the part's done: its own fields on its own copy, which never held real_project (the newer copy now)
        self.update(self.part, "posts/" + DS1, {"verdict": "grouped", "handoff": "- run it", "proof": {"key": "k"}})
        self.assertNotIn("real_project", self.part.get("posts/" + DS1)["data"])

    def assertKept(self, doc, where):
        for k, v in ORCH.items():
            self.assertEqual(doc.get(k), v, "%s lost %s: %s" % (where, k, sorted(doc)))
        self.assertEqual(doc.get("verdict"), "grouped", where)          # the part's own fields still go

    def test_I1_a_parts_done_write_over_a_post_holding_real_project_keeps_it(self):
        self.save(self.part)                        # the part's save: sync-db over git's copy, pushed
        self.assertKept(bd1.on_origin(self.remote, "posts/" + DS1), "git (the part's save)")
        self.reconcile(self.orch)                   # the orchestrator's board takes the newer copy
        self.assertKept(self.orch.get("posts/" + DS1)["data"], "the orchestrator's board")

    def test_stress_I1_a_refused_push_merged_post_by_post_and_the_parts_reconcile_keep_it(self):
        self.update(self.orch, "posts/_other", {"title": "the orchestrator goes on"})
        self.save(self.orch)                        # origin moved: the part's push is refused, merged post by post
        self.save(self.part)
        self.assertKept(bd1.on_origin(self.remote, "posts/" + DS1), "git (the per-post merge)")
        self.reconcile(self.part)                   # the part's own board, its copy the newer, takes git's fields
        self.assertKept(self.part.get("posts/" + DS1)["data"], "the part's board")
        self.assertKept(bd1.on_origin(self.remote, "posts/" + DS1), "git (the part's reconcile)")


class OwnedFieldsTable(unittest.TestCase):
    def test_I2_the_table_holds_every_owner_key_and_a_drop_is_null(self):
        fields = set(kit._config_sync.OTHER_ROLE_POST_FIELDS)
        self.assertTrue(set(kit._sessions.OWNER_KEYS) | set(kit._sessions.REVIEW_OWNER_KEYS) <= fields)
        self.assertNotIn("verdict", fields)          # the part's report (REPORT_FIELDS), never the orchestrator's
        newer = {"title": "t", "updated_at": "2026-12-12T04:14:07Z", "orchestrator_unreached": None}
        older = {"title": "o", "updated_at": "2026-12-12T03:53:15Z", "real_project": RUN, "orchestrator_unreached": {"at": "x"}}
        got = kit._config_sync.keep_owned(newer, older)
        self.assertEqual((got["title"], got["real_project"], got["orchestrator_unreached"]), ("t", RUN, None))
        self.assertIs(kit._config_sync.keep_owned(older, newer), older)   # nothing to add: the same copy


if __name__ == "__main__":
    unittest.main()
