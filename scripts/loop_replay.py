#!/usr/bin/env python3
"""LG1: replay the real loops (and normal sessions) against the old loop guards and the new one; no model call.

Sources, each optional:
- session traces: a directory of <session_id>.jsonl, one tool call a line {"t","tool","k","e","o"} (read from the sessions'
  transcripts with list_events; `k` the command or path, `e` 1 when it failed or was refused, `o` its first line);
- the redo log (.board/memory/redo/*.jsonl): every command refused before it passed, with its refusals and minutes;
- git: the branches where the trunk was merged in again and again (`git log --all --merges`).

Old guards: the repeated-call breaker (8 identical calls in a row, kit_activity.py until LG1) and NL1's done loop (done
refused the same way twice). New: kit/hooks/kit_loop.py's detect(). For each, whether it fires and when.

  python3 -I scripts/loop_replay.py --traces DIR [--labels FILE] [--json]

--labels: a JSON {session_id: {"loop": true|false, "noticed": "<ISO time a person noticed>", "what": "..."}} that says which
sessions hold a real loop (from the board's comments and the redo log) and which finished normally.
"""
import argparse
import collections
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit_loop  # noqa: E402

OLD_LOOP = 8


def ts(s):
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else ""


def read_trace(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("tool"):
                out.append(d)
    return sorted(out, key=lambda d: str(d.get("t") or ""))


def _rec(d):
    tool, k = str(d.get("tool")), str(d.get("k") or "")
    bash = tool in ("Bash", "run_command")
    ti = None
    if tool == "ArtifactData":                      # the trace says "<action> <collection> <doc_id> ..."
        w = k.split()
        ti = {"action": w[0] if w else "", "doc_id": w[2] if len(w) > 2 else ""}
    # failed: what the hook sees live, the output's first line (the traces' own flag matched words anywhere in 600 chars)
    return kit_loop.record(tool, ti, out=d.get("o") or "", failed=False, t=ts(d.get("t")),
                           cmd=k if bash else "", path=k if tool in kit_loop.EDIT_TOOLS else None, key="%s:%s" % (tool, k))


def old_breaker(trace):
    """kit_activity's breaker until LOOP: the same tool, same input, 8 times in a row (it only saw successful Bash/Edit/Write/
    send calls: a failed Bash call reaches PostToolUseFailure, which it was not wired to)."""
    n, prev = 0, None
    for d in trace:
        if d["tool"] not in ("Bash", "Edit", "Write", "MultiEdit", "mcp__claude-code-remote__send_message", "SendMessage"):
            continue
        if d["tool"] == "Bash" and d.get("e"):
            continue
        key = (d["tool"], d.get("k"))
        n = n + 1 if key == prev else 1
        prev = key
        if n == OLD_LOOP:
            return {"at": ts(d["t"]), "kind": "same call", "why": str(d.get("k"))[:80]}
    return None


def old_nl1(trace):
    """NL1: done refused with the same text twice (numbers aside)."""
    last = None
    for d in trace:
        if d["tool"] != "Bash" or not re.search(r"kit\.py\s+done\b", str(d.get("k"))) or not d.get("e"):
            if d["tool"] == "Bash" and re.search(r"kit\.py\s+done\b", str(d.get("k"))):
                last = None
            continue
        same = re.sub(r"\d+", "#", str(d.get("o") or ""))
        if same == last:
            return {"at": ts(d["t"]), "kind": "same refusal", "why": "done: " + str(d.get("o"))[:80]}
        last = same
    return None


def new_guard(trace, merges=None, all_fires=False):
    calls, seen, fires = [], set(), []
    ms = sorted(merges or [])
    for d in trace:
        r = _rec(d)
        calls = (calls + [r])[-kit_loop.WINDOW:]
        m = [x for x in ms if x <= r["t"] + 1]
        det = kit_loop.detect(calls, m, now=r["t"])
        if det and det["sig"] not in seen:
            seen.add(det["sig"])
            det["at"] = r["t"]
            fires.append(det)
            if not all_fires:
                break
    return fires


def redo_episodes(root=ROOT):
    """The redo log's refusals repeated before a pass: episodes {step, cmd, kind, refusals, start, end}."""
    out = []
    for p in sorted(glob.glob(os.path.join(root, ".board", "memory", "redo", "*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or not r.get("refusals"):
                continue
            end = ts(r.get("at"))
            out.append({"step": r.get("step"), "cmd": r.get("redone"), "kind": r.get("kind"), "refusals": int(r.get("refusals")),
                        "start": end - float(r.get("minutes") or 0) * 60, "end": end, "why": str(r.get("why") or "")[:90]})
    return out


def trunk_chases(root=ROOT, n=kit_loop.TRUNK_MERGES, minutes=kit_loop.TRUNK_MINUTES):
    """Branches where the trunk was merged in n times within `minutes` (all refs): {branch, merges, start, end}."""
    r = subprocess.run(["git", "-C", root, "log", "--all", "--merges", "--format=%H %ct %s"], capture_output=True, text=True)
    by, seen = collections.defaultdict(list), set()
    for line in r.stdout.splitlines():
        h, t, s = (line.split(" ", 2) + ["", ""])[:3]
        if h in seen or not re.search(r"Merge (?:remote-tracking branch )?'?(?:origin/)?main\b", s):
            continue
        seen.add(h)
        m = re.search(r"into (\S+)", s)
        by[m.group(1) if m else "main"].append(int(t))
    out = []
    for b, tl in by.items():
        if b == "main":
            continue
        tl.sort()
        i = 0
        while i < len(tl):
            j = i
            while j + 1 < len(tl) and tl[j + 1] - tl[j] <= minutes * 60:
                j += 1
            if j - i + 1 >= n:
                fire = tl[i + n - 1]
                out.append({"branch": b, "merges": j - i + 1, "start": tl[i], "end": tl[j], "fires": fire,
                            "times": tl[i:j + 1]})
            i = j + 1
    return sorted(out, key=lambda e: e["start"])


def replay(traces_dir, labels):
    rows = []
    for p in sorted(glob.glob(os.path.join(traces_dir, "*.jsonl"))):
        sid = os.path.basename(p)[:-6]
        tr = read_trace(p)
        if not tr:
            continue
        lab = labels.get(sid) or {}
        fires = new_guard(tr, all_fires=True)
        rows.append({"session": sid, "calls": len(tr), "start": ts(tr[0]["t"]), "end": ts(tr[-1]["t"]),
                     "loop": lab.get("loop"), "noticed": ts(lab.get("noticed")) if lab.get("noticed") else None,
                     "what": lab.get("what") or "", "old_breaker": old_breaker(tr), "old_nl1": old_nl1(tr), "new": fires})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--traces", default="")
    ap.add_argument("--labels", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    labels = json.load(open(a.labels, encoding="utf-8")) if a.labels else {}
    out = {"sessions": replay(a.traces, labels) if a.traces else [], "trunk_chases": trunk_chases(), "redo": redo_episodes()}
    if a.json:
        print(json.dumps(out, indent=1, default=str))
        return 0
    for r in out["sessions"]:
        f = r["new"][0] if r["new"] else None
        print("%s %s calls=%d loop=%s old8=%s nl1=%s new=%s%s" % (
            r["session"][-8:], iso(r["start"])[5:16], r["calls"], r["loop"],
            iso(r["old_breaker"]["at"])[11:16] if r["old_breaker"] else "-",
            iso(r["old_nl1"]["at"])[11:16] if r["old_nl1"] else "-",
            ("%s %s (%s)" % (iso(f["at"])[11:16], f["kind"], f["why"][:70])) if f else "-",
            (" +%d more" % (len(r["new"]) - 1)) if len(r["new"]) > 1 else ""))
    print("trunk chases: %d" % len(out["trunk_chases"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
