Board, part PL1: Antigravity Web resumes the board on main: R1's fix landed, platforms told apart by capability. Train `platforms`. Your step's post: `pl1-antigravity-web-resumes-the-board-on-mai` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post pl1-antigravity-web-resumes-the-board-on-mai`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch3`: `git clone -b orch3 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch3 && git checkout orch3`).

## The task
Goal (the owner's): a session on Antigravity Web (or any cloud VM without the local board) resumes the board on main and writes its result back, with no hand workaround.
1. Land R1's adaptation (origin/part-r1-antigravity-web, f186217) on main, merged with today's main; drop what main already does another way.
2. Detect the platform by capability (host, board_io, repo_access, hooks, leader), as in MAP2V's comment r1-capability-taxonomy-20261202 on R1, instead of product names in PLATFORM_RULES; keep the matrix test green.
3. Goal test on real data: a fresh single-branch clone with no local board runs resume, form, a comment and done for a step, and the write reaches board-mirror.

## What this step answers (the owner's words, or a review's)
- comment `orch3-r1-why-no-intent-20261202`: read it with `python3 -I .kit/board_cli.py get comments orch3-r1-why-no-intent-20261202 --out-dir /tmp/src`
