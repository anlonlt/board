Board, part EM2: The ledger's backlog becomes checks: duplicates merged, the owner's rules enforced, the rest retired with why. Train `enforced-memory`. Your step's post: `em2-the-ledger-s-backlog-becomes-checks-dupl` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post em2-the-ledger-s-backlog-becomes-checks-dupl`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Priority P1 (runs beside EM1: ledger.md, tests/, hooks; not kit/ledger.py). 133 entries: 80 fixes, 40 observations, 7 rules, 6 decisions; 128 enforced_by review. Repeats: stale board copy x17, token waste x15.

Goal (extended): the ledger is short and every live line is enforced: each repeated theme has one entry and one check; the owner's rules R5 (found bugs fixed, not logged), R6 (always push, never ask), R7 (redo is a logged failure) and decisions D4 (git is the one source), D5 (partial-fix tests deleted, no 20-min run), D6 (a problem goes back to the part that knows most, never a new step: the kit still auto-makes redo-twice steps and fix-steps) each get a test or hook that fails when broken; one-off observations are archived with the reason.

Do: cluster by theme; for the top themes (stale board copy, token waste, conflict with the trunk, a test's board server leaked onto port 8765 — seen tonight from an m15 suite run) write the check or fix the cause; enforce R5-R7, D4-D6; archive the rest via `kit.py ledger` (replace/forget). Report before/after counts.

[goal] case: on the real ledger, `kit.py resume --role orchestrator` shows 0 owner rules or decisions without a check, and review-only live entries drop by at least 80%.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
