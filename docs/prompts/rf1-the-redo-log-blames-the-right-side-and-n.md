Board, part RF1: The redo log blames the right side and never goes silent. Train `redo-log`. Your step's post: `rf1-the-redo-log-blames-the-right-side-and-n` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post rf1-the-redo-log-blames-the-right-side-and-n`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. redo_fault: the board-down refusal is the kit's fault, not the part's. 2. Under /tmp the redo log wrote nothing and said nothing: detect a test board another way, say when a row is skipped. 3. Refused pushes no longer reach the log since 854a059d: log push redos where pushes now fail, or drop that cause.

## What this step answers (the owner's words, or a review's)
- comment `real-project run of CL89 on anlonlt/harmonize, 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments real-project run of CL89 on anlonlt/harmonize, 2026-12-04 --out-dir /tmp/src`
