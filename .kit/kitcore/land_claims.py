"""kitcore.land_claims: claims as one file per entry on the board's git branch, the first writer wins: a land's, a
bug fix's, a flaky suite's, a step's file lease.

A claim is a JSON file (who, when, what) on board-mirror (kitcore.mirror_entries): `claims/land/<branch>.json` (a land,
GC1), `claims/fix/<key>.json` (a bug fix), `claims/flaky/<suite>.json` (F1), `claims/lease/<post>.json` (FL1). A write
creates the file only when it is absent, in one commit on origin's tip pushed without force, so the first writer wins
on every platform: computers and web sessions alike push that branch (the owner, 2026-12-12: "so that computers and
web session use the same thing"; refs/kit/* got 403 from the web proxy). A refused claim reads the holder and says it;
the caller goes on with its own work. A land's claim says when it should end (`ends`, from the suites' measured
times): past that, and an hour more, it is taken over (its land died), or at once on the owner's order (`said`, D17);
a fix claim is never taken over, only released. A takeover, a renewal and a release write a new file `<key>@<n>`: the
newest file of a key is its claim (one that says released ends it). Nothing is deleted or rewritten.
"""
import calendar
import json
import os
import re
import time

from kitcore import common
from kitcore import mirror_entries as _me

LAND = "claims/land/"
FIX = "claims/fix/"
FLAKY = "claims/flaky/"                   # F1's claims, made by scripts/run_all_tests.py: fix claims of a flaky suite
PUSH_ERR = [""]                           # what git said when the last claim write was refused (R8: said, never hidden)
# signal: a land past its projected end by this much is taken as dead (its process ended without releasing); measured
# lands on 2026-12-10 ran 2 to 45 minutes, and a projection under-reads a busy computer, so the grace is an hour
STALE_GRACE_S = 3600


def safe_key(key):
    """A path-safe key: the suite, the file and function, the branch (`tests/test_x.py`, `kitcore/landing.py:_land`)."""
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


def _path(ns, key, n=0):
    return "%s%s%s.json" % (ns, safe_key(key), "@%d" % n if n else "")


def _split(ns, path):
    """(key, n) of an entry's path under `ns`, or None for a file that is not a claim."""
    if not (path.startswith(ns) and path.endswith(".json")):
        return None
    m = re.fullmatch(r"(.+?)(?:@(\d+))?", path[len(ns):-5])
    return (m.group(1), int(m.group(2) or 0)) if m else None


def _read(root, path, tip=None):
    d = _me.read_json(root, path, every=None, tip=tip) or {}
    d["sha"] = path                       # a claim's id: its file (`release(..., sha)` ends only that one)
    return d


def _refs(root, ns, key, tip=None):
    """Every file of this key's claims, oldest first: [(n, path, path)]; `<key>` is 0, `<key>@<n>` is n."""
    base = ns + safe_key(key)
    out = []
    for p in _me.names(root, base) if tip is None else _names_at(root, base, tip):
        s = _split(ns, p)
        if s and s[0] == safe_key(key):
            out.append((s[1], p, p))
    return sorted(out)


def _names_at(root, prefix, tip):
    # signal: git's own exit decides; the timeout only stops a call that hangs
    r = common.git("ls-tree", "-r", "--name-only", tip, "--", prefix.rsplit("/", 1)[0] or ".", cwd=root, timeout=60)
    return sorted(x for x in (r.stdout.splitlines() if r.returncode == 0 else []) if x.startswith(prefix))


def _top(root, ns, key):
    """(n, path, claim or None) of the newest file of the key; the claim is None when it says released. (-1, "",
    None): no file at all."""
    rows = _refs(root, ns, key)
    if not rows:
        return -1, "", None
    n, ref, sha = rows[-1]
    d = _read(root, sha)
    d["ref"] = ref
    return n, ref, (None if d.get("released") else d)


