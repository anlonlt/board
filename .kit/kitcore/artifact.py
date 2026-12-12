"""kitcore.artifact: the Artifact board's local copy, its reads and batched writes, welcome and the web environment (P3.4b piece 17; was kitpy_artifact.py)"""
import contextlib
import fcntl
import glob
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from kitcore import board_store as _board_store
from kitcore import common as _common
from kitcore import compact as _compact
from kitcore import config_sync as _config_sync
from kitcore import welcome as _welcome
from kitcore.landing import K
from kitcore import board_git as _board_git
from kitcore import platform as _platform_mod
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- CL91: the Artifact without the sync layer
# The owner's design (2026-11-29/30): no pull, load, reconcile, sync, pins or printed-call ledger. A web session
#   - reads what it needs with filtered, bounded Artifact data reads to files (resume prints them: the posts changed
#     since this copy's newest, and the comments made since), then the kit takes those files into the local copy;
#   - writes its OWN post (and the comments it made) with plain Artifact data calls: `kit.py artifact post <id>` prints
#     an `update` of the fields it changed, pinned to the version its last read or write reply gave (seen.json, which
#     the PostToolUse hook fills from each reply: board_store.seen_record); a refused write re-reads that one document,
#     merges it field by field, and is retried once. No batch of other sessions' documents, no kit_docs mirroring.
# Git stays the record: web_takeover seeds the local copy from board-mirror and saves it back there.
def board_up(who):
    """BW1 (the owner, 2026-12-04): before every kit command on the web, the local board server is checked and started
    again if it stopped (web_takeover.ensure_up: nothing when it is up, a line in the board's log when it was not), so no
    command fails on a stopped board. Said on stderr when it had to start it."""
    wt = os.path.join(K("ROOT"), ".kit", "web_takeover.py")
    if not os.path.isfile(wt):
        return ""
    try:
        spec = importlib.util.spec_from_file_location("kit_web_takeover_up", wt)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = mod.ensure_up(who) if hasattr(mod, "ensure_up") else ""
    except Exception as e:  # noqa: BLE001 - the command itself still runs and says what fails
        out = "BOARD: the check that the board server is up failed: %s: %s" % (type(e).__name__, e)
    if out:
        print(out, file=sys.stderr)
    return out


def _same_board(a, b):
    """Two board URLs name the same server (host and port; localhost and 127.0.0.1 alike)."""
    def hp(u):
        p = urllib.parse.urlparse(str(u or ""))
        host = (p.hostname or "").lower()
        return ("127.0.0.1" if host in ("localhost", "127.0.0.1", "::1") else host,
                p.port or (443 if p.scheme == "https" else 80))
    return hp(a) == hp(b)


def _ensure_local_board(url):
    try:
        _config_sync._board_request(url, "health")
        return True
    except Exception:
        pass
    if os.environ.get("KIT_BOARD_URL") or not _same_board(url, _board_git.local_board_url()):
        # LG2 (Harmonize, 2026-12-04): a board named with --board-url that does not answer is not replaced by the
        # config's own board, started on its own port: the caller says it cannot reach the board it named; CA3: a board
        # KIT_BOARD_URL names is that caller's to start (web_takeover starts it on its port), never a write's side effect
        return False
    wt = os.path.join(K("ROOT"), ".kit", "web_takeover.py")
    if os.path.isfile(wt):
        spec = importlib.util.spec_from_file_location("kit_web_takeover", wt)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.start_board()
    try:
        _config_sync._board_request(url, "health")
        return True
    except Exception:
        return False


keep_newer = _board_store.keep_newer


def _art_full(coll, did):
    """`posts`, `x` -> `repos/board/posts/x`: the key seen.json keeps (the Artifact's collection path and the id)."""
    return "%s%s/%s" % (_board_git._art_prefix(), coll, did)


def _sent_path(coll, did):
    return os.path.join(_board_git._art_dir(), "sent", coll, did + ".json")


ELSEWHERE = "elsewhere.json"


def _elsewhere():
    """BW1: the comments this copy took from git (the board server's reconcile every 15 s, a receive), never made here:
    `artifact post` never sends them (LR1's reviewer sent the orchestrator's acted note as its own, 2026-12-04 08:26)."""
    d = _board_git._read_json(os.path.join(_board_git._art_dir(), ELSEWHERE))
    return set(d.get("comments") or []) if isinstance(d, dict) else set()


def _mark_elsewhere(writes):
    """BW1: the comments a git copy brings that this board did not have: another session wrote them."""
    ids = [str(w.get("doc_id")) for w in writes if w.get("collection") == "comments" and w.get("new_here")]
    if not ids or not _board_git.artifact_url():
        return
    have = _elsewhere()
    if set(ids) <= have:
        return
    os.makedirs(_board_git._art_dir(), exist_ok=True)
    _config_sync.write_doc(os.path.join(_board_git._art_dir(), ELSEWHERE), {"comments": sorted(have | set(ids))})


def _settled_base(coll, did, strip=lambda d: d):
    """The Artifact's copy as this session last knew it (what it read, or what it wrote and the reply confirmed)."""
    with contextlib.suppress(_config_sync.Conflict, OSError, ValueError):
        _settle_sent(_board_store.seen_read(_board_git._art_dir()))
    return strip(_board_git._read_json(_board_git._base_path(coll, did)))


def _doc_data(doc):
    """A file Artifact data's out_dir saved: the document's fields (a {id, version, data} wrapper is opened)."""
    if isinstance(doc, dict) and isinstance(doc.get("data"), dict) and "id" in doc and "version" in doc:
        return doc["data"]
    return doc


def _apply_fields(doc, data):
    """A narrow write laid over a copy; a removed field reads as null, as the local copy writes it (_owner_write drop)."""
    out = dict(doc)
    for k, v in (data or {}).items():
        out[k] = None if isinstance(v, dict) and v.get("__delete__") else v
    return out


