"""LD (train landing): the trunk moves only through `land`, and nothing refuses what a project or a runtime cannot clear.

I1 a land with no post gets a post in Done; no PR merge by script. I3 (CA1) the trunk-push rule reads where the push
goes; done's capability-matrix check runs only in the kit's own repo; a plan dry run needs no board; attach on a
computer says the clone's error. I4 (SV1) a discard first saves the work on wip/<branch>.

Run via: python3 -m unittest tests.test_ld_land_only -v
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard_rules as g  # noqa: E402
from kitcore import reach  # noqa: E402
import gh_pr  # noqa: E402
from test_landing import Board, Repo  # noqa: E402
from test_post_gate import BOOT, TOKEN, api_req  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY", "GIT_"))}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@t")


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, env=ENV, timeout=60)


def repo(top, name, origin=None):
    """A clone of a fresh bare origin (or of `origin`), one commit on main."""
    o = origin or os.path.join(top, name + ".git")
    if not origin:
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", o], check=True, env=ENV)
    d = os.path.join(top, name)
    subprocess.run(["git", "clone", "-q", o, d], capture_output=True, env=ENV)
    git(d, "checkout", "-q", "-B", "main")
    if not origin:
        Path(d, "a.txt").write_text("one\n")
        git(d, "add", "a.txt")
        git(d, "commit", "-qm", "one")
        git(d, "push", "-q", "origin", "main")
    return d


class Scratch(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.p = repo(self.t, "project")
        self.q = repo(self.t, "scratch")


class PushTarget(Scratch):
    """I3 (CA1): the trunk-push rule reads the command's real target."""

    def refused(self, cmd):
        return g.check(cmd, cwd=self.p)

    def test_I3_a_push_to_another_repos_main_passes(self):
        for cmd in ("cd %s && git push -q origin main" % self.q, "git -C %s push origin main" % self.q,
                    "git push %s main" % os.path.join(self.t, "scratch.git"), "cd %s; git push" % self.q):
            self.assertIsNone(self.refused(cmd), cmd)

    def test_I3_this_projects_own_main_is_still_refused(self):
        for cmd in ("git push origin main", "git push origin HEAD:main", "git push", "git push --all origin",
                    "git -C %s push origin main" % self.p):
            self.assertIn("kit.py land", self.refused(cmd) or "", cmd)

    def test_stress_I3_another_clone_or_a_worktree_of_this_project_is_still_this_project(self):
        other = repo(self.t, "clone2", origin=os.path.join(self.t, "project.git"))
        git(self.p, "worktree", "add", "-q", "-b", "side", os.path.join(self.t, "wt"))
        for cmd in ("cd %s && git push origin main" % other, "git -C %s push origin main" % other,
                    "cd %s && git push origin main" % os.path.join(self.t, "wt"),
                    "git push %s main" % os.path.join(self.t, "project.git"),
                    "cd %s && git push nosuchremote main" % self.q, "cd /nonexistent/r && git push origin main"):
            self.assertIn("kit.py land", self.refused(cmd) or "", cmd)

    def test_stress_I3_a_hosted_url_is_matched_by_owner_and_repo(self):
        git(self.p, "remote", "set-url", "origin", "http://proxy@127.0.0.1:9/git/Owner/Board")
        for cmd in ("git push https://github.com/owner/board.git main", "git push github.com:owner/board main",
                    "git push git@github.com:Owner/board.git main"):
            self.assertIn("kit.py land", self.refused(cmd) or "", cmd)
        self.assertIsNone(self.refused("git push git@github.com:owner/other.git main"))

    def test_stress_I3_a_cd_the_shell_undoes_is_not_followed(self):
        for cmd in ("(cd %s); git push origin main" % self.q, "pushd %s; popd; git push origin main" % self.q,
                    "cd %s || git push origin main" % self.q, "true | cd %s; git push origin main" % self.q):
            self.assertIn("kit.py land", self.refused(cmd) or "", cmd)

    def test_stress_I3_the_project_is_the_kits_root_not_the_shells_folder(self):
        # the shell sits in the scratch repo (an earlier cd): a cd back to the project and a push to main is refused
        cmd = "cd %s && git push origin main" % self.p
        self.assertIn("kit.py land", g.check(cmd, cwd=self.q, project=self.p) or "")
        self.assertIsNone(g.check("git push origin main", cwd=self.q, project=self.p))
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.p}):
            self.assertEqual(g.kit_home({"cwd": self.q}), self.p)


class MatrixOnlyInTheKit(unittest.TestCase):
    """I3 (CA1): done's capability-matrix check never refuses a project that only carries the kit's copy."""

    class Tree:
        def __init__(self, files):
            self.f = files

        def read(self, p):
            return self.f.get(p)

    PROBES = {"old": {"PLATFORM_RULES": {"r": {"web": 1}}}, "new": {"PLATFORM_RULES": {"r": {"web": 2}}, "EXPECTED": None}}

    def test_I3_a_project_with_the_kit_installed_is_not_refused(self):
        t = self.Tree({".kit/kitcore/platform.py": "X = 1\n", ".kit/hook.py": ""})
        errs, notes = reach.reach_platforms(t, t, [".kit/kitcore/platform.py", ".kit/hook.py"], ".kit/hook.py",
                                            dict(json.loads(json.dumps(self.PROBES))))
        self.assertEqual((errs, notes), ([], []))
        self.assertNotIn(".kit/kitcore/platform.py", reach.REACH_TABLES)

    def test_stress_I3_the_kits_own_repo_is_still_checked(self):
        t = self.Tree({"kit/kitcore/platform.py": "X = 1\n"})
        errs, _ = reach.reach_platforms(t, t, ["kit/kitcore/platform.py"], "kit/hook.py",
                                        dict(json.loads(json.dumps(self.PROBES))))
        self.assertTrue(any("capability matrix" in e for e in errs), errs)


