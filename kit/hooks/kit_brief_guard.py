#!/usr/bin/env python3
"""The orchestrator answers the owner only from a fresh read of the board, `kit.py resume` (CL28). Claude Code (CLI and web) and agy.

The owner, 2026-11-23, after orchestrator 51 told the owner A3 waited on their choice (a speaker memory line unchanged since
11-16, A3 held since then) and missed two open decision posts: "Isn't there a hook, or a memory, or something that's
supposed to keep you up to date on stuff, no matter who or where you are as an orchestrator? What does the kit make
you check before answering?" This hook is that check:

  - PreToolUse, for the orchestrator only: a reply to the owner (ArtifactData set/update/batch of a comment with
    `reply_to` in comments or repos/<id>/comments; `board_cli.py reply`, or any board_cli write naming `reply_to`
    (CL30), in Bash / run_command; agy's MCP `board_reply` checks the same stamp, .kit/mcp_stdio.py) is refused unless
    `kit.py resume` ran in this session in the last `kit.brief.max_age_min` minutes (15); the refusal names the command.
  - PostToolUse on Bash / run_command: a `kit.py resume` that ran stamps the session (.kit/run/brief/<session>).
    That includes a second resume of the session, which prints only what changed since its last one (M5): the delta
    is read against what this session already read, so it is as fresh as the whole one (`--full`).
  - PreToolUse on Bash / run_command, every role: a `kit.py resume` cut by a pipe (head, tail, grep...) or redirected
    away is refused only where the whole brief matters (RG2, the owner 2026-12-04: "it was only for truncated resumes
    at the start of an orchestrator session or a hand-over, and it keeps getting in the way"): the session's first
    resume (no stamp yet; a payload with no session id cannot tell, so it is always refused there) and its first
    `resume --role orchestrator` (a takeover: stamp `<session>.orchestrator` not there yet). Later resumes may be piped.
  - RG2, the owner 2026-12-04: "make the 15 minute rule ... actually useful": the clock is gone. A reply is refused only
    when the board changed since this session's last resume: the hook runs that resume's delta itself (`kit.py resume
    --role orchestrator --session <id>`, which saves what it read) and a refusal prints the delta, so the next try goes
    through with no rerun. Nothing new: the reply goes. Never resumed: refused, as before. The delta cannot be read (a
    timeout, no kit.py): the old clock rule decides (`kit.brief.max_age_min`).
  - UserPromptSubmit, the orchestrator, a turn the owner typed: the same delta is put in the turn's context (nothing
    when nothing changed), so a chat answer is made from a fresh board without a refusal.
Everyone else (parts, the clerk, the owner's own sessions) is never refused a reply. Exit 2 with the reason on stderr (Claude
Code), {"decision": "deny"} (agy).
"""
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import config, is_claude_payload, project_dir  # noqa: E402

COMMENTS = re.compile(r"^(repos/[^/]+/)?comments$")
REPLY_CMD = re.compile(r"board_cli\.py\b[^\n;&|]*\breply\b")
# CL30: a reply written by any board_cli write (set / update / str-replace / batch of a comment naming reply_to)
REPLY_WRITE = re.compile(r"board_cli\.py\b[^\n;&|]*\b(?:set|update|str-replace|batch)\b[^\n;&|]*reply[_-]to")
BRIEF_CMD = re.compile(r"\bkit\.py\b[^\n;&|]*\bresume\b")
# The owner, 2026-12-04: orchestrator 4 piped `kit.py resume` into `tail` and lost its first half (the steps to continue).
# A resume cut by a pipe (head, tail, grep, sed, awk, cut) or redirected away is refused where the whole brief matters:
# the session's first resume and a takeover's first `--role orchestrator` one (RG2: `cut_resume_refused`).
CUT_RESUME = re.compile(r"\bkit\.py(?:\s+--?\S+)*\s+resume\b(?:[^\n;&|]|[12]?>&[12])*(?:\|\s*(?:head|tail|grep|egrep|sed|awk|cut|less|more)\b|>\s*/dev/null)")
ORCH_RESUME = re.compile(r"\bkit\.py\b[^\n;&|]*\bresume\b[^\n;&|]*--role(?:\s+|=)orchestrator\b")
ORCH_SUFFIX = ".orchestrator"
# measured: 2026-12-04, the board changes inside 92 of 100 fifteen-minute stretches while people work (1093
# timestamps; measure_limits.py board_gaps): a brief older than 15 minutes has most likely missed a change
DEFAULT_MAX_AGE_MIN = 15
# signal: the call's own exit decides; the timeout only stops a delta resume that hangs, under the hook's own 20 s
DELTA_TIMEOUT_S = 18
NOTHING_NEW = "Resume: nothing new since"
CHANGED = "# Resume: what changed since"
WAY = "python3 -I .kit/kit.py resume"