def mirror_names(root, ns):
    """Every claim file under `ns` on origin's board-mirror (fetched now), sorted: what a test or a look reads."""
    return _me.names(root, ns)


def holder(root, ns, key):
    """The claim on `ns`+`key` now ({who, at, ...}): the newest of its files, or None (none, or it says released)."""
    return _top(root, ns, key)[2]


def stale(c, now=None):
    """A land claim whose projected end passed an hour ago: its land is taken as dead."""
    e = _epoch((c or {}).get("ends"))
    return e is not None and (now or time.time()) > e + STALE_GRACE_S


def _create(root, path, body):
    """Writes the claim's file only when it is absent: the first writer wins (kitcore.mirror_entries)."""
    PUSH_ERR[0] = ""
    ok, why = _me.write(root, path, json.dumps(body, sort_keys=True, indent=1) + "\n", create=True,
                        message="kit claim: %s" % path)
    if not ok:
        PUSH_ERR[0] = why
    return ok


def _taken(root, ref):
    """True when origin already holds this claim's ref, in either namespace (the push failed because it exists)."""
    other = ALT_BASE + ref[len("refs/kit/"):]
    # signal: git's own exit decides; the number only stops a git hung on the network
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    # signal: git's own exit decides; the timeout only stops a call that hangs
    r = _git(root, "ls-remote", "origin", ref, other, timeout=30)
    return bool(r is not None and r.returncode == 0 and r.stdout.strip())


def claim(root, ns, key, said="", **what):
    """(taken, holder): writes the claim; `taken` False when someone else holds it (holder says who). A land claim
    past its end (stale), or any land claim when `said` holds the owner's order to take it over (D17), is taken over:
    a new file `<key>@<n+1>` (the newest wins), never a rewrite."""
    body = dict(what, who=what.get("who") or me(), at=_now(), key=str(key))
    if said:
        body["said"] = said
    for _ in range(2):                                   # one more read when a file came between the two: never a loop
        n, ref, h = _top(root, ns, key)
        took = h if h is not None and ns == LAND and (stale(h) or said) else None
        if h is not None and took is None:
            return False, h
        new = _path(ns, key, n + 1 if n >= 0 else 0)
        if _create(root, new, body):
            return True, dict(body, sha=new, ref=new, **({"took_over": took} if took else {}))
        if PUSH_ERR[0] != "exists":
            return False, {"who": "?", "error": "the claim was not written (%s): %s%s" % (
                new, PUSH_ERR[0], "; the owner said: %s" % said if said else "")}
    n, ref, h = _top(root, ns, key)
    return False, h or {"who": "?", "error": "the claim was not written (%s)" % _path(ns, key)}


def release(root, ns, key, sha=None):
    """Ends the claim (only this one when `sha` is given, so a newer holder's stays): a newer file that says released.
    True when ended."""
    rows = _refs(root, ns, key)
    if not rows:
        return True
    if sha and rows[-1][2] != sha:                       # a newer claim holds it (or this one is gone): left as it is
        return False
    if _read(root, rows[-1][2]).get("released"):
        return True
    return _create(root, _path(ns, key, rows[-1][0] + 1), {"released": True, "who": me(), "at": _now(), "key": str(key)})


def _newest(root, ns, every=0):
    """{key: (n, path, path)}: the newest file of each key under `ns`."""
    top = {}
    for p in _me.names(root, ns, every):
        s = _split(ns, p)
        if s and (s[0] not in top or s[1] > top[s[0]][0]):
            top[s[0]] = (s[1], p, p)
    return top


