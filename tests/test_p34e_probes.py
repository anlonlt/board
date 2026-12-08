"""P3.4e: the capability matrix is measured, not only declared (R1's three probe tiers, 33bba337d), and Antigravity on
the web is its own profile again (`agy_web`), told apart from a generic cloud VM by agy's markers on a cloud host."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kitcore import platform as P  # noqa: E402
from test_platform_matrix import KIT_PATH, fake_platform, load_mod  # noqa: E402

kit = load_mod("kit_p34e", KIT_PATH)


class AgyWeb(unittest.TestCase):
    def test_agy_web_is_a_platform_with_a_full_profile(self):
        self.assertIn("agy_web", P.PLATFORMS)
        prof = P.PLATFORM_PROFILES["agy_web"]
        for ax, vals in P.CAPABILITIES.items():
            with self.subTest(ax):
                self.assertIn(prof[ax], vals)
        # R1's matrix, from an Antigravity web session (2026-12-02)
        self.assertEqual((prof["host"], prof["board_io"], prof["repo_access"], prof["hooks"], prof["leader"]),
                         ("cloud_vm", "git_mirror", "attached_git", False, "worker_only"))

    def test_aliases_name_agy_web_not_cloud(self):
        for name in ("agy_web", "agy-web", "antigravity-web"):
            with self.subTest(name):
                self.assertEqual(P.norm_platform(name), "agy_web")

    def test_agy_markers_on_a_cloud_host_detect_as_agy_web(self):
        for env in ({"ANTIGRAVITY_AGENT": "1", "AGY_WEB": "1"},
                    {"ANTIGRAVITY_AGENT": "1", "HOME": "/home/user/jetski_remote_agents_3p_devbox/451bd9de"},
                    {"ANTIGRAVITY_CONVERSATION_ID": "c-1", "AGY_REMOTE": "1"}):
            with self.subTest(env), fake_platform(kit, env, ancestor=None):
                self.assertEqual(kit._board_git._platform(), "agy_web")

    def test_other_cloud_vms_and_local_agy_keep_their_platform(self):
        for env, anc, want in (({"JULES_SESSION_ID": "s-1"}, None, "cloud"),
                               ({"KIT_HOST": "cloud_vm"}, None, "cloud"),
                               ({"ANTIGRAVITY_APP_DATA_DIR": "/srv/jetski_remote_agents/x"}, None, "cloud"),
                               ({"ANTIGRAVITY_AGENT": "1"}, "agy", "agy"),
                               ({"CLAUDE_CODE_REMOTE": "true", "AGY_WEB": "1"}, None, "web")):
            with self.subTest(env), fake_platform(kit, env, ancestor=anc):
                self.assertEqual(kit._board_git._platform(), want)


if __name__ == "__main__":
    unittest.main()
