#!/usr/bin/env python3
"""The kit's guard, agy PreToolUse on run_command: refuses the gestures that destroy work, and only those.

A recursive rm outside /tmp; git clean (not a dry run); git reset --hard; a force push (--force, -f, --force-with-lease,
a +refspec); deleting a remote branch; git add of a file matching `kit.guard.never_add` in .kit/config.json.
The command is parsed with shlex, so a commit message that MENTIONS rm -rf is not refused (a guard that refuses too
much gets disabled). Output follows agy's PreToolUse JSON contract: {"decision": "allow"|"deny", "reason": "..."}.
"""
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import config, is_claude_payload, project_dir  # noqa: E402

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
        if t in OPERATORS:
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


def verdict(words: list[str], never_add=(), allow_add=(), cwd: str | None = None) -> str | None:
    words = strip_prefix(words)
    if not words:
        return None
    cmd = words[0].rsplit("/", 1)[-1]
    args = words[1:]

    if cmd in ("bash", "sh", "zsh") and "-c" in args:
        i = args.index("-c")
        if i + 1 < len(args):
            return check(args[i + 1], never_add, allow_add, cwd=cwd)
        return None
    if cmd in ("bash", "sh", "zsh") and args and not args[0].startswith("-"):
        return verdict(args, never_add, allow_add, cwd=cwd)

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
                v = verdict(sub_clean, never_add, allow_add, cwd=cwd)
                if v:
                    return f"find {a}: {v}"
        return None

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


def check(command: str, never_add=(), allow_add=(), cwd: str | None = None) -> str | None:
    for seg in segments(command):
        v = verdict(seg, never_add, allow_add, cwd=cwd)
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
    return 0 if t in ("kit-cards", "kit-route", "statusline-setup", "claude-code-guide") else 1


def subagent_launch_count(tool_name: str, args: dict) -> int:
    """1 for an agy `invoke_subagent` that spawns a part/review session; 0 for lightweight kit-cards/clerk."""
    if tool_name != "invoke_subagent":
        return 0
    tname = str(args.get("TypeName") or "").strip().lower()
    role = str(args.get("Role") or "").strip().lower()
    if tname in ("kit-cards", "kit-route") or "board cards" in role or "board clerk" in role:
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


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        print(json.dumps({"decision": "allow"}))
        return 0
    claude = is_claude_payload(data)
    g = config(data).get("kit", {}).get("guard", {})
    never_add = g.get("never_add", [])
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
    reason = check(command, never_add, allow_add, cwd=project_dir(data))
    loop = batch_refusal(command) if not reason else None
    if loop:
        if claude:
            print(canary_message(loop), file=sys.stderr)
            return 2
        print(json.dumps({"decision": "deny", "reason": canary_message(loop)}, ensure_ascii=False))
        return 0
    full = capacity_refusal(command, project_dir(data)) if not reason else None
    if full:
        msg = ("NOT LAUNCHED: %s.\n\nThe kit's guard keeps this device under its session cap (`python3 -I .kit/device.py`): "
               "past it the computer runs out of memory and every session crashes. Leave the step planned (do not mark it "
               "in progress) and launch it when a part ends." % full)
        if claude:
            print(msg, file=sys.stderr)
            return 2
        print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
        return 0
    if not reason:
        if not claude:
            print(json.dumps({"decision": "allow"}))
        return 0
    hook_path = os.path.relpath(os.path.abspath(__file__), project_dir(data))
    msg = (
        f"REFUSED: {reason}.\n\n"
        f"The kit's guard ({hook_path}): work lost to a deletion cannot be recovered. The ways out:\n"
        "  - a tracked file or folder: git rm <path>, in a commit of its own;\n"
        "  - a commit to undo: git revert <commit> (history stays; nothing is forced);\n"
        "  - scratch files: keep them under /tmp, where rm -r is allowed.\n"
        "If the owner explicitly asked for this exact command, say so and ask them to run it."
    )
    if claude:
        print(msg, file=sys.stderr)
        return 2
    print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
