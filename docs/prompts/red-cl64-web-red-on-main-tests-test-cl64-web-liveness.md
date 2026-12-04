Board, part RED-CL64-WEB-LIVENESS: Red on main: tests/test_cl64_web_liveness.py. Train `green-main`. Your step's post: `red-cl64-web-red-on-main-tests-test-cl64-web-liveness` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-cl64-web-red-on-main-tests-test-cl64-web-liveness`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Goal: `tests/test_cl64_web_liveness.py` fails on main at c939b9b96, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: this suite is red on main now and no earlier green-main step fixed it; this step finds why
