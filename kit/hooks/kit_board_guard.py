#!/usr/bin/env python3
"""Claude Code PostToolUse (ArtifactData, create_session), every session on an Artifact board.

CL91 (the owner's design, 2026-11-29/30): the sync layer is gone; a session writes its own post with the plain
ArtifactData calls, pinned to the version its last read or write reply gave. This hook only records what the replies
say, so no session copies a number by hand:
  - PostToolUse ArtifactData: each read document's version, each write's new version, and a refused write (its
    current version) go to .kit/run/artifact/seen.json (kit_config.seen_record); `kit.py artifact post <id>` reads it
    to pin the next write, or to re-read the one document a refusal names;
  - PostToolUse create_session: a part started from `kit.py launch <post>` (its mark .kit/run/launch/<post>.json): LN1,
    the hook runs the second half itself, `kit.py launch <post> --session-id <id> --recorded` (the local copy and git;
    the part's own turn-1 write carries the post to the board), so a web launch is two tool calls; it names the
    command only when that run failed.
The CL30 Stop check ("NOT ON THE LIVE BOARD YET") and the push reminder after a local write are removed with the layer
they served. Silent on a local board and for the orchestrator's subagents. Never refuses a tool.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import config, project_dir  # noqa: E402
import kit_config as kc  # noqa: E402

PART_PROMPT = re.compile(r"^Your prompt is (?:docs/prompts/([\w.-]+)\.md\b|printed by `python3 -I \.kit/kit\.py resume --role part --post ([\w.-]+)`)")  # CL77: both forms


def artifact_board(data):
    if os.environ.get("KIT_ARTIFACT_URL"):
        return True
    c = config(data)
    k = c.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    return any("claude.ai/" in str(u or "") for u in (c.get("board_url"), k.get("artifact_url"), a.get("url")))


def artifact_steps_here():
    """CL51 / R5: the Artifact steps are Claude Code web's alone (PLATFORM_RULES['artifact_steps'] in scripts/kit.py:
    web True, every other platform False), decided from where this session runs, never from the config. On a computer
    the local board is the board, and nothing here records Artifact versions."""
    if os.environ.get("KIT_ARTIFACT_ON_COMPUTER"):
        return True
    p = str(os.environ.get("KIT_PLATFORM") or "").strip().lower()
    if p:
        return p == "web"
    return (str(os.environ.get("CLAUDE_CODE_REMOTE") or "").lower() in ("1", "true", "yes")
            or bool(os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID")))


def art_dir(root):
    return os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(root, ".kit", "run", "artifact")


def launch_dir(root):
    return os.path.join(root, ".kit", "run", "launch")


def say(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def session_of(resp):
    m = re.search(r"\bsession_[A-Za-z0-9]{4,}\b", json.dumps(resp) if not isinstance(resp, str) else resp)
    return m.group(0) if m else ""


def on_create_session(root, ti, resp):
    m = PART_PROMPT.match(str(ti.get("prompt") or "").strip())
    if not m:
        return
    pid = m.group(1) or m.group(2)
    p = os.path.join(launch_dir(root), pid + ".json")
    try:
        with open(p, encoding="utf-8") as fh:
            mark = json.load(fh)
    except (OSError, ValueError):
        return
    sid = session_of(resp)
    mark.update(called=True, session_id=sid)
    try:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(mark, fh)
    except OSError:
        pass
    done, why = record_launch(root, pid, sid)
    if done:                                     # LN1: the launch's last call was create_session; nothing else to make
        say("PostToolUse", "LAUNCHED %s: %s" % (pid, why))
        return
    say("PostToolUse", "LAUNCH, second half (the hook could not record it: %s): run `python3 -I .kit/kit.py launch %s "
        "--session-id %s` now: the post and its Trains row then carry this session (then `kit.py artifact post %s` "
        "writes it to the Artifact)." % (why, pid, sid or "<the session_id>", pid))


def record_launch(root, pid, sid):
    """LN1: `kit.py launch <pid> --session-id <sid> --recorded`, run here. (True, its line) or (False, why)."""
    if not sid:
        return False, "create_session returned no session id"
    tool = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(tool):
        return False, "no .kit/kit.py"
    try:
        cmd = [sys.executable, "-I", tool, "launch", pid, "--session-id", sid, "--recorded"]
        # signal: the call's own exit decides; the timeout only stops a launch record that hangs (local writes, ~1 s)
        r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)[:160]
    line = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not line:
        return False, ((r.stdout or "") + (r.stderr or "")).strip()[-200:] or "exit %d" % r.returncode
    return True, line[-1][:300]


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if data.get("agent_id") or data.get("agent_type") or "/subagents/" in str(data.get("transcript_path") or ""):
        return 0
    if not artifact_board(data) or not artifact_steps_here():
        return 0
    root = project_dir(data)
    ev = str(data.get("hook_event_name") or "")
    name = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    if ev == "PostToolUse" and name.endswith("create_session"):
        on_create_session(root, ti, data.get("tool_response"))
    elif ev in ("PostToolUse", "PostToolUseFailure") and name == "ArtifactData":
        # CL72: the versions and the batch outcome this reply names, read here so no session copies a number by hand
        resp = data.get("tool_response")
        err = isinstance(resp, dict) and bool(resp.get("is_error") or resp.get("isError"))
        if ev == "PostToolUseFailure":               # BW1: a refused write arrives only here, its text in "error"
            resp, err = data.get("error") if data.get("error") is not None else resp, True
        if kc.board_call(ti):
            try:
                seen = kc.seen_record(art_dir(root), ti, resp, error=err)
            except (OSError, ValueError):
                seen = None
            say = refused_next(ti, seen) if err and seen else ""
            if say and retried(ti, seen):             # LS2: a refused write retried and refused again: its cause, now
                jit = redo_now(root, BOARD_WRITE_CAUSE, data.get("session_id"))
                say = "%s\n%s" % (say, jit) if jit else say
            if say:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": say}}))
    return 0


BOARD_WRITE_CAUSE = "another step: board write refused (a batch or pinned update met another writer)"  # kit.py's redo cause


def retried(ti, seen):
    """LS2: this write is a retry of one already refused (the same document refused twice or more)."""
    key = "%s/%s" % (ti.get("collection"), ti.get("doc_id"))
    return int((((seen or {}).get("refused") or {}).get(key) or {}).get("n") or 0) >= 2


# signal: the call's own exit decides; the timeout only stops a `kit.py redo jit` that hangs (it reads one log file)
def redo_now(root, cause, session=None, timeout=20):
    """LS2: the redo log's line for `cause`, said once a session (`kit.py redo jit`), or "" (none counted, said already,
    no kit here). The kit owns the log and the once; a hook only asks."""
    import subprocess
    kit = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return ""
    a = [sys.executable, "-I", kit, "redo", "jit", "--cause", cause]
    if session:
        a += ["--session", str(session)]
    try:
        r = subprocess.run(a, cwd=root, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def refused_next(ti, seen):
    """BW1: what the session does after a refused board write, said once: its own post goes again at once, pinned to the
    version the refusal named (no re-read); a comment is never sent again (it is there already, or not this session's)."""
    act, coll, did = str(ti.get("action") or ""), str(ti.get("collection") or ""), str(ti.get("doc_id") or "")
    if act not in ("set", "update", "str_replace") or not did:
        return ""
    rec = ((seen or {}).get("refused") or {}).get("%s/%s" % (coll, did)) or {}
    if coll.endswith("/comments"):
        return ("BOARD: the Artifact refused comment %s (it is there already): the kit never sends it again; do not "
                "retry it by hand." % did)
    if not coll.endswith("/posts"):
        return ""
    if int(rec.get("n") or 0) >= 2:
        return ("BOARD: post %s was refused twice; `python3 -I .kit/kit.py artifact post %s --again` re-reads it once "
                "more." % (did, did))
    cur = rec.get("current")
    return ("BOARD: post %s was written by another session (%s): run `python3 -I .kit/kit.py artifact post %s` now: it "
            "sends only your changed fields, %s, with no re-read." % (
                did, "now at version %s" % cur if cur else "its version not named", did,
                "pinned to version %s" % cur if cur else "after one read of that document"))


if __name__ == "__main__":
    sys.exit(main())
