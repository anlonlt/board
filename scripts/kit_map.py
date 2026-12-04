#!/usr/bin/env python3
"""kit_map.py: a map of any project, generated from its code, never written by hand (M1).

`kit.py map [--root DIR] [--out DIR] [--config FILE] [--check]` writes, into DIR/.board/map/ by default:
  overview.md   one screen (60 lines at most): the areas, what each is for (one line taken from code), size, entry
                points, the features that cross areas, and the flags at the joins between layers
  areas/*.md    one card per area (and per feature): files with line counts, exports, imports in and out, tests
  joins.md      for each route or action: fields the UI sends, fields the schema accepts, handler, tables, tests
  map.json      the same facts as things, links and flags; every link carries a check that `--check` reruns

Why (the owner's French repo, 2026-11-25): 7,100 lines of hand-written docs about the game, ordered by date and
partly stale, while the three serious bugs sat at the joins between layers, where no doc looked: a field the UI sends
that the schema drops, a projection that sends what no screen reads, a write route with no CSRF check.

Readers are plug-ins (READERS): code is the first (Python by ast, TypeScript/JavaScript by a light lexer). Since M4,
run_other_readers adds Power BI (a .pbip project: TMDL or model.bim, PBIR or report.json), documents (Markdown, LaTeX,
Word, .bib, the scripts that make figures) and any folder (headings, links, sizes) to the same map. Nothing is
installed in the project, nothing is written in it except the out folder.
"""
import ast
import datetime
import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

MAX_OVERVIEW = 60          # lines: one screen
BIG_FILE = 1500            # lines: a file too big to read whole
MAX_PARSE = 400_000        # characters: above, a bundle or minified file, counted but not parsed
PY_EXT = (".py",)
TS_EXT = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
CODE_EXT = PY_EXT + TS_EXT
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "dist", "build", ".next", "out", "coverage", "venv", ".venv",
             "vendor", "target", "site-packages"}
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
HTTP_METHODS = ("GET", "HEAD", "OPTIONS") + WRITE_METHODS
# a write route's guards, by the name of what it calls; a project names its own in config map.csrf / map.auth
CSRF_RE = r"\b\w*(?:csrf|xsrf|origin|origine|samesite)\w*\s*\("
AUTH_RE = (r"\b\w*(?:auth|session|user|utilisateur|connecte|login|token|jwt|role|permission|enseignant|admin|"
           r"current|courant|requireuser|getuser)\w*\s*\(")
PUBLIC_RE = r"(login|logout|signin|signup|sign-in|sign-up|register|connexion|deconnexion|inscription|password|mdp|health|webhook|cron)"
STOP_SEGMENTS = {"app", "api", "src", "lib", "libs", "test", "tests", "spec", "specs", "unit", "e2e", "index", "page",
                 "route", "layout", "components", "component", "utils", "util", "scripts", "script", "main", "types",
                 "type", "public", "static", "assets", "fixtures", "helpers", "common", "core", "shared", "config",
                 "init", "server", "client", "ui", "id", "slug", "outils", "kit", "mod", "the", "de", "la", "le", "et"}


# ── small helpers ──────────────────────────────────────────────────────────────────────────────────────────────

def _git(root, *args):
    try:
        r = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=30)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _sha(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:12]


def _is_test(path):
    p = "/" + path.replace("\\", "/").lower()
    base = os.path.basename(p)
    return ("/tests/" in p or "/test/" in p or "/__tests__/" in p or base.startswith("test_") or
            re.search(r"[._-](test|spec)\.[a-z]+$", base) is not None or base.endswith("_test.py") or
            base == "conftest.py")


def _is_ui(path):
    """A file a person's screen runs: .tsx/.jsx outside API routes, or under components/pages."""
    p = path.replace("\\", "/")
    if _is_test(p) or re.search(r"(^|/)route\.[a-z]+$", p) or "/api/" in "/" + p:
        return False
    return p.endswith((".tsx", ".jsx", ".vue", ".svelte")) or p.startswith(("components/", "src/components/"))


# source files of languages no reader handles yet: the map names them, first, instead of staying silent
# (2026-11-26, Harmonize: 568 Kotlin files unread and the overview said "flags: none")
UNREAD_LANGS = {".kt": "Kotlin", ".kts": "Kotlin script", ".java": "Java", ".swift": "Swift", ".m": "Objective-C",
                ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP", ".cs": "C#", ".fs": "F#", ".c": "C", ".cc": "C++",
                ".cpp": "C++", ".h": "C/C++ header", ".hpp": "C++ header", ".scala": "Scala", ".dart": "Dart",
                ".vue": "Vue", ".svelte": "Svelte", ".sql": "SQL", ".ipynb": "notebook", ".r": "R", ".jl": "Julia",
                ".lua": "Lua", ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang", ".hs": "Haskell", ".clj": "Clojure",
                ".groovy": "Groovy", ".gradle": "Gradle", ".sh": "shell", ".ps1": "PowerShell", ".dax": "DAX", ".m4": "M4",
                ".xaml": "XAML"}   # .pbip/.pbix (Power BI) and .tex (LaTeX) have readers since M4


def list_unread(root, out_rel=None):
    """{language: [files]}: the project's source files in a language no reader handles yet."""
    listed = _git(root, "ls-files", "-co", "--exclude-standard")
    if listed is None:
        names_found = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")]
            names_found.extend(os.path.relpath(os.path.join(d, n), root) for n in names)
        listed = "\n".join(names_found)
    out = {}
    for f in listed.splitlines():
        f = f.replace("\\", "/")
        parts = f.split("/")
        if not f or any(p.startswith(".") or p in SKIP_DIRS for p in parts[:-1]):
            continue
        if out_rel and (f == out_rel or f.startswith(out_rel.rstrip("/") + "/")):
            continue
        lang = UNREAD_LANGS.get(os.path.splitext(f)[1].lower())
        if lang:
            out.setdefault(lang, []).append(f)
    return out


def list_files(root, out_rel=None):
    """The project's code files, relative to root: git's list when it is a repo, else a walk. Dot folders
    (tooling, memory) and dependency folders are not the project's code."""
    listed = _git(root, "ls-files", "-co", "--exclude-standard")
    if listed is not None:
        files = [f for f in listed.splitlines() if f]
    else:
        files = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")]
            for n in names:
                files.append(os.path.relpath(os.path.join(d, n), root))
    out = []
    for f in files:
        f = f.replace("\\", "/")
        parts = f.split("/")
        if any(p.startswith(".") or p in SKIP_DIRS for p in parts[:-1]):
            continue
        if out_rel and (f == out_rel or f.startswith(out_rel.rstrip("/") + "/")):
            continue
        if f.endswith(CODE_EXT) and not f.endswith(".d.ts") and os.path.isfile(os.path.join(root, f)):
            out.append(f)
    return sorted(set(out))


# ── TypeScript / JavaScript: a light lexer, no parser to install ───────────────────────────────────────────────

