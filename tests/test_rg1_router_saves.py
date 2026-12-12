"""RG1: every save goes through the memory router (the owner, 2026-12-11: his designs for a job went into the ledger three
times, R35, D26, D29). The router picks the store from what the caller states and the board holds, never from the words
(NR1); a save sent to the wrong store is written to the right one, with one line saying where (D8)."""
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import temp_cleanup  # noqa: E402,F401  CL52
import ledger as led  # noqa: E402


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_rg1", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load_kit()
POSTS = {"bp": {"title": "The board page", "train": "ui", "part": "BP", "status": "in progress",
                "task": "Build the board page: its header and the search box"},
         "old": {"title": "Done job", "train": "ui", "part": "OLD", "status": "complete", "task": "the header"},
         "q-x": {"kind": "question", "status": "open", "task": "the header"},
         "_orchestrator": {"task": "the header"}}
COMMENTS = {"c1": {"post_id": "bp", "text": "The owner wants the Search Box on the left"}}


class Saves(unittest.TestCase):
    def setUp(self):
        self.mdir = tempfile.mkdtemp(prefix="rg1-")
        self.addCleanup(shutil.rmtree, self.mdir, True)
        self.writes = []

    def run_kit(self, *argv):
        buf = io.StringIO()
        write = lambda cmd, coll, did, data, env=None: self.writes.append((coll, did, data)) or True  # noqa: E731
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.mdir), \
                mock.patch.object(kit._steps, "_all_posts", return_value=dict(POSTS)), \
                mock.patch.object(kit._steps, "_all_comments", return_value=dict(COMMENTS)), \
                mock.patch.object(kit._steps, "_board_write", side_effect=write), redirect_stdout(buf):
            rc = kit.main(list(argv))
        return rc, buf.getvalue()

    def ledger_ids(self):
        return [e["id"] for e in led.load_entries(self.mdir)]

    def comments(self):
        return [(d, x) for c, d, x in self.writes if c == "comments"]

    # -- context: a job's design sent to the ledger goes to its post
    def test_a_job_design_with_its_post_goes_to_the_post_not_the_ledger(self):
        rc, out = self.run_kit("ledger", "decide", "--summary", "The header is blue", "--quote", "make the header blue",
                               "--post", "bp")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ledger_ids(), [])
        [(cid, c)] = self.comments()
        self.assertEqual(c["post_id"], "bp")
        self.assertEqual(c.get("kind"), "context", c)                    # a context comment, his words in it
        self.assertIn("make the header blue", c["text"])
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn(cid, out)                                           # the line names the comment it wrote
        self.assertIn("--rule", out)

    def test_an_unchecked_decision_whose_topic_one_open_job_holds_goes_to_that_job(self):
        rc, out = self.run_kit("ledger", "decide", "--summary", "Search on the left", "--topic", "search box")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ledger_ids(), [])
        self.assertEqual([c["post_id"] for _, c in self.comments()], ["bp"])

    def test_stress_closed_question_or_board_posts_and_several_jobs_are_no_job(self):
        from kitcore import memory_router as r
        self.assertEqual(r.job_of("the header", {k: v for k, v in POSTS.items() if k != "bp"}, {}), "")
        two = dict(POSTS, bp2=dict(POSTS["bp"], task="the header again"))
        self.assertEqual(r.job_of("header", two, {}), "")
        rc, out = self.run_kit("ledger", "decide", "--summary", "Header rule", "--post", "old")
        self.assertEqual((rc, len(self.ledger_ids()), self.comments()), (0, 1, []), out)

    # -- the ledger: a rule with a check stays, and --rule forces it
    def test_a_rule_with_a_check_still_goes_to_the_ledger(self):
        rc, out = self.run_kit("ledger", "decide", "--summary", "Every save goes through the router", "--post", "bp",
                               "--enforced-by", "test:tests/test_rg1_router_saves.py")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.ledger_ids()), 1)
        self.assertEqual(self.comments(), [])

    def test_rule_forces_the_ledger(self):
        rc, out = self.run_kit("ledger", "decide", "--summary", "The header is blue", "--post", "bp", "--rule",
                               "it holds for every page")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.ledger_ids()), 1)
        self.assertEqual(self.comments(), [])

    def test_a_preference_with_a_check_goes_to_the_ledger(self):
        rc, out = self.run_kit("where", "answers", "stay", "short", "--save", "--as", "preference", "--check",
                               "test:tests/test_rg1_router_saves.py")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.ledger_ids()), 1)
        self.assertFalse(os.path.exists(os.path.join(self.mdir, "preferences.md")))

    # -- preferences, questions, issues
    def test_a_rule_about_the_owner_goes_to_his_preferences(self):
        words = ["he", "wants", "short", "answers"]
        rc, out = self.run_kit("where", *words, "--save", "--as", "rule", "--owner")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ledger_ids(), [])
        with open(os.path.join(self.mdir, "preferences.md"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "- %s\n" % " ".join(words))       # his words, one line

    def test_a_rule_with_choices_for_him_goes_to_a_question_post(self):
        rc, out = self.run_kit("where", "Which", "colour", "for", "the", "header", "--save", "--as", "rule", "--option",
                               "blue", "--option", "green", "--default", "blue", "--deadline", "2026-12-12", "--needs", "taste")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ledger_ids(), [])
        posts = [x for c, _, x in self.writes if c == "posts"]
        self.assertEqual([p["kind"] for p in posts], ["question"], out)

    def test_a_preference_that_is_a_defect_goes_to_an_issue_post(self):
        rc, out = self.run_kit("where", "the", "header", "overlaps", "the", "search", "--save", "--as", "preference",
                               "--defect")
        self.assertEqual(rc, 0, out)
        [(coll, pid, doc)] = self.writes
        self.assertEqual((coll, doc["kind"], doc["status"]), ("posts", "issue", "open"))
        self.assertFalse(os.path.exists(os.path.join(self.mdir, "preferences.md")))

    def test_a_question_with_nothing_to_choose_about_an_open_job_is_its_context(self):
        rc, out = self.run_kit("ask", "--title", "The header should be blue", "--about", "bp")
        self.assertEqual(rc, 0, out)
        self.assertEqual([c["post_id"] for _, c in self.comments()], ["bp"])
        self.assertEqual([x for c, _, x in self.writes if c == "posts"], [])

    def test_a_lesson_about_one_open_job_goes_to_its_post_and_one_with_a_check_to_the_ledger(self):
        args = ["lesson", "add", "K99", "--roles", "part", "--title", "The header", "--text", "is blue", "--post", "bp"]
        with mock.patch.object(kit._resume_delta, "lesson_add", return_value={"ok": True}) as add:
            rc, out = self.run_kit(*args)
            self.assertEqual((rc, add.call_count), (0, 0), out)
            self.assertEqual([c["post_id"] for _, c in self.comments()], ["bp"])
            for more in (["--check", "test:tests/test_rg1_router_saves.py"], ["--rule", "it holds everywhere"]):
                rc, out = self.run_kit(*(args + more))
                self.assertEqual(rc, 0, out)
            self.assertEqual(add.call_count, 2)

    def test_stress_nothing_stated_saves_nothing(self):
        rc, out = self.run_kit("where", "something", "--save")
        self.assertEqual(rc, 1)
        self.assertTrue(out.startswith("NOT saved"), out)
        self.assertEqual((self.writes, self.ledger_ids()), ([], []))


class HookHandsTheRouter(unittest.TestCase):
    def test_the_hint_names_the_router_save_never_an_end_store(self):
        import observe_rules
        self.assertIn("kit.py where", observe_rules.RULE_HINT)
        self.assertIn("--save", observe_rules.RULE_HINT)
        for store in ("ledger decide", "ledger observe", "preferences.md", "board_cli.py reply"):
            self.assertNotIn(store, observe_rules.RULE_HINT)


if __name__ == "__main__":
    unittest.main()
