"""CL88: on a project whose kit hooks live outside .kit/hooks (Harmonize keeps them in .agents/hooks/kit/), `kit.py
artifact sync` finds kit_config.py where install put it instead of refusing with advice that loops.

Found on 2026-11-30 (CL67's real-project run): after `install.py --update` (exit 0) on a scratch clone of
anlonlt/harmonize, `artifact sync` said "the kit's hooks/kit_config.py (CL72) is missing: `python3 install.py .
--update`": kit.py looked only in .kit/hooks/, and rerunning install changed nothing.

P2.6: kit_config.py is gone. Its board rules live in kitcore/board_store.py, which kit.py imports itself, so there is
no hook folder to search: I1-I5 (the search) went with it. I6 stays: the real agy-only install, then the installed
kit's own board read.

Run via: python3 -m unittest tests.test_cl88_hooks_outside_kit -v
"""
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
        """I6: install puts the hooks in .agents/hooks/kit/ only and the board rules in .kit/kitcore, and the read prints
        its ArtifactData calls."""
        self.assertEqual(self.install_rc, 0, self.install_out[-2000:])
        self.assertTrue(os.path.isfile(os.path.join(self.t, ".agents", "hooks", "kit", "sessions.py")))
        self.assertTrue(os.path.isfile(os.path.join(self.t, ".kit", "kitcore", "board_store.py")))
        for d in (".agents/hooks/kit", ".kit/hooks"):
            self.assertFalse(os.path.isfile(os.path.join(self.t, d, "kit_config.py")), d)
        r = self.sync()
        out = r.stdout + r.stderr
        self.assertNotIn("is missing", out)
        self.assertIn("`ArtifactData` {", out)

    def test_stress_I6_update_then_sync_again(self):
        """I6 stress: `install --update` on that layout (the loop Harmonize hit) keeps sync working."""
        r = subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), self.t, "--no-cmd", "--update"],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
        self.assertFalse(os.path.isfile(os.path.join(self.t, ".kit", "hooks", "kit_config.py")))
        out = self.sync()
        self.assertNotIn("is missing", out.stdout + out.stderr)
        self.assertIn("`ArtifactData` {", out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
