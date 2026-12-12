"""kitcore.blueprint: generated module index (`kit.py carte`), replacing the retired map (P3.3).

For the kit repo, prints one line per module (docstring line 1 + public names) from
`kit/kitcore/`, `kit/board/`, and `kit/hooks/` with no line cap. For non-Python consumer
projects (e.g. TypeScript / Next.js), delegates to `kitcore.map_scan`.
"""
import ast
import json
import os
import re
from datetime import datetime, timezone

from kitcore import common

KIT_DIRS = ("kit/kitcore", "kit/board", "kit/hooks")
# C1 (P5.1c's measure: the carte skipped scripts/, install.py and kit/*.py): every file of the kit is read
KIT_MORE_DIRS = ("kit", "scripts")
KIT_FILES = ("install.py",)
# C1: each trap of the notes on its module, never one global list (an area names where the trap lives)
AREA_MODULES = {"artifact-board": "kit/kitcore/artifact.py", "board-store": "kit/kitcore/board_store.py",
                "board-ui": "kit/board/board_server.py", "git-merge": "kit/kitcore/landing.py", "install-config": "install.py",
                "landing": "kit/kitcore/landing.py", "map": "kit/kitcore/blueprint.py", "memory": "kit/kitcore/memory.py",
                "orchestrator": "kit/kitcore/queue_order.py", "part-lifecycle": "kit/kitcore/_done.py",
                "test-runner": "scripts/run_all_tests.py"}
SKIP_PREFIXES = ("test_",)


def _doc_line1(node):
    doc = ast.get_docstring(node) or ""
    for line in doc.splitlines():
        s = line.strip()
        if s:
            return s
    return ""


def _public_names(tree):
    """Top-level public defs/classes (or __all__ if declared), in source order."""
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                names.append(node.name)
    return names


def _scan_python_dir(root, rel_dir):
    base = os.path.join(root, rel_dir)
    if not os.path.isdir(base):
        return []
    rows = []
    for fn in sorted(os.listdir(base)):
        if not fn.endswith(".py") or fn == "__init__.py":
            continue
        if any(fn.startswith(p) for p in SKIP_PREFIXES):
            continue
        full = os.path.join(base, fn)
        if not os.path.isfile(full):
            continue
        rel = "%s/%s" % (rel_dir.replace("\\", "/").rstrip("/"), fn)
        try:
            with open(full, encoding="utf-8", errors="replace") as fh:
                src = fh.read()
            tree = ast.parse(src, filename=rel)
        except (OSError, SyntaxError):
            rows.append({"path": rel, "doc": "", "public": [], "lines": 0, "kind": "py", "unparsed": True})
            continue
        rows.append({
            "path": rel,
            "doc": _doc_line1(tree),
            "public": _public_names(tree),
            "lines": src.count("\n") + (1 if src and not src.endswith("\n") else 0),
            "kind": "py",
            "matrix": matrix_rows(src),
        })
    return rows


def _is_kit_repo(root):
    return any(os.path.isdir(os.path.join(root, d)) for d in KIT_DIRS)


def _scan_consumer(root):
    """For non-Python or consumer projects, scan via kitcore.map_scan (TS/Next.js/Zod + M9 workflow)."""
    from kitcore import map_scan

    files = map_scan.list_files(root)
    rows = []
    for rel in files:
        if map_scan._is_test(rel):
            continue
        full = os.path.join(root, rel)
        if rel.endswith(map_scan.TS_EXT):
            info = map_scan.read_ts(rel, map_scan._read(full))
            route = map_scan.next_route_path(rel)
            page = map_scan.next_page_path(rel)
            doc = info.get("doc") or ""
            if route:
                methods = ",".join(r["method"] for r in info.get("routes") or [])
                tag = ("route %s %s" % (methods, route)).strip()
                doc = ("%s — %s" % (tag, doc)).strip(" —") if doc else tag
            elif page:
                doc = ("page %s — %s" % (page, doc)).strip(" —") if doc else ("page %s" % page)
            rows.append({
                "path": rel,
                "doc": doc,
                "public": list(info.get("exports") or []),
                "lines": int(info.get("lines") or 0),
                "kind": "ts",
            })
        elif rel.endswith(map_scan.PY_EXT):
            try:
                src = open(full, encoding="utf-8", errors="replace").read()
                tree = ast.parse(src, filename=rel)
                rows.append({
                    "path": rel,
                    "doc": _doc_line1(tree),
                    "public": _public_names(tree),
                    "lines": src.count("\n") + (1 if src and not src.endswith("\n") else 0),
                    "kind": "py",
                    "matrix": matrix_rows(src),
                })
            except (OSError, SyntaxError):
                rows.append({"path": rel, "doc": "", "public": [], "lines": 0, "kind": "py", "unparsed": True})
    return rows


