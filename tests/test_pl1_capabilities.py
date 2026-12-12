#!/usr/bin/env python3
"""PL1: a session on Antigravity Web (or any cloud VM without the local board) resumes the board on main and writes its
result back, with no hand workaround; platforms are told apart by what they can do (MAP2V's comment
r1-capability-taxonomy-20261202), not by product name.

The cases are the post's intent (I1..I7). The cloud-VM runs use a real single-branch clone of a bare origin, a real
board server started by `web_takeover.py`, and the kit's own commands; I7 runs them on this repo's real board-mirror.

Run via: python3 -m unittest tests.test_pl1_capabilities -v
"""
import importlib.util
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
KIT_PATH = ROOT / "scripts" / "kit.py"
sys.path.insert(0, str(ROOT / "tests"))
from test_platform_matrix import ART, PLATFORM_FIXTURES, fake_platform  # noqa: E402

SOURCES = (("scripts/kit.py", "kit.py"), ("kit/board/board_server.py", "board_server.py"),
           ("kit/board/board_cli.py", "board_cli.py"), ("kit/end_session.py", "end_session.py"),
           ("kit/handover.py", "handover.py"), ("kit/web_takeover.py", "web_takeover.py"))
SKIP = {"board_data", "run", "__pycache__", "artifact-files"}
POST = "pl1-antigravity-web-resumes-the-board-on-mai"


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I7_goal_this_repos_real_board_resumes_in_a_fresh_clone_and_writes_back": ("board_copy", "git_ref:board-mirror"),
}


def load_kit(name):
    spec = importlib.util.spec_from_file_location(name, str(KIT_PATH))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def git_repo(d, fetch_spec=None):
    subprocess.run(["git", "init", "-q", "-b", "main", d], check=True)
    if fetch_spec:
        subprocess.run(["git", "-C", d, "remote", "add", "origin", "https://example.invalid/x.git"], check=True)
        subprocess.run(["git", "-C", d, "config", "--replace-all", "remote.origin.fetch", fetch_spec], check=True)


