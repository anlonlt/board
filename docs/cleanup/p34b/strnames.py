# Usage: strnames.py ROOT module (P3.4b: the hand-fix list after retest.py)
"""Test files that hold a moved name as a string literal and patch kit somehow (loop/dict patches retest.py can't see)."""
import ast, glob, os, re, sys, tokenize, io
root, module = sys.argv[1:3]
src = open(os.path.join(root, "kit", "kitcore", module + ".py")).read()
mine = set()
for n in ast.parse(src).body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): mine.add(n.name)
    elif isinstance(n, ast.Assign):
        for t in n.targets:
            for x in ast.walk(t):
                if isinstance(x, ast.Name): mine.add(x.id)
for f in sorted(glob.glob(os.path.join(root, "tests", "*.py"))):
    t = open(f).read()
    hits = set()
    for tok in tokenize.generate_tokens(io.StringIO(t).readline):
        if tok.type == tokenize.STRING:
            try: v = ast.literal_eval(tok.string)
            except Exception: continue
            if isinstance(v, str) and v in mine: hits.add(v)
            if isinstance(v, str):
                for m in re.finditer(r"\bkit\.(\w+)", v):
                    if m.group(1) in mine: hits.add("CODE IN STRING: kit." + m.group(1))
    if hits: print(os.path.basename(f), sorted(hits))
# patch.multiple(kit, name=...): names as keywords
for f in sorted(glob.glob(os.path.join(root, "tests", "*.py"))):
    try:
        tree = ast.parse(open(f).read())
    except SyntaxError:
        continue
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "multiple" and n.args:
            a0 = n.args[0]
            tgt = a0.id if isinstance(a0, ast.Name) else (a0.attr if isinstance(a0, ast.Attribute) else "")
            if tgt in ("kit", "K", "k", "_kit"):
                bad = [k.arg for k in n.keywords if k.arg in mine]
                if bad: print(os.path.basename(f), n.lineno, "patch.multiple(kit, ...):", bad)