def module_index(root=None, dirs=None):
    """Return structured module rows [{path, doc, public, lines, kind}] for `root`."""
    r = os.path.abspath(root or common.root())
    if dirs is not None:
        rows = []
        for d in dirs:
            rows.extend(_scan_python_dir(r, d))
        return rows
    if _is_kit_repo(r):
        rows = []
        for d in KIT_DIRS + KIT_MORE_DIRS:
            rows.extend(_scan_python_dir(r, d))
        for f in KIT_FILES:                             # C1: a top-level file of the kit, read like the rest
            if os.path.isfile(os.path.join(r, f)):
                rows.extend(x for x in _scan_python_dir(r, os.path.dirname(f) or ".") if x["path"].lstrip("./") == f)
        for x in rows:
            x["path"] = x["path"][2:] if x["path"].startswith("./") else x["path"]
        return rows
    return _scan_consumer(r)


MATRIX_CALL = re.compile(r"""(?:\brule\(|_rule\(|PLATFORM_RULES\[)\s*["']([a-z_]+)["']""")


def matrix_rows(src):
    """D14: the platform-matrix rows a module reads (its `_rule(<row>, pl)` calls), so the carte says where a runtime's
    behaviour is decided: a change there is a row of kitcore/platform.py."""
    return sorted(set(MATRIX_CALL.findall(src)))


def format_line(row):
    """Format one module row as a single line (no cap)."""
    path = row["path"]
    doc = (row.get("doc") or "").strip()
    pub = ", ".join(row.get("public") or [])
    parts = [path]
    if doc:
        parts.append("— " + doc)
    if pub:
        parts.append("[%s]" % pub)
    if row.get("matrix"):
        parts.append("{matrix: %s}" % ", ".join(row["matrix"]))
    return " ".join(parts)


NOTES_REL = ".board/carte-notes.md"


def tested_map(root):
    """CT1: {module path: {function ('' : top level, None : read whole): {suites}}}, from each suite's newest trace in
    the store (kitcore.suite_store); {} when there is none."""
    from kitcore import callgraph, suite_store
    known = {row["path"] for row in module_index(root)}
    try:
        return suite_store.tested_by(suite_store.path(root), kit_path=lambda f: callgraph.repo_path(f, known))
    except Exception:  # noqa: BLE001 - no store here: the carte says no suite, never fails
        return {}


def _functions(root, path):
    try:
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError, ValueError):
        return []
    return sorted({n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))})


def tested_lines(root, path, tested):
    """CT1: the suites whose traces ran each function of a module, grouped (functions with the same suites on one line),
    then the functions no trace ran: what Survey reads before a change."""
    t = tested.get(path) or {}
    if not t:
        return ["    tested by: no suite's trace runs it yet (`land` traces the suites it runs)"]
    by = {}
    for fn in sorted(set(_functions(root, path)) | {n for n in t if n}):
        by.setdefault(tuple(sorted(t.get(fn) or ())), []).append(fn + "()")
    out = []
    for suites, fns in sorted(by.items(), key=lambda kv: (not kv[0], -len(kv[0]), kv[0])):
        if suites:
            out.append("    tested by %s: %s" % (", ".join(suites), ", ".join(fns)))
    top = sorted((t.get("") or set()) | (t.get(None) or set()))
    if top:
        out.append("    loaded by (its top level): %s" % ", ".join(top))
    if by.get(()):
        out.append("    run by no suite's trace: %s" % ", ".join(by[()]))
    return out