# ---------------------------------------------------------------------------------------------- detection, in process
class Detection(unittest.TestCase):
    def setUp(self):
        self.kit = load_kit("kit_pl1_det")
        self.t = tempfile.mkdtemp(prefix="pl1-det-")
        self.addCleanup(shutil.rmtree, self.t, True)

    def test_I1_antigravity_web_devbox_is_a_cloud_vm_with_its_board_in_git(self):
        env = {"ANTIGRAVITY_AGENT": "1", "HOME": "/home/user/jetski_remote_agents_3p_devbox/451bd9de"}
        with fake_platform(self.kit, env, ancestor=None):
            self.assertEqual(self.kit._board_git._platform(), "agy_web")   # P3.4e: its own profile again
            caps = self.kit._board_git._capabilities()
        self.assertEqual((caps["host"], caps["board_io"], caps["repo_access"], caps["hooks"], caps["leader"]),
                         ("cloud_vm", "git_mirror", "attached_git", False, "worker_only"))
        rules = self.kit._board_git.PLATFORM_RULES
        self.assertFalse(rules["artifact_steps"]["agy_web"])          # no ArtifactData tool there: the board is git's
        self.assertFalse(rules["stale_gate"]["agy_web"])
        self.assertFalse(rules["device_cap_gate"]["agy_web"])          # not the owner's computer
        self.assertEqual(rules["real_project_run"]["agy_web"], "orchestrator")   # one repo: the orchestrator runs it
        self.assertEqual(rules["launcher"]["agy_web"], "self")
        self.assertIsNone(rules["hook_runtime"]["agy_web"])

    def test_stress_I1_an_unknown_runtime_in_a_single_branch_clone_is_a_cloud_vm(self):
        one = os.path.join(self.t, "one")
        git_repo(one, "+refs/heads/main:refs/remotes/origin/main")
        full = os.path.join(self.t, "full")
        git_repo(full, "+refs/heads/*:refs/remotes/origin/*")
        with fake_platform(self.kit, {}, ancestor=None):
            self.kit.ROOT = one
            self.assertEqual(self.kit._board_git._platform(), "cloud")
            self.kit.ROOT = full
            self.assertEqual(self.kit._board_git._platform(), "generic")
            self.kit.ROOT = os.path.join(self.t, "not-a-repo")
            self.assertEqual(self.kit._board_git._platform(), "generic")

    def test_I1_an_attached_board_goes_back_to_git(self):
        cfg = {"kit": {"artifact": dict(ART)}}
        with fake_platform(self.kit, {"AGY_WEB": "1"}, ancestor=None), \
                mock.patch.object(self.kit._posts, "_kit_config", return_value=cfg):
            self.assertEqual(self.kit._board_git.mirror_push_allowed(), (True, ""))

    def test_I3_known_platforms_keep_their_rows_and_capabilities(self):
        want = {"web": ("cloud_vm", "artifact_mcp", "subordinate"), "cli": ("local", "local_http", "local"),
                "agy": ("local", "local_http", "local"), "arena": ("hosted_chat", "paste_only", "none"),
                "generic": ("local", "local_http", "none")}
        for pl, (host, bio, leader) in want.items():
            env, anc = PLATFORM_FIXTURES[pl]
            with self.subTest(pl), fake_platform(self.kit, env, ancestor=anc):
                self.assertEqual(self.kit._board_git._platform(), pl)
                c = self.kit._board_git._capabilities()
                self.assertEqual((c["host"], c["board_io"], c["leader"]), (host, bio, leader))
        r = self.kit._board_git.PLATFORM_RULES
        self.assertEqual([r["artifact_steps"][p] for p in ("web", "cli", "agy", "arena", "generic")], [True] + [False] * 4)
        self.assertEqual([r["real_project_run"][p] for p in ("web", "cli", "agy", "arena", "generic")],
                         ["orchestrator", "part", "part", "computer", "computer"])
        self.assertEqual([r["device_cap_gate"][p] for p in ("web", "cli", "agy", "arena", "generic")],
                         [False, True, True, False, False])
        # CM1: the kit's MCP entry is agy's only among the platforms; Claude Code is reached by its hooks
        self.assertEqual([r["mcp_entry"][p] for p in ("web", "cli", "agy", "arena", "generic")],
                         ["none", "none", "json-mcpServers", "none", "none"])

    def test_stress_I3_a_computer_runtime_in_a_single_branch_clone_stays_where_it_is(self):
        one = os.path.join(self.t, "one")
        git_repo(one, "+refs/heads/main:refs/remotes/origin/main")
        self.kit.ROOT = one
        for pl in ("cli", "agy"):
            env, anc = PLATFORM_FIXTURES[pl]
            with self.subTest(pl), fake_platform(self.kit, env, ancestor=anc):
                self.assertEqual(self.kit._board_git._platform(), pl)
        with fake_platform(self.kit, {"CLAUDE_CODE_REMOTE": "true", "AGY_WEB": "1"}, ancestor=None):
            self.assertEqual(self.kit._board_git._platform(), "web")        # Claude Code web keeps its Artifact tool

    def test_I4_a_new_cloud_platform_gets_the_cloud_rules_with_no_new_row(self):
        for env in ({"KIT_HOST": "cloud_vm"}, {"JULES_SESSION_ID": "s-1"}, {"KIT_REMOTE": "1"},
                    {"ANTIGRAVITY_APP_DATA_DIR": "/srv/jetski_remote_agents/x"}):
            with self.subTest(env), fake_platform(self.kit, env, ancestor=None):
                self.assertEqual(self.kit._board_git._platform(), "cloud", env)
                self.assertEqual(self.kit._board_git._rule("leader_role"), "worker_only")

    def test_stress_I4_a_bad_host_value_or_config_never_makes_a_cloud_vm(self):
        with fake_platform(self.kit, {"KIT_HOST": "the-moon"}, ancestor=None):
            self.kit.ROOT = os.path.join(self.t, "not-a-repo")
            self.assertEqual(self.kit._board_git._platform(), "generic")
        cfg = {"kit": {"runtime": "antigravity-web", "artifact": dict(ART)}, "board_url": ART["url"]}
        with fake_platform(self.kit, {}, ancestor="agy"), mock.patch.object(self.kit._posts, "_kit_config", return_value=cfg):
            self.assertEqual(self.kit._board_git._platform(), "agy")        # never inferred from config

    def test_I5_a_review_on_the_vm_never_pushes_the_board(self):
        cfg = {"kit": {"artifact": dict(ART)}}
        with fake_platform(self.kit, {"AGY_WEB": "1", "KIT_ROLE": "review"}, ancestor=None), \
                mock.patch.object(self.kit._posts, "_kit_config", return_value=cfg):
            ok, why = self.kit._board_git.mirror_push_allowed()
        self.assertFalse(ok)
        self.assertIn("review", why)

    def test_stress_I5_no_board_push_and_a_check_also_hold(self):
        for extra in ({"KIT_NO_BOARD_PUSH": "1"}, {"KIT_ROLE": "check"}, {"KIT_ATTACHED_CLONE": "1"}):
            with self.subTest(extra), fake_platform(self.kit, dict({"AGY_WEB": "1"}, **extra), ancestor=None):
                self.assertFalse(self.kit._board_git.mirror_push_allowed()[0], extra)


