Board, part OW1: A part writes only its own post: CL59 brought onto main, and a hook refuses every other board write. Train `board-writes`. Your step's post: `ow1-a-part-writes-only-its-own-post-cl59-bro` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ow1-a-part-writes-only-its-own-post-cl59-bro`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "How many times have we said they only write the new stuff they post - the post of their part. Why are they touching other stuff?" A part wrote 22 other posts and rewrote two of the orchestrator's comments (06:13-06:22). Nothing refuses it: kit_board_guard.py "never refuses a tool". CL59's work (commit 37f55ab8, tests/test_cl59_part_push.py) never reached main: it sits on branches bd1, bd2, bg1, bl1 and conflicts with today's scripts/kit.py.
1. Bring CL59's change onto today's main (rewrite it where kit.py moved; its tests pass).
2. A hook refuses any board write by a part (ArtifactData set/update/batch, board_cli set/update, a raw sqlite or file write of the board) to a document that is not its own post or a comment it creates under its own post; the refusal names the one allowed write.
3. Measured on today's transcript of that part (session_01AE1HGkNvEkdgYjnFzeqMx6): each of its 22 foreign writes is refused.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
BW1: BW1 split the fields each role writes; OW1 refuses any board write by a part outside its own post and brings CL59's never-landed push change onto main.
