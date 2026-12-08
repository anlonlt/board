"""kitcore.blueprint: generated module index (`kit.py carte`), replacing the retired map (P3.3).

For the kit repo, prints one line per module (docstring line 1 + public names) from
`kit/kitcore/`, `kit/board/`, and `kit/hooks/` with no line cap. For non-Python consumer
projects (e.g. TypeScript / Next.js), delegates to `kitcore.map_scan`.
"""
import ast
import os

from kitcore import common

KIT_DIRS = ("kit/kitcore", "kit/board", "kit/hooks")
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
            rows.append({"path": rel, "doc": "", "public": [], "lines": 0, "kind": "py"})
            continue
        rows.append({
            "path": rel,
            "doc": _doc_line1(tree),
            "public": _public_names(tree),
            "lines": src.count("\n") + (1 if src and not src.endswith("\n") else 0),
            "kind": "py",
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
                })
            except (OSError, SyntaxError):
                rows.append({"path": rel, "doc": "", "public": [], "lines": 0, "kind": "py"})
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
        for d in KIT_DIRS:
            rows.extend(_scan_python_dir(r, d))
        return rows
    return _scan_consumer(r)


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
    return " ".join(parts)


NOTES_REL = ".board/carte-notes.md"


def carte(root=None, dirs=None, include_external=False):
    """Generate the one-line-per-module index (no line cap).

    For the kit repo, scans `kit/kitcore/`, `kit/board/`, `kit/hooks/`.
    For consumer projects, uses `kitcore.map_scan` (TS/Next.js/Zod + optional workflow summary).
    """
    r = os.path.abspath(root or common.root())
    rows = module_index(r, dirs=dirs)
    lines = [format_line(row) for row in rows]
    if include_external and not _is_kit_repo(r):
        from kitcore import map_scan
        ext = map_scan.scan_external(r)
        if ext.get("summary"):
            lines.append("# " + ext["summary"])
    notes = os.path.join(r, NOTES_REL)   # P3.3c: what no docstring says (traps, claims not to believe), kept by hand
    if os.path.isfile(notes):
        with open(notes, encoding="utf-8") as fh:
            lines += ["", fh.read().rstrip("\n")]
    return "\n".join(lines) + ("\n" if lines else "")


render = carte
