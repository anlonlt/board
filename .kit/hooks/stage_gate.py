#!/usr/bin/env python3
"""A part's Stages, and the one gate between them (P2.2). Claude Code (web, cli) and agy; one script, by event.

  SessionStart: the project's lines (the board rule, the trunk, the memory, where things stand: `kit.py resume`), the
      say-it-once rule as guidance, and the clone made fresh (`landing.py setup`, `kit.py fresh`); P3.4e's tier 1, what
      the session observes of itself against its platform's profile (session folder's observed.json; a line per mismatch).
  UserPromptSubmit (Claude) / PreInvocation (agy): once a session is known to be a part (KIT_POST, its launch prompt,
      its branch: `task_sync.part_post`), its `kit.py start` (its branch and brief, P3.2b) and its Stage 1 line, once; the orchestrator's `start` (its lease and brief). A web part has no KIT_POST and its prompt does not
      exist yet at SessionStart, so the brief waits for it.
  PreToolUse: Stage 1 is a hard block. A part's write to a project file (Edit, Write, NotebookEdit, a Bash command that
      writes one) is refused until its post has `audit.at`, put there by `kit.py audit <post> --save`: the `rg` hits of
      the code it touches, each classed, and its tests. Free meanwhile: outside the project, .kit/run (the audit lives
      there) and docs/prompts. The board unreadable: the edit goes, and a line says so. A review's CR- post, the
      orchestrator and a plain session are never gated. What this hook cannot see: a program the part runs that writes
      files itself (`python3 gen.py`).
  PreToolUse, FL1: a write to a path another live step holds a file lease on (`kit.py lease`, claims/lease/ on
      board-mirror) is
      refused, naming the holder (lease_decide); expired, released and done steps' leases refuse nothing.
  PreToolUse also gives a file write the memory it needs (memory_jit.py, P4.1: kit_memory_jit's job, once a session
      per entry; agy gets it at PostInvocation), and, at any session's first write to kit/, scripts/ or install.py, the
      suites that guard it (G1, read by the runner itself; never a block).
  PostToolUse: after `kit.py audit --save` passed, the Stage 2 guide once (Claude: now; agy accepts injected steps only
      at SessionStart, Pre- and PostInvocation, so it waits for PostInvocation). (`kit.py resume` stamps its own read
      since P4.1b: kitcore.common.stamp_read.)
  Each event marks session_dir(sid)/hooks.json (P4.1b, kitcore.probe.mark_hook).
State: run_dir()/s/<session>/stage.json.
"""
import glob
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sessions import config, in_setup, is_claude_payload, limit, memory_dir, project_dir  # noqa: E402

WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit", "edit_file", "write_file")
BASH_TOOLS = ("Bash", "run_command")
ALWAYS = (".kit/run/", "docs/prompts/")              # the audit lives in .kit/run/form/
UNKNOWN = "?"                                       # a write whose target the command does not name (git apply, patch)
AUDIT_SAVE = re.compile(r"\bkit\.py\"?\s+audit\s+(\S+)[^\n;&|]*--save\b")
AUDIT_SAVED = "audit: on post "
# P3.8: trials.py reads the part's steps from here (one source); the gate itself no longer stamps on it (P4.1b:
# `kit.py resume`/`start` stamp their own read, common.stamp_read)
RESUME = re.compile(r"\bkit\.py\b[^\n;&|]*\b(?:resume|start)\b")


def run_dir(root):
    return os.environ.get("KIT_RUN_DIR") or os.path.join(root, ".kit", "run")


def _sid(data):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(data.get("session_id") or data.get("conversationId")
                                               or data.get("conversation_id") or os.environ.get("CLAUDE_CODE_SESSION_ID")
                                               or "default")).strip("_") or "default"


def state_path(root, data):
    """The gate's state per session, and per project when the run folder is shared (KIT_RUN_DIR: the test runner gives
    one to every test of a suite file, so a test's state reached the next one: D27's class `check`)."""
    if os.environ.get("KIT_RUN_DIR"):
        import hashlib
        tag = hashlib.sha1(os.path.realpath(root).encode("utf-8")).hexdigest()[:10]
        return os.path.join(run_dir(root), "s", _sid(data), tag, "stage.json")
    return os.path.join(run_dir(root), "s", _sid(data), "stage.json")


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path, st):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
    except OSError:
        pass


def _tool(data):
    tc = data.get("toolCall")
    if isinstance(tc, dict):
        return str(tc.get("name") or ""), (tc.get("args") if isinstance(tc.get("args"), dict) else {})
    ti = data.get("tool_input")
    return str(data.get("tool_name") or ""), (ti if isinstance(ti, dict) else {})


def _cmd(args):
    return str(args.get("command") or args.get("CommandLine") or "")


def edit_targets(args):
    out = []
    for k in ("file_path", "notebook_path", "path", "TargetFile", "Path"):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    return out


# ---------------------------------------------------------------- what a Bash command writes

_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?:\n|$)", re.S)
_QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
_REDIRECT = re.compile(r"(?<![<>=-])(?:\d|&)?>>?\|?[ \t]*([^\s;&|<>()]+)")
_PY_OPEN = re.compile(r"""open\(\s*(['"])([^'"]+)\1\s*,\s*(?:mode\s*=\s*)?(['"])[^'"]*[wax+][^'"]*\3""")
_PY_WRITE_TEXT = re.compile(r"""Path\(\s*(['"])([^'"]+)\1\s*\)\.write_(?:text|bytes)\(""")


def _words(seg):
    try:
        return shlex.split(seg, comments=True)
    except ValueError:
        return seg.split()


_VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))")


def _expand(word, known):
    """`$f` from the command's own assignments or the environment; a name neither gives stays (an unknown path)."""
    if "$" not in word:
        return word
    return _VAR.sub(lambda m: known.get(m.group(1) or m.group(2), os.environ.get(m.group(1) or m.group(2), m.group(0))), word)


