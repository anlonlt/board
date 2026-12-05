Board, part RED-INSTALL-PRESENT-RUNT-5: Red on main: tests/test_install_present_runtimes.py. Train `green-main`. Your step's post: `red-install-red-on-main-tests-test-install-present-r-5` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-install-red-on-main-tests-test-install-present-r-5`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `bg1`: `git clone -b bg1 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin bg1 && git checkout bg1`).

## The task
Goal: `tests/test_install_present_runtimes.py` fails on main at 52e287692, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: those fixed resume and attached boards; this fixes install's hook refresh (a hook new since the install never reaches the present Claude runtime; stale hooks under cli agy), red on main since before 34b84bb5.
