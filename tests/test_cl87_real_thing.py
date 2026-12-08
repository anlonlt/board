#!/usr/bin/env python3
"""CL87: CL77 on the real thing (review CR-train-reviews-4, redirect).

1. Harmonize's four hooks that do a kit hook's job (.claude/hooks say_it_once.py, stop.sh, session-start.sh,
   pre-compact.sh) are folded at `install.py --update` when they add nothing to the kit's hook, kept on purpose with
   kit.forks.keep, or refused with what differs; every update prints how many were left unfolded and unkept.
2. A part's first `resume --role part` records its bytes and which false alarm fired (CL77's live trial) on its post.
3. resume --role part reads one branch (the step's) and one commit count (against origin/<trunk>), so "Where to work"
   and its first line agree, and "no commits ahead of trunk" never follows a list of them.

The hooks below are Harmonize-shaped (its files are in Harmonize, not here); the real run on Harmonize is the
orchestrator's. Each test is named for its intent case (I1..I6) with an adversarial `test_stress_` twin.
Run via: python3 -m unittest tests.test_cl87_real_thing -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import atexit as _ax
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="kit-xdg-")
_ax.register(shutil.rmtree, os.environ["XDG_CONFIG_HOME"], True)   # CL11: the machine token never in the real ~/.config
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_handoff import ROOT, kit  # noqa: E402

ROOT = Path(ROOT)
ENV = dict(os.environ, KIT_NO_FUNNEL="1")
_spec = importlib.util.spec_from_file_location("kit_forks_cl87", ROOT / "kit" / "forks.py")
forks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(forks)

KIT_HOOKS = ROOT / "kit" / "hooks"
# Sentences the kit's own hooks say (an older copy of them is what Harmonize runs)
SAY = "What a message between sessions must not carry (CL38): a table, a quoted block or a code block."
COMPACT = "COMPACTED: your context is a summary. Start again from the resume of your role, not from it."
HARMONIZE = {
    "say_it_once.py": ('#!/usr/bin/env python3\n"""Stop: say it once (Harmonize\'s copy)."""\nimport json\nimport sys\n\n\n'
                       'def main():\n    data = json.load(sys.stdin)\n    if len(data.get("last", "")) > 600:\n'
                       '        print(json.dumps({"decision": "block", "reason": "%s"}))\n\n\n'
                       'if __name__ == "__main__":\n    main()\n' % SAY),
    "stop.sh": '#!/bin/bash\n# Stop: the kit\'s end of session\ninput=$(cat)\npython3 -I "$CLAUDE_PROJECT_DIR/.kit/end_session.py" --check\nexit 0\n',
    "session-start.sh": '#!/bin/bash\n# SessionStart: the kit\'s freshness line\npython3 -I "$CLAUDE_PROJECT_DIR/.kit/kit.py" fresh\nexit 0\n',
    "pre-compact.sh": '#!/bin/bash\n# PreCompact: hand over\necho "%s"\nexit 0\n' % COMPACT,
}
EVENTS = {"say_it_once.py": "Stop", "stop.sh": "Stop", "session-start.sh": "SessionStart", "pre-compact.sh": "PreCompact"}


def line(name):
    return ('python3 -I "$CLAUDE_PROJECT_DIR/.claude/hooks/%s"' % name) if name.endswith(".py") else \
        "$CLAUDE_PROJECT_DIR/.claude/hooks/%s" % name


def install(t, *args):
    return subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), str(t), "--no-cmd", *args],
                          capture_output=True, text=True, env=ENV, timeout=600, stdin=subprocess.DEVNULL)


