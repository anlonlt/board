"""CL88: on a project whose kit hooks live outside .kit/hooks (Harmonize keeps them in .agents/hooks/kit/), `kit.py
artifact sync` finds kit_config.py where install put it instead of refusing with advice that loops.

Found on 2026-11-30 (CL67's real-project run): after `install.py --update` (exit 0) on a scratch clone of
anlonlt/harmonize, `artifact sync` said "the kit's hooks/kit_config.py (CL72) is missing: `python3 install.py .
--update`": kit.py looked only in .kit/hooks/, and rerunning install changed nothing.

Each test names the intent case it covers (I1..I6). I7 (a folder nobody recorded) is not covered by design.

Run via: python3 -m unittest tests.test_cl88_hooks_outside_kit -v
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

import atexit as _ax
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="kit-xdg-")
_ax.register(shutil.rmtree, os.environ["XDG_CONFIG_HOME"], True)

ROOT = Path(__file__).resolve().parent.parent
GOOD = (ROOT / "kit" / "hooks" / "kit_config.py").read_text(encoding="utf-8")
STALE = "# a kit_config.py from before CL72: no ledger_record\nX = 1\n"


def _load_kit():
    spec = importlib.util.spec_from_file_location("kit_cl88", ROOT / "scripts" / "kit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = _load_kit()


def _put(root, rel, text):
    p = Path(root, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class FindsKitConfig(unittest.TestCase):
    """kit.py's _kc() on project trees laid out by hand (no kit source tree under the project root)."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="cl88-")
        self.addCleanup(shutil.rmtree, self.t, True)

    def found(self):
        return os.path.realpath(kit._kc(self.t).__file__)

    def test_I1_agy_layout_only(self):
        """I1: Harmonize's layout: hooks only in .agents/hooks/kit/, no .kit/hooks/: found there."""
        p = _put(self.t, ".agents/hooks/kit/kit_config.py", GOOD)
        self.assertFalse(os.path.isdir(os.path.join(self.t, ".kit", "hooks")))
        self.assertEqual(self.found(), os.path.realpath(p))

    def test_stress_I1_empty_kit_hooks_dir_and_both_runtimes(self):
        """I1 stress: an empty .kit/hooks/ left behind and both runtime directories: the first real copy wins, and an
        empty directory is no reason to refuse."""
        os.makedirs(os.path.join(self.t, ".kit", "hooks"))
        a = _put(self.t, ".agents/hooks/kit/kit_config.py", GOOD)
        _put(self.t, ".claude/hooks/kit/kit_config.py", GOOD)
        self.assertEqual(self.found(), os.path.realpath(a))

    def test_I2_claude_layout_only(self):
        """I2: hooks only in .claude/hooks/kit/: found there."""
        p = _put(self.t, ".claude/hooks/kit/kit_config.py", GOOD)
        self.assertEqual(self.found(), os.path.realpath(p))

    def test_stress_I2_claude_dir_with_other_hooks_only_in_agents(self):
        """I2 stress: .agents/hooks/kit/ exists with other hooks but no kit_config.py; .claude has it."""
        _put(self.t, ".agents/hooks/kit/kit_guard.py", "# guard\n")
        p = _put(self.t, ".claude/hooks/kit/kit_config.py", GOOD)
        self.assertEqual(self.found(), os.path.realpath(p))

    def test_I3_manifest_records_another_path(self):
        """I3: the manifest says where install put kit_config.py (a directory the kit does not guess): found there."""
        p = _put(self.t, "tools/kit-hooks/kit_config.py", GOOD)
        _put(self.t, ".kit/manifest.json", json.dumps({"tools/kit-hooks/kit_config.py": "0" * 64, "_kit_commit": "x"}))
        self.assertEqual(self.found(), os.path.realpath(p))

    def test_stress_I3_manifest_broken_or_escaping(self):
        """I3 stress: a manifest path that climbs out of the project is never loaded, and a broken manifest is not a
        crash: the runtime directory is still found."""
        outside = tempfile.mkdtemp(prefix="cl88-out-")
        self.addCleanup(shutil.rmtree, outside, True)
        _put(outside, "kit_config.py", GOOD)
        rel = os.path.relpath(os.path.join(outside, "kit_config.py"), self.t).replace(os.sep, "/")
        _put(self.t, ".kit/manifest.json", json.dumps({rel: "0" * 64}))
        self.assertNotIn(os.path.realpath(os.path.join(outside, "kit_config.py")),
                         [os.path.realpath(c) for c in kit._kc_candidates(self.t)])
        _put(self.t, ".kit/manifest.json", "{not json")
        p = _put(self.t, ".agents/hooks/kit/kit_config.py", GOOD)
        self.assertEqual(self.found(), os.path.realpath(p))

    def test_I4_stale_copy_skipped_for_a_good_one(self):
        """I4: a stale kit_config.py (no ledger_record) in .kit/hooks/ does not hide the good one in .agents/."""
        _put(self.t, ".kit/hooks/kit_config.py", STALE)
        p = _put(self.t, ".agents/hooks/kit/kit_config.py", GOOD)
        self.assertEqual(self.found(), os.path.realpath(p))

    def project_only(self):
        """Hide this kit's own source tree from the search: only the project's candidates count."""
        saved = kit._kc_candidates
        kit._kc_candidates = lambda root=None: [c for c in saved(root) if c.startswith(self.t)]
        self.addCleanup(setattr, kit, "_kc_candidates", saved)

    def test_stress_I4_every_copy_stale(self):
        """I4 stress: only stale copies everywhere: refused, never loaded as if it were the kit's."""
        for d in kit.KIT_HOOK_DIRS:
            _put(self.t, d + "/kit_config.py", STALE)
        self.project_only()
        with self.assertRaises(kit.Conflict):
            kit._kc(self.t)

    def test_I5_refusal_names_where_it_looked(self):
        """I5: nowhere: the refusal lists the places it looked (the runtime directories included), so the owner sees
        why install's advice did not help."""
        self.project_only()
        with self.assertRaises(kit.Conflict) as cm:
            kit._kc(self.t)
        msg = str(cm.exception)
        for d in (".kit/hooks", ".agents/hooks/kit", ".claude/hooks/kit"):
            self.assertIn(d, msg)

    def test_stress_I5_candidates_have_no_duplicates(self):
        """I5 stress: a manifest naming the same runtime path twice over does not list it twice."""
        _put(self.t, ".kit/manifest.json", json.dumps({".agents/hooks/kit/kit_config.py": "0",
                                                        "./.agents/hooks/kit/kit_config.py": "0"}))
        c = [os.path.normpath(x) for x in kit._kc_candidates(self.t)]
        self.assertEqual(len(c), len(set(c)))


