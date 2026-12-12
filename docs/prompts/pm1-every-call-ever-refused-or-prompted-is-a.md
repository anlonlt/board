Board, part PM1: Every call ever refused or prompted is allowed by install and the board. Train `platforms`. Your step's post: `pm1-every-call-ever-refused-or-prompted-is-a` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post pm1-every-call-ever-refused-or-prompted-is-a`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch16`: `git clone -b orch16 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch16 && git checkout orch16`).

## The task
The owner, chat 2026-12-12: "can you add the permissions for everything that has been blocked by permission, and everything that would have been asked as a permission in accepts edits mode, to install and the board permission".

Cases: (1) From every session's transcript (~/.claude/projects/*.jsonl, the kit-usage chat logs, the usage rows), list each tool call that was refused or prompted for permission: a permission denial, an auto-mode classifier refusal, a hook "REFUSED", or a call that acceptEdits mode would have prompted for (any Bash, MCP or non-edit tool not already allowed). Group them into allow rules (Bash(<cmd>:*), mcp__<server>__<tool>, ArtifactData, create_session, send_message, git push to branches, etc.). (2) install.py's ALLOW_RULES (and the board's own permission list, wherever "the board permission" lives: find it, e.g. kit/board/access.py or the settings the installer writes) gain those rules, so a fresh install of the kit in any repo runs in acceptEdits mode with no prompt for any of them. (3) What a settings rule cannot allow (an auto-mode classifier refusal is not lifted by an allow rule, e.g. a push straight to main) is listed in the post with why, never silently dropped (R8). (4) A test that installs into a temp repo and checks each listed rule is in its .claude/settings.json, and one that replays the listed calls against the settings' matcher and finds no prompt. Measured on the real list, one real install on anlonlt/harmonize.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: no earlier platforms step collected refused or prompted calls into the installer's allow rules
