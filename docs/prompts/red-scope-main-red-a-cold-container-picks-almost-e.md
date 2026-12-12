Board, part RED-SCOPE: Main red: a cold container picks almost every suite (mb, n6). Train `green-main`. Your step's post: `red-scope-main-red-a-cold-container-picks-almost-e` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post red-scope-main-red-a-cold-container-picks-almost-e`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch16`: `git clone -b orch16 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch16 && git checkout orch16`).

## The task
Red on main 9d5f6fd82: tests/test_mb_merge_blockers.py and tests/test_n6_function_level.py SinceCount.test_I1 ("130 of 253 suites picked for one function of kit/kitcore/redo.py", TS1). Every land in a fresh cloud container ran 195-235 of 238 suites (27 min) and was refused, so nothing lands. Bisect write-up: `git show origin/orch16:docs/history/scope-regression.md`.

Found: (1) kit/kitcore/callgraph.py:296-320: an attribute on an unknown object matches any def of that name in any module, and a file named by a string path counts as run as __main__ (253-257), so `run_all_tests.main` reaches install.py main -> ALLOW_RULES and scripts/kit.py reaches redo._redo_dir: the call graph is too coarse. (2) scripts/run_all_tests.py:597-621: warm at WARM_SHARE=0.5 traced but the over-reach cap fires at 1/3, so a half-warm store is red (52cd9e592 only moved the edge). (3) Pass records and traces live in .kit/run/find.sqlite and travel only on refs/kit/traces, which the cloud proxy refuses (403): every fresh container is cold. LD's 051430798 (traces on a branch) is not on main; take it from LD (cherry-pick, say so on LD's post) rather than redo it.

Cases: (a) on a cold clone, a one-function change to kit/kitcore/redo.py picks under a third of the suites, by a call graph that resolves an attribute only to the module actually imported; (b) the warm/cold threshold and the cap agree: no band where a correct store is red; (c) pass records and traces reach every fresh container from git (a branch or board-mirror file, never refs/kit), so a second container reuses passes (D22); (d) mb and n6 pass cold and warm. Each a named test that can fail, and one real cold-clone land showing the count. It lands first (D9): it unblocks every other land.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: CT1 and TS1 built the trace store and the over-reach check; this fixes their cold-container gap and the coarse call graph
