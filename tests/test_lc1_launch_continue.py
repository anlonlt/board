"""LC1: `kit.py launch <post> --continue` prints a create_session call its own guard accepts, and a step whose test
lives only on its unlanded branch is continued, not refused as replaced code (orchestrator 17, 2026-12-12: cm1's
continue prompt was 557 characters, the guard's limit 400; im1's test was never on main, only on origin/im1).
Break (`revert`): continue_text inlines the next checklist item again, and nothing_to_continue reads only the trunk."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kit_lc1", os.path.join(ROOT, "scripts", "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import guard_rules  # noqa: E402

CM1 = "cm1-every-agent-tool-agent-hub-supports-beco"
IM1 = "im1-every-past-cloud-session-s-chat-is-in-th"
# the live cm1 post's next piece (2026-12-12), and longer ones
CM1_NEXT = ("Redone 2 times for one cause, its own: capability matrix (11 min, 14033772 tokens): make it impossible here "
            "(a check before the call that refuses it, named in the ledger)")
HARMONIZE = [{"github": "anlonlt/harmonize", "name": "harmonize"}]


def step(next_title, branch="cm1", sha="0123abcd"):
    return {"part": "CM1", "branch": branch, "status": "stalled",
            "subtasks": [{"n": 1, "title": "first piece", "status": "done"}, {"n": 5, "title": next_title, "status": "open"}],
            "checkpoint": {"sha": sha, "at": "2026-12-12T10:44:00Z"}}


def continue_prompt(pid, post, cons=HARMONIZE):
    """The start message launch --continue builds on the web: prompt line, continue sentence, never-attach note."""
    return kit._steps._launch_text(pid) + kit._launch.continue_text(post, post["branch"]) + (
        kit._launch.never_attach_text(cons) if cons else "")


def guard_accepts(prompt):
    """The orchestrator's PreToolUse create_session guard on this prompt, with the launch mark and repo taken as made."""
    with mock.patch.object(guard_rules, "launch_marked", return_value=True), \
            mock.patch.object(guard_rules, "launch_repo", return_value=None):
        return guard_rules.launch_verdict({"prompt": prompt, "tags": []}, ROOT)


class Prompt(unittest.TestCase):
    def test_I1_continue_prompt_passes_hook(self):
        """cm1 with its real long next item: the guard's own launch_verdict lets the printed call out."""
        prompt = continue_prompt(CM1, step(CM1_NEXT))
        self.assertIsNone(guard_accepts(prompt), "%d chars: %s" % (len(prompt), prompt))
        self.assertEqual(kit._launch.prompt_problem(prompt), "")

    def test_stress_I1_any_next_item_and_the_longest_post_id_and_branch_still_fit(self):
        pid = "x" * 44                                   # posts ids are cut at 44 characters
        for nxt in ("", CM1_NEXT, CM1_NEXT * 5, "é" * 900):
            p = step(nxt, branch="b" * 24)                # branches are cut at 24
            prompt = continue_prompt(pid, p)
            self.assertLessEqual(len(prompt), kit._common.PART_PROMPT_MAX, prompt)
            self.assertIsNone(guard_accepts(prompt))
            self.assertNotIn(nxt[:40] or "\0", prompt, "the next item stays out of the prompt")

    def test_stress_I1_one_limit_shared(self):
        """Launch and the guard read one constant: changing it moves both."""
        self.assertEqual(guard_rules.PROMPT_MAX, kit._common.PART_PROMPT_MAX)
        prompt = continue_prompt(CM1, step(CM1_NEXT))
        with mock.patch.object(guard_rules, "PROMPT_MAX", len(prompt) - 1), \
                mock.patch.object(kit._common, "PART_PROMPT_MAX", len(prompt) - 1):
            self.assertIsNotNone(guard_accepts(prompt))
            self.assertIn("over the create_session guard's limit", kit._launch.prompt_problem(prompt))

    def test_I3_start_prints_the_checklist_and_checkpoint(self):
        p = step(CM1_NEXT)
        line = kit._launch.continue_line(p)
        self.assertIn("next: 5. Redone 2 times", line)
        self.assertIn("last checkpoint 0123abcd, 2026-12-12 10:44", line)
        brief = kit._resume_core.part(CM1, p, cont=line)
        self.assertIn("continue: checklist 1/2 done", brief)

    def test_stress_I3_nothing_to_say_says_nothing(self):
        self.assertEqual(kit._launch.continue_line({}), "")
        fresh = {"subtasks": [{"n": 1, "title": "first piece", "status": "open"}]}     # launched, nothing done yet
        self.assertEqual(kit._launch.continue_line(fresh), "")
        self.assertNotIn("continue:", kit._resume_core.part(CM1, {}, cont=kit._launch.continue_line({})))

    def test_I5_a_prompt_over_the_limit_is_refused_by_launch_not_printed(self):
        many = [{"github": "anlonlt/harmonize-%d" % i, "name": ""} for i in range(6)]
        prompt = continue_prompt(CM1, step(CM1_NEXT), cons=many)
        self.assertGreater(len(prompt), kit._common.PART_PROMPT_MAX)
        self.assertIn("%d characters" % len(prompt), kit._launch.prompt_problem(prompt))
        self.assertIsNotNone(guard_accepts(prompt), "the guard refuses it too: launch says so first")


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd, *a], check=True, capture_output=True, text=True).stdout.strip()


