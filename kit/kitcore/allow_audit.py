"""kitcore.allow_audit: which recorded tool calls would still prompt in acceptEdits mode under a set of allow rules (CM1).

The usage rows (scripts/usage.py, the kit-usage branch) record each session's tools and command heads; refusals are not
recorded, so every call acceptEdits would prompt for is the measure, and holds every refused one.
"""
import fnmatch
import json
import re

# tools acceptEdits never prompts for: edits are accepted, reads and the session's own bookkeeping need no permission
NO_PROMPT = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "Glob", "Grep", "TaskCreate", "TaskUpdate", "TaskList",
             "TaskGet", "ToolSearch")
# a head that is shell syntax, not a command: no prefix rule can match it; each command inside it is matched alone
SYNTAX = re.compile(r"^(?:for|until|while|if|case|do|then|set|export|cd|time|\{|\(.*|-.*|[\w.]+=.*|.*\.(?:md|json|jsonl|txt|output|py|sh);?|.*;|.*\))$")
# what an allow rule cannot lift, and why (R8: listed, never dropped)
CANNOT = {
    "shell syntax (for, until, while, x=$(...), a subshell)": "Claude Code matches each command inside it, never the loop "
        "itself: each inner command needs its own rule (they have one), or the loop goes in a script",
    "the kit's guard refusals (rm -r outside /tmp, git reset --hard, a force push, a push to the trunk)": "a PreToolUse "
        "hook refuses after the allow rule: kept on purpose (D17: the owner's words lift one)",
    "auto mode's classifier refusals": "the classifier runs in auto mode, not acceptEdits; a rule lifts some (add_repo, CL38) "
        "but not a push straight to the trunk",
}


# heads the usage row's splitter cut out of a longer line (a path, a fragment after a quote): not commands
FRAGMENT = re.compile(r"^(?:sh:(?:&&|P\(\)\{|config|fc|history|merge-base|rev-parse|mirror|cl62-mirror|search\|.*)"
                      r"|git (?:\.claude/.*|kit\"|p))$")


def sample_command(head):
    """The command line a usage row's command head stands for, or None for shell syntax (SYNTAX)."""
    if FRAGMENT.match(head):
        return None
    if head in ("tests",):
        return "python3 tests/test_x.py"
    if head.startswith("py:"):
        return "python3 -I - " if head == "py:stdin" else "python3 " + head[3:].strip("\"'")
    if head.startswith("node:"):
        return "node " + head[5:]
    if head.startswith("sh:"):
        word = head[3:]
        return None if SYNTAX.match(word) else word + " x"
    if head.startswith(("mcp:", "ArtifactData")) or head[:1].isupper():
        return None                                     # a tool, counted from the row's `tools`
    first = head.split()[0]
    if first == "git":
        return head + " x"
    if first.endswith(".py"):
        return "python3 -I .kit/%s" % head
    return None


def calls(rows):
    """{'tools': {name: n}, 'commands': {sample command: n}, 'syntax': {head: n}} from usage rows."""
    tools, cmds, syntax = {}, {}, {}
    for r in rows:
        for k, v in (r.get("tools") or {}).items():
            tools[k] = tools.get(k, 0) + int(v or 0)
        for s in r.get("cmd_seq") or []:
            head = str(s[0])
            c = sample_command(head)
            if c:
                cmds[c] = cmds.get(c, 0) + 1
            elif head.startswith("sh:"):
                syntax[head] = syntax.get(head, 0) + 1
    return {"tools": tools, "commands": cmds, "syntax": syntax}


def allowed(rule, tool, command=None):
    """True when one allow rule covers the call (Claude Code's forms: a tool name, mcp__server__tool, Bash(prefix:*),
    Bash(exact))."""
    m = re.match(r"^(\w+)\((.*)\)$", rule)
    if not m:
        return rule == tool or (rule.startswith("mcp__") and rule.count("__") == 1 and tool.startswith(rule + "__"))
    if m.group(1) != tool:
        return False
    pat = m.group(2)
    if command is None:
        return False
    if pat.endswith(":*"):
        pre = pat[:-2]
        return command == pre or command.startswith(pre if pre.endswith(("/", " ")) else pre + " ")
    return fnmatch.fnmatchcase(command, pat)


def prompted(measured, rules):
    """The calls of `measured` (calls()) no rule covers and acceptEdits would ask for: [(kind, call, n)]."""
    out = []
    for t, n in sorted(measured["tools"].items()):
        if t in NO_PROMPT or t == "Bash":
            continue
        if not any(allowed(r, t) for r in rules):
            out.append(("tool", t, n))
    for c, n in sorted(measured["commands"].items()):
        if not any(allowed(r, "Bash", c) for r in rules):
            out.append(("command", c, n))
    return out


def load_rows(paths):
    rows = []
    for p in paths:
        for line in open(p, encoding="utf-8"):
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows
