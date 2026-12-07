#!/usr/bin/env python3
"""Work reaches the trunk once its step is complete (a milestone step: once its review says `continue`), and reaches git
while it is being done. No agent has to remember either.

    landing.py land POST          merge a complete step's branch onto the trunk (`step complete` runs it; for a milestone
                                  step, the review runs it on `continue`); it is held, with the reason said, while the
                                  step is not complete, a milestone step's review has not said `continue`, or its
                                  real-project run is pending
    landing.py save [--quiet]     a snapshot of the working tree on wip/<branch>; the tree, index and branch untouched
    landing.py pre-push           git's own hook: refuses nothing since 854a059d (the owner, 2026-12-02: "kill the hook");
                                  kept so a project's own hook (pre-push.local) still runs. Its old checks are unreached
    landing.py setup              that hook in this clone (a hook of the project's own keeps running, before it), and
                                  the merge driver of the files every part appends to (CL92, append_merge.py)

Config (`kit` in .kit/config.json): `land`: "after_review" (the default where the kit may push the trunk and reviews run:
held as above) or "at_done"; `wip`: "auto" (the default; "push" is the same) pushed, public repos included, after the
secret check (CL55), "local" (kept in this clone under refs/wip/) or "off", and `wip_minutes` (5); `pre_push`: false
leaves git's hooks alone.

A part's save (`resume --role part` marks its branch, or KIT_POST) is CL44's checkpoint: a commit on its step's branch,
pushed there; any other session's is a snapshot on wip/<branch>. Before anything leaves for GitHub, the lines it adds to
what origin already has are read: a secret-looking value (a token, a private key) refuses the push, said in the save's
text and in .kit/run/wip-status.json, which the save hook tells the session once. A line that is no secret says so with
`kit: not a secret`. Secret-named files (.env, *.pem, ...) are left out and named in the save's message.
"""
import fnmatch
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

KIT = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("KIT_LANDING_ROOT") or os.path.dirname(KIT)
MARK = "# board kit: pre-push"
SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "keystore.properties", "id_rsa*", "id_ed25519*",
           "*credentials*.json", "*secret*", ".netrc", ".npmrc", ".pypirc")
# measured: 2026-12-04, this repo's largest tracked file is 1.2 MB, p99 854 KB (692 files, git ls-files): a file past
# 2 MiB is not one this kit has ever committed
MAX_FILE = 2 * 1024 * 1024
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# What a secret looks like inside a file: high-precision shapes only, so a save is refused for a real reason.
VALUES = (
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    ("an AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a private key", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    ("a Slack token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    ("an Anthropic or OpenAI key", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"),
    ("a Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("a Stripe live key", r"\b[rs]k_live_[0-9A-Za-z]{20,}"),
    ("a Hugging Face token", r"\bhf_[A-Za-z0-9]{34,}\b"),
    ("a password or key in the clear", r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|"
                                       r"password)\b[\"']?\s*[:=]\s*[\"']((?=[^\"'\s]*\d)(?=[^\"'\s]*[A-Za-z])[A-Za-z0-9/+_\-.]{20,})[\"']"),
)
NOT_SECRET = "kit: not a secret"
SHIM = """#!/bin/sh
%s (landing.py setup wrote this; a hook of the project's own is pre-push.local, run first)
input=$(cat)
here=$(dirname "$0")
if [ -x "$here/pre-push.local" ]; then printf '%%s\\n' "$input" | "$here/pre-push.local" "$@" || exit $?; fi
root=$(git rev-parse --show-toplevel 2>/dev/null)
[ -f "$root/.kit/landing.py" ] || exit 0
printf '%%s\\n' "$input" | python3 -I "$root/.kit/landing.py" pre-push "$@"
""" % MARK


# signal: the call's own exit decides; the timeout only stops a call that hangs on the network
def git(*a, cwd=None, timeout=120, env=None, data=None):
    return subprocess.run(["git", "-C", cwd or ROOT] + list(a), capture_output=True, text=True, timeout=timeout,
                          input=data, env=dict(os.environ, **(env or {})))


def out(*a, **k):
    r = git(*a, **k)
    return r.stdout.strip() if r.returncode == 0 else ""


def kit_cfg():
    try:
        with open(os.path.join(ROOT, ".kit", "config.json"), encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("kit") or {}
    except (OSError, ValueError):
        return {}


def trunk():
    return str(kit_cfg().get("main_branch") or "main")


def steps(*args):
    """What the board says of the steps' landing (`kit.py landing`), or None when it cannot be read."""
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "kit.py"), "landing"] + list(args), capture_output=True,
                           text=True, timeout=60, cwd=ROOT)
        return json.loads(r.stdout)["steps"] if r.returncode == 0 else None
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


def contains(a, b):
    """b holds every commit of a."""
    return bool(a and b) and git("merge-base", "--is-ancestor", a, b).returncode == 0


# ---------------------------------------------------------------- land
def _fetch(*refs):
    return all(git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (r, r), timeout=300).returncode == 0 for r in refs)


def _check(cmd, where, timeout):
    try:
        r = subprocess.run(cmd, shell=True, cwd=where, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, KIT_BREAKS_COPY="1", PYTHONDONTWRITEBYTECODE="1"))
        return r.returncode, (r.stdout + r.stderr).strip()[-300:]
    except subprocess.TimeoutExpired:
        return 124, "no answer in %d s" % timeout


class _Tree:
    """A throwaway worktree at a commit."""

    def __init__(self, rev):
        self.d = os.path.join(tempfile.mkdtemp(prefix="kit-land-"), "w")
        self.err = git("worktree", "add", "-q", "--detach", self.d, rev).stderr.strip()

    def __enter__(self):
        return self.d

    def __exit__(self, *a):
        git("worktree", "remove", "--force", self.d)
        try:
            for f in os.listdir(os.path.dirname(self.d)):          # CL92: the merge's attributes file
                os.remove(os.path.join(os.path.dirname(self.d), f))
            os.rmdir(os.path.dirname(self.d))
        except OSError:
            pass


GENERATED = (".kit/manifest.json", ".kit/artifact-files/")      # CL71: out of git, rebuilt; never merged, never reviewed


def is_generated(f):
    return any(f == g or (g.endswith("/") and f.startswith(g)) for g in GENERATED)


