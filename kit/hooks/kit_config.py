"""The kit's config, read by every hook: resolved from agy stdin (`cwd` / `workspacePaths`),
$KIT_PROJECT_DIR / $CLAUDE_PROJECT_DIR, parent of .agents/, or current directory."""
import json
import os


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


# ---------------------------------------------------------------- CL91: plain ArtifactData calls, a light guard
# The owner, 2026-11-29/30: the sync layer (pull/load/reconcile/sync/pins/printed-call guard) is gone; a session
# reads what it needs and writes its own post with the plain ArtifactData calls. One rule is policed, here, read by
# the guard (kit_orchestrator_guard.py) and the audit (usage.py):
#   - a board read (get/list/query of posts, comments...) goes to files (`out_dir`), and a list or query is bounded
#     (a `where` or a `limit`): the reply then holds a file list, not the board (~20 tokens a document inline).
# Nothing else about reads, and nothing about writes: each write is pinned to the version its last read or write reply
# gave (seen.json, read by the PostToolUse hook below), and a refused one re-reads that one document (`kit.py artifact
# post`).
import re as _re
import time as _time

BOARD_COLLS = _re.compile(r"^(?:repos/[^/]+/)?(posts|comments|kit_docs|kit_repos|activity)$")
READ_WAY = ("add `out_dir` (the documents go to files, the reply lists them) and, to a list or query, a `where` or a "
            "`limit`; your own post: `python3 -I .kit/kit.py artifact post <id>` prints its calls")


def _real(p):
    return os.path.realpath(str(p)) if p else ""


def call_writes(ti):
    """The writes of an ArtifactData call: a batch's `writes`, or the call itself as one write."""
    act = str(ti.get("action") or "")
    if act == "batch":
        return [w for w in (ti.get("writes") or []) if isinstance(w, dict)]
    if act in ("set", "update", "str_replace", "delete"):
        return [dict(ti, op=act)]
    return []


def board_call(ti):
    """True when this ArtifactData call reads or writes the board (posts, comments, the files' map, the attached boards,
    the activity line), whatever the artifact: the guard decides those, any other database passes."""
    colls = [str(w.get("collection") or "") for w in call_writes(ti)] or [str(ti.get("collection") or "")]
    return any(BOARD_COLLS.match(c) for c in colls)


def read_refusal(ti):
    """CL91, the one board rule: None, or why this read is refused. A get, list or query of a board collection without
    `out_dir`, or a list or query with neither a `where` nor a `limit`. Writes and every other call: None."""
    act = str(ti.get("action") or "")
    if act not in ("get", "list", "query") or not board_call(ti):
        return None
    q = ti.get("query") if isinstance(ti.get("query"), dict) else {}
    mcp = mcp_input(ti)
    if mcp is not None:
        # the harness gives an MCP data call (db_get/db_list/db_query) to hooks as ArtifactData, its own input under
        # `mcp_call`: that tool has no `out_dir` (the reply hook saves its documents to files instead, save_mcp_docs)
        q = mcp
    miss = []
    if mcp is None and not str(ti.get("out_dir") or "").strip():
        miss.append("no `out_dir`")
    if act in ("list", "query") and not q.get("where") and not q.get("limit") and not q.get("cursor"):
        miss.append("no `where` nor `limit`")
    if not miss:
        return None
    return "a %s of %s with %s" % (act, ti.get("collection"), " and ".join(miss))


def mcp_input(ti):
    """The MCP tool's own input when the harness wrapped an MCP data call as ArtifactData (`mcp_call`), else None."""
    m = ti.get("mcp_call") if isinstance(ti, dict) else None
    return (m.get("tool_input") or {}) if isinstance(m, dict) else None


def _mcp_docs(text):
    """[{id, version, data}] of the documents an MCP db_get/db_list/db_query reply returns, one JSON object a line."""
    out, cand = [], []
    try:                                              # the reply as one object: {"docs": [...]} (seen 2026-12-04)
        whole = json.loads(str(text or "").strip())
        cand = list(whole.get("docs") or []) if isinstance(whole, dict) else []
    except ValueError:
        pass
    for line in str(text or "").splitlines():          # or one JSON object a line, as the tool's description says
        line = line.strip()
        if line.startswith("{"):
            try:
                cand.append(json.loads(line))
            except ValueError:
                pass
    for d in cand:
        if isinstance(d, dict) and d.get("id") and isinstance(d.get("version"), int) and isinstance(d.get("data"), dict):
            out.append({"id": str(d["id"]), "version": d["version"], "data": d["data"]})
    return out


def save_mcp_docs(base, ti, text):
    """[(doc_id, version, path)]: the documents of an MCP data read, saved where ArtifactData's `out_dir` puts them
    (base/in/<collection>/<id>.json, {id, version, data}), so `kit.py artifact read` loads them the same way."""
    coll = str(ti.get("collection") or (mcp_input(ti) or {}).get("collection") or "").strip("/")
    if not coll or ".." in coll.split("/"):
        return []
    d = os.path.join(base, "in", *coll.split("/"))
    out = []
    for doc in _mcp_docs(text):
        if "/" in doc["id"] or doc["id"] in (".", ".."):
            continue
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, doc["id"] + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        out.append((doc["id"], str(doc["version"]), path))
    return out


