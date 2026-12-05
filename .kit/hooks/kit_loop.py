#!/usr/bin/env python3
"""LG1: one loop guard for any loop, in every session (Claude Code CLI and web, agy). No model call: plain rules on the calls.

It replaces the old repeated-call breaker (8 identical calls in a row, said once) and widens NL1's done loop (done refused the
same way twice) to every command. A loop is work that repeats without progress; four kinds, each measured on the real loops
(`python3 -I scripts/loop_replay.py`, the LG1 post):

- `same call`: the same call with the same input SAME_CALL times in a row (a poll, a retry).
- `refused again`: a kit command refused KIT_REFUSALS times in a row with nothing done between (a blind retry). Refused
  for a new item each round, the part acting between, is done working as designed (LG3): never a loop.
- `same refusal`: a kit command (`kit.py`, `end_session.py`, `web_takeover.py`) refused again with nothing of its last
  refusal fixed, item by item (its `fix:` lines, numbers, hashes and versions aside), or with an item back that a refusal
  of the same run had dropped (LG3); a board write the same way BOARD_SAME_REFUSAL times; SAME_FAIL times from any other
  call with no edit between.
- `cycle`: a few calls that go round CYCLE_REPS times without an edit in them (pull, merge, push refused; done, post, write
  refused; relaunch), whatever their inputs.
- `trunk chase`: the trunk merged into the branch TRUNK_MERGES times within TRUNK_MINUTES (the merge loops of 11-27..12-04).

On a part's session (its post known) a loop stops the part: the line tells it to run `kit.py loop <post> --kind <kind>` (the kind and the
evidence go in its post, its branch is checkpointed and pushed, and it sends the orchestrator "Loop: check post <id>"), and
until it has, every other call is refused (PreToolUse) except reading and those steps. Any other session gets the line only.
"""
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value
SAME_CALL = 5             # the same call, same input, in a row
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value
SAME_FAIL = 3             # the same failure of a non-kit call, no edit between
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; NL1: 7 of 19
# repeated-refusal episodes read alike twice
KIT_SAME_REFUSAL = 2      # the same refusal of a kit command, no pass between (NL1's rule, for every kit command)
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; 19 of 56 redo
# episodes were one command refused 3+ times
KIT_REFUSALS = 3          # a kit command refused this many times in a row for any reasons (the kit's LOOP_REFUSALS)
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; BW1: one pinned
# retry lands a board write, a third refusal is a loop
BOARD_SAME_REFUSAL = 3    # a board write: the kit's own way is one retry pinned to the version the refusal named (BW1)
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value
CYCLE_REPS = 3            # a block of 2..CYCLE_MAX calls repeated this many times
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value
CYCLE_MAX = 6
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; 21 trunk chases;
# git 2026-12-04: 17 of 68 branches merged the trunk 3+ times within 120 min (measure_limits.py trunk_merges)
TRUNK_MERGES = 3
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; the trunk chases
# of 2026-11-27 merged 3 to 9 times within 2 h (cl17, cl61, cl60 in git)
TRUNK_MINUTES = 120
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value (the calls one
# session keeps)
WINDOW = 60               # the calls kept per session
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value (a repeated refusal
# counts within 40 calls)
FAIL_WINDOW = 40          # a repeated refusal counts within this many calls

READ_PROGS = {"grep", "rg", "cat", "head", "tail", "less", "wc", "ls", "find", "awk", "sed", "nl", "diff", "tree", "echo", "pwd",
              "stat", "file", "jq", "sort", "uniq", "date", "which", "type", "du", "df", "readlink", "realpath", "printf", "true"}
READ_TOOLS = {"Read", "Grep", "Glob", "view_file", "grep_search", "list_dir", "find_by_name", "ToolSearch", "TaskList", "TaskGet",
              "WebFetch", "WebSearch", "ListAgents", "mcp__claude-code-remote__list_events", "mcp__claude-code-remote__get_session",
              "mcp__claude-code-remote__list_sessions", "mcp__claude-code-remote__get_event", "Skill", "TaskCreate",
              "TaskUpdate", "TodoWrite"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "edit_file", "write_file", "replace_file_content",
              "write_to_file", "multi_replace_file_content"}
SEND_TOOLS = {"mcp__claude-code-remote__send_message", "SendMessage", "send_message"}
REFUSAL_RX = re.compile(r"\b(?:REFUSED|NOT READY|NOT RUN|LOOP|refused|rejected|conflict|CONFLICT|Traceback|error|Error|ERROR|"
                        r"failed|FAILED|fatal|denied|not on the board yet)\b")
# a kit command: what the kit itself refuses (NL1's rule extends to all of them)
KIT_RX = re.compile(r"(?:\.kit/|scripts/)(kit|board_cli|end_session|web_takeover|landing|handover)\.py\b(?:\s+([\w-]+))?")
TEST_RX = re.compile(r"\b(?:pytest|unittest|jest|vitest|node\s+--test|npm\s+(?:run\s+)?test|run_all_tests|cargo\s+test|go\s+test)\b"
                     r"|[\w./-]*test[\w-]*\.(?:py|c?js|mjs|ts|sh)\b")
TRUNK_RX = r"(?:origin/)?(?:main|master|trunk)\b"


# --- what a call is ------------------------------------------------------------------------------------------------

def _first_line(text, n=110):
    """The first line that says something: past Claude Code's "Exit code N" header and rules of dashes."""
    lines = [x.strip() for x in str(text or "").splitlines()]
    lines = [x for x in lines if x and not re.match(r"^[-=#*_\s]+$", x)]
    if len(lines) > 1 and re.match(r"^Exit code \d+$", lines[0]):
        lines = lines[1:]
    if len(lines) > 1 and re.match(r"^(?:NOT READY|REFUSED|NOT RUN)\b", lines[0]):
        fix = next((x for x in lines[1:] if re.match(r"^(?:fix|LOOP|REFUSED)\b", x)), "")
        if fix:                                  # a kit refusal's headline names only the step: what it asks is the line after
            return (lines[0].split(":")[0] + ": " + fix)[:n]
    return lines[0][:n] if lines else ""


def norm(text, n=90):
    """A refusal or a call with what changes from one run to the next taken out: numbers, hashes, versions, times, temp paths."""
    t = str(text or "")
    t = re.sub(r"/tmp/[\w./-]+", "<tmp>", t)
    t = re.sub(r"\b[0-9a-f]{7,40}\b", "#", t)
    t = re.sub(r"\d+(?:[.:]\d+)*", "#", t)
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t[:n]


def command_of(tool, ti):
    if not isinstance(ti, dict):
        return ""
    return str(ti.get("command") or ti.get("CommandLine") or ti.get("cmd") or "")


def path_of(ti):
    if not isinstance(ti, dict):
        return ""
    for k in ("file_path", "notebook_path", "TargetFile", "AbsolutePath", "Path", "path"):
        v = ti.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _segments(cmd):
    return [s.strip() for s in re.split(r"&&|\|\||;|\n", cmd) if s.strip()]


def _prog(seg):
    words = [w for w in re.split(r"\s+", seg) if w and not re.match(r"^[A-Z_][A-Z0-9_]*=", w)]
    while words and words[0] in ("cd", "time", "timeout", "env", "nohup", "sudo", "(", "{", "then", "do", "else"):
        words = words[2:] if words[0] in ("cd", "timeout") else words[1:]
    return (os.path.basename(words[0]) if words else ""), words


def classify(tool, ti=None, cmd=None, path=None):
    """The kind of action, its inputs aside: what repeats in a cycle whose inputs vary. 'read' for what changes nothing."""
    tool = str(tool or "")
    if tool in ("Bash", "run_command"):
        cmd = cmd if cmd is not None else command_of(tool, ti)
        cls = []
        if re.search(r"<<-?\s*['\"]?\w+|\bsed\s+-i|\bperl\s+-i|(?:^|[;&|]\s*)(?:cat|tee(?:\s+-a)?)\s*>{0,2}\s*[\w./-]+\.\w+"
                     r"|>\s*[\w./-]+\.(?:py|js|json|md|html|css|sh|txt)\b", cmd) and not KIT_RX.search(cmd.split("<<")[0]):
            cls.append("edit:sh")                                # a file written from the shell: an attempt, like Edit
            cmd = cmd.split("<<")[0]
        for seg in _segments(cmd):
            if "|" in seg and not seg.startswith("git") and KIT_RX.search(seg) is None and not TEST_RX.search(seg):
                seg = seg.split("|")[0].strip()
            m = KIT_RX.search(seg)
            if m:
                cls.append("kit:%s%s" % (m.group(1), (":" + m.group(2)) if m.group(2) and m.group(1) in ("kit", "board_cli") else ""))
                continue
            prog, words = _prog(seg)
            if prog == "git":
                sub = next((w for w in words[1:] if not w.startswith("-") and w not in ("-C",) and "/" not in w), "")
                if sub in ("merge", "pull", "rebase") and re.search(TRUNK_RX, seg):
                    cls.append("git:%s-trunk" % sub)
                elif sub in ("push", "pull", "merge", "rebase", "fetch", "commit", "checkout", "reset", "stash", "cherry-pick"):
                    cls.append("git:" + sub)
                continue
            if TEST_RX.search(seg):
                cls.append("test")
                continue
            if prog in READ_PROGS or prog in ("python3", "python", "node", "bash", "sh") and not words[1:]:
                continue
            if prog in ("sleep",):
                cls.append("wait")
                continue
            if prog:
                cls.append("sh:" + prog)
        return "+".join(dict.fromkeys(cls)) or "read"
    if tool in EDIT_TOOLS:
        return "edit:" + os.path.basename(path if path is not None else path_of(ti) or "?")
    if tool in READ_TOOLS:
        return "read"
    if tool == "ArtifactData":
        a = str((ti or {}).get("action") or "")
        if a in ("get", "list", "query", "profiles"):
            return "read"
        return "board:%s:%s" % (a, (ti or {}).get("doc_id") or "")
    if tool in SEND_TOOLS:
        return "send"
    if tool.endswith("create_session"):
        return "launch"
    return tool or "?"


def main_cls(cls):
    """The command a compound call is about: its last kit or board step, else the whole of it."""
    ks = [c for c in cls.split("+") if c.startswith(("kit:", "board:"))]
    return ks[-1] if ks else cls


def is_kit(cls):
    return any(c.startswith(("kit:", "board:")) for c in cls.split("+"))


KIT_REFUSED_RX = re.compile(r"^\s*(?:NOT READY|REFUSED|NOT RUN|LOOP \(|LOOP:|Not launched|Not written|Not claimed|"
                            r"intent refused|[\w ]+ refused:|PreToolUse:\S+ hook error)", re.M)


def failed_of(failed, out, cls=""):
    """Failed: a non-zero exit (Claude Code: PostToolUseFailure, or the "Exit code N" header), a kit command's own refusal
    line anywhere in its output (`kit.py done | tail` exits 0), or for any other call a refusal word on its first line."""
    t = str(out or "")
    if failed or re.match(r"^\s*Exit code [1-9]", t):
        return True
    if is_kit(cls):
        return bool(KIT_REFUSED_RX.search(t))
    return bool(REFUSAL_RX.search(_first_line(t)))


def item_norm(text, n=160):
    """One refusal item as the rules compare it: its hashes, times, versions and temp paths aside. Other numbers stay: piece 1
    is not piece 3, I2 is not I4, and "3 failed" then "2 failed" is progress."""
    t = re.sub(r"/tmp/[\w./-]+", "<tmp>", str(text or ""))
    t = re.sub(r"\b[0-9a-f]{7,40}\b", "#", t)
    t = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z?|\b\d\d:\d\d(?::\d\d)?\b", "<time>", t)
    t = re.sub(r"\b(version|versions?|v|at|pid|port|pinned|pinned to|it is|now)\s*#?\d+\b", r"\1 #", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip().lower()[:n]


FIX_RX = re.compile(r"^\s*fix:\s*(.+)$", re.M)


def items_of(out, sig=""):
    """LG3: what a kit refusal asks, item by item (each `fix:` line, numbers, hashes and versions aside), so a refusal that
    shrank (one item fixed) is told from the same one again; its first line alone when it names none. The LOOP line the
    kit puts first is its verdict on the items, never one of them."""
    its = [item_norm(m.group(1)) for m in FIX_RX.finditer(str(out or "")) if not m.group(1).lstrip().startswith("LOOP")]
    its = list(dict.fromkeys(i for i in its if i))
    return its or ([sig] if sig else [])


def no_progress(sets):
    """LG3: the newest refusal (the last item set) repeats what the one before asked, with none of it fixed, or brings back
    an item an earlier refusal of the same run asked and a later one no longer did (fixed, then back). `sets`: oldest
    first, one per refusal in a row. A refusal whose items are new, or that dropped one, is done working: never a loop."""
    if len(sets) < 2:
        return False
    cur, prev = set(sets[-1]), set(sets[-2])
    if not cur:
        return False
    if prev and prev <= cur:
        return True
    gone = set().union(*[set(s) for s in sets[:-2]]) - prev if len(sets) > 2 else set()
    return bool(cur & gone)


def record(tool, ti=None, out="", failed=False, t=None, cmd=None, path=None, key=None):
    """One call as the guard keeps it (the hook builds it from the payload, the replay from a trace line)."""
    cmd = cmd if cmd is not None else command_of(tool, ti)
    path = path if path is not None else path_of(ti)
    cls = classify(tool, ti, cmd=cmd, path=path)
    if key is None:
        key = "%s:%s" % (tool, json.dumps(ti, sort_keys=True, ensure_ascii=False)[:4000] if isinstance(ti, dict) else cmd or path)
    out1 = _first_line(out)
    fail = failed_of(failed, out, cls) and "kit:kit:loop" not in cls     # reporting or deciding a loop is never part of one
    if re.match(r"^Exit code \d+$", out1):
        out1 = ""                                # failed, but what it said is not known (a trace kept only that header)
    sig = norm(out1) if fail else ""
    return {"t": float(t if t is not None else time.time()), "tool": str(tool or ""), "cls": cls, "key": key[:600],
            "fail": fail, "sig": sig, "items": items_of(out, sig) if fail and is_kit(cls) else [],
            "cmd": (cmd or path)[:150], "out": out1}


# --- the rules ----------------------------------------------------------------------------------------------------

def _evidence(calls):
    return ["%s %s%s" % (time.strftime("%H:%M:%S", time.gmtime(c["t"])), c["cmd"][:80] or c["cls"],
                         (" -> " + c["out"][:70]) if c.get("fail") and c.get("out") else "") for c in calls][-6:]


def detect(calls, merges=None, now=None):
    """The loop the newest call closes, or None: {kind, why, evidence, sig}. `calls`: oldest first (records); `merges`: the
    times the trunk was merged into the branch (epoch seconds)."""
    if not calls:
        return None
    last = calls[-1]
    # same call
    run = 1
    for c in reversed(calls[:-1]):
        if c["key"] != last["key"] or c["sig"] != last["sig"]:
            break
        run += 1
    if run >= SAME_CALL and last["cls"] != "wait":
        return {"kind": "same call", "why": "the same %s call, same input, %d times in a row" % (last["tool"], run),
                "evidence": _evidence(calls[-run:]), "sig": "call:" + norm(last["key"], 200)}
    # same refusal
    if last["fail"] and last["sig"] and last["cls"] != "read":
        recent = calls[-FAIL_WINDOW:]
        mc = main_cls(last["cls"])
        same = [c for c in recent if c["fail"] and c["sig"] == last["sig"] and main_cls(c["cls"]) == mc]
        mine = [c for c in recent if main_cls(c["cls"]) == mc]          # this command's own runs: a pass between ends it
        streak = 0
        for c in reversed(mine):
            if not (c["fail"] and c["sig"] == last["sig"]):
                break
            streak += 1
        board = mc.startswith("board:")
        tries = 0                                                      # refused, whatever the reason, no pass between
        for c in reversed(mine):
            if not c["fail"]:
                break
            tries += 1
        run_ = mine[-tries:] if tries else []
        # LG3: done refused for a new item each round, the part acting between, is done working as designed: the kit
        # command is a loop only when its refusal comes back with nothing of it fixed (NL1's same refusal, item by item),
        # or when it is refused KIT_REFUSALS times with nothing done between (a blind retry)
        acted = False
        if tries >= 2:
            first = next((i for i, c in enumerate(recent) if c is run_[0]), 0)
            acted = any(c["cls"] != "read" and main_cls(c["cls"]) != mc for c in recent[first:])
        if is_kit(mc) and not board and tries >= KIT_SAME_REFUSAL and no_progress(
                [c.get("items") or [c["sig"]] for c in run_]):
            same = run_[-2:]
            return {"kind": "same refusal", "why": "%s refused again with nothing of the last refusal fixed: %s" % (
                        mc, (same[-1].get("out") or "")[:90]),
                    "evidence": _evidence(same), "sig": "refusal:%s:%s" % (last["cls"], "|".join(sorted(last.get("items") or [last["sig"]])))}
        if is_kit(mc) and board and streak >= BOARD_SAME_REFUSAL:
            same = mine[-streak:]
            return {"kind": "same refusal", "why": "%s refused the same way %d times" % (mc, len(same)),
                    "evidence": _evidence(same), "sig": "refusal:%s:%s" % (last["cls"], last["sig"])}
        if is_kit(mc) and (board or not acted) and tries >= (BOARD_SAME_REFUSAL if board else KIT_REFUSALS):
            return {"kind": "refused again", "why": "%s refused %d times in a row%s" % (mc, tries, "" if acted else " with nothing done between"),
                    "evidence": _evidence(run_), "sig": "again:%s:%d" % (mc, int(run_[0]["t"]))}
        if not is_kit(mc) and len(same) >= SAME_FAIL:
            first = recent.index(same[-SAME_FAIL])
            between = recent[first:]
            if not any("edit:" in c["cls"] for c in between):
                return {"kind": "same refusal", "why": "%s failed the same way %d times, nothing edited between" % (last["cls"], len(same)),
                        "evidence": _evidence(same), "sig": "refusal:%s:%s" % (last["cls"], last["sig"])}
    # cycle: the actions (reads aside) end with a block repeated CYCLE_REPS times
    acts = [c for c in calls if c["cls"] != "read"]
    if acts and acts[-1] is last:
        toks = [c["cls"] for c in acts]                          # what is done, whatever its inputs and outcome
        for p in range(2, CYCLE_MAX + 1):
            n = p * CYCLE_REPS
            if len(toks) < n:
                break
            tail = toks[-n:]
            block = tail[:p]
            if len(set(block)) < 2 or any(tail[i] != block[i % p] for i in range(n)):
                continue
            if any("edit:" in b for b in block):
                continue                                         # an edit in each round: attempts, not a loop
            if not any(t.split(":")[0] in ("git", "kit", "board", "launch", "send") for b in block for t in b.split("+")):
                continue
            if not any(c["fail"] for c in acts[-n:]):
                continue                                         # every round passed: work that repeats, not a loop
            return {"kind": "cycle", "why": "%s, %d times round" % (" -> ".join(block), CYCLE_REPS),
                    "evidence": _evidence(acts[-n:]), "sig": "cycle:" + "|".join(block)}
    # trunk chase
    ms = sorted(set(merges or []))
    now = float(now if now is not None else last["t"])
    inside = [m for m in ms if now - TRUNK_MINUTES * 60 <= m <= now + 60]
    if len(inside) >= TRUNK_MERGES:
        return {"kind": "trunk chase", "why": "the trunk merged into this branch %d times in %d min" % (
                    len(inside), round((inside[-1] - inside[0]) / 60)),
                "evidence": ["merge of the trunk at %s" % time.strftime("%H:%M", time.gmtime(m)) for m in inside],
                "sig": "trunk:%d" % int(inside[0])}
    return None


def trunk_merges(root, minutes=TRUNK_MINUTES):
    """The times the trunk was merged into HEAD's branch in the last `minutes` (git, no network).

    Only merges that are not on the trunk itself count: another branch's "Merge origin/main into X" that landed on main
    comes back with main's history at the next merge, and is not this branch going round (CL64's false stop, 2026-12-04)."""
    rng = []
    for ref in ("origin/main", "origin/master", "origin/trunk", "main", "master", "trunk"):
        try:
            ok = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "-q", ref + "^{commit}"],
                                capture_output=True, text=True, timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        if ok:
            rng = [ref + "..HEAD"]
            break
    try:
        r = subprocess.run(["git", "-C", root, "log", "--merges", "--first-parent", "--since=%d.minutes" % (minutes + 5),
                            # signal: the call's own exit decides; the timeout only stops a `git log` that hangs (a hook has seconds)
                            "--format=%ct %s"] + rng, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return []
    # Only merges INTO this branch count: a part's origin/main goes stale (it merges main by URL), and once its branch
    # fast-forwards, other branches' "Merge origin/main into em5" sit on its first-parent line (orchestrator 6,
    # 2026-12-04: RF1, RG2, RED-EM2-3 all stopped on the same 11:45/11:56/12:07 merges of other branches).
    try:
        br = subprocess.run(["git", "-C", root, "rev-parse", "--abbrev-ref", "HEAD"],
                            capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        br = ""
    out = []
    for line in r.stdout.splitlines():
        ts, _, subj = line.partition(" ")
        if not (re.search(r"Merge (?:remote-tracking )?(?:branch )?'?" + TRUNK_RX, subj) and ts.isdigit()):
            continue
        into = re.search(r"\binto\s+'?([^\s']+)'?\s*(?:\(|$)", subj)
        if into and br and br != "HEAD" and into.group(1) != br:
            continue                                         # another branch's merge, come in with the trunk
        out.append(int(ts))
    return out


# --- the hook -----------------------------------------------------------------------------------------------------

ALLOWED_WHILE_STOPPED = re.compile(r"\.kit/(?:kit\.py\s+(?:loop|checkpoint|artifact|resume|ask|unreached)|end_session\.py|"
                                   r"web_takeover\.py|board_cli\.py\s+(?:get|reply))|^\s*git\s+(?:status|log|diff|push|fetch|branch)")


def _sid(data):
    return re.sub(r"[^\w.-]", "_", str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id") or "session"))


def state_path(root, data):
    return os.path.join(root, ".kit", "run", "loop", "%s.json" % _sid(data))


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path, st):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def post_of(root, data):
    """The step this session works on: KIT_POST, else what the activity hook recorded for it; '' when none (not a part)."""
    if os.environ.get("KIT_POST"):
        return os.environ["KIT_POST"]
    st = _load(os.path.join(root, ".kit", "run", "activity", _sid(data) + ".json"))
    return str(st.get("post") or "")


def _resp_text(data, ev):
    if ev == "PostToolUseFailure":
        e = data.get("error")
        return e if isinstance(e, str) else json.dumps(e)[:2000] if e is not None else ""
    r = data.get("tool_response")
    if isinstance(r, dict):
        for k in ("stdout", "output", "content", "text", "error", "stderr"):
            v = r.get(k)
            if isinstance(v, str) and v.strip():
                return v
            if isinstance(v, list):
                return " ".join(str(x.get("text") if isinstance(x, dict) else x) for x in v)[:2000]
        return ""
    return str(r or "")


def _resp_failed(data, ev):
    if ev == "PostToolUseFailure":
        return True
    r = data.get("tool_response")
    if isinstance(r, dict):
        if r.get("is_error") or r.get("isError") or r.get("interrupted"):
            return True
        code = r.get("exit_code", r.get("exitCode", r.get("returnCode")))
        return isinstance(code, int) and code != 0
    return False


def stop_line(post, det):
    return ("LOOP (%s): %s. Stop here, do not retry: run `python3 -I .kit/kit.py loop %s --kind \"%s\"` (it writes the kind and the evidence in "
            "your post, checkpoints and pushes your branch, and prints the one line for the orchestrator), make the calls it "
            "prints, and end your turn." % (det["kind"], det["why"], post, det["kind"]))


def say_line(det):
    return ("LOOP (%s): %s: it is not getting anywhere. Change the approach, or stop and say what blocks you." % (det["kind"], det["why"]))


def on_post(root, data, ev, claude=True):
    """PostToolUse / PostToolUseFailure: feed the call; a loop newly found is said (and, on a part, stops it)."""
    tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    name = str(data.get("tool_name") or tc.get("name") or "")
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else tc.get("args") if isinstance(tc.get("args"), dict) else {}
    if not name:
        return ""
    path = state_path(root, data)
    st = _load(path)
    calls = [c for c in st.get("calls") or [] if isinstance(c, dict)]
    rec = record(name, ti, _resp_text(data, ev), _resp_failed(data, ev))
    calls = (calls + [rec])[-WINDOW:]
    st["calls"] = calls
    merges = None
    if rec["cls"] != "read" and any(rec["cls"].startswith(p) for p in ("git:", "kit:")):
        merges = trunk_merges(root)
        st["merges"] = merges
    det = detect(calls, merges if merges is not None else st.get("merges") or [], now=rec["t"])
    msg = ""
    if det and det["sig"] not in (st.get("seen") or []):
        st["seen"] = ((st.get("seen") or []) + [det["sig"]])[-20:]
        post = post_of(root, data)
        det.update({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(rec["t"])), "post": post,
                    "session": str(data.get("session_id") or data.get("conversationId") or "")})
        st["found"] = det
        if post:
            st["stopped"] = True
            _save(os.path.join(root, ".kit", "run", "loop", "post-%s.json" % re.sub(r"[^\w.-]", "_", post)), det)
            msg = stop_line(post, det)
        else:
            msg = say_line(det)
        if not claude:
            st["pending"] = msg
    if st.get("stopped") and rec["cls"].startswith("kit:kit:loop") and not rec["fail"] and \
            re.search(r"--(?:kind|decide)\b", rec.get("cmd") or ""):    # OF1: a bare `kit.py loop` reads, reports nothing
        st["stopped"] = False                         # reported: the part may go on once the orchestrator answers
    _save(path, st)
    return msg


def breach_pre(root, data):
    """BL1 (R19, the owner 2026-12-05: "an agent that breaches a rule is stopped at once"): a part held for a breach makes
    only the calls that report it, until the orchestrator's decision reaches it (kit/breach.py)."""
    for d in (os.path.join(root, ".kit"), os.path.join(root, "kit"), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        if os.path.isfile(os.path.join(d, "breach.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            try:
                import breach  # noqa: E402
            except Exception:  # noqa: BLE001
                return ""
            tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
            name = str(data.get("tool_name") or tc.get("name") or "")
            ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else tc.get("args") if isinstance(tc.get("args"), dict) else {}
            return breach.hold_refusal(root, _sid(data), name, ti)
    return ""


def on_pre(root, data):
    """PreToolUse: a part stopped by a loop (or held for a breach, BL1) makes only the calls that report it."""
    held = breach_pre(root, data)
    if held:
        return held
    st = _load(state_path(root, data))
    if not st.get("stopped"):
        return ""
    tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    name = str(data.get("tool_name") or tc.get("name") or "")
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else tc.get("args") if isinstance(tc.get("args"), dict) else {}
    if name in READ_TOOLS or name in SEND_TOOLS or name == "ArtifactData":
        return ""
    if name in ("Bash", "run_command") and (ALLOWED_WHILE_STOPPED.search(command_of(name, ti))
                                             or classify(name, ti) == "read"):
        return ""
    f = st.get("found") or {}
    return ("Stopped by a loop (%s: %s). Report it first: `python3 -I .kit/kit.py loop %s --kind \"%s\"`, then end your turn; the "
            "orchestrator decides what comes next." % (f.get("kind"), f.get("why"), f.get("post") or "<post>", f.get("kind")))


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(data, dict) or os.environ.get("KIT_LOOP") == "0":
        return 0
    try:
        from kit_config import is_claude_payload, project_dir
        root, claude = project_dir(data), is_claude_payload(data)
    except Exception:  # noqa: BLE001
        root, claude = os.getcwd(), True
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    if ev == "PreToolUse":
        why = on_pre(root, data)
        if why:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": why}}))
        return 0
    if ev == "PostInvocation":                                    # agy: a line recorded at PostToolUse, injected once
        path = state_path(root, data)
        st = _load(path)
        msg = str(st.pop("pending", "") or "")
        if msg:
            _save(path, st)
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}, ensure_ascii=False))
        return 0
    if ev in ("PostToolUse", "PostToolUseFailure"):
        msg = on_post(root, data, ev, claude)
        if msg and claude:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": msg}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