def _segments(cmd):
    """The command's simple commands, each a list of words, split on ; && || | & and newlines outside quotes."""
    lexer = shlex.shlex(cmd.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    lexer.commenters = "#"
    try:
        tokens = list(lexer)
    except ValueError:                               # an unbalanced quote: the words as they are
        tokens = cmd.split()
    out, cur = [], []
    for tok in tokens:
        if tok and set(tok) <= set(";&|()"):
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        out.append(cur)
    return out


def bash_targets(cmd):
    """The files a shell command would write, as written in it; UNKNOWN for a write it does not name a file for."""
    cmd = str(cmd or "")
    out = []
    for m in _PY_OPEN.finditer(cmd):                 # python -c / heredoc: open('x', 'w')
        out.append(m.group(2))
    for m in _PY_WRITE_TEXT.finditer(cmd):
        out.append(m.group(2))
    bodies = []

    def _keep_head(m):
        bodies.append(m.group(3))
        return "\n"
    outer = _HEREDOC.sub(_keep_head, cmd)             # a heredoc's body is data, not commands
    # a quoted word that is a plain path stays (`> "out.py"`); quoted text (`echo 'a > b'`, a commit message) is not a redirect
    flat = _QUOTED.sub(lambda m: m.group(0)[1:-1] if re.fullmatch(r"[\w./~+-]+", m.group(0)[1:-1]) else "Q", outer)
    known = {}
    for w in _segments(outer):                      # the names the command assigns, for `> $f` below
        if w and all(re.match(r"^[A-Za-z_]\w*=", x) for x in w):
            for x in w:
                n, _, v = x.partition("=")
                if "$(" not in v and "`" not in v:
                    known[n] = _expand(v, known)
    for m in _REDIRECT.finditer(flat):
        t = m.group(1)
        if t.startswith("&") or t in ("/dev/null", "/dev/stderr", "/dev/stdout"):
            continue
        out.append(_expand(t.strip("\"'"), known))
    known = {}
    for w in _segments(outer):                      # LQ1: split outside quotes (a sed script's `;` is not a command)
        if w and all(re.match(r"^[A-Za-z_]\w*=", x) for x in w):
            for x in w:                              # f=docs/x.md; sed -i ... $f: the name is the file
                n, _, v = x.partition("=")
                if "$(" not in v and "`" not in v:
                    known[n] = _expand(v, known)
            continue
        w = [_expand(x, known) for x in w]
        while w and re.match(r"^\w+=", w[0]):        # FOO=1 cmd
            w = w[1:]
        if w and w[0] in ("sudo", "env", "command", "nohup", "time"):
            w = w[1:]
        if not w:
            continue
        name, rest = os.path.basename(w[0]), w[1:]
        files = [x for x in rest if not x.startswith("-")]
        if name == "tee":
            out += files
        elif name in ("sed", "perl") and any(re.match(r"^-[a-zA-Z]*i", x) for x in rest):
            # sed -i 's/a/b/' f1 f2: the script is the first plain word unless -e/-f gave it
            plain, given, skip = [], False, False
            for x in rest:
                if skip:
                    skip = False
                elif re.match(r"^-[a-zA-Z]*[ef]$", x) or x in ("--expression", "--file"):
                    given, skip = True, True
                elif x.startswith(("--expression=", "--file=")) or re.match(r"^-[a-zA-Z]*[ef].+", x):
                    given = True
                elif not x.startswith("-"):
                    plain.append(x)
            out += plain if given else plain[1:]
        elif name in ("cp", "mv", "install", "ln", "rsync") and len(files) >= 2:
            t = next((x.split("=", 1)[1] for x in rest if x.startswith("--target-directory=")), None)
            if "-t" in rest:
                t = rest[rest.index("-t") + 1] if rest.index("-t") + 1 < len(rest) else UNKNOWN
            out.append(t or files[-1])
        elif name in ("touch", "truncate", "rm", "unlink", "mkdir"):
            out += [x for x in files if not re.match(r"^\d+[KMG]?$", x)]
        elif name == "patch" and "--dry-run" not in rest:
            out.append(UNKNOWN)
        elif name == "git" and rest[:1] == ["apply"] and not ({"--check", "--stat", "--numstat", "--summary"} & set(rest)):
            out.append(UNKNOWN)
        elif name == "dd":
            out += [x[3:] for x in rest if x.startswith("of=")]
        elif name == "git" and rest[:1] in (["checkout"], ["restore"]) and (rest[0] == "restore" or "--" in rest):
            # FL1: `git checkout [<rev>] -- f`, `git restore f`: the files are rewritten
            tail = rest[rest.index("--") + 1:] if "--" in rest else rest[1:]
            out += [x for x in tail if not x.startswith("-")]
    return list(dict.fromkeys(t for t in out if t))


def moved_sources(cmd):
    """FL1: the sources of `mv a b` (and `git mv`): a move removes them, a write to a leased file. Not a Stage 1
    target (bash_targets keeps its own measure)."""
    out = []
    for w in _segments(_HEREDOC.sub("\n", str(cmd or ""))):
        while w and re.match(r"^\w+=", w[0]):
            w = w[1:]
        if w and os.path.basename(w[0]) == "git" and w[1:2] == ["mv"]:
            w = w[1:]
        if w and os.path.basename(w[0]) == "mv":
            t = w[w.index("-t") + 1] if "-t" in w[:-1] else None
            files = [x for x in w[1:] if not x.startswith("-") and x != t]
            out += files if t else files[:-1]
    return out


# ---------------------------------------------------------------- where a part may write before its audit

def free_path(target, root, cwd=None):
    """True for a file a part may write before its audit: .kit/run, docs/prompts, outside the project (the scratchpad,
    the temp dirs). UNKNOWN is never free."""
    if target == UNKNOWN:
        return False
    t = os.path.expanduser(target)
    full = os.path.realpath(t if os.path.isabs(t) else os.path.join(cwd or root, t))
    r = os.path.realpath(root)
    if full != r and not full.startswith(r + os.sep):
        return True
    rel = os.path.relpath(full, r).replace(os.sep, "/")
    return any(rel == a.rstrip("/") or rel.startswith(a) for a in ALWAYS)


# ---------------------------------------------------------------- the part and its audit

def has_audit(post):
    a = post.get("audit") if isinstance(post, dict) else None
    return isinstance(a, dict) and bool(str(a.get("at") or "").strip())


def read_post(root, pid):
    """The post from the board (board_cli.py get), or None when the board cannot be read."""
    cli = os.path.join(root, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return None
    try:
        # measured (IG1, 2026-12-05): 10 reads of a post from the local board took 0.07 to 0.09 s; 12 s stays inside
        # the hook's 25 s in the table
        r = subprocess.run([sys.executable, "-I", cli, "get", "posts", pid], capture_output=True, text=True,
                           timeout=12, cwd=root)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        d = json.loads(r.stdout)
        return (d.get("data") if isinstance(d.get("data"), dict) else d) if isinstance(d, dict) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def part_of(data, st):
    """The post of the step this session is a part of, or "" (the orchestrator, a review, a plain session)."""
    role = str(os.environ.get("KIT_ROLE") or "").strip().lower()
    if role in ("orchestrator", "review", "clerk", "owner") and not os.environ.get("KIT_POST"):
        return ""
    try:
        import task_sync
        pid = task_sync.part_post(data, st.setdefault("tt", {})) or ""
    except Exception:  # noqa: BLE001 - no part known: nothing to gate
        return ""
    return "" if pid.lower().startswith("cr-") else pid


def audit_cmd(pid):
    return "python3 -I .kit/kit.py audit %s --query '<rg pattern>'" % pid


def refusal(pid, targets):
    """At most 4 lines, and the exact command (P2.2's bar)."""
    return ("NOT YET (Stage 1, Survey): %s is code, and step %s has no audit on its post.\n"
            "Find what you will touch, class each hit, list your tests:  %s\n"
            "Then:  python3 -I .kit/kit.py audit %s --save\n"
            ".kit/run and docs/prompts stay writable meanwhile." % (", ".join(targets[:3]), pid, audit_cmd(pid), pid))


def brief(pid):
    return ("STAGE 1 (Survey), step %s: before your first code edit, find the code you will touch with rg, not from "
            "memory: `%s` (as many --query as needed) writes .kit/run/form/%s.audit.md; class each hit change, helper or "
            "out, list your tests (one [cross-entry]), then `python3 -I .kit/kit.py audit %s --save` (or class, test and "
            "save in one call: `audit %s --fill --change <path|glob|path:line> --helper ... --rest out --test \"<test> "
            "[cross-entry]\" --save`, never a script). Code edits are refused until then." % (pid, audit_cmd(pid), pid, pid, pid))


def stage2(pid):
    return "\n".join([
        "STAGE 2 (Build), step %s: the audit is on the post; code edits are open." % pid,
        "1. Change what you classed `change`; a place it missed: `kit.py audit %s --query ...` again, then `--save`." % pid,
        "2. Write the tests you listed first; the [cross-entry] one reaches the change from another entry point.",
        "3. Commit in small steps on your branch; the Stop hook checkpoints and pushes it.",
        "4. Stage 3 (Check): `python3 -I .kit/kit.py done %s` runs your check and its breaks." % pid])


def decide(data, root=None, read=read_post):
    """(refusal text or "", why): the gate's verdict on one PreToolUse call."""
    if not isinstance(data, dict):
        return "", "no payload"
    root = root or project_dir(data)
    name, args = _tool(data)
    if name in WRITE_TOOLS:
        targets = edit_targets(args)
    elif name in BASH_TOOLS:
        targets = bash_targets(_cmd(args))
    else:
        return "", "not a write"
    cwd = str(data.get("cwd") or root)
    code = [t for t in targets if not free_path(t, root, cwd)]
    if not code:
        return "", "no code written"
    path = state_path(root, data)
    st = _load(path)
    pid = part_of(data, st)
    if not pid:
        _save(path, st)
        return "", "not a part"
    st["sid"], st["post"] = _sid(data), pid
    if st.get("audit_ok") == pid:
        late = late_hold(root, st, pid, read)
        if late:
            _save(path, st)
            return late, "late item not in the intent"
        nt = no_task(root, data)
        if nt:
            _save(path, st)
            return nt, "no task in progress"
        held = edit_claim(root, st, pid, name, args, cwd)
        _save(path, st)
        return (held, "held by another session") if held else ("", "audit seen")
    post = read(root, pid)
    if post is None:
        _save(path, st)
        return "", "board unreadable"
    if has_audit(post) and has_intent(post, root, pid):
        st["audit_ok"] = pid
        nt = no_task(root, data)
        if nt:
            _save(path, st)
            return nt, "no task in progress"
        held = edit_claim(root, st, pid, name, args, cwd)     # O5g: a claim only for an edit the gate lets through
        _save(path, st)
        return (held, "held by another session") if held else ("", "audit and intent on the post")
    _save(path, st)
    if has_audit(post):
        return intent_refusal(pid, code, root), "no intent"
    return refusal(pid, code), "no audit"


# ---------------------------------------------------------------- FL1: another step's file lease

def _rel(target, root, cwd):
    t = os.path.expanduser(target)
    full = os.path.realpath(t if os.path.isabs(t) else os.path.join(cwd or root, t))
    r = os.path.realpath(root)
    if full != r and not full.startswith(r + os.sep):
        return ""
    return os.path.relpath(full, r).replace(os.sep, "/")


def _step_done(root):
    """done(post): the board says the holder's step is done, landed, complete (read only for a lease that would refuse)."""
    def done(pid):
        p = read_post(root, str(pid or "")) or {}
        return str(p.get("status") or "").strip().lower().startswith(("done", "landed", "complete", "closed", "merged"))
    return done


def lease_decide(data, root=None, read_done=None):
    """(refusal text or "", why): FL1's verdict on one PreToolUse call: a write (Edit, Write, MultiEdit, NotebookEdit,
    a Bash command that writes, moves or checks out a file) to a path another live step holds a lease on is refused,
    naming the holder; the holder's own write goes. A session that is no step (the orchestrator, a plain session) is
    refused too: a held file is the holder's until it ends. A kit with no lease code, or no git: nothing refused."""
    if not isinstance(data, dict):
        return "", "no payload"
    root = root or project_dir(data)
    name, args = _tool(data)
    if name in WRITE_TOOLS:
        targets = edit_targets(args)
    elif name in BASH_TOOLS:
        targets = bash_targets(_cmd(args)) + moved_sources(_cmd(args))
    else:
        return "", "not a write"
    cwd = str(data.get("cwd") or root)
    rels = [r for r in (_rel(t, root, cwd) for t in targets if t != UNKNOWN) if r and not r.startswith(".kit/run/")]
    if not rels:
        return "", "no project file written"
    from sessions import kitcore
    lc = kitcore(root, "land_claims")
    if lc is None or not hasattr(lc, "holder_of"):
        return "", "no lease code"
    return _held_by_other(lc, data, root, rels, read_done)


def _held_by_other(lc, data, root, rels, read_done):
    """(refusal or "", why) for the first of `rels` another step's live lease holds."""
    st = _load(state_path(root, data))
    pid = part_of(data, st) or str(os.environ.get("KIT_POST") or "")
    done = read_done or _step_done(root)
    for rel in rels:
        try:
            c = lc.holder_of(root, rel, post=pid, done=done)
        except Exception:  # noqa: BLE001 - a lease that cannot be read refuses nothing; the land still checks
            return "", "leases unreadable"
        if c:
            return ("REFUSED (file lease, FL1): %s is held by step %s (%s, until %s).\n"
                    "Work on other files, or wait for it to finish; `python3 -I .kit/kit.py lease --list` shows every "
                    "lease." % (rel, c.get("post"), ", ".join(c.get("paths") or []), c.get("expires"))), "held"
    return "", "no lease held by another step"


def _item_tag(item):
    """What names an item in the intent: its id (`O5h`, `comment orch-1`), else its first four words."""
    s = re.sub(r"^comment\s+", "", str(item))
    m = re.match(r"\s*([A-Za-z]+\d+[a-z]?|[\w.-]+-\d+)\b", s)
    return (m.group(1) if m else " ".join(re.findall(r"\w+", s)[:4])).lower()


def late_hold(root, st, pid, read=None):
    """I37 (D34): an item added after the survey is held from code once, until the post's intent names it."""
    p = os.path.join(os.environ.get("KIT_RUN_DIR") or os.path.join(root, ".kit", "run"), "late",
                     re.sub(r"[^\w.-]", "_", str(pid)) + ".json")
    try:
        with open(p, encoding="utf-8") as fh:
            items = json.load(fh)
    except (OSError, ValueError):
        return ""
    said = st.setdefault("late_said", [])
    todo = [x for x in items if x not in said]
    if not todo:
        return ""
    post = (read or read_post)(root, pid) or {}
    text = " ".join(re.findall(r"\w+", json.dumps(post.get("intent") or {}, ensure_ascii=False).lower()))
    missing = [x for x in todo if " ".join(re.findall(r"\w+", _item_tag(x))) not in text]
    said += todo
    if not missing:
        return ""
    return ("NOT YET (D34): %s came after your survey and the post's intent does not name %s. Write its case in "
            ".kit/run/form/%s.md under ## intent (the next edit sends it), then edit again." % (
                "; ".join(missing[:3]), "it" if len(missing) == 1 else "them", pid))


def _claims_file(root, st):
    return os.path.join(root, ".kit", "run", "claims", "%s.json" % re.sub(r"[^\w.-]", "_", str(st.get("sid") or "s")))


def edit_claim(root, st, pid, name, args, cwd):
    """O5g (the owner, 2026-12-11: three sessions fixed hook.py tools() at once): a part's first allowed edit of a
    function takes its fix claim itself (GC1, no command to know), in the background so the gate never waits on the
    network; a claim found held by a live branch of another session is said once, at the next edit, with that branch,
    so this one lands or joins that work instead of a second fix. A holder whose branch landed or is gone holds nothing."""
    if name not in ("Edit", "MultiEdit", "Write", "edit_file", "write_to_file", "replace_file_content"):
        return ""
    seen = st.setdefault("claims", {})
    said = _claim_results(root, st, seen)
    target = str(args.get("file_path") or args.get("path") or args.get("TargetFile") or "")
    if target:
        from sessions import kitcore
        lc = kitcore(root, "land_claims")
        full = target if os.path.isabs(target) else os.path.join(cwd, target)
        top = _toplevel(os.path.dirname(full)) or root
        keys = []
        for e in (args.get("edits") if isinstance(args.get("edits"), list) else [args]):
            try:
                k = lc.edit_key(top, full, str((e or {}).get("old_string") or "")) if lc else ""
            except Exception:  # noqa: BLE001
                k = ""
            if k and not k.startswith("..") and k not in seen and k not in keys:
                keys.append(k)
        if keys:
            for k in keys:
                seen[k] = "asked"
            _claim_in_background(top, _claims_file(root, st), keys, pid)
    return said


def _toplevel(d):
    try:
        # signal: the call's own exit decides; the timeout only stops a call that hangs
        r = subprocess.run(["git", "-C", d, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _claim_in_background(top, out, keys, pid):
    """One detached process takes the claims and writes what it found to `out`; the gate never waits for it."""
    os.makedirs(os.path.dirname(out), exist_ok=True)
    code = ("import json,os,subprocess,sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from kitcore import land_claims as lc\n"
            "top, out, pid, keys = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]\n"
            "br = subprocess.run(['git','-C',top,'rev-parse','--abbrev-ref','HEAD'],capture_output=True,text=True).stdout.strip()\n"
            "res = {}\n"
            "for k in keys:\n"
            "    try:\n"
            "        taken, h = lc.claim(top, lc.FIX, k, why='edit by %s' % pid, post=pid, branch=br)\n"
            "    except Exception as e:\n"
            "        taken, h = False, {'who': '?', 'error': str(e)}\n"
            "    res[k] = {'taken': taken, 'holder': h}\n"
            "try:\n"
            "    old = json.load(open(out))\n"
            "except Exception:\n"
            "    old = {}\n"
            "old.update(res)\n"
            "json.dump(old, open(out + '.tmp', 'w')); os.replace(out + '.tmp', out)\n")
    kit_dir = _kit_dir()
    try:
        subprocess.Popen([sys.executable, "-I", "-c", code, kit_dir, top, out, pid] + keys, cwd=top,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


def _kit_dir():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return here if os.path.isdir(os.path.join(here, "kitcore")) else os.path.join(os.path.dirname(here), "kit")


def _live_branch(top, branch):
    """A holder's branch still holds work: it is on origin and not merged into the trunk."""
    if not branch or branch == "HEAD":
        return False
    try:
        # signal: git's own exit decides; the timeout only stops a call that hangs
        r = subprocess.run(["git", "-C", top, "ls-remote", "--heads", "origin", branch], capture_output=True, text=True,
                           timeout=10)   # signal: git's own exit decides; 10 s only stops a hung call
        if r.returncode or not r.stdout.strip():
            return False
        sha = r.stdout.split()[0]
        # signal: git's own exit decides; the timeout only stops a call that hangs
        m = subprocess.run(["git", "-C", top, "merge-base", "--is-ancestor", sha, "origin/main"], capture_output=True,
                           timeout=10)   # signal: git's own exit decides; 10 s only stops a hung call
        return m.returncode != 0
    except (OSError, subprocess.SubprocessError):
        return True


def _claim_results(root, st, seen):
    """What the background claims found since the last edit; the first live holder of another session, said once."""
    try:
        with open(_claims_file(root, st), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return ""
    for k, r in got.items():
        if seen.get(k) != "asked":
            continue
        h = r.get("holder") or {}
        if r.get("taken") or h.get("who") in ("?", None) or str(h.get("post") or "") == str(st.get("post") or "-"):
            seen[k] = "mine" if r.get("taken") else "unclaimed"
            continue
        seen[k] = "said"
        if not _live_branch(root, h.get("branch")):
            continue
        return ("HELD (O5g): %s is being fixed by session %s on branch %s (post %s, since %s). Land or join that work "
                "instead of a second fix; if this edit is something else, make it again and it goes through." % (
                    k, h.get("who") or "?", h.get("branch") or "?", h.get("post") or "?", h.get("at") or "?"))
    return ""


def _intent_min(root):
    from sessions import kitcore
    f = kitcore(root, "form")
    return getattr(f, "INTENT_MIN_CASES", 3), f


def has_intent(post, root, pid):
    """IG1's rule kept (the owner, 2026-12-11: intent before code): the post holds the intent's cases. When only the
    form holds them, they are sent to the post here (D8: prebake, never a refusal that costs a turn)."""
    n, f = _intent_min(root)
    got = (post or {}).get("intent")
    if isinstance(got, dict) and len(got.get("cases") or []) >= n:
        return True
    try:
        text = open(os.path.join(root, ".kit", "run", "form", "%s.md" % pid), encoding="utf-8").read()
        m = re.search(r"(?ms)^## intent[ \t]*\n(.*?)(?=^## |\Z)", text)
        it = f.parse_intent(m.group(1)) if (f and m) else {}
    except (OSError, AttributeError):
        return False
    if len([c for c in it.get("cases") or [] if "<fill" not in str(c.get("text") or "")]) < n:
        return False
    # the form holds them: the edit goes on even when the board cannot take them now (`done` sends the form again)
    _write_doc(root, "posts", pid, dict(post or {}, intent=it), cmd="update", data={"intent": it})
    return True


def intent_refusal(pid, targets, root):
    n, _ = _intent_min(root)
    return ("NOT YET (Stage 1, Survey): %s is code, and step %s has its audit but not its intent.\n"
            "Write, in .kit/run/form/%s.md under ## intent, his goal in his words and at least %d cases (one [outside]): "
            "what breaks it, where it runs, real data.\nThe next edit sends them to the post." % (
                ", ".join(targets[:3]), pid, pid, n))


# ---------------------------------------------------------------- the other events

def _probe_lines(data, root):
    """P3.4e tier 1: what this session observes of itself against its platform's profile, written to its session folder;
    one line per mismatch, none when the profile holds. Never fails the hook."""
    from sessions import kitcore
    probe = kitcore(root, "probe")
    if probe is None:
        return []
    try:
        return probe.tier1(root, _sid(data), in_hook=True)[1]
    except Exception:  # noqa: BLE001
        return []


def mark(data, root, event):
    """P4.1b: this hook event ran in this session (kitcore.probe.mark_hook; never fails the hook)."""
    from sessions import kitcore
    probe = kitcore(root, "probe")
    try:
        probe and probe.mark_hook(root, _sid(data), event)
    except Exception:  # noqa: BLE001
        pass


def session_start(data):
    """The project's lines (was kit_session_start.py) and the say-it-once rule, as guidance."""
    from sessions import inspect_claude_transcript, session_role
    c, root = config(data), project_dir(data)
    mark(data, root, "SessionStart")               # P4.1b: the kit commands check the marks once a session
    claude = is_claude_payload(data)
    k = c.get("kit", {})
    out = []
    if str((data or {}).get("source") or "") in ("compact", "clear"):
        # M5: a resume after this prints whole again (its delta is against a context this session no longer holds)
        sid = re.sub(r"[^A-Za-z0-9._-]", "_", str((data or {}).get("session_id") or ""))
        for p in (glob.glob(os.path.join(root, ".kit", "run", "resume", "*-%s.json" % sid)) if sid else []):
            try:
                os.remove(p)
            except OSError:
                pass
    if claude and str((data or {}).get("source") or "") == "compact":
        # a compaction is the safety net past the kit's limit, never how a role goes on: its context is now a summary
        role = session_role(data, root, inspect_claude_transcript(str(data.get("transcript_path") or ""))[1])  # M12
        if role in ("orchestrator", "clerk"):
            out.append("COMPACTED: this session should have handed over before. Do it now, before anything else: commit and push, then "
                       "`python3 -I .kit/handover.py --role %s`; your successor starts from `kit.py resume --role %s`." % (role, role))
        else:
            out.append("COMPACTED: your context is a summary. Start again from `python3 -I .kit/kit.py resume --role %s`, not from it." % (
                role if role in ("part", "review") else "part"))
    if k.get("setup"):
        out.append("SETUP: the kit's install is in progress (README § Install); the stop hooks are quiet until step 8 runs "
                   "`install.py . --setup-done`.")
    url = c.get("board_url")
    mode = k.get("mode", "local")
    if mode == "hybrid" and not claude:
        out.append("MODE (hybrid): Claude Code Web owns the claude.ai Artifact board (%s); git (`board-mirror` + `.story/`) "
                   "is the bridge. Listen for new cards/comments from git with `python3 -I .kit/git_watch.py --runner computer` "
                   "(no local board server or Tailscale needed). Skills: `story`, `board`." % (url or "see .kit/config.json"))
    elif url:
        if claude and k.get("runtime") == "local":
            out.append("BOARD: your result goes in ONE place, your board post (.kit/BOARD.md, board %s, CLI `.kit/board_cli.py`), "
                       "made at turn 1 and updated in full. A turn the board or a session opened ends with a single \"·\" (the owner typing in your chat gets a short answer in words); to the orchestrator: "
                       "\"Done. Check post <id>.\" Skills: `memory`, `board`. The orchestrator starts from "
                       "`python3 -I .kit/kit.py resume --role orchestrator`." % url)
            sid = str(data.get("session_id") or "") if isinstance(data, dict) else ""
            if sid:
                out.append("SESSION: your Claude Code session id is %s (the `session_id` of a post you write, unless the "
                           "orchestrator gave you an agent name to use)." % sid)
        elif claude:
            out.append("BOARD: your result goes in ONE place, your board post (.kit/BOARD.md, board %s), made at turn 1 and "
                       "updated in full. A turn the board or a session opened ends with a single \"·\" (the owner typing in your chat gets a short answer in words); to the orchestrator: \"Done. Check post <id>.\"" % url)
        else:
            out.append("BOARD: your result goes in ONE place, your board post (.kit/BOARD.md, board %s, CLI `.kit/board_cli.py`), "
                       "made at turn 1 and updated in full. A turn the board or a session opened ends with a single \"·\" (the owner typing in your chat gets a short answer in words); to the orchestrator: "
                       "\"Done. Check post <id>.\" Skills: `story`, `board`." % url)
    if any(str(os.environ.get(v) or "").lower() in ("1", "true", "yes")
           for v in ("CLAUDE_CODE_REMOTE", "KIT_REMOTE", "AGY_REMOTE")) and os.path.exists(
            os.path.join(root, ".kit", "web_takeover.py")):
        out.append("WEB: this is a remote/web session: no board server yet until you run "
                   "`python3 -I .kit/web_takeover.py` (the board from git + the steps to continue; an Artifact board: resume prints "
                   "the one filtered read to make, and `kit.py artifact post <id>` writes your own post, CL91). The orchestrator then "
                   "starts from `python3 -I .kit/kit.py resume --role orchestrator`. A part continues on its "
                   "branch; the board goes back to git with `python3 -I .kit/web_takeover.py save` (the Stop hook runs it too).")
    landing = os.path.join(root, ".kit", "landing.py")
    if os.path.isfile(landing):
        try:                                       # a hook of git's own lives in each clone: this one gets it here
            r = subprocess.run([sys.executable, "-I", landing, "setup"], capture_output=True, text=True, timeout=15, cwd=root)
            if "NOT SET" in r.stdout:
                out.append("PRE-PUSH: " + r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    talk = c.get("language", {}).get("talk")
    if talk:
        out.append("LANGUAGE: talk to the owner in %s." % talk)
    out += k.get("session_start_lines", [])
    trunk = k.get("main_branch", "main")
    out.append("END: finish with `python3 -I .kit/end_session.py`: %s" % (
        "it merges your work onto %s and pushes it, never forced (the owner's standing permission)" % trunk
        if k.get("trunk_push") else "it pushes your branch (the owner has not given the permission to push %s)" % trunk))
    fresh = []                                     # CL53: the checkout on the newest code, said before anything else
    kitpy = os.path.join(root, ".kit", "kit.py")
    if os.path.isfile(kitpy):
        try:
            sid = str((data or {}).get("session_id") or "") if isinstance(data, dict) else ""
            r = subprocess.run([sys.executable, "-I", kitpy, "fresh"] + (["--session", sid] if sid else []),
                               capture_output=True, text=True, timeout=40, cwd=root)
            fresh = [l for l in r.stdout.splitlines() if l.startswith("CHECKOUT: ")]
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            b = subprocess.run(["git", "-C", root, "rev-list", "--count", "HEAD..@{u}"], capture_output=True, text=True, timeout=10)
            if b.returncode == 0 and b.stdout.strip() not in ("", "0"):
                fresh.append("CLONE: %s commits behind its remote: git pull --no-rebase first." % b.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    out[:0] = fresh
    out += _probe_lines(data, root)
    mdir = memory_dir(data)
    mrel = os.path.relpath(mdir, root)
    if os.path.exists(os.path.join(mdir, "workflow.md")):
        out.append("WORKFLOW: how the work gets done (tools, accounts and browser profiles, cycle, limits): %s/workflow.md; "
                   "which runner runs which project: § Runners." % mrel)
    pref = os.path.join(mdir, "preferences.md")
    if os.path.exists(pref):
        with open(pref, encoding="utf-8") as fh:
            out += ["PREFERENCES (%s/preferences.md):" % mrel] + ["  " + l.strip() for l in fh if l.startswith("- ")][:15]
    role = os.environ.get("KIT_ROLE", "")
    # CL28 (the owner, 2026-11-23: "everything is on the board"): where things stand is never served from memory files.
    # A stale `Next:` line here once told the owner a decision waited on him that was long settled.
    if role in ("part", "clerk", "review"):
        out.append("PLAN: the trains on the board are the plan (`python3 -I .kit/kit.py train <train>`); your prompt says "
                   "which step is yours.")
    elif role == "orchestrator":
        out.append("PLAN: the trains on the board are your task list (`python3 -I .kit/kit.py resume` rebuilds it); "
                   "run it again before you answer the owner.")
    else:
        out.append("WHERE THINGS STAND: on the board, the one record: `python3 -I .kit/kit.py resume` (each train's "
                   "open steps from their posts, questions included, and the owner's unanswered comments).")
    if os.path.isfile(os.path.join(root, "install.py")) and os.path.isdir(os.path.join(root, "kit", "hooks")):
        out.append("KIT COMMANDS (this is the kit's own repo): `python3 -I .kit/kit.py commands <word>` before writing one: reuse, never rebuild.")
    legacy = [n for n in ("awaits.md",) if os.path.exists(os.path.join(mdir, n))]
    legacy += ["state/%s" % os.path.basename(f) for f in sorted(glob.glob(os.path.join(mdir, "state", "*.md")))
               if os.path.basename(f) != "orchestrator.md"]
    legacy += ["issues/"] if glob.glob(os.path.join(mdir, "issues", "*.md")) else []
    if legacy and role not in ("part", "clerk", "review"):
        out.append("OLD MEMORY (%d files, not read: the board holds where things stand): `python3 -I .kit/kit.py compact` "
                   "archives %s/state, awaits.md and issues/ once; post any open issue on the board first." % (len(legacy), mrel))
    ls = glob.glob(os.path.join(mdir, "lessons", "*.md"))
    if ls:
        out.append("LESSONS (%d): grep -ril '<word>' %s/lessons/" % (len(ls), mrel))
    if not in_setup(data):
        cap = limit("chat_answer_chars", 600, data)
        out.append("SAY IT ONCE: a turn the owner did not type (a session's message, a timer, a launch) ends with a single "
                   "\"·\"; the result is in your board post.%s" % (
                       " On a turn he typed, answer what was asked in at most %d characters, in %s." % (
                           cap, (c.get("language") or {}).get("talk") or "his language") if cap > 0 else ""))
    return "\n".join(out)


# measured: (P3.2, 2026-12-08) five `kit.py resume --brief --role part` on the kit's own board took 0.46 to 0.47 s, the
# orchestrator's 0.33 s; 12 s stays inside this event's 20 s in kit/hook.py's table
BRIEF_TIMEOUT_S = 12


def part_brief(root, pid, role="part"):
    """P3.2b: `kit.py start --role R [--post P]`: the role's setup (a part's step branch, an orchestrator's lease) and its
    brief, the one code path a hookless platform runs by hand. Its output (a STOP included), or the command to run."""
    kit = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return ""
    cmd = [sys.executable, "-I", kit, "start", "--role", role] + (["--post", pid] if pid else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=BRIEF_TIMEOUT_S, cwd=root)
    except (OSError, subprocess.SubprocessError):
        return "Run `python3 -I .kit/kit.py %s` first: it did not finish here." % " ".join(cmd[3:])
    return r.stdout.strip()


def prompt(data, root):
    """UserPromptSubmit / PreInvocation: once a session, `kit.py start` (P3.2b): a part's branch and brief, then its
    Stage 1 line; the orchestrator's lease and brief."""
    path = state_path(root, data)
    st = _load(path)
    if st.get("briefed"):
        return ""
    q = str(data.get("prompt") or data.get("lastUserInput") or "")
    pid = part_of(dict(data, lastUserInput=q) if q else data, st)
    orch = not pid and str(os.environ.get("KIT_ROLE") or "").strip().lower() == "orchestrator"
    if pid or orch:
        st["briefed"] = pid or "orchestrator"
    _save(path, st)
    if orch:
        return part_brief(root, "", role="orchestrator")
    if not pid:
        return ""
    return "\n\n".join(x for x in (part_brief(root, pid), brief(pid)) if x)


def _resp_text(data):
    r = data.get("tool_response")
    if isinstance(r, dict):
        return "\n".join(str(r.get(k) or "") for k in ("stdout", "output", "stderr"))
    return str(r or data.get("output") or "")


ASK_TOOLS = ("AskUserQuestion",)        # platform.TOOLS' "ask" verb on Claude Code (agy has none: kit.py ask)


def _write_doc(root, coll, doc_id, doc, cmd="set", data=None):
    from sessions import kitcore
    bs = kitcore(root, "board_store")
    return bool(bs and bs.write(cmd, coll, doc_id, doc if data is None else data, repo_root=root))


def unattended(data, root):
    """N1: no one answers this session's dialogs: a part the kit launched (KIT_POST, KIT_ROLE=part) or a part in a
    remote session (platform.is_remote_session). An interactive session the owner drives shows its dialog."""
    if str(os.environ.get("KIT_POST") or "").strip() or str(os.environ.get("KIT_ROLE") or "").strip().lower() == "part":
        return True
    from sessions import kitcore
    pl = kitcore(root, "platform")
    try:
        if not (pl and pl.is_remote_session()):
            return False
        # a remote session is unattended only when the kit launched it: its first prompt is the part's opening line
        # (the owner chatting in a claude.ai/code session on a step answers its own dialog)
        from guard_rules import PART_PROMPT, first_prompt
        return bool(PART_PROMPT.match(first_prompt(str((data or {}).get("transcript_path") or "")) or ""))
    except Exception:  # noqa: BLE001
        return False


def _gate_error(root, qid, doc, cfg):
    """The board's own refusal of a post (post_gate.check_post, the gate board_cli.py applies), or ''."""
    import importlib.util
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(root, ".kit", "post_gate.py"), os.path.join(root, "kit", "board", "post_gate.py"),
              os.path.join(here, "board", "post_gate.py"), os.path.join(here, "post_gate.py")):
        if os.path.isfile(p):
            try:
                spec = importlib.util.spec_from_file_location("kit_post_gate_n1", p)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return str(mod.check_post(qid, doc, None, cfg)[2] or "")
            except Exception:  # noqa: BLE001 - no gate read: the board's own write still applies it
                return ""
    return ""


R17_REFUSAL = "full_auto:"                 # post_gate.check_post's refusal of a question on full_auto (R17)


def session_of(root, data):
    """The session id as `kit.py whoami` names it (`session_<id>` on the web), so resume compares like with like;
    the hook's own id when kitcore cannot say."""
    from sessions import kitcore
    ks = kitcore(root, "sessions")
    try:
        who = ks.whoami() if ks else ""
    except Exception:  # noqa: BLE001
        who = ""
    return who or str((data or {}).get("session_id") or (data or {}).get("conversationId") or "")


def decide_text(filed, why):
    """N1 under full_auto (R17): the board takes no question that needs nothing only he can give, so the part
    decides: the recommended option, said in its post."""
    picks = "; ".join("**%s** for \"%s\"" % (doc["default_option"], doc["title"][:80]) for _, doc in filed)
    return ("DECIDE (N1, R17): no one answers a dialog in this session, and the board takes no question on full_auto "
            "unless it needs his senses, taste, money, a licence, a change of direction, deleting his things or his "
            "access. Go on with %s, and say in your post what you chose and why. Only such a choice is a question: "
            "`python3 -I .kit/kit.py ask --needs <which> ...`. (the board: %s)" % (picks, why[:160]))


def ask_verdict(data, root, read=read_post, write=_write_doc):
    """N1, PreToolUse on the question tool: in an unattended part, each question becomes a question post under its step
    and the call is refused with the posts' ids (the part goes on with the default); "" lets the dialog show."""
    name, args = _tool(data)
    if name not in ASK_TOOLS or not unattended(data, root):
        return ""
    st = _load(state_path(root, data))
    pid = part_of(data, st) or str(os.environ.get("KIT_POST") or "").strip()
    if not pid:
        return ""
    from sessions import kitcore
    rp = kitcore(root, "runtime_posts")
    if rp is None:
        return ""
    post = read(root, pid) or {}
    cfg = config(data)
    hours = ((cfg.get("kit") or {}).get("questions") or {}).get("default_hours") or rp.QUESTION_HOURS
    asked = rp.question_posts(args, pid, train=str(post.get("train") or ""), session=session_of(root, data), hours=hours)
    errs = {qid: _gate_error(root, qid, doc, cfg) for qid, doc in asked}
    r17 = [(qid, doc) for qid, doc in asked if errs[qid].startswith(R17_REFUSAL)]
    if r17:                                           # the board takes none of these (R17 on full_auto): the part decides
        return decide_text(r17, errs[r17[0][0]])
    filed, bad = [], [(qid, errs[qid]) for qid, _ in asked if errs[qid]]
    for qid, doc in asked:
        if errs[qid]:
            continue
        cur = read(root, qid)
        if isinstance(cur, dict) and cur and not cur.get("removed"):
            filed.append((qid, dict(doc, default_option=cur.get("default_option") or doc["default_option"])))
            continue                                  # asked again: the post as it is (its answer, its deadline) stays
        if write(root, "posts", qid, doc):
            filed.append((qid, doc))
    if filed:
        return rp.refusal_text(filed) + ("".join(" Not filed, the board refused it: %s (%s)." % (q, e[:160]) for q, e in bad))
    if bad:
        return ("NOT ASKED (N1): the board refused your question: %s. Fix it and write it with `python3 -I .kit/kit.py "
                "ask ...`, or go on with its default." % "; ".join("%s: %s" % (q, e[:200]) for q, e in bad))
    return ("NOT ASKED (N1): no one can answer a dialog in this session and the board did not take your question. "
            "Write it as one question post: `python3 -I .kit/kit.py ask \"<question>\" --option A --option B --default A "
            "--deadline <time> --about %s`, then go on with the default." % pid)


def ask_answered(data, root, write=_write_doc):
    """N1, PostToolUse on the question tool in a part the owner drives: his answer in the dialog, recorded once as a
    comment on the step ("" always: it informs no one)."""
    name, args = _tool(data)
    if name not in ASK_TOOLS:
        return ""
    pid = part_of(data, _load(state_path(root, data)))
    if not pid:
        return ""
    from sessions import kitcore
    rp = kitcore(root, "runtime_posts")
    got = rp.answer_comment(args, data.get("tool_response"), pid, session=session_of(root, data)) if rp else None
    if got:
        write(root, "comments", got[0], got[1])
    return ""


NO_TASK = ("REFUSED (TASK): none of your own tasks is in progress, so the owner's board cannot show what this edit is "
           "for (R1j's 16 fixes went under one stage task). TaskCreate the fix, its whole title as the subject, set it "
           "in_progress, then edit; mark it completed when it lands. A stage (Build, Check) is not a task.")


def no_task(root, data):
    """The owner, 2026-12-12 ("At the commit, so after it's already gone through its whole list ?"): a part's code
    edit waits until one of its own tasks (task_sync's record; a stage is none) is in progress. Claude Code only: agy's
    step list is read by update_steps. '' when it may go on."""
    if not is_claude_payload(data):
        return ""
    sid = re.sub(r"[^a-zA-Z0-9._-]", "_", str(os.environ.get("CLAUDE_CODE_TASK_LIST_ID") or data.get("session_id")
                                              or data.get("conversation_id") or "session"))
    rec = os.path.join(root, ".kit", "run", "tasks", "%s.json" % sid)
    if not os.path.isfile(rec):                       # no task list yet: the part's stages come first, then this holds
        return ""
    return "" if _load(rec).get("doing") else NO_TASK


def post_tool(data, root, read=read_post):
    """PostToolUse: the Stage 2 guide, once, after `kit.py audit <post> --save` passed ("" or the guide's text)."""
    name, args = _tool(data)
    if name in ASK_TOOLS:
        return ask_answered(data, root)
    if name not in BASH_TOOLS:
        return ""
    cmd = _cmd(args)
    m = AUDIT_SAVE.search(cmd)
    if not m:
        return ""
    pid = m.group(1).strip("'\"")
    text = _resp_text(data)
    if AUDIT_SAVED + pid not in text:
        if text.strip() or not has_audit(read(root, pid)):   # agy sends no output: the post says
            return ""
    path = state_path(root, data)
    st = _load(path)
    if pid in (st.get("stage2") or []):
        return ""
    st["stage2"] = (st.get("stage2") or []) + [pid]
    st["audit_ok"] = pid
    _save(path, st)
    return stage2(pid)


def memory_note(data, root):
    """P4.1: kit_memory_jit's job: the memory entries and lessons this file's write needs, then (M1) the rules this tool
    call is the trigger of and NL1's newer entries, once a session ("" when none, or when it fails: it informs, never
    refuses)."""
    out = []
    for name in ("note", "tool_note"):                  # each on its own: one failing never takes the other's lines
        try:
            import memory_jit
            out.append(getattr(memory_jit, name)(data, root))
        except Exception:
            pass
    return "\n".join(x for x in out if x)


def prompt_note(data, root, brief_text=""):
    """M1: at a prompt, the rules of the themes its words (and the step's task, the brief's `task:` line) name, and
    NL1's newer entries, once a session ("" when none or when it fails)."""
    task = "\n".join(ln[len("task: "):] for ln in str(brief_text or "").split("\n") if ln.startswith("task: "))
    try:
        import memory_jit
        return memory_jit.prompt_note(data, root, task=task)
    except Exception:
        return ""


KIT_FILES = re.compile(r"^(?:kit/|scripts/|install\.py$)")
LIST_LINE = "python3 scripts/run_all_tests.py --list"


def _kit_files(data, root):
    """The files under kit/, scripts/ or install.py this call writes, relative to the project."""
    name, args = _tool(data)
    if name in WRITE_TOOLS:
        targets = edit_targets(args)
    elif name in BASH_TOOLS:
        targets = bash_targets(_cmd(args))
    else:
        return []
    cwd, r, out = str(data.get("cwd") or root), os.path.realpath(root), []
    for t in targets:
        if t == UNKNOWN:
            continue
        t = os.path.expanduser(t)
        full = os.path.realpath(t if os.path.isabs(t) else os.path.join(cwd, t))
        rel = os.path.relpath(full, r).replace(os.sep, "/")
        if full.startswith(r + os.sep) and KIT_FILES.match(rel) and rel not in out:
            out.append(rel)
    return out


def guards_note(data, root, show=8):
    """G1: at a session's first write to a kit file (kit/, scripts/, install.py), any session, part or not: the suites
    that reach it, read by the runner itself (their trace, else their imports); once a
    session, never a block ("" when there is no runner here, or the session was already told). The session runs none of
    them (D18, the owner 2026-12-10): land does."""
    files = _kit_files(data, root)
    runner = os.path.join(root, "scripts", "run_all_tests.py")
    if not files or not os.path.isfile(runner):
        return ""
    path = state_path(root, data)
    st = _load(path)
    if st.get("guards_said"):
        return ""
    st["guards_said"] = files[0]
    _save(path, st)
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("kit_runner_g1", runner)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        got = mod.guards(files, root)
    except Exception as e:  # noqa: BLE001 - said, never hidden (R8), never a block
        return "G1: the suites that guard %s could not be read (%s: %s); `land` runs them (D18); `%s` lists them." % (
            files[0], type(e).__name__, e, LIST_LINE)
    if not got:
        return "G1: no suite reaches %s yet (no trace, no import): write its test; `land` runs it (D18)." % ", ".join(files)
    static = sum(1 for _, w in got if w.startswith("static"))
    names = ", ".join(n.split("/")[-1] for n, _ in got[:show]) + (" and %d more" % (len(got) - show) if len(got) > show else "")
    return ("G1: %s is guarded by %d suite(s) (%d by their trace, %d by their imports): %s. You run none of them (D18): "
            "`kit.py land` runs the ones your change reaches, once, on the merged tree." % (
                ", ".join(files), len(got), len(got) - static, static, names))


def queue(root, data, text):
    """agy: a text PostInvocation injects (its only place for injected steps after a tool)."""
    path = state_path(root, data)
    st = _load(path)
    st["queued"] = "\n\n".join(x for x in (st.get("queued", ""), text) if x)
    _save(path, st)


def _inject(text):
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": text}}]}, ensure_ascii=False))


def _context(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, ensure_ascii=False))


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    data = data if isinstance(data, dict) else {}
    claude = is_claude_payload(data)
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    root = project_dir(data)
    if ev == "SessionStart":
        msg = session_start(data)
        if claude:
            if msg:
                print(msg)
        else:
            _inject(msg) if msg else print("{}")
        return 0
    if ev == "PreToolUse":
        msg = ask_verdict(data, root)
        if not msg:
            msg, _ = decide(data, root)
        if not msg:                                      # FL1: Stage 1 first, then another step's file lease
            try:
                msg = lease_decide(data, root)[0]
            except Exception as e:  # noqa: BLE001 - a lease check that breaks refuses nothing, and says so
                print("file lease not checked: %s" % e, file=sys.stderr)
        if claude:
            if msg:
                print(msg, file=sys.stderr)
                return 2
            jit = "\n\n".join(x for x in (guards_note(data, root), memory_note(data, root)) if x)
            if jit:
                _context(ev, jit)
            return 0
        jit = "" if msg else "\n\n".join(x for x in (guards_note(data, root), memory_note(data, root)) if x)
        if jit:                                      # agy: no injected step at PreToolUse (CL44); PostInvocation says it
            queue(root, data, jit)
        print(json.dumps({"decision": "deny", "reason": msg} if msg else {"decision": "allow"}, ensure_ascii=False))
        return 0
    if ev in ("UserPromptSubmit", "PreInvocation"):
        mark(data, root, "UserPromptSubmit")
        msg = prompt(data, root)
        msg = "\n\n".join(x for x in (msg, prompt_note(data, root, msg)) if x)
        if claude:
            if msg:
                _context(ev, msg)
        else:
            _inject(msg) if msg else print("{}")
        return 0
    if ev == "PostToolUse":
        msg = post_tool(data, root)
        if claude:
            if msg:
                _context(ev, msg)
            return 0
        if msg:                                      # agy: no injected step here; PostInvocation says it
            queue(root, data, msg)
        print("{}")
        return 0
    if ev == "PostInvocation":
        path = state_path(root, data)
        st = _load(path)
        msg = st.pop("queued", "")
        if msg:
            _save(path, st)
            _inject(msg)
        else:
            print("{}")
        return 0
    if not claude:
        print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
