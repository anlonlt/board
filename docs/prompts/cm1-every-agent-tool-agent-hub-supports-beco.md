Board, part CM1: Every agent tool agent-hub supports becomes a capability row; install detects and configures it. Train `platforms`. Your step's post: `cm1-every-agent-tool-agent-hub-supports-beco` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cm1-every-agent-tool-agent-hub-supports-beco`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch15`: `git clone -b orch15 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch15 && git checkout orch15`).

## The task
The owner, chat 2026-12-12: "Would we be able to map the tools it supports to our capability matrix and orient installation appropriately?" and "Isn't every platform just a name given to a subset of available tools?"

A platform is a named set of capabilities: the matrix rows (kit/kitcore/platform.py, ROW_FROM_CAPS) are capabilities, and each agent tool is a profile, a set of them. Add a row only for a capability no current row has.

Source, read 2026-12-12: agent-hub docs/CLIENTS.md (https://raw.githubusercontent.com/ichikuruma22-star/agent-hub/main/docs/CLIENTS.md), 36 clients. It states the MCP config path and format for all 36, hooks for 2 (Claude Code, Cursor: path only), headless or background for none.

Build: one profile per client from what the page states. install.py detects the clients present and writes the kit's MCP entry where each reads it. A capability the page does not state is unknown, never assumed: the client gets the generic runtime for it, and a real run on that client is owed (R30), not a block.
Check: tests/test_platform_matrix.py covers each profile; a test installs on a fixture holding only Codex's config dir and writes Codex's entry and nothing else.
Real run: install on anlonlt/harmonize with one non-Claude client present.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: PL1 and R1j made capability rows for runtimes; CM1 adds one row per agent tool, the permissions each needs, and @parent after a hand-over
