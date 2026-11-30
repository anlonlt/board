Board, part MAP1: Run water through the map: kit.py map flow walks the links from any point and runs their checks live. Train `map`. Your step's post: `map1-run-water-through-the-map-kit-py-map-flo` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post map1-run-water-through-the-map-kit-py-map-flo`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
The owner's metaphor (m1-owner-map-design, 2026-11-26): install codes the existing plumbing into a map script; each part verifies its stretch and adds what it built; then "even the dumbest model could just run water through the plumbing [...] the plumbing and pipes [...] will always spit out any of the things, links, or checks as a result." Today map.json holds 933 things, 692 links, 13 flags, and `kit.py map --check` reruns every link's check, but nothing lets an agent pour water in at one point: agents read Markdown cards instead.

1. `kit.py map flow <thing|file|route> [--to <thing>] [--depth N]` in scripts/kit_map.py and scripts/kit.py: from the starting point, follows the links in map.json (both directions), prints each thing and link on the path with its check, runs those checks live, and names the first link whose check fails (the leak). JSON with --json.
2. `kit.py map flow --ask "<question>"`: picks the starting things by name match on the question, then the same walk; prints at most one screen.
3. The resume and the part prompt point to `map flow` as the way in (not the cards); the cards stay for a person.
4. Tests in tests/test_map_flow.py on a fixture project: a walk from a UI file reaches the route, the schema and the table; a broken link (a renamed field) is named as the leak. Break: drop the live check run and the leak test fails.
5. Real case, read-only: on ~/french (or Harmonize), `map flow` from the round screen reaches the action route and flags the dropped `feuilles` field.

## What this step answers (the owner's words, or a review's)
- comment `m1-owner-map-design`: read it with `python3 -I .kit/board_cli.py get comments m1-owner-map-design --out-dir /tmp/src`

## What this does differently
M1 and M3: M1 built map.json (things, links, checks) and M3 keeps it current at Done; this adds the way in: an agent pours water at one point and gets the path and its live checks back.