_TOK = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"""
                  r"""|(?:(?<=[(,=:\[!&|?{};])|(?<=return))[ \t]*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/""")


def strip_ts(src):
    """Comments blanked (newlines kept, so line numbers hold); strings, template and regex literals kept."""
    def blank(m):
        t = m.group(0)
        return re.sub(r"[^\n]", " ", t) if t[:2] in ("//", "/*") else t
    return _TOK.sub(blank, src)


def _match(s, i, open_c="(", close_c=")"):
    """Index just past the bracket that closes s[i] (s[i] == open_c); strings skipped."""
    depth, n = 0, len(s)
    pairs = {"(": ")", "[": "]", "{": "}"}
    while i < n:
        c = s[i]
        if c in "\"'`":
            j = i + 1
            while j < n and s[j] != c:
                if s[j] == "\\":
                    j += 1
                j += 1
            i = j + 1; continue
        if c in pairs:
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _line(s, i):
    return s.count("\n", 0, i) + 1


def _top_keys(body):
    """Keys of an object literal's body at depth 0: `a: 1`, `"b": 2`, shorthand `c`, `...(x ? {d: 1} : {})`."""
    keys, spread_keys = [], []
    depth, i, n, start = 0, 0, len(body), 0
    items = []
    while i < n:
        c = body[i]
        if c in "\"'`":
            j = i + 1
            while j < n and body[j] != c:
                if body[j] == "\\":
                    j += 1
                j += 1
            i = j + 1; continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            items.append(body[start:i]); start = i + 1
        i += 1
    items.append(body[start:])
    for it in items:
        t = it.strip()
        if not t:
            continue
        if t.startswith("..."):
            j = 3
            while j < len(t):            # the outer object literals of `...(c ? {a} : {b})`, not those nested in them
                if t[j] == "{":
                    e = _match(t, j, "{", "}")
                    spread_keys.extend(k for k, _ in _top_keys(t[j + 1:e - 1]) if k)
                    j = e
                else:
                    j += 1
            continue
        m = re.match(r"""(?:async\s+)?(?:get\s+|set\s+)?(?:["']([^"']+)["']|([A-Za-z_$][\w$]*))\s*(\??\s*:|\(|$)""", t)
        if m:
            keys.append((m.group(1) or m.group(2), t[m.end():].strip() if m.group(3).strip().endswith(":") else ""))
    return keys + [(k, "...") for k in spread_keys]


def _zod_schema(s, i):
    """The Zod schema starting at s[i] (`z.object(`...): {"fields": {name: sub|None}, "union": ..., "mode": ...}."""
    m = re.compile(r"z\s*\.\s*(object|strictObject|looseObject|discriminatedUnion|array|union)\s*\(").match(s, i)
    if not m:
        return None, i
    kind = m.group(1)
    p_open = m.end() - 1
    p_end = _match(s, p_open)
    inner = s[p_open + 1:p_end - 1]
    sch = {"fields": {}, "mode": "strict" if kind == "strictObject" else "passthrough" if kind == "looseObject" else "strip"}
    if kind in ("object", "strictObject", "looseObject"):
        b = inner.strip()
        if b.startswith("{"):
            body = b[1:_match(b, 0, "{", "}") - 1]
            for k, val in _top_keys(body):
                sub, _ = _zod_schema(val, 0) if val.startswith("z") else (None, 0)
                sch["fields"][k] = sub
    elif kind == "discriminatedUnion":
        km = re.match(r"""\s*["']([^"']+)["']\s*,\s*\[""", inner)
        if km:
            arr_start = km.end() - 1
            arr = inner[arr_start + 1:_match(inner, arr_start, "[", "]") - 1]
            members = {}
            for zm in re.finditer(r"z\s*\.\s*(?:object|strictObject)\s*\(", arr):
                if any(a <= zm.start() < b for a, b in members.get("__spans", [])):
                    continue
                sub, end = _zod_schema(arr, zm.start())
                members.setdefault("__spans", []).append((zm.start(), end))
                lit = re.search(r"""%s\s*:\s*z\s*\.\s*literal\(\s*["']([^"']+)["']""" % re.escape(km.group(1)), arr[zm.start():end])
                if sub and lit:
                    members[lit.group(1)] = sub
            members.pop("__spans", None)
            sch = {"fields": {}, "union": {"key": km.group(1), "members": members}, "mode": "strip"}
    elif kind == "array":
        sub, _ = _zod_schema(inner.strip(), 0)
        sch = {"fields": {}, "items": sub, "mode": "strip"}
    else:
        return None, p_end
    # chained calls: .extend({...}) adds keys, .strict()/.passthrough() change what an unknown key does
    j = p_end
    while True:
        cm = re.compile(r"\s*\.\s*(\w+)\s*\(").match(s, j)
        if not cm:
            break
        name, po = cm.group(1), cm.end() - 1
        pe = _match(s, po)
        if name == "extend":
            b = s[po + 1:pe - 1].strip()
            if b.startswith("{"):
                for k, val in _top_keys(b[1:_match(b, 0, "{", "}") - 1]):
                    sch["fields"][k] = _zod_schema(val, 0)[0] if val.startswith("z") else None
        elif name in ("strict", "passthrough", "strip"):
            sch["mode"] = name if name != "strip" else "strip"
        j = pe
    return sch, j


def read_ts(path, src):
    s = strip_ts(src)
    f = {"lang": "ts", "imports": [], "exports": [], "zod": {}, "tables": {}, "routes": [], "calls": [],
         "objects": [], "types": {}, "parses": [], "doc": _ts_doc(src), "reexports": [], "funcs": {}}
    for m in re.finditer(r"""(?:^|[;\n}])\s*(import|export)\s+(type\s+)?([\w*{}\s,$]*?)\s*from\s*["']([^"']+)["']""", s):
        names = re.findall(r"[\w$]+(?:\s+as\s+[\w$]+)?", m.group(3).replace("type ", ""))
        names = [n.split()[0] for n in names if n not in ("as",)]
        f["imports"].append({"from": m.group(4), "names": names, "line": _line(s, m.start(4)), "type": bool(m.group(2))})
        if m.group(1) == "export":
            f["reexports"].append({"from": m.group(4), "names": names, "star": "*" in m.group(3)})
    for m in re.finditer(r"""(?:^|[;\n])\s*import\s*["']([^"']+)["']|(?:require|import)\s*\(\s*["']([^"']+)["']\s*\)""", s):
        f["imports"].append({"from": m.group(1) or m.group(2), "names": [], "line": _line(s, m.start()), "type": False})
    for m in re.finditer(r"(?:^|\n)\s*export\s+(default\s+)?(?:declare\s+)?(async\s+)?(function\*?|const|let|var|class|"
                         r"type|interface|enum|abstract\s+class)\s+([\w$]+)", s):
        f["exports"].append(m.group(4))
    for m in re.finditer(r"(?:^|\n)\s*export\s+default\b", s):
        if "default" not in f["exports"]:
            f["exports"].append("default")
    for m in re.finditer(r"(?:^|\n)\s*export\s*\{([^}]*)\}(?!\s*from)", s):
        for n in m.group(1).split(","):
            n = n.strip().split(" as ")[-1].strip()
            if n:
                f["exports"].append(n)
    # functions with their bodies (the handler of a route method is one)
    for m in re.finditer(r"(?:^|\n)\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([\w$]+)\s*(?:<[^>]*>)?\s*\(", s):
        pe = _match(s, m.end() - 1)
        b = s.find("{", pe)
        if b >= 0:
            f["funcs"][m.group(1)] = (b, _match(s, b, "{", "}"))
    for m in re.finditer(r"(?:^|\n)\s*(?:export\s+)?const\s+([\w$]+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[\w$]+)\s*(?::[^=]+)?=>\s*\{", s):
        b = m.end() - 1
        f["funcs"].setdefault(m.group(1), (b, _match(s, b, "{", "}")))
    # Zod schemas declared as consts
    for m in re.finditer(r"(?:^|\n)\s*(?:export\s+)?const\s+([\w$]+)\s*(?::[^=]+)?=\s*(?=z\s*\.)", s):
        sch, _ = _zod_schema(s, m.end())
        if sch:
            sch["line"] = _line(s, m.start(1))
            f["zod"][m.group(1)] = sch
    for m in re.finditer(r"\b([\w$]+)\s*\.\s*(safeParse|parse|safeParseAsync|parseAsync)\s*\(", s):
        f["parses"].append(m.group(1))
    # Drizzle tables
    for m in re.finditer(r"(?:^|\n)\s*export\s+const\s+([\w$]+)\s*=\s*(pg|sqlite|mysql)Table\s*\(\s*[\"']([^\"']+)[\"']\s*,\s*\{", s):
        b = m.end() - 1
        body = s[b + 1:_match(s, b, "{", "}") - 1]
        f["tables"][m.group(1)] = {"sql": m.group(3), "columns": [k for k, _ in _top_keys(body)], "line": _line(s, m.start(1))}
    # Next routes: app/**/route.ts and their methods
    rp = next_route_path(path)
    if rp is not None:
        for mth in HTTP_METHODS:
            if re.search(r"(?:^|\n)\s*export\s+(?:async\s+)?(?:function\s+%s\b|const\s+%s\s*=)" % (mth, mth), s):
                f["routes"].append({"method": mth, "path": rp})
    # calls to an API: a "/api/..." string, with its method and body when it sits in a fetch(...)
    for m in re.finditer(r"""(["'`])(/_?api/[^"'`\s?#]*)""", s):
        url = m.group(2)
        call = {"url": url, "line": _line(s, m.start()), "method": None, "body": None, "raw_at": m.start(), "lit": url}
        if url.endswith("/") and re.match(r"""[^"'`]*["'`]\s*\+""", s[m.end():m.end() + 80]):
            call["url"] = url + "X"   # MAP5: "/_api/db/posts/" + id is a call to /_api/db/posts/[id]
        fm = s.rfind("fetch", max(0, m.start() - 60), m.start())
        if fm >= 0 and re.match(r"fetch\s*\(\s*$", s[fm:m.start()]):
            pe = _match(s, s.find("(", fm))
            args = s[m.start():pe]
            mm = re.search(r"""method\s*:\s*["'`](\w+)""", args)
            call["method"] = (mm.group(1).upper() if mm else "GET")
            bm = re.search(r"body\s*:\s*JSON\.stringify\s*\(", args)
            if bm:
                bo = bm.end() - 1
                expr = args[bo + 1:_match(args, bo) - 1].strip()
                if expr.startswith("{"):
                    call["body"] = [k for k, _ in _top_keys(expr[1:_match(expr, 0, "{", "}") - 1])]
                elif re.fullmatch(r"[\w$]+", expr):
                    dm = re.search(r"(?:const|let|var)\s+%s\s*(?::[^=]+)?=\s*\{" % re.escape(expr), s)
                    if dm:
                        b = dm.end() - 1
                        call["body"] = [k for k, _ in _top_keys(s[b + 1:_match(s, b, "{", "}") - 1])]
        f["calls"].append(call)
    # object literals that carry a discriminant (`type: "x"`), for unions nested in a body
    for m in re.finditer(r"""\{\s*(?:\.\.\.[^,]+,\s*)?([\w$]+)\s*:\s*["']([\w-]+)["']""", s):
        b = m.start()
        body = s[b + 1:_match(s, b, "{", "}") - 1]
        f["objects"].append({"key": m.group(1), "value": m.group(2), "keys": [k for k, _ in _top_keys(body)],
                             "line": _line(s, b)})
    # declared shapes (type/interface) and the names this file reads, for "received, never read"
    for m in re.finditer(r"(?:^|\n)\s*(?:export\s+)?(?:type\s+([\w$]+)\s*(?:<[^>]*>)?\s*=\s*\{|interface\s+([\w$]+)[^{]*\{)", s):
        b = m.end() - 1
        body = s[b + 1:_match(s, b, "{", "}") - 1]
        f["types"][m.group(1) or m.group(2)] = {"fields": [k for k, _ in _top_keys(body.replace(";", ","))],
                                               "line": _line(s, m.start()), "span": (b, b + len(body) + 2)}
    f["_stripped"] = s
    return f


def _ts_doc(src):
    """What a TS/JS file is for: the first sentence of its leading comment."""
    m = re.match(r"\s*(?:[\"']use (?:client|server)[\"'];?\s*)?(?:/\*+([\s\S]*?)\*/|((?:\s*//[^\n]*\n)+))", src)
    if not m:
        return ""
    text = m.group(1) if m.group(1) is not None else re.sub(r"^\s*//", "", m.group(2), flags=re.M)
    text = re.sub(r"^\s*\*\s?", "", text, flags=re.M)
    return _first_sentence(text)


def _first_sentence(text):
    text = " ".join(text.split())
    text = re.sub(r"^(eslint-disable\S*|@\w+)\s*", "", text)
    m = re.match(r"(.{20,}?[.!?:])(\s|$)", text)
    out = (m.group(1) if m else text).strip()
    return out[:117] + "..." if len(out) > 120 else out


def next_route_path(path):
    """`app/api/jeu/[id]/etat/route.ts` -> `/api/jeu/[id]/etat`; None when it is not a Next route file."""
    p = path.replace("\\", "/")
    m = re.match(r"^(?:src/)?app/(.*?)/?route\.(?:ts|js|tsx|jsx|mts|mjs)$", p)
    if not m:
        return None
    segs = [x for x in m.group(1).split("/") if x and not (x.startswith("(") and x.endswith(")")) and not x.startswith("@")]
    return "/" + "/".join(segs)


def next_page_path(path):
    p = path.replace("\\", "/")
    m = re.match(r"^(?:src/)?app/(.*?)/?page\.(?:tsx|jsx|ts|js|mdx)$", p)
    if not m:
        return None
    segs = [x for x in m.group(1).split("/") if x and not (x.startswith("(") and x.endswith(")")) and not x.startswith("@")]
    return "/" + "/".join(segs)


# ── Python: ast ────────────────────────────────────────────────────────────────────────────────────────────────

def read_py(path, src):
    f = {"lang": "py", "imports": [], "exports": [], "zod": {}, "tables": {}, "routes": [], "calls": [], "objects": [],
         "types": {}, "parses": [], "doc": "", "reexports": [], "funcs": {}, "main": False}
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        f["error"] = "does not parse"
        return f
    f["doc"] = _first_sentence(ast.get_docstring(tree) or "")
    pkg = os.path.dirname(path).replace("/", ".")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                f["imports"].append({"from": a.name, "names": [], "line": node.lineno, "type": False})
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:
                base = pkg.split(".") if pkg else []
                base = base[:len(base) - (node.level - 1)] if node.level > 1 else base
                mod = ".".join([x for x in base if x] + ([mod] if mod else []))
                f["imports"].append({"from": mod, "names": [a.name for a in node.names], "line": node.lineno,
                                     "type": False, "relative": True})
            else:
                f["imports"].append({"from": mod, "names": [a.name for a in node.names], "line": node.lineno, "type": False})
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                f["exports"].append(node.name + ("()" if not isinstance(node, ast.ClassDef) else ""))
            for d in getattr(node, "decorator_list", []):
                # Flask / FastAPI: @app.route("/x", methods=[...]), @router.post("/x")
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args and \
                        isinstance(d.args[0], ast.Constant) and isinstance(d.args[0].value, str):
                    verb = d.func.attr.upper()
                    if verb == "ROUTE":
                        ms = ["GET"]
                        for kw in d.keywords:
                            if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                                ms = [e.value.upper() for e in kw.value.elts if isinstance(e, ast.Constant)]
                        for mth in ms:
                            f["routes"].append({"method": mth, "path": d.args[0].value, "handler": node.name})
                    elif verb in HTTP_METHODS:
                        f["routes"].append({"method": verb, "path": d.args[0].value, "handler": node.name})
        elif isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and \
                isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__":
            f["main"] = True
    f["routes"].extend(_py_http_routes(tree))      # MAP5: http.server handlers (do_GET ... `if path == "/x"`)
    if not f["routes"]:                            # a server's own path literals are not calls to it
        f["calls"].extend(_py_api_calls(tree))
    return f


# MAP5: a plain http.server project serves its routes from do_GET/do_POST/...: each `if path == "/x"`,
# `path in ("/a", "/b")`, `path.startswith("/x/")` (and `.endswith("/y")` beside it) is one route.
PY_HANDLER = re.compile(r"^do_(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)$")
PY_AUTH_CALL = re.compile(r"auth|token|login|session|permission|role", re.I)
API_URL = re.compile(r"^/_?api/[^\s\"'`]*$")
API_IN = re.compile(r"^(?:https?://[^/\s]*)?(/_?api/.*)$", re.S)   # "/_api/x", "http://127.0.0.1:%d/_api/x"


def _pathish(n):
    """`path`, `req_path`, `self.path`, `parsed.path`: what holds the request's path."""
    if isinstance(n, ast.Name):
        return n.id == "path" or n.id.endswith("_path") or n.id.endswith("path") and len(n.id) <= 8
    return isinstance(n, ast.Attribute) and n.attr == "path"


def _strs(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return [n.value]
    if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
        return [e.value for e in n.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


def _branch_paths(test):
    """The route paths one `if` test names, [] when it does not test the request's path."""
    terms = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) else [test]
    exact, starts, ends = [], [], []
    for t in terms:
        if isinstance(t, ast.Compare) and len(t.ops) == 1 and _pathish(t.left):
            if isinstance(t.ops[0], ast.Eq):
                exact += _strs(t.comparators[0])[:1]
            elif isinstance(t.ops[0], ast.In):
                exact += _strs(t.comparators[0])
        elif isinstance(t, ast.Call) and isinstance(t.func, ast.Attribute) and _pathish(t.func.value) and t.args:
            if t.func.attr == "startswith":
                starts += _strs(t.args[0])
            elif t.func.attr == "endswith":
                ends += _strs(t.args[0])
    out = [x for x in exact if x.startswith("/")]
    for a in [x for x in starts if x.startswith("/")]:
        tails = [e for e in ends if e.startswith("/")]
        if tails:
            out += [a.rstrip("/") + "/[...mid]" + e for e in tails]
        else:
            out.append((a.rstrip("/") + "/[...rest]") if a.endswith("/") else a + "[...rest]")
    return out


def _py_http_routes(tree):
    """[{method, path, handler, line, auth}] for each path branch of each do_<METHOD> handler. `handler` is the path
    literal the code tests (the link's check: the file still holds it); `auth`: an auth call runs before the branch
    in its handler, or inside the branch."""
    out, seen = [], set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not PY_HANDLER.match(fn.name):
            continue
        method = PY_HANDLER.match(fn.name).group(1)

        def auth_in(nodes):
            for x in nodes:
                for c in ast.walk(x):
                    if isinstance(c, ast.Call):
                        nm = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
                        if nm and PY_AUTH_CALL.search(nm):
                            return True
            return False
        for br in ast.walk(fn):
            if not isinstance(br, (ast.If, ast.IfExp)):
                continue
            paths = _branch_paths(br.test)
            if not paths:
                continue
            before = [st for st in fn.body if st.lineno < br.lineno and not (isinstance(st, ast.If) and _branch_paths(st.test))]
            body = br.body if isinstance(br.body, list) else [br.body]
            auth = auth_in(before) or auth_in(body)
            lit = [t for t in (br.test.values if isinstance(br.test, ast.BoolOp) else [br.test])]
            for rp in paths:
                if (method, rp) in seen:
                    continue
                seen.add((method, rp))
                ev = rp.split("[", 1)[0].rstrip("/") or rp
                for t in lit:   # the literal exactly as the code writes it
                    for c in ast.walk(t):
                        if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value.startswith("/") and \
                                (c.value == rp or rp.startswith(c.value.rstrip("/"))):
                            ev = c.value
                            break
                out.append({"method": method, "path": rp, "handler": ev, "line": br.lineno, "auth": auth})
    return out


def _py_api_calls(tree):
    """[{url, line, method, body}] for each "/api/..." or "/_api/..." string a Python client sends: `call("GET",
    "/_api/db/%s" % c)`, `base + "/_api/x/" + id`, f"/_api/x/{id}". The method is a verb argument of the call
    around it, or its `method=` keyword; None when it names none (it then matches any)."""
    parent = {}
    for n in ast.walk(tree):
        for ch in ast.iter_child_nodes(n):
            parent[ch] = n
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and API_IN.match(n.value):
            url, up, lit = API_IN.match(n.value).group(1), parent.get(n), n.value
            if isinstance(up, ast.JoinedStr):
                if up.values[0] is not n:
                    continue
                url = API_IN.match("".join(v.value if isinstance(v, ast.Constant) else "X" for v in up.values)).group(1)
                n, up = up, parent.get(up)
            url = re.sub(r"%[sdr]|\{[^}]*\}", "X", url.split("?", 1)[0].split("#", 1)[0])
            if not API_URL.match(url):
                continue
            if isinstance(up, ast.BinOp) and isinstance(up.op, ast.Add) and up.left is n and url.endswith("/"):
                url += "X"
            while isinstance(up, (ast.BinOp, ast.JoinedStr)):
                up = parent.get(up)
            method = None
            if isinstance(up, ast.Call):
                for a in up.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.upper() in HTTP_METHODS and a.value.isupper():
                        method = a.value
                for kw in up.keywords:
                    if kw.arg == "method" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        method = kw.value.value.upper()
            out.append({"url": url, "line": getattr(n, "lineno", 0), "method": method, "body": None, "lit": lit})
    return out


# ── readers: code is the first; others plug in with the same shape ─────────────────────────────────────────────

def _code_reader(root, files):
    facts = {}
    for p in files:
        src = _read(os.path.join(root, p))
        if len(src) > MAX_PARSE:   # a bundle or a minified mock-up: counted, not read
            f = {"lang": "py" if p.endswith(PY_EXT) else "ts", "imports": [], "exports": [], "zod": {}, "tables": {},
                 "routes": [], "calls": [], "objects": [], "types": {}, "parses": [], "doc": "(not read: %d KB)" % (len(src) // 1024),
                 "reexports": [], "funcs": {}, "_stripped": ""}
        else:
            f = read_py(p, src) if p.endswith(PY_EXT) else read_ts(p, src)
        f["lines"] = src.count("\n") + (1 if src and not src.endswith("\n") else 0)
        f["sha"] = _sha(src)
        st = os.stat(os.path.join(root, p))
        f["stat"] = [st.st_size, st.st_mtime_ns]
        facts[p] = f
    return facts


READERS = {"code": _code_reader}


# ── readers beyond code (M4): Power BI, documents, any folder ──────────────────────────────────────────────────
# Each takes (root, all_files, cfg) and returns {"things", "links", "flags", "files": {path: sha}, "summary"}:
# things, links and flags join the same map.json; "files" is what `--check` fingerprints for that reader.

DOC_EXT = (".md", ".markdown", ".tex", ".docx", ".bib")
TEXT_EXT = (".txt", ".rst", ".org", ".html", ".htm", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".xml",
            ".ini", ".cfg", ".adoc", ".dax", ".m", ".sql", ".r", ".jl", ".ipynb")
SCRIPT_EXT = (".py", ".r", ".jl", ".m", ".sh", ".ipynb", ".do", ".sas")
DATA_EXT = (".csv", ".tsv", ".xlsx", ".xls", ".parquet", ".json", ".rds", ".rdata", ".dta", ".sav", ".feather", ".h5")
IMG_EXT = (".png", ".jpg", ".jpeg", ".svg", ".pdf", ".eps", ".gif", ".tif", ".tiff", ".webp")
BIG_BYTES = 20 * 1024 * 1024   # a binary or data file this size is too big to open whole
PERSONAL_PATH_RE = re.compile(r"(?i)([a-z]:\\\\?users\\\\?[^\\\"]+|/users/[^/\"]+|/home/[^/\"]+|\\\\?desktop\\\\?|"
                              r"\\\\?downloads\\\\?|onedrive\s*-\s*personal|my documents|\\\\?documents\\\\)")


def list_all(root, out_rel=None):
    """Every file of the project (not only code), relative to root, with the same skips as list_files."""
    listed = _git(root, "ls-files", "-co", "--exclude-standard")
    if listed is not None:
        files = [f for f in listed.splitlines() if f]
    else:
        files = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")]
            files.extend(os.path.relpath(os.path.join(d, n), root) for n in names)
    out = []
    for f in files:
        f = f.replace("\\", "/")
        parts = f.split("/")
        if any(p.startswith(".") or p in SKIP_DIRS for p in parts[:-1]):
            continue
        if out_rel and (f == out_rel or f.startswith(out_rel.rstrip("/") + "/")):
            continue
        if os.path.isfile(os.path.join(root, f)):
            out.append(f)
    return sorted(set(out))


def _read_bytes(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def docx_text(path):
    """(paragraphs as [(style, text)], whole text): Word's document.xml read with the standard library only."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return [], ""
    paras = []
    for p in re.findall(r"<w:p[ >][\s\S]*?</w:p>", xml):
        st = re.search(r'<w:pStyle w:val="([^"]+)"', p)
        txt = "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p))
        txt = txt.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
        paras.append((st.group(1) if st else "", txt))
    return paras, "\n".join(t for _, t in paras)


def _text_of(root, p):
    """The text a reader reads in p (Word unzipped, others as they are): also what a link's `contains` checks."""
    if p.endswith(".docx"):
        return docx_text(os.path.join(root, p))[1]
    return _read(os.path.join(root, p))


def _file_sha(root, p):
    return hashlib.sha1(_read_bytes(os.path.join(root, p))).hexdigest()[:16]


def _rlink(reader, frm, to, kind, file, evidence, **kw):
    return dict({"from": frm, "to": to, "kind": kind, "check": {"reader": reader, "file": file, "contains": evidence}}, **kw)


# Power BI ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _tmdl_name(s):
    s = s.strip()
    if s.startswith("'"):
        return s[1:s.index("'", 1)] if "'" in s[1:] else s[1:]
    return re.split(r"\s|=", s, 1)[0]


def read_tmdl_tables(text):
    """{table: {"columns": set, "measures": {name: dax}, "sources": [M text]}} from one or more TMDL table files."""
    tables, cur, block, kind = {}, None, None, None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        indent = len(ln) - len(ln.lstrip("\t "))
        m = re.match(r"^table\s+(.+)$", ln)
        if m:
            cur = _tmdl_name(m.group(1))
            tables.setdefault(cur, {"columns": set(), "measures": {}, "sources": []})
            i += 1; continue
        if cur and indent >= 1:
            mm = re.match(r"^measure\s+('[^']+'|[^\s=]+)\s*=\s*(.*)$", stripped)
            mc = re.match(r"^(?:calculated)?column\s+('[^']+'|[^\s=]+)", stripped)
            mp = re.match(r"^partition\s+.+?=\s*(\w+)", stripped)
            if mm or mp:
                name = _tmdl_name(mm.group(1)) if mm else None
                body = [mm.group(2)] if mm else []
                j = i + 1
                while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip("\t ")) > indent):
                    t = lines[j].strip()
                    if not re.match(r"^(formatString|lineageTag|displayFolder|annotation|description|isHidden|mode|"
                                    r"queryGroup|changedProperty|dataCategory|summarizeBy|dataType|sourceColumn)\b", t):
                        body.append(t)
                    j += 1
                if mm:
                    tables[cur]["measures"][name] = " ".join(b for b in body if b).strip()
                else:
                    tables[cur]["sources"].append("\n".join(body))
                i = j; continue
            if mc:
                tables[cur]["columns"].add(_tmdl_name(mc.group(1)))
        elif indent == 0 and stripped and not stripped.startswith(("///", "//")):
            cur = None
        i += 1
    return tables


def read_tmdl_relationships(text):
    rels = []
    for blk in re.split(r"(?m)^relationship\s+", text)[1:]:
        r = {"id": blk.split("\n", 1)[0].strip(), "active": True, "both": False}
        for k, v in re.findall(r"(?m)^\s+(\w+)\s*:\s*(.+?)\s*$", blk):
            if k in ("fromColumn", "toColumn"):
                v = v.strip()
                if v.startswith("'"):
                    t = v[1:v.index("'", 1)]; c = v[v.index("'", 1) + 2:]
                else:
                    t, _, c = v.partition(".")
                r[k] = (t, c.strip("'"))
            elif k == "isActive":
                r["active"] = v.strip().lower() != "false"
            elif k == "crossFilteringBehavior":
                r["both"] = v.strip() == "bothDirections"
        if "fromColumn" in r and "toColumn" in r:
            rels.append(r)
    return rels


def read_bim(text):
    """The same shapes from a model.bim (TMSL JSON)."""
    try:
        m = json.loads(text).get("model", {})
    except ValueError:
        return {}, []
    tables = {}
    for t in m.get("tables", []):
        e = tables.setdefault(t["name"], {"columns": set(), "measures": {}, "sources": []})
        for c in t.get("columns", []):
            e["columns"].add(c.get("name", ""))
        for ms in t.get("measures", []):
            ex = ms.get("expression", "")
            e["measures"][ms["name"]] = " ".join(ex) if isinstance(ex, list) else ex
        for p in t.get("partitions", []):
            ex = (p.get("source") or {}).get("expression", "")
            e["sources"].append("\n".join(ex) if isinstance(ex, list) else ex)
    rels = []
    for r in m.get("relationships", []):
        rels.append({"id": r.get("name", ""), "fromColumn": (r.get("fromTable"), r.get("fromColumn")),
                     "toColumn": (r.get("toTable"), r.get("toColumn")), "active": r.get("isActive", True) is not False,
                     "both": r.get("crossFilteringBehavior") == "bothDirections"})
    return tables, rels


def _fields_in(obj, out):
    """Every {"Measure"|"Column": {"Expression": {"SourceRef": {"Entity"}}, "Property"}} in a report's JSON."""
    if isinstance(obj, dict):
        for kind in ("Measure", "Column", "Aggregation"):
            v = obj.get(kind)
            if isinstance(v, dict):
                ent = (((v.get("Expression") or {}).get("SourceRef") or {}).get("Entity"))
                if kind == "Aggregation":
                    inner = (v.get("Expression") or {}).get("Column") or {}
                    ent = ((inner.get("Expression") or {}).get("SourceRef") or {}).get("Entity")
                    if ent and inner.get("Property"):
                        out.append(("Column", ent, inner["Property"]))
                elif ent and v.get("Property"):
                    out.append((kind, ent, v["Property"]))
        for v in obj.values():
            _fields_in(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _fields_in(v, out)
    elif isinstance(obj, str) and obj[:1] in "{[" and len(obj) > 2:
        try:
            _fields_in(json.loads(obj), out)
        except ValueError:
            pass
    return out


def _dedupe(seq):
    return list(dict.fromkeys(seq))


def read_report(root, rep_dir, files):
    """[(page, [(visual id, type, [fields]), ...], file)] from a PBIR folder or a legacy report.json."""
    pages = []
    legacy = rep_dir + "/report.json"
    if legacy in files:
        try:
            rj = json.loads(_read(os.path.join(root, legacy)))
        except ValueError:
            rj = {}
        for s in rj.get("sections", []):
            vis = []
            for n, vc in enumerate(s.get("visualContainers", [])):
                try:
                    cfg = json.loads(vc.get("config", "{}"))
                except ValueError:
                    cfg = {}
                vid = cfg.get("name") or "visual%d" % n
                vt = ((cfg.get("singleVisual") or {}).get("visualType")) or "?"
                vis.append((vid, vt, _dedupe(_fields_in(vc, []))))
            pages.append((s.get("displayName") or s.get("name", "?"), vis, legacy))
    page_files = sorted(f for f in files if f.startswith(rep_dir + "/definition/pages/") and f.endswith("/page.json"))
    for pf in page_files:
        pdir = pf[:-len("/page.json")]
        try:
            pj = json.loads(_read(os.path.join(root, pf)))
        except ValueError:
            pj = {}
        vis = []
        for vf in sorted(f for f in files if f.startswith(pdir + "/visuals/") and f.endswith("/visual.json")):
            try:
                vj = json.loads(_read(os.path.join(root, vf)))
            except ValueError:
                continue
            vis.append((vj.get("name") or vf.split("/")[-2], (vj.get("visual") or {}).get("visualType", "?"),
                        _dedupe(_fields_in(vj, [])), vf))
        pages.append((pj.get("displayName") or pdir.split("/")[-1], vis, pf))
    return pages


def powerbi_reader(root, all_files, cfg):
    R = "powerbi"
    things, links, flags, seen = [], [], [], {}
    models = sorted({f.split(".SemanticModel/")[0] + ".SemanticModel" for f in all_files if ".SemanticModel/" in f})
    reports = sorted({f.split(".Report/")[0] + ".Report" for f in all_files if ".Report/" in f})
    pbix = [f for f in all_files if f.lower().endswith(".pbix")]
    pbi_cfg = cfg.get("powerbi") or {}
    service_links = []
    if not models:
        for f in all_files:
            if f.endswith((".md", ".txt", ".url", ".json")) and os.path.getsize(os.path.join(root, f)) < 200_000:
                for m in re.finditer(r"https://app\.powerbi\.com/(?:groups|reports|apps|links)/[^\s)\"'>]+", _read(os.path.join(root, f))):
                    service_links.append((f, m.group(0)))
    if not models and (pbix or service_links or pbi_cfg.get("service")):
        where = ", ".join(pbix[:3] + ["%s (%s)" % (u[:60], f) for f, u in service_links[:2]] +
                          (["`map.powerbi.service` in the config"] if pbi_cfg.get("service") else []))
        flags.append({"kind": "powerbi-needs-export", "thing": "powerbi",
                      "text": "Power BI lives only in the service or a .pbix (%s): nothing mapped. Needed: save it as a "
                              "Power BI project (File > Save as > .pbip, model and report as folders), or the service's "
                              "REST API (a workspace id and a token: GET /groups/{id}/datasets, /reports, /apps)" % where})
        for f in pbix:
            seen[f] = _file_sha(root, f)
        return {"things": things, "links": links, "flags": flags, "files": seen,
                "summary": "Power BI: not mapped, needs a .pbip export or the service's API"}
    if not models and not reports:
        return None

    tables, rels, model_file_of = {}, [], {}
    for md in models:
        mfiles = [f for f in all_files if f.startswith(md + "/")]
        for f in mfiles:
            seen[f] = _file_sha(root, f)
        tm = [f for f in mfiles if f.endswith(".tmdl")]
        for f in tm:
            txt = _read(os.path.join(root, f))
            for t, e in read_tmdl_tables(txt).items():
                tables[t] = e; model_file_of[t] = f
            rels.extend(dict(r, file=f) for r in read_tmdl_relationships(txt))
        if md + "/model.bim" in mfiles:
            bt, br = read_bim(_read(os.path.join(root, md + "/model.bim")))
            for t in bt:
                model_file_of[t] = md + "/model.bim"
            tables.update(bt)
            rels.extend(dict(r, file=md + "/model.bim") for r in br)

    measures = {}   # name -> table
    for t, e in tables.items():
        things.append({"id": "pbi-table:" + t, "kind": "pbi-table", "name": t, "file": model_file_of[t],
                       "columns": sorted(e["columns"]), "measures": sorted(e["measures"])})
        for ms in e["measures"]:
            measures[ms] = t
    # sources: what each table loads (an M expression: a file, a database, a web address)
    for t, e in tables.items():
        for src in e["sources"]:
            for m in re.finditer(r'(File\.Contents|Folder\.Files|Folder\.Contents|Excel\.Workbook|Csv\.Document|'
                                 r'Sql\.Databases?|Web\.Contents|SharePoint\.(?:Files|Contents|Tables)|OData\.Feed|'
                                 r'PostgreSQL\.Database|Odbc\.DataSource)\s*\(\s*"([^"]+)"', src):
                fn, arg = m.group(1), m.group(2).replace("\\\\", "\\")
                sid = "pbi-source:" + arg
                if sid not in {x["id"] for x in things}:
                    things.append({"id": sid, "kind": "pbi-source", "connector": fn, "path": arg})
                links.append(_rlink(R, "pbi-table:" + t, sid, "loads", model_file_of[t], m.group(2)))
                if fn in ("File.Contents", "Folder.Files", "Folder.Contents") and PERSONAL_PATH_RE.search(arg):
                    flags.append({"kind": "pbi-personal-source", "thing": sid,
                                  "text": "table %s loads %s, a file on someone's own computer: the service cannot "
                                          "refresh it (move it to SharePoint, a share or a database)" % (t, arg),
                                  "check": {"reader": R, "file": model_file_of[t], "contains": m.group(2)}})
    # measures: what each reads (tables, other measures)
    used_measures = set()
    for t, e in tables.items():
        for ms, dax in e["measures"].items():
            things.append({"id": "pbi-measure:%s" % ms, "kind": "pbi-measure", "table": t, "dax": dax[:200]})
            for tt in _dedupe(m.group(1) or m.group(2) for m in re.finditer(r"'([^']+)'\s*\[|\b([A-Za-z_]\w*)\s*\[", dax)):
                if tt in tables:
                    links.append(_rlink(R, "pbi-measure:" + ms, "pbi-table:" + tt, "reads", model_file_of[t], tt))
            for ref in _dedupe(re.findall(r"(?<![\w'\]])\[([^\]]+)\]", dax)):
                if ref in measures and ref != ms:
                    used_measures.add(ref)
                    links.append(_rlink(R, "pbi-measure:" + ms, "pbi-measure:" + ref, "uses", model_file_of[t], "[%s]" % ref))
    # relationships: missing ends, ambiguous paths
    pairs, adj = {}, {}
    for r in rels:
        (ft, fc), (tt, tc) = r["fromColumn"], r["toColumn"]
        rid = "pbi-relationship:%s.%s->%s.%s" % (ft, fc, tt, tc)
        things.append({"id": rid, "kind": "pbi-relationship", "active": r["active"], "both": r["both"], "file": r["file"]})
        links.append(_rlink(R, "pbi-table:" + ft, "pbi-table:" + tt, "relates", r["file"], fc))
        bad = [x for x in ((ft, fc), (tt, tc)) if x[0] not in tables or (tables[x[0]]["columns"] and x[1] not in tables[x[0]]["columns"])]
        if bad:
            flags.append({"kind": "pbi-missing-relationship", "thing": rid,
                          "text": "relationship %s.%s -> %s.%s names %s, not in the model" % (
                              ft, fc, tt, tc, ", ".join("%s.%s" % b for b in bad))})
            continue
        if r["active"]:
            key = tuple(sorted((ft, tt)))
            pairs.setdefault(key, []).append(rid)
            adj.setdefault(ft, []).append((tt, rid)); adj.setdefault(tt, []).append((ft, rid))
    amb = set()
    for key, rids in pairs.items():
        if len(rids) > 1:
            amb.add(key)
            flags.append({"kind": "pbi-ambiguous-relationship", "thing": rids[0],
                          "text": "%d active relationships between %s and %s: the filter path is ambiguous (keep one "
                                  "active, use USERELATIONSHIP for the other)" % (len(rids), key[0], key[1])})
    # a cycle of active relationships (two paths between the same tables), when no pair already explains it
    parent, cyc = {}, []

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    for key, rids in pairs.items():
        if key in amb:
            continue
        a, b = find(key[0]), find(key[1])
        if a == b:
            cyc.append(key)
        else:
            parent[a] = b
    for key in cyc:
        flags.append({"kind": "pbi-ambiguous-relationship", "thing": pairs[key][0],
                      "text": "active relationships form a loop through %s and %s: two filter paths between the same "
                              "tables" % key})

    def connected(a, b):
        if a == b:
            return True
        todo, done = [a], {a}
        while todo:
            x = todo.pop()
            for y, _ in adj.get(x, []):
                if y == b:
                    return True
                if y not in done:
                    done.add(y); todo.append(y)
        return False
    # report: pages, visuals, the fields each uses
    for rd_ in reports:
        rfiles = [f for f in all_files if f.startswith(rd_ + "/")]
        for f in rfiles:
            seen[f] = _file_sha(root, f)
        rname = os.path.basename(rd_)[:-len(".Report")]
        things.append({"id": "pbi-report:" + rname, "kind": "pbi-report", "path": rd_})
        for page, vis, pf in read_report(root, rd_, rfiles):
            pid = "pbi-page:%s/%s" % (rname, page)
            things.append({"id": pid, "kind": "pbi-page", "report": rname, "file": pf})
            links.append(_rlink(R, "pbi-report:" + rname, pid, "contains", pf, page))
            for v in vis:
                vid_, vt, fields = v[0], v[1], v[2]
                vfile = v[3] if len(v) > 3 else pf
                vid = "pbi-visual:%s/%s/%s" % (rname, page, vid_)
                things.append({"id": vid, "kind": "pbi-visual", "type": vt, "file": vfile})
                links.append(_rlink(R, pid, vid, "contains", vfile, vid_))
                ents = set()
                for kind, ent, prop in fields:
                    ents.add(ent)
                    if kind == "Measure":
                        if prop in measures:
                            used_measures.add(prop)
                            links.append(_rlink(R, vid, "pbi-measure:" + prop, "uses", vfile, prop))
                        else:
                            flags.append({"kind": "pbi-missing-measure", "thing": vid,
                                          "text": "visual %s (%s, page %s) uses measure %s[%s], which is not in the model" % (
                                              vid_, vt, page, ent, prop),
                                          "check": {"reader": R, "file": vfile, "contains": prop}})
                    elif ent in tables:
                        links.append(_rlink(R, vid, "pbi-table:" + ent, "reads", vfile, prop))
                real = sorted(e for e in ents if e in tables)
                for i_, a in enumerate(real):
                    for b in real[i_ + 1:]:
                        if not connected(a, b):
                            flags.append({"kind": "pbi-missing-relationship", "thing": vid,
                                          "text": "visual %s (page %s) puts %s and %s together, but no active "
                                                  "relationship joins them: its numbers repeat or go blank" % (vid_, page, a, b)})
    for ms, t in sorted(measures.items()):
        if ms not in used_measures:
            flags.append({"kind": "pbi-unused-measure", "thing": "pbi-measure:" + ms,
                          "text": "measure %s[%s] is used by no visual and no other measure" % (t, ms),
                          "check": {"reader": R, "file": model_file_of[t], "contains": ms}})
    # apps: they exist only in the service; read from the API's answer saved as *.apps.json, when there is one
    for f in [f for f in all_files if f.endswith(".apps.json")]:
        seen[f] = _file_sha(root, f)
        try:
            apps = json.loads(_read(os.path.join(root, f))).get("value", [])
        except (ValueError, AttributeError):
            apps = []
        for a in apps:
            aid = "pbi-app:" + a.get("name", "?")
            things.append({"id": aid, "kind": "pbi-app", "file": f})
            for rep in a.get("reports", []):
                rn = rep.get("name") if isinstance(rep, dict) else rep
                links.append(_rlink(R, aid, "pbi-report:" + rn, "contains", f, rn))
                if "pbi-report:" + rn not in {x["id"] for x in things}:
                    flags.append({"kind": "pbi-missing-report", "thing": aid,
                                  "text": "app %s shows report %s, which is not in this project" % (a.get("name"), rn)})
    n = {k: sum(1 for x in things if x["kind"] == k) for k in ("pbi-source", "pbi-table", "pbi-relationship", "pbi-measure",
                                                              "pbi-page", "pbi-visual", "pbi-app")}
    return {"things": things, "links": links, "flags": flags, "files": seen,
            "summary": "Power BI: %d sources, %d tables, %d relationships, %d measures, %d pages, %d visuals, %d apps" % tuple(n.values())}


# Documents: Markdown, LaTeX, Word ─────────────────────────────────────────────────────────────────────────────

def _bib_keys(text):
    return set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", text))


def _md_links(text):
    out = [m.group(1) for m in re.finditer(r"(?<!!)\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)", text)]
    out += re.findall(r"\[\[([^\]|#]+)", text)
    out += re.findall(r"""href=["']([^"']+)["']""", text)
    return out


def _local_target(src, href, all_set):
    """A relative link's file, when it names one in the project; None for a web link or an anchor."""
    if re.match(r"^[a-z][\w+.-]*:", href, re.I) or href.startswith("#"):
        return None, False
    h = href.split("#")[0].split("?")[0]
    if not h:
        return None, False
    base = os.path.dirname(src)
    cand = os.path.normpath(os.path.join(base, h)).replace("\\", "/") if not h.startswith("/") else h.lstrip("/")
    for c in (cand, cand + ".md"):
        if c in all_set:
            return c, True
    return cand, False


RQ_DEF = re.compile(r"(?:\\textbf\{|\*\*|^|\n|[-*]\s+)\s*(RQ\s?\d+)\s*\}?\**\s*[:.)\u2014-]\s*(\S[^\n]{3,})", re.I)
RQ_ANY = re.compile(r"\bRQ\s?(\d+)\b", re.I)


def documents_reader(root, all_files, cfg):
    R = "documents"
    all_set = set(all_files)
    docs = [f for f in all_files if f.lower().endswith((".md", ".markdown", ".tex", ".docx"))]
    bibs = [f for f in all_files if f.lower().endswith(".bib")]
    if not docs:
        return None
    things, links, flags, seen = [], [], [], {}
    for f in docs + bibs:
        seen[f] = _file_sha(root, f)
    bib = {}
    for b in bibs:
        for k in _bib_keys(_read(os.path.join(root, b))):
            bib.setdefault(k, b)
            things.append({"id": "reference:" + k, "kind": "reference", "file": b})
    has_bib = bool(bibs)
    sections, figures, fig_refs, citations, rq_defs, rq_mentions = [], {}, {}, [], {}, []
    for f in docs:
        if f.endswith(".docx"):
            paras, text = docx_text(os.path.join(root, f))
            lines = []
            for st, t in paras:
                m = re.match(r"(?i)^heading\s?(\d)$|^title$", st)
                lines.append(("#" * int(m.group(1) or 1) + " " + t) if m else t)
            text = "\n".join(lines)
            kind = "md"
        else:
            text = _read(os.path.join(root, f))
            kind = "tex" if f.endswith(".tex") else "md"
            if kind == "md" and len(text) > MAX_PARSE:
                continue
        if kind == "tex":
            text_nc = re.sub(r"(?m)(?<!\\)%(?!\s*script:).*$", "", text)
            heads = [(m.start(), {"part": 0, "chapter": 1, "section": 2, "subsection": 3}[m.group(1)], m.group(2))
                     for m in re.finditer(r"\\(part|chapter|section|subsection)\*?\{([^}]*)\}", text_nc)]
        else:
            text_nc = re.sub(r"(?s)```.*?```", lambda m: "\n" * m.group(0).count("\n"), text)
            heads = [(m.start(), len(m.group(1)), m.group(2).strip()) for m in re.finditer(r"(?m)^(#{1,6})\s+(.+?)\s*#*$", text_nc)]
        starts = [h[0] for h in heads]

        def sec_at(pos, f=f, heads=heads, starts=starts):
            import bisect
            i = bisect.bisect_right(starts, pos) - 1
            return "section:%s#%s" % (f, heads[i][2]) if i >= 0 else "doc:" + f
        things.append({"id": "doc:" + f, "kind": "document", "path": f, "lines": text.count("\n") + 1})
        for _, lvl, title in heads:
            things.append({"id": "section:%s#%s" % (f, title), "kind": "section", "file": f, "level": lvl, "title": title})
            links.append(_rlink(R, "doc:" + f, "section:%s#%s" % (f, title), "contains", f, title))
        # citations: \cite{a,b}, [@a; @b]
        if kind == "tex":
            cites = [(m.start(), [k.strip() for k in m.group(1).split(",") if k.strip()])
                     for m in re.finditer(r"\\(?:no)?(?:cite|citep|citet|parencite|textcite|autocite|footcite)\w*\*?(?:\[[^\]]*\])*\{([^}]+)\}", text_nc)]
            for m in re.finditer(r"\\(?:bibliography|addbibresource)\{([^}]+)\}", text_nc):
                for b in m.group(1).split(","):
                    b = b.strip(); b = b if b.endswith(".bib") else b + ".bib"
                    bp = os.path.normpath(os.path.join(os.path.dirname(f), b)).replace("\\", "/")
                    if bp not in all_set and b not in all_set:
                        flags.append({"kind": "doc-missing-bibliography", "thing": "doc:" + f,
                                      "text": "%s uses the bibliography %s, which is not in the project" % (f, b)})
        else:
            cites = [(m.start(), [k.rstrip(".:") for k in re.findall(r"@([\w:.-]+)", m.group(0))])
                     for m in re.finditer(r"\[[^\]\[]*@[\w:.-]+[^\]\[]*\]", text_nc)]
            cites = [(p, [k for k in ks if not k.startswith(("fig:", "tbl:", "sec:", "eq:"))]) for p, ks in cites]
        for pos, keys in cites:
            if not keys:
                continue
            s0 = max(text_nc.rfind(". ", 0, pos), text_nc.rfind("\n", 0, pos)) + 1
            claim = re.sub(r"\s+", " ", text_nc[s0:pos]).strip()[:140]
            cid = "claim:%s:%d" % (f, text_nc.count("\n", 0, pos) + 1)
            things.append({"id": cid, "kind": "claim", "file": f, "text": claim, "section": sec_at(pos)})
            for k in keys:
                citations.append((f, k))
                links.append(_rlink(R, cid, "reference:" + k, "cites", f, k))
                if has_bib and k not in bib:
                    flags.append({"kind": "doc-missing-citation", "thing": cid,
                                  "text": "%s cites `%s` (line %d), which no bibliography holds (%s)" % (
                                      f, k, text_nc.count("\n", 0, pos) + 1, ", ".join(bibs[:2])),
                                  "check": {"reader": R, "file": f, "contains": k}})
        if cites and not has_bib:
            flags.append({"kind": "doc-missing-bibliography", "thing": "doc:" + f,
                          "text": "%s cites %d source(s) but the project has no .bib file" % (f, len(cites))})
        # figures: a label (or a Markdown id) and the image it shows; references to them
        if kind == "tex":
            for m in re.finditer(r"\\begin\{figure\*?\}([\s\S]*?)\\end\{figure\*?\}", text):
                body = m.group(1)
                lab = re.search(r"\\label\{([^}]+)\}", body)
                img = re.search(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", body)
                scr = re.search(r"%\s*script:\s*(\S+)", body)
                fid = lab.group(1) if lab else (img.group(1) if img else "figure@%d" % m.start())
                figures[fid] = {"file": f, "image": img.group(1) if img else None,
                                "script": scr.group(1) if scr else None, "labelled": bool(lab), "section": sec_at(m.start())}
            for m in re.finditer(r"\\(?:ref|autoref|cref|Cref|pageref|eqref|vref)\{([^}]+)\}", text_nc):
                for k in m.group(1).split(","):
                    fig_refs.setdefault(k.strip(), []).append(f)
        else:
            for m in re.finditer(r"!\[([^\]]*)\]\(\s*([^)\s]+)\s*\)(\{[^}]*\})?", text_nc):
                attrs = m.group(3) or ""
                idm = re.search(r"#((?:fig:)?[\w:.-]+)", attrs)
                scr = re.search(r"script\s*=\s*\"?([^\"\s}]+)", attrs)
                fid = idm.group(1) if idm else m.group(2)
                figures[fid] = {"file": f, "image": m.group(2), "script": scr.group(1) if scr else None,
                                "labelled": bool(idm), "section": sec_at(m.start())}
            for m in re.finditer(r"(?:@|\\ref\{)((?:fig|tbl):[\w:.-]+)", text_nc):
                fig_refs.setdefault(m.group(1).rstrip(".:"), []).append(f)
            for m in re.finditer(r"(?im)^(?:figure|fig\.?)\s+(\d+)\s*[:.]", text_nc):   # a Word caption "Figure 3: ..."
                figures["Figure %s" % m.group(1)] = {"file": f, "image": None, "script": None, "labelled": True,
                                                     "section": sec_at(m.start()), "caption": True}
            for m in re.finditer(r"(?i)\b(?:figure|fig\.)\s+(\d+)\b", text_nc):
                at_start = m.start() == text_nc.rfind("\n", 0, m.start()) + 1
                if not (at_start and re.match(r"\s*[:.]", text_nc[m.end():])):   # not the caption itself
                    fig_refs.setdefault("Figure %s" % m.group(1), []).append(f)
        for m in RQ_DEF.finditer(text_nc):
            q = m.group(1).upper().replace(" ", "")
            rq_defs.setdefault(q, {"file": f, "text": m.group(2)[:120], "section": sec_at(m.start(1))})
        for m in RQ_ANY.finditer(text_nc):
            rq_mentions.append(("RQ" + m.group(1), sec_at(m.start()), f))
        # links to other files (a generic reference)
        for href in _md_links(text) if kind == "md" else re.findall(r"\\(?:input|include)\{([^}]+)\}", text_nc):
            tgt, ok = _local_target(f, href if kind == "md" or href.endswith(".tex") else href + ".tex", all_set)
            if tgt and ok:
                links.append(_rlink(R, "doc:" + f, "file:" + tgt, "references", f, href))
            elif tgt and kind == "md" and not f.endswith(".docx") and re.search(r"\]\(\s*<?%s" % re.escape(href), text):
                flags.append({"kind": "broken-link", "thing": "doc:" + f,
                              "text": "%s links to %s, which is not in the project" % (f, href),
                              "check": {"reader": R, "file": f, "contains": href}})

    # scripts that make figures, and the data each reads
    scripts = [p for p in all_files if p.lower().endswith(SCRIPT_EXT)]
    script_txt = {p: _read(os.path.join(root, p)) for p in scripts if os.path.getsize(os.path.join(root, p)) < MAX_PARSE}
    makes = {}
    for p, s in script_txt.items():
        lits = set(re.findall(r"""["']([^"'\n]{3,200})["']""", s))
        for lit in lits:
            b = os.path.basename(lit)
            if b.lower().endswith(IMG_EXT):
                makes.setdefault(os.path.splitext(b)[0], p)
        datas = sorted(l for l in lits if l.lower().endswith(DATA_EXT))
        if any(l.lower().endswith(IMG_EXT) for l in lits):
            things.append({"id": "script:" + p, "kind": "script", "file": p})
            for dpath in datas:
                did = "data:" + dpath
                if did not in {x["id"] for x in things}:
                    things.append({"id": did, "kind": "data", "path": dpath,
                                   "exists": any(dpath == a or a.endswith("/" + dpath.lstrip("./")) for a in all_files)})
                links.append(_rlink(R, "script:" + p, did, "reads", p, dpath))
    mk = _read(os.path.join(root, "Makefile")) if "Makefile" in all_set else ""
    for m in re.finditer(r"(?m)^([^\s:#][^:=\n]*?)\s*:\s*([^=\n]*)$", mk):
        for tgt in m.group(1).split():
            if tgt.lower().endswith(IMG_EXT):
                for dep in m.group(2).split():
                    if dep.lower().endswith(SCRIPT_EXT):
                        makes.setdefault("decl:" + os.path.splitext(os.path.basename(tgt))[0], dep)
    for fid, fg in figures.items():
        gid = "figure:" + fid
        things.append({"id": gid, "kind": "figure", "file": fg["file"], "image": fg["image"], "section": fg["section"]})
        links.append(_rlink(R, fg["section"], gid, "contains", fg["file"], fid if fg["labelled"] else (fg["image"] or fid)))
        stem = os.path.splitext(os.path.basename(fg["image"]))[0] if fg["image"] else None
        declared = fg["script"] or (makes.get("decl:" + stem) if stem else None)
        maker = makes.get(stem) if stem else None
        if declared:
            dp = os.path.normpath(os.path.join(os.path.dirname(fg["file"]), declared)).replace("\\", "/")
            if declared in all_set or dp in all_set:
                links.append(_rlink(R, "script:" + (declared if declared in all_set else dp), gid, "makes",
                                    fg["file"] if fg["script"] else "Makefile", declared))
            else:
                flags.append({"kind": "doc-figure-script-gone", "thing": gid,
                              "text": "figure %s (%s) says it is made by %s, which is no longer in the project" % (
                                  fid, fg["file"], declared),
                              "check": {"reader": R, "file": fg["file"] if fg["script"] else "Makefile", "contains": declared}})
        elif maker:
            links.append(_rlink(R, "script:" + maker, gid, "makes", maker, stem))
        if fg["labelled"] and not fig_refs.get(fid):
            flags.append({"kind": "doc-figure-unreferenced", "thing": gid,
                          "text": "figure %s (%s) is never referenced in the text" % (fid, fg["file"]),
                          "check": {"reader": R, "file": fg["file"], "contains": fid}})
        elif not fg["labelled"]:
            things[-1]["unlabelled"] = True
    for q, d in sorted(rq_defs.items()):
        qid = "question:" + q
        things.append({"id": qid, "kind": "question", "file": d["file"], "text": d["text"], "section": d["section"]})
        where = sorted({s for (qq, s, _) in rq_mentions if qq == q and s != d["section"]})
        for s in where:
            links.append(_rlink(R, s, qid, "answers", s.split(":", 1)[1].split("#")[0], q.replace("RQ", "RQ")))
        if not where:
            flags.append({"kind": "doc-question-unanswered", "thing": qid,
                          "text": "%s (\"%s\", %s) is asked but no other chapter or section comes back to it" % (
                              q, d["text"][:60], d["file"])})
    n = {k: sum(1 for x in things if x["kind"] == k) for k in ("document", "section", "claim", "reference", "figure", "script", "data", "question")}
    return {"things": things, "links": links, "flags": flags, "files": seen,
            "summary": "documents: %d files, %d sections, %d claims citing, %d references, %d figures, %d scripts, %d data, %d questions" % tuple(n.values())}


# Any folder: headings, links, references, sizes ────────────────────────────────────────────────────────────────

def folder_reader(root, all_files, cfg, taken=()):
    R = "folder"
    taken = set(taken)
    rest = [f for f in all_files if f not in taken and not f.endswith(CODE_EXT)]
    if not rest:
        return None
    all_set = set(all_files)
    things, links, flags, seen = [], [], [], {}
    total = 0
    for f in rest:
        full = os.path.join(root, f)
        size = os.path.getsize(full)
        total += size
        ext = os.path.splitext(f)[1].lower()
        is_text = ext in TEXT_EXT or ext in (".md", ".markdown") or (not ext and size < 200_000)
        seen[f] = "%d:%d" % (size, int(os.stat(full).st_mtime_ns // 1_000_000_000)) if size > BIG_BYTES else _file_sha(root, f)
        t = {"id": "file:" + f, "kind": "file", "path": f, "bytes": size}
        if size > BIG_BYTES:
            things.append(t)
            flags.append({"kind": "big-file", "thing": t["id"],
                          "text": "%s is %d MB: too big to read whole (over %d MB)" % (f, size // (1024 * 1024), BIG_BYTES // (1024 * 1024))})
            continue
        if not is_text:
            things.append(t); continue
        txt = _read(full)
        t["lines"] = txt.count("\n") + (1 if txt and not txt.endswith("\n") else 0)
        if t["lines"] > BIG_FILE or len(txt) > MAX_PARSE:
            flags.append({"kind": "big-file", "thing": t["id"],
                          "text": "%s is %d lines: too big to read whole (over %d)" % (f, t["lines"], BIG_FILE)})
        if len(txt) > MAX_PARSE:
            things.append(t); continue
        heads = re.findall(r"(?m)^#{1,6}\s+(.+?)\s*#*$", txt) if ext in (".md", ".markdown", ".txt", "") else []
        heads += re.findall(r"(?m)^(\S[^\n]{1,80})\n[=\-~^]{3,}\s*$", txt) if ext in (".rst", ".txt") else []
        heads += re.findall(r"(?m)^\*+\s+(.+)$", txt) if ext == ".org" else []
        heads += re.findall(r"(?is)<h[1-6][^>]*>(.*?)</h[1-6]>", txt) if ext in (".html", ".htm") else []
        t["headings"] = [re.sub(r"<[^>]+>", "", h).strip()[:80] for h in heads][:30]
        things.append(t)
        for href in _md_links(txt) + re.findall(r"`([\w./-]+\.\w{1,5})`", txt):
            tgt, ok = _local_target(f, href, all_set)
            if not tgt:
                if href.startswith("http"):
                    links.append(_rlink(R, "file:" + f, "url:" + href, "links", f, href))
            elif ok:
                links.append(_rlink(R, "file:" + f, "file:" + tgt, "references", f, href))
            elif not href.startswith("`") and href in txt and re.search(r"\]\(\s*<?%s" % re.escape(href), txt):
                flags.append({"kind": "broken-link", "thing": "file:" + f,
                              "text": "%s links to %s, which is not in the folder" % (f, href),
                              "check": {"reader": R, "file": f, "contains": href}})
    return {"things": things, "links": links, "flags": flags, "files": seen,
            "summary": "folder: %d other files, %d KB, %d with headings" % (
                len(rest), total // 1024, sum(1 for x in things if x.get("headings")))}


# ── Workflow outside the repo (M9): runners, CLIs, browsers, remotes, deploy configs, services, data sources ──
# What lives outside the repo becomes things and links on the map, each with direct references (URLs, project/repo/app
# ids, accounts/profiles, where secrets live — NEVER secret values) and a check (reachable, logged in, still exists, or
# a browser probe with its last confirmed date).

ADDED_REL = ".board/map-added.json"
CONFIRM_DAYS = 14
CHECK_KINDS = ("contains", "exists", "run", "probe")
EXTERNAL_KINDS = ("runner", "external-cli", "browser-profile", "git-remote", "external-service", "external-datasource",
                  "secret-store")
AGENT_CLIS = ("agy", "claude")
BASE_CLIS = ("git", "gh", "tailscale")
PROJECT_CLIS = (
    ("node", ("package.json",)),
    ("pnpm", ("pnpm-lock.yaml", "package.json")),
    ("npm", ("package.json",)),
    ("python3", ("pyproject.toml", "requirements.txt", ".py")),
    ("uv", ("pyproject.toml", "uv.lock")),
    ("sqlite3", (".kit/config.json",)),
    ("vercel", ("vercel.json",)),
    ("modal", ("modal.App",)),
    ("docker", ("Dockerfile", "docker-compose.yml", "docker-compose.yaml")),
    ("psql", ("drizzle.config.ts", "drizzle.config.js", "prisma/schema.prisma")),
    ("gradle", ("settings.gradle.kts", "settings.gradle", "build.gradle.kts")),
    ("adb", ("settings.gradle.kts", "app/build.gradle.kts")),
)
_SECRET_FIELD_NAMES = {"secret", "token", "password", "passwd", "api_key", "apikey", "access_token",
                       "refresh_token", "private_key", "client_secret", "auth_secret", "database_url"}
_SECRET_VAL_PATTERNS = (
    re.compile(r"\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9]{12,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{24,}\b"),
    re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),   # credentialed URI user:pass@host
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
_ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]{2,})\s*=")
_SECRET_KEY_HINT = re.compile(
    r"(?:SECRET|TOKEN|KEY|PASSWORD|PASSWD|DSN|CREDENTIAL|AUTH|DATABASE_URL|DB_URL|API_URL|COMPARAISONS_URL|"
    r"HF_|MODAL_|VERCEL_|NEON_|STRIPE_|OPENAI_|ANTHROPIC_|SPOTIFY_|GITHUB_|SENTRY_|SUPABASE_|AWS_|POSTGRES_)",
    re.I,
)
_IGNORE_ENV_KEYS = {"NODE_ENV", "CI", "PORT", "HOST", "HOME", "PATH", "PWD", "TERM", "TZ", "DEBUG", "LANG",
                    "APLOMB_E2E", "NEXT_PUBLIC_APP_URL", "PYTHONUNBUFFERED"}


def _sanitize_url(url):
    """Strip embedded userinfo (user:pass@) and query/fragment tokens from URLs before recording on the map."""
    if not isinstance(url, str) or not url.strip():
        return url
    s = url.strip()
    try:
        from urllib.parse import urlsplit, urlunsplit
        parts = urlsplit(s)
        if not parts.scheme or not parts.netloc:
            return s
        host = parts.hostname or ""
        if ":" in host and not host.startswith("["):
            host = "[%s]" % host
        netloc = ("%s:%d" % (host, parts.port)) if parts.port else host
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    except ValueError:
        return re.sub(r"([a-z][a-z0-9+.-]*://)[^/\s@]+@", r"\1", s.split("?", 1)[0].split("#", 1)[0])


def _contains_secret_value(obj, path=""):
    """Return a reason string if `obj` holds a forbidden literal secret field or secret-shaped token, else None."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            sub = ("%s.%s" % (path, k)) if path else str(k)
            if kl in _SECRET_FIELD_NAMES and isinstance(v, str) and v.strip():
                return "forbidden secret field `%s` (store only where the secret is kept, never its value)" % sub
            err = _contains_secret_value(v, sub)
            if err:
                return err
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            err = _contains_secret_value(v, "%s[%d]" % (path, i))
            if err:
                return err
    elif isinstance(obj, str):
        for pat in _SECRET_VAL_PATTERNS:
            if pat.search(obj):
                return "secret-shaped value detected at `%s` (never store secrets on the map)" % (path or "value")
    return None


def _expand_home(path, home_dir=None):
    if path.startswith("~/") or path == "~":
        base = os.path.abspath(home_dir or os.path.expanduser("~"))
        return base if path == "~" else os.path.join(base, path[2:])
    return path


def _resolve_git_config(root):
    """Path to this repo's git config file (handles both normal .git dir and git worktree .git file)."""
    dotgit = os.path.join(root, ".git")
    if os.path.isdir(dotgit):
        cfg = os.path.join(dotgit, "config")
        return cfg if os.path.isfile(cfg) else None
    if os.path.isfile(dotgit):
        txt = _read(dotgit).strip()
        m = re.match(r"gitdir:\s*(.+)", txt)
        if m:
            gdir = m.group(1).strip()
            if not os.path.isabs(gdir):
                gdir = os.path.normpath(os.path.join(root, gdir))
            cdir = os.path.join(gdir, "commondir")
            if os.path.isfile(cdir):
                rel = _read(cdir).strip()
                base = rel if os.path.isabs(rel) else os.path.normpath(os.path.join(gdir, rel))
                cfg = os.path.join(base, "config")
                if os.path.isfile(cfg):
                    return cfg
            cfg = os.path.join(gdir, "config")
            return cfg if os.path.isfile(cfg) else None
    return None


def _parse_git_remotes(root, home_dir=None):
    """(remotes: [{name, url, host, repo}], user_account: str|None) read directly from git config."""
    remotes, user_name, user_email = [], None, None
    cfg_path = _resolve_git_config(root)
    if cfg_path:
        sec, cur = None, None
        for raw in _read(cfg_path).splitlines():
            ln = raw.strip()
            if not ln or ln.startswith(("#", ";")):
                continue
            m = re.match(r'^\[(\w+)(?:\s+"([^"]+)")?\]$', ln)
            if m:
                sec, cur = m.group(1).lower(), m.group(2)
                continue
            if "=" in ln:
                k, v = [x.strip() for x in ln.split("=", 1)]
                kl = k.lower()
                if sec == "remote" and cur and kl == "url":
                    remotes.append({"name": cur, "url": v})
                elif sec == "user" and kl == "name":
                    user_name = v
                elif sec == "user" and kl == "email":
                    user_email = v
    if not user_email:
        gcfg = os.path.join(os.path.abspath(home_dir or os.path.expanduser("~")), ".gitconfig")
        if os.path.isfile(gcfg):
            sec = None
            for raw in _read(gcfg).splitlines():
                ln = raw.strip()
                m = re.match(r'^\[(\w+)', ln)
                if m:
                    sec = m.group(1).lower(); continue
                if sec == "user" and "=" in ln:
                    k, v = [x.strip() for x in ln.split("=", 1)]
                    if k.lower() == "email":
                        user_email = v
                    elif k.lower() == "name" and not user_name:
                        user_name = v
    account = user_email or user_name or None
    out = []
    for r in remotes:
        u = r["url"]
        host, repo, web_url = None, None, None
        # Strip embedded userinfo if any so credentials never leak into the map
        u_clean = re.sub(r"^([a-z][a-z0-9+.-]*://)[^/\s@]+@", r"\1", u)
        m_https = re.match(r"^https?://([^/]+)/(.+?)(?:\.git)?/?$", u_clean)
        m_ssh = re.match(r"^(?:ssh://)?(?:[^@]+@)?([^:/]+)[:/](.+?)(?:\.git)?/?$", u_clean)
        if m_https:
            host, repo = m_https.group(1), m_https.group(2)
            web_url = "https://%s/%s" % (host, repo)
        elif m_ssh and not u_clean.startswith(("/", ".", "file:")):
            host, repo = m_ssh.group(1), m_ssh.group(2)
            web_url = "https://%s/%s" % (host, repo)
        out.append({"name": r["name"], "url": u_clean, "host": host, "repo": repo, "web_url": web_url, "account": account})
    return out, account


def _discover_browser_profiles(home_dir=None):
    """Discover real browser profiles (metadata only; never reads cookies, logins, or passwords)."""
    home = os.path.abspath(home_dir or os.path.expanduser("~"))
    found = []
    chromium_roots = [
        ("Chrome", ".config/google-chrome"),
        ("Chromium", ".config/chromium"),
        ("Brave", ".config/BraveSoftware/Brave-Browser"),
        ("Edge", ".config/microsoft-edge"),
        ("Chrome", "Library/Application Support/Google/Chrome"),
        ("Brave", "Library/Application Support/BraveSoftware/Brave-Browser"),
    ]
    for bname, rel in chromium_roots:
        base = os.path.join(home, rel)
        if not os.path.isdir(base):
            continue
        ls_path = os.path.join(base, "Local State")
        profs = {}
        if os.path.isfile(ls_path):
            try:
                ic = (json.loads(_read(ls_path)).get("profile") or {}).get("info_cache") or {}
                for pdir, meta in sorted(ic.items()):
                    if isinstance(meta, dict) and os.path.isdir(os.path.join(base, pdir)):
                        profs[pdir] = {"display": meta.get("name") or pdir, "account": meta.get("user_name") or None}
            except (ValueError, AttributeError):
                pass
        if not profs:
            try:
                for ent in sorted(os.listdir(base)):
                    if (ent == "Default" or ent.startswith("Profile ")) and os.path.isfile(os.path.join(base, ent, "Preferences")):
                        profs[ent] = {"display": ent, "account": None}
            except OSError:
                pass
        for pdir, meta in profs.items():
            slug = re.sub(r"[^\w.-]+", "-", ("%s/%s" % (bname.lower(), pdir)).lower()).strip("-")
            found.append({
                "id": "browser:" + slug,
                "kind": "browser-profile",
                "name": "%s (%s)" % (bname, meta["display"]),
                "browser": bname,
                "profile": pdir,
                "profile_name": meta["display"],
                "account": meta["account"],
                "refs": {"profile": "%s / %s" % (bname, meta["display"]), "path": "~/%s/%s" % (rel, pdir),
                         **({"account": meta["account"]} if meta["account"] else {})},
                "check": {"probe": "Open %s (%s) and verify signed-in sessions for project services" % (bname, meta["display"]),
                          "confirmed": None},
            })
    ff_ini = os.path.join(home, ".mozilla", "firefox", "profiles.ini")
    if os.path.isfile(ff_ini):
        cur = {}
        for raw in _read(ff_ini).splitlines() + ["[EOF]"]:
            ln = raw.strip()
            if ln.startswith("["):
                if cur.get("Name") and cur.get("Path"):
                    pdir = cur["Path"]
                    slug = re.sub(r"[^\w.-]+", "-", ("firefox/" + cur["Name"]).lower()).strip("-")
                    found.append({
                        "id": "browser:" + slug,
                        "kind": "browser-profile",
                        "name": "Firefox (%s)" % cur["Name"],
                        "browser": "Firefox",
                        "profile": cur["Name"],
                        "profile_name": cur["Name"],
                        "account": None,
                        "refs": {"profile": "Firefox / %s" % cur["Name"], "path": "~/.mozilla/firefox/%s" % pdir},
                        "check": {"probe": "Open Firefox (%s) and verify signed-in sessions for project services" % cur["Name"],
                                  "confirmed": None},
                    })
                cur = {}
            elif "=" in ln:
                k, v = ln.split("=", 1)
                cur[k.strip()] = v.strip()
    return found


def _read_env_keys_only(path):
    """Parse ONLY variable names from an env file (never reads or retains values after `=`)."""
    keys = []
    if not os.path.isfile(path):
        return keys
    for line in _read(path).splitlines():
        m = _ENV_KEY_RE.match(line)
        if m:
            k = m.group(1)
            if k not in keys:
                keys.append(k)
    return keys


def _hf_check_cmd(repo_id, repo_type="dataset"):
    """Self-contained stdlib check for Hugging Face dataset/model reachability + auth (never prints the token)."""
    safe_id = re.sub(r"[^A-Za-z0-9._/-]", "", repo_id)
    ep = "datasets" if repo_type == "dataset" else "models"
    code = (
        "import os,sys,urllib.request;"
        "p=os.path.join(os.environ.get('HF_HOME') or os.path.expanduser('~/.cache/huggingface'),'token');"
        "t=(os.environ.get('HF_TOKEN') or (open(p).read().strip() if os.path.isfile(p) else ''));"
        "req=urllib.request.Request('https://huggingface.co/api/%s/%s',"
        "headers=({'Authorization':'Bearer '+t} if t else {}));"
        "\ntry:\n urllib.request.urlopen(req,timeout=6).read(1)\n"
        "except Exception as e:\n sys.stderr.write(str(e)+'\\n'); sys.exit(1)"
    ) % (ep, safe_id)
    return 'python3 -I -c "%s"' % code


def _http_check_cmd(url):
    safe_url = url.replace('"', "").replace("'", "")
    return (
        'python3 -I -c "import sys,urllib.request\n'
        'try:\n urllib.request.urlopen(\'%s\',timeout=2).read(1)\n'
        'except Exception as e:\n sys.stderr.write(str(e)+\'\\n\'); sys.exit(1)"'
    ) % safe_url


def scan_external(root, all_files=None, cfg=None, home_dir=None):
    """Discover everything outside the repo that belongs to this project's workflow (M9).

    Returns {"things": [...], "links": [...], "flags": [...], "files": {rel: sha}, "summary": str}.
    Every external thing carries direct references (URLs, project/repo/app ids, accounts/profiles, where secrets live —
    never the secret) and a check (reachable, logged in, still exists, or a browser probe with its last confirmed date).
    """
    root = os.path.abspath(root)
    home = os.path.abspath(home_dir or os.path.expanduser("~"))
    cfg = cfg or {}
    if all_files is None:
        all_files = list_all(root)
    all_set = set(all_files)
    proj_name = os.path.basename(root.rstrip(os.sep)) or "project"
    things, links, flags, seen = [], [], [], {}
    thing_ids = set()

    def add_thing(t):
        if t["id"] not in thing_ids:
            thing_ids.add(t["id"])
            things.append(t)

    def add_link(frm, to, kind, file=None, evidence=None, check_obj=None):
        c = check_obj
        if c is None and file and evidence:
            c = {"reader": "workflow", "file": file, "contains": evidence}
        elif c is None and file:
            c = {"exists": [file]}
        key = (frm, to, kind)
        if not any((l["from"], l["to"], l["kind"]) == key for l in links):
            links.append({"from": frm, "to": to, "kind": kind, "check": c or {"exists": ["."]}})

    def track(rel):
        fp = os.path.join(root, rel)
        if os.path.isfile(fp) and rel not in seen:
            seen[rel] = _file_sha(root, rel)

    # 1. Read key manifests and dotfiles (explicitly including dot-dirs skipped by list_all)
    pkg = {}
    pkg_deps = set()
    if "package.json" in all_set:
        track("package.json")
        try:
            pkg = json.loads(_read(os.path.join(root, "package.json")))
            pkg_deps = set((pkg.get("dependencies") or {}).keys()) | set((pkg.get("devDependencies") or {}).keys())
        except (ValueError, AttributeError):
            pkg = {}

    kit_cfg = {}
    kit_cfg_rel = ".kit/config.json"
    if os.path.isfile(os.path.join(root, kit_cfg_rel)):
        track(kit_cfg_rel)
        try:
            kit_cfg = json.loads(_read(os.path.join(root, kit_cfg_rel)))
        except ValueError:
            kit_cfg = {}

    # 2. Git remotes
    remotes, git_account = _parse_git_remotes(root, home_dir=home)
    github_repo = None
    for r in remotes:
        rid = "remote:" + r["name"]
        if r["host"] == "github.com" and r["repo"] and not github_repo:
            github_repo = r["repo"]
        refs = {"url": r["web_url"] or r["url"], "remote_url": r["url"]}
        if r["repo"]:
            refs["repo_id"] = r["repo"]
        if r["account"]:
            refs["account"] = r["account"]
        # Check: git ls-remote verifies remote exists, is reachable, and credentials work
        add_thing({
            "id": rid,
            "kind": "git-remote",
            "name": "Git remote %s (%s)" % (r["name"], r["repo"] or r["url"]),
            "host": r["host"],
            "refs": refs,
            "check": {"run": "GIT_TERMINAL_PROMPT=0 git -c core.askPass=true ls-remote --exit-code %s HEAD >/dev/null 2>&1" % r["name"]},
        })
        add_link("repo:" + proj_name, rid, "pushes-to",
                 check_obj={"run": "git remote get-url %s >/dev/null 2>&1" % r["name"]})

    # 3. CLIs and runners on this computer
    installed_agents = [c for c in AGENT_CLIS if shutil.which(c)]
    for c in installed_agents:
        add_thing({
            "id": "cli:" + c,
            "kind": "external-cli",
            "name": "%s CLI" % c,
            "refs": {"path": shutil.which(c)},
            "check": {"run": "command -v %s >/dev/null 2>&1" % c},
        })
    if installed_agents:
        add_thing({
            "id": "runner:computer",
            "kind": "runner",
            "name": "Computer runner (%s)" % ", ".join(installed_agents),
            "clis": installed_agents,
            "refs": {"clis": installed_agents},
            "check": {"run": " || ".join("command -v %s >/dev/null 2>&1" % c for c in installed_agents)},
        })
        for c in installed_agents:
            add_link("runner:computer", "cli:" + c, "uses-cli", check_obj={"run": "command -v %s >/dev/null 2>&1" % c})

    # Base CLIs (git if git repo, gh if github remote or installed, tailscale if installed)
    if remotes or os.path.exists(os.path.join(root, ".git")):
        if shutil.which("git"):
            add_thing({
                "id": "cli:git",
                "kind": "external-cli",
                "name": "git CLI",
                "refs": {"path": shutil.which("git"), **({"account": git_account} if git_account else {})},
                "check": {"run": "command -v git >/dev/null 2>&1"},
            })
    if shutil.which("gh"):
        add_thing({
            "id": "cli:gh",
            "kind": "external-cli",
            "name": "GitHub CLI (gh)",
            "refs": {"path": shutil.which("gh"), "url": "https://github.com"},
            "check": {"run": "gh auth status >/dev/null 2>&1"},
        })
    if shutil.which("tailscale") and (kit_cfg or os.path.isfile(os.path.join(root, ".kit", "config.json"))):
        add_thing({
            "id": "cli:tailscale",
            "kind": "external-cli",
            "name": "Tailscale",
            "refs": {"path": shutil.which("tailscale")},
            "check": {"run": "tailscale status >/dev/null 2>&1"},
        })

    # Project-relevant CLIs (only when the project actually uses that ecosystem)
    has_py = any(f.endswith(".py") for f in all_files)
    for cli_name, triggers in PROJECT_CLIS:
        if not shutil.which(cli_name):
            continue
        relevant = any((t == ".py" and has_py) or t in all_set or os.path.isfile(os.path.join(root, t)) for t in triggers)
        if not relevant:
            continue
        chk = {"run": "command -v %s >/dev/null 2>&1" % cli_name}
        if cli_name == "vercel":
            chk = {"run": "vercel whoami >/dev/null 2>&1"}
        add_thing({
            "id": "cli:" + cli_name,
            "kind": "external-cli",
            "name": "%s CLI" % cli_name,
            "refs": {"path": shutil.which(cli_name)},
            "check": chk,
        })

    # 4. Browser profiles on this computer (metadata only; browser probes)
    for bp in _discover_browser_profiles(home_dir=home):
        add_thing(bp)

    # 5. Deploy configs
    if "vercel.json" in all_set:
        track("vercel.json")
        vtxt = _read(os.path.join(root, "vercel.json"))
        try:
            vj = json.loads(vtxt)
        except ValueError:
            vj = {}
        vp = {}
        vp_rel = ".vercel/project.json"
        if os.path.isfile(os.path.join(root, vp_rel)):
            try:
                vp = json.loads(_read(os.path.join(root, vp_rel)))
            except ValueError:
                vp = {}
        refs = {"url": "https://vercel.com", "secret_locations": ["Vercel project environment variables"]}
        if vp.get("projectId"):
            refs["project_id"] = vp["projectId"]
        if vp.get("orgId"):
            refs["org_id"] = vp["orgId"]
        if vj.get("framework"):
            refs["framework"] = vj["framework"]
        crons = [c.get("path") for c in (vj.get("crons") or []) if isinstance(c, dict) and c.get("path")]
        if crons:
            refs["crons"] = crons
        v_check = ({"run": "vercel whoami >/dev/null 2>&1"} if shutil.which("vercel") else
                   {"probe": "Open Vercel dashboard and confirm deployment & environment variables are active", "confirmed": None})
        add_thing({"id": "service:vercel", "kind": "external-service", "name": "Vercel (%s)" % proj_name,
                   "service": "vercel", "refs": refs, "check": v_check})
        ev = "framework" if "framework" in vtxt else "{"
        add_link("file:vercel.json", "service:vercel", "deploys-to", file="vercel.json", evidence=ev)
        if crons:
            add_thing({
                "id": "runner:scheduled",
                "kind": "runner",
                "name": "Scheduled runner (Vercel crons: %s)" % ", ".join(crons[:3]),
                "refs": {"crons": crons, "service": "service:vercel"},
                "check": {"reader": "workflow", "file": "vercel.json", "contains": crons[0]},
            })
            add_link("runner:scheduled", "service:vercel", "runs-on", file="vercel.json", evidence=crons[0])
            for cpath in crons:
                cfile = "app" + cpath + "/route.ts"
                for cand in (cfile, "src/" + cfile, "app" + cpath + "/route.js"):
                    if cand in all_set:
                        add_link("file:" + cand, "service:vercel", "scheduled-by", file="vercel.json", evidence=cpath)

    for dep_file, svc_id, svc_name, svc_url, id_re in (
        ("netlify.toml", "service:netlify", "Netlify", "https://app.netlify.com", None),
        ("fly.toml", "service:fly", "Fly.io", "https://fly.io/dashboard", r'^\s*app\s*=\s*["\']([^"\']+)["\']'),
        ("wrangler.toml", "service:cloudflare", "Cloudflare Workers", "https://dash.cloudflare.com", r'^\s*(?:name|account_id)\s*=\s*["\']([^"\']+)["\']'),
        ("render.yaml", "service:render", "Render", "https://dashboard.render.com", None),
        ("railway.json", "service:railway", "Railway", "https://railway.app/dashboard", None),
        ("railway.toml", "service:railway", "Railway", "https://railway.app/dashboard", None),
        (".firebaserc", "service:firebase", "Firebase", "https://console.firebase.google.com", r'"default"\s*:\s*"([^"]+)"'),
        ("firebase.json", "service:firebase", "Firebase", "https://console.firebase.google.com", None),
    ):
        if dep_file in all_set or os.path.isfile(os.path.join(root, dep_file)):
            track(dep_file)
            txt = _read(os.path.join(root, dep_file))
            refs = {"url": svc_url}
            if id_re:
                m = re.search(id_re, txt, re.M)
                if m:
                    refs["project_id"] = m.group(1)
            add_thing({"id": svc_id, "kind": "external-service", "name": svc_name, "service": svc_id.split(":", 1)[1],
                       "refs": refs, "check": {"probe": "Open %s and confirm project deployment is live" % svc_url, "confirmed": None}})
            add_link("file:" + dep_file, svc_id, "deploys-to", file=dep_file, evidence=txt.splitlines()[0].strip()[:40] if txt.strip() else None)

    # 6. GitHub Actions workflows
    gh_wf_dir = os.path.join(root, ".github", "workflows")
    if os.path.isdir(gh_wf_dir):
        wfs = sorted(f for f in os.listdir(gh_wf_dir) if f.endswith((".yml", ".yaml")))
        if wfs:
            gh_secrets, wf_rels = [], []
            for wf in wfs:
                rel = ".github/workflows/" + wf
                track(rel)
                wf_rels.append(rel)
                wtxt = _read(os.path.join(root, rel))
                for sm in re.findall(r"\$\{\{\s*secrets\.([A-Z0-9_]+)\s*\}\}", wtxt):
                    if sm not in gh_secrets:
                        gh_secrets.append(sm)
            gh_url = ("https://github.com/%s/actions" % github_repo) if github_repo else "https://github.com"
            refs = {"url": gh_url, "workflows": wf_rels}
            if github_repo:
                refs["repo_id"] = github_repo
            if gh_secrets:
                refs["secret_locations"] = [{"name": s, "where": "GitHub Actions repository secrets"} for s in gh_secrets]
            if shutil.which("gh"):
                gh_chk = {"run": "gh auth status >/dev/null 2>&1"}
            elif remotes:
                gh_chk = {"run": "GIT_TERMINAL_PROMPT=0 git -c core.askPass=true ls-remote --exit-code %s HEAD >/dev/null 2>&1" % remotes[0]["name"]}
            else:
                gh_chk = {"probe": "Open %s and confirm CI workflows run cleanly" % gh_url, "confirmed": None}
            add_thing({"id": "service:github-actions", "kind": "external-service", "name": "GitHub Actions",
                       "service": "github-actions", "refs": refs, "check": gh_chk})
            for rel in wf_rels:
                add_link("file:" + rel, "service:github-actions", "runs-on", file=rel, evidence="jobs:")

    # 7. Kit / Board / Artifact / MCP configs
    if kit_cfg:
        b_url = kit_cfg.get("board_url")
        if isinstance(b_url, str) and b_url.startswith(("http://", "https://")):
            b_clean = _sanitize_url(b_url)
            add_thing({
                "id": "service:board-server",
                "kind": "external-service",
                "name": "Local Board Server (%s)" % b_clean,
                "service": "board-server",
                "refs": {"url": b_clean},
                "check": {"run": _http_check_cmd(b_clean)},
            })
            add_link("file:" + kit_cfg_rel, "service:board-server", "connects-to", file=kit_cfg_rel, evidence=b_clean)
        kit_sub = kit_cfg.get("kit") or {}
        art = kit_sub.get("artifact") or {}
        aurl = (art.get("url") if isinstance(art, dict) else None) or kit_sub.get("artifact_url") or kit_cfg.get("artifact_url")
        if isinstance(aurl, str) and aurl.startswith(("http://", "https://")):
            a_clean = _sanitize_url(aurl)
            aid = a_clean.rstrip("/").split("/")[-1]
            refs = {"url": a_clean, "artifact_id": aid}
            if isinstance(art, dict) and art.get("prefix"):
                refs["prefix"] = art["prefix"]
            add_thing({
                "id": "service:claude-artifact",
                "kind": "external-service",
                "name": "Claude Artifact board (%s)" % aid,
                "service": "claude-artifact",
                "refs": refs,
                "check": {"probe": "Open %s in browser and confirm board artifact loads" % a_clean, "confirmed": None},
            })
            add_link("file:" + kit_cfg_rel, "service:claude-artifact", "connects-to", file=kit_cfg_rel, evidence=aid)
            add_thing({
                "id": "runner:cloud",
                "kind": "runner",
                "name": "Cloud runner (Claude Artifact / web)",
                "refs": {"url": a_clean, "artifact_id": aid},
                "check": {"probe": "Open Claude web / Artifact (%s) and verify cloud session access" % a_clean, "confirmed": None},
            })
            add_link("runner:cloud", "service:claude-artifact", "uses-service", file=kit_cfg_rel, evidence=aid)
        for mr in ((kit_cfg.get("kit") or {}).get("mcp_readers") or []):
            if isinstance(mr, str) and mr:
                add_thing({
                    "id": "service:mcp-reader/" + mr,
                    "kind": "external-service",
                    "name": "MCP Link Reader (%s)" % mr,
                    "service": mr,
                    "refs": {"connector": mr},
                    "check": {"probe": "Confirm %s MCP connector is signed in and can read links" % mr, "confirmed": None},
                })
                add_link("file:" + kit_cfg_rel, "service:mcp-reader/" + mr, "uses-service", file=kit_cfg_rel, evidence=mr)

    for mcp_rel in (".agents/mcp_config.json", ".mcp.json"):
        mcp_fp = os.path.join(root, mcp_rel)
        if os.path.isfile(mcp_fp):
            track(mcp_rel)
            try:
                ms = (json.loads(_read(mcp_fp)).get("mcpServers") or {})
            except (ValueError, AttributeError):
                ms = {}
            for sname, scfg in sorted(ms.items()):
                if not isinstance(scfg, dict):
                    continue
                sid = "service:mcp/" + re.sub(r"[^\w.-]+", "-", sname.lower()).strip("-")
                refs = {"server": sname}
                cmd = scfg.get("command")
                surl = _sanitize_url(scfg.get("url")) if isinstance(scfg.get("url"), str) else None
                if cmd:
                    refs["command"] = cmd
                if surl:
                    refs["url"] = surl
                env_keys = sorted((scfg.get("env") or {}).keys()) if isinstance(scfg.get("env"), dict) else []
                if env_keys:
                    refs["secret_locations"] = [{"name": k, "where": "%s env config" % mcp_rel} for k in env_keys]
                chk = ({"run": "command -v %s >/dev/null 2>&1" % cmd} if cmd else
                       {"probe": "Confirm MCP server %s (%s) is reachable" % (sname, surl or "configured"), "confirmed": None})
                add_thing({"id": sid, "kind": "external-service", "name": "MCP server (%s)" % sname,
                           "service": "mcp", "refs": refs, "check": chk})
                add_link("file:" + mcp_rel, sid, "configures", file=mcp_rel, evidence=sname)

    # 8. Databases, cloud services, and data sources referenced in code & config
    # Collect code/script/config files to scan (skip tests, fixtures, patches, big files)
    scan_files = [
        f for f in all_files
        if not _is_test(f)
        and "/fixtures/" not in ("/" + f)
        and not f.endswith((".patch", ".lock", ".min.js", ".svg", ".png", ".jpg"))
        and (f.endswith(CODE_EXT + (".mts", ".mjs", ".cts", ".cjs", ".toml", ".yaml", ".yml", ".kts", ".gradle", ".prisma"))
             or f in ("docs/DATA.md", "DATA.md", "CLAUDE.md"))
        and os.path.getsize(os.path.join(root, f)) < 150_000
    ]

    # Env secret names (KEYS ONLY — never values!)
    env_example_keys = _read_env_keys_only(os.path.join(root, ".env.example"))
    if env_example_keys:
        track(".env.example")
    env_local_keys = _read_env_keys_only(os.path.join(root, ".env.local"))
    env_dot_keys = _read_env_keys_only(os.path.join(root, ".env"))
    code_env_refs = {}   # var_name -> [files]

    drizzle_cfg = next((f for f in ("drizzle.config.ts", "drizzle.config.js", "drizzle.config.mjs") if f in all_set), None)
    prisma_cfg = "prisma/schema.prisma" if "prisma/schema.prisma" in all_set else None
    neon_files, pg_files, hf_repos, modal_apps, spotify_files = [], [], {}, {}, []
    sdk_hits = {}   # svc_id -> [(file, evidence)]

    SDK_PATTERNS = (
        ("service:supabase", "Supabase", "https://supabase.com/dashboard", "@supabase/supabase-js", r"@supabase/supabase-js|SUPABASE_URL"),
        ("service:stripe", "Stripe", "https://dashboard.stripe.com", "stripe", r"from\s+['\"]stripe['\"]|STRIPE_SECRET_KEY"),
        ("service:openai", "OpenAI API", "https://platform.openai.com", "openai", r"OPENAI_API_KEY|from\s+['\"]openai['\"]"),
        ("service:anthropic", "Anthropic API", "https://console.anthropic.com", "@anthropic-ai/sdk", r"ANTHROPIC_API_KEY|@anthropic-ai/sdk"),
        ("service:sentry", "Sentry", "https://sentry.io", "@sentry/", r"SENTRY_DSN|@sentry/"),
        ("service:upstash", "Upstash Redis", "https://console.upstash.com", "@upstash/redis", r"UPSTASH_REDIS|@upstash/redis"),
        ("service:resend", "Resend Email", "https://resend.com", "resend", r"RESEND_API_KEY|from\s+['\"]resend['\"]"),
    )

    for f in scan_files:
        txt = _read(os.path.join(root, f))
        # Env vars referenced in code
        for m in re.finditer(r"(?:process\.env\.|os\.environ\.get\(\s*['\"]|os\.environ\[\s*['\"])([A-Z][A-Z0-9_]{2,})", txt):
            vn = m.group(1)
            if vn not in _IGNORE_ENV_KEYS and _SECRET_KEY_HINT.search(vn):
                code_env_refs.setdefault(vn, [])
                if f not in code_env_refs[vn]:
                    code_env_refs[vn].append(f)
        # Neon / Postgres
        if "@neondatabase/serverless" in txt or "drizzle-orm/neon" in txt:
            neon_files.append((f, "@neondatabase/serverless" if "@neondatabase/serverless" in txt else "drizzle-orm/neon"))
        if ("drizzle-orm/node-postgres" in txt or "pgTable(" in txt or "DATABASE_URL" in txt) and not f.endswith(".md"):
            pg_files.append((f, "DATABASE_URL" if "DATABASE_URL" in txt else "pgTable" if "pgTable(" in txt else "drizzle-orm"))
        # Hugging Face dataset/model repos: hf_repos[repo_id] = {"type": "dataset"|"model", "refs": [(file, ev)]}
        if "huggingface" in txt.lower() or "hfdata" in f.lower():
            _NON_HF_EXT = (".py", ".sh", ".md", ".json", ".jsonl", ".tsv", ".csv", ".txt", ".kt", ".kts", ".ts", ".js",
                           ".wav", ".mp3", ".flac", ".pt", ".onnx", ".zip", ".tar", ".gz", ".png", ".svg", ".toml", ".yml", ".yaml")
            for m in re.finditer(r'(?:REPO|STORE)\s*=\s*["\']([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)["\']', txt):
                cand = m.group(1)
                if not cand.lower().endswith(_NON_HF_EXT):
                    entry = hf_repos.setdefault(cand, {"type": "dataset", "refs": []})
                    entry["refs"].append((f, cand))
            for m in re.finditer(r'huggingface\.co/(datasets/)?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)', txt):
                rtype = "dataset" if m.group(1) else "model"
                cand = m.group(2).rstrip(".,;:")
                if not cand.lower().endswith(_NON_HF_EXT) and not cand.startswith(("api/", "docs/", "spaces/")):
                    entry = hf_repos.setdefault(cand, {"type": rtype, "refs": []})
                    entry["refs"].append((f, cand))
            if f in ("docs/DATA.md", "DATA.md"):
                for ln in txt.splitlines():
                    low_ln = ln.lower()
                    if "hugging face" not in low_ln and "huggingface" not in low_ln:
                        continue
                    for m in re.finditer(r'`([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)`', ln):
                        cand = m.group(1)
                        if cand.lower().endswith(_NON_HF_EXT) or cand.startswith(("data-cache/", "datasets/", "stems/", "features/", "checkpoints/", "models/", "scripts/", "docs/", "pipeline/", "core/", "app/")):
                            continue
                        rtype = "dataset" if "dataset" in low_ln else "model"
                        entry = hf_repos.setdefault(cand, {"type": rtype, "refs": []})
                        entry["refs"].append((f, cand))
        # Modal cloud apps
        if "import modal" in txt or "modal.App(" in txt:
            for m in re.finditer(r'modal\.App\(\s*["\']([^"\']+)["\']', txt):
                modal_apps.setdefault(m.group(1), []).append((f, m.group(1)))
        # Spotify API
        if "api.spotify.com" in txt or "spotify.json" in txt:
            ev = "api.spotify.com" if "api.spotify.com" in txt else "spotify.json"
            spotify_files.append((f, ev))
        # General SDK services
        if not f.endswith(".md"):
            for sid, _sn, _su, _dep, pat in SDK_PATTERNS:
                m = re.search(pat, txt)
                if m:
                    sdk_hits.setdefault(sid, []).append((f, m.group(0)))

    # Database / Neon datasource
    uses_neon = "@neondatabase/serverless" in pkg_deps or bool(neon_files)
    uses_pg = uses_neon or bool(drizzle_cfg) or bool(prisma_cfg) or ("pg" in pkg_deps)
    if uses_pg:
        db_id = "datasource:neon-postgres" if uses_neon else "datasource:postgres"
        db_name = "Neon Postgres" if uses_neon else "Postgres database"
        where_db = []
        if "vercel.json" in all_set:
            where_db.append("Vercel env")
        if "DATABASE_URL" in env_local_keys:
            where_db.append(".env.local (gitignored)")
        elif "DATABASE_URL" in env_dot_keys:
            where_db.append(".env (gitignored)")
        elif "DATABASE_URL" in env_example_keys:
            where_db.append(".env.local (gitignored; template .env.example)")
        db_refs = {
            "url": "https://console.neon.tech" if uses_neon else "postgresql://(configured via DATABASE_URL)",
            "dialect": "postgresql",
            "secret_locations": [{"name": "DATABASE_URL", "where": " / ".join(where_db) or "environment variable DATABASE_URL"}],
        }
        if drizzle_cfg:
            track(drizzle_cfg)
            db_refs["config"] = drizzle_cfg
        if "DATABASE_URL" in env_local_keys or "DATABASE_URL" in env_dot_keys or os.environ.get("DATABASE_URL"):
            db_chk = {"run": 'python3 -I -c "import os,re; '
                             'ok=bool(os.environ.get(\'DATABASE_URL\')) or any('
                             're.search(r\'^DATABASE_URL=.+\', open(f).read(), re.M) '
                             'for f in (\'.env.local\',\'.env\') if os.path.isfile(f)); '
                             'raise SystemExit(0 if ok else 1)"'}
        elif uses_neon and shutil.which("neonctl"):
            db_chk = {"run": "neonctl me >/dev/null 2>&1"}
        else:
            db_chk = {"probe": "Open %s and confirm DATABASE_URL database is reachable" % (
                "Neon console / Vercel env" if uses_neon else "database provider dashboard"), "confirmed": None}
        add_thing({"id": db_id, "kind": "external-datasource", "name": db_name,
                   "service": "neon" if uses_neon else "postgres", "refs": db_refs, "check": db_chk})
        if drizzle_cfg:
            add_link("file:" + drizzle_cfg, db_id, "configures", file=drizzle_cfg, evidence="DATABASE_URL")
        if prisma_cfg:
            track(prisma_cfg)
            add_link("file:" + prisma_cfg, db_id, "configures", file=prisma_cfg, evidence="datasource")
        if uses_neon and "package.json" in all_set and "@neondatabase/serverless" in pkg_deps:
            add_link("file:package.json", db_id, "depends-on", file="package.json", evidence="@neondatabase/serverless")
        for f, ev in neon_files[:6]:
            add_link("file:" + f, db_id, "uses-datasource", file=f, evidence=ev)
        for f, ev in pg_files[:6]:
            if f != drizzle_cfg:
                add_link("file:" + f, db_id, "uses-datasource", file=f, evidence=ev)

    # Hugging Face datasets and models
    hf_token_file = os.path.join(home, ".cache", "huggingface", "token")
    for repo_id, meta in sorted(hf_repos.items()):
        rtype = meta["type"]
        refs_list = meta["refs"]
        ds_id = "datasource:huggingface/" + repo_id
        owner_acct = repo_id.split("/", 1)[0]
        ds_refs = {
            "url": ("https://huggingface.co/datasets/" if rtype == "dataset" else "https://huggingface.co/") + repo_id,
            "repo_id": repo_id,
            "repo_type": rtype,
            "account": owner_acct,
            "secret_locations": [{"name": "HF_TOKEN", "where": "HF_TOKEN env or ~/.cache/huggingface/token (cloud proxy injects in cloud)"}],
        }
        has_hf_auth = bool(os.environ.get("HF_TOKEN")) or os.path.isfile(hf_token_file)
        ds_chk = ({"run": _hf_check_cmd(repo_id, repo_type=rtype)} if (has_hf_auth or rtype == "model") else
                  {"probe": "Log in to Hugging Face (HF_TOKEN or ~/.cache/huggingface/token) and verify %s %s" % (rtype, repo_id), "confirmed": None})
        add_thing({"id": ds_id, "kind": "external-datasource", "name": "Hugging Face %s (%s)" % (rtype, repo_id),
                   "service": "huggingface", "refs": ds_refs, "check": ds_chk})
        for f, ev in refs_list[:8]:
            track(f)
            add_link("file:" + f, ds_id, "uses-datasource", file=f, evidence=ev)

    # Modal cloud apps
    modal_cfg = os.path.join(home, ".modal.toml")
    for app_name, refs_list in sorted(modal_apps.items()):
        mid = "service:modal/" + app_name
        m_refs = {
            "url": "https://modal.com/apps",
            "app_id": app_name,
            "secret_locations": [{"name": "Modal token", "where": "~/.modal.toml or MODAL_TOKEN_ID / MODAL_TOKEN_SECRET"}],
        }
        if shutil.which("modal"):
            m_chk = {"run": "modal profile current >/dev/null 2>&1"}
        elif os.path.isfile(modal_cfg):
            m_chk = {"exists": ["~/.modal.toml"]}
        else:
            m_chk = {"probe": "Open https://modal.com/apps and confirm app %s is deployed" % app_name, "confirmed": None}
        add_thing({"id": mid, "kind": "external-service", "name": "Modal cloud app (%s)" % app_name,
                   "service": "modal", "refs": m_refs, "check": m_chk})
        for f, ev in refs_list[:6]:
            track(f)
            add_link("file:" + f, mid, "deploys-to", file=f, evidence=ev)

    # Spotify API
    if spotify_files:
        sp_tok_rel = None
        for f, _ in spotify_files:
            m = re.search(r"(~/\.config/[^\s\"')]+spotify[^\s\"')]*\.json)", _read(os.path.join(root, f)))
            if m:
                sp_tok_rel = m.group(1); break
        sp_tok_rel = sp_tok_rel or "~/.config/harmonize/spotify.json"
        sp_refs = {
            "url": "https://developer.spotify.com/dashboard",
            "secret_locations": [{"name": "Spotify OAuth token", "where": sp_tok_rel}],
        }
        sp_chk = ({"exists": [sp_tok_rel]} if os.path.isfile(_expand_home(sp_tok_rel, home)) else
                  {"probe": "Log in to Spotify developer app and verify token at %s" % sp_tok_rel, "confirmed": None})
        add_thing({"id": "service:spotify", "kind": "external-service", "name": "Spotify Web API",
                   "service": "spotify", "refs": sp_refs, "check": sp_chk})
        for f, ev in spotify_files[:6]:
            track(f)
            add_link("file:" + f, "service:spotify", "uses-service", file=f, evidence=ev)

    # General SDK services
    for sid, sname, surl, dep, _pat in SDK_PATTERNS:
        hits = sdk_hits.get(sid) or []
        if not hits and dep not in pkg_deps:
            continue
        add_thing({
            "id": sid,
            "kind": "external-service",
            "name": sname,
            "service": sid.split(":", 1)[1],
            "refs": {"url": surl},
            "check": {"probe": "Open %s and confirm %s credentials and project are active" % (surl, sname), "confirmed": None},
        })
        if dep in pkg_deps and "package.json" in all_set:
            add_link("file:package.json", sid, "depends-on", file="package.json", evidence=dep)
        for f, ev in hits[:6]:
            add_link("file:" + f, sid, "uses-service", file=f, evidence=ev)

    # Secret store summary (ONLY names and locations, NEVER values!)
    all_secret_names = sorted(set(env_example_keys) | set(env_local_keys) | set(env_dot_keys) | set(code_env_refs.keys()))
    if all_secret_names:
        locs = []
        for k in all_secret_names:
            places = []
            if k in env_local_keys:
                places.append(".env.local (gitignored)")
            if k in env_dot_keys:
                places.append(".env (gitignored)")
            if "vercel.json" in all_set:
                places.append("Vercel env")
            if k in env_example_keys and not places:
                places.append("env (template: .env.example)")
            if not places:
                places.append("environment variable")
            locs.append({"name": k, "where": " / ".join(places)})
        chk_sec = ({"exists": [".env.example"]} if ".env.example" in all_set else
                   {"exists": [".env.local"]} if env_local_keys else
                   {"exists": [".env"]} if env_dot_keys else
                   {"probe": "Confirm required environment secrets (%s) are set in deploy environment" % ", ".join(all_secret_names[:4]), "confirmed": None})
        add_thing({
            "id": "secrets:env",
            "kind": "secret-store",
            "name": "Environment secrets (%d keys, locations only)" % len(all_secret_names),
            "refs": {"secret_locations": locs},
            "check": chk_sec,
        })
        if ".env.example" in all_set and env_example_keys:
            add_link("file:.env.example", "secrets:env", "declares-secrets", file=".env.example", evidence=env_example_keys[0])
        for k, fs in sorted(code_env_refs.items()):
            for f in fs[:2]:
                add_link("file:" + f, "secrets:env", "reads-secret", file=f, evidence=k)

    # Apply any confirmed probe dates / added external entries from .board/map-added.json
    added = load_added(root)
    added_by_id = {t["id"]: t for t in added.get("things", []) if t.get("id")}
    for t in things:
        ov = added_by_id.get(t["id"])
        if ov and isinstance(ov.get("check"), dict) and ov["check"].get("confirmed"):
            if isinstance(t.get("check"), dict) and t["check"].get("probe"):
                t["check"]["confirmed"] = ov["check"]["confirmed"]

    counts = {k: sum(1 for t in things if t["kind"] == k) for k in EXTERNAL_KINDS}
    parts = [("%d %s" % (v, k.replace("external-", ""))) for k, v in counts.items() if v]
    summary = "workflow: %d external things (%s), %d links" % (len(things), ", ".join(parts) or "none", len(links))
    return {"things": things, "links": links, "flags": flags, "files": seen, "summary": summary}


def workflow_reader(root, all_files, cfg, home_dir=None):
    """Map reader for everything outside the repo (M9): CLIs, runners, browsers, remotes, services, data sources."""
    if cfg.get("workflow") is False:
        return None
    r = scan_external(root, all_files=all_files, cfg=cfg, home_dir=home_dir)
    return r if r["things"] else None


# ── Added entries & live checks (M3-compatible .board/map-added.json + M9 external checks) ─────────────────────

def load_added(root):
    """{"things": [...], "links": [...]} from <root>/.board/map-added.json ({} lists when there is none)."""
    try:
        with open(os.path.join(root, ADDED_REL), encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError) as e:
        return {"things": [], "links": [], "error": "%s does not read as JSON (%s)" % (ADDED_REL, e)}
    return load_added_from(d)   # MAP5: a thing's own `links` ({"to": id} or {"from": id}) are pipes from or to it


def load_added_from(d):
    """load_added's shape from a map-added document already in memory."""
    things = [t for t in (d.get("things") or []) if isinstance(t, dict)]
    out = {"things": things, "links": [ln for ln in (d.get("links") or []) if isinstance(ln, dict)]}
    for t in things:
        for ln in t.get("links") or []:
            if isinstance(ln, dict) and t.get("id"):
                ln = dict(ln, of=t["id"])
                if not ln.get("from") and ln.get("to") != t["id"]:
                    ln["from"] = t["id"]
                elif not ln.get("to") and ln.get("from") != t["id"]:
                    ln["to"] = t["id"]
                out["links"].append(ln)
    return out


def unlinked(added, root=None, known=None):
    """MAP5: what `done` refuses in map-added.json: a thing no pipe joins to the rest of the map (no link from or to
    it, or only to itself), and a link whose other end leads nowhere: a `file:` that is not there, or an id that is
    neither an added thing nor one the map holds (`known`, when given)."""
    errs = []
    ids = {t.get("id") for t in added.get("things", []) if t.get("id")}
    joined = set()
    for ln in added.get("links", []):
        a, b = ln.get("from"), ln.get("to")
        if a and b and a != b:
            joined.update({a, b})
        for end in (a, b):
            if not end or end in ids:
                continue
            if end.startswith("file:") and root is not None:
                rel = end[5:]
                if not (os.path.exists(os.path.join(root, rel)) or glob.glob(os.path.join(root, rel))):
                    errs.append("%s leads nowhere: %s is not there (%s)" % (_entry_name(ln), rel, ADDED_REL))
            elif not end.startswith("file:") and known is not None and end not in known:
                errs.append("%s leads nowhere: `%s` is neither an added thing nor on the map (%s)" % (_entry_name(ln), end, ADDED_REL))
    for t in added.get("things", []):   # one the map already holds (a scanned service, its date kept here) is joined
        if t.get("id") and t["id"] not in joined and not (known and t["id"] in known):
            errs.append("%s is on the map with no link: name where its water comes from or goes, in its `links` in %s "
                        "([{\"from\" or \"to\": \"<a thing, or file:path>\", \"kind\": \"reads\", \"check\": {...}}])" % (t["id"], ADDED_REL))
    return errs


def _entry_name(e):
    return e.get("id") or "%s -%s-> %s" % (e.get("from"), e.get("kind") or "link", e.get("to"))


def unchecked(added):
    """Added things and links that carry no check a script can rerun or a browser part can perform."""
    out = []
    for e in added.get("things", []) + added.get("links", []):
        c = e.get("check") if isinstance(e.get("check"), dict) else {}
        if not any(c.get(k) for k in CHECK_KINDS) or ("contains" in c and not c.get("file")):
            out.append(_entry_name(e))
    return out


def validate_added(added):
    """Validate .board/map-added.json entries: every thing/link needs a check (M3/M9 rule) and zero literal secrets."""
    errs = []
    if added.get("error"):
        errs.append(added["error"])
    for name in unchecked(added):
        errs.append("%s is on the map with no check: give it one in %s (contains, exists, run, or probe for a browser)" % (name, ADDED_REL))
    for e in added.get("things", []) + added.get("links", []):
        sec = _contains_secret_value(e, _entry_name(e))
        if sec:
            errs.append(sec)
    return errs


def add_external_thing(root, thing, links=None, need_link=True):
    """Add or update an external service/datasource in .board/map-added.json (enforcing M3's check rule & no secrets)."""
    root = os.path.abspath(root)
    if not isinstance(thing, dict) or not thing.get("id"):
        raise ValueError("external thing must be a dict with an `id`")
    c = thing.get("check") if isinstance(thing.get("check"), dict) else {}
    if not any(c.get(k) for k in CHECK_KINDS) or ("contains" in c and not c.get("file")):
        raise ValueError("%s has no valid check (needs contains+file, exists, run, or probe)" % thing["id"])
    sec = _contains_secret_value(thing, thing["id"])
    if sec:
        raise ValueError(sec)
    new_links = []
    for ln in links or []:   # MAP5: a link given with the thing has the thing at its missing end
        ln = dict(ln) if isinstance(ln, dict) else {}
        if not ln.get("from") and ln.get("to") != thing["id"]:
            ln["from"] = thing["id"]
        elif not ln.get("to") and ln.get("from") != thing["id"]:
            ln["to"] = thing["id"]
        new_links.append(ln)
    for ln in new_links:
        lc = ln.get("check") if isinstance(ln.get("check"), dict) else {}
        if not any(lc.get(k) for k in CHECK_KINDS) or ("contains" in lc and not lc.get("file")):
            raise ValueError("%s has no valid check" % _entry_name(ln))
        sec_l = _contains_secret_value(ln, _entry_name(ln))
        if sec_l:
            raise ValueError(sec_l)
    added = load_added(root)
    if added.get("error"):
        raise ValueError(added["error"])
    things_list = [t for t in added["things"] if t.get("id") != thing["id"]]
    things_list.append(thing)
    links_list = list(added["links"])
    for ln in new_links:
        key = (ln.get("from"), ln.get("to"), ln.get("kind"))
        links_list = [x for x in links_list if (x.get("from"), x.get("to"), x.get("kind")) != key]
        links_list.append(ln)
    out = {"things": things_list, "links": links_list}
    for err in (unlinked(load_added_from(out), root) if need_link else []):    # MAP5: a thing comes in with its pipes
        if thing["id"] in err or "leads nowhere" in err and any(_entry_name(x) in err for x in new_links + list(thing.get("links") or [])):
            raise ValueError(err)
    p = os.path.join(root, ADDED_REL)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return out


def confirm_probe(root, thing_id, confirmed_date=None, probe_text=None):
    """Record the last confirmed date (YYYY-MM-DD) for a browser probe in .board/map-added.json."""
    root = os.path.abspath(root)
    when = confirmed_date or datetime.date.today().isoformat()
    datetime.date.fromisoformat(when[:10])
    added = load_added(root)
    if added.get("error"):
        raise ValueError(added["error"])
    existing = next((t for t in added["things"] if t.get("id") == thing_id), None)
    if existing is None:
        ext = scan_external(root)
        disc = next((t for t in ext["things"] if t.get("id") == thing_id), None)
        if disc is not None:
            existing = json.loads(json.dumps(disc))
        else:
            existing = {"id": thing_id, "kind": "external-service", "name": thing_id,
                        "check": {"probe": probe_text or "Confirm %s in browser" % thing_id, "confirmed": None}}
    chk = existing.get("check") if isinstance(existing.get("check"), dict) else {}
    if not chk.get("probe"):
        chk = {"probe": probe_text or "Confirm %s in browser" % thing_id}
    chk["confirmed"] = when[:10]
    existing["check"] = chk
    return add_external_thing(root, existing, need_link=False)   # a date, not a new thing


def _probe_age(c, today=None):
    try:
        d = datetime.date.fromisoformat(str(c.get("confirmed") or "")[:10])
    except ValueError:
        return None
    return ((today or datetime.date.today()) - d).days


def _run_single_check(root, c, cache=None, home_dir=None, timeout=10):
    """Run one check dict: returns (status, detail) where status is pass|fail|probe_confirmed|probe_unconfirmed."""
    cache = {} if cache is None else cache
    if not isinstance(c, dict):
        return "fail", "missing check"
    if c.get("probe"):
        age = _probe_age(c)
        if age is not None and age <= CONFIRM_DAYS:
            return "probe_confirmed", "confirmed %s (%dd ago)" % (c.get("confirmed"), age)
        when = ("last confirmed %s (%dd ago)" % (c.get("confirmed"), age)) if age is not None else "never confirmed"
        return "probe_unconfirmed", "%s — %s" % (when, c["probe"])
    if c.get("run"):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        if home_dir:
            env["HOME"] = os.path.abspath(home_dir)
        try:
            r = subprocess.run(c["run"], shell=True, cwd=root, capture_output=True, text=True, timeout=timeout, env=env)
            if r.returncode == 0:
                return "pass", "ok"
            err = (r.stderr or r.stdout or "").strip().splitlines()
            return "fail", ("exit %d: %s" % (r.returncode, err[0][:100])) if err else ("exit %d" % r.returncode)
        except subprocess.TimeoutExpired:
            return "fail", "timed out after %ds" % timeout
        except (OSError, subprocess.SubprocessError) as e:
            return "fail", str(e)
    fp = c.get("file")
    if fp and "contains" in c:
        if fp not in cache:
            cache[fp] = strip_ts(_read(os.path.join(root, fp))) if fp.endswith(TS_EXT) else _text_of(root, fp)
        if c["contains"] in (cache[fp] or ""):
            return "pass", "ok"
        return "fail", "`%s` is no longer in %s" % (c["contains"], fp)
    if c.get("exists"):
        gone = []
        for x in c["exists"]:
            full = _expand_home(x, home_dir) if x.startswith("~") else os.path.join(root, x)
            if not os.path.exists(full):
                gone.append(x)
        return ("pass", "ok") if not gone else ("fail", "gone: %s" % ", ".join(gone))
    return "fail", "no runnable check"


def check_external(root, out=None, config_path=None, home_dir=None, network=True, timeout=10):
    """Run every external workflow check (discovered + .board/map-added.json) and return a structured report."""
    root = os.path.abspath(root)
    home = os.path.abspath(home_dir or os.path.expanduser("~"))
    cfg = load_config(root, config_path)
    out_rel = None
    if out:
        out_abs = os.path.abspath(out)
        if out_abs.startswith(root + os.sep):
            out_rel = os.path.relpath(out_abs, root).replace("\\", "/")
    ext = scan_external(root, all_files=list_all(root, out_rel), cfg=cfg, home_dir=home)
    added = load_added(root)
    errors = validate_added(added)
    by_id = {t["id"]: t for t in ext["things"]}
    for t in added.get("things", []):
        tid = t.get("id")
        if tid:
            if tid in by_id and isinstance(t.get("check"), dict) and t["check"].get("confirmed") and isinstance(by_id[tid].get("check"), dict) and by_id[tid]["check"].get("probe"):
                by_id[tid]["check"]["confirmed"] = t["check"]["confirmed"]
            elif tid not in by_id:
                by_id[tid] = t
    all_things = list(by_id.values())
    all_links = list(ext["links"]) + [l for l in added.get("links", []) if l not in ext["links"]]

    results, notes, cache = [], [], {}
    passed = failed = probes_confirmed = probes_unconfirmed = skipped = 0
    for t in all_things:
        c = t.get("check") or {}
        if not network and isinstance(c.get("run"), str) and any(k in c["run"] for k in ("ls-remote", "https://", "http://", "gh auth")):
            results.append({"id": t["id"], "kind": t.get("kind"), "name": t.get("name", t["id"]),
                            "status": "skipped", "detail": "network disabled", "check": c})
            skipped += 1
            continue
        status, detail = _run_single_check(root, c, cache=cache, home_dir=home, timeout=timeout)
        results.append({"id": t["id"], "kind": t.get("kind"), "name": t.get("name", t["id"]),
                        "status": status, "detail": detail, "check": c})
        if status == "pass":
            passed += 1
        elif status == "fail":
            failed += 1
            errors.append("%s: %s" % (t["id"], detail))
        elif status == "probe_confirmed":
            probes_confirmed += 1
        elif status == "probe_unconfirmed":
            probes_unconfirmed += 1
            notes.append("probe: %s (%s)" % (t["id"], detail))

    link_passed = link_failed = 0
    for ln in all_links:
        lc = ln.get("check") or {}
        if not network and isinstance(lc.get("run"), str) and any(k in lc["run"] for k in ("ls-remote", "https://", "http://")):
            continue
        st, det = _run_single_check(root, lc, cache=cache, home_dir=home, timeout=timeout)
        if st in ("pass", "probe_confirmed"):
            link_passed += 1
        elif st == "fail":
            link_failed += 1
            errors.append("link %s -%s-> %s: %s" % (ln.get("from"), ln.get("kind"), ln.get("to"), det))

    runnable = passed + failed
    probes_total = probes_confirmed + probes_unconfirmed
    return {
        "total": len(all_things),
        "runnable": runnable,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "probes_total": probes_total,
        "probes_confirmed": probes_confirmed,
        "probes_unconfirmed": probes_unconfirmed,
        "links_total": len(all_links),
        "links_passed": link_passed,
        "links_failed": link_failed,
        "results": results,
        "errors": errors,
        "notes": notes,
        "things": all_things,
        "links": all_links,
    }


def workflow_card(r):
    """Rich Markdown card for areas/workflow.md: direct references, linked code, secret locations (never values), checks."""
    L = ["# %s" % r["summary"], "",
         "Generated by `kit.py map` (M9). Direct references, linked code, and live checks (`kit.py map --check-external`).",
         "Secrets are listed ONLY by where they are kept — never their values.", ""]
    if r.get("flags"):
        L.append("## Flags (%d)" % len(r["flags"]))
        L.extend("- **%s** %s" % (f["kind"], f["text"]) for f in r["flags"])
        L.append("")
    in_links = {}
    for ln in r.get("links") or []:
        in_links.setdefault(ln["to"], []).append("%s (%s)" % (ln["from"].split(":", 1)[-1], ln["kind"]))
    sections = [
        ("Runners & CLIs", ("runner", "external-cli")),
        ("Browser profiles", ("browser-profile",)),
        ("Git remotes", ("git-remote",)),
        ("External services & deploy targets", ("external-service",)),
        ("External data sources", ("external-datasource",)),
        ("Secret locations (never values)", ("secret-store",)),
    ]
    for heading, kinds in sections:
        items = [t for t in r.get("things") or [] if t.get("kind") in kinds]
        if not items:
            continue
        L.append("## %s (%d)" % (heading, len(items)))
        for t in items:
            refs = t.get("refs") or {}
            bits = []
            for k in ("url", "repo_id", "project_id", "org_id", "app_id", "artifact_id", "account", "profile", "path", "command"):
                if refs.get(k):
                    bits.append("%s: `%s`" % (k, refs[k]))
            if refs.get("secret_locations"):
                slist = []
                for s in refs["secret_locations"]:
                    slist.append("%s @ %s" % (s["name"], s["where"]) if isinstance(s, dict) else str(s))
                bits.append("secrets: %s" % "; ".join(slist[:6]))
            used_by = in_links.get(t["id"]) or []
            if used_by:
                bits.append("linked: %s" % ", ".join(used_by[:6]))
            c = t.get("check") or {}
            if c.get("probe"):
                cstr = "probe (confirmed: %s)" % (c.get("confirmed") or "never")
            elif c.get("run"):
                cstr = "check: runnable"
            elif c.get("exists"):
                cstr = "check: exists %s" % ", ".join(c["exists"])
            elif c.get("file"):
                cstr = "check: in %s" % c["file"]
            else:
                cstr = "check: none"
            bits.append(cstr)
            L.append("- **%s** (`%s`) — %s" % (t.get("name") or t["id"], t["id"], " · ".join(bits)))
        L.append("")
    return "\n".join(L) + "\n"


def render_workflow_md(project_name, external_data, map_rel=".board/map/areas/workflow.md", existing_text=None):
    """Generate the concise workflow memory file (M9 §4): ONLY what cannot be checked, pointing at the map for the rest.

    Preserves owner-edited bullets under `## The cycle of a change`, `## Limits`, and `## The owner's habits` if
    `existing_text` is provided.
    """
    things = (external_data or {}).get("things") or []
    runners = [t for t in things if t.get("kind") == "runner"]
    clis = [t["id"].split(":", 1)[-1] for t in things if t.get("kind") == "external-cli"]

    # Preserve ALL owner-edited content (prose, any list style, custom sections) from existing workflow.md
    standard_headings = ("Runners", "The cycle of a change", "Limits", "The owner's habits")
    preserved = {}
    extra_sections = []   # [(heading, lines)] for any custom ## sections the owner added
    if existing_text:
        cur_h = None
        order = []
        for ln in existing_text.splitlines():
            m = re.match(r"^##\s+(.+?)\s*$", ln)
            if m:
                cur_h = m.group(1).strip()
                if cur_h not in preserved:
                    preserved[cur_h] = []
                    order.append(cur_h)
            elif cur_h is not None:
                preserved[cur_h].append(ln)
        for h in order:
            body = preserved[h]
            while body and not body[0].strip():
                body.pop(0)
            while body and not body[-1].strip():
                body.pop()
            if h not in standard_headings and body:
                extra_sections.append((h, body))

    def _keep_or(heading, defaults):
        prev = preserved.get(heading)
        non_empty = [x for x in (prev or []) if x.strip()]
        if non_empty and not all("(edit" in x or "generated by step 0" in x.lower() for x in non_empty):
            return prev
        return defaults

    runner_lines = ["- Full inventory, URLs, project IDs, accounts, secret locations and live checks live on the map: `%s` (`kit.py map --check-external`)." % map_rel]
    for r in runners:
        rid = r["id"].split(":", 1)[-1]
        runner_lines.append("- **%s**: %s" % (rid, r.get("name") or rid))
    if not any(r["id"] == "runner:computer" for r in runners):
        runner_lines.append("- **computer**: local sessions (%s)" % (", ".join(clis[:4]) or "local CLI"))
    runner_lines.append("- **owner**: approvals, logins, and browser-only probes.")

    L = [
        "# Workflow — %s" % project_name,
        "",
        "*Checked facts (CLIs, remotes, deploy configs, services, data sources, URLs, IDs, browser profiles, secret locations) live on the map: `%s`. This file keeps only what cannot be checked.*" % map_rel,
        "",
        "## Runners",
    ] + runner_lines + [
        "",
        "## The cycle of a change",
    ] + _keep_or("The cycle of a change", [
        "- Branch -> tests -> commit -> push -> review -> merge to trunk (edit to match this project's cycle).",
    ]) + [
        "",
        "## Limits",
    ] + _keep_or("Limits", [
        "- Never store secrets in git or on the map; browser-only consoles and paid/destructive actions wait on the owner (edit to add project limits).",
    ]) + [
        "",
        "## The owner's habits",
    ] + _keep_or("The owner's habits", [
        "- Confirm or adjust language, autonomy, and review cadence in the Step 0 question (edit as preferences settle).",
    ])
    for h, body in extra_sections:
        L += ["", "## %s" % h] + body
    L.append("")
    return "\n".join(L)


def write_workflow_md(root, memory_dir=None, external_data=None, home_dir=None, force=False):
    """Write `<memory_dir>/workflow.md` keeping only what cannot be checked, pointing at `.board/map/areas/workflow.md`."""
    root = os.path.abspath(root)
    if memory_dir is None:
        cfg_file = os.path.join(root, ".kit", "config.json")
        mdir_rel = ".board/memory"
        if os.path.isfile(cfg_file):
            try:
                mdir_rel = ((json.loads(_read(cfg_file)).get("kit") or {}).get("memory_dir")) or mdir_rel
            except ValueError:
                pass
        elif os.path.isdir(os.path.join(root, ".story")) and not os.path.isdir(os.path.join(root, ".board", "memory")):
            mdir_rel = ".story"
        memory_dir = os.path.join(root, mdir_rel)
    else:
        memory_dir = os.path.abspath(memory_dir)
    if external_data is None:
        external_data = scan_external(root, home_dir=home_dir)
    path = os.path.join(memory_dir, "workflow.md")
    existing = None if force else (_read(path) if os.path.isfile(path) else None)
    text = render_workflow_md(os.path.basename(root.rstrip(os.sep)) or "project", external_data, existing_text=existing)
    os.makedirs(memory_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path, text


def run_other_readers(root, out_rel, cfg, home_dir=None):
    """{reader: result} for the readers beyond code, each only when the project has something for it."""
    all_files = list_all(root, out_rel)
    res, taken = {}, set()
    pb = powerbi_reader(root, all_files, cfg)
    if pb:
        res["powerbi"] = pb; taken |= set(pb["files"])
    dc = documents_reader(root, [f for f in all_files if f not in taken], cfg)
    if dc:
        res["documents"] = dc; taken |= set(dc["files"])
    if cfg.get("folder", True):
        fo = folder_reader(root, all_files, cfg, taken)
        if fo:
            res["folder"] = fo
    wf = workflow_reader(root, all_files, cfg, home_dir=home_dir)
    if wf:
        res["workflow"] = wf
    return res


OTHER_READERS = ("powerbi", "documents", "folder", "workflow")


# ── resolution: an import to a file ────────────────────────────────────────────────────────────────────────────

def _tsconfig_paths(root):
    for name in ("tsconfig.json", "jsconfig.json"):
        txt = _read(os.path.join(root, name))
        if not txt:
            continue
        txt = re.sub(r"//[^\n]*", "", strip_ts(txt))
        txt = re.sub(r",(\s*[}\]])", r"\1", txt)
        try:
            co = (json.loads(txt).get("compilerOptions") or {})
        except ValueError:
            continue
        base = co.get("baseUrl", ".")
        return {k: [os.path.normpath(os.path.join(base, v)).replace("\\", "/") for v in vs]
                for k, vs in (co.get("paths") or {}).items()}
    return {}


class Resolver:
    def __init__(self, root, files):
        self.files = set(files)
        self.paths = _tsconfig_paths(root)
        self.py_mods = {}
        for p in files:
            if p.endswith(".py"):
                mod = p[:-3].replace("/", ".")
                if mod.endswith(".__init__"):
                    mod = mod[:-9]
                for pre in ("", "src.", "scripts.", "lib."):
                    if mod.startswith(pre):
                        self.py_mods.setdefault(mod[len(pre):], p)
                self.py_mods.setdefault(mod.split(".")[-1], p) if "/" in p and p.split("/")[0] in ("scripts", "kit") else None

    def _ts_file(self, base):
        base = os.path.normpath(base).replace("\\", "/")
        if base in self.files:
            return base
        stem = re.sub(r"\.(js|mjs|cjs|jsx)$", "", base)
        for ext in TS_EXT:
            if stem + ext in self.files:
                return stem + ext
        for ext in TS_EXT:
            if base + "/index" + ext in self.files:
                return base + "/index" + ext
        return None

    def resolve(self, frm, spec, lang):
        if lang == "py":
            if spec in self.py_mods:
                return self.py_mods[spec]
            parts = spec.split(".")
            while parts:
                if ".".join(parts) in self.py_mods:
                    return self.py_mods[".".join(parts)]
                parts.pop()
            return None
        if spec.startswith("."):
            return self._ts_file(os.path.join(os.path.dirname(frm), spec))
        for pat, targets in self.paths.items():
            if pat.endswith("*") and spec.startswith(pat[:-1]):
                for t in targets:
                    r = self._ts_file(t.replace("*", spec[len(pat) - 1:]))
                    if r:
                        return r
            elif spec == pat:
                for t in targets:
                    r = self._ts_file(t)
                    if r:
                        return r
        return None


def _through_barrel(facts, res, target, names, seen=None):
    """`import {X} from "@/lib/moteur"` lands on an index that re-exports: the file that really holds X."""
    seen = seen or set()
    f = facts.get(target)
    if not f or target in seen or not f.get("reexports") or not names:
        return [target]
    seen.add(target)
    out = []
    for n in names:
        if n in f["exports"]:
            out.append(target); continue
        for rx in f["reexports"]:
            sub = res.resolve(target, rx["from"], f["lang"])
            if not sub:
                continue
            if n in rx["names"] or (rx["star"] and n in (facts.get(sub) or {}).get("exports", [])):
                out.append(sub); break
            if rx["star"] and (facts.get(sub) or {}).get("reexports"):
                deeper = _through_barrel(facts, res, sub, [n], seen)
                if deeper and deeper != [sub]:
                    out.extend(deeper); break
        else:
            out.append(target)
    return sorted(set(out))


# ── areas and features ─────────────────────────────────────────────────────────────────────────────────────────

def make_areas(files, split_over=30, min_sub=3):
    """An area is a top folder; a big one (over `split_over` files) is split into its subfolders, the small ones
    gathered as `<top>/*`. Files at the root form `(root)`."""
    tops = {}
    for p in files:
        parts = p.split("/")
        tops.setdefault(parts[0] if len(parts) > 1 else "(root)", []).append(p)
    areas = {}
    for top, fs in tops.items():
        if top == "(root)" or len(fs) <= split_over:
            areas[top] = fs; continue
        subs = {}
        for p in fs:
            parts = p.split("/")
            subs.setdefault(parts[1] if len(parts) > 2 else "", []).append(p)
        rest = []
        for sub, sfs in subs.items():
            if sub and len(sfs) >= min_sub:
                areas[top + "/" + sub] = sfs
            else:
                rest.extend(sfs)
        if rest:
            areas[top + "/*"] = rest
    return {a: sorted(fs) for a, fs in sorted(areas.items())}


def area_of(areas_index, path):
    return areas_index.get(path)


def make_features(files, areas_index, min_files=4, min_areas=2, cap=10):
    """A feature is a word in folder or file names that crosses areas (`jeu`: app/jeu, app/api/jeu, lib/jeu.ts...)."""
    by_seg = {}
    tops = {p.split("/")[0] for p in files if "/" in p}
    for p in files:
        parts = p.split("/")
        words = set()
        for d in parts[:-1]:
            words.add(d.lower())
        stem = os.path.splitext(parts[-1])[0]
        stem = re.sub(r"\.(test|spec)$", "", stem)
        words.update(w.lower() for w in re.split(r"[-_.]", stem) if w)
        for w in words:
            if len(w) < 3 or w in STOP_SEGMENTS or w in tops or w.startswith(("[", "(")) or w.isdigit():
                continue
            by_seg.setdefault(w, set()).add(p)
    feats = {}
    for w, fs in by_seg.items():
        code = [p for p in fs if not _is_test(p)]
        if len(code) >= min_files and len({areas_index[p] for p in code}) >= min_areas:
            feats[w] = sorted(fs)
    best = sorted(feats.items(), key=lambda kv: (-len({areas_index[p] for p in kv[1]}), -len(kv[1]), kv[0]))[:cap]
    return dict(best)


# ── the build ──────────────────────────────────────────────────────────────────────────────────────────────────

def _route_regex(path):
    pat = re.sub(r"\\\[\\\.\\\.\\\.[^/]*?\\\]", ".+", re.escape(path))
    pat = re.sub(r"\\\[[^/]*?\\\]", "[^/]+", pat)
    return re.compile("^" + pat + "/?$")


def _url_regex_text(url):
    return re.sub(r"\$\{[^}]*\}", "X", url)


def load_config(root, config_path=None):
    """The project's `map` settings, from --config or <root>/.kit/config.json (`map` or `kit.map`): a list of
    generator commands, or {"generators": [...], "csrf": [regex], "auth": [regex], "areas": {...}}."""
    cfg = {}
    for p in ([config_path] if config_path else [os.path.join(root, ".kit", "config.json")]):
        try:
            with open(p, encoding="utf-8") as fh:
                cfg = json.load(fh)
        except (OSError, ValueError):
            cfg = {}
    m = cfg.get("map", (cfg.get("kit") or {}).get("map", {}))
    if isinstance(m, list):
        m = {"generators": m}
    gens = []
    for g in m.get("generators") or []:
        if isinstance(g, str):
            g = {"run": g}
        g.setdefault("name", re.sub(r"[^\w-]+", "-", g["run"]).strip("-")[:40])
        gens.append(g)
    m["generators"] = gens
    return m


def run_generators(root, out, gens, facts, areas_index):
    done = []
    os.makedirs(os.path.join(out, "gen"), exist_ok=True)
    for g in gens:
        t0 = time.time()
        try:
            r = subprocess.run(g["run"], shell=True, cwd=root, capture_output=True, text=True,
                               timeout=int(g.get("timeout", 300)))
            rc, text = r.returncode, (r.stdout + ("\n" + r.stderr if r.stderr.strip() else ""))
        except (OSError, subprocess.SubprocessError) as e:
            rc, text = 127, str(e)
        rel = "gen/%s.txt" % g["name"]
        with open(os.path.join(out, rel), "w", encoding="utf-8") as fh:
            fh.write("$ %s\n(exit %d)\n%s" % (g["run"], rc, text))
        area = g.get("area")
        cmd = g["run"]
        pm = re.match(r"\s*(?:pnpm|npm|yarn|bun)\s+(?:-s\s+|--silent\s+)?(?:run\s+)?([\w:.-]+)", cmd)
        if pm:   # `pnpm carte` runs what package.json says: `tsx scripts/carte-du-jeu.mts`
            try:
                with open(os.path.join(root, "package.json"), encoding="utf-8") as fh:
                    cmd += " " + ((json.load(fh).get("scripts") or {}).get(pm.group(1)) or "")
            except (OSError, ValueError):
                pass
        files_run = [tok for tok in re.findall(r"[\w./-]+\.\w+", cmd) if tok in areas_index]
        if not area and files_run:
            area = areas_index[files_run[0]]
        done.append({"name": g["name"], "run": g["run"], "rc": rc, "out": rel, "area": area, "files": files_run,
                     "seconds": round(time.time() - t0, 1), "lines": text.count("\n")})
    return done


def fingerprint(facts):
    h = hashlib.sha1()
    for p in sorted(facts):
        h.update(("%s %s\n" % (p, facts[p]["sha"])).encode())
    return h.hexdigest()[:16]


# ── what parts add by hand (M3): things no reader sees, each with its check ───────────────────────────────────
def run_check(root, c, cache=None, home_dir=None):
    """None when a check holds, else why not. A probe is never run here (see unconfirmed())."""
    cache = {} if cache is None else cache
    if c.get("run"):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        if home_dir:
            env["HOME"] = os.path.abspath(home_dir)
        try:
            r = subprocess.run(c["run"], shell=True, cwd=root, capture_output=True, text=True, timeout=300, env=env)
            return None if r.returncode == 0 else "`%s` fails" % c["run"]
        except (OSError, subprocess.SubprocessError):
            return "`%s` fails" % c["run"]
    fp = c.get("file")
    if fp and "contains" in c:
        if fp not in cache:
            cache[fp] = strip_ts(_read(os.path.join(root, fp))) if fp.endswith(TS_EXT) else _text_of(root, fp)
        return None if c["contains"] in (cache[fp] or "") else "`%s` is no longer in %s" % (c["contains"], fp)
    if fp and "imports" in c:
        return None if os.path.isfile(os.path.join(root, fp)) and os.path.isfile(os.path.join(root, c["imports"])) else "a file is gone"
    if c.get("exists"):
        gone = [x for x in c["exists"] if not os.path.exists(_expand_home(x, home_dir) if x.startswith("~") else os.path.join(root, x))]
        return ("gone: %s" % ", ".join(gone)) if gone else None
    return None


def unconfirmed(added, days=CONFIRM_DAYS, today=None):
    """[(name, probe, confirmed or None)] for each probe never confirmed or confirmed more than `days` ago."""
    out = []
    for e in added.get("things", []) + added.get("links", []):
        c = e.get("check") if isinstance(e.get("check"), dict) else {}
        if c.get("probe"):
            age = _probe_age(c, today)
            if age is None or age > days:
                out.append((_entry_name(e), c["probe"], c.get("confirmed") or None))
    return out


def _confirm_days(root, config_path=None):
    try:
        return int(load_config(root, config_path).get("confirm_days") or CONFIRM_DAYS)
    except (TypeError, ValueError):
        return CONFIRM_DAYS


def _outside_map(path):
    """Paths the map leaves out on purpose: dot folders (tooling, memory, the board) and dependency folders."""
    parts = path.split("/")
    return any(p.startswith(".") or p in SKIP_DIRS for p in parts[:-1])


def covers(root, paths, d=None, added=None):
    """(covered, uncovered) among `paths`: a path is on the map when it is a code file the map read, or one an added
    thing names (a path or a glob). Deleted files and those the map leaves out on purpose are neither."""
    files = set((d or {}).get("files") or {})
    added = load_added(root) if added is None else added
    globs = [g for t in added.get("things", []) for g in (t.get("files") or [])]
    cov, unc = [], []
    for p in sorted(set(paths)):
        if not p or _outside_map(p) or not os.path.exists(os.path.join(root, p)):
            continue
        (cov if p in files or any(p == g or fnmatch.fnmatch(p, g) for g in globs) else unc).append(p)
    return cov, unc


def stretch(root, paths, out=None, config_path=None, run_gens=True):
    """M3/M9, what `kit.py done` asks of a part: rebuild the map, rerun every link's check (the added ones included),
    verify no added entry is missing a check or stores a literal secret, and find the changed files nobody put on it.
    Returns (errors, notes, seconds)."""
    t0 = time.time()
    root = os.path.abspath(root)
    errors, notes = [], []
    added = load_added(root)
    if added.get("error"):
        return [added["error"]], [], round(time.time() - t0, 2)
    d, out = build(root, out, config_path, run_gens=run_gens)
    rc, msg = check(root, out, config_path, run_gens=run_gens)
    if rc:
        errors.append("the map's check fails: " + msg.split("\n")[0].replace("STALE: ", ""))
    for err in validate_added(added):
        if err not in errors:
            errors.append(err)
    known = {t.get("id") for t in d.get("things") or [] if not t.get("added")}   # what the readers found (a scanned
    # service whose date is kept in map-added is one), not the things added by hand
    try:
        known |= {e["id"] for e in load_flows(root).get("entries") or []}
    except Exception:  # noqa: BLE001 - the flows are a bonus: an id they would name is then unknown
        pass
    for err in unlinked(added, root, known):          # MAP5: each added thing is a pipe, joined to the map
        if err not in errors:
            errors.append(err)
    _, unc = covers(root, paths, d, added)
    if unc:
        errors.append("%d file(s) this step changed are not on the map: %s. Add what you built to %s, each thing "
                      "with its files and its check" % (len(unc), ", ".join(unc[:8]) + (" ..." if len(unc) > 8 else ""), ADDED_REL))
    for name, probe, when in unconfirmed(added, _confirm_days(root, config_path)):
        notes.append("unconfirmed: %s (%s); a browser part does: %s" % (name, "last confirmed %s" % when if when else "never confirmed", probe))
    return errors, notes, round(time.time() - t0, 2)


def step_files(root, steps=10, ref="HEAD"):
    """[(step, [files])] for the last `steps` steps in git's log, a step named by its commits' prefix
    (`M3:`, `CL58:`, `checkpoint(m3)`, `Land CL58`)."""
    log = _git(root, "log", "--no-merges", "--name-only", "--format=@@%s", ref) or ""
    order, files, cur = [], {}, None
    for line in log.splitlines():
        if line.startswith("@@"):
            m = re.match(r"(?:Land\s+)?(?:checkpoint\()?((?:CL|M|R)\d+[a-z]?)\b", line[2:], re.I)
            cur = m.group(1).upper() if m else None
            if cur and cur not in files:
                if len(order) >= steps:
                    break
                order.append(cur)
                files[cur] = set()
        elif line.strip() and cur in files:
            files[cur].add(line.strip())
    return [(s, sorted(files[s])) for s in order]


def build(root, out=None, config_path=None, run_gens=True, home_dir=None):
    t0 = time.time()
    root = os.path.abspath(root)
    out = os.path.abspath(out or os.path.join(root, ".board", "map"))
    out_rel = os.path.relpath(out, root).replace("\\", "/") if out.startswith(root + os.sep) else None
    cfg = load_config(root, config_path)
    files = list_files(root, out_rel)
    unread = list_unread(root, out_rel)
    facts = {}
    for name, reader in READERS.items():
        facts.update(reader(root, files))
    res = Resolver(root, files)
    areas = make_areas(files)
    for a, globs in (cfg.get("areas") or {}).items():   # a project may name an area by globs
        fs = [p for p in files if any(fnmatch.fnmatch(p, g) for g in globs)]
        if fs:
            for other in list(areas):
                areas[other] = [p for p in areas[other] if p not in fs]
                if not areas[other]:
                    del areas[other]
            areas[a] = fs
    areas_index = {p: a for a, fs in areas.items() for p in fs}
    features = make_features(files, areas_index)

    things, links, flags = [], [], []
    for lang, fs in sorted(unread.items(), key=lambda kv: -len(kv[1])):
        tops = {}
        for p in fs:
            tops[p.split("/")[0] if "/" in p else "(root)"] = tops.get(p.split("/")[0] if "/" in p else "(root)", 0) + 1
        flags.append({"kind": "unread", "thing": "lang:" + lang,
                      "text": "%d %s file(s) not read (no %s reader yet): %s" % (
                          len(fs), lang, lang, ", ".join("%s/ %d" % (t, n) for t, n in sorted(tops.items(), key=lambda kv: -kv[1])[:4]))})

    others = run_other_readers(root, out_rel, cfg, home_dir=home_dir)
    for name, r in others.items():
        things.extend(r["things"]); links.extend(r["links"]); flags.extend(r["flags"])

    def link(frm, to, kind, file, evidence, line=None):
        links.append({"from": frm, "to": to, "kind": kind,
                      "check": {"reader": "code", "file": file, "contains": evidence}, **({"line": line} if line else {})})

    # files, imports (through barrels), tables, schemas
    imported_by = {p: set() for p in files}
    imports_of = {p: set() for p in files}
    tables, schemas = {}, {}
    for p, f in facts.items():
        things.append({"id": "file:" + p, "kind": "file", "path": p, "lines": f["lines"], "area": areas_index[p],
                       "exports": f["exports"][:40], "doc": f["doc"], "test": _is_test(p)})
        for imp in f["imports"]:
            t = res.resolve(p, imp["from"], f["lang"])
            if not t or t == p:
                continue
            for real in _through_barrel(facts, res, t, imp["names"]) if f["lang"] == "ts" else [t]:
                if real != p and real not in imports_of[p]:
                    imports_of[p].add(real); imported_by[real].add(p)
                    link("file:" + p, "file:" + real, "imports", p, imp["from"], imp["line"])
        for tn, t in f["tables"].items():
            tables[tn] = dict(t, file=p)
            things.append({"id": "table:" + t["sql"], "kind": "table", "name": tn, "file": p, "columns": t["columns"]})
        for zn, z in f["zod"].items():
            schemas.setdefault(zn, []).append((p, z))
    for p, f in facts.items():
        if f["lines"] > BIG_FILE:
            flags.append({"kind": "big-file", "thing": "file:" + p,
                          "text": "%s is %d lines: too big to read whole (over %d)" % (p, f["lines"], BIG_FILE)})

    # tests of each file: a test that imports it, or names its stem
    tests_of = {p: set() for p in files}
    test_files = [p for p in files if _is_test(p)]
    for tp in test_files:
        for real in imports_of[tp]:
            tests_of[real].add(tp)
    stems = {}
    for p in files:
        if not _is_test(p):
            stems.setdefault(os.path.splitext(os.path.basename(p))[0].lower(), []).append(p)
    for tp in test_files:
        base = os.path.basename(tp).lower()
        stem = re.sub(r"^test_|(_test)?\.py$|\.(test|spec)\.[a-z]+$|\.[a-z]+$", "", base)
        for p in stems.get(stem, []):
            if tp not in tests_of[p]:
                tests_of[p].add(tp)
                ev = os.path.splitext(os.path.basename(p))[0]
                if ev in facts[tp].get("_stripped", _read(os.path.join(root, tp))):
                    link("file:" + tp, "file:" + p, "tests", tp, ev)
                else:   # matched by its name only: the check is that both files are still there
                    links.append({"from": "file:" + tp, "to": "file:" + p, "kind": "tests",
                                  "check": {"reader": "code", "file": tp, "exists": [tp, p]}})
    for p, ts in tests_of.items():
        for tp in ts:
            if p in imports_of[tp]:
                links.append({"from": "file:" + tp, "to": "file:" + p, "kind": "tests",
                              "check": {"reader": "code", "file": tp, "imports": p}})

    # routes and the joins
    routes = []
    for p, f in facts.items():
        for r in f["routes"]:
            routes.append(dict(r, file=p, id="route:%s %s" % (r["method"], r["path"])))
    crons = []
    vj = _read(os.path.join(root, "vercel.json"))
    if vj:
        try:
            crons = [c.get("path", "") for c in json.loads(vj).get("crons") or []]
        except ValueError:
            pass
    all_calls = []
    for p, f in facts.items():
        if next_route_path(p) is not None:
            continue
        for c in f["calls"]:
            all_calls.append(dict(c, file=p))
    csrf_re = re.compile("|".join(cfg.get("csrf") or [CSRF_RE]), re.I)
    auth_re = re.compile("|".join(cfg.get("auth") or [AUTH_RE]), re.I)
    mw = [p for p in files if re.match(r"^(src/)?(middleware|proxy)\.(ts|js)$", p)]
    mw_csrf = any(csrf_re.search(facts[p]["_stripped"]) for p in mw if "_stripped" in facts[p])
    joins = []
    for r in sorted(routes, key=lambda r: (r["path"], r["method"])):
        f = facts[r["file"]]
        rx = _route_regex(r["path"])
        callers = [c for c in all_calls if rx.match(_url_regex_text(c["url"]).rstrip("/") or "/")
                   and (c["method"] in (None, r["method"]) or (c["method"] is None and r["method"] == "GET"))]
        callers = [c for c in callers if c["method"] == r["method"] or (c["method"] is None)]
        ui_callers = [c for c in callers if not _is_test(c["file"])]
        test_callers = sorted({c["file"] for c in callers if _is_test(c["file"])} | tests_of[r["file"]])
        things.append({"id": r["id"], "kind": "route", "method": r["method"], "path": r["path"], "file": r["file"]})
        for c in ui_callers:
            link("file:" + c["file"], r["id"], "calls", c["file"], c.get("lit") or c["url"], c["line"])
        link(r["id"], "file:" + r["file"], "handled-by", r["file"],
             "function %s" % r["method"] if f["lang"] == "ts" else r.get("handler", r["path"]))
        # the schema the handler parses with: a local one, else one of that name in a file it imports
        schema, schema_file, schema_name = None, None, None
        span = f["funcs"].get(r["method"]) if f["lang"] == "ts" else None
        body_txt = f.get("_stripped", "")[span[0]:span[1]] if span else f.get("_stripped", "")
        parsed = [n for n in dict.fromkeys(f["parses"]) if re.search(r"\b%s\s*\.\s*(safe)?[pP]arse" % re.escape(n), body_txt)]
        found = []
        for n in parsed:
            if n in f["zod"]:
                found.append((f["zod"][n], r["file"], n)); continue
            for sp_, z in schemas.get(n, []):
                if sp_ in imports_of[r["file"]]:
                    found.append((z, sp_, n)); break
        if len(found) == 1:
            schema, schema_file, schema_name = found[0]
        elif found:   # tried one after another (a creation, else a vote): the route accepts any of them
            schema = {"fields": {}, "mode": "strict" if all(z.get("mode") == "strict" for z, _, _ in found) else
                      "passthrough" if any(z.get("mode") == "passthrough" for z, _, _ in found) else "strip"}
            for z, _, _ in found:
                for k, v in z.get("fields", {}).items():
                    schema["fields"].setdefault(k, v)
            schema_file, schema_name = found[0][1], "+".join(n for _, _, n in found)
        if schema:
            things.append({"id": "schema:%s#%s" % (schema_file, schema_name), "kind": "schema", "file": schema_file,
                           "fields": _schema_fields(schema)})
            link(r["id"], "schema:%s#%s" % (schema_file, schema_name), "validates", r["file"], schema_name.split("+")[0] + ".")
        # tables: those named in the handler file, then one step through what it imports
        touched = sorted(tn for tn in tables if re.search(r"\b%s\b" % re.escape(tn), body_txt))
        via = {}
        for dep in imports_of[r["file"]]:
            df = facts.get(dep, {})
            if dep in {t["file"] for t in tables.values()}:
                continue
            for tn in tables:
                if tn not in touched and re.search(r"\.(from|insert|update|delete|into)\s*\(\s*%s\b" % re.escape(tn), df.get("_stripped", "")):
                    via.setdefault(tn, dep)
        for tn in touched:
            link(r["id"], "table:" + tables[tn]["sql"], "touches", r["file"], tn)
        for tn, dep in via.items():
            link(r["id"], "table:" + tables[tn]["sql"], "touches", dep, tn)
        # what the UI sends against what the schema keeps
        sent, dropped = set(), []
        for c in ui_callers:
            if c["body"]:
                sent.update(c["body"])
                if schema and schema.get("fields"):
                    for k in c["body"]:
                        if k not in schema["fields"] and schema["mode"] != "passthrough":
                            dropped.append({"field": k, "file": c["file"], "line": c["line"], "where": "body"})
        if schema:
            for fld, sub in schema.get("fields", {}).items():
                if sub and sub.get("union"):
                    key, members = sub["union"]["key"], sub["union"]["members"]
                    caller_files = {c["file"] for c in ui_callers}
                    for cf in caller_files:
                        for o in facts[cf]["objects"]:
                            if o["key"] == key and o["value"] in members:
                                keep = members[o["value"]]["fields"]
                                sent.update("%s.%s" % (fld, k) for k in o["keys"])
                                for k in o["keys"]:
                                    if k not in keep and members[o["value"]].get("mode") != "passthrough":
                                        dropped.append({"field": "%s.%s" % (fld, k), "file": cf, "line": o["line"],
                                                        "where": '%s "%s"' % (key, o["value"])})
        if schema and schema.get("fields"):   # MAP1: each field the screen sends and the schema keeps is a pipe of its own
            sid = "schema:%s#%s" % (schema_file, schema_name)
            for c in ui_callers:
                for k in c["body"] or []:
                    if k in schema["fields"]:
                        links.append({"from": "file:" + c["file"], "to": sid, "kind": "sends", "field": k,
                                      "check": {"reader": "code", "file": c["file"], "contains": k}, "line": c["line"]})
                        links.append({"from": sid, "to": r["id"], "kind": "accepts", "field": k,
                                      "check": {"reader": "code", "file": schema_file, "contains": k + ":"}})
        for d in dropped:
            mode = schema.get("mode", "strip")
            flags.append({"kind": "dropped-field", "thing": r["id"],
                          "text": "%s %s: `%s` is sent (%s:%d, %s) but the schema %s %s it" % (
                              r["method"], r["path"], d["field"], d["file"], d["line"], d["where"], schema_name,
                              "refuses" if mode == "strict" else "silently drops"),
                          "check": {"reader": "code", "file": d["file"], "contains": d["field"].split(".")[-1]}})
        guards = {}
        if r["method"] in WRITE_METHODS and f["lang"] == "ts":
            guards = {"csrf": bool(csrf_re.search(body_txt)) or mw_csrf, "auth": bool(auth_re.search(body_txt))}
            if re.search(cfg.get("public") or PUBLIC_RE, r["path"], re.I):
                guards["auth"] = "public"
            missing = [g for g in ("csrf", "auth") if not guards[g]]
            if missing and not r["path"].startswith(("/api/cron", "/api/webhook")):
                flags.append({"kind": "no-" + "-".join(missing), "thing": r["id"],
                              "text": "%s %s writes with no %s check (%s)" % (
                                  r["method"], r["path"], " and no ".join(m.upper() if m == "csrf" else m for m in missing),
                                  r["file"])})
        elif r["method"] in WRITE_METHODS and "auth" in r:   # MAP5: a Python handler's branch
            guards = {"auth": bool(r["auth"])}
            if re.search(cfg.get("public") or PUBLIC_RE, r["path"], re.I):
                guards["auth"] = "public"
            if not guards["auth"]:
                flags.append({"kind": "no-auth", "thing": r["id"],
                              "text": "%s %s writes with no auth check before or in its branch (%s:%d)" % (
                                  r["method"], r["path"], r["file"], r.get("line") or 0)})
        if not ui_callers and r["path"] not in crons and ("auth" not in r or (
                r["method"] != "HEAD" and re.match(r"^/_?api/", r["path"]))):   # MAP5: a page or an asset is fetched by the browser
            flags.append({"kind": "uncalled", "thing": r["id"],
                          "text": "%s %s: nothing in the code calls it%s" % (r["method"], r["path"],
                                                                            " (only tests)" if test_callers else "")})
        joins.append({"route": r["id"], "method": r["method"], "path": r["path"], "handler": r["file"],
                      "callers": sorted({"%s:%d" % (c["file"], c["line"]) for c in ui_callers}),
                      "sent": sorted(sent), "accepts": _schema_fields(schema) if schema else None,
                      "schema": "%s#%s" % (schema_file, schema_name) if schema else None,
                      "tables": touched + ["%s (via %s)" % (tn, d) for tn, d in sorted(via.items())],
                      "tests": test_callers, "guards": guards, "dropped": dropped})

    # received, never read: a field a screen declares for what a GET returns, read nowhere on any screen
    ui_files = [p for p in files if _is_ui(p) and facts[p]["lang"] == "ts"]
    ui_text = {p: facts[p]["_stripped"] for p in ui_files}
    get_callers = {}
    for j in joins:
        if j["method"] == "GET":
            for c in j["callers"]:
                get_callers.setdefault(c.rsplit(":", 1)[0], []).append(j["route"])
    for cf, rids in get_callers.items():
        if cf not in ui_text:
            continue
        for tname, t in facts[cf]["types"].items():
            for fld in t["fields"]:
                if len(fld) < 4:
                    continue
                pat = re.compile(r"\b%s\b" % re.escape(fld))
                reads = 0
                for p, s in ui_text.items():
                    for m in pat.finditer(s):
                        if p == cf and t["span"][0] <= m.start() < t["span"][1]:
                            continue
                        reads += 1
                        break
                    if reads:
                        break
                if not reads:
                    flags.append({"kind": "never-read", "thing": "file:" + cf,
                                  "text": "`%s` (type %s, %s:%d) comes from %s but no screen reads it" % (
                                      fld, tname, cf, t["line"], ", ".join(x.split(":", 1)[1] for x in sorted(set(rids))[:2])),
                                  "check": {"reader": "code", "file": cf, "contains": fld}})

    gens = run_generators(root, out, cfg["generators"], facts, areas_index) if run_gens and cfg["generators"] else []
    for g in gens:
        things.append({"id": "generator:" + g["name"], "kind": "generator", "run": g["run"], "area": g["area"]})
        links.append({"from": "generator:" + g["name"], "to": "area:%s" % g["area"], "kind": "generates",
                      "check": {"run": g["run"]}})
        if g["rc"] != 0:
            flags.append({"kind": "generator-failed", "thing": "generator:" + g["name"],
                          "text": "`%s` exits %d: its output says the code and its generated part disagree" % (g["run"], g["rc"])})

    # one line per area: what it is for (the entry file's leading comment), size, entry points
    area_rows = []
    for a, fs in areas.items():
        code = [p for p in fs if not _is_test(p)]
        ext_in = {p: len([q for q in imported_by[p] if areas_index[q] != a]) for p in fs}
        entry = sorted(fs, key=lambda p: (-(os.path.basename(p).split(".")[0] in ("index", "__init__", "main")),
                                          -ext_in[p], -facts[p]["lines"]))
        doc = next((facts[p]["doc"] for p in entry if facts[p]["doc"] and not facts[p]["doc"].startswith("(not read")), "")
        entries = []
        for p in fs:
            for r in facts[p]["routes"]:
                entries.append("%s %s" % (r["method"], r["path"]))
            pg = next_page_path(p)
            if pg:
                entries.append(pg)
            if facts[p].get("main"):
                entries.append(p)
        tests = sorted({t for p in fs for t in tests_of[p] if areas_index[t] != a} | {p for p in fs if _is_test(p)})
        area_rows.append({"area": a, "files": len(fs), "code": len(code), "lines": sum(facts[p]["lines"] for p in fs),
                          "for": doc, "entries": entries, "tests": tests,
                          "card": "areas/%s.md" % _card_name(a)})
        things.append({"id": "area:" + a, "kind": "area", "files": fs, "for": doc})
    feature_rows = []
    for w, fs in features.items():
        feature_rows.append({"feature": w, "files": len(fs), "lines": sum(facts[p]["lines"] for p in fs),
                             "areas": sorted({areas_index[p] for p in fs}), "card": "areas/feature-%s.md" % _card_name(w)})
        things.append({"id": "feature:" + w, "kind": "feature", "files": fs})

    added = load_added(root)   # M3/M9: what parts added by hand, each with its check
    days = _confirm_days(root, config_path)
    existing_ids = {t.get("id") for t in things}
    for t in added["things"]:
        if t.get("id") not in existing_ids:
            things.append(dict(t, added=True))
            existing_ids.add(t.get("id"))
        if isinstance(t.get("check"), dict):
            links.append({"from": t.get("id"), "to": t.get("id"), "kind": "is-there", "check": t["check"], "added": True})
    for ln in added["links"]:
        links.append(dict(ln, added=True))
    for name, probe, when in unconfirmed(added, days):
        flags.append({"kind": "unconfirmed", "thing": name,
                      "text": "%s: %s; a browser part does: %s" % (name, "last confirmed %s, over %d days ago" % (when, days) if when
                                                                 else "never confirmed", probe)})
    commit = (_git(root, "rev-parse", "--short", "HEAD") or "").strip() or None
    dirty = bool((_git(root, "status", "--porcelain", "--untracked-files=no") or "").strip())
    data = {"version": 1, "root": root, "commit": commit, "dirty": dirty, "fingerprint": fingerprint(facts),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seconds": None,
            "files": {p: facts[p]["sha"] for p in sorted(facts)},
            "stat": {p: facts[p].get("stat") for p in sorted(facts)},
            "unread": {lang: sorted(fs) for lang, fs in unread.items()},
            "readers": {n: {"summary": r["summary"], "files": r["files"]} for n, r in others.items()},
            "areas": area_rows, "features": feature_rows, "joins": joins, "generators": gens,
            "things": things, "links": links, "flags": flags}
    os.makedirs(os.path.join(out, "areas"), exist_ok=True)
    for row in area_rows:
        _write(out, row["card"], area_card(row, areas[row["area"]], facts, imports_of, imported_by, tests_of,
                                           areas_index, joins, gens, flags))
    for row in feature_rows:
        _write(out, row["card"], area_card({"area": "feature " + row["feature"], "for": "", "entries": [],
                                            "tests": [], "lines": row["lines"]}, features[row["feature"]], facts,
                                           imports_of, imported_by, tests_of, areas_index, joins, gens, flags,
                                           feature=True))
    for n, r in others.items():
        _write(out, "areas/%s.md" % n, workflow_card(r) if n == "workflow" else reader_card(n, r))
    _write(out, "joins.md", joins_md(data))
    data["seconds"] = round(time.time() - t0, 2)
    ov = overview_md(data)
    _write(out, "overview.md", ov)
    data["overview_lines"] = ov.count("\n")
    _write(out, "map.json", json.dumps(data, indent=1, ensure_ascii=False, default=list) + "\n")
    return data, out


def reader_card(name, r):
    """One card per reader beyond code: what it found, by kind, then its flags."""
    L = ["# %s" % r["summary"], "", "Generated by `kit.py map`; each link below carries a check `--check` reruns.", ""]
    flags = r["flags"]
    if flags:
        L.append("## Flags (%d)" % len(flags))
        L.extend("- **%s** %s" % (f["kind"], f["text"]) for f in flags)
        L.append("")
    kinds = {}
    for t in r["things"]:
        kinds.setdefault(t["kind"], []).append(t)
    out_of = {}
    for ln in r["links"]:
        out_of.setdefault(ln["from"], []).append(ln)
    for k, ts in kinds.items():
        L.append("## %s (%d)" % (k, len(ts)))
        for t in ts[:200]:
            extra = "; ".join("%s %s" % (ln["kind"], ln["to"].split(":", 1)[-1]) for ln in out_of.get(t["id"], [])[:8])
            L.append("- %s%s" % (t["id"].split(":", 1)[-1], (" (%s)" % extra) if extra else ""))
        if len(ts) > 200:
            L.append("- +%d more in map.json" % (len(ts) - 200))
        L.append("")
    return "\n".join(L) + "\n"


def _card_name(a):
    return re.sub(r"[^\w.-]+", "_", a.replace("/*", "-other").replace("/", "-")).strip("_") or "root"


def _write(out, rel, text):
    p = os.path.join(out, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def _schema_fields(schema, prefix=""):
    if not schema:
        return []
    out = []
    for k, sub in schema.get("fields", {}).items():
        out.append(prefix + k)
        if sub and sub.get("union"):
            for lit, mem in sub["union"]["members"].items():
                out.extend(_schema_fields(mem, "%s%s[%s=%s]." % (prefix, k, sub["union"]["key"], lit)))
        elif sub and sub.get("fields"):
            out.extend(_schema_fields(sub, prefix + k + "."))
    if schema.get("union"):
        for lit, mem in schema["union"]["members"].items():
            out.extend(_schema_fields(mem, "%s[%s=%s]." % (prefix, schema["union"]["key"], lit)))
    return out


# ── the pages ──────────────────────────────────────────────────────────────────────────────────────────────────

def overview_md(d):
    L = []
    name = os.path.basename(d["root"].rstrip("/"))
    nfiles = len(d["files"])
    nlines = sum(r["lines"] for r in d["areas"])
    L.append("# Map of %s, built from %s%s in %.1fs" % (name, d["commit"] or "a folder (no git)",
                                                       " + uncommitted changes" if d["dirty"] else "", d["seconds"] or 0))
    L.append("%d code files, %d lines; generated by `kit.py map`, never edited by hand. `kit.py map --check`: still true?" % (nfiles, nlines))
    unread = d.get("unread") or {}
    if unread:   # what the map could not read comes first: a silent overview would read as "nothing wrong"
        n_un = sum(len(v) for v in unread.values())
        L.append("**NOT READ: %d source file(s), no reader yet: %s.** This map covers %d of %d source files; "
                 "its flags say nothing about the rest." % (n_un, ", ".join("%d %s" % (len(v), k) for k, v in
                                                                         sorted(unread.items(), key=lambda kv: -len(kv[1]))),
                                                          nfiles, nfiles + n_un))
    L.append("")
    L.append("## Areas (card: areas/<name>.md)")
    L.append("| area | for | files | lines | entry points |")
    L.append("|---|---|---|---|---|")
    rows = sorted(d["areas"], key=lambda r: -r["lines"])
    budget_areas = 22
    for r in rows[:budget_areas]:
        ent = ", ".join(r["entries"][:2]) + (" +%d" % (len(r["entries"]) - 2) if len(r["entries"]) > 2 else "")
        L.append("| %s | %s | %d | %d | %s |" % (r["area"], (r["for"] or "-")[:70].replace("|", "/"), r["files"], r["lines"], ent or "-"))
    if len(rows) > budget_areas:
        L.append("| +%d smaller areas | in map.json | %d | %d | |" % (len(rows) - budget_areas, sum(r["files"] for r in rows[budget_areas:]),
                                                                     sum(r["lines"] for r in rows[budget_areas:])))
    if d["features"]:
        L.append("")
        L.append("## Features across areas (card: areas/feature-<name>.md)")
        L.append("; ".join("**%s** %d files in %s" % (f["feature"], f["files"], ", ".join(f["areas"][:4]) +
                                                       (" +%d" % (len(f["areas"]) - 4) if len(f["areas"]) > 4 else ""))
                           for f in d["features"][:8]))
    if d["generators"]:
        L.append("")
        L.append("Generators: " + "; ".join("`%s` -> %s (exit %d)" % (g["run"], g["out"], g["rc"]) for g in d["generators"]))
    if d.get("readers"):
        L.append("")
        L.append("## Beyond code (card: areas/<reader>.md)")
        for n, r in d["readers"].items():
            L.append("- %s" % r["summary"])
    L.append("")
    order = ["unread", "unconfirmed", "powerbi-needs-export", "pbi-missing-measure", "pbi-missing-relationship",
             "pbi-ambiguous-relationship", "pbi-personal-source", "pbi-unused-measure", "pbi-missing-report",
             "doc-missing-citation", "doc-missing-bibliography", "doc-figure-script-gone", "doc-figure-unreferenced",
             "doc-question-unanswered", "broken-link", "dropped-field", "no-csrf-auth", "no-csrf", "no-auth", "never-read", "generator-failed", "uncalled", "big-file"]
    counts = {}
    for f in d["flags"]:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    L.append("## Flags at the joins: %s (all in joins.md)" % (", ".join("%d %s" % (counts[k], k) for k in order if k in counts) or "none"))
    room = MAX_OVERVIEW - len(L) - 1
    shown = 0
    flags = sorted(d["flags"], key=lambda f: order.index(f["kind"]) if f["kind"] in order else 99)
    per_kind = {}
    for f in flags:
        if shown >= room:
            break
        per_kind[f["kind"]] = per_kind.get(f["kind"], 0) + 1
        if per_kind[f["kind"]] > (6 if f["kind"] in ("dropped-field", "no-csrf", "no-csrf-auth") else 4 if f["kind"] in ("never-read", "unread") else 3):
            continue
        L.append("- **%s** %s" % (f["kind"], f["text"]))
        shown += 1
    L.append("Joins table (route, fields sent / accepted, handler, tables, tests): joins.md")
    return "\n".join(L[:MAX_OVERVIEW]) + "\n"


def area_card(row, fs, facts, imports_of, imported_by, tests_of, areas_index, joins, gens, flags, feature=False):
    a = row["area"]
    L = ["# %s" % a, ""]
    if row.get("for"):
        L += ["For: " + row["for"], ""]
    L.append("%d files, %d lines." % (len(fs), sum(facts[p]["lines"] for p in fs)))
    fset0 = set(fs)
    code = [p for p in fs if not _is_test(p)]
    screens = sorted([p for p in code if _is_ui(p)], key=lambda p: -facts[p]["lines"])[:2]
    ncall = {j["route"]: len(j["callers"]) for j in joins}
    writes = sorted({"%s %s" % (r["method"], r["path"]) for p in code for r in facts[p]["routes"] if r["method"] in WRITE_METHODS},
                    key=lambda w: (-ncall.get("route:" + w, 0), w))[:3]
    lean = {}
    for p in code:
        for q in imports_of[p]:
            if q not in fset0 and not _is_test(q):
                lean[q] = lean.get(q, 0) + 1
    core = [q for q, _ in sorted(lean.items(), key=lambda kv: (-kv[1] * max(1, facts[kv[0]]["lines"]) ** 0.5, kv[0]))[:2]]
    start = (["screens " + ", ".join(screens)] if screens else []) + (["writes " + ", ".join(writes)] if writes else []) + \
        (["leans on " + ", ".join(core)] if core else [])
    if start:
        L.append("Start here: " + "; ".join(start) + ".")
    if row.get("entries"):
        L += ["", "## Entry points"] + ["- " + e for e in row["entries"]]
    L += ["", "## Files", "| file | lines | exports | what it is |", "|---|---|---|---|"]
    for p in sorted(fs, key=lambda p: -facts[p]["lines"]):
        ex = ", ".join(facts[p]["exports"][:8]) + (" +%d" % (len(facts[p]["exports"]) - 8) if len(facts[p]["exports"]) > 8 else "")
        L.append("| %s | %d%s | %s | %s |" % (p, facts[p]["lines"], " (big)" if facts[p]["lines"] > BIG_FILE else "",
                                            ex.replace("|", "/") or "-", (facts[p]["doc"] or "")[:80].replace("|", "/")))
    fset = set(fs)
    out_counts, in_counts = {}, {}
    for p in fs:
        for q in imports_of[p]:
            if q not in fset:
                out_counts[q] = out_counts.get(q, 0) + 1
        for q in imported_by[p]:
            if q not in fset:
                in_counts[q] = in_counts.get(q, 0) + 1
    if out_counts:
        L += ["", "## It leans on (imports out, by use)"]
        L += ["- %s (%d lines, %s) x%d" % (q, facts[q]["lines"], areas_index[q], n)
              for q, n in sorted(out_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:25]]
    if in_counts:
        L += ["", "## What leans on it (imported by)"]
        L += ["- %s (%s) x%d" % (q, areas_index[q], n) for q, n in sorted(in_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:25]]
    tests = sorted({t for p in fs for t in tests_of[p]} | {p for p in fs if _is_test(p)})
    L += ["", "## Tests"] + (["- " + t for t in tests[:40]] or ["- none found"])
    js = [j for j in joins if j["handler"] in fset or any(c.rsplit(":", 1)[0] in fset for c in j["callers"])]
    if js:
        L += ["", "## Routes it serves or calls (joins.md has the fields)"]
        L += ["- %s %s -> %s%s" % (j["method"], j["path"], j["handler"], (" [schema %s]" % j["schema"]) if j["schema"] else "") for j in js[:30]]
    g_here = [g for g in gens if g["area"] in (a, a.replace("feature ", "")) or fset & set(g.get("files") or [])]
    if g_here:
        L += ["", "## Its own generators"] + ["- `%s` (exit %d): [output](../%s)" % (g["run"], g["rc"], g["out"]) for g in g_here]
    fl = [f for f in flags if f["thing"].split(":", 1)[-1] in fset or any(j["route"] == f["thing"] for j in js)]
    if fl:
        L += ["", "## Flags"] + ["- **%s** %s" % (f["kind"], f["text"]) for f in fl[:30]]
    return "\n".join(L) + "\n"


def joins_md(d):
    L = ["# Joins: each route, what the UI sends, what the schema keeps, the handler, its tables, its tests", "",
         "Built from %s. A route with no caller, a field sent but dropped, a write with no CSRF or auth check is in Flags." % (d["commit"] or "a folder"), ""]
    L += ["## Flags (%d)" % len(d["flags"])] + ["- **%s** %s" % (f["kind"], f["text"]) for f in d["flags"]] + [""]
    L += ["## Routes (%d)" % len(d["joins"]), "| route | called from | sends | schema accepts | handler | tables | tests | guards |",
          "|---|---|---|---|---|---|---|---|"]
    for j in d["joins"]:
        acc = j["accepts"]
        L.append("| %s %s | %s | %s | %s | %s | %s | %s | %s |" % (
            j["method"], j["path"], ", ".join(j["callers"][:3]) + (" +%d" % (len(j["callers"]) - 3) if len(j["callers"]) > 3 else "") or "**nothing**",
            ", ".join(j["sent"][:12]) or "-",
            ("%s: " % j["schema"].split("#")[-1] + ", ".join([x for x in acc if "[" not in x][:12]) +
             (" (+%d in union members)" % len([x for x in acc if "[" in x]) if any("[" in x for x in acc) else "")) if acc is not None else "no schema found",
            j["handler"], ", ".join(j["tables"][:6]) or "-", ", ".join(j["tests"][:3]) + (" +%d" % (len(j["tests"]) - 3) if len(j["tests"]) > 3 else "") or "**none**",
            ", ".join("%s %s" % (k, v if isinstance(v, str) else "yes" if v else "**no**") for k, v in j["guards"].items()) or "-"))
    return "\n".join(L) + "\n"


# ── fresh or refused ───────────────────────────────────────────────────────────────────────────────────────────

def check(root, out=None, config_path=None, run_gens=True, home_dir=None):
    """0 when the map still tells the truth: the code's fingerprint matches, and every link's check passes
    (each import, call, schema, table still written where the map says; each generator still exits 0; each added
    external thing or link carries a valid check that passes)."""
    root = os.path.abspath(root)
    out = os.path.abspath(out or os.path.join(root, ".board", "map"))
    try:
        with open(os.path.join(out, "map.json"), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return 1, "STALE: no map at %s: run `kit.py map`" % out
    out_rel = os.path.relpath(out, root).replace("\\", "/") if out.startswith(root + os.sep) else None
    files = list_files(root, out_rel)
    old, stat = d.get("files") or {}, d.get("stat") or {}
    now = {}
    for p in files:   # a file whose size and time did not move is not read again (a slow disk reads 800 files in a minute)
        try:
            st = os.stat(os.path.join(root, p))
        except OSError:
            continue
        now[p] = old[p] if p in old and stat.get(p) == [st.st_size, st.st_mtime_ns] else _sha(_read(os.path.join(root, p)))
    changed = sorted(p for p in set(now) | set(old) if now.get(p) != old.get(p))
    if d.get("readers") is not None:   # the readers beyond code: their files, read again the same way
        prev = {p: sha for r in d["readers"].values() for p, sha in r["files"].items()}
        cur = {p: sha for r in run_other_readers(root, out_rel, load_config(root, config_path), home_dir=home_dir).values()
               for p, sha in r["files"].items()}
        changed += sorted(p for p in set(prev) | set(cur) if prev.get(p) != cur.get(p))
    problems = []
    if changed:
        problems.append("%d file(s) changed since the map was built from %s: %s" % (
            len(changed), d.get("commit") or "this folder", ", ".join(changed[:8]) + (" ..." if len(changed) > 8 else "")))
    added = load_added(root)    # M3/M9: the added entries as they are now, not as the last build saw them
    problems.extend(validate_added(added))
    cache, failed, ran = {}, [], 0
    live = [ln for ln in d.get("links") or [] if not ln.get("added")]
    live += [{"from": t.get("id"), "to": t.get("id"), "kind": "is-there", "check": t.get("check")} for t in added["things"]]
    live += added["links"]
    for ln in live:
        c = ln.get("check") if isinstance(ln.get("check"), dict) else {}
        if c.get("probe") or not any(k in c for k in ("run", "contains", "imports", "exists")):
            continue
        if "run" in c and not run_gens:
            continue
        ran += 1
        why = run_check(root, c, cache, home_dir=home_dir)
        if why:
            failed.append("%s -%s-> %s: %s" % (ln.get("from"), ln.get("kind"), ln.get("to"), why))
    if failed:
        problems.append("%d of %d link checks fail: %s" % (len(failed), ran, "; ".join(failed[:6]) + (" ..." if len(failed) > 6 else "")))
    if problems:
        return 1, "STALE: " + " | ".join(problems) + "\nRun `kit.py map` to rebuild it."
    msg = "map fresh: built from %s, %d files unchanged, %d link checks pass" % (d.get("commit") or "a folder", len(now), ran)
    unc = unconfirmed(added, _confirm_days(root, config_path))
    if unc:   # never shown as fine: what only a browser sees is unconfirmed until a browser part looks again
        msg = ("UNCONFIRMED: %d thing(s) only a browser sees: %s\n" % (len(unc), "; ".join(
            "%s (%s): %s" % (n, "last confirmed %s" % w if w else "never confirmed", pr) for n, pr, w in unc[:6]))) + \
            msg.replace("map fresh", "the rest of the map is fresh")
    return 0, msg


# ---------------------------------------------------------------------------------------------------------------------
# MAP1: run water through the map. From one point (a thing, a file, a route, or the words of a question), follow the
# links in map.json both ways, run each link's check live against the files as they are now, and name the first link
# whose check fails: the leak. The flags on the things the water passes come with it, so a known leak is never hidden.
# ---------------------------------------------------------------------------------------------------------------------
FLOW_STOP = set("""a an and are as at be by can do does for from how i in is it its me my of on or our that the their them
this to was what when where which who why will with you your le la les un une des du de et est que qui quoi ou où dans
sur pour par avec comment pourquoi quand""".split())
FLOW_SCREEN = 40   # --ask prints at most one screen


def _fold(text):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).lower()


def _thing_words(t):
    return _fold(" ".join(str(t.get(k) or "") for k in ("id", "name", "path", "file", "title", "doc")))


def load_map(root, out=None, config_path=None, home_dir=None):
    """map.json as built; built first when there is none (an agent pours water without knowing it must build)."""
    root = os.path.abspath(root)
    out = os.path.abspath(out or os.path.join(root, ".board", "map"))
    try:
        with open(os.path.join(out, "map.json"), encoding="utf-8") as fh:
            return json.load(fh), False
    except (OSError, ValueError):
        d, _ = build(root, out, config_path, run_gens=False, home_dir=home_dir)
        return d, True


def _flow_links(root, d):
    """The links as check() sees them: the built ones, and the hand-added ones as the added file holds them now."""
    added = load_added(root)
    live = [ln for ln in d.get("links") or [] if not ln.get("added")]
    live += [{"from": t.get("id"), "to": t.get("id"), "kind": "is-there", "check": t.get("check"), "added": True}
             for t in added["things"]]
    live += [dict(ln, added=True) for ln in added["links"]]
    return live


def resolve_start(d, point):
    """The thing ids a starting point names: an id, a file path, a route ("POST /api/x" or "/api/x"), else the
    things whose id or path holds it (accents and case ignored). [] when nothing matches."""
    things = d.get("things") or []
    ids = {t.get("id") for t in things}
    for ln in d.get("links") or []:
        ids.add(ln.get("from")); ids.add(ln.get("to"))
    ids.discard(None)
    p = (point or "").strip()
    if not p:
        return []
    if p in ids:
        return [p]
    rel = p.replace("\\", "/").lstrip("./") if not p.startswith("/") else p
    for pre in ("file:", "doc:", "route:", "table:", "schema:"):
        if pre + rel in ids:
            return [pre + rel]
    hits = [t["id"] for t in things if t.get("id") and rel in (t.get("path"), t.get("file")) and t.get("kind") in ("file", "document")]
    if hits:
        return hits
    if rel.startswith("/") or re.match(r"^(GET|POST|PUT|PATCH|DELETE)\s", rel, re.I):
        want = rel.split(None, 1)
        hits = [t["id"] for t in things if t.get("kind") == "route" and (
            t.get("path") == want[-1] and (len(want) == 1 or t.get("method", "").upper() == want[0].upper()))]
        if hits:
            return hits
    f = _fold(rel)
    return sorted(i for i in ids if f in _fold(i))[:8]


def nearest(d, point, n=5):
    """The names closest to a point the map does not know, for a typo."""
    import difflib
    ids = [t.get("id") for t in d.get("things") or [] if t.get("id")]
    f = _fold(point)
    keyed = {}
    for i in ids:
        keyed.setdefault(_fold(i.split(":", 1)[-1]), i)
        keyed.setdefault(_fold(os.path.basename(i.split(":", 1)[-1])), i)
    close = difflib.get_close_matches(f, list(keyed), n=n, cutoff=0.5)
    return list(dict.fromkeys(keyed[c] for c in close))


def ask_starts(d, question, n=3):
    """The starting things for a question in plain words: those whose names hold the most of its words."""
    words = [w for w in re.findall(r"[a-z0-9]+", _fold(question)) if len(w) >= 3 and w not in FLOW_STOP]
    if not words:
        return [], words
    scored = []
    for t in d.get("things") or []:
        if not t.get("id") or t.get("kind") in ("section", "area", "feature"):
            continue
        toks = set(re.findall(r"[a-z0-9]+", _thing_words(t)))   # whole words of its names ("son" is not in "json")
        hit = [w for w in words if w in toks or (len(w) >= 4 and any(k.startswith(w) for k in toks))]
        if hit:
            # more of the question's words, then a word that names the thing itself (its id), then the shorter id
            idt = set(re.findall(r"[a-z0-9]+", _fold(t["id"])))
            own = sum(1 for w in hit if w in idt)
            scored.append((-len(set(hit)), -own, len(t["id"]), t["id"]))
    scored.sort()
    return [s[3] for s in scored[:n]], words


def _bfs(starts, links, depth):
    """Walk order: (link, distance) for each link reached from the starts within `depth` hops, both directions."""
    adj = {}
    for i, ln in enumerate(links):
        adj.setdefault(ln.get("from"), []).append(i)
        if ln.get("to") != ln.get("from"):
            adj.setdefault(ln.get("to"), []).append(i)
    seen, order, frontier, dist = set(starts), [], list(starts), {s: 0 for s in starts}
    taken = set()
    for hop in range(1, depth + 1):
        nxt = []
        for node in frontier:
            for i in adj.get(node, []):
                if i in taken:
                    continue
                taken.add(i)
                order.append((i, hop))
                ln = links[i]
                other = ln.get("to") if ln.get("from") == node else ln.get("from")
                if other not in seen:
                    seen.add(other); dist[other] = hop; nxt.append(other)
        frontier = nxt
    return order, dist


def _path_to(starts, target, links, depth):
    """The links of one shortest path from a start to the target (both directions), or None."""
    adj = {}
    for i, ln in enumerate(links):
        adj.setdefault(ln.get("from"), []).append(i)
        adj.setdefault(ln.get("to"), []).append(i)
    prev = {s: None for s in starts}
    frontier = list(starts)
    for _ in range(depth):
        nxt = []
        for node in frontier:
            for i in adj.get(node, []):
                ln = links[i]
                other = ln.get("to") if ln.get("from") == node else ln.get("from")
                if other in prev:
                    continue
                prev[other] = (node, i)
                if other in target:
                    path, cur = [], other
                    while prev[cur]:
                        cur, li = prev[cur]
                        path.append(li)
                    return path[::-1]
                nxt.append(other)
        frontier = nxt
        if not frontier:
            break
    return None


def flow(root, point=None, to=None, depth=2, ask=None, out=None, config_path=None, home_dir=None, run=True, limit=None,
         memory=False):
    """Pour water at `point` (or at the things a question names): the things and links it reaches, each link's check
    run live, the first failing one named as the leak, and the flags on the things passed. Returns a dict."""
    root = os.path.abspath(root)
    d, built = load_map(root, out, config_path, home_dir)
    words = []
    mem = load_memory(root) if memory else None
    if ask:
        starts, words = ask_starts(d, ask)
        if mem:   # the joints a question's words name start the walk at their files too
            ids = {t.get("id") for t in d.get("things") or []}
            for j in memory_for(mem, words, [], n=3):
                for f in j["files"][:2]:
                    if "file:" + f in ids and "file:" + f not in starts:
                        starts.append("file:" + f)
    else:
        starts = resolve_start(d, point)
    res = {"root": root, "map_commit": d.get("commit"), "map_built_at": d.get("built_at"), "built_now": built,
           "point": point, "ask": ask, "words": words, "starts": starts, "to": to, "depth": depth,
           "things": [], "links": [], "flags": [], "leak": None, "unknown": None, "nearest": []}
    if not starts:
        res["unknown"] = ask or point
        res["nearest"] = nearest(d, (ask or point or ""))
        return res
    links = _flow_links(root, d)
    if to:
        targets = resolve_start(d, to)
        if not targets:
            res["unknown"] = to
            res["nearest"] = nearest(d, to)
            return res
        res["to_ids"] = targets
        path = _path_to(starts, set(targets), links, max(depth, 8))
        if path is None:
            res["no_path"] = True
            order = []
        else:
            order = [(i, n + 1) for n, i in enumerate(path)]
    else:
        order, _ = _bfs(starts, links, depth)
    cache = {}
    by_id = {t.get("id"): t for t in d.get("things") or []}
    reached = list(starts)
    for i, hop in order:
        ln = links[i]
        c = ln.get("check") if isinstance(ln.get("check"), dict) else {}
        if c.get("probe"):
            status, why = "probe", "only a browser sees it: %s" % c.get("probe")
        elif not any(k in c for k in ("run", "contains", "imports", "exists")):
            status, why = "unchecked", "no check"
        elif "run" in c and not run:
            status, why = "skipped", "a run check (--no-run)"
        else:
            why = run_check(root, c, cache, home_dir=home_dir)
            status = "leak" if why else "ok"
        row = {"hop": hop, "from": ln.get("from"), "kind": ln.get("kind"), "to": ln.get("to"), "check": c,
               "status": status, "why": why if status != "ok" else None}
        for k in ("field", "line", "added"):
            if ln.get(k) is not None:
                row[k] = ln[k]
        res["links"].append(row)
        if status == "leak" and res["leak"] is None:
            res["leak"] = row
        for x in (ln.get("from"), ln.get("to")):
            if x not in reached:
                reached.append(x)
    for x in reached:
        t = by_id.get(x) or {"id": x}
        res["things"].append({k: t[k] for k in ("id", "kind", "path", "file", "method", "fields") if k in t})
    rs = set(reached)
    for f in d.get("flags") or []:
        if f.get("thing") in rs:
            row = dict(f)
            c = f.get("check") if isinstance(f.get("check"), dict) else None
            if c and any(k in c for k in ("contains", "exists", "imports")):
                row["still"] = run_check(root, c, cache, home_dir=home_dir) is None
            res["flags"].append(row)
    if mem:
        files = [x[5:] for x in reached if str(x).startswith("file:")]
        near = set(x[5:] for x in starts if str(x).startswith("file:"))
        for r in res["links"]:
            if r["hop"] == 1:
                near.update(str(y)[5:] for y in (r["from"], r["to"]) if str(y).startswith("file:"))
        res["memory"] = memory_for(mem, words or re.findall(r"[a-z0-9]+", _fold(point or "")), files, near=near)
        res["redo"] = mem.get("redo") or {}
    return res



# ---------------------------------------------------------------- MAP2: what memory knows, on the map
# The owner (2026-12-01): a trap is water stuck in a pipe or a leak where no water should come out. The map shows a
# link that fails now; memory knows the joints that leaked before and are held by a patch, which way water must
# flow (decisions, rules), which joints keep leaking (themes) and where work was done twice (redo log). This layer
# puts them on the same walk: `kit.py map flow ... --memory`.
MEMORY_DIRS = (".board/memory", ".story")
MEM_SKIP = re.compile(r"^(\.board/|\.story/|docs/|\.kit/|\.claude/|\.agents/)|\.(md|json|jsonl|png|svg)$")
PART_RE = re.compile(r"\b([A-Za-z]{1,4}\d{1,3}[a-z]?)\b")


def _memory_dir(root):
    for m in MEMORY_DIRS:
        if os.path.isfile(os.path.join(root, m, "ledger.md")):
            return os.path.join(root, m)
    return None


def read_ledger(path):
    """The ledger's entries: id, kind, status, text and their fields (source, design, theme, quote, because...)."""
    out, cur = [], None
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^## ([A-Z]+\d+) \(([a-z]+)(?:, ([a-z]+))?\): (.*)$", line.rstrip("\n"))
        if m:
            cur = {"id": m.group(1), "kind": m.group(2), "status": m.group(3) or "", "text": m.group(4).strip()}
            out.append(cur)
            continue
        f = re.match(r"^([a-z_]+): (.*)$", line.rstrip("\n"))
        if cur is not None and f:
            cur[f.group(1)] = f.group(2).strip()
    return out


def _part_ids(*vals):
    ids = []
    for v in vals:
        for m in PART_RE.findall(v or ""):
            u = m.upper()
            if re.match(r"^(CL|M|R|MAP|O|A|BD|CR)\d", u) and u not in ids:
                ids.append(u)
    return ids


def _commits_by_part(root):
    """part id -> {file: commits} from the history: each commit's subject names its step (CL26, M16, map2...)."""
    try:
        out = subprocess.run(["git", "-C", root, "log", "--no-merges", "--format=%x00%s", "--name-only", "-5000"],
                             capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return {}
    by = {}
    for block in out.split("\x00")[1:]:
        lines = [x for x in block.split("\n") if x.strip()]
        if not lines:
            continue
        ids = _part_ids(lines[0])
        if len(lines) - 1 > 25:
            continue   # a bulk commit (an import, a mass rename) says nothing about one joint
        for pid in ids:
            d = by.setdefault(pid, {})
            for f in lines[1:]:
                d[f] = d.get(f, 0) + 1
    return by


def _board_posts(root):
    """The board's step posts (title, part, verdict): what each step fixed or built. Read through the kit's own
    board client; with no board, the step prompts in docs/prompts."""
    posts = []
    cli = os.path.join(root, ".kit", "board_cli.py")
    if os.path.isfile(cli):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="kit_map_posts_")
        try:
            subprocess.run([sys.executable, "-I", cli, "list", "posts", "--all", "--out-dir", tmp], cwd=root,
                           capture_output=True, text=True, timeout=60)
            pd = os.path.join(tmp, "posts")
            for fn in sorted(os.listdir(pd)) if os.path.isdir(pd) else []:
                try:
                    d = json.load(open(os.path.join(pd, fn), encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if d.get("part") and d.get("title"):
                    posts.append({"part": str(d["part"]).upper(), "title": d["title"], "status": d.get("status", ""),
                                  "verdict": (d.get("verdict") or "")[:240], "id": fn[:-5]})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if not posts:
        pdir = os.path.join(root, "docs", "prompts")
        for fn in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
            m = re.match(r"^([a-z]+\d+[a-z]?)-(.+)\.md$", fn)
            if m:
                posts.append({"part": m.group(1).upper(), "title": m.group(2).replace("-", " "), "status": "",
                              "verdict": "", "id": fn[:-3]})
    return posts


def _funcs_by_part(root):
    """part id -> {(file, function)}: the functions each step's commits changed (from the diff's hunk headers)."""
    try:
        out = subprocess.run(["git", "-C", root, "log", "--no-merges", "--format=%x00%s", "-U0", "-p", "-5000",
                              "--", "*.py", "*.js", "*.html"], capture_output=True, text=True, timeout=120,
                             errors="replace").stdout
    except Exception:
        return {}
    by, ids, cur = {}, [], None
    for line in out.split("\n"):
        if line.startswith("\x00"):
            ids, cur = _part_ids(line[1:]), None
        elif line.startswith("+++ b/"):
            cur = line[6:].strip()
        elif line.startswith("+") and cur and ids and re.match(r"^\+\s*(def|function|class)\s", line):
            f = re.match(r"^\+\s*(?:def|function|class)\s+([A-Za-z_$][\w$]*)", line)
            if f:   # a function the step added is its own joint
                for pid in ids:
                    by.setdefault(pid, {})
                    by[pid][(cur, f.group(1))] = by[pid].get((cur, f.group(1)), 0) + 2
        elif line.startswith("@@") and cur and ids:
            m = re.search(r"@@[^@]*@@\s*(.*)$", line)
            ctx = m.group(1) if m else ""
            f = re.search(r"\bdef\s+(\w+)|\bfunction\s+([A-Za-z_$][\w$]*)|\bclass\s+(\w+)", ctx)
            if f:
                name = f.group(1) or f.group(2) or f.group(3)
                for pid in ids:
                    by.setdefault(pid, {})
                    by[pid][(cur, name)] = by[pid].get((cur, name), 0) + 1
    return by


def build_memory(root):
    """The joints memory knows, each placed on files: fixes (patched joints), decisions and rules (the direction
    water must flow), observations; with the guard tests, the theme's count and the redo log's count."""
    md = _memory_dir(root)
    if not md:
        return {"joints": [], "themes": {}, "redo": {}}
    entries = read_ledger(os.path.join(md, "ledger.md"))
    by = _commits_by_part(root)
    themes = {}
    for e in entries:
        t = (e.get("theme") or "").strip().lower().rstrip("s")
        if t:
            themes[t] = themes.get(t, 0) + 1
    redo = {}
    rdir = os.path.join(md, "redo")
    if os.path.isdir(rdir):
        for fn in os.listdir(rdir):
            if fn.endswith(".jsonl") and not fn.startswith("_"):
                for line in open(os.path.join(rdir, fn), encoding="utf-8"):
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    k = (r.get("kind") or "redo").lower()
                    x = redo.setdefault(k, {"n": 0, "tokens": 0, "why": r.get("why", "")[:160]})
                    x["n"] += 1
                    x["tokens"] += int(r.get("tokens") or 0)
    joints = []
    for e in entries:
        if e.get("status") not in ("", "active"):
            continue
        if "MAP2" in (e.get("source") or "").upper():
            continue   # the map's own benchmark record: it names the benchmark's traps, never a project's
        files = {}
        for pid in _part_ids(e.get("source"), e.get("design")):
            for f, n in by.get(pid, {}).items():
                files[f] = files.get(f, 0) + n
        if not files and e.get("design"):
            # a design step named by its post id ("r5-every-rule..."): its part is the first word
            for pid in _part_ids(e["design"].split("-")[0]):
                for f, n in by.get(pid, {}).items():
                    files[f] = files.get(f, 0) + n
        ranked = sorted(files, key=lambda f: (-files[f], f))
        code = [f for f in ranked if not MEM_SKIP.search(f) and os.path.exists(os.path.join(root, f))]
        guard = [f for f in code if re.search(r"(^|/)test_[^/]*\.(py|js)$", f)][:4]
        eb = e.get("enforced_by") or ""
        if eb.startswith("test:"):
            g = eb[5:].split("::")[0]
            if g not in guard:
                guard.insert(0, g)
        theme = (e.get("theme") or "").strip().lower().rstrip("s")
        joints.append({"id": e["id"], "kind": e["kind"], "text": e["text"], "theme": e.get("theme", ""),
                       "theme_count": themes.get(theme, 0), "source": e.get("source", ""), "design": e.get("design", ""),
                       "because": e.get("because", ""), "quote": e.get("quote", "")[:200],
                       "files": [f for f in code if f not in guard][:6], "guard": guard,
                       "enforced_by": eb or "review"})
    for p in _board_posts(root):
        if p["status"] in ("planned", "held") or p["part"].startswith("CR"):
            continue   # a step that changed nothing yet, or a review
        files = by.get(p["part"], {})
        ranked = sorted(files, key=lambda f: (-files[f], f))
        code = [f for f in ranked if not MEM_SKIP.search(f) and os.path.exists(os.path.join(root, f))]
        if not code:
            continue
        guard = [f for f in code if re.search(r"(^|/)test_[^/]*\.(py|js)$", f)][:4]
        joints.append({"id": p["part"], "kind": "step", "text": p["title"], "theme": "", "theme_count": 0,
                       "source": p["id"], "design": "", "because": p["verdict"], "quote": "",
                       "files": [f for f in code if f not in guard][:6], "guard": guard, "enforced_by": "step"})
    fb = _funcs_by_part(root)
    for j in joints:
        pids = _part_ids(j.get("source"), j.get("design"), j["id"] if j["kind"] == "step" else "")
        fs = {}
        for pid in pids:
            for k, n in fb.get(pid, {}).items():
                if not MEM_SKIP.search(k[0]) and not re.search(r"(^|/)test_", k[0]):
                    fs[k] = fs.get(k, 0) + n
        j["funcs"] = ["%s::%s" % k for k in sorted(fs, key=lambda k: -fs[k])[:12]]
    # a file in most joints (the kit's hub) says nothing about one joint: it does not place a joint on a walk
    count = {}
    for j in joints:
        for f in set(j["files"]):
            count[f] = count.get(f, 0) + 1
    hubs = sorted(f for f, n in count.items() if n > max(8, len(joints) // 5))
    return {"joints": joints, "themes": themes, "redo": redo, "hubs": hubs}


def load_memory(root):
    """The memory layer, cached in .board/map/memory.json until the ledger or HEAD changes."""
    md = _memory_dir(root)
    if not md:
        return {"joints": [], "themes": {}, "redo": {}}
    try:
        head = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        head = ""
    stamp = "%s:%s" % (head, int(os.path.getmtime(os.path.join(md, "ledger.md"))))
    cp = os.path.join(root, ".board", "map", "memory.json")
    try:
        c = json.load(open(cp, encoding="utf-8"))
        if c.get("stamp") == stamp or not head:   # a copy with no git keeps the layer it was given
            return c
    except (OSError, ValueError):
        pass
    c = build_memory(root)
    c["stamp"] = stamp
    try:
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        with open(cp, "w", encoding="utf-8") as f:
            json.dump(c, f, indent=1)
    except OSError:
        pass
    return c


def memory_for(mem, words, files, n=8, near=()):
    """The joints for this walk: those whose words the question holds (their files start the walk), then those
    on the files the water passes. Decisions and rules come with what they decided."""
    W = set(words or [])
    hubs = set(mem.get("hubs") or []) - set(near or ())   # a hub right at the start is the start's own pipe
    files = [f for f in (files or []) if f not in hubs]
    scored = []
    for j in mem.get("joints") or []:
        toks = set(re.findall(r"[a-z0-9]+", _fold(" ".join([j["text"], j.get("theme", ""), j.get("quote", ""),
                                                            " ".join(j["files"] + j["guard"])]))))
        hit = len([w for w in W if w in toks or (len(w) >= 4 and any(k.startswith(w) for k in toks))])
        on = len(set(j["files"] + j["guard"]) & set(files))
        if hit >= 2 or on:
            scored.append((-(hit * 2 + on), -j.get("theme_count", 0), j["id"], j))
    scored.sort(key=lambda x: x[:3])
    return [s[3] for s in scored[:n]]


def render_memory(joints, mem):
    L = []
    tag = {"fix": "PATCHED", "decision": "DECIDED", "rule": "RULE", "observation": "SEEN", "step": "BUILT"}
    for j in joints:
        extra = []
        if j.get("theme"):
            extra.append("%s, %dx" % (j["theme"], j.get("theme_count", 0)))
        if j.get("source"):
            extra.append(j["source"])
        L.append("%s %s (%s): %s" % (tag.get(j["kind"], j["kind"].upper()), j["id"], "; ".join(extra), j["text"]))
        if j.get("because"):
            L.append("    because: %s" % j["because"][:200])
        if j["files"] or j["guard"]:
            L.append("    at: %s%s" % (", ".join(j["files"][:4]) or "-", " | guard: " + ", ".join(j["guard"][:3]) if j["guard"] else " | guard: review only"))
    for k, r in sorted((mem.get("redo") or {}).items(), key=lambda kv: -kv[1]["n"])[:2]:
        if any(k in (j.get("theme") or "").lower() for j in joints):
            L.append("REDONE %dx (%s, %s tokens): %s" % (r["n"], k, "{:,}".format(r["tokens"]), r["why"]))
    return L


# ---------------------------------------------------------------- MAP2: the map as real flows
# The owner's analogy (2026-12-01): pour water at one point (a command, a route, a tap on the page) and follow the
# pipe it travels to where it lands (a file, a table, a git push, a request), stuck or leaking. Not the
# neighbourhood of a file: the path. Entry points: CLI subcommands (argparse + their dispatch branch), HTTP routes
# (the branch that tests the path), page functions that call a route. Pipes: calls, followed across modules.
# Where the water lands: files written, commands run, routes called, board documents written, env read.
FLOW_SKIP = re.compile(r"(^|/)(tests?/|test_[^/]*$|\.kit/|\.agents/|vendor/|node_modules/|\.git/|docs/)|map_ab")
SINK_CALLS = {"_board_write": "board", "board_write": "board"}


VALVE_RE = re.compile(r"\b(is taken|refus\w*|STOP\b|not allowed|cannot|must first|first:|blocked|held\b|is behind|"
                      r"stale|conflict|already|not on the board|pass --|--take|--force|--anyway)", re.I)


def _valve_text(x):
    """A string the code says when it stops the water (a refusal and how to pass it), or None."""
    if not isinstance(x, str) or len(x) < 18 or len(x) > 600 or "\n" in x[:60]:
        return None
    if not VALVE_RE.search(x) or not re.search(r"[a-z]{3,} [a-z]{2,}", x):
        return None
    return re.sub(r"\s+", " ", x).strip()[:170]


class _PyFlow(ast.NodeVisitor):
    def __init__(self, rel, src):
        self.rel, self.src = rel, src
        self.funcs = {}        # name -> {line, doc, calls:[(mod_alias|None, name)], sinks:[str], routes:[str]}
        self.imports = {}      # alias -> module name
        self.parsers = {}      # cli name -> help
        self.flags = []        # (flag, help) of add_argument
        self.pvar = {}         # variable -> subcommand it holds (s = sp.add_parser("launch"))
        self.pwords = {}       # subcommand -> its flags and their help
        self.main_guard = False
        self.branches = []     # (const, [calls], line, func)
        self.cur = None

    def visit_Import(self, n):
        for a in n.names:
            self.imports[a.asname or a.name.split(".")[0]] = a.name.split(".")[-1]

    def visit_ImportFrom(self, n):
        for a in n.names:
            self.imports[a.asname or a.name] = (n.module or "").split(".")[-1] + ":" + a.name

    def visit_FunctionDef(self, n):
        prev = self.cur
        self.cur = n.name
        doc = (ast.get_docstring(n) or "").strip().split("\n")[0][:160]
        self.funcs.setdefault(n.name, {"line": n.lineno, "doc": doc, "calls": [], "sinks": [], "routes": [], "valves": []})
        self.generic_visit(n)
        self.cur = prev
    visit_AsyncFunctionDef = visit_FunctionDef

    def _f(self):
        return self.funcs.setdefault(self.cur or "<module>", {"line": 0, "doc": "", "calls": [], "sinks": [], "routes": [], "valves": []})

    def visit_Expr(self, n):
        if isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            return   # a docstring or a bare string: what the code says about itself, not what it says when it stops
        self.generic_visit(n)

    def visit_Constant(self, n):
        if self.cur:
            v = _valve_text(n.value)
            if v:
                fv = self._f().setdefault("valves", [])
                if v not in fv and len(fv) < 12:
                    fv.append(v)

    @staticmethod
    def _consts(node):
        return [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]

    def visit_Assign(self, n):
        v = n.value
        if isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "add_parser" and v.args \
                and isinstance(v.args[0], ast.Constant) and isinstance(v.args[0].value, str):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    self.pvar[t.id] = v.args[0].value
        self.generic_visit(n)

    def visit_If(self, n):
        if self.cur is None and isinstance(n.test, ast.Compare) and any(
                isinstance(c, ast.Constant) and c.value == "__main__" for c in ast.walk(n.test)):
            self.main_guard = True
        consts = []
        for c in ast.walk(n.test):
            if isinstance(c, ast.Constant) and isinstance(c.value, str):
                consts.append(c.value)
        if consts:
            calls = []
            for st in n.body:
                for c in ast.walk(st):
                    if isinstance(c, ast.Call):
                        nm = self._callname(c)
                        if nm:
                            calls.append(nm)
            for k in consts:
                self.branches.append((k, calls, n.lineno, self.cur))
        self.generic_visit(n)

    @staticmethod
    def _callname(c):
        f = c.func
        if isinstance(f, ast.Name):
            return (None, f.id)
        if isinstance(f, ast.Attribute):
            base = f.value.id if isinstance(f.value, ast.Name) else None
            return (base, f.attr)
        return None

    def visit_Call(self, c):
        nm = self._callname(c)
        f = self._f()
        if nm:
            f["calls"].append(nm)
            base, name = nm
            args = [a.value for a in c.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if name == "add_argument" and args and args[0].startswith("--"):
                hl = [k.value.value for k in c.keywords if k.arg == "help" and isinstance(k.value, ast.Constant)]
                self.flags.append((args[0], (str(hl[0]) if hl else "")[:120]))
                if base in self.pvar:
                    self.pwords.setdefault(self.pvar[base], []).append("%s %s" % (args[0], (str(hl[0]) if hl else "")[:200]))
            if name == "add_parser" and args:
                hl = [k.value.value for k in c.keywords if k.arg in ("help", "description") and isinstance(k.value, ast.Constant)]
                self.parsers[args[0]] = (hl[0] if hl else "")[:160]
            if name in SINK_CALLS and len(args) >= 2:
                f["sinks"].append("writes board %s (%s)" % (args[1], args[0]))
            elif name == "open" and len(c.args) >= 2 and isinstance(c.args[1], ast.Constant) and str(c.args[1].value)[:1] in "wa":
                where = [x for x in self._consts(c.args[0]) if "/" in x or "." in x]
                f["sinks"].append("writes file %s" % (where[0] if where else "(a path)"))
            elif name in ("run", "check_output", "check_call", "Popen", "call") and base == "subprocess" and c.args:
                words = [x for x in self._consts(c.args[0])][:4]
                if words:
                    f["sinks"].append("runs `%s`" % " ".join(w for w in words if len(w) < 40))
            elif name in ("get", "getenv") and base in ("environ", "os") and args:
                f["sinks"].append("reads env %s" % args[0])
            elif name in ("replace", "rename") and base == "os":
                f["sinks"].append("replaces a file")
        for x in self._consts(c):
            if re.match(r"^/_?api/[\w/.-]+", x):
                f["routes"].append(re.match(r"^/_?api/[\w/.-]*", x).group(0))
        self.generic_visit(c)


JS_FUNC = re.compile(r"(?:function\s+([A-Za-z_$][\w$]*)\s*\(|([A-Za-z_$][\w$]*)\s*[:=]\s*function\s*\(|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*\([^)]*\)\s*=>)")


def _js_funcs(rel, text):
    """Functions of a JS/HTML file by brace matching: name -> {line, calls, sinks, routes}."""
    out = {}
    for m in JS_FUNC.finditer(text):
        name = m.group(1) or m.group(2) or m.group(3)
        i = text.find("{", m.end())
        if i < 0 or i - m.end() > 200:
            continue
        depth, j = 0, i
        while j < len(text):
            ch = text[j]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        body = text[i:j]
        if len(body) > 20000:
            body = body[:20000]
        f = out.setdefault(name, {"line": text.count("\n", 0, m.start()) + 1, "doc": "", "calls": [], "sinks": [], "routes": [], "valves": []})
        f["calls"] = [(None, c) for c in set(re.findall(r"\b([A-Za-z_$][\w$]*)\s*\(", body)) if c != name]
        f["routes"] = sorted(set(re.findall(r"""["'`](/_?api/[\w/.-]*)""", body)))
        for k in set(re.findall(r"""localStorage\.setItem\(\s*["'`]([^"'`]+)""", body)):
            f["sinks"].append("writes localStorage %s" % k)
        for k in set(re.findall(r"""\.doc\(\s*["'`]([^"'`]+)""", body)):
            f["sinks"].append("writes db %s" % k)
        for k in set(re.findall(r"""method\s*:\s*["'](POST|PUT|PATCH|DELETE)""", body)):
            f["sinks"].append("sends %s" % k)
    return out


def build_flows(root):
    """Every function's pipes (calls), where water lands in it (sinks) and the routes it calls; the entry points:
    CLI subcommands, HTTP routes, and page functions that call a route."""
    files = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith(".") or d in (".claude",)]
        for fn in fns:
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if FLOW_SKIP.search(rel) or not fn.endswith((".py", ".js", ".html")):
                continue
            try:
                text = open(full, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if fn.endswith(".py"):
                try:
                    v = _PyFlow(rel, text)
                    v.visit(ast.parse(text))
                except (SyntaxError, ValueError):
                    continue
                try:
                    mdoc = (ast.get_docstring(ast.parse(text)) or "").strip().split("\n")[0][:200]
                except (SyntaxError, ValueError):
                    mdoc = ""
                files[rel] = {"lang": "py", "funcs": v.funcs, "imports": v.imports, "parsers": v.parsers,
                              "branches": v.branches, "main": v.main_guard, "doc": mdoc, "flags": v.flags,
                              "pwords": v.pwords}
            else:
                files[rel] = {"lang": "js", "funcs": _js_funcs(rel, text), "imports": {}, "parsers": {}, "branches": []}
    mod_file = {}
    for rel in files:
        if rel.endswith(".py"):
            mod_file.setdefault(os.path.basename(rel)[:-3], rel)
    js_names = {}
    for rel, f in files.items():
        if f["lang"] == "js":
            for n in f["funcs"]:
                js_names.setdefault(n, rel)
    nodes = {}

    def resolve(rel, call):
        base, name = call
        f = files[rel]
        if f["lang"] == "js":
            if name in f["funcs"]:
                return "%s::%s" % (rel, name)
            if name in js_names:
                return "%s::%s" % (js_names[name], name)
            return None
        if base is None:
            if name in f["funcs"]:
                return "%s::%s" % (rel, name)
            imp = f["imports"].get(name)
            if imp and ":" in imp:
                m, n = imp.split(":", 1)
                tf = mod_file.get(m)
                if tf and n in files[tf]["funcs"]:
                    return "%s::%s" % (tf, n)
            return None
        if base == "self" and name in f["funcs"]:
            return "%s::%s" % (rel, name)
        m = f["imports"].get(base, base)
        tf = mod_file.get(m.split(":")[0]) if m else None
        if tf and name in files[tf]["funcs"]:
            return "%s::%s" % (tf, name)
        return None

    for rel, f in files.items():
        for name, fn in f["funcs"].items():
            calls = []
            for c in fn["calls"]:
                r = resolve(rel, c)
                if r and r not in calls and r != "%s::%s" % (rel, name):
                    calls.append(r)
            nodes["%s::%s" % (rel, name)] = {"file": rel, "name": name, "line": fn["line"], "doc": fn["doc"],
                                             "calls": calls, "sinks": sorted(set(fn["sinks"])),
                                             "routes": sorted(set(fn["routes"])), "valves": fn.get("valves", [])}
    entries = []
    for rel, f in files.items():
        if f["parsers"]:
            agg = {}
            for const, calls, line, func in f["branches"]:
                if const in f["parsers"]:
                    tgt = [r for r in (resolve(rel, c) for c in calls) if r]
                    a = agg.setdefault(const, {"line": line, "to": []})
                    # the branch that does the command (its own function) goes first; gates shared by several after
                    own = [t for t in tgt if t.split("::")[-1].lstrip("_").replace("_cmd", "") in (const.replace("-", "_"),)]
                    for t in reversed(own):
                        if t in a["to"]:
                            a["to"].remove(t)
                        a["to"].insert(0, t)
                    for t in tgt:
                        if t not in a["to"]:
                            a["to"].append(t)
                    if own:
                        a["line"] = line
            for const, a in agg.items():
                if a["to"]:
                    entries.append({"id": "cli:%s %s" % (os.path.basename(rel), const), "kind": "cli",
                                    "help": f["parsers"][const], "words": " ".join(f.get("pwords", {}).get(const, []))[:3000],
                                    "file": rel, "line": a["line"], "to": a["to"][:8]})
        for const, calls, line, func in f["branches"]:
            if re.match(r"^/_?api/[\w/.-]*$", const) or (const.startswith("/_") and len(const) > 2 and " " not in const):
                tgt = [r for r in (resolve(rel, c) for c in calls) if r]
                entries.append({"id": "route:%s" % const, "kind": "route", "help": "", "file": rel, "line": line,
                                "to": tgt[:6], "handler": "%s::%s" % (rel, func) if func else None})
    # a script run on its own (`python3 install.py --update`) is an entry: its doc and its flags say what it does
    for rel, f in files.items():
        if f.get("main") and "main" in f["funcs"] and not f["parsers"]:   # a file with subcommands: they are its entries
            fl_txt = " ".join("%s %s" % (a, h) for a, h in f.get("flags", [])[:40])
            entries.append({"id": "script:%s" % rel, "kind": "script", "help": f.get("doc", ""), "words": fl_txt,
                            "file": rel, "line": f["funcs"]["main"]["line"], "to": ["%s::main" % rel]})
    # page functions that call a route are entries too (a tap starts there)
    for nid, n in nodes.items():
        if n["file"].endswith((".js", ".html")) and n["routes"]:
            entries.append({"id": "page:%s" % n["name"], "kind": "page", "help": "", "file": n["file"],
                            "line": n["line"], "to": [nid]})
    return {"nodes": nodes, "entries": entries}


GUIDE_GLOBS = ("AGENTS.md", "CLAUDE.md", "README.md", "kit/*.md", "kit/*/*.md", ".claude/skills/*/SKILL.md",
               "docs/*.md")


def guide_words(root, entries):
    """What the project's own guides say each entry is for: every guide line that names a command, a script or a
    route adds its words to that entry (a task in plain words, "keep me updated", meets `kit.py sub` there)."""
    import glob as _g
    pats = []
    for e in entries:
        k, i = e["kind"], e["id"].split(":", 1)[1]
        if k == "cli":
            tool, sub = i.split(" ", 1)
            pats.append((e, re.compile(r"%s\s+%s\b" % (re.escape(tool), re.escape(sub)))))
        elif k == "script":
            pats.append((e, re.compile(r"(?<![\w/])%s\b" % re.escape(os.path.basename(i)))))
        elif k == "route" and len(i) > 6:
            pats.append((e, re.compile(re.escape(i) + r"\b")))
    add = {}
    seen = set()
    for g in GUIDE_GLOBS:
        for path in sorted(_g.glob(os.path.join(root, g))):
            if path in seen:
                continue
            seen.add(path)
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for line in text.split("\n"):
                if len(line) < 12:
                    continue
                hits = [e for e, rx in pats if rx.search(line)]
                if 0 < len(hits) <= 3:   # a line naming many commands is a list, not what one is for
                    for e in hits:
                        add.setdefault(e["id"], []).append(line[:400])
    for e in entries:
        if e["id"] in add:
            e["guide"] = " ".join(add[e["id"]])[:6000]
    return entries


def load_flows(root):
    try:
        head = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        head = ""
    cp = os.path.join(root, ".board", "map", "flows.json")
    try:
        c = json.load(open(cp, encoding="utf-8"))
        if c.get("stamp") == head or not head:
            return c
    except (OSError, ValueError):
        pass
    c = build_flows(root)
    guide_words(root, c["entries"])
    c["stamp"] = head
    try:
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        with open(cp, "w", encoding="utf-8") as f:
            json.dump(c, f)
    except OSError:
        pass
    return c


def _route_entry(fl, route):
    best = None
    for e in fl["entries"]:
        if e["kind"] == "route":
            r = e["id"][6:]
            if route == r or (route.startswith(r) and r.endswith("/")):
                if best is None or len(r) > len(best["id"]):
                    best = e
    return best


def _patch_index(mem):
    """function -> the joints that patched it; a function nearly every step touched (a main, a dispatcher) is a hub:
    its patches say nothing about one flow."""
    idx = {}
    for j in (mem or {}).get("joints") or []:
        for f in j.get("funcs") or []:
            idx.setdefault(f, []).append(j)
    return {f: js for f, js in idx.items() if len(js) <= 6}


def trace(fl, start_ids, depth=6, limit=24, patches=None):
    """The pipe from an entry: the calls that lead to where water lands (sinks, routes), pruned to those paths."""
    nodes = fl["nodes"]
    memo = {}

    def lands(nid, d, seen):
        if nid in memo:
            return memo[nid]
        n = nodes.get(nid)
        if not n or d > depth or nid in seen:
            return False
        seen = seen | {nid}
        hit = bool(n["sinks"] or n["routes"] or (patches and nid in patches))
        for c in n["calls"]:
            if lands(c, d + 1, seen):
                hit = True
        memo[nid] = hit
        return hit

    lines, shown, told = [], set(), set()

    def walk(nid, d, seen):
        if len(lines) >= limit or nid in seen or d > depth:
            return
        n = nodes.get(nid)
        if not n:
            return
        seen = seen | {nid}
        if nid in shown:
            lines.append("%s%s() (above)" % ("  " * d, n["name"]))
            return
        shown.add(nid)
        land = []
        land += n["sinks"][:3]
        for r in n["routes"][:2]:
            e = _route_entry(fl, r)
            land.append("calls %s%s" % (r, " -> %s" % (e["to"][0].split("::")[-1] + "()") if e and e["to"] else ""))
        lines.append("%s%s() %s:%d%s" % ("  " * d, n["name"], n["file"], n["line"],
                                          ("  => " + "; ".join(land)) if land else ""))
        for j in [j for j in (patches or {}).get(nid, []) if j["id"] not in told][:2]:
            told.add(j["id"])
            lines.append("%s  ! PATCHED %s: %s%s" % ("  " * d, j["id"], j["text"][:110],
                         " | guard: " + ", ".join(j["guard"][:2]) if j.get("guard") else ""))
        dry = [nodes[c]["name"] + "()" for c in n["calls"] if c in nodes and not lands(c, d + 1, seen)]
        if dry and d <= 1 and len(lines) < limit:
            # pipes that shape the water without landing it themselves (a value kept, a rule applied)
            lines.append("%s· also: %s" % ("  " * (d + 1), ", ".join(dry[:14]) + (" ..." if len(dry) > 14 else "")))
        for c in n["calls"]:
            if lands(c, d + 1, seen):
                walk(c, d + 1, seen)

    for s in start_ids:
        walk(s, 0, frozenset())
    return lines


def ask_flows(fl, question, n=3):
    """The entry points a task names: its words in the command or route, its help, and the first line of the docs
    of the functions its water passes."""
    words = [w for w in re.findall(r"[a-z0-9]+", _fold(question)) if len(w) >= 3 and w not in FLOW_STOP]
    nodes = fl["nodes"]
    scored = []
    # a word most entries hold (the project's own name) tells nothing about which one: weigh by rarity
    owns = [set(re.findall(r"[a-z0-9]+", _fold(e["id"] + " " + e.get("help", "") + " " + e.get("words", ""))))
            for e in fl["entries"]]
    guides = [set(re.findall(r"[a-z0-9]+", _fold(e.get("guide", "")))) for e in fl["entries"]]
    N = max(len(owns), 1)
    import math
    idf = {w: math.log((N + 1) / (1 + sum(1 for o in owns if w in o))) for w in words}
    gidf = {w: math.log((N + 1) / (1 + sum(1 for o in guides if w in o))) for w in words}
    for e, own, gd in zip(fl["entries"], owns, guides):
        near = set()
        for t in e["to"][:3]:
            nd = nodes.get(t) or {}
            near |= set(re.findall(r"[a-z0-9]+", _fold(nd.get("name", "").replace("_", " ") + " " + nd.get("doc", ""))))
        hit_own = [w for w in words if w in own or (len(w) >= 4 and any(k.startswith(w) for k in own))]
        hit_near = [w for w in words if w in near or (len(w) >= 4 and any(k.startswith(w) for k in near))]
        hit_g = [w for w in words if w in gd]
        sc = sum(3 * idf[w] for w in set(hit_own)) + sum(idf[w] for w in set(hit_near) - set(hit_own)) \
            + sum(2 * gidf[w] for w in set(hit_g) - set(hit_own))
        if sc:
            scored.append((-round(sc, 3), {"cli": 0, "script": 1, "route": 2, "page": 3}.get(e["kind"], 4), e["id"], e))
    scored.sort(key=lambda x: x[:3])
    out, ids = [], set()
    for sc in scored:
        if sc[3]["id"] not in ids:
            ids.add(sc[3]["id"]); out.append(sc[3])
    return out[:n], words


def file_flows(fl, root, point, n=200):
    """MAP5: `map flow --flows <file>`: the file's entry points (its commands, its routes, its page actions), each with
    its help (or the first line of the function it runs), so the next call names one; a file with none lists its
    functions that land water. None when `point` is not a file of the project."""
    rel = point
    if os.path.isabs(rel):
        rel = os.path.relpath(rel, root)
    rel = os.path.normpath(rel).replace(os.sep, "/")
    if not os.path.isfile(os.path.join(root, rel)):
        return None
    nodes = fl["nodes"]

    def say(e):
        h = e.get("help") or ""
        if not h:
            w = re.sub(r"\W", "_", e["id"].split(":", 1)[-1].split()[-1]).lower()
            ts = e.get("to") or ([e["handler"]] if e.get("handler") else [])
            named = [t for t in ts if w and w in ((nodes.get(t) or {}).get("name") or "").lower()]
            for t in named + ts:
                h = (nodes.get(t) or {}).get("doc") or ""
                if h:
                    break
        return re.sub(r"\s+", " ", h).strip()[:110]
    es = sorted([e for e in fl["entries"] if e.get("file") == rel], key=lambda e: (e["kind"] != "cli", e["kind"], e["id"]))
    L = []
    if es:
        kinds = {"cli": "COMMANDS", "script": "SCRIPT", "route": "ROUTES", "page": "PAGE ACTIONS"}
        for k in ("cli", "script", "route", "page"):
            ks = [e for e in es if e["kind"] == k]
            if not ks:
                continue
            L.append("%s in %s (%d): `map flow --flows <one>` follows it" % (kinds[k], rel, len(ks)))
            L.extend("  %s%s" % (e["id"].split(":", 1)[-1], (": " + say(e)) if say(e) else "") for e in ks[:n])
            if len(ks) > n:
                L.append("  ... %d more" % (len(ks) - n))
        return L
    fns = sorted([(nd["line"], nd["name"], nd.get("doc") or "") for nid, nd in nodes.items()
                  if nd.get("file") == rel and (nd.get("sinks") or nd.get("routes"))])
    if fns:
        L.append("FUNCTIONS in %s that land water (%d; no command or route of its own): `map flow --flows <name>` follows one" % (rel, len(fns)))
        L.extend("  %s()%s" % (nm, (": " + d[:100]) if d else "") for _, nm, d in fns[:n])
        return L
    return ["NO FLOW: %s holds no command, route or page action, and none of its functions writes, runs or calls out "
            "(`map flow %s` walks its links instead)" % (rel, rel)]


def flow_valves(fl, start_ids, depth=6, n=8):
    """Every valve on a flow, nearest first: where the code stops the water and says how to pass. A part that
    continues a step meets `launch`'s 'is taken ... --take' here, however deep the call."""
    nodes, out, seen = fl["nodes"], [], set()
    frontier = [(s, 0) for s in start_ids]
    while frontier:
        nid, d = frontier.pop(0)
        if nid in seen or d > depth:
            continue
        seen.add(nid)
        nd = nodes.get(nid)
        if not nd:
            continue
        for v in nd.get("valves") or []:
            out.append((d, nd["name"], nd["file"], nd["line"], v))
        frontier.extend((c, d + 1) for c in nd["calls"])
    out.sort(key=lambda x: (x[0] > 1, 0 if "--" in x[4] else 1, x[0]))
    return out[:n]


def render_flows(fl, entries, words, mem=None, limit=34):
    L = []
    files = []
    patches = _patch_index(mem) if mem else None
    others = entries[2:]
    entries = entries[:2]
    for e in entries:
        L.append("FLOW %s%s  (%s:%d)" % (e["id"], (": " + e["help"]) if e.get("help") else "", e["file"], e["line"]))
        for d, nm, f, ln, v in flow_valves(fl, e["to"] or ([e["handler"]] if e.get("handler") else []), n=6):
            L.append("  VALVE %s() %s:%d: \"%s\"" % (nm, f, ln, v))
        tl = trace(fl, e["to"] or ([e["handler"]] if e.get("handler") else []), limit=max(6, (limit - 5) // max(len(entries), 1)),
                   patches=patches)
        L.extend("  " + x for x in tl)
        for x in tl:
            m = re.search(r" ([\w./-]+\.(?:py|js|html)):\d+", x)
            if m and m.group(1) not in files:
                files.append(m.group(1))
    if mem:
        shown = set(re.findall(r"PATCHED (\w+):", "\n".join(L)))
        rest = [j for j in memory_for(mem, words, files, n=6, near=set(files[:3])) if j["id"] not in shown][:3]
        L.extend(x for x in render_memory(rest, mem) if not x.startswith("    because"))
    if limit and len(L) > limit:   # the trace is cut, never a flow's head or its valves
        keep = [x for x in L if x.startswith(("FLOW ", "  VALVE "))]
        rest = [x for x in L if not x.startswith(("FLOW ", "  VALVE "))]
        L = [x for x in L if x in keep or x in rest[:max(limit - len(keep), 0)]]
    if others:
        # the stations near the task: the model picks the right one and asks for its flow
        L.append("OTHER ENTRIES the words name (`map flow --flows <entry> --memory` for one):")
        L.extend("  %s%s" % (e["id"], (": " + e["help"][:90]) if e.get("help") else "") for e in others[:8])
    return L


def _short_check(c):
    if not c:
        return "no check"
    if c.get("probe"):
        return "probe"
    if c.get("run"):
        return "run `%s`" % c["run"]
    if "contains" in c:
        return "%s holds `%s`" % (c.get("file"), c["contains"])
    if "imports" in c:
        return "%s and %s are there" % (c.get("file"), c["imports"])
    if c.get("exists"):
        return "there: %s" % ", ".join(c["exists"][:3])
    return "no check"


def render_flow(res, limit=None):
    """The walk as text, the leak first when there is one; `limit` lines at most (one screen for --ask)."""
    L = []
    if res["unknown"] is not None:
        L.append("NOT ON THE MAP: `%s`%s" % (res["unknown"], " (the words: %s)" % ", ".join(res["words"]) if res.get("ask") else ""))
        if res["nearest"]:
            L.append("nearest: " + ", ".join(res["nearest"]))
        L.append("`kit.py map` rebuilds the map if it is new; `kit.py map flow --ask \"<words>\"` searches by name.")
        return "\n".join(L)
    n_ok = sum(1 for r in res["links"] if r["status"] == "ok")
    n_leak = sum(1 for r in res["links"] if r["status"] == "leak")
    head = "water from %s%s: %d things, %d links (%d hold, %d leak%s), %d flags; map %s%s" % (
        ", ".join(res["starts"]), " to %s" % ", ".join(res.get("to_ids") or []) if res.get("to") else "",
        len(res["things"]), len(res["links"]), n_ok, n_leak,
        ", %d probe" % sum(1 for r in res["links"] if r["status"] == "probe") if any(r["status"] == "probe" for r in res["links"]) else "",
        len(res["flags"]), res.get("map_commit") or "a folder", " (built now)" if res.get("built_now") else "")
    L.append(head)
    if res.get("ask"):
        L.append("asked: %s -> started at the things named by: %s" % (res["ask"], ", ".join(res["words"])))
    if res.get("no_path"):
        L.append("NO PATH: nothing links %s to %s" % (", ".join(res["starts"]), ", ".join(res.get("to_ids") or [])))
    if res.get("memory"):
        L.extend(render_memory(res["memory"], {"redo": res.get("redo")}))
    if res["leak"]:
        lk = res["leak"]
        L.append("LEAK: %s -%s%s-> %s: %s" % (lk["from"], lk["kind"], " " + lk["field"] if lk.get("field") else "",
                                               lk["to"], lk["why"]))
    for f in res["flags"]:
        L.append("FLAG %s: %s%s" % (f.get("kind"), f.get("text"), "" if f.get("still", True) else " (no longer in the code)"))
    mark = {"ok": "ok  ", "leak": "LEAK", "probe": "prb ", "unchecked": "--  ", "skipped": "skip"}
    rows = sorted(res["links"], key=lambda r: (r["status"] == "ok", r["hop"]))   # what is wrong first, then by distance
    body = ["%s %d %s -%s%s-> %s   [%s]" % (mark[r["status"]], r["hop"], r["from"], r["kind"],
                                         " " + r["field"] if r.get("field") else "", r["to"], _short_check(r["check"]))
            for r in rows]
    room = (limit - len(L) - 1) if limit else len(body)
    L.extend(body[:max(room, 0)])
    if len(body) > max(room, 0):
        L.append("... %d more links (--json for all; --depth 1 or --to <thing> for fewer)" % (len(body) - max(room, 0)))
    return "\n".join(L)


def flow_main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="kit.py map flow", description="run water through the map from one point")
    ap.add_argument("point", nargs="?", default=None, help="a thing id, a file, or a route (POST /api/x)")
    ap.add_argument("--ask", default=None, help="a question: start at the things whose names hold its words")
    ap.add_argument("--to", default=None, help="only the path from the point to this thing")
    ap.add_argument("--depth", type=int, default=None, help="hops from the point (default 2; 8 for --to)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-run", action="store_true", help="do not run `run` checks (commands)")
    ap.add_argument("--root", default="."); ap.add_argument("--out", default=None); ap.add_argument("--config", default=None)
    ap.add_argument("--home", default=None)
    ap.add_argument("--memory", action="store_true", help="MAP2: also what memory knows on this walk: patched joints, "
                    "decisions and rules, recurring themes, redone work (from the ledger and the redo log)")
    ap.add_argument("--flows", action="store_true", help="MAP2: the map as flows: the entry points (commands, routes, "
                    "page actions) a point or a question names, each followed through its calls to where it lands")
    a = ap.parse_args(argv)
    if a.flows and (a.ask or a.point):
        root = os.path.abspath(a.root)
        fl = load_flows(root)
        if a.ask:
            es, words = ask_flows(fl, a.ask, n=10)
        else:
            es = [e for e in fl["entries"] if a.point in (e["id"], e["id"].split(":", 1)[-1])] or \
                 [{"id": "fn:" + nid, "kind": "fn", "help": "", "file": n["file"], "line": n["line"], "to": [nid]}
                  for nid, n in fl["nodes"].items() if n["name"] == a.point or nid == a.point][:2]
            words = re.findall(r"[a-z0-9]+", _fold(a.point))
        if not a.ask and (not es or len([e for e in fl["entries"] if e.get("file") == os.path.normpath(a.point)]) > 1):
            listed = file_flows(fl, root, a.point)     # MAP5: a file names its commands, not a flow of its own
            if listed is not None:
                print("\n".join(listed))
                return 0 if listed and not listed[0].startswith("NO FLOW") else 2
        if not es:
            print("NO FLOW: nothing the words name (commands: %s ...)" % ", ".join(
                e["id"] for e in fl["entries"] if e["kind"] == "cli")[:300])
            return 2
        print("\n".join(render_flows(fl, es, words, load_memory(root) if a.memory else None)))
        return 0
    if not a.point and not a.ask:
        print("STOP: a starting point (a thing, a file, a route) or --ask \"<question>\"")
        return 2
    res = flow(a.root, a.point, to=a.to, depth=a.depth or 2, ask=a.ask, out=a.out, config_path=a.config,
               home_dir=a.home, run=not a.no_run, memory=a.memory)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=list))
    else:
        print(render_flow(res, limit=FLOW_SCREEN if a.ask else None))
    if res["unknown"] is not None:
        return 2
    return 1 if res["leak"] else 0


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="kit.py map", description="a map of the project, generated from its code")
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default=None, help="default <root>/.board/map")
    ap.add_argument("--config", default=None, help="a kit config holding `map` (default <root>/.kit/config.json)")
    ap.add_argument("--home", default=None, help="override home directory for browser/CLI/credential discovery")
    ap.add_argument("--check", action="store_true", help="fail when the code changed since the map, or a link check fails")
    ap.add_argument("--check-external", action="store_true", help="run live checks on external services, remotes, CLIs and data sources")
    ap.add_argument("--no-network", action="store_true", help="skip network checks during --check-external")
    ap.add_argument("--write-workflow", action="store_true", help="write concise workflow.md (uncheckable headings only, pointing to the map)")
    ap.add_argument("--memory-dir", default=None, help="memory directory for --write-workflow")
    ap.add_argument("--add-external", default=None, help="JSON object {id, kind, name, refs, check, links?} to add to .board/map-added.json")
    ap.add_argument("--confirm", default=None, help="mark a browser probe thing id as confirmed today (or --date)")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD date for --confirm")
    ap.add_argument("--no-generators", action="store_true")
    ap.add_argument("--steps", type=int, default=0, help="how many of the last N steps' changed files the map covers")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "flow":   # MAP1: `kit.py map flow ...`
        return flow_main(list(argv[1:]))
    a = ap.parse_args(argv)
    if a.add_external:
        try:
            payload = json.loads(a.add_external)
            links = payload.pop("links", None) if isinstance(payload, dict) else None
            add_external_thing(a.root, payload, links=links)
        except (ValueError, OSError) as e:
            print("REFUSED: %s" % e)
            return 1
        print("added %s to %s" % (payload["id"], ADDED_REL))
        return 0
    if a.confirm:
        try:
            confirm_probe(a.root, a.confirm, confirmed_date=a.date)
        except (ValueError, OSError) as e:
            print("REFUSED: %s" % e)
            return 1
        print("confirmed %s (%s)" % (a.confirm, a.date or datetime.date.today().isoformat()))
        return 0
    if a.check_external:
        rep = check_external(a.root, a.out, a.config, home_dir=a.home, network=not a.no_network)
        print("external: %d things (%d/%d runnable pass, %d failed, %d browser probes [%d confirmed]); %d/%d links pass" % (
            rep["total"], rep["passed"], rep["runnable"], rep["failed"],
            rep["probes_total"], rep["probes_confirmed"], rep["links_passed"], rep["links_total"]))
        for r in rep["results"]:
            print("  [%s] %s — %s" % (r["status"], r["id"], r["detail"]))
        return 0 if not rep["errors"] else 1
    if a.write_workflow:
        p, _ = write_workflow_md(a.root, memory_dir=a.memory_dir, home_dir=a.home)
        print("workflow: %s" % p)
        return 0
    if a.steps:
        d, _ = build(a.root, a.out, a.config, run_gens=False, home_dir=a.home)
        root, added = os.path.abspath(a.root), load_added(os.path.abspath(a.root))
        tot_c = tot = 0
        for step, fs in step_files(root, a.steps):
            cov, unc = covers(root, fs, d, added)
            tot_c, tot = tot_c + len(cov), tot + len(cov) + len(unc)
            print("%s: %d of %d on the map%s" % (step, len(cov), len(cov) + len(unc), (" (not: %s)" % ", ".join(unc[:5])) if unc else ""))
        print("last %d steps: %d of %d changed files on the map" % (a.steps, tot_c, tot))
        return 0
    if a.check:
        rc, msg = check(a.root, a.out, a.config, run_gens=not a.no_generators, home_dir=a.home)
        print(msg)
        return rc
    d, out = build(a.root, a.out, a.config, run_gens=not a.no_generators, home_dir=a.home)
    counts = {}
    for f in d["flags"]:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    print("map: %s (%d files, %d areas, %d routes, %d links, flags: %s) in %.1fs; overview %d lines" % (
        out, len(d["files"]), len(d["areas"]), len(d["joins"]), len(d["links"]),
        ", ".join("%d %s" % (v, k) for k, v in sorted(counts.items())) or "none", d["seconds"], d["overview_lines"]))
    print("read first: %s" % os.path.join(out, "overview.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
