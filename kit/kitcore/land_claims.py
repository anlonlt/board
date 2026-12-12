"""kitcore.land_claims: claims as git refs on origin, the first push wins: a land's, a bug fix's, a step's file lease.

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
PUSH_ERR = [""]                           # what git said when the last claim push was refused (R8: said, never hidden)
# The board's half of every claim (FL1, the orchestrator's class fix, 2026-12-12): a web session's git proxy answers 403
# to a push of any ref but its own branch's (measured on this repo), so a claim git refuses is written on the board's
# `_claims` doc, one field a ref ({ref: the claim's body}); the board travels in git (board-mirror), and every reader
# below reads both. `use_board(read, write)` is set by the kit's CLI and by the hook: read() -> {ref: body},
# write(ref, body) -> bool. Unset (a test, a copy with no board): git alone, as before.
BOARD = {"read": None, "write": None}
BOARD_SHA = "board:"                      # the sha of a claim the board holds: "board:<ref>"


def use_board(read=None, write=None):
    """Sets where a claim goes when git refuses its ref, and where readers find those (None, None: git only)."""
    BOARD["read"], BOARD["write"] = read, write


def _board():
    """{ref: body} of the claims the board holds ({} with no board, or one that cannot be read)."""
    try:
        got = BOARD["read"]() if BOARD["read"] else {}
    except Exception:  # noqa: BLE001 - a board that cannot be read adds no claim; git's still count
        return {}
    return {k: v for k, v in (got or {}).items() if str(k).startswith("refs/kit/") and isinstance(v, dict)}


def _board_rows(prefix):
    """[(ref, "board:<ref>")] of the board's claims under `prefix`."""
    return [(ref, BOARD_SHA + ref) for ref in sorted(_board()) if ref.startswith(prefix)]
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
    if str(sha).startswith(BOARD_SHA):                    # a claim git refused, held by the board
        d = dict(_board().get(sha[len(BOARD_SHA):]) or {})
        d["sha"], d["where"] = sha, "board"
        return d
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
    base = ns + safe_key(key)
    if _has_origin(root):
        # signal: git's own exit decides; the number only stops a git hung on the network
        r = _git(root, "ls-remote", "origin", base, base + "@*", timeout=30)
        if r is None or r.returncode:
            return []
        rows = [ln.split("\t", 1)[::-1] for ln in r.stdout.splitlines() if "\t" in ln]
    else:
        r = _git(root, "for-each-ref", "--format=%(refname)\t%(objectname)", ns)
        rows = [ln.split("\t", 1) for ln in (r.stdout.splitlines() if r is not None and r.returncode == 0 else [])]
    rows += [x for x in _board_rows(base) if x[0] not in {y[0] for y in rows}]
    out = []
    for ref, sha in rows:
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
    if _has_origin(root) and not sha.startswith(BOARD_SHA):
        # signal: git's own exit decides; the number only stops a git hung on the network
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
    PUSH_ERR[0] = ""
    if not _has_origin(root):
        u = _git(root, "update-ref", ref, sha, "")
        return u is not None and u.returncode == 0
    # signal: git's own exit decides; the number only stops a git hung on the network
    p = _git(root, "push", "-q", "origin", "%s:%s" % (sha, ref), timeout=60)
    if p is not None and p.returncode == 0:
        _git(root, "update-ref", ref, sha)
        return True
    PUSH_ERR[0] = " ".join(((p.stderr or p.stdout or "") if p is not None else "git did not run").split())[:300]
    if BOARD["write"] and ref not in _board():          # git refused the ref: the board holds the claim
        body = _read(root, sha)
        body.pop("sha", None)
        try:
            return bool(BOARD["write"](ref, body))
        except Exception as e:  # noqa: BLE001 - said, never silent
            PUSH_ERR[0] += "; the board did not take it either: %s" % e
    return False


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
            held = BOARD_SHA + new if PUSH_ERR[0] and new in _board() else sha      # the board took it: its sha
            return True, dict(body, sha=held, ref=new, **({"took_over": took} if took else {}))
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
            p = _git(root, "push", "-q", "--force-with-lease=%s:%s" % (ref, s), "origin", ":" + ref, timeout=60)
            ok = ok and p is not None and p.returncode == 0
        _git(root, "update-ref", "-d", ref, s)
    if ok:
        return True
    end = _commit(root, {"released": True, "who": me(), "at": _now(), "key": str(key)})
    return bool(end) and _create(root, "%s%s@%d" % (ns, safe_key(key), rows[-1][0] + 1), end)


def _newest(root, ns):
    """{key: (n, ref, sha)}: the newest ref of each key under `ns`, from the local refs and the board."""
    r = _git(root, "for-each-ref", "--format=%(objectname) %(refname)", ns)
    rows = [ln.partition(" ")[::2] for ln in (r.stdout.splitlines() if r is not None and r.returncode == 0 else [])]
    rows = [(ref, sha) for sha, ref in rows] + _board_rows(ns)
    top = {}
    for ref, sha in rows:
        m = re.fullmatch(r"(.*?)(?:@(\d+))?", ref[len(ns):])
        k, n = m.group(1), int(m.group(2) or 0)
        if k not in top or n > top[k][0]:
            top[k] = (n, ref, sha)
    return top


