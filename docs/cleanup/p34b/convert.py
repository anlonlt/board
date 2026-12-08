"""P3.4b: turn kit piece kitpy_<piece>.py into kitcore/<module>.py.
- In the module: bare loads of names owned by kit.py / other pieces -> K("name"); stdlib modules imported; kitcore
  modules (_common, _state, ...) imported directly.
- In the other pieces: bare loads of the module's names -> _<module>.name.
- Tests: retest.py, then by hand the forms it does not see: patch.multiple(kit, ...) and kit().name.
Prints what it did. Usage: convert.py ROOT piece module "docstring"
"""
import ast, os, re, sys, glob, builtins
root, piece, module, doc = sys.argv[1:5]
kc = os.path.join(root, "kit", "kitcore")
kitpy_path = os.path.join(root, "scripts", "kit.py")
kitpy = open(kitpy_path).read()
pieces = re.findall(r'^    "(\w+)",$', kitpy.split("PIECES = (")[1].split(")")[0], re.M)
STDLIB = {"argparse","re","glob","fnmatch","importlib","contextlib","hashlib","io","json","os","shutil","tempfile","sqlite3",
          "subprocess","sys","time","urllib","datetime","timedelta","timezone","fcntl"}
KITCORE_ALIASES = dict(re.findall(r"^from kitcore import (\w+) as (_\w+)", kitpy, re.M))  # module -> alias
ALIAS_MOD = {v: k for k, v in KITCORE_ALIASES.items()}

def top_defs(src):
    out = set()
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): out.add(n.name)
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                for x in ast.walk(t):
                    if isinstance(x, ast.Name): out.add(x.id)
        elif isinstance(n, (ast.AnnAssign, ast.AugAssign)) and isinstance(n.target, ast.Name): out.add(n.target.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names: out.add((a.asname or a.name).split(".")[0])
        elif isinstance(n, (ast.If, ast.Try, ast.With, ast.For)):
            for x in ast.walk(n):
                if isinstance(x, (ast.FunctionDef, ast.ClassDef)): out.add(x.name)
                elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store): out.add(x.id)
    return out

def global_loads(src, wanted):
    """(lineno, col, end_col, name) of Name loads of `wanted` that resolve to module globals."""
    tree = ast.parse(src); hits = []
    def local_names(fn):
        s = set()
        a = fn.args
        for x in a.posonlyargs + a.args + a.kwonlyargs: s.add(x.arg)
        if a.vararg: s.add(a.vararg.arg)
        if a.kwarg: s.add(a.kwarg.arg)
        body = fn.body if isinstance(fn.body, list) else [fn.body]
        stack = list(body)
        while stack:
            n = stack.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                s.add(n.name); continue
            if isinstance(n, ast.Lambda): continue
            if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)): s.add(n.id)
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for al in n.names: s.add((al.asname or al.name).split(".")[0])
            if isinstance(n, ast.ExceptHandler) and n.name: s.add(n.name)
            if isinstance(n, ast.Global):
                for g in n.names: s.discard(g)
            stack.extend(ast.iter_child_nodes(n))
        return s
    def visit(node, scopes):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            if not isinstance(node, ast.Lambda):
                for d in node.decorator_list: visit(d, scopes)
            for d in node.args.defaults + [x for x in node.args.kw_defaults if x]: visit(d, scopes)
            sc = scopes + [local_names(node)]
            for c in (node.body if isinstance(node.body, list) else [node.body]): visit(c, sc)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            tg = set()
            for g in node.generators:
                for x in ast.walk(g.target):
                    if isinstance(x, ast.Name): tg.add(x.id)
            sc = scopes + [tg]
            for c in ast.iter_child_nodes(node): visit(c, sc)
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in wanted:
            if not any(node.id in s for s in scopes[1:]):
                hits.append((node.lineno, node.col_offset, node.end_col_offset, node.id))
        for c in ast.iter_child_nodes(node): visit(c, scopes)
    visit(tree, [set()])
    return hits

def apply(src, hits, fmt):
    lines = src.split("\n")          # ast's columns count UTF-8 bytes: edit each line as bytes
    for ln, c, e, name in sorted(hits, key=lambda h: (h[0], -h[1])):
        l = lines[ln - 1].encode(); assert l[c:e] == name.encode(), (ln, l, name)
        lines[ln - 1] = (l[:c] + fmt(name).encode() + l[e:]).decode()
    return "\n".join(lines)

owner = {}
for n in top_defs(kitpy): owner[n] = "kit.py"
srcs = {}
for p in pieces:
    srcs[p] = open(os.path.join(kc, "kitpy_%s.py" % p)).read()
    for n in top_defs(srcs[p]): owner[n] = p
