#!/usr/bin/env python3
"""The usage ledger (CL37): what every session of a project cost, recorded by a script, never by a model call.

The owner, 2026-11-24: "implement scripts into the kit that automatically track token usage, tool use, agent use,
etc. in every conversation - parts, orchestrator, reviewer, etc., without using any tokens themselves, for proper
comparison and optimization pre/post kit updates and changes."

    python3 -I .kit/usage.py record --transcript T.jsonl [--role R] [--part P] [--push]   one session -> one row
    python3 -I .kit/usage.py hook                     (Stop / SessionEnd hook: the payload on stdin; never blocks)
    python3 -I .kit/usage.py import-ccr FILE.jsonl    rows from saved claude-code-remote get_session records
    python3 -I .kit/usage.py push                     the local rows onto the ledger branch (origin/kit-usage)
    python3 -I .kit/usage.py compare --before A --after B [--role part] [--json]
    python3 -I .kit/usage.py show [--session S]       the rows, one line each
    python3 -I .kit/usage.py show --commands [--role R] [--transcripts '~/.claude/projects/*/*.jsonl']
                                                      M6: top commands by cost per role, runs repeated in 3+ sessions
    python3 -I .kit/usage.py compare --before A --after B --commands   M6: each command's carry $ per session

M6, cost per command: every tool result's size (characters, tokens estimated at 4 characters each) is counted under
its command (`kit.py resume`, `kit.py post`, `tests`, `git status`, `Read`, `ArtifactData list`, ...), with its carry:
its tokens x the API calls that followed it (until a compaction dropped it), at the cache read price. A row keeps
`commands` (totals per command) and `cmd_seq` (the first 600 results, in order) for the repeated runs.

Sources, measured, never estimated:
  * the Claude Code transcript (`~/.claude/projects/<dir>/<session>.jsonl`, the hook payload's transcript_path) and
    its subagents (`<session>/subagents/agent-*.jsonl` + `.meta.json`): every API call's usage (deduplicated by
    message id), tool calls by name, ArtifactData calls and bytes, messages sent and received, owner turns;
  * a claude-code-remote record (`get_session`: external_metadata.usage, context_usage), for sessions that ran
    before the hook existed. No script can fetch these: claude-code-remote is a tool of the model's harness, with no
    HTTP API a container reaches, so the records are saved to a file by one cheap subagent (CL37: a Haiku agent,
    list_sessions + get_session per session) and `import-ccr` reads that file. Cloud sessions from now on need none
    of this: their transcript is on their own container, where the hook reads it.
Cost: the API list prices below per model (cache writes 1.25x input for 5 minutes, 2x for 1 hour; `usage.prices`
in .kit/config.json overrides them); a ccr record's own cost_usd is kept as it is.

Where the rows live: `.kit/run/usage/<session>.json` (local, current at every Stop), and the committed ledger, the
branch `kit-usage` (file `usage/<YYYY-MM-DD>.jsonl`, the session's start date), written with git plumbing so the
working tree never changes (a Stop hook that dirtied it would make kit_stop and end_session refuse every turn).
`compare` reads both. Push: at SessionEnd, from end_session.py, and at every Stop, detached
(`usage.push_minutes` to space them); `usage.push: false` in .kit/config.json, or KIT_USAGE_PUSH=0, keeps it local.
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = 1
BRANCH = "kit-usage"

# $ per million tokens: input, output, cache read (claude-api skill, cached 2026-11-03; Gemini / agy list prices). Longest prefix wins.
PRICES = {
    "claude-fable-5-2": (8.0, 40.0, 0.20), "claude-mythos-5-2": (8.0, 40.0, 0.20),
    "claude-fable-5-1": (10.0, 50.0, 1.00), "claude-fable-5": (10.0, 50.0, 1.00),
    "claude-opus-5-5": (4.0, 20.0, 0.20), "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50), "claude-opus-4-7": (5.0, 25.0, 0.50), "claude-opus-4-6": (5.0, 25.0, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10), "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-sonnet-4-6": (3.0, 15.0, 0.30), "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-haiku-4-5": (1.0, 5.0, 0.10),
    # Gemini / agy models (CL44; override any via kit.usage.prices in .kit/config.json)
    "gemini-4-neon": (2.0, 12.0, 0.20),
    "gemini-4-carbon": (2.0, 12.0, 0.20),
    "gemini-4-argon": (1.25, 10.0, 0.125),
    "gemini-4-hydrogen": (1.25, 10.0, 0.125),
    "gemini-pro-orchestrator": (2.0, 12.0, 0.20),
    "gemini-3.8-flash": (0.50, 3.0, 0.05),
    "gemini-3.5-flash-lite": (0.10, 0.40, 0.025),
    "gemini-3.5-flash": (0.30, 2.50, 0.075),
    "gemini-3-pro": (2.0, 12.0, 0.20),
    "gemini-3-flash-lite": (0.10, 0.40, 0.025),
    "gemini-3-flash": (0.50, 3.0, 0.05),
    "gemini-2.5-pro": (1.25, 10.0, 0.3125),
    "gemini-2.5-flash-lite": (0.10, 0.40, 0.025),
    "gemini-2.5-flash": (0.30, 2.50, 0.075),
    "gemini-2.0-flash-lite": (0.075, 0.30, 0.01875),
    "gemini-2.0-flash": (0.10, 0.40, 0.025),
    "gpt-oss-120b": (0.50, 2.0, 0.05),
}
# Long-prompt tiers: above this many prompt tokens (input + cache read + cache write) a call bills at these prices.
TIERS = {"claude-haiku-5-5": (100000, (0.50, 2.50, 0.05))}
WRITE_5M, WRITE_1H = 1.25, 2.0
SEND_TOOLS = re.compile(r"(^SendMessage$|send_message$)")
AGENT_TOOLS = ("Agent", "Task", "invoke_subagent")
RECEIVED = ("<cross-session-message", "<other-session", "<teammate-message")
NOTICE = ("[SYSTEM NOTIFICATION", "<task-notification", "[Request interrupted", "<system-reminder>",
          "Caveat: The messages below", "<local-command")
TEST_CMD = re.compile(r"unittest|pytest|run_all_tests|test[-_]changed|gradlew\S*\s+\S*[tT]est|npm (?:run )?test|"
                      r"node \S*test_\S*\.js|python3? (?:-I )?\S*test_\S*\.py")
KIT_CMD = re.compile(r"\.kit/([a-z_]+\.py)(?:\s+(?:-I\s+)?([a-z][a-z-]*))?")


# ---------------------------------------------------------------- the project and its config

def project_root(start=None):
    d = os.path.abspath(start or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    while True:
        if os.path.isdir(os.path.join(d, ".kit")) or os.path.isdir(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return os.path.abspath(start or os.getcwd())
        d = up


def kit_conf(root):
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            return (json.load(fh).get("kit") or {}).get("usage") or {}
    except (OSError, ValueError):
        return {}


def price(model, conf=None):
    table = {k.lower(): v for k, v in PRICES.items()}
    for k, v in ((conf or {}).get("prices") or {}).items():
        table[str(k).lower()] = tuple(v)
    ml = str(model or "").strip().lower()
    best = ""
    for k in table:
        if ml.startswith(k) and len(k) > len(best):
            best = k
    return table.get(best)


def git(root, *a, env=None, inp=None):
    try:
        r = subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=60,
                           env=env, input=inp)
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def kit_version(root):
    """The kit in force: the manifest's `_kit_commit` (`<sha> <iso date>`), as install.py wrote it."""
    try:
        with open(os.path.join(root, ".kit", "manifest.json"), encoding="utf-8") as fh:
            v = json.load(fh).get("_kit_commit") or ""
    except (OSError, ValueError):
        # CL71: not in git; a clone without it: the last commit that changed the kit's own kit.py
        rc, v = git(root, "log", "-1", "--format=%H %cI", "--", ".kit/kit.py", ".kit/kitcore")   # P3.4: and its pieces
        v = v if rc == 0 else ""
    parts = v.split()
    return (parts[0] if parts else None), (parts[1] if len(parts) > 1 else None)


# ---------------------------------------------------------------- reading a transcript

def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _text(content):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if isinstance(b, dict):
            if b.get("type") == "text":
                out.append(b.get("text") or "")
            elif b.get("type") == "tool_result":
                c = b.get("content")
                out.append(c if isinstance(c, str) else _text(c))
    return "\n".join(out)


def _agy_arg(v):
    """Unwrap agy transcript tool_calls arg values (often JSON-encoded strings like '\"git status\"')."""
    if isinstance(v, str) and len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _agy_session_id_from_path(path):
    """Extract conversation UUID from .../<uuid>/.system_generated/logs/transcript*.jsonl when present."""
    ab = os.path.abspath(path)
    base = os.path.basename(ab)
    if base in ("transcript.jsonl", "transcript_full.jsonl"):
        logs_dir = os.path.dirname(ab)
        sys_dir = os.path.dirname(logs_dir)
        conv_dir = os.path.dirname(sys_dir)
        if os.path.basename(logs_dir) == "logs" and os.path.basename(sys_dir) == ".system_generated":
            cand = os.path.basename(conv_dir)
            if cand and cand not in (".", ".."):
                return cand
    return base[:-6] if base.endswith(".jsonl") else base


def _file_uri_to_path(uri):
    if not uri:
        return None
    s = str(uri).strip()
    if s.startswith("file://"):
        import urllib.parse
        return urllib.parse.unquote(urllib.parse.urlparse(s).path)
    return s


def _parse_agy_subagent_result(txt):
    """Extract (conversationId, log_path) from agy's 'Created the following subagent: {...}' tool output."""
    if "Created the following subagent:" not in txt:
        return None, None
    after = txt.split("Created the following subagent:", 1)[1]
    start = after.find("{")
    if start >= 0:
        depth_b = 0
        for idx in range(start, len(after)):
            ch = after[idx]
            if ch == "{":
                depth_b += 1
            elif ch == "}":
                depth_b -= 1
                if depth_b == 0:
                    try:
                        obj = json.loads(after[start:idx + 1])
                        if isinstance(obj, dict):
                            cid = obj.get("conversationId") or obj.get("conversation_id")
                            uri = obj.get("logAbsoluteUri") or obj.get("transcript") or obj.get("transcriptPath")
                            return (str(cid) if cid else None), _file_uri_to_path(uri)
                    except ValueError:
                        break
                    break
    mc = re.search(r'"conversationId"\s*:\s*"([^"]+)"', after)
    mu = re.search(r'"logAbsoluteUri"\s*:\s*"([^"]+)"', after)
    return (mc.group(1) if mc else None), (_file_uri_to_path(mu.group(1)) if mu else None)


_AGY_TYPES = {"PLANNER_RESPONSE", "USER_INPUT", "SYSTEM_MESSAGE", "GENERIC", "CHECKPOINT", "TASK_BOUNDARY"}


def parse_transcript(path, conf=None, depth=0):
    """One Claude Code or agy transcript -> one row (its subagents' transcripts included, depth 1)."""
    calls, tools, tool_name, kit_cmds = {}, Counter(), {}, Counter()
    board = Counter()
    times, branches, prompts, msg_prompts = [], Counter(), [], []
    sent = sent_chars = received = owner_turns = notices = compactions = 0
    session_id = cwd = version = entrypoint = None
    is_agy = False
    agy_sub_meta = []
    agy_children = []
    seen_agy_children = set()
    seen_mids, results, last_model = set(), [], None   # M6: each tool result, the calls that followed it
    roles_run = Counter()                              # M11: the roles the session's own commands say it played
    role_last = None                                   # the last of them: a lead that became a part is a part
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line_no, line in enumerate(fh):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            etype = e.get("type")
            if etype in _AGY_TYPES or ("step_index" in e and "created_at" in e and "message" not in e):
                is_agy = True
                session_id = session_id or e.get("conversationId") or e.get("conversation_id") or e.get("sessionId")
                t = _ts(e.get("created_at")) if e.get("created_at") else None
                if t:
                    times.append(t)
                if etype == "PLANNER_RESPONSE":
                    mid = "step:%s" % e.get("step_index", line_no)
                    model = e.get("model")
                    if model != "<synthetic>" and any(
                        k in e for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
                                         "cache_read_input_tokens", "cache_creation_input_tokens")
                    ):
                        calls[mid] = (model, {
                            "input_tokens": int(e.get("input_tokens") or 0),
                            "output_tokens": int(e.get("output_tokens") or 0),
                            "cache_read_input_tokens": int(e.get("cache_read_tokens") or e.get("cache_read_input_tokens") or 0),
                            "cache_creation_input_tokens": int(e.get("cache_write_tokens") or e.get("cache_creation_input_tokens") or 0),
                        })
                    for tc in e.get("tool_calls") or []:
                        if not isinstance(tc, dict):
                            continue
                        name = tc.get("name") or "?"
                        raw_args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                        inp = {k: _agy_arg(v) for k, v in raw_args.items()}
                        tools[name] += 1
                        if SEND_TOOLS.search(name):
                            sent += 1
                            sent_chars += len(str(inp.get("Message") or inp.get("message") or ""))
                        elif name == "run_command":
                            cmd_str = str(inp.get("CommandLine") or inp.get("command") or "")
                            roles_run.update(roles_in(cmd_str))
                            role_last = last_role_in(cmd_str) or role_last
                            if TEST_CMD.search(cmd_str):
                                board["tests_run"] += 1
                            for script, sub in KIT_CMD.findall(cmd_str):
                                kit_cmds[(script[:-3] + (" " + sub if sub else ""))] += 1
                                if script == "board_cli.py":
                                    board["cli"] += 1
                        elif name == "invoke_subagent":
                            agy_sub_meta.append({
                                "type": inp.get("TypeName") or inp.get("type"),
                                "description": inp.get("Role") or inp.get("role"),
                            })
                        elif name == "call_mcp_tool" and str(inp.get("ServerName") or "") == "board-kit":
                            tname = str(inp.get("ToolName") or "")
                            if tname in ("board_post", "board_reply", "board_step_new", "board_step_update"):
                                board["writes"] += 1
                            else:
                                board["reads"] += 1
                elif etype == "USER_INPUT":
                    txt = re.sub(r"</?USER_REQUEST>", "", str(e.get("content") or "")).strip()
                    if txt:
                        owner_turns += 1
                        if len(prompts) < 3:
                            prompts.append(txt[:300])
                elif etype == "SYSTEM_MESSAGE":
                    txt = str(e.get("content") or "")
                    m_msg = re.search(r"\[Message\][^\n]*?\bcontent=(.*)", txt, re.S)
                    if m_msg:
                        received += 1
                        body = re.sub(r"</SYSTEM_MESSAGE>.*", "", m_msg.group(1), flags=re.S).strip()
                        if body and len(msg_prompts) < 3:
                            msg_prompts.append(body[:300])
                    elif txt.strip():
                        notices += 1
                elif etype == "GENERIC" and depth == 0:
                    txt = str(e.get("content") or "")
                    cid, cpath = _parse_agy_subagent_result(txt)
                    if cid and cid not in seen_agy_children:
                        seen_agy_children.add(cid)
                        meta = agy_sub_meta[len(agy_children)] if len(agy_children) < len(agy_sub_meta) else {}
                        agy_children.append((cid, cpath, meta))
                continue
            session_id = session_id or e.get("sessionId")
            cwd = cwd or e.get("cwd")
            version = e.get("version") or version
            entrypoint = entrypoint or e.get("entrypoint")
            t = _ts(e.get("timestamp")) if e.get("timestamp") else None
            if t:
                times.append(t)
            if e.get("gitBranch"):
                branches[e["gitBranch"]] += 1
            if e.get("type") == "system" and e.get("subtype") == "compact_boundary" or e.get("isCompactSummary"):
                compactions += 1
                for res in results:                  # a compaction drops what was in the context
                    if res["end"] is None:
                        res["end"] = len(seen_mids)
            m = e.get("message") if isinstance(e.get("message"), dict) else {}
            if e.get("type") == "assistant":
                mid = m.get("id") or e.get("uuid")
                if m.get("usage") and m.get("model") != "<synthetic>":
                    calls[mid] = (m.get("model"), m["usage"])
                    seen_mids.add(mid)
                    last_model = m.get("model")
                for b in m.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") not in tool_name:
                        name = b.get("name") or "?"
                        tool_name[b.get("id")] = (name, b.get("input") or {})
                        tools[name] += 1
                        inp = b.get("input") or {}
                        if name == "ArtifactData":
                            act = inp.get("action") or "?"
                            roles_run.update(roles_in_write(inp))
                            role_last = "orchestrator" if roles_in_write(inp) else role_last
                            board["artifact_" + act] += 1
                            if act in ("set", "update", "batch", "str_replace", "delete"):
                                board["write_bytes"] += len(json.dumps(inp, ensure_ascii=False))
                                board["writes"] += 1
                            else:
                                board["reads"] += 1
                        elif SEND_TOOLS.search(name):
                            sent += 1
                            sent_chars += len(str(inp.get("message") or ""))
                        elif name == "Bash":
                            roles_run.update(roles_in(inp.get("command")))
                            role_last = last_role_in(inp.get("command")) or role_last
                            if TEST_CMD.search(str(inp.get("command") or "")):
                                board["tests_run"] += 1
                            for script, sub in KIT_CMD.findall(str(inp.get("command") or "")):
                                kit_cmds[(script[:-3] + (" " + sub if sub else ""))] += 1
                                if script == "board_cli.py":
                                    board["cli"] += 1
            elif e.get("type") == "user":
                c = m.get("content")
                if isinstance(c, list):
                    for b in c:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            name, inp = tool_name.get(b.get("tool_use_id"), ("?", {}))
                            chars = len(_text([b]))
                            results.append({"key": cmd_key(name, inp), "chars": chars, "at": len(seen_mids),
                                            "end": None, "model": last_model, "note": cmd_note(name, inp)})
                            if name == "ArtifactData" and (inp.get("action") in ("get", "list", "query")):
                                board["read_bytes"] += len(_text([b]))
                            elif name == "Bash" and "board_cli.py" in str(inp.get("command") or ""):
                                board["cli_bytes"] += len(_text([b]))
                if e.get("isMeta") or e.get("isCompactSummary") or e.get("toolUseResult") is not None:
                    continue
                txt = _text(c).lstrip()
                if not txt or (isinstance(c, list) and all(isinstance(b, dict) and b.get("type") == "tool_result"
                                                           for b in c)):
                    continue
                if txt.startswith(RECEIVED) or "<cross-session-message" in txt[:400]:
                    received += 1
                elif txt.startswith(NOTICE):
                    notices += 1
                else:
                    owner_turns += 1
                    if len(prompts) < 3:
                        prompts.append(txt[:300])
    tok = Counter()
    cost, priced, models, peak = 0.0, True, Counter(), 0
    for model, u in calls.values():
        models[model] += 1
        cc = u.get("cache_creation") or {}
        w5 = int(cc.get("ephemeral_5m_input_tokens") or 0)
        w1 = int(cc.get("ephemeral_1h_input_tokens") or 0)
        cw = int(u.get("cache_creation_input_tokens") or 0)
        if not (w5 or w1):
            w5 = cw
        i, o, cr = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0), int(u.get("cache_read_input_tokens") or 0)
        tok["input"] += i
        tok["output"] += o
        tok["cache_read"] += cr
        tok["cache_write"] += cw
        tok["cache_write_1h"] += w1
        peak = max(peak, i + cr + cw)
        p = price(model, conf)
        for k, (limit, tp) in TIERS.items():
            if str(model or "").startswith(k) and i + cr + cw > limit:
                p = tp
        if p:
            cost += (i * p[0] + o * p[1] + cr * p[2] + w5 * p[0] * WRITE_5M + w1 * p[0] * WRITE_1H) / 1e6
        else:
            priced = False
    times.sort()
    active = 0.0
    for a, b in zip(times, times[1:]):
        gap = (b - a).total_seconds()
        if gap < 300:
            active += gap
    resolved_sid = session_id or (_agy_session_id_from_path(path) if is_agy else os.path.basename(path)[:-6])
    row = {
        "schema": SCHEMA, "source": "transcript", "session_id": resolved_sid,
        "cwd": cwd, "project": os.path.basename(cwd or ""), "cc_version": version,
        "entrypoint": entrypoint or ("agy" if is_agy else None),
        "branch": branches.most_common(1)[0][0] if branches else None,
        "model": models.most_common(1)[0][0] if models else None, "models": dict(models),
        "started": times[0].isoformat() if times else None, "ended": times[-1].isoformat() if times else None,
        "wall_s": round((times[-1] - times[0]).total_seconds()) if times else 0, "active_s": round(active),
        "api_calls": len(calls), "tokens": dict(tok), "context_peak": peak,
        "cost_usd": round(cost, 6) if priced else None,
        "owner_turns": owner_turns, "received": received, "notices": notices, "sent": sent, "sent_chars": sent_chars,
        "tool_calls": sum(tools.values()), "tools": dict(tools.most_common()), "kit_cmds": dict(kit_cmds.most_common()),
        "board": {k: v for k, v in board.items() if k != "tests_run"}, "tests_run": board.get("tests_run", 0),
        "compactions": compactions, "first_prompt": prompts[0] if prompts else (msg_prompts[0] if msg_prompts else ""),
    }
    if roles_run:
        row["roles_run"] = dict(roles_run)
    if role_last:
        row["role_last"] = role_last
    commands, seq = command_costs(results, len(seen_mids), conf)
    row["commands"], row["cmd_seq"] = commands, seq[:SEQ_KEEP]
    subs = []
    if depth == 0:
        sdir = os.path.join(os.path.dirname(path), os.path.basename(path)[:-6], "subagents")
        for sp in sorted(glob.glob(os.path.join(sdir, "agent-*.jsonl"))):
            sub = parse_transcript(sp, conf, depth=1)
            try:
                with open(sp[:-6] + ".meta.json", encoding="utf-8") as fh:
                    meta = json.load(fh)
            except (OSError, ValueError):
                meta = {}
            subs.append({"agent": os.path.basename(sp)[6:-6], "type": meta.get("agentType"),
                         "description": meta.get("description"), "model": sub["model"],
                         "api_calls": sub["api_calls"], "tokens": sub["tokens"], "cost_usd": sub["cost_usd"],
                         "tool_calls": sub["tool_calls"], "tools": sub["tools"], "context_peak": sub["context_peak"]})
            add_commands(commands, sub.get("commands"))
        abs_self = os.path.abspath(path)
        for cid, cpath, meta in agy_children:
            if not cpath or not os.path.isfile(cpath) or os.path.abspath(cpath) == abs_self:
                continue
            sub = parse_transcript(cpath, conf, depth=1)
            subs.append({"agent": cid, "type": meta.get("type"), "description": meta.get("description"),
                         "model": sub["model"], "api_calls": sub["api_calls"], "tokens": sub["tokens"],
                         "cost_usd": sub["cost_usd"], "tool_calls": sub["tool_calls"], "tools": sub["tools"],
                         "context_peak": sub["context_peak"]})
    row["subagents"] = subs
    row["agents_spawned"] = sum(tools.get(n, 0) for n in AGENT_TOOLS)
    allc = [row["cost_usd"]] + [s["cost_usd"] for s in subs]
    row["cost_usd_all"] = round(sum(allc), 6) if None not in allc else None
    tot = Counter(tok)
    for s in subs:
        tot.update(s["tokens"])
    row["tokens_all"] = dict(tot)
    return row


