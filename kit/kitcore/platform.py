"""kitcore.platform: the platform matrix: a behaviour that differs by runtime is one row of ROW_FROM_CAPS here (from a capability), never an if in its caller; capabilities-first detection (D1 / P1.2).

A platform is a named row of capability values. Code asks `has("board_io", "artifact_mcp")`
or `caps()`, never `platform == "web"`. Environment sniffing lives ONLY here.
"""
import os
import re
import socket

from kitcore import common

# Canonical platforms (P1.2 / § 3.3) + backwards-compatible rows.
PLATFORMS = ("web", "cli", "agy", "cloud", "arena", "generic", "agy_web", "gemini_tasks")
_PLATFORM_ALIASES = {
    "claude": "cli",
    "claude-cli": "cli",
    "claude-web": "web",
    "lmarena": "arena",
    "antigravity-web": "agy_web",          # P3.4e: Antigravity on the web is its own profile again (R1, § 3.3)
    "agy-web": "agy_web",
    "gemini-tasks": "gemini_tasks",
    "cloud_vm": "cloud",
    "default": "generic",
}

# Documented capability schema (§ 3.3 + PL1 axes).
CAPABILITIES = {
    "host": ("local", "cloud_vm", "hosted_chat"),
    "board_io": ("local_http", "artifact_mcp", "git_mirror", "paste_only", "http_invite"),   # http_invite: the share's submit (R1)
    "repo_access": ("all_local", "attached_git", "read_only_git", "none"),                    # read_only_git: clones, cannot push
    "hooks": (True, False),
    "leader": ("local", "subordinate", "worker_only", "none"),
    "cards_builder": ("server", "agent"),
    "notify_from": ("server", "hook"),
    "shallow_clone": (True, False),
    # P3.4c: each value names a mechanism any platform can share, never a vendor or a platform
    "spawn": ("remote_session", "local_process", "subagent", "none"),       # an independent session that outlives the turn
    "delegate": ("named_agent", "subagent", "none"),                         # an in-turn helper that returns a result
    "child_list": ("session_api", "local_registry", "subagent_list", "none"),  # which started sessions still run
    "task_store": ("runtime_todo", "runtime_steps", "kit_cli"),             # where a session keeps its checklist
    "message": ("session_api", "local_agents", "conversation", "none"),     # how one session reaches another
    "owner_terminal": (True, False),                                         # the owner can type into it at the computer
    "hook_format": ("claude_settings", "agy_hooks", "none"),                 # P3.4d: the hook mechanism the runtime reads
    # P3.4e, R1's axis: a browser the session drives without the owner (headless) or the owner's own, signed in
    "browser": ("none", "headless", "user_chrome"),
    # D13 (2026-12-10): how a session starts a cloud session beside the local ones: the session API's create_session,
    # or a CLI whose cloud start needs a terminal (run under a pseudo-terminal, its session id read from what it prints)
    "cloud_start": ("session_api", "cli_pty", "none"),
    # CM1: the file format in which the runtime reads the kit's MCP server (agent-hub's CLIENTS.md names), or none where
    # the kit reaches the runtime another way (Claude Code: its hooks and commands)
    "mcp_format": ("none", "json-mcpServers", "json-copilot-cli", "toml-codex", "toml-vibe", "json-vscode-servers",
                   "json-opencode", "json-zed", "json-amp", "yaml-goose", "yaml-continue", "yaml-hermes", "remote-mcp"),
}

CAPABILITY_AXES = ("host", "board_io", "repo_access", "hooks", "leader")

