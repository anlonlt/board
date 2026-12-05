#!/usr/bin/env python3
"""IG1: a part cannot write code before its intent is on its post.

PreToolUse on Edit/Write/MultiEdit/NotebookEdit and Bash (agy: edit_file/write_file/run_command). For a part (the
session `kit_task_train.part_post` names a step for: KIT_POST, the launch prompt `--role part --post <id>`, the branch;
a review's CR- post and the orchestrator name none), a write to a file of the project outside .kit/run (the form is
there), docs/prompts and the system's temp dirs is refused until the post carries an `intent` with a goal and cases,
and the refusal names the one command to run: `python3 -I .kit/kit.py intent <post>`.

CL76 only checked the intent at `done` (check_intent: the intent's date against the first code commit), so a part could
write all its code first and be refused at the end: SW3 (2026-12-04) wrote 1,270 lines at 12:56 and its intent at 12:57;
CL16, LS1, QU1 and RA1 were refused the same way. Seen once, the intent is remembered for the session (no board read per
edit). What this hook cannot see: a program the part runs that writes files itself (`python3 gen.py`); done's
check_intent still refuses that at the end.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from kit_config import is_claude_payload, project_dir  # noqa: E402

WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit", "edit_file", "write_file")
BASH_TOOLS = ("Bash", "run_command")
ALWAYS = (".kit/run/", "docs/prompts/")              # the form lives in .kit/run/form/
UNKNOWN = "?"                                       # a write whose target the command does not name (git apply, patch)


def _tool(data):
    tc = data.get("toolCall")
    if isinstance(tc, dict):
        return str(tc.get("name") or ""), (tc.get("args") if isinstance(tc.get("args"), dict) else {})
    ti = data.get("tool_input")
    return str(data.get("tool_name") or ""), (ti if isinstance(ti, dict) else {})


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
_SPLIT = re.compile(r"\|\||&&|[;|\n]")


def _words(seg):
    try:
        return shlex.split(seg, comments=True)
    except ValueError:
        return seg.split()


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
    for m in _REDIRECT.finditer(flat):
        t = m.group(1)
        if t.startswith("&") or t in ("/dev/null", "/dev/stderr", "/dev/stdout"):
            continue
        out.append(t.strip("\"'"))
    for seg in _SPLIT.split(outer):
        w = _words(seg.strip())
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
    return list(dict.fromkeys(t for t in out if t))


# ---------------------------------------------------------------- where a part may write before its intent

def _real(p):
    return os.path.realpath(p)


def free_path(target, root, cwd=None):
    """True for a file a part may write with no intent: .kit/run (the form), docs/prompts, the temp dirs, outside the
    project. UNKNOWN is never free."""
    if target == UNKNOWN:
        return False
    t = os.path.expanduser(target)
    full = _real(t if os.path.isabs(t) else os.path.join(cwd or root, t))
    r = _real(root)
    if full != r and not full.startswith(r + os.sep):
        return True                                  # the scratchpad, /tmp, $HOME: not the project's code
    rel = os.path.relpath(full, r).replace(os.sep, "/")
    return any(rel == a.rstrip("/") or rel.startswith(a) for a in ALWAYS)


# ---------------------------------------------------------------- the part and its intent

def has_intent(post):
    it = post.get("intent") if isinstance(post, dict) else None
    if not isinstance(it, dict):
        return False
    cases = [c for c in (it.get("cases") or []) if isinstance(c, dict) and c.get("id")]
    return bool(str(it.get("goal") or "").strip()) and bool(cases)


def read_post(root, pid):
    """The post from the board (board_cli.py get), or None when the board cannot be read."""
    cli = os.path.join(root, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return None
    try:
        # measured: 2026-12-05, 10 reads of this step's post from the local board took 0.07 to 0.09 s (board_cli get, this
        # session); 12 s stays inside the hook's 25 s in the table with room for a board that answers slowly
        r = subprocess.run([sys.executable, "-I", cli, "get", "posts", pid], capture_output=True, text=True,
                           timeout=12, cwd=root)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        d = json.loads(r.stdout)
        return (d.get("data") if isinstance(d.get("data"), dict) else d) if isinstance(d, dict) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _sid(data):
    return re.sub(r"[^\w.-]", "_", str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id")
                                       or os.environ.get("CLAUDE_CODE_SESSION_ID") or "session"))


def _state_path(root, data):
    return os.path.join(root, ".kit", "run", "intent-gate", _sid(data) + ".json")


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


def part_of(data, st):
    """The post of the step this session is a part of, or "" (the orchestrator, a review, a plain session)."""
    role = str(os.environ.get("KIT_ROLE") or "").strip().lower()
    if role in ("orchestrator", "review", "clerk", "owner"):
        if not os.environ.get("KIT_POST"):
            return ""
    try:
        import kit_task_train
        pid = kit_task_train.part_post(data, st.setdefault("tt", {})) or ""
    except Exception:  # noqa: BLE001 - no part known: nothing to gate
        return ""
    return "" if pid.lower().startswith("cr-") else pid


def refusal(pid, targets):
    return ("NOT YET: %s is code, and step %s has no intent on its post. A part writes its intent before any code (IG1; "
            "CL76 refused it only at done, after the code: SW3, RA1). Fill `## intent` in .kit/run/form/%s.md (his goal "
            "in his words, the cases, `real:`, `- found:` and `- rule:` lines), then run:\n\n"
            "    python3 -I .kit/kit.py intent %s\n\n"
            "The form, .kit/run and docs/prompts stay writable meanwhile." % (", ".join(targets[:3]), pid, pid, pid))


def decide(data, root=None, read=read_post):
    """(refusal text or "", why): the gate's verdict on one PreToolUse call."""
    if not isinstance(data, dict):
        return "", "no payload"
    root = root or project_dir(data)
    name, args = _tool(data)
    if name in WRITE_TOOLS:
        targets = edit_targets(args)
    elif name in BASH_TOOLS:
        targets = bash_targets(args.get("command") or args.get("CommandLine") or "")
    else:
        return "", "not a write"
    cwd = str(data.get("cwd") or root)
    code = [t for t in targets if not free_path(t, root, cwd)]
    if not code:
        return "", "no code written"
    path = _state_path(root, data)
    st = _load(path)
    pid = part_of(data, st)
    if not pid:
        _save(path, st)
        return "", "not a part"
    if st.get("intent_ok") == pid:
        return "", "intent seen"
    post = read(root, pid)
    if post is None:
        _save(path, st)
        return "", "board unreadable"            # the board down never stops a part; done's check_intent still judges
    if has_intent(post):
        st["intent_ok"] = pid
        _save(path, st)
        return "", "intent on the post"
    _save(path, st)
    return refusal(pid, code), "no intent"


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    msg, _ = decide(data)
    claude = is_claude_payload(data)
    if not msg:
        if not claude:
            print(json.dumps({"decision": "allow"}))
        return 0
    if claude:
        print(msg, file=sys.stderr)
        return 2
    print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
