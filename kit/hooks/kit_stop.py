#!/usr/bin/env python3
"""agy Stop: blocks a stop ONCE per turn while work is uncommitted; committed work it pushes itself (CL89), and blocks,
naming git's reason, only when that push fails.

Returns agy's Stop JSON contract: {"decision": "continue", "reason": "..."} or {"decision": "allow"}.
Tracks the last blocked turn per conversationId in a temp marker file so the second stop passes.
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import in_setup, is_claude_payload, memory_dir, project_dir  # noqa: E402


def git(root, *a):
    r = subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=15)
    return r.returncode, r.stdout.strip()


def turn_key(data):
    tp = str(data.get("transcriptPath") or data.get("transcript_path") or "")
    last_user = ""
    if tp and os.path.isfile(tp):
        try:
            with open(tp, encoding="utf-8") as fh:
                for n, line in enumerate(fh):
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get("type") == "USER_INPUT":
                        last_user = str(e.get("step_index", n))
                    elif e.get("type") == "user" and not e.get("isMeta"):
                        last_user = str(e.get("uuid") or n)
        except OSError:
            pass
    return last_user or str(data.get("lastUserInput") or data.get("prompt") or "")[:80] or "0"


def push(root):
    """CL89 (the owner, 2026-11-30: "everything should always be pushed"): the stop hook pushes the branch's commits
    itself, never forced, never asking. -> (what was pushed, '') or (False, why it could not: git's own words)."""
    if os.environ.get("KIT_STOP_PUSH") == "0":
        return False, ""
    rc, br = git(root, "symbolic-ref", "--short", "-q", "HEAD")
    if rc or not br:
        return False, "HEAD is detached (no branch to push): check out a branch, then push"
    rc, remotes = git(root, "remote")
    if rc or "origin" not in remotes.split():
        return False, "this clone has no remote origin"
    last = ""
    for _ in range(2):                                   # one retry: a network blip is not a reason to stop unpushed
        try:
            r = subprocess.run(["git", "-C", root, "push", "-q", "-u", "origin", "HEAD:refs/heads/" + br],
                               capture_output=True, text=True, timeout=90)
        except (OSError, subprocess.SubprocessError) as e:
            last = str(e)
            continue
        if r.returncode == 0:
            redo_push(root, 0, "")
            return "branch %s to origin" % br, ""
        last = " ".join((r.stderr or r.stdout or "").strip().split())[-300:] or "git push failed"
        if "rejected" in last or "pre-push" in last:
            break                                        # a refusal, not the network: retrying changes nothing
    redo_push(root, 1, last)
    return False, last


def redo_push(root, code, why):
    """RF1: the redo log hears the push's real result (`landing.py redo-push`): refused, remembered; passed after a
    refusal, one row. Best effort, never changes the hook's verdict."""
    lp = os.path.join(root, ".kit", "landing.py")
    if not os.path.isfile(lp):
        return
    try:
        subprocess.run([sys.executable, "-I", lp, "redo-push", str(code)] + ([why] if why else []), cwd=root,
                       # signal: the call's own exit decides; the timeout only stops a `landing.py redo-push` that hangs
                       capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def hook_written(root, data, dirty):
    """NL1 (the owner, 2026-12-02: the ledger loop): the lines hooks write to the memory (the ledger, the redo log) go
    in with the session's own commit, or nowhere: alone, they never make a stop demand a commit. -> the other lines."""
    try:
        mem = os.path.relpath(os.path.abspath(memory_dir(data)), os.path.abspath(root)).replace(os.sep, "/").rstrip("/")
    except (OSError, ValueError, TypeError):
        mem = ".board/memory"
    own = (mem + "/ledger.md", mem + "/redo/", mem + "/archive/ledger.md", mem + "/routing.jsonl")   # SW3: the sweep's closes move rows there; EM3: the clustering
    out = []
    for line in dirty.splitlines():
        path = line.strip().split(None, 1)[-1].strip('"').split(" -> ")[-1]   # git() strips the first line's lead space
        if path in (own[0], own[2], own[3]) or path.startswith(own[1]):
            continue
        out.append(line)
    return "\n".join(out)


def _allow(claude, note=""):
    if not claude:
        print(json.dumps({"decision": "allow"}))
    elif note:
        print(json.dumps({"systemMessage": note}))
    return 0


def memory_sweep(root, data):
    """SW3 (the owner, 2026-12-04: "Memory that names something a part already fixed is noise that steers sessions
    wrong."): at each stop, with no model call and no test run, the ledger's rows fixed in code go to the archive with
    their commit, and what names a gone file, function, command or config key is flagged. -> only what changed since
    the last stop ('' when nothing did). Never fails the stop."""
    if os.environ.get("KIT_MEMORY_SWEEP") == "0":
        return ""
    try:
        led = None
        for d in (os.path.join(root, ".kit"), os.path.join(root, "kit")):
            if os.path.isfile(os.path.join(d, "ledger.py")):
                import importlib.util
                spec = importlib.util.spec_from_file_location("kit_ledger_sweep", os.path.join(d, "ledger.py"))
                led = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(led)
                break
        md = memory_dir(data)
        if led is None or not hasattr(led, "sweep") or not os.path.isdir(md):
            return ""
        lines = led.sweep_report(root, led.sweep(md, root, close=True))
    except Exception as e:                       # a broken sweep is said, never hidden, and never blocks the stop
        return "Memory sweep could not run: %s" % e
    if not lines:
        return ""
    more = len(lines) - 8
    return "Memory sweep (SW3, `kit.py lessons check` for all of it):\n" + "\n".join(lines[:8]) + (
        "\n... %d more" % more if more > 0 else "")


def memory_cluster(root, data):
    """EM3 layer 1: at each stop, with no model call, the ledger's new entries are filed under their themes and counted
    for the routing (`ledger.cluster`, its log in the memory's routing.jsonl, which rides with the session's own
    commit). Silent; a broken clustering is said in one line, never blocks the stop."""
    if os.environ.get("KIT_MEMORY_CLUSTER") == "0":
        return ""
    try:
        led = None
        for d in (os.path.join(root, ".kit"), os.path.join(root, "kit")):
            if os.path.isfile(os.path.join(d, "ledger.py")):
                import importlib.util
                spec = importlib.util.spec_from_file_location("kit_ledger_cluster", os.path.join(d, "ledger.py"))
                led = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(led)
                break
        md = memory_dir(data)
        if led is None or not hasattr(led, "cluster") or not os.path.isfile(os.path.join(md, "ledger.md")):
            return ""
        led.cluster(md)
    except Exception as e:                       # said, never hidden, and never blocks the stop
        return "Memory clustering could not run: %s" % e
    return ""


def _breach_mod(root):
    for d in (os.path.join(root, ".kit"), os.path.join(root, "kit")):
        if os.path.isfile(os.path.join(d, "breach.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            import breach  # noqa: E402
            return breach
    return None


# measured: 2026-12-05, `kit.py breach scan --write --hold` on BT1's whole transcript (315 events, 130 min) runs in 1.1 s
# here, board read included; the limit only stops a scan that hangs, a turn's end never waits longer
BREACH_TIMEOUT_S = 60


def breach_scan(root, data):
    """BL1 (the owner, 2026-12-05: "Are all part problems and ignorance of rules or outright disobeying being logged?"):
    at each turn's end the session's own transcript is read for breaches (`kit.py breach scan --write --hold`): each new
    one is a redo row, fault its own, and a part's stops it (R19) until the orchestrator decides. -> the lines to say,
    '' when none. Never fails the stop."""
    if os.environ.get("KIT_BREACH") == "0":
        return ""
    tp = str(data.get("transcriptPath") or data.get("transcript_path") or "")
    sid = str(data.get("session_id") or data.get("conversationId") or "")
    script = next((p for p in (os.path.join(root, ".kit", "kit.py"), os.path.join(root, "scripts", "kit.py"))
                   if os.path.isfile(p)), "")
    if not (tp and os.path.isfile(tp) and sid and script):
        return ""
    try:
        b = _breach_mod(root)
        role, post = b.who(data) if b else ("session", "")
        cmd = [sys.executable, "-I", script, "breach", "scan"] + ([post] if post else []) + [
            "--transcript", tp, "--session", sid, "--role", role if role in ("part", "orchestrator", "review", "clerk")
            else "session", "--write", "--hold"]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=root, timeout=BREACH_TIMEOUT_S)
        return "\n".join(ln for ln in (r.stdout or "").splitlines() if ln.startswith(("BREACH", "STOPPED")))[:1500]
    except Exception as e:  # noqa: BLE001 - said, never hidden, and never blocks the stop
        return "Breach scan could not run: %s" % e


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    claude = is_claude_payload(data)
    if data.get("stop_hook_active"):
        return _allow(claude)
    term = str(data.get("terminationReason") or "NO_TOOL_CALL")
    if term not in ("", "NO_TOOL_CALL") or in_setup(data):
        return _allow(claude)
    root = project_dir(data)
    note = memory_sweep(root, data)
    mc = memory_cluster(root, data)
    note = (note + "\n" + mc).strip() if mc else note
    bn = breach_scan(root, data)
    note = (note + "\n" + bn).strip() if bn else note
    try:
        rc, _ = git(root, "rev-parse", "--is-inside-work-tree")
        if rc:
            return _allow(claude, note)
        _, dirty = git(root, "status", "--porcelain", "--untracked-files=no")
        rc, ahead = git(root, "rev-list", "--count", "@{u}..HEAD")
        no_upstream_unpushed = ""
        if rc != 0:
            rrc, remotes = git(root, "remote")
            if rrc == 0 and remotes:
                urc, ucount = git(root, "rev-list", "--count", "HEAD", "--not", "--remotes")
                if urc == 0 and ucount not in ("", "0"):
                    no_upstream_unpushed = ucount
    except (OSError, subprocess.SubprocessError):
        return _allow(claude, note)
    why = []
    unpushed = (rc == 0 and ahead not in ("", "0")) or bool(no_upstream_unpushed)
    pushed, failed = (push(root) if unpushed else (False, ""))
    dirty = hook_written(root, data, dirty)
    if dirty:
        why.append("%d tracked files changed and not committed" % len(dirty.splitlines()))
    if failed:
        why.append("the stop hook could not push your commits: %s" % failed)
    elif unpushed and not pushed:
        if rc == 0 and ahead not in ("", "0"):
            why.append("%s commits not pushed" % ahead)
        else:
            why.append("%s commits on branch with no upstream (not pushed)" % no_upstream_unpushed)
    if not why:
        if pushed and claude:
            print(json.dumps({"systemMessage": "Pushed by the stop hook: %s" % pushed + ("\n" + note if note else "")}))
            return 0
        return _allow(claude, note)
    reason = ("Before stopping: %s. Commit by name, then `python3 -I .kit/end_session.py` (it pushes, and merges onto the "
              "trunk when the owner allowed it); never ask the owner whether to push (CL89: everything is always pushed)."
              % "; ".join(why)) + ("\n" + note if note else "")
    if claude and "conversationId" not in data and "session_id" not in data:
        print(reason, file=sys.stderr)
        return 2
    cid = str(data.get("conversationId") or data.get("session_id") or "x")
    key = turn_key(data)
    mark = os.path.join(tempfile.gettempdir(), "kit-stop-%s" % cid)
    try:
        seen = open(mark, encoding="utf-8").read()
    except OSError:
        seen = ""
    if seen == key:
        return _allow(claude, note)
    try:
        open(mark, "w", encoding="utf-8").write(key)
    except OSError:
        pass
    if claude:
        print(reason, file=sys.stderr)
        return 2
    print(json.dumps({"decision": "continue", "reason": reason}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