SEEN = "seen.json"
_SAVED = _re.compile(r'"([^"]+)"\s+\d+\s+bytes\s+version\s+(\d+)\s+"([^"]+)"')
_VERSION_OF = _re.compile(r"\bversion\s+(\d+)")
# NL1: a refusal names the version now on the Artifact ("its current version is 17", "current version: 17")
# BW1: the live tool says "the document is no longer at version 12 ... it is now at version 14": the version it is NOW at,
# never the first "version N" of the text (the stale pin), which the old fallback took
_CURRENT_OF = _re.compile(r"(?:current\s+version(?:\s+is|\s*:|\s+of\s+\S+\s+is)?|(?:is\s+)?now\s+at\s+version)\s+(\d+)", _re.I)
_REFUSED = _re.compile(r"version_mismatch|batch write failed|writes? nothing|nothing (?:was )?written|not written|refused|conflict|has changed|"
                       r"changed since|version mismatch|current version|no pin|carries no", _re.I)


def _resp_text(resp):
    if isinstance(resp, str):
        return resp
    if isinstance(resp, list):
        return "\n".join(_resp_text(x) for x in resp)
    if isinstance(resp, dict):
        for k in ("text", "content", "output", "result", "stdout"):
            if k in resp:
                return _resp_text(resp[k])
        return json.dumps(resp, ensure_ascii=False)
    return str(resp or "")


def _saved_files(resp):
    """[(doc_id, version, path)] from a structured ArtifactData read reply: {"db_read": {"saved": {"files": [{id, path,
    version}]}}}. The tool now answers with this object, not the text lines _SAVED reads (its JSON dump escapes the quotes)."""
    out = []
    if isinstance(resp, dict):
        rd = resp.get("db_read") if isinstance(resp.get("db_read"), dict) else resp
        saved = rd.get("saved") if isinstance(rd, dict) else None
        for f in (saved or {}).get("files") or [] if isinstance(saved, dict) else []:
            if isinstance(f, dict) and f.get("id") and f.get("path") and isinstance(f.get("version"), int):
                out.append((str(f["id"]), str(f["version"]), str(f["path"])))
    return out


def _read_docs(resp):
    """CL90: [(doc_id, version)] of the documents a structured read reply returns ({"db_read": {"docs": [{id,
    version}]}}): the versions of a read with no out_dir, or of a document the reply did not save as a file."""
    out = []
    rd = resp.get("db_read") if isinstance(resp, dict) and isinstance(resp.get("db_read"), dict) else None
    for x in (rd or {}).get("docs") or []:
        if isinstance(x, dict) and x.get("id") and isinstance(x.get("version"), int) and not isinstance(x["version"], bool):
            out.append((str(x["id"]), x["version"]))
    return out


_BATCH_LINE = _re.compile(r'(?:set|update|delete)\s+"([^"]+)"\s*/\s*"([^"]+)"\s*\(version\s+(\d+)\)')


def _batch_outcome(resp, text):
    """CL90: (committed?, {"<collection>/<doc_id>": version}) from a batch reply. Structured: {"db_write": {"op":
    "batch", "committed": bool, "results": [{op, collection, doc_id, version}]}}; text: `- set "<coll>"/"<id>"
    (version N)` lines. committed is None when the reply says neither."""
    wr = resp.get("db_write") if isinstance(resp, dict) and isinstance(resp.get("db_write"), dict) else None
    vers = {}
    if wr is not None:
        for x in wr.get("results") or []:
            if (isinstance(x, dict) and x.get("collection") and x.get("doc_id") and x.get("op") != "delete"
                    and isinstance(x.get("version"), int) and not isinstance(x["version"], bool)):
                vers["%s/%s" % (x["collection"], x["doc_id"])] = x["version"]
        c = wr.get("committed")
        return (c if isinstance(c, bool) else None), vers
    for coll, did, ver in _BATCH_LINE.findall(text or ""):
        vers["%s/%s" % (coll, did)] = int(ver)
    return None, vers


def _write_version(resp):
    """The new version a structured write reply names ({"db_write": {..., "version": N}} or a top-level "version")."""
    if isinstance(resp, dict):
        for v in [resp] + [x for x in resp.values() if isinstance(x, dict)]:
            if isinstance(v.get("version"), int):
                return v["version"]
    return None


