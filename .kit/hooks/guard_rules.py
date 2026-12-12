"""The rules of the kit's one PreToolUse guard (P2.1; guard.py runs them): stateless, it refuses and never writes but its CN1 burst record and LG4's hop rows.

  Bash / agy run_command: the gestures that destroy work (a recursive rm, find -delete or inline rmtree outside /tmp;
      git clean; git reset --hard; git branch -D; a force push; deleting a remote branch); git add of a path in
      `kit.guard.never_add` or landing.SECRETS; a loop or a burst of headless sessions without the canary (CN1); a
      launch past the device's session cap. The command is parsed with shlex, so a commit message that MENTIONS
      rm -rf is not refused (a guard that refuses too much gets disabled).
  Agent / Task / agy invoke_subagent: more than 3 sub-agents in one burst without a canary burst first (CN1).
  ArtifactData (§ 3.4): (a) a write outside this repo's scope; (b) a hand-written write of the fields only the kit
      writes on a step post (a completion: status complete/done, the Done lane, `proof`; a `loop`) unless its document
      is a file the kit planned (.kit/run/artifact/out) or a call board_store.plan_artifact() recorded; CL91's read rule
      (a board read goes to files and is bounded).
  create_session (the orchestrator): a part only from the record `kit.py launch` wrote, from its step's repo (CL26); a
      tagged launch only with the kit's prompt; a successor orchestrator with its `source_url` (F31).
  send_message / SendMessage: more than 200 characters, or a table, a quote or a code block (CL38), and asking the
      owner whether to push (R6); the clerk's verbatim forward ("Board comment from the owner ...") passes at any length.
      LG4: past the hop cap between two sessions about one post with no owner word and no new commit, or the same
      text again inside the debounce window (kitcore/loop_guard.py, which keeps its rows).

Claude Code: exit 2 with the reason on stderr. agy: {"decision": "allow"|"deny", "reason": ...}. The owner's own
sessions (KIT_ROLE=owner) pass the board and launch rules, never the destructive ones.
"""
import fnmatch
import glob
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import contextlib
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sessions import config, in_setup, is_claude_payload, limit, project_dir  # noqa: E402,F401

OPERATORS = {";", "&&", "||", "|", "&", "(", ")", "|&", ";;", "\n"}
WRAPPERS = {"sudo", "command", "env", "nohup", "time", "exec", "builtin"}
DESTRUCTIVE_EXEC = {"rm", "unlink", "shred", "sh", "bash", "zsh", "dash"}
INLINE_TREE_DELETE_RE = re.compile(
    r"(?:\bshutil\.rmtree|\.rmSync|\.rmdirSync|\bfs\.promises\.rm|\bFileUtils\.rm_rf)\s*\(\s*(?:(['\"])([^'\"]*)\1)?"
)


def _is_under_tmp(path: str, cwd: str | None = None) -> bool:
    if not path or not os.path.isabs(path):
        return False
    norm = os.path.normpath(path)
    real = os.path.realpath(path)
    tmp_real = os.path.realpath("/tmp")
    return (norm.startswith("/tmp/") or norm.startswith(tmp_real + os.sep)) and real.startswith(tmp_real + os.sep)


def _matches_never_add(path: str, never_add, allow_add) -> bool:
    norm = path.lstrip("./")
    base = os.path.basename(norm)
    if any(norm.endswith(x) or base == x for x in allow_add):
        return False
    return any(fnmatch.fnmatch(norm, g) or fnmatch.fnmatch(base, g) or fnmatch.fnmatch(path, g) for g in never_add)


def _git_add_candidates(base_dir: str, targets: list[str], all_mode: bool, update_mode: bool) -> list[str]:
    if not base_dir or not os.path.isdir(base_dir):
        return []
    r = subprocess.run(["git", "-C", base_dir, "status", "--porcelain", "-uall"], capture_output=True, text=True, timeout=10)
    files = []
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            if len(line) < 4:
                continue
            status = line[:2]
            if update_mode and not all_mode and status == "??":
                continue
            p = line[3:].strip()
            if " -> " in p:
                p = p.split(" -> ", 1)[1]
            p = p.strip('"')
            files.append(p)
    else:
        for root, dirs, fnames in os.walk(base_dir):
            dirs[:] = [d for d in dirs if d != ".git"]
            for fn in fnames:
                files.append(os.path.relpath(os.path.join(root, fn), base_dir))
    if all_mode or not targets or any(t in (".", "./", "..", "*") for t in targets):
        return files
    norm_targets = [os.path.normpath(t).rstrip("/") for t in targets]
    out = []
    for f in files:
        nf = os.path.normpath(f)
        if any(nf == nt or nf.startswith(nt + os.sep) for nt in norm_targets):
            out.append(f)
    return out


def segments(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    out, cur = [], []
    try:
        tokens = list(lexer)
    except ValueError:  # an unbalanced quote: let the shell report it, judge the words we have
        tokens = command.split()
    for t in tokens:
        if t in OPERATORS or (t and set(t) <= set(";&|()")):     # shlex joins a run: `);`, `)&&`
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        out.append(cur)
    return out


def strip_prefix(words: list[str]) -> list[str]:
    while words and ("=" in words[0] and not words[0].startswith("-") and words[0].split("=")[0].isidentifier()):
        words = words[1:]  # FOO=bar cmd
    while words and words[0] in WRAPPERS:
        words = words[1:]
        while words and words[0].startswith("-"):
            words = words[1:]
    if words and words[0] == "xargs":
        words = words[1:]
        while words and words[0].startswith("-"):
            words = words[1:]
    return words


# L1 (the owner, 2026-12-10): the trunk moves only through `kit.py land`, which merges on the trunk as it is now and runs
# the runner's own selection on the merged tree first. Phases 0-4 bypassed it (direct commits and pushes to main, test
# lists picked by hand: P4.1b broke P3.8 and P3.2c), and pull requests merged by hand became a second record beside the
# board. `land` pushes from its own process, never through this tool, so only an agent's own push or merge is refused.
LAND_ONLY = ("%s: the trunk (%s) moves only through `kit.py land <post>` (or `kit.py land --branch <branch>` for work "
             "with no post): it merges on the trunk as it is now and runs the suites the change reaches first (L1)")
PR_MERGE_API = re.compile(r"(?:^|/)pulls/\d+/(?:merge|ccr/auto_merge)$")


def _git_dirs(start):
    """(the work tree's top, its git dir, the common git dir) at `start` or above, read without running git (B1)."""
    d = os.path.abspath(start or os.getcwd())
    while True:
        dot = os.path.join(d, ".git")
        if os.path.isfile(dot):                        # a worktree: `gitdir: <path>`
            try:
                with open(dot, encoding="utf-8") as fh:
                    line = fh.read().strip()
            except OSError:
                return d, "", ""
            dot = line.split(":", 1)[1].strip() if line.startswith("gitdir:") else ""
            dot = dot if os.path.isabs(dot) else os.path.join(d, dot)
        if dot and os.path.isdir(dot):
            common = dot
            try:
                with open(os.path.join(dot, "commondir"), encoding="utf-8") as fh:
                    c = fh.read().strip()
                common = c if os.path.isabs(c) else os.path.join(dot, c)
            except OSError:
                pass
            return d, os.path.realpath(dot), os.path.realpath(common)
        up = os.path.dirname(d)
        if up == d:
            return "", "", ""
        d = up


def _head_branch(start):
    """The branch checked out at `start` (or above it), read from .git/HEAD without running git (B1)."""
    _, gd, _ = _git_dirs(start)
    if not gd:
        return ""
    try:
        with open(os.path.join(gd, "HEAD"), encoding="utf-8") as fh:
            head = fh.read().strip()
    except OSError:
        return ""
    return head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else ""


def _remote_url(start, name):
    """The url of remote `name` in the repo at `start`, read from its config file, or ''."""
    _, _, common = _git_dirs(start)
    if not common:
        return ""
    try:
        with open(os.path.join(common, "config"), encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return ""
    sec = re.search(r'^\s*\[remote "%s"\]\s*$(.*?)(?=^\s*\[|\Z)' % re.escape(name), text, re.M | re.S)
    url = (re.search(r"^\s*pushurl\s*=\s*(.+?)\s*$", sec.group(1), re.M) or
           re.search(r"^\s*url\s*=\s*(.+?)\s*$", sec.group(1), re.M)) if sec else None
    return url.group(1).strip('"') if url else ""


def _repo_key(url, base):
    """One name for where a url points: a local path is its real path, a hosted repo its `owner/repo`."""
    u = url.strip().rstrip("/")
    u = u[:-4] if u.endswith(".git") else u
    if not u:
        return ""
    scp = "://" not in u and re.match(r"^[^/]+:", u) and not re.match(r"^[A-Za-z]:[\\/]", u)   # git's rule: host:path
    if "://" not in u and not scp:
        return os.path.realpath(u if os.path.isabs(u) else os.path.join(base, u))
    path = u.split("://", 1)[1].split("/", 1)[-1] if "://" in u else u.split(":", 1)[1]
    return "/".join(path.split("/")[-2:]).lower()


def _push_target(remote, cwd):
    """CA1: where `git push <remote>` run at `cwd` goes, as a _repo_key, or '' when it cannot be read."""
    top = _git_dirs(cwd)[0] or os.path.abspath(cwd or os.getcwd())
    if remote == ".":
        return ""
    if "/" in remote or ":" in remote:
        return _repo_key(remote, os.path.abspath(cwd or os.getcwd()))
    url = _remote_url(cwd, remote)
    return _repo_key(url, top) if url else ""


def trunk_push(rest, trunk, cwd, project=None):
    """L1: why `git push <rest>` moves the trunk, or None. CA1: only this project's trunk: a push whose remote is
    read to be another repo (a scratch origin, a path) passes; one that cannot be read is judged as this project's."""
    pos, skip = [], False
    for a in rest:
        if skip:
            skip = False
            continue
        if a in ("-o", "--push-option", "--repo", "--receive-pack", "--exec"):
            skip = True
            continue
        if not a.startswith("-"):
            pos.append(a)
    if project is not None:
        mine = _push_target("origin", project)
        there = _push_target(pos[0] if pos else "origin", cwd)
        if mine and there and mine != there:
            return None
    if any(a in ("--all", "--mirror") for a in rest):
        return LAND_ONLY % ("a push of every branch", trunk)
    refs = pos[1:]
    for r in refs:
        dst = r.split(":", 1)[1] if ":" in r else r
        if dst in (trunk, "refs/heads/" + trunk):
            return LAND_ONLY % ("a push to the trunk", trunk)
    if not refs and _head_branch(cwd) == trunk:
        return LAND_ONLY % ("a push from the trunk", trunk)
    return None


def pr_merge(cmd, args):
    """L1: why this command merges a pull request (the trunk by hand), or None."""
    if cmd == "gh" and args[:2] == ["pr", "merge"]:
        return LAND_ONLY % ("a pull request merged by hand", "the PR's base")
    if cmd == "gh" and args[:1] == ["api"] and any(PR_MERGE_API.search(a.split("?", 1)[0]) for a in args[1:]):
        return LAND_ONLY % ("a pull request merged by hand", "the PR's base")
    return None


def verdict(words: list[str], never_add=(), allow_add=(), cwd: str | None = None, trunk: str = "main",
            project: str | None = None) -> str | None:
    words = strip_prefix(words)
    if not words:
        return None
    cmd = words[0].rsplit("/", 1)[-1]
    args = words[1:]

    if cmd in ("bash", "sh", "zsh") and "-c" in args:
        i = args.index("-c")
        if i + 1 < len(args):
            return check(args[i + 1], never_add, allow_add, cwd=cwd, trunk=trunk, project=project)
        return None
    if cmd in ("bash", "sh", "zsh") and args and not args[0].startswith("-"):
        return verdict(args, never_add, allow_add, cwd=cwd, trunk=trunk, project=project)

    if cmd.startswith(("python", "pypy")) or cmd in ("node", "nodejs", "bun", "deno", "ruby", "perl"):
        # only the code right after -c/-e is code: a "-c" after a script name (or "-", stdin) is the script's own
        # argument (2026-11-23: `python3 - <<EOF` whose text named "-c" was refused)
        for k, flag in enumerate(args):
            if flag in ("-c", "-e", "--eval"):
                for m in INLINE_TREE_DELETE_RE.finditer(args[k + 1] if k + 1 < len(args) else ""):
                    target = m.group(2) or ""
                    if not _is_under_tmp(target, cwd):
                        return f"inline {cmd} {flag} recursive delete outside /tmp ({target or 'dynamic target'})"
                break
            if not flag.startswith("-") or flag == "-":
                break

    if cmd == "rm":
        flags, targets, after_dd = [], [], False
        for a in args:
            if not after_dd and a == "--":
                after_dd = True
                continue
            if not after_dd and a.startswith("-"):
                flags.append(a)
            else:
                targets.append(a)
        recursive = any(a in ("--recursive",) or (not a.startswith("--") and set("rR") & set(a[1:])) for a in flags)
        outside = [t for t in targets if not _is_under_tmp(t, cwd)]
        if recursive and (outside or not targets):
            return f"a recursive rm outside /tmp ({' '.join(outside[:3]) or 'targets from stdin'})"
        return None

    if cmd == "find":
        roots = []
        for a in args:
            if a.startswith("-") or a in ("!", "(", ")"):
                break
            roots.append(a)
        all_in_tmp = bool(roots) and all(_is_under_tmp(r, cwd) for r in roots)
        if "-delete" in args and not all_in_tmp:
            return "find -delete outside /tmp"
        for idx, a in enumerate(args):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                sub = []
                for tok in args[idx + 1:]:
                    if tok in (";", "+"):
                        break
                    sub.append(tok)
                sub_clean = strip_prefix(sub)
                if not sub_clean:
                    continue
                scmd = sub_clean[0].rsplit("/", 1)[-1]
                if scmd == "rm" and all_in_tmp:
                    continue
                if scmd in DESTRUCTIVE_EXEC:
                    return f"find {a} {scmd} outside /tmp"
                v = verdict(sub_clean, never_add, allow_add, cwd=cwd, trunk=trunk, project=project)
                if v:
                    return f"find {a}: {v}"
        return None

    pr = pr_merge(cmd, args)
    if pr:
        return pr
    if cmd == "git":
        i = 0
        git_cwd = cwd
        while i < len(args) and args[i].startswith("-"):
            if args[i] == "-C" and i + 1 < len(args):
                val = args[i + 1]
                git_cwd = val if os.path.isabs(val) else os.path.join(git_cwd or os.getcwd(), val)
                i += 2
            elif args[i] in ("-c", "--git-dir", "--work-tree", "--namespace"):
                i += 2
            else:
                i += 1
        if i >= len(args):
            return None
        sub, rest = args[i], args[i + 1:]
        if sub == "branch" and ("-D" in rest or ("--delete" in rest and "--force" in rest)):
            return "git branch -D (force-deleting a branch)"
        if sub == "clean" and not ({"-n", "--dry-run"} & set(rest)) and not any(
                a.startswith("-") and not a.startswith("--") and "n" in a for a in rest):
            return "git clean"
        if sub == "reset" and "--hard" in rest:
            return "git reset --hard"
        # SW1: --no-verify and core.hooksPath are not refused: the kit's pre-push refuses nothing since 854a059d (the
        # owner, 2026-12-02: "kill the hook"), so a refusal here guarded nothing and said what is no longer true
        if sub == "push":
            if any(a in ("--force", "-f", "--force-with-lease", "--force-if-includes") or a.startswith("--force-with-lease=")
                   or (a.startswith("-") and not a.startswith("--") and "f" in a[1:]) for a in rest):
                return "a force push"
            if any(a.startswith("+") for a in rest):
                return "a force push (a +refspec)"
            if any(a == "--delete" or (a.startswith("-") and not a.startswith("--") and "d" in a[1:])
                   or (a.startswith(":") and len(a) > 1) for a in rest):
                return "deleting a remote branch (the owner's call)"
            to_trunk = trunk_push(rest, trunk, git_cwd, project)
            if to_trunk:
                return to_trunk
        if sub == "add" and never_add:
            flags, targets, after_dd = [], [], False
            for a in rest:
                if not after_dd and a == "--":
                    after_dd = True
                    continue
                if not after_dd and a.startswith("-"):
                    flags.append(a)
                else:
                    targets.append(a)
            bad = [a for a in targets if _matches_never_add(a, never_add, allow_add)]
            if bad:
                return f"git add of a file the config never lets in ({' '.join(bad)})"
            all_mode = any(f in ("-A", "--all") or (not f.startswith("--") and "A" in f[1:]) for f in flags)
            update_mode = any(f in ("-u", "--update") or (not f.startswith("--") and "u" in f[1:]) for f in flags)
            base_dir = git_cwd or os.getcwd()
            has_broad = all_mode or update_mode or any(
                t in (".", "./", "..", "*") or os.path.isdir(os.path.join(base_dir, t))
                for t in targets
            )
            if has_broad:
                cands = _git_add_candidates(base_dir, targets, all_mode, update_mode)
                hits = [f for f in cands if _matches_never_add(f, never_add, allow_add)]
                if hits:
                    return f"git add would stage a file the config never lets in ({' '.join(hits[:5])})"
    return None


_VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))")