def claims(root, ns, every=0):
    """Every claim held under `ns` now, one per key (its newest file): [{key, who, at, ref, ...}], read from origin's
    branch fetched at most `every` seconds ago (0: now)."""
    tip = _me.tip(root, every)
    out = []
    for k, (n, ref, sha) in sorted(_newest(root, ns, every=3600).items()):
        d = _read(root, sha, tip=tip)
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
    """The orchestrator's view: every open fix claim (claims/fix/ and F1's claims/flaky/ on board-mirror), one line each."""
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
            (1, "fix-claim %s: NOT released: %s" % (key, PUSH_ERR[0] or "the write was refused"))
    taken, h = claim(root, FIX, key, why=why)
    if taken:
        return 0, "fix-claim %s: yours (%s%s): fix it, then `kit.py fix-claim %s --release`" % (key, FIX, safe_key(key), key)
    if h.get("error") and h.get("who") == "?":
        return 1, "fix-claim %s: NOT claimed: %s" % (key, h["error"])
    return 0, "fix-claim %s: taken by %s at %s%s: leave it to them and go on with your own work" % (
        key, h.get("who") or "?", h.get("at") or "?", (" (%s)" % h["why"]) if h.get("why") else "")


# ---------------------------------------------------------------- FL1: file leases (R26 rewritten)
# The owner, 2026-12-12: "Rewrite or retire r26. Implement the file lease". A step claims the paths it changes (globs),
# exclusive or shared, owned by its post and ending at `expires`, renewed by the part's heartbeat (`kit.py sub`,
# `checkpoint`). One file a step, `claims/lease/<post>.json` on board-mirror; a renewal or a release is a newer
# `<post>@<n>` (the newest wins, as above). A second exclusive lease that overlaps a live one is refused, naming the holder;
# stage_gate.py refuses another step's write to a held path. Expired, released or done steps' leases are dropped.
LEASE = "claims/lease/"
# signal: not measured here: agent-hub's claimTarget default (30 minutes) plus a margin, since a part renews only at its
# pieces and checkpoints (`kit.py sub`, `checkpoint`); a dead part's lease then frees within the hour. To measure: the
# gaps between a part's heartbeats on the board
LEASE_TTL_S = 45 * 60
# signal: the hook reads the leases from board-mirror as last fetched and fetches origin's at most this often (a fetch
# costs about a second; a tool call every few seconds would otherwise pay it each time)
LEASE_FETCH_S = 60
DONE_WORDS = ("done", "landed", "complete", "closed", "merged")


def _segs(p):
    return [s for s in str(p or "").strip().strip("/").replace("\\", "/").split("/") if s not in ("", ".")]


def _seg_overlap(a, b):
    """Can one path segment match both patterns? Exact when either is literal; two wildcards overlap unless their
    literal heads or tails differ (`*.py` and `*.md` never meet; `a*` and `*b` may)."""
    import fnmatch
    wild = lambda s: any(c in s for c in "*?[")  # noqa: E731
    if not wild(a):
        return fnmatch.fnmatchcase(a, b) if wild(b) else a == b
    if not wild(b):
        return fnmatch.fnmatchcase(b, a)
    ha, hb = re.split(r"[*?\[]", a, maxsplit=1)[0], re.split(r"[*?\[]", b, maxsplit=1)[0]
    ta, tb = re.split(r".*[*?\]]", a)[-1], re.split(r".*[*?\]]", b)[-1]
    return (ha.startswith(hb) or hb.startswith(ha)) and (ta.endswith(tb) or tb.endswith(ta))


def overlap(a, b):
    """True when some path matches both globs (`**` any depth, `*` one segment); a plain path is a glob with no
    wildcard, so overlap(path, glob) is glob_match."""
    x, y = _segs(a), _segs(b)
    seen = {}

    def go(i, j):
        k = (i, j)
        if k in seen:
            return seen[k]
        seen[k] = False
        if i == len(x) and j == len(y):
            r = True
        elif i < len(x) and x[i] == "**":
            r = go(i + 1, j) or (j < len(y) and (go(i, j + 1) or go(i + 1, j + 1)))
        elif j < len(y) and y[j] == "**":
            r = go(i, j + 1) or (i < len(x) and (go(i + 1, j) or go(i + 1, j + 1)))
        elif i == len(x) or j == len(y):
            r = False
        else:
            r = _seg_overlap(x[i], y[j]) and go(i + 1, j + 1)
        seen[k] = r
        return r
    return go(0, 0)


