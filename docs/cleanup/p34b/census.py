"""For a piece: names it defines, names from other pieces/kit.py it uses, and test patches of its names via kit."""
import ast, os, re, sys, glob
root = sys.argv[1]; piece = sys.argv[2]
kc = os.path.join(root, "kit", "kitcore")
import builtins
def defs(src):
    t = ast.parse(src); out=set()
    for n in t.body:
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)): out.add(n.name)
        elif isinstance(n,ast.Assign):
            for tg in n.targets:
                for x in ast.walk(tg):
                    if isinstance(x,ast.Name): out.add(x.id)
        elif isinstance(n,(ast.AnnAssign,ast.AugAssign)) and isinstance(n.target,ast.Name): out.add(n.target.id)
        elif isinstance(n,(ast.Import,ast.ImportFrom)):
            for a in n.names: out.add((a.asname or a.name).split(".")[0])
        elif isinstance(n,(ast.If,ast.Try,ast.With,ast.For)):
            for x in ast.walk(n):
                if isinstance(x,(ast.FunctionDef,ast.ClassDef)): out.add(x.name)
                if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store): out.add(x.id)
                if isinstance(x,(ast.Import,ast.ImportFrom)):
                    for a in x.names: out.add((a.asname or a.name).split(".")[0])
    return out
def used(src):
    return {n.id for n in ast.walk(ast.parse(src)) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
owner={}
kitpy=open(os.path.join(root,"scripts","kit.py")).read()
for n in defs(kitpy): owner.setdefault(n,"kit.py")
pieces=re.findall(r'^    "(\w+)",$', kitpy.split("PIECES = (")[1].split(")")[0], re.M)
srcs={}
for p in pieces:
    s=open(os.path.join(kc,"kitpy_%s.py"%p)).read(); srcs[p]=s
    for n in defs(s): owner[n]=p
me=srcs[piece]; mine=defs(me)
ext={}
for n in used(me)-mine:
    if n in owner and n not in dir(builtins): ext.setdefault(owner[n],set()).add(n)
print("defines", len(mine))
for o,ns in sorted(ext.items(), key=lambda x:-len(x[1])): print(" uses from %-14s %3d %s"%(o,len(ns),", ".join(sorted(ns))[:300]))
# who uses mine
users={}
for p,s in srcs.items():
    if p==piece: continue
    u=used(s)&mine-defs(s)
    if u: users[p]=u
print("used by:")
for p,ns in sorted(users.items(), key=lambda x:-len(x[1])): print("  %-14s %3d %s"%(p,len(ns),", ".join(sorted(ns))[:200]))
# test patches
pat=0; files=set(); names={}
for f in glob.glob(os.path.join(root,"tests","*.py")):
    t=open(f).read()
    for m in re.finditer(r'(?:setattr\(\s*(?:\w*kit\w*|K|k)\s*,\s*["\'](\w+)["\']|patch\.object\(\s*(?:\w*kit\w*|K|k)\s*,\s*["\'](\w+)["\']|patch\(\s*["\']\w*kit\w*\.(\w+)["\'])',t):
        n=m.group(1) or m.group(2) or m.group(3)
        if n in mine: pat+=1; files.add(os.path.basename(f)); names[n]=names.get(n,0)+1
    for m in re.finditer(r'\b(?:kit|K|k)\.(\w+)\s*=(?!=)',t):
        if m.group(1) in mine: pat+=1; files.add(os.path.basename(f)); names[m.group(1)]=names.get(m.group(1),0)+1
print("test patches:", pat, "in", len(files), "files;", sorted(names.items(), key=lambda x:-x[1])[:15])