PLATFORM_PROFILES = {
    "web": {
        "host": "cloud_vm", "board_io": "artifact_mcp", "repo_access": "attached_git",
        "hooks": True, "leader": "subordinate",
        "cards_builder": "agent", "notify_from": "hook", "shallow_clone": True,
        "spawn": "remote_session", "delegate": "named_agent", "child_list": "session_api", "task_store": "runtime_todo", "message": "session_api", "owner_terminal": False, "hook_format": "claude_settings", "browser": "headless", "cloud_start": "session_api", "mcp_format": "none",
    },
    "cli": {
        "host": "local", "board_io": "local_http", "repo_access": "all_local",
        "hooks": True, "leader": "local",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
        "spawn": "local_process", "delegate": "named_agent", "child_list": "local_registry", "task_store": "runtime_todo", "message": "local_agents", "owner_terminal": True, "hook_format": "claude_settings", "browser": "headless", "cloud_start": "cli_pty", "mcp_format": "none",
    },
    "agy": {
        "host": "local", "board_io": "local_http", "repo_access": "all_local",
        "hooks": True, "leader": "local",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
        "spawn": "subagent", "delegate": "subagent", "child_list": "subagent_list", "task_store": "runtime_steps", "message": "conversation", "owner_terminal": True, "hook_format": "agy_hooks", "browser": "headless", "cloud_start": "none", "mcp_format": "json-mcpServers",
    },
    "cloud": {
        "host": "cloud_vm", "board_io": "git_mirror", "repo_access": "attached_git",
        "hooks": False, "leader": "worker_only",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": True,
        "spawn": "none", "delegate": "none", "child_list": "none", "task_store": "kit_cli", "message": "none", "owner_terminal": False, "hook_format": "none", "browser": "none", "cloud_start": "none", "mcp_format": "none",
    },
    "arena": {
        "host": "hosted_chat", "board_io": "paste_only", "repo_access": "none",
        "hooks": False, "leader": "none",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
        "spawn": "none", "delegate": "none", "child_list": "none", "task_store": "kit_cli", "message": "none", "owner_terminal": False, "hook_format": "none", "browser": "none", "cloud_start": "none", "mcp_format": "none",
    },
    "generic": {
        "host": "local", "board_io": "local_http", "repo_access": "all_local",
        "hooks": False, "leader": "none",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
        "spawn": "none", "delegate": "none", "child_list": "none", "task_store": "kit_cli", "message": "none", "owner_terminal": False, "hook_format": "none", "browser": "none", "cloud_start": "none", "mcp_format": "none",
    },
    # P3.4e: Antigravity on the web (its cloud devbox). host, board_io, repo_access, hooks and leader are R1's, seen by
    # an Antigravity web session (2026-12-02, 33bba337d). The rest keep `cloud`'s values, today's behaviour there, until
    # a real run measures them (§ 3.3 guessed `invoke_subagent`): tiers 1 and 2 report any difference, never replace.
    "agy_web": {
        "host": "cloud_vm", "board_io": "git_mirror", "repo_access": "attached_git",
        "hooks": False, "leader": "worker_only",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": True,
        "spawn": "none", "delegate": "none", "child_list": "none", "task_store": "kit_cli", "message": "none", "owner_terminal": False, "hook_format": "none", "browser": "headless", "cloud_start": "none", "mcp_format": "none",
    },
    # P3.4e: Gemini Tasks, from R2's live measurement (2026-11-27, comments ext-gemini-tas-*): a cloud VM, network off by
    # default; with it on, a public clone, `resume` and a board write over the share's HTTP submit work; lifecycle hooks
    # do not exist; `git push` has no credentials; background subagents run in parallel on one VM, sharing /tmp; an
    # autonomous browser agent. No reliable environment marker was found: detect() never guesses it, KIT_PLATFORM names it.
    "gemini_tasks": {
        "host": "cloud_vm", "board_io": "http_invite", "repo_access": "read_only_git",
        "hooks": False, "leader": "worker_only",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": True,
        "spawn": "subagent", "delegate": "subagent", "child_list": "none", "task_store": "kit_cli", "message": "none", "owner_terminal": False, "hook_format": "none", "browser": "headless", "cloud_start": "none", "mcp_format": "none",
    },
}

# P3.4e: a runtime's label on a host its own profile does not have: agy's markers on a cloud VM are Antigravity web
# A1e (an extension of D1's matrix, the owner's word): the tool behind each kit verb, per hook runtime ("web", "cli":
# Claude Code; "agy"), as a matcher (alternatives). hook.py's TABLE takes its matchers from here, so a store tool that
# appears in a new form is one line here, never a hunt through the hooks. The store's forms themselves (their input
# and reply shapes) are board_store.STORE_FORMS. None: the runtime has no tool for that verb.
_CLAUDE_TOOLS = {
    "board": "ArtifactData|mcp__claude-artifacts__db_.*",                             # read and write the board's store
    "declare": "Artifact|mcp__claude-artifacts__declare_capabilities|mcp__claude-artifacts__publish.*",  # a page's capabilities
    "send": "mcp__claude-code-remote__send_message|SendMessage",                      # reach another session
    "create_session": "mcp__claude-code-remote__create_session",                      # start one
    "ask": "AskUserQuestion",                                                         # the question tool
    "tasks": "TaskCreate|TaskUpdate",                                                 # the checklist
    "scheduled": "mcp__claude-code-remote__(?:create|update|fire)_trigger|ScheduleWakeup|CronCreate",  # timers
}
TOOLS = {
    "web": dict(_CLAUDE_TOOLS),
    "cli": dict(_CLAUDE_TOOLS, create_session=None),
    "agy": {"board": None, "declare": None, "send": "send_message", "create_session": "invoke_subagent", "ask": None,
            "tasks": "update_steps", "scheduled": None},
}


def tool_pattern(verb, runtime):
    """The matcher of the tools behind one kit verb on one hook runtime, or None when it has none (A1e)."""
    return (TOOLS.get(runtime) or {}).get(verb)


