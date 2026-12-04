Board, part RED-LR1-LEAN-RESUME: Red on main: tests/test_lr1_lean_resume.py. Train `green-main`. Your step's post: `red-lr1-lean-red-on-main-tests-test-lr1-lean-resume-p` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-lr1-lean-red-on-main-tests-test-lr1-lean-resume-p`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `red-resume-attached-boar`: `git clone -b red-resume-attached-boar https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin red-resume-attached-boar && git checkout red-resume-attached-boar`).

## The task
Goal: `tests/test_lr1_lean_resume.py` fails on main at c0ab89411, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: LR1's lean-resume budget (20,000 bytes on the live board) is exceeded at 21,104 after 9 new steps and 2 trains were planned on 2026-12-04; resume must stay under it as the board grows.
