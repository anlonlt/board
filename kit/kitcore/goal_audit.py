"""kitcore.goal_audit: his goal tested on real data (G1), land held by a real run still owed, the Stage 1 audit, done and
review as kit.py's commands, the launcher (P3.4b: a piece of kit.py made a real module; names of kit.py and its pieces
are read through landing.K(), so a test's patch of kit.<name> is seen)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import urllib.parse
import urllib.error
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import doctor as _doctor
from kitcore import platform as _kplatform
from kitcore import review as _review
from kitcore import state as _state
from kitcore.landing import K
from kitcore import form as _form
from kitcore import launch as _launch
from kitcore import sessions as _sessions
from kitcore import config_sync as _config_sync
from kitcore import compact as _compact
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- G1: his goal, tested on real data
# The owner, 2026-12-01: "How is it possible it kept working to a shit direction with a shit map that doesn't reflect
# anything at all?" MAP1, M1 and M3 passed done, real runs and reviews, each case proved on a fixture the step built
# itself. So one intent case is marked [goal]: it tests his goal itself, and `goal-test` runs its tests with an audit
# hook that sees every file, database and connection they read; the case counts only when something they read is real
# data (a file this repo had before the step, the live board, another clone such as Harmonize or the French repo), not
# a file the step added, a temporary fixture, or one the test wrote itself.
GOAL_RULE = "def goal_test("


def goal_case_required(root=None):
    """G1: a [goal] case is required in a project the kit is installed in (it has .kit/config.json), unless its config
    says kit.goal_case "off" (a change a review sees). A bare repo with no kit config (a test's demo) is not held to it."""
    path = os.path.join(root or K("ROOT"), ".kit", "config.json")
    if not os.path.isfile(path):
        return False
    return str(((_doctor._read_json_file(path) or {}).get("kit") or {}).get("goal_case", "required")).strip().lower() != "off"
REAL_PLACES = (".kit/board_data/", ".kit/run/artifact/", ".board/")   # the board's own copies: real, though not in git
NOT_DATA = (".kit/config.json", ".kit/board_data/token", ".git/")   # what every kit call reads: plumbing, never his data
NOT_DATA_EXT = (".py", ".pyc", ".js", ".sh")                         # code: running it is not reading data

_GOAL_PROBE = r'''
import importlib.util, json, os, sys, unittest
root, out, targets = sys.argv[1], sys.argv[2], sys.argv[3:]
seen = {"read": set(), "wrote": set(), "net": set(), "procs": [], "code": set(), "git": []}
def hook(ev, args):
    try:
        if ev == "open" and isinstance(args[0], (str, bytes)):
            path = os.path.abspath(os.fsdecode(args[0]))
            mode, flags = str(args[1] or "r"), int(args[2] or 0)
            w = any(ch in mode for ch in "wax+") or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            seen["wrote" if w else "read"].add(path)
        elif ev == "exec" and hasattr(args[0], "co_filename"):
            seen["code"].add(os.path.abspath(args[0].co_filename))
        elif ev == "sqlite3.connect" and isinstance(args[0], (str, bytes)):
            db = os.fsdecode(args[0])
            db = db[5:].split("?", 1)[0] if db.startswith("file:") else db      # a URI: file:<path>?mode=ro
            seen["read"].add(os.path.abspath(db))
        elif ev == "socket.connect" and isinstance(args[1], tuple):
            seen["net"].add("%s:%s" % args[1][:2])
        elif ev == "subprocess.Popen":
            seen["procs"].append(" ".join(map(str, args[1] if isinstance(args[1], (list, tuple)) else [args[1]]))[:200])
            argv = [os.fsdecode(a) if isinstance(a, bytes) else str(a) for a in args[1]] \
                if isinstance(args[1], (list, tuple)) else [os.fsdecode(args[1]) if isinstance(args[1], bytes) else str(args[1])]
            if len(seen["git"]) < 200:                           # GT2: each process with the directory it ran in
                seen["git"].append({"argv": argv, "cwd": os.path.abspath(os.fsdecode(args[2])) if args[2] else os.getcwd()})
    except Exception:
        pass
os.chdir(root)
sys.path.insert(0, root)
suite, loader = unittest.TestSuite(), unittest.TestLoader()
for t in targets:
    rel, name = t.split("::", 1)
    sys.path.insert(0, os.path.dirname(os.path.join(root, rel)))
    spec = importlib.util.spec_from_file_location("goal_" + os.path.basename(rel)[:-3], os.path.join(root, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    suite.addTests(loader.loadTestsFromName(name, mod))
sys.addaudithook(hook)
res = unittest.TextTestRunner(verbosity=2).run(suite)
code = {os.path.abspath(m.__file__) for m in list(sys.modules.values()) if getattr(m, "__file__", None)} | seen["code"]
with open(out, "w") as fh:
    json.dump({"ok": res.wasSuccessful(), "run": res.testsRun, "read": sorted(seen["read"] - code - seen["wrote"]),
               "wrote": sorted(seen["wrote"]), "net": sorted(seen["net"]), "procs": seen["procs"][:20], "git": seen["git"]}, fh)
'''


def _goal_base(root, since=None, branch=""):
    """The commit the step started from, for goal-test: its merge-base with the trunk, or, once its branch is in the trunk
    (the merge-base is HEAD itself: the orchestrator's goal-test after end_session merged it), the parent of its first
    commit since it started; None when neither is known (then every test file is read, and nothing counts as added).
    `branch`: the step's own branch; already in HEAD, the step is merged whatever HEAD is (MAP5, EM1, 2026-12-03: an
    orchestrator branch a few commits past the trunk took the trunk's tip for the step's start, and missed its tests)."""
    base = _form._step_base(root)
    head = _common.git("rev-parse", "HEAD", cwd=root or K("ROOT")).stdout.strip()
    merged = bool(branch) and any(
        _common.git("rev-parse", "--verify", "-q", r + "^{commit}", cwd=root or K("ROOT")).returncode == 0
        and _common.git("merge-base", "--is-ancestor", r, "HEAD", cwd=root or K("ROOT")).returncode == 0
        and _common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=root or K("ROOT")).stdout.strip() != branch
        for r in ("origin/" + branch, branch))
    if base and base != head and not merged:
        # BW1 (2026-12-04): end_session merged the step's first half into the trunk mid-step; its merge-base moved to that
        # merge and hid the step's earlier test files (its I6 goal test went unseen); its start, when older, is its base
        sb = _form._since_base(root, since) if since else None
        if sb and sb != base and _common.git("merge-base", "--is-ancestor", sb, base, cwd=root or K("ROOT")).returncode == 0:
            return sb
        return base
    if not base:
        return None
    sb = _form._since_base(root, since) if since else None
    return sb if sb else base                                    # merged and no start known: nothing is the step's


