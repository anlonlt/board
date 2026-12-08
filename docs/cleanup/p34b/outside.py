"""outside.py: code outside tests/ and the kit's own pieces that reads a name a former piece took with it, as <var>.<name>
where <var> holds a loaded kit.py (any name). Prints candidates; judge each."""
import ast, glob, os, re, sys
sys.path.insert(0, "scripts")
src = open("scripts/kit.py").read()
mods = dict(re.findall(r'"(\w+)": "(\w+)"', src.split("FROM_PIECES = {")[1].split("}")[0]))
owner = {}
for m in mods.values():
    b = ast.parse(open("kit/kitcore/%s.py" % m).read()).body
    for n in b:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            owner[n.name] = m
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    owner[t.id] = m
kitnames = set()
for f in ["scripts/kit.py"] + glob.glob("kit/kitcore/kitpy_*.py"):
    for n in ast.parse(open(f).read()).body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            kitnames.add(n.name)
files = [f for f in glob.glob("kit/**/*.py", recursive=True) + glob.glob("scripts/**/*.py", recursive=True) + glob.glob("*.py")
         if "/kitcore/" not in f and "/vendor/" not in f and not f.endswith("scripts/kit.py") and "p34b" not in f]
for f in sorted(files):
    try:
        tree = ast.parse(open(f).read())
    except (SyntaxError, UnicodeDecodeError):
        continue
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and n.attr in owner and n.attr not in kitnames and len(n.attr) > 3:
            v = n.value
            base = v.attr if isinstance(v, ast.Attribute) else v.id if isinstance(v, ast.Name) else type(v).__name__
            if base.lstrip("_") == owner[n.attr] or base in ("os", "re", "json", "self", "common", "_common", "args", "a", "parser"):
                continue
            print("%s:%d %s.%s  (now %s)" % (f, n.lineno, base, n.attr, owner[n.attr]))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("getattr", "hasattr") and len(n.args) >= 2 \
                and isinstance(n.args[1], ast.Constant) and n.args[1].value in owner and n.args[1].value not in kitnames:
            print("%s:%d getattr(.., %r)  (now %s)" % (f, n.lineno, n.args[1].value, owner[n.args[1].value]))
