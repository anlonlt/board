Board, part RED-RESUME-ATTACHED-BOAR-2: Red on main: tests/test_resume_attached_boards.py. Train `green-main`. Your step's post: `red-resume-a-red-on-main-tests-test-resume-attached-b-2` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-resume-a-red-on-main-tests-test-resume-attached-b-2`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `bd1`: `git clone -b bd1 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin bd1 && git checkout bd1`).

## The task
Goal: `tests/test_resume_attached_boards.py` fails on main at d1b59439b, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: RED-LR1's merge (7f1878c3) made this suite red on main (its resume line; ledger F99 with no check) and RED-LR1 completed without fixing it.