def _clash(a, b):
    """The (glob of a, glob of b) pairs that overlap, between two leases where one is exclusive."""
    if a.get("mode") == "shared" and b.get("mode") == "shared":
        return []
    return [(g, h) for g in a.get("paths") or [] for h in b.get("paths") or [] if overlap(g, h)]


def live(c, now=None, done=None):
    """A lease that still holds: not released, before its expiry, and its step not done (`done(post)` True)."""
    if not isinstance(c, dict) or c.get("released"):
        return False
    e = _epoch(c.get("expires"))
    if e is None or (now or time.time()) >= e:
        return False
    return not (done and done(c.get("post") or c.get("key")))


def _fetch_leases(root, every=LEASE_FETCH_S):
    """Origin's board branch fetched at most once in `every` seconds (0: now), across processes: the hook is a new
    process at each tool call, so the stamp is a file under .kit/run."""
    stamp = os.path.join(root, ".kit", "run", "lease_fetch")
    try:
        if every and time.time() - os.path.getmtime(stamp) < every:
            return
    except OSError:
        pass
    _me.fetch(root, 0)
    try:
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write(_now())
    except OSError:
        pass


def leases(root, now=None, done=None, fetch=LEASE_FETCH_S):
    """Every live lease: [{post, paths, mode, expires, who, at, ref, sha}], read from board-mirror as last fetched,
    after a fetch at most `fetch` seconds old (None: no fetch)."""
    if fetch is not None:
        _fetch_leases(root, fetch)
    out = []
    for k, (n, ref, sha) in sorted(_newest(root, LEASE, every=None).items()):
        d = _read(root, sha)
        d.setdefault("post", k)
        d["ref"], d["n"] = ref, n
        if live(d, now, done):
            out.append(d)
    return out


def _push_lease(root, post, body):
    """(taken, path): writes the post's next lease file (`<post>` or `<post>@<n+1>`)."""
    for _ in range(2):                                   # one more read when a file came between the two
        n = max([x[0] for x in _refs(root, LEASE, post)], default=-1)
        new = _path(LEASE, post, n + 1 if n >= 0 else 0)
        if _create(root, new, body):
            return True, new
        if PUSH_ERR[0] != "exists":
            break
    return False, ""


def lease(root, post, paths, mode="exclusive", ttl=LEASE_TTL_S, done=None, now=None):
    """(taken, text): claims `paths` (globs) for `post`. Refused when a live lease of another step overlaps and either
    is exclusive: the text names the holder, its paths and when it ends. After the push the leases are read again: of two overlapping leases pushed at once, the later
    (by `since`, when it was first taken, then by post) withdraws, so one holder remains. The post's paths are added to
    the ones it holds already (released: none)."""
    paths = sorted({str(p).strip().strip("`") for p in paths or [] if str(p).strip()})
    if not paths:
        return False, "lease %s: no paths given" % post
    mode = "shared" if mode == "shared" else "exclusive"
    t = now or time.time()
    now_all = leases(root, t, done, fetch=0)
    old = next((c for c in now_all if c.get("post") == post), {})
    paths = sorted(set(paths) | set(old.get("paths") or []))       # a step's lease grows piece by piece
    mine = {"post": post, "paths": paths, "mode": mode}
    for c in now_all:
        if c.get("post") != post and _clash(mine, c):
            return False, refused_text(post, c, _clash(mine, c))
    body = dict(mine, who=me(), at=_now(), since=old.get("since") or _now(),
                expires=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t + ttl)), key=post)
    ok, ref = _push_lease(root, post, body)
    if not ok:
        return False, "lease %s: NOT taken: %s was not written: %s" % (
            post, _path(LEASE, post), PUSH_ERR[0] or "git gave no reason")
    for c in leases(root, t, done, fetch=0):
        if c.get("post") != post and _clash(mine, c) and (str(c.get("since") or c.get("at")), str(c.get("post"))) < (
                body["since"], post):
            if old:                                       # back to what it held before: only the new paths withdraw
                back = {k: old[k] for k in ("post", "paths", "mode", "since", "expires") if k in old}
                _push_lease(root, post, dict(back, who=me(), at=_now(), key=post))
            else:
                release_lease(root, post)
            return False, refused_text(post, c, _clash(mine, c))
    return True, "lease %s: yours until %s (%s): %s" % (post, body["expires"], mode, ", ".join(paths))


