Board, part QU1: The queue orders and runs steps by map modules, commands and shared ground. Train `autonomy`. Your step's post: `qu1-the-queue-orders-and-runs-steps-by-map-m` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post qu1-the-queue-orders-and-runs-steps-by-map-m`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The queue orders and parallelises steps from the files their text names and the old map's areas (queue_facts, step_facts, config map.areas), not from MAP6's domain modules (.board/map/modules/<domain>.json) or the commands a step changes. Make step_facts read: the MAP6 modules whose anchors the step's files or text name (two open steps in one module run one after the other unless their anchors differ), the commands it adds or changes (two steps editing one command's code never run at once), and the shared ground the map marks (pipes, traps: hooks, landing, board data) which serialises. The concurrency cap per device stays. `kit.py queue` shows for each wait the module, command or pipe it shares. Tests: fixture modules where two steps on one anchor wait, two on different modules run together, and a hook-touching step runs alone.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
