Board, part MAP6: The map is one whole made of domain modules that parts update, anchored by name, rendered on demand. Train `map`. Your step's post: `map6-the-map-is-one-whole-made-of-domain-modu` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post map6-the-map-is-one-whole-made-of-domain-modu`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `ccr-f2605c3a-g6czv5`: `git clone -b ccr-f2605c3a-g6czv5 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin ccr-f2605c3a-g6czv5 && git checkout ccr-f2605c3a-g6czv5`).

## The task
The owner, 2026-12-04: the map stays one whole, but modular, so each part updates the map for what it worked on; it is code that hooks itself to the code by name, never a committed Markdown file whose line numbers go stale. Gemini's audit (comment map2v-agy-audit-20261202 on MAP2V) and its two guardrails, which the owner accepted: modules by stable domain, not one per part; semantic content, not a command dump.

1. Modules: `.board/map/modules/<domain>.json`, 10 to 20 stable domains (e.g. part-lifecycle, board-store, comments-clerk, board-ui, install-config, test-runner, runners, memory, landing). Each holds: entries (an owner's symptom or request -> the anchors to read), pipes (from -> to, kind, a live check), traps (symptom -> cause -> the guard test), known-false (claims not to cite). Every anchor is a name, never a line number: `file::function`, `cmd:kit.py <sub>`, `route:/_api/...`, `test:<file>::<name>`.
2. `kit.py map` resolves each anchor to its live file and line when read, and renders the whole map (under ~200 lines) on demand. The rendered view is never committed. `kit.py map --check <domain>` fails only when an anchor names something that no longer exists, never because lines moved.
3. Fold the 46 pieces of `.board/map-added.json` into the domain modules (each piece in the domain it belongs to, its links as pipes), then remove `map-added.json` and its merge driver.
4. Remove `BOARD-CARTE.md`, `scripts/carte_du_board.py`, `tests/test_carte_du_board.py`, and the bag-of-words flow scraper (`flows.json`, the `--flows`/`--ask` path of `kit_map.py`). Keep the cross-layer join checker (dropped fields, missing CSRF, never-read, uncalled routes) that found the French game's bugs. Guides that point to BOARD-CARTE.md or `map flow` point to `kit.py map`.
5. A part that changes something a module names updates that module in its own commit. `done` adds one thing only: `kit.py map --check` on the modules the part's commits touched. No other gate is added to done.

Proof: moving lines in scripts/kit.py leaves every module's check green; renaming a function a module names makes that module's check fail and no other; two branches editing two different modules merge with no conflict.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
MAP5: keeps its checked pipes and board's routes, but moves them from one flat map-added.json into domain modules anchored by name. MAP2: replaces the committed BOARD-CARTE.md (line numbers, regenerated whole, conflicts on every commit) with a view rendered on demand. MAP1: keeps walking the map, drops the bag-of-words flow scraper Gemini found unhelpful.
