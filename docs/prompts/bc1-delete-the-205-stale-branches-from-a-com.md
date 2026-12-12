Board, part BC1: Delete the 205 stale branches from a computer session. Train `landing`. Your step's post: `bc1-delete-the-205-stale-branches-from-a-com` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bc1-delete-the-205-stale-branches-from-a-com`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-12: delete the stale branches ("Recheck the 15 judged not useful, then yes"). A web session cannot: its git proxy and the GitHub API both refuse deletes (403). From a session on the owner's computer: git fetch origin branch-cleanup-2026-12-12, then run its delete-branches.sh (branches-to-delete.txt: 205 names + tip shas, rechecked by orchestrator 17's agent: merged into main or judged not useful by orch15 and rechecked; cleanup/H3-handover-note kept). Skip any branch whose tip moved since the list. Then delete branch-cleanup-2026-12-12 itself. Done when git ls-remote shows none of the 205.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: BC1 only deletes the listed stale branches from a computer session, since web sessions cannot delete
