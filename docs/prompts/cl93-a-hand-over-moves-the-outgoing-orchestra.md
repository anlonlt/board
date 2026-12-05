Board, part CL93: A hand-over moves the outgoing orchestrator's parts to its successor. Train `takeover`. Your step's post: `cl93-a-hand-over-moves-the-outgoing-orchestra` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl93-a-hand-over-moves-the-outgoing-orchestra`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `cl93`: `git clone -b cl93 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin cl93 && git checkout cl93`).

## The task
1. After orchestrator 5 handed over, its claimed parts kept reporting to it (it was idle and had to forward each message): a takeover claims no part (CL49) and handover.py moves none. When handover.py starts the successor, every running post whose orchestrator is the outgoing one gets the successor's address, and each part is told once. 2. Test: two claimed parts, a hand-over, then both report to the new id. Owner, 2026-12-04: 'And why are you still receiving messages?'

## What this step answers (the owner's words, or a review's)
- comment `chat 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments chat 2026-12-04 --out-dir /tmp/src`

## What this does differently
CL49: claim moves one post by hand; CL93 makes the hand-over itself move every running part of the outgoing orchestrator to its successor, so no part keeps reporting to a dead orchestrator
