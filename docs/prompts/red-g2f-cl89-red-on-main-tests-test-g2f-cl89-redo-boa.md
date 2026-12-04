Board, part RED-G2F-CL89-REDO-BOARD: Red on main: tests/test_g2f_cl89_redo_board.py. Train `green-main`. Your step's post: `red-g2f-cl89-red-on-main-tests-test-g2f-cl89-redo-boa` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-g2f-cl89-red-on-main-tests-test-g2f-cl89-redo-boa`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `em5`: `git clone -b em5 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin em5 && git checkout em5`).

## The task
Goal: `tests/test_g2f_cl89_redo_board.py` fails on main at 965db236e, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
RED-G2F-CL89: builds on G2F-CL89; differs: at 4298e0a1 the real redo log has a cause hit twice (loop: refused again x2) with no step on the live board, so I5 says does not; this fixes that case, not the 8 causes G2F-CL89 covered.