def _settle_fields(seen):
    """OF1: the orchestrator's narrow field writes (artifact_fields) the reply confirmed join the base, so `artifact
    post` never sends them again; kept as <id>.landed until a read of that post is taken in (artifact_ingest lays them
    over that read: the pair's read was made before the write)."""
    for f in glob.glob(os.path.join(_board_git._art_dir(), "out", "fields", "*.json")):
        did = os.path.basename(f)[:-5]
        v = seen["versions"].get(_art_full("posts", did)) or {}
        if v.get("path") or float(v.get("at") or 0) < os.path.getmtime(f):
            continue                                  # not written yet (a read names a path; a write does not)
        data = _board_git._read_json(f) or {}
        base = _board_git._read_json(_board_git._base_path("posts", did))
        if isinstance(base, dict):
            _config_sync.write_doc(_board_git._base_path("posts", did), _apply_fields(base, data))
        os.replace(f, f[:-5] + ".landed")


def _settle_sent(seen):
    """What `artifact post` printed last becomes the base (the Artifact's copy) once the reply recorded it landed;
    a refused one is dropped (the base stays the copy last read)."""
    root = os.path.join(_board_git._art_dir(), "sent")
    for f in glob.glob(os.path.join(root, "*", "*.json")):
        coll, did = os.path.basename(os.path.dirname(f)), os.path.basename(f)[:-5]
        key = _art_full(coll, did)
        at = os.path.getmtime(f)
        ok = float((seen["versions"].get(key) or {}).get("at") or 0) >= at
        bad = float((seen["refused"].get(key) or {}).get("at") or 0) >= at
        if ok and not bad:
            os.makedirs(os.path.dirname(_board_git._base_path(coll, did)), exist_ok=True)
            os.replace(f, _board_git._base_path(coll, did))
        elif bad:
            with contextlib.suppress(OSError):
                os.remove(f)
    _settle_fields(seen)


def _merge_fields(remote, local, base):
    """CL91: a document re-read after a refusal: each field this copy did not change (equal to the base, the copy last
    read or sent) takes the Artifact's value; a field changed here keeps this copy's."""
    base = base if isinstance(base, dict) else {}
    out = dict(local)
    for k in set(remote) | set(local):
        if k not in local:
            if k not in base:                  # added there
                out[k] = remote[k]
            continue
        if local.get(k) == base.get(k, _MISSING) and k in remote:
            out[k] = remote[k]
        elif local.get(k) == base.get(k, _MISSING) and k not in remote and k in base:
            out.pop(k, None)                   # removed there
    return out


_MISSING = object()


def _read_files(in_dir=None):
    """[(collection, file)] the session's board reads saved here (this board's posts and comments only)."""
    in_dir = in_dir or os.path.join(_board_git._art_dir(), "in")
    return [(coll, f) for coll in _board_git.ART_COLLS
            for f in sorted(glob.glob(os.path.join(in_dir, *(_board_git._art_prefix() + coll).split("/"), "*.json")))]


def artifact_ingest(url=None, token=None, in_dir=None):
    """The files the session's reads saved (<in>/<prefix>posts|comments/*.json) into the local copy, then removed: a
    document changed here since its base is merged field by field (_merge_fields), any other is taken unless the copy
    here is newer (keep_newer). Each becomes the base. {"taken": n, "merged": n}."""
    url = url or _board_git.local_board_url()
    if not _ensure_local_board(url):
        raise _config_sync.Conflict("no local board at %s (run `python3 -I .kit/web_takeover.py` first)" % url)
    token = _config_sync._resolve_board_token(token)
    in_dir = in_dir or os.path.join(_board_git._art_dir(), "in")
    kc = _board_store
    seen = kc.seen_read(_board_git._art_dir())
    _settle_sent(seen)
    taken = merged = 0
    newest = {}
    drops = []
    files = _read_files(in_dir)
    for coll in _board_git.ART_COLLS:
        for f in [x for c, x in files if c == coll]:
            did = os.path.basename(f)[:-5]
            remote = _doc_data(_board_git._read_json(f))
            if not isinstance(remote, dict):
                continue
            if coll == "posts":                       # A1b: the files the owner dropped on a post
                drops += [(did, x) for x in (remote.get("drops") or []) if isinstance(x, dict) and x.get("id")]
            landed = os.path.join(_board_git._art_dir(), "out", "fields", did + ".landed")
            if coll == "posts" and os.path.exists(landed):
                remote = _apply_fields(remote, _board_git._read_json(landed))   # OF1: the pair's read came before its write
                with contextlib.suppress(OSError):
                    os.remove(landed)
            base = _board_git._read_json(_board_git._base_path(coll, did))
            d = _config_sync._board_request(url, "doc/%s/%s" % (coll, urllib.parse.quote(did, safe="")), token=token)
            local = d["data"] if d.get("exists") else None
            if isinstance(local, dict) and isinstance(base, dict) and local != base:
                new = _merge_fields(remote, local, base)
                merged += 1
            else:
                new = keep_newer(remote, local)
                taken += new != local
            if coll == "posts":
                new = _config_sync.keep_owned(new, remote, local)   # BW1b: no copy drops a field another role wrote
            if new != local:
                _config_sync._board_request(url, "db/batch", {"writes": [{"op": "set", "collection": coll, "doc_id": did, "data": new,
                                                             "if_version": d.get("version", 0)}], "sync": True}, token=token)
            os.makedirs(os.path.dirname(_board_git._base_path(coll, did)), exist_ok=True)
            _config_sync.write_doc(_board_git._base_path(coll, did), remote)
            stamp = str(remote.get("updated_at" if coll == "posts" else "created_at") or "")[:19]
            if stamp and stamp + "Z" > newest.get(coll, ""):
                newest[coll] = stamp + "Z"
            with contextlib.suppress(OSError):
                os.remove(f)
    seen = kc.seen_read(_board_git._art_dir())
    if not files:                                # nothing read: no mark moves, and the copy is no fresher
        return {"taken": 0, "merged": 0}
    said = set(seen.get("drops_said") or [])
    new_drops = [(pid, x) for pid, x in drops if str(x["id"]) not in said]
    seen["drops_said"] = sorted(said | {str(x["id"]) for _, x in new_drops})
    marks = seen.get("read_mark") if isinstance(seen.get("read_mark"), dict) else {}
    for coll, stamp in newest.items():           # the next read starts after what this one brought
        if stamp > str(marks.get(coll) or ""):
            marks[coll] = stamp
    seen["read_mark"] = marks
    seen["read_at"] = time.time()
    seen.setdefault("since", _steps._now_z())
    _config_sync.write_doc(os.path.join(_board_git._art_dir(), kc.SEEN), seen)
    return dict({"taken": taken, "merged": merged}, **({"drops": new_drops} if new_drops else {}))


