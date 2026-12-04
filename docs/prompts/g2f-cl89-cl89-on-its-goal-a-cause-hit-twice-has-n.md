Board, part G2F-CL89: CL89 on its goal: a cause hit twice has no step on the board (made on a web part's local copy only), and ref. Train `green-main`. Your step's post: `g2f-cl89-cl89-on-its-goal-a-cause-hit-twice-has-n` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post g2f-cl89-cl89-on-its-goal-a-cause-hit-twice-has-n`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `g2`: `git clone -b g2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin g2 && git checkout g2`).

## The task
G2 goal test (scripts/review/g2_goal_tests.py): CL89 does not meet its goal on real data.

Goal: "Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens": every redo logged with its cause, a cause seen twice becomes a step
Test: origin/main's redo log, its causes counted, each one hit twice looked up on the live board
Data: 12 redo rows on main, 4 causes hit twice or more; 0 have their step on the board, 4 do not (another step: conflict with the trunk x4 -> rd-conflict-redo-twice-another-step-conflict-with-th missing; another step: the batch was refused because a document x3; the kit: relaunch: the part s session ended before done x2; the orchestrator: stale board copy x2 -> rd-stale-boa-redo-twice-the-orchestrator-stale-board missing); 3 of 12 rows file a refused board write under another cause
Verdict: does not

Fix: a cause hit twice has no step on the board (made on a web part's local copy only), and refused board writes are filed as conflicts with the trunk. Done when `python3 scripts/review/g2_goal_tests.py` says works for CL89.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL89: CL89 logs each redo and files a step when a cause repeats; G2F-CL89 makes that step reach the live board instead of a web part's local copy, and stops refused board writes being filed as conflicts with the trunk.