def goal_tests(it, root=None, since=None, branch=""):
    """{case id: [(test file, "Class.test_name")]} of the [goal] cases' own tests (never their stress tests), read from the
    project's test files. `since`: the step's start, for a branch already in the trunk (its merge-base is HEAD itself, so
    the step's own files are those of its commits since it started, EM1)."""
    if root is None:
        root = K("ROOT")
    import ast
    goals = [c["id"] for c in _form._intent_cases(it) if c.get("goal")]
    out = {cid: [] for cid in goals}
    if not goals:
        return out
    base = _goal_base(root, since, branch)
    mine = None
    if base:                                                     # the step's own test files: another step's I7 is not its
        mine = {f for f in _common.git("diff", "--name-only", "%s..HEAD" % base, cwd=root or K("ROOT")).stdout.split() if f}
        mine |= {f for f in _common.git("ls-files", "--others", "--exclude-standard", cwd=root or K("ROOT")).stdout.split() if f}
        mine |= {f for f in _common.git("diff", "--name-only", "HEAD", cwd=root or K("ROOT")).stdout.split() if f}
    if base:                                                     # its own new test files first: an older suite it edited
        new = {f for f in _common.git("diff", "--name-only", "--diff-filter=A", "%s..HEAD" % base, cwd=root or K("ROOT")).stdout.split() if f}
        new |= {f for f in _common.git("ls-files", "--others", "--exclude-standard", cwd=root or K("ROOT")).stdout.split() if f}
        trunk = _common.trunk()
        on_trunk = set(_common.git("ls-tree", "-r", "--name-only", "origin/%s" % trunk, cwd=root or K("ROOT")).stdout.split())
        new -= on_trunk                                          # MS1: a test file the trunk added came in by a merge
        if any(os.path.basename(f).startswith("test") and f.endswith(".py") for f in new):
            mine = new                                           # holds other steps' I<n> tests, never its goal case's
    for rel in _form._test_files(root):
        if not os.path.basename(rel).startswith("test") or (mine is not None and rel not in mine):
            continue
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
        except (OSError, SyntaxError, ValueError):
            continue
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            for fn in cls.body:
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("test"):
                    for cid in goals:
                        if _form._carries(fn.name, cid) and not _form._stress_of(fn.name, cid):
                            out[cid].append((rel, "%s.%s" % (cls.name, fn.name)))
    return out


def _board_addr():
    u = urllib.parse.urlparse(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _posts._kit_config().get("board_url")) or "")
    host = u.hostname or "127.0.0.1"
    return {"%s:%s" % (h, u.port or 8765) for h in (host, "127.0.0.1", "localhost")} if u.scheme else set()


# GT2 (2026-12-04): LG2's goal tests read this repo's history only through `git -C ROOT cat-file` and a `git clone --shared`
# of it; the probe saw those as processes and goal-test refused the case. A git run on this repo, or on a clone made from
# it in the same test, that reads its content is reading this repo. Plumbing (rev-parse, status, config, update-ref, init,
# commit...) reads none of its data, and a git run on a temporary repo the test made stays a fixture.
GIT_READS = ("cat-file", "show", "log", "diff", "ls-tree", "grep", "blame", "rev-list", "merge-base", "for-each-ref",
             "describe", "archive", "shortlog", "whatchanged", "name-rev", "clone")
_GIT_VALUE_OPTS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env")


def _git_call(argv, cwd):
    """(subcommand, the directory it works in, its arguments after the subcommand) of a git process, or None when it is not
    git. `argv` is a list or a shell string (shell=True: `sh -c "git ..."`, or the string itself)."""
    import shlex
    if len(argv) == 1 or (len(argv) >= 3 and os.path.basename(argv[0]) in ("sh", "bash", "dash", "zsh") and argv[1] == "-c"):
        try:                                                     # a shell line: follow its `cd`s up to the first git
            lex = shlex.shlex(argv[-1], posix=True, punctuation_chars=";&|")
            lex.whitespace_split = True
            toks = list(lex)
        except ValueError:
            return None
        seg, segs = [], []
        for t in toks + [";"]:
            if t and set(t) <= set(";&|"):
                segs.append(seg)
                seg = []
            else:
                seg.append(t)
        for seg in segs:
            if len(seg) >= 2 and seg[0] == "cd":
                cwd = os.path.join(cwd, seg[1])
                continue
            call = _git_call(seg, cwd) if len(seg) > 1 else None
            if call:
                return call
        return None
    while argv and "=" in argv[0] and not argv[0].startswith(("-", "/")) and os.path.basename(argv[0]) != "git":
        argv = argv[1:]                                          # FOO=bar git ...: the environment, not the command
    if not argv or os.path.basename(argv[0]) not in ("git", "git.exe"):
        return None
    d, i = cwd, 1
    while i < len(argv) and argv[i].startswith("-"):
        a = argv[i]
        if a in _GIT_VALUE_OPTS and i + 1 < len(argv):
            if a == "-C":
                d = os.path.join(d, argv[i + 1])
            elif a == "--git-dir":
                d = os.path.dirname(os.path.join(d, argv[i + 1].rstrip("/"))) or d
            i += 2
            continue
        if a.startswith("--git-dir="):
            d = os.path.dirname(os.path.join(d, a.split("=", 1)[1].rstrip("/"))) or d
        i += 1
    if i >= len(argv):
        return None
    return argv[i], os.path.realpath(d), argv[i + 1:]


def _within(path, top):
    return path == top or path.startswith(top + os.sep)


