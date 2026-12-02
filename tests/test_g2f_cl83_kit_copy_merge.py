#!/usr/bin/env python3
"""G2F-CL83: a merge that conflicts in the kit's own files (.kit/kit.py) no longer crashes the save.

The goal (CL83): during a stopped merge nothing is committed and each conflicted file is named, so the owner sees
which file blocks. Before: a conflict in .kit/kit.py left markers in the very file `kit.py checkpoint` runs from, and
Python stopped on a SyntaxError before naming anything (3 of 11 real merges: cl79, cl80, wip/cl80).

Each case builds a scratch repository holding this checkout's kit (.kit/ as git tracks it, with the working tree's
edits), makes a step branch and a trunk that both change a kit file, merges the trunk into the step as a part does,
and runs the real `kit.py checkpoint` there.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = dict(os.environ, KIT_NO_LEDGER="1", KIT_NO_REDO="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
ENV.pop("KIT_MIRROR", None)


def _am():
    spec = importlib.util.spec_from_file_location("append_merge_t", os.path.join(ROOT, "kit", "append_merge.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def git(cwd, *a, check=True):
    r = subprocess.run(["git"] + list(a), cwd=cwd, capture_output=True, text=True, env=ENV, timeout=120)
    if check and r.returncode:
        raise AssertionError("git %s: %s" % (" ".join(a), r.stderr))
    return r


def rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def edit(path, old, new):
    with open(path, encoding="utf-8") as fh:
        s = fh.read()
    assert old in s, (path, old)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(s.replace(old, new, 1))


def far_line(text):
    """A line far from the top that names one place: non-blank and found once (the middle line can be blank, and
    `edit` replacing "" would hit position 0, next to the other side's change: LW1, 2026-12-02)."""
    lines = text.splitlines()
    for ln in lines[len(lines) // 2:]:
        if ln.strip() and text.count(ln) == 1:
            return ln
    raise AssertionError("no unique line in the second half")


class KitRepo(unittest.TestCase):
    """A scratch repository with this checkout's kit, on `main`, and a step branch `step`."""

    attributes = True       # the .gitattributes lines committed on the base (install writes them)
    setup_driver = True     # the session start (landing.py setup): the driver config and the clone's own attributes

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="g2f-cl83-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        for rel in git(ROOT, "ls-files", ".kit").stdout.splitlines():
            src = os.path.join(ROOT, rel)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(self.repo, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        os.makedirs(os.path.join(self.repo, "scripts"), exist_ok=True)
        with open(os.path.join(self.repo, "scripts", "other.py"), "w") as fh:
            fh.write("A = 1\nB = 2\nC = 3\n")
        if self.attributes:
            with open(os.path.join(self.repo, ".gitattributes"), "w") as fh:
                fh.write("\n".join(_am().copy_attr_lines()) + "\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        if self.setup_driver:
            r = subprocess.run([sys.executable, "-I", ".kit/landing.py", "setup"], cwd=self.repo, capture_output=True,
                               text=True, env=ENV, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        git(self.repo, "checkout", "-q", "-b", "step")

    def p(self, rel):
        return os.path.join(self.repo, rel)

    def on(self, branch, msg, *edits):
        git(self.repo, "checkout", "-q", branch)
        for rel, old, new in edits:
            edit(self.p(rel), old, new)
        git(self.repo, "commit", "-q", "-am", msg)

    def merge_trunk(self):
        git(self.repo, "checkout", "-q", "step")
        git(self.repo, "merge", "--no-commit", "--no-ff", "-q", "main", check=False)
        return sorted(git(self.repo, "diff", "--name-only", "--diff-filter=U").stdout.split())

    def checkpoint(self):
        head = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        r = subprocess.run([sys.executable, "-I", ".kit/kit.py", "checkpoint", "--no-push"], cwd=self.repo,
                           capture_output=True, text=True, env=ENV, timeout=300)
        text = r.stdout + r.stderr
        self.assertNotIn("Traceback", text, text)
        self.assertNotIn("SyntaxError", text, text)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout.strip(), head, "the save committed during a merge")
        self.assertTrue(os.path.exists(os.path.join(self.repo, ".git", "MERGE_HEAD")), "the merge is no longer open")
        return text

    def kit_conflict(self):
        """Both sides change the same line of .kit/kit.py (its first docstring line) and of scripts/other.py."""
        line = '"""kit: a git copy of the board'
        self.on("step", "step side", (".kit/kit.py", line, '"""kit (step side): a git copy of the board'),
                ("scripts/other.py", "B = 2", "B = 20"))
        self.on("main", "trunk side", (".kit/kit.py", line, '"""kit (trunk side): a git copy of the board'),
                ("scripts/other.py", "B = 2", "B = 200"))


def middle_line(lines):
    """The unique, non-blank line nearest the middle of a file (a blank or repeated one would be edited elsewhere)."""
    text = "\n".join(lines)
    i = len(lines) // 2
    for k in range(len(lines)):
        for j in (i - k, i + k):
            if 0 <= j < len(lines) and lines[j].strip() and text.count(lines[j]) == 1:
                return lines[j]
    raise AssertionError("no unique line in the file")


class TestKitCopyMerge(KitRepo):

    def test_I1_conflict_in_kit_py_is_named_and_nothing_committed(self):
        self.kit_conflict()
        files = self.merge_trunk()
        self.assertEqual(files, [".kit/kit.py", "scripts/other.py"])
        kit = rd(self.p(".kit/kit.py"))
        self.assertNotIn("<<<<<<<", kit, "markers in the file the save runs from")
        self.assertIn("(trunk side)", kit, "the incoming copy (the trunk's) is the one kept")
        text = self.checkpoint()
        for f in files:
            self.assertIn(f, text)
        self.assertIn("nothing committed", text)
        self.assertIn("incoming copy kept", text)   # the owner is told the kit file holds no markers on purpose

    def test_stress_I1_many_hunks_and_a_plain_file_keeps_its_markers(self):
        # conflicts at the top of the file, in the middle and at the very end; the driver must not touch scripts/
        lines = rd(self.p(".kit/kit.py")).splitlines()
        mid, last = middle_line(lines), lines[-1]
        self.on("step", "step", (".kit/kit.py", "#!/usr/bin/env python3", "#!/usr/bin/env python3\n# step"),
                (".kit/kit.py", mid, mid + "  # step"), (".kit/kit.py", last, last + "  # step"),
                ("scripts/other.py", "A = 1", "A = 10"))
        self.on("main", "main", (".kit/kit.py", "#!/usr/bin/env python3", "#!/usr/bin/env python3\n# main"),
                (".kit/kit.py", mid, mid + "  # main"), (".kit/kit.py", last, last + "  # main"),
                ("scripts/other.py", "A = 1", "A = 100"))
        files = self.merge_trunk()
        self.assertIn(".kit/kit.py", files)
        self.assertIn("scripts/other.py", files)
        self.assertIn("<<<<<<<", rd(self.p("scripts/other.py")), "a file that is not the kit's keeps git's markers")
        compile(rd(self.p(".kit/kit.py")), ".kit/kit.py", "exec")
        text = self.checkpoint()
        self.assertIn(".kit/kit.py", text)
        self.assertIn("scripts/other.py", text)

    def test_I3_both_sides_change_kit_py_apart_merges_clean(self):
        lines = rd(self.p(".kit/kit.py")).splitlines()
        far = middle_line(lines)
        self.on("step", "step", (".kit/kit.py", "#!/usr/bin/env python3", "#!/usr/bin/env python3\n# step note"))
        self.on("main", "main", (".kit/kit.py", far, far + "  # trunk note"))
        files = self.merge_trunk()
        self.assertEqual(files, [])
        s = rd(self.p(".kit/kit.py"))
        self.assertIn("# step note", s)
        self.assertIn("# trunk note", s)

    def test_stress_I3_identical_change_on_both_sides_is_clean(self):
        self.on("step", "step", (".kit/kit.py", "#!/usr/bin/env python3", "#!/usr/bin/env python3\n# same"))
        self.on("main", "main", (".kit/kit.py", "#!/usr/bin/env python3", "#!/usr/bin/env python3\n# same"))
        self.assertEqual(self.merge_trunk(), [])

    def test_I4_conflict_in_landing_and_a_hook_is_named(self):
        hook = next(f for f in sorted(os.listdir(self.p(".kit/hooks"))) if f.endswith(".py"))
        hrel = ".kit/hooks/" + hook
        first = rd(self.p(hrel)).splitlines()[0]
        lfirst = rd(self.p(".kit/landing.py")).splitlines()[0]
        self.on("step", "step", (hrel, first, first + "\n# step"), (".kit/landing.py", lfirst, lfirst + "\n# step"))
        self.on("main", "main", (hrel, first, first + "\n# main"), (".kit/landing.py", lfirst, lfirst + "\n# main"))
        files = self.merge_trunk()
        self.assertEqual(files, sorted([hrel, ".kit/landing.py"]))
        text = self.checkpoint()
        self.assertIn(hrel, text)
        self.assertIn(".kit/landing.py", text)

    def test_stress_I4_stopped_rebase_on_a_kit_conflict_still_names_it(self):
        self.kit_conflict()
        git(self.repo, "checkout", "-q", "step")
        git(self.repo, "rebase", "-q", "main", check=False)        # ours and theirs are swapped in a rebase
        files = sorted(git(self.repo, "diff", "--name-only", "--diff-filter=U").stdout.split())
        self.assertIn(".kit/kit.py", files)
        compile(rd(self.p(".kit/kit.py")), ".kit/kit.py", "exec")
        r = subprocess.run([sys.executable, "-I", ".kit/kit.py", "checkpoint", "--no-push"], cwd=self.repo,
                           capture_output=True, text=True, env=ENV, timeout=300)
        text = r.stdout + r.stderr
        self.assertNotIn("Traceback", text, text)
        self.assertIn(".kit/kit.py", text)
        self.assertIn("rebase", text)


class TestBranchBeforeTheFix(KitRepo):
    """I2: the branch's own .gitattributes has no kit-copy line (made before this fix): the session start's clone
    attributes route the kit's files all the same."""

    attributes = False

    def test_I2_old_branch_conflict_in_kit_py_is_named(self):
        self.assertFalse(os.path.exists(self.p(".gitattributes")))
        self.kit_conflict()
        files = self.merge_trunk()
        self.assertEqual(files, [".kit/kit.py", "scripts/other.py"])
        self.assertNotIn("<<<<<<<", rd(self.p(".kit/kit.py")))
        text = self.checkpoint()
        self.assertIn(".kit/kit.py", text)
        self.assertIn("scripts/other.py", text)

    def test_stress_I2_clone_attributes_keep_the_projects_own_lines_and_stay_one_block(self):
        am = _am()
        info = git(self.repo, "rev-parse", "--absolute-git-dir").stdout.strip() + "/info/attributes"
        with open(info, "w") as fh:     # the project's own line, and an older kit block with a stale pattern
            fh.write("*.bin binary\n%s\nold/*.py merge=kit-copy\n%s\n" % (am.INFO_OPEN, am.INFO_CLOSE))
        am.info_attributes(self.repo)
        am.info_attributes(self.repo)   # twice: still one block
        s = rd(info)
        self.assertIn("*.bin binary", s)
        self.assertNotIn("old/*.py", s)
        self.assertEqual(s.count(am.INFO_OPEN), 1)
        for ln in am.copy_attr_lines():
            self.assertIn(ln, s)


class TestNoDriverConfigured(KitRepo):
    """I5 [outside], kept as a fact: with no driver in the clone's config git falls back to its own text merge."""

    attributes = True
    setup_driver = False

    def test_stress_I1_no_driver_config_falls_back_to_git_markers(self):
        self.kit_conflict()
        files = self.merge_trunk()
        self.assertIn(".kit/kit.py", files)
        self.assertIn("<<<<<<<", rd(self.p(".kit/kit.py")))


class TestIsCopy(unittest.TestCase):

    def test_stress_I4_only_the_kits_own_python_files(self):
        am = _am()
        for p in (".kit/kit.py", ".kit/hooks/kit_guard.py", ".claude/hooks/kit/a.py", ".agents/hooks/kit/b.py",
                  "./.kit/landing.py"):
            self.assertTrue(am.is_copy(p), p)
        for p in ("scripts/kit.py", "kit/landing.py", ".kit/config.json", ".kit/board.html", ".claude/hooks/kit/sub/x.py",
                  ".claude/hooks/mine.py", "x/.kit/kit.py.bak"):
            self.assertFalse(am.is_copy(p), p)


if __name__ == "__main__":
    unittest.main()
