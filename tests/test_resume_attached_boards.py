"""CL20: `kit.py resume` reads the attached boards too (kit_repos/_index, repos/<id>/posts|comments).

The failing case (11-23 01:50, Harmonize): the host board had no open step, the attached kit board had parts in
progress with dead sessions and an unanswered comment of the owner; resume said "No train has an open step"."""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "327aee3"   # scripts/kit.py before CL20 (main it was merged with): the control compares against it byte for byte


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_I5_agy_line_on_this_very_host": ("board_copy",),
}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_db(path, colls):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL"
                 " DEFAULT 1, data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
    now = datetime.now(timezone.utc).isoformat()
    for coll, docs in colls.items():
        for did, d in docs.items():
            conn.execute("INSERT OR REPLACE INTO docs VALUES (?, ?, 1, ?, ?)", (coll, did, json.dumps(d), now))
    conn.commit()
    conn.close()


def dump(d, coll, did, data):
    os.makedirs(os.path.join(d, coll), exist_ok=True)
    with open(os.path.join(d, coll, did + ".json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh)


# the host: one train, all done (no open step)
HOST = {"posts": {"H1-a": {"title": "host step", "part": "H1", "train": "app", "column": "done", "created_at": "2026-11-01T00:00:00Z"}},
        "comments": {}}
# the attached board: one step in progress, its session dead; one comment of the owner, unanswered
ATT_POSTS = {"CL9-checks": {"title": "checks that must be able to fail", "part": "CL9", "train": "cli", "column": "info",
                            "status": "in progress", "session_id": "dead-cl9", "created_at": "2026-11-22T20:00:00Z",
                            "updated_at": "2026-11-22T21:00:00Z"}}
ATT_COMMENTS = {"4hrxp33h6wg7sng04f5k": {"post_id": "CL9-checks", "from": "owner", "text": "where is CL9?",
                                         "created_at": "2026-11-23T01:40:00Z"}}


# Every variable _runtime_label / _probe_host reads ahead of KIT_CLI (mirrors tests/test_platform_matrix.py).
RUNTIME_MARKERS = (
    "KIT_PLATFORM", "KIT_EMBED_PREVIEW", "LMARENA", "ARENA_SANDBOX",
    "CLAUDE_CODE_REMOTE", "CLAUDE_CODE_REMOTE_SESSION_ID",
    "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_PROJECT_DIR",
    "AGY_PID", "ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID",
    "KIT_HOST", "AGY_WEB", "AGY_REMOTE", "KIT_REMOTE", "JULES_SESSION_ID", "CODEX_CLOUD_TASK_ID",
)


class ResumeReadsAttachedBoards(unittest.TestCase):
    def setUp(self):
        self.kit = load("kit_cl20", os.path.join(ROOT, "scripts", "kit.py"))
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "host.db")
        make_db(self.db, HOST)
        self.art = os.path.join(self.tmp, "artifact")
        os.makedirs(os.path.join(self.art, "in"))
        self.env = mock.patch.dict(os.environ, {"KIT_ARTIFACT_DIR": self.art, "KIT_CLI": "claude"})
        self.env.start()
        self.addCleanup(self.env.stop)
        # hermetic platform: the runtime's own fingerprint (a Claude Code web or CLI session running these tests, an agy
        # parent) outranks KIT_CLI in _runtime_label, so the host's markers are removed and the ancestor probe is off;
        # KIT_CLI is then what says where each test runs, on any machine.
        for k in RUNTIME_MARKERS:
            os.environ.pop(k, None)
        anc = mock.patch.object(self.kit._board_git, "_ancestor", return_value=False)
        anc.start()
        self.addCleanup(anc.stop)
        # hermetic: attached clones are looked for next to ROOT; a real `board` clone beside the checkout must not count
        self.host_root = os.path.join(self.tmp, "host")
        os.makedirs(self.host_root)
        self.root = mock.patch.object(self.kit, "ROOT", self.host_root)

    def cfg(self, portfolio=None):
        c = {"project": "Harmonize", "fields": {"owner": "owner", "clerk": "clerk"}}
        if portfolio is not None:
            c["portfolio"] = portfolio
        return mock.patch.object(self.kit._posts, "_kit_config", return_value=c)

    def check(self, out):
        self.assertNotIn("No train has an open step.\n\n## Attached", out)
        self.assertIn("## Attached board board", out)
        self.assertIn("### Train cli (0/1 done)", out)
        self.assertIn("- [~] CL9 `CL9-checks` checks that must be able to fail · in progress · session dead-cl9 (not running)", out)
        self.assertIn("relaunch", out)
        self.assertIn("### The owner's unanswered comments on board (answer in repos/board/comments)", out)
        self.assertIn("[repo board] 4hrxp33h6wg7sng04f5k on CL9-checks", out)
        self.assertIn('"board": "<id>"', out)

    def test_artifact_mode_local_copy(self):
        """kit_repos/_index and repos/board/posts|comments saved in the local copy's in/ folder (ArtifactData list)."""
        ind = os.path.join(self.art, "in")
        dump(ind, "kit_repos", "_index", {"repos": [{"id": "board", "name": "board", "github": "anlonlt/board"}]})
        for did, d in ATT_POSTS.items():
            dump(ind, "repos/board/posts", did, d)
        for did, d in ATT_COMMENTS.items():
            dump(ind, "repos/board/comments", did, d)
        with self.cfg(), self.root:
            out = self.kit._index.resume(self.tmp, db_path=self.db, alive={"someone-else"})
        print("\n--- resume, Artifact mode ---\n" + out)
        self.check(out)

    def test_git_mode_clone(self):
        """A portfolio entry whose clone holds the board (its local board database)."""
        clone = os.path.join(self.tmp, "board")
        subprocess.run(["git", "init", "-q", clone], check=True)
        make_db(os.path.join(clone, ".kit", "board_data", "board.db"), {"posts": ATT_POSTS, "comments": ATT_COMMENTS})
        with self.cfg([{"name": "board", "github": "anlonlt/board", "path": clone}]), self.root:
            out = self.kit._index.resume(self.tmp, db_path=self.db, alive=set())
        print("\n--- resume, git mode ---\n" + out)
        self.check(out)
        self.assertIn("Read from its clone %s." % clone, out)

    def test_stale_portfolio_entry_is_named_not_listed(self):
        """A portfolio board with no clone and nothing in the local copy: one line, no empty heading."""
        with self.cfg([{"name": "Board Demo", "path": "/nowhere/board-demo"}]), self.root:
            out = self.kit._index.resume(self.tmp, db_path=self.db, alive=set())
        self.assertNotIn("## Attached board board-demo", out)
        self.assertIn("(Not read: board-demo:", out)

    def test_agy_keeps_its_line_and_names_the_board(self):
        ind = os.path.join(self.art, "in")
        for did, d in ATT_POSTS.items():
            dump(ind, "repos/board/posts", did, d)
        with self.cfg(), self.root, mock.patch.dict(os.environ, {"KIT_CLI": "agy"}):
            out = self.kit._index.resume(self.tmp, db_path=self.db)
        self.assertIn("Resume in agy:", out)
        self.assertIn("session dead-cl9 (%s)" % self.kit._board_facts.WEB_CHECK, out)
        self.assertIn("relaunch", out)
        self.assertIn('Each step belongs to a board: this one ("harmonize")', out)
        self.assertNotIn("TaskCreate", out)

    def test_control_no_attached_board_byte_for_byte(self):
        """No attached board: the output is the one the kit printed before CL20, byte for byte."""
        self._control()

    def test_I1_full_history_control_passes_on_main(self):
        """RED-RESUME-ATTACHED-BOAR-2 I1/I5: with 327aee3 in the clone, the control passes on main (it skips on every
        shallow web clone, which hid RED-LR1's trains note turning it red)."""
        self._control()

    def test_I2_control_still_catches_a_stray_resume_line(self):
        """I2: stripping the intended later lines does not hollow the control: a stray line in resume still fails it."""
        real = self.kit._index.resume
        self.addCleanup(setattr, self.kit._index, "resume", real)
        self.kit._index.resume = lambda *a, **k: real(*a, **k) + "\nstray line nobody asked for"
        with self.assertRaises(AssertionError):
            self._control()

    def test_I3_reworded_trains_note_keeps_the_control_green(self):
        """I3: the note is stripped by its constant, so a later rewording of TRAIN_NOTES does not redden it again."""
        self.addCleanup(setattr, self.kit._board_facts, "TRAIN_NOTES", self.kit._board_facts.TRAIN_NOTES)
        self.kit._board_facts.TRAIN_NOTES = "Trains: one shared note, said once."
        self._control()

    def test_stress_I1_trains_note_with_regex_and_newline_characters(self):
        """stress I1: a note made of regex metacharacters and an inner newline is still stripped exactly, nothing more."""
        self.addCleanup(setattr, self.kit._board_facts, "TRAIN_NOTES", self.kit._board_facts.TRAIN_NOTES)
        self.kit._board_facts.TRAIN_NOTES = "(.*)+ [x]? ^$ \\1\n- [ ] P9 `P9-z` fake step line"
        self._control()

    def test_stress_I2_a_stray_line_glued_to_the_note_is_still_caught(self):
        """stress I2: green as is, and a stray line put right after the note (where the strip works) still fails it."""
        self._control()
        real = self.kit._index.resume
        self.addCleanup(setattr, self.kit._index, "resume", real)
        self.kit._index.resume = lambda *a, **k: real(*a, **k).replace(self.kit._board_facts.TRAIN_NOTES, self.kit._board_facts.TRAIN_NOTES + " stray")
        with self.assertRaises(AssertionError):
            self._control()

    def test_stress_I3_a_one_character_trains_note_is_stripped_alone(self):
        """stress I3: a note of one dot, a string found all over resume, is stripped only as its own paragraph."""
        self.addCleanup(setattr, self.kit._board_facts, "TRAIN_NOTES", self.kit._board_facts.TRAIN_NOTES)
        self.kit._board_facts.TRAIN_NOTES = "."
        self._control()

    def _control(self):
        try:
            src = subprocess.run(["git", "-C", ROOT, "show", "%s:scripts/kit.py" % BASE], capture_output=True,
                                 text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("commit %s not in this clone" % BASE)
        old_p = os.path.join(self.tmp, "kit_old.py")
        with open(old_p, "w", encoding="utf-8") as fh:
            fh.write(src)
        old = load("kit_cl20_old", old_p)
        old.ROOT, old.CONFIG = self.kit.ROOT, self.kit.CONFIG   # loaded from a temp file: same repo as the new one
        # reads paths from its own file; not changed by CL20. Pinned (CL26): it measures free memory live, so two calls
        # differed by 1 MB off the web (on the web it prints nothing, which hid the flake)
        fixed = lambda *a, **k: "Device: fixed for this comparison."  # noqa: E731
        old.device_line = fixed
        self.addCleanup(setattr, self.kit._steps, "device_line", self.kit._steps.device_line)
        self.kit._steps.device_line = fixed
        # CL28 adds sections of its own to resume (open questions, the owner's recent decisions): the control is about
        # the attached boards leaving the host's output alone, so those sections are left out of the comparison
        self.addCleanup(setattr, self.kit._index, "_resume_extras", self.kit._index._resume_extras)
        self.kit._index._resume_extras = lambda *a, **k: []
        # R6 adds the ranked queue the same way
        self.addCleanup(setattr, self.kit._queue_order, "_resume_queue", self.kit._queue_order._resume_queue)
        self.kit._queue_order._resume_queue = lambda *a, **k: []
        posts = {"P1-a": {"title": "one", "part": "P1", "train": "t", "column": "info", "status": "in progress",
                          "session_id": "s1", "created_at": "2099-01-01T00:00:00Z"},
                 "P2-b": {"title": "two", "part": "P2", "train": "t", "column": "info", "status": "planned",
                          "created_at": "2099-01-02T00:00:00Z"}}
        db2 = os.path.join(self.tmp, "host2.db")
        make_db(db2, {"posts": posts})
        for db in (self.db, db2):
            for cli in ("claude", "agy"):
                with self.cfg(), mock.patch.object(old, "_kit_config", return_value={"project": "Harmonize"}):
                    a = old.resume(self.tmp, db_path=db, alive={"s1"}, cli=cli)
                    b = self.kit._index.resume(self.tmp, db_path=db, alive={"s1"}, cli=cli)
                # the import line names the review-due steps since the task list is rebuilt with them too
                b = b.replace(" ([r] too: completing its task lands it, or starts its review on a milestone step)", "")
                # CL17: a crashed step is relaunched with its relaunch line, not asked about
                b = b.replace("relaunch it with its relaunch line (`kit.py launch <post> --continue`), within the device cap, "
                              "without asking; only a step that waits on the owner waits for his answer (CL17).",
                              "relaunch it or ask the owner.")
                # A2: agy continues a step with the one launch command, not a bare invoke_subagent
                b = b.replace("`python3 -I .kit/kit.py launch <post> --continue` (or `--take` from another runner)",
                              "`invoke_subagent(..., Workspace=\"share\")`")
                # RED-LR1: what every train's lines share is said once, under the trains
                b = b.replace("\n\n" + self.kit._board_facts.TRAIN_NOTES, "")
                # CA6 (S1j): with no open step there is no task list to rebuild, so the new resume leaves that paragraph out
                if "TaskCreate" not in b and "TaskCreate" in a:
                    a = a[:a.index("Rebuild your task list:")]
                self.assertEqual(a, b, cli)


class SuiteIsHermeticOnAnyHost(unittest.TestCase):
    """RED-RESUME-ATTACHED-BOAR: the suite gives the same answer inside a Claude Code web or CLI session (the trunk run's
    host) as on a bare machine: each case reruns a suite test under that host's markers."""

    WEB = {"CLAUDE_CODE_REMOTE": "true", "CLAUDE_CODE_REMOTE_SESSION_ID": "cse_trunk_run"}
    CLI = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "cli-sess", "CLAUDE_PID": "99", "CLAUDE_PROJECT_DIR": "/tmp"}

    def rerun(self, name, env):
        with mock.patch.dict(os.environ, env):
            res = unittest.TestResult()
            ResumeReadsAttachedBoards(name).run(res)
        self.assertEqual(res.testsRun, 1)
        self.assertEqual([], [t for _, t in res.failures + res.errors], name)

    def test_I1_agy_line_on_a_claude_web_host(self):
        self.rerun("test_agy_keeps_its_line_and_names_the_board", self.WEB)

    def test_stress_I1_agy_line_with_every_other_runtime_marker_set(self):
        env = dict(self.WEB, **self.CLI)
        env.update({"KIT_PLATFORM": "web", "AGY_PID": "1", "KIT_EMBED_PREVIEW": "1", "AGY_WEB": "1",
                    "JULES_SESSION_ID": "j1", "KIT_HOST": "cloud_vm"})
        self.rerun("test_agy_keeps_its_line_and_names_the_board", env)

    def test_I2_agy_line_on_a_claude_cli_host(self):
        self.rerun("test_agy_keeps_its_line_and_names_the_board", self.CLI)

    def test_stress_I2_cli_host_with_a_leaked_platform_override(self):
        self.rerun("test_agy_keeps_its_line_and_names_the_board", dict(self.CLI, KIT_PLATFORM="generic"))

    def test_I3_claude_mode_keeps_its_task_list_line_on_a_web_host(self):
        self.rerun("test_artifact_mode_local_copy", self.WEB)

    def test_stress_I3_claude_mode_on_an_agy_web_devbox(self):
        self.rerun("test_artifact_mode_local_copy", {"ANTIGRAVITY_AGENT": "1", "AGY_WEB": "1", "KIT_PLATFORM": "cloud"})

    def test_I5_agy_line_on_this_very_host(self):
        """The goal on the real host and the repo's own kit: whatever session runs this suite (the trunk run is a Claude
        Code web one) passes, and every marker scripts/kit.py reads ahead of KIT_CLI is one this suite clears."""
        import re
        src = open(os.path.join(ROOT, "kit", "kitcore", "platform.py"), encoding="utf-8").read()
        body = src[src.index("def runtime_label("):]
        body = body[:body.index('os.environ.get("KIT_CLI")')]
        names = set(re.findall(r'(?:_truthy_env|os\.environ\.get)\("([A-Z_]+)"\)', body))
        for tup in ("_CLOUD_ENV_FLAGS", "_CLOUD_ENV_IDS"):
            m = re.search(r"^%s = \(([^)]*)\)" % tup, src, re.M)
            names |= set(re.findall(r'"([A-Z_]+)"', m.group(1)))
        self.assertGreaterEqual(len(names), 10, names)
        self.assertEqual(set(), names - set(RUNTIME_MARKERS))
        # the board's own record of the red: this step's post in the local board database names the suite
        dbp = os.path.join(ROOT, ".kit", "board_data", "board.db")
        if not os.path.isfile(dbp):
            self.skipTest("no local board here")
        row = None
        # read-only, and when the copy has no writable WAL side files (a clean copy of the branch), as an immutable file
        for mode in ("mode=ro", "mode=ro&immutable=1"):
            try:
                con = sqlite3.connect("file:%s?%s" % (dbp, mode), uri=True)
                try:
                    row = con.execute("SELECT data FROM docs WHERE doc_id = ? AND collection LIKE '%posts'",
                                      ("red-resume-a-red-on-main-tests-test-resume-attached-b",)).fetchone()
                finally:
                    con.close()
                break
            except sqlite3.Error:
                continue
        if not row:
            self.skipTest("this step's post is not on the local board")
        named = re.findall(r"tests/test_[a-z0-9_]+\.py", row[0])
        self.assertIn("tests/test_resume_attached_boards.py", named)
        res = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromTestCase(ResumeReadsAttachedBoards).run(res)
        self.assertGreaterEqual(res.testsRun, 5)
        self.assertEqual([], [t for _, t in res.failures + res.errors])

    def test_stress_I5_whole_suite_on_this_host_plus_every_marker(self):
        """The goal, adversarially: every test of the suite on this host with a Claude web, CLI and agy marker added."""
        env = dict(self.WEB, **self.CLI)
        env.update({"AGY_PID": "1", "ANTIGRAVITY_AGENT": "1"})
        with mock.patch.dict(os.environ, env):
            res = unittest.TestResult()
            unittest.defaultTestLoader.loadTestsFromTestCase(ResumeReadsAttachedBoards).run(res)
        self.assertGreaterEqual(res.testsRun, 5)
        self.assertEqual([], [t for _, t in res.failures + res.errors])


if __name__ == "__main__":
    unittest.main()