_HOST_VARIANTS = {("agy", "cloud_vm"): "agy_web"}


def _cap_row(fn):
    """One PLATFORM_RULES row computed from each platform's capability profile (never from its name)."""
    return {pl: fn(PLATFORM_PROFILES[pl]) for pl in PLATFORMS}


def _real_project_mode(c):
    if c["repo_access"] == "all_local" and c["leader"] == "local":
        return "part"
    if c["host"] == "cloud_vm":
        return "orchestrator"
    return "computer"


_OWNER_PAGE = "read, look at pictures and documents, play audio, Like, tap an answer, comment under a post"
_OWNER_ASK = "A question for him is a question post with its options, a default and a deadline: one tap answers it and reaches you."

_TEMPLATE_ORDER = {      # which template folder a session reads first follows from how it starts its parts
    "remote_session": ("claude-web/", "claude-cli/", ""),
    "local_process": ("claude-cli/", "", "claude-web/"),
}


def _templates(c, name):
    return tuple(d + name for d in _TEMPLATE_ORDER.get(c["spawn"], ("", "claude-cli/", "claude-web/")))


def _orchestrator_guide(c):
    if c["spawn"] == "remote_session":
        return ("claude-web/orchestrator.md", "claude-cli/takeover.md", "orchestrator.md")
    if c["spawn"] == "local_process":
        return ("claude-cli/orchestrator.md", "orchestrator.md")
    return ("orchestrator.md",)


def _consultant_template(c):
    if c["spawn"] in ("remote_session", "local_process"):
        return ("claude-cli/consultant.md", "consultant.md")
    return ("consultant.md", "claude-cli/consultant.md")


def _owner_surface(c):
    """What the owner can and cannot do from where he is: from the host, the board, how parts start and his terminal."""
    if c["host"] == "hosted_chat":
        return (["type in this chat while a turn runs; use the embedded board"], [], "")
    if c["host"] == "cloud_vm":
        cannot = ("run a command, open a file of this container, attach a repository or approve a tool for you"
                  if c["board_io"] == "artifact_mcp" else
                  "run a command, open a file of this cloud machine, attach a repository or answer in this session's chat")
        return (["on the board page, usually from his phone: " + _OWNER_PAGE], [cannot], _OWNER_ASK)
    if c["spawn"] == "none" or not c["owner_terminal"]:
        return (["use the board page"], [], "")
    child, term = (("subagent", "the agy terminal") if c["spawn"] == "subagent" else ("part", "the orchestrator's terminal"))
    return (["on the board page (this computer, or his phone over his private network): " + _OWNER_PAGE,
             "type in %s, only when he is at the computer" % term],
            ["see a path under /tmp or in a %s's worktree, or answer in a %s's chat" % (child, child)],
            _OWNER_ASK)