def refused_text(post, c, pairs):
    return ("lease %s: REFUSED: %s holds %s (%s, until %s, by %s); wait for it to finish or work on other files" % (
        post, c.get("post"), ", ".join(sorted({h for _, h in pairs})), c.get("mode") or "exclusive", c.get("expires"),
        c.get("who") or "?"))


def renew(root, post, ttl=LEASE_TTL_S, now=None):
    """The part's heartbeat: the post's live lease gets a new expiry (same paths). False when it holds none."""
    t = now or time.time()
    c = next((x for x in leases(root, t, fetch=None) if x.get("post") == post), None)
    if c is None:
        return False
    body = {k: c[k] for k in ("post", "paths", "mode", "since") if k in c}
    body.update(who=me(), at=_now(), expires=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t + ttl)), key=post)
    return _push_lease(root, post, body)[0]


def release_lease(root, post):
    """Ends the post's lease: a newer ref that says released (the old refs stay, read as ended). True when ended."""
    body = {"released": True, "post": post, "who": me(), "at": _now(), "key": post}
    return _push_lease(root, post, body)[0]


def holder_of(root, path, post="", now=None, done=None, fetch=LEASE_FETCH_S):
    """The live exclusive lease of another step than `post` whose paths match `path` (relative to the root), or None."""
    for c in leases(root, now, None, fetch):
        if c.get("post") != post and c.get("mode") != "shared" and any(overlap(path, g) for g in c.get("paths") or []):
            if not (done and done(c.get("post"))):          # the board read only for a lease that would refuse
                return c
    return None


def lease_text(root, post, paths=None, mode="exclusive", release_it=False, show=False, done=None):
    """(exit code, text) of `kit.py lease`: 0 taken, renewed, released or listed; 1 refused or not written."""
    kw = {}
    if show:
        rows = leases(root, done=done, fetch=0)
        return 0, "\n".join(["leases: %d live" % len(rows)] + ["- %s %s until %s: %s" % (
            c.get("post"), c.get("mode"), c.get("expires"), ", ".join(c.get("paths") or [])) for c in rows])
    if release_it:
        return (0, "lease %s: released" % post) if release_lease(root, post, **kw) else (
            1, "lease %s: NOT released: %s" % (post, PUSH_ERR[0] or "the write was refused"))
    if not paths:
        return (0, "lease %s: renewed" % post) if renew(root, post, **kw) else (
            1, "lease %s: holds no live lease to renew; give --paths" % post)
    ok, txt = lease(root, post, paths, mode, done=done, **kw)
    return (0 if ok else 1), txt


def lease_files(root, now=None):
    """{post: [globs]} of every live lease, from board-mirror as last fetched (the hook and `kit.py lease` fetch)."""
    return {c["post"]: list(c.get("paths") or []) for c in leases(root, now, fetch=None)}


def names_overlap(name, globs):
    """A file as a step names it (`kitcore/landing.py`, `hook.py`) against lease globs: at any depth."""
    n = str(name or "").strip().strip("`").lstrip("./")
    return bool(n) and any(overlap(n, g) or overlap("**/" + n, g) for g in globs or [])
