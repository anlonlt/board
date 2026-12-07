"""kitcore._map_code: TypeScript/Next.js/Zod and Python code readers for consumer project scans (P3.3)."""
from kitcore import common

import ast
import datetime
import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import time

# signal: `kit.py map <domain>` renders any domain whole on demand; the overview stops at 60 lines so its first read
# fits one screen
MAX_OVERVIEW = 60          # lines: one screen
# measured: 2026-12-04, 15 of 333 code files here are longer than 1500 lines (git ls-files *.py *.js *.html; p90 589):
# those are read in parts
BIG_FILE = 1500            # lines: a file too big to read whole
# measured: 2026-12-04, tracked files past 400,000 bytes here: the minified pdf.worker (1.09 MB) and scripts/kit.py
# (854 KB) (git ls-files): the one hand-written file past it is kit.py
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
    r = common.git(*args, cwd=root, timeout=30)
    return r.stdout if r.returncode == 0 else None


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _read_bytes(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def _file_sha(root, p):
    return hashlib.sha1(_read_bytes(os.path.join(root, p))).hexdigest()[:16]


def load_added_from(d):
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


def load_added(root):
    p = os.path.join(root, ".board", "map-added.json")
    if not os.path.isfile(p):
        return {"things": [], "links": []}
    try:
        with open(p, encoding="utf-8") as fh:
            return load_added_from(json.load(fh))
    except (OSError, ValueError) as e:
        return {"things": [], "links": [], "error": str(e)}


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
# measured: 2026-12-04, this repo's largest tracked file is 1.2 MB, p99 854 KB (692 files, git ls-files): a data file
# past 20 MiB is counted, never opened whole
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


