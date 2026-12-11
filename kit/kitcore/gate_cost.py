"""kitcore.gate_cost: what each gate of `land` and `done` costs against what it catches (`kit.py gates`).

GC1 (the owner, 2026-12-10: "measure what the gates cost against what they catch ... a gate that costs more than it
catches goes"). The records: every land's line in the clone's lands log (landing.write_record), and, for the time before
it, the runtimes' transcripts on this computer: each `kit.py land` and `kit.py done` a session ran, with what it printed.
A refusal is a catch when the branch got commits of its own after it and before it landed (the part fixed something);
it is a cost only when the same work landed unchanged (the gate was wrong). A gate with refusals and no catch is named
for deletion (R28: delete before you add). A git conflict is git's, never a gate.
"""
import glob
import json
import os
import re
import statistics
import time
import calendar

from kitcore import common

# the land refusals by gate: (kind, the text that says it); the first match wins
LAND_KINDS = (
    ("not a gate: conflict", r"NOT LANDED: conflict with"),
    ("trunk moved (re-merge)", r"moved (?:again )?(?:while it merged|during its second pass)"),
    ("suites red on the merged tree", r"fail on the merged tree|red merged and green"),
    ("suites cut (no SUMMARY)", r"stopped before its SUMMARY"),
    ("suites did not run", r"did not run on the merged tree|gave no answer"),
    ("trunk red already", r"the trunk is red already"),
    ("own check on the merged tree", r"its check|merged check|on the two together"),
    ("push refused", r"refused at the push|push to \S+ was refused|push was taken but"),
    ("review or hold", r"its review|held|redirect|milestone"),
    ("no suites named", r"no suites named"),
    ("permission or setup", r"permission|shallow|cannot fetch|is not there|names no branch|board cannot be read"),
    ("another land of the branch", r"another land of"),
)
LAND_LINE = re.compile(r"land (?:--branch )?(\S+?): (NOT LANDED[^\n]*|on [\w./-]+ at ([0-9a-f]{7,40})[^\n]*|not landed by this call[^\n]*)")
DONE_LINE = re.compile(r"^(OK: (\S+) is done|NOT READY: (\S+))", re.M)
FIX_LINE = re.compile(r"^  fix: ([^:\n]{1,40}):", re.M)
TRANSCRIPTS = ("~/.claude/projects",)