class BranchTests(unittest.TestCase):
    """A repo with origin/main and a step branch origin/im1 that holds a test main never had."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        r = self.r = self.t.name
        git(r, "init", "-q", "-b", "main")
        git(r, "config", "user.email", "t@t")
        git(r, "config", "user.name", "t")
        os.makedirs(os.path.join(r, "tests"))
        self.write("a.txt", "a")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "base")
        git(r, "update-ref", "refs/remotes/origin/main", "main")
        git(r, "checkout", "-q", "-b", "im1")
        self.write("tests/test_im1_ccr_chats.py", "x")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "im1 work")
        git(r, "update-ref", "refs/remotes/origin/im1", "im1")
        git(r, "checkout", "-q", "main")

    def tearDown(self):
        self.t.cleanup()

    def write(self, rel, s):
        os.makedirs(os.path.dirname(os.path.join(self.r, rel)), exist_ok=True)   # git drops an emptied tests/ on checkout
        with open(os.path.join(self.r, rel), "w") as fh:
            fh.write(s)

    def post(self, *tests):
        return {"status": "stalled", "branch": "im1", "artifacts": list(tests)}

    def gone(self, post, branch="im1"):
        with mock.patch.object(kit._common, "trunk", return_value="main"):
            return kit._launch.nothing_to_continue(post, branch, root=self.r)

    def test_I2_branch_only_test_is_continued(self):
        """im1: its test was never on main, only on its unlanded branch: work to continue."""
        self.assertEqual(self.gone(self.post("tests/test_im1_ccr_chats.py")), "")

    def test_stress_I2_branch_only_test_given_as_a_dict_and_local_branch_only(self):
        self.assertEqual(self.gone(self.post({"path": "tests/test_im1_ccr_chats.py"})), "")
        git(self.r, "update-ref", "-d", "refs/remotes/origin/im1")         # the branch exists only locally
        self.assertEqual(self.gone(self.post("tests/test_im1_ccr_chats.py")), "")

    def test_I4_a_test_gone_from_the_trunk_is_still_replaced(self):
        self.write("tests/test_old.py", "x")
        git(self.r, "add", "-A")
        git(self.r, "commit", "-q", "-m", "old test lands")
        git(self.r, "rm", "-q", "tests/test_old.py")
        git(self.r, "commit", "-q", "-m", "replaced")
        git(self.r, "update-ref", "refs/remotes/origin/main", "main")
        self.assertIn("its code was replaced", self.gone(self.post("tests/test_old.py")))

    def test_stress_I4_missing_from_its_own_branch_too_and_no_branch_at_all(self):
        self.assertIn("its code was replaced", self.gone(self.post("tests/test_nowhere.py")))
        self.assertIn("its code was replaced", self.gone(self.post("tests/test_im1_ccr_chats.py"), branch="no-such"))


class BugStepOwned(unittest.TestCase):
    """R31 at the action, no refusal (asked context-lc1-launch-continue-prints-a-c-261212135000, D8): a new bug step whose
    area an open job owns becomes that job's item, by the command itself."""

    POSTS = {
        "lc1-open-job": {"part": "LC1", "train": "landing", "status": "in progress", "title": "launch --continue",
                         "session_id": "session_01OPEN", "task": "The job's task.", "created_at": "2026-12-12T12:00:00Z",
                         "subtasks": [{"n": 1, "title": "x", "status": "done", "files": ["kit/kitcore/launch.py"]}]},
        "old-done": {"part": "OD1", "train": "web", "status": "complete", "title": "done long ago",
                     "created_at": "2026-12-01T12:00:00Z", "files": ["kit/kitcore/resume.py"]},
    }

    def new(self, train, **kw):
        posts = json.loads(json.dumps(self.POSTS))
        written = []

        def sub(pid, title, status="open", **_):
            rows = posts[pid].setdefault("subtasks", [])
            rows.append({"n": len(rows) + 1, "title": title, "status": status})
            return {"post": pid}

        def write(action, coll, did, doc):
            written.append((action, coll, did, doc))
            if coll == "posts" and did in posts:
                posts[did].update(doc)
            return True
        with mock.patch.object(kit._steps, "_all_posts", return_value=posts), \
                mock.patch.object(kit._steps, "_board_write", side_effect=write), \
                mock.patch.object(kit._guide, "subtask", side_effect=sub), \
                mock.patch.object(kit._posts, "_get_post", side_effect=lambda pid, **_: posts.get(pid)), \
                mock.patch.object(kit._board_git, "artifact_here", return_value=False):
            res = kit._step_new.step_new(train, kw.pop("part", "RZ1"), kw.pop("title", "the land queue skips a red suite"),
                                         task=kw.pop("task", "Fix: the land queue skips a red suite."), **kw)
        return res, written, posts

    def test_I6_bug_step_lands_as_the_open_jobs_item(self):
        res, written, posts = self.new("landing", kind="bug")
        self.assertNotIn("error", res)
        self.assertEqual((res["item_of"], res["item"]), ("lc1-open-job", 2))
        self.assertEqual(posts["lc1-open-job"]["subtasks"][-1]["title"], "RZ1: the land queue skips a red suite")
        self.assertIn("Fix: the land queue skips a red suite.", posts["lc1-open-job"]["task"])
        self.assertTrue(posts["lc1-open-job"]["task"].startswith("The job's task."), "appended, never replaced")
        self.assertEqual(res["message"]["session_id"], "session_01OPEN")
        self.assertFalse([w for w in written if w[0] == "set" and w[1] == "posts"], "no new job's post")

    def test_stress_I6_same_files_on_another_train_and_own_job_makes_a_separate_job(self):
        res, _, _ = self.new("web", kind="bug", task="Fix: kit/kitcore/launch.py drops the branch.")
        self.assertEqual(res["item_of"], "lc1-open-job")
        self.assertIn("launch.py", res["owned_by"]["why"])
        res, written, posts = self.new("landing", kind="bug", own_job="a new area no open job owns")
        self.assertNotIn("item_of", res)
        made = [w for w in written if w[0] == "set" and w[1] == "posts"]
        self.assertEqual(made[0][3].get("own_job"), "a new area no open job owns")
        self.assertEqual(len(posts["lc1-open-job"]["subtasks"]), 1, "the open job is untouched")

    def test_stress_I6_a_feature_or_a_finished_job_is_not_an_item(self):
        res, _, _ = self.new("landing", kind="feature", title="a new board view", task="A new board view.")
        self.assertNotIn("item_of", res)
        res, _, _ = self.new("web", kind="bug", task="Fix: kit/kitcore/resume.py is slow.")
        self.assertNotIn("item_of", res, "a complete job owns nothing")


