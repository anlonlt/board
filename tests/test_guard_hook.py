"""guard.py (P2.1), the one PreToolUse guard: the board and launch rules (from kit_orchestrator_guard: raw board reads,
hand-written step completions and inline-prompt launches), and the rules P2.1 added (git add of a secret, a planned
write, the send rule moved from kit_say_it_once).

Run via: python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

HOOK = Path(__file__).resolve().parent.parent / "kit" / "hooks" / "guard.py"


class Project(unittest.TestCase):
    """A project with the launch marks, and the guard run on it; no test of its own, so a class built on it repeats none."""

    def setUp(self):
        self.proj = os.path.join(tempfile.mkdtemp(), "proj")   # CL52: a clone made next to it stays in the temp folder
        os.makedirs(os.path.join(self.proj, ".kit"))
        # CL30: a part starts only after `kit.py launch <post>`, which leaves this mark for each prompt below
        for pid in ("cl22", "cl24-orchestrator-guard-gaps", "cl9-x"):
            self.mark(pid)

    def mark(self, pid):
        d = os.path.join(self.proj, ".kit", "run", "launch")
        os.makedirs(d, exist_ok=True)
        json.dump({"prompt": "Your prompt is docs/prompts/%s.md: read it and do it." % pid, "at": time.time()},
                  open(os.path.join(d, pid + ".json"), "w"))

    def pulled(self, *calls, root=None, at=None):
        """M11: what `kit.py artifact pull` printed (its record), so the guard lets those whole-collection reads pass."""
        d = os.path.join(root or self.proj, ".kit", "run", "artifact")
        self.printed([{"action": a, "collection": c, "out_dir": os.path.join(d, "in")} for a, c in calls], root=root)
        if at is not None:
            p = os.path.join(d, "printed.json")
            rec = json.load(open(p))
            rec["at"] = at
            json.dump(rec, open(p, "w"))

    def printed(self, calls, root=None):
        """CL72: what the kit printed last (.kit/run/artifact/printed.json), the only board calls that pass."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("kc_test", os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "kit", "hooks", "kit_config.py"))
        kc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kc)
        kc.ledger_record(os.path.join(root or self.proj, ".kit", "run", "artifact"), calls, "artifact sync")

    def run_hook(self, tool, ti, role="orchestrator", prompt=None):
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_ROLE", "HARMONIZE_ROLE")}
        env["CLAUDE_PROJECT_DIR"] = self.proj
        data = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "session_id": "g-" + uuid.uuid4().hex}
        if role:
            env["KIT_ROLE"] = role
        if prompt is not None:
            tp = os.path.join(self.proj, "t.jsonl")
            open(tp, "w").write(json.dumps({"type": "user", "message": {"content": prompt}}) + "\n")
            data["transcript_path"] = tp
        r = subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(data), capture_output=True, text=True,
                           env=env, timeout=30)
        return r.returncode, r.stderr