class InstallThenSync(unittest.TestCase):
    """I6: the real install on an agy-only project, then the installed kit's own board read (CL91: `artifact read`;
    `artifact sync` is gone)."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="cl88-inst-")
        subprocess.run(["git", "init", "-q", cls.t], check=True)
        r = subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), cls.t, "--no-cmd", "--quick", "--project",
                            "Proj", "--runtime", "agy", "--cli", "agy", "--no-unified-hooks"],
                           capture_output=True, text=True, timeout=600)
        cls.install_out = r.stdout + r.stderr
        cls.install_rc = r.returncode

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t, True)

    def sync(self):
        # a web session (PLATFORM_RULES['artifact_steps']): the Artifact is Claude Code web's alone
        env = dict(os.environ, KIT_ARTIFACT_URL="https://claude.ai/artifact/TESTBOARD", KIT_ARTIFACT_PREFIX="repos/p/",
                   CLAUDE_CODE_REMOTE_SESSION_ID="session_cl88web")
        env.pop("KIT_BOARD_URL", None)
        return subprocess.run([sys.executable, "-I", os.path.join(self.t, ".kit", "kit.py"), "artifact", "read"],
                              cwd=self.t, capture_output=True, text=True, timeout=300, env=env)

    def test_I6_install_agy_layout_then_sync_prints_calls(self):
        """I6: install puts kit_config.py in .agents/hooks/kit/ only, and sync prints its ArtifactData calls."""
        self.assertEqual(self.install_rc, 0, self.install_out[-2000:])
        self.assertTrue(os.path.isfile(os.path.join(self.t, ".agents", "hooks", "kit", "kit_config.py")))
        self.assertFalse(os.path.isfile(os.path.join(self.t, ".kit", "hooks", "kit_config.py")))
        r = self.sync()
        out = r.stdout + r.stderr
        self.assertNotIn("kit_config.py is missing", out)
        self.assertIn("`ArtifactData` {", out)

    def test_stress_I6_update_then_sync_again(self):
        """I6 stress: `install --update` on that layout (the loop Harmonize hit) keeps sync working."""
        r = subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), self.t, "--no-cmd", "--update"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
        self.assertFalse(os.path.isfile(os.path.join(self.t, ".kit", "hooks", "kit_config.py")))
        out = self.sync()
        self.assertNotIn("kit_config.py is missing", out.stdout + out.stderr)
        self.assertIn("`ArtifactData` {", out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
