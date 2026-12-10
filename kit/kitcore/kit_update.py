"""kitcore.kit_update: `board` (kit/up) updates the kit before it starts anything (the owner, 2026-12-10: "shouldn't
the board command run board updates automatically?").

In the kit source (kit.source, which install.py records; else this project when it is the kit's own repo), on its
trunk with no tracked change: `git fetch origin <trunk>`, `git merge --ff-only origin/<trunk>`; if HEAD moved,
`<source>/install.py <project> --update`. One line says what it did or why not. It never blocks the launch, never
forces, never stashes, never touches another branch. Exit 10: the kit was installed (kit/up opens its fresh copy).
"""
import json
import os
import subprocess
import sys
import tempfile

from kitcore import common as _common

INSTALLED = 10


def _git(src, *args, timeout=60):
    try:
        r = _common.git(*args, cwd=src, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 1, "", "git %s: no answer in %ds" % (args[0], timeout)
    return r.returncode, r.stdout.strip("\n"), r.stderr.strip()


def _last_line(text):
    """git's own error line: its `fatal:` / `error:` line, else its last line."""
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    said = [x for x in lines if x.startswith(("fatal:", "error:"))]
    return (said or lines or ["no message"])[0 if said else -1]


def _cfg(path):
    try:
        return json.load(open(os.path.join(path, ".kit", "config.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _under_temp(path):
    p = os.path.realpath(path) + os.sep
    return any(p.startswith(os.path.realpath(t) + os.sep) for t in {tempfile.gettempdir(), "/tmp"})


def source(project):
    """The kit checkout this project's kit came from, or None."""
    src = ((_cfg(project).get("kit") or {}).get("source") or "").strip()
    if src:
        return src
    if os.path.isfile(os.path.join(project, "install.py")) and os.path.isdir(os.path.join(project, "kit", "kitcore")):
        return project
    return None


def run(project, out=print):
    project = os.path.abspath(project)
    # A test run or a project under the temp folder never moves a kit checkout (KIT_SELF_UPDATE=1 asks anyway).
    if _under_temp(project) and not os.environ.get("KIT_SELF_UPDATE"):
        return 0
    src = source(project)
    if not src:
        out("kit: not updated (no kit source recorded; run the kit's install.py %s --update once)" % project)
        return 0
    if not os.path.isfile(os.path.join(src, "install.py")):
        out("kit: not updated (the kit source %s has no install.py)" % src)
        return 0
    trunk = _common.trunk(_cfg(src))
    rc, branch, err = _git(src, "rev-parse", "--abbrev-ref", "HEAD")
    if rc:
        out("kit: not updated (%s: %s)" % (src, _last_line(err)))
        return 0
    if branch != trunk:
        out("kit: not updated (%s is on %s, not on %s)" % (src, branch, trunk))
        return 0
    _, dirty, _ = _git(src, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        files = [ln[3:] for ln in dirty.splitlines()]
        out("kit: not updated (uncommitted changes in %s: %s)" % (src, ", ".join(files[:8]) + (" ..." if len(files) > 8 else "")))
        return 0
    _, before, _ = _git(src, "rev-parse", "HEAD")
    rc, _, err = _git(src, "fetch", "origin", trunk, timeout=45)
    if rc:
        out("kit: not updated (fetch failed: %s)" % _last_line(err))
        return 0
    rc, _, err = _git(src, "merge", "--ff-only", "origin/" + trunk)
    if rc:
        out("kit: not updated (%s)" % _last_line(err))
        return 0
    _, after, _ = _git(src, "rev-parse", "HEAD")
    if after == before:
        out("kit: up to date (%s)" % before[:7])
        return 0
    moved = "kit: updated %s -> %s" % (before[:7], after[:7])
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(src, "install.py"), project, "--update"],
                           capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
        rc, text = r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        rc, text = 1, str(e)
    if rc:
        out("\n".join(text.splitlines()[-40:]))
        out("%s, install FAILED (exit %s); launching with what is installed" % (moved, rc))
        return 0
    out(moved + ", installed")
    return INSTALLED