def drops_text(drops):
    """A1b: the files dropped on posts since the last read, one line each with the url a session fetches it at."""
    if not drops:
        return ""
    out = ["Dropped on the board since the last read (%d): fetch each at the board's origin + its url" % len(drops)]
    for pid, x in drops:
        out.append("- %s: %s (%s, %s bytes%s) /_blob/%s" % (pid, x.get("name") or "?", x.get("type") or "?", x.get("size", "?"),
                                                          "" if x.get("sent") in (None, "as is") else ", sent " + str(x["sent"]), x["id"]))
    return "\n".join(out) + "\n"


def _newest(url, token, coll, field):
    """The newest stamp of the copy's own documents: the cards (`_` ids) are left out, the local server makes and
    stamps them itself when it starts."""
    best = ""
    for row in (_config_sync._board_request(url, "db/%s" % coll, token=token).get("docs") or []):
        if str(row.get("id") or "").startswith("_") or str((row.get("data") or {}).get("post_id") or "").startswith("_"):
            continue
        v = (row.get("data") or {}).get(field)
        if isinstance(v, str) and v > best:
            best = v
    return best


def read_calls(url=None, token=None):
    """CL91: the board read a session starts from, as Artifact data tool inputs: the posts changed and the comments made
    since this copy last read the Artifact (its first time: since the newest of its git seed), filtered, bounded, to
    files (the guard's one rule). The mark is kept in seen.json: the copy's own writes never move it."""
    board = _board_git.artifact_url()
    url = url or _board_git.local_board_url()
    token = _config_sync._resolve_board_token(token)
    d = os.path.join(_board_git._art_dir(), "in")
    kc = _board_store
    seen = kc.seen_read(_board_git._art_dir())
    marks = seen.get("read_mark") if isinstance(seen.get("read_mark"), dict) else {}
    out = []
    # A1a: the owner's seals only for the orchestrator, the one reader of his Likes and decisions: a part's start
    # stays at two reads (CL91, I1)
    pairs = (("posts", "updated_at"), ("comments", "created_at"))
    if (os.environ.get("KIT_ROLE") or "").strip().lower() == "orchestrator":
        pairs += (("owner", "created_at"),)
    for coll, field in pairs:
        since = str(marks.get(coll) or "")
        if not since:
            with contextlib.suppress(Exception):
                since = _newest(url, token, coll, field)
            since = since[:19] + "Z" if since else "2000-01-01T00:00:00Z"
            marks[coll] = since
        out.append({"action": "query", "url": board, "collection": _board_git._art_prefix() + coll,
                    "query": {"where": [[field, ">", since]], "limit": 1000}, "out_dir": d})
    seen["read_mark"] = marks
    seen["read_asked"] = time.time()                         # the hook counts the read made after this (printed_read)
    seen.setdefault("since", _steps._now_z())                # what this copy makes from now on is this session's own
    _config_sync.write_doc(os.path.join(_board_git._art_dir(), kc.SEEN), seen)
    return out


def read_due():
    """'' when this copy was read from the Artifact in the last kit.artifact.fresh_min minutes (15), else why not.
    Gated by PLATFORM_RULES['stale_gate']; $KIT_STALE_OK=1 reads the copy anyway."""
    if not _platform_mod.has("board_io", "artifact_mcp") or not _board_git.artifact_here() or os.environ.get("KIT_STALE_OK"):
        return ""
    k = _posts._kit_config().get("kit") or {}
    try:
        # measured: 2026-12-04, the board changes inside 92 of 100 fifteen-minute stretches while people work (1093
        # timestamps; measure_limits.py board_gaps): an Artifact copy older than 15 minutes has most likely missed a change
        cap = float(((k.get("artifact") if isinstance(k.get("artifact"), dict) else {}) or {}).get("fresh_min", 15))
    except (TypeError, ValueError):
        cap = 15.0
    try:
        at = float(_board_store.seen_read(_board_git._art_dir()).get("read_at") or 0)
    except (_config_sync.Conflict, OSError, ValueError):
        at = 0
    if at and (time.time() - at) / 60.0 <= cap:
        return ""
    return "this copy of the Artifact board (%s) was %s" % (
        _board_git.artifact_url(), "not read in this container" if not at else "read %d min ago" % ((time.time() - at) / 60))


stale_copy = read_due


def mcp_query_of(c):
    """The same read as the MCP tool `db_query` takes it (a session with no Artifact data tool; its reply hook saves the
    documents where out_dir would, board_store.save_mcp_docs), or None for any call but a query."""
    if c.get("action") != "query":
        return None
    q = c.get("query") if isinstance(c.get("query"), dict) else {}
    m = {"slug": c.get("url"), "collection": c.get("collection")}
    if q.get("where"):
        m["where"] = [{"field": w[0], "op": w[1], "value": w[2]} for w in q["where"] if isinstance(w, (list, tuple)) and len(w) == 3]
    if q.get("limit"):
        m["limit"] = q["limit"]
    return m


def calls_text(calls, then):
    lines = []
    known = _board_store.forms_read()
    unknown = not known.get("used") and not known.get("dead")
    for c in calls:                                   # A1e: in the form this session has; a dead form is never printed
        lines.append("- " + _board_store.printed(c))
        m = mcp_query_of(c) if unknown else None      # its form not known yet: the other form of a read beside it
        if m:
            lines.append("  no %s tool here: `mcp__claude-artifacts__db_query` %s" % (_board_store.WRITE_TOOL, json.dumps(m, ensure_ascii=False)))
    return "\n".join(lines) + "\n\nThen: %s\n" % then


