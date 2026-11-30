Board, part CL85: A suite red on main becomes a step at once, and land never turns main red. Train `green-main`. Your step's post: `cl85-a-suite-red-on-main-becomes-a-step-at-on` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl85-a-suite-red-on-main-becomes-a-step-at-on`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Goal: the owner, 2026-11-29: "If there's an error, why wouldn't the orchestrator automatically get a part that notices to fix it on first notice?" Today 5 suites were red on main and every part that met one said "pre-existing" and moved on (CL79 did it four times, re-running 30 suites each time); nothing made a step. Main went red because `land` runs only the step's own check.
1. `land` runs, on the merged tree, every suite the step's changes affect (run_all_tests.py's scoped selection) and refuses on a red one, naming it.
2. When run_all_tests.py sees a suite fail, it reruns that suite alone on origin/main; red there too: it says "red on main", does not stop the run on it, and records it on the board at once as a planned step with damage (one per suite, never a duplicate of an open one), so the orchestrator's queue has it.
3. The orchestrator's resume lists red-on-main steps first.
4. The owner's test rule (ledger decision 2026-11-29) holds at land: a step whose review said redirect lands no new suite; a suite over 10 minutes alone here is refused; a suite whose every test another suite already has is flagged.
5. Tests: a landing that breaks another suite is refused; a suite red on main becomes exactly one step and does not stop the run; a second sighting adds no second step; each seen fail under its break.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
