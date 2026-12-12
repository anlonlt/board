#!/usr/bin/env python3
"""kitcore.landing (P3.1a): kit/landing.py moved into kitcore; the save half is kitcore/_save.py.

Work reaches the trunk once its step is complete (a milestone step: once its review says `continue`), and reaches git
while it is being done. No agent has to remember either.

    landing.py land POST          merge a complete step's branch onto the trunk (`step complete` runs it; for a milestone
                                  step, the review runs it on `continue`); it is held, with the reason said, while the
                                  step is not complete, a milestone step's review has not said `continue`, or its
                                  real-project run is pending
    landing.py save [--quiet] [--mid-turn] [--local]
                                  a snapshot of the working tree on wip/<branch>; the tree, index and branch untouched
                                  (--mid-turn: never a part's checkpoint commit; the observe hook's save, P2.3b)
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
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import contextlib
import io
import time

from kitcore import common, state, suite_lines
from kitcore import land_claims

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # .kit/ (or kit/): kitcore's parent
ROOT = os.environ.get("KIT_LANDING_ROOT") or os.environ.get("KIT_REPO_ROOT") or os.path.dirname(KIT)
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
    return common.git(*a, cwd=cwd or ROOT, timeout=timeout, input=data, env=dict(os.environ, **(env or {})))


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


_HOOKS = {"kit_main": None, "kit_globals": None}
_KITS = {}


def register_hooks(**kw):
    """P3.1a: scripts/kit.py hands its own main() here, so landing calls it in this process (no subprocess circle)."""
    for k, v in kw.items():
        if k in _HOOKS:
            _HOOKS[k] = v


def _kit_main(root=None):
    """kit.py's main(): the one that registered itself, else <root>/.kit/kit.py loaded once; None when there is none."""
    if _HOOKS["kit_main"] is not None and root in (None, ROOT):
        return _HOOKS["kit_main"]()
    f = os.path.join(root or ROOT, ".kit", "kit.py")
    if not os.path.isfile(f):
        return None
    return _kit_module(f).main


def _kit_module(f):
    if f not in _KITS:
        import importlib.util
        spec = importlib.util.spec_from_file_location("kit_for_landing_%d" % len(_KITS), f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _KITS[f] = m
    return _KITS[f]


def K(name):
    """P3.1a: one of kit.py's helpers (done's board, redo log and pieces) by name, from the kit.py that registered its
    globals (a test's patch of `kit.x` is seen), else <ROOT>/.kit/kit.py loaded once."""
    g = _HOOKS["kit_globals"]
    if g is not None:
        return g()[name]
    return getattr(_kit_module(os.path.join(ROOT, ".kit", "kit.py")), name)


def _kit(*args, root=None):
    """(exit code, stdout, stderr) of `kit.py <args>`, run in this process (P3.1a: was a subprocess)."""
    o, e = io.StringIO(), io.StringIO()
    try:
        m = _kit_main(root)
        if m is None:
            return 1, "", ".kit/kit.py is missing"
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            rc = m(list(args))
    except SystemExit as x:
        rc = x.code if isinstance(x.code, int) else 1
    except Exception as x:                               # never fails the caller: said, as a failed call
        return 1, o.getvalue(), "%s: %s" % (type(x).__name__, x)
    return rc or 0, o.getvalue(), e.getvalue()


def steps(*args):
    """What the board says of the steps' landing (`kit.py landing`), or None when it cannot be read."""
    try:
        rc, so, _ = _kit("landing", *args)
        return json.loads(so)["steps"] if rc == 0 else None
    except (OSError, ValueError, KeyError):
        return None


def not_landable(pid):
    """CA4: why a post is not in the landing list, from what the board says of it: planned, or no work on a branch yet,
    or no such post."""
    try:
        rc, so, _ = _kit("landing", "--post", pid)
        got = json.loads(so) if rc == 0 else {}
        st, br = got.get("post_status", ""), got.get("post_branch")
    except (OSError, ValueError, AttributeError):
        st, br = "", None
    if st is None:
        return "no post %s on this board" % pid
    if br == "" and not str(st).lower().startswith("planned"):
        return "NOT LANDED: post %s names no branch (its `branch` field is empty): land never takes this checkout's " \
               "branch for it; write the part's branch on the post, then land again" % pid
    if not st:
        return "not in the landing list (the board could not say why)"
    if str(st).lower().startswith("planned"):
        return "%s is planned, not complete: `kit.py done %s` first" % (pid, pid)
    return "nothing to land: its status is %s and it has no work of its own on a branch" % st


def contains(a, b):
    """b holds every commit of a."""
    return bool(a and b) and git("merge-base", "--is-ancestor", a, b).returncode == 0


# ---------------------------------------------------------------- land
def _fetch(*refs):
    # signal: git's own exit decides; 300 s only stops a fetch that hangs
    return all(git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (r, r), timeout=300).returncode == 0 for r in refs)


def _check(cmd, where, timeout, out=None, env=None):
    """(exit, the output's last 300 characters); `out` (a list) gets the whole output."""
    try:
        r = subprocess.run(cmd, shell=True, cwd=where, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, KIT_BREAKS_COPY="1", PYTHONDONTWRITEBYTECODE="1", **(env or {})))
        if out is not None:
            out.append(r.stdout + r.stderr)
        return r.returncode, (r.stdout + r.stderr).strip()[-300:]
    except subprocess.TimeoutExpired:
        return 124, "no answer in %d s" % timeout


def check_files(cmd):
    """P3.9e: the test files a step's `check` runs, when it is only a test runner over test files (`python3 -m unittest
    tests.test_x`, `python3 -m pytest tests/test_x.py -k y`, `node --test t.js`); else [] (a script, a pipe, `&&`)."""
    cmd = str(cmd or "").strip()
    if not cmd or re.search(r"[;&|<>`$()]", cmd) or not re.match(r"(?:python3?|pytest|node)\s", cmd):
        return []
    try:
        toks = shlex.split(cmd)[1:]
    except ValueError:
        return []
    files, skip = [], False
    for t in toks:
        if skip or t.startswith("-"):
            skip = t in ("-k", "-m", "-p", "--deselect")  # the next word is the option's, never a file
            continue
        t = t.split("::")[0]
        if re.search(r"(?:^|/)(?:test\w*|\w+_test)\.(?:py|js)$|(?:^|/)tests?/[\w/.-]+\.(?:py|js)$", t):
            files.append(os.path.normpath(t))
        elif t.endswith((".py", ".js")):
            return []                                    # a script, not a test file
        elif re.fullmatch(r"(?:\w+\.)*test\w*", t):
            files.append(t.replace(".", "/") + ".py")
        elif t not in ("pytest", "unittest"):
            return []                                    # a word that is neither a runner nor a test file: not only a run
    return files


def suites_ran(cmd, text):
    """P3.9e: the suites run whose output is `text` already ran every test file of `cmd`, green; its own lines (the
    verbose test names) or None. A check run again on the same tree would only repeat them (the owner, 2026-12-09:
    "If they test the same thing, they should be cut")."""
    files = check_files(cmd)
    if not files:
        return None
    passed = {os.path.normpath(n) for n in suite_lines.parse(text)["passed"]}
    own, cur = [], None
    for ln in str(text or "").splitlines():
        if ln.startswith("["):
            got = suite_lines.parse(ln)["passed"]
            cur = os.path.normpath(got[0]) if got else None
        elif cur in files:
            own.append(ln)
    return "\n".join(own) if all(f in passed for f in files) else None


class _Tree:
    """A throwaway worktree at a commit."""

    def __init__(self, rev, cwd=None):
        self.cwd = cwd
        self.d = os.path.join(tempfile.mkdtemp(prefix="kit-land-"), "w")
        self.err = git("worktree", "add", "-q", "--detach", self.d, rev, cwd=cwd).stderr.strip()

    def __enter__(self):
        return self.d

    def __exit__(self, *a):
        git("worktree", "remove", "--force", self.d, cwd=self.cwd)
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


# GC1 (the owner, 2026-12-10): no cap on re-merges: a land whose trunk moved merges again until its push is taken, each
# pass running only the suites both its own changes and the trunk's new commits reach. A conflict or a red suite ends it.


def _seed_memo(w):
    """What each suite rests on, as this clone's last passes noted it, copied into the merged tree `w` (the runner reads
    it there to pick the suites a change reaches)."""
    memo = os.path.join(ROOT, ".kit", "run", "tests.json")
    if os.path.isfile(memo) and not os.path.isfile(os.path.join(w, ".kit", "run", "tests.json")):
        try:
            os.makedirs(os.path.join(w, ".kit", "run"), exist_ok=True)
            shutil.copyfile(memo, os.path.join(w, ".kit", "run", "tests.json"))
        except OSError:
            pass


