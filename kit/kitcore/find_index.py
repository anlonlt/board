"""kitcore.find_index: the index `kit.py find` answers from (SQLite FTS5, trigram), caught up at each query.

GC1 (the owner, 2026-12-10: "find is supposed to be like a web search"; the orchestrator's spec under GC1's post). No role
keeps it: each find first reads only what is new since the last one (each ref's tip, the board mirror's history since
its last read, each local file's size and time), then answers from the index. Every line is stored once, however many
branches or versions carry it (the 1 MB kit.py of twenty branches is mostly the same lines), with where it occurs. The
file lives in the main checkout's .kit/run/ (every worktree of the clone shares it) and is rebuilt from nothing when it
is missing or unreadable. A match is a candidate from a word index (FTS5 unicode61; a trigram one took 885 s and 1.1 GB
for the board's history alone on this clone), checked against the stored line.
"""
import glob
import re
import hashlib
import os
import sqlite3
import threading
import time

from kitcore import common

# A longer line is stored as pieces of CHUNK characters, each overlapping the next by OVER, so a phrase across a cut is
# still in one piece unless it is longer than OVER.
# signal: what a search finds decides; CHUNK only bounds the size of one stored piece of a long line
CHUNK = 2000
# signal: a phrase a search looks for is shorter than OVER, so it is never split by a cut; the hits decide the rest
OVER = 200
SCHEMA = (
    "create table if not exists meta(k text primary key, v text)",
    "create table if not exists lines(id integer primary key, h blob unique, text text)",
    "create virtual table if not exists t using fts5(text, tokenize=\"unicode61 tokenchars '_'\", content='lines', content_rowid='id')",
    "create table if not exists srcs(id integer primary key, kind text, key text, label text, unique(kind, key))",
    "create table if not exists occ(line integer, src integer, n integer)",
    "create index if not exists occ_line on occ(line)",
    "create index if not exists occ_src on occ(src)",
    "create table if not exists refmap(place text, ref text, path text, blob text)",
    "create index if not exists refmap_blob on refmap(blob)",
    "create index if not exists refmap_place on refmap(place)",
    "create table if not exists tips(place text primary key, sha text)",
    "create table if not exists files(path text primary key, size integer, mtime real, done integer)",
)
VERSION = "4"
# CT1: the test runner's passes share this file (kitcore.suite_store); a catch-up that held the write lock for 20 min on a
# loaded machine (2026-12-11) starved every other writer, so it commits at least every BATCH_S and leaves the lock free
# YIELD_S after, longer than sqlite's longest busy-wait step (100 ms), so a waiting writer gets in
BATCH_S = 2.0                      # signal: how long one catch-up transaction may hold the lock; the hits decide nothing here
YIELD_S = 0.15                     # signal: sqlite's busy-wait step (100 ms) decides; this only outlasts it
FIND_TABLES = ("t", "lines", "srcs", "occ", "refmap", "tips", "files", "meta")   # the index's own (a version change drops them)


def db_path(root):
    """The main checkout's .kit/run/find.sqlite (a worktree shares its clone's index)."""
    r = common.git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root)
    d = r.stdout.strip() if r.returncode == 0 else ""
    base = os.path.dirname(d) if d and os.path.basename(d) == ".git" else root
    return os.path.join(base, ".kit", "run", "find.sqlite")


def _pieces(line):
    """What one line is stored as: its paragraphs (a JSON string's escaped newlines split it, so a post's body edited
    in one place keeps its other paragraphs stored once across versions), each cut at CHUNK characters."""
    out = []
    for part in line.lower().split("\\n"):
        part = part.strip()
        if len(part) <= CHUNK:
            out.append(part)
        else:
            out += [part[i:i + CHUNK] for i in range(0, len(part) - OVER, CHUNK - OVER)]
    return out