# ---------------------------------------------------------------- M6: what each command costs

# measured: 2026-12-04, the usage ledger's longest session holds fewer command results than 600 (171 rows on branch
# kit-usage); the totals per command keep every result
SEQ_KEEP = 600            # the command sequence kept on a row (the first N results)
# signal: the API's counted tokens decide every session's tokens and cost; this only splits a command's share by its
# characters
CHARS_PER_TOKEN = 4.0     # the estimate: a token is about 4 characters of English or code
_LEAD = re.compile(r"^\s*(?:(?:cd|export|source|\.)\s+[^&;|]*?(?:&&|;)\s*|[A-Z_][A-Z0-9_]*=\S*\s+)+")


def bash_key(cmd):
    """A shell command -> its command: `kit.py resume`, `tests`, `git status`, `py:usage.py`, `sh:grep`."""
    cmd = str(cmd or "")
    m = KIT_CMD.search(cmd)
    if m:
        return m.group(1) + (" " + m.group(2) if m.group(2) else "")
    if TEST_CMD.search(cmd):
        return "tests"
    words = _LEAD.sub("", cmd).split()
    if not words:
        return "sh"
    w0 = os.path.basename(words[0])
    if w0 == "git":
        sub = next((w for w in words[1:] if not w.startswith("-") and not re.fullmatch(r"\S+=\S*|/\S+", w)), "")
        return ("git " + sub).strip()
    if re.fullmatch(r"python[0-9.]*|node", w0):
        script = next((w for w in words[1:] if not w.startswith("-")), "")
        script = "stdin" if not script or script.startswith("<") else os.path.basename(script)
        return ("py:" if w0.startswith("python") else "node:") + script
    return "sh:" + w0


def cmd_key(name, inp):
    """One tool call -> the command it is counted under."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "Bash":
        return bash_key(inp.get("command"))
    if name == "run_command":
        return bash_key(inp.get("CommandLine") or inp.get("command"))
    if name == "ArtifactData":
        return "ArtifactData " + str(inp.get("action") or "?")
    if name == "Read":
        return "Read"
    if name.startswith("mcp__"):
        return "mcp:" + name.split("__")[-1]
    return name


# M11: what a call touched (the audit needs the board's files and collections, not only the command's name)
BOARD_PATH = re.compile(r"(\.kit/run/artifact/\S+|\.kit/board_data/\S+|\.kit/BOARD\.md|(?:^|[\s'\"/])board/(?:posts|comments)/\S+"
                        r"|board-mirror/\S+)")
ORCH_CMD = re.compile(r"\.kit/kit\.py\s+(?:launch|land)\b|\.kit/kit\.py\s+(?:resume|start)\b[^\n|;&]*--role[ =]orchestrator\b")
ROLE_CMD = re.compile(r"\.kit/kit\.py\s+(?:resume|start)\b[^\n|;&]*--role[ =](part|clerk|review)\b")
ROLE_START = re.compile(r"\.kit/kit\.py\s+start\b[^\n|;&]*--role[ =](part|clerk|review)\b")
ORCH_WRITE = re.compile(r"\.kit/board_cli\.py\s+(?:set|update)\s+posts\s+_orchestrator\b")


def roles_in(cmd):
    """The roles a shell command says its session plays: `kit.py resume --role orchestrator`, `kit.py launch|land`
    (only the orchestrator launches and lands steps), a write of the `_orchestrator` post; `resume --role part` ..."""
    cmd = str(cmd or "")
    out = Counter()
    if ORCH_CMD.search(cmd) or ORCH_WRITE.search(cmd):
        out["orchestrator"] += 1
    for m in ROLE_CMD.finditer(cmd):
        out[m.group(1)] += 1
    return out


def last_role_in(cmd):
    """The role the last of a command's role commands takes (`start --role part` after `launch`: part), or None. Only
    `start` takes a part's role: an orchestrator reads a part's brief with `resume --role part` and stays the lead."""
    cmd = str(cmd or "")
    at = [(m.start(), "orchestrator") for rx in (ORCH_CMD, ORCH_WRITE) for m in rx.finditer(cmd)]
    at += [(m.start(), m.group(1)) for m in ROLE_START.finditer(cmd)]
    return max(at)[1] if at else None


def roles_in_write(inp):
    """An ArtifactData write of the `_orchestrator` post (the session that names itself the orchestrator)."""
    act = inp.get("action")
    writes = inp.get("writes") if act == "batch" and isinstance(inp.get("writes"), list) else [inp]
    for w in writes:
        if isinstance(w, dict) and str(w.get("collection") or "").endswith("posts") and w.get("doc_id") == "_orchestrator" \
                and (w.get("op") or act) in ("set", "update", "str_replace"):
            return Counter(orchestrator=1)
    return Counter()


def cmd_note(name, inp):
    """A short note of what a call read or wrote, kept only where the audit needs it ('' elsewhere): an ArtifactData
    call's collection (and doc_id), `board_cli.py get`'s collection and id, the board file a shell read named."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "ArtifactData":
        act = inp.get("action")
        if act == "batch":
            ids = [str(w.get("doc_id")) for w in inp.get("writes") or [] if isinstance(w, dict)]
            return ("batch " + ",".join(ids))[:80]
        return ("%s %s" % (inp.get("collection") or "?", inp.get("doc_id") or "")).strip()[:80]
    if name in ("Bash", "run_command"):
        cmd = str(inp.get("command") or inp.get("CommandLine") or "")
        m = re.search(r"\.kit/board_cli\.py\s+get\s+(\S+)\s+(\S+)", cmd)
        if m:
            return ("%s %s" % (m.group(1), m.group(2)))[:80]
        m = re.search(r"\.kit/kit\.py\s+artifact\s+(pull|push|load|pin|sent)\b", cmd)
        if m:
            return "artifact " + m.group(1)
        m = BOARD_PATH.search(cmd)
        if m:
            return m.group(1).strip(" '\"")[:80]
    if name == "Read":
        f = str(inp.get("file_path") or "")
        if BOARD_PATH.search(" " + f):
            return f[-80:]
    return ""


def command_costs(results, n_calls, conf=None):
    """Each result's size (chars, estimated tokens) and its carry: tokens x the API calls that followed it until
    the session ended or a compaction dropped it, at the cache read price of the model then serving.
    -> ({command: totals}, [[command, carry $], ...] in order)."""
    out, seq = {}, []
    for res in results:
        tok = int(round(res["chars"] / CHARS_PER_TOKEN))
        after = max(0, (n_calls if res["end"] is None else res["end"]) - res["at"])
        p = price(res["model"], conf)
        usd = tok * after * p[2] / 1e6 if p else 0.0
        d = out.setdefault(res["key"], {"n": 0, "chars": 0, "tokens": 0, "carry_tokens": 0, "carry_usd": 0.0})
        d["n"] += 1
        d["chars"] += res["chars"]
        d["tokens"] += tok
        d["carry_tokens"] += tok * after
        d["carry_usd"] += usd
        ent = [res["key"], round(usd, 6), tok]
        if res.get("note"):
            ent.append(res["note"])
        seq.append(ent)
    for d in out.values():
        d["carry_usd"] = round(d["carry_usd"], 6)
    return out, seq


def add_commands(into, more):
    for k, v in (more or {}).items():
        d = into.setdefault(k, {"n": 0, "chars": 0, "tokens": 0, "carry_tokens": 0, "carry_usd": 0.0})
        for f in d:
            d[f] = d[f] + (v.get(f) or 0)
        d["carry_usd"] = round(d["carry_usd"], 6)
    return into


def by_role_commands(rows):
    """{role: {"sessions": n, "tokens": all tokens, "commands": {command: totals + sessions}}} (rows with commands)."""
    out = {}
    for r in rows:
        if not r.get("commands"):
            continue
        g = out.setdefault(r.get("role") or "other", {"sessions": 0, "tokens": 0, "commands": {}})
        g["sessions"] += 1
        g["tokens"] += _tot(r.get("tokens_all") or r.get("tokens"))
        for k, v in r["commands"].items():
            d = g["commands"].setdefault(k, {"n": 0, "chars": 0, "tokens": 0, "carry_tokens": 0, "carry_usd": 0.0,
                                             "sessions": 0})
            for f in ("n", "chars", "tokens", "carry_tokens", "carry_usd"):
                d[f] += v.get(f) or 0
            d["sessions"] += 1
    return out


# measured: M10 on the ledger (2026-11-28): a thing done three times is where a check (or here, a script) pays; the
# same run of commands in 3 sessions is that count
def repeated_sequences(rows, min_sessions=3, lengths=(2, 3, 4, 5), top=5):
    """The same run of commands (2 to 5 in a row, at least 2 different) in min_sessions sessions or more: a script
    to write. -> [{"seq", "sessions", "times", "carry_usd"}], by sessions x times, a run inside a longer listed one
    with as many sessions left out."""
    found = {}
    for r in rows:
        seq = r.get("cmd_seq") or []
        keys = [x[0] for x in seq]
        for n in lengths:
            for i in range(len(keys) - n + 1):
                t = tuple(keys[i:i + n])
                if len(set(t)) < 2:
                    continue
                d = found.setdefault(t, {"sessions": set(), "times": 0, "carry_usd": 0.0})
                d["sessions"].add(r.get("session_id"))
                d["times"] += 1
                d["carry_usd"] += sum(float(x[1] or 0) for x in seq[i:i + n])
    cand = [(t, d) for t, d in found.items() if len(d["sessions"]) >= min_sessions]
    cand.sort(key=lambda x: (-len(x[1]["sessions"]) * x[1]["times"], -len(x[0]), -x[1]["carry_usd"]))
    out = []
    for t, d in cand:
        if any(len(o["seq"]) > len(t) and o["sessions"] >= len(d["sessions"]) and
               any(tuple(o["seq"][j:j + len(t)]) == t for j in range(len(o["seq"]) - len(t) + 1)) for o in out):
            continue
        out = [o for o in out if not (len(t) > len(o["seq"]) and len(d["sessions"]) >= o["sessions"] and
                                      any(t[j:j + len(o["seq"])] == tuple(o["seq"]) for j in range(len(t) - len(o["seq"]) + 1)))]
        out.append({"seq": list(t), "sessions": len(d["sessions"]), "times": d["times"],
                    "carry_usd": round(d["carry_usd"], 4)})
        if len(out) >= top * 3:
            break
    return out[:top]


# measured: M10 on the ledger (2026-11-28): a thing done three times is where a check (or here, a script) pays; the
# same run of commands in 3 sessions is that count
def render_commands(rows, top=10, min_sessions=3):
    """`show --commands`: per role, the top commands by what they cost staying in the context, and the runs of
    commands repeated across sessions."""
    g = by_role_commands(rows)
    L = ["# Cost per command (a result's estimated tokens x the API calls after it, at the cache read price)", ""]
    for role in sorted(g):
        gr = g[role]
        tot = gr["tokens"] or 1
        L += ["## %s (%d sessions, %s tokens)" % (role, gr["sessions"], _fmt(gr["tokens"], "")), "",
              "| command | calls | sessions | chars | est. tokens | carried tokens | share of tokens | carry $ |",
              "|---|---|---|---|---|---|---|---|"]
        items = sorted(gr["commands"].items(), key=lambda kv: (-kv[1]["carry_usd"], -kv[1]["carry_tokens"]))[:top]
        for k, d in items:
            L.append("| %s | %d | %d | %s | %s | %s | %.1f%% | %.3f |" % (
                k, d["n"], d["sessions"], _fmt(d["chars"], ""), _fmt(d["tokens"], ""), _fmt(d["carry_tokens"], ""),
                100.0 * d["carry_tokens"] / tot, d["carry_usd"]))
        rs = gr["commands"].get("kit.py resume")
        L += ["", "resumes: %.1f%% of this role's tokens (%s carried of %s)" % (
            100.0 * (rs or {}).get("carry_tokens", 0) / tot, _fmt((rs or {}).get("carry_tokens", 0), ""),
            _fmt(gr["tokens"], "")), ""]
    if not g:
        L.append("no rows with commands (a row recorded before M6 has none: record it again)")
        return "\n".join(L)
    seqs = repeated_sequences(rows, min_sessions=min_sessions)
    L += ["## Repeated across sessions (%d or more): candidates for a script" % min_sessions, ""]
    if seqs:
        L += ["| commands in a row | sessions | times | carry $ |", "|---|---|---|---|"]
        L += ["| %s | %d | %d | %.3f |" % (" > ".join(x["seq"]), x["sessions"], x["times"], x["carry_usd"]) for x in seqs]
    else:
        L.append("none: no run of commands is in %d sessions yet" % min_sessions)
    return "\n".join(L)


def render_compare_commands(rows, t_before, t_after, label_b, label_a, role=None, top=10):
    """`compare --commands`: per role, each top command's carry $ per session, before and after the cut."""
    sides = {"before": [], "after": []}
    for r in rows:
        if role and r.get("role") != role:
            continue
        w = _when(r)
        if w is None:
            continue
        if w <= t_before:
            sides["before"].append(r)
        if w >= t_after:
            sides["after"].append(r)
    gb, ga = by_role_commands(sides["before"]), by_role_commands(sides["after"])
    L = ["# Cost per command: before (%s) vs after (%s), carry $ per session" % (label_b, label_a), ""]
    for rl in sorted(set(gb) | set(ga)):
        b, a = gb.get(rl) or {"sessions": 0, "commands": {}}, ga.get(rl) or {"sessions": 0, "commands": {}}
        L += ["## %s (sessions with commands: before %d, after %d)" % (rl, b["sessions"], a["sessions"]), "",
              "| command | before $/session | after $/session | change | before calls/session | after calls/session |",
              "|---|---|---|---|---|---|"]
        keys = set(b["commands"]) | set(a["commands"])

        def per(g, k, f):
            return (g["commands"].get(k) or {}).get(f, 0) / g["sessions"] if g["sessions"] else None
        keys = sorted(keys, key=lambda k: -max(per(b, k, "carry_usd") or 0, per(a, k, "carry_usd") or 0))[:top]
        for k in keys:
            vb, va = per(b, k, "carry_usd"), per(a, k, "carry_usd")
            ch = "%+.0f%%" % (100.0 * (va - vb) / vb) if vb and va is not None else "-"
            L.append("| %s | %s | %s | %s | %s | %s |" % (
                k, _fmt(vb, "$"), _fmt(va, "$"), ch, _fmt(per(b, k, "n"), ""), _fmt(per(a, k, "n"), "")))
        L.append("")
    if not (gb or ga):
        L.append("no rows with commands on either side of the cut (rows recorded before M6 have none)")
    return "\n".join(L)


# ---------------------------------------------------------------- M11: the kit's commands, used or not