def mark_new_post(pid):
    """The owner, 2026-12-02: a post made here is new: its first write is a create with no read before it (a clash
    with a post already on the Artifact is refused there, and the refusal re-reads that one document)."""
    try:
        kc, base_dir = _board_store, _board_git._art_dir()
        seen = kc.seen_read(base_dir)
        seen.setdefault("absent", {})[_art_full("posts", pid)] = time.time()
        _config_sync.write_doc(os.path.join(base_dir, kc.SEEN), seen)
    except Exception:  # noqa: BLE001 - only a saved read is lost: artifact post then reads first, as before
        pass


# measured: CB1 on the live board, 2026-12-04: the Artifact refused an `in` filter of 31 values (where_in_too_long)
ART_IN_MAX = 30       # CB1: the Artifact's `in` filter holds at most 30 values (live board: where_in_too_long)
# measured: the Artifact data API refuses a batch of more than 50 writes (its schema: writes maxItems 50)
ART_BATCH_MAX = 50    # an Artifact data batch holds at most 50 writes


def _post_plan(pid, seen, url, token, again=False):
    """CL91, one post: what `artifact post` sends for it. {"stop": text} (refused twice: nothing), {"read": call} (its
    version is not known here, or a refusal named none: read that one document first), else {"calls": [...]} (its
    pinned write, possibly none)."""
    kc, base_dir = _board_store, _board_git._art_dir()
    board, pre = _board_git.artifact_url(), _board_git._art_prefix()
    key = _art_full("posts", pid)
    ref = seen["refused"].get(key) or {}
    vrec = seen["versions"].get(key) or {}
    if again and ref:                                 # the owner's or the session's choice: one more re-read
        ref["n"] = 1
        _config_sync.write_doc(os.path.join(base_dir, kc.SEEN), seen)
    if ref and float(ref.get("at") or 0) > float(vrec.get("at") or 0):
        if int(ref.get("n") or 1) >= 2:
            return {"stop": "REFUSED TWICE: post %s changed on the Artifact again after the re-read (%s). Nothing was "
                            "sent. `python3 -I .kit/kit.py artifact post %s --again` re-reads it once more.\n" % (
                                pid, ref.get("text") or "a newer version", pid)}
        if ref.get("current"):
            # NL1 (the owner: a part overwrites its own post): the refusal named the version now on the Artifact; my
            # changed fields go as an update pinned to it, no re-read round (MAP2 pinned 9 while it was at 17)
            vrec = {"version": int(ref["current"]), "at": time.time()}
            seen["versions"][key] = vrec
            _config_sync.write_doc(os.path.join(base_dir, kc.SEEN), seen)
    get = {"action": "get", "url": board, "collection": pre + "posts", "doc_id": pid, "out_dir": os.path.join(base_dir, "in")}
    if ref and float(ref.get("at") or 0) > float(vrec.get("at") or 0):
        return {"read": get, "why": "refused"}
    absent = float((seen.get("absent") or {}).get(key) or 0)
    asked = float((seen.get("asked") or {}).get(key) or 0)
    if asked and float(seen.get("read_at") or 0) > asked:
        absent = max(absent, float(seen["read_at"]))  # CB1: the shared read was made and did not bring this post
    if not vrec and not os.path.exists(_board_git._base_path("posts", pid)) and absent <= float(ref.get("at") or 0):
        # no version known here (a fresh container): read that one document first, never a blind write it refuses
        return {"read": get, "why": "unknown"}
    d = _config_sync._board_request(url, "doc/posts/%s" % urllib.parse.quote(pid, safe=""), token=token)
    if not d.get("exists"):
        raise _config_sync.Conflict("no post %s in the local copy" % pid)
    local = d.get("data") or {}
    base = _board_git._read_json(_board_git._base_path("posts", pid))
    if isinstance(base, dict):
        delta = {k: v for k, v in local.items() if base.get(k, _MISSING) != v}
        # BW1b: my write of my own post never removes a field another role owns (theirs stand, R14)
        delta.update({k: {"__delete__": True} for k in base if k not in local and k not in _config_sync.OTHER_ROLE_POST_FIELDS})
    else:
        delta = None
    # NL1: after a refusal that named the version, only my own changed fields go, pinned to it: theirs stand (CL91 I2)
    if delta is not None and not delta:
        return {"calls": [], "local": local}
    sent = _sent_path("posts", pid)
    os.makedirs(os.path.dirname(sent), exist_ok=True)
    _config_sync.write_doc(sent, local)
    f = os.path.join(base_dir, "out", "posts", pid + ".json")
    os.makedirs(os.path.dirname(f), exist_ok=True)
    _config_sync.write_doc(f, local if delta is None else delta)
    c = {"action": "set" if delta is None and not vrec else "update", "url": board, "collection": pre + "posts",
         "doc_id": pid, "file_path": f}
    if vrec.get("version"):
        c["if_version"] = int(vrec["version"])
        if delta is None:                              # read, never based here: send the fields as an update
            c["action"] = "update"
    return {"calls": [c], "local": local}


