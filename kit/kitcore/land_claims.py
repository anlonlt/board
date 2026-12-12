"""kitcore.land_claims: claims as git refs on origin, the first push wins: a land's and a bug fix's.

A claim is a commit with no parent and an empty tree, its message one JSON object (who, when, what), pushed to
`refs/kit/land/<branch>` (a land, GC1) or `refs/kit/fix/<key>` (a bug fix, GC1 widening F1's `refs/kit/flaky/`).
A second push of another commit to the same ref is not a fast-forward: git refuses it, so the first push wins on every
runtime with no model and no board. A refused claim reads the holder and says it; the caller goes on with its own work.
A land's claim says when it should end (`ends`, from the suites' measured times): past that, and an hour more, it is
taken over (its land died), or at once on the owner's order (`said`, D17); a fix claim is never taken over, only released.
A takeover, and a release origin will not delete, push a new ref `<key>@<n>`: the newest ref of a key is its claim. Only
plain pushes of new refs, so it works behind a web session's git proxy, which refuses forced updates and deletes.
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
# O5g: where origin refuses refs/kit/* (a web session's git proxy), the same claim is a branch: refs/heads/kit-claims/
# <land|fix|flaky>/<key>[@n]. Every reader reads both; a key's newest ref wins whichever namespace holds it.
ALT_BASE = "refs/heads/kit-claims/"


def alt(ns):
    """The branch namespace a claim namespace falls back to: refs/kit/fix/ -> refs/heads/kit-claims/fix/."""
    return ALT_BASE + ns[len("refs/kit/"):] if ns.startswith("refs/kit/") else ns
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


def _refs(root, ns, key):
    """Every ref of this key's claims, oldest first: [(n, ref, sha)]; `<key>` is 0, `<key>@<n>` is n (a takeover or a
    release where origin refuses a forced update or a delete: a web session's git proxy)."""
    bases = (ns + safe_key(key), alt(ns) + safe_key(key))
    if _has_origin(root):
        # signal: git's own exit decides; the number only stops a git hung on the network
        # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
        r = _git(root, "ls-remote", "origin", *[x for b in bases for x in (b, b + "@*")], timeout=30)
        if r is None or r.returncode:
            return []
        rows = [ln.split("\t", 1)[::-1] for ln in r.stdout.splitlines() if "\t" in ln]
    else:
        r = _git(root, "for-each-ref", "--format=%(refname)\t%(objectname)", ns, alt(ns))
        rows = [ln.split("\t", 1) for ln in (r.stdout.splitlines() if r is not None and r.returncode == 0 else [])]
    out = []
    for ref, sha in rows:
        for base in bases:
            n = 0 if ref == base else (int(ref[len(base) + 1:]) if re.fullmatch(re.escape(base) + r"@\d+", ref) else None)
            if n is not None:
                out.append((n, ref, sha))
    return sorted(out)


def _top(root, ns, key):
    """(n, ref, claim or None) of the newest ref of the key; the claim is None when it says released. (-1, "", None):
    no ref at all."""
    rows = _refs(root, ns, key)
    if not rows:
        return -1, "", None
    n, ref, sha = rows[-1]
    if _has_origin(root):
        # signal: git's own exit decides; the number only stops a git hung on the network
        # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
        _git(root, "fetch", "-q", "--no-tags", "origin", "+%s:%s" % (ref, ref), timeout=30)
    d = _read(root, sha)
    d["ref"] = ref
    return n, ref, (None if d.get("released") else d)


def holder(root, ns, key):
    """The claim on `ns`+`key` now ({who, at, ...}): the newest of its refs, or None (none, or it says released)."""
    return _top(root, ns, key)[2]


def stale(c, now=None):
    """A land claim whose projected end passed an hour ago: its land is taken as dead."""
    e = _epoch((c or {}).get("ends"))
    return e is not None and (now or time.time()) > e + STALE_GRACE_S


def _commit(root, body):
    r = _git(root, "-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", EMPTY_TREE,
             "-m", json.dumps(body, sort_keys=True))
    return r.stdout.strip() if r is not None and r.returncode == 0 else ""


def _create(root, ref, sha):
    """Creates `ref` only when it is absent: the first push wins (no force, so a web session's proxy lets it through)."""
    if not _has_origin(root):
        u = _git(root, "update-ref", ref, sha, "")
        return u is not None and u.returncode == 0
    # signal: git's own exit decides; the number only stops a git hung on the network
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    p = _git(root, "push", "-q", "origin", "%s:%s" % (sha, ref), timeout=60)
    if p is not None and p.returncode == 0:
        _git(root, "update-ref", ref, sha)
        return True
    if not ref.startswith("refs/kit/") or _taken(root, ref):
        return False                                  # lost the race: the first push won
    other = ALT_BASE + ref[len("refs/kit/"):]         # O5g: origin refuses refs/kit/* here; the branch form of it
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    p = _git(root, "push", "-q", "origin", "%s:%s" % (sha, other), timeout=60)
    if p is not None and p.returncode == 0:
        _git(root, "update-ref", other, sha)
        return True
    return False


