Board, part RED-EM2-LEDGER-CHECKS-3: Red on main: tests/test_em2_ledger_checks.py. Train `green-main`. Your step's post: `red-em2-ledg-red-on-main-tests-test-em2-ledger-checks-3` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-em2-ledg-red-on-main-tests-test-em2-ledger-checks-3`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `em5`: `git clone -b em5 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin em5 && git checkout em5`).

## The task
Goal: `tests/test_em2_ledger_checks.py` fails on main at 965db236e, seen by a test run that reran it alone on the trunk. Make it pass on main again: find the commit that turned it red, fix the code (or the test when the test is what is wrong), and show it green alone and with the suites the fix touches. Never skip, disable or delete it to get green.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
RED-EM2-LEDGER-CHECKS-3: builds on RED-EM2-LEDGER-CHECKS-2; differs: main is red now because the owner's new rules R16 and R17 have no ledger check (I1 and I8 fail on the real ledger at 4298e0a1), not F99's behind-trunk refusal.
