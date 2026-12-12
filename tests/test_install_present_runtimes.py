"""CL25: install.py --update refreshes every runtime installed in the target, whatever kit.runtime / kit.cli say.

Harmonize names runtime/cli agy, yet its live Claude Code hooks are in .claude/hooks/kit/: --update skipped them, so
they went stale (kit_pre_compact.py) or were copied by hand (CL24's kit_orchestrator_guard.py). A runtime is installed
when its hooks directory is there; its kit files are refreshed, the project's own changes still KEPT, and nothing is
added to it but a hook the kit added since (CL28: its file and its own settings.json lines); an absent runtime is never
installed (CL22).

Run via: python3 -m unittest tests.test_install_present_runtimes -v
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import tempfile as _tf, atexit as _ax, shutil as _sh; os.environ["XDG_CONFIG_HOME"] = _tf.mkdtemp(prefix="kit-xdg-"); _ax.register(_sh.rmtree, os.environ["XDG_CONFIG_HOME"], True)  # CL52: removed at exit

ROOT = Path(__file__).resolve().parent.parent
ENV = dict(os.environ, KIT_NO_FUNNEL="1")
HOOKS = ROOT / "kit" / "hooks"


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_a_hook_new_since_the_install_reaches_the_present_claude_runtime": ("full_history",),
    "test_I1_full_history_new_hooks_are_those_after_the_baseline": ("full_history",),
    "test_stress_I1_recorded_baseline_list_matches_git": ("full_history",),
}


def install(t, *args):
    return subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), str(t), "--no-cmd", *args],
                          capture_output=True, text=True, env=ENV, timeout=600)


def past_version(name):
    """An earlier committed version of kit/hooks/<name> that differs from the current one, or None."""
    r = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%H", "--", "kit/hooks/" + name],
                       capture_output=True, text=True)
    cur = (HOOKS / name).read_bytes()
    for c in r.stdout.split()[1:]:
        s = subprocess.run(["git", "-C", str(ROOT), "show", "%s:kit/hooks/%s" % (c, name)], capture_output=True)
        if s.returncode == 0 and s.stdout and s.stdout != cur:
            return s.stdout
    return None


class PresentRuntimes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name) / "proj"
        self.t.mkdir()
        subprocess.run(["git", "init", "-q", str(self.t)], check=True)
        r = install(self.t, "--quick", "--project", "Proj", "--runtime", "agy", "--cli", "agy")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.cl = self.t / ".claude" / "hooks" / "kit"
        self.assertFalse(self.cl.exists(), "runtime agy installs no .claude hooks")
        self.cl.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_stale_claude_hooks_refreshed_under_cli_agy(self):
        old = past_version("guard_rules.py")      # P2.3, P2.2, P4.1: kit_pre_compact.py, kit_session_start.py, kit_memory_jit.py are retired
        if old is None:
            self.skipTest("no git history of kit/hooks/guard_rules.py here")
        stale = self.cl / "guard_rules.py"            # a past kit version, never in the manifest (copied by hand)
        stale.write_bytes(old)
        recorded = self.cl / "task_sync.py"          # stale, but recorded in the manifest by an earlier install
        recorded.write_text("# an earlier kit's task-train hook\n")
        man_p = self.t / ".kit" / "manifest.json"
        man = json.loads(man_p.read_text())
        man[".claude/hooks/kit/task_sync.py"] = hashlib.sha256(recorded.read_bytes()).hexdigest()
        man_p.write_text(json.dumps(man))
        own = self.cl / "sessions.py"                     # the project's own change: kept
        own.write_text((HOOKS / "sessions.py").read_text() + "\n# the project's own rule\n")
        r = install(self.t, "--update")
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, out)
        self.assertEqual(stale.read_bytes(), (HOOKS / "guard_rules.py").read_bytes(), out)
        self.assertEqual(recorded.read_bytes(), (HOOKS / "task_sync.py").read_bytes(), out)
        self.assertIn("# the project's own rule", own.read_text())
        self.assertIn("KEPT (not the kit's, or changed since): .claude/hooks/kit/sessions.py", out)
        # nothing added to the present runtime but the hook the kit added since (CL28), and no absent runtime installed
        # (CL30: kit_board_guard.py was such a hook too, observe.py since P2.4; and the kit's guards present there are wired, task_sync.py
        # here, while its other hooks, kit_pre_compact.py, stay as the project has them)
        self.assertEqual(sorted(p.name for p in self.cl.iterdir()),
                         ["guard.py", "guard_rules.py", "loop_kinds.py", "memory_jit.py", "observe.py", "observe_rules.py",
                          "save_on_stop.py", "sessions.py", "stage_gate.py", "task_sync.py"])  # P2.4b: loop_kinds.py, observe.py's helper  # P2.2: stage_gate.py for kit_brief_guard, kit_intent_gate (CL38's message guard is guard.py)  # P2.3: save_on_stop.py (and its sessions.py) for kit_queue_stop, kit_usage, kit_wip  # M12: CL62's queue Stop too (this test ran only once kit_pre_compact.py had a past version)  # CL37's usage hook, CL38's message guard, the JIT memory
        st = json.loads((self.t / ".claude" / "settings.json").read_text())
        cmds = [h["command"] for ev in st["hooks"].values() for g in ev for h in g["hooks"]]
        self.assertTrue(cmds and all(any(g in c for g in ("guard.py", "stage_gate.py", "task_sync.py",
                                                          "save_on_stop.py", "observe.py",
                                                          ".kit/kit.py\" fresh"))
                                     for c in cmds), cmds)   # M12: CL62's queue Stop and the `kit.py fresh` line too
        self.assertEqual(st["env"]["CLAUDE_CODE_ENABLE_TODO_TOOLS"], "1")
        cfg = json.loads((self.t / ".kit" / "config.json").read_text())
        self.assertEqual((cfg["kit"]["runtime"], cfg["kit"]["cli"]), ("agy", "agy"))
        man = json.loads(man_p.read_text())
        self.assertEqual(man[".claude/hooks/kit/guard_rules.py"],
                         hashlib.sha256(stale.read_bytes()).hexdigest())

    def test_a_hook_new_since_the_install_reaches_the_present_claude_runtime(self):
        # CL28: Harmonize (cli agy, Claude Code hooks in .claude/hooks/kit/) got kit_brief_guard.py in .agents only;
        # P2.2: the hook new since the install is stage_gate.py now
        # a shallow clone shows its boundary commit as the hook's "add": what install reads is the baseline commit
        if subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", "911718f^{commit}"], capture_output=True).returncode:
            self.skipTest("the kit's HOOKS_BASELINE commit is not in this (shallow) clone")
        man_p = self.t / ".kit" / "manifest.json"
        man = json.loads(man_p.read_text())
        # Harmonize's case: last updated from a kit that already had the hook, which went to .agents/hooks/kit/ only
        man["_kit_commit"] = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                                            text=True).stdout.strip() + " 2026-11-23T08:00:00+00:00"
        man_p.write_text(json.dumps(man))
        (self.cl / "sessions.py").write_text((HOOKS / "sessions.py").read_text())
        st = self.t / ".claude" / "settings.json"
        mine = {"permissions": {"allow": ["Bash(git status)"]},
                "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        st.write_text(json.dumps(mine))
        r = install(self.t, "--update")
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, out)
        self.assertEqual((self.cl / "stage_gate.py").read_bytes(), (HOOKS / "stage_gate.py").read_bytes(), out)
        self.assertEqual(sorted(p.name for p in self.cl.iterdir()), ["guard.py", "guard_rules.py", "loop_kinds.py",
                                                                      "memory_jit.py", "observe.py", "observe_rules.py",
                                                                      "save_on_stop.py", "sessions.py", "stage_gate.py",
                                                                      "task_sync.py"])  # P2.2: stage_gate.py for kit_brief_guard, kit_intent_gate, kit_say_it_once   # P2.5: new since the baseline, so it arrives  # P2.3: save_on_stop.py for kit_queue_stop, kit_usage, kit_wip  # CL30's, CL37's, CL38's, the JIT memory, CL62's queue Stop
        s = json.loads(st.read_text())
        # the project's own rules kept, first; CL38 adds the add_repo rule once
        import ast
        allow = next(ast.literal_eval(n.value) for n in ast.parse((ROOT / "install.py").read_text()).body
                     if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ALLOW_RULES")
        self.assertEqual(s["permissions"], {"allow": ["Bash(git status)"] + list(allow)})
        self.assertEqual(s["hooks"]["Stop"][0], mine["hooks"]["Stop"][0])         # the project's own Stop kept, first
        cmds = [h["command"] for ev in s["hooks"].values() for g in ev for h in g["hooks"]]
        self.assertEqual(sum("stage_gate.py" in c for c in cmds), 4, cmds)   # P2.2: SessionStart, PreToolUse, PostToolUse, UserPromptSubmit
        self.assertEqual(sum("observe.py" in c for c in cmds), 5, cmds)          # P2.4: the 8 watching hooks: Pre, Post, PostFailure, UserPromptSubmit, Stop
        self.assertEqual(sum("save_on_stop.py" in c for c in cmds), 3, cmds)     # CL37: Stop and SessionEnd; P2.3: PreCompact
        self.assertEqual(sum("/hooks/kit/" in c for c in cmds), 15, cmds)  # P4.1: the JIT memory runs in stage_gate.py (-1)  # P2.2: stage_gate.py's 4 lines for kit_brief_guard's 3, kit_intent_gate's 1, kit_say_it_once's 1 (-1)  # P2.5: task_sync.py, new since the baseline, arrives with its 2 lines (PostToolUse, UserPromptSubmit)  # P2.4: observe.py's 5 lines for kit_activity's 3, kit_loop's 3, the board guard's 3, kit_owner_signal's 2, the board-up check (-7)  # P2.3: save_on_stop.py's 3 lines for kit_usage's 2, kit_wip's 2, kit_queue_stop's 1  # IG1: + kit_intent_gate.py (PreToolUse)  # RG2: + kit_brief_guard.py UserPromptSubmit  # LG1: kit_loop.py (PreToolUse, PostToolUse, PostToolUseFailure)  # BW1: + the board guard on PostToolUseFailure, the board-up check  # M16: kit_owner_signal.py (UserPromptSubmit, PostToolUse)  # + what a part does now (PreToolUse, PostToolUse, Stop, CL62 queue Stop) + CL38's message guard, the JIT memory (PreToolUse), CL60's "·" line (PostToolUse)  # no other kit hook added
        self.assertEqual(sum(c.endswith("/kit/guard.py\"") for c in cmds), 1, cmds)

    def test_P2_6_the_kits_kit_config_goes_a_changed_one_is_kept(self):
        # P2.6: kit_config.py is gone (sessions.py and kitcore/board_store.py hold it): the copy the kit installed is
        # removed by --update, one the project changed stays and is named
        (self.cl / "sessions.py").write_text((HOOKS / "sessions.py").read_text())
        old = b"# the kit's kit_config.py, as an earlier install wrote it\n"
        ours, mine = self.cl / "kit_config.py", self.t / ".agents" / "hooks" / "kit" / "kit_config.py"
        mine.parent.mkdir(parents=True, exist_ok=True)
        ours.write_bytes(old)
        mine.write_bytes(old + b"# the project's own line\n")
        man_p = self.t / ".kit" / "manifest.json"
        man = json.loads(man_p.read_text())
        man[".claude/hooks/kit/kit_config.py"] = man[".agents/hooks/kit/kit_config.py"] = hashlib.sha256(old).hexdigest()
        man_p.write_text(json.dumps(man))
        r = install(self.t, "--update")
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, out)
        self.assertFalse(ours.exists(), out)
        self.assertIn("removed .claude/hooks/kit/kit_config.py", out)
        self.assertTrue(mine.exists(), out)
        self.assertIn("changed since, so not removed): .agents/hooks/kit/kit_config.py", out)

    def test_a_kit_hook_the_project_removed_is_not_put_back(self):
        man_p = self.t / ".kit" / "manifest.json"
        man = json.loads(man_p.read_text())
        man["_kit_commit"] = "911718f x"
        man[".claude/hooks/kit/stage_gate.py"] = "0" * 64   # installed once, then removed by the project
        man_p.write_text(json.dumps(man))
        r = install(self.t, "--update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.cl / "stage_gate.py").exists())

    def test_no_claude_dir_none_installed(self):
        self.cl.rmdir()
        r = install(self.t, "--update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(self.cl.exists())


def _shallow(ins):
    """install's history reader as in a shallow kit clone: the baseline commit is absent, every later one present."""
    orig = ins._in_kit_at
    return orig, (lambda c, h: None if c == ins.HOOKS_BASELINE else orig(c, h))