def git_reads(root, gits):
    """GT2: what a test read of this repo (`root`) through git processes, as `real` labels. A git that reads content
    (GIT_READS) counts when it runs in this repo, or in a clone the test made from this repo (a clone of a clone too);
    plumbing, and any git on a repo the test built itself, count for nothing."""
    root = os.path.realpath(root)
    homes = [root]                                               # this repo: its checkout, and its git dir when that lives
    cd = _common.git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root or K("ROOT")).stdout.strip()  # elsewhere (a worktree)
    if cd and not _within(os.path.realpath(cd), root):
        homes.append(os.path.realpath(cd))
    clones, real = [], []                                        # directories cloned from this repo, in the order they ran
    for g in gits or []:
        argv, cwd = g.get("argv") or [], g.get("cwd") or root
        call = _git_call([str(a) for a in argv], cwd)
        if not call:
            continue
        sub, d, rest = call
        if sub == "clone":
            vals = {"-o", "--origin", "-b", "--branch", "-u", "--upload-pack", "--reference", "--reference-if-able",
                    "--separate-git-dir", "--depth", "--shallow-since", "--shallow-exclude", "-c", "--config", "-j", "--jobs",
                    "--server-option", "--filter", "--template", "--bundle-uri"}
            pos, skip = [], False
            for k, a in enumerate(rest):
                if skip:
                    skip = False
                    continue
                if a in vals:
                    skip = True
                    continue
                if a == "--":
                    pos.extend(rest[k + 1:])
                    break
                if not a.startswith("-"):
                    pos.append(a)
            if not pos:
                continue
            src = pos[0][7:] if pos[0].startswith("file://") else pos[0]
            if "://" in src or (":" in src.split("/", 1)[0] and not os.path.isabs(src)):
                continue                                         # a remote URL: not this repo on disk
            src = os.path.realpath(os.path.join(d, src))
            dst = pos[1] if len(pos) > 1 else os.path.basename(src.rstrip("/"))[:-4] if src.endswith(".git") \
                else os.path.basename(src.rstrip("/"))
            if any(_within(src, h) for h in homes) or any(_within(src, c) for c in clones):
                clones.append(os.path.realpath(os.path.join(d, dst)))
                real.append("this repo through git (clone of it into %s)" % os.path.basename(clones[-1]))
            continue
        if sub not in GIT_READS:
            continue
        if any(_within(d, c) for c in clones):
            real.append("this repo through git (%s in a clone of it)" % sub)
        elif any(_within(d, h) for h in homes):
            real.append("this repo through git (%s)" % sub)
    return real


def classify_data(root, seen, base=None, board=None):
    """(real, fixtures) of what a goal test read: real is a file the repo had before the step (`base`), the board's own
    copies (REAL_PLACES), a file of another clone (Harmonize, the French repo), or the live board's server; a fixture is
    a file the step added, one the test wrote, one under the temporary directory, or an untracked file in the repo."""
    root = os.path.realpath(root)
    tmp = os.path.realpath(tempfile.gettempdir())
    added = set()
    if base:
        added = {f for f in _common.git("diff", "--name-only", "--diff-filter=A", "%s..HEAD" % base, cwd=root or K("ROOT")).stdout.split() if f}
    added |= {f for f in _common.git("ls-files", "--others", "--exclude-standard", cwd=root or K("ROOT")).stdout.split() if f}
    tracked_at_base = lambda rel: _common.git("cat-file", "-e", "%s:%s" % (base or "HEAD", rel), cwd=root or K("ROOT")).returncode == 0  # noqa: E731
    sys_dirs = {os.path.realpath(d) for d in (sys.prefix, sys.base_prefix, sys.exec_prefix, "/usr", "/etc", "/proc", "/dev", "/sys", "/lib", "/opt")}
    real, fixtures = [], []
    wrote = {os.path.realpath(w) for w in seen.get("wrote") or []}
    for path in seen.get("read") or []:
        rp = os.path.realpath(path)
        if not os.path.isfile(rp) or any(rp == d or rp.startswith(d + os.sep) for d in sys_dirs):
            continue
        if rp in wrote:
            fixtures.append(path)                                # the test wrote it, then read it
            continue
        if rp.startswith(root + os.sep):
            rel = os.path.relpath(rp, root).replace(os.sep, "/")
            if any(rel == n or (n.endswith("/") and rel.startswith(n)) for n in NOT_DATA) or rel.endswith(NOT_DATA_EXT) \
                    or "__pycache__/" in rel:
                continue
            if rel in added or rel.startswith("tests/") or "/fixtures/" in "/" + rel:
                fixtures.append(rel)                             # the step's own, or a test fixture of an earlier step
            elif tracked_at_base(rel) or any(rel.startswith(pl) for pl in REAL_PLACES):
                real.append(rel)
            else:
                fixtures.append(rel)
            continue
        if rp.startswith(tmp + os.sep):
            fixtures.append(path)                                # a temporary fixture, whatever its name
            continue
        d = os.path.dirname(rp)
        while d and d != os.path.dirname(d):
            if os.path.isdir(os.path.join(d, ".git")):
                real.append(rp)                                  # a file of another clone: the real project
                break
            d = os.path.dirname(d)
    real.extend(git_reads(root, seen.get("git")))
    board = _board_addr() if board is None else board
    for a in seen.get("net") or []:
        host = a.rsplit(":", 1)[0]
        if a in board:
            real.append("the live board (%s)" % a)
        elif host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
            real.append("network %s" % a)
        else:
            fixtures.append("a local server the test started (%s)" % a)
    return sorted(set(real)), sorted(set(fixtures))


# signal: the call's own exit decides; the timeout only stops a call that hangs; a step's check is one suite or less,
# and a suite is stopped at 600 s
def goal_test(pid, root=None, p=None, db_path=None, record=True, timeout=900):
    """`kit.py goal-test <post>`: (exit code, result) of running the step's [goal] case's tests with an audit hook, and
    whether they read real data. Recorded on the post as `goal_test` {case, tests, pass, real, fixtures, at, commit}."""
    root = root or K("ROOT")
    p = p if p is not None else _posts._get_post(pid, db_path=db_path)
    if not p:
        return 1, {"pass": False, "why": "no post %s on the board" % pid}
    it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
    since = p.get("started_at") or p.get("launched_at")
    found = goal_tests(it, root, since=since, branch=_posts._part_branch(p))
    if not found:
        return 1, {"pass": False, "why": "no case marked [goal] in the post's intent: `- I<n> [goal]: <his goal, tested on "
                                          "real data>` under `## intent` in the form, then `kit.py done %s`" % pid}
    res = {"at": _steps._now_z(), "commit": _common.git("rev-parse", "--short", "HEAD", cwd=root or K("ROOT")).stdout.strip(), "cases": {}}
    ok = True
    for cid, tests in sorted(found.items()):
        row = {"tests": [n for _, n in tests]}
        if not tests:
            row.update({"pass": False, "why": "no test named test_%s_... (not a stress test) in the project's test files" % cid})
            res["cases"][cid] = row
            ok = False
            continue
        with tempfile.TemporaryDirectory() as td:
            probe, out = os.path.join(td, "probe.py"), os.path.join(td, "seen.json")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write(_GOAL_PROBE)
            try:
                r = subprocess.run([sys.executable, "-I", probe, root, out] + ["%s::%s" % t for t in tests], capture_output=True,
                                   text=True, timeout=timeout, cwd=root)
                seen = _doctor._read_json_file(out) or {}
                tail = (r.stdout + r.stderr).strip().splitlines()[-6:]
            except (OSError, subprocess.SubprocessError) as e:
                seen, tail = {}, [str(e)]
        real, fix = classify_data(root, seen, base=_goal_base(root, since, _posts._part_branch(p)))
        row.update({"ran": seen.get("run", 0), "tests_pass": bool(seen.get("ok")), "real": real[:20], "fixtures": fix[:20]})
        if not seen.get("ok"):
            row.update({"pass": False, "why": "its tests did not pass: %s" % " | ".join(tail)[:400]})
        elif not real:
            row.update({"pass": False, "why": "its tests read no real data, only %s: a goal test runs on the live board, this "
                                              "repo's own files, Harmonize or the French repo, never only a fixture the step "
                                              "built%s" % (", ".join(fix[:5]) or "nothing at all", (
                                                  " (it ran %s: a test that reads the data in another process is not seen; read it "
                                                  "in the test itself)" % "; ".join(seen.get("procs")[:2])) if seen.get("procs") else "")})
        else:
            row["pass"] = True
        ok = ok and row["pass"]
        res["cases"][cid] = row
    res["pass"] = ok
    if record and pid:
        if not _steps._board_write("update", "posts", pid, {"goal_test": dict(res)}):
            res["record"] = "the board did not take it (is the board server running?)"
        else:
            res["recorded"] = True
    return (0 if ok else 1), res