# P3.4c: every behaviour row is a function of a profile's capability values, never of the platform's name
ROW_FROM_CAPS = {
    "artifact_steps": lambda c: c["board_io"] == "artifact_mcp",
    "leader_role": lambda c: c["leader"],
    "stale_gate": lambda c: c["board_io"] == "artifact_mcp",
    "device_cap_gate": lambda c: c["host"] == "local" and c["leader"] == "local",
    "real_project_run": _real_project_mode,
    "cards": lambda c: c["cards_builder"],
    "launcher": lambda c: {"remote_session": "create_session", "local_process": "claude_bg",
                           "subagent": "invoke_subagent", "none": "self"}[c["spawn"]],
    "cloud_start": lambda c: c.get("cloud_start", "none"),
    "reply_format": lambda c: {"session_api": "claude_remote", "local_agents": "claude_cli", "conversation": "agy",
                               "none": "none"}[c["message"]],
    "task_list": lambda c: {"runtime_todo": "claude_tasks", "runtime_steps": "agy_step", "kit_cli": "step_cli"}[c["task_store"]],
    # P3.4d: `claude agents` lists this machine's sessions only; a session API's parts are seen through CL64's record of
    # list_sessions and the posts' heartbeats (`session_record`), which every caller reads when no local list is asked
    "alive_check": lambda c: {"session_api": "session_record", "local_registry": "claude_agents",
                              "subagent_list": "subagents", "none": "none"}[c["child_list"]],
    "part_template": lambda c: _templates(c, "part.md"),
    "orchestrator_guide": _orchestrator_guide,
    "consultant_template": _consultant_template,
    "checkout_refetch": lambda c: c["host"] != "cloud_vm",
    # CA1: how `kit.py attach` gets a repo it cannot clone: the session API's add_repo where the runtime has it, else
    # the clone's own error (a computer's git credentials), never a call that does not exist there
    "attach_way": lambda c: "add_repo" if c.get("cloud_start") == "session_api" else "clone",
    # TR1: the test trace store (kitcore.suite_store) lives as long as the clone: kept on a computer, fresh each session
    # on a cloud VM or a hosted chat, where the runner first takes the traces land wrote on the kit-traces branch
    "trace_store": lambda c: "kept" if c["host"] == "local" else "fresh",
    "owner_surface": _owner_surface,
    # A1f (2026-12-10): who starts whom, from how the owner's comments arrive and how sessions start. The comment wake
    # of an Artifact board goes to a session that holds it: there the clerk holds it and starts an orchestrator when none
    # ran recently (kit/templates/clerk.md, ORCH_IDLE). Where the orchestrator runs in the owner's terminal and starts
    # local sessions or subagents, it starts its clerk (`claude --bg`, `invoke_subagent`). Elsewhere there is no clerk.
    "clerk_start": lambda c: ("clerk_starts_orchestrator" if c["board_io"] == "artifact_mcp" and c["spawn"] == "remote_session"
                              else "orchestrator_starts_clerk" if c["spawn"] in ("local_process", "subagent") and c["owner_terminal"]
                              else "none"),
    # P3.4d: which of hook.py's hook tables a session installs (its ids, not platform names): the mechanism, and for
    # Claude's settings whether the session tools exist (the web table also guards the session API's tools)
    # BG1 / P3.1g: the orchestrator's land, done and test runs go to the background where the runtime reads Claude's
    # settings (its Bash tool has run_in_background and the guard refuses the foreground); elsewhere no runtime gives a
    # background call with a notification
    # FL1: where another step's file lease refuses a write: stage_gate.py's PreToolUse row of hook.py's TABLE, on a
    # runtime whose hooks are Claude's settings; agy runs the same row (edit_file, write_file, run_command) but no agy
    # session has shown it refusing yet: owed (R30)
    "file_lease": lambda c: {"claude_settings": "pretooluse_guard", "agy_hooks": "owed"}.get(c["hook_format"], "none"),
    "long_calls": lambda c: "background" if c["hook_format"] == "claude_settings" else "foreground",
    "hook_runtime": lambda c: {"agy_hooks": "agy", "none": None}.get(
        c["hook_format"], "web" if c["message"] == "session_api" else "cli"),
    # O7 (Appendix F's C291, under ledger D5: "the web is for when this computer is busy, never for a run that is too
    # long"): where a test run goes when this computer's device gate refuses it: a cloud session where this session
    # can start one, else it waits for room here; never sent away for its length
    "test_overflow": lambda c: "web" if c["host"] == "local" and c.get("cloud_start", "none") != "none" else "wait",
    # O7 (Appendix F's C200, r3): the runners a step can be started on from here, in the order suggest_runner tries
    "runner_options": lambda c: tuple(x for x, ok in (("computer", c["host"] == "local" and c["spawn"] != "none"),
                                                      ("web", c.get("cloud_start", "none") != "none"),
                                                      ("self", True)) if ok),
    # CM1: the format of the kit's MCP entry install writes for this runtime (where its config is: CLIENTS below)
    "mcp_entry": lambda c: c.get("mcp_format", "none"),
    # CM1 piece 2: who `@parent` names. Where sessions start through the session API it is the session that created
    # this one, which a hand-over leaves behind: a Done goes to the step's owner by its id, never to @parent
    "parent_address": lambda c: "creator" if c["spawn"] == "remote_session" else "none",
}

# O7: what a step may say it needs, as a test on a capability profile (never a platform's name)
NEEDS = {
    "git": lambda c: c["repo_access"] != "none",
    "push": lambda c: c["repo_access"] in ("all_local", "attached_git"),
    "local_board": lambda c: c["board_io"] == "local_http",
    "local_files": lambda c: c["host"] == "local",
    "browser": lambda c: c["browser"] != "none",
    "user_browser": lambda c: c["browser"] == "user_chrome",
    "hooks": lambda c: bool(c["hooks"]),
    "private": lambda c: c["host"] != "hosted_chat",          # sensitive work never goes where the chat is shared
}


def suggest_runner(needs=(), busy=False, platforms=None):
    """O7 (r3): the platforms a step could run on, best first: those whose profile meets every need (an unknown need
    meets none, so nothing is suggested blind); when this computer is busy (its device gate refuses), a cloud host
    comes before a local one (ledger D5: the web is for a busy computer). [(platform, why)]."""
    bad = [n for n in needs if n not in NEEDS]
    if bad:
        return []
    fit = [pl for pl in (platforms or PLATFORMS) if all(NEEDS[n](PLATFORM_PROFILES[pl]) for n in needs)]
    order = (lambda pl: (PLATFORM_PROFILES[pl]["host"] == "local", PLATFORMS.index(pl))) if busy else \
            (lambda pl: (PLATFORM_PROFILES[pl]["host"] != "local", PLATFORMS.index(pl)))
    return [(pl, "meets %s%s" % (", ".join(needs) or "no stated need", "; this computer is busy" if busy and
             PLATFORM_PROFILES[pl]["host"] != "local" else "")) for pl in sorted(fit, key=order)]

