Board, part RED-CL28-BRIEF: Red on main: tests/test_cl28_brief.py. Train `green-main`. Your step's post: `red-cl28-bri-red-on-main-tests-test-cl28-brief-py` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-cl28-bri-red-on-main-tests-test-cl28-brief-py`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
tests/test_cl28_brief.py fails on main (a9823e476): test_the_owners_recent_decisions_only finds "The owner's decisions, last 3 days (0) none" though the fixture has an owner comment 2 hours old ("I thought we had already decided to close that train."). Fixture dates are relative, so a change on main stopped resume from counting it (look at what recently changed in how resume reads the owner's comments: `from`/author key, the decisions filter). It blocks every land (orch3-ledger-d8 waits on it).
Done when: `python3 scripts/run_all_tests.py --keep-going test_cl28_brief` passes on main, landed through `kit.py land`.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
RED-LR1-LEAN-RESUME-3: that one capped resume's trains section; this fixes the owner's-decisions section of resume, which now counts none from a 2-hour-old owner comment