def expand(words: list[str], known: dict) -> list[str]:
    """LQ1: `$D` and `${D}` in a word, from what the command itself assigned (`D=/tmp/x && rm -rf $D`) or the
    environment; a name neither gives stays as written (and its path stays unknown)."""
    def one(m):
        n = m.group(1) or m.group(2)
        v = known.get(n, os.environ.get(n))
        return v if v is not None else m.group(0)
    return [_VAR.sub(one, w) if "$" in w else w for w in words]


def assigned(words: list[str], known: dict) -> None:
    """A segment of only `NAME=value` words sets those names for the segments after it."""
    if words and all(re.match(r"^[A-Za-z_]\w*=", w) for w in words):
        for w in words:
            n, _, v = w.partition("=")
            if "$(" not in v and "`" not in v:
                known[n] = expand([v], known)[0]


def cd_kept(command: str) -> bool:
    """CA1: True when a `cd` in `command` holds for every later segment; a subshell, `popd`, `||`, a pipe or `&` can
    undo it, and then no cd is followed (the command is judged where it starts)."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    try:
        toks = list(lexer)
    except ValueError:
        return False
    return not ({"(", ")", "||", "|", "&", "|&", "popd"} & set(toks))


def moved_to(seg: list[str], cwd: str | None) -> str | None:
    """CA1: the folder a `cd <dir>` / `pushd <dir>` segment moves the rest of the command to, else `cwd`."""
    if len(seg) == 2 and seg[0] in ("cd", "pushd") and not seg[1].startswith("-"):
        d = os.path.expanduser(seg[1])
        return os.path.normpath(d if os.path.isabs(d) else os.path.join(cwd or os.getcwd(), d))
    return cwd


def check(command: str, never_add=(), allow_add=(), cwd: str | None = None, trunk: str = "main",
          project: str | None = None) -> str | None:
    """The first refusal for `command`, run at `cwd`; `project` is the repo whose trunk is guarded (default: cwd)."""
    known = {}
    project = cwd if project is None else project
    follow = cd_kept(command)
    for seg in segments(command):
        assigned(seg, known)
        seg = expand(seg, known)
        cwd = moved_to(seg, cwd) if follow else cwd
        v = verdict(seg, never_add, allow_add, cwd=cwd, trunk=trunk, project=project)
        if v:
            return v
    return None


def session_launches(command: str) -> int:
    """How many new agent sessions a command starts: `claude ... --bg` or `agy ... -p/--print`, counted per segment."""
    n = 0
    for seg in segments(command):
        w = strip_prefix(seg)
        if not w:
            continue
        exe = w[0].rsplit("/", 1)[-1]
        if exe == "claude" and "--bg" in w[1:]:
            n += 1
        elif exe == "agy" and ({"-p", "--print", "--prompt"} & set(w[1:])):
            n += 1
    return n


# ---- CN1: every batch starts with a canary ---------------------------------------------------------------------------
# The owner (2026-12-02, after MAP2 run 8 spent 144 sessions on a check that matched itself): "That should come standard
# in board". A shell loop of headless sessions, or a burst of more than 3 sub-agents, goes through `kit.py batch`: one item
# per kind first, checked, then the rest under a threshold.
LOOP_OPEN = {"for", "while", "until", "select"}
FANOUT = {"xargs", "parallel"}
LEAD = {"do", "then", "else", "{", "!"}
# signal: CN1's task (2026-12-02) decides what a burst is, "more than 3 sub-agents at once"; 60 s only groups launches
# made in one turn (CR-cn1 review 1 reproduced it: 3 launches pass, a 4th inside 60 s is refused). Not yet measured on
# sub-agent launch data: the usage ledger holds none (LF1, 2026-12-04)
BURST_S = 60
BURST_MAX = 3         # signal: CN1's task (2026-12-02), "more than 3 sub-agents at once" go through the canary first
CANARY_TTL_S = 7200   # signal: a canary burst that ended in this session decides; 2 hours only bounds its age (CN1 not_checked)
BATCH_HOW = ("python3 -I .kit/kit.py batch run ITEMS.json (one item per kind first, checked, then the rest, stopped when "
             "errors or flags pass the threshold); in Python: canary.run_batch(items, run_item, kind=...)")


SHELLS = {"bash", "sh", "zsh", "dash"}
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
PYTHONS = re.compile(r"^python(\d+(\.\d+)?)?$")


def _base(word: str) -> str:
    return word.rsplit("/", 1)[-1]


# options of a fan-out (xargs, parallel) or a wrapper that take their value as the next word (CN1 review 2: `-P 4`)
VALUE_OPTS = {
    "xargs": {"-P", "-n", "-I", "-a", "-L", "-s", "-d", "-E", "--max-procs", "--max-args", "--arg-file", "--delimiter",
              "--eof", "--max-lines", "--max-chars", "--process-slot-var"},
    "parallel": {"-P", "-n", "-N", "-I", "-a", "-j", "-S", "-C", "-d", "-E", "--jobs", "--max-args", "--arg-file",
                 "--sshlogin", "--colsep", "--delimiter", "--joblog", "--results", "--timeout", "--delay"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "nice": {"-n", "--adjustment"},
    "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "--user", "--group"},
    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"},
}
SHELL_C = re.compile(r"^-[A-Za-z]*c$")             # -c, -lc, -ec, -xc: the next word is the command


def _assign(word: str) -> bool:
    return "=" in word and not word.startswith("-") and word.split("=")[0].isidentifier()


def _command_words(words: list[str]) -> list[str]:
    """The words of the command a line really runs: past `do`/`then`, VAR=x, env/sudo/nohup..., and past xargs,
    parallel, timeout, nice, stdbuf with their options and the options' values (`xargs -P 4 -n 1 env A=1 claude`)."""
    w = list(words)
    while w and w[0] in LEAD:
        w = w[1:]
    while True:
        before = w
        while w and _assign(w[0]):
            w = w[1:]
        if w and (_base(w[0]) in FANOUT | {"timeout", "nice", "stdbuf"} or w[0] in WRAPPERS):
            lead, w = _base(w[0]), w[1:]
            while w and w[0].startswith("-") and w[0] not in ("--",):
                opt, w = w[0], w[1:]
                if opt in VALUE_OPTS.get(lead, ()) and w:
                    w = w[1:]
            if w and w[0] == "--":
                w = w[1:]
            if lead == "timeout" and w and re.match(r"^\d+(\.\d+)?[smhd]?$", w[0]):
                w = w[1:]
        if w == before:
            return w


def _headless(words: list[str]) -> bool:
    """True when these words start a headless agent session: `claude -p|--print`, `agy -p|--print|--prompt`, also
    through `npx|bunx [...]claude-code`."""
    w = _command_words(words)
    if w and _base(w[0]) in ("npx", "bunx", "pnpx"):
        w = [x for x in w[1:] if not x.startswith("-") or x in ("-p", "--print", "--prompt")]
        if w and "claude-code" in w[0]:
            w = ["claude"] + w[1:]
    if not w:
        return False
    exe, rest = _base(w[0]), set(w[1:])
    return (exe == "claude" and bool({"-p", "--print"} & rest)) or (exe == "agy" and bool({"-p", "--print", "--prompt"} & rest))


def _through_batch(seg: list[str]) -> bool:
    """The command this segment RUNS is `kit.py batch` or canary.py (after env, wrappers, python and its options); a
    word that only mentions them (a prompt, an echo) waives nothing (CN1 review)."""
    w = list(seg)
    while w and w[0] in LEAD:
        w = w[1:]
    w = strip_prefix(w)
    if w and PYTHONS.match(_base(w[0])):
        w = w[1:]
        while w and w[0].startswith("-"):
            w = w[1:]
    if not w:
        return False
    return _base(w[0]) == "canary.py" or (_base(w[0]) == "kit.py" and len(w) > 1 and w[1] == "batch")


