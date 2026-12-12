#!/usr/bin/env python3
"""The kit's hooks behind one line per event: `python3 -I .kit/hook.py <web|cli|agy> <Event>`.

TABLE is the only list of which hook runs when; install.py builds every runtime's settings from it, and this script
runs from it. With `install.py --unified-hooks` a project's settings hold one line per event, and a hook added to the
kit runs in every project with no settings change (a hook installed but wired nowhere has been a real hole: CL30).

What the runtime sees is what the separate hooks would have shown it: every block, denial, reason, context and plain
text passes through (tests/test_unified_hooks.py compares the two). Beyond that, one rule: a guard (PreToolUse, and a step's TaskCompleted) that
hangs, crashes or is missing REFUSES the call and says why; any other hook that fails is reported and blocks nothing.
A guard that is broken for good: fix .kit/hooks/<it>, or `install.py . --no-unified-hooks` goes back to separate lines.
"""
import json
import os
import re
import signal
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
_KITCORE_PARENT = HERE if os.path.isdir(os.path.join(HERE, "kitcore")) else os.path.join(os.path.dirname(HERE), "kit")
if os.path.isdir(os.path.join(_KITCORE_PARENT, "kitcore")) and _KITCORE_PARENT not in sys.path:
    sys.path.insert(0, _KITCORE_PARENT)
GUARD, PLAIN = True, False
ANY = None                        # an event without tools
try:                              # A1e: the tool behind each verb comes from the platform matrix, never a name here
    from kitcore.platform import tool_pattern as _tp  # noqa: E402
except ImportError:               # a hooks-only copy (no kitcore): the built-in names only, as before A1e
    def _tp(verb, runtime):
        return {"board": "ArtifactData", "send": "mcp__claude-code-remote__send_message|SendMessage",
                "create_session": "mcp__claude-code-remote__create_session" if runtime == "web" else None}.get(verb)


def _tools(*parts):
    """A matcher from literal tools and (verb, runtime) pairs of the platform matrix."""
    return "|".join(p if isinstance(p, str) else _tp(*p) for p in parts if isinstance(p, str) or _tp(*p))


SEND = _tools(("send", "web"))
SESSION = _tools(("create_session", "web"))
# The events each runtime has. A row may name several events (P2.6): a runtime runs it on those of them it has, so
# one row says "the same hook, the same tools, the same time limit" for Claude Code's and agy's own events alike.
EVENTS = {"web": ("SessionStart", "PreToolUse", "PostToolUse", "PostToolUseFailure", "UserPromptSubmit", "Stop",
                  "SessionEnd", "PreCompact", "TaskCompleted"),
          "agy": ("SessionStart", "PreToolUse", "PostToolUse", "PreInvocation", "PostInvocation", "Stop")}
