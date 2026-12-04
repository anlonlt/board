#!/usr/bin/env python3
"""MAP6: the map is one whole made of domain modules that parts update, anchored by name, rendered on demand.

A module is `.board/map/modules/<domain>.json`, one per stable domain (part-lifecycle, board-store, install-config...),
never one per part. It holds what a reader needs before acting, in meaning, not a command dump:

    {"about": "one line: what this domain is",
     "files": ["globs this domain covers", ...],
     "entries":     [{"ask": "an owner's symptom or request", "read": [anchor, ...], "by": "post id"}],
     "pipes":       [{"from": anchor, "to": anchor, "kind": "installs|reads|writes|calls|proved-by|...", "check": anchor}],
     "traps":       [{"symptom": "...", "cause": "...", "guard": anchor}],
     "known_false": [{"claim": "a claim not to cite", "why": "..."}],
     "things":      [external things the scanner or a browser part confirms (the old map-added shape), optional]}

Every anchor is a name, never a line number:
    file::function    a def, class, Class.method or CONSTANT in Python; a function, const, let or class in JS;
                      a heading or a word in a text file
    file              the file (or folder) is there
    cmd:kit.py sub    the script, and the subcommand it parses
    route:/_api/x     the route's path, written in the server's code (an optional method first: `route:POST /_api/x`)
    test:file::name   a test function (or `test:file` for the whole test file)
    text:file::words  a literal the file holds (for what has no name: a guide's sentence)
    probe:words       what only a browser sees: never resolved, shown as a probe

`resolve` finds each anchor's live file and line when read; `check` fails only when an anchor names something that is no
longer there, never because lines moved; `render` gives the whole map on one screen or so. The rendered view is never
committed: the modules are, and two branches that edit two modules touch two files, so they merge with no conflict.
"""
import ast
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys

MODULES_REL = ".board/map/modules"
SECTIONS = ("entries", "pipes", "traps", "known_false")
DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
SKIP_SEARCH = ("tests/", ".kit/", ".claude/", ".agents/", "docs/", "node_modules/", "vendor/")
CMD_HOMES = ("scripts", "kit/board", "kit", ".")
TEXT_EXT = (".md", ".txt", ".json", ".html", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".csv")


# ── reading the modules ─────────────────────────────────────────────────────────────────────────────────────────────

def modules_dir(root):
    return os.path.join(os.path.abspath(root), MODULES_REL)


def domains(root):
    """The domain names on disk, sorted."""
    d = modules_dir(root)
    if not os.path.isdir(d):
        return []
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))


def load(root, domain):
    """(module dict, error or None) of one domain."""
    p = os.path.join(modules_dir(root), domain + ".json")
    try:
        with open(p, encoding="utf-8") as fh:
            m = json.load(fh)
    except FileNotFoundError:
        return None, "no module `%s` (%s/%s.json)" % (domain, MODULES_REL, domain)
    except (OSError, ValueError) as e:
        return None, "%s/%s.json does not read as JSON (%s)" % (MODULES_REL, domain, e)
    if not isinstance(m, dict):
        return None, "%s/%s.json is not an object" % (MODULES_REL, domain)
    return m, None


def load_all(root):
    """{domain: module} of every module that reads; the broken ones are left to `check`."""
    out = {}
    for name in domains(root):
        m, err = load(root, name)
        if m is not None:
            out[name] = m
    return out