def goal_test_text(pid, res):
    if res.get("why"):
        return "goal-test %s: FAIL: %s" % (pid, res["why"])
    lines = ["goal-test %s: %s (at %s, commit %s)" % (pid, "PASS" if res.get("pass") else "FAIL", res.get("at"), res.get("commit"))]
    for cid, row in sorted((res.get("cases") or {}).items()):
        lines.append("  %s: %s; %d test(s): %s" % (cid, "pass" if row.get("pass") else "FAIL", len(row.get("tests") or []),
                                                    ", ".join(row.get("tests") or [])[:200]))
        if row.get("real"):
            lines.append("    real data read: %s" % ", ".join(row["real"][:8]))
        if row.get("fixtures"):
            lines.append("    fixtures (not counted): %s" % ", ".join(row["fixtures"][:8]))
        if row.get("why"):
            lines.append("    why: %s" % row["why"])
    if res.get("record"):
        lines.append("  not recorded: %s" % res["record"])
    elif res.get("recorded") and _board_git.artifact_here():
        lines.append("  recorded on the post; send it: `python3 -I .kit/kit.py artifact post %s`" % pid)
    return "\n".join(lines)


# ---------------------------------------------------------------- G1: land holds a step whose real run is pending
def real_run_pending(p):
    """True when a step's run on a real project is still owed: `real_project` says pending, or its `done` said it needs one
    (proof.needs_real) and no whole run {project, command, output} is on the post."""
    rp = p.get("real_project")
    rows = rp if isinstance(rp, list) else [rp]
    if any(isinstance(r, dict) and all(str(r.get(k) or "").strip() for k in ("project", "command", "output")) for r in rows):
        return False
    if isinstance(rp, str) and rp.strip().lower().startswith("pending"):
        return True
    if isinstance(rp, dict) and _state.parse_status(rp).raw.lower() == "pending":
        return True
    return bool((p.get("proof") or {}).get("needs_real")) if isinstance(p.get("proof"), dict) else False


ANYWAY = re.compile(r"(?<![\w-])--anyway\b", re.I)


def owner_anyway(pid, p, comments=None):
    """The owner's leave to land without the real run, or None: his comment under the post with `--anyway` in it, or the
    record the merge-all path (his "merge everything") left on the post. An agent's comment never counts."""
    la = p.get("land_anyway")
    if isinstance(la, dict) and str(la.get("said") or "").strip() and la.get("by") in ("owner", "merge-all"):
        return la
    if comments is None:
        try:
            comments = _posts._post_comments(pid)
        except Exception:  # noqa: BLE001
            comments = {}
    for i, c in sorted(comments.items(), key=lambda kv: str(kv[1].get("created_at") or "")):
        if isinstance(c, dict) and c.get("from") == "owner" and not c.get("removed") and ANYWAY.search(str(c.get("text") or "")):
            return {"by": "owner", "comment": i, "said": str(c.get("text") or "")[:300], "at": c.get("created_at") or ""}
    return None


def landed_without_real_fields(pid, p, comments=None):
    """G1: what the post keeps when it lands with its real run owed: whose leave it landed on (his --anyway comment, the
    merge-all record), or `unknown` (landed by hand, past the kit)."""
    if not real_run_pending(p):
        return {}
    return {"landed_without_real": owner_anyway(pid, p, comments) or {"by": "unknown", "at": _steps._now_z()}}


def landed_without_real(posts):
    """G1: the steps on the trunk whose real-project run is still owed (the audit orch-audit-real-20261201, live)."""
    g = _posts._post_gate()
    return sorted(pid for pid, p in posts.items() if isinstance(p, dict) and not pid.startswith("_") and p.get("landed")
                  and (g is None or g.is_step(p)) and real_run_pending(p))


def merge_all_note(said, pids, db_path=None):
    """The owner's "merge everything": before any lands, each step that would land with its real run pending is named on
    the board (a comment under its post) and the leave recorded on it, his words with it."""
    out = []
    for pid in pids:
        rec = {"by": "merge-all", "said": str(said)[:300], "at": _steps._now_z()}
        cid = "g1-merge-all-%s-%s" % (re.sub(r"[^0-9]", "", rec["at"])[:14], hashlib.sha1(pid.encode()).hexdigest()[:6])
        c_ok = _steps._board_write("set", "comments", cid, {
            "post_id": pid, "from": "orchestrator", "created_at": rec["at"], "kind": "note",
            "text": "Landing without its real-project run: the owner asked to merge everything (\"%s\"). It is still owed: "
                    "run it and write `real_project` on this post." % rec["said"][:200]})
        rec["comment"] = cid
        p_ok = _steps._board_write("update", "posts", pid, {"land_anyway": rec})
        out.append({"post": pid, "ok": bool(c_ok and p_ok), "comment": cid})
    return out


# ---------------------------------------------------------------- the audit: Stage 1 of a part, before its first code edit (P2.2)
AUDIT_CLASSES = ("change", "helper", "out")
# signal: the count of hits is always whole on the post; this only caps the list kept beside it, and the rest
# stay one `rg` away (the audit's query is on the post)
AUDIT_KEEP = 400                                   # hits kept on the post; the count is always whole


