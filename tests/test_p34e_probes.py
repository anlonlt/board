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


# ------------------------------------------------------------------------------------------------ tier 1, every session
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
from unittest import mock  # noqa: E402


def _probe():
    from kitcore import probe
    return probe


class Tier1(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="p34e-t1-")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, ".git"))
        self.run_dir = os.path.join(self.root, ".kit", "run")
        p = mock.patch.dict(os.environ, {"KIT_RUN_DIR": self.run_dir})
        p.start()
        self.addCleanup(p.stop)

    def obs(self, **over):
        o = {"hooks": True, "owner_terminal": False, "agent_bins": [], "git": True, "siblings": {},
             "local_board": False, "browser": [], "gh": False, "node": False, "mem_mb": 4096}
        o.update(over)
        return o

    def test_match_is_silent_and_written(self):
        pr = _probe()
        with mock.patch.object(pr, "observe", return_value=self.obs()):
            rec, lines = pr.tier1(self.root, "s1", platform="web")
        self.assertEqual(lines, [])
        with open(os.path.join(self.run_dir, "s", "s1", "observed.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["platform"], "web")
        self.assertEqual(saved["mismatches"], [])
        self.assertEqual(saved, rec)

    def test_each_mismatch_is_one_line_naming_declared_and_observed(self):
        pr = _probe()
        # cloud declares no hooks and no terminal; this session runs in a hook with a terminal
        with mock.patch.object(pr, "observe", return_value=self.obs(hooks=True, owner_terminal=True)):
            rec, lines = pr.tier1(self.root, "s2", platform="cloud")
        caps = {m["capability"] for m in rec["mismatches"]}
        self.assertEqual(caps, {"hooks", "owner_terminal"})
        self.assertEqual(len(lines), 2)
        for ln in lines:
            self.assertRegex(ln, r"declared .+, observed .+")

    def test_local_process_without_an_agent_binary_is_a_mismatch(self):
        pr = _probe()
        with mock.patch.object(pr, "observe", return_value=self.obs(owner_terminal=True, agent_bins=[])):
            rec, _ = pr.tier1(self.root, "s3", platform="cli")
        self.assertIn("spawn", {m["capability"] for m in rec["mismatches"]})
        with mock.patch.object(pr, "observe", return_value=self.obs(owner_terminal=True, agent_bins=["claude"])):
            rec, _ = pr.tier1(self.root, "s3", platform="cli")
        self.assertNotIn("spawn", {m["capability"] for m in rec["mismatches"]})

    def test_report_never_replace(self):
        pr = _probe()
        before = dict(P.PLATFORM_PROFILES["cloud"])
        with mock.patch.object(pr, "observe", return_value=self.obs(hooks=True, owner_terminal=True)):
            pr.tier1(self.root, "s4", platform="cloud")
        self.assertEqual(P.PLATFORM_PROFILES["cloud"], before)
        self.assertEqual(P.caps("cloud", probe_local_board=False)["hooks"], False)

    def test_the_real_observation_is_fast(self):
        pr = _probe()
        pr.observe(self.root)                      # warm the imports
        t = time.perf_counter()
        for _ in range(5):
            pr.observe(self.root)
        per = (time.perf_counter() - t) / 5 * 1000
        self.assertLess(per, pr.TIER1_BUDGET_MS, "%.1f ms" % per)


class Tier1InTheHook(unittest.TestCase):
    """The SessionStart hook runs tier 1 (no new hook row): observed.json in the session folder, a line per mismatch."""

    def test_the_hook_writes_observed_and_says_a_mismatch(self):
        import subprocess
        root = tempfile.mkdtemp(prefix="p34e-hook-")
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, ".git"))
        shutil.copytree(os.path.join(ROOT, "kit", "kitcore"), os.path.join(root, ".kit", "kitcore"))
        run = os.path.join(root, ".kit", "run")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "AGY", "ANTIGRAVITY", "KIT_"))}
        env.update({"KIT_RUN_DIR": run, "KIT_PLATFORM": "cloud", "CLAUDE_PROJECT_DIR": root})
        payload = {"hook_event_name": "SessionStart", "session_id": "hook-s1", "cwd": root, "source": "startup"}
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "kit", "hooks", "stage_gate.py")],
                           input=json.dumps(payload), capture_output=True, text=True, timeout=60, env=env, cwd=root)
        with open(os.path.join(run, "s", "hook-s1", "observed.json"), encoding="utf-8") as fh:
            rec = json.load(fh)
        self.assertEqual(rec["platform"], "cloud")
        self.assertIn("hooks", {m["capability"] for m in rec["mismatches"]})      # cloud declares none; this ran in one
        self.assertIn("CAPABILITY (cloud): hooks declared false, observed true", r.stdout)


if __name__ == "__main__":
    unittest.main()