def _taken(root, ref):
    """True when origin already holds this claim's ref, in either namespace (the push failed because it exists)."""
    other = ALT_BASE + ref[len("refs/kit/"):]
    # signal: git's own exit decides; the number only stops a git hung on the network
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    r = _git(root, "ls-remote", "origin", ref, other, timeout=30)
    return bool(r is not None and r.returncode == 0 and r.stdout.strip())


def claim(root, ns, key, said="", **what):
    """(taken, holder): pushes the claim; `taken` False when someone else holds it (holder says who). A land claim
    past its end (stale), or any land claim when `said` holds the owner's order to take it over (D17), is taken over:
    a new ref `<key>@<n+1>` (the newest ref wins), never a forced push. No origin: the claim is a local ref."""
    body = dict(what, who=what.get("who") or me(), at=_now(), key=str(key))
    if said:
        body["said"] = said
    sha = _commit(root, body)
    if not sha:
        return False, {"who": "?", "error": "git could not write the claim"}
    base = ns + safe_key(key)
    for _ in range(2):                                   # one more read when the ref moved between the two: never a loop
        n, ref, h = _top(root, ns, key)
        took = h if h is not None and ns == LAND and (stale(h) or said) else None
        if h is not None and took is None:
            return False, h
        new = base if n < 0 else "%s@%d" % (base, n + 1)
        if _create(root, new, sha):
            return True, dict(body, sha=sha, ref=new, **({"took_over": took} if took else {}))
        if took is not None and said and _top(root, ns, key)[0] == n:
            # the owner's order and origin refuses every claim ref (a web session's proxy): the land goes on unclaimed
            return False, {"who": "?", "error": "the takeover's claim push was refused (%s); the owner said: %s" % (new, said)}
    n, ref, h = _top(root, ns, key)
    return False, h or {"who": "?", "error": "the claim push was refused (%s)" % base}


def release(root, ns, key, sha=None):
    """Ends the claim (only this one when `sha` is given, so a newer holder's stays): its ref and the older ones are
    deleted; where origin refuses a delete, a newer ref that says released ends it. True when ended."""
    rows = _refs(root, ns, key)
    if not rows:
        return True
    if sha and rows[-1][2] != sha:                       # a newer claim holds it (or this one is gone): left as it is
        return False
    ok = True
    for n, ref, s in rows:
        if _has_origin(root):
            # signal: git's own exit decides; the number only stops a git hung on the network
            # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
            p = _git(root, "push", "-q", "--force-with-lease=%s:%s" % (ref, s), "origin", ":" + ref, timeout=60)
            ok = ok and p is not None and p.returncode == 0
        _git(root, "update-ref", "-d", ref, s)
    if ok:
        return True
    end = _commit(root, {"released": True, "who": me(), "at": _now(), "key": str(key)})
    return bool(end) and _create(root, "%s%s@%d" % (ns, safe_key(key), rows[-1][0] + 1), end)


def claims(root, ns):
    """Every claim held under `ns` now, one per key (its newest ref): [{key, who, at, ref, ...}], read from origin when
    there is one."""
    if _has_origin(root):
        # signal: git's own exit decides; the number only stops a git hung on the network
        _git(root, "fetch", "-q", "--no-tags", "--prune", "origin", "+%s*:%s*" % (ns, ns),
             "+%s*:%s*" % (alt(ns), alt(ns)), timeout=30)   # signal: git's own exit decides; 30 s only stops a hung fetch
    r = _git(root, "for-each-ref", "--format=%(objectname) %(refname)", ns, alt(ns))
    top = {}
    for ln in (r.stdout.splitlines() if r is not None and r.returncode == 0 else []):
        sha, _, ref = ln.partition(" ")
        m = re.fullmatch(r"(.*?)(?:@(\d+))?", ref[len(ns if ref.startswith(ns) else alt(ns)):])
        k, n = m.group(1), int(m.group(2) or 0)
        if k not in top or n > top[k][0]:
            top[k] = (n, ref, sha)
    out = []
    for k, (n, ref, sha) in sorted(top.items()):
        d = _read(root, sha)
        if d.get("released"):
            continue
        d.setdefault("key", k)
        d["ref"] = ref
        out.append(d)
    return out


def edit_key(root, path, old=""):
    """O5g: the fix claim's key for an edit: `<file>:<function>` (the def or class holding `old` in the file now), or
    the file alone (a new file, text outside any def, a file that is not Python)."""
    rel = os.path.relpath(os.path.abspath(os.path.join(root, path)), os.path.abspath(root)).replace(os.sep, "/")
    if not old or not rel.endswith(".py"):
        return rel
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return rel
    at = text.find(old)
    if at < 0:
        return rel
    from kitcore.library import _enclosing
    lines = text.splitlines()
    span = _enclosing(lines, text.count("\n", 0, at) + 1)
    if not span:
        return rel
    m = re.match(r"\s*(?:async\s+def|def|class)\s+(\w+)", lines[span[0] - 1])
    return "%s:%s" % (rel, m.group(1)) if m else rel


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