def listed_suites(w, since):
    """GC1: the suites the runner picks in the merged tree `w` for the files changed since `since` (its own --list, the
    selection a land runs), as a set of names; None when this project's suites are not the runner's (kit.land_suites)."""
    if kit_cfg().get("land_suites") or not os.path.isfile(os.path.join(w, "scripts", "run_all_tests.py")):
        return None
    _seed_memo(w)
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_BREAKS_COPY", "KIT_TESTS_VERBOSE")}
    try:   # signal: a --list runs no suite (it reads the files and the memo); the number only stops a hung one
        # signal: the runner's own exit decides (--list runs no suite); the number only stops a hung listing
        r = subprocess.run([sys.executable, "scripts/run_all_tests.py", "--list", "--keep-going", "--since", since], cwd=w,
                           capture_output=True, text=True, timeout=600, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    return {ln.split()[0] for ln in r.stdout.splitlines() if ln.split() and SUITE_FILE.search(ln.split()[0])}


def both_reach(mine, theirs):
    """GC1: the suites a re-merge runs: those both this land's changes and the trunk's new commits reach. When either
    side is not known (None), every suite the new commits reach (the runner's own --since selection)."""
    if mine is None or theirs is None:
        return None
    return sorted(set(mine) & set(theirs))


def projected_end(names, now=None, runs=1):
    """GC1: when the suites `names` should be done here, from their measured times (.kit/run/tests.json `seconds`; a
    suite never timed counts as the slowest timed one), spread over this computer's cores as the runner does."""
    try:
        with open(os.path.join(ROOT, ".kit", "run", "tests.json"), encoding="utf-8") as fh:
            memo = json.load(fh) or {}
    except (OSError, ValueError):
        memo = {}
    known = [float((memo.get(n) or {}).get("seconds") or 0) for n in names]
    worst = max([x for x in known if x] or [60.0])
    secs = [x or worst for x in known]
    j = max(1, (os.cpu_count() or 2) - 1)
    total = max(sum(secs) / j, max(secs or [0.0])) * max(1, runs) + 60   # + the merge, the push and the board's mark
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((now or time.time()) + total)), int(total)


_HELD = []                                # the land claims this process holds, released when its land ends


def take_claim(br, base, tip, w, label, said=""):
    """GC1: the land's claim, pushed first (claims/land/<branch>.json on board-mirror): its files, its suites, its projected end. (refusal
    text or "", notes). A live claim of another land of the same branch: that land lands it, this one stops, unless
    `said` holds the owner's order to take it over (D17)."""
    files = out("diff", "--name-only", "%s...%s" % (base, tip)).split()
    mine = listed_suites(w, base)
    # O5a: a runtime-dependent land runs its suites once more per other platform row
    ends, secs = projected_end(sorted(mine or ()), runs=len(PLATFORM_ROWS) if runtime_files(base, tip) else 1)
    taken, h = land_claims.claim(ROOT, land_claims.LAND, br, files=files[:200], suites=sorted(mine or ())[:200],
                                 ends=ends, seconds=secs, base=base, tip=tip, land=label, said=said)
    notes = []
    if not taken and h.get("error") and h.get("who") == "?":
        notes.append("claim: not pushed (%s): this land goes on unclaimed" % h["error"][:120])
    elif not taken:
        return ("another land of %s is running: %s since %s, projected end %s (%s): it lands this work; nothing to do "
                "here (if the owner says it died: --take-over --said \"<his words>\")" % (br, h.get("who") or "?", h.get("at") or "?",
                                                                       h.get("ends") or "?", h.get("ref") or land_claims.LAND + br)), notes, mine
    else:
        _HELD.append((br, h.get("sha")))
        if h.get("took_over"):
            notes.append("claim: took over %s's claim (projected end %s)%s" % (
                h["took_over"].get("who"), h["took_over"].get("ends"), (", the owner said: \"%s\"" % said) if said else ""))
        notes.append("claim: %s, %d file(s), %d suite(s), projected end %s" % (h.get("ref"), len(files), len(mine or ()), ends))
    for c in land_claims.claims(ROOT, land_claims.LAND):
        if c.get("key") == br:
            continue
        both = sorted(set(files) & set(c.get("files") or []))
        notes.append("beside: the land of %s (%s, projected end %s)%s" % (c.get("key"), c.get("who") or "?", c.get("ends") or "?",
                                                                           ("; both change " + ", ".join(both[:4])) if both else ""))
    return "", notes, mine


def release_post_claims(pid, root=None):
    """O5g: every fix claim a post's edits took (its `post`), released once the post lands; never fails a land."""
    try:
        for c in land_claims.claims(root or ROOT, land_claims.FIX):
            if str(c.get("post") or "") == str(pid):
                land_claims.release(root or ROOT, land_claims.FIX, c.get("key"), c.get("sha"))
    except Exception:  # noqa: BLE001
        pass


def _release_claims():
    while _HELD:
        br, sha = _HELD.pop()
        land_claims.release(ROOT, land_claims.LAND, br, sha)


# ---------------------------------------------------------------- GC1: the land records, read by `kit.py gates`
def lands_log():
    """This clone's land records (git's common folder: every worktree of the clone writes the same file)."""
    d = out("rev-parse", "--git-common-dir", cwd=ROOT)
    d = os.path.join(ROOT, d) if d else os.path.join(ROOT, ".kit", "run")
    return os.path.join(os.path.normpath(d), "kit-lands.jsonl")


_LAST = {}                                # what _land learnt for its record (the post's done time, its branch)


