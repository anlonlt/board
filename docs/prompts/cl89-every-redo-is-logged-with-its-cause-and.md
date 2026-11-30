Board, part CL89: Every redo is logged with its cause and cost, a repeated cause becomes a step, and nobody asks the owner whether to push. Train `green-main`. Your step's post: `cl89-every-redo-is-logged-with-its-cause-and` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl89-every-redo-is-logged-with-its-cause-and`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-11-30: "Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens because of some stupid shit?" and "everything should always be pushed". Today: CL67 reran done 3 times for faults not its own, CL81 sat 1h20 with pushed work, CL83 chased a failure from the orchestrator's env, CL87 started blocked (ledger theme "redo").
1. A redo log the kit writes itself, in scripts/kit.py: each time a part runs done/sync/push again after a refusal, or a step is relaunched, a ledger row {step, what was redone, whose fault (its own, main red, another step, the orchestrator, the kit), minutes, tokens from the usage ledger}; resume shows the week's redo minutes and tokens by cause, first.
2. A redo of the same cause twice becomes a step automatically (the M10 count, on the redo rows).
3. No session ever asks the owner whether to push: the stop hook pushes (or names why it cannot), and a reply asking "should I push" is refused by the say-it-once hook; tests.
4. Tests on fixture sessions: a refused done then a passing one writes one row with its cause; break: drop the row write and the test fails.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