def only_generated(sha, cwd=None):
    """CL71: the commit changes nothing but generated files (a manifest or files map regenerated after the review)."""
    return all(is_generated(f) for f in out("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, cwd=cwd).split() if f)


def _memory_rel():
    md = str(kit_cfg().get("memory_dir") or "")
    if md:
        return os.path.relpath(md, ROOT).replace(os.sep, "/") if os.path.isabs(md) else md.strip("/")
    return next((c for c in (".board/memory", ".story") if os.path.isdir(os.path.join(ROOT, c))), ".board/memory")


def _append_merger():
    """CL92: append_merge.py next to this file (None in a clone that has none: those conflicts refuse as before)."""
    try:
        if KIT not in sys.path:
            sys.path.insert(0, KIT)
        import append_merge
        return append_merge
    except ImportError:
        return None


def _append_driver_args(w):
    """CL92: land's own merge uses the append files' driver whatever this clone's config and the trunk's .gitattributes
    say: with git's text merge two appended ledgers can merge with no conflict and two entries under one id."""
    am = _append_merger()
    if not am:
        return []
    attrs = os.path.join(os.path.dirname(w), "append.gitattributes")       # next to the throwaway worktree, gone with it
    with open(attrs, "w", encoding="utf-8") as fh:
        fh.write("\n".join(am.attr_lines(_memory_rel())) + "\n")
    drv = '"%s" -I "%s" %%O %%A %%B %%P' % (sys.executable, os.path.join(KIT, "append_merge.py"))
    return ["-c", "core.attributesFile=" + attrs, "-c", "merge.%s.driver=%s" % (am.DRIVER, drv)]


def _resolve_generated(w, t):
    """CL71: a merge whose only conflicts are generated files: concluded with them out of git (`git rm --cached`; the
    trunk's copy of one is never kept tracked: it is generated, rebuilt where it is missing). CL92: the append files
    every part writes (the memory ledger, the map's added things) in conflict too are merged keeping both sides'
    entries. Any other file in conflict, or an append file that does not read: False, nothing concluded."""
    files = out("diff", "--name-only", "--diff-filter=U", cwd=w).split()
    am = _append_merger()
    mem = _memory_rel()
    kinds = {f: (am.kind_of(f, mem) if am else None) for f in files}
    if not files or not all(is_generated(f) or kinds[f] for f in files):
        return False
    merged = {}
    for f in files:
        if kinds[f]:
            side = [git("show", ":%d:%s" % (n, f), cwd=w) for n in (1, 2, 3)]
            got = am.merge_text(kinds[f], *[s.stdout if s.returncode == 0 else "" for s in side])
            if got is None:
                return False
            merged[f] = got
    for f in files:
        if f in merged:
            with open(os.path.join(w, f), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(merged[f])
            git("add", "--", f, cwd=w)
            continue
        git("rm", "-q", "--cached", "--force", "--", f, cwd=w)
        try:
            os.remove(os.path.join(w, f))
        except OSError:
            pass
    return git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "--no-edit", cwd=w).returncode == 0


def _untrack_generated(w, tip):
    """CL71: the step's branch keeps the generated files out of git; a trunk that still tracks one (it changed it, so
    the merge took its side without a conflict) loses it in the same merge commit. True when it changed the commit."""
    left = [f for f in out("ls-files", "--", *[g.rstrip("/") for g in GENERATED], cwd=w).split()
            if f and git("cat-file", "-e", "%s:%s" % (tip, f), cwd=w).returncode != 0]
    if not left:
        return False
    git("rm", "-q", "--cached", "--", *left, cwd=w)
    return git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "--amend", "--no-edit", cwd=w).returncode == 0


def land_message(s, pid):
    """The merge commit's message: "reviewed" only when a review said `continue`; otherwise it says so
    (CR-train-reviews-4, 2026-11-30: "reviewed" was written on every merge, a review or not)."""
    rv = str(s.get("review") or "").lower()
    tail = "reviewed" if rv == "continue" else ("review said %s" % rv if rv else "no review")
    return "Land %s (%s), %s" % (s.get("part") or pid, pid, tail)


# ---------------------------------------------------------------- CL85: land never turns the trunk red
SUITE_FILE = re.compile(r"(?:^|/)test_[^/]*\.(?:py|js)$")
# measured: the owner's rule D5 (ledger, 2026-11-29) after a 20-minute test run; the full suite run on 2026-12-04
# timed each suite (scripts/run_all_tests.py writes .kit/run/tests.json; measure_limits.py suites)
SUITE_MAX_S = 600                       # the owner's rule (ledger, 2026-11-29): a suite over 10 minutes alone is refused


def suites_cmd(w, base):
    """The command that runs, in the merged tree `w`, every suite the changes since `base` touch; None: no such runner.
    kit.land_suites in .kit/config.json: a command ({base} is the trunk's commit) or "off"; default: the repo's own
    scripts/run_all_tests.py (scoped by --since, a failure rerun alone on the trunk, a suite over 10 minutes refused)."""
    c = kit_cfg().get("land_suites")
    if str(c or "").lower() == "off":
        return None
    if c:
        return str(c).replace("{base}", base)
    if os.path.isfile(os.path.join(w, "scripts", "run_all_tests.py")):
        return "%s scripts/run_all_tests.py --since %s --main %s --keep-going --max-seconds %d" % (
            sys.executable, base, base, int(kit_cfg().get("suite_max_s") or SUITE_MAX_S))
    return None


def new_suites(w, base):
    """The suite files the merged tree adds over the trunk."""
    return [f for f in out("diff", "--name-only", "--diff-filter=A", base, "HEAD", cwd=w).split() if SUITE_FILE.search(f)]


def _test_bodies(path):
    """{test name: its body, normalised} of a Python suite (ast: comments and spacing do not count)."""
    import ast
    try:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError, ValueError):
        return {}
    return {n.name: ast.dump(ast.Module(body=n.body, type_ignores=[])) for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")}


def copied_suites(w, added):
    """CL85: the added Python suites whose every test another suite of the tree already has (the same body)."""
    others = {}
    for d, _, fs in os.walk(w):
        if "/.git" in d or "/node_modules" in d:
            continue
        for f in fs:
            rel = os.path.relpath(os.path.join(d, f), w)
            if rel.endswith(".py") and SUITE_FILE.search(rel) and rel not in added:
                for b in _test_bodies(os.path.join(w, rel)).values():
                    others[b] = rel
    flagged = []
    for rel in added:
        mine = _test_bodies(os.path.join(w, rel)) if rel.endswith(".py") else {}
        if mine and all(b in others for b in mine.values()):
            flagged.append((rel, sorted({others[b] for b in mine.values()})))
    return flagged


def suites_gate(w, base, s, pid="", timeout=None):
    """CL85: (refusal or "", notes). On the merged tree `w` (HEAD) against the trunk at `base`: a step whose review said
    redirect adds no suite; every suite its changes touch passes (one red on the trunk too is not the step's: it gets
    its own step, `kit.py red`); none takes over 10 minutes alone; an added suite all of whose tests another suite has
    is flagged (notes). Main went red on 2026-11-29 because land ran only the step's own check."""
    notes, added = [], new_suites(w, base)
    if added and str(s.get("review") or "").lower() == "redirect" and not s.get("after_review"):
        return ("its review said redirect, and it adds the suite(s) %s: a step that did not fully fix lands no new test "
                "(the owner's rule, 2026-11-29); fix what it asked on its branch first (one review per step, the owner 2026-12-04)" % ", ".join(added)), notes
    for rel, where in copied_suites(w, added):
        notes.append("the new suite %s only repeats tests %s already has%s" % (rel, ", ".join(where[:3]),
                                                                               " (more)" if len(where) > 3 else ""))
    cmd = suites_cmd(w, base)
    if not cmd:
        return "", notes
    memo = os.path.join(ROOT, ".kit", "run", "tests.json")    # what each suite rests on, as its last pass here noted
    if os.path.isfile(memo):
        try:
            os.makedirs(os.path.join(w, ".kit", "run"), exist_ok=True)
            shutil.copyfile(memo, os.path.join(w, ".kit", "run", "tests.json"))
        except OSError:
            pass
    # signal: the suites' own pass or fail decides the land; 3600 s only stops a hung run, and each suite is already
    # stopped at SUITE_MAX_S
    lim = int(timeout or kit_cfg().get("land_suites_timeout_s") or 3600)
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_BREAKS_COPY", "KIT_TESTS_VERBOSE")}
    env.update(PYTHONDONTWRITEBYTECODE="1", KIT_RED_KIT=os.path.join(ROOT, ".kit", "kit.py"))
    try:
        r = subprocess.run(cmd, shell=True, cwd=w, capture_output=True, text=True, timeout=lim, env=env)
    except subprocess.TimeoutExpired:
        return "the suites its changes touch gave no answer in %d s on the merged tree" % lim, notes
    text = r.stdout + r.stderr
    red = re.findall(r"(?m)^  RED ON MAIN (\S+)$", text)
    if red:
        notes.append("red on the trunk already, not this step's (a step each on the board): " + ", ".join(red))
    failed = re.findall(r"(?m)^  FAIL (\S+)$", text)
    slow = re.findall(r"(?m)^\[FAIL\] (\S+): over \d+ s alone", text)
    if r.returncode and not failed and not slow:
        return "the suites its changes touch did not run on the merged tree (exit %d): %s" % (r.returncode, text.strip()[-300:]), notes
    if failed or slow:
        why = []
        if slow:
            why.append("over %d s alone, the limit: %s" % (int(kit_cfg().get("suite_max_s") or SUITE_MAX_S), ", ".join(slow)))
        rest = [f for f in failed if f not in slow]
        if rest:
            why.append("red merged and green on the trunk: %s" % ", ".join(rest))
        return "suite(s) its changes touch fail on the merged tree (%s)" % "; ".join(why), notes
    return "", notes


def unshallow(root):
    """TS1, the owner (via the orchestrator, 2026-12-05): a shallow clone is forbidden: tests and land never run on
    one. "" when the clone is whole, or was made whole now (`git fetch --unshallow`); else why it stays shallow."""
    r = subprocess.run(["git", "-C", root, "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != "true":
        return ""
    try:
        f = subprocess.run(["git", "-C", root, "fetch", "-q", "--unshallow", "origin"], capture_output=True, text=True,
                           timeout=900)   # signal: the fetch's own exit decides; 900 s only stops one that hangs
    except subprocess.TimeoutExpired:
        return "a shallow clone, and `git fetch --unshallow origin` gave no answer in 900 s"
    again = subprocess.run(["git", "-C", root, "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    if f.returncode == 0 and again.stdout.strip() == "false":
        return ""
    return "a shallow clone, and `git fetch --unshallow origin` failed: %s" % ((f.stderr or f.stdout).strip()[-200:] or "no reason given")


def land(pid):
    """(exit code, text). Merged on the trunk as it is now, never forced, nothing pushed on a conflict."""
    shallow = unshallow(ROOT)
    if shallow:
        return 1, "land %s: NOT LANDED: %s (a shallow clone is forbidden: TS1); run `git fetch --unshallow origin`" % (pid, shallow)
    pre = steps("--post", pid)                          # its branch, to fetch before the board is read again
    br0 = next((x.get("branch") or "" for x in (pre or []) if x["post"] == pid), "")
    _fetch(trunk())                                     # CL71: kit.py landing reads the trunk as fetched now
    if br0:
        _fetch(br0)
    got = steps("--post", pid)
    if got is None:
        return 1, "land %s: NOT LANDED: the board cannot be read here" % pid
    s = next((x for x in got if x["post"] == pid), None)
    if s is None:
        return 1, "land %s: no such step on this board" % pid
    if s.get("landed"):
        if s.get("found"):                              # CL71: its reviewed commit was on the trunk already: marked now
            return 0, "land %s: already on the trunk at %s (marked landed)%s" % (pid, str(s["landed"])[:9], (
                "; %d newer commit(s) on %s, not reviewed: %s" % (len(s["newer"]), s.get("branch"), " ".join(c[:9] for c in s["newer"][:5]))
                if s.get("newer") else ""))
        return 0, "land %s: already on the trunk" % pid
    if s["held"]:
        return 1, "land %s: NOT LANDED: %s" % (pid, s["why"])
    t, br = trunk(), s.get("branch") or ""
    if not kit_cfg().get("trunk_push"):
        return 1, "land %s: NOT LANDED: the owner has not given the permission to push %s (kit.trunk_push)" % (pid, t)
    if not br or br == t:
        return 1, "land %s: NOT LANDED: its post names no branch of its own" % pid
    for turn in range(5):
        if not _fetch(t):
            return 1, "land %s: NOT LANDED: cannot fetch origin/%s" % (pid, t)
        if not _fetch(br):
            seen = s.get("seen") or ""
            if contains(seen, "origin/" + t):
                return _record_land(pid, br, t, seen)
            return 1, "land %s: NOT LANDED: origin/%s is not there and its work is not on %s" % (pid, br, t)
        tip = out("rev-parse", "origin/" + br)
        if contains(tip, "origin/" + t):
            return _record_land(pid, br, t, tip)
        seen = s.get("seen") or ""
        new = out("rev-list", "--no-merges", tip, "^" + seen, "^origin/" + t).split() if seen and out("cat-file", "-t", seen) else []
        gen = [c for c in new if only_generated(c)]       # CL71: a manifest regenerated after the review asks for no review
        new = [c for c in new if c not in gen]
        if seen and not out("cat-file", "-t", seen):
            return 1, "land %s: NOT LANDED: the commit its review read (%s) is not on %s any more" % (pid, seen[:9], br)
        s["after_review"] = len(new)   # one review per step (the owner, 2026-12-04): commits after it land with the suites,
                                       # never a second review
        with _Tree("origin/" + t) as w:
            m = git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", *_append_driver_args(w), "merge", "-q", "--no-edit",
                    "-m", land_message(s, pid), tip, cwd=w)
            if m.returncode and _resolve_generated(w, t):
                m = m.__class__(m.args, 0, m.stdout, m.stderr)     # CL71/CL92: only generated or append files conflicted
            if m.returncode:
                files = out("diff", "--name-only", "--diff-filter=U", cwd=w).split()
                git("merge", "--abort", cwd=w)
                return 1, "land %s: NOT LANDED: conflict with %s in %s: its part merges origin/%s on %s, reruns its check, pushes, then land again" % (
                    pid, t, " ".join(files) or "?", t, br)
            if out("rev-parse", "HEAD^2", cwd=w):          # a merge commit of its own (not a fast-forward): amend it
                _untrack_generated(w, tip)
            head = out("rev-parse", "HEAD", cwd=w)
            base = out("rev-parse", "origin/" + t)
            refused, notes = suites_gate(w, base, s, pid)       # CL85: every suite its changes touch, on the two together
            if refused:
                return 1, "land %s: NOT LANDED: %s" % (pid, refused)
            for n in notes:
                print("land %s: %s" % (pid, n))
            cmd = str(s.get("check") or "").strip()
            if cmd and not cmd.lower().startswith("manual:") and head != tip:            # the trunk moved: the two together
                # signal: the check's own exit decides; 900 s only stops a check that hangs (a step's check is one
                # suite or less, and a suite is stopped at 600 s)
                lim = int(kit_cfg().get("check_timeout_s") or 900)
                rc, tail = _check(cmd, w, lim)
                if rc:
                    with _Tree(tip) as alone:
                        rc0, _ = _check(cmd, alone, lim)
                    if rc0 == 0:
                        return 1, ("land %s: NOT LANDED: its check passes on %s and fails merged with %s (exit %d): %s" % (pid, br, t, rc, tail))
                    print("land %s: its check cannot run in a bare checkout (it fails on %s alone too): not a reason to hold it" % (pid, br))
            if git("push", "origin", "%s:refs/heads/%s" % (head, t), cwd=w, timeout=300).returncode == 0:
                rc, txt = _record_land(pid, br, t, head)
                return rc, txt + ("; after its review only generated files changed (%s): not a reason to review again"
                                  % " ".join(c[:9] for c in gen) if gen else "")
        time.sleep(2 + turn)
    return 1, "land %s: NOT LANDED: %s was refused at the push 5 times: run it again" % (pid, t)


def land_all(said):
    """G1: the owner's "merge everything". Each step held only by its pending real-project run is named on the board
    first (a comment under its post, his words recorded as `land_anyway`), then every step that may land is landed, one
    by one, each through land(): nothing else it checks is skipped."""
    if not str(said or "").strip():
        return 1, "land --all: NOT LANDED: his words (--said) are required"
    _fetch(trunk())
    got = steps()
    if got is None:
        return 1, "land --all: NOT LANDED: the board cannot be read here"
    pending = [s["post"] for s in got if s.get("held_real_only")]
    lines = []
    if pending:
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "kit.py"), "landing", "--all-anyway", said],
                           capture_output=True, text=True, timeout=120, cwd=ROOT)
        try:
            noted = json.loads(r.stdout)["noted"]
        except (ValueError, KeyError):
            return 1, "land --all: NOT LANDED: the steps without a real run could not be named on the board first: %s" % (
                (r.stdout + r.stderr).strip()[-300:])
        bad = [n["post"] for n in noted if not n.get("ok")]
        if bad:
            return 1, "land --all: NOT LANDED: the board did not take the note on %s, so none lands" % ", ".join(bad)
        lines.append("land --all: named on the board first, landing without their real-project run: %s" % ", ".join(pending))
    todo = [s["post"] for s in got if not s.get("landed") and (s.get("ready") or s.get("held_real_only")
                                                               or (s.get("real_pending") and s.get("anyway") and not s.get("held")))]
    rc = 0
    for pid in todo:
        r1, t1 = land(pid)
        rc = rc or r1
        lines.append(t1)
    if not todo:
        lines.append("land --all: nothing may land now")
    return rc, "\n".join(lines)


def _record_land(pid, br, t, sha):
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "kit.py"), "landing", "--post", pid, "--mark", sha], capture_output=True,
                   text=True, timeout=60, cwd=ROOT)
    gone = []
    if not kit_cfg().get("keep_branches"):
        for b in (br, "wip/" + br, "review-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", pid)[:60]):
            if out("ls-remote", "--heads", "origin", "refs/heads/" + b) and git("push", "-q", "origin", "--delete", b).returncode == 0:
                gone.append(b)
    git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (t, t))
    # signal: its own exit decides; the timeout only stops a facts pass that hangs (0.85 s on the live board)
    f = subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "kit.py"), "facts"], timeout=300,
                       capture_output=True, text=True, cwd=ROOT)    # BT2: git writes the board at the land, every step it carried
    facts = "\n".join(ln for ln in (f.stdout or "").splitlines() if ln.strip() and not ln.startswith("facts: the board already"))
    return 0, "land %s: on %s at %s%s%s" % (pid, t, sha[:9], ("; origin dropped " + ", ".join(gone)) if gone else "",
                                           ("\n" + facts) if facts else "")


