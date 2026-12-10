#!/usr/bin/env python3
"""Make the kit's board page (agy-local) behave in a claude.ai Artifact as it does on the local board server.

    python3 -I build_artifact_page.py --kit /tmp/board-kit --page .kit/board.html \
        --board-url https://claude.ai/artifact/<id> --project "<name>" [--mcp-readers sharepoint,gmail]

The local server injects SHIM_JS (kit/board/board_server.py) into the page: a window.claude emulation over its HTTP
API, then the UI layer (Repo Docs reader, windows, viewer, deliverables, collaborators, git diff, column switcher...).
In an Artifact the real window.claude exists, so this script injects only the UI layer, wrapped with
artifact_adapter.js (its api() answers from the Artifact's db, assets, comments and user), then artifact_ui.js
(Link for AI, repository pictures, pluggable MCP Link Reader). artifact_repos.js goes first: the attached repos'
boards (install.py --attach, mirrored with `kit_artifact_sync.py boards`) behind a header switcher and "All boards". It rewrites the page in place and is idempotent.
Run it after every install.py, before publishing; check the result with test_artifact_page.js.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MARK = "<!-- kit:artifact-adapter -->"
UI_START = "/* UX enhancements"

# Adapter id -> (MCP server name, read-only tools) for Artifact publish capabilities.mcp. The names are the owner's
# connectors' own (A1, 2026-12-10: Gmail get_thread/get_message, Drive read_file_content); the page still picks each
# reader's tool from listTools() at view time, so a renamed tool degrades to "not declared", never to a wrong call.
MCP_READER_SPECS = {
    "sharepoint": ("Microsoft 365", ["sharepoint_search", "read_resource"]),
    "outlook": ("Microsoft 365", ["outlook_email_search", "read_resource"]),
    "gmail": ("Gmail", ["get_thread", "get_message"]),
    "gdrive": ("Google Drive", ["read_file_content"]),
    "notion": ("Notion", ["notion-fetch"]),
    "linear": ("Linear", ["get_issue"]),
}
# A1d: the page starts the orchestrator by firing its scheduled task. `send_message` is never declared: the platform
# refuses it to every page (`blocked_by_policy`, A1 probe), so declaring it only adds a dead consent line.
TRIGGER_SERVER = ("Claude Code Remote", ["list_triggers", "fire_trigger"])
NEVER_DECLARED = ("send_message", "create_session")
# A1a: the owner's signals (Likes, taps, his comments) live where only the page writes: the store refuses any Claude
# session's write there (`store_read_only`), the owner's account included.
OWNER_PATH = "owner"                                # the primary board's; an attached board's: repos/<id>/owner
# A1, measured on 2026-12-10: the contract the page is written against.
CONTRACT = "0.2.109"


def mcp_capabilities(reader_ids, trigger=False):
    """Build the deduplicated Artifact publish capabilities.mcp object for the given reader adapter ids (and, with
    `trigger`, the orchestrator's start button's two tools)."""
    by_server = {}
    order = []
    specs = [MCP_READER_SPECS.get(str(rid).strip().lower()) for rid in (reader_ids or [])]
    for spec in [s for s in specs if s] + ([TRIGGER_SERVER] if trigger else []):
        srv, tools = spec
        if srv not in by_server:
            by_server[srv] = []
            order.append(srv)
        for t in tools:
            if t not in by_server[srv] and t not in NEVER_DECLARED:
                by_server[srv].append(t)
    return {"servers": [{"server": s, "tools": by_server[s]} for s in order]}


def owner_paths(boards):
    """The pageOnly paths of the owner's signals: the primary board's, then one per attached board (its id)."""
    return [OWNER_PATH] + ["repos/%s/%s" % (b, OWNER_PATH) for b in (boards or [])]


def board_capabilities(reader_ids=None, boards=None, trigger=True):
    """The board page's whole publish declaration (a full set: what it leaves out is revoked): the store with the
    owner's signals pageOnly (A1a), assets for the drop box (A1b), the readers' connectors and the start button's
    trigger tools, never `send_message` (A1c, A1d). Publish it with `contract` = CONTRACT."""
    caps = {"db": {"pageOnly": owner_paths(boards)}, "assets": {}, "comments": {}, "downloads": True, "user": {}}
    mcp = mcp_capabilities(reader_ids, trigger=trigger)
    if mcp["servers"]:
        caps["mcp"] = mcp
    return caps


def declaration_problems(caps, boards=None):
    """Why a publish or redeclare of the board's capabilities must be refused: it drops an owner pageOnly path (A1a),
    or declares a tool the platform never grants a page. [] when it may go."""
    if caps is None:                                   # omitted: the stored declaration carries forward unchanged
        return []
    if not isinstance(caps, dict):
        return ["capabilities is not an object"]
    out = []
    db = caps.get("db")
    kept = set((db or {}).get("pageOnly") or []) if isinstance(db, dict) else set()
    for p in owner_paths(boards):
        if p not in kept:
            out.append("it drops pageOnly %s: the owner's signals would become writable by any session (A1a)" % p)
    for srv in ((caps.get("mcp") or {}).get("servers") or []):
        for t in (srv or {}).get("tools") or []:
            if t in NEVER_DECLARED:
                out.append("it declares %s/%s, which the platform refuses to every page (blocked_by_policy)"
                           % (srv.get("server"), t))
    return out


def shim_ui(kit):
    shim_p = os.path.join(kit, "kit", "board", "shim.js")
    if os.path.isfile(shim_p):
        shim = open(shim_p, encoding="utf-8").read()
    else:
        src = open(os.path.join(kit, "kit", "board", "board_server.py"), encoding="utf-8").read()
        i = src.index('SHIM_JS = r"""') + len('SHIM_JS = r"""')
        shim = src[i:src.index('"""', i)]
    k = shim.index(UI_START)
    ui = shim[k:].rstrip()
    if not ui.endswith("})();"):
        raise SystemExit("SHIM_JS no longer ends with '})();': the cut point moved, update build_artifact_page.py")
    return ui[:-len("})();")].rstrip()