def _load_install():
    import importlib.util
    spec = importlib.util.spec_from_file_location("kit_install_rp", ROOT / "install.py")
    ins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ins)
    return ins


HEAD = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
LATER = sorted(p.name for p in HOOKS.glob("*.py"))  # every hook the kit ships now


class Cases(unittest.TestCase):
    """RED-INSTALL-PRESENT-RUNT-5: the hooks new since the baseline reach a present runtime whatever the clone's depth."""

    def setUp(self):
        self.ins = _load_install()

    def _new(self, shallow):
        orig = self.ins._in_kit_at
        if shallow:
            self.ins._in_kit_at = _shallow(self.ins)[1]
        try:
            return {h for h in LATER if self.ins.new_since_install(h, HEAD, "2026-12-05T07:00:00+00:00")}
        finally:
            self.ins._in_kit_at = orig

    def test_I1_full_history_new_hooks_are_those_after_the_baseline(self):
        if self.ins._in_kit_at(self.ins.HOOKS_BASELINE, "kit_config.py") is None:
            self.skipTest("the baseline commit is not in this (shallow) clone: test_I2 covers it")
        self.assertEqual(self._new(False), set(LATER) - self.ins.HOOKS_AT_BASELINE)
        self.assertIn("stage_gate.py", self._new(False))

    def test_stress_I1_recorded_baseline_list_matches_git(self):
        # the recorded list is the baseline's real tree: a hook added to it or dropped from it is caught here
        if self.ins._in_kit_at(self.ins.HOOKS_BASELINE, "kit_config.py") is None:
            self.skipTest("the baseline commit is not in this (shallow) clone")
        tree = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "--name-only", self.ins.HOOKS_BASELINE, "kit/hooks/"],
                              capture_output=True, text=True).stdout.split()
        self.assertEqual(self.ins.HOOKS_AT_BASELINE, {Path(x).name for x in tree})

    def test_I2_shallow_clone_adds_the_same_hooks_as_full_history(self):
        self.assertEqual(self._new(True), set(LATER) - self.ins.HOOKS_AT_BASELINE)
        for h in ("stage_gate.py", "save_on_stop.py", "task_sync.py"):
            self.assertIn(h, self._new(True))

    def _shallow_install(self, removed=()):
        """A real install from a depth-5 kit clone (no baseline commit): a hand-made .claude/hooks/kit/ under cli agy,
        then --update; `removed`: kit hooks the project's manifest records as installed then removed."""
        d = tempfile.mkdtemp(prefix="kit-shallow-")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        kit = Path(d) / "kit"
        r = subprocess.run(["git", "clone", "-q", "--depth", "5", "file://" + str(ROOT), str(kit)], capture_output=True, text=True)
        if r.returncode:
            self.skipTest("cannot make a shallow clone here: " + r.stderr)
        if not subprocess.run(["git", "-C", str(kit), "cat-file", "-e", "911718f^{commit}"], capture_output=True).returncode:
            self.skipTest("the shallow clone still holds the baseline")
        (kit / "install.py").write_bytes((ROOT / "install.py").read_bytes())   # this work tree's install.py
        __import__("shutil").copytree(ROOT / "kit" / "templates", kit / "kit" / "templates", dirs_exist_ok=True)
        t = Path(d) / "proj"
        t.mkdir()
        subprocess.run(["git", "init", "-q", str(t)], check=True)
        run = lambda *a: subprocess.run([sys.executable, "-I", str(kit / "install.py"), str(t), "--no-cmd", *a],
                                        capture_output=True, text=True, env=ENV, timeout=600)
        r = run("--quick", "--project", "Proj", "--runtime", "agy", "--cli", "agy")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cl = t / ".claude" / "hooks" / "kit"
        cl.mkdir(parents=True)
        (cl / "sessions.py").write_text((HOOKS / "sessions.py").read_text())
        if removed:
            man_p = t / ".kit" / "manifest.json"
            man = json.loads(man_p.read_text())
            for h in removed:
                man[".claude/hooks/kit/" + h] = "0" * 64
            man_p.write_text(json.dumps(man))
        r = run("--update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return {p.name for p in cl.iterdir()}

    def test_stress_I2_shallow_install_puts_the_new_hooks_in_a_present_claude_runtime(self):
        got = self._shallow_install()
        for h in ("stage_gate.py", "save_on_stop.py", "task_sync.py"):
            self.assertIn(h, got)

    def test_stress_I3_shallow_install_never_puts_back_a_removed_hook(self):
        got = self._shallow_install(removed=("stage_gate.py", "task_sync.py"))
        self.assertNotIn("stage_gate.py", got)
        self.assertNotIn("task_sync.py", got)
        self.assertIn("observe.py", got)        # the others still arrive: the fix is not undone

    def test_stress_I4_no_baseline_hook_is_new_shallow_or_full(self):
        orig = self.ins._in_kit_at
        for fake in (orig, _shallow(self.ins)[1]):
            self.ins._in_kit_at = fake
            try:
                for h in self.ins.HOOKS_AT_BASELINE - set(self.ins.RETIRED_HOOKS):   # Phase 2: a retired hook is never installed
                    self.assertFalse(self.ins.new_since_install(h, HEAD, "2026-12-05T07:00:00+00:00"), h)
            finally:
                self.ins._in_kit_at = orig
        self.assertNotIn("kit_pre_compact.py", self._shallow_install())

    def test_I3_a_removed_hook_is_not_put_back_in_a_shallow_clone(self):
        # install's own guard: a hook in the manifest is never re-added; here new_since_install says True,
        # so the manifest is what keeps it out (test_a_kit_hook_the_project_removed_is_not_put_back runs install)
        self.assertIn("stage_gate.py", self._new(True))
        src = (ROOT / "install.py").read_text()
        self.assertIn("and (d + h) not in ins.manifest", src)

    def test_I4_a_hook_at_the_baseline_is_never_new(self):
        for shallow in (False, True):
            for h in ("kit_pre_compact.py", "kit_stop.py", "kit_task_train.py"):
                self.assertNotIn(h, self._new(shallow))

    def test_I5_this_repos_kit_and_history_agree(self):
        # [goal] this repo's real kit/hooks and real git history: shallow or not, the same hooks are new
        self.assertEqual(self._new(True), set(LATER) - self.ins.HOOKS_AT_BASELINE)
        if self.ins._in_kit_at(self.ins.HOOKS_BASELINE, "kit_config.py") is not None:
            self.assertEqual(self._new(True), self._new(False))

    def test_stress_I5_an_older_real_kit_commit_shallow(self):
        # this repo's real history: a target last installed from the kit just before IG1 (it had every later hook but
        # the intent gate), its present .claude runtime set up by hand; shallow, every post-baseline hook is still new
        prev = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "9c2a3643c^"], capture_output=True, text=True).stdout.strip()
        if not prev:
            self.skipTest("the commit before IG1 is not in this clone")
        orig = self.ins._in_kit_at
        self.ins._in_kit_at = _shallow(self.ins)[1]
        try:
            got = {h for h in LATER if self.ins.new_since_install(h, prev, "2026-12-05T05:00:00+00:00")}
        finally:
            self.ins._in_kit_at = orig
        self.assertEqual(got, set(LATER) - self.ins.HOOKS_AT_BASELINE)
        # CL22 on the same real hooks: a target with no recorded kit commit gets no hook added, shallow or full
        orig = self.ins._in_kit_at
        for fake in (orig, _shallow(self.ins)[1]):
            self.ins._in_kit_at = fake
            try:
                for prev in ("", "unknown"):
                    self.assertEqual({h for h in LATER if self.ins.new_since_install(h, prev, "2026-11-01T00:00:00+00:00")}, set())
            finally:
                self.ins._in_kit_at = orig


if __name__ == "__main__":
    unittest.main()
