"""kitcore.board_store: single source of truth for board I/O, repo scope (§ 3.4), and ArtifactData plans (P1.4)."""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

from kitcore import common, platform, state

ACTOR_ENV = platform.ACTOR_ENV
MINE_OPS = ("set", "update", "str_replace")

_HOOKS = {
    "test_guard": None,
    "board_request": None,
    "board_write": None,
}


def register_hooks(**kw):
    """Allow scripts/kit.py to keep legacy test patches (kit._board_request, kit._board_write) visible here."""
    for k, v in kw.items():
        if k in _HOOKS:
            _HOOKS[k] = v


def _repo_slug(name):
    s = str(name or "").strip()
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9_-]+", "-", s.lower()).strip("-")


def _index_cache_path(repo_root=None):
    return os.path.join(common.run_dir(repo_root), "artifact", "index.json")


def record_index(index_doc, repo_root=None):
    """Persist the latest read `kit_repos/_index` under run_dir()/artifact/index.json for § 3.4 primary cross-checks."""
    if not isinstance(index_doc, dict):
        return None
    p = _index_cache_path(repo_root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    common.write_doc(p, index_doc)
    return p


def _cached_index(repo_root=None):
    art_base = os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(common.run_dir(repo_root), "artifact")
    for p in (
        _index_cache_path(repo_root),
        os.path.join(art_base, "in", "kit_repos", "_index.json"),
    ):
        doc = common.read_json(p)
        if isinstance(doc, dict):
            return doc.get("data") if isinstance(doc.get("data"), dict) else doc
    return None


def _index_primary_slug(index_doc):
    if not isinstance(index_doc, dict):
        return ""
    prim = index_doc.get("primary")
    if isinstance(prim, dict):
        return _repo_slug(prim.get("id") or prim.get("repo") or prim.get("name") or "")
    if isinstance(prim, str):
        return _repo_slug(prim)
    return ""


def scope(cfg=None, index=None, repo_root=None):
    """Repo scope on a shared Artifact board (§ 3.4 rule 1).
    Returns {"repo_id", "prefix", "owns_artifact", "url", "ok", "error"}."""
    r = repo_root or common.root()
    c = common.config(r) if cfg is None else (cfg or {})
    k = c.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    repo_id = _repo_slug(k.get("github") or c.get("project") or os.path.basename(os.path.abspath(r)))
    url = os.environ.get("KIT_ARTIFACT_URL") or str(a.get("url") or "")
    prefix = a.get("prefix")
    if prefix is None and a.get("repo"):
        prefix = "repos/%s/" % _repo_slug(a["repo"])
    standalone_url = ""
    if not url:
        cfg_global = common.CONFIG if cfg is None else {}
        for u in (
            cfg_global.get("board_url"),
            c.get("board_url"),
            (cfg_global.get("kit") or {}).get("artifact_url"),
            k.get("artifact_url"),
        ):
            if u and "claude.ai/" in str(u):
                url, standalone_url = str(u), str(u)
                break
    primary = _repo_slug(a.get("primary")) if a.get("primary") else ""
    owns = bool(primary and repo_id and primary == repo_id)
    env_pre = os.environ.get("KIT_ARTIFACT_PREFIX")
    if env_pre is not None:
        prefix = env_pre
    prefix = str(prefix or "").strip()
    if prefix and not prefix.endswith("/"):
        prefix += "/"

    err = None
    if a and url and not prefix and not owns:
        err = (
            "REFUSED: kit.artifact has no prefix and kit.artifact.primary (%r) is not this repo (%r); "
            "set kit.artifact.prefix (e.g. 'repos/%s/') or kit.artifact.primary before writing"
            % (primary or "", repo_id, repo_id)
        )
    elif not a and standalone_url and not prefix:
        owns = True

    # § 3.4 rule 1 (Case 6): cross-check config primary against kit_repos/_index.primary.name whenever read.
    idx = index if index is not None else _cached_index(r)
    if err is None and owns and not prefix and idx is not None:
        idx_primary = _index_primary_slug(idx)
        if idx_primary and repo_id and idx_primary != repo_id:
            owns = False
            err = (
                "REFUSED: config says this repo (%r) is primary, but kit_repos/_index names %r as primary"
                % (repo_id, idx_primary)
            )

    return {
        "repo_id": repo_id,
        "prefix": prefix,
        "owns_artifact": owns,
        "url": url.rstrip("/") if url else "",
        "ok": err is None,
        "error": err,
    }


def check_write_scope(collection, cfg=None, index=None, repo_root=None):
    """§ 3.4 rule 2: check whether a write to `collection` is inside this repo's scope.
    Returns None when allowed, or a refusal reason string."""
    sc = scope(cfg, index=index, repo_root=repo_root)
    if not sc["url"]:
        return None
    if not sc["ok"]:
        return sc["error"]
    coll = str(collection or "").strip().lstrip("/")
    if not coll:
        return "REFUSED: empty Artifact collection"
    pre = sc["prefix"]
    if pre:
        if coll == "kit_repos" or coll.startswith("kit_repos/"):
            return (
                "REFUSED: repo %r is an attached board (prefix %r); only the primary repo may write %r"
                % (sc["repo_id"], pre, coll)
            )
        if not coll.startswith(pre):
            return (
                "REFUSED: repo %r is scoped to prefix %r; cannot write to %r"
                % (sc["repo_id"], pre, coll)
            )
        return None
    if sc["owns_artifact"]:
        if coll.startswith("repos/"):
            return (
                "REFUSED: primary repo %r cannot write inside another repo's collection %r"
                % (sc["repo_id"], coll)
            )
        return None
    return (
        "REFUSED: repo %r has no prefix and does not own the Artifact; cannot write to %r"
        % (sc["repo_id"], coll)
    )


_check_target = check_write_scope


def attached_board(cfg=None, index=None, repo_root=None):
    """Return {"url", "prefix"} for the configured Artifact board, or None. Raises ValueError on scope error."""
    sc = scope(cfg, index=index, repo_root=repo_root)
    if not sc["url"]:
        return None
    if not sc["ok"]:
        raise ValueError(sc["error"])
    return {"url": sc["url"], "prefix": sc["prefix"]}


def art_prefix(cfg=None, repo_root=None):
    a = attached_board(cfg, repo_root=repo_root)
    return a["prefix"] if a else ""


def art_key(coll_or_key, cfg=None, repo_root=None):
    """`repos/board/posts/x` -> `posts/x`; a key without the prefix is kept."""
    pre = art_prefix(cfg, repo_root=repo_root)
    return coll_or_key[len(pre):] if pre and coll_or_key.startswith(pre) else coll_or_key


# A1e (the owner, 2026-12-10: "a feature that automatically updates artifact commands and adapts the kit to them"):
# the store's tools by capability, never by name. One table of every form the store's tools take; hooks normalise a
# call of any form to the ArtifactData shape ({action, collection, doc_id, data, writes, query, url, if_version}), so
# every board rule sees them all. Which form a session has is learnt from its own calls (forms.json beside seen.json):
# the first store call that goes through records its form; "No such tool" or a failed input validation marks the form
# dead, said once, and nothing the kit prints names it again.
STORE_FORMS = (
    ("artifactdata", re.compile(r"^ArtifactData$")),                      # built in (Claude Code; a fired task)
    ("mcp", re.compile(r"^mcp__claude-artifacts__(db_get|db_list|db_query|db_write_files|db_write|db_delete|db_batch)$")),  # the MCP one
)
FORM_TOOLS = {"artifactdata": {"read": "ArtifactData", "write": "ArtifactData"},
              "mcp": {"read": "mcp__claude-artifacts__db_query", "write": "mcp__claude-artifacts__db_write"}}
# a call that (re)declares a page's capabilities: the Artifact tool's publish, or the MCP tools' declare/publish
DECLARE_TOOL = re.compile(r"^(?:Artifact|mcp__claude-artifacts__(?:declare_capabilities|publish\w*))$")
FORMS = "forms.json"
DEAD_FORM = re.compile(r"no such tool|tool .{0,40}not (?:found|available)|inputvalidationerror|input validation|"
                       r"invalid (?:tool )?input|unknown tool", re.I)


def store_form(name):
    """'artifactdata', 'mcp' or None: which form of the store's tools a tool name is."""
    for form, pat in STORE_FORMS:
        if pat.match(str(name or "")):
            return form
    return None


def _mcp_where(w):
    if isinstance(w, dict):
        return [w.get("field"), w.get("op"), w.get("value")]
    return list(w) if isinstance(w, (list, tuple)) else w


def _mcp_one(op, ti):
    """One MCP store call's input as an ArtifactData call (its own input kept under `mcp_call`)."""
    path = str(ti.get("path") or "").strip("/")
    coll, did = ti.get("collection"), ti.get("doc_id") or ti.get("id")
    if path and not coll:
        segs = path.split("/")
        coll, did = ("/".join(segs[:-1]), segs[-1]) if len(segs) % 2 == 0 else (path, did)
    act = {"db_get": "get", "db_list": "list", "db_query": "query", "db_delete": "delete", "db_batch": "batch"}.get(op)
    many = ti.get("ops") if op == "db_write" else ti.get("files") if op == "db_write_files" else None
    if isinstance(many, list):                        # B2j: the tools' own shape, {slug, ops|files: [{op, path, ...}]}
        return {"action": "batch", "url": ti.get("slug") or ti.get("url"), "mcp_call": {"tool_input": ti},
                "writes": [dict(_mcp_one("db_write", dict(w, ops=None)), op=str(w.get("op") or "set"))
                           for w in many if isinstance(w, dict)]}
    if op == "db_write":
        act = str(ti.get("op") or ti.get("action") or ("update" if ti.get("merge") else "set"))
    out = {"action": act, "collection": coll, "url": ti.get("slug") or ti.get("url"), "mcp_call": {"tool_input": ti}}
    if did is not None:
        out["doc_id"] = did
    for k in ("data", "old_str", "new_str", "field", "file_path"):
        if k in ti:
            out[k] = ti[k]
    v = ti.get("version", ti.get("if_version", ti.get("ifVersion")))
    if v is not None:
        out["if_version"] = v
    q = {k: ti[k] for k in ("limit", "cursor", "orderBy", "order_by") if k in ti}
    if ti.get("where"):
        q["where"] = [_mcp_where(w) for w in ti["where"]]
    if q:
        out["query"] = q
    if act == "batch":
        out["writes"] = [dict(_mcp_one("db_write", w), op=str(w.get("op") or "set")) for w in (ti.get("writes") or [])
                         if isinstance(w, dict)]
    return out


def normalize(name, ti):
    """A store call of any form as the ArtifactData call it is, or None when `name` is no store tool (A1e)."""
    form = store_form(name)
    if form is None or not isinstance(ti, dict):
        return None
    if form == "artifactdata":
        return ti
    return _mcp_one(STORE_FORMS[1][1].match(name).group(1), ti)


def _forms_path(base=None):
    return os.path.join(base or os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(common.root(), ".kit", "run", "artifact"), FORMS)


def forms_read(base=None):
    try:
        with open(_forms_path(base), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _forms_write(d, base=None):
    p = _forms_path(base)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)


def form_seen(name, error_text=None, base=None):
    """Record what a store call says of its form: the form works (it went through), or it is dead (a "No such tool"
    or a failed input validation). Returns the line to say once when a form has just died, else ""."""
    form = store_form(name)
    if form is None:
        return ""
    d = forms_read(base)
    dead = list(d.get("dead") or [])
    if error_text is None:
        if d.get("used") != form or form in dead:
            d["used"] = form
            d["dead"] = [f for f in dead if f != form]
            _forms_write(d, base)
        return ""
    if not DEAD_FORM.search(str(error_text)) or form in dead:
        return ""
    d["dead"] = dead + [form]
    alive = [f for f, _ in STORE_FORMS if f not in d["dead"]]
    if d.get("used") == form:
        d["used"] = alive[0] if alive else None
    _forms_write(d, base)
    if not alive:
        return "The board's store tools answer in no form this kit knows (%s): said once; `kit.py doctor` checks the contract." % name
    return ("%s is not a tool of this session: the kit now prints the store's other form (%s, %s), and never %s again "
            "(said once)." % (name, FORM_TOOLS[alive[0]]["write"], FORM_TOOLS[alive[0]]["read"], name))


def live_form(base=None):
    """The form the kit prints: the one this session used, else the first not dead (ArtifactData by default)."""
    d = forms_read(base)
    dead = set(d.get("dead") or [])
    if d.get("used") in FORM_TOOLS and d["used"] not in dead:
        return d["used"]
    return next((f for f, _ in STORE_FORMS if f not in dead), STORE_FORMS[0][0])


def as_form(call, form=None):
    """(tool, input): an ArtifactData-shaped call as this session's live form prints it (A1e)."""
    form = form or live_form()
    if form == "artifactdata" or not isinstance(call, dict):
        return FORM_TOOLS["artifactdata"]["read" if call.get("action") in ("get", "list", "query") else "write"], call
    act = str(call.get("action") or "")
    m = {"slug": call.get("url"), "collection": call.get("collection")}
    if call.get("doc_id") is not None:
        m["doc_id"] = call["doc_id"]
    q = call.get("query") if isinstance(call.get("query"), dict) else {}
    if q.get("where"):
        m["where"] = [{"field": w[0], "op": w[1], "value": w[2]} for w in q["where"] if isinstance(w, (list, tuple)) and len(w) == 3]
    for k in ("limit", "cursor", "orderBy"):
        if q.get(k):
            m[k] = q[k]
    if act in ("get", "list", "query"):
        return "mcp__claude-artifacts__db_" + act, m
    if act in ("batch", "set", "update", "merge", "delete"):
        # B2j: db_write takes {slug, ops: [{op, path, data, ifVersion}]}; a write whose data is a file goes by
        # db_write_files {slug, files: [{op, path, file_path, ifVersion}]} (db_write has no file_path)
        ws = [dict(w, op=w.get("op") or "set") for w in call.get("writes") or []] if act == "batch" else [dict(call, op=act)]
        files = bool(ws) and all(w.get("file_path") for w in ws)
        out = []
        for w in ws:
            one = {"op": w["op"], "path": "%s/%s" % (w.get("collection"), w.get("doc_id"))}
            one.update({"file_path": w["file_path"]} if files else {k: w[k] for k in ("data",) if k in w})
            if w.get("if_version") is not None:
                one["ifVersion"] = w["if_version"]
            out.append(one)
        return (("mcp__claude-artifacts__db_write_files", {"slug": call.get("url"), "files": out}) if files else
                (FORM_TOOLS["mcp"]["write"], {"slug": call.get("url"), "ops": out}))
    m.update({k: call[k] for k in ("data", "old_str", "new_str", "field") if k in call})
    m["op"] = act
    if call.get("if_version") is not None:
        m["version"] = call["if_version"]
    return FORM_TOOLS["mcp"]["write"], m


def printed(call, form=None):
    """One store call as the kit prints it: "`<tool>` <input JSON>", in this session's live form (A1e)."""
    tool, ti = as_form(call, form)
    return "`%s` %s" % (tool, json.dumps(ti, ensure_ascii=False))


# the tool a session sends a board write with, named in the instructions kit prints (B4: the name lives here); A1e: the
# form this session has, read once a process (each kit command is one)
WRITE_TOOL = FORM_TOOLS[live_form()]["write"]
READ_TOOL = FORM_TOOLS[live_form()]["read"]


def repo_collection(board_id, coll="posts"):
    """An attached board's collection on the Artifact: `repos/<board id>/<coll>` (P3.4b: kept here, B4)."""
    return "repos/%s/%s" % (board_id, coll)


def artifact_url(cfg=None, repo_root=None):
    a = attached_board(cfg, repo_root=repo_root)
    return a["url"] if a else ""


OWNER_COLL = "owner"     # A1a: the page's seals on the owner's comments, a pageOnly path no Claude session can write


# The board page's declaration (A1a, A1c): the paths only the page writes, the tools never declared, the contract.
NEVER_DECLARED = ("send_message", "create_session")    # refused to every page (blocked_by_policy, A1 probe)
CONTRACT = "0.2.109"                                    # the contract the page is written against (A1, 2026-12-10)


def owner_paths(boards=None):
    """The pageOnly paths of the owner's seals: the primary board's, then one per attached board (its id)."""
    return [OWNER_COLL] + ["%s/%s" % (repo_collection(b, "").rstrip("/"), OWNER_COLL) for b in (boards or [])]


def declaration_problems(caps, boards=None):
    """Why a publish or redeclare of the board's capabilities must be refused: it drops an owner pageOnly path (A1a),
    or declares a tool the platform never grants a page. [] when it may go; None caps (omitted) carry forward."""
    if caps is None:
        return []
    if not isinstance(caps, dict):
        return ["capabilities is not an object"]
    out = []
    db = caps.get("db")
    kept = set((db or {}).get("pageOnly") or []) if isinstance(db, dict) else set()
    for p in owner_paths(boards):
        if p not in kept:
            out.append("it drops pageOnly %s: the owner's seals would become writable by any session (A1a)" % p)
    for srv in ((caps.get("mcp") or {}).get("servers") or []):
        for t in (srv or {}).get("tools") or []:
            if t in NEVER_DECLARED:
                out.append("it declares %s/%s, which the platform refuses to every page (blocked_by_policy)"
                           % ((srv or {}).get("server"), t))
    return out


def owner_seals(cfg=None, repo_root=None, db_path=None):
    """{comment id: seal} the board page wrote for the owner's comments (A1a), from the local copy (`kit.py artifact
    read` brings them); None when the board is no Artifact: the local board's CLI already refuses a session's comment
    signed by the owner, so there `from` alone says it."""
    try:
        if not artifact_url(cfg, repo_root=repo_root):
            return None
    except ValueError:                                # a scope error: still an Artifact board, so seals rule
        pass
    import sqlite3
    root = repo_root or common.root()
    db = db_path or os.path.join(root, ".kit", "board_data", "board.db")
    out = {}
    try:
        # signal: sqlite's busy wait: the lock's holder decides; the number only stops a wait on a stuck writer
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            for did, raw in conn.execute("SELECT doc_id, data FROM docs WHERE collection=?", (OWNER_COLL,)):
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    out[did] = d
        finally:
            conn.close()
    except sqlite3.Error:
        pass
    return out


def is_his(cid, c, seals, owner="owner", unsigned=False):
    """A1a: is comment `cid` the owner's word? On an Artifact board (`seals` a dict) only with the page's seal for that
    comment on the same post, whatever its `from` says; elsewhere by its `from` (`unsigned`: a missing `from` too)."""
    if not isinstance(c, dict):
        return False
    if seals is None:
        return c.get("from") == owner or (unsigned and c.get("from") is None)
    seal = seals.get(str(cid))
    return isinstance(seal, dict) and str(seal.get("post_id") or "") == str(c.get("post_id") or "")


def local_board_url(cfg=None, repo_root=None):
    """The local board server (the copy scripts use), even when config's board_url is an Artifact."""
    c = common.config(repo_root) if cfg is None else (cfg or {})
    u = os.environ.get("KIT_BOARD_URL") or str(c.get("board_url") or "")
    if u and "claude.ai/" not in u:
        return u.rstrip("/")
    port = int(os.environ.get("KIT_BOARD_PORT") or (c.get("kit") or {}).get("board_port") or 8765)
    return "http://127.0.0.1:%d" % port


# signal: a local health call answers in milliseconds; the timeout only stops a board that hangs (no answer is the answer)
def board_answers(url=None, repo_root=None, timeout=2):
    """CA3: whether the board at `url` (default `local_board_url()`) answers: the one question every reader asks
    before reading it, never whether a board.db file is here (a worktree, or a server rooted elsewhere, has none)."""
    if not url and os.environ.get("KIT_TEST") and not os.environ.get("KIT_BOARD_URL"):
        return False                       # D20: a test run never reads the real board on the default port by chance
    u = (url or local_board_url(repo_root=repo_root)).rstrip("/")
    try:
        tg = _HOOKS.get("test_guard")
        if tg:
            tg.check_board(u, "GET")
        with urllib.request.urlopen(u + "/_api/health", timeout=timeout) as r:
            return bool(json.loads(r.read().decode("utf-8") or "{}").get("ok"))
    except Exception:  # noqa: BLE001 - no answer is the answer
        return False


# signal: the same limit `_all_posts` asks the board server for (the live board holds 371 posts on 2026-12-11)
def server_docs(collection, repo_root=None, limit=5000):
    """CA3: {doc_id: data} of one collection, read from the board at `local_board_url()` (a worktree's, or a server
    rooted elsewhere); {} when it does not answer."""
    if not board_answers(repo_root=repo_root):
        return {}
    r = request(local_board_url(repo_root=repo_root), "db/%s?limit=%d" % (collection, limit),
                token=resolve_board_token(None, repo_root=repo_root))
    return {d["id"]: d.get("data") or {} for d in (r or {}).get("docs") or [] if isinstance(d, dict) and d.get("id")}


def resolve_board_url(explicit=None, cfg=None, repo_root=None):
    c = common.config(repo_root) if cfg is None else (cfg or {})
    u = (explicit or os.environ.get("KIT_BOARD_URL") or c.get("board_url") or "http://127.0.0.1:8765").rstrip("/")
    return local_board_url(c, repo_root=repo_root) if "claude.ai/" in u else u


def resolve_board_token(explicit=None, repo_root=None):
    if explicit:
        return explicit
    env_tok = os.environ.get("KIT_BOARD_TOKEN")
    if env_tok:
        return env_tok.strip() or None
    r = repo_root or common.root()
    import importlib.util
    for bt_path in (
        os.path.join(r, ".kit", "board_token.py"),
        os.path.join(r, "kit", "board", "board_token.py"),
    ):
        if os.path.isfile(bt_path):
            try:
                spec = importlib.util.spec_from_file_location("kit_board_token", bt_path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "read_token"):
                    return mod.read_token(r)
            except Exception:
                pass
            break
    for tok_path in (
        os.path.join(r, ".kit", "board_data", "token"),
        os.path.join(
            os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
            "board-kit", "board_token",
        ),
    ):
        if os.path.isfile(tok_path):
            try:
                with open(tok_path, encoding="utf-8") as fh:
                    tok = fh.read().strip()
                if tok:
                    return tok
            except OSError:
                pass
    return None


def session_actor():
    """CL79: who this session is in the board's changes log (X-Kit-Actor)."""
    who = next((v for v in (os.environ.get(k) for k in ACTOR_ENV) if v), "")
    return re.sub(r"[^A-Za-z0-9._:-]", "", who)[:48]


def change_is_mine(change, me=None):
    """CL79: True when a board change log entry was written by this session."""
    me = session_actor() if me is None else me
    if change.get("op") not in MINE_OPS:
        return False
    actor = str(change.get("actor") or "")
    if not actor:
        return False
    m = re.search(r"\(([^()]*)\)$", actor)
    return (m.group(1) if m else "") == me


def request(url, path, body=None, token=None, method=None, actor=None):
    """HTTP JSON call to the local board server."""
    tg = _HOOKS.get("test_guard")
    if tg:
        tg.check_board(url, method or ("POST" if body is not None else "GET"))
    hdr = {"Content-Type": "application/json"}
    if token:
        hdr["X-Kit-Token"] = token
    me = actor or session_actor()
    if me:
        hdr["X-Kit-Actor"] = me
    req = urllib.request.Request(
        url.rstrip("/") + "/_api/" + path,
        data=None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=hdr,
        method=method,
    )
    # signal: a call to the board server on this machine, which answers at once when up; the number only cuts a hung socket
    with urllib.request.urlopen(req, timeout=15) as res:
        return json.load(res)


def clerk_watching(cfg=None, repo_root=None):
    """W2/A1f: True when a clerk watches the local board's comments, False when the server answers with none, None
    when no board server answers here (the web: the clerk's "board clerk ready, watching" message is the proof)."""
    c = common.config(repo_root) if cfg is None else (cfg or {})
    try:
        st = request(local_board_url(c, repo_root=repo_root), "comments/status", token=resolve_board_token(repo_root=repo_root))
    except Exception:  # noqa: BLE001 - no server: not known, said by the caller
        return None
    return "clerk" in (st.get("watchers") or []) if isinstance(st, dict) else None


def write(cmd, coll, doc_id, data, env=None, repo_root=None):
    """Write to the local board via .kit/board_cli.py."""
    r = repo_root or common.root()
    cli = os.path.join(r, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return False
    try:
        res = subprocess.run(
            [sys.executable, "-I", cli, cmd, coll, doc_id, "--data", json.dumps(data, ensure_ascii=False)],
            # signal: board_cli.py writes one doc to the local board; a hung write is cut and this function returns False
            capture_output=True, text=True, timeout=20, cwd=r, env=dict(os.environ, **(env or {})),
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def put(coll, doc_id, data, env=None, repo_root=None):
    fn = _HOOKS["board_write"]() if _HOOKS.get("board_write") else write
    return fn("set", coll, doc_id, data, env=env)


def update(coll, doc_id, data, env=None, repo_root=None):
    fn = _HOOKS["board_write"]() if _HOOKS.get("board_write") else write
    return fn("update", coll, doc_id, data, env=env)


def batch(writes, url=None, token=None, cfg=None, repo_root=None):
    """Write multiple board documents in a single local HTTP batch call (BT3)."""
    for w in writes or []:
        coll = (w or {}).get("collection")
        if coll:
            why = check_write_scope(coll, cfg=cfg, repo_root=repo_root)
            if why:
                raise ValueError(why)
    req_fn = _HOOKS["board_request"]() if _HOOKS.get("board_request") else request
    burl = resolve_board_url(url, cfg=cfg, repo_root=repo_root)
    tok = resolve_board_token(token, repo_root=repo_root)
    return req_fn(burl, "db/batch", {"writes": list(writes or [])}, token=tok, method="POST")


def keep_newer(incoming, here):
    """CL51: merge two board copies; newer updated_at wins, missing fields preserved, status never lowered."""
    if not isinstance(here, dict) or not isinstance(incoming, dict):
        return incoming if incoming is not None else here
    a, b = here.get("updated_at"), incoming.get("updated_at")
    newer_here = isinstance(a, str) and (not isinstance(b, str) or a > b)
    first, other = (here, incoming) if newer_here else (incoming, here)
    out = dict(first)
    for k, v in other.items():
        if k not in out:
            out[k] = v
    rh, ro = state.status_rank(here.get("status")), state.status_rank(out.get("status"))
    if rh is not None and (ro is None or ro < rh):
        out["status"] = here["status"]
    if here.get("column") == "done" and out.get("column") != "done":
        out["column"] = "done"
    return out


def plan_artifact(calls, tag="plan", cfg=None, index=None, repo_root=None):
    """Validate scope on every write in `calls` (§ 3.4 rule 2) and record the plan under
    run_dir()/artifact/out/<tag>.json so guard.py (§ 3.4 rule 3b) can verify planned writes."""
    checked = []
    for c in calls or []:
        if not isinstance(c, dict):
            continue
        act = str(c.get("action") or c.get("op") or "")
        writes = (c.get("writes") if act == "batch" else [c]) or []
        if act in ("set", "update", "str_replace", "delete", "batch"):
            for w in writes:
                if not isinstance(w, dict):
                    continue
                op = str(w.get("op") or w.get("action") or act)
                if op in ("set", "update", "str_replace", "delete"):
                    why = check_write_scope(w.get("collection"), cfg=cfg, index=index, repo_root=repo_root)
                    if why:
                        raise ValueError(why)
        checked.append(c)
    out_dir = os.path.join(common.run_dir(repo_root), "artifact", "out")
    os.makedirs(out_dir, exist_ok=True)
    safe_tag = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(tag or "plan")).strip("-") or "plan"
    path = os.path.join(out_dir, safe_tag + ".json")
    common.write_doc(path, {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "calls": checked})
    return path


def cards_plan(out_dir=None, cfg=None, index=None, repo_root=None):
    """Print the exact scoped ArtifactData calls for the kit-cards agent (`kit.py cards --plan`),
    and record them via plan_artifact()."""
    sc = scope(cfg, index=index, repo_root=repo_root)
    if not sc["url"]:
        return 2, "cards --plan: FAILED no Artifact board configured in .kit/config.json"
    if not sc["ok"]:
        return 2, "cards --plan: " + sc["error"]
    pre = sc["prefix"]
    coll = pre + "posts"
    why = check_write_scope(coll, cfg=cfg, index=index, repo_root=repo_root)
    if why:
        return 2, "cards --plan: " + why
    d = out_dir or "$D"
    pdir = os.path.join(d, *pre.strip("/").split("/"), "posts") if pre else os.path.join(d, "posts")
    list_call = {"action": "list", "url": sc["url"], "collection": coll, "query": {"limit": 1000}, "out_dir": d}
    dash_call = {
        "action": "set", "url": sc["url"], "collection": coll, "doc_id": "_dashboard",
        "file_path": d + "/dash.json", "if_version": "<version from %s/_dashboard.json if present>" % pdir,
    }
    trains_call = {
        "action": "set", "url": sc["url"], "collection": coll, "doc_id": "_trains",
        "file_path": d + "/trains.json", "if_version": "<version from %s/_trains.json if present>" % pdir,
    }
    plan_artifact([list_call, dash_call, trains_call], tag="cards-plan", cfg=cfg, index=index, repo_root=repo_root)
    lines = [
        "Artifact: %s (repo=%s, prefix=%r)" % (sc["url"], sc["repo_id"], pre),
        "1. D=$(mktemp -d)" if not out_dir else ("1. D=%s" % out_dir),
        "2. ArtifactData list: %s" % json.dumps(list_call),
        "   (follow next_cursor if one comes back)",
        "3. Build cards: python3 -I .kit/kit_cards.py --board %s --prefix %r --write %s/dash.json --trains %s/trains.json"
        % (d, pre, d, d),
        "   (if it exits non-zero, stop and report its last line; write nothing)",
        "4. ArtifactData set _dashboard: %s" % json.dumps(dash_call),
        "5. ArtifactData set _trains: %s" % json.dumps(trains_call),
    ]
    return 0, "\n".join(lines)


# ---------------------------------------------------------------- CL91: plain ArtifactData calls, a light guard
# The owner, 2026-11-29/30: the sync layer (pull/load/reconcile/sync/pins/printed-call guard) is gone; a session
# reads what it needs and writes its own post with the plain ArtifactData calls. One rule is policed, here, read by
# the guard (guard.py) and the audit (usage.py); moved here from the hooks' kit_config.py in P2.6:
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
    """The MCP tool's own input when the call came as an MCP store tool (`normalize`, or the harness's own
    `mcp_call` wrapping), else None."""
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


def _batch_outcome(resp, text, ws=None):
    """CL90: (committed?, {"<collection>/<doc_id>": version}) from a batch reply. Structured: {"db_write": {"op":
    "batch", "committed": bool, "results": [{op, collection, doc_id, version}]}}; text: `- set "<coll>"/"<id>"
    (version N)` lines. committed is None when the reply says neither."""
    wr = resp.get("db_write") if isinstance(resp, dict) and isinstance(resp.get("db_write"), dict) else None
    vers = {}
    flat = resp if isinstance(resp, dict) and isinstance(resp.get("results"), list) else None
    if wr is None and flat is None:
        try:
            got = json.loads(str(text or "").strip())
            flat = got if isinstance(got, dict) and isinstance(got.get("results"), list) else None
        except ValueError:
            pass
    if wr is None and flat is not None and ws:        # B2j: the MCP tools' reply, {"results": [{"version": N}]} in order
        for w, x in zip(ws, flat["results"]):
            if isinstance(x, dict) and isinstance(x.get("version"), int) and w.get("op") != "delete":
                vers["%s/%s" % (w.get("collection"), w.get("doc_id"))] = x["version"]
        return (not flat.get("error")), vers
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


# CL91: the read `kit.py resume` prints (artifact.read_calls): one filtered query a collection, from its mark in seen.json
READ_COLLS = {"posts": "updated_at", "comments": "created_at"}
_READ_COLL = _re.compile(r"^(?:repos/[^/]+/)?(posts|comments)$")
# a query that matched nothing; the tool may say it as an error, and it is a read all the same
_EMPTY = _re.compile(r"\bno documents?\s+(?:matched|match|found)\b|\b0 documents?\b|\bno matching documents\b", _re.I)


# a get of a document that is not there; the tool may say it as an error
_ABSENT = _re.compile(r"\bno (?:such )?document\b|\bdocument (?:was )?not found\b|\bdoes not exist\b|\"found\":\s*false", _re.I)


def printed_read(seen, ti):
    """The collection ("posts" or "comments") when this call is the printed board read: a query of it whose `where`
    holds `<its field> > <since>` with since at or before the copy's read mark (an older since reads more, never less).
    '' for any other call."""
    if str(ti.get("action") or "") != "query":
        return ""
    mcp = mcp_input(ti)
    m = _READ_COLL.match(str(ti.get("collection") or (mcp or {}).get("collection") or ""))
    marks = seen.get("read_mark") if isinstance(seen.get("read_mark"), dict) else {}
    if not m or not marks.get(m.group(1)):
        return ""
    coll = m.group(1)
    q = mcp if mcp is not None else (ti.get("query") if isinstance(ti.get("query"), dict) else {})
    ws = [(w.get("field"), w.get("op"), w.get("value")) if isinstance(w, dict) else
          (tuple(w) if isinstance(w, (list, tuple)) and len(w) == 3 else (None, None, None)) for w in q.get("where") or []]
    # every clause the stamp's lower bound (another clause would read less than the printed read)
    ok = ws and all(f == READ_COLLS[coll] and op in (">", ">=") and isinstance(v, str) and v <= str(marks[coll])
                    for f, op, v in ws)
    return coll if ok else ""


def seen_record(base, ti, resp, error=False):
    """PostToolUse ArtifactData: what the reply said, so the kit never asks the model to copy a number: each saved
    document's version (`get`/`list`/`query` with `out_dir`), each write's new version, and whether a batch went in.
    {"versions": {"<collection>/<doc_id>": N}, "batches": {"<first file_path>": {"ok": bool, "text": ...}}}."""
    text = _resp_text(resp)
    d = seen_read(base)
    act = str(ti.get("action") or "")
    empty = act == "query" and bool(_EMPTY.search(text))
    rcoll = printed_read(d, ti) if not error or empty else ""
    if rcoll:
        # CL91: the board read `kit.py resume` printed was made, and an empty answer ("No documents matched") is a read
        # too: no file comes of it, so only this reply can say the copy is current. The copy counts as read once each
        # printed collection was read after the read was printed; any other read (one post's get) is no read of the board
        now = _time.time()
        got = d.setdefault("read_got", {})
        got[rcoll] = now
        asked = float(d.get("read_asked") or 0)
        if all(float(got.get(c) or 0) >= asked for c in READ_COLLS):
            d["read_at"] = now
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
            try:                                      # B2j: an MCP get saved to a file names its version in its summary
                summ = json.loads(text.strip().splitlines()[0]) if text.strip() else {}
            except ValueError:
                summ = {}
            if isinstance(summ, dict) and summ.get("exists") and isinstance(summ.get("version"), int):
                docs = [(str(ti["doc_id"]), summ["version"])]
                d["versions"]["%s/%s" % (coll, ti["doc_id"])] = {"version": summ["version"], "at": _time.time()}
        if act == "get" and (not error or _ABSENT.search(text)) and not saved and not docs and ti.get("doc_id"):
            # CL91: "No document": the next write of it is a create (`artifact post` reads before a blind write); the
            # tool may say it as an error, and it is an answer all the same (else `artifact post` asks for it forever)
            d.setdefault("absent", {})["%s/%s" % (ti.get("collection"), ti.get("doc_id"))] = _time.time()
    elif act == "batch":
        ws = call_writes(ti)
        key = _real(ws[0].get("file_path")) if ws and ws[0].get("file_path") else "inline"
        # a structured reply only comes back when the batch went in (a refusal is a tool error); its text holds post
        # ids such as "cl81-a-part-is-refused-only-...", so the refusal pattern reads only a plain-text reply
        committed, vers = _batch_outcome(resp, text, ws)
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
            # n counts toward "refused twice"); the kit never puts a comment in a batch (each is its own create)
            for w in ws:
                coll, did = str(w.get("collection") or ""), str(w.get("doc_id") or "")
                if did and coll.endswith("posts") and w.get("op") in ("set", "update"):
                    prev = d["refused"].get("%s/%s" % (coll, did)) or {}
                    d["refused"]["%s/%s" % (coll, did)] = {"at": _time.time(), "current": None, "text": text[:500],
                                                          "n": int(prev.get("n") or 0) + 1}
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