def _epoch(z):
    z = str(z or "")[:19]
    try:
        return calendar.timegm(time.strptime(z, "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def land_kind(line):
    for kind, pat in LAND_KINDS:
        if re.search(pat, line or ""):
            return kind
    return "other"


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
    return ""


# a command whose output is code or a test run, never a land: its "NOT LANDED" is a source line or a fixture's
A_RUN = re.compile(r"kit\.py (?:land|done)\b|\.output\b|/tasks/|\bland[^ ]*\.log\b")   # the run, or its output read back
NOT_A_RUN = re.compile(r"(?:^|[;&|(]\s*)(?:grep|rg|git grep|sed|cat|head|awk)\b[^;&|]*\.(?:py|md|json)\b|unittest|run_all_tests|"
                       r"pytest|\btest_\w+\.py")


def transcript_events(home=None, dirs=TRANSCRIPTS):
    """[{at, cmd: land|done, what, line, ...}] from every transcript here: what `kit.py land` and `kit.py done` printed,
    run in the foreground or read back from a background run's output; never a code grep or a test run's output."""
    evs = []
    for d in dirs:
        full = os.path.expanduser(d) if home is None else d.replace("~", home, 1)
        for f in glob.glob(os.path.join(full, "**", "*.jsonl"), recursive=True):
            cmds, at = {}, None
            try:
                fh = open(f, encoding="utf-8", errors="replace")
            except OSError:
                continue
            with fh:
                for raw in fh:
                    if "tool_use" not in raw:
                        continue
                    try:
                        row = json.loads(raw)
                    except ValueError:
                        continue
                    at = row.get("timestamp") or at              # a row with no time has its predecessor's
                    content = (row.get("message") or {}).get("content")
                    if not isinstance(content, list):
                        continue
                    for x in content:
                        if not isinstance(x, dict):
                            continue
                        if x.get("type") == "tool_use":
                            cmds[x.get("id")] = str((x.get("input") or {}).get("command") or "")
                        elif x.get("type") == "tool_result" and x.get("tool_use_id") in cmds:
                            c, t = cmds[x["tool_use_id"]], _text(x.get("content"))
                            if not A_RUN.search(c) or NOT_A_RUN.search(c) or ("LANDED" not in t and " at " not in t and "NOT READY" not in t
                                                       and "is done" not in t):
                                continue
                            evs += _events_of("land", t, at) + _events_of("done", t, at)
    out, last = [], {}
    for e in sorted(evs, key=lambda e: e["at"] or ""):
        if "%s" in e["line"] or '"' in e["line"]:
            continue                                      # a source line printed by a command the filter missed
        k = (e["cmd"], e["what"], e.get("sha") or e["line"][:80])
        t = _epoch(e["at"]) or 0
        if k in last and (e.get("sha") or t - last[k] < 900):
            continue                                      # the same result read twice (a subagent, a second tail)
        last[k] = t
        out.append(e)
    return out


def _events_of(cmd, text, at):
    out = []
    if cmd == "land":
        for m in LAND_LINE.finditer(text):
            line = m.group(2)
            out.append({"at": at, "cmd": "land", "what": m.group(1), "line": line[:300], "sha": m.group(3) or "",
                        "landed": line.startswith("on ")})
    else:
        for m in DONE_LINE.finditer(text):
            ok = bool(m.group(2))
            out.append({"at": at, "cmd": "done", "what": m.group(2) or m.group(3), "line": m.group(1), "landed": False,
                        "ok": ok, "kinds": [] if ok else sorted(set(k.strip() for k in FIX_LINE.findall(text)))})
    return out


def log_events(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                try:
                    r = json.loads(raw)
                except ValueError:
                    continue
                m = re.search(r" at ([0-9a-f]{7,40})", r.get("line") or "")
                out.append({"at": r.get("at"), "cmd": "land", "what": r.get("post") or r.get("branch") or r.get("what"),
                            "line": r.get("line") or "", "landed": bool(r.get("landed")), "sha": m.group(1) if m else "",
                            "seconds": r.get("seconds"), "done_at": r.get("done_at") or ""})
    except OSError:
        pass
    return out


def changed_between(root, sha, after, before):
    """True when the landed merge `sha` carries commits of the branch's own made after `after` and before `before`
    (epochs): the part changed its work after the refusal. None when it cannot be read here."""
    r = common.git("log", "--no-merges", "--format=%ct", "%s^1..%s^2" % (sha, sha), cwd=root)
    if r.returncode:
        return None
    ts = [int(x) for x in r.stdout.split() if x.isdigit()]
    return any(after <= x <= (before or x) for x in ts)


def measure(root=None, home=None, log=None, events=None):
    """{lands, refusals, gates: {kind: {refused, caught, cost_only, open, minutes}}, done: {...}, done_to_landed}."""
    root = root or common.root()
    if events is None:
        events = transcript_events(home) + (log_events(log) if log else [])
    events = sorted(events, key=lambda e: e.get("at") or "")
    lands = [e for e in events if e["cmd"] == "land"]
    landed = {}
    for e in lands:
        if e["landed"]:
            landed.setdefault(e["what"], e)
    gates, refusals = {}, 0
    for e in lands:
        if e["landed"] or "NOT LANDED" not in e["line"]:
            continue
        refusals += 1
        k = land_kind(e["line"])
        g = gates.setdefault(k, {"refused": 0, "caught": 0, "cost_only": 0, "open": 0, "minutes": 0.0, "whats": []})
        g["refused"] += 1
        g["whats"].append(e["what"])
        later = landed.get(e["what"])
        t0 = _epoch(e["at"])
        if not later or (_epoch(later["at"]) or 0) < (t0 or 0):
            g["open"] += 1
            continue
        t1 = _epoch(later["at"])
        g["minutes"] += max(0.0, ((t1 or 0) - (t0 or 0)) / 60.0)
        ch = changed_between(root, later["sha"], t0 or 0, t1) if later.get("sha") else None
        if ch:
            g["caught"] += 1
        else:
            g["cost_only"] += 1
    done = {}
    oks = {}
    for e in events:
        if e["cmd"] != "done":
            continue
        if e.get("ok"):
            oks.setdefault(e["what"], e["at"])
            continue
        for k in e.get("kinds") or ["?"]:
            d = done.setdefault(k, {"refused": 0, "whats": set()})
            d["refused"] += 1
            d["whats"].add(e["what"])
    waits = []
    for what, e in landed.items():
        t_done = _epoch(e.get("done_at")) or _epoch(oks.get(what))
        t_land = _epoch(e["at"])
        if t_done and t_land and t_land >= t_done:
            waits.append((t_land - t_done) / 60.0)
    return {"lands": len(landed), "refusals": refusals, "gates": gates,
            "done": {k: {"refused": v["refused"], "steps": len(v["whats"])} for k, v in done.items()},
            "done_to_landed": {"n": len(waits), "median_min": round(statistics.median(waits), 1) if waits else None}}


def verdict(g):
    """Keep a gate that caught at least as often as it held work that then landed unchanged; delete one that did not."""
    if g["cost_only"] > g["caught"]:
        return "costs more than it catches: delete it (R28)"
    if g["caught"]:
        return "catches more than it costs: keep"
    return "not enough landed to judge"


def gates_text(res):
    out = ["gates: %d land(s), %d refusal(s) (%.2f a land)%s" % (
        res["lands"], res["refusals"], res["refusals"] / res["lands"] if res["lands"] else float(res["refusals"]),
        ("; done to landed: median %s min over %d step(s)" % (res["done_to_landed"]["median_min"], res["done_to_landed"]["n"])
         if res["done_to_landed"]["n"] else "; done to landed: no step with both times recorded yet"))]
    for k, g in sorted(res["gates"].items(), key=lambda kv: -kv[1]["refused"]):
        if k.startswith("not a gate"):
            out.append("- %s: %d (git's, not a gate)" % (k, g["refused"]))
            continue
        out.append("- %s: %d refused, %d caught a real fault, %d landed unchanged (cost only), %d not landed yet; %.0f min "
                   "held; %s" % (k, g["refused"], g["caught"], g["cost_only"], g["open"], g["minutes"], verdict(g)))
    for k, d in sorted(res["done"].items(), key=lambda kv: -kv[1]["refused"]):
        out.append("- done's %s: %d refusal(s) over %d step(s)" % (k, d["refused"], d["steps"]))
    out.append("Read from: this clone's lands log and the transcripts on this computer (%s)." % ", ".join(TRANSCRIPTS))
    return "\n".join(out)