def blocks(root=None, paths=None):
    """C1: {module path: [its carte line, then its traps]}, for the lookups at a decision point (the audit); CT1: the
    modules of `paths` also with the suites that test them (tested_lines)."""
    r = os.path.abspath(root or common.root())
    notes = os.path.join(r, NOTES_REL)
    text = ""
    if os.path.isfile(notes):
        with open(notes, encoding="utf-8") as fh:
            text = fh.read()
    by_mod = notes_parts(text)[0]
    want = set(paths or ())
    tested = tested_map(r) if want else {}
    return {row["path"]: [format_line(row)] + ["    " + t for t in by_mod.get(row["path"], [])] +
            (tested_lines(r, row["path"], tested) if row["path"] in want else []) for row in module_index(r)}


TRAP_LINE = re.compile(r"^- \*\*([a-z0-9-]+):\*\* (.*)$")


def notes_parts(text):
    """C1: the notes split: ({module path: [trap]}, [traps of no module], the rest of the text: claims not to believe)."""
    by_mod, loose, rest, in_traps = {}, [], [], False
    for ln in text.splitlines():
        if ln.startswith("## "):
            in_traps = ln.strip() == "## Traps"
            if in_traps:
                continue
        m = TRAP_LINE.match(ln) if in_traps else None
        if m:
            mod = AREA_MODULES.get(m.group(1))
            (by_mod.setdefault(mod, []) if mod else loose).append("trap (%s): %s" % (m.group(1), m.group(2)))
        elif not in_traps or ln.strip():
            if not in_traps:
                rest.append(ln)
    return by_mod, loose, "\n".join(rest).strip("\n")


def carte(root=None, dirs=None, include_external=False, words=()):
    """Generate the one-line-per-module index (no line cap), each module's traps under it (C1).

    For the kit repo, scans `kit/kitcore/`, `kit/board/`, `kit/hooks/`, `kit/*.py`, `scripts/` and install.py.
    For consumer projects, uses `kitcore.map_scan` (TS/Next.js/Zod + optional workflow summary).
    `words`: only the modules (with their traps) and the notes' lines that hold one of them, case-insensitive.
    """
    r = os.path.abspath(root or common.root())
    rows = module_index(r, dirs=dirs)
    notes = os.path.join(r, NOTES_REL)   # P3.3c: what no docstring says (traps, claims not to believe), kept by hand
    text = ""
    if os.path.isfile(notes):
        with open(notes, encoding="utf-8") as fh:
            text = fh.read()
    by_mod, loose, rest = notes_parts(text)
    ws = [w.lower() for w in words if w.strip()]
    hit = (lambda s: any(w in s.lower() for w in ws)) if ws else (lambda s: True)  # noqa: E731
    lines = []
    tested = None
    for row in rows:
        block = [format_line(row)] + ["    " + t for t in by_mod.get(row["path"], [])]
        if hit("\n".join(block)):
            if ws and row.get("kind") == "py":       # CT1: `kit.py carte <module>` names the suites that test it
                tested = tested_map(r) if tested is None else tested
                block += tested_lines(r, row["path"], tested)
            lines += block
    if include_external and not _is_kit_repo(r):
        from kitcore import map_scan
        ext = map_scan.scan_external(r)
        if ext.get("summary") and hit(ext["summary"]):
            lines.append("# " + ext["summary"])
    loose = [t for t in loose + [t for m, ts in by_mod.items() if m not in {x["path"] for x in rows} for t in ts] if hit(t)]
    if loose:
        lines += ["", "## Traps on no module read here"] + ["- " + t for t in loose]
    if rest:
        kept = [ln for ln in rest.splitlines() if not ws or ln.startswith("#") or hit(ln)]
        lines += ["", "\n".join(kept).rstrip("\n")]
    return "\n".join(lines) + ("\n" if lines else "")


render = carte


# ---------------------------------------------------------------- P3.3b (`m2`): the first carte and its health line
SNAPSHOT_REL = os.path.join(".kit", "run", "carte.json")


def snapshot_root():
    """The project whose carte resume and the welcome name (a test points it at a fixture)."""
    return common.root()