# ------------------------------------------------------------------------------------------------- done, in process
class Done(unittest.TestCase):
    def setUp(self):
        from test_platform_matrix import quiet_repo_checks
        quiet_repo_checks(self)                 # P3.1a: done's suites must never run on this repo from a test

    def _kit(self, post, d):
        from test_platform_matrix import DoneMatrix
        kit = DoneMatrix._make_kit(self, post, d)   # P4.1: the helper registers its cleanups on the test
        return kit

    def test_I2_done_on_a_cloud_vm_never_asks_for_the_artifact(self):
        post = {"title": "x", "status": "complete", "verdict": "v", "updated_at": "2026-12-02T03:00:00Z"}
        env, anc = PLATFORM_FIXTURES["cloud"]
        d = tempfile.mkdtemp(prefix="pl1-done-")
        self.addCleanup(shutil.rmtree, d, True)
        if True:
            kit = self._kit(post, d)
            mp = Path(d) / "mirror" / "board" / "posts"
            mp.mkdir(parents=True)
            (mp / "p1.json").write_text(json.dumps(post))
            with fake_platform(kit, env, ancestor=anc):
                rc, out = kit._goal_audit.done("p1")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("artifact post", out)
        self.assertNotIn("the Artifact last had", out)
        self.assertIn("pending: the orchestrator runs it", out)        # the real-project check is the orchestrator's

    def test_stress_I2_a_post_missing_from_git_is_named_as_git_not_the_artifact(self):
        post = {"title": "x", "status": "complete", "verdict": "v", "updated_at": "2026-12-02T03:00:00Z"}
        env, anc = PLATFORM_FIXTURES["cloud"]
        d = tempfile.mkdtemp(prefix="pl1-done-")
        self.addCleanup(shutil.rmtree, d, True)
        if True:
            kit = self._kit(post, d)
            mp = Path(d) / "mirror" / "board" / "posts"
            mp.mkdir(parents=True)
            (mp / "p1.json").write_text(json.dumps(dict(post, verdict="an older verdict")))
            kit._guide.keep = lambda m: ("nothing kept (test)", False)
            with fake_platform(kit, env, ancestor=anc):
                rc, out = kit._goal_audit.done("p1")
        self.assertEqual(rc, 1, out)
        self.assertIn("board's git copy", out)
        self.assertNotIn("artifact post", out)