def write_record(what, rc, text, seconds, **extra):
    """GC1: one line per land, landed or refused: when, what, how long, its outcome's first line (the refusal's cause)."""
    first = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    row = dict(extra, at=common.now_z(), what=what, rc=int(rc),
               landed=rc == 0 and re.search(r": (?:on \S+ at [0-9a-f]{7}|already on)", first) is not None,
               line=first[:400], seconds=int(seconds))
    try:
        with open(lands_log(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    except OSError:
        pass
    return row


# ---------------------------------------------------------------- CL85: land never turns the trunk red
SUITE_FILE = re.compile(r"(?:^|/)test_[^/]*\.(?:py|js)$")
# measured: the owner's rule D5 (ledger, 2026-11-29) after a 20-minute test run; the full suite run on 2026-12-04
# timed each suite (scripts/run_all_tests.py writes .kit/run/tests.json; measure_limits.py suites)
SUITE_MAX_S = 600                       # the owner's rule (ledger, 2026-11-29): a suite over 10 minutes alone is refused


def suites_cmd(w, base, since=None):
    """The command that runs, in the merged tree `w`, every suite the changes since `since` (default `base`) touch;
    None: no such runner. kit.land_suites in .kit/config.json: a command ({base} is the commit the changes are read
    from) or "off"; default: the repo's own scripts/run_all_tests.py (scoped by --since, a failure rerun alone on the
    trunk at `base`, a suite over 10 minutes refused)."""
    c = kit_cfg().get("land_suites")
    if str(c or "").lower() == "off":
        return None
    if c:
        return str(c).replace("{base}", since or base)
    if os.path.isfile(os.path.join(w, "scripts", "run_all_tests.py")):
        return "%s scripts/run_all_tests.py --since %s --main %s --keep-going --max-seconds %d" % (
            sys.executable, since or base, base, int(kit_cfg().get("suite_max_s") or SUITE_MAX_S))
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


GATES = "kit-gates"     # DG1: a git note on a tree: the suites ran green on exactly this tree against this trunk


def gate_record(w, base, text):
    """DG1 (the owner, 2026-12-10: "Why are things being rerun?"): `done`'s suites passed on the committed tree at HEAD of
    `w` against the trunk at `base`: noted on that tree object (local, in this clone's notes). Not for a tree with work
    not committed, nor a run that was not clean."""
    v = suite_lines.parse(text)
    if v["failed"] or v["red"] or v["slow"] or v["stray"] or not v["summary"]:
        return False
    if out("status", "--porcelain", "--untracked-files=no", cwd=w):
        return False
    tree = out("rev-parse", "HEAD^{tree}", cwd=w)
    if not tree or not base:
        return False
    d = {"base": base, "summary": v["summary"], "unchecked": suite_lines.unchecked_map(text),
         "kit": common.kit_commit(ROOT) or "", "at": common.now_z()}
    return git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "notes", "--ref", GATES, "add", "-f", "-m",
               json.dumps(d, sort_keys=True), tree, cwd=w).returncode == 0


def gate_seen(w, base):
    """DG1: what `done` recorded for the tree at HEAD of `w` against the trunk at `base`, or None (land runs the suites)."""
    tree = out("rev-parse", "HEAD^{tree}", cwd=w)
    r = git("notes", "--ref", GATES, "show", tree, cwd=w) if tree else None
    if r is None or r.returncode:
        return None
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get("base") == base else None


def suites_gate(w, base, s, pid="", timeout=None, out=None, since=None, words=""):
    """CL85: (refusal or "", notes). On the merged tree `w` (HEAD) against the trunk at `base`: a step whose review said
    redirect adds no suite; every suite its changes touch passes (one red on the trunk too stops it, named: P3.1a, no
    RED post); none takes over 10 minutes alone; an added suite all of whose tests another suite has
    is flagged (notes). Main went red on 2026-11-29 because land ran only the step's own check. LQ1: `since` (a land's
    second pass, the trunk moved under it) runs only the suites the files changed since that commit reach; the runner's
    verdict is read with kitcore.suite_lines, the module that prints it."""
    notes, added = [], new_suites(w, since or base)
    if added and str(s.get("review") or "").lower() == "redirect" and not s.get("after_review"):
        return ("its review said redirect, and it adds the suite(s) %s: a step that did not fully fix lands no new test "
                "(the owner's rule, 2026-11-29); fix what it asked on its branch first (one review per step, the owner 2026-12-04)" % ", ".join(added)), notes
    for rel, where in copied_suites(w, added):
        notes.append("the new suite %s only repeats tests %s already has%s" % (rel, ", ".join(where[:3]),
                                                                               " (more)" if len(where) > 3 else ""))
    cmd = suites_cmd(w, base, since)
    if words and cmd and "run_all_tests.py" in cmd:     # LQ1 (D10): the suites named, run on the merged tree, no config edit
        cmd = "%s scripts/run_all_tests.py --keep-going --fresh %s --main %s --max-seconds %d" % (
            sys.executable, " ".join(shlex.quote(x) for x in words.split()), base, int(kit_cfg().get("suite_max_s") or SUITE_MAX_S))
    seen = gate_seen(w, base) if cmd and not words and not since else None
    if seen:                                            # DG1: one gate per change: done ran these on this very tree
        notes.append("suites: not run again: done ran them green on this very tree against %s (%s)" % (base[:9], seen.get("summary")))
        if out is not None:
            un = seen.get("unchecked") if isinstance(seen.get("unchecked"), dict) else {}
            out.append("%s\n%s\n" % (seen.get("summary") or "", "\n".join(
                suite_lines.list_line("PARTLY", n, why[len("in part: "):]) if why.startswith("in part: ") else
                suite_lines.list_line("NOT CHECKED", n, why) for n, why in sorted(un.items()))))
        return "", notes
    if not cmd:
        if str(kit_cfg().get("land_suites") or "").lower() == "off":
            notes.append("suites: off (kit.land_suites, set on purpose): no test ran on the merged tree")
            return "", notes
        # CA2 (R8, command audit 2026-12-10 § 2): never "suites: off" by absence: a land that checked nothing is refused
        return ("no suites named: this project has no scripts/run_all_tests.py and no kit.land_suites; set it in "
                ".kit/config.json (`\"land_suites\": \"<the project's test command>\"`, {base} the commit the changes are "
                "read from), or \"off\" to land with no test, said in each merge"), notes
    memo = os.path.join(ROOT, ".kit", "run", "tests.json")    # what each suite rests on, as its last pass here noted
    if os.path.isfile(memo) and not since:              # a second pass keeps what the first one learnt in `w`
        try:
            os.makedirs(os.path.join(w, ".kit", "run"), exist_ok=True)
            shutil.copyfile(memo, os.path.join(w, ".kit", "run", "tests.json"))
        except OSError:
            pass
    # signal: the suites' own pass or fail decides the land; 3600 s only stops a hung run, and each suite is already
    # stopped at SUITE_MAX_S
    lim = int(timeout or kit_cfg().get("land_suites_timeout_s") or 3600)
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_BREAKS_COPY", "KIT_TESTS_VERBOSE")}
    env.update(PYTHONDONTWRITEBYTECODE="1")
    rc, text = stream(cmd, w, lim, env)                 # LQ1: each line said as it comes (a background land shows it live)
    if rc is None:
        return "the suites its changes touch gave no answer in %d s on the merged tree" % lim, notes
    r = subprocess.CompletedProcess(cmd, rc, text, "")
    if out is not None:
        out.append(text)
    v = suite_lines.parse(text)
    red, failed, slow = v["red"], v["failed"], v["slow"]
    notes.extend(reused_notes(v))                       # DL1: what land did not run again, by name, and why
    if v["flaky"]:                                      # F1: known once (claims/flaky/ on board-mirror), said, never a block
        notes.append("flaky, not a block (claims/flaky/ on board-mirror): %s" % ", ".join(v["flaky"]))
    if red:                                             # P3.1a: the trunk red stops landing, said with its suites (no RED post)
        said = "; ".join(v["red_lines"].get(x) or ("%s fails on %s too: red on main, not this change's" % (x, trunk())) for x in red)
        return "the trunk is red already, the runner said: %s; fix it on %s first: `python3 scripts/run_all_tests.py --keep-going %s`%s" % (
            said, trunk(), " ".join(os.path.splitext(os.path.basename(x))[0] for x in red), suite_output(text, red)), notes
    if v["stray"] and not failed and not slow:
        return "the suites left files outside their own folders (the runner's [FAIL]): %s" % "; ".join(v["stray"]), notes
    if r.returncode and not failed and not slow:
        if not v["summary"] and (v["passed"] or v["not_checked"] or text.startswith("log: ")):     # the runner's, cut
            return "the test runner stopped before its SUMMARY (exit %d; %d suite(s) passed before): %s" % (
                r.returncode, len(v["passed"]), text.strip()[-300:]), notes
        if not v["summary"]:
            return "the suites its changes touch did not run on the merged tree (exit %d): %s" % (r.returncode, text.strip()[-300:]), notes
        # GC1 (`kit.py gates`, 2026-12-10): a runner exit with a clean SUMMARY (none failed, none red, none slow) refused
        # BG2 for 17 minutes and caught nothing: it landed unchanged. Said, never a refusal
        notes.append("the runner exited %d with a clean SUMMARY (%s): not a refusal (GC1)" % (r.returncode, v["summary"][:120]))
    if failed or slow:
        why = []
        if slow:
            why.append("over %d s alone, the limit: %s" % (int(kit_cfg().get("suite_max_s") or SUITE_MAX_S), ", ".join(slow)))
        rest = [f for f in failed if f not in slow]
        if rest:
            why.append("red merged and green on the trunk: %s" % ", ".join(rest))
        return "suite(s) its changes touch fail on the merged tree (%s)%s" % ("; ".join(why), suite_output(text, failed)), notes
    return "", notes


def reused_notes(v):
    """DL1 (the owner, 2026-12-12: "land that tests only what changed between the two"): the suites the change reaches
    that land did not run again, each named with why (they passed on these very files: done's merged-tree run, D22),
    and how many it did run. [] when the runner reused none."""
    if not v.get("reused"):
        return []
    return ["suites reused, not run again (D22, %d; %d run): %s: %s" % (
        len(v["reused"]), len(v.get("passed") or []) + len(v.get("failed") or []), ", ".join(v["reused"]),
        suite_lines.REUSED_WHY)]


def stream(cmd, cwd, limit, env, say=None):
    """(exit code, the whole output) of a shell command, each line printed as it comes (the owner, 2026-12-10: "The point of
    running things in background isn't just to delay having to run the same things in foreground"); (None, output so
    far) past `limit` seconds, the command stopped."""
    import threading
    say = say or (lambda ln: print(ln, end="", flush=True))
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         bufsize=1, start_new_session=True)
    got, late = [], []
    def stop():
        late.append(1)
        try:
            os.killpg(p.pid, 9)                             # the suites under the shell too
        except OSError:
            p.kill()
    t = threading.Timer(limit, stop)
    t.start()
    try:
        for ln in p.stdout:
            got.append(ln)
            try:
                say(ln)
            except (OSError, ValueError):
                pass
        rc = p.wait()
    finally:
        t.cancel()
    return (None if late else rc), "".join(got)


def suite_output(text, names, n=25):
    """O3: the runner's own lines for these failed suites (its `[FAIL]`/`[RED ON MAIN]` line and the failure under it),
    the last `n` of each: a refusal says why, never only a suite's name."""
    out, lines = [], (text or "").splitlines()
    for name in names:
        i = next((k for k, ln in enumerate(lines) if re.match(r"^\[(?:FAIL|RED ON MAIN)\] %s\b" % re.escape(name), ln)), None)
        if i is None:
            continue
        j = next((k for k in range(i + 1, len(lines)) if re.match(r"^\[|^={60}$|^SUMMARY", lines[k])), len(lines))
        block = [ln for ln in lines[i:j] if ln.strip()]
        out.append("\n".join(block[:1] + block[1:][-n:]))
    return ("\n" + "\n".join(out)) if out else ""


def unchecked_lines(text):
    """T1: what the run left not checked here, from its SUMMARY lines: ["<suite> (needs x)", "<suite> (in part: ...)"]."""
    return suite_lines.unchecked(text)


def note_lines(w, lines):
    """O5a: the merge commit at HEAD of `w` carries these lines; its new sha, or '' when nothing to say."""
    if not lines or not out("rev-parse", "-q", "--verify", "HEAD^2", cwd=w):
        return ""
    msg = out("log", "-1", "--format=%B", cwd=w).rstrip()
    git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "--amend", "--no-verify", "-m", msg,
        "-m", "\n".join(lines), cwd=w)
    return out("rev-parse", "HEAD", cwd=w)


def note_unchecked(w, lines):
    """T1: the merge commit at HEAD of `w` names what was not checked here; its new sha, or '' when nothing to say."""
    if not lines or not out("rev-parse", "-q", "--verify", "HEAD^2", cwd=w):
        return ""
    msg = out("log", "-1", "--format=%B", cwd=w).rstrip()
    git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "--amend", "--no-verify", "-m", msg,
        "-m", "Not checked here: " + "; ".join(lines), cwd=w)
    return out("rev-parse", "HEAD", cwd=w)


