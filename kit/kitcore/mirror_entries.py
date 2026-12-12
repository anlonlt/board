"""kitcore.mirror_entries: one file per entry on the board's git branch (board-mirror), first writer wins, every platform.

The owner, 2026-12-12: "Can we import a git ref functionality into board so that computers and web session use the
same thing? Would it work like the file per entry we are already working on, on board mirror". A web session's git
proxy refuses a push of any ref but a branch (refs/kit/* answered 403, measured on this repo), and board-mirror is the
branch every session already pushes (the save, `web_takeover.py save`, `end_session.py`). So an entry (a claim, a run
log, a trace, a ledger row) is a file on that branch, written as one commit on top of origin's tip that changes only
that file, pushed without force: a remote that moved refuses it, and the write is tried again on the new tip. With
`create`, an entry that exists already is not written (the first writer wins). The tree is read from git's objects
(`git show`, `ls-tree`), never from the mirror's worktree, so no merge of posts is ever made here (CL82's lesson).
With no origin (a test, a repository on its own) the same writes go to the local branch.
"""
import json
import os
import re
import tempfile
import time

from kitcore import common

# signal: git's own exit decides; the number only stops a git hung on the network
GIT_S = 60
# signal: a write meets a remote that moved when another session saved at the same moment; three retries cover the
# saves of a busy evening (the leader lease's CL82 loop uses three as well)
RETRIES = 3
FETCHED = {}                                         # root -> time of the last fetch (fetch_every)
ERR = [""]                                           # what git said when the last write failed (R8: said, not hidden)



def push_why(p):
    """Why a push failed: the server's own lines (`remote: ...`, what its hook said) first, then git's; a long one says
    its cause and the log holding it whole (R8). RED-SCOPE (2026-12-12): the last 300 characters kept git's `To <path>` and `error:` lines and cut the
    server's reason whenever the path was long (a temp folder's depth decided whether test_land_takeover passed)."""
    if p is None:
        return "git did not run"
    lines = [ln.strip() for ln in ((p.stderr or p.stdout) or "").splitlines() if ln.strip()]
    remote = [ln for ln in lines if ln.startswith("remote:")]
    rest = [ln for ln in lines if not ln.startswith("remote:")]
    from kitcore import common
    return common.said("\n".join(remote + rest))

def _git(root, *a, timeout=GIT_S, env=None, input=None):
    try:
        return common.git(*a, cwd=root, timeout=timeout, env=env, input=input)
    except Exception:  # noqa: BLE001 - a git that cannot run is an entry not read or not written, said by the caller
        return None


def _ok(r):
    return r is not None and r.returncode == 0


def branch(root):
    """The board's git branch: KIT_MIRROR_BRANCH, else .kit/config.json's mirror.branch, else board-mirror."""
    if os.environ.get("KIT_MIRROR_BRANCH"):
        return os.environ["KIT_MIRROR_BRANCH"]
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            b = ((json.load(fh) or {}).get("mirror") or {}).get("branch")
        if b:
            return str(b)
    except (OSError, ValueError, AttributeError):
        pass
    return "board-mirror"


def _origin(root):
    return _ok(_git(root, "remote", "get-url", "origin"))


def _tip_ref(root):
    b = branch(root)
    return ("refs/remotes/origin/" + b) if _origin(root) else ("refs/heads/" + b)


def fetch(root, every=0):
    """Origin's branch into refs/remotes/origin/<branch>, at most once in `every` seconds in this process (0: now;
    None: never, the copy fetched last). The ref read next."""
    ref = _tip_ref(root)
    if not ref.startswith("refs/remotes/") or every is None:
        return ref
    if every and time.time() - FETCHED.get(root, 0) < every:
        return ref
    # signal: git's own exit decides; the timeout only stops a call that hangs
    _git(root, "fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (branch(root), ref), timeout=30)
    FETCHED[root] = time.time()
    return ref


def _tip(root, every=0):
    ref = fetch(root, every)
    r = _git(root, "rev-parse", "-q", "--verify", ref + "^{commit}")
    return r.stdout.strip() if _ok(r) else ""


def names(root, prefix, every=0):
    """The entries' paths that start with `prefix` (a folder, `claims/land/`, or a name's start), sorted."""
    tip = _tip(root, every)
    if not tip:
        return []
    folder = prefix.rsplit("/", 1)[0] if "/" in prefix else ""     # a file-name prefix (`claims/land/fl1`) lists its folder
    r = _git(root, "ls-tree", "-r", "--name-only", tip, *(("--", folder) if folder else ()))
    return sorted(x for x in (r.stdout.splitlines() if _ok(r) else []) if x.startswith(prefix))


def read(root, path, every=0, tip=None):
    """The entry's text, or None when there is none."""
    tip = tip or _tip(root, every)
    if not tip:
        return None
    r = _git(root, "show", "%s:%s" % (tip, path))
    return r.stdout if _ok(r) else None


def read_json(root, path, every=0, tip=None):
    t = read(root, path, every, tip)
    try:
        d = json.loads(t) if t else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def tip(root, every=0):
    """The commit the entries are read from now ("" when the branch does not exist yet)."""
    return _tip(root, every)


def write(root, path, text, create=False, message=""):
    """(written, why): `path` set to `text` in one commit on top of the branch's tip, pushed without force (retried on
    a tip that moved). `create`: refused ("exists") when the entry is there already: the first writer wins."""
    if not re.fullmatch(r"[A-Za-z0-9_.:@+~/-]{1,400}", path or "") or ".." in path or path.startswith("/"):
        return False, "not an entry path: %r" % path
    ERR[0] = ""
    b, why = branch(root), ""
    for _ in range(RETRIES + 1):
        tip_ = _tip(root)
        if create and tip_ and read(root, path, tip=tip_) is not None:
            return False, "exists"
        blob = _git(root, "hash-object", "-w", "--stdin", input=text)
        if not _ok(blob):
            ERR[0] = "hash-object: " + ((blob.stderr if blob else "") or "").strip()
            return False, ERR[0]
        fd, idx = tempfile.mkstemp(prefix="kit-entry-idx-")
        os.close(fd)
        os.unlink(idx)
        env = dict(os.environ, GIT_INDEX_FILE=idx, GIT_AUTHOR_NAME="board kit", GIT_AUTHOR_EMAIL="kit@localhost",
                   GIT_COMMITTER_NAME="board kit", GIT_COMMITTER_EMAIL="kit@localhost")
        try:
            if tip_ and not _ok(_git(root, "read-tree", tip_, env=env)):
                return False, "read-tree failed"
            if not _ok(_git(root, "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob.stdout.strip(), path), env=env)):
                return False, "update-index failed"
            tree = _git(root, "write-tree", env=env)
            if not _ok(tree):
                return False, "write-tree failed"
            c = _git(root, "commit-tree", tree.stdout.strip(), *(("-p", tip_) if tip_ else ()), "-m",
                     message or "kit entry: %s" % path, env=env)
            if not _ok(c):
                return False, "commit-tree failed"
            sha = c.stdout.strip()
        finally:
            if os.path.exists(idx):
                os.unlink(idx)
        if _origin(root):
            p = _git(root, "push", "-q", "origin", "%s:refs/heads/%s" % (sha, b))
            if _ok(p):
                _git(root, "update-ref", "refs/remotes/origin/" + b, sha)
                return True, ""
            why = push_why(p)
        else:
            u = _git(root, "update-ref", "refs/heads/" + b, sha, tip_ or "0" * 40)
            if _ok(u):
                return True, ""
            why = "the local branch moved"
    ERR[0] = why or "the push was refused"
    return False, ERR[0]