class HarmonizeHooks(unittest.TestCase):
    """One install made once; each test updates its own copy of it."""

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="cl87-")
        t = Path(cls.base) / "harmonize"
        t.mkdir()
        subprocess.run(["git", "init", "-q", str(t)], check=True)
        r = install(t, "--quick", "--project", "Harmonize", "--runtime", "claude", "--no-survey", "test")
        assert r.returncode == 0, r.stdout + r.stderr

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, True)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cl87-t-")
        self.t = Path(self.tmp) / "harmonize"
        shutil.copytree(Path(self.base) / "harmonize", self.t, symlinks=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def plant(self, hooks):
        d = self.t / ".claude" / "hooks"
        d.mkdir(parents=True, exist_ok=True)
        p = self.t / ".claude" / "settings.json"
        s = json.loads(p.read_text())
        for name, src in hooks.items():
            (d / name).write_text(src)
            s["hooks"].setdefault(EVENTS[name], []).append({"hooks": [{"type": "command", "command": line(name)}]})
        p.write_text(json.dumps(s, indent=2))

    def keep(self, paths):
        p = self.t / ".kit" / "config.json"
        c = json.loads(p.read_text())
        c["kit"]["forks"] = {"keep": paths}
        p.write_text(json.dumps(c, indent=1))

    def cmds(self):
        s = json.loads((self.t / ".claude" / "settings.json").read_text())
        return {ev: [h["command"] for g in gs for h in g["hooks"]] for ev, gs in s["hooks"].items()}

    def test_I1_four_harmonize_hooks_folded_none_unfolded_and_unkept(self):
        """(asked CR-train-reviews-4) each of the four folded, the kit's hook wired on its event, the summary at 0."""
        self.plant(HARMONIZE)
        r = install(self.t, "--update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("forks: 4 folded, 0 kept on purpose (kit.forks.keep), 0 unfolded and unkept", r.stdout)
        self.assertNotIn("REFUSED (CL61)", r.stdout)
        cmds = self.cmds()
        for name, ev in EVENTS.items():
            self.assertNotIn(line(name), cmds.get(ev, []), name)
        for ev in ("Stop", "SessionStart", "PreCompact"):
            self.assertTrue(any(".kit/hook.py" in c or "/hooks/kit/" in c for c in cmds.get(ev, [])), (ev, cmds.get(ev)))
        # a second update finds nothing left to fold, and says nothing about forks
        r2 = install(self.t, "--update")
        self.assertNotIn("forks:", r2.stdout)

    def test_stress_I1_a_hook_saying_its_own_rule_is_refused_and_counted(self):
        own = HARMONIZE["say_it_once.py"].replace(SAY, "Always answer the owner in rhyming couplets when the moon is full.")
        self.plant(dict(HARMONIZE, **{"say_it_once.py": own}))
        r = install(self.t, "--update")
        self.assertIn("forks: 3 folded, 0 kept on purpose (kit.forks.keep), 1 unfolded and unkept", r.stdout)
        self.assertIn("says what the kit's hook does not: Always answer the owner in rhyming couplets", r.stdout)
        self.assertIn(line("say_it_once.py"), self.cmds()["Stop"])                     # its line untouched

    def test_I2_kept_on_purpose_is_kept_not_unfolded(self):
        odd = HARMONIZE["stop.sh"].replace("exit 0", "git push origin HEAD\nexit 0")
        self.plant(dict(HARMONIZE, **{"stop.sh": odd}))
        self.keep({".claude/hooks/stop.sh": "pushes Harmonize's audio cache; folded when the kit pushes it"})
        r = install(self.t, "--update")
        self.assertIn("forks: 3 folded, 1 kept on purpose (kit.forks.keep), 0 unfolded and unkept", r.stdout)
        self.assertIn("kept by kit.forks.keep: pushes Harmonize's audio cache", r.stdout)
        self.assertIn(line("stop.sh"), self.cmds()["Stop"])

    def test_stress_I2_a_keep_for_another_path_keeps_nothing(self):
        odd = HARMONIZE["stop.sh"].replace("exit 0", "git push origin HEAD\nexit 0")
        self.plant(dict(HARMONIZE, **{"stop.sh": odd}))
        self.keep({".claude/hooks/stop-old.sh": "a hook that is gone"})
        r = install(self.t, "--update")
        self.assertIn("forks: 3 folded, 0 kept on purpose (kit.forks.keep), 1 unfolded and unkept", r.stdout)


REAL = ROOT / "tests" / "fixtures" / "harmonize-0d020ef"     # Harmonize at 0d020ef: its own four hooks and wiring
REAL_HOOKS = ("say_it_once.py", "stop.sh", "session-start.sh", "pre-compact.sh")
# Why each stays Harmonize's own (read from its text): what the kit's hook does not do
REAL_KEEP = {
    ".claude/hooks/session-start.sh": "Harmonize's session start: Gradle and Android SDK lines, its .story states, "
                                      "awaits and issues, PLAN.md, resume_runs.py; the kit's fresh line runs beside it",
    ".claude/hooks/stop.sh": "Harmonize's save point: commit, push, main holds the branch, its clerk marker and "
                             "session base; folded when save_on_stop covers its shallow-clone count",
    ".claude/hooks/pre-compact.sh": "writes .story/before-compaction.md with its Gradle and song-pipeline jobs",
    ".claude/hooks/say_it_once.py": "the original the kit's say-it-once was copied from; writes the clerk marker "
                                    "stop.sh reads and reads HARMONIZE_ROLE and orchestrator-* branches",
}


class RealHarmonize(HarmonizeHooks):
    """The real files (the orchestrator's run on Harmonize 0d020ef: 4 unfolded and unkept)."""

    def plant_real(self):
        d = self.t / ".claude" / "hooks"
        d.mkdir(parents=True, exist_ok=True)
        for n in REAL_HOOKS:
            shutil.copy(REAL / ".claude" / "hooks" / n, d / n)
        theirs = json.loads((REAL / ".claude" / "settings.json").read_text())
        p = self.t / ".claude" / "settings.json"
        s = json.loads(p.read_text())
        for ev, groups in theirs["hooks"].items():
            for g in groups:
                hs = [h for h in g["hooks"] if any("/.claude/hooks/%s" % n in h["command"] for n in REAL_HOOKS)]
                if hs:
                    s["hooks"].setdefault(ev, []).append(dict(g, hooks=hs))
        p.write_text(json.dumps(s, indent=2))
        return s

    def test_I2_real_harmonize_hooks_kept_none_unfolded_and_unkept(self):
        """(asked CR-train-reviews-4) the orchestrator's run said 4 unfolded and unkept; each is Harmonize's own work,
        so each is kept on purpose with its reason, and the update says 0 unfolded and unkept."""
        before = self.plant_real()
        r = install(self.t, "--update")
        self.assertIn("4 unfolded and unkept", r.stdout)
        for n in REAL_HOOKS:
            self.assertIn(".claude/hooks/%s" % n, r.stdout.split("REFUSED (CL61)", 1)[1])
        args = ["--update"] + ["--keep-fork=%s=%s" % (k, v) for k, v in REAL_KEEP.items()]
        r = install(self.t, *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("forks: 0 folded, 4 kept on purpose (kit.forks.keep), 0 unfolded and unkept", r.stdout)
        self.assertNotIn("REFUSED (CL61)", r.stdout)
        cfg = json.loads((self.t / ".kit" / "config.json").read_text())
        self.assertEqual(cfg["kit"]["forks"]["keep"], REAL_KEEP)
        cmds = self.cmds()
        for ev, groups in before["hooks"].items():
            for g in groups:
                for h in g["hooks"]:
                    if any(n in h["command"] for n in REAL_HOOKS) and "/hooks/kit/" not in h["command"]:
                        self.assertIn(h["command"], cmds.get(ev, []), ev)
        r = install(self.t, "--update")               # the keep holds at the next update, said again
        self.assertIn("forks: 0 folded, 4 kept on purpose (kit.forks.keep), 0 unfolded and unkept", r.stdout)

    def test_stress_I2_keep_fork_needs_a_reason_and_changes_nothing_without(self):
        self.plant_real()
        cfg0 = (self.t / ".kit" / "config.json").read_text()
        for bad in (".claude/hooks/stop.sh=", "=because", ".claude/hooks/stop.sh"):
            r = install(self.t, "--update", "--keep-fork=" + bad)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("--keep-fork", r.stdout + r.stderr)
            self.assertIn("write PATH=WHY", r.stdout + r.stderr)
            self.assertEqual((self.t / ".kit" / "config.json").read_text(), cfg0, bad)
        # three kept, one not: the summary counts the one left
        keep3 = {k: v for k, v in REAL_KEEP.items() if not k.endswith("say_it_once.py")}
        r = install(self.t, "--update", *["--keep-fork=%s=%s" % kv for kv in keep3.items()])
        self.assertIn("forks: 0 folded, 3 kept on purpose (kit.forks.keep), 1 unfolded and unkept", r.stdout)


class FoldPlain(unittest.TestCase):
    """The fold's rule for the jobs whose kit hook takes no setting (say it once, stop, session start)."""

    def kit_text(self, hook):
        return (KIT_HOOKS / hook).read_text()

    def test_I3_a_hook_running_its_own_command_is_refused_never_kept_alone(self):
        src = HARMONIZE["stop.sh"].replace("exit 0", "git push origin HEAD\nexit 0")
        settings, differs = forks.fold_plain(src, self.kit_text("save_on_stop.py"), "sh")
        self.assertEqual(settings, {})
        self.assertEqual(differs, ["runs a command the kit's hook does not: git push origin HEAD"])

    def test_stress_I3_own_code_hidden_in_python_or_behind_a_kit_call(self):
        py = HARMONIZE["say_it_once.py"].replace("    data = json.load(sys.stdin)",
                                                 "    import subprocess\n    subprocess.run(['./run_tests.sh'])\n    data = json.load(sys.stdin)")
        self.assertTrue(any("run" in d for d in forks.fold_plain(py, self.kit_text("guard_rules.py"))[1]), py)
        sh = HARMONIZE["session-start.sh"].replace("exit 0", "python3 -I .kit/kit.py fresh && npm test\nexit 0")
        self.assertTrue(forks.fold_plain(sh, self.kit_text("stage_gate.py"), "sh")[1])
        # a script it cannot read or parse is never foldable
        self.assertTrue(forks.fold_plain("def main(:\n", "", "py")[1])
        # the four as Harmonize has them fold
        for name, ev in EVENTS.items():
            job = forks.job_of(ev, ".claude/hooks/" + name, HARMONIZE[name])
            self.assertIsNotNone(job, name)
            f = {"path": ".claude/hooks/" + name, "job": job["job"], "kit": job["kit"]}
            with tempfile.TemporaryDirectory() as d:
                Path(d, ".claude", "hooks").mkdir(parents=True)
                Path(d, f["path"]).write_text(HARMONIZE[name])
                self.assertEqual(forks.fold(d, f, str(ROOT))[1], [], name)


# ---- 3. resume's branch and commits, one source --------------------------------------------------------------

PID = "cl99-fixture-branch-lines"


def _post(**kw):
    p = {"title": "Fixture: resume's branch lines", "part": "CL99", "train": "cl87-fixture", "status": "in progress",
         "task": "## The task\n1. Do the fixture.", "repo": "anlonlt/board"}
    p.update(kw)
    return p


def git(cwd, *a):
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True)
    assert r.returncode == 0, (a, r.stderr)
    return r.stdout.strip()


class BranchLines(unittest.TestCase):
    def test_I4_where_to_work_and_first_line_name_the_steps_branch(self):
        post = _post(branch="cl99", work_branch="orch-0aa1", session_id="session_01FRESH")
        where = kit._steps.step_where(post)
        self.assertIn("`cl99`", where)
        self.assertNotIn("orch-0aa1", where)
        prompt = kit._steps._render_step_prompt(PID, post) or ""
        if "## Where to work" in prompt:
            self.assertNotIn("orch-0aa1", prompt.split("## Where to work", 1)[1].split("## ", 1)[0])
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE_SESSION_ID": "cse_01FRESH"}):
            first = kit._resume_cmd._take_branch(post, session="session_01FRESH")
        self.assertTrue(first and "`cl99`" in first[0], first)

    def test_stress_I4_branch_only_planned_from_or_none(self):
        # no branch of its own yet: the branch it was planned from is still where to work
        self.assertIn("`orch-0aa1`", kit._steps.step_where(_post(work_branch="orch-0aa1")))
        self.assertEqual(kit._steps.step_where(_post()), "")
        # a branch with spaces around it, and an orch- work_branch: the step's branch wins, trimmed
        w = kit._steps.step_where(_post(branch="  cl99  ", work_branch="orch-0aa1"))
        self.assertIn("`cl99`", w)
        self.assertNotIn("orch-", w)


class OneCount(unittest.TestCase):
    """A web-like clone: origin has main and the step's branch, the clone has no local main."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="cl87-git-"))
        self.addCleanup(shutil.rmtree, str(self.d), True)
        src = self.d / "src"
        src.mkdir()
        git(src, "init", "-q", "-b", "main")
        git(src, "config", "user.email", "t@example.invalid")
        git(src, "config", "user.name", "t")
        (src / "a.txt").write_text("a")
        git(src, "add", ".")
        git(src, "commit", "-q", "-m", "trunk")
        git(src, "checkout", "-q", "-b", "cl99")
        for i in (1, 2):
            (src / ("b%d.txt" % i)).write_text(str(i))
            git(src, "add", ".")
            git(src, "commit", "-q", "-m", "CL99 work %d" % i)
        git(src, "checkout", "-q", "main")
        self.clone = self.d / "clone"
        subprocess.run(["git", "clone", "-q", "-b", "cl99", str(src), str(self.clone)], check=True, capture_output=True)
        self.assertNotEqual(subprocess.run(["git", "-C", str(self.clone), "rev-parse", "--verify", "-q", "refs/heads/main"],
                                           capture_output=True).returncode, 0)

    def run_in_clone(self, fn, *a, **kw):
        with mock.patch.object(kit, "ROOT", str(self.clone)), \
                mock.patch.object(kit._posts, "_kit_config", return_value={"kit": {"main_branch": "main"}}):
            return fn(*a, **kw)

    def test_I5_no_local_main_the_count_matches_the_list(self):
        n, log = self.run_in_clone(kit._steps.step_commits, "origin/cl99")
        self.assertEqual(n, 2)
        self.assertEqual([x.split(" ", 1)[1] for x in log], ["CL99 work 2", "CL99 work 1"])
        lines = self.run_in_clone(kit._board_facts._step_location_lines, PID, _post(branch="cl99"))
        self.assertTrue(lines, lines)
        for ln in lines:
            self.assertNotIn("no commits ahead of trunk", ln)
            self.assertIn("last checkpoint", ln)

    def test_stress_I5_continues_lines_never_says_none_after_listing(self):
        post = _post(branch="cl99", session_id="session_01OTHER")
        out = "\n".join(self.run_in_clone(kit._resume_cmd.continues_lines, post, session="session_01ME", pid=PID))
        self.assertIn("CL99 work 2", out)
        self.assertNotIn("no commits ahead of trunk", out)
        self.assertNotIn("holds no commit of its own", out)
        self.assertEqual(out.count("branch `origin/cl99`"), 0, out)     # its branch is listed once, above
        # a branch truly at the trunk says so, and only then
        git(self.clone, "branch", "-q", "cl98", "origin/main")
        self.assertEqual(self.run_in_clone(kit._steps.step_commits, "cl98")[0], 0)


# ---- 2. the first resume's measure ---------------------------------------------------------------------------

class FirstResume(unittest.TestCase):
    CLEAN = "# Resume: part CL99 (post `x`)\nstatus in progress\n\n## The task\n1. Do it.\nYour branch `cl99` is new: `git checkout -b cl99` before your first commit.\n"

    def test_I6_first_resume_recorded_once_with_no_alarm(self):
        wrote = []
        rec = kit._resume_cmd.record_first_resume(PID, self.CLEAN, posts={PID: _post()}, write=wrote.append)
        self.assertEqual(rec["bytes"], len(self.CLEAN.encode("utf-8")))
        self.assertEqual(rec["alarms"], [])
        self.assertEqual(wrote, [{"first_resume": rec}])
        # a later resume never overwrites it
        again = kit._resume_cmd.record_first_resume(PID, self.CLEAN + "more", posts={PID: _post(first_resume=rec)}, write=wrote.append)
        self.assertIsNone(again)
        self.assertEqual(len(wrote), 1)
        lines = "\n".join(kit._resume_cmd.first_resume_lines({PID: _post(first_resume=rec)}))
        self.assertIn("CL99 `%s`: %d bytes, no false alarm" % (PID, rec["bytes"]), lines)

    def test_stress_I6_each_false_alarm_is_named(self):
        text = (self.CLEAN + "\n## This step names another session (session_01ME): if that is not you, continue its work\n"
                "## FIRST: your post names branch `cl99`, and this checkout has no such branch (nor origin/cl99)\n")
        rec = kit._resume_cmd.first_resume_record(text)
        self.assertEqual(rec["alarms"], ["own session named as another's", "no such branch for its new branch"])
        self.assertIn("false alarm: own session named as another's", "\n".join(
            kit._resume_cmd.first_resume_lines({PID: _post(first_resume=rec)})))
        # a post the board does not hold, or a non-dict, records nothing
        self.assertIsNone(kit._resume_cmd.record_first_resume("nope", text, posts={}, write=lambda d: None))
        self.assertIsNone(kit._resume_cmd.record_first_resume(PID, text, posts={PID: "junk"}, write=lambda d: None))


if __name__ == "__main__":
    unittest.main()