def sid_of(data):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(data.get("session_id") or data.get("conversationId")
                                             or data.get("conversation_id") or ""))


def stamp_dir(data):
    return os.path.join(project_dir(data), ".kit", "run", "brief")


def max_age_min(data):
    try:
        return float(((config(data).get("kit") or {}).get("brief") or {}).get("max_age_min", DEFAULT_MAX_AGE_MIN))
    except (TypeError, ValueError):
        return DEFAULT_MAX_AGE_MIN


def brief_age_min(data):
    """Minutes since this session's last `kit.py resume` (its stamp), None if never."""
    sid = sid_of(data)
    path = os.path.join(stamp_dir(data), sid or "last")
    try:
        return (datetime.now(timezone.utc).timestamp() - os.path.getmtime(path)) / 60.0
    except OSError:
        return None


def _stamped(data, suffix=""):
    sid = sid_of(data)
    return bool(sid) and os.path.isfile(os.path.join(stamp_dir(data), sid + suffix))


def cut_resume_refused(data, cmd):
    """RG2: a cut resume is refused only for the session's first resume (no stamp, or no session id to tell) and for
    the first `resume --role orchestrator` of the session (a takeover); a later one may be piped."""
    if not CUT_RESUME.search(cmd):
        return False
    if not _stamped(data):
        return True
    return bool(ORCH_RESUME.search(cmd)) and not _stamped(data, ORCH_SUFFIX)


def kit_py(data):
    root = project_dir(data)
    for rel in ((".kit", "kit.py"), ("scripts", "kit.py")):
        p = os.path.join(root, *rel)
        if os.path.isfile(p):
            return p
    return ""


