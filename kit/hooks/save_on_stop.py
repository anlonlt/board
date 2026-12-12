#!/usr/bin/env python3
"""Stop / PreCompact / SessionEnd (P2.3): the only hook that writes git. One process, in this order on Stop:

  1. the usage row (`usage.py hook`, no model call);
  2. on the web (CLAUDE_CODE_REMOTE, KIT_REMOTE, AGY_REMOTE): the board saved back into git (`web_takeover.py save`);
  3. the work in progress (`landing.py save`, run here and never in the background, so it cannot race the agent's own
     commits): on a step branch, after the secret and conflict-marker checks, a checkpoint commit pushed to the step's
     branch; anywhere else the crash backup on refs/wip/<branch>, pushed to wip/<branch> (CL55);
  4. the branch's own commits pushed (two tries, never forced; CL89), and a stop refused ONCE a turn while tracked
     files are changed and not committed (R6: everything is pushed, always);
  5. the orchestrator's local-leader lease (CL82: `kit.py leader turn`);
  6. the orchestrator's start-now gate (CL62, ledger F33: `kit.py queue --gate`), refused once a turn;
  6b. a closing message that asks the owner whether to push (R6, CL89), or, under full_auto, to choose what the session
     decides (R17), refused once a turn (was kit_say_it_once's Stop, P2.2);
  7. at the context limit (orchestrator 380k, clerk 80k) the stop blocked ONCE with the hand-over steps.
PreCompact: the snapshot into <memory_dir>/before-compaction.md. SessionEnd: the usage row.

Until P4.1 the memory's sweep and clustering run here too (SW3, EM3), as kit_stop ran them.
Replaces kit_wip, kit_stop, kit_web_save, kit_queue_stop, kit_usage and kit_pre_compact.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

# P2.3 accept: the agent commits while this runs. `git status` refreshes the index under index.lock unless optional
# locks are off; off here, and for every git this hook starts (landing.py, kit.py), so the agent's commit never meets it.
os.environ["GIT_OPTIONAL_LOCKS"] = "0"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sessions import config, in_setup, is_claude_payload, memory_dir, project_dir  # noqa: E402
from sessions import (detect_role, git, inspect_claude_transcript, inspect_transcript,  # noqa: E402
                      orchestrator_session_id, session_role)


# ---------------------------------------------------------------- 1, 2, 3: usage, web save, work in progress

def usage_row(root, raw):
    """CL37: this session's usage row (.kit/usage.py hook): tokens, cost, tools, board bytes; never blocks."""
    script = os.path.join(root, ".kit", "usage.py")
    if os.path.isfile(script):
        try:
            subprocess.run([sys.executable, "-I", script, "--root", root, "hook"], input=raw, text=True,
                           capture_output=True, timeout=90, cwd=root)
        except (OSError, subprocess.SubprocessError):
            pass


def is_remote():
    return any(str(os.environ.get(v) or "").lower() in ("1", "true", "yes")
               for v in ("CLAUDE_CODE_REMOTE", "KIT_REMOTE", "AGY_REMOTE"))


def web_save(root):
    """A remote session that ends or is recycled loses nothing of the board (`.kit/web_takeover.py save`)."""
    script = os.path.join(root, ".kit", "web_takeover.py")
    if is_remote() and os.path.isfile(script):
        try:
            subprocess.run([sys.executable, "-I", script, "save"], capture_output=True, text=True, timeout=120, cwd=root)
        except (OSError, subprocess.SubprocessError):
            pass


def wip_refused(root):
    """The last save's refusal, once (landing.py writes .kit/run/wip-status.json): '' when there is none to tell."""
    path = os.path.join(root, ".kit", "run", "wip-status.json")
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
        if st.get("told") or not st.get("rc"):
            return ""
        st["told"] = True
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        return "Work in progress NOT on GitHub: " + str(st.get("text") or "the last save failed")
    except (OSError, ValueError, AttributeError):
        return ""


