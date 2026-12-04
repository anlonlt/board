Board, part EM1: A memory entry is closed only by a check that runs and fails when the problem returns. Train `enforced-memory`. Your step's post: `em1-a-memory-entry-is-closed-only-by-a-check` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post em1-a-memory-entry-is-closed-only-by-a-check`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Priority P1 (blocks EM3). Owner 2026-12-02: 128 of 133 ledger entries are enforced_by review; `--enforced-by` defaults to review (scripts/kit.py ~12900); `ledger design` (kit/ledger.py mark_designed) only links a post and marks it designed; the Stop/launch gates are cleared by that bookkeeping.

Goal (extended): no entry, fix kind or owner rule counts as handled until a named test, hook or refusal exists, runs in the suites, and fails under a break of the thing it guards. Bookkeeping can never satisfy a gate.

Do: remove the review default (an entry without a check is "open", shown as such); `ledger design` and the Stop/launch gates accept only a check that exists on main or the named step's branch and fails under break (reuse done's breaks machinery); a design pointed at a stalled or complete step whose check never appeared reopens after 24 h; resume counts open entries by theme.

[goal] case: on this repo's real ledger, the gate refuses tonight's real case (stale board copy pointed at a stalled step with no test) and accepts a theme with a real failing-under-break test.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
