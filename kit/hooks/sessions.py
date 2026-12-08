"""The session's role and context, read from its transcript (P2.3: moved out of kit_pre_compact so the guard,
save_on_stop, task_train and session_start share one copy). A library of the hooks, not a hook: no event runs it.

M12: `session_role` is THE role of a session (usage.py's, the usage row's). M13: `role_marks`/`role_stale` say when a
cached "not the orchestrator" must be read again.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys


# ---------------------------------------------------------------- the project and its config (was kit_config.py, P2.6)
# Resolved from agy stdin (`cwd` / `workspacePaths`), $KIT_PROJECT_DIR / $CLAUDE_PROJECT_DIR, parent of .agents/, or the
# current directory; read by every hook.
def project_dir(data=None):
    if isinstance(data, dict):
        cwd = data.get("cwd")
        if cwd and os.path.isdir(cwd):
            # the session's shell may have moved into a subfolder (`cd src`): the project is the folder above it that holds .kit
            # (2026-11-25: a hook wrote src/.kit/run/..., and the part spent turns removing it)
            cur = os.path.abspath(cwd)
            for _ in range(8):
                if os.path.isdir(os.path.join(cur, ".kit")) or os.path.exists(os.path.join(cur, ".git")):
                    return cur
                up = os.path.dirname(cur)
                if up == cur:
                    break
                cur = up
            return cwd
        wps = data.get("workspacePaths") or []
        if wps and isinstance(wps[0], str) and os.path.isdir(wps[0]):
            return wps[0]
    env = os.environ.get("KIT_PROJECT_DIR") or os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return env
    here = os.getcwd()
    # agy / claude may run hooks from inside .agents/ or .claude/
    cur = here
    for _ in range(4):
        if os.path.isdir(os.path.join(cur, ".kit")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return here


def config(data=None):
    p = os.path.join(project_dir(data), ".kit", "config.json")
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def limit(name, default, data=None):
    return int(config(data).get("kit", {}).get("limits", {}).get(name, default))


def in_setup(data=None):
    """README steps 1-8: install.py sets kit.setup at the first install, --setup-done clears it."""
    return bool(config(data).get("kit", {}).get("setup"))


def is_claude_payload(data=None):
    """True when stdin payload came from Claude Code (or runtime is claude without agy fields)."""
    if isinstance(data, dict):
        if "hook_event_name" in data or "tool_input" in data or "stop_hook_active" in data or "prompt" in data:
            return True
        if ("hookEventName" in data or "toolCall" in data or "lastUserInput" in data or "terminationReason" in data
                or "conversationId" in data or "conversation_id" in data or "workspacePaths" in data):
            return False
    if os.environ.get("CLAUDE_PROJECT_DIR") and not os.environ.get("KIT_PROJECT_DIR"):
        return True
    return config(data).get("kit", {}).get("runtime") == "claude"


def memory_dir(data=None):
    """Memory directory (configurable via kit.memory_dir to avoid Storybloq .story/ collisions)."""
    root = project_dir(data)
    md = config(data).get("kit", {}).get("memory_dir")
    if md:
        return os.path.join(root, md)
    if os.path.isdir(os.path.join(root, ".story")):
        return os.path.join(root, ".story")
    return os.path.join(root, ".board", "memory")


def board_store(root=None):
    """kitcore.board_store (shipped in .kit/kitcore with every board): the board's rules the hooks share with kit.py, the
    CL91 read rule and the versions each reply named among them (P2.6, was kit_config.py). None without a board."""
    for base in (
        os.path.join(root, ".kit") if root else "",
        os.path.join(root, "kit") if root else "",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ):
        if base and os.path.isfile(os.path.join(base, "kitcore", "board_store.py")):
            if base not in sys.path:
                sys.path.insert(0, base)
            try:
                from kitcore import board_store
                return board_store
            except Exception:  # noqa: BLE001
                return None
    return None


def kitcore(root, name):
    """kitcore.<name> (shipped in .kit/kitcore with every board), found as board_store() finds it; None without one."""
    for base in (
        os.path.join(root, ".kit") if root else "",
        os.path.join(root, "kit") if root else "",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ):
        if base and os.path.isfile(os.path.join(base, "kitcore", name + ".py")):
            if base not in sys.path:
                sys.path.insert(0, base)
            try:
                import importlib
                return importlib.import_module("kitcore." + name)
            except Exception:  # noqa: BLE001
                return None
    return None


def git(root, *a):
    try:
        return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=15).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def orchestrator_session_id(root):
    """Read _orchestrator.session_id from the local SQLite board DB if present."""
    db = os.path.join(root, ".kit", "board_data", "board.db")
    if not os.path.isfile(db):
        return ""
    try:
        conn = sqlite3.connect(db, timeout=1)
        try:
            row = conn.execute(
                "SELECT data FROM docs WHERE collection='posts' AND doc_id='_orchestrator'"
            ).fetchone()
            if row and row[0]:
                doc = json.loads(row[0])
                return str(doc.get("session_id") or "")
        finally:
            conn.close()
    except Exception:
        pass
    return ""


def inspect_transcript(path):
    """Return (latest_tokens, detected_role) from an agy transcript.jsonl file."""
    tokens = 0
    prompt_role = None
    tool_role = None
    if not path or not os.path.isfile(path):
        return 0, None
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if "input_tokens" in e or "cache_read_tokens" in e:
                    t = int(e.get("input_tokens") or 0) + int(e.get("cache_read_tokens") or 0)
                    if t > 0:
                        tokens = t
                kind = e.get("type") or ""
                if prompt_role is None and kind in ("USER_INPUT", "SYSTEM_MESSAGE"):
                    content = str(e.get("content") or "")
                    low = content.lower()
                    if "you are the board clerk" in low or ".kit/clerk.md" in low:
                        prompt_role = "clerk"
                    elif "you are the orchestrator" in low or "state/orchestrator.md" in low:
                        prompt_role = "orchestrator"
                if tool_role is None and e.get("tool_calls"):
                    raw_tc = json.dumps(e.get("tool_calls"))
                    if "board_cli.py comments wait" in raw_tc or "comments watch --on --watcher clerk" in raw_tc:
                        tool_role = "clerk"
                    elif "update posts _orchestrator" in raw_tc:
                        tool_role = "orchestrator"
    except OSError:
        return 0, None
    return tokens, prompt_role or tool_role


def _claude_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(x.get("text") or "") for x in content if isinstance(x, dict))
    return ""


def inspect_claude_transcript(path):
    """Return (latest context tokens, role) from a Claude Code transcript (.jsonl)."""
    tokens, role = 0, None
    if not path or not os.path.isfile(path):
        return 0, None
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                m = e.get("message") if isinstance(e, dict) else None
                if not isinstance(m, dict):
                    continue
                u = m.get("usage")
                if e.get("type") == "assistant" and isinstance(u, dict) and not e.get("isSidechain"):
                    t = sum(int(u.get(f) or 0) for f in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                    if t > 0:
                        tokens = t
                if role is None and e.get("type") == "user" and not e.get("isMeta"):
                    low = _claude_text(m.get("content")).lower()
                    if not low or low.startswith("<"):
                        continue
                    if re.search(r"\.kit/(?:claude-cli/)?clerk\.md", low) or "you are the board clerk" in low:
                        role = "clerk"
                    elif re.search(r"start as the orchestrator|\.kit/(?:claude-cli/|claude-web/)?(?:orchestrator|takeover)\.md", low):
                        role = "orchestrator"
                    else:
                        role = "other"
    except OSError:
        return 0, None
    return tokens, (None if role == "other" else role)


def _usage_module(root):
    """The kit's usage.py (.kit/usage.py of the project, else the kit repo's scripts/usage.py), or None."""
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(root, ".kit", "usage.py"), os.path.join(here, "..", "usage.py"),
              os.path.join(here, "..", "..", "scripts", "usage.py")):
        if os.path.isfile(p):
            try:
                spec = importlib.util.spec_from_file_location("kit_usage_role", p)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "session_role"):
                    return mod
            except Exception:
                continue
    return None


def session_role(data, root, fallback=None):
    """M12: the one role function (usage.py `session_role`, the one the usage row uses): the `_orchestrator` post's
    session_id, a hand-over line, a takeover mid-session (`kit.py resume --role orchestrator`, launch|land, a write of
    `_orchestrator`), else the first prompt, else KIT_ROLE. Without usage.py: KIT_ROLE, then `fallback` (first message)."""
    tp = str(data.get("transcript_path") or data.get("transcriptPath") or "")
    mod = _usage_module(root)
    if mod and tp and os.path.isfile(tp):
        try:
            sid = data.get("session_id") or data.get("conversation_id") or data.get("conversationId")
            role = mod.session_role(tp, root, sid)
            if role and role != "other":
                return role
        except Exception:
            pass
    return os.environ.get("KIT_ROLE") or fallback


# M13: what makes a cached "not the orchestrator" stale, for every hook that keeps one (kit_orchestrator_guard and
# through it observe.py's cards part; task_sync): a takeover's mark in the transcript's new lines,
# 200 KB of growth since the last full read, or the board's `_orchestrator` post now naming another session.
TAKEOVER_TEXT = re.compile(r"_orchestrator|--role[ =]orchestrator|kit\.py\s+(?:launch|land)\b|"
                           r"(?:orchestrator|takeover)\.md|start as the orchestrator|you are the [\w-]*\s*orchestrator", re.I)
# measured: 2026-12-04, a part's context peaks p50 236k tokens, a review's 164k (usage ledger; measure_limits.py context): 200,000
# bytes of new transcript (about 50k tokens) is a quarter of a median part, the point where its role text has scrolled
# far back
ROLE_REREAD_BYTES = 200000


def _named_orchestrator(root, board_mtime):
    """The session id the local board's `_orchestrator` post names ('' when none or unreadable)."""
    if board_mtime is None:
        return ""
    try:
        con = sqlite3.connect("file:%s?mode=ro" % os.path.join(root, ".kit", "board_data", "board.db"), uri=True, timeout=2)
        try:
            got = con.execute("select data from docs where collection='posts' and doc_id='_orchestrator'").fetchone()
        finally:
            con.close()
        o = (json.loads(got[0]) or {}) if got else {}
    except Exception:
        return ""
    # CL66 (P3.2d): every orchestrator it names (its session_id and each live `addr_*` address), so a second
    # orchestrator's address naming this session makes a cached "not the orchestrator" stale too
    ids = {str(o.get("session_id") or "")} | {str(v.get("session_id") or "") for k, v in o.items()
                                              if str(k).startswith("addr_") and isinstance(v, dict) and not v.get("released_at")}
    return " ".join(sorted(ids - {""}))