NOTES = "kit-tests"     # the runner's notes on trunk commits; F2 adds "owed": {suite: why} on each land's merge


def owed_read(ref):
    """F2: (the suites owed on the trunk at `ref`: {suite: why}, the commit that says so). The newest landed note with an
    "owed" key on the trunk's first-parent line holds the whole debt; ({}, "") when none says any."""
    # signal: git's own exit decides; the number only stops a git hung on the network
    git("fetch", "-q", "origin", "+%s:refs/notes/%s" % (common.remote_ref("refs/notes/" + NOTES), NOTES), timeout=30)
    for sha in out("rev-list", "--first-parent", "-n", "200", ref).split():
        r = git("notes", "--ref", NOTES, "show", sha)
        if r.returncode:
            continue
        try:
            d = json.loads(r.stdout)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("owed"), dict):
            return dict(d["owed"]), sha
    return {}, ""


def owed_write(sha, owed, since=""):
    """F2: the debt as it stands after this land, on its merge commit (the note's other keys kept), pushed. '' or why
    not pushed (said, never a reason to undo the land)."""
    r = git("notes", "--ref", NOTES, "show", sha)
    try:
        d = json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        d = {}
    d = d if isinstance(d, dict) else {}
    d["owed"] = dict(sorted(owed.items()))
    if since:
        d["owed_since"] = since
    git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "notes", "--ref", NOTES, "add", "-f", "-m",
        json.dumps(d, sort_keys=True), sha)
    # signal: git's own exit decides; the number only stops a git hung on the network
    p = git("push", "-q", "origin", "refs/notes/%s:%s" % (NOTES, common.remote_ref("refs/notes/" + NOTES)), timeout=60)
    return "" if p.returncode == 0 else ("the owed note is on %s here, not pushed: %s" % (sha[:9], (p.stderr or "").strip()[-160:]))


def owed_gate(w, base, owed, ran=None):
    """F2 (the owner, 2026-12-10: "a suite this runtime cannot run is owed, not a reason to wait"): the suites owed on the
    trunk run on the merged tree `w` with the rest. (still owed {suite: why}, notes). Green clears one; not runnable here
    it stays owed; red stays owed, named with the commits since it was owed (where its break is), never this land's
    block: it is not this change's."""
    if not owed or not os.path.isfile(os.path.join(w, "scripts", "run_all_tests.py")):
        return dict(owed), []
    have = [n for n in owed if os.path.isfile(os.path.join(w, n))]
    gone = [n for n in owed if n not in have]
    notes = ["owed suite gone from the tree, cleared: %s" % ", ".join(gone)] if gone else []
    if not have:
        return {}, notes
    words = " ".join(shlex.quote(os.path.basename(n)) for n in have)
    cmd = "%s scripts/run_all_tests.py --keep-going --fresh %s --main %s --max-seconds %d" % (
        sys.executable, words, base, int(kit_cfg().get("suite_max_s") or SUITE_MAX_S))
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_BREAKS_COPY", "KIT_TESTS_VERBOSE")}
    env.update(PYTHONDONTWRITEBYTECODE="1")
    # signal: the suites' own pass or fail decides the land; 3600 s only stops a hung run, each suite already stopped at SUITE_MAX_S
    rc, text = stream(cmd, w, int(kit_cfg().get("land_suites_timeout_s") or 3600), env)
    if ran is not None:
        ran.append(text or "")
    v = suite_lines.parse(text or "")
    left, paid = {}, []
    for n in have:
        if n in v["passed"]:
            paid.append(n)
        elif n in v["failed"] or n in v["red"] or n in v["slow"]:
            left[n] = "red here, owed since %s" % owed[n] if not str(owed[n]).startswith("red here") else owed[n]
            notes.append("owed suite %s is red on the merged tree: not this change's; its break is among the commits "
                         "since it was owed (%s)" % (n, owed[n]))
        else:
            left[n] = owed[n]
    if paid:
        notes.append("owed suite(s) run here and green, cleared: %s" % ", ".join(paid))
    return left, notes


def unshallow(root):
    """TS1, the owner (via the orchestrator, 2026-12-05): a shallow clone is forbidden: tests and land never run on
    one. "" when the clone is whole, or was made whole now (`git fetch --unshallow`); else why it stays shallow."""
    return common.ensure_full_history(root)


def merged_check(s, w, tip, head, pid, br, t, suites_text=""):
    """P3.1h (audit 2 round 2, R2): when the trunk moved (the merge is not the branch's tip), the post's own `check`
    runs again on the merged tree `w`; red there and green on the branch alone refuses the land. Red on the branch alone
    too: it cannot run in a bare checkout, said and not a reason to hold it. A `manual:` check is not rerun. ''|refusal"""
    cmd = str(s.get("check") or "").strip()
    if not cmd or cmd.lower().startswith("manual:") or head == tip:
        return ""
    if suites_ran(cmd, suites_text) is not None:        # P3.9e: the suites just ran its files green on this same tree
        print("land %s: its check's suites passed merged just above: not run again" % pid)
        return ""
    # signal: the check's own exit decides; check_timeout_s (900 s) only stops a check that hangs
    lim = int(kit_cfg().get("check_timeout_s") or 900)
    rc, tail = _check(cmd, w, lim)
    if not rc:
        return ""
    with _Tree(tip) as alone:
        rc0, _ = _check(cmd, alone, lim)
    if rc0 == 0:
        return "land %s: NOT LANDED: its check passes on %s and fails merged with %s (exit %d): %s" % (pid, br, t, rc, tail)
    print("land %s: its check cannot run in a bare checkout (it fails on %s alone too): not a reason to hold it" % (pid, br))
    return ""


def _board_posts():
    """The board's posts for the landing's memory batch; None when the board cannot be read (said by the caller)."""
    try:
        from kitcore import steps as _st
        return _st._all_posts() or None
    except Exception:                                    # never fails a land: found work is only recorded
        return None


def _board_parts(posts=None):
    """Every step's part on the board (found work naming one has its home); () when the board cannot be read."""
    posts = _board_posts() if posts is None else posts
    return {str(q.get("part")) for k, q in (posts or {}).items()
            if isinstance(q, dict) and not str(k).startswith("_") and q.get("part")} or ()


def land_record(w, s, pid, base, tip, parts=(), posts=None):
    """P4.0 (M10, M19; audit 1): the landing's one batch in the memory, written in the merged tree `w` before the push
    and committed there (P4.1: the ledger is written at land): the post's `fixes` (`<kind>: <what was broken>`) and each
    branch commit's `Fix-kind:` line, one fix of its kind each (`ledger.record_fix`, once per source); each line of
    found work no step holds (`sessions.found_work`), an observation with its post. Never refuses the land: (lines, sha
    of the memory commit or "")."""
    from kitcore import memory as _mem
    from kitcore import sessions as _ses
    led = _mem._load_ledger_mod()
    if led is None or not hasattr(led, "record_fix"):
        return [], ""
    md = os.path.join(w, _memory_rel())
    if not led.has_ledger(md):
        return [], ""
    said, wrote = [], False
    fixes = []
    v = str(s.get("fixes") or "").strip()
    if v and v.lower() not in ("none", "no", "-", "(none)"):
        kind, _, what = v.partition(":")
        fixes.append((kind, what.strip() or v, pid) if what.strip() else None)
    log = out("log", "--no-merges", "--format=%H%x1f%B%x1e", "%s..%s" % (base, tip), cwd=w) if base and tip else ""
    named, unnamed = led.commit_fixes(log)
    fixes += [(k, subj, "commit " + sha[:9]) for sha, k, subj in named]
    for f in fixes:
        if f is None:
            said.append("fixes: not recorded: write it `<kind>: <what was broken>`")
            continue
        r = led.record_fix(md, f[0], f[1], f[2])
        if r.get("error"):
            said.append("fixes: not recorded: %s" % r["error"])
        elif not r.get("existing"):
            wrote = True
            said.append("recorded %s, one fix of kind %r (%s)" % (r["entry"]["id"], led.kind_key(f[0]), f[2]))
    said += ["commit %s says it fixes a bug without its kind (`Fix-kind: <kind>` in its message next time)" % sha[:9]
             for sha, _ in unnamed[:3]]
    known = {e["id"].upper() for e in led.load_entries(md)} | {e["id"].upper() for e in led.load_archive(md)}
    have = {(e.get("source"), e.get("summary")) for e in led.load_entries(md)}
    for row in (_ses.found_work(s, parts, known) if parts else []):   # no board read: nothing can be told planned
        summary = "found work (%s): %s" % (row["why"], row["line"])[:300]
        if (pid, summary) in have:
            continue
        r = led.observe(md, summary, source=pid, theme="found work")
        if isinstance(r, dict) and not r.get("error"):
            wrote = True
            said.append("found work with no step recorded as %s: %s" % ((r.get("entry") or {}).get("id", "an observation"), row["line"][:100]))
    from kitcore import pillars as _pillars
    c = s.get("contribution")
    if isinstance(c, dict) and c.get("pillar"):          # P5.2: what the step added, on its pillar's lines
        try:
            if _pillars.record(md, pid, c):
                wrote = True
                said.append("contribution recorded on pillar %s (%s): %s" % (c["pillar"], c.get("kind"), c.get("what")))
        except Exception as e:  # noqa: BLE001 - said, never refuses the land
            said.append("the contribution could not be recorded: %s" % e)
    from kitcore import distil as _distil
    try:                                                 # P4.1: the memory's flow, after every landing (D8)
        flow = _distil.run(md, posts=posts)
    except Exception as e:  # noqa: BLE001 - said, never refuses the land
        flow = {"wrote": False, "proposed": [], "said": ["the memory's flow could not run: %s" % e]}
    said += flow["said"]
    wrote = wrote or flow["wrote"]
    try:                                                 # LF2: the short numbers, given here, on the merged tree
        nums = led.number_pending(md)
    except Exception as e:  # noqa: BLE001 - said, never refuses the land
        nums = {}
        said.append("the new entries could not be numbered: %s (they keep their written ids)" % e)
    if nums:
        wrote = True
        said.append("numbered %s" % ", ".join("%s as %s" % kv for kv in sorted(nums.items(), key=lambda kv: kv[1])))
    if not wrote:
        return said, ""
    git("add", "-A", "--", _memory_rel(), cwd=w)
    msg = "memory: %s's fixes and found work, recorded at its landing (P4.0)" % pid
    if flow.get("proposed"):
        msg += "\n\nproposed: %s (P4.1; the owner keeps or vetoes each)" % ", ".join(flow["proposed"])
    if flow.get("pillars"):
        msg += "\n\npillars: %s (P5.3; applied, the owner vetoes with `kit.py pillars veto <key>`)" % ", ".join(flow["pillars"])
    c = git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "--no-verify", "-m", msg, cwd=w)
    return said, (out("rev-parse", "HEAD", cwd=w) if c.returncode == 0 else "")


def _moved(t, base):
    """GC1: after a refused push, why not to merge again ("" : the trunk moved, merge again). A refusal with the trunk
    where it was is not a race (a hook, a permission): said, never retried."""
    if not _fetch(t):
        return "the push to %s was refused and origin/%s cannot be fetched now" % (t, t)
    if out("rev-parse", "origin/" + t) == base:
        return "the push to %s was refused, and the trunk did not move: not a race" % t
    return ""


def _pass_gate(w, base, s, pid, ran, since, mine):
    """GC1: the suites of one pass. The first: every suite its changes reach (CL85). A re-merge (`since`, the trunk
    moved): only those both its changes and the trunk's new commits reach; none when they share none."""
    if not since:
        return suites_gate(w, base, s, pid, out=ran)
    both = both_reach(mine, listed_suites(w, since))
    if both is None:                                    # not known: every suite the new commits reach (the runner's)
        return suites_gate(w, base, s, pid, out=ran, since=since)
    if not both:
        ran.append("SUMMARY: 0 passed, 0 failed: no suite both changes reach\n")
        return "", ["re-merge: no suite both its changes and the trunk's new commits reach: none run"]
    refused, notes = suites_gate(w, base, s, pid, out=ran, since=since, words=" ".join(both))
    return refused, ["re-merge: the suites both changes reach: " + ", ".join(both)] + notes


def _loop_guard():
    from kitcore import loop_guard
    return loop_guard


def _loop_breaker(pid, br, t, cmd, fetch=False):
    """LG4: the breaker's refusal for this land or step complete, or None (`fetch`: the two heads read as on origin
    now; land fetched them already). Its heads are kept for the record."""
    lg = _loop_guard()
    if lg.off():
        return None
    if fetch:
        _fetch(t, br)
    bh, th = lg.heads(ROOT, br, t)
    _LAST["guard"] = (bh, th)
    why = lg.refusal(ROOT, pid, bh, th, cmd)
    if why:
        _LAST["breaker"] = True
    return why


def _loop_record(pid, cmd, rc, txt, heads=None):
    """LG4: one row of how this land, done or step complete ended on its heads; the breaker's opening said once on the
    post (R21). A refusal the breaker made itself, or one before the merge (no heads), is not counted."""
    hs = heads or (None if _LAST.get("breaker") else _LAST.get("guard"))
    if not hs:
        return None
    lg = _loop_guard()
    first = next((ln for ln in str(txt or "").splitlines() if ln.strip()), "")
    st = lg.record(ROOT, pid, cmd, rc == 0, hs[0], hs[1], why=first)
    if st and st.get("opened"):
        try:
            from kitcore import steps as _steps
            _steps._board_write("update", "posts", pid, {"breaker": lg.opened_note(pid, st, cmd)})
        except Exception:  # noqa: BLE001 - the post not written is said by the refusal itself, every time
            pass
    return st


def land(pid, said=""):
    """(exit code, text). Merged on the trunk as it is now, never forced, nothing pushed on a conflict. D13: lands run side
    by side (no lock): when the trunk moved under one, it merges again and runs only what both changes reach. GC1: its
    claim first (claims/land/<branch>.json on board-mirror), released at the end, and one record of how it went (`kit.py gates`)."""
    t0 = time.time()
    _LAST.clear()
    try:
        rc, txt = _land(pid, said)
    finally:
        _release_claims()
    _loop_record(pid, "land", rc, txt)
    write_record(pid, rc, txt, time.time() - t0, post=pid, branch=_LAST.get("branch") or "", done_at=_LAST.get("done_at") or "",
                 passes=_LAST.get("passes") or 0, **({"said": said} if said else {}))
    return rc, txt


def _land(pid, said=""):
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
        return 1, "land %s: %s" % (pid, not_landable(pid))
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
    stop = _loop_breaker(pid, br, t, "land")            # LG4: the same refusal on the same heads: no merge, no suite
    if stop:
        return 1, "land %s: NOT LANDED: %s" % (pid, stop)
    # P3.1a: (1) the whole history, above; (2) the review, in the board's `held`; (3) one merge, no retry loop;
    # (4) git verifies it on the trunk; (5) the post written through the board (kit.py landing --mark, board_store);
    # (6) the merged branch deleted (_record_land)
    if not _fetch(t):
        return 1, "land %s: NOT LANDED: cannot fetch origin/%s: `git fetch origin %s`" % (pid, t, t)
    if not _fetch(br):
        seen = s.get("seen") or ""
        if contains(seen, "origin/" + t):
            return _record_land(pid, br, t, seen)
        return 1, "land %s: NOT LANDED: origin/%s is not there and its work is not on %s: `git push origin %s`" % (pid, br, t, br)
    tip = out("rev-parse", "origin/" + br)
    if contains(tip, "origin/" + t):
        return _record_land(pid, br, t, tip)
    seen = s.get("seen") or ""
    new = out("rev-list", "--no-merges", tip, "^" + seen, "^origin/" + t).split() if seen and out("cat-file", "-t", seen) else []
    gen = [c for c in new if only_generated(c)]       # CL71: a manifest regenerated after the review asks for no review
    new = [c for c in new if c not in gen]
    if seen and not out("cat-file", "-t", seen):
        return 1, "land %s: NOT LANDED: the commit its review read (%s) is not on %s any more: `git push origin %s`" % (pid, seen[:9], br, br)
    s["after_review"] = len(new)   # one review per step (the owner, 2026-12-04): commits after it land with the suites,
                                   # never a second review
    owed, _ = owed_read("origin/" + t)                  # F2: what earlier lands could not run, run here with the rest
    still, onotes = dict(owed), []
    prow, pclear = {}, {}                               # O5a: what the other platform rows owe after this land
    pr = s.get("proof") if isinstance(s.get("proof"), dict) else {}
    _LAST.update(branch=br, done_at=pr.get("at") or "")                # GC1: its done's time, for the record
    with _Tree("origin/" + t) as w:
        since, attempt, mine = None, 0, None
        while True:                                     # GC1: the trunk moved under the gate: merge again, no cap
            second = attempt > 0
            attempt += 1
            _LAST["passes"] = attempt
            if second:
                git("reset", "-q", "--hard", "origin/" + t, cwd=w)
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
            ran = []
            if not second:                              # GC1: the claim first: files, suites, projected end
                refused, cnotes, mine = take_claim(br, base, tip, w, "land " + pid, said)
                for n in cnotes:
                    print("land %s: %s" % (pid, n), flush=True)
                if refused:
                    return 0, "land %s: not landed by this call: %s" % (pid, refused)
            # CL85: every suite its changes touch, on the two together; GC1: a re-merge, only what both changes reach
            refused, notes = _pass_gate(w, base, {} if second else s, pid, ran, since, mine)
            if refused:
                return 1, "land %s: NOT LANDED%s: %s" % (pid, " (second pass, on the trunk that moved)" if second else "", refused)
            if not second:
                still, onotes = owed_gate(w, base, owed)
            still.update(suite_lines.unchecked_map("".join(ran)))      # F2: what this pass could not run here
            for n in notes + onotes:
                print("land %s: %s" % (pid, n))
            merged = head
            head = note_unchecked(w, unchecked_lines("".join(ran))) or head     # T1: what this runtime could not check
            if not second:                              # O5a: the other platform rows, owed, never a block
                prow, pclear, plines = platform_owed_run(w, base, since, runtime_files(base, tip), "".join(ran))
                for n in plines:
                    print("land %s: %s" % (pid, n), flush=True)
                head = note_lines(w, plines) or head
            if not second:                              # its check ran on the first merged tree; the suites cover the rest
                refused = merged_check(s, w, tip, head, pid, br, t, "".join(ran))  # P3.1h (R2): its own check, on the two together
                if refused:
                    return 1, refused
            bp = _board_posts()
            said, mem = land_record(w, s, pid, base, tip, parts=_board_parts(bp or {}), posts=bp)
            if bp is None:                              # R8: said, never a quiet skip
                said = said + ["the board could not be read: found work not matched, pillars not distilled this time"]
            for n in said:                              # P4.0: its fixes and found work, in the ledger, one batch
                print("land %s: %s" % (pid, n))
            head = mem or head
            # signal: git's own exit decides; the number only stops a git hung on the network (a push of a whole landing)
            p = git("push", "origin", "%s:refs/heads/%s" % (head, t), cwd=w, timeout=300)
            if not p.returncode:
                break
            moved = _moved(t, base)
            if moved:
                return 1, "land %s: NOT LANDED: %s (nothing pushed): %s" % (pid, moved, (p.stderr or "").strip()[-200:])
            print("land %s: origin/%s moved while it merged (now %s): merged again (pass %d), running only the suites both "
                  "changes reach" % (pid, t, out("rev-parse", "--short", "origin/" + t), attempt + 1), flush=True)
            since = merged
    _fetch(t)
    if not contains(head, "origin/" + t):
        return 1, "land %s: NOT LANDED: the push was taken but origin/%s does not hold %s: `git fetch origin %s`" % (pid, t, head[:9], t)
    if still or owed:                                   # F2: the debt as it stands now, on the merge
        said = owed_write(head, still)
        print("land %s: %s" % (pid, said or ("owed to the next land that can run them: %s" % "; ".join(
            "%s (%s)" % kv for kv in sorted(still.items())) if still else "owed suites: none left")))
    if prow or any(pclear.values()):                    # O5a: each platform's debt, for its next session (O5b)
        prior = platform_owed_read("origin/" + t)
        debt = platform_owed_merge(prior, prow, pclear)
        if debt != prior:
            print("land %s: %s" % (pid, platform_owed_write(head, debt) or "owed by platform: %s" % (
                "; ".join("%s %d" % (r, len(s)) for r, s in debt.items()) or "none left")))
    release_post_claims(pid)                            # O5g: the fix claims its edits took end with its land
    state.forget()                                      # what was read before the push is read again (facts, below)
    rc, txt = _record_land(pid, br, t, head)
    return rc, txt + ("; after its review only generated files changed (%s): not a reason to review again"
                      % " ".join(c[:9] for c in gen) if gen else "")


