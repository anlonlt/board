Board, part LF1: BD1 and CN1 land: their branches take main and land. Train `board-data`, after `bd1-reconcile-and-save-never-put-back-an-old`. Your step's post: `lf1-bd1-and-cn1-land-their-branches-take-mai` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lf1-bd1-and-cn1-land-their-branches-take-mai`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
BD1 (branch bd1) and CN1 (branch cn1) are complete but land refuses both: conflict with main. cn1: scripts/run_all_tests.py (CN1 canary_order vs the main-recheck pending loop now on main: keep both behaviours), .board/map-added.json and BOARD-CARTE.md (deleted on main: generated, keep deleted). bd1: .board/map/modules/*.json, install.py, scripts/kit.py, tests/test_cl39_web_multi.py, tests/test_install_present_runtimes.py, tests/test_unified_hooks.py.
1. Merge origin/main into cn1, resolve, run the affected suites (run_all_tests.py), push cn1, then kit.py land cn1-every-batch-starts-with-a-canary-and-sto.
2. The same for bd1, then kit.py land bd1-reconcile-and-save-never-put-back-an-old.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
BD1: LF1 builds on BD1's finished fix and writes no new feature: it only merges main into branches bd1 and cn1, resolves their conflicts and lands them.