# ---------------------------------------------------------------- save
def push_base(head="HEAD"):
    """What origin already has of `head`: the parent of its oldest commit no origin branch holds (`head` itself when all
    of it is there, the empty tree when none is)."""
    new = out("rev-list", "--reverse", head, "--not", "--remotes=origin").split()
    if not new:
        return out("rev-parse", "-q", "--verify", head) or EMPTY_TREE
    return out("rev-parse", "-q", "--verify", new[0] + "^") or EMPTY_TREE


def secret_hits(base, target=None, cached=False, cwd=None):
    """[(file, line, what)]: the secret-looking values in the lines `target` (a commit or a tree; the index when `cached`)
    adds to `base`. Only added lines: what origin has already is not this save's to refuse."""
    args = ["diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0"] + (["--cached", base] if cached else [base, target])
    r = git(*args, cwd=cwd, timeout=120)
    hits, f, n = [], "", 0
    for ln in r.stdout.splitlines():
        if ln.startswith("+++ "):
            f = ln[6:] if ln.startswith("+++ b/") else ""
        elif ln.startswith("@@"):
            m = re.match(r"@@ -\S+ \+(\d+)", ln)
            n = int(m.group(1)) if m else 0
        elif ln.startswith("+") and f:
            if NOT_SECRET not in ln:
                for what, rx in VALUES:
                    if re.search(rx, ln):
                        hits.append((f, n, what))
                        break
            n += 1
    return hits


MARK_OPEN, MARK_CLOSE = re.compile(r"^<{7}(?: |$)"), re.compile(r"^>{7}(?: |$)")


def conflict_hits(base, target=None, cached=False, cwd=None):
    """CL71: [files] this save would commit with a merge's conflict markers in them: a file still unmerged in the index,
    or one whose added lines hold both a `<<<<<<<` and a `>>>>>>>` line (the save hook committed the manifest so, twice)."""
    bad = [x for x in git("diff", "--name-only", "--diff-filter=U", cwd=cwd).stdout.split() if x]
    args = ["diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0"] + (["--cached", base] if cached else [base, target])
    f, seen = "", {}
    for ln in git(*args, cwd=cwd, timeout=120).stdout.splitlines():
        if ln.startswith("+++ "):
            f = ln[6:] if ln.startswith("+++ b/") else ""
        elif ln.startswith("+") and f:
            if MARK_OPEN.match(ln[1:]):
                seen.setdefault(f, set()).add("<")
            elif MARK_CLOSE.match(ln[1:]):
                seen.setdefault(f, set()).add(">")
    bad += [x for x, m in sorted(seen.items()) if m == {"<", ">"} and x not in bad]
    return bad


def marked_files(cwd=None):
    """CL83: the files in the working tree that still hold a conflict: unmerged in the index, or changed (tracked or new)
    with both a `<<<<<<<` and a `>>>>>>>` line. Read while a merge, rebase or cherry-pick is stopped, so the refusal
    names which file blocks; it commits nothing and touches nothing."""
    root = cwd or ROOT
    bad = sorted(set(x for x in git("diff", "--name-only", "--diff-filter=U", cwd=cwd).stdout.splitlines() if x))
    cand = git("diff", "--name-only", "HEAD", cwd=cwd).stdout.splitlines()
    cand += git("ls-files", "--others", "--exclude-standard", cwd=cwd).stdout.splitlines()
    for f in sorted(set(x for x in cand if x and x not in bad)):
        fp = os.path.join(root, f)
        try:
            if not os.path.isfile(fp) or os.path.getsize(fp) > 4 * 1024 * 1024:
                continue
            with open(fp, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        if any(MARK_OPEN.match(x) for x in lines) and any(MARK_CLOSE.match(x) for x in lines):
            bad.append(f)
    return bad


def in_progress_text(op, files):
    """CL83 (CL55 + CL71): during a stopped merge nothing is committed, and a file that still holds markers is named."""
    txt = "git %s is in progress (resolve and finish it first)" % op
    if files:
        txt += "; nothing committed: " + conflict_text(files)[len("REFUSED: nothing committed: "):]
        am = _append_merger()
        kept = [f for f in files if am and hasattr(am, "is_copy") and am.is_copy(f)]
        if kept:   # G2F-CL83: the kit-copy driver kept the incoming copy (no markers, still unmerged): say so
            txt += ("; %s: the kit's own file%s, the incoming copy kept so the kit still runs (your side's changes "
                    "are not in it): once its source is resolved, copy the merged source over it, or keep it as it is, "
                    "and `git add` it" % (", ".join(kept[:6]), "" if len(kept) == 1 else "s"))
    return txt


def conflict_text(files):
    return ("REFUSED: nothing committed: %s still hold%s a merge's conflict markers (<<<<<<< ... >>>>>>>): resolve %s, "
            "then the next save commits" % (", ".join(files[:6]) + (" and %d more" % (len(files) - 6) if len(files) > 6 else ""),
                                            "s" if len(files) == 1 else "", "it" if len(files) == 1 else "them"))


def hits_text(hits):
    shown = ", ".join("%s:%d (%s)" % h for h in hits[:4]) + (" and %d more" % (len(hits) - 4) if len(hits) > 4 else "")
    return ("REFUSED: not pushed, it would carry a secret: %s. Take it out (or, if it is none, end its line with `%s`); "
            "the next save pushes" % (shown, NOT_SECRET))


def said(rc, txt):
    """The last save, for the save hook to tell the session (a refusal is never silent)."""
    path = os.path.join(ROOT, ".kit", "run", "wip-status.json")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"at": time.time(), "rc": rc, "text": txt, "told": rc == 0}, fh)
    except OSError:
        pass
    return rc, txt


STEP_FILE = os.path.join(".kit", "run", "step")
STEP_SAID = os.path.join(".kit", "run", "step-disagree.json")


def recorded_step(root=None):
    """CL50: the step this worktree is for, as recorded on disk: `.kit/run/step` (written by `kit.py launch` before
    `claude --bg`, and by `resume --role part --post`), else the post `resume --role part` marked for this branch
    (part-branch.json), else ''. Never the environment: `claude --bg` can hand the work to a warm spare process whose
    environment came from another launch (CL44's part carried M1's KIT_POST)."""
    root = root or ROOT
    try:
        with open(os.path.join(root, STEP_FILE), encoding="utf-8") as fh:
            first = (fh.read().strip().splitlines() or [""])[0].strip()
        if first:
            return first
    except OSError:
        pass
    try:
        with open(os.path.join(root, ".kit", "run", "part-branch.json"), encoding="utf-8") as fh:
            d = json.load(fh) or {}
        if d.get("post") and d.get("branch") and d["branch"] == out("symbolic-ref", "--short", "-q", "HEAD", cwd=root):
            return str(d["post"])
    except (OSError, ValueError, AttributeError):
        pass
    return ""


def write_step(root, pid):
    """CL50: record `pid` as this worktree's step (`.kit/run/step`). True when written."""
    try:
        path = os.path.join(root, STEP_FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(pid).strip() + "\n")
        return True
    except OSError:
        return False


def own_step(root=None, branch_post=""):
    """CL50: (step, note). The step recorded for this worktree wins (recorded_step, else `branch_post`, the post whose
    branch this is, when the caller knows it); KIT_POST only when nothing is recorded, or when it agrees. When the two
    disagree the note says so, once per (environment, step) pair in this worktree; afterwards it is ''."""
    root = root or ROOT
    env = str(os.environ.get("KIT_POST") or "").strip()
    rec = recorded_step(root) or str(branch_post or "").strip()
    if not rec:
        return env, ""
    if not env or env == rec:
        return rec, ""
    pair = {"env": env, "step": rec}
    path = os.path.join(root, STEP_SAID)
    try:
        with open(path, encoding="utf-8") as fh:
            if json.load(fh) == pair:
                return rec, ""
    except (OSError, ValueError):
        pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(pair, fh)
    except OSError:
        pass
    return rec, ("STEP: this session's environment names step %s (KIT_POST), but this worktree is step %s (%s): "
                 "working as %s, its saves are labelled %s. A `claude --bg` launch can start in a process made for "
                 "another launch; nothing to do (said once)." % (env, rec, STEP_FILE, rec, rec))