def audit_path(pid):
    return os.path.join(K("ROOT"), ".kit", "run", "form", pid + ".audit.md")


def _rg_hits(queries, root=None, paths=None):
    """Every line `rg` finds for the queries over the project (it honours .gitignore), or under `paths` only:
    [(path, line, text)]. Falls back to git ls-files + Python regex when `rg` is not installed on the machine. Both
    read hidden paths (.kit/ is the installed copy, classed `out` by fill), never .git/."""
    if not queries:
        return []
    cwd = root or K("ROOT")
    if shutil.which("rg"):
        cmd = ["rg", "-n", "--no-heading", "--no-messages", "--color", "never", "--with-filename", "--hidden",
               "--glob", "!.git/"]
        for q in queries:
            cmd += ["-e", q]
        r = subprocess.run(cmd + ["--"] + (list(paths) if paths else ["."]), capture_output=True, text=True, cwd=cwd,
                           timeout=120)
        if r.returncode not in (0, 1):
            raise RuntimeError((r.stderr or "rg failed").strip())
        out = []
        for l in r.stdout.splitlines():
            m = re.match(r"^(.+?):(\d+):(.*)$", l)
            if m:
                out.append((m.group(1)[2:] if m.group(1).startswith("./") else m.group(1), int(m.group(2)), m.group(3)))
        return sorted(out)
    # Fallback when `rg` is unavailable: list non-ignored files via git (or walk) and scan with Python regex.
    try:
        rxs = [re.compile(q) for q in queries]
    except re.error as e:
        raise RuntimeError("invalid pattern: %s" % e)
    paths_all = []
    if os.path.exists(os.path.join(cwd, ".git")):
        r = _common.git("ls-files", "--cached", "--others", "--exclude-standard", "-z", cwd=cwd or K("ROOT"))
        if r.returncode == 0:
            paths_all = [p for p in r.stdout.split("\0") if p]
    if not paths_all:
        for dp, dns, fns in os.walk(cwd):
            dns[:] = [d for d in dns if d not in (".git", "node_modules", "__pycache__") and not d.startswith(".")]
            for fn in fns:
                if fn.startswith("."):
                    continue
                paths_all.append(os.path.relpath(os.path.join(dp, fn), cwd).replace("\\", "/"))
    if paths:
        want = [os.path.normpath(x).replace("\\", "/") for x in paths]
        paths = [p for p in paths_all if any(w in (".", p) or p.startswith(w.rstrip("/") + "/") for w in want)]
    else:
        paths = paths_all
    out = []
    for rel in paths:
        full = os.path.join(cwd, rel)
        if not os.path.isfile(full):
            continue
        try:
            with open(full, "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        if b"\x00" in raw[:8192]:
            continue
        for i, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            if any(rx.search(line) for rx in rxs):
                out.append((rel, i, line))
    return sorted(out)


def carte_lines(root, paths):
    """C1: at the part's intent, the carte line of each module its hits are in, with that module's traps and their guards
    (a lookup, no model call). A hit in .kit/ is its kit/ source's."""
    try:
        from kitcore import blueprint
        blocks = blueprint.blocks(root, ["kit/" + p[len(".kit/"):] if p.startswith(".kit/") else p for p in paths])
    except Exception:  # noqa: BLE001 - the carte is a help here, never a reason the audit fails
        return []
    seen, out = set(), []
    for p in paths:
        k = "kit/" + p[len(".kit/"):] if p.startswith(".kit/") else p
        if k in blocks and k not in seen:
            seen.add(k)
            out += blocks[k]
    return (["", "## carte (the modules these hits are in, each with its traps: read before the first edit)"] + out) if out else []


def _audit_parse(text):
    """The audit file: its queries, its hits [(path, line, class, text)] and its tests [(name, cross)]."""
    queries, hits, tests, part = [], [], [], ""
    for l in text.splitlines():
        h = re.match(r"^## (\w+)", l)
        if h:
            part = h.group(1)
            continue
        if part == "queries" and l.startswith("- "):
            queries.append(l[2:])
        elif part == "hits":
            m = re.match(r"^(.+?):(\d+) \| (\S+) \| (.*)$", l)
            if m:
                hits.append((m.group(1), int(m.group(2)), m.group(3), m.group(4)))
        elif part == "tests" and l.startswith("- ") and not _form._BLANK.search(l):
            name = l[2:].strip()
            cross = "[cross-entry]" in name
            name = name.replace("[cross-entry]", "").strip()
            if name:
                tests.append((name, cross))
    return queries, hits, tests


def _edited_paths(root=None):
    """Files this checkout has changed (staged, unstaged or new): their hits may move while the audit is written."""
    r = _common.git("status", "--porcelain", "--untracked-files=all", cwd=root or K("ROOT"))
    return {l[3:].split(" -> ")[-1].strip('"') for l in (r.stdout or "").splitlines() if len(l) > 3}


def _fill_class(path, line, rules):
    """The class the --fill rules give one hit, or None: `path:line` first, then the exact path, then the longest glob
    (fnmatch; a directory `dir/` covers what is under it)."""
    import fnmatch
    best = None
    for cls, pats in rules:
        for pat in pats:
            pat = pat.strip()
            if not pat:
                continue
            if pat == "%s:%d" % (path, line):
                rank = (3, len(pat))
            elif pat == path:
                rank = (2, len(pat))
            elif fnmatch.fnmatchcase(path, pat) or (pat.endswith("/") and path.startswith(pat)):
                rank = (1, len(pat))
            else:
                continue
            if best is None or rank > best[0]:
                best = (rank, cls)
    return best[1] if best else None


def fill(pid, change=(), helper=(), out=(), rest=None, tests=(), root=None):
    """SL1: `kit.py audit <post> --fill`: the audit file classed and its tests written in one call, the script K1, PL and
    S1j each wrote by hand on 2026-12-10. Each pattern is `path:line`, a path, a glob or a directory/; the most precise
    wins; a hit no pattern matches keeps its class, else takes `rest`, else stays ??? (named). The kit's installed copy
    (.kit/) is `out` unless a pattern names it. `tests`: lines for `## tests` (`[cross-entry]` in one), added once."""
    root = root or K("ROOT")
    path = audit_path(pid)
    if not os.path.isfile(path):
        return 1, "audit --fill: no %s yet: `python3 -I .kit/kit.py audit %s --query '<rg pattern>'` first" % (
            os.path.relpath(path, root), pid)
    if rest is not None and rest not in AUDIT_CLASSES:
        return 1, "audit --fill: --rest is one of %s" % ", ".join(AUDIT_CLASSES)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rules = [("change", list(change)), ("helper", list(helper)), ("out", list(out))]
    counts, left, part, lines = {c: 0 for c in AUDIT_CLASSES}, [], "", []
    have = [n for n, _ in _audit_parse(text)[2]]
    for l in text.split("\n"):
        h = re.match(r"^## (\w+)", l)
        if h:
            if part == "tests":
                lines += _fill_tests(lines, tests, have)
            part = h.group(1)
        m = re.match(r"^(.+?):(\d+) \| (\S+) \| (.*)$", l) if part == "hits" else None
        if m:
            given = _fill_class(m.group(1), int(m.group(2)), rules)
            cls = given or (m.group(3) if m.group(3) in AUDIT_CLASSES else
                            _fill_class(m.group(1), int(m.group(2)), [("out", [".kit/*"])]) or rest or "???")
            if cls == "???":
                left.append("%s:%s" % (m.group(1), m.group(2)))
            else:
                counts[cls] += 1
            l = "%s:%s | %s | %s" % (m.group(1), m.group(2), cls, m.group(4))
        if part == "tests" and tests and _form._BLANK.search(l):
            continue                               # the placeholder goes once a test is given
        lines.append(l)
    if part == "tests":
        lines += _fill_tests(lines, tests, have)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip("\n") + "\n")
    msg = "audit --fill: %d change, %d helper, %d out" % (counts["change"], counts["helper"], counts["out"])
    if left:
        return 1, msg + "; %d left unclassed (first: %s): add a pattern or --rest" % (len(left), left[0])
    return 0, msg + "; %d tests" % len(_audit_parse("\n".join(lines))[2])