# Labels, not capabilities: the platform's name used as an identifier, never in a condition.
_WELCOME_LABEL = {"web": "claude", "cli": "claude-cli"}
LABEL_ROWS = {
    "welcome_runtime": lambda pl, c: _WELCOME_LABEL.get(pl, pl),     # the welcome comment's id, `--runtime` choices
}

PLATFORM_RULES = dict({name: _cap_row(fn) for name, fn in ROW_FROM_CAPS.items()},
                      **{name: {pl: fn(pl, PLATFORM_PROFILES[pl]) for pl in PLATFORMS} for name, fn in LABEL_ROWS.items()})


# CM1 (the owner, 2026-12-12: "Isn't every platform just a name given to a subset of available tools?"): every agent
# tool agent-hub v4.1.0 configures (docs/CLIENTS.md, read 2026-12-12) is a profile. The page states, for each: the user
# and project config paths and the format of the MCP entry; hooks for Claude Code and Cursor (Cursor: a path only).
# id: (name, runtime profile the kit already has or None, user path (Linux), project path or None (user-scoped only),
#      format, detection markers under $HOME, hooks the page states)
CLIENTS_SOURCE = "https://raw.githubusercontent.com/ichikuruma22-star/agent-hub/main/docs/CLIENTS.md"
CLIENTS = {
    "claude": ("Claude Code", "cli", "~/.claude.json", ".mcp.json", "json-mcpServers", ("~/.claude",), "settings"),
    "codex": ("Codex CLI / IDE", None, "~/.codex/config.toml", ".codex/config.toml", "toml-codex", ("~/.codex",), None),
    "antigravity": ("Antigravity", "agy", "~/.gemini/config/mcp_config.json", ".agents/mcp_config.json", "json-mcpServers",
                    ("~/.gemini/config", "~/.gemini/antigravity"), None),
    "gemini-cli": ("Gemini CLI", None, "~/.gemini/settings.json", ".gemini/settings.json", "json-mcpServers",
                   ("~/.gemini/settings.json",), None),
    "cursor": ("Cursor", None, "~/.cursor/mcp.json", ".cursor/mcp.json", "json-mcpServers", ("~/.cursor",), "path"),
    "chatgpt": ("ChatGPT (Web & Desktop)", None, None, None, "remote-mcp", (), None),
    "windsurf": ("Windsurf", None, "~/.codeium/windsurf/mcp_config.json", None, "json-mcpServers", ("~/.codeium/windsurf",), None),
    "vscode": ("VS Code", None, "~/.config/Code/User/mcp.json", ".vscode/mcp.json", "json-vscode-servers",
               ("~/.config/Code/User", "~/Library/Application Support/Code/User"), None),
    "opencode": ("OpenCode", None, "~/.config/opencode/opencode.json", "opencode.json", "json-opencode", ("~/.config/opencode",), None),
    "claude-desktop": ("Claude Desktop", None, "~/.config/Claude/claude_desktop_config.json", None, "json-mcpServers",
                       ("~/.config/Claude", "~/Library/Application Support/Claude"), None),
    "qwen": ("Qwen Code", None, "~/.qwen/settings.json", ".qwen/settings.json", "json-mcpServers", ("~/.qwen",), None),
    "kimi": ("Kimi Code CLI", None, "~/.kimi-code/mcp.json", ".kimi-code/mcp.json", "json-mcpServers", ("~/.kimi-code",), None),
    "trae": ("Trae IDE", None, "~/.config/Trae/User/mcp.json", ".trae/mcp.json", "json-mcpServers",
             ("~/.config/Trae", "~/Library/Application Support/Trae"), None),
    "trae-cn": ("Trae CN", None, "~/.config/Trae CN/User/mcp.json", ".trae/mcp.json", "json-mcpServers",
                ("~/.config/Trae CN", "~/Library/Application Support/Trae CN"), None),
    "qoder": ("Alibaba Qoder", None, "~/.qoder/settings.json", ".qoder/settings.json", "json-mcpServers", ("~/.qoder",), None),
    "codebuddy": ("Tencent CodeBuddy", None, "~/.codebuddy/.mcp.json", ".mcp.json", "json-mcpServers", ("~/.codebuddy",), None),
    "comate": ("Baidu Comate", None, "~/.comate/mcp.json", ".comate/mcp.json", "json-mcpServers", ("~/.comate",), None),
    "grok": ("xAI Grok CLI", None, "~/.grok/config.toml", ".grok/config.toml", "toml-codex", ("~/.grok",), None),
    "vibe": ("Mistral Vibe", None, "~/.vibe/config.toml", ".vibe/config.toml", "toml-vibe", ("~/.vibe",), None),
    "lmstudio": ("LM Studio", None, "~/.lmstudio/mcp.json", None, "json-mcpServers", ("~/.lmstudio",), None),
    "cline": ("Cline", None, "~/.cline/data/settings/cline_mcp_settings.json", None, "json-mcpServers", ("~/.cline",), None),
    "roo-code": ("Roo Code", None, "~/.config/Code/User/globalStorage/rooveterinaryinc.roo-cline/settings/mcp_settings.json",
                 ".roo/mcp.json", "json-mcpServers", ("~/.config/Code/User/globalStorage/rooveterinaryinc.roo-cline",), None),
    "kilo-code": ("Kilo Code", None, "~/.config/kilo/kilo.jsonc", "kilo.jsonc", "json-opencode", ("~/.config/kilo",), None),
    "zed": ("Zed Editor", None, "~/.config/zed/settings.json", ".zed/settings.json", "json-zed", ("~/.config/zed",), None),
    "kiro": ("AWS Kiro", None, "~/.kiro/settings/mcp.json", ".kiro/settings.json", "json-mcpServers", ("~/.kiro",), None),
    "amazonq": ("Amazon Q CLI", None, "~/.aws/amazonq/mcp.json", ".amazonq/mcp.json", "json-mcpServers", ("~/.aws/amazonq",), None),
    "amp": ("Sourcegraph Amp", None, "~/.config/amp/settings.json", ".amp/settings.json", "json-amp", ("~/.config/amp",), None),
    "goose": ("Block Goose", None, "~/.config/goose/config.yaml", None, "yaml-goose", ("~/.config/goose",), None),
    "droid": ("Factory Droid", None, "~/.factory/mcp.json", ".factory/mcp.json", "json-mcpServers", ("~/.factory",), None),
    "auggie": ("Augment Code", None, "~/.augment/settings.json", None, "json-mcpServers", ("~/.augment",), None),
    "copilot-cli": ("GitHub Copilot CLI", None, "~/.copilot/mcp-config.json", ".github/mcp.json", "json-copilot-cli",
                    ("~/.copilot",), None),
    "continue": ("Continue.dev", None, "~/.continue/mcpServers/agent-hub.yaml", ".continue/mcpServers/board-kit.yaml",
                 "yaml-continue", ("~/.continue",), None),
    "junie": ("JetBrains Junie", None, "~/.junie/mcp/mcp.json", ".junie/mcp/mcp.json", "json-mcpServers", ("~/.junie",), None),
    "warp": ("Warp Terminal", None, "~/.warp/.mcp.json", ".warp/.mcp.json", "json-mcpServers", ("~/.warp",), None),
    "openhands": ("OpenHands", None, "~/.openhands/mcp.json", None, "json-mcpServers", ("~/.openhands",), None),
    "hermes": ("Nous Hermes Agent", None, "~/.hermes/config.yaml", None, "yaml-hermes", ("~/.hermes",), None),
}
# what the page states for every client; every other axis is unknown there: the generic runtime's value, never assumed
CLIENT_STATED = ("mcp_format",)
# a project file that names its client: its presence in the repo means the client is used there (.mcp.json does not:
# Claude Code and CodeBuddy share it)
_SHARED_PROJECT_FILES = (".mcp.json",)


