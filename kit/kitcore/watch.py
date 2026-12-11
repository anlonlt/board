"""kitcore.watch (OW1): a job's outcome watch: what later sessions must show once its work landed, read from each session's
transcript at its end, no model call, never a refusal (D8).

The owner, 2026-12-10, in the orchestrator's chat: `done` asks the job for its watch (a query over the sessions, which
sessions it applies to, how many, the pass mark), written on its post; the usage record at each session's end evaluates
the open watches (`usage.py`, the row's `watches`); resume prints only a failed watch, one line; a failure reopens that
item on its job (redo log linked); N passes close it silently.

A watch is one line of the form's `## watch`:
    first <Tool> <k> | role <part|orchestrator|any> | sessions <n> | pass <m> [| item <the piece it reopens>]
    no-breach <words of a breach kind> | role part | sessions 3 | pass 3
or `none: <why>`. `first TaskCreate 3`: the tool is called within the session's first 3 tool calls.
"""
import json
import re
import time

from kitcore import common

QUERIES = ("first", "no-breach")
ROLES = ("part", "orchestrator", "any")
MIRROR = ("origin/board-mirror", "board-mirror")
POSTS_DIR = "board/posts/"


def parse(text):
    """(watch, '') of a `## watch` line, (None, '') for `none: ...` or nothing, (None, why) when it does not read."""
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip("`")
    if not t or t.lower().startswith("none"):
        return None, ""
    parts = [x.strip() for x in t.split("|")]
    q = parts[0].split()
    if not q or q[0] not in QUERIES:
        return None, "watch: starts with %s: %r" % (" or ".join(QUERIES), parts[0][:60])
    w = {"query": parts[0], "role": "part", "sessions": 3, "pass": None}
    if q[0] == "first" and not (len(q) == 3 and q[2].isdigit()):
        return None, "watch: `first <Tool> <k>`, e.g. `first TaskCreate 3`"
    if q[0] == "no-breach" and len(q) < 2:
        return None, "watch: `no-breach <words of the breach kind>`"
    for p in parts[1:]:
        k, _, v = p.partition(" ")
        v = v.strip()
        if k == "role" and v in ROLES:
            w["role"] = v
        elif k == "item" and v:
            w["item"] = v
        elif k in ("sessions", "pass") and v.isdigit() and int(v) > 0:
            w[k] = int(v)
        else:
            return None, "watch: %r: `role part|orchestrator|any`, `sessions <n>`, `pass <m>`, `item <piece>`" % p
    w["pass"] = min(w["pass"] or w["sessions"], w["sessions"])
    return w, ""


def evaluate(w, calls, breaches=()):
    """True when this session shows what the watch asks. `calls`: the session's tool names in order."""
    q = w["query"].split()
    if q[0] == "first":
        return q[1] in list(calls)[:int(q[2])]
    words = " ".join(q[1:]).lower()
    return not any(words in str(b.get("kind") or "").lower() for b in breaches or ())


def applies(w, role):
    return w.get("role") in ("any", None) or w.get("role") == (role or "")


def open_watches(root, ref=None):
    """[(post id, watch)] from the board's git copy (git is the one source, D4): each post with a watch not yet closed."""
    out = []
    for r in ([ref] if ref else MIRROR):
        g = common.git("grep", "-l", '"watch"', r, "--", POSTS_DIR, cwd=root)
        if g.returncode not in (0, 1):
            continue
        for ln in g.stdout.splitlines():
            path = ln.split(":", 1)[1] if ln.startswith(r + ":") else ln
            s = common.git("show", "%s:%s" % (r, path), cwd=root)
            try:
                p = json.loads(s.stdout)
            except ValueError:
                continue
            w = p.get("watch") if isinstance(p, dict) else None
            if isinstance(w, dict) and w.get("query") and not w.get("closed"):
                out.append((str(p.get("id") or path.rsplit("/", 1)[-1][:-5]), w))
        return out
    return out


def results(root, transcript_calls, breaches, role, session_id, watches=None):
    """{post: True|False} of the open watches that apply to this session (the usage row's `watches`)."""
    out = {}
    for pid, w in open_watches(root) if watches is None else watches:
        if applies(w, role) and session_id != w.get("session"):       # the job's own session never counts for itself
            out[pid] = bool(evaluate(w, transcript_calls, breaches))
    return out


def tally(pid, w, rows):
    """{passes, fails, seen, state: open|passed|failed} of one watch over the usage rows recorded after it was set."""
    since = str(w.get("since") or "")
    seen = [r for r in rows if pid in (r.get("watches") or {}) and str(r.get("ended") or r.get("recorded_at") or "") >= since]
    seen = sorted(seen, key=lambda r: str(r.get("ended") or r.get("recorded_at") or ""))[:int(w.get("sessions") or 3)]
    passes = sum(1 for r in seen if r["watches"][pid])
    fails = len(seen) - passes
    n, need = int(w.get("sessions") or 3), int(w.get("pass") or w.get("sessions") or 3)
    state = "passed" if passes >= need else "failed" if n - fails < need else "open"
    return {"passes": passes, "fails": fails, "seen": len(seen), "state": state}


# signal: two weeks hold the next few sessions of a watch set at a job's Done; an older row is a job long landed
def usage_rows(root, days=14, today=None):
    """The usage rows of the last `days` days, from the kit-usage branch every clone fetches."""
    import datetime
    day = today or datetime.date.today()
    rows = []
    for i in range(days):
        d = (day - datetime.timedelta(days=i)).isoformat()
        r = common.git("show", "origin/kit-usage:usage/%s.jsonl" % d, cwd=root)
        for ln in r.stdout.splitlines() if r.returncode == 0 else ():
            try:
                rows.append(json.loads(ln))
            except ValueError:
                pass
    return rows


def failed_lines(posts, rows):
    """resume: one line a failed watch, nothing for one open or passed."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        w = (p or {}).get("watch") if isinstance(p, dict) else None
        if not isinstance(w, dict) or not w.get("query") or w.get("closed"):
            continue
        t = tally(pid, w, rows)
        if t["state"] == "failed":
            out.append("- Watch failed: %s's `%s` (%s sessions): %d of %d passed, the pass mark is %d; its item %s is open again"
                       % (pid, w["query"], w.get("role"), t["passes"], t["seen"], w.get("pass"), w.get("item") or "(the job)"))
    return out


def settle(posts, rows, write, reopen, redo, now=None):
    """What a tally decides, written once: a pass closes the watch silently; a failure closes it, reopens its item and
    writes a redo row. `write(pid, fields)`, `reopen(pid, item, why)`, `redo(row)`. -> [(post, state)] settled."""
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now if now is not None else time.time()))
    done = []
    for pid, p in sorted((posts or {}).items()):
        w = (p or {}).get("watch") if isinstance(p, dict) else None
        if not isinstance(w, dict) or not w.get("query") or w.get("closed"):
            continue
        t = tally(pid, w, rows)
        if t["state"] == "open":
            continue
        write(pid, {"watch": dict(w, closed=at, state=t["state"], passes=t["passes"], seen=t["seen"])})
        if t["state"] == "failed":
            why = "OW1: watch `%s` passed %d of %d sessions (pass mark %d)" % (w["query"], t["passes"], t["seen"], w.get("pass"))
            reopen(pid, w.get("item") or "OW1 watch: %s" % w["query"], why)
            redo({"step": pid, "redone": "watch", "fault": "its own", "kind": "watch failed", "why": why, "at": at,
                  "refusals": 1, "minutes": 0.0, "tokens": 0})
        done.append((pid, t["state"]))
    return done
