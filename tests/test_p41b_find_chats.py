"""P4.1b: past chats are searchable everywhere; claims of absence are searched first.

- the chat log (usage.py, at Stop) holds the owner's words and the replies and no tool output; a planted secret is
  removed; `push` carries it to the kit-usage branch under chats/
- `kit.py find` finds a comment filed under another id (by its text, in the board's history), a commit on an unmerged
  branch and a chat-log line, and lists where it looked
- the end-of-turn reminder fires on an unquoted decision and not on a quoted one
- usage read across sessions: a run of commands repeated in 3+ sessions is one line of the orchestrator's brief
- the review flags a claim of absence that names no search
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402
from kitcore import distil, find, review  # noqa: E402

_s = importlib.util.spec_from_file_location("usage_p41b", os.path.join(ROOT, "scripts", "usage.py"))
usage = importlib.util.module_from_spec(_s)
_s.loader.exec_module(usage)
TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          capture_output=True, text=True, check=True).stdout.strip()


def transcript(path, turns):
    with open(path, "w", encoding="utf-8") as fh:
        for t in turns:
            fh.write(json.dumps(t) + "\n")


def owner(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def said(text, tool=None):
    c = [{"type": "text", "text": text}] if text else []
    if tool:
        c.append({"type": "tool_use", "id": "t1", "name": "Bash", "input": tool})
    return {"type": "assistant", "message": {"role": "assistant", "content": c}}


def result(text):
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": text}]},
            "toolUseResult": {"stdout": text}}


class ChatLog(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="p41b-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.tp = os.path.join(self.d, "s.jsonl")
        transcript(self.tp, [owner("Keep the drop box on every card, please."), said("I will check the cards.", {"command": "ls"}),
                             result("SECRET-TOOL-OUTPUT card1 card2"), said("Done: every card has its drop box. Token " + TOKEN),
                             {"type": "user", "isMeta": True, "message": {"content": "<system-reminder>x</system-reminder>"}}])

    def test_the_log_holds_his_words_and_the_replies_and_no_tool_output(self):
        md = usage.chat_markdown(self.tp, "s1")
        self.assertIn("Keep the drop box on every card, please.", md)
        self.assertIn("I will check the cards.", md)
        self.assertNotIn("SECRET-TOOL-OUTPUT", md)
        self.assertNotIn("system-reminder", md)

    def test_a_planted_secret_is_removed(self):
        md = usage.chat_markdown(self.tp, "s1")
        self.assertNotIn(TOKEN, md)
        self.assertIn("[secret removed]", md)

    def test_push_carries_the_chat_to_the_usage_branch(self):
        repo, bare = os.path.join(self.d, "r"), os.path.join(self.d, "o.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        git(repo, "remote", "add", "origin", bare)
        p = usage.save_chat(repo, self.tp, {"session_id": "s1", "started": "2026-12-09T01:00:00Z"})
        self.assertTrue(p.endswith("2026-12-09-s1.md"), p)
        out = usage.push(repo, [{"session_id": "s1", "started": "2026-12-09T01:00:00Z"}])
        self.assertIn("pushed", out)
        files = subprocess.run(["git", "--git-dir", bare, "ls-tree", "-r", "--name-only", "kit-usage"], capture_output=True, text=True).stdout
        self.assertIn("chats/2026-12-09-s1.md", files)
        self.assertIn("usage/2026-12-09.jsonl", files)


class Find(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="p41b-find-")
        self.addCleanup(shutil.rmtree, self.d, True)
        bare, self.r = os.path.join(self.d, "o.git"), os.path.join(self.d, "r")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        os.makedirs(self.r)
        r = self.r
        git(r, "init", "-q", "-b", "main")
        git(r, "remote", "add", "origin", bare)
        open(os.path.join(r, "a.py"), "w").write("x = 1\n")
        git(r, "add", "-A"); git(r, "commit", "-qm", "base"); git(r, "push", "-q", "origin", "main")
        git(r, "checkout", "-qb", "side")
        open(os.path.join(r, "b.py"), "w").write("y = 2\n")
        git(r, "add", "-A"); git(r, "commit", "-qm", "the purple ledger idea"); git(r, "push", "-q", "origin", "side")
        git(r, "checkout", "-q", "--orphan", "board-mirror")
        git(r, "rm", "-rqf", ".")
        os.makedirs(os.path.join(r, "board", "comments"))
        open(os.path.join(r, "board", "comments", "c-old.json"), "w").write('{"text": "move the amber switch to the header"}\n')
        git(r, "add", "-A"); git(r, "commit", "-qm", "board")
        os.rename(os.path.join(r, "board", "comments", "c-old.json"), os.path.join(r, "board", "comments", "c-new.json"))
        open(os.path.join(r, "board", "comments", "c-new.json"), "w").write('{"text": "header done"}\n')
        git(r, "add", "-A"); git(r, "commit", "-qm", "board 2"); git(r, "push", "-q", "origin", "board-mirror")
        git(r, "checkout", "-q", "main")
        git(r, "fetch", "-q", "origin")
        os.makedirs(os.path.join(r, ".kit", "run", "chats"))
        open(os.path.join(r, ".kit", "run", "chats", "2026-12-08-s9.md"), "w").write("## Owner\n\nthe teal drawer stays closed\n")

    def run_find(self, words):
        return find.find(words.split(), root=self.r, home=self.d)

    def test_find_reaches_a_rewritten_comment_an_unmerged_commit_and_a_chat_line_and_says_where_it_looked(self):
        res = self.run_find("amber switch")
        self.assertTrue([h for h in res["hits"] if "history" in h[0]], res)
        res = self.run_find("purple ledger")
        self.assertTrue([h for h in res["hits"] if "commit messages" in h[0]], res)
        res = self.run_find("teal drawer")
        self.assertTrue([h for h in res["hits"] if "chat logs" in h[0]], res)
        txt = find.find_text(self.run_find("nothing like this anywhere"))
        self.assertIn("Searched: the board now", txt)
        self.assertIn("the chat logs", txt)
        self.assertIn("not found in", txt)


class Reminder(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="p41b-rem-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.tp = os.path.join(self.d, "t.jsonl")

    def test_an_unquoted_decision_is_said_once_and_a_quoted_one_is_not(self):
        transcript(self.tp, [owner("From now on, never open a second board tab on the phone."), said("Understood.")])
        self.assertIn("decision or a rule", usage.unquoted_decision(self.tp))
        transcript(self.tp, [owner("From now on, never open a second board tab on the phone."),
                             said("", {"command": "kit.py ledger observe --quote 'From now on, never open a second board tab on the phone.'"})])
        self.assertEqual(usage.unquoted_decision(self.tp), "")
        transcript(self.tp, [owner("What time is it there?"), said("Noon.")])
        self.assertEqual(usage.unquoted_decision(self.tp), "")


class UsageAcrossSessions(unittest.TestCase):
    def test_a_run_repeated_in_three_sessions_is_one_line(self):
        rows = [{"session_id": "s%d" % i, "cmd_seq": [["kit resume", 0], ["board_cli get", 0], ["kit land", 0]]} for i in range(3)]
        lines = distil.usage_lines(root=ROOT, rows=rows)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("3 sessions", lines[0])
        self.assertEqual(distil.usage_lines(root=ROOT, rows=rows[:2]), [])


class AbsenceFlagged(unittest.TestCase):
    def test_a_claim_of_absence_with_no_search_is_a_finding(self):
        p = {"_id": "x1", "lead": "R1's probe tiers were never planned. The cache is new."}
        self.assertIn("absence claimed: R1's probe tiers were never planned.", review.review_brief(p))
        p = {"_id": "x1", "lead": "R1's probe tiers were never planned (searched with kit.py find: the plan, the board)."}
        self.assertNotIn("absence claimed", review.review_brief(p))


if __name__ == "__main__":
    unittest.main()
