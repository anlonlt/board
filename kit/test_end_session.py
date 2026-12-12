#!/usr/bin/env python3
"""end_session.py on planted repositories: a branch never reaches the trunk but through `kit.py land` (R30); without
the standing permission only the branch is pushed. python3 -I kit/test_end_session.py"""
import json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
fails = 0
def check(n, ok):
    global fails; print(("ok   " if ok else "FAIL ") + n); fails += not ok
def g(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), capture_output=True, text=True)
def clone(origin, d, perm=True):
    subprocess.run(["git", "clone", "-q", origin, d], capture_output=True)
    g(d, "config", "user.name", "t")
    g(d, "config", "user.email", "t@t")
    os.makedirs(os.path.join(d, ".kit"), exist_ok=True)
    shutil.copy(os.path.join(HERE, "end_session.py"), os.path.join(d, ".kit"))
    json.dump({"kit": {"main_branch": "main", "trunk_push": perm}}, open(os.path.join(d, ".kit", "config.json"), "w"))
    open(os.path.join(d, ".git", "info", "exclude"), "a").write(".kit/\n")
def write(d, f, t):
    open(os.path.join(d, f), "w").write(t); g(d, "add", f); g(d, "commit", "-qm", f)
def run(d):
    return subprocess.run([sys.executable, "-I", os.path.join(d, ".kit", "end_session.py")], capture_output=True, text=True)
with tempfile.TemporaryDirectory() as t:
    origin = os.path.join(t, "o.git"); subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin])
    seed = os.path.join(t, "seed"); subprocess.run(["git", "clone", "-q", origin, seed], capture_output=True)
    g(seed, "checkout", "-q", "-b", "main"); write(seed, "a.txt", "1\n"); g(seed, "push", "-q", "origin", "main")
    # TR2 (R30): a branch reaches the trunk only through `kit.py land --branch` (tests/test_ld_land_only.py lands one);
    # with no kit to land through, the branch is pushed and the trunk is not moved (the old direct merge is gone)
    a = os.path.join(t, "a"); clone(origin, a); g(a, "checkout", "-q", "-b", "work"); write(a, "b.txt", "b\n")
    before = g(seed, "ls-remote", "origin", "main").stdout.split()[0]; r = run(a)
    check("a branch with no kit to land through: pushed, the trunk not moved", r.returncode == 1
          and "work" in g(seed, "ls-remote", "--heads", "origin").stdout
          and g(seed, "ls-remote", "origin", "main").stdout.split()[0] == before and "kit.py land" in r.stdout)
    write(a, "c.txt", "c\n"); g(a, "checkout", "-q", "main"); g(a, "merge", "-q", "work"); r = run(a)
    check("commits on the trunk itself never pushed to it directly", r.returncode == 1
          and g(seed, "ls-remote", "origin", "main").stdout.split()[0] == before)
    e = os.path.join(t, "e"); clone(origin, e, perm=False); g(e, "checkout", "-q", "-b", "only"); write(e, "e.txt", "e\n")
    before = g(seed, "ls-remote", "origin", "main").stdout.split()[0]; r = run(e)
    check("without the standing permission, only the branch is pushed", r.returncode == 0 and "only" in g(seed, "ls-remote", "origin").stdout
          and g(seed, "ls-remote", "origin", "main").stdout.split()[0] == before)
    open(os.path.join(e, "e.txt"), "w").write("dirty"); r = run(e)
    check("uncommitted changes: nothing pushed", r.returncode == 1 and "not committed" in r.stdout)
    # P1-4: trunk_push: false on the trunk branch itself must fail closed and NOT push to origin/main
    f = os.path.join(t, "f"); clone(origin, f, perm=False); write(f, "f.txt", "f\n")
    before = g(seed, "ls-remote", "origin", "main").stdout.split()[0]; r = run(f)
    check("without standing permission, running on trunk refuses to push to trunk",
          r.returncode == 1 and "refusing" in r.stdout and g(seed, "ls-remote", "origin", "main").stdout.split()[0] == before)
print("%d failed" % fails); sys.exit(1 if fails else 0)