# --------------------------------------------------------------------- a real cloud VM run (single-branch clone, git)
class CloudVM(unittest.TestCase):
    """A bare origin with main and board-mirror; a single-branch clone of main as a cloud agent makes it; the board
    attached to the Artifact in config; no Claude marker; the kit's own commands, nothing else."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="pl1-vm-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.port = free_port()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY", "GIT_", "ANTIGRAVITY"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, KIT_NO_LAUNCH="1", KIT_TEST="1",
                        KIT_TEST_GUARD=str(ROOT / "kit" / "test_guard.py"), KIT_USAGE_SELF="0",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                        AGY_WEB="1", KIT_BOARD_PORT=str(self.port), KIT_BOARD_URL="http://127.0.0.1:%d" % self.port,
                        KIT_MIRROR_SYNC="inline")
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        # B1j: wait until the board server is gone, so it writes nothing into the folder the next cleanup removes (the
        # land saw `LEFT 1: pl1-vm-...` when a server still shutting down wrote after the rmtree)
        pat = "board_server.py .*--port %d" % self.port
        subprocess.run(["pkill", "-f", pat], capture_output=True)
        for _ in range(50):
            if subprocess.run(["pgrep", "-f", pat], capture_output=True).returncode != 0:
                break
            time.sleep(0.1)
        else:
            subprocess.run(["pkill", "-9", "-f", pat], capture_output=True)

    def g(self, d, *a):
        return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, env=self.env)

    def run_(self, d, script, *a, **env):
        return subprocess.run([sys.executable, "-I", os.path.join(d, ".kit", script)] + list(a), capture_output=True,
                              text=True, env=dict(self.env, **env), cwd=d, timeout=300)

    def make_origin(self, mirror_from=None):
        """origin.git: main = this kit (its sources over .kit), board-mirror = `mirror_from`'s board or one test post."""
        self.o = os.path.join(self.t, "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.o], check=True)
        src = os.path.join(self.t, "src")
        os.makedirs(src)
        self.g(src, "init", "-q", "-b", "main")
        shutil.copytree(str(ROOT / ".kit"), os.path.join(src, ".kit"), ignore=lambda d, n: [x for x in n if x in SKIP])
        shutil.copy(str(ROOT / "kit" / "test_guard.py"), os.path.join(src, ".kit", "test_guard.py"))
        for s, inst in SOURCES:
            shutil.copy(str(ROOT / s), os.path.join(src, ".kit", inst))
        cfg = json.loads(Path(ROOT, ".kit", "config.json").read_text())
        cfg["mirror"] = {"branch": "board-mirror", "path": "../vm-mirror", "overlap_hours": 1}
        cfg.setdefault("kit", {})["artifact"] = dict(ART)          # the board is attached to the Artifact, as here
        Path(src, ".kit", "config.json").write_text(json.dumps(cfg, indent=1))
        Path(src, ".gitignore").write_text(".kit/board_data/\n.kit/run/\n__pycache__/\n")
        self.g(src, "add", "-A")
        self.g(src, "commit", "-qm", "kit")
        self.g(src, "remote", "add", "origin", self.o)
        self.assertEqual(self.g(src, "push", "-q", "origin", "main").returncode, 0)
        if mirror_from:                                             # the real board-mirror, as history
            r = subprocess.run(["git", "-C", self.o, "fetch", "-q", str(ROOT), "%s:refs/heads/board-mirror" % mirror_from],
                               capture_output=True, text=True, env=self.env)    # read from here, written in the temp origin
            self.assertEqual(r.returncode, 0, r.stderr)
        else:
            mw = os.path.join(self.t, "mw")
            if self.g(src, "worktree", "add", "-q", "--orphan", "-b", "board-mirror", mw).returncode != 0:
                # git before 2.42 has no `worktree add --orphan` (Debian 12: 2.39): the kit's own way (artifact.py init)
                for cwd, c in ((src, ["worktree", "add", "-q", "--detach", "--no-checkout", mw, "HEAD"]),
                               (mw, ["symbolic-ref", "HEAD", "refs/heads/board-mirror"]), (mw, ["read-tree", "--empty"])):
                    self.assertEqual(self.g(cwd, *c).returncode, 0, c)
            Path(mw, "board", "posts").mkdir(parents=True)
            Path(mw, "board", "posts", POST + ".json").write_text(json.dumps({
                "title": "PL1 test step", "part": "PL1", "train": "platforms", "column": "info", "status": "in progress",
                "branch": "pl1", "body": "the step", "created_at": "2026-12-02T00:00:00Z",
                "updated_at": "2026-12-02T00:00:00Z"}, indent=1))
            self.g(mw, "add", "-A")
            self.g(mw, "commit", "-qm", "board")
            self.assertEqual(self.g(mw, "push", "-q", "origin", "board-mirror").returncode, 0)

    def clone(self):
        vm = os.path.join(self.t, "vm")
        r = subprocess.run(["git", "clone", "-q", "--single-branch", "-b", "main", self.o, vm], capture_output=True,
                           text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.g(vm, "checkout", "-q", "-b", "pl1")
        return vm

    def on_origin(self, coll, doc_id):
        r = subprocess.run(["git", "-C", self.o, "show", "board-mirror:board/%s/%s.json" % (coll, doc_id)],
                           capture_output=True, text=True)
        return json.loads(r.stdout) if r.returncode == 0 else None

    def vm_session(self, vm, text):
        """The goal's sequence in the VM: board up from git, resume, form, a comment, done, save."""
        out = {}
        out["start"] = self.run_(vm, "web_takeover.py")
        self.assertIn("Board: started", out["start"].stdout, out["start"].stdout + out["start"].stderr)
        out["platform"] = subprocess.run([sys.executable, "-I", "-c", "import sys;sys.path.insert(0,'.kit');import kit;"
                                          "print(kit._board_git._platform())"], capture_output=True, text=True, cwd=vm,
                                         env=self.env).stdout.strip()
        out["resume"] = self.run_(vm, "kit.py", "resume", "--role", "part", "--post", POST)
        out["form"] = self.run_(vm, "kit.py", "form", POST, "--doing", "the goal test")
        out["comment"] = self.run_(vm, "board_cli.py", "reply", POST, "--text", text, "--from", "PL1", "--id", "pl1-vm-c1")
        out["done"] = self.run_(vm, "kit.py", "done", POST)
        out["save"] = self.run_(vm, "web_takeover.py", "save")
        return out

    def test_I1_a_cloud_vm_resumes_writes_and_its_comment_reaches_board_mirror(self):
        self.make_origin()
        vm = self.clone()
        out = self.vm_session(vm, "from a cloud VM")
        self.assertEqual(out["platform"], "cloud")
        self.assertEqual(out["resume"].returncode, 0, out["resume"].stdout + out["resume"].stderr)
        self.assertIn("part PL1", out["resume"].stdout)
        self.assertNotIn("ArtifactData", out["resume"].stdout.split("## How you work")[0])
        self.assertEqual(out["form"].returncode, 0, out["form"].stdout + out["form"].stderr)
        self.assertEqual(out["comment"].returncode, 0, out["comment"].stderr)
        self.assertNotIn("artifact post", out["done"].stdout)
        self.assertNotIn("not on the board yet", out["done"].stdout)
        self.assertEqual(out["save"].returncode, 0, out["save"].stdout + out["save"].stderr)
        self.assertNotIn("not pushed", out["save"].stdout)
        got = self.on_origin("comments", "pl1-vm-c1")
        self.assertIsNotNone(got, "the comment never reached origin/board-mirror: " + out["save"].stdout)
        self.assertEqual(got.get("text"), "from a cloud VM")
        self.assertEqual((self.on_origin("posts", POST) or {}).get("status"), "in progress")

    def test_stress_I1_another_machine_pushed_meanwhile_and_both_writes_stay(self):
        self.make_origin()
        vm = self.clone()
        self.assertIn("Board: started", self.run_(vm, "web_takeover.py").stdout)
        other = os.path.join(self.t, "other")                       # another machine writes board-mirror meanwhile
        subprocess.run(["git", "clone", "-q", "-b", "board-mirror", self.o, other], check=True, env=self.env)
        Path(other, "board", "comments").mkdir(parents=True, exist_ok=True)
        Path(other, "board", "comments", "other-c1.json").write_text(json.dumps({
            "post_id": POST, "from": "owner", "text": "from elsewhere", "created_at": "2026-12-02T01:00:00Z",
            "updated_at": "2026-12-02T01:00:00Z"}))
        self.g(other, "add", "-A")
        self.g(other, "commit", "-qm", "another machine")
        # the VM's board may push board-mirror in the background meanwhile (a refused push here failed this test under
        # load, 2026-12-10): a real other machine rebases on it and pushes again
        for _ in range(5):
            pushed = self.g(other, "push", "-q", "origin", "board-mirror")
            if pushed.returncode == 0:
                break
            self.g(other, "pull", "-q", "--rebase", "origin", "board-mirror")
        self.assertEqual(pushed.returncode, 0, pushed.stderr)
        r = self.run_(vm, "board_cli.py", "reply", POST, "--text", "from the VM", "--from", "PL1", "--id", "pl1-vm-c2")
        self.assertEqual(r.returncode, 0, r.stderr)
        s = self.run_(vm, "web_takeover.py", "save")
        self.assertEqual(s.returncode, 0, s.stdout + s.stderr)
        self.assertEqual((self.on_origin("comments", "pl1-vm-c2") or {}).get("text"), "from the VM", s.stdout)
        self.assertEqual((self.on_origin("comments", "other-c1") or {}).get("text"), "from elsewhere")

    def test_I5_a_review_on_the_vm_saves_nothing_to_git(self):
        self.make_origin()
        vm = self.clone()
        self.assertIn("Board: started", self.run_(vm, "web_takeover.py", KIT_ROLE="review").stdout)
        self.run_(vm, "board_cli.py", "reply", POST, "--text", "a review's note", "--from", "review", "--id", "pl1-vm-r1",
                  KIT_ROLE="review")
        s = self.run_(vm, "web_takeover.py", "save", KIT_ROLE="review")
        self.assertIn("not pushed", s.stdout)
        self.assertIsNone(self.on_origin("comments", "pl1-vm-r1"))

    def test_I7_goal_this_repos_real_board_resumes_in_a_fresh_clone_and_writes_back(self):
        """[goal] The real board: this repo's live board copy names the step, its real board-mirror seeds the clone,
        and the VM's comment lands on (a copy of) that board-mirror, next to every real post."""
        db = ROOT / ".kit" / "board_data" / "board.db"
        ref = next((r for r in ("refs/remotes/origin/board-mirror", "refs/heads/board-mirror")
                    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", r],
                                      capture_output=True).returncode == 0), None)
        if not db.is_file() or not ref:
            self.skipTest("no live board here (.kit/board_data/board.db) or no board-mirror ref")
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        row = con.execute("SELECT data FROM docs WHERE collection='posts' AND doc_id=?", (POST,)).fetchone()
        n_live = con.execute("SELECT COUNT(*) FROM docs WHERE collection='posts'").fetchone()[0]
        con.close()
        self.assertIsNotNone(row, "the live board has no post %s" % POST)
        self.assertEqual(json.loads(row[0]).get("part"), "PL1")
        self.make_origin(mirror_from=ref)
        vm = self.clone()
        out = self.vm_session(vm, "goal test: a fresh single-branch clone wrote this")
        self.assertEqual(out["platform"], "cloud")
        self.assertEqual(out["resume"].returncode, 0, out["resume"].stdout[-600:] + out["resume"].stderr[-600:])
        self.assertIn(POST, out["resume"].stdout)
        self.assertEqual(out["save"].returncode, 0, out["save"].stdout + out["save"].stderr)
        got = self.on_origin("comments", "pl1-vm-c1")
        self.assertIsNotNone(got, out["save"].stdout)
        n_mirror = len(self.g(self.o, "ls-tree", "--name-only", "board-mirror", "board/posts/").stdout.split())
        self.assertGreater(n_mirror, min(100, n_live // 2), "the real posts are not all on board-mirror after the save")


if __name__ == "__main__":
    unittest.main()
