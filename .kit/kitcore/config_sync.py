"""kitcore.config_sync: the config, the board copy's sync, the startup and stale gates (P3.4b piece 14; was kitpy_config_sync.py)"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from kitcore import board_store as _board_store
from kitcore import common as _common
from kitcore import resume_cmd as _resume_cmd
from kitcore import state as _state
from kitcore.landing import K
from kitcore import compact as _compact
from kitcore import artifact as _artifact
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import steps as _steps


def mirror_dir(a):
    mp = K("CONFIG").get("mirror", {}).get("path")
    return a.mirror or os.environ.get("KIT_MIRROR") or (os.path.join(K("ROOT"), mp) if mp else os.path.join(os.path.dirname(K("ROOT")), "board-mirror"))


NAMED_DB = None     # CR-cl16: `--db X` makes X the whole board for that command (no git copy, no worktree)


def board_docs(m, coll):
    """A collection of the board's git copy, or, with no git copy (an Artifact board's local copy), of the local board."""
    if NAMED_DB:
        posts, comments = _compact._load_board_docs(m, db_path=NAMED_DB)
        return posts if coll == "posts" else comments
    if os.path.isdir(os.path.join(m, "board", coll)):
        return load_dir(m + "/board", coll)
    posts, comments = _compact._load_board_docs(m)
    return posts if coll == "posts" else comments


load_dir = _common.load_dir
write_doc = _common.write_doc
iso = _common.iso
zstamp = _common.zstamp
run_dir = _common.run_dir
session_dir = _common.session_dir
ensure_full_history = _common.ensure_full_history


def read_state(m):
    p = os.path.join(m, "board", "sync.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {"cursor": None, "log": []}


# ---------------------------------------------------------------- sync
def sync(m, d, at, full=False):
    """Overlay DIR on the copy. Returns (posts written, posts removed, comments new, comments changed, comments removed)."""
    if K("_TEST_GUARD"):     # CL48: a test run writes a board's git copy under a temp folder only
        K("_TEST_GUARD").check_path(m, "to a board's git copy")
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
    return _board_git._utc(doc.get("updated_at") or doc.get("created_at") or "") or ""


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
    if K("_TEST_GUARD"):     # CL48: a test run writes a board's git copy under a temp folder only
        K("_TEST_GUARD").check_path(m, "to a board's git copy")
    import sqlite3
    import tempfile

    db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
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
                        if no_cards and coll == "posts" and doc_id in DERIVED_CARDS:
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
                            doc = keep_owned(mdoc, doc)
                        elif coll == "posts":
                            doc = keep_owned(doc, mdoc)        # BW1b: never drops a field another role wrote in git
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
            if no_cards and coll == "posts" and doc_id in DERIVED_CARDS:
                continue
            r = conn.execute("SELECT data FROM docs WHERE collection=? AND doc_id=?", (coll, doc_id)).fetchone()
            if coll == "posts":
                target = os.path.join(pdir, doc_id + ".json")
                if not r:
                    if doc_id in old_p and os.path.exists(target):
                        os.remove(target)
                        pr += 1
                else:
                    doc = keep_owned(json.loads(r[0]), old_p.get(doc_id))   # BW1b: git's fields of other roles stay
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
    """The board-store reads one sync needs, as lines (the agent runs them with out_dir)."""
    st = read_state(m)
    if not st["cursor"]:
        return ["no cursor: bootstrap with a full dump (list posts, list comments: every page), then `kit sync DIR --at <time before the reads> --full`"]
    since = zstamp(iso(st["cursor"]) - K("OVERLAP"))
    out = ["list posts limit 1000 (every page)"]
    out += ['query comments where [["%s", ">=", "%s"]] limit 1000' % (f, since) for f in K("STAMPS")]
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
            race = any(isinstance(doc.get(s), str) and lo <= doc[s] <= hi for s in K("STAMPS") + ("done_at",))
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
        pid, d.get("title", ""), d.get("column", "?"), (" (%s)" % _state.parse_status(d).raw) if _state.parse_status(d).raw else "",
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
    f = K("CONFIG").get("fields", {})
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
        s = max((c.get(k) or "") for k in K("STAMPS"))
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
STARTUP_GUARDED = ("resume", "start", "launch", "done", "land")   # M15: the commands a session starts from (and ends with)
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
        if _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + K("BRANCH"), timeout=30, cwd=K("ROOT")).returncode == 0:
            return True
        d = _common.git("rev-parse", "--git-dir", timeout=30, cwd=K("ROOT")).stdout.strip()
        c = _common.git("rev-parse", "--git-common-dir", timeout=30, cwd=K("ROOT")).stdout.strip()
        return bool(d and c and os.path.realpath(os.path.join(K("ROOT"), d)) != os.path.realpath(os.path.join(K("ROOT"), c)))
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
            g = _common.git("rev-parse", "--git-dir", timeout=30, cwd=K("ROOT"))     # a new repository with no commit yet still works
            if g.returncode != 0:
                out.append("git does not work in this checkout (%s): %s" % (K("ROOT"), (g.stderr or g.stdout or "").strip()[:300]
                                                                             or "exit %d" % g.returncode))
        except (OSError, subprocess.SubprocessError) as e:
            out.append("git does not run here (%s): %s" % (K("ROOT"), e))
    if board and not db_path:
        del BOARD_ERRORS[:]
        db = os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
        posts = _steps._all_posts(None)
        db_answered = os.path.isfile(db) and not any("board's database" in e for e in BOARD_ERRORS)
        refused = any("board's database" in e for e in BOARD_ERRORS)   # a database that is there and refuses: always
        if not posts and BOARD_ERRORS and not db_answered and (board is True or refused or _board_known_here(board)):
            hint = [l for l in _guide.git_copy_lines(m or K("ROOT")) if "NO BOARD YET" in l] if not refused else []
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


_resolve_board_url = _board_store.resolve_board_url
_resolve_board_token = _board_store.resolve_board_token
ACTOR_ENV = _board_store.ACTOR_ENV
MINE_OPS = _board_store.MINE_OPS
session_actor = _board_store.session_actor
change_is_mine = _board_store.change_is_mine


def _board_request(url, path, body=None, token=None, method=None, actor=None):
    return _board_store.request(url, path, body=body, token=token, method=method, actor=actor)


_board_store.register_hooks(board_request=lambda: _board_request)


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
    r = _common.git(*args, cwd=m)
    if r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, ["git", "-C", m] + list(args), r.stdout, r.stderr)
    return r.stdout


# BD2: the cards the board server rebuilds itself on every post write (board_server _materialize_cards_locked).
# A seeded or running board's copy is never the git copy's, and a batch's own post writes bump their version.
DERIVED_CARDS = ("_dashboard", "_trains", "_now", "_playbook", "_blueprint", "_limits", "_pillars")   # V1, V7c, V4: the view cards too
# V1: the owner fields the board server derives onto every post it stores (kit_cards.OWNER_KEYS): a seeded or running
# board's post carries them and the git copy may not, so they never make a record divergent.
DERIVED_POST_FIELDS = ("view_state", "stage", "items", "waits_on")


def _bare_post(d):
    return {k: v for k, v in d.items() if k not in DERIVED_POST_FIELDS} if isinstance(d, dict) else d


# BW1b (the owner's BW1, "each role writes only its own fields", under R14's plain overwrite): the fields of a step's
# post that a role other than its part writes. The orchestrator: its address (sessions.OWNER_KEYS), the run on a real
# project, the claim, a hold, a loop decision, land --anyway; a review: its address (sessions.REVIEW_OWNER_KEYS), its
# verdict and the commit it read. A role drops its own field by writing null (sessions._owner_write), never by leaving
# it out, so a copy that lacks one never removed it. 2026-12-12: DS1's done over its stale copy dropped real_project
# (board-mirror cf5c1980c) and land refused "its run on a real project is pending".
OTHER_ROLE_POST_FIELDS = (
    "orchestrator", "orchestrator_name", "orchestrator_device", "orchestrator_unreached", "owner_told",
    "inherited_from", "inherited_at", "handover_taken", "real_project", "real_project_why", "land_anyway", "loop",
    "held", "held_prev_status", "review_orchestrator", "review_orchestrator_name", "review_orchestrator_device",
    "review", "review_id", "review_commit", "review_started", "review_session", "review_auto")


def keep_owned(doc, *others):
    """BW1b: `doc`, the copy written whole (the newer, or a part's own post), with every field of
    OTHER_ROLE_POST_FIELDS that it lacks and an older copy in `others` holds: a whole-copy write (R14's plain
    overwrite, a sync, a merge, a reconcile) never removes a field another role owns. The first other that holds it
    gives it. Not a post (a comment, None): doc unchanged."""
    if not isinstance(doc, dict):
        return doc
    out = None
    for o in others:
        if not isinstance(o, dict):
            continue
        for k in OTHER_ROLE_POST_FIELDS:
            if k in o and k not in doc and (out is None or k not in out):
                out = dict(doc) if out is None else out
                out[k] = o[k]
    return doc if out is None else out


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
    kc = _steps._kit_cards_mod()
    if have and kc is not None and sum(1 for r in rows if isinstance(r, dict) and kc.is_placeholder_row(r)) * 2 > len(rows):
        return False
    return True


def receive(m, url=None, branch=None, token=None):
    """Fetch origin/<branch>, 3-way check changed board docs against running board server, apply atomically."""
    url = _resolve_board_url(url)
    token = _resolve_board_token(token)
    branch = branch or K("BRANCH")
    if _common.git("check-ref-format", "refs/heads/" + branch, cwd=m).returncode != 0:
        raise Conflict("Invalid branch name: " + branch)
    ref = "refs/remotes/origin/" + branch
    r_fetch = _common.git("fetch", "--no-tags", "origin", "refs/heads/" + branch + ":" + ref, cwd=m)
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
        if _common.git("merge-base", "--is-ancestor", base, head, cwd=m).returncode != 0:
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
        if coll == "posts":
            local, old, new = _bare_post(local), _bare_post(old), _bare_post(new)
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
        if coll == "posts":
            new = keep_owned(new, d.get("data"))     # BW1b: a field another role wrote here stays
        writes.append({"op": "set", "collection": coll, "doc_id": doc_id, "data": new, "if_version": d["version"]})
        if local is None:
            new_here.append(writes[-1])

    # BD2: a derived card goes after the posts (each post write rebuilds it in the same batch) and unpinned (that
    # rebuild bumps the version read above, the 409 batch_conflict on _dashboard a fresh server gave every time)
    writes.extend(cards)
    count = len(writes)
    _artifact._mark_elsewhere([dict(w, new_here=True) for w in new_here])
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
    branch = branch or K("BRANCH")
    rec = receive(m, url=url, branch=branch, token=token)
    r_ff = _common.git("merge", "--ff-only", "origin/" + branch, cwd=m)
    if r_ff.returncode != 0:
        raise Conflict("Mirror worktree cannot fast-forward to origin/%s: %s" % (branch, (r_ff.stdout + r_ff.stderr).strip()))
    at_val = at or zstamp(datetime.now(timezone.utc))
    sync_db(m, db_path=db_path, at=at_val, full=True)
    if _common.git("status", "--porcelain", "board", cwd=m).stdout.strip():
        _resume_cmd.commit(m, "kit publish %s (full)" % at_val, branch=branch)
    r_push = _common.git("push", "-u", "origin", branch, cwd=m)
    if r_push.returncode != 0:
        raise Conflict("Push rejected (never force-push): " + (r_push.stdout + r_push.stderr).strip())
    sha = _git_checked(m, "rev-parse", "HEAD").strip()
    ls_out = _git_checked(m, "ls-remote", "origin", "refs/heads/" + branch).strip()
    remote_sha = (ls_out.split() or [""])[0]
    if remote_sha != sha:
        raise Conflict("Remote tip mismatch after push: local %s != remote %s" % (sha, remote_sha))
    receive(m, url=url, branch=branch, token=token)
    return {"sha": sha, "received": rec, "status": "published"}



