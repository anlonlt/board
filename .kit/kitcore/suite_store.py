"""kitcore.suite_store: the test runner's passes and traces, and the call graph's facts, in the find index's SQLite file (CT1).

The owner, 2026-12-10: "And carte couldn't have been able to do this ? Or find index ?" One store, not two: the pass
register K1 kept in <git common dir>/kit-tests.json moves into the file `kit.py find` answers from (the main checkout's
.kit/run/find.sqlite, shared by every worktree of the clone). A row is one pass of a suite: the trace of what it ran
(`deps`: files read whole, {file: functions run}, folders listed) and the hashes of those (`stamps`). The call graph
(kitcore.callgraph) keeps each file's facts here too, keyed by its contents: a fresh worktree reads none again.

A find catch-up holds the file's write lock for a batch at a time (measured 2026-12-11: over 60 s on a loaded machine),
so nothing here waits on it: a read takes no lock (WAL), a write waits WRITE_WAIT at most and says it failed; the store
is a shortcut, never a reason a run fails.
"""
import json
import os
import sqlite3
import time

SCHEMA = (
    "create table if not exists suite_pass(suite text, stamps text, deps text, at integer, tree text)",
    "create index if not exists suite_pass_suite on suite_pass(suite)",
    "create table if not exists graph_file(path text, h text, data text, primary key(path, h))",
    "create table if not exists gap(path text, suite text, land text, primary key(path, suite))",
)
TABLES = ("suite_pass", "graph_file", "gap")
KEEP = 4                           # signal: the last few passes a suite had (a branch and the trunk each keep theirs)
GRAPH_KEEP = 8                     # signal: versions of one file kept for the call graph; past it a file is parsed again
# signal: sqlite's busy wait; a write that cannot get the lock by then is said failed and tried again with the next one
WRITE_WAIT = 5
READ_WAIT = 5                      # signal: a read waits only on a checkpoint, never on a writer (WAL)
OLD_REGISTER = "kit-tests.json"    # K1's register, imported once into the store
_TRIED = set()                     # the stores whose import was tried in this process (a busy store: next process)


def path(root):
    """The store's file: the find index's (kitcore.find_index.db_path), '' when there is none to name."""
    from kitcore import find_index
    try:
        return find_index.db_path(root)
    except Exception:  # noqa: BLE001 - no git here: no store, every suite runs as before
        return ""


def _write(p, fn, wait=WRITE_WAIT):
    """fn(db) in one transaction; '' when done, else what failed."""
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        db = sqlite3.connect(p, timeout=wait)
        try:
            have = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
            if not set(TABLES) <= have:
                db.execute("pragma journal_mode=wal")
                for s in SCHEMA:
                    db.execute(s)
                db.commit()
            with db:
                fn(db)
        finally:
            db.close()
        return ""
    except (OSError, sqlite3.Error) as e:
        return "%s: %s" % (type(e).__name__, e)


def _read(p, sql, args=()):
    """Rows, or [] when the store or its table is not there (yet)."""
    if not p or not os.path.isfile(p):
        return []
    try:
        db = sqlite3.connect(p, timeout=READ_WAIT)
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []


def _common_dir(p):
    """The git common dir next to a store in <main checkout>/.kit/run/ (where K1's register was)."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(p))), ".git")


def migrate(p):
    """K1's kit-tests.json into the store, once: its rows go in, the file is renamed `.imported`. The number of rows
    imported; 0 when there is nothing to import or the store is busy (tried again next time)."""
    old = os.path.join(_common_dir(p), OLD_REGISTER) if p else ""
    if not old or p in _TRIED or not os.path.isfile(old):
        return 0
    _TRIED.add(p)
    try:
        with open(old, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    rows = [(suite, json.dumps(x["stamps"], sort_keys=True), json.dumps(x["deps"], sort_keys=True), int(x.get("at") or 0),
             x.get("tree") or "") for suite, xs in (d if isinstance(d, dict) else {}).items() for x in xs or []
            if isinstance(x, dict) and x.get("deps") and x.get("stamps")]
    def put(db):                   # a runner not updated yet may write the file again: imported again, never twice a row
        db.executemany("delete from suite_pass where suite=? and stamps=?", [(r[0], r[1]) for r in rows])
        db.executemany("insert into suite_pass values(?,?,?,?,?)", rows)
    if _write(p, put):
        return 0
    os.replace(old, old + ".imported")
    return len(rows)


def _old_rows(p):
    """K1's file read as it is, while the store cannot import it (a find held the lock: land's tree then saw no pass and
    picked 43 suites as never passed, 2026-12-11)."""
    old = os.path.join(_common_dir(p), OLD_REGISTER) if p else ""
    try:
        with open(old, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {s: [x for x in xs if isinstance(x, dict) and x.get("deps") and x.get("stamps")]
            for s, xs in (d if isinstance(d, dict) else {}).items() if isinstance(xs, list)}


def passes(p):
    """{suite: [{deps, stamps, at, tree}]}, oldest first: the store's, and K1's file's while it is not imported yet."""
    if not p:
        return {}
    migrate(p)
    out = {}
    for suite, st, deps, at, tree in _read(p, "select suite, stamps, deps, at, tree from suite_pass order by suite, at, rowid"):
        try:
            out.setdefault(suite, []).append({"stamps": json.loads(st), "deps": json.loads(deps), "at": at, "tree": tree})
        except ValueError:
            continue
    for suite, rows in _old_rows(p).items():
        have = {json.dumps(x["stamps"], sort_keys=True) for x in out.get(suite, [])}
        new = [x for x in rows if json.dumps(x["stamps"], sort_keys=True) not in have]
        if new:
            out[suite] = sorted(out.get(suite, []) + new, key=lambda x: int(x.get("at") or 0))
    return out


