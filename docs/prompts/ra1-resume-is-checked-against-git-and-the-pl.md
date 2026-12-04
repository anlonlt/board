Board, part RA1: Resume is checked against git and the platform: what it says is true or it fails. Train `lean-start`. Your step's post: `ra1-resume-is-checked-against-git-and-the-pl` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ra1-resume-is-checked-against-git-and-the-pl`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. At every resume (and after each step complete/drop), compare each open step with git: its work already in origin/main -> closed by itself (or flagged), never 'stalled'. 2. Each 'red on main' entry is re-run cheaply or dated: a suite green on main closes its red step. 3. A test on the live board copy fails when resume lists a landed step as open. Owner, 2026-12-04: 'Is there any accountability check for commands like resume, to make sure it's showing the proper stuff?'

## What this step answers (the owner's words, or a review's)
- comment `chat 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments chat 2026-12-04 --out-dir /tmp/src`
