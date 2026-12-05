Board, part RM2: A red on main is filed only when main really fails: five false reds in one hour. Train `true-reds`. Your step's post: `rm2-a-red-on-main-is-filed-only-when-main-re` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post rm2-a-red-on-main-is-filed-only-when-main-re`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Five "red on main" steps were filed on 2026-12-05 between 04:40 and 05:12 (dy1_growing_data, ia1_integrated, lg2_loop_board_url, install_present_runtimes, cl54_prompt_from_post); every one passed on a clean origin/main worktree, alone, and through run_all_tests minutes later. RM1's recheck (MainCheck in scripts/run_all_tests.py: twice, alone, clean worktree, main_env) still filed them.

1. Find, from those five, what made MainCheck.red() say True when the suite passes on main (a shared /tmp or git worktree another process changed, the env, a part's container under load, a stale fetch): a test reproduces one false red.
2. A red step is filed only on a failure the recheck can show (its last lines on the post); a suite that passes when the step is dropped is never filed again by the same cause.
3. Measured on the real board: no false red in a day of parts' runs.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
