"""Boundary lints (§ 5.2): each rule enforces an architecture decision from docs/CLEANUP-PLAN.md.

P1.1 scaffold adds Rule B1: no `subprocess` call running `git` outside kit/kitcore/common.py
and the documented shrinking allowlist (to be drained as P1..P3 move modules into kitcore).
"""
import ast
import glob
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Rule B1 (Decision D5 / P1.1): files temporarily allowed to call `subprocess.*(["git", ...])`
# while P1..P3 migrate them to kitcore.common.git(). Each later PR shrinks this list.
B1_GIT_SUBPROCESS_ALLOWLIST = {
    "kit/kitcore/common.py",
    "kit/append_merge.py",
    "kit/end_session.py",
    "kit/git_watch.py",
    "kit/handover.py",
    "kit/web_takeover.py",
    "kit/kit_manifest.py",
    "kit/ledger.py",
    "kit/hook.py",
    "kit/test_guard.py",
    "kit/board/board_server.py",
    "kit/board/mcp_stdio.py",
    "kit/claude/kit_artifact_sync.py",
    "kit/claude/update_board.py",
    "scripts/kit.py",
    "scripts/run_all_tests.py",
    "scripts/cleanup_metrics.py",
    "scripts/usage.py",
    "scripts/archive/measure_limits.py",
    "scripts/step_timing.py",
    "scripts/archive/limits_audit.py",
    "install.py",
}


def _is_git_subprocess_call(node):
    if not isinstance(node, ast.Call):
        return False
    fn = node.func
    if not (isinstance(fn, ast.Attribute) and fn.attr in ("run", "Popen", "check_output", "check_call", "call")):
        return False
    if not node.args:
        return False
    arg0 = node.args[0]
    # List literal starting with "git" or BinOp(List(["git", ...]), Add, ...)
    if isinstance(arg0, ast.BinOp) and isinstance(arg0.left, (ast.List, ast.Tuple)):
        arg0 = arg0.left
    if isinstance(arg0, (ast.List, ast.Tuple)) and arg0.elts:
        first = arg0.elts[0]
        if isinstance(first, ast.Constant) and first.value == "git":
            return True
    return False


def _rel(path):
    """P3.4 (option A): kit/kitcore/kitpy_*.py are scripts/kit.py's text, run in kit.py's namespace, not kitcore modules:
    each rule treats them as scripts/kit.py (its allowances, and none of the kitcore-only rules) until P3.4b makes
    each one a real module."""
    rel = os.path.relpath(path, ROOT).replace("\\", "/")
    return "scripts/kit.py" if _kit_piece(rel) else rel


def _kit_piece(rel):
    return rel.startswith("kit/kitcore/kitpy_") and rel.endswith(".py")


# O3 (the owner, 2026-12-10: "discarding output is a common theme"; R8): a subprocess whose exit code decides something
# keeps what it printed. Failing: its output sent to DEVNULL while its exit code is read; or captured and never read in
# a function that says a failure (a refusal, a FAIL, a red), so the failure is said without its cause.
O3_FAILURE_WORDS = re.compile(r"\b(?:FAIL|FAILED|REFUSED|NOT READY|NOT LANDED|RED|red|refus\w*|fail\w*|cannot|could not|did not)\b")
O3_CALLS = {"run", "call", "check_call", "check_output", "Popen"}


