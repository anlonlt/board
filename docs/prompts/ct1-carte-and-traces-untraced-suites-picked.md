Board, part CT1: Carte and traces: untraced suites picked by the call graph, tested-by in the carte, one store. Train `checks`. Your step's post: `ct1-carte-and-traces-untraced-suites-picked` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ct1-carte-and-traces-untraced-suites-picked`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner (2026-12-10): "And carte couldn't have been able to do this ? Or find index ?" Traces stay the truth for land's selection (what ran); carte and the find index complete them:
1. A suite with no trace yet is picked by the carte's static call graph from the changed functions, not by reading the suite's text (today 54 of 136 suites in K1's worktree were picked by reading).
2. The carte line of a module names the suites whose traces ran each of its functions ("tested by"), so Survey shows a part which suites cover what it will change.
3. The pass register (K1's kit-tests.json) and the traces live in the find index's SQLite store in git's common dir: one store, not two.
Done when: a fresh worktree's selection picks 0 suites by reading where the carte reaches them, `kit.py carte <module>` names its suites, and one store holds passes, traces and the find index.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
K1: K1 built the shared pass register; CT1 picks untraced suites by the carte's call graph, shows tested-by in the carte, and adds the memory router
