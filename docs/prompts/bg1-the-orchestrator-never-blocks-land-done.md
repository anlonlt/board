Board, part BG1: The orchestrator never blocks: land, done and test runs go to the background, a hook refuses the foreground. Train `lean-start`. Your step's post: `bg1-the-orchestrator-never-blocks-land-done` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bg1-the-orchestrator-never-blocks-land-done`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch6`: `git clone -b orch6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch6 && git checkout orch6`).

## The task
The orchestrator stays available: a hook refuses, for the orchestrator role only, any foreground Bash call that runs `kit.py land`, `kit.py done`, `run_all_tests.py` or a test suite, and says the background form (run_in_background, result read on its notification). The guides (`kit.py guide done`, resume's "How you launch") print the background form. Check: a test feeds the hook a foreground `kit.py land X` from the orchestrator (refused) and the same with run_in_background (passes), and a part's foreground call (passes). Cause: orchestrator 6, 2026-12-04, ran land and the full suite in the foreground and missed the parts' messages twice; the owner: "Why isn't everything the orchestrator does run in the background so that it's always available?"

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: those make a part follow its stages; BG1 keeps the orchestrator free for the owner: every long call (done, land, test runs) goes to the background, refused by hook in the foreground, and resume says so.
