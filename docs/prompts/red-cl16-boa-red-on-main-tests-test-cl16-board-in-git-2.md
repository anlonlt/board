Board, part RED-CL16-BOARD-IN-GIT-2: Red on main: tests/test_cl16_board_in_git.py. Train `green-main`. Your step's post: `red-cl16-boa-red-on-main-tests-test-cl16-board-in-git-2` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-cl16-boa-red-on-main-tests-test-cl16-board-in-git-2`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `bw1`: `git clone -b bw1 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin bw1 && git checkout bw1`).

## The task
Goal: `tests/test_cl16_board_in_git.py` fails on main at 08dffbc76, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL16: builds on its board-in-git work; this one fixes the flaky I5 case (real board through git), which failed 1 run in 3 on 2026-12-04, not a code red.