EVENTS["cli"] = EVENTS["web"]
# (event or events, hook, {runtime: tools it runs on}, guard?, seconds). web: Claude Code with an Artifact board; cli: Claude Code
# on a computer with the local board; agy. PreInvocation and PostInvocation are agy's own events.
TABLE = [
    # P2.2: a part's Stages. SessionStart: the project's lines and the say-it-once rule; the first prompt: a part's Stage
    # 1 brief; PreToolUse: Stage 1 is a hard block (no code edit before `kit.py audit <post> --save`); PostToolUse: the
    # Stage 2 guide after it (agy: at PostInvocation, its only place for injected steps)
    ("SessionStart", "stage_gate.py", {"web": ANY, "cli": ANY, "agy": ANY}, PLAIN, 50),
    # P2.1: the one PreToolUse guard. Bash: destructive gestures; Agent/Task: CN1's canary; send: CL38's pointer rule;
    # ArtifactData (M11: "cli" too, a computer's repo also works its Artifact board on the web): § 3.4 scope and planned
    # writes, CL91's read rule; create_session: the kit's launch record
    ("PreToolUse", "guard.py", {"web": _tools("Bash|Agent|Task", ("board", "web"), ("declare", "web"), ("send", "web"),
                                              ("create_session", "web")),
                                "cli": _tools("Bash|Agent|Task", ("board", "cli"), ("declare", "cli"), ("send", "cli")),
                                "agy": "run_command|invoke_subagent|send_message"}, GUARD, 25),
    # M1: AskUserQuestion too, the trigger of R17's line; N1 (R1j): in an unattended part it is refused, each question
    # filed as a question post under the step
    ("PreToolUse", "stage_gate.py", {"web": "Edit|Write|MultiEdit|NotebookEdit|Bash|AskUserQuestion",
                                     "cli": "Edit|Write|MultiEdit|NotebookEdit|Bash|AskUserQuestion",
                                     "agy": "edit_file|write_file|run_command"}, GUARD, 25),
    # N1: AskUserQuestion's answer in a part the owner drives, recorded once on the step
    ("PostToolUse", "stage_gate.py", {"web": "Bash|AskUserQuestion", "cli": "Bash|AskUserQuestion", "agy": "run_command"}, PLAIN, 20),
    ("PostToolUse", "task_sync.py", {"web": "TaskCreate|TaskUpdate", "cli": "TaskCreate|TaskUpdate",
                                     "agy": "update_steps"}, PLAIN, 20),   # P2.5: a pure mirror, no land (was 130 s)
    ("UserPromptSubmit PreInvocation PostInvocation", "stage_gate.py", {"web": ANY, "cli": ANY, "agy": ANY}, PLAIN, 20),
    ("UserPromptSubmit", "task_sync.py", {"web": ANY, "cli": ANY}, PLAIN, 20),
    # P2.4: the one watching hook (kit_activity, kit_loop, kit_owner_signal, kit_notify, kit_cards_reminder,
    # kit_board_up, kit_board_typing, kit_board_guard), the union of their rows; it runs each part on its own old rows
    ("PreToolUse", "observe.py", {"web": "Bash|Edit|Write|MultiEdit", "cli": "Bash|Edit|Write|MultiEdit",
                                  "agy": "run_command|edit_file|write_file"}, PLAIN, 25),
    ("PostToolUse", "observe.py", {"web": ANY, "cli": ANY, "agy": ANY}, PLAIN, 90),
    ("PostToolUseFailure UserPromptSubmit", "observe.py", {"web": ANY, "cli": ANY}, PLAIN, 60),
    ("PreInvocation PostInvocation Stop", "observe.py", {"web": ANY, "cli": ANY, "agy": ANY}, PLAIN, 25),
    # P2.3: the only hook that writes git (usage row, web save, WIP checkpoint/backup, push, the orchestrator's lease and
    # start-now gate, R6/R17 on the closing message, the hand-over at the context limit), one process, in that order
    ("Stop", "save_on_stop.py", {"web": ANY, "cli": ANY, "agy": ANY}, PLAIN, 290),
    ("SessionEnd", "save_on_stop.py", {"web": ANY, "cli": ANY}, PLAIN, 100),
    ("PreCompact", "save_on_stop.py", {"web": ANY, "cli": ANY}, PLAIN, 50),
]
RUNTIMES = ("web", "cli", "agy")
REFUSES = ("PreToolUse", "TaskCompleted")                    # the events a kit guard decides
TEXT_IS_CONTEXT = ("SessionStart", "UserPromptSubmit")       # Claude Code reads plain stdout as context there


def rows(runtime, event=None):
    """[(event, tools, hook, guard, seconds)] of one runtime, in table order."""
    return [(ev, on[runtime], f, guard, sec) for evs, f, on, guard, sec in TABLE if runtime in on
            for ev in evs.split() if ev in EVENTS[runtime] and event in (None, ev)]


def tools(runtime, event):
    """The tools one line of this event must cover (None: an event without tools, or a row that runs on every call: the
    line then has no matcher). Every other tool starts nothing. A row with ANY on a tool event (observe.py's PostToolUse)
    once left the line's matcher at the other rows' tools, so no PostToolUse hook saw an ArtifactData reply and a read
    that matched nothing never counted as a read."""
    rs = rows(runtime, event)
    if event in ("PreToolUse", "PostToolUse", "PostToolUseFailure") and any(not r[1] for r in rs):
        return None
    got = [t for r in rs if r[1] for t in r[1].split("|")]
    return "|".join(dict.fromkeys(got)) or None


def events(runtime):
    return list(dict.fromkeys(r[0] for r in rows(runtime)))


# ---------------------------------------------------------------- run

def _tool(data, runtime):
    if not isinstance(data, dict):
        return None
    if runtime == "agy":
        tc = data.get("toolCall")
        return str(tc.get("name") or "") if isinstance(tc, dict) else ""
    return str(data.get("tool_name") or "")


