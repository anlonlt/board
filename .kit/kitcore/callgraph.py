"""kitcore.callgraph: the carte's static call graph, which functions a test file can reach (CT1).

The owner, 2026-12-10: "And carte couldn't have been able to do this ? Or find index ?" A suite's trace says what it ran
and stays the truth for the runner's selection; a suite with no trace yet is picked by this graph from the functions a
change touches, never by reading the suite's text for names. A node is one function (any depth, by its name), one class,
or a module's top level (""); an edge is a name the node's code uses: a def of its own file, an imported name, a module's
attribute, a file it names in a string (a script run or loaded by path), and an attribute of an unknown object (`x.f`)
taken as any `f` of the modules that file reaches. It over-reaches rather than misses, and a name built at run time
(`getattr(m, "cmd_" + w)`) is not seen: the suite's first trace covers it. Each file's facts are kept in the find
index's store (kitcore.suite_store) by its contents, parsed again only when they changed.
"""
import ast
import hashlib
import io
import os
import re
import subprocess
import unittest

# what the graph reads: the kit's code and its tests (an installed .kit/ copy is the same code, read as kit/)
DIRS = ("kit", "scripts", "tests")
SKIP = ("scripts/archive/", "kit/vendor/", "tests/fixtures/")
# an attribute of an unknown object that every str, dict, list, file, process or test case has is no edge
# (`x.get(...)` is a dict's far more often than one of the kit's own `get`s)
COMMON = set().union(*(dir(t) for t in (str, bytes, dict, list, set, tuple, int, io.TextIOWrapper, subprocess.Popen,
                                        subprocess.CompletedProcess, unittest.TestCase, re.Pattern, re.Match)))
FACTS = "5"                        # the facts' shape: a stored row of another shape is read again
MAIN = "__main__"                  # the node of a file's `if __name__ == "__main__":` block
# a command line's dispatch: `if a.cmd == "redo":` runs its branch only for a suite that passes "redo" (kit.py has 90
# such branches: without this, every suite that runs kit.py reached every command, 119 of 119 untraced ones on a
# one-function change, 2026-12-11)
DISPATCH = ("cmd", "action", "command", "sub", "subcommand")
WORD = re.compile(r"^[A-Za-z][\w.:-]{0,40}$")


def _files(root):
    out = [f for f in sorted(os.listdir(root)) if f.endswith(".py") and os.path.isfile(os.path.join(root, f))]
    for d in DIRS:
        for base, dirs, names in os.walk(os.path.join(root, d)):
            dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x != "__pycache__")
            rel = os.path.relpath(base, root).replace(os.sep, "/")
            out += [rel + "/" + n for n in sorted(names) if n.endswith(".py") and not (rel + "/").startswith(SKIP)]
    return out


def repo_path(p, known):
    """A path as a suite or a trace names it (`.kit/kit.py`, `kit/kitcore/x.py`) to the repo file it is, or None."""
    p = p.replace(os.sep, "/")
    while p.startswith("./"):
        p = p[2:]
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


def _main_block(st):
    """True for `if __name__ == "__main__":`."""
    c = getattr(st, "test", None)
    return isinstance(st, ast.If) and isinstance(c, ast.Compare) and isinstance(c.left, ast.Name) and \
        c.left.id == "__name__" and any(isinstance(x, ast.Constant) and x.value == "__main__" for x in c.comparators)


