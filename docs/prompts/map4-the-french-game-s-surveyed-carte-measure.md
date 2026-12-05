Board, part MAP4: The French game's surveyed carte, measured on the owner's own requests. Train `map`, after `MAP2`. Your step's post: `map4-the-french-game-s-surveyed-carte-measure` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post map4-the-french-game-s-surveyed-carte-measure`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `map2`: `git clone -b map2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin map2 && git checkout map2`).

## The task
The French repo's game: M2's fixed brief wrote JEU-CARTE.md blind (it found the dropped `feuilles` field, 4 gestures with no screen, the measurement traps). Measure it the way MAP2 measured board: on the owner's own requests about the game.

1. A key written before any run from the owner's jeu frustrations (`.story/` issues, lessons, handovers, the audits): his original requests, each check one fact a plan must show (command, file or behaviour), in `scripts/map_ab_jeu_key.json` (board repo; no French content copied into this public repo: paths and facts only).
2. The harness runs on a copy of the French repo (attach `anlonlt/french`; trial folders hold no key and no carte but the arm's).
3. Blind A/B, Haiku, 3 runs per pair, canary first: the surveyed JEU-CARTE.md vs no map vs the owner's real `docs/JEU-CARTE.md` vs an oracle.
4. The result on this post; a run's French copy never committed anywhere.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
MAP2: MAP2 measured the carte on board's own requests; MAP4 measures the same A/B on another project, the French game, with a key written from the owner's own game frustrations before any run, so the carte's gain is shown off its home repo.