def _fill_tests(lines, tests, have):
    """The --fill tests not already under `## tests`, placed before the blank lines that end the section."""
    new = [x.strip() for x in tests if x.strip() and x.replace("[cross-entry]", "").strip() not in have]
    while lines and not lines[-1].strip():
        lines.pop()
    return ["- " + x for x in new] + [""]


def audit(pid, queries=(), save=False, db_path=None, root=None):
    """`kit.py audit <post> --query <rg pattern>`: Stage 1, the code the part touches, found by `rg`, not by memory. It writes
    `.kit/run/form/<post>.audit.md`, one `path:line | ??? | text` line per hit; the agent classes each (change, helper,
    out) and lists the tests (one [cross-entry]). `--save` checks it against a fresh `rg` and puts `audit` on the post,
    which opens the part's code edits (stage_gate)."""
    root = root or K("ROOT")
    path = audit_path(pid)
    if not save:
        queries = [q for q in queries if str(q).strip()]
        if not queries:
            return 1, "audit: give at least one `--query '<rg pattern>'` (the names the change touches)"
        try:
            hits = _rg_hits(queries, root)
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            return 1, "audit: rg failed: %s" % e
        old, kept = {}, []
        if os.path.isfile(path):                   # a query added later keeps the classes and tests already written
            with open(path, encoding="utf-8") as fh:
                _q, was, kept = _audit_parse(fh.read())
            old = {(p_, t): c for p_, _, c, t in was}
        lines = ["# audit %s" % pid, "", "Class each hit: `change` (this part edits it), `helper` (it calls or is called by it), "
                 "`out` (a match that is not this change). Then `python3 -I .kit/kit.py audit %s --save`." % pid, "",
                 "## queries"] + ["- " + q for q in queries] + ["", "## hits"]
        lines += ["%s:%d | %s | %s" % (p_, n, old.get((p_, t), "???"), t) for p_, n, t in hits]
        lines += carte_lines(root, [p_ for p_, _, _ in hits])
        lines += ["", "## tests"] + (["- %s%s" % (n, " [cross-entry]" if c else "") for n, c in kept] or
                                     ["- <fill: a test name this part adds or runs> [cross-entry]"]) + [""]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        return 0, ("audit: %d hits for %d quer%s in %s: class each, list the tests, then `python3 -I .kit/kit.py audit %s "
                   "--save` (or both in one call: `audit %s --fill --change <path|glob|path:line> --helper ... --rest out "
                   "--test \"<test> [cross-entry]\" --save`)") % (
            len(hits), len(queries), "y" if len(queries) == 1 else "ies", os.path.relpath(path, root), pid, pid)
    if not os.path.isfile(path):
        return 1, "audit: no %s yet: `python3 -I .kit/kit.py audit %s --query '<rg pattern>'` first" % (os.path.relpath(path, root), pid)
    with open(path, encoding="utf-8") as fh:
        queries, hits, tests = _audit_parse(fh.read())
    err = []
    if not queries:
        err.append("no `## queries`")
    bad = [h for h in hits if h[2] not in AUDIT_CLASSES]
    if bad:
        err.append("%d hit(s) not classed change, helper or out (first: %s:%d)" % (len(bad), bad[0][0], bad[0][1]))
    if not tests:
        err.append("no test under `## tests`")
    elif not any(c for _, c in tests):
        err.append("no test marked [cross-entry] (one test runs the change from another entry point)")
    try:
        fresh = _rg_hits(queries, root) if queries else []
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        return 1, "audit: rg failed: %s" % e
    edited = _edited_paths(root)
    have = {(p_, t) for p_, _, _, t in hits}
    now = {(p_, t) for p_, _, t in fresh}
    gone = sorted(k for k in have - now if k[0] not in edited)
    new = sorted(k for k in now - have if k[0] not in edited)
    if gone or new:
        first = (new or gone)[0]
        err.append("the hits do not match a fresh rg: %d new, %d gone (first: %s: %s); run the query again" % (
            len(new), len(gone), first[0], first[1].strip()[:60]))
    if err:
        return 1, "audit refused:\n" + "\n".join("  " + e for e in err)
    p = _posts._get_post(pid, db_path=db_path)
    if not p:
        return 1, "no post %s on the board" % pid
    classes = {c: sum(1 for h in hits if h[2] == c) for c in AUDIT_CLASSES}
    rec = {"queries": queries, "hits": len(hits), "classes": classes,
           "changes": ["%s:%d" % (p_, n) for p_, n, c, _ in hits if c == "change"][:AUDIT_KEEP],
           "tests": [n + (" [cross-entry]" if c else "") for n, c in tests], "at": _steps._now_z()}
    if not _steps._board_write("update", "posts", pid, {"audit": rec}):
        return 1, "audit: the board did not take it (is the board server running?)"
    return 0, "audit: on post %s (%d hits: %d change, %d helper, %d out; %d tests). Code edits are open." % (
        pid, len(hits), classes["change"], classes["helper"], classes["out"], len(tests))



