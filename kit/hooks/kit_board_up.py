#!/usr/bin/env python3
"""Claude Code UserPromptSubmit, a web session on an Artifact board (BW1).

The owner, 2026-12-04: "a zero-token hook keeps the board server up". Before every prompt the local board server is
checked and, when it stopped, started again by this script (.kit/web_takeover.py ensure_up), so no kit command fails
on a stopped board and no turn spends a tool call to restart it. Silent when the board is up; when it had to start it,
one line of context says so. The stop is logged in .kit/run/web-board.log with the process that is gone.

Only where the Artifact steps run (PLATFORM_RULES['artifact_steps']: Claude Code web) and where this container took the
board over (web_takeover made its board.db). Never refuses anything.
"""
import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import project_dir  # noqa: E402
from kit_board_guard import artifact_board, artifact_steps_here  # noqa: E402


def takeover(root):
    """The project's web_takeover.py (it knows the project's board), else the kit's own source next to this hook."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(root, ".kit", "web_takeover.py"), os.path.join(os.path.dirname(here), "web_takeover.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_web_takeover_up", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "ensure_up"):
                return mod
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    if data.get("agent_id") or data.get("agent_type"):
        return 0
    if not artifact_steps_here() or not artifact_board(data):
        return 0
    try:
        mod = takeover(project_dir(data))
        out = mod.ensure_up("the prompt hook (kit_board_up.py)") if mod else ""
    except Exception as e:  # noqa: BLE001 - a hook that informs: said, never a block
        out = "BOARD: the check that the board server is up failed: %s: %s" % (type(e).__name__, e)
    if out:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": str(data.get("hook_event_name") or "UserPromptSubmit"),
                                                 "additionalContext": out}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