# L1 (the owner, 2026-12-10: "the trunk moves only through land; a PR is not a second record"): work with no post
# (a cleanup branch, a fix done in chat) lands the same way as a step: merged on the trunk as it is now, the runner's
# own selection on the merged tree (suites_gate), one push. Rule 6: a change that behaves differently by runtime lands
# only with the verdict of an independent session on another runtime, named in the merge commit beside the gate.
RUNTIME_PATHS = ("kit/hooks/", "kit/hook.py", "kit/handover.py", "kit/kitcore/platform.py", "kit/kitcore/probe.py", "install.py",
                 "kit/board/", "kit/claude/", "kit/up", ".claude/settings.json")


# O5a (D25: a change lands on the platform it was built on and owes its equivalent on the others, never a block):
# a runtime-dependent land runs the suites it reaches once more under each other platform row; a suite red there that
# passed here is owed on that row, in the merge commit and in the runner's note (key "owed_platform"), for that
# platform's next session (resume, O5b). A later land whose run under that row passes it clears it.
PLATFORM_ROWS = ("web", "cli", "agy")


def platform_here():
    from kitcore import platform as _pl
    try:
        return _pl.matrix_row()
    except Exception:  # noqa: BLE001
        return "cli"


def platform_owed_run(w, base, since, rt, text_here, here=None, run=None, words=""):
    """({row: {suite: why}} owed, {row: [suites passed under it]}, merge-body lines). Nothing when no runtime file.
    `words`: the suites the land was told to run (D10), run by name under each row as well."""
    if not rt:
        return {}, {}, []
    cmd = suites_cmd(w, base, since)
    if not cmd or "run_all_tests.py" not in cmd:
        return {}, {}, []
    if str(words or "").strip():
        cmd = "%s scripts/run_all_tests.py --keep-going %s --main %s --max-seconds %d" % (
            sys.executable, " ".join(shlex.quote(x) for x in str(words).replace(",", " ").split()), base,
            int(kit_cfg().get("suite_max_s") or SUITE_MAX_S))
    here = here or platform_here()
    if run is None:
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_BREAKS_COPY", "KIT_TESTS_VERBOSE")}
        env.update(PYTHONDONTWRITEBYTECODE="1")
        # signal: each suite stops at SUITE_MAX_S; the number only stops a hung run
        run = lambda c: stream(c, w, int(kit_cfg().get("land_suites_timeout_s") or 3600), env)  # noqa: E731
    passed_here = set(suite_lines.parse(text_here or "")["passed"])
    owed, cleared, lines = {}, {}, []
    for row in [r for r in PLATFORM_ROWS if r != here]:
        _, text = run("%s --platform %s" % (cmd, row))
        v = suite_lines.parse(text or "")
        bad = sorted(n for n in set(v["failed"]) | set(v["red"]) if n in passed_here)
        cleared[row] = sorted(v["passed"])
        if bad:
            owed[row] = {n: "red under %s, passed under %s (on %s)" % (row, here, base[:9]) for n in bad}
            lines.append("Owed on %s (D25, never a block): %s" % (row, ", ".join(bad[:6]) + (" ..." if len(bad) > 6 else "")))
    return owed, cleared, lines


OWED_BRANCH = "kit-owed"   # O5a: the per-platform debt as a branch too: a web proxy refuses refs/notes, not branches


def platform_owed_fetch():
    """The debt by platform from origin (the kit-owed branch and the notes), for a later read that fetches nothing:
    `kit.py start` makes it, as it makes resume's other fetches (P3.2c: resume writes nothing)."""
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (OWED_BRANCH, OWED_BRANCH), timeout=30)
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    git("fetch", "-q", "origin", "+refs/notes/%s:refs/notes/%s" % (NOTES, NOTES), timeout=30)


def _owed_branch_read(fetch=True):
    if fetch:
        # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
        git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (OWED_BRANCH, OWED_BRANCH), timeout=30)
    r = git("show", "refs/remotes/origin/%s:owed_platform.json" % OWED_BRANCH)
    try:
        d = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        d = None
    return {k: dict(v) for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else None


def _owed_branch_write(debt, tries=3):
    """One commit on kit-owed holding owed_platform.json, pushed, never forced; '' or why not."""
    body = json.dumps(debt, sort_keys=True, indent=1) + "\n"
    for _ in range(tries):
        # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
        git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (OWED_BRANCH, OWED_BRANCH), timeout=30)
        parent = out("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % OWED_BRANCH)
        blob = subprocess.run(["git", "-C", ROOT, "hash-object", "-w", "--stdin"], input=body, capture_output=True,
                              text=True).stdout.strip()
        tree = subprocess.run(["git", "-C", ROOT, "mktree"], input="100644 blob %s\towed_platform.json\n" % blob,
                              capture_output=True, text=True).stdout.strip()
        if not (blob and tree):
            return "could not write the kit-owed commit"
        c = git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", tree,
                *(["-p", parent] if parent else []), "-m", "owed by platform")
        sha = c.stdout.strip()
        # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
        p = git("push", "-q", "origin", "%s:refs/heads/%s" % (sha, OWED_BRANCH), timeout=60)
        if p.returncode == 0:
            return ""
    return "kit-owed not pushed"


def platform_owed_read(ref, fetch=True):
    """{row: {suite: why}}: what each platform owes on the trunk at `ref`: the kit-owed branch, else the newest note.
    `fetch=False`: what this clone already holds (resume, which writes nothing)."""
    got = _owed_branch_read(fetch)
    if got is not None:
        return got
    if fetch:
        # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
        git("fetch", "-q", "origin", "+refs/notes/%s:refs/notes/%s" % (NOTES, NOTES), timeout=30)
    for sha in out("rev-list", "--first-parent", "-n", "200", ref).split():
        r = git("notes", "--ref", NOTES, "show", sha)
        if r.returncode:
            continue
        try:
            d = json.loads(r.stdout)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("owed_platform"), dict):
            return {k: dict(v) for k, v in d["owed_platform"].items() if isinstance(v, dict)}
    return {}


