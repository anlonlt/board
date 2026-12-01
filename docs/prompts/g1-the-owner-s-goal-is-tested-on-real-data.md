Board, part G1: The owner's goal is tested on real data before done, and land refuses a pending real run. Train `reviews`. Your step's post: `g1-the-owner-s-goal-is-tested-on-real-data` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post g1-the-owner-s-goal-is-tested-on-real-data`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `ccr-25b6e37b-i8aeo8`: `git clone -b ccr-25b6e37b-i8aeo8 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin ccr-25b6e37b-i8aeo8 && git checkout ccr-25b6e37b-i8aeo8`).

## The task
The owner (2026-12-01): "Isn't every part already supposed to extrapolate and extend the goals already? ... How is it possible it kept working to a shit direction with a shit map that doesn't reflect anything at all?" MAP2's blind test: with the map 23/51 checks (45%), without 29/43 (67%); MAP1, M1, M3 had passed done, real runs and reviews. Audit (comment orch-audit-real-20261201): 30 of 101 landed steps skipped their real-project run and never did it, 25 of them unreviewed.

1. A goal test, required: a step's intent names the owner's goal in his words (already) AND one case `goal:` that tests that goal itself on real data (the live board, this repo, Harmonize or the French repo; an agent doing one of the owner's real tasks when the step is for agents), never only a fixture the step built. `done` refuses without it, and refuses when that case's test runs only on files the step created.
2. Land refuses a step whose real-project run is still pending (`real_project` missing or 'pending'), unless the owner wrote `--anyway` on the post; the merge-all path (the owner's "merge everything") lists each step it lands without one, on the board, first.
3. `kit.py goal-test` (or reuse what exists: `kit.py commands`): runs a step's goal case and records pass/fail with the data it ran on, on the post.
4. Tests: a step whose only proof is a fixture it created is refused (stress: the fixture renamed to look real); land on a pending real run is refused; the owner's --anyway passes and is recorded.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
Builds on CL76 and CL80 (intent cases, tests named per case, a stress test that fails under breaks). They let every case run on a fixture the step built itself, which is how MAP1 passed; G1 adds a goal case on real data that done requires, and makes land refuse a pending real-project run.