class OrchestratorGuard(Project):
    def test_raw_reads(self):
        """CL91: the one board rule: a read goes to files and a list or query is bounded; nothing else is policed."""
        rc, err = self.run_hook("ArtifactData", {"action": "list", "collection": "posts", "url": "u"})
        self.assertEqual(rc, 2)
        self.assertIn("out_dir", err)
        rc, _ = self.run_hook("ArtifactData", {"action": "query", "collection": "repos/board/comments", "query": {"limit": 1000}})
        self.assertEqual(rc, 2)
        self.assertEqual(self.run_hook("ArtifactData", {"action": "list", "collection": "posts", "out_dir": "/tmp/x"})[0], 2)
        self.assertEqual(self.run_hook("ArtifactData", {"action": "list", "collection": "posts", "out_dir": "/tmp/x",
                                                        "query": {"limit": 50}})[0], 0)
        self.assertEqual(self.run_hook("ArtifactData", {"action": "query", "collection": "comments", "out_dir": "/tmp/x",
                                                        "query": {"where": [["thread_id", "==", "t"]], "limit": 1}})[0], 0)
        self.assertEqual(self.run_hook("ArtifactData", {"action": "get", "collection": "posts", "doc_id": "X"})[0], 2)
        self.assertEqual(self.run_hook("ArtifactData", {"action": "get", "collection": "posts", "doc_id": "X",
                                                        "out_dir": "/tmp/x"})[0], 0)

    def test_launches(self):
        rc, err = self.run_hook("mcp__claude-code-remote__create_session", {"prompt": "Do CL22: keep permissions...", "title": "CL22"})
        self.assertEqual(rc, 2)
        self.assertIn("docs/prompts/<id>.md", err)
        for ti in ({"prompt": "Your prompt is docs/prompts/cl22.md: read it and do it."},
                   {"prompt": "Read .kit/claude-cli/orchestrator.md and start as the orchestrator: you are 53.",
                    "tags": ["orchestrator"]},
                   {"prompt": "Your prompt is .kit/claude-cli/clerk.md: read it and follow it.", "tags": ["board-clerk"]},
                   {"prompt": "Your prompt is .kit/run/review-cl22.md: read it and do it.", "title": "CR-CL22 review",
                    "tags": ["review"]}):
            self.assertEqual(self.run_hook("mcp__claude-code-remote__create_session", ti)[0], 0, ti)

    def test_inline_prompt_naming_a_path_is_refused(self):
        """CL24 gap 1: a long prompt that merely names docs/prompts/ is still an inline prompt."""
        cs = "mcp__claude-code-remote__create_session"
        long_one = "Do CL24: fix the guard. " + "Keep every hold, test it first. " * 20 + "See docs/prompts/cl24.md."
        rc, err = self.run_hook(cs, {"prompt": long_one, "title": "CL24"})
        self.assertEqual(rc, 2)
        self.assertIn("400", err)
        rc, _ = self.run_hook(cs, {"prompt": "Read docs/prompts/cl24.md, then also rewrite the hook inline as follows."})
        self.assertEqual(rc, 2)
        too_long = "Your prompt is docs/prompts/cl24.md: read it and do it. " + "Also: " + "x" * 400
        self.assertEqual(self.run_hook(cs, {"prompt": too_long})[0], 2)
        ok = "Your prompt is docs/prompts/cl24-orchestrator-guard-gaps.md: read it and do it."
        self.assertEqual(self.run_hook(cs, {"prompt": ok, "title": "CL24"})[0], 0)

    def test_title_does_not_bypass(self):
        """CL24 gap 2: only tags pass; a title saying review/clerk/orchestrator does not."""
        cs = "mcp__claude-code-remote__create_session"
        for title in ("CR-CL22 review", "Harmonize board clerk", "Harmonize orchestrator"):
            self.assertEqual(self.run_hook(cs, {"prompt": "Do CL22 inline...", "title": title})[0], 2, title)
        # CL30: nor does a tag any more, with an inline prompt (test_cl30_kit_scripts: what each tag's prompt must be)
        for tag in ("review", "board-clerk", "orchestrator"):
            self.assertEqual(self.run_hook(cs, {"prompt": "Do CL22 inline...", "tags": [tag]})[0], 2, tag)

    def test_its_subagents_pass(self):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.proj, KIT_ROLE="orchestrator")
        data = {"tool_name": "ArtifactData", "tool_input": {"action": "list", "collection": "posts"}, "agent_id": "a1",
                "agent_type": "board-cards", "session_id": "s"}
        r = subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(data), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)

    def test_only_the_orchestrator(self):
        # CL30: the board rules hold every session (a part's raw dump is refused too); the launch rules stay the
        # orchestrator's, and it is still recognised without KIT_ROLE
        self.assertEqual(self.run_hook("ArtifactData", {"action": "list", "collection": "posts"}, role="part")[0], 2)
        cs, inline = "mcp__claude-code-remote__create_session", {"prompt": "Do CL9 inline, all of it."}
        self.assertEqual(self.run_hook(cs, inline, role="part")[0], 0)
        # no KIT_ROLE: recognised from its launch prompt (Harmonize's "you are the fiftieth orchestrator")
        rc, _ = self.run_hook(cs, inline, role="", prompt="Harmonize: you are the fiftieth orchestrator, after orchestrator 49.")
        self.assertEqual(rc, 2)
        rc, _ = self.run_hook(cs, inline, role="", prompt="Your prompt is docs/prompts/cl9.md: read it and do it.")
        self.assertEqual(rc, 0)