def _installed(f):
    """The manifest lists it: the kit put it here, so a missing file is a fault (a part not installed is not)."""
    try:
        with open(os.path.join(HERE, "manifest.json"), encoding="utf-8") as fh:
            return ".kit/hooks/" + f in json.load(fh)
    except (OSError, ValueError):
        pass
    # CL71: the manifest is not in git; a clone without one: tracked by git is the kit's (no rebuild on a hook's path)
    try:
        import subprocess
        r = subprocess.run(["git", "-C", os.path.dirname(HERE), "ls-files", "--error-unmatch", ".kit/hooks/" + f],
                           capture_output=True, timeout=5)
        return r.returncode == 0
    except (OSError, ValueError, Exception):  # noqa: BLE001
        return False


def _buffer(data=b""):
    """An unlinked file: a hook's stdin, stdout or stderr (a pipe would be held open by what the hook detaches)."""
    if hasattr(os, "memfd_create"):
        fd = os.memfd_create("kit-hook")
    else:
        import tempfile
        fd, path = tempfile.mkstemp()
        os.unlink(path)
    done = 0
    while done < len(data):
        done += os.write(fd, data[done:])
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


def _drain(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    out = b""
    while True:
        b = os.read(fd, 1 << 16)
        if not b:
            os.close(fd)
            return out.decode("utf-8", "replace")
        out += b


def _child(path, fds):
    """In the fork: the hook, exactly as `python3 -I <hook>` runs it; never returns."""
    code = 1
    try:
        os.setsid()
        for n, fd in enumerate(fds):
            os.dup2(fd, n)
        import io
        sys.stdin = io.TextIOWrapper(io.BufferedReader(io.FileIO(0, closefd=False)))
        sys.stdout = io.TextIOWrapper(io.BufferedWriter(io.FileIO(1, "w", closefd=False)), encoding=sys.__stdout__.encoding)
        sys.stderr = io.TextIOWrapper(io.BufferedWriter(io.FileIO(2, "w", closefd=False)), encoding=sys.__stdout__.encoding,
                                      errors="backslashreplace", write_through=True)
        import runpy
        sys.argv = [path]
        try:
            runpy.run_path(path, run_name="__main__")
            code = 0
        except SystemExit as e:
            code = 0 if e.code is None else e.code
            if not isinstance(code, int):
                print(code, file=sys.stderr)
                code = 1
        except BaseException:
            import traceback
            traceback.print_exc()
            code = 1
        sys.stdout.flush()
        sys.stderr.flush()
    except BaseException:
        code = code or 1
    finally:
        os._exit(code & 0xFF)


class _Hook:
    """One hook, started; `result()` waits for it: (exit code or None, stdout, stderr, why it failed or "")."""

    def __init__(self, f, raw, seconds):
        self.end = time.monotonic() + seconds
        self.seconds, self.error = seconds, ""
        path = os.path.join(HERE, "hooks", f)
        self.fds = [_buffer(raw), _buffer(), _buffer()]
        if hasattr(os, "fork"):
            self.p = None
            self.pid = os.fork()
            if not self.pid:
                _child(path, self.fds)
            return
        import subprocess                                   # Windows
        try:
            self.p = subprocess.Popen([sys.executable, "-I", path], stdin=self.fds[0], stdout=self.fds[1], stderr=self.fds[2])
        except OSError as e:
            self.p, self.pid, self.error = None, 0, "could not start: %s" % e

    def _poll(self):
        if self.p is not None:
            return self.p.poll()
        pid, st = os.waitpid(self.pid, os.WNOHANG)
        return None if not pid else os.WEXITSTATUS(st) if os.WIFEXITED(st) else -os.WTERMSIG(st)

    def _kill(self):
        if self.p is not None:
            self.p.kill()
            return
        for sig, wait in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 0)):   # first asked: git drops its index.lock on SIGTERM
            try:
                os.killpg(self.pid, sig)                    # and what it started
            except OSError:
                try:
                    os.kill(self.pid, sig)
                except OSError:
                    pass
            end = time.monotonic() + wait
            while sig == signal.SIGTERM and time.monotonic() < end:
                if os.waitid(os.P_PID, self.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                    time.sleep(0.2)                         # the hook is gone; what it started finishes cleaning up
                    break
                time.sleep(0.02)
        os.waitpid(self.pid, 0)

    def result(self):
        rc, nap = None, 0.001
        while not self.error:
            rc = self._poll()
            if rc is not None:
                break
            if time.monotonic() > self.end:
                self._kill()
                self.error = "no answer in %d s" % self.seconds
            time.sleep(nap)
            nap = min(nap * 1.5, 0.02)
        os.close(self.fds[0])
        out, err = _drain(self.fds[1]), _drain(self.fds[2])
        if self.error:
            return None, "", "", self.error
        if rc not in (0, 2):
            last = (err.strip().splitlines() or ["no message"])[-1]
            return rc, out, err, "exit %d: %s" % (rc, last[:300])
        return rc, out, err, ""


def runs_path():
    return os.path.join(os.path.dirname(HERE), ".kit", "run", "hook_runs.json") if os.path.basename(HERE) != ".kit" \
        else os.path.join(HERE, "run", "hook_runs.json")


def first_runs(runtime, event, files, path=None, now=None):
    """O5e: each table row's first real run on this runtime, {"<runtime> <event> <hook>": iso}; written only when a row
    runs for the first time, so a row that never ran is seen (`kit.py parity`). Never fails a hook."""
    if path is None and os.environ.get("KIT_TEST") == "1":     # a suite's run is not a real one
        return {}
    path = path or runs_path()
    try:
        with open(path, encoding="utf-8") as fh:
            seen = json.load(fh)
    except (OSError, ValueError):
        seen = {}
    if not isinstance(seen, dict):
        seen = {}
    new = ["%s %s %s" % (runtime, event, f) for f in files if "%s %s %s" % (runtime, event, f) not in seen]
    if not new:
        return seen
    import time as _t
    at = now or _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())
    seen.update((k, at) for k in new)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(seen, fh, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass
    return seen


def run(runtime, event, raw):
    """[(hook, guard, exit code, stdout, stderr, why it failed)] of the hooks this event calls for."""
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        data = None
    tool = _tool(data, runtime)
    todo = []
    for _, on, f, guard, sec in rows(runtime, event):
        if on is not None and tool is not None and not re.fullmatch(on, tool):
            continue
        if os.path.isfile(os.path.join(HERE, "hooks", f)):
            todo.append((f, guard, sec))
        elif _installed(f):
            todo.append((f, guard, None))
    if not todo:
        return []
    first_runs(runtime, event, [t[0] for t in todo])

    def start(t):
        return None if t[2] is None else _Hook(t[0], raw, t[2])

    def end(t, h):
        return (t[0], t[1]) + ((None, "", "", "file missing") if h is None else h.result())
    if runtime == "agy":                                    # agy runs them one after the other
        return [end(t, start(t)) for t in todo]
    import runpy, subprocess  # noqa: E401,F401  (what the hooks import: once here, shared by the forks)
    started = [(t, start(t)) for t in todo]                 # Claude Code runs an event's hooks side by side
    return [end(t, h) for t, h in started]


# ---------------------------------------------------------------- merge

def _refusal(f, why):
    return ("REFUSED: the kit's guard %s did not decide (%s), so this call does not run (a guard that fails never lets a "
            "call through). Tell the owner; the fix is in .kit/hooks/%s, or `install.py . --no-unified-hooks`." % (f, why, f))


def _parse(out):
    try:
        d = json.loads(out)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _join(parts, sep="\n\n"):
    return sep.join(dict.fromkeys(p for p in parts if p))


def merge_claude(event, results):
    """(exit code, stdout, stderr): what Claude Code would have made of these hooks run on their own."""
    blocks, objs, texts, outs, failed = [], [], [], [], []
    for f, guard, rc, out, err, why in results:
        if why and guard:
            blocks.append(_refusal(f, why))
        elif why:
            failed.append("kit hook %s: %s" % (f, why))
        elif rc == 2:
            blocks.append(err.strip() or "blocked by %s" % f)
        elif out.strip():
            outs.append(out)
            d = _parse(out)
            (texts if d is None else objs).append(out.strip() if d is None else d)
    if event not in TEXT_IS_CONTEXT:
        texts = []
    hso = [o["hookSpecificOutput"] for o in objs if isinstance(o.get("hookSpecificOutput"), dict)]
    contexts = texts + [str(h["additionalContext"]) for h in hso if h.get("additionalContext")]
    reasons = [str(o.get("reason") or "") for o in objs if o.get("decision") == "block"]
    ranked = [h for h in hso if h.get("permissionDecision")]
    if blocks:
        denied = [str(h.get("permissionDecisionReason") or "") for h in ranked if h["permissionDecision"] == "deny"]
        return 2, "", _join(blocks + denied + reasons + contexts + failed)
    if failed and not outs:
        return 1, "", _join(failed)
    if len(outs) == 1 and not failed:
        return 0, outs[0], ""
    if outs and not objs and not failed:
        return 0, _join(texts), ""
    res, spec = {}, {}
    for o in objs:
        for k, v in o.items():
            if k != "hookSpecificOutput":
                res.setdefault(k, v)
    if any(o.get("continue") is False for o in objs):
        res["continue"] = False
    elif "continue" in res:
        res["continue"] = True
    if reasons:
        res.update(decision="block", reason=_join(reasons))
    msgs = [str(o["systemMessage"]) for o in objs if o.get("systemMessage")] + failed
    if msgs:
        res["systemMessage"] = _join(msgs)
    for h in hso:
        for k, v in h.items():
            spec.setdefault(k, v)
    if ranked:
        top = max((h["permissionDecision"] for h in ranked), key=("allow", "ask", "deny").index)
        spec["permissionDecision"] = top
        why = _join(str(h.get("permissionDecisionReason") or "") for h in ranked if h["permissionDecision"] == top)
        spec.pop("permissionDecisionReason", None)
        if why:
            spec["permissionDecisionReason"] = why
    if contexts:
        spec["additionalContext"] = _join(contexts)
    if spec:
        res["hookSpecificOutput"] = dict(spec, hookEventName=event)
    return 0, json.dumps(res, ensure_ascii=False) if res else "", ""


AGY_INJECT_EVENTS = ("SessionStart", "PreInvocation", "PostInvocation")


def merge_agy(event, results):
    """(exit code, stdout, stderr) in agy's contract: one JSON object matching the event's protojson schema.
    CL44 (item 9): agy rejects `injectSteps` on PreToolUse/PostToolUse/Stop via protojson; only emit `injectSteps`
    on events whose schema accepts it (SessionStart, PreInvocation, PostInvocation)."""
    objs, errs, rc = [], [], 0
    for f, guard, code, out, err, why in results:
        if why and guard:
            objs.append({"decision": "deny", "reason": _refusal(f, why)})
        elif why:
            errs.append("kit hook %s: %s" % (f, why))
        else:
            if code == 2:
                rc = 2
                errs.append(err.strip() or "blocked by %s" % f)
            d = _parse(out) if out.strip() else None
            if d is not None:
                objs.append(d)
    if not objs:
        return rc, "", _join(errs)
    res = {}
    for o in objs:
        for k, v in o.items():
            if k not in ("decision", "reason", "injectSteps"):
                res.setdefault(k, v)
    order = ("allow", "continue", "block", "deny")
    said = [o for o in objs if o.get("decision") in order]
    if said:
        res["decision"] = max((o["decision"] for o in said), key=order.index)
        why = _join(str(o.get("reason") or "") for o in said if o["decision"] != "allow")
        if why:
            res["reason"] = why
    if event in AGY_INJECT_EVENTS:
        steps = [s for o in objs for s in (o.get("injectSteps") or [])]
        if steps:
            res["injectSteps"] = steps
    return rc, json.dumps(res, ensure_ascii=False), _join(errs)


def claude_runtime(runtime):
    """O5e: .claude/settings.json is committed and read by both Claude Code runtimes, so its line names the runtime that
    installed it; install writes the cli line everywhere, and a cli line in a Claude Code web session runs web's rows
    (create_session's guard, the web board)."""
    if runtime != "cli":
        return runtime
    try:
        from kitcore.platform import is_claude_web
        return "web" if is_claude_web() else runtime     # a Claude Code web session, not any cloud host (Codespaces)
    except Exception:  # noqa: BLE001 - a hooks-only copy: the line's own runtime
        return runtime


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    runtime, event = (argv + ["", ""])[:2]
    raw = sys.stdin.buffer.read()
    runtime = claude_runtime(runtime)                     # O5e: one settings file serves cli and web
    os.environ["KIT_HOOK_RUNTIME"] = runtime             # P2.4: observe.py runs each of its parts on its own runtime's rows
    try:
        if runtime not in RUNTIMES:
            raise ValueError("unknown runtime %r (%s)" % (runtime, ", ".join(RUNTIMES)))
        rc, out, err = (merge_agy if runtime == "agy" else merge_claude)(event, run(runtime, event, raw))
    except Exception as e:                        # the dispatcher itself: refuse a tool call, block nothing else
        msg = "kit hook.py failed on %s: %s: %s" % (event, type(e).__name__, e)
        if event in REFUSES and runtime == "agy":
            rc, out, err = 0, json.dumps({"decision": "deny", "reason": _refusal("hook.py", msg)}), ""
        else:
            rc, out, err = (2 if event in REFUSES else 1), "", (_refusal("hook.py", msg) if event in REFUSES else msg)
    if out:
        sys.stdout.write(out if out.endswith("\n") else out + "\n")
    if err:
        sys.stderr.write(err + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
