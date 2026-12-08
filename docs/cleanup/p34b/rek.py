"""After a piece became kitcore/<module>.py: in every kitcore module and kit/*.py, K("name") of a name the new module
defines -> _<module>.name, with `from kitcore import <module> as _<module>` added after the last kitcore import.
Usage: rek.py ROOT module"""
import ast, glob, os, re, sys
root, module = sys.argv[1:3]
kc = os.path.join(root, "kit", "kitcore")
src = open(os.path.join(kc, module + ".py")).read()
mine = set()
for n in ast.parse(src).body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): mine.add(n.name)
    elif isinstance(n, ast.Assign):
        for t in n.targets:
            for x in ast.walk(t):
                if isinstance(x, ast.Name): mine.add(x.id)
alias = "_" + module
CALLTIME = {"_done.py"}     # landing imports it: a kitcore module it uses is imported at the call
for f in sorted(glob.glob(os.path.join(kc, "*.py")) + glob.glob(os.path.join(root, "kit", "*.py"))):
    b = os.path.basename(f)
    if b.startswith("kitpy_") or b == module + ".py":
        continue
    s = open(f).read()
    n = [0]
    calltime = b in CALLTIME
    def sub(m):
        if m.group(1) in mine:
            n[0] += 1
            return "%s%s.%s" % (alias, "()" if calltime else "", m.group(1))
        return m.group(0)
    s2 = re.sub(r'\bK\(\s*"(\w+)"\s*\)', sub, s)
    if not n[0]:
        continue
    if calltime:
        if not re.search(r"^def %s\(\):" % alias, s2, re.M):
            helper = ('def %s():\n    """kitcore.%s, imported at the call (it imports landing, which imports this module)."""\n'
                      '    from kitcore import %s\n    return %s\n\n\n' % (alias, module, module, module))
            i = s2.index("from kitcore import landing as L")
            s2 = s2[:i] + helper + s2[i:]
        open(f, "w").write(s2)
        print("K -> %s() in %s: %d" % (alias, b, n[0]))
        continue
    if not re.search(r"^\s*from kitcore import %s as %s\b" % (module, alias), s2, re.M):
        imp = "from kitcore import %s as %s" % (module, alias) if b != "__init__.py" else None
        lines = s2.split("\n")
        last = max((i for i, l in enumerate(lines) if re.match(r"^(from kitcore[ .]|import kitcore)", l)), default=None)
        if last is None:
            last = max(i for i, l in enumerate(lines) if re.match(r"^(import |from )", l))
        lines.insert(last + 1, imp)
        s2 = "\n".join(lines)
    open(f, "w").write(s2)
    print("K -> %s in %s: %d" % (alias, b, n[0]))