def _guard(test):
    """The words a dispatch branch runs for (`a.cmd == "x"`, `a.cmd in ("x", "y")`), or None for any other test."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.left, ast.Attribute)
            and test.left.attr in DISPATCH):
        return None
    c = test.comparators[0]
    if isinstance(test.ops[0], ast.Eq) and isinstance(c, ast.Constant) and isinstance(c.value, str):
        return [c.value]
    if isinstance(test.ops[0], ast.In) and isinstance(c, (ast.Tuple, ast.List, ast.Set)) and c.elts and \
            all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in c.elts):
        return [e.value for e in c.elts]
    return None


def facts(text):
    """What one file says, before any name is resolved: {"defs", "imports", "froms", "nodes": {node: {use, dot, str,
    imp, att, sub}}}; None when it does not parse. Besides the functions and classes, a top-level constant is its own
    node ("=NAME": a path in it is loaded only by the code that uses it) and so is the `__main__` block (run only when
    the file is run as a script)."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    out = {"v": FACTS, "defs": [""], "imports": [], "froms": [], "nodes": {}, "words": []}

    def node(me):
        return out["nodes"].setdefault(me, {"use": [], "dot": [], "str": [], "imp": [], "att": [], "sub": []})

    def visit(start, me):
        here = node(me)
        stack = list(start)
        while stack:
            x = stack.pop()
            if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out["defs"].append(x.name)
                stack.extend(x.decorator_list + (x.bases if isinstance(x, ast.ClassDef) else []))
                if me and me != MAIN and not me.startswith("="):   # a class's methods, a function's inner defs
                    here["sub"].append(x.name)
                visit(list(ast.iter_child_nodes(x)), x.name)
                continue
            # RED-SCOPE (2026-12-12): a docstring or a bare string is prose: its words pass no command and the files it
            # names are not run (the word "resume" in a docstring opened kit.py's resume branch for the suite)
            if isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant):
                continue
            words = _guard(x.test) if isinstance(x, ast.If) else None
            if words:                                    # its own node, reached only by a suite that passes a word
                g = "?%s@%d" % (words[0], x.lineno)
                out["defs"].append(g)
                here["sub"].append(g)
                node(g)["guard"] = words
                visit(x.body, g)
                stack.extend(x.orelse)
                continue
            if isinstance(x, ast.Import):
                for a in x.names:
                    out["imports"].append([a.name, a.asname])
                    here["imp"].append(a.name)
            elif isinstance(x, ast.ImportFrom) and x.module and not x.level:
                for a in x.names:
                    out["froms"].append([x.module, a.name, a.asname])
                    here["imp"] += [x.module + "." + a.name, x.module]
            elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load):
                here["use"].append(x.id)
            elif isinstance(x, ast.Attribute):
                chain, b = [x.attr], x.value
                while isinstance(b, ast.Attribute):
                    chain.append(b.attr)
                    b = b.value
                if isinstance(b, ast.Name):
                    here["dot"].append([b.id] + chain[::-1])
                    here["use"].append(b.id)
                    continue
                if x.attr not in COMMON:
                    here["att"].append(x.attr)
            elif isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value) < 300:
                out["words"] += [w for w in x.value.split() if WORD.match(w)]
            if isinstance(x, ast.Constant) and isinstance(x.value, str) and ".py" in x.value and len(x.value) < 300:
                here["str"] += [w.strip("'\"(),;:") for w in x.value.replace("\\", "/").split()
                                if w.strip("'\"(),;:").endswith(".py")]
            stack.extend(ast.iter_child_nodes(x))

    top = []
    for st in tree.body:
        names = [t.id for t in (st.targets if isinstance(st, ast.Assign) else [getattr(st, "target", None)])
                 if isinstance(t, ast.Name)] if isinstance(st, (ast.Assign, ast.AnnAssign)) and st.value is not None else []
        if names:
            for n in names:
                out["defs"].append("=" + n)
                if n != names[0]:                        # `a = b = ...`: a is b
                    node("=" + n)["sub"].append("=" + names[0])
            visit([st.value], "=" + names[0])
        elif _main_block(st):
            out["defs"].append(MAIN)
            visit(st.body + st.orelse, MAIN)
        else:
            top.append(st)
    visit(top, "")
    for v in out["nodes"].values():
        for k in v:
            v[k] = sorted({tuple(d) for d in v[k]}) if k == "dot" else sorted(set(map(str, v[k])))
    out["defs"] = sorted(set(out["defs"]))
    out["words"] = sorted(set(out["words"]))
    return out


