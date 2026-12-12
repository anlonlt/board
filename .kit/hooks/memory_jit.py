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


def _read_state(path):
    """The session's record: {"seen": [ids shown], "known": {id: signature} (NL1), "checked": time}. An old file is
    the list of seen ids alone."""
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {"seen": d} if isinstance(d, list) else (d if isinstance(d, dict) else {})


def _write_state(path, st):
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(st, fh, sort_keys=True)
    except OSError:
        pass


def _read_seen(path):
    return set(_read_state(path).get("seen") or [])


def _write_seen(path, ids):
    st = _read_state(path)
    st["seen"] = sorted(ids)
    _write_state(path, st)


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


# M1 (the owner, 2026-12-10: "the rest could maybe appear by a hook ... based on rule and principle themes according to
# the prompt or task at hand"): what is not in the start set comes at the moment it bears, once a session, one line an
# entry: by theme from the prompt or the task's words, at the tool call it governs (its `trigger:`), and (NL1) when the
# trunk's ledger gains or changes an entry after the session started.
JIT_HEAD = "Rules for this (M1, once a session; the whole entry: `python3 -I .kit/kit.py ledger show <id>`):"
NEW_HEAD = "New in the ledger since your start (NL1, once):"
# signal: one `git show` of the trunk's ledger costs about 10 ms; a tool call checks at most once a minute, a prompt always
NEWER_EVERY_S = 60


def _role(data=None, root=None):
    """KIT_ROLE, else the kit's one role function (an orchestrator with no KIT_ROLE is still the orchestrator)."""
    env = os.environ.get("KIT_ROLE", "").strip().lower()
    if env or data is None:
        return env or None
    try:
        from sessions import session_role
        return str(session_role(data, root) or "").strip().lower() or None
    except Exception:
        return None


def _line(e, why):
    return "- **%s** (%s): %s" % (e["id"], why, " ".join(str(e.get("summary") or "").split()))


def _sig(e):
    return hashlib.sha1(("%s|%s|%s" % (e.get("status"), e.get("summary"), e.get("rewritten_at"))).encode("utf-8")).hexdigest()[:10]


def _trunk_entries(root, mdir, ledger, data):
    """The trunk's ledger (origin/<trunk>, as last fetched) and the checkout's, by id: what has landed that a session can
    know of without a fetch."""
    from sessions import git
    rows = {}
    rel = os.path.relpath(os.path.join(mdir, "ledger.md"), root)
    trunk = str((config(data).get("kit") or {}).get("main_branch") or "main")
    text = git(root, "show", "origin/%s:%s" % (trunk, rel)) if not rel.startswith("..") else ""
    for e in ledger.parse_ledger(text) if text else []:
        rows[e["id"]] = e
    drel = os.path.relpath(ledger.ledger_dir(mdir), root).replace(os.sep, "/") if hasattr(ledger, "ledger_dir") else ".."
    if not drel.startswith(".."):                        # LF2: the trunk's entries, one file each, every line in one git call
        text = git(root, "grep", "-h", "-e", "", "origin/%s" % trunk, "--", drel + "/")
        for e in ledger.parse_ledger(text) if text else []:
            rows[e["id"]] = e
    for e in ledger.load_entries(mdir):
        rows.setdefault(e["id"], e)
    return rows


def newer(root, data, st, ledger, mdir, role, force=False, cap=None):
    """NL1: the lines for the entries on the trunk newer than what this session last saw (new, or their status or words
    changed), each once, for this role only; the first call records what there is and prints nothing (the start set
    says it). An entry past the cap stays unseen for the next turn; a changed entry is said even if shown before."""
    import time
    now = time.time()
    if not force and st.get("known") is not None and now - float(st.get("checked") or 0) < NEWER_EVERY_S:
        return []
    rows = _trunk_entries(root, mdir, ledger, data)
    st["checked"] = now
    sigs = {i: _sig(e) for i, e in rows.items()}
    if st.get("known") is None:
        st["known"] = sigs
        return []
    known = st["known"]
    for i in [i for i in sigs if known.get(i) != sigs[i] and rows[i].get("status") != "active"]:
        known[i] = sigs[i]                                   # retired or replaced: nothing to say, recorded
    fit = lambda e: not ledger.is_routed_lesson(e) and ledger._matches_scope(e, role or "part", resume=True)  # noqa: E731
    out, seen = [], set(st.get("seen") or [])
    for i in sorted(sigs):
        if known.get(i) == sigs[i] or rows[i].get("status") != "active":
            continue
        if not fit(rows[i]):
            known[i] = sigs[i]                               # another role's: never this session's to hear
            continue
        if len(out) >= (cap or JIT_MAX):
            break
        known[i] = sigs[i]
        seen.add(i)
        out.append(_line(rows[i], "new"))
    st["seen"] = sorted(seen)
    return out


