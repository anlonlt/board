#!/usr/bin/env python3
"""ST1: a part's stages, enforced by hook (arms A and B of the LS4 question). Claude Code (CLI and web).

The owner, 2026-12-05 03:05, under q-ls4-how-should-a-stage-be-enforced-so-no: "Have all three been tested on a new
session, to compare token cost, and actual following of steps ?" This hook is arms A and B, built so they can be: it
does nothing unless `.kit/config.json` names `kit.stage_mode` "A" or "B" (scripts/part_stages.py STAGE_MODES).

  - PostToolUse (A and B): after a call, the stage the session has reached is read from the proofs the kit already
    writes (part_stages.stage_now); each stage from S2 up that is reached and not yet served is injected once, as
    additionalContext: that stage's sections of the part's whole resume (saved by `kit.py resume` under these arms,
    which prints S0 and S1 only).
  - PreToolUse (A only): a command of a later stage (part_stages.COMMAND_STAGE: intent before the train and map, an
    edit of a project file or a commit before the intent, done before a commit, end_session or the Done message before
    done said OK) is refused, naming the missing proof, with the current stage's guidance. The part's own files under
    .kit/run/ (its form) are never gated; reading, tests and board calls never are.
Parts only: an orchestrator session is never gated nor served.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import is_claude_payload, project_dir  # noqa: E402

GATED_TOOLS = ("Edit", "Write", "MultiEdit")
POST_ID = re.compile(r"kit\.py\b[^\n;&|]*\bresume\b[^\n;&|]*--post(?:\s+|=)([\w.-]+)")


def _stages(root):
    for d in (os.path.join(root, "scripts"), os.path.join(root, ".kit")):
        if os.path.isfile(os.path.join(d, "part_stages.py")):
            sys.path.insert(0, d)
            import part_stages  # noqa: E402
            return part_stages
    return None


def _post_id(root, cmd):
    sd = os.path.join(root, ".kit", "run", "stage")
    m = POST_ID.search(cmd or "")
    if m:
        try:
            os.makedirs(sd, exist_ok=True)
            with open(os.path.join(sd, "post"), "w", encoding="utf-8") as fh:
                fh.write(m.group(1))
        except OSError:
            pass
        return m.group(1)
    try:
        with open(os.path.join(sd, "post"), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _post(root, pid):
    if not pid:
        return {}
    for cli in (os.path.join(root, ".kit", "board_cli.py"), os.path.join(root, "kit", "board", "board_cli.py")):
        if os.path.isfile(cli):
            try:
                r = subprocess.run([sys.executable, "-I", cli, "get", "posts", pid], capture_output=True, text=True,
                                   timeout=10, cwd=root)
                d = json.loads(r.stdout or "{}").get("data") or {}
                return dict(d, id=pid) if isinstance(d, dict) else {"id": pid}
            except (OSError, ValueError, subprocess.SubprocessError):
                return {"id": pid}
    return {"id": pid}


def _whole(root, pid):
    try:
        with open(os.path.join(root, ".kit", "run", "stage", pid + ".resume.txt"), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def _is_orchestrator(data):
    try:
        import kit_orchestrator_guard
        return kit_orchestrator_guard.is_orchestrator(data)
    except Exception:  # noqa: BLE001 - the guard module missing never gates a part
        return False


def command_of(data, root):
    """The string COMMAND_STAGE is matched against: the Bash command, or `Edit <path>` for an edit of a project file
    (None for the part's own files under .kit/run/ and for files outside the checkout)."""
    name = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    if name in GATED_TOOLS:
        path = os.path.realpath(str(ti.get("file_path") or ""))
        rr = os.path.realpath(root)
        if not path.startswith(rr + os.sep) or path.startswith(os.path.join(rr, ".kit", "run") + os.sep):
            return None
        return "%s %s" % (name, os.path.relpath(path, rr))
    if name == "Bash":
        return str(ti.get("command") or "")
    if name.endswith("send_message") or name == "SendMessage":
        return "send_message " + json.dumps(ti, ensure_ascii=False)
    return None


def serve(root, ps, pid, post):
    """The texts of the stages reached and not served yet (each once), and marks them served."""
    whole = _whole(root, pid)
    if not whole:
        return ""
    now = ps.stage_now(root, post)
    sd = os.path.join(root, ".kit", "run", "stage")
    out = []
    for sid in ps.STAGE_IDS[2:ps.STAGE_IDS.index(now) + 1]:
        mark = os.path.join(sd, "served-" + sid)
        if os.path.exists(mark):
            continue
        out.append(ps.stage_text(sid, whole))
        try:
            with open(mark, "w", encoding="utf-8") as fh:
                fh.write(now + "\n")
        except OSError:
            pass
    return "\n\n".join(out)


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not is_claude_payload(data):
        return 0
    root = project_dir(data)
    ps = _stages(root)
    if ps is None:
        return 0
    mode = ps.stage_mode(root)
    if mode not in ps.SERVED_BY_HOOK or _is_orchestrator(data):
        return 0
    ev = str(data.get("hook_event_name") or "")
    cmd = command_of(data, root)
    pid = _post_id(root, cmd or "")
    if not pid:
        return 0
    post = _post(root, pid)
    if ev == "PostToolUse":
        text = serve(root, ps, pid, post)
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}},
                             ensure_ascii=False))
        return 0
    if ev == "PreToolUse" and mode == "A" and cmd:
        now = ps.stage_now(root, post)
        why = ps.gate(now, cmd)
        if why:
            whole = _whole(root, pid)
            here = ps.stage_text(now, whole) if whole and now not in ("S0", "S1") else ""
            print("NOT RUN: %s. You are at stage %s: finish it first.%s" % (why, now, ("\n\n" + here) if here else ""),
                  file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