def role_marks(tp, root, prev=None):
    """M13: what a role read saw: {size, board (the store's mtime), named (the session `_orchestrator` names)}. With
    `prev`, the post is read again only when the store changed since."""
    try:
        size = os.path.getsize(tp) if tp else -1
    except OSError:
        size = -1
    try:
        board = os.path.getmtime(os.path.join(root, ".kit", "board_data", "board.db"))
    except OSError:
        board = None
    prev = prev or {}
    named = prev.get("named", "") if prev and prev.get("board") == board else _named_orchestrator(root, board)
    return {"size": size, "board": board, "named": named}


def role_stale(tp, root, seen):
    """M13: True when a cached non-orchestrator answer, read with marks `seen`, must be read again (and the new marks).
    Cheap: a stat of the transcript and the board store, the new bytes only, the post only when the store changed."""
    seen = seen if isinstance(seen, dict) else {}
    now = role_marks(tp, root, seen)
    if now["named"] != seen.get("named", ""):
        return True, now                               # the board names another session: maybe this one
    upto = seen.get("size")
    if not isinstance(upto, int) or upto < 0 or now["size"] < upto:
        return True, now                               # not read yet, or a new transcript under the same id
    if now["size"] - upto >= ROLE_REREAD_BYTES:
        return True, now
    if now["size"] > upto:
        try:
            with open(tp, "rb") as fh:
                fh.seek(upto)
                new = fh.read().decode("utf-8", "replace")
        except OSError:
            new = ""
        if TAKEOVER_TEXT.search(new):
            return True, now
        now = dict(now, size=upto)                     # keep counting growth from the last full read
    return False, now


def detect_role(data, cid, tp_role, orch_sid):
    if cid and orch_sid and cid == orch_sid:
        return "orchestrator"
    role_hint = str(data.get("role") or "").lower()
    if "orchestrator" in role_hint:
        return "orchestrator"
    if "clerk" in role_hint:
        return "clerk"
    return tp_role
