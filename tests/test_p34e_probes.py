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
             "local_board": False, "browser": ["playwright"], "gh": False, "node": False, "mem_mb": 4096}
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
        with mock.patch.object(pr, "observe", return_value=self.obs(hooks=True, owner_terminal=True, browser=[])):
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


# ------------------------------------------------------------------------------------------- tier 2, cached per machine
class _R:
    def __init__(self, rc, out=""):
        self.returncode, self.stdout, self.stderr = rc, out, ""


class Tier2(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="p34e-t2-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.run_dir = os.path.join(self.root, ".kit", "run")
        p = mock.patch.dict(os.environ, {"KIT_RUN_DIR": self.run_dir})
        p.start()
        self.addCleanup(p.stop)
        self.pr = _probe()

    def test_gh_is_probed_by_a_real_read_not_auth_status(self):
        """On the web `gh auth status` says "not signed in" while gh works through the proxy: probe a real call."""
        seen = []

        def run(args, **kw):
            seen.append(list(args))
            if args[:2] == ["gh", "auth"]:
                return _R(1, "You are not logged into any GitHub hosts")
            return _R(0, '{"resources": {}}')
        with mock.patch.object(self.pr.shutil, "which", return_value="/usr/bin/gh"), \
                mock.patch.object(self.pr.subprocess, "run", side_effect=run):
            self.assertEqual(self.pr._gh_check(), "ok")
        self.assertTrue(any(a[:2] == ["gh", "api"] for a in seen), seen)

    def test_gh_refused_and_unreachable_are_told_apart(self):
        with mock.patch.object(self.pr.shutil, "which", return_value="/usr/bin/gh"), \
                mock.patch.object(self.pr.subprocess, "run", return_value=_R(1, "HTTP 401: Bad credentials")):
            self.assertTrue(self.pr._gh_check().startswith("refused"))
        with mock.patch.object(self.pr.shutil, "which", return_value="/usr/bin/gh"), \
                mock.patch.object(self.pr.subprocess, "run", return_value=_R(1, "dial tcp: lookup api.github.com: no such host")):
            self.assertEqual(self.pr._gh_check(), self.pr.NOT_CHECKED)

    def test_checks_are_cached_per_machine_and_reprobed_on_ask(self):
        calls = []
        with mock.patch.object(self.pr, "_git_push_check", side_effect=lambda r: calls.append(1) or "ok"), \
                mock.patch.object(self.pr, "_gh_check", return_value="ok"):
            a = self.pr.tier2(self.root, platform="cli")
            b = self.pr.tier2(self.root, platform="cli")
            self.assertEqual(len(calls), 1)                     # the second run reads the cache
            self.pr.tier2(self.root, platform="cli", reprobe=True)
            self.assertEqual(len(calls), 2)
        self.assertEqual(a["checks"], {"git_push": "ok", "gh_auth": "ok"})
        self.assertEqual(a, b)
        with open(os.path.join(self.run_dir, "probe.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["machine"], a["machine"])

    def test_a_probe_that_cannot_run_says_not_checked_never_different(self):
        with mock.patch.object(self.pr._common_git(), "git", side_effect=OSError("no git")), \
                mock.patch.object(self.pr.shutil, "which", return_value=None):
            rec = self.pr.tier2(self.root, platform="cloud", reprobe=True)
        self.assertEqual(rec["checks"], {"git_push": self.pr.NOT_CHECKED, "gh_auth": self.pr.NOT_CHECKED})
        self.assertEqual(rec["mismatches"], [])

    def test_a_refused_push_contradicts_a_git_board(self):
        with mock.patch.object(self.pr, "_git_push_check", return_value="refused: denied"), \
                mock.patch.object(self.pr, "_gh_check", return_value=self.pr.NOT_CHECKED):
            rec = self.pr.tier2(self.root, platform="cloud", reprobe=True)
        self.assertEqual([m["capability"] for m in rec["mismatches"]], ["board_io"])

    def test_a_push_behind_its_remote_is_access_not_a_refusal(self):
        cg = self.pr._common_git()
        outs = iter([_R(0, "my-branch\n"), _R(1, " ! [rejected] (non-fast-forward)\nhint: integrate the remote changes")])
        with mock.patch.object(cg, "git", side_effect=lambda *a, **k: next(outs)):
            self.assertEqual(self.pr._git_push_check(self.root), "ok (behind its remote)")
        outs = iter([_R(0, "my-branch\n"), _R(128, "remote: Permission to x denied\nfatal: 403")])
        with mock.patch.object(cg, "git", side_effect=lambda *a, **k: next(outs)):
            self.assertTrue(self.pr._git_push_check(self.root).startswith("refused: "))

    def test_a_failure_note_makes_the_next_run_probe_again(self):
        calls = []
        with mock.patch.object(self.pr, "_git_push_check", side_effect=lambda r: calls.append(1) or "ok"), \
                mock.patch.object(self.pr, "_gh_check", return_value="ok"):
            self.pr.tier2(self.root, platform="cli")
            self.pr.note_failure(self.root, "spawn", "agy not found")
            self.pr.tier2(self.root, platform="cli")
        self.assertEqual(len(calls), 2)

    def test_recorded_tools_are_evidence_of_capabilities(self):
        tools = ["mcp__claude-code-remote__create_session", "Agent", "TaskCreate", "Bash"]
        rec = self.pr.record_tools(self.root, tools, platform="cloud", complete=True)
        caps = {m["capability"]: m for m in rec["mismatches"]}
        self.assertEqual(caps["spawn"]["observed"], "remote_session")
        self.assertEqual(caps["delegate"]["observed"], "named_agent")
        self.assertEqual(caps["task_store"]["observed"], "runtime_todo")
        # web declares those very values (and its session list and the Artifact's data tool): no mismatch there; a
        # complete list without them contradicts web
        from kitcore import board_store
        web_tools = tools + ["mcp__claude-code-remote__list_sessions", board_store.WRITE_TOOL]
        self.assertEqual(self.pr.record_tools(self.root, web_tools, platform="web", complete=True)["mismatches"], [])
        none = self.pr.record_tools(self.root, ["Bash"], platform="web", complete=True)
        self.assertIn("spawn", {m["capability"] for m in none["mismatches"]})
        part = self.pr.record_tools(self.root, ["Bash"], platform="web", complete=False)
        self.assertEqual(part["mismatches"], [])            # a partial list proves nothing absent

    def test_the_command_is_wired(self):
        import subprocess
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "probe", "--help"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        for flag in ("--reprobe", "--tools", "--complete"):
            self.assertIn(flag, r.stdout)


# ------------------------------------------------------------------------------------- tier 3, the owner once per platform
class Tier3(unittest.TestCase):
    def setUp(self):
        self.pr = _probe()

    def test_known_platforms_have_r1s_privacy_and_a_new_one_is_unconfirmed(self):
        self.assertEqual(self.pr.policy("cli", {})["privacy"], "private")
        self.assertEqual(self.pr.policy("arena", {})["privacy"], "shared_public")
        self.assertEqual(self.pr.policy("codex_like", {}), {"privacy": "unconfirmed", "cost": "unconfirmed"})
        cfg = {"kit": {"platform_policy": {"codex_like": {"privacy": "private", "cost": "metered"}}}}
        self.assertEqual(self.pr.policy("codex_like", cfg), {"privacy": "private", "cost": "metered"})
        bad = {"kit": {"platform_policy": {"cli": {"privacy": "maybe"}}}}
        self.assertEqual(self.pr.policy("cli", bad)["privacy"], "unconfirmed")      # an unknown value is not an answer

    def test_a_private_step_waits_until_the_platform_is_confirmed_private(self):
        self.assertEqual(self.pr.private_wait({"private": True}, "cli", {}), "")
        why = self.pr.private_wait({"private": True}, "arena", {})
        self.assertIn("shared_public", why)
        why = self.pr.private_wait({"private": True}, "codex_like", {})
        self.assertIn("unconfirmed", why)
        self.assertIn("platform_policy", why)                                     # it says how the owner answers
        self.assertEqual(self.pr.private_wait({}, "codex_like", {}), "")          # a step not marked private goes

    def test_start_asks_it_before_a_part_takes_its_branch(self):
        src = open(os.path.join(ROOT, "kit", "kitcore", "resume_cmd.py"), encoding="utf-8").read()
        body = src[src.index("def start_setup("):src.index("def _take_branch(")]
        self.assertIn("private_wait(", body)
        self.assertLess(body.index("private_wait("), body.index("take_step_branch("))


# --------------------------------------------------------------------------- a mismatch is one board post for the owner
class MismatchPosts(unittest.TestCase):
    def setUp(self):
        self.pr = _probe()
        self.rec = {"platform": "cloud", "mismatches": [
            {"capability": "hooks", "declared": False, "observed": True},
            {"capability": "owner_terminal", "declared": False, "observed": True}]}

    def test_one_question_per_platform_and_capability_and_never_twice(self):
        board, written = {}, []

        def write(cmd, coll, pid, doc):
            written.append(pid)
            board[pid] = doc
            return True
        with mock.patch.object(self.pr, "_board", return_value=(lambda: dict(board), write)):
            ids = self.pr.post_mismatches([self.rec, dict(self.rec)])          # the same twice: one post each
            self.assertEqual(sorted(ids), ["cap-cloud-hooks", "cap-cloud-owner_terminal"])
            self.assertEqual(self.pr.post_mismatches([self.rec]), [])          # already asked: nothing new
            board["cap-cloud-hooks"]["status"] = "done"                        # settled by the owner: never reopened
            self.assertEqual(self.pr.post_mismatches([self.rec]), [])
        doc = board["cap-cloud-owner_terminal"]
        self.assertEqual((doc["kind"], doc["column"], doc["status"]), ("question", "question", "open"))
        self.assertIn("default_option", doc)
        self.assertIn(doc["default_option"], doc["options"])
        self.assertIn("declared", doc["body"])

    def test_no_board_means_no_post_and_no_error(self):
        with mock.patch.object(self.pr, "_board", return_value=None):
            self.assertEqual(self.pr.post_mismatches([self.rec]), [])

    def test_start_and_probe_post_them(self):
        src = open(os.path.join(ROOT, "kit", "kitcore", "probe.py"), encoding="utf-8").read()
        self.assertIn("post_mismatches(", src[src.index("def cli("):])
        main = open(os.path.join(ROOT, "kit", "kitcore", "cli_main.py"), encoding="utf-8").read()
        start = main[main.index('if a.cmd == "start":'):main.index('if a.cmd == "resume" and getattr(a, "brief"')]
        self.assertIn("post_pending(", start)


# ------------------------------------------------------------------------------------- R1's browser axis, a capability
class Browser(unittest.TestCase):
    def setUp(self):
        self.pr = _probe()

    def test_browser_is_a_capability_with_r1s_values(self):
        self.assertEqual(P.CAPABILITIES["browser"], ("none", "headless", "user_chrome"))
        want = {"web": "headless", "cli": "headless", "agy": "headless", "agy_web": "headless", "arena": "none",
                "generic": "none", "cloud": "none"}
        for pl, v in want.items():
            with self.subTest(pl):
                self.assertEqual(P.PLATFORM_PROFILES[pl]["browser"], v)

    def test_tier1_compares_what_it_can_see(self):
        decl = dict(P.PLATFORM_PROFILES["generic"])                      # browser none
        self.assertIn("browser", {m["capability"] for m in self.pr.compare(decl, {"browser": ["chromium"]})})
        decl = dict(P.PLATFORM_PROFILES["web"])                          # headless
        self.assertIn("browser", {m["capability"] for m in self.pr.compare(decl, {"browser": []})})
        self.assertNotIn("browser", {m["capability"] for m in self.pr.compare(decl, {"browser": ["playwright"]})})
        decl = dict(decl, browser="user_chrome")                         # the owner's Chrome: only step 0 sees it
        self.assertNotIn("browser", {m["capability"] for m in self.pr.compare(decl, {"browser": []})})

    def test_step0_records_the_owners_chrome(self):
        root = tempfile.mkdtemp(prefix="p34e-br-")
        self.addCleanup(shutil.rmtree, root, True)
        with mock.patch.dict(os.environ, {"KIT_RUN_DIR": os.path.join(root, "run")}):
            rec = self.pr.record_tools(root, ["mcp__claude-in-chrome__navigate"], platform="cli")
        m = {x["capability"]: x for x in rec["mismatches"]}
        self.assertEqual(m["browser"]["observed"], "user_chrome")


# ------------------------------------------------------------------------------ gemini_tasks, from R2's live measurement
class GeminiTasks(unittest.TestCase):
    def test_r2s_measurement_is_a_profile(self):
        self.assertIn("gemini_tasks", P.PLATFORMS)
        self.assertIn("http_invite", P.CAPABILITIES["board_io"])
        self.assertIn("read_only_git", P.CAPABILITIES["repo_access"])
        g = P.PLATFORM_PROFILES["gemini_tasks"]
        for ax, vals in P.CAPABILITIES.items():
            with self.subTest(ax):
                self.assertIn(g[ax], vals)
        # R2, 2026-11-27: a cloud VM; the board written over HTTP (the share's submit); public clone, no push
        # credentials; no lifecycle hooks; parallel background subagents on one VM
        self.assertEqual((g["host"], g["board_io"], g["repo_access"], g["hooks"], g["hook_format"], g["spawn"]),
                         ("cloud_vm", "http_invite", "read_only_git", False, "none", "subagent"))
        self.assertEqual(g["leader"], "worker_only")

    def test_it_is_reached_by_name_only(self):
        # R2 found no reliable environment marker (host `ace`, user `spark`): detect() never guesses it
        self.assertEqual(P.norm_platform("gemini-tasks"), "gemini_tasks")
        self.assertEqual(P.norm_platform("gemini_tasks"), "gemini_tasks")
        with fake_platform(kit, {"KIT_PLATFORM": "gemini_tasks"}, ancestor=None):
            self.assertEqual(kit._board_git._platform(), "gemini_tasks")
        with fake_platform(kit, {"KIT_HOST": "cloud_vm"}, ancestor=None):
            self.assertEqual(kit._board_git._platform(), "cloud")

    def test_its_rules_follow_from_its_values(self):
        r = P.PLATFORM_RULES
        self.assertFalse(r["artifact_steps"]["gemini_tasks"])
        self.assertEqual(r["leader_role"]["gemini_tasks"], "worker_only")
        self.assertIsNone(r["hook_runtime"]["gemini_tasks"])
        self.assertEqual(r["task_list"]["gemini_tasks"], "step_cli")

    def test_a_push_that_works_contradicts_read_only_git(self):
        pr = _probe()
        decl = dict(P.PLATFORM_PROFILES["gemini_tasks"])
        self.assertEqual([m["capability"] for m in pr._tier2_compare(decl, {"git_push": "ok"})], ["repo_access"])
        self.assertEqual(pr._tier2_compare(decl, {"git_push": "refused: no credentials"}), [])
        self.assertEqual(pr.compare(decl, {"git": True, "browser": ["playwright"]}), [])


if __name__ == "__main__":
    unittest.main()