# each manual action where a kit command exists: (rule, what it did, the command to use)
AUDIT_RULES = {
    "cli-get-post": ("a post read raw with `board_cli.py get|list|query posts`", "`kit.py post <id>`, "
                     "`kit.py train <train> --sections|--full <part>`"),
    "cli-get-unknown": ("`board_cli.py get` (a row before M11: what it read was not recorded)",
                        "`kit.py train <train> --full <part>` for a post; a comment's own line is fine"),
    "file-read": ("a board file read with sed/cat/Read", "`kit.py train --full <part>`, `board_cli.py get`"),
}
_PASS = ("Read", "Artifact", "ToolSearch", "ReadNotifications", "TaskCreate", "TaskUpdate")
_READERS = ("sh:sed", "sh:cat", "sh:head", "sh:tail", "sh:jq", "sh:less", "sh:awk", "Read", "py:-c")


CLI_RAW_READ = re.compile(r"board_cli\.py\s+(?:--?[\w-]+(?:[ =]\S+)?\s+)*(get|list|query)\s+(?:repos/[^/\s]+/)?posts\b")


def _kc():
    """CL72: the one list of the board calls the kit allows (kitcore/board_store.py since P2.6), shared with the guard."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (here, os.path.join(os.path.dirname(here), "kit"), os.path.join(os.path.dirname(here), ".kit")):
        if os.path.isfile(os.path.join(base, "kitcore", "board_store.py")):
            if base not in sys.path:
                sys.path.insert(0, base)
            try:
                from kitcore import board_store
            except Exception:  # noqa: BLE001
                return None
            return board_store if hasattr(board_store, "read_refusal") else None
    return None


def audit_row(r, conf=None):
    """One row's manual actions where a kit command exists, from its `cmd_seq` (in order). CL91: plain ArtifactData
    calls are the way now (the sync layer is gone), so none is counted manual here; the guard refuses the one bad read
    (board_store.read_refusal). -> [{"rule", "at", "command", "note", "tokens", "carry_usd", "carry_tokens"}]."""
    kc = _kc()
    out, last, last_note = [], "", ""
    p = price(r.get("model"), conf)
    for i, ent in enumerate(r.get("cmd_seq") or []):
        key, usd = ent[0], float(ent[1] or 0)
        tok = ent[2] if len(ent) > 2 else None
        note = ent[3] if len(ent) > 3 else ""
        rule = None
        if key.startswith("ArtifactData"):
            pass
        elif key.startswith("board_cli.py") and key.split()[-1] in ("get", "list", "query"):
            if CLI_RAW_READ.search("board_cli.py %s %s" % (key.split()[-1], note)):
                rule = "cli-get-post"
            elif not note and key == "board_cli.py get":
                rule = "cli-get-unknown"
        elif key in _READERS and note and BOARD_PATH.search(" " + note) and not note.startswith("artifact "):
            rule = "file-read"
        if not key.startswith("ArtifactData") and key not in _PASS:
            last, last_note = key, note
        if rule:
            out.append({"rule": rule, "at": i, "command": key, "note": note, "tokens": tok, "carry_usd": usd,
                        "carry_tokens": int(round(usd / p[2] * 1e6)) if p and p[2] else None})
    return out


def audit(rows, since=None, role=None, conf=None):
    """`usage audit`: per session, its manual actions where a kit command exists. -> [{"row", "found"}] (rows with
    a command sequence only), most carried first."""
    res = []
    for r in merge_rows(rows):
        if role and r.get("role") != role:
            continue
        if since and str(r.get("started") or "") < since:
            continue
        if not r.get("cmd_seq"):
            continue
        res.append({"row": r, "found": audit_row(r, conf)})
    res.sort(key=lambda x: -sum(f["carry_usd"] for f in x["found"]))
    return res


def audit_totals(res):
    """{rule: {"n", "sessions", "tokens", "carry_usd", "carry_tokens"}}."""
    t = {}
    for x in res:
        for f in x["found"]:
            d = t.setdefault(f["rule"], {"n": 0, "sessions": set(), "tokens": 0, "carry_usd": 0.0, "carry_tokens": 0})
            d["n"] += 1
            d["sessions"].add(x["row"].get("session_id"))
            d["tokens"] += f["tokens"] or 0
            d["carry_usd"] += f["carry_usd"]
            d["carry_tokens"] += f["carry_tokens"] or 0
    for d in t.values():
        d["sessions"] = len(d["sessions"])
    return t


def render_audit(res, top=None):
    if not res:
        return "usage audit: no row with a command sequence in this range (rows recorded since M6 carry one).\n"
    L = ["# Kit commands skipped: %d sessions, %d with a manual action where a kit command exists" % (
        len(res), sum(1 for x in res if x["found"])), "",
        "| session | role | part | manual | most often | carried |", "|---|---|---|---|---|---|"]
    for x in res[:top] if top else res:
        r, f = x["row"], x["found"]
        rules = Counter(y["rule"] for y in f)
        L.append("| %s | %s | %s | %d of %d | %s | %s tok, $%.2f |" % (
            str(r.get("session_id"))[:8], r.get("role"), r.get("part") or "-", len(f), len(r.get("cmd_seq") or []),
            ", ".join("%s %d" % (k, v) for k, v in rules.most_common(2)) or "-",
            _fmt(sum(y["carry_tokens"] or 0 for y in f), ""), sum(y["carry_usd"] for y in f)))
    t = audit_totals(res)
    L += ["", "| rule | what it did | use instead | times | sessions | result tokens | carried |", "|---|---|---|---|---|---|---|"]
    for k, d in sorted(t.items(), key=lambda kv: -kv[1]["carry_usd"]):
        what, use = AUDIT_RULES[k]
        L.append("| %s | %s | %s | %d | %d | %s | %s tok, $%.2f |" % (
            k, what, use, d["n"], d["sessions"], _fmt(d["tokens"], "") if d["tokens"] else "?",
            _fmt(d["carry_tokens"], ""), d["carry_usd"]))
    L += ["", "(carried: the result's tokens times the calls that followed it, at the cache read price; result tokens "
          "`?`: a row recorded before M11 kept only the carry.)"]
    return "\n".join(L) + "\n"


def audit_top(rows, n=3, since=None, conf=None):
    """resume --role orchestrator: the n rules that carried most, one line each (or [])."""
    t = audit_totals(audit(rows, since=since, conf=conf))
    out = []
    for k, d in sorted(t.items(), key=lambda kv: -kv[1]["carry_usd"])[:n]:
        out.append("- %s: %d times in %d sessions, $%.2f carried; use %s" % (
            AUDIT_RULES[k][0], d["n"], d["sessions"], d["carry_usd"], AUDIT_RULES[k][1]))
    return out


# ---------------------------------------------------------------- role and part

PART_PROMPT = re.compile(r"docs/prompts/([A-Za-z0-9._-]+)\.md|(?:resume|start) --role part --post ([A-Za-z0-9._-]+)")  # CL77, P3.2b: every launch form
ROLE_FILE = re.compile(r"^[a-z]{1,3}\d+[a-z]?-(?:board-)?(orchestrator|clerk)$")
ROLE_POINTER = re.compile(r"--role (orchestrator|clerk|review)\b|\.kit/(?:claude-cli/)?(orchestrator|clerk|consultant)\.md|"
                          r"\.kit/claude-cli/takeover\.md|\byou are (?:the )?orchestrator\b|\bpost _(handover|orchestrator)\b", re.I)
PART_ID = re.compile(r"^([A-Za-z]{1,4}\d+[a-z]?(?:-[A-Z]\d?)?)\b")


def classify(row, title=None):
    """(role, part) from the branch, the title, the first prompt: orchestrator, clerk, review, part, other.
    A title that starts with a step id ("CL28 orchestrator answers...") is that part, whatever words follow."""
    br = str(row.get("branch") or "")
    if br == "HEAD":
        br = ""
    first = str(row.get("first_prompt") or "")
    if row.get("is_orchestrator"):
        return "orchestrator", None
    rr = row.get("roles_run") or {}
    tl = re.sub(r"^(harmonize|board)\s+", "", str(title or row.get("title") or "").strip(), flags=re.I)
    words = (tl + " " + first[:300]).lower()
    m = PART_PROMPT.search(first)
    part = None
    if m:
        mid = m.group(1) or m.group(2)
        p = PART_ID.match(mid)
        part = (p.group(1) if p else mid).upper()
    for prefix, role in (("orchestrator", "orchestrator"), ("clerk", "clerk"), ("review", "review"),
                         ("consultant", "review"), ("cr-", "review")):
        if br.startswith(prefix):
            return role, part
    if re.match(r"(CR[- ]|review\b)", tl, re.I):
        return "review", part
    if m:  # a role's own prompt file: O54-orchestrator.md, BC32-board-clerk.md, CR-x.md (not cl24-orchestrator-guard)
        name = (m.group(1) or m.group(2)).lower()
        rm = ROLE_FILE.match(name)
        if rm:
            return rm.group(1), None if rm.group(1) == "orchestrator" else part
        if name.startswith("cr-"):
            return "review", part
    rp = ROLE_POINTER.search(first)
    if rp and not m:  # a hand-over line: `kit.py resume --role orchestrator`, .kit/claude-cli/clerk.md, takeover.md
        role = rp.group(1) or rp.group(2) or "orchestrator"
        return ("review" if role in ("review", "consultant") else role), part
    if m or br.startswith("part-"):
        if part is None and br.startswith("part-"):
            p = PART_ID.match(br[5:])
            part = p.group(1).upper() if p else None
        return "part", part
    p = PART_ID.match(tl)
    if p:
        if re.match(r"[\s\W]*(the\s+)?(board\s+)?clerk\b", tl[p.end():], re.I):  # "BC29 board clerk": a clerk
            return "clerk", p.group(1).upper()
        return "part", p.group(1).upper()
    last = row.get("role_last")
    if rr.get("orchestrator") and last in ("part", "clerk", "review"):
        # the owner, 2026-12-12: a session he started as the lead that then took a step (`start --role part`) is that
        # part from then on, so it hands over as a part at its limit, never as the orchestrator
        return last, part
    if rr.get("orchestrator"):  # M12: it ran the orchestrator's commands: a loose word in its first question does not outweigh that
        return "orchestrator", part
    for word, role in (("orchestrator", "orchestrator"), ("clerk", "clerk"), ("review", "review"),
                       ("reviewer", "review")):
        if re.search(r"\b%s\b" % word, words[:160]):
            return role, part
    if rr:  # M11: nothing above names it: what it ran does (a session that took over mid-way, a question first)
        role = max(rr, key=lambda k: (rr[k], k == "orchestrator"))
        return role, part
    return "other", part


# ---------------------------------------------------------------- the ledger

def run_dir(root):
    return os.path.join(root, ".kit", "run", "usage")


def save_local(root, row):
    d = run_dir(root)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, ".%s.tmp" % row["session_id"])
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(row, fh, ensure_ascii=False)
    os.replace(tmp, os.path.join(d, "%s.json" % row["session_id"]))


def local_rows(root):
    out = []
    for p in sorted(glob.glob(os.path.join(run_dir(root), "*.json"))):
        try:
            with open(p, encoding="utf-8") as fh:
                out.append(json.load(fh))
        except (OSError, ValueError):
            pass
    return out


def _day(row):
    return str(row.get("started") or row.get("recorded_at") or "unknown")[:10]


def ledger_rows(root, ref=None):
    """The committed rows: every usage/*.jsonl on the ledger branch (origin's, else the local one)."""
    out = []
    for r in ([ref] if ref else ["origin/" + BRANCH, BRANCH]):
        rc, files = git(root, "ls-tree", "--name-only", r, "usage/")
        if rc:
            continue
        for f in files.splitlines():
            rc, body = git(root, "show", "%s:%s" % (r, f))
            for line in body.splitlines():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        break
    return out


def merge_rows(*groups):
    """One row per (session_id, source): the one recorded last. M11: what an older row of the session knew and the
    newer one lacks is kept: its command sequence (a row relabelled by a kit without M6 had none) and the
    orchestrator's label (9919b5f1 on 11-26: recorded `other` by itself, `orchestrator` by another kit)."""
    best = {}
    for g in groups:
        for row in g:
            k = (row.get("session_id"), row.get("source"))
            old = best.get(k)
            if old is None or str(row.get("recorded_at") or "") >= str(old.get("recorded_at") or ""):
                new, other = row, old
            else:
                new, other = old, row
            if other is not None:
                if not new.get("cmd_seq") and other.get("cmd_seq"):
                    new = dict(new, cmd_seq=other["cmd_seq"], commands=other.get("commands") or new.get("commands"))
                if other.get("verdict") and not new.get("verdict"):   # M14: a re-recorded review keeps its outcome
                    new = dict(new, **{k: other[k] for k in ("verdict", "found_new", "found", "review_of") if k in other})
                if other.get("is_orchestrator") and not new.get("is_orchestrator") and new.get("role") in ("other", None):
                    new = dict(new, is_orchestrator=True, role="orchestrator", part=None)
            best[k] = new
    return list(best.values())


def push(root, rows=None, remote="origin", tries=4):
    """Upsert the rows into the ledger branch with plumbing (a temporary index: the working tree, HEAD and the
    real index are never touched), then push it, never forced; on a race, fetch and redo."""
    rows = local_rows(root) if rows is None else rows
    if not rows and not local_chats(root) and not local_limits(root):
        return "nothing to push"
    for attempt in range(tries):
        git(root, "fetch", "-q", remote, "+refs/heads/%s:refs/remotes/%s/%s" % (BRANCH, remote, BRANCH))
        rc, parent = git(root, "rev-parse", "-q", "--verify", "refs/remotes/%s/%s^{commit}" % (remote, BRANCH))
        parent = parent if rc == 0 else ""
        old = ledger_rows(root, "refs/remotes/%s/%s" % (remote, BRANCH)) if parent else []
        merged = merge_rows(old, rows)
        chats = {}
        for d, f in [(CHATS, f) for f in local_chats(root)] + [(LIMITS, f) for f in local_limits(root)]:
            rc_b, blob = git(root, "hash-object", "-w", f)
            if rc_b == 0:
                chats["%s/%s" % (d, os.path.basename(f))] = blob
        have = {}
        if parent:
            rc_t, lst = git(root, "ls-tree", "-r", parent, "--", CHATS + "/", LIMITS + "/")
            if rc_t:      # O5f: the branch's chats unread would be pushed away (7ec346da0 dropped 18 of them)
                return "could not read %s's chats (%s); nothing pushed, the rows stay in .kit/run/usage/" % (
                    BRANCH, str(lst).strip()[:120] or "ls-tree failed")
            for l in lst.splitlines():
                meta, _, name = l.partition("\t")
                have[name] = meta.split()[-1] if meta else ""
        for k in [k for k in chats if k.startswith(LIMITS + "/") and have.get(k) and have[k] != chats[k]]:
            if _seen_at(root, have[k]) > _seen_at(root, chats[k]):   # another machine read this account later
                chats[k] = have[k]
        new_chats = {k: v for k, v in chats.items() if have.get(k) != v}
        if parent and not new_chats and sorted(json.dumps(r, sort_keys=True) for r in merged) == sorted(
                json.dumps(r, sort_keys=True) for r in old):
            return "up to date"
        by_day = {}
        for row in merged:
            by_day.setdefault(_day(row), []).append(row)
        fd, idx = tempfile.mkstemp(prefix="kit-usage-index-")
        os.close(fd)
        os.unlink(idx)
        env = dict(os.environ, GIT_INDEX_FILE=idx)
        try:
            for day, rs in sorted(by_day.items()):
                rs.sort(key=lambda r: (str(r.get("started") or ""), str(r.get("session_id"))))
                body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rs)
                rc, blob = git(root, "hash-object", "-w", "--stdin", inp=body)
                if rc:
                    return "hash-object failed"
                git(root, "update-index", "--add", "--cacheinfo", "100644,%s,usage/%s.jsonl" % (blob, day), env=env)
            for name, blob in sorted(dict(have, **chats).items()):
                git(root, "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, name), env=env)
            rc, tree = git(root, "write-tree", env=env)
        finally:
            if os.path.exists(idx):
                os.unlink(idx)
        if rc:
            return "write-tree failed"
        args = ["commit-tree", tree, "-m", "usage: %d rows" % len(merged)]
        if parent:
            args[2:2] = ["-p", parent]
        cenv = dict(os.environ)
        for k, v in (("GIT_AUTHOR_NAME", "kit usage"), ("GIT_AUTHOR_EMAIL", "kit@localhost")):
            cenv.setdefault(k, v)
            cenv.setdefault(k.replace("AUTHOR", "COMMITTER"), v)
        rc, commit = git(root, "commit-tree", *args[1:], env=cenv)
        if rc:
            return "commit-tree failed"
        git(root, "update-ref", "refs/heads/" + BRANCH, commit)
        try:
            r = subprocess.run(["git", "-C", root, "push", "-q", remote, "%s:refs/heads/%s" % (commit, BRANCH)],
                               capture_output=True, text=True, timeout=60)
            rc, err = r.returncode, r.stderr
        except (OSError, subprocess.SubprocessError) as exc:
            rc, err = 1, str(exc)
        if rc == 0:
            git(root, "update-ref", "refs/remotes/%s/%s" % (remote, BRANCH), commit)
            return "pushed %d rows (%s)" % (len(merged), commit[:7])
        if not re.search(r"rejected|fetch first|non-fast-forward|cannot lock ref", err):
            return "push failed (%s); the rows stay in .kit/run/usage/ and the local branch %s" % (
                err.strip().splitlines()[-1][:160] if err.strip() else "no output", BRANCH)
        time.sleep(1 + attempt)
    return "push refused %d times; the rows stay in .kit/run/usage/" % tries


def push_allowed(root, conf):
    if str(os.environ.get("KIT_USAGE_PUSH", "")).lower() in ("0", "false", "no"):
        return False
    return conf.get("push", True) is not False


def _orchestrator_doc(root):
    """The board's `_orchestrator` post (the local board's store), or {}."""
    try:
        import sqlite3
        db = os.path.join(root, ".kit", "board_data", "board.db")
        if not os.path.isfile(db):
            return {}
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        try:
            got = con.execute("select data from docs where collection='posts' and doc_id='_orchestrator'").fetchone()
        finally:
            con.close()
        return (json.loads(got[0]) or {}) if got else {}
    except Exception:
        return {}


def orchestrator_session(root):
    """The session id the board's `_orchestrator` post names (the local board's store), or None."""
    return _orchestrator_doc(root).get("session_id") or None


def orchestrator_sessions(root):
    """CL66 (P3.2d): every session the board's `_orchestrator` names: its `session_id` and each live `addr_*` address
    (two orchestrators run at once, and one that keeps out of `session_id` is still the orchestrator)."""
    o = _orchestrator_doc(root)
    ids = {str(o.get("session_id") or "")} | {str(v.get("session_id") or "") for k, v in o.items()
                                              if str(k).startswith("addr_") and isinstance(v, dict) and not v.get("released_at")}
    return ids - {""}


def git_work(repo, started, ended, kit_cmds=None, tests_run=None, ccr_id=None):
    """What the session made, the denominator for cost: ITS commits, their files and lines, tests run, Done checks.
    A cloud session's commits are the ones carrying its own `Claude-Session` trailer (any time, any branch here).
    Without that id (a computer's CLI session): this branch's first-parent commits between its first and last event
    that carry no other session's trailer. Shallow-boundary commits are never counted (git shows their whole tree)."""
    out = {"commits": 0, "files": 0, "lines_added": 0, "lines_deleted": 0, "tests_run": int(tests_run or 0),
           "done_checks": int((kit_cmds or {}).get("kit done", 0)), "by": "trailer" if ccr_id else "window"}
    boundary = set()
    rc, sp = git(repo, "rev-parse", "--git-path", "shallow")
    if rc == 0 and sp:
        try:
            with open(sp if os.path.isabs(sp) else os.path.join(repo, sp), encoding="utf-8") as fh:
                boundary = set(fh.read().split())
        except OSError:
            pass
    if ccr_id:
        args = ["log", "--all", "--no-merges"]
    elif started and ended:
        args = ["log", "--first-parent", "--no-merges", "--since=" + str(started), "--until=" + str(ended), "HEAD"]
    else:
        return out
    rc, log = git(repo, *args, "--format=@%H %(trailers:key=Claude-Session,valueonly,separator=;)", "--numstat")
    if rc:
        return out
    files, take = set(), False
    for line in log.splitlines():
        if line.startswith("@"):
            sha, _, tr = line[1:].partition(" ")
            ids = set(re.findall(r"session_[A-Za-z0-9]+", tr))
            take = sha not in boundary and ((ccr_id in ids) if ccr_id else not ids)
            out["commits"] += take
        elif take and "\t" in line:
            a, d, f = (line.split("\t") + ["", ""])[:3]
            files.add(f)
            out["lines_added"] += int(a) if a.isdigit() else 0
            out["lines_deleted"] += int(d) if d.isdigit() else 0
    out["files"] = len(files)
    return out


def work_by_trailer(repos, refs=("--all",)):
    """{session_id: work} from the `Claude-Session: .../session_<id>` trailer of every commit (merges excluded), in
    every repo given: the work measure for ccr rows, whose transcript is gone."""
    out = {}
    seen = set()
    for repo in repos:
        rc, log = git(repo, "log", *refs, "--no-merges", "--format=@%H %(trailers:key=Claude-Session,valueonly,separator=;)",
                      "--numstat")
        if rc:
            continue
        cur = None
        for line in log.splitlines():
            if line.startswith("@"):
                sha, _, tr = line[1:].partition(" ")
                m = re.search(r"(session_[A-Za-z0-9]+)", tr)
                cur = None
                if m and sha not in seen:
                    seen.add(sha)
                    cur = out.setdefault(m.group(1), {"commits": 0, "files": 0, "lines_added": 0, "lines_deleted": 0,
                                                       "_files": set()})
                    cur["commits"] += 1
            elif cur is not None and "\t" in line:
                a, d, f = (line.split("\t") + ["", ""])[:3]
                cur["_files"].add(f)
                cur["lines_added"] += int(a) if a.isdigit() else 0
                cur["lines_deleted"] += int(d) if d.isdigit() else 0
    for w in out.values():
        w["files"] = len(w.pop("_files"))
    return out


def role_of(row, root=None, title=None):
    """M12: THE role of a session, for the usage row and for every hook that decides one (kit_pre_compact's hand-over,
    the session start's compaction notice, the task-list hook): (role, part). The `_orchestrator` post naming the
    session, then `classify` (its first prompt, a hand-over line, and M11's `roles_run`: a takeover mid-session, a
    `kit.py resume --role orchestrator`, `launch|land`, a write of `_orchestrator`), then KIT_ROLE when nothing says."""
    osids = orchestrator_sessions(root) if root else set()          # CL66: every live orchestrator's address
    if osids & {row.get("session_id"), row.get("ccr_session_id"), os.environ.get("KIT_SESSION_NAME")}:
        row["is_orchestrator"] = True
    r, p = classify(row, title)
    env_role = os.environ.get("KIT_ROLE") if os.environ.get("KIT_ROLE") in ("orchestrator", "clerk", "review", "part") else None
    if env_role == "orchestrator" and ((r == "part" and (p or row.get("role_last") == "part")) or r in ("clerk", "review")) \
            and not row.get("is_orchestrator"):
        env_role = None                                # agy subagents (part, clerk, review) inherit KIT_ROLE=orchestrator from kit/up
    if r == "orchestrator" and (row.get("is_orchestrator") or (row.get("roles_run") or {}).get("orchestrator")):
        env_role = None                                # M12: a session that took over is the orchestrator, whatever it was launched as
    return env_role or r, p


def session_role(transcript, root=None, session_id=None):
    """M12: role_of() for a transcript on disk (a hook's `transcript_path`): its own events only (no subagents), so a
    Stop hook pays one read of the file. None when the file cannot be read."""
    try:
        row = parse_transcript(transcript, {"push": False}, depth=1)
    except (OSError, ValueError):
        return None
    if session_id and row.get("session_id") in (None, "", "transcript", "transcript_full"):
        row["session_id"] = str(session_id)
    return role_of(row, root)[0]


def record(root, transcript, role=None, part=None, title=None, conf=None, session_id=None):
    conf = kit_conf(root) if conf is None else conf
    row = parse_transcript(transcript, conf)
    if session_id and row.get("session_id") in (None, "", "transcript", "transcript_full"):
        row["session_id"] = str(session_id)
    if not row.get("cwd"):
        row["cwd"] = os.path.abspath(root)
        row["project"] = os.path.basename(row["cwd"])
    if not row.get("branch"):
        rc, br = git(root, "rev-parse", "--abbrev-ref", "HEAD")
        if rc == 0 and br and br != "HEAD":
            row["branch"] = br
    rid = str(os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or "")
    # only when the transcript is this very session's (a test or a backfill run inside a cloud session is not)
    if rid.startswith("cse_") and os.environ.get("CLAUDE_CODE_SESSION_ID") == row.get("session_id"):
        row["ccr_session_id"] = "session_" + rid[4:]       # the cloud session's own id, as its commit trailers carry it
    r, p = role_of(row, root, title)
    row["role"], row["part"] = role or r, part or p
    # the work is counted in the project the row is recorded for: a transcript's cwd moves (/home/user after a second
    # repo was attached) and need not be a repository at all
    row["work"] = git_work(root,
                           row.get("started"), row.get("ended"), row.get("kit_cmds"), row.get("tests_run"),
                           row.get("ccr_session_id"))
    row["kit_commit"], row["kit_date"] = kit_version(root)
    row["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row["recorded_by"] = "usage.py"
    found = breaches(transcript)                          # R19 (P4.1c): logged with the row, never printed
    try:                                                  # OW1: the open watches this session shows or fails
        from kitcore import watch as _watch
        got = _watch.results(root, [c[2] for c in _tool_calls(transcript)], found, row.get("role"), row.get("session_id"))
        if got:
            row["watches"] = got
    except Exception:  # noqa: BLE001 - a watch never breaks the row
        pass
    hand, shapes = repeats(transcript, earlier_shapes(root, row.get("session_id")))     # N5: the same, never printed
    found += hand
    if shapes:
        row["hand_shapes"] = shapes
    try:                                                  # SL1 Grow: a throwaway script written again, read here
        from kitcore import library as _library
        grown, sigs = _library.grow([c[:4] for c in _tool_calls(transcript)],
                                    _library.earlier_sigs(ledger_rows(root) + local_rows(root), row.get("session_id")),
                                    BREACH_RULES)
        found += grown
        if sigs:
            row["script_sigs"] = sigs
    except ImportError:                                   # no kitcore beside this copy: nothing to sign scripts with
        pass
    for b in found:                                       # FL1: each row names the entry it breaks, these too
        b.setdefault("rule_id", BREACH_IDS.get(b["kind"], "D12"))
    if found:
        row["breaches"] = found
    turns = owner_turns(transcript)                       # NR1: his turns after the session's messages, for distil
    if turns:
        row["owner_turns"] = turns
    save_local(root, row)
    return row


# ---------------------------------------------------------------- NR1: the owner's turns (were the hook's ledger rows)
# NR1 (the owner, 2026-12-10: "nothing should rely on regex to enforce stuff"): observe_rules no longer judges his words
# (CORRECTION, THANKS) nor writes a `<role>-error` ledger entry (the ledger holds rules only). The row holds each turn he
# typed after a message of the session, read from the transcript's structure: a user text entry (origin human when the
# runtime says it, no harness wrapper) that follows an assistant entry. distil reads them; the reader judges which
# correct the session. `said` is his words without the swearing (observe_rules.mistake_of), `quote` all of them.
_WRAPPED = ("Board comment from the owner", "[SYSTEM NOTIFICATION", "<task-notification", "<cross-session", "<webhook-payload",
            "<child-session-event", "Your prompt is ", "Your prompt follows", "<agent-message",
            "Another Claude session sent a message", "[Request interrupted")


def _his_words():
    """observe_rules.mistake_of (EM5/EM6: his words without the swearing), or None when no hook copy is beside this one."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.path.join(here, "hooks"), os.path.join(os.path.dirname(here), "kit", "hooks")):
        if os.path.isfile(os.path.join(d, "observe_rules.py")):
            import importlib.util
            try:
                spec = importlib.util.spec_from_file_location("_usage_observe_rules", os.path.join(d, "observe_rules.py"))
                mod = importlib.util.module_from_spec(spec)
                sys.path.insert(0, d)
                try:
                    spec.loader.exec_module(mod)
                finally:
                    sys.path.remove(d)
                return mod.mistake_of
            except Exception:  # noqa: BLE001 - the raw words are kept then
                return None
    return None


def owner_turns(path):
    """Each turn the owner typed after a message of the session: [{at, line, said, quote}], a repeated prompt once."""
    out, spoke, seen, clean = [], False, set(), _his_words()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = list(fh)
    except OSError:
        return []
    for n, line in enumerate(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isMeta") or e.get("isSidechain") or e.get("isCompactSummary"):
            continue
        if e.get("type") in ("assistant", "PLANNER_RESPONSE"):
            spoke = True
            continue
        if e.get("type") != "user" or e.get("toolUseResult") is not None:
            continue
        c = (e.get("message") or {}).get("content")
        text = c if isinstance(c, str) else "\n".join(b.get("text") or "" for b in c or []
                                                      if isinstance(b, dict) and b.get("type") == "text")
        kind = (e.get("origin") or {}).get("kind")
        if not text.strip() or (kind and kind != "human") or any(m in text[:400] for m in _WRAPPED):
            continue
        if spoke and text not in seen:
            seen.add(text)
            quote = re.sub(r"\s+", " ", text).strip()[:600]
            out.append({"at": str(e.get("timestamp") or ""), "line": n,
                        "said": ((clean(text) if clean else quote) or "(only swearing; his words are in the quote)")[:200],
                        "quote": quote})
    return out


# ---------------------------------------------------------------- R19: the breaches in the transcript (P4.1c)
# BL1 (origin/bl1, kit/breach.py) ported in the simpler form the simplicity review asks: only the matching of a breach to
# the rule it breaks, from the transcript this read already has; it goes in the session's row (the kit-usage branch
# keeps it) and nothing is printed into the session. The owner's corrections and full suite runs are logged by the
# observe hook (observe_rules.on_prompt, full_run); a Claude Code transcript only (agy's has no tool results to match).
# measured: 2026-12-05, BT1 ran tests/test_pl1_capabilities.py 8 times between 03:37 and 03:41 with nothing changed (the
# owner listed it: "the PL1 test run 7 times"); its third run with no change is where a flake is known and a loop starts
SAME_TEST_RUNS = 3
BREACH_RULES = {
    "suite rerun with nothing changed": "AGENTS.md 1 / LG1: never a third time for one cause; a failing suite is rerun "
                                        "only after a change",
    "test run killed at its timeout": "a long run goes in the background, never killed at a foreground timeout",
    "same test rerun": "run only the failing test until it passes, then the suite once (WASTE suite)",
    # LQ1 (the owner, 2026-12-10: "Were all your failures automatically logged ?"): what LQ1 did that matched none above
    "a kill that matched its own command": "a kill by pattern names a pid or a file, never text its own command line holds "
                                           "(LQ1 killed its own land twice with exit 144)",
    "a test run's output hidden by a pipe": "a long run goes in the background with its live log, never piped into "
                                            "tail, grep or head in the foreground (the owner: four hidden outputs)",
    "his rule not recorded": "D9-D11: a rule he states goes into the ledger in the same turn, with the check that holds it",
    "hand-over gap": "H2: what a session holds open (a task, a branch, a question) is on the board before it hands "
                     "over; each gap its hand-over check finds is its own breach",
    "post behind its branch": "H2: a running part's post says where it is; a branch newer than its post is the part's "
                              "breach, named by the hand-over check that reminded it",
    "said, not done": "D8/D9: a turn that says it will fix or run something runs it; saying it and ending is a failure "
                      "(the owner, 2026-12-10: \"Why do you say that then not run anything ? That in itself is a failure\")",
}
_SUITE_SEG = re.compile(r"^\s*(?:nohup\s+|timeout\s+\S+\s+|\w+=\S*\s+)*python3?\s+(?:-\w+\s+)*\S*run_all_tests\.py\b"
                        r"(?!.*--(?:list|help)\b)")
_TEST_FILE = re.compile(r"(?:python3?\s+(?:-\w+\s+)*(?:-m\s+(?:unittest|pytest)\s+(?:-\w+\s+)*)?|pytest\s+(?:-\w+\s+)*)"
                        r"((?:tests|kit/board|kit)[/.][\w/.]*?test_\w+)")
_KILLED = re.compile(r"^(?:Exit code (?:143|124|137)\b|Terminated\b)|\bTimed out\b|\btimed out after\b", re.I | re.M)
_CHANGE = re.compile(r"\bgit\s+(?:merge|commit|checkout|reset|revert|cherry-pick|rebase|stash\s+pop|apply|am)\b|"
                     r"\bsed\s+-i\b|\bpatch\b|\.write\(|open\([^)]*['\"][wa]\+?['\"]|\binstall\.py\b")
_WRITES = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def _suite_run(cmd):
    """The suites a command starts the runner on (its named words, sorted, as one key), or "" when it starts none."""
    for seg in re.split(r"&&|\|\||;|\||\n", str(cmd or "")):
        if _SUITE_SEG.search(seg):
            words = re.sub(r"\s+\d?>.*$", "", seg).split()
            tail = words[next(i for i, w in enumerate(words) if "run_all_tests" in w) + 1:]
            return " ".join(sorted(w for w in tail if not w.startswith("-"))) or "(unnamed)"
    return ""


def _tool_calls(path):
    """[(line, at, tool name, input, its result's text)] of a Claude Code transcript, in order."""
    calls, res = [], {}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for n, line in enumerate(fh):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                c = ((e.get("message") or {}).get("content") if isinstance(e, dict) else None) or []
                for b in c if isinstance(c, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        calls.append([n, str(e.get("timestamp") or ""), b.get("name"), b.get("input") or {}, b.get("id")])
                    elif b.get("type") == "tool_result":
                        res[b.get("tool_use_id")] = _text(b.get("content"))
    except OSError:
        return []
    return [(n, at, name, inp, res.get(tid, "")) for n, at, name, inp, tid in calls]


def _changes(name, inp, cmd):
    if name in _WRITES:
        p = str(inp.get("file_path") or inp.get("notebook_path") or "")
        return not re.search(r"^/tmp/|/scratchpad/|/\.kit/run/", p)
    return bool(cmd and _CHANGE.search(cmd))


# FL1 (k1-fl1b-1620): each kind names the ledger entry it breaks (kitcore.distil.BREACH_IDS, one table)
for _d in (os.path.dirname(os.path.abspath(__file__)),                    # installed: .kit/usage.py beside .kit/kitcore
           os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit")):   # this repo: scripts/
    if os.path.isdir(os.path.join(_d, "kitcore")) and _d not in sys.path:
        sys.path.insert(0, _d)
try:
    from kitcore.distil import BREACH_IDS  # noqa: E402
except ImportError:                       # no kitcore here: the rows carry no rule id; distil reads them by kind
    BREACH_IDS = {}


def breaches(path):
    """Each breach of a rule the session was given, matched in its transcript: [{kind, rule, at, line, evidence}]."""
    out, last_suite, changed, same, told = [], None, False, {}, set()

    def hit(kind, n, at, cmd):
        out.append({"kind": kind, "rule": BREACH_RULES[kind], "at": at, "line": n,
                    "evidence": re.sub(r"\s+", " ", cmd)[:200]})

    for n, at, name, inp, res in _tool_calls(path):
        cmd = str(inp.get("command") or "") if name == "Bash" else ""
        suite = _suite_run(cmd)
        if _changes(name, inp, cmd) and not suite:
            changed, same = True, {}
            continue
        if not cmd:
            continue
        if "handover.py" in cmd and "handover: STOPPED" in str(res or ""):     # H2: each gap printed is a breach
            for g in re.findall(r"^- (.+)$", str(res), re.M):
                hit("post behind its branch" if g.startswith("stale part ") else "hand-over gap", n, at, g)
            continue
        if _KILLED.search(str(res or "")[:300]) and (suite or _TEST_FILE.search(cmd)):
            hit("test run killed at its timeout", n, at, cmd)
        if suite:
            if last_suite == suite and not changed and not _changes(name, inp, cmd):
                hit("suite rerun with nothing changed", n, at, cmd)
            last_suite, changed = suite, False
            continue
        m = _TEST_FILE.search(cmd)
        if m:
            key = m.group(1)
            same[key] = same.get(key, 0) + 1
            if same[key] >= SAME_TEST_RUNS and (key, id(same)) not in told:
                told.add((key, id(same)))
                hit("same test rerun", n, at, cmd)
    out += _turn_breaches(path) + _runs_and_filters(path)
    for b in out:
        b["rule_id"] = BREACH_IDS.get(b["kind"], "D12")
    return out


_SELF_KILL = re.compile(r"\b(?:pkill\s+(?:-\S+\s+)*-f|xargs\s+(?:-\S+\s+)*kill)\b")
_PIPED = re.compile(r"\|\s*(?:tail|grep|head)\b")
_RULE = re.compile(r"\b(?:should(?:n't| not)?|must|always|never|supposed to|(?:a|the|new|my) rule)\b", re.I)
_PROMISE = re.compile(r"(?:\bI'll\b|\bI will\b|\bFixing (?:it|them|that|all|both|the)\b.{0,40}\bnow\b|\bnow\.\s*$|\bnext\b[^.]{0,60}\.\s*$)", re.I)
# DS1 (the owner, 2026-12-12: "Shouldn't a hook have fired to tell you to do instead of ask ?"): a turn whose last
# words ask him whether to do the work ("Shall I ...?", "Want me to ...?") instead of doing it
_ASKS = re.compile(r"(?:\b(?:shall|should) I\b|\b(?:do you )?want me to\b|\bwould you like me to\b|\bshould we\b)"
                   r"[^?]{0,300}\?\s*$", re.I)
_NOT_HIS = ("<task-notification", "[SYSTEM NOTIFICATION", "<cross-session", "Board comment from the owner", "Your prompt is ",
            "Another Claude session sent", "[Request interrupted")


def _turn_breaches(path):
    """LQ1: the breaches seen across a turn: his rule with no `ledger decide` after it; a last word that promises work with
    no tool call after it; a kill that matched its own command; a test run piped in the foreground."""
    out, turn = [], None

    def close(t):
        if not t:
            return
        if t["rule"] and not t["ledger"]:
            out.append({"kind": "his rule not recorded", "rule": BREACH_RULES["his rule not recorded"], "at": t["at"],
                        "line": t["n"], "evidence": t["prompt"][:200]})
        if t["last_text"] and _ASKS.search(t["last_text"].strip()) and not t["after"]:
            out.append({"kind": "asked instead of doing", "rule": BREACH_RULES["asked instead of doing"], "at": t["at"],
                        "line": t["text_n"], "evidence": re.sub(r"\s+", " ", t["last_text"])[-200:]})
        elif t["last_text"] and _PROMISE.search(t["last_text"]) and not t["after"]:
            out.append({"kind": "said, not done", "rule": BREACH_RULES["said, not done"], "at": t["at"], "line": t["text_n"],
                        "evidence": re.sub(r"\s+", " ", t["last_text"])[-200:]})

    res = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = [ln for ln in fh]
    except OSError:
        return []
    events = []
    for n, line in enumerate(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        c = (e.get("message") or {}).get("content")
        at = str(e.get("timestamp") or "")
        if e.get("type") == "user" and isinstance(c, str):
            events.append(("prompt", n, at, c))
            continue
        for b in c if isinstance(c, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_result":
                res[b.get("tool_use_id")] = _text(b.get("content"))
            elif b.get("type") == "text" and e.get("type") == "user":
                events.append(("prompt", n, at, b.get("text") or ""))
            elif b.get("type") == "text":
                events.append(("text", n, at, b.get("text") or ""))
            elif b.get("type") == "tool_use":
                events.append(("tool", n, at, (b.get("name"), b.get("input") or {}, b.get("id"))))
    for kind, n, at, x in events:
        if kind == "prompt":
            if any(str(x).lstrip().startswith(s) for s in _NOT_HIS):
                if turn and turn["last_text"] and not turn["after"] and _ASKS.search(turn["last_text"].strip()):
                    out.append({"kind": "asked instead of doing", "rule": BREACH_RULES["asked instead of doing"],
                                "at": turn["at"], "line": turn["text_n"],
                                "evidence": re.sub(r"\s+", " ", turn["last_text"])[-200:]})
                    turn["last_text"] = ""               # a question his next word answers is counted once
                continue
            close(turn)
            turn = {"n": n, "at": at, "prompt": re.sub(r"\s+", " ", str(x)).strip(), "rule": bool(_RULE.search(str(x))) and len(str(x)) >= 20,
                    "ledger": False, "last_text": "", "text_n": n, "after": False}
        elif kind == "text" and turn:
            turn["last_text"], turn["text_n"], turn["after"] = x, n, False
        elif kind == "tool":
            name, inp, tid = x
            cmd = str(inp.get("command") or "") if name == "Bash" else ""
            if turn:
                turn["after"] = True
                if "ledger decide" in cmd or "ledger observe" in cmd:
                    turn["ledger"] = True
            r = str(res.get(tid, ""))
            if cmd and _SELF_KILL.search(cmd) and r.lstrip().startswith("Exit code 144"):
                out.append({"kind": "a kill that matched its own command", "rule": BREACH_RULES["a kill that matched its own command"],
                            "at": at, "line": n, "evidence": re.sub(r"\s+", " ", cmd)[:200]})
            if cmd and "<<" not in cmd and _suite_run(cmd) and _PIPED.search(cmd) and not inp.get("run_in_background"):
                out.append({"kind": "a test run's output hidden by a pipe", "rule": BREACH_RULES["a test run's output hidden by a pipe"],
                            "at": at, "line": n, "evidence": re.sub(r"\s+", " ", cmd)[:200]})
    close(turn)
    return out + _closing_breaches(events)


# D18 (the owner, 2026-12-10: "what makes you, and every other job, still run the 141 suite run, when it's been retired
# to just single run relevant suits on land (and that's it) ?"): no session runs the suites; `kit.py land` does, once.
# D19 (same message: "filters should never be used, and outputs should always be shown"): a command's output piped into
# grep, tail or head hides what it said, and the hidden part is what makes a session run it again. Both logged (R21).
BREACH_RULES["a test-runner run outside land"] = ("D18: no session runs the suites; `kit.py land` runs the ones the change "
                                                  "reaches, once, on the merged tree")
BREACH_RULES["asked instead of doing"] = ("D12: a part runs its step to done without stopping; a turn never ends by asking "
                                          "the owner whether to do the work (a choice that is his is a `kit.py ask` post)")
BREACH_RULES["output filtered through a pipe"] = ("D19: live output is never piped through grep, tail, head or cut; a long one "
                                                  "goes whole to a log whose path is printed first")
_FILTER = re.compile(r"\|\s*(?:grep|egrep|rg|tail|head|cut)\b")


def _runs_and_filters(path):
    """D18: each run of the test runner the session started itself (its `--list` runs nothing); D19: one row for the
    commands whose output it filtered, with their count."""
    out, filtered = [], []
    for n, at, name, inp, res in _tool_calls(path):
        cmd = str(inp.get("command") or "") if name == "Bash" else ""
        if not cmd:
            continue
        if _suite_run(cmd):
            out.append({"kind": "a test-runner run outside land", "rule": BREACH_RULES["a test-runner run outside land"],
                        "at": at, "line": n, "evidence": re.sub(r"\s+", " ", cmd)[:200]})
        if _FILTER.search(_QUOTED_TEXT.sub("", cmd)):
            filtered.append((n, at, cmd))
    if filtered:
        n, at, cmd = filtered[0]
        out.append({"kind": "output filtered through a pipe", "rule": BREACH_RULES["output filtered through a pipe"], "at": at,
                    "line": n, "evidence": "%d command(s), the first: %s" % (len(filtered), re.sub(r"\s+", " ", cmd)[:160])})
    return out


_QUOTED_TEXT = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|<<-?\s*'?(\w+)'?.*?\n\1\b", re.S)


# F60 (P0.6): a turn the owner did not type (a launch, a session's message, a timer, a forwarded comment) ends with a
# single "·"; a closing summary there is logged, never refused (R21). F60's part sent 2,293 characters. 240 is the cap a
# "Done." message between sessions has (guard_rules, done_message_chars), the longest pointer the kit allows.
CLOSING_CHARS = 240               # signal: the "Done." message cap between sessions (guard_rules done_message_chars)
BREACH_RULES["a closing summary where '·' was due"] = ("F60 / say it once: a turn the owner did not type ends with a "
                                                       "single '·'; the result is in the post, never in the chat")


def _closing_breaches(events):
    """F60: each turn not typed by the owner whose closing text (after its last tool call) is a summary, not '·'."""
    out, cur = [], None

    def close(t):
        text = (t or {}).get("close", "").strip()
        if t and not t["his"] and text != "·" and len(text) > CLOSING_CHARS:
            out.append({"kind": "a closing summary where '·' was due", "rule": BREACH_RULES["a closing summary where '·' was due"],
                        "at": t["at"], "line": t["n"], "evidence": "%d characters: %s" % (len(text), re.sub(r"\s+", " ", text)[:160])})

    for kind, n, at, x in events:
        if kind == "prompt":
            s = str(x).lstrip()
            if s.startswith("[Request interrupted"):
                continue
            close(cur)
            cur = {"his": not any(s.startswith(p) for p in _NOT_HIS), "close": "", "n": n, "at": at}
        elif cur and kind == "text":
            cur["close"], cur["n"], cur["at"] = (cur["close"] + "\n" + str(x)).strip(), n, at
        elif cur and kind == "tool":
            cur["close"] = ""
    close(cur)
    return out


# ---------------------------------------------------------------- N5: work done by hand again
# The owner, 2026-11-26: "another thing that would help with context would be for AI to have the reflex to automatically
# script anything that it might deem useful ... Seems like ai would've never had that token efficiency planning unless I
# explicitly asked". The rule (ledger R34): a task done again becomes one script before its third time. Each shell
# command is read as its shape (program, sub-command, flags; ids, paths, hashes, numbers and quoted text removed; a
# heredoc by its first statements); a shape run 3 times in a session, or 3 times over 2 sessions, that no script written
# in between replaced, is one breach row. A kit command or a script run from its file is already the script; reading
# and routine git are not work to script.
# measured: 2026-12-09, one session sent a pull request by hand 7 times, synced .kit/ by hand about 6 times and reran
# the runner's "red on main too?" by hand 4 times; the rule says before the third time
HAND_RUNS = 3
BREACH_RULES["a script written again"] = ("R34 (SL1): a script written in a third session becomes a kit command (add or "
                                          "extend one, `kit.py library`), never written a third time")
BREACH_RULES["a kit command redone by hand"] = ("R34 (SL1): a kit command that exists is used, never redone by hand "
                                                "(`kit.py library` names it and where to extend it)")
BREACH_RULES["work done by hand again"] = ("N5 (R34): a task done again becomes one script with one entry point before "
                                           "its third time; a kit command that exists is used, never redone by hand")
_ROUTINE = {"cd", "ls", "cat", "head", "tail", "less", "wc", "grep", "rg", "find", "echo", "pwd", "sed", "awk", "nl",
            "diff", "tree", "stat", "file", "jq", "sort", "uniq", "date", "which", "type", "du", "df", "true", "sleep",
            "printf", "readlink", "realpath", "mkdir", "touch", "kill", "ps", "env", "export", "source", "cut", "tr",
            "xargs", "tee", "pgrep", "for", "do", "done", "while", "if", "then", "else", "fi", "{", "}", "(", ")", "test",
            "[", "rm", "cp", "mv", "basename", "dirname", "set", "unset", "exit", "return", "read", "local", "~<v>",
            "break", "continue", "exec", ":", "uptime", "cmp", "free", "nproc", "id", "whoami", "hostname", "uname"}
_ROUTINE_GIT = {"status", "log", "diff", "show", "add", "commit", "push", "fetch", "branch", "rev-parse", "checkout",
                "switch", "remote", "ls-files", "ls-remote", "config", "blame", "grep", "stash", "rm", "mv", "restore",
                "ls-tree", "rev-list", "merge-base", "cat-file", "for-each-ref", "show-ref", "describe", "reflog",
                "shortlog", "name-rev", "init", "symbolic-ref", "worktree list"}
# measured: on this machine's 60 largest Claude Code transcripts (2026-12-10), 2 statements made distinct edit
# scripts one shape (11 sessions flagged for `p=...; s=open(p).read()`); 4 keep a repeated script and part distinct ones
HEREDOC_STATEMENTS = 4
_WRITES_FILE = re.compile(r"open\([^)]*['\"][wa]b?\+?['\"]|\.write_(?:text|bytes)\(|json\.dump\(|os\.replace\(|shutil\.(?:copy|move)")
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_VALUE = re.compile(r"(?:https?://[^/\s]+)?(?:/[\w.@%+~:-]*)+|\b[0-9a-f]{7,40}\b|\b\d[\w.:-]*|[\w.-]+\.(?:py|sh|js|json|md|txt|html)\b")


def _seg_shape(seg):
    seg = re.sub(r"^[\w]+=\$\(|^\$?\(+|\)+$", "", seg.strip())          # `n=$(grep ...)`, `(cd x` are their command
    words = [w for w in seg.split() if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w)]
    while words and words[0].lstrip("($") in ("time", "timeout", "nohup", "sudo", "env"):
        words = words[2:] if words[0].lstrip("($") == "timeout" else words[1:]
    if not words or not words[0].lstrip("($"):
        return ""
    prog = os.path.basename(words[0].lstrip("($"))
    sub = next((w for w in words[1:] if not w.startswith("-") and w not in ("<v>", "-")), "")
    if prog in _ROUTINE or (prog == "git" and sub in _ROUTINE_GIT):
        return ""
    script = any(not w.startswith("-") and w != "<s>" for w in words[1:])
    if re.fullmatch(r"python[0-9.]*|node|bash|sh", prog) and script or KIT_CMD.search(seg) or TEST_CMD.search(seg):
        return ""                                          # a script run from its file, a kit command, the tests: scripted
    flags = sorted({w.split("=")[0] for w in words[1:] if w.startswith("-") and len(w) < 30})
    return " ".join([prog] + ([sub] if sub and prog in ("git", "gh", "docker", "npm", "kubectl") else []) + flags)


def cmd_shape(cmd):
    """A shell command's shape, '' for one that is no work to script (reading, routine git, a script or kit command)."""
    cmd = str(cmd or "")
    m = re.search(r"<<-?\s*['\"]?(\w+)['\"]?\n(.*?)(?:\n\1\b|$)", cmd, re.S)
    c = None if m else re.search(r"\b(python[0-9.]*|node)\s+(?:-\w+\s+)*-[ce]\s+(['\"])(.*?)\2", cmd, re.S)
    head = cmd[:m.start()] if m else (cmd[:c.start()] + c.group(1) + " -" + cmd[c.end():]) if c else cmd
    heredoc = ""
    if m or c:                                             # inline code by its first statements, values taken out
        code = m.group(2) if m else c.group(3)
        if _WRITES_FILE.search(code):
            return ""                                      # code that writes a file is an edit, like Edit: not a repeat
        stmts = [x.strip() for x in re.split(r"[\n;]", code) if x.strip() and not x.strip().startswith("#")][:HEREDOC_STATEMENTS]
        heredoc = " <<" + "; ".join(re.sub(r"\s+", " ", _VALUE.sub("<v>", _QUOTED.sub("<s>", x)))[:60] for x in stmts)
    head = _VALUE.sub("<v>", _QUOTED.sub("<s>", head))
    # a pipeline is its first command (what follows a single | only filters what it printed)
    segs = [re.split(r"(?<!\|)\|(?!\|)", seg)[0] for seg in re.split(r"&&|\|\||;|\n", head)]
    shapes = [x for x in (_seg_shape(seg.strip()) for seg in segs) if x]
    if heredoc and not shapes:
        prog = os.path.basename((head.split() or [""])[0])
        shapes = [prog + " -"] if prog else []
    return (" && ".join(dict.fromkeys(shapes)) + heredoc) if shapes else ""


def _script_written(name, inp):
    p = str(inp.get("file_path") or "") if name in _WRITES else ""
    return bool(re.search(r"\.(?:py|sh|js|mjs)$", p)) and not re.search(r"(?:^|/)tests?/|test_[^/]*$", p)


def hand_shapes(path):
    """{shape: [the lines it ran at]} of a Claude Code transcript's shell commands; a shape seen before a script was
    written is closed by it (its count starts again)."""
    runs = {}
    for n, at, name, inp, _res in _tool_calls(path):
        if _script_written(name, inp):
            runs = {k: [] for k in runs}                     # the work written down: what ran by hand before is closed
            continue
        if name != "Bash":
            continue
        shape = cmd_shape(inp.get("command"))
        if shape:
            runs.setdefault(shape, []).append((n, at, str(inp.get("command") or "")))
    return runs


def repeats(path, earlier=None):
    """N5's breach rows: a shape run HAND_RUNS times in this session, or that often with the runs of earlier sessions
    (`earlier`: {shape: runs}, at least one), each once. -> (rows, {shape: runs here}) for the usage row."""
    out, counts = [], {}
    for shape, runs in hand_shapes(path).items():
        if not runs:
            continue
        counts[shape] = len(runs)
        before = int((earlier or {}).get(shape) or 0)
        if len(runs) >= HAND_RUNS or (before and before + len(runs) >= HAND_RUNS):
            k = max(0, HAND_RUNS - before - 1) if len(runs) < HAND_RUNS else HAND_RUNS - 1
            n, at, cmd = runs[min(k, len(runs) - 1)]
            out.append({"kind": "work done by hand again", "rule": BREACH_RULES["work done by hand again"], "at": at,
                        "line": n, "shape": shape, "count": len(runs) + before, "sessions": 2 if before else 1,
                        "evidence": re.sub(r"\s+", " ", cmd)[:200]})
    return out, counts


def earlier_shapes(root, session_id=""):
    """{shape: runs} over this clone's earlier usage rows (their `hand_shapes`)."""
    got = {}
    for r in local_rows(root):
        if r.get("session_id") == session_id:
            continue
        for k, v in (r.get("hand_shapes") or {}).items():
            got[k] = got.get(k, 0) + int(v or 0)
    return got


# ---------------------------------------------------------------- claude-code-remote records

def ccr_row(rec):
    """A saved get_session record (the `ccr` object, or the flat row the backfill wrote) -> a row."""
    c = rec.get("ccr") if isinstance(rec.get("ccr"), dict) else rec
    meta = c.get("external_metadata") or {}
    u = c.get("usage") if isinstance(c.get("usage"), dict) else (meta.get("usage") or {})
    ctx = meta.get("context_usage") or {}
    used = c.get("used_tokens") if c.get("used_tokens") is not None else ctx.get("used_tokens")
    br = c.get("branches") or list((meta.get("current_branches") or {}).values())
    model = c.get("model") or (c.get("session_context") or {}).get("model") or c.get("configured_model")
    t0, t1 = _ts(c.get("created_at") or ""), _ts(c.get("updated_at") or "")
    row = {
        "schema": SCHEMA, "source": "ccr", "session_id": c.get("id"), "title": c.get("title"),
        "parent_session_id": c.get("parent_session_id"), "tags": c.get("tags") or [],
        "branch": (br[0] if isinstance(br, list) and br else br) or None, "model": model,
        "started": t0.isoformat() if t0 else None, "ended": t1.isoformat() if t1 else None,
        "wall_s": round((t1 - t0).total_seconds()) if t0 and t1 else None,
        "tokens": {"input": u.get("input_tokens"), "output": u.get("output_tokens"),
                   "cache_read": u.get("cache_read_tokens"), "cache_write": u.get("cache_write_tokens")},
        "cost_usd": u.get("cost_usd"), "context_now": used, "first_prompt": "",
        "sources": c.get("sources"), "worker_epoch": c.get("worker_epoch"),
    }
    row["role"], row["part"] = classify(row, c.get("title"))
    row["cost_usd_all"] = row["cost_usd"]
    row["tokens_all"] = row["tokens"]
    row["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row["recorded_by"] = "usage.py import-ccr"
    return row


def import_ccr(root, path):
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            row = ccr_row(rec)
            if row["session_id"] and (row["tokens"].get("output") is not None or row["cost_usd"] is not None):
                rows.append(row)
    d = os.path.join(run_dir(root), "ccr")
    os.makedirs(d, exist_ok=True)
    for row in rows:
        with open(os.path.join(d, "%s.json" % row["session_id"]), "w", encoding="utf-8") as fh:
            json.dump(row, fh, ensure_ascii=False)
    return rows


def _read_rows(files):
    rows = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def all_rows(root, extra=()):
    rows = local_rows(root)
    for p in glob.glob(os.path.join(run_dir(root), "ccr", "*.json")):
        try:
            with open(p, encoding="utf-8") as fh:
                rows.append(json.load(fh))
        except (OSError, ValueError):
            pass
    for f in extra:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return merge_rows(ledger_rows(root), rows)


# ---------------------------------------------------------------- compare

def cut_time(root, spec, kit_repo=None, rows=()):
    """A kit commit or a date/datetime. A commit's time: from git (the kit's repo, then the project); in a shallow
    clone that lacks it, from the rows that ran under it (their kit_date) or the project's manifest; last, one
    bounded fetch of that commit."""
    repos = [r for r in (kit_repo, os.path.dirname(HERE), root) if r]
    for repo in repos:
        rc, out = git(repo, "log", "-1", "--format=%cI", spec, "--")
        if rc == 0 and out:
            return _ts(out), "commit %s (%s)" % (spec, out)
    if re.fullmatch(r"[0-9a-f]{6,40}", spec):
        for r in rows:
            kc, kd = str(r.get("kit_commit") or ""), r.get("kit_date")
            if kd and kc and (kc.startswith(spec) or spec.startswith(kc)):
                return _ts(kd), "commit %s (%s, from the ledger's rows)" % (spec, kd)
        kc, kd = kit_version(root)
        if kd and kc and (kc.startswith(spec) or spec.startswith(kc)):
            return _ts(kd), "commit %s (%s, from .kit/manifest.json)" % (spec, kd)
        for repo in repos:
            if git(repo, "fetch", "-q", "--depth=1", "origin", spec)[0] == 0:
                rc, out = git(repo, "log", "-1", "--format=%cI", "FETCH_HEAD", "--")
                if rc == 0 and out:
                    return _ts(out), "commit %s (%s, fetched)" % (spec, out)
        raise SystemExit("usage compare: commit %s is not in this clone, the ledger or the manifest, and could not "
                         "be fetched; give its date instead (--before 2026-11-23T01:25:19+00:00)" % spec)
    t = _ts(spec if "T" in spec or len(spec) > 10 else spec + "T00:00:00+00:00")
    if t is None:
        raise SystemExit("usage compare: %r is neither a commit nor a date" % spec)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t, "date %s" % t.isoformat()


def _when(row):
    return _ts(row.get("kit_date") or "") or _ts(row.get("started") or "")


def _cost(r):
    return float(r.get("cost_usd_all") if r.get("cost_usd_all") is not None else (r.get("cost_usd") or 0))


def _tot(d):
    d = d or {}
    return sum(int(d.get(k) or 0) for k in ("input", "output", "cache_read", "cache_write"))


METRICS = [
    ("tokens (all, incl. cache)", lambda r: _tot(r.get("tokens_all") or r.get("tokens"))),
    ("output tokens", lambda r: (r.get("tokens_all") or r.get("tokens") or {}).get("output")),
    ("cache read", lambda r: (r.get("tokens_all") or r.get("tokens") or {}).get("cache_read")),
    ("cost $", lambda r: r.get("cost_usd_all") if r.get("cost_usd_all") is not None else r.get("cost_usd")),
    ("cost $ per owner turn", lambda r: (r.get("cost_usd_all") or r.get("cost_usd") or 0) / r["owner_turns"]
     if r.get("owner_turns") else None),
    ("cost $ per hour", lambda r: (r.get("cost_usd_all") if r.get("cost_usd_all") is not None else r.get("cost_usd"))
     / (r["wall_s"] / 3600.0) if (r.get("wall_s") or 0) >= 600 else None),
    ("commits", lambda r: (r.get("work") or {}).get("commits") if r.get("work") else None),
    ("lines changed", lambda r: ((r["work"].get("lines_added", 0) + r["work"].get("lines_deleted", 0))
                                 if r.get("work") else None)),
    ("cost $ per commit", lambda r: _cost(r) / r["work"]["commits"] if (r.get("work") or {}).get("commits") else None),
    ("cost $ per 100 lines changed", lambda r: 100.0 * _cost(r) / (r["work"]["lines_added"] + r["work"]["lines_deleted"])
     if r.get("work") and (r["work"].get("lines_added", 0) + r["work"].get("lines_deleted", 0)) else None),
    ("tests run", lambda r: r.get("tests_run")),
    ("API calls", lambda r: r.get("api_calls")),
    ("tool calls", lambda r: r.get("tool_calls")),
    ("board bytes (read+write)", lambda r: ((r.get("board") or {}).get("read_bytes", 0)
                                            + (r.get("board") or {}).get("write_bytes", 0)
                                            + (r.get("board") or {}).get("cli_bytes", 0)) if r.get("board") is not None else None),
    ("context (peak; ccr: last)", lambda r: r.get("context_peak") or r.get("context_now")),
    ("wall minutes", lambda r: r["wall_s"] / 60 if r.get("wall_s") is not None else None),
    ("subagents", lambda r: r.get("agents_spawned")),
]


def summarize(rows):
    out = {"n": len(rows)}
    for name, f in METRICS:
        vals = []
        for r in rows:
            try:
                v = f(r)
            except (TypeError, ZeroDivisionError, KeyError):
                v = None
            if v is not None:
                vals.append(float(v))
        out[name] = {"n": len(vals), "median": statistics.median(vals) if vals else None,
                     "total": sum(vals) if vals else None}
    return out


def compare(rows, t_before, t_after, role=None, project=None, prefixes=None):
    groups = {"before": [], "after": []}
    for r in rows:
        if role and r.get("role") != role:
            continue
        if prefixes and not str(r.get("part") or "").upper().startswith(tuple(x.upper() for x in prefixes)):
            continue
        if project and r.get("project") != project and project not in str(r.get("sources") or ""):
            continue
        w = _when(r)
        if w is None:
            continue
        if w <= t_before:
            groups["before"].append(r)
        if w >= t_after:
            groups["after"].append(r)
    res = {}
    for g, rs in groups.items():
        by_role = {}
        for r in rs:
            by_role.setdefault(r.get("role") or "other", []).append(r)
        res[g] = {k: summarize(v) for k, v in sorted(by_role.items())}
    return res


def _fmt(v, name):
    if v is None:
        return "-"
    if "$" in name:
        return "%.2f" % v
    if v >= 1e6:
        return "%.1fM" % (v / 1e6)
    if v >= 1e4:
        return "%.0fk" % (v / 1e3)
    return ("%.1f" % v) if v != int(v) else "%d" % v


def render(res, label_b, label_a):
    roles = sorted(set(res["before"]) | set(res["after"]))
    L = ["# Usage: before (%s) vs after (%s)" % (label_b, label_a), ""]
    for role in roles:
        b, a = res["before"].get(role), res["after"].get(role)
        L += ["## %s (sessions: before %d, after %d)" % (role, b["n"] if b else 0, a["n"] if a else 0), "",
              "| per session | before median (n) | after median (n) | change | before total | after total |",
              "|---|---|---|---|---|---|"]
        for name, _ in METRICS:
            mb = (b or {}).get(name) or {}
            ma = (a or {}).get(name) or {}
            ch = "-"
            if mb.get("median") and ma.get("median") is not None:
                ch = "%+.0f%%" % (100.0 * (ma["median"] - mb["median"]) / mb["median"])
            L.append("| %s | %s (%d) | %s (%d) | %s | %s | %s |" % (
                name, _fmt(mb.get("median"), name), mb.get("n", 0), _fmt(ma.get("median"), name), ma.get("n", 0), ch,
                _fmt(mb.get("total"), name), _fmt(ma.get("total"), name)))
        L.append("")
    if not roles:
        L.append("no rows on either side of the cut")
    return "\n".join(L)


# ---------------------------------------------------------------- the hook

# ---------------------------------------------------------------- P4.1b: the chat log
# The conversation, kept where a later session can search it (`kit.py find`): the owner's messages and the assistant's
# text to him, verbatim; tool calls and their results left out (git keeps what they changed); no summary (that needs a
# model). One file per session, `chats/<date>-<session>.md` on the kit-usage branch (the trunk never carries them),
# through the same secret shapes that guard a commit.
CHATS = "chats"
_SECRET_SHAPES = (r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
                  r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END[^\n]*-----|$)",
                  r"\bxox[abposr]-[A-Za-z0-9-]{10,}", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}", r"\bAIza[0-9A-Za-z_-]{35}\b",
                  r"\b[rs]k_live_[0-9A-Za-z]{20,}", r"\bhf_[A-Za-z0-9]{34,}\b")


def _secret_shapes():
    """kitcore.landing's VALUES when the kit is next to this script (one list), else the copy above."""
    try:
        sys.path.insert(0, os.path.join(HERE, "kit") if os.path.isdir(os.path.join(HERE, "kit", "kitcore")) else HERE)
        from kitcore import landing as _landing
        return [rx for _, rx in _landing.VALUES]
    except Exception:  # noqa: BLE001
        return list(_SECRET_SHAPES)


def redact(text):
    for rx in _secret_shapes():
        text = re.sub(rx, "[secret removed]", text)
    return text


def chat_turns(path):
    """[(who, text)] of one transcript: 'owner' for his messages, 'assistant' for its text; nothing else."""
    out = []
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            t = e.get("type")
            if t == "USER_INPUT":
                txt = re.sub(r"</?USER_REQUEST>", "", str(e.get("content") or "")).strip()
                if txt:
                    out.append(("owner", txt))
            elif t == "PLANNER_RESPONSE":
                txt = str(e.get("content") or e.get("text") or "").strip()
                if txt:
                    out.append(("assistant", txt))
            elif t in ("user", "assistant"):
                if e.get("isMeta") or e.get("isCompactSummary") or e.get("toolUseResult") is not None or e.get("isSidechain"):
                    continue
                c = (e.get("message") or {}).get("content")
                if t == "user":
                    if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                        continue
                    txt = _text(c).strip()
                    if txt and not txt.startswith(NOTICE) and not txt.startswith(RECEIVED):
                        out.append(("owner", txt))
                else:
                    txt = "\n".join(b.get("text") or "" for b in (c if isinstance(c, list) else [])
                                     if isinstance(b, dict) and b.get("type") == "text").strip()
                    if isinstance(c, str):
                        txt = c.strip()
                    if txt:
                        out.append(("assistant", txt))
    return out


DECISION = re.compile(r"(?i)\b(always|never|from now on|don'?t|do not|stop (?:doing|asking)|i want|i decide|decided|"
                      r"the rule|must|no more|every time|make it)\b")


def last_turn(path):
    """(the owner's last message, [what each tool call after it wrote]) of a Claude Code transcript."""
    owner, writes = "", []
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return owner, writes
    with fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("isSidechain"):
                continue
            c = (e.get("message") or {}).get("content")
            if e.get("type") == "user" and not e.get("isMeta") and e.get("toolUseResult") is None:
                if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                    continue
                txt = _text(c).strip()
                if txt and not txt.startswith(NOTICE) and not txt.startswith(RECEIVED):
                    owner, writes = txt, []
            elif e.get("type") == "assistant" and isinstance(c, list):
                writes += [json.dumps(b.get("input") or {}, ensure_ascii=False) for b in c
                           if isinstance(b, dict) and b.get("type") == "tool_use"]
    return owner, writes


def unquoted_decision(path):
    """P4.1b: one line when the owner's message of this turn reads as a decision or a rule and nothing written in the
    turn (a comment, a ledger entry, a post: any tool call's input) quotes it; '' otherwise."""
    owner, writes = last_turn(path)
    if not owner or not DECISION.search(owner):
        return ""
    norm = lambda t: re.sub(r"\s+", " ", t.replace("\\n", " ")).strip().lower()   # noqa: E731
    said = norm(" ".join(writes))
    parts = [norm(p) for p in re.split(r"[.!?\n]+", owner) if len(norm(p)) >= 15]
    if any(p in said for p in parts) or (len(norm(owner)) < 15 and norm(owner) in said):
        return ""
    return ("The owner's message this turn reads as a decision or a rule (\"%s\") and nothing written this turn quotes "
            "it: record it with his words (a comment on its post, or `kit.py ledger observe --kind rule --quote ...`)."
            % _short_quote(owner))


def _short_quote(t, n=120):
    t = " ".join(t.split())
    return t if len(t) <= n else t[:n - 3] + "..."


def chat_markdown(path, session_id="", started=""):
    turns = chat_turns(path)
    if not turns:
        return ""
    head = "# Chat %s%s\n" % (session_id or os.path.basename(path), (" (%s)" % started) if started else "")
    body = "".join("\n## %s\n\n%s\n" % ("Owner" if who == "owner" else "Assistant", txt) for who, txt in turns)
    return redact(head + body)


def chat_name(row):
    day = str(row.get("started") or row.get("ended") or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(row.get("session_id") or "session"))[:60]
    return "%s-%s.md" % (day, sid)


def save_chat(root, tp, row):
    """The session's chat log into .kit/run/chats/ (the next push carries it to the kit-usage branch)."""
    md = chat_markdown(tp, row.get("session_id", ""), row.get("started", ""))
    if not md:
        return ""
    d = os.path.join(run_dir(root), CHATS)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, chat_name(row))
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(md)
    return p


# ---------------------------------------------------------------- IM1: every past cloud session's chat
# The owner, 2026-12-12: "How far can you go back for transcript import?" ... "Yes". claude-code-remote serves every
# cloud session's events back to July; chat saving (save_chat, above) began 2026-12-09. list_sessions and list_events
# are the model's tools, never this script's: `ccr-chats` prints the next calls, then harvests their replies from this
# session's own transcript (an inline reply, or the file the harness saved a large one to) and files each finished
# session through save_chat itself, from a transcript rebuilt from its events, so the file is the one its own Stop hook
# would have written. A chat already filed (here or on kit-usage) is never written again; push lays local chats over
# the branch's, so writing one would rewrite it.
CCR_TRIES = 3   # a reply that failed this often (a timeout, a gone file, a refusal) is said "not served", never filed
CCR = "ccr"                                               # .kit/run/usage/ccr/: state.json and the pages in progress
OWNER_ORIGINS = ("android", "web_claude_ai", "claude_code_cli")
LIST_EVENTS, LIST_SESSIONS = "mcp__claude-code-remote__list_events", "mcp__claude-code-remote__list_sessions"
_SAVED_TO = re.compile(r"saved to:? (/\S+?\.(?:txt|json))")   # "Output has been saved to X." / "Full output saved to: X"


def ccr_reply(text):
    """The `ccr` object of a claude-code-remote reply (the JSON line inside its untrusted-data wrapper), or None."""
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d.get("ccr") if isinstance(d.get("ccr"), dict) else d
    return None


def ccr_line(ev):
    """One list_events event -> the Claude Code transcript line it was, or None (only user and assistant events)."""
    if not isinstance(ev, dict):
        return None
    kind = next((k for k in ("user", "assistant") if isinstance(ev.get(k), dict)), None)
    if not kind:
        return None
    body = ev[kind]
    ca = body.get("internal_anthropic_catchall") if isinstance(body.get("internal_anthropic_catchall"), dict) else {}
    msg = ca.get("message")
    if not isinstance(msg, dict):
        return None
    line = {"type": kind, "uuid": body.get("uuid"), "message": msg,
            "timestamp": ca.get("timestamp") or ev.get("created_at"), "sessionId": ca.get("session_id")}
    if ca.get("tool_use_result") is not None:
        line["toolUseResult"] = ca["tool_use_result"]
    if ca.get("parent_tool_use_id"):
        line["isSidechain"] = True
    for k in ("isMeta", "isCompactSummary"):
        if ca.get(k):
            line[k] = True
    cwd = next((v.get("cwd") for v in (ca.get("wire_ingest_context") or {}).values()
                if isinstance(v, dict) and v.get("cwd")), None) if isinstance(ca.get("wire_ingest_context"), dict) else None
    if cwd:
        line["cwd"] = cwd
    return line


def ccr_transcripts(events):
    """{local session id: [transcript lines]} of one cloud session's events (any order, repeats dropped). The chat logs
    are named by the local id (the events' own session_id); an event that carries none (a typed message) goes with
    the one before it, or the first one after."""
    lines, seen = [], set()
    for ev in sorted(events, key=lambda e: str(e.get("created_at") or "")):
        ln = ccr_line(ev)
        if ln and ln.get("uuid") not in seen:
            seen.add(ln.get("uuid"))
            lines.append(ln)
    first = next((ln["sessionId"] for ln in lines if ln.get("sessionId")), None)
    out, cur = {}, first
    for ln in lines:
        cur = ln.get("sessionId") or cur
        if cur:
            ln["sessionId"] = cur
            out.setdefault(cur, []).append(ln)
    return out


def repo_of(lines):
    """The repository a session worked in, from its events' cwd (a cloud /home/user/<repo>, a computer's
    /home/<name>/<repo> or /Users/<name>/<repo>), or None."""
    rx = r"^(?:/home/[^/]+|/Users/[^/]+|/root)/([^/.][^/]*)"
    got = Counter(m.group(1) for m in (re.match(rx, str(ln.get("cwd") or "")) for ln in lines) if m)
    return got.most_common(1)[0][0] if got else None


def _ccr_dir(root):
    return os.path.join(run_dir(root), CCR)


def ccr_state(root):
    try:
        with open(os.path.join(_ccr_dir(root), "state.json"), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    for k in ("sessions", "pages", "done", "failed"):
        st.setdefault(k, {})
    st.setdefault("list", {"after": None, "complete": False})
    return st


def _ccr_save(root, st):
    os.makedirs(_ccr_dir(root), exist_ok=True)
    tmp = os.path.join(_ccr_dir(root), "state.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False)
    os.replace(tmp, os.path.join(_ccr_dir(root), "state.json"))


def _reply_text(content):
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict))
    return str(content or "")


def ccr_calls(tp):
    """[(tool, input, reply object or None, error text)] of every list_sessions / list_events call in a transcript,
    the reply read inline or from the file the harness saved it to."""
    uses, out = {}, []
    try:
        fh = open(tp, encoding="utf-8", errors="replace")
    except (OSError, TypeError):
        return out
    with fh:
        for line in fh:
            if LIST_EVENTS not in line and LIST_SESSIONS not in line and "tool_result" not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            c = (e.get("message") or {}).get("content") if isinstance(e, dict) else None
            for b in c if isinstance(c, list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("name") in (LIST_EVENTS, LIST_SESSIONS):
                    uses[b.get("id")] = (b["name"], b.get("input") or {})
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses:
                    name, inp = uses.pop(b["tool_use_id"])
                    text = _reply_text(b.get("content"))
                    m = _SAVED_TO.search(text)
                    if m:
                        try:
                            with open(m.group(1), encoding="utf-8", errors="replace") as rf:
                                text = rf.read()
                        except OSError as exc:
                            out.append((name, inp, None, "its saved reply %s is gone (%s)" % (m.group(1), exc)))
                            continue
                    rep = ccr_reply(text)
                    err = "" if rep is not None and not b.get("is_error") else (text.strip()[:200] or "empty reply")
                    out.append((name, inp, rep if not err else None, err))
    return out


def _filed(root, st, ref="origin/" + BRANCH):
    """(the local ids whose chat is filed, here or on kit-usage; {cloud id: [local ids]} from the usage rows)."""
    names = {os.path.basename(f) for f in local_chats(root)}
    rc, lst = git(root, "ls-tree", "--name-only", ref, CHATS + "/")
    names |= {os.path.basename(x) for x in lst.splitlines()} if rc == 0 else set()
    ids = {re.sub(r"^\d{4}-\d{2}-\d{2}-", "", n)[:-3] for n in names if n.endswith(".md")}
    local = {}
    for r in ledger_rows(root):
        if r.get("ccr_session_id") and r.get("session_id"):
            local.setdefault(r["ccr_session_id"], set()).add(str(r["session_id"]))
    for cid, d in st["done"].items():
        local.setdefault(cid, set()).update(d.get("local") or [])
    return ids, local


def ccr_harvest(root, tp, st):
    """Fold this transcript's list_sessions / list_events replies into the state. -> pages taken."""
    n = 0
    for name, inp, rep, err in ccr_calls(tp):
        if name == LIST_SESSIONS:
            if rep is None or inp.get("children") or inp.get("tags"):
                continue
            for s in rep.get("data") or []:
                if isinstance(s, dict) and s.get("id"):
                    st["sessions"][s["id"]] = {k: s.get(k) for k in ("title", "created_at", "origin", "session_status",
                                                                      "parent_session_id")}
            if inp.get("after_id", None) == st["list"]["after"] or not inp.get("after_id"):
                st["list"]["after"] = rep.get("last_id") or st["list"]["after"]
                st["list"]["complete"] = st["list"]["complete"] or not rep.get("has_more")
            n += 1
            continue
        sid = str(inp.get("session_id") or "")
        if not sid or sid in st["done"] or inp.get("after_id"):
            continue
        if rep is None:                                   # read again next round; given up after CCR_TRIES
            f = st["failed"].setdefault(sid, {"tries": 0, "seen": []})
            mark = "%s|%s" % (inp.get("before_id") or "", err)
            if mark not in f["seen"]:
                f["seen"].append(mark)
                f["tries"] += 1
                f["why"] = err
            if f["tries"] >= CCR_TRIES:
                st["done"][sid] = {"status": "unserved", "why": err}
                st["pages"].pop(sid, None)
            continue
        key = str(inp.get("before_id") or "")
        pg = st["pages"].setdefault(sid, {})
        if key in pg:
            continue
        f = os.path.join(_ccr_dir(root), "pages", re.sub(r"[^A-Za-z0-9_-]", "", sid), (key or "newest") + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(rep.get("data") or [], fh, ensure_ascii=False)
        pg[key] = {"file": f, "first_id": rep.get("first_id"), "has_more": bool(rep.get("has_more"))}
        n += 1
    return n


def _next_before(pages):
    """The before_id the session's next page needs, "" when its newest page is still to read, None when complete."""
    if "" not in pages:
        return ""
    key = ""
    for _ in range(len(pages) + 1):
        p = pages.get(key)
        if p is None:
            return key
        if not p["has_more"] or not p.get("first_id"):
            return None
        key = p["first_id"]
    return None


def ccr_file(root, st, sid, here=None):
    """A session whose pages are all read: each local id's chat written through save_chat, unless filed. -> written."""
    events = []
    for key, p in list(st["pages"].get(sid, {}).items()):
        try:
            with open(p["file"], encoding="utf-8") as fh:
                events += json.load(fh)
        except (OSError, ValueError):                     # never a chat cut short: that page is read again
            st["pages"][sid].pop(key, None)
            return []
    filed, local = _filed(root, st)
    here = here or os.path.basename(os.path.abspath(root))
    if local.get(sid) and local[sid] & filed and all(l.startswith("cse_") for l in ccr_transcripts(events)):
        # a session on the owner's computer: its events say cse_..., its own save there used the CLI's local id,
        # which its usage row names: filed already, under that name
        st["done"][sid] = {"status": "filed", "local": sorted(local[sid])}
        st["pages"].pop(sid, None)
        return []
    rec = {"status": "empty", "local": []}
    wrote = []
    for lid, lines in ccr_transcripts(events).items():
        rec["local"].append(lid)
        repo = repo_of(lines)
        if repo and repo != here:
            rec.update(status="elsewhere", repo=repo)
            continue
        if lid in filed:
            rec["status"] = "filed" if rec["status"] == "empty" else rec["status"]
            continue
        tx = os.path.join(_ccr_dir(root), "tx", re.sub(r"[^A-Za-z0-9_-]", "", lid) + ".jsonl")
        os.makedirs(os.path.dirname(tx), exist_ok=True)
        with open(tx, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(ln, ensure_ascii=False) + "\n" for ln in lines))
        times = sorted(t for t in (_ts(ln.get("timestamp")) for ln in lines if ln.get("timestamp")) if t)
        out = save_chat(root, tx, {"session_id": lid, "started": times[0].isoformat() if times else ""})
        os.unlink(tx)
        if out:
            wrote.append(out)
            rec["status"] = "written"
    st["done"][sid] = rec
    for p in st["pages"].pop(sid, {}).values():
        try:
            os.unlink(p["file"])
        except OSError:
            pass
    return wrote


def ccr_order(st):
    """The sessions still to read: the owner's own first (android, web, CLI), then the rest, newest first."""
    todo = [(sid, s) for sid, s in st["sessions"].items() if sid not in st["done"]]
    todo.sort(key=lambda x: str(x[1].get("created_at") or ""), reverse=True)
    todo.sort(key=lambda x: 0 if x[1].get("origin") in OWNER_ORIGINS else 1)
    return [sid for sid, _ in todo]


def ccr_chats(root, tp=None, batch=5, only=None, own=None):
    """One round: harvest the replies, file each finished session, and the calls to make next.
    -> {"written": [paths], "calls": [(tool, input)], "counts": {...}}."""
    st = ccr_state(root)
    ccr_harvest(root, tp, st)
    filed, local = _filed(root, st)
    own = own if own is not None else str(os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or "")
    written, calls = [], []
    if only:
        for sid in only:
            st["sessions"].setdefault(sid, {"origin": "named"})
            if (st["done"].get(sid) or {}).get("status") == "unserved":   # named again: read it afresh
                st["done"].pop(sid)
                st["failed"].pop(sid, None)
    for sid in list(st["pages"]):
        if _next_before(st["pages"][sid]) is None:
            written += ccr_file(root, st, sid)
    for sid in ([s for s in only if s not in st["done"]] if only else ccr_order(st)):
        s = st["sessions"].get(sid) or {}
        if sid == own or (s.get("session_status") == "SESSION_STATUS_RUNNING" and sid not in (only or [])):
            continue                                         # a live session files itself, at its own Stop
        if local.get(sid) and local[sid] <= filed:
            st["done"][sid] = {"status": "filed", "local": sorted(local[sid])}
            continue
        nb = _next_before(st["pages"].get(sid, {}))
        if nb is None:
            continue
        inp = {"session_id": sid, "limit": 100, "kinds": ["user", "assistant"]}
        if nb:
            inp["before_id"] = nb
        calls.append((LIST_EVENTS, inp))
        if len(calls) >= batch:
            break
    if not only and not st["list"]["complete"] and len(calls) < batch:
        inp = {"limit": 100}
        if st["list"]["after"]:
            inp["after_id"] = st["list"]["after"]
        calls.insert(0, (LIST_SESSIONS, inp))
    _ccr_save(root, st)
    counts = Counter(d.get("status") for d in st["done"].values())
    counts["failing"] = len([s for s in st["failed"] if s not in st["done"]])
    counts["listed"] = len(st["sessions"])
    counts["list complete"] = bool(st["list"]["complete"])
    counts["to read"] = len([s for s in ccr_order(st)])
    return {"written": written, "calls": calls, "counts": dict(counts), "elsewhere": sorted(
        {d.get("repo") for d in st["done"].values() if d.get("status") == "elsewhere"})}


def render_ccr(res, pushed=None):
    c = res["counts"]
    L = ["ccr-chats: %d written this round; sessions listed %d (list %s), filed %d, written %d, empty %d, other repo %d%s, "
         "not served %d (failing, read again: %d), to read %d" % (len(res["written"]), c.get("listed", 0), "complete" if c.get(
             "list complete") else "not read to its end", c.get("filed", 0), c.get("written", 0),
             c.get("empty", 0), c.get("elsewhere", 0), (" (%s: kept for that repo's own log)" % ", ".join(
                 res["elsewhere"])) if res["elsewhere"] else "", c.get("unserved", 0), c.get("failing", 0), c.get("to read", 0))]
    L += ["  wrote %s" % p for p in res["written"]]
    if pushed:
        L.append("push: %s" % pushed)
    if res["calls"]:
        L.append("Next: make these calls (in one message), then run this command again:")
        L += ["- `%s` %s" % (t, json.dumps(i)) for t, i in res["calls"]]
    else:
        L.append("Nothing left to read.")
    return "\n".join(L)


LIMITS = "limits"   # V7b: each account's newest limits reading (kitcore/limits.py), beside the chats


def _seen_at(root, blob):
    rc, body = git(root, "cat-file", "-p", blob)
    try:
        return str(json.loads(body).get("seen_at") or "") if rc == 0 else ""
    except (ValueError, AttributeError):
        return ""


def local_limits(root):
    d = os.path.join(run_dir(root), LIMITS)
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []


def local_chats(root):
    d = os.path.join(run_dir(root), CHATS)
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".md")) if os.path.isdir(d) else []


def hook(stdin_text, root=None):
    """Stop / SessionEnd: record this session's row (silent, never blocks, never prints to the model)."""
    try:
        data = json.loads(stdin_text or "{}")
    except ValueError:
        data = {}
    cid = data.get("conversationId") or data.get("conversation_id") or data.get("session_id")
    tp = data.get("transcript_path") or data.get("transcriptPath") or (own_transcript(cid) if cid else None)
    wps = data.get("workspacePaths") if isinstance(data.get("workspacePaths"), list) else []
    root = root or project_root(data.get("cwd") or (wps[0] if wps else None))
    if not tp or not os.path.isfile(tp):
        return None
    conf = kit_conf(root)
    if conf.get("record", True) is False:
        return None
    row = record(root, tp, conf=conf, session_id=cid)
    if conf.get("chats", True) is not False:
        try:
            save_chat(root, tp, row or {"session_id": cid})
        except Exception:  # noqa: BLE001 - the chat log never breaks the row
            pass
    event = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    if push_allowed(root, conf):
        stamp = os.path.join(run_dir(root), ".pushed")
        try:
            last = os.path.getmtime(stamp)
        except OSError:
            last = 0
        every = float(conf.get("push_minutes", 0)) * 60
        if event == "SessionEnd" or time.time() - last >= every:
            open(stamp, "a").close()
            os.utime(stamp, None)
            if event == "SessionEnd" or os.environ.get("KIT_USAGE_PUSH_WAIT") == "1":
                push_locked(root)
            else:  # every Stop: the push runs on, detached, so the turn never waits for the network
                subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--root", root, "push"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True, cwd=root)
    return row


def read_agy_limits(root):
    """V7b's no-token writer: with an `agy` account in kit.limits.accounts, `agy usage --json` read before each push
    (kitcore/limits.py). -> the reading, or None."""
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        acc = ((cfg.get("kit") or {}).get("limits") or {}).get("accounts") or {}
        if not (isinstance(acc, dict) and acc.get("agy")):
            return None
        from kitcore import limits as _limits
        data = _limits.agy_usage()
        return _limits.record(root, "agy", data, cfg=cfg) if data is not None else None
    except Exception:  # noqa: BLE001 - a limits read never stops the usage push
        return None


def push_locked(root):
    """push() unless another push of this project is running (a lock file younger than 2 minutes)."""
    os.makedirs(run_dir(root), exist_ok=True)
    lock = os.path.join(run_dir(root), ".push.lock")
    try:
        if time.time() - os.path.getmtime(lock) > 120:
            os.unlink(lock)
    except OSError:
        pass
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        return "another push is running"
    try:
        os.close(fd)
        read_agy_limits(root)
        return push(root)
    finally:
        try:
            os.unlink(lock)
        except OSError:
            pass


# ---------------------------------------------------------------- a session records itself, whatever its settings

def _first_time(tp):
    try:
        with open(tp, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                m = re.search(r'"timestamp"\s*:\s*"([0-9T:.\-]+)', line)
                if m:
                    return m.group(1)
                if i > 50:
                    break
    except OSError:
        pass
    return ""


def project_transcripts(root, home=None):
    """O5f: this project's transcripts on this computer: Claude Code's ~/.claude/projects/<root as a key>/*.jsonl and
    agy's brain sessions whose transcript names this root."""
    home = home or os.path.expanduser("~")
    roots = checkouts(root)
    out = []
    for r in roots:   # the owner, 2026-12-12: sessions in a worktree keep their transcripts under that worktree's key
        key = re.sub(r"[^A-Za-z0-9]", "-", r)
        out += sorted(glob.glob(os.path.join(home, ".claude", "projects", key, "*.jsonl")))
    for tp in sorted(glob.glob(os.path.join(home, ".gemini", "antigravity-cli", "brain", "*", ".system_generated",
                                            "logs", "transcript.jsonl"))):
        try:
            with open(tp, encoding="utf-8", errors="replace") as fh:
                head = fh.read(200000)
            if any(r in head for r in roots):
                out.append(tp)
        except OSError:
            pass
    return list(dict.fromkeys(out))


def checkouts(root):
    """Every checkout of this repo on this computer: the root and each of its git worktrees (absolute paths)."""
    got = [os.path.abspath(root)]
    rc, lst = git(root, "worktree", "list", "--porcelain")
    if rc == 0:
        got += [os.path.abspath(ln[len("worktree "):].strip()) for ln in lst.splitlines() if ln.startswith("worktree ")]
    return list(dict.fromkeys(got))


def import_chats(root, from_ref=None, home=None):
    """O5f backfill, once: each of this project's transcripts saved as a chat (save_chat: secrets removed), and the
    chats a ref of the kit-usage branch held that this computer lacks. The next push carries them."""
    saved = restored = 0
    for tp in project_transcripts(root, home):
        sid = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(tp)))) if tp.endswith(
            "logs/transcript.jsonl") else os.path.splitext(os.path.basename(tp))[0]
        if save_chat(root, tp, {"session_id": sid, "started": _first_time(tp)}):
            saved += 1
    if from_ref:
        rc, lst = git(root, "ls-tree", "--name-only", from_ref, CHATS + "/")
        d = os.path.join(run_dir(root), CHATS)
        os.makedirs(d, exist_ok=True)
        for name in (lst.splitlines() if rc == 0 else []):
            dst = os.path.join(d, os.path.basename(name))
            if os.path.exists(dst):
                continue
            rc_b, body = git(root, "show", "%s:%s" % (from_ref, name))
            if rc_b == 0:
                with open(dst, "w", encoding="utf-8") as fh:
                    fh.write(redact(body) + "\n")
                restored += 1
    return saved, restored


def unpushed_chats(root, remote="origin"):
    """O5f: the chats on this computer that the kit-usage branch does not hold."""
    rc, lst = git(root, "ls-tree", "--name-only", "refs/remotes/%s/%s" % (remote, BRANCH), CHATS + "/")
    have = {os.path.basename(x) for x in lst.splitlines()} if rc == 0 else set()
    return [f for f in local_chats(root) if os.path.basename(f) not in have]


def own_transcript(session_id=None):
    """This session's transcript: Claude Code (~/.claude/projects/*/<sid>.jsonl) or agy
    (~/.gemini/antigravity-cli/brain/<sid>/.system_generated/logs/transcript.jsonl)."""
    sid = session_id or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("AGY_CONVERSATION_ID") or os.environ.get("KIT_SESSION_ID")
    if not sid or not re.fullmatch(r"[A-Za-z0-9._-]+", sid):
        return None
    home = os.path.expanduser("~")
    found = glob.glob(os.path.join(home, ".claude", "projects", "*", sid + ".jsonl"))
    agy_tp = os.path.join(home, ".gemini", "antigravity-cli", "brain", sid, ".system_generated", "logs", "transcript.jsonl")
    if os.path.isfile(agy_tp):
        found.append(agy_tp)
    return max(found, key=os.path.getmtime) if found else None


# signal: a session records its row at each turn's end; every 60 s only keeps one turn's many tool calls from writing
# it again and again
def record_self(root, push_too=True, every=60):
    """For a session whose project hooks do not run (one started on two repos reads neither repo's
    .claude/settings.json): kit.py, end_session.py and web_takeover save call this; it records this session's row
    from its own transcript (at most every `every` seconds) and pushes it detached. Silent; never raises."""
    try:
        tp = own_transcript()
        if not tp:
            return None
        conf = kit_conf(root)
        if conf.get("record", True) is False:
            return None
        stamp = os.path.join(run_dir(root), ".self")
        try:
            if time.time() - os.path.getmtime(stamp) < every:
                return None
        except OSError:
            pass
        os.makedirs(run_dir(root), exist_ok=True)
        open(stamp, "a").close()
        os.utime(stamp, None)
        row = record(root, tp, conf=conf)
        if conf.get("chats", True) is not False:     # P4.1b: a hookless session's chat log too (end_session runs this)
            try:
                save_chat(root, tp, row or {})
            except Exception:  # noqa: BLE001 - the chat log never breaks the row
                pass
        if push_too and push_allowed(root, conf):
            subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--root", root, "push"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, cwd=root)
        return row
    except Exception:
        return None


# ---------------------------------------------------------------- M14: what each review found

# The owner, 2026-11-27 (chat, orch4-review-ledger-0935): "is the reviews uselessness logged in the usage ledger?"
# Cost yes, outcome no. A review row gets its outcome from the review's own board comment (CR-<post>[-N]), read by
# this script, never by a model call: `verdict` (continue | redirect | stop), `found_new` (yes | no) and `found` (the
# one line that says what it found, or what it only confirmed).
VERDICTS = ("stop", "redirect", "continue")                   # the worst one first: a session over several steps
VERDICT_WORD = re.compile(r"\b(continue|redirect|stop)\b", re.I)
REVIEW_PROMPT = re.compile(r"\breview session\b|\bCR-[a-z0-9]|docs/prompts/CR-|--role[ =]review\b", re.I)
END_OF_FINDINGS = re.compile(r"^##\s+(Goal|Verdict|For the orchestrator|Not checked)\b", re.I | re.M)
NOT_CHECKED = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?(?:What I did not check|Not checked)\b", re.I)
# A sentence about the step's own check failing on its break, or a failure that main shares, is not a find.
# Nor is a problem the post already named, one it says is fixed, a negation ("no regression"), the step's tool
# flagging the faults of its own fixture, or the real-project run the orchestrator owes (K2).
CONFIRMS = re.compile(r"\bbreaks?\b|\brevert\w*|\bscratch copy\b|\bwhen broken\b|\bon (?:origin/)?main\b|"
                      r"\bthe check (?:catches|can fail|fails)\b|\bcheck fails\b|\bmoved away\b|\bput back\b|"
                      r"\balready\b|\bthe (?:post|bar|body) says\b|\bfixed\b|\bclosed\b|"
                      r"\b(?:no|nothing|never|none)\b[^.]{0,30}\b(?:regress\w*|bugs?|gaps?|defects?|disagrees?)\b|"
                      r"\bflags?\b|\bflagged\b|\bcatches\b|\bcaught\b|\bmy own (?:report|fixture|test)\b|"
                      r"\bK2\b|\breal-project (?:check|run)\b", re.I)
PROBLEM = re.compile(r"\b(?:is|are|was|were) false\b|\bfalse claim|\bclaim is false|\bdefects?\b|\bbugs?\b|\bgaps?\b|"
                     r"\bwrong(?:ly)?\b|\bwill always leak\b|\bstill leaks?\b|\bnot there\b|\bfails today\b|\bdisagrees?\b|"
                     r"\bdoes not (?:refuse|work|hold|catch|show|reach)\b|\bmissing\b|\bregress\w*", re.I)


def _comment_doc(d):
    if isinstance(d, dict) and isinstance(d.get("data"), dict) and set(d) <= {"id", "data", "version", "updated_at"}:
        return d["data"]
    return d


def review_comments(root, src=None):
    """{doc_id: comment} for the board's review comments (CR-*, or kind review): from `src` (a folder of JSON
    files, or a board.db), else the local board (.kit/board_data/board.db), else the git copy (origin/board-mirror)."""
    out = {}

    def keep(did, d):
        d = _comment_doc(d)
        if isinstance(d, dict) and (did.upper().startswith("CR-") or d.get("kind") == "review") and d.get("post_id"):
            out[did] = d

    srcs = [src] if src else [os.path.join(root, ".kit", "board_data", "board.db")]
    for s in srcs:
        if s and os.path.isdir(s):
            for p in sorted(glob.glob(os.path.join(s, "*.json"))):
                try:
                    with open(p, encoding="utf-8") as fh:
                        keep(os.path.basename(p)[:-5], json.load(fh))
                except (OSError, ValueError):
                    pass
        elif s and os.path.isfile(s):
            import sqlite3
            try:
                conn = sqlite3.connect("file:%s?mode=ro" % s, uri=True, timeout=5)
                try:
                    for did, raw in conn.execute("SELECT doc_id, data FROM docs WHERE collection = 'comments'"):
                        try:
                            keep(did, json.loads(raw))
                        except ValueError:
                            pass
                finally:
                    conn.close()
            except sqlite3.Error:
                pass
    if out or src:
        return out
    for ref in ("origin/board-mirror", "board-mirror"):
        rc, names = git(root, "ls-tree", "--name-only", ref, "board/comments/")
        if rc:
            continue
        for n in names.splitlines():
            base = os.path.basename(n)
            if not base.upper().startswith("CR-") or not base.endswith(".json"):
                continue
            rc, body = git(root, "show", "%s:%s" % (ref, n))
            try:
                keep(base[:-5], json.loads(body))
            except ValueError:
                pass
        break
    return out


def review_verdict(c):
    v = str(c.get("verdict") or "").strip().lower()
    if v in VERDICTS:
        return v
    first = next((ln for ln in str(c.get("text") or "").splitlines() if ln.strip()), "")
    m = VERDICT_WORD.search(first)
    return m.group(1).lower() if m else None


def _clean(s, n=160):
    s = re.sub(r"\*\*|`", "", re.sub(r"\s+", " ", s)).strip(" -*:·—").lstrip(". ")
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _findings(text):
    """The review's findings: its text before the Goal / Verdict sections, without what it says it did not check."""
    m = END_OF_FINDINGS.search(text)
    body = text[:m.start()] if m else text
    keep, skip = [], False
    for ln in body.splitlines():
        if NOT_CHECKED.match(ln):
            skip = True
        elif skip and (not ln.strip() or ln.lstrip().startswith(("- ", "* ", "#"))):
            skip = False
        if not skip:
            keep.append(ln)
    return "\n".join(keep)


