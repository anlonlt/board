Board, part LQ1: Lands never refuse each other and say their real cause. Train `landing`. Your step's post: `lq1-lands-never-refuse-each-other-and-say-th` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lq1-lands-never-refuse-each-other-and-say-th`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Lands never refuse each other, and a land says its real cause (the owner, 2026-12-10, in the orchestrator's chat: "didn't you fix that lands with a queue? Did you put it in instead of just telling me?"; earlier: "shouldn't priority be on what stops anything from merging or causes loops first ?").

Seen 2026-12-10 on penguin (cli): cleanup/BG2-prebake (one row in docs/CLEANUP-PLAN.md) was refused 4 times before it landed at 88e5d9026:
- twice "origin/main moved while it merged (nothing pushed): land again": another land, and the orchestrator's own `launch` (its prompt commit ff579d96f pushed to main), moved the trunk during the 10-min gate;
- once "the suites its changes touch did not run on the merged tree (exit 1)", while the runner had printed "tests/test_cl30_kit_scripts.py fails on ff579d96f too (rerun alone there 2 times): red on main, not this change's; the run goes on": `landing.py` (~line 440) reads only "  RED ON MAIN <suite>" and "  FAIL <suite>", so it missed the runner's own verdict and printed the wrong cause;
- its gate took 612 s for 20 suites (102 unchanged) for one docs line.
The orchestrator then chained lands by hand with shell wait loops: that is this step's job.

1. One land at a time per clone: a second `land` waits for the running one (a lock under .kit/run/, said in one line), never starts a gate that will be refused.
2. Main moved during the gate: land merges the new trunk again and reruns only the suites the new commits reach, then pushes; it says "land again" only when that second pass fails.
3. Land reads the runner's verdict as the runner prints it (red on main, flaky, owed): one parser shared with the runner, tested on the runner's real output lines.
4. `launch` never pushes to the trunk (CA5: its prompt goes on the step's branch); take CA5 from LD into this step.
5. Why 20 suites for a docs line: list what selected each (a suite that names CLEANUP-PLAN.md is a mention, not a dependency); a docs-only change runs only the suites that read that file.
Tests: two lands at once both land; a land whose trunk moved lands on the second pass; land prints the runner's red-on-main line as its cause.
Kit code (kit/kitcore/landing.py, scripts/run_all_tests.py): the baton (R26). First after TR: the owner put merge blockers first.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
