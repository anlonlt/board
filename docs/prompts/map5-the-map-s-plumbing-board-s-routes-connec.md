Board, part MAP5: The map's plumbing: board's routes, connected map-added, flow on a command file. Train `map`, after `MAP2`. Your step's post: `map5-the-map-s-plumbing-board-s-routes-connec` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post map5-the-map-s-plumbing-board-s-routes-connec`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `map2`: `git clone -b map2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin map2 && git checkout map2`).

## The task
MAP2V (agy, 2026-12-02) and MAP2 left these in the map's plumbing.

1. Board's own routes on the map: `kit.py map` finds 0 routes on board though `kit/board/board_server.py` serves dozens of `/_api/` routes; read its path branches so the join checks (dropped fields, writes with no auth, uncalled handlers) cover board itself.
2. `.board/map-added.json` as connected pipes: each added thing names `from -> to` links with their check, not a flat file list; `done` refuses a thing with no link.
3. `kit.py map flow <file> --flows` says NO FLOW for a file with subcommands (`scripts/kit.py`): it lists that file's commands instead.
4. Tests for each, in tests/test_map.py and tests/test_map_flow.py.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