def save_wip(root):
    """CL55: `landing.py save` (it decides: a step branch's checkpoint, or the refs/wip crash backup), here, waited for.
    KIT_WIP=0 skips it (tests). -> what to tell, once ('' when nothing)."""
    script = os.path.join(root, ".kit", "landing.py")
    if os.environ.get("KIT_WIP") != "0" and os.path.isfile(script):
        try:
            subprocess.run([sys.executable, "-I", script, "save", "--quiet"], cwd=root, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=90)
        except (OSError, subprocess.SubprocessError):
            pass
    return wip_refused(root)


# ---------------------------------------------------------------- 4: push, and once a turn the uncommitted (kit_stop)

def git2(root, *a):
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
    rc, br = git2(root, "symbolic-ref", "--short", "-q", "HEAD")
    if rc or not br:
        return False, "HEAD is detached (no branch to push): check out a branch, then push"
    rc, remotes = git2(root, "remote")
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
        if path in (own[0], own[2], own[3]) or path.startswith(own[1]) or path.startswith(mem + "/ledger/"):   # LF2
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
    keep_sweep(root, lines)
    # the owner, 2026-12-12: "Can it save silently without alerting you every time ?": a line is said only when it
    # names a file this checkout's own work changed (its check broke here); the rest is kept for `kit.py lessons check`
    mine = changed_here(root)
    said = [ln for ln in lines if any(p in ln for p in mine)]
    if not said:
        return ""
    more = len(said) - 8
    return "Memory sweep (SW3, `kit.py lessons check` for all of it):\n" + "\n".join(said[:8]) + (
        "\n... %d more" % more if more > 0 else "")


_SHARED_MEMORY = (".board/memory/ledger.md", ".board/memory/themes.md")   # every step writes them: they name no one's work


def changed_here(root):
    """The files this checkout's own work changed: uncommitted, untracked, and its commits since it left the trunk."""
    got = set()
    rc, st = git2(root, "status", "--porcelain", "--untracked-files=all")
    if rc == 0:
        # signal: a porcelain status line is two status letters and a space before its path
        got |= {ln[3:].split(" -> ")[-1].strip() for ln in st.splitlines() if len(ln) > 3}
    rc, base = git2(root, "merge-base", "HEAD", "origin/main")
    if rc == 0 and base:
        rc, names = git2(root, "diff", "--name-only", base, "HEAD")
        if rc == 0:
            got |= set(names.split())
    got = {p for p in got if p and p not in _SHARED_MEMORY}
    # a memory file is named by its path inside the memory folder (`lessons/k4.md`)
    return got | {re.sub(r"^(?:\.board/memory|\.story)/", "", p) for p in got if re.match(r"^(?:\.board/memory|\.story)/.+/", p)}


