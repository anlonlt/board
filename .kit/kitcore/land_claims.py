"""kitcore.land_claims: claims as git refs on origin, the first push wins: a land's and a bug fix's.

A claim is a commit with no parent and an empty tree, its message one JSON object (who, when, what), pushed to
`refs/kit/land/<branch>` (a land, GC1) or `refs/kit/fix/<key>` (a bug fix, GC1 widening F1's `refs/kit/flaky/`).
A second push of another commit to the same ref is not a fast-forward: git refuses it, so the first push wins on every
runtime with no model and no board. A refused claim reads the holder and says it; the caller goes on with its own work.
A land's claim says when it should end (`ends`, from the suites' measured times): past that, and an hour more, it is
taken over (its land died); a fix claim is never taken over, only released.
"""
import calendar
import json
import os
import re
import time

from kitcore import common

LAND = "refs/kit/land/"
FIX = "refs/kit/fix/"
FLAKY = "refs/kit/flaky/"                 # F1's claims, made by scripts/run_all_tests.py: fix claims of a flaky suite
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# signal: a land past its projected end by this much is taken as dead (its process ended without releasing); measured
# lands on 2026-12-10 ran 2 to 45 minutes, and a projection under-reads a busy computer, so the grace is an hour
STALE_GRACE_S = 3600


# signal: git's own exit decides; the number only stops a git hung on the network (the default of every call below)
def _git(root, *a, timeout=60):
    try:
        return common.git(*a, cwd=root, timeout=timeout)
    except Exception:  # noqa: BLE001 - a git that cannot run is a claim not made, said by the caller
        return None


def safe_key(key):
    """A ref-safe key: the suite, the file and function, the branch (`tests/test_x.py`, `kitcore/landing.py:_land`)."""
    k = re.sub(r"[^A-Za-z0-9._/-]+", "-", str(key or "")).replace("..", ".").strip("/.-")
    return re.sub(r"/+", "/", k) or "unnamed"


