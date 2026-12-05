#!/usr/bin/env python3
"""kit: a git copy of the board (kit version in anlonlt/board; origin anlonlt/harmonize scripts/kit.py; names in --config)

kit: a git copy of the board, and the lookups agents ask of it (part BD9, the kit's first step; docs/WORKFLOW-KIT.md).

The copy lives in a worktree of the branch `board-mirror`, NEVER on `main` (review CR-WF1: 2.5 MB and a commit per
sync would land in every session's merge). Default place: `../board-mirror` next to the repository (`--mirror` or
$KIT_MIRROR to change). Layout: board/posts/<id>.json, board/comments/<id>.json (the fields as the board stores them,
keys sorted), board/sync.json (the cursor and a log of syncs).

    python3 -I scripts/kit.py init                      # the worktree (from origin/board-mirror, else a new orphan branch)
    python3 -I scripts/kit.py sync DIR --at ISO [--full] [--commit]
    python3 -I scripts/kit.py sync-db [--db PATH] [--at ISO] [--full] [--commit]
    python3 -I scripts/kit.py receive [--board-url URL] [--token TOK] [--branch B]
    python3 -I scripts/kit.py publish [--board-url URL] [--token TOK] [--branch B] [--db PATH] [--at ISO]
    python3 -I scripts/kit.py diff DUMP [--window ISO ISO]
    python3 -I scripts/kit.py post <id> [--head N]
    python3 -I scripts/kit.py open [--since ISO]
    python3 -I scripts/kit.py since <ISO>
    python3 -I scripts/kit.py session <post>
    python3 -I scripts/kit.py reads [--at ISO]         # prints the board reads one sync needs
    python3 -I scripts/kit.py welcome [--runtime agy|claude-cli|claude|arena|generic] [--post]

STATE SEMANTICS:
- Comment `read` / `read_at` represents "delivered/read by the watching agent (e.g. agy clerk)", independent of the
  owner's `board-seen` UI dots. Non-watching runtimes (e.g. embedded preview / Arena) leave `delivered: false` until
  a watching runtime or manual `receive` processes them.
- Owner seen-state (`data/users/owner/board-seen`) is exported to `board/seen/owner.json` by `sync-db` and reconciled
  by `receive` using monotonic max-timestamp deep-merge so two devices/runtimes never lose read state.

THE SYNC (one way, board -> git). DIR holds what ArtifactData reads saved with `out_dir` (DIR/posts/*.json,
DIR/comments/*.json). `kit reads` prints them: every post (`list`, posts carry no reliable update stamp: 12 of 173), and
the comments whose created_at, read_at, delivered_at, arrived_at or updated_at is within the last hour before the
previous sync (the overlap: a session's typed stamp can lag the truth by minutes, CR-WF1 found one 4 min before the
comment it answers; his read marks come within 1.5 min of his comment, measured on 1,286 comments 2026-11-20).
The `version` of a document is not in the saved files and cannot be filtered on, so changes are found by those
stamps, not by version. Not found by a sync: a field written later WITHOUT a stamp more than an hour after the last
stamp (`became_post`, a `read` flip without read_at, the 7 such are from 11-12), and a deleted comment. The gate
(`kit diff` against a full dump) is what says whether that matters.
`sync --at` is the time taken BEFORE the reads (the next cursor); `--full` means DIR is a full dump (comments not
in it are removed). Posts are always replaced in full.

`kit diff DUMP` compares the copy with a full dump, every field of every post and comment, and exits 1 on any
difference. `--window A B` (the minutes the two reads spanned) names a difference whose document carries a stamp
inside it a race (it was written between the reads), counted apart; it still exits 1.

`kit open` counts as scripts/answer-delay.py does (its is_his / is_answer): his comment with words, answered by a
session comment with `reply_to` his doc_id or thread id, else one on the same post from his minute. One fix: an
answer without reply_to does not answer his comment that has no thread_id (answer-delay lets it: 1 of 398).
"""
import argparse
import re
import glob
import fnmatch
import importlib.util
import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
try:
    import fcntl
except ImportError:
    fcntl = None

def _test_guard():
    """CL48: in a test run (KIT_TEST set) a write to a board, a mirror or a remote outside a temp folder is refused
    (kit/test_guard.py, every git command checked first); None outside a test run."""
    if not os.environ.get("KIT_TEST"):
        return None
    if sys.modules.get("kit_test_guard"):
        return sys.modules["kit_test_guard"]
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    for f in [os.path.join(d, "test_guard.py") for d in (here, os.path.join(here, "..", "kit"), os.path.join(here, ".."))] + \
            [os.environ.get("KIT_TEST_GUARD") or ""]:     # a test's hand-made copy of a few scripts: the runner's
        if f and os.path.isfile(f):
            spec = importlib.util.spec_from_file_location("kit_test_guard", f)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["kit_test_guard"] = mod
            spec.loader.exec_module(mod)
            mod.install()
            return mod
    raise SystemExit("KIT_TEST: REFUSED: test_guard.py is not next to %s: a test run writes nothing without it" % __file__)


_TEST_GUARD = _test_guard()


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = {}
BRANCH = "board-mirror"
STAMPS = ("created_at", "read_at", "delivered_at", "arrived_at", "updated_at")
OVERLAP = timedelta(hours=1)


def configure(path):
    """--config config/<project>.json: the mirror's branch, path, overlap and the stamps a sync reads by."""
    global CONFIG, BRANCH, STAMPS, OVERLAP
    with open(path, encoding="utf-8") as fh:
        CONFIG = json.load(fh)
    f, mi = CONFIG.get("fields", {}), CONFIG.get("mirror", {})
    BRANCH = mi.get("branch", BRANCH)
    STAMPS = tuple([f.get("created", "created_at")] + list(f.get("later_stamps", STAMPS[1:])))
    # signal: a post is kept by its updated_at (the newer wins); the 1 h overlap only re-reads the last hour of stamps
    # so a clock skew between machines loses nothing
    OVERLAP = timedelta(hours=mi.get("overlap_hours", 1))


def mirror_dir(a):
    mp = CONFIG.get("mirror", {}).get("path")
    return a.mirror or os.environ.get("KIT_MIRROR") or (os.path.join(ROOT, mp) if mp else os.path.join(os.path.dirname(ROOT), "board-mirror"))


NAMED_DB = None     # CR-cl16: `--db X` makes X the whole board for that command (no git copy, no worktree)


def board_docs(m, coll):
    """A collection of the board's git copy, or, with no git copy (an Artifact board's local copy), of the local board."""
    if NAMED_DB:
        posts, comments = _load_board_docs(m, db_path=NAMED_DB)
        return posts if coll == "posts" else comments
    if os.path.isdir(os.path.join(m, "board", coll)):
        return load_dir(m + "/board", coll)
    posts, comments = _load_board_docs(m)
    return posts if coll == "posts" else comments


def load_dir(d, coll):
    out = {}
    for f in glob.glob(os.path.join(d, coll, "*.json")):
        with open(f, encoding="utf-8") as fh:
            out[os.path.basename(f)[:-5]] = json.load(fh)
    return out


def write_doc(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")


def iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")[:19]).replace(tzinfo=timezone.utc)


def zstamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def read_state(m):
    p = os.path.join(m, "board", "sync.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {"cursor": None, "log": []}


# ---------------------------------------------------------------- sync
def sync(m, d, at, full=False):
    """Overlay DIR on the copy. Returns (posts written, posts removed, comments new, comments changed, comments removed)."""
    if _TEST_GUARD:     # CL48: a test run writes a board's git copy under a temp folder only
        _TEST_GUARD.check_path(m, "to a board's git copy")
    posts = load_dir(d, "posts")
    if not posts:
        raise SystemExit("kit sync: %s/posts is empty: the posts must be listed in full at every sync" % d)
    pdir, cdir = os.path.join(m, "board", "posts"), os.path.join(m, "board", "comments")
    old_p = load_dir(m + "/board", "posts")
    for i in old_p:
        if i not in posts:
            os.remove(os.path.join(pdir, i + ".json"))
    pw = 0
    for i, doc in posts.items():
        if old_p.get(i) != doc:
            write_doc(os.path.join(pdir, i + ".json"), doc)
            pw += 1
    comments = load_dir(d, "comments")
    old_c = load_dir(m + "/board", "comments")
    new = changed = removed = 0
    for i, doc in comments.items():
        if i not in old_c:
            new += 1
        elif old_c[i] != doc:
            changed += 1
        else:
            continue
        write_doc(os.path.join(cdir, i + ".json"), doc)
    if full:
        for i in old_c:
            if i not in comments:
                os.remove(os.path.join(cdir, i + ".json"))
                removed += 1
    st = read_state(m)
    st["cursor"] = at
    st["log"].append({"at": at, "full": full, "posts": len(posts), "posts_written": pw,
                      "posts_removed": sum(i not in posts for i in old_p), "comments_read": len(comments),
                      "new": new, "changed": changed, "removed": removed})
    write_doc(os.path.join(m, "board", "sync.json"), st)
    return pw, sum(i not in posts for i in old_p), new, changed, removed


def _export_seen_from_db(conn, m):
    """Export data/users/*/board-seen docs to board/seen/<user>.json (if changed)."""
    sdir = os.path.join(m, "board", "seen")
    old_s = load_dir(m + "/board", "seen") if os.path.isdir(sdir) else {}
    rows = conn.execute(
        "SELECT collection, data FROM docs WHERE doc_id='board-seen' AND collection LIKE 'data/users/%'"
    ).fetchall()
    written = 0
    for coll, raw in rows:
        user = coll[len("data/users/"):].strip("/")
        if not user or "/" in user:
            continue
        doc = json.loads(raw)
        if old_s.get(user) != doc:
            write_doc(os.path.join(sdir, user + ".json"), doc)
            written += 1
    return written


# measured: 2026-12-04, this repo's largest tracked file is 1.2 MB, p99 854 KB (692 files, git ls-files): a board blob
# up to 5 MiB goes to git with the mirror, a larger one stays on the board
def _export_blobs_to_mirror(db_path, m, max_bytes=5 * 1024 * 1024):
    """Copy local blobs (under max_bytes) and their .json metadata into <mirror>/board/blobs/."""
    src_dir = os.path.join(os.path.dirname(os.path.abspath(db_path)), "blobs")
    if not os.path.isdir(src_dir):
        return 0
    dst_dir = os.path.join(m, "board", "blobs")
    os.makedirs(dst_dir, exist_ok=True)
    copied = 0
    for fn in os.listdir(src_dir):
        if not re.fullmatch(r"[a-fA-F0-9]{16,64}", fn):
            continue
        sp = os.path.join(src_dir, fn)
        if not os.path.isfile(sp) or os.path.getsize(sp) > max_bytes:
            continue
        dp = os.path.join(dst_dir, fn)
        if not os.path.exists(dp) or os.path.getsize(dp) != os.path.getsize(sp):
            shutil.copy2(sp, dp)
            copied += 1
        meta_s = sp + ".json"
        if os.path.isfile(meta_s):
            shutil.copy2(meta_s, dp + ".json")
    return copied


# measured: CL16, sync.json had grown to 86 KB in git with every run kept; 100 runs is a few days of syncs
SYNC_LOG_KEEP = 100     # CL16: sync.json keeps its last 100 runs (it had grown to 86 KB in git)


def _db_identity(conn):
    """CL16: this board.db's own id (a random hex made once, kept in its kit_meta table): the key of its delta cursor."""
    import uuid
    conn.execute("CREATE TABLE IF NOT EXISTS kit_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    row = conn.execute("SELECT value FROM kit_meta WHERE key='db_id'").fetchone()
    if row:
        return row[0]
    conn.execute("INSERT OR IGNORE INTO kit_meta(key, value) VALUES ('db_id', ?)", (uuid.uuid4().hex,))
    conn.commit()
    return conn.execute("SELECT value FROM kit_meta WHERE key='db_id'").fetchone()[0]


def _doc_time(doc):
    """A document's last write time (updated_at, else created_at) as a comparable UTC string; '' when it has none."""
    if not isinstance(doc, dict):
        return ""
    return _utc(doc.get("updated_at") or doc.get("created_at") or "") or ""


SYNC_LABEL = "kit-sync"     # BD1: the actor label of a board write that only copies git in (seed, receive, reconcile)


def newer_doc(a, b):
    """BD1, the one order of two copies of a document: 1 when a is newer, -1 when b is, 0 for a tie. Newer means the
    document's own updated_at (else created_at); a copy with none is older than any copy with one. Never a commit's
    time nor a board's write time: a copy committed or seeded late is not a newer copy (QU1 wiped 2026-12-04)."""
    ta, tb = _doc_time(a), _doc_time(b)
    return (ta > tb) - (ta < tb)


def change_is_sync(actor):
    """BD1: a change in the board's log that only copied git in (actor label kit-sync): not a change made here."""
    m = re.search(r"\(([^()]*)\)$", str(actor or ""))
    return bool(m) and m.group(1) == SYNC_LABEL


def changed_here(conn, since_seq=0):
    """BD1: the (collection, doc_id) of posts and comments this board changed after since_seq (its seed or its last
    sync), from its changes log, leaving out what only copied git in (a seed, a receive, a reconcile). None when the
    log no longer reaches back that far (trimmed): then nothing can be told, and every document counts as changed."""
    try:
        low = conn.execute("SELECT COALESCE(MIN(seq), 0) FROM changes").fetchone()[0]
        if low and low > int(since_seq or 0) + 1:
            return None
        rows = conn.execute("SELECT collection, doc_id, actor FROM changes WHERE seq>? AND collection IN "
                            "('posts', 'comments')", (int(since_seq or 0),)).fetchall()
    except Exception:  # noqa: BLE001 - a board without a changes log: nothing can be told
        return None
    return {(c, d) for c, d, a in rows if not change_is_sync(a)}


def sync_db(m, db_path=None, at=None, full=False, with_blobs=False, no_cards=False):
    """Sync directly from the local SQLite board.db (O(delta) when changes log cursor exists, else full).
    no_cards=True skips generated cards (_dashboard, _trains) so subordinate web sessions never overwrite the
    local leader's cards."""
    if _TEST_GUARD:     # CL48: a test run writes a board's git copy under a temp folder only
        _TEST_GUARD.check_path(m, "to a board's git copy")
    import sqlite3
    import tempfile

    db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
    if not os.path.isfile(db):
        raise SystemExit("kit sync-db: %s does not exist" % db)
    now = at or zstamp(datetime.now(timezone.utc))
    st = read_state(m)
    conn = sqlite3.connect(db, timeout=5)
    try:
        # CL16: the delta cursor counts THIS board.db's changes, so it is kept per database (db_seqs[<its id>]).
        # It used to be one db_seq in sync.json, which travels in git: another machine's (or a web session's) higher
        # number made every delta here ask for seq > it and silently write nothing.
        db_id = _db_identity(conn)
        st.pop("db_seq", None)
        last_seq = int((st.get("db_seqs") or {}).get(db_id) or 0)
        latest_seq = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM changes").fetchone()[0]
        min_seq = conn.execute("SELECT COALESCE(MIN(seq), 0) FROM changes").fetchone()[0]
        can_delta = (not full) and bool(st.get("cursor")) and 0 < last_seq <= latest_seq and (min_seq == 0 or last_seq >= min_seq - 1)
        if not can_delta:
            # CL44 (item 7): a full sync never deletes a mirror file that git added or changed unless the board
            # explicitly deleted it (its changes log). Missing files not deleted by the board are kept and imported.
            try:
                deleted = {(c, i) for c, i in conn.execute(
                    "SELECT DISTINCT collection, doc_id FROM changes WHERE op='delete' AND collection IN ('posts','comments')"
                ).fetchall()}
            except sqlite3.Error:
                deleted = set()
            mine = changed_here(conn, last_seq)
            tmp = tempfile.mkdtemp(prefix="kit-sync-db-")
            imported_from_mirror = 0
            try:
                for coll in ("posts", "comments"):
                    os.makedirs(os.path.join(tmp, coll), exist_ok=True)
                    db_docs = {}
                    old_mirror = load_dir(m + "/board", coll)
                    for doc_id, raw in conn.execute("SELECT doc_id, data FROM docs WHERE collection=?", (coll,)):
                        if no_cards and coll == "posts" and doc_id in ("_dashboard", "_trains"):
                            continue
                        doc = json.loads(raw)
                        db_docs[doc_id] = doc
                        # BD1: a full sync never writes an older copy over git's (the document's own updated_at,
                        # not this board's write time: a seed is a write too), and on a tie only a copy this board
                        # changed since it seeded or last synced (a stale untouched copy is never committed); a copy
                        # newer than git's goes there (git got an older one: it is put right)
                        mdoc = old_mirror.get(doc_id)
                        order = newer_doc(doc, mdoc) if mdoc is not None else 1
                        if mdoc is not None and mdoc != doc and (
                                order < 0 or (order == 0 and mine is not None and (coll, doc_id) not in mine)):
                            doc = mdoc
                        write_doc(os.path.join(tmp, coll, doc_id + ".json"), doc)
                    for doc_id, mdoc in old_mirror.items():
                        if doc_id not in db_docs and (coll, doc_id) not in deleted:
                            write_doc(os.path.join(tmp, coll, doc_id + ".json"), mdoc)
                            conn.execute(
                                "INSERT OR IGNORE INTO docs(collection, doc_id, version, data, updated_at) VALUES (?, ?, 1, ?, ?)",
                                (coll, doc_id, json.dumps(mdoc, ensure_ascii=False), now),
                            )
                            imported_from_mirror += 1
                if imported_from_mirror:
                    conn.commit()
                res = sync(m, tmp, now, full=True)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            _export_seen_from_db(conn, m)
            if with_blobs:
                _export_blobs_to_mirror(db, m)
            st2 = read_state(m)
            st2.pop("db_seq", None)
            st2.setdefault("db_seqs", {})[db_id] = latest_seq
            st2["log"] = (st2.get("log") or [])[-SYNC_LOG_KEEP:]
            write_doc(os.path.join(m, "board", "sync.json"), st2)
            return res

        rows = conn.execute(
            "SELECT DISTINCT collection, doc_id FROM changes WHERE seq>? "
            "AND (collection IN ('posts', 'comments') OR (collection LIKE 'data/users/%' AND doc_id='board-seen'))",
            (last_seq,),
        ).fetchall()
        mine = changed_here(conn, last_seq)     # BD1: what only copied git in (seed, receive, reconcile) is not sent
        if mine is not None:
            rows = [(c, d) for c, d in rows if c not in ("posts", "comments") or (c, d) in mine]
        pdir, cdir = os.path.join(m, "board", "posts"), os.path.join(m, "board", "comments")
        sdir = os.path.join(m, "board", "seen")
        old_p, old_c = load_dir(m + "/board", "posts"), load_dir(m + "/board", "comments")
        old_s = load_dir(m + "/board", "seen") if os.path.isdir(sdir) else {}
        pw = pr = new = changed = removed = 0
        for coll, doc_id in rows:
            if no_cards and coll == "posts" and doc_id in ("_dashboard", "_trains"):
                continue
            r = conn.execute("SELECT data FROM docs WHERE collection=? AND doc_id=?", (coll, doc_id)).fetchone()
            if coll == "posts":
                target = os.path.join(pdir, doc_id + ".json")
                if not r:
                    if doc_id in old_p and os.path.exists(target):
                        os.remove(target)
                        pr += 1
                else:
                    doc = json.loads(r[0])
                    if old_p.get(doc_id) != doc and not (doc_id in old_p and newer_doc(doc, old_p[doc_id]) < 0):
                        write_doc(target, doc)
                        pw += 1
            elif coll == "comments":
                target = os.path.join(cdir, doc_id + ".json")
                if not r:
                    if doc_id in old_c and os.path.exists(target):
                        os.remove(target)
                        removed += 1
                else:
                    doc = json.loads(r[0])
                    if doc_id not in old_c:
                        new += 1
                        write_doc(target, doc)
                    elif old_c[doc_id] != doc and newer_doc(doc, old_c[doc_id]) >= 0:
                        changed += 1
                        write_doc(target, doc)
            elif coll.startswith("data/users/") and doc_id == "board-seen":
                user = coll[len("data/users/"):].strip("/")
                if user and "/" not in user and r:
                    doc = json.loads(r[0])
                    if old_s.get(user) != doc:
                        write_doc(os.path.join(sdir, user + ".json"), doc)
        st["cursor"] = now
        st.setdefault("db_seqs", {})[db_id] = latest_seq
        st["log"] = (st.get("log") or [])[-(SYNC_LOG_KEEP - 1):] + [
            {"at": now, "full": False, "db": db_id[:8], "db_seq": latest_seq, "posts": len(old_p) - pr,
             "posts_written": pw, "posts_removed": pr, "comments_read": len(rows),
             "new": new, "changed": changed, "removed": removed}]
        write_doc(os.path.join(m, "board", "sync.json"), st)
        return pw, pr, new, changed, removed
    finally:
        conn.close()


def reads(m, at=None):
    """The ArtifactData reads one sync needs, as lines (the agent runs them with out_dir)."""
    st = read_state(m)
    if not st["cursor"]:
        return ["no cursor: bootstrap with a full dump (list posts, list comments: every page), then `kit sync DIR --at <time before the reads> --full`"]
    since = zstamp(iso(st["cursor"]) - OVERLAP)
    out = ["list posts limit 1000 (every page)"]
    out += ['query comments where [["%s", ">=", "%s"]] limit 1000' % (f, since) for f in STAMPS]
    out.append("then: kit sync DIR --at %s" % (at or "<the UTC time taken before these reads>"))
    return out


# ---------------------------------------------------------------- diff
def diff(m, dump, window=None):
    """[(kind, collection, id, field-or-None)] between the copy and a full dump; kind in missing, extra, changed."""
    out = []
    for coll in ("posts", "comments"):
        a, b = load_dir(m + "/board", coll), load_dir(dump, coll)
        for i in sorted(set(a) | set(b)):
            if i not in a:
                out.append(("missing", coll, i, None))  # on the board, not in the copy
            elif i not in b:
                out.append(("extra", coll, i, None))    # in the copy, not on the board
            else:
                for k in sorted(set(a[i]) | set(b[i])):
                    if a[i].get(k, KeyError) != b[i].get(k, KeyError):
                        out.append(("changed", coll, i, k))
    if window:
        lo, hi = window
        docs = {}
        for coll in ("posts", "comments"):
            docs.update({(coll, i): v for i, v in load_dir(dump, coll).items()})
            docs.update({(coll, i): v for i, v in load_dir(m + "/board", coll).items() if (coll, i) not in docs})
        tagged = []
        for kind, coll, i, k in out:
            doc = docs.get((coll, i), {})
            race = any(isinstance(doc.get(s), str) and lo <= doc[s] <= hi for s in STAMPS + ("done_at",))
            tagged.append((kind + (" (race)" if race else ""), coll, i, k))
        out = tagged
    return out


# ---------------------------------------------------------------- queries
def comments_of(m, post_id):
    cs = [dict(v, doc_id=i) for i, v in board_docs(m, "comments").items() if v.get("post_id") == post_id]
    return sorted(cs, key=lambda c: c.get("arrived_at") or c.get("created_at") or "")


def cut(s, n):
    s = s or ""
    return s if n is None or len(s) <= n else s[:n] + " [… %d more chars]" % (len(s) - n)


def post(m, pid, head=None):
    d = board_docs(m, "posts").get(pid)
    if d is None:
        return "no post %s in the copy" % pid
    lines = ["%s · %s · %s%s · part %s · %s · created %s%s" % (
        pid, d.get("title", ""), d.get("column", "?"), (" (%s)" % d["status"]) if d.get("status") else "",
        d.get("part", "?"), d.get("session_id", "?"), (d.get("created_at") or "?")[:16],
        (" · done " + d["done_at"][:16]) if d.get("done_at") else "")]
    if d.get("options"):
        lines.append("options: %s (default %s)" % (" | ".join(d["options"]), d.get("default_option")))
    lines.append(cut(d.get("body"), head))
    cs = comments_of(m, pid)
    if cs:
        lines.append("--- %d comments" % len(cs))
    for c in cs:
        what = "👍" if c.get("like") else ("[answer] " + c["answer"]) if c.get("answer") else cut(c.get("text"), head)
        to = (" → " + c["reply_to"]) if c.get("reply_to") else ""
        lines.append("[%s %s %s%s] %s" % (c.get("created_at", "")[5:16], c.get("from"), c["doc_id"], to, what))
    return "\n".join(lines)


class _Waits:
    """His comment with words / a session's answer: as Harmonize's scripts/answer-delay.py, names from the config."""
    CLERK_LINE = re.compile(r"^\s*(passed to|not answered yet)", re.I)

    def __init__(self, owner="owner", clerk="clerk"):
        self.owner, self.clerk = owner, clerk

    def ts(self, s):
        return datetime.fromisoformat(s.replace("Z", "+00:00")[:19]).replace(tzinfo=timezone.utc)

    def is_his(self, c):
        return (c.get("from") == self.owner and not c.get("like") and not c.get("answer")
                and (c.get("text") or "").strip() not in ("", "\U0001F44D"))

    def is_answer(self, c):
        # a review is not an answer to him (it may be under the same post, later): only a reply to the owner's comment is
        return (c.get("from") not in (self.owner, self.clerk) and not c.get("like")
                and not self.CLERK_LINE.match(c.get("text") or "")
                and (c.get("kind") != "review" or bool(c.get("reply_to"))))


def answer_delay():
    f = CONFIG.get("fields", {})
    return _Waits(f.get("owner", "owner"), f.get("clerk", "clerk"))


def open_(m, since="2000-01-01"):
    return _open_of(board_docs(m, "comments"), since)


def _open_of(comments, since="2000-01-01", empty=True):
    """The owner's comments with no answer after them, from a {doc_id: comment} map (the host's or an attached board's)."""
    ad = answer_delay()
    cs = [dict(v, doc_id=i) for i, v in comments.items() if v.get("created_at") and v.get("post_id")]
    answers = [c for c in cs if ad.is_answer(c)]
    lines = []
    for h in sorted(cs, key=lambda c: c["created_at"]):
        if not (ad.is_his(h) and h["created_at"] >= since):
            continue
        t0 = ad.ts(h["created_at"]).replace(second=0)
        # as answer-delay.waits, except that an answer with NO reply_to never matches his comment without a thread_id
        # (answer-delay's `reply_to in (doc_id, None)` does: 1 of his 398 comments since 11-12, xc66fupt…, BD9)
        if any((o.get("reply_to") and o["reply_to"] in (h["doc_id"], h.get("thread_id")))
               or (o["post_id"] == h["post_id"] and ad.ts(o["created_at"]) >= t0) for o in answers):
            continue
        lines.append("%s on %s, his %s: %s" % (h["doc_id"], h["post_id"], h["created_at"][:16].replace("T", " "),
                                               (h.get("text") or "").replace("\n", " ")[:100]))
    if not empty:
        return lines
    return "\n".join(lines) if lines else "nothing of his open since %s" % since


def since(m, t):
    rows = []
    for i, d in board_docs(m, "posts").items():
        for s in ("created_at", "updated_at", "done_at"):
            if (d.get(s) or "") >= t:
                rows.append((d[s], "post %s %s (%s) %s" % (i, s.replace("_at", ""), d.get("column"), d.get("title", "")[:70])))
                break
    for i, c in board_docs(m, "comments").items():
        s = max((c.get(k) or "") for k in STAMPS)
        if s >= t:
            what = "👍" if c.get("like") else ("[answer] " + c["answer"]) if c.get("answer") else (c.get("text") or "").replace("\n", " ")[:90]
            rows.append((s, "comment %s on %s from %s: %s" % (i, c.get("post_id"), c.get("from"), what)))
    rows.sort()
    return "\n".join("%s %s" % (s[5:16], r) for s, r in rows) or "nothing since %s" % t


def session(m, pid):
    d = board_docs(m, "posts").get(pid)
    if d is None:
        return "no post %s in the copy" % pid
    return d.get("session_id") or "no session_id on %s" % pid


# ---------------------------------------------------------------- warm handoff (receive / publish)
# CL30: the reads that need a fresh copy of an Artifact board (pull + load first)
STARTUP_GUARDED = ("resume", "launch", "done", "land")   # M15: the commands a session starts from (and ends with)
STALE_GATED = ("resume", "train", "post", "open", "since", "session", "search", "queue", "sections", "report")


def tar_name(n):
    """A path without its leading "./" (CL30: `lstrip("./")` also ate the dot of `.story/` and `.kit/`)."""
    n = str(n or "")
    while n.startswith("./"):
        n = n[2:]
    return n


class PartStop(Exception):
    """A part cannot start safely (git or the board unreadable here): resume says why and exits non-zero, never a
    task printed as if all were well (the owner, 2026-11-26: an agy part's sandbox hid git and the board, resume
    printed the task and exited 0, and the part redid saved work)."""


BOARD_ERRORS = []   # why the last read of the board server failed (empty when it answered)


def _board_known_here(role=None):
    """M15: a board is known to exist for this checkout, so not reading it is an error, not a new project's empty board:
    git holds a copy of it (origin/board-mirror), this is a worktree (its main checkout holds the board: R4), or a part
    (a part always has a post)."""
    if role == "part":
        return True
    try:
        if _git_run("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + BRANCH, timeout=30).returncode == 0:
            return True
        d = _git_run("rev-parse", "--git-dir", timeout=30).stdout.strip()
        c = _git_run("rev-parse", "--git-common-dir", timeout=30).stdout.strip()
        return bool(d and c and os.path.realpath(os.path.join(ROOT, d)) != os.path.realpath(os.path.join(ROOT, c)))
    except (OSError, subprocess.SubprocessError):
        return True


def startup_problems(m=None, db_path=None, git=True, board=True):
    """M15 (R3, R4: never hide an error): what a command a session starts from cannot reach here, one line each with
    why: git (this checkout's repository), the board (its database, else its server). [] when everything answered. A named
    database (--db) is the caller's: not checked. An empty board that answers is a board, not an error. board="known":
    a board that is not there at all is a new project's (no database, no server, nothing says one exists): no error."""
    out = []
    if git:
        try:
            g = _git_run("rev-parse", "--git-dir", timeout=30)     # a new repository with no commit yet still works
            if g.returncode != 0:
                out.append("git does not work in this checkout (%s): %s" % (ROOT, (g.stderr or g.stdout or "").strip()[:300]
                                                                             or "exit %d" % g.returncode))
        except (OSError, subprocess.SubprocessError) as e:
            out.append("git does not run here (%s): %s" % (ROOT, e))
    if board and not db_path:
        del BOARD_ERRORS[:]
        db = os.path.join(ROOT, ".kit", "board_data", "board.db")
        posts = _all_posts(None)
        db_answered = os.path.isfile(db) and not any("board's database" in e for e in BOARD_ERRORS)
        refused = any("board's database" in e for e in BOARD_ERRORS)   # a database that is there and refuses: always
        if not posts and BOARD_ERRORS and not db_answered and (board is True or refused or _board_known_here(board)):
            hint = [l for l in git_copy_lines(m or ROOT) if "NO BOARD YET" in l] if not refused else []
            out.append("cannot read the board: %s%s" % ("; ".join(dict.fromkeys(BOARD_ERRORS[-2:])),
                                                         (" (%s)" % hint[0][len("git copy: "):]) if hint else ""))
    return out


def startup_stop(cmd, problems):
    """The one way a start-up command says it cannot start: STOP, what failed and why, what to do; on stdout and
    stderr; the caller returns non-zero (4, as PartStop). Never a task printed as if all were well."""
    msg = ("STOP: `kit.py %s` cannot start here, nothing was done: %s. Fix that, then run it again: the board is "
           "started by `.kit/up` on a computer, by `python3 -I .kit/web_takeover.py` in a web session. %s" % (
               cmd, "; ".join(problems), _sandbox_hint()))
    print(msg)
    print(msg, file=sys.stderr)
    return 4


def _startup_guard(a, m):
    """M15: the STARTUP_GUARDED command `a` stops (non-zero) when git or the board cannot be read here; None to go on.
    A named database (--db) or a host's copy of the post (--post-file) is the caller's board, not checked."""
    if a.cmd not in STARTUP_GUARDED or getattr(a, "db", None) or getattr(a, "post_file", None):
        return None
    probs = startup_problems(m, board=(getattr(a, "role", None) or "known") if a.cmd == "resume" else True)
    if not probs:
        return None
    return startup_stop(a.cmd + (" --role %s" % a.role if getattr(a, "role", None) else ""), probs)


def _sandbox_hint():
    return ("On agy: run this same command again with BypassSandbox: true (its sandbox hides the main checkout's .git and "
            "the board). If it still fails, do not start: message the orchestrator with this message.")


class Conflict(Exception):
    pass


def _resolve_board_url(explicit=None):
    u = (explicit or os.environ.get("KIT_BOARD_URL") or CONFIG.get("board_url") or "http://127.0.0.1:8765").rstrip("/")
    return local_board_url() if "claude.ai/" in u else u   # an Artifact board: the scripts use its local copy


def _resolve_board_token(explicit=None):
    if explicit:
        return explicit
    env_tok = os.environ.get("KIT_BOARD_TOKEN")
    if env_tok:
        return env_tok.strip() or None
    for bt_path in (
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "board_token.py"),
        os.path.join(ROOT, ".kit", "board_token.py"),
        os.path.join(ROOT, "kit", "board", "board_token.py"),
    ):
        if os.path.isfile(bt_path):
            try:
                spec = importlib.util.spec_from_file_location("kit_board_token", bt_path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "read_token"):
                    return mod.read_token(ROOT)
            except Exception:
                pass
            break
    for tok_path in (
        os.path.join(ROOT, ".kit", "board_data", "token"),
        os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                     "board-kit", "board_token"),
    ):
        if os.path.isfile(tok_path):
            try:
                tok = open(tok_path, encoding="utf-8").read().strip()
                if tok:
                    return tok
            except OSError:
                pass
    return None


ACTOR_ENV = ("KIT_ACTOR", "CLAUDE_CODE_REMOTE_SESSION_ID", "KIT_SESSION_ID", "CLAUDE_CODE_SESSION_ID")
MINE_OPS = ("set", "update", "str_replace")      # CL79: a session's own writes; the server's card rebuild is "auto_links"


def session_actor():
    """CL79: who this session is in the board's changes log: the label board_cli sends as X-Kit-Actor (the same
    environment, the same order, the same characters), '' when none is set."""
    who = next((v for v in (os.environ.get(k) for k in ACTOR_ENV) if v), "")
    return re.sub(r"[^A-Za-z0-9._:-]", "", who)[:48]


def change_is_mine(change, me=None):
    """CL79, the one rule for "mine": a change in the local board's log (board_server `_record_change`) that this
    session made. Its actor is `<user> (<label>)`, the label being the X-Kit-Actor the writer sent: mine when the label
    is this session's. Never mine: the server's own writes (actor '': a seed from git at start, a reseed), its card
    rebuild (op auto_links), another session's (another label). A session with no id (me '') owns only unlabelled
    writes, as before CL79."""
    me = session_actor() if me is None else me
    if change.get("op") not in MINE_OPS:
        return False
    actor = str(change.get("actor") or "")
    if not actor:
        return False
    m = re.search(r"\(([^()]*)\)$", actor)
    return (m.group(1) if m else "") == me


def _board_request(url, path, body=None, token=None, method=None, actor=None):
    if _TEST_GUARD:     # CL48: a test run writes only to a test's board, never to the real one
        _TEST_GUARD.check_board(url, method or ("POST" if body is not None else "GET"))
    hdr = {"Content-Type": "application/json"}
    if token:
        hdr["X-Kit-Token"] = token
    me = actor or session_actor()
    if me:
        hdr["X-Kit-Actor"] = me          # CL79: the changes log says this session wrote it, as board_cli says
    req = urllib.request.Request(
        url.rstrip("/") + "/_api/" + path,
        data=None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=hdr,
        method=method,
    )
    with urllib.request.urlopen(req, timeout=15) as res:
        return json.load(res)


def merge_board_seen(local_doc, incoming_doc):
    """Monotonic max-timestamp deep-merge of board-seen documents so two devices never lose read state."""
    loc = local_doc if isinstance(local_doc, dict) else {}
    inc = incoming_doc if isinstance(incoming_doc, dict) else {}
    merged = dict(loc)
    for k, v in inc.items():
        if k == "posts":
            continue
        if isinstance(v, str) and isinstance(merged.get(k), str):
            merged[k] = max(merged[k], v)
        elif k not in merged:
            merged[k] = v
    loc_posts = loc.get("posts") if isinstance(loc.get("posts"), dict) else {}
    inc_posts = inc.get("posts") if isinstance(inc.get("posts"), dict) else {}
    posts = {pid: (dict(e) if isinstance(e, dict) else e) for pid, e in loc_posts.items()}
    for pid, inc_entry in inc_posts.items():
        cur = posts.get(pid)
        if not isinstance(cur, dict) or not isinstance(inc_entry, dict):
            if pid not in posts:
                posts[pid] = dict(inc_entry) if isinstance(inc_entry, dict) else inc_entry
            continue
        loc_at, inc_at = str(cur.get("at") or ""), str(inc_entry.get("at") or "")
        loc_bt, inc_bt = str(cur.get("bt") or ""), str(inc_entry.get("bt") or "")
        if inc_at > loc_at:
            out = dict(cur)
            out.update(inc_entry)
        elif loc_at > inc_at:
            out = dict(inc_entry)
            out.update(cur)
        else:
            out = dict(cur)
            for k, v in inc_entry.items():
                if k not in out:
                    out[k] = v
            if inc_bt > loc_bt and inc_entry.get("sig"):
                out["sig"] = inc_entry["sig"]
        max_bt = max(loc_bt, inc_bt)
        if max_bt:
            out["bt"] = max_bt
        posts[pid] = out
    merged["posts"] = posts
    return merged


def _git_checked(m, *args):
    r = git(m, *args)
    if r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, ["git", "-C", m] + list(args), r.stdout, r.stderr)
    return r.stdout


# BD2: the cards the board server rebuilds itself on every post write (board_server _materialize_cards_locked).
# A seeded or running board's copy is never the git copy's, and a batch's own post writes bump their version.
DERIVED_CARDS = ("_dashboard", "_trains")


def _card_arrives(new, local):
    """BD2: the git copy of a derived card replaces the board's only when it is newer by its own date and never puts
    empty or placeholder rows over real ones (AGENTS.md rule 2)."""
    if not isinstance(new, dict):
        return False
    if not isinstance(local, dict):
        return True
    if _doc_time(new) <= _doc_time(local):
        return False
    rows, have = new.get("rows") or [], local.get("rows") or []
    if have and not rows:
        return False
    kc = _kit_cards_mod()
    if have and kc is not None and sum(1 for r in rows if isinstance(r, dict) and kc.is_placeholder_row(r)) * 2 > len(rows):
        return False
    return True


def receive(m, url=None, branch=None, token=None):
    """Fetch origin/<branch>, 3-way check changed board docs against running board server, apply atomically."""
    url = _resolve_board_url(url)
    token = _resolve_board_token(token)
    branch = branch or BRANCH
    if git(m, "check-ref-format", "refs/heads/" + branch).returncode != 0:
        raise Conflict("Invalid branch name: " + branch)
    ref = "refs/remotes/origin/" + branch
    r_fetch = git(m, "fetch", "--no-tags", "origin", "refs/heads/" + branch + ":" + ref)
    if r_fetch.returncode != 0:
        msg = (r_fetch.stdout + r_fetch.stderr).strip()
        if "non-fast-forward" in msg.lower() or "rejected" in msg.lower():
            raise Conflict("Remote history was rewritten (non-fast-forward fetch); refusing to apply: " + msg)
        raise subprocess.CalledProcessError(
            r_fetch.returncode, ["git", "-C", m, "fetch", "--no-tags", "origin", "refs/heads/" + branch + ":" + ref],
            r_fetch.stdout, r_fetch.stderr,
        )
    head = _git_checked(m, "rev-parse", ref).strip()
    receipt_key = "mirror-" + branch.encode("utf-8").hex()
    receipt = _board_request(url, "doc/kit-receipts/" + receipt_key, token=token)
    base = (receipt.get("data") or {}).get("sha")
    if head == base:
        return {"sha": head, "applied": 0, "status": "up to date"}
    dirs = ["board/posts", "board/comments", "board/seen"]
    if base:
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(base)):
            raise Conflict("Invalid local receipt")
        if git(m, "merge-base", "--is-ancestor", base, head).returncode != 0:
            raise Conflict("Receipt is not an ancestor of the remote tip; refusing to apply")
        paths = _git_checked(m, "diff", "--name-only", "--no-renames", "-z", base, head, "--", *dirs)
    else:
        paths = _git_checked(m, "ls-tree", "-r", "--name-only", "-z", head, "--", *dirs)

    def doc_at(rev, path):
        if not rev or not _git_checked(m, "ls-tree", rev, "--", ":(literal)" + path):
            return None
        obj = json.loads(_git_checked(m, "show", rev + ":" + path))
        if not isinstance(obj, dict):
            raise ValueError("Not a board document: " + path)
        return obj

    writes, new_here, cards = [], [], []
    for path in filter(None, paths.split("\0")):
        if not path.endswith(".json"):
            continue
        match = re.fullmatch(r"board/(posts|comments|seen)/([^/]+)\.json", path)
        if not match:
            raise Conflict("Unsupported mirror path: " + path)
        kind, key = match.groups()
        old, new = doc_at(base, path), doc_at(head, path)
        if kind == "seen":
            coll = "data/users/" + key
            doc_id = "board-seen"
            api_path = "doc/" + "/".join(urllib.parse.quote(p, safe="") for p in (coll.split("/") + [doc_id]))
            d = _board_request(url, api_path, token=token)
            local = d["data"] if d.get("exists") else None
            if new is None:
                if local is None or new == old:
                    continue
                raise Conflict("Hard deletion requires reconciliation: " + path)
            merged = merge_board_seen(local, new)
            if merged == local:
                continue
            writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": merged, "if_version": d["version"]})
            continue

        coll, doc_id = kind, key
        d = _board_request(url, "doc/" + coll + "/" + urllib.parse.quote(doc_id, safe=""), token=token)
        local = d["data"] if d.get("exists") else None
        if new == local or new == old:
            continue
        if coll == "posts" and doc_id in DERIVED_CARDS:
            if new != local and _card_arrives(new, local):         # written last, unpinned: see `cards` below
                cards.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": new})
            continue
        if new is None:
            raise Conflict("Hard deletion requires reconciliation: " + path)
        if local != old:
            raise Conflict("Divergent record: " + path)
        writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": new, "if_version": d["version"]})
        if local is None:
            new_here.append(writes[-1])

    # BD2: a derived card goes after the posts (each post write rebuilds it in the same batch) and unpinned (that
    # rebuild bumps the version read above, the 409 batch_conflict on _dashboard a fresh server gave every time)
    writes.extend(cards)
    count = len(writes)
    _mark_elsewhere([dict(w, new_here=True) for w in new_here])
    writes.append({"op": "set", "collection": "kit-receipts", "doc_id": receipt_key,
                   "data": {"sha": head}, "if_version": receipt["version"]})
    try:
        _board_request(url, "db/batch", {"writes": writes, "sync": True}, token=token, actor=SYNC_LABEL)
    except urllib.error.HTTPError as e:
        if e.code == 409:
            raise Conflict("Board changed during receive; batch rolled back. Retry.") from e
        raise
    return {"sha": head, "applied": count, "status": "received"}


def publish(m, url=None, db_path=None, branch=None, token=None, at=None):
    """Receive remote changes first, fast-forward mirror, full-export SQLite, normal push, verify tip, advance receipt."""
    url = _resolve_board_url(url)
    token = _resolve_board_token(token)
    branch = branch or BRANCH
    rec = receive(m, url=url, branch=branch, token=token)
    r_ff = git(m, "merge", "--ff-only", "origin/" + branch)
    if r_ff.returncode != 0:
        raise Conflict("Mirror worktree cannot fast-forward to origin/%s: %s" % (branch, (r_ff.stdout + r_ff.stderr).strip()))
    at_val = at or zstamp(datetime.now(timezone.utc))
    sync_db(m, db_path=db_path, at=at_val, full=True)
    if git(m, "status", "--porcelain", "board").stdout.strip():
        commit(m, "kit publish %s (full)" % at_val, branch=branch)
    r_push = git(m, "push", "-u", "origin", branch)
    if r_push.returncode != 0:
        raise Conflict("Push rejected (never force-push): " + (r_push.stdout + r_push.stderr).strip())
    sha = _git_checked(m, "rev-parse", "HEAD").strip()
    ls_out = _git_checked(m, "ls-remote", "origin", "refs/heads/" + branch).strip()
    remote_sha = (ls_out.split() or [""])[0]
    if remote_sha != sha:
        raise Conflict("Remote tip mismatch after push: local %s != remote %s" % (sha, remote_sha))
    receive(m, url=url, branch=branch, token=token)
    return {"sha": sha, "received": rec, "status": "published"}



# ---------------------------------------------------------------- CL16: the board travels in git, always current
# Every step change, `done`, end_session and handover bring the board to its git copy (board-mirror) and push it:
# in the background, at most once a minute, a final one at the end of a session guaranteed, never blocking the tool
# on the network (a refused or failed push is retried at the next sync and said once). A push that git refused
# because the other side moved is merged post by post (the newer updated_at wins; nothing is lost), then pushed again.
# measured: 2026-12-04, the board's events come p50 0.7 minutes apart while people work (1093 timestamps; measure_limits.py
# board_gaps): syncing at most once a minute gathers a burst of writes into one push
MIRROR_DEBOUNCE_S = 60


def _ms_dir():
    return os.path.join(ROOT, ".kit", "run")


def _ms_state():
    try:
        with open(os.path.join(_ms_dir(), "mirror-sync.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _ms_save(st):
    os.makedirs(_ms_dir(), exist_ok=True)
    write_doc(os.path.join(_ms_dir(), "mirror-sync.json"), st)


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
    # lives in git (a cloud VM with no ArtifactData tool, PLATFORM_PROFILES board_io git_mirror) has no other way back
    proj = os.environ.get("CLAUDE_PROJECT_DIR")
    if proj and os.path.realpath(proj) != os.path.realpath(ROOT):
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
    if len(parts) == 3 and parts[1] in ("posts", "comments"):
        return theirs if newer_doc(t, o) > 0 else ours
    if len(parts) == 3 and parts[1] == "seen":
        return json.dumps(merge_board_seen(o, t), ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if path == "board/sync.json":
        seqs = dict(t.get("db_seqs") or {})
        for k, v in (o.get("db_seqs") or {}).items():
            seqs[k] = max(int(v or 0), int(seqs.get(k) or 0))
        log = {json.dumps(e, sort_keys=True): e for e in (t.get("log") or []) + (o.get("log") or [])}
        merged = dict(o, db_seqs=seqs, log=sorted(log.values(), key=lambda e: str(e.get("at") or ""))[-SYNC_LOG_KEEP:],
                      cursor=max(str(o.get("cursor") or ""), str(t.get("cursor") or "")) or None)
        merged.pop("db_seq", None)
        return json.dumps(merged, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    return ours


def merge_mirror_per_post(m, branch=None):
    """Merge origin/<branch> into the git copy at m, post by post (see _merge_json_side). Returns (ok, message)."""
    branch = branch or BRANCH
    f = git(m, "fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch))
    if f.returncode != 0:
        return False, "fetch failed: " + (f.stdout + f.stderr).strip()[-200:]
    theirs = "origin/" + branch
    if git(m, "merge-base", "--is-ancestor", theirs, "HEAD").returncode == 0:
        return True, "already contains %s" % theirs
    if git(m, "merge-base", "--is-ancestor", "HEAD", theirs).returncode == 0:
        r = git(m, "merge", "-q", "--ff-only", theirs)
        return r.returncode == 0, "fast-forwarded to %s" % theirs if r.returncode == 0 else (r.stdout + r.stderr).strip()[-200:]
    base = git(m, "merge-base", "HEAD", theirs).stdout.strip()
    ch_o = set(git(m, "diff", "--name-only", base, "HEAD", "--", "board").stdout.split()) if base else set()
    ch_t = set(git(m, "diff", "--name-only", base, theirs, "--", "board").stdout.split()) if base else set()
    git(m, "merge", "-q", "--no-ff", "--no-commit", theirs)
    both = (ch_o & ch_t) | set(git(m, "diff", "--name-only", "--diff-filter=U").stdout.split())

    def show(ref, path):
        r = git(m, "show", "%s:%s" % (ref, path))
        return r.stdout if r.returncode == 0 else None
    for path in sorted(both):
        content = _merge_json_side(path, show("HEAD", path), show(theirs, path))
        full = os.path.join(m, path)
        if content is None:
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(content)
        git(m, "add", "--", path)
    if git(m, "diff", "--name-only", "--diff-filter=U").stdout.strip():
        git(m, "merge", "--abort")
        return False, "the merge left conflicts outside the board's files"
    r = git(m, "commit", "-q", "--no-edit", "-m", "kit mirror-sync: merged %s post by post (newer wins)" % theirs)
    if r.returncode != 0:
        git(m, "merge", "--abort")
        return False, "merge commit failed: " + (r.stdout + r.stderr).strip()[-200:]
    return True, "merged %s post by post (%d file(s) changed on both sides)" % (theirs, len(both))


def mirror_sync_now(m, db_path=None, branch=None, no_cards=None):
    """One sync of the board to origin/<branch>: sync-db + commit (when this machine has a board.db), push, and on a
    refused push a per-post merge and one more push. Never raises; returns {ok, pushed, why}. A web session while a
    local orchestrator holds the lease (CL82) never sends its cards (_dashboard, _trains): no_cards, found by itself."""
    branch = branch or BRANCH
    if no_cards is None:
        try:
            no_cards = _rule("leader_role") == "subordinate" and local_leader_active(m)
        except Exception:  # noqa: BLE001 - a lease that cannot be read never stops a sync
            no_cards = False
    ok, why = mirror_push_allowed()
    if not ok:
        return {"ok": True, "pushed": False, "why": "not pushed: " + why}
    try:
        if not os.path.exists(os.path.join(m, ".git")):
            # never made as a side effect: `kit.py init` (up, web takeover, a write with no server) makes it
            return {"ok": True, "pushed": False, "why": "no git copy here (%s): `python3 -I .kit/kit.py init` makes it" % m}
        db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
        with _sync_lock(m):
            if os.path.isfile(db):
                sync_db(m, db_path=db, at=zstamp(datetime.now(timezone.utc)), no_cards=bool(no_cards))
                commit(m, "kit mirror-sync %s" % zstamp(datetime.now(timezone.utc)), branch=branch)
            r = git(m, "push", "-q", "origin", "HEAD:" + branch)
            if r.returncode != 0:
                out = (r.stdout + r.stderr).strip()
                if not re.search(r"rejected|non-fast-forward|fetch first|stale info", out):
                    return {"ok": False, "pushed": False, "why": "push failed (retried at the next sync): " + out[-200:]}
                mok, mmsg = merge_mirror_per_post(m, branch)
                if not mok:
                    return {"ok": False, "pushed": False, "why": "push refused and the merge failed: " + mmsg}
                r = git(m, "push", "-q", "origin", "HEAD:" + branch)
                if r.returncode != 0:
                    return {"ok": False, "pushed": False, "why": "push refused after the merge (never forced): "
                                                                 + (r.stdout + r.stderr).strip()[-200:]}
                return {"ok": True, "pushed": True, "why": mmsg + ", pushed"}
        return {"ok": True, "pushed": True, "why": "pushed to origin/%s" % branch}
    except (SystemExit, Exception) as e:  # noqa: BLE001 - a sync never breaks the tool that asked for it
        return {"ok": False, "pushed": False, "why": "%s" % (e,)}


def _ms_record(res, quiet=False):
    """Keep the result; say a failure once (the same cause again stays quiet until it clears)."""
    st = _ms_state()
    prev = st.get("last_error") or ""
    now = _now_z()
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
    if (_kit_config().get("mirror") or {}).get("auto") is False:
        return ""
    return "bg"


def mirror_sync_soon(db_path=None):
    """After a board change: the git copy follows, in the background (a detached worker, debounced)."""
    mode = _ms_enabled()
    if not mode or db_path:
        return
    m = mirror_dir(argparse.Namespace(mirror=None))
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
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "mirror-sync", "--worker"], cwd=ROOT,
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
    m = m or mirror_dir(argparse.Namespace(mirror=None))
    if not os.path.exists(os.path.join(m, ".git")):
        msg = init(m)
        if not os.path.exists(os.path.join(m, ".git")):
            return {"error": "no board server here and no git copy: " + msg}
    path = os.path.join(m, "board", coll, str(doc_id) + ".json")
    with _sync_lock(m):
        git(m, "merge", "-q", "--ff-only", "origin/" + BRANCH)          # start from what the others pushed, if it can
        old = {}
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    old = json.load(fh)
            except (OSError, ValueError):
                old = {}
        doc = dict(data) if replace else dict(old, **data)
        doc = {k: v for k, v in doc.items() if not (isinstance(v, dict) and v.get("__delete__") is True)}
        now = _now_z()
        doc.setdefault("created_at", old.get("created_at") or now)
        doc["updated_at"] = now
        write_doc(path, doc)
        commit(m, "kit board (no board server here): %s %s/%s" % ("set" if replace else "update", coll, doc_id))
    _GIT_COPY_CACHE.clear()
    mirror_sync_soon()
    return {"id": doc_id, "version": 0, "via": "git copy %s (no board server here: the board imports it at its next start)" % BRANCH}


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
                print("%s %s" % (_now_z(), line), flush=True)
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
    arc = subprocess.run(["git", "-C", repo, "archive", "--format=tar", ref, "board"], capture_output=True, timeout=180)
    docs = {}
    if arc.returncode != 0 or not arc.stdout:
        return docs
    with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:*") as tf:
        for mem in tf.getmembers():
            parts = tar_name(mem.name).split("/")
            if not mem.isfile() or len(parts) != 3 or parts[1] not in ("posts", "comments", "seen") or not parts[2].endswith(".json"):
                continue
            try:
                data = json.loads(tf.extractfile(mem).read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError, AttributeError):
                continue
            if isinstance(data, dict):
                docs[(parts[1], parts[2][:-5])] = [data, ""]
    # when each file last changed in git: the first time `git log` (newest first) names it
    log = subprocess.run(["git", "-C", repo, "log", "--format=@%cI", "--name-only", ref, "--", "board/posts",
                          "board/comments", "board/seen"], capture_output=True, text=True, timeout=180).stdout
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


def _utc(ts):
    """An ISO time as UTC 'YYYY-MM-DDTHH:MM:SSZ' (comparable as text); '' if unreadable."""
    try:
        t = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
    except ValueError:
        return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reconcile(m, url=None, token=None, branch=None, db_path=None, push=True):
    """The board here against its git copy (origin/<branch>), document by document; the more recent copy wins.

    Run by the terminal keyword (`up`) before the orchestrator opens, and by web_takeover.py: work saved to git
    elsewhere (a web session during a usage limit, another computer) comes back here, and what only this board has
    stays and goes to git. A post or comment in git only is added here; one in both, different, is taken from git
    when git's copy is newer by the document's own updated_at (BD1: never by a commit's or a write's time; a copy
    with none is the older); on a tie, git's unless this board changed it since its last sync. Read marks are
    merged. Nothing is deleted. Then the git copy is brought up to date and pushed."""
    import sqlite3
    url = _resolve_board_url(url)
    token = _resolve_board_token(token)
    branch = branch or BRANCH
    repo = m if os.path.isdir(os.path.join(m, ".git")) or os.path.isfile(os.path.join(m, ".git")) else ROOT
    remote_ref = "refs/remotes/origin/" + branch
    local_ref = "refs/heads/" + branch
    git(repo, "fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (branch, remote_ref))
    has_remote = git(repo, "rev-parse", "--verify", "--quiet", remote_ref).returncode == 0
    has_local = git(repo, "rev-parse", "--verify", "--quiet", local_ref).returncode == 0
    if not has_remote and not has_local:
        return {"status": "no git copy (origin/%s)" % branch, "from_git": 0, "added": 0, "kept_here": 0}
    remote_head = _git_checked(repo, "rev-parse", remote_ref).strip() if has_remote else ""
    local_head = _git_checked(repo, "rev-parse", local_ref).strip() if has_local else ""
    head = remote_head or local_head
    # CL44 (item 7): read the newest of BOTH origin/<branch> and local <branch>, never origin alone, so unpushed
    # commits on the local mirror branch are preserved and brought onto the board instead of being overwritten.
    remote = _git_board_docs(repo, remote_ref) if has_remote else {}
    if has_local and local_head != remote_head:
        for k, (ldata, lgt) in _git_board_docs(repo, local_ref).items():
            if k not in remote:
                remote[k] = (ldata, lgt)
            elif k[0] == "seen":
                remote[k] = (merge_board_seen(remote[k][0], ldata), max(remote[k][1], lgt))
            elif newer_doc(ldata, remote[k][0]) > 0:         # BD1: the newer copy, never the newer commit
                remote[k] = (ldata, lgt)
        if not has_remote or git(repo, "merge-base", "--is-ancestor", remote_ref, local_ref).returncode == 0:
            head = local_head
    db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
    mine = None                       # BD1: what this board changed since its last sync (a tie stays here only then)
    if os.path.isfile(db):
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            row = conn.execute("SELECT value FROM kit_meta WHERE key='db_id'").fetchone()
        except sqlite3.Error:
            row = None
        try:
            since = int((read_state(m).get("db_seqs") or {}).get(row[0] if row else "") or 0) if repo == m else 0
            mine = changed_here(conn, since)
        finally:
            conn.close()
    writes, n_git, n_add, n_here = [], 0, 0, 0
    for (kind, key), (data, gt) in sorted(remote.items()):
        if kind == "seen":
            coll, doc_id = "data/users/" + key, "board-seen"
        else:
            coll, doc_id = kind, key
        api = "doc/" + "/".join(urllib.parse.quote(x, safe="") for x in coll.split("/") + [doc_id])
        d = _board_request(url, api, token=token)
        local = d["data"] if d.get("exists") else None
        if kind == "seen":
            new = merge_board_seen(local, data)
            if new != local:
                writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": new, "if_version": d["version"]})
            continue
        if local == data:
            continue
        order = newer_doc(data, local) if local is not None else 1
        if local is None:
            n_add += 1
        elif order > 0 or (order == 0 and mine is not None and (kind, key) not in mine):
            n_git += 1
        else:
            n_here += 1
            continue
        writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": data, "if_version": d["version"]})
        if local is None:
            writes[-1]["new_here"] = True
    _mark_elsewhere(writes)
    for w in writes:
        w.pop("new_here", None)
    # one document at a time: a write can touch another (a step post updates the trains card), so each is pinned to
    # the version read just before it; one that moved meanwhile is read again once
    for w in writes:
        for attempt in (1, 2):
            try:
                _board_request(url, "db/batch", {"writes": [w], "sync": True}, token=token, actor=SYNC_LABEL)
                break
            except urllib.error.HTTPError as e:
                if e.code != 409 or attempt == 2:
                    raise Conflict("The board kept changing under %s/%s; run it again." % (w["collection"], w["doc_id"])) from e
                api = "doc/" + "/".join(urllib.parse.quote(x, safe="") for x in w["collection"].split("/") + [w["doc_id"]])
                cur = _board_request(url, api, token=token)
                if w["collection"].startswith("data/users/"):
                    w["data"] = merge_board_seen(cur.get("data") if cur.get("exists") else None, w["data"])
                w["if_version"] = cur["version"]
    receipt_key = "mirror-" + branch.encode("utf-8").hex()
    rc = _board_request(url, "doc/kit-receipts/" + receipt_key, token=token)
    _board_request(url, "db/batch", {"writes": [{"op": "set", "collection": "kit-receipts", "doc_id": receipt_key,
                                                 "data": {"sha": head}, "if_version": rc.get("version", 0)}]}, token=token)
    pushed = ""
    if repo == m and push:
        # the git copy: origin's history first, then this board in full on top (it now holds both sides)
        if git(m, "status", "--porcelain", "board").stdout.strip():
            commit(m, "kit reconcile: this board before taking origin", branch=branch)
        merge_mirror_per_post(m, branch)       # CL16: post by post, the newer wins (was -X ours: git's newer lost)
        if os.path.isfile(db):
            sync_db(m, db_path=db, at=zstamp(datetime.now(timezone.utc)), full=True)
            if git(m, "status", "--porcelain", "board").stdout.strip():
                commit(m, "kit reconcile: local and git, the newer copy of each post", branch=branch)
        r = git(m, "push", "-q", "origin", "HEAD:" + branch)
        pushed = "pushed" if r.returncode == 0 else "push refused: " + (r.stdout + r.stderr).strip()[-200:]
    return {"status": "reconciled with origin/%s" % branch, "from_git": n_git, "added": n_add, "kept_here": n_here,
            "git": pushed or "git copy not updated here"}


# ---------------------------------------------------------------- Platform detection & rules table (R5)
# One answer to "where does this session run" (_platform()), never inferred from .kit/config.json (a config naming an
# Artifact, cli or runtime says what exists or was installed, not where this session runs). Every rule that differs by
# platform declares a row in PLATFORM_RULES and reads it via _rule(name, platform); tests/test_platform_matrix.py
# checks resume, done, launch and step new under all five platforms against this table and refuses un-rowed checks.
PLATFORMS = ("web", "cli", "agy", "cloud", "arena", "generic")
_PLATFORM_ALIASES = {"claude": "cli", "claude-cli": "cli", "claude-web": "web", "lmarena": "arena",
                     "antigravity-web": "cloud", "agy-web": "cloud", "cloud_vm": "cloud"}

# PL1: a platform is what it can do, not its product name (MAP2V's comment r1-capability-taxonomy-20261202). Each row
# below is a capability profile; the rules about the board, the host and who leads are computed from these profiles
# (_cap_row), so a new platform declares its profile and its runtime rows (tools, templates), nothing else. `cloud` is any
# cloud VM whose board lives in git (Antigravity Web, an Antigravity devbox, a new cloud agent): no ArtifactData tool, no
# hooks, no local orchestrator, one repo.
#   host:        local | cloud_vm | hosted_chat     (whose machine; ephemeral or not)
#   board_io:    local_http | artifact_mcp | git_mirror | paste_only   (how the live board is read and written)
#   repo_access: all_local | attached_git | none    (sibling repos: can it run a real-project check itself)
#   hooks:       True | False                       (Stop/SessionStart hooks run, or the session runs `save` itself)
#   leader:      local | subordinate | worker_only | none   (can it lead the board's orchestration)
CAPABILITY_AXES = ("host", "board_io", "repo_access", "hooks", "leader")
PLATFORM_PROFILES = {
    "web": {"host": "cloud_vm", "board_io": "artifact_mcp", "repo_access": "attached_git", "hooks": True, "leader": "subordinate"},
    "cli": {"host": "local", "board_io": "local_http", "repo_access": "all_local", "hooks": True, "leader": "local"},
    "agy": {"host": "local", "board_io": "local_http", "repo_access": "all_local", "hooks": True, "leader": "local"},
    "cloud": {"host": "cloud_vm", "board_io": "git_mirror", "repo_access": "attached_git", "hooks": False, "leader": "worker_only"},
    "arena": {"host": "hosted_chat", "board_io": "paste_only", "repo_access": "none", "hooks": False, "leader": "none"},
    "generic": {"host": "local", "board_io": "local_http", "repo_access": "all_local", "hooks": False, "leader": "none"},
}


def _cap_row(fn):
    """One PLATFORM_RULES row computed from each platform's capability profile (never from its name)."""
    return {pl: fn(PLATFORM_PROFILES[pl]) for pl in PLATFORMS}


def _real_project_mode(c):
    if c["repo_access"] == "all_local" and c["leader"] == "local":
        return "part"                 # a computer that holds the consuming project: the part runs it itself
    if c["host"] == "cloud_vm":
        return "orchestrator"         # one repo in a cloud VM: the orchestrator (it holds both) runs it
    return "computer"


_OWNER_PAGE = "read, look at pictures and documents, play audio, Like, tap an answer, comment under a post"
_OWNER_ASK = "A question for him is a question post with its options, a default and a deadline: one tap answers it and reaches you."

PLATFORM_RULES = {
    # Board sync / Artifact steps (CL30, CL44, CL51): the Artifact is Claude Code web's alone.
    "artifact_steps": _cap_row(lambda c: c["board_io"] == "artifact_mcp"),
    # Local-leader precedence: local CLI/Antigravity orchestrators lead; web runs subordinate git-only while local leads.
    "leader_role": _cap_row(lambda c: c["leader"]),
    # Gates (CL15, CL30, CL44, CL51):
    # - stale_gate: refuses reads until the Artifact copy is loaded/reconciled.
    "stale_gate": _cap_row(lambda c: c["board_io"] == "artifact_mcp"),
    # - device_cap_gate: local machine RAM/CPU session cap (.kit/device.py --gate).
    "device_cap_gate": _cap_row(lambda c: c["host"] == "local" and c["leader"] == "local"),
    # Real-project dry run (CL32, CL38, CL39, R4):
    # "orchestrator" on web (launched web session cannot attach repos; uses Artifact kit_docs);
    # "part" on computer runners (cli/agy: part runs on the consuming project in a scratch local clone or read-only,
    # never pushing, and writes real_project before Done; kit.py done refuses without it);
    # "computer" on arena/generic (local dry run pending, no ArtifactData/add_repo).
    "real_project_run": _cap_row(_real_project_mode),
    # Cards (_dashboard, _trains) builder (106bba6): web keeps its kit-cards agent & reminder; local platforms use the server.
    "cards": {
        "web": "agent",
        "cli": "server",
        "agy": "server",
        "cloud": "server",
        "arena": "server",
        "generic": "server",
    },
    # EM3 (the owner, 2026-12-02): the session-end clustering runs in end_session.py on every platform (and the Stop hook
    # where hooks run); the routing at each Done and hand-over runs as: "agent" the kit-route agent (Agent tool),
    # "subagent" agy's invoke_subagent of kit-route, "command" `kit.py ledger route --apply` (no subagent runtime).
    "memory_routing": {
        "web": "agent",
        "cli": "agent",
        "agy": "subagent",
        "cloud": "command",
        "arena": "command",
        "generic": "command",
    },
    # How a part/review/successor session is launched (CL26):
    "launcher": {
        "web": "create_session",
        "cli": "claude_bg",
        "agy": "invoke_subagent",
        "cloud": "self",
        "arena": "self",
        "generic": "self",
    },
    # Inter-session reply tool & hook response schema (CL44 item 9, CL49):
    "reply_format": {
        "web": "claude_remote",
        "cli": "claude_cli",
        "agy": "agy",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    # Hook runtime row in kit/hook.py TABLE (None: no hooks on this platform):
    "hook_runtime": {
        "web": "web",
        "cli": "cli",
        "agy": "agy",
        "cloud": None,
        "arena": None,
        "generic": None,
    },
    # Orchestrator task list mechanism in resume / workflow:
    "task_list": {
        "web": "claude_tasks",
        "cli": "claude_tasks",
        "agy": "agy_step",
        "cloud": "step_cli",
        "arena": "step_cli",
        "generic": "step_cli",
    },
    # How resume checks whether running part sessions are still alive:
    "alive_check": {
        "web": "claude_agents",
        "cli": "claude_agents",
        "agy": "subagents",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    # Role template resolution order under .kit/:
    "part_template": {
        "web": ("claude-web/part.md", "claude-cli/part.md", "part.md"),
        "cli": ("claude-cli/part.md", "part.md", "claude-web/part.md"),
        "agy": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "cloud": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "arena": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "generic": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
    },
    "orchestrator_guide": {
        "web": ("claude-web/orchestrator.md", "claude-cli/takeover.md", "orchestrator.md"),
        "cli": ("claude-cli/orchestrator.md", "orchestrator.md"),
        "agy": ("orchestrator.md",),
        "cloud": ("orchestrator.md",),
        "arena": ("orchestrator.md",),
        "generic": ("orchestrator.md",),
    },
    "consultant_template": {
        "web": ("claude-cli/consultant.md", "consultant.md"),
        "cli": ("claude-cli/consultant.md", "consultant.md"),
        "agy": ("consultant.md", "claude-cli/consultant.md"),
        "cloud": ("consultant.md", "claude-cli/consultant.md"),
        "arena": ("consultant.md", "claude-cli/consultant.md"),
        "generic": ("consultant.md", "claude-cli/consultant.md"),
    },
    # Fresh-trunk check (CL53): web clones start fresh (no refetch); local platforms fetch & move on start / --again.
    "checkout_refetch": _cap_row(lambda c: c["host"] != "cloud_vm"),
    # Welcome comment runtime prefix (welcome-<rt>-<n>):
    "welcome_runtime": {
        "web": "claude",
        "cli": "claude-cli",
        "agy": "agy",
        "cloud": "cloud",
        "arena": "arena",
        "generic": "generic",
    },
    # What the owner can and cannot do where he is (owner_lines):
    "owner_surface": {
        "web": (
            ["on the board page, usually from his phone: " + _OWNER_PAGE],
            ["run a command, open a file of this container, attach a repository or approve a tool for you"],
            _OWNER_ASK,
        ),
        "cli": (
            ["on the board page (this computer, or his phone over his private network): " + _OWNER_PAGE,
             "type in the orchestrator's terminal, only when he is at the computer"],
            ["see a path under /tmp or in a part's worktree, or answer in a part's chat"],
            _OWNER_ASK,
        ),
        "agy": (
            ["on the board page (this computer, or his phone over his private network): " + _OWNER_PAGE,
             "type in the agy terminal, only when he is at the computer"],
            ["see a path under /tmp or in a subagent's worktree, or answer in a subagent's chat"],
            _OWNER_ASK,
        ),
        "cloud": (
            ["on the board page, usually from his phone: " + _OWNER_PAGE],
            ["run a command, open a file of this cloud machine, attach a repository or answer in this session's chat"],
            _OWNER_ASK,
        ),
        "arena": (["type in this chat while a turn runs; use the embedded board"], [], ""),
        "generic": (["use the board page"], [], ""),
    },
}


def _norm_platform(name):
    s = str(name or "").strip().lower()
    s = _PLATFORM_ALIASES.get(s, s)
    return s if s in PLATFORMS else ""


def _truthy_env(name):
    return str(os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _ancestor(comm_name):
    """True when a process named `comm_name` (e.g. agy) encloses this one (/proc; False where there is none)."""
    pid, seen = os.getppid(), set()
    while pid > 1 and pid not in seen and os.path.exists("/proc/%d/comm" % pid):
        seen.add(pid)
        try:
            with open("/proc/%d/comm" % pid, encoding="utf-8") as fh:
                if fh.read().strip() == comm_name:
                    return True
            with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
                st = fh.read()
            pid = int(st[st.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            return False
    return False


_CLOUD_ENV_FLAGS = ("AGY_WEB", "AGY_REMOTE", "KIT_REMOTE")
_CLOUD_ENV_IDS = ("JULES_SESSION_ID", "CODEX_CLOUD_TASK_ID")
_CLOUD_PATH_MARKS = ("jetski_remote_agents", "remote_agents_3p_devbox")


def _single_branch_clone(root=None):
    """True when this checkout fetches one branch only (`git clone --single-branch`, what cloud agents make)."""
    try:
        r = subprocess.run(["git", "-C", root or ROOT, "config", "--get-all", "remote.origin.fetch"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    specs = [x.strip() for x in r.stdout.splitlines() if x.strip()]
    return bool(specs) and not any(x.endswith("/*:refs/remotes/origin/*") for x in specs)


def _probe_host(label, root=None):
    """local | cloud_vm | hosted_chat: where this session runs, from what the machine shows (PL1), never from config.
    $KIT_HOST says it outright; an Antigravity devbox path or a cloud agent's flag says cloud_vm; a session no runtime
    claims, in a single-branch clone, is a cloud agent too (a computer's clone has every branch)."""
    h = str(os.environ.get("KIT_HOST") or "").strip().lower()
    if h in ("local", "cloud_vm", "hosted_chat"):
        return h
    if label in ("web", "arena"):
        return PLATFORM_PROFILES[label]["host"]
    if any(_truthy_env(v) for v in _CLOUD_ENV_FLAGS) or any(os.environ.get(v) for v in _CLOUD_ENV_IDS):
        return "cloud_vm"
    where = [os.getcwd() if os.path.isdir(".") else "", root or ROOT, os.environ.get("HOME") or ""] + \
        [str(v) for k, v in os.environ.items() if k.startswith(("ANTIGRAVITY", "AGY", "JETSKI"))]
    if any(m in w for w in where for m in _CLOUD_PATH_MARKS):
        return "cloud_vm"
    if label == "generic" and _single_branch_clone(root):
        return "cloud_vm"
    return "local"


def _runtime_label():
    """The runtime's fingerprint (web | cli | agy | arena | generic): a label for its tools, not its capabilities."""
    if _truthy_env("CLAUDE_CODE_REMOTE") or os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID"):
        return "web"
    if _truthy_env("KIT_EMBED_PREVIEW") or _truthy_env("LMARENA") or _truthy_env("ARENA_SANDBOX"):
        return "arena"
    if os.environ.get("AGY_PID"):
        return "agy"
    if (os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_SESSION_ID")
            or os.environ.get("CLAUDE_PID") or os.environ.get("CLAUDE_PROJECT_DIR")):
        return "cli"
    p = _norm_platform(os.environ.get("KIT_CLI"))
    if p:
        return p
    if _truthy_env("ANTIGRAVITY_AGENT") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID"):
        return "agy"
    if _ancestor("agy"):
        return "agy"
    if _ancestor("claude"):
        return "cli"
    return "generic"


def _platform_for(label, host):
    """The platform whose capability profile fits: the runtime's own row when its host is the one probed, else the row
    whose profile has that host (a runtime on a cloud VM its row does not describe takes `cloud`'s capabilities)."""
    if PLATFORM_PROFILES[label]["host"] == host:
        return label
    return {"cloud_vm": "cloud", "hosted_chat": "arena"}.get(host, "generic")


def _platform(explicit=None):
    """web | cli | agy | cloud | arena | generic: the one answer to "where does this session run".
    Never inferred from .kit/config.json (a config naming an Artifact, cli or runtime says what exists or was
    installed, not where this session runs): the runtime's fingerprint, then the host it runs on (PL1: capabilities)."""
    p = _norm_platform(explicit)
    if p:
        return p
    p = _norm_platform(os.environ.get("KIT_PLATFORM"))
    if p:
        return p
    label = _runtime_label()
    return _platform_for(label, _probe_host(label))


def _capabilities(platform=None):
    """This session's capabilities (PL1): its platform's profile, with `platform` and the live `local_board` probe."""
    pl = _platform(platform)
    caps = dict(PLATFORM_PROFILES[pl], platform=pl)
    try:
        import socket
        u = re.match(r"https?://([^/:]+):?(\d*)", local_board_url())
        with socket.create_connection((u.group(1), int(u.group(2) or 80)), timeout=0.2):
            caps["local_board"] = True
    except (OSError, ValueError, AttributeError):
        caps["local_board"] = False
    return caps


def _rule(name, platform=None):
    """Read one row of PLATFORM_RULES for `platform` (default: _platform()). Refuses an unknown rule name."""
    pl = _platform(platform)
    return PLATFORM_RULES[name][pl]


def _is_web():
    return _platform() == "web"


# ---------------------------------------------------------------- Artifact mode (a claude.ai Artifact board)
# The board lives in the Artifact's database, which only the ArtifactData tool reaches. The kit's scripts (board_cli,
# `kit.py step`, the task-train hook, kit_cards, resume and every lookup) keep working against a LOCAL copy of the
# board (the local board server), and two commands carry it across in as few tool calls as possible:
#   artifact read      -> the filtered reads (to files) a session starts from, then those files into the local copy
#   artifact post <id> -> this session's own post as one pinned ArtifactData update (CL91: no sync layer)
# A write to a document that already exists needs its version: the PostToolUse hook keeps the one each reply names
# (.kit/run/artifact/seen.json); a refused write re-reads that one document.
ART_COLLS = ("posts", "comments")


def _art_dir():
    return os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(ROOT, ".kit", "run", "artifact")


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
    for f in _as_list(p.get("files")) + _as_list(p.get("artifacts")):
        keep(f)
    for st in _as_list(p.get("subtasks")):
        if isinstance(st, dict):
            for f in _as_list(st.get("files")):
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
        return max(5, int((_kit_config().get("kit") or {}).get("leader_ttl_min") or LEADER_TTL_MIN))
    except (TypeError, ValueError):
        return LEADER_TTL_MIN


def read_leader(m=None, fetch=False, now=None):
    """Read board/leader.json from the local mirror worktree or origin/board-mirror (CL82: the file only, no
    environment switch: a test or a session sees the lease the board has).
    Returns {leader, active, stale, age_min, ttl_minutes, ...}."""
    ttl = _leader_ttl()
    m = m or _mirror_path()
    data = None
    if fetch and os.path.isdir(os.path.join(m, ".git")):
        _git_run("fetch", "-q", "origin", BRANCH, cwd=m, timeout=60)
    fp = os.path.join(m, LEADER_FILE)
    if os.path.isfile(fp):
        data = _read_json(fp)
    if not isinstance(data, dict):
        if fetch:
            _git_run("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (BRANCH, BRANCH), timeout=60)
        for ref in ("origin/" + BRANCH, BRANCH):
            r = _git_run("show", "%s:%s" % (ref, LEADER_FILE))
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
    hb = _iso_utc(out.get("heartbeat") or out.get("started_at"))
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
    rref = "refs/remotes/origin/" + BRANCH
    f = _git_run("fetch", "-q", "origin", "+refs/heads/%s:%s" % (BRANCH, rref), cwd=m, timeout=120)
    if f.returncode != 0:
        return False, "fetch: " + (f.stderr or f.stdout).strip()[-200:]
    blob = subprocess.run(["git", "-C", m, "hash-object", "-w", "--stdin"], input=json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
                          capture_output=True, text=True)
    if blob.returncode != 0:
        return False, "hash-object: " + blob.stderr.strip()[-200:]
    fd, idx = tempfile.mkstemp(prefix="kit-leader-idx-")
    os.close(fd)
    os.unlink(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx, GIT_AUTHOR_NAME="board kit", GIT_AUTHOR_EMAIL="kit@localhost",
               GIT_COMMITTER_NAME="board kit", GIT_COMMITTER_EMAIL="kit@localhost")
    try:
        def g(*a, inp=None):
            return subprocess.run(["git", "-C", m] + list(a), capture_output=True, text=True, env=env, input=inp)
        for step in (("read-tree", rref), ("update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob.stdout.strip(), LEADER_FILE))):
            r = g(*step)
            if r.returncode != 0:
                return False, "%s: %s" % (step[0], r.stderr.strip()[-200:])
        tree = g("write-tree")
        if tree.returncode != 0:
            return False, "write-tree: " + tree.stderr.strip()[-200:]
        c = g("commit-tree", tree.stdout.strip(), "-p", rref, "-m", message)
        if c.returncode != 0:
            return False, "commit-tree: " + c.stderr.strip()[-200:]
        p = _git_run("push", "-q", "origin", "%s:refs/heads/%s" % (c.stdout.strip(), BRANCH), cwd=m, timeout=120)
        return p.returncode == 0, (p.stderr or p.stdout).strip()[-200:]
    finally:
        if os.path.exists(idx):
            os.unlink(idx)


def _may_write_mirror(m=None):
    """False when there is no board git copy at m (nothing to hold a lease), or in a test run whose guard refuses it (a
    resume in a test never writes the real lease)."""
    m = m or _mirror_path()
    if not os.path.isdir(m):
        return False
    if not _TEST_GUARD:
        return True
    try:
        _TEST_GUARD.check_path(m, "to a board's git copy")
        return True
    except BaseException:
        return False


def _write_leader_doc(m, doc, message, push=True):
    m = m or _mirror_path()
    if _TEST_GUARD:
        _TEST_GUARD.check_path(m, "to a board's git copy")
    os.makedirs(os.path.join(m, "board"), exist_ok=True)
    write_doc(os.path.join(m, LEADER_FILE), doc)
    pushed, why = False, ""
    if os.path.exists(os.path.join(m, ".git")):
        git(m, "add", LEADER_FILE)
        git(m, "-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "-m", message)
        if push:
            r = _git_run("push", "-q", "origin", "HEAD:%s" % BRANCH, cwd=m, timeout=120)
            pushed = r.returncode == 0
            why = (r.stderr or r.stdout).strip()[-200:]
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
    if _rule("leader_role", pl) != "local":
        return {"ok": False, "active": False, "pushed": False,
                "error": "leader claim refused: this session runs on %s, whose leader_role is %r, not \"local\": only a "
                         "computer's orchestrator (CLI or agy) leads the board" % (pl, _rule("leader_role", pl))}
    prev = read_leader(m=m)
    now_s = _now_z()
    doc = {
        "leader": "local",
        "platform": pl,
        "device": socket.gethostname(),
        "session_id": str(session_id or whoami() or prev.get("session_id") or ""),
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
    now_s = _now_z()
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
        if step_state(p) == "running" and str(p.get("runner") or "").strip().lower() in LOCAL_RUNNERS:
            out.append((pid, str(p.get("runner")).strip().lower()))
    return sorted(out)


def _leader_posts(m=None, posts=None):
    if posts is not None:
        return posts
    try:
        got = _all_posts()
    except Exception:  # noqa: BLE001 - the mirror's files below
        got = {}
    if not got:
        got = _load_board_docs(m or _mirror_path())[0] or {}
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
    doc.update(artifact_sync_due=False, artifact_synced_at=_now_z(), synced_for=sig)
    pushed = _write_leader_doc(m, doc, "leader: Artifact synced (%s)" % (sig or "?"), push=push)
    return dict(doc, ok=True, pushed=pushed, push_error=LEADER_PUSH_WHY[0] if push else "")


# signal: the lease is LEADER_TTL_MIN long; renewing it once it is 10 minutes old keeps it fresh with one write in six
# of the lease's minutes
def leader_turn(m=None, posts=None, session=None, push=True, renew_after_min=10, platform=None):
    """CL82, the orchestrator's stop: a local part runs -> the lease is renewed (when older than renew_after_min, so a
    turn does not push each time); none runs -> released (the owner's "no more parts are running"). Only the lease
    this session holds; nothing on a platform whose leader_role is not "local"."""
    pl = _platform(platform)
    if _rule("leader_role", pl) != "local":
        return {"ok": True, "action": "none", "note": "leader_role is %r here" % _rule("leader_role", pl)}
    me = str(session or whoami() or "")
    ldr = read_leader(m=m)
    if str(ldr.get("leader") or "") != "local" or (me and str(ldr.get("session_id") or "") != me):
        return {"ok": True, "action": "none", "note": "the lease is not this session's"}
    running = local_parts_running(_leader_posts(m, posts))
    if running:
        if ldr.get("active") and (ldr.get("age_min") or 0) < renew_after_min:
            return {"ok": True, "action": "kept", "note": "renewed %sm ago" % ldr.get("age_min")}
        return dict(leader_claim(m, session_id=me, active_parts=len(running), push=push, platform=pl), action="renewed")
    return dict(leader_release(m, push=push), action="released")


def artifact_here():
    """CL51 / R5 / Local-leader precedence: the Artifact is Claude Code web's alone (PLATFORM_RULES['artifact_steps']),
    AND is paused while a local orchestrator leads and a local part runs (CL82, the owner's "updated only when no more
    parts are running or the CLI orchestrator signs out"). $KIT_FORCE_ARTIFACT=1 overrides for explicit handoff sync."""
    if not _rule("artifact_steps"):
        return None
    if os.environ.get("KIT_FORCE_ARTIFACT") != "1" and artifact_sync_state()["paused"]:
        return None
    return attached_board()


def attached_board():
    """The Artifact this repo's board lives in, from config alone (CL13): {"url", "prefix"} or None.
    `kit.artifact: {"url": <claude.ai/artifact/...>, "prefix": "repos/<id>/"}` (or `"repo": "<id>"`) says the board is
    an attached board inside another project's Artifact (the kit repo's board lives in Harmonize's, under
    repos/board/); a claude.ai `board_url` is a board of its own (prefix ""). $KIT_ARTIFACT_URL / $KIT_ARTIFACT_PREFIX
    override both."""
    c = _kit_config()
    k = c.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    url = os.environ.get("KIT_ARTIFACT_URL") or str(a.get("url") or "")
    prefix = a.get("prefix")
    if prefix is None and a.get("repo"):
        prefix = "repos/%s/" % re.sub(r"[^a-z0-9_-]+", "-", str(a["repo"]).lower()).strip("-")
    if not url:
        for u in (CONFIG.get("board_url"), c.get("board_url"), (CONFIG.get("kit") or {}).get("artifact_url"), k.get("artifact_url")):
            if u and "claude.ai/" in str(u):
                url, prefix = str(u), prefix or ""
                break
    if not url:
        return None
    prefix = os.environ.get("KIT_ARTIFACT_PREFIX", prefix or "")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    return {"url": url.rstrip("/"), "prefix": prefix}


def _art_prefix():
    a = attached_board()
    return a["prefix"] if a else ""


def _art_key(coll_or_key):
    """`repos/board/posts/x` (the Artifact's path) -> `posts/x` (this copy's key); a key without the prefix is kept."""
    pre = _art_prefix()
    return coll_or_key[len(pre):] if pre and coll_or_key.startswith(pre) else coll_or_key


def artifact_url():
    a = attached_board()
    return a["url"] if a else ""


def local_board_url():
    """The local board server (the copy the scripts use), even when the config's board_url is the Artifact."""
    u = os.environ.get("KIT_BOARD_URL") or str(CONFIG.get("board_url") or "")
    if u and "claude.ai/" not in u:
        return u.rstrip("/")
    return "http://127.0.0.1:%d" % int(os.environ.get("KIT_BOARD_PORT") or (CONFIG.get("kit") or {}).get("board_port") or 8765)


def _base_path(coll, did):
    return os.path.join(_art_dir(), "base", coll, did + ".json")


def _read_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- CL91: the Artifact without the sync layer
# The owner's design (2026-11-29/30): no pull, load, reconcile, sync, pins or printed-call ledger. A web session
#   - reads what it needs with filtered, bounded ArtifactData reads to files (resume prints them: the posts changed
#     since this copy's newest, and the comments made since), then the kit takes those files into the local copy;
#   - writes its OWN post (and the comments it made) with plain ArtifactData calls: `kit.py artifact post <id>` prints
#     an `update` of the fields it changed, pinned to the version its last read or write reply gave (seen.json, which
#     the PostToolUse hook fills from each reply: kit_config.seen_record); a refused write re-reads that one document,
#     merges it field by field, and is retried once. No batch of other sessions' documents, no kit_docs mirroring.
# Git stays the record: web_takeover seeds the local copy from board-mirror and saves it back there.
# CL88: where install may have put the kit's hooks: the unified .kit/hooks/, then each runtime's own directory (install.py
# RUNTIME_HOOK_DIRS: Harmonize keeps them in .agents/hooks/kit/ only), besides any path the manifest records.
KIT_HOOK_DIRS = (".kit/hooks", ".agents/hooks/kit", ".claude/hooks/kit")


def _kc_candidates(root=None):
    """Every place kit_config.py may be, in order: the hook directories install writes, the paths .kit/manifest.json
    records for it (whatever directory install used), then the kit's own source tree (this repository)."""
    root = root or ROOT
    out = [os.path.join(root, d, "kit_config.py") for d in KIT_HOOK_DIRS]
    try:
        with open(os.path.join(root, ".kit", "manifest.json"), encoding="utf-8") as fh:
            mf = json.load(fh)
        out += [os.path.join(root, *k.split("/")) for k in sorted(mf if isinstance(mf, dict) else {})
                if k.rsplit("/", 1)[-1] == "kit_config.py" and ".." not in k.split("/")]
    except (OSError, ValueError):
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    out += [os.path.join(root, "kit", "hooks", "kit_config.py"),
            os.path.join(os.path.dirname(here), "kit", "hooks", "kit_config.py"), os.path.join(here, "hooks", "kit_config.py")]
    seen, res = set(), []
    for p in out:
        if os.path.normpath(p) not in seen:
            seen.add(os.path.normpath(p))
            res.append(p)
    return res


def _kc(root=None):
    """The kit's shared hook helpers (kit_config.py): the one board rule (CL91) and the versions the replies named,
    found wherever install put the hooks (CL88)."""
    root = root or ROOT
    looked = []
    for p in _kc_candidates(root):
        looked.append(os.path.relpath(p, root))
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_config_cl91", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "seen_record"):
                return mod
    raise Conflict("the kit's hooks/kit_config.py is missing (looked in %s): `python3 install.py . --update`"
                   % ", ".join(looked))


def board_up(who):
    """BW1 (the owner, 2026-12-04): before every kit command on the web, the local board server is checked and started
    again if it stopped (web_takeover.ensure_up: nothing when it is up, a line in the board's log when it was not), so no
    command fails on a stopped board. Said on stderr when it had to start it."""
    wt = os.path.join(ROOT, ".kit", "web_takeover.py")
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
        _board_request(url, "health")
        return True
    except Exception:
        pass
    if not _same_board(url, local_board_url()):
        # LG2 (Harmonize, 2026-12-04): a board named with --board-url that does not answer is not replaced by the
        # config's own board, started on its own port: the caller says it cannot reach the board it named
        return False
    wt = os.path.join(ROOT, ".kit", "web_takeover.py")
    if os.path.isfile(wt):
        spec = importlib.util.spec_from_file_location("kit_web_takeover", wt)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.start_board()
    try:
        _board_request(url, "health")
        return True
    except Exception:
        return False


_CLOSED = ("complete", "completed", "done", "dropped", "shipped", "merged", "closed")


def _status_rank(st):
    st = str(st or "").strip().lower()
    if not st:
        return None
    if st in _CLOSED:
        return 3
    if "review" in st:
        return 2
    if "progress" in st or st in ("running", "doing", "held", "blocked"):
        return 1
    return 0 if st in ("planned", "open", "todo", "queued") else None


def keep_newer(incoming, here):
    """CL51 (the 20:23Z overwrite: CL44's local part loaded the Artifact's older copies over 11 newer posts of the local
    board, CL43 back to planned): the copy a read writes here. The newer of the two by updated_at stands, with only the
    fields it lacks taken from the other; a status (or a done column) is never lowered."""
    if not isinstance(here, dict) or not isinstance(incoming, dict):
        return incoming if incoming is not None else here
    a, b = here.get("updated_at"), incoming.get("updated_at")
    newer_here = isinstance(a, str) and (not isinstance(b, str) or a > b)
    first, other = (here, incoming) if newer_here else (incoming, here)
    out = dict(first)
    for k, v in other.items():
        if k not in out:
            out[k] = v
    rh, ro = _status_rank(here.get("status")), _status_rank(out.get("status"))
    if rh is not None and (ro is None or ro < rh):
        out["status"] = here["status"]
    if here.get("column") == "done" and out.get("column") != "done":
        out["column"] = "done"
    return out


def _art_full(coll, did):
    """`posts`, `x` -> `repos/board/posts/x`: the key seen.json keeps (the Artifact's collection path and the id)."""
    return "%s%s/%s" % (_art_prefix(), coll, did)


def _sent_path(coll, did):
    return os.path.join(_art_dir(), "sent", coll, did + ".json")


ELSEWHERE = "elsewhere.json"


def _elsewhere():
    """BW1: the comments this copy took from git (the board server's reconcile every 15 s, a receive), never made here:
    `artifact post` never sends them (LR1's reviewer sent the orchestrator's acted note as its own, 2026-12-04 08:26)."""
    d = _read_json(os.path.join(_art_dir(), ELSEWHERE))
    return set(d.get("comments") or []) if isinstance(d, dict) else set()


def _mark_elsewhere(writes):
    """BW1: the comments a git copy brings that this board did not have: another session wrote them."""
    ids = [str(w.get("doc_id")) for w in writes if w.get("collection") == "comments" and w.get("new_here")]
    if not ids or not artifact_url():
        return
    have = _elsewhere()
    if set(ids) <= have:
        return
    os.makedirs(_art_dir(), exist_ok=True)
    write_doc(os.path.join(_art_dir(), ELSEWHERE), {"comments": sorted(have | set(ids))})


def _settled_base(coll, did, strip=lambda d: d):
    """The Artifact's copy as this session last knew it (what it read, or what it wrote and the reply confirmed)."""
    with contextlib.suppress(Conflict, OSError, ValueError):
        _settle_sent(_kc().seen_read(_art_dir()))
    return strip(_read_json(_base_path(coll, did)))


def _doc_data(doc):
    """A file ArtifactData's out_dir saved: the document's fields (a {id, version, data} wrapper is opened)."""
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
    for f in glob.glob(os.path.join(_art_dir(), "out", "fields", "*.json")):
        did = os.path.basename(f)[:-5]
        v = seen["versions"].get(_art_full("posts", did)) or {}
        if v.get("path") or float(v.get("at") or 0) < os.path.getmtime(f):
            continue                                  # not written yet (a read names a path; a write does not)
        data = _read_json(f) or {}
        base = _read_json(_base_path("posts", did))
        if isinstance(base, dict):
            write_doc(_base_path("posts", did), _apply_fields(base, data))
        os.replace(f, f[:-5] + ".landed")


def _settle_sent(seen):
    """What `artifact post` printed last becomes the base (the Artifact's copy) once the reply recorded it landed;
    a refused one is dropped (the base stays the copy last read)."""
    root = os.path.join(_art_dir(), "sent")
    for f in glob.glob(os.path.join(root, "*", "*.json")):
        coll, did = os.path.basename(os.path.dirname(f)), os.path.basename(f)[:-5]
        key = _art_full(coll, did)
        at = os.path.getmtime(f)
        ok = float((seen["versions"].get(key) or {}).get("at") or 0) >= at
        bad = float((seen["refused"].get(key) or {}).get("at") or 0) >= at
        if ok and not bad:
            os.makedirs(os.path.dirname(_base_path(coll, did)), exist_ok=True)
            os.replace(f, _base_path(coll, did))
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
    in_dir = in_dir or os.path.join(_art_dir(), "in")
    return [(coll, f) for coll in ART_COLLS
            for f in sorted(glob.glob(os.path.join(in_dir, *(_art_prefix() + coll).split("/"), "*.json")))]


def artifact_ingest(url=None, token=None, in_dir=None):
    """The files the session's reads saved (<in>/<prefix>posts|comments/*.json) into the local copy, then removed: a
    document changed here since its base is merged field by field (_merge_fields), any other is taken unless the copy
    here is newer (keep_newer). Each becomes the base. {"taken": n, "merged": n}."""
    url = url or local_board_url()
    if not _ensure_local_board(url):
        raise Conflict("no local board at %s (run `python3 -I .kit/web_takeover.py` first)" % url)
    token = _resolve_board_token(token)
    in_dir = in_dir or os.path.join(_art_dir(), "in")
    kc = _kc()
    seen = kc.seen_read(_art_dir())
    _settle_sent(seen)
    taken = merged = 0
    newest = {}
    files = _read_files(in_dir)
    for coll in ART_COLLS:
        for f in [x for c, x in files if c == coll]:
            did = os.path.basename(f)[:-5]
            remote = _doc_data(_read_json(f))
            if not isinstance(remote, dict):
                continue
            landed = os.path.join(_art_dir(), "out", "fields", did + ".landed")
            if coll == "posts" and os.path.exists(landed):
                remote = _apply_fields(remote, _read_json(landed))   # OF1: the pair's read came before its write
                with contextlib.suppress(OSError):
                    os.remove(landed)
            base = _read_json(_base_path(coll, did))
            d = _board_request(url, "doc/%s/%s" % (coll, urllib.parse.quote(did, safe="")), token=token)
            local = d["data"] if d.get("exists") else None
            if isinstance(local, dict) and isinstance(base, dict) and local != base:
                new = _merge_fields(remote, local, base)
                merged += 1
            else:
                new = keep_newer(remote, local)
                taken += new != local
            if new != local:
                _board_request(url, "db/batch", {"writes": [{"op": "set", "collection": coll, "doc_id": did, "data": new,
                                                             "if_version": d.get("version", 0)}], "sync": True}, token=token)
            os.makedirs(os.path.dirname(_base_path(coll, did)), exist_ok=True)
            write_doc(_base_path(coll, did), remote)
            stamp = str(remote.get("updated_at" if coll == "posts" else "created_at") or "")[:19]
            if stamp and stamp + "Z" > newest.get(coll, ""):
                newest[coll] = stamp + "Z"
            with contextlib.suppress(OSError):
                os.remove(f)
    seen = kc.seen_read(_art_dir())
    if not files:                                # nothing read: no mark moves, and the copy is no fresher
        return {"taken": 0, "merged": 0}
    marks = seen.get("read_mark") if isinstance(seen.get("read_mark"), dict) else {}
    for coll, stamp in newest.items():           # the next read starts after what this one brought
        if stamp > str(marks.get(coll) or ""):
            marks[coll] = stamp
    seen["read_mark"] = marks
    seen["read_at"] = time.time()
    seen.setdefault("since", _now_z())
    write_doc(os.path.join(_art_dir(), kc.SEEN), seen)
    return {"taken": taken, "merged": merged}


def _newest(url, token, coll, field):
    """The newest stamp of the copy's own documents: the cards (`_` ids) are left out, the local server makes and
    stamps them itself when it starts."""
    best = ""
    for row in (_board_request(url, "db/%s" % coll, token=token).get("docs") or []):
        if str(row.get("id") or "").startswith("_") or str((row.get("data") or {}).get("post_id") or "").startswith("_"):
            continue
        v = (row.get("data") or {}).get(field)
        if isinstance(v, str) and v > best:
            best = v
    return best


def read_calls(url=None, token=None):
    """CL91: the board read a session starts from, as ArtifactData tool inputs: the posts changed and the comments made
    since this copy last read the Artifact (its first time: since the newest of its git seed), filtered, bounded, to
    files (the guard's one rule). The mark is kept in seen.json: the copy's own writes never move it."""
    board = artifact_url()
    url = url or local_board_url()
    token = _resolve_board_token(token)
    d = os.path.join(_art_dir(), "in")
    kc = _kc()
    seen = kc.seen_read(_art_dir())
    marks = seen.get("read_mark") if isinstance(seen.get("read_mark"), dict) else {}
    out = []
    for coll, field in (("posts", "updated_at"), ("comments", "created_at")):
        since = str(marks.get(coll) or "")
        if not since:
            with contextlib.suppress(Exception):
                since = _newest(url, token, coll, field)
            since = since[:19] + "Z" if since else "2000-01-01T00:00:00Z"
            marks[coll] = since
        out.append({"action": "query", "url": board, "collection": _art_prefix() + coll,
                    "query": {"where": [[field, ">", since]], "limit": 1000}, "out_dir": d})
    seen["read_mark"] = marks
    seen.setdefault("since", _now_z())                # what this copy makes from now on is this session's own
    write_doc(os.path.join(_art_dir(), kc.SEEN), seen)
    return out


def read_due():
    """'' when this copy was read from the Artifact in the last kit.artifact.fresh_min minutes (15), else why not.
    Gated by PLATFORM_RULES['stale_gate']; $KIT_STALE_OK=1 reads the copy anyway."""
    if not _rule("stale_gate") or not artifact_here() or os.environ.get("KIT_STALE_OK"):
        return ""
    k = _kit_config().get("kit") or {}
    try:
        # measured: 2026-12-04, the board changes inside 92 of 100 fifteen-minute stretches while people work (1093
        # timestamps; measure_limits.py board_gaps): an Artifact copy older than 15 minutes has most likely missed a change
        cap = float(((k.get("artifact") if isinstance(k.get("artifact"), dict) else {}) or {}).get("fresh_min", 15))
    except (TypeError, ValueError):
        cap = 15.0
    try:
        at = float(_kc().seen_read(_art_dir()).get("read_at") or 0)
    except (Conflict, OSError, ValueError):
        at = 0
    if at and (time.time() - at) / 60.0 <= cap:
        return ""
    return "this copy of the Artifact board (%s) was %s" % (
        artifact_url(), "not read in this container" if not at else "read %d min ago" % ((time.time() - at) / 60))


stale_copy = read_due


def mcp_query_of(c):
    """The same read as the MCP tool `db_query` takes it (a session with no ArtifactData tool; its reply hook saves the
    documents where out_dir would, kit_config.save_mcp_docs), or None for any call but a query."""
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
    for c in calls:
        lines.append("- `ArtifactData` %s" % json.dumps(c, ensure_ascii=False))
        m = mcp_query_of(c)
        if m:
            lines.append("  no ArtifactData tool here: `mcp__claude-artifacts__db_query` %s" % json.dumps(m, ensure_ascii=False))
    return "\n".join(lines) + "\n\nThen: %s\n" % then


def mark_new_post(pid):
    """The owner, 2026-12-02: a post made here is new: its first write is a create with no read before it (a clash
    with a post already on the Artifact is refused there, and the refusal re-reads that one document)."""
    try:
        kc, base_dir = _kc(), _art_dir()
        seen = kc.seen_read(base_dir)
        seen.setdefault("absent", {})[_art_full("posts", pid)] = time.time()
        write_doc(os.path.join(base_dir, kc.SEEN), seen)
    except Exception:  # noqa: BLE001 - only a saved read is lost: artifact post then reads first, as before
        pass


# measured: CB1 on the live board, 2026-12-04: the Artifact refused an `in` filter of 31 values (where_in_too_long)
ART_IN_MAX = 30       # CB1: the Artifact's `in` filter holds at most 30 values (live board: where_in_too_long)
# measured: the ArtifactData API refuses a batch of more than 50 writes (its schema: writes maxItems 50)
ART_BATCH_MAX = 50    # an ArtifactData batch holds at most 50 writes


def _post_plan(pid, seen, url, token, again=False):
    """CL91, one post: what `artifact post` sends for it. {"stop": text} (refused twice: nothing), {"read": call} (its
    version is not known here, or a refusal named none: read that one document first), else {"calls": [...]} (its
    pinned write, possibly none)."""
    kc, base_dir = _kc(), _art_dir()
    board, pre = artifact_url(), _art_prefix()
    key = _art_full("posts", pid)
    ref = seen["refused"].get(key) or {}
    vrec = seen["versions"].get(key) or {}
    if again and ref:                                 # the owner's or the session's choice: one more re-read
        ref["n"] = 1
        write_doc(os.path.join(base_dir, kc.SEEN), seen)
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
            write_doc(os.path.join(base_dir, kc.SEEN), seen)
    get = {"action": "get", "url": board, "collection": pre + "posts", "doc_id": pid, "out_dir": os.path.join(base_dir, "in")}
    if ref and float(ref.get("at") or 0) > float(vrec.get("at") or 0):
        return {"read": get, "why": "refused"}
    absent = float((seen.get("absent") or {}).get(key) or 0)
    asked = float((seen.get("asked") or {}).get(key) or 0)
    if asked and float(seen.get("read_at") or 0) > asked:
        absent = max(absent, float(seen["read_at"]))  # CB1: the shared read was made and did not bring this post
    if not vrec and not os.path.exists(_base_path("posts", pid)) and absent <= float(ref.get("at") or 0):
        # no version known here (a fresh container): read that one document first, never a blind write it refuses
        return {"read": get, "why": "unknown"}
    d = _board_request(url, "doc/posts/%s" % urllib.parse.quote(pid, safe=""), token=token)
    if not d.get("exists"):
        raise Conflict("no post %s in the local copy" % pid)
    local = d.get("data") or {}
    base = _read_json(_base_path("posts", pid))
    if isinstance(base, dict):
        delta = {k: v for k, v in local.items() if base.get(k, _MISSING) != v}
        delta.update({k: {"__delete__": True} for k in base if k not in local})
    else:
        delta = None
    # NL1: after a refusal that named the version, only my own changed fields go, pinned to it: theirs stand (CL91 I2)
    if delta is not None and not delta:
        return {"calls": [], "local": local}
    sent = _sent_path("posts", pid)
    os.makedirs(os.path.dirname(sent), exist_ok=True)
    write_doc(sent, local)
    f = os.path.join(base_dir, "out", "posts", pid + ".json")
    os.makedirs(os.path.dirname(f), exist_ok=True)
    write_doc(f, local if delta is None else delta)
    c = {"action": "set" if delta is None and not vrec else "update", "url": board, "collection": pre + "posts",
         "doc_id": pid, "file_path": f}
    if vrec.get("version"):
        c["if_version"] = int(vrec["version"])
        if delta is None:                              # read, never based here: send the fields as an update
            c["action"] = "update"
    return {"calls": [c], "local": local}


def _comment_calls(pids, seen, url, token):
    """CL91: the comments this session made under these posts since its first read, each a create (`set`)."""
    board, pre, base_dir = artifact_url(), _art_prefix(), _art_dir()
    since = str(seen.get("since") or "")
    elsewhere = _elsewhere()
    want = set(pids)
    calls = []
    for row in (_board_request(url, "db/comments", token=token).get("docs") or []):
        cd, cid = row.get("data") or {}, str(row.get("id") or "")
        if cd.get("post_id") not in want or os.path.exists(_base_path("comments", cid)) or \
                os.path.exists(_sent_path("comments", cid)) or _art_full("comments", cid) in seen["versions"]:
            continue
        if cid in elsewhere or _art_full("comments", cid) in seen["refused"]:
            continue                                   # BW1: another session's (it came through git), or refused once
        if not since or str(cd.get("created_at") or "") < since:
            continue                                   # older than this container's first read: not made here
        sent = _sent_path("comments", cid)
        os.makedirs(os.path.dirname(sent), exist_ok=True)
        write_doc(sent, cd)
        f = os.path.join(base_dir, "out", "comments", cid + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        write_doc(f, cd)
        calls.append({"action": "set", "url": board, "collection": pre + "comments", "doc_id": cid, "file_path": f})
    return calls


def read_calls_for(posts):
    """CB1: the fewest reads that bring these posts' versions: one `query` per 30 posts, filtered on their
    `created_at` (the Artifact filters on a field, never on the document id; a post never changes its created_at),
    and a `get` only for a post with no created_at. posts: [(pid, local fields or None)]."""
    board, pre, out = artifact_url(), _art_prefix(), os.path.join(_art_dir(), "in")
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
    url = url or local_board_url()
    if not artifact_url():
        raise Conflict("no Artifact board in this repo's config: the local board is the board")
    if not _ensure_local_board(url):
        raise Conflict("no local board at %s (run `python3 -I .kit/web_takeover.py` first)" % url)
    token = _resolve_board_token(token)
    kc, base_dir = _kc(), _art_dir()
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
        write_doc(os.path.join(base_dir, kc.SEEN), seen)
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
    board, pre, base_dir = artifact_url(), _art_prefix(), _art_dir()
    if not board:
        raise Conflict("no Artifact board in this repo's config: the local board is the board")
    items = [(pid, dict(f or {}), tuple(d or ())) for pid, f, d in items if pid]
    if not items:
        return "", []
    writes = []
    for pid, fields, drop in items:
        data = dict(fields, **{k: {"__delete__": True} for k in drop})
        f = os.path.join(base_dir, "out", "fields", pid + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        write_doc(f, data)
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
        reads = read_calls_for([(pid, local.get(pid) or _read_json(_base_path("posts", pid)) or {}) for pid, _, _ in items])
    wc = batch_calls(writes)
    if url:                                           # the comments made here under them: their own creates (CB1)
        try:
            kc = _kc()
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
        d = _board_request(url, "doc/%s/%s" % (coll, urllib.parse.quote(did, safe="")), token=token)
    except Exception:  # noqa: BLE001 - no created_at known: that post is read with a `get`
        return None
    return d.get("data") if d.get("exists") else None


def launch_mark(pid, prompt, inline=None):
    """CL30: the mark `kit.py launch --web` leaves for the orchestrator guard (this part's create_session may go out);
    prompt None removes it (the second half, --session-id, ran)."""
    p = os.path.join(ROOT, ".kit", "run", "launch", pid + ".json")
    if prompt is None:
        try:
            os.remove(p)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    write_doc(p, dict({"prompt": prompt, "at": time.time()}, **({"inline": inline} if inline else {})))


WELCOME_RUNTIMES = ("agy", "claude-cli", "claude", "arena", "generic")

_RUNTIME_LABELS = {
    "agy": "agy local",
    "claude-cli": "Claude Code CLI local",
    "claude": "Claude Code Web",
    "arena": "Arena / embedded preview",
    "generic": "local CLI",
}


def welcome_comment_id(runtime):
    if runtime not in WELCOME_RUNTIMES:
        raise ValueError("Unsupported runtime %r (expected one of %s)" % (runtime, ", ".join(WELCOME_RUNTIMES)))
    return "welcome-%s-1" % runtime


def _resolve_memory_dir(explicit=None):
    if explicit:
        return explicit if os.path.isabs(explicit) else os.path.join(ROOT, explicit)
    cfg_md = (CONFIG.get("kit") or {}).get("memory_dir")
    if cfg_md:
        return cfg_md if os.path.isabs(cfg_md) else os.path.join(ROOT, cfg_md)
    for cand in (".board/memory", ".story"):
        p = os.path.join(ROOT, cand)
        if os.path.isdir(p):
            return p
    return os.path.join(ROOT, ".board", "memory")


def _read_welcome_memory(memory_dir):
    """Read state/*.md (title, priority, Next:, Blocked by:, Runs in:) and awaits.md bullets."""
    projects = []
    state_dir = os.path.join(memory_dir, "state")
    if os.path.isdir(state_dir):
        for path in sorted(glob.glob(os.path.join(state_dir, "*.md"))):
            wid = os.path.basename(path)[:-3]
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except OSError:
                continue
            title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), wid)
            nxt = next((line[5:].strip() for line in text.splitlines() if line.startswith("Next:")), "")
            pm = re.search(r"^Priority:\s*([123])", text, re.M)
            prio = int(pm.group(1)) if pm else 2
            bm = re.search(r"^Blocked by:\s*(.+)$", text, re.M | re.I)
            blockers = [b.strip() for b in bm.group(1).split(",") if b.strip() and b.strip().lower() != "none"] if bm else []
            rm = re.search(r"^Runs in:\s*(.+)$", text, re.M | re.I)
            runner = rm.group(1).strip() if rm else ""
            projects.append({
                "id": wid,
                "title": title,
                "next": nxt,
                "priority": prio,
                "blocked_by": blockers,
                "runner": runner,
            })
    projects.sort(key=lambda p: (p["priority"], p["id"]))

    awaits = []
    awaits_ids = set()
    awaits_path = os.path.join(memory_dir, "awaits.md")
    if os.path.isfile(awaits_path):
        try:
            with open(awaits_path, encoding="utf-8") as fh:
                for line in fh:
                    s = line.strip()
                    if s.startswith("- ") or s.startswith("* "):
                        item = s[2:].strip()
                        if item:
                            awaits.append(item)
                            m_id = re.match(r"^\[([^\]]+)\]", item)
                            if m_id:
                                awaits_ids.add(m_id.group(1).strip())
        except OSError:
            pass
    return projects, awaits, awaits_ids


def _runtime_capability_lines(runtime, board_url, cmd, mem_rel):
    if runtime == "agy":
        return [
            "- **Local board + phone access:** served by `board_server.py` at `%s` with Tailscale/PWA access (Android Private DNS / NextDNS users: use the direct Tailscale IP link if `*.ts.net` does not resolve)." % board_url,
            "- **One-word launcher:** type `%s` in any terminal to start the board, print your link, and launch `agy --mode auto` with `kit_guard.py` (unattended mode — destructive commands stay blocked)." % cmd,
            "- **Live forwarding & parallel workers:** a `flash_lite` clerk auto-forwards your comments, Likes, and tapped answers; parallel git-worktree subagents (`Workspace=\"share\"`) isolate each part's edits.",
            "- **Warm Git sync:** `kit.py receive` / `kit.py publish` sync board state cleanly with other runtimes.",
        ]
    if runtime == "claude-cli":
        return [
            "- **Local board + phone access:** served by `board_server.py` at `%s` with Tailscale/PWA access (Android Private DNS / NextDNS users: use the direct Tailscale IP link if `*.ts.net` does not resolve)." % board_url,
            "- **One-word launcher:** type `%s` in any terminal to start the board, print your link, and open Claude Code (every check off once you accepted Claude Code's bypass mode yourself, else auto: `kit.py permission-mode`) as the orchestrator, with `kit_guard.py` guarding every command (destructive commands stay blocked); `%s --agy` opens agy instead." % (cmd, cmd),
            "- **Live forwarding & parallel workers:** a background listener wakes the orchestrator (0 tokens while waiting) on your comments, 👍 Likes, and tapped answers and passes them to the part that wrote the post; parts run as subagents in their own git worktrees.",
            "- **Warm Git sync:** `kit.py receive` / `kit.py publish` sync board state cleanly with other runtimes.",
        ]
    if runtime == "claude":
        return [
            "- **Cloud Artifact board:** hosted on `claude.ai` (`%s`) with `window.storage` persistence." % board_url,
            "- **Auto-wakeup on comment:** comments and Likes wake the clerk/orchestrator automatically.",
            "- **Cloud subagents & hybrid bridge:** remote subagents run parts in parallel, and the `board-mirror` Git bridge (`kit.py sync` / `git_watch.py`) connects local computer runners.",
        ]
    if runtime == "arena":
        return [
            "- **Embedded preview mode:** runs `board_server.py --preview --embed-mode` (`KIT_EMBED_PREVIEW=1`) at `%s` with zero-config sandbox proxy binding, auto-seeded `_orchestrator`, cookie-independent `X-Kit-Token` unlock, 5s change polling, and iframe-safe Copy Markdown / `/_api/export` Share fallback." % board_url,
            "- **30-min live listener + Pull-on-turn (no background clerk / no auto-wake across turns):** during an active turn, `board_cli.py comments wait --timeout 1750` catches your comments and Likes live for ~29 minutes without needing `.` in chat. Once a turn ends, there is no 0-token background wake — ping the Arena chat (e.g. `.`) whenever you want the agent to read `board_cli.py inbox` and reply.",
            "- **Handoff:** warm Git sync (`kit.py receive` / `kit.py publish`) when a remote is configured, or a downloadable patch/zip when the sandbox has no push credentials.",
        ]
    return [
        "- **Local board server:** served by `board_server.py` at `%s`, driven via `board_cli.py` (manual or polled)." % board_url,
        "- **Memory & handoff:** project state lives in `%s/`, and warm Git sync (`kit.py receive` / `kit.py publish`) shares board state across runtimes." % mem_rel,
    ]


def _runtime_setup_line(runtime):
    if runtime == "agy":
        return "Local `computer` runner is ready out of the box in this `agy` session (clerk active, worktree subagents available)."
    if runtime == "claude-cli":
        return "Local `computer` runner is ready out of the box in this Claude Code session (listener active, worktree subagents available)."
    if runtime == "claude":
        return "`cloud` runner is ready in Claude Code Web; connect a `computer` runner via `board-mirror` + `git_watch.py` if local execution is needed."
    if runtime == "arena":
        return "Embedded preview (`--embed-mode`) is active; pull-on-turn workflow is ready (reply in Arena chat to trigger the next turn)."
    return "Local CLI runner (`board_cli.py`) is ready; poll or run `kit.py` commands between turns."


def render_welcome(runtime=None, project=None, board_url=None, memory_dir=None, cmd=None, talk=None):
    """Render a two-layer (universal + runtime-specific) welcome message for _orchestrator."""
    rt = runtime or (CONFIG.get("kit") or {}).get("runtime") or "agy"
    if rt in ("both", "local"):
        rt = "agy"
    if rt not in WELCOME_RUNTIMES:
        raise ValueError("Unsupported runtime %r (expected one of %s)" % (rt, ", ".join(WELCOME_RUNTIMES)))
    proj = project or CONFIG.get("project") or os.path.basename(ROOT)
    url = _resolve_board_url(board_url)
    mdir = _resolve_memory_dir(memory_dir)
    mem_rel = os.path.relpath(mdir, ROOT) if os.path.commonpath([os.path.abspath(mdir), os.path.abspath(ROOT)]) == os.path.abspath(ROOT) else mdir
    launcher = cmd or (CONFIG.get("kit") or {}).get("cmd") or "./.kit/up"
    projects, awaits, awaits_ids = _read_welcome_memory(mdir)

    lines = [
        "# Welcome to the %s board (%s)" % (proj, _RUNTIME_LABELS[rt]),
        "",
        "## 1. What the board does",
        "- Columns: **`todo`** (for you to do), **`question`** (choices for you), **`info`** (reports & news), and **`done`** (finished).",
        "- Commenting under any post reaches the agent that wrote it and replies come back in that thread; `question` posts support one-tap answers; priorities run `P1`–`P3`.",
        "- The **\"Where we are\"** card at the top tracks every workstream, and this **`_orchestrator`** thread (\"Ask the orchestrator\") is for anything not tied to one post.",
        "",
        "## 2. How this runtime works (`%s`)" % rt,
    ]
    lines.extend(_runtime_capability_lines(rt, url, launcher, mem_rel))

    lines.extend(["", "## 3. Everything open now"])
    if projects:
        for p in projects:
            nxt = p["next"] or "(no next step recorded)"
            extra = " _(blocked by: %s)_" % ", ".join(p["blocked_by"]) if p["blocked_by"] else ""
            lines.append("- **%s** (`P%d`): %s%s" % (p["title"], p["priority"], nxt, extra))
    else:
        lines.append("- No open workstreams recorded in `%s/state/` yet." % mem_rel)
    if awaits:
        lines.append("")
        lines.append("**Waiting on you (`awaits.md`):**")
        for item in awaits:
            lines.append("- %s" % item)

    lines.extend([
        "",
        "## 4. Setup & runners",
        "- " + _runtime_setup_line(rt),
        "",
        "## 5. What can run now",
    ])
    runnable = [p for p in projects if p["next"] and not p["blocked_by"] and p["id"] not in awaits_ids]
    if runnable:
        for p in runnable:
            lines.append("- **%s** (`P%d`): %s" % (p["title"], p["priority"], p["next"]))
    else:
        lines.append("- Ready for your next instruction — tell me which task to start.")
    dl = device_line()
    if dl:
        lines.append("- " + dl + " Past that, steps wait their turn instead of crashing the computer.")
    g = _post_gate()
    lines.extend(["", "These start now; say which to hold." if g and g.autonomy(_kit_config()) == "full_auto" else
                  "A Like on this message launches them all; or tell me which."])
    return "\n".join(lines) + "\n"


def post_welcome(runtime=None, url=None, token=None, project=None, memory_dir=None, cmd=None, talk=None, at=None):
    """Render and idempotently post welcome-<runtime>-1 under _orchestrator."""
    rt = runtime or (CONFIG.get("kit") or {}).get("runtime") or "agy"
    if rt in ("both", "local"):
        rt = "agy"
    cid = welcome_comment_id(rt)
    text = render_welcome(runtime=rt, project=project, board_url=url, memory_dir=memory_dir, cmd=cmd, talk=talk)
    burl = _resolve_board_url(url)
    tok = _resolve_board_token(token)
    existing = _board_request(burl, "doc/comments/" + urllib.parse.quote(cid, safe=""), token=tok)
    if existing.get("exists"):
        return {"id": cid, "runtime": rt, "posted": False, "status": "already exists", "version": existing.get("version")}
    doc = {
        "post_id": "_orchestrator",
        "from": "orchestrator",
        "runtime": rt,
        "text": text,
        "created_at": at or zstamp(datetime.now(timezone.utc)),
    }
    try:
        res = _board_request(
            burl,
            "db/comments/" + urllib.parse.quote(cid, safe=""),
            {"data": doc, "if_version": 0},
            token=tok,
            method="PUT",
        )
        return {"id": cid, "runtime": rt, "posted": True, "status": "posted", "version": res.get("version")}
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return {"id": cid, "runtime": rt, "posted": False, "status": "already exists"}
        raise


# ---------------------------------------------------------------- init / commit
def git(m, *args):
    return subprocess.run(["git", "-C", m] + list(args), capture_output=True, text=True)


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
    if _TEST_GUARD:     # CL48: a test run writes a board's git copy under a temp folder only
        _TEST_GUARD.check_path(m, "to a board's git copy")
    if os.path.exists(os.path.join(m, ".git")):
        br = git(m, "symbolic-ref", "--short", "HEAD").stdout.strip() or BRANCH
        return "init: mirror already exists at %s (branch %s). Next: python3 -I .kit/kit.py sync-db --commit" % (m, br)
    subprocess.run(["git", "-C", ROOT, "fetch", "origin", BRANCH], capture_output=True)
    has = subprocess.run(["git", "-C", ROOT, "rev-parse", "--verify", "origin/" + BRANCH], capture_output=True).returncode == 0
    if has:
        r = subprocess.run(["git", "-C", ROOT, "worktree", "add", "-B", BRANCH, m, "origin/" + BRANCH], capture_output=True, text=True)
        src = "origin/" + BRANCH
    elif subprocess.run(["git", "-C", ROOT, "rev-parse", "--verify", "--quiet", "refs/heads/" + BRANCH], capture_output=True).returncode == 0:
        r = subprocess.run(["git", "-C", ROOT, "worktree", "add", m, BRANCH], capture_output=True, text=True)     # made here, never pushed
        src = "the local branch " + BRANCH
    else:
        r = subprocess.run(["git", "-C", ROOT, "worktree", "add", "--orphan", "-b", BRANCH, m], capture_output=True, text=True)
        src = "new orphan branch " + BRANCH
        if r.returncode != 0:                                 # git before 2.42 has no --orphan here (Debian 12: 2.39)
            for c in (["-C", ROOT, "worktree", "add", "--detach", "--no-checkout", m, "HEAD"],
                      ["-C", m, "symbolic-ref", "HEAD", "refs/heads/" + BRANCH], ["-C", m, "read-tree", "--empty"]):
                r = subprocess.run(["git"] + c, capture_output=True, text=True)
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
    root = root or ROOT
    st = _read_json(os.path.join(root, ".claude", "settings.json"))
    cfg = _read_json(os.path.join(root, ".kit", "config.json")) or {}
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
    we = ((cfg if cfg is not None else _kit_config()).get("kit") or {}).get("web_env") or {}
    return we if we.get("on", True) and we else {}


def web_env_call(we, cfg=None):
    """The create_environment call the orchestrator makes once, on the owner's Like (never in chat)."""
    cfg = cfg if cfg is not None else _kit_config()
    return {"name": we.get("name") or _slug(cfg.get("project") or "project"), "scope": "personal",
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
        posts, comments = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"))
    if WEB_ENV_POST not in (posts or {}):
        return "unasked", ("Web environment for %s not created yet: post the question once, `python3 -I .kit/kit.py "
                           "web-env ask` (the owner's Like on it is the go; never ask in chat)."
                           % ", ".join(we.get("repos") or []))
    liked = any(c.get("like") and c.get("post_id") == WEB_ENV_POST and c.get("from") in ("owner", None)
                for c in (comments or {}).values())
    if not liked:
        return "asked", ""          # an open question post: resume lists it with the others
    return "liked", ("The owner liked %s: make the claude-code-remote `create_environment` call `python3 -I .kit/kit.py "
                     "web-env` prints (once), then `python3 -I .kit/kit.py web-env --id <its env_ id>`." % WEB_ENV_POST)


def web_env_cmd(action=None, env_id=None):
    """`kit.py web-env [ask] [--id env_...]`. Returns (text, rc)."""
    p = os.path.join(ROOT, ".kit", "config.json")
    cfg = _read_json(p) or {}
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
               "default": "Like: create it", "body": "\n".join(body), "posted_at": _now_z(), "created_at": _now_z()}
        ok = _board_write("set", "posts", WEB_ENV_POST, doc)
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
    root = root or ROOT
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
            r = subprocess.run(["git", "clone", "-q", "https://github.com/%s.git" % gh, dest],
                               capture_output=True, text=True, timeout=600)
            ok = r.returncode == 0
        else:
            ok = False
        if not ok:
            out += ["1. Make this call (Claude Code on the web; on a computer, clone it yourself):",
                    "   `mcp__claude-code-remote__add_repo` {\"owner\": \"%s\", \"repo\": \"%s\", \"access\": \"read\"}"
                    % (owner, repo),
                    "   (\"push\" only if this session must push to it).",
                    "2. Then run this command again: it clones %s into %s and records it." % (gh, dest)]
            return "\n".join(out), 1
        out.append("cloned: %s -> %s" % (gh, dest))
    else:
        out.append("clone: %s (already there)" % dest)
    p = os.path.join(root, ".kit", "config.json")
    cfg = _read_json(p)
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


# ---------------------------------------------------------------- CL38: branches fully on the trunk, swept
KEEP_BRANCHES = ("board-mirror", "kit-usage")


def merged_branches(root=None, delete=False):
    """`kit.py branches [--delete]`: origin's branches whose every commit is on origin/<trunk> (a part's `cl<N>`, an
    old `part-<post>`), listed; with --delete, removed from origin in one push. The trunk, the board mirror, the usage
    ledger and the branch checked out here are never touched; a branch with a commit not on the trunk is kept and
    named. Returns (text, rc)."""
    root = root or ROOT

    def g(*a):
        return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=300)
    cfg = _read_json(os.path.join(root, ".kit", "config.json")) or {}
    trunk = str((cfg.get("kit") or {}).get("main_branch") or "main")
    keep = {trunk, "HEAD", (cfg.get("mirror") or {}).get("branch") or "board-mirror"} | set(KEEP_BRANCHES)
    keep.add(g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip())
    try:              # a part still at work keeps its branch, even fully merged (it pushes there again)
        busy = {str(p.get("branch")) for p in _all_posts().values() if isinstance(p, dict) and p.get("branch")
                and str(p.get("status") or "").lower() not in ("done", "dropped")}
        keep |= busy | {"part-" + _slug(pid, 60) for pid, p in _all_posts().items() if isinstance(p, dict)
                        and str(p.get("status") or "").lower() not in ("done", "dropped") and p.get("branch")}
    except Exception:
        pass
    if g("fetch", "-q", "--prune", "origin").returncode:
        return "branches: cannot fetch origin", 1
    names = [x[len("origin/"):] for x in g("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").stdout.split()
             if x.startswith("origin/")]
    done_, kept = [], []
    for b in sorted(names):
        if b in keep:
            continue
        (done_ if g("merge-base", "--is-ancestor", "origin/" + b, "origin/" + trunk).returncode == 0 else kept).append(b)
    out = ["# Branches on origin (%d): %d fully on %s, %d with work not on it" % (len(names), len(done_), trunk, len(kept)),
           "fully on %s: %s" % (trunk, " ".join(done_) or "none"),
           "kept (work not on %s): %s" % (trunk, " ".join(kept) or "none")]
    if not delete:
        out.append("Delete those fully on %s: `python3 -I .kit/kit.py branches --delete` (the owner's go)." % trunk)
        return "\n".join(out), 0
    if not done_:
        return "\n".join(out + ["nothing to delete"]), 0
    r = g("push", "origin", "--delete", *done_)
    if r.returncode:
        return "\n".join(out + ["delete failed: %s" % (r.stderr or r.stdout).strip()[-300:]]), 1
    return "\n".join(out + ["deleted %d branch(es) from origin" % len(done_)]), 0


def whoami(name=""):
    """`kit.py whoami [name]`: the session id a post's session_id names. A Claude Code web session: `session_<id>`
    (from CLAUDE_CODE_REMOTE_SESSION_ID `cse_<id>`, the id send_message and get_session take); else KIT_SESSION_ID;
    else CLAUDE_CODE_SESSION_ID (a CLI session's real id); else the name given (`claude --bg -n <name>`, no id known);
    else nothing (O55: never a made-up id)."""
    rid = os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or ""
    if rid:
        return "session_" + rid.split("_", 1)[1] if rid.startswith("cse_") else rid
    return os.environ.get("KIT_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or name or ""


# CL49: a part reports to the orchestrator that started it, on the device that started it, unless another claimed it.
# A fixed name (`<slug>-orchestrator`) matched dead sessions on another computer; the post now records its owner.
OWNER_KEYS = ("orchestrator", "orchestrator_name", "orchestrator_device")
REVIEW_OWNER_KEYS = ("review_orchestrator", "review_orchestrator_name", "review_orchestrator_device")


def my_device():
    """The device this session runs on: `web` for a Claude Code cloud session (send_message reaches it by its id from
    anywhere), else KIT_DEVICE, else the host name."""
    if _platform() == "web":
        return "web"
    if os.environ.get("KIT_DEVICE"):
        return os.environ["KIT_DEVICE"]
    import socket
    return socket.gethostname() or "unknown"


def orchestrator_here():
    """This orchestrator's address as a post records it: {orchestrator: its id (whoami), orchestrator_name: the session
    name a CLI SendMessage takes, orchestrator_device}. Empty when no id is known (never a made-up one)."""
    slug = _slug(_kit_config().get("project") or "project")
    dev = my_device()
    name = "" if dev == "web" else "%s-orchestrator" % slug
    addr = whoami(name)
    if not addr:
        return {}
    return {"orchestrator": addr, "orchestrator_name": name or addr, "orchestrator_device": dev}


def step_owner(p, posts=None, review=False):
    """Who a step's part (review=True: its review) reports to: {address, name, device, how}. The post's own record
    (written by `launch`, `review` or `claim`); a post from before CL49 has none: the board's `_orchestrator`."""
    p = p if isinstance(p, dict) else {}
    if review and p.get("review_orchestrator"):
        return {"address": str(p["review_orchestrator"]), "name": str(p.get("review_orchestrator_name") or p["review_orchestrator"]),
                "device": str(p.get("review_orchestrator_device") or ""), "how": "it launched the review"}
    if p.get("orchestrator"):
        return {"address": str(p["orchestrator"]), "name": str(p.get("orchestrator_name") or p["orchestrator"]),
                "device": str(p.get("orchestrator_device") or ""),
                "how": "it claimed the step" if p.get("claimed_at") else "it launched the step"}
    o = (posts or {}).get("_orchestrator") if isinstance(posts, dict) else None
    o = o if isinstance(o, dict) else {}
    sid = str(o.get("session_id") or "")
    return {"address": sid, "name": sid, "device": str(o.get("device") or ""),
            "how": "no owner on the post (launched before CL49): the board's orchestrator" if sid else "nobody named"}


def report_lines(pid, p, posts=None, review=False):
    """`resume`'s "Where you report": the step's owner now, how to reach that one session, and what to do when it fails."""
    o = step_owner(p, posts, review=review)
    who = "your review" if review else "your step"
    if not o["address"]:
        return ["", "## Where you report", "- No orchestrator owns %s and the board names none: `python3 -I .kit/kit.py unreached %s "
                "--why \"no owner named\"`, then say so in your post; do not wait." % (who, pid), LAST_MESSAGE_LINE]
    dev, here = o["device"], my_device()
    rfmt = _rule("reply_format")
    if dev == "web" or o["address"].startswith(("session_", "cse_")):
        how = "`send_message` (claude-code-remote) with `session_id` `%s`" % o["address"]
    elif rfmt == "agy":
        how = "`send_message` to `%s`" % o["address"]
    elif rfmt == "none":
        how = "the board post (no inter-session message tool on this platform)"
    elif dev and dev != here:
        how = ("`SendMessage` to `%s`, only the row of device `%s` (a Remote Control row of that machine); a row of another "
               "machine with the same name is NOT it" % (o["name"], dev))
    else:
        how = ("`SendMessage` to `%s`, the session on this computer (`%s`); a row of another machine, or a cloud row, with the "
               "same name is NOT it" % (o["name"], here))
    return ["", "## Where you report",
            "- The orchestrator that owns %s: `%s`%s, device `%s` (%s)." % (
                who, o["address"], (" (session name `%s`)" % o["name"]) if o["name"] != o["address"] else "", dev or "not recorded", o["how"]),
            "- Reach it with %s: `Done. Check post %s.`" % (how, pid),
            "- The send fails, or no live session matches (ListAgents shows none on that device, or only stale ones): "
            "`python3 -I .kit/kit.py unreached %s --why \"<what failed>\"`; your post then says so and every orchestrator's resume "
            "lists it to claim. Do not wait, do not send to a look-alike." % pid, LAST_MESSAGE_LINE]


# CL60: said once, in the report section of a part's and a review's resume, before the closing message (a Stop hook only
# refuses it after it is on screen); the PostToolUse hook repeats it after each last step.
LAST_MESSAGE_LINE = ("- After that send (or `unreached`), your next and last chat message is a single \"\u00b7\": nothing "
                     "before it, no summary; the post holds the result.")


def _owner_write(pid, fields, url=None, token=None, drop=(), push=True, narrow=False):
    """Merge `fields` into a post of the local board (`drop`: written as null, which reads as absent); with an attached
    Artifact board on the web, the batch too. `narrow` (OF1, the orchestrator's own fields on a part's post): only
    these fields go, pinned to a read made just before (artifact_fields), never the whole post's delta."""
    url = url or local_board_url()
    token = _resolve_board_token(token)
    try:
        data = _local_update(url, token, "posts", pid, dict(fields, **{k: None for k in drop}))
    except Exception as e:
        return {"ok": False, "post": pid, "error": "cannot write the board at %s: %s" % (url, e)}
    if data is None:
        return {"ok": False, "post": pid, "error": "no post %s on this board" % pid}
    out = {"ok": True, "post": pid, "data": data}
    if push and artifact_here():
        try:
            out["post_calls"] = (artifact_fields([(pid, fields, drop)], url=url, token=token)[0] if narrow else
                                 artifact_post(pid, url=url, token=token)[0])    # CL91: that post's own pinned write
        except Exception as e:
            out["push_error"] = str(e)
    return out


def claim(pid, url=None, token=None):
    """`kit.py claim <post>`: this orchestrator takes a step explicitly (CL49): writes its own address on the post (the
    part's and the review's owner) and says what to tell the part. Taking over the board alone claims nothing."""
    return claim_many([pid], url=url, token=token)


def running_posts(url=None, token=None):
    """CB1: the board's running steps (in progress, not done, held or closed): the ids `claim --all-running` takes."""
    try:                                              # the board this claim writes (the local server)
        r = _board_request(url or local_board_url(), "db/posts?limit=5000", token=_resolve_board_token(token))
        posts = {d["id"]: d.get("data") or {} for d in r.get("docs") or []}
    except Exception:  # noqa: BLE001 - no board server: its git copy
        posts = _all_posts()
    return sorted(pid for pid, p in (posts or {}).items() if isinstance(p, dict) and not str(pid).startswith("_")
                  and not p.get("removed") and step_state(p) == "running")


def claim_many(pids, url=None, token=None):
    """CB1: `kit.py claim <post>... | --all-running`: each post written on the local board, then ONE Artifact read for
    those whose version is not known here and ONE batch write for all of them (artifact_posts), never a call per
    post. One post: the result `claim` always gave; several: {"ok", "posts": [results], "post_calls"}."""
    pids = list(dict.fromkeys(p for p in pids if p))
    me = orchestrator_here()
    if not me:
        err = "no session id here (kit.py whoami prints none): a claim needs your address"
        return {"ok": False, "post": " ".join(pids), "error": err}
    if not pids:
        return {"ok": False, "post": "", "error": "no post to claim (no running step on the board)"}
    url = url or local_board_url()
    token = _resolve_board_token(token)
    rs = []
    for pid in pids:
        # CB1 (found on the real board): stamped, so a read made after it (a fresh container) never undoes it: with the
        # same updated_at as the Artifact's copy, keep_newer took theirs and the claim was lost, and so was its write
        now = _now_z()
        fields = dict(me, claimed_at=now, updated_at=now, review_orchestrator=me["orchestrator"],
                      review_orchestrator_name=me["orchestrator_name"], review_orchestrator_device=me["orchestrator_device"])
        if pid == "_orchestrator":
            # the owner, 2026-12-04: a part whose post names no owner falls back to _orchestrator.session_id; a claim
            # that left it on the retired orchestrator sent QU1's Done there
            fields["session_id"] = me["orchestrator"]
        r = _owner_write(pid, fields, url=url, token=token, drop=("orchestrator_unreached",), push=False)
        r["fields"] = fields
        if r.get("ok"):
            sid = str(r["data"].get("session_id") or "")
            r["tell"] = ("message the part%s: \"%s on %s claimed post %s: report to it from now on (`kit.py resume --role "
                         "part` names it).\"" % ((" (session `%s`)" % sid) if sid and not sid.startswith("pending") else "",
                                                 me["orchestrator"], me["orchestrator_device"], pid))
        rs.append(r)
    done = [r["post"] for r in rs if r.get("ok")]
    calls = ""
    if done and artifact_here():
        try:
            # CB1: one read, one batch, for all of them; OF1: only the claim's fields, pinned to that fresh read
            calls = artifact_fields([(r["post"], r["fields"], ("orchestrator_unreached",)) for r in rs if r.get("ok")],
                                    url=url, token=token)[0]
        except Exception as e:  # noqa: BLE001 - written here; the post's own write is printed again by hand
            for r in rs:
                if r.get("ok"):
                    r["push_error"] = str(e)
    if len(pids) == 1:
        if calls:
            rs[0]["post_calls"] = calls
        return rs[0]
    return {"ok": all(r.get("ok") for r in rs), "post": " ".join(pids), "posts": rs, "post_calls": calls}


def unreached(pid, why="", url=None, token=None):
    """`kit.py unreached <post>`: the part could not reach its owner (the send failed, or no live session matches): its
    post says so (`orchestrator_unreached`), and every orchestrator's resume lists it to claim (CL49)."""
    try:
        d = _board_request(url or local_board_url(), "doc/posts/" + urllib.parse.quote(pid, safe=""), token=_resolve_board_token(token))
        p = d.get("data") if isinstance(d.get("data"), dict) else {}
        o = _board_request(url or local_board_url(), "doc/posts/_orchestrator", token=_resolve_board_token(token)).get("data")
    except Exception:
        p, o = {}, None
    o = step_owner(p, {"_orchestrator": o} if isinstance(o, dict) else None)
    note = {"at": _now_z(), "to": o["address"], "device": o["device"], "why": str(why or "the send failed")[:300]}
    return _owner_write(pid, {"orchestrator_unreached": note}, url=url, token=token)


def owner_text(cmd, r):
    if "posts" in r:                                  # CB1: several claimed at once, their writes printed once
        out = [owner_text(cmd, dict(x, post_calls="")).rstrip() for x in r["posts"]]
        if r.get("post_calls"):
            out.append(r["post_calls"].rstrip())
        return "\n".join(x for x in out if x) + "\n"
    if not r.get("ok"):
        return "Not %s: %s\n" % ("claimed" if cmd == "claim" else "written", r.get("error"))
    d = r["data"]
    if cmd == "claim":
        out = ["claimed: %s is yours (%s on %s)" % (r["post"], d.get("orchestrator"), d.get("orchestrator_device")), r.get("tell", "")]
    else:
        u = d.get("orchestrator_unreached") or {}
        out = ["written: %s could not reach %s (%s); every orchestrator's resume lists it to claim" % (
            r["post"], u.get("to") or "its orchestrator", u.get("why"))]
    if r.get("post_calls"):
        out.append(r["post_calls"].rstrip())
    if r.get("push_error"):
        out.append("the post's write was not built (%s): run `python3 -I .kit/kit.py artifact post %s`" % (r["push_error"], r["post"]))
    return "\n".join(x for x in out if x) + "\n"


# M16 (F30: orchestrator 4 never wrote the review-scope step it proposed, the owner assumed it existed; F44: it found a
# gap and only mentioned it): what an orchestrator says it will add, read from its own comments and posts.
PROMISE_RE = re.compile(
    r"\b(?:(?:I|we)(?:'ll| will| shall| am going to|'m going to| are going to|'re going to)|next,? I|(?:I|we)(?:'d| would))"
    r"\s+(?:also\s+|then\s+|now\s+|first\s+|soon\s+)?(?:add|plan|write|create|open|make|file|put|queue|propose)\b"
    r"[^.!?\n]{0,90}?\b(?:steps?|parts?|cards?)\b"
    r"|\b(?:(?:I|we)(?:'ll| will| shall| am going to|'m going to)|next,? I)\s+(?:also\s+|then\s+|now\s+)?"
    r"(?:add|plan|write|create|open|file|queue)\s+(?:step\s+|part\s+)?(?-i:[A-Z]{1,4}\d{1,3}[a-z]?)\b"
    r"|\b(?:propos(?:e|ing)|suggest(?:ing)?|planning)\s+(?:a|one|the|two|three)\s+(?:new\s+|separate\s+|follow-up\s+)?(?:steps?|parts?)\b"
    r"|\b(?:a|one|the)\s+(?:new\s+|follow-up\s+)?(?:step|part)\s+(?:for|to)\b[^.!?\n]{3,90}?\b(?:will follow|is next|comes next|follows)\b",
    re.I)
PART_ID_RE = re.compile(r"(?<![\w-])([A-Z]{1,4}\d{1,3}[a-z]?)(?![\w])")
PROMISE_STOP = set("about after again their there these those which while would should could with from into that this "
                   "will step steps part parts card plan add write create make also then next first owner board kit".split())


def _promise_words(text):
    return {w for w in re.findall(r"[a-z][a-z-]{3,}", str(text or "").lower()) if w not in PROMISE_STOP}


NOT_PROMISERS = ("owner", "kit")     # M19: his own words are asks, not promises; the kit's notices promise nothing


def _promiser(who, author=None):
    who = str(who or "").strip()
    if author:
        return who == author
    return bool(who) and who.lower() not in NOT_PROMISERS


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): a promise
# older than 3 days that never became a step was dropped
def promised_steps(posts, comments, now=None, days=3, author=None):
    """The steps a session said it would add (in a comment or a post of its own, the last `days` days) that are not
    on the board: [{at, where, said, parts, who}]. M19: every role's (a part, a review, the clerk, the orchestrator),
    not only the orchestrator's; `author` narrows to one. A promise naming a part (CL80) is kept when no step has that
    part; one naming none, when no step made from a few minutes before it on shares two of its words with it."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    steps = {k: v for k, v in (posts or {}).items() if isinstance(v, dict) and not str(k).startswith("_")
             and not v.get("removed") and v.get("train") and v.get("part")}
    parts = {str(v.get("part")).strip().lower() for v in steps.values()}
    said = []
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and _promiser(c.get("from"), author) and not c.get("like") and c.get("kind") != "conflict":
            said.append((str(c.get("created_at") or ""), "comment %s on %s" % (cid, c.get("post_id")), str(c.get("text") or ""),
                         str(c.get("from"))))
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not p.get("removed") and _promiser(p.get("from"), author) and not (p.get("train") and p.get("part")):
            said.append((str(p.get("created_at") or ""), "post %s" % pid, " ".join(str(p.get(f) or "") for f in ("title", "body")),
                         str(p.get("from"))))
    out = []
    for at, where, text, who in said:
        try:
            t = iso(at)
        except (ValueError, TypeError, AttributeError):
            continue
        if t < since:
            continue
        plain = re.sub(r"```.*?```|`[^`\n]*`|^\s*>.*$", " ", text, flags=re.S | re.M)
        for m in PROMISE_RE.finditer(plain):
            a = max(plain.rfind(x, 0, m.start()) for x in (". ", "! ", "? ", "\n")) + 1
            ends = [i for i in (plain.find(x, m.end()) for x in (". ", "! ", "? ", "\n")) if i >= 0]
            sent = re.sub(r"\s+", " ", plain[a:min(ends) if ends else len(plain)]).strip()
            ids = [x for x in PART_ID_RE.findall(sent)]
            if ids:
                if any(x.lower() in parts for x in ids):
                    continue
            else:
                words = _promise_words(sent)
                hit = False
                for v in steps.values():
                    try:
                        made = iso(str(v.get("created_at") or ""))
                    except (ValueError, TypeError, AttributeError):
                        continue
                    if made >= t - timedelta(minutes=10) and len(words & _promise_words(
                            " ".join(str(v.get(f) or "") for f in ("title", "task", "body")))) >= 2:
                        hit = True
                        break
                if hit:
                    continue
            out.append({"at": at, "where": where, "said": sent, "parts": ids, "who": who})
    return sorted(out, key=lambda r: r["at"])


def promised_lines(posts, comments, now=None):
    rows = promised_steps(posts, comments, now=now)
    if not rows:
        return []
    out = ["", "## Steps you said you would add, not on the board (%d)" % len(rows),
           "(add each with `kit.py step new`, or say under it that it was dropped and why)"]
    for r in rows[-10:]:
        out.append("- %s, %s (%s): \"%s\"" % (r["at"][5:16].replace("T", " "), r["where"], r.get("who") or "?", _short(r["said"], 160)))
    return out


# M19: found work a post names (F82: MAP2 wrote "next: ..." in its handoff and planned none of it until he asked)
FOUND_RE = re.compile(
    r"\bnext\s*:|\bto ?do\b|\bstill to\b|\bfollow[- ]up\b|\bnot (?:made|built|done|tested|planned) yet\b"
    r"|\bshould\s+(?:also\s+|still\s+|then\s+|next\s+|later\s+|now\s+|first\s+)?(?:be\s+)?"
    r"(?:add|build|make|write|plan|test|measure|fix|run|cover|survey|try|compare|redo|split|replace|extend|get|give)\w*\b",
    re.I)
NOTHING_TO_DO_RE = re.compile(r"\b(?:nothing|no(?:thing)? more|not anything)\b[^.;:!?]{0,25}?\bto ?do\b", re.I)
NOT_A_STEP_RE = re.compile(r"\|\s*not a step\s*:\s*\S", re.I)
# ids that are never steps: an intent case (I1), a ledger entry (F82, O1, D4, K4, L2, E1), a piece (P1); R and M are steps too
NOT_STEP_ID_RE = re.compile(r"^(?:I|F|O|D|K|L|E|P|Q)\d{1,3}[a-z]?$")
NOTHING_LEFT_RE = re.compile(r"^\s*(?:-\s*)?(?:nothing(?: left)? (?:un)?checked|none|nothing)\s*\.?\s*$", re.I)


def _ledger_ids(root=None):
    """The ids of the ledger's entries (F82, R7...), live or archived (EM2 archived most of them; a post still names
    them): never a step a post forgot to plan."""
    out = set()
    for rel in (("ledger.md",), ("archive", "ledger.md")):
        try:
            with open(os.path.join(root or ROOT, ".board", "memory", *rel), encoding="utf-8") as fh:
                out |= {m.upper() for m in re.findall(r"(?m)^(?:##+\s*|id:\s*)([A-Z]{1,4}\d{1,4}[a-z]?)\b", fh.read())}
        except OSError:
            pass
    return out


def found_work(p, posts, ledger_ids=()):
    """M19: the lines of a post's handoff, not_checked and body that name work to do ("next:", "to do", "should", a
    step id or part name not on the board) and are not planned: [{field, line, why}]. A line is planned when it names
    a step on the board (its part id, made with `kit.py step new`), or ends `| not a step: <why>`. Code blocks, code
    spans and quotes are not read; nor ids that are never steps (an intent case, a ledger entry, the post's own part)."""
    parts = {str(v.get("part")).strip().upper() for k, v in (posts or {}).items()
             if isinstance(v, dict) and not str(k).startswith("_") and not v.get("removed") and v.get("part")}
    known = {str(v.get("part")).strip().upper() for k, v in (posts or {}).items()
             if isinstance(v, dict) and not str(k).startswith("_") and v.get("part")}
    own = str((p or {}).get("part") or "").strip().upper()
    skip = {x.upper() for x in ledger_ids or ()} | ({own} if own else set())
    out = []
    for field in ("handoff", "not_checked", "body"):
        raw = p.get(field)
        text = "\n".join(str(x) for x in raw) if isinstance(raw, list) else str(raw or "")
        text = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", text)
        for line in text.splitlines():
            if not line.strip() or re.match(r"^\s*>", line) or NOTHING_LEFT_RE.match(line) or NOT_A_STEP_RE.search(line):
                continue
            plain = re.sub(r"`[^`\n]*`|\[[^\]\n]*\]\([^)\n]*\)|https?://\S+|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", " ", line)
            ids = {x.upper() for x in PART_ID_RE.findall(plain)}
            if (ids - {own}) & parts:
                continue                      # it names a planned step
            # a dropped or removed step is still a step: a line naming it is history, not unplanned work (2026-12-04:
            # CL67 dropped as obsolete turned MAP2's handoff line about it into a false alarm)
            unknown = sorted(x for x in ids - parts - known - skip if not NOT_STEP_ID_RE.match(x))
            m = FOUND_RE.search(NOTHING_TO_DO_RE.sub(" ", plain))
            if unknown:
                why = "names %s, not a step on the board" % ", ".join(unknown[:3])
            elif m:
                why = "says %r and names no planned step" % m.group(0).strip()
            else:
                continue
            out.append({"field": field, "line": re.sub(r"\s+", " ", line).strip()[:200], "why": why})
    return out


def found_work_errors(p, pid, posts=None, root=None):
    """done's refusal for found_work: one line each, with the two ways out."""
    rows = found_work(p, posts if posts is not None else _all_posts(), _ledger_ids(root))
    if not rows:
        return []
    out = ["found work not planned (M19, %d): plan each as a step (`python3 -I .kit/kit.py step new <train> <PART> \"<title>\"`, "
           "then name its part on that line), or end the line `| not a step: <why>`" % len(rows)]
    for r in rows[:8]:
        out.append("  %s: %r (%s)" % (r["field"], r["line"][:140], r["why"]))
    return ["\n".join(out)]


# LG1: what the orchestrator weighs for each kind of loop (it decides: the part only stops, pushes and reports)
LOOP_DECIDE = {
    "trunk chase": "another step keeps landing under it: wait for the running steps that touch its files to land, then one rebase",
    "same refusal": "the kit refuses the same thing again: fix the kit (R5), or what the refusal names, then let it continue once",
    "refused again": "done keeps finding something new: read the refusals in the evidence; a kit gap is fixed at once, else continue it once",
    "cycle": "a few calls go round (sync, write refused, sync): another writer or a stale copy; wait for it, or fix the kit",
    "same call": "the same call over and over (a poll, a retry): tell it what it waits for, or hand to the owner",
    "relaunch": "launched again and again: hand to the owner, or fix what kills its sessions, before a new launch",
}
LOOP_DECISIONS = ("wait", "rebase", "owner", "fix-kit", "continue")


def _loop_found(pid, root=None):
    """The loop the hook found for this step (.kit/run/loop/post-<id>.json), else the kit's own refusal record."""
    base = root or ROOT
    d = _read_json(os.path.join(base, ".kit", "run", "loop", "post-%s.json" % re.sub(r"[^\w.-]", "_", pid))) or {}
    if d.get("kind"):
        return d
    for path in sorted(glob.glob(os.path.join(base, ".kit", "run", "redo", re.sub(r"[^A-Za-z0-9._-]", "_", pid) + ".*.json"))):
        st = _read_json(path) or {}
        if st.get("loop"):
            return {"kind": st.get("loop_kind") or "same refusal", "why": "%s refused %d times" % (st.get("cmd"), st.get("refusals") or 0),
                    "evidence": st.get("texts") or [st.get("text") or ""]}
    return {}


def loop_write(pid, loop, url=None, token=None):
    """The post's `loop` field (LG1); the Artifact's own write printed where it is the board."""
    return _owner_write(pid, {"loop": loop}, url=url, token=token)


def loop_report(pid, kind="", why="", evidence=None, push=True, url=None, token=None, root=None):
    """`kit.py loop <post>` (LG1): a part stopped by a loop writes its kind and evidence in its post, checkpoints and pushes
    its branch, and gets the one line for the orchestrator. Nothing is decided here."""
    found = _loop_found(pid, root=root)
    loop = {"kind": kind or found.get("kind") or "same refusal", "why": why or found.get("why") or "",
            "evidence": [str(x)[:200] for x in (evidence or found.get("evidence") or [])][-6:],
            "at": _now_z(), "session": os.environ.get("CLAUDE_SESSION_ID") or found.get("session") or "", "decision": "pending"}
    ck = checkpoint(post=pid, message="LG1 loop stop: %s" % loop["kind"], push=push, quiet=True, on_step_branch=True, stamp=True,
                    url=url, token=token) if push is not None else {}
    loop["checkpoint"] = {k: ck.get(k) for k in ("branch", "sha", "pushed") if ck.get(k) is not None}
    r = loop_write(pid, loop, url=url, token=token)
    try:
        if not _redo_off(root):
            _redo_write({"step": pid, "redone": "loop", "fault": "the kit" if loop["kind"] in ("same refusal", "relaunch") else "its own",
                         "kind": "loop: " + loop["kind"], "why": (loop["why"] + ": " + "; ".join(loop["evidence"][-2:]))[:240],
                         "refusals": 0, "minutes": 0.0, "tokens": 0, "at": loop["at"]}, root)
            loop_raised = redo_raise(root=root)       # DY1: a loop seen twice is a cause like any other: handed on (CL89)
        else:
            loop_raised = []
    except Exception:  # noqa: BLE001
        loop_raised = []
    for f in glob.glob(os.path.join(root or ROOT, ".kit", "run", "loop", "*.json")):   # the hook's stop is lifted: reported
        d = _read_json(f) or {}
        if d.get("stopped") and (d.get("found") or {}).get("post") == pid:
            d["stopped"] = False
            write_doc(f, d)
    p = (r.get("data") or {}) if r.get("ok") else {}
    o = step_owner(p) if p else {}
    r.update({"loop": loop, "checkpoint": ck, "send": "Loop: check post %s" % pid, "to": (o or {}).get("address") or p.get("orchestrator")})
    if loop_raised:
        r["raised"] = loop_raised
    return r


def loop_decide(pid, decision, note="", url=None, token=None):
    """`kit.py loop <post> --decide <what>`: the orchestrator's decision on a loop, on the post."""
    if decision not in LOOP_DECISIONS:
        return {"ok": False, "post": pid, "error": "decide one of %s" % ", ".join(LOOP_DECISIONS)}
    try:
        d = _board_request(url or local_board_url(), "doc/posts/" + urllib.parse.quote(pid, safe=""), token=_resolve_board_token(token))
        cur = (d.get("data") or {}).get("loop") or {}
    except Exception:
        cur = {}
    return _owner_write(pid, {"loop": dict(cur, decision=decision, note=str(note)[:300], decided_at=_now_z())}, url=url,
                        token=token, narrow=True)     # OF1: the orchestrator's field only, pinned to a fresh read


def loop_read(pid, url=None, token=None, root=None):
    """OF1 (orchestrator 6 recorded 4 false loops with a bare `kit.py loop <post>`): a call with neither --kind nor
    --decide is a read. It prints the loop on the post and the one the hook found here, and writes nothing."""
    try:
        d = _board_request(url or local_board_url(), "doc/posts/" + urllib.parse.quote(pid, safe=""), token=_resolve_board_token(token))
        cur = (d.get("data") or {}).get("loop") if d.get("exists") else None
    except Exception:  # noqa: BLE001 - no board here: only what the hook found
        cur = None
    return {"ok": True, "post": pid, "read": True, "loop": cur if isinstance(cur, dict) else {},
            "found": _loop_found(pid, root=root)}


def loop_text(r):
    if not r.get("ok"):
        return "Not written: %s\n" % r.get("error")
    if r.get("read"):                                  # OF1: a bare call wrote nothing
        lp, f = r.get("loop") or {}, r.get("found") or {}
        out = ["loop on %s: %s" % (r["post"], "%s (%s), decision %s" % (lp.get("kind"), lp.get("why"), lp.get("decision"))
                                   if lp else "none recorded")]
        if f.get("kind"):
            out.append("  the hook found here: %s (%s)" % (f.get("kind"), f.get("why") or ""))
        out.append("Nothing written (a bare call is a read). A part records its loop: `python3 -I .kit/kit.py loop %s --kind "
                   "\"%s\"`; the orchestrator decides: `--decide wait|rebase|owner|fix-kit|continue`." % (
                       r["post"], f.get("kind") or "<kind>"))
        return "\n".join(out) + "\n"
    lp = r.get("loop") or (r.get("data") or {}).get("loop") or {}
    out = ["loop on %s: %s (%s), decision %s" % (r["post"], lp.get("kind"), lp.get("why"), lp.get("decision"))]
    out += ["  evidence: " + e for e in lp.get("evidence") or []]
    ck = r.get("checkpoint") or {}
    if ck:
        out.append("  branch %s at %s%s" % (ck.get("branch"), ck.get("sha"), ", pushed" if ck.get("pushed") else ", NOT pushed: " + str(ck.get("error") or ck.get("reason") or "")))
    pc = r.get("post_calls") or []
    for c in ([pc] if isinstance(pc, str) else pc):                   # artifact_post prints its calls as one text
        out.append(c if isinstance(c, str) else "Make this call: " + json.dumps(c, ensure_ascii=False))
    if r.get("send"):
        out.append("Then send_message to the orchestrator%s: \"%s\" and end your turn." % (
            (" `%s`" % r["to"]) if r.get("to") else "", r["send"]))
    return "\n".join(out) + "\n"


def loop_lines(posts):
    """The orchestrator's resume (LG1): every open loop, its kind, evidence and what that kind calls for."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        lp = p.get("loop") if isinstance(p, dict) else None
        if pid.startswith("_") or not isinstance(lp, dict) or lp.get("decision") not in (None, "", "pending"):
            continue
        if str(p.get("status") or "").lower() in ("dropped", "done") or p.get("removed"):
            continue
        out.append("- `%s` (%s): LOOP %s at %s: %s. %s. Decide: `python3 -I .kit/kit.py loop %s --decide wait|rebase|owner|fix-kit|continue`" % (
            pid, p.get("part") or pid, lp.get("kind"), lp.get("at"), lp.get("why") or "?",
            LOOP_DECIDE.get(lp.get("kind"), "read the evidence"), pid))
        out += ["  - " + str(e)[:160] for e in (lp.get("evidence") or [])[-3:]]
    return ["", "## Loops: parts stopped, waiting for your decision"] + out if out else []


def unreached_lines(posts):
    """Every orchestrator's resume: the open steps whose part could not reach its owner, to claim (CL49)."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        if pid.startswith("_") or not isinstance(p, dict) or not isinstance(p.get("orchestrator_unreached"), dict):
            continue
        if str(p.get("status") or "").lower() in ("dropped",) or p.get("removed"):
            continue
        u = p["orchestrator_unreached"]
        out.append("- `%s` (%s): could not reach `%s`%s at %s (%s): `python3 -I .kit/kit.py claim %s`, then message its part" % (
            pid, p.get("part") or pid, u.get("to") or "?", (" on " + u["device"]) if u.get("device") else "", u.get("at") or "?",
            u.get("why") or "?", pid))
    return ["", "## Parts that could not reach their orchestrator (claim one to answer it)"] + out if out else []


HANDOVER_FROM = os.path.join(".kit", "run", "handover-from.json")


def inherit_lines(posts, url=None, token=None):
    """A successor orchestrator on the same device, after a hand-over (handover.py wrote who it replaces), inherits every
    part its predecessor owned there (CL49): their posts get its address. Another device's parts are never taken."""
    path = os.path.join(ROOT, HANDOVER_FROM)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            h = json.load(fh)
    except (OSError, ValueError):
        return []
    me = orchestrator_here()
    old, dev = str(h.get("from") or ""), str(h.get("device") or "")
    if not me or not old or old == me["orchestrator"]:
        return []
    if dev != me["orchestrator_device"]:
        return ["", "## Hand-over", "- %s names a predecessor on device `%s`, not this one (`%s`): nothing inherited" % (
            HANDOVER_FROM, dev, me["orchestrator_device"])]
    took, failed = [], []
    for pid, p in sorted((posts or {}).items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("_board"):
            continue
        f = {}
        if str(p.get("orchestrator") or "") == old and str(p.get("orchestrator_device") or "") == dev:
            f.update(me)
        if str(p.get("review_orchestrator") or "") == old and str(p.get("review_orchestrator_device") or "") == dev:
            f.update(review_orchestrator=me["orchestrator"], review_orchestrator_name=me["orchestrator_name"],
                     review_orchestrator_device=me["orchestrator_device"])
        if not f:
            continue
        r = _owner_write(pid, dict(f, inherited_from=old), url=url, token=token, narrow=True)
        (took if r.get("ok") else failed).append(pid)
    if not failed:
        try:
            os.remove(path)
        except OSError:
            pass
    return ["", "## Hand-over: the parts your predecessor owned here are yours",
            "- from `%s` on `%s`: %s%s" % (old, dev, ", ".join("`%s`" % x for x in took) or "none open",
                                          ("; NOT written (run resume again): " + ", ".join(failed)) if failed else "")]


def _is_kit_source_repo(root):
    return os.path.isfile(os.path.join(root, "install.py")) and os.path.isdir(os.path.join(root, "kit", "hooks"))


def _read_json_file(path):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _read_bytes_file(path):
    with open(path, "rb") as fh:
        return fh.read()


def _doctor_unified(root, issues, lines):
    """--unified-hooks: the settings hold exactly one dispatcher line per event of the table, and no per-hook line."""
    spec = importlib.util.spec_from_file_location("kit_hook_table", os.path.join(root, ".kit", "hook.py"))
    try:
        table = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(table)
    except (OSError, SyntaxError) as e:
        lines.append("hooks: .kit/hook.py cannot be read (%s)" % e)
        issues.append("unified hooks without a working .kit/hook.py: run `install.py . --update`")
        return
    bad = []
    for rel, runtimes in ((os.path.join(".claude", "settings.json"), ("web", "cli")), (os.path.join(".agents", "hooks.json"), ("agy",))):
        s = _read_json_file(os.path.join(root, rel))
        groups = (s.get("kit-board") if runtimes == ("agy",) else s.get("hooks")) or {}
        if not groups and not os.path.isfile(os.path.join(root, rel)):
            continue
        cmds = [(ev, str(h.get("command") or "")) for ev, gs in groups.items() for g in gs for h in (g.get("hooks") or [g])]
        rt = next((r for r in runtimes if any(".kit/hook.py" in c and (" %s " % r) in c for _, c in cmds)), None)
        if rt is None:
            bad.append("%s runs no .kit/hook.py" % rel)
            continue
        for ev in table.events(rt):
            n = sum(e == ev and c.rstrip().endswith(".kit/hook.py\" %s %s" % (rt, ev) if rt != "agy" else ".kit/hook.py agy %s" % ev) for e, c in cmds)
            # without the board an event whose hooks are all the board's has no line: nothing of it is installed
            if n != 1 and (n or any(os.path.isfile(os.path.join(root, ".kit", "hooks", r[2])) for r in table.rows(rt, ev))):
                bad.append("%s: %d lines for %s" % (rel, n, ev))
        for ev, gs in groups.items():                        # a tool missing from the line is a hook that never runs
            for g in gs:
                if any(".kit/hook.py" in str(h.get("command") or "") for h in (g.get("hooks") or [g])):
                    miss = set((table.tools(rt, ev) or "").split("|")) - set(str(g.get("matcher") or "").split("|"))
                    if g.get("matcher") and miss:
                        bad.append("%s %s misses %s" % (rel, ev, ", ".join(sorted(miss))))
        bad += ["%s %s still runs %s" % (rel, e, c) for e, c in cmds if "hooks/kit/kit_" in c]
    lines.append("hooks: one line per event (.kit/hook.py)%s" % ("" if not bad else ": " + "; ".join(bad[:5])))
    if bad:
        issues.append("unified hooks miswired: %s (run `install.py . --update`)" % "; ".join(bad[:5]))


def _doctor_hook_parity(root, issues, lines, fix=False):
    """Check cross-runtime hook parity (.claude/hooks/kit vs .agents/hooks/kit) and guard registration."""
    if (_read_json_file(os.path.join(root, ".kit", "config.json")).get("kit") or {}).get("unified_hooks"):
        return _doctor_unified(root, issues, lines)
    c_dir = os.path.join(root, ".claude", "hooks", "kit")
    a_dir = os.path.join(root, ".agents", "hooks", "kit")
    has_c, has_a = os.path.isdir(c_dir), os.path.isdir(a_dir)
    if has_c and has_a:
        c_files = {f for f in os.listdir(c_dir) if f.endswith(".py") and f != "test_hooks.py"}
        a_files = {f for f in os.listdir(a_dir) if f.endswith(".py") and f != "test_hooks.py"}
        drifted, fixed = [], []
        manifest = _manifest(root)
        for f in sorted(c_files | a_files):
            cp, ap = os.path.join(c_dir, f), os.path.join(a_dir, f)
            if not os.path.isfile(cp) or not os.path.isfile(ap):
                # a hook one runtime does not have is the project's choice (CL30), unless the kit installed it there
                here = cp if not os.path.isfile(cp) else ap
                if os.path.relpath(here, root).replace(os.sep, "/") not in manifest:
                    continue
            elif _read_bytes_file(cp) == _read_bytes_file(ap):
                continue
            # The kit's own copy is the one whose hash the manifest records, never the newest (a checkout sets any date):
            # with exactly one such copy the other is restored from it, else nothing is touched.
            good = [p for p in (cp, ap) if os.path.isfile(p) and hashlib.sha256(_read_bytes_file(p)).hexdigest()
                    == manifest.get(os.path.relpath(p, root).replace(os.sep, "/"))]
            if fix and len(good) == 1:
                shutil.copy2(good[0], ap if good[0] == cp else cp)
                fixed.append(f)
            else:
                drifted.append(f)
        if fixed:
            lines.append("hooks parity: FIXED %d drifted file(s) from the kit's recorded copy (%s)" % (len(fixed), ", ".join(fixed[:5])))
        if drifted:
            if fix:
                lines.append("hooks parity: NOT FIXED %d file(s) (%s): no single copy is the kit's recorded one" % (len(drifted), ", ".join(drifted[:5])))
            else:
                lines.append("hooks parity: DRIFT in %d file(s) (%s)" % (len(drifted), ", ".join(drifted[:5])))
            issues.append("hook drift between .claude/hooks/kit and .agents/hooks/kit (%s); run `install.py . --update`%s" % (
                ", ".join(drifted[:5]), "" if fix else " or `kit.py doctor --fix`"))
        elif not fixed:
            lines.append("hooks parity: ok (.claude and .agents match)")
    # Check Claude Code settings.json guard wiring when .claude/hooks/kit exists
    s_path = os.path.join(root, ".claude", "settings.json")
    if has_c and os.path.isfile(s_path):
        s = _read_json_file(s_path)
        hooks = s.get("hooks") or {}
        all_cmds = []
        for groups in hooks.values():
            for g in (groups or []):
                for h in (g.get("hooks") or []):
                    all_cmds.append((str(g.get("matcher") or ""), str(h.get("command") or "")))
        cfg = _read_json_file(os.path.join(root, ".kit", "config.json"))
        is_art = any("claude.ai/" in str(u or "") for u in (
            cfg.get("board_url"), (cfg.get("kit") or {}).get("artifact_url"),
            ((cfg.get("kit") or {}).get("artifact") or {}).get("url")))
        # the installer wires the orchestrator guard for the web hooks only (never in --runtime local)
        web = is_art and (cfg.get("kit") or {}).get("runtime") != "local"
        guards = ("kit_brief_guard.py", "kit_board_guard.py") + (("kit_orchestrator_guard.py",) if web else ())
        missing_g = [g for g in guards if os.path.isfile(os.path.join(c_dir, g))
                     and not any(g in cmd for _, cmd in all_cmds)]
        if missing_g:
            lines.append("hooks wiring: MISSING in .claude/settings.json (%s)" % ", ".join(missing_g))
            issues.append("unwired kit guard(s) in .claude/settings.json: %s (run `install.py . --update`)" % ", ".join(missing_g))
        if is_art:
            brief_m = [m for m, cmd in all_cmds if "kit_brief_guard.py" in cmd]
            if brief_m and not any((not m) or ("ArtifactData" in m) for m in brief_m):
                lines.append("hooks wiring: kit_brief_guard.py does not match ArtifactData")
                issues.append("kit_brief_guard.py in .claude/settings.json misses ArtifactData matcher")


def _doctor_conflicts(root, issues, lines):
    """Detect legacy/shadow scripts and hooks when installed onto an existing project."""
    if not _is_kit_source_repo(root):
        if os.path.isfile(os.path.join(root, ".kit", "kit.py")) and os.path.isfile(os.path.join(root, "scripts", "kit.py")):
            lines.append("conflicts: legacy scripts/kit.py alongside .kit/kit.py")
            issues.append("legacy scripts/kit.py shadows .kit/kit.py (remove or archive scripts/kit.py)")
    s_path = os.path.join(root, ".claude", "settings.json")
    if os.path.isfile(s_path):
        s = _read_json_file(s_path)
        overlaps = []
        for ev, groups in (s.get("hooks") or {}).items():
            cmds = [str(h.get("command") or "") for g in (groups or []) for h in (g.get("hooks") or [])]
            has_kit = any("/hooks/kit/" in c or "/.kit/hook.py" in c for c in cmds)
            legacy = [c for c in cmds if has_kit and any(x in c for x in ("stop.sh", "session-start.sh", "end-session.sh"))]
            if legacy:
                overlaps.append("%s (%s)" % (ev, ", ".join(os.path.basename(x.split()[-1].strip('"\'')) for x in legacy)))
        if overlaps:
            lines.append("conflicts: overlapping legacy hooks: %s" % "; ".join(overlaps))
            issues.append("overlapping legacy hooks alongside kit hooks: %s" % "; ".join(overlaps))
    _doctor_forks(root, issues, lines)
    # Archived awaits file still referenced by custom hooks/skills (the kit's own files, in its manifest, are not)
    manifest = _manifest(root)
    for mrel in (".story", os.path.join(".board", "memory")):
        arch = glob.glob(os.path.join(root, mrel, "archive", "awaits*.md"))
        live = glob.glob(os.path.join(root, mrel, "awaits*.md"))
        if arch and not live:
            stale_refs = []
            for pat in (".claude/hooks/*.sh", ".claude/skills/**/*.md"):
                for fp in glob.glob(os.path.join(root, pat), recursive=True):
                    if os.path.relpath(fp, root).replace(os.sep, "/") in manifest:
                        continue
                    try:
                        with open(fp, encoding="utf-8", errors="ignore") as fh:
                            if "awaits" in fh.read().lower():
                                stale_refs.append(os.path.relpath(fp, root))
                    except OSError:
                        pass
            if stale_refs:
                lines.append("conflicts: archived awaits still referenced in %s" % ", ".join(stale_refs[:4]))
                issues.append("archived awaits file still referenced by %s" % ", ".join(stale_refs[:4]))


def _forks_module(root):
    """kit/forks.py: the project's copy (.kit/forks.py), else the kit's beside this script."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(root, ".kit", "forks.py"), os.path.join(here, "forks.py"), os.path.join(here, "..", "kit", "forks.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_forks", p)
            mod = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(mod)
                return mod
            except (OSError, SyntaxError):
                continue
    return None


def _doctor_forks(root, issues, lines):
    """CL61: a project hook that shadows a kit hook (does its job on its event): a kit fix does not reach the project
    while it is wired. Kept on purpose (kit.forks.keep) is said, never an issue."""
    mod = _forks_module(root)
    if mod is None:
        return
    keep = ((_read_json_file(os.path.join(root, ".kit", "config.json")).get("kit") or {}).get("forks") or {}).get("keep") or {}
    for f in mod.find(root):
        what = "%s shadows the kit's %s (%s, on %s)" % (f["path"], f["kit"], f["job"], "/".join(f["events"]))
        if f["path"] in keep:
            lines.append("forks: %s, kept by kit.forks.keep: %s" % (what, keep[f["path"]]))
            continue
        lines.append("forks: SHADOW %s" % what)
        issues.append("%s: a kit fix to %s does not reach this project while it is wired; `install.py . --update` folds "
                      "it into the kit's hook (or says what differs)" % (what, f["kit"]))


def _doctor_portfolio_and_sync(root, issues, lines, fix=False):
    """Check portfolio portability (hardcoded local paths) and unsent Artifact batches."""
    cfg_p = os.path.join(root, ".kit", "config.json")
    if os.path.isfile(cfg_p):
        cfg = _read_json_file(cfg_p)
        port = cfg.get("portfolio") or []
        changed = False
        bad_paths = []
        for item in port:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            p = str(item["path"])
            if os.path.isdir(p):
                continue
            name = str(item.get("name") or os.path.basename(p.rstrip("/")))
            sib = os.path.join(os.path.dirname(os.path.abspath(root)), name)
            att = os.path.join(root, ".kit", "attached", name)
            if os.path.isdir(sib):
                if fix:
                    item["path"] = sib
                    changed = True
                else:
                    bad_paths.append("%s (%s -> sibling %s)" % (name, p, sib))
            elif not os.path.isdir(att):
                bad_paths.append("%s (%s)" % (name, p))
        if changed and fix:
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            lines.append("portfolio: FIXED stale local path(s) to sibling clone(s)")
        elif bad_paths:
            lines.append("portfolio: stale local path(s): %s" % ", ".join(bad_paths))
            issues.append("hardcoded/stale portfolio path(s): %s (run `kit.py doctor --fix` or `kit.py attach`)" % ", ".join(bad_paths))


def doctor(m, db_path=None, fix=False, root=None):
    """Verify SQLite integrity, mirror worktree health, blobs, hook parity, legacy conflicts, and sync health."""
    root = os.path.abspath(root or ROOT)
    issues = []
    lines = []
    db = db_path or os.path.join(root, ".kit", "board_data", "board.db")
    blob_dir = os.path.join(os.path.dirname(db), "blobs")
    if os.path.isfile(db):
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            ic = conn.execute("PRAGMA integrity_check").fetchone()
            ok = bool(ic and str(ic[0]).lower() == "ok")
            lines.append("db: %s (%s)" % (db, "ok" if ok else str(ic)))
            if not ok:
                issues.append("db integrity_check failed: %s" % (ic,))
            counts = dict(conn.execute("SELECT collection, COUNT(*) FROM docs GROUP BY collection").fetchall())
            lines.append("docs: %d posts, %d comments" % (counts.get("posts", 0), counts.get("comments", 0)))
            missing_blobs = []
            for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
                for bid in set(re.findall(r"/_blob/([a-fA-F0-9]{16,64})", raw or "")):
                    if not os.path.isfile(os.path.join(blob_dir, bid)):
                        missing_blobs.append("%s/%s -> %s" % (coll, did, bid))
            if missing_blobs:
                issues.append("%d missing blob(s)" % len(missing_blobs))
                lines.append("blobs: MISSING %d (%s)" % (len(missing_blobs), ", ".join(missing_blobs[:5])))
            else:
                lines.append("blobs: ok")
        finally:
            conn.close()
    else:
        lines.append("db: not found at %s" % db)
    if os.path.exists(os.path.join(m, ".git")):
        br = git(m, "symbolic-ref", "--short", "HEAD").stdout.strip()
        st = read_state(m)
        last = st.get("last_sync") or "(never)"
        lines.append("mirror: %s (branch %s, last_sync %s)" % (m, br or "?", last))
        if br != BRANCH:
            issues.append("mirror branch is %r, expected %r" % (br, BRANCH))
    else:
        lines.append("mirror: not initialized at %s (run: python3 -I .kit/kit.py init)" % m)
    need, has = add_repo_allowed(root)
    if need:
        if not has and fix:
            s_path = os.path.join(root, ".claude", "settings.json")
            s = _read_json_file(s_path)
            allow = s.setdefault("permissions", {}).setdefault("allow", [])
            if ADD_REPO_RULE not in allow:
                allow.append(ADD_REPO_RULE)
            os.makedirs(os.path.dirname(s_path), exist_ok=True)
            with open(s_path, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            has = True
            lines.append("add_repo: FIXED (added %s to .claude/settings.json)" % ADD_REPO_RULE)
        else:
            lines.append("add_repo: %s" % ("allowed" if has else "NOT allowed in .claude/settings.json permissions.allow"))
        if not has:
            issues.append("%s missing from .claude/settings.json permissions.allow: web sessions cannot attach repos "
                          "(install.py --update or `kit.py doctor --fix` adds it; start a new session after)" % ADD_REPO_RULE)
    _doctor_hook_parity(root, issues, lines, fix=fix)
    _doctor_conflicts(root, issues, lines)
    _doctor_portfolio_and_sync(root, issues, lines, fix=fix)
    lines += git_copy_lines(m, db_path, root)
    _doctor_prompts(root, issues, lines, db_path)
    g = _post_gate()
    if g and root == os.path.abspath(ROOT):
        k = _kit_config().get("kit") or {}
        skipped = str(k.get("survey") or "").startswith("skipped")
        lines.append("autonomy: %s%s" % (g.autonomy(_kit_config()), " (the default: step 0 was skipped, nobody chose it; `install.py . --update "
                     "--autonomy full_auto|balanced|gated`)" if skipped and g.autonomy(_kit_config()) == "balanced" else ""))
    lines.append("doctor: %s" % ("OK" if not issues else ("%d issue(s): %s" % (len(issues), "; ".join(issues)))))
    return "\n".join(lines), (1 if issues else 0)


_CLOSED_CARD_STATUSES = {"complete", "completed", "done", "dropped", "shipped", "merged", "closed", "abandoned", "superseded"}


def _is_card_done(doc):
    if not isinstance(doc, dict):
        return False
    if str(doc.get("column") or "").strip().lower() == "done":
        return True
    return str(doc.get("status") or "").strip().lower() in _CLOSED_CARD_STATUSES


def _doctor_prompts(root, issues, lines, db_path=None):
    """CL54: a prompt file that says a task its post does not: an issue for an open step (its next launch would tell the
    part something else), a line for a finished one (history: what it was told then)."""
    try:
        posts = _all_posts(db_path)
    except Exception:
        return
    open_, old = [], 0
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or not str(p.get("task") or "").strip():
            continue
        why = prompt_drift(pid, p, root=root)
        if not why:
            continue
        if step_state(p) in ("idle", "running"):
            open_.append(why)
        else:
            old += 1
    for why in open_:
        issues.append("prompt differs from its post: " + why)
    lines.append("prompts: %s%s" % ("%d differ from their open step's post" % len(open_) if open_ else "ok (each open step's prompt says its post's task)",
                                   "; %d finished step(s) were told a task their post no longer says (history, kept)" % old if old else ""))


def _is_card_blocked(doc, posts):
    """Return True if doc declares blocked_by items that are not yet done in posts."""
    raw = doc.get("blocked_by")
    if not raw:
        return False
    items = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple)) else [])
    for b in items:
        s = str(b or "").strip()
        if not s:
            continue
        ref = posts.get(s)
        if not ref:
            # Also match by part id (case-insensitive)
            sl = s.lower()
            ref = next((p for p in posts.values() if str(p.get("part") or "").strip().lower() == sl), None)
        if ref is None or not _is_card_done(ref):
            return True
    return False


def post_person(d):
    """The person a post is for: `for` (the menu on the page, the queue, MCP); `assignee` and `assigned_to` are its old names."""
    return str(d.get("for") or d.get("assignee") or d.get("assigned_to") or "").strip()


def queue_cards(m, runner=None, for_owner=None, db_path=None, unblocked_only=False):
    """List open cards and planned/in-progress train steps attributed to a runner or person/role from SQLite, live server, or mirror."""
    rf = (runner or "").strip().lower()
    ff = (for_owner or "").strip().lower()
    posts = {}
    db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
    has_local_db = os.path.isfile(db)
    has_mirror_dir = bool(m) and os.path.isdir(os.path.join(m, "board", "posts"))
    # In a worktree with no local board.db and no checked-out mirror dir, prefer the live board server when reachable,
    # then fall back to _load_board_docs (which reads local SQLite -> mirror worktree -> git board-mirror).
    if db_path is None and not has_local_db and not has_mirror_dir and os.path.isfile(os.path.join(ROOT, ".kit", "config.json")):
        try:
            r = _board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "db/posts?limit=5000", token=_resolve_board_token(None))
            posts = {d["id"]: d.get("data") or {} for d in r.get("docs") or [] if not str(d.get("id") or "").startswith("_")}
        except Exception:
            posts = {}
    if not posts:
        loaded_posts, _ = _load_board_docs(m, db_path=db_path)
        posts = {did: doc for did, doc in loaded_posts.items() if not str(did).startswith("_")}
        trains_doc = loaded_posts.get("_trains")
    else:
        trains_doc = None
    # Inherit runner from _trains rows if a step post omits it
    train_runners = {}
    if isinstance(trains_doc, dict):
        for trow in trains_doc.get("rows") or []:
            if isinstance(trow, dict) and trow.get("post") and trow.get("runner"):
                train_runners[str(trow["post"]).strip()] = str(trow["runner"]).strip()
    rows = []
    for pid, d in posts.items():
        if d.get("removed") or _is_card_done(d):
            continue
        if unblocked_only and _is_card_blocked(d, posts):
            continue
        pr = str(d.get("runner") or train_runners.get(pid) or "").strip()
        pf = post_person(d)
        if rf and pr.lower() != rf:
            continue
        if ff and pf.lower() != ff:
            continue
        if not rf and not ff and not pr and not pf:
            continue
        prio = int(d.get("priority") or 3)
        col = str(d.get("column") or "todo")
        st = str(d.get("status") or "").strip()
        train = str(d.get("train") or "").strip()
        part = str(d.get("part") or "").strip()
        rows.append((prio, pid, pr, pf, col, st, train, part, str(d.get("title") or "(untitled)"), str(d.get("body") or ""),
                     step_where(d) if pr else ""))
    rows.sort(key=lambda x: (x[0], x[1]))
    if not rows:
        who = ("runner=%s" % runner if runner else "") + (" for=%s" % for_owner if for_owner else "")
        return "queue%s: 0 open cards" % ((" (" + who.strip() + ")") if who.strip() else "")
    out = []
    for prio, pid, pr, pf, col, st, train, part, title, body, where in rows:
        tags = []
        if pr:
            tags.append("@" + pr)
        if pf:
            tags.append("for:" + pf)
        if train:
            tags.append("train:" + train + ("/" + part if part else ""))
        elif part:
            tags.append(part)
        col_label = "%s/%s" % (col, st) if (train and st) else col
        first = body.strip().splitlines()[0][:100] if body.strip() else ""
        out.append("P%d [%s] %s (%s) — %s%s" % (prio, col_label, pid, " ".join(tags) or "unassigned", title, (" | " + first) if first else ""))
        if where:                                  # CL54: a card a platform started by hand works from says where first
            out.append("    where: " + where)
    return "\n".join(out) + "\n(%d card%s)" % (len(rows), "" if len(rows) == 1 else "s")


_AWAIT_POINT = re.compile(r"^- \[([^\]]+)\]")
_SETTLED = re.compile(r"^(done|closed|archived|finished|merged|completed?|shipped|nothing|none|obsolete|abandoned|"
                      r"superseded|dropped)\b", re.I)


def _awaits_points(text):
    """Split an awaits file into blocks [workstream | None | False, [lines]]: a point is its `- ` line and the indented
    lines under it (None: no [workstream] tag); False marks any other line. Harmonize's story checker reads it so."""
    blocks, cur = [], None
    for ln in text.split("\n"):
        if ln.startswith("- "):
            m = _AWAIT_POINT.match(ln)
            cur = [m.group(1) if m else None, [ln]]
            blocks.append(cur)
        elif ln.startswith("  ") and cur is not None:
            cur[1].append(ln)
        else:
            cur = None
            blocks.append([False, [ln]])
    return blocks


def _next_step(text):
    """A state's next step: Harmonize's `## Next step` section (its first line), else the kit's `Next:` line."""
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        if ln.strip().lower().startswith("## next step"):
            for x in lines[i + 1:]:
                if x.startswith("## "):
                    break
                if x.strip():
                    return x.strip()
            return ""
    for ln in lines:
        if ln.strip().lower().startswith("next:"):
            return ln.strip()[5:].strip()
    return ""


def _settled(step):
    return bool(_SETTLED.match(re.sub(r"^[\s>*_`\-–—:]+", "", step or "")))


def _memory_checker(base, cfg_kit, root):
    """The project's memory checker run on `root`: `kit.memory_check` in config (a command; {root} becomes the tree
    to check), else a story/memory skill's scripts/check.py (Harmonize: .claude/skills/story/scripts/check.py)."""
    import shlex
    cmd = cfg_kit.get("memory_check")
    if cmd:
        return [a.replace("{root}", root) for a in (shlex.split(cmd) if isinstance(cmd, str) else list(cmd))]
    for rt in (".claude", ".agents", ".agent"):
        for sk in ("story", "memory"):
            p = os.path.join(rt, "skills", sk, "scripts", "check.py")
            if os.path.isfile(os.path.join(base, p)):
                return [sys.executable, "-I", os.path.join(root, p), root]
    return None


def _shadow_tree(base, rel_m, tmp):
    """A copy of the repo at `tmp` for the checker: the memory dir copied, every other entry a symlink to the real one,
    so the plan is checked against the real files without touching them."""
    parts = os.path.normpath(rel_m).split(os.sep)
    src, dst = base, tmp
    for i, part in enumerate(parts):
        for e in os.listdir(src):
            if e != part:
                os.symlink(os.path.join(src, e), os.path.join(dst, e))
        src, dst = os.path.join(src, part), os.path.join(dst, part)
        if i == len(parts) - 1:
            shutil.copytree(src, dst, symlinks=True)
        else:
            os.makedirs(dst)


def _apply_compaction(mdir, ops):
    for op in ops:
        if op[0] == "move":
            os.makedirs(os.path.dirname(os.path.join(mdir, op[2])), exist_ok=True)
            os.replace(os.path.join(mdir, op[1]), os.path.join(mdir, op[2]))
        elif op[0] == "write":
            os.makedirs(os.path.dirname(os.path.join(mdir, op[1])), exist_ok=True)
            with open(os.path.join(mdir, op[1]), "w", encoding="utf-8") as fh:
                fh.write(op[2])


# ---------------------------------------------------------------- CL33: open work goes to the board before it leaves memory
_DEFAULT = re.compile(r"\bDefault:\s*(.*?)(?:\s+·\s+deadline\s+(\d{4}-\d\d-\d\d))?\s*$", re.S)
_DEADLINE = re.compile(r"·\s*deadline\s+(\d{4}-\d\d-\d\d)\s*$")


def _norm_text(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


class _LocalBoard:
    """The board compact posts to: this repo's board through board_cli (the local copy on an Artifact board, written
    to the Artifact by `kit.py artifact post <id>`, CL91)."""

    def __init__(self, db_path=None):
        self.db_path = db_path
        self.artifact = bool(artifact_here())

    def posts(self):
        return _all_posts(self.db_path)

    def write(self, pid, doc):
        return _board_write("set", "posts", pid, doc)

    def comment(self, cid, doc):
        return _board_write("set", "comments", cid, doc)

    def has_comment(self, cid):
        return cid in _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=self.db_path)[1]

    def sent(self, pid):
        if not self.artifact:
            return True
        posts, comments = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=self.db_path)
        if pid in comments:
            return _read_json(_base_path("comments", pid)) == comments.get(pid)
        return _read_json(_base_path("posts", pid)) == posts.get(pid)

    def push_hint(self):
        return ("`python3 -I .kit/kit.py artifact post <id>` for each (its pinned write, CL91)") if self.artifact else ""


def _await_point(lines, mem_rel, fname, today, since=None):
    """One awaits point -> its question post (CL33): its text, default (the one-tap answer), deadline, workstream,
    the date the point was written (`since`), and for an OVERDUE point that the default applies and where.
    The workstream is a field, never the part or train: as a part it made pseudo-trains and false 'blocks' (O54)."""
    import hashlib
    s = " ".join(x.strip() for x in lines)
    m = _AWAIT_POINT.match(s)
    ws = m.group(1).strip() if m else ""
    rest = s[m.end():].strip() if m else s[2:].strip()
    md = _DEFAULT.search(rest)
    text = rest[:md.start()].strip() if md else rest
    default = (md.group(1).strip() if md else "")
    dl = _DEADLINE.search(rest)
    deadline = dl.group(1) if dl else ""
    if not md and dl:
        text = rest[:dl.start()].strip()
    ref = ""
    mref = re.search(r"\s+[\u2014\u2013]\s+(.*)$", default)   # its trailing reference: "— board E11-window", "— `docs/..` §"
    if mref:
        default, ref = default[:mref.start()].strip(), mref.group(1).strip()
    overdue = bool(deadline and deadline < today)
    where = "%s/state/%s.md" % (mem_rel, ws) if ws else "%s/%s" % (mem_rel, fname)
    body = [text, "", "Default: %s · deadline %s%s" % (default or "(none written)", deadline or "(none)",
                                                      " · workstream %s" % ws if ws else "")]
    if overdue:
        body += ["", "**OVERDUE** (deadline %s passed): the default applies (%s); record it where it acts: `%s`."
                 % (deadline, default or "none written", where)]
    if ref:
        body += ["", "Reference: %s" % ref]
    if not since:
        body += ["", "Written: date unknown (no commit dates this line in this clone)."]
    body += ["", "The point as written in `%s/%s` (archived by `kit.py compact`; answer here):" % (mem_rel, fname),
             "", "> " + s]
    now = _now_z()
    title = text or s
    if len(title) > 200:
        title = title[:200].rsplit(" ", 1)[0]
        if title.count("(") > title.count(")"):
            title = title[:title.rfind("(")].rstrip()
        title += "\u2026"
    doc = {"title": title, "kind": "question", "column": "question", "status": "open",
           "workstream": ws, "default": default, "deadline": deadline, "body": "\n".join(body),
           "source": "%s/%s" % (mem_rel, fname), "source_key": hashlib.sha1(_norm_text(s).encode()).hexdigest()[:12],
           "from": "kit compact", "created_at": since or now, "posted_at": now}
    if not since:
        doc["date_unknown"] = True     # never now, never a date guessed from the text (O54)
    if default:
        doc["default_option"] = default
        doc["options"] = [default, "Something else (reply under this post)"]
    if overdue:
        doc["overdue"] = True
    pid = "aw-%s-%s" % (_slug(ws or "point", 16), _slug(text, 32))
    return pid, doc, s


_STOP = set("the a an of in on at to for and or is are be it its this that with by from as do does did not no yes "
            "which what when how who why should can will we he she they them his her our your my me i you yours it's "
            "there here then than but so if into onto out up down over under about also just only".split())


def _sig_words(s):
    return {w for w in _norm_text(s).split() if len(w) >= 3 and w not in _STOP}


def _point_dates(base, path):
    """Each line of an awaits file -> the ISO date its last change was committed (git blame); {} outside git."""
    try:
        r = subprocess.run(["git", "-C", base, "blame", "--line-porcelain", "--", os.path.relpath(path, base)],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return {}
    if r.returncode != 0:
        return {}
    # a shallow clone's cut is not when a line was written (O54: every point "17h old"); nor is an uncommitted line
    cut = set()
    try:
        sp = subprocess.run(["git", "-C", base, "rev-parse", "--git-path", "shallow"], capture_output=True, text=True,
                            timeout=10).stdout.strip()
        sp = sp if os.path.isabs(sp) else os.path.join(base, sp)
        if os.path.isfile(sp):
            cut = {x.strip() for x in open(sp, encoding="utf-8") if x.strip()}
    except (OSError, subprocess.SubprocessError):
        pass
    out, t, sha = {}, None, ""
    for ln in r.stdout.split("\n"):
        if re.match(r"^[0-9a-f]{40} \d+ \d+", ln):
            sha, t = ln.split()[0], None
        elif ln.startswith("author-time "):
            t = int(ln.split()[1])
        elif ln.startswith("\t"):
            if t is not None and sha not in cut and sha.strip("0"):
                out.setdefault(ln[1:], datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out


def _issue_post(fn, text, mem_rel):
    lines = text.split("\n")
    title = (lines[0] if lines else fn).lstrip("# ").strip()[:160] or fn
    rest = "\n".join(lines[1:]).strip()
    doc = {"title": title, "kind": "issue", "column": "todo", "status": "open",
           "body": rest + "\n\nFrom `%s/issues/%s`, archived by `kit.py compact`." % (mem_rel, fn),
           "source": "%s/issues/%s" % (mem_rel, fn), "from": "kit compact", "created_at": _now_z(),
           "posted_at": _now_z()}
    m = re.search(r"^status:\s*open\W+(\d{4}-\d\d-\d\d)", text, re.I | re.M)   # the date the issue was opened
    if m:
        doc["created_at"] = m.group(1) + "T00:00:00Z"
    else:
        doc["date_unknown"] = True
    return "issue-%s" % _slug(fn[:-3], 48), doc


def _is_open_question(pid, p):
    """An open question post: kind question or the question column, not done, closed or removed. A step or report
    post a point names is never its match (O54: 9 points matched step posts and were archived with no question)."""
    if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
        return False
    if not (p.get("kind") == "question" or p.get("column") == "question"):
        return False
    return p.get("column") != "done" and step_state(p) not in ("done", "closed")


_NAMED_ID = re.compile(r"`([A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)`|(?<![\w/.-])([A-Za-z]+\d+[a-z]?(?:-[a-z0-9]+)+|"
                       r"[a-z][a-z0-9]*(?:-[a-z0-9]+){2,})(?![\w/-])")


def _id_words(pid):
    return _sig_words(pid.replace("-", " ").replace("_", " "))


def _match_post(posts, doc, kind, stem=None, text=""):
    """A post already on the board for this point or issue (CL33, never doubled). A point: the same source_key; an
    open question post it names; one whose id or title words (2 or more) are all in a post id the point names
    (`q-look-aids-in-the-night` -> F5-aids-in-the-night); or one whose title words are all in the point. An issue:
    an issue post naming the file or with the same title."""
    nt = _norm_text(doc.get("title"))
    words = _sig_words(text or doc.get("title"))
    for pid, p in posts.items():
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
            continue
        if doc.get("source_key") and p.get("source_key") == doc["source_key"]:
            return pid
    if kind == "question":
        named = [a or b for a, b in _NAMED_ID.findall(text or "")]
        opens = {k: p for k, p in posts.items() if _is_open_question(k, p)}
        for n in named:
            if n in opens:
                return n
        for n in named:
            nw = _id_words(n)
            for k, p in opens.items():
                for cand in (_id_words(k), _sig_words(p.get("title"))):
                    if len(cand & nw) >= 2 and (cand <= nw or nw <= cand):
                        return k
        for k, p in opens.items():
            if nt and _norm_text(p.get("title")) == nt:
                return k
            tw = _sig_words(p.get("title"))
            if len(tw) >= 2 and tw <= words:
                return k
        return None
    for pid, p in posts.items():
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
            continue
        if not (p.get("kind") == "issue" or re.match(r"^(issue|iss)[-_]", pid)):
            continue
        if stem and (stem in str(p.get("source") or "") or stem in pid or stem in str(p.get("body") or "")):
            return pid
        if nt and _norm_text(p.get("title")) == nt:
            return pid
    return None


def _possible_doubles(posts, planned):
    """Planned posts that look like a post already there by a looser test (half their significant words shared):
    listed for a look by hand, never posted silently twice."""
    out = []
    for pid, d in planned:
        w = _sig_words(d.get("title"))
        for k, p in posts.items():
            if k.startswith("_") or not isinstance(p, dict) or p.get("removed"):
                continue
            if p.get("kind") not in ("question", "issue") and p.get("column") != "question":
                continue
            for tw in (_sig_words(p.get("title")), _id_words(k)):
                if w and tw and len(w & tw) >= 2 and len(w & tw) * 2 >= min(len(w), len(tw)):
                    break
            else:
                continue
            if True:
                out.append("%s ~ %s" % (pid, k))
                break
    return out


# measured: 2026-12-04, the memory's oldest commit is 2026-12-01 and the repo's 2026-11-26 (git): nothing is 30 days
# old, so this archive has moved 0 entries; it only takes what is settled
def compact_memory(days=30, dry_run=False, root_dir=None, board=None):
    """Archive into <memory_dir>/archive/ (+ digest.md) only what is settled (CL28, CL29):
    - a workstream state file, but state/orchestrator.md, a state whose next step is not settled (done, closed...), and a
      state whose workstream still has an open point in an awaits file (`awaits*.md`, config `kit.awaits_files`);
      an awaits point is open until it is removed, so it is never moved, and an awaits file is archived only empty;
    - a closed issue, unless a file that stays cites it; lessons past the 15 newest older than `days`.
    The plan is checked first on a shadow copy of the repo by the project's memory checker; red: nothing moves. A dry
    run prints the plan and the checker's result and never touches the tree. An open issue stays, listed."""
    import time
    base = os.path.abspath(root_dir or ROOT)
    cfg_kit = {}
    try:
        with open(os.path.join(base, ".kit", "config.json"), encoding="utf-8") as fh:
            cfg_kit = json.load(fh).get("kit") or {}
    except (OSError, ValueError):
        pass

    def read(p):
        with open(p, encoding="utf-8", errors="ignore") as fh:
            return fh.read()

    if board is None and root_dir is None:
        board = _LocalBoard()
    elif board is False:
        board = None
    rel_m = cfg_kit.get("memory_dir")
    if not rel_m:
        rel_m = ".story" if os.path.isdir(os.path.join(base, ".story")) else ".board/memory"
    mdir = os.path.join(base, rel_m)
    if not os.path.isdir(mdir):
        return "compact: no memory directory at %s" % mdir
    cutoff = time.time() - max(0, int(days)) * 86400
    state_dir = os.path.join(mdir, "state")
    lessons_dir = os.path.join(mdir, "lessons")
    digest_path = os.path.join(mdir, "archive", "digest.md")
    existing_digest = read(digest_path) if os.path.isfile(digest_path) else ""
    # Awaits files: every open point protects its workstream's state
    names = sorted(fn for fn in os.listdir(mdir) if fn.startswith("awaits") and fn.endswith(".md"))
    for n in cfg_kit.get("awaits_files") or []:
        n = os.path.basename(str(n))
        if n not in names and os.path.isfile(os.path.join(mdir, n)):
            names.append(n)
    open_points = {}  # workstream -> count
    n_points = 0
    to_move = []  # (kind, file name, summary)
    points = []  # (awaits file, point lines)
    for n in names:
        blocks = _awaits_points(read(os.path.join(mdir, n)))
        pts = [b for b in blocks if b[0] is not False]
        n_points += len(pts)
        for b in pts:
            points.append((n, b[1]))
            if b[0]:
                open_points[b[0]] = open_points.get(b[0], 0) + 1
        if not pts:
            to_move.append((".", n, "an awaits file with no open point"))
    issues_dir = os.path.join(mdir, "issues")
    open_issue_files = []  # (file name, text)
    if os.path.isdir(issues_dir):
        for fn in sorted(os.listdir(issues_dir)):
            if fn.endswith(".md"):
                t = read(os.path.join(issues_dir, fn))
                if not re.search(r"^status:\s*closed", t, re.I | re.M):
                    open_issue_files.append((fn, t))
    # CL33: every open awaits point and open issue becomes a board post first; then it no longer holds memory
    on_board = False
    planned, matched, post_lines, issue_post, notes = [], [], [], {}, []
    if board is not None and (points or open_issue_files):
        existing = board.posts()
        taken = set(existing)
        today = datetime.now(timezone.utc).date().isoformat()
        dates = {}
        for n, lines in points:
            if n not in dates:
                dates[n] = _point_dates(base, os.path.join(mdir, n))
            pid, doc, s = _await_point(lines, rel_m.replace(os.sep, "/"), n, today, since=dates[n].get(lines[0]))
            hit = _match_post(existing, doc, "question", text=s)
            if hit:
                matched.append(hit)
                if existing[hit].get("from") == "kit compact" or existing[hit].get("source_key") == doc["source_key"]:
                    continue                    # its own post from an earlier run: nothing to add
                # what the point adds (its reference, default, deadline) goes under that post as one comment, never
                # into its body (O54: F5's matched point left its refs and deadline on no post)
                ref = re.search(r"^Reference: (.*)$", doc["body"], re.M)
                note = ["From `%s/%s` (archived by `kit.py compact`), the open point this post answers:" % (
                    rel_m.replace(os.sep, "/"), n), "", "> " + s, "",
                    "Default: %s · deadline %s%s" % (doc.get("default") or "(none written)",
                                                     doc.get("deadline") or "(none)",
                                                     " · reference: " + ref.group(1) if ref else "")]
                if doc.get("overdue"):
                    note += ["", "**OVERDUE**: the default applies."]
                notes.append(("cmt-%s" % doc["source_key"], {"post_id": hit, "text": "\n".join(note),
                                                             "from": "kit compact", "created_at": _now_z(),
                                                             "delivered": False, "read": False}))
                continue
            base_id, k = pid, 2
            while pid in taken:
                pid, k = "%s-%d" % (base_id, k), k + 1
            taken.add(pid)
            planned.append((pid, doc))
            post_lines.append("  - %s: %s%s" % (pid, s[2:][:150], "  [OVERDUE: the default applies]"
                                                 if doc.get("overdue") else ""))
        n_q = len(planned)
        for fn, t in open_issue_files:
            pid, doc = _issue_post(fn, t, rel_m.replace(os.sep, "/"))
            hit = _match_post(existing, doc, "issue", stem=fn[:-3])
            if hit:
                matched.append(hit)
                issue_post[fn] = hit
                continue
            base_id, k = pid, 2
            while pid in taken:
                pid, k = "%s-%d" % (base_id, k), k + 1
            taken.add(pid)
            planned.append((pid, doc))
            issue_post[fn] = pid
            post_lines.append("  - %s: issue %s" % (pid, doc["title"][:150]))
        n_i = len(planned) - n_q
        doubles = _possible_doubles(existing, planned)
        posts_head = ("\n%d question post(s) %s (one per open awaits point), %d issue post(s) %s, %d already on the "
                      "board (matched, not posted again: %s), %d possible double(s) to check by hand%s" % (
                          n_q, "planned" if dry_run else "posted", n_i, "planned" if dry_run else "posted",
                          len(matched), ", ".join(matched) or "none", len(doubles),
                          (": " + "; ".join(doubles)) if doubles else ""))
        on_board = True
        for n in names:
            if any(pn == n for pn, _ in points):
                k = sum(1 for pn, _ in points if pn == n)
                to_move.append((".", n, "%d open point(s), each now a board question post" % k))
        open_points = {}
    else:
        posts_head = ""
    # 1. State files
    kept_states = []
    if os.path.isdir(state_dir):
        for fn in sorted(os.listdir(state_dir)):
            if not fn.endswith(".md") or fn == "orchestrator.md":
                continue
            ws, text = fn[:-3], read(os.path.join(state_dir, fn))
            step = _next_step(text)
            if open_points.get(ws):
                kept_states.append("  - state/%s: %d open awaits point(s)" % (fn, open_points[ws]))
            elif not _settled(step):
                kept_states.append("  - state/%s: next step not settled (%s)" % (fn, (step or "none written")[:70]))
            else:
                to_move.append(("state", fn, (text.splitlines() or [fn])[0].strip()))
    # 2. Aged lessons (keep 15 newest; archive older than `days`)
    if os.path.isdir(lessons_dir):
        lfiles = [os.path.join(lessons_dir, fn) for fn in os.listdir(lessons_dir) if fn.endswith(".md")]
        lfiles.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for fp in lfiles[15:]:
            if os.path.getmtime(fp) < cutoff:
                first = next((ln.strip().lstrip("# ").strip()[:120] for ln in read(fp).splitlines() if ln.strip()), "")
                to_move.append(("lessons", os.path.basename(fp), first or os.path.basename(fp)))
    # 3. Issues: closed ones go, unless a file that stays cites it
    open_issues, closed = [], []
    issue_writes = []  # CL33: an open issue now on the board is marked closed, then archived like a closed one
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if os.path.isdir(issues_dir):
        for fn in sorted(os.listdir(issues_dir)):
            if not fn.endswith(".md"):
                continue
            text = read(os.path.join(issues_dir, fn))
            title = (text.splitlines() or [fn])[0].lstrip("# ").strip()[:120]
            if re.search(r"^status:\s*closed", text, re.I | re.M):
                closed.append((fn, title))
            elif on_board and fn in issue_post:
                line = "Status: closed — %s, posted as board post %s" % (stamp, issue_post[fn])
                new, k = re.subn(r"^status:.*$", line, text, count=1, flags=re.I | re.M)
                if not k:
                    ls = text.split("\n")
                    new = "\n".join(ls[:1] + [line] + ls[1:])
                issue_writes.append(("write", os.path.join("issues", fn), new))
                closed.append((fn, title))
            else:
                open_issues.append("  - issues/%s: %s" % (fn, title))
    # A settled state or closed issue that a staying file cites stays (the checker reports a dead pointer otherwise);
    # repeated until nothing changes, since a state kept so may cite another
    closed_paths = {os.path.join(issues_dir, fn) for fn, _ in closed}
    while True:
        moving = {os.path.normpath(os.path.join(mdir, k, fn)) for k, fn, _ in to_move}
        staying_text = ""
        for r, ds, fs in os.walk(mdir):
            ds[:] = [x for x in ds if os.path.join(r, x) != os.path.join(mdir, "archive")]
            for f in fs:
                p = os.path.normpath(os.path.join(r, f))
                if f.endswith(".md") and p not in moving and p not in closed_paths:
                    staying_text += read(p) + "\n"
        cited = [t for t in to_move if t[0] == "state" and re.search(r"state/%s\b" % re.escape(t[1]), staying_text)]
        if not cited:
            break
        for t in cited:
            to_move.remove(t)
            kept_states.append("  - state/%s: settled, but cited by a file that stays" % t[1])
    kept_cited = []
    for fn, title in closed:
        if fn[:-3] in staying_text:
            kept_cited.append("  - issues/%s: cited by a file that stays" % fn)
        else:
            to_move.append(("issues", fn, title))
    tail = posts_head
    if post_lines:
        tail += ":\n" + "\n".join(post_lines)
    if kept_states:
        tail += "\n%d state(s) stay (open work):\n" % len(kept_states) + "\n".join(kept_states)
    if n_points and not on_board:
        tail += "\n%d open awaits point(s) stay in %s" % (n_points, ", ".join(names))
    if open_issues:
        tail += ("\n%d open issue(s) stay: post each on the board (`kind: \"issue\"`, `status: \"open\"`), then mark the "
                 "file `Status: closed (posted as <post id>)` and compact again:\n" % len(open_issues) + "\n".join(open_issues))
    if kept_cited:
        tail += "\n%d closed issue(s) stay, cited by a file that stays:\n" % len(kept_cited) + "\n".join(kept_cited)
    if not to_move:
        return "compact: nothing settled to archive" + tail
    ops = issue_writes + [("move", os.path.join(k, fn), os.path.join("archive", k, fn)) for k, fn, _ in to_move]
    added = ["- `%s` (%s): %s" % (os.path.normpath(os.path.join(k, fn)), stamp, s) for k, fn, s in to_move
             if os.path.normpath(os.path.join(k, fn)) not in existing_digest]
    if added:
        ops.append(("write", os.path.join("archive", "digest.md"),
                    (existing_digest or "# Archived Memory Digest\n\n") + "\n".join(added) + "\n"))
    plan = "\n".join("  - %s: %s" % (os.path.normpath(os.path.join(k, fn)), s) for k, fn, s in to_move)
    # Check the plan on a shadow copy: the real tree is touched only once the checker is green
    tmp = tempfile.mkdtemp(prefix="kit-compact-")
    try:
        _shadow_tree(base, rel_m, tmp)
        _apply_compaction(os.path.join(tmp, rel_m), ops)
        cmd = _memory_checker(base, cfg_kit, tmp)
        if cmd:
            try:
                r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=300)
                ok, res = r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip().replace(tmp, ".")
            except (OSError, subprocess.SubprocessError) as e:
                ok, res = False, "the checker did not run: %s" % e
            check = "memory checker (%s): %s" % (os.path.relpath(cmd[-2], tmp) if cmd[-2].startswith(tmp) else
                                                 " ".join(cmd), res or ("green" if ok else "red"))
        else:
            ok, check = True, "no memory checker (kit.memory_check in .kit/config.json names one)"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not ok:
        return ("%s, the project's memory checker is red on the compacted tree (nothing moved); fix what it names and "
                "compact again:\n%s\n%s" % ("compact (dry-run): would be REFUSED" if dry_run else "compact: REFUSED",
                                            check, plan)) + tail
    if dry_run:
        return "compact (dry-run): would archive %d file(s):\n%s\n%s" % (len(to_move), plan, check) + tail
    if on_board:
        # the posts first: nothing leaves memory until every point and issue is on the board (and sent there)
        failed = [pid for pid, doc in planned if not board.write(pid, doc)]
        has = getattr(board, "has_comment", None)
        failed += [cid for cid, c in notes if not (has and has(cid)) and not board.comment(cid, c)]
        if failed:
            return ("compact: the board did not take %d post(s) (%s); nothing archived: is the board server running?"
                    % (len(failed), ", ".join(failed[:5]))) + tail
        unsent = [pid for pid in [p for p, _ in planned] + matched + [c for c, _ in notes] if not board.sent(pid)]
        if unsent:
            return ("compact: %d post(s) or comment(s) are in the board's local copy, not yet on the Artifact; nothing archived. Send "
                    "them: %s; then `kit.py compact` again." % (len(unsent), board.push_hint() or "kit.py artifact post <id>")
                    ) + tail
    _apply_compaction(mdir, ops)
    return "compact: archived %d file(s) into %s (updated archive/digest.md)\n%s" % (
        len(to_move), os.path.relpath(os.path.join(mdir, "archive"), base), check) + tail


def report_metrics(m, db_path=None):
    """Compute weekly ROI & board self-audit metrics (posts, open questions, owner wait p50/p95, DB/blob health)."""
    db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
    posts, comments = {}, []
    db_kb = 0
    blob_count = missing_blobs = 0
    if os.path.isfile(db):
        db_kb = round(os.path.getsize(db) / 1024.0, 1)
        blob_dir = os.path.join(os.path.dirname(db), "blobs")
        if os.path.isdir(blob_dir):
            blob_count = sum(1 for fn in os.listdir(blob_dir) if re.fullmatch(r"[a-fA-F0-9]{16,64}", fn))
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            ref_blobs = set()
            for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
                for bid in re.findall(r"/_blob/([a-fA-F0-9]{16,64})", raw or ""):
                    ref_blobs.add(bid)
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if coll == "posts" and not did.startswith("_"):
                    posts[did] = d
                elif coll == "comments":
                    d["_id"] = did
                    comments.append(d)
            missing_blobs = sum(1 for b in ref_blobs if not os.path.isfile(os.path.join(blob_dir, b)))
        finally:
            conn.close()
    by_col = {"todo": 0, "question": 0, "info": 0, "done": 0}
    oldest_q_age_h = 0.0
    oldest_q_id = ""
    now_dt = datetime.now(timezone.utc)
    for pid, p in posts.items():
        if p.get("removed"):
            continue
        col = str(p.get("column") or "info")
        by_col[col] = by_col.get(col, 0) + 1
        if col == "question" and p.get("created_at"):
            try:
                age_h = (now_dt - iso(str(p["created_at"]))).total_seconds() / 3600.0
                if age_h > oldest_q_age_h:
                    oldest_q_age_h, oldest_q_id = age_h, pid
            except ValueError:
                pass
    by_post = {}
    owner_cmts = 0
    for c in comments:
        by_post.setdefault(str(c.get("post_id") or ""), []).append(c)
        if c.get("from") in ("owner", "viewer"):
            owner_cmts += 1
    waits_min = []
    for cs in by_post.values():
        cs.sort(key=lambda x: str(x.get("created_at") or ""))
        pending_t = None
        for c in cs:
            ts = str(c.get("created_at") or "")
            if not ts:
                continue
            try:
                dt = iso(ts)
            except ValueError:
                continue
            if c.get("from") in ("owner", "viewer") and not c.get("like"):
                if pending_t is None:
                    pending_t = dt
            elif c.get("from") not in ("owner", "viewer", "clerk") and pending_t is not None:
                diff = (dt - pending_t).total_seconds() / 60.0
                if 0 <= diff <= 1440:
                    waits_min.append(diff)
                pending_t = None
    waits_min.sort()
    def pct(arr, q):
        if not arr:
            return None
        idx = min(len(arr) - 1, int(round((len(arr) - 1) * q)))
        return round(arr[idx], 1)
    p50, p95 = pct(waits_min, 0.5), pct(waits_min, 0.95)
    st = read_state(m)
    last_sync = st.get("last_sync") or "(never)"
    lines = [
        "# Board Self-Audit & ROI Report",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Posts (Action / Decisions / Updates / Done) | %d (%d / %d / %d / %d) |" % (sum(by_col.values()), by_col["todo"], by_col["question"], by_col["info"], by_col["done"]),
        "| Comments (total / owner) | %d / %d |" % (len(comments), owner_cmts),
        "| Owner reply wait (p50 / p95, n=%d) | %s / %s min |" % (len(waits_min), p50 if p50 is not None else "n/a", p95 if p95 is not None else "n/a"),
        "| Oldest open question | %s |" % (("%s (%.1fh)" % (oldest_q_id, oldest_q_age_h)) if oldest_q_id else "none"),
        "| SQLite DB size | %.1f KB |" % db_kb,
        "| Blobs (local / missing refs) | %d / %d |" % (blob_count, missing_blobs),
        "| Mirror last sync | %s |" % last_sync,
    ]
    return "\n".join(lines) + "\n"


def portfolio_summary(config_path=None, roots=None):
    """Aggregate open counts across multiple project boards (multi-project federation, issue #3)."""
    projects = []
    if config_path and os.path.isfile(config_path):
        cfg = json.load(open(config_path, encoding="utf-8"))
        for item in cfg.get("projects") or []:
            if isinstance(item, dict) and item.get("path"):
                projects.append((item.get("name") or os.path.basename(item["path"]), item["path"]))
            elif isinstance(item, str):
                projects.append((os.path.basename(item), item))
    for r in (roots or []):
        ap = os.path.abspath(r)
        projects.append((os.path.basename(ap), ap))
    if not projects:
        return "portfolio: pass --config portfolio.json or --roots <dir1> <dir2> ..."
    now_dt = datetime.now(timezone.utc)
    lines = ["# Portfolio Board Index", "", "| Project | Action | Decisions | Updates | Done | Aging >24h |", "|---|---|---|---|---|---|"]
    tot = [0, 0, 0, 0, 0]
    for name, root in projects:
        db = os.path.join(root, ".kit", "board_data", "board.db")
        c_todo = c_q = c_info = c_done = c_age = 0
        if os.path.isfile(db):
            conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
            try:
                for did, raw in conn.execute("SELECT doc_id, data FROM docs WHERE collection='posts'"):
                    if did.startswith("_"):
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if d.get("removed"):
                        continue
                    col = str(d.get("column") or "info")
                    if col == "todo": c_todo += 1
                    elif col == "question": c_q += 1
                    elif col == "done": c_done += 1
                    else: c_info += 1
                    if col in ("todo", "question") and d.get("created_at"):
                        try:
                            if (now_dt - iso(str(d["created_at"]))).total_seconds() >= 86400:
                                c_age += 1
                        except ValueError:
                            pass
            finally:
                conn.close()
        tot[0] += c_todo; tot[1] += c_q; tot[2] += c_info; tot[3] += c_done; tot[4] += c_age
        lines.append("| %s | %d | %d | %d | %d | %d |" % (name, c_todo, c_q, c_info, c_done, c_age))
    lines.append("| **Total** | **%d** | **%d** | **%d** | **%d** | **%d** |" % tuple(tot))
    return "\n".join(lines) + "\n"


BOARD_SOURCE = {}       # CL16: where the last read of the board came from, and its age (resume and train say it)
_GIT_COPY_CACHE = {}


def _git_ref_time(repo, ref):
    r = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%cI", ref, "--"], capture_output=True, text=True, timeout=10)
    return _utc(r.stdout.strip()) if r.returncode == 0 else ""


def _git_copy_docs(m):
    """The board as its git copy holds it: the newer of origin/<branch> and the local <branch> (git objects only, no
    network), with the mirror worktree's files on top where they are newer. -> (posts, comments, info)."""
    key = os.path.abspath(str(m or ""))
    if key in _GIT_COPY_CACHE:
        return _GIT_COPY_CACHE[key]
    import io
    import tarfile
    branch = str((CONFIG.get("mirror") or {}).get("branch") or BRANCH or "board-mirror")
    posts, comments, info = {}, {}, {"ref": "", "at": ""}

    def put(coll, did, data):
        tgt = posts if coll == "posts" else comments
        if did not in tgt or _doc_time(data) > _doc_time(tgt[did]):
            tgt[did] = data
    try:
        refs = [(r, _git_ref_time(ROOT, r)) for r in ("origin/" + branch, branch)
                if subprocess.run(["git", "-C", ROOT, "rev-parse", "--verify", "--quiet", r + "^{commit}"],
                                  capture_output=True, timeout=5).returncode == 0]
        for ref, at in sorted(refs, key=lambda x: x[1]):          # the newer ref last: it wins a same-time tie
            arc = subprocess.run(["git", "-C", ROOT, "archive", "--format=tar", ref, "board"], capture_output=True, timeout=30)
            if arc.returncode != 0 or not arc.stdout:
                continue
            if at >= info["at"]:
                info.update(ref=ref, at=at)
            with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:*") as tf:
                for mem in tf.getmembers():
                    parts = tar_name(mem.name).split("/")
                    if not mem.isfile() or len(parts) != 3 or parts[0] != "board" or parts[1] not in ("posts", "comments") \
                            or not parts[2].endswith(".json"):
                        continue
                    try:
                        data = json.loads(tf.extractfile(mem).read().decode("utf-8"))
                    except (ValueError, UnicodeDecodeError, AttributeError):
                        continue
                    if isinstance(data, dict) and isinstance(data.get("data"), dict) and set(data) <= {"id", "data", "version", "updated_at"}:
                        data = data["data"]
                    if isinstance(data, dict):
                        put(parts[1], parts[2][:-5], data)
    except (OSError, subprocess.SubprocessError):
        pass
    for coll in ("posts", "comments"):
        d = os.path.join(str(m or ""), "board", coll)
        if not os.path.isdir(d):
            continue
        if not info["ref"]:
            info.update(ref=d, at=_git_ref_time(str(m), "HEAD") if os.path.exists(os.path.join(str(m), ".git")) else "")
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json"):
                try:
                    with open(os.path.join(d, fn), encoding="utf-8") as fh:
                        put(coll, fn[:-5], json.load(fh))
                except (OSError, ValueError):
                    pass
    _GIT_COPY_CACHE[key] = (posts, comments, info)
    return posts, comments, info


def _copy_age(at):
    t = _utc(at)
    if not t:
        return "age unknown"
    s = (datetime.now(timezone.utc) - datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds()
    s = max(0, int(s))
    return "%d s old" % s if s < 120 else "%d min old" % (s // 60) if s < 7200 else "%d h old" % (s // 3600) if s < 172800 \
        else "%d days old" % (s // 86400)


def fetch_board_copy(force=False):
    """CL16: bring origin/board-mirror here (at most every 5 minutes, or now when there is no local board), so a fresh
    clone or a web session reads the board everyone writes. Never blocks long: 20 s, a failure only noted."""
    branch = str((CONFIG.get("mirror") or {}).get("branch") or BRANCH or "board-mirror")
    stamp = os.path.join(ROOT, ".kit", "run", "mirror-fetch.stamp")
    if not force and os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < 300:
        return ""
    try:
        r = subprocess.run(["git", "-C", ROOT, "fetch", "-q", "--no-tags", "origin",
                            "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch)], capture_output=True, text=True, timeout=20)
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        open(stamp, "a").close()
        os.utime(stamp, None)
        _GIT_COPY_CACHE.clear()
        return "" if r.returncode == 0 else "fetch of origin/%s failed: %s" % (branch, (r.stderr or r.stdout).strip()[-160:])
    except (OSError, subprocess.SubprocessError) as e:
        return "fetch of origin/%s failed: %s" % (branch, e)


def board_source_line():
    s = BOARD_SOURCE
    if not s:
        return ""
    return "(board read from %s)" % s.get("text", "?")


def _load_board_docs(m, db_path=None):
    """Load posts and comments from the local SQLite board.db and, for the project's own board, its git copy
    (board-mirror: origin's and the local branch, and the worktree): per document the newer copy wins (updated_at),
    so a post made elsewhere (web, another computer) is read here before the board server imports it, and nothing is
    lost. With no board.db (a fresh clone), the git copy alone. BOARD_SOURCE says which and how old (CL16)."""
    posts, comments = {}, {}
    db_path = db_path or NAMED_DB
    db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
    gone = set()
    if os.path.isfile(db):
        try:
            conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
            try:
                for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
                    try:
                        doc = json.loads(raw)
                    except ValueError:
                        continue
                    if coll == "posts":
                        posts[did] = doc
                    else:
                        comments[did] = doc
                try:
                    gone = {(c, i) for c, i in conn.execute(
                        "SELECT DISTINCT collection, doc_id FROM changes WHERE op='delete' AND collection IN ('posts','comments')")}
                except sqlite3.Error:
                    gone = set()
            finally:
                conn.close()
        except sqlite3.Error as e:                   # M15: a refused read is said (BOARD_ERRORS), never an empty board
            posts, comments = {}, {}
            BOARD_ERRORS.append("the board's database %s cannot be read: %s" % (os.path.relpath(db, ROOT), e))
    # the project's own git copy is read only for the project's own board: never for an explicit --db, a caller's
    # folder (m other than the configured mirror), the sentinel, or KIT_BOARD_GIT_READ=0 (CR-cl16: a read pointed at
    # a temp folder showed the owner's real comments from origin/board-mirror)
    own_board = db_path is None and os.path.basename(str(m or "")) != "board-mirror-missing" \
        and str(os.environ.get("KIT_BOARD_GIT_READ") or "1") != "0"
    if own_board:
        try:
            own_board = os.path.realpath(str(m)) == os.path.realpath(mirror_dir(argparse.Namespace(mirror=None)))
        except (OSError, TypeError):
            own_board = False
    if posts or comments:
        BOARD_SOURCE.clear()
        BOARD_SOURCE.update(kind="db", text="the local board (%s)" % os.path.relpath(db, ROOT))
        if not own_board:
            return posts, comments
        gp, gc, info = _git_copy_docs(m)
        newer = 0
        for tgt, src, coll in ((posts, gp, "posts"), (comments, gc, "comments")):
            for did, gdoc in src.items():
                if (coll, did) in gone and did not in tgt:
                    continue                       # deleted on this board: its git copy does not bring it back
                if did not in tgt or _doc_time(gdoc) > _doc_time(tgt[did]):
                    newer += 1
                    tgt[did] = gdoc
        if info.get("ref"):
            BOARD_SOURCE.update(kind="db+git", text="the local board and its git copy %s (%s): %d document(s) newer in git" % (
                info["ref"], _copy_age(info["at"]), newer) if newer else "the local board (git copy %s, %s, adds nothing newer)" % (
                info["ref"], _copy_age(info["at"])))
        return posts, comments
    if not own_board:
        # an explicit --db, a caller's folder, or a caller that asks the board server next: m's files only (no git)
        for coll, target in (("posts", posts), ("comments", comments)):
            d = os.path.join(m, "board", coll)
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                if fn.endswith(".json"):
                    try:
                        target[fn[:-5]] = json.load(open(os.path.join(d, fn), encoding="utf-8"))
                    except (OSError, ValueError):
                        pass
        return posts, comments
    gp, gc, info = _git_copy_docs(m)
    if gp or gc:
        BOARD_SOURCE.clear()
        BOARD_SOURCE.update(kind="git", text="its git copy %s (%s; no local board here)" % (info.get("ref") or "?", _copy_age(info.get("at"))))
    return dict(gp), dict(gc)


def _first_summary_line(body):
    for line in str(body or "").splitlines():
        s = line.strip().lstrip("#").strip()
        if s and not s.startswith("|") and not s.startswith("```"):
            return s[:160]
    return ""


# ---------------------------------------------------------------- the post format and reviews (Claude Code CLI)
DENOM = re.compile(r"\d\s*/\s*\d|\bof\b|\bout of\b|\bper\b|\bvs\.?\b|[<>=\u2264\u2265]")


def _kit_config():
    try:
        with open(os.path.join(ROOT, ".kit", "config.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return CONFIG or {}


def _slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:n].strip("-") or "x"


def _get_post(pid, db_path=None):
    """A post's data: from the board server (works from a part's worktree), else the local database."""
    try:
        r = _board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "doc/posts/" + urllib.parse.quote(pid, safe=""),
                           token=_resolve_board_token(None))
        if r.get("exists") is not False and isinstance(r.get("data"), dict):
            return r["data"]
    except Exception:
        pass
    posts, _ = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=db_path)
    return posts.get(pid)


def _get_comment(cid, db_path=None):
    """A comment's data, from the board server or the local database; None when it is not on this board."""
    try:
        r = _board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "doc/comments/" + urllib.parse.quote(cid, safe=""),
                           token=_resolve_board_token(None))
        if r.get("exists") is not False and isinstance(r.get("data"), dict):
            return r["data"]
    except Exception:
        pass
    _, comments = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=db_path)
    return comments.get(cid)


def field_text(moment, role="part", train=None):
    """The fields this moment opens, as text ("" when none)."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "open_fields"):
        return ""
    try:
        lines = led.field_lines(led.open_fields(_resolve_memory_dir(), role, moment=moment, kit_root=ROOT, train=train), ROOT)
    except (OSError, ValueError, KeyError):
        return ""
    return "\n".join(lines).strip()


def _post_gate():
    for d in (os.path.join(ROOT, ".kit"), os.path.join(ROOT, "kit", "board")):
        p = os.path.join(d, "post_gate.py")
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_post_gate", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def _post_comments(pid, db_path=None):
    """{id: comment} under a post: from the board server (a part's worktree has no database), else the local database."""
    try:
        r = _board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")),
                           "db/comments?" + urllib.parse.urlencode({"where": json.dumps([["post_id", "==", pid]]), "limit": "500"}),
                           token=_resolve_board_token(None))
        if isinstance(r.get("docs"), list):
            return {d["id"]: d.get("data") or {} for d in r["docs"]}
    except Exception:
        pass
    try:
        _, comments = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=db_path)
    except Exception:
        return {}
    return {i: c for i, c in comments.items() if c.get("post_id") == pid}


def unanswered_under(comments):
    """His words under a post with no later word of anyone else in their thread: [(id, text)]."""
    out = []
    for i, c in comments.items():
        if c.get("from") != "owner" or c.get("like") or c.get("answer") or c.get("removed") or not str(c.get("text") or "").strip() or \
                str(c["text"]).startswith("Answer:") or str(c["text"]).strip() == "\U0001F44D":
            continue
        ids = {i, str(c.get("thread_id") or ""), str(c.get("reply_to") or "")} - {""}
        if not any(o.get("from") != "owner" and not o.get("like") and str(o.get("created_at") or "") >= str(c.get("created_at") or "") and
                   ids & {str(o.get("reply_to") or ""), str(o.get("thread_id") or "")} - {""} for o in comments.values()):
            out.append((i, re.sub(r"\s+", " ", str(c["text"])).strip()))
    return out


def check_his_words(pid, p, db_path=None):
    """(errors, notes): each comment of his that started the step (`sources`) is in `asked`, so a bar answers it; each one
    under the post has an answer. A step that proves its own test and misses what he asked is what this refuses."""
    err, notes = [], []
    asked = {str(a.get("id")) for a in _as_list(p.get("asked")) if isinstance(a, dict)}
    for s in [str(x) for x in _as_list(p.get("sources"))]:
        c = _get_comment(s, db_path=db_path)
        if c is None:
            notes.append("source %s: not on this board, not checked" % s)
        elif c.get("from") == "owner" and s not in asked and not c.get("like"):
            err.append("asked: his comment %s started this step and nothing answers it: add {\"id\": \"%s\", \"quote\": \"<his words>\"} to "
                       "`asked` and name it in the bar that shows it done (\"... (asked %s)\"): %r" % (s, s, s, str(c.get("text") or "")[:80]))
    for i, t in unanswered_under(_post_comments(pid, db_path=db_path)):
        err.append("his comment %s has no answer: `python3 -I .kit/board_cli.py reply %s --comment-id %s --from %s --text ...`: %r" % (
            i, pid, i, p.get("part") or "agent", t[:80]))
    return err, notes


def check_asked(p, db_path=None):
    """(errors, notes) of a post's `asked`: his words that started the step, [{"id": <comment id>, "quote": ...}].
    Each must be answered by a bar or a not_checked item that names `asked <id>`, and each quote must be in that
    comment's text when the comment is on this board (a few hundred tokens, written once at turn 1)."""
    err, notes = [], []
    asked = _as_list(p.get("asked"))
    if not asked:
        return err, notes
    said = " \n ".join(str(x) for x in _as_list(p.get("bars")) + _as_list(p.get("not_checked")))
    norm = lambda t: re.sub(r"\s+", " ", str(t or "")).strip().lower()
    for a in asked:
        a = a if isinstance(a, dict) else {"quote": str(a)}
        cid, quote = str(a.get("id") or "").strip(), str(a.get("quote") or "").strip()
        if not cid or not quote:
            err.append("asked: each entry needs his comment's id and his words: {\"id\": ..., \"quote\": ...}")
            continue
        if not re.search(r"asked\s+%s\b" % re.escape(cid), said):
            err.append("asked %s: answered by no bar and no not_checked (name it: \"... (asked %s)\"): %r"
                       % (cid, cid, quote[:80]))
        c = _get_comment(cid, db_path=db_path)
        if c is None:
            notes.append("asked %s: comment not on this board, the quote is not verified" % cid)
        elif norm(quote) not in norm(c.get("text")):
            err.append("asked %s: the quote is not in that comment (copy his words as he wrote them): %r" % (cid, quote[:80]))
    return err, notes


def _as_list(v):
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


EMBED_RE = re.compile(r"`((?:\./)?docs/[^`\s]+\.md)\s*\u00a7[^`]*`")


def part_docs(root, part):
    """The repo docs/*.md files a part wrote: docs/<PART>.md (any case), and every docs/*.md added on this branch since
    it left main (committed or not yet), docs/prompts/ aside (the kit writes those)."""
    out = set()
    part = str(part or "").strip().lower()
    base = ""
    for ref in ("origin/main", "main"):
        r = _git(root, "merge-base", "HEAD", ref, text=True)
        if r.returncode == 0 and r.stdout.strip():
            base = r.stdout.strip()
            break
    names = []
    if base:
        names += _git(root, "diff", "--name-only", "--diff-filter=A", base, "HEAD", "--", "docs", text=True).stdout.split()
    names += _git(root, "ls-files", "--others", "--exclude-standard", "--", "docs", text=True).stdout.split()
    for n in names:
        if n.endswith(".md") and not n.startswith("docs/prompts/"):
            out.add(n)
    for n in glob.glob(os.path.join(root, "docs", "*.md")):
        if part and os.path.splitext(os.path.basename(n))[0].lower() == part:
            out.add("docs/" + os.path.basename(n))
    return out


def check_body_in_post(p, root=ROOT):
    """CL36 (the owner, 2026-11-24: "why sessions are writing out documents and linking them inside posts section by
    section instead of keeping everything in a post?"): a part's result lives in its post body; a body that is mostly
    `docs/X.md \u00a7 Section` embeds of a docs file the part wrote is refused. Embeds of files it did not write (the
    kit's guides, an earlier part's report) stay allowed, and so do posts written before this rule (done is not rerun)."""
    body = str(p.get("body") or "")
    hits = EMBED_RE.findall(body)
    if not hits:
        return []
    mine = part_docs(root, p.get("part"))
    own = [h for h in hits if h.lstrip("./") in mine]
    if not own:
        return []
    lines, infence = [], False
    for l in body.splitlines():
        t = l.strip()
        if t.startswith("```"):
            infence = not infence
            lines.append("fence")
            continue
        if infence or not t or re.match(r"#{1,6}\s", t):
            continue
        lines.append(t)
    embed_lines = [l for l in lines if any(o in l for o in own) and len(EMBED_RE.sub("", l).strip(" -*:.,;")) < 40]
    if len(own) >= 2 and len(embed_lines) * 2 >= len(lines):
        files = sorted({o.lstrip("./") for o in own})
        return ["body: %d of its %d lines only embed sections of %s, a docs file this step wrote: the result lives in "
                "the post body (CL36). Put the text in the body under ## sections, pictures as ![what](path.png), "
                "diagrams as ```mermaid or ```svg blocks; then drop the file" % (len(embed_lines), len(lines), ", ".join(files))]
    return []


def _on_branch(root, branch, path):
    """True when `path` is committed on the part's branch (origin/<branch>, else <branch>): the orchestrator
    runs done from its own checkout of main, where a part's new file is not yet (CL77, 2026-11-30)."""
    branch = str(branch or "").strip()
    if not branch or branch in ("main", "master"):
        return False
    for ref in ("origin/" + branch, branch):
        try:
            r = subprocess.run(["git", "-C", root, "cat-file", "-e", "%s:%s" % (ref, path)],
                               capture_output=True, timeout=10)
        except Exception:
            return False
        if r.returncode == 0:
            return True
    return False


# measured: 2026-12-04, step post bodies run p50 1843, p90 4246 characters (215 posts on the board; measure_limits.py
# bodies): the nudge goes to the longest tenth
def check_done(p, root=ROOT, body_max=4246):
    """(errors, warnings) of a post against the kit's post format (.kit/BOARD.md § The post format)."""
    err, warn = [], []
    verdict = str(p.get("verdict") or "").strip()
    if not verdict:
        err.append("verdict: missing (one plain sentence that answers the task; the train view and the card show it)")
    elif len(verdict) > 240 or "\n" in verdict:
        err.append("verdict: %d characters; one sentence of at most 240 (the detail goes in the body or docs/)" % len(verdict))
    bars = [str(b).strip() for b in _as_list(p.get("bars")) if str(b).strip()]
    if not bars:
        err.append("bars: missing (each measured number with its denominator, or [\"none: <why nothing was measured>\"])")
    for b in bars:
        if b.lower().startswith("none"):
            continue
        if not re.search(r"\d", b):
            err.append("bars: %r has no number" % b[:60])
        elif not DENOM.search(b):
            warn.append("bars: %r has no denominator or reference (n of N, x/y, per, vs, <= bar)" % b[:60])
    for a in _as_list(p.get("artifacts")):
        a = str(a).strip()
        if not a or a.startswith(("http://", "https://", "/_blob/")):
            continue
        path = a.split(" \u00a7 ")[0].split(" \u00a7")[0].strip().strip("`")
        if not os.path.exists(os.path.join(root, path)) and not _on_branch(root, p.get("branch"), path):
            err.append("artifacts: %s does not exist in the repo (commit it, or link it as /_blob/<id>)" % path)
    if not _as_list(p.get("not_checked")):
        err.append("not_checked: missing (what you did NOT check; [\"nothing left unchecked\"] if so)")
    body = str(p.get("body") or "")
    if len(body) > body_max:
        # Not an error: the post is where the detail goes. Only a nudge to keep the answer first and the sections clear.
        warn.append("body: %d characters (over %d): fine if it is the result itself, with ## sections (they fold); "
                    "pictures and diagrams go in it too" % (len(body), body_max))
    err += check_body_in_post(p, root=root)
    # Say it once: a body that embeds a repo doc points to its sections; it does not repeat them.
    docs = set(re.findall(r"`([^`\s]+\.md)(?:\s*\u00a7[^`]*)?`", body)) | {
        str(a).split(" \u00a7")[0].strip("` ") for a in _as_list(p.get("artifacts")) if str(a).split(" \u00a7")[0].strip("` ").endswith(".md")}
    blines = {l.strip() for l in body.splitlines() if len(l.strip()) >= 40}
    for doc in sorted(docs):
        try:
            with open(os.path.join(root, doc), encoding="utf-8") as fh:
                dlines = {l.strip() for l in fh if len(l.strip()) >= 40}
        except OSError:
            continue
        same = len(blines & dlines)
        if same >= 3:
            warn.append("body: %d lines repeat %s: point to its sections (`%s \u00a7 Section`) instead of copying them"
                        % (same, doc, doc))
    if len(body) > 1200 and not re.search(r"^#{2,4}\s", body, re.M):
        warn.append("body: %d characters and no ## sections: put what he must know first (the lead always shows), "
                    "the rest under ## headings (they fold; see `kit.py sections`)" % len(body))
    if any(re.search(r"\d", b) for b in bars if not b.lower().startswith("none")) and not str(p.get("check") or "").strip():
        pass                                             # said below: a step has a check
    if not str(p.get("check") or "").strip():
        err.append("check: missing (the one command that shows the task is done, or `manual: <what the review does and must see>`): "
                   "a step with no check proves nothing")
    if str(p.get("check") or "").strip() and not str(p.get("breaks") or "").strip():
        err.append("breaks: missing (how to make `check` fail: a command that plants a fault or feeds a bad input, e.g. "
                   "`sed -i 's/a + b/a - b/' calc.py`, or `manual: <what the review does>` for a browser step); "
                   "a check that cannot fail proves nothing")
    if not str(p.get("handoff") or "").strip():
        warn.append("handoff: missing (what the next step needs from yours)")
    return err, warn


def sections(db_path=None):
    """What the board learned from the owner's opening and folding of ## sections (posts/_prefs.sections)."""
    p = _get_post("_prefs", db_path=db_path) or {}
    secs = p.get("sections") or {}
    opens = sorted((k for k, v in secs.items() if (v.get("score") or 0) >= 2), key=lambda k: -secs[k]["score"])
    folds = sorted((k for k, v in secs.items() if (v.get("score") or 0) <= -2), key=lambda k: secs[k]["score"])
    if not secs:
        return ("Nothing learned yet: sections open by default; audit-like ones (What I checked, Not checked, Commits, "
                "Details, Log) fold; a heading ending in {fold} folds.")
    return "\n".join([
        "He opens (shown open everywhere): " + (", ".join(opens) or "none yet"),
        "He folds (folded everywhere): " + (", ".join(folds) or "none yet"),
        "Still learning: " + (", ".join(sorted(k for k in secs if k not in opens and k not in folds)) or "none"),
        "Put what he opens in the lead or in those sections; never put what he must know under a heading he folds."])


MANUAL = "manual:"


def _as_command(v):
    """A `check` or `breaks` value as a shell command, or None when it is `manual: ...` (the review performs it)."""
    s = str(v or "").strip()
    if len(s) >= 2 and s[0] == s[-1] == "`":
        s = s.strip("`").strip()
    if not s or s.lower().startswith(MANUAL):
        return None
    return s


def _git(root, *args, **kw):
    return subprocess.run(["git", "-C", root] + list(args), capture_output=True, **kw)


def _part_branch(p):
    """The part's branch a post names (proof.branch, else branch); "" for none or the trunk."""
    pr = p.get("proof") if isinstance(p.get("proof"), dict) else {}
    br = str(pr.get("branch") or p.get("branch") or "").strip()
    return "" if br in ("main", "master") else br


def _part_ref(p, root=ROOT):
    """The part's branch tip (origin/<branch>, else <branch>) when `done` runs from another checkout (the orchestrator's
    main): the check then runs on the part's work, never on the checker's tree (owner, 2026-11-30: "a part should never
    have to redo stuff"). None when root is on that branch already, or the post names none."""
    br = _part_branch(p)
    if not br:
        return None
    cur = _git(root, "rev-parse", "--abbrev-ref", "HEAD", text=True)
    if cur.returncode == 0 and cur.stdout.strip() == br:
        return None
    for ref in ("origin/" + br, br):
        if _git(root, "rev-parse", "--verify", "-q", ref + "^{commit}").returncode == 0:
            # a branch already merged into this checkout is checked here: its tip is older than the trunk's fixes
            # (MAP5, 2026-12-03: origin/map5, 83 commits behind main, failed a test main had fixed)
            if _git(root, "merge-base", "--is-ancestor", ref, "HEAD").returncode == 0:
                return None
            return ref
    return None


def _copy_board_db(root, dst):
    """The local board (.kit/board_data/board.db, not in git) copied into a throwaway copy, consistent under WAL: a goal
    test on the real board reads it there too (2026-12-04: CL81's I9, run by done in a copy, skipped "no local
    board here"). A copy, so a test that writes it never touches the real board."""
    src = os.path.join(root, ".kit", "board_data", "board.db")
    out = os.path.join(dst, ".kit", "board_data", "board.db")
    if not os.path.isfile(src) or os.path.exists(out):
        return
    try:
        import sqlite3
        os.makedirs(os.path.dirname(out), exist_ok=True)
        a, b = sqlite3.connect("file:%s?mode=ro" % src, uri=True), sqlite3.connect(out)
        with b:
            a.backup(b)
        a.close(); b.close()
    except (OSError, sqlite3.Error):
        pass


@contextlib.contextmanager
def throwaway_copy(root=ROOT, ref=None):
    """A copy of the work as it stands (commits, uncommitted edits and new files): a detached git worktree when root
    is a git checkout with a commit, else a plain directory copy. Removed afterwards; root itself is never touched.
    With `ref`, the copy is that commit alone (the part's branch), without root's own edits."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="kit-breaks-")
    dst = os.path.join(tmp, "work")
    top = _git(root, "rev-parse", "--show-toplevel", text=True)
    use_git = (top.returncode == 0 and os.path.realpath(top.stdout.strip()) == os.path.realpath(root)
               and _git(root, "rev-parse", "--verify", "-q", "HEAD").returncode == 0)
    try:
        if use_git:
            r = _git(root, "worktree", "add", "--detach", "-q", dst, ref or "HEAD", text=True)
            if r.returncode != 0:
                raise RuntimeError("git worktree add failed: " + (r.stderr or "").strip()[-300:])
            diff = b"" if ref else _git(root, "diff", "HEAD", "--binary").stdout
            if diff.strip():
                r = subprocess.run(["git", "-C", dst, "apply", "--whitespace=nowarn", "-"], input=diff, capture_output=True)
                if r.returncode != 0:
                    raise RuntimeError("could not carry uncommitted edits into the copy: "
                                       + r.stderr.decode("utf-8", "replace").strip()[-300:])
            new = "" if ref else _git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout.decode("utf-8", "replace")
            for rel in filter(None, new.split("\0")):
                src, out = os.path.join(root, rel), os.path.join(dst, rel)
                if os.path.isfile(src) or os.path.islink(src):
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    shutil.copy2(src, out, follow_symlinks=False)
        else:
            shutil.copytree(root, dst, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        _copy_board_db(root, dst)
        yield dst
    finally:
        if use_git:
            _git(root, "worktree", "remove", "--force", dst)
            _git(root, "worktree", "prune")
        shutil.rmtree(tmp, ignore_errors=True)


def _run_in(cmd, cwd, timeout, extra_env=None, keep=None):
    """(exit code, last lines of its output) of a shell command run in cwd; a timeout counts as exit 124. `keep`: a list
    the whole output is appended to (CL80: the test names a check ran are read from it)."""
    env = dict(os.environ, KIT_BREAKS_COPY="1", **(extra_env or {}))
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env,
                           stdin=subprocess.DEVNULL)
        rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        rc, out = 124, "timed out after %d s" % timeout
    if keep is not None:
        keep.append(out)
    tail = " / ".join([l.strip() for l in out.splitlines() if l.strip()][-3:])
    return rc, tail[-300:]


REVERT = re.compile(r"^revert(?:\s+(\S+))?\s*$", re.I)


def _revert_base(root, arg=None):
    """The commit a step's work started from: `arg` when given, else where HEAD left the trunk (kit.main_branch)."""
    if arg:
        return arg
    trunk = (_kit_config().get("kit") or {}).get("main_branch") or "main"
    for ref in ("origin/" + trunk, trunk):
        r = _git(root, "merge-base", "HEAD", ref, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return trunk


def _merged_change(root, ref):
    """(parent, merge) of the trunk merge that brought a merged part branch `ref` into HEAD: its net change is
    parent..merge. None when no such merge commit is on HEAD's first-parent line (a fast-forward)."""
    r = _git(root, "rev-list", "--first-parent", "--merges", "--reverse", ref + "..HEAD", text=True)
    for m in (r.stdout.split() if r.returncode == 0 else []):
        if _git(root, "merge-base", "--is-ancestor", ref, m + "^2").returncode == 0:
            return m + "^1", m
    return None


def _revert_merged_in(work, parent, merge):
    """Undo, in `work`, only what one trunk merge brought (parent..merge, its tests kept): a merged step checked on
    the trunk breaks by its own change, never by the trunk's later commits."""
    names = _git(work, "diff", "--name-only", "-z", parent, merge).stdout.decode("utf-8", "replace").split("\0")
    code = [n for n in names if n and not is_test_file(n)]
    if not code:
        return False, "breaks: revert has nothing to revert (the merge %s changed only tests)" % merge[:12]
    diff = _git(work, "diff", "--binary", parent, merge, "--", *code).stdout
    r = subprocess.run(["git", "-C", work, "apply", "-R", "--3way", "--whitespace=nowarn", "-"], input=diff,
                       capture_output=True)
    if r.returncode != 0:
        return False, "breaks: could not revert the merge's change: " + r.stderr.decode("utf-8", "replace").strip()[-300:]
    return True, "reverted the change merge %s brought (its tests kept)" % merge[:12]


def _revert_in(work, root, arg=None):
    """Undo the step's own change in the throwaway copy `work` (committed, uncommitted and new files alike), so the
    old version is the made-to-fail one: no new art, about 0 tokens. (ok, message). `arg` may be a (parent, merge)
    pair: a merged step's own change only (_merged_change)."""
    if not os.path.isdir(os.path.join(work, ".git")) and not os.path.isfile(os.path.join(work, ".git")):
        return False, "breaks: revert needs a git checkout (this work is not one)"
    if isinstance(arg, tuple):
        return _revert_merged_in(work, *arg)
    base = _revert_base(root, arg)
    if _git(work, "rev-parse", "--verify", "-q", base + "^{commit}").returncode != 0:
        return False, "breaks: revert base %r is not a commit here (write `revert <base>`)" % base
    _git(work, "add", "-A")
    # CL80: the step's own tests stay and only its other files go back, so a stress test is seen failing on the old
    # version (reverting the tests too would leave nothing to fail)
    names = _git(work, "diff", "--cached", "--name-only", "-z", base).stdout.decode("utf-8", "replace").split("\0")
    code = [n for n in names if n and not is_test_file(n)]
    if not code:
        return False, ("breaks: revert has nothing to revert (no change but tests since %s): commit the step on its branch, "
                       "or write `revert <base>`" % base[:12])
    diff = _git(work, "diff", "--cached", "--binary", base, "--", *code).stdout
    r = subprocess.run(["git", "-C", work, "apply", "-R", "--index", "--whitespace=nowarn", "-"], input=diff,
                       capture_output=True)
    if r.returncode != 0:
        return False, "breaks: could not revert the step's change: " + r.stderr.decode("utf-8", "replace").strip()[-300:]
    return True, "reverted to %s (its tests kept)" % base[:12]


def _head_sha(root=None):
    r = _git_run("rev-parse", "HEAD", cwd=root or ROOT)
    return r.stdout.strip() if r.returncode == 0 else ""


def start_commit(p, root=ROOT):
    """LG3: the commit a step started from, for `breaks: revert` on a branch with no merge commit of its own: the
    `start_commit` its first session recorded (a relaunch never moves it), else the parent of its first commit since it
    was launched; None when neither is an ancestor of HEAD other than HEAD itself (nothing of the step to revert)."""
    head = _head_sha(root)
    cands = [str(p.get("start_commit") or "").strip()]
    since = min([x for x in (str(p.get("launched_at") or ""), str(p.get("started_at") or "")) if x] or [""])
    if since:
        cands.append(_since_base(root, since) or "")
    for c in cands:
        if not c:
            continue
        full = _git_run("rev-parse", "-q", "--verify", c + "^{commit}", cwd=root).stdout.strip()
        if full and full != head and _git_run("merge-base", "--is-ancestor", full, "HEAD", cwd=root).returncode == 0:
            return full
    return None


# signal: the call's own exit decides; the timeout only stops a call that hangs; a step's check is one suite or less,
# and a suite is stopped at 600 s
def prove_check(p, root=ROOT, timeout=900, runs=None, ref=None):
    """(errors, notes) of running a post's `check` and `breaks` in a throwaway copy of the work: `check` must pass,
    then, after `breaks` is applied, it must fail. A `manual: ...` check or breaks is left to the review. CL80: `check`
    runs with KIT_TESTS_VERBOSE=1 (test runners print each test's name); `runs` gets its whole output, before breaks
    (`before`) and after (`after`), for intent_coverage."""
    err, notes = [], []
    runs = {} if runs is None else runs
    verbose = {"KIT_TESTS_VERBOSE": "1"}
    raw_check, raw_breaks = str(p.get("check") or "").strip(), str(p.get("breaks") or "").strip()
    if not raw_check or not raw_breaks:
        return err, notes  # check_done already says what is missing
    check, breaks = _as_command(raw_check), _as_command(raw_breaks)
    if check is None:
        notes.append("check is manual: the review performs it, and the breaks, by hand")
        return err, notes
    if os.environ.get("KIT_BREAKS_COPY"):
        notes.append("check not run: already inside a breaks copy")
        return err, notes
    try:
        merged = None
        if ref is None:
            ref = _part_ref(p, root)
            br = _part_branch(p)
            if ref is None and br:
                for r in ("origin/" + br, br):
                    if _git(root, "rev-parse", "--verify", "-q", r + "^{commit}").returncode == 0:
                        merged = _merged_change(root, r)
                        break
                if merged:
                    notes.append("check run on this checkout: %s is merged into it; breaks reverts that merge's change"
                                 % br)
                elif REVERT.match(breaks or "") and not REVERT.match(breaks).group(1) \
                        and _git(root, "merge-base", "--is-ancestor", r, "HEAD").returncode == 0:
                    # LG3: the kit knows where the step started (recorded at its start, else found from its start
                    # time): breaks is filled with it, never asked of the part
                    start = start_commit(p, root)
                    if start:
                        merged = start
                        notes.append("breaks: revert %s, the commit %s started from (filled by the kit)" % (start[:12], br))
                    else:
                        err.append("breaks: %s is in this checkout with no merge commit of its own and the kit found no "
                                   "commit it started from: write `revert <the commit it started from>` on the post" % br)
                        return err, notes
        if ref:
            notes.append("check run on %s, not on this checkout" % ref)
        with throwaway_copy(root, ref=ref) as work:
            out = []
            rc, tail = _run_in(check, work, timeout, verbose, keep=out)
            runs["before"] = "".join(out)
            if rc != 0:
                err.append("check: fails before breaks (exit %d) in a copy of the work: %s" % (rc, tail or "no output"))
                return err, notes
            if breaks is None:
                notes.append("check passes (exit 0); breaks is manual: the review performs it and sees check fail")
                return err, notes
            m_rev = REVERT.match(breaks)
            if m_rev:
                ok, msg = _revert_in(work, work if ref else root, m_rev.group(1) or merged)
                rc_b, tail_b = (0, msg) if ok else (1, msg)
                if not ok:
                    err.append(msg)
                    return err, notes
            else:
                rc_b, tail_b = _run_in(breaks, work, timeout)
            if rc_b != 0:
                err.append("breaks: did not apply (exit %d): %s. Write it as a command that plants the fault, "
                           "or as `manual: <what the review does>`" % (rc_b, tail_b or "no output"))
                return err, notes
            out = []
            rc2, _ = _run_in(check, work, timeout, verbose, keep=out)
            runs["after"] = "".join(out)
            if rc2 == 0:
                err.append("check: still passes after breaks: a check that cannot fail is refused (make check test what "
                           "breaks plants, or make breaks plant a fault that check sees)")
            else:
                notes.append("check passes (exit 0) and fails after breaks (exit %d): it can fail" % rc2)
    except (OSError, RuntimeError) as e:
        err.append("breaks: no throwaway copy of the work: %s" % e)
    return err, notes


# signal: the call's own exit decides; the timeout only stops a call that hangs; a step's check is one suite or less,
# and a suite is stopped at 600 s
def pair(pid, answer=None, db_path=None, root=None, timeout=900):
    """A blind before/after pair for a visual step (3 to 5k tokens for the reviewer, against 30k+ for a full review):
    the post's `shot` (a command that writes a PNG to $KIT_SHOT) renders the work as it is and as reverted (the old
    version, as `breaks: revert` does), saved as A and B in random order under .kit/run/pairs/<post>/, the key aside.
    The brief holds his quoted words and the two pictures, nothing else. `answer` scores the reviewer's pick."""
    import secrets
    root = root or ROOT
    d = os.path.join(root, ".kit", "run", "pairs", _slug(pid, 60))
    key_path = os.path.join(d, "key.json")
    if answer:
        try:
            with open(key_path, encoding="utf-8") as fh:
                key = json.load(fh)
        except (OSError, ValueError):
            return 1, "no pair for %s yet: run `kit.py pair %s` first" % (pid, pid)
        pick = str(answer).strip().upper()
        ok = pick == key.get("new")
        key.setdefault("answers", []).append({"pick": pick, "right": ok, "at": _now_z()})
        with open(key_path, "w", encoding="utf-8") as fh:
            json.dump(key, fh)
        if ok:
            return 0, "right: %s is the new version (the one his words asked for); %s is the old one" % (pick, key.get("old"))
        return 1, ("wrong: %s is the old version. The reviewer could not tell the new work from what was there before: "
                   "the change does not answer his words where it shows, or the reviewer did not look" % pick)
    p = _get_post(pid, db_path=db_path)
    if not p:
        return 1, "no post %s on the board" % pid
    shot = _as_command(p.get("shot"))
    if not shot:
        return 1, ("shot: missing on %s (a command that renders the step's picture and writes a PNG to $KIT_SHOT, e.g. "
                   "`node scripts/shot.js --scene night --out \"$KIT_SHOT\"`)" % pid)
    m_rev = REVERT.match(_as_command(p.get("breaks")) or "")
    base = m_rev.group(1) if m_rev else None
    import tempfile
    tmp = tempfile.mkdtemp(prefix="kit-pair-")
    new_png, old_png = os.path.join(tmp, "new.png"), os.path.join(tmp, "old.png")
    try:
        with throwaway_copy(root) as work:
            rc, tail = _run_in(shot, work, timeout, {"KIT_SHOT": new_png})
            if rc != 0 or not os.path.isfile(new_png):
                return 1, "shot: did not write a picture of the work (exit %d): %s" % (rc, tail or "no output")
            ok, msg = _revert_in(work, root, base)
            if not ok:
                return 1, msg
            rc, tail = _run_in(shot, work, timeout, {"KIT_SHOT": old_png})
            if rc != 0 or not os.path.isfile(old_png):
                return 1, "shot: did not write a picture of the old version (exit %d): %s" % (rc, tail or "no output")
        with open(new_png, "rb") as fh:
            nb = fh.read()
        with open(old_png, "rb") as fh:
            ob = fh.read()
        if nb == ob:
            return 1, ("the change is not visible: the step's picture is the same before and after (%s). A visual claim "
                       "needs a shot that shows it" % msg)
        os.makedirs(d, exist_ok=True)
        new = secrets.choice("AB")
        old = "B" if new == "A" else "A"
        for lab, data in ((new, nb), (old, ob)):
            with open(os.path.join(d, lab + ".png"), "wb") as fh:
                fh.write(data)
        with open(key_path, "w", encoding="utf-8") as fh:
            json.dump({"post": pid, "new": new, "old": old, "made_at": _now_z()}, fh)
    except (OSError, RuntimeError) as e:
        return 1, "pair: no throwaway copy of the work: %s" % e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rel = os.path.relpath(d, root)
    lines = ["Blind pair for %s. Read only this, his words and the two pictures (not the code, not the board)." % pid]
    asked = [a for a in _as_list(p.get("asked")) if isinstance(a, dict)]
    if asked:
        lines.append("His words:")
        lines += ['- "%s" (comment %s)' % (str(a.get("quote") or "").strip(), a.get("id")) for a in asked]
    else:
        lines.append("His words: none on the post (add `asked` so the reviewer judges against them)")
    lines += ["Picture A: %s/A.png" % rel, "Picture B: %s/B.png" % rel,
              "Which picture answers his words? Answer: python3 -I .kit/kit.py pair %s --answer A|B" % pid,
              "Then say in the review what you saw. Whether it is what he meant stays his call."]
    return 0, "\n".join(lines)


REFUSAL_KINDS = (                                    # CL78 (M10): what a refusal's text says -> the kind it is counted under
    (r"carries step|carries another step", "branch carries another step"),
    (r"conflict", "conflict in generated files"),
    (r"after its review", "commits after review"),
    (r"trunk moved|merge it first|fails merged", "branch behind the trunk"),
    (r"not on the board yet|local copy differs|stale", "stale board copy"),
)


# The kinds of a `done` refusal that are counted by themselves. RED-EM2-LEDGER-CHECKS-2: each must have one live ledger
# entry naming its check (theme_checked), or every such refusal adds an open line and turns EM2 red on main (F84, F99: tests/test_red_em2_behind_trunk.py).
DONE_COUNTED_KINDS = ("branch carries another step", "branch behind the trunk", "conflict with the trunk", "stale board copy")


BOARD_WRITE_REFUSED = "board write refused (a batch or pinned update met another writer)"   # G2F-CL89: never "conflict with the trunk"
_BOARD_WRITE_RX = r"batch was refused|a document changed there|write was refused|refused write"


def refusal_kind(text):
    t = str(text or "")
    if re.search(_BOARD_WRITE_RX, t, re.I):          # a refused board write is not a git conflict
        return BOARD_WRITE_REFUSED
    if re.search(r"not on the board yet|local copy differs", t, re.I):
        return "stale board copy"
    if re.search(r"carries step|carries another step", t, re.I):
        return "branch carries another step"
    if "conflict" in t.lower():
        return "conflict in generated files" if re.search(r"manifest\.json|artifact-files", t) else "conflict with the trunk"
    for rx, kind in REFUSAL_KINDS:
        if re.search(rx, t, re.I):
            return kind
    return ""


def theme_checked(led, mdir, kind):
    """EM2: the live entry of this theme that names a check (its `enforced_by:` a test, hook, code or refusal), or None.
    A theme has one entry and one check: a refusal of a checked theme is that check doing its job, so it adds no new
    ledger line (17 "stale board copy" lines, 10 "conflict with the trunk" lines came that way); CL89's redo log still
    counts each one with its minutes and tokens."""
    k = theme_norm(kind)
    for e in led.load_entries(mdir):
        if e.get("status") in ("active", "proposed") and k and theme_norm(e.get("theme")) == k \
                and led.check_specs(e.get("enforced_by")):
            return e
    return None


def theme_norm(theme):
    """One spelling per theme: 'Stale-board-copies', 'stale board copie' and 'stale board copy' are one theme. SW1: the
    rule is the ledger's kind_key (one place), so a refusal and the ledger's own counts agree."""
    led = _load_ledger_mod()
    if led is not None and hasattr(led, "kind_key"):
        return led.kind_key(theme)
    return re.sub(r"\s+", " ", str(theme or "").strip().lower()).strip(" .:;")


def record_refusal(pid, text, kind=None, root=None):
    """CL78 (M10): a refusal of `land` / `done`, or a review's redirect, is one fix of its kind in the ledger, by itself (no
    model call), so the third of a kind raises "what keeps coming back". One per (kind, step). Never fails its caller."""
    kind = kind or refusal_kind(text)
    if not kind or not pid or os.environ.get("KIT_NO_LEDGER"):
        return None
    try:
        # Never let a unit test (temp root or temp artifact/mirror dir) pollute the real repo's .board/memory/ledger.md
        if root is not None and os.path.realpath(root) != os.path.realpath(ROOT):
            mdir = os.path.join(root, ".board", "memory")
            if not os.path.isdir(mdir):
                return None
        else:
            if _test_board():                        # RF1: the same rule as the redo log's
                return None
            mdir = _resolve_memory_dir()
        led = _load_ledger_mod()
        if led is None or not hasattr(led, "record_fix"):
            return None
        if theme_checked(led, mdir, kind):           # EM2: the refusal is its check working; the redo log counts it
            return {"ok": True, "checked": True, "kind": kind}
        return led.record_fix(mdir, kind, re.sub(r"\s+", " ", str(text))[:200], pid)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- CL89: the redo log
# The owner, 2026-11-30: "Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens
# because of some stupid shit?" Each time a part runs `done`, `artifact sync` or a push again after a refusal, or a step
# is relaunched, the kit writes one row by itself: {step, what was redone, whose fault, minutes, tokens}. The rows live
# in the memory (.board/memory/redo/<step>.jsonl, one file a step so two branches never write the same file; union
# merge); resume shows the week's redo by cause first; a cause seen twice becomes a step by itself (M10's count).
REDO_FAULTS = ("its own", "main red", "another step", "the orchestrator", "the kit")
# measured: 2026-12-04, 42 of 71 redo episodes took 2 or more refusals, 25 took 3 or more (redo log; measure_limits.py redo): the
# second redo of one cause is the point where a step pays
REDO_RAISE = 2                                       # the second redo of one cause plans its step: never a third
REDO_FAULT_RX = (                                    # first match wins; nothing matched: the part's own
    ("the kit", r"traceback|internal error|did not take it|could not be read|cannot fetch|timed out|timeout|"
                r"no runtime|kit bug|not found: .*\.py|"
                # RF1: the board down or unreadable is the kit's, never the part's (Harmonize, 2026-12-04)
                r"cannot read the board|board server (?:refused|failed|is down|did not answer|not running)|"
                r"board (?:is )?(?:down|unreachable|not reachable)|no board (?:server|at)|connection refused"),
    ("main red", r"fails merged|main is red|trunk is red|red on (?:the )?(?:main|trunk)|fails on (?:the )?(?:main|trunk)|"
                 r"suite .*red"),
    ("another step", r"carries (?:another )?step|carries step|conflict|trunk moved|merge it first|not reviewed yet|"
                     r"remote contains work|fetch first|non-fast-forward|"
                     r"a document changed there|holds step"),
    ("the orchestrator", r"no post \S+ on (?:the|this) board|post .* not on the board|held:|is taken|not launched|"
                         r"no prompt|prompt .*not committed|waits on the owner|from the orchestrator"),
)


# G2F-CL89: a refusal whose headline is one of done's own labels is the part's own, whatever its detail quotes (a
# piece's text naming a conflict made "pieces still open" a conflict with the trunk); a known kind names its fault.
_REDO_OWN_LABEL = re.compile(r"^\s*(pieces still open|intent|breaks|check|map|bars|lead|verdict|artifacts|format|asked)"
                             r"(?=:\s)", re.I)
REDO_KIND_FAULT = {BOARD_WRITE_REFUSED: "another step", "stale board copy": "the orchestrator"}


def redo_fault(text):
    """CL89: whose fault a refusal is, from its text alone (no model call): one of REDO_FAULTS."""
    t = str(text or "")
    if _REDO_OWN_LABEL.match(t):
        return "its own"
    if re.search(REDO_FAULT_RX[0][1], t, re.I):
        return "the kit"
    k = refusal_kind(t)
    if k in REDO_KIND_FAULT:
        return REDO_KIND_FAULT[k]
    for fault, rx in REDO_FAULT_RX:
        if re.search(rx, t, re.I):
            return fault
    return "its own"


def redo_kind(text):
    """The refusal's kind, stable across steps: refusal_kind's name, else its first words without ids, paths and numbers."""
    m = _REDO_OWN_LABEL.match(str(text or ""))
    if m:
        return m.group(1).lower()
    k = refusal_kind(text)
    if k:
        return k
    t = str(text or "").strip().splitlines()[0] if str(text or "").strip() else ""
    t = re.sub(r"`[^`]*`|\([^)]*\)|\"[^\"]*\"|(?<!\w)'[^']*'(?!\w)", " ", t)   # BD2: an apostrophe is not a quote
    t = re.split(r":\s", t, maxsplit=1)[0]           # the headline: what follows a colon is the detail of this one
    t = re.sub(r"\b(?:cl|m|r|d)-?\d+\w*\b|\b[\w.-]+/[\w./-]+|\b[0-9a-f]{7,}\b|\d+", " ", t, flags=re.I)
    t = re.sub(r"\b[a-z0-9]+(?:-[a-z0-9]+){3,}\b", " ", t, flags=re.I)        # a post id
    return " ".join(re.findall(r"[a-z]+(?:'[a-z]+)*", t.lower())[:7]) or "refused"


def redo_cause(fault, kind):
    return "%s: %s" % (fault, kind)


def _test_board(root=None):
    """RF1: why a row written here would land in this repo's memory from a unit test's temp board, else ''. A test board
    is a temp board (artifact dir or mirror under the temp dir) while the project itself is NOT under it: a real project
    copied under /tmp (Harmonize's CL89 run) has its board there too and is logged like anywhere else."""
    if root is not None and os.path.realpath(root) != os.path.realpath(ROOT):
        return ""
    tmp = os.path.realpath(tempfile.gettempdir())

    def under(p):
        return os.path.realpath(p).startswith(tmp + os.sep)
    try:
        if under(ROOT):
            return ""
        for name, p in (("artifact dir", _art_dir()), ("mirror", _mirror_path())):
            if under(p):
                return "a test board (its %s %s is a temp dir, this project %s is not)" % (name, p, ROOT)
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _redo_skip(root=None):
    """RF1: why no redo row may be written here ('' when it may): an env switch or a unit test's temp board."""
    for k in ("KIT_NO_LEDGER", "KIT_NO_REDO"):
        if os.environ.get(k):
            return "%s is set" % k
    return _test_board(root)


_REDO_SAID = set()


def _redo_off(root=None):
    """True where no row may be written; said once on stderr with its reason (RF1: never silent)."""
    why = _redo_skip(root)
    if why and why not in _REDO_SAID:
        _REDO_SAID.add(why)
        print("redo: no row written: %s" % why, file=sys.stderr)
    return bool(why)


def _redo_dir(root=None):
    if root is not None and os.path.realpath(root) != os.path.realpath(ROOT):
        return os.path.join(root, ".board", "memory", "redo")
    return os.path.join(_resolve_memory_dir(), "redo")


def _redo_pending_path(root, pid, cmd):
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", "%s.%s" % (pid, cmd))
    return os.path.join(root or ROOT, ".kit", "run", "redo", safe + ".json")


def _usage_total(row):
    tok = (row or {}).get("tokens_all") or (row or {}).get("tokens") or {}
    return sum(int(v or 0) for v in tok.values()) if isinstance(tok, dict) else 0


def redo_tokens(root=None, session=None):
    """This session's tokens so far, from the usage ledger's local row (.kit/run/usage/<session>.json, the Stop hook's
    and usage.py's); the newest row when the session is not known. 0 when there is none."""
    d = os.path.join(root or ROOT, ".kit", "run", "usage")
    sid = str(session or os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("KIT_SESSION_ID") or "")
    path = os.path.join(d, sid + ".json") if sid else ""
    if not (path and os.path.isfile(path)):
        rows = sorted(glob.glob(os.path.join(d, "*.json")), key=lambda p: os.path.getmtime(p))
        path = rows[-1] if rows else ""
    return _usage_total(_read_json(path)) if path else 0


def _session_tokens(root, sid):
    """A finished session's tokens in the usage ledger (its local row), 0 when it has none here."""
    if not sid:
        return 0
    for p in glob.glob(os.path.join(root or ROOT, ".kit", "run", "usage", "*.json")):
        r = _read_json(p) or {}
        if sid in (r.get("session_id"), r.get("ccr_session_id"), os.path.basename(p)[:-5]):
            return _usage_total(r)
    return 0


# measured: LG1 on the real loops (post lg1-any-loop-is-caught-measured-on-the-real): 19 of 56 redo episodes were one
# command refused 3+ times; LG3 then replayed today's 7 false stops: a new item each round is never a loop by count
LOOP_REFUSALS = 3          # LG1: refusals kept per run; LG3: never a loop by count alone (a new item each round is done working)
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; it caught both
# double relaunches
LOOP_RELAUNCHES = 2        # LG1: a step launched again this many times within LOOP_RELAUNCH_HOURS
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; both double
# relaunches came within a day
LOOP_RELAUNCH_HOURS = 24


def _refusal_item(text):
    """LG3: one refusal item as the loop rules compare it: its hashes, times, versions and temp paths aside."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"/tmp/[\w./-]+", "<tmp>", t)
    t = re.sub(r"\b[0-9a-f]{7,40}\b", "#", t)
    t = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z?|\b\d\d:\d\d(?::\d\d)?\b", "<time>", t)
    # other numbers stay: piece 1 is not piece 3, I2 is not I4, and "3 failed" then "2 failed" is progress
    return re.sub(r"\b(version|versions?|v|at|pid|port|pinned|pinned to|it is|now)\s*#?\d+\b", r"\1 #", t, flags=re.I)[:200]


def _no_progress(sets):
    """LG3: the last refusal (item set) repeats the one before with none of it fixed, or brings back an item an earlier
    refusal of the run asked and the one before no longer did. Sets: oldest first, one per refusal, no pass between."""
    if len(sets) < 2 or not sets[-1]:
        return False
    cur, prev = set(sets[-1]), set(sets[-2])
    if prev and prev <= cur:
        return True
    gone = set().union(*[set(x) for x in sets[:-2]]) - prev if len(sets) > 2 else set()
    return bool(cur & gone)


def redo_refused(pid, cmd, errors, root=None, now=None, tokens=None):
    """CL89: `cmd` (done, sync, push) was refused for `pid`: remembered (.kit/run/redo), so the run that passes next
    writes the row. The first refusal's cause is the row's cause; later ones are counted. Never fails its caller."""
    errs = [str(e) for e in _as_list(errors) if str(e).strip()]
    if not pid or not errs or _redo_off(root):
        return None
    try:
        path = _redo_pending_path(root, pid, cmd)
        st = _read_json(path) or {}
        t = float(now if now is not None else time.time())
        if not st:
            # the one that cost the most is the one not the part's own: a part refused for its own fault and main red
            # together redoes because of main red
            first = next((e for e in errs if redo_fault(e) != "its own"), errs[0])
            st = {"step": pid, "cmd": cmd, "first_at": t, "fault": redo_fault(first), "kind": redo_kind(first),
                  "text": re.sub(r"\s+", " ", first)[:240], "refusals": 0,
                  "tokens_at": int(tokens if tokens is not None else redo_tokens(root))}
        st["refusals"] = int(st.get("refusals") or 0) + 1
        st["last_at"] = t
        same = sorted(dict.fromkeys(_refusal_item(e) for e in errs))
        # NL1, LG3: a loop is a refusal back with nothing of the last one fixed, or an item back that this run's refusals
        # had dropped (fixed, then broken again); refused for a new item each round is done working as designed (the
        # owner, 2026-12-04: "why is every single session running into a loop?": 8 parts stopped for it in one day)
        sets = [x for x in (st.get("sets") or ([st["last"]] if isinstance(st.get("last"), list) else [])) if isinstance(x, list)]
        sets = sets + [same]
        again = _no_progress(sets)
        st["loop"] = again
        st["loop_kind"] = "same refusal" if again else ""
        st["sets"] = sets[-LOOP_REFUSALS - 3:]
        st.setdefault("texts", [])
        st["texts"] = (st["texts"] + [re.sub(r"\s+", " ", errs[0])[:160]])[-LOOP_REFUSALS - 1:]
        st["last"] = same
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_doc(path, st)
        return st
    except Exception:  # noqa: BLE001
        return None


def _redo_write(row, root=None):
    d = _redo_dir(root)
    os.makedirs(d, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(row.get("step") or "board"))
    with open(os.path.join(d, safe + ".jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    _redo_gitattributes(root)
    return row


def _redo_gitattributes(root=None):
    """Two branches appending to the same step's file merge by union (git's built-in driver), never a conflict."""
    base = root or ROOT
    rel = os.path.relpath(_redo_dir(root), base).replace(os.sep, "/")
    line = "%s/*.jsonl merge=union" % rel
    path = os.path.join(base, ".gitattributes")
    try:
        have = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                have = fh.read()
        if line not in have.splitlines():
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(("" if not have or have.endswith("\n") else "\n") + line + "\n")
    except OSError:
        pass


def redo_passed(pid, cmd, root=None, now=None, tokens=None, db_path=None):
    """CL89: `cmd` passed for `pid`: when a refusal came before it, the redo is one row (minutes from the first refusal,
    tokens the session spent since), and a cause seen REDO_RAISE times plans its step. The row, or None."""
    if not pid or _redo_off(root):
        return None
    path = _redo_pending_path(root, pid, cmd)
    st = _read_json(path)
    if not st:
        return None
    try:
        t = float(now if now is not None else time.time())
        tok = int(tokens if tokens is not None else redo_tokens(root))
        row = {"step": pid, "redone": cmd, "fault": st.get("fault") or "its own", "kind": st.get("kind") or "refused",
               "why": st.get("text") or "", "refusals": int(st.get("refusals") or 1),
               "minutes": round(max(0.0, t - float(st.get("first_at") or t)) / 60.0, 1),
               "tokens": max(0, tok - int(st.get("tokens_at") or 0)), "at": _iso_at(t)}
        _redo_write(row, root)
        os.remove(path)
        row["raised"] = redo_raise(root=root, db_path=db_path, train=_redo_train(pid, db_path))
        return row
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _iso_at(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(t)))


def redo_relaunch(pid, post=None, why="", root=None, now=None, db_path=None):
    """CL89: a step launched again (`launch --continue`, `--take`): one row, its fault from `why` (said by the
    orchestrator; none said: the kit, a session that died without done), minutes since its last launch, the dead
    session's tokens from the usage ledger."""
    if not pid or _redo_off(root):
        return None
    try:
        p = post if isinstance(post, dict) else (_get_post(pid, db_path=db_path) or {})
        t = float(now if now is not None else time.time())
        since = _ts_of(p.get("launched_at"))
        why = str(why or "").strip() or "the part's session ended before done"
        fault = redo_fault(why) if str(why).strip() else "the kit"
        if fault == "its own" and not re.search(r"\bown\b|\bits\b", why, re.I):
            fault = "the kit"                        # a session that died is never the step's own work
        row = {"step": pid, "redone": "launch", "fault": fault, "kind": "relaunch: " + redo_kind(why), "why": why[:240],
               "refusals": 1, "minutes": round(max(0.0, t - since) / 60.0, 1) if since else 0.0,
               "tokens": _session_tokens(root, str(p.get("session_id") or "")), "at": _iso_at(t)}
        before = [r for r in redo_rows(root, since=t - LOOP_RELAUNCH_HOURS * 3600)
                  if r.get("step") == pid and r.get("redone") == "launch"]
        again = any(r.get("step") == pid and r.get("redone") == "launch" for r in redo_rows(root, since=t - 7 * 86400))
        _redo_write(row, root)
        if again:                                    # LS2: this step relaunched before: the cause's count, said now, once
            row["jit"] = redo_jit_line(redo_cause(fault, row["kind"]), root=root, now=t)
        if len(before) + 1 >= LOOP_RELAUNCHES:      # LG1: relaunched again and again: the orchestrator decides, not a third launch
            row["loop"] = {"kind": "relaunch", "why": "%s launched again %d times in %d h" % (pid, len(before) + 1, LOOP_RELAUNCH_HOURS),
                           "evidence": ["%s %s" % (r.get("at"), r.get("why")) for r in before][-4:] + ["%s %s" % (row["at"], why)],
                           "at": row["at"]}
        row["raised"] = redo_raise(root=root, db_path=db_path, train=str(p.get("train") or ""))
        return row
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _ts_of(s):
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def redo_rows(root=None, since=None):
    """Every redo row (the designed marks aside), oldest first; `since`: an epoch time, rows from then on."""
    out = []
    for p in sorted(glob.glob(os.path.join(_redo_dir(root), "*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and (since is None or _ts_of(r.get("at")) >= since):
                        out.append(r)
        except OSError:
            pass
    return sorted(out, key=lambda r: str(r.get("at") or ""))


def _redo_designed(root=None):
    out = {}
    try:
        with open(os.path.join(_redo_dir(root), "_designed.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    out[r["cause"]] = r.get("post") or ""
                except (ValueError, KeyError, TypeError):
                    pass
    except OSError:
        pass
    return out


def redo_classify(row):
    """G2F-CL89: the row's fault and kind as the kit names them now, from its own `why` (a refusal row); a relaunch row
    and a row with no text keep theirs. Rows logged before a kind was split (a refused board write filed as a conflict
    with the trunk) are counted under the right cause."""
    r = dict(row or {})
    why = str(r.get("why") or "").strip()
    # CU1: a loop row's cause is the loop guard's kind (`loop: <kind>`), written by loop_report; its `why` quotes the
    # refusal that looped, so re-reading it filed the loop under that refusal and CL89's goal never saw it handed on
    # a relaunch row and a loop row (DY1: LG1 names a loop's kind itself; read back from its evidence it became "its own:
    # refused" or "the trunk merged ... times", a cause the goal test saw unhanded) keep the kind they were written with
    if why and r.get("redone") not in ("launch", "loop", "breach"):     # BL1: a breach row keeps its kind
        r["fault"], r["kind"] = redo_fault(why), redo_kind(why)
    return r


def redo_reclassify(root=None):
    """Rewrite every redo file with its rows classified as redo_classify says: -> {file: rows changed}."""
    out = {}
    for p in sorted(glob.glob(os.path.join(_redo_dir(root), "*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        with open(p, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        new, n = [], 0
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                new.append(line)
                continue
            c = redo_classify(r) if isinstance(r, dict) else r
            if c != r:
                n += 1
                line = json.dumps(c, ensure_ascii=False, sort_keys=True)
            new.append(line)
        if n:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("\n".join(new) + "\n")
            out[os.path.basename(p)] = n
    return out


def _redo_on_board(post, db_path=None, open_only=False):
    """True when `post` is a post of the board that can carry the cause: not one made only on a lost local copy, not
    held or dropped (rd-relaunch-... was held for D6: no one works on it). `open_only`: nor finished (landed, merged)."""
    if not post:
        return False
    try:
        p = _get_post(post, db_path=db_path)
    except Exception:  # noqa: BLE001
        return False
    if not p:
        return False
    st = str(p.get("status") or "").strip().lower() if isinstance(p, dict) else ""
    if re.match(r"(held|dropped|superseded|abandoned)\b", st):
        return False
    return not (open_only and st.split(":")[0].strip() in _CLOSED)


def redo_causes(root=None, since=None, db_path=None, board=False):
    """[{cause, fault, kind, count, minutes, tokens, steps, design}] most costly first. `board`: a design whose step is
    not on the board is dropped (G2F-CL89: four causes pointed at rd-* steps made on a web part's local copy only)."""
    by = {}
    designed = _redo_designed(root)
    if board:
        designed = {c: p for c, p in designed.items() if _redo_on_board(p, db_path)}
    for r in map(redo_classify, redo_rows(root, since=since)):
        c = redo_cause(r.get("fault") or "its own", r.get("kind") or "refused")
        d = by.setdefault(c, {"cause": c, "fault": r.get("fault") or "its own", "kind": r.get("kind") or "refused",
                              "count": 0, "minutes": 0.0, "tokens": 0, "steps": [], "design": designed.get(c, "")})
        d["count"] += 1
        d["minutes"] += float(r.get("minutes") or 0)
        d["tokens"] += int(r.get("tokens") or 0)
        if r.get("step") and r["step"] not in d["steps"]:
            d["steps"].append(r["step"])
        for n in re.findall(r"\b[a-z0-9]+(?:-[a-z0-9]+){3,}\b", str(r.get("why") or "")):
            if n not in d.setdefault("named", []) and n not in d["steps"]:
                d["named"].append(n)               # the steps its refusals name (a merge branch's: the step it carries)
    return sorted(by.values(), key=lambda d: (-d["minutes"], -d["tokens"], d["cause"]))


def _redo_train(pid, db_path=None):
    try:
        return str((_get_post(pid, db_path=db_path) or {}).get("train") or "")
    except Exception:  # noqa: BLE001
        return ""


def redo_raise(root=None, db_path=None, train=""):
    """CL89 (M10's count on the redo rows), D6 (the owner, 2026-12-01: "A problem doesn't add a new part, you get the part
    with the most info to fix it"): each cause seen REDO_RAISE times with no one on it yet goes, once, to the step that
    knows most about it, the last step that hit it, as a piece on its post (`sub`), never as a new step; it is marked in
    _designed.jsonl with that step. `train` is kept for callers and unused: no step is made.
    -> [{cause, post, handed: True} | {cause, error}]."""
    out = []
    for c in redo_causes(root, db_path=db_path, board=True):
        if c["count"] < REDO_RAISE or c["design"]:
            continue
        # the last step that hit it AND is on the board (a branch name or a lost local post is nobody to hand it to)
        # an open step first (it can still act on the piece), else the last one that hit it
        cand = [s for s in list(reversed(c["steps"])) + list(reversed(c.get("named") or [])) if s != "board"]
        brk = str(c.get("kind") or "").startswith("breach:")
        target = next((s for s in cand if _redo_on_board(s, db_path, open_only=True)), "") or \
            next((s for s in cand if _redo_on_board(s, db_path)), "")
        if not target:
            out.append({"cause": c["cause"], "error": "no step on the board hit it by name: nobody to hand it to "
                                                      "(D6: never a new step)"})
            continue
        piece = ("Redone %d times for one cause, %s: %s (%.0f min, %d tokens): make it impossible here (a check before the "
                 "work starts, a kit fix), never a third redo" % (c["count"], c["fault"], c["kind"], c["minutes"], c["tokens"]))
        if brk:
            piece = ("Breached %d times, %s (%s): make it impossible here (a refusal before the work, a kit fix), never a "
                     "third time (`kit.py breach show` has each one)" % (c["count"], c["kind"][len("breach: "):], c["fault"]))
        try:
            made = subtask(target, piece, "open", db_path=db_path)
        except Exception as e:  # noqa: BLE001
            made = {"error": str(e)}
        if made.get("error"):
            out.append({"cause": c["cause"], "error": made["error"]})
            continue
        d = _redo_dir(root)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "_designed.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"cause": c["cause"], "post": target, "handed": True, "at": _now_z()}, sort_keys=True) + "\n")
        hand = {"cause": c["cause"], "post": target, "handed": True}
        try:
            if artifact_here():                    # G2F-CL89: a piece on the local copy only is not on the board
                hand["send"] = "python3 -I .kit/kit.py artifact post %s" % target
        except Exception:  # noqa: BLE001
            pass
        out.append(hand)
    return out


def redo_link(cause, post, root=None, db_path=None):
    """CU1: `kit.py redo link --cause "<fault>: <kind>" --post P`: the step that covers a cause the log counts (its
    design), marked in _designed.jsonl. Refused for a cause the log does not count or a post not on the board (held,
    dropped, or made on a lost local copy). -> {cause, post, linked} | {error}."""
    cause, post = str(cause or "").strip(), str(post or "").strip()
    known = {c["cause"]: c for c in redo_causes(root, db_path=db_path)}
    if cause not in known:
        return {"error": "no redo row has the cause %r (`kit.py redo show --json` lists them)" % cause}
    if not _redo_on_board(post, db_path):
        return {"error": "post %r is not a live post of the board (held, dropped, or only on a local copy)" % post}
    d = _redo_dir(root)
    os.makedirs(d, exist_ok=True)
    row = {"cause": cause, "post": post, "linked": True, "at": _now_z()}
    with open(os.path.join(d, "_designed.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def _redo_post_for(post, db_path=None):
    """The step a branch name or post id means: a post id as given; a branch, the post whose branch it is."""
    post = str(post or "").strip()
    try:
        posts = _all_posts(db_path) or {}
    except Exception:  # noqa: BLE001
        posts = {}
    if post in posts:
        return post
    hit = next((k for k, q in posts.items() if isinstance(q, dict) and post and str(q.get("branch") or "") == post), "")
    return hit or post or "board"


def redo_cli(a):
    if a.action == "show":
        cs = redo_causes(since=time.time() - a.days * 86400)
        if a.json:
            print(json.dumps(cs, ensure_ascii=False, indent=1))
        else:
            skip = _redo_skip()
            print("\n".join(redo_week_lines(days=a.days)) or "No redo in the last %d day(s)." % a.days)
            if skip:
                print("(no row is written here: %s)" % skip)
        return 0
    if a.action == "jit":                            # LS2: a hook's repeat, said once with its cause's count and remedy
        line = redo_jit_line(a.cause, session=a.session)
        if line:
            print(line)
        return 0
    if a.action == "reclassify":
        print(json.dumps(redo_reclassify(), ensure_ascii=False))
        return 0
    if a.action == "link":
        r = redo_link(a.cause, a.post, db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 1 if r.get("error") else 0
    if a.action == "raise":
        r = redo_raise(db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 1 if any(x.get("error") for x in r) else 0
    pid = _redo_post_for(a.post, db_path=a.db)
    if a.action == "refused":
        r = redo_refused(pid, a.redo_cmd, [a.why or "%s refused" % a.redo_cmd])
    elif a.action == "passed":
        r = redo_passed(pid, a.redo_cmd, db_path=a.db)
    else:
        r = redo_relaunch(pid, why=a.why, db_path=a.db)
    if not r:                                         # RF1: a row not written says why, never a bare null
        skip = _redo_skip()
        r = {"redo": None, "skipped": skip} if skip else {"redo": None, "why": (
            "nothing refused before for %s %s" % (pid, a.redo_cmd) if a.action == "passed" else "no step")}
    print(json.dumps(r, ensure_ascii=False))
    return 1 if r.get("error") else 0


# ---------------------------------------------------------------- BL1: every breach, from the transcript
# The owner, 2026-12-05: "Are all part problems and ignorance of rules or outright disobeying being logged?" The redo
# log heard only what a kit command refused (CL89's I6, not covered); kit/breach.py reads the session's transcript
# itself and each breach is a redo row (fault: its own), written here. No stop: the owner had it deleted (2026-12-05).

def _breach_mod():
    """kit/breach.py: the project's installed .kit/breach.py, else the kit repo's kit/breach.py."""
    for d in (os.path.join(ROOT, ".kit"), os.path.join(ROOT, "kit")):
        f = os.path.join(d, "breach.py")
        if os.path.isfile(f):
            import importlib.util
            spec = importlib.util.spec_from_file_location("kit_breach", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise RuntimeError("no breach.py in .kit/ or kit/: reinstall the kit (install.py --update)")


def breach_scan(transcript, session="", role="part", post="", write=False, db_path=None, root=None):
    """Read one session's transcript (a .jsonl, a list_events page or a directory of pages) for breaches, against the
    board's posts and the post's comments. write: each new one a redo row (`.board/memory/redo/<step>.jsonl`), and a kind
    seen twice hands a piece to an open step (D6, redo_raise). -> {breaches, written, raised} | {error}."""
    try:
        b = _breach_mod()
    except RuntimeError as e:
        return {"error": str(e)}
    if not transcript or not os.path.exists(transcript):
        return {"error": "no transcript at %r (`--transcript <file or directory>`, or `--self` in a session)" % transcript}
    try:
        posts = _all_posts(db_path) or {}
    except Exception:  # noqa: BLE001 - a board down still reads the transcript
        posts = {}
    pid = _redo_post_for(post, db_path=db_path) if post else ""
    try:
        comments = [dict(v, id=k) for k, v in (_post_comments(pid, db_path=db_path) or {}).items()] if pid else []
    except Exception:  # noqa: BLE001
        comments = []
    found = b.scan(transcript, role=role, post=pid, comments=comments, posts=posts)
    out = {"post": pid or "board", "session": session, "role": role, "breaches": found, "written": []}
    if not write:
        return out
    skip = _redo_skip(root)
    if skip:
        out["skipped"] = skip
        return out
    out["written"] = b.write_rows(_redo_dir(root), found, session or "?", role, pid)
    if out["written"]:
        try:
            out["raised"] = redo_raise(root=root, db_path=db_path)
        except Exception as e:  # noqa: BLE001 - the rows are written; a board down never loses them
            out["raised"] = [{"error": str(e)}]
    return out


def breach_lines(r):
    if r.get("error"):
        return ["breach: %s" % r["error"]]
    new = r.get("written") or []
    lines = ["BREACH (BL1, logged in the redo log as your own fault): %s" % (r2["why"][:220]) for r2 in new]
    if not r.get("written") and r.get("breaches") and "skipped" not in r:
        lines = []                                   # all already logged: said once, when written
    if r.get("skipped"):
        lines.append("breach: %d found, no row written here: %s" % (len(r.get("breaches") or []), r["skipped"]))
    return [x for x in lines if x]


def breach_cli(a):
    if a.action == "scan":
        tp = a.transcript
        if a.self_:
            try:
                sys.path.insert(0, os.path.join(ROOT, ".kit"))
                sys.path.insert(0, os.path.join(ROOT, "scripts"))
                import usage as _u
                tp = tp or _u.own_transcript(a.session)
            except Exception:  # noqa: BLE001
                tp = tp or None
        r = breach_scan(tp, session=a.session or os.environ.get("CLAUDE_CODE_SESSION_ID") or "", role=a.role,
                        post=a.post, write=a.write, db_path=a.db)
        if a.json:
            print(json.dumps(r, ensure_ascii=False, default=str))
        else:
            ls = breach_lines(r) if a.write else ["%s %s: %s" % (x["at"][11:19], x["kind"], x["why"][:200])
                                                  for x in r.get("breaches") or []] or ["breach: none found"]
            print("\n".join(ls))
        return 1 if r.get("error") else 0
    if a.action == "show":
        rows = [x for x in redo_rows(since=time.time() - a.days * 86400) if x.get("redone") == "breach"]
        if a.post:
            rows = [x for x in rows if x.get("step") == a.post]
        if a.json:
            print(json.dumps(rows, ensure_ascii=False))
        else:
            print("\n".join("%s %s %s: %s" % (x.get("at"), x.get("step"), x.get("kind"), x.get("why")) for x in rows)
                  or "No breach in the last %d day(s)." % a.days)
        return 0
    return 1


# LS2 (the owner, 2026-12-04: redo information "should be just in time, shown when a command or call is being repeated"):
# resume no longer opens with the week's redo; the moment a session repeats a command the log already counts for that
# cause (a relaunch of a step, a done refused again, a refused board write retried), that cause's count and remedy are
# said there, once per session and cause. The week stays one command away: `kit.py redo show`, `kit.py resume --redo`.
REDO_REMEDY = (                                      # the kind's words -> what to do instead of running it again
    (r"^relaunch", "do not launch it a third time: read its post's checkpoint and pieces, then continue only what is "
                   "left, or close it (`kit.py loop <step>` when it keeps dying)"),
    (r"board write refused", "send it once with `kit.py artifact post <step>`: it pins to the version the refusal named; "
                             "never resend the write by hand"),
    (r"stale board copy", "make the board reads resume prints first, then run it once"),
    (r"behind the trunk|conflict", "merge the trunk once (`git fetch origin main && git merge origin/main`), run the "
                                   "tests, then run it once"),
    (r"carries", "drop the other step's commits from your branch (CL78), then run it once"),
    (r"^intent", "send `kit.py intent <step>` before the first code commit, then done"),
    (r"pieces still open|piece is marked", "mark each piece with `kit.py sub <step> \"<piece>\" --status done`, then done"),
    (r"^breaks", "make the break plant a fault the check sees (`breaks: revert` is the cheap one)"),
)
REDO_REMEDY_DEFAULT = "do what the refusal's fix lines say before running it again: never a third time for one cause"


def redo_remedy(kind):
    k = str(kind or "")
    return next((r for rx, r in REDO_REMEDY if re.search(rx, k, re.I)), REDO_REMEDY_DEFAULT)


def _redo_jit_seen_path(root=None):
    return os.path.join(root or ROOT, ".kit", "run", "redo", "_jit_shown.json")


# signal: the same week the redo log's own summary counts (redo_week_lines, `kit.py redo show`): a cause older than that
# is not "again"
def redo_jit_line(cause, root=None, now=None, session=None, days=7, extra=0):
    """LS2: the one line said when a session repeats a command whose cause the redo log already counts this week, or ""
    (no row of that cause, or already said in this session). `cause`: "<fault>: <kind>"; `extra`: the occurrence under
    way, not yet a row. Marks the cause said for `session` (default: this session's id)."""
    try:
        t = float(now if now is not None else time.time())
        c = next((x for x in redo_causes(root, since=t - days * 86400) if x["cause"] == cause), None)
        if not c:
            return ""
        sid = str(session if session is not None else (os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
                                                       or "")) or "-"
        path = _redo_jit_seen_path(root)
        seen = _read_json(path) or {}
        said = seen.get(sid) or []
        if cause in said:
            return ""
        seen[sid] = said + [cause]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_doc(path, seen)
        n = c["count"] + int(extra or 0)
        return "REDO, again: %s is counted %d time(s) this week (%.0f min, %s tokens; %s)%s. Remedy: %s." % (
            cause, n, c["minutes"], "{:,}".format(c["tokens"]), ", ".join(c["steps"][:3]),
            "; handed to step %s" % c["design"] if c.get("design") else "", redo_remedy(c["kind"]))
    except Exception:  # noqa: BLE001 - a line that cannot be made is never a failed command
        return ""


# signal: a week of redo, by cause, is what `kit.py redo show` and `resume --redo` show (LS2: no longer resume's opening); every older episode stays in the redo log and in
# `kit.py redo`
def redo_week_lines(root=None, now=None, days=7):
    """CL89: the first lines of resume: this week's redo minutes and tokens by cause ([] when there was none)."""
    t = float(now if now is not None else time.time())
    try:
        cs = redo_causes(root, since=t - days * 86400)
    except Exception as e:  # noqa: BLE001
        return ["## First: redo this week", "- the redo log could not be read: %s" % e, ""]
    if not cs:
        return []
    mins, toks, n = sum(c["minutes"] for c in cs), sum(c["tokens"] for c in cs), sum(c["count"] for c in cs)
    out = ["## First: redo this week (%d redo(s), %.0f min, %s tokens wasted)" % (n, mins, "{:,}".format(toks))]
    for c in cs[:8]:
        out.append("- %s: %d time(s), %.0f min, %s tokens (%s)%s" % (
            c["cause"], c["count"], c["minutes"], "{:,}".format(c["tokens"]), ", ".join(c["steps"][:4]),
            (" -> step %s" % c["design"]) if c["design"] else (" -> a step at the next one" if c["count"] < REDO_RAISE else "")))
    return out + [""]


def check_carried(root=ROOT, pid=""):
    """CL78: a part's branch holds only its own work and the trunk: done refuses one that carries another open step's
    unlanded commits (a merge of its branch), naming it, before it reaches review."""
    la = _landing_mod()
    if la is None or not hasattr(la, "carried"):
        return []
    br = _git_run("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if not br:
        return []
    try:
        la.ROOT = root
        found = la.carried(_git_run("rev-parse", "HEAD").stdout.strip(), br, pid, landing_steps(_all_posts()))
    except Exception:  # noqa: BLE001
        return []
    return [la.carried_text(found, br, pid)] if found else []


def _merged_trunk_once(root, trunk):
    """NL1: the branch holds a merge of the trunk made since it forked (a merge commit, not on the trunk, whose other
    parent is a trunk commit): the part did its one merge."""
    def g(*a):
        return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60)
    for line in g("rev-list", "--merges", "--parents", "origin/%s..HEAD" % trunk).stdout.splitlines():
        for par in line.split()[2:]:
            if not g("merge-base", "--is-ancestor", par, "origin/" + trunk).returncode:
                return True
    return False


def check_trunk_merged(root=ROOT, check="", warn=None):
    """CL38: Done is judged by the kit as it is on the trunk now, not as it was when the part started (CL37 started
    before CL36's rule and skipped it): the work must contain origin/<trunk>. Only a repo with no origin at all is
    skipped (a local repo, a test); a fetch that fails or times out is refused (O55)."""
    # signal: the call's own exit decides; the timeout only stops a call that hangs
    def g(*a, timeout=60):
        return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=timeout)
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    try:
        if g("remote", "get-url", "origin").returncode:
            return []
        if g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == trunk:
            return []
        fetched = g("fetch", "-q", "origin", trunk, timeout=180).returncode == 0
    except (OSError, subprocess.SubprocessError):
        fetched = False
    if not fetched:
        return ["cannot fetch origin/%s to check that your work contains it: fix the network or the remote, then done "
                "again (Done is never judged on an unknown trunk)" % trunk]
    if not g("merge-base", "--is-ancestor", "origin/" + trunk, "HEAD").returncode:
        return []
    # CL78: the trunk moved. Done merges it itself in a throwaway worktree and runs the check there; the part merges only
    # when that merge conflicts or the check fails merged (every landing used to send every running part into a merge loop).
    d = os.path.join(tempfile.mkdtemp(prefix="kit-done-"), "w")
    try:
        if g("worktree", "add", "-q", "--detach", d, "HEAD").returncode:
            return ["the trunk moved since you started and no throwaway worktree could be made to merge it: merge it yourself "
                    "(`git fetch origin %s && git merge --no-edit origin/%s`), then done again" % (trunk, trunk)]
        # CL92 (owner, 2026-11-30, M15): the file every part appends to (the ledger; map-added retired by MAP6) merges as land merges them,
        # both sides' entries kept: a branch behind the trunk passes when that merge is clean; only a real conflict sends
        # the part back (each refusal used to add a ledger entry, so the next merge conflicted again)
        la = _landing_mod("_append_driver_args")
        if la:
            la.ROOT = root
        extra = la._append_driver_args(d) if la else []
        m = subprocess.run(["git", "-C", d, "-c", "user.name=board kit", "-c", "user.email=kit@localhost"] + extra + ["merge", "-q", "--no-edit",
                            "origin/" + trunk], capture_output=True, text=True, timeout=180)
        if m.returncode and la and la._resolve_generated(d, trunk):
            m = subprocess.CompletedProcess(m.args, 0, m.stdout, m.stderr)
        once = _merged_trunk_once(root, trunk)
        if m.returncode and once:
            # NL1 (O17, M15): the part merged the trunk once already; the trunk that moved since is the land's to merge
            # (its conflict resolved once, there), never another round of merge -> done -> merge
            files = subprocess.run(["git", "-C", d, "diff", "--name-only", "--diff-filter=U"], capture_output=True, text=True).stdout.split()
            if warn is not None:
                warn.append("the trunk moved again since your merge of it (%s would conflict): judged on your merge; the land "
                            "merges the rest once" % (" ".join(files[:8]) or "?"))
            return []
        if m.returncode:
            files = subprocess.run(["git", "-C", d, "diff", "--name-only", "--diff-filter=U"], capture_output=True, text=True).stdout.split()
            return ["the trunk moved since you started and merging it conflicts in %s: merge it yourself (`git fetch origin %s && "
                    "git merge --no-edit origin/%s`), resolve, rerun the tests, then done again" % (" ".join(files[:8]) or "?", trunk, trunk)]
        cmd = str(check or "").strip()
        if cmd and not cmd.lower().startswith("manual:"):
            # signal: the check's own exit decides; 900 s only stops a check that hangs (a step's check is one suite
            # or less, and a suite is stopped at 600 s)
            lim = int((_kit_config().get("kit") or {}).get("check_timeout_s") or 900)
            try:
                r = subprocess.run(cmd, shell=True, cwd=d, capture_output=True, text=True, timeout=lim,
                                   env=dict(os.environ, KIT_BREAKS_COPY="1", PYTHONDONTWRITEBYTECODE="1"))
                rc, tail = r.returncode, (r.stdout + r.stderr).strip()[-300:]
            except subprocess.TimeoutExpired:
                rc, tail = 124, "no answer in %d s" % lim
            if rc and once:
                if warn is not None:
                    warn.append("the trunk moved again since your merge of it and your check fails on the newer one (exit %d): "
                                "judged on your merge; the land runs it on the trunk" % rc)
                return []
            if rc:
                return ["the trunk moved since you started and your check fails merged with it (exit %d): %s. Merge it yourself "
                        "(`git fetch origin %s && git merge --no-edit origin/%s`), fix, then done again" % (rc, tail, trunk, trunk)]
        if warn is not None:
            warn.append("the trunk moved since you started: done merged origin/%s in a throwaway copy, cleanly%s; nothing to merge "
                        "here (the land merges it)" % (trunk, ", and your check passes there" if cmd and not cmd.lower().startswith("manual:") else ""))
        return []
    except (OSError, subprocess.SubprocessError) as e:
        return ["the trunk moved since you started and done could not merge it in a throwaway copy (%s): merge it yourself, then done again" % e]
    finally:
        g("worktree", "remove", "--force", d)
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)


# ---------------------------------------------------------------- the form: a step's result, filled in and sent by `done`
FORM_PARTS = ("lead", "verdict", "bars", "asked", "intent", "artifacts", "not_checked", "check", "breaks", "handoff", "body")
FORM_LISTS = ("bars", "artifacts", "not_checked")
_BLANK = re.compile(r"<fill[^>]*>")


def form_path(pid):
    return os.path.join(ROOT, ".kit", "run", "form", pid + ".md")


def form(pid, doing="", db_path=None):
    """`kit.py form <post>`: the step's result as a file with what the kit knows filled in; `kit.py done <post>` sends and
    checks it. `doing`: the step is in progress, in this session's name (turn 1). An existing form is never overwritten."""
    p = _get_post(pid, db_path=db_path)
    if not p:
        return 1, "no post %s on the board" % pid
    out = []
    if doing:
        prj = "%s-%s" % (_slug(_kit_config().get("project") or "project"), _slug(p.get("part") or pid, 24))
        fields = {"session_id": whoami(prj), "status": "in progress", "body": doing, "started_at": _now_z(), "heartbeat": _now_z()}
        if not p.get("start_commit") and _head_sha():
            fields["start_commit"] = _head_sha()     # LG3: where the step starts, for done's `breaks: revert`; never moved
        ok = _board_write("update", "posts", pid, fields)
        out.append("post: in progress, yours" if ok else "post: NOT updated (is the board server running?)")
    pieces_file(pid, p)
    path, rel = form_path(pid), os.path.relpath(form_path(pid), ROOT)
    if os.path.isfile(path):
        return 0, "\n".join(out + ["%s exists: fill it, then `python3 -I .kit/kit.py done %s`" % (rel, pid)])
    asked = []
    for s in [str(x) for x in _as_list(p.get("sources"))]:
        c = _get_comment(s, db_path=db_path)
        if c and c.get("from") == "owner" and not c.get("like"):
            asked.append("- %s: %s" % (s, re.sub(r"\s+", " ", str(c.get("text") or "")).strip()))
    ids = " ".join("(asked %s)" % a[2:].split(":")[0] for a in asked)
    test = _test_command()
    say = {
        "lead": "<fill: what he must know or do, 1 to 3 sentences in his words: what changed for him; done refuses a file name, hash, command or `code` here and in the verdict>",
        "verdict": "<fill: ONE plain sentence that answers the task, at most 240 characters>",
        "bars": "- <fill: one measured number a line, with its denominator or reference: 41 of 50 takes> %s" % ids,
        "asked": "\n".join(asked) or "(nothing of his named as this step's source)",
        "intent": INTENT_FILL,
        "artifacts": "- auto",
        "not_checked": "- <fill: what you did NOT check, or: nothing left unchecked>",
        "check": "<fill: one command that passes only if the task is done%s>" % ("" if test.startswith("(") else "; the project's tests: " + test),
        "breaks": "<fill: a command that plants a fault so that check fails, or `revert`, or `manual: what the review does`>",
        "handoff": "<fill: what the next step needs from yours>",
        "body": "<fill: the rest, under ### headings (they fold). Picture ![what](path.png), diagram a mermaid block, audio its path in a "
                "code span. A choice for him is not here: kit.py ask>"}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("Replace each <fill...>, keep the ## lines (artifacts `auto`: the files your branch changes). Then: python3 -I .kit/kit.py done %s (it sends this and checks it).\n\n%s" % (
            pid, "".join("## %s\n%s\n\n" % (k, say[k]) for k in FORM_PARTS)))
    return 0, "\n".join(out + ["%s: fill it as you go, then `python3 -I .kit/kit.py done %s`" % (rel, pid)])


def read_form(text):
    """(fields, errors) of a form. The body is everything after its `## body` line."""
    cut = re.search(r"(?m)^## body[ \t]*$", text)
    head, body = (text[:cut.start()], text[cut.end():].strip()) if cut else (text, "")
    got = {k: v.strip() for k, v in re.findall(r"(?ms)^## (\w+)[ \t]*\n(.*?)(?=^## \w+[ \t]*$|\Z)", head)}
    got["body"] = body
    err = ["form: `## %s` is missing" % k for k in FORM_PARTS if not got.get(k)]
    err += ["form: `## %s` still has %s" % (k, _BLANK.search(got[k]).group(0)[:40] + "...") for k in FORM_PARTS if _BLANK.search(got.get(k) or "")]
    if err:
        return None, err
    items = lambda t: [re.sub(r"^[-*]\s+", "", x).strip() for x in re.split(r"(?m)^(?=[-*]\s)", t) if x.strip()]  # noqa: E731
    f = {k: items(got[k]) if k in FORM_LISTS else got[k] for k in ("verdict", "bars", "artifacts", "not_checked", "check", "breaks", "handoff")}
    for k in ("check", "breaks"):
        f[k] = re.sub(r"\A```\w*\n(.*?)\n?```\Z", r"\1", f[k], flags=re.S).strip()
        if re.match(r"\A`[^`\n]+`\Z", f[k]):
            f[k] = f[k][1:-1]
    if "auto" in f["artifacts"]:                              # the files this branch changes, known when it is sent
        skip = ("docs/prompts/", ".kit/", ".claude/", ".agents/")
        f["artifacts"] = [x for x in f["artifacts"] if x != "auto"] + [
            x for x in _changed_files() if not x.startswith(skip) and x not in f["artifacts"] and os.path.isfile(os.path.join(ROOT, x))]
    if got.get("fixes") and not _BLANK.search(got["fixes"]):     # M10, optional: `<kind>: <what was broken>`
        f["fixes"] = re.sub(r"\s+", " ", got["fixes"]).strip()
    if got.get("intent") and not _BLANK.search(got["intent"]):   # CL76: parsed here, judged by `done` (check_intent)
        f["intent"] = parse_intent(got["intent"])
    f["verdict"] = re.sub(r"\s+", " ", f["verdict"])
    f["body"] = got["lead"] + "\n\n" + got["body"]
    asked = [re.match(r"([\w.-]+):\s*(.+)", x, re.S) for x in items(got["asked"]) if not x.startswith("(nothing")]
    if any(m is None for m in asked):
        return None, ["form: `## asked`: each line is `- <his comment's id>: <his words>`"]
    if asked:
        f["asked"] = [{"id": m.group(1), "quote": re.sub(r"\s+", " ", m.group(2)).strip()} for m in asked]
    return f, []


def send_form(pid):
    """The filled form onto the post, once for each state of it: errors, or [] (also when there is no form)."""
    path = form_path(pid)
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    try:
        with open(path + ".sent", encoding="utf-8") as fh:
            if fh.read().strip() == key:
                return []
    except OSError:
        pass
    f, err = read_form(text)
    if err:
        return err
    if f.get("intent"):
        f["intent"] = stamp_intent(f["intent"], (_get_post(pid) or {}).get("intent"))
    if not _board_write("update", "posts", pid, f):
        return ["form: the board did not take it (is the board server running?)"]
    with open(path + ".sent", "w", encoding="utf-8") as fh:
        fh.write(key)
    return []


_TECH = re.compile(r"`[^`\n]+`|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b|[\w./-]*\w\.(?:py|js|cjs|mjs|ts|tsx|jsx|css|html|md|sh|json|yml|yaml|toml|kt)\b")
_PRODUCT = re.compile(r"\b(?:Node|Next|Nuxt|Vue|Three|Chart|Express|Ember|Backbone|Socket|D3|P5|Pixi|Paper)\.js\b")   # CL41: a name, not a file
_MEDIA = re.compile(r"`[^`\n]+\.(?:wav|mp3|ogg|m4a|flac|mp4|webm|png|jpe?g|gif|svg|webp)`", re.I)


def plain_notes(p):
    """What in a post's first words is for agents, not for him (design principles 9): errors. A name he used himself (his quoted words, the
    title), a link's target, and a picture or a sound to open are not."""
    out = []
    lead = re.split(r"(?m)^#{1,4} ", str(p.get("body") or ""), maxsplit=1)[0]
    lead = re.sub(r"(?ms)^\s*```mermaid.*?^\s*```\s*$", "", lead)
    his = " ".join([str(p.get("title") or "")] + [str(a.get("quote") or "") for a in _as_list(p.get("asked")) if isinstance(a, dict)]).lower()
    for k, t in (("verdict", str(p.get("verdict") or "")), ("lead", lead)):
        t = re.sub(r"!\[[^\]]*\]\([^)]*\)|\]\([^)]*\)|https?://\S+", " ", _PRODUCT.sub(" ", _MEDIA.sub(" ", t)))
        hit = [h for h in dict.fromkeys(_TECH.findall(t)) if h.strip("`").strip().lower() not in his]
        if hit:
            out.append("%s: he reads this first, and it names %s: say what that does for him in plain words, the name goes under a heading of the body"
                       % (k, ", ".join(hit)[:120]))
    return out


def _mirror_path():
    mp = (CONFIG.get("mirror") or {}).get("path")
    return os.environ.get("KIT_MIRROR") or (os.path.join(ROOT, mp) if mp else os.path.join(os.path.dirname(ROOT), "board-mirror"))


def git_copy_has(pid, p, strip, m=None):
    """CL51: done on a computer: the post as the local board has it is in the board's git copy (board-mirror); if not,
    it is kept there now (`kit.py keep`, what end_session does) and read again. [] when it is there, or when this clone
    has no git copy (said by `resume`); else why not."""
    m = m or _mirror_path()
    f = os.path.join(m, "board", "posts", pid + ".json")
    if not os.path.isdir(os.path.join(m, "board")):
        return []
    if strip(_read_json(f)) == strip(p):
        return []
    txt, ok = keep(m)
    if strip(_read_json(f)) == strip(p):
        return []
    return ["the post is not in the board's git copy yet (%s): `python3 -I .kit/kit.py keep` said: %s; then done again"
            % (BRANCH, (txt or "nothing")[-200:])]


def _step_changed(root):
    """M3: the files this step changed: its commits since it left the trunk, and what is not committed yet. None when
    there is no trunk to compare with (a repo with no trunk ref, the trunk itself)."""
    g = lambda *a: subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60)  # noqa: E731
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    try:
        if g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == trunk:
            return None
        base = ""
        for ref in ("origin/" + trunk, trunk):
            r = g("merge-base", "HEAD", ref)
            if r.returncode == 0 and r.stdout.strip():
                base = r.stdout.strip()
                break
        if not base:
            return None
        names = g("diff", "--name-only", base, "HEAD").stdout.splitlines()
        names += g("diff", "--name-only", "HEAD").stdout.splitlines()
        names += g("ls-files", "--others", "--exclude-standard").stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    return sorted({n.strip() for n in names if n.strip()})


def check_map(root):
    """M3: Done keeps the map. Rebuild it, rerun every link's check (refused on one that fails, the link named),
    refuse a file this step changed that is not on the map and an added thing with no check. (errors, notes)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    try:
        import kit_map  # noqa: E402
    except ImportError:
        return [], ["map: kit_map.py is not next to kit.py: the map was not checked (`python3 -I install.py . --update`)"]
    changed = _step_changed(root)
    errors, notes, secs = kit_map.stretch(root, changed or [])
    errors = ["map: " + e for e in errors]
    notes = ["map: " + n for n in notes]
    notes.append("map: checked in %.1f s%s" % (secs, "" if changed is not None else " (no trunk to compare with: changed files not checked)"))
    return errors, notes


# ---------------------------------------------------------------- SW2: a part's change reaches what states or routes it
# The owner, 2026-12-04 (train no-sleeping-work): "Nothing a step built sleeps: a change reaches every text, default,
# flag and hook that states or feeds it." SW1 fixed the stale texts of the day (artifact push/pull named after CL91 had
# removed them, four defaults of kit.review.auto); this stops new ones. `done` reads the step's diff against the trunk
# and refuses, naming the file to update: (1) a kit.py command or action added and not in COMMANDS, or removed while a
# guide, template, skill or hook message still names it; (2) a platform rule, profile or runtime hook table changed
# without the capability matrix rows it feeds; (3) a new public function in a file a map module names, anchored by no
# module (or a recorded `map: none: <why>`); (4) a kit config key added without its one default in install.py's
# DEFAULT_KIT, a second literal default in the code, or a guide still naming a changed default or a removed mode.
REACH_TEXT_GLOBS = ("kit/*.md", "kit/*.py", "kit/*.json", "kit/*.sh", "install.py", "README.md", "AGENTS.md",
                    "CLAUDE.md", "docs/*.md", "scripts/*.py", ".claude/*.md")
REACH_GUIDE_GLOBS = ("kit/*.md", "README.md", "AGENTS.md", "CLAUDE.md", "docs/*.md", ".claude/*.md")
REACH_SKIP = ("docs/prompts/", "/vendor/", "docs/KIT-SCRIPTS.md")      # generated prompts; the scripts record keeps its history
REACH_WORDS = {"the", "a", "an", "its", "for", "and", "or", "to", "on", "in", "is", "as", "with", "it", "that", "from",
               "prints", "says", "again", "then", "when", "of", "this", "your", "his", "one", "each", "no", "not", "by",
               "at", "be", "has", "runs", "run", "can", "itself", "only", "first", "now", "here", "after", "before",
               "once", "if", "names", "found"}
REACH_KIT_PY = ("scripts/kit.py", ".kit/kit.py")
REACH_HOOK_PY = ("kit/hook.py", ".kit/hook.py")
REACH_MATRIX = "tests/test_platform_matrix.py"         # EXPECTED_PLATFORM_RULES: the capability matrix, row by row
REACH_PROFILES_TEST = "tests/test_pl1_capabilities.py"  # the capability profiles it pins
REACH_DEFAULTS = "install.py"                           # DEFAULT_KIT: each kit config key's one default
REACH_MODULES = ".board/map/modules"


def _rgit(root, *a):
    # signal: the call's own exit decides; the timeout only stops a git command on this repo that hangs
    r = subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=120)
    return r.stdout if r.returncode == 0 else None


def _step_base(root, head=None):
    """The commit this step left the trunk at (merge-base of HEAD, or `head`, and the trunk); None when there is none."""
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    for ref in ("origin/" + trunk, trunk):
        b = _rgit(root, "merge-base", head or "HEAD", ref)
        if b and b.strip():
            return b.strip()
    return None


class _Tree:
    """One side of the diff: a commit (`ref`) or, with ref None, the working tree as it is now."""

    def __init__(self, root, ref):
        self.root, self.ref, self._cache = root, ref, {}

    def read(self, path):
        if path not in self._cache:
            if self.ref is None:
                f = os.path.join(self.root, path)
                try:
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        self._cache[path] = fh.read()
                except OSError:
                    self._cache[path] = None
            else:
                self._cache[path] = _rgit(self.root, "show", "%s:%s" % (self.ref, path))
        return self._cache[path]

    def files(self):
        if self.ref is None:
            out = (_rgit(self.root, "ls-files") or "") + (_rgit(self.root, "ls-files", "--others", "--exclude-standard") or "")
            return sorted({x for x in out.splitlines() if x and os.path.isfile(os.path.join(self.root, x))})
        return sorted(x for x in (_rgit(self.root, "ls-tree", "-r", "--name-only", self.ref) or "").splitlines() if x)


def _reach_match(path, globs):
    return any(fnmatch.fnmatch(path, g) for g in globs) and not any(s in "/" + path for s in REACH_SKIP) \
        and not os.path.basename(path).startswith("test_")


def _reach_changed(root, base, head):
    if head is None:
        out = (_rgit(root, "diff", "--name-only", base) or "") + (_rgit(root, "ls-files", "--others", "--exclude-standard") or "")
    else:
        out = _rgit(root, "diff", "--name-only", base, head) or ""
    return sorted({x for x in out.splitlines() if x})


def parser_commands_src(src):
    """{command: [its actions] or None} of a kit.py's argparse, read from its source (no import: the trunk's copy too).
    An action is a positional `action` with choices, or a subcommand's own subparsers; `argv[0] == "x"` before the
    parser (kit.py usage) counts as a command."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return {}
    nodes = sorted((n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.Call, ast.Compare))),
                   key=lambda n: (n.lineno, n.col_offset, 0 if isinstance(n, ast.Assign) else 1))
    top, cmds, subs, cap = set(), {}, {}, {}

    def meth(c, name):
        return isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == name \
            and isinstance(c.func.value, ast.Name)

    def first_str(c):
        return c.args[0].value if c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str) else None

    for n in nodes:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            t, v = n.targets[0].id, n.value
            if meth(v, "add_subparsers"):
                if any(k.arg == "dest" and getattr(k.value, "value", None) == "cmd" for k in v.keywords):
                    top.add(t)
                elif v.func.value.id in cmds:
                    subs[t] = cmds[v.func.value.id]
            elif meth(v, "add_parser") and v.func.value.id in top and first_str(v):
                cmds[t] = first_str(v)
        elif isinstance(n, ast.Call):
            if meth(n, "add_parser") and first_str(n):
                owner = n.func.value.id
                if owner in top:
                    cap.setdefault(first_str(n), None)
                elif owner in subs:
                    cap[subs[owner]] = (cap.get(subs[owner]) or []) + [first_str(n)]
            elif meth(n, "add_argument") and n.func.value.id in cmds and first_str(n) == "action":
                for k in n.keywords:
                    if k.arg == "choices" and isinstance(k.value, (ast.List, ast.Tuple)):
                        cap[cmds[n.func.value.id]] = [e.value for e in k.value.elts if isinstance(e, ast.Constant)]
        elif isinstance(n, ast.Compare) and isinstance(n.left, ast.Subscript) and len(n.comparators) == 1:
            s, c = n.left.slice, n.comparators[0]
            if isinstance(s, ast.Constant) and s.value == 0 and isinstance(c, ast.Constant) and isinstance(c.value, str) \
                    and isinstance(n.left.value, ast.Name) and "argv" in n.left.value.id and re.match(r"^[a-z][\w-]*$", c.value):
                cap.setdefault(c.value, None)
    return cap


def _literal_of(src, name):
    """The literal assigned to module-level `name` in `src`, or None."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            try:
                return ast.literal_eval(n.value)
            except ValueError:
                return None
    return None


def named_missing_commands(text, cap):
    """[(line number, "kit.py <command> [action]")] that `text` names and `cap` (parser_commands_src) does not have. A word
    after `kit.py` counts only as typed (after `.kit/` or a backtick), never prose that mentions the file."""
    out = []
    for m in re.finditer(r"kit\.py ([a-z][\w-]*)(?: ([a-z][\w-]*))?", text or ""):
        w, act = m.group(1), m.group(2)
        if w in REACH_WORDS:
            continue
        line = text.count("\n", 0, m.start()) + 1
        if w not in cap:
            if text[max(0, m.start() - 5):m.start()] == ".kit/" or text[max(0, m.start() - 1):m.start()] == "`":
                out.append((line, "kit.py " + w))
            continue
        if cap[w] and act and act not in cap[w] and act not in REACH_WORDS:
            out.append((line, "kit.py %s %s" % (w, act)))
    return out


def _indexed(rows, cmd, act=None):
    """`cmd` (and `act`) is in the COMMANDS index: a row's command names the word (as test_cl28_brief reads it)."""
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        c, what = str(row[1]), str(row[2])
        if re.search(r"\b%s\b" % re.escape(cmd), c) and (act is None or re.search(r"\b%s\b" % re.escape(act), c + " " + what)):
            return True
    return False


def reach_commands(old, new, changed, kit_py):
    """(1) A command or action added is in COMMANDS; one removed is named by no guide, template, skill or hook message;
    a text this step changed names only commands kit.py has."""
    errs = []
    a_cap, b_cap = parser_commands_src(old.read(kit_py)), parser_commands_src(new.read(kit_py))
    if not b_cap:
        return errs
    rows = _literal_of(new.read(kit_py), "COMMANDS") or []
    if a_cap and a_cap != b_cap:
        for c in sorted(set(b_cap) - set(a_cap)):
            if not _indexed(rows, c):
                errs.append("commands: `kit.py %s` is new in kit.py's parser and not in the COMMANDS index: add its row to "
                            "COMMANDS in %s (`kit.py commands %s` must find it)" % (c, kit_py, c))
        for c in sorted(set(b_cap) & set(a_cap)):
            for act in sorted(set(b_cap[c] or []) - set(a_cap[c] or [])):
                if not _indexed(rows, c, act):
                    errs.append("commands: `kit.py %s %s` is a new action and its COMMANDS row does not name it: add `%s` "
                                "to the `kit.py %s` row of COMMANDS in %s" % (c, act, act, c, kit_py))
    gone = {"kit.py " + c for c in set(a_cap) - set(b_cap)}
    gone |= {"kit.py %s %s" % (c, a) for c in set(a_cap) & set(b_cap) for a in set(a_cap[c] or []) - set(b_cap[c] or [])
             if b_cap[c]}
    for f in new.files():
        if not _reach_match(f, REACH_TEXT_GLOBS):
            continue
        mine = f in changed
        if not (gone or mine):
            continue
        for line, hit in sorted(set(named_missing_commands(new.read(f), b_cap))):
            if hit in gone or (mine and f != kit_py):
                errs.append("commands: %s:%d names `%s`, which kit.py no longer has%s: update %s" % (
                    f, line, hit, " (this step removed it)" if hit in gone else "", f))
    return errs


_REACH_PROBE = r'''
import importlib.util, json, sys
def load(p, n):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
out = {}
if sys.argv[1]:
    try:
        k = load(sys.argv[1], "kit_reach_probe")
        for n in ("PLATFORMS", "CAPABILITY_AXES", "PLATFORM_PROFILES", "PLATFORM_RULES", "CONFIG_MODES"):
            out[n] = getattr(k, n, None)
    except BaseException as e:
        out["error"] = "kit.py: %s" % e
if sys.argv[2]:
    try:
        h = load(sys.argv[2], "hook_reach_probe")
        rts = list(getattr(h, "RUNTIMES", ()) or ())
        out["RUNTIMES"] = rts
        out["HOOK_ROWS"] = {rt: [repr(r) for r in h.rows(rt)] for rt in rts} if hasattr(h, "rows") else {}
    except BaseException as e:
        out["error"] = "hook.py: %s" % e
print(json.dumps(out, default=repr))
'''


def _reach_probe(tree, kit_py, hook_py):
    """What kit.py's platform tables and hook.py's table hold on one side, each loaded in a process of its own."""
    d = tempfile.mkdtemp(prefix="kit-reach-")
    try:
        paths = []
        for rel, name in ((kit_py, "kit.py"), (hook_py, "hook.py")):
            src = tree.read(rel) if rel else None
            if src is None:
                paths.append("")
                continue
            sub = os.path.join(d, name.split(".")[0])
            os.makedirs(sub)
            p = os.path.join(sub, name)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(src)
            paths.append(p)
        if not any(paths):
            return {}
        r = subprocess.run([sys.executable, "-I", "-c", _REACH_PROBE] + paths, capture_output=True, text=True,
                           # signal: the call's own exit decides; the timeout only stops a probe clone that hangs (one git command in a fresh clone)
                           timeout=120, cwd=d, env=dict(os.environ, KIT_REACH_PROBE="1"))
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"error": (r.stderr or "no output").strip()[-200:]}
    finally:
        shutil.rmtree(d, True)


def _expected_rows(src):
    """EXPECTED_PLATFORM_RULES of the matrix test: its module-level EXPECTED assignments run alone."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    env = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and "EXPECTED" in t.id for t in n.targets):
            try:
                exec(compile(ast.Module(body=[n], type_ignores=[]), "<matrix>", "exec"), {}, env)   # noqa: S102
            except Exception:                                    # noqa: BLE001
                return None
    return env.get("EXPECTED_PLATFORM_RULES")


def _json_norm(x):
    return json.loads(json.dumps(x, default=repr, sort_keys=True))


def reach_platforms(old, new, changed, kit_py, hook_py, probes=None):
    """(2) A platform's abilities changed (PLATFORM_RULES, PLATFORM_PROFILES, CAPABILITY_AXES, a runtime's hook table):
    the capability matrix rows they feed follow. (errors, notes)"""
    if not ({kit_py, hook_py} & set(changed)):
        return [], []
    a = (probes or {}).get("old") or _reach_probe(old, kit_py, hook_py)
    b = (probes or {}).get("new") or _reach_probe(new, kit_py, hook_py)
    if (probes is not None):
        probes.update(old=a, new=b)
    if a.get("error") or b.get("error"):
        return [], ["capability matrix not compared: %s" % (a.get("error") or b.get("error"))]
    errs = []
    ra, rb = _json_norm(a.get("PLATFORM_RULES") or {}), _json_norm(b.get("PLATFORM_RULES") or {})
    if ra != rb and rb:
        exp = _expected_rows(new.read(REACH_MATRIX))
        if exp is None:
            errs.append("capability matrix: PLATFORM_RULES changed and %s has no EXPECTED_PLATFORM_RULES to follow it: "
                        "add the rows there" % REACH_MATRIX)
        else:
            exp = _json_norm(exp)
            for row in sorted(set(ra) | set(rb)):
                if ra.get(row) == rb.get(row):
                    continue
                if row not in rb and row in exp:
                    errs.append("capability matrix: PLATFORM_RULES['%s'] is gone from %s and %s still has its row: remove "
                                "it from EXPECTED_PLATFORM_RULES" % (row, kit_py, REACH_MATRIX))
                elif row in rb and exp.get(row) != rb[row]:
                    diff = [pl for pl in sorted(rb[row]) if (exp.get(row) or {}).get(pl) != rb[row].get(pl)]
                    errs.append("capability matrix: PLATFORM_RULES['%s'] changed in %s (%s) and its row in %s does not "
                                "say so: update EXPECTED_PLATFORM_RULES['%s']" % (
                                    row, kit_py, ", ".join(diff) or "new row", REACH_MATRIX, row))
    pa, pb = _json_norm(a.get("PLATFORM_PROFILES") or {}), _json_norm(b.get("PLATFORM_PROFILES") or {})
    xa, xb = a.get("CAPABILITY_AXES"), b.get("CAPABILITY_AXES")
    if (pa != pb or xa != xb) and pb and REACH_PROFILES_TEST not in changed:
        what = [pl for pl in sorted(set(pa) | set(pb)) if pa.get(pl) != pb.get(pl)]
        errs.append("capability matrix: %s changed in %s (%s) and %s, which pins the profiles, did not: update it" % (
            "CAPABILITY_AXES" if xa != xb else "PLATFORM_PROFILES", kit_py, ", ".join(what) or "axes", REACH_PROFILES_TEST))
    ha, hb = (a.get("RUNTIMES"), a.get("HOOK_ROWS")), (b.get("RUNTIMES"), b.get("HOOK_ROWS"))
    if ha != hb and hb[0] is not None and rb:
        runtime_of = rb.get("hook_runtime") or {}
        if set(hb[0]) != {v for v in runtime_of.values() if v}:
            errs.append("capability matrix: %s's RUNTIMES (%s) and PLATFORM_RULES['hook_runtime'] in %s (%s) differ: "
                        "update the row" % (hook_py, ", ".join(hb[0]), kit_py,
                                            ", ".join(sorted({v for v in runtime_of.values() if v}))))
        for pl, rt in sorted(runtime_of.items()):
            if not rt or pl not in pb:
                continue
            has = bool((hb[1] or {}).get(rt))
            if bool(pb[pl].get("hooks")) != has:
                errs.append("capability matrix: runtime %s now has %s hooks in %s, and PLATFORM_PROFILES['%s']['hooks'] in "
                            "%s still says %s: update the profile (and %s)" % (
                                rt, "its" if has else "no", hook_py, pl, kit_py, pb[pl].get("hooks"), REACH_PROFILES_TEST))
    return errs, []


def _public_defs(src):
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return set()
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and not n.name.startswith("_")}


def _module_index(tree):
    """{domain: (files it names, {(file, name)} it anchors)} of the map modules on one side."""
    out = {}
    for f in tree.files():
        if not (f.startswith(REACH_MODULES + "/") and f.endswith(".json")):
            continue
        txt = tree.read(f) or ""
        try:
            files = set(json.loads(txt).get("files") or [])
        except ValueError:
            files = set()
        anchors = set(re.findall(r"(?:text:|test:)?([\w./-]+\.\w+)::([A-Za-z_]\w*)", txt))
        out[f] = (files | {x for x, _ in anchors}, anchors)
    return out


def reach_map(old, new, changed, said):
    """(3) A new public function in a file a map module names is anchored by a module, or the step said `map: none: <why>`."""
    if re.search(r"map:\s*none:\s*\w", said or ""):
        return []
    mods = _module_index(new)
    if not mods:
        return []
    anchored = set().union(*(a for _, a in mods.values()))
    errs = []
    for f in changed:
        if not f.endswith(".py") or "/tests/" in "/" + f or os.path.basename(f).startswith("test_"):
            continue
        doms = sorted(m for m, (files, _) in mods.items() if f in files)
        if not doms or (f.startswith(".kit/") and any(
                g != f and os.path.basename(g) == os.path.basename(f) and new.read(g) == new.read(f) for g in changed)):
            continue                                             # an installed copy (.kit/kit.py) goes with its source
        for name in sorted(_public_defs(new.read(f)) - _public_defs(old.read(f))):
            if (f, name) not in anchored:
                errs.append("map: %s gains %s(), anchored by no module: add `%s::%s` to an entry of %s, or record "
                            "`map: none: <why>` in your post or a commit message" % (f, name, f, name, " or ".join(doms[:3])))
    return errs


def _flat(d, pre=()):
    """{("a", "b"): value} of a nested dict; a dict is also its own key (so a read of `review` finds it)."""
    out = {}
    for k, v in (d or {}).items():
        out[pre + (k,)] = v
        if isinstance(v, dict):
            out.update(_flat(v, pre + (k,)))
    return out


def _default_kit(src):
    """DEFAULT_KIT of install.py as {path: literal or "<expr>"} (a value computed elsewhere, like REVIEW_AUTO_DEFAULT)."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DEFAULT_KIT" for t in n.targets):
            def conv(v):
                if isinstance(v, ast.Dict):
                    return {getattr(k, "value", None): conv(x) for k, x in zip(v.keys, v.values)}
                try:
                    return ast.literal_eval(v)
                except ValueError:
                    return "<expr>"
            return _flat(conv(n.value))
    return None


_NO_DEFAULT = object()


def config_reads(src):
    """[(path under `kit`, default literal or _NO_DEFAULT, line)] of a script's reads of the kit config: chains of
    `.get("key")` (and `["key"]`) from `_kit_config()`, through `x or {}` and through a name assigned from one."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return []
    found = {}

    def scope(body_nodes):
        env = {}

        def cfg(n):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "_kit_config":
                return ()
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                b = cfg(n.func.value)
                return None if b is None else b + (n.args[0].value,)
            if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
                b = cfg(n.value)
                return None if b is None else b + (n.slice.value,)
            if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or):
                for v in n.values:
                    p = cfg(v)
                    if p is not None:
                        return p
            if isinstance(n, ast.Name):
                return env.get(n.id)
            return None

        def lit(v):
            try:
                return ast.literal_eval(v)
            except ValueError:
                return _NO_DEFAULT

        nodes = sorted((n for n in body_nodes if hasattr(n, "lineno")), key=lambda n: (n.lineno, n.col_offset))
        for n in nodes:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                p = cfg(n.value)
                if p is not None:
                    env[n.targets[0].id] = p
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get":
                p = cfg(n)
                if p and p[0] == "kit" and len(p) > 1:
                    key = (n.lineno, n.col_offset)
                    dflt = lit(n.args[1]) if len(n.args) > 1 else _NO_DEFAULT
                    if key not in found or found[key][1] is _NO_DEFAULT:
                        found[key] = (p[1:], dflt, n.lineno)
            if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and len(n.values) == 2:
                g, v = n.values
                p = cfg(g) if isinstance(g, ast.Call) and len(g.args) == 1 else None   # `.get(k, 4) or 0` keeps its 4
                d = lit(v) if isinstance(v, ast.Constant) else _NO_DEFAULT
                if p and p[0] == "kit" and len(p) > 1 and d is not _NO_DEFAULT and d not in ({}, [], "", None):
                    found[(g.lineno, g.col_offset)] = (p[1:], d, g.lineno)

    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    inner = set()
    for f in funcs:
        inner |= {id(x) for x in ast.walk(f)}
        scope(list(ast.walk(f)))
    scope([n for n in ast.walk(tree) if id(n) not in inner])
    return sorted(found.values(), key=lambda r: r[2])


def _reach_code_files(tree):
    return [f for f in tree.files() if f.endswith(".py") and (f in (REACH_DEFAULTS,) + REACH_KIT_PY[:1] or f.startswith("kit/"))
            and not os.path.basename(f).startswith("test_") and "/vendor/" not in f]


def _val_token(v):
    return v if isinstance(v, str) else json.dumps(v)


def reach_config(old, new, changed, kit_probe=None):
    """(4) A kit config key the step adds has its default in install.py DEFAULT_KIT (its one place) and no second literal
    default in the code; a changed default or a removed mode is named by no guide."""
    da, db = _default_kit(old.read(REACH_DEFAULTS)), _default_kit(new.read(REACH_DEFAULTS))
    if db is None:
        return []
    da = da or {}
    errs, touched = [], {}
    code = _reach_code_files(new)
    code_changed = [f for f in changed if f in set(code)]
    reads_before = set()
    for f in code_changed:
        reads_before |= {p for p, _, _ in config_reads(old.read(f))}
    for f in code_changed:
        for path, _, line in config_reads(new.read(f)):
            if path in reads_before or path in da or path in db or path in touched:
                continue
            if any(path[:i] in db and not isinstance(db[path[:i]], dict) for i in range(1, len(path))):
                continue                                         # under a leaf DEFAULT_KIT holds whole (a list, a None)
            touched[path] = "new"
            errs.append("config: kit.%s is read (%s:%d) and has no default in %s DEFAULT_KIT: add it there, its one place" % (
                ".".join(path), f, line, REACH_DEFAULTS))
    for path in sorted(set(da) & set(db)):
        if da[path] != db[path] and not isinstance(db[path], dict) and "<expr>" not in (da[path], db[path]):
            touched[path] = ("default", da[path], db[path])
    ma = ((kit_probe or {}).get("old") or {}).get("CONFIG_MODES") or {}
    mb = ((kit_probe or {}).get("new") or {}).get("CONFIG_MODES") or {}
    for key in sorted(set(ma) & set(mb)):
        gone = [m for m in ma[key] if m not in mb[key]]
        if gone:
            touched[tuple(key.split("."))] = ("modes", gone, mb[key])
    reads_now = {}
    for f in (code if touched else []):                     # every read of a touched key, in every script
        src = new.read(f) or ""
        if not any('"%s"' % p[-1] in src for p in touched):
            continue
        for path, d, line in config_reads(src):
            reads_now.setdefault(path, []).append((f, line, d))
    for path, why in sorted(touched.items()):
        want = db.get(path, _NO_DEFAULT)
        lits = [(f, line, d) for f, line, d in reads_now.get(path, []) if d is not _NO_DEFAULT]
        for f, line, d in lits:
            if want not in (_NO_DEFAULT, "<expr>") and d != want:
                errs.append("config: %s:%d holds a second default for kit.%s (%s; %s DEFAULT_KIT says %s): read it without "
                            "a default of its own" % (f, line, ".".join(path), _val_token(d), REACH_DEFAULTS, _val_token(want)))
        if want is _NO_DEFAULT and len({json.dumps(d, sort_keys=True) for _, _, d in lits}) > 1:
            errs.append("config: kit.%s has %d different defaults in the code (%s): one, in %s DEFAULT_KIT" % (
                ".".join(path), len(lits), ", ".join("%s:%d" % (f, l) for f, l, _ in lits[:4]), REACH_DEFAULTS))
        if why == "new":
            continue
        stale = [_val_token(why[1])] if why[0] == "default" else [_val_token(m) for m in why[1]]
        fresh = [_val_token(why[2])] if why[0] == "default" else [_val_token(m) for m in why[2]]
        names = ["kit." + ".".join(path)] + ([".".join(path)] if len(path) > 1 else ['"%s":' % path[-1]])
        for f in new.files():
            if not _reach_match(f, REACH_GUIDE_GLOBS):
                continue
            for i, ln in enumerate((new.read(f) or "").splitlines(), 1):
                if not any(n in ln for n in names):
                    continue
                for s in stale:
                    if re.search(r"""["'`:= ]%s(?:["'`,.;) ]|$)""" % re.escape(s), ln) and not any(
                            re.search(r"""["'`]%s["'`]""" % re.escape(x), ln) for x in fresh if why[0] == "default"):
                        errs.append("config: %s:%d still names kit.%s %s `%s` (%s): update %s" % (
                            f, i, ".".join(path), "default" if why[0] == "default" else "mode", s,
                            "now `%s`" % fresh[0] if why[0] == "default" else "removed", f))
                        break
    return errs


def check_reach(root, base=None, head=None, post=None):
    """SW2: the four reach rules on the step's diff (base..head; head None = the working tree). (errors, notes)."""
    base = base or _step_base(root)
    if not base:
        return [], ["reach: no trunk to compare with: commands, capability matrix, map module and config not checked"]
    old, new = _Tree(root, base), _Tree(root, head)
    changed = _reach_changed(root, base, head)
    if not changed:
        return [], []
    kit_py = next((p for p in REACH_KIT_PY if new.read(p) is not None), None)
    hook_py = next((p for p in REACH_HOOK_PY if new.read(p) is not None), None)
    errs, notes, probes = [], [], {}
    if kit_py:
        errs += reach_commands(old, new, changed, kit_py)
        e, n = reach_platforms(old, new, changed, kit_py, hook_py, probes)
        errs += e
        notes += n
    said = "\n".join(str(v) for v in (post or {}).values() if isinstance(v, str)) + "\n" + (_rgit(root, "log", "--format=%B", "%s..%s" % (base, head or "HEAD")) or "")
    errs += reach_map(old, new, changed, said)
    if kit_py and kit_py in changed and not probes:
        probes.update(old=_reach_probe(old, kit_py, None), new=_reach_probe(new, kit_py, None))
    errs += reach_config(old, new, changed, probes)
    return errs, notes


# ---------------------------------------------------------------- CL76: intent first, tested from the intent
# The owner, 2026-11-27: "Every part needs to extrapolate, needs to stress test the shit out of things, needs to get the
# idea of what I'm saying." R6 tested what it built (links by names, `after`, shared files) and missed the plain case he
# meant (two steps on one subject naming nothing in common). So a part writes, on its post and before any code, his goal
# in his words and at least 3 cases beyond the literal task, one of them marked [outside] (its likely mechanism would not
# cover it); tests named for each case (`test_I1_...`) and a stress variant (`test_stress_I1_...`), run by the post's
# check (CL80); `done` refuses what is missing.
# measured: 2026-12-04, the intents on the board hold p50 6 cases, 2 of 60 hold 3 (board posts' intent): 3 is the
# least a real intent held (a literal case, one beyond, one [outside])
INTENT_MIN_CASES = 3
INTENT_FILL = ("<fill, before any code (send it with `kit.py intent <post>`): his goal in his own words, then at least 3 cases "
               "beyond the literal task that he would expect to work, one marked [outside] (your likely mechanism would NOT "
               "cover it), then the real-data case:\n"
               "goal: \"<his words>\"\n- I1: <case>\n- I2: <case>\n- I3 [outside]: <case>\n- I4: <case> | not covered: <why the plan "
               "leaves it>\n- I5 [goal]: <his goal itself, tested on real data: the live board, this repo, Harmonize, the French "
               "repo; never only a fixture the step built>\nreal: <the live board, the real project... or none: why>\n"
               "Tests named test_I1_... and test_stress_I1_... (an adversarial variant), run by your check; a hand-only "
               "case: `| manual: <what the review does>`>")
_INTENT_CASE = re.compile(r"^[-*]\s*(I\d+)\s*((?:\[(?:outside|goal)\]\s*)*)\s*[:.)-]\s*(.+)$", re.I)


def parse_intent(text):
    """{goal, cases: [{id, text, outside, not_covered}], real, found} of a form's `## intent` (lenient: `done` judges it).
    `found`: the part's own findings before the intent (`- found: ...`, the owner 2026-12-04: reflect, do not only fill)."""
    goal, real, cases, found, rules = "", "", [], [], []
    for line in str(text or "").splitlines():
        s = line.strip()
        m = _INTENT_CASE.match(s)
        if m:
            body = m.group(3).strip()
            nc = re.search(r"(?:^|\|)\s*not covered\s*:\s*(.*)$", body, re.I)
            mn = None if nc else re.search(r"(?:^|\|)\s*manual\s*:\s*(.*)$", body, re.I)   # CL80: a hand-only step covers it
            cut = nc or mn
            cases.append({"id": m.group(1).upper(), "text": body[:cut.start()].strip(" |") if cut else body,
                          "outside": "outside" in (m.group(2) or "").lower(), "not_covered": nc.group(1).strip() if nc else None,
                          "manual": mn.group(1).strip() if mn else None})
            if "goal" in (m.group(2) or "").lower():
                cases[-1]["goal"] = True                          # G1: the case that tests his goal itself, on real data
        elif re.match(r"(?i)goal\s*:", s):
            goal = s.split(":", 1)[1].strip()
        elif re.match(r"(?i)real\s*:", s):
            real = s.split(":", 1)[1].strip()
        elif re.match(r"(?i)[-*]\s*found\s*:", s):
            found.append(s.split(":", 1)[1].strip())
        elif re.match(r"(?i)[-*]\s*rules?\s*:", s):
            rules.append(s.split(":", 1)[1].strip())
        elif cases and s and not s.startswith(("-", "*")):
            cases[-1]["text"] += " " + s                          # a case written over two lines
    return {"goal": goal, "cases": cases, "real": real, "found": found, "rules": rules}


# R18 (the owner, 2026-12-04: "Then measure what size actually fits, don't guess"): what a session can read in one
# call. measured: CU1, 2026-12-04, this repo's web session (Claude Code's Bash tool): 29,991 characters of output came
# back inline whole; 39,900 came back as a 2,000-character preview and a file the session must Read in parts.
# The tool's documented default cap (BASH_MAX_OUTPUT_LENGTH) is 30,000 characters. A resume bar over it is refused
# (tests/test_cu1_one_pass.py::R18Measured).
TOOL_OUTPUT_FITS_CHARS = 30000


def stamp_intent(new, old):
    """The intent with its dates: `at` is when an intent was first on the post (kept across edits), `updated_at` the last change."""
    old = old if isinstance(old, dict) else {}
    keep = lambda d: {k: d.get(k) for k in ("goal", "cases", "real")}  # noqa: E731
    out = dict(new)
    out["at"] = old.get("at") or _now_z()
    out["updated_at"] = old.get("updated_at") or out["at"]
    if old and keep(old) != keep(new):
        out["updated_at"] = _now_z()
    return out


def _step_base(root):
    g = lambda *a: subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60)  # noqa: E731
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    try:
        if g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == trunk:
            return None
        for ref in ("origin/" + trunk, trunk):
            r = g("merge-base", "HEAD", ref)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


_NOT_CODE = ("docs/", ".kit/", ".board/", ".claude/", ".agents/")


def _since_base(root, since):
    """A part that works on the trunk itself: its base is the parent of its first commit after `since` (the step's start);
    HEAD when it has committed nothing since."""
    start = _iso_utc(since)
    if not start:
        return None
    # strictly after the start: a trunk commit made in the very second the step started is not the step's
    r = _git_run("rev-list", "--first-parent", "--reverse", "--since=%s" % (start + timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S +0000"), "HEAD", cwd=root)
    first = (r.stdout or "").split()
    if r.returncode != 0:
        return None
    if not first:
        h = _git_run("rev-parse", "HEAD", cwd=root)
        return h.stdout.strip() if h.returncode == 0 else None
    par = _git_run("rev-parse", "-q", "--verify", first[0] + "^", cwd=root)
    if par.returncode != 0:                              # the repo's first commit is the step's: compare with nothing
        e = _git_run("hash-object", "-t", "tree", "/dev/null", cwd=root)
        return e.stdout.strip() if e.returncode == 0 else None
    return par.stdout.strip()


_TEST_NAME = re.compile(r"(?:^|/)(?:tests?|__tests__)/|(?:^|/)test[_.-][^/]*$|[_.-](?:test|spec)\.\w+$")


def is_test_file(rel):
    """A file of tests by its path: under tests/ or test/, or named test_*, *_test.*, *.test.*, *.spec.* (CL80: what
    `breaks: revert` keeps; run_all_tests.py is not one)."""
    rel = str(rel).replace(os.sep, "/")
    return not rel.startswith(_NOT_CODE) and bool(_TEST_NAME.search(rel))


def first_code_commit_at(root, since=None, head="HEAD"):
    """When this step first committed code (not docs/, .kit/, .board/): the oldest of its own commits, or None.
    `head`: the part's branch when done runs from another checkout (the orchestrator's trunk), so the trunk's own
    commits since the launch are never counted as the step's (the owner, 2026-12-04: LS1 and QU1 refused for 4205a12a)."""
    base = _step_base(root) or _since_base(root, since)
    if not base:
        return None
    r = _git_run("log", "--first-parent", "--no-merges", "--format=%cI", "%s..%s" % (base, head), "--", ".",
                 *[":!%s" % d.rstrip("/") for d in _NOT_CODE], cwd=root)
    dates = [d.strip() for d in (r.stdout or "").splitlines() if d.strip()]
    return dates[-1] if dates else None


def _code_predates_intent_rule(root, since=None, marker="def check_intent(", head="HEAD"):
    """True when this step's first code commit landed before CL76 existed in the repo's kit (so a mid-flight step that
    backfills intent and tests is not permanently blocked by a retroactive timestamp check). `marker`: the rule's own
    function (G1: `def goal_test(`), so a later rule is judged the same way."""
    base = _step_base(root) or _since_base(root, since)
    if not base:
        return False
    r = _git_run("log", "--first-parent", "--no-merges", "--format=%H", "%s..%s" % (base, head), "--", ".",
                 *[":!%s" % d.rstrip("/") for d in _NOT_CODE], cwd=root)
    shas = [s.strip() for s in (r.stdout or "").splitlines() if s.strip()]
    if not shas:
        return False
    parent = shas[-1] + "^"
    for path in ("scripts/kit.py", ".kit/kit.py"):
        show = _git_run("show", "%s:%s" % (parent, path), cwd=root)
        if show.returncode == 0 and show.stdout:
            return marker not in show.stdout
    return False


def _iso_utc(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


# The owner, 2026-12-04: an intent first written from now on carries the part's own findings (`- found:`); older
# intents are judged as they were written.
FOUND_SINCE = "2026-12-04T08:00:00Z"


def check_intent(p, root=ROOT, code_at=None):
    """CL76: errors for a post whose intent is missing, thin or written after the code. Whether each case is tested is
    judged from the check's run (intent_coverage, CL80). `code_at`: its first code commit's date (read from git when None)."""
    pid = p.get("_id") or "<post>"
    how = ("write `## intent` in the form (`.kit/run/form/%s.md`): his goal in his words, at least %d cases beyond the literal task "
           "(I1, I2, ...; one marked [outside]: what your mechanism would not cover) and `real:`; then `python3 -I .kit/kit.py "
           "intent %s`" % (pid, INTENT_MIN_CASES, pid))
    it = p.get("intent") if isinstance(p.get("intent"), dict) else None
    if not it or not (it.get("goal") or it.get("cases")):
        return ["intent: missing: the post never said what he meant beyond the literal task, so nothing tested it. " + how]
    err = []
    cases = _intent_cases(it)
    if not str(it.get("goal") or "").strip():
        err.append("intent: no `goal:` line (his goal in his own words, from the task, the train goal and his comments)")
    if len(cases) < INTENT_MIN_CASES:
        err.append("intent: %d case(s); at least %d that he would expect to work beyond the literal task" % (len(cases), INTENT_MIN_CASES))
    if cases and not any(c.get("outside") for c in cases):
        err.append("intent: no case marked [outside]: name one your likely mechanism would NOT cover (R6 tested only the "
                   "links it built and missed the plain case)")
    if not str(it.get("real") or "").strip():
        err.append("intent: no `real:` line (the real data case: the live board, the real project; or `none: <why>`)")
    if not [x for x in (it.get("found") or []) if str(x).strip()] and str(it.get("at") or "9") >= FOUND_SINCE:
        err.append("intent: no `- found:` line: reflect before the intent (the owner, 2026-12-04; EM5 wrote 6 cases a minute "
                   "after launch and measured nothing): where the goal came from, your own measure of the problem, what a "
                   "reviewer would ask (the bar a test checks, open work your change could hide, a text rule that must be a "
                   "refusal in code, the same problem elsewhere); each finding a `- found: ...` line under `## intent`")
    if not [x for x in (it.get("rules") or []) if str(x).strip()] and str(it.get("at") or "9") >= FOUND_SINCE:
        err.append("intent: no `- rule:` line (prompt step 0): the project's rules that bear on this task (CLAUDE.md, "
                   "AGENTS.md and what they name), one `- rule: <file>: <the rule>` line each, or `- rule: none: <why>`")
    ids = [c["id"] for c in cases]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        err.append("intent: case id(s) used twice: %s" % ", ".join(dup))
    since = p.get("started_at") or p.get("launched_at")
    head = (_part_ref(p, root) or "HEAD") if code_at is None else "HEAD"
    first = code_at if code_at is not None else first_code_commit_at(root, since, head=head)
    at, fc = intent_dated(p), _iso_utc(first)
    if at and fc and fc < at and not (code_at is None and _code_predates_intent_rule(root, since, head=head)):
        err.append("intent: written %s, after the step's first code commit (%s): the intent comes first, before any code" % (
            at.strftime("%Y-%m-%dT%H:%M:%SZ"), first))
    if cases and all(c.get("not_covered") for c in cases):
        err.append("intent: every case is `not covered`: the plan covers none of what he meant; test at least one")
    goals = [c for c in cases if c.get("goal")]
    if not goals and cases and goal_case_required(root) and (code_at == "" or not _code_predates_intent_rule(root, since, GOAL_RULE)):
        err.append("intent: no case marked [goal]: one case tests his goal itself on real data (the live board, this repo, "
                   "Harmonize or the French repo; an agent doing one of his real tasks when the step is for agents), never only "
                   "a fixture the step built: `- I<n> [goal]: <case>`, a test test_I<n>_... that reads that data, then "
                   "`python3 -I .kit/kit.py goal-test %s` (G1: MAP1 passed done on its own fixtures and failed him)" % pid)
    for c in goals:
        if c.get("not_covered") is not None or c.get("manual") is not None:
            err.append("intent: %s is the [goal] case and says `%s`: his goal is the one case a run must prove, on real data" % (
                c["id"], "not covered" if c.get("not_covered") is not None else "manual"))
    for c in cases:
        if c.get("not_covered") == "":
            err.append("intent: %s says `not covered` without a reason: say why the plan leaves it, or test it" % c["id"])
        elif c.get("manual") == "":
            err.append("intent: %s says `manual:` without what the review does by hand (a browser or Microsoft 365 step: "
                       "what to open, what to see)" % c["id"])
    return err


def _intent_cases(it):
    return [c for c in _as_list((it or {}).get("cases")) if isinstance(c, dict) and c.get("id")]


# ---------------------------------------------------------------- CL80: a case counts when its named test RUNS
# Review CR-cl76-posthoc: check_intent matched ids in the lines a step added to test files, so a comment `# I1 stress I1`
# passed and `done` never read the post's check. Now a case counts only when a test whose NAME carries I<n> (and another
# carrying stress_I<n>) is run by the post's own `check`, read from its verbose output, and passes; at least one stress
# test is seen failing once `breaks` is applied; a test that passes but proves nothing (a `pass` body, only `assert True`)
# does not count; a hand-only case is covered by `| manual: <what the review does>` on its line.
_UT_HEAD = re.compile(r"^(test\w*) \(([\w.]+)\)", re.M)                          # unittest -v
_UT_BAD = re.compile(r"^(?:FAIL|ERROR|UNEXPECTED SUCCESS): (test\w*) \(([\w.]+)\)", re.M)
_UT_STATUS = re.compile(r" \.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success)\b|^(ok|FAIL|ERROR)$", re.M)
_PY_TEST = re.compile(r"^(\S+?\.py)::(?:([\w:]+)::)?(test\w*)(?:\[[^\]\n]*\])? (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b", re.M)
_TAP = re.compile(r"^\s*(not ok|ok) \d+ - (.+?)(?:\s+#\s*(SKIP|TODO)\b.*)?$", re.M)   # node --test, TAP


def test_results(text):
    """{test id: {name, where, status: pass|fail|skip}} of the tests a run printed (unittest -v, pytest -v, TAP): only
    tests a runner reports as run count; a name in a comment, a docstring or a data literal is never printed as one."""
    text = str(text or "")
    out = {}

    def put(key, name, where, status):
        old = out.get(key)
        if old and (old["status"] == "fail" or status == "skip"):
            return                                            # run twice: a failure anywhere stays a failure
        out[key] = {"name": name, "where": where, "status": status}

    heads = list(_UT_HEAD.finditer(text))
    for i, m in enumerate(heads):
        name, dotted = m.group(1), m.group(2)
        key = dotted if dotted.endswith("." + name) else dotted + "." + name
        seg = text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        st = _UT_STATUS.search(seg)
        word = (st.group(1) or st.group(2)) if st else ""
        put(key, name, key, "pass" if word == "ok" else "skip" if word in ("skipped", "expected failure") else "fail")
    for m in _UT_BAD.finditer(text):
        name, dotted = m.group(1), m.group(2)
        key = dotted if dotted.endswith("." + name) else dotted + "." + name
        put(key, name, key, "fail")
    for m in _PY_TEST.finditer(text):
        key = "::".join(x for x in m.groups()[:3] if x)
        st = m.group(4)
        put(key, m.group(3), key, "pass" if st == "PASSED" else "skip" if st in ("SKIPPED", "XFAIL") else "fail")
    for m in _TAP.finditer(text):
        name = m.group(2).strip()
        put("tap:" + name, name, "", "skip" if m.group(3) else "pass" if m.group(1) == "ok" else "fail")
    return out


def _carries(name, cid):
    return bool(re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(cid), name))


def _stress_of(name, cid):
    return bool(re.search(r"(?<![A-Za-z0-9])(?i:stress)[_\s-]*%s(?![A-Za-z0-9])" % re.escape(cid), name))


def _test_files(root):
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        out += [os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/") for f in fns if f.endswith(".py")]
    return out


def _hollow_why(fn):
    """Why a test function proves nothing (a `pass` body, only constant assertions), or ""."""
    import ast
    body = list(fn.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
        body = body[1:]                                          # its docstring
    const = lambda n: isinstance(n, ast.Constant)                # noqa: E731
    empty = lambda s: isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and const(s.value))  # noqa: E731
    if all(empty(s) for s in body):
        return "a `pass` body"

    def const_assert(s):
        if isinstance(s, ast.Assert):
            return const(s.test)
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call):
            f = s.value.func
            n = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            return n.lower().startswith("assert") and all(const(a) for a in s.value.args) and all(const(k.value) for k in s.value.keywords)
        return empty(s)
    if all(const_assert(s) for s in body):
        return "only constant assertions (`assert True`): it restates the task and tests nothing"
    if not _touches_project(fn):
        return ("it touches nothing of the project (only constants, builtins, the standard library and its own file): "
                "it would pass whatever the code does")
    return ""


# CL87: what a test can name without reaching the project's code (review CR-train-reviews-4's probe: a file exists,
# `x = True; assert x`, a letter in the file's name). unittest's own methods on self are its asserts and plumbing.
_TEST_PLUMBING = {"self", "cls", "__file__", "__name__"}
_UNITTEST_SELF = re.compile(r"^(?:assert\w*|fail\w*|skipTest|subTest|addCleanup|maxDiff|id|shortDescription)$")


def _touches_project(fn):
    """CL87: True when the test function reaches something that is not a builtin, a standard-library module or its
    own locals: a project module or helper, a fixture, a method of its own test class."""
    import ast
    import builtins
    std = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names) | {"unittest", "mock"}
    local = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            local.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            mod = (getattr(n, "module", None) or "").split(".")[0]
            for al in n.names:
                if (mod or al.name.split(".")[0]) not in std:
                    return True                                  # imports the project inside the test
                local.add((al.asname or al.name).split(".")[0])
        elif isinstance(n, (ast.ExceptHandler,)) and n.name:
            local.add(n.name)
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("self", "cls"):
            if not _UNITTEST_SELF.match(n.attr):
                return True                                      # its class's own helper or fixture
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if n.id in local or n.id in _TEST_PLUMBING or n.id in std or hasattr(builtins, n.id):
                continue
            return True                                          # a module-level name: the project, a helper, a constant
    return False


def hollow_tests(results, root=ROOT):
    """{test id: why} of the Python tests among `results` that passed but prove nothing, found by their module path."""
    import ast
    files, parsed, out = None, {}, {}
    for key, r in results.items():
        if key.startswith("tap:") or r["status"] != "pass":
            continue
        if "::" in key:
            parts = key.split("::")
            cands, cls = [parts[0]], (parts[1] if len(parts) > 2 else None)
        else:
            files = files if files is not None else _test_files(root)
            parts, cands, cls = key.split("."), [], None
            for k in range(len(parts) - 1, 0, -1):
                rel = "/".join(parts[:k]) + ".py"
                hit = [f for f in files if f == rel or f.endswith("/" + rel)]
                if hit:
                    cands, cls = hit, (parts[k] if k < len(parts) - 1 else None)
                    break
        for rel in cands:
            if rel not in parsed:
                try:
                    with open(os.path.join(root, rel), encoding="utf-8") as fh:
                        parsed[rel] = ast.parse(fh.read())
                except (OSError, SyntaxError, ValueError):
                    parsed[rel] = None
            tree = parsed[rel]
            if tree is None:
                continue
            scope = tree.body
            if cls:
                scope = next((n.body for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cls), [])
            fn = next((n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == r["name"]), None)
            if fn is not None:
                why = _hollow_why(fn)
                if why:
                    out[key] = why
                break
    return out


def intent_coverage(p, runs, root=ROOT):
    """CL80: errors for intent cases not proved by the post's own check. `runs`: {before, after} outputs of check (and of
    check once breaks is applied) as prove_check kept them."""
    it = p.get("intent") if isinstance(p.get("intent"), dict) else None
    cases = [c for c in _intent_cases(it) if not c.get("not_covered") and c.get("manual") is None]
    if not cases:
        return []                                                # every case manual or not covered: the review does it
    raw_check = str(p.get("check") or "").strip()
    if _as_command(raw_check) is None:
        left = [c["id"] for c in cases if not re.search(r"(?<![A-Za-z0-9])%s(?!\d)" % c["id"], raw_check)]
        return ["intent: %s: the check is manual, so no test of it runs: name the case in the manual check, mark its line "
                "`| manual: <what the review does>`, or make check a command that runs a test named test_%s_... and "
                "test_stress_%s_..." % (c, c, c) for c in left]
    if "before" not in runs:
        return []                                                # check not run here (a breaks copy): said by prove_check
    before = test_results(runs["before"])
    if not before:
        return ["intent: the check's output names no test, so no case is proved run: make check print each test (unittest -v, "
                "pytest -v, node --test; scripts/run_all_tests.py does when done runs it) and name the tests test_I1_..., "
                "test_stress_I1_..."]
    hollow = hollow_tests(before, root)
    err, stress_keys = [], set()
    for c in cases:
        cid, short = c["id"], str(c.get("text") or "")[:80]
        for kind, pick in (("test", lambda n: _carries(n, cid) and not _stress_of(n, cid)), ("stress test", lambda n: _stress_of(n, cid))):
            named = {k: r for k, r in before.items() if pick(r["name"])}
            passed = [k for k, r in named.items() if r["status"] == "pass"]
            real = [k for k in passed if k not in hollow]
            if kind == "stress test":
                stress_keys.update(real)
            if real:
                continue
            if passed:
                why = "; ".join("%s: %s" % (before[k]["name"], hollow[k]) for k in passed)
                err.append("intent: %s (%s): its %s proves nothing (%s)" % (cid, short, kind, why))
            elif named:
                err.append("intent: %s (%s): its %s ran but did not pass (%s)" % (cid, short, kind, ", ".join(
                    "%s %s" % (r["name"], {"skip": "skipped", "fail": "failed"}[r["status"]]) for r in named.values())))
            else:
                err.append("intent: %s (%s): no %s named %s ran in the post's check (a test counts when the check runs it: "
                           "name it test_%s%s_..., not a comment or an id in data)" % (
                               cid, short, kind, "stress_" + cid if kind == "stress test" else cid,
                               "stress_" if kind == "stress test" else "", cid))
    if err:
        return err
    raw_breaks = str(p.get("breaks") or "").strip()
    if _as_command(raw_breaks) is None:
        return ["intent: breaks is manual, so done cannot see a stress test fail: write breaks as a command that plants the "
                "fault, or `revert` (the step's tests stay, its code goes back)"]
    if "after" not in runs:
        return []                                                # breaks did not apply: said by prove_check
    after = test_results(runs["after"])
    failed = {r["name"] for r in after.values() if r["status"] in ("fail", "error")}
    out = []
    for c in cases:                                              # CL87: each case its own failing stress test
        cid, short = c["id"], str(c.get("text") or "")[:80]
        mine = sorted({before[k]["name"] for k in stress_keys if _stress_of(before[k]["name"], cid)})
        if mine and not any(nm in failed for nm in mine):
            ran = {r["name"] for r in after.values()}
            still = [nm for nm in mine if nm in ran]
            out.append("intent: %s (%s): no stress test of it failed under breaks (%s): a stress test that passes on the "
                       "broken work tests nothing he meant%s" % (cid, short, raw_breaks[:80], (
                           "; still passing: " + ", ".join(still[:6])) if still else "; none of them ran after breaks"))
    return out


# ---------------------------------------------------------------- G1: his goal, tested on real data
# The owner, 2026-12-01: "How is it possible it kept working to a shit direction with a shit map that doesn't reflect
# anything at all?" MAP1, M1 and M3 passed done, real runs and reviews, each case proved on a fixture the step built
# itself. So one intent case is marked [goal]: it tests his goal itself, and `goal-test` runs its tests with an audit
# hook that sees every file, database and connection they read; the case counts only when something they read is real
# data (a file this repo had before the step, the live board, another clone such as Harmonize or the French repo), not
# a file the step added, a temporary fixture, or one the test wrote itself.
GOAL_RULE = "def goal_test("


def goal_case_required(root=None):
    """G1: a [goal] case is required in a project the kit is installed in (it has .kit/config.json), unless its config
    says kit.goal_case "off" (a change a review sees). A bare repo with no kit config (a test's demo) is not held to it."""
    path = os.path.join(root or ROOT, ".kit", "config.json")
    if not os.path.isfile(path):
        return False
    return str(((_read_json_file(path) or {}).get("kit") or {}).get("goal_case", "required")).strip().lower() != "off"
REAL_PLACES = (".kit/board_data/", ".kit/run/artifact/", ".board/")   # the board's own copies: real, though not in git
NOT_DATA = (".kit/config.json", ".kit/board_data/token", ".git/")   # what every kit call reads: plumbing, never his data
NOT_DATA_EXT = (".py", ".pyc", ".js", ".sh")                         # code: running it is not reading data

_GOAL_PROBE = r'''
import importlib.util, json, os, sys, unittest
root, out, targets = sys.argv[1], sys.argv[2], sys.argv[3:]
seen = {"read": set(), "wrote": set(), "net": set(), "procs": [], "code": set(), "git": []}
def hook(ev, args):
    try:
        if ev == "open" and isinstance(args[0], (str, bytes)):
            path = os.path.abspath(os.fsdecode(args[0]))
            mode, flags = str(args[1] or "r"), int(args[2] or 0)
            w = any(ch in mode for ch in "wax+") or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            seen["wrote" if w else "read"].add(path)
        elif ev == "exec" and hasattr(args[0], "co_filename"):
            seen["code"].add(os.path.abspath(args[0].co_filename))
        elif ev == "sqlite3.connect" and isinstance(args[0], (str, bytes)):
            db = os.fsdecode(args[0])
            db = db[5:].split("?", 1)[0] if db.startswith("file:") else db      # a URI: file:<path>?mode=ro
            seen["read"].add(os.path.abspath(db))
        elif ev == "socket.connect" and isinstance(args[1], tuple):
            seen["net"].add("%s:%s" % args[1][:2])
        elif ev == "subprocess.Popen":
            seen["procs"].append(" ".join(map(str, args[1] if isinstance(args[1], (list, tuple)) else [args[1]]))[:200])
            argv = [os.fsdecode(a) if isinstance(a, bytes) else str(a) for a in args[1]] \
                if isinstance(args[1], (list, tuple)) else [os.fsdecode(args[1]) if isinstance(args[1], bytes) else str(args[1])]
            if len(seen["git"]) < 200:                           # GT2: each process with the directory it ran in
                seen["git"].append({"argv": argv, "cwd": os.path.abspath(os.fsdecode(args[2])) if args[2] else os.getcwd()})
    except Exception:
        pass
os.chdir(root)
sys.path.insert(0, root)
suite, loader = unittest.TestSuite(), unittest.TestLoader()
for t in targets:
    rel, name = t.split("::", 1)
    sys.path.insert(0, os.path.dirname(os.path.join(root, rel)))
    spec = importlib.util.spec_from_file_location("goal_" + os.path.basename(rel)[:-3], os.path.join(root, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    suite.addTests(loader.loadTestsFromName(name, mod))
sys.addaudithook(hook)
res = unittest.TextTestRunner(verbosity=2).run(suite)
code = {os.path.abspath(m.__file__) for m in list(sys.modules.values()) if getattr(m, "__file__", None)} | seen["code"]
with open(out, "w") as fh:
    json.dump({"ok": res.wasSuccessful(), "run": res.testsRun, "read": sorted(seen["read"] - code - seen["wrote"]),
               "wrote": sorted(seen["wrote"]), "net": sorted(seen["net"]), "procs": seen["procs"][:20], "git": seen["git"]}, fh)
'''


def _goal_base(root, since=None, branch=""):
    """The commit the step started from, for goal-test: its merge-base with the trunk, or, once its branch is in the trunk
    (the merge-base is HEAD itself: the orchestrator's goal-test after end_session merged it), the parent of its first
    commit since it started; None when neither is known (then every test file is read, and nothing counts as added).
    `branch`: the step's own branch; already in HEAD, the step is merged whatever HEAD is (MAP5, EM1, 2026-12-03: an
    orchestrator branch a few commits past the trunk took the trunk's tip for the step's start, and missed its tests)."""
    base = _step_base(root)
    head = _git_run("rev-parse", "HEAD", cwd=root).stdout.strip()
    merged = bool(branch) and any(
        _git_run("rev-parse", "--verify", "-q", r + "^{commit}", cwd=root).returncode == 0
        and _git_run("merge-base", "--is-ancestor", r, "HEAD", cwd=root).returncode == 0
        and _git_run("rev-parse", "--abbrev-ref", "HEAD", cwd=root).stdout.strip() != branch
        for r in ("origin/" + branch, branch))
    if base and base != head and not merged:
        # BW1 (2026-12-04): end_session merged the step's first half into the trunk mid-step; its merge-base moved to that
        # merge and hid the step's earlier test files (its I6 goal test went unseen); its start, when older, is its base
        sb = _since_base(root, since) if since else None
        if sb and sb != base and _git_run("merge-base", "--is-ancestor", sb, base, cwd=root).returncode == 0:
            return sb
        return base
    if not base:
        return None
    sb = _since_base(root, since) if since else None
    return sb if sb else base                                    # merged and no start known: nothing is the step's


def goal_tests(it, root=ROOT, since=None, branch=""):
    """{case id: [(test file, "Class.test_name")]} of the [goal] cases' own tests (never their stress tests), read from the
    project's test files. `since`: the step's start, for a branch already in the trunk (its merge-base is HEAD itself, so
    the step's own files are those of its commits since it started, EM1)."""
    import ast
    goals = [c["id"] for c in _intent_cases(it) if c.get("goal")]
    out = {cid: [] for cid in goals}
    if not goals:
        return out
    base = _goal_base(root, since, branch)
    mine = None
    if base:                                                     # the step's own test files: another step's I7 is not its
        mine = {f for f in _git_run("diff", "--name-only", "%s..HEAD" % base, cwd=root).stdout.split() if f}
        mine |= {f for f in _git_run("ls-files", "--others", "--exclude-standard", cwd=root).stdout.split() if f}
        mine |= {f for f in _git_run("diff", "--name-only", "HEAD", cwd=root).stdout.split() if f}
    if base:                                                     # its own new test files first: an older suite it edited
        new = {f for f in _git_run("diff", "--name-only", "--diff-filter=A", "%s..HEAD" % base, cwd=root).stdout.split() if f}
        new |= {f for f in _git_run("ls-files", "--others", "--exclude-standard", cwd=root).stdout.split() if f}
        trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
        on_trunk = set(_git_run("ls-tree", "-r", "--name-only", "origin/%s" % trunk, cwd=root).stdout.split())
        new -= on_trunk                                          # MS1: a test file the trunk added came in by a merge
        if any(os.path.basename(f).startswith("test") and f.endswith(".py") for f in new):
            mine = new                                           # holds other steps' I<n> tests, never its goal case's
    for rel in _test_files(root):
        if not os.path.basename(rel).startswith("test") or (mine is not None and rel not in mine):
            continue
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
        except (OSError, SyntaxError, ValueError):
            continue
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            for fn in cls.body:
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("test"):
                    for cid in goals:
                        if _carries(fn.name, cid) and not _stress_of(fn.name, cid):
                            out[cid].append((rel, "%s.%s" % (cls.name, fn.name)))
    return out


def _board_addr():
    u = urllib.parse.urlparse(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")) or "")
    host = u.hostname or "127.0.0.1"
    return {"%s:%s" % (h, u.port or 8765) for h in (host, "127.0.0.1", "localhost")} if u.scheme else set()


# GT2 (2026-12-04): LG2's goal tests read this repo's history only through `git -C ROOT cat-file` and a `git clone --shared`
# of it; the probe saw those as processes and goal-test refused the case. A git run on this repo, or on a clone made from
# it in the same test, that reads its content is reading this repo. Plumbing (rev-parse, status, config, update-ref, init,
# commit...) reads none of its data, and a git run on a temporary repo the test made stays a fixture.
GIT_READS = ("cat-file", "show", "log", "diff", "ls-tree", "grep", "blame", "rev-list", "merge-base", "for-each-ref",
             "describe", "archive", "shortlog", "whatchanged", "name-rev", "clone")
_GIT_VALUE_OPTS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env")


def _git_call(argv, cwd):
    """(subcommand, the directory it works in, its arguments after the subcommand) of a git process, or None when it is not
    git. `argv` is a list or a shell string (shell=True: `sh -c "git ..."`, or the string itself)."""
    import shlex
    if len(argv) == 1 or (len(argv) >= 3 and os.path.basename(argv[0]) in ("sh", "bash", "dash", "zsh") and argv[1] == "-c"):
        try:                                                     # a shell line: follow its `cd`s up to the first git
            lex = shlex.shlex(argv[-1], posix=True, punctuation_chars=";&|")
            lex.whitespace_split = True
            toks = list(lex)
        except ValueError:
            return None
        seg, segs = [], []
        for t in toks + [";"]:
            if t and set(t) <= set(";&|"):
                segs.append(seg)
                seg = []
            else:
                seg.append(t)
        for seg in segs:
            if len(seg) >= 2 and seg[0] == "cd":
                cwd = os.path.join(cwd, seg[1])
                continue
            call = _git_call(seg, cwd) if len(seg) > 1 else None
            if call:
                return call
        return None
    while argv and "=" in argv[0] and not argv[0].startswith(("-", "/")) and os.path.basename(argv[0]) != "git":
        argv = argv[1:]                                          # FOO=bar git ...: the environment, not the command
    if not argv or os.path.basename(argv[0]) not in ("git", "git.exe"):
        return None
    d, i = cwd, 1
    while i < len(argv) and argv[i].startswith("-"):
        a = argv[i]
        if a in _GIT_VALUE_OPTS and i + 1 < len(argv):
            if a == "-C":
                d = os.path.join(d, argv[i + 1])
            elif a == "--git-dir":
                d = os.path.dirname(os.path.join(d, argv[i + 1].rstrip("/"))) or d
            i += 2
            continue
        if a.startswith("--git-dir="):
            d = os.path.dirname(os.path.join(d, a.split("=", 1)[1].rstrip("/"))) or d
        i += 1
    if i >= len(argv):
        return None
    return argv[i], os.path.realpath(d), argv[i + 1:]


def _within(path, top):
    return path == top or path.startswith(top + os.sep)


def git_reads(root, gits):
    """GT2: what a test read of this repo (`root`) through git processes, as `real` labels. A git that reads content
    (GIT_READS) counts when it runs in this repo, or in a clone the test made from this repo (a clone of a clone too);
    plumbing, and any git on a repo the test built itself, count for nothing."""
    root = os.path.realpath(root)
    homes = [root]                                               # this repo: its checkout, and its git dir when that lives
    cd = _git_run("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root).stdout.strip()  # elsewhere (a worktree)
    if cd and not _within(os.path.realpath(cd), root):
        homes.append(os.path.realpath(cd))
    clones, real = [], []                                        # directories cloned from this repo, in the order they ran
    for g in gits or []:
        argv, cwd = g.get("argv") or [], g.get("cwd") or root
        call = _git_call([str(a) for a in argv], cwd)
        if not call:
            continue
        sub, d, rest = call
        if sub == "clone":
            vals = {"-o", "--origin", "-b", "--branch", "-u", "--upload-pack", "--reference", "--reference-if-able",
                    "--separate-git-dir", "--depth", "--shallow-since", "--shallow-exclude", "-c", "--config", "-j", "--jobs",
                    "--server-option", "--filter", "--template", "--bundle-uri"}
            pos, skip = [], False
            for k, a in enumerate(rest):
                if skip:
                    skip = False
                    continue
                if a in vals:
                    skip = True
                    continue
                if a == "--":
                    pos.extend(rest[k + 1:])
                    break
                if not a.startswith("-"):
                    pos.append(a)
            if not pos:
                continue
            src = pos[0][7:] if pos[0].startswith("file://") else pos[0]
            if "://" in src or (":" in src.split("/", 1)[0] and not os.path.isabs(src)):
                continue                                         # a remote URL: not this repo on disk
            src = os.path.realpath(os.path.join(d, src))
            dst = pos[1] if len(pos) > 1 else os.path.basename(src.rstrip("/"))[:-4] if src.endswith(".git") \
                else os.path.basename(src.rstrip("/"))
            if any(_within(src, h) for h in homes) or any(_within(src, c) for c in clones):
                clones.append(os.path.realpath(os.path.join(d, dst)))
                real.append("this repo through git (clone of it into %s)" % os.path.basename(clones[-1]))
            continue
        if sub not in GIT_READS:
            continue
        if any(_within(d, c) for c in clones):
            real.append("this repo through git (%s in a clone of it)" % sub)
        elif any(_within(d, h) for h in homes):
            real.append("this repo through git (%s)" % sub)
    return real


def classify_data(root, seen, base=None, board=None):
    """(real, fixtures) of what a goal test read: real is a file the repo had before the step (`base`), the board's own
    copies (REAL_PLACES), a file of another clone (Harmonize, the French repo), or the live board's server; a fixture is
    a file the step added, one the test wrote, one under the temporary directory, or an untracked file in the repo."""
    root = os.path.realpath(root)
    tmp = os.path.realpath(tempfile.gettempdir())
    added = set()
    if base:
        added = {f for f in _git_run("diff", "--name-only", "--diff-filter=A", "%s..HEAD" % base, cwd=root).stdout.split() if f}
    added |= {f for f in _git_run("ls-files", "--others", "--exclude-standard", cwd=root).stdout.split() if f}
    tracked_at_base = lambda rel: _git_run("cat-file", "-e", "%s:%s" % (base or "HEAD", rel), cwd=root).returncode == 0  # noqa: E731
    sys_dirs = {os.path.realpath(d) for d in (sys.prefix, sys.base_prefix, sys.exec_prefix, "/usr", "/etc", "/proc", "/dev", "/sys", "/lib", "/opt")}
    real, fixtures = [], []
    wrote = {os.path.realpath(w) for w in seen.get("wrote") or []}
    for path in seen.get("read") or []:
        rp = os.path.realpath(path)
        if not os.path.isfile(rp) or any(rp == d or rp.startswith(d + os.sep) for d in sys_dirs):
            continue
        if rp in wrote:
            fixtures.append(path)                                # the test wrote it, then read it
            continue
        if rp.startswith(root + os.sep):
            rel = os.path.relpath(rp, root).replace(os.sep, "/")
            if any(rel == n or (n.endswith("/") and rel.startswith(n)) for n in NOT_DATA) or rel.endswith(NOT_DATA_EXT) \
                    or "__pycache__/" in rel:
                continue
            if rel in added or rel.startswith("tests/") or "/fixtures/" in "/" + rel:
                fixtures.append(rel)                             # the step's own, or a test fixture of an earlier step
            elif tracked_at_base(rel) or any(rel.startswith(pl) for pl in REAL_PLACES):
                real.append(rel)
            else:
                fixtures.append(rel)
            continue
        if rp.startswith(tmp + os.sep):
            fixtures.append(path)                                # a temporary fixture, whatever its name
            continue
        d = os.path.dirname(rp)
        while d and d != os.path.dirname(d):
            if os.path.isdir(os.path.join(d, ".git")):
                real.append(rp)                                  # a file of another clone: the real project
                break
            d = os.path.dirname(d)
    real.extend(git_reads(root, seen.get("git")))
    board = _board_addr() if board is None else board
    for a in seen.get("net") or []:
        host = a.rsplit(":", 1)[0]
        if a in board:
            real.append("the live board (%s)" % a)
        elif host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
            real.append("network %s" % a)
        else:
            fixtures.append("a local server the test started (%s)" % a)
    return sorted(set(real)), sorted(set(fixtures))


# signal: the call's own exit decides; the timeout only stops a call that hangs; a step's check is one suite or less,
# and a suite is stopped at 600 s
def goal_test(pid, root=None, p=None, db_path=None, record=True, timeout=900):
    """`kit.py goal-test <post>`: (exit code, result) of running the step's [goal] case's tests with an audit hook, and
    whether they read real data. Recorded on the post as `goal_test` {case, tests, pass, real, fixtures, at, commit}."""
    root = root or ROOT
    p = p if p is not None else _get_post(pid, db_path=db_path)
    if not p:
        return 1, {"pass": False, "why": "no post %s on the board" % pid}
    it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
    since = p.get("started_at") or p.get("launched_at")
    found = goal_tests(it, root, since=since, branch=_part_branch(p))
    if not found:
        return 1, {"pass": False, "why": "no case marked [goal] in the post's intent: `- I<n> [goal]: <his goal, tested on "
                                          "real data>`, then `python3 -I .kit/kit.py intent %s`" % pid}
    res = {"at": _now_z(), "commit": _git_run("rev-parse", "--short", "HEAD", cwd=root).stdout.strip(), "cases": {}}
    ok = True
    for cid, tests in sorted(found.items()):
        row = {"tests": [n for _, n in tests]}
        if not tests:
            row.update({"pass": False, "why": "no test named test_%s_... (not a stress test) in the project's test files" % cid})
            res["cases"][cid] = row
            ok = False
            continue
        with tempfile.TemporaryDirectory() as td:
            probe, out = os.path.join(td, "probe.py"), os.path.join(td, "seen.json")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write(_GOAL_PROBE)
            try:
                r = subprocess.run([sys.executable, "-I", probe, root, out] + ["%s::%s" % t for t in tests], capture_output=True,
                                   text=True, timeout=timeout, cwd=root)
                seen = _read_json_file(out) or {}
                tail = (r.stdout + r.stderr).strip().splitlines()[-6:]
            except (OSError, subprocess.SubprocessError) as e:
                seen, tail = {}, [str(e)]
        real, fix = classify_data(root, seen, base=_goal_base(root, since, _part_branch(p)))
        row.update({"ran": seen.get("run", 0), "tests_pass": bool(seen.get("ok")), "real": real[:20], "fixtures": fix[:20]})
        if not seen.get("ok"):
            row.update({"pass": False, "why": "its tests did not pass: %s" % " | ".join(tail)[:400]})
        elif not real:
            row.update({"pass": False, "why": "its tests read no real data, only %s: a goal test runs on the live board, this "
                                              "repo's own files, Harmonize or the French repo, never only a fixture the step "
                                              "built%s" % (", ".join(fix[:5]) or "nothing at all", (
                                                  " (it ran %s: a test that reads the data in another process is not seen; read it "
                                                  "in the test itself)" % "; ".join(seen.get("procs")[:2])) if seen.get("procs") else "")})
        else:
            row["pass"] = True
        ok = ok and row["pass"]
        res["cases"][cid] = row
    res["pass"] = ok
    if record and pid:
        if not _board_write("update", "posts", pid, {"goal_test": dict(res)}):
            res["record"] = "the board did not take it (is the board server running?)"
        else:
            res["recorded"] = True
    return (0 if ok else 1), res


def goal_test_text(pid, res):
    if res.get("why"):
        return "goal-test %s: FAIL: %s" % (pid, res["why"])
    lines = ["goal-test %s: %s (at %s, commit %s)" % (pid, "PASS" if res.get("pass") else "FAIL", res.get("at"), res.get("commit"))]
    for cid, row in sorted((res.get("cases") or {}).items()):
        lines.append("  %s: %s; %d test(s): %s" % (cid, "pass" if row.get("pass") else "FAIL", len(row.get("tests") or []),
                                                    ", ".join(row.get("tests") or [])[:200]))
        if row.get("real"):
            lines.append("    real data read: %s" % ", ".join(row["real"][:8]))
        if row.get("fixtures"):
            lines.append("    fixtures (not counted): %s" % ", ".join(row["fixtures"][:8]))
        if row.get("why"):
            lines.append("    why: %s" % row["why"])
    if res.get("record"):
        lines.append("  not recorded: %s" % res["record"])
    elif res.get("recorded") and artifact_here():
        lines.append("  recorded on the post; send it: `python3 -I .kit/kit.py artifact post %s`" % pid)
    return "\n".join(lines)


# ---------------------------------------------------------------- G1: land holds a step whose real run is pending
def real_run_pending(p):
    """True when a step's run on a real project is still owed: `real_project` says pending, or its `done` said it needs one
    (proof.needs_real) and no whole run {project, command, output} is on the post."""
    rp = p.get("real_project")
    rows = rp if isinstance(rp, list) else [rp]
    if any(isinstance(r, dict) and all(str(r.get(k) or "").strip() for k in ("project", "command", "output")) for r in rows):
        return False
    if isinstance(rp, str) and rp.strip().lower().startswith("pending"):
        return True
    if isinstance(rp, dict) and str(rp.get("status") or "").strip().lower() == "pending":
        return True
    return bool((p.get("proof") or {}).get("needs_real")) if isinstance(p.get("proof"), dict) else False


ANYWAY = re.compile(r"(?<![\w-])--anyway\b", re.I)


def owner_anyway(pid, p, comments=None):
    """The owner's leave to land without the real run, or None: his comment under the post with `--anyway` in it, or the
    record the merge-all path (his "merge everything") left on the post. An agent's comment never counts."""
    la = p.get("land_anyway")
    if isinstance(la, dict) and str(la.get("said") or "").strip() and la.get("by") in ("owner", "merge-all"):
        return la
    if comments is None:
        try:
            comments = _post_comments(pid)
        except Exception:  # noqa: BLE001
            comments = {}
    for i, c in sorted(comments.items(), key=lambda kv: str(kv[1].get("created_at") or "")):
        if isinstance(c, dict) and c.get("from") == "owner" and not c.get("removed") and ANYWAY.search(str(c.get("text") or "")):
            return {"by": "owner", "comment": i, "said": str(c.get("text") or "")[:300], "at": c.get("created_at") or ""}
    return None


def landed_without_real_fields(pid, p, comments=None):
    """G1: what the post keeps when it lands with its real run owed: whose leave it landed on (his --anyway comment, the
    merge-all record), or `unknown` (landed by hand, past the kit)."""
    if not real_run_pending(p):
        return {}
    return {"landed_without_real": owner_anyway(pid, p, comments) or {"by": "unknown", "at": _now_z()}}


def landed_without_real(posts):
    """G1: the steps on the trunk whose real-project run is still owed (the audit orch-audit-real-20261201, live)."""
    g = _post_gate()
    return sorted(pid for pid, p in posts.items() if isinstance(p, dict) and not pid.startswith("_") and p.get("landed")
                  and (g is None or g.is_step(p)) and real_run_pending(p))


def merge_all_note(said, pids, db_path=None):
    """The owner's "merge everything": before any lands, each step that would land with its real run pending is named on
    the board (a comment under its post) and the leave recorded on it, his words with it."""
    out = []
    for pid in pids:
        rec = {"by": "merge-all", "said": str(said)[:300], "at": _now_z()}
        cid = "g1-merge-all-%s-%s" % (re.sub(r"[^0-9]", "", rec["at"])[:14], hashlib.sha1(pid.encode()).hexdigest()[:6])
        c_ok = _board_write("set", "comments", cid, {
            "post_id": pid, "from": "orchestrator", "created_at": rec["at"], "kind": "note",
            "text": "Landing without its real-project run: the owner asked to merge everything (\"%s\"). It is still owed: "
                    "run it and write `real_project` on this post." % rec["said"][:200]})
        rec["comment"] = cid
        p_ok = _board_write("update", "posts", pid, {"land_anyway": rec})
        out.append({"post": pid, "ok": bool(c_ok and p_ok), "comment": cid})
    return out


# The owner, 2026-12-04: every step of the part prompt has a gate. Steps 1 (the train) and 1a (the map) are read
# commands: running them leaves a mark for this session, and `kit.py intent` refuses until both marks are there.
READ_STEPS = (("train", "step 1, the train so far: `python3 -I .kit/kit.py train <TRAIN>`"),
              ("map", "step 1a, the way into the code: `python3 -I .kit/kit.py map` (or `map <domain>`)"))


def _read_dir():
    return os.environ.get("KIT_READ_DIR") or os.path.join(ROOT, ".kit", "run", "read")


def mark_read(kind):
    """Record that this session ran a read step of the part prompt (`train`, `map`). Never raises."""
    try:
        d = _read_dir()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, kind + ".json"), "w", encoding="utf-8") as fh:
            json.dump({"session": whoami() or "", "at": _now_z()}, fh)
    except Exception:  # noqa: BLE001 - a mark that cannot be written never stops the read itself
        pass


def unread_steps():
    """The read steps (READ_STEPS) this session has not run: a mark missing, or left by another session."""
    me, out = whoami() or "", []
    for kind, how in READ_STEPS:
        try:
            with open(os.path.join(_read_dir(), kind + ".json"), encoding="utf-8") as fh:
                who = str(json.load(fh).get("session") or "")
        except (OSError, ValueError):
            out.append(how)
            continue
        if me and who and who != me:
            out.append(how + " (the mark here is another session's)")
    return out


def _intent_first_call(pid, p):
    """CU1 (IG1's piece; SW3, 2026-12-04: its first `kit.py intent` was refused for train and map unread, the save hook
    then checkpointed code at 12:56:45, the accepted call came at 12:57:15 and done refused the step): the time of the
    step's first intent call that carried a filled intent, written once on the post as `intent_first_call`."""
    have = str(p.get("intent_first_call") or "")
    if have:
        return have
    now = _now_z()
    try:
        _board_write("update", "posts", pid, {"intent_first_call": now})
    except Exception:  # noqa: BLE001 - the accepted call still dates it
        pass
    p["intent_first_call"] = now
    return now


def intent_dated(p):
    """When the step's intent counts from: its first intent call (CU1: a refused one included), else its `at`."""
    it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
    ts = [t for t in (_iso_utc(p.get("intent_first_call")), _iso_utc(it.get("at"))) if t]
    return min(ts) if ts else None


def post_intent(pid, db_path=None):
    """`kit.py intent <post>`: the form's `## intent` onto the post now, before any code (`done` refuses an intent written after)."""
    path = form_path(pid)
    if not os.path.isfile(path):
        return 1, "no form for %s: `python3 -I .kit/kit.py form %s` first" % (pid, pid)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"(?ms)^## intent[ \t]*\n(.*?)(?=^## \w+[ \t]*$|\Z)", text)
    if not m or _BLANK.search(m.group(1)) or not m.group(1).strip():
        return 1, "the form has no filled `## intent` yet: %s" % INTENT_FILL
    p = _get_post(pid, db_path=db_path)
    if not p:
        return 1, "no post %s on the board" % pid
    first = _intent_first_call(pid, p)              # CU1: the first call with a filled intent dates it, refused or not
    unread = unread_steps()
    if unread:
        return 1, ("intent refused: this session has not run %s. Read first, then send the intent again (this call is "
                   "kept as the intent's first call, %s)." % ("; ".join(unread), first))
    it = stamp_intent(parse_intent(m.group(1)), p.get("intent"))
    bad = check_intent(dict(p, _id=pid, intent=it), code_at="")
    if not _board_write("update", "posts", pid, {"intent": it}):
        return 1, "intent: the board did not take it (is the board server running?)"
    lines = ["intent: on post %s (%d cases, first written %s)%s" % (pid, len(it["cases"]), it["at"], (
        "; send it: `python3 -I .kit/kit.py artifact post %s`" % pid if artifact_here() else ""))]
    lines += ["  fix: " + e for e in bad]
    lines.append("Next: tests named test_I1_... and test_stress_I1_..., run by your check (or `| manual: <what the review "
                 "does>` on a hand-only case); `done` runs check and breaks and counts only the tests it sees run.")
    return (1 if bad else 0), "\n".join(lines)


def done(pid, db_path=None, root=None):
    rroot = None if (root is None or root == ROOT) else root
    p = _get_post(pid, db_path=db_path)
    if not p:
        redo_refused(pid, "done", ["no post %s on the board" % pid], root=rroot)     # CL89
        return 1, "NOT READY: no post %s on the board" % pid
    bad = send_form(pid)
    if bad:
        redo_refused(pid, "done", bad, root=rroot)
        return 1, "\n".join(["NOT READY: %s" % pid] + ["  fix: " + e for e in bad])
    p = _get_post(pid, db_path=db_path) or p
    k = _kit_config().get("kit") or {}
    root = root or ROOT
    # measured: 2026-12-04, step post bodies run p50 1843, p90 4246 characters (215 posts on the board; measure_limits.py bodies):
    # the nudge goes to the longest tenth
    err, warn = check_done(p, root=root, body_max=int(k.get("post_body_max", 4246)))
    e_a, n_a = check_asked(p, db_path=db_path)
    err += e_a
    warn += n_a
    e_h, n_h = check_his_words(pid, p, db_path=db_path)
    err += e_h + plain_notes(p)
    warn += n_h
    err += check_intent(dict(p, _id=pid), root=root)  # CL76: his intent first (CL80: its tests judged from the run, below)
    err += pieces_unchecked(p)                       # CL42: a piece done that not_checked says was not done
    err += found_work_errors(p, pid, root=root)      # M19: work the post names is a planned step, or says why not
    err += record_step_fix(p, pid)                   # M10: a step that fixes a bug is one fix of its kind
    try:
        sc = scan_fix_commits(root=root)
    except Exception as ex:                          # never hidden: said, and done goes on
        sc = {"error": str(ex)}
    if sc.get("error"):
        warn.append("fix commits not read: %s" % sc["error"])
    for u in sc.get("unnamed") or []:
        warn.append("commit %s says it fixes a bug without its kind: add `Fix-kind: <kind>` to its message, or `fixes:` to the form (%s)" % (u["commit"], u["subject"][:60]))
    err += decision_breaks(_changed_files(root))     # M10: a step never breaks the owner's decision silently
    left = pieces_open(p)
    if left:
        err.append("pieces still open: %s. Finished: `python3 -I .kit/kit.py sub %s %s --status done`; not needed: `--status drop --why \"...\"`" % (
            "; ".join("%d. %s" % (x["n"], x["title"][:60]) for x in left)[:300], pid, " ".join(str(x["n"]) for x in left)))
    pending_real = check_real_project(p, root=root)
    if _rule("real_project_run") == "part":
        err += pending_real
    else:
        warn += pending_real     # CL32/CL38: a real project too (pending)
    err += check_carried(root, pid)                  # CL78: the branch holds only its own work and the trunk
    err += check_trunk_merged(root, p.get("check"), warn)   # CL38/CL78: merged with the trunk as it is now (done merges it itself)
    e_m, n_m = check_map(root)                       # M3: the part's stretch of the map, and what it built on it
    err += e_m
    warn += n_m
    e_r, n_r = check_reach(root, post=p)             # SW2: the change reaches the index, the texts, the matrix, the map, the defaults
    err += e_r
    warn += n_r
    strip = lambda d: {k: v for k, v in (d or {}).items() if k not in ("proof", "updated_at")}  # noqa: E731
    if not artifact_here():
        # CL51 / R5: on a platform without artifact_steps, the board is the local one and git carries it
        err += git_copy_has(pid, p, strip)
    # NL1 (the owner, 2026-12-02: "All merge loops must be killed"): on the Artifact, done prints its post's own write
    # at its end (CL28: the board shows the result); it never refuses for a copy it changed itself (MAP2 went done ->
    # artifact post -> done round)
    if not err:
        runs = {}
        # signal: the check's own exit decides; 900 s only stops a check that hangs (a step's check is one suite or
        # less, and a suite is stopped at 600 s)
        e2, notes = prove_check(p, root=root, timeout=int(k.get("check_timeout_s", 900)), runs=runs)
        err += e2
        warn += notes
        if not e2:
            err += intent_coverage(dict(p, _id=pid), runs, root=root)   # CL80: each case's named tests ran, a stress one failed
        since = p.get("started_at") or p.get("launched_at")
        if not err and (any(c.get("goal") for c in _intent_cases(p.get("intent"))) or (
                goal_case_required(root) and not _code_predates_intent_rule(root, since, GOAL_RULE))):
            rc_g, res_g = goal_test(pid, root=root, p=dict(p, _id=pid), db_path=db_path)   # G1: his goal, on real data
            if rc_g:
                err.append("goal: %s" % goal_test_text(pid, res_g).replace("\n", " ")[:900])
            else:
                warn.append("goal: " + "; ".join("%s read %s" % (c, ", ".join(r.get("real")[:4])) for c, r in sorted(res_g["cases"].items())))
    g = _post_gate()
    if not err and g and not (g.proved(p) and (p.get("proof") or {}).get("needs_real") == bool(pending_real)):
        head = _git_run("rev-parse", "--short", "HEAD").stdout.strip()
        if not _board_write("update", "posts", pid, {"proof": {"key": g.proof_key(p), "at": _now_z(), "commit": head, "sha": _git_run("rev-parse", "HEAD").stdout.strip(),
                                                           "branch": _git_run("symbolic-ref", "--short", "-q", "HEAD").stdout.strip(),
                                                           "needs_real": bool(pending_real)}}, env={"KIT_GATE": "done"}):
            warn.append("proof: the board did not take it (is the board server running?): the step cannot be completed without it")
    for e in err:                                    # CL78 (M10): each kind of refusal is counted, by itself
        if refusal_kind(e) in DONE_COUNTED_KINDS:
            record_refusal(pid, e, root=root)
    if err:                                          # CL89: a refused done is remembered; the one that passes logs the redo
        st = redo_refused(pid, "done", err, root=rroot)
        if st and int(st.get("refusals") or 0) >= 2:  # LS2: done refused again: the cause's count, said now, once
            jl = redo_jit_line(redo_cause(st.get("fault") or "its own", st.get("kind") or "refused"), root=rroot, extra=1)
            if jl:
                err.insert(0, jl)
        if st and st.get("loop"):
            # NL1: the same refusal twice is a loop in the kit, never a third try: the part stops and reports it
            err.insert(0, "LOOP (%s): done refused %s (%s). Stop here: do not run done again; run `python3 -I .kit/kit.py "
                          "loop %s` (the kind and the evidence go in your post, your branch is pushed, the orchestrator decides)" % (
                              st.get("loop_kind") or "same refusal",
                              "again with nothing of its last refusal fixed",
                              re.sub(r"\s+", " ", err[0])[:120], pid))
    else:
        rd = redo_passed(pid, "done", root=rroot, db_path=db_path)
        if rd and not rd.get("error"):
            warn.append("redo logged: done again after %d refusal(s), %s: %s (%.0f min, %d tokens)%s" % (
                rd["refusals"], rd["fault"], rd["kind"], rd["minutes"], rd["tokens"], "".join(
                    "; handed to %s, the step that hit it (D6: never a new step)%s" % (
                        x["post"], "; on the board copy only until its post is sent: `%s` (that step's session or the orchestrator: a part sends " \
                        "only its own post)" % x["send"] if x.get("send") else "")
                    if x.get("post")
                    else "; not handed: %s" % x.get("error")
                    for x in rd.get("raised") or [])))
    lines = (["NOT READY: %s" % pid] if err else ["OK: %s follows the post format" % pid])
    lines += ["  fix: " + e for e in err] + ["  note: " + w for w in warn]
    if not err:
        rfmt = _rule("reply_format")
        if rfmt == "none":
            lines.append("Next: commit and push, run .kit/end_session.py (post %s is complete on the board)." % pid)
        else:
            tool = {"claude_cli": "SendMessage", "claude_remote": "send_message", "agy": "send_message"}[rfmt]
            lines.append("Next: commit and push, run .kit/end_session.py, then %s the orchestrator: Done. Check post %s." % (
                tool, pid))
    return (1 if err else 0), "\n".join(lines)


def _active_cli(explicit=None):
    pl = _platform(explicit)
    return "agy" if pl == "agy" else "claude"


def _launcher(explicit=None):
    """CL26 / R5: the runtime a launcher (review, part, clerk) starts a session with: read from
    PLATFORM_RULES['launcher'] for _platform(), never a binary that is absent."""
    pl = _platform(explicit)
    mode = _rule("launcher", pl)
    if mode == "create_session":
        return "web"
    have = lambda b: shutil.which(b) is not None  # noqa: E731
    if mode == "invoke_subagent":
        return "agy" if have("agy") else ("claude" if have("claude") else None)
    if mode == "claude_bg":
        return "claude" if have("claude") else ("agy" if have("agy") else None)
    if pl == "arena":
        return None
    pref = [explicit, os.environ.get("KIT_CLI"), (_kit_config().get("kit") or {}).get("cli")]
    for b in [str(x or "").strip().lower() for x in pref] + ["claude", "agy"]:
        if b in ("agy", "claude") and have(b):
            return b
    return None


NO_RUNTIME = ("NOT STARTED: no runtime to start a session here (not a Claude Code web session; neither `claude` nor "
              "`agy` on PATH)")


def review_sample(bars, seed=None):
    """The bars a step review reruns: one in five picked at random (at least one), plus every bar marked [visual].
    The part cannot know which, so cutting corners on any claim does not pay; the review stays a few thousand tokens."""
    import random
    bars = [str(b).strip() for b in _as_list(bars) if str(b).strip()]
    if seed is None and os.environ.get("KIT_SAMPLE_SEED"):
        seed = int(os.environ["KIT_SAMPLE_SEED"])
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    visual = [b for b in bars if "[visual]" in b.lower()]
    rest = [b for b in bars if b not in visual]
    n = max(1, (len(rest) + 4) // 5) if rest else 0
    picked = set(rng.sample(rest, n)) if rest else set()
    return [b for b in bars if b in picked or b in visual]


def review_brief(p, seed=None):
    """What a step review rechecks, written into its prompt: first whether it does what he meant (his intent and its
    cases, CL76), then his words (`asked`) and the sampled bars."""
    lines = []
    it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
    cases = [c for c in _as_list(it.get("cases")) if isinstance(c, dict) and c.get("id")]
    lines.append("Ask FIRST, before any rerun of the tests: does it do what he meant? Try these cases as he would, the [outside] "
                 "ones first, and one of your own that nothing below names; a miss is `redirect` whatever the tests say.")
    if it.get("goal"):
        lines.append("- his goal: %s" % str(it["goal"]).strip())
    lines += ["- %s%s: %s%s" % (c["id"], " [outside]" if c.get("outside") else "", str(c.get("text") or "").strip(),
                                (" (not covered: %s)" % c["not_covered"]) if c.get("not_covered") else
                                (" (manual, do it by hand: %s)" % c["manual"]) if c.get("manual") else "") for c in cases]
    if cases:
        lines.append("- a case counts as tested only when a test named for it (test_I1_..., test_stress_I1_...) ran in the "
                     "post's check and passed, and a stress test failed under breaks (CL80; done checked that): read those "
                     "tests and judge whether they test what he meant; a `manual` case you perform yourself")
    if it.get("real"):
        lines.append("- real data: %s" % str(it["real"]).strip())
    if not cases:
        lines.append("- (no intent written on the post: judge it against his words and the task's purpose, not its tests)")
    asked = [a for a in _as_list(p.get("asked")) if isinstance(a, dict)]
    if asked:
        lines.append("His words that started this step (judge the work against them, not against the post's summary):")
        lines += ['- "%s" (comment %s)' % (str(a.get("quote") or "").strip(), a.get("id")) for a in asked]
    picked = review_sample(p.get("bars"), seed=seed)
    if picked:
        lines.append("Recheck these claims (a random sample: one bar in five, and every [visual] one); rerun, do not reread:")
        lines += ["- recheck: %s" % b for b in picked]
    if str(p.get("shot") or "").strip():
        lines.append("Visual: run `python3 -I .kit/kit.py pair %s`, look at the two pictures blind, answer with "
                     "`--answer A|B`, and say what you saw." % (p.get("_id") or "<post>"))
    return "\n" + "\n".join(lines) if lines else ""


def _review_branch(name, rel, text, bases):
    """A branch of origin holding one more file on top of the first base that is here, made without touching the working
    tree, the index or any branch. Its name, or "" when origin did not take it."""
    base = next((b for b in bases if b and _git_run("rev-parse", "-q", "--verify", b + "^{commit}").returncode == 0), "")
    if not base:
        return ""
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(d, "i"))
        run = lambda *a, **k: subprocess.run(["git", "-C", ROOT, "-c", "user.name=board kit", "-c", "user.email=kit@localhost"] + list(a),   # noqa: E731
                                             capture_output=True, text=True, timeout=180, env=env, **k)
        blob = run("hash-object", "-w", "--stdin", input=text).stdout.strip()
        if not blob or run("read-tree", base).returncode or run("update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, rel)).returncode:
            return ""
        c = run("commit-tree", run("write-tree").stdout.strip(), "-p", base, "-m", "review prompt").stdout.strip()
        old = run("ls-remote", "origin", "refs/heads/" + name).stdout.split()
        if old and c:                                        # a second review: on top of the first, never forced
            run("fetch", "-q", "origin", "refs/heads/" + name)
            c = run("commit-tree", c + "^{tree}", "-p", c, "-p", old[0], "-m", "review prompt").stdout.strip() or c
        return name if c and run("push", "-q", "origin", "%s:refs/heads/%s" % (c, name)).returncode == 0 else ""


def review(pid=None, train=None, dry_run=False, force=False, db_path=None, cli=None):
    """Write a review prompt and start it as a background session (Claude Code CLI or agy): a step review
    (pid) or a whole-train review (train). Idempotent: a review already started is not started again."""
    c = _kit_config()
    k = c.get("kit") or {}
    pl = _platform(cli)
    slug = _slug(c.get("project") or "project")
    if train and not pid:   # the owner, 2026-12-04: milestone reviews are the only reviews; no train cross-review
        return 1, ("NOT STARTED: no train cross-review (the owner, 2026-12-04: the milestone review is the only review); "
                   "train %s" % train)
    if train and not pid:
        posts, _ = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=db_path)
        steps = sorted([(str(p.get("created_at") or ""), i) for i, p in posts.items()
                        if not p.get("removed") and _slug(p.get("train") or "").replace("p-", "", 1) == _slug(train).replace("p-", "", 1)])
        done_n = sum(1 for _, i in steps if str(posts[i].get("status") or "") == "complete" or posts[i].get("column") == "done")
        pid = steps[-1][1] if steps else "_orchestrator"
        rid = "CR-train-%s-%d" % (_slug(train, 24), done_n)
        part, project = "the whole train", train
        scope = ("This is a CROSS REVIEW of the whole train `%s` (%d steps complete): read every step, then answer the three "
                 "questions for the train as a whole; your comment goes under its latest post `%s`." % (train, done_n, pid))
    else:
        p = _get_post(pid, db_path=db_path) or {}
        if not _step_needs_review(p, c):   # the owner, 2026-12-04: only a milestone step is reviewed, --force or not
            return 1, ("NOT STARTED: %s is not a milestone step: only milestone steps get a review (the owner, "
                       "2026-12-04)" % pid)
        if p.get("review") and not dry_run:   # one review per step: a redirect is fixed and landed, never re-reviewed
            return 1, ("NOT STARTED: %s was reviewed already (%s, %s): one review per step (the owner, 2026-12-04); "
                       "fix what it asked, test it, land" % (pid, p.get("review"), p.get("review_id") or "?"))
        rid = "CR-%s" % pid
        part, project = str(p.get("part") or pid), str(p.get("train") or "")
        scope = ("The step `%s` (part %s, train `%s`) is complete: review it AND the question its train serves, not only "
                 "this step." % (pid, part, project))
        scope = scope + review_brief(dict(p, _id=pid))
        if artifact_here():   # M11 (CR-m11) / R5: web review's first pull reads only the step's documents
            scope += (" The board, on the web: `python3 -I .kit/kit.py resume --role review --post %s` prints the one "
                      "filtered read to make first (CL91)." % pid)
        br = str((p.get("proof") or {}).get("branch") or p.get("branch") or "")
        if br and lands_after_review() and force and not dry_run:
            # CL71: a review started again reads the branch as it is now: that commit is what it lands (CL57's third review)
            _git_run("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (br, br), timeout=300)
            tip = _git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br).stdout.strip()
            if tip and tip != p.get("review_commit") and _board_write("update", "posts", pid, {"review_commit": tip}):
                p = dict(p, review_commit=tip)
        if br and lands_after_review():
            scope += (" Its work is on branch `%s`%s, not on the trunk: read and run it there (`git fetch origin %s && git worktree add "
                      "/tmp/review-%s origin/%s`)." % (br, (" at %s" % str(p["review_commit"])[:9]) if p.get("review_commit") else "", br, _slug(pid, 30), br))
    if force:
        # a second review of the same step is a new review: its own id and comment, the first one kept
        base, n = rid, 2
        while os.path.exists(os.path.join(ROOT, ".kit", "run", rid + ".md")):
            rid = "%s-%d" % (base, n)
            n += 1
    session = "%s-review-%s" % (slug, _slug(rid[3:], 30))
    # a dry run shows what an explicitly named CLI would run (nothing runs, so its binary need not be here)
    run = cli if (dry_run and cli in ("agy", "claude")) else _launcher(cli)
    # the guide of the runtime that runs the review (PLATFORM_RULES['consultant_template'])
    tpl_pl = run if run in ("agy", "claude") else pl
    cands = tuple(os.path.join(ROOT, ".kit", rel) for rel in _rule("consultant_template", tpl_pl))
    tpl, tpl_path = None, cands[0]
    for cand in cands:
        if os.path.isfile(cand):
            tpl_path = cand
            with open(cand, encoding="utf-8") as fh:
                tpl = fh.read()
            break
    if tpl is None:
        return 1, "no %s (reinstall the kit)" % tpl_path
    orch_doc = _get_post("_orchestrator", db_path=db_path) or {}
    # CL49: the review reports to the orchestrator that launched it (this session), unless another claims the step
    launcher = orchestrator_here()
    orch_id = launcher.get("orchestrator") or step_owner(_get_post(pid, db_path=db_path) if pid else {},
                                                         {"_orchestrator": orch_doc}, review=True)["address"] or ("%s-orchestrator" % slug)
    if launcher.get("orchestrator_name") and launcher["orchestrator_name"] != orch_id:
        orch_id = "%s (session name `%s`, device `%s`)" % (orch_id, launcher["orchestrator_name"], launcher["orchestrator_device"])
    for key, val in (("<SCOPE>", scope), ("<SESSION>", session), ("<REVIEW_ID>", rid), ("<POST_ID>", pid),
                     ("<PART>", part), ("<PROJECT_ID>", project or "(none)"), ("<ORCH_ID>", orch_id)):
        tpl = tpl.replace(key, val)
    run_dir = os.path.join(ROOT, ".kit", "run")
    out = os.path.join(run_dir, rid + ".md")
    if os.path.exists(out) and not force and not dry_run:
        return 0, "review %s already started (prompt %s); --force to start it again" % (rid, os.path.relpath(out, ROOT))
    text = "Your prompt is %s: read it and do it." % os.path.relpath(out, ROOT)
    # CL26: `run` is the runtime this runs in, never kit.cli's binary when it is absent
    if run == "web":
        # .kit/run is not in git: a cloud session never had this prompt (no web review ever read one). It goes on a branch
        # of its own, on top of the work it reviews.
        rel, rev = "docs/prompts/%s.md" % rid, ""
        if not dry_run:
            rev = _review_branch("review-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", pid if pid and not train else rid)[:60], rel, tpl,
                                 [str((_get_post(pid, db_path=db_path) or {}).get("review_commit") or ""), "HEAD"])
            if not rev and not os.environ.get("KIT_NO_LAUNCH"):
                return 1, ("review %s NOT STARTED: its prompt could not be pushed to a branch of origin, and a web session reads only what "
                           "is there (push access?): `kit.py review %s --force` again" % (rid, pid or "--train %s" % train))
            text = "Your prompt is %s: read it and do it." % rel
        call = {"title": "Review %s" % rid, "source_url": _github_url(),
                "source_revision": rev or _git_run("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main",
                "prompt": text, "tags": ["review"]}      # CL30: the guard checks a tagged launch's prompt
        start = ("review %s NOT STARTED by the kit (a web session cannot start one): prompt %s written; start it "
                 "now with the claude-code-remote `create_session` tool: %s then `python3 -I .kit/kit.py review %s --session-id <its id>`"
                 % (rid, os.path.relpath(out, ROOT), json.dumps(call, ensure_ascii=False),
                    ("--train %s" % train) if train else pid))   # a train review is recorded on its train, never a step's post
    elif run == "agy":
        cmd = ["agy"] + _agy_mode_args(k) + ["-p", text]
    elif run is None:
        start = None
    else:
        mode = permission_mode(k)
        model = ((k.get("claude_cli_roles") or {}).get("consultant") or {}).get("model") or "opus"
        cmd = ["claude", "--bg", "-n", session, "--permission-mode", mode]
        if model != "inherit":
            cmd += ["--model", model]
        cmd.append(text)
    if dry_run:
        how = " ".join(cmd) if run in ("agy", "claude") else ("create_session (web)" if run == "web" else NO_RUNTIME)
        return 0, "would write %s and run: %s\n\n%s" % (os.path.relpath(out, ROOT), how, tpl)
    os.makedirs(run_dir, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(tpl)
    if os.environ.get("KIT_NO_LAUNCH"):
        return 0, "review %s prompt written (KIT_NO_LAUNCH: not started)" % rid
    if launcher and pid and not pid.startswith("_"):     # CL49: who this review reports to, on the step's post
        _board_write("update", "posts", pid, {"review_orchestrator": launcher["orchestrator"],
                                              "review_orchestrator_name": launcher["orchestrator_name"],
                                              "review_orchestrator_device": launcher["orchestrator_device"]})
    if run == "web":
        return 0, start
    if run is None:
        return 1, "review %s %s. Its prompt is %s: start it by hand." % (rid, NO_RUNTIME, os.path.relpath(out, ROOT))
    try:
        subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True,
                         env=dict({kk: vv for kk, vv in os.environ.items() if kk != "CLAUDE_CODE_TASK_LIST_ID"}, KIT_ROLE="review"))
    except OSError as e:
        return 1, "review %s NOT STARTED: %s could not run (%s). Its prompt is %s." % (rid, cmd[0], e,
                                                                                        os.path.relpath(out, ROOT))
    return 0, "review %s started (%s)" % (rid, "agy -p" if run == "agy" else ("session " + session))


# ---------------------------------------------------------------- steps: the train is the task list (any CLI)
def _now_z():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_train(t):
    t = str(t or "").strip().lower()
    return t[2:] if t.startswith("p-") else t


def _board_write(cmd, coll, doc_id, data, env=None):
    cli = os.path.join(ROOT, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return False
    try:
        r = subprocess.run([sys.executable, "-I", cli, cmd, coll, doc_id, "--data", json.dumps(data, ensure_ascii=False)],
                           capture_output=True, text=True, timeout=20, cwd=ROOT, env=dict(os.environ, **(env or {})))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _all_posts(db_path=None):
    posts, _ = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=db_path)
    if not posts and not db_path and os.path.isfile(os.path.join(ROOT, ".kit", "config.json")):
        try:                                      # a part's worktree (or empty local DB): the board server holds it
            r = _board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "db/posts?limit=5000", token=_resolve_board_token(None))
            posts = {d["id"]: d.get("data") or {} for d in r.get("docs") or []}
        except Exception as e:  # noqa: BLE001 - kept, never swallowed: resume --role part stops on it
            # CL16: no board server here (a fresh clone, another computer): the board's git copy, if there is one
            posts, _ = _load_board_docs(mirror_dir(argparse.Namespace(mirror=None)))
            if not posts:
                BOARD_ERRORS.append("the board server refused or failed: %s" % e)
    return posts


def _all_comments(db_path=None):
    """The board's comments: the local copy, else (a part's worktree, an empty local DB) the board server, as
    `_all_posts` reads posts."""
    _, comments = _load_board_docs(os.path.join(ROOT, "board-mirror-missing"), db_path=db_path)
    if not comments and not db_path and os.path.isfile(os.path.join(ROOT, ".kit", "config.json")):
        try:
            r = _board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")),
                               "db/comments?limit=5000", token=_resolve_board_token(None))
            comments = {d["id"]: d.get("data") or {} for d in r.get("docs") or []}
        except Exception as e:  # noqa: BLE001
            BOARD_ERRORS.append("the board server refused or failed: %s" % e)
    return comments


def _kit_cards_mod():
    """kit_cards (.kit/kit_cards.py, kit/board/kit_cards.py in the kit's own repo); None if missing."""
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "kit_cards.py"), os.path.join(here, "..", "kit", "board", "kit_cards.py")):
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location("kit_cards_cmd", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.ROOT = ROOT
            return mod
    return None


def cards(db_path=None, url=None, token=None, now=None):
    """`kit.py cards`: "Where we are" (_dashboard) and its trains (_trains) as the posts say now, and the sessions to
    archive, in one line. A script, not an agent: the local board server already rebuilds both cards at each write, so
    this writes only a card that differs (a board the server did not build, a copy); the list of posts never reaches
    the caller's context. (Was the kit-cards subagent on agy and the CLI: a model run at each launch and Done.)"""
    kc = _kit_cards_mod()
    if kc is None:
        return 2, "cards: FAILED no kit_cards.py here: reinstall the kit"
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    posts = _all_posts(db_path)
    real = {k: v for k, v in posts.items() if isinstance(v, dict) and not k.startswith("_")}
    dash = kc.build(now, board=dict(real))
    trains = kc.build_trains(dict(real), dash["rows"], now)
    for r in dash["rows"]:                       # same rule as kit_cards.main: a row whose train runs, runs
        if r["state"] in ("ready", "idle") and any(x["state"] == "running" for x in trains["rows"] if x["parent"] == r["train"]):
            r["state"] = "running"
    wrote = []
    for did, doc in (("_dashboard", dash), ("_trains", trains)):
        if (posts.get(did) or {}).get("rows") == doc.get("rows"):
            continue
        try:
            _board_request(_resolve_board_url(url or _kit_config().get("board_url")), "db/posts/" + did, {"data": doc},
                           token=token or _resolve_board_token(None), method="PUT")
            wrote.append(did)
        except Exception as e:  # noqa: BLE001
            return 1, "cards: FAILED writing %s: %s" % (did, e)
    try:
        done = set(open(os.path.join(ROOT, ".kit", "archived.txt"), encoding="utf-8").read().split())
    except OSError:
        done = set()
    todo = []
    for p in real.values():                      # any platform's session id (agy's are not session_*)
        sid = str(p.get("session_id") or "")
        if p.get("column") == "done" and sid and not sid.startswith("pending") and sid not in done and sid not in todo:
            todo.append(sid)
    return 0, "cards: %d rows, trains %d (%s); to archive: %s" % (
        len(dash["rows"]), len(trains["rows"]), ("rewrote " + ", ".join(wrote)) if wrote else "already current",
        " ".join(todo) if todo else "none")


def _device():
    """.kit/device.py (scripts/device.py in the kit's own repo): the device's session cap (CL15); None if missing."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "device.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("kit_device", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:  # a broken probe never blocks the kit
        return None
    mod.AGENTS = _claude_agents
    return mod


def device_line(survey=None):
    d = _device()
    if d is None:
        return None
    try:
        return d.summary(survey or d.survey())
    except Exception as e:
        return "Device: could not measure (%s)." % e


def permission_mode(k=None):
    """The permission mode the kit starts a Claude Code session in. `best` (the default): every check off
    (bypassPermissions) once the owner has accepted that mode himself (Claude Code records it in his settings as
    skipDangerousModePermissionPrompt; the kit never writes it), else auto. The kit's guard hooks and deny rules still apply in
    bypassPermissions (Claude Code's docs). Claude Code refuses it as root; Claude Code on the web ignores it."""
    k = k if k is not None else (_kit_config().get("kit") or {})
    m = str(os.environ.get("KIT_CLAUDE_PERMISSION_MODE") or k.get("claude_permission_mode") or "best").strip()
    if m != "best":
        return m.rstrip("!")                   # "auto!": auto, kept by --update
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return "auto"
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        with open(os.path.join(base, "settings.json"), encoding="utf-8") as fh:
            ok = json.load(fh).get("skipDangerousModePermissionPrompt") is True
    except (OSError, ValueError, AttributeError):
        ok = False
    return "bypassPermissions" if ok else "auto"


def _agy_mode_args(k=None):
    """CLI mode flags when launching agy (reviews, etc.): honors KIT_AGY_MODE / kit.agy_mode, and falls back to
    --dangerously-skip-permissions under full_auto (or best) when the cached probe says --mode auto is unavailable."""
    k = k if k is not None else (_kit_config().get("kit") or {})
    want = str(os.environ.get("KIT_AGY_MODE") or k.get("agy_mode") or "auto").strip()
    if want in ("skip-permissions", "bypass", "dangerously-skip-permissions"):
        return ["--dangerously-skip-permissions"]
    if want == "accept-edits":
        return ["--mode", "accept-edits"]
    if want in ("interactive", "default"):
        return []
    autonomy = str(((k.get("autonomy") or {}).get("level") or "")).strip()
    if want == "best" or autonomy == "full_auto":
        cache = os.environ.get("KIT_AGY_MODE_CACHE") or os.path.join(
            os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"),
            "board-kit", "agy-mode-auto")
        try:
            with open(cache, encoding="utf-8") as fh:
                if json.load(fh).get("state") == "unavailable":
                    return ["--dangerously-skip-permissions"]
        except (OSError, ValueError, AttributeError):
            pass
    return ["--mode", "auto"]


def part_list(pid):
    return "%s-%s" % (_slug(_kit_config().get("project") or "project"), _slug(pid, 60))


# CL77: a part's start message names one command and no file: resume prints the task (the file in git is a subset of
# it), so a part that opened the file it was pointed to read its task twice. The old form ("Your prompt is
# docs/prompts/<post>.md: ...") is still read by the hooks (PART_LAUNCH), for sessions launched before.
PART_LAUNCH = re.compile(r"^\s*Your prompt is (?:[`\"']?(?:\S*/)?docs/prompts/(?P<file>[\w.-]+)\.md\b|printed by "
                         r"`python3 -I \.kit/kit\.py resume --role part --post (?P<post>[\w.-]+)`)")


def _launch_text(rel):
    """A part's start message: one command, which prints its task and how a part works here (`rel`: its post id, or
    docs/prompts/<post>.md, whose name is the post id). Never the file's path (CL77)."""
    pid = os.path.basename(rel)[:-3] if str(rel).endswith(".md") else str(rel)
    return "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it and do it." % pid


def launch_post(text):
    """The post a part's start message names (either form, PART_LAUNCH), or None."""
    m = PART_LAUNCH.match(str(text or ""))
    return (m.group("file") or m.group("post")) if m else None


def _part_template(cli=None):
    """This platform's part prompt (PLATFORM_RULES['part_template']): its text, or None."""
    kit_dir = os.path.join(ROOT, ".kit")
    for rel in _rule("part_template", cli):
        cand = os.path.join(kit_dir, rel)
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8") as fh:
                return fh.read()
    return None


HOW_HEAD = "## How you work"


def _fill_part(tpl, pid, doc):
    c = _kit_config()
    orch_doc = _get_post("_orchestrator") or {}
    sources = _as_list(doc.get("sources"))
    src = ("\n".join("- comment `%s`: read it with `python3 -I .kit/board_cli.py get comments %s --out-dir /tmp/src`" % (x, x)
                      for x in sources) if sources else
           "(none named: the task is the orchestrator's; ask under your post if it is unclear)")
    # a source is the owner's comment or a review's (a redirect becomes a step that answers it)
    vals = {"<PART>": str(doc.get("part") or pid), "<TITLE>": str(doc.get("title") or pid), "<TRAIN>": str(doc.get("train") or ""), "<POST_ID>": pid,
            "<AFTER>": (", after `%s`" % doc["parent"]) if doc.get("parent") else "",
            "<TASK>": str(doc.get("task") or doc.get("body") or "").strip() or str(doc.get("title") or pid), "<SOURCES>": src,
            "<ORCH_ID>": step_owner(doc, {"_orchestrator": orch_doc})["address"] or "<orchestrator conversationId>",
            # CL38: the session_id a part writes is its real session (a web part: `session_<id>`), worked out by the
            # part's own shell at turn 1; the `<project>-<part>` name only where no session id exists (O54/O55)
            "<SESSION>": "'\"$(python3 -I .kit/kit.py whoami %s-%s)\"'" % (_slug(c.get("project") or "project"), _slug(str(doc.get("part") or pid), 24))}
    for kk, vv in vals.items():
        tpl = tpl.replace(kk, vv)
    return tpl


def part_prompt(pid, p, cli=None):
    """What a part starts from: its task (docs/prompts/<pid>.md, in git) and how a part works on this platform (the kit's, never
    copied into the file). A file from before 2026-11-25 holds both."""
    rel = "docs/prompts/%s.md" % pid
    path, tpl = os.path.join(ROOT, rel), _part_template(cli)
    task = ""
    if str(p.get("task") or "").strip():       # CL54: the post is where the task is written; the file is its copy
        task = (_render_step_prompt(pid, p, cli=cli, path=path if os.path.isfile(path) else None) or "").strip()
        task = re.sub(r"(?m)^Run `python3 -I \.kit/kit\.py resume --role part[^\n]*\n+", "", task)
    if task:
        pass
    elif os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            task = fh.read().strip()
        # the task in git, without the line that sends a reader of the file here
        task = re.sub(r"(?m)^Run `python3 -I \.kit/kit\.py resume --role part[^\n]*\n+", "", task)
    elif p.get("task"):
        task = "## The task\n%s" % str(p["task"]).strip()
    out = [task or "(`%s` is NOT in this clone and the post holds no task: fetch its branch)" % rel]
    if tpl and HOW_HEAD in tpl and HOW_HEAD not in task:
        out += ["", _fill_part(HOW_HEAD + tpl.split(HOW_HEAD, 1)[1], pid, p).strip()]
    return out


def _launch_line(part, rel, model=None, cli=None, post=None):
    c = _kit_config()
    k = c.get("kit") or {}
    lmode = _rule("launcher", cli)
    mode = permission_mode(k)
    name = "%s-%s" % (_slug(c.get("project") or "project"), _slug(part, 24))
    post = post or (os.path.basename(rel)[:-3] if rel and rel.endswith(".md") else None)
    if lmode == "invoke_subagent":
        agy_model = str(model or ((k.get("roles") or {}).get("part") or {}).get("model") or "inherit")
        if post:   # CL13 / A2: one launch command writes the post, Trains row, runner=agy, branch and prints invoke_subagent
            return "python3 -I .kit/kit.py launch %s%s" % (post, (" --model %s" % agy_model) if agy_model != "inherit" else "")
        return ('invoke_subagent(TypeName="self", Role="Part: %s", Model="%s", Workspace="share", '
                'Prompt="%s")') % (part, agy_model, _launch_text(rel))
    if lmode == "self":
        return ("`python3 -I .kit/kit.py step prompt %s` (the prompt from its post, committed), then work on a branch of its own "
                "from %s (`python3 -I .kit/kit.py resume --role part --post %s`)" % (post or part, rel, post or part))
    model = str(model or ((k.get("claude_cli_roles") or {}).get("part") or {}).get("model") or "inherit")
    if post:   # CL13: one launch command writes the post and the Trains row, then starts the part (CLI or web)
        return "python3 -I .kit/kit.py launch %s%s" % (post, (" --model %s" % model) if model != "inherit" else "")
    gate = "python3 -I .kit/device.py --gate && " if (_rule("device_cap_gate", cli) and _device() is not None) else ""
    return "%sCLAUDE_CODE_TASK_LIST_ID= KIT_ROLE=part claude --bg -n %s -w %s --permission-mode %s%s \"%s\"" % (
        gate, name, _slug(part, 24), mode, (" --model %s" % model) if model != "inherit" else "", _launch_text(rel).replace("`", "\\`"))


def _render_step_prompt(pid, doc, cli=None, path=None):
    """CL54: the prompt a step's post makes, as text (None: no part template here). The task is written once, on the
    post; this file is generated from it at launch, never edited by hand. Its "What this does differently" is the
    post's `differs`, else the one an older file holds (`path`)."""
    tpl = _part_template(cli)
    if tpl is None:
        return None
    head, sep, _ = tpl.partition(HOW_HEAD)
    if sep:
        first, _, rest = head.partition("\n")
        head = ("%s\n\nRun `python3 -I .kit/kit.py resume --role part --post <POST_ID>`: it prints this and how a part works here. "
                "If it fails or prints STOP, do not start: do what it says.\n%s" % (first, rest))
    text = _fill_part(head.rstrip() + "\n", pid, dict(doc, sources=_as_list(doc.get("sources"))))
    where = step_where(doc)
    if where and "\n## The task" in text:
        text = text.replace("\n## The task", "\n## Where to work\n%s\n\n## The task" % where, 1)
    differs = str(doc.get("differs") or "").strip() or (_differs_of({}, path) if path else "")
    if differs:
        text = text.rstrip() + "\n\n" + CIRCLE_HEAD + "\n" + differs + "\n"
    return text


def step_branch(post):
    """CL87: the one branch a step works on: its own (`branch`, which launch and resume's first line use), else the
    branch it was planned from (`work_branch`). A plan made on the orchestrator's `orch-...` branch printed that branch
    under Where to work while resume's first line said to merge origin/<the step's branch>."""
    return str(post.get("branch") or "").strip() or str(post.get("work_branch") or "").strip()


def step_commits(ref, n=6):
    """CL87: (count, [the newest n "<sha> <subject>"]) of `ref`'s commits not on the trunk, read once against the same
    trunk ref (origin/<trunk> when the clone has it). A web clone has no local `main`: `main..ref` failed, read as 0,
    and resume said "no commits ahead of trunk" under the list of them."""
    tref = _trunk_ref()
    base = ["^" + tref] if _git_ok("rev-parse", "-q", "--verify", tref + "^{commit}") else []
    count = _git_run("rev-list", "--count", ref, *base, timeout=10).stdout.strip()
    log = _git_run("log", "--format=%h %s", "-%d" % n, ref, *base).stdout.strip().splitlines()
    return (int(count) if count.isdigit() else len(log)), log


def step_where(post):
    """CL54: where a step works, said first: its repo and branch, with the clone command ('' : the post names no branch).
    R1 and R2 said "clone the repo" with no branch; a session started by hand found the right one only by luck."""
    br = step_branch(post)
    if not br:
        return ""
    repo = str(post.get("repo") or "").strip()
    url = repo if repo.startswith("http") else ("https://github.com/%s" % repo if repo else "")
    if not url:
        return "Branch `%s` of this repo: `git fetch origin %s && git checkout %s`." % (br, br, br)
    name = url.rstrip("/").split("/")[-1].replace(".git", "")
    return ("Repo %s, branch `%s`: `git clone -b %s %s && cd %s` (already cloned: `git fetch origin %s && git checkout %s`)."
            % (url.replace("https://github.com/", ""), br, br, url, name, br, br))


def _write_step_prompt(pid, doc, sources, cli=None):
    """docs/prompts/<pid>.md written from the post (the step's task and his words); how a part works is the kit's
    (part_prompt prints it). Never overwrites one that exists: a launch regenerates it (sync_step_prompt)."""
    rel = "docs/prompts/%s.md" % pid
    path = os.path.join(ROOT, rel)
    if os.path.exists(path):
        return rel, False
    text = _render_step_prompt(pid, dict(doc, sources=list(sources)), cli=cli)
    if text is None:
        return None, False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return rel, True


def _prompt_task(text):
    """The `## The task` section of a prompt, its spaces folded (None: the text has none)."""
    m = re.search(r"(?ms)^## The task[ \t]*\n(.*?)(?=^## |\Z)", text or "")
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def post_task(post, pid=None):
    """CL54: a step's task as its post holds it (the one place it is written)."""
    return str(post.get("task") or post.get("body") or "").strip() or str(post.get("title") or pid or "")


def prompt_drift(pid, post, root=None):
    """CL54: None, or how docs/prompts/<pid>.md differs from its post's task: edited by hand, or the post changed and
    no launch has regenerated it yet."""
    rel = "docs/prompts/%s.md" % pid
    try:
        with open(os.path.join(root or ROOT, rel), encoding="utf-8") as fh:
            have = _prompt_task(fh.read())
    except OSError:
        return None
    want = re.sub(r"\s+", " ", post_task(post, pid)).strip()
    if have is None or not want or have == want:
        return None
    return "%s says a task its post %s does not (%s); a prompt is generated from its post at launch, never edited by hand: " \
           "put the task on the post (or launch again to regenerate the file)" % (rel, pid, _short(have, 80))


def sync_step_prompt(pid, post, cli=None, commit=True):
    """CL54: docs/prompts/<pid>.md generated from the post as it is now, and committed (that path only) when it is new
    or differs: the record of what each part was told stays in git, each version its own commit. Returns {rel, written,
    commit, regenerated} or {rel, error}."""
    rel = "docs/prompts/%s.md" % pid
    path = os.path.join(ROOT, rel)
    res = {"rel": rel, "written": False, "commit": None, "regenerated": False}
    if os.path.isfile(path) and not str(post.get("task") or "").strip():
        return res        # a post from before CL54 that holds no task: its file is the task, kept as it is
    text = _render_step_prompt(pid, post, cli=cli, path=path if os.path.isfile(path) else None)
    if text is None:
        return res if os.path.isfile(path) else dict(res, error="no part template here to generate %s from (reinstall the kit)" % rel)
    cur = _read_text(path) if os.path.isfile(path) else None
    if cur != text:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        res.update(written=True, regenerated=cur is not None)
    if not commit:
        return res
    tracked = _git_run("ls-files", "--error-unmatch", rel).returncode == 0
    if tracked and _git_run("diff", "--quiet", "HEAD", "--", rel).returncode == 0:
        return res
    _git_run("add", "--", rel)
    msg = "prompt(%s): %s from post %s" % (str(post.get("part") or pid), "regenerated, the post changed" if tracked else "generated", pid)
    r = _git_run("commit", "-q", "--no-verify", "-m", msg, "--", rel)
    if r.returncode != 0:
        return dict(res, error="could not commit %s: %s" % (rel, (r.stderr or r.stdout).strip()[:300]))
    res["commit"] = _git_run("rev-parse", "--short", "HEAD").stdout.strip()
    res["regenerated"] = tracked
    return res


def _step_board(train, posts, board=None):
    """CL25: the attached board a step goes on, as (id, its posts), or (None, None) for this repo's own board.
    `board` names it (`step new --board <id>`); else a train this board has no post of, found on exactly one attached
    board (Harmonize's orchestrator plans the kit's `cli` train, which lives under repos/board/ in the Artifact)."""
    own = any(_norm_train(p.get("train")) == _norm_train(train) for k, p in posts.items()
              if not k.startswith("_") and isinstance(p, dict))
    if not board and own:
        return None, None
    try:
        shown, _ = _attached_boards()
    except Exception:  # an unreadable attached board never blocks a step on this one
        shown = []
    if board:
        rid = _repo_id(board)
        b = next((x for x in shown if x["id"] == rid), None)
        return rid, dict((b or {}).get("posts") or {})
    hits = [b for b in shown if any(_norm_train((p or {}).get("train")) == _norm_train(train)
                                    for p in (b.get("posts") or {}).values() if isinstance(p, dict))]
    return (hits[0]["id"], dict(hits[0]["posts"])) if len(hits) == 1 else (None, None)


# measured: 2026-12-04, trains on the board hold p50 4, p90 20 steps; 5 of 23 hold more than 12 (cli 46, green-main
# 39, memory 20, board-data 20; measure_limits.py trains), the ones the owner called several goals (2026-11-26)
TRAIN_MAX_STEPS = 12     # a train is one goal: past this many steps it is several (the owner, 2026-11-26: `cli` held 46)
# measured: 2026-12-04, trains on the board run p50 3.2, p90 11.6 days; 7 of 15 longer than 4 (measure_limits.py trains): the notice
# goes to the long half, with its open steps
TRAIN_MAX_DAYS = 4       # a train open longer than this, with steps still open, says so to the orchestrator
# measured: 2026-12-04, a step branch's longest quiet stretch is 4.1 h, p90 0.41 h (197 checkpoint gaps in git; measure_limits.py
# step_quiet): 24 h never calls a working part gone
STALE_STEP_HOURS = 24    # a step "in progress" with no change for this long: its session is likely gone


def train_record(posts, train):
    """The train's own record, `_train-<id>`: {goal, status open|closed, why}; None for a train started before records."""
    r = posts.get("_train-" + _norm_train(train))
    return r if isinstance(r, dict) else None


def trains_new(train, goal, db_path=None):
    """`kit.py trains new <id> --goal "..."`: a train is one goal, said in one sentence, that it can finish."""
    t = _norm_train(train)
    if not t or not str(goal or "").strip():
        return {"error": "a train needs an id and a goal (--goal \"what is true when it is finished\")"}
    posts = _all_posts(db_path)
    if not posts and BOARD_ERRORS:
        return {"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}
    if train_record(posts, t):
        return {"error": "train %s exists: %s" % (t, train_record(posts, t).get("goal"))}
    doc = {"title": "Train %s" % t, "kind": "train", "train": t, "goal": str(goal).strip(), "status": "open",
           "column": "info", "from": "orchestrator", "created_at": _now_z()}
    if not _board_write("set", "posts", "_train-" + t, doc):
        return {"error": "the board did not take train %s (is the board server running?)" % t}
    return {"train": t, "goal": doc["goal"], "ok": True}


def trains_close(train, why="", db_path=None):
    """`kit.py trains close <id> --why "..."`: no new step goes on it; its open steps stay where they are."""
    t = _norm_train(train)
    posts = _all_posts(db_path)
    if not posts and BOARD_ERRORS:
        return {"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}
    rec = dict(train_record(posts, t) or {"title": "Train %s" % t, "kind": "train", "train": t, "goal": "",
                                          "column": "info", "created_at": _now_z()})
    rec.update({"status": "closed", "why_closed": str(why or ""), "closed_at": _now_z()})
    if not _board_write("set", "posts", "_train-" + t, rec):
        return {"error": "the board did not take the close of train %s" % t}
    still = [q.get("part") or pid for pid, q in train_steps(posts, t) if _step_open(q)]
    return {"train": t, "ok": True, "closed": True, "open_steps_kept": still}


def _step_open(q):
    st = str(q.get("status") or "").lower()
    return not (st.startswith("complete") or st in _CLOSED or st == "removed" or str(q.get("column") or "") == "done"
                or st.startswith("checked"))


def train_check(posts, train):
    """Why a new step may not go on this train ("" when it may): closed, or already as long as a train gets."""
    t = _norm_train(train)
    rec = train_record(posts, t)
    if rec and str(rec.get("status")) == "closed":
        return "train %s is closed (%s): start a train for this goal with `kit.py trains new <id> --goal \"...\"`" % (
            t, rec.get("why_closed") or "its goal is met")
    steps = train_steps(posts, t)
    if not steps and not rec:
        return ("train %s does not exist yet: start it with `kit.py trains new %s --goal \"what is true when it is "
                "finished\"`, then this step" % (t, t))
    if len(steps) >= TRAIN_MAX_STEPS:
        return ("train %s has %d steps (a train is one goal, at most %d): close it (`kit.py trains close %s`) and start "
                "one for this step's goal" % (t, len(steps), TRAIN_MAX_STEPS, t))
    return ""


def _age_h(ts, now):
    try:
        a = datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"); b = datetime.strptime(str(now)[:19], "%Y-%m-%dT%H:%M:%S")
        return (b - a).total_seconds() / 3600
    except ValueError:
        return None


def train_close_reason(posts, train, now=None):
    """LR1: why a train closes by itself ("" when it stays open): its goal is met, every step done and no review due.
    A train that still has an open step never closes by itself, whatever its size or age (the owner, 2026-12-04: closing
    12 of 16, board-data with 2 steps open, was a gap): `train_lines` names it, the orchestrator decides."""
    t = _norm_train(train)
    rec = train_record(posts, t)
    if rec and str(rec.get("status")) == "closed":
        return ""
    steps = train_steps(posts, t)
    if not steps or [q for _, q in steps if _step_open(q) or review_due(q) or review_unjudged(q)]:
        return ""
    return "goal met: its %d step%s done" % (len(steps), "" if len(steps) == 1 else "s")


def review_unjudged(q):
    """LR1 (its review, CR-lr1): a step done but not judged yet: its review started with no verdict, or the verdict
    was redirect (the step is to be redone). Its train's goal is not met until the review says continue (or stop)."""
    verdict = str(q.get("review") or "").strip().lower()
    if verdict == "redirect":
        return True
    started = q.get("review_started") or q.get("review_id") or (verdict.startswith("cr-") and verdict)
    return bool(started) and verdict not in ("continue", "stop")


def train_size_reason(posts, train, now=None):
    """Why a train looks like several goals ("" when it does not): past TRAIN_MAX_STEPS, or open past TRAIN_MAX_DAYS
    with steps still open. Said in resume, never acted on by itself."""
    t = _norm_train(train)
    rec = train_record(posts, t)
    if rec and str(rec.get("status")) == "closed":
        return ""
    steps = train_steps(posts, t)
    opened = [q for _, q in steps if _step_open(q) or review_due(q)]
    if not opened:
        return ""
    first = min((str(q.get("created_at") or "") for _, q in steps if q.get("created_at")), default="")
    days = (_age_h(first, now or _now_z()) or 0) / 24 if first else 0
    why = []
    if len(steps) > TRAIN_MAX_STEPS:
        why.append("%d steps (at most %d)" % (len(steps), TRAIN_MAX_STEPS))
    if days > TRAIN_MAX_DAYS:
        why.append("open %.1f days (at most %d)" % (days, TRAIN_MAX_DAYS))
    return ("; ".join(why) + "; %d open" % len(opened)) if why else ""


def trains_autoclose(posts, now=None, write=None):
    """LR1: close each train whose goal is met (every step done), by itself, at the orchestrator's resume (the
    owner, 2026-12-04: 7 trains were flagged "close it" and no orchestrator closed one). `write(doc_id, record)` -> bool
    writes the record (default: the board, as `trains close`); `posts` is updated in place so this resume already sees
    the trains closed. A closed train is never written again (one write per train). Returns [(train, why, written)]."""
    if write is None:
        write = lambda doc_id, rec: _board_write("set", "posts", doc_id, rec)
    names = sorted({_norm_train(q.get("train")) for pid, q in posts.items() if isinstance(q, dict) and not pid.startswith("_")
                    and not q.get("removed") and str(q.get("train") or "").strip()})
    done = []
    for t in names:
        rec0 = train_record(posts, t) or {}
        if str(rec0.get("status")) == "closed" and rec0.get("closed_by") == "resume":
            # CR-lr1: a train the kit closed by itself opens again when one of its steps is open or unjudged again (a
            # review's redirect, a step put back): a train closed by hand stays closed
            back = [q.get("part") or i for i, q in train_steps(posts, t)
                    if _step_open(q) or review_due(q) or review_unjudged(q)]
            if back:
                rec = {k: v for k, v in rec0.items() if k not in ("why_closed", "closed_at", "closed_by")}
                rec.update({"status": "open", "reopened_at": now or _now_z(),
                            "why_reopened": "by itself: %s open or not judged" % ", ".join(map(str, back[:4]))})
                ok = bool(write("_train-" + t, rec))
                if ok:
                    posts["_train-" + t] = rec
                done.append((t, "reopened: " + rec["why_reopened"], ok))
            continue
        why = train_close_reason(posts, t, now=now)
        if not why:
            continue
        rec = dict(train_record(posts, t) or {"title": "Train %s" % t, "kind": "train", "train": t, "goal": "",
                                              "column": "info", "created_at": _now_z()})
        rec.update({"status": "closed", "why_closed": "by itself: " + why, "closed_at": now or _now_z(), "closed_by": "resume"})
        ok = bool(write("_train-" + t, rec))
        if ok:
            posts["_train-" + t] = rec
        done.append((t, why, ok))
    return done


def autoclose_lines(closed):
    """What resume says of the trains it closed: once, the resume that closed them."""
    if not closed:
        return []
    out = ["", "## Trains closed (or opened again) by themselves (a closed train's history leaves resume; `kit.py train <train>` still shows it)"]
    for t, why, ok in closed:
        out.append("- train `%s`: %s%s" % (t, why, "" if ok else
                                            " · NOT written (the board refused): `kit.py trains close %s --why \"%s\"`" % (t, why)))
    return out


def part_train_lines(posts, pid, p):
    """LR1: a part's train, from above: its goal, how many steps are done, and where their findings are, read when the
    part builds on one (the finished steps' text was 4.8 of 18.7 KB of M17's resume)."""
    tr = _norm_train(p.get("train") or "")
    if not tr:
        return []
    steps = train_steps(posts, tr)
    done = [q.get("part") or i for i, q in steps if i != pid and step_state(q) == "done"]
    rec = train_record(posts, tr) or {}
    out = ["", "## Your train %s (%d of %d done)" % (tr, len(done), len(steps))]
    if str(rec.get("goal") or "").strip():
        out.append("- goal: %s" % _short(rec.get("goal"), 200))
    if done:
        out.append("- what they found, when you build on one: `python3 -I .kit/kit.py train %s --zoom %s` (two lines a "
                   "step), `--sections <PART>` (its bars, check, scripts), `--full <PART>` (all of it); never redo one "
                   "(done: %s)" % (tr, p.get("part") or pid, ", ".join(map(str, done[-12:]))))
    return out


def jit_lines():
    """LR1: resume is the bird's-eye view; what an answer or an act needs is looked up then, from the board and git (the
    owner, 2026-12-04: orchestrator 3 relaunched CN1 and GT1 and started a review twice from post fields it never
    checked)."""
    return ["", "## Look it up just in time (resume is the overview; before you answer or act, read what it needs)",
            "- Before you answer the owner: `python3 -I .kit/kit.py search <his words>` (posts and comments), then the "
            "train of what he asks about: `python3 -I .kit/kit.py train <train> --zoom <part>`.",
            "- Before you launch, relaunch or review a step: check its post against git, `git fetch origin && git log "
            "--oneline %s --grep <PART>` (landed already?) and `kit.py search <PART> review` (a review started "
            "already?): never start again what git or the board shows started." % _trunk_ref()]


def autoclose_artifact_lines(closed, post=None):
    """LR1: on an Artifact board the records resume wrote are on the local copy only: the pinned write of each, so the
    page the owner reads shows them closed (K4). `post(pid)` -> (text, calls) is `artifact_post` (injected in tests)."""
    if not artifact_url():
        return []
    post = post or artifact_post
    out = []
    for t, _, ok in closed:
        if not ok:
            continue
        try:
            text, calls = post("_train-" + t)
        except Exception as e:  # noqa: BLE001 - said, never hidden
            out.append("- `_train-%s`: no write printed (%s): `python3 -I .kit/kit.py artifact post _train-%s`" % (t, e, t))
            continue
        got = [ln for ln in str(text).splitlines() if ln.startswith("- `ArtifactData`")]
        out += got
        if any('"action": "get"' in ln for ln in got):
            out.append("  then `python3 -I .kit/kit.py artifact post _train-%s`: it prints the write pinned to what it read" % t)
    return (["", "## Send the closed trains to the board page (each call as printed)"] + out) if out else []


def train_lines(posts, now=None):
    """For the orchestrator's resume: trains past their size or age (named, never closed by themselves: LR1), and steps
    "in progress" nobody has touched."""
    now = now or _now_z()
    age_h = lambda ts: _age_h(ts, now)
    names = sorted({_norm_train(q.get("train")) for pid, q in posts.items() if isinstance(q, dict) and not pid.startswith("_")
                    and str(q.get("train") or "").strip()})
    out, stale = [], []
    for t in names:
        why = train_size_reason(posts, t, now=now)
        if why:
            out.append("- train `%s`: %s: drop or finish its open steps (it then closes by itself), or close it "
                       "(`kit.py trains close %s --why ...`) and start one train per goal still open" % (t, why, t))
    for pid, q in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(q, dict) or "progress" not in str(q.get("status") or "").lower():
            continue
        h = age_h(q.get("updated_at") or q.get("started_at") or q.get("created_at"))
        if h is not None and h > STALE_STEP_HOURS:
            stale.append("- `%s` (%s): \"in progress\" with no change for %d h: is its session alive? If not: status "
                         "stalled (continue it from its branch) or complete (its work landed)" % (pid, q.get("part") or pid, h))
    res = []
    if out:
        res += ["", "## Trains that are several goals"] + out
    if stale:
        res += ["", "## Steps marked in progress that nobody is working on"] + stale
    return res


# measured: 2026-12-04, steps with pieces hold p50 4, p90 6 (113 steps on the board; measure_limits.py pieces); 4 hold more (CL44
# held 14 unrelated items, 2026-11-26)
SPLIT_MAX_PIECES = 6     # more pieces than this in one step: split it (the owner, 2026-11-26: CL44 held 14 unrelated items)
# signal: the step's own files decide: groups that share no file can run in parallel; past 2 groups the split is
# suggested, never forced
SPLIT_MAX_GROUPS = 2     # more separate groups of files than this: they can run as parallel steps


def split_groups(pieces):
    """The pieces in groups that share files ([[piece n, ...], ...]). A file most pieces name (a hub such as kit.py, when
    4+ pieces) joins nothing: different functions of one big file merge cleanly. A piece naming no file (run the tests, the
    live check) is the whole step's, not a group."""
    ps = [x for x in pieces or [] if isinstance(x, dict)]
    count = {}
    for x in ps:
        for fl in set(x.get("files") or []):
            count[fl] = count.get(fl, 0) + 1
    hub = {fl for fl, c in count.items() if len(ps) >= 4 and c * 2 > len(ps)}
    groups = []                                    # [(set of files, [n])]
    for x in ps:
        fs = set(x.get("files") or []) - hub
        if not fs:
            continue
        hit = [g for g in groups if g[0] & fs]
        merged = (set(fs), [x.get("n")])
        for g in hit:
            merged[0].update(g[0]); merged[1][:0] = g[1]
            groups.remove(g)
        groups.append(merged)
    return [sorted(n for n in g[1] if n is not None) for g in groups], hub


def split_check(pieces):
    """Why a step should be several steps ("" when it is fine): too many pieces, or pieces in separate groups of files
    that parallel parts could take side by side. The proposal names the groups."""
    ps = [x for x in pieces or [] if isinstance(x, dict)]
    if not ps:
        return ""
    groups, hub = split_groups(ps)
    if len(ps) <= SPLIT_MAX_PIECES and len(groups) <= SPLIT_MAX_GROUPS:
        return ""
    title = {x.get("n"): str(x.get("title") or "")[:50] for x in ps}
    files = {x.get("n"): set(x.get("files") or []) - hub for x in ps}
    rows = ["  - pieces %s: %s%s" % (", ".join(map(str, g)), "; ".join(title[n] for n in g[:3]) + ("; ..." if len(g) > 3 else ""),
                                     (" (%s)" % ", ".join(sorted(set().union(*[files[n] for n in g]))[:4])) if any(files[n] for n in g) else "")
            for g in groups]
    return ("%d pieces in %d separate groups of files (at most %d pieces and %d groups a step): one step per group, run "
            "side by side where memory allows%s:\n%s" % (len(ps), len(groups), SPLIT_MAX_PIECES, SPLIT_MAX_GROUPS,
                                                         (" (shared by most, ignored: %s)" % ", ".join(sorted(hub))) if hub else "",
                                                         "\n".join(rows)))


# ---------------------------------------------------------------- R6: the queue, re-ranked at each new step
# The owner, 2026-11-26: every new step is measured against every open step, for its place in the queue and for what can
# run beside it; never ordered by date. On 11-26 M5 to M8 (features) were launched while CL51 waited, and CL51's bug then
# overwrote 11 posts. Facts per pair: does one repair damage; does one wait on the other; do they share files or an area;
# is one a bug in what the other builds. Order: damage first, then what unblocks the most, then bugs before features, date
# only to break a tie. Two steps that share files or an area never run at the same time.
QUEUE_DAMAGE = re.compile(r"\b(overwr(?:o|i)te\w*|overwrit\w*|data (?:loss|lost|at risk)|(?:lost|loses?|losing|dropp?(?:ed|s)?) "
                          r"(?:data|posts?|comments?|work|rows?|cards?|answers?)|corrupt\w*|wiped?|wipes|erased?|erases|"
                          r"deleted? (?:posts?|comments?|data|rows?)|wrong data|damage[sd]?|"
                          r"(?:posts?|comments?|data|rows?|work|cards?|answers?) (?:were |was |are |is |got )?"
                          r"(?:lost|overwritten|wiped|erased|deleted|dropped))\b", re.I)
QUEUE_NOT = re.compile(r"\b(?:never|not|no|without|nor|cannot|can't|won't|doesn't|don't)\b(?:\s+\S+){0,2}\s*$", re.I)
QUEUE_BLOCKS_ALL = re.compile(r"\b(?:every|all|each)\s+(?:other\s+)?steps?\b[^.]{0,60}\bwait|\bnothing\s+(?:reaches|lands|merges|"
                              r"goes)\b[^.]{0,40}\buntil\b", re.I)
QUEUE_BUG = re.compile(r"\b(bug|bugs|fix|fixe[sd]|broken|regress\w*|crash\w*|wrong|wrongly|leaks?)\b", re.I)
QUEUE_PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w-]+\.(?:py|js|json|md|html|sh|ts|css|toml|ya?ml))\b")


def _q_text(q):
    return "%s\n%s" % (q.get("title") or "", q.get("task") or q.get("body") or "")


def _q_files(q):
    """The files a step touches, by name (kit.py, .kit/kit.py and scripts/kit.py are one file: the kit copies it)."""
    fs = set()
    for x in q.get("subtasks") or []:
        if isinstance(x, dict):
            fs.update(str(f) for f in x.get("files") or [])
    fs.update(str(f) for f in q.get("files") or [])
    fs.update(QUEUE_PATH.findall(_q_text(q)))
    return {os.path.basename(f.strip().strip("`")) for f in fs if f.strip()}


def _q_paths(q):
    fs = set()
    for x in q.get("subtasks") or []:
        if isinstance(x, dict):
            fs.update(str(f) for f in x.get("files") or [])
    fs.update(str(f) for f in q.get("files") or [])
    fs.update(QUEUE_PATH.findall(_q_text(q)))
    return {f.strip().strip("`") for f in fs if f.strip()}


def _q_areas(q, areas=None):
    """The areas of the map (M1: `map.areas` globs in .kit/config.json) a step's files fall in; without a map, none
    (the shared files alone decide)."""
    if areas is None:
        areas = ((_kit_config().get("map") or {}).get("areas") or {}) if os.path.isfile(os.path.join(ROOT, ".kit", "config.json")) else {}
    out = set()
    for f in _q_paths(q):
        for name, globs in (areas or {}).items():
            if any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(os.path.basename(f), g) for g in ([globs] if isinstance(globs, str) else globs or [])):
                out.add(str(name))
    return out


QUEUE_WAIT_BEFORE = (r"(?:after|builds? on|built on|on top of|waits? (?:on|for|behind)|waiting (?:on|for|behind)|once|needs|"
                     r"requires|depends on|until|blocked by|behind)\s+(?:the\s+|step\s+|part\s+)?")
QUEUE_WAIT_AFTER = r"(?:'s)?\s+(?:first|lands|landed|is done|must land|merges|is merged)\b"


def _q_names(q, part):
    """Does this step say it waits on that part ("waits on M1", "after CL51", "builds on M3", "once CL47 lands")? A mere
    mention is history (CL51's task tells what CL44's part did), not a wait. A part has a digit and two characters."""
    part = str(part or "")
    if not re.search(r"\d", part) or len(part) < 2:
        return False
    p = r"(?<![\w-])%s(?![\w-])" % re.escape(part)
    return re.search(QUEUE_WAIT_BEFORE + p + "|" + p + QUEUE_WAIT_AFTER, _q_text(q), re.I) is not None


def _q_lead(q):
    """The title and the task's first two sentences: what the step is for, not the history it tells."""
    t = re.sub(r"\s+", " ", str(q.get("task") or q.get("body") or "")).strip()
    return "%s. %s" % (q.get("title") or "", " ".join(re.split(r"(?<=[.!?])\s+", t)[:2]))


def _q_damage(text):
    """The first damage word the text says happened (not "never overwrites": a negation two words before it is none)."""
    for m in QUEUE_DAMAGE.finditer(text):
        if not QUEUE_NOT.search(text[max(0, m.start() - 40):m.start()]):
            return m.group(0)
    return ""


# QU1 (the owner, 2026-12-04, to orchestrator 4): the queue reads MAP6's domain modules, not only file names. A step
# touches the anchors of a module its files or text name (a function, a command, a route; a whole file when it names no
# function in it); two steps on one anchor, or one on a whole file and the other on a function of it, never run side by
# side, and two on different anchors of one module do. Two steps naming one command never run at once. A module's
# `shared` ground (hooks, landing, board data: `{"name", "files", "why"}`) serialises: a step on it runs alone.
QUEUE_CMD = re.compile(r"(?<![\w/.-])((?:[\w-]+/)*([\w-]+\.py))\s+([a-z][a-z0-9-]{1,30})(?![\w-]|\.\w)")
QUEUE_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_QUEUE_MAP_CACHE = {}


def queue_modules(root=None):
    """{domain: module} from <root>/.board/map/modules/*.json (MAP6); a module that does not read is left out (the
    queue then decides from files, as before). Cached on the files' mtimes."""
    d = os.path.join(root or ROOT, ".board", "map", "modules")
    try:
        names = sorted(f for f in os.listdir(d) if f.endswith(".json"))
    except OSError:
        return {}
    key = (d, tuple((n, os.path.getmtime(os.path.join(d, n))) for n in names))
    if key in _QUEUE_MAP_CACHE:
        return _QUEUE_MAP_CACHE[key]
    out = {}
    for n in names:
        try:
            with open(os.path.join(d, n), encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(m, dict):
            out[n[:-5]] = m
    _QUEUE_MAP_CACHE.clear()
    _QUEUE_MAP_CACHE[key] = out
    return out


def _q_anchor(a):
    """(kind, file basename or "", name or ""): `scripts/kit.py::queue_rank` -> ("code", "kit.py", "queue_rank");
    `cmd:kit.py queue` -> ("cmd", "kit.py", "kit.py queue"); `route:/_api/x` -> ("route", "", "/_api/x"); a file or
    test file alone -> ("file", basename, "")."""
    a = str(a or "").strip()
    m = re.match(r"^(cmd|route|test|text|probe|file):(?!:)\s*(.*)$", a)
    kind, rest = (m.group(1), m.group(2).strip()) if m else ("file", a)
    if kind == "probe":
        return ("probe", "", "")
    if kind == "cmd":
        w = rest.split()
        return ("cmd", os.path.basename(w[0]) if w else "", " ".join([os.path.basename(w[0])] + w[1:2]) if w else "")
    if kind == "route":
        return ("route", "", rest.split()[-1] if rest.split() else "")
    f, _, name = rest.partition("::")
    base = os.path.basename(f.strip())
    if kind == "text" or not name.strip():
        return ("file", base, "")
    name = name.strip().split(".")[-1].split("(")[0].strip()
    return ("code", base, name) if QUEUE_IDENT.fullmatch(name or "") else ("file", base, "")


def _q_cmd_known(script, sub, root=None):
    """Is `sub` a subcommand of `script` (its name in quotes in the script, as MAP6's cmd: anchors resolve)? Unknown
    script: taken as said."""
    root = root or ROOT
    for home in ("scripts", "kit/board", "kit", ".kit", "."):
        p = os.path.join(root, home, script)
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    src = fh.read()
            except OSError:
                return True
            if "add_parser(" in src:                    # IA1: a parser script: only its parsers and choices are commands
                q = r"[\"']%s[\"']" % re.escape(sub)
                return re.search(r"add_parser\(\s*" + q, src) is not None or \
                    re.search(r"choices=\s*[\[(][^\])]*" + q, src) is not None
            return re.search(r"[\"']%s[\"']" % re.escape(sub), src) is not None
    return True


def _q_commands(q, root=None):
    """The commands a step's text names (`kit.py queue`, `board_cli.py reply`), each checked against its script."""
    out = set()
    for m in QUEUE_CMD.finditer(_q_text(q)):
        if _q_cmd_known(m.group(2), m.group(3), root):
            out.add("%s %s" % (m.group(2), m.group(3)))
    out.update(str(c).strip() for c in _as_list(q.get("commands")) if str(c).strip())
    return out


def _q_map(q, modules):
    """What a step touches on the map: {"anchors": {(domain, kind, file, name)}, "files": {(domain, basename)},
    "commands": {"kit.py queue"}, "shared": {name: domain}}. An anchor is named by its function or route in the text,
    or by its command; a module's file the step names, with no function of it named, is touched whole."""
    text = _q_text(q)
    words = set(QUEUE_IDENT.findall(text))
    paths = _q_paths(q)
    bases = {os.path.basename(f) for f in paths}
    cmds = _q_commands(q)
    anchors, files, shared = set(), set(), {}
    for dom, m in (modules or {}).items():
        named_in = set()
        entries = [e for e in m.get("entries") or [] if isinstance(e, dict)]
        groups = [[str(x) for x in e.get("read")] for e in entries if isinstance(e.get("read"), list)]
        groups += [[p.get(k) for k in ("from", "to", "check") if p.get(k)] for p in m.get("pipes") or [] if isinstance(p, dict)]
        groups += [[t.get("guard")] for t in m.get("traps") or [] if isinstance(t, dict) and t.get("guard")]
        for g in groups:
            hit = []
            for a in g:
                kind, base, name = _q_anchor(a)
                if kind == "code" and name in words and ("_" in name or len(name) >= 6 or base in bases):
                    hit.append((dom, kind, base, name))
                elif kind == "cmd" and name in cmds:
                    hit.append((dom, kind, base, name))
                elif kind == "route" and name and name in text:
                    hit.append((dom, kind, base, name))
            if any(h[1] == "code" for h in hit):    # a function of an entry that holds a command changes that command
                for a in g:
                    kind, base, name = _q_anchor(a)
                    if kind == "cmd":
                        cmds.add(name)
            anchors.update(hit)
            named_in.update(h[2] for h in hit if h[2])
        globs = [g for g in m.get("files") or [] if isinstance(g, str)]
        afiles = {_q_anchor(a)[1] for g in groups for a in g} - {""}
        for f in paths:
            b = os.path.basename(f)
            if b in named_in:
                continue
            if b in afiles or any(fnmatch.fnmatch(f, g) or os.path.basename(g) == b for g in globs):
                files.add((dom, b))
        sh = m.get("shared")
        for s_ in (sh if isinstance(sh, list) else [sh] if isinstance(sh, dict) else []):
            if not isinstance(s_, dict) or not s_.get("name"):
                continue
            sg = [g for g in _as_list(s_.get("files")) if isinstance(g, str)]
            # a path the step names on it (a bare file name only when the glob names that file, not `*.py`), or an
            # anchor of this module the step names whose file is on it
            on = any(fnmatch.fnmatch(f, g) or ("/" not in f and not re.search(r"[*?\[]", os.path.basename(g)) and
                                                os.path.basename(f) == os.path.basename(g)) for f in paths for g in sg)
            on = on or any(h[0] == dom and h[2] and any(fnmatch.fnmatch(h[2], os.path.basename(g)) for g in sg)
                           for h in anchors)
            if on:
                shared[str(s_["name"])] = dom
    return {"anchors": anchors, "files": files, "commands": cmds, "shared": shared}


def step_facts(pid, q, areas=None, modules=None):
    """The facts the queue reads about one step: damage, bug, files, areas, the parts it says it comes after, and (QU1)
    what it touches on the map: module anchors, whole files of a module, commands, shared ground."""
    text = _q_lead(q)
    kind = str(q.get("kind") or "").lower()
    said = _q_damage(text) if kind != "feature" else ""
    damage = bool(q.get("damage")) or bool(said)
    bug = damage or kind == "bug" or (kind != "feature" and QUEUE_BUG.search(text) is not None)
    after = q.get("after") or q.get("blocked_by") or []
    after = [after] if isinstance(after, str) else list(after)
    st = str(q.get("status") or "").lower()
    mp = _q_map(q, queue_modules() if modules is None else modules)
    return {"id": pid, "part": str(q.get("part") or pid), "damage": damage, "bug": bug, "files": _q_files(q),
            "areas": _q_areas(q, areas), "after": [str(x) for x in after], "created": str(q.get("created_at") or ""),
            "running": "progress" in st, "damage_why": str(q.get("damage") or said), "held": step_hold(q),
            "blocks_all": QUEUE_BLOCKS_ALL.search(_q_text(q)) is not None,
            "anchors": mp["anchors"], "mfiles": mp["files"], "commands": mp["commands"], "shared": mp["shared"]}


def _q_map_clash(a, b):
    """What two steps share on the map, each said for `kit.py queue`: ["module orchestrator: kit.py::queue_rank",
    "command kit.py queue", "the hooks ground (module hooks-guards: a step on it runs alone)"]."""
    out = []
    for nm in sorted(set(a.get("shared") or {}) | set(b.get("shared") or {})):
        out.append("the %s ground (module %s: a step on it runs alone)" % (nm, (a.get("shared") or {}).get(nm) or (b.get("shared") or {}).get(nm)))
    for c in sorted(set(a.get("commands") or ()) & set(b.get("commands") or ())):
        out.append("command %s" % c)
    seen = set()
    aa, ba = a.get("anchors") or set(), b.get("anchors") or set()
    af, bf = a.get("mfiles") or set(), b.get("mfiles") or set()
    for x in sorted(aa & ba):
        if x[1] == "cmd":
            continue                                   # said once, as a command
        k = (x[0], "%s::%s" % (x[2], x[3]) if x[1] == "code" else x[3])
        seen.add(k)
    for (dom, base) in sorted(af & bf):
        seen.add((dom, base))
    for one, other_a in ((af, ba), (bf, aa)):          # a whole file against a function of it
        for (dom, base) in one:
            for x in other_a:
                if x[2] == base and x[1] == "code":
                    seen.add((dom, "%s (%s::%s)" % (base, base, x[3])))
    out += ["module %s: %s" % k for k in sorted(seen)]
    return out


def step_pair(a, b, qa, qb):
    """What two open steps are to each other, from facts: {first: id that must go first or None, why, shares: files,
    areas: areas, map: module anchors, commands, shared ground}. One waits on the other when it says so
    (after/blocked_by), names the other's part (it builds on it), or is a feature on the files of the other's bug fix."""
    first, why = None, ""
    a_on_b = b["part"] in a["after"] or b["id"] in a["after"] or _q_names(qa, b["part"])
    b_on_a = a["part"] in b["after"] or a["id"] in b["after"] or _q_names(qb, a["part"])
    if a_on_b and b_on_a:                     # each names the other: the older one is what the newer builds on
        a_on_b, b_on_a = a["created"] > b["created"], a["created"] <= b["created"]
    mp = _q_map_clash(a, b)
    # QU1: a file both name is decided by the map when the map names a function of it for each (different anchors run
    # side by side); otherwise the file itself is shared, as before
    by_anchor = {x[2] for x in (a.get("anchors") or ()) if x[1] == "code"} & \
                {x[2] for x in (b.get("anchors") or ()) if x[1] == "code"}
    whole = {x[1] for x in (a.get("mfiles") or ())} | {x[1] for x in (b.get("mfiles") or ())}
    shares = sorted(f for f in a["files"] & b["files"] if not (f in by_anchor and f not in whole))
    areas = sorted(a["areas"] & b["areas"])
    if b_on_a:
        first, why = a["id"], "%s builds on it (names %s)" % (b["part"], a["part"])
    elif a_on_b:
        first, why = b["id"], "%s builds on it (names %s)" % (a["part"], b["part"])
    elif (shares or areas or mp) and a["bug"] != b["bug"]:
        bug, feat = (a, b) if a["bug"] else (b, a)
        first, why = bug["id"], "a bug in what %s builds (%s)" % (feat["part"], ", ".join(shares or areas or mp)[:60])
    return {"first": first, "why": why, "shares": shares, "areas": areas, "map": mp}


def _q_is_step(q):
    """A step, not a question, an issue or a report filed under a train (Harmonize's F5, VR5, HL5, O56 are questions)."""
    return str(q.get("kind") or "").lower() not in ("question", "issue", "report", "awaits") and \
        str(q.get("column") or "").lower() != "question"


def queue_facts(posts, areas=None, modules=None):
    """(open steps, their facts, the hub): a file or area most open steps name (more than half, 4 steps or more: kit.py
    here) is not shared by itself, as in the split check (different functions of one big file merge cleanly);
    `kit.queue.strict_files: true` in .kit/config.json counts it too."""
    open_ = {pid: q for pid, q in posts.items() if isinstance(q, dict) and not pid.startswith("_") and not q.get("removed")
             and str(q.get("train") or "").strip() and _step_open(q) and _q_is_step(q)}
    modules = queue_modules() if modules is None else modules
    f = {pid: step_facts(pid, q, areas, modules) for pid, q in open_.items()}
    strict = bool(((_kit_config().get("kit") or {}).get("queue") or {}).get("strict_files")) if os.path.isfile(
        os.path.join(ROOT, ".kit", "config.json")) else False
    count = {}
    for x in f.values():
        for k in x["files"] | {"area " + a for a in x["areas"]}:
            count[k] = count.get(k, 0) + 1
    hub = set() if strict else {k for k, c in count.items() if len(f) >= 4 and c * 2 > len(f)}
    for x in f.values():
        x["files"] -= hub
        x["areas"] -= {k[5:] for k in hub if k.startswith("area ")}
        x["mfiles"] = {(d, b) for d, b in x["mfiles"] if b not in hub}     # QU1: a hub file whole is no clash either
    return open_, f, hub


def queue_rank(posts, areas=None, modules=None):
    """Every open train step, ranked: [{id, part, place, why, running, can_start, waits}] (place 1 is launched first).
    Re-ranked whole at each call: nothing is kept between two rankings."""
    open_, f, _hub = queue_facts(posts, areas, modules)
    deps = {pid: {} for pid in open_}          # pid -> {id it waits on: why}
    clash = {pid: {} for pid in open_}         # pid -> {id it cannot run beside: files/areas}
    ids = sorted(open_)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            p = step_pair(f[a], f[b], open_[a], open_[b])
            if p["first"]:
                later = b if p["first"] == a else a
                deps[later][p["first"]] = p["why"]
            if p["shares"] or p["areas"] or p["map"]:
                clash[a][b] = clash[b][a] = ", ".join(p["map"] + p["shares"] + ["area " + x for x in p["areas"]])
    waiters = {pid: set() for pid in open_}    # who waits on pid, directly or not
    for pid in open_:
        seen, todo = set(), list(deps[pid])
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            todo.extend(deps.get(x) or [])
        for x in seen:
            waiters[x].add(pid)
    for pid in open_:                          # "every step since 11-24 waits behind it" (CL47): it unblocks them all
        if f[pid]["blocks_all"]:
            waiters[pid] |= set(open_) - {pid}
    key = lambda pid: (0 if f[pid]["damage"] else 1, -len(waiters[pid]), 0 if f[pid]["bug"] else 1, f[pid]["created"], pid)  # noqa: E731
    order, left = [], set(open_)
    while left:
        ready = [p for p in left if not (set(deps[p]) & left)] or list(left)    # a cycle: the best of what is left
        nxt = min(ready, key=key)
        order.append(nxt)
        left.discard(nxt)
    running = {p for p in open_ if f[p]["running"]}
    rows, started = [], set(running)
    for n, pid in enumerate(order, 1):
        why = []
        if f[pid]["damage"]:
            why.append("repairs damage (%s)" % _short(f[pid]["damage_why"], 40))
        before = [x for x in order[n:] if pid in deps[x]]
        if before:
            why.append("before %s: %s" % (", ".join(f[x]["part"] for x in before[:4]) + (" ..." if len(before) > 4 else ""),
                                           deps[before[0]][pid]))
        if deps[pid]:
            why.append("after %s" % ", ".join(f[x]["part"] for x in deps[pid] if x in open_))
        if f[pid]["blocks_all"]:
            why.append("every other step waits behind it (its task says so)")
        if not why:
            why.append("bug before features" if f[pid]["bug"] else "feature, by date (no fact sets it apart)")
        waits = []
        if pid not in running and not f[pid]["held"]:
            waits += ["%s first (%s)" % (f[x]["part"], deps[pid][x]) for x in deps[pid] if x in open_]
            waits += ["%s %s (shares %s)" % (f[x]["part"], "runs" if x in running else "goes first", clash[pid][x])
                      for x in clash[pid] if x in started]
        can = pid not in running and not waits and not f[pid]["held"]   # CL62: a held step starts nothing, blocks nothing
        if can:
            started.add(pid)                   # what can run beside it is measured against it from here on
        rows.append({"id": pid, "part": f[pid]["part"], "place": n, "why": "; ".join(why), "running": pid in running,
                     "can_start": can, "waits": waits, "damage": f[pid]["damage"], "bug": f[pid]["bug"],
                     "held": f[pid]["held"]})
    return rows


# signal: the caller passes its own limit; this default only cuts what one screen shows, the rest stays readable in
# full (`kit.py queue`)
def queue_lines(posts, areas=None, limit=40, modules=None):
    rows = queue_rank(posts, areas, modules)
    if not rows:
        return ["No open step."]
    out = []
    for r in rows[:limit]:
        tag = "running" if r["running"] else ("held: " + r["held"][:120] if r.get("held") else
                                              "start now" if r["can_start"] else "waits: " + "; ".join(r["waits"])[:160])
        out.append("%d. %s `%s` [%s] %s" % (r["place"], r["part"], r["id"], tag, r["why"]))
    if len(rows) > limit:
        out.append("(%d more)" % (len(rows) - limit))
    return out


def _resume_queue(posts):
    """R6, the orchestrator's resume: launch from the top; every new step re-ranks it."""
    rows = queue_lines(posts, limit=10 ** 6)
    if rows == ["No open step."]:
        return ["", "## The queue", "No open step."]
    running = [ln for ln in rows if " [running] " in ln]     # RED-LR1: a running or held step is already under its
    held = [ln for ln in rows if " [held: " in ln]           # train, and neither is launched from here
    rest = [ln for ln in rows if ln not in running and ln not in held and not re.match(r"\(\d+ more\)$", ln)]
    out = [_short(ln, 120) for ln in rest[:12]]               # the whole line is in `kit.py queue`
    tail = [("%d more" % (len(rest) - 12)) if len(rest) > 12 else "",
            ("%d running and %d held, under their trains" % (len(running), len(held))) if running or held else ""]
    if any(tail):
        out.append("(%s)" % "; ".join(x for x in tail if x))
    return ["", "## The queue (launch from the top; `kit.py queue` for all of it, a launch out of order is refused)"] + out


def queue_text(posts, areas=None, modules=None):
    hub = queue_facts(posts, areas, modules)[2]
    return "\n".join(["# The queue (every open step against every other: damage first, then what unblocks the most, "
                      "then bugs before features, date only for a tie; launch from the top; a wait names the module anchor, "
                      "command, shared ground or file it shares)"] + queue_lines(posts, areas, modules=modules)
                     + (["(Named by most open steps, not a clash by itself: %s; `kit.queue.strict_files` counts it.)"
                         % ", ".join(sorted(hub))] if hub else [])) + "\n"


def order_problem(posts, pid, areas=None, modules=None):
    """None, or why launching this step now is out of order: a step ranked before it could start now, it waits on an
    open step, or it shares files with a running one. The step to launch instead is named."""
    rows = queue_rank(posts, areas, modules)
    me = next((r for r in rows if r["id"] == pid), None)
    if me is None or me["running"]:
        return None
    if me["waits"]:
        return "%s waits: %s" % (me["part"], "; ".join(me["waits"]))
    first = next((r for r in rows if r["place"] < me["place"] and r["can_start"]), None)
    if first:
        return "%s goes first (place %d, %s is %d): %s; launch `%s`" % (first["part"], first["place"], me["part"], me["place"],
                                                                      first["why"], first["id"])
    return None


# CL62: "start now" is enforced, not read. Orchestrator 2 on the web read [start now] for M2, M3, M4 at 02:28, followed
# a stale hand-over line ("M2 and M3 wait on M1", M1 had landed at 02:19) and launched them at 03:09 when the owner
# asked. The orchestrator's Stop is refused once while a start-now step is neither launched nor held with a reason.
def step_hold(q):
    """Why this step is held ("" when it is not): `kit.py hold` records {why, at, by} in `held`; a status "held: ..."
    written by hand counts too."""
    h = q.get("held") if isinstance(q, dict) else None
    if isinstance(h, dict) and str(h.get("why") or "").strip():
        return str(h["why"]).strip()
    if isinstance(h, str) and h.strip():
        return h.strip()
    st = str((q or {}).get("status") or "")
    if STEP_HELD.match(st):
        return st.split(":", 1)[1].strip() if ":" in st else st.strip()
    return ""


def split_owners(posts, me=""):
    """{post id or part (lower case): the other orchestrator that owns it} from the split recorded on `_orchestrator`:
    `split: {<orchestrator address>: [<post id or part>, ...]}`. What this orchestrator (`me`) owns is not in it."""
    o = (posts or {}).get("_orchestrator")
    sp = o.get("split") if isinstance(o, dict) else None
    out = {}
    for who, items in (sp.items() if isinstance(sp, dict) else []):
        if me and str(who) == str(me):
            continue
        for x in _as_list(items):
            out[str(x).strip().lower()] = str(who)
    return out


def _launch_marked(pid, root=None):
    return os.path.isfile(os.path.join(root or ROOT, ".kit", "run", "launch", pid + ".json"))


def start_now_unlaunched(posts, me=None, areas=None, root=None):
    """The queue's [start now] steps that this orchestrator has neither launched nor held: [{id, part, place, why}].
    Launched: running on the board, or `kit.py launch` marked it here (the board copy may lag). Held: `kit.py hold`.
    A step the split on `_orchestrator` gives another orchestrator counts as held for this one."""
    me = orchestrator_here().get("orchestrator", "") if me is None else me
    others = split_owners(posts, me)
    out = []
    for r in queue_rank(posts, areas):
        if not r["can_start"] or r["running"] or r.get("held"):
            continue
        if r["id"].lower() in others or r["part"].lower() in others or _launch_marked(r["id"], root):
            continue
        out.append({"id": r["id"], "part": r["part"], "place": r["place"], "why": r["why"]})
    return out


# M16 (the owner's order, ledger kind redirect-not-acted, 3rd time: F33 M12's redirect sat ~6 h unlaunched, F34 CL59's
# redirect never split out): a review's suggestion or finding is acted on, or the orchestrator does not stop.
# measured: M16 on the ledger (2026-11-27): F33 M12's redirect sat about 6 h unlaunched, F34 CL59's was never split
# out; 15 of 59 reviews on the board redirect (2026-12-04 board)
REVIEW_ACT_DAYS = 3


def review_findings(comments, now=None, days=REVIEW_ACT_DAYS):
    """The reviews of the last `days` days that ask for something: a redirect or stop, or a `suggestion`. [{id, post,
    verdict, suggestion, at}], oldest first."""
    now = now or datetime.now(timezone.utc)
    out = []
    for cid, c in (comments or {}).items():
        if not isinstance(c, dict) or not (str(cid).startswith("CR-") or c.get("kind") == "review"):
            continue
        v = str(c.get("verdict") or "").strip().lower()
        sug = str(c.get("suggestion") or "").strip()
        if not sug and v not in ("redirect", "stop"):
            continue
        try:
            if iso(str(c.get("created_at") or "")) < now - timedelta(days=days):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        out.append({"id": str(cid), "post": str(c.get("post_id") or ""), "verdict": v or "?",
                    "suggestion": sug or _short(c.get("text"), 160), "at": str(c.get("created_at") or "")})
    return sorted(out, key=lambda r: r["at"])


def _cites(rid, text):
    return bool(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(rid), str(text or "")))


def unacted_reviews(posts, comments, landed="", now=None, days=REVIEW_ACT_DAYS):
    """The review findings nothing answers yet: no step citing the review's id (its task, body, title, sources, damage),
    no orchestrator comment citing it (a message to a part recorded with `kit.py acted`), and no commit on the trunk
    citing it (`landed`: the trunk's commit messages). [{id, post, verdict, suggestion, at}]."""
    rows = review_findings(comments, now=now, days=days)
    if not rows:
        return []
    texts = []
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not str(pid).startswith("_") and not p.get("removed"):
            texts.append(" ".join(str(p.get(f) or "") for f in ("title", "task", "body", "damage", "parent")) +
                         " " + " ".join(str(x) for x in _as_list(p.get("sources")) + _as_list(p.get("after"))))
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and str(c.get("from") or "") == "orchestrator":
            texts.append(str(c.get("text") or "") + " " + str(c.get("acted_on") or ""))
    texts.append(str(landed or ""))

    def landed_only(r):
        """A continue whose one ask is to land the step, and the step landed (its post says so, or a trunk commit
        names its post): the land is the act. One that asks more (then, next, once, after) still waits."""
        if r["verdict"] != "continue" or not LAND_ONLY.match(r["suggestion"]):
            return False
        p = (posts or {}).get(r["post"]) or {}
        return bool(p.get("landed")) or _cites(r["post"], landed)
    return [r for r in rows if not landed_only(r) and not any(_cites(r["id"], t) for t in texts)]


LAND_ONLY = re.compile(r"^\s*land(?: it| now| the step| onto main| on main)?\b(?![^.]*\b(?:then|next|once|after|before|and run|and ask|proceed)\b)"
                       r"(?:[^.;]*)(?:[.:]|$)(?!\s*\S*\s*(?:then|next|once|after)\b)", re.I)


def trunk_messages(n=600):
    """The trunk's last `n` commit messages, one text (a landed fix cites its review id there)."""
    return _git_run("log", _trunk_ref(), "-n", str(n), "--format=%B").stdout


def unacted_refusal(rows):
    if not rows:
        return ""
    out = ["Before you stop (M16, redirect-not-acted): %d review finding(s) have no step, no message to a part and no "
           "landed commit citing them:" % len(rows)]
    for r in rows:
        out.append("- %s on %s (%s, %s): %s" % (r["id"], r["post"], r["verdict"], r["at"][5:16].replace("T", " "),
                                                _short(r["suggestion"], 140)))
    out.append("Act on each: a step that cites it (`kit.py step new ... --source <review id>`), a message to its part "
               "recorded with `python3 -I .kit/kit.py acted <review id> --how \"<what you told whom>\"`, or a landed "
               "commit whose message names it. Dropping one is a decision you say: `kit.py acted <review id> --how "
               "\"dropped: <why>\"`.")
    return "\n".join(out)


def acted(review_id, how, db_path=None):
    """`kit.py acted <review id> --how "..."`: what the orchestrator did with a review's finding (a message to the part,
    a decision to drop it), as its comment under the reviewed post, citing the review: the Stop gate counts it."""
    how = str(how or "").strip()
    if not how:
        return {"ok": False, "error": "acted needs --how \"<what you told whom, or dropped: why>\""}
    c = (_all_comments(db_path) or {}).get(review_id) or _get_comment(review_id) or {}
    if not c:
        return {"ok": False, "error": "no review comment %s on this board" % review_id}
    cid = "acted-%s-%s" % (_slug(review_id, 40), datetime.now(timezone.utc).strftime("%H%M%S"))
    doc = {"post_id": c.get("post_id"), "from": "orchestrator", "text": "Acted on %s: %s" % (review_id, how),
           "acted_on": review_id, "reply_to": review_id, "created_at": _now_z()}
    ok = _board_write("set", "comments", cid, doc)
    return {"ok": bool(ok), "comment": cid, "post": c.get("post_id"), "review": review_id}


def start_now_refusal(rows):
    """The Stop hook's text for these unlaunched start-now steps: the list and the exact commands ("" when none)."""
    if not rows:
        return ""
    out = ["Before you stop (CL62): the queue says start now and you have neither launched nor held these:"]
    for r in rows:
        out.append("- %s `%s` (place %d, %s): `python3 -I .kit/kit.py launch %s`" % (r["part"], r["id"], r["place"],
                                                                                  _short(r["why"], 80), r["id"]))
    out.append("Launch each (on the web `launch` prints the create_session call, then `launch <post> --session-id <id>`), "
               "or hold it with the reason the owner will read: `python3 -I .kit/kit.py hold <post> --why \"...\"`. "
               "A hand-over line or your own plan never overrides the queue.")
    return "\n".join(out)


def hold(pid, why="", release=False, url=None, token=None):
    """`kit.py hold <post> --why "..."`: the orchestrator does not launch this start-now step yet, and says why. It is
    recorded on the post (`held`, status "held: <why>", shown on the board, in resume and the queue); `--release` undoes it."""
    url = url or local_board_url()
    token = _resolve_board_token(token)
    try:
        d = _board_request(url, "doc/posts/" + urllib.parse.quote(pid, safe=""), token=token)
        p = d.get("data") if isinstance(d.get("data"), dict) else None
    except Exception as e:
        return {"ok": False, "post": pid, "error": "cannot read the board at %s: %s" % (url, e)}
    if p is None:
        return {"ok": False, "post": pid, "error": "no post %s on this board" % pid}
    if release:
        prev = str(p.get("held_prev_status") or "planned")
        return _owner_write(pid, {"status": prev}, url=url, token=token, drop=("held", "held_prev_status"), narrow=True)
    why = re.sub(r"\s+", " ", str(why or "")).strip()
    if len(why) < 8:
        return {"ok": False, "post": pid, "error": "a hold needs its reason, in words the owner reads: --why \"...\""}
    st = str(p.get("status") or "planned")
    fields = {"held": {"why": why[:300], "at": _now_z(), "by": orchestrator_here().get("orchestrator", "")},
              "status": "held: " + why[:120]}
    if not STEP_HELD.match(st):
        fields["held_prev_status"] = st
    return _owner_write(pid, fields, url=url, token=token, narrow=True)


HANDOVER_WAIT = re.compile(r"((?:[A-Z]{1,4}\d+[a-z]?)(?:\s*(?:,|and|&|\+)\s*(?:[A-Z]{1,4}\d+[a-z]?))*)\s+(?:still\s+)?"
                           r"(?:waits?|waiting|are waiting|is waiting|stay(?:s)? behind|blocked)\s+(?:on|for|behind|by)\s+"
                           r"([A-Z]{1,4}\d+[a-z]?)\b")


def _hhmm(z):
    m = re.search(r"T(\d\d:\d\d)", str(z or ""))
    return m.group(1) if m else str(z or "?")


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): a hand-over
# line older than 48 h is past most steps' whole life; the limit 40 only cuts the screen
def stale_handover_lines(posts, comments, limit=40, hours=48, areas=None):
    """CL62: a hand-over line never overrides the queue. Each "X waits on Y" in the orchestrators' comments under
    `_orchestrator` (the last `hours` before the newest, at most `limit`) is compared with the board; a claim whose Y
    has landed (or is complete) is printed, first. A claim that still holds prints nothing."""
    notes = sorted((c for c in (comments or {}).values() if isinstance(c, dict) and c.get("post_id") == "_orchestrator"
                    and str(c.get("from") or c.get("author") or "").lower() not in ("owner", "you", "")),
                   key=lambda c: str(c.get("created_at") or ""))[-limit:]
    if notes:
        try:
            newest = iso(str(notes[-1].get("created_at")))
            notes = [c for c in notes if (newest - iso(str(c.get("created_at")))).total_seconds() <= hours * 3600]
        except Exception:
            pass
    by_part = {}
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not pid.startswith("_") and p.get("part"):
            by_part.setdefault(str(p["part"]).lower(), (pid, p))
    rank = {r["part"].lower(): r for r in queue_rank(posts, areas)}
    out, seen = [], set()
    for c in reversed(notes):
        for m in HANDOVER_WAIT.finditer(str(c.get("text") or c.get("body") or "")):
            on = m.group(2)
            hit = by_part.get(on.lower())
            if not hit:
                continue
            _pid, y = hit
            if _step_open(y) and not y.get("landed"):
                continue                                    # the claim still holds
            gone = ("landed %s" % _hhmm(y.get("landed_at") or y.get("completed_at") or y.get("updated_at"))) if y.get("landed") \
                else "%s %s" % (str(y.get("status") or "done").split(":")[0], _hhmm(y.get("completed_at") or y.get("updated_at")))
            for x in re.findall(r"[A-Z]{1,4}\d+[a-z]?", m.group(1)):
                if (x, on) in seen:
                    continue
                seen.add((x, on))
                r = rank.get(x.lower())
                now = ("start now: `python3 -I .kit/kit.py launch %s`" % r["id"]) if r and r["can_start"] else \
                    ("running" if r and r["running"] else ("held: " + r["held"]) if r and r.get("held") else
                     ("waits: " + "; ".join(r["waits"])[:120]) if r else "not an open step")
                out.append("- %s waits on %s (said %s): %s %s, %s" % (x, on, _hhmm(c.get("created_at")), on, gone, now))
    return ["## First: hand-over lines the board contradicts (the queue wins)"] + out if out else []


def pause_messages(posts, new_pid, areas=None):
    """A new damage step: the running steps it would undo or redo (they build on it, or share its files) are asked to
    pause at their next save point. [{post, part, session_id, message}]."""
    q = posts.get(new_pid) or {}
    open_, f, _hub = queue_facts(posts, areas)
    fn = f.get(new_pid) or step_facts(new_pid, q, areas)
    if not fn["damage"]:
        return []
    out = []
    for pid, r in open_.items():
        fr = f[pid]
        if pid == new_pid or not fr["running"]:
            continue
        p = step_pair(fn, fr, q, r)
        if p["first"] == new_pid or p["shares"] or p["areas"] or p["map"]:
            why = p["why"] or "it shares %s" % ", ".join(p["map"] + p["shares"] + p["areas"])
            out.append({"post": pid, "part": fr["part"], "session_id": str(r.get("session_id") or ""),
                        "message": "Pause at your next save point (commit and push your branch, update your post): %s repairs "
                                   "damage (%s) and %s. Continue when it is done; `kit.py queue` shows the order."
                                   % (fn["part"], _short(fn["damage_why"], 50), why)})
    return out


def after_missing(posts, task, part, after=(), title=""):
    """M16 (F27: orchestrator 4 planned CL75, which needs M14's numbers, with no link to running M14): the open steps
    (running, planned or held, not done) whose part or post id the new step's words name, and that `--after` does not
    list: [{post, part, state}]. The step's own part, a finished step and a removed one are never named."""
    words = " ".join(str(x or "") for x in (title, task))
    if not words.strip():
        return []
    have = {str(x).strip().lower() for x in (after or ()) if str(x).strip()}
    me = str(part or "").strip().lower()
    out = []
    for pid, q in (posts or {}).items():
        if not isinstance(q, dict) or str(pid).startswith("_") or q.get("removed") or not q.get("train"):
            continue
        pt = str(q.get("part") or "").strip()
        if not pt or pt.lower() == me or pt.lower() in have or str(pid).lower() in have:
            continue
        st = step_state(q)
        if st in ("done", "closed", "you"):
            continue
        rx = re.compile(r"(?<![\w-])(?:%s|%s)(?![\w-]*\d)(?!\w)" % (re.escape(pt), re.escape(str(pid))))
        if rx.search(words):
            out.append({"post": pid, "part": pt, "state": st})
    return sorted(out, key=lambda r: r["part"])


def step_new(train, part, title, task="", parent=None, sources=(), model=None, review=True, db_path=None, cli=None,
             board=None, keep_whole=None, keep_train=None, damage=None, after=(), kind=None, no_after=None, milestone=False):
    """A train step: its post (adopted when the train already has one for that part, never duplicated) and its
    generated prompt. Returns {post, adopted, prompt, prompt_written, launch} or {error}. On an attached board (CL25)
    also {board, artifact_write}: the post is a file under .kit/run/artifact/out/repos/<id>/posts/, sent by the one
    ArtifactData call `artifact_write` names (the orchestrator guard lets that file through)."""
    posts = _all_posts(db_path)
    if not posts and BOARD_ERRORS:
        return {"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}
    att, att_posts = _step_board(train, posts, board)
    if att:
        posts = att_posts
    found = None
    for pid, p in posts.items():
        if pid.startswith("_") or p.get("removed"):
            continue
        if _norm_train(p.get("train")) == _norm_train(train) and str(p.get("part") or "").strip().lower() == part.lower():
            if found is None or str(p.get("created_at") or "") > str(posts[found].get("created_at") or ""):
                found = pid
    if found and milestone and not att and posts[found].get("review_auto") is not True:
        _board_write("update", "posts", found, {"review_auto": True})   # SW1: an existing step made a milestone
    if found:
        rel = "docs/prompts/%s.md" % found      # CL54: written from the post at launch
        res = {"post": found, "adopted": True, "prompt": rel, "prompt_written": False,
               "launch": _launch_line(part, rel, model, cli=cli)}
        if att:
            res["board"] = att
        return res
    why_train = train_check(posts, train) if not keep_train else ""
    if why_train:
        return {"error": "step %s: %s. (A step that must go on this train anyway: --keep-train \"<why>\".)" % (part, why_train),
                "train_full": True}
    why_split = split_check(task_pieces(task))
    if why_split and not keep_whole:
        return {"error": "step %s is several steps: %s\nPlan one `step new` per group, or keep it whole with --keep-whole "
                         "\"<why these must be one part>\" (recorded on the post)." % (part, why_split), "split": True}
    named = after_missing(posts, task, part, after, title=title)
    if named and not str(no_after or "").strip():
        return {"error": "step %s names open step%s %s in its words and does not wait on %s (F27): add %s, or say why it "
                         "does not build on %s with --no-after \"<why>\"." % (
                             part, "" if len(named) == 1 else "s", ", ".join("%s (%s, `%s`)" % (r["part"], r["state"], r["post"]) for r in named),
                             "it" if len(named) == 1 else "them", " ".join("--after %s" % r["part"] for r in named),
                             "it" if len(named) == 1 else "them"), "after_missing": named}
    title = re.sub(r"^\s*%s\b[\s:.-]*" % re.escape(part), "", title or part, flags=re.I) or title or part
    base = "%s-%s" % (_slug(part, 12), _slug(title))
    pid, n = base, 2
    while pid in posts:
        pid = "%s-%d" % (base, n)
        n += 1
    doc = {"title": title, "part": part, "train": train, "column": "info", "status": "planned", "body": task or "", "task": task or "",
           "from": "orchestrator", "planned_by": "orchestrator", "created_at": _now_z()}
    if task_pieces(task):
        doc["subtasks"] = task_pieces(task)
    if parent:
        doc["parent"] = parent
    if why_split and keep_whole:
        doc["kept_whole"] = str(keep_whole)
    if keep_train:
        doc["kept_on_train"] = str(keep_train)
    if sources:
        doc["sources"] = list(sources)
    if review is False:
        doc["review_auto"] = False
    elif milestone:                                # SW1: under kit.review.auto milestone (the default), it gets its review
        doc["review_auto"] = True
    if damage:                                     # R6: what was lost or put at risk, and who found it
        doc["damage"] = str(damage)
    if after:
        doc["after"] = [str(x) for x in after]
    if named and str(no_after or "").strip():          # M16: named open steps it does not wait on, and why
        doc["not_after"] = {"steps": [r["part"] for r in named], "why": str(no_after)}
    if kind in ("bug", "feature"):
        doc["kind"] = kind
    if not att:                                    # CL54: where to work, in the post and so in its prompt
        here = _git_run("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if here and here != "HEAD":
            doc["work_branch"] = here
            gh = _github_url()
            if gh:
                doc["repo"] = gh.replace("https://github.com/", "")
    write = None
    if att:
        fp = os.path.join(os.path.abspath(_art_dir()), "out", "repos", att, "posts", pid + ".json")
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        write_doc(fp, doc)
        write = {"action": "set", "url": artifact_url() or str(CONFIG.get("board_url") or ""),
                 "collection": "repos/%s/posts" % att, "doc_id": pid, "file_path": fp}
    elif not _board_write("set", "posts", pid, doc):
        return {"error": "the board did not take step %s (is the board server running?)" % part}
    elif artifact_here():
        mark_new_post(pid)
    # CL54: the task is written once, on the post; `kit.py launch` generates docs/prompts/<pid>.md from it and commits it
    rel, made = "docs/prompts/%s.md" % pid, False
    rec = train_record(posts, train)
    res = {"post": pid, "adopted": False, "pieces": len(doc.get("subtasks") or []), "prompt": rel, "prompt_written": made,
           "train_goal": (rec or {}).get("goal") or "(none written: `kit.py trains new`)",
           "launch": _launch_line(part, rel, model, cli=cli) if rel else None}
    # R6: the new step against every open one: the whole queue re-ranked, and the running steps it would undo told to pause
    ranked = dict(posts, **{pid: doc})
    res["queue"] = queue_lines(ranked, limit=12)
    pauses = pause_messages(ranked, pid)
    if pauses:
        res["pause"] = pauses
        rfmt = _rule("reply_format", cli)
        pause_how = {
            "claude_remote": "send_message (claude-code-remote) to its session_id",
            "claude_cli": "SendMessage to its session_id",
            "agy": "send_message to its conversation",
            "none": "post a comment on its step (no inter-session message on this platform)",
        }[rfmt]
        res["next_pause"] = "for each `pause` entry: %s with its message; it pauses at its next save point" % pause_how
    if att:
        res.update({"board": att, "artifact_write": write,
                    "next": "send the post: ArtifactData %s"
                            % json.dumps(write, ensure_ascii=False)})
    return res


# ---------------------------------------------------------------- CL85: a suite red on main is a step at once
RED_TITLE = "Red on main: %s"
RED_TRAIN = "green-main"


def _red_suite(p):
    """The suite a red-on-main step is for, or ''."""
    m = re.match(r"^Red on main: (\S+)$", str((p or {}).get("title") or "").strip())
    return str((p or {}).get("red_on_main") or (m.group(1) if m else ""))


def _open_step(p):
    return not p.get("removed") and str(p.get("status") or "").lower() not in _CLOSED and p.get("column") != "done"


def red_steps(posts):
    """[(post id, suite, post)] of the open red-on-main steps, oldest first (CL85)."""
    rows = [(pid, _red_suite(p), p) for pid, p in (posts or {}).items()
            if isinstance(p, dict) and not str(pid).startswith("_") and _red_suite(p) and _open_step(p)]
    return sorted(rows, key=lambda r: (str(r[2].get("created_at") or ""), r[0]))


def red_step(suite, main="", train=None, db_path=None, posts=None):
    """CL85: one planned damage step for a suite red on main: {post, adopted} (one already open for it: that one, no
    second), or {error}. The owner, 2026-11-29: "If there's an error, why wouldn't the orchestrator automatically get a
    part that notices to fix it on first notice?" (five suites were red on main and every part called it pre-existing)."""
    suite = str(suite or "").strip()
    if not suite:
        return {"error": "red: which suite?"}
    posts = _all_posts(db_path) if posts is None else posts
    for pid, name, _ in red_steps(posts):
        if name == suite:
            return {"post": pid, "adopted": True, "suite": suite}
    train = train or str((_kit_config().get("tests") or {}).get("red_train") or RED_TRAIN)
    taken = {str(p.get("part") or "").strip().lower() for p in posts.values() if isinstance(p, dict)}
    base = "RED-" + _slug(os.path.splitext(os.path.basename(suite))[0].replace("test_", ""), 20).upper()
    part, n = base, 2
    while part.lower() in taken:
        part, n = "%s-%d" % (base, n), n + 1
    task = ("Goal: `%s` fails on main%s, seen by a test run that reran it alone on the trunk. Make it pass on main again: "
            "find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it "
            "green alone and with the suites the fix touches. Never skip, disable or delete it to get green." % (
                suite, (" at %s" % main[:9]) if main else ""))
    r = step_new(train, part, RED_TITLE % suite, task=task, db_path=db_path,
                 keep_train="a suite red on main is repaired on the green-main train whatever its size (CL85)",
                 keep_whole="one red suite is one repair", damage="%s is red on main (found by a test run, CL85)" % suite, kind="bug")
    if r.get("error"):
        return r
    if not r.get("adopted") and not r.get("board"):
        _board_write("update", "posts", r["post"], {"red_on_main": suite, "red_main_commit": main or ""})
    return dict(r, suite=suite)


RED_NOTES_REF = "kit-tests"      # run_all_tests.py's NOTES_REF: what passed on a commit (a full run, a recheck on main)


def _main_green(root=None):
    """RM1: (origin/<trunk>'s commit, the suites noted as passed on it), or ("", set()). Local only: no fetch."""
    root = root or ROOT
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    try:
        sha = subprocess.run(["git", "-C", root, "rev-parse", "-q", "--verify", "origin/%s^{commit}" % trunk],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        if not sha:
            return "", set()
        # signal: git's own exit decides; the timeout only stops a git call that hangs
        r = subprocess.run(["git", "-C", root, "notes", "--ref", RED_NOTES_REF, "show", sha], capture_output=True, text=True, timeout=10)
        d = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return "", set()
    return sha, set((d.get("passed") or {}) if isinstance(d, dict) else {})


def red_close_green(posts, suites=None, sha="", root=None):
    """RM1: the open red-on-main steps whose suite passed on main close themselves (the owner, 2026-12-04: tests/
    test_cl16_board_in_git.py filed four red steps in a day, and two were dropped by hand once green again).
    `suites`: the ones seen passing on `sha`; None: what origin/<trunk>'s commit has noted as passed. Each closed post
    is updated in `posts` too, so the rest of a resume reads it closed. Returns [(post id, suite)]."""
    if suites is None:
        sha, suites = _main_green(root)
    suites, closed = set(suites or ()), []
    for pid, suite, p in red_steps(posts):
        if suite not in suites:
            continue
        fields = {"removed": True, "status": "dropped",
                  "result": "Closed by itself: %s passed on main%s (RM1)." % (suite, (" at %s" % sha[:9]) if sha else "")}
        if _board_write("update", "posts", pid, fields):
            p.update(fields)
            closed.append((pid, suite))
    return closed


def red_main_lines(posts, close=True):
    """CL85: the open red-on-main steps, for the top of the orchestrator's resume (before any train). RM1: a step whose
    suite has passed on main since closes itself first, said in one line."""
    try:
        closed = red_close_green(posts) if close else []
    except Exception:  # noqa: BLE001  never lose the resume over it
        closed = []
    rows = red_steps(posts)
    if not rows and not closed:
        return []
    out = ["", "## Red on main (fix these first: every part meets them)"]
    out += ["- closed by itself: `%s` %s passed on main" % (pid, suite) for pid, suite in closed]
    if not rows:
        return out
    for pid, suite, p in rows:
        st = str(p.get("status") or "planned")
        out.append("- `%s` %s: %s (%s)" % (pid, p.get("part") or pid, suite, st))
    out.append("Launch each not running now (`kit.py launch <post>`): a red suite on main stops every part's run.")
    return out


def step_find(part, train=None, db_path=None):
    """The post of a step by its part (and train): how a task finds its step again without the session that made it."""
    part = str(part or "").strip().lower()
    hits = [x for x in [(pid, q) for pid, q in _all_posts(db_path).items() if not pid.startswith("_") and not q.get("removed")]
            if part and str(x[1].get("train") or "").strip() and str(x[1].get("part") or "").strip().lower() == part
            and (not train or _norm_train(x[1].get("train")) == _norm_train(train))]
    if len(hits) != 1:
        return {"error": "%d steps with part %s%s" % (len(hits), part, (" on train %s" % train) if train else "")}
    return {"post": hits[0][0], "train": _norm_train(hits[0][1]["train"])}


def step_start(pid):
    return {"post": pid, "ok": _board_write("update", "posts", pid, {"status": "in progress"})}


# signal: the suite's own pass or fail decides the drop; 1800 s is the test runner's own cap for one suite run alone
# (MainCheck), so the recheck never stops one the runner would let finish
SUITE_RECHECK_S = 1800     # step drop's recheck of a red suite: run_all_tests' own cap for one suite alone


def _suite_green(suite, root=None):
    """True when run_all_tests says this one suite passes here (it reuses its record of suites that passed on these
    very files, so a green suite costs seconds)."""
    root = root or ROOT
    name = os.path.splitext(os.path.basename(str(suite or "")))[0]
    if not name:
        return False
    r = subprocess.run([sys.executable, os.path.join(root, "scripts", "run_all_tests.py"), name], cwd=root,
                       capture_output=True, text=True, timeout=SUITE_RECHECK_S)
    return r.returncode == 0 and " 0 failed" in (r.stdout or "")


def step_drop(pid, db_path=None, root=None, say=None):
    p = _all_posts(db_path).get(pid) or {}
    suite = str(p.get("red_on_main") or "").strip()
    if suite and str(p.get("status") or "").lower() not in _CLOSED:
        # the owner, 2026-12-04: an open post is read at every resume; a red-on-main step whose suite is green again
        # has nothing left to do, whoever started it
        # RM1: the recheck can take as long as the suite (up to 1800 s): said first, so it does not look hung
        head = _git(root or ROOT, "rev-parse", "--short", "HEAD", text=True).stdout.strip()
        say = say or (lambda m: print(m, file=sys.stderr, flush=True))
        say("step drop: rechecking %s: running it on %s here (up to %d s; it is working, not hung)..." % (
            suite, head or "this checkout", SUITE_RECHECK_S))
        if not _suite_green(suite, root):
            return {"post": pid, "ok": False, "why": "kept: %s is not green here yet" % suite}
        return {"post": pid, "ok": _board_write("update", "posts", pid, {
            "removed": True, "status": "dropped", "result": "Dropped: %s is green again on %s." % (suite, head)})}
    st = str(p.get("status") or "")
    unstarted = st == "planned" or (st.startswith("held") and str(p.get("held_prev_status") or "") == "planned")
    if not unstarted or p.get("session_id"):        # a held step that never ran is dropped like a planned one
        return {"post": pid, "ok": False, "why": "kept: a part already started it"}
    return {"post": pid, "ok": _board_write("update", "posts", pid, {"removed": True})}


# ---------------------------------------------------------------- launch (CL13): a launched part is always on the board
# ---------------------------------------------------------------- CL53: a session starts on the newest code from GitHub
# measured: ~/harmonize sat 2 days on a merged branch while its trunk moved (2026-11-22 to 11-24, git on harmonize)
STALE_BRANCH_DAYS = 2      # ~/harmonize sat two days on a merged branch while its trunk moved (11-22 to 11-24)


def checkout_fresh(root=None, trunk=None, fetch=True, move=True, days=None, now=None):
    """Fetch origin; say in one line when this checkout is behind its trunk, or on a stale branch; move it forward by
    itself only when that loses nothing: clean, on the trunk itself, with no commit of its own (CR-cl53). Returns
    (lines, blocked): `blocked` is True when it stays behind and the session has something to do first."""
    root = root or ROOT
    k = _kit_config().get("kit") or {}
    trunk = trunk or str(k.get("main_branch") or "main")
    days = STALE_BRANCH_DAYS if days is None else days
    now = now or time.time()

    def g(*a, **kw):
        try:
            # signal: git's own exit decides; the timeout only stops a git call that hangs on the network
            r = subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=kw.get("timeout", 30))
            return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
        except (OSError, subprocess.SubprocessError) as e:
            return 1, "", str(e)

    if g("rev-parse", "--is-inside-work-tree")[1] != "true" or g("remote", "get-url", "origin")[0]:
        return [], False
    up = "refs/remotes/origin/" + trunk
    if fetch:
        rc, _, err = g("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (trunk, up), timeout=25)
        if rc:
            return ["CHECKOUT: could not fetch origin (%s): this checkout may be on old code." % (err.splitlines() or ["?"])[-1][:160]], False
    if g("rev-parse", "-q", "--verify", up)[0]:
        return [], False
    branch = g("symbolic-ref", "-q", "--short", "HEAD")[1]
    behind = int(g("rev-list", "--count", "HEAD.." + up)[1] or 0)
    own = int(g("rev-list", "--count", up + "..HEAD")[1] or 0)
    if not behind:
        return [], False
    newest = g("log", "-1", "--format=%h %cs %s", up)[1][:90]
    what = "%d newer commit%s on origin/%s (newest %s)" % (behind, "" if behind == 1 else "s", trunk, newest)
    dirty = bool(g("status", "--porcelain", "--untracked-files=no")[1]) or any(
        os.path.exists(os.path.join(g("rev-parse", "--absolute-git-dir")[1] or os.path.join(root, ".git"), f)) for f in ("MERGE_HEAD", "REBASE_HEAD", "rebase-merge", "rebase-apply"))
    here = "branch %s" % branch if branch else "a detached HEAD"
    if not own:                                   # the trunk itself, or a branch merged into it: nothing of its own
        if dirty:
            return ["CHECKOUT: %s is behind: %s. Not moved: it has uncommitted changes; commit or stash them, then "
                    "`git checkout %s && git merge --ff-only origin/%s`." % (here, what, trunk, trunk)], True
        if branch != trunk:
            # CR-cl53: no commit of its own is not "merged": a part's new worktree branch or a review's detached HEAD
            # looks the same, and switching it would put its work on the trunk. Only the trunk moves by itself.
            return ["CHECKOUT: %s is behind: %s; it has no commit of its own: `git checkout %s && git merge --ff-only "
                    "origin/%s` if it is done (not switched: it may be a new branch)." % (here, what, trunk, trunk)], False
        if not move or "/.claude/worktrees/" in os.path.abspath(root).replace(os.sep, "/") + "/":
            return ["CHECKOUT: %s is behind: %s." % (here, what)], True
        rc, _, err = g("merge", "-q", "--ff-only", up)
        if rc:
            return ["CHECKOUT: %s is behind (%s) and could not be moved (`git merge --ff-only origin/%s`: %s): do it by "
                    "hand." % (here, what, trunk, (err.splitlines() or ["?"])[-1][:160])], True
        return ["CHECKOUT: moved %s forward: %s." % (trunk, what)], False
    last = int(g("log", "-1", "--format=%ct", "HEAD")[1] or now)
    trunk_last = int(g("log", "-1", "--format=%ct", up)[1] or 0)
    age = int((now - last) // 86400)
    if branch == trunk:
        return ["CHECKOUT: %s has %d commit%s of its own not on origin, and is behind: %s. Not moved: `git pull --no-rebase`, "
                "then push." % (trunk, own, "" if own == 1 else "s", what)], True
    if age >= days and trunk_last > last:
        return ["CHECKOUT: %s is stale: no commit for %d days while %s moved: %s. Not moved (%d commit%s of its own%s): merge "
                "the trunk (`git merge --no-edit origin/%s`) or finish it, before you work here." % (
                    here, age, trunk, what, own, "" if own == 1 else "s", ", uncommitted changes" if dirty else "", trunk)], True
    return ["CHECKOUT: %s is behind its trunk: %s; its %d commit%s are its own: merge `origin/%s` before you build on what "
            "changed there." % (here, what, own, "" if own == 1 else "s", trunk)], False


def checkout_fresh_once(session=None, root=None, now=None):
    """Once a session (the SessionStart hook or its first resume, whichever comes first): fetch and move. Later calls
    look again without fetching and repeat only a line that still asks something. A web clone is fresh: nothing."""
    if not _rule("checkout_refetch") or str(os.environ.get("KIT_REMOTE") or os.environ.get("AGY_REMOTE") or "").lower() in ("1", "true", "yes"):
        return [], False
    root = root or ROOT
    now = now or time.time()
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(session or os.environ.get("CLAUDE_CODE_SESSION_ID")
                                                  or os.environ.get("KIT_SESSION_ID") or ""))
    d = os.path.join(root, ".kit", "run", "fresh")
    mark = os.path.join(d, (sid or "_nosession") + ".done")
    try:
        first = not os.path.exists(mark) or (not sid and now - os.path.getmtime(mark) > 600)
    except OSError:
        first = True
    if not first:
        lines, blocked = checkout_fresh(root=root, fetch=False, move=False, now=now)
        return (lines, blocked) if blocked else ([], False)
    lines, blocked = checkout_fresh(root=root, now=now)
    try:
        os.makedirs(d, exist_ok=True)
        with open(mark, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError:
        pass
    return lines, blocked


# signal: the call's own exit decides; the timeout only stops a call that hangs on the network
def _git_run(*args, cwd=None, timeout=60):
    return subprocess.run(["git", "-C", cwd or ROOT] + list(args), capture_output=True, text=True, timeout=timeout)


def _trains_mark(trains, pid, post, session, prompt_rel):
    """The Trains card's rows with this part running (its row made under its train's root when missing)."""
    rows = [dict(r) for r in (trains.get("rows") or []) if isinstance(r, dict)]
    by = {str(r.get("part")): r for r in rows}
    part = str(post.get("part") or pid)
    root = "P-" + _norm_train(post.get("train") or "") if str(post.get("train") or "").strip() else ""
    if root and root not in by:
        by[root] = {"part": root, "parent": "", "also": [], "children": [], "post": "", "prompt": "", "session": "",
                    "state": "idle", "store": []}
        rows.append(by[root])
    row = by.get(part)
    if row is None:
        row = {"part": part, "parent": root, "also": [], "children": [], "post": pid, "prompt": "", "session": "",
               "state": "idle", "store": []}
        rows.append(row)
        by[part] = row
    row.update({"post": pid, "session": session, "state": "running", "prompt": prompt_rel or row.get("prompt") or ""})
    if post.get("runner"):
        row["runner"] = post["runner"]
    par = by.get(str(row.get("parent") or ""))
    if par is not None:
        par["children"] = list(par.get("children") or [])
        if part not in par["children"]:
            par["children"].append(part)
        if par.get("state") not in ("you", "done"):
            par["state"] = "running"                     # a root runs while one of its parts does (kit_cards rule)
    out = dict(trains)
    out["rows"] = rows
    out["updated_at"] = _now_z()
    return out


def _local_update(url, token, coll, did, fields):
    """Merge fields into a document of the local board (pinned to the version read): the copy the scripts use."""
    d = _board_request(url, "doc/%s/%s" % (coll, urllib.parse.quote(did, safe="")), token=token)
    if not d.get("exists", True) or not isinstance(d.get("data"), dict):
        return None
    data = dict(d["data"])
    data.update(fields(data) if callable(fields) else fields)
    _board_request(url, "db/batch", {"writes": [{"op": "set", "collection": coll, "doc_id": did, "data": data,
                                                 "if_version": d.get("version", 0)}]}, token=token)
    return data


def _prompt_problem(rel):
    if not os.path.isfile(os.path.join(ROOT, rel)):
        return "no prompt %s: write it (kit.py step new writes it) and commit it" % rel
    if _git_run("ls-files", "--error-unmatch", rel).returncode != 0:
        return "the prompt %s is not committed: commit it first (a part starts from git, not from this folder)" % rel
    if _git_run("diff", "--quiet", "HEAD", "--", rel).returncode != 0:
        return "the prompt %s has changes not committed: commit them first" % rel
    return None


def _worktree_for(branch):
    """The worktree path of a branch, from `git worktree list`, or None."""
    r = _git_run("worktree", "list", "--porcelain")
    cur = None
    for line in (r.stdout or "").splitlines():
        if line.startswith("worktree "):
            cur = line[9:]
        elif line.strip() == "branch refs/heads/%s" % branch and cur:
            return cur
    return None


def _make_worktree(branch, base, reset=False):
    """A worktree for the part on `branch`, made from the current branch (which carries .kit, the hooks and the
    prompt; `claude -w` would start from main). An existing one is reset to the current branch only when it is clean
    and holds no commit of its own (or --reset). Returns (path, error)."""
    path = _worktree_for(branch)
    if path:
        if _git_run("status", "--porcelain", cwd=path).stdout.strip():
            return None, "worktree %s (branch %s) has uncommitted work: commit or keep it, then launch again" % (path, branch)
        own = _git_run("rev-list", "--count", "%s..%s" % (base, branch)).stdout.strip()
        if own not in ("", "0") and not reset:
            return None, ("branch %s has %s commits of its own: continue that part from its branch, or launch with "
                          "--reset to start it again from %s" % (branch, own, base))
        r = _git_run("reset", "-q", "--hard", base, cwd=path)
        return (path, None) if r.returncode == 0 else (None, r.stderr.strip())
    path = os.path.join(ROOT, ".claude", "worktrees", branch)
    exists = _git_run("rev-parse", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0
    if exists:
        own = _git_run("rev-list", "--count", "%s..%s" % (base, branch)).stdout.strip()
        if own not in ("", "0") and not reset:
            return None, ("branch %s has %s commits of its own: continue that part from its branch, or launch with "
                          "--reset to start it again from %s" % (branch, own, base))
    r = _git_run("worktree", "add", "-q", "-B", branch, path, base)
    return (path, None) if r.returncode == 0 else (None, r.stderr.strip() or "git worktree add failed")


def _prepare_agy_branch(branch, base, reset=False, take=False):
    """R7: prepare or adopt `branch` for an agy subagent (`Workspace=\"share\"`) without switching the orchestrator's
    working tree or locking `branch` in a `.claude/worktrees/` checkout. Returns (status, error)."""
    if _git_run("remote", "get-url", "origin").returncode == 0:
        _git_run("fetch", "-q", "origin", branch, timeout=20)
    has_local = _git_run("rev-parse", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0
    has_remote = _git_run("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch).returncode == 0
    wt = _worktree_for(branch)
    if reset:
        if wt:
            dirty = [ln for ln in _git_run("status", "--porcelain", cwd=wt).stdout.splitlines()
                     if not ln[3:].strip().startswith(".kit/run/")]
            if dirty:
                return None, "worktree %s (branch %s) has uncommitted work: commit or keep it, then launch again" % (wt, branch)
            r = _git_run("reset", "-q", "--hard", base, cwd=wt)
        else:
            r = _git_run("branch", "-f", branch, base)
        return ("reset", None) if r.returncode == 0 else (None, (r.stderr or r.stdout).strip() or "git branch reset failed")
    if not has_local:
        start = ("origin/" + branch) if has_remote else base
        r = _git_run("branch", branch, start)
        if r.returncode != 0:
            return None, (r.stderr or r.stdout).strip() or "git branch failed"
        return ("adopted_remote" if has_remote else "created"), None
    if has_remote and not wt:
        loc_sha = _git_run("rev-parse", "refs/heads/" + branch).stdout.strip()
        rem_sha = _git_run("rev-parse", "refs/remotes/origin/" + branch).stdout.strip()
        if loc_sha != rem_sha and _git_run("merge-base", "--is-ancestor", "refs/heads/" + branch, "refs/remotes/origin/" + branch).returncode == 0:
            r = _git_run("branch", "-f", branch, "refs/remotes/origin/" + branch)
            if r.returncode != 0:
                return None, (r.stderr or r.stdout).strip() or "git branch fast-forward failed"
            return "adopted_remote", None
    own = _git_run("rev-list", "--count", "%s..%s" % (base, branch)).stdout.strip()
    if own in ("", "0") and not wt:
        r = _git_run("branch", "-f", branch, base)
        if r.returncode != 0:
            return None, (r.stderr or r.stdout).strip() or "git branch update failed"
        return "prepared", None
    return "adopted", None


def _github_url():
    c = _kit_config()
    gh = str((c.get("kit") or {}).get("github") or c.get("github") or "")
    if gh:
        return gh if gh.startswith("http") else "https://github.com/%s" % gh
    u = _git_run("remote", "get-url", "origin").stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", u) or re.search(r"/git/([^/]+/[^/]+?)(?:\.git)?$", u)
    return "https://github.com/%s" % m.group(1) if m else u


def _find_attached_post(pid):
    """(board row, post) of a post on an attached board, else (None, None) (CL32: O53's launch from Harmonize found no
    post for a step under repos/board/posts)."""
    try:
        shown, _ = _attached_boards()
    except Exception:
        shown = []
    for rid in sorted(os.path.basename(d) for d in glob.glob(os.path.join(_art_dir(), "in", "repos", "*"))):
        f = os.path.join(_art_dir(), "in", "repos", rid, "posts", pid + ".json")   # the pulled Artifact copy itself
        doc = _read_json(f)
        if isinstance(doc, dict) and isinstance(doc.get("data"), dict) and "id" in doc:
            doc = doc["data"]
        if isinstance(doc, dict) and _repo_id(rid) not in {_repo_id(_kit_config().get("project") or "")}:
            b = next((x for x in shown if x["id"] == _repo_id(rid)), None)
            if b is None:
                row = next((r for r in _attached_rows() if r["id"] == _repo_id(rid)), {"id": _repo_id(rid), "name": rid, "github": ""})
                up = os.path.dirname(ROOT)
                gh = (row.get("github") or "").split("/")[-1]
                clone = next((os.path.abspath(c) for c in (row.get("path"), os.path.join(up, gh) if gh else None,
                              os.path.join(up, rid)) if c and os.path.isdir(os.path.join(c, ".git")) and os.path.abspath(c) != ROOT), None)
                b = dict(row, clone=clone, posts={pid: doc})
            return b, doc
    for b in shown:
        p = (b.get("posts") or {}).get(pid)
        if isinstance(p, dict):
            return b, p
    return None, None


def _prompt_branch(clone, pid, g):
    """CL38: the prompt goes on the clone's trunk when its owner gave the standing permission to push it (no
    `part-<post>` branch left behind, 40 of them on anlonlt/board by CL38); else on `part-<post>` as before. Never
    when the clone's local trunk holds commits origin does not have (checkout -B would drop them)."""
    k = (_read_json(os.path.join(clone, ".kit", "config.json")) or {}).get("kit") or {}
    trunk = str(k.get("main_branch") or "main")
    if k.get("trunk_push"):
        g("fetch", "-q", "origin", trunk)
        local = g("rev-parse", "--verify", "--quiet", "refs/heads/" + trunk).returncode == 0
        if g("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + trunk).returncode == 0 and (
                not local or g("merge-base", "--is-ancestor", trunk, "origin/" + trunk).returncode == 0):
            return trunk
    return "part-%s" % _slug(pid, 60)


def _launch_attached(pid, b, post, session_id=None, model=None, web=None, reset=False, cli=None, take=False):
    """Launch a step of an attached board from its own clone (the kit way, no hand step): the prompt this project
    wrote goes on a `part-<post>` branch of that clone (committed, pushed), then that clone's kit.py launch runs with
    the post, no seeded board and no board-mirror push (KIT_ATTACHED_CLONE), and the consuming projects to test on."""
    out = {"ok": False, "post": pid, "board": b["id"], "part": str(post.get("part") or pid)}
    clone = b.get("clone")
    if not clone or not os.path.isfile(os.path.join(clone, ".kit", "kit.py")):
        gh = b.get("github") or "<owner>/%s" % b["id"]
        return dict(out, error="step %s is on board %s, which has no clone here with the kit: `git clone https://github.com/%s "
                    "%s` (read-only is enough, nothing to attach: a launch whose push is refused carries the prompt in its start message, "
                    "CL40), then launch again" % (pid, b["id"], gh, os.path.join(os.path.dirname(ROOT), gh.split("/")[-1])))
    rel = "docs/prompts/%s.md" % pid
    mine = os.path.join(ROOT, rel)

    def g(*a, **kw):
        # signal: git's own exit decides; the timeout only stops a git call that hangs on the network
        return subprocess.run(["git", "-C", clone] + list(a), capture_output=True, text=True, timeout=kw.get("timeout", 120))
    branch = _prompt_branch(clone, pid, g)
    if not session_id:
        has_task = bool(str(post.get("task") or "").strip()) or not os.path.isfile(mine)
        text = _render_step_prompt(pid, post, cli=cli, path=mine if os.path.isfile(mine) else None) if has_task else None
        if text is not None and (not os.path.isfile(mine) or _read_text(mine) != text):   # CL54: from the post as it is now
            os.makedirs(os.path.dirname(mine), exist_ok=True)
            with open(mine, "w", encoding="utf-8") as fh:
                fh.write(text)
        why = circle_gate(b.get("posts") or {}, pid, post, mine if os.path.isfile(mine) else os.path.join(clone, rel))
        if why:
            return dict(out, error=why)
    restore = []      # the branch the clone was on: it goes back there whatever happens
    try:
        return _launch_in_clone(pid, b, post, clone, rel, mine, branch, g, out, restore, session_id, model, web, reset, take, cli=cli)
    finally:
        if restore:
            g("checkout", "-q", restore[0])


# CL40: a push refused for want of access (the session's repository set, GitHub 403, no credentials), not a network fault
_PUSH_DENIED = re.compile(r"authorized repository set|permission to \S+ denied|permission denied|"
                          r"(?:returned error|http|status)\W{0,3}403\b|\b403 forbidden|not authorized|"
                          r"authentication failed|could not read username|access denied|write access", re.I)


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _inline_prompt(text, rel, body):
    """CL40: the create_session prompt that carries the prompt's full text (the board could not be pushed): the new
    session commits it to `rel` on its branch first, so the step still starts from git."""
    m = re.match(r"Your prompt is (?:%s: .*?do it|printed by `[^`]*`: run it and do it)\.\s*" % re.escape(rel), text)
    rest = text[m.end():].strip() if m else ""
    return ("Your prompt follows; first commit it to %s on your branch (it could not be pushed to the board), then read "
            "it and do it.%s\n\n<prompt path=\"%s\">\n%s\n</prompt>" % (rel, (" " + rest) if rest else "", rel, body.rstrip()))


def _launch_in_clone(pid, b, post, clone, rel, mine, branch, g, out, restore, session_id, model, web, reset, take=False, cli=None):
    inline = None

    def stale():   # CL54: the clone's prompt is missing or differs from the one this post makes now
        there = os.path.join(clone, rel)
        return os.path.isfile(mine) and (not os.path.isfile(there) or _read_text(there) != _read_text(mine))
    if not session_id and (not os.path.isfile(os.path.join(clone, rel)) or stale()):
        if not os.path.isfile(mine):
            return dict(out, error="no prompt %s here or in %s: plan the step first (`kit.py step new --board %s`)" % (rel, clone, b["id"]))
        dirty = g("status", "--porcelain", "--untracked-files=no").stdout.strip()
        if dirty:     # O53: never switch a checkout that holds someone's work
            return dict(out, error="the clone %s has uncommitted changes (%s): commit or stash them there, then launch "
                        "again; the launch puts the prompt on its own branch and comes back" % (clone, dirty.splitlines()[0][:80]))
        orig = g("symbolic-ref", "-q", "--short", "HEAD").stdout.strip() or g("rev-parse", "HEAD").stdout.strip()
        g("fetch", "-q", "origin")
        trunk = next((r for r in ("origin/main", "origin/master") if g("rev-parse", "--verify", "--quiet", r).returncode == 0), "HEAD")
        has = g("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch).returncode == 0
        r = g("checkout", "-B", branch, ("origin/" + branch) if has else trunk)
        restore.append(orig)
        if r.returncode != 0:
            return dict(out, error="could not check out %s in %s: %s" % (branch, clone, (r.stderr or r.stdout).strip()[:300]))
        made = stale()
        if made:
            os.makedirs(os.path.dirname(os.path.join(clone, rel)), exist_ok=True)
            shutil.copyfile(mine, os.path.join(clone, rel))
            g("add", rel)
            r = g("commit", "-q", "-m", "prompt(%s): generated from post %s" % (out["part"], pid))
            if r.returncode != 0:
                return dict(out, error="could not commit the prompt in %s: %s" % (clone, (r.stderr or r.stdout).strip()[:300]))
        r = g("push", "-q", "-u", "origin", branch, timeout=180)
        if r.returncode != 0:
            why = (r.stderr or r.stdout).strip()
            if not _PUSH_DENIED.search(why):
                if made:          # O57: a failed push never leaves the clone's branch ahead of origin
                    g("reset", "-q", "--hard", "HEAD~1")
                return dict(out, error="could not push %s of %s (the new session clones it): %s" % (
                    branch, b.get("github") or clone, why[:300]))
            # CL40: a read-only clone (a public board, no push access): the prompt rides in the start message
            inline = {"denied": why[:300], "made": made, "text": _read_text(mine),
                      # O57: the session starts from origin/<branch> when it exists (it may hold earlier work), else the trunk
                      "trunk": branch if has else (trunk.split("/", 1)[-1] if trunk.startswith("origin/") else "main")}
    pf = os.path.join(clone, ".kit", "run", "launch-post-%s.json" % _slug(pid, 60))
    os.makedirs(os.path.dirname(pf), exist_ok=True)
    me = _github_url().replace("https://github.com/", "")
    write_doc(pf, dict(post, consumers=[c.get("github") or c.get("name") for c in consumers(post.get("consumers"))] +
                       ([me] if me and "/" in me and me not in (post.get("consumers") or []) else [])))
    cmd = [sys.executable, "-I", os.path.join(clone, ".kit", "kit.py"), "launch", pid, "--json", "--post-file", pf]
    if session_id:
        cmd += ["--session-id", session_id]
    if model:
        cmd += ["--model", model]
    if reset:
        cmd.append("--reset")
    if take:
        cmd.append("--take")
    if cli:
        cmd += ["--cli", cli]
    if web is True:
        cmd.append("--web")
    elif web is False:
        cmd.append("--cli-run")
    env = dict(os.environ, KIT_ATTACHED_CLONE="1", KIT_HOST_ROOT=ROOT)
    for k in ("KIT_BOARD_URL", "KIT_BOARD_TOKEN", "KIT_BOARD_REPO"):
        env.pop(k, None)               # the clone's own local copy, never this project's board
    try:
        r = subprocess.run(cmd, cwd=clone, capture_output=True, text=True, timeout=600, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return dict(out, error="the launch in %s did not run: %s" % (clone, e))
    finally:
        if inline and inline["made"]:   # the prompt commit could not leave this clone: never keep it on a branch origin lacks
            g("reset", "-q", "--hard", "HEAD~1")
    try:
        res = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        return dict(out, error="the launch in %s answered no result: %s" % (clone, (r.stderr or r.stdout).strip()[-400:]))
    res["attached"] = {"id": b["id"], "clone": clone}
    for k in ("batches", "need_pin", "push_error", "board", "dropped", "files"):
        res.pop(k, None)              # the clone's own copy was never loaded: its push text would only mislead
    if not res.get("ok"):
        return res
    if inline:
        res["prompt_inline"] = {"reason": inline["denied"]}
        res.pop("warning", None)      # "branch not pushed": expected, the session starts from the trunk
        cs = res.get("create_session")
        if isinstance(cs, dict):
            cs["source_revision"] = inline["trunk"]
            cs["prompt"] = _inline_prompt(cs.get("prompt") or "", rel, inline["text"])
            launch_mark(pid, cs["prompt"], inline=rel)      # the orchestrator guard lets out this very text and no other
    # the post on the Artifact (repos/<id>/posts) and this copy of it: one ArtifactData update, pinned to the version
    # the last pull saw, so the board shows the launch (the orchestrator guard lets this file through)
    fields = {"status": "in progress", "session_id": res.get("session_id"), "branch": res.get("branch"),
              "updated_at": _now_z()}
    if res.get("runner"):
        fields["runner"] = res["runner"]
    if not post.get("launched_at"):
        fields["launched_at"] = fields["updated_at"]
    pulled = _read_json(os.path.join(_art_dir(), "in", "repos", b["id"], "posts", pid + ".json")) or {}
    fp = os.path.join(os.path.abspath(_art_dir()), "out", "repos", b["id"], "posts", pid + ".json")
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    write_doc(fp, fields)
    w = {"action": "update", "url": artifact_url() or "<the Artifact's url>", "collection": "repos/%s/posts" % b["id"],
         "doc_id": pid, "file_path": fp}
    if isinstance(pulled.get("version"), int):
        w["if_version"] = pulled["version"]
    res["artifact_write"] = w
    try:
        url, token = local_board_url(), _resolve_board_token(None)
        cur = _board_request(url, "doc/posts/%s?repo=%s" % (urllib.parse.quote(pid, safe=""), urllib.parse.quote(b["id"])), token=token)
        if cur.get("exists"):
            _board_request(url, "doc/posts/%s?repo=%s" % (urllib.parse.quote(pid, safe=""), urllib.parse.quote(b["id"])),
                           {"data": dict(cur["data"], **fields)}, token=token, method="PUT")
    except Exception:
        pass
    return res


def _launch_posts(post):
    """The posts the circle check reads: the board's copy here (none: nothing to show, the launch goes on)."""
    try:
        return _all_posts()
    except Exception:
        return {}


# The runners `kit.py launch` starts itself; any other (lmarena, claude-chrome, owner...) takes the step as its card.
LAUNCH_RUNNERS = ("", "agy", "claude", "claude-cli", "claude-web", "cli", "web", "local", "computer", "cloud", "scheduled")
# measured: 2026-12-04, the board's events come p90 10.7 minutes apart while people work, and step branches get a
# checkpoint p90 every 0.41 h (measure_limits.py board_gaps, step_quiet): 30 minutes with no sign is past both
CLAIM_MIN = 30           # a session that gave no sign of life for this long is quiet (as in resume)


def _my_person(url=None, token=None):
    """(the person this session works for, the people of this board): the board's own answer to this token, else
    $KIT_PERSON, else the owner."""
    me = {}
    try:
        me = _board_request(url or local_board_url(), "me", token=_resolve_board_token(token)) or {}
    except Exception:
        pass
    people = {"owner"} | {str(c.get("id")) for c in me.get("collaborators") or [] if isinstance(c, dict) and c.get("id")}
    return str(os.environ.get("KIT_PERSON") or me.get("id") or "owner"), people


def _mins_since(stamp):
    last = _utc(str(stamp or ""))
    if not last:
        return None
    return max(0, int((datetime.now(timezone.utc) - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ")
                       .replace(tzinfo=timezone.utc)).total_seconds() // 60))


def _saved_mins(branch):
    """Minutes since a session last saved its work on wip/<branch> at GitHub (None: never, or not reachable): the sign
    of life every platform shares, newer than this copy of the board."""
    # CL55: a part's saves are checkpoint commits on its branch itself, another session's on wip/<branch>: the newest counts
    best = None
    for src in ("wip/" + branch, branch):
        ref = "refs/remotes/origin/" + src
        try:
            _git_run("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (src, ref), timeout=20)
            t = _git_run("log", "-1", "--format=%ct", ref, timeout=10)
            if t.returncode == 0 and t.stdout.strip() and (src != branch or _git_run("log", "-1", "--format=%s", ref).stdout.startswith("checkpoint(")):
                m = max(0, int((time.time() - int(t.stdout.strip())) // 60))
                best = m if best is None else min(best, m)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return best


def _public_board_base(url):
    """The board's address from outside this computer: $KIT_FUNNEL_URL, `kit.funnel_url`, the Tailscale funnel that
    points at this board's port, else the board's own address ('' when none)."""
    k = _kit_config().get("kit") or {}
    got = str(os.environ.get("KIT_FUNNEL_URL") or k.get("funnel_url") or "").rstrip("/")
    if got:
        return got
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "notify.py"), os.path.join(here, "..", "kit", "notify.py")):
        if os.path.isfile(path) and shutil.which("tailscale"):
            try:
                spec = importlib.util.spec_from_file_location("kit_notify_link", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                port = urllib.parse.urlsplit(url).port
                ft = mod.funnel_target(mod.funnel_status(max_age=0), port)
                if ft:
                    return ft[0]
            except Exception:
                pass
            break
    return str(url or "").rstrip("/")


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): a link for
# an outside AI lasts 72 h, past nine steps in ten
def outside_link(pid, url=None, token=None, hours=72):
    """CL56: the one link an outside AI (a runner card: lmarena, antigravity-web, claude-chrome...) gets for a step:
    the board's invite scoped to its post, `/_invite/<token>.md`: how to attach files to the post (its drop box) and
    write its result come first. {"link": ...} or {"error": ...}."""
    url = url or local_board_url()
    try:
        r = _board_request(url, "shares", {"post_id": pid, "ttl_hours": hours, "allow_write": True, "max_submissions": 20},
                           token=_resolve_board_token(token))
    except Exception as e:
        return {"error": "no link: the board at %s did not answer (%s)" % (url, str(e)[:120])}
    base = _public_board_base(url)
    out = {"link": base + (r.get("invite") or "/_invite/%s.md" % r.get("token")), "expires_at": r.get("expires_at")}
    if re.match(r"^https?://(127\.|localhost|0\.0\.0\.0|\[::1\])", base):
        out["warning"] = "this address is this computer's own: start the funnel (or set kit.funnel_url) so the runner can reach it"
    return out


def step_holder(pid, p, me=None, people=(), alive=None, saved=None, session=None):
    """Who holds this step besides the one asking, as text ('' : nobody). From what the post already carries: `for` and
    `working_by` (people), `runner` (who executes it), `session_id` (the session on it)."""
    runner = str(p.get("runner") or "").strip().lower()
    if runner not in LAUNCH_RUNNERS:
        return "it is %s's: its card, not a session to launch (`runner`)" % runner
    person, busy = post_person(p), str(p.get("working_by") or "").strip()
    if me:
        if busy and busy != me:
            return "@%s is working on it (`working_by`)" % busy
        if person and person != me and person in people:          # a role (designer, reviewer) holds nothing
            return "it is @%s's (`for`)" % person
    sess = str(p.get("session_id") or "").strip()
    if session and sess == session:
        return ""
    quiet = [m for m in (_mins_since(p.get("updated_at")), _mins_since(p.get("launched_at")), saved) if m is not None]
    quiet = min(quiet) if quiet else None
    if step_state(p) != "running" or not sess:
        return ("a session saved work on its branch %d min ago, though this copy of the board shows none on it: "
                "update the board first" % saved) if saved is not None and saved < CLAIM_MIN and step_state(p) == "idle" else ""
    if sess.startswith("pending"):
        m = _mins_since(p.get("launched_at"))
        return ("its launch was prepared %d min ago: finish it with `launch %s --session-id <the id create_session returned>`"
                % (m, pid)) if m is not None and m < 10 else ""
    if alive is not None and sess in alive:
        return "session %s is running on this computer" % sess
    state, life = session_life(p, alive)                  # CL64: its heartbeat, or the web record of list_sessions
    if state in ("running", "idle"):
        return "session %s is on it (%s)" % (sess, life)
    if state == "not running" and sess.startswith("session_") and (saved is None or saved >= CLAIM_MIN):
        return ""                            # list_sessions says it failed: continue it or start again
    if saved is None or saved >= CLAIM_MIN:
        if alive is not None and not sess.startswith("session_") and _launch_traces(pid, p):
            return ""                        # it started on this computer and no longer runs: continue or start again
    seen = "no sign of life dated" if quiet is None else "last sign of life %d min ago" % quiet
    return "session %s is on it (%s)%s" % (sess, seen, ": check it with list_sessions" if sess.startswith("session_") else "")


def _continue_worktree(branch, base):
    """CL17: a worktree on the part's own branch, as it was left (its commits, and its uncommitted files when the old
    worktree is still there): never reset. A branch only on origin is taken from there. No branch: a fresh one."""
    path = _worktree_for(branch)
    if path and os.path.isdir(path):
        return path, None
    _git_run("worktree", "prune")
    path = os.path.join(ROOT, ".claude", "worktrees", branch)
    if _git_run("rev-parse", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0:
        r = _git_run("worktree", "add", "-q", path, branch)
    else:
        _git_run("fetch", "-q", "origin", branch, timeout=120)
        if _git_run("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch).returncode != 0:
            return _make_worktree(branch, base)
        r = _git_run("worktree", "add", "-q", "-b", branch, path, "origin/" + branch)
    return (path, None) if r.returncode == 0 else (None, r.stderr.strip() or "git worktree add failed")


def checklist(p):
    """CL17: a part's checklist is its post's pieces (`kit.py sub`): {done, of, doing, next} or None (no pieces)."""
    rows = [x for x in pieces_of(p) if x.get("status") != "dropped"]
    if not rows:
        return None
    doing = [x for x in rows if x.get("status") == "doing"]
    todo = [x for x in rows if x.get("status") not in ("done", "doing")]
    return {"done": sum(x.get("status") == "done" for x in rows), "of": len(rows),
            "doing": ("%d. %s" % (doing[0]["n"], doing[0]["title"])) if doing else "",
            "next": ("%d. %s" % (todo[0]["n"], todo[0]["title"])) if todo else ""}


def checklist_text(p):
    c = checklist(p)
    if not c:
        return ""
    return "checklist %d/%d done%s%s" % (c["done"], c["of"], (" · doing: %s" % _short(c["doing"], 70)) if c["doing"] else "",
                                          (" · next: %s" % _short(c["next"], 70)) if c["next"] else "")


def continue_text(p, branch):
    """What a relaunched part is told after its prompt line (CL17)."""
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
    c = checklist(p)
    return (" You continue a part that stopped (crash or closed session): continue from the checklist in your post "
            "(`kit.py sub`%s); your branch `%s` has your work%s. Do not start again." % (
                ("; next: %s" % (c["doing"] or c["next"])) if c and (c["doing"] or c["next"]) else "", branch,
                (" (last checkpoint %s, %s)" % (ck.get("sha"), str(ck.get("at") or "")[:16].replace("T", " "))) if ck.get("sha") else ""))


WAIT_RE = re.compile(r"\b(wait(s|ing)? (on|for) (the )?owner|asks? the owner|held for (the )?owner|needs the owner)\b", re.I)


def waits_on_owner(pid, p, posts=None):
    """CL17: why this step is waiting on the owner ('' : it is not), so a crashed part is relaunched without asking only
    when nothing of his is pending: its column (question / todo), its status, or an open question post naming it."""
    if step_state(p) == "you":
        return "its column is %s" % p.get("column")
    st = str(p.get("status") or "")
    if WAIT_RE.search(st) or p.get("waits_on_owner"):
        return "its status: %s" % _short(st or "waits_on_owner", 60)
    part = str(p.get("part") or "")
    for qid, q in (posts or {}).items():
        if qid == pid or not isinstance(q, dict) or q.get("column") != "question" or step_state(q) != "you" or q.get("removed"):
            continue
        if q.get("parent") == pid or q.get("post") == pid or (len(part) >= 3 and re.search(
                r"(?<![\w-])%s(?![\w])" % re.escape(part), str(q.get("title") or ""))):
            return "question `%s` is open" % qid
    return ""


def _transcript_of(sess):
    """A Claude Code transcript of this session id on this machine, or ''."""
    if not sess or not re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-", sess):
        return ""
    hits = glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", sess + ".jsonl"))
    return hits[0] if hits else ""


def relaunch_lines(pid, p, posts=None, unknown=False):
    """CL17: under a step whose session is not running: its last checkpoint, its checklist, and the relaunch line (or why
    it waits on the owner). `unknown`: a web session whose life only get_session knows."""
    out = []
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else None
    if ck and ck.get("sha"):
        out.append("  last checkpoint `%s` on `%s` (%s, %s)" % (ck["sha"], ck.get("branch") or p.get("branch") or "?",
                   str(ck.get("at") or "")[:16].replace("T", " "), "pushed" if ck.get("pushed") else "NOT pushed"))
    cl = checklist_text(p)
    out.append("  " + (cl or "no checklist: its branch's commits say where it is"))
    wait = waits_on_owner(pid, p, posts)
    if wait:
        out.append("  waits on the owner (%s): do not relaunch; his answer first" % wait)
        return out
    out.append("  relaunch: `python3 -I .kit/kit.py launch %s --continue`" % pid)   # RED-LR1: the web caveat is said
    #                                                       once, under the trains (TRAIN_NOTES), not under each step
    tr = _transcript_of(str(p.get("session_id") or ""))
    if tr:
        out.append("  or here, same machine, its transcript still exists: `claude --resume %s`" % p["session_id"])
    return out


def nothing_to_continue(post, branch, root=None):
    """Why a stopped step has no work left, or "": its branch is already in the trunk with no commit of its own, or
    every test file its post names is gone from the trunk (its code was replaced). The history is fetched whole first:
    a shallow clone says a landed commit is not in the trunk (2026-12-04)."""
    root = root or ROOT
    if step_state(post) == "done":                # LR1: the post says done; git is read below for what it says landed
        return "its post says %s: it is finished (start a new step for what is left)" % (post.get("status") or "done")
    trunk = "origin/" + ((_kit_config().get("kit") or {}).get("main_branch") or "main")
    if _git(root, "rev-parse", "--is-shallow-repository", text=True).stdout.strip() == "true":
        _git(root, "fetch", "-q", "--unshallow", "origin")
    for key in ("landed", "review_commit"):       # LR1: a commit the post names, looked up in git, not taken on trust
        sha = str(post.get(key) or (post.get("proof") or {}).get("sha") or "").strip() if key == "landed" else str(post.get(key) or "").strip()
        if re.fullmatch(r"[0-9a-f]{7,40}", sha) and _git(root, "merge-base", "--is-ancestor", sha, trunk).returncode == 0 \
                and _git(root, "rev-list", "--count", "%s..%s" % (trunk, "origin/" + branch), text=True).stdout.strip() in ("", "0"):
            return "its %s commit %s is in %s and its branch has nothing newer (landed)" % (key, sha[:8], trunk)
    for ref in ("origin/" + branch, branch):
        if branch and _git(root, "rev-parse", "--verify", "-q", ref + "^{commit}").returncode == 0:
            if _git(root, "merge-base", "--is-ancestor", ref, trunk).returncode == 0:
                return "its branch %s is already in %s (landed)" % (branch, trunk)
            break
    arts = post.get("artifacts") if isinstance(post.get("artifacts"), list) else []
    tests = [str(a.get("path") if isinstance(a, dict) else a) for a in arts]
    tests = [t for t in tests if t.startswith("tests/") and t.endswith(".py")]
    if tests and all(_git(root, "cat-file", "-e", "%s:%s" % (trunk, t)).returncode != 0 for t in tests):
        return "none of its tests is in %s any more (%s): its code was replaced" % (trunk, ", ".join(tests[:3]))
    return ""


def _post_dropped(p):
    """BL1: the board says this step is dropped: its status, or its result, starts with it."""
    st, res = str(p.get("status") or "").strip().lower(), str(p.get("result") or "").strip().lower()
    return st.startswith("dropped") or res.startswith("dropped")


def launch(pid, url=None, token=None, web=None, session_id=None, model=None, reset=False, gate=True, cli=None, post_file=None,
           take=False, anyway=None, cont=False, why=""):
    """`kit.py launch <post>`: the one way a part starts (CL13, CL17, R7). Writes status in progress, session_id, runner,
    launched_at and branch on its post and marks its Trains row running (the local copy; with an attached Artifact
    board, the batch that carries both there), then starts it: CLI, `claude --bg` inside a worktree made from the
    current branch; agy, checks device capacity, prepares or adopts the step branch, and prints `invoke_subagent`;
    web, the create_session call to make (a script cannot call it), and `launch <post> --session-id <id>` once it
    answered. Refuses a prompt that is not committed."""
    url = url or local_board_url()
    token = _resolve_board_token(token)
    pl = _platform(cli)
    lmode = _rule("launcher", pl)
    run = _launcher(cli)
    if web is True or (web is None and lmode == "create_session"):
        mode = "create_session"
    elif web is False and cli is None:
        mode = "claude_bg" if (run is not None or lmode != "self") else "self"
    elif lmode == "invoke_subagent":
        mode = "invoke_subagent"
    elif lmode == "claude_bg":
        mode = "claude_bg"
    else:
        mode = "self"
    web = (mode == "create_session")
    runner = {"create_session": "claude-web", "invoke_subagent": "agy", "claude_bg": "claude-cli"}.get(mode)
    given = _read_json(post_file) if post_file else None    # CL32: the host's copy of this board's post (from the Artifact)
    if isinstance(given, dict):
        # launched for another project: no board server here (none seeded, none to auto-push); the host writes the
        # post on the Artifact with the one ArtifactData update it prints
        d, post = {"exists": True}, given
    else:
        try:
            d = _board_request(url, "doc/posts/" + urllib.parse.quote(pid, safe=""), token=token)
        except Exception as e:
            d = {"exists": False, "_error": str(e)}
        post = d.get("data") if d.get("exists", True) else None
    if not isinstance(post, dict):
        b, ap = _find_attached_post(pid)                  # a step of another repo's train (the kit's cli from Harmonize)
        if b:
            return _launch_attached(pid, b, ap, session_id=session_id, model=model, web=web, reset=reset, cli=cli, take=take)
        return {"ok": False, "post": pid, "error": "no post %s on this board%s, nor on an attached board (%s), nor in the "
                "Artifact's files (.kit/run/artifact/in/repos/<id>/posts): read it with ArtifactData `get` (that post, "
                "`out_dir` .kit/run/artifact/in), then launch again" % (pid, (" (no local board at %s)" % url) if d.get("_error") else "",
                                              ", ".join(_attached_ids()) or "none attached")}
    if not session_id and not anyway and _post_dropped(post):
        # BL1 (MAP4, 2026-12-05: relaunched at 05:10 though its post said "Dropped: replaced by MAP6" since 12-04)
        return {"ok": False, "post": pid, "error": "%s is dropped (%s): a dropped step is never launched again. If it must "
                "run, say why: `kit.py launch %s --anyway \"<why it runs again>\"`" % (
                    pid, str(post.get("result") or post.get("status") or "")[:120], pid)}
    if not runner and session_id:
        runner = "claude-web" if str(session_id).startswith("session_") else str(post.get("runner") or "")
    part = str(post.get("part") or pid)
    rel = "docs/prompts/%s.md" % pid
    branch = str(post.get("branch") or "").strip() if (session_id or take or cont) else ""
    branch = branch or _slug(part, 24)
    c = _kit_config()
    name = "%s-%s" % (_slug(c.get("project") or "project"), _slug(part, 24))
    out = {"ok": True, "post": pid, "part": part, "branch": branch, "web": web, "prompt": rel}
    if runner:
        out["runner"] = runner
    base = _git_run("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "HEAD"
    text = _launch_text(rel)
    me, people = _my_person(url, token)
    alive = _alive_sessions() if (mode == "claude_bg" or _rule("alive_check", pl) == "claude_agents") else None
    if cont and not session_id:                     # CL17: a crashed part continues on its branch, from its post's checklist
        old = str(post.get("session_id") or "")
        if old and old in (alive or ()):
            return dict(out, ok=False, error="%s's session %s still runs: nothing to continue" % (pid, old))
        state, life = session_life(post, alive) if old else ("", "")
        if state in ("running", "idle") and not anyway:   # CL64: a live web part is not relaunched
            return dict(out, ok=False, error="%s's session %s is alive (%s): nothing to continue; message it instead"
                                             % (pid, old, life))
        wait = waits_on_owner(pid, post)
        if wait:
            return dict(out, ok=False, error="%s waits on the owner (%s): answer that, then continue it" % (pid, wait))
        gone = nothing_to_continue(post, branch)
        if gone and not anyway:
            return dict(out, ok=False, error="%s has nothing to continue: %s. Close or drop it instead (the owner, "
                                             "2026-12-04: CL81 and CL67 were relaunched with nothing to do)" % (pid, gone))
        text += continue_text(post, branch)
        out["continued"] = True
    if (cont or take) and not session_id and post.get("launched_at") and not isinstance(given, dict):
        rd = redo_relaunch(pid, post=post, why=why)       # CL89: a step launched again is a redo row, by itself
        if rd and not rd.get("error"):
            out["redo"] = {k: rd[k] for k in ("fault", "kind", "minutes", "tokens")}
            if rd.get("jit"):                     # LS2: just in time, in what the orchestrator reads back
                out["redo_now"] = rd["jit"]
            if rd.get("raised"):
                out["redo"]["raised"] = rd["raised"]
            if rd.get("loop"):                    # LG1: said to the orchestrator that launches it, and on the post
                out["loop"] = rd["loop"]
                _owner_write(pid, {"loop": dict(rd["loop"], decision="pending")}, narrow=True)   # OF1: the orchestrator's field
    if not session_id and not take and not cont:
        if _rule("leader_role", pl) == "subordinate":
            # Local-leader precedence (CL82: the leader_role row, not the launch mode): while a local orchestrator's
            # lease is fresh, a step assigned to a local runner is its; and a step sharing files with a running local
            # part is refused even after the lease lapsed (a crashed local orchestrator's parts stay protected)
            prun = str(post.get("runner") or "").strip().lower()
            ldr = read_leader()
            if ldr.get("active") and prun in LOCAL_RUNNERS:
                return dict(out, ok=False, error="%s is assigned to local runner '%s' while the local orchestrator leads "
                            "(%s on %s): pick an unclaimed non-local step or pass --take" % (
                                pid, prun, ldr.get("platform") or "local", ldr.get("device") or "computer"))
            lp_chk = _launch_posts(post)
            for opid, op in lp_chk.items():
                if opid == pid or not isinstance(op, dict) or op.get("removed"):
                    continue
                if step_state(op) == "running" and str(op.get("runner") or "").strip().lower() in LOCAL_RUNNERS:
                    sh_files = _step_file_overlap(post, op)
                    if sh_files:
                        return dict(out, ok=False, error="%s shares files (%s) with running local step %s (`%s`%s): "
                                    "wait for the local orchestrator's part to finish (local takes precedence)" % (
                                        pid, ", ".join(sh_files[:4]), op.get("part") or opid, opid,
                                        "" if ldr.get("active") else "; its orchestrator's lease lapsed, the part still runs"))
        held = step_holder(pid, post, me=me, people=people, alive=alive, saved=_saved_mins(branch))
        if held:
            post_runner = str(post.get("runner") or "").strip().lower()
            if post_runner not in LAUNCH_RUNNERS and not isinstance(given, dict):
                lk = outside_link(pid, url, token)          # CL56: its card's runner gets one link, the post's invite
                if lk.get("link"):
                    return dict(out, ok=False, link_for_ai=lk["link"], error="%s is %s's card: give %s this one link (its post, "
                                "its drop box for files, its result): %s%s" % (pid, post_runner, post_runner, lk["link"],
                                (" (%s)" % lk["warning"]) if lk.get("warning") else ""))
            return dict(out, ok=False, error="%s is taken: %s. If that session ended or its person agrees, "
                        "`kit.py launch %s --take`" % (pid, held, pid))
    cons = consumers(post.get("consumers"))
    if cons:     # CL32 / R5 / R4: consumer note follows PLATFORM_RULES['real_project_run']
        rp_who = _rule("real_project_run", pl)
        if rp_who == "orchestrator":
            # CL38: a launched web session's classifier refuses add_repo unless the owner types it; parts never attach.
            text += (" Never attach a repo: the real-project run on %s is the orchestrator's (done says pending until then)."
                     % ", ".join(c["github"] or c["name"] for c in cons))
        out["consumers"] = [c["github"] or c["name"] for c in cons]
        out["real_project_run"] = rp_who
    mark = os.path.join(ROOT, ".kit", "run", "launch", pid + ".json")
    marked = os.path.isfile(mark)
    if session_id:                                   # the second half of a web launch: create_session answered
        sess = session_id
        launch_mark(pid, None)
    else:
        lp = _launch_posts(post)
        if not isinstance(given, dict) and not os.environ.get("KIT_ATTACHED_CLONE"):
            # CL54: the prompt is generated from the post as it is now and committed (a new commit when the post changed)
            sync = sync_step_prompt(pid, post, cli=cli)
            if sync.get("error"):
                return dict(out, ok=False, error=sync["error"])
            out["prompt_sync"] = sync
        why = _prompt_problem(rel) or circle_gate(lp, pid, post, os.path.join(ROOT, rel))
        if why:
            return dict(out, ok=False, error=why)
        # R6: launched from the top of the queue; out of order only with the reason recorded
        if not (post.get("launched_at") or take or cont):
            follow_facts({k: v for k, v in lp.items() if k != pid}, _alive_for(cli))    # BT1: the queue reads the facts
        late = None if (post.get("launched_at") or take or cont) else order_problem(dict(lp, **{pid: post}), pid)
        if late and not anyway:
            return dict(out, ok=False, error="out of order: %s. (Launch it anyway: `kit.py launch %s --anyway \"<why>\"`, "
                                             "recorded on its post.)" % (late, pid), queue=True)
        if late:
            out["out_of_order"] = late
        if mode == "create_session":
            if _git_run("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + base).returncode != 0 and base != "HEAD":
                out["warning"] = "branch %s is not pushed: push it first, the new session clones it from GitHub" % base
            src = base
            if cont and _git_run("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch).returncode == 0:
                src = branch                           # CL17: the new session clones the part's own branch, its work
            prompt_text, inline = text, None
            if (out.get("prompt_sync") or {}).get("commit") and base != "HEAD":
                # CL54: the new session clones `src` from GitHub: the prompt commit goes there first (on `base`); a
                # continuation from the part's own branch gets it in its start message
                pr = _git_run("push", "-q", "origin", "HEAD:refs/heads/%s" % base, timeout=180) if src == base else None
                if pr is None or pr.returncode != 0:      # CL40: the prompt rides in the start message, committed by the session
                    inline = ((pr.stderr or pr.stdout).strip()[:300] or "push refused") if pr is not None else \
                        "the session continues from branch %s, which lacks the regenerated prompt" % branch
                    prompt_text = _inline_prompt(text, rel, _read_text(os.path.join(ROOT, rel)))
                    out["prompt_inline"] = {"reason": inline}
                else:
                    out.pop("warning", None)
            out["create_session"] = {"title": ("%s %s" % (part, str(post.get("title") or "")[:60])).strip(),
                                     "source_url": _github_url(), "source_revision": src, "outcome_branch": branch,
                                     "prompt": prompt_text}
            sess = "pending: create_session (%s)" % name
            if inline:
                launch_mark(pid, prompt_text, inline=rel)
            else:
                launch_mark(pid, text)                 # CL30: the orchestrator guard lets this create_session out
        elif mode == "invoke_subagent":
            if not shutil.which("agy"):                # CL26 / R7: never an OSError on an absent binary
                return dict(out, ok=False, error=(NO_RUNTIME.replace("neither `claude` nor `agy`", "no `agy`") +
                            "; an agy orchestrator starts a part with: %s" % _launch_line(part, rel, model, cli="agy")))
            if gate and _rule("device_cap_gate", pl) and _device() is not None:
                try:
                    ok, why = _device().gate(_device().survey())
                except Exception:
                    ok, why = True, ""
                if not ok:
                    return dict(out, ok=False, error="device cap: " + why)
            bstatus, why = _prepare_agy_branch(branch, base, reset=reset, take=take or cont)
            if why:
                return dict(out, ok=False, error=why)
            out["branch_status"] = bstatus
            k = c.get("kit") or {}
            agy_model = str(model or ((k.get("roles") or {}).get("part") or {}).get("model") or "inherit")
            out["invoke_subagent"] = ('invoke_subagent(TypeName="self", Role="Part: %s", Model="%s", Workspace="share", '
                                      'Prompt="%s")') % (part, agy_model, text)
            sess = "pending: invoke_subagent (%s)" % name
        elif mode == "claude_bg":
            if not shutil.which("claude"):             # CL26 / R5: never an OSError on an absent binary
                return dict(out, ok=False, error=(NO_RUNTIME.replace("neither `claude` nor `agy`", "no `claude`") +
                            "; an agy orchestrator starts a part with: %s" % _launch_line(part, rel, model, cli="agy")))
            if gate and _rule("device_cap_gate", pl) and _device() is not None:
                try:
                    ok, why = _device().gate(_device().survey())
                except Exception:
                    ok, why = True, ""
                if not ok:
                    return dict(out, ok=False, error="device cap: " + why)
            wt, why = _continue_worktree(branch, base) if cont and not reset else _make_worktree(branch, base, reset=reset)
            if why:
                return dict(out, ok=False, error=why)
            out["worktree"] = wt
            # CL50: the worktree records its step before the session starts: `claude --bg` can run the work in a warm
            # process made for an earlier launch, whose KIT_POST is that launch's; the hooks read this file first
            _write_step(wt, pid)
            k = c.get("kit") or {}
            m = str(model or ((k.get("claude_cli_roles") or {}).get("part") or {}).get("model") or "inherit")
            cmd = ["claude", "--bg", "-n", name, "--permission-mode", permission_mode(k)]
            if m != "inherit":
                cmd += ["--model", m]
            cmd.append(text)
            try:
                # its own task list, named after its step (the orchestrator's is in this environment): a session that
                # replaces it on this computer opens the same one
                r = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, timeout=120,
                                   env=dict(os.environ, KIT_ROLE="part", KIT_POST=pid, CLAUDE_CODE_TASK_LIST_ID=part_list(pid)))
            except (OSError, subprocess.SubprocessError) as e:
                return dict(out, ok=False, error="could not start claude: %s" % e)
            if r.returncode != 0:
                return dict(out, ok=False, error="claude --bg failed: %s" % (r.stderr or r.stdout).strip()[:300])
            sess = name
        else:
            return dict(out, ok=False, error=(NO_RUNTIME.replace("neither `claude` nor `agy`", "no `claude`") +
                        "; an agy orchestrator starts a part with: %s" % _launch_line(part, rel, model, cli="agy")))
    now = _now_z()
    fields = {"status": "in progress", "session_id": sess, "branch": branch, "working_by": me, "updated_at": now}
    if runner:
        fields["runner"] = runner
    if out.get("out_of_order"):
        fields["launched_out_of_order"] = {"why": str(anyway), "was": out["out_of_order"], "at": now}
        out["launched_out_of_order"] = fields["launched_out_of_order"]
    owner = orchestrator_here()       # CL49: the part reports to this session, on this device, unless another claims it
    if owner:
        fields.update(owner)
        out["orchestrator"] = owner
    else:
        out["warning_owner"] = "no session id here (kit.py whoami): the post names no owner; the part reports to `_orchestrator`"
    had = str(post.get("session_id") or "")
    if session_id and not take and had and had != session_id and not had.startswith("pending") and not marked:
        out["warning"] = "%s already named session %s: if it still runs, two are on this step; stop one" % (pid, had)
    if not session_id or not post.get("launched_at"):
        fields["launched_at"] = now
    if cont:
        fields["relaunched"] = {"at": now, "from": str(post.get("session_id") or ""), "n": int((post.get("relaunched") or {}).get("n") or 0) + 1
                                if isinstance(post.get("relaunched"), dict) else 1}
    out["session_id"] = sess
    if isinstance(given, dict):
        return dict(out, trains=False)
    if owner and post.get("orchestrator_unreached"):
        fields["orchestrator_unreached"] = None      # a fresh launch is reached by its launcher
    _local_update(url, token, "posts", pid, fields)
    tr = _local_update(url, token, "posts", "_trains", lambda t: _trains_mark(t, pid, dict(post, **fields), sess, rel))
    out["session_id"] = sess
    out["trains"] = tr is not None
    if artifact_here():                        # CL51: on a computer, launch sends nothing to the Artifact
        if str(sess).startswith("pending: create_session"):
            # the owner, 2026-12-02: one write per launch, not two: the session id comes from create_session, and
            # `launch <post> --session-id <id>` sends the post once, with it
            out["post_deferred"] = "the post goes to the board with `--session-id` (one write)"
            return out
        try:                                   # CL91: the post's own pinned write (CL67: the Trains card is the kit-cards rebuild's)
            out["post_calls"] = artifact_post(pid, url=url, token=token)[0]
        except Exception as e:  # the local copy has it; `kit.py artifact post <id>` carries it later
            out["push_error"] = str(e)
    return out


def launch_text(r):
    if not r.get("ok"):
        return "Not launched: %s\n" % r.get("error")
    runner_note = (", runner %s" % r["runner"]) if r.get("runner") else ""
    lines = ["%s launched: post %s in progress, session %s, branch %s%s%s." % (
        r["part"], r["post"], r["session_id"], r["branch"], runner_note,
        "" if r.get("trains") else " (no Trains card here to mark)")]
    if r.get("attached"):
        lines.append("It is a step of board %s: launched from its clone %s (no seeded board, no board-mirror push there)."
                     % (r["attached"]["id"], r["attached"]["clone"]))
    if r.get("consumers"):
        rp_who = r.get("real_project_run") or _rule("real_project_run")
        if rp_who == "orchestrator":
            lines.append("Its session tests on: %s; it never attaches them: their real-project run is yours (CL38)." % ", ".join(r["consumers"]))
        elif rp_who == "part":
            lines.append("Its session tests on: %s; the part runs its real-project check in a scratch local clone or read-only (never push) before Done." % ", ".join(r["consumers"]))
        else:
            lines.append("Its session tests on: %s; dry run in a local clone (never push) goes in `real_project`." % ", ".join(r["consumers"]))
    if r.get("redo_now"):                            # LS2: a step relaunched again: its cause's count and remedy, now
        lines.append(r["redo_now"])
    if r.get("loop"):
        lines.append("LOOP (relaunch): %s. Decide before launching it again (wait, rebase after another lands, hand to the "
                     "owner, fix the kit): `python3 -I .kit/kit.py loop %s --decide <what> --note \"...\"`." % (r["loop"]["why"], r["post"]))
    if r.get("worktree"):
        lines.append("claude --bg runs in %s (made from the current branch)." % r["worktree"])
    if r.get("warning"):
        lines.append("Warning: " + r["warning"])
    if r.get("prompt_inline"):
        lines.append("The prompt could not be pushed to the board (%s): the start message carries its full text and the "
                     "session commits it on its branch (CL40)." % r["prompt_inline"]["reason"][:160])
    if r.get("invoke_subagent"):
        lines.append("Now start it: %s" % r["invoke_subagent"])
    if r.get("create_session"):
        lines.append("Now start it: the claude-code-remote `create_session` tool with %s; then "
                     "`python3 -I .kit/kit.py launch %s --session-id <the session_id it returned>`."
                     % (json.dumps(r["create_session"], ensure_ascii=False), r["post"]))
    if r.get("artifact_write"):
        lines.append("Then the post on the Artifact: `ArtifactData` %s." % json.dumps(r["artifact_write"], ensure_ascii=False))
    if r.get("post_deferred"):
        lines.append("The board: " + r["post_deferred"] + ".")
    if r.get("post_calls"):
        lines.append(r["post_calls"].rstrip())
    if r.get("push_error"):
        lines.append("The Artifact write was not built (%s): `python3 -I .kit/kit.py artifact post %s` later." % (
            r["push_error"], r.get("post")))
    return "\n".join(lines) + "\n"


# SW1: the one default of kit.review.auto (install.py reads it from here; the guides say "milestone"). The code read
# "all" in four places while install and every guide said "milestone": a config with no `auto` key got the opposite.
REVIEW_AUTO_DEFAULT = "milestone"
REVIEW_MODES = ("all", "milestone", "off")
# SW1: every mode a .kit/config.json switch may take; tests/test_sw1_switches.py has a probe for each, so a mode added
# here without the branch it selects being reached fails the suites.
CONFIG_MODES = {
    "review.auto": REVIEW_MODES,
    "land": ("after_review", "at_done"),
    "wip": ("auto", "push", "local", "off"),
}


def review_mode(cfg=None):
    """kit.review.auto as the code acts on it: one of REVIEW_MODES; missing or unknown -> REVIEW_AUTO_DEFAULT."""
    rv = ((cfg or _kit_config()).get("kit") or {}).get("review") or {}
    mode = str(rv.get("auto") or REVIEW_AUTO_DEFAULT).strip().lower()
    return mode if mode in REVIEW_MODES else REVIEW_AUTO_DEFAULT


def _step_needs_review(p, cfg=None):
    """True when step `p` gets an automatic per-step review under kit.review.auto (review_mode):
    'all' = every step unless review_auto is False; 'milestone' (the default) = only steps with review_auto is True,
    a milestone step (`step new --milestone`; batched train cross-reviews still run every train_every steps); 'off' = none."""
    mode = review_mode(cfg)
    if mode == "off":
        return False
    if mode == "milestone":
        return p.get("review_auto") is True
    return p.get("review_auto") is not False


def lands_after_review():
    """Work reaches the trunk after its review (kit.land), where the kit may push the trunk and reviews run."""
    k = _kit_config().get("kit") or {}
    if k.get("land"):
        return k["land"] == "after_review"
    return bool(k.get("trunk_push")) and review_mode() != "off"


def landing_steps(posts, git=True):
    """[{post, part, branch, commit, seen, check, review, landed, held, why}] of the steps that have work of their own on a
    branch: which may reach the trunk, and why one may not yet."""
    g, hold, out = _post_gate(), lands_after_review(), []
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or g is None or not g.is_step(p):
            continue
        pr = p.get("proof") if isinstance(p.get("proof"), dict) else {}
        br = str(pr.get("branch") or p.get("branch") or "")
        st, rv = str(p.get("status") or "").lower(), str(p.get("review") or "").lower()
        if not br or p.get("landed") or str(p.get("column") or "") == "done" or st in ("done", "dropped", "planned"):
            if not (br and p.get("landed")):
                continue
        why = ""
        if hold and not p.get("landed"):
            if not g.is_complete(p):
                # a step from before the proofs is nobody's to hold: only one under way, or one `done` proved
                why = "it is not complete yet (status %s)" % (p.get("status") or "?") if pr or "progress" in st else ""
            elif not pr:
                why = ""                                     # complete before this rule: its work landed the old way
            elif not _step_needs_review(p):
                why = ""
            elif not rv:
                why = "its milestone review has no verdict yet"
            elif rv == "stop":
                why = "its review said stop: the owner decides"
            elif rv == "redirect" and str(pr.get("sha") or "") and str(pr.get("sha")) == str(p.get("review_commit") or ""):
                why = "its review said redirect and nothing was fixed since: fix what it asked (no second review)"
        seen, landed, newer = str(p.get("review_commit") or ""), str(p.get("landed") or ""), []
        if not landed and git:
            seen = reviewed_commit(pid, p, seen)
            landed, newer = landed_on_trunk(br, seen, p)
            if landed:
                why = ""                                 # on the trunk is landed, however it got there
        real_pending, anyway, why_first = False, None, why
        if pr and not landed and real_run_pending(p):    # G1: a real-project run still owed holds it, unless the owner said so
            real_pending = True
            anyway = owner_anyway(pid, p)
            if not anyway:
                why = "; ".join(x for x in (why, "its real-project run is pending (`real_project` %s): the orchestrator runs it and "
                                            "writes {\"project\", \"command\", \"output\"} there; or the owner writes `--anyway <why>` "
                                            "under its post" % ("says pending" if p.get("real_project") else "missing")) if x)
        out.append({"post": pid, "part": p.get("part"), "branch": br, "commit": pr.get("sha") or "", "seen": seen,
                    "check": p.get("check") or "", "review": rv, "landed": landed, "held": bool(why), "why": why,
                    "found": bool(landed and not p.get("landed")), "newer": newer, "real_pending": real_pending,
                    "anyway": anyway, "held_real_only": bool(real_pending and not anyway and not why_first),
                    "ready": bool(hold and pr and g.is_complete(p) and not why and not landed)})
    return out


GENERATED = (".kit/manifest.json", ".kit/artifact-files/")          # CL71: out of git; never a reason to review again


def _is_generated(f):
    return any(f == g or (g.endswith("/") and f.startswith(g)) for g in GENERATED)


def _only_generated(sha):
    """The commit changes only generated files (CL71): never a reason to review again."""
    return all(_is_generated(f) for f in _git_run("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha).stdout.split() if f)


def _git_ok(*a):
    return _git_run(*a).returncode == 0


def _trunk_ref():
    t = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    return ("origin/" + t) if _git_ok("rev-parse", "-q", "--verify", "refs/remotes/origin/" + t) else t


_MERGES = {}


def _trunk_merges(tref):
    """[(merged commit, subject)] of the trunk's merges (first parent: the trunk's own), newest first; read once."""
    if tref not in _MERGES:
        rows = []
        for ln in _git_run("log", tref, "--merges", "--first-parent", "-n", "3000", "--format=%P%x09%s").stdout.splitlines():
            par, _, subj = ln.partition("\t")
            ps = par.split()
            if len(ps) >= 2:
                rows.append((ps[1], subj))
        _MERGES[tref] = rows
    return _MERGES[tref]


def reviewed_commit(pid, p, seen=""):
    """CL71 (was CL65): the commit the step's last review read: its post's review_commit, or the `commit` of its newest
    review comment (CR-<post>, CR-<post>-2, ...) when that one is newer (a re-review whose commit never reached the post)."""
    try:
        cs = _post_comments(pid)
    except Exception:  # noqa: BLE001
        cs = {}
    rows = sorted((str(c.get("created_at") or ""), str(c.get("commit") or "")) for i, c in cs.items()
                  if isinstance(c, dict) and (str(i).startswith("CR-") or c.get("kind") == "review") and c.get("commit"))
    for _, c in reversed(rows):
        if not _git_ok("cat-file", "-e", c + "^{commit}"):
            continue
        if not seen or (c != seen and _git_ok("merge-base", "--is-ancestor", seen, c)):
            return c
        break
    return seen


def landed_on_trunk(br, seen, post=None):
    """CL71 (was CL70): (the commit that put the step on the trunk, [later commits of its branch, not reviewed]) or
    ("", []). On the trunk: the commit its review read; with none recorded, its branch's tip, or a trunk merge that names
    its branch (a hand merge, a shared branch). Local refs only (what the last fetch saw): cheap enough for resume."""
    tref = _trunk_ref()
    tip = _git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br).stdout.strip() \
        or _git_run("rev-parse", "-q", "--verify", "refs/heads/%s^{commit}" % br).stdout.strip()
    sha = ""
    if seen:
        if _git_ok("cat-file", "-e", seen + "^{commit}") and _git_ok("merge-base", "--is-ancestor", seen, tref):
            sha = seen
    elif tip and _git_ok("merge-base", "--is-ancestor", tip, tref) and own_work(tip, post or {}):
        sha = tip                                    # BT1: never a new branch still at the trunk's prompt commit
    else:
        b = re.escape(br)
        rx = re.compile(r"^Merge (?:remote-tracking )?branch '(?:origin/)?%s'|^Merge (?:origin/)?%s(?: |$)(?!.* into (?:origin/)?%s\b)"
                        r"|^Merge pull request #\d+ from [^/\s]+/%s$" % (b, b, b, b))
        for merged, subj in _trunk_merges(tref):
            if rx.search(subj):
                sha = merged
                break
    if not sha:
        return "", []
    newer = []
    if tip and tip != sha:
        newer = [c for c in _git_run("rev-list", "--no-merges", tip, "^" + sha, "^" + tref).stdout.split()
                 if c and not _only_generated(c)]
    return sha, newer


def ready_label(p):
    """SW1: what a step that may land is, said as it is: reviewed only when a review said `continue`; else complete, with
    why no review held it (not a milestone step under kit.review.auto milestone, or reviews off)."""
    if str(p.get("review") or "").lower() == "continue":
        return "reviewed (continue)"
    if review_mode() == "off":
        return "complete (reviews are off)"
    return "complete (not a milestone step: no review of its own)" if not _step_needs_review(p) else "complete"


LAND_HEADING = "Work not on the trunk yet (it lands once its step is complete; a milestone step after its review)"


def land_lines(posts, train=None, skip=None):
    """The steps whose work is not on the trunk yet, for a session that would build on it or has to land it."""
    out = []
    for s in landing_steps(posts):
        if s.get("found") and not (train and _norm_train(posts[s["post"]].get("train")) != _norm_train(train)):
            mark_landed(s)                                # CL71: on the trunk already, said once and marked
            out.append("- %s (`%s`) is on the trunk (at %s): marked landed%s" % (
                s["part"], s["post"], s["landed"][:9], "; %d newer commit(s) on `%s`, not reviewed" % (len(s["newer"]), s["branch"])
                if s["newer"] else ""))
            continue
        if s["landed"] or s["post"] == skip or not (s["held"] or s["ready"]) or (train and _norm_train(posts[s["post"]].get("train")) != _norm_train(train)):
            continue
        out.append("- %s (`%s`) on branch `%s`: %s" % (s["part"], s["post"], s["branch"], s["why"] if s["held"] else
                                                      "%s: `python3 -I .kit/kit.py land %s`" % (ready_label(posts[s["post"]]), s["post"])))
    return out


def _manifest(root):
    """CL71: .kit/manifest.json, rebuilt from the tree when this clone has none (it is not in git)."""
    for cand in (os.path.join(root, ".kit", "kit_manifest.py"), os.path.join(root, "kit", "kit_manifest.py")):
        if os.path.isfile(cand):
            try:
                spec = importlib.util.spec_from_file_location("kit_manifest", cand)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod.load(root)
            except Exception:  # noqa: BLE001
                break
    return _read_json_file(os.path.join(root, ".kit", "manifest.json"))


def reviewed(pid, verdict, review_id, commit=None):
    """CL71 (was CL65): a review's verdict on its step's post, with the commit it read, whatever started the review:
    `review_commit` on the post and `commit` on its comment, so `land` merges what was read (CL57 needed a third review
    because the second's commit was never recorded)."""
    p = _get_post(pid) or {}
    if not p:
        return {"ok": False, "why": "no post %s on this board" % pid}
    br = str((p.get("proof") or {}).get("branch") or p.get("branch") or "")
    sha = ""
    if commit:
        sha = _git_run("rev-parse", "-q", "--verify", commit + "^{commit}").stdout.strip()
        if not sha:
            return {"ok": False, "why": "%s is no commit here (fetch it first)" % commit}
    elif br:
        _git_run("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (br, br), timeout=300)
        sha = _git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br).stdout.strip()
    fields = {"review": verdict, "review_id": review_id}
    if str(verdict or "").lower() == "redirect":         # CL78 (M10): a redirect is counted by its kind, by itself
        c = _get_comment(review_id) or {}
        record_refusal(pid, c.get("text") or "", refusal_kind(c.get("text")) or "review redirect")
    if sha:
        fields["review_commit"] = sha
    ok = _board_write("update", "posts", pid, fields)
    c_ok = _board_write("update", "comments", review_id, {"commit": sha}) if sha else False
    return {"ok": bool(ok), "post": pid, "review": verdict, "review_commit": sha, "comment_marked": bool(c_ok),
            "why": "" if sha else "its post names no branch: no commit recorded"}


LANDED_ACTOR = "kit-landed"     # CL90: the label of the stamp a read command leaves: no session's id


INTEGRATED_STATES = ("on the trunk", "superseded", "missing")


def integration_state(p, ref="HEAD", root=None):
    """IA1 (the owner, 2026-12-04: "I literally asked Orchestrator 7 or 6 to integrate all of them. Why are you leaving
    parts out?"): where one step stands against `ref`, as {state, commit, why}. "on the trunk": the commit its post names
    (`integrated.commit`, else `landed`) is in `ref`; "superseded" / "missing": said on its post with the reason
    (`integrated.why`), never silently; "left out": none of these, the case this command exists to refuse."""
    root = root or ROOT
    it = p.get("integrated") if isinstance(p.get("integrated"), dict) else {}
    st, why = str(it.get("state") or ""), str(it.get("why") or "").strip()
    if st in ("superseded", "missing"):
        return {"state": st if why else "left out", "commit": str(it.get("commit") or ""),
                "why": why or "marked %s with no reason" % st}
    c = str(it.get("commit") or p.get("landed") or "").strip()
    br = str(p.get("branch") or "").strip()
    if not it.get("commit") and br:                    # landed once, newer work on its branch since: not integrated
        tip = _git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br, cwd=root).stdout.strip()
        if tip and _git_run("merge-base", "--is-ancestor", tip, ref, cwd=root).returncode != 0:
            n = _git_run("rev-list", "--count", tip, "^" + ref, cwd=root).stdout.strip()
            return {"state": "left out", "commit": c, "why": "branch %s has %s commit(s) not in %s" % (br, n or "?", ref)}
    if c and _git_run("cat-file", "-e", c + "^{commit}", cwd=root).returncode == 0 and \
            _git_run("merge-base", "--is-ancestor", c, ref, cwd=root).returncode == 0:
        return {"state": "on the trunk", "commit": c, "why": why}
    return {"state": "left out", "commit": c, "why": ("%s is not in %s" % (c[:9], ref)) if c else "no commit and no reason on its post"}


def integration_report(pids, posts, ref="HEAD", root=None):
    """[{post, part, state, commit, why}] for each of `pids` (a post not on the board is "left out")."""
    out = []
    for pid in pids:
        p = posts.get(pid)
        r = integration_state(p, ref, root) if p else {"state": "left out", "commit": "", "why": "no such post on the board"}
        out.append(dict(r, post=pid, part=str((p or {}).get("part") or "")))
    return out


def integrated_write(pid, by, state, commit="", why="", ref="HEAD", db_path=None):
    """IA1: an integration's word on a step's post: `integrated` {by, state, commit, why, at}. "on the trunk" needs a
    commit that is in `ref`; "superseded" and "missing" need a reason. Returns (ok, text)."""
    if state not in INTEGRATED_STATES:
        return False, "state is one of: %s" % ", ".join(INTEGRATED_STATES)
    p = _all_posts(db_path).get(pid) or _get_post(pid, db_path=db_path)
    if not p:
        return False, "%s: no such post on the board" % pid
    if state == "on the trunk":
        commit = commit or str(p.get("landed") or "")
        if not commit or _git_run("merge-base", "--is-ancestor", commit, ref).returncode != 0:
            return False, "%s: %s is not in %s: integrate it first, then mark it" % (pid, (commit or "no commit")[:9], ref)
        commit = _git_run("rev-parse", commit).stdout.strip() or commit
    elif not str(why or "").strip():
        return False, "%s: a step marked %s says why (--why)" % (pid, state)
    doc = {"integrated": {"by": by, "state": state, "commit": commit, "why": str(why or "").strip(), "at": _now_z()}}
    ok = _board_write("update", "posts", pid, doc)
    return ok, "%s: %s%s%s" % (pid, state, (" at " + commit[:9]) if commit else "", (" (%s)" % why) if why else "")


def mark_landed(s):
    """CL71: a step found on the trunk is stamped landed. CL90: a read command (resume, landing) does it, so it is
    written under no session's id (LANDED_ACTOR): the changes log never makes the session that read the board own the
    post, and its Stop never waits on a stamp it did not mean to write (CR-train-board-data-12)."""
    fields = {"landed": s["landed"], "landed_at": _now_z()}
    if s.get("newer"):
        fields["landed_newer"] = [c[:9] for c in s["newer"]]
    return _board_write("update", "posts", s["post"], fields, env={"KIT_ACTOR": LANDED_ACTOR})


# ---------------------------------------------------------------- the board follows the facts (BT1)
# The owner, 2026-12-05: "The board needs to reflect the current state of work [...] The board should not be slowing
# down the work, the board should not be limiting the work, the board should not be lying either." 17 steps IA1 put on
# the trunk still read "in progress"; the queue counted them as running and refused EM3 and IA2. A post's status now
# follows the facts, written by the kit's own reads (orchestrator resume, queue, launch): on the trunk -> complete,
# landed with that commit; its session dead with work not on the trunk -> stalled; its session alive -> in progress.
# measured: 2026-12-05, the live board's 21 in-progress posts: the one live part (EM3) wrote 22 min ago, the dead ones
# 498 to 881 min ago; a session with no list to ask (web, no fresh list_sessions record) is dead past this quiet time
STALL_MIN = 120
LANDED_STATUS = "complete: landed at "             # the kit's word; post_gate allows it only with the `landed` commit
STALLED_STATUS = "stalled: "
PROMPT_COMMIT = re.compile(r"^prompt\(")


def _on_trunk(c, tref, root=None):
    return bool(c) and _git_run("cat-file", "-e", c + "^{commit}", cwd=root).returncode == 0 and \
        _git_run("merge-base", "--is-ancestor", c, tref, cwd=root).returncode == 0


def own_work(sha, p, root=None):
    """BT1: the commit holds the step's own work: never the trunk's prompt commit a new branch starts from, nor a
    commit made before the step was launched (resume stamped BT1 "landed" at its launch: its branch tip was the trunk's
    own prompt commit)."""
    if not sha:
        return False
    when, _, subj = _git_run("show", "-s", "--format=%cI%x09%s", sha, cwd=root).stdout.strip().partition("\t")
    if not when or PROMPT_COMMIT.match(subj):
        return False
    made = _utc(str(p.get("created_at") or ""))      # before its post was made, nothing on a branch was its work
    return not made or (_utc(when) or "") >= made


def trunk_fact(p, root=None):
    """BT1: (commit, how) by which the step's work is on the trunk, or ("", why not). Any way counts: an integration's
    commit (IA1's squash), the landed stamp, its branch's tip (a hand merge), a trunk merge naming its branch; never
    while its branch holds newer commits the trunk lacks (EM3: landed once, worked on since), unless an integration
    said its work is in."""
    tref = _trunk_ref()
    it = p.get("integrated") if isinstance(p.get("integrated"), dict) else {}
    if str(it.get("state") or "") == "on the trunk" and _on_trunk(str(it.get("commit") or ""), tref, root):
        return str(it["commit"]), "integrated (%s)" % (it.get("by") or "an integration")
    br = str((p.get("proof") or {}).get("branch") or p.get("branch") or "").strip()
    tip = ""
    if br:
        tip = _git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br, cwd=root).stdout.strip() \
            or _git_run("rev-parse", "-q", "--verify", "refs/heads/%s^{commit}" % br, cwd=root).stdout.strip()
    if tip and not _on_trunk(tip, tref, root):
        n = _git_run("rev-list", "--count", tip, "^" + tref, cwd=root).stdout.strip()
        return "", "branch %s has %s commit(s) not on the trunk" % (br, n or "?")
    ck = str(((p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}) or {}).get("sha") or "").strip()
    if ck and not _on_trunk(ck, tref, root):           # its own last saved work is not there (a branch at another's commit)
        return "", "its checkpoint %s is not on the trunk" % ck[:9]
    landed = str(p.get("landed") or "").strip()
    if landed and _on_trunk(landed, tref, root) and own_work(landed, p, root):
        return landed, "landed"
    worked = p.get("proof") or p.get("checkpoint") or p.get("review_commit")
    if tip and worked and own_work(tip, p, root):
        return tip, "its branch %s is on the trunk" % br
    if br:
        b = re.escape(br)
        rx = re.compile(r"^Merge (?:remote-tracking )?branch '(?:origin/)?%s'(?! into)|^Merge pull request #\d+ from [^/\s]+/%s$" % (b, b))
        for merged, subj in _trunk_merges(tref):
            if rx.search(subj) and own_work(merged, p, root):
                return merged, "a trunk merge names %s" % br
    return "", "no commit of its own on the trunk"


def _fact_candidate(p):
    """A launched step whose status the facts decide: in progress, or stalled (by the kit or by hand)."""
    st = str(p.get("status") or "").strip().lower()
    g = _post_gate()
    is_step = g.is_step(p) if g is not None else bool(p.get("train") and p.get("part"))
    return is_step and not p.get("removed") and (step_state(p) == "running" or st.startswith("stalled"))


def post_fact(p, alive=None, record=False, now=None, root=None):
    """BT1: {state: landed | stalled | running, commit, why, fields}: what the post's status must say now, and the
    fields that say it (empty when it already does). Alive: `claude agents`, a heartbeat under LIFE_MIN, or the web
    record; "unknown" (a web part with no fresh record) is alive while it wrote within STALL_MIN, dead after."""
    st = str(p.get("status") or "").strip()
    commit, how = trunk_fact(p, root)
    fields = {}
    if commit:
        if not (st.lower().startswith("complete") and str(p.get("landed") or "") == commit):
            fields = {"status": LANDED_STATUS + commit[:9], "landed": commit, "landed_at": _now_z(),
                      "landed_by": "kit: the work is on the trunk (%s)" % how}
        return {"state": "landed", "commit": commit, "why": how, "fields": fields}
    if p.get("landed") and not str(p.get("landed")) == commit:
        lc = str(p.get("landed"))
        subj = _git_run("show", "-s", "--format=%s", lc, cwd=root).stdout.strip()
        if PROMPT_COMMIT.match(subj):                    # a stamp on the trunk's prompt commit (BT1's launch): no work
            fields["landed"] = ""
    life, label = session_life(p, alive, record=record, now=now)
    quiet = heartbeat_mins(p, now)
    if quiet is None:
        quiet = _mins_since_at(p.get("launched_at") or p.get("started_at") or p.get("created_at"), now or _now_z())
    dead = life in ("not running", "idle") or (life == "unknown" and (quiet is None or quiet >= STALL_MIN))
    if dead:
        br = str(p.get("branch") or "").strip()
        ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
        work = ("its work: branch %s, %s" % (br, how) + (", checkpoint %s" % str(ck.get("sha"))[:9] if ck.get("sha") else "")) \
            if br else "no branch, no work on the trunk"
        why = "%s (%s)" % ("its session ended" if life in ("not running", "idle") else
                           "no sign of its session for %s min" % (quiet if quiet is not None else "?"), label)
        if not st.lower().startswith("stalled"):
            fields["status"] = STALLED_STATUS + why + "; " + work
            fields["stalled_at"] = _now_z()
        return {"state": "stalled", "commit": "", "why": why, "fields": fields}
    if not st.lower().startswith(("in progress", "in-progress")):
        fields["status"] = "in progress"
    return {"state": "running", "commit": "", "why": label, "fields": fields}


def follow_facts(posts, alive=None, record=False, now=None, write=True, root=None):
    """BT1: each launched step's status set to the facts, in `posts` (so what reads them next, the queue included, sees
    them) and on the board (written as LANDED_ACTOR: no session owns the change). [{post, part, from, to, why, ok}]."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("_board") or not _fact_candidate(p):
            continue
        try:
            f = post_fact(p, alive, record=record, now=now, root=root)
        except (OSError, subprocess.SubprocessError):
            continue
        if not f["fields"]:
            continue
        old = str(p.get("status") or "")
        p.update(f["fields"])
        to = str(p.get("status") or "")
        if to == old and f["fields"].get("landed") == "":
            to += " (its landed stamp named the trunk's prompt commit, no work of its own: cleared)"
        ok = _board_write("update", "posts", pid, f["fields"], env={"KIT_ACTOR": LANDED_ACTOR}) if write else None
        out.append({"post": pid, "part": str(p.get("part") or pid), "from": old, "to": to,
                    "state": f["state"], "why": f["why"], "ok": ok})
    return out


def facts_lines(changes, post=None):
    """What follow_facts changed, for resume and the queue, then (Artifact board) the pinned write of each changed post,
    so the page the owner reads says it too."""
    if not changes:
        return []
    out = ["", "## The board follows the facts (written now, by the kit)"]
    out += ["- %s `%s`: %s -> %s%s" % (c["part"], c["post"], _short(c["from"], 30) or "-", _short(c["to"], 110),
                                       "" if c["ok"] is not False else " (the board did not take it)") for c in changes]
    if artifact_url():
        post = post or artifact_post
        calls = []
        for c in changes:
            try:
                text, _ = post(c["post"])
            except Exception as e:  # noqa: BLE001 - said, never hidden
                calls.append("- `%s`: no write printed (%s): `python3 -I .kit/kit.py artifact post %s`" % (c["post"], e, c["post"]))
                continue
            calls += [ln for ln in str(text).splitlines() if ln.startswith("- `ArtifactData`")]
        if calls:
            out += ["", "## Send those posts to the board page (each call as printed)"] + calls
    return out


def _alive_for(cli=None):
    return _alive_sessions() if _rule("alive_check", _platform(cli)) == "claude_agents" else None


def _landing(*args):
    p = os.path.join(ROOT, ".kit", "landing.py")
    if not os.path.isfile(p):
        return 1, ".kit/landing.py is missing: `install.py . --update`"
    try:
        r = subprocess.run([sys.executable, "-I", p] + list(args), capture_output=True, text=True, timeout=2400, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "landing: %s" % e
    return r.returncode, (r.stdout + r.stderr).strip()


def step_gate(pid, db_path=None):
    """Why this step cannot be completed yet, or "": the proof `kit.py done` left is for the post as it is, and no word of
    his under it waits. Cheap: nothing is rerun (the part's own machine ran the check and its break)."""
    p = _all_posts(db_path).get(pid) or _get_post(pid, db_path=db_path)
    if not p:
        return ("no post %s on this board (a step of an attached board is completed in its own clone, or by its part's `done` and the "
                "ArtifactData update of its post)" % pid)
    g = _post_gate()
    if g is None:
        return ".kit/post_gate.py is missing, so nothing can say this step is proved: `install.py . --update`"
    if not g.is_step(p) or g.is_complete(p):                 # complete already (an older step): its review may still be due
        return ""
    if (p.get("proof") or {}).get("key") == g.proof_key(p) and not g.proved(p):
        return ("%s: its run on a real project is pending: run it and write {\"project\", \"command\", \"output\"} in its `real_project`" % pid)
    if not g.proved(p):
        return ("%s: `python3 -I .kit/kit.py done %s` must say OK first, where the work is (its part runs it); %s" % (
            pid, pid, "the post changed since it did" if p.get("proof") else "it never did"))
    left = unanswered_under(_post_comments(pid, db_path=db_path))
    if left:
        return "%s: %d comment(s) of his under it have no answer: %s" % (pid, len(left), "; ".join("%s %r" % (i, t[:60]) for i, t in left[:3]))
    return ""


def ask(title, body="", options=(), default="", deadline="", needs="", about="", train="", priority=1, db_path=None):
    """One question post, in his lane, whole: what he chooses between, what happens if he does not answer, and by when."""
    g = _post_gate()
    if len(options) < 2 or default not in options:
        return {"error": "a question has at least two --option, and a --default that is one of them"}
    if not deadline:
        return {"error": "a question has a --deadline (a date or time): then its default applies"}
    doc = {"title": title, "body": (body or title) + ("\n\nAbout `%s`." % about if about else ""), "kind": "question", "column": "question",
           "options": list(options), "default_option": default, "deadline": deadline, "status": "open", "priority": int(priority),
           "from": "orchestrator", "created_at": _now_z()}
    if train:
        doc["train"] = train
    if needs:
        doc["needs"] = needs
    err = g.check_post("q", doc, None, _kit_config())[2] if g else None
    if err:
        return {"error": err}
    posts, n = _all_posts(db_path), 2
    pid = base = "q-" + _slug(title, 40)
    while pid in posts:
        pid, n = "%s-%d" % (base, n), n + 1
    return {"post": pid, "ok": True} if _board_write("set", "posts", pid, doc) else {"error": "the board did not take it (is the board server running?)"}


LAND_RUNNER = r"""
import json, subprocess, sys, time
landing, pid, path = sys.argv[1:4]
try:
    r = subprocess.run([sys.executable, "-I", landing, "land", pid], capture_output=True, text=True, timeout=2400)
    rc, text = r.returncode, (r.stdout + r.stderr).strip()
except Exception as e:  # noqa: BLE001
    rc, text = 1, "land %s: NOT LANDED: %s" % (pid, e)
doc = {"post": pid, "state": "done", "rc": rc, "text": text[-1500:], "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
with open(path + ".tmp", "w", encoding="utf-8") as fh:
    json.dump(doc, fh)
import os
os.replace(path + ".tmp", path)
"""


def land_dir(root=None):
    return os.path.join(root or ROOT, ".kit", "run", "land")


def land_in_background(pid):
    """SW1: `kit.py land <pid>` in a process of its own (the suites can take 40 min; a hook is cut at 130 s): its result
    goes to .kit/run/land/<pid>.json ({state: running|done, rc, text}), relayed to the orchestrator by kit_task_train."""
    landing = os.path.join(ROOT, ".kit", "landing.py")
    if not os.path.isfile(landing):
        return {"error": ".kit/landing.py is missing: `install.py . --update`"}
    d = land_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, re.sub(r"[^\w.-]", "_", pid) + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"post": pid, "state": "running", "started_at": _now_z()}, fh)
    try:
        subprocess.Popen([sys.executable, "-I", "-c", LAND_RUNNER, landing, pid, path], cwd=ROOT, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"post": pid, "state": "done", "rc": 1, "text": "land %s: NOT LANDED: %s" % (pid, e)}, fh)
    return {"file": os.path.relpath(path, ROOT)}


def step_complete(pid, db_path=None, cli=None, land_bg=False):
    """Status complete (the owner moves it to Done), then its review when the step needs one (_step_needs_review:
    kit.review.auto all, or milestone with review_auto) else it lands, and, every kit.review.train_every completed
    steps of its train, a cross review. Reviews are idempotent (one per step, one per count). land_bg (the task hook,
    SW1): the land runs in a process of its own and its result is relayed later, never cut by the hook's timeout."""
    why = step_gate(pid, db_path=db_path)
    if why:
        return {"post": pid, "ok": False, "why": why, "reviews": []}
    fields = {"status": "complete", "completed_at": _now_z()}
    before = _all_posts(db_path).get(pid) or {}
    br = str((before.get("proof") or {}).get("branch") or before.get("branch") or "")
    if br and lands_after_review():                          # what the review reads, so nothing after it lands unread
        _git_run("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (br, br))
        tip = _git_run("rev-parse", "-q", "--verify", "refs/remotes/origin/" + br).stdout.strip()
        if tip:
            fields["review_commit"] = tip
    out = {"post": pid, "ok": _board_write("update", "posts", pid, fields), "reviews": []}
    if out["ok"] and lands_after_review() and not _step_needs_review(before):
        if land_bg:
            out["landing"] = land_in_background(pid)
        else:
            out["landed"] = _landing("land", pid)[1]
    rv = (_kit_config().get("kit") or {}).get("review") or {}
    if review_mode() == "off":
        return out
    posts = _all_posts(db_path)
    p = posts.get(pid) or {}
    if _step_needs_review(p) and not (p.get("review") or p.get("review_id") or p.get("review_started")):
        rc, msg = review(pid, db_path=db_path, cli=cli)
        out["reviews"].append(msg)
        if rc == 0 and "NOT STARTED" not in msg and "already started" not in msg and not os.environ.get("KIT_NO_LAUNCH"):
            _board_write("update", "posts", pid, {"review_started": _now_z()})    # on the post: the next orchestrator sees it
    # signal: 0 is off: the owner, 2026-12-04 (RV1), only milestone reviews, one per step, no train cross-review
    train, every = p.get("train"), int(rv.get("train_every") or 0)
    if train and every > 0:
        n = sum(1 for q in posts.values() if not q.get("removed") and _norm_train(q.get("train")) == _norm_train(train)
                and (str(q.get("status") or "") == "complete" or q.get("column") == "done"))
        if n and n % every == 0:
            rc, msg = review(None, train=str(train), db_path=db_path, cli=cli)
            out["reviews"].append(msg)
    return out


_agents = {"at": None, "out": None}


def _claude_agents(fresh=5.0):
    """What `claude agents --json` prints ('' : nothing, or no `claude`). It takes about a second, up to five when cold,
    and one `resume` needs it twice: asked once, kept a few seconds."""
    now = time.monotonic()
    if _agents["at"] is None or now - _agents["at"] > fresh:
        try:
            out = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            out = None
        _agents.update(at=time.monotonic(), out=out)
    return _agents["out"] or ""


def _alive_sessions():
    """Names (and ids) of the Claude Code sessions running on this computer, from `claude agents --json`."""
    out = _claude_agents()
    if _agents["out"] is None:
        return None
    try:
        rows = json.loads(out or "[]")
    except ValueError:
        return None
    alive = set()
    for r in rows:
        for k in ("name", "id", "sessionId"):
            if r.get(k):
                alive.add(str(r[k]))
    return alive


# CL64: whether a part's session is alive, the same answer for resume, the claim guard and launch --continue.
# `claude agents` lists the sessions of THIS machine: a web part (session_...) is never in it, so on the web that list
# says nothing about it. Two signs that travel instead: the orchestrator's record of list_sessions (`kit.py sessions
# record`, under .kit/run, trusted for LIFE_MIN) and the part's own heartbeat on its post (form, sub and checkpoint
# stamp it: the orchestrator writes updated_at too, so updated_at is no heartbeat).
# measured: 2026-12-04, the board's events come p90 10.7 minutes apart while people work, and step branches get a
# checkpoint p90 every 0.41 h (measure_limits.py board_gaps, step_quiet): a record of list_sessions 30 minutes old is
# past both
LIFE_MIN = 30
WEB_BUCKETS = {"working": "running", "blocked": "running", "review_ready": "idle", "completed": "idle",
               "failed": "not running"}
WEB_CHECK = "web: ask list_sessions"


def web_sessions_path():
    return os.path.join(ROOT, ".kit", "run", "web-sessions.json")


def sessions_record(text, now=None):
    """`kit.py sessions record`: list_sessions' JSON as it printed it ({sessions: [...]} or a bare list; each row's id
    under id or session_id, its status_bucket) -> (rc, message). A paste with no usable row writes nothing."""
    try:
        doc = json.loads(text or "")
    except ValueError as e:
        return 1, "sessions record: not JSON (%s): nothing written; paste list_sessions' result as it printed it" % e
    rows = doc.get("sessions", doc.get("data")) if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        return 1, "sessions record: no list of sessions in it (a `sessions` list, or a bare list): nothing written"
    got, bad = {}, 0
    for r in rows:
        sid = str((r or {}).get("id") or (r or {}).get("session_id") or "") if isinstance(r, dict) else ""
        bucket = str(r.get("status_bucket") or "").strip().lower() if isinstance(r, dict) else ""
        if not sid.startswith("session_") or bucket not in WEB_BUCKETS:
            bad += 1
            continue
        got[sid] = {"bucket": bucket, "title": str(r.get("title") or "")[:80], "updated_at": str(r.get("updated_at") or "")}
    if not got:
        return 1, "sessions record: %d row(s), none with a session_ id and a status_bucket (%s): nothing written" % (
            bad, "/".join(WEB_BUCKETS))
    rec = {"at": now or _now_z(), "sessions": got}
    path = web_sessions_path()
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
        if _mins_since_at(old.get("at"), rec["at"]) is not None and _mins_since_at(old.get("at"), rec["at"]) < LIFE_MIN:
            for k, v in (old.get("sessions") or {}).items():        # a second page of the same listing adds to it
                got.setdefault(k, v)
    except (OSError, ValueError, AttributeError):
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    n = {}
    for v in got.values():
        n[v["bucket"]] = n.get(v["bucket"], 0) + 1
    return 0, "sessions record: %d web session(s) at %s UTC (%s)%s; resume trusts it for %d min" % (
        len(got), rec["at"][11:16], ", ".join("%d %s" % (c, b) for b, c in sorted(n.items())),
        (", %d row(s) skipped" % bad) if bad else "", LIFE_MIN)


def _mins_since_at(stamp, now_z):
    a, b = _utc(str(stamp or "")), _utc(str(now_z or ""))
    if not a or not b:
        return None
    f = "%Y-%m-%dT%H:%M:%SZ"
    return max(0, int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds() // 60))


def web_record(now=None):
    """The list_sessions record when it is under LIFE_MIN old, else None."""
    try:
        with open(web_sessions_path(), encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None
    age = _mins_since_at(rec.get("at"), now or _now_z()) if isinstance(rec, dict) else None
    return rec if age is not None and age < LIFE_MIN and isinstance(rec.get("sessions"), dict) else None


def heartbeat_mins(p, now=None):
    """Minutes since the part itself last wrote (its heartbeat, its checkpoint), None: never."""
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
    ms = [_mins_since_at(t, now or _now_z()) for t in (p.get("heartbeat"), ck.get("at")) if t]
    ms = [m for m in ms if m is not None]
    return min(ms) if ms else None


def session_life(p, alive, record=False, now=None):
    """(state, label) of the post's session: state running | idle | not running | unknown. `record`: the web record
    (False: read it here). `claude agents` decides for a local id when it answered (a part crashed just after its
    checkpoint is dead: CL17); where it cannot speak (a session_ id, or no list at all: agy, a cloud VM) a heartbeat
    under LIFE_MIN is running, on any platform; a session_ id is never 'not running' from `claude agents` alone."""
    sess = str(p.get("session_id") or "").strip()
    web = sess.startswith(("session_", "pending"))
    if alive is not None and sess in alive:
        return "running", "running"
    if alive is not None and not web:                     # a local id claude agents answered for: it decides (CL17)
        return "not running", "not running"
    hb = heartbeat_mins(p, now)
    if hb is not None and hb < LIFE_MIN:
        return "running", "wrote %d min ago" % hb
    if web:
        rec = web_record(now) if record is False else record
        row = ((rec or {}).get("sessions") or {}).get(sess)
        if row:
            return WEB_BUCKETS.get(row.get("bucket"), "unknown"), "web session %s at %s UTC" % (
                row.get("bucket"), str(rec.get("at") or "")[11:16])
        return "unknown", WEB_CHECK
    return "unknown", "unknown"


def _step_work_locations(pid, p):
    """CL44 (item 11): find where a step's work actually lives: matching local/remote branches, last checkpoint commit,
    and any worktree (including agy subagent worktrees) holding uncommitted changes for this step."""
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    part_slug = _slug(str(p.get("part") or ""), 24)
    named_br = str(p.get("branch") or "").strip()
    pat = re.compile(r"(^|[-/_])%s($|[-/_])" % re.escape(part_slug), re.I) if len(part_slug) >= 2 else None

    def _matches(br):
        b = str(br or "").strip()
        if not b or b in (trunk, "main", "master", "HEAD", "board-mirror", "kit-usage") or b.startswith("wip/"):
            return False
        if named_br and b == named_br:
            return True
        if pid and pid.lower() in b.lower():
            return True
        return bool(pat and pat.search(b))

    branches = []
    seen_br = set()
    try:
        r = _git_run("for-each-ref", "--sort=-committerdate", "--format=%(refname:short)\t%(objectname:short)\t%(committerdate:iso-strict)\t%(subject)",
                     "refs/heads", "refs/remotes/origin", timeout=15)
        for line in (r.stdout or "").splitlines():
            parts = line.split("\t", 3)
            if len(parts) < 4:
                continue
            ref, sha, when, subj = parts
            short_br = ref[len("origin/"):] if ref.startswith("origin/") else ref
            if not _matches(short_br) or short_br in seen_br:
                continue
            seen_br.add(short_br)
            # Only report last checkpoint if the branch has at least one commit beyond trunk (or is the named branch)
            has_own = step_commits(ref, 1)[0] > 0                 # CL87: the same count continues_lines lists
            if has_own or (named_br and short_br == named_br):
                branches.append({"ref": ref, "branch": short_br, "sha": sha, "when": when[:16].replace("T", " "),
                                 "subject": subj[:80], "has_own": has_own})
    except (OSError, subprocess.SubprocessError):
        pass

    worktrees = []
    try:
        r = _git_run("worktree", "list", "--porcelain", timeout=15)
        cur_wt, cur_br = None, ""
        entries = []
        for line in (r.stdout or "").splitlines() + [""]:
            if line.startswith("worktree "):
                cur_wt, cur_br = line[9:].strip(), ""
            elif line.startswith("branch refs/heads/"):
                cur_br = line[len("branch refs/heads/"):].strip()
            elif not line.strip() and cur_wt:
                entries.append((cur_wt, cur_br))
                cur_wt, cur_br = None, ""
        for wt, br in entries:
            if not (_matches(br) or (part_slug and pat and pat.search(os.path.basename(wt)))):
                continue
            if not os.path.isdir(wt):
                continue
            st = _git_run("status", "--porcelain", "--untracked-files=all", cwd=wt, timeout=15).stdout
            dirty = [ln[3:].strip() for ln in st.splitlines() if ln.strip()]
            if dirty:
                worktrees.append({"path": wt, "branch": br, "dirty": dirty})
    except (OSError, subprocess.SubprocessError):
        pass
    return {"branches": branches, "worktrees": worktrees}


def _step_location_lines(pid, p, skip_wt=None):
    """Formatted lines naming a step's branch, last checkpoint commit, and dirty worktrees."""
    loc = _step_work_locations(pid, p)
    out = []
    for b in loc["branches"][:3]:
        subj = _short(str(b["subject"] or "").replace("checkpoint(%s): " % pid, "checkpoint: ", 1), 72)   # RED-LR1: the
        ck = (" · last checkpoint `%s` (%s): %s" % (b["sha"], b["when"], subj)) if b["has_own"] else " · no commits ahead of trunk yet"
        #                                                                     step's id is already on the line above
        out.append("  branch `%s`%s" % (b["ref"], ck))
    abs_skip = os.path.abspath(skip_wt) if skip_wt else None
    for w in loc["worktrees"]:
        if abs_skip and os.path.abspath(w["path"]) == abs_skip:
            continue
        rel = os.path.relpath(w["path"], ROOT)
        shown_path = rel if not rel.startswith("..") else w["path"]
        out.append("  worktree `%s` (branch `%s`): %d uncommitted file(s): %s" % (
            shown_path, w["branch"] or "?", len(w["dirty"]), ", ".join(w["dirty"][:6]) + (" ..." if len(w["dirty"]) > 6 else "")))
    return out


def _launch_traces(pid, p):
    """What a launched part leaves behind (CL13): its branch, its worktree (and what is uncommitted there), its
    transcript. None when it left nothing (never launched)."""
    branch = str(p.get("branch") or "") or _slug(p.get("part") or pid, 24)
    found, out = [], {}
    try:
        if _git_run("rev-parse", "--verify", "--quiet", "refs/heads/" + branch, timeout=10).returncode == 0:
            found.append("branch %s" % branch)
        wt = _worktree_for(branch)
        if wt:
            found.append("worktree %s" % os.path.relpath(wt, ROOT))
            out["worktree"] = os.path.relpath(wt, ROOT)
            st = _git_run("status", "--porcelain", "--untracked-files=all", cwd=wt, timeout=20).stdout
            out["dirty"] = [line[3:] for line in st.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError):
        pass
    sess = str(p.get("session_id") or "")
    if sess and not sess.startswith("pending"):
        hits = glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", sess + ".jsonl"))
        agy_hit = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli", "brain", sess,
                               ".system_generated", "logs", "transcript.jsonl")
        if os.path.isfile(agy_hit):
            hits.append(agy_hit)
        if hits:
            found.append("transcript")
    if not found:
        return None
    out["found"] = found
    return out


def _train_lines(posts, alive, h="##", board=None):
    """(lines, number of active trains) for the trains of one board's posts. `board`: an attached board
    {id, clone, branches}, whose open steps also carry their branch, last checkpoint and relaunch line."""
    trains = {}
    for pid, p in posts.items():
        if pid.startswith("_") or p.get("removed") or not str(p.get("train") or "").strip():
            continue
        t = str(p["train"]).strip()
        t = t[2:] if t.lower().startswith("p-") else t
        trains.setdefault(t, []).append((pid, p))
    blocks = []                                   # RED-LR1-3: (rank, train, lines, open steps): the cap picks from these
    nat = lambda v: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", str(v).lower())]
    wrec = web_record()                                   # CL64: list_sessions' record, read once
    for t in sorted(trains):
        steps = sorted(trains[t], key=lambda x: (str(x[1].get("created_at") or ""), nat(x[1].get("part") or x[0])))
        open_steps = [x for x in steps if step_state(x[1]) not in ("done", "closed") or review_due(x[1])]
        if not open_steps:
            continue
        out = []
        out.append("")
        out.append("%s Train %s (%d/%d done)" % (h, t, len(steps) - len(open_steps), len(steps)))
        rec = train_record(posts, t)
        if rec and str(rec.get("goal") or "").strip():
            out.append("goal: %s%s" % (_short(rec.get("goal"), 120), " · closed to new steps" if str(rec.get("status")) == "closed" else ""))
        ranked = sorted(open_steps, key=lambda x: _step_rank(x[1]))
        urgent = [x for x in ranked if _step_rank(x[1]) <= 2][:TRAIN_URGENT_SHOWN]
        shown = urgent + [x for x in ranked if _step_rank(x[1]) > 2][:max(0, TRAIN_STEPS_SHOWN - len(urgent))]
        keep = {pid for pid, _ in shown}
        for pid, p in steps:
            if pid not in keep:
                continue
            col = str(p.get("column") or "info").lower()
            st = str(p.get("status") or "").lower()
            if review_due(p):
                out.append("- [r] %s `%s` %s · finished, its review never started: `python3 -I .kit/kit.py step complete %s`"
                           " (it starts it), or its task completed" % (p.get("part") or pid, pid, str(p.get("title") or "")[:80], pid))
                continue
            if step_state(p) in ("done", "closed"):
                continue                                 # what it found is under "Found so far"
            box = step_box(p)
            sess = str(p.get("session_id") or "")
            state = "unknown"
            if sess:
                state, life = session_life(p, alive, record=wrec)          # CL64: never 'not running' for a web part
                who = " · session %s (%s)" % (sess, life)
            else:
                who = " · planned, not launched" if st == "planned" else ""
            if board is None and st in ("planned", "in progress") and state not in ("running", "idle"):
                traces = _launch_traces(pid, p)
                if traces and (state == "not running" or not sess.startswith(("session_", "pending"))):
                    who = " · launched, died (%s; no live session)%s" % (", ".join(traces["found"]), (
                        ": uncommitted in %s: %s" % (traces["worktree"], ", ".join(traces["dirty"][:8]))
                        if traces.get("dirty") else ""))
            quiet = ""
            if "progress" in st:
                last = _utc(str(p.get("updated_at") or p.get("created_at") or ""))
                if last:
                    mins = int((datetime.now(timezone.utc) - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ")
                                .replace(tzinfo=timezone.utc)).total_seconds() // 60)
                    hb = heartbeat_mins(p)
                    mins = min(mins, hb) if hb is not None else mins     # CL64: the part's own last write counts
                    if mins >= 30 and state == "not running":
                        quiet = " · quiet %d min: stalled" % mins
                    elif mins >= 30 and state == "unknown":     # CL64: its life is asked first (the note under the trains)
                        quiet = " · quiet %d min" % mins
                    elif mins >= 30:
                        quiet = " · quiet %d min: send it a save point (commit and push now)" % mins
            out.append("- %s %s `%s` %s%s%s%s" % (box, p.get("part") or pid, pid, _short(p.get("title"), 64),
                                                  (" · " + _short(st, 70)) if st and st != "planned" else "", who, quiet))
            if board is not None:
                out.extend(_attached_step_detail(board, pid, p, "running" not in who or "not running" in who))
            elif st in ("planned", "in progress") or "progress" in st:
                loc = _step_location_lines(pid, p)
                ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
                ck_sha = str(ck.get("sha") or "")
                relaunch = "progress" in st and sess and not sess.startswith("pending") and state not in ("running", "idle")
                if relaunch and ck_sha:                  # RED-LR1: the branch tip is the post's checkpoint: said once
                    loc = [ln for ln in loc if not _same_checkpoint(ln, ck_sha)]
                out.extend(loc)
                if "progress" in st and sess and not sess.startswith("pending"):
                    if state == "not running":
                        out.extend(relaunch_lines(pid, p, posts))
                    elif state == "unknown":                     # a web session with no fresh record: ask the platform
                        out.extend(relaunch_lines(pid, p, posts, unknown=True))
        if len(open_steps) > len(shown):          # RED-LR1-3: a train's size stops growing with its open steps
            out.append("- %d more open step%s: `python3 -I .kit/kit.py train %s`"
                       % (len(open_steps) - len(shown), "" if len(open_steps) - len(shown) == 1 else "s", t))
        n_done = len(steps) - len(open_steps)
        if n_done:                                # LR1: a bird's-eye view: the history is looked up when it is needed
            cur = next((x for x in open_steps if step_state(x[1]) == "running"), open_steps[0])
            out.append("- history (%d done): `python3 -I .kit/kit.py train %s --zoom %s`" % (n_done, t, cur[1].get("part") or cur[0]))
        blocks.append((min(_step_rank(p) for _, p in open_steps), t, out, open_steps))
    return _cap_trains(blocks), len(blocks)


# measured: 2026-12-04, a train holds p50 4 steps (23 trains on the board; measure_limits.py trains): resume shows a
# median train's open steps whole, `kit.py train` shows the rest
TRAIN_STEPS_SHOWN = 4         # RED-LR1-3: the open steps one train prints in resume, the most urgent first
# signal: a step's rank (review due, running or stalled) picks what resume shows first; 10 urgent lines is where a
# train's list stops, `kit.py train` shows the rest
TRAIN_URGENT_SHOWN = 10       # RED-LR1-3: its running, stalled, review-due or owner's steps, each shown (a relaunch line)
# signal: RESUME_MAX_BYTES (measured on the usage ledger) bounds the whole resume; the trains get 12000 of its 22008
# bytes, the rest is the queue, the notes and the steps to continue
TRAINS_BUDGET = 12000         # RED-LR1-3: bytes for the trains printed whole; the others are one line, by name
# signal: the trains with open work come first (_step_rank); one line names 12 and counts the rest, `kit.py train`
# lists every one
TRAINS_NAMED = 12             # RED-LR1-3: the trains that one line names; past them a count


def _step_rank(p):
    """RED-LR1-3: which open steps a cap keeps first: a review due, then running or stalled (a relaunch line), the
    owner's, planned, held last."""
    if review_due(p):
        return 0
    return {"running": 1, "you": 2, "idle": 3, "held": 4}.get(step_state(p), 3)


def _cap_trains(blocks):
    """RED-LR1-3: resume's trains part stops growing with the number of trains: the most urgent trains whole (a running
    or stalled step first), while they fit TRAINS_BUDGET (the first always), the others in one line naming
    TRAINS_NAMED of them and counting the rest, each one `kit.py train <name>` away."""
    blocks = sorted(blocks, key=lambda b: (b[0], b[1]))
    out, used, rest = [], 0, []
    for rank, t, lines, open_steps in blocks:
        size = sum(len(x) + 1 for x in lines)
        if not rest and (not out or used + size <= TRAINS_BUDGET):
            out.extend(lines)
            used += size
        else:
            rest.append((t, open_steps))
    if rest:
        named = ["%s (%d open%s)" % (t, len(o), ", %d running" % sum(1 for _, p in o if step_state(p) == "running")
                                     if any(step_state(p) == "running" for _, p in o) else "") for t, o in rest[:TRAINS_NAMED]]
        more = len(rest) - len(named)
        out.extend(["", "Other trains (%d): %s%s. Each: `python3 -I .kit/kit.py train <name>`; all: `python3 -I .kit/kit.py "
                    "trains list`." % (len(rest), ", ".join(named), (", and %d more" % more) if more > 0 else "")])
    if blocks:                                    # RED-LR1: what each train's lines share is said once, not per train
        out.extend(["", TRAIN_NOTES])
    return out


TRAIN_NOTES = ("Each train's history: look it up before you act on that train or answer about it, not now. A web step's "
               "relaunch line: run it once list_sessions says its session failed (`kit.py sessions record` it).")


def _same_checkpoint(line, sha):
    """RED-LR1: a branch line whose last checkpoint is this commit (either sha a prefix of the other)."""
    m = re.match(r"\s*branch `[^`]+` · last checkpoint `([0-9a-f]+)`", line)
    return bool(m) and bool(sha) and (m.group(1).startswith(sha) or sha.startswith(m.group(1)))


# ---------------------------------------------------------------- step states (CL28)
# A post's status says more than its column: Harmonize's HL1 (column info, status "done") showed as running, and a held
# part (status "held: waits for VR5") had no state of its own. Same rules as kit_cards.post_state.
STEP_DONE = re.compile(r"^\s*(done|complete|completed|finished|merged)\s*($|[,:;.(\-])", re.I)
STEP_CLOSED = re.compile(r"^\s*(closed|dropped|superseded|abandoned)\b", re.I)
STEP_HELD = re.compile(r"^\s*(held|on[ -]?hold|hold|paused|parked)\b", re.I)


def step_state(p):
    """As kit_cards.post_state: done, closed, held, you, running, idle (a done post is never running)."""
    col, st = str(p.get("column") or ""), str(p.get("status") or "")
    if col == "done" or STEP_DONE.match(st):
        return "done"
    if STEP_CLOSED.match(st):
        return "closed"
    if STEP_HELD.match(st):
        return "held"
    if col in ("question", "todo"):
        return "you"
    return "running" if "progress" in st.lower() else "idle"


BOXES = {"done": "[x]", "closed": "[x]", "held": "[h]", "running": "[~]", "idle": "[ ]"}


def step_box(p):
    """The one tick of a step, in every view (the train view used to tick only the owner's Done column: the same train
    showed 21 open steps there and 6 in resume)."""
    col = str(p.get("column") or "").lower()
    if step_state(p) == "you":
        return "[?]" if col == "question" else "[!]"
    return BOXES[step_state(p)]


def review_due(p):
    """A finished step whose review never started: its orchestrator was replaced before it ticked the task (its task
    list dies with it) and the next one, shown open steps only, had nothing to tick. Only steps made since
    kit.review.since (install.py stamps it): a project's past is not reviewed again."""
    rv = (_kit_config().get("kit") or {}).get("review") or {}
    since = str(rv.get("since") or "")
    return bool(since and review_mode() != "off" and str(p.get("created_at") or "") >= since
                and step_state(p) == "done" and str(p.get("column") or "") not in ("done", "question", "todo")
                and (p.get("session_id") or p.get("verdict")) and _step_needs_review(p)
                and not (p.get("review") or p.get("review_id") or p.get("review_started")))


def step_brief(pid, p, width=150):
    """A step in two lines: what it is, what it found and what the next one must know."""
    found = _short(p.get("verdict") or _first_summary_line(p.get("body")), width)
    nxt = _short(p.get("handoff"), 110)
    line = "- %s %s `%s` %s" % (step_box(p), p.get("part") or pid, pid, _short(p.get("title"), 60))
    tail = " · next: ".join(x for x in (found, nxt) if x)
    return line + (("\n  " + tail) if tail else "")


def train_steps(posts, train):
    """[(id, post)] of a train's steps, oldest first."""
    rows = [(pid, q) for pid, q in posts.items() if not pid.startswith("_") and isinstance(q, dict) and not q.get("removed")
            and str(q.get("train") or "").strip() and _norm_train(q.get("train")) == _norm_train(train)]
    return sorted(rows, key=lambda x: (str(x[1].get("created_at") or ""), x[0]))


# signal: the caller passes its own limit; this default only cuts what one screen shows, the rest stays readable in
# full (the question posts themselves; 5 are open on the board on 2026-12-04)
def train_questions(posts, pid, post, limit=8):
    """The owner's open questions that bear on a step: on its train, or naming one of its train's parts. A part never
    decides one, and never works past it."""
    parts = {str(q.get("part") or i) for i, q in train_steps(posts, post.get("train") or "")} | {str(post.get("part") or pid)}
    parts = {x for x in parts if re.search(r"\d", x) and len(x) >= 2}        # a bare letter or word is no name
    wr = re.compile(r"(?<![\w-])(%s)(?![\w])" % "|".join(sorted(map(re.escape, parts), key=len, reverse=True))) if parts else None
    out = []
    for i, q in sorted(posts.items()):
        if i == pid or i.startswith("_") or not isinstance(q, dict) or q.get("removed") or q.get("column") != "question" or step_state(q) != "you":
            continue
        same = str(q.get("train") or "").strip() and _norm_train(q["train"]) == _norm_train(post.get("train") or "")
        text = "%s %s" % (q.get("title") or "", str(q.get("body") or "")[:1200])
        if same or (wr and wr.search(text)):
            dflt = q.get("default_option") or ""
            out.append("- `%s` %s%s" % (i, re.sub(r"\s+", " ", str(q.get("title") or i)).strip(), (" · default: " + _short(dflt, 60)) if dflt else ""))
    return out[:limit] + (["- (%d more: `kit.py resume`)" % (len(out) - limit)] if len(out) > limit else [])


def found_so_far(posts, train, skip=None, last=8):
    """The last finished steps of a train, briefly, and how many came before them."""
    rows = [(pid, q) for pid, q in train_steps(posts, train) if pid != skip and step_state(q) == "done"
            and (q.get("verdict") or q.get("body"))]
    if not rows:
        return []
    out = [step_brief(pid, q) for pid, q in rows[-last:]]
    if len(rows) > last:
        out.append("- (%d earlier: `python3 -I .kit/kit.py train %s --brief`)" % (len(rows) - last, _norm_train(train)))
    return out


# ---------------------------------------------------------------- the circle check: a step says what it does differently
CIRCLE_HEAD = "## What this does differently"


def _differs_of(post, rel):
    """What a step says it does differently: on its post, else in its prompt."""
    got = str(post.get("differs") or "").strip()
    if not got:
        try:
            with open(rel, encoding="utf-8") as fh:
                parts = fh.read().split(CIRCLE_HEAD, 1)
            got = parts[1].strip() if len(parts) == 2 else ""
        except OSError:
            pass
    return got


def differs_problem(text, rows):
    """None, or what is missing: a sentence that names at least one earlier step by its part, or says none of them bears on it."""
    if len(text) < 30:
        return "a sentence of at least 30 characters"
    named = [q for q, d in rows if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(str(d.get("part") or q)), text, re.I)]
    if not named and not re.match(r"none of (them|these)\b", text, re.I):
        return "the earlier step it builds on or departs from, by its part (or a text that starts \"None of them\")"
    return None


def circle_gate(posts, pid, post, path):
    """None, or why a step is not launched yet: its train has finished steps, and it does not say which of them it
    builds on and what it does differently. Every earlier conclusion is shown, not the ones a script finds alike: the
    circle this is for (Harmonize's B14 left out what B9 and B12 had found, B16 found it again) shares no words with
    them. A step already started (a relaunch, a continuation) is not asked again."""
    rows = [(q, d) for q, d in train_steps(posts, post.get("train") or "") if q != pid and step_state(d) == "done"
            and (d.get("verdict") or d.get("body"))]
    if len(rows) < 2 or post.get("launched_at") or post.get("session_id"):
        return None
    why = differs_problem(_differs_of(post, path), rows)
    if not why:
        return None
    return ("train %s has already found:\n%s\nBefore this step starts, say which of these it builds on and what it does differently "
            "(missing: %s): `python3 -I .kit/kit.py step differs %s --task \"<PART>: ...\"` (it goes on the post), launch again. If it "
            "repeats one of them, do not launch it." % (
                _norm_train(post.get("train")), "\n".join("- %s: %s" % (d.get("part") or q, _short(
                    d.get("verdict") or _first_summary_line(d.get("body")), 130)) for q, d in rows), why, pid))


def step_differs(pid, text, db_path=None):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) < 30:
        return {"error": "step differs needs --task \"<PART it builds on>: what it does differently\" (a sentence at least)"}
    rel = "docs/prompts/%s.md" % pid
    path = os.path.join(ROOT, rel)
    res = {"post": pid, "prompt": None}
    on_post = pid in _all_posts(db_path) and _board_write("update", "posts", pid, {"differs": text})
    if on_post:          # CL54: written once, on the post; the launch regenerates the prompt with it
        return dict(res, ok=True, next="launch it: the prompt is generated from the post")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            cur = fh.read().split("\n" + CIRCLE_HEAD, 1)[0].rstrip()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(cur + "\n\n" + CIRCLE_HEAD + "\n" + text + "\n")
        res.update(prompt=rel, next="commit %s" % rel)
    res["ok"] = bool(res["prompt"])
    if not res["ok"]:
        res["error"] = "no post %s the board here takes, and no prompt %s" % (pid, rel)
    return res


def step_open(db_path=None):
    """Every step an orchestrator's task list holds, on this board and the attached ones: the open ones and the
    finished ones whose review never started. [{post, part, train, board, state, title}]"""
    out = []

    def add(posts, board):
        for pid, q in sorted(posts.items(), key=lambda x: (str(x[1].get("created_at") or "") if isinstance(x[1], dict) else "", x[0])):
            if pid.startswith("_") or not isinstance(q, dict) or q.get("removed") or not str(q.get("train") or "").strip():
                continue
            due = review_due(q)
            if step_state(q) in ("idle", "running") or due:
                out.append({"post": pid, "part": str(q.get("part") or pid), "train": _norm_train(q["train"]), "board": board,
                            "state": "review due" if due else str(q.get("status") or step_state(q)), "title": str(q.get("title") or "")[:80]})
    add(_all_posts(db_path), "")
    if not db_path:
        try:
            for b in _attached_boards():
                add(b["posts"], b["id"])
        except Exception:      # an attached board that cannot be read never hides this one's steps
            pass
    return out


def _train_key(pid, p):
    t = str(p.get("train") or "").strip()
    if t:
        return t[2:] if t.lower().startswith("p-") else t
    mm = re.match(r"^([A-Za-z]+)\d", str(p.get("part") or pid))
    return mm.group(1).upper() if mm else ""


def _age(stamp, now):
    try:
        d = now - iso(stamp)
    except (ValueError, TypeError, AttributeError):
        return "?"
    h = int(d.total_seconds() // 3600)
    return "%dd %dh" % (h // 24, h % 24) if h >= 24 else "%dh" % h if h else "%dmin" % max(0, int(d.total_seconds() // 60))


def _short(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): 3 days of
# notes covers nine steps in ten; limit 12 only cuts the screen
def _resume_extras(posts, comments, now=None, days=3, limit=12, session=None):
    """CL28 (the owner: "fold them in to resume"): what the task list does not show. The `_orchestrator` post naming
    another session (the clerk sends his words there: a stale id made it start fresh orchestrators), each open
    question's age, default and the steps that name it, and the owner's decisions of the last `days` days (comments,
    Likes, answers; a chat decision is the comment the orchestrator wrote for it)."""
    now = now or datetime.now(timezone.utc)
    out = []
    orch = posts.get("_orchestrator") if isinstance(posts.get("_orchestrator"), dict) else {}
    named = str(orch.get("session_id") or "")
    if session and named != session:
        out += ["", "MISMATCH: `_orchestrator` names session %s, you are %s: write your id on it (and on each attached "
                "board's repos/<id>/posts/_orchestrator) before you answer." % (named or "none", session)]
    posts = {k: v for k, v in posts.items() if isinstance(v, dict) and not k.startswith("_") and not v.get("removed")}
    st = {k: step_state(v) for k, v in posts.items()}
    part = {k: str(v.get("part") or k) for k, v in posts.items()}
    qs = sorted((k for k in posts if st[k] == "you"), key=lambda k: str(posts[k].get("created_at") or ""))
    out += ["", "## Open questions (%d)" % len(qs)]
    for k in qs:
        p, pt = posts[k], part[k]
        wr = re.compile(r"(?<![\w-])(%s|%s)(?![\w])" % (re.escape(pt), re.escape(k)))
        blocks = []
        for j, q in posts.items():
            if j == k or part[j] == pt or st[j] in ("done", "closed"):
                continue
            text = " ".join(str(q.get(f) or "") for f in ("parent", "status", "blocked_by", "title"))
            if str(q.get("parent") or "") in (pt, k) or wr.search(text):
                blocks.append("%s (%s)" % (part[j], _short(q.get("status"), 40) if q.get("status") else st[j]))
        dflt = p.get("default_option") or ""
        age = "date unknown" if p.get("date_unknown") else _age(str(p.get("created_at") or ""), now) + " old"
        out.append("- %s %s: %s%s%s" % ("`%s`" % k if pt == k else "%s `%s`" % (pt, k), age, _short(p.get("title"), 90),
                                               (" · default: " + _short(dflt, 60)) if dflt else "",
                                               (" · blocks " + ", ".join(list(dict.fromkeys(blocks))[:4])) if blocks else ""))
    if not qs:
        out.append("none")
    owner = CONFIG.get("fields", {}).get("owner", "owner")
    since_t = now - timedelta(days=days)
    his = []
    for c in comments.values():
        if not isinstance(c, dict) or c.get("from") != owner or not c.get("created_at"):
            continue
        try:
            if iso(c["created_at"]) < since_t:
                continue
        except ValueError:
            continue
        if c.get("like"):
            what = "Like" + ((" on comment " + str(c["comment_id"])) if c.get("comment_id") else "")
        elif c.get("answer"):
            what = "Answer: " + _short(c.get("answer"), 80)
        else:
            what = '"%s"' % _short(c.get("text"), 140)
        his.append((c["created_at"], "%s on %s: %s" % (c["created_at"][5:16].replace("T", " "), c.get("post_id"), what)))
    his.sort()
    out += ["", "## The owner's decisions, last %d days (%d)" % (days, len(his))]
    if len(his) > limit:
        out.append("(the %d most recent; the rest: `kit.py since %s`)" % (limit, zstamp(since_t)))
    out.extend("- " + line for _, line in his[-limit:])
    if not his:
        out.append("none")
    return out

def adopt_trains(url=None, token=None, dry_run=False, db_path=None, m=None):
    """CL28, once per board: a post made before the kit's trains has a `part` but no `train`, so neither `resume` nor
    the orchestrator's task list sees it (Harmonize: HL6, VR5, HL5, the A3 posts). Each gets its train from its part's
    letters (HL6 -> HL, A3-data -> A), written as `launch` writes a post: on the local board (started if needed, as
    a web session does), then each post's own pinned write (`artifact post`, CL91) when the board is an Artifact."""
    posts, _ = _load_board_docs(m or ROOT, db_path=db_path)
    plan = {}
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or str(p.get("train") or "").strip():
            continue
        t = _train_key(pid, p)
        if t:
            plan.setdefault(t, []).append(pid)
    if dry_run or not plan:
        return {"trains": plan, "written": 0}
    url = url or local_board_url()
    if not _ensure_local_board(url):
        raise Conflict("no local board at %s (run `python3 -I .kit/web_takeover.py` first)" % url)
    token = _resolve_board_token(token)
    n = 0
    for t, ids in plan.items():
        for pid in ids:
            if _local_update(url, token, "posts", pid, {"train": t}) is not None:
                n += 1
    out = {"trains": plan, "written": n}
    if artifact_here():
        out["push"] = artifact_posts([pid for ids in plan.values() for pid in ids], url=url, token=token)[0]   # CB1
    return out


def adopt_text(r):
    n = sum(len(v) for v in r["trains"].values())
    lines = ["%d post(s) without a train, in %d train(s): %s" % (n, len(r["trains"]), ", ".join(
        "%s (%d)" % (t, len(v)) for t, v in sorted(r["trains"].items())))]
    if r.get("written"):
        lines.append("%d written on the local board." % r["written"])
    if r.get("push"):
        lines.append(r["push"].rstrip())
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the command index (CL28)
# The owner, 2026-11-23: "Why are all the sessions skipping the kit's scripts???" A session asked to build something
# wrote new code before looking for the kit's own command (CL28 itself: a brief that repeated resume, an adoption that
# bypassed artifact load). `kit.py commands <word>` is the index; it comes to a session when it edits the kit's own files
# (lesson K3, resume and kit_memory_jit.py), never to every part (2026-11-25: six of six read 6,600 characters of it for
# a script that had nothing to do with the kit); a test
# keeps every kit.py command in it, so it cannot go stale.
COMMANDS = [
    # (need, command, what it does)
    ("read the board", "kit.py resume", "every train's open steps (the task list), live sessions, open questions (age, default, what each blocks), the owner's decisions of the last 3 days, the owner's unanswered comments, attached boards; run it before answering the owner; again in the same session it prints only what changed since the last one (`--full`: all of it)"),
    ("read the board", "kit.py guide [case]", "one case of the orchestrator's guide, when it comes up (resume lists them)"),
    ("ask him", "kit.py ask --title T --option A --option B --default A --deadline D [--needs N]", "one question post in his lane, whole; never a question in a thread"),
    ("launch and finish", "kit.py acted <review id> --how H", "M16: what you did with a review's finding (a message to its part, or dropped: why); the orchestrator's Stop counts it"),
    ("launch and finish", "kit.py integrated <post>... [--state on the trunk|superseded|missing --commit SHA --why W --by P]", "IA1: where each step stands against the trunk (exit 1 naming any left out); with --state, said on its post: on the trunk with the commit that holds it, or superseded / missing with why"),
    ("launch and finish", "kit.py land <post>", "a reviewed step's branch onto the trunk, its check and every suite its changes touch run on the two together; never forced (CL85); held while its real-project run is pending unless the owner wrote `--anyway` under its post (G1); `land --all --said \"<his words>\"`: his \"merge everything\", each step landing without its real run named on the board first"),
    ("write the board", "kit.py red <suite> [--main SHA] | --list", "a suite red on main as one planned damage step (never a second while one is open); run_all_tests.py calls it on a red-on-main sighting (CL85)"),
    ("launch and finish", "kit.py reviewed <post> <continue|redirect|stop> --review-id <CR-...>",
     "a review's verdict on the post, with the commit it read (review_commit, and on its comment): land merges that one (CL71)"),
    ("git copy", "kit.py landing | save | checkpoint", "which steps may reach the trunk; save work in progress to wip/<branch> or checkpoint on the step's branch (CL17)"),
    ("save the board", "kit.py keep", "the board here into git, committed and pushed (git is the record)"),
    ("read the board", "kit.py resume --role orchestrator|part|clerk|review [--post P]", "what that role needs and nothing else: a session starts from it alone (lessons, launch workflow, tests, how to report)"),
    ("memory", "kit.py lessons [--role R] [--files F...] | lessons check [--ask]", "the lessons a role needs / refuse untagged ones, ones only a project doc holds, a \"be careful\" remedy, and run every entry's check (test:, hook:, code:, refusal:): flags one whose test is gone or fails or whose code no longer exists, lists the unchecked (M7); flags two live entries that contradict and a second claim of authority, and asks which wins (M8); SW3: closes a live rule, observation or fix whose check passes into the archive with the commit that fixed it, flags a dead file, function, command or config key named by the memory, the hooks, the guides or the workflow file, and an archived fix whose check fails again (the stop hook runs it too, printing only changes)"),
    ("memory", "kit.py lessons replace <wins> <goes> | lesson add ... --replaces <id> | ledger observe ... --replaces <id>", "an entry replaces another: the old one goes to the archive with a pointer to its successor"),
    ("memory", "kit.py lessons review [--post] [--days N] | lessons keep <id>", "entries unconfirmed for more than kit.memory.review_days, as a question post on the board (never deleted) / say one still holds"),
    ("memory", "kit.py lesson add <id> --roles R,.. --title T --text X [--files G,..] [--from \"doc id\"]", "a lesson into the memory, tagged with its roles"),
    ("read the board", "kit.py train <train> [--zoom <part>] [--brief | --sections [PART..] | --full PART..]", "a train's steps at three depths: two lines each; their seven fields; a step whole"),
    ("read the board", "kit.py post <id> [--head N]", "one post and its comments"),
    ("plan", "kit.py trains [list | new <train> --goal G | close <train> --why W]", "the trains and their one goal each; a new train's goal before its first step; a train closed when its goal is met (step new refuses a closed or full one)"),
    ("read the board", "kit.py open [--since ISO]", "the owner's comments not answered yet"),
    ("read the board", "kit.py since <ISO>", "what changed on the board since a time"),
    ("read the board", "kit.py session <post>", "the session a post names, and what it left"),
    ("read the board", "kit.py search <words>", "find posts and comments by words"),
    ("read the board", "kit.py queue [--runner R] [--gate]", "the steps waiting for a runner / --gate: the start-now steps not launched nor held (the orchestrator's Stop refuses on them, CL62)"),
    ("launch and finish", "kit.py link <post> [--hours H]", "the one link an outside AI (a runner card, LMArena, another account's app) gets for a post: its invite, scoped to the post: attach files to it (its drop box) and write its result, first (CL56)"),
    ("read the board", "kit.py sections", "which ## sections the owner opens and folds"),
    ("read the board", "kit.py report / doctor [--fix]", "the board's size, columns, oldest question, missing files / full install, hook parity, conflict & sync health"),
    ("sessions", "kit.py sessions record [--file F] / show", "CL64: list_sessions' JSON (as it printed it) kept 30 min under .kit/run, so resume shows each web part by its status_bucket instead of 'not running'; show: the record"),
    ("sessions", "kit.py permission-mode", "the mode the kit starts Claude Code sessions in: every check off once he accepted it, else auto"),
    ("read the board", "kit.py portfolio", "every project of this owner and where each stands"),
    ("write the board", "kit.py sub <post> <number>... | \"<piece>\" [--status doing|done|drop] [--why \"...\"]", "a step's pieces by number (the task's numbered lines) or title, lines on its post; done refuses an open one; a piece the task names drops only with --why"),
    ("launch and finish", "kit.py form <post> [--doing \"...\"]", "a step's result as a file, half filled; `done` sends and checks it"),
    ("launch and finish", "kit.py whoami [name]", "this session's id for a post's session_id (web: session_<id>; else the name given)"),
    ("git copy", "kit.py fresh [--again]", "fetch origin: say when it is behind its trunk or on a stale branch, move the trunk forward when clean (CL53; the SessionStart hook and the first resume run it once a session)"),
    ("launch and finish", "kit.py branches [--delete]", "origin's branches fully on the trunk (finished parts), and with --delete removes them"),
    ("launch and finish", "kit.py web-env [ask] [--id env_...]", "several repos on the web (CL39): the create_environment call (every repo, hooks at user level), its question post, its id for the hand-over"),
    ("launch and finish", "kit.py attach <owner/repo>", "attach another repo (web: the add_repo call, clone next to this project, register, record in the portfolio)"),
    ("read the board", "board_cli.py get|list|query <coll> ...", "raw documents of the local board (prefer the lookups above)"),
    ("read the board", "board_cli.py inbox", "unread owner comments, Likes and option taps, compact"),
    ("write the board", "TaskCreate {train, part} (Claude Code) / kit.py step new", "plan a step: its post (the task, written once); launch generates docs/prompts/<id>.md from it, never by hand"),
    ("write the board", "kit.py step start|complete|drop", "move a step on its train"),
    ("write the board", "kit.py adopt", "once: give posts made before the trains their train (from their part), then each post's pinned write"),
    ("write the board", "board_cli.py set|update|batch <coll> <id> --data JSON", "write a post or a comment on the local board"),
    ("write the board", "board_cli.py reply <post> <comment> --text T", "answer the owner's comment in the owner's thread (marks it read)"),
    ("write the board", "kit_cards.py (agent kit-cards)", "rebuild the Where we are card and the Trains card, never by hand"),
    ("launch and finish", "kit.py launch <post>", "start a part: post in progress, Trains row running, then claude --bg or the create_session call"),
    ("launch and finish", "kit.py claim <post>", "take a step explicitly: your address on its post; its part and review report to you (CL49)"),
    ("launch and finish", "kit.py hold <post> --why W [--release]", "a start-now step not launched yet, with the reason the owner reads (on the post, in resume and the queue, CL62)"),
    ("launch and finish", "kit.py loop <post> --kind K | --decide D", "LG1: a part stopped by a loop reports it with --kind (kind, evidence, branch pushed, \"Loop: check post <id>\"); the orchestrator decides with --decide; a bare call only reads (OF1)"),
    ("launch and finish", "kit.py unreached <post> --why W", "a part (or review) could not reach its orchestrator: the post says so, every orchestrator's resume lists it"),
    ("launch and finish", "kit.py batch run ITEMS.json [--after N --max-rate R --flag RX]", "CN1: a batch of sessions, sub-agents, trials or suites: one item per kind first (the canary), checked (no error, outputs present, no flag), stopped with what it saw; then the rest, stopped when errors or flags pass the threshold; the guard refuses a raw loop of claude -p"),
    ("launch and finish", "kit.py capacity / device.py run -- <cmd>", "the device's session cap / run a heavy job when it fits in memory"),
    ("launch and finish", "kit.py intent <post>", "before any code: his goal and at least 3 cases beyond the literal task (one [outside]) from the form onto the post; done refuses a case with no test or no stress test"),
    ("launch and finish", "kit.py goal-test <post>", "G1: runs the [goal] case's tests and records on the post whether they read real data (the board, this repo, another clone), not a fixture the step built; done runs it"),
    ("launch and finish", "kit.py done <post>", "check a step's post: format, artifacts, check passes, breaks makes it fail; SW2: refuses a diff that does not reach what states it (a command in COMMANDS and the texts, a platform rule in the capability matrix, a new public function in its map module, a config key's one default in install.py and the guides), naming the file to update"),
    ("launch and finish", "kit.py review <post> | --train T", "start the review of a step or a train"),
    ("launch and finish", "kit.py pair <post>", "a blind before/after picture pair for a visual step"),
    ("launch and finish", "end_session.py", "commit check, push, merge onto the trunk when allowed"),
    ("launch and finish", "handover.py --role R", "a context reset: a fresh session under the same name"),
    ("Artifact and web", "web_takeover.py [save]", "a web session: the board from git and the steps to continue / the board back to git"),
    ("Artifact and web", "kit.py artifact post <id> [--again]", "CL91: your own post (and your comments under it) to the Artifact: an update pinned to the version the last reply named; a refusal re-reads that one document and retries once"),
    ("Artifact and web", "kit.py artifact where", "the Artifact's url and its collection prefix (`<prefix>posts`, `<prefix>comments`): an attached board's documents live under repos/<id>/, never the host project's top-level posts"),
    ("Artifact and web", "kit.py artifact read", "CL91: the board read a session starts from (posts changed since this copy, comments since; filtered, to files), then what it saved into the local copy"),
    ("Artifact and web", "kit.py reconcile", "the board here vs its git copy: the newer copy of each document wins"),
    ("Artifact and web", "kit.py leader [status|claim|heartbeat|release]", "the local-leader lease (board/leader.json on board-mirror, 60 min): while a computer's orchestrator leads, the web one only takes steps it has not and writes git, not the Artifact"),
    ("Artifact and web", "kit_artifact_sync.py", "the repo's documents and files into the Artifact for its viewers"),
    ("Artifact and web", "update_board.py", "the Artifact's page to the kit's current page"),
    ("git copy", "kit.py init|sync|sync-db|mirror-sync|reads|receive|publish|diff|push", "the board's git copy (board-mirror): make it, fill it, compare it, send it (mirror-sync: after every step change, debounced; --final at a session's end)"),
    ("memory", "kit.py compact", "post every open awaits point (a question post) and open issue (an issue post, never doubled) on the board, then archive the awaits file, the states and issues the board now holds, and old lessons; on an Artifact board nothing leaves memory until each post's pinned write landed (`artifact post`); refused if the project's memory checker goes red (--dry-run lists the posts)"),
    ("memory", "kit.py ledger show|observe|decide|distil|propose|field|broke|moves|open|confirm|check|init|cluster|route", "3-layer memory ledger: silent scoped observations -> mechanical invariants (hooks) -> owner-confirmed distilled principles; EM3: `cluster` files new entries by theme at every session end, `route [--due|--apply]` sends repeats and his unchecked rules to the live step that owns them (the kit-route agent runs it)"),
    ("setup", "kit.py welcome [--post]", "the welcome post: what the board does and what can run now"),
    ("setup", "install.py <project> [--update]", "install or update the kit in a project (every present runtime)"),
    ("setup", "kit_import.py / step0_scan.py", "a person's state from their chats / a project's step 0 profile"),
    ("measure", "kit.py usage compare --before <kit commit|date> --after <...> [--role part|orchestrator|clerk|review]", "tokens, cost, turns, tool calls, board bytes per role, median and total with n, before vs after a kit change (CL37)"),
    ("measure", "kit.py usage show --commands [--role R] [--transcripts GLOB] / compare ... --commands", "cost per command: each result's size and its carry (tokens x calls after it, cache read price), top commands per role, runs of commands repeated in 3+ sessions as script candidates (M6)"),
    ("measure", "kit.py breach scan [<post>] --transcript F|--self [--role R] [--write] | show [--days N]", "BL1: every breach of a session read from its transcript (intent rushed, code before the intent, suite reruns, a claim with nothing written, a piece marked done while open, comments unread, a raw board write after a refusal, a step completed with its real run owed, a dropped step launched, the owner's corrections): each a redo row, fault its own"),
    ("measure", "kit.py redo show [--days N] | refused|passed --cmd done --post P [--why W] | relaunch --post P --why W | link --cause C --post P", "CL89: the redo log, written by the kit itself (done, launch --continue, the stop hook's and end_session's pushes (RF1); its sync rows are from before CL91; a row not written says why): whose fault, minutes, tokens; a cause twice becomes a step; CU1: `link` names the step that covers a cause"),
    ("measure", "kit.py usage record|show|push|import-ccr", "one session's usage row from its transcript (the Stop/SessionEnd hook does it, no model call) / the rows / onto the ledger branch kit-usage / rows from saved get_session records"),
    ("read the code", "kit.py map [<domain> ...] [--check [<domain> ...]]", "MAP6, the way into the code: the map is domain modules (.board/map/modules/<domain>.json: entries, the owner's request -> the anchors to read; pipes; traps; claims not to cite), every anchor a name resolved live to its file and line, the whole map rendered on demand (never committed); --check fails only when an anchor names what is no longer there; done checks the modules a step touched"),
    ("read the code", "kit.py map --build [--root DIR] [--out DIR] [--config F] | --check-external | flow <file|thing|route> [--to T]", "the generated map of any project (M1): overview, a card per area, joins.md (UI fields sent vs schema accepted: dropped fields, write routes with no CSRF/auth, uncalled handlers, never-read fields), map.json; `map flow` walks its links from one point, each check run live, the first failing link named as the leak"),
    ("tests", "run_all_tests.py [--all] | --clean [--yes] [--older H]", "the kit's tests, each suite in its own temp folder that fails it if anything is left there (CL52) / the folders past test runs left in the temp folder: a dry run, --yes removes them"),
    ("index", "kit.py commands [word|all]", "the topics / the commands a word finds / every one"),
]


def commands_text(word=None):
    if not word:                                              # the topics; a word (or `all`) gives the commands
        topics = list(dict.fromkeys(n for n, _, _ in COMMANDS))
        return "# The kit's commands: `python3 -I .kit/kit.py commands <word>` (or `all`)\nTopics: %s\n" % ", ".join(topics)
    word = None if word == "all" else word
    rows = [r for r in COMMANDS if not word or word.lower() in " ".join(r).lower()]
    out = ["# The kit's commands (python3 -I .kit/<script>; reuse, never rebuild)"]
    need = None
    for n, cmd, what in rows:
        if n != need:
            out += ["", "## " + n]
            need = n
        out.append("- `%s`: %s" % (cmd, what))
    if not rows:
        out.append("nothing matches %r: `kit.py commands all` lists them" % word)
    return "\n".join(out) + "\n"

# ---------------------------------------------------------------- attached boards (cross-repo, kit_repos/_index)
def _repo_id(name):
    """Same id as board_server.py and kit_artifact_sync.py give an attached repo."""
    return re.sub(r"[^a-z0-9_-]+", "-", str(name).lower()).strip("-")


def _read_mirror_board(clone):
    """{posts, comments} of a clone's board: its local board database, else its board-mirror branch (git objects,
    nothing checked out), as kit_artifact_sync.py boards reads it."""
    out = {"posts": {}, "comments": {}}
    db = os.path.join(clone, ".kit", "board_data", "board.db")
    if os.path.isfile(db):
        try:
            p, c = _load_board_docs(clone, db_path=db)
            if p or c:
                return {"posts": p, "comments": c}
        except sqlite3.Error:
            pass
    try:
        branch = json.load(open(os.path.join(clone, ".kit", "config.json"), encoding="utf-8")).get("mirror", {}).get("branch")
    except (OSError, ValueError, AttributeError):
        branch = None
    branch = branch or "board-mirror"

    def git(*args):
        return subprocess.run(["git", "-C", clone] + list(args), capture_output=True, timeout=60)
    try:
        git("fetch", "-q", "origin", "%s:refs/remotes/origin/%s" % (branch, branch))
        ref = next((r for r in ("origin/" + branch, branch) if git("rev-parse", "--verify", "--quiet", r).returncode == 0), None)
        if not ref:
            return out
        arc = git("archive", "--format=tar", ref, "board")
    except (OSError, subprocess.SubprocessError):
        return out
    if arc.returncode != 0 or not arc.stdout:
        return out
    import io
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:*") as tf:
        for mem in tf.getmembers():
            parts = tar_name(mem.name).split("/")
            if not mem.isfile() or len(parts) != 3 or parts[0] != "board" or parts[1] not in out or not parts[2].endswith(".json"):
                continue
            try:
                data = json.loads(tf.extractfile(mem).read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError, AttributeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("data"), dict) and set(data) <= {"id", "data", "version", "updated_at"}:
                data = data["data"]
            if isinstance(data, dict):
                out[parts[1]][parts[2][:-5]] = data
    return out


def _attached_rows():
    """Which boards are attached to this one, without reading them: [{id, name, github, path}], from the config's
    portfolio, the Artifact's kit_repos/_index and the repos/<id>/ folders a pull saved in the local copy's in/."""
    cfg = _kit_config()
    me = {_repo_id(cfg.get("project") or os.path.basename(ROOT))}
    rows = []
    for item in cfg.get("portfolio") or []:
        if isinstance(item, dict):
            gh = str(item.get("github") or "")
            gh = gh[len("github:"):] if gh.startswith("github:") else gh
            rows.append({"name": str(item.get("name") or gh.split("/")[-1] or os.path.basename(str(item.get("path") or ""))),
                         "github": gh.strip("/"), "path": item.get("path")})
    in_dir = os.path.join(_art_dir(), "in")
    idx = _read_json(os.path.join(in_dir, "kit_repos", "_index.json")) or {}
    if isinstance(idx.get("data"), dict):
        idx = idx["data"]
    for r in idx.get("repos") or []:
        if isinstance(r, dict):
            rows.append({"name": str(r.get("name") or r.get("id") or ""), "id": r.get("id"), "github": str(r.get("github") or "")})
    for d in sorted(glob.glob(os.path.join(in_dir, "repos", "*")) + glob.glob(os.path.join(ROOT, ".kit", "attached", "*"))):
        if os.path.isdir(d):
            rows.append({"name": os.path.basename(d), "id": os.path.basename(d), "github": ""})
    boards, seen = [], {}
    for r in rows:
        rid = _repo_id(r.get("id") or r.get("name") or "")
        if not rid or rid == "all" or rid in me:
            continue
        if rid in seen:
            b = seen[rid]
            b["github"] = b["github"] or r.get("github") or ""
            b["path"] = b.get("path") or r.get("path")
            continue
        seen[rid] = dict(r, id=rid)
        boards.append(seen[rid])
    return boards


def _attached_ids():
    return [b["id"] for b in _attached_rows()]


def _attached_boards():
    """The boards attached to this one: [{id, name, github, clone, posts, comments, source}]. Which boards: the
    config's portfolio and the Artifact's kit_repos/_index (when an ArtifactData read saved it in the local copy's in/
    folder, CL91). Their posts and comments: the board's clone (its local board, else its board-mirror
    branch), with what the Artifact holds under repos/<id>/ laid over it (comments written on the page land there)."""
    boards = _attached_rows()
    in_dir = os.path.join(_art_dir(), "in")
    up = os.path.dirname(ROOT)
    for b in boards:
        gh_name = b["github"].split("/")[-1] if b["github"] else ""
        cands = [b.get("path"), os.path.join(up, gh_name) if gh_name else None, os.path.join(up, b["name"]), os.path.join(up, b["id"])]
        b["clone"] = next((os.path.abspath(c) for c in cands if c and os.path.isdir(os.path.join(c, ".git"))
                           and os.path.abspath(c) != ROOT), None)
        # CL32's store of a board with no clone here: only `artifact load` wrote it, and CL91 removed that command;
        # nothing writes it since (SW1), so it is read when an older container left one, never expected
        store = os.path.join(ROOT, ".kit", "attached", b["id"])
        b["store"] = store if os.path.isfile(os.path.join(store, ".kit", "board_data", "board.db")) else None
        docs = _read_mirror_board(b["clone"]) if b["clone"] else {"posts": {}, "comments": {}}
        sources = ["its clone %s" % b["clone"]] if b["clone"] and (docs["posts"] or docs["comments"]) else []
        if b["store"]:
            try:
                sp_, sc_ = _load_board_docs(b["store"], db_path=os.path.join(b["store"], ".kit", "board_data", "board.db"))
                for coll, got in (("posts", sp_), ("comments", sc_)):
                    for k, v in got.items():
                        docs[coll].setdefault(k, v)
                if sp_ or sc_:
                    sources.append("the Artifact's repos/%s loaded here (.kit/attached/%s)" % (b["id"], b["id"]))
            except sqlite3.Error:
                pass
        n_art = 0
        for coll in ("posts", "comments"):
            for f in sorted(glob.glob(os.path.join(in_dir, "repos", b["id"], coll, "*.json"))):
                d = _read_json(f)
                if isinstance(d, dict) and isinstance(d.get("data"), dict) and "id" in d:
                    d = d["data"]
                if isinstance(d, dict):
                    docs[coll][os.path.basename(f)[:-5]] = d
                    n_art += 1
        if n_art:
            sources.append("the Artifact's repos/%s (local copy)" % b["id"])
        b.update(docs)
        b["source"] = " + ".join(sources) or "nothing here"
        b["branches"] = []
        if b["clone"]:
            try:
                rb = subprocess.run(["git", "-C", b["clone"], "branch", "-r", "--format=%(refname:short)"],
                                    capture_output=True, text=True, timeout=30).stdout
                b["branches"] = [x.split("/", 1)[1] for x in rb.splitlines() if x.startswith("origin/") and "HEAD" not in x]
            except (OSError, subprocess.SubprocessError):
                pass
    shown = [b for b in boards if b["clone"] or b["store"] or b["posts"] or b["comments"]]
    skipped = [b["id"] for b in boards if b not in shown]
    return shown, skipped


def _attached_step_detail(board, pid, p, stopped):
    """Indented lines under an attached board's open step: branch, last checkpoint, relaunch line."""
    part = str(p.get("part") or "")
    s = re.escape(part.lower())
    brs = [x for x in board.get("branches") or [] if part and re.search(r"(^|[-/_])%s$" % s, x.lower())]
    if p.get("branch") and p["branch"] not in brs:
        brs.insert(0, str(p["branch"]))
    out = []
    if brs:
        ck = ""
        if board.get("clone"):
            try:
                ck = subprocess.run(["git", "-C", board["clone"], "log", "-1", "--format=%h %cI %s", "origin/" + brs[0]],
                                    capture_output=True, text=True, timeout=30).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                ck = ""
        out.append("  branch %s%s" % (", ".join("`%s`" % x for x in brs), (" · last checkpoint %s" % ck[:100]) if ck else ""))
    elif p.get("updated_at"):
        out.append("  no branch found · last update %s" % str(p["updated_at"])[:16].replace("T", " "))
    st = str(p.get("status") or "").lower()
    if stopped and ("progress" in st or st == "planned") and str(p.get("column") or "info").lower() == "info":
        prompt = "docs/prompts/%s.md" % pid
        has = bool(board.get("clone")) and os.path.exists(os.path.join(board["clone"], prompt))
        where = "in %s's clone (%s)" % (board["id"], board["clone"]) if board.get("clone") else "in a clone of %s" % (board.get("github") or board["id"])
        if has or brs:
            out.append("  relaunch %s: %s" % (where, _launch_line(part or pid, prompt) if has else
                       "continue from branch `%s` (no prompt file %s there)" % (brs[0], prompt)))
        elif p.get("session_id"):
            out.append("  relaunch %s: no prompt file and no branch for it; ask its orchestrator or the owner" % where)
    return out


def resume(m, db_path=None, alive=None, cli=None, session=None, now=None):
    """Everything a fresh orchestrator needs after a context reset, from the board alone: each active train's steps
    (the task list to rebuild, one TaskCreate each with metadata {train, part}), which part sessions still run, and
    what of the owner's waits for an answer; then the same for each attached board (kit_repos/_index), under its
    own heading, with its id so a reply goes to repos/<id>/comments."""
    pl = _platform(cli)
    posts, comments = _load_board_docs(m, db_path=db_path)
    if alive is None:
        alive = _alive_sessions() if _rule("alive_check", pl) == "claude_agents" else None
    out = ["# Resume (from the board; nothing else carries over)"]
    out += red_main_lines(posts)                      # CL85: before any train
    lines, n_active = _train_lines(posts, alive)
    out.extend(lines)
    out.extend(unnamed_open_steps(posts, "\n".join(lines)))
    if not n_active:
        out.append("")
        out.append("No train has an open step.")
    else:
        out += _resume_queue(posts)
    out.extend(_resume_extras(posts, comments, now=now, session=session))
    dl = device_line()
    if dl:
        out.append("")
        out.append("## This device")
        out.append(dl + ("" if (dl.startswith("Device: cloud") or not _rule("device_cap_gate", pl)) else " A launch past the cap is refused "
                   "(`.kit/device.py --gate`, the guard): the step waits, planned, until a session ends; launch it then."))
    out.append("")
    out.append("## The owner's unanswered comments")
    try:
        out.append(open_(m))
    except Exception as e:  # the copy may be mid-sync; the orchestrator can rerun `kit.py open`
        out.append("(could not read: %s)" % e)
    try:
        boards, skipped = _attached_boards()
    except Exception as e:  # never lose the host's resume over an attached board
        boards, skipped = [], []
        out.append("")
        out.append("(attached boards: could not read: %s)" % e)
    for b in boards:
        out.append("")
        out.append("## Attached board %s%s" % (b["id"], (" (%s)" % b["github"]) if b.get("github") else ""))
        out.append("Read from %s." % b["source"] + ("" if b.get("clone") else
                   (" No clone here: %s is not in this session's environment; the orchestrator starts in the one holding "
                    "every repo (`kit.py web-env`)." % (b.get("github") or b["id"])) if web_env() else
                   " No clone here: clone %s next to this repo (`kit.py web-env` on the web: one environment holding "
                   "every repo), run resume again." % (b.get("github") or b["id"])))
        lines, n = _train_lines(b["posts"], alive, h="###", board=b)
        out.extend(lines)
        if not n:
            out.append("No train of %s has an open step." % b["id"])
        out.append("")
        out.append("### The owner's unanswered comments on %s (answer in repos/%s/comments)" % (b["id"], b["id"]))
        try:
            ol = _open_of(b["comments"], empty=False)
        except Exception as e:
            ol = ["(could not read: %s)" % e]
        out.extend(["[repo %s] %s" % (b["id"], x) for x in ol] or ["nothing of his open on %s" % b["id"]])
    if skipped:
        out.append("")
        out.append("(Not read: %s: listed as attached, but no clone here and nothing of it in the local copy.)"
                   % ", ".join(skipped))
    if boards and artifact_here() and not glob.glob(os.path.join(_art_dir(), "in", "repos", "*")):
        out.append("")
        out.append("(Comments written on the Artifact page on an attached board live only there: an ArtifactData `query` "
                   "of repos/<id>/comments with a `where` and `out_dir` brings them, then resume again.)")
    out.append("")
    tlist = _rule("task_list", pl)
    if tlist == "agy_step":
        out.append("Resume in agy: cross-check each session UUID above with `manage_subagents(Action=\"list\")`. "
                   "Plan and update steps with `python3 -I .kit/kit.py step new|start|complete|drop` (the train IS your "
                   "task list). A step whose session is not running and not done: check its branch (`git branch -a`) "
                   "and continue it with `python3 -I .kit/kit.py launch <post> --continue` (or `--take` from another runner) or ask the owner."
                   + (" Each step belongs to a board: this one (\"%s\") or the attached board named in its heading; "
                      "an attached board's step is planned, updated and continued in that board's clone (its relaunch "
                      "line), and a reply to the owner's comment there goes to repos/<id>/comments."
                      % _repo_id(_kit_config().get("project") or os.path.basename(ROOT)) if boards else ""))
    elif tlist == "step_cli":
        out.append("Manage steps with `python3 -I .kit/kit.py step new|start|complete|drop` (the train IS your task list; "
                   "no session can be started here): do the next open step yourself on a branch of its own.")
    elif boards:
        out.append("Rebuild your task list: one TaskCreate per open step above ([r] too: completing its task lands it, or starts its review on a milestone step), subject \"<PART> <title>\", metadata "
                   "{\"board\": \"<id>\", \"train\": \"<train>\", \"part\": \"<PART>\"} (board: this board's id \"%s\", or the "
                   "attached board's id from its heading; the existing post is adopted, not duplicated); TaskUpdate "
                   "in_progress for each [~]. A step whose session is \"not running\" and not done: relaunch it with its relaunch "
                   "line (`kit.py launch <post> --continue`; an attached board's step from its own clone), within the device "
                   "cap, without asking; only a step that waits on the owner waits for his answer (CL17)."
                   % (_repo_id(_kit_config().get("project") or os.path.basename(ROOT))))
    else:
        out.append("Rebuild your task list: one TaskCreate per open step above ([r] too: completing its task lands it, or starts its review on a milestone step), subject \"<PART> <title>\", metadata "
                   "{\"train\": \"<train>\", \"part\": \"<PART>\"} (the existing post is adopted, not duplicated); "
                   "TaskUpdate in_progress for each [~]. A step whose session is \"not running\" and not done: relaunch it with its "
                   "relaunch line (`kit.py launch <post> --continue`), within the device cap, without asking; only a step that "
                   "waits on the owner waits for his answer (CL17).")
    return resume_fit("\n".join(out) + "\n")


# ---------------------------------------------------------------- DY1: resume fits its budget by itself
# The owner, 2026-12-04: "they use real data, but they don't actually work with real data, otherwise it would dynamically
# adjust always without turning red". LR1's bar stays where it is (never raised); as the board grows, resume folds its
# least useful lines first, section by section, until it fits: a step's detail lines, then goals and history pointers,
# then long lines cut short, then each item down to its id. An item (a step, a question, a red suite, a comment) is never
# dropped: each open step and question stays named, so a board whose open items alone pass the bar prints them all.
# signal: LR1's bar (tests/test_lr1_lean_resume.py I3, R18): the fold aims under it, so the measured largest resume a
# session worked from (RESUME_MAX_BYTES) is never reached as the board grows
RESUME_BYTES = 20000                                  # LR1's bar (tests/test_lr1_lean_resume.py I3), R18
RESUME_FOLD_NOTE = ("(folded to fit %d bytes: the details are a command away: `kit.py train <train>` a train whole, "
                    "`kit.py post <post>` a step, `kit.py queue` the queue)")
# least useful first; a section not named here comes before the last three
_FOLD_ORDER = ("## This device", "## The owner's decisions", "## The queue", "## Attached board", "## Train ",
               "## Open questions", "## Red on main", "## The owner's unanswered comments")
_ITEM = re.compile(r"^(?:- |\d+\. |\[repo )")


def _fold_rank(head):
    for i, p in enumerate(_FOLD_ORDER):
        if head.startswith(p) or head.startswith("#" + p):
            return i
    return len(_FOLD_ORDER) - 3.5


def _fold_item(line, width):
    """An item line cut to `width` characters, never inside a `code` span (a post id) and never losing one: the spans
    past the cut follow it. Width 0: the line up to its first span, then its other spans alone (no prose); its first
    60 characters when it names none."""
    spans = [m for m in re.finditer(r"`[^`]+`", line)]
    if not spans:
        cut = width or 60
        return line if len(line) <= cut else line[:cut].rstrip() + "…"
    if width and len(line) <= max(width, spans[0].end()):
        return line
    cut = max(width, spans[0].end()) if width else spans[0].end()
    while any(m.start() < cut < m.end() for m in spans):
        cut = next(m.end() for m in spans if m.start() < cut < m.end())
    rest = [m.group(0) for m in spans if m.start() >= cut]
    return line[:cut].rstrip() + ("…" if cut < len(line) else "") + ("".join(" " + x for x in rest))


def unnamed_open_steps(posts, shown):
    """DY1: the open steps the trains' cap (RED-LR1-3) leaves out of `shown`, named by post id in one line: the cap keeps
    the trains part from growing, this keeps every open step named; resume_fit folds the rest around it."""
    hidden = []
    for pid, p in sorted((posts or {}).items(), key=lambda kv: (str(kv[1].get("train") or "") if isinstance(kv[1], dict) else "", kv[0])):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or not str(p.get("train") or "").strip():
            continue
        if (step_state(p) not in ("done", "closed") or review_due(p)) and "`%s`" % pid not in shown:
            hidden.append(pid)
    return ["", "- open steps not shown above (%d): %s" % (len(hidden), " ".join("`%s`" % x for x in hidden))] if hidden else []


def resume_fit(text, budget=None):
    """DY1: `text` folded until it fits `budget` bytes (RESUME_BYTES), least useful lines first; items never dropped."""
    budget = RESUME_BYTES if budget is None else int(budget)
    size = lambda ls: len(("\n".join(ls) + "\n").encode("utf-8"))  # noqa: E731
    lines = text.rstrip("\n").split("\n")
    if size(lines) <= budget:
        return text
    note = RESUME_FOLD_NOTE % budget
    room = budget - len(note.encode("utf-8")) - 2
    # sections: [head index, end index) by "##"/"###" headings; the text before the first and after the last stays whole
    heads = [i for i, ln in enumerate(lines) if ln.startswith("## ") or ln.startswith("### ")]
    if not heads:
        return text
    tail = len(lines)
    while tail > heads[-1] + 1 and not lines[tail - 1].startswith(("- ", "  ")) and not _ITEM.match(lines[tail - 1]):
        tail -= 1                                      # the closing paragraph after the last section is kept as it is
    spans = [(h, (heads[k + 1] if k + 1 < len(heads) else tail)) for k, h in enumerate(heads)]
    order = sorted(range(len(spans)), key=lambda k: (_fold_rank(lines[spans[k][0]]), -k))
    body = {k: lines[a + 1:b] for k, (a, b) in enumerate(spans)}

    def stage_repeats(ls):                             # what a step's detail says twice: a second checkpoint, no checklist
        out, seen = [], False
        for ln in ls:
            if not ln.startswith("  "):
                seen = False
            elif ln.startswith("  no checklist"):
                continue
            elif "checkpoint `" in ln:
                if seen:
                    continue
                seen = True
            out.append(ln)
        return out

    def stage_history(ls):                             # the done steps' pointer (`kit.py train <t>` gives it)
        return [ln for ln in ls if not ln.startswith("- history (")]

    def stage_detail(ls):                              # a step's indented detail lines
        return [ln for ln in ls if not ln.startswith("  ")]

    def stage_goals(ls):
        return [ln for ln in ls if not ln.startswith("goal: ")]

    def stage_cut(width):
        return lambda ls: [_fold_item(ln, width) if _ITEM.match(ln) else
                           (ln[:width].rstrip() + "…" if len(ln) > width else ln) for ln in ls]

    def stage_ids(ls):
        return [_fold_item(ln, 0) for ln in ls if _ITEM.match(ln) or not ln.strip()]

    def whole():
        out = lines[:spans[0][0]]
        for k, (a, _) in enumerate(spans):
            out += [lines[a]] + body[k]
        return out + lines[tail:]

    for stage in (stage_repeats, stage_history, stage_detail, stage_goals, stage_cut(140), stage_cut(90), stage_ids):
        for k in order:
            body[k] = stage(body[k])
            if size(whole()) <= room:
                return "\n".join(whole() + ["", note]) + "\n"
    return "\n".join(whole() + ["", note]) + "\n"


# ---------------------------------------------------------------- M5: a resume prints only what changed
# A session that already ran `resume` gets what changed since its last one (steps, sessions, questions, the owner's
# comments, other writers), or one line; `--full` prints it whole. The first resume of a session, a hand-over (a new
# generation in .kit/handover-<role>.gen) and a takeover (a new session id) print it whole; a compaction clears the
# session's state (kit_session_start.py), so the summary-holder reads it whole again.
# measured: 2026-12-04, the usage ledger's full orchestrator resumes (a session's first, 4 characters a token): 22,008
# 18,684, 20,180, 21,432, 16,364 bytes (11-27 to 12-04); a part's first resume p50 8,836, max 12,456 (93 sessions;
# measure_limits.py resume): no resume is larger than the largest one a session has worked from (R18: LR1's 20,000
# had no measurement behind it; half the real ones were past it). On 2026-12-04 the live board's resume is 22,633: past it, so its
# suite is red on main until resume is trimmed again.
RESUME_MAX_BYTES = 22008
RESUME_DELTA_ROLES = (None, "orchestrator")


def resume_state_path(session, role=None):
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(session or ""))
    return os.path.join(ROOT, ".kit", "run", "resume", "%s-%s.json" % (role or "orchestrator", sid)) if sid else ""


def _handover_gen(role=None):
    try:
        with open(os.path.join(ROOT, ".kit", "handover-%s.gen" % (role or "orchestrator")), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _resume_snapshot(posts, comments, alive=None):
    """What a delta compares: per post its state, per comment who and what, his open comments, the running sessions."""
    ad = answer_delay()
    ps = {}
    for pid, p in (posts or {}).items():
        if not isinstance(p, dict):
            continue
        ps[pid] = {k: str(p.get(k) or "") for k in ("title", "part", "train", "status", "column", "kind", "session_id",
                                                     "updated_at", "done_at", "from", "_board")}
    cs = {}
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and c.get("post_id"):
            cs[cid] = {"post_id": str(c.get("post_id") or ""), "from": str(c.get("from") or ""),
                       "his": bool(ad.is_his(c)), "like": bool(c.get("like")), "answer": str(c.get("answer") or ""),
                       "text": (c.get("text") or "").replace("\n", " ")[:100], "board": str(c.get("_board") or "")}
    try:
        opn = sorted(x.split(" ", 1)[0] for x in _open_of({k: v for k, v in (comments or {}).items()
                                                            if isinstance(v, dict)}, empty=False))
    except Exception:  # noqa: BLE001 - a malformed comment never loses the delta
        opn = []
    return {"posts": ps, "comments": cs, "open": opn, "alive": sorted(alive) if alive is not None else None}


# CL58: the orchestrator's resume sections that posts, comments and sessions do not hold, so a change in one shows in
# a delta (CL39's web environment record printed "nothing new"). Checked and left out: train_lines (it ages with the
# clock: every delta would show it), owner_lines and autonomy_lines (config text, no action), audit_lines and
# memory_line (reports, not something to act on), split/start/inherit lines (from posts and comments: covered).
RESUME_SECTIONS = (("red_main", "Red on main (fix these first: every part meets them)"),
                   ("web_env", "Web environment (several repos)"),
                   ("land", LAND_HEADING),
                   ("unreached", "Parts that could not reach their orchestrator (to claim)"),
                   ("loops", "Loops: parts stopped, waiting for your decision"),
                   ("promised", "Steps you said you would add, not on the board"),
                   ("git_copy", "The record is git, and it is behind"))


def _resume_sections(m, posts, comments, db_path=None):
    """{key: [lines]} of RESUME_SECTIONS as the whole orchestrator resume would print them; a section that fails is
    left out (never lose the delta over one)."""
    out = {}
    makers = {"red_main": lambda: red_main_lines(posts)[2:],
              "web_env": lambda: [x for x in [web_env_state(posts, comments)[1]] if x],
              "land": lambda: land_lines(posts),
              "unreached": lambda: unreached_lines(posts),
              "loops": lambda: loop_lines(posts)[2:],
              "promised": lambda: promised_lines(posts, comments)[3:],
              "git_copy": lambda: ["- " + x for x in git_copy_lines(m, db_path)]}
    for key, _ in RESUME_SECTIONS:
        try:
            out[key] = [str(x) for x in (makers[key]() or []) if str(x).strip()]
        except Exception:  # noqa: BLE001
            pass
    return out


def resume_section_lines(old, new):
    """The RESUME_SECTIONS whose text changed between two snapshots, each printed whole as it is now."""
    os_, ns = old.get("sections"), new.get("sections")
    if not isinstance(os_, dict) or not isinstance(ns, dict):
        return []                                       # a snapshot from before CL58: nothing to compare
    out = []
    for key, head in RESUME_SECTIONS:
        if key not in os_ or key not in ns or os_[key] == ns[key]:
            continue
        out += ["", "## %s" % head] + (ns[key] or ["- (cleared since)"])
    return out


def _resume_docs(m, db_path=None):
    """The host's posts and comments, and each attached board's under `repo:<id>/` (so a change there shows too)."""
    posts, comments = _load_board_docs(m, db_path=db_path)
    posts, comments = dict(posts or {}), dict(comments or {})
    try:
        for b in _attached_boards()[0]:
            for pid, p in (b.get("posts") or {}).items():
                posts["repo:%s/%s" % (b["id"], pid)] = dict(p, _board=b["id"])
            for cid, c in (b.get("comments") or {}).items():
                comments["repo:%s/%s" % (b["id"], cid)] = dict(c, _board=b["id"])
    except Exception:  # noqa: BLE001 - never lose the host's delta over an attached board
        pass
    return posts, comments


def _is_q(p):
    return p.get("kind") == "question" or p.get("column") == "question"


def resume_delta_lines(old, new, since_hhmm, me=None):
    """What changed between two snapshots, grouped; [] when nothing did."""
    op, np_ = old.get("posts") or {}, new.get("posts") or {}
    steps, qs, sess, his, others = [], [], [], [], []

    def name(pid, p):
        return "%s%s" % (("%s " % p["part"]) if p.get("part") else "", (p.get("title") or pid)[:70]) + " (`%s`)" % pid

    for pid in sorted(set(op) | set(np_)):
        a, b = op.get(pid), np_.get(pid)
        if a == b:
            continue
        p = b or a
        bucket = qs if _is_q(p) else steps if (p.get("part") or p.get("train")) and not pid.split("/")[-1].startswith("_") else others
        if a is None:
            bucket.append("- new: %s, %s" % (name(pid, b), b.get("status") or b.get("column") or "open"))
            continue
        if b is None:
            bucket.append("- gone: %s" % name(pid, a))
            continue
        what = []
        for k in ("status", "column"):
            if a.get(k) != b.get(k):
                what.append("%s %s -> %s" % (k, a.get(k) or "-", b.get(k) or "-"))
        if a.get("session_id") != b.get("session_id"):
            sess.append("- %s: session %s -> %s" % (name(pid, b), a.get("session_id") or "none", b.get("session_id") or "none"))
        if not what and a.get("updated_at") != b.get("updated_at"):
            what.append("updated%s" % ((" by %s" % b["from"]) if b.get("from") and b.get("from") != me else ""))
        if what:
            bucket.append("- %s: %s" % (name(pid, b), ", ".join(what)))
    oa, na = old.get("alive"), new.get("alive")
    if oa is not None and na is not None and oa != na:
        sess += ["- now running: %s" % x for x in sorted(set(na) - set(oa))]
        sess += ["- ended: %s" % x for x in sorted(set(oa) - set(na))]
    oc, nc = old.get("comments") or {}, new.get("comments") or {}
    per_post = {}
    for cid in sorted(set(nc) - set(oc)):
        c = nc[cid]
        if c["his"]:
            his.append("- %s on %s: %s" % (cid, c["post_id"], c["text"]))
        elif c["from"] == "owner":
            his.append("- %s on %s: %s" % (cid, c["post_id"], "a Like" if c["like"] else "answered %s" % c["answer"] if c["answer"] else c["text"]))
        else:
            per_post.setdefault((c["post_id"], c["from"]), []).append(cid)
    for (pid, frm), ids in sorted(per_post.items()):
        others.append("- %s wrote %d comment%s on %s (%s)" % (frm or "someone", len(ids), "" if len(ids) == 1 else "s", pid,
                                                               ", ".join(ids[:3]) + (", ..." if len(ids) > 3 else "")))
    gone_open = sorted(set(old.get("open") or []) - set(new.get("open") or []))
    if gone_open:
        his.append("- answered since: %s" % ", ".join(gone_open))
    still = sorted(set(new.get("open") or []) & set(old.get("open") or []))
    out = resume_section_lines(old, new)
    for head, rows in (("Steps", steps), ("Sessions", sess), ("Questions", qs), ("The owner's comments", his),
                       ("Other writers", others)):
        if rows:
            out += ["", "## %s" % head] + rows
    if out and still:
        out += ["", "Still unanswered of his (from before): %s" % ", ".join(still)]
    return out


def resume_delta(m, role=None, session=None, db_path=None, cli=None, full=False, now=None, alive=None):
    """-> the text to print instead of the whole resume, or None (print it whole). Saves this read's snapshot either
    way, so the next resume of this session prints only what changed since this one."""
    if role not in RESUME_DELTA_ROLES:
        return None
    path = resume_state_path(session, role)
    if not path:
        return None                                     # no session id: every resume is whole
    now = now or datetime.now(timezone.utc)
    posts, comments = _resume_docs(m, db_path=db_path)
    if alive is None:
        alive = _alive_sessions() if _rule("alive_check", cli) == "claude_agents" else None
    snap = _resume_snapshot(posts, comments, alive)
    if role == "orchestrator":
        snap["sections"] = _resume_sections(m, posts, comments, db_path=db_path)
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = None
    gen = _handover_gen(role)
    state = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "gen": gen, "db": db_path or "", "snap": snap}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:
        return None
    if full or not isinstance(old, dict) or old.get("gen", "") != gen or old.get("db", "") != (db_path or ""):
        return None                                     # the first of this session, a hand-over, or asked whole
    hhmm = str(old.get("at") or "")[11:16] or "?"
    rows = resume_delta_lines(old.get("snap") or {}, snap, hhmm, me=role or "orchestrator")
    if not rows:
        return "Resume: nothing new since %s UTC (the whole: `kit.py resume%s --full`).\n" % (
            hhmm, " --role %s" % role if role else "")
    return "\n".join(["# Resume: what changed since %s UTC (the whole: `kit.py resume%s --full`)" % (
        hhmm, " --role %s" % role if role else "")] + rows) + "\n"


# ---------------------------------------------------------------- CL32: resume per role, the lessons, real-project tests
ROLES = ("orchestrator", "part", "clerk", "review")
LESSON_HEAD = re.compile(r"^##\s+([A-Za-z0-9][\w.-]*)\s*:\s*(.+?)\s*$")
DOC_LESSON = re.compile(r"(?im)(?:^\s*(?:[#>*_-]+\s*|\d+[.)]\s*)*(?:\*\*|__)?|\*\*|__)lesson\s+([0-9]+[a-z]?)\b")
# a change that touches one of these needs a dry run on a real project before `done` (CL32: CL29's compact passed the
# kit's suite and failed on Harmonize; a kit part's session had only anlonlt/board)
REAL_PROJECT_AREAS = ("compact", "install", "resume", "hook", "artifact")


def _kit_lessons_paths():
    """The kit's own lessons (shipped with the kit: kit/lessons.md here, .kit/lessons.md in a project), then this
    project's (the memory's lessons/*.md)."""
    out = [p for p in (os.path.join(ROOT, "kit", "lessons.md"), os.path.join(ROOT, ".kit", "lessons.md")) if os.path.isfile(p)]
    out = out[:1]                                    # the kit repo has both (the source and its install): read one
    out += sorted(glob.glob(os.path.join(_resolve_memory_dir(), "lessons", "*.md")))
    return out


def parse_lessons(text, source=""):
    """[{id, title, roles, files, from, where, check, text, source}] from lesson Markdown: `## <id>: <title>`, then `roles:`,
    optional `files:` (globs), `from:` (where it was first written), `where: attached` (only a project that has another
    repo attached, or the kit's own) and `check:` (what enforces it, M7: test:/hook:/code:/refusal:) lines, then the
    lesson itself."""
    out, cur = [], None
    for n, line in enumerate(text.splitlines(), 1):
        m = LESSON_HEAD.match(line)
        if m:
            cur = {"id": m.group(1), "title": m.group(2), "roles": [], "files": [], "from": "", "where": "", "check": "", "replaces": "",
                   "replaced_by": "", "confirmed": "", "text": [], "source": source, "_file": source, "line": n}
            out.append(cur)
            continue
        if cur is None:
            continue
        kv = re.match(r"^(roles|files|from|where|check|replaces|replaced_by|confirmed)\s*:\s*(.*)$", line.strip(), re.I)
        if kv and not cur["text"]:
            k, v = kv.group(1).lower(), kv.group(2).strip()
            cur[k] = [x.strip() for x in re.split(r"[,\s]+", v) if x.strip()] if k in ("roles", "files") else v
            continue
        if line.strip() or cur["text"]:
            cur["text"].append(line.rstrip())
    for c in out:
        c["roles"] = [r.lower() for r in c["roles"]]
        c["text"] = "\n".join(c["text"]).strip()
    return out


def all_lessons():
    """The live lessons: a lesson the archive holds as replaced is gone, even from an installed .kit/lessons.md (M8)."""
    out = []
    for p in _kit_lessons_paths():
        try:
            with open(p, encoding="utf-8") as fh:
                out += parse_lessons(fh.read(), os.path.relpath(p, ROOT))
        except OSError:
            continue
    gone = {x["id"] for x in archived_lessons() if x.get("replaced_by")}
    return [x for x in out if x["id"] not in gone]


def _lessons_archive():
    return os.path.join(_resolve_memory_dir(), "archive", "lessons.md")


def archived_lessons():
    try:
        with open(_lessons_archive(), encoding="utf-8") as fh:
            return parse_lessons(fh.read(), os.path.relpath(_lessons_archive(), ROOT))
    except OSError:
        return []


def _touches(globs, files):
    return any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(os.path.basename(f), g) for g in globs for f in files)


def _attaches_repos():
    """This project works on another repo too (one is attached), or it is the kit's own."""
    return bool(_is_kit_source_repo(ROOT) or _kit_config().get("portfolio") or os.path.isdir(os.path.join(ROOT, ".kit", "attached")))


def lessons_for(role, files=None):
    """The lessons a role needs: tagged with it (or `all`); for a part with files, a lesson with `files:` only when it
    touches one of them (a lesson with no files applies to every part)."""
    out = []
    for les in all_lessons():
        if role not in les["roles"] and "all" not in les["roles"]:
            continue
        if les["where"] == "attached" and not _attaches_repos():
            continue
        if role == "part" and les["files"] and files is not None and not _touches(les["files"], files):
            continue
        out.append(les)
    return out


def lessons_check():
    """Errors: a lesson with no roles or an unknown role (refused: nobody would get it); a lesson a project doc
    names (`Lesson 51a` in docs/ORCHESTRATION.md) that the memory does not hold (refused: no resume reads docs)."""
    err = []
    les = all_lessons()
    for x in les:
        if not x["roles"]:
            err.append("lesson %s (%s): no roles: add `roles: %s` under its heading" % (x["id"], x["source"], "|".join(ROLES)))
        bad = [r for r in x["roles"] if r not in ROLES and r != "all"]
        if bad:
            err.append("lesson %s (%s): unknown role %s (roles: %s, all)" % (x["id"], x["source"], ", ".join(bad), ", ".join(ROLES)))
    for x in les:
        why = _led_call("check_error", x.get("check"))
        if why:
            err.append("lesson %s (%s): %s" % (x["id"], x["source"], why))
        vague = _led_call("vague_remedy", x["text"], x.get("check"))
        if vague:
            err.append("lesson %s (%s): its remedy is %r: a lesson names the test, hook, refusal or code that keeps the mistake "
                       "from coming back (`check:` under its heading)" % (x["id"], x["source"], vague))
    for i, rel in _doc_only_lessons(les):
        err.append("lesson %s lives only in %s: move it into the memory, tagged with its roles: "
                   "`python3 -I .kit/kit.py lesson add %s --roles <roles> --from \"%s %s\" --title ... --text ...`"
                   % (i, rel, i, rel, i))
    return err


def _led_call(name, *args, **kw):
    """A kit/ledger.py function, or None when this install has no ledger (an old copy)."""
    led = _load_ledger_mod()
    f = getattr(led, name, None) if led is not None else None
    return f(*args, **kw) if f else None


def _whole_file_lessons():
    """The memory's lesson files written as one lesson a file (`lessons/<date>-<slug>.md`: symptom, cause, remedy; no
    `## <id>:` heading): each is an entry, its id the file's name, its check a `check:` line in it, its date in its name."""
    out = []
    for p in sorted(glob.glob(os.path.join(_resolve_memory_dir(), "lessons", "*.md"))):
        try:
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            continue
        if parse_lessons(text):
            continue
        m = re.search(r"(?mi)^\s*check\s*:\s*(.+?)\s*$", text)
        t = re.search(r"(?m)^#+\s*(.+?)\s*$", text)
        out.append({"id": os.path.splitext(os.path.basename(p))[0], "title": t.group(1) if t else "", "roles": [], "files": [],
                    "from": "", "where": "", "check": m.group(1) if m else "", "text": text.strip(),
                    "source": os.path.relpath(p, ROOT), "_file": os.path.relpath(p, ROOT)})
    return out


def memory_entries():
    """M7: every memory entry a check can hold: the lessons (a heading each, or one a file), and the ledger's live rows
    (fields excepted)."""
    out = list(all_lessons()) + _whole_file_lessons()
    led = _load_ledger_mod()
    if led is not None:
        try:
            rows = led.load_entries(_resolve_memory_dir(), kit_root=ROOT)
        except (OSError, ValueError):
            rows = []
        out += [r for r in rows if r.get("status") == "active" and r.get("kind") in getattr(led, "CHECKED_KINDS", ())]
    return out


def memory_checks(run=False):
    """[{id, status: ok|fail|unchecked, why, since, checks}] for every memory entry; run=True runs the tests and keeps
    their results (.kit/run/memory-checks.json) for the resume and the hook, which never run one."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "check_entry"):
        return []
    ents = memory_entries()
    cache = led.read_checks_cache(ROOT)
    res = [led.check_entry(ROOT, e, run=run, cache=cache) for e in ents]
    if run:
        led.write_checks_cache(ROOT, res, {e["id"]: led.entry_check_value(e) or "" for e in ents})
    return res


def memory_sweep(close=True):
    """SW3: the sweep's lines (kit/ledger.py sweep): live rows fixed in code closed to the archive with their commit,
    dead names in the memory, the hooks' and guides' rules and the workflow file, the unchecked, the come-backs. Never
    the unchecked again here: `lessons check` lists those itself."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "sweep"):
        return []
    md = _resolve_memory_dir()
    if not os.path.isdir(md):
        return []
    res = led.sweep(md, ROOT, close=close)
    res["unchecked"] = []
    res["failing"] = []                          # `lessons check` says a failing check as REFUSED already
    return led.sweep_lines(res)


def alarm_lines():
    """M10: (first, then) lines for the orchestrator's resume; a broken ledger is said, never hidden."""
    try:
        r = _led_call("alarm_lines", _resolve_memory_dir(), kit_root=ROOT, steps=design_steps(), root=ROOT)
    except Exception as e:
        return ["- the ledger's fix kinds and rules could not be read: %s" % e], []
    first, then = r or ([], [])
    d6 = lambda ls: [l.replace("--train <train>", "--post <the step that knows most about it> (D6: never a new step)")  # noqa: E731
                     .replace("plan a design step, not a fourth patch", "hand it to the step that knows most, not a fourth patch")
                     for l in ls]
    return d6(first), d6(then)


def route_due_lines():
    """EM3: the orchestrator's resume (each Done, a hand-over's first one): one line when the session-end counter asks a
    routing, how this platform runs it (`memory_routing` row); [] when not due. A broken ledger is said."""
    md = _resolve_memory_dir()
    own = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.environ.get("KIT_TEST") and os.path.abspath(md).startswith(own + os.sep):
        return []                            # a test run never reads the real repo's ledger
    try:
        due = (_led_call("routing_counter", md) or {}).get("due") or ""
    except Exception as e:  # noqa: BLE001
        return ["- the memory routing counter could not be read: %s" % e]
    if not due:
        return []
    how = _rule("memory_routing")
    if how == "agent":
        return ["- " + ROUTE_AGENT_LINE % due]
    if how == "subagent":
        return ["- ROUTE: %s. Route the memory now: invoke_subagent kit-route, \"route the memory\" (it runs `kit.py ledger "
                "route --apply` and reports one line); never route it yourself." % due]
    return ["- ROUTE: %s. Run `python3 -I .kit/kit.py ledger route --apply` (no subagent here): its one line is the "
            "report." % due]


def design_gate(cmd):
    """CL72: `kit.py launch` and `kit.py land` refuse while an item of resume's "First: what keeps coming back" has no
    `kit.py ledger design` entry: '' when none, else the refusal (each item, its ids, the command that records it)."""
    md = _resolve_memory_dir()
    own = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.environ.get("KIT_TEST") and os.path.abspath(md).startswith(own + os.sep):
        return ""                            # a test run never reads the real repo's ledger (its own temp one: yes)
    try:
        items = _led_call("open_items", md, kit_root=ROOT, steps=design_steps(), root=ROOT) or []
    except Exception as e:                   # a broken ledger is said, never hidden; it blocks nothing by itself
        print("(the ledger could not be read for the design gate: %s)" % e, file=sys.stderr)
        return ""
    if not items:
        return ""
    lines = ["NOT %s: %d item(s) of \"First: what keeps coming back\" have no check that fails under a break, and no live "
             "design step (CL72, EM1: bookkeeping never satisfies a gate). Plan the step for each (TaskCreate {train, part}), "
             "record it, then %s again:" % (cmd.upper(), len(items), cmd)]
    for it in items:
        lines.append("- %s (%s): `%s`" % (it["what"], ", ".join(it["ids"]) or it["kind"], it["command"]))
    return "\n".join(lines)


def memory_line():
    """The orchestrator's one line: entries checked, failing, unchecked."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "memory_line"):
        return ""
    return led.memory_line(memory_checks(run=False), led.read_checks_cache(ROOT).get("at", ""))


def _doc_only_lessons(les):
    """[(id, doc)] of the lessons a project doc names that the memory does not hold."""
    out = []
    known = {x["id"].lower() for x in les} | {x["from"].split()[-1].lower() for x in les if x["from"]}
    docs = [p for p in glob.glob(os.path.join(ROOT, "docs", "**", "*.md"), recursive=True)
            if "%sprompts%s" % (os.sep, os.sep) not in p] + glob.glob(os.path.join(ROOT, "*.md"))
    for p in sorted(set(docs)):
        try:
            with open(p, encoding="utf-8") as fh:
                ids = DOC_LESSON.findall(fh.read())
        except (OSError, UnicodeDecodeError):
            continue
        rel = os.path.relpath(p, ROOT)
        for i in sorted(set(x.lower() for x in ids)):
            if i not in known:
                out.append((i, rel))
    return out


def _refused_lines():
    """What `resume` says of refused lessons: one line a doc (`kit.py lessons check` names each with its command)."""
    docs = {}
    for i, rel in _doc_only_lessons(all_lessons()):
        docs.setdefault(rel, []).append(i)
    out = ["- " + e for e in lessons_check() if " lives only in " not in e]
    for rel, ids in docs.items():
        out.append("- %d only in %s (%s): `python3 -I .kit/kit.py lessons check` gives the command for each" % (len(ids), rel, ", ".join(ids)))
    return out


def lesson_add(lid, roles, title, text, files=(), frm="", check="", replaces=""):
    res = _lesson_add(lid, roles, title, text, files, frm, check)
    if res.get("ok") and replaces:
        r = memory_replace(res["lesson"], replaces)
        res.update({"replaced": r} if r.get("ok") else {"error": r.get("error")})
    return res


def _lesson_add(lid, roles, title, text, files=(), frm="", check=""):
    """A lesson into the memory. It names its check (M7): without one it is written "unchecked" and the answer proposes
    one; a remedy that is only "be careful" with no check is refused."""
    roles = [r.strip().lower() for r in roles if r.strip()]
    if not roles:
        return {"error": "a lesson needs its roles (--roles %s): one no role reads is never read" % ",".join(ROLES)}
    bad = [r for r in roles if r not in ROLES and r != "all"]
    if bad:
        return {"error": "unknown role %s (roles: %s, all)" % (", ".join(bad), ", ".join(ROLES))}
    lid = re.sub(r"[^\w.-]+", "-", str(lid)).strip("-")
    if not lid or not str(title).strip() or not str(text).strip():
        return {"error": "a lesson needs an id, a title and its text"}
    check = str(check or "").strip()
    why = _led_call("check_error", check)
    if why:
        return {"error": why}
    proposed = "" if check else (_led_call("propose_check", ROOT, title, text, list(files)) or "")
    vague = _led_call("vague_remedy", "%s %s" % (title, text), check)
    if vague:
        return {"error": "the remedy is %r: name what keeps the mistake from coming back (a test, a hook, a refusal in a "
                         "command, the code) with --check%s" % (vague, (", e.g. --check \"%s\"" % proposed) if proposed else ""),
                "proposed_check": proposed}
    if check:
        r = _led_call("check_entry", ROOT, {"id": lid, "check": check}, run=False)
        if r and r["status"] == "fail":
            return {"error": "--check %s: %s" % (check, r["why"])}
    d = os.path.join(_resolve_memory_dir(), "lessons")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%s.md" % lid)
    body = ["## %s: %s" % (lid, title.strip()), "roles: %s" % ", ".join(roles)]
    if files:
        body.append("files: %s" % ", ".join(files))
    if frm:
        body.append("from: %s" % frm)
    if check:
        body.append("check: %s" % check)
    body.append("confirmed: %s" % datetime.now(timezone.utc).strftime("%Y-%m-%d"))     # M8: dated from the day it is written
    body += ["", text.strip(), ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(body))
    out = {"ok": True, "lesson": lid, "path": os.path.relpath(path, ROOT)}
    if not check:
        out["unchecked"] = ("nothing runs it: it is given to sessions as unchecked. Add its check: a `check:` line under its "
                            "heading%s" % ((", proposed: `check: %s`" % proposed) if proposed else ""))
        out["proposed_check"] = proposed
    return out


def lessons_enforced_cmd(role=None):
    """EM6: the one command that prints the lessons a check enforces (the ones resume and `kit.py lessons` leave out)."""
    return "python3 -I .kit/kit.py lessons%s --enforced" % ((" --role %s" % role) if role else "")


def _lesson_lines(les, role=None, enforced=False):
    """EM5 (the owner, 2026-12-04: "go ahead with the Gemini fixes"): a lesson a hook, test or refusal enforces, whose check
    holds, prints 0 lines (one count line says they exist); only the unenforced, the unchecked and the failing are printed.
    EM6 (EM5's real-project run: "the count line points at `kit.py lessons`, the command that hides them"): the count line
    names the command that prints them, `kit.py lessons [--role R] --enforced`; with `enforced` every lesson prints."""
    out, quiet = [], []
    led = _load_ledger_mod()
    note = getattr(led, "check_note", None) if led is not None else None
    cache = led.read_checks_cache(ROOT) if note else {}
    for x in les:
        why = note(ROOT, x, cache) if note else ""
        if not enforced and led is not None and not why and led.is_hook_enforced({"enforced_by": x.get("check")}):
            quiet.append(x["id"])
            continue
        out.append("- **%s** %s%s: %s%s" % (x["id"], x["title"], (" (files %s)" % ", ".join(x["files"])) if x["files"] else "",
                                            x["text"].replace("\n", " "), why))
    if quiet:
        out.append("*(+ %d lessons a check enforces (%s): not repeated here; `%s` prints them)*"
                   % (len(quiet), ", ".join(quiet), lessons_enforced_cmd(role)))
    return out or ["- (none tagged for this role)"]


# ---------------------------------------------------------------- M8: replacing and forgetting in memory
# measured: 2026-12-04, the memory's oldest commit is 2026-12-01 and the repo's 2026-11-26 (git): no entry is 90 days
# old, so this has fired 0 times; an entry with a check is judged by its check (M7), this lists only the unchecked
# ones
MEMORY_REVIEW_DAYS = 90
MEMORY_REVIEW_POST = "q-memory-to-review"


def _memory_review_days():
    mem = (_kit_config().get("kit") or {}).get("memory") or {}
    try:
        return int(mem.get("review_days", MEMORY_REVIEW_DAYS))
    except (TypeError, ValueError):
        return MEMORY_REVIEW_DAYS


def _lesson_file(lid):
    """(path, lines, start, end) of the file holding lesson `lid`'s section, or None."""
    for p in _kit_lessons_paths():
        try:
            with open(p, encoding="utf-8") as fh:
                lines = fh.read().split("\n")
        except OSError:
            continue
        for i, line in enumerate(lines):
            m = LESSON_HEAD.match(line)
            if m and m.group(1) == lid:
                j = next((k for k in range(i + 1, len(lines)) if LESSON_HEAD.match(lines[k])), len(lines))
                return p, lines, i, j
    return None


def _write_lines(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def _set_lesson_key(lid, key, value):
    """Put `key: value` among lesson `lid`'s meta lines (replacing one there). False: no file of the memory holds it."""
    hit = _lesson_file(lid)
    if not hit:
        return False
    p, lines, i, j = hit
    k = i + 1
    while k < j and re.match(r"^(roles|files|from|where|replaces|replaced_by|confirmed)\s*:", lines[k].strip(), re.I):
        if lines[k].strip().lower().startswith(key + ":"):
            lines[k] = "%s: %s" % (key, value)
            _write_lines(p, lines)
            return True
        k += 1
    lines.insert(k, "%s: %s" % (key, value))
    _write_lines(p, lines)
    return True


def memory_replace(winner, loser):
    """`winner` stays, `loser` leaves the memory for the archive with `replaced_by: winner` (a lesson or a ledger entry
    either side). A lesson leaves its file (the installed .kit/lessons.md keeps its text but `all_lessons` skips it)."""
    if not winner or not loser or winner == loser:
        return {"error": "replace needs two different ids: the one that wins, then the one that goes"}
    led, mdir = _load_ledger_mod(), _resolve_memory_dir()
    ledger_ids = {e["id"] for e in led.load_entries(mdir)} if led else set()
    lessons = {x["id"] for x in all_lessons()}
    if winner not in ledger_ids | lessons:
        return {"error": "%s: no live lesson or ledger entry has that id" % winner}
    if loser in ledger_ids and winner in ledger_ids:
        return led.replace(mdir, winner, loser)
    if loser in ledger_ids:                                          # a lesson wins over a ledger row
        entries = led.load_entries(mdir)
        led._retire(mdir, entries, loser, winner)
        led.save_entries(mdir, entries)
    elif loser in lessons:
        hit = _lesson_file(loser)
        if not hit:
            return {"error": "%s: its file was not found" % loser}
        p, lines, i, j = hit
        section = [l for l in lines[i:j]]
        while section and not section[-1].strip():
            section.pop()
        section.insert(1, "replaced_by: %s" % winner)
        installed = os.path.normpath(p) == os.path.normpath(os.path.join(ROOT, ".kit", "lessons.md")) and not _is_kit_source_repo(ROOT)
        rest = lines[:i] + lines[j:]
        if not installed and not any(l.strip() for l in rest) and \
                os.path.realpath(p).startswith(os.path.realpath(_resolve_memory_dir()) + os.sep):
            os.remove(p)                                             # a memory file that held only it
        elif not installed:                                          # the kit's update would put it back: the archive hides it
            _write_lines(p, rest)
        arch = _lessons_archive()
        os.makedirs(os.path.dirname(arch), exist_ok=True)
        old = open(arch, encoding="utf-8").read().rstrip("\n") if os.path.isfile(arch) else \
            "# Lessons archive (replaced, each with its successor)"
        with open(arch, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(old + "\n\n" + "\n".join(section) + "\n")
    else:
        return {"error": "%s: no live lesson or ledger entry has that id" % loser}
    if winner in lessons:
        _set_lesson_key(winner, "replaces", loser)
    else:
        entries = led.load_entries(mdir)
        for e in entries:
            if e["id"] == winner:
                e["replaces"] = loser
        led.save_entries(mdir, entries)
    return {"ok": True, "kept": winner, "archived": loser}


def _blame_dates(path):
    """{line number: commit date (YYYY-MM-DD)} for a file, from one `git blame`; {} outside git."""
    r = subprocess.run(["git", "-C", ROOT, "blame", "--line-porcelain", "--", os.path.relpath(path, ROOT)],
                       capture_output=True, text=True)
    out, n, when = {}, 0, ""
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        m = re.match(r"^[0-9a-f]{40} \d+ (\d+)", line)
        if m:
            n = int(m.group(1))
        elif line.startswith("committer-time "):
            when = datetime.fromtimestamp(int(line.split()[1]), tz=timezone.utc).strftime("%Y-%m-%d")
        elif line.startswith("\t"):
            out[n] = when
    return out


def memory_items():
    """Every live entry of the memory, lessons and ledger rows alike, as {id, text, files, theme, source, confirmed}:
    `confirmed` is its `confirmed:` date, else the date its `from:` names, else the day git last touched its heading."""
    out, blames = [], {}
    for x in all_lessons():
        when = x.get("confirmed") or (x["from"] if re.search(r"\d{4}-\d{2}-\d{2}", x.get("from") or "") else "")
        if not when:
            p = os.path.join(ROOT, x["source"])
            if p not in blames:
                blames[p] = _blame_dates(p)
            when = blames[p].get(x.get("line") or 0, "")
            if not when and os.path.isfile(p):                       # not committed yet: the day the file was written
                when = datetime.fromtimestamp(os.path.getmtime(p), tz=timezone.utc).strftime("%Y-%m-%d")
        out.append({"id": x["id"], "text": "%s. %s" % (x["title"], x["text"]), "files": x["files"], "theme": "",
                    "source": x["source"], "confirmed": when, "kind": "lesson"})
    led = _load_ledger_mod()
    if led:
        out += [dict(i, kind="ledger", source=os.path.relpath(i["source"], ROOT) if i["source"] else "")
                for i in led.entry_items(led.load_entries(_resolve_memory_dir(), kit_root=ROOT))]
    return out


def _guide_paths():
    """The guides and memory files that may say what ranks first: CLAUDE.md, AGENTS.md and the other top-level .md,
    docs/ (not the prompts), the kit's own guides (kit/ in the kit's repo, .kit/ in a project), the memory's .md."""
    ps = glob.glob(os.path.join(ROOT, "*.md"))
    ps += [p for p in glob.glob(os.path.join(ROOT, "docs", "**", "*.md"), recursive=True)
           if os.sep + "prompts" + os.sep not in p and os.sep + "posts" + os.sep not in p]
    kit_dir = os.path.join(ROOT, "kit") if _is_kit_source_repo(ROOT) else os.path.join(ROOT, ".kit")
    ps += glob.glob(os.path.join(kit_dir, "*.md")) + glob.glob(os.path.join(kit_dir, "skills", "**", "*.md"), recursive=True)
    mdir = _resolve_memory_dir()
    ps += [p for p in glob.glob(os.path.join(mdir, "**", "*.md"), recursive=True) if os.sep + "archive" + os.sep not in p]
    return sorted(set(ps))


def memory_conflicts():
    """What the memory says twice in disagreement: [{kind, ids|where, why, ask}] (M8). `contradiction`: two live entries
    on the same subject, opposite verbs or one setting with two values; `still-live`: an entry another names in
    `replaces:`; `authority`: two docs each ranking first; `repeat`: one authority claimed in several files."""
    led = _load_ledger_mod()
    if not led:
        return []
    items = memory_items()
    out = []
    live = {i["id"] for i in items}
    for x in all_lessons():
        if x.get("replaces") and x["replaces"] in live:
            out.append({"kind": "still-live", "ids": [x["id"], x["replaces"]],
                        "why": "%s replaces %s, which is still live" % (x["id"], x["replaces"]),
                        "ask": "python3 -I .kit/kit.py lessons replace %s %s" % (x["id"], x["replaces"])})
    for c in led.contradictions(items):
        out.append({"kind": "contradiction", "ids": [c["a"], c["b"]], "why": c["why"],
                    "where": [c["a_source"], c["b_source"]],
                    "ask": "which one wins? `python3 -I .kit/kit.py lessons replace %s %s` (%s wins) or `... replace %s %s`"
                           % (c["a"], c["b"], c["a"], c["b"], c["a"])})
    for c in led.authority_conflicts(led.authority_claims(_guide_paths(), root=ROOT)):
        out.append({"kind": "authority" if c["kind"] == "conflict" else "repeat", "where": c["where"], "why": c["why"],
                    "ask": "which one ranks first? Keep that claim in one file, the others point to it"})
    return out


def memory_stale(days=None):
    days = _memory_review_days() if days is None else int(days)
    led = _load_ledger_mod()
    return days, (led.stale(memory_items(), days) if led else [])


def memory_keep(eid):
    """`eid` still holds: a lesson gets `confirmed: <today>`, a ledger row `confirmed_at`."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if any(x["id"] == eid for x in all_lessons()):
        return {"ok": True, "entry": eid, "confirmed": today} if _set_lesson_key(eid, "confirmed", today) else \
            {"error": "%s: its file was not found" % eid}
    led = _load_ledger_mod()
    return led.keep(_resolve_memory_dir(), eid) if led else {"error": "ledger.py not found"}


def memory_review_post(days=None, db_path=None):
    """The entries nobody confirmed for more than `days` days, as one question post on the board (kept, not doubled:
    an open one is updated). Nothing is deleted: the default is to keep them."""
    days, old = memory_stale(days)
    if not old:
        return {"ok": True, "post": None, "count": 0, "days": days}
    body = ("%d memory entries nobody confirmed for more than %d days (kit config `kit.memory.review_days`). Nothing "
            "leaves the memory unless you say so.\n\n" % (len(old), days)) + "\n".join(
        "- **%s** (%s, %s): %s. Still true: `python3 -I .kit/kit.py lessons keep %s`; replaced: `python3 -I .kit/kit.py "
        "lessons replace <new> %s`" % (i["id"], i["source"] or i["kind"], ("%d days" % i["age"]) if i["age"] is not None
                                        else "never dated", _short(i["text"], 110), i["id"], i["id"]) for i in old)
    title = "Memory to review: %d entries unconfirmed for %d+ days" % (len(old), days)
    cur = _all_posts(db_path).get(MEMORY_REVIEW_POST)
    if cur and str(cur.get("status") or "open") == "open":
        ok = _board_write("update", "posts", MEMORY_REVIEW_POST, {"title": title, "body": body, "updated_at": _now_z()})
        return {"ok": ok, "post": MEMORY_REVIEW_POST, "count": len(old), "days": days, "updated": True}
    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")
    g = _post_gate()
    doc = {"title": title, "body": body, "kind": "question", "column": "question", "options": ["Keep them all", "Review each"],
           "default_option": "Keep them all", "deadline": deadline, "status": "open", "priority": 2, "train": "memory",
           "from": "orchestrator", "created_at": _now_z(), "needs": "direction"}
    err = g.check_post("q", doc, None, _kit_config())[2] if g else None
    if err:
        return {"error": err}
    ok = _board_write("set", "posts", MEMORY_REVIEW_POST, doc)
    return {"ok": ok, "post": MEMORY_REVIEW_POST, "count": len(old), "days": days} if ok else \
        {"error": "the board did not take it (is the board server running?)"}


def memory_check_text(days=None):
    """`kit.py lessons check`'s report: refused lessons, then what disagrees (each with the question it asks), then the
    count of entries waiting for a review."""
    out = ["REFUSED: " + e for e in lessons_check()]
    for c in memory_conflicts():
        label = {"contradiction": "CONTRADICTS", "still-live": "STILL LIVE", "authority": "AUTHORITY", "repeat": "SAID TWICE"}[c["kind"]]
        out.append("%s: %s. %s" % (label, c["why"], c["ask"][:1].upper() + c["ask"][1:]))
    days, old = memory_stale(days)
    if old:
        out.append("REVIEW: %d entries unconfirmed for more than %d days (%s): `python3 -I .kit/kit.py lessons review --post` "
                   "lists them on the board" % (len(old), days, ", ".join(i["id"] for i in old[:8]) + (", ..." if len(old) > 8 else "")))
    return out


def _changed_files(root=ROOT, base=None):
    """The files this branch changes against the trunk (committed and not)."""
    files = set()
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    for ref in ([base] if base else []) + ["origin/" + trunk, trunk, "origin/main", "origin/master", "main"]:
        r = subprocess.run(["git", "-C", root, "merge-base", "HEAD", ref], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            d = subprocess.run(["git", "-C", root, "diff", "--name-only", r.stdout.strip()], capture_output=True, text=True)
            files.update(x for x in d.stdout.splitlines() if x)
            break
    st = subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True).stdout
    files.update(l[3:].split(" -> ")[-1] for l in st.splitlines() if len(l) > 3)
    return sorted(files)


def real_project_areas(root=ROOT, base=None):
    """Which of compact, install, resume, hooks, artifact this branch's change touches: by file (install.py,
    kit/hooks/, kit_artifact_sync.py...) and by the functions its diff of scripts/kit.py changes."""
    hit = set()
    files = _changed_files(root, base)
    for f in files:
        fl = f.lower()
        if fl.startswith("tests/") or fl.startswith("docs/"):
            continue
        for a in REAL_PROJECT_AREAS:
            if a in fl:
                hit.add(a)
    if any(f.endswith("kit.py") for f in files):
        r = subprocess.run(["git", "-C", root, "diff", "-U0", "origin/main", "--", "scripts/kit.py", ".kit/kit.py"],
                           capture_output=True, text=True)
        for m in re.finditer(r"^@@[^@]*@@\s*def\s+(\w+)|^[+-]\s*def\s+(\w+)", r.stdout, re.M):
            name = (m.group(1) or m.group(2) or "").lower()
            for a in REAL_PROJECT_AREAS:
                if a in name:
                    hit.add(a)
    return sorted(hit)


def check_real_project(p, root=ROOT):
    """A post whose change touches compact, install, resume, hooks or artifact names a dry run on a real project:
    `real_project: {project, command, output}` (or a list of them), the command run in a clone of that project and
    what it printed. Who runs it comes from PLATFORM_RULES['real_project_run']."""
    areas = real_project_areas(root)
    if not areas:
        return []
    rp = p.get("real_project")
    rows = rp if isinstance(rp, list) else [rp] if rp else []
    good = [r for r in rows if isinstance(r, dict) and str(r.get("project") or "").strip()
            and str(r.get("command") or "").strip() and str(r.get("output") or "").strip()]
    if good:
        return []
    cons = ", ".join(c.get("github") or c.get("name") for c in consumers()) or "a project that uses the kit"
    who = _rule("real_project_run")
    if who == "orchestrator":
        return ["real_project: your change touches %s; the run on a real project (%s) is pending: the orchestrator runs it "
                "from its session (it holds both repos) and writes {\"project\", \"command\", \"output\"} in the post's "
                "real_project; a part never attaches a repo (CL38)" % (", ".join(areas), cons)]
    if who == "part":
        return ["real_project: your change touches %s; run the changed command on %s in a scratch local clone or read-only "
                "(never push) and write {\"project\", \"command\", \"output\"} in the post's real_project "
                "(`python3 -I .kit/board_cli.py update posts <post> --data '{\"real_project\": ...}'`) before Done"
                % (", ".join(areas), cons)]
    return ["real_project: your change touches %s; the dry run on a real project (%s) is pending: run it in a local clone "
            "(never push) and write {\"project\", \"command\", \"output\"} in the post's real_project"
            % (", ".join(areas), cons)]


def consumers(extra=None):
    """The projects a kit step is tested on (config kit.consumers: [{name, github, check}]), plus `extra` (the project
    that launched it)."""
    k = _kit_config().get("kit") or {}
    out, seen = [], set()
    for c in list(k.get("consumers") or []) + list(extra or []):
        if isinstance(c, str):
            c = {"github": c}
        if not isinstance(c, dict):
            continue
        gh = str(c.get("github") or "").replace("https://github.com/", "").strip("/")
        key = (gh or str(c.get("name") or "")).lower()
        if key and key not in seen:
            seen.add(key)
            out.append(dict(c, github=gh, name=str(c.get("name") or gh.split("/")[-1])))
    return out


def _my_post(posts, post=None):
    """A part's own post: named, else KIT_POST, else the one whose branch is this branch (or whose part this branch
    names)."""
    if post:
        return post if post in posts else None
    mine, _ = _own_step()                       # CL50: the worktree's recorded step first; KIT_POST only when it agrees
    if mine in posts:
        return mine
    br = _git_run("branch", "--show-current").stdout.strip().lower()
    if not br:
        return None
    hits = [pid for pid, p in posts.items() if isinstance(p, dict) and str(p.get("branch") or "").lower() == br]
    if not hits:
        hits = [pid for pid, p in posts.items() if isinstance(p, dict) and not pid.startswith("_") and (
            pid.lower() in br or (p.get("part") and re.search(r"(^|[-/_])%s($|[-/_])" % re.escape(_slug(str(p["part"]), 24)), br)))]
    return hits[0] if len(hits) == 1 else None


def _acceptance(rel, post=None):
    """The acceptance lines of a step's task (`Acceptance:` or `bars`), for its review: from its post (CL54), else its prompt."""
    text = str((post or {}).get("task") or "").strip()
    if not text:
        try:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            return []
    task = text.split("## How you work")[0]
    out = [l.strip() for l in task.splitlines() if re.match(r"^\s*(acceptance|bars?|must)\b", l.strip(), re.I)]
    return out


def _test_command():
    k = _kit_config().get("kit") or {}
    if k.get("test_command"):
        return str(k["test_command"])
    for c in ("scripts/run_all_tests.py",):
        if os.path.isfile(os.path.join(ROOT, c)):
            return "python3 -I .kit/device.py run --kind tests -- python3 %s" % c
    return "(none set: kit.test_command in .kit/config.json; the project's AGENTS.md names its tests)"


def _launch_workflow():
    """The orchestrator's launch workflow for its platform (read from PLATFORM_RULES), attached-board steps included."""
    pl = _platform()
    lmode = _rule("launcher", pl)
    tlist = _rule("task_list", pl)
    art = _rule("artifact_steps", pl)
    cards_mode = _rule("cards", pl)
    alone = lmode == "self"
    head = {"create_session": "web: Claude Code on the web", "claude_bg": "claude", "invoke_subagent": "agy"}.get(
        lmode, "%s: no session can be started here" % pl)
    lines = ["## How you launch (%s)" % head]
    lines.append("1. Plan: %s`python3 -I .kit/kit.py step new --train T --part P --title ... --task-file F`: the task is written once, "
                 "on the post; its prompt is generated from the post at launch and committed (CL54): to change a task, edit the post only."
                 % ("TaskCreate {train, part} (the hook writes the post) or " if tlist == "claude_tasks" else ""))
    if lmode == "create_session":
        lines.append("2. `python3 -I .kit/kit.py launch <post>`: it marks the post and prints the `create_session` call "
                     "(claude-code-remote); make it, then `python3 -I .kit/kit.py launch <post> --session-id <its id>`.")
    elif alone:
        lines.append("2. You do the step yourself, from its prompt, on a branch of its own.")
    elif lmode == "invoke_subagent":
        lines.append("2. `python3 -I .kit/kit.py launch <post>`: it generates the prompt from the post, checks the device cap "
                     "(past it the step waits planned), prepares or adopts the branch, marks the post (`runner: \"agy\"`), "
                     "and prints the `invoke_subagent` call to make.")
    else:
        lines.append("2. `python3 -I .kit/kit.py launch <post>`: it marks the post and starts `claude --bg` in a worktree "
                     "(the device cap refuses past it: the step waits planned).")
    if _attaches_repos():
        real_note = (" The session never attaches a repo (CL38): the real-project run on the projects it tests on is yours."
                     if _rule("real_project_run", pl) == "orchestrator" else "")
        lines.append("3. A step on an attached board (another repo's train, e.g. the kit's `cli`): the same command from here. "
                 "launch finds the post on that board and runs the launch in that repo's clone next to this one (missing: it "
                 "says the `git clone`); that clone starts no seeded board and never auto-pushes a board-mirror. A public board is "
                 "cloned read-only, nothing to attach: when its push is refused, the create_session call launch prints carries the "
                 "prompt's text (CL40)." + real_note)
    if art and (_attaches_repos() or attached_board()):
        lines.append("4. With an Artifact board (yours or an attached one), make the ArtifactData update launch prints (the post's own pinned write, CL91).")
    if cards_mode == "agent":
        lines.append("5. Cards (`_dashboard`, `_trains`): rebuild with the `kit-cards` agent at each launch and Done.")
    else:
        lines.append("5. Cards (`_dashboard`, `_trains`): the local board server rebuilds them on each write (`python3 -I .kit/kit.py cards` checks them and lists sessions to archive).")
    lines.append("6. Done%s: `kit.py done <post>` must say OK%s; then %s: %s."
                 % ("" if alone else " comes as a message",
                    " (a change to compact, install, resume, hooks or artifact needs its real-project dry run)" if _attaches_repos() else "",
                    "TaskUpdate completed" if tlist == "claude_tasks" else "`python3 -I .kit/kit.py step complete <post>`",
                    "its review's prompt is written (`.kit/run`), and nothing else here can run it" if alone else "its review starts by itself"))
    return lines[:1] + [re.sub(r"^\d+\.", "%d." % n, x) for n, x in enumerate(lines[1:], 1)]


def principles_for(role, train=None):
    """The hook point a principles file plugs into (CL32; its format and flow are CL34's): lines of
    <memory>/principles.md whose `scope:` is all, this role, or this train. No file: nothing."""
    p = os.path.join(_resolve_memory_dir(), "principles.md")
    try:
        with open(p, encoding="utf-8") as fh:
            lines = [l.rstrip() for l in fh if l.strip().startswith(("-", "*"))]
    except OSError:
        return []
    out = []
    for l in lines:
        m = re.search(r"scope:\s*([\w ,.-]+)", l, re.I)
        scopes = {x.strip().lower() for x in re.split(r"[,\s]+", m.group(1)) if x.strip()} if m else {"all"}
        if scopes & {"all", role, str(train or "").lower()} - {""}:
            out.append(l)
    return out


def _map_flow(rest):
    """kit.py map flow <thing|file|route> [--to T] [--depth N] [--json]: kit_map.flow_main, at this project."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    try:
        import kit_map  # noqa: E402
    except ImportError:
        print("STOP: kit_map.py is not next to kit.py (%s): `python3 -I install.py . --update`" % here)
        return 2
    if "--root" not in rest:
        rest = list(rest) + ["--root", ROOT]
    return kit_map.flow_main(rest)


def _map_cmd(a):
    """kit.py map: scripts/kit_map.py (the kit's repo) or .kit/kit_map.py (an installed kit), next to this file."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    try:
        import kit_map  # noqa: E402
    except ImportError:
        print("STOP: kit_map.py is not next to kit.py (%s): `python3 -I install.py . --update`" % here)
        return 2
    argv = ["--root", a.root or ROOT]
    for flag, val in (("--out", a.out), ("--config", a.map_config), ("--home", getattr(a, "home", None)),
                      ("--memory-dir", getattr(a, "memory_dir", None)), ("--add-external", getattr(a, "add_external", None)),
                      ("--confirm", getattr(a, "confirm", None)), ("--date", getattr(a, "date", None))):
        if val:
            argv += [flag, val]
    for flag, attr in (("--check", "check"), ("--check-external", "check_external"), ("--no-network", "no_network"),
                       ("--write-workflow", "write_workflow"), ("--no-generators", "no_generators")):
        if getattr(a, attr, False):
            argv.append(flag)
    argv += ["--steps", str(a.steps)] if getattr(a, "steps", 0) else []
    argv += ["--build"] if getattr(a, "build", False) else []
    return kit_map.main(argv + list(getattr(a, "domains", None) or []))


def scan_fix_commits(since=None, root=ROOT):
    """M10: the commits that say which kind of bug they fix (`Fix-kind: <kind>` in the message) go into the ledger, once
    each; {ok, recorded, unnamed}: `unnamed` the commits that say they fix a bug without naming its kind. `since`: a ref
    (default: this branch's own commits, from where it left the trunk)."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "commit_fixes"):
        return {"error": "ledger.py has no fix kinds (an old copy)"}
    base = since
    if not base:
        trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
        for ref in ("origin/" + trunk, trunk):
            r = subprocess.run(["git", "-C", root, "merge-base", "HEAD", ref], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                base = r.stdout.strip()
                break
    if not base:
        return {"ok": True, "recorded": [], "unnamed": [], "why": "no trunk to start from: --since <ref>"}
    r = subprocess.run(["git", "-C", root, "log", "--format=%H%x1f%B%x1e", "%s..HEAD" % base], capture_output=True, text=True)
    if r.returncode != 0:
        return {"error": "git log %s..HEAD: %s" % (base, (r.stderr or "").strip()[:200])}
    named, unnamed = led.commit_fixes(r.stdout)
    rec = []
    for sha, kind, subject in named:
        res = led.record_fix(_resolve_memory_dir(), kind, subject, "commit " + sha[:9])
        if res.get("error"):
            return res
        if not res.get("existing"):
            rec.append(res["entry"]["id"])
    return {"ok": True, "recorded": rec, "unnamed": [{"commit": sha[:9], "subject": subj[:100]} for sha, subj in unnamed]}


def record_step_fix(p, pid):
    """M10: `done` for a step that fixes a bug: its post's `fixes` (`<kind>: <what was broken>`) is one fix of that
    kind in the ledger. [] or the errors."""
    v = str(p.get("fixes") or "").strip()
    if not v or v.lower() in ("none", "no", "-", "(none)"):
        return []
    kind, _, what = v.partition(":")
    if not what.strip():
        return ["fixes: `<kind>: <what was broken>` (the kind a short theme: platform leak, silent error, two copies out of sync)"]
    res = _led_call("record_fix", _resolve_memory_dir(), kind, what.strip(), pid)
    return [res["error"]] if isinstance(res, dict) and res.get("error") else []


def decision_breaks(files, root=ROOT):
    """M10: the owner's decisions over the files this branch changes whose check fails now: done refuses the step."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "decisions_for_files"):
        return []
    out = []
    for d in led.decisions_for_files(_resolve_memory_dir(), files, kit_root=root):
        if not d["check"]:
            continue
        r = led.check_entry(root, d, run=True)
        if r["status"] == "fail":
            out.append("the owner's decision %s (%s) does not hold with this branch: %s. Make it hold, or ask him (`kit.py ask`) before changing it"
                       % (d["id"], d["summary"][:120], r["why"][:200]))
    return out


class _DesignSteps(dict):
    """The board's steps as `ledger.theme_state` reads them, {post: {complete, active_at, branch}}, the git part (the
    last commit on the step's branch) read only for the posts a design names."""
    def __init__(self, posts, root=ROOT):
        super().__init__()
        self._posts, self._root = posts or {}, root

    def get(self, pid, default=None):
        pid = str(pid or "").strip()
        if pid in self:
            return dict.get(self, pid)
        p = self._posts.get(pid)
        if not isinstance(p, dict):
            return default
        pr = p.get("proof") if isinstance(p.get("proof"), dict) else {}
        branch = str(p.get("work_branch") or p.get("branch") or pr.get("branch") or "").strip()
        status = str(p.get("status") or "").strip().lower()
        done = bool(p.get("landed")) or any(status.startswith(x) for x in ("complete", "done", "closed", "landed", "answered"))
        cp = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
        times = [str(cp.get("at") or ""), str(p.get("started_at") or ""), str(p.get("created_at") or "")]
        if branch and branch not in ("main", "master"):
            for ref in ("origin/" + branch, "wip/" + branch, "origin/wip/" + branch, branch):
                r = _git(self._root, "log", "-1", "--format=%cI", ref, text=True)
                if r.returncode == 0 and r.stdout.strip():
                    times.append(_commit_iso(r.stdout.strip()))
        st = {"complete": done, "active_at": max([t for t in times if t] or [""]), "branch": branch}
        self[pid] = st
        return st


def _commit_iso(v):
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return ""


def design_steps(db_path=None):
    """EM1: the board's steps for the design gate (an empty board: no step is known, so only a design under 24 h is
    pending)."""
    try:
        return _DesignSteps(_all_posts(db_path))
    except Exception:  # noqa: BLE001 - no board here: every design step reads as missing
        return _DesignSteps({})


def design_check_command(spec):
    """The command `ledger design` proves under a break: the ledger's own run-check of `spec`, from the copy's root."""
    led_file = next((p for p in (os.path.join(ROOT, ".kit", "ledger.py"), os.path.join(ROOT, "kit", "ledger.py"),
                                 os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "ledger.py"))
                     if os.path.isfile(p)), "kit/ledger.py")
    import shlex
    return " ".join(shlex.quote(x) for x in (sys.executable, "-I", "-B", led_file, "run-check", spec))


# signal: the call's own exit decides; the timeout only stops a call that hangs; a design's check is one test or less,
# and a suite is stopped at 600 s
def prove_design_check(spec, breaks, branch="", root=ROOT, timeout=900):
    """EM1: (proof, errors) of a design's check: it exists on main or the step's branch (and a test is one the suites
    run), passes there, and fails once `breaks` is applied, in a throwaway copy (done's machinery). proof: '<sha> <ref>'."""
    led = _load_ledger_mod()
    why = led.check_error(spec)
    if why or not led.check_specs(spec):
        return "", [why or "--check names no check: test:<file>[::Class.test], hook:<name>, code:<file>#<text>, refusal:<file>#<text>"]
    if not _as_command(breaks):
        return "", ["--breaks: a command that breaks what the check guards (a manual break proves nothing to a gate)"]
    ref, why = led.where_check(root, spec, branch)
    if ref is None:
        return "", ["--check %s: %s" % (spec, why)]
    err, notes = prove_check({"check": design_check_command(spec), "breaks": breaks}, root=root, timeout=timeout, ref=ref or None)
    if err:
        return "", err
    sha = ""
    if ref:
        r = _git(root, "rev-parse", ref, text=True)
        sha = r.stdout.strip() if r.returncode == 0 else ""
    return ("%s %s" % (sha[:12], ref)).strip() if ref else "worktree", []


def plan_design(theme, post="", train="", db_path=None, check="", breaks="", now=None, root=None):
    """M10/EM1: the step for a kind fixed three times (or a rule he said twice). With `check` and `breaks`: the check is
    proved (on main or the step's branch, run by the suites, failing under the break) and the theme is enforced. With
    none: a pending design, accepted only onto a live step (D6: never a new one, `train` is refused); it stops covering the theme 24 h
    on if the step stalls or completes with no check. Bookkeeping never satisfies a gate (the owner, 2026-12-02)."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "theme_state"):
        return {"error": "ledger.py has no theme states (an old copy)"}
    mdir, th = _resolve_memory_dir(), led.kind_key(theme)
    if not th:
        return {"error": "design needs the kind: `kit.py ledger design \"<kind>\" --post <step>`"}
    if not post:
        return {"error": "REFUSED (D6): a problem goes back to the step with the most information about it, never to a new "
                         "step: `kit.py ledger design \"%s\" --post <the step whose work it is, or the one that found it>`" % th}
    made = None
    steps = design_steps(db_path)
    st = steps.get(post) or {}
    proof = ""
    if check or breaks:
        if not (check and breaks):
            return {"error": "design: --check and --breaks go together (the check must be seen failing under the break)"}
        proof, err = prove_design_check(check, breaks, branch=st.get("branch", ""), root=root or ROOT)
        if err:
            return {"error": "design NOT recorded: %s" % "; ".join(err)}
    elif not made:
        import time as _time
        phase = led.step_phase(st or None, _time.time() if now is None else now)
        if phase != "live":
            return {"error": ("design NOT recorded: step %s is %s, and no check is named. A design with no check onto it is "
                              "bookkeeping (EM1): name the check that fails under a break (--check ... --breaks ...), or a "
                              "live step that will write it" % (post, phase))}
    res = led.mark_designed(mdir, th, post, check=check if proof else "", breaks=breaks if proof else "", proved=proof)
    if made:
        res["step"] = made
    if res.get("ok"):
        res["state"] = "enforced" if proof else "pending: not handled until its check is recorded; %d h after, a stalled or complete step with no check reopens it" % led.DESIGN_GRACE_H
    return res


def route_steps(db_path=None, posts=None):
    """EM3: the board's steps as the routing reads them: {post: {complete, active_at, branch, title, task, part}}."""
    posts = _all_posts(db_path) if posts is None else posts
    ds = _DesignSteps(posts)
    out = {}
    for pid, p in (posts or {}).items():
        if str(pid).startswith("_") or not isinstance(p, dict) or p.get("removed") or not p.get("part") or not p.get("train"):
            continue                       # a step is a train's: a question, a demo or a card owns no code
        st = dict(ds.get(pid) or {})
        st.update(title=str(p.get("title") or ""), task=str(p.get("task") or ""), part=str(p.get("part") or ""))
        out[pid] = st
    return out


ROUTE_AGENT_LINE = ("ROUTE: %s. Route the memory now: Agent tool, subagent_type \"kit-route\", prompt \"route the memory\" "
                    "(it runs `kit.py ledger route --apply` and reports one line); never route it yourself.")


def memory_route(apply=False, db_path=None, now=None, steps=None, force=False):
    """EM3 layer 2 (`kit.py ledger route [--apply] [--force]`): the routing the counter asks for. Not due: says why and
    does nothing. With --apply: each `route` theme becomes a pending design on its live step (EM1: the check is still
    required) and a piece on that step's post; a `propose` is left for the kit-route agent to plan as one step (never
    one per entry); the log row marks the counted entries routed. -> {due, themes, applied?, pieces?, error?}."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "route_plan"):
        return {"error": "ledger.py has no routing (an old copy)"}
    mdir = _resolve_memory_dir()
    c = led.routing_counter(mdir, now=now)
    if not c["due"] and not force:
        return {"due": "", "themes": [], "line": "route: not due (%d new, 0 repeats, 0 owner rules since %s)"
                % (len(c["new"]), c["since"] or "the start")}
    if not c["due"]:
        c["due"] = "forced"
        c["new"] = list(c["new"])
    plan = led.route_plan(mdir, route_steps(db_path) if steps is None else steps, now=now, root=ROOT, counter=c)
    if not apply:
        return plan
    rec = led.mark_routed(mdir, plan, at=(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)) if now else None))
    pieces, sends = [], []
    for d in plan["themes"]:
        if d["action"] != "route":
            continue
        piece = ("Came back (%s): %s. Write the check that fails when it returns, then `kit.py ledger design \"%s\" --post %s "
                 "--check ... --breaks ...` (EM3 routed it here: %s)" % (", ".join(d["ids"][:6]), d["theme"], d["theme"],
                                                                         d["post"], d["why"]))
        try:
            made = subtask(d["post"], piece, "open", db_path=db_path)
        except Exception as e:  # noqa: BLE001
            made = {"error": str(e)}
        pieces.append({"post": d["post"], "theme": d["theme"], "error": made.get("error", "")})
        try:
            if not made.get("error") and artifact_here():
                sends.append("python3 -I .kit/kit.py artifact post %s" % d["post"])
        except Exception:  # noqa: BLE001
            pass
    plan.update(applied=rec.get("designed", {}), pieces=pieces)
    if sends:
        plan["send"] = sorted(set(sends))
    return plan


def route_line(plan):
    """The kit-route agent's whole report: one line."""
    if plan.get("error"):
        return "route: FAILED %s" % plan["error"]
    if not plan.get("due"):
        return plan.get("line") or "route: not due"
    parts = []
    for d in plan.get("themes") or []:
        if d["action"] == "route":
            parts.append("%s -> %s" % (d["theme"], d["post"]))
        elif d["action"] == "propose":
            parts.append("%s -> PROPOSE one step" % d["theme"])
        elif d["action"] in ("owned", "enforced"):
            parts.append("%s already %s (%s)" % (d["theme"], d["action"], d.get("post") or "-"))
    return "route (%s): %s" % (plan["due"], "; ".join(parts) or "nothing to route")


def observe_rule(led, mdir, summary, kind, a, now=None):
    """`kit.py ledger observe|decide` (DY1): an owner's rule with no check enters only with `--post <step>`, a step live
    on the board that will write its check; the same write records that design (`ledger design`'s pending state), so it
    reopens by itself if the step stalls or completes with no check."""
    post = str(getattr(a, "post", "") or "").strip()
    planned = ""
    if post and kind == "rule" and not led.check_specs(a.enforced_by):
        import time as _time
        phase = led.step_phase(design_steps(getattr(a, "db", None)).get(post) or None, _time.time() if now is None else now)
        if phase != "live":
            return {"error": "REFUSED: --post %s: that step is %s; a rule of the owner's is planned onto a live step "
                             "(D6), or enters with its check (--enforced-by ...)" % (post, phase)}
        planned = post
    res = led.observe(mdir, summary, quote=a.quote, source=a.source, scope=a.scope or "project", theme=a.theme,
                      kind=kind, enforced_by=a.enforced_by, because=a.because, rejected=a.rejected,
                      replaces=a.replaces, refines=a.refines, topic=a.topic, planned=planned)
    if planned and res.get("ok"):
        e = res["entry"]
        res["design"] = led.mark_designed(mdir, led._rule_theme(e), planned)
    return res


def _load_ledger_mod():
    for d in (os.path.join(ROOT, ".kit"), os.path.join(ROOT, "kit"),
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit")):
        p = os.path.join(d, "ledger.py")
        if os.path.isfile(p):
            if d not in sys.path:
                sys.path.insert(0, d)
            import ledger as _ledger  # noqa: E402
            return _ledger
    return None


def _not_his_yes(m, cid, db_path=None):
    """Why this comment is not the owner's yes to a principle (None: it is his, on the board's copy here)."""
    if not cid:
        return "confirm needs --by <id of the owner's comment or Like that says yes>"
    c = _load_board_docs(m, db_path=db_path)[1].get(cid)
    if not isinstance(c, dict):
        return "no comment %s on the board's copy here (an Artifact board: pull it first)" % cid
    if c.get("from") != answer_delay().owner:
        return "comment %s is from %r, not the owner" % (cid, c.get("from"))
    said = re.sub(r"^\s*answer\s*:\s*", "", str(c.get("answer") or c.get("text") or ""), flags=re.I).strip()
    if re.match(r"(?:leave them|no|not yet|don't|stop)\b", said, re.I):           # `ledger moves --ask` offers "Leave them"
        return "comment %s is his no: %r" % (cid, said[:60])
    return None


def _principle_lines(role, train=None, files=None):
    lines = []
    led = _load_ledger_mod()
    if led is not None:
        lines.extend(led.format_resume(_resolve_memory_dir(), role, train=train, files=files, kit_root=ROOT))
    pr = principles_for(role, train)
    if pr:
        lines += ["", "## Principles (scope: all, %s%s)" % (role, (", " + train) if train else "")] + pr
    return lines


# ---------------------------------------------------------------- one prompt: resume prints what this session needs
_MARK = re.compile(r"^<!--\s*(start|case)\s*:\s*(.+?)\s*-->\s*$", re.M)


def orchestrator_guide(platform=None):
    """The orchestrator's guide of this platform (PLATFORM_RULES['orchestrator_guide']), or None."""
    for rel in _rule("orchestrator_guide", platform):
        p = os.path.join(ROOT, ".kit", rel)
        if os.path.isfile(p):
            return p
    return None


def guide_parts(text):
    """(start [(situations, text)], cases [(id, title, text)]) of a guide: its blocks, each under its marker."""
    marks = list(_MARK.finditer(text))
    start, cases = [], []
    for k, mk in enumerate(marks):
        body = text[mk.end():marks[k + 1].start() if k + 1 < len(marks) else len(text)].strip("\n")
        if mk.group(1) == "start":
            start.append(([x.strip() for x in mk.group(2).split(",")], body))
        else:
            cid, _, title = mk.group(2).partition("|")
            cases.append((cid.strip(), title.strip(), body))
    return start, cases


def guide(case=None):
    p = orchestrator_guide()
    if not p:
        return "no orchestrator guide for this platform (%s): install.py --update\n" % _platform()
    with open(p, encoding="utf-8") as fh:
        _, cases = guide_parts(fh.read())
    hit = [c for c in cases if c[0] == str(case or "").strip().lower()]
    if hit:
        return "# %s\n%s\n" % (hit[0][1], hit[0][2])
    return "\n".join(["%s: %s" % (c, t) for c, t, _ in cases] or ["(this guide has no cases: read %s)" % os.path.relpath(p, ROOT)]) + "\n"


def situation(posts, comments, session=None, platform=None):
    """What this orchestrator session is: `first` (no welcome of this platform on the board), `takeover` (another session
    holds the board: a successor after a context limit, or the first here of a project running elsewhere), `same` (it
    started already and runs resume again; a compaction never makes one: the hooks hand over before it, kit_pre_compact.py). A platform has one first and any number of takeovers."""
    pl = platform or _platform()
    rt = _rule("welcome_runtime", pl)
    named = str((posts.get("_orchestrator") or {}).get("session_id") or "")
    # a board older than the welcome has none: the session it names says a session of this platform was here
    was_here = {"web": named.startswith(("session_", "cse_")), "cli": named.endswith("-orchestrator")}.get(pl, False)
    out = [] if was_here or any(re.match(r"welcome-%s-\d+$" % re.escape(rt), str(k)) for k in comments) else ["first"]
    if named and session and named == session:
        return out + ["same"]
    return out + (["takeover"] if named or not out else [])


def split_lines(posts):
    """Open steps the split check flags (written before it, or grown by comments since): split before launching more."""
    out = []
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("kept_whole") or p.get("removed"):
            continue
        if str(p.get("status") or "").lower() in _CLOSED or str(p.get("column") or "") == "done":
            continue
        why = split_check(p.get("subtasks"))
        if why:
            out.append("- `%s` (%s): %s" % (pid, p.get("part") or pid, why.replace("\n", "\n  ")))
    return ["", "## Steps that are several steps (split them: `kit.py step new` per group, then trim the step)"] + out if out else []


def start_lines(posts, comments, session=None):
    p = orchestrator_guide()
    if not p:
        return []
    with open(p, encoding="utf-8") as fh:
        start, cases = guide_parts(fh.read())
    if not start:
        return ["", "## Your start", "Read `%s` (this platform's guide has no sections)." % os.path.relpath(p, ROOT)]
    sit = situation(posts, comments, session)
    say = {"first": "the first session on this platform here", "takeover": "taking over from another session",
           "same": "you already started: only what always holds"}
    out = ["", "## Your start (%s)" % ", ".join(say[x] for x in sit)]
    out += [t for when, t in start if "always" in when or set(when) & set(sit)]
    if cases:
        out += ["", "## When a case comes up: `python3 -I .kit/kit.py guide <case>`"] + ["- %s: %s" % (c, t) for c, t, _ in cases]
    return out


def owner_lines(platform=None):
    """What the owner can do where he is (PLATFORM_RULES['owner_surface']), then the project's own (kit.owner_can, kit.owner_cannot)."""
    k = _kit_config().get("kit") or {}
    can, cannot, how = _rule("owner_surface", platform)
    can = list(can) + [str(x) for x in _as_list(k.get("owner_can"))]
    cannot = list(cannot) + [str(x) for x in _as_list(k.get("owner_cannot"))]
    out = ["", "## What the owner can do here", "- He can: " + "; ".join(can) + "."]
    if cannot:
        out.append("- He cannot: " + "; ".join(cannot) + ". Never ask him to.")
    return out + (["- " + how] if how else [])


def autonomy_lines():
    g = _post_gate()
    return ["", "## How much you decide alone (kit.autonomy)"] + g.autonomy_lines(_kit_config()) if g else []


def _board_answers():
    """The board server of this project answers (a part's worktree has no database of its own)."""
    try:
        return bool(_board_request(_resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "db/posts?limit=1", token=_resolve_board_token(None)))
    except Exception:
        return False


def git_copy_lines(m, db_path=None, root=None):
    """How far git's copy of the board is behind what is here: git is the record, the Artifact and the local server are
    two ways to use it. Nothing is fetched; it reads this clone. A board attached to another project's Artifact is
    that project's session to save (web_takeover.owns_board): nothing here."""
    root = root or ROOT
    a = attached_board()
    if a and a.get("prefix"):
        return []
    db = db_path or os.path.join(root, ".kit", "board_data", "board.db")
    if not os.path.isfile(db):
        if git(root, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + BRANCH).returncode == 0 and not _board_answers():
            return ["git copy: THIS CLONE HAS NO BOARD YET and git has one (origin/%s): everything above is empty because it was not "
                    "read. `python3 -I .kit/web_takeover.py` first (on the owner's computer: `./.kit/up`), then this command again; "
                    "answer nothing before" % BRANCH]
        return []
    if not os.path.isdir(os.path.join(m, "board")):
        return ["git copy: none in this clone (`python3 -I .kit/kit.py init`): what is written here is not in git yet"]
    out, here = [], {}
    conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
    try:
        for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
            here[(coll, did)] = json.loads(raw)
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    there = {(c, i): d for c in ("posts", "comments") for i, d in load_dir(os.path.join(m, "board"), c).items()}
    behind = sum(1 for k, d in here.items() if there.get(k) != d)
    if behind:
        out.append("git copy: %d document(s) here are not in git (last copy %s): `python3 -I .kit/kit.py keep`" % (
            behind, read_state(m).get("cursor") or "never"))
    n = _unpushed(m)
    if n:
        out.append("git copy: %d commit(s) of the board not on the remote: `python3 -I .kit/kit.py keep`" % n)
    return out


def _unpushed(m):
    """Commits of the mirror its remote does not have, by this clone's remote-tracking ref (written by each push). No
    ref: 0, not a guess (a clone that fetches only main keeps an old one, or none)."""
    r = git(m, "rev-list", "--count", "refs/remotes/origin/%s..HEAD" % BRANCH)
    return int(r.stdout.strip() or 0) if r.returncode == 0 else 0


def keep(m, db_path=None):
    """`kit.py keep`: the board here into git, committed and pushed, the same way the web's save does it (never for a
    board that is not this session's: web_takeover.owns_board). -> (text, ok)"""
    if not os.path.isfile(db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")):
        return "git copy: nothing to keep (no local copy of the board here)", True
    w = os.path.join(ROOT, ".kit", "web_takeover.py")
    if not os.path.isfile(w):
        return "git copy: NOT KEPT (.kit/web_takeover.py is missing: install.py --update)", False
    try:
        r = subprocess.run([sys.executable, "-I", w, "save"], capture_output=True, text=True, timeout=330, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as e:
        return "git copy: NOT KEPT (%s)" % e, False
    txt = (r.stdout + r.stderr).strip()
    return txt or "git copy: kept", r.returncode == 0


SUB_STATES = ("open", "doing", "done")


def task_pieces(text):
    """The pieces a task names itself: its lines numbered 1. 2. 3. (2 to 30, in order, not indented, not in a code block). Anything
    else is prose, and prose is never cut into pieces."""
    text = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", str(text or ""))
    rows = re.findall(r"(?m)^(\d{1,2})[.)][ \t]+(\S.*)$", text)
    if not 2 <= len(rows) <= 30 or [int(n) for n, _ in rows] != list(range(1, len(rows) + 1)):
        return []
    out = []
    for n, t in rows:
        line = t
        t = re.sub(r"\s+", " ", t.replace("**", "").replace("`", "")).strip()
        t = re.split(r"(?<=[^.\s]{3}[.:;])\s", t, maxsplit=1)[0].rstrip(" .:;") or t
        if len(t) > 100:
            t = t[:100].rsplit(" ", 1)[0] + "..."
        if any(t.lower() == x["title"].lower() for x in out):
            t = "%s (%s)" % (t, n)
        files = sorted(set(re.findall(r"(?<![\w/.-])(?:(?:[\w.-]+/)+[\w-][\w.-]*|[\w-][\w.-]+)\.[A-Za-z]\w{0,5}\b", re.sub(r"https?://\S+", "", line))))
        out.append(dict({"n": int(n), "title": t, "status": "open", "from": "task"}, **({"files": files[:6]} if files else {})))
    return out


def pieces_of(p):
    """A step's pieces, each with the number that names it (kept for good: a piece that goes never renumbers the others)."""
    rows = [dict(x) for x in _as_list(p.get("subtasks")) if isinstance(x, dict) and x.get("title")]
    used = {x["n"] for x in rows if isinstance(x.get("n"), int) and x["n"] > 0}
    for i, x in enumerate(rows):
        if not (isinstance(x.get("n"), int) and x["n"] > 0):
            # CL41: never a number a later piece already holds (an unnumbered row before a numbered one made two "1.")
            x["n"] = max([i] + [y["n"] for y in rows[:i]] + list(used)) + 1
            used.add(x["n"])
    return rows


def pieces_open(p):
    return [x for x in pieces_of(p) if x.get("status") not in ("done", "dropped")]


_PLAIN_WORDS = set("""that this with from what when where which while each every their there them they then than your have here
other about into over under only also just more most some such both does done make made must were will would could should after
before again once very much many like said says thing things time times part step post piece pieces run runs""".split())


def _words(t):
    return {w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
            for w in re.findall(r"[a-z]{4,}", str(t or "").lower())} - _PLAIN_WORDS


def pieces_unchecked(p):
    """A piece marked done that the post's own not_checked names (CL42: piece 3 asked for "another repository, another environment,
    network off", and not_checked listed exactly those while the piece was done). Errors: finish it, or drop it with the reason."""
    task = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", str(p.get("task") or ""))
    lines = {int(n): t for n, t in re.findall(r"(?m)^(\d{1,2})[.)][ \t]+(\S.*)$", task)}
    out = []
    for x in pieces_of(p):
        if x.get("status") != "done":
            continue
        mine = _words(lines.get(x["n"]) if x.get("from") == "task" and lines.get(x["n"]) else x.get("title"))
        for nc in _as_list(p.get("not_checked")):
            both = mine & _words(nc)
            if len(both) >= 3 and len(both) >= 0.4 * len(mine):
                out.append("piece %d is marked done, but not_checked says %r (both name: %s). Do it, or say it is not done: "
                           "`python3 -I .kit/kit.py sub %s %d --status drop --why \"...\"`" % (
                               x["n"], str(nc)[:90], ", ".join(sorted(both)[:5]), p.get("id") or "<post>", x["n"]))
                break
    return out


def subtask(pid, title, status="open", was="", db_path=None, why="", known=False):
    """`kit.py sub <post> "<piece>" | <number>... [--status open|doing|done|drop]`: the pieces of a step, lines on its post (no post,
    prompt, review or proof of their own). A piece is its number or its title: the same title again is the same line, whichever session
    writes it. One that the task names is dropped with a reason he can read. `known`: from a task list, whose own tasks are no new piece
    where the task has named them."""
    names = [title] if isinstance(title, str) else [str(x) for x in title]
    if not all(x.isdigit() for x in names):
        names = [re.sub(r"\s+", " ", " ".join(names)).strip()[:120]]
    if not all(names) or not names or status not in SUB_STATES + ("drop",):
        return {"error": "a piece has a number or a title, and a status: %s or drop" % ", ".join(SUB_STATES)}
    p = _get_post(pid, db_path=db_path)
    if not p:
        return {"error": "no post %s on the board" % pid}
    rows = pieces_of(p)
    same = lambda a, b: a.strip().lower() == b.strip().lower()  # noqa: E731
    for t in names:
        hit = next((x for x in rows if t.isdigit() and x["n"] == int(t)), None) or next(
            (x for x in rows if same(x["title"], was or t)), None) or next((x for x in rows if same(x["title"], t)), None)
        if t.isdigit() and not hit:
            return {"error": "%s has no piece %s: %s" % (pid, t, ", ".join(str(x["n"]) for x in rows) or "none")}
        fixed = bool(hit) and hit.get("from") == "task"
        if status == "drop":
            if fixed and not str(why or "").strip():
                return {"error": "piece %d is the task's: drop it with --why \"<why it is not needed>\" (he reads it)" % hit["n"]}
            if fixed:
                hit.update(status="dropped", why=re.sub(r"\s+", " ", why).strip()[:200])
            else:
                rows = [x for x in rows if x is not hit]
        elif hit:
            # a piece named again by a session that takes over is not undone by it; the task's words for a piece stay
            hit.update(title=hit["title"] if fixed or t.isdigit() else t, status=hit.get("status") if status == "open" else status)
        elif known and any(x.get("from") == "task" for x in rows):
            continue
        elif len(rows) >= 30:
            return {"error": "%s has 30 pieces: a step that needs more is several steps" % pid}
        else:
            rows.append({"n": max([x["n"] for x in rows] + [0]) + 1, "title": t, "status": status})
    beat = {"heartbeat": _now_z()} if status in ("doing", "done") else {}   # CL64: the part marks its own pieces
    if rows != _as_list(p.get("subtasks")) and not _board_write("update", "posts", pid, dict({"subtasks": rows}, **beat)):
        return {"error": "the board did not take it (is the board server running?)"}
    res = {"post": pid, "done": sum(x["status"] == "done" for x in rows), "of": len([x for x in rows if x["status"] != "dropped"])}
    # CL44 (item 10): auto-checkpoint on the step's own branch when a piece is finished so progress is committed in git.
    if (status == "done" and db_path is None and os.environ.get("KIT_AUTO_CHECKPOINT") != "0"
            and (_kit_config().get("kit") or {}).get("auto_checkpoint", True) is not False):
        cur_br = _git_run("branch", "--show-current").stdout.strip()
        named_br = str(p.get("branch") or "").strip()
        part_slug = _slug(str(p.get("part") or ""), 24)
        on_mine = bool(cur_br) and (
            (named_br and cur_br == named_br)
            or (len(part_slug) >= 2 and re.search(r"(^|[-/_])%s($|[-/_])" % re.escape(part_slug), cur_br, re.I))
        )
        if on_mine:
            ck = checkpoint(post=pid, message="piece %s done" % ", ".join(names), quiet=True, on_step_branch=True)
            if ck.get("committed"):
                res["checkpoint"] = ck["sha"]
    return res


_CK_SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "keystore.properties",
               "id_rsa*", "id_ed25519*", "*credentials*.json", "*secret*", ".netrc", ".npmrc", ".pypirc")
# measured: 2026-12-04, this repo's largest tracked file is 1.2 MB, p99 854 KB (692 files, git ls-files): a file past
# 2 MiB is not one this kit has ever committed
_CK_MAX_FILE = 2 * 1024 * 1024


def checkpoint(post=None, message=None, push=False, quiet=False, on_step_branch=False, stamp=False, url=None, token=None):
    """CL44 (item 10 / CL17): commit in-progress work on the step's branch (never on the trunk or detached HEAD)
    so a session limit or crash never leaves work only uncommitted in a worktree. `stamp` (CL17, `kit.py checkpoint
    <post>`): the post then carries `checkpoint` {branch, sha, at, pushed}, what a relaunched part continues from."""
    res = _checkpoint_commit(post=post, message=message, push=push, on_step_branch=on_step_branch)
    if stamp and post and res.get("ok") and res.get("branch"):
        sha = res.get("sha") or _git_run("rev-parse", "--short", "HEAD").stdout.strip()
        pushed = res.get("pushed")
        if pushed is None and not res.get("committed"):          # a clean tree: is this commit on origin already?
            pushed = _git_run("branch", "-r", "--contains", "HEAD", "--list", "origin/" + res["branch"]).stdout.strip() != ""
        ck = {"branch": res["branch"], "sha": sha, "at": _now_z(), "pushed": bool(pushed)}
        fields = {"checkpoint": ck, "branch": res["branch"], "updated_at": ck["at"], "heartbeat": ck["at"]}
        try:
            done = _local_update(url or local_board_url(), _resolve_board_token(token), "posts", post, fields) is not None
        except Exception:
            done = False
        if not done and not url:       # LG2: a board named by the caller is the only one written, never the config's
            done = _board_write("update", "posts", post, fields)
        res = dict(res, stamped=ck if done else False)
    return res


def _git_in_progress(cwd=None):
    """Active git multi-step op ('merge', 'rebase', 'cherry-pick', 'revert') if in progress, else ''."""
    for f, name in (("MERGE_HEAD", "merge"), ("REBASE_HEAD", "rebase"), ("rebase-merge", "rebase"),
                    ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert")):
        r = _git_run("rev-parse", "--git-path", f, cwd=cwd)
        p = (r.stdout or "").strip() if r.returncode == 0 else ""
        if p and os.path.exists(p if os.path.isabs(p) else os.path.join(cwd or ROOT, p)):
            return name
    return ""


def _checkpoint_commit(post=None, message=None, push=False, on_step_branch=False):
    cfg = _kit_config()
    k = cfg.get("kit") or {}
    trunk = str(k.get("main_branch") or "main")
    br = _git_run("branch", "--show-current").stdout.strip()
    op = _git_in_progress(ROOT)                # CL83: a stopped rebase has a detached HEAD, refused below with its files
    if not br and not op:
        return {"ok": False, "committed": False, "why": "detached HEAD: switch to your step branch first"}
    if br in (trunk, "main", "master", "board-mirror", "kit-usage") or br.startswith("wip/"):
        if on_step_branch:
            return {"ok": True, "committed": False, "why": "skipped on trunk/system branch %s" % br}
        return {"ok": False, "committed": False, "why": "refusing to checkpoint on branch %s (use a step branch)" % br}
    if op:
        la = _landing_mod()                    # CL83: nothing committed, but a file with markers is named
        marked = la.marked_files(ROOT) if la and hasattr(la, "marked_files") else []
        why = la.in_progress_text(op, marked) if la and hasattr(la, "in_progress_text") else \
            "git %s is in progress: resolve and finish it before checkpointing" % op
        return {"ok": False, "committed": False, "refused": True, "branch": br, "why": why, "marked": marked}
    st = _git_run("status", "--porcelain", "--untracked-files=all")
    if st.returncode != 0 or not st.stdout.strip():
        res = {"ok": True, "committed": False, "branch": br, "why": "working tree clean"}
        if (push or k.get("checkpoint_push")) and _git_run("rev-list", "-1", "HEAD", "--not", "--remotes=origin").stdout.strip():
            pushed = _checkpoint_push(br, _landing_mod())
            return dict(res, **pushed) if isinstance(pushed, dict) else dict(res, pushed=pushed)
        return res
    never = tuple((k.get("guard") or {}).get("never_add") or ()) + _CK_SECRETS
    # Stage tracked modifications and safe untracked files (skip secrets, oversized files, .kit/run/, .kit/board_data/)
    # what is staged already is committed as it is (CL71: an ignored file staged for removal, `git rm --cached`, would
    # make `git add` fail); the rest is added
    staged = set(_git_run("diff", "--cached", "--name-only").stdout.splitlines())
    tracked = [x for x in _git_run("diff", "--name-only").stdout.splitlines() + sorted(staged)
               if x not in staged or os.path.exists(os.path.join(ROOT, x)) and not _git_ok("check-ignore", "-q", "--no-index", x)]
    untracked = _git_run("ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0")
    to_add, left = [], []
    for f in sorted(set(x for x in tracked + untracked if x)):
        low = f.lower().replace("\\", "/")
        if low.startswith(".kit/run/") or low.startswith(".kit/board_data/"):
            continue
        if any(fnmatch.fnmatch(low, p.lower()) or fnmatch.fnmatch(os.path.basename(low), p.lower()) for p in never):
            if not low.startswith(".kit/"):
                left.append(f)
            continue
        fp = os.path.join(ROOT, f)
        if os.path.isfile(fp):
            try:
                if os.path.getsize(fp) > _CK_MAX_FILE:
                    continue
            except OSError:
                continue
        to_add.append(f)
    if not to_add:
        return {"ok": True, "committed": False, "branch": br, "why": "nothing safe to stage"}
    add_r = _git_run("add", "--", *to_add)
    if add_r.returncode != 0:
        return {"ok": False, "committed": False, "branch": br, "why": add_r.stderr.strip() or "git add failed"}
    if not _git_run("diff", "--cached", "--name-only").stdout.strip():
        return {"ok": True, "committed": False, "branch": br, "why": "nothing staged"}
    la = _landing_mod()
    marks = la.conflict_hits("HEAD", cached=True, cwd=ROOT) if la and hasattr(la, "conflict_hits") else []
    if marks:                                  # CL71: a file with a merge's conflict markers is never committed
        _git_run("reset", "-q", "--", *to_add)
        return {"ok": False, "committed": False, "refused": True, "branch": br, "why": la.conflict_text(marks)}
    if la and (push or k.get("checkpoint_push")):
        # CL55: what would leave for GitHub is read first; a secret-looking value commits nothing and pushes nothing
        hits = la.secret_hits(la.push_base("HEAD"), cached=True, cwd=ROOT)
        if hits:
            _git_run("reset", "-q", "--", *to_add)
            return {"ok": False, "committed": False, "refused": True, "branch": br, "why": la.hits_text(hits)}
    note = ""
    if not post:                               # CL50: the worktree's recorded step, KIT_POST only when it agrees
        post, note = _own_step()
    label = str(post or br)
    msg = "checkpoint(%s): %s" % (label, str(message or "save progress").strip()[:120])
    if left:
        msg += "\n\nLeft out (secret-named, never committed): %s" % ", ".join(left[:20])
    c_args = []
    if not _git_run("config", "user.name").stdout.strip():
        c_args += ["-c", "user.name=board kit"]
    if not _git_run("config", "user.email").stdout.strip():
        c_args += ["-c", "user.email=kit@localhost"]
    cr = _git_run(*c_args, "commit", "-q", "-m", msg)
    if cr.returncode != 0:
        return {"ok": False, "committed": False, "branch": br, "why": (cr.stderr or cr.stdout).strip() or "git commit failed"}
    sha = _git_run("rev-parse", "--short", "HEAD").stdout.strip()
    try:
        stamp = os.path.join(ROOT, ".kit", "run", "checkpoint-last")
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        open(stamp, "a").close()
        os.utime(stamp, None)
    except OSError:
        pass
    pushed = _checkpoint_push(br, la) if (push or k.get("checkpoint_push")) else False
    if isinstance(pushed, dict):
        return dict(pushed, committed=True, sha=sha, message=msg, **({"step_note": note} if note else {}))
    res = {"ok": True, "committed": True, "branch": br, "sha": sha, "message": msg, "pushed": pushed, "left_out": left}
    return dict(res, step_note=note) if note else res


def _write_step(root, pid):
    """CL50: `.kit/run/step` in `root` names `pid`: the step this worktree is for."""
    try:
        path = os.path.join(root, ".kit", "run", "step")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(pid).strip() + "\n")
    except OSError:
        pass


def _own_step(branch_post=""):
    """CL50: (this worktree's step, a once-only note when KIT_POST names another), from .kit/landing.py; without it,
    KIT_POST as before."""
    la = _landing_mod()
    if la and hasattr(la, "own_step"):
        try:
            return la.own_step(ROOT, branch_post)
        except Exception:
            pass
    return str(os.environ.get("KIT_POST") or branch_post or ""), ""


def _landing_mod(need=None):
    """.kit/landing.py as a module (its secret check), or None. `need`: the first copy that has this function (CL92: an
    older installed copy is passed over for the kit's own)."""
    for d in (os.path.join(ROOT, ".kit"), os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit")):
        f = os.path.join(d, "landing.py")
        if os.path.isfile(f):
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("kit_landing_mod", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                mod.ROOT = ROOT
                if need and not hasattr(mod, need):
                    continue
                return mod
            except Exception:
                return None
    return None


def _checkpoint_push(br, la=None):
    """The step's branch to origin, never forced; True, False (origin did not take it), or a refusal (a secret in commits
    origin lacks: the session's own, made before this checkpoint)."""
    if la:
        hits = la.secret_hits(la.push_base("HEAD"), "HEAD", cwd=ROOT)
        if hits:
            return {"ok": False, "refused": True, "branch": br, "pushed": False, "why": la.hits_text(hits)}
    return _git_run("push", "-q", "-u", "origin", "HEAD:refs/heads/%s" % br, timeout=120).returncode == 0


def pieces_file(pid, p):
    """.kit/run/pieces/<post>.json: the files each piece names, for the activity hook (it shows the piece being worked on)."""
    rows = [{"n": x["n"], "files": x["files"]} for x in pieces_of(p) if x.get("files")]
    if rows:
        try:
            path = os.path.join(ROOT, ".kit", "run", "pieces", pid + ".json")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(rows, fh)
        except OSError:
            pass


def subtask_lines(p, taking_over=False, task_shown=True):
    """A step's pieces under its resume. CL77: a piece cut from the task's own numbered line is printed as its number
    only (the task above holds its text: a part read each heading twice); a piece added by `sub` keeps its title.
    task_shown=False: no task printed above, so every piece keeps its title."""
    rows = pieces_of(p)
    if not rows:
        return []
    pieces_file(str(p.get("id") or ""), p)
    pid = p.get("id") or "<post>"
    n = [x["status"] for x in rows]
    mark = {"done": "x", "doing": "~", "dropped": "-"}
    out = ["", "## Its pieces (%d of %d done)" % (n.count("done"), len(n) - n.count("dropped"))]
    task_lines = {int(k) for k, _ in re.findall(r"(?m)^(\d{1,2})[.)][ \t]+(\S.*)$", str(p.get("task") or ""))}
    from_task = [x for x in rows if task_shown and x.get("from") == "task" and x["n"] in task_lines]
    if from_task:
        out.append("- the task's numbered lines above: " + " · ".join("[%s] %d" % (mark.get(x.get("status"), " "), x["n"]) for x in from_task))
    out += ["- [%s] %d. %s" % (mark.get(x.get("status"), " "), x["n"], x["title"]) for x in rows if x not in from_task]
    if pieces_open(p):
        out.append("He sees these under your step. As each is finished: `python3 -I .kit/kit.py sub %s <number> --status done` (several numbers: "
                   "`1 2`). `done` refuses the step while one is open; one that is not needed: `--status drop --why \"...\"`. Go on from the "
                   "first that is not done." % pid)
    return out


def my_session_ids(p=None, session=None):
    """CL77: every id this session goes by on a post: whoami (a web `session_<id>`), the CLI's own id, KIT_SESSION_ID,
    the remote `cse_<id>`, and the name `kit.py launch` wrote for a CLI part (`<project>-<part>`), which a session
    holds only when launch started it for this very post (KIT_POST). A fresh part found its own id called "another
    session" and was told to continue its work."""
    ids = {str(session or ""), whoami(), os.environ.get("CLAUDE_CODE_SESSION_ID") or "", os.environ.get("KIT_SESSION_ID") or "",
           os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or ""}
    p = p if isinstance(p, dict) else {}
    pid = str(p.get("id") or "")
    if p.get("part") and pid and os.environ.get("KIT_POST") == pid:
        ids.add("%s-%s" % (_slug(_kit_config().get("project") or "project"), _slug(str(p["part"]), 24)))
    return {x for x in ids if x}


def _fresh_branch(p, session=None):
    """CL77: the post's branch is the one its launch is about to create: nothing was saved under it (no checkpoint, no
    wip save here) and the session the post names is this one (or none yet)."""
    br = str(p.get("branch") or "")
    if not br or p.get("checkpoint"):
        return False
    if _git_run("rev-parse", "--verify", "--quiet", "refs/remotes/origin/wip/" + br).returncode == 0:
        return False
    sess = str(p.get("session_id") or "")
    return not sess or sess.startswith("pending") or sess in my_session_ids(p, session)


def take_step_branch(p, session=None):
    """The step's branch brought in (`_take_branch`), then its last save looked at (CL55)."""
    lines = _take_branch(p, session=session)
    br = str(p.get("branch") or "")
    cur = _git_run("branch", "--show-current").stdout.strip()
    if br and not any(x.startswith("## FIRST") for x in lines) and (cur == br or (_slug(str(p.get("part") or ""), 24) or "\0") in cur.lower()):
        try:
            lines += take_last_save(br)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return lines


def _take_branch(p, session=None):
    """A part starts on the newest work of its step (CL44 item 13), whatever started it (agy, claude --bg -w, the web):
    when the post names a branch whose commits this checkout lacks, bring them in now (fast-forward, else a merge);
    when that cannot be done safely (uncommitted changes, a conflict), the first lines say so and what to run."""
    br = str(p.get("branch") or "")
    if not br:
        return []
    have = lambda x: _git_run("rev-parse", "--verify", "--quiet", x).returncode == 0  # noqa: E731
    if have("origin/" + br):
        _git_run("fetch", "-q", "origin", br, timeout=60)
    refs = [x for x in ("origin/" + br, br) if have(x)]
    if not refs and _fresh_branch(p, session):
        # CL77: a new step's branch, not yet made: no alarm, just the line that makes it
        return ["Your branch `%s` is new: `git checkout -b %s` before your first commit." % (br, br), ""]
    if not refs:
        return ["## FIRST: your post names branch `%s`, and this checkout has no such branch (nor origin/%s)" % (br, br),
                "- if the step was started before, its work is there: find it (`git fetch origin %s`, another clone, the "
                "orchestrator) before you write anything; a new step: create it with `git checkout -b %s`" % (br, br), ""]
    missing = []
    for x in refs:
        r = _git_run("merge-base", "--is-ancestor", x, "HEAD")
        if r.returncode not in (0, 1):
            raise PartStop("git could not compare `%s` with this checkout: %s %s" % (x, (r.stderr or "").strip()[:300], _sandbox_hint()))
        if r.returncode == 1:
            missing.append(x)
    if not missing:
        return []
    ref = missing[0] if len(missing) == 1 or _git_run("merge-base", "--is-ancestor", missing[1], missing[0]).returncode == 0 else missing[1]
    head = _git_run("rev-parse", "--short", "HEAD").stdout.strip()
    stop = lambda why: ["## FIRST: this checkout lacks your step's work on `%s` (%s)" % (ref, why),  # noqa: E731
                        "- run `git merge --no-edit %s` (commit or stash your changes first) before anything else; "
                        "never redo what it holds" % ref, ""]
    cur = _git_run("branch", "--show-current").stdout.strip()
    mine = cur == br or (_slug(str(p.get("part") or ""), 24) or "\0") in cur.lower()
    if not mine:
        return stop("this checkout is on `%s`, not the part's own branch, so nothing was changed here" % (cur or "a detached HEAD"))
    if _git_run("status", "--porcelain", "--untracked-files=no").stdout.strip():
        return stop("uncommitted changes here, so it was not merged for you")
    r = _git_run("merge", "--ff-only", "-q", ref, timeout=60)
    how = "fast-forward"
    if r.returncode != 0:
        r = _git_run("merge", "--no-edit", "-q", ref, timeout=60)
        how = "merge"
        if r.returncode != 0:
            _git_run("merge", "--abort")
            return stop("a merge conflict, so nothing was changed")
    return ["## Your step's work is here: `%s` brought into this checkout (%s, %s -> %s)" % (
        ref, how, head, _git_run("rev-parse", "--short", "HEAD").stdout.strip()), ""]


def mark_part_branch(pid, p):
    """CL55: this clone's branch is a part's: the save hook commits its work there (CL44's checkpoint) and pushes it,
    instead of a snapshot on wip/<branch>."""
    cur = _git_run("branch", "--show-current").stdout.strip()
    trunk = str((_kit_config().get("kit") or {}).get("main_branch") or "main")
    if not cur or cur in (trunk, "main", "master", "board-mirror", "kit-usage") or cur.startswith("wip/"):
        return
    try:
        path = os.path.join(ROOT, ".kit", "run", "part-branch.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"branch": cur, "post": pid, "step_branch": str(p.get("branch") or "")}, fh)
    except OSError:
        pass
    _write_step(ROOT, pid)                       # CL50: the part named its own step: the hooks read it before KIT_POST


def take_last_save(br):
    """CL55: a takeover starts from the newest of the step's branch and its last save (wip/<branch>, at origin or in this
    clone), and says which. A save that continues this checkout's commit and is newer is put in the working tree."""
    have = lambda x: _git_run("rev-parse", "--verify", "--quiet", x).returncode == 0  # noqa: E731
    _git_run("fetch", "-q", "--no-tags", "origin", "+refs/heads/wip/%s:refs/remotes/origin/wip/%s" % (br, br), timeout=30)
    saves = [x for x in ("refs/remotes/origin/wip/" + br, "refs/wip/" + br) if have(x)]
    when = lambda x: int(_git_run("log", "-1", "--format=%ct", x).stdout.strip() or 0)  # noqa: E731
    stamp = lambda x: datetime.fromtimestamp(when(x), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")  # noqa: E731
    head = _git_run("rev-parse", "--short", "HEAD").stdout.strip()
    tree = _git_run("rev-parse", "HEAD^{tree}").stdout.strip()
    if not saves:
        return []                                         # no save of this step anywhere: its branch is all there is
    fresh = [x for x in saves if _git_run("rev-parse", x + "^{tree}").stdout.strip() != tree and when(x) > when("HEAD")]
    if not fresh:
        last = max(saves, key=when)
        return ["## Started from your step's branch `%s` (%s, %s): the newest; its last save: %s" % (
            br, head, stamp("HEAD"), "`%s`, %s, older or the same" % (last.replace("refs/remotes/", "").replace("refs/", ""), stamp(last))), ""]
    s = max(fresh, key=when)
    name = s.replace("refs/remotes/", "").replace("refs/", "")
    cont = _git_run("merge-base", "--is-ancestor", "HEAD", s).returncode == 0
    clean = not _git_run("status", "--porcelain", "--untracked-files=no").stdout.strip()
    if cont and clean and _git_run("restore", "--source", s, "--worktree", "--", ".").returncode == 0:
        stat = _git_run("diff", "--shortstat").stdout.strip()
        return ["## Started from your step's last save `%s` (%s), newer than its branch `%s` (%s, %s): its changes are in this "
                "working tree, not committed (%s): read `git diff`, then commit what holds" % (name, stamp(s), br, head, stamp("HEAD"), stat or "?"), ""]
    why = "uncommitted changes here" if not clean else "the branch has commits the save lacks"
    return ["## Your step's last save `%s` (%s) is newer than its branch `%s` (%s, %s), and was not put in (%s): read "
            "`git diff HEAD %s`, then `git restore --source %s --worktree -- <files>` for what holds" % (
                name, stamp(s), br, head, stamp("HEAD"), why, s, s), ""]


def continues_lines(p, session=None, pid=None):
    """A part that continues a step another session started (a context limit, a crash): what is already there,
    including its branch, last checkpoint commit, and any worktree with uncommitted changes (CL44 item 11)."""
    prev = str(p.get("session_id") or "")
    if not prev or prev in my_session_ids(dict(p, id=pid or p.get("id")), session) or prev.startswith("pending"):
        return []
    br = str(p.get("branch") or "")
    have = lambda x: _git_run("rev-parse", "--verify", "--quiet", x).returncode == 0  # noqa: E731
    ref = next((x for x in ("origin/" + br, br) if br and have(x)), "")
    out = []
    if ref:
        log = step_commits(ref)[1]                        # CL87: one count with _step_location_lines
        out += (["- its branch `%s` holds:" % br] + ["  - " + _short(x, 110) for x in log]) if log else [
            "- its branch `%s` holds no commit of its own yet" % br]
    elif "progress" not in str(p.get("status") or ""):
        return []
    for line in _step_location_lines(pid or str(p.get("id") or ""), p, skip_wt=ROOT):
        s = line.strip()
        if not (ref and (s.startswith("branch `%s`" % br) or s.startswith("branch `origin/%s`" % br))):
            out.append("- " + s)                          # CL87: its own branch is listed above, once
    if br:
        rc, w = _landing("wip", br)
        out += [x for x in w.splitlines() if x.startswith("- ")] if rc == 0 else []
    return ["", "## This step names another session (%s): if that is not you, continue its work, never restart it" % prev] + out + [
        "- its post's body says where it stopped; put your own session id on the post first"]


def held_lines(pid, p, session=None):
    """A part about to work on a step that a session of ANOTHER platform still holds (a web session and one on the
    owner's computer): every platform reads this, agy too, which starts its parts without `kit.py launch`. On one
    platform a new session under a step is a hand-over, and its id may be a name here and an id there: never compared."""
    sess = str(p.get("session_id") or "")
    if not sess or sess.startswith("pending") or step_state(p) != "running":
        return []
    web = (_platform() == "web") or str(session or "").startswith("session_")
    if sess.startswith("session_") == web:
        return []
    mins = [m for m in (_mins_since(p.get("updated_at")), _saved_mins(str(p.get("branch") or "") or _slug(p.get("part") or pid, 24)))
            if m is not None]
    if not mins or min(mins) >= CLAIM_MIN:
        return []
    return ["", "## First: session %s (%s) gave a sign of life %d min ago" % (
        sess, "on the web" if sess.startswith("session_") else "on a computer", min(mins)),
            "- It ended (a usage limit, closed, replaced on purpose): go on. It still runs: stop here and tell the "
            "orchestrator; two sessions never work on one step."]


# CL87: the two false alarms CL77 removed from a part's first resume, as resume prints them
FIRST_RESUME_ALARMS = (
    ("own session named as another's", re.compile(r"(?m)^## This step names another session \(")),
    ("no such branch for its new branch", re.compile(r"this checkout has no such branch")),
)


def first_resume_record(text, now=None):
    """CL87: what a part's first `resume --role part` cost and which false alarm it raised: {bytes, alarms, at}.
    CL77's live trial is the first part launched after CL87: the review asked for its bytes and that neither fired."""
    return {"bytes": len(text.encode("utf-8")), "alarms": [n for n, rx in FIRST_RESUME_ALARMS if rx.search(text)],
            "at": now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def record_first_resume(pid, text, posts=None, write=None):
    """CL87: the measure goes on the part's own post once, as `first_resume` (a later resume never overwrites it), so
    the orchestrator reads CL77's trial off the board. Returns the record written, or None."""
    if posts is None:
        try:
            posts = _all_posts()
        except Exception:  # noqa: BLE001 - a measure never stops a resume
            return None
    p = posts.get(pid)
    if not isinstance(p, dict) or p.get("first_resume"):
        return None
    rec = first_resume_record(text)
    (write or (lambda d: _board_write("update", "posts", pid, d)))({"first_resume": rec})
    return rec


def first_resume_lines(posts, n=3):
    """CL87: the newest parts' first resume, for the orchestrator (CL77's live trial: record it in CL77's post)."""
    rows = sorted(((str(p["first_resume"].get("at") or ""), pid, p) for pid, p in posts.items()
                   if isinstance(p, dict) and isinstance(p.get("first_resume"), dict)), reverse=True)[:n]
    if not rows:
        return []
    return ["", "## Parts' first resume (CL77: a part reads its task once, with no false alarm)"] + [
        "- %s `%s`: %s bytes, %s (%s)" % (p.get("part") or pid, pid, r.get("bytes"), (
            "false alarm: " + ", ".join(r["alarms"])) if r.get("alarms") else "no false alarm", at[:16].replace("T", " "))
        for at, pid, p in rows for r in [p["first_resume"]]]


def hook_limits_line():
    """OF1 (orchestrator 6 met these refusals by trial, 2026-12-04): what the hooks refuse, in one line, said before the
    orchestrator's first command."""
    try:
        # signal: the message guard's own cap (kit.limits.message_chars) is what a message meets; the line never says more than 200
        n = min(int((_kit_config().get("kit") or {}).get("limits", {}).get("message_chars") or 200), 200)
    except Exception:  # noqa: BLE001
        n = 200
    return ("Hook limits (each refused, never retried by trial): `kit.py resume` is read whole, never piped, cut or "
            "redirected; a send_message is at most %d characters (a pointer to a post, no table or code block); an "
            "ArtifactData get, list or query names an `out_dir`, and a list or query a `where` or a `limit`; "
            "`kit.py loop <post>` alone only reads." % n)


def resume_role(m, role, post=None, db_path=None, alive=None, cli=None, session=None, now=None):
    """`kit.py resume --role R`: what that role needs and nothing else (CL32), so a session starts from this alone."""
    if role not in ROLES:
        return "Unknown role %r: one of %s.\n" % (role, ", ".join(ROLES))
    posts, comments = _load_board_docs(m, db_path=db_path)
    posts = posts or _all_posts(db_path)
    comments = comments or _all_comments(db_path)
    try:
        for b in _attached_boards()[0]:
            for pid, p in (b.get("posts") or {}).items():
                posts.setdefault(pid, dict(p, _board=b["id"]))
    except Exception:
        pass
    out = []
    if role == "orchestrator":
        out += [hook_limits_line(), ""]               # OF1: the hooks' limits, before any command is printed
        lrole = _rule("leader_role", cli)
        if lrole == "local" and _may_write_mirror(m):
            # CL82: every local orchestrator (CLI and agy alike, no template step) claims or renews the lease here
            try:
                got = leader_claim(m, session_id=session, platform=cli)
                ldr = read_leader(m)
                out += ["Leader: local, this orchestrator (`%s`, lease renewed %s, %dm; %s). The web orchestrator only "
                        "takes steps you have not and writes git; the Artifact waits until no local part runs or you "
                        "sign out (`end_session.py`)." % (
                            got.get("device") or "computer", got.get("heartbeat"), got.get("ttl_minutes") or LEADER_TTL_MIN,
                            "pushed to origin/%s" % BRANCH if got.get("pushed") else
                            ("NOT pushed: %s" % got.get("push_error") if got.get("push_error") else "no git copy to push")), ""]
            except Exception as e:  # noqa: BLE001 - said, never hidden (R3)
                ldr = read_leader(m)
                out += ["Leader: lease NOT claimed (%s): a web orchestrator would not see that you lead." % e, ""]
        else:
            ldr = read_leader(m)
        if lrole == "subordinate" and ldr.get("active"):
            out += [
                "## Subordinate mode: local orchestrator leads (%s on `%s`, heartbeat %sm ago)" % (
                    ldr.get("platform") or "local", ldr.get("device") or "computer", ldr.get("age_min")),
                "- The local orchestrator takes precedence: it owns `_orchestrator`, `_dashboard`, `_trains`, and owner Q&A.",
                "- Do NOT overwrite `_orchestrator.session_id`, do NOT rebuild/push `_dashboard`/`_trains`, and do NOT write to the Artifact while a local part runs.",
                "- Launch ONLY unclaimed non-local steps that share no files with running local parts, and push updates to git (`origin/%s`) via `web_takeover.py save`." % BRANCH,
                "",
            ]
        if lrole == "subordinate" and ldr.get("stale"):
            rn = local_parts_running(posts)
            out += ["Leader: the local lease lapsed (%sm ago)%s." % (ldr.get("age_min"), (
                "; its running parts stay protected: %s" % ", ".join(p for p, _ in rn[:6])) if rn else ""), ""]
        stale = stale_handover_lines(posts, comments)
        if stale:                                     # CL62: before anything else, a hand-over never overrides the queue
            out += stale + [""]
        # LS2: no redo block here any more (the owner, 2026-12-04: history a taking-over session cannot act on); a
        # repeat of a counted cause is said just in time (redo_jit_line), the week by `resume --redo` or `redo show`
        try:
            ur = unacted_reviews(posts, comments, trunk_messages(), now=now)
        except Exception:  # noqa: BLE001 - a git or board hiccup never loses the resume
            ur = []
        if ur:                                        # M16: a review's finding nothing acted on comes first
            out += ["## First: review findings nothing acted on (your Stop is refused until each is)"] + \
                unacted_refusal(ur).splitlines()[1:] + [""]
        first, then = alarm_lines()
        if first:                                     # M10: his rule said twice, a kind fixed three times: first
            out += ["## First: what keeps coming back (a check to plan, never another patch or memory line)"] + first + [""]
        rdl = route_due_lines()
        if rdl:                                       # EM3: the session-end counter asks a routing
            out += ["## Memory: a routing is due (EM3)"] + rdl + [""]
        try:                                          # BT1: the board follows the facts before it is read
            facts = follow_facts(posts, _alive_for(cli) if alive is None else alive, now=now)
        except Exception as e:  # noqa: BLE001 - said, never hidden
            facts = [{"post": "-", "part": "BT1", "from": "", "to": "the facts were not read: %s" % e, "state": "",
                      "why": "", "ok": False}]
        out.append(resume(m, db_path=db_path, alive=alive, cli=cli, session=session, now=now).rstrip("\n"))
        if not (lrole == "subordinate" and ldr.get("active")):
            out += facts_lines(facts)
        else:
            out += facts_lines(facts, post=lambda pid: ("", []))
        st, txt = web_env_state(posts, comments)
        if txt:                                       # CL39: several repos on the web
            out += ["", "## Web environment (several repos)", txt]
        nl = land_lines(posts)
        if nl:
            out += ["", "## " + LAND_HEADING] + nl
        gl = git_copy_lines(m, db_path)
        if gl:
            out += ["", "## The record is git, and it is behind"] + ["- " + x for x in gl]
        if not (lrole == "subordinate" and ldr.get("active")):     # LR1: a subordinate writes no train record
            closed = trains_autoclose(posts, now=(zstamp(now) if hasattr(now, "timestamp") else now) or None,
                                      write=(lambda d, r: True) if db_path else None)
            out += autoclose_lines(closed)
            if closed and not db_path:
                out += autoclose_artifact_lines(closed)
        out += split_lines(posts) + train_lines(posts) + jit_lines()
        out += start_lines(posts, comments, session or whoami())
        out += inherit_lines(posts) + loop_lines(posts) + unreached_lines(posts) + promised_lines(posts, comments, now=now)
        out += owner_lines() + autonomy_lines()
        out += [""] + _launch_workflow()
        out += ["", "## Parts: their context and the save points",
                "- A part reads only `kit.py resume --role part` (its post, prompt, lessons, tests, how to report); never "
                "paste a reading list into a prompt.",
                "- At each check (your timer, a hand-over, a wake): a running part whose post has not changed for 30 min: "
                "message it \"Save point: commit and push your work now, write in your post where you stopped.\" A part "
                "not running and not complete: post status stalled, continue it from its branch.",
                "- Before you answer the owner: this resume, under 15 minutes old (the brief guard refuses otherwise); run again "
                "in this session, it prints only what changed since your last one, and that counts as fresh (`--full`: all of it)."]
        al = audit_lines()
        if al:
            out += ["", "## Kit commands skipped (last 24 h; all of it: `kit.py usage audit --since <time>`)"] + al
        out += ["", "## Lessons for the orchestrator"] + _lesson_lines(lessons_for("orchestrator"), "orchestrator")
        ml = memory_line()
        if ml:
            out += ["", ml]
        try:                                          # EM1: the entries no check closes, counted by theme
            ol = _led_call("open_lines", _resolve_memory_dir(), kit_root=ROOT, steps=design_steps(db_path), root=ROOT) or []
        except Exception as e:  # noqa: BLE001 - a broken ledger is said, never hidden
            ol = ["- the ledger's open entries could not be counted: %s" % e]
        if ol:
            out += [""] + ol
        if then:
            out += ["", "## His rules and decisions with no check yet (plan each check now)"] + then[:8]
        out += _principle_lines("orchestrator")
        pref = os.path.join(_resolve_memory_dir(), "preferences.md")
        if os.path.isfile(pref):
            with open(pref, encoding="utf-8") as fh:
                out += ["", "## The owner's preferences (%s)" % os.path.relpath(pref, ROOT), fh.read().strip()]
        bad = _refused_lines()
        if bad:
            out += ["", "## Lessons refused (fix: they reach no role)"] + bad
        try:
            odd = [l for l in memory_check_text() if not l.startswith("REFUSED: ")]
        except Exception as e:                       # a broken check never stops the orchestrator's resume
            odd = ["- memory check failed: %s" % e]
        if odd:
            out += ["", "## Memory that disagrees or waits for a review (M8)"] + ["- " + l for l in odd[:8]]
        out += first_resume_lines(posts)
    elif role == "part":
        g = _git_run("rev-parse", "--verify", "HEAD")
        if g.returncode != 0:
            raise PartStop("git does not work in this checkout (%s): %s %s" % (ROOT, (g.stderr or g.stdout).strip()[:300], _sandbox_hint()))
        pid = _my_post(posts, post)
        if not pid:
            if post:
                why = ("; ".join(BOARD_ERRORS[-2:]) + ". " + _sandbox_hint()) if BOARD_ERRORS else (
                    "the board answered but holds no post `%s`: load it (`python3 -I .kit/web_takeover.py` where no board "
                    "runs), or ask the orchestrator which post is yours" % post)
                raise PartStop("cannot read your post `%s`, so you would start without its branch, its saved work and its "
                               "comments: %s" % (post, why))
            return ("No post found for this session: `kit.py resume --role part --post <your post id>` (your prompt names "
                    "it), or KIT_POST=<id>.\n")
        p = posts[pid]
        rel = "docs/prompts/%s.md" % pid
        took = take_step_branch(dict(p, id=pid), session=session)
        if db_path is None:                               # a test's board never marks this clone
            mark_part_branch(pid, p)
        files = sorted(set(_changed_files()) | {str(a).split(" §")[0].strip("` ") for a in _as_list(p.get("artifacts"))})
        prompt = part_prompt(pid, p)
        # CL77: the prompt's own first line names the title and train already: the header says only what it lacks
        named = bool(prompt) and str(p.get("title") or pid) in prompt[0].split("\n", 1)[0]
        out += took + ["# Resume: part %s (post `%s`)" % (p.get("part") or pid, pid),
                ("status %s" % (p.get("status") or "?") if named else "%s · train `%s` · status %s" % (
                    p.get("title") or pid, p.get("train") or "?", p.get("status") or "?")) + (
                    (" · board %s" % p["_board"]) if p.get("_board") else ""),
                ""] + prompt + ["", "## Your post now"]
        for k in ("verdict", "bars", "check", "handoff"):
            if p.get(k):
                out.append("- %s: %s" % (k, "; ".join(map(str, _as_list(p[k])))[:400]))
        if len(out) and out[-1] == "## Your post now":
            out.append("- (nothing yet)")
        o = step_owner(p, posts)
        out.append("- your Done goes to the orchestrator that owns your step, `%s`%s (see Where you report)" % (
            o["address"] or "named by no post yet", (" on `%s`" % o["device"]) if o["device"] else ""))
        if isinstance(p.get("orchestrator_unreached"), dict):
            out.append("- orchestrator_unreached: %s (%s): wait for a claim; a message from the new owner names it" % (
                p["orchestrator_unreached"].get("at"), p["orchestrator_unreached"].get("why")))
        out += report_lines(pid, p, posts)
        out += held_lines(pid, p, session or whoami())
        out += continues_lines(p, session or whoami(), pid=pid)
        out += subtask_lines(dict(p, id=post))
        out += owner_lines() + autonomy_lines()
        out += ["", "## Lessons that touch your files (%d files changed)" % len(files)] + _lesson_lines(lessons_for("part", files), "part")
        out += _principle_lines("part", p.get("train"), files=files)
        out += part_train_lines(posts, pid, p)
        qs = train_questions(posts, pid, p) if p.get("train") else []
        if qs:
            out += ["", "## Waiting on the owner, on this train (never decide one, never work past it)"] + qs
        nl = land_lines(posts, train=p.get("train"), skip=pid) if p.get("train") else []
        if nl:
            out += ["", "## Not on the trunk yet (if you build on one: `git fetch origin <branch> && git merge --no-edit origin/<branch>`)"] + nl
        if p.get("differs") and CIRCLE_HEAD not in "\n".join(prompt):     # CL77: once (the prompt may hold it)
            out += ["", CIRCLE_HEAD, str(p["differs"])]
        out += ["", "## Your tests", "- `%s` (0 failed before you commit)" % _test_command()]
        areas = real_project_areas()
        cons = consumers(p.get("consumers"))
        if areas or cons:
            touched = ("your change touches " + ", ".join(areas)) if areas else "nothing of compact/install/resume/hooks/artifact touched yet"
            cnames = ", ".join(c["github"] or c["name"] for c in cons) or "a project that uses the kit"
            if _rule("real_project_run") == "orchestrator":
                out.append("- Real project: %s. A change to %s gets a dry run on %s, run by the orchestrator from its session "
                           "(it holds both repos) and written in your post's `real_project`; you never attach a repo (CL38). "
                           "A file of that project you need: the Artifact's `kit_docs` (`ArtifactData get`, doc_id = its "
                           "path with `/` written `+2F~`), else ask under your post." % (touched, "/".join(REAL_PROJECT_AREAS), cnames))
            elif _rule("real_project_run") == "part":
                out.append("- Real project: %s. A change to %s gets a dry run on %s: run the changed command yourself in a "
                           "scratch local clone or read-only (never push) and write `{\"project\", \"command\", \"output\"}` "
                           "in your post's `real_project` before `kit.py done` (done refuses without it)."
                           % (touched, "/".join(REAL_PROJECT_AREAS), cnames))
            else:
                out.append("- Real project: %s. A change to %s gets a dry run on %s in a local clone (never push), "
                           "written in your post's `real_project`." % (touched, "/".join(REAL_PROJECT_AREAS), cnames))
        if lands_after_review():
            out += ["", "## When you are done", "- your branch reaches the trunk once your step is complete (a milestone step: "
                    "after its review says `continue`): `end_session.py` pushes it, never onto the trunk"]
    elif role == "clerk":
        od = posts.get("_orchestrator") or {}
        orch = od.get("session_id") or "(none on _orchestrator)"
        here = orchestrator_here()   # CL49: the clerk reports to the orchestrator that started it, on its own device
        out += ["# Resume: the clerk (comment routing only)", "",
                "A comment on a post goes to the session that post names; none or not reachable: to the orchestrator.",
                "", "## Session ids", "- orchestrator: %s%s" % (orch, (" (device `%s`)" % od["device"]) if od.get("device") else ""),
                "- reach it on this device (`%s`) only: a row with the same name on another machine, or a stale one, is not it; "
                "the send fails: reply in the comment's thread \"Not passed: no orchestrator reached\" (`board_cli.py comments reply`) and go on" % (
                    here.get("orchestrator_device") or my_device())]
        for pid, p in sorted(posts.items()):
            if pid.startswith("_") or not isinstance(p, dict) or not p.get("session_id"):
                continue
            if str(p.get("status") or "").lower() in _CLOSED or str(p.get("column") or "") == "done":
                continue
            out.append("- %s%s -> %s" % (pid, (" [repo %s]" % p["_board"]) if p.get("_board") else "", p["session_id"]))
        out += ["", "Watch: `python3 -I .kit/board_cli.py comments next --timeout 300` (run_in_background); forward the "
                "message unchanged; re-arm. Nothing else enters your context."]
    else:   # review
        pid = post or _my_post(posts, None)
        if not pid or pid not in posts:
            return "Review: name the step: `kit.py resume --role review --post <post id>`.\n"
        p = posts[pid]
        rel = "docs/prompts/%s.md" % pid
        out += ["# Resume: review of %s (post `%s`)" % (p.get("part") or pid, pid),
                "%s · train `%s`" % (p.get("title") or pid, p.get("train") or "?"), "", "## The step"]
        for k in ("verdict", "bars", "check", "breaks", "not_checked"):
            if p.get(k):
                out.append("- %s: %s" % (k, "; ".join(map(str, _as_list(p[k])))[:600]))
        acc = _acceptance(rel, p)
        out += ["", "## Its acceptance conditions (from its post's task)" if str(p.get("task") or "").strip() else
                "## Its acceptance conditions (from `%s`)" % rel] + (["- " + a for a in acc] or ["- (none written: judge against the task)"])
        rp = p.get("real_project")
        cons = consumers(p.get("consumers"))
        cnames = ", ".join(c["github"] or c["name"] for c in cons) or "a project that uses the kit"
        if _rule("real_project_run") == "orchestrator":
            how_real = ("from the orchestrator's session (it holds both repos; a launched session cannot attach one), "
                        "by subagent; write the run in the post's real_project.")
        else:
            how_real = "in a scratch local clone or read-only (never push); write the run in the post's real_project."
        out += ["", "## The real-project check",
                "- Rerun its `check`, then its claim on a real project: %s, %s" % (cnames, how_real),
                "- Its post says: %s" % (json.dumps(rp, ensure_ascii=False)[:500] if rp else "NO real-project result")]
        ft = field_text("review", "review", p.get("train"))
        out += ["", ft] if ft else []
        out += report_lines(pid, p, posts, review=True)
        out += owner_lines()
        out += ["", "## Lessons for a review"] + _lesson_lines(lessons_for("review"), "review")
        out += _principle_lines("review", p.get("train"))
    return "\n".join(out) + "\n"


def train_context(m, target, zoom=None, db_path=None, as_json=False, level="brief", only=(), me=None):
    """A train as a task list, at the depth asked for. `brief` (two lines a step) and the current step; `sections` (the
    seven fields of each step, or of the steps in `only`); `full` (the steps in `only`, whole, with their comments).
    `me`: the reader's own step (a part): its task and body are in its resume, so here it is one pointer line (CL77)."""
    posts, comments = _load_board_docs(m, db_path=db_path)
    me = str(me or "").strip()
    own_line = ("- `%s` is your own step: its task is in `python3 -I .kit/kit.py resume --role part --post %s`, not repeated "
                "here" % (me, me)) if me else ""
    tq = (target or "").strip()
    tql = tq.lower()
    tql = tql[2:] if tql.startswith("p-") else tql  # a prefix, not a character set: "planner" stays "planner"
    matched = []
    for pid, p in posts.items():
        if pid.startswith("_") or p.get("removed"):
            continue
        tr = str(p.get("train") or "").strip().lower()
        tr_clean = tr[2:] if tr.startswith("p-") else tr
        part = str(p.get("part") or "").strip()
        part_l = part.lower()
        pid_l = pid.lower()
        fam = re.match(r"^([a-z]+)", part_l)
        fam_s = fam.group(1) if fam else ""
        if (
            tr_clean == tql or tr == tq.lower()
            or pid_l == tq.lower() or part_l == tq.lower()
            or (len(tql) >= 2 and fam_s == tql)
            or pid_l.startswith(tql + "-")
        ):
            matched.append((pid, p))
    if not matched:
        if as_json:
            return json.dumps({"train": tq, "steps": [], "zoom": None}, ensure_ascii=False, indent=2)
        return "train %r: no matching posts found" % tq
    matched.sort(key=lambda x: (str(x[1].get("created_at") or ""), x[0]))

    # Index comments by post_id
    by_post = {}
    for cid, c in comments.items():
        if c.get("removed") or c.get("like"):
            continue
        pid = str(c.get("post_id") or "")
        if pid:
            by_post.setdefault(pid, []).append((cid, c))
    for lst in by_post.values():
        lst.sort(key=lambda x: str(x[1].get("created_at") or ""))

    # Pick zoom target: explicit --zoom, else latest non-done post, else latest post
    zoom_pid = None
    zoom_missing = None
    if zoom:
        zl = zoom.strip().lower()
        for pid, p in matched:
            if pid.lower() == zl or str(p.get("part") or "").strip().lower() == zl:
                zoom_pid = pid
                break
        # A part asking before its own first post: do not zoom onto a sibling's post.
        if not zoom_pid:
            zoom_missing = zoom.strip()
    if not zoom_pid and not zoom_missing:
        for pid, p in reversed(matched):
            if step_state(p) not in ("done", "closed"):
                zoom_pid = pid
                break
    if not zoom_pid and not zoom_missing:
        zoom_pid = matched[-1][0]

    steps_out = []
    for pid, p in matched:
        col = str(p.get("column") or "info").lower()
        st = str(p.get("status") or "").lower()
        box = step_box(p)
        verdict = str(p.get("verdict") or "").strip() or _first_summary_line(p.get("body"))
        bars = p.get("bars") or []
        artifacts = p.get("artifacts") or []
        issues = p.get("issues") or []
        steps_out.append({
            "id": pid,
            "part": str(p.get("part") or pid),
            "title": str(p.get("title") or pid),
            "column": col,
            "status": st,
            "box": box,
            "verdict": verdict,
            "bars": bars if isinstance(bars, list) else [str(bars)],
            "artifacts": artifacts if isinstance(artifacts, list) else [str(artifacts)],
            "issues": issues if isinstance(issues, list) else [str(issues)],
            "check": str(p.get("check") or "").strip(),
            "breaks": str(p.get("breaks") or "").strip(),
            "handoff": str(p.get("handoff") or "").strip(),
            "comments_count": len(by_post.get(pid, [])),
            "is_zoom": pid == zoom_pid,
        })

    if zoom_missing:
        zoom_pid = zoom_missing
        zpost = {"part": zoom_missing, "title": "%s (no post yet: this is its first turn)" % zoom_missing, "column": "info"}
    else:
        zpost = posts[zoom_pid]
    zpart = str(zpost.get("part") or zoom_pid)
    # Find matching prompt file if present
    prompt_file = ""
    pdir = os.path.join(ROOT, "docs", "prompts")
    if os.path.isdir(pdir):
        for fn in sorted(os.listdir(pdir)):
            if fn.lower().startswith(zpart.lower() + "-") or fn.lower() == (zoom_pid.lower() + ".md"):
                prompt_file = "docs/prompts/" + fn
                break

    z_cmts = [
        {"id": cid, "from": str(c.get("from") or "?"), "kind": str(c.get("kind") or ""), "at": str(c.get("created_at") or "")[:16], "text": str(c.get("text") or "")[:600]}
        for cid, c in by_post.get(zoom_pid, [])[-12:]
    ]

    if as_json:
        return json.dumps({
            "train": tq,
            "steps": steps_out,
            "zoom": {
                "id": zoom_pid,
                "part": zpart,
                "title": str(zpost.get("title") or zoom_pid),
                "column": str(zpost.get("column") or "info"),
                "prompt_file": prompt_file,
                "body": str(zpost.get("body") or ""),
                "comments": z_cmts,
            },
        }, ensure_ascii=False, indent=2)

    want = {str(x).strip().lower() for x in only or () if str(x).strip()}
    picked = [s for s in steps_out if not want or s["id"].lower() in want or s["part"].lower() in want]
    if want and not picked:
        return "train %r: no step %s (its steps: %s)\n" % (tq, ", ".join(sorted(want)), ", ".join(s["part"] for s in steps_out))
    mine = [x for x in picked if me and x["id"] == me]
    if want and mine and len(mine) == len(picked) and level in ("full", "sections"):
        return own_line + "\n"
    picked = [x for x in picked if not (level in ("full", "sections") and x in mine)]
    if level == "full":
        if not want:
            return "train --full needs the step: kit.py train %s --full <PART>\n" % tq
        out = [own_line, ""] if mine else []
        for s in picked:
            q = posts[s["id"]]
            out += ["# %s `%s` %s %s" % (s["part"], s["id"], s["box"], s["title"])]
            for k in ("status", "verdict", "bars", "artifacts", "issues", "not_checked", "check", "breaks", "handoff", "differs",
                      "parent", "branch", "session_id"):
                v = [str(x) for x in _as_list(q.get(k)) if str(x).strip()]
                if v:
                    out.append("- %s: %s" % (k, "; ".join(v)))
            out += ["", str(q.get("body") or "").strip(), ""]
            for cid, c in by_post.get(s["id"], []):
                out.append("- **%s%s** (%s, `%s`): %s" % (c.get("from") or "?", (" [%s]" % c["kind"]) if c.get("kind") else "",
                                                          str(c.get("created_at") or "")[:16], cid, str(c.get("text") or "").strip()))
            out.append("")
        return "\n".join(out).rstrip() + "\n"
    if level == "brief":
        lines = ["# Train: %s (%d steps · zoom: %s)" % (tq, len(steps_out), zoom_pid), "",
                 "## Tasklist (brief; `--sections <PART>` the seven fields, `--full <PART>` all of it)"]
        for s in steps_out:
            if me and s["id"] == me:                    # CL77: the own step's second line is its task's first: once
                lines.append(step_brief(s["id"], posts[s["id"]]).split("\n", 1)[0] + (" **← CURRENT**" if s["is_zoom"] else ""))
                continue
            lines.append(step_brief(s["id"], posts[s["id"]]) .replace("\n", " **← CURRENT**\n", 1) if s["is_zoom"]
                         and "\n" in step_brief(s["id"], posts[s["id"]]) else step_brief(s["id"], posts[s["id"]]) + (" **← CURRENT**" if s["is_zoom"] else ""))
        picked = []
    else:
        lines = ["# Train: %s (%d of %d steps · zoom: %s)" % (tq, len(picked), len(steps_out), zoom_pid), "", "## Tasklist (sections)"]
    for s in picked:
        mark = " **← CURRENT**" if s["is_zoom"] else ""
        line = "- %s **%s** (`%s`): %s%s" % (s["box"], s["part"], s["id"], s["title"], mark)
        if s["verdict"]:
            line += "\n  - *Verdict:* %s" % s["verdict"]
        meta_bits = []
        if s["bars"]:
            meta_bits.append("bars: " + ", ".join(str(x) for x in s["bars"][:5]))
        if s["artifacts"]:
            meta_bits.append("artifacts: " + ", ".join(str(x) for x in s["artifacts"][:6]))
        if s["issues"]:
            meta_bits.append("issues: " + ", ".join(str(x) for x in s["issues"][:4]))
        if s["check"]:
            meta_bits.append("check: `%s`" % s["check"])
        if meta_bits:
            line += "\n  - " + " | ".join(meta_bits)
        if s["breaks"]:
            line += "\n  - *Breaks:* %s" % s["breaks"]
        if s["handoff"]:
            line += "\n  - *Handoff:* %s" % s["handoff"]

        lines.append(line)

    if mine and level == "sections":
        lines.append(own_line)
    if level == "sections" and want:
        return "\n".join(lines) + "\n"
    if me and zoom_pid == me:
        return "\n".join(lines + ["", own_line]) + "\n"
    lines.extend(["", "## Current Focus (Zoom-in: `%s`)" % zoom_pid])
    if prompt_file:
        lines.append("- **Prompt:** `%s`" % prompt_file)
    lines.append("- **Column:** %s | **Title:** %s" % (zpost.get("column") or "info", zpost.get("title") or zoom_pid))
    body_txt = str(zpost.get("body") or "").strip()
    if body_txt:
        lines.extend(["", body_txt[:4000] + ("\n...(cut; all of it: `kit.py train %s --full %s`)" % (tq, zpart) if len(body_txt) > 4000 else "")])
    if z_cmts:
        lines.extend(["", "### Recent Comments & Reviews (%d)" % len(z_cmts)])
        for c in z_cmts:
            tag = (" [%s]" % c["kind"]) if c["kind"] else ""
            lines.append("- **%s%s** (%s): %s" % (c["from"], tag, c["at"], c["text"].replace("\n", " ")))
    return "\n".join(lines) + "\n"


# signal: the caller passes its own limit; this default only cuts what one screen shows, the rest stays readable in
# full (`kit.py search --limit`)
def search_all(query, db_path=None, limit=25):
    """Search posts, comments (SQLite) and committed memory markdown files."""
    q = (query or "").strip()
    if not q:
        return "search: empty query"
    ql = q.lower()
    hits = []
    db = db_path or os.path.join(ROOT, ".kit", "board_data", "board.db")
    if os.path.isfile(db):
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments') ORDER BY updated_at DESC"):
                if ql not in (raw or "").lower():
                    continue
                try:
                    doc = json.loads(raw)
                except ValueError:
                    continue
                if coll == "posts":
                    txt = str(doc.get("title") or "") + " — " + str(doc.get("body") or "")
                    idx = txt.lower().find(ql)
                    snip = txt[max(0, idx - 30): idx + 90].replace("\n", " ") if idx >= 0 else txt[:100].replace("\n", " ")
                    hits.append("[post %s] %s" % (did, snip))
                else:
                    txt = str(doc.get("text") or "")
                    idx = txt.lower().find(ql)
                    snip = txt[max(0, idx - 30): idx + 90].replace("\n", " ") if idx >= 0 else txt[:100].replace("\n", " ")
                    hits.append("[comment %s on %s] %s" % (did, doc.get("post_id") or "?", snip))
                if len(hits) >= limit:
                    break
        finally:
            conn.close()
    mem_dir = CONFIG.get("kit", {}).get("memory_dir") or ".story"
    mem_root = os.path.join(ROOT, mem_dir)
    if os.path.isdir(mem_root) and len(hits) < limit:
        for dirpath, _, files in os.walk(mem_root):
            for fn in sorted(files):
                if not fn.endswith(".md"):
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    with open(fp, encoding="utf-8", errors="replace") as fh:
                        for lineno, line in enumerate(fh, 1):
                            if ql in line.lower():
                                rel = os.path.relpath(fp, ROOT)
                                hits.append("[memory %s:%d] %s" % (rel, lineno, line.strip()[:110]))
                                if len(hits) >= limit:
                                    break
                except OSError:
                    pass
                if len(hits) >= limit:
                    break
    if not hits:
        return "search %r: 0 matches" % q
    return "\n".join(hits) + ("\n(%d match%s)" % (len(hits), "" if len(hits) == 1 else "es"))


def commit(m, msg, branch=None):
    target_branch = branch or BRANCH
    if git(m, "symbolic-ref", "--short", "HEAD").stdout.strip() != target_branch:
        raise SystemExit("kit: %s is not on branch %s; refusing to commit the copy anywhere else" % (m, target_branch))
    git(m, "add", "-A", "board")
    if git(m, "diff", "--cached", "--quiet", "--", "board").returncode == 0:
        return "nothing to commit"
    r = git(m, "commit", "-q", "-m", msg)
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0:   # CL16: a refused commit (no identity, a lock, a merge in progress) is an error, never "committed"
        raise SystemExit("kit: the commit in %s failed: %s" % (m, out[-300:] or "git exit %d" % r.returncode))
    return out or "committed"


def _usage_self():
    """CL37: a session whose project hooks do not run (started on two repos) still records its usage row: every kit
    command offers it, detached and at most once a minute (.kit/usage.py self). No model call; never in the way."""
    try:
        if not os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_USAGE_SELF") == "0":
            return
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = os.path.join(root, ".kit", "usage.py")
        if not os.path.isfile(script):
            return
        stamp = os.path.join(root, ".kit", "run", "usage", ".self")
        if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < 60:
            return
        import subprocess as _sp
        _sp.Popen([sys.executable, "-I", script, "--root", root, "self"], stdin=_sp.DEVNULL, stdout=_sp.DEVNULL,
                  stderr=_sp.DEVNULL, start_new_session=True, cwd=root)
    except Exception:
        pass


# signal: the usage ledger's rows of the last day are what resume audits; the whole ledger stays readable with
# `usage.py show --commands`
def audit_lines(n=3, hours=24):
    """M11: resume --role orchestrator: the top n manual actions where a kit command exists, from the usage ledger
    (`kit.py usage audit`), the last `hours`. [] when the ledger has none or cannot be read."""
    here = os.path.dirname(os.path.abspath(__file__))
    script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                   if os.path.isfile(p)), None)
    if not script:
        return []
    try:
        spec = importlib.util.spec_from_file_location("kit_usage_audit", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
        return mod.audit_top(mod.all_rows(ROOT), n=n, since=since, conf=mod.kit_conf(ROOT))
    except Exception:
        return []


def main(argv=None):
    _usage_self()
    _argv = sys.argv[1:] if argv is None else list(argv)
    if _argv[:2] == ["map", "flow"]:  # MAP1: run water through the map from one point (scripts/kit_map.py flow)
        return _map_flow(_argv[2:])
    if _argv and _argv[0] == "batch":  # CN1: every batch starts with a canary (.kit/canary.py, scripts/canary.py here)
        import subprocess as _sp
        here = os.path.dirname(os.path.abspath(__file__))
        script = next((p for p in (os.path.join(here, "canary.py"), os.path.join(here, "..", "scripts", "canary.py"))
                       if os.path.isfile(p)), None)
        if not script:
            print("kit.py batch: .kit/canary.py is missing (install.py --update puts it there)")
            return 1
        return _sp.call([sys.executable, "-I", script] + _argv[1:])
    if _argv and _argv[0] == "usage":  # CL37: the usage ledger lives in its own script (installed as .kit/usage.py)
        import subprocess as _sp
        here = os.path.dirname(os.path.abspath(__file__))
        script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                       if os.path.isfile(p)), None)
        if not script:
            print("kit.py usage: .kit/usage.py is missing (install.py --update puts it there)")
            return 1
        return _sp.call([sys.executable, "-I", script] + _argv[1:])
    ap = argparse.ArgumentParser(description="kit: the board's git copy and its lookups")
    ap.add_argument("--mirror", help="the copy's worktree (default $KIT_MIRROR, the config's mirror.path, or ../board-mirror)")
    ap.add_argument("--config", help="config/<project>.json (branch, stamps, owner and clerk names)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init")
    sp.add_parser("push")
    s = sp.add_parser("sync"); s.add_argument("dir"); s.add_argument("--at", required=True)
    s.add_argument("--full", action="store_true"); s.add_argument("--commit", action="store_true")
    s = sp.add_parser("mirror-sync", help="CL16: the board to its git copy (board-mirror) and pushed; --final now, else debounced in the background")
    s.add_argument("--final", action="store_true", help="now, waiting for it (end of a session)")
    s.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--db", default=None)
    s.add_argument("--no-cards", action="store_true", help="skip _dashboard and _trains (a subordinate web session)")
    s = sp.add_parser("sync-db"); s.add_argument("--db", default=None); s.add_argument("--at", default=None)
    s.add_argument("--full", action="store_true"); s.add_argument("--commit", action="store_true"); s.add_argument("--with-blobs", action="store_true")
    s.add_argument("--no-cards", action="store_true", help="skip _dashboard and _trains (subordinate web mode while local leads)")
    s = sp.add_parser("leader", help="local-leader precedence lease (board/leader.json on board-mirror): status | claim | heartbeat | release")
    s.add_argument("action", nargs="?", choices=["status", "claim", "heartbeat", "release", "turn", "state", "synced"], default="status")
    s.add_argument("--session", default=None); s.add_argument("--active-parts", type=int, default=None)
    s.add_argument("--mine", action="store_true", help="release: only a lease this session holds (end_session)")
    s.add_argument("--sig", default=None, help="synced: the occasion `leader state` named")
    s.add_argument("--no-push", action="store_true"); s.add_argument("--fetch", action="store_true"); s.add_argument("--json", action="store_true")
    s = sp.add_parser("receive"); s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s.add_argument("--branch", default=None)
    s = sp.add_parser("publish"); s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s.add_argument("--branch", default=None); s.add_argument("--db", default=None); s.add_argument("--at", default=None)
    s = sp.add_parser("diff"); s.add_argument("dump"); s.add_argument("--window", nargs=2)
    s = sp.add_parser("post"); s.add_argument("id"); s.add_argument("--head", type=int)
    s = sp.add_parser("open"); s.add_argument("--since", default="2000-01-01")
    s = sp.add_parser("since"); s.add_argument("t")
    s = sp.add_parser("session"); s.add_argument("post")
    s = sp.add_parser("reads"); s.add_argument("--at")
    s = sp.add_parser("doctor"); s.add_argument("--db", default=None); s.add_argument("--fix", action="store_true", help="repair missing add_repo, hook drift, and stale sibling portfolio paths")
    s = sp.add_parser("ledger", help="3-layer memory ledger: show|observe|decide|distil|propose|confirm|check|init")
    s.add_argument("action", choices=["show", "observe", "decide", "distil", "propose", "field", "broke", "moves", "open", "confirm", "check", "init",
                                       "fix", "kinds", "design", "scan", "cluster", "route"])
    s.add_argument("--post", default="", help="design: the step that knows most about that kind (D6: never a new step)"); s.add_argument("--train", default="")
    s.add_argument("--since", default="", help="scan: the commits after this ref (default: this branch's own)")
    s.add_argument("--keeps", default="", help="propose: exact rows that stay, under the principle"); s.add_argument("--not-for", dest="not_for", default="")
    s.add_argument("--refines", default="", help="the principle or field this one hardens; observe/decide: the live rule or decision this correction rewrites (EM5)")
    s.add_argument("--topic", default="", help="observe/decide: the topic of a rule (one live rule per topic, EM5; default: its theme)"); s.add_argument("--opens", default="", help="field: start, files:<glob>, moment:<m>")
    s.add_argument("--moment", default=""); s.add_argument("--ask", action="store_true", help="moves: one question post for all that is proposed"); s.add_argument("--deadline", default="")
    s.add_argument("target", nargs="?", default=None, help="id for confirm/propose or summary for observe/decide")
    s.add_argument("--summary", default=""); s.add_argument("--quote", default=""); s.add_argument("--source", default="")
    s.add_argument("--scope", default=None, help="all|project|role:<r>|train:<t>|files:<glob> (observe: project; propose: the rows' own)"); s.add_argument("--theme", default=""); s.add_argument("--kind", default="observation")
    s.add_argument("--enforced-by", dest="enforced_by", default="", help="test:|hook:|code:|refusal: (none: the entry is open, EM1)"); s.add_argument("--because", default=""); s.add_argument("--rejected", default="")
    s.add_argument("--check", dest="design_check", default="", help="design: the check (test:<file>[::Class.test], hook:, refusal:<file>#<text>) on main or the step's branch")
    s.add_argument("--breaks", dest="design_breaks", default="", help="design: a command that breaks what the check guards; the check must then fail")
    s.add_argument("--replaces", default=""); s.add_argument("--subsumes", default="", help="comma-separated observation/rule ids")
    s.add_argument("--min-cluster", dest="min_cluster", type=int, default=3); s.add_argument("--role", choices=list(ROLES), default=None)
    s.add_argument("--widen", action="store_true", help="propose: a scope wider than the rows'")
    s.add_argument("--by", default="", help="confirm: the id of the owner's comment or Like that says yes"); s.add_argument("--db", default=None)
    s.add_argument("--json", dest="as_json", action="store_true")
    s.add_argument("--due", action="store_true", help="route: only say whether a routing is due (exit 0 due, 1 not)")
    s.add_argument("--apply", action="store_true", help="route: record it (pending designs, pieces, the log row)")
    s.add_argument("--force", action="store_true", help="route: plan even when the counter says it is not due")
    s = sp.add_parser("attach"); s.add_argument("repo"); s.add_argument("--no-clone", action="store_true")
    s = sp.add_parser("web-env"); s.add_argument("action", nargs="?", choices=["ask"]); s.add_argument("--id", dest="env_id")
    s = sp.add_parser("branches"); s.add_argument("--delete", action="store_true")
    s = sp.add_parser("whoami"); s.add_argument("name", nargs="?", default="")
    s = sp.add_parser("compact"); s.add_argument("--days", type=int, default=30); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--no-board", action="store_true", help="post nothing: open awaits points and issues stay in memory")
    s = sp.add_parser("report"); s.add_argument("--db", default=None)
    s = sp.add_parser("portfolio"); s.add_argument("--config", dest="portfolio_config", default=None); s.add_argument("--roots", nargs="*", default=[])
    s = sp.add_parser("link", help="CL56: the one link an outside AI gets for a post (its invite: drop box, result)"); s.add_argument("post"); s.add_argument("--hours", type=float, default=72); s.add_argument("--url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("queue"); s.add_argument("--runner", default=None); s.add_argument("--for", dest="for_owner", default=None); s.add_argument("--db", default=None); s.add_argument("--unblocked", action="store_true", help="Exclude cards with unresolved blocked_by dependencies")
    s.add_argument("--gate", action="store_true", help="CL62: the start-now steps this orchestrator neither launched nor held (exit 1 when any), with the commands")
    s = sp.add_parser("search"); s.add_argument("query"); s.add_argument("--db", default=None); s.add_argument("--limit", type=int, default=25)
    s = sp.add_parser("train"); s.add_argument("target"); s.add_argument("--zoom", default=None); s.add_argument("--db", default=None); s.add_argument("--json", dest="as_json", action="store_true")
    s.add_argument("--brief", action="store_true", help="two lines a step and the current one (the default)")
    s.add_argument("--sections", nargs="*", default=None, metavar="PART", help="verdict, bars, artifacts, issues, check, breaks, handoff of these steps (none named: of all)")
    s.add_argument("--full", nargs="+", default=None, metavar="PART", help="these steps whole, with their comments, uncut")
    s = sp.add_parser("ask", help="one question post in his lane: options, default, deadline")
    s.add_argument("--title", required=True); s.add_argument("--body", default=""); s.add_argument("--option", action="append", default=[])
    s.add_argument("--default", default=""); s.add_argument("--deadline", default=""); s.add_argument("--needs", default="")
    s.add_argument("--about", default=""); s.add_argument("--train", default=""); s.add_argument("--priority", type=int, default=1)
    s = sp.add_parser("land", help="a reviewed step's branch onto the trunk"); s.add_argument("post", nargs="?", default="")
    s.add_argument("--all", action="store_true", help="G1: the owner's \"merge everything\": every step that may land, each "
                   "one without its real run named on the board first (needs --said)")
    s.add_argument("--said", default="", help="G1: his words that asked to merge everything")
    s = sp.add_parser("red", help="CL85: a suite red on main as one planned damage step"); s.add_argument("suite", nargs="*", default=[])
    s.add_argument("--main", default=""); s.add_argument("--train", default=None); s.add_argument("--list", action="store_true")
    s.add_argument("--green", action="store_true", help="RM1: these suites passed on main (--main): their open red steps close")
    s.add_argument("--db", default=None)
    s = sp.add_parser("reviewed", help="a review's verdict, with the commit it read (CL71)"); s.add_argument("post")
    s.add_argument("verdict", choices=("continue", "redirect", "stop")); s.add_argument("--review-id", required=True)
    s.add_argument("--commit", default=None, help="the commit the review read (default: its branch's tip on origin)")
    s = sp.add_parser("integrated", help="IA1: where each step stands against the trunk: on it, superseded or missing (with why)")
    s.add_argument("posts", nargs="+"); s.add_argument("--by", default=""); s.add_argument("--ref", default="HEAD")
    s.add_argument("--state", choices=INTEGRATED_STATES, default=None); s.add_argument("--commit", default="")
    s.add_argument("--why", default=""); s.add_argument("--db", default=None)
    s = sp.add_parser("landing", help="JSON: which steps may reach the trunk"); s.add_argument("--post", default=None)
    s.add_argument("--branch", default=None); s.add_argument("--mark", default=None, help="landed at this commit"); s.add_argument("--db", default=None)
    s.add_argument("--all-anyway", dest="all_anyway", default=None, help="G1: the owner's \"merge everything\" (his words): "
                   "each step held only by its pending real run is named on the board and may land")
    sp.add_parser("save", help="the work in progress to wip/<branch> now")
    s = sp.add_parser("checkpoint", help="commit in-progress work on the step's branch (never on trunk); with the post: "
                      "pushed, and the post stamped with branch, commit and time (CL17)")
    s.add_argument("post_id", nargs="?", default=None, help="the step's post: push and stamp it (CL17)")
    s.add_argument("--post", default=None); s.add_argument("-m", "--message", default=None)
    s.add_argument("--push", action="store_true"); s.add_argument("--no-push", action="store_true")
    s.add_argument("--quiet", action="store_true")
    s.add_argument("--on-step-branch", action="store_true")
    sp.add_parser("keep", help="the board here into git: committed and pushed")
    s = sp.add_parser("guide", help="a case of the orchestrator's guide (no case: their list)"); s.add_argument("case", nargs="?", default=None)
    s = sp.add_parser("fresh", help="CL53: fetch origin; say when this checkout is behind its trunk or on a stale branch, "
                      "and move the trunk forward when that loses nothing (once a session; --again: now)")
    s.add_argument("--session", default=None); s.add_argument("--again", action="store_true")
    s = sp.add_parser("resume"); s.add_argument("--db", default=None); s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s.add_argument("--session", default=None, help="your session id: resume flags an _orchestrator post naming another")
    s.add_argument("--role", choices=list(ROLES), default=None, help="what that role needs, nothing else (CL32)")
    s.add_argument("--post", default=None, help="--role part|review: the step's post (default: this branch's)")
    s.add_argument("--full", action="store_true", help="the whole resume, not only what changed since this session's last one (M5)")
    s.add_argument("--redo", action="store_true", help="LS2: first, this week's redo by cause (resume no longer opens with it; "
                   "a repeat of a counted cause is said just in time)")
    s = sp.add_parser("lessons", help="the lessons a role needs (--role), or `check`: refuse untagged lessons and "
                      "lessons only a project doc holds")
    s.add_argument("action", nargs="?", choices=["list", "check", "replace", "keep", "review"], default="list")
    s.add_argument("ids", nargs="*", default=[], help="replace: the one that wins, then the one that goes; keep: the one still true")
    s.add_argument("--role", choices=list(ROLES)); s.add_argument("--files", nargs="*", default=None)
    s.add_argument("--days", type=int, default=None, help="check/review: unconfirmed for more than this (kit.memory.review_days)")
    s.add_argument("--post", action="store_true", help="review: the list as one question post on the board")
    s.add_argument("--ask", action="store_true", help="check: one question post: which one of each pair wins")
    s.add_argument("--enforced", action="store_true", help="list: also the lessons a check enforces, which resume and a plain "
                   "list count in one line instead of printing (EM6)")
    s.add_argument("--db", default=None)
    s = sp.add_parser("lesson", help="add a lesson to the memory, tagged with its roles")
    s.add_argument("action", choices=["add"]); s.add_argument("id"); s.add_argument("--roles", required=True)
    s.add_argument("--title", required=True); s.add_argument("--text", required=True)
    s.add_argument("--files", default=""); s.add_argument("--from", dest="frm", default="")
    s.add_argument("--replaces", default="", help="the lesson or ledger entry this one replaces: it goes to the archive")
    s.add_argument("--check", default="", help="what enforces it: test:<file>[::Class.test] | hook:<name> | code:<file>[#text] | "
                   "refusal:<file>#<text> (`;` between several); without it the lesson is unchecked and a check is proposed")
    s = sp.add_parser("map", help="the map: its domain modules, each anchor resolved live (`<domain>` for one; --check [domain]: "
                      "fails only on a name no longer there); --build: the generated cards and join checks")
    s.add_argument("domains", nargs="*"); s.add_argument("--build", action="store_true")
    s.add_argument("--root", default=None); s.add_argument("--out", default=None); s.add_argument("--config", dest="map_config", default=None)
    s.add_argument("--home", default=None); s.add_argument("--memory-dir", default=None)
    s.add_argument("--check", action="store_true"); s.add_argument("--check-external", action="store_true")
    s.add_argument("--no-network", action="store_true"); s.add_argument("--write-workflow", action="store_true")
    s.add_argument("--add-external", default=None); s.add_argument("--confirm", default=None); s.add_argument("--date", default=None)
    s.add_argument("--no-generators", action="store_true")
    s.add_argument("--steps", type=int, default=0, help="M3: how many of the last N steps' changed files the map covers")
    s = sp.add_parser("commands", help="the kit's commands: the topics, or those a word finds (`all`)")
    s.add_argument("word", nargs="?", default=None)
    s = sp.add_parser("adopt", help="once: give every post made before the kit's trains its train (from its part)")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--db", default=None)
    s = sp.add_parser("artifact", help="an Artifact board (CL91, no sync layer): post <id> (your post's pinned write) | "
                      "read (the board read a session starts from, then what it saved into the local copy) | "
                      "where (the url and collection prefix every write uses: `<prefix>posts`)")
    s.add_argument("action", choices=["post", "read", "where"]); s.add_argument("args", nargs="*")
    s.add_argument("--again", action="store_true", help="post: after REFUSED TWICE, re-read once more")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("reconcile", help="the board here vs its git copy: the newer copy of each post and comment wins")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None); s.add_argument("--branch", default=None)
    s.add_argument("--db", default=None); s.add_argument("--no-push", action="store_true")
    s = sp.add_parser("cards", help="rebuild \"Where we are\" and the trains if they differ from the posts; one line, "
                      "with the sessions to archive (no agent)")
    s.add_argument("--db", default=None)
    s = sp.add_parser("trains", help="a train is one goal: new <id> --goal, close <id> --why, or list them")
    s.add_argument("action", nargs="?", choices=["list", "new", "close"], default="list"); s.add_argument("train", nargs="?")
    s.add_argument("--goal", default=""); s.add_argument("--why", default=""); s.add_argument("--db", default=None)
    s = sp.add_parser("capacity", help="the device's session cap (.kit/device.py): --gate exits 1 when no slot is free")
    s.add_argument("--gate", action="store_true"); s.add_argument("--json", action="store_true")
    s = sp.add_parser("launch", help="start a part: its post in progress + Trains row running, then claude --bg (CLI), "
                      "invoke_subagent (agy), or the create_session call (web)")
    s.add_argument("post"); s.add_argument("--session-id", default=None, help="web: the id create_session returned")
    s.add_argument("--web", action="store_true", default=None); s.add_argument("--cli-run", dest="web", action="store_false")
    s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s.add_argument("--model", default=None); s.add_argument("--reset", action="store_true")
    s.add_argument("--take", action="store_true", help="the step's other session ended (checked) or its person agreed: take it over")
    s.add_argument("--anyway", default=None, help="R6: launch out of the queue's order; the reason is recorded on the post")
    s.add_argument("--continue", dest="cont", action="store_true", help="CL17: a crashed part, again on its own branch "
                   "(its work and checkpoints), told to continue from the checklist in its post")
    s.add_argument("--why", default="", help="CL89: why a step is launched again (its redo row's cause; none: the kit)")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None); s.add_argument("--json", action="store_true")
    s.add_argument("--post-file", default=None, help=argparse.SUPPRESS)
    s = sp.add_parser("claim", help="this orchestrator takes steps: its address on each post, their parts and reviews report to it "
                      "(CL49); several posts or --all-running: one Artifact read and one batch write for all (CB1)")
    s.add_argument("post", nargs="*"); s.add_argument("--all-running", action="store_true", help="every running step on the board")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s.add_argument("--json", action="store_true")
    s = sp.add_parser("acted", help="M16: what you did with a review's finding (a message to its part, or dropped: why); the Stop gate counts it")
    s.add_argument("review_id"); s.add_argument("--how", default=""); s.add_argument("--db", default=None)
    s = sp.add_parser("hold", help="CL62: do not launch this start-now step yet, and say why (on the post, in resume, to the owner)")
    s.add_argument("post"); s.add_argument("--why", default=""); s.add_argument("--release", action="store_true")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("redo", help="CL89: the redo log: show the rows by cause / refused|passed a command for a step (the "
                      "kit calls these itself: done, launch --continue; `sync` and `push` rows are older: CL91 removed artifact sync and the "
                      "pre-push hook refuses nothing since 854a059d) / relaunch / raise: hand each cause hit twice with no step on the board / reclassify: rows filed under an old kind")
    s.add_argument("action", choices=["show", "refused", "passed", "relaunch", "raise", "reclassify", "jit", "link"]); s.add_argument("--post", default="")
    s.add_argument("--cause", default="", help="jit: \"<fault>: <kind>\"; prints its line once a session, or nothing (LS2); link: the cause a step covers (CU1)")
    s.add_argument("--session", default=None, help="jit: the session the line is said to")
    s.add_argument("--cmd", dest="redo_cmd", default="done", choices=["done", "sync", "push"]); s.add_argument("--why", default="")
    s.add_argument("--days", type=int, default=7); s.add_argument("--db", default=None); s.add_argument("--json", action="store_true")
    s = sp.add_parser("breach", help="BL1: every breach of a session, read from its transcript: scan (each one a redo row, "
                      "fault its own) / show")
    s.add_argument("action", choices=["scan", "show"]); s.add_argument("post", nargs="?", default="")
    s.add_argument("--transcript", default=None, help="scan: a .jsonl transcript, a list_events page or a directory of them")
    s.add_argument("--self", dest="self_", action="store_true", help="scan: this session's own transcript")
    s.add_argument("--session", default=None); s.add_argument("--role", default="part",
                                                              choices=["part", "orchestrator", "review", "clerk", "session"])
    s.add_argument("--write", action="store_true", help="scan: write each new breach as a redo row")
    s.add_argument("--days", type=int, default=7); s.add_argument("--db", default=None); s.add_argument("--json", action="store_true")
    s = sp.add_parser("loop", help="LG1: a part stopped by a loop reports it (kind and evidence in its post, branch pushed, one line "
                                   "for the orchestrator); the orchestrator records its decision with --decide")
    s.add_argument("post"); s.add_argument("--kind", default=""); s.add_argument("--why", default="")
    s.add_argument("--evidence", action="append", default=[]); s.add_argument("--decide", default="")
    s.add_argument("--note", default=""); s.add_argument("--no-push", action="store_true")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None); s.add_argument("--json", action="store_true")
    s = sp.add_parser("unreached", help="a part's report did not reach its orchestrator: its post says so, every resume lists it (CL49)")
    s.add_argument("post"); s.add_argument("--why", default=""); s.add_argument("--board-url", default=None)
    s.add_argument("--token", default=None); s.add_argument("--json", action="store_true")
    sp.add_parser("permission-mode", help="the permission mode the kit starts Claude Code sessions in")
    s = sp.add_parser("sessions", help="CL64: `record` list_sessions' JSON (a file, or stdin) so resume shows each web "
                      "part by its status_bucket for 30 min; `show` the record")
    s.add_argument("action", choices=["record", "show"]); s.add_argument("--file", default=None)
    s = sp.add_parser("sub", help="a step's pieces, lines on its post: by number or title"); s.add_argument("post"); s.add_argument("title", nargs="+")
    s.add_argument("--why", default="", help="why a piece the task names is dropped"); s.add_argument("--known", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--status", default="open"); s.add_argument("--was", default="", help="its title until now"); s.add_argument("--db", default=None)
    s = sp.add_parser("form", help="a step's result as a file, half filled: fill it, `done` sends and checks it"); s.add_argument("post")
    s.add_argument("--doing", default="", help="turn 1: the step is in progress, in this session's name"); s.add_argument("--db", default=None)
    s = sp.add_parser("done"); s.add_argument("post"); s.add_argument("--db", default=None)
    s = sp.add_parser("intent", help="CL76: the form's `## intent` onto the post, before any code"); s.add_argument("post"); s.add_argument("--db", default=None)
    s = sp.add_parser("goal-test", help="G1: run a step's [goal] case's tests and record whether they read real data, on the post")
    s.add_argument("post"); s.add_argument("--db", default=None); s.add_argument("--no-record", action="store_true")
    s = sp.add_parser("pair"); s.add_argument("post"); s.add_argument("--answer", default=None); s.add_argument("--db", default=None)
    s = sp.add_parser("sections"); s.add_argument("--db", default=None)
    s = sp.add_parser("step", help="the train is the task list: new | start | complete | drop")
    s.add_argument("action", choices=["new", "start", "complete", "gate", "drop", "open", "differs", "find", "prompt"]); s.add_argument("post", nargs="?")
    s.add_argument("--train"); s.add_argument("--part"); s.add_argument("--title", default="")
    s.add_argument("--task", default=""); s.add_argument("--task-file"); s.add_argument("--parent")
    s.add_argument("--source", action="append", default=[]); s.add_argument("--model")
    s.add_argument("--no-review", action="store_true"); s.add_argument("--db", default=None)
    s.add_argument("--land-bg", action="store_true", help="SW1 (complete): the land runs in a process of its own, its "
                   "result in .kit/run/land/<post>.json (the task hook relays it)")
    s.add_argument("--milestone", action="store_true", help="SW1: a milestone step: its own review at completion under "
                   "kit.review.auto milestone (the default); on an existing step, makes it one")
    s.add_argument("--keep-whole", default=None, help="why a step the split check flags must stay one part (recorded)")
    s.add_argument("--keep-train", default=None, help="why a step goes on a train the train check refuses (recorded)")
    s.add_argument("--damage", default=None, help="R6: what was lost or put at risk, and who found it (a review, a done, "
                   "the owner): the step goes to the top of the queue")
    s.add_argument("--after", action="append", default=[], help="R6: a part this step waits on (it builds on its work)")
    s.add_argument("--no-after", default=None, help="M16: why this step does not wait on the open steps its words name "
                   "(recorded on the post); without it such a step new is refused")
    s.add_argument("--kind", choices=["bug", "feature"], default=None, help="R6: when the task's words do not say it")
    s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s.add_argument("--board", default=None, help="an attached board's id (repos/<id>/ in the Artifact): the step goes "
                   "on its train (default: this board, or the one attached board that holds the train)")
    s = sp.add_parser("review"); s.add_argument("post", nargs="?"); s.add_argument("--train", default=None)
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--force", action="store_true"); s.add_argument("--db", default=None)
    s.add_argument("--session-id", default=None, help="web: the review's session, once create_session answered")
    s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s = sp.add_parser("welcome")
    s.add_argument("--runtime", choices=WELCOME_RUNTIMES, default=None)
    s.add_argument("--post", action="store_true", help="Post welcome-<runtime>-1 under _orchestrator (idempotent)")
    s.add_argument("--board-url", default=None)
    s.add_argument("--token", default=None)
    s.add_argument("--project", default=None)
    s.add_argument("--memory-dir", default=None)
    s.add_argument("--launcher", dest="launcher", default=None, help="Override one-word launcher command")
    s.add_argument("--talk", default=None)
    s.add_argument("--at", default=None)
    a = ap.parse_args(argv)
    if a.config:
        configure(a.config)
    elif os.path.exists(os.path.join(ROOT, ".kit", "config.json")):  # an installed kit: <project>/.kit/kit.py
        configure(os.path.join(ROOT, ".kit", "config.json"))
    if a.cmd != "fresh" and not getattr(a, "db", None) and _rule("artifact_steps"):
        board_up("kit.py " + str(a.cmd))
    if a.cmd == "fresh":
        sess = a.session
        if not sess and not sys.stdin.isatty():      # a SessionStart line of its own: Claude Code's payload on stdin
            try:
                sess = str((json.loads(sys.stdin.read() or "{}") or {}).get("session_id") or "") or None
            except (ValueError, OSError, AttributeError):
                sess = None
        lines, _ = checkout_fresh() if a.again and _rule("checkout_refetch") else checkout_fresh_once(session=sess)
        if lines:
            print("\n".join(lines))
        return 0
    if a.cmd == "resume" and not getattr(a, "db", None):
        # CL53: before anything else, this checkout is on the newest code (or the first line says why not)
        try:
            lines, _ = checkout_fresh_once(session=getattr(a, "session", None))
        except Exception as e:  # noqa: BLE001 - M15: said, never swallowed (the rest of resume still runs)
            lines = ["## FIRST: the check that this checkout is on the newest code failed: %s" % e]
        if lines:
            print("\n".join(lines) + "\n")
    m = mirror_dir(a)
    if a.cmd in STALE_GATED and not getattr(a, "db", None):   # --db: a named database, not the Artifact's copy
        # CL91: what the session's reads saved goes into the local copy first; then, if this copy was not read lately,
        # the one board read to make (filtered, bounded, to files), and this command again
        if artifact_here() and _read_files():
            with contextlib.suppress(Conflict, OSError, ValueError, urllib.error.URLError):
                artifact_ingest()
        why = stale_copy()
        if why:
            if a.cmd == "resume" and getattr(a, "role", "") == "part" and getattr(a, "post", None):
                # a part starts before its board is read here: its task is in git, and how to read the board is in how it works
                print("\n".join(part_prompt(a.post, {})) + "\n\n## The board here")
            try:
                calls = read_calls()
            except Exception:
                calls = []
            print("READ FIRST: %s. Make these %d ArtifactData call(s), exactly as printed (filtered, to files):\n" % (
                why, len(calls)))
            print(calls_text(calls, "this command again (it takes what they saved into the local copy; "
                                    "KIT_STALE_OK=1 reads the old copy anyway)."), end="")
            return 3
    if a.cmd == "resume":
        rc = _startup_guard(a, m)                     # M15: no git or no board here is said, and the command stops
        if rc:
            return rc
    if a.cmd == "init":
        msg = init(m); print(msg)
        return 1 if msg.startswith("FAILED") else 0
    if a.cmd == "push":
        r = git(m, "push", "-u", "origin", BRANCH)
        print((r.stdout + r.stderr).strip() or "pushed"); return r.returncode
    if a.cmd == "sync":
        with _sync_lock(m):
            r = sync(m, a.dir, a.at, a.full)
            print("sync %s: posts %d written, %d removed; comments %d new, %d changed, %d removed" % ((a.at,) + r))
            if a.commit:
                print(commit(m, "kit sync %s%s" % (a.at, " (full)" if a.full else "")))
        return 0
    if a.cmd == "mirror-sync":
        if a.worker:
            return mirror_sync_worker(m)
        if not a.final:
            mirror_sync_soon(db_path=a.db)
            print("mirror-sync: queued (debounced, in the background; log .kit/run/mirror-sync.log)")
            return 0
        if not _ms_enabled():
            print("mirror-sync: off here (KIT_MIRROR_SYNC=0, a test run, or mirror.auto false)")
            return 0
        res = mirror_sync_now(m, db_path=a.db, no_cards=True if a.no_cards else None)
        _ms_record(res, quiet=True)
        print("mirror-sync: %s%s" % ("" if res.get("ok") else "NOT DONE: ", res.get("why")))
        return 0                                   # never blocks the caller on the network; the line says it
    if a.cmd == "sync-db":
        at_val = a.at or zstamp(datetime.now(timezone.utc))
        with _sync_lock(m):
            r = sync_db(m, db_path=a.db, at=at_val, full=a.full, with_blobs=a.with_blobs, no_cards=a.no_cards)
            print("sync-db %s: posts %d written, %d removed; comments %d new, %d changed, %d removed" % ((at_val,) + r))
            if a.commit:
                print(commit(m, "kit sync-db %s%s" % (at_val, " (full)" if a.full else "")))
        return 0
    if a.cmd == "leader":
        if a.action in ("claim", "heartbeat"):
            res = leader_claim(m, session_id=a.session, active_parts=a.active_parts, push=not a.no_push)
            if not res.get("ok"):
                print(res["error"])
                return 1
        elif a.action == "release":
            res = leader_release(m, push=not a.no_push, mine=(a.session or whoami() or "") if a.mine else None)
            if a.mine and not res.get("released"):
                print("leader: %s" % res.get("note"))
                return 0
        elif a.action == "turn":
            res = leader_turn(m, session=a.session, push=not a.no_push)
            print("leader turn: %s%s" % (res.get("action"), (" (%s)" % res["note"]) if res.get("note") else ""))
            if res.get("push_error"):
                print("leader: NOT pushed: %s" % res["push_error"])
            return 0
        elif a.action == "state":
            st = artifact_sync_state(m)
            st = dict(st, role=_rule("leader_role"), active=bool(st["leader"].get("active")),
                      local_running=[p for p, _ in st["local_running"]])
            print(json.dumps(st, ensure_ascii=False, default=str))
            return 0
        elif a.action == "synced":
            res = leader_synced(m, sig=a.sig if a.sig is not None else artifact_sync_state(m)["sig"], push=not a.no_push)
        else:
            res = read_leader(m, fetch=a.fetch)
        if res.get("push_error"):
            print("leader: NOT pushed to origin/%s: %s" % (BRANCH, res["push_error"]))
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        elif res.get("active"):
            print("leader: local (%s on %s, heartbeat %sm ago, ttl %dm; web runs subordinate git-only, Artifact sync paused)" % (
                res.get("platform") or "local", res.get("device") or "?", res.get("age_min"), res.get("ttl_minutes") or LEADER_TTL_MIN))
        elif res.get("artifact_sync_due"):
            print("leader: none (local released %s; Artifact sync due)" % (res.get("released_at") or "?"))
        elif res.get("stale"):
            print("leader: stale (local heartbeat %sm ago > %dm ttl; web may resume Artifact sync)" % (
                res.get("age_min"), res.get("ttl_minutes") or LEADER_TTL_MIN))
        else:
            print("leader: none (single/web mode)")
        return 0
    if a.cmd == "map":
        mark_read("map")
        return _map_cmd(a)
    if a.cmd == "whoami":
        print(whoami(a.name))
        return 0
    if a.cmd == "branches":
        out, rc = merged_branches(delete=a.delete)
        print(out)
        return rc
    if a.cmd == "web-env":
        out, rc = web_env_cmd(a.action, a.env_id)
        print(out)
        return rc
    if a.cmd == "attach":
        out, rc = attach_repo(a.repo, clone=not a.no_clone)
        print(out)
        return rc
    if a.cmd == "doctor":
        out, rc = doctor(m, db_path=a.db, fix=a.fix)
        print(out)
        return rc
    if a.cmd == "ledger":
        led = _load_ledger_mod()
        if led is None:
            print(json.dumps({"error": "ledger.py not found in .kit/ or kit/"}))
            return 1
        mdir = _resolve_memory_dir()
        if a.action == "init":
            res = led.init_ledger(mdir)
        elif a.action == "show":
            if a.role:
                lines = led.format_resume(mdir, a.role, kit_root=ROOT)
                print("\n".join(lines).strip() or "(empty ledger for role %s)" % a.role)
                return 0
            entries = led.load_entries(mdir, kit_root=ROOT)
            if a.as_json:
                print(json.dumps(entries, indent=2, ensure_ascii=False))
            else:
                print(led.render_ledger(entries) if entries else "(empty ledger)")
            return 0
        elif a.action in ("observe", "decide"):
            kind = "decision" if a.action == "decide" else a.kind
            summary = a.summary or a.target or ""
            res = observe_rule(led, mdir, summary, kind, a)
        elif a.action == "fix":                          # M10: one fix, its kind
            res = led.record_fix(mdir, a.theme or a.kind if a.kind != "observation" else a.theme, a.summary or a.target or "", a.source, quote=a.quote)
        elif a.action == "kinds":
            st = design_steps(a.db)
            res = {"fixes": led.fix_kinds(mdir, kit_root=ROOT, steps=st, root=ROOT), "rules": led.owner_rules(mdir, kit_root=ROOT, steps=st, root=ROOT),
                   "decisions": [{"id": d["id"], "summary": d["summary"], "check": d["check"], "files": d["files"]} for d in led.decisions(mdir, kit_root=ROOT)]}
        elif a.action == "scan":
            res = scan_fix_commits(since=a.since or None)
        elif a.action == "cluster":                      # EM3 layer 1: session end, no model call
            res = led.cluster(mdir)
            if not a.as_json:
                print("cluster: %s%s" % ("filed new entries; " if res.get("wrote") else "", ("routing due: " + res["due"]) if res["due"] else "no routing due"))
                return 0
        elif a.action == "route":                        # EM3 layer 2: the kit-route agent's command
            if a.due:
                c = led.routing_counter(mdir)
                print(ROUTE_AGENT_LINE % c["due"] if c["due"] else "route: not due")
                return 0 if c["due"] else 1
            res = memory_route(apply=a.apply, db_path=a.db, force=a.force)
            if not a.as_json:
                print(route_line(res))
                for x in res.get("send") or []:
                    print("then: " + x)
                return 1 if res.get("error") else 0
        elif a.action == "design":
            res = plan_design(a.target or a.theme, post=a.post, train=a.train, db_path=a.db, check=a.design_check,
                              breaks=a.design_breaks)
        elif a.action == "distil":
            res = {"clusters": led.distil_candidates(mdir, min_cluster=a.min_cluster)}
        elif a.action == "propose":
            sub_ids = [x.strip() for x in a.subsumes.split(",") if x.strip()]
            res = led.propose_principle(mdir, a.summary or a.target or "", sub_ids, scope=a.scope, theme=a.theme, widen=a.widen,
                                        keeps=[x.strip() for x in a.keeps.split(",") if x.strip()], not_for=a.not_for, refines=a.refines)
        elif a.action == "field":
            res = led.propose_field(mdir, a.summary or a.target or "", [x.strip() for x in a.subsumes.split(",") if x.strip()], a.theme, a.opens,
                                    not_for=a.not_for, refines=a.refines)
        elif a.action == "broke":
            res = led.broke(mdir, a.target or "", a.source)
        elif a.action == "open":
            print(field_text(a.moment or a.target or "", a.role or "part") or "(no field opens then)")
            return 0
        elif a.action == "moves" and a.ask:
            prop = [e for e in led.load_entries(mdir) if e["status"] == "proposed" and e["kind"] in ("principle", "field")]
            if not prop:
                res = {"error": "nothing is proposed: `kit.py ledger moves`, then propose or field"}
            else:
                body = "\n".join("- **%s** (%s, from %s%s%s): %s" % (e["id"], e["kind"], ", ".join(e["subsumes"]), ("; keeps exactly " + ", ".join(e["keeps"])) if e.get("keeps") else "",
                                  ("; opens at " + e["opens"]) if e.get("opens") else "", e["summary"]) for e in prop)
                res = ask("Your rules: %d proposed move(s)" % len(prop), "Nothing loads differently until you say yes.\n\n" + body,
                          ["Leave them", "Yes to all"], "Leave them", a.deadline, needs="direction", priority=3)
        elif a.action == "moves":
            res = {"moves": led.moves(mdir, min_cluster=a.min_cluster)}
        elif a.action == "confirm":
            why = _not_his_yes(m, a.by, db_path=a.db)
            res = {"error": why} if why else led.confirm_principle(mdir, a.target or "", a.by, summary=a.summary or None)
        else:   # check
            res = led.check_ledger(mdir, root=ROOT)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 1 if res.get("error") or res.get("ok") is False else 0
    if a.cmd == "compact":
        print(compact_memory(days=a.days, dry_run=a.dry_run, board=False if a.no_board else None))
        return 0
    if a.cmd == "report":
        print(report_metrics(m, db_path=a.db), end="")
        return 0
    if a.cmd == "portfolio":
        print(portfolio_summary(config_path=a.portfolio_config, roots=a.roots), end="")
        return 0
    if a.cmd == "queue" and a.gate:                     # CL62: what the orchestrator's Stop hook asks
        allp = _all_posts(a.db)
        allc = _all_comments(a.db)
        txt = "\n\n".join(x for x in (unacted_refusal(unacted_reviews(allp, allc, trunk_messages())),
                                        start_now_refusal(start_now_unlaunched(allp)), design_gate("stop")) if x)
        print(txt or "OK: every start-now step is launched or held, every review finding acted on.")
        return 1 if txt else 0
    if a.cmd == "acted":
        r = acted(a.review_id, a.how, db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd == "hold":
        r = hold(a.post, why=a.why, release=a.release, url=a.board_url, token=a.token)
        if not r.get("ok"):
            print("Not held: %s" % r.get("error"))
            return 1
        print("released: %s goes back in the queue" % a.post if a.release else
              "held: %s (%s); resume, the queue and the board show it" % (a.post, (r["data"].get("held") or {}).get("why")))
        if r.get("post_calls"):
            print(r["post_calls"], end="")
        return 0
    if a.cmd == "link":
        r = outside_link(a.post, a.url, a.token, hours=a.hours)
        if r.get("error"):
            print(r["error"])
            return 1
        print(r["link"] + (("\nWarning: " + r["warning"]) if r.get("warning") else ""))
        return 0
    if a.cmd == "queue":
        if not a.runner and not a.for_owner:          # R6: the steps, ranked, each place with its why
            posts = _all_posts(a.db)
            fl = facts_lines(follow_facts(posts, _alive_for()))    # BT1: a dead session is never counted running
            print(queue_text(posts), end="")
            if fl:
                print("\n".join(fl))
            qcards = queue_cards(m, db_path=a.db, unblocked_only=a.unblocked)
            if not qcards.endswith(": 0 open cards"):
                print("\n# Cards for a runner or a person\n" + qcards)
            return 0
        print(queue_cards(m, runner=a.runner, for_owner=a.for_owner, db_path=a.db, unblocked_only=a.unblocked))
        return 0
    if a.cmd == "search":
        print(search_all(a.query, db_path=a.db, limit=a.limit))
        return 0
    if a.cmd == "step":
        if a.action == "new":
            if not a.train or not a.part:
                print(json.dumps({"error": "step new needs --train and --part"}))
                return 2
            task = a.task
            if a.task_file:
                with open(a.task_file, encoding="utf-8") as fh:
                    task = fh.read()
            res = step_new(a.train, a.part, a.title or a.part, task=task, parent=a.parent, sources=a.source,
                           model=a.model, review=not a.no_review, db_path=a.db, cli=a.cli, board=a.board, keep_whole=a.keep_whole, keep_train=a.keep_train,
                           damage=a.damage, after=a.after, kind=a.kind, no_after=a.no_after, milestone=a.milestone)
        elif a.action == "open":
            res = {"steps": step_open(a.db)}
        elif a.action == "find":
            res = step_find(a.part or a.post, a.train, db_path=a.db)
        elif not a.post:
            res = {"error": "step %s needs a post id" % a.action}
        elif a.action == "differs":
            res = step_differs(a.post, a.task, db_path=a.db)
        elif a.action == "start":
            res = step_start(a.post)
        elif a.action == "drop":
            res = step_drop(a.post, db_path=a.db)
        elif a.action == "prompt":     # CL54: the prompt generated from the post, committed (agy, a step done by hand)
            p = _get_post(a.post, db_path=a.db)
            res = sync_step_prompt(a.post, p, cli=a.cli) if isinstance(p, dict) else {"error": "no post %s" % a.post}
            res["post"] = a.post
        elif a.action == "gate":
            why = step_gate(a.post, db_path=a.db)
            res = {"post": a.post, "ok": not why, "why": why}
        else:
            res = step_complete(a.post, db_path=a.db, cli=a.cli, land_bg=a.land_bg)
        print(json.dumps(res, ensure_ascii=False))
        bad = res.get("error") or res.get("ok") is False
        if not bad and a.action in ("new", "start", "complete", "drop") and not res.get("artifact_write"):
            mirror_sync_soon(db_path=a.db)         # CL16: the git copy follows every step change
        return 1 if bad else 0
    if a.cmd == "sections":
        print(sections(db_path=a.db))
        return 0
    if a.cmd == "sessions":
        if a.action == "show":
            rec = web_record()
            print(json.dumps(rec, indent=1) if rec else "no list_sessions record under %d min old: %s" % (LIFE_MIN, WEB_CHECK))
            return 0
        try:
            text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.read()
        except OSError as e:
            print("sessions record: cannot read %s (%s): nothing written" % (a.file, e))
            return 1
        rc, msg = sessions_record(text)
        print(msg)
        return rc
    if a.cmd == "permission-mode":
        print(permission_mode())
        return 0
    if a.cmd == "sub":
        res = subtask(a.post, a.title, a.status, was=a.was, db_path=a.db, why=a.why, known=a.known)
        print(json.dumps(res, ensure_ascii=False))
        if not res.get("error") and a.status == "done" and artifact_here() and not a.db:
            # the owner, 2026-12-01: a finished piece is on the board at once, never only in this copy until `done`
            try:
                print(artifact_post(a.post)[0], end="")
            except Exception as e:  # noqa: BLE001 - said, never silent
                print("NOT SENT: %s: run `python3 -I .kit/kit.py artifact post %s`" % (e, a.post))
        return 1 if res.get("error") else 0
    if a.cmd == "checkpoint":
        res = checkpoint(post=a.post_id or a.post, message=a.message, push=(a.push or bool(a.post_id)) and not a.no_push,
                         quiet=a.quiet, on_step_branch=a.on_step_branch, stamp=bool(a.post_id))
        if not a.quiet:
            print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if a.cmd == "form":
        rc, msg = form(a.post, doing=a.doing, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "goal-test":
        rc, res = goal_test(a.post, db_path=a.db, record=not a.no_record)
        print(goal_test_text(a.post, res))
        return rc
    if a.cmd == "intent":
        rc, msg = post_intent(a.post, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "done":
        ft = field_text("report")                         # before its verdict: what a report must be, while it can change
        if ft:
            print(ft + "\n")
        rc = _startup_guard(a, m)                         # M15: no git or no board is said, never "no such post"
        if rc:
            return rc
        rc, msg = done(a.post, db_path=a.db)
        print(msg)
        if artifact_here() and not a.db:
            # NL1: done sends its own post: its one write is the last thing it prints, never a "post, then done again"
            try:
                print("\n" + artifact_post(a.post)[0], end="")
            except Exception as e:  # noqa: BLE001 - said, never silent
                print("NOT SENT: %s: run `python3 -I .kit/kit.py artifact post %s`" % (e, a.post))
        if rc == 0:
            mirror_sync_soon(db_path=a.db)         # CL16
        return rc
    if a.cmd == "pair":
        rc, msg = pair(a.post, answer=a.answer, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "review":
        if not a.post and not a.train:
            print("kit.py review <post> | --train <train>")
            return 2
        if a.session_id and (a.post or a.train):
            # a train review's session goes on its train's post (_train-<train>), never on a step's post (2026-11-30: three
            # train reviews were recorded on the train's newest post)
            target = a.post if a.post and not a.train else "_train-" + a.train
            ok = _board_write("update", "posts", target, {"review_started": _now_z(), "review_session": a.session_id})
            print("review of %s: %s" % (target, "started (session %s)" % a.session_id if ok else "NOT RECORDED: the board did not take it"))
            return 0 if ok else 1
        rc, msg = review(a.post, train=a.train, dry_run=a.dry_run, force=a.force, db_path=a.db, cli=a.cli)
        print(msg)
        return rc
    if a.cmd == "artifact":
        if not _rule("artifact_steps") and not os.environ.get("KIT_ARTIFACT_ON_COMPUTER"):
            # CL51 / R5: the Artifact is Claude Code web's alone (PLATFORM_RULES['artifact_steps'])
            print("not on a computer: the Artifact is the Claude Code web session's. Here the local board is the board "
                  "(the git copy, board-mirror, carries it).")
            return 2
        if a.action == "where":
            # the kit-cards agent wrote Harmonize's top-level posts/_dashboard from the kit repo (prefix ignored)
            b = attached_board()
            if not b:
                print("no Artifact board here (no kit.artifact and no claude.ai board_url)")
                return 1
            print("url %s\nprefix %s\nposts %sposts\ncomments %scomments" % (b["url"], b["prefix"] or "(none)",
                                                                       b["prefix"], b["prefix"]))
            return 0
        try:
            if a.action == "post":
                if not a.args:
                    print("kit.py artifact post <post id>... [--again]")
                    return 2
                txt, _ = artifact_posts(a.args, url=a.board_url, token=a.token, again=a.again)   # CB1: one batch
                print(txt, end="")
                return 1 if txt.startswith("REFUSED TWICE") else 0
            if a.action == "read":
                if _read_files():
                    r = artifact_ingest(url=a.board_url, token=a.token)
                    print("Read into the local copy: %d taken, %d merged field by field (changed here too)." % (
                        r["taken"], r["merged"]))
                    return 0
                print(calls_text(read_calls(token=a.token), "`python3 -I .kit/kit.py artifact read` again (it takes "
                                                            "what they saved into the local copy)."), end="")
                return 0
        except (Conflict, urllib.error.URLError, OSError) as e:
            print("artifact %s: NOT DONE (%s)" % (a.action, e))
            return 1
        return 0
    if a.cmd == "reconcile":
        try:
            with _sync_lock(m) if os.path.isdir(m) else contextlib.nullcontext():
                r = reconcile(m, url=a.board_url, token=a.token, branch=a.branch, db_path=a.db, push=not a.no_push)
        except (Conflict, urllib.error.URLError, OSError) as e:
            print("reconcile: NOT DONE (%s); the board here is unchanged." % e)
            return 1
        print("Board vs git: %s; %d from git (newer there), %d new from git, %d kept from here (newer here); %s."
              % (r["status"], r["from_git"], r["added"], r["kept_here"], r.get("git", "")))
        return 0
    if a.cmd == "ask":
        res = ask(a.title, a.body, a.option, a.default, a.deadline, a.needs, a.about, a.train, a.priority)
        print(json.dumps(res, ensure_ascii=False))
        print(field_text("ask", "orchestrator"), file=sys.stderr)
        return 1 if res.get("error") else 0
    if a.cmd in ("launch", "land") and not getattr(a, "session_id", None):
        gate = design_gate(a.cmd)
        if gate:
            print(gate)
            return 1
    if a.cmd in ("launch", "land"):
        rc = _startup_guard(a, m)                     # M15: after the refusals that need neither git nor the board
        if rc:
            return rc
    if a.cmd == "reviewed":
        r = reviewed(a.post, a.verdict, a.review_id, a.commit)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd == "red":
        if a.list:
            rows = red_steps(_all_posts(a.db))
            print("\n".join("%s %s" % (pid, suite) for pid, suite, _ in rows) or "no suite red on main on the board")
            return 0
        if a.green:
            closed = red_close_green(_all_posts(a.db), a.suite, a.main)
            print("\n".join("red on main: closed %s (%s passed on main)" % c for c in closed) or "red on main: no open step for these")
            return 0
        r = red_step(a.suite[0] if a.suite else "", a.main, a.train, db_path=a.db)
        if r.get("error"):
            print("red on main: step NOT recorded: %s" % r["error"])
            return 1
        print("red on main: %s step %s for %s" % ("already an open" if r.get("adopted") else "planned damage", r["post"], r["suite"]))
        return 0
    if a.cmd == "land":
        if a.all:
            if not a.said.strip():
                print("land --all: NOT LANDED: --said \"<his words>\" (the owner's \"merge everything\") is required: the "
                      "steps that land without their real run are named on the board with them")
                return 1
            rc, txt = _landing("land", "--all", "--said", a.said)
            print(txt)
            return rc
        if not a.post:
            print("land: name a post, or --all --said \"<his words>\"")
            return 2
        rc, txt = _landing("land", a.post)
        if rc and "NOT LANDED" in txt:
            record_refusal(a.post, txt)                  # CL78 (M10): counted by its kind
        print(txt)
        return rc
    if a.cmd == "save":
        rc, txt = _landing("save")
        print(txt)
        return rc
    if a.cmd == "integrated":                            # IA1: no step left out, each said where it stands
        if a.state:
            rc = 0
            for pid in a.posts:
                ok, txt = integrated_write(pid, a.by, a.state, a.commit, a.why, a.ref, db_path=a.db)
                print(txt)
                rc = rc or (0 if ok else 1)
            return rc
        rows = integration_report(a.posts, _all_posts(a.db), a.ref)
        for r in rows:
            print("%-9s %-14s %s %s%s" % (r["part"] or "?", r["state"], (r["commit"] or "-")[:9], r["post"],
                                          (" - " + r["why"]) if r["why"] else ""))
        left = [r for r in rows if r["state"] == "left out"]
        print("%d of %d steps on %s or said why; left out: %s" % (len(rows) - len(left), len(rows), a.ref,
                                                                 ", ".join(r["post"] for r in left) or "none"))
        return 1 if left else 0
    if a.cmd == "landing":
        if getattr(a, "all_anyway", None) is not None:      # G1: the owner's "merge everything", said on the board first
            got = [s for s in landing_steps(_all_posts(a.db)) if s.get("held_real_only")]
            print(json.dumps({"noted": merge_all_note(a.all_anyway, [s["post"] for s in got], db_path=a.db)}, ensure_ascii=False))
            return 0
        if a.mark and a.post:
            fields = {"landed": a.mark, "landed_at": _now_z()}
            fields.update(landed_without_real_fields(a.post, _get_post(a.post, db_path=a.db) or {}))
            ok = _board_write("update", "posts", a.post, fields)
            print(json.dumps({"ok": ok, "steps": []}))
            return 0 if ok else 1
        del BOARD_ERRORS[:]
        posts = _all_posts(a.db)
        if not posts and BOARD_ERRORS:                    # M15: end_session reads this: "no step held" is never a guess
            print(json.dumps({"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}, ensure_ascii=False))
            return 1
        got = landing_steps(posts)
        for s in got:
            if s.get("found"):
                mark_landed(s)                              # CL71: the step is on the trunk: marked, here too
        print(json.dumps({"steps": [s for s in got if (not a.post or s["post"] == a.post) and (not a.branch or s["branch"] == a.branch)]}, ensure_ascii=False))
        return 0
    if a.cmd == "guide":
        print(guide(a.case), end="")
        return 0
    if a.cmd == "keep":
        txt, ok = keep(m)
        print(txt)
        return 0 if ok else 1
    if getattr(a, "db", None):
        global NAMED_DB
        NAMED_DB = a.db                            # CR-cl16: a named database is the whole board for this command
        os.environ["KIT_BOARD_GIT_READ"] = "0"
    if a.cmd in ("resume", "train") and not getattr(a, "db", None):
        # CL16: the board's git copy, fetched (now when this clone has no local board, else at most every 5 min)
        _no_db = not os.path.isfile(os.path.join(ROOT, ".kit", "board_data", "board.db"))
        _fetch_note = fetch_board_copy(force=_no_db) if not os.environ.get("KIT_TEST") or os.environ.get("KIT_MIRROR_FETCH") else ""
        import atexit

        def _say_source():
            line = board_source_line()
            if line and BOARD_SOURCE.get("kind") != "db":
                print(line + (" [%s]" % _fetch_note if _fetch_note else ""), file=sys.stderr if getattr(a, "as_json", False) else sys.stdout)
            elif _no_db and not BOARD_SOURCE:
                print("(no board here: no local board and no git copy origin/%s%s)" % (BRANCH, "; " + _fetch_note if _fetch_note else ""))
        atexit.register(_say_source)
    if a.cmd == "resume":
        if getattr(a, "redo", False):                 # LS2: the week's redo, only when asked
            print("\n".join(redo_week_lines()) or "No redo in the last 7 day(s).\n")
        # the _orchestrator check is the orchestrator's (a part's own session is never named there)
        sess = a.session or (os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
                             if os.environ.get("KIT_ROLE") == "orchestrator" else None)
        dsess = sess or a.session or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
        delta = resume_delta(m, role=a.role, session=dsess, db_path=a.db, cli=a.cli, full=a.full)
        if delta is not None:
            print(delta, end="")
            return 0
        if a.role:
            try:
                txt = resume_role(m, a.role, post=a.post, db_path=a.db, cli=a.cli, session=sess)
                print(txt, end="")
                if a.role == "part" and a.post and not a.db:
                    record_first_resume(a.post, txt)
            except PartStop as e:
                print("STOP: do not start the work. %s" % e)
                print("STOP: %s" % e, file=sys.stderr)
                return 4
        else:
            print(resume(m, db_path=a.db, cli=a.cli, session=sess), end="")
        return 0
    if a.cmd == "lessons":
        if a.action == "check":
            err = lessons_check()
            res = memory_checks(run=True)
            bad = [r for r in res if r["status"] == "fail"]
            err += ["%s: its check fails or what it names is gone: %s" % (r["id"], r["why"]) for r in bad]
            odd = [l for l in memory_check_text(a.days) if not l.startswith("REFUSED: ")]
            print("\n".join(["REFUSED: " + e for e in err] + odd) if err or odd else
                  "OK: every lesson is in the memory, tagged with its roles, every check passes, nothing in it disagrees")
            for r in res:
                if r["status"] == "unchecked":
                    print("UNCHECKED: %s since %s: nothing runs it (add `check:` naming its test, hook, refusal or code)" % (r["id"], r["since"]))
            sw = memory_sweep()                       # SW3: close what is fixed, flag dead names (the tests just ran)
            for line in sw:
                print(line)
            if res:
                print(memory_line())
            if a.ask:
                pairs = [c for c in memory_conflicts() if c["kind"] in ("contradiction", "authority")]
                if pairs:
                    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")
                    body = "Two live rules that disagree: a session would meet both. Until you choose, both stay, flagged.\n\n" + \
                        "\n".join("- %s. %s" % (c["why"], c["ask"]) for c in pairs)
                    print(json.dumps(ask("Memory: %d pair(s) disagree, which one wins?" % len(pairs), body,
                                         ["Leave both flagged", "I answer under the post"], "Leave both flagged", deadline,
                                         needs="direction", train="memory", priority=2), ensure_ascii=False))
            return 1 if err or [l for l in odd if not l.startswith("REVIEW:")] or [l for l in sw if l.startswith(("DEAD", "COME BACK"))] else 0
        if a.action == "replace":
            if len(a.ids) != 2:
                print(json.dumps({"error": "lessons replace <the one that wins> <the one that goes>"}))
                return 2
            res = memory_replace(a.ids[0], a.ids[1])
            print(json.dumps(res, ensure_ascii=False))
            return 1 if res.get("error") else 0
        if a.action == "keep":
            res = [memory_keep(i) for i in a.ids] or [{"error": "lessons keep <id>...: the entries still true"}]
            print(json.dumps(res if len(res) > 1 else res[0], ensure_ascii=False))
            return 1 if any(r.get("error") for r in res) else 0
        if a.action == "review":
            if a.post:
                res = memory_review_post(a.days, db_path=a.db)
                print(json.dumps(res, ensure_ascii=False))
                return 1 if res.get("error") else 0
            days, old = memory_stale(a.days)
            print("\n".join("- %s (%s, %s): %s" % (i["id"], i["source"] or i["kind"], ("%d days" % i["age"]) if i["age"] is not None
                                                   else "never dated", _short(i["text"], 100)) for i in old)
                  or "(nothing unconfirmed for more than %d days)" % days)
            return 0
        les = lessons_for(a.role, a.files) if a.role else all_lessons()
        print("\n".join(_lesson_lines(les, a.role, a.enforced)))
        return 0
    if a.cmd == "lesson":
        res = lesson_add(a.id, a.roles.split(","), a.title, a.text, [f for f in a.files.split(",") if f.strip()], a.frm, a.check,
                         replaces=a.replaces)
        print(json.dumps(res, ensure_ascii=False))
        return 1 if res.get("error") else 0
    if a.cmd == "commands":
        print(commands_text(a.word), end="")
        return 0
    if a.cmd == "adopt":
        try:
            r = adopt_trains(url=a.board_url if hasattr(a, "board_url") else None, dry_run=a.dry_run, db_path=a.db, m=m)
        except Conflict as e:
            print("adopt: %s" % e, file=sys.stderr)
            return 2
        print(adopt_text(r), end="")
        return 0
    if a.cmd in ("claim", "unreached"):
        if a.cmd == "claim" and not a.post and not a.all_running:
            print("kit.py claim <post>... | --all-running")
            return 2
        r = (claim_many(list(a.post) + (running_posts(a.board_url, a.token) if a.all_running else []), url=a.board_url, token=a.token)
             if a.cmd == "claim" else unreached(a.post, why=a.why, url=a.board_url, token=a.token))
        print(json.dumps({k: v for k, v in r.items() if k != "data"}, ensure_ascii=False, indent=1) if a.json else owner_text(a.cmd, r), end="")
        if a.json:
            print()
        return 0 if r.get("ok") else 1
    if a.cmd == "loop":
        r = (loop_decide(a.post, a.decide, a.note, url=a.board_url, token=a.token) if a.decide else
             loop_report(a.post, kind=a.kind, why=a.why, evidence=a.evidence or None, push=not a.no_push, url=a.board_url, token=a.token)
             if a.kind else loop_read(a.post, url=a.board_url, token=a.token))   # OF1: a bare call only reads
        print(json.dumps({k: v for k, v in r.items() if k != "data"}, ensure_ascii=False, indent=1, default=str) if a.json else loop_text(r), end="")
        if a.json:
            print()
        return 0 if r.get("ok") else 1
    if a.cmd == "redo":
        return redo_cli(a)
    if a.cmd == "breach":
        return breach_cli(a)
    if a.cmd == "launch":
        r = launch(a.post, url=a.board_url, token=a.token, web=a.web, session_id=a.session_id, model=a.model, reset=a.reset,
                   cli=a.cli, post_file=a.post_file, take=a.take, anyway=a.anyway, cont=a.cont, why=a.why)
        print(field_text("launch", "orchestrator"), file=sys.stderr)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else launch_text(r), end="" if not a.json else "\n")
        return 0 if r.get("ok") else 1
    if a.cmd == "cards":
        rc, line = cards(db_path=a.db)
        print(line)
        return rc
    if a.cmd == "trains":
        if a.action == "new":
            res = trains_new(a.train, a.goal, db_path=a.db)
        elif a.action == "close":
            res = trains_close(a.train, a.why, db_path=a.db)
        else:
            posts = _all_posts(a.db)
            if not posts and BOARD_ERRORS:
                print(json.dumps({"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}))
                return 1
            names = sorted({_norm_train(q.get("train")) for k, q in posts.items() if isinstance(q, dict) and str(q.get("train") or "").strip()})
            res = {"trains": [{"train": t, "steps": len(train_steps(posts, t)),
                               "open": sum(1 for _, q in train_steps(posts, t) if _step_open(q)),
                               "goal": (train_record(posts, t) or {}).get("goal") or "",
                               "status": (train_record(posts, t) or {}).get("status") or "open (no record)"} for t in names]}
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 1 if res.get("error") else 0
    if a.cmd == "capacity":
        d = _device()
        if d is None:
            print("no .kit/device.py: reinstall the kit", file=sys.stderr)
            return 2
        return d.main((["--gate"] if a.gate else []) + (["--json"] if a.json else []))
    if a.cmd == "train":
        mark_read("train")
        lv, only = ("full", a.full) if a.full else ("sections", a.sections) if a.sections is not None else ("brief", ())
        print(train_context(m, a.target, zoom=a.zoom, db_path=a.db, as_json=a.as_json, level=lv, only=only,
                            me=_own_step()[0] or None), end="")
        return 0
    if a.cmd == "receive":
        try:
            res = receive(m, url=a.board_url, branch=a.branch, token=a.token)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        except Conflict as e:
            print("receive conflict: " + str(e), file=sys.stderr)
            return 2
    if a.cmd == "publish":
        try:
            res = publish(m, url=a.board_url, db_path=a.db, branch=a.branch, token=a.token, at=a.at)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        except Conflict as e:
            print("publish conflict: " + str(e), file=sys.stderr)
            return 2
    if a.cmd == "welcome":
        if a.post:
            res = post_welcome(
                runtime=a.runtime, url=a.board_url, token=a.token, project=a.project,
                memory_dir=a.memory_dir, cmd=a.launcher, talk=a.talk, at=a.at,
            )
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(render_welcome(
                runtime=a.runtime, project=a.project, board_url=a.board_url,
                memory_dir=a.memory_dir, cmd=a.launcher, talk=a.talk,
            ), end="")
        return 0
    if a.cmd == "diff":
        ds = diff(m, a.dump, a.window)
        for kind, coll, i, k in ds:
            print("%s %s %s%s" % (kind, coll, i, (" ." + k) if k else ""))
        print("%d differences (%d races)" % (len(ds), sum("race" in d[0] for d in ds)))
        return 1 if ds else 0
    print({"post": lambda: post(m, a.id, a.head), "open": lambda: open_(m, a.since), "since": lambda: since(m, a.t),
           "session": lambda: session(m, a.post), "reads": lambda: "\n".join(reads(m, a.at))}[a.cmd]())
    return 0


if __name__ == "__main__":
    sys.exit(main())
