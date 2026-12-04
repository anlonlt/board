Board, part RED-RESUME-ATTACHED-BOAR: Red on main: tests/test_resume_attached_boards.py. Train `green-main`. Your step's post: `red-resume-a-red-on-main-tests-test-resume-attached-b` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-resume-a-red-on-main-tests-test-resume-attached-b`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Goal: `tests/test_resume_attached_boards.py` fails on main at 2014679a, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL85: builds on its red-on-main step; this one repairs one suite, tests/test_resume_attached_boards.py, red at 2014679a and at 08dffbc7 (the agy resume line missing), none of the found steps touched it.