def _inner_commands(seg: list[str]):
    """(text or words, under_fanout) for each command this segment hands to another: `sh|bash -c '<cmd>'` anywhere
    in it (after xargs, parallel or find -exec too), `eval ...`, and the words of `find ... -exec <cmd> ;`."""
    fan = False
    for i, x in enumerate(seg):
        b = _base(x)
        if b in FANOUT or x in FIND_EXEC:
            fan = True
        if b in SHELLS:
            j = next((k for k in range(i + 1, len(seg)) if SHELL_C.match(seg[k])), None)
            if j is not None and j + 1 < len(seg):
                yield seg[j + 1], fan
        if x in FIND_EXEC:
            words = []
            for y in seg[i + 1:]:
                if y in (";", "\\;", "+"):
                    break
                words.append(y)
            yield words, True
    for i, x in enumerate(seg):            # GNU parallel runs its command, or its ::: arguments, through a shell
        if _base(x) != "parallel":
            continue
        rest = seg[i + 1:]
        while rest and rest[0].startswith("-") and rest[0] != "--":
            opt, rest = rest[0], rest[1:]
            if opt in VALUE_OPTS["parallel"] and rest:
                rest = rest[1:]
        if rest and rest[0] == "--":
            rest = rest[1:]
        if rest and rest[0] == ":::":          # no command: each argument is one
            for a in rest[1:]:
                if a in (":::", "::::", ":::+"):
                    break
                yield a, True
        elif rest and " " in rest[0]:          # a quoted command: 'claude -p {}'
            yield rest[0], True
    w = strip_prefix([x for x in seg if x not in LEAD])
    if w and w[0] == "eval" and len(w) > 1:
        yield " ".join(w[1:]), False


def batch_refusal(command: str, looped: bool = False) -> str | None:
    """A shell loop (for/while/until, xargs, parallel, find -exec) of `claude -p` sessions, or more than 3 in one
    command, without `kit.py batch`: the reason, else None. Only a segment that runs kit.py batch or canary.py is
    waived; a loop inside `sh -c`, `eval` or a fan-out's command is looked into. `looped`: this text is itself run
    once per item (the command of xargs, parallel or find -exec)."""
    segs = []
    for seg in segments(command):          # shlex keeps a run of operators as one word (`);`): split there too
        cur = []
        for t in seg:
            if t and all(ch in ";&|()" for ch in t):
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append(t)
        if cur:
            segs.append(cur)
    depth, launches, loops = (1 if looped else 0), 0, 0
    for seg in segs:
        if _through_batch(seg):
            continue
        w = list(seg)
        while w and w[0] in LEAD:
            w = w[1:]
        if w and w[0] in LOOP_OPEN:
            depth += 1
        if w and w[0] == "done":
            depth = max(0, depth - 1)
        for inner, fan in _inner_commands(seg):
            if isinstance(inner, list):
                if _headless(inner):
                    loops += 1
                continue
            r = batch_refusal(inner, looped=bool(fan or depth))
            if r:
                return r
        if _headless(seg):
            launches += 1
            lead = seg[:seg.index(next((t for t in seg if _base(t) in ("claude", "agy") or "claude-code" in t), seg[-1]))]
            fan = any(_base(x) in FANOUT or x in FIND_EXEC for x in lead)
            loops += bool(depth or fan)
    if loops:
        return "a loop of headless agent sessions (claude -p / agy -p) without the canary"
    if launches > BURST_MAX:
        return "%d headless agent sessions in one command without the canary" % launches
    return None


def _burst_file(root: str) -> str:
    return os.path.join(root or ".", ".kit", "run", "agent_bursts.json")


def burst_refusal(session: str, root: str, now: float | None = None, n: int = 1) -> str | None:
    """CN1: a sub-agent launch that makes the current burst (launches under BURST_S apart) more than BURST_MAX, when no
    canary burst (BURST_MAX or fewer, ended) ran in this session in the last CANARY_TTL_S: the reason. Records the launch
    when it is let through."""
    import time as _t
    now = _t.time() if now is None else now
    path = _burst_file(root)
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    mine = st.get(session) or {"launches": [], "canary_at": 0}
    times = [t for t in mine.get("launches", []) if now - t < CANARY_TTL_S]
    burst = []
    for t in sorted(times):                    # the last run of launches each under BURST_S after the one before
        if burst and t - burst[-1] >= BURST_S:
            if len(burst) <= BURST_MAX:
                mine["canary_at"] = burst[-1]   # a small burst that ended: a canary
            burst = []
        burst.append(t)
    if burst and now - burst[-1] >= BURST_S:
        if len(burst) <= BURST_MAX:
            mine["canary_at"] = burst[-1]
        burst = []
    proven = mine.get("canary_at") and now - mine["canary_at"] < CANARY_TTL_S
    if len(burst) + n > BURST_MAX and not proven:
        return ("sub-agent %d of one burst without the canary: launch one per brief first (%d at most), read what they "
                "bring back, then the rest" % (len(burst) + n, BURST_MAX))
    mine["launches"] = times + [now] * n
    st[session] = mine
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
    except OSError:
        pass
    return None


def canary_message(reason: str) -> str:
    return ("NOT STARTED: %s.\n\nEvery batch starts with a canary (CN1; the owner, after a run of 144 sessions spent on a "
            "broken check: \"That should come standard in board\"). Use: %s." % (reason, BATCH_HOW))


def agent_launch_count(tool_name: str, tool_input: dict) -> int:
    """Claude Code: 1 for an Agent (Task) call that starts a sub-agent, 0 for the board's own light ones."""
    if tool_name not in ("Agent", "Task"):
        return 0
    t = str((tool_input or {}).get("subagent_type") or "").strip().lower()
    return 0 if t in ("kit-cards", "statusline-setup", "claude-code-guide") else 1


def subagent_launch_count(tool_name: str, args: dict) -> int:
    """1 for an agy `invoke_subagent` that spawns a part/review session; 0 for lightweight kit-cards/clerk."""
    if tool_name != "invoke_subagent":
        return 0
    tname = str(args.get("TypeName") or "").strip().lower()
    role = str(args.get("Role") or "").strip().lower()
    if tname == "kit-cards" or "board cards" in role or "board clerk" in role:
        return 0
    return 1


def _device_module(root: str):
    import importlib.util
    for rel in (".kit/device.py", "scripts/device.py"):
        path = os.path.join(root or ".", rel)
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location("kit_device", path)
            mod = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(mod)
                return mod
            except Exception:
                return None
    return None


def capacity_refusal(command: str, root: str, survey=None, extra: int | None = None) -> str | None:
    """CL15: refuse a launch that would run more sessions than this device holds (never blocks without the module)."""
    n = session_launches(command) if extra is None else extra
    if not n:
        return None
    d = _device_module(root)
    if d is None:
        return None
    try:
        s = survey if survey is not None else d.survey()
        ok, why = d.gate(s, extra=n)
    except Exception:
        return None
    return None if ok else why


# ---- BG1 / P3.1g: the orchestrator never waits in the foreground (the owner, 2026-12-08: "Refuse again") -------------
LONG_WRAPPERS = {"env", "nohup", "time", "exec", "command", "timeout", "builtin"}


def _long_call(argv):
    """What a command's words run, when it is a long call (BG1), else None: read from the program actually run, never
    from words in an echo, a grep or a commit message; `--help` passes, and so does P3.1b's detached `land/done --bg`."""
    words = [w for w in argv if w]
    while words and (re.match(r"^\w+=", words[0]) or words[0] in LONG_WRAPPERS
                     or re.match(r"^\d+[smh]?$", words[0]) or words[0].startswith("-") and words[0] != "-m"):
        words = words[1:]              # VAR=x, env, nohup, time, timeout 600 ... in front of the program
    if not words or "--help" in words or "-h" in words:
        return None
    prog = os.path.basename(words[0])
    if prog in ("pytest", "py.test"):
        return "a test suite (pytest)"
    if prog == "node":
        js = next((w for w in words[1:] if not w.startswith("-")), "")
        return "a test suite (%s)" % os.path.basename(js) if re.search(r"(^|/)test_[\w.-]*\.js$", js) else None
    if prog.endswith(".py"):
        words, prog = ["python3"] + words, "python3"      # ./scripts/kit.py land X
    if not PYTHONS.match(prog):
        return None
    rest = words[1:]
    while rest and rest[0].startswith("-") and rest[0] not in ("-m", "-c"):
        rest = rest[1:]                # -I, -u, -B
    if not rest or rest[0] == "-c":
        return None
    if rest[0] == "-m":
        mod = rest[1] if len(rest) > 1 else ""
        return "a test suite (python -m %s)" % mod if mod in ("unittest", "pytest") else None
    script, args = rest[0], [a for a in rest[1:] if not a.startswith("-")]
    base = os.path.basename(script)
    if base == "kit.py":
        sub = args[0] if args else ""
        if sub in ("land", "done") and "--bg" not in rest:
            return "kit.py %s" % sub
        if sub == "step" and args[1:2] == ["complete"] and "--land-bg" not in rest:
            return "kit.py step complete (it lands)"
        return None
    if base == "run_all_tests.py" and ("--list" in rest or ("--clean" in rest and "--yes" not in rest)):
        return None                                  # T2: it runs no suite (a list, a dry run): seconds, not minutes
    if base in ("run_all_tests.py", "end_session.py"):
        return base
    if base == "device.py" and "run" in args and "tests" in rest:
        return "a test run (device.py run --kind tests)"
    if re.match(r"^test_[\w.-]*\.py$", base):
        return "a test suite (%s)" % base
    return None


def long_call_refusal(ti):
    """BG1 (the owner, 2026-12-04: "Why isn't everything the orchestrator does run in the background so that it's
    always available?"): a foreground Bash call that runs a long call is refused with its background form; the same
    call with run_in_background (the boolean) passes. A shell `&` or nohup is not that form: its output and notification
    are lost. bash_main asks it for the orchestrator's Claude Code Bash calls only (PLATFORM_RULES long_calls)."""
    if not isinstance(ti, dict) or ti.get("run_in_background") is True:
        return None
    for seg in segments(str(ti.get("command") or "")):
        what = _long_call(seg)
        if what:
            bg = ""                               # never `--bg`: detached, its output reached the chat nowhere (2026-12-10)
            return ("%s runs for minutes: the orchestrator never waits in the foreground (BG1), so the owner and the parts "
                    "always reach it. Make the same Bash call with `run_in_background: true`%s (not a shell `&` or nohup: "
                    "their output is lost) and read its result on the notification that comes when it ends; meanwhile "
                    "answer what arrives." % (what, bg))
    return None


def _discards(words: list[str]) -> bool:
    """SV1: a git command that drops uncommitted or unpushed work: `checkout -- <paths>` (or -f), `restore` of the work
    tree, `switch -f`/`--discard-changes`, a `reset` of any kind."""
    words = strip_prefix(words)
    if not words or words[0].rsplit("/", 1)[-1] != "git":
        return False
    args, i = words[1:], 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    sub, rest = (args[i], args[i + 1:]) if i < len(args) else ("", [])
    if sub == "reset":
        return True
    if sub == "restore":
        return not ({"--staged", "-S"} & set(rest)) or bool({"--worktree", "-W"} & set(rest))
    if sub == "checkout":
        return "--" in rest or bool({"-f", "--force", "."} & set(rest))
    if sub == "switch":
        return bool({"-f", "--force", "--discard-changes"} & set(rest))
    return False


def discard_save(command: str, root: str, start: str | None = None) -> str:
    """SV1: `command` with the kit's own save first (tracked, untracked and unpushed work onto refs/wip/<branch> in
    this clone, no network wait; the Stop hook pushes it) when it discards work in this project's repo or one of its
    worktrees; else `command` unchanged. Only a command made of cd and git alone is rewritten: the prebake approves
    the whole command, so nothing else may ride with it."""
    saver = os.path.join(root, ".kit", "landing.py")
    if not os.path.isfile(saver):
        return command
    common = _git_dirs(root)[2]
    known, cwd, follow = {}, start or root, cd_kept(command)
    for seg in segments(command):
        assigned(seg, known)
        seg = expand(seg, known)
        cwd = moved_to(seg, cwd) if follow else cwd
        if not _discards(seg):
            continue
        words = strip_prefix(seg)[1:]
        at = cwd
        if "-C" in words and words.index("-C") + 1 < len(words):
            c = words[words.index("-C") + 1]
            at = c if os.path.isabs(c) else os.path.join(cwd, c)
        top, _, mine = _git_dirs(at)
        if top and common and mine == common and all(
                (strip_prefix(s) or ["cd"])[0].rsplit("/", 1)[-1] in ("git", "cd", "pushd") for s in segments(command)):
            return ("KIT_LANDING_ROOT=%s python3 -I %s save --mid-turn --local; %s"
                    % (shlex.quote(top), shlex.quote(saver), command))
    return command


def kit_home(data):
    """CA1: the project whose trunk the guard keeps: $CLAUDE_PROJECT_DIR / $KIT_PROJECT_DIR, else the folder that holds
    this hook's kit (never the shell's live folder, which a `cd` into a scratch repo moves)."""
    for k in ("KIT_PROJECT_DIR", "CLAUDE_PROJECT_DIR"):
        v = os.environ.get(k)
        if v and os.path.isdir(v):
            return os.path.abspath(v)
    up = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return up if os.path.isdir(os.path.join(up, ".git")) or os.path.isfile(os.path.join(up, ".git")) else project_dir(data)


