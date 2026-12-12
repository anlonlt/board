"""kitcore.runtime_posts (R1j): what a runtime keeps to itself becomes a post, and its gaps are named.

A question tool's question (N1), a timer (N3), the connectors a project denies (O2), and the kit's verbs by runtime
(O5)."""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from kitcore import state as _state

# signal: DESIGN-PRINCIPLES § 12's Default: the owner's tap decides at any time; a day only bounds how long a step
# waits before the recommended option applies by itself (config kit.questions.default_hours)
QUESTION_HOURS = 24                 # N1: a question's default applies a day later unless config kit.questions.default_hours
RECOMMENDED = re.compile(r"\s*\((?:recommended|default)\)\s*$", re.I)


# named parts of the question lines, what a test compares (D21: its own facts, never a copy of the sentence)
SEVERAL = "Several may apply"
ANSWERED = "answered **%s**"
DEFAULT_APPLIES = "no answer: the default applies,"
OPEN_DEFAULT = "open, default"

def _now(now=None):
    """`now` as an aware datetime: given as one, as epoch seconds or as an ISO text (callers differ); else the clock."""
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    if isinstance(now, (int, float)) and not isinstance(now, bool):
        return datetime.fromtimestamp(now, timezone.utc)
    if isinstance(now, str) and now.strip():
        try:
            return _now(datetime.fromisoformat(now.strip().replace("Z", "+00:00")))
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _z(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _key(*parts):
    return hashlib.sha1("\x1f".join(str(p or "") for p in parts).encode("utf-8")).hexdigest()[:8]


def _slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")[:n].strip("-") or "x"


# ---------------------------------------------------------------- N1: a question tool's question becomes a post

def questions_of(tool_input):
    """The questions of one AskUserQuestion call, each {question, header, options: [label], default, descriptions,
    multi}: the first option marked "(Recommended)" is the default, else the first option."""
    out = []
    for q in (tool_input or {}).get("questions") or []:
        if not isinstance(q, dict) or not str(q.get("question") or "").strip():
            continue
        labels, notes, dflt = [], [], ""
        for o in q.get("options") or []:
            raw = str((o or {}).get("label") if isinstance(o, dict) else o or "").strip()
            if not raw:
                continue
            label = RECOMMENDED.sub("", raw).strip() or raw
            if not dflt and RECOMMENDED.search(raw):
                dflt = label
            labels.append(label)
            notes.append(str((o or {}).get("description") or "").strip() if isinstance(o, dict) else "")
        # signal: a choice needs two options; one is no question
        if len(labels) < 2:
            continue
        out.append({"question": str(q["question"]).strip(), "header": str(q.get("header") or "").strip(),
                    "options": labels, "default": dflt or labels[0], "descriptions": notes,
                    "multi": bool(q.get("multiSelect"))})
    return out


def question_posts(tool_input, step, train="", session="", hours=QUESTION_HOURS, now=None):
    """[(post id, doc)]: one question post per question of the call, under the step (`parent`, so CL17's
    waits_on_owner holds the step on it), its options as the post's choices, its default and deadline. The id comes
    from the step, the session and the question, so the same question asked again is the same post."""
    t = _now(now)
    out = []
    for q in questions_of(tool_input):
        lines = [q["question"], ""]
        lines += ["- **%s**%s" % (o, (": " + d) if d else "") for o, d in zip(q["options"], q["descriptions"])]
        lines += ["", "Asked by the part of `%s` with its question tool (it cannot show you a dialog). One tap answers; "
                  "without one, **%s** applies at the deadline." % (step, q["default"])]
        if q["multi"]:
            lines.append(SEVERAL + ": say which under the post.")
        doc = {"title": q["question"][:200], "body": "\n".join(lines), "kind": "question", "column": "question",
               "options": q["options"], "default_option": q["default"],
               "deadline": _z(t + timedelta(hours=float(hours or QUESTION_HOURS))), "status": "open", "priority": 1,
               "from": "part", "parent": step, "source": "AskUserQuestion", "created_at": _z(t)}
        if train:
            doc["train"] = train
        if session:
            doc["session_id"] = session
        out.append(("q-%s-%s" % (_slug(q["header"] or q["question"], 24), _key(step, session, q["question"])), doc))
    return out


def refusal_text(filed):
    """What the part reads when its question tool is refused: the posts, and that it goes on with the default."""
    ids = ", ".join("`%s` (default: %s)" % (pid, doc["default_option"]) for pid, doc in filed)
    return ("FILED (N1): no one can answer a dialog in this session, so your question is on the board as %s, under "
            "your step. Go on with the default now; the owner's tap reaches you, or your step's next session through "
            "its brief (`kit.py resume --role part`). Do not ask it again." % ids)


def answer_comment(tool_input, tool_response, step, session="", now=None):
    """(comment id, doc) for a question the owner answered in the session's own dialog, recorded once on the step
    (the id comes from the step, the session and the questions); None when the response holds no answer."""
    ans = _answers(tool_response)
    if not ans:
        return None
    qs = [q["question"] for q in questions_of(tool_input)] or list(ans)
    text = "\n".join("- %s: **%s**" % (q, ans.get(q, "")) for q in qs if ans.get(q))
    if not text:
        text = "\n".join("- %s: **%s**" % kv for kv in ans.items())
    doc = {"post_id": step, "from": "owner", "answer": "; ".join(v for v in ans.values() if v),
           "text": "Answered in the session's dialog (AskUserQuestion):\n" + text, "source": "AskUserQuestion",
           "created_at": _z(_now(now)), "read": True}
    if session:
        doc["session_id"] = session
    return ("ans-%s" % _key(step, session, json.dumps(qs)), doc)


def _answers(resp):
    """{question: answer} from AskUserQuestion's response (its `answers` map, or a JSON text holding one)."""
    if isinstance(resp, str):
        try:
            resp = json.loads(resp)
        except ValueError:
            return {}
    if not isinstance(resp, dict):
        return {}
    a = resp.get("answers")
    if isinstance(a, dict):
        return {str(k): ", ".join(v) if isinstance(v, list) else str(v) for k, v in a.items() if v}
    return {}


def answer_of(qid, comments):
    """The owner's latest answer under question `qid` ('' : none yet)."""
    got = sorted((str(c.get("created_at") or ""), str(c.get("answer"))) for c in (comments or {}).values()
                 if isinstance(c, dict) and c.get("post_id") == qid and c.get("answer"))
    return got[-1][1] if got else ""


def step_question_lines(posts, comments, step, now=None):
    """The questions filed under a step (N1): each with the owner's answer, or open with its default and when it
    applies. A successor reads them in its brief, so an answer outlives the session that asked."""
    out = []
    for qid, q in sorted((posts or {}).items()):
        if not isinstance(q, dict) or q.get("removed") or q.get("parent") != step or q.get("kind") != "question":
            continue
        a = answer_of(qid, comments) or str(q.get("answer") or "")
        if a:
            out.append(("- `%s` %s: " + ANSWERED + ": act on it") % (qid, _short(q.get("title")), _short(a, 80)))
        else:
            due = str(q.get("deadline") or "")
            past = due and due <= _z(_now(now))
            out.append("- `%s` %s: %s **%s**%s" % (qid, _short(q.get("title")), DEFAULT_APPLIES
                       if past else OPEN_DEFAULT, _short(q.get("default_option"), 60), "" if past else " at " + due))
    return out


def _short(s, n=100):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


# ---------------------------------------------------------------- N3: a timer becomes a Default post

TIMER_TOOLS = ("ScheduleWakeup", "CronCreate", "CronDelete", "mcp__claude-code-remote__create_trigger",
               "mcp__claude-code-remote__update_trigger", "mcp__claude-code-remote__fire_trigger")


def _base(tool):
    return str(tool or "").rsplit("__", 1)[-1]


def timer_post(tool, tool_input, session, owner_post="_orchestrator", now=None, tool_response=None, hook_session=""):
    """(post id, doc or None, close?): a timer set (ScheduleWakeup, CronCreate, a remote trigger) is one Default post:
    what it does, when, the session that owns it; the same timer set again is the same post (its due time moved). A
    cancel (CronDelete, ScheduleWakeup stop) closes it. None when the call sets nothing the kit can name."""
    ti, b, t = tool_input or {}, _base(tool), _now(now)
    if b == "ScheduleWakeup":
        what = str(ti.get("prompt") or "").strip()
        pid = "t-%s" % _key(session, "wakeup")             # a session has one pending wakeup: each call replaces it
        if ti.get("stop"):
            return pid, None, True
        try:
            due = _z(t + timedelta(seconds=float(ti.get("delaySeconds") or 0)))
        except (TypeError, ValueError):
            return None
        why = str(ti.get("reason") or "").strip()
        return pid, _timer_doc("Wakeup: " + (why or _short(what, 80)), what, due, session, owner_post, b, t, why=why,
                               hook_session=hook_session), False
    if b == "CronDelete":
        cid = str(ti.get("id") or ti.get("job_id") or ti.get("jobId") or "").strip()
        return ("t-%s" % _key(session, "cron", cid), None, True) if cid else None
    if b == "CronCreate":
        cron = str(ti.get("cron") or ti.get("schedule") or "").strip()
        what = str(ti.get("prompt") or "").strip()
        cid = _job_id(tool_response) or _key(cron, what)
        if not (cron or what):
            return None
        return ("t-%s" % _key(session, "cron", cid),
                _timer_doc("Scheduled: " + _short(what, 80), what, cron, session, owner_post, b, t, job=cid,
                           hook_session=hook_session), False)
    if b in ("create_trigger", "update_trigger"):
        what = str(ti.get("prompt") or ti.get("name") or ti.get("description") or "").strip()
        when = str(ti.get("cron_expression") or ti.get("cron") or ti.get("run_at") or ti.get("schedule") or "").strip()
        tid = str(ti.get("trigger_id") or ti.get("id") or _job_id(tool_response) or _key(when, what))
        if not (what or when):
            return None
        return ("t-%s" % _key("trigger", tid), _timer_doc("Trigger: " + _short(what or tid, 80), what, when, session,
                                                          owner_post, b, t, job=tid, hook_session=hook_session), False)
    return None


def _job_id(resp):
    """The job id a scheduling tool returned: its JSON's id field, or "job <id>" / "id: <id>" in its text ('' : none)."""
    if isinstance(resp, str):
        try:
            return _job_id(json.loads(resp))
        except ValueError:
            pass
        m = re.search(r"\b(?:job(?:[ _-]?id)?|id)\s*[:=#]?\s*[\"'`]?([A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)", resp, re.I)
        return m.group(1) if m else ""
    if isinstance(resp, dict):
        return str(resp.get("id") or resp.get("job_id") or resp.get("jobId") or resp.get("trigger_id") or "")
    return ""


def _timer_doc(title, what, due, session, owner_post, tool, t, why="", job="", hook_session=""):
    body = ["**What it does:** %s" % (what or "(no prompt)"), "**When:** %s" % due,
            "**Owned by session:** `%s`" % (session or "?")]
    if why:
        body.append("**Why:** " + why)
    body.append("It runs by itself at its time in the session that set it. That session gone, whoever takes over re-arms "
                "it from here (`kit.py resume` lists it).")
    doc = {"title": title[:200], "body": "\n\n".join(body), "kind": "timer", "column": "info", "status": "open",
           "default_option": what[:300] or title, "deadline": due, "due": due, "session_id": session,
           "parent": owner_post, "source": tool, "from": "hook", "created_at": _z(t), "updated_at": _z(t)}
    if job:
        doc["job"] = job
    if hook_session and hook_session != session:
        doc["hook_session"] = hook_session            # the hook's own id beside whoami's (web: session_<id>)
    return doc


def close_targets(posts, tool, tool_input, session):
    """N3: the open timer posts a cancel closes: a CronDelete's job (by the post's `job`, whatever id its CronCreate
    got), else the post the cancel's own key names."""
    ti, b = tool_input or {}, _base(tool)
    if b == "CronDelete":
        cid = str(ti.get("id") or ti.get("job_id") or ti.get("jobId") or "").strip()
        hit = [pid for pid, p in _open_timers(posts) if cid and str(p.get("job") or "") == cid]
        return hit or (["t-%s" % _key(session, "cron", cid)] if cid else [])
    if b == "ScheduleWakeup" and ti.get("stop"):
        return ["t-%s" % _key(session, "wakeup")]
    return []


def session_end_targets(posts, sessions):
    """N3: a session that ends cleanly takes its wakeups with it (a wakeup lives in its session; a crash leaves the post
    open, and resume names it to re-arm). `sessions`: the ids that session goes by."""
    ids = {str(x) for x in sessions or () if x}
    return [pid for pid, p in _open_timers(posts) if p.get("source") == "ScheduleWakeup"
            and ids & {str(p.get("session_id") or ""), str(p.get("hook_session") or "")}]


def _open_timers(posts):
    return [(pid, p) for pid, p in sorted((posts or {}).items()) if isinstance(p, dict) and p.get("kind") == "timer"
            and not p.get("removed") and str(_state.row_status(p) or "open") == "open"]


def due_timer_lines(posts, now=None):
    """The timers whose time has come (a fixed time at or before now), for `resume`. A wakeup is not listed: it fires
    by itself in its session (a gone session's wakeup is an orphan, below)."""
    n = _z(_now(now))
    return ["- `%s` %s (due %s, session `%s`)" % (pid, _short(p.get("title")), p.get("due"), p.get("session_id") or "?")
            for pid, p in _open_timers(posts) if p.get("source") != "ScheduleWakeup"
            and re.match(r"\d{4}-\d\d-\d\dT", str(p.get("due") or "")) and str(p["due"]) <= n]


def _ids(p):
    return {str(p.get("session_id") or ""), str(p.get("hook_session") or "")} - {""}


def orphan_timer_lines(posts, me, alive=None):
    """N3: the open timers another session set. `alive` (the live session ids, when this runtime can list them): those
    whose session is not among them are gone, to re-arm. `alive` None (no list here): each is named with its session,
    to re-arm only once that session is seen gone, never blindly (two copies would run)."""
    mine = {str(x) for x in ([me] if isinstance(me, str) else (me or ())) if x}
    live = None if alive is None else {str(x) for x in alive} | mine
    out = []
    for pid, p in _open_timers(posts):
        ids = _ids(p)
        if ids & mine:
            continue
        if live is None:
            out.append("- `%s` %s: %s, set by session `%s`: if that session is gone, re-arm it with the same prompt" % (
                pid, _short(p.get("title")), p.get("due"), p.get("session_id") or "?"))
        elif not ids & live:
            out.append("- `%s` %s: %s, set by session `%s` (gone): re-arm it with the same prompt" % (
                pid, _short(p.get("title")), p.get("due"), p.get("session_id") or "?"))
    return out


# ---------------------------------------------------------------- O2: the connectors a project denies

KIT_SERVERS = ("claude-code-remote", "claude-artifacts", "board-kit")    # the kit's own: never denied


def server_of(tool):
    """The MCP server a tool name belongs to, as Claude Code's deniedMcpServers names it: `mcp__claude_ai_Google_Drive__x`
    -> "claude.ai Google Drive"; `mcp__easel__chart` -> "easel"; '' for a built-in tool."""
    t = str(tool or "")
    m = re.match(r"^mcp__(.+?)__[^_].*$", t) or re.match(r"^mcp__(.+?)(?:__\*?)?$", t)   # a tool, or a bare server
    if not m:
        return ""
    s = m.group(1)
    return "claude.ai " + s[len("claude_ai_"):].replace("_", " ") if s.startswith("claude_ai_") else s


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def deny_candidates(session_tools, used_words=()):
    """Step 0's survey: the connector servers this session has (its recorded tools) that the project never uses, by
    name: a server is kept when a word the project uses (a source route's connector words, an MCP reader, an allowed
    tool) names it. The kit's own servers are never denied."""
    used = [_norm(w) for w in used_words or () if _norm(w)]
    out = []
    for srv in sorted({server_of(t) for t in session_tools or ()} - {""}):
        n = _norm(srv)
        if any(_norm(k) in n for k in KIT_SERVERS) or any(u in n or n.endswith(u) for u in used):
            continue
        out.append(srv)
    return out


def merge_deny(settings, names, before=()):
    """Claude Code's settings with `deniedMcpServers` holding each name, the project's own entries kept, none doubled;
    an entry the kit wrote before (`before`) and no longer names is taken out. How many entries changed."""
    cur = settings.setdefault("deniedMcpServers", [])
    keep = set(names or ())
    gone = [e for e in cur if str(e.get("serverName") if isinstance(e, dict) else e) in set(before or ()) - keep]
    for e in gone:
        cur.remove(e)
    have = {str(e.get("serverName") if isinstance(e, dict) else e) for e in cur}
    added = len(gone)
    for n in names or ():
        if n and n not in have:
            cur.append({"serverName": n})
            have.add(n)
            added += 1
    if not cur:
        settings.pop("deniedMcpServers", None)
    return added


# ---------------------------------------------------------------- O5: the kit's verbs by runtime, each gap named

RUNTIMES = ("web", "cli", "agy")
# (verb or hook:event, runtime) -> how that runtime does it without the tool, or why it does not need it. A gap with no
# line here fails tests/test_r1j_runtime_parity.py: a feature on one platform never lacks an equivalent silently.
EQUIVALENTS = {
    ("board", "cli"): "equivalent: .kit/board_cli.py against the local board (board_io local_http)",
    ("board", "agy"): "equivalent: .kit/board_cli.py against the local board (board_io local_http)",
    ("declare", "cli"): "equivalent: the local board server's page (no Artifact page to declare)",
    ("declare", "agy"): "equivalent: the local board server's page (no Artifact page to declare)",
    ("create_session", "cli"): "equivalent: `claude --bg` (PLATFORM_RULES launcher claude_bg)",
    ("ask", "agy"): "equivalent: `kit.py ask`, a question post (N1 files Claude Code's dialog questions the same way)",
    ("scheduled", "agy"): "reason: agy has no timer tool; timers set elsewhere are Default posts every runtime reads in "
                          "`resume` (N3)",
    ("hook:PostToolUseFailure", "agy"): "reason: agy has no failure event; observe.py reads a failed call at PostToolUse",
    ("hook:UserPromptSubmit", "agy"): "equivalent: PreInvocation (the same rows run there)",
    ("hook:SessionEnd", "agy"): "equivalent: Stop (save_on_stop.py saves and pushes there)",
    ("hook:PreCompact", "agy"): "reason: agy has no compaction event; save_on_stop.py saves at its Stop",
    ("hook:PreInvocation", "web"): "equivalent: UserPromptSubmit", ("hook:PreInvocation", "cli"): "equivalent: UserPromptSubmit",
    ("hook:PostInvocation", "web"): "equivalent: PostToolUse and Stop (Claude Code injects context at each)",
    ("hook:PostInvocation", "cli"): "equivalent: PostToolUse and Stop (Claude Code injects context at each)",
    ("feature:mcp_link_reader", "cli"): "equivalent: the session's own connector or a source route "
                                        "(kitcore._map_sources: connector, cli, browser, owner)",
    ("feature:mcp_link_reader", "agy"): "equivalent: a source route (kitcore._map_sources: cli, browser, owner)",
}
# features that are not a tool verb nor a hook, found in the code: where each one is
FEATURES = {"mcp_link_reader": ("web",)}       # kit/claude/artifact_ui.js: the Artifact page's pluggable link reader


def parity_rows(tools=None, hook_rows=None, features=None):
    """[(feature, {runtime: how})]: each verb of the platform matrix (platform.TOOLS), each hook event of hook.py's
    table and each page feature, with the tool or event that does it on each runtime, else its EQUIVALENTS line, else
    '' (a gap)."""
    from kitcore import platform as _pl
    tools = _pl.TOOLS if tools is None else tools
    feats = FEATURES if features is None else features
    out = []
    verbs = list(dict.fromkeys(v for rt in RUNTIMES for v in (tools.get(rt) or {})))
    for v in verbs:
        out.append((v, {rt: (tools.get(rt) or {}).get(v) or EQUIVALENTS.get((v, rt), "") for rt in RUNTIMES}))
    if hook_rows is None:
        hook_rows = _hook_events()
    evs = list(dict.fromkeys(e for rt in RUNTIMES for e in hook_rows.get(rt, ())))
    for e in evs:
        out.append(("hook:" + e, {rt: ("event: " + e) if e in hook_rows.get(rt, ()) else EQUIVALENTS.get(("hook:" + e, rt), "")
                                  for rt in RUNTIMES}))
    for f, where in feats.items():
        out.append(("feature:" + f, {rt: "built in" if rt in where else EQUIVALENTS.get(("feature:" + f, rt), "")
                                     for rt in RUNTIMES}))
    return out


def _hook_events():
    """{runtime: (events the kit hooks there)} from hook.py's TABLE (one source for the hooks)."""
    import importlib.util
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(here, "hook.py")
    if not os.path.isfile(p):
        return {}
    spec = importlib.util.spec_from_file_location("_kit_hook_table", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {rt: tuple(mod.events(rt)) for rt in RUNTIMES}


def never_ran(runtime, seen=None, table=None):
    """O5e: the hook rows of `runtime` with no real run recorded on this computer (.kit/run/hook_runs.json, written by
    hook.py the first time a row runs): [(event, hook)]. A row listed here after sessions made the calls it matches is
    dead wiring (W1j's observe record never ran for 4 days)."""
    import importlib.util
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if table is None:
        p = os.path.join(here, "hook.py")
        if not os.path.isfile(p):
            return []
        spec = importlib.util.spec_from_file_location("_kit_hook_runs", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        table = [(r[0], r[2]) for r in mod.rows(runtime)]
        if seen is None:
            try:
                with open(mod.runs_path(), encoding="utf-8") as fh:
                    seen = json.load(fh)
            except (OSError, ValueError):
                seen = {}
    seen = seen or {}
    return sorted({(ev, f) for ev, f in table if "%s %s %s" % (runtime, ev, f) not in seen})


def parity_gaps(rows=None):
    """[(feature, runtime)]: a feature one runtime has and another has neither a tool for nor a recorded line."""
    return [(f, rt) for f, by in (parity_rows() if rows is None else rows) for rt in RUNTIMES if not by.get(rt)]


def parity_table(rows=None):
    """The table `kit.py parity` prints (Markdown)."""
    rows = parity_rows() if rows is None else rows
    out = ["| feature | " + " | ".join(RUNTIMES) + " |", "|---|" + "---|" * len(RUNTIMES)]
    for f, by in rows:
        out.append("| %s | %s |" % (f, " | ".join((by.get(rt) or "**GAP**").replace("|", "/") for rt in RUNTIMES)))
    gaps = parity_gaps(rows)
    out += ["", "%d features, %d gaps%s" % (len(rows), len(gaps), (": " + ", ".join("%s on %s" % g for g in gaps)) if gaps else "")]
    return "\n".join(out)