def seen_read(base):
    try:
        with open(os.path.join(base, SEEN), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    d.setdefault("versions", {})
    d.setdefault("batches", {})
    d.setdefault("refused", {})
    return d


def seen_record(base, ti, resp, error=False):
    """PostToolUse ArtifactData: what the reply said, so the kit never asks the model to copy a number: each saved
    document's version (`get`/`list`/`query` with `out_dir`), each write's new version, and whether a batch went in.
    {"versions": {"<collection>/<doc_id>": N}, "batches": {"<first file_path>": {"ok": bool, "text": ...}}}."""
    text = _resp_text(resp)
    d = seen_read(base)
    act = str(ti.get("action") or "")
    if act in ("get", "list", "query") and not error and board_call(ti):
        d["read_at"] = _time.time()                   # CL91: a board read was made (an empty answer is fresh too)
    if act in ("get", "list", "query"):
        saved = set()
        mcp_saved = save_mcp_docs(base, ti, text) if mcp_input(ti) is not None and not error else []
        for did, ver, path in mcp_saved or _saved_files(resp) or _SAVED.findall(text):
            out = _real(ti.get("out_dir") or (os.path.join(base, "in") if mcp_saved else ""))
            rel = os.path.relpath(_real(path), out) if out else ""
            coll = os.path.dirname(rel).replace(os.sep, "/") if rel and not rel.startswith("..") else str(
                ti.get("collection") or "")
            d["versions"]["%s/%s" % (coll, did)] = {"version": int(ver), "path": _real(path), "at": _time.time()}
            saved.add(str(did))
        # CL90: a document the reply returned but saved no file for (no out_dir, a skipped file): its version all the same
        rd = resp.get("db_read") if isinstance(resp, dict) and isinstance(resp.get("db_read"), dict) else {}
        coll = str(rd.get("collection") or ti.get("collection") or "")
        docs = _read_docs(resp)
        for did, ver in docs:
            if did not in saved and coll:
                d["versions"]["%s/%s" % (coll, did)] = {"version": int(ver), "at": _time.time()}
        if act == "get" and not error and not saved and not docs and ti.get("doc_id"):
            # CL91: "No document": the next write of it is a create (`artifact post` reads before a blind write)
            d.setdefault("absent", {})["%s/%s" % (ti.get("collection"), ti.get("doc_id"))] = _time.time()
    elif act == "batch":
        ws = call_writes(ti)
        key = _real(ws[0].get("file_path")) if ws and ws[0].get("file_path") else "inline"
        # a structured reply only comes back when the batch went in (a refusal is a tool error); its text holds post
        # ids such as "cl81-a-part-is-refused-only-...", so the refusal pattern reads only a plain-text reply
        committed, vers = _batch_outcome(resp, text)
        if committed is None:
            ok = not error and (isinstance(resp, dict) or not _REFUSED.search(text))
        else:
            ok = committed and not error              # CL90: the reply's own word ("committed": false is a refusal)
        d["batches"][key] = {"ok": ok, "text": text[:2000], "at": _time.time(),
                             "docs": ["%s/%s" % (w.get("collection"), w.get("doc_id")) for w in ws]}
        if ok:                                        # CL90: each write's new version, as the reply names it
            for k, v in vers.items():
                d["versions"][k] = {"version": int(v), "at": _time.time()}
                d["refused"].pop(k, None)
            d["batches"][key]["versions"] = vers
        elif board_call(ti):
            # CB1: a refused batch wrote nothing: each post in it is re-read by `artifact post` (one read for them all,
            # n counts toward "refused twice"); each comment in it goes again (its sent copy dropped), never lost
            for w in ws:
                coll, did = str(w.get("collection") or ""), str(w.get("doc_id") or "")
                if not did:
                    continue
                if coll.endswith("posts") and w.get("op") in ("set", "update"):
                    prev = d["refused"].get("%s/%s" % (coll, did)) or {}
                    d["refused"]["%s/%s" % (coll, did)] = {"at": _time.time(), "current": None, "text": text[:500],
                                                          "n": int(prev.get("n") or 0) + 1}
                elif coll.endswith("comments"):
                    try:
                        os.remove(os.path.join(base, "sent", "comments", did + ".json"))
                    except OSError:
                        pass
    elif act in ("set", "update", "str_replace", "delete"):
        ver = _write_version(resp)
        refused = error or _REFUSED.search(text)
        # BW1: a refusal names the pin it refused first ("no longer at version 12"): only the version it is now at counts
        m = _CURRENT_OF.search(text) if refused else _VERSION_OF.search(text)
        if ver is None and m:
            ver = int(m.group(1))
        key = "%s/%s" % (ti.get("collection"), ti.get("doc_id"))
        if not error and (isinstance(resp, dict) or not _REFUSED.search(text)):
            if ver is not None:
                d["versions"][key] = {"version": int(ver), "at": _time.time()}
            d["refused"].pop(key, None)
        else:                                         # CL91: a refused pin: `artifact post` re-reads this one document
            prev = d["refused"].get(key) or {}
            d["refused"][key] = {"at": _time.time(), "current": ver, "text": text[:500], "n": int(prev.get("n") or 0) + 1}
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, SEEN), "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    return d
