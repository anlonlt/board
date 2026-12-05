Board, part M17: A session that ignores the say-it-once hook is logged by itself. Train `memory`. Your step's post: `m17-a-session-that-ignores-the-say-it-once-h` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post m17-a-session-that-ignores-the-say-it-once-h`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `m13`: `git clone -b m13 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin m13 && git checkout m13`).

## The task
The owner (chat, 2026-11-30): ignored hooks are logged automatically. Today the say-it-once Stop hook (kit_say_it_once.py) makes a session retry the turn when its closing message is too long, but writes nothing to the ledger: F59 had to be logged by hand.

1. Each time the Stop hook blocks a too-long closing message, it writes one ledger row (kit.py ledger fix: session, role, post, characters vs limit), at most one per turn, on Claude Code and on agy.
2. A cause seen twice becomes a step, as the redo log does (CL89).
3. Test: a non-owner turn ending in 2,293 characters adds one row; a single "·" adds none; an owner turn within its 600 characters adds none.

## What this step answers (the owner's words, or a review's)
- comment `F59`: read it with `python3 -I .kit/board_cli.py get comments F59 --out-dir /tmp/src`

## What this does differently
M19: M19 logs corrections said by the owner for every role; M17 logs a hook's own block, the say-it-once Stop hook refusing a too-long closing message, as one ledger row per turn with no one writing it by hand.
