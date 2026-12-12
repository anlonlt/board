"""kitcore.mcp_entry: write the kit's MCP server entry into a project config, in the format a client reads (CM1).

Keyed on the format (platform.CLIENTS names it per client), never on a client's name. Other servers and keys are
kept; a file the writer cannot read safely (comments in JSON, a TOML it cannot place) is refused, never rewritten.
"""
import json
import os
import re

from kitcore import platform

NAME = "board-kit"
COMMAND = "python3"
ARGS = ["-I", ".kit/mcp_stdio.py", "--root", "."]     # worktree-safe: relative to the project (CL44)


def _json_entry(fmt):
    if fmt == "json-copilot-cli":
        return "mcpServers", {"type": "local", "command": COMMAND, "args": list(ARGS), "tools": ["*"]}
    if fmt == "json-vscode-servers":
        return "servers", {"type": "stdio", "command": COMMAND, "args": list(ARGS)}
    if fmt == "json-opencode":
        return "mcp", {"type": "local", "command": [COMMAND] + ARGS}
    if fmt == "json-zed":
        return "context_servers", {"command": COMMAND, "args": list(ARGS), "env": {}}
    if fmt == "json-amp":
        return "amp.mcpServers", {"command": COMMAND, "args": list(ARGS)}
    return "mcpServers", {"command": COMMAND, "args": list(ARGS)}


def _toml_block(fmt):
    args = "[%s]" % ", ".join(json.dumps(a) for a in ARGS)
    if fmt == "toml-vibe":
        return '[[mcp_servers]]\nname = "%s"\ntransport = "stdio"\ncommand = "%s"\nargs = %s\n' % (NAME, COMMAND, args)
    return '[mcp_servers.%s]\ncommand = "%s"\nargs = %s\n' % (NAME, COMMAND, args)


def _toml_merge(text, fmt):
    """The text with the kit's block in place of an earlier one, else appended. None: it is there more than once."""
    block = _toml_block(fmt)
    if fmt == "toml-vibe":
        mine = [m.start() for m in re.finditer(r'(?m)^\[\[mcp_servers\]\]\s*\nname\s*=\s*"%s"' % re.escape(NAME), text)]
    else:
        mine = [m.start() for m in re.finditer(r'(?m)^\[mcp_servers\.(?:"%s"|%s)\]\s*$' % (re.escape(NAME), re.escape(NAME)), text)]
    if len(mine) > 1:
        return None
    if not mine:
        sep = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
        return text + sep + block
    i = mine[0]
    j = text.find("\n", i) + 1 or len(text)          # after the block's own header line ([[...]] starts with two [)
    nxt = re.search(r"(?m)^\[", text[j:])
    if not nxt:
        return text[:i] + block
    return text[:i] + block + "\n" + text[j + nxt.start():]


def _yaml_continue():
    return ("name: Board Kit\nversion: 1.0.0\nschema: v1\nmcpServers:\n  - name: %s\n    command: \"%s\"\n    args:\n%s"
            % (NAME, COMMAND, "".join('      - "%s"\n' % a for a in ARGS)))


def render(fmt, text):
    """The file's new text with the kit's entry, from its current text ('' when absent). ValueError: the current text
    cannot be merged safely."""
    if fmt.startswith("json-"):
        try:
            s = json.loads(text) if text.strip() else {}
        except ValueError:
            raise ValueError("is not plain JSON (comments or a syntax error): add the entry by hand")
        if not isinstance(s, dict):
            raise ValueError("has no object at its top level")
        key, entry = _json_entry(fmt)
        servers = s.setdefault(key, {})
        if not isinstance(servers, dict):
            raise ValueError("has a %r that is not an object" % key)
        servers[NAME] = entry
        return json.dumps(s, indent=2, ensure_ascii=False) + "\n"
    if fmt.startswith("toml-"):
        out = _toml_merge(text, fmt)
        if out is None:
            raise ValueError("holds the kit's server more than once: fix it by hand")
        return out
    if fmt == "yaml-continue":
        return _yaml_continue()          # a file of its own: the client's config.yaml is never touched
    raise ValueError("is in %s, a format the kit does not write" % fmt)


def write_clients(target, clients, dry, log):
    """Write the kit's entry for each detected client ([(id, why)]) into the project. Each client is logged: written,
    its runtime's own way, or not written with why (R8); an entry already in place is silent. Returns the files written."""
    written = []
    for cid, why in clients:
        name, _rt, user, rel, fmt, _m, _h = platform.CLIENTS[cid]
        if platform.CLIENT_RULES["mcp_entry"][cid] == "none":
            log.append("%s (%s): the kit's own runtime there (its hooks and commands), no MCP entry" % (name, why))
            continue
        if not rel:
            log.append("%s (%s): NOT written: %s" % (name, why, "a manual HTTPS connector in the app's settings"
                       if fmt == "remote-mcp" else "it reads only a user-scoped file (%s); the kit writes the project only" % user))
            continue
        p = os.path.join(target, rel)
        cur = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
        try:
            new = render(fmt, cur)
        except ValueError as e:
            log.append("%s (%s): NOT written: %s %s" % (name, why, rel, e))
            continue
        if new == cur:
            continue
        log.append("%s: board-kit MCP server merged in (%s, %s; other servers kept)" % (rel, name, why))
        written.append(rel)
        if not dry:
            os.makedirs(os.path.dirname(p) or target, exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(new)
    return written
