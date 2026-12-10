"""Just-in-time (JIT) memory, run by stage_gate.py's PreToolUse on a file write (P4.1: no hook of its own).

Instead of dumping every `files:<glob>` rule into Turn 1 of `kit.py resume`, this hook injects only
the 1-3 active ledger entries whose `files:<glob>` scope matches the file about to be edited, and the lessons
(the ledger's rows of kind lesson, the kit's layer included; an old `lessons/*.md` too) whose `files:` do — once per (session, entry_id), right at the moment the agent needs them.
"""
import fnmatch
import glob
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sessions import config, memory_dir, project_dir  # noqa: E402


def _load_ledger_module(root):
    for d in (os.path.join(root, ".kit"), os.path.join(root, "kit")):
        p = os.path.join(d, "ledger.py")
        if os.path.isfile(p):
            if d not in sys.path:
                sys.path.insert(0, d)
            import ledger  # noqa: E402
            return ledger
    return None


def _target_paths(data):
    """Extract target file path(s) from Claude Code or agy PreToolUse payload."""
    paths = []
    ti = data.get("tool_input")
    if isinstance(ti, dict):
        for k in ("file_path", "path", "TargetFile", "Path"):
            v = ti.get(k)
            if isinstance(v, str) and v.strip():
                paths.append(v.strip())
    tc = data.get("toolCall")
    if isinstance(tc, dict):
        args = tc.get("args") or {}
        if isinstance(args, dict):
            for k in ("Path", "TargetFile", "file_path", "path"):
                v = args.get(k)
                if isinstance(v, str) and v.strip():
                    paths.append(v.strip())
    return paths


def _seen_file(root, data):
    sid = (data.get("session_id") or data.get("conversationId") or data.get("conversation_id")
           or os.environ.get("CLAUDE_CODE_SESSION_ID"))
    if not sid:
        return None          # no id: nothing to remember it by (a shared one would silence the rule for everyone)
    h = hashlib.sha1((str(root) + "|" + str(sid)).encode("utf-8")).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), "kit-memory-jit-%s.json" % h)


def _memory_dir(root, data):
    """The memory `kit.py resume` reads: kit.memory_dir, else .board/memory, else .story (the kit's order)."""
    if not config(data).get("kit", {}).get("memory_dir") and os.path.isdir(os.path.join(root, ".board", "memory")):
        return os.path.join(root, ".board", "memory")
    return memory_dir(data)


def _read_seen(path):
    if not path:
        return set()
    try:
        with open(path, encoding="utf-8") as fh:
            return set(json.load(fh))
    except (OSError, ValueError):
        return set()


def _write_seen(path, ids):
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(sorted(ids), fh)
    except OSError:
        pass


def lessons(root, mdir, rel_paths, role, ledger=None):
    """The lessons tied to files that match one of these (the ledger's lessons, as `kit.py lessons` reads them; a lesson
    with no `files:` is resume's, and `where: attached` is judged there too: an edited kit file says the rest)."""
    ledger = ledger if ledger is not None else _load_ledger_module(root)
    if ledger is None or not hasattr(ledger, "lessons"):
        return []
    out = []
    for x in ledger.lessons(mdir, root):
        if not x["files"] or not (role in x["roles"] or "all" in x["roles"]):
            continue
        if any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(os.path.basename(f), g) for g in x["files"] for f in rel_paths):
            out.append({"id": x["id"], "kind": "lesson", "summary": x["title"].strip() + ". " + " ".join(x["text"].split()),
                        "check": x["check"], "from": x["from"], "_file": x["_file"]})
    return out


def note(data, root):
    """The JIT text for this write ("" when nothing new): the entries and lessons whose files match, once a session."""
    role = os.environ.get("KIT_ROLE", "").strip().lower() or None
    if role == "clerk":
        return ""
    raw_paths = _target_paths(data)
    if not raw_paths:
        return ""
    rel_paths = [os.path.relpath(p, root) if os.path.isabs(p) else p for p in raw_paths]
    ledger = _load_ledger_module(root)
    mdir = _memory_dir(root, data)
    hits = lessons(root, mdir, rel_paths, role or "part", ledger)
    if ledger is not None:
        hits += ledger.for_files(mdir, rel_paths, kit_root=root, role=role)
    if not hits:
        return ""
    sf = _seen_file(root, data)
    seen = _read_seen(sf)
    fresh = [h for h in hits if h["id"] not in seen]
    if not fresh:
        return ""
    seen.update(h["id"] for h in fresh)
    _write_seen(sf, seen)
    lines = ["Memory JIT for %s:" % ", ".join(rel_paths)]
    note_of = getattr(ledger, "check_note", None) if ledger is not None else None      # M7: unchecked or failing, said so
    cache = ledger.read_checks_cache(root) if note_of else {}
    for h in fresh:
        q = (' — "%s"' % " ".join(h["quote"].split())[:120]) if h.get("quote") else ""
        lines.append("- **%s** (%s): %s%s%s" % (h["id"], h["kind"], h["summary"], q, note_of(root, h, cache) if note_of else ""))
    return "\n".join(lines)