def _comment_calls(pids, seen, url, token):
    """CL91: the comments this session made under these posts since its first read, each a create (`set`)."""
    board, pre, base_dir = _board_git.artifact_url(), _board_git._art_prefix(), _board_git._art_dir()
    since = str(seen.get("since") or "")
    elsewhere = _elsewhere()
    want = set(pids)
    calls = []
    for row in (_config_sync._board_request(url, "db/comments", token=token).get("docs") or []):
        cd, cid = row.get("data") or {}, str(row.get("id") or "")
        if cd.get("post_id") not in want or os.path.exists(_board_git._base_path("comments", cid)) or \
                os.path.exists(_sent_path("comments", cid)) or _art_full("comments", cid) in seen["versions"]:
            continue
        if cid in elsewhere or _art_full("comments", cid) in seen["refused"]:
            continue                                   # BW1: another session's (it came through git), or refused once
        if not since or str(cd.get("created_at") or "") < since:
            continue                                   # older than this container's first read: not made here
        sent = _sent_path("comments", cid)
        os.makedirs(os.path.dirname(sent), exist_ok=True)
        _config_sync.write_doc(sent, cd)
        f = os.path.join(base_dir, "out", "comments", cid + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        _config_sync.write_doc(f, cd)
        calls.append({"action": "set", "url": board, "collection": pre + "comments", "doc_id": cid, "file_path": f})
    return calls


def read_calls_for(posts):
    """CB1: the fewest reads that bring these posts' versions: one `query` per 30 posts, filtered on their
    `created_at` (the Artifact filters on a field, never on the document id; a post never changes its created_at),
    and a `get` only for a post with no created_at. posts: [(pid, local fields or None)]."""
    board, pre, out = _board_git.artifact_url(), _board_git._art_prefix(), os.path.join(_board_git._art_dir(), "in")
    stamps, gets = [], []
    for pid, local in posts:
        ca = str((local or {}).get("created_at") or "")
        if ca and ca not in stamps:
            stamps.append(ca)
        elif not ca:
            gets.append({"action": "get", "url": board, "collection": pre + "posts", "doc_id": pid, "out_dir": out})
    reads = [{"action": "query", "url": board, "collection": pre + "posts",
              "query": {"where": [["created_at", "in", stamps[i:i + ART_IN_MAX]]], "limit": 100}, "out_dir": out}
             for i in range(0, len(stamps), ART_IN_MAX)]
    return reads + gets


def batch_calls(calls):
    """CB1: several writes as the fewest `batch` calls (50 writes each); a single write stays as it is."""
    if len(calls) <= 1:
        return list(calls)
    out = []
    for i in range(0, len(calls), ART_BATCH_MAX):
        part = calls[i:i + ART_BATCH_MAX]
        if len(part) == 1:
            out.append(part[0])
            continue
        writes = []
        for c in part:
            w = {"op": c["action"], "collection": c["collection"], "doc_id": c["doc_id"], "file_path": c["file_path"]}
            if c.get("if_version"):
                w["if_version"] = c["if_version"]
            writes.append(w)
        out.append({"action": "batch", "url": part[0]["url"], "writes": writes})
    return out


def artifact_post(pid, url=None, token=None, again=False):
    """CL91: the calls that write this session's own post (and the comments it made under it) to the Artifact, and
    nothing else. (text, calls). The post: an `update` of the fields changed since its base, pinned to the version
    the last read or write reply gave; none known: a `set` (a create; on an existing post it is refused, which reads
    as below). A refused write: a `get` of that one document; after it, the same `update` pinned to the new version,
    merged field by field; refused a second time: stop, with why. Several posts: `artifact_posts`."""
    return artifact_posts([pid], url=url, token=token, again=again)


def artifact_posts(pids, url=None, token=None, again=False):
    """CB1 (the owner, 2026-12-04: "is batch command not supposed to be done automatically?"): the writes of several
    posts in ONE call: the posts whose version is not known here are read in one filtered `query` (30 a query), the
    others' pinned updates go in one `batch` (50 a batch); a comment made here under them stays its own create (a
    refused one never blocks the posts). One post prints as before (CL91). (text, calls)."""
    pids = list(dict.fromkeys(p for p in pids if p))
    url = url or _board_git.local_board_url()
    if not _board_git.artifact_url():
        raise _config_sync.Conflict("no Artifact board in this repo's config: the local board is the board")
    if not _ensure_local_board(url):
        raise _config_sync.Conflict("no local board at %s (run `python3 -I .kit/web_takeover.py` first)" % url)
    token = _config_sync._resolve_board_token(token)
    kc, base_dir = _board_store, _board_git._art_dir()
    seen = kc.seen_read(base_dir)
    _settle_sent(seen)
    if _read_files():
        artifact_ingest(url, token)                   # a re-read just made: merge it before anything is sent
        seen = kc.seen_read(base_dir)
    stops, reads, calls, ready = [], [], [], []
    for pid in pids:
        plan = _post_plan(pid, seen, url, token, again=again)
        if "stop" in plan:
            stops.append(plan["stop"])
        elif "read" in plan:
            reads.append((pid, plan))
        else:
            calls.extend(plan["calls"])
            ready.append(pid)
    calls.extend(_comment_calls(ready, seen, url, token))
    one = " ".join(pids)
    if len(pids) == 1 and reads:                      # one post: its own `get`, as before
        pid, plan = reads[0]
        if plan["why"] == "refused":
            head = "# Your write of post %s was refused (someone wrote it since): re-read that one document\n\n" % pid
            then = ("`python3 -I .kit/kit.py artifact post %s` again: it merges what it read and sends your changes "
                    "pinned to its version (once)." % pid)
        else:
            head = "# Post %s: its version on the Artifact is not known here yet: read that one document first\n\n" % pid
            then = "`python3 -I .kit/kit.py artifact post %s` again (\"No document\" is fine: it is then created)." % pid
        return head + calls_text([plan["read"]], then), [plan["read"]]
    if len(pids) == 1 and stops:
        return stops[0], []
    out, sent = "".join(stops), []
    if reads:
        rc = read_calls_for([(pid, _local_doc(url, token, "posts", pid)) for pid, _ in reads])
        again_ids = " ".join(pid for pid, _ in reads)
        out += ("# Posts %s: their versions on the Artifact are not known here (or a write was refused): %d read for "
                "the %d of them\n\n" % (again_ids, len(rc), len(reads)) +
                calls_text(rc, "`python3 -I .kit/kit.py artifact post %s` again: it takes what the read saved and "
                           "sends them in one batch (a post the read did not find is then created)." % again_ids))
        for pid, _ in reads:                          # once a read is made after this, a post it did not bring is a create
            seen.setdefault("asked", {})[_art_full("posts", pid)] = time.time()
        _config_sync.write_doc(os.path.join(base_dir, kc.SEEN), seen)
        sent += rc
    if not calls:
        if not reads and not stops:
            return ("Post %s: the Artifact has every change of yours (nothing to send).\n" % one if len(pids) == 1 else
                    "Posts %s: the Artifact has every change of yours (nothing to send).\n" % one), []
        return out, sent
    # the posts' pinned writes in one batch; each new comment stays its own create: a comment already there is refused
    # alone (BW1: never sent again) and never blocks the posts' all-or-nothing batch
    wc = batch_calls([c for c in calls if not c["collection"].endswith("comments")]) + \
        [c for c in calls if c["collection"].endswith("comments")]
    if len(pids) == 1:
        head = "# Your post %s to the Artifact: %d call(s), each exactly as printed\n\n" % (one, len(wc))
    else:
        head = "%s# Your posts %s to the Artifact: %d write(s) in %d call(s), each exactly as printed\n\n" % (
            "\n" if out else "", " ".join(ready), len(calls), len(wc))
    out += head + calls_text(wc, "nothing (the hook reads the versions the replies name). A refused write: `python3 -I "
                                 ".kit/kit.py artifact post %s` re-reads %s and retries once." % (
                                     " ".join(ready), "that one document" if len(ready) == 1 else "them in one read"))
    return out, sent + wc


OF1_PIN = "<the version the read just above names for %s>"


def artifact_fields(items, url=None, token=None):
    """OF1 (orchestrator 6, 2026-12-04: 6 of its writes refused for a stale version while 18 parts wrote their posts):
    the orchestrator's own fields on parts' posts (a loop decision, a claim, a hold) as ONE fresh read and, right after
    it, ONE narrow `update` of only those fields, pinned to the version that read names. Never the post's other fields
    (the part's stand), never the local copy's version (stale by minutes). items: [(pid, fields, drop)]. (text, calls)."""
    board, pre, base_dir = _board_git.artifact_url(), _board_git._art_prefix(), _board_git._art_dir()
    if not board:
        raise _config_sync.Conflict("no Artifact board in this repo's config: the local board is the board")
    items = [(pid, dict(f or {}), tuple(d or ())) for pid, f, d in items if pid]
    if not items:
        return "", []
    writes = []
    for pid, fields, drop in items:
        data = dict(fields, **{k: None for k in drop})     # BW1b: dropped as null, as on the local board (_owner_write)
        f = os.path.join(base_dir, "out", "fields", pid + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        _config_sync.write_doc(f, data)
        with contextlib.suppress(OSError):           # landed, it joins the base (_settle_fields): never resent
            os.remove(f[:-5] + ".landed")
        writes.append({"action": "update", "url": board, "collection": pre + "posts", "doc_id": pid, "file_path": f,
                       "if_version": OF1_PIN % pid})
    out = os.path.join(base_dir, "in")
    if len(items) == 1:
        reads = [{"action": "get", "url": board, "collection": pre + "posts", "doc_id": items[0][0], "out_dir": out}]
    else:
        local = {}
        if url:
            local = {pid: _local_doc(url, token, "posts", pid) for pid, _, _ in items}
        reads = read_calls_for([(pid, local.get(pid) or _board_git._read_json(_board_git._base_path("posts", pid)) or {}) for pid, _, _ in items])
    wc = batch_calls(writes)
    if url:                                           # the comments made here under them: their own creates (CB1)
        try:
            kc = _board_store
            wc += _comment_calls([pid for pid, _, _ in items], kc.seen_read(base_dir), url, token)
        except Exception:  # noqa: BLE001 - no comment of this session to send
            pass
    ids = " ".join(pid for pid, _, _ in items)
    text = ("# Your fields on post%s %s to the Artifact (OF1: only yours, the part's stand): %d read, then at once %d "
            "write(s)\n\n" % ("s" if len(items) > 1 else "", ids, len(reads), len(wc)) +
            calls_text(reads + wc, "nothing. Make the write right after the read, putting in `if_version` the version "
                       "that read names for that post (the only value you fill in; a post the read did not find: leave "
                       "its `if_version` out). Refused (a part wrote in between): make the same read and write again."))
    return text, reads + wc


def _local_doc(url, token, coll, did):
    try:
        d = _config_sync._board_request(url, "doc/%s/%s" % (coll, urllib.parse.quote(did, safe="")), token=token)
    except Exception:  # noqa: BLE001 - no created_at known: that post is read with a `get`
        return None
    return d.get("data") if d.get("exists") else None


def launch_mark(pid, prompt):
    """CL30: the mark `kit.py launch --web` leaves for the orchestrator guard (this part's create_session may go out);
    prompt None removes it (the second half, --session-id, ran)."""
    p = os.path.join(K("ROOT"), ".kit", "run", "launch", pid + ".json")
    if prompt is None:
        try:
            os.remove(p)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    _config_sync.write_doc(p, {"prompt": prompt, "at": time.time()})


WELCOME_RUNTIMES = _welcome.WELCOME_RUNTIMES
_RUNTIME_LABELS = _welcome._RUNTIME_LABELS
welcome_comment_id = _welcome.welcome_comment_id
_resolve_memory_dir = _welcome._resolve_memory_dir
_read_welcome_memory = _welcome._read_welcome_memory
_runtime_capability_lines = _welcome._runtime_capability_lines
_runtime_setup_line = _welcome._runtime_setup_line


def render_welcome(runtime=None, project=None, board_url=None, memory_dir=None, cmd=None, talk=None):
    return _welcome.render_welcome(
        runtime=runtime, project=project, board_url=board_url, memory_dir=memory_dir,
        cmd=cmd, talk=talk, device_line_fn=_steps.device_line, post_gate_fn=_posts._post_gate,
    )


def post_welcome(runtime=None, url=None, token=None, project=None, memory_dir=None, cmd=None, talk=None, at=None):
    return _welcome.post_welcome(
        runtime=runtime, url=url, token=token, project=project, memory_dir=memory_dir,
        cmd=cmd, talk=talk, at=at, device_line_fn=_steps.device_line, post_gate_fn=_posts._post_gate,
        request_fn=_config_sync._board_request,
    )


# ---------------------------------------------------------------- init / commit
@contextlib.contextmanager
def _sync_lock(m):
    """Advisory file lock around mirror sync operations to prevent concurrent corruption."""
    if fcntl is None or not os.path.isdir(m):
        yield
        return
    lock_path = os.path.join(m, ".kit-sync.lock")
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def init(m):
    if K("_TEST_GUARD"):     # CL48: a test run writes a board's git copy under a temp folder only
        K("_TEST_GUARD").check_path(m, "to a board's git copy")
    if os.path.exists(os.path.join(m, ".git")):
        br = _common.git("symbolic-ref", "--short", "HEAD", cwd=m).stdout.strip() or K("BRANCH")
        return "init: mirror already exists at %s (branch %s). Next: python3 -I .kit/kit.py sync-db --commit" % (m, br)
    _common.git("fetch", "origin", K("BRANCH"), cwd=K("ROOT"), text=False, timeout=None)
    has = _common.git("rev-parse", "--verify", "origin/" + K("BRANCH"), cwd=K("ROOT"), text=False, timeout=None).returncode == 0
    if has:
        r = _common.git("worktree", "add", "-B", K("BRANCH"), m, "origin/" + K("BRANCH"), cwd=K("ROOT"), timeout=None)
        src = "origin/" + K("BRANCH")
    elif _common.git("rev-parse", "--verify", "--quiet", "refs/heads/" + K("BRANCH"), cwd=K("ROOT"), text=False, timeout=None).returncode == 0:
        r = _common.git("worktree", "add", m, K("BRANCH"), cwd=K("ROOT"), timeout=None)     # made here, never pushed
        src = "the local branch " + K("BRANCH")
    else:
        r = _common.git("worktree", "add", "--orphan", "-b", K("BRANCH"), m, cwd=K("ROOT"), timeout=None)
        src = "new orphan branch " + K("BRANCH")
        if r.returncode != 0:                                 # git before 2.42 has no --orphan here (Debian 12: 2.39)
            for cwd, c in ((K("ROOT"), ["worktree", "add", "--detach", "--no-checkout", m, "HEAD"]),
                           (m, ["symbolic-ref", "HEAD", "refs/heads/" + K("BRANCH")]), (m, ["read-tree", "--empty"])):
                r = _common.git(*c, cwd=cwd, timeout=None)
                if r.returncode != 0:
                    break
    if r.returncode != 0:
        return "FAILED: " + ((r.stdout + r.stderr).strip() or "git worktree add")
    return "init: created worktree %s from %s. Next: python3 -I .kit/kit.py sync-db --commit" % (m, src)



# ---------------------------------------------------------------- CL38: attaching another repo on Claude Code on the web
ADD_REPO_RULE = "mcp__claude-code-remote__add_repo"


def add_repo_allowed(root=None):
    """(needs it, has it): a project with Claude Code settings and an attached board (portfolio, an Artifact board, or
    a kit repo) needs mcp__claude-code-remote__add_repo in .claude/settings.json permissions.allow, else auto mode's
    classifier refuses add_repo ("Unauthorized Access") in every web session it starts."""
    root = root or K("ROOT")
    st = _board_git._read_json(os.path.join(root, ".claude", "settings.json"))
    cfg = _board_git._read_json(os.path.join(root, ".kit", "config.json")) or {}
    kit = cfg.get("kit") or {}
    attached = bool(cfg.get("portfolio") or (kit.get("artifact") or {}).get("url")
                    or os.path.isfile(os.path.join(root, "install.py")))
    if st is None or not attached:
        return False, False
    allow = ((st.get("permissions") or {}).get("allow") or [])
    return True, ADD_REPO_RULE in allow


WEB_ENV_POST = "KIT-web-env"


def web_env(cfg=None):
    """CL39: kit.web_env from .kit/config.json ({} when the project does not manage several repos on the web)."""
    we = ((cfg if cfg is not None else _posts._kit_config()).get("kit") or {}).get("web_env") or {}
    return we if we.get("on", True) and we else {}


def web_env_call(we, cfg=None):
    """The create_environment call the orchestrator makes once, on the owner's Like (never in chat)."""
    cfg = cfg if cfg is not None else _posts._kit_config()
    return {"name": we.get("name") or _posts._slug(cfg.get("project") or "project"), "scope": "personal",
            "reason": "One environment holding every repo of %s, its hooks installed at user level."
                      % (cfg.get("project") or "the project"),
            "repositories": list(we.get("repos") or []), "setup_script": we.get("setup_script") or "",
            "switch_session": "none"}


def web_env_state(posts=None, comments=None, cfg=None):
    """(state, text): 'off', 'ready' (an environment_id), 'unasked' (no post), 'asked' (no Like yet), 'liked'."""
    we = web_env(cfg)
    if not we:
        return "off", ""
    if we.get("environment_id"):
        return "ready", ("Web environment %s holds %s: the hand-over and the clerk start the orchestrator there "
                         "(`environment_id`), its setup script installs the hooks at user level; nobody calls add_repo."
                         % (we["environment_id"], ", ".join(we.get("repos") or [])))
    if posts is None:
        posts, comments = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"))
    if WEB_ENV_POST not in (posts or {}):
        return "unasked", ("Web environment for %s not created yet: post the question once, `python3 -I .kit/kit.py "
                           "web-env ask` (the owner's Like on it is the go; never ask in chat)."
                           % ", ".join(we.get("repos") or []))
    seals = _board_store.owner_seals(cfg)              # A1a: on an Artifact board, his Like only with the page's seal
    liked = any(c.get("like") and c.get("post_id") == WEB_ENV_POST and _board_store.is_his(cid, c, seals, unsigned=True)
                for cid, c in (comments or {}).items())
    if not liked:
        return "asked", ""          # an open question post: resume lists it with the others
    return "liked", ("The owner liked %s: make the claude-code-remote `create_environment` call `python3 -I .kit/kit.py "
                     "web-env` prints (once), then `python3 -I .kit/kit.py web-env --id <its env_ id>`." % WEB_ENV_POST)


def web_env_cmd(action=None, env_id=None):
    """`kit.py web-env [ask] [--id env_...]`. Returns (text, rc)."""
    p = os.path.join(K("ROOT"), ".kit", "config.json")
    cfg = _board_git._read_json(p) or {}
    we = web_env(cfg)
    if not we:
        return ("web-env: this project does not manage several repos on the web (kit.web_env is off): "
                "install.py <project> --update --web-multi yes [--web-repos owner/a,owner/b]"), 1
    if env_id:
        if not re.match(r"^env_[A-Za-z0-9]+$", env_id):
            return "web-env: --id takes the env_... id create_environment returned (got %r)" % env_id, 2
        cfg["kit"]["web_env"]["environment_id"] = env_id
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        return ("web-env: environment %s recorded in .kit/config.json (commit it): the hand-over and the clerk now start "
                "the orchestrator there." % env_id), 0
    call = web_env_call(we, cfg)
    if action == "ask":
        body = ["Like this post to create it: the orchestrator then makes the call below once.", "",
                "## Why",
                "A web session started on one repo runs only that repo's hooks, and reaching another repo needs add_repo, "
                "which a launched session cannot make. One environment holding every repo, with a setup script that "
                "installs the project's hooks at user level (`.kit/user_hooks.py install`), gives every orchestrator "
                "all the repos and the hooks from its first turn.", "",
                "## The environment",
                "- repositories: %s" % ", ".join(call["repositories"]),
                "- setup script:", "", "```", call["setup_script"], "```", "",
                "- scope: personal; this session stays where it is (`switch_session: none`)."]
        doc = {"title": "Create the web environment holding %s?" % ", ".join(call["repositories"]),
               "kind": "question", "column": "question", "status": "open", "from": "kit web-env",
               "default": "Like: create it", "body": "\n".join(body), "posted_at": _steps._now_z(), "created_at": _steps._now_z()}
        ok = _steps._board_write("set", "posts", WEB_ENV_POST, doc)
        return ("web-env: question posted as %s (with an Artifact board: `kit.py artifact post %s`); the owner's Like is "
                "the go." % (WEB_ENV_POST, WEB_ENV_POST) if ok else "web-env: could not write post %s (no board here?)" % WEB_ENV_POST), (0 if ok else 1)
    state, text = web_env_state(cfg=cfg)
    out = ["# Web environment (several repos, CL39): %s" % state]
    if text:
        out.append(text)
    out += ["", "The claude-code-remote `create_environment` call (made once, after the owner's Like on %s):" % WEB_ENV_POST,
            json.dumps(call, ensure_ascii=False, indent=1)]
    return "\n".join(out), 0


def attach_repo(spec, root=None, clone=True):
    """`kit.py attach <owner/repo>`: the add_repo call to make, a clone next to this project, the register_repo_root
    call, and the repo recorded in .kit/config.json portfolio. Returns (text, rc)."""
    root = root or K("ROOT")
    m_ = re.match(r"^(?:https?://github\.com/)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", spec.strip())
    if not m_:
        return "attach: name the repo as owner/repo (got %r)" % spec, 2
    owner, repo = m_.group(1), m_.group(2)
    gh = "%s/%s" % (owner, repo)
    dest = os.path.join(os.path.dirname(os.path.abspath(root)), repo)
    out = ["# Attach %s to this board" % gh]
    need, has = add_repo_allowed(root)
    if need and not has:
        out.append("WARNING: .claude/settings.json does not allow %s: run `python3 -I install.py <this project> --update` "
                   "from the kit, commit it, and start a NEW session (a running one never rereads its settings)" % ADD_REPO_RULE)
    if not os.path.isdir(os.path.join(dest, ".git")):
        if clone:
            r = _common.git("clone", "-q", "https://github.com/%s.git" % gh, dest, cwd=os.getcwd(), timeout=600)
            ok = r.returncode == 0
        else:
            ok = False
        if not ok and clone and _platform_mod.rule("attach_way") != "add_repo":     # CA1: a computer has no add_repo
            out += ["attach: the clone of %s into %s failed: %s" % (gh, dest, (r.stderr or r.stdout or "").strip()[-300:]),
                    "Then run this command again: it records the clone."]
            return "\n".join(out), 1
        if not ok:
            out += ["1. Make this call (Claude Code on the web):",
                    "   `mcp__claude-code-remote__add_repo` {\"owner\": \"%s\", \"repo\": \"%s\", \"access\": \"read\"}"
                    % (owner, repo),
                    "   (\"push\" only if this session must push to it).",
                    "2. Then run this command again: it clones %s into %s and records it." % (gh, dest)]
            return "\n".join(out), 1
        out.append("cloned: %s -> %s" % (gh, dest))
    else:
        out.append("clone: %s (already there)" % dest)
    p = os.path.join(root, ".kit", "config.json")
    cfg = _board_git._read_json(p)
    if cfg is None:
        return "\n".join(out + ["attach: no .kit/config.json in %s (install the kit first)" % root]), 2
    port = cfg.setdefault("portfolio", [])
    row = next((x for x in port if isinstance(x, dict) and (x.get("github") == gh or
                                                             os.path.abspath(x.get("path") or "/-") == dest)), None)
    if row is None:
        port.append({"name": repo, "path": dest, "github": gh})
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        out.append("recorded: .kit/config.json portfolio += %s (commit it)" % gh)
    else:
        changed = False
        for k_, v_ in (("github", gh), ("path", dest)):
            if not row.get(k_):
                row[k_] = v_
                changed = True
        if changed:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
        out.append("recorded: already in .kit/config.json portfolio%s" % (" (filled in)" if changed else ""))
    out.append("Last (on the web): `mcp__claude-code-remote__register_repo_root` {\"owner\": \"%s\", \"repo\": \"%s\", "
               "\"directory\": \"%s\"} so its CLAUDE.md and skills load." % (owner, repo, dest))
    return "\n".join(out), 0


