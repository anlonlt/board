Board, part RED-CB1-CLAIM-BATCH: Red on main: tests/test_cb1_claim_batch.py. Train `green-main`. Your step's post: `red-cb1-clai-red-on-main-tests-test-cb1-claim-batch-p` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-cb1-clai-red-on-main-tests-test-cb1-claim-batch-p`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `red-board-token`: `git clone -b red-board-token https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin red-board-token && git checkout red-board-token`).

## The task
Goal: `tests/test_cb1_claim_batch.py` fails on main at 21b3670f6, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: this suite is red on main now and no earlier green-main step fixed it; this step finds why
