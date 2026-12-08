"""Token-based test rewrite for a piece made module: obj.name -> obj._mod.name, getattr/setattr/hasattr/patch.object(obj, "name")
-> (obj._mod, "name"), only in code (never strings or comments). Usage: retest.py ROOT module"""
import ast, glob, io, os, sys, tokenize
root, module = sys.argv[1:3]
src = open(os.path.join(root, "kit", "kitcore", module + ".py")).read()
mine = set()
for n in ast.parse(src).body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): mine.add(n.name)
    elif isinstance(n, ast.Assign): mine |= {t.id for t in n.targets if isinstance(t, ast.Name)}
OBJ = {"kit", "K", "k", "_kit", "kit_mod", "km", "KIT", "mod", "kk"}
alias = "_" + module
for f in sorted(glob.glob(os.path.join(root, "tests", "*.py"))):
    text = open(f).read()
    toks = [t for t in tokenize.generate_tokens(io.StringIO(text).readline)]
    sig = [t for t in toks if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT)]
    ins = []   # (row, col) after which to insert "._mod"
    for i, t in enumerate(sig):
        if t.type != tokenize.NAME or t.string not in OBJ:
            continue
        if i >= 1 and sig[i - 1].string == "." and not (i >= 2 and sig[i - 2].string == "self"):
            continue                                       # x.kit.name: not ours (but self.kit is)
        nxt = sig[i + 1] if i + 1 < len(sig) else None
        if nxt and nxt.string == "." and i + 2 < len(sig) and sig[i + 2].type == tokenize.NAME and sig[i + 2].string in mine:
            ins.append(t.end)
        elif nxt and nxt.string == "," and i + 2 < len(sig) and sig[i + 2].type == tokenize.STRING:
            try:
                v = ast.literal_eval(sig[i + 2].string)
            except Exception:
                continue
            fn = sig[i - 2].string if i >= 2 and sig[i - 1].string == "(" else (sig[i - 4].string if i >= 4 and sig[i - 1].string == "(" else "")
            head = [s.string for s in sig[max(0, i - 4):i]]
            if v in mine and ("(" in head) and any(h in ("getattr", "setattr", "hasattr", "object", "delattr") for h in head):
                ins.append(t.end)
    if not ins:
        continue
    lines = text.split("\n")
    for (r, c) in sorted(ins, reverse=True):
        lines[r - 1] = lines[r - 1][:c] + "." + alias + lines[r - 1][c:]
    open(f, "w").write("\n".join(lines))
    print("test", os.path.basename(f), len(ins))
