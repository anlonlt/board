"""kitcore.callgraph: the carte's static call graph, which functions a test file can reach (CT1).

The owner, 2026-12-10: "And carte couldn't have been able to do this ? Or find index ?" A suite's trace says what it ran
and stays the truth for the runner's selection; a suite with no trace yet is picked by this graph from the functions a
change touches, never by reading the suite's text for names. A node is one function (any depth, by its name), one class,
or a module's top level (""); an edge is a name the node's code uses: a def of its own file, an imported name, a module's
attribute, a file it names in a string (a script run or loaded by path), and an attribute of an unknown object (`x.f`)
taken as any `f` of the modules that file reaches. It over-reaches rather than misses, and a name built at run time
(`getattr(m, "cmd_" + w)`) is not seen: the suite's first trace covers it.
"""
import ast
import io
import os
import re
import subprocess
import unittest

# an attribute of an unknown object that every str, dict, list, file, process or test case has is no edge
# (`x.get(...)` is a dict's far more often than one of the kit's own `get`s)
COMMON = set().union(*(dir(t) for t in (str, bytes, dict, list, set, tuple, int, io.TextIOWrapper, subprocess.Popen,
                                        subprocess.CompletedProcess, unittest.TestCase, re.Pattern, re.Match)))

# what the graph reads: the kit's code and its tests (an installed .kit/ copy is the same code, read as kit/)
DIRS = ("kit", "scripts", "tests")
SKIP = ("scripts/archive/", "kit/vendor/", "tests/fixtures/")


def _files(root):
    out = []
    for f in sorted(os.listdir(root)):
        if f.endswith(".py") and os.path.isfile(os.path.join(root, f)):
            out.append(f)
    for d in DIRS:
        for base, dirs, names in os.walk(os.path.join(root, d)):
            dirs[:] = sorted(x for x in dirs if not x.startswith("."))
            rel = os.path.relpath(base, root).replace(os.sep, "/")
            for n in sorted(names):
                p = rel + "/" + n
                if n.endswith(".py") and "__pycache__" not in p and not p.startswith(SKIP):
                    out.append(p)
    return out


def repo_path(p, known):
    """A path as a suite names it (`.kit/kit.py`, `kit/kitcore/x.py`, `scripts/kit.py`) to the repo file it runs, or None."""
    p = p.replace(os.sep, "/").lstrip("./") if not p.startswith(".kit/") else p
    if p in known:
        return p
    if p.startswith(".kit/"):
        rest = p[len(".kit/"):]
        for c in (("scripts/kit.py",) if rest == "kit.py" else ("kit/board/" + rest, "kit/" + rest)):
            if c in known:
                return c
    return None


def _modnames(path):
    """The names a file is imported by: kit/kitcore/x.py is kitcore.x, any other x.py is x (its folder is on sys.path)."""
    stem = os.path.splitext(os.path.basename(path))[0]
    if path.startswith("kit/kitcore/"):
        return ["kitcore" if stem == "__init__" else "kitcore." + stem]
    if stem == "__init__":
        return []
    return [stem] + (["tests." + stem] if path.startswith("tests/") else [])