def platform_owed_merge(prior, owed, cleared):
    """The debt per row after this land: what passed under a row clears it there, the new reds are added."""
    out_ = {row: {n: why for n, why in suites.items() if n not in set(cleared.get(row) or [])}
            for row, suites in (prior or {}).items()}
    for row, suites in (owed or {}).items():
        out_.setdefault(row, {}).update(suites)
    return {row: dict(sorted(s.items())) for row, s in sorted(out_.items()) if s}


def platform_owed_write(sha, debt):
    """The per-row debt on the merge's note (its other keys kept), pushed; '' or why not pushed."""
    r = git("notes", "--ref", NOTES, "show", sha)
    try:
        d = json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        d = {}
    d = d if isinstance(d, dict) else {}
    d["owed_platform"] = debt
    git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "notes", "--ref", NOTES, "add", "-f", "-m",
        json.dumps(d, sort_keys=True), sha)
    # signal: git's own exit decides; the number only stops a git hung on the network
    # signal: git's own exit decides; the timeout only stops a fetch or push that hangs
    p = git("push", "-q", "origin", "refs/notes/%s:refs/notes/%s" % (NOTES, NOTES), timeout=60)
    b = _owed_branch_write(debt)
    return "" if (p.returncode == 0 or not b) else ("the per-platform debt is on %s here, not pushed (%s)" % (sha[:9], b))


def runtime_files(base, tip):
    """The files between the trunk and the branch that behave differently by runtime (rule 6)."""
    files = out("diff", "--name-only", "%s...%s" % (base, tip)).split()
    return [f for f in files if any(f == r or f.startswith(r) for r in RUNTIME_PATHS)]


def land_branch(br, verified_by="", title="", post="", suites="", said=""):
    """(exit code, text): `kit.py land --branch <br> [--post <job>]`. Never forced; nothing pushed on a conflict or a
    red suite. T1: `post` names the job this work is: once landed it is marked, in Done (a board that cannot be
    reached is said, never a reason to undo the land). D13: lands run side by side; a moved trunk is merged again. GC1:
    its claim first, the branch deleted once landed (kit.keep_branches keeps it), one record of how it went."""
    t0 = time.time()
    _LAST.clear()
    try:
        rc, txt = _land_branch(br, verified_by, title, post, suites, said)
    finally:
        _release_claims()
    write_record("--branch " + br, rc, txt, time.time() - t0, branch=br, post=post or "", passes=_LAST.get("passes") or 0,
                 **({"said": said} if said else {}))
    return rc, txt


def _land_branch(br, verified_by="", title="", post="", suites="", said=""):
    shallow = unshallow(ROOT)
    if shallow:
        return 1, "land --branch %s: NOT LANDED: %s (a shallow clone is forbidden: TS1)" % (br, shallow)
    t = trunk()
    if not br or br == t:
        return 1, "land --branch: NOT LANDED: name a branch other than the trunk (%s)" % t
    if not kit_cfg().get("trunk_push"):
        return 1, "land --branch %s: NOT LANDED: the owner has not given the permission to push %s (kit.trunk_push)" % (br, t)
    if not _fetch(t):
        return 1, "land --branch %s: NOT LANDED: cannot fetch origin/%s" % (br, t)
    if not _fetch(br):
        return 1, "land --branch %s: NOT LANDED: origin/%s is not there: `git push origin %s`" % (br, br, br)
    tip, base = out("rev-parse", "origin/" + br), out("rev-parse", "origin/" + t)
    if contains(tip, "origin/" + t):
        gone = drop_branch(br)
        return 0, "land --branch %s: already on %s%s" % (br, t, ("; " + gone) if gone else "")
    rt = runtime_files(base, tip)
    owed, _ = owed_read("origin/" + t)                  # F2: what earlier lands could not run, run here with the rest
    prow, pclear = {}, {}                               # O5a
    still = dict(owed)
    with _Tree("origin/" + t) as w:
        msg = "Land %s%s" % (br, (": " + title.strip()) if title.strip() else "")
        since, gates, attempt, mine = None, [], 0, None
        while True:                                     # GC1: the trunk moved under the gate: merge again, no cap
            second = attempt > 0
            attempt += 1
            _LAST["passes"] = attempt
            if second:
                git("reset", "-q", "--hard", "origin/" + t, cwd=w)
                base = out("rev-parse", "origin/" + t)
            m = git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", *_append_driver_args(w), "merge", "-q",
                    "--no-ff", "--no-edit", "-m", msg, tip, cwd=w)
            if m.returncode and _resolve_generated(w, t):
                m = m.__class__(m.args, 0, m.stdout, m.stderr)
            if m.returncode:
                files = out("diff", "--name-only", "--diff-filter=U", cwd=w).split()
                git("merge", "--abort", cwd=w)
                return 1, "land --branch %s: NOT LANDED: conflict with %s in %s: merge origin/%s on it, push, then land again" % (
                    br, t, " ".join(files) or "?", t)
            merged = out("rev-parse", "HEAD", cwd=w)
            ran = []
            if not second:                              # GC1: the claim first: files, suites, projected end
                refused, cnotes, mine = take_claim(br, base, tip, w, "land --branch " + br, said)
                for n in cnotes:
                    print("land --branch %s: %s" % (br, n), flush=True)
                if refused:
                    return 0, "land --branch %s: not landed by this call: %s" % (br, refused)
            if suites:                                  # D10: the suites named, on every pass
                refused, notes = suites_gate(w, base, {}, br, out=ran, since=since, words=suites)
            else:
                refused, notes = _pass_gate(w, base, {}, br, ran, since, mine)
            if refused:
                return 1, "land --branch %s: NOT LANDED%s: %s" % (br, " (second pass, on the trunk that moved)" if second else "", refused)
            summary = next((ln.strip() for ln in "".join(ran).splitlines()[::-1] if ln.startswith("SUMMARY:")), "suites: off")
            gates.append(summary)
            if not second:
                still, onotes = owed_gate(w, base, owed)
                notes += onotes
            still.update(suite_lines.unchecked_map("".join(ran)))      # F2: what this pass could not run here
            nc = unchecked_lines("".join(ran))
            body = [("Gate (the suites named, D10: %s, on the merged tree): %s" % (suites, gates[0])) if suites else
                    "Gate (the runner's own selection on the merged tree): %s" % gates[0],
                    "Kit: %s (the kit that ran this land)" % (common.kit_commit(ROOT) or "?")]
            if second:
                body.append("Pass %d (the trunk moved during the gate; the suites both changes reach): %s" % (attempt, summary))
            if nc:                                  # owed, never a block (the owner, 2026-12-10; F2 settles the debt)
                body.append("Not checked here (owed to the next land that can run them): " + "; ".join(nc))
                notes.append("owed to the next land that can run them: " + "; ".join(nc))
            if rt:                              # owed a check on the other runtimes, never a block (owner, 2026-12-10)
                if not second:                  # O5a: the other platform rows run here; what differs is owed by row
                    prow, pclear, plines = platform_owed_run(w, base, since, rt, "".join(ran), words=suites)
                body.append("Runtime-dependent (%s): %s" % (", ".join(rt[:6]), ("verified by: " + verified_by.strip()) if
                            verified_by.strip() else "owed a check on the other runtimes (cli, agy), never a block"))
                body += plines if not second else []
                notes.append("runtime-dependent, owed a check on the other runtimes: " + ", ".join(rt[:6]))
                notes += plines if not second else []
            git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit", "-q", "--amend", "-m", msg,
                "-m", "\n".join(body), cwd=w)
            head = out("rev-parse", "HEAD", cwd=w)
            # signal: git's own exit decides; the number only stops a git hung on the network (a push of a whole landing)
            p = git("push", "origin", "%s:refs/heads/%s" % (head, t), cwd=w, timeout=300)
            if not p.returncode:
                break
            moved = _moved(t, base)
            if moved:
                return 1, "land --branch %s: NOT LANDED: %s (nothing pushed): %s" % (br, moved, (p.stderr or "").strip()[-200:])
            print("land --branch %s: origin/%s moved while it merged (now %s): merged again (pass %d), running only the suites "
                  "both changes reach" % (br, t, out("rev-parse", "--short", "origin/" + t), attempt + 1), flush=True)
            since = merged
        summary = " / next pass: ".join(gates)
    _fetch(t)
    if not contains(head, "origin/" + t):
        return 1, "land --branch %s: NOT LANDED: the push was taken but origin/%s does not hold %s" % (br, t, head[:9])
    if still or owed:                                   # F2: the debt as it stands now, on the merge
        said = owed_write(head, still)
        notes.append(said or ("owed: %s" % "; ".join("%s (%s)" % kv for kv in sorted(still.items())) if still else
                              "owed suites: none left"))
    if prow or any(pclear.values()):                    # O5a: each platform's debt, for its next session (O5b)
        prior = platform_owed_read("origin/" + t)
        debt = platform_owed_merge(prior, prow, pclear)
        if debt != prior:
            notes.append(platform_owed_write(head, debt) or "owed by platform: %s" % (
                "; ".join("%s %d" % (r, len(s)) for r, s in debt.items()) or "none left"))
    gone = drop_branch(br)
    if gone:
        notes.append(gone)
    tp = traces_push()                                  # TR1: the next fresh clone starts warm
    if tp and "nothing to push" not in tp:
        notes.append(tp)
    if post:
        rc, said, goes_on = mark_landed(post, head)
        notes.append(continues_line(post, goes_on)[len("land %s: " % post):] if rc == 0 and goes_on else
                     "job %s: landed, in Done" % post if rc == 0 else
                     "job %s: not marked (%s): `kit.py landing --post %s --mark %s`" % (post, said.strip()[-160:] or
                                                                                      "the board did not answer", post, head[:9]))
    else:                                               # L1: work with no post gets one in Done, so the board shows it
        rc, so, se = _kit("landing", "--branch", br, "--mark", head, "--title=" + (title or ""))
        try:
            pid = json.loads(so).get("post") or ""
        except ValueError:
            pid = ""
        notes.append("post %s: landed, in Done" % pid if rc == 0 and pid else
                     "no post written (%s): `kit.py landing --branch %s --mark %s`" % (
                         (so + se).strip()[-160:] or "the board did not answer", br, head[:9]))
    return 0, "land --branch %s: on %s at %s (%s)%s" % (br, t, head[:9], summary,
                                                         "".join("\nland --branch %s: %s" % (br, n) for n in notes))