class Graph:
    def __init__(self, root, store=True):
        from kitcore import suite_store
        self.root = os.path.abspath(root)
        self.files = _files(self.root)
        self.known = set(self.files)
        self.mods, self.base = {}, {}                    # module name -> [files]; basename -> [files]
        for f in self.files:
            for m in _modnames(f):
                self.mods.setdefault(m, []).append(f)
            self.base.setdefault(os.path.basename(f), []).append(f)
        sp = suite_store.path(self.root) if store else ""
        kept = suite_store.graph_facts(sp) if sp else {}
        self.facts, new, self.read = {}, [], 0
        for f in self.files:
            try:
                with open(os.path.join(self.root, f), "rb") as fh:
                    raw = fh.read()
            except OSError:
                continue
            key = (f, hashlib.blake2b(raw, digest_size=16).hexdigest())
            d = kept.get(key)
            if not d or d.get("v") != FACTS:
                d = facts(raw.decode("utf-8", "replace"))
                self.read += 1
                if d is not None:
                    new.append(key + (d,))
            if d is not None:
                self.facts[f] = d
        self.store_error = suite_store.put_graph_facts(sp, new) if sp and new else ""
        self.defs = {f: set(d["defs"]) for f, d in self.facts.items()}
        self.edges, self.attr, self.loads, self.guard = {}, {}, {}, {}
        for f, d in self.facts.items():
            self._resolve(f, d)
        self._reach_mods = {}

    def _alias(self, d):
        alias = {}                                       # local name -> ("mod", [files]) | ("def", [(file, name)])
        for name, asname in d["imports"]:
            if asname:
                alias[asname] = ("mod", self.mods.get(name) or [])
            else:
                top = name.split(".")[0]
                alias.setdefault(top, ("mod", self.mods.get(top) or []))
        for module, name, asname in d["froms"]:
            sub = self.mods.get(module + "." + name)
            alias[asname or name] = ("mod", sub) if sub else ("def", [(g, name) for g in self.mods.get(module) or []])
        return alias

    def _resolve(self, f, d):
        alias = self._alias(d)
        loads = self.loads.setdefault(f, set())
        for me, n in d["nodes"].items():
            if n.get("guard"):
                self.guard[(f, me)] = set(n["guard"])
            edges = self.edges.setdefault((f, me), set())
            attrs = self.attr.setdefault((f, me), set(n["att"]))
            edges.update((f, c) for c in n["sub"])
            for m in n["imp"]:
                for g in self.mods.get(m) or []:
                    edges.add((g, ""))
                    loads.add(g)
            for name in n["use"]:
                for x in (name, "=" + name):
                    if x in self.defs[f]:
                        edges.add((f, x))
                a = alias.get(name)
                if a and a[0] == "mod":
                    edges.update((g, "") for g in a[1])
                elif a:
                    edges.update(a[1])
                    edges.update((g, "=" + x) for g, x in a[1])
            for chain in n["dot"]:
                if not self._dotted(f, chain[0], list(chain[1:]), alias, edges, loads) and chain[-1] not in COMMON:
                    attrs.add(chain[-1])
            for w in n["str"]:
                p = repo_path(w, self.known)
                for g in ([p] if p else self.base.get(os.path.basename(w), [])):
                    edges.update(((g, ""), (g, MAIN)))       # a file named by its path is loaded or run as a script
                    loads.add(g)

    def _dotted(self, f, base, chain, alias, edges, loads):
        """`base.a.b`: through a module's name (or a submodule's); True when resolved (a module not the kit's included)."""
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
            nxt = [g for m in mods for nm in _modnames(m)[:1] for g in self.mods.get(nm + "." + chain[i], [])]
            if not nxt:
                break
            mods, i = nxt, i + 1
        for g in mods:
            edges.add((g, ""))
            loads.add(g)
            if i < len(chain):
                edges.update(((g, chain[i]), (g, "=" + chain[i])))
        return True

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

    def helpers(self, f):
        """The suite and the test files it loads through test files only. RED-SCOPE (2026-12-12): a test file the kit
        names in a string (scripts/kit.py's PLATFORM_RULES names tests/test_platform_matrix.py) is no helper of the
        suite: its words counted as said, so every suite that runs kit.py passed "resume" (238 of 238 picked cold)."""
        seen, todo = {f}, [f]
        while todo:
            for g in self.loads.get(todo.pop(), ()):
                if g not in seen and g.startswith("tests/"):
                    seen.add(g)
                    todo.append(g)
        return seen

    def reach(self, f):
        """{(file, node)} a test file can run: every node of it, then each edge, an unknown object's attribute taken as
        any def of that name in the files it loads."""
        by_name = {}
        for g in self.modules_reached(f):
            for n in self.defs.get(g, ()):
                if n:
                    by_name.setdefault(n.lstrip("="), []).append((g, n))
        # the words the suite passes: its own strings and those of the test helpers it loads (a dispatch branch's guard)
        said = set()
        for g in self.helpers(f):
            said.update(self.facts.get(g, {}).get("words") or ())
        seen = {(f, n) for n in self.defs.get(f, ())}
        todo = list(seen)
        while todo:
            k = todo.pop()
            nxt = set(self.edges.get(k, ()))
            for at in self.attr.get(k, ()):
                nxt.update(by_name.get(at, ()))
            for x in nxt:
                if x not in seen and x[0] in self.defs and (x not in self.guard or self.guard[x] & said):
                    seen.add(x)
                    todo.append(x)
        return seen

    def reads(self, f):
        """True when the graph read this test file (a Python file that parses)."""
        return f in self.facts

    def hit(self, suite, changed, fns=None):
        """Why `suite` runs for a change ('' : it reaches none of it): `changed` the Python files changed (an installed
        .kit/ copy taken as its kit/ file), `fns` {file: changed function names ('' : the top level)}; a file with no
        function list counts whole."""
        fns = fns or {}
        files = {}
        for c in changed:
            p = repo_path(c, self.known)
            if p:
                files.setdefault(p, set()).update(fns[c] if c in fns else {None})
        if suite in files:
            return "changed: " + suite
        reached = {}
        for g, n in self.reach(suite):
            reached.setdefault(g, set()).add(n)
        for p in sorted(files):
            if p not in reached:
                continue
            want = files[p]
            if None in want or "" in want:
                return "reaches " + p
            both = sorted(n for n in want if n in reached[p] or "=" + n in reached[p])
            if both:
                return "reaches %s %s()" % (p, both[0])
        return ""


_GRAPHS = {}


def graph(root, store=True):
    """One graph per root and process (the runner asks it once per suite)."""
    r = os.path.abspath(root)
    if r not in _GRAPHS:
        _GRAPHS[r] = Graph(r, store=store)
    return _GRAPHS[r]