def done(pid, db_path=None, root=None):
    """P3.1a: kitcore.landing.done, its 8 checks."""
    return _guide._landing_mod().done(pid, db_path=db_path, root=root)


def _active_cli(explicit=None):
    return "agy" if _kplatform.has("hook_format", "agy_hooks", _board_git._platform(explicit)) else "claude"


def _launcher(explicit=None):
    """CL26 / R5: the runtime a launcher (review, part, clerk) starts a session with: read from
    PLATFORM_RULES['launcher'] for _platform(), never a binary that is absent."""
    pl = _board_git._platform(explicit)
    mode = _board_git._rule("launcher", pl)
    if mode == "create_session":
        return "web"
    have = lambda b: shutil.which(b) is not None  # noqa: E731
    if mode == "invoke_subagent":
        return "agy" if have("agy") else ("claude" if have("claude") else None)
    if mode == "claude_bg":
        return "claude" if have("claude") else ("agy" if have("agy") else None)
    if _kplatform.has("host", "hosted_chat", pl):          # a hosted chat has no shell to start one in
        return None
    pref = [explicit, _kplatform.env_cli(), (_posts._kit_config().get("kit") or {}).get("cli")]
    for b in [str(x or "").strip().lower() for x in pref] + ["claude", "agy"]:
        if b in ("agy", "claude") and have(b):
            return b
    return None


NO_RUNTIME = ("NOT STARTED: no runtime to start a session here (not a Claude Code web session; neither `claude` nor "
              "`agy` on PATH)")


def review_sample(bars, seed=None):
    """P1.5a: delegated to kitcore.review.review_sample."""
    return _review.review_sample(bars, seed=seed)


def review_brief(p, seed=None):
    """P1.5a: delegated to kitcore.review.review_brief."""
    return _review.review_brief(p, seed=seed)


