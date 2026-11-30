Board, part M15: An error a session starts from is said and exits non-zero, never a task printed as if all were well. Train `memory`. Your step's post: `m15-an-error-a-session-starts-from-is-said-a` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post m15-an-error-a-session-starts-from-is-said-a`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Context: repo anlonlt/board, base origin/main (fetch first), the part's own branch from the launch. Runs on: local Claude Code CLI on the owner's Chromebook; the check applies on every platform the kit runs (computer CLI, agy, Claude Code web). Done: each case below seen caught by the check and seen pass once fixed, run by an agent; never the owner's approval.

Goal: design step for ledger theme "never hide an error" (R3, R4: enforced only by review today). R4: an agy part's sandbox hid git and the board, `resume` printed the task and exited 0, and the part redid saved work.
1. Find every kit command a session starts from (resume, launch, done, land, artifact sync, end_session) and list where an unreachable git, board or worktree still exits 0 or prints a task; one table in the post.
2. Make each of those say what failed and why, and exit non-zero; a check (test) that fails when any of them goes back to a quiet success, with R4's case replayed.
3. Record it: `kit.py ledger ... --enforced-by <the test>` for R3 and R4.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
M12 and M13: they read the role one way; this makes a start-up error (no board, no git, a refused read) say itself and exit non-zero instead of printing a task as if all were fine.
