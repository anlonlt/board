Board, part RM1: A red on main is confirmed on a clean main before it becomes a step, and closes itself when main is green. Train `redo-log`. Your step's post: `rm1-a-red-on-main-is-confirmed-on-a-clean-ma` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post rm1-a-red-on-main-is-confirmed-on-a-clean-ma`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. run_all_tests MainCheck reruns a failing suite once, in the part's env, beside other suites: a slow suite (cl16, ~85 s) flakes and files a red step. Confirm twice, alone, on a clean origin/main worktree before record_red. 2. An open red step whose suite passes on main closes itself (at resume or the next main check). 3. step drop's recheck says it is running the suite (up to 1800 s) instead of looking hung.

## What this step answers (the owner's words, or a review's)
- comment `queue helper report 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments queue helper report 2026-12-04 --out-dir /tmp/src`