def me():
    """This session: KIT_SESSION_ID when set (the kit's own, a test's), else the runtime's."""
    from kitcore import platform
    return os.environ.get("KIT_SESSION_ID") or platform.session_id_from_env() or "unknown"


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _epoch(z):
    try:
        return calendar.timegm(time.strptime(str(z), "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, OverflowError):
        return None


def _has_origin(root):
    r = _git(root, "remote", "get-url", "origin")
    return bool(r is not None and r.returncode == 0)


def _read(root, sha):
    r = _git(root, "log", "-1", "--format=%B", sha)
    try:
        d = json.loads((r.stdout if r is not None else "") or "{}")
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    d["sha"] = sha
    return d


def _remote_sha(root, ref):
    # signal: git's own exit decides; the number only stops a git hung on the network
    r = _git(root, "ls-remote", "origin", ref, timeout=30)
    if r is None or r.returncode:
        return None
    line = next((ln for ln in r.stdout.splitlines() if ln.endswith("\t" + ref)), "")
    return line.split("\t", 1)[0] if line else ""


def holder(root, ns, key):
    """The claim on `ns`+`key` now ({who, at, ...}), or None. Read from origin when there is one."""
    ref = ns + safe_key(key)
    if _has_origin(root):
        sha = _remote_sha(root, ref)
        if not sha:
            return None
        # signal: git's own exit decides; the number only stops a git hung on the network
        _git(root, "fetch", "-q", "--no-tags", "origin", "+%s:%s" % (ref, ref), timeout=30)
    else:
        r = _git(root, "rev-parse", "-q", "--verify", ref)
        sha = r.stdout.strip() if r is not None and r.returncode == 0 else ""
        if not sha:
            return None
    return _read(root, sha)


def stale(c, now=None):
    """A land claim whose projected end passed an hour ago: its land is taken as dead."""
    e = _epoch((c or {}).get("ends"))
    return e is not None and (now or time.time()) > e + STALE_GRACE_S


def claim(root, ns, key, **what):
    """(taken, holder): pushes the claim; `taken` False when someone else holds it (holder says who). A land claim
    past its end (stale) is taken over, with a lease on the old one, never forced blind. No origin: the claim is
    this clone's (a local ref, created only when absent)."""
    ref = ns + safe_key(key)
    body = dict(what, who=what.get("who") or me(), at=_now(), key=str(key))
    r = _git(root, "-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", EMPTY_TREE,
             "-m", json.dumps(body, sort_keys=True))
    sha = r.stdout.strip() if r is not None and r.returncode == 0 else ""
    if not sha:
        return False, {"who": "?", "error": "git could not write the claim"}
    if not _has_origin(root):
        u = _git(root, "update-ref", ref, sha, "")
        if u is not None and u.returncode == 0:
            return True, dict(body, sha=sha)
        h = holder(root, ns, key) or {"who": "?"}
        if ns == LAND and stale(h):
            u = _git(root, "update-ref", ref, sha, h["sha"])
            if u is not None and u.returncode == 0:
                return True, dict(body, sha=sha, took_over=h)
        return False, h
    # signal: git's own exit decides; the number only stops a git hung on the network
    p = _git(root, "push", "-q", "origin", "%s:%s" % (sha, ref), timeout=60)
    if p is not None and p.returncode == 0:
        _git(root, "update-ref", ref, sha)
        return True, dict(body, sha=sha)
    h = holder(root, ns, key)
    if h is None:                                        # gone between the two calls: one more try, never a loop
        # signal: git's own exit decides; the number only stops a git hung on the network
        p = _git(root, "push", "-q", "origin", "%s:%s" % (sha, ref), timeout=60)
        if p is not None and p.returncode == 0:
            return True, dict(body, sha=sha)
        h = holder(root, ns, key) or {"who": "?", "error": (p.stderr if p is not None else "")[-200:]}
    if ns == LAND and h.get("sha") and stale(h):
        # signal: git's own exit decides; the number only stops a git hung on the network
        p = _git(root, "push", "-q", "--force-with-lease=%s:%s" % (ref, h["sha"]), "origin", "%s:%s" % (sha, ref), timeout=60)
        if p is not None and p.returncode == 0:
            return True, dict(body, sha=sha, took_over=h)
    return False, h


def release(root, ns, key, sha=None):
    """Removes the claim (only this one when `sha` is given: a lease, so a newer holder's stays). True when gone."""
    ref = ns + safe_key(key)
    if _has_origin(root):
        lease = ["--force-with-lease=%s:%s" % (ref, sha)] if sha else []
        # signal: git's own exit decides; the number only stops a git hung on the network
        p = _git(root, "push", "-q", *lease, "origin", ":" + ref, timeout=60)
        ok = p is not None and p.returncode == 0
    else:
        ok = True
    d = _git(root, "update-ref", "-d", ref, *([sha] if sha else []))
    return ok and d is not None


def claims(root, ns):
    """Every claim under `ns` now: [{key, who, at, ...}], read from origin when there is one."""
    if _has_origin(root):
        # signal: git's own exit decides; the number only stops a git hung on the network
        _git(root, "fetch", "-q", "--no-tags", "--prune", "origin", "+%s*:%s*" % (ns, ns), timeout=30)
    r = _git(root, "for-each-ref", "--format=%(objectname) %(refname)", ns)
    out = []
    for ln in (r.stdout.splitlines() if r is not None and r.returncode == 0 else []):
        sha, _, ref = ln.partition(" ")
        d = _read(root, sha)
        d.setdefault("key", ref[len(ns):])
        d["ref"] = ref
        out.append(d)
    return out


def fix_lines(root):
    """The orchestrator's view: every open fix claim (refs/kit/fix/ and F1's refs/kit/flaky/), one line each."""
    rows = [("fix", c) for c in claims(root, FIX)] + [("flaky", c) for c in claims(root, FLAKY)]
    return ["- %s %s: taken by %s at %s%s" % (k, c.get("key"), c.get("who") or c.get("session") or "?", c.get("at") or "?",
                                             (": " + str(c.get("why"))[:120]) if c.get("why") else "") for k, c in rows]


def fix_claim_text(root, key, why="", release_it=False):
    """(exit code, text) of `kit.py fix-claim`: exit 0 whether taken or held (the session goes on either way)."""
    if release_it:
        h = holder(root, FIX, key)
        if not h:
            return 0, "fix-claim %s: no claim to release" % key
        if h.get("who") not in (me(), "unknown") and me() != "unknown":
            return 1, "fix-claim %s: held by %s, not by this session: only its holder releases it" % (key, h.get("who"))
        return (0, "fix-claim %s: released" % key) if release(root, FIX, key, h.get("sha")) else \
            (1, "fix-claim %s: NOT released: the push was refused (`git push origin :%s%s`)" % (key, FIX, safe_key(key)))
    taken, h = claim(root, FIX, key, why=why)
    if taken:
        return 0, "fix-claim %s: yours (%s%s): fix it, then `kit.py fix-claim %s --release`" % (key, FIX, safe_key(key), key)
    if h.get("error") and h.get("who") == "?":
        return 1, "fix-claim %s: NOT claimed: %s" % (key, h["error"])
    return 0, "fix-claim %s: taken by %s at %s%s: leave it to them and go on with your own work" % (
        key, h.get("who") or "?", h.get("at") or "?", (" (%s)" % h["why"]) if h.get("why") else "")
