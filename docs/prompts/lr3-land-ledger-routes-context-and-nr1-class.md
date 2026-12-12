Board, part LR3: Land ledger-routes-context and nr1-class-fix: D26 refusal, NR1 class fix, RG1 router. Train `know`. Your step's post: `lr3-land-ledger-routes-context-and-nr1-class` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lr3-land-ledger-routes-context-and-nr1-class`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch15`: `git clone -b orch15 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch15 && git checkout orch15`).

## The task
Orphaned work found 2026-12-12 (orch15-branches-0442), the owner asked for useful branches sitting idle. Branch origin/ledger-routes-context (7 commits: `ledger decide` conflict refusal and one way forward (D26), NR1 class fix, RG1 memory router; 7 suites red per orch14) plus origin/nr1-class-fix tip 445e0fd0c (NR1: hooks don't judge words; owner turns become usage rows), not contained in ledger-routes-context. fix-ledger-conflict-refuse is fully inside ledger-routes-context (drop it).
Work: cut a branch from origin/main, merge both, resolve against what landed since (BW1b, MS1, the landing step's TR1/TR2), keep what main does not already have (check each piece with `git log origin/main --grep` and kit.py find first; drop what landed another way, say which), fix the reds, done.
Check: the suites the change reaches pass on the merged tree; a `ledger decide` that conflicts with an active entry is refused with the one way forward.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
S1j: S1j routes rules by role and theme; LR3 lands its orphaned branches (D26 refusal, NR1 fix, RG1 router) that never reached main.