def part_branch():
    """This clone's branch when a part works on it (its recorded step, KIT_POST, or `resume --role part` marked it), else ''."""
    br = out("symbolic-ref", "--short", "-q", "HEAD")
    if not br or br == trunk() or br.startswith("wip/") or br in ("main", "master", "board-mirror", "kit-usage"):
        return ""
    if os.environ.get("KIT_POST") or recorded_step():
        return br
    try:
        with open(os.path.join(ROOT, ".kit", "run", "part-branch.json"), encoding="utf-8") as fh:
            return br if (json.load(fh) or {}).get("branch") == br else ""
    except (OSError, ValueError, AttributeError):
        return ""


def checkpoint_save(br):
    """A part's save: CL44's checkpoint on its step's branch, pushed there. (rc, text, fall back to wip/)."""
    kit = os.path.join(ROOT, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return 1, "", True
    try:
        r = subprocess.run([sys.executable, "-I", kit, "checkpoint", "--on-step-branch", "--push", "--message", "saved by the save hook"],
                           capture_output=True, text=True, timeout=300, cwd=ROOT)
        res = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
    except (OSError, ValueError, subprocess.SubprocessError):
        return 1, "", True
    note = (" " + res["step_note"]) if res.get("step_note") else ""      # CL50: said once, with the save
    if res.get("refused"):
        return 1, "save: %s on %s: %s%s" % ("checkpoint " + res["sha"] if res.get("sha") else "nothing committed", br, res["why"], note), False
    if res.get("pushed"):
        return 0, "save: %s on origin/%s (%s)%s" % (res.get("sha") or "HEAD", br, "a checkpoint commit" if res.get("committed") else "its commits", note), False
    if not res.get("ok"):
        return 1, "", True
    return 1, "", True                                   # committed or clean but origin did not take it: wip/ keeps it


def wip_name():
    br = out("symbolic-ref", "--short", "-q", "HEAD")
    if not br or br.startswith("wip/"):
        return ""
    if br == trunk():
        sid = os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID") or ""
        return "wip/%s-%s" % (br, re.sub(r"\W", "", sid)[-8:] or "here")
    return "wip/" + br


def _untracked(env, left=None):
    never = tuple((kit_cfg().get("guard") or {}).get("never_add") or ()) + SECRETS
    keep = []
    for f in git("ls-files", "--others", "--exclude-standard", "-z", env=env).stdout.split("\0"):
        low = f.lower()
        if not f:
            continue
        if any(fnmatch.fnmatch(low, p.lower()) or fnmatch.fnmatch(os.path.basename(low), p.lower()) for p in never):
            if left is not None and not low.startswith(".kit/"):
                left.append(f)
            continue
        try:
            if os.path.getsize(os.path.join(ROOT, f)) <= MAX_FILE:
                keep.append(f)
        except OSError:
            pass
    return keep


def _git_in_progress(cwd=None):
    """Return active git multi-step op name ('merge', 'rebase', 'cherry-pick', 'revert') if in progress, else ''."""
    for f, name in (("MERGE_HEAD", "merge"), ("REBASE_HEAD", "rebase"), ("rebase-merge", "rebase"),
                    ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert")):
        p = out("rev-parse", "--git-path", f, cwd=cwd)
        if p and os.path.exists(p if os.path.isabs(p) else os.path.join(cwd or ROOT, p)):
            return name
    return ""


def save():
    """(exit code, text). One commit on wip/<branch>: parents HEAD and the last save, so nothing is ever forced."""
    mode = str(kit_cfg().get("wip") or "auto")
    name = wip_name()
    head = out("rev-parse", "-q", "--verify", "HEAD")
    op = _git_in_progress() if mode != "off" and head else ""
    if op:                                     # CL83: before the branch test, a stopped rebase has a detached HEAD
        return said(1, "save: skipped: " + in_progress_text(op, marked_files()))
    if mode == "off" or not name or not head:
        return 0, "save: nothing (%s)" % ("kit.wip is off" if mode == "off" else "no branch here")
    left = []
    with tempfile.TemporaryDirectory(prefix="kit-wip-") as d:
        env = {"GIT_INDEX_FILE": os.path.join(d, "index")}
        if git("read-tree", "HEAD", env=env).returncode or git("add", "-u", env=env).returncode:
            return 1, "save: FAILED: could not read the working tree"
        new = _untracked(env, left)
        if new:
            git("update-index", "--add", "-z", "--stdin", env=env, data="\0".join(new) + "\0")
        tree = out("write-tree", env=env)
    if not tree:
        return 1, "save: FAILED: could not write the tree"
    marks = conflict_hits(head, tree)                          # CL71: never a commit with conflict markers in it
    if marks:
        return said(1, "save: %s" % conflict_text(marks))
    pb = part_branch() if mode != "local" else ""
    if pb:
        hits = secret_hits(push_base(head), tree)             # read here too, whatever kit.py this clone has
        if hits:
            return said(1, "save: nothing committed on %s; %s" % (pb, hits_text(hits)))
        rc, txt, fall = checkpoint_save(pb)
        if not fall:
            return said(rc, txt)
    last = out("rev-parse", "-q", "--verify", "refs/" + name)
    if tree == out("rev-parse", "HEAD^{tree}") and out("branch", "-r", "--contains", head):
        return 0, "save: nothing (all of it is committed and on origin)"
    if not (last and out("rev-parse", last + "^{tree}") == tree and contains(head, last)):
        parents = ["-p", head] + (["-p", last] if last and not contains(last, head) else [])
        msg = "wip: unfinished work on %s" % name[4:] + ("\n\nLeft out (secret-named, never saved): %s" % ", ".join(left[:20]) if left else "")
        c = out("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", tree, *parents, "-m", msg)
        if not c or git("update-ref", "refs/" + name, c).returncode:
            return 1, "save: FAILED: could not write refs/%s" % name
        last = c
    if mode == "local":
        return 0, "save: %s kept in this clone (refs/%s)" % (last[:9], name)
    hits = secret_hits(push_base(head), tree)
    if hits:
        return said(1, "save: %s kept in this clone (refs/%s); %s" % (last[:9], name, hits_text(hits)))
    lo = (" (left out: %s)" % ", ".join(left[:6])) if left else ""
    for _ in range(2):
        if git("push", "-q", "origin", "%s:refs/heads/%s" % (last, name), timeout=120, env={"KIT_WIP_PUSH": "1"}).returncode == 0:
            git("update-ref", "refs/remotes/origin/" + name, last)
            return said(0, "save: %s on origin/%s%s" % (last[:9], name, lo))
        if not _fetch(name):                                     # another clone saved there: keep its save too, under ours
            break
        theirs = out("rev-parse", "origin/" + name)
        if not theirs or contains(theirs, last):
            break
        last = out("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", last + "^{tree}", "-p", last, "-p", theirs, "-m", "wip")
        git("update-ref", "refs/" + name, last)
    return said(1, "save: %s kept in this clone; origin did not take it" % last[:9])


def wip_lines(branch):
    """What a session that continues `branch` finds saved beyond its last commit."""
    name = "wip/" + branch
    if out("ls-remote", "--heads", "origin", "refs/heads/" + name):
        _fetch(name)
    ref = next((r for r in ("refs/remotes/origin/" + name, "refs/" + name) if out("rev-parse", "-q", "--verify", r)), "")
    tip = next((r for r in ("refs/remotes/origin/" + branch, "refs/heads/" + branch) if out("rev-parse", "-q", "--verify", r)), "")
    if not ref or (tip and out("diff", "--stat", tip, ref) == ""):
        return []
    when = out("log", "-1", "--format=%cI", ref)
    what = out("diff", "--shortstat", tip, ref) if tip else ""
    return ["- unfinished work saved %s on `%s`%s: on that branch, `git restore --source %s --worktree -- .`, read the diff, then commit what holds"
            % (when[:16], ref.replace("refs/remotes/", "").replace("refs/", ""), (" (%s)" % what.strip()) if what else "", ref)]


# ---------------------------------------------------------------- CL78: a part's branch holds only its own work and main
CARRIES = "branch carries another step"            # the kind its refusals are counted under (M10's ledger)


def _step_tip(br):
    for r in ("refs/remotes/origin/" + br, "refs/heads/" + br):
        x = out("rev-parse", "-q", "--verify", r + "^{commit}")
        if x:
            return x
    return ""


def _first_parents(ref, base):
    """The commits on `ref`'s own line: its first parents, down to `base`."""
    return set(out("rev-list", "--first-parent", ref, "^" + base).split()) if ref else set()


def carried(tip, branch, own="", got=None, skip_branches=(), before=""):
    """CL81: [{post, part, branch, merge, n}] the open steps whose work `tip` TOOK in, never the part's own (CL78
    intersected both ways and refused A when B had merged or branched off A). Counted: (1) commits a merge brought in
    through a parent other than its first, that another open step's branch holds; (2) what this push adds to the
    branch above what it had published (`before`, the remote's old commit, and origin/<branch>) that another open step
    holds already: a fast-forward onto it, or a first push built on it (its own new commits no other branch can hold
    yet; B can only take A's work once A pushed it); (3) on the branch's own line, a commit another open step's post
    names as its own (its proved or reviewed commit) and what lies under it on that step's line. The branch's own line is its first parents down to the trunk, and those of its pushed and local
    refs (so a merge of its own diverged remote takes nothing). A cherry-picked commit is a new commit of the part's
    own: allowed. Landed work is on the trunk, so it is never counted. `got`: the board's steps (`kit.py landing`),
    read when not given. Same function for pre-push and `kit.py done`."""
    if not tip or not branch or branch == trunk() or branch.startswith("wip/"):
        return []
    got = steps() if got is None else got
    if not got:
        return []
    t = "origin/" + trunk() if out("rev-parse", "-q", "--verify", "refs/remotes/origin/" + trunk()) else trunk()
    mine = set(out("rev-list", tip, "^" + t).split())
    if not mine:
        return []
    skip = {branch} | {b for b in (skip_branches or ()) if b}
    line = _first_parents(tip, t)
    for b in skip:                                     # its own refs: what it pushed before is its own
        line |= _first_parents(_step_tip(b), t)
    merges = []                                        # (merge, what its other parents brought in)
    for m in out("rev-list", "--merges", tip, "^" + t).split():
        ps = out("rev-list", "--parents", "-n", "1", m).split()[1:]
        if len(ps) > 1:
            took = set(out("rev-list", *ps[1:], "^" + ps[0], "^" + t).split()) - line
            if took:
                merges.append((m, took))
    took_in = set().union(*[x for _, x in merges]) if merges else set()
    was = [x for x in (before, out("rev-parse", "-q", "--verify", "refs/remotes/origin/" + branch + "^{commit}"))
           if x and x.strip("0") and out("cat-file", "-t", x) == "commit"]
    added = set(out("rev-list", tip, "^" + t, *["^" + x for x in was]).split())        # (2)
    found = []
    for s in got:
        br = str(s.get("branch") or "")
        if s.get("landed") or not br or br in skip or s.get("post") == own or br == trunk():
            continue
        other = _step_tip(br)
        if not other:
            continue
        held = set(out("rev-list", other, "^" + t).split())
        theirs = (took_in | added) & held
        named = {x for x in (s.get("commit"), s.get("seen")) if x}
        for c in named:                                # (2) its own commit, on this branch's own line
            full = out("rev-parse", "-q", "--verify", c + "^{commit}")
            if full and full in line and full in held:
                theirs |= (_first_parents(full, t) & line)
        if not theirs:
            continue
        merge = next((m for m, x in merges if x & theirs), "")
        found.append({"post": s.get("post"), "part": s.get("part") or s.get("post"), "branch": br, "merge": merge, "n": len(theirs)})
    return found


def carried_text(found, branch, own=""):
    """The refusal, with the part's three ways out."""
    if not found:
        return ""
    f = found[0]
    what = ("merge commit %s" % f["merge"][:9]) if f["merge"] else "%d of its commit(s)" % f["n"]
    return ("REFUSED: branch %s carries step %s's unlanded work (`%s`, branch %s: %s). A part's branch holds only its own work and %s, "
            "so a reviewed step lands at once. Ways out: (1) build on %s only: `git rebase --onto origin/%s %s` or a new branch from "
            "origin/%s with your own commits cherry-picked; (2) say you need it and wait: `python3 -I .kit/kit.py ask` under %s naming %s (a step `--after` it), "
            "and build on it once it lands; (3) copy the one function you need in a commit of your own (not a merge)."
            % (branch, f["part"], f["post"], f["branch"], what, trunk(), trunk(), trunk(), f["branch"], trunk(), own or "<your step>", f["post"])
            + ("" if len(found) == 1 else " Also: %s." % ", ".join("%s (%s)" % (x["part"], x["post"]) for x in found[1:])))


def _count_refusal(kind, post, summary):
    """M10/CL78: a refusal is one fix of its kind in the ledger, written here, no model call (never fails the caller)."""
    try:
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "kit.py"), "ledger", "fix", "--kind", kind,
                        "--source", post or "?", "--summary", summary[:200]], capture_output=True, text=True, timeout=60, cwd=ROOT)
    except (OSError, subprocess.SubprocessError):
        pass


