Board, part RED-LR1-LEAN-RESUME-3: Red on main: tests/test_lr1_lean_resume.py. Train `green-main`. Your step's post: `red-lr1-lean-red-on-main-tests-test-lr1-lean-resume-p-3` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-lr1-lean-red-on-main-tests-test-lr1-lean-resume-p-3`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
Goal: `tests/test_lr1_lean_resume.py` fails on main at 072fb69c4, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
RED-LR1-LEAN-RESUME-3: builds on RED-LR1-LEAN-RESUME, which trimmed resume to 19,089 bytes; differs: the board grew again to 21,194 the same day, so trimming once is not a fix: resume's size must stop growing with the number of steps and trains (cap each section, the rest behind a command), never raise the limit