class LaunchRepo(Project):
    """CL26 item 3 (the owner, via orchestrator 51): a part's session must clone the repo that holds its step. CL25 and
    CL26 (train `cli`, on the attached board `board` = anlonlt/board) were launched with source_url anlonlt/harmonize
    and could not push their work. The guard refuses a create_session whose source_url is not the step's repo (its
    post on an attached board, in the local copy) or not a repo holding the named prompt file."""
    CS = "mcp__claude-code-remote__create_session"
    PROMPT = "Your prompt is docs/prompts/cl9-x.md: read it and do it."

    def setUp(self):
        super().setUp()
        json.dump({"project": "Harmonize", "kit": {"github": "anlonlt/harmonize"}},
                  open(os.path.join(self.proj, ".kit", "config.json"), "w"))
        os.makedirs(os.path.join(self.proj, "docs", "prompts"))
        os.environ.pop("KIT_ARTIFACT_DIR", None)
        self.art = os.path.join(self.proj, ".kit", "run", "artifact", "in")

    def attach_board(self, post_id=None):
        idx = os.path.join(self.art, "kit_repos", "_index.json")
        os.makedirs(os.path.dirname(idx))
        json.dump({"repos": [{"id": "board", "name": "board", "github": "anlonlt/board"}]}, open(idx, "w"))
        if post_id:
            pp = os.path.join(self.art, "repos", "board", "posts", post_id + ".json")
            os.makedirs(os.path.dirname(pp))
            json.dump({"id": post_id, "data": {"train": "cli", "part": "CL9"}, "version": 1}, open(pp, "w"))

    def launch(self, src):
        ti = {"prompt": self.PROMPT, "title": "CL9"}
        if src:
            ti["source_url"] = src
        return self.run_hook(self.CS, ti)

    def test_a_step_on_an_attached_board_launches_from_that_repo(self):
        self.attach_board("cl9-x")
        rc, err = self.launch("https://github.com/anlonlt/harmonize")
        self.assertEqual(rc, 2, err)
        self.assertIn("anlonlt/board", err)
        self.assertEqual(self.launch("https://github.com/anlonlt/board")[0], 0)
        self.assertEqual(self.launch("anlonlt/board.git")[0], 0)

    def test_a_prompt_in_this_repo_launches_from_this_repo(self):
        open(os.path.join(self.proj, "docs", "prompts", "cl9-x.md"), "w").write("x\n")
        other = os.path.join(os.path.dirname(self.proj), "other")       # a clone next to it, without the prompt
        os.makedirs(os.path.join(other, ".git"), exist_ok=True)
        cfg = json.load(open(os.path.join(self.proj, ".kit", "config.json")))
        cfg["portfolio"] = [{"name": "other", "github": "anlonlt/other", "path": other}]
        json.dump(cfg, open(os.path.join(self.proj, ".kit", "config.json"), "w"))
        rc, err = self.launch("https://github.com/anlonlt/other")
        self.assertEqual(rc, 2, err)
        self.assertIn("docs/prompts/cl9-x.md", err)
        self.assertEqual(self.launch("https://github.com/anlonlt/harmonize")[0], 0)
        self.assertEqual(self.launch(None)[0], 0)

    def test_unknown_step_and_no_clone_passes(self):
        self.attach_board()
        self.assertEqual(self.launch("https://github.com/anlonlt/board")[0], 0)   # nothing here to check against



class AddedInP21(Project):
    """What P2.1 put in the guard beyond the three hooks it replaces."""

    def bash(self, cmd, role="part"):
        return self.run_hook("Bash", {"command": cmd}, role=role)

    def test_git_add_of_a_secret_is_refused(self):
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        for f in (".env", "deploy.pem", "app/keystore.properties"):
            os.makedirs(os.path.dirname(os.path.join(self.proj, f)), exist_ok=True)
            open(os.path.join(self.proj, f), "w").write("x")
            rc, err = self.bash("git add " + f)
            self.assertEqual(rc, 2, f)
            self.assertIn("never lets in", err)
        rc, err = self.bash("git -C %s add -A" % self.proj)
        self.assertEqual(rc, 2, err)
        self.assertEqual(self.bash("git add README.md")[0], 0)

    def test_send_rule_moved_here(self):
        send = "mcp__claude-code-remote__send_message"
        self.assertEqual(self.run_hook(send, {"message": "Done. Check post cl22."})[0], 0)
        rc, err = self.run_hook(send, {"message": "x" * 201})
        self.assertEqual(rc, 2)
        self.assertIn("characters", err)
        self.assertEqual(self.run_hook(send, {"message": "a\n| x | y |\n"})[0], 2)
        self.assertEqual(self.run_hook(send, {"message": "Board comment from the owner " + "x" * 900})[0], 0)
        self.assertEqual(self.run_hook(send, {"message": "Should I push it?"})[0], 2)

    def test_a_planned_write_passes_and_a_hand_completion_does_not(self):
        """§ 3.4 rule 3b: a completion of a step post passes only as a write the kit planned."""
        w = {"action": "update", "collection": "posts", "doc_id": "cl22-x",
             "data": {"train": "t", "part": "CL22", "status": "complete"}}
        rc, err = self.run_hook("ArtifactData", w, role="part")
        self.assertEqual(rc, 2, err)
        self.assertIn("completes a step", err)
        out = os.path.join(self.proj, ".kit", "run", "artifact", "out")
        os.makedirs(out, exist_ok=True)
        json.dump({"at": "now", "calls": [{"action": "update", "collection": "posts", "doc_id": "cl22-x"}]},
                  open(os.path.join(out, "done-plan.json"), "w"))
        self.assertEqual(self.run_hook("ArtifactData", w, role="part")[0], 0)

    def test_the_destructive_rules_hold_for_the_owner_too(self):
        self.assertEqual(self.bash("git reset --hard", role="owner")[0], 2)
        self.assertEqual(self.bash("rm -rf src", role="owner")[0], 2)
        self.assertEqual(self.bash("rm -rf /tmp/x", role="owner")[0], 0)


if __name__ == "__main__":
    unittest.main()
