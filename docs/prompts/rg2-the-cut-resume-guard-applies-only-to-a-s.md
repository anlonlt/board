Board, part RG2: The cut-resume guard applies only to a session's first resume and hand-overs. Train `lean-start`. Your step's post: `rg2-the-cut-resume-guard-applies-only-to-a-s` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post rg2-the-cut-resume-guard-applies-only-to-a-s`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. kit_brief_guard.py refuses a resume cut by head/tail/grep or a redirect for every role and every run; the owner, 2026-12-04: it was only for truncated resumes at the start of an orchestrator session or a hand-over, and it keeps getting in the way. Refuse only the session's first resume (no stamp yet) and resume --role orchestrator at a takeover; later resumes may be piped. Test both.

## What this step answers (the owner's words, or a review's)
- comment `chat 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments chat 2026-12-04 --out-dir /tmp/src`