class Index:
    def __init__(self, root, path=None):
        self.root = root
        self.path = path or db_path(root)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.read = {}                                  # place -> what this catch-up read (counted for the caller)
        self._held = time.monotonic()
        try:
            self.db = self._open()
        except sqlite3.DatabaseError:                   # unreadable: rebuilt from nothing (never a reason to fail find)
            for p in (self.path, self.path + "-wal", self.path + "-shm"):
                if os.path.exists(p):
                    os.remove(p)
            self.db = self._open()

    def _open(self):
        # signal: sqlite's busy wait: the lock's holder decides; the number only stops a wait on a stuck writer
        db = sqlite3.connect(self.path, timeout=60)
        db.execute("pragma journal_mode=wal")
        db.execute("pragma synchronous=normal")
        for s in SCHEMA:
            db.execute(s)
        v = db.execute("select v from meta where k='version'").fetchone()
        if v and v[0] != VERSION:
            # CT1: another version's index is dropped table by table, never the file: the test runner's passes and
            # traces (kitcore.suite_store) live in it too
            for name in FIND_TABLES:
                db.execute("drop table if exists " + name)
            db.commit()
            for s in SCHEMA:
                db.execute(s)
        db.execute("insert or replace into meta values('version', ?)", (VERSION,))
        # no `pragma quick_check`: measured, it read the whole 450 MB index at every find (71 of 74 s); a file that is not
        # a database fails at the first statement above, and that is rebuilt from nothing
        db.commit()
        return db

    # ------------------------------------------------------------ writing
    def _src(self, kind, key, label=""):
        self.db.execute("insert or ignore into srcs(kind, key, label) values(?,?,?)", (kind, key, label))
        return self.db.execute("select id from srcs where kind=? and key=?", (kind, key)).fetchone()[0]

    def _add(self, src, numbered):
        """Index `numbered` [(n, line)] for source id `src`: each distinct line stored once, its place recorded."""
        rows = []
        for n, line in numbered:
            for p in _pieces(line):
                if len(p) >= 3:
                    rows.append((n, hashlib.blake2b(p.encode("utf-8", "replace"), digest_size=10).digest(), p))
        if not rows:
            return 0
        top = self.db.execute("select coalesce(max(id), 0) from lines").fetchone()[0]
        self.db.executemany("insert or ignore into lines(h, text) values(?, ?)", [(h, p) for _, h, p in rows])
        self.db.execute("insert into t(rowid, text) select id, text from lines where id > ?", (top,))
        self.db.execute("create temp table if not exists cur(n integer, h blob)")
        self.db.execute("delete from cur")
        self.db.executemany("insert into cur values(?, ?)", [(n, h) for n, h, _ in rows])
        self.db.execute("insert into occ(line, src, n) select lines.id, ?, cur.n from cur join lines on lines.h = cur.h", (src,))
        return len(rows)

    def _blobs(self, shas):
        """Index the blobs not indexed yet (one `git cat-file --batch`, fed by a thread: never a full pipe both ways)."""
        known = {r[0] for r in self.db.execute("select key from srcs where kind='blob'")}
        todo = sorted({s for s in shas if s and s not in known})
        if not todo:
            return 0
        p = common.git_stream("cat-file", "--batch", cwd=self.root)

        def feed():
            try:
                p.stdin.write(("\n".join(todo) + "\n").encode())
                p.stdin.close()
            except OSError:
                pass
        threading.Thread(target=feed, daemon=True).start()
        for i, sha in enumerate(todo):
            if i and not i % 200:                       # measured: one transaction over 12,000 blobs grew a 450 MB WAL
                self.db.commit()                        # and slowed every lookup; a commit lets it checkpoint
            self.breathe()
            hdr = p.stdout.readline().split()
            if len(hdr) < 3:                            # "<sha> missing"
                self._src("blob", sha)
                continue
            data = p.stdout.read(int(hdr[2]))
            p.stdout.read(1)
            src = self._src("blob", sha)
            if b"\0" in data[:8000]:                    # binary: known, nothing to search
                continue
            self._add(src, enumerate(data.decode("utf-8", "replace").splitlines(), 1))
        p.wait()
        return len(todo)

    def tips(self):
        """{ref: commit} of every branch here, in one call (one rev-parse a branch was 1.2 s of a 2.4 s find)."""
        if not hasattr(self, "_tips"):
            raw = _out(self.root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads", "refs/remotes")
            self._tips = dict(ln.split(" ", 1) for ln in raw.splitlines() if " " in ln)
        return self._tips

    def _tree(self, place, ref, prefix=""):
        """A ref's files as they are at its tip, under `place`; nothing read when the tip has not moved."""
        tip = self.tips().get(ref) or _out(self.root, "rev-parse", "-q", "--verify", ref + "^{commit}")
        old = self.db.execute("select sha from tips where place=?", (place,)).fetchone()
        if old and old[0] == tip:
            return 0
        rows = []
        if tip:
            ls = _out(self.root, "ls-tree", "-r", "--full-tree", tip, *([prefix] if prefix else []))
            for ln in ls.splitlines():
                meta, _, path = ln.partition("\t")
                parts = meta.split()
                if len(parts) == 3 and parts[1] == "blob":
                    rows.append((place, ref, path, parts[2]))
        n = self._blobs([r[3] for r in rows])
        self.db.execute("delete from refmap where place=?", (place,))
        self.db.executemany("insert into refmap values(?,?,?,?)", rows)
        self.db.execute("insert or replace into tips values(?, ?)", (place, tip))
        self.read[place] = self.read.get(place, 0) + n
        return n

    def _read_blobs(self, shas):
        """{sha: text} of these blobs (binary ones left out), one `git cat-file --batch` fed by a thread."""
        out = {}
        if not shas:
            return out
        p = common.git_stream("cat-file", "--batch", cwd=self.root)

        def feed():
            try:
                p.stdin.write(("\n".join(shas) + "\n").encode())
                p.stdin.close()
            except OSError:
                pass
        threading.Thread(target=feed, daemon=True).start()
        for sha in shas:
            hdr = p.stdout.readline().split()
            if len(hdr) < 3:
                continue
            data = p.stdout.read(int(hdr[2]))
            p.stdout.read(1)
            if b"\0" not in data[:8000]:
                out[sha] = data.decode("utf-8", "replace")
        p.wait()
        return out

    def _history(self, place, ref, prefix):
        """What each version of a file under `prefix` on `ref` brought: only the lines a version added over the previous
        version of that file (measured: every line of every version was 387 s and 600 MB for this board's 12,207
        versions), read from the commits since the last catch-up only."""
        tip = _out(self.root, "rev-parse", "-q", "--verify", ref + "^{commit}")
        old = self.db.execute("select sha from tips where place=?", (place,)).fetchone()
        if not tip or (old and old[0] == tip):
            return 0
        rng = ["%s..%s" % (old[0], tip)] if old and old[0] and _out(self.root, "merge-base", "--is-ancestor", old[0], tip,
                                                                     rc=True) == 0 else [tip]
        raw = _out(self.root, "log", "--reverse", "--format=@%h", "--raw", "--no-abbrev", "--no-renames", *rng, "--", prefix)
        rows, commit = [], ""
        for ln in raw.splitlines():
            if ln.startswith("@"):
                commit = ln[1:]
            elif ln.startswith(":"):
                meta, _, path = ln.partition("\t")
                parts = meta.split()
                if len(parts) >= 4:
                    rows.append((commit, path, parts[2], parts[3]))      # the version before, the version after
        n = 0
        for i in range(0, len(rows), 500):
            part = rows[i:i + 500]
            texts = self._read_blobs(sorted({x for r in part for x in r[2:] if set(x) != {"0"}}))
            for commit, path, before, after in part:
                if set(after) == {"0"} or after not in texts:
                    continue
                had = {ln.strip().lower() for ln in texts.get(before, "").splitlines()}
                src = self._src("hblob", after)
                self._add(src, ((k, ln) for k, ln in enumerate(texts[after].splitlines(), 1) if ln.strip().lower() not in had))
                self.db.execute("insert into refmap values(?,?,?,?)", (place, commit, path, after))
                n += 1
                self.breathe()
            self.db.commit()
        self.db.execute("insert or replace into tips values(?, ?)", (place, tip))
        self.read[place] = self.read.get(place, 0) + n
        return n

    def _commits(self, place):
        """Every commit message of every ref, read once: only commits no earlier catch-up saw."""
        tips = sorted(set(_out(self.root, "for-each-ref", "--format=%(objectname)", "refs/heads", "refs/remotes").split()))
        key = hashlib.sha1(" ".join(tips).encode()).hexdigest()
        old = self.db.execute("select sha from tips where place=?", (place,)).fetchone()
        if old and old[0] == key:
            return 0
        seen = self.db.execute("select v from meta where k='commit_tips'").fetchone()
        nots = ["^" + s for s in (seen[0].split() if seen else []) if _out(self.root, "cat-file", "-t", s) == "commit"]
        raw = _out(self.root, "log", "--format=%H%x1f%h %ad %D %s%x1f%B%x1e", "--date=short", *tips, *nots) if tips else ""
        n = 0
        for rec in raw.split("\x1e"):
            parts = rec.strip("\n").split("\x1f")
            if len(parts) < 3:
                continue
            src = self._src("commit", parts[0], parts[1])
            self._add(src, enumerate(parts[2].splitlines(), 1))
            n += 1
        self.db.execute("insert or replace into meta values('commit_tips', ?)", (" ".join(tips),))
        self.db.execute("insert or replace into tips values(?, ?)", (place, key))
        self.read[place] = self.read.get(place, 0) + n
        return n

    def _files(self, place, paths):
        """Local files: an append-only one (a transcript) is read from where the last catch-up stopped; one that shrank
        or was rewritten is read again (its old lines stay in the index and fail the check against the file)."""
        n = 0
        for f in paths:
            try:
                st = os.stat(f)
            except OSError:
                continue
            row = self.db.execute("select size, mtime, done from files where path=?", (f,)).fetchone()
            if row and row[1] == st.st_mtime and row[0] <= st.st_size:
                continue
            grown = bool(row) and st.st_size >= row[0] and f.endswith(".jsonl")    # appended to: read only the new end
            off, first = (row[0], row[2]) if grown else (0, 0)
            src = self._src("file", f, place)
            if not grown:
                self.db.execute("delete from occ where src=?", (src,))
            try:
                with open(f, "rb") as fh:
                    fh.seek(off)
                    data = fh.read()
            except OSError:
                continue
            whole = len(data) if not f.endswith(".jsonl") else data.rfind(b"\n") + 1   # a line still being written waits
            lines = data[:whole].decode("utf-8", "replace").splitlines()
            self._add(src, ((first + i + 1, ln) for i, ln in enumerate(lines)))
            self.db.execute("insert or replace into files values(?,?,?,?)", (f, off + whole, st.st_mtime, first + len(lines)))
            n += 1
            if not n % 50:
                self.db.commit()
            self.breathe()
        self.read[place] = self.read.get(place, 0) + n
        return n

    def commit(self):
        self.db.commit()

    def breathe(self):
        """CT1: past BATCH_S in one transaction, commit and leave the lock free for YIELD_S (another writer's turn)."""
        if time.monotonic() - self._held >= BATCH_S:
            self.db.commit()
            time.sleep(YIELD_S)
            self._held = time.monotonic()

    # ------------------------------------------------------------ reading
    def lines_matching(self, phrase):
        """Ids of the stored lines holding `phrase` (case-insensitive), from the trigram index, each checked."""
        p = " ".join(phrase.strip().lower().split())
        words = re.findall(r"\w+", p)
        if not words:                                   # nothing a word index holds (only signs): the stored lines are read
            return [r[0] for r in self.db.execute("select id from lines where instr(text, ?) > 0", (p,))]
        # the phrase's words, each as a prefix (the phrase may end inside a word); the whole phrase is then checked on
        # the stored line
        q = " AND ".join('"%s"*' % w for w in words)
        return [r[0] for r in self.db.execute(
            "select lines.id from t join lines on lines.id = t.rowid where t match ? and instr(lines.text, ?) > 0", (q, p))]

    def text(self, line_id):
        r = self.db.execute("select text from lines where id=?", (line_id,)).fetchone()
        return r[0] if r else ""


def _out(root, *a, rc=False):
    try:
        r = common.git(*a, cwd=root, timeout=300)   # signal: git's own exit decides; the number only stops a hung call
    except Exception:  # noqa: BLE001 - a git that cannot run reads as nothing
        return 1 if rc else ""
    if rc:
        return r.returncode
    return r.stdout.strip() if r.returncode == 0 else ""


def transcript_files(home=None, dirs=()):
    out = []
    for d in dirs:
        full = os.path.expanduser(d) if home is None else d.replace("~", home, 1)
        if os.path.isdir(full):
            found = []
            for top, dirs, names in os.walk(full):      # one walk (two recursive globs were 0.8 s here); hidden
                dirs[:] = [x for x in dirs if not x.startswith(".") and x != "tool-results"]   # folders skipped, as glob did
                found += [os.path.join(top, n) for n in names if n.endswith((".jsonl", ".md"))]
            out.append((d, sorted(found)))
    return out


def now():
    return time.time()
