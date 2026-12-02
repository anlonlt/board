Board, part RED-M10-FIX-KINDS: Red on main: tests/test_m10_fix_kinds.py. Train `green-main`. Your step's post: `red-m10-fix-red-on-main-tests-test-m10-fix-kinds-py` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-m10-fix-red-on-main-tests-test-m10-fix-kinds-py`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `pl1`: `git clone -b pl1 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin pl1 && git checkout pl1`).

## The task
Goal: `tests/test_m10_fix_kinds.py` fails on main at 10c2d3a2c, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
G2F-CL83: a different test (kit-copy merge); this step fixes only tests/test_m10_fix_kinds.py on main