def _review_branch(name, rel, text, bases):
    """A branch of origin holding one more file on top of the first base that is here, made without touching the working
    tree, the index or any branch. Its name, or "" when origin did not take it."""
    base = next((b for b in bases if b and _common.git("rev-parse", "-q", "--verify", b + "^{commit}", cwd=K("ROOT")).returncode == 0), "")
    if not base:
        return ""
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(d, "i"))
        run = lambda *a, **k: _common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", *a,   # noqa: E731
                                          cwd=K("ROOT"), timeout=180, env=env, **k)
        blob = run("hash-object", "-w", "--stdin", input=text).stdout.strip()
        if not blob or run("read-tree", base).returncode or run("update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, rel)).returncode:
            return ""
        c = run("commit-tree", run("write-tree").stdout.strip(), "-p", base, "-m", "review prompt").stdout.strip()
        old = run("ls-remote", "origin", "refs/heads/" + name).stdout.split()
        if old and c:                                        # a second review: on top of the first, never forced
            run("fetch", "-q", "origin", "refs/heads/" + name)
            c = run("commit-tree", c + "^{tree}", "-p", c, "-p", old[0], "-m", "review prompt").stdout.strip() or c
        return name if c and run("push", "-q", "origin", "%s:refs/heads/%s" % (c, name)).returncode == 0 else ""


def review(pid=None, train=None, dry_run=False, force=False, db_path=None, cli=None):
    """Write a review prompt and start it as a background session (Claude Code CLI or agy): a step review
    (pid) or a whole-train review (train). Idempotent: a review already started is not started again."""
    c = _posts._kit_config()
    k = c.get("kit") or {}
    pl = _board_git._platform(cli)
    slug = _posts._slug(c.get("project") or "project")
    if train and not pid:   # the owner, 2026-12-04: milestone reviews are the only reviews; no train cross-review
        return 1, ("NOT STARTED: no train cross-review (the owner, 2026-12-04: the milestone review is the only review); "
                   "train %s" % train)
    if train and not pid:
        posts, _ = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=db_path)
        steps = sorted([(str(p.get("created_at") or ""), i) for i, p in posts.items()
                        if not p.get("removed") and _posts._slug(p.get("train") or "").replace("p-", "", 1) == _posts._slug(train).replace("p-", "", 1)])
        done_n = sum(1 for _, i in steps if _state.parse_status(posts[i]).raw == "complete" or posts[i].get("column") == "done")
        pid = steps[-1][1] if steps else "_orchestrator"
        rid = "CR-train-%s-%d" % (_posts._slug(train, 24), done_n)
        part, project = "the whole train", train
        scope = ("This is a CROSS REVIEW of the whole train `%s` (%d steps complete): read every step, then answer the three "
                 "questions for the train as a whole; your comment goes under its latest post `%s`." % (train, done_n, pid))
    else:
        p = _posts._get_post(pid, db_path=db_path) or {}
        if not _launch._step_needs_review(p, c):   # the owner, 2026-12-04: only a milestone step is reviewed, --force or not
            return 1, ("NOT STARTED: %s is not a milestone step: only milestone steps get a review (the owner, "
                       "2026-12-04)" % pid)
        if p.get("review") and not dry_run:   # one review per step: a redirect is fixed and landed, never re-reviewed
            return 1, ("NOT STARTED: %s was reviewed already (%s, %s): one review per step (the owner, 2026-12-04); "
                       "fix what it asked, test it, land" % (pid, p.get("review"), p.get("review_id") or "?"))
        rid = "CR-%s" % pid
        part, project = str(p.get("part") or pid), str(p.get("train") or "")
        scope = ("The step `%s` (part %s, train `%s`) is complete: review it AND the question its train serves, not only "
                 "this step." % (pid, part, project))
        scope = scope + review_brief(dict(p, _id=pid))
        if _board_git.artifact_here():   # M11 (CR-m11) / R5: web review's first pull reads only the step's documents
            scope += (" The board, on the web: `python3 -I .kit/kit.py resume --role review --post %s` prints the one "
                      "filtered read to make first (CL91)." % pid)
        br = str((p.get("proof") or {}).get("branch") or p.get("branch") or "")
        if br and _launch.lands_after_review() and force and not dry_run:
            # CL71: a review started again reads the branch as it is now: that commit is what it lands (CL57's third review)
            _common.git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (br, br), timeout=300, cwd=K("ROOT"))
            tip = _common.git("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br, cwd=K("ROOT")).stdout.strip()
            if tip and tip != p.get("review_commit") and _steps._board_write("update", "posts", pid, {"review_commit": tip}):
                p = dict(p, review_commit=tip)
        if br and _launch.lands_after_review():
            scope += (" Its work is on branch `%s`%s, not on the trunk: read and run it there (`git fetch origin %s && git worktree add "
                      "/tmp/review-%s origin/%s`)." % (br, (" at %s" % str(p["review_commit"])[:9]) if p.get("review_commit") else "", br, _posts._slug(pid, 30), br))
    if force:
        # a second review of the same step is a new review: its own id and comment, the first one kept
        base, n = rid, 2
        while os.path.exists(os.path.join(K("ROOT"), ".kit", "run", rid + ".md")):
            rid = "%s-%d" % (base, n)
            n += 1
    session = "%s-review-%s" % (slug, _posts._slug(rid[3:], 30))
    # a dry run shows what an explicitly named CLI would run (nothing runs, so its binary need not be here)
    run = cli if (dry_run and cli in ("agy", "claude")) else _launcher(cli)
    # the guide of the runtime that runs the review (PLATFORM_RULES['consultant_template'])
    tpl_pl = run if run in ("agy", "claude") else pl
    cands = tuple(os.path.join(K("ROOT"), ".kit", rel) for rel in _board_git._rule("consultant_template", tpl_pl))
    tpl, tpl_path = None, cands[0]
    for cand in cands:
        if os.path.isfile(cand):
            tpl_path = cand
            with open(cand, encoding="utf-8") as fh:
                tpl = fh.read()
            break
    if tpl is None:
        return 1, "no %s (reinstall the kit)" % tpl_path
    orch_doc = _posts._get_post("_orchestrator", db_path=db_path) or {}
    # CL49: the review reports to the orchestrator that launched it (this session), unless another claims the step
    launcher = _sessions.orchestrator_here()
    orch_id = launcher.get("orchestrator") or _sessions.step_owner(_posts._get_post(pid, db_path=db_path) if pid else {},
                                                         {"_orchestrator": orch_doc}, review=True)["address"] or ("%s-orchestrator" % slug)
    if launcher.get("orchestrator_name") and launcher["orchestrator_name"] != orch_id:
        orch_id = "%s (session name `%s`, device `%s`)" % (orch_id, launcher["orchestrator_name"], launcher["orchestrator_device"])
    for key, val in (("<SCOPE>", scope), ("<SESSION>", session), ("<REVIEW_ID>", rid), ("<POST_ID>", pid),
                     ("<PART>", part), ("<PROJECT_ID>", project or "(none)"), ("<ORCH_ID>", orch_id)):
        tpl = tpl.replace(key, val)
    run_dir = os.path.join(K("ROOT"), ".kit", "run")
    out = os.path.join(run_dir, rid + ".md")
    if os.path.exists(out) and not force and not dry_run:
        return 0, "review %s already started (prompt %s); --force to start it again" % (rid, os.path.relpath(out, K("ROOT")))
    text = "Your prompt is %s: read it and do it." % os.path.relpath(out, K("ROOT"))
    # CL26: `run` is the runtime this runs in, never kit.cli's binary when it is absent
    if run == "web":
        # .kit/run is not in git: a cloud session never had this prompt (no web review ever read one). It goes on a branch
        # of its own, on top of the work it reviews.
        rel, rev = "docs/prompts/%s.md" % rid, ""
        if not dry_run:
            rev = _review_branch("review-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", pid if pid and not train else rid)[:60], rel, tpl,
                                 [str((_posts._get_post(pid, db_path=db_path) or {}).get("review_commit") or ""), "HEAD"])
            if not rev and not os.environ.get("KIT_NO_LAUNCH"):
                return 1, ("review %s NOT STARTED: its prompt could not be pushed to a branch of origin, and a web session reads only what "
                           "is there (push access?): `kit.py review %s --force` again" % (rid, pid or "--train %s" % train))
            text = "Your prompt is %s: read it and do it." % rel
        call = {"title": "Review %s" % rid, "source_url": _checkout._github_url(),
                "source_revision": rev or _common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=K("ROOT")).stdout.strip() or "main",
                "prompt": text, "tags": ["review"]}      # CL30: the guard checks a tagged launch's prompt
        start = ("review %s NOT STARTED by the kit (a web session cannot start one): prompt %s written; start it "
                 "now with the claude-code-remote `create_session` tool: %s then `python3 -I .kit/kit.py review %s --session-id <its id>`"
                 % (rid, os.path.relpath(out, K("ROOT")), json.dumps(call, ensure_ascii=False),
                    ("--train %s" % train) if train else pid))   # a train review is recorded on its train, never a step's post
    elif run == "agy":
        cmd = ["agy"] + _steps._agy_mode_args(k) + ["-p", text]
    elif run is None:
        start = None
    else:
        mode = _steps.permission_mode(k)
        model = ((k.get("claude_cli_roles") or {}).get("consultant") or {}).get("model") or "opus"
        cmd = ["claude", "--bg", "-n", session, "--permission-mode", mode]
        if model != "inherit":
            cmd += ["--model", model]
        cmd.append(text)
    if dry_run:
        how = " ".join(cmd) if run in ("agy", "claude") else ("create_session (web)" if run == "web" else NO_RUNTIME)
        return 0, "would write %s and run: %s\n\n%s" % (os.path.relpath(out, K("ROOT")), how, tpl)
    os.makedirs(run_dir, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(tpl)
    if os.environ.get("KIT_NO_LAUNCH"):
        return 0, "review %s prompt written (KIT_NO_LAUNCH: not started)" % rid
    if launcher and pid and not pid.startswith("_"):     # CL49: who this review reports to, on the step's post
        _steps._board_write("update", "posts", pid, {"review_orchestrator": launcher["orchestrator"],
                                              "review_orchestrator_name": launcher["orchestrator_name"],
                                              "review_orchestrator_device": launcher["orchestrator_device"]})
    if run == "web":
        return 0, start
    if run is None:
        return 1, "review %s %s. Its prompt is %s: start it by hand." % (rid, NO_RUNTIME, os.path.relpath(out, K("ROOT")))
    try:
        subprocess.Popen(cmd, cwd=K("ROOT"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True,
                         env=dict({kk: vv for kk, vv in os.environ.items() if kk != "CLAUDE_CODE_TASK_LIST_ID"}, KIT_ROLE="review"))
    except OSError as e:
        return 1, "review %s NOT STARTED: %s could not run (%s). Its prompt is %s." % (rid, cmd[0], e,
                                                                                        os.path.relpath(out, K("ROOT")))
    return 0, "review %s started (%s)" % (rid, "agy -p" if run == "agy" else ("session " + session))