def review_outcome(c):
    """(verdict, found_new, found) for one review comment, by its words alone. A redirect or a stop found something
    by definition; a continue found something when its findings name a problem (a false claim, a defect, a gap, a
    bug...) in a sentence that is not about the step's own check failing on its break."""
    verdict = review_verdict(c)
    text = str(c.get("text") or "")
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    lead = _clean(VERDICT_WORD.sub("", first, count=1)) or _clean(str(c.get("suggestion") or ""))
    if verdict in ("redirect", "stop"):
        return verdict, "yes", lead
    for sent in re.split(r"(?<=[.!?])\s+|\n+", _findings(text)):
        bare = re.sub(r'"[^"]*"|“[^”]*”', "", sent)                   # a quoted title or bar is not a find
        if PROBLEM.search(bare) and not CONFIRMS.search(bare):
            return verdict, "yes", _clean(sent)
    return verdict, "no", "confirmed the step: " + (lead or "its check and break rerun")


def _review_posts(row, posts, by_id=None):
    """The steps a review row reviewed: its part (CR-<POST>, or a comment's own id), else the post ids its branch or
    first prompt names (only a review's prompt: a part whose title says "review" is not one)."""
    part = str(row.get("part") or "")
    if by_id and part.lower() in by_id:
        return [by_id[part.lower()]]
    if part.upper().startswith("CR-"):
        p = part[3:].lower()
        hit = [x for x in posts if x == p or x.startswith(p) or p.startswith(x)]
        if hit:
            return hit[:1]
    hay = str(row.get("branch") or "")
    if REVIEW_PROMPT.search(str(row.get("first_prompt") or "")) or hay.startswith("review-"):
        hay += " " + str(row.get("first_prompt") or "")
    found = [(hay.find(p), p) for p in posts if p in hay]
    return [p for _, p in sorted(found)]