def claims(root, ns):
    """Every claim held under `ns` now, one per key (its newest ref): [{key, who, at, ref, ...}], read from origin when
    there is one."""
    if _has_origin(root):
        # signal: git's own exit decides; the number only stops a git hung on the network
        _git(root, "fetch", "-q", "--no-tags", "--prune", "origin", "+%s*:%s*" % (ns, ns), timeout=30)
    top = _newest(root, ns)
    out = []
    for k, (n, ref, sha) in sorted(top.items()):
        d = _read(root, sha)
        if d.get("released"):
            continue
        d.setdefault("key", k)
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


# ---------------------------------------------------------------- FL1: file leases (R26 rewritten)
# The owner, 2026-12-12: "Rewrite or retire r26. Implement the file lease". A step claims the paths it changes (globs),
# exclusive or shared, owned by its post and ending at `expires`, renewed by the part's heartbeat (`kit.py sub`,
# `checkpoint`). One ref a step, `refs/kit/lease/<post>`; a renewal or a release is a newer `<post>@<n>` (the newest
# wins, as above: plain pushes only). A second exclusive lease that overlaps a live one is refused, naming the holder;
# stage_gate.py refuses another step's write to a held path. Expired, released or done steps' leases are dropped.
LEASE = "refs/kit/lease/"
# signal: not measured here: agent-hub's claimTarget default (30 minutes) plus a margin, since a part renews only at its
# pieces and checkpoints (`kit.py sub`, `checkpoint`); a dead part's lease then frees within the hour. To measure: the
# gaps between a part's heartbeats on the board
LEASE_TTL_S = 45 * 60
# signal: the hook reads the leases from local refs and fetches origin's at most this often (a fetch costs about a
# second; a tool call every few seconds would otherwise pay it each time)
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
    """Origin's lease refs into the local ones, at most once in `every` seconds (0: now); the stamp is .kit/run's."""
    if not _has_origin(root):
        return
    stamp = os.path.join(root, ".kit", "run", "lease_fetch")
    try:
        if every and time.time() - os.path.getmtime(stamp) < every:
            return
    except OSError:
        pass
    # signal: git's own exit decides; the number only stops a git hung on the network (the hook's row allows 25 s)
    _git(root, "fetch", "-q", "--no-tags", "--prune", "origin", "+%s*:%s*" % (LEASE, LEASE), timeout=10)
    try:
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write(_now())
    except OSError:
        pass


def leases(root, now=None, done=None, fetch=LEASE_FETCH_S):
    """Every live lease: [{post, paths, mode, expires, who, at, ref, sha}], read from the local refs after a fetch at
    most `fetch` seconds old (None: no fetch)."""
    if fetch is not None:
        _fetch_leases(root, fetch)
    out = []
    for k, (n, ref, sha) in sorted(_newest(root, LEASE).items()):
        d = _read(root, sha)
        d.setdefault("post", k)
        d["ref"], d["n"] = ref, n
        if live(d, now, done):
            out.append(d)
    return out


def _push_lease(root, post, body):
    """(taken, ref): writes the post's next lease ref (`<post>` or `<post>@<n+1>`), origin's or, with none, the local."""
    sha = _commit(root, body)
    if not sha:
        return False, ""
    base = LEASE + safe_key(post)
    for _ in range(2):                                   # one more read when the ref moved between the two
        n = max([x[0] for x in _refs(root, LEASE, post)], default=-1)
        new = base if n < 0 else "%s@%d" % (base, n + 1)
        if _create(root, new, sha):
            return True, new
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
        return False, "lease %s: NOT taken: the push of %s%s was refused: %s" % (
            post, LEASE, safe_key(post), PUSH_ERR[0] or "git gave no reason")
    for c in leases(root, t, done, fetch=0):
        if c.get("post") != post and _clash(mine, c) and (str(c.get("since") or c.get("at")), str(c.get("post"))) < (
                body["since"], post):
            if old:                                       # back to what it held before: only the new paths withdraw
                back = {k: old[k] for k in ("post", "paths", "mode", "since", "expires") if k in old}
                _push_lease(root, post, dict(back, who=me(), at=_now(), key=post))
            else:
                release_lease(root, post)
            return False, refused_text(post, c, _clash(mine, c))
    return True, "lease %s: yours until %s (%s%s): %s" % (post, body["expires"], mode, ", on the board: git refused the ref"
                                                          if ref in _board() else "", ", ".join(paths))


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
    """{post: [globs]} of every live lease, from the local refs (no fetch: the hook and `kit.py lease` fetch) and the
    board's claims."""
    return {c["post"]: list(c.get("paths") or []) for c in leases(root, now, fetch=None)}


def names_overlap(name, globs):
    """A file as a step names it (`kitcore/landing.py`, `hook.py`) against lease globs: at any depth."""
    n = str(name or "").strip().strip("`").lstrip("./")
    return bool(n) and any(overlap(n, g) or overlap("**/" + n, g) for g in globs or [])
