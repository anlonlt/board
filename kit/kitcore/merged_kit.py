#!/usr/bin/env python3
"""kitcore.merged_kit (D34): `done` and `land` run the merged tree's own kit, never the checkout's.

The owner, 2026-12-12: "Fix the flaw now while you wait for the background. Done and land both run kit from merged
tree". A land started from main crashed importing kitcore.loop_guard (main's .kit lacked it, the branch had it) and
still printed ok:true. Here: the step's branch is merged with the trunk as it is now (`git merge-tree`, no worktree),
that tree's kit (`.kit/`, with the kit repo's own `kit/kitcore` source over it) is written to a temporary folder, and
the same command runs again with it, on this repository (KIT_REPO_ROOT). Nothing is re-run when the merged kit is the
one running already, when the merge conflicts (land says so itself), or when the merged tree holds no kit.
A run whose code crashes is NOT LANDED / NOT READY with the error, never a success.
"""
import io
import os

from kitcore import common as _common
import subprocess
import sys
import tarfile
import tempfile
import shutil

from kitcore import common

ENV = "KIT_MERGED_KIT"           # set in the re-run: the merged tree it runs from (never re-run twice)
ROOT_ENV = "KIT_REPO_ROOT"       # the repository the re-run works on (its kit is elsewhere)
KIT_PATHS = (".kit", "kit/kitcore", "scripts/kit.py")
CRASH = 70                       # signal: an exit code, not a limit: the exit of a run whose kit code raised (said, never a success)


MERGED = "the merged tree's kit"   # how its lines name it (a test compares it, D21)

def merged_tree(root, trunk_ref, tip):
    """The tree of `tip` merged on `trunk_ref` (a git tree id), or '' on a conflict or when git cannot say."""
    r = common.git("merge-tree", "--write-tree", trunk_ref, tip, cwd=root)
    if r.returncode != 0:
        return ""
    return (r.stdout.splitlines() or [""])[0].strip()


def _sub(root, rev, path):
    r = common.git("rev-parse", "-q", "--verify", "%s:%s" % (rev, path), cwd=root)
    return r.stdout.strip() if r.returncode == 0 else ""


def same_kit(root, tree, here_rev="HEAD"):
    """True when the merged tree's kit is the checkout's, committed and unchanged on disk."""
    if any(_sub(root, tree, p) != _sub(root, here_rev, p) for p in KIT_PATHS):
        return False
    return common.git("diff", "--quiet", here_rev, "--", *KIT_PATHS, cwd=root).returncode == 0


def write_kit(root, tree, dest):
    """The merged tree's kit into `dest` (`dest/.kit/kit.py` runs it); False when the tree holds no `.kit/kit.py`."""
    if not _sub(root, tree, ".kit/kit.py"):
        return False
    paths = [p for p in KIT_PATHS if _sub(root, tree, p)]
    # signal: git's own exit decides; the timeout only stops a call that hangs
    r = common.git("archive", "--format=tar", tree, *paths, cwd=root, text=False, timeout=120)
    if r.returncode != 0:
        return False
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(dest, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(dest)
    src = os.path.join(dest, "kit", "kitcore")         # the kit's own repo: its source is what install copies
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(dest, ".kit", "kitcore"), dirs_exist_ok=True)
        if os.path.isfile(os.path.join(dest, "scripts", "kit.py")):
            shutil.copyfile(os.path.join(dest, "scripts", "kit.py"), os.path.join(dest, ".kit", "kit.py"))
    return os.path.isfile(os.path.join(dest, ".kit", "kit.py"))


def crashed(rc, err):
    """True when a run of the kit ended in its own code's exception, not in its answer."""
    return rc not in (0, 1, 2) or "Traceback (most recent call last)" in (err or "")


def run(argv, root, trunk_ref, tip, word="NOT LANDED", say=print):
    """D34: `argv` (`land <post>`, `done <post>`) again with the merged tree's kit. (exit code, how it ran) or None when
    this process should go on itself (already the merged kit, a conflict, no kit in the tree, the same kit)."""
    if os.environ.get(ENV) or not tip or not trunk_ref:
        return None
    tree = merged_tree(root, trunk_ref, tip)
    if not tree or same_kit(root, tree):
        return None
    tmp = tempfile.mkdtemp(prefix="kit-merged-")
    try:
        if not write_kit(root, tree, tmp):
            return None
        say(("kit: running " + MERGED + " (%s on %s, tree %s) (D34)") % (tip[:9], trunk_ref, tree[:9]))
        env = dict(os.environ, **{ENV: tree, ROOT_ENV: root, "KIT_LANDING_ROOT": root})
        p = subprocess.run([sys.executable, "-I", os.path.join(tmp, ".kit", "kit.py")] + list(argv), cwd=root, env=env,
                           stdout=None, stderr=subprocess.PIPE, text=True)
        if p.stderr:
            sys.stderr.write(p.stderr)
        if crashed(p.returncode, p.stderr):
            tail = _common.said(p.stderr)
            say(("%s: %s: " + MERGED + " crashed (exit %d): %s") % (argv[0], word, p.returncode, tail or "no output"))
            return 1, "crashed"
        return p.returncode, "merged"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