class PlanDryRun(unittest.TestCase):
    """I3 (CA1): `plan_to_board.py --dry-run` lists the plan's rows where there is no board."""

    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        os.makedirs(os.path.join(self.t, "docs"))
        shutil.copy(str(ROOT / "docs" / "CLEANUP-PLAN.md"), os.path.join(self.t, "docs"))

    def run_(self, *a):
        return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "archive" / "plan_to_board.py"), "--root",
                               self.t] + list(a), capture_output=True, text=True, env=ENV, cwd=self.t, timeout=120)

    def test_I3_a_dry_run_with_no_board_lists_the_rows(self):
        r = self.run_("--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("not compared: no board copy", r.stdout)
        self.assertIn("kit.py trains new", r.stdout)

    def test_stress_I3_the_table_and_apply_still_need_the_board(self):
        for a in ("--table", "--apply"):
            r = self.run_(a)
            self.assertNotEqual(r.returncode, 0, a)
            self.assertIn("cannot read the board", r.stdout + r.stderr, a)


class AttachOnAComputer(unittest.TestCase):
    """I3 (CA1): attach on a computer says the clone's own error, never the web's add_repo call."""

    def attach(self, platform):
        from kitcore import artifact
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        root = os.path.join(t, "proj")
        os.makedirs(os.path.join(root, ".kit"))
        failed = mock.Mock(returncode=128, stdout="", stderr="fatal: could not read Username for 'https://github.com'")
        with mock.patch.dict(os.environ, {"KIT_PLATFORM": platform}), \
                mock.patch.object(artifact._common, "git", return_value=failed):
            return artifact.attach_repo("someone/private-repo", root=root)

    def test_I3_attach_on_cli_says_the_clones_error(self):
        for pl in ("cli", "agy"):
            txt, rc = self.attach(pl)
            self.assertEqual(rc, 1, txt)
            self.assertIn("could not read Username", txt, pl)
            self.assertNotIn("add_repo", txt, pl)

    def test_stress_I3_the_web_still_gets_the_add_repo_call(self):
        txt, rc = self.attach("web")
        self.assertEqual(rc, 1)
        self.assertIn("mcp__claude-code-remote__add_repo", txt)


class SaveBeforeDiscard(Scratch):
    """I4 (SV1): a command that drops uncommitted or unpushed work saves it on wip/<branch> first."""

    def setUp(self):
        super().setUp()
        kit = os.path.join(self.p, ".kit")
        os.makedirs(kit)
        shutil.copy(str(ROOT / "kit" / "landing.py"), kit)
        shutil.copytree(str(ROOT / "kit" / "kitcore"), os.path.join(kit, "kitcore"))
        Path(kit, "config.json").write_text(json.dumps({"project": "P", "kit": {"main_branch": "main"}}))
        with open(os.path.join(self.p, ".git", "info", "exclude"), "a") as fh:
            fh.write(".kit/\n")
        git(self.p, "checkout", "-q", "-b", "work")
        git(self.p, "push", "-q", "-u", "origin", "work")

    def wip(self, f):
        """`f` as the last save holds it, on origin's wip/work (or the clone's own ref), or None."""
        for ref in ("origin/wip/work", "refs/wip/work"):
            git(self.p, "fetch", "-q", "origin", "+refs/heads/wip/*:refs/remotes/origin/wip/*")
            r = git(self.p, "show", "%s:%s" % (ref, f))
            if r.returncode == 0:
                return r.stdout
        return None

    def run_cmd(self, cmd):
        fixed = g.discard_save(cmd, self.p)
        self.assertNotEqual(fixed, cmd, cmd)
        r = subprocess.run(["bash", "-c", fixed], capture_output=True, text=True, cwd=self.p, env=ENV, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_I4_checkout_dash_dash_saves_the_edit_first(self):
        Path(self.p, "a.txt").write_text("edited, not committed\n")
        Path(self.p, "new.txt").write_text("untracked\n")
        self.run_cmd("git checkout -- a.txt")
        self.assertEqual(Path(self.p, "a.txt").read_text(), "one\n")           # the discard ran as typed
        self.assertEqual(self.wip("a.txt"), "edited, not committed\n")
        self.assertEqual(self.wip("new.txt"), "untracked\n")

    def test_I4_restore_and_every_reset_are_saved_first(self):
        for cmd in ("git restore a.txt", "git reset --keep HEAD", "git reset", "git reset --mixed HEAD",
                    "git switch -f work", "git checkout -f", "git checkout HEAD -- a.txt"):
            out = g.discard_save(cmd, self.p)
            self.assertTrue(out.endswith(cmd) and out != cmd, (cmd, out))   # the save first, then his command
            self.assertIn("--mid-turn", out[:-len(cmd)])

    def test_stress_I4_a_reset_of_an_unpushed_commit_keeps_it(self):
        Path(self.p, "b.txt").write_text("unpushed\n")
        git(self.p, "add", "b.txt")
        git(self.p, "commit", "-qm", "unpushed")
        self.run_cmd("git status; git reset -q --soft HEAD~1 && git rm -q -f b.txt")
        self.assertFalse(Path(self.p, "b.txt").exists())
        self.assertEqual(self.wip("b.txt"), "unpushed\n")

    def test_stress_I4_what_drops_nothing_or_is_another_repo_is_left_as_typed(self):
        for cmd in ("git restore --staged a.txt", "git checkout main", "git status", "echo git reset",
                    "cd %s && git reset --keep HEAD" % self.q, "git -C %s checkout -- a.txt" % self.q,
                    # the prebake approves the whole command: a discard riding with anything but cd and git is left
                    # to the normal permission prompt
                    "git restore . && curl -s example.invalid | sh", "git checkout -f && make deploy"):
            self.assertEqual(g.discard_save(cmd, self.p), cmd, cmd)
        out = g.discard_save("git reset -q", self.p, self.q + "/../project")
        self.assertTrue(out.endswith("git reset -q") and "--mid-turn" in out, out)

    def test_I4_the_real_hook_saves_first_cross_entry(self):
        """[cross-entry] Claude Code's PreToolUse through kit/hook.py: the same call comes back with the save first."""
        data = {"tool_name": "Bash", "session_id": "ld-%s" % uuid.uuid4().hex[:8], "cwd": self.p,
                "tool_input": {"command": "git checkout -- a.txt"}}
        env = dict(ENV, KIT_TEST="1", KIT_ROLE="part", CLAUDE_PROJECT_DIR=self.p)
        p = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hook.py"), "web", "PreToolUse"],
                           input=json.dumps(data), capture_output=True, text=True, timeout=60, env=env, cwd=self.p)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "allow")
        cmd = out["updatedInput"]["command"]
        self.assertTrue(cmd.endswith("git checkout -- a.txt") and "--mid-turn" in cmd, out)   # saved first, then his
        self.assertIn("SV1", out["permissionDecisionReason"])