def drop_branch(br):
    """GC1: a landed branch goes from origin, as a step's does (_record_land); kit.keep_branches keeps it. The line said."""
    if kit_cfg().get("keep_branches") or br == trunk():
        return ""
    if not out("ls-remote", "--heads", "origin", "refs/heads/" + br):
        return ""
    if git("push", "-q", "origin", "--delete", br).returncode == 0:
        git("update-ref", "-d", "refs/remotes/origin/" + br)
        return "origin dropped %s (landed)" % br
    return "origin/%s is landed and was not deleted (the push was refused): `git push origin --delete %s`" % (br, br)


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
        _, so, se = _kit("landing", "--all-anyway", said)
        try:
            noted = json.loads(so)["noted"]
        except (ValueError, KeyError):
            return 1, "land --all: NOT LANDED: the steps without a real run could not be named on the board first: %s" % (
                (so + se).strip()[-300:])
        bad = [n["post"] for n in noted if not n.get("ok")]
        if bad:
            return 1, "land --all: NOT LANDED: the board did not take the note on %s, so none lands" % ", ".join(bad)
        lines.append("land --all: named on the board first, landing without their real-project run: %s" % ", ".join(pending))
    go = [s for s in got if not s.get("landed") and (s.get("ready") or s.get("held_real_only")
                                                     or (s.get("real_pending") and s.get("anyway") and not s.get("held")))]
    todo = [s["post"] for s in go]                      # D9: in landing_steps' order, what unblocks the rest first
    lines += ["land --all: %s first (D9: %s)" % (s["post"], s["first"]) for s in go if s.get("first")]
    rc = 0
    for pid in todo:
        r1, t1 = land(pid)
        rc = rc or r1
        lines.append(t1)
    if not todo:
        lines.append("land --all: nothing may land now")
    return rc, "\n".join(lines)


def traces_push():
    """TR1: after a land, the newest trace of each suite onto the kit-traces branch, for the next fresh clone; '' or what
    failed (never a reason the land fails). KIT_TRACES=off skips it."""
    if os.environ.get("KIT_TRACES") == "off":
        return ""
    try:
        from kitcore import suite_store
        return suite_store.push(ROOT, suite_store.path(ROOT))
    except Exception as e:  # noqa: BLE001 - the land is done; a trace not shared is said, never fatal
        return "traces: not pushed (%s)" % e


def mark_landed(pid, sha):
    """`kit.py landing --post <pid> --mark <sha>`: (exit code, its output, planned pieces it continues with). LC1: the
    reply's last JSON line is read (lines printed before it, an Artifact write's, are skipped)."""
    rc, so, se = _kit("landing", "--post", pid, "--mark", sha)
    goes_on = 0
    for ln in reversed((so or "").splitlines()):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict):
            try:
                goes_on = int(d.get("continues") or 0)
            except (TypeError, ValueError):
                goes_on = 0
            break
    return rc, (so or "") + (se or ""), goes_on


def continues_line(pid, n):
    """LC1: the land's line for a step that stays in progress, with its relaunch line."""
    return ("land %s: continues: %d planned piece%s, so the step stays in progress: its session goes on with the next "
            "one; if it is gone: `python3 -I .kit/kit.py launch %s --continue` (LC1)" % (pid, n, "" if n == 1 else "s", pid))


def _record_land(pid, br, t, sha):
    _, _, goes_on = mark_landed(pid, sha)
    gone = []
    if not kit_cfg().get("keep_branches"):
        for b in (br, "wip/" + br, "review-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", pid)[:60]):
            if out("ls-remote", "--heads", "origin", "refs/heads/" + b) and git("push", "-q", "origin", "--delete", b).returncode == 0:
                gone.append(b)
    git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (t, t))
    _, fo, _ = _kit("facts")                             # BT2: git writes the board at the land, every step it carried
    facts = "\n".join(ln for ln in (fo or "").splitlines() if ln.strip() and not ln.startswith("facts: the board already"))
    tp = traces_push()
    go = ("\nland %s: %s" % (pid, tp)) if tp and "nothing to push" not in tp else ""
    go += ("\n" + continues_line(pid, goes_on)) if goes_on else ""
    return 0, "land %s: on %s at %s%s%s%s" % (pid, t, sha[:9], ("; origin dropped " + ", ".join(gone)) if gone else "",
                                             go, ("\n" + facts) if facts else "")


# ---------------------------------------------------------------- CL78: a part's branch holds only its own work and main
CARRIES = "branch carries another step"            # the kind its refusals are counted under (M10's ledger)


def _count_refusal(kind, post, summary):
    """M10/CL78: a refusal is one fix of its kind in the ledger, written here, no model call (never fails the caller)."""
    _kit("ledger", "fix", "--kind", kind, "--source", post or "?", "--summary", summary[:200])


# ---------------------------------------------------------------- pre-push
def pre_push(lines):
    """(exit code, text). The owner, 2026-12-02: "Fucking kill the hook, make sure it dies": a push is never refused
    for review or for another step's work (reviews are at milestones only). Its old checks went in P3.1a."""
    return 0, ""


def redo_push(rc, txt, root=None):
    """CL89: a refused push is remembered by the kit's redo log, and the push that passes after it logs the redo (one row:
    whose fault, minutes, tokens). Best effort: never changes the push's verdict."""
    root = root or ROOT
    kit = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(kit) or os.environ.get("KIT_NO_REDO"):
        return None
    step = recorded_step(root) or out("rev-parse", "--abbrev-ref", "HEAD", cwd=root) or "board"
    if rc == 0 and not glob.glob(os.path.join(root, ".kit", "run", "redo", "*.push.json")):
        return None                                    # nothing refused before: no kit call on an ordinary push
    a = ["redo", "refused" if rc else "passed", "--cmd", "push", "--post", step]
    if rc:
        a += ["--why", str(txt or "push refused")[:400]]
    return _kit(*a, root=root)[0]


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
    elif cmd == "land" and len(a) > 2 and a[1] == "--branch":
        opt = lambda k: a[a.index(k) + 1] if k in a[:-1] else next(   # noqa: E731
            (x[len(k) + 1:] for x in a if x.startswith(k + "=")), "")    # `--title=-x`: a value that starts with '-'
        rc, txt = land_branch(a[2], verified_by=opt("--verified-by"), title=opt("--title"), post=opt("--post"),
                              suites=opt("--suites"), said=opt("--take-over"))
    elif cmd == "land" and len(a) > 1:
        rc, txt = land(a[1], said=a[a.index("--take-over") + 1] if "--take-over" in a[:-1] else "")
    elif cmd == "save":
        rc, txt = save(mid_turn="--mid-turn" in a, local="--local" in a)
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



# P3.1a: the save half, re-exported (callers read landing.save, landing.secret_hits, landing.own_step ...)
from kitcore._save import (  # noqa: E402
    STEP_FILE,
    STEP_SAID,
    _git_in_progress,
    _untracked,
    checkpoint_save,
    conflict_hits,
    conflict_text,
    hits_text,
    in_progress_text,
    marked_files,
    own_step,
    part_branch,
    push_base,
    recorded_step,
    said,
    save,
    secret_hits,
    wip_lines,
    wip_name,
    write_step,
)


# B8: the CL81 carried check, re-exported (redo.check_carried and pre_push read landing.carried)
from kitcore._carried import _first_parents, _step_tip, carried, carried_text  # noqa: E402,F401


# P3.1a: done's 8 checks and the landing list, re-exported
from kitcore._done import (  # noqa: E402
    DONE_CHECKS,
    audit_recorded,
    backport_missing,
    bg_file,
    bg_lines,
    bg_record,
    bg_results,
    bg_start,
    done,
    land_lines,
    land_summary,
    landing_steps,
    report_missing,
    secrets_in_diff,
    step_ref,
    suites_green,
)

if __name__ == "__main__":
    sys.exit(main())
