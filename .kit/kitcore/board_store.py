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


def artifact_url(cfg=None, repo_root=None):
    a = attached_board(cfg, repo_root=repo_root)
    return a["url"] if a else ""


def local_board_url(cfg=None, repo_root=None):
    """The local board server (the copy scripts use), even when config's board_url is an Artifact."""
    c = common.config(repo_root) if cfg is None else (cfg or {})
    u = os.environ.get("KIT_BOARD_URL") or str(c.get("board_url") or "")
    if u and "claude.ai/" not in u:
        return u.rstrip("/")
    port = int(os.environ.get("KIT_BOARD_PORT") or (c.get("kit") or {}).get("board_port") or 8765)
    return "http://127.0.0.1:%d" % port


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
    with urllib.request.urlopen(req, timeout=15) as res:
        return json.load(res)


def write(cmd, coll, doc_id, data, env=None, repo_root=None):
    """Write to the local board via .kit/board_cli.py."""
    r = repo_root or common.root()
    cli = os.path.join(r, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return False
    try:
        res = subprocess.run(
            [sys.executable, "-I", cli, cmd, coll, doc_id, "--data", json.dumps(data, ensure_ascii=False)],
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