def _o3_kw(call, name):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _o3_subprocess(n):
    return (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in O3_CALLS
            and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess")


def discarded_output(source, rel="<code>"):
    """O3's lint on one file's source: ["<rel>:<line> <function>: <why>"] for each subprocess call whose exit code is
    read while what it printed is thrown away (DEVNULL), or captured and never read where a failure is said."""
    hits = []
    for fn in [n for n in ast.walk(ast.parse(source)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        wordy = bool(O3_FAILURE_WORDS.search(" ".join(
            n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str))))
        for node in ast.walk(fn):
            call, var = None, None
            if isinstance(node, ast.Assign) and _o3_subprocess(node.value) and isinstance(node.targets[0], ast.Name):
                call, var = node.value, node.targets[0].id
            elif isinstance(node, ast.Attribute) and node.attr == "returncode" and _o3_subprocess(node.value):
                call = node.value
            if call is None:
                continue
            so, se, co = _o3_kw(call, "stdout"), _o3_kw(call, "stderr"), _o3_kw(call, "capture_output")
            devnull = any(isinstance(v, ast.Attribute) and v.attr == "DEVNULL" for v in (so, se))
            captured = (isinstance(co, ast.Constant) and co.value is True) or any(
                isinstance(v, ast.Attribute) and v.attr == "PIPE" for v in (so, se))
            used_rc, read = True, False
            if var:
                attrs = [n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                         and n.value.id == var]
                names = [n for n in ast.walk(fn) if isinstance(n, ast.Name) and n.id == var]
                used_rc = "returncode" in attrs
                read = any(a in ("stdout", "stderr", "communicate") for a in attrs) or len(names) > len(attrs) + 1
            if not used_rc:
                continue
            if devnull:
                hits.append("%s:%d %s: its exit code is read and its output sent to DEVNULL" % (rel, call.lineno, fn.name))
            elif wordy and captured and not read:
                hits.append("%s:%d %s: a failure is said without the output it captured" % (rel, call.lineno, fn.name))
    return hits


class BoundaryLintsTest(unittest.TestCase):
    def test_O3_no_output_discarded_on_a_failure_path(self):
        """O3: one check for every place, never a patch per place (kit/, scripts/, install.py; tests are not shipped)."""
        hits = []
        for p in sorted(glob.glob(str(ROOT / "kit" / "**" / "*.py"), recursive=True)
                        + glob.glob(str(ROOT / "scripts" / "*.py")) + [str(ROOT / "install.py")]):
            if os.path.basename(p).startswith("test_"):
                continue
            try:
                hits += discarded_output(Path(p).read_text(encoding="utf-8"), os.path.relpath(p, ROOT))
            except SyntaxError:
                continue
        self.assertEqual(hits, [], "O3: output thrown away on a failure path (keep it and print it with the failure):\n  "
                         + "\n  ".join(hits))

    def test_B1_no_new_git_subprocess_calls_outside_common_and_allowlist(self):
        """Rule B1: new modules (especially kit/kitcore/*) must use kitcore.common.git()."""
        hits = []
        patterns = [
            str(ROOT / "kit" / "**" / "*.py"),
            str(ROOT / "scripts" / "*.py"),
        ]
        for pat in patterns:
            for p in sorted(glob.glob(pat, recursive=True)):
                rel = _rel(p)
                base = os.path.basename(p)
                if base.startswith("test_") or rel.startswith("kit/hooks/"):
                    continue
                if rel in B1_GIT_SUBPROCESS_ALLOWLIST:
                    continue
                try:
                    tree = ast.parse(Path(p).read_text(encoding="utf-8"))
                except (OSError, SyntaxError):
                    continue
                for node in ast.walk(tree):
                    if _is_git_subprocess_call(node):
                        hits.append("%s:%d" % (rel, node.lineno))
        self.assertEqual(
            hits, [],
            "Rule B1 violation: direct subprocess git call outside kitcore/common.py (use kitcore.common.git()):\n  "
            + "\n  ".join(hits),
        )

    def test_B1_kitcore_modules_never_shell_out_to_git_directly(self):
        """No kit/kitcore/*.py module other than common.py may call subprocess on git."""
        hits = []
        for p in sorted(glob.glob(str(ROOT / "kit" / "kitcore" / "*.py"))):
            rel = _rel(p)
            if rel == "scripts/kit.py":         # a piece of kit.py (P3.4 option A), not a kitcore module
                continue
            if rel == "kit/kitcore/common.py":
                continue
            tree = ast.parse(Path(p).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if _is_git_subprocess_call(node):
                    hits.append("%s:%d" % (rel, node.lineno))
        self.assertEqual(hits, [], "kitcore modules must call common.git(), not subprocess: %r" % hits)

    def test_D6_runner_sets_KIT_RUN_DIR_and_common_uses_it(self):
        """Decision D6: run_all_tests.py redirects KIT_RUN_DIR so tests never write live .kit/run/."""
        import sys
        kit_dir = str(ROOT / "kit")
        if kit_dir not in sys.path:
            sys.path.insert(0, kit_dir)
        from kitcore import common
        env_run = os.environ.get("KIT_RUN_DIR")
        if env_run:
            self.assertEqual(common.run_dir(), env_run)
            self.assertTrue(common.session_dir("abc").startswith(os.path.join(env_run, "s", "")))
        self.assertEqual(common.trunk({"kit": {"main_branch": "trunk-x"}}), "trunk-x")
        self.assertEqual(common.trunk({}), "main")

    def test_B2_no_new_env_sniffing_outside_platform(self):
        """Rule B2 (Decision D1 / P1.2): env-sniffing tokens belong only in kitcore/platform.py."""
        tokens = (
            "CLAUDE_CODE_REMOTE", "AGY_PID", "ANTIGRAVITY_",
            "KIT_CLI", "CLAUDECODE", "LMARENA", "KIT_PLATFORM",
        )
        # Shrinking allowlist of pre-existing callers still being migrated through P1..P3.
        allow = {
            "kit/kitcore/platform.py",
            "kit/handover.py",
            "kit/kitcore/_save.py",            # P3.1a: moved from kit/landing.py
            "kit/web_takeover.py",
            "kit/board/board_cli.py",
            "scripts/kit.py",
            "scripts/device.py",
            "scripts/step0_scan.py",
            "scripts/usage.py",
            "scripts/run_all_tests.py",
            "install.py",
        }
        hits = []
        for pat in (str(ROOT / "kit" / "**" / "*.py"), str(ROOT / "scripts" / "*.py")):
            for p in sorted(glob.glob(pat, recursive=True)):
                rel = _rel(p)
                base = os.path.basename(p)
                if base.startswith("test_") or rel.startswith("kit/hooks/") or rel in allow:
                    continue
                txt = Path(p).read_text(encoding="utf-8", errors="replace")
                for tok in tokens:
                    if tok in txt:
                        hits.append("%s: %s" % (rel, tok))
        self.assertEqual(hits, [], "Rule B2 violation (use kitcore.platform): %r" % hits)

    def test_D1_platform_capabilities_invariants(self):
        """Decision D1 (P1.2): every platform defines every capability with an allowed value, and every alias resolves."""
        import sys
        kit_dir = str(ROOT / "kit")
        if kit_dir not in sys.path:
            sys.path.insert(0, kit_dir)
        from kitcore import platform
        for pl in platform.PLATFORMS:
            prof = platform.PLATFORM_PROFILES[pl]
            for cap, allowed in platform.CAPABILITIES.items():
                self.assertIn(cap, prof, "platform %r missing capability %r" % (pl, cap))
                self.assertIn(prof[cap], allowed, "platform %r cap %r=%r not in %r" % (pl, cap, prof[cap], allowed))
        for alias, target in platform._PLATFORM_ALIASES.items():
            self.assertIn(target, platform.PLATFORMS)
            self.assertEqual(platform.norm_platform(alias), target)
        self.assertTrue(platform.has("board_io", "artifact_mcp", platform="web"))
        self.assertFalse(platform.has("board_io", "artifact_mcp", platform="cli"))
        self.assertTrue(platform.has("host", "cloud_vm", platform="cloud"))

    def test_B3_single_trunk_merge_regex_and_kitcore_status_ownership(self):
        """Rule B3 (P1.3a/b): trunk-merge regex lives only in kitcore/state.py;
        no other kitcore module reads raw post['status'] / .get('status') directly."""
        merge_hits = []
        for pat in (str(ROOT / "kit" / "**" / "*.py"), str(ROOT / "scripts" / "*.py")):
            for p in sorted(glob.glob(pat, recursive=True)):
                rel = _rel(p)
                if os.path.basename(p).startswith("test_") or rel in ("kit/kitcore/state.py", "scripts/archive/measure_limits.py"):
                    continue
                txt = Path(p).read_text(encoding="utf-8", errors="replace")
                if "Merge (?:remote-tracking )?branch" in txt:
                    merge_hits.append(rel)
        self.assertEqual(merge_hits, [], "Rule B3 violation: duplicate trunk-merge regex outside kitcore/state.py: %r" % merge_hits)

        status_hits = []
        for p in sorted(glob.glob(str(ROOT / "kit" / "kitcore" / "*.py"))):
            rel = _rel(p)
            if rel == "scripts/kit.py":         # a piece of kit.py (P3.4 option A), not a kitcore module
                continue
            if rel in ("kit/kitcore/state.py", "kit/kitcore/board_store.py"):
                continue
            txt = Path(p).read_text(encoding="utf-8", errors="replace")
            if '.get("status")' in txt or '["status"]' in txt:
                status_hits.append(rel)
        self.assertEqual(status_hits, [], "Rule B3 violation: raw status read in kitcore outside state.py/board_store.py: %r" % status_hits)

    def test_B4_board_io_tokens_only_in_board_store_and_allowlist(self):
        """Rule B4 (P1.4): ArtifactData / kit.artifact.prefix / repos/ / 127.0.0.1:8765 belong in kitcore/board_store.py."""
        tokens = ("ArtifactData", "kit.artifact.prefix", "127.0.0.1:8765")
        # New kitcore modules (outside board_store.py) must never embed board I/O tokens directly.
        hits = []
        for p in sorted(glob.glob(str(ROOT / "kit" / "kitcore" / "*.py"))):
            rel = _rel(p)
            if rel == "scripts/kit.py":         # a piece of kit.py (P3.4 option A), not a kitcore module
                continue
            if rel in ("kit/kitcore/board_store.py", "kit/kitcore/platform.py"):
                continue
            txt = Path(p).read_text(encoding="utf-8", errors="replace")
            for tok in tokens:
                if tok in txt:
                    hits.append("%s: %s" % (rel, tok))
            if '"repos/' in txt or "'repos/" in txt:
                hits.append("%s: repos/" % rel)
        self.assertEqual(hits, [], "Rule B4 violation: board I/O token in kitcore outside board_store.py: %r" % hits)

    def test_B5_no_literal_collection_in_kit_cards_agent(self):
        """Rule B5 (P1.4): kit-cards agent prompts must never hardcode literal ArtifactData collection names."""
        import re
        bad = re.compile(r'"collection"\s*:\s*"(posts|comments|kit_docs|kit_repos)"|collection:\s*"(posts|comments)"')
        hits = []
        for rel in ("kit/claude/kit-cards.md", ".claude/agents/kit-cards.md"):
            p = ROOT / rel
            if not p.is_file():
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            if bad.search(txt):
                hits.append(rel)
        self.assertEqual(hits, [], "Rule B5 violation: literal ArtifactData collection in %r" % hits)


if __name__ == "__main__":
    unittest.main()
