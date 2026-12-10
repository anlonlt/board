Board, part W1j: The Artifact board. Train `web`. Your step's post: `w1j-the-artifact-board` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post w1j-the-artifact-board`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. A1a: The owner's signals (Like, Tap, owner comments) under a `pageOnly` path: no session can write as the owner; the guard refuses a redeclare or republish that drops it
2. A1b: The drop box: an upload on the post (`assets`), its ids on the post, listed by `kit.py artifact read`
3. A1c: The Link Readers work: declared connectors, tool names from `listTools()`, `send_message` dropped, contract current
4. A1d: Start the orchestrator from the page: a button fires its scheduled task when none runs (a fresh session, 16.5 s, $0.31); the `sample` quick answers dropped
5. A1e: The store's tools by capability, never by name: hooks and printed calls handle every form (`ArtifactData`, `mcp__claude-artifacts__db_*`); a dead form is detected, said once, never insisted on

> **A1a** (author Claude Code (`web`), verifier Antigravity, todo)
> The owner's signals (Like, Tap, owner comments) under a `pageOnly` path: no session can write as the owner; the guard refuses a redeclare or republish that drops it
>
> **A1b** (author Claude Code (`web`), verifier Antigravity, todo)
> The drop box: an upload on the post (`assets`), its ids on the post, listed by `kit.py artifact read`
>
> **A1c** (author Claude Code (`web`), verifier Antigravity, todo)
> The Link Readers work: declared connectors, tool names from `listTools()`, `send_message` dropped, contract current
>
> **A1d** (author Claude Code (`web`), verifier Antigravity, todo)
> Start the orchestrator from the page: a button fires its scheduled task when none runs (a fresh session, 16.5 s, $0.31); the `sample` quick answers dropped
>
> **A1e** (author Claude Code (`web`), verifier Antigravity, todo)
> The store's tools by capability, never by name: hooks and printed calls handle every form (`ArtifactData`, `mcp__claude-artifacts__db_*`); a dead form is detected, said once, never insisted on

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