def bash_main(data, claude) -> int:
    """kit_guard's rules 1-12 (destructive gestures, CN1 canary and burst, the device cap) on a Bash/Agent call."""
    g = config(data).get("kit", {}).get("guard", {})
    never_add = list(g.get("never_add", [])) + list(secrets())
    allow_add = g.get("allow_add", [])
    tc = data.get("toolCall") or {}
    tname = str(tc.get("name") or data.get("tool_name") or "")
    args = tc.get("args") or {}
    sub_n = subagent_launch_count(tname, args)
    agents = sub_n or agent_launch_count(tname, data.get("tool_input") or {})
    if agents:
        session = str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id") or "session")
        burst = burst_refusal(session, project_dir(data), n=agents)
        if burst:
            if claude:
                print(canary_message(burst), file=sys.stderr)
                return 2
            print(json.dumps({"decision": "deny", "reason": canary_message(burst)}, ensure_ascii=False))
            return 0
        if not sub_n:
            return 0
    if sub_n:
        full = capacity_refusal("", project_dir(data), extra=sub_n)
        if full:
            msg = ("NOT LAUNCHED: %s.\n\nThe kit's guard keeps this device under its session cap (`python3 -I .kit/device.py`): "
                   "past it the computer runs out of memory and every session crashes. Leave the step planned (do not mark it "
                   "in progress) and launch it when a part ends." % full)
            print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
            return 0
        print(json.dumps({"decision": "allow"}))
        return 0
    command = args.get("CommandLine") or args.get("command") or (data.get("tool_input") or {}).get("command") or ""
    trunk = str(config(data).get("kit", {}).get("main_branch") or "main")
    home = kit_home(data)
    here = data.get("cwd") if isinstance(data.get("cwd"), str) and os.path.isdir(data.get("cwd")) else home
    reason = check(command, never_add, allow_add, cwd=here, trunk=trunk, project=home)
    loop = batch_refusal(command) if not reason else None
    if loop:
        if claude:
            print(canary_message(loop), file=sys.stderr)
            return 2
        print(json.dumps({"decision": "deny", "reason": canary_message(loop)}, ensure_ascii=False))
        return 0
    slow = long_call_refusal(data.get("tool_input")) if not reason and claude and tname == "Bash" else None
    full = capacity_refusal(command, project_dir(data)) if not reason else None
    fixed = self_match_fix(command) if not reason and claude and tname == "Bash" else command
    saved = discard_save(fixed, home, here) if not reason and claude and tname == "Bash" else fixed
    if (slow or saved != command) and not full:
        # D8 / D15 (the owner, 2026-12-10): prebake, never refuse for a retry: a long call from any session goes to the
        # background by itself (the same call, run_in_background set), so no session waits in the foreground
        ti = dict(data.get("tool_input") or {}, command=saved)
        if slow:
            ti["run_in_background"] = True
        why = "; ".join(x for x in ("D8: a long run goes to the background by itself" if slow else "",
                                    "D8: pgrep/pkill -f made unable to match its own shell" if fixed != command else "",
                                    "SV1: the work is saved on wip/<branch> before it is discarded" if saved != fixed else "") if x)
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "allow",
            "permissionDecisionReason": why, "updatedInput": ti}}))
        return 0
    if full:
        msg = ("NOT LAUNCHED: %s.\n\nThe kit's guard keeps this device under its session cap (`python3 -I .kit/device.py`): "
               "past it the computer runs out of memory and every session crashes. Leave the step planned (do not mark it "
               "in progress) and launch it when a part ends." % full)
        if claude:
            print(msg, file=sys.stderr)
            return 2
        print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
        return 0
    said = owner_asked(data, command) if reason else None
    if said:                                      # D17: what the owner asked for in so many words goes through, recorded
        record_owner_asked(data, command, reason, said)
        reason = None
    if not reason:
        if not claude:
            print(json.dumps({"decision": "allow"}))
        return 0
    hook_path = os.path.relpath(os.path.abspath(__file__), project_dir(data))
    msg = f"REFUSED: {reason}."
    oo = _owner_order()
    old_said = oo.old_form(command) if oo else ""
    if old_said:                                  # D33: the old form is named, never taken
        msg += " " + old_said + "."
    if DELETION.search(reason):                   # CA4: the deletion footer only under a deletion's refusal
        msg += (
            f"\n\nThe kit's guard ({hook_path}): work lost to a deletion cannot be recovered. The ways out:\n"
            "  - a tracked file or folder: git rm <path>, in a commit of its own;\n"
            "  - a commit to undo: git revert <commit> (history stays; nothing is forced);\n"
            "  - scratch files: keep them under /tmp, where rm -r is allowed.\n"
            "If the owner asked for it in so many words (D17), end the command with `# --said \"<his words, as he "
            "typed them>\"` (D33: the one form every kit command takes): it goes through when those words are in a "
            "message he typed in this session."
        )
    if claude:
        print(msg, file=sys.stderr)
        return 2
    print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
    return 0



# D6/D8 (GC1, 2026-12-10): `until ! pgrep -f X` never ended, and `pkill -f X` killed its own shell: the shell running the
# command holds X in its own command line, so the pattern matched it. The first character of the pattern becomes a
# bracket class ([X]...), which matches the same processes and never the text "[X]..." of the command itself.
SELF_MATCH = re.compile(r"""(\bp(?:grep|kill)\b(?:\s+-[A-Za-z]+(?:\s+\S+)?)*?\s+-[A-Za-z]*f[A-Za-z]*\s+)(["']?)([A-Za-z0-9_/.])""")


def self_match_fix(command):
    """The command with every `pgrep -f`/`pkill -f` pattern unable to match the shell that runs it (an unquoted one is
    quoted too: a bare [x]... would be a shell glob)."""
    cmd = str(command or "")
    out, at = [], 0
    for m in SELF_MATCH.finditer(cmd):
        out.append(cmd[at:m.start()])
        if m.group(2):
            out.append("%s%s[%s]" % (m.group(1), m.group(2), m.group(3)))
            at = m.end()
        else:
            tok = re.match(r"[^\s;&|)]*", cmd[m.start(3):]).group(0)
            out.append("%s'[%s]%s'" % (m.group(1), tok[0], tok[1:].replace("'", "'\\''")))
            at = m.start(3) + len(tok)
    return "".join(out) + cmd[at:]


# D17 (the owner, 2026-12-10: "a kit shouldn't block something I ask explicitly"): a guarded command goes through when it
# quotes the owner and those words are in a message he typed in this session: an agent's own text, a tool's output,
# another session's message or a hook's note never count. Each pass is recorded. D33 (the owner, 2026-12-12: "Why is
# there a owner said flag on one, and a --said flag on another ?"): one form for every command, `--said "<his words>"`
# (here a trailing `# --said "<his words>"`), one minimum and one record, all in kitcore/owner_order.py.


def _owner_order():
    """D33: kitcore/owner_order.py, loaded by its path (stdlib only): this hook's own kit first, then the project's."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(here, "kitcore", "owner_order.py"), os.path.join(here, "..", "kit", "kitcore", "owner_order.py"),
              os.path.join(here, "..", ".kit", "kitcore", "owner_order.py")):
        if os.path.isfile(p):
            try:
                spec = importlib.util.spec_from_file_location("kit_owner_order", p)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
            except Exception:  # noqa: BLE001 - this copy does not load: the next one; none: no order passes (refused, said)
                continue
    return None


NOT_TYPED = ("<cross-session-message", "<system-reminder", "<task-notification", "<command-", "<local-command",
             "[SYSTEM NOTIFICATION", "<artifact-content")


def _norm(t):
    oo = _owner_order()
    return oo.norm(t) if oo else " ".join(str(t or "").lower().replace("\u2019", "'").strip("\"'` ").split())


def typed_by_owner(transcript):
    """The messages the owner typed in this session: user rows whose content is his text, never a tool's result or a
    relayed message."""
    out = []
    try:
        fh = open(transcript, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for raw in fh:
            if '"user"' not in raw:
                continue
            try:
                row = json.loads(raw)
            except ValueError:
                continue
            if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
                continue
            c = (row.get("message") or {}).get("content")
            if isinstance(c, list):
                if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                    continue
                c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
            if isinstance(c, str) and c.strip() and not any(m in c for m in NOT_TYPED):
                out.append(c)
    return out


def owner_asked(data, command):
    """D17, D33: his words, given as `# --said "<words>"` at the end of the command, when he typed them in this session;
    else None."""
    oo = _owner_order()
    said = oo.words(command) if oo else None
    if not said or oo.refusal(said):
        return None
    quote = oo.norm(said)
    tp = str(data.get("transcript_path") or data.get("transcriptPath") or "")
    if not tp or "/subagents/" in tp:
        return None
    return quote if any(quote in oo.norm(t) for t in typed_by_owner(tp)) else None


def record_owner_asked(data, command, reason, said):
    oo = _owner_order()
    if oo:
        oo.record(project_dir(data), reason, said, command, data.get("session_id") or "")


# CA4: the refusals that lose work (verdict's deletions); a push to the trunk, a PR merge or a secret's add are not
DELETION = re.compile(r"recursive (?:rm|delete)|-delete\b|^find |git branch -D|git clean|reset --hard|force push|"
                      r"deleting a remote branch")


def secrets():
    """landing.SECRETS: what a save never commits, so `git add` of it is refused here first (P2.1)."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(here, "kitcore", "landing.py"), os.path.join(here, "..", "kit", "kitcore", "landing.py"),   # P3.1a
              os.path.join(here, "landing.py"), os.path.join(here, "..", "kit", "landing.py")):
        try:
            src = open(p, encoding="utf-8").read()
        except OSError:
            continue
        m = re.search(r"^SECRETS = (\([^)]*\))", src, re.M | re.S)
        if m:
            import ast
            try:
                return tuple(ast.literal_eval(m.group(1)))
            except (ValueError, SyntaxError):
                pass
    return ()


# ---- ArtifactData and create_session (from kit_orchestrator_guard, P2.1) ---------------------------------------------
BOARD_COLL = re.compile(r"^(repos/[^/]+/)?(posts|comments)$")
PART_PROMPT = re.compile(r"^Your prompt is (?:docs/prompts/(?P<file>[\w.-]+)\.md\b|printed by `python3 -I \.kit/kit\.py (?:resume|start) "
                         r"--role part --post (?P<post>[\w.-]+)`)")   # CL77; P3.2b: start (resume still read)


def part_of(prompt):
    m = PART_PROMPT.match(prompt)
    return (m.group("file") or m.group("post")) if m else None
# measured: 2026-12-04, the launch prompts in the usage ledger run p50 261, max 300 characters (134 sessions): 400
# lets every real launch line through and refuses a pasted prompt
PROMPT_MAX = 400
PASS_TAGS = ("orchestrator", "board-clerk", "review")
# CL30: what each tag's prompt must be (a tag alone used to let any prompt through)
TAG_PROMPTS = {
    "orchestrator": (re.compile(r"\.kit/(?:claude-cli/|claude/)?(?:orchestrator|takeover)\.md\b"), 1200,
                     "names the kit's guide (.kit/claude-cli/orchestrator.md, .kit/orchestrator.md or takeover.md): "
                     "`python3 -I .kit/handover.py --role orchestrator` prints the call"),
    "board-clerk": (re.compile(r"^Your prompt is \.kit/(?:claude-cli/|claude/)?clerk\.md\b"), PROMPT_MAX,
                    "starts `Your prompt is .kit/claude-cli/clerk.md` (or .kit/clerk.md): `python3 -I .kit/handover.py "
                    "--role clerk` prints the call"),
    "review": (re.compile(r"^Your prompt is (?:\.kit/run|docs/prompts)/[\w.-]+\.md\b"), PROMPT_MAX,
               "starts `Your prompt is .kit/run/<review id>.md`: `python3 -I .kit/kit.py review <post>` writes it and "
               "prints the call"),
}
WRITE_OPS = ("set", "update", "str_replace", "delete")
# fields with no kit command on the Artifact: the clerk's marks on a comment, a new session on _orchestrator
MARK_FIELDS = {"read", "read_at", "seen", "seen_at", "waiting_note", "acked", "acked_at"}
ORCH_FIELDS = {"session_id", "started_by", "started_at"}
# measured: 2026-12-04, a launched part starts p50 1.0, p90 3.9 minutes after its launch (75 posts with launched_at
# and started_at): a launch mark 6 h old has no part still coming
LAUNCH_MAX_AGE_S = 6 * 3600
ORCH_TEXT = re.compile(r"start as the orchestrator|claude-cli/orchestrator\.md|\.kit/orchestrator\.md|"
                       r"you are the [\w-]+ orchestrator|you are the orchestrator", re.I)