def add_passes(p, rows, keep=KEEP, wait=WRITE_WAIT):
    """rows: [(suite, deps, stamps, tree)]: each one row, the same stamps replaced, a suite's oldest dropped past `keep`.
    '' when written, else what failed."""
    rows = [r for r in rows if r[2]]
    if not p or not rows:
        return ""
    migrate(p)

    def put(db):
        for suite, deps, stamps, tree, *at in rows:       # TR1: a pulled pass keeps the time it was run
            st = json.dumps(stamps, sort_keys=True)
            db.execute("delete from suite_pass where suite=? and stamps=?", (suite, st))
            db.execute("insert into suite_pass values(?,?,?,?,?)", (suite, st, json.dumps(deps, sort_keys=True),
                                                                    int(at[0] if at and at[0] else time.time()), tree))
            db.execute("delete from suite_pass where suite=? and rowid not in (select rowid from suite_pass where "
                       "suite=? order by at desc, rowid desc limit ?)", (suite, suite, keep))
    return _write(p, put, wait)


def add_pass(p, suite, deps, stamps, tree, keep=KEEP):
    """One pass; True when it was written."""
    return bool(p and stamps) and not add_passes(p, [(suite, deps, stamps, tree)], keep)


def traces(p):
    """{suite: deps}: the newest trace of each suite, from any worktree."""
    return {s: rows[-1]["deps"] for s, rows in passes(p).items() if rows}


def tested_by(p, kit_path=None):
    """{repo file: {function ('' : its top level, None : read whole): {suites}}} from every suite's newest trace.
    `kit_path`: maps a path a trace names (an installed .kit/ copy) to the repo file; None keeps it."""
    out = {}
    for suite, deps in traces(p).items():
        for f, names in (deps.get("fns") or {}).items():
            g = kit_path(f) if kit_path else f
            if g:
                for n in names:
                    out.setdefault(g, {}).setdefault(n, set()).add(suite)
        for f in deps.get("files") or []:
            g = kit_path(f) if kit_path else f
            if g and g.endswith(".py") and g != suite:
                out.setdefault(g, {}).setdefault(None, set()).add(suite)
    return out


def graph_facts(p):
    """{(path, content hash): facts} the call graph kept (each version of a file is its own row)."""
    out = {}
    for f, h, data in _read(p, "select path, h, data from graph_file"):
        try:
            out[(f, h)] = json.loads(data)
        except ValueError:
            continue
    return out


def put_graph_facts(p, rows):
    """rows: [(path, content hash, facts)]; '' when kept, else what failed (said by the caller, never hidden)."""
    if not p or not rows:
        return ""

    def put(db):
        db.executemany("insert or replace into graph_file values(?,?,?)", [(f, h, json.dumps(d, sort_keys=True)) for f, h, d in rows])
        # the versions of a file past the last GRAPH_KEEP stored go (worktrees and edits leave old ones)
        db.executemany("delete from graph_file where path=? and rowid not in (select rowid from graph_file where path=? "
                       "order by rowid desc limit ?)", [(f, f, GRAPH_KEEP) for f, _, _ in rows])
    return _write(p, put)


# ---------------------------------------------------------------- TR1: the traces travel in git (the kit-traces branch)
# The owner, 2026-12-12: "the test trace store assumes one long-lived clone": a fresh web clone started cold and land
# ran nearly every suite (B1j: 233 of 242, 411 s). The newest pass of each suite travels on one git ref, written by
# land, read by a fresh clone before it picks suites (platform row `trace_store`: "fresh" where a clone lives one
# session). One file, traces.json: {suite: {deps, stamps, at, tree}}; two writers merge by keeping each suite's newest.
TRACES_BRANCH = "kit-traces"   # orch15, 2026-12-12: the web's git proxy refuses refs outside refs/heads/ (HTTP 403)
TRACES_REF = "refs/remotes/origin/" + TRACES_BRANCH
TRACES_FILE = "traces.json"


GAPS = "__gaps__"          # the key the selection gaps travel under, beside the suites' passes


def add_gaps(p, rows):
    """orch15 (a): rows [(path, suite, land)]: a land that changed `path` turned `suite` red and its selection missed
    it; from now on a change to `path` selects `suite`. '' when kept, else what failed."""
    rows = [tuple(r) for r in rows if r and r[0] and r[1]]
    if not p or not rows:
        return ""
    return _write(p, lambda db: db.executemany("insert or replace into gap values(?,?,?)", rows))