def save(root, domain, module):
    p = os.path.join(modules_dir(root), domain + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(module, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return p


def anchors_of(module):
    """[(where, anchor)] of every anchor a module names; `where` says which line of the module holds it."""
    out = []
    for i, e in enumerate(module.get("entries") or []):
        for a in (e.get("read") or []) if isinstance(e, dict) else []:
            out.append(("entries[%d] %s" % (i, _short(e.get("ask"))), a))
    for i, p in enumerate(module.get("pipes") or []):
        if isinstance(p, dict):
            for k in ("from", "to", "check"):
                if p.get(k):
                    out.append(("pipes[%d].%s" % (i, k), p[k]))
    for i, t in enumerate(module.get("traps") or []):
        if isinstance(t, dict) and t.get("guard"):
            out.append(("traps[%d].guard %s" % (i, _short(t.get("symptom"))), t["guard"]))
    return out


def _short(s, n=48):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


# ── resolving one anchor by name ────────────────────────────────────────────────────────────────────────────────────

class Resolver:
    """Resolves anchors against the files as they are now. Files are read once per resolver."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self._text, self._ast, self._files = {}, {}, None

    # files ---------------------------------------------------------------------------------------------------------
    def files(self):
        if self._files is None:
            try:
                r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=self.root, capture_output=True,
                                   text=True, timeout=30)
                fs = r.stdout.splitlines() if r.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                fs = None
            if fs is None:
                fs = []
                for d, dirs, names in os.walk(self.root):
                    dirs[:] = [x for x in dirs if x not in (".git", "node_modules")]
                    fs.extend(os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/") for n in names)
            self._files = sorted(f for f in set(fs) if os.path.isfile(os.path.join(self.root, f)))
        return self._files

    def text(self, rel):
        if rel not in self._text:
            try:
                with open(os.path.join(self.root, rel), encoding="utf-8", errors="replace") as fh:
                    self._text[rel] = fh.read()
            except OSError:
                self._text[rel] = None
        return self._text[rel]

    def tree(self, rel):
        if rel not in self._ast:
            src = self.text(rel)
            try:
                self._ast[rel] = ast.parse(src) if src is not None else None
            except SyntaxError:
                self._ast[rel] = None
        return self._ast[rel]

    def _exists(self, rel):
        return bool(rel) and os.path.exists(os.path.join(self.root, rel))

    # names inside a file -------------------------------------------------------------------------------------------
    def _py_name(self, rel, name):
        tree = self.tree(rel)
        if tree is None:
            return None
        parts = name.split(".")
        body = tree.body
        line = None
        for i, part in enumerate(parts):
            hit = None
            for n in body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == part:
                    hit = n
                elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                    targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                    if any(isinstance(t, ast.Name) and t.id == part for t in targets):
                        hit = n
                if hit is not None:
                    break
            if hit is None and i == 0 and len(parts) == 1:
                hit = self._py_nested(tree, part)     # a function defined inside another (a local helper) still names
            if hit is None:
                return None
            line = hit.lineno
            body = getattr(hit, "body", [])
        return line

    @staticmethod
    def _py_nested(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name:
                return n
        return None

    def _js_name(self, rel, name):
        src = self.text(rel)
        if src is None:
            return None
        n = re.escape(name.split(".")[-1])
        pat = re.compile(r"(?:\bfunction\s*\*?\s*%s\s*\(|\b(?:const|let|var|class)\s+%s\b|^\s*(?:async\s+)?%s\s*\([^)]*\)\s*\{|"
                         r"\b%s\s*[:=]\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>|\w+\s*=>))" % (n, n, n, n), re.M)
        m = pat.search(src)
        return src.count("\n", 0, m.start()) + 1 if m else None

    def _text_name(self, rel, name):
        src = self.text(rel)
        if src is None:
            return None
        m = re.search(r"^#{1,6} .*%s" % re.escape(name), src, re.M | re.I) or re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), src)
        return src.count("\n", 0, m.start()) + 1 if m else None

    def name_in(self, rel, name):
        """The line where `name` is defined in `rel`, or None."""
        ext = os.path.splitext(rel)[1].lower()
        if ext == ".py":
            return self._py_name(rel, name)
        if ext in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".mts"):
            return self._js_name(rel, name)
        if ext in (".html", ".htm"):
            return self._js_name(rel, name) or self._text_name(rel, name)
        return self._text_name(rel, name)

    def literal_in(self, rel, words):
        src = self.text(rel)
        if src is None or not words:
            return None
        i = src.find(words)
        return src.count("\n", 0, i) + 1 if i >= 0 else None

    # scripts, subcommands and routes -------------------------------------------------------------------------------
    def script(self, name):
        if "/" in name:
            return name if self._exists(name) else None
        for home in CMD_HOMES:
            rel = os.path.normpath(os.path.join(home, name)).replace(os.sep, "/")
            if self._exists(rel):
                return rel
        hits = [f for f in self.files() if os.path.basename(f) == name and not f.startswith(SKIP_SEARCH)]
        return hits[0] if hits else None

    def sub_in(self, rel, sub):
        src = self.text(rel)
        if src is None:
            return None
        q = re.escape(sub)
        for pat in (r"add_parser\(\s*[\"']%s[\"']" % q, r"(?:==|in\s*\(|\[)\s*[\"']%s[\"']" % q, r"[\"']%s[\"']" % q):
            m = re.search(pat, src)
            if m:
                return src.count("\n", 0, m.start()) + 1
        return None

    def route(self, spec):
        parts = spec.split(None, 1)
        method, path = (parts[0].upper(), parts[1].strip()) if len(parts) == 2 else (None, spec.strip())
        if not path.startswith("/"):
            return None, "a route is a path that starts with /"
        pat = re.compile(r"[\"'`]%s(?:[\"'`/?]|$)" % re.escape(path.rstrip("/")))
        cands = [f for f in self.files() if f.endswith((".py", ".js", ".mjs", ".ts", ".html")) and not f.startswith(SKIP_SEARCH)]
        best = None
        for f in cands:
            src = self.text(f) or ""
            m = pat.search(src)
            if not m:
                continue
            server = bool(re.search(r"def do_(GET|POST|PUT|DELETE)|\.(get|post|route)\(|export (async )?function (GET|POST)", src))
            hit = (0 if server else 1, f, src.count("\n", 0, m.start()) + 1)
            if best is None or hit < best:
                best = hit
        if best is None:
            return None, "no code writes the route %s" % path
        return (best[1], best[2]), None

    # one anchor ------------------------------------------------------------------------------------------------------
    def resolve(self, anchor):
        """{"anchor", "kind", "file", "line", "ok", "why"}: where the anchor is now, or why it is not."""
        a = str(anchor or "").strip()
        r = {"anchor": a, "kind": None, "file": None, "line": None, "ok": False, "why": None}
        if not a:
            r["why"] = "an empty anchor"
            return r
        if re.search(r":\d+$", a) or re.search(r"(?<!:):\d+(?::|$)", a.split("::")[0]):
            r["why"] = "an anchor is a name, never a line number"
            return r
        kind, rest = "file", a
        m = re.match(r"^(cmd|route|test|text|probe|file):(?!:)\s*(.*)$", a)
        if m:
            kind, rest = m.group(1), m.group(2).strip()
        r["kind"] = kind
        if kind == "probe":
            r.update(ok=True, why="probe: only a browser sees it")
            return r
        if kind == "cmd":
            words = rest.split()
            if not words:
                r["why"] = "cmd: names a script"
                return r
            rel = self.script(words[0])
            if rel is None:
                r["why"] = "no script %s" % words[0]
                return r
            r["file"], r["line"] = rel, 1
            for w in words[1:]:
                if w.startswith("-"):
                    ln = self.literal_in(rel, w)
                else:
                    ln = self.sub_in(rel, w)
                if ln is None:
                    r["why"] = "%s has no subcommand or option `%s`" % (rel, w)
                    return r
                r["line"] = ln
            r["ok"] = True
            return r
        if kind == "route":
            hit, why = self.route(rest)
            if hit is None:
                r["why"] = why
                return r
            r["file"], r["line"], r["ok"] = hit[0], hit[1], True
            return r
        rel, _, name = rest.partition("::")
        rel = rel.strip()
        while rel.startswith("./"):
            rel = rel[2:]
        name = name.strip()
        if not rel:
            r["why"] = "no file named"
            return r
        if not self._exists(rel):
            r["why"] = "%s is not there" % rel
            return r
        r["file"], r["line"] = rel, 1
        if kind == "text":
            if not name:
                r["why"] = "text: needs the words after ::"
                return r
            ln = self.literal_in(rel, name)
            if ln is None:
                r["why"] = "%s no longer holds `%s`" % (rel, _short(name, 60))
                return r
            r["line"], r["ok"] = ln, True
            return r
        if kind == "test" and not os.path.basename(rel).startswith("test") and "/test" not in rel:
            r["why"] = "test: names a test file (%s is not one)" % rel
            return r
        if name:
            if os.path.isdir(os.path.join(self.root, rel)):
                r["why"] = "%s is a folder: a name in it needs a file" % rel
                return r
            ln = self.name_in(rel, name)
            if ln is None:
                r["why"] = "%s no longer defines `%s`" % (rel, name)
                return r
            r["line"] = ln
        r["ok"] = True
        return r


def resolve(root, anchor, res=None):
    return (res or Resolver(root)).resolve(anchor)


# ── checking a module ───────────────────────────────────────────────────────────────────────────────────────────────

def shape_errors(name, m):
    """What makes a module not a module (its sections, their fields); [] when it reads."""
    errs = []
    if not DOMAIN_RE.match(name):
        errs.append("`%s` is not a domain name (lowercase words joined by -)" % name)
    if not str(m.get("about") or "").strip():
        errs.append("%s: no `about` line" % name)
    for sec in SECTIONS:
        v = m.get(sec, [])
        if not isinstance(v, list):
            errs.append("%s: `%s` is not a list" % (name, sec))
    need = {"entries": ("ask", "read"), "pipes": ("from", "to", "kind"), "traps": ("symptom", "cause", "guard"),
            "known_false": ("claim", "why")}
    for sec, keys in need.items():
        for i, e in enumerate(m.get(sec) or [] if isinstance(m.get(sec), list) else []):
            if not isinstance(e, dict):
                errs.append("%s: %s[%d] is not an object" % (name, sec, i))
                continue
            miss = [k for k in keys if not e.get(k)]
            if miss:
                errs.append("%s: %s[%d] has no %s" % (name, sec, i, ", ".join(miss)))
            if sec == "entries" and e.get("read") is not None and not isinstance(e.get("read"), list):
                errs.append("%s: entries[%d].read is not a list of anchors" % (name, i))
    if not (m.get("entries") or []):
        errs.append("%s: no entry (a module says at least what to read for one request)" % name)
    return errs


def check(root, only=None, res=None):
    """(failures, counts): every anchor of the named modules (all when `only` is None) resolved now. A failure is a
    module that does not read, a section out of shape, or an anchor naming what is no longer there. Lines that moved are
    never a failure: the anchor is resolved again where it is."""
    res = res or Resolver(root)
    names = domains(root) if only is None else list(only)
    fails, counts = [], {"modules": 0, "anchors": 0, "resolved": 0}
    for name in names:
        m, err = load(root, name)
        if err:
            fails.append(err)
            continue
        counts["modules"] += 1
        fails.extend(shape_errors(name, m))
        for where, a in anchors_of(m):
            counts["anchors"] += 1
            r = res.resolve(a)
            if r["ok"]:
                counts["resolved"] += 1
            else:
                fails.append("%s: %s `%s`: %s" % (name, where, a, r["why"]))
    return fails, counts


# ── which modules a change touches ──────────────────────────────────────────────────────────────────────────────────

def anchor_file(anchor, res):
    r = res.resolve(anchor)
    if r["file"]:
        return r["file"]
    a = str(anchor or "")
    m = re.match(r"^(?:test|text|file):(.*)$", a)
    body = m.group(1) if m else ("" if re.match(r"^(cmd|route|probe):", a) else a)
    return body.split("::")[0].strip() or None


def touched(root, changed, res=None):
    """The domains a set of changed paths touches: a module file that changed (or was deleted), or a module whose
    anchors or `files` name a changed path. Sorted."""
    res = res or Resolver(root)
    changed = {str(p).replace(os.sep, "/") for p in changed or [] if p}
    out = set()
    for p in changed:
        if p.startswith(MODULES_REL + "/") and p.endswith(".json"):
            out.add(os.path.basename(p)[:-5])
    for name, m in load_all(root).items():
        if name in out:
            continue
        named = {anchor_file(a, res) for _, a in anchors_of(m)} - {None}
        globs = [g for g in (m.get("files") or []) if isinstance(g, str)]
        if changed & named or any(fnmatch.fnmatch(p, g) or p == g for p in changed for g in globs):
            out.add(name)
    return sorted(out)


def covered(root, path, mods=None, res=None):
    """True when a module names `path`: in its `files` (a path or a glob) or as an anchor's file."""
    res = res or Resolver(root)
    for m in (mods if mods is not None else load_all(root)).values():
        if any(path == g or fnmatch.fnmatch(path, g) for g in (m.get("files") or []) if isinstance(g, str)):
            return True
        if any(anchor_file(a, res) == path for _, a in anchors_of(m)):
            return True
        if any(path in (t.get("files") or []) for t in m.get("things") or [] if isinstance(t, dict)):
            return True
    return False


# ── the whole map, rendered on demand ───────────────────────────────────────────────────────────────────────────────

def _at(r):
    if not r["ok"]:
        return "MISSING (%s)" % r["why"]
    if r["kind"] == "probe":
        return "probe"
    return "%s:%s" % (r["file"], r["line"])


def render(root, only=None, res=None, width=200):
    """The map as text: every module (or the named ones), each anchor with its live file and line. Never written to
    the repository: read it, act, and update the module you changed."""
    res = res or Resolver(root)
    names = domains(root) if not only else list(only)
    L = []
    total = {"anchors": 0, "missing": 0}

    def a(anchor):
        r = res.resolve(anchor)
        total["anchors"] += 1
        if not r["ok"]:
            total["missing"] += 1
        if r["kind"] == "probe":
            return anchor
        if not r["ok"]:
            return "%s [%s]" % (anchor, _at(r))
        body = re.sub(r"^(file|test|text):", "", str(anchor))
        if body.split("::")[0].strip() == r["file"]:     # the file is in the anchor: only its line is new
            return anchor if r["line"] == 1 and "::" not in body else "%s @%s" % (anchor, r["line"])
        return "%s @%s" % (anchor, _at(r))

    for name in names:
        m, err = load(root, name)
        if err:
            L.append("## %s: %s" % (name, err))
            continue
        L.append("## %s: %s" % (name, m.get("about") or ""))
        for e in m.get("entries") or []:
            L.append("- %s -> %s" % (_short(e.get("ask"), 110), ", ".join(a(x) for x in e.get("read") or [])))
        for p in m.get("pipes") or []:
            L.append("  pipe %s -%s-> %s%s" % (a(p.get("from")), p.get("kind"), a(p.get("to")),
                                               "" if not p.get("check") or p.get("check") in (p.get("from"), p.get("to"))
                                               else " [check %s]" % a(p["check"])))
        for t in m.get("traps") or []:
            L.append("  TRAP %s <- %s; guard %s" % (_short(t.get("symptom"), 80), _short(t.get("cause"), 80), a(t.get("guard"))))
        for k in m.get("known_false") or []:
            L.append("  FALSE \"%s\": %s" % (_short(k.get("claim"), 90), _short(k.get("why"), 90)))
    head = "map: %d modules, %d anchors resolved now%s (names, never line numbers: lines are read live)" % (
        len(names), total["anchors"] - total["missing"],
        ", %d MISSING" % total["missing"] if total["missing"] else "")
    return "\n".join([head] + [ln if len(ln) <= width * 2 else ln[:width * 2 - 1] + "…" for ln in L])


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="map_modules.py", description=__doc__.split("\n")[0])
    ap.add_argument("domains", nargs="*")
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        fails, c = check(a.root, a.domains or None)
        for f in fails:
            print("FAIL " + f)
        print("modules: %d checked, %d of %d anchors resolve" % (c["modules"], c["resolved"], c["anchors"]))
        return 1 if fails else 0
    print(render(a.root, a.domains or None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