def health(root, rows=None):
    """What the carte read and what it could not: modules by kind, files it has no reader for (by language), modules
    that do not parse, and the entries parts added (with a problem: no check, a secret, unconfirmed past 14 days)."""
    from kitcore import carte_entries, map_scan
    r = os.path.abspath(root)
    rows = module_index(r) if rows is None else rows
    kinds = {}
    for row in rows:
        if not row.get("unparsed"):
            kinds[row.get("kind") or "?"] = kinds.get(row.get("kind") or "?", 0) + 1
    try:
        unread = {lang: len(fs) for lang, fs in (map_scan.list_unread(r) or {}).items() if fs}
    except Exception:  # noqa: BLE001 - not a git checkout: the files are not listed, the modules still are
        unread = {}
    ent = carte_entries.load(r)
    n_ent = len(ent.get("things") or [])
    bad = len(carte_entries.validate(ent)) + len(carte_entries.unconfirmed(r))
    return {"modules": sum(kinds.values()), "kinds": kinds, "unread": unread,
            "unparsed": [row["path"] for row in rows if row.get("unparsed")], "entries": n_ent, "entry_problems": bad}


def health_line(h):
    """One line: `carte: N modules read (py a, ts b); not read: 3 go (no reader); 1 could not be parsed (x.py); ...`."""
    parts = ["carte: %d module%s read%s" % (h["modules"], "" if h["modules"] == 1 else "s", " (%s)" % ", ".join(
        "%s %d" % (k, n) for k, n in sorted(h["kinds"].items())) if h["kinds"] else "")]
    if h["unread"]:
        parts.append("not read: %s (no reader)" % ", ".join("%d %s" % (n, lang) for lang, n in
                                                             sorted(h["unread"].items(), key=lambda kv: -kv[1])[:4]))
    if h["unparsed"]:
        parts.append("%d could not be parsed (%s)" % (len(h["unparsed"]), ", ".join(h["unparsed"][:3])))
    if h["entries"]:
        parts.append("%d added entr%s%s" % (h["entries"], "y" if h["entries"] == 1 else "ies",
                                             ", %d with a problem" % h["entry_problems"] if h["entry_problems"] else ""))
    return "; ".join(parts)


def save(root):
    """Draw the carte into .kit/run/carte.json and say what changed since the last one: {"first", "added", "removed",
    "changed", "line" (the health), "said" (the change, one line)}."""
    r = os.path.abspath(root)
    path = os.path.join(r, SNAPSHOT_REL)
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh).get("modules")
    except (OSError, ValueError):
        old = None
    rows = module_index(r)
    now = {row["path"]: format_line(row) for row in rows}
    line = health_line(health(r, rows))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "line": line, "modules": now}, fh,
                  indent=1, sort_keys=True)
    if old is None:
        return {"first": True, "added": sorted(now), "removed": [], "changed": [], "line": line,
                "said": "carte: drawn (%d modules, `kit.py carte` prints it)" % len(now)}
    added = sorted(set(now) - set(old))
    removed = sorted(set(old) - set(now))
    changed = sorted(p for p in set(now) & set(old) if now[p] != old[p])
    bits = ["%d %s (%s)" % (len(xs), what, ", ".join(xs[:3]) + (", ..." if len(xs) > 3 else ""))
            for what, xs in (("added", added), ("removed", removed), ("changed", changed)) if xs]
    said = ("carte: since the last install: " + ", ".join(bits)) if bits else "carte: no module changed since the last install"
    return {"first": False, "added": added, "removed": removed, "changed": changed, "line": line, "said": said}


def draw_if_missing(root=None):
    """O5c: a web container never runs install, so `kit.py start` draws the first carte (resume writes nothing).
    The saved health line, or None when it could not be drawn; never fails a start."""
    r = os.path.abspath(root or snapshot_root())
    if os.path.isfile(os.path.join(r, SNAPSHOT_REL)):
        return None
    try:
        return save(r).get("line")
    except Exception:  # noqa: BLE001 - never fails a start: resume then says it is not drawn
        return None


def saved_line(root=None):
    """The health line the last drawing saved (resume and the welcome read it; they draw nothing)."""
    r = os.path.abspath(root or snapshot_root())
    try:
        with open(os.path.join(r, SNAPSHOT_REL), encoding="utf-8") as fh:
            line = json.load(fh).get("line")
    except (OSError, ValueError):
        line = None
    return line or "carte: not drawn yet (install draws it; `kit.py carte` prints it)"