def gaps(p):
    """{path: {suite: the land that showed the gap}}."""
    out = {}
    for path, suite, land in _read(p, "select path, suite, land from gap"):
        out.setdefault(path, {})[suite] = land
    return out


def pack(p):
    """{suite: its newest pass}, and the selection gaps under GAPS: what travels."""
    out = {s: rows[-1] for s, rows in passes(p).items() if rows}
    g = [[f, s, land] for f, d in sorted(gaps(p).items()) for s, land in sorted(d.items())]
    if g:
        out[GAPS] = g
    return out


def unpack(p, data):
    """The packed passes into the store, each kept once with the time it was run; the count added, -1 when the store
    could not be written (tried again next time)."""
    data = dict(data or {})
    g = data.pop(GAPS, None)
    if isinstance(g, list) and add_gaps(p, [x for x in g if isinstance(x, list) and len(x) == 3]):
        return -1
    have = {(s, json.dumps(r["stamps"], sort_keys=True)) for s, rows in passes(p).items() for r in rows}
    rows = [(s, r.get("deps") or {}, r.get("stamps") or {}, r.get("tree") or "", int(r.get("at") or 0))
            for s, r in (data or {}).items()
            if isinstance(r, dict) and r.get("stamps") and (s, json.dumps(r["stamps"], sort_keys=True)) not in have]
    if not rows:
        return 0
    return -1 if add_passes(p, rows) else len(rows)


def _ref_data(root, ref):
    from kitcore import common
    # signal: a local read of one blob; git's exit decides, the number only stops a hung git
    r = common.git("show", "%s:%s" % (ref, TRACES_FILE), cwd=root, timeout=60)
    try:
        return json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        return {}


def pull(root, p, remote="origin"):
    """A fresh clone's store takes the traces on the remote's ref (once for each version of it). '' or what it did."""
    from kitcore import common
    if not p:
        return ""
    # signal: a fetch of one small ref; git's exit decides, the number only stops one that hangs on the network
    f = common.git("fetch", "-q", remote, "+refs/heads/%s:%s" % (TRACES_BRANCH, TRACES_REF), cwd=root, timeout=120)
    if f.returncode:
        return ""
    sha = common.git("rev-parse", "-q", "--verify", TRACES_REF, cwd=root).stdout.strip()
    mark = os.path.join(os.path.dirname(p), "traces.pulled")
    try:
        with open(mark, encoding="utf-8") as fh:
            if fh.read().strip() == sha:
                return ""
    except OSError:
        pass
    n = unpack(p, _ref_data(root, TRACES_REF))
    if n < 0:
        return "traces: the store was busy; taken next time"
    try:
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark, "w", encoding="utf-8") as fh:
            fh.write(sha)
    except OSError:
        pass
    return "traces: %d pass(es) from %s" % (n, TRACES_REF) if n else ""


def push(root, p, remote="origin", tries=3):
    """The store's newest passes onto the remote's ref, merged with what is there (each suite's newest kept), never
    forced: a ref that moved meanwhile is read again. '' when pushed, else what failed."""
    from kitcore import common
    mine = pack(p)
    if not mine:
        return "traces: nothing to push (the store is empty)"
    why = ""
    for _ in range(tries):
        # signal: a fetch of one small ref; git's exit decides, the number only stops one that hangs on the network
        common.git("fetch", "-q", remote, "+refs/heads/%s:%s" % (TRACES_BRANCH, TRACES_REF), cwd=root, timeout=120)
        parent = common.git("rev-parse", "-q", "--verify", TRACES_REF, cwd=root).stdout.strip()
        theirs = _ref_data(root, TRACES_REF) if parent else {}
        both = dict(theirs)
        if GAPS in mine or GAPS in theirs:                # the gaps of both sides, each kept once
            both[GAPS] = sorted({tuple(x) for x in (theirs.get(GAPS) or []) + (mine.get(GAPS) or [])})
            both[GAPS] = [list(x) for x in both[GAPS]]
        for s, r in mine.items():
            if s == GAPS:
                continue
            if int(r.get("at") or 0) >= int((both.get(s) or {}).get("at") or 0):
                both[s] = r
        if parent and both == theirs:
            return ""
        blob = common.git("hash-object", "-w", "--stdin", cwd=root, input=json.dumps(both, sort_keys=True)).stdout.strip()
        tree = common.git("mktree", cwd=root, input="100644 blob %s\t%s\n" % (blob, TRACES_FILE)).stdout.strip()
        c = common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", tree,
                       *(["-p", parent] if parent else []), "-m", "traces: %d suites" % len(both), cwd=root).stdout.strip()
        if not c:
            return "traces: could not write the commit"
        # signal: git's exit decides; the number only stops a push that hangs on the network
        r = common.git("push", "-q", remote, "%s:refs/heads/%s" % (c, TRACES_BRANCH), cwd=root, timeout=120)
        if r.returncode == 0:
            common.git("update-ref", TRACES_REF, c, cwd=root)
            return ""
        why = (r.stderr or r.stdout).strip()[-200:]
    return "traces: not pushed (%s)" % (why or "the ref kept moving")
