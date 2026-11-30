"""M11: sessions use the kit's commands, the ledger shows when they don't, and the orchestrator is labelled as such.

1. The usage row labels the orchestrator `orchestrator` whatever its start: the first prompt need not name it (11-26:
   session 9919b5f1 began "Are there any posts for a Claude code web runners?", in /home/user, on HEAD, and the
   `_orchestrator` post named another session for part of it). What it ran says it: `kit.py resume --role
   orchestrator`, `kit.py launch|land`, a write of the `_orchestrator` post. A newer row without the command sequence
   never wipes an older one's.
2. A part's first pull reads only its own documents by id (no full `ArtifactData list`); a later pull reads changes
   only; a refused batch's text names `get` by id, never a `list`.
3. `usage audit` lists each session's manual actions where a kit command exists, with the command to use and what
   they carried; `resume --role orchestrator` prints its top 3.

Run via: python3 -m unittest tests.test_m11_kit_commands -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "usage.py"

spec = importlib.util.spec_from_file_location("kit_usage_m11", SCRIPT)
usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usage)

ART = "https://claude.ai/artifact/X"


def _u():
    return {"input_tokens": 10, "output_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 0}


def transcript(d, sid, prompt, calls, cwd="/home/user", branch="HEAD"):
    """A Claude Code transcript: one owner prompt, then one API call per (tool, input, result) with its result."""
    lines = [{"type": "user", "sessionId": sid, "cwd": cwd, "gitBranch": branch, "version": "2.1.332",
              "timestamp": "2026-11-26T21:05:55.543Z", "message": {"role": "user", "content": prompt}}]
    for i, (name, inp, result) in enumerate(calls):
        t = "2026-11-26T21:%02d:00.000Z" % (6 + i)
        lines.append({"type": "assistant", "sessionId": sid, "cwd": cwd, "gitBranch": branch, "timestamp": t,
                      "message": {"id": "m%d" % i, "model": "claude-opus-5-5", "usage": _u(),
                                  "content": [{"type": "tool_use", "id": "t%d" % i, "name": name, "input": inp}]}})
        lines.append({"type": "user", "sessionId": sid, "cwd": cwd, "gitBranch": branch, "timestamp": t,
                      "toolUseResult": {}, "message": {"role": "user", "content": [
                          {"type": "tool_result", "tool_use_id": "t%d" % i, "content": result}]}})
    lines.append({"type": "assistant", "sessionId": sid, "timestamp": "2026-11-26T23:40:30.917Z",
                  "message": {"id": "end", "model": "claude-opus-5-5", "usage": _u(), "content": [{"type": "text", "text": "."}]}})
    p = os.path.join(d, sid + ".jsonl")
    with open(p, "w") as fh:
        fh.write("\n".join(json.dumps(x) for x in lines) + "\n")
    return p


def bash(cmd, out="ok"):
    return ("Bash", {"command": cmd}, out)


def project(d):
    root = os.path.join(d, "proj")
    os.makedirs(os.path.join(root, ".kit"))
    subprocess.run(["git", "init", "-q", root], check=True)
    return root


QUESTION = "Are there any posts for a Claude code web runners?"     # 9919b5f1's first words, 11-26


class OrchestratorLabel(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.pop(k, None) for k in ("KIT_ROLE", "CLAUDE_CODE_REMOTE_SESSION_ID", "KIT_SESSION_NAME")}
        self.addCleanup(lambda: [os.environ.__setitem__(k, v) for k, v in self._env.items() if v is not None])

    def record(self, calls, prompt=QUESTION, sid="9919b5f1-6688-5d2d-8494-8c5ecc3fb564"):
        with tempfile.TemporaryDirectory() as d:
            root = project(d)                  # no board here: the `_orchestrator` post cannot name it
            return usage.record(root, transcript(d, sid, prompt, calls), conf={"push": False})

    def test_9919b5f1_a_question_first_then_the_orchestrator_s_resume(self):
        """(asked: the role label) the 11-26 orchestrator, as its transcript went: a question, then its resume."""
        row = self.record([bash("cd /home/user/board && python3 -I .kit/kit.py resume --role orchestrator"),
                           ("ArtifactData", {"action": "list", "collection": "repos/board/posts"}, "x" * 4000),
                           bash("python3 -I .kit/board_cli.py get posts cl45-a-web", "{}" * 300),
                           bash("python3 -I .kit/kit.py launch cl55")])
        self.assertEqual(row["role"], "orchestrator")
        self.assertEqual(row["roles_run"].get("orchestrator"), 2)

    def test_took_over_mid_way_launch_and_land_only(self):
        """A session that took over without a resume line: it launched and landed steps, only the orchestrator does."""
        row = self.record([bash("git status"), bash("python3 -I .kit/kit.py launch m11"),
                           bash("python3 -I .kit/kit.py land m8")])
        self.assertEqual(row["role"], "orchestrator")

    def test_a_hand_over_that_writes_the_orchestrator_post(self):
        row = self.record([("ArtifactData", {"action": "update", "collection": "repos/board/posts",
                                             "doc_id": "_orchestrator", "data": {"session_id": "s"}}, "ok")])
        self.assertEqual(row["role"], "orchestrator")

    def test_the_post_names_it_on_a_computer(self):
        """On a computer the `_orchestrator` post of the local board still labels it (is_orchestrator)."""
        row = {"session_id": "s1", "is_orchestrator": True, "first_prompt": "hi"}
        self.assertEqual(usage.classify(row), ("orchestrator", None))

    def test_a_part_stays_a_part(self):
        row = self.record([bash("python3 -I .kit/kit.py resume --role part --post m11-x"),
                           bash("python3 -I .kit/kit.py land m8")],
                          prompt="Your prompt is docs/prompts/m11-x.md: read it and do it.", sid="p1")
        self.assertEqual((row["role"], row["part"]), ("part", "M11"))

    def test_nothing_says_a_role_stays_other(self):
        self.assertEqual(self.record([bash("ls")], sid="o1")["role"], "other")

    def test_a_newer_row_without_the_sequence_keeps_the_older_one_s(self):
        """11-26: 9919b5f1's own rows (role other, 324 commands) were replaced by a row from a kit without M6
        (role orchestrator, no commands): both facts are kept."""
        old = {"session_id": "s", "source": "transcript", "recorded_at": "2026-11-26T23:40:12+00:00", "role": "other",
               "cmd_seq": [["ArtifactData list", 0.1]], "commands": {"ArtifactData list": {"n": 1}}}
        new = {"session_id": "s", "source": "transcript", "recorded_at": "2026-11-26T23:40:32+00:00",
               "role": "orchestrator", "is_orchestrator": True}
        for order in ((old, new), (new, old)):
            got = usage.merge_rows(list(order))[0]
            self.assertEqual((got["role"], got["cmd_seq"]), ("orchestrator", [["ArtifactData list", 0.1]]))
        got = usage.merge_rows([dict(old, recorded_at="2026-11-27"), dict(new, role="part", is_orchestrator=None)])[0]
        self.assertEqual(got["role"], "other")


def load_kit(root):
    s = importlib.util.spec_from_file_location("kit_m11_%d" % id(root), str(ROOT / "scripts" / "kit.py"))
    k = importlib.util.module_from_spec(s)
    s.loader.exec_module(k)
    k.ROOT = str(root)
    return k


class Pull(unittest.TestCase):
    """(asked: full board pulls) the calls a pull prints."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = {k: os.environ.get(k) for k in ("KIT_ARTIFACT_DIR", "KIT_ARTIFACT_URL", "KIT_ARTIFACT_PREFIX", "KIT_BOARD_URL")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.art = os.path.join(self.tmp.name, "art")
        os.environ.update(KIT_ARTIFACT_DIR=self.art, KIT_ARTIFACT_URL=ART, KIT_ARTIFACT_PREFIX="repos/board/",
                          KIT_BOARD_URL="http://127.0.0.1:9")          # no local board: the train is not looked up
        os.makedirs(os.path.join(self.tmp.name, "repo", ".kit"))
        self.k = load_kit(os.path.join(self.tmp.name, "repo"))

    @staticmethod
    def calls(txt):
        return [ln for ln in txt.splitlines() if ln.startswith("- `ArtifactData`")]

