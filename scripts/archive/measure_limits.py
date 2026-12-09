#!/usr/bin/env python3
"""MS1: measure the kit's limits on real data, so each `measured:` source beside a limit can be recomputed.

Data, each read only (no board write, no model call):
  board   the board's local copy (.kit/board_data/board.db: posts and comments, refreshed from the Artifact or git)
  git     this repo's history, every branch (merges of the trunk, commits per step branch)
  usage   the usage ledger (branch kit-usage, usage/*.jsonl: one row a session, with its resume sizes and context peak)
  redo    the redo log (.board/memory/redo/*.jsonl: every command refused before it passed)
  suites  the test runner's timings (.kit/run/tests.json, written by scripts/run_all_tests.py)

    python3 scripts/measure_limits.py           # each measurement, with the limits it sources
    python3 scripts/measure_limits.py --json
"""
import collections
import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # scripts/archive/ (P4.2)


def _t(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00")[:32])
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def q(xs, p):
    """The p-quantile of xs (nearest rank), None when empty."""
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def dist(xs, nd=1):
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    r = lambda v: round(v, nd) if isinstance(v, float) else v  # noqa: E731
    return {"n": len(xs), "p50": r(q(xs, .5)), "p90": r(q(xs, .9)), "max": r(max(xs))}


def _git(*a, root=ROOT):
    # signal: git's own exit decides; the timeout only stops a git read that hangs
    return subprocess.run(["git"] + list(a), cwd=root, capture_output=True, text=True, timeout=120).stdout


# ---- readers ------------------------------------------------------------------------------------------------------
def board_docs(root=ROOT):
    """{collection: [doc]} from the board's local copy."""
    p = os.path.join(root, ".kit", "board_data", "board.db")
    out = collections.defaultdict(list)
    if not os.path.exists(p):
        return out
    c = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
    try:
        for coll, data in c.execute("select collection, data from docs where collection in ('posts','comments')"):
            try:
                out[coll].append(json.loads(data))
            except ValueError:
                pass
    finally:
        c.close()
    return out


def usage_rows(root=ROOT):
    rows = []
    names = _git("ls-tree", "-r", "--name-only", "origin/kit-usage", root=root).split()
    for f in names:
        for ln in _git("show", "origin/kit-usage:" + f, root=root).splitlines():
            try:
                rows.append(json.loads(ln))
            except ValueError:
                pass
    return rows


def redo_rows(root=ROOT):
    out = []
    for f in glob.glob(os.path.join(root, ".board", "memory", "redo", "*.jsonl")):
        with open(f, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        for ln in lines:
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("refusals") is not None:
                out.append(d)
    return out


# ---- measurements -------------------------------------------------------------------------------------------------
def m_resume(rows):
    """Bytes a `kit.py resume` prints, per call, by role (the usage ledger's per-session mean)."""
    by = collections.defaultdict(list)
    for r in rows:
        v = (r.get("commands") or {}).get("kit.py resume") or {}
        if v.get("n"):
            by[r.get("role") or "other"].append(v["chars"] / v["n"])
    allv = [x for xs in by.values() for x in xs]
    return {"limits": ["RESUME_MAX_BYTES"], "data": "usage ledger, %d sessions that ran resume" % len(allv),
            "all": dist(allv, 0), "by_role": {k: dist(v, 0) for k, v in by.items()}}


def m_context(rows):
    """Context peak (tokens) per session, by role: where the hand-over limits sit against real sessions."""
    by = collections.defaultdict(list)
    for r in rows:
        if r.get("context_peak"):
            by[r.get("role") or "other"].append(r["context_peak"])
    o = by.get("orchestrator") or []
    return {"limits": ["context_limit_k (orchestrator 380, clerk 80)", "ROLE_REREAD_BYTES"],
            "data": "usage ledger, %d sessions" % sum(len(v) for v in by.values()),
            "by_role": {k: dist(v, 0) for k, v in by.items()},
            "orchestrator_past_380k": "%d of %d" % (sum(1 for x in o if x > 380000), len(o))}


def m_messages(rows, docs):
    """Characters a session's chat message holds (usage ledger), and a comment on the board (agents vs the owner)."""
    per = [r["sent_chars"] / r["sent"] for r in rows if r.get("sent")]
    ag, ow = [], []
    for c in docs.get("comments", []):
        t = str(c.get("text") or "")
        if not t:
            continue
        (ow if str(c.get("from")) == "owner" else ag).append(len(t))
    return {"limits": ["message_chars", "done_message_chars", "MESSAGE_CEILING", "chat_answer_chars", "PROMPT_MAX"],
            "data": "usage ledger sent chars per message (%d sessions); board comments (%d)" % (len(per), len(ag) + len(ow)),
            "chat_msg_mean_per_session": dist(per, 0), "board_comment_agents": dist(ag, 0),
            "board_comment_owner": dist(ow, 0)}


def _steps(docs):
    return [p for p in docs.get("posts", []) if p.get("part") and p.get("train")]


def m_trains(docs):
    """Steps per train and days a train stays open (first step created to last step finished or touched)."""
    tr = collections.defaultdict(list)
    for p in _steps(docs):
        tr[p["train"]].append(p)
    n, days = [], []
    for v in tr.values():
        cr = [x for x in (_t(p.get("created_at")) for p in v) if x]
        end = [x for x in (_t(p.get("completed_at") or p.get("updated_at")) for p in v) if x]
        n.append(len(v))
        if cr and end and len(v) > 1:
            days.append((max(end) - min(cr)).total_seconds() / 86400)
    big = sorted(((len(v), k) for k, v in tr.items()), reverse=True)[:4]
    return {"limits": ["TRAIN_MAX_STEPS", "TRAIN_MAX_DAYS"], "data": "board, %d trains" % len(tr),
            "steps": dist(n, 0), "days_open": dist(days), "largest": ["%s %d" % (k, c) for c, k in big],
            "trains_over_12_steps": sum(1 for x in n if x > 12), "trains_over_4_days": sum(1 for x in days if x > 4)}


def m_pieces(docs):
    """Pieces (subtasks) per step: where a step holds several jobs."""
    xs = [len(p.get("subtasks") or []) for p in _steps(docs)]
    with_p = [x for x in xs if x]
    return {"limits": ["SPLIT_MAX_PIECES"], "data": "board, %d steps (%d with pieces)" % (len(xs), len(with_p)),
            "pieces": dist(with_p, 0), "over_6": sum(1 for x in with_p if x > 6)}


def m_bodies(docs):
    xs = [len(str(p.get("body") or "")) for p in _steps(docs) if p.get("body")]
    return {"limits": ["post_body_max"], "data": "board, %d step posts with a body" % len(xs), "chars": dist(xs, 0),
            "over_1500": sum(1 for x in xs if x > 1500)}


def m_board_gaps(docs):
    """Minutes between consecutive board events (a post or a comment written), in active stretches (< 6 h apart)."""
    ts = []
    for coll in ("posts", "comments"):
        for d in docs.get(coll, []):
            for k in ("created_at", "updated_at", "completed_at", "claimed_at", "launched_at"):
                x = _t(d.get(k))
                if x:
                    ts.append(x)
    ts.sort()
    gaps = [(b - a).total_seconds() / 60 for a, b in zip(ts, ts[1:])]
    act = [g for g in gaps if g < 360]
    return {"limits": ["DEFAULT_MAX_AGE_MIN (brief age 15)", "fresh_min", "CLAIM_MIN", "LEADER_TTL_MIN"],
            "data": "board, %d timestamps" % len(ts), "active_gap_min": dist(act),
            "share_of_15min_windows_with_a_change": round(sum(1 for g in act if g <= 15) / max(1, len(act)), 2)}


def m_step_quiet(root=ROOT):
    """Hours a step's branch goes with no commit while it is worked (consecutive commits, same branch, < 7 days)."""
    out = _git("log", "--all", "--no-merges", "--format=%ct %s", "--since=2026-11-20", root=root)
    gaps, last = [], {}
    rx = re.compile(r"^(checkpoint|wip)\((?P<s>[^)]+)\)", re.I)
    for ln in reversed(out.splitlines()):
        p = ln.split(" ", 1)
        if len(p) < 2:
            continue
        m = rx.match(p[1])
        if not m:
            continue
        t, s = int(p[0]), m.group("s")
        if s in last and 0 < t - last[s] < 7 * 86400:
            gaps.append((t - last[s]) / 3600)
        last[s] = t
    return {"limits": ["STALE_STEP_HOURS", "CLAIM_MIN"], "data": "git, %d checkpoint gaps on step branches" % len(gaps),
            "hours": dist(gaps, 2), "over_24h": sum(1 for g in gaps if g > 24)}


def m_trunk_merges(root=ROOT):
    """Merges of the trunk into one branch within 120 minutes: the most any branch did, and how many did 3 or more."""
    out = _git("log", "--all", "--merges", "--format=%ct|%s", root=root)
    by = collections.defaultdict(list)
    rx = re.compile(r"Merge (?:remote-tracking )?branch '(?:origin/)?main' into (\S+)|Merge main into (\S+)")
    for ln in out.splitlines():
        t, _, s = ln.partition("|")
        m = rx.search(s)
        if m:
            by[m.group(1) or m.group(2)].append(int(t))
    peak = {}
    for b, ts in by.items():
        ts.sort()
        peak[b] = max(sum(1 for y in ts if 0 <= y - x <= 7200) for x in ts)
    return {"limits": ["TRUNK_MERGES", "TRUNK_MINUTES"], "data": "git, %d branches that merged the trunk" % len(by),
            "most_in_120min": dist(list(peak.values()), 0), "branches_3_or_more": sum(1 for v in peak.values() if v >= 3)}


def m_redo(rows):
    xs = [int(r.get("refusals") or 0) for r in rows]
    return {"limits": ["REDO_RAISE", "LOOP_REFUSALS", "KIT_REFUSALS", "KIT_SAME_REFUSAL"],
            "data": "redo log, %d episodes" % len(xs), "refusals": dist(xs, 0),
            "episodes_3_or_more": sum(1 for x in xs if x >= 3), "episodes_2_or_more": sum(1 for x in xs if x >= 2)}


def m_suites(root=ROOT):
    try:
        with open(os.path.join(root, ".kit", "run", "tests.json"), encoding="utf-8") as fh:
            memo = json.load(fh)
    except (OSError, ValueError):
        memo = {}
    xs = [float(v.get("seconds")) for v in memo.values() if isinstance(v, dict) and v.get("seconds") is not None]
    return {"limits": ["SUITE_LIMIT", "SUITE_MAX_S", "check_timeout_s"], "data": "test runner, %d suites timed" % len(xs),
            "seconds": dist(xs), "over_600": sum(1 for x in xs if x > 600), "total": round(sum(xs))}


def measure(root=ROOT):
    docs, rows = board_docs(root), usage_rows(root)
    return {"resume": m_resume(rows), "context": m_context(rows), "messages": m_messages(rows, docs),
            "trains": m_trains(docs), "pieces": m_pieces(docs), "bodies": m_bodies(docs),
            "board_gaps": m_board_gaps(docs), "step_quiet": m_step_quiet(root), "trunk_merges": m_trunk_merges(root),
            "redo": m_redo(redo_rows(root)), "suites": m_suites(root)}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    rep = measure()
    if "--json" in a:
        print(json.dumps(rep, indent=1))
        return 0
    for k, v in rep.items():
        print("## %s: %s  (sources %s)" % (k, v.pop("data"), ", ".join(v.pop("limits"))))
        for kk, vv in v.items():
            print("  %s: %s" % (kk, vv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
