#!/usr/bin/env python3
"""ARCHIVED in P2.4 (brought forward from P4.2); P2.4b: kit/hooks/kit_loop.py's detect() is back as
kit/hooks/loop_kinds.py, which this replays (`--bars`). LG1: replay the real loops (and normal sessions) against the old loop guards and the new one; no model call.

Sources, each optional:
- session traces: a directory of <session_id>.jsonl, one tool call a line {"t","tool","k","e","o"} (read from the sessions'
  transcripts with list_events; `k` the command or path, `e` 1 when it failed or was refused, `o` its first line);
- the redo log (.board/memory/redo/*.jsonl): every command refused before it passed, with its refusals and minutes;
- git: the branches where the trunk was merged in again and again (`git log --all --merges`).

Old guards: the repeated-call breaker (8 identical calls in a row, kit_activity.py until LG1) and NL1's done loop (done
refused the same way twice). New: kit/hooks/loop_kinds.py's detect(). For each, whether it fires and when.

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

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # scripts/archive/ (P4.2)
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import loop_kinds as kit_loop  # noqa: E402  (P2.4b: kit_loop's detect, restored)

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
    # failed: read from the first line as the hook reads the whole output (the traces' own flag matched words anywhere)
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
        with open(p, encoding="utf-8") as fh:
            lines = fh.readlines()
        for line in lines:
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
        if h in seen or not re.search(r"Merge (?:remote-tracking )?(?:branch )?'?(?:origin/)?main\b", s):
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


BOARD_STOPS = [   # loops a person stopped on the board that no other source holds (orch3-map6-loop-stop-0352)
    {"source": "board", "id": "map6 (orchestrator's done)", "what": "the orchestrator's done refused MAP6 twice for the same open piece 6",
     "start": "2026-12-04T03:50:30Z", "noticed": "2026-12-04T03:52:00Z", "refusals": 2, "same": True},
]


def relaunches(root=ROOT, n=None, hours=None):
    """Steps launched again n times within `hours` (the redo log's launch rows)."""
    import loop_kinds as _k  # noqa: F401
    n = n or 2
    hours = hours or 24
    rows = []
    for p in sorted(glob.glob(os.path.join(root, ".board", "memory", "redo", "*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        with open(p, encoding="utf-8") as fh:
            lines = fh.readlines()
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("redone") == "launch":
                rows.append((r.get("step"), ts(r.get("at"))))
    out, by = [], collections.defaultdict(list)
    for step, t in rows:
        by[step].append(t)
    for step, tl in by.items():
        tl.sort()
        for i in range(len(tl) - n + 1):
            if tl[i + n - 1] - tl[i] <= hours * 3600:
                out.append({"step": step, "start": tl[i], "fires": tl[i + n - 1], "times": tl[i:i + n]})
                break
    return out


def corpus(root=ROOT, nl1_landed="2026-12-03T00:38:00Z"):
    """Every measured real loop with when a person noticed it (or it ended), and whether each guard fires by then.
    A loop: one command redone LOOP_REFUSALS+ times for one step (redo log), the trunk merged into one branch
    TRUNK_MERGES+ times within TRUNK_MINUTES (git), a step relaunched twice in a day (redo log), a stop a person wrote."""
    nl1 = ts(nl1_landed)
    out = []
    for e in redo_episodes(root):
        if e["refusals"] < 3:
            continue
        # the kit counts the step's refusals of one command across sessions: the third fires (at or before the pass)
        out.append({"source": "redo", "id": "%s %s" % (e["step"], e["cmd"]), "what": "%s refused %d times: %s" % (e["cmd"], e["refusals"], e["kind"]),
                    "start": e["start"], "noticed": e["end"], "new": e["end"], "new_kind": "refused again",
                    "old_breaker": None, "nl1": "did not stop it (landed before, refusals read differently)" if e["end"] > nl1 else "unknown (before NL1)"})
    for c in trunk_chases(root):
        out.append({"source": "git", "id": "%s trunk x%d" % (c["branch"], c["merges"]), "what": "the trunk merged into %s %d times in %d min" % (
                        c["branch"], c["merges"], round((c["end"] - c["start"]) / 60)),
                    "start": c["start"], "noticed": c["end"], "new": c["fires"], "new_kind": "trunk chase", "old_breaker": None, "nl1": None})
    for r in relaunches(root):
        out.append({"source": "redo", "id": "%s relaunch" % r["step"], "what": "%s launched again twice within a day" % r["step"],
                    "start": r["start"], "noticed": r["fires"], "new": r["fires"], "new_kind": "relaunch", "old_breaker": None, "nl1": None})
    for b in BOARD_STOPS:
        out.append({"source": "board", "id": b["id"], "what": b["what"], "start": ts(b["start"]), "noticed": ts(b["noticed"]),
                    "new": ts(b["start"]) if b.get("same") else None, "new_kind": "same refusal", "old_breaker": None,
                    "nl1": ts(b["start"]) if b.get("same") else None})
    for x in out:
        x["caught"] = bool(x.get("new")) and x["new"] <= x["noticed"] + 1
        x["nl1_caught"] = isinstance(x.get("nl1"), float) and x["nl1"] <= x["noticed"] + 1
    return sorted(out, key=lambda x: x["start"])


def replay_calls(calls_by_session, labels):
    """The committed, hashed calls (tests/data/lg1_calls.json.gz): the session-level guard on each session."""
    rows = []
    for sid, calls in sorted(calls_by_session.items()):
        lab = labels.get(sid) or {}
        recs = [dict(c, t=ts(c["t"]), cmd="", out="") for c in calls]
        acc, seen, fires = [], set(), []
        for r in recs:
            acc = (acc + [r])[-kit_loop.WINDOW:]
            det = kit_loop.detect(acc, None, now=r["t"])
            if det and det["sig"] not in seen:
                seen.add(det["sig"])
                fires.append(dict(det, at=r["t"]))
        rows.append({"session": sid, "loop": lab.get("loop"), "step": lab.get("step"), "calls": len(recs), "fires": fires,
                     "start": ts(lab.get("start")) if lab.get("start") else None,
                     "noticed": ts(lab.get("noticed")) if lab.get("noticed") else None})
    return rows


def build_calls(traces_dir, path=os.path.join(ROOT, "tests", "data", "lg1_calls.json.gz")):
    """The traces made into what the guard keeps of a call, inputs and refusals hashed (no command text in the repo)."""
    import gzip
    import hashlib
    h = lambda x: hashlib.sha1(x.encode("utf-8")).hexdigest()[:12] if x else ""  # noqa: E731
    out = {}
    for p in sorted(glob.glob(os.path.join(traces_dir, "session_*.jsonl"))):
        out[os.path.basename(p)[:-6]] = [{"t": iso(r["t"]), "tool": r["tool"], "cls": r["cls"], "key": h(r["key"]), "fail": r["fail"],
                                          "sig": h(r["sig"])} for r in map(_rec, read_trace(p))]
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    return len(out)


def load_calls(path=os.path.join(ROOT, "tests", "data", "lg1_calls.json.gz")):
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def load_labels(path=os.path.join(ROOT, "tests", "data", "lg1_labels.json")):
    with open(path, encoding="utf-8") as fh:
        return {k: v for k, v in json.load(fh).items() if not k.startswith("_")}


def bars(root=ROOT):
    """The step's bars, measured: real loops caught at or before noticed (new and old guards), and fires on normal sessions."""
    cs = corpus(root)
    sess = replay_calls(load_calls(), load_labels())
    normal = [r for r in sess if r["loop"] is False]
    return {"loops": len(cs), "caught": sum(x["caught"] for x in cs), "nl1": sum(x["nl1_caught"] for x in cs), "old_breaker": 0,
            "normal": len(normal), "normal_fired": sum(1 for r in normal if r["fires"]),
            "normal_fired_ids": [r["step"] for r in normal if r["fires"]],
            "missed": [x["id"] for x in cs if not x["caught"]],
            # the hook alone, inside one session (the kit's per-step count sees refusals made in other sessions too)
            "loop_sessions": len([r for r in sess if r["loop"]]),
            "loop_sessions_hook": sum(1 for r in sess if r["loop"] and any(r["noticed"] and f["at"] <= r["noticed"] + 1 for f in r["fires"]))}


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
    ap.add_argument("--corpus", action="store_true", help="every measured real loop and whether each guard catches it")
    ap.add_argument("--bars", action="store_true", help="the step's bars, measured")
    ap.add_argument("--build-calls", default="", help="a traces directory: rebuild tests/data/lg1_calls.json.gz from it")
    a = ap.parse_args(argv)
    labels = json.load(open(a.labels, encoding="utf-8")) if a.labels else {}
    if a.build_calls:
        print("calls of %d sessions written" % build_calls(a.build_calls))
        return 0
    if a.bars:
        print(json.dumps(bars(), indent=1))
        return 0
    if a.corpus:
        for x in corpus():
            print("%-6s %-38s %s noticed %s  new %s  nl1 %s" % (x["source"], x["id"][:38], iso(x["start"])[5:16], iso(x["noticed"])[5:16],
                  ("%s %s" % (iso(x["new"])[11:16], x["new_kind"])) if x["caught"] else "MISSED", "yes" if x["nl1_caught"] else "-"))
        return 0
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
