Board, part LS2: Redo counts come just in time, not at the top of resume. Train `lean-start`. Your step's post: `ls2-redo-counts-come-just-in-time-not-at-the` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ls2-redo-counts-come-just-in-time-not-at-the`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
CL89 prints this week's redo counts by cause at the top of every resume (53 redos, 29,680 min for orchestrator 4): history a taking-over session cannot act on. The owner: redo information should be just in time, shown when a command or call is being repeated. Done when: resume no longer opens with the redo block (kept behind a flag or command); when a session repeats the same command, launch or write that the redo log already counts for that cause (a relaunch of a step, a refused board write retried, a done refused again), the hook that sees the repeat shows that cause's count and remedy at that moment, once; and a repeated cause still becomes a step as CL89 does. Tests: a fixture where a second relaunch of one step shows the line, a first one does not, and resume has no redo block.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