# ---------------------------------------------------------------- pre-push
def pre_push(lines):
    """(exit code, text). The owner, 2026-12-02: "Fucking kill the hook, make sure it dies": a push is never refused
    for review or for another step's work (reviews are at milestones only). The old checks stay below, unreached."""
    return 0, ""


def _pre_push_old(lines):
    t = "refs/heads/" + trunk()
    for ln in lines:
        p = ln.split()
        if len(p) == 4 and p[2] != t and p[2].startswith("refs/heads/") and p[1].strip("0"):
            br = p[2][len("refs/heads/"):]                 # CL78: a step's branch takes no other step's unlanded work
            local_br = p[0][len("refs/heads/"):] if p[0].startswith("refs/heads/") else ""
            got = steps()
            own = next((x.get("post") for x in (got or []) if x.get("branch") in (br, local_br)), "") or recorded_step()
            found = carried(p[1], br, own, got, skip_branches=(local_br,) if local_br else (), before=p[3])
            if found:
                txt = carried_text(found, br, own)
                _count_refusal(CARRIES, own or br, txt)
                return 1, "pre-push: " + txt
            continue
        if len(p) != 4 or p[2] != t:
            continue
        new, old = p[1], p[3]
        if not new.strip("0"):
            return 1, "pre-push: REFUSED: this deletes %s" % trunk()
        if old.strip("0") and out("cat-file", "-t", old) and not contains(old, new):
            return 1, "pre-push: REFUSED: this rewrites %s (what is on it would be lost): merge it instead" % trunk()
        got = steps()
        if got is None:
            print("pre-push: the board cannot be read here: the steps that wait for a review were not looked at", file=sys.stderr)
            continue
        for s in got:
            br = s.get("branch") or ""
            shas = {x for x in (s.get("seen"), s.get("commit"), out("rev-parse", "-q", "--verify", "refs/remotes/origin/" + br),
                                out("rev-parse", "-q", "--verify", "refs/heads/" + br)) if x and out("cat-file", "-t", x)}
            if s["held"] and any(contains(x, new) and not (old.strip("0") and contains(x, old)) for x in shas):
                return 1, ("pre-push: REFUSED: %s holds step %s (%s), which is not reviewed yet (%s). It lands by itself after its review: push "
                           "its branch only." % (trunk(), s.get("part") or s["post"], s["post"], s["why"]))
    return 0, ""