def review_outcomes(rows, comments):
    """{session_id: {verdict, found_new, found, review_of}} for the review rows. Several reviews of one step
    (CR-x, CR-x-2, ...) go to its review rows in time order: each row takes the first comment written after it
    started; a later recheck written into the same comment shares it."""
    by_post = {}
    for did, c in comments.items():
        by_post.setdefault(c["post_id"], []).append((str(c.get("created_at") or ""), did))
    for v in by_post.values():
        v.sort()
    pairs = {}
    for r in rows:
        if r.get("role") != "review":
            continue
        for p in _review_posts(r, by_post, {d.lower(): c["post_id"] for d, c in comments.items()}):
            pairs.setdefault(p, []).append(r)
    got = {}
    for p, rs in pairs.items():
        taken = set()
        for r in sorted(rs, key=lambda r: str(r.get("started") or "")):
            start = str(r.get("started") or "")[:19]
            pick = next((d for t, d in by_post[p] if d not in taken and t[:19] >= start), None) or by_post[p][-1][1]
            taken.add(pick)
            got.setdefault(r["session_id"], []).append(pick)
    out = {}
    for sid, dids in got.items():
        each = [review_outcome(comments[d]) + (d,) for d in dids]
        vs = [e[0] for e in each if e[0]]
        yes = [e for e in each if e[1] == "yes"]
        one = (yes or each)[0]
        out[sid] = {"verdict": min(vs, key=VERDICTS.index) if vs else None,
                    "found_new": "yes" if yes else "no",
                    "found": one[2] if len(each) == 1 else "%d of %d found something; %s: %s" % (
                        len(yes), len(each), one[3], one[2]),
                    "review_of": dids}
    return out


