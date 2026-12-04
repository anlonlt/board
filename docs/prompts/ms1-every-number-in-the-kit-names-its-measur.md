Board, part MS1: Every number in the kit names its measurement; a guessed one is refused. Train `measured`. Your step's post: `ms1-every-number-in-the-kit-names-its-measur` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ms1-every-number-in-the-kit-names-its-measur`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. Inventory every limit, threshold and timer in scripts/kit.py, .kit/config.json, kit/hooks and tests (20,000-byte resume bar, 15 min brief age, 200-char messages, 3 trunk merges in 120 min, 380k hand-over, 12 steps a train, 4 days a train...), each with where its number comes from. 2. Each one gets a measurement on real data (this repo's board, sessions, git; harmonize) or is replaced by the signal it stood for. 3. A test fails when a limit in config or code has no 'measured:' source next to it. Owner, 2026-12-04: 'Is the principle applied generally to everything? It's been something I've been asking to be done quite often.'

## What this step answers (the owner's words, or a review's)
- comment `chat 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments chat 2026-12-04 --out-dir /tmp/src`