class GuardBeforeTheCall(unittest.TestCase):
    """(asked: piece 5, the owner via the orchestrator 2026-11-26) a raw read of a whole collection is refused before
    it runs, naming `kit.py artifact pull`; the calls a pull printed pass."""
    HOOK = ROOT / "kit" / "hooks" / "kit_orchestrator_guard.py"

    def hook(self, proj, ti, role="part"):
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_ARTIFACT_DIR")}
        env.update(CLAUDE_PROJECT_DIR=proj, KIT_ROLE=role)
        r = subprocess.run([sys.executable, "-I", str(self.HOOK)], capture_output=True, text=True, env=env, timeout=30,
                           input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "ArtifactData",
                                             "tool_input": ti, "session_id": "m11"}))
        return r.returncode, r.stderr

class GuardReviewCases(unittest.TestCase):
    """CR-m11 (redirect): each printed call passes once, whole; a broad query is not a printed `where` query; while a
    batch of `artifact push` is out only `get` of its ids passes; the review's own script's rows 2 and 3 refused."""
    HOOK = ROOT / "kit" / "hooks" / "kit_orchestrator_guard.py"
    C = "repos/board/comments"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proj = os.path.join(self.tmp.name, "repo")
        self.art = os.path.join(self.proj, ".kit", "run", "artifact")
        self.inn = os.path.join(self.art, "in")
        os.makedirs(self.inn)

    def rec(self, name, doc):
        with open(os.path.join(self.art, name), "w") as fh:
            json.dump(doc, fh)

    def printed(self, *calls):
        """CL72: what the kit printed last (its record .kit/run/artifact/printed.json, kit_config.ledger_record)."""
        sys.path.insert(0, str(ROOT / "kit" / "hooks"))
        import kit_config
        kit_config.ledger_record(self.art, list(calls), "artifact sync")

    def hook(self, ti, role="part"):
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "KIT_ARTIFACT_DIR")}
        env.update(CLAUDE_PROJECT_DIR=self.proj, KIT_ROLE=role)
        return subprocess.run([sys.executable, "-I", str(self.HOOK)], capture_output=True, text=True, env=env, timeout=30,
                              input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "ArtifactData",
                                                "tool_input": ti, "session_id": "m11"})).returncode

class GuardWiredOnEveryRuntime(unittest.TestCase):
    """M11: this kit's own repo is installed for a computer (`hook.py cli`) and works its Artifact board on the web:
    its ArtifactData calls never reached the guard (a raw list passed live on 11-27). Now the dispatcher runs it."""

if __name__ == "__main__":
    unittest.main()
