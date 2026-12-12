"""kitcore.board_git: CL16, the board travels in git (the mirror, its sync and the leader lease); platform rules; the Artifact mode (P3.4b piece 20, from kit.py)"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import urllib.parse
import urllib.error


def _said(text):
    """R8: a long failure output says its cause first and where it is whole (kitcore.common.said)."""
    try:
        from kitcore import common
        return common.said(text)
    except Exception:  # noqa: BLE001 - outside the kit: the text whole
        return str(text or "").strip()
from datetime import datetime, timezone
try:
    import fcntl
except ImportError:      # Windows: no flock; the sync runs without the lock (as kit.py did)
    fcntl = None
from kitcore import artifact as _artifact
from kitcore import board_store as _board_store
from kitcore import common as _common
from kitcore import compact as _compact
from kitcore import config_sync as _config_sync
from kitcore import form as _form
from kitcore import resume_cmd as _resume_cmd
from kitcore import sessions as _sessions
from kitcore import state as _state
from kitcore.landing import K


# ---------------------------------------------------------------- CL16: the board travels in git, always current
# Every step change, `done`, end_session and handover bring the board to its git copy (board-mirror) and push it:
# in the background, at most once a minute, a final one at the end of a session guaranteed, never blocking the tool
# on the network (a refused or failed push is retried at the next sync and said once). A push that git refused
# because the other side moved is merged post by post (the newer updated_at wins; nothing is lost), then pushed again.
# measured: 2026-12-04, the board's events come p50 0.7 minutes apart while people work (1093 timestamps; measure_limits.py
# board_gaps): syncing at most once a minute gathers a burst of writes into one push
MIRROR_DEBOUNCE_S = 60


def _ms_dir():
    return os.path.join(K("ROOT"), ".kit", "run")


def _ms_state():
    try:
        with open(os.path.join(_ms_dir(), "mirror-sync.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _ms_save(st):
    os.makedirs(_ms_dir(), exist_ok=True)
    _config_sync.write_doc(os.path.join(_ms_dir(), "mirror-sync.json"), st)


def mirror_push_allowed():
    """(True, "") when this checkout may push its board to board-mirror (the same rules as web_takeover.owns_board)."""
    role = str(os.environ.get("KIT_ROLE") or "").strip().lower()
    if str(os.environ.get("KIT_NO_BOARD_PUSH") or "").lower() in ("1", "true", "yes"):
        return False, "KIT_NO_BOARD_PUSH is set"
    if role in ("review", "check", "consultant"):
        return False, "a %s never pushes a board" % role
    if os.environ.get("KIT_ATTACHED_CLONE"):
        return False, "this clone serves a launch from another project"
    # CL91 / PL1: an Artifact board is no reason to keep git out of date: git is the record, and a session whose board
    # lives in git (a cloud VM with no Artifact's data tool, PLATFORM_PROFILES board_io git_mirror) has no other way back
    proj = os.environ.get("CLAUDE_PROJECT_DIR")
    if proj and os.path.realpath(proj) != os.path.realpath(K("ROOT")):
        return False, "this clone is not this session's project"
    return True, ""


def _merge_json_side(path, ours, theirs):
    """The merged content of one board file changed on both sides: a post or a comment is taken whole from the side
    that wrote it last (updated_at; a tie keeps ours); read marks are merged; sync.json keeps every cursor."""
    try:
        o = json.loads(ours) if ours is not None else None
        t = json.loads(theirs) if theirs is not None else None
    except ValueError:
        return ours if ours is not None else theirs
    if o is None or t is None:                       # deleted on one side: never lost, the remaining copy stays
        return ours if ours is not None else theirs
    parts = path.split("/")
    if len(parts) == 3 and parts[1] == "comments":
        return theirs if _config_sync.newer_doc(t, o) > 0 else ours
    if len(parts) == 3 and parts[1] == "posts":
        # BW1b: the newer copy, keeping every field of another role the other copy holds and it lacks
        win, lose, text = (t, o, theirs) if _config_sync.newer_doc(t, o) > 0 else (o, t, ours)
        kept = _config_sync.keep_owned(win, lose)
        return text if kept is win else json.dumps(kept, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if len(parts) == 3 and parts[1] == "seen":
        return json.dumps(_config_sync.merge_board_seen(o, t), ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if path == "board/sync.json":
        seqs = dict(t.get("db_seqs") or {})
        for k, v in (o.get("db_seqs") or {}).items():
            seqs[k] = max(int(v or 0), int(seqs.get(k) or 0))
        log = {json.dumps(e, sort_keys=True): e for e in (t.get("log") or []) + (o.get("log") or [])}
        merged = dict(o, db_seqs=seqs, log=sorted(log.values(), key=lambda e: str(e.get("at") or ""))[-_config_sync.SYNC_LOG_KEEP:],
                      cursor=max(str(o.get("cursor") or ""), str(t.get("cursor") or "")) or None)
        merged.pop("db_seq", None)
        return json.dumps(merged, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    return ours


def merge_mirror_per_post(m, branch=None):
    """Merge origin/<branch> into the git copy at m, post by post (see _merge_json_side). Returns (ok, message)."""
    branch = branch or K("BRANCH")
    f = _common.git("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch), cwd=m)
    if f.returncode != 0:
        return False, "fetch failed: " + _said((f.stdout + f.stderr))
    theirs = "origin/" + branch
    if _common.git("merge-base", "--is-ancestor", theirs, "HEAD", cwd=m).returncode == 0:
        return True, "already contains %s" % theirs
    if _common.git("merge-base", "--is-ancestor", "HEAD", theirs, cwd=m).returncode == 0:
        r = _common.git("merge", "-q", "--ff-only", theirs, cwd=m)
        return r.returncode == 0, "fast-forwarded to %s" % theirs if r.returncode == 0 else (r.stdout + r.stderr).strip()
    base = _common.git("merge-base", "HEAD", theirs, cwd=m).stdout.strip()
    ch_o = set(_common.git("diff", "--name-only", base, "HEAD", "--", "board", cwd=m).stdout.split()) if base else set()
    ch_t = set(_common.git("diff", "--name-only", base, theirs, "--", "board", cwd=m).stdout.split()) if base else set()
    _common.git("merge", "-q", "--no-ff", "--no-commit", theirs, cwd=m)
    both = (ch_o & ch_t) | set(_common.git("diff", "--name-only", "--diff-filter=U", cwd=m).stdout.split())

    def show(ref, path):
        r = _common.git("show", "%s:%s" % (ref, path), cwd=m)
        return r.stdout if r.returncode == 0 else None
    for path in sorted(both):
        content = _merge_json_side(path, show("HEAD", path), show(theirs, path))
        full = os.path.join(m, path)
        if content is None:
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(content)
        _common.git("add", "--", path, cwd=m)
    if _common.git("diff", "--name-only", "--diff-filter=U", cwd=m).stdout.strip():
        _common.git("merge", "--abort", cwd=m)
        return False, "the merge left conflicts outside the board's files"
    r = _common.git("commit", "-q", "--no-edit", "-m", "kit mirror-sync: merged %s post by post (newer wins)" % theirs, cwd=m)
    if r.returncode != 0:
        _common.git("merge", "--abort", cwd=m)
        return False, "merge commit failed: " + _said((r.stdout + r.stderr))
    return True, "merged %s post by post (%d file(s) changed on both sides)" % (theirs, len(both))


def mirror_sync_now(m, db_path=None, branch=None, no_cards=None):
    """One sync of the board to origin/<branch>: sync-db + commit (when this machine has a board.db), push, and on a
    refused push a per-post merge and one more push. Never raises; returns {ok, pushed, why}. A web session while a
    local orchestrator holds the lease (CL82) never sends its cards (_dashboard, _trains): no_cards, found by itself."""
    branch = branch or K("BRANCH")
    if no_cards is None:
        try:
            no_cards = _platform_mod.caps(None, probe_local_board=False)["leader"] == "subordinate" and local_leader_active(m)
        except Exception:  # noqa: BLE001 - a lease that cannot be read never stops a sync
            no_cards = False
    ok, why = mirror_push_allowed()
    if not ok:
        return {"ok": True, "pushed": False, "why": "not pushed: " + why}
    try:
        if not os.path.exists(os.path.join(m, ".git")):
            # never made as a side effect: `kit.py init` (up, web takeover, a write with no server) makes it
            return {"ok": True, "pushed": False, "why": "no git copy here (%s): `python3 -I .kit/kit.py init` makes it" % m}
        db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
        with _artifact._sync_lock(m):
            if os.path.isfile(db):
                _config_sync.sync_db(m, db_path=db, at=_config_sync.zstamp(datetime.now(timezone.utc)), no_cards=bool(no_cards))
                _resume_cmd.commit(m, "kit mirror-sync %s" % _config_sync.zstamp(datetime.now(timezone.utc)), branch=branch)
            r = _common.git("push", "-q", "origin", "HEAD:" + branch, cwd=m)
            if r.returncode != 0:
                out = (r.stdout + r.stderr).strip()
                if not re.search(r"rejected|non-fast-forward|fetch first|stale info", out):
                    return {"ok": False, "pushed": False, "why": "push failed (retried at the next sync): " + out[-200:]}
                mok, mmsg = merge_mirror_per_post(m, branch)
                if not mok:
                    return {"ok": False, "pushed": False, "why": "push refused and the merge failed: " + mmsg}
                r = _common.git("push", "-q", "origin", "HEAD:" + branch, cwd=m)
                if r.returncode != 0:
                    return {"ok": False, "pushed": False, "why": "push refused after the merge (never forced): "
                                                                 + (r.stdout + r.stderr).strip()}
                return {"ok": True, "pushed": True, "why": mmsg + ", pushed"}
        return {"ok": True, "pushed": True, "why": "pushed to origin/%s" % branch}
    except (SystemExit, Exception) as e:  # noqa: BLE001 - a sync never breaks the tool that asked for it
        return {"ok": False, "pushed": False, "why": "%s" % (e,)}


def _ms_record(res, quiet=False):
    """Keep the result; say a failure once (the same cause again stays quiet until it clears)."""
    st = _ms_state()
    prev = st.get("last_error") or ""
    now = _steps._now_z()
    if res.get("ok"):
        st.update(last_ok_at=now, last_error="", pending=False)
        if res.get("pushed"):
            st["last_push_at"] = now
        line = ("board: in git again (%s)" % res["why"]) if prev else ""
    else:
        st.update(last_error=res.get("why") or "?", last_error_at=now, pending=True)
        line = "" if prev == st["last_error"] else "board: NOT in git yet, retried at the next sync: %s" % st["last_error"]
    _ms_save(st)
    if line and not quiet:
        print(line, file=sys.stderr)
    return line


def _ms_enabled():
    v = str(os.environ.get("KIT_MIRROR_SYNC") or "").strip().lower()
    if v in ("0", "off", "no", "false"):
        return ""
    if v in ("inline", "1", "on", "bg"):
        return "inline" if v == "inline" else "bg"
    if os.environ.get("KIT_TEST"):                 # a test run turns it on by name only (KIT_MIRROR_SYNC=inline)
        return ""
    import tempfile                                # a checkout under the temp folder (a test's project) never gets a
    if os.path.realpath(K("ROOT")).startswith(os.path.realpath(tempfile.gettempdir()) + os.sep):   # detached worker
        return ""                                  # that outlives it (CL52; lq1 and gc1 left one, 2026-12-12)
    if (_posts._kit_config().get("mirror") or {}).get("auto") is False:
        return ""
    return "bg"


def mirror_sync_soon(db_path=None):
    """After a board change: the git copy follows, in the background (a detached worker, debounced)."""
    mode = _ms_enabled()
    if not mode or db_path:
        return
    m = _config_sync.mirror_dir(argparse.Namespace(mirror=None))
    if mode == "inline":
        _ms_record(mirror_sync_now(m), quiet=True)
        return
    # nothing to sync here (no git copy, or this checkout may not push it): no worker at all, so none outlives a
    # short-lived checkout (a test's temp repo) and writes its lock there after it is gone
    if not os.path.exists(os.path.join(m, ".git")) or not mirror_push_allowed()[0]:
        return
    try:
        os.makedirs(_ms_dir(), exist_ok=True)
        open(os.path.join(_ms_dir(), "mirror-sync.pending"), "a").close()
        log = open(os.path.join(_ms_dir(), "mirror-sync.log"), "a")
        subprocess.Popen([sys.executable, "-I", os.path.abspath(K("__file__")), "mirror-sync", "--worker"], cwd=K("ROOT"),
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    except OSError:
        pass


def mirror_write(coll, doc_id, data, replace=False, m=None):
    """CL16: a write made where no board server runs (another computer, a web session without one): it goes to the git
    copy (board-mirror worktree), stamped updated_at, committed and pushed in the background; the board server imports
    it at its next start (`kit.py reconcile`: per post, the newer wins). -> {id, version, via} or {error}."""
    if coll not in ("posts", "comments") or not re.fullmatch(r"[A-Za-z0-9_.:@+~-]{1,200}", str(doc_id or "")):
        return {"error": "only posts and comments go to the git copy (%s/%s)" % (coll, doc_id)}
    ok, why = mirror_push_allowed()
    if not ok:
        return {"error": "no board server here, and its git copy is not this session's to write: " + why}
    m = m or _config_sync.mirror_dir(argparse.Namespace(mirror=None))
    if not os.path.exists(os.path.join(m, ".git")):
        msg = _artifact.init(m)
        if not os.path.exists(os.path.join(m, ".git")):
            return {"error": "no board server here and no git copy: " + msg}
    path = os.path.join(m, "board", coll, str(doc_id) + ".json")
    with _artifact._sync_lock(m):
        _common.git("merge", "-q", "--ff-only", "origin/" + K("BRANCH"), cwd=m)          # start from what the others pushed, if it can
        old = {}
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    old = json.load(fh)
            except (OSError, ValueError):
                old = {}
        doc = dict(data) if replace else dict(old, **data)
        if coll == "posts":
            doc = _config_sync.keep_owned(doc, old)        # BW1b: a set never removes a field another role wrote
        doc = {k: v for k, v in doc.items() if not (isinstance(v, dict) and v.get("__delete__") is True)}
        now = _steps._now_z()
        doc.setdefault("created_at", old.get("created_at") or now)
        doc["updated_at"] = now
        _config_sync.write_doc(path, doc)
        _resume_cmd.commit(m, "kit board (no board server here): %s %s/%s" % ("set" if replace else "update", coll, doc_id))
    _compact._GIT_COPY_CACHE.clear()
    mirror_sync_soon()
    return {"id": doc_id, "version": 0, "via": "git copy %s (no board server here: the board imports it at its next start)" % K("BRANCH")}


def mirror_sync_worker(m):
    """The one background worker: while a change waits, sync at most once per MIRROR_DEBOUNCE_S."""
    if fcntl is None:
        _ms_record(mirror_sync_now(m))
        return 0
    os.makedirs(_ms_dir(), exist_ok=True)
    fh = open(os.path.join(_ms_dir(), "mirror-sync.lock"), "a+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                   # the running worker sees the pending mark
    pend = os.path.join(_ms_dir(), "mirror-sync.pending")
    debounce = float(os.environ.get("KIT_MIRROR_SYNC_DEBOUNCE") or MIRROR_DEBOUNCE_S)
    try:
        for _ in range(100):
            if not os.path.exists(pend):
                break
            last = _utc(_ms_state().get("last_push_at") or "")
            if last:
                wait = debounce - (datetime.now(timezone.utc) - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ")
                                   .replace(tzinfo=timezone.utc)).total_seconds()
                if wait > 0:
                    time.sleep(min(wait, debounce))
            try:
                os.remove(pend)
            except OSError:
                pass
            res = mirror_sync_now(m)
            line = _ms_record(res, quiet=True)
            if line:
                print("%s %s" % (_steps._now_z(), line), flush=True)
            if not res.get("ok"):
                break                              # retried at the next change or the final sync, said once
    finally:
        fh.close()
    if os.path.exists(pend) and not getattr(mirror_sync_worker, "_again", False):
        # CR-cl16: a change marked while this worker was finishing (its own worker found the lock taken): once more
        mirror_sync_worker._again = True
        return mirror_sync_worker(m)
    return 0


def _git_board_docs(repo, ref):
    """{(coll, id): (data, commit time)} of posts, comments and seen at ref, read from git objects only."""
    import io
    import tarfile
    arc = _common.git("archive", "--format=tar", ref, "board", cwd=repo, timeout=180, text=False)
    docs = {}
    if arc.returncode != 0 or not arc.stdout:
        return docs
    with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:*") as tf:
        for mem in tf.getmembers():
            parts = _config_sync.tar_name(mem.name).split("/")
            if not mem.isfile() or len(parts) != 3 or parts[1] not in ("posts", "comments", "seen") or not parts[2].endswith(".json"):
                continue
            try:
                data = json.loads(tf.extractfile(mem).read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError, AttributeError):
                continue
            if isinstance(data, dict):
                docs[(parts[1], parts[2][:-5])] = [data, ""]
    # when each file last changed in git: the first time `git log` (newest first) names it
    log = _common.git("log", "--format=@%cI", "--name-only", ref, "--", "board/posts",
                      "board/comments", "board/seen", cwd=repo, timeout=180).stdout
    when = ""
    for line in log.splitlines():
        if line.startswith("@"):
            when = _utc(line[1:])
            continue
        parts = line.strip().split("/")
        if len(parts) == 3 and parts[2].endswith(".json"):
            k = (parts[1], parts[2][:-5])
            if k in docs and not docs[k][1]:
                docs[k][1] = when
    return {k: (v[0], v[1]) for k, v in docs.items()}


_utc = _common.utc


def reconcile(m, url=None, token=None, branch=None, db_path=None, push=True):
    """The board here against its git copy (origin/<branch>), document by document; the more recent copy wins.

    Run by the terminal keyword (`up`) before the orchestrator opens, and by web_takeover.py: work saved to git
    elsewhere (a web session during a usage limit, another computer) comes back here, and what only this board has
    stays and goes to git. A post or comment in git only is added here; one in both, different, is taken from git
    when git's copy is newer by the document's own updated_at (BD1: never by a commit's or a write's time; a copy
    with none is the older); on a tie, git's unless this board changed it since its last sync. Read marks are
    merged. Nothing is deleted. Then the git copy is brought up to date and pushed."""
    import sqlite3
    url = _config_sync._resolve_board_url(url)
    token = _config_sync._resolve_board_token(token)
    branch = branch or K("BRANCH")
    repo = m if os.path.isdir(os.path.join(m, ".git")) or os.path.isfile(os.path.join(m, ".git")) else K("ROOT")
    remote_ref = "refs/remotes/origin/" + branch
    local_ref = "refs/heads/" + branch
    _common.git("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (branch, remote_ref), cwd=repo)
    has_remote = _common.git("rev-parse", "--verify", "--quiet", remote_ref, cwd=repo).returncode == 0
    has_local = _common.git("rev-parse", "--verify", "--quiet", local_ref, cwd=repo).returncode == 0
    if not has_remote and not has_local:
        return {"status": "no git copy (origin/%s)" % branch, "from_git": 0, "added": 0, "kept_here": 0}
    remote_head = _config_sync._git_checked(repo, "rev-parse", remote_ref).strip() if has_remote else ""
    local_head = _config_sync._git_checked(repo, "rev-parse", local_ref).strip() if has_local else ""
    head = remote_head or local_head
    # CL44 (item 7): read the newest of BOTH origin/<branch> and local <branch>, never origin alone, so unpushed
    # commits on the local mirror branch are preserved and brought onto the board instead of being overwritten.
    remote = _git_board_docs(repo, remote_ref) if has_remote else {}
    if has_local and local_head != remote_head:
        for k, (ldata, lgt) in _git_board_docs(repo, local_ref).items():
            if k not in remote:
                remote[k] = (ldata, lgt)
            elif k[0] == "seen":
                remote[k] = (_config_sync.merge_board_seen(remote[k][0], ldata), max(remote[k][1], lgt))
            elif _config_sync.newer_doc(ldata, remote[k][0]) > 0:         # BD1: the newer copy, never the newer commit
                remote[k] = (_config_sync.keep_owned(ldata, remote[k][0]) if k[0] == "posts" else ldata, lgt)
            elif k[0] == "posts":                                          # BW1b: never a field of another role lost
                remote[k] = (_config_sync.keep_owned(remote[k][0], ldata), remote[k][1])
        if not has_remote or _common.git("merge-base", "--is-ancestor", remote_ref, local_ref, cwd=repo).returncode == 0:
            head = local_head
    db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
    mine = None                       # BD1: what this board changed since its last sync (a tie stays here only then)
    if os.path.isfile(db):
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            row = conn.execute("SELECT value FROM kit_meta WHERE key='db_id'").fetchone()
        except sqlite3.Error:
            row = None
        try:
            since = int((_config_sync.read_state(m).get("db_seqs") or {}).get(row[0] if row else "") or 0) if repo == m else 0
            mine = _config_sync.changed_here(conn, since)
        finally:
            conn.close()
    writes, cards, n_git, n_add, n_here = [], [], 0, 0, 0
    for (kind, key), (data, gt) in sorted(remote.items()):
        if kind == "seen":
            coll, doc_id = "data/users/" + key, "board-seen"
        else:
            coll, doc_id = kind, key
        api = "doc/" + "/".join(urllib.parse.quote(x, safe="") for x in coll.split("/") + [doc_id])
        d = _config_sync._board_request(url, api, token=token)
        local = d["data"] if d.get("exists") else None
        if kind == "seen":
            new = _config_sync.merge_board_seen(local, data)
            if new != local:
                writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": new, "if_version": d["version"]})
            continue
        if kind == "posts" and key in _config_sync.DERIVED_CARDS:
            # BD2/V1: a card the board server rebuilds on every post write is never a divergence: git's copy goes
            # in only as receive takes it (newer, never placeholder rows), after the posts and unpinned
            if local != data and _config_sync._card_arrives(data, local):
                cards.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": data})
            continue
        if local == data or (kind == "posts" and _config_sync._bare_post(local) == _config_sync._bare_post(data)):
            continue                  # V1: the owner fields the server derives on each post are not the record
        order = _config_sync.newer_doc(data, local) if local is not None else 1
        if local is None:
            n_add += 1
        elif order > 0 or (order == 0 and mine is not None and (kind, key) not in mine):
            n_git += 1
            if kind == "posts":
                data = _config_sync.keep_owned(data, local)     # BW1b: a field another role wrote here stays
        else:
            n_here += 1
            kept = _config_sync.keep_owned(local, data) if kind == "posts" else local
            if kept is local:
                continue
            data = kept                # BW1b: this copy stays, with the fields of another role only git holds
        writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": data, "if_version": d["version"]})
        if local is None:
            writes[-1]["new_here"] = True
    _artifact._mark_elsewhere(writes)
    for w in writes:
        w.pop("new_here", None)
    writes.extend(cards)
    # one document at a time: a write can touch another (a step post updates the trains card), so each is pinned to
    # the version read just before it; one that moved meanwhile is read again once
    for w in writes:
        for attempt in (1, 2):
            try:
                _config_sync._board_request(url, "db/batch", {"writes": [w], "sync": True}, token=token, actor=_config_sync.SYNC_LABEL)
                break
            except urllib.error.HTTPError as e:
                if e.code != 409 or attempt == 2:
                    raise _config_sync.Conflict("The board kept changing under %s/%s; run it again." % (w["collection"], w["doc_id"])) from e
                api = "doc/" + "/".join(urllib.parse.quote(x, safe="") for x in w["collection"].split("/") + [w["doc_id"]])
                cur = _config_sync._board_request(url, api, token=token)
                if w["collection"].startswith("data/users/"):
                    w["data"] = _config_sync.merge_board_seen(cur.get("data") if cur.get("exists") else None, w["data"])
                w["if_version"] = cur["version"]
    receipt_key = "mirror-" + branch.encode("utf-8").hex()
    rc = _config_sync._board_request(url, "doc/kit-receipts/" + receipt_key, token=token)
    _config_sync._board_request(url, "db/batch", {"writes": [{"op": "set", "collection": "kit-receipts", "doc_id": receipt_key,
                                                 "data": {"sha": head}, "if_version": rc.get("version", 0)}]}, token=token)
    pushed = ""
    if repo == m and push:
        # the git copy: origin's history first, then this board in full on top (it now holds both sides)
        if _common.git("status", "--porcelain", "board", cwd=m).stdout.strip():
            _resume_cmd.commit(m, "kit reconcile: this board before taking origin", branch=branch)
        merge_mirror_per_post(m, branch)       # CL16: post by post, the newer wins (was -X ours: git's newer lost)
        if os.path.isfile(db):
            _config_sync.sync_db(m, db_path=db, at=_config_sync.zstamp(datetime.now(timezone.utc)), full=True)
            if _common.git("status", "--porcelain", "board", cwd=m).stdout.strip():
                _resume_cmd.commit(m, "kit reconcile: local and git, the newer copy of each post", branch=branch)
        r = _common.git("push", "-q", "origin", "HEAD:" + branch, cwd=m)
        pushed = "pushed" if r.returncode == 0 else "push refused: " + _said((r.stdout + r.stderr))
    return {"status": "reconciled with origin/%s" % branch, "from_git": n_git, "added": n_add, "kept_here": n_here,
            "git": pushed or "git copy not updated here"}


# ---------------------------------------------------------------- Platform detection & rules table (R5)
# One answer to "where does this session run" (_platform()), never inferred from .kit/config.json (a config naming an
# Artifact, cli or runtime says what exists or was installed, not where this session runs). Every rule that differs by
# platform declares a row in PLATFORM_RULES and reads it via _rule(name, platform); tests/test_platform_matrix.py
# checks resume, done, launch and step new under all five platforms against this table and refuses un-rowed checks.
from kitcore import platform as _platform_mod  # noqa: E402
from kitcore import posts as _posts
from kitcore import steps as _steps

PLATFORMS = _platform_mod.PLATFORMS
_PLATFORM_ALIASES = _platform_mod._PLATFORM_ALIASES
CAPABILITY_AXES = _platform_mod.CAPABILITY_AXES
PLATFORM_PROFILES = _platform_mod.PLATFORM_PROFILES
_cap_row = _platform_mod._cap_row
_real_project_mode = _platform_mod._real_project_mode
_OWNER_PAGE = _platform_mod._OWNER_PAGE
_OWNER_ASK = _platform_mod._OWNER_ASK
PLATFORM_RULES = _platform_mod.PLATFORM_RULES
_norm_platform = _platform_mod.norm_platform
_truthy_env = _platform_mod._truthy_env
_ancestor = _platform_mod.ancestor
_platform_mod.register_ancestor_getter(lambda: _ancestor)
_CLOUD_ENV_FLAGS = _platform_mod._CLOUD_ENV_FLAGS
_CLOUD_ENV_IDS = _platform_mod._CLOUD_ENV_IDS
_CLOUD_PATH_MARKS = _platform_mod._CLOUD_PATH_MARKS
_single_branch_clone = _platform_mod._single_branch_clone
_probe_host = _platform_mod.probe_host
_runtime_label = _platform_mod.runtime_label
_platform_for = _platform_mod.platform_for
_platform = _platform_mod.detect
_capabilities = _platform_mod.caps
_rule = _platform_mod.rule


# ---------------------------------------------------------------- Artifact mode (a claude.ai Artifact board)
# The board lives in the Artifact's database, which only the Artifact's data tool reaches. The kit's scripts (board_cli,
# `kit.py step`, the task-train hook, kit_cards, resume and every lookup) keep working against a LOCAL copy of the
# board (the local board server), and two commands carry it across in as few tool calls as possible:
#   artifact read      -> the filtered reads (to files) a session starts from, then those files into the local copy
#   artifact post <id> -> this session's own post as one pinned Artifact data update (CL91: no sync layer)
# A write to a document that already exists needs its version: the PostToolUse hook keeps the one each reply names
# (.kit/run/artifact/seen.json); a refused write re-reads that one document.
ART_COLLS = ("posts", "comments", "owner")      # owner: the page's seals on his comments (A1a)


def _art_dir():
    return os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(K("ROOT"), ".kit", "run", "artifact")


LEADER_FILE = "board/leader.json"
# measured: 2026-12-04, the board's events come p90 10.7 minutes apart, the longest gap 158 minutes (measure_limits.py board_gaps): a
# leader with no sign for 60 minutes (about 6 p90 gaps) has stopped
LEADER_TTL_MIN = 60
LOCAL_RUNNERS = ("agy", "claude-cli", "cli", "local", "computer")
_OVERLAP_FILE_RE = re.compile(r"(?<![A-Za-z0-9_./-])\.?(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)+[A-Za-z0-9_.-]+\.(?:py|js|ts|tsx|jsx|md|json|html|css|sh|yml|yaml|toml)\b")


def _step_file_set(p):
    """Best-effort set of repo files a step post declares or names in its task/subtasks/artifacts."""
    out = set()
    if not isinstance(p, dict):
        return out

    def keep(f):
        s = str(f).split(" §")[0].strip("` ")
        s = s[2:] if s.startswith("./") else s     # CL82: never lstrip("./"), which made `.kit/kit.py` `kit/kit.py`
        if s:
            out.add(s)
    for f in _posts._as_list(p.get("files")) + _posts._as_list(p.get("artifacts")):
        keep(f)
    for st in _posts._as_list(p.get("subtasks")):
        if isinstance(st, dict):
            for f in _posts._as_list(st.get("files")):
                keep(f)
    for fld in ("task", "body", "differs"):
        for m in _OVERLAP_FILE_RE.findall(str(p.get(fld) or "")):
            keep(m)
    return out


def _kit_copy_key(f):
    """CL82: one key for a kit file and its installed copy (scripts/kit.py = .kit/kit.py, kit/hooks/x = .kit/hooks/x,
    kit/board/x = .kit/x), so a step naming one overlaps a step naming the other."""
    for pre in (".kit/", "scripts/", "kit/board/", "kit/"):
        if f.startswith(pre):
            return "kit:" + f[len(pre):]
    return f


def _step_file_overlap(a, b):
    keys_b = {_kit_copy_key(f) for f in _step_file_set(b)}
    return sorted(f for f in _step_file_set(a) if _kit_copy_key(f) in keys_b)


def _leader_ttl():
    try:
        return max(5, int((_posts._kit_config().get("kit") or {}).get("leader_ttl_min") or LEADER_TTL_MIN))
    except (TypeError, ValueError):
        return LEADER_TTL_MIN


def read_leader(m=None, fetch=False, now=None):
    """Read board/leader.json from the local mirror worktree or origin/board-mirror (CL82: the file only, no
    environment switch: a test or a session sees the lease the board has).
    Returns {leader, active, stale, age_min, ttl_minutes, ...}."""
    ttl = _leader_ttl()
    m = m or _form._mirror_path()
    data = None
    if fetch and os.path.isdir(os.path.join(m, ".git")):
        _common.git("fetch", "-q", "origin", K("BRANCH"), cwd=m or K("ROOT"), timeout=60)
    fp = os.path.join(m, LEADER_FILE)
    if os.path.isfile(fp):
        data = _read_json(fp)
    if not isinstance(data, dict):
        if fetch:
            _common.git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (K("BRANCH"), K("BRANCH")), timeout=60, cwd=K("ROOT"))
        for ref in ("origin/" + K("BRANCH"), K("BRANCH")):
            r = _common.git("show", "%s:%s" % (ref, LEADER_FILE), cwd=K("ROOT"))
            if r.returncode == 0 and r.stdout.strip():
                try:
                    data = json.loads(r.stdout)
                    break
                except ValueError:
                    pass
    if not isinstance(data, dict):
        return {"leader": "none", "active": False, "stale": False, "age_min": None, "ttl_minutes": ttl}
    out = dict(data)
    eff_ttl = int(out.get("ttl_minutes") or ttl)
    out["ttl_minutes"] = eff_ttl
    hb = _form._iso_utc(out.get("heartbeat") or out.get("started_at"))
    cur = now or datetime.now(timezone.utc)
    age = ((cur - hb).total_seconds() / 60.0) if hb else None
    out["age_min"] = round(age, 1) if age is not None else None
    is_local = str(out.get("leader") or "").lower() == "local"
    out["active"] = bool(is_local and age is not None and age <= eff_ttl)
    out["stale"] = bool(is_local and not out["active"])
    return out


def local_leader_active(m=None, fetch=False, now=None):
    """True when a local (computer/CLI/agy) orchestrator currently holds a fresh leader lease."""
    return bool(read_leader(m=m, fetch=fetch, now=now).get("active"))


def _leader_commit_on_remote(m, doc, message):
    """CL82: a refused lease push: the lease is written on top of origin/<branch> with ONLY board/leader.json changed
    (a commit made from the remote's own tree), never a merge of this copy's posts (42ea6682 settled them with
    `git pull -X ours`, so a post the web session had pushed lost to this copy's older one). (pushed, why)."""
    import tempfile
    rref = "refs/remotes/origin/" + K("BRANCH")
    f = _common.git("fetch", "-q", "origin", "+refs/heads/%s:%s" % (K("BRANCH"), rref), cwd=m or K("ROOT"), timeout=120)
    if f.returncode != 0:
        return False, "fetch: " + _said((f.stderr or f.stdout))
    blob = _common.git("hash-object", "-w", "--stdin", cwd=m, timeout=None,
                       input=json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    if blob.returncode != 0:
        return False, "hash-object: " + blob.stderr.strip()
    fd, idx = tempfile.mkstemp(prefix="kit-leader-idx-")
    os.close(fd)
    os.unlink(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx, GIT_AUTHOR_NAME="board kit", GIT_AUTHOR_EMAIL="kit@localhost",
               GIT_COMMITTER_NAME="board kit", GIT_COMMITTER_EMAIL="kit@localhost")
    try:
        def g(*a, inp=None):
            return _common.git(*a, cwd=m, timeout=None, env=env, input=inp)
        for step in (("read-tree", rref), ("update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob.stdout.strip(), LEADER_FILE))):
            r = g(*step)
            if r.returncode != 0:
                return False, "%s: %s" % (step[0], r.stderr.strip())
        tree = g("write-tree")
        if tree.returncode != 0:
            return False, "write-tree: " + tree.stderr.strip()
        c = g("commit-tree", tree.stdout.strip(), "-p", rref, "-m", message)
        if c.returncode != 0:
            return False, "commit-tree: " + c.stderr.strip()
        p = _common.git("push", "-q", "origin", "%s:refs/heads/%s" % (c.stdout.strip(), K("BRANCH")), cwd=m or K("ROOT"), timeout=120)
        return p.returncode == 0, (p.stderr or p.stdout).strip()
    finally:
        if os.path.exists(idx):
            os.unlink(idx)


def _may_write_mirror(m=None):
    """False when there is no board git copy at m (nothing to hold a lease), or in a test run whose guard refuses it (a
    resume in a test never writes the real lease)."""
    m = m or _form._mirror_path()
    if not os.path.isdir(m):
        return False
    if not K("_TEST_GUARD"):
        return True
    try:
        K("_TEST_GUARD").check_path(m, "to a board's git copy")
        return True
    except BaseException:
        return False


def _write_leader_doc(m, doc, message, push=True):
    m = m or _form._mirror_path()
    if K("_TEST_GUARD"):
        K("_TEST_GUARD").check_path(m, "to a board's git copy")
    os.makedirs(os.path.join(m, "board"), exist_ok=True)
    _config_sync.write_doc(os.path.join(m, LEADER_FILE), doc)
    pushed, why = False, ""
    if os.path.exists(os.path.join(m, ".git")):
        _common.git("add", LEADER_FILE, cwd=m)
        _common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "-m", message, cwd=m)
        if push:
            r = _common.git("push", "-q", "origin", "HEAD:%s" % K("BRANCH"), cwd=m or K("ROOT"), timeout=120)
            pushed = r.returncode == 0
            why = (r.stderr or r.stdout).strip()
            for _ in range(3):                           # CL82: refused (the remote moved): only leader.json, on top of it
                if pushed:
                    break
                pushed, why = _leader_commit_on_remote(m, doc, message)
    LEADER_PUSH_WHY[0] = "" if pushed else why
    return pushed


LEADER_PUSH_WHY = [""]


def leader_claim(m=None, session_id=None, active_parts=None, push=True, platform=None):
    """A local orchestrator claims or renews precedence (board/leader.json on board-mirror). CL82: only where
    PLATFORM_RULES['leader_role'] is "local" (CLI and agy): a web session asking gets ok False and the file untouched."""
    import socket
    pl = _platform(platform)
    if _platform_mod.caps(pl, probe_local_board=False)["leader"] != "local":
        return {"ok": False, "active": False, "pushed": False,
                "error": "leader claim refused: this session runs on %s, whose leader_role is %r, not \"local\": only a "
                         "computer's orchestrator (CLI or agy) leads the board" % (pl, _platform_mod.caps(pl, probe_local_board=False)["leader"])}
    prev = read_leader(m=m)
    now_s = _steps._now_z()
    doc = {
        "leader": "local",
        "platform": pl,
        "device": socket.gethostname(),
        "session_id": str(session_id or _sessions.whoami() or prev.get("session_id") or ""),
        "started_at": prev.get("started_at") if prev.get("active") else now_s,
        "heartbeat": now_s,
        "ttl_minutes": _leader_ttl(),
        "artifact_sync_due": False,
    }
    if prev.get("active"):                           # a renewal: the same lease period keeps its last Artifact sync
        doc.update({k: prev[k] for k in ("synced_for", "artifact_synced_at") if prev.get(k)})
    if active_parts is not None:
        doc["active_parts"] = int(active_parts)
    pushed = _write_leader_doc(m, doc, "leader: local %s (%s) active" % (doc["platform"], doc["device"]), push=push)
    return dict(doc, ok=True, active=True, pushed=pushed, push_error=LEADER_PUSH_WHY[0] if push else "")


def leader_release(m=None, push=True, mine=None):
    """The local orchestrator signs out (end_session, or its stop with no local part running): the lease is released
    and the Artifact sync marked due. `mine`: release only a lease this session holds (None: whoever holds it)."""
    prev = read_leader(m=m)
    if mine is not None and (str(prev.get("leader") or "") != "local" or str(prev.get("session_id") or "") != str(mine)):
        return dict(prev, ok=True, released=False, pushed=False,
                    note="not released: the lease is %s's, not this session's" % (prev.get("session_id") or "nobody"))
    now_s = _steps._now_z()
    doc = {
        "leader": "none",
        "released_at": now_s,
        "artifact_sync_due": True,
        "last_leader": {k: prev.get(k) for k in ("platform", "device", "session_id", "started_at") if prev.get(k)},
    }
    pushed = _write_leader_doc(m, doc, "leader: local released (artifact sync due)", push=push)
    return dict(doc, ok=True, released=True, active=False, pushed=pushed, push_error=LEADER_PUSH_WHY[0] if push else "")


def local_parts_running(posts):
    """CL82: the board's running steps whose runner is local (a computer's part): [(post id, runner)]."""
    out = []
    for pid, p in (posts or {}).items():
        if not isinstance(p, dict) or p.get("removed") or str(pid).startswith("_"):
            continue
        if _state.post_state(p) == "running" and str(p.get("runner") or "").strip().lower() in LOCAL_RUNNERS:
            out.append((pid, str(p.get("runner")).strip().lower()))
    return sorted(out)


def _leader_posts(m=None, posts=None):
    if posts is not None:
        return posts
    try:
        got = _steps._all_posts()
    except Exception:  # noqa: BLE001 - the mirror's files below
        got = {}
    if not got:
        got = _compact._load_board_docs(m or _form._mirror_path())[0] or {}
    return got


def artifact_sync_state(m=None, posts=None, now=None):
    """CL82, the owner's rule: "the artifact is updated only when no more parts are running or the CLI orchestrator
    signs out". {due, paused, why, sig, leader, local_running}: `due` once per occasion (the sign-out, or each time
    the local parts have all ended since the last sync: `sig` is what `leader synced` records), `paused` while a fresh
    lease leads and a local part runs."""
    ldr = read_leader(m=m, now=now)
    posts = _leader_posts(m, posts)
    running = local_parts_running(posts)
    st = {"due": False, "paused": False, "why": "", "sig": "", "leader": ldr, "local_running": running}
    if ldr.get("active"):
        if running:
            st.update(paused=True, why="%d local part%s run%s (%s)" % (
                len(running), "" if len(running) == 1 else "s", "s" if len(running) == 1 else "",
                ", ".join(p for p, _ in running[:4])))
            return st
        last = max([str(p.get("updated_at") or "") for p in posts.values() if isinstance(p, dict)
                    and str(p.get("runner") or "").strip().lower() in LOCAL_RUNNERS] or [""])
        sig = "idle:%s:%s" % (ldr.get("started_at") or "", last)
        st["sig"] = sig
        if str(ldr.get("synced_for") or "") != sig:
            st.update(due=True, why="no local part runs (the local orchestrator still leads)")
        return st
    if ldr.get("artifact_sync_due"):
        st.update(due=True, sig="released:%s" % (ldr.get("released_at") or ""),
                  why="the local orchestrator signed out at %s" % (ldr.get("released_at") or "?"))
    return st


def leader_synced(m=None, sig="", push=True):
    """CL82: the web session reconciled the Artifact: the flag is cleared (artifact_sync_due False) and the occasion
    recorded (synced_for), so the next start does not reconcile again for it."""
    prev = read_leader(m=m)
    doc = {k: v for k, v in prev.items() if k not in ("active", "stale", "age_min")}
    doc.update(artifact_sync_due=False, artifact_synced_at=_steps._now_z(), synced_for=sig)
    pushed = _write_leader_doc(m, doc, "leader: Artifact synced (%s)" % (sig or "?"), push=push)
    return dict(doc, ok=True, pushed=pushed, push_error=LEADER_PUSH_WHY[0] if push else "")


# signal: the lease is LEADER_TTL_MIN long; renewing it once it is 10 minutes old keeps it fresh with one write in six
# of the lease's minutes
def leader_turn(m=None, posts=None, session=None, push=True, renew_after_min=10, platform=None):
    """CL82, the orchestrator's stop: a local part runs -> the lease is renewed (when older than renew_after_min, so a
    turn does not push each time); none runs -> released (the owner's "no more parts are running"). Only the lease
    this session holds; nothing on a platform whose leader_role is not "local"."""
    pl = _platform(platform)
    if _platform_mod.caps(pl, probe_local_board=False)["leader"] != "local":
        return {"ok": True, "action": "none", "note": "leader_role is %r here" % _platform_mod.caps(pl, probe_local_board=False)["leader"]}
    me = str(session or _sessions.whoami() or "")
    ldr = read_leader(m=m)
    if str(ldr.get("leader") or "") != "local" or (me and str(ldr.get("session_id") or "") != me):
        return {"ok": True, "action": "none", "note": "the lease is not this session's"}
    running = local_parts_running(_leader_posts(m, posts))
    if running:
        if ldr.get("active") and (ldr.get("age_min") or 0) < renew_after_min:
            return {"ok": True, "action": "kept", "note": "renewed %sm ago" % ldr.get("age_min")}
        return dict(leader_claim(m, session_id=me, active_parts=len(running), push=push, platform=pl), action="renewed")
    return dict(leader_release(m, push=push), action="released")


def artifact_scope_refusal():
    """P1.4 Case 6: the Artifact scope refusal `artifact_here` would raise, as text ("" when there is none)."""
    try:
        artifact_here()
    except ValueError as e:
        return str(e)
    return ""


def artifact_here():
    """CL51 / R5 / Local-leader precedence: the Artifact is Claude Code web's alone (PLATFORM_RULES['artifact_steps']),
    AND is paused while a local orchestrator leads and a local part runs (CL82, the owner's "updated only when no more
    parts are running or the CLI orchestrator signs out"). $KIT_FORCE_ARTIFACT=1 overrides for explicit handoff sync."""
    if not _platform_mod.has("board_io", "artifact_mcp"):
        return None
    if os.environ.get("KIT_FORCE_ARTIFACT") != "1" and artifact_sync_state()["paused"]:
        return None
    return attached_board()


_repo_slug = _board_store._repo_slug
scope = _board_store.scope
check_write_scope = _board_store.check_write_scope
attached_board = _board_store.attached_board
_art_prefix = _board_store.art_prefix
_art_key = _board_store.art_key
artifact_url = _board_store.artifact_url
local_board_url = _board_store.local_board_url


def _base_path(coll, did):
    return os.path.join(_art_dir(), "base", coll, did + ".json")


_read_json = _common.read_json