class Graph:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.files = _files(self.root)
        self.known = set(self.files)
        self.mods = {}                                   # module name -> [files]
        self.base = {}                                   # file basename -> [files]
        for f in self.files:
            for m in _modnames(f):
                self.mods.setdefault(m, []).append(f)
            self.base.setdefault(os.path.basename(f), []).append(f)
        self.defs = {}                                   # file -> {node names}
        self.edges = {}                                  # (file, node) -> {(file, node)}
        self.loads = {}                                  # file -> {files it imports or names}
        self.attr = {}                                   # (file, node) -> {attribute names of unknown objects}
        self.parsed = set()
        for f in self.files:
            self._parse(f)
        self._reach_mods = {}

    # ------------------------------------------------------------ reading
    def _parse(self, f):
        try:
            with open(os.path.join(self.root, f), encoding="utf-8", errors="replace") as fh:
                tree = ast.parse(fh.read())
        except (OSError, SyntaxError, ValueError):
            return
        self.parsed.add(f)
        names = {""}
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(n.name)
        self.defs[f] = names
        alias = {}                                       # local name -> ("mod", [files]) | ("def", [(file, name)])
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    fs = self.mods.get(a.name) or []
                    if a.asname and fs:
                        alias[a.asname] = ("mod", fs)
                    elif not a.asname:
                        top = a.name.split(".")[0]
                        alias.setdefault(top, ("mod", self.mods.get(top) or []))
                        if fs:
                            alias["%s" % a.name] = ("mod", fs)
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                for a in n.names:
                    sub = self.mods.get(n.module + "." + a.name)
                    if sub:
                        alias[a.asname or a.name] = ("mod", sub)
                    else:
                        alias[a.asname or a.name] = ("def", [(g, a.name) for g in self.mods.get(n.module) or []])
        self.loads[f] = set()
        self._walk(f, tree, "", alias)

    def _strings_to_files(self, s):
        if ".py" not in s or len(s) > 300:
            return []
        out = []
        for word in s.replace("\\", "/").split():
            word = word.strip("'\"(),;:")
            if not word.endswith(".py"):
                continue
            p = repo_path(word, self.known)
            if p:
                out.append(p)
            else:
                out += self.base.get(os.path.basename(word), [])
        return out

    def _walk(self, f, node, me, alias):
        """Edges of node `me` from the statements under `node`; a def or class under it is its own node (and an edge)."""
        key = (f, me)
        edges = self.edges.setdefault(key, set())
        attrs = self.attr.setdefault(key, set())
        todo = list(ast.iter_child_nodes(node))
        while todo:
            n = todo.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for d in n.decorator_list + (n.bases if isinstance(n, ast.ClassDef) else []):
                    todo.append(d)
                if me:                                   # a class's methods, a function's inner defs: reached with it
                    edges.add((f, n.name))
                self._walk(f, n, n.name, alias)
                continue
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    full = (n.module + "." + a.name) if isinstance(n, ast.ImportFrom) and n.module else a.name
                    for g in self.mods.get(full) or self.mods.get(getattr(n, "module", None) or "") or []:
                        edges.add((g, ""))
                        self.loads[f].add(g)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                self._name(f, n.id, alias, edges)
            elif isinstance(n, ast.Attribute):
                chain, b = [n.attr], n.value
                while isinstance(b, ast.Attribute):
                    chain.append(b.attr)
                    b = b.value
                chain.reverse()
                if isinstance(b, ast.Name):
                    got = self._dotted(f, b.id, chain, alias, edges)
                    if not got and n.attr not in COMMON:
                        attrs.add(n.attr)
                    todo.append(b)
                    continue
                if n.attr not in COMMON:
                    attrs.add(n.attr)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                for g in self._strings_to_files(n.value):
                    edges.add((g, ""))
                    self.loads[f].add(g)
            todo.extend(ast.iter_child_nodes(n))

    def _name(self, f, name, alias, edges):
        if name in self.defs.get(f, ()):
            edges.add((f, name))
        a = alias.get(name)
        if a and a[0] == "mod":
            edges.update((g, "") for g in a[1])
        elif a:
            edges.update(a[1])

    def _dotted(self, f, base, chain, alias, edges):
        """`base.a.b`: a module's name (or a submodule's), True when resolved."""
        if base in ("self", "cls"):
            edges.update((f, c) for c in chain[:1])
            return True
        a = alias.get(base)
        if not a or a[0] != "mod":
            return False
        if not a[1]:                                     # a module that is not the kit's (os, json): nothing of ours
            return True
        mods, i = a[1], 0
        while i < len(chain):
            nxt = [g for m in mods for g in self.mods.get(_modnames(m)[0] + "." + chain[i], [])] if mods else []
            if not nxt:
                break
            mods, i = nxt, i + 1
        for g in mods:
            edges.add((g, ""))
            self.loads.setdefault(f, set()).add(g)
            if i < len(chain):
                edges.add((g, chain[i]))
        return bool(mods)

    # ------------------------------------------------------------ reaching
    def modules_reached(self, f):
        """The files a file loads, transitively (imports and files it names)."""
        if f not in self._reach_mods:
            seen, todo = {f}, [f]
            while todo:
                for g in self.loads.get(todo.pop(), ()):
                    if g not in seen:
                        seen.add(g)
                        todo.append(g)
            self._reach_mods[f] = seen
        return self._reach_mods[f]

    def reach(self, f):
        """{(file, node)} a test file can run: every node of it, then each edge, an unknown object's attribute taken as
        any def of that name in the files it loads."""
        mods = self.modules_reached(f)
        by_name = {}
        for g in mods:
            for n in self.defs.get(g, ()):
                if n:
                    by_name.setdefault(n, []).append((g, n))
        seen = {(f, n) for n in self.defs.get(f, ())}
        todo = list(seen)
        while todo:
            k = todo.pop()
            nxt = set(self.edges.get(k, ()))
            for at in self.attr.get(k, ()):
                nxt.update(by_name.get(at, ()))
            for x in nxt:
                if x not in seen and x[0] in self.defs:
                    seen.add(x)
                    todo.append(x)
        return seen

    def reads(self, f):
        """True when the graph could read this test file (a Python file it parsed)."""
        return f in self.parsed

    def hit(self, suite, changed, fns=None):
        """Why `suite` runs for a change ('' : it reaches none of it): `changed` the Python files changed (repo paths, an
        installed .kit/ copy taken as its kit/ file), `fns` {file: changed function names ('' : the top level)}; a file
        with no function list counts whole."""
        fns = fns or {}
        got = self.reach(suite)
        files = {}
        for c in changed:
            p = repo_path(c, self.known)
            if p:
                files.setdefault(p, set()).update(fns.get(c) if c in fns else {None})
        reached = {}
        for g, n in got:
            reached.setdefault(g, set()).add(n)
        for p in sorted(files):
            if p == suite:
                return "changed: " + p
            if p not in reached:
                continue
            want = files[p]
            if None in want or "" in want:
                return "reaches " + p
            both = sorted(want & reached[p])
            if both:
                return "reaches %s %s()" % (p, both[0])
        return ""


_GRAPHS = {}


def graph(root):
    """One graph per root and process (the runner asks it once per suite)."""
    r = os.path.abspath(root)
    if r not in _GRAPHS:
        _GRAPHS[r] = Graph(r)
    return _GRAPHS[r]
