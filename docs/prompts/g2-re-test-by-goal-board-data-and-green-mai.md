Board, part G2: Re-test by goal: board-data and green-main steps (9) on the live board and git. Train `reviews`. Your step's post: `g2-re-test-by-goal-board-data-and-green-mai` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post g2-re-test-by-goal-board-data-and-green-mai`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `ccr-25b6e37b-i8aeo8`: `git clone -b ccr-25b6e37b-i8aeo8 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin ccr-25b6e37b-i8aeo8 && git checkout ccr-25b6e37b-i8aeo8`).

## The task
The owner (2026-12-01) asked to re-test past steps by their goal, not their own checks (MAP1's map passed every check and made agents worse: 45% vs 67%). This step covers the board-data and green-main steps of the audit (comment orch-audit-real-20261201): CL67, CL72, CL83, CL85, CL88, CL89, CL90, CL91, CL92.

For each: (a) the owner's goal for it, quoted from its post or his comments; (b) one goal test on real data: this repo's live Artifact board and git (board-mirror), a real web session's sync, a real merge onto main; never a fixture alone; (c) the verdict: works / partly / does not / made it worse, with the numbers. A step that does not work, or works only on its fixture, becomes a fix step on the board (one each, `kit.py step new`), never patched here. Harmonize-only checks are listed for the orchestrator (a part never attaches a repo).

Result: one table in the post (step, goal, test run, data, verdict, fix step), and the script that ran them in scripts/review/ so it can run again.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL76/CL77/CL78/CL80 changed how new steps are checked; none re-tests steps that already landed. G2 re-runs 9 landed steps against the owner's goal on the live board and git, and turns each failure into a fix step.