def client_caps(cid):
    """CM1: one client's capability profile: the runtime the kit already has for it, else the generic runtime's values
    with what the page states laid over; `unknown` names every axis the page does not state (a real run owes them)."""
    name, runtime, _user, project, fmt, _marks, hooks = CLIENTS[cid]
    if runtime:
        return dict(PLATFORM_PROFILES[runtime], client=cid, unknown=())
    c = dict(PLATFORM_PROFILES["generic"], mcp_format=fmt, client=cid)
    c["unknown"] = tuple(ax for ax in CAPABILITIES if ax not in CLIENT_STATED)
    if hooks:
        c["hooks_stated"] = hooks       # Cursor: a hooks file is named, its format is not: no kit hooks there (owed)
    return c


CLIENT_RULES = {name: {cid: fn(client_caps(cid)) for cid in CLIENTS} for name, fn in ROW_FROM_CAPS.items()}


def client_project_file(cid):
    """Where the kit's MCP entry goes in a project for this client, or None: user-scoped only, or a manual connector."""
    return CLIENTS[cid][3]


def detect_clients(home=None, project=None):
    """CM1: the clients present: one of its folders under $HOME, or (in the project) its own project config folder.
    [(id, why)]. Never a guess from a name: a client the page gives no marker for (ChatGPT) is never detected."""
    home = home or os.path.expanduser("~")
    out = []
    for cid, (_n, _rt, _u, proj, _f, marks, _h) in CLIENTS.items():
        why = next(("~/" + m[2:] for m in marks if os.path.exists(os.path.join(home, m[2:]))), "")
        if not why and project and proj and proj not in _SHARED_PROJECT_FILES:
            top = proj.split("/")[0]
            if os.path.exists(os.path.join(project, top)):
                why = top + " in the project"
        if why:
            out.append((cid, why))
    return out

