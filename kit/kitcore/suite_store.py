"""kitcore.suite_store: the test runner's passes and traces, and the call graph's facts, in the find index's SQLite file (CT1).

The owner, 2026-12-10: "And carte couldn't have been able to do this ? Or find index ?" One store, not two: the pass
register K1 kept in <git common dir>/kit-tests.json moves into the file `kit.py find` answers from (the main checkout's
.kit/run/find.sqlite, shared by every worktree of the clone). A row is one pass of a suite: the trace of what it ran
(`deps`: files read whole, {file: functions run}, folders listed) and the hashes of those (`stamps`). The call graph
(kitcore.callgraph) keeps each file's facts here too, keyed by its contents: a fresh worktree reads none again. The store is
a shortcut: without it a suite only runs again.
"""
import json
import os
import sqlite3
import time

SCHEMA = (
    "create table if not exists suite_pass(suite text, stamps text, deps text, at integer, tree text)",
    "create index if not exists suite_pass_suite on suite_pass(suite)",
    "create table if not exists graph_file(path text, h text, data text, primary key(path, h))",
)
KEEP = 4                           # signal: the last few passes a suite had (a branch and the trunk each keep theirs)
GRAPH_KEEP = 8                     # signal: versions of one file kept for the call graph; past it a file is read again
OLD_REGISTER = "kit-tests.json"    # K1's register, imported once into the store


def path(root):
    """The store's file: the find index's (kitcore.find_index.db_path), '' when `root` is not in a git clone."""
    from kitcore import find_index
    try:
        return find_index.db_path(root)
    except Exception:  # noqa: BLE001 - no git here: no store, every suite runs as before
        return ""


def connect(p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    # signal: sqlite's busy wait: the writer's lock decides; the number only stops a wait on a stuck writer
    db = sqlite3.connect(p, timeout=60)
    db.execute("pragma journal_mode=wal")
    for s in SCHEMA:
        db.execute(s)
    db.commit()
    return db


def _common_dir(p):
    """The git common dir next to a store in <main checkout>/.kit/run/ (where K1's register was)."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(p))), ".git")


def migrate(p):
    """K1's kit-tests.json into the store, once: its rows go in, the file is renamed `.imported`."""
    old = os.path.join(_common_dir(p), OLD_REGISTER)
    if not os.path.isfile(old):
        return 0
    try:
        with open(old, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    n = 0
    db = connect(p)
    try:
        for suite, rows in (d if isinstance(d, dict) else {}).items():
            for x in rows or []:
                if isinstance(x, dict) and x.get("deps") and x.get("stamps"):
                    db.execute("insert into suite_pass values(?,?,?,?,?)", (suite, json.dumps(x["stamps"], sort_keys=True),
                               json.dumps(x["deps"], sort_keys=True), int(x.get("at") or 0), x.get("tree") or ""))
                    n += 1
        db.commit()
    finally:
        db.close()
    os.replace(old, old + ".imported")
    return n


def passes(p):
    """{suite: [{deps, stamps, at, tree}]}, oldest first."""
    if not p:
        return {}
    try:
        migrate(p)
        db = connect(p)
        try:
            rows = db.execute("select suite, stamps, deps, at, tree from suite_pass order by suite, at, rowid").fetchall()
        finally:
            db.close()
    except (OSError, sqlite3.Error):
        return {}
    out = {}
    for suite, st, deps, at, tree in rows:
        try:
            out.setdefault(suite, []).append({"stamps": json.loads(st), "deps": json.loads(deps), "at": at, "tree": tree})
        except ValueError:
            continue
    return out


def add_pass(p, suite, deps, stamps, tree, keep=KEEP):
    """A pass: one row, the same stamps replaced, the suite's oldest dropped past `keep`. False when it was not kept."""
    if not p or not stamps:
        return False
    try:
        migrate(p)
        db = connect(p)
        try:
            st = json.dumps(stamps, sort_keys=True)
            with db:
                db.execute("delete from suite_pass where suite=? and stamps=?", (suite, st))
                db.execute("insert into suite_pass values(?,?,?,?,?)", (suite, st, json.dumps(deps, sort_keys=True),
                                                                        int(time.time()), tree))
                db.execute("delete from suite_pass where suite=? and rowid not in (select rowid from suite_pass where "
                           "suite=? order by at desc, rowid desc limit ?)", (suite, suite, keep))
        finally:
            db.close()
        return True
    except (OSError, sqlite3.Error):
        return False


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
    if not p:
        return {}
    try:
        db = connect(p)
        try:
            rows = db.execute("select path, h, data from graph_file").fetchall()
        finally:
            db.close()
    except (OSError, sqlite3.Error):
        return {}
    out = {}
    for f, h, data in rows:
        try:
            out[(f, h)] = json.loads(data)
        except ValueError:
            continue
    return out


def put_graph_facts(p, rows):
    """rows: [(path, content hash, facts)]; '' when kept, else what failed (said by the caller, never hidden)."""
    if not p or not rows:
        return ""
    try:
        db = connect(p)
        try:
            with db:
                db.executemany("insert or replace into graph_file values(?,?,?)",
                               [(f, h, json.dumps(d, sort_keys=True)) for f, h, d in rows])
                # the versions of a file past the last GRAPH_KEEP stored go (worktrees and edits leave old ones)
                db.executemany("delete from graph_file where path=? and rowid not in (select rowid from graph_file where "
                               "path=? order by rowid desc limit ?)", [(f, f, GRAPH_KEEP) for f, _, _ in rows])
        finally:
            db.close()
    except (OSError, sqlite3.Error) as e:
        return "%s: %s" % (type(e).__name__, e)    # the facts are a shortcut: read again next time
    return ""
