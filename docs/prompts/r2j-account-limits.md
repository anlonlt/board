Board, part R2j: Account limits. Train `platforms`. Your step's post: `r2j-account-limits` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post r2j-account-limits`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. O1: Limits measured, never guessed, checked again (MS1's check, deleted in P4.2 with no reason)
2. V7a: Account limits: how each platform reports them, probed (web, Claude Code CLI, Antigravity CLI, Antigravity web)
3. V7b: Account limits: `kit.py limits record`, one file per account on `kit-usage`; the writers
4. V7c: Account limits: one chip per account in the header bar, with its platform mark

> **O1** (author Claude Code, verifier Antigravity, todo)
> - **O1 Limits measured, never guessed** ("is anything based on arbitrary limits ... ?", 2026-12-09; "something I've
>     been asking to be done quite often", 2026-12-04): MS1 built it (`43a92e884`); P4.2 deleted `test_ms1_measured_limits`
>     and archived `limits_audit.py` with no reason (rule 4 lets a test go only with its mechanism). Restore the check: a
>     new numeric limit in `kit/` needs a `measured:` or `signal:` comment; the ~120 that carry one stay; only R18's narrow
>     test is left today.
>
> **V7a** (author Antigravity (agy, cli, agy_web) + Claude Code (web), verifier the other one, todo)
> Account limits: how each platform reports them, probed (web, Claude Code CLI, Antigravity CLI, Antigravity web)
>
> **V7b** (author Claude Code, verifier Antigravity, todo)
> Account limits: `kit.py limits record`, one file per account on `kit-usage`; the writers
>
> **V7c** (author Antigravity, verifier Claude Code, todo)
> Account limits: one chip per account in the header bar, with its platform mark

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
