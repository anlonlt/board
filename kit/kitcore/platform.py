"""kitcore.platform: capabilities-first runtime & host detection (Decision D1 / P1.2).

A platform is a named row of capability values. Code asks `has("board_io", "artifact_mcp")`
or `caps()`, never `platform == "web"`. Environment sniffing lives ONLY here.
"""
import os
import re
import socket

from kitcore import common

# Canonical platforms (P1.2 / § 3.3) + backwards-compatible rows.
PLATFORMS = ("web", "cli", "agy", "cloud", "arena", "generic")
_PLATFORM_ALIASES = {
    "claude": "cli",
    "claude-cli": "cli",
    "claude-web": "web",
    "lmarena": "arena",
    "antigravity-web": "cloud",
    "agy-web": "cloud",
    "agy_web": "cloud",
    "cloud_vm": "cloud",
    "default": "generic",
}

# Documented capability schema (§ 3.3 + PL1 axes).
CAPABILITIES = {
    "host": ("local", "cloud_vm", "hosted_chat"),
    "board_io": ("local_http", "artifact_mcp", "git_mirror", "paste_only"),
    "repo_access": ("all_local", "attached_git", "none"),
    "hooks": (True, False),
    "leader": ("local", "subordinate", "worker_only", "none"),
    "cards_builder": ("server", "agent"),
    "notify_from": ("server", "hook"),
    "shallow_clone": (True, False),
}

CAPABILITY_AXES = ("host", "board_io", "repo_access", "hooks", "leader")

PLATFORM_PROFILES = {
    "web": {
        "host": "cloud_vm", "board_io": "artifact_mcp", "repo_access": "attached_git",
        "hooks": True, "leader": "subordinate",
        "cards_builder": "agent", "notify_from": "hook", "shallow_clone": True,
    },
    "cli": {
        "host": "local", "board_io": "local_http", "repo_access": "all_local",
        "hooks": True, "leader": "local",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
    },
    "agy": {
        "host": "local", "board_io": "local_http", "repo_access": "all_local",
        "hooks": True, "leader": "local",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
    },
    "cloud": {
        "host": "cloud_vm", "board_io": "git_mirror", "repo_access": "attached_git",
        "hooks": False, "leader": "worker_only",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": True,
    },
    "arena": {
        "host": "hosted_chat", "board_io": "paste_only", "repo_access": "none",
        "hooks": False, "leader": "none",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
    },
    "generic": {
        "host": "local", "board_io": "local_http", "repo_access": "all_local",
        "hooks": False, "leader": "none",
        "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
    },
}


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

PLATFORM_RULES = {
    "artifact_steps": _cap_row(lambda c: c["board_io"] == "artifact_mcp"),
    "leader_role": _cap_row(lambda c: c["leader"]),
    "stale_gate": _cap_row(lambda c: c["board_io"] == "artifact_mcp"),
    "device_cap_gate": _cap_row(lambda c: c["host"] == "local" and c["leader"] == "local"),
    "real_project_run": _cap_row(_real_project_mode),
    "cards": _cap_row(lambda c: c["cards_builder"]),
    "memory_routing": {
        "web": "agent",
        "cli": "agent",
        "agy": "subagent",
        "cloud": "command",
        "arena": "command",
        "generic": "command",
    },
    "launcher": {
        "web": "create_session",
        "cli": "claude_bg",
        "agy": "invoke_subagent",
        "cloud": "self",
        "arena": "self",
        "generic": "self",
    },
    "reply_format": {
        "web": "claude_remote",
        "cli": "claude_cli",
        "agy": "agy",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    "hook_runtime": {
        "web": "web",
        "cli": "cli",
        "agy": "agy",
        "cloud": None,
        "arena": None,
        "generic": None,
    },
    "task_list": {
        "web": "claude_tasks",
        "cli": "claude_tasks",
        "agy": "agy_step",
        "cloud": "step_cli",
        "arena": "step_cli",
        "generic": "step_cli",
    },
    "alive_check": {
        "web": "claude_agents",
        "cli": "claude_agents",
        "agy": "subagents",
        "cloud": "none",
        "arena": "none",
        "generic": "none",
    },
    "part_template": {
        "web": ("claude-web/part.md", "claude-cli/part.md", "part.md"),
        "cli": ("claude-cli/part.md", "part.md", "claude-web/part.md"),
        "agy": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "cloud": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "arena": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
        "generic": ("part.md", "claude-cli/part.md", "claude-web/part.md"),
    },
    "orchestrator_guide": {
        "web": ("claude-web/orchestrator.md", "claude-cli/takeover.md", "orchestrator.md"),
        "cli": ("claude-cli/orchestrator.md", "orchestrator.md"),
        "agy": ("orchestrator.md",),
        "cloud": ("orchestrator.md",),
        "arena": ("orchestrator.md",),
        "generic": ("orchestrator.md",),
    },
    "consultant_template": {
        "web": ("claude-cli/consultant.md", "consultant.md"),
        "cli": ("claude-cli/consultant.md", "consultant.md"),
        "agy": ("consultant.md", "claude-cli/consultant.md"),
        "cloud": ("consultant.md", "claude-cli/consultant.md"),
        "arena": ("consultant.md", "claude-cli/consultant.md"),
        "generic": ("consultant.md", "claude-cli/consultant.md"),
    },
    "checkout_refetch": _cap_row(lambda c: c["host"] != "cloud_vm"),
    "welcome_runtime": {
        "web": "claude",
        "cli": "claude-cli",
        "agy": "agy",
        "cloud": "cloud",
        "arena": "arena",
        "generic": "generic",
    },
    "owner_surface": {
        "web": (
            ["on the board page, usually from his phone: " + _OWNER_PAGE],
            ["run a command, open a file of this container, attach a repository or approve a tool for you"],
            _OWNER_ASK,
        ),
        "cli": (
            ["on the board page (this computer, or his phone over his private network): " + _OWNER_PAGE,
             "type in the orchestrator's terminal, only when he is at the computer"],
            ["see a path under /tmp or in a part's worktree, or answer in a part's chat"],
            _OWNER_ASK,
        ),
        "agy": (
            ["on the board page (this computer, or his phone over his private network): " + _OWNER_PAGE,
             "type in the agy terminal, only when he is at the computer"],
            ["see a path under /tmp or in a subagent's worktree, or answer in a subagent's chat"],
            _OWNER_ASK,
        ),
        "cloud": (
            ["on the board page, usually from his phone: " + _OWNER_PAGE],
            ["run a command, open a file of this cloud machine, attach a repository or answer in this session's chat"],
            _OWNER_ASK,
        ),
        "arena": (["type in this chat while a turn runs; use the embedded board"], [], ""),
        "generic": (["use the board page"], [], ""),
    },
}

_CLOUD_ENV_FLAGS = ("AGY_WEB", "AGY_REMOTE", "KIT_REMOTE")
_CLOUD_ENV_IDS = ("JULES_SESSION_ID", "CODEX_CLOUD_TASK_ID")
ACTOR_ENV = ("KIT_ACTOR", "CLAUDE_CODE_REMOTE_SESSION_ID", "KIT_SESSION_ID", "CLAUDE_CODE_SESSION_ID")
_CLOUD_PATH_MARKS = ("jetski_remote_agents", "remote_agents_3p_devbox")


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
    return {"cloud_vm": "cloud", "hosted_chat": "arena"}.get(host, "generic")


def detect(explicit=None):
    """web | cli | agy | cloud | arena | generic: the one answer to 'where does this session run'."""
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
