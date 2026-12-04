Board, part QU2: Shared registries can never conflict, and a new one a part adds is caught before it can. Train `autonomy`. Your step's post: `qu2-shared-registries-can-never-conflict-and` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post qu2-shared-registries-can-never-conflict-and`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Shared registries merge as plain text today and can conflict when two steps add an entry at the same spot: the commands list (COMMANDS in kit.py), the capability matrix (PLATFORM_RULES, CAPABILITY_AXES), .kit/config.json, the guides, and the two hand-kept copies .kit/kit.py and scripts/kit.py; only the redo logs (union), the ledger (kit-append) and the map's added entries (CL92) are safe. Make every registry conflict-free by design: one entry per file or a merge driver that merges entries as a set; scripts/kit.py generated from .kit/kit.py (or one removed), never edited by hand. And predict: done and the queue detect a new shared registry a part adds (a list or table that open steps would both append to) and refuse it until it is conflict-free the same way, and two open steps editing the same region of one file are serialised before they run (QU1 orders by modules; this predicts the merge). Tests: a simulation where two branches each add a command, a capability row, a config key and a guide line at once and both land with no conflict; a fixture where a part adds a new registry and done refuses it until it has its driver.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