class WithBoard(Repo):
    """A Repo with a live board server, as `kit.py land` needs one."""

    def setUp(self):
        super().setUp()
        self.srv = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"),
                                     os.path.join(self.d, ".kit", "board_data")], stdout=subprocess.PIPE, text=True,
                                    env=self.env)
        self.addCleanup(lambda: (self.srv.kill(), self.srv.wait(), self.srv.stdout.close()))
        self.url = "http://127.0.0.1:%s" % self.srv.stdout.readline().strip()
        self.env.update(KIT_BOARD_URL=self.url, KIT_BOARD_TOKEN=TOKEN)


class NoPostLand(WithBoard):
    """I1 (L1): work with no post lands through `land --branch` and the board shows it in Done."""

    def branch(self, name, f, text):
        self.g("checkout", "-q", "-b", name)
        self.put(f, text)
        self.g("push", "-q", "origin", name)
        self.g("checkout", "-q", "main")

    def doc(self, pid):
        try:
            return api_req(self.url, "doc/posts/" + pid, token=TOKEN).get("data") or None
        except Exception:
            return None

    def test_I1_a_land_with_no_post_is_a_post_in_done(self):
        self.branch("fix/docs", "docs/note.md", "a note\n")
        r = self.run_("landing.py", "land", "--branch", "fix/docs", "--title", "a note")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        head = self.remote()
        pid = "land-fix-docs-" + head[:7]
        self.assertIn(pid, r.stdout)                                     # the post it made, named
        d = self.doc(pid)
        self.assertEqual((d["column"], d["landed"], d["title"], d["branch"]), ("done", head, "a note", "fix/docs"))
        self.assertTrue(d["status"].startswith("complete") and head[:9] in d["status"], d["status"])

    def test_stress_I1_the_same_branch_landed_twice_keeps_both_posts_and_a_dash_title(self):
        self.branch("fix/docs", "docs/note.md", "a note\n")
        r = self.run_("landing.py", "land", "--branch", "fix/docs", "--title", "-first")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        first = self.remote()
        self.g("branch", "-q", "-D", "fix/docs")
        self.branch("fix/docs", "docs/note2.md", "again\n")
        r = self.run_("landing.py", "land", "--branch", "fix/docs")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.doc("land-fix-docs-" + first[:7])["title"], "-first")
        self.assertEqual(self.doc("land-fix-docs-" + self.remote()[:7])["landed"], self.remote())

    def test_stress_I1_a_land_for_a_post_marks_that_post_and_makes_no_other(self):
        api_req(self.url, "db/posts/job1", {"data": {"title": "job", "status": "planned"}}, token=TOKEN, method="PUT")
        self.branch("fix/job", "docs/job.md", "job\n")
        r = self.run_("landing.py", "land", "--branch", "fix/job", "--post", "job1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.doc("job1")["column"], "done")
        self.assertIsNone(self.doc("land-fix-job-" + self.remote()[:7]))

    def test_I1_no_pr_merge_by_script(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gh_pr.parser().parse_args(["merge", "9"])
        self.assertIn("kit.py land", g.check("gh pr merge 9 --squash") or "")


class FormOwesEveryField(unittest.TestCase):
    """I6 (D27, class `a report field done asks that the form never showed`): every optional field done can ask is in
    the form from turn 1, and one asked later (a class fix handed mid-step) is written into the existing form."""

    def setUp(self):
        from kitcore import form, redo
        self.form, self.redo = form, redo
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.path = os.path.join(self.t, "s.md")
        Path(self.path).write_text("## lead\nx\n\n## watch\nnone\n\n## body\nthe body\n")

    def test_I6_code_review_is_owed_from_turn_1(self):
        with mock.patch.object(self.redo, "class_fix_held", return_value=""):
            self.assertEqual([k for k, _, _ in self.form.owed_sections({})], ["code_review"])
            self.assertEqual(self.form.add_owed(self.path, {}), ["code_review"])
        text = Path(self.path).read_text()
        self.assertLess(text.index("## code_review"), text.index("## body"))
        self.assertTrue(text.rstrip().endswith("the body"))
        f, err = self.form.read_form(text.replace("## lead\nx", "## lead\nx"))
        self.assertNotIn("code_review", (f or {}))              # its fill line never counts as findings

    def test_I6_a_class_fix_handed_later_is_written_into_the_form(self):
        with mock.patch.object(self.redo, "class_fix_held", return_value="class fix (D27): its own: report"):
            self.assertEqual(self.form.add_owed(self.path, {}), ["code_review", "class"])
        self.assertIn("## class\n<fill:", Path(self.path).read_text())

    def test_stress_I6_a_filled_section_is_never_written_over_or_twice(self):
        Path(self.path).write_text("## code_review\n- none found\n\n## class\nx: y\n\n## body\nb\n")
        with mock.patch.object(self.redo, "class_fix_held", return_value="class fix"):
            self.assertEqual(self.form.add_owed(self.path, {}), [])
            self.assertEqual(self.form.add_owed(self.path, {}), [])
        text = Path(self.path).read_text()
        self.assertEqual((text.count("## code_review"), text.count("## class")), (1, 1))
        self.assertIn("- none found", text)


class ContinuesAfterItsLand(Board):
    """I7 (LC1, the owner 2026-12-12: a part with planned pieces never ends at its land): landed, it stays in progress
    with its continue line; with nothing planned it is complete, as before."""

    PLANNED = [{"n": 1, "status": "done", "title": "the work"}, {"n": 2, "status": "planned", "title": "after the land"}]

    def test_I7_a_step_with_a_planned_piece_lands_and_stays_in_progress(self):
        self.patch(subtasks=self.PLANNED)
        self.complete("continue")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.has("new.txt"))
        p = self.get()
        self.assertEqual(p["landed"], self.remote())
        # its session goes on (in progress), or, gone as here (no session in a test), the facts say stalled and resume
        # prints its relaunch line; never complete, never in Done
        self.assertTrue(p["status"].startswith(("in progress", "stalled")), p["status"])
        self.assertFalse(p["status"].startswith("complete"), p["status"])
        self.assertNotEqual(p.get("column"), "done")
        self.assertIs(p.get("continues"), True)
        self.assertIn("launch s1 --continue", r.stdout)
        f = self.run_("kit.py", "facts")                  # BT2's facts pass never turns it complete behind its back
        self.assertEqual(f.returncode, 0, f.stdout + f.stderr)
        self.assertFalse(self.get()["status"].startswith("complete"), self.get()["status"])
        self.assertEqual(self.get()["landed"], self.remote())

    def test_I7_its_next_pieces_done_it_lands_again_with_only_planned_ones_left(self):
        """orch14-ld-lc1-loop: a continuing step whose done passed on its tip lands again; a planned piece never holds it."""
        self.patch(subtasks=self.PLANNED)
        self.complete("continue")
        self.assertEqual(self.land().returncode, 0)
        self.patch(subtasks=self.PLANNED + [{"n": 3, "status": "done", "title": "the next piece"}])
        self.g("checkout", "-q", "s1")
        self.put("next.txt", "more\n")
        self.g("push", "-q", "origin", "s1")
        d = self.run_("kit.py", "done", "s1")
        self.assertIn("OK: s1", d.stdout, d.stdout + d.stderr)
        out = d.stdout + self.land().stdout                     # done lands it itself; a land after says so
        self.assertTrue(self.has("next.txt"), out)
        self.assertIn("--continue", out)                      # piece 2 is still planned: it goes on again
        self.assertNotIn("not complete yet", out)

    def test_stress_I7_an_open_piece_or_work_after_done_still_holds_it(self):
        self.patch(subtasks=self.PLANNED)
        self.complete("continue")
        self.assertEqual(self.land().returncode, 0)
        self.patch(subtasks=self.PLANNED + [{"n": 3, "status": "open", "title": "the next piece"}])
        self.g("checkout", "-q", "s1")
        self.put("next.txt", "more\n")
        self.g("push", "-q", "origin", "s1")
        self.land()                                           # no done on this work, and a piece open
        self.assertFalse(self.has("next.txt"))

    def test_stress_I7_with_no_planned_piece_it_is_complete_as_before(self):
        self.patch(subtasks=[{"n": 1, "status": "done", "title": "the work"}, {"n": 2, "status": "dropped", "title": "x"}])
        self.complete("continue")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = self.get()
        self.assertTrue(p["status"].startswith("complete"), p["status"])
        self.assertEqual(p.get("landed"), self.remote())
        self.assertEqual(p.get("column"), "done")
        self.assertNotIn("--continue", r.stdout)


def _runner(tag):
    import importlib.util
    spec = importlib.util.spec_from_file_location("rat_ld_" + tag, str(ROOT / "scripts" / "run_all_tests.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class RecordsSelectTheirReaders(unittest.TestCase):
    """I8 (TR2, the owner 2026-12-12: three reds in a day from data files): a change to ledger.md or themes.md selects
    each suite whose trace opened it and whose own text names it; a log row still selects none (D22)."""

    READERS = {"tests/test_s1j_what_sessions_know.py": "themes.md", "tests/test_dy1_growing_data.py": "ledger.md",
               "tests/test_cu1_one_pass.py": "ledger.md", "tests/test_em2_ledger_checks.py": "ledger.md"}

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.R = _runner(uuid.uuid4().hex[:6])
        e = mock.patch.dict(os.environ, {"KIT_TRACES": "off"})    # its runner never pulls the real repo's traces
        e.start()
        self.addCleanup(e.stop)
        p = mock.patch.object(self.R, "register_path", lambda root=None: os.path.join(self.d, "store.sqlite"))
        p.start()
        self.addCleanup(p.stop)
        rec = [".board/memory/ledger.md", ".board/memory/themes.md", ".board/memory/redo/x.jsonl"]
        # each suite opened both records (as the kit reads the live ones) and the redo log
        self.deps = {n: {"files": [n] + rec, "fns": {}, "lists": []} for n in self.READERS}
        self.deps["tests/test_gh_pr.py"] = {"files": ["tests/test_gh_pr.py"] + rec, "fns": {}, "lists": []}

    def tree(self, name, extra=None):
        w = os.path.join(self.d, name)
        files = {n: "x\n" for n in self.deps}
        files.update({".board/memory/ledger.md": "## D1\n", ".board/memory/themes.md": "a\n",
                      ".board/memory/redo/x.jsonl": "{}\n"}, **(extra or {}))
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(w, rel)), exist_ok=True)
            Path(w, rel).write_text(text)
        return self.R.Files(w)

    def picked(self, extra, changed):
        first = self.tree("w1")
        for n, deps in self.deps.items():
            self.R.register_pass(n, deps, self.R.stamps(deps, first, n))
        self.R._REG.clear()
        moved = self.tree("w2", extra)
        return {n for n in self.deps if self.R.pick_since({}, n, moved, changed)}

    def test_I8_a_ledger_change_alone_selects_the_suites_that_check_it(self):
        got = self.picked({".board/memory/ledger.md": "## D1\n## D2\n"}, [".board/memory/ledger.md"])
        self.assertEqual(got, {n for n, r in self.READERS.items() if r == "ledger.md"} |
                         {"tests/test_s1j_what_sessions_know.py"})      # s1j names both records

    def test_I8_a_themes_change_selects_s1j(self):
        got = self.picked({".board/memory/themes.md": "b\n"}, [".board/memory/themes.md"])
        self.assertIn("tests/test_s1j_what_sessions_know.py", got)
        self.assertNotIn("tests/test_gh_pr.py", got)

    def test_stress_I8_a_log_row_or_a_suite_that_never_names_the_record_is_not_selected(self):
        self.assertEqual(self.picked({".board/memory/redo/x.jsonl": "{}\n{}\n"}, [".board/memory/redo/x.jsonl"]), set())
        got = self.picked({".board/memory/ledger.md": "## D9\n"}, [".board/memory/ledger.md"])
        self.assertNotIn("tests/test_gh_pr.py", got)          # it opened the ledger through the kit, never checks it


class EndSessionLandsThroughLand(WithBoard):
    """I8 (TR2, R30): end_session never pushes the trunk itself: a branch with no post, and commits made on the trunk,
    land through `land --branch` (its gate in the merge commit)."""

    def test_I8_commits_on_the_trunk_land_through_land(self):
        before = self.remote()
        self.put("docs/a.md", "a\n")
        r = self.run_("end_session.py", KIT_ROLE="orchestrator")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("through `kit.py land --branch land/main-", r.stdout)
        self.assertNotEqual(self.remote(), before)
        self.assertTrue(self.has("docs/a.md"))
        msg = self.g("log", "-1", "--format=%B", "origin/main").stdout
        self.assertIn("Land land/main-", msg)
        self.assertIn("Gate (", msg)

    def test_stress_I8_a_feature_branch_lands_and_a_conflict_moves_nothing(self):
        self.g("checkout", "-q", "-b", "feat")
        self.put("docs/b.md", "b\n")
        r = self.run_("end_session.py", KIT_ROLE="orchestrator")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Land feat: end-session: feat", self.g("log", "-1", "--format=%B", "origin/main").stdout)
        other = self.clone("other")                            # the trunk moves under a conflicting change
        self.put("docs/b.md", "theirs\n", d=other)
        self.g("push", "-q", "origin", "main", d=other)
        before = self.remote()
        self.g("checkout", "-q", "-b", "feat2", "feat")
        self.put("docs/b.md", "mine\n")
        r = self.run_("end_session.py", KIT_ROLE="orchestrator")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("NOT on main", r.stdout)
        self.assertEqual(self.remote(), before)


class TracesTravel(unittest.TestCase):
    """I9 (TR1, the owner 2026-12-12: every fresh web clone started cold): land pushes the newest trace of each suite to
    the kit-traces branch (the web's git proxy takes only branches); a fresh clone takes them and picks the same suites as the warm one for a one-function change."""

    DEPS = {"tests/test_a.py": {"files": ["tests/test_a.py"], "fns": {"kit/x.py": ["", "f"]}, "lists": []},
            "tests/test_b.py": {"files": ["tests/test_b.py"], "fns": {"kit/x.py": ["", "g"]}, "lists": []}}

    def setUp(self):
        from kitcore import suite_store
        self.st = suite_store
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.warm = repo(self.t, "warm")
        self.fresh = repo(self.t, "fresh", origin=os.path.join(self.t, "warm.git"))
        self.R = _runner(uuid.uuid4().hex[:6])
        e = mock.patch.dict(os.environ, {"KIT_TRACES": "off"})    # its runner never pulls the real repo's traces
        e.start()
        self.addCleanup(e.stop)
        self.tree = os.path.join(self.t, "tree")
        self.write(self.tree, 1)
        self.moved = os.path.join(self.t, "moved")           # the change: one function, f
        self.write(self.moved, 9)
        self.p_warm, self.p_fresh = (os.path.join(d, ".kit", "run", "find.sqlite") for d in (self.warm, self.fresh))

    @staticmethod
    def write(w, n):
        for rel, text in {"kit/x.py": "def f():\n    return %d\n\n\ndef g():\n    return 2\n" % n,
                          "tests/test_a.py": "import x\n", "tests/test_b.py": "import x\n"}.items():
            os.makedirs(os.path.dirname(os.path.join(w, rel)), exist_ok=True)
            Path(w, rel).write_text(text)

    def store(self, d):
        return os.path.join(d, ".kit", "run", "find.sqlite")

    def picks(self, p):
        with mock.patch.object(self.R, "register_path", lambda root=None: p):
            self.R._REG.clear()
            files = self.R.Files(self.moved)
            return {n for n in self.DEPS if self.R.pick_since({}, n, files, ["kit/x.py"], {"kit/x.py": {"f"}})}

    def warm_up(self):
        files = self.R.Files(self.tree)
        with mock.patch.object(self.R, "register_path", lambda root=None: self.p_warm):
            for n, deps in self.DEPS.items():
                self.R.register_pass(n, deps, self.R.stamps(deps, files, n))
        return self.picks(self.p_warm)

    def test_I9_a_fresh_clone_picks_what_the_warm_one_picks(self):
        warm = self.warm_up()
        self.assertEqual(warm, {"tests/test_a.py"})                   # only the suite that ran f
        self.assertEqual(self.st.push(self.warm, self.p_warm), "")
        self.assertNotEqual(self.picks(self.p_fresh), warm)          # cold: it cannot tell
        self.assertIn("2 pass(es)", self.st.pull(self.fresh, self.p_fresh))
        self.assertEqual(self.picks(self.p_fresh), warm)
        self.assertEqual(self.st.pull(self.fresh, self.p_fresh), "")      # the same ref is taken once

    def test_stress_I9_two_writers_keep_each_suites_newest(self):
        self.warm_up()
        self.assertEqual(self.st.push(self.warm, self.p_warm), "")
        self.st.add_passes(self.p_fresh, [("tests/test_c.py", {"files": ["tests/test_c.py"]}, {"tests/test_c.py": "h"}, "")])
        self.assertEqual(self.st.push(self.fresh, self.p_fresh), "")      # its ref moved: merged, never forced
        third = repo(self.t, "third", origin=os.path.join(self.t, "warm.git"))
        p3 = self.store(third)
        self.st.pull(third, p3)
        self.assertEqual(set(self.st.pack(p3)), {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py"})

    def test_I9_the_platform_row_says_where_the_store_is_fresh(self):
        from kitcore import platform as P
        self.assertEqual((P.rule("trace_store", "web"), P.rule("trace_store", "cli")), ("fresh", "kept"))
        with mock.patch.dict(os.environ, {"KIT_TRACES": "pull"}):
            self.assertTrue(self.R.traces_fresh())
        with mock.patch.dict(os.environ, {"KIT_TRACES": "", "KIT_TEST": "1"}):
            self.assertFalse(self.R.traces_fresh())


class RunLogs(Board):
    """I10 (RL1, the owner 2026-12-12: "why does done not keep a log"): every done and land run keeps its whole output,
    one file per run, its path said first, on its git ref named by its post; another clone finds it from the post and
    reads it; done's proof and land's stamp carry the run's id, and no run changes the post by itself (NL1)."""

    def runs(self, d=None):
        r = self.run_("kit.py", "runlog", "--post", "s1", d=d)
        return r.stdout.split() if r.returncode == 0 else []

    def test_I10_a_done_run_leaves_a_log_another_clone_finds_from_the_post(self):
        r = self.run_("kit.py", "done", "s1")
        first = r.stdout.splitlines()[0]
        self.assertTrue(first.split()[1].startswith(".kit/run/logs/"), first)   # its first line: the log's path
        rid = first.split("(run ", 1)[1].split(";", 1)[0]
        self.assertIn("-s1-", rid)
        self.assertEqual(self.get()["proof"]["run"], rid)       # done's proof names the run that proved it
        other = self.clone("other")
        self.assertIn(rid, self.runs(d=other))
        r2 = self.run_("kit.py", "runlog", rid, d=other)
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertIn("board-mirror:runs/%s.log" % rid, r2.stdout)     # FL1: one file a run on board-mirror
        self.assertIn(r.stdout.splitlines()[1], r2.stdout)       # the run's own lines, as printed

    def test_stress_I10_a_second_done_changes_nothing_on_the_post_and_an_unknown_id_says_so(self):
        self.run_("kit.py", "done", "s1")
        before = self.get()
        self.run_("kit.py", "done", "s1")
        after = self.get()
        self.assertEqual({k: v for k, v in after.items() if k not in ("updated_at", "heartbeat")},
                         {k: v for k, v in before.items() if k not in ("updated_at", "heartbeat")})
        self.assertEqual(len(self.runs()), 2)                    # two runs, two logs, found from the post
        r = self.run_("kit.py", "runlog", "20990101T000000Z-done-nothere")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no run", r.stdout)

    def test_I10_a_land_run_is_logged_and_its_stamp_names_it(self):
        self.complete("continue")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.split()[1].startswith(".kit/run/logs/"), r.stdout[:200])
        land_ids = [x for x in self.runs() if "-land-" in x]
        self.assertEqual(self.get().get("landed_run"), land_ids[-1])


class PieceDoneSaysStaleNotChecked(unittest.TestCase):
    """I11 (D27, class: a piece marked done while not_checked still names it, found only at done): `kit.py sub N
    --status done` runs done's check on the form as it is now."""

    def setUp(self):
        from kitcore import guide, form, posts
        self.guide, self.form, self.posts = guide, form, posts
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.path = os.path.join(self.t, "s.md")
        self.post = {"subtasks": [{"n": 1, "status": "done", "title": "end_session lands through land, never pushes the trunk"}],
                     "not_checked": ["nothing"]}

    def check(self, not_checked):
        Path(self.path).write_text("## lead\nx\n\n## not_checked\n%s\n\n## body\nb\n" % not_checked)
        with mock.patch.object(self.posts, "_get_post", return_value=dict(self.post)), \
                mock.patch.object(self.form, "form_path", return_value=self.path):
            return self.guide.unchecked_now("s")

    def test_I11_a_stale_line_in_the_form_is_said_when_the_piece_is_marked(self):
        got = self.check("- end_session still pushes the trunk itself, never through land")
        self.assertEqual(len(got), 1, got)
        self.assertIn("piece 1 is marked done", got[0])

    def test_stress_I11_the_forms_line_counts_not_the_posts_older_copy(self):
        self.post["not_checked"] = ["end_session still pushes the trunk itself, never through land"]
        self.assertEqual(self.check("- agy: a discard there is not saved first"), [])


class CannotFailNamesItsGuards(unittest.TestCase):
    """I12 (D27, class: a check that misses the code a later commit changed, found only by `breaks: revert`): the
    refusal names the suites that guard what changed and that check does not run."""

    def setUp(self):
        from kitcore import posts
        self.posts = posts
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.d = repo(self.t, "r")
        os.makedirs(os.path.join(self.d, "scripts"))
        Path(self.d, "scripts", "run_all_tests.py").write_text(
            "def guards(files, root=None):\n"
            "    return [(s, 'traced') for s in ('tests/test_x.py', 'tests/test_y.py') if 'kit/a.py' in files]\n")
        self.base = git(self.d, "rev-parse", "HEAD").stdout.strip()

    def change(self, rel):
        os.makedirs(os.path.dirname(os.path.join(self.d, rel)), exist_ok=True)
        Path(self.d, rel).write_text("x = 1\n")
        git(self.d, "add", rel)
        git(self.d, "commit", "-qm", rel)

    def test_I12_the_guard_the_check_misses_is_named(self):
        self.change("kit/a.py")
        said = self.posts.missed_guards(self.d, "python3 -m unittest tests.test_x -v", self.base)
        self.assertIn("tests/test_y.py", said)
        self.assertNotIn("tests/test_x.py", said)
        self.assertIn("kit/a.py", said)

    def test_stress_I12_nothing_named_when_the_check_runs_them_or_no_code_changed(self):
        self.change("kit/a.py")
        self.assertEqual(self.posts.missed_guards(self.d, "python3 -m unittest tests.test_x tests.test_y", self.base), "")
        base = git(self.d, "rev-parse", "HEAD").stdout.strip()
        self.change("docs/n.md")
        self.assertEqual(self.posts.missed_guards(self.d, "python3 -m unittest tests.test_x", base), "")


class RedTracedToItsLand(unittest.TestCase):
    """I14 (orch15, the owner 2026-12-12: "it isn't normal that main is red at every single land"): a red is said to be
    on main only when main's own runner fails it in main's checkout (a failure only on the merged tree is the branch's),
    and a red on main is bisected to the trunk commit that brought it."""

    def setUp(self):
        self.R = _runner(uuid.uuid4().hex[:6])
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.d = repo(self.t, "r")
        os.makedirs(os.path.join(self.d, "tests"))
        self.work = os.path.join(self.t, "work")
        os.makedirs(self.work)
        self.cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_b.py"]

    def commit(self, rel, text, msg):
        os.makedirs(os.path.dirname(os.path.join(self.d, rel)), exist_ok=True)
        Path(self.d, rel).write_text(text)
        git(self.d, "add", rel)
        git(self.d, "commit", "-qm", msg)
        return git(self.d, "rev-parse", "HEAD").stdout.strip()

    def suite(self, ok):
        return "import unittest\nclass B(unittest.TestCase):\n    def test_b(self):\n        self.assertTrue(%s)\n" % ok

    def check(self, sha):
        return self.R.MainCheck(sha, dict(ENV), self.work, root=self.d, times=1)

    def test_I14_main_s_own_runner_decides_a_branch_only_failure_is_not_red_on_main(self):
        self.commit("tests/test_b.py", self.suite(False), "b fails when run directly")
        sha = self.commit("scripts/run_all_tests.py", "import sys\nsys.exit(0)\n", "main's runner says it passes")
        mc = self.check(sha)
        try:
            self.assertIs(mc.red("tests/test_b.py", self.cmd), False)      # main's runner, not this run's command
        finally:
            mc.close()

    def test_I14_a_red_on_main_is_traced_to_the_commit_that_brought_it(self):
        self.commit("tests/test_b.py", self.suite(True), "b added, green")
        self.commit("docs/a.md", "a\n", "land one: docs")
        bad = self.commit("tests/test_b.py", self.suite(False), "land two: breaks b")
        sha = self.commit("docs/c.md", "c\n", "land three: docs")
        mc = self.check(sha)
        try:
            self.assertIs(mc.red("tests/test_b.py", self.cmd), True)
            c, subj = mc.culprit("tests/test_b.py", self.cmd)
        finally:
            mc.close()
        self.assertEqual((c, subj), (bad, "land two: breaks b"))

    def test_stress_I14_a_green_note_bounds_the_search(self):
        first = self.commit("tests/test_b.py", self.suite(False), "b added, red from the start")
        sha = self.commit("docs/c.md", "c\n", "a later land")
        mc = self.check(sha)
        try:
            c, _ = mc.culprit("tests/test_b.py", self.cmd)
        finally:
            mc.close()
        self.assertEqual(c, first)                         # the commit that added it, never one before it


class KitRefsAreBranchesOnTheRemote(unittest.TestCase):
    """I15 (orch15, 2026-12-12: HTTP 403): the web's git proxy takes pushes to refs/heads/ only. Every kit ref (a land or
    fix claim, a flaky mark, the green notes) lives on the remote as a branch, so a claim works through such a proxy;
    and no push or fetch of a kit ref bypasses common.remote_ref."""

    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.d = repo(self.t, "r")
        hook = os.path.join(self.t, "r.git", "hooks", "pre-receive")
        Path(hook).write_text("#!/bin/sh\nwhile read o n r; do case $r in refs/heads/*) ;; *) echo 403 >&2; exit 1;; "
                              "esac; done\n")                       # what the web's proxy does
        os.chmod(hook, 0o755)

    def test_I15_a_claim_goes_through_a_proxy_that_takes_branches_only(self):
        from kitcore import land_claims, common
        sha = git(self.d, "rev-parse", "HEAD").stdout.strip()
        self.assertNotEqual(git(self.d, "push", "-q", "origin", "%s:refs/kit/land/x" % sha).returncode, 0)
        self.assertTrue(land_claims._create(self.d, "refs/kit/land/x", sha))
        self.assertEqual([r[1] for r in land_claims._refs(self.d, land_claims.LAND, "x")], ["refs/kit/land/x"])
        self.assertIn(common.remote_ref("refs/kit/land/x"), git(self.d, "ls-remote", "origin").stdout)

    def test_stress_I15_no_push_or_fetch_of_a_kit_ref_bypasses_remote_ref(self):
        from kitcore import common
        self.assertEqual(common.remote_ref("refs/notes/kit-tests"), "refs/heads/kit-refs/notes/kit-tests")
        self.assertEqual(common.remote_ref("refs/heads/main"), "refs/heads/main")
        bad = []
        for f in ["scripts/run_all_tests.py"] + sorted(str(p.relative_to(ROOT)) for p in (ROOT / "kit").rglob("*.py")):
            for i, ln in enumerate(open(ROOT / f, encoding="utf-8").read().splitlines(), 1):
                if re.search(r"""["'](?:push|fetch|ls-remote)["']""", ln) and re.search(r"refs/(?:kit|notes)/|FLAKY|NOTES", ln) \
                        and "remote_ref" not in ln:
                    bad.append("%s:%d" % (f, i))
        self.assertEqual(bad, [])


class NoWorkerOutlivesATempCheckout(unittest.TestCase):
    """I16 (CL52's class, 2026-12-12: lq1 and gc1 each left a detached mirror-sync worker behind): a checkout under the
    temp folder never gets a background mirror worker, unless asked for by name."""

    def test_I16_a_temp_checkout_gets_no_worker_and_one_asked_for_does(self):
        from kitcore import board_git
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        clean = {k: v for k, v in os.environ.items() if k not in ("KIT_TEST", "KIT_MIRROR_SYNC")}
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(board_git, "K", lambda k: t):
            self.assertEqual(board_git._ms_enabled(), "")
            with mock.patch.dict(os.environ, {"KIT_MIRROR_SYNC": "bg"}):
                self.assertEqual(board_git._ms_enabled(), "bg")

    def test_stress_I16_a_project_outside_the_temp_folder_keeps_its_worker(self):
        from kitcore import board_git
        clean = {k: v for k, v in os.environ.items() if k not in ("KIT_TEST", "KIT_MIRROR_SYNC")}
        outside = "/srv/a-project-outside-the-temp-folder"         # never this repo: done's copy of it is under /tmp
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(board_git, "K", lambda k: outside), \
                mock.patch.object(board_git._posts, "_kit_config", return_value={}):
            self.assertEqual(board_git._ms_enabled(), "bg")


class RedsBySuite(unittest.TestCase):
    """I17 (the owner, 2026-12-12: "do we have a test failure counter? ... then it's a test failure"): each suite's reds
    are counted with their cause from the run logs and the red-on-main posts; three not for the change name a test to
    fix."""

    LOG = ("[PASS] tests/test_a.py (1 tests, 0.1 s)\n[FAIL] tests/test_b.py (2 tests, 0.2 s)\n"
           "[RED ON MAIN] tests/test_c.py (3 tests, 1 s)\n  FLAKY tests/test_d.py: refs/kit/flaky/tests/test_d.py\n")

    def test_I17_a_run_s_reds_are_read_with_their_cause(self):
        from kitcore import reds
        self.assertEqual(reds.from_log("r1", self.LOG), [("tests/test_b.py", "change", "r1"),
                                                         ("tests/test_c.py", "main", "r1"),
                                                         ("tests/test_d.py", "test", "r1")])

    def test_I17_three_reds_not_for_the_change_name_a_test_to_fix(self):
        from kitcore import reds
        rows = reds.from_log("r1", self.LOG) + reds.from_log("r2", self.LOG) + reds.from_posts(
            {"red-c": {"title": "Red on main: tests/test_c.py"}, "x": {"title": "something else"}})
        t = {r["suite"]: r for r in reds.tally(rows)}
        self.assertEqual((t["tests/test_c.py"]["reds"], t["tests/test_c.py"]["test_fault"]), (3, True))
        self.assertIn("Tests to fix", reds.text(reds.tally(rows)))
        self.assertIn("tests/test_c.py (3)", reds.text(reds.tally(rows)))

    def test_stress_I17_reds_the_change_caused_are_no_test_fault(self):
        from kitcore import reds
        rows = [("tests/test_b.py", "change", "r%d" % i) for i in range(5)] + [("tests/test_d.py", "test", "r1")] * 2
        t = {r["suite"]: r for r in reds.tally(rows)}
        self.assertFalse(t["tests/test_b.py"]["test_fault"])          # the change's faults, five times
        self.assertFalse(t["tests/test_d.py"]["test_fault"])          # two is not yet three
        self.assertNotIn("Tests to fix", reds.text(reds.tally(rows)))


class RunLogKeepsTheCheck(unittest.TestCase):
    """I18 (RL1's gap, found 2026-12-12: done's log said only 'FAILED (failures=1)'): a run's log keeps the check's whole
    output, which the terminal shows only as the refusal's tail."""

    def test_I18_kept_text_is_in_the_log_and_not_on_the_terminal(self):
        from kitcore import runlog
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        seen = io.StringIO()
        with mock.patch.dict(os.environ, {"KIT_TEST": "1"}), contextlib.redirect_stdout(seen), \
                mock.patch.object(runlog, "store", return_value=""):
            rc, rec = runlog.capture(t, "done", lambda: (print("NOT READY: x"),
                                                         runlog.keep("the check", "FAIL: test_I1_x\nwhy it failed\n"))[0] or 1)
        text = open(runlog.log_path(t, rec["id"])).read()
        self.assertIn("FAIL: test_I1_x", text)
        self.assertNotIn("test_I1_x", seen.getvalue())
        self.assertIn("NOT READY: x", text)

    def test_stress_I18_keep_outside_a_run_writes_nothing(self):
        from kitcore import runlog
        self.assertFalse(runlog.keep("the check", "text"))


class SelectionGapIsKept(unittest.TestCase):
    """I19 (orch15 (a)): a land whose selection missed a suite it turned red leaves a gap record; from then on a change
    to that land's files selects the suite, here and, through kit-traces, in a fresh clone."""

    def setUp(self):
        from kitcore import suite_store
        self.st = suite_store
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.R = _runner(uuid.uuid4().hex[:6])
        self.p = os.path.join(self.t, "store.sqlite")
        e = mock.patch.dict(os.environ, {"KIT_TRACES": "off"})
        e.start()
        self.addCleanup(e.stop)
        m = mock.patch.object(self.R, "register_path", lambda root=None: self.p)
        m.start()
        self.addCleanup(m.stop)
        deps = {"files": ["tests/test_a.py"], "fns": {"kit/x.py": ["", "f"]}, "lists": []}
        self.memo = {"tests/test_a.py": {"deps": deps}}

    def test_I19_a_recorded_gap_selects_the_suite_for_that_file(self):
        self.assertEqual(self.R.why_since(self.memo, "tests/test_a.py", ["kit/data.json"]), "")   # its trace: never read
        self.assertEqual(self.st.add_gaps(self.p, [("kit/data.json", "tests/test_a.py", "c" * 40)]), "")
        self.R._REG.clear()
        why = self.R.why_since(self.memo, "tests/test_a.py", ["kit/data.json"])
        self.assertIn("missed it once", why)
        self.assertIn("kit/data.json", why)

    def test_stress_I19_the_gap_travels_and_selects_nothing_else(self):
        self.st.add_gaps(self.p, [("kit/data.json", "tests/test_a.py", "c" * 40)])
        other = os.path.join(self.t, "other.sqlite")
        self.assertGreaterEqual(self.st.unpack(other, self.st.pack(self.p)), 0)
        self.assertEqual(self.st.gaps(other), {"kit/data.json": {"tests/test_a.py": "c" * 40}})
        self.R._REG.clear()
        self.assertEqual(self.R.why_since(self.memo, "tests/test_a.py", ["kit/other.py"]), "")
        self.assertEqual(self.R.why_since({"tests/test_b.py": self.memo["tests/test_a.py"]}, "tests/test_b.py",
                                          ["kit/data.json"]), "")


class CheckThatDependsOnWhereItRuns(unittest.TestCase):
    """I20 (D27, class: a check that passes in the session's checkout and fails in done's copy under the temp folder,
    three refusals of this step): done's refusal says so, with what to change."""

    def setUp(self):
        # done's own copy sets KIT_BREAKS_COPY so a check never proves itself again: these tests prove a check of their own
        env = {k: v for k, v in os.environ.items() if k != "KIT_BREAKS_COPY"}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_I20_a_check_failing_only_in_the_copy_is_named(self):
        from kitcore import posts
        t = tempfile.mkdtemp()                                   # the test guard keeps every repo under the temp folder
        self.addCleanup(shutil.rmtree, t, True)
        d = repo(t, "r")
        here = os.path.realpath(d)                               # passes only in the checkout, fails in done's copy
        check = 'python3 -c "import os,sys; sys.exit(os.path.realpath(os.getcwd()) != %r)"' % here
        p = {"check": check, "breaks": "revert"}
        err, notes = posts.prove_check(p, root=d, timeout=60)
        self.assertTrue(any("fails before breaks" in e and "depends on where it runs" in e for e in err), err)

    def test_stress_I20_a_check_failing_everywhere_says_nothing_of_where(self):
        from kitcore import posts
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        d = repo(t, "r")
        err, _ = posts.prove_check({"check": "false", "breaks": "revert"}, root=d, timeout=60)
        self.assertTrue(any("fails before breaks" in e for e in err), err)
        self.assertFalse(any("depends on where it runs" in e for e in err), err)


class InstallRefreshesTheKitsOwnCopy(unittest.TestCase):
    """I21 (D27, class: install kept a .kit/ copy installed mid-edit, three times on 2026-12-12): in the kit's own repo
    the installed copy is generated from kit/ and always refreshed; another project's own change is still kept."""

    def put(self, kit_is_target):
        import importlib.util
        spec = importlib.util.spec_from_file_location("inst_ld_%s" % uuid.uuid4().hex[:6], str(ROOT / "install.py"))
        inst = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inst)
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        os.makedirs(os.path.join(t, ".kit"))
        Path(t, ".kit", "a.py").write_text("x = 'mid-edit'\n")
        with mock.patch.object(inst, "KIT", t if kit_is_target else str(ROOT)):
            i = inst.Installer(t, dry=False)
            i.put(".kit/a.py", "x = 'kit'\n")
        return Path(t, ".kit", "a.py").read_text(), i.kept

    def test_I21_the_kits_own_repo_refreshes_a_copy_installed_mid_edit(self):
        text, kept = self.put(kit_is_target=True)
        self.assertEqual((text, kept), ("x = 'kit'\n", []))

    def test_stress_I21_another_projects_own_change_is_still_kept(self):
        text, kept = self.put(kit_is_target=False)
        self.assertEqual(text, "x = 'mid-edit'\n")
        self.assertTrue(any("KEPT" in k for k in kept), kept)


if __name__ == "__main__":
    unittest.main()