def redo_push(rc, txt, root=None):
    """CL89: a refused push is remembered by the kit's redo log, and the push that passes after it logs the redo (one row:
    whose fault, minutes, tokens). Best effort: never changes the push's verdict."""
    root = root or ROOT
    kit = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(kit) or os.environ.get("KIT_NO_REDO"):
        return None
    step = recorded_step(root) or (subprocess.run(["git", "-C", root, "rev-parse", "--abbrev-ref", "HEAD"],
                                                  capture_output=True, text=True).stdout.strip()) or "board"
    if rc == 0 and not glob.glob(os.path.join(root, ".kit", "run", "redo", "*.push.json")):
        return None                                    # nothing refused before: no kit call on an ordinary push
    a = [sys.executable, "-I", kit, "redo", "refused" if rc else "passed", "--cmd", "push", "--post", step]
    if rc:
        a += ["--why", str(txt or "push refused")[:400]]
    try:
        return subprocess.run(a, cwd=root, capture_output=True, text=True, timeout=30).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def setup():
    """(exit code, text): git's pre-push hook in this clone, and (CL92) the append files' merge driver: a git config
    lives in each clone, so the session start sets it in every one (install writes the .gitattributes lines)."""
    am = _append_merger()
    if am:
        am.setup(ROOT, _memory_rel(), attributes=False)
    if kit_cfg().get("pre_push") is False:
        return 0, "pre-push: off (kit.pre_push)"
    hooks = out("rev-parse", "--git-path", "hooks")
    if not hooks:
        return 1, "pre-push: not a git checkout"
    hooks = os.path.normpath(os.path.join(ROOT, hooks))
    if out("config", "core.hooksPath"):
        own = os.path.join(hooks, "pre-push")
        try:
            with open(own, encoding="utf-8", errors="replace") as fh:
                if ".kit/landing.py" in fh.read():
                    return 0, "pre-push: in the project's own hooks"
        except OSError:
            pass
        return 1, ("pre-push: NOT SET: this project keeps its hooks in %s (core.hooksPath): add this line to its pre-push: "
                   "`python3 -I .kit/landing.py pre-push`" % os.path.relpath(hooks, ROOT))
    p = os.path.join(hooks, "pre-push")
    try:
        os.makedirs(hooks, exist_ok=True)
        cur = ""
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as fh:
                cur = fh.read()
        if cur == SHIM:
            return 0, "pre-push: set"
        if cur and MARK not in cur:
            if os.path.exists(p + ".local"):
                return 1, "pre-push: NOT SET: %s and its .local are both the project's" % p
            os.rename(p, p + ".local")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(SHIM)
        os.chmod(p, 0o755)
    except OSError as e:
        return 1, "pre-push: NOT SET: %s" % e
    return 0, "pre-push: set"


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    cmd = a[0] if a else ""
    if cmd == "land" and len(a) > 1 and a[1] == "--all":
        said = a[a.index("--said") + 1] if "--said" in a[:-1] else ""
        rc, txt = land_all(said)
    elif cmd == "land" and len(a) > 1:
        rc, txt = land(a[1])
    elif cmd == "save":
        rc, txt = save()
        txt = "" if "--quiet" in a else txt
    elif cmd == "pre-push":
        rc, txt = pre_push(sys.stdin.read().splitlines())
        if txt:
            print(txt, file=sys.stderr)
        # RF1: no redo call here: pre-push runs before the remote answers (and refuses nothing since 854a059d); the
        # kit's own pushes (the stop hook's, end_session's) call `redo-push` with the push's real result
        return rc
    elif cmd == "redo-push" and len(a) > 1:
        # RF1: `landing.py redo-push <git's exit code> [git's words]`: a refused push remembered, the next one passing logged
        try:
            code = int(a[1])
        except ValueError:
            code = 1
        redo_push(code, " ".join(a[2:]) or ("push refused" if code else ""))
        return 0
    elif cmd == "setup":
        rc, txt = setup()
    elif cmd == "wip" and len(a) > 1:
        rc, txt = 0, "\n".join(wip_lines(a[1]))
    else:
        rc, txt = 2, __doc__
    if txt:
        print(txt)
    return rc


if __name__ == "__main__":
    sys.exit(main())