_CLOUD_ENV_FLAGS = ("AGY_WEB", "AGY_REMOTE", "KIT_REMOTE")
_CLOUD_ENV_IDS = ("JULES_SESSION_ID", "CODEX_CLOUD_TASK_ID")
ACTOR_ENV = ("KIT_ACTOR", "CLAUDE_CODE_REMOTE_SESSION_ID", "KIT_SESSION_ID", "CLAUDE_CODE_SESSION_ID")
_CLOUD_PATH_MARKS = ("jetski_remote_agents", "remote_agents_3p_devbox")
PLATFORM_VAR = "KIT_PLATFORM"   # names a platform outright (a trial's child session, an arena run)


def session_marker(name):
    """P3.8: a variable that marks THIS session (its platform, its id, its cloud): a child session started from here (a
    trial, scripts/trials.py) must not inherit it, or it would read as this session and reach its board."""
    n = str(name or "")
    return (n.startswith(("CLAUDE_CODE_REMOTE", "AGY_", "ANTIGRAVITY_")) or n in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID")
            or n in _CLOUD_ENV_FLAGS or n in _CLOUD_ENV_IDS or n in ACTOR_ENV)


def norm_platform(name):
    s = str(name or "").strip().lower()
    s = _PLATFORM_ALIASES.get(s, s)
    return s if s in PLATFORMS else ""