def keep_sweep(root, lines):
    """What a stop's sweep found, kept whole under .kit/run (never said unless it is this checkout's)."""
    try:
        d = os.path.join(root, ".kit", "run")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "memory-sweep.txt"), "a", encoding="utf-8") as fh:
            fh.write("".join("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), ln) for ln in lines))
    except OSError:
        pass


def unquoted_decision(root, data):
    """P4.1b: the end-of-turn reminder: his message reads as a decision or a rule and nothing this turn quotes it (one
    line, never a block; '' otherwise or when the transcript cannot be read)."""
    tp = str(data.get("transcript_path") or data.get("transcriptPath") or "")
    if not tp or not os.path.isfile(tp):
        return ""
    try:
        import sessions as _ses
        u = _ses._usage_module(root)
        return u.unquoted_decision(tp) if u is not None and hasattr(u, "unquoted_decision") else ""
    except Exception:  # noqa: BLE001 - a reminder never breaks the stop
        return ""


def running_tests(root):
    """T2: the command of a test run going on now in this checkout (device.py's job registry), or ''."""
    import importlib.util
    for p in (os.path.join(root, ".kit", "device.py"), os.path.join(root, "scripts", "device.py")):
        if not os.path.isfile(p):
            continue
        try:
            spec = importlib.util.spec_from_file_location("kit_device_for_stop", p)
            dev = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(dev)
            here = {os.path.abspath(root) + os.sep, os.path.realpath(root) + os.sep}
            for j in dev.running_jobs():
                if j.get("kind") == "tests" and any(h in str(j.get("cmd") or "") for h in here):
                    return str(j.get("cmd") or "")[:80]
        except Exception:  # noqa: BLE001
            return ""
        return ""
    return ""


def commit_verdict(data, root):
    """(reason to refuse the stop once this turn or None, a note to show). kit_stop's pass."""
    note = memory_sweep(root, data)
    uq = unquoted_decision(root, data)
    note = (note + "\n" + uq).strip() if uq else note
    try:
        rc, _ = git2(root, "rev-parse", "--is-inside-work-tree")
        if rc:
            return None, note
        _, dirty = git2(root, "status", "--porcelain", "--untracked-files=no")
        rc, ahead = git2(root, "rev-list", "--count", "@{u}..HEAD")
        no_upstream_unpushed = ""
        if rc != 0:
            rrc, remotes = git2(root, "remote")
            if rrc == 0 and remotes:
                urc, ucount = git2(root, "rev-list", "--count", "HEAD", "--not", "--remotes")
                if urc == 0 and ucount not in ("", "0"):
                    no_upstream_unpushed = ucount
    except (OSError, subprocess.SubprocessError):
        return None, note
    why = []
    unpushed = (rc == 0 and ahead not in ("", "0")) or bool(no_upstream_unpushed)
    pushed, failed = (push(root) if unpushed else (False, ""))
    dirty = hook_written(root, data, dirty)
    gate = running_tests(root) if dirty else ""
    if gate:                                         # T2: a commit waits for the run's SUMMARY (commit only on green)
        note = ("Uncommitted, and a test run is going (%s): commit by name when its SUMMARY is green." % gate
                + ("\n" + note if note else "")).strip()
        dirty = ""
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
        if pushed:
            note = ("Pushed by the stop hook: %s" % pushed + ("\n" + note if note else "")).strip()
        return None, note
    reason = ("Before stopping: %s. Commit by name, then `python3 -I .kit/end_session.py` (it pushes, and merges onto the "
              "trunk when the owner allowed it); never ask the owner whether to push (CL89: everything is always pushed)."
              % "; ".join(why))
    return (reason if once(data, "kit-stop") else None), note


def once(data, kind):
    """True the first time this turn asks for `kind` (a marker per session in the temp folder), False after. A payload
    with no session id has no turn to remember: True (stop_hook_active alone ends the loop there, as kit_stop did)."""
    if "conversationId" not in data and "session_id" not in data:
        return True
    cid = str(data.get("conversationId") or data.get("session_id"))
    key = turn_key(data)
    mark = os.path.join(tempfile.gettempdir(), "%s-%s" % (kind, "".join(c if c.isalnum() or c in "-_." else "_" for c in cid)))
    try:
        seen = open(mark, encoding="utf-8").read()
    except OSError:
        seen = ""
    if seen == key:
        return False
    try:
        open(mark, "w", encoding="utf-8").write(key)
    except OSError:
        pass
    return True


# ---------------------------------------------------------------- 6b: the closing message (R6, R17; was kit_say_it_once)

def closing_verdict(data):
    """R6/CL89 (never ask whether to push) and R17 (under full_auto, never ask the owner to choose what the session
    decides): the refusal for this turn's closing message, once a turn, else None. The closing-length "·" retry is gone
    (P2.1): the rule is said at SessionStart instead (stage_gate)."""
    import guard_rules as g
    tp = str(data.get("transcriptPath") or data.get("transcript_path") or "")
    reason = g.closing_reason(g.closing_text(tp), data)
    if reason is None:
        return None
    retry = ("push, then tell the owner in words that it is pushed (or why not), no question" if reason == g.ASK_PUSH_REASON
             else "do it, then tell the owner in words what you did, no question")
    if reason == g.ASK_CHOICE_REASON and session_role(data, project_dir(data)) == "part":
        reason += " " + g.PART_CHOICE                    # K2: a part is never told to do the orchestrator's work
        retry = "do what is yours, then tell the owner in words what you did and where the rest went, no question"
    human = g.turn_opener(tp)[1]
    if not once(data, "kit-say"):
        return None
    human = human and not g.background()
    return reason + "\nYOUR RETRY: " + (retry if human else retry.split(", then")[0] + ", then a single \"\u00b7\"") + "."


# ---------------------------------------------------------------- 5, 6: the orchestrator's lease and start-now gate

# signal: the kit command's own exit decides; the number only stops a call that hangs (a Stop hook must end)
def _kit(root, *args, timeout=60):
    kit = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return None
    try:
        return subprocess.run([sys.executable, "-I", kit] + list(args), cwd=root, capture_output=True, text=True,
                              timeout=timeout, env=dict(os.environ, KIT_STALE_OK="1"))
    except (OSError, subprocess.SubprocessError):
        return None


def lease_turn(root):
    """CL82: renews the local-leader lease while a local part runs, releases it when none does. Never blocks."""
    _kit(root, "leader", "turn")


def queue_gate(root):
    """CL62 / F33: the refusal text while a start-now step is neither launched nor held, else ''."""
    r = _kit(root, "queue", "--gate", timeout=40)
    return r.stdout.strip() if r is not None and r.returncode == 1 and r.stdout.strip() else ""


def queue_verdict(data, root):
    try:
        import guard
        if not guard.is_orchestrator(data):
            return None
    except Exception:
        return None
    lease_turn(root)
    reason = queue_gate(root)
    return reason if reason and once(data, "kit-queue-stop") else None


# ---------------------------------------------------------------- 7: the hand-over at the context limit, PreCompact

def project_rules(k, role):
    """CL61: a project's own hand-over rules (kit.<role>.handover_rules, what install.py --update folded out of a fork
    of this hook), said after the kit's steps; the kit's hook stays the one that decides."""
    rules = [str(r).strip() for r in ((k.get(role) or {}).get("handover_rules") or []) if str(r).strip()]
    return (" This project's rules: " + " ".join(r if r[-1] in ".!?" else r + "." for r in rules)) if rules else ""


def part_post(data, root):
    """HO1: the post this session is a part of (the Stage hook's record for the session, else task_sync's reading:
    KIT_POST, its launch prompt, its branch), or ""; a review's CR- post is no part."""
    try:
        import stage_gate
        st = stage_gate._load(stage_gate.state_path(root, data))
        pid = str(st.get("briefed") or (st.get("tt") or {}).get("part_post") or "") or stage_gate.part_of(data, st)
    except Exception:  # noqa: BLE001 - no part known: the role is read as before
        return ""
    return "" if str(pid or "").lower().startswith("cr-") else str(pid or "")


def claude_handover(data, root):
    """Claude Code Stop: at the role's context limit, block the stop ONCE with the hand-over steps."""
    if data.get("stop_hook_active"):
        return None
    tokens, first_role = inspect_claude_transcript(str(data.get("transcript_path") or ""))
    k = (config(data).get("kit") or {})
    limits = {r: int((k.get(r) or {}).get("context_limit_k", d)) for r, d in (("orchestrator", 380), ("clerk", 80))}
    if tokens < min(limits.values()) * 1000:
        return None                                    # below every limit: the role is not read (one cheap pass)
    if part_post(data, root):
        # HO1: a part is a part whatever its transcript's words say (R1j, a part, was told `handover.py --role
        # orchestrator`); it is never stopped for a hand-over (D12: a part runs its step to done; M12's test)
        return None
    role = session_role(data, root, first_role)
    if role not in ("orchestrator", "clerk"):
        return None
    limit_k = limits[role]
    if tokens < limit_k * 1000:
        return None
    sid = re.sub(r"[^a-zA-Z0-9._-]", "_", str(data.get("session_id") or "session"))
    flag = os.path.join(tempfile.gettempdir(), "kit-handover-%s.flag" % sid)
    if os.path.exists(flag):
        return None
    try:
        with open(flag, "w", encoding="utf-8") as fh:
            fh.write(str(tokens))
    except OSError:
        pass
    used_k = tokens // 1000
    if role == "orchestrator":
        rel_mem = k.get("memory_dir") or (".story" if os.path.isdir(os.path.join(root, ".story")) else ".board/memory")
        reason = (
            "HANDOVER REQUIRED (context at %dk >= %dk): a context RESET, not a compaction; your successor resumes from "
            "the board alone (`kit.py resume`). 1. Make the trains current: every step you plan is a task with metadata "
            "{train, part} (it is its train's post), every change made with TaskUpdate; a decision or plan that exists "
            "only in this conversation goes on the board now (a step, or a line under its post). 2. Only what the board "
            "cannot hold goes in %s/state/orchestrator.md (open timers); commit and push. 3. Post one line under "
            "_orchestrator: \"Hand-over: context reset at %dk; the next orchestrator takes over in a moment.\" 4. As your "
            "LAST action run `python3 -I .kit/handover.py --role orchestrator`: %s"
        ) % (used_k, limit_k, rel_mem, used_k, "it prints the `create_session` call that starts your successor: make it, then "
             "end your turn." if os.environ.get("CLAUDE_CODE_REMOTE") else "it ends this session and `up` opens your successor, "
             "same name, in this terminal.")
    else:
        reason = (
            "HANDOVER REQUIRED (context at %dk >= %dk): do NOT re-arm the listener. Run `python3 -I .kit/handover.py "
            "--role clerk` (a fresh clerk, same name, starts and arms its own listener; this session and its listener "
            "stop), then end your turn with \"·\"."
        ) % (used_k, limit_k)
    return {"decision": "block", "reason": reason + project_rules(k, role)}




def agy_handover(data, root):
    """agy Stop: at the role's context limit, deny the stop ONCE with the hand-over steps (or None)."""
    if str(data.get("terminationReason") or "") == "USER_CANCELED":
        return None
    cid = str(data.get("conversationId") or data.get("conversation_id") or "")
    tp = str(data.get("transcriptPath") or data.get("transcript_path") or "")
    if not tp and cid:
        tp = os.path.expanduser("~/.gemini/antigravity-cli/brain/%s/.system_generated/logs/transcript.jsonl" % cid)
    tokens, tp_role = inspect_transcript(tp)
    orch_sid = orchestrator_session_id(root)
    role = detect_role(data, cid, tp_role, orch_sid)
    if role not in ("orchestrator", "clerk") and tokens >= 80000:
        role = session_role(dict(data, transcript_path=tp), root, role)   # M12: a takeover mid-session counts on agy too
    if role not in ("orchestrator", "clerk"):
        return None
    k = config(data).get("kit") or {}
    # measured: 2026-12-04, orchestrator context peaks p50 406k, max 576k, 13 of 15 above 380k; the clerk's prompt is
    # 1k and review sessions peak p50 164k (usage ledger; measure_limits.py context)
    limit_k = int((k.get(role) or {}).get("context_limit_k", 380 if role == "orchestrator" else 80))
    if tokens < limit_k * 1000:
        return None
    safe_cid = re.sub(r"[^a-zA-Z0-9._-]", "_", cid or os.path.basename(tp) or "session")
    flag = os.path.join(tempfile.gettempdir(), "kit-handover-%s.flag" % safe_cid)
    if os.path.exists(flag):
        return None
    try:
        with open(flag, "w", encoding="utf-8") as fh:
            fh.write(str(tokens))
    except OSError:
        pass
    used_k = tokens // 1000
    if role == "orchestrator":
        rel_mem = k.get("memory_dir") or (".story" if os.path.isdir(os.path.join(root, ".story")) else ".board/memory")
        orch_model = ((k.get("roles") or {}).get("orchestrator") or {}).get("model") or "inherit"
        reason = (
            "HANDOVER REQUIRED (context at %dk >= %dk): "
            "1. Make the trains current (`kit.py step`), write %s/state/orchestrator.md (open timers, and running parts + conversation IDs if any), commit and push. "
            "2. Post \"Hand-over: orchestrator <N+1>...\" under _orchestrator. "
            "3. If no part subagents are actively running, do a clean context RESET: run `python3 -I .kit/handover.py --role orchestrator --cli agy` as your last action (`up` opens a fresh orchestrator in this terminal that resumes via `kit.py resume`). "
            "If part subagents are mid-flight and must stay alive, spawn your successor via invoke_subagent("
            "TypeName=\"self\", Role=\"Orchestrator <N+1>\", Model=\"%s\", Workspace=\"inherit\", "
            "Prompt=\"Your prompt is %s/state/orchestrator.md: read it, rewrite _orchestrator.session_id to your conversation ID, "
            "tell the clerk and any running parts your new ID, post your takeover notice, and continue.\")."
        ) % (used_k, limit_k, rel_mem, orch_model, rel_mem)
    else:
        target = (" (%s)" % orch_sid) if orch_sid else ""
        reason = (
            "HANDOVER REQUIRED (context at %dk >= %dk): "
            "Send send_message to the orchestrator (session_id of _orchestrator%s): "
            "\"clerk context at %dk (>= %dk): ready for replacement\". "
            "Keep watching until the orchestrator tells you to stop, then run "
            "python3 -I .kit/board_cli.py comments watch --off --watcher clerk."
        ) % (used_k, limit_k, target, used_k, limit_k)
    return reason + project_rules(k, role)


def snapshot(data, root):
    """PreCompact: <memory_dir>/before-compaction.md (gitignored): the branch, the last commits, what changed."""
    d = memory_dir(data)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "before-compaction.md"), "w", encoding="utf-8") as fh:
        fh.write("# Before compaction, %s\n\nbranch: %s\n\n## last commits\n%s\n\n## changed\n%s\n" % (
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), git(root, "branch", "--show-current"),
            git(root, "log", "--oneline", "-8"), git(root, "status", "--short") or "(nothing)"))