def _seed(st, ledger, mdir, role, root):
    """At the first call of a session: the start set (its brief shows them) counts as seen."""
    if st.get("seeded"):
        return
    st["seeded"] = True
    seen = set(st.get("seen") or [])
    t = ledger.owner_titles(mdir, role or "part", kit_root=root)
    seen |= {i for i, _ in t.get("principles", []) + t.get("rules", [])}
    st["seen"] = sorted(seen)


# signal: the owner's "at the moment it needs it" (M1): a prompt that names many themes would print a block like the one
# M1 removed from the start; the first lines go, the rest wait for their own moment (never marked seen)
JIT_MAX = 6


def _say(st, rows, cap=JIT_MAX):
    """The rows not yet shown (at most `cap`), marked shown."""
    seen = set(st.get("seen") or [])
    out = []
    for e, why in rows:
        if e["id"] not in seen and len(out) < cap:
            seen.add(e["id"])
            out.append(_line(e, why))
    st["seen"] = sorted(seen)
    return out


def _not_typed(text):
    """A prompt the harness wrote (a task's end, a message between sessions): its words are no subject of his. The
    harness's own markers, a format it writes."""
    head = str(text or "").lstrip()[:300]
    return head.startswith("<task-notification>") or "SYSTEM NOTIFICATION" in head or "<cross-session" in head


def prompt_note(data, root, task=""):
    """UserPromptSubmit / PreInvocation: the entries of the themes the prompt (and the step's task) names, and NL1's
    newer entries, once a session ("" when none)."""
    role = _role(data, root)
    if role == "clerk":
        return ""
    ledger = _load_ledger_module(root)
    sf = _seen_file(root, data)
    if ledger is None or not sf or not hasattr(ledger, "load_themes"):
        return ""
    mdir = _memory_dir(root, data)
    st = _read_state(sf)
    _seed(st, ledger, mdir, role, root)
    said = str(data.get("prompt") or data.get("lastUserInput") or "")
    text = "%s\n%s" % ("" if _not_typed(said) else said, task or "")
    names = [t["name"] for t in ledger.themes_in(ledger.load_themes(mdir), text)]
    jit = _say(st, [(e, e["_theme"]) for e in ledger.for_themes(mdir, names, role or "part", kit_root=root)])
    new = newer(root, data, st, ledger, mdir, role, force=True)
    _write_state(sf, st)
    return "\n".join(([JIT_HEAD] + jit if jit else []) + ([NEW_HEAD] + new if new else []))


# the kit commands whose words are a task or a plan: their text is matched to themes like a prompt (C1, M1: `step new`
# takes the task's words, `sub` adds an item, `ask` is a question to the owner)
TASK_COMMANDS = (["kit.py", "step", "new"], ["kit.py", "sub"], ["kit.py", "ask"], ["kit.py", "form"])


def tool_note(data, root):
    """PreToolUse: the entries this tool call is the trigger of, the themes of a task a kit command writes, and NL1's
    newer entries (at most once a minute), once a session ("" when none)."""
    role = _role(data, root)
    if role == "clerk":
        return ""
    ledger = _load_ledger_module(root)
    sf = _seen_file(root, data)
    if ledger is None or not sf or not hasattr(ledger, "for_action"):
        return ""
    name = str(data.get("tool_name") or (data.get("toolCall") or {}).get("name") or "")
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else ((data.get("toolCall") or {}).get("args") or {})
    cmd = str(ti.get("command") or ti.get("CommandLine") or "") if isinstance(ti, dict) else ""
    mdir = _memory_dir(root, data)
    st = _read_state(sf)
    _seed(st, ledger, mdir, role, root)
    rows = [(e, "at " + (name or "this call")) for e in ledger.for_action(mdir, role or "part", tool=name, cmd=cmd, kit_root=root)]
    task = " ".join(" ".join(s) for s in ledger.command_words(cmd) if any(ledger._has_run(s, w) for w in TASK_COMMANDS))
    if task:                                   # only the kit command's own words: never a grep beside it
        names = [t["name"] for t in ledger.themes_in(ledger.load_themes(mdir), task)]
        rows += [(e, e["_theme"]) for e in ledger.for_themes(mdir, names, role or "part", kit_root=root)]
    jit = _say(st, rows)
    new = newer(root, data, st, ledger, mdir, role)
    _write_state(sf, st)
    return "\n".join(([JIT_HEAD] + jit if jit else []) + ([NEW_HEAD] + new if new else []))