def first_prompt(path):
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "user" and not e.get("isMeta") and not e.get("isSidechain"):
                    c = (e.get("message") or {}).get("content")
                    if isinstance(c, list):
                        c = " ".join(x.get("text") or "" for x in c if isinstance(x, dict))
                    c = str(c or "")
                    if c and not c.lstrip().startswith("<"):
                        return c[:4000]
    except OSError:
        pass
    return ""


# M12: what in a transcript's new lines can make a session the orchestrator (a takeover mid-session): only then is the
# transcript read again by the one role function
def project_role_var(data=None):
    """O4: the project's own role variable, `<PROJECT>_ROLE` from its config's `project` (a project that names its
    sessions' role so, as the kit's first project did); never a project's name written in the kit."""
    name = re.sub(r"\W+", "_", str(config(data).get("project") or "")).strip("_").upper()
    return (name + "_ROLE") if name and name != "KIT" else "KIT_PROJECT_ROLE"


def is_orchestrator(data):
    """M12: THE orchestrator test of every hook (this guard, observe.py's cards part): kit_pre_compact's
    `session_role` (usage.py `role_of`, the usage row's): the `_orchestrator` post's session_id, a hand-over, a takeover
    mid-session all count, KIT_ROLE when nothing says. Plus <PROJECT>_ROLE (the project's own role variable, named
    from its config's `project`) and the orchestrator branch prefix. A yes is
    kept for the session; M13: a no is read again by kit_pre_compact's `role_stale` (a takeover's mark in the new lines,
    200 KB of growth, the `_orchestrator` post naming another session), the rule task_sync keeps too."""
    data = data or {}
    if os.environ.get(project_role_var(data)) == "orchestrator":
        return True
    tp = str(data.get("transcript_path") or data.get("transcriptPath") or "")
    env = os.environ.get("KIT_ROLE") or ""
    if not tp or not os.path.isfile(tp):
        if env:
            return env == "orchestrator"
    root = project_dir(data)
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(data.get("session_id") or data.get("conversationId") or ""))
    # P2.3: a payload with no session id is no session to remember: never one shared "x" cache
    cache = os.path.join(tempfile.gettempdir(), "kit-orch-role-%s.json" % sid) if sid else ""
    try:
        from sessions import role_marks, role_stale
    except Exception:  # noqa: BLE001 - without it, read every time
        role_marks = role_stale = None
    try:
        with open(cache, encoding="utf-8") as fh:
            seen = json.load(fh)
    except (OSError, ValueError):
        seen = {}
    seen = seen if isinstance(seen, dict) else {}
    if seen.get("env") == env and seen.get("root") == root:
        if seen.get("role") == "orchestrator":
            return True
        if seen.get("role") == "other" and role_stale:
            stale, marks = role_stale(tp, root, seen.get("marks"))
            if not stale:
                if marks != seen.get("marks"):
                    _write_cache(cache, dict(seen, marks=marks))
                return False
    marks = role_marks(tp, root) if role_marks else {}
    found = False
    prefix = str((config(data).get("kit") or {}).get("orchestrator_branch_prefix") or "")
    if prefix:
        try:
            br = subprocess.run(["git", "-C", root, "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True, timeout=5).stdout.strip()
            found = br.startswith(prefix)
        except (OSError, subprocess.SubprocessError):
            pass
    if not found:
        first = "orchestrator" if ORCH_TEXT.search(first_prompt(tp)) else None
        try:
            from sessions import session_role
            found = session_role(data, root, first) == "orchestrator"
        except Exception:  # noqa: BLE001 - the role function failing falls back to the first prompt, then KIT_ROLE
            found = (env or first) == "orchestrator"
    _write_cache(cache, {"role": "orchestrator" if found else "other", "env": env, "root": root, "marks": marks})
    return found


def _write_cache(path, obj):
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh)
    except OSError:
        pass


def under(path, root, *parts):
    if not path:
        return False
    base = os.path.realpath(os.path.join(root, *parts))
    p = os.path.realpath(path if os.path.isabs(path) else os.path.join(root, path))
    return p == base or p.startswith(base + os.sep)


STEP_WAY = ("plan the step with TaskCreate, metadata {\"train\": ..., \"part\": ...}: the task-train hook writes its post "
            "(the task, written once) and answers with the launch line; `kit.py launch` generates docs/prompts/<id>.md from it; the post goes to the Artifact "
            "with `python3 -I .kit/kit.py artifact post <id>`")
LAUNCH_WAY = ("launch a part from its prompt file: TaskCreate {train, part} first (the hook writes "
              "its post), `python3 -I .kit/kit.py launch <id>` (it generates and commits docs/prompts/<id>.md from the post, and prints the call), then create_session with the prompt it prints (\"Your prompt is printed by "
              "`python3 -I .kit/kit.py start --role part --post <id>`: run it and do it.\") (at most %d characters, starting so; a successor orchestrator: tag `orchestrator`; a clerk: "
              "tag `board-clerk`; a review: tag `review`; the title is not read)" % PROMPT_MAX)


def gh_repo(u):
    """owner/name of a GitHub URL or slug (lower case), '' if none."""
    u = str(u or "").strip()
    m = re.search(r"(?:github\.com[/:])?([\w.-]+/[\w.-]+?)(?:\.git)?/?$", u)
    return m.group(1).lower() if u and m else ""


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def known_repos(root):
    """{owner/name: local clone or None}: this repo, the config's portfolio and the Artifact's kit_repos/_index (as an
    ArtifactData read saved it in the local copy's in/ folder, CL91), with a clone next to this repo when there is one."""
    cfg = _read(os.path.join(root, ".kit", "config.json")) or {}
    k = cfg.get("kit") or {}
    own = gh_repo(k.get("github") or cfg.get("github"))
    if not own:
        try:
            own = gh_repo(subprocess.run(["git", "-C", root, "remote", "get-url", "origin"], capture_output=True,
                                         text=True, timeout=5).stdout)
        except (OSError, subprocess.SubprocessError):
            own = ""
    repos, ids = {}, {}
    if own:
        repos[own] = root
    rows = [r for r in (cfg.get("portfolio") or []) if isinstance(r, dict)]
    idx = _read(os.path.join(art_in(root), "kit_repos", "_index.json")) or {}
    idx = idx.get("data") if isinstance(idx.get("data"), dict) else idx
    rows += [r for r in (idx.get("repos") or []) if isinstance(r, dict)]
    up = os.path.dirname(os.path.abspath(root))
    for r in rows:
        gh = gh_repo(str(r.get("github") or "").replace("github:", ""))
        if not gh:
            continue
        cands = [r.get("path"), os.path.join(up, gh.split("/")[1])]
        clone = next((c for c in cands if c and os.path.isdir(os.path.join(c, ".git"))), None)
        repos[gh] = repos.get(gh) or clone
        for key in (r.get("id"), r.get("name")):
            if key:
                ids[re.sub(r"[^a-z0-9_-]+", "-", str(key).lower()).strip("-")] = gh
    return own, repos, ids


def kit_roots(root):
    """This repo and the clones of the boards attached to it (K1: a step or an answer on an attached board runs the kit
    from that board's clone, so its pull and push live under the clone's .kit/run/artifact)."""
    try:
        clones = [c for c in known_repos(root)[1].values() if c]
    except Exception:
        clones = []
    return [root] + [c for c in clones if os.path.abspath(c) != os.path.abspath(root)]


def art_in(root):
    return os.path.join(os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(root, ".kit", "run", "artifact"), "in")


def launch_repo(prompt, src, root):
    """CL26: a part's session clones the repo of its step. None, or why this source_url is the wrong one."""
    m = PART_PROMPT.match(prompt)
    if not m:
        return None
    pid = m.group("file") or m.group("post")
    rel = "docs/prompts/%s.md" % pid
    own, repos, ids = known_repos(root)
    target = gh_repo(src) or own
    if not target:
        return None
    # the step's board: its post in the local copy of an attached board (repos/<id>/posts/<pid>.json)
    for f in glob.glob(os.path.join(art_in(root), "repos", "*", "posts", pid + ".json")):
        step = ids.get(os.path.basename(os.path.dirname(os.path.dirname(f))))
        if step and step != target:
            return ("step %s is on the board of %s, so its session clones that repo: source_url "
                    "\"https://github.com/%s\" (its prompt %s must be committed there: write it with `kit.py step "
                    "new` run in that repo's clone)" % (pid, step, step, rel))
        if step:
            return None
    holders = [r for r, c in repos.items() if c and os.path.isfile(os.path.join(c, rel))]
    if holders and target not in holders and repos.get(target):
        return ("its prompt %s is in %s, not in %s: launch from %s" % (rel, ", ".join(holders), target, holders[0]))
    return None


def _repo_slug(name):
    s = str(name or "").strip()
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9_-]+", "-", s.lower()).strip("-")


def _load_board_store(root):
    from sessions import board_store
    return board_store(root)


