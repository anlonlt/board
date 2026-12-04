Board, part LS3: A takeover reads only what changed since the last hand-over, not the whole board. Train `lean-start`. Your step's post: `ls3-a-takeover-reads-only-what-changed-since` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ls3-a-takeover-reads-only-what-changed-since`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. At a takeover, resume printed an Artifact query for every post since 2000-01-01 (no last-read time in a fresh container) and the new orchestrator read the whole board (1000 posts and every comment). Filter from the hand-over's time (the last orch*-handover comment or _orchestrator.handed_over_at), and from the git copy's newest updated_at for the rest. 2. Measure: the bytes and calls a takeover read costs before and after, on this repo's live board.

## What this step answers (the owner's words, or a review's)
- comment `orchestrator 6's takeover, 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments orchestrator 6's takeover, 2026-12-04 --out-dir /tmp/src`