me = srcs[piece]; mine = top_defs(me)
# 1. the module
ext = {n for n, o in owner.items() if o != piece} - mine - set(dir(builtins))
hits = global_loads(me, ext)
used = {h[3] for h in hits}
std = sorted(used & STDLIB); kcore = sorted(u for u in used if u in ALIAS_MOD)
krefs = sorted(used - set(std) - set(kcore))
def default_hits(src, names):
    """Defaults `arg=NAME` of kit names: evaluated at import (before kit registers K), so they become None, resolved
    at the call. Returns (edits, inserts): edits as hits, inserts as (body line, indent, text)."""
    edits, inserts, bad = [], [], []
    for fn in ast.walk(ast.parse(src)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        a = fn.args
        pos = a.posonlyargs + a.args
        pairs = list(zip(pos[len(pos) - len(a.defaults):], a.defaults)) + [(x, d) for x, d in zip(a.kwonlyargs, a.kw_defaults) if d]
        lines = []
        for arg, d in pairs:
            ns = {x.id for x in ast.walk(d) if isinstance(x, ast.Name) and x.id in names}
            if not ns:
                continue
            if not isinstance(d, ast.Name):
                bad.append((fn.name, arg.arg)); continue
            edits.append((d.lineno, d.col_offset, d.end_col_offset, d.id))
            lines.append('if %s is None:\n%s    %s = K("%s")' % (arg.arg, "%s", arg.arg, d.id))
        if lines:
            first = fn.body[0]
            at = fn.body[1] if (isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant)
                                and isinstance(first.value.value, str) and len(fn.body) > 1) else first
            inserts.append((at.lineno, at.col_offset, lines))
    if bad:
        raise SystemExit("defaults to convert by hand: %s" % bad)
    return edits, inserts

# __file__ in a piece was kit.py's (it ran in kit's namespace): in the module it is read through K("__file__")
fhits = global_loads(me, {"__file__"})
_top = {(n.lineno) for n in ast.parse(me).body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
if any(h[0] in _top for h in fhits):
    raise SystemExit("__file__ read at import: convert by hand")
hits = hits + fhits
krefs = sorted(set(krefs) | ({"__file__"} if fhits else set()))
dedits, dinserts = default_hits(me, set(krefs))
dkeys = {(e[0], e[1]) for e in dedits}
_lines = me.split("\n")
for ln, c, e, name in sorted([h for h in hits if h[3] in krefs], key=lambda h: (h[0], -h[1])):
    l = _lines[ln - 1].encode(); assert l[c:e] == name.encode(), (ln, l, name)
    _lines[ln - 1] = (l[:c] + ("None" if (ln, c) in dkeys else 'K("%s")' % name).encode() + l[e:]).decode()
body = "\n".join(_lines)
_bl = body.split("\n")
for ln, col, lines in sorted(dinserts, reverse=True):
    ind = " " * col
    _bl[ln - 1:ln - 1] = [ind + (t % ind) for t in lines]
body = "\n".join(_bl)
print("defaults made None:", [(e[3]) for e in dedits])
tree = ast.parse(body); doc_end = tree.body[0].end_lineno if isinstance(tree.body[0], ast.Expr) else 0
rest = "\n".join(body.split("\n")[doc_end:]).lstrip("\n")
imp = []
for s in std:
    if s in ("datetime", "timedelta", "timezone"): continue
    imp.append("import %s" % ("urllib.request\nimport urllib.parse\nimport urllib.error" if s == "urllib" else s))
dt = [s for s in std if s in ("datetime", "timedelta", "timezone")]
if dt: imp.append("from datetime import %s" % ", ".join(dt))
for a in kcore: imp.append("from kitcore import %s as %s" % (ALIAS_MOD[a], a))
imp.append("from kitcore.landing import K")
out = '"""%s"""\n%s\n\n\n%s' % (doc, "\n".join(sorted(set(imp), key=lambda x: (x.startswith("from"), x))), rest)
for _n in ast.parse(out).body:         # K() at import runs before kit registers its globals: it would load a 2nd kit
    if isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        _defaults = [d for d in _n.args.defaults + [x for x in _n.args.kw_defaults if x]] if not isinstance(_n, ast.ClassDef) else [b for b in _n.body if not isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))]
        _scan = _defaults + (list(_n.decorator_list) if hasattr(_n, "decorator_list") else [])
    else:
        _scan = [_n]
    for _x in _scan:
        for _c in ast.walk(_x):
            if isinstance(_c, ast.Call) and isinstance(_c.func, ast.Name) and _c.func.id == "K":
                raise SystemExit("K() at import (line %d of the module): convert by hand" % _c.lineno)
open(os.path.join(kc, "%s.py" % module), "w").write(out if out.endswith("\n") else out + "\n")
print("module refs via K:", len(krefs), krefs)
print("stdlib:", std, "kitcore:", kcore)
# 2. other pieces
alias = "_" + module
for p, s in srcs.items():
    if p == piece: continue
    h = global_loads(s, mine - top_defs(s))
    if h:
        open(os.path.join(kc, "kitpy_%s.py" % p), "w").write(apply(s, h, lambda n: "%s.%s" % (alias, n)))
        print("piece %s: %d refs %s" % (p, len(h), sorted({x[3] for x in h})))
# 3. tests: run retest.py ROOT <module> next (token-based: code only, never strings or comments)
os.remove(os.path.join(kc, "kitpy_%s.py" % piece))
k2 = kitpy.replace('    "%s",\n' % piece, "", 1)
k2 = re.sub(r'FROM_PIECES = \{([^}]*)\}', lambda m: 'FROM_PIECES = {%s, "%s": "%s"}' % (m.group(1), piece, module), k2, count=1)
mark = "(P3.4b: a former piece, now a module)\n"
i = k2.rindex(mark) + len(mark)
k2 = k2[:i] + "from kitcore import %s as %s  # noqa: E402  %s" % (module, alias, mark) + k2[i:]
kh = global_loads(k2, mine - top_defs(k2))       # kit.py's own reads of the moved names (its hooks' lambdas)
if kh:
    k2 = apply(k2, kh, lambda n: "%s.%s" % (alias, n))
    print("kit.py: %d refs %s" % (len(kh), sorted({x[3] for x in kh})))
open(kitpy_path, "w").write(k2)
print("kit.py updated")