def scope_verdict(ti, root):
    """P1.4 repo-scope guard (§ 3.4 rule 3a, moved to guard.py in P2.1).
    Refuses any ArtifactData write outside this repo's scope (including Case 6 _index mismatch); reads pass."""
    act = str(ti.get("action") or "")
    if act not in ("set", "update", "str_replace", "delete", "batch"):
        return None
    cfg = _read(os.path.join(root, ".kit", "config.json")) if root else None
    cfg = cfg if isinstance(cfg, dict) else {}
    k = cfg.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    env_pre = os.environ.get("KIT_ARTIFACT_PREFIX")
    if not a and not env_pre:
        return None

    writes = (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []
    bs = _load_board_store(root)
    if bs is not None:
        idx = _read(os.path.join(art_in(root), "kit_repos", "_index.json")) if root else None
        if isinstance(idx, dict) and isinstance(idx.get("data"), dict):
            idx = idx["data"]
        for w in writes:
            if not isinstance(w, dict):
                continue
            op = str(w.get("op") or w.get("action") or act)
            if op not in WRITE_OPS:
                continue
            coll = str(w.get("collection") or "").strip().lstrip("/")
            if not coll:
                continue
            why = bs.check_write_scope(coll, cfg=cfg, index=idx, repo_root=root)
            if why:
                return "repo scope violation: " + why
        return None

    repo_id = _repo_slug(k.get("github") or cfg.get("project") or (os.path.basename(os.path.abspath(root)) if root else ""))
    prefix = env_pre if env_pre is not None else a.get("prefix")
    if prefix is None and a.get("repo"):
        prefix = "repos/%s/" % _repo_slug(a["repo"])
    prefix = str(prefix or "").strip()
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    primary = _repo_slug(a.get("primary")) if a.get("primary") else ""
    owns = bool(primary and repo_id and primary == repo_id)

    for w in writes:
        if not isinstance(w, dict):
            continue
        op = str(w.get("op") or w.get("action") or act)
        if op not in WRITE_OPS:
            continue
        coll = str(w.get("collection") or "").strip().lstrip("/")
        if not coll:
            continue
        if prefix:
            if not coll.startswith(prefix):
                return (
                    "repo scope violation: this repo (%s) is scoped to prefix %r; refusing ArtifactData %s on %r"
                    % (repo_id or "this repo", prefix, op, coll)
                )
        elif owns:
            if coll.startswith("repos/"):
                return (
                    "repo scope violation: primary repo (%s) cannot write into attached collection %r"
                    % (repo_id, coll)
                )
        else:
            return (
                "repo scope violation: kit.artifact has no prefix and kit.artifact.primary (%r) is not this repo (%r); "
                "refusing ArtifactData %s on %r"
                % (primary or "", repo_id or "unknown", op, coll)
            )
    return None


def owner_seal_verdict(ti):
    """A1a: a write to the owner's seals (`owner`, `repos/<id>/owner`) is the board page's alone; the store refuses it
    too (pageOnly), this says why before the call is spent."""
    ws = [w for w in ([ti] if str(ti.get("action") or "") != "batch" else (ti.get("writes") or [])) if isinstance(w, dict)]
    for w in ws:
        coll = str(w.get("collection") or "").strip("/")
        if coll.split("/")[-1] == "owner" and str(w.get("op") or ti.get("action") or "") not in ("get", "list", "query"):
            return ("%s holds the owner's seals: only the board page writes there (pageOnly, A1a); a session quotes his "
                    "words in a comment of its own." % coll)
    return None


def declare_verdict(ti, root):
    """A1a: a publish or capability declaration on this repo's board that drops the owner's pageOnly path, or declares a
    tool the platform never grants a page. Another artifact, or a publish that omits `capabilities` (the stored
    declaration carries forward): None."""
    bs = _load_board_store(root)
    try:
        board = bs.scope(repo_root=root)["url"] if hasattr(bs, "scope") else ""
    except (ValueError, OSError, KeyError):
        board = ""
    url = str(ti.get("url") or ti.get("slug") or "")
    if not board or not url or _art_id(url) != _art_id(board):
        return None
    if "capabilities" not in ti and not ti.get("pageOnly") and "db" not in ti:
        return None
    caps = ti.get("capabilities") if "capabilities" in ti else {"db": ti.get("db") or {"pageOnly": ti.get("pageOnly")}}
    if isinstance(caps, str):
        try:
            caps = json.loads(caps)
        except ValueError:
            return "capabilities is not JSON"
    if not hasattr(bs, "declaration_problems"):
        return None
    attached = []
    with contextlib.suppress(Exception):                # the attached boards' ids, from the last kit_repos/_index read
        attached = [str(r.get("id")) for r in ((bs._cached_index(root) or {}).get("repos") or []) if isinstance(r, dict) and r.get("id")]
    probs = bs.declaration_problems(caps, attached)
    return ("the board's declaration: " + "; ".join(probs) + ". Declare build_artifact_page.py's "
            "board_capabilities (install.py prints it), or omit `capabilities` to keep the stored one") if probs else None


def _art_id(url):
    m = re.search(r"artifact/([A-Za-z0-9_-]+)", str(url))
    return m.group(1) if m else str(url).rstrip("/")


def declare_main(data, bs):
    if (os.environ.get("KIT_ROLE") or "") == "owner":
        return 0
    why = declare_verdict(data.get("tool_input") or {}, project_dir(data))
    if why:
        print("REFUSED: " + why, file=sys.stderr)
        return 2
    return 0


def board_verdict(ti, root=None, orch=False):
    """CL91 (the owner's design, 2026-11-29/30): the one board rule, every role: a read goes to files and is bounded
    (board_store.read_refusal; without a board, no rule). Writes, targeted reads and everything else pass: the printed-call ledger (CL72) is gone,
    except one write (G2F-CL72): a step completed by hand (hand_completion), plus P0.3 repo scope (scope_verdict)."""
    why = scope_verdict(ti, root) or owner_seal_verdict(ti)
    if why:
        return why
    bs = _load_board_store(root)
    why = bs.read_refusal(ti) if hasattr(bs, "read_refusal") else None
    if why:
        return "%s: %s." % (why, bs.READ_WAY)
    return hand_completion(ti, root) or hand_loop(ti, root)


LOOP_WAY = ("a loop's report and decision go only through the kit: `python3 -I .kit/kit.py loop <post>` (the part) and "
            "`python3 -I .kit/kit.py loop <post> --decide wait|rebase|owner|fix-kit|continue` (the orchestrator), then the call "
            "`kit.py artifact post <post>` prints. A guard of the kit that misfires is fixed in the kit, never worked around (R16)")


def hand_loop(ti, root):
    """R16 (the owner, 2026-12-04: "why are you skipping over the broken loop guard instead of fixing it?"): why this
    ArtifactData write sets a post's `loop` (LG1's report or decision) by hand, or None. Every write op counts (set, update,
    str_replace, batch); a document the kit wrote (.kit/run/artifact/out of this repo or an attached board's clone) and
    a `_` card pass. The way is `kit.py loop`, never a raw write."""
    act = str(ti.get("action") or "")
    if act not in ("set", "update", "str_replace", "batch"):
        return None
    roots = None
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        if not isinstance(w, dict):
            continue
        m = BOARD_COLL.match(str(w.get("collection") or ""))
        did = str(w.get("doc_id") or "")
        if not m or m.group(2) != "posts" or not did or did.startswith("_"):
            continue
        op = str(w.get("op") or w.get("action") or "")
        if op == "str_replace":
            hit = str(w.get("field") or "").strip() == "loop"
        elif op in ("set", "update"):
            if _planned(w, root):          # § 3.4 rule 3b: a write the kit planned
                continue
            fp = str(w.get("file_path") or "")
            if fp:
                if roots is None:
                    roots = kit_roots(root) if root else []
                if any(under(fp, r, ".kit", "run", "artifact", "out") for r in roots):
                    continue
                art = os.environ.get("KIT_ARTIFACT_DIR")      # IA1: the kit's artifact dir moved (kit._art_dir): its out/ too
                if art and under(fp, art, "out"):
                    continue
                d = _read(fp)
            else:
                d = w.get("data")
            hit = isinstance(d, dict) and "loop" in d
        else:
            continue
        if hit:
            return "%s/%s: a hand-written `loop` on a post: %s" % (w.get("collection"), did, LOOP_WAY)
    return None



def _planned(w, root):
    """§ 3.4 rule 3b: this write is one board_store.plan_artifact() recorded (run_dir()/artifact/out/<tag>.json, under
    LAUNCH_MAX_AGE_S old): same collection, doc_id and op."""
    want = (str(w.get("collection") or "").strip("/"), str(w.get("doc_id") or ""), str(w.get("op") or w.get("action") or ""))
    dirs = [os.path.join(r, ".kit", "run", "artifact", "out") for r in ([root] if root else [])]
    if os.environ.get("KIT_RUN_DIR"):
        dirs.append(os.path.join(os.environ["KIT_RUN_DIR"], "artifact", "out"))
    if os.environ.get("KIT_ARTIFACT_DIR"):
        dirs.append(os.path.join(os.environ["KIT_ARTIFACT_DIR"], "out"))
    for f in [x for d in dirs for x in glob.glob(os.path.join(d, "*.json"))]:
        d = _read(f)
        if not isinstance(d, dict) or not isinstance(d.get("calls"), list):
            continue
        try:
            if time.time() - os.path.getmtime(f) > LAUNCH_MAX_AGE_S:
                continue
        except OSError:
            continue
        for c in d["calls"]:
            act = str((c or {}).get("action") or (c or {}).get("op") or "") if isinstance(c, dict) else ""
            for x in ((c.get("writes") or []) if act == "batch" else [c]) if act else []:
                if isinstance(x, dict) and (str(x.get("collection") or "").strip("/"), str(x.get("doc_id") or ""),
                                            str(x.get("op") or x.get("action") or act)) == want:
                    return True
    return False


DONE_STATUS = ("complete", "completed", "done")
COMPLETE_WAY = ("a step completes only through the kit: `python3 -I .kit/kit.py done <id>` (its check and break), then "
                "`kit.py step complete <id>`; a post goes to the Artifact by the call `python3 -I .kit/kit.py artifact post <id>` "
                "prints (a file under .kit/run/artifact/out)")


def _local_post(root, did):
    """The post as the local copy holds it (.kit/board_data/board.db), {} when unknown."""
    import sqlite3
    db = os.path.join(root or "", ".kit", "board_data", "board.db")
    if not root or not did or not os.path.isfile(db):
        return {}
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        try:
            row = c.execute("select data from docs where collection='posts' and doc_id=?", (did,)).fetchone()
        finally:
            c.close()
        d = json.loads(row[0]) if row else {}
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _completes(d):
    """The completion fields this write itself carries (never what the post already holds)."""
    got = []
    if str(d.get("status") or "").strip().lower() in DONE_STATUS:
        got.append("status %r" % d["status"])
    if str(d.get("column") or "").strip().lower() == "done":
        got.append("the Done lane")
    if "proof" in d:
        got.append("`proof`")
    return got


def hand_completion(ti, root, attached_files_pass=False):
    """G2F-CL72 (G2 found on the live board: a hand-written 'complete' on another session's post passed the guard): why
    this ArtifactData write completes a step by hand, or None. A write to posts (or repos/<id>/posts) that itself carries
    a completion (status complete/done, the Done lane, or `proof`) on a step post (train and part, by the write or the
    local copy; a post the local copy does not know counts as one unless the write calls it a question or an issue) is
    refused, whoever owns the post, unless its document is a file the kit wrote (.kit/run/artifact/out of this repo or
    an attached board's clone). `_` cards pass. `attached_files_pass`: a subagent's sync of an attached board's files."""
    act = str(ti.get("action") or "")
    if act not in ("set", "update", "str_replace", "batch"):
        return None
    roots = None
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        if not isinstance(w, dict):
            continue
        m = BOARD_COLL.match(str(w.get("collection") or ""))
        did = str(w.get("doc_id") or "")
        if not m or m.group(2) != "posts" or not did or did.startswith("_"):
            continue
        op = str(w.get("op") or w.get("action") or "")
        if op == "str_replace":
            field, val = str(w.get("field") or ""), str(w.get("new_str") or "")
            d = {field: val.strip()} if field in ("status", "column", "proof") else {}
            if field in ("status", "column") and re.search(r"\b(complete|completed|done)\b", val, re.I):
                d = {"status": "complete"} if field == "status" else {"column": "done"}
        elif op in ("set", "update"):
            if _planned(w, root):          # § 3.4 rule 3b: a write the kit planned
                continue
            fp = str(w.get("file_path") or "")
            if fp:
                if roots is None:
                    roots = kit_roots(root) if root else []
                if any(under(fp, r, ".kit", "run", "artifact", "out") for r in roots):
                    continue
                if attached_files_pass and m.group(1):
                    continue
                d = _read(fp)
            else:
                d = w.get("data")
        else:
            continue
        if not isinstance(d, dict):
            continue
        got = _completes(d)
        if not got:
            continue
        old = _local_post(root, did)
        # a post the local copy knows is judged as it is there: the write cannot relabel a step a question to close it
        base = old if old else d
        step = bool(base.get("train") and base.get("part")) and base.get("kind") not in ("question", "issue") \
            if old or d.get("train") or d.get("kind") else True
        if not step:
            continue
        who = str(old.get("session_id") or old.get("working_by") or "")
        return ("%s/%s: a hand-written write that completes a step (%s)%s: %s" % (
            w.get("collection"), did, ", ".join(got), " on a post of session %s" % who[:12] if who else "", COMPLETE_WAY))
    return None


def launch_marked(pid, prompt, root):
    """CL30: `kit.py launch <post>` ran for this part (its mark in .kit/run/launch/ of this repo or the step's clone)."""
    _, repos, _ = known_repos(root)
    for r in [root] + [c for c in repos.values() if c and c != root]:
        d = _read(os.path.join(r, ".kit", "run", "launch", pid + ".json"))
        if not isinstance(d, dict):
            continue
        try:
            fresh = time.time() - float(d.get("at") or 0) <= LAUNCH_MAX_AGE_S
        except (TypeError, ValueError):
            fresh = False
        if fresh and str(d.get("prompt") or "").strip() == prompt:
            return True
    return False


def launch_verdict(ti, root):
    prompt = str(ti.get("prompt") or "").strip()
    tags = [str(t) for t in (ti.get("tags") or [])]
    for t in tags:
        if t in TAG_PROMPTS:
            rx, cap, way = TAG_PROMPTS[t]
            if rx.search(prompt) and len(prompt) <= cap:
                if t == "orchestrator" and not gh_repo(ti.get("source_url")) and known_repos(root)[0]:
                    # M16 (F31): orchestrator 4 started orchestrator 5 with no source_url: no checkout, nothing landed
                    return ("a successor orchestrator with no `source_url`: its session would have no checkout and could "
                            "land nothing (F31). Use the call `python3 -I .kit/handover.py --role orchestrator` prints "
                            "(it carries source_url \"https://github.com/%s\")" % known_repos(root)[0])
                return None
            return "a launch tagged `%s` whose prompt is not the kit's (the tag no longer lets any prompt through): it " \
                   "%s, at most %d characters." % (t, way, cap)
    if PART_PROMPT.match(prompt) and len(prompt) <= PROMPT_MAX:
        why = launch_repo(prompt, ti.get("source_url"), root)
        if why:
            return "a part launched from the wrong repo: %s." % why
        pid = part_of(prompt)
        if not launch_marked(pid, prompt, root):
            return ("a part started without the kit's launch: run `python3 -I .kit/kit.py launch %s` first (it puts the "
                    "post in progress and its Trains row running, and prints this create_session call; the hook after it records "
                    "the session: two calls in all)." % pid)
        return None
    return "a part launched with an inline prompt: %s." % LAUNCH_WAY


def subagent_verdict(ti, root):
    """A subagent reads and writes the board raw (it keeps a dump out of the orchestrator's context), but what it writes
    by hand under the owner's eyes is gated like anyone's: a question in a thread, an unknown lane, a step completed
    without proof. A sync's files of an attached board (history, copied as it is) pass."""
    p = next((x for x in (os.path.join(root, ".kit", "post_gate.py"), os.path.join(root, "kit", "board", "post_gate.py")) if os.path.isfile(x)), None)
    if not p:
        return None
    spec = importlib.util.spec_from_file_location("kit_post_gate", p)
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    act = str(ti.get("action") or "")
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        m = isinstance(w, dict) and BOARD_COLL.match(str(w.get("collection") or ""))
        if not m or str(w.get("op") or w.get("action") or "") not in ("set", "update"):
            continue
        fp = str(w.get("file_path") or "")
        if fp and (m.group(1) or any(under(fp, r, ".kit", "run", "artifact", "out") for r in kit_roots(root))):
            continue
        d = w.get("data") if isinstance(w.get("data"), dict) else _read(fp) if fp else None
        if not isinstance(d, dict):
            continue
        did = str(w.get("doc_id") or "")
        if m.group(2) == "comments":
            why = g.check_comment(did, d, parts=lambda: {str(p.get("part") or "") for p in board_posts(root).values()} - {""}) \
                if "text" in d else None
        else:
            why = None if did.startswith("_") else "lane %r does not exist: %s" % (d["column"], ", ".join(g.LANES)) if d.get("column") and d["column"] not in g.LANES \
                else "a step is completed by `kit.py step complete`, after `kit.py done`" if g.state.is_complete_status(d.get("status")) and not g.proved(d) and d.get("column") != "done" \
                else "`proof` is what `kit.py done` leaves, never written by hand" if "proof" in d and act != "batch" else None
        if why:
            return "%s/%s: %s" % (w.get("collection"), did, why)
    return None


def _artifact_board(data):
    if os.environ.get("KIT_ARTIFACT_URL"):
        return True
    c = config(data)
    k = c.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    return any("claude.ai/" in str(u or "") for u in (c.get("board_url"), k.get("artifact_url"), a.get("url")))


def call_verdict(data, root, orch=True):
    name = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    if name == "ArtifactData":
        return board_verdict(ti, root, orch)
    if name.endswith("create_session") and orch:
        return launch_verdict(ti, root)
    return None



def board_main(data, claude):
    """ArtifactData and create_session: Claude Code only (agy has neither)."""
    # a subagent of the orchestrator (board-cards, board-publish, a check) exists to keep a dump out of its context
    if data.get("agent_id") or data.get("agent_type") or "/subagents/" in str(data.get("transcript_path") or ""):
        ti, root = data.get("tool_input") or {}, project_dir(data)
        owner = (os.environ.get("KIT_ROLE") or "") == "owner"
        why = (scope_verdict(ti, root) or (None if owner else (hand_completion(ti, root, attached_files_pass=True)
               or hand_loop(ti, root))) or subagent_verdict(ti, root)) if data.get("tool_name") == "ArtifactData" else None
        if why:
            print("REFUSED: " + why, file=sys.stderr)
        return 2 if why else 0
    if (os.environ.get("KIT_ROLE") or "") == "owner":
        return 0
    orch = is_orchestrator(data)
    why = call_verdict(data, project_dir(data), orch)
    if not why:
        return 0
    print("REFUSED%s: " % (" for the orchestrator" if orch else " (the one board rule, every session, CL91)") + why +
          " The kit does this for a fraction of the tokens (README § Artifact mode).", file=sys.stderr)
    return 2


# ---- messages between sessions (from kit_say_it_once, P2.1) ----------------------------------------------------------
FORWARD = "Board comment from the owner"
# measured: 2026-12-04, the owner's own board comments run p50 104, p90 263 characters (87 comments); sessions' chat
# messages p50 130 (usage ledger, 140 sessions; measure_limits.py messages): 200 holds a message as long as the ones he writes
MESSAGE_CEILING = 200
TABLE_RE = re.compile(r"^\s*\|.*\|\s*$", re.M)
QUOTE_RE = re.compile(r"^\s*>", re.M)
SEND_TOOLS = ("SendMessage", "mcp__claude-code-remote__send_message", "send_message")


def message_shape(msg):
    """What a message between sessions must not carry (CL38): a table, a quoted block or a code block."""
    if TABLE_RE.search(msg):
        return "a table"
    if QUOTE_RE.search(msg):
        return "a quote"
    if "```" in msg:
        return "a code block"
    return ""


# R6 / CL89 (the owner: "everything should always be pushed"), judged by NR1 (2026-12-10: "nothing should rely on
# regex to enforce stuff"): ASK_PUSH_RE (a list of English and French ways to ask "should I push?") is gone. The words
# are never read: a message that asks (NR1's mark, a sentence ending with "?") while HEAD holds commits no remote has is
# a question asked with the work unpushed, whatever it asks; pushed work leaves nothing to ask about pushing.
def unpushed(root):
    """The number of HEAD's commits that no remote branch holds (git's own count); 0 with no remote or no git."""
    try:
        # signal: git's answer decides; the timeout only stops a git that hangs (a hook must end)
        if not subprocess.run(["git", "-C", root, "remote"], capture_output=True, text=True, timeout=5).stdout.strip():
            return 0                                   # nowhere to push: nothing is unpushed
        r = subprocess.run(["git", "-C", root, "rev-list", "--count", "HEAD", "--not", "--remotes"],
                           # signal: git's count decides; the timeout only stops a git that hangs (a hook must end)
                           capture_output=True, text=True, timeout=5)
        return int(r.stdout.strip() or 0) if r.returncode == 0 else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def asks_push(text, data=None):
    """True when a message asks something (NR1: its last sentence ends with "?"; "Push? Done." answers itself) while
    this checkout has commits not pushed (R6)."""
    sents = sentences(text)
    return bool(sents) and sents[-1].endswith("?") and unpushed(project_dir(data or {})) > 0


ASK_PUSH_REASON = ("REFUSED (R6, CL89): your message asks a question while your commits are not pushed. Never ask whether "
                   "to push: everything is always pushed (the stop hook pushes your commits itself, or names why it "
                   "cannot). Push now (`python3 -I .kit/end_session.py`), say that it is pushed, or why it could not be, "
                   "then ask what you need.")



# ---- a turn's closing message, judged at Stop (from kit_say_it_once, P2.2: save_on_stop's Stop pass) --------------
# Sessions the kit launches in the background (the clerk, parts, consultants, the cards agent, reviews): the owner never
# types in their chat, even though Claude Code marks their launch prompt with origin "human". Only the orchestrator
# (and a session started by hand, no KIT_ROLE) has the owner typing.
FOREGROUND_ROLES = ("", "orchestrator")

def closing_text(path):
    """The assistant's last message in agy or Claude Code transcript.jsonl: text after the last user entry and last tool call."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                kind = e.get("type")
                if kind == "USER_INPUT":
                    out = []
                elif kind == "PLANNER_RESPONSE":
                    if e.get("tool_calls"):
                        out = []
                    txt = e.get("content") or ""
                    if txt:
                        out.append(txt)
                elif kind == "user":
                    content = (e.get("message") or {}).get("content")
                    if isinstance(content, str) or any(isinstance(c, dict) and c.get("type") == "text" for c in content or []):
                        out = []
                elif kind == "assistant":
                    content = (e.get("message") or {}).get("content")
                    if isinstance(content, list):
                        for c in content:
                            if isinstance(c, dict) and c.get("type") == "text":
                                out.append(c.get("text") or "")
                            elif isinstance(c, dict) and c.get("type") == "tool_use":
                                out = []
    except OSError:
        return ""
    return "\n".join(out)


def turn_opener(path):
    """(id, typed by the owner) of the last user entry in agy or Claude Code transcript.jsonl."""
    opener, human = "", True
    try:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                kind = e.get("type")
                if kind == "USER_INPUT":
                    c = str(e.get("content") or "")
                    src = str(e.get("source") or "")
                    opener = str(e.get("step_index", n))
                    if src and src != "USER_EXPLICIT":
                        human = False
                    else:
                        human = not (
                            c.lstrip().startswith("<task-notification>")
                            or "SYSTEM NOTIFICATION" in c[:300]
                            or "<cross-session" in c[:300]
                            or c.startswith(FORWARD)
                        )
                elif kind == "user" and not e.get("isMeta"):
                    c = (e.get("message") or {}).get("content")
                    if isinstance(c, list):
                        texts = [x.get("text") or "" for x in c if isinstance(x, dict) and x.get("type") == "text"]
                        if not texts:
                            continue
                        c = "\n".join(texts)
                    c = str(c or "")
                    okind = (e.get("origin") or {}).get("kind")
                    opener = str(e.get("uuid") or n)
                    human = (okind == "human" and not LAUNCH_RE.match(c)) if okind else not (
                        bool(LAUNCH_RE.match(c)) or c.lstrip().startswith("<task-notification>")
                        or "SYSTEM NOTIFICATION" in c[:300]
                        or "<cross-session" in c[:300]
                        or c.startswith(FORWARD)
                    )
    except OSError:
        pass
    return opener, human


def background():
    """True in a session the kit launched in the background (KIT_ROLE clerk, part, consultant, cards, review...)."""
    return os.environ.get("KIT_ROLE", "").strip().lower() not in FOREGROUND_ROLES


# The kit's launch line: "Your prompt is <file>: read it and do it." or (CL60) "Your prompt is <file>: run `python3 -I
# .kit/kit.py resume --role part ...`, which prints it, and do it. ..." (a web part's create_session prompt).
LAUNCH_RE = re.compile(r"^\s*Your prompt is (\S+: (read it and (do|follow) it\.?\s*$|run `[^`]*kit\.py\"? (?:resume|start) --role "
                       r"(part|review)\b)|printed by `[^`]*kit\.py\"? (?:resume|start) --role (part|review)\b)")  # CL77; P3.2b: start


# R17 (the owner, 2026-12-04: "Why the fuck are you asking be the question??? Are you not on fucking auto mode ????"):
# under full_auto no session asks him to choose what it can decide; it acts and reports. A choice only he can give
# (his ears, his taste, money, a licence, a change of direction, deleting his things, his access) is ONE question post
# (`kit.py ask --needs ...`), never a question in his chat. A question that asks nothing of him ("Why did it loop?
# Because ...") passes, and so does every question under balanced or gated.
# NR1 (the owner, 2026-12-10: "Wasn't there literally something that stated that nothing should rely on regex to
# enforce stuff ?"): the choice is judged by what it touches, never by its wording. A question (a sentence that ends
# with "?") names steps by their part names (CL89, K2: the names the kit writes); read on the board, a step the asking
# session's role acts on itself (the orchestrator: one it launched or has yet to launch; a part: its own) is its own to
# decide. Sessions it did not start, another orchestrator's steps, or nothing the kit knows: his to answer.
STEP_NAME = re.compile(r"\b[A-Z][A-Z0-9]{0,5}\d+[a-z]?\b")      # a part name, as `kit.py step new` writes it


def questions(text):
    """Each sentence of a message that ends with "?", with the sentence before it (what it asks about: "Two fixes for
    CL89. Which one?"); split at . ! ? and line ends, quoted lines and code left out."""
    sents = sentences(text)
    return [" ".join(sents[max(0, i - 1):i + 1]) for i, s in enumerate(sents) if s.endswith("?")]


def sentences(text):
    """A message's own sentences: split at . ! ? and line ends, quoted lines and code left out."""
    t = re.sub(r"```.*?```|`[^`\n]*`", " ", str(text or ""), flags=re.S)
    t = "\n".join(ln for ln in t.split("\n") if not ln.lstrip().startswith(">"))
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", t) if s.strip()]


def board_posts(root):
    """{part name or post id, lower case: post} from the board (board_cli.py list posts); {} when it cannot be read."""
    cli = os.path.join(root or "", ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return {}
    try:
        # measured: IG1, 2026-12-05, a board read takes 0.07 to 0.09 s; 10 s keeps a Stop hook inside its budget
        r = subprocess.run([sys.executable, "-I", cli, "list", "posts"], capture_output=True, text=True, timeout=10, cwd=root)
        docs = json.loads(r.stdout).get("docs") or [] if r.returncode == 0 and r.stdout.strip() else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    out = {}
    for d in docs:
        p = d.get("data") if isinstance(d, dict) and isinstance(d.get("data"), dict) else None
        if p is None or str(d.get("id") or "").startswith("_"):
            continue
        p = dict(p, id=d.get("id"))
        out[str(d.get("id")).lower()] = p
        if p.get("part"):
            out.setdefault(str(p["part"]).lower(), p)
    return out


def _sid(data):
    return str((data or {}).get("session_id") or (data or {}).get("conversationId") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "")


def own_choice(text, data, posts=None, role=None):
    """NR1: (step name, whose) of the first question in `text` that names a step this session's side decides, else None.
    The orchestrator owns a step it launched (the post's `orchestrator` is this session) or one no session was launched
    on; a part owns its own post (KIT_POST, or its session id on the post), and another step is the orchestrator's."""
    qs = questions(text)
    names = [n for q in qs for n in STEP_NAME.findall(q)]
    if not names:
        return None
    root = project_dir(data)
    posts = board_posts(root) if posts is None else posts
    role = role or (os.environ.get("KIT_ROLE") or "").strip().lower() or ("orchestrator" if is_orchestrator(data) else "")
    sid, mine = _sid(data), str(os.environ.get("KIT_POST") or "").lower()
    for n in names:
        p = posts.get(n.lower())
        if not isinstance(p, dict):
            continue
        if role == "orchestrator":
            o = str(p.get("orchestrator") or "")
            if not o or (sid and o == sid) or (not p.get("launched_at") and not p.get("session_id")):
                return n, role
        elif role == "part":            # its own step is its to do; another is the orchestrator's (PART_CHOICE), never his
            own = str(p.get("id") or "").lower() == mine or (sid and str(p.get("session_id") or "") == sid)
            return n, ("part" if own else "orchestrator's")
    return None


def asks_choice(text, data=None, posts=None, role=None):
    """True when a message asks the owner to choose what the session decides itself (R17), judged by NR1's
    `own_choice`: what the question touches, not its words."""
    return own_choice(text, data or {}, posts=posts, role=role) is not None


def full_auto(data):
    a = (config(data).get("kit") or {}).get("autonomy") or {}
    return bool(a.get("auto_defaults") or a.get("carry_on")) or str(a.get("level") or "") == "full_auto"


ASK_CHOICE_REASON = ("REFUSED (R17): you are on full_auto and your message asks the owner to choose what you decide "
                     "yourself. Never ask: pick the default or the best option, do it, and report what you did. A choice "
                     "only he can give (his ears or eyes, taste, money, a licence, a change of direction, deleting his "
                     "things, his access) is ONE question post: `python3 -I .kit/kit.py ask --needs ...`.")


# K2 (the owner, 2026-12-10): R17 told a part to "do it" when the choice was a new step, which only the orchestrator makes
PART_CHOICE = ("You are a part: what is the orchestrator's (a new step, a launch, a land, another step's work) is not yours to "
               "do: write it as a comment under your own post, addressed to the orchestrator, with the owner's words.")


# D34 (the owner, 2026-12-11: "why were you just sitting there again, doing nothing? Didn't you literally add a rule
# that stopped you?"): a turn never ends asking leave for, or announcing, the session's own next work.
# a yes/no question that opens with the modal ("Shall I...?", "So, should we...?"), never "Why should I...?"
_ASK_LEAVE = re.compile(r"^(?:[\W_]*(?:so|ok|okay|then|now|and),?\s+)?(?:(?:shall|should|can|may)\s+(?:i|we)\b|"
                        r"(?:je|on)\s+(?:commence|continue|lance|y va|m'y mets)\b)|"
                        r"\b(?:would you like me to|want me to|voulez-vous que je)\b", re.I)
_PROMISE = re.compile(r"^(?:next,?\s+|now,?\s+|then,?\s+)?(?:i'll|i will|i'm going to|i am going to|let me|going to)\b", re.I)
_OWNERS_OWN = re.compile(r"\b(?:money|pay|paid|buy|price|licen[cs]e|password|log ?in|sign ?in|your (?:access|account|taste|"
                         r"ears|eyes)|prefer|which (?:look|sound|colou?r|voice)|delete your|change of direction)\b", re.I)
STALL_REASON = ("REFUSED (D34): this turn ends asking leave for, or announcing, your own next work. Do it now, in this "
                "turn, and report what you did. A choice only the owner can make (his taste, money, access, a change of "
                "direction) is ONE question post: `python3 -I .kit/kit.py ask --needs ...`.")


_COMMON = {"about", "after", "again", "before", "could", "first", "maybe", "might", "now", "should", "shall", "start",
           "their", "there", "these", "thing", "think", "those", "where", "which", "while", "would", "would", "your",
           "want", "next", "with", "that", "this", "then", "from", "into", "what", "have",
           "commence", "continue", "proceed", "begin", "carry", "lance", "going", "keep"}   # asking to go on names nothing


def _words(s):
    return {w for w in re.findall(r"[a-z][a-z0-9-]{3,}", str(s or "").lower()) if w not in _COMMON}


def own_work(data, root=None):
    """The titles of this session's own work (its task list's tasks and stages, task_sync's record), [] when none."""
    sid = re.sub(r"[^a-zA-Z0-9._-]", "_", str(os.environ.get("CLAUDE_CODE_TASK_LIST_ID") or (data or {}).get("session_id")
                                              or (data or {}).get("conversation_id") or "session"))
    try:
        with open(os.path.join(root or project_dir(data), ".kit", "run", "tasks", "%s.json" % sid), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return []
    return [str(t) for t in (st.get("subs") or {}).values()] + [str(t) for t in (st.get("stages") or {}).values()]


def stalls(text, own=()):
    """D34: True when a closing message asks the owner's leave for the session's own work ("Shall I start on the
    picker?", the picker one of its tasks) or ends on a promise of its next work ("I'll start the survey now.").
    Whose work a question touches is judged as NR1 judges a step: by what it names, here the session's own tasks
    (`own`); a question that touches none of them is his to answer, never a stall."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", re.sub(r"```.*?```", " ", str(text or ""), flags=re.S))
             if s.strip() and not s.lstrip().startswith(">")]
    if not sents:
        return False
    mine = set().union(*(_words(t) for t in own)) if own else set()
    for s in sents:
        named = _words(s)
        if s.endswith("?") and _ASK_LEAVE.search(s) and not _OWNERS_OWN.search(s) and (not named or named & mine):
            return True
    last = sents[-1].lstrip("-* ")
    return bool(_PROMISE.match(last)) and not last.endswith("?") and not _OWNERS_OWN.search(last)


def closing_reason(text, data):
    """A closing message's refusal at Stop (save_on_stop.py), or None: asking whether to push (R6/CL89, every turn),
    or, under full_auto, asking the owner to choose (R17). Was kit_say_it_once.stop_verdict, less the "·" length rule."""
    t = str(text or "").strip()
    if t in ("", "\u00b7"):
        return None
    if asks_push(t, data):
        return ASK_PUSH_REASON
    if full_auto(data) and asks_choice(t, data):
        return ASK_CHOICE_REASON
    if full_auto(data) and stalls(t, own_work(data)):
        return STALL_REASON
    return None

def send_main(data, claude):
    """A message between sessions is a pointer (CL38) and never asks whether to push (CL89)."""
    args = (data.get("toolCall") or {}).get("args") or {}
    ti = data.get("tool_input") or {}
    msg = args.get("Message") or args.get("message") or ti.get("message") or ""
    if not isinstance(msg, str) or msg.startswith(FORWARD):
        return _allow(claude)
    cap = min(limit("done_message_chars", 240, data) if msg.lstrip().startswith("Done.") else limit("message_chars", 600, data),
              MESSAGE_CEILING)
    if asks_push(msg, data):
        return _deny(claude, ASK_PUSH_REASON)
    shape = message_shape(msg)
    if len(msg) > cap or shape:
        return long_message(data, claude, msg, shape, cap, args, ti)
    hop = hop_refusal(data, msg, args, ti)
    if hop:
        return _deny(claude, hop)
    return _allow(claude)


def _loop_guard_mod(root):
    """LG4: kitcore/loop_guard.py, loaded by its path (stdlib only): the project's installed kit, else the kit's own
    repo (this hook's kit/ folder)."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(root, ".kit", "kitcore", "loop_guard.py"), os.path.join(root, "kit", "kitcore", "loop_guard.py"),
              os.path.join(here, "kitcore", "loop_guard.py")):
        if os.path.isfile(p):
            try:
                spec = importlib.util.spec_from_file_location("kit_loop_guard", p)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
            except Exception:  # noqa: BLE001 - no guard module: the message passes, as before LG4
                return None
    return None


def hop_refusal(data, msg, args, ti):
    """LG4: the hop cap and the debounce on a message between sessions (the clerk's forward is never counted)."""
    root = kit_home(data)
    lg = _loop_guard_mod(root)
    if lg is None:
        return None
    to = str(ti.get("session_id") or ti.get("to") or ti.get("session_name") or args.get("session_id") or args.get("to") or "")
    me = str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id") or "")
    tp = str(data.get("transcript_path") or data.get("transcriptPath") or "")
    try:
        return lg.hop_refusal(root, me, to, msg, head=lg.step_head(root, lg.post_of(msg)) if lg.post_of(msg) else "",
                              owner_n=len(typed_by_owner(tp)) if tp else 0)
    except Exception:  # noqa: BLE001 - a guard that cannot read its rows lets the message through
        return None


def _receiver_post(root, to):
    """O5h: where a long message's text goes: the post the receiver works on (its session_id), else the sender's own
    step (KIT_POST), else the orchestrator's post."""
    to = str(to or "").strip()
    if to:
        try:
            docs = _load_board_store(root).server_docs("posts", repo_root=root) or {}
        except Exception:  # noqa: BLE001 - board unreadable: the sender's own post
            docs = {}
        for pid, p in docs.items():
            if str((p or {}).get("session_id") or "") == to and not str(pid).startswith("_"):
                return pid
    return str(os.environ.get("KIT_POST") or "").strip() or "_orchestrator"


def _artifact_board_on_web(data):
    """A web session whose board is the claude.ai Artifact: a local write does not reach the receiver (CL91)."""
    try:
        from sessions import kitcore
        if not kitcore(project_dir(data), "platform").is_claude_web():
            return False
    except Exception:  # noqa: BLE001
        return False
    cfg = config(data) or {}
    k = cfg.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    return any("claude.ai/" in str(u or "") for u in (cfg.get("board_url"), k.get("artifact_url"), a.get("url")))


def long_message(data, claude, msg, shape, cap, args, ti):
    """O5h (D8): a message too long or holding a table/quote/code block is never refused for a retry: its text becomes one
    comment under the receiver's post and the send goes on as the pointer to it. Where the input cannot be rewritten
    (agy), the refusal names the comment already written. No board to write: refused as before, nothing lost."""
    import hashlib
    root = project_dir(data)
    to = (args.get("to") or args.get("Recipient") or ti.get("to") or args.get("session_id") or ti.get("session_id") or "")
    to = str(to).strip().strip('"')
    sender = os.environ.get("KIT_SESSION_ID") or str(data.get("session_id") or "")
    post = _receiver_post(root, to)
    cid = "msg-%s" % hashlib.sha256(("%s\n%s\n%s" % (sender, to, msg)).encode("utf-8")).hexdigest()[:10]
    doc = {"post_id": post, "from": "part" if os.environ.get("KIT_POST") else "orchestrator",
           "author": os.environ.get("KIT_POST") or sender or "session", "text": msg, "to": str(to), "kind": "message"}
    ok = False
    try:
        ok = bool(_load_board_store(root).write("set", "comments", cid, doc, repo_root=root))
    except Exception:  # noqa: BLE001
        ok = False
    why = ("holds %s" % shape) if shape else "is %d characters (limit %d)" % (len(msg), cap)
    pointer = "Check comment %s under %s." % (cid, post)
    if ok and _artifact_board_on_web(data):          # the comment sits in this container's copy only: never a pointer
        ok = False
    if not ok:
        return _deny(claude, "REFUSED: this message %s and the board could not be written, so no comment holds it. "
                     "Say it once: write it as comment %s under %s, then send \"%s\"." % (why, cid, post, pointer))
    if not claude:
        return _deny(False, "This message %s: its text is now comment %s under %s. Send only: %s" % (why, cid, post, pointer))
    out = dict(ti or args)
    out["Message" if "Message" in out else "message"] = pointer
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "permissionDecisionReason": "O5h: the message %s; its text is comment %s under %s, the send is its pointer" % (why, cid, post),
        "updatedInput": out}}))
    return 0


def _allow(claude):
    if not claude:
        print(json.dumps({"decision": "allow"}))
    return 0


def _deny(claude, reason):
    if claude:
        print(reason, file=sys.stderr)
        return 2
    print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
    return 0


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        print(json.dumps({"decision": "allow"}))
        return 0
    if not isinstance(data, dict):
        return _allow(False)
    claude = is_claude_payload(data)
    name = str((data.get("toolCall") or {}).get("name") or data.get("tool_name") or "")
    if name in SEND_TOOLS:
        return send_main(data, claude)
    bs = _load_board_store(project_dir(data))
    if getattr(bs, "DECLARE_TOOL", None) is not None and bs.DECLARE_TOOL.match(name):
        return declare_main(data, bs)
    canon = bs.normalize(name, data.get("tool_input") or {}) if hasattr(bs, "normalize") else (
        data.get("tool_input") if name == "ArtifactData" else None)
    if canon is not None:                             # A1e: every form of the store's tools meets the same rules
        return board_main(dict(data, tool_name="ArtifactData", tool_input=canon), claude)
    if name.endswith("create_session"):
        return board_main(data, claude)
    return bash_main(data, claude)