def board_delta(data):
    """RG2: ("same", "") nothing changed since this session's last resume; ("changed", text) the delta, now read (its
    snapshot saved, so the session has seen it); ("unread", "") the session never resumed as orchestrator; (None, why)
    the delta could not be read."""
    sid, kp = sid_of(data), kit_py(data)
    if not sid or not kp:
        return None, "no session id" if not sid else "no kit.py"
    import subprocess
    env = dict(os.environ, KIT_ROLE="orchestrator")
    try:
        r = subprocess.run([sys.executable, "-I", kp, "resume", "--role", "orchestrator", "--session", sid],
                           capture_output=True, text=True, timeout=DELTA_TIMEOUT_S, cwd=project_dir(data), env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return None, type(e).__name__
    out = r.stdout or ""
    if r.returncode != 0:
        return None, "resume exit %d" % r.returncode
    if out.lstrip().startswith(NOTHING_NEW):
        return "same", ""
    if out.lstrip().startswith(CHANGED):
        return "changed", out.strip()
    return "unread", ""


def stamp(data):
    try:
        os.makedirs(stamp_dir(data), exist_ok=True)
        with open(os.path.join(stamp_dir(data), sid_of(data) or "last"), "w", encoding="utf-8") as fh:
            fh.write(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "\n")
    except OSError:
        pass


def is_orchestrator(data):
    """M12: the guard's test, `session_role` (a takeover mid-session counts; KIT_ROLE only when nothing says)."""
    try:
        import guard as kit_orchestrator_guard
        return kit_orchestrator_guard.is_orchestrator(data)
    except Exception:  # noqa: BLE001 - the guard module missing or failing never blocks a reply
        return False


def _file_json(path, root):
    try:
        p = path if os.path.isabs(path) else os.path.join(root, path)
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_has_reply(w, root):
    if not COMMENTS.match(str(w.get("collection") or "")):
        return False
    if str(w.get("op") or w.get("action") or "") not in ("set", "update"):
        return False
    d = w.get("data") if isinstance(w.get("data"), dict) else _file_json(str(w.get("file_path") or ""), root)
    return bool(d.get("reply_to")) and str(d.get("from") or "") not in ("owner", "viewer")


def is_reply(data):
    """What the call is: a reply to the owner's comment, or not."""
    tc = data.get("toolCall") or {}
    tname = str(tc.get("name") or data.get("tool_name") or "")
    ti = data.get("tool_input") or tc.get("args") or {}
    root = project_dir(data)
    if tname.endswith("ArtifactData"):
        act = str(ti.get("action") or "")
        if act == "batch":
            return any(_write_has_reply(w, root) for w in (ti.get("writes") or []) if isinstance(w, dict))
        return _write_has_reply(dict(ti, op=act), root)
    cmd = str(ti.get("CommandLine") or ti.get("command") or "")
    return bool(REPLY_CMD.search(cmd) or REPLY_WRITE.search(cmd))


def refuse(claude, msg):
    if claude:
        print(msg, file=sys.stderr)
        return 2
    print(json.dumps({"decision": "deny", "reason": msg}, ensure_ascii=False))
    return 0


def allow(claude):
    if not claude:
        print(json.dumps({"decision": "allow"}))
    return 0


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    claude = is_claude_payload(data)
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    tc = data.get("toolCall") or {}
    ti = data.get("tool_input") or tc.get("args") or {}
    if ev in ("PostToolUse", "PostInvocation"):
        cmd = str(ti.get("CommandLine") or ti.get("command") or "")
        resp = data.get("tool_response") or {}
        failed = isinstance(resp, dict) and (resp.get("interrupted") or resp.get("exit_code") not in (None, 0))
        if BRIEF_CMD.search(cmd) and not failed:
            # with no session id in the payload (an agy hook may send none), the stamp is `last`, the one the check
            # below reads for such a payload: so a resume there unlocks the reply (CL28, O52's review)
            try:
                os.makedirs(stamp_dir(data), exist_ok=True)
                now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "\n"
                with open(os.path.join(stamp_dir(data), sid_of(data) or "last"), "w", encoding="utf-8") as fh:
                    fh.write(now)
                # RG2: a whole `--role orchestrator` resume marks the takeover read, so later ones may be piped
                if sid_of(data) and ORCH_RESUME.search(cmd) and not CUT_RESUME.search(cmd):
                    with open(os.path.join(stamp_dir(data), sid_of(data) + ORCH_SUFFIX), "w", encoding="utf-8") as fh:
                        fh.write(now)
            except OSError:
                pass
        if not claude:
            print("{}")
        return 0
    if ev == "UserPromptSubmit":
        return prompt_context(data)
    if ev and ev != "PreToolUse":
        return allow(claude)
    cmd = str(ti.get("CommandLine") or ti.get("command") or "")
    if cut_resume_refused(data, cmd):
        return refuse(claude, (
            "NOT RUN: the session's first `kit.py resume` (and a takeover's first `--role orchestrator` one) is read "
            "whole, never cut by head, tail, grep or a redirect (the owner, 2026-12-04: a resume piped into tail lost the "
            "steps to continue). Run it alone: `%s` (add `--role <role>`); later resumes may be piped." % WAY))
    if not is_reply(data) or not is_orchestrator(data):
        return allow(claude)
    age, cap = brief_age_min(data), max_age_min(data)
    if age is not None:
        kind, text = board_delta(data)
        if kind == "same":
            return allow(claude)
        if kind == "changed":
            stamp(data)
            return refuse(claude, (
                "NOT SENT: the board changed since your last resume (the kit's guard, RG2). Here is what changed; it is "
                "now read, so send the reply again, changed if this changes it:\n\n%s" % text[:6000]))
        if kind is None and age <= cap:
            return allow(claude)                    # the delta could not be read: the clock decides
    return refuse(claude, (
        "NOT SENT: you answer the owner only from a fresh read of the board (the kit's guard, CL28). Last read in this "
        "session: %s. Run `%s` first: every train's open steps from their posts, questions included, and the owner's "
        "unanswered comments. Then answer from it, and send this reply again."
        % ("never" if age is None else "%d min ago (more than %d)" % (age, cap), WAY)))


def prompt_context(data):
    """RG2: on a turn the owner typed, the orchestrator gets what changed on the board since its last resume."""
    if not is_claude_payload(data) or not is_orchestrator(data) or brief_age_min(data) is None:
        return 0
    try:
        import kit_say_it_once
        if kit_say_it_once.not_typed(str(data.get("prompt") or "")):
            return 0
    except Exception:  # noqa: BLE001 - without the detector, every prompt counts
        pass
    kind, text = board_delta(data)
    if kind == "changed":
        stamp(data)
        print("BOARD since your last resume (read for you, RG2; answer from it):\n%s" % text[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