def with_outcomes(rows, comments, res=None):
    """The rows, each review row with its outcome (kept when the row has one and no comment matches it now)."""
    res = review_outcomes(rows, comments) if res is None else res
    return [dict(r, **res[r["session_id"]]) if r.get("session_id") in res else r for r in rows]


def review_summary(rows):
    rv = [r for r in rows if r.get("role") == "review"]
    cost = sum(_cost(r) for r in rv)
    k = sum(r.get("found_new") == "yes" for r in rv)
    known = sum(r.get("found_new") in ("yes", "no") for r in rv)
    per = ("$%.2f" % (cost / k)) if k else "-"
    return "reviews %d, cost $%.2f, found_new %d of %d%s, cost per review that found something %s" % (
        len(rv), cost, k, len(rv), "" if known == len(rv) else " (%d with no review comment)" % (len(rv) - known), per)


def _cost(r):
    c = r.get("cost_usd_all") if r.get("cost_usd_all") is not None else r.get("cost_usd")
    return float(c or 0)


def review_line(r):
    return "%s %s $%.2f %-8s found_new=%-3s %s" % (
        str(r.get("started") or "?")[:16], str(r.get("session_id"))[:8], _cost(r), r.get("verdict") or "-",
        r.get("found_new") or "-", r.get("found") or "no review comment matches this row")


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", help="the project (default: from the working directory)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("record")
    s.add_argument("--transcript", required=True)
    s.add_argument("--role")
    s.add_argument("--part")
    s.add_argument("--title")
    s.add_argument("--push", action="store_true")
    s.add_argument("--json", action="store_true")
    sp.add_parser("hook")
    s = sp.add_parser("self", help="record this session's row from its own transcript (no hook needed)")
    s.add_argument("--no-push", action="store_true")
    s = sp.add_parser("import-ccr")
    s.add_argument("file")
    s.add_argument("--push", action="store_true")
    sp.add_parser("push")
    s = sp.add_parser("import-chats", help="O5f: save this project's transcripts as chats, once (secrets removed)")
    s.add_argument("--from-ref", default=None, help="also restore the chats this kit-usage commit held")
    s = sp.add_parser("ccr-chats", help="IM1: every past cloud session's chat from list_sessions/list_events replies "
                                         "(prints the next calls; skips what is filed)")
    s.add_argument("--transcript", help="the transcript holding the replies (default: this session's own)")
    s.add_argument("--session", action="append", default=[], help="only these cloud sessions (session_01...)")
    s.add_argument("--batch", type=int, default=5)
    s.add_argument("--push", action="store_true", help="push what was written to kit-usage")
    s = sp.add_parser("work-from-git", help="add each ccr row's commits and lines, by the Claude-Session trailer")
    s.add_argument("rows")
    s.add_argument("--repo", action="append", required=True)
    s.add_argument("--out", required=True)
    s = sp.add_parser("compare")
    s.add_argument("--before", required=True)
    s.add_argument("--after")
    s.add_argument("--role")
    s.add_argument("--project")
    s.add_argument("--part-prefix", action="append", default=[], help="only parts whose id starts so (e.g. CL, BD)")
    s.add_argument("--rows", action="append", default=[], help="extra JSONL rows (e.g. a backfill)")
    s.add_argument("--only", action="store_true", help="only the --rows files (a fixed set, for a reproducible check)")
    s.add_argument("--kit-repo")
    s.add_argument("--json", action="store_true")
    s.add_argument("--commands", action="store_true", help="the top commands by cost, per role (M6)")
    s.add_argument("--top", type=int, default=10)
    s = sp.add_parser("show")
    s.add_argument("--session")
    s.add_argument("--rows", action="append", default=[])
    s.add_argument("--only", action="store_true", help="only the --rows files")
    s.add_argument("--role")
    s.add_argument("--comments", help="M14: the review comments (a folder of JSON files, or a board.db; default: "
                                       "the local board, else origin/board-mirror)")
    s.add_argument("--commands", action="store_true",
                   help="the top commands by cost per role, and runs of commands repeated in 3 sessions or more (M6)")
    s.add_argument("--top", type=int, default=10)
    s.add_argument("--min-sessions", type=int, default=3)
    s.add_argument("--transcripts", action="append", default=[],
                   help="also read these transcripts (a glob, e.g. ~/.claude/projects/*/*.jsonl) without recording them")
    s = sp.add_parser("outcomes", help="M14: write each review row's verdict and found_new from its CR- comment "
                                       "into the ledger (the backfill; no transcripts needed)")
    s.add_argument("--comments")
    s.add_argument("--rows", action="append", default=[])
    s.add_argument("--only", action="store_true", help="only the --rows files")
    s.add_argument("--push", action="store_true")
    s = sp.add_parser("audit", help="each session's manual actions where a kit command exists, with the command to "
                                     "use and what they carried (M11)")
    s.add_argument("--since", help="rows started at or after this time (ISO, or a date)")
    s.add_argument("--role")
    s.add_argument("--rows", action="append", default=[])
    s.add_argument("--only", action="store_true", help="only the --rows files")
    s.add_argument("--top", type=int, default=0)
    s.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = project_root(a.root)
    if a.cmd == "audit":
        rows = _read_rows(a.rows) if a.only else all_rows(root, a.rows)
        res = audit(rows, since=a.since, role=a.role, conf=kit_conf(root))
        if a.json:
            print(json.dumps([{"session_id": x["row"].get("session_id"), "role": x["row"].get("role"),
                               "part": x["row"].get("part"), "found": x["found"]} for x in res], indent=1))
        else:
            print(render_audit(res, a.top or None), end="")
        return 0
    if a.cmd == "hook":
        try:
            hook(sys.stdin.read(), root if a.root else None)
        except Exception as exc:  # a hook never breaks a session
            try:
                os.makedirs(run_dir(root), exist_ok=True)
                with open(os.path.join(run_dir(root), "errors.log"), "a", encoding="utf-8") as fh:
                    fh.write("%s %r\n" % (datetime.now(timezone.utc).isoformat(), exc))
            except OSError:
                pass
        return 0
    if a.cmd == "self":
        row = record_self(root, push_too=not a.no_push, every=0)
        print(one_line(row) if row else "usage self: no transcript for CLAUDE_CODE_SESSION_ID here")
        return 0
    if a.cmd == "record":
        row = record(root, a.transcript, a.role, a.part, a.title)
        if a.json:
            print(json.dumps(row, indent=1, ensure_ascii=False))
        else:
            print(one_line(row))
        if a.push:
            print(push(root, [row]))
        return 0
    if a.cmd == "import-ccr":
        rows = import_ccr(root, a.file)
        print("import-ccr: %d rows (roles %s)" % (len(rows), dict(Counter(r["role"] for r in rows))))
        if a.push:
            print(push(root, rows))
        return 0
    if a.cmd == "work-from-git":
        work = work_by_trailer(a.repo)
        rows = _read_rows([a.rows])
        n = 0
        for r in rows:
            if r.get("source") == "ccr":
                r["work"] = dict(work.get(r["session_id"]) or {"commits": 0, "files": 0, "lines_added": 0,
                                                               "lines_deleted": 0})
                n += bool(r["work"]["commits"])
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows))
        print("work-from-git: %d of %d ccr rows have commits (%d sessions in the trailers)" % (
            n, sum(r.get("source") == "ccr" for r in rows), len(work)))
        return 0
    if a.cmd == "ccr-chats":
        res = ccr_chats(root, a.transcript or own_transcript(), batch=a.batch, only=a.session or None)
        pushed = (push_locked(root) if push_allowed(root, kit_conf(root)) else "kept on this computer (usage.push is off)"
                  ) if a.push and res["written"] else None
        print(render_ccr(res, pushed))
        return 0
    if a.cmd == "import-chats":
        saved, restored = import_chats(root, a.from_ref)
        print("import-chats: %d transcripts saved, %d chats restored; %s" % (saved, restored, (
            "the next push carries them" if push_allowed(root, kit_conf(root)) else
            "kept on this computer: KIT_USAGE_PUSH=0 or usage.push off")))
        return 0
    if a.cmd == "push":                                      # end_session.py calls it too: the owner's "keep it here" holds for every caller
        print(push_locked(root) if push_allowed(root, kit_conf(root)) else "kept on this computer (usage.push is off)")
        return 0
    if a.cmd == "compare":
        rows = merge_rows(all_rows(root, a.rows) if not a.only else [], _read_rows(a.rows))
        tb, lb = cut_time(root, a.before, a.kit_repo, rows)
        ta, la = cut_time(root, a.after or a.before, a.kit_repo, rows)
        if a.commands:
            print(render_compare_commands(rows, tb, ta, lb, la, a.role, a.top))
            return 0
        res = compare(rows, tb, ta, a.role, a.project, a.part_prefix)
        print(json.dumps(res, indent=1) if a.json else render(res, lb, la))
        return 0
    if a.cmd == "show":
        rows = merge_rows(all_rows(root, a.rows) if not a.only else [], _read_rows(a.rows),
                          transcript_rows(a.transcripts))
        rows = [r for r in rows if (not a.session or str(r.get("session_id", "")).startswith(a.session))
                and (not a.role or r.get("role") == a.role)]
        if a.commands:
            print(render_commands(rows, a.top, a.min_sessions))
            return 0
        if a.role == "review":                               # M14: what each review found, and what it cost
            rows = with_outcomes(rows, review_comments(root, a.comments))
            for r in sorted(rows, key=lambda r: str(r.get("started"))):
                print(review_line(r))
            print(review_summary(rows))
            return 0
        for r in sorted(rows, key=lambda r: str(r.get("started"))):
            print(one_line(r))
        return 0
    if a.cmd == "outcomes":
        rows = merge_rows(all_rows(root, a.rows) if not a.only else [], _read_rows(a.rows))
        res = review_outcomes(rows, review_comments(root, a.comments))
        now = datetime.now(timezone.utc).isoformat()
        changed = []
        for r in rows:
            o = res.get(r.get("session_id"))
            if o and any(r.get(k) != v for k, v in o.items()):
                r = dict(r, recorded_at=now, **o)
                save_local(root, r)
                changed.append(r)
        done = with_outcomes(rows, {}, res)
        print("outcomes: %d of %d review rows written; %s" % (
            len(changed), sum(r.get("role") == "review" for r in rows), review_summary(done)))
        if a.push and changed:
            print(push(root, changed))
        return 0
    return 1


def transcript_rows(patterns):
    """Rows read from transcripts on this computer (not saved): a role from the transcript itself."""
    out = []
    for pat in patterns:
        for p in sorted(glob.glob(os.path.expanduser(pat))):
            if "/subagents/" in p:
                continue
            try:
                row = parse_transcript(p)
            except (OSError, ValueError):
                continue
            row["role"], row["part"] = classify(row)
            row["recorded_at"] = "~transcript"
            out.append(row)
    return out


def one_line(r):
    t = r.get("tokens_all") or r.get("tokens") or {}
    c = r.get("cost_usd_all") if r.get("cost_usd_all") is not None else r.get("cost_usd")
    return "%s %-12s %-6s %-5s %s out=%s cread=%s calls=%s tools=%s turns=%s $%s" % (
        str(r.get("started") or "?")[:16], r.get("role"), r.get("part") or "-", r.get("source"),
        str(r.get("session_id"))[:12], t.get("output"), t.get("cache_read"), r.get("api_calls", "-"),
        r.get("tool_calls", "-"), r.get("owner_turns", "-"), ("%.2f" % c) if c is not None else "?")


if __name__ == "__main__":
    sys.exit(main())