class SavedOnline(unittest.TestCase):
    """I7: `where --save` on an Artifact board prints the one create that puts the context comment there."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        from kitcore import memory_router
        self.r = memory_router

    def line(self, here=True):
        doc = {"post_id": "lc1", "kind": "context", "text": "his words", "created_at": "2026-12-12T13:50:00Z"}
        self.r._SAVED["context-lc1-1"] = doc
        with mock.patch.object(kit._board_git, "artifact_here", return_value=here), \
                mock.patch.object(kit._board_git, "_art_dir", return_value=self.t.name), \
                mock.patch.object(kit._board_git, "artifact_url", return_value="https://claude.ai/artifact/X"), \
                mock.patch.object(kit._board_git, "_art_prefix", return_value="repos/board/"):
            return self.r.context_line("lc1", "context-lc1-1")

    def test_I7_saved_context_comment_is_sent_to_the_artifact(self):
        line = self.line()
        self.assertIn('"collection": "repos/board/comments"', line)
        self.assertIn('"doc_id": "context-lc1-1"', line)
        f = os.path.join(self.t.name, "out", "comments", "context-lc1-1.json")
        with open(f) as fh:
            self.assertEqual(json.load(fh)["text"], "his words")
        self.assertTrue(os.path.exists(os.path.join(self.t.name, "sent", "comments", "context-lc1-1.json")),
                        "artifact post will not send it twice")

    def test_stress_I7_no_artifact_board_no_call_and_never_twice(self):
        self.assertNotIn("ArtifactData", self.line(here=False))
        self.r._SAVED.pop("context-lc1-1", None)
        with mock.patch.object(kit._board_git, "artifact_here", return_value=True):
            self.assertNotIn("collection", self.r.context_line("lc1", "context-lc1-1"), "no document saved here: no call")


if __name__ == "__main__":
    unittest.main()
