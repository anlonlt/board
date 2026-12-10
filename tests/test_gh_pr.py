"""scripts/gh_pr.py (N5's first debt, 2026-12-09): a PR opened, edited, found, shown and merged by one script, never
by hand-built JSON and curl. No network: the API is a fake that records each call."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import gh_pr  # noqa: E402

PR = {"number": 9, "html_url": "https://github.com/o/r/pull/9", "state": "open", "title": "t",
      "head": {"ref": "feat", "sha": "abc123"}, "base": {"ref": "main"}, "mergeable_state": "clean"}


class Fake:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, method, path, body=None, tok=None):
        self.calls.append((method, path, body, tok))
        return self.replies.pop(0)


def run(argv, replies):
    fake = Fake(replies)
    out = []
    with mock.patch.object(gh_pr, "call", fake), mock.patch.object(gh_pr, "token", return_value="TOKEN-SECRET-123"), \
            mock.patch.object(gh_pr, "origin_repo", return_value="o/r"), \
            mock.patch("builtins.print", lambda s: out.append(s)):
        rc = gh_pr.main(argv)
    return rc, json.loads(out[-1]), fake.calls


class GhPr(unittest.TestCase):
    def test_repo_of_https_and_ssh(self):
        self.assertEqual(gh_pr.repo_of("https://github.com/anlonlt/board.git"), "anlonlt/board")
        self.assertEqual(gh_pr.repo_of("git@github.com:anlonlt/board.git\n"), "anlonlt/board")
        self.assertEqual(gh_pr.repo_of("https://gitlab.com/a/b"), "")

    def test_open_with_a_body_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
            fh.write("the body")
        self.addCleanup(os.remove, fh.name)
        rc, out, calls = run(["open", "--head", "feat", "--title", "t", "--body-file", fh.name], [(201, PR)])
        self.assertEqual(rc, 0)
        self.assertEqual(out["number"], 9)
        self.assertEqual(calls[0][:2], ("POST", "/repos/o/r/pulls"))
        self.assertEqual(calls[0][2], {"title": "t", "head": "feat", "base": "main", "body": "the body"})
        self.assertEqual(calls[0][3], "TOKEN-SECRET-123")

    def test_merge_is_pinned_to_the_head_it_read(self):
        rc, out, calls = run(["merge", "9"], [(200, PR), (200, {"merged": True, "sha": "m1"})])
        self.assertEqual(rc, 0)
        self.assertEqual(calls[1][:2], ("PUT", "/repos/o/r/pulls/9/merge"))
        self.assertEqual(calls[1][2]["sha"], "abc123")
        self.assertEqual(out["pinned_head"], "abc123")

    def test_a_short_sha_is_resolved_before_the_merge(self):
        full = "d" * 40
        with mock.patch.object(gh_pr.common, "git", return_value=mock.Mock(returncode=0, stdout=full + "\n")):
            rc, out, calls = run(["merge", "9", "--sha", "ddddddd"], [(200, {"merged": True, "sha": "m1"})])
        self.assertEqual(calls[0][2]["sha"], full)
        with mock.patch.object(gh_pr.common, "git", return_value=mock.Mock(returncode=1, stdout="")):
            rc, out, calls = run(["merge", "9", "--sha", "nothere"], [])
        self.assertEqual((rc, calls), (1, []))

    def test_a_refusal_is_said_with_githubs_message(self):
        rc, out, _ = run(["open", "--head", "feat", "--title", "t"],
                         [(403, {"message": "Resource not accessible by personal access token"})])
        self.assertEqual(rc, 1)
        self.assertIn("personal access token", out["message"])

    def test_edit_needs_something_to_change_and_find_names_the_owner(self):
        rc, out, calls = run(["edit", "9"], [])
        self.assertEqual(rc, 1)
        self.assertEqual(calls, [])
        rc, out, calls = run(["find", "--head", "feat"], [(200, [PR])])
        self.assertEqual(calls[0][1], "/repos/o/r/pulls?state=all&head=o:feat")
        self.assertEqual(out[0]["head_sha"], "abc123")

    def test_comment_posts_on_the_pr_and_needs_a_body(self):
        rc, out, calls = run(["comment", "7", "--body", "verified"], [(201, {"html_url": "https://github.com/o/r/pull/7#c1"})])
        self.assertEqual(rc, 0)
        self.assertEqual(calls[0][:3], ("POST", "/repos/o/r/issues/7/comments", {"body": "verified"}))
        rc, out, calls = run(["comment", "7"], [])
        self.assertEqual((rc, calls), (1, []))

    def test_list_the_open_prs(self):
        rc, out, calls = run(["list"], [(200, [PR, dict(PR, number=10)])])
        self.assertEqual(calls[0][1], "/repos/o/r/pulls?state=open&per_page=100")
        self.assertEqual([p["number"] for p in out], [9, 10])

    def test_the_token_is_never_printed(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "secret-xyz"}):
            self.assertEqual(gh_pr.token(), "secret-xyz")
        rc, out, _ = run(["show", "9"], [(200, PR)])
        self.assertNotIn("TOKEN-SECRET-123", json.dumps(out))


if __name__ == "__main__":
    unittest.main()
