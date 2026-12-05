Board, part BT2: BT1's gaps: held steps follow the facts, only a step's own commits land it, and the real-board run is done. Train `board-truth`. Your step's post: `bt2-bt1-s-gaps-held-steps-follow-the-facts-o` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bt2-bt1-s-gaps-held-steps-follow-the-facts-o`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
BT1 is on main (origin/bt1 has 0 commits main lacks) but left three gaps, found on the live board 2026-12-05:
1. A held post is never a candidate (_fact_candidate), so steps whose work is on main stayed held for days (CL8 at c5fefc19; R1, R2). A held step whose own work is on the trunk reads complete: landed.
2. A branch tip on the trunk counts as landed even when the step has no commit of its own (RA1's ra1-found-false-landed-0345: 8 of 14 landed stamps false; GT1 and LW1 stamped at a CL16 commit). Only the step's own commits count; false stamps already written are undone. RA1 (branch ra1) has this fix: build on it once it lands, never redo it.
3. BT1's piece 6, the run on the real board, was marked done without running: run it on the live board and post what changed, post by post, against git.
Orchestrator 8's transcript review: comment orch8-bt1-transcript-0530 under BT1. Orchestrator 9's: orch9-bt1-held-gap-0520.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
BT1: BT1 made a post follow the facts but skipped held posts and counted a branch tip as landed; BT2 covers held steps, counts only the step's own commits (on RA1's fix, now on main) and runs the real-board check BT1 skipped.
