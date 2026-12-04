Board, part LG2: kit.py loop honours --board-url and the trunk-chase rule is tested on real history. Train `autonomy`. Your step's post: `lg2-kit-py-loop-honours-board-url-and-the-tr` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lg2-kit-py-loop-honours-board-url-and-the-tr`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. kit.py loop started the board on :8766 though --board-url named another: use the given board. 2. The 'trunk merged 3 times' rule was never run on a real project (shallow clone): test it on a history with real trunk merges.

## What this step answers (the owner's words, or a review's)
- comment `real-project run of LG1 on anlonlt/harmonize, 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments real-project run of LG1 on anlonlt/harmonize, 2026-12-04 --out-dir /tmp/src`