def _truthy_env(name):
    return str(os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def ancestor(comm_name):
    """True when a process named `comm_name` (e.g. agy) encloses this one (/proc; False where there is none)."""
    pid, seen = os.getppid(), set()
    while pid > 1 and pid not in seen and os.path.exists("/proc/%d/comm" % pid):
        seen.add(pid)
        try:
            with open("/proc/%d/comm" % pid, encoding="utf-8") as fh:
                if fh.read().strip() == comm_name:
                    return True
            with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
                st = fh.read()
            pid = int(st[st.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            return False
    return False


def _single_branch_clone(repo_root=None):
    """True when this checkout fetches one branch only (`git clone --single-branch`, what cloud agents make)."""
    try:
        # signal: a local git config read (no network) that answers at once; the number only cuts a hung git
        r = common.git("config", "--get-all", "remote.origin.fetch", cwd=repo_root or common.root(), timeout=10)
    except Exception:
        return False
    specs = [x.strip() for x in r.stdout.splitlines() if x.strip()]
    return bool(specs) and not any(x.endswith("/*:refs/remotes/origin/*") for x in specs)


def probe_host(label, repo_root=None):
    """local | cloud_vm | hosted_chat: where this session runs, from what the machine shows (PL1)."""
    h = str(os.environ.get("KIT_HOST") or "").strip().lower()
    if h in ("local", "cloud_vm", "hosted_chat"):
        return h
    if label in ("web", "arena"):
        return PLATFORM_PROFILES[label]["host"]
    if any(_truthy_env(v) for v in _CLOUD_ENV_FLAGS) or any(os.environ.get(v) for v in _CLOUD_ENV_IDS):
        return "cloud_vm"
    where = [os.getcwd() if os.path.isdir(".") else "", repo_root or common.root(), os.environ.get("HOME") or ""] + \
        [str(v) for k, v in os.environ.items() if k.startswith(("ANTIGRAVITY", "AGY", "JETSKI"))]
    if any(m in w for w in where for m in _CLOUD_PATH_MARKS):
        return "cloud_vm"
    if label == "generic" and _single_branch_clone(repo_root):
        return "cloud_vm"
    return "local"


_ANCESTOR_GETTER = None


def register_ancestor_getter(fn):
    """Allow legacy callers/tests that patch kit._ancestor to reach kitcore.platform."""
    global _ANCESTOR_GETTER
    _ANCESTOR_GETTER = fn


def _check_ancestor(comm_name):
    fn = _ANCESTOR_GETTER() if _ANCESTOR_GETTER is not None else ancestor
    return fn(comm_name)


def runtime_label():
    """The runtime's fingerprint (web | cli | agy | arena | generic): a label for its tools, not its capabilities."""
    if _truthy_env("CLAUDE_CODE_REMOTE") or os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID"):
        return "web"
    if _truthy_env("KIT_EMBED_PREVIEW") or _truthy_env("LMARENA") or _truthy_env("ARENA_SANDBOX"):
        return "arena"
    if os.environ.get("AGY_PID"):
        return "agy"
    if (os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_SESSION_ID")
            or os.environ.get("CLAUDE_PID") or os.environ.get("CLAUDE_PROJECT_DIR")):
        return "cli"
    p = norm_platform(os.environ.get("KIT_CLI"))
    if p:
        return p
    if _truthy_env("ANTIGRAVITY_AGENT") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID"):
        return "agy"
    if _check_ancestor("agy"):
        return "agy"
    if _check_ancestor("claude"):
        return "cli"
    return "generic"


def env_cli():
    """$KIT_CLI as set (agy or claude), or None: the launcher's first preference after an explicit one (P3.4b, B2)."""
    return os.environ.get("KIT_CLI")


def platform_for(label, host):
    if PLATFORM_PROFILES[label]["host"] == host:
        return label
    if (label, host) in _HOST_VARIANTS:
        return _HOST_VARIANTS[(label, host)]
    return {"cloud_vm": "cloud", "hosted_chat": "arena"}.get(host, "generic")


def detect(explicit=None):
    """web | cli | agy | cloud | arena | generic | agy_web: the one answer to 'where does this session run'."""
    p = norm_platform(explicit)
    if p:
        return p
    p = norm_platform(os.environ.get("KIT_PLATFORM"))
    if p:
        return p
    label = runtime_label()
    return platform_for(label, probe_host(label))


def _local_board_url():
    u = os.environ.get("KIT_BOARD_URL") or str(common.config().get("board_url") or "")
    if u and "claude.ai/" not in u:
        return u.rstrip("/")
    port = int(os.environ.get("KIT_BOARD_PORT") or (common.config().get("kit") or {}).get("board_port") or 8765)
    return "http://127.0.0.1:%d" % port


def caps(platform=None, probe_local_board=True):
    """This session's capabilities (PL1): its platform's profile, plus `platform` and optional live `local_board`."""
    pl = detect(platform)
    out = dict(PLATFORM_PROFILES[pl], platform=pl)
    if probe_local_board:
        try:
            u = re.match(r"https?://([^/:]+):?(\d*)", _local_board_url())
            # signal: a probe of the board port on this machine: a live server accepts at once, so no answer reads as no board
            with socket.create_connection((u.group(1), int(u.group(2) or 80)), timeout=0.2):
                out["local_board"] = True
        except (OSError, ValueError, AttributeError):
            out["local_board"] = False
    return out


def has(cap, value=True, platform=None):
    """Ask a capability directly, e.g. has('board_io', 'artifact_mcp') or has('hooks')."""
    return caps(platform, probe_local_board=False).get(cap) == value


def real_project_mode(platform=None):
    """Where a real-project run goes for this session ('part', 'orchestrator', 'computer'), from its capabilities."""
    return _real_project_mode(caps(platform, probe_local_board=False))


def device_cap_gate(platform=None):
    """True when this session runs on the owner's machine and leads there (host local, leader local)."""
    c = caps(platform, probe_local_board=False)
    return c["host"] == "local" and c["leader"] == "local"


def rule(name, platform=None):
    """Read one row of PLATFORM_RULES for `platform` (default: detect())."""
    return PLATFORM_RULES[name][detect(platform)]


# CA7: the tool one session messages another with, by the `message` capability ('' where sessions cannot message)
MESSAGE_TOOL = {"session_api": "send_message", "local_agents": "SendMessage", "conversation": "send_message", "none": ""}


def message_tool(platform=None):
    """The runtime's tool for messaging another session (CA7: `done`'s next line names it), or ''."""
    return MESSAGE_TOOL.get(caps(platform, probe_local_board=False).get("message"), "")


def is_remote_session():
    """True when running in a remote/cloud host (used by hooks instead of raw env sniffing)."""
    return has("host", "cloud_vm")


def remote_session_id():
    """The remote (web) session's id as the runtime sets it, or '' (P3.4b, B2)."""
    return os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or ""


def session_id_from_env():
    """Return the runtime's session id from env, or '' (centralizing env-var names in platform.py)."""
    for var in ("CLAUDE_CODE_REMOTE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "KIT_SESSION_ID"):
        val = os.environ.get(var)
        if val:
            return val
    return ""


def is_claude_web(explicit=None):
    """B2: a Claude Code web session (not any cloud host: a CLI on Codespaces is not one). The one place that compares
    the detected platform with web's name, for hook.py's runtime and the guard's Artifact board."""
    return detect(explicit) == "web"


def matrix_row(explicit=None):
    """B2: the platform matrix's row (web, cli or agy) this session runs under: a cloud host counts as web's row, any
    other computer as cli's (land's owed run, `kit.py parity --suggest`)."""
    pl = detect(explicit)
    return pl if pl in ("web", "cli", "agy") else ("web" if pl == "cloud" else "cli")