def build(page, kit, board_url, project, mcp_readers=None, talk=""):
    if MARK in page:                                   # rebuild from a fresh install.py page, never stack twice
        page = re.sub(re.escape(MARK) + r".*?" + re.escape(MARK + "end") + r"\n?", "", page, flags=re.S)
    adapter = open(os.path.join(HERE, "artifact_adapter.js"), encoding="utf-8").read()
    ui_fix = open(os.path.join(HERE, "artifact_ui.js"), encoding="utf-8").read()
    repos_js = open(os.path.join(HERE, "artifact_repos.js"), encoding="utf-8").read()
    ui = shim_ui(kit)
    slug = re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-") or "board"
    mcp_js = ("window.__KIT_MCP_READERS__=%s;" % json.dumps(list(mcp_readers))) if mcp_readers is not None else ""
    talk_js = ("window.__KIT_TALK__=%s;" % json.dumps(str(talk))) if talk else ""
    head = ("<script>window.__KIT_BOARD_URL__=%s;window.__KIT_PROJECT__=%s;%s%s</script>\n"
            % (json.dumps(board_url), json.dumps(project), talk_js, mcp_js))
    block = (MARK + "\n" + head + "<script>\n" + repos_js + "\n</script>\n<script>\n(function () {\n" + adapter + "\n" + ui + "\n})();\n</script>\n"
             + MARK + "end\n")
    pos = page.find("<script>")
    if pos < 0:
        raise SystemExit("no <script> in the page")
    page = page[:pos] + block + page[pos:]
    page = page.rstrip("\n") + "\n" + MARK + "\n<script>\n" + ui_fix + "\n</script>\n" + MARK + "end\n"
    # file names hard-coded to the kit author's project in the template
    page = page.replace('"harmonize-orchestrator-"', json.dumps(slug + "-orchestrator-"))
    return page.replace('"harmonize-board-"', json.dumps(slug + "-board-")).replace('"harmonize-"', json.dumps(slug + "-"))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", required=True, help="a checkout of anlonlt/board (branch agy-local)")
    ap.add_argument("--page", default=".kit/board.html")
    ap.add_argument("--board-url", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--mcp-readers", default=None, help="Comma-separated MCP reader adapters (e.g. sharepoint,gmail,gdrive; 'none' to disable)")
    ap.add_argument("--talk", default="", help="Board language (e.g. en, fr) for in-page toast/dialog text")
    a = ap.parse_args(argv)
    readers = None
    if a.mcp_readers is not None:
        raw = a.mcp_readers.strip().lower()
        readers = [] if raw in ("", "none", "off") else [x.strip() for x in raw.split(",") if x.strip()]
    page = open(a.page, encoding="utf-8").read()
    out = build(page, a.kit, a.board_url, a.project, mcp_readers=readers, talk=a.talk)
    open(a.page, "w", encoding="utf-8").write(out)
    print("artifact page: %s (%d KB), adapter + %d lines of the server UI layer + artifact_ui"
          % (a.page, len(out.encode("utf-8")) // 1024, shim_ui(a.kit).count("\n")))
    print("publish with contract %s, capabilities = %s" % (CONTRACT, json.dumps(board_capabilities(readers or []))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