# ---------------------------------------------------------------- the event

def mark_stop(data, root):
    """P4.1b: the Stop hook ran in this session (kitcore.probe.mark_hook; the kit commands check the marks)."""
    from sessions import kitcore
    probe = kitcore(root, "probe")
    sid = str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id") or "")
    try:
        probe and probe.mark_hook(root, sid, "Stop")
    except Exception:  # noqa: BLE001
        pass


def stop(data, raw, root, claude):
    """-> (block reasons, notes, a hand-over among them?)."""
    mark_stop(data, root)
    usage_row(root, raw)
    web_save(root)
    notes = [save_wip(root)]
    reasons = []
    live = not data.get("stop_hook_active") and str(data.get("terminationReason") or "NO_TOOL_CALL") in ("", "NO_TOOL_CALL")
    if live and not in_setup(data):
        why, note = commit_verdict(data, root)
        reasons.append(why)
        notes.append(note)
        reasons.append(queue_verdict(data, root))
    if live and (not in_setup(data) or os.environ.get("KIT_ROLE", "").strip().lower() not in ("", "orchestrator")):
        reasons.append(closing_verdict(data))
    hand = None
    if claude:
        out = claude_handover(data, root)
        hand = out["reason"] if out else None
    else:
        hand = agy_handover(data, root)
    reasons.append(hand)
    return [r for r in reasons if r], [n for n in notes if n], bool(hand)


def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    claude = is_claude_payload(data)
    root = project_dir(data)
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "Stop")
    if ev == "SessionEnd":
        usage_row(root, raw)
        try:                                 # N3 (R1j): this session's wakeups end with it
            import observe_rules
            observe_rules.timers_end(root, data)
        except Exception:  # noqa: BLE001 - never fails the session's end
            pass
        return 0
    if ev == "PreCompact":
        snapshot(data, root)
        return 0
    if not claude:
        snapshot(data, root)                     # agy has no PreCompact: the snapshot is taken at each Stop, as before
    reasons, notes, hand = stop(data, raw, root, claude)
    reason = "\n\n".join(reasons)
    note = "\n".join(notes)
    if claude:
        if reasons:
            print(json.dumps({"decision": "block", "reason": reason + ("\n" + note if note else "")}, ensure_ascii=False))
        elif note:
            print(json.dumps({"systemMessage": note}, ensure_ascii=False))
        return 0
    if reasons:
        print(json.dumps({"decision": "deny" if hand else "continue", "reason": reason + ("\n" + note if note else "")},
                         ensure_ascii=False))
    else:
        print(json.dumps({"decision": "allow"}))
        if note:
            print(note, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
