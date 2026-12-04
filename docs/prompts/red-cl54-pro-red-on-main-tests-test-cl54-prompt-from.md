Board, part RED-CL54-PROMPT-FROM-POS: Red on main: tests/test_cl54_prompt_from_post.py. Train `green-main`. Your step's post: `red-cl54-pro-red-on-main-tests-test-cl54-prompt-from` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-cl54-pro-red-on-main-tests-test-cl54-prompt-from`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch6`: `git clone -b orch6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch6 && git checkout orch6`).

## The task
Goal: `tests/test_cl54_prompt_from_post.py` fails on main at a3f829575, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: this suite is red on main now and no earlier green-main step fixed it; this step finds why
