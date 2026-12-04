Board, part CN1: Every batch starts with a canary and stops itself when broken. Train `canary`. Your step's post: `cn1-every-batch-starts-with-a-canary-and-sto` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cn1-every-batch-starts-with-a-canary-and-sto`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `map2`: `git clone -b map2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin map2 && git checkout map2`).

## The task
The owner (2026-12-02, after MAP2 run 8 wasted 144 sessions): "That should come standard in board". Every batch a session starts (fresh agent sessions, sub-agents, A/B trials, a test run over many suites) proves itself on its first items before it spends the rest.

1. A kit command every batch goes through (`kit.py batch` or a module the harnesses import): it runs one item per kind first (one per arm, one per agent brief), checks each against the batch's own expectations (no error, outputs present where the batch says, no flag raised, a reviewer-visible sample of what each touched) and stops with what it saw; then it runs the rest, stopping again when errors or flags pass a threshold after the first N.
2. The A/B harness (`scripts/map_ab.py`, its `early_check`) and the device test queue use it.
3. A guard refuses a session that starts a loop of `claude -p` sessions or more than 3 sub-agents at once without the canary, naming the command to use.
4. Tests: a batch whose first item is broken stops after it; a sound one runs to the end; the guard refuses the raw loop.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
