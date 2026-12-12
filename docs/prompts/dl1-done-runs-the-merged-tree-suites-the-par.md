Board, part DL1: Done runs the merged-tree suites, the part fixes, land follows by itself and reruns only what changed. Train `landing`. Your step's post: `dl1-done-runs-the-merged-tree-suites-the-par` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post dl1-done-runs-the-merged-tree-suites-the-par`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch16`: `git clone -b orch16 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch16 && git checkout orch16`).

## The task
The owner, chat 2026-12-12: "There was literally discussion about done running relevant tests, part applying general fixing, and then automatically running land that tests only what changed between the two" (answers q-suites-back-in-done-on-the-branch-merged: Adopt; replaces D18). Cases: (1) `kit.py done <post>` merges origin/main into the branch and runs the suites the change reaches on that merged tree; a red one is NOT READY and names the suite, so the part fixes it with its context (D6). (2) When done says OK, land starts by itself for that step (no orchestrator hand-off), and the part's session waits for its result. (3) Land reruns only suites whose files changed between done's merged tree and the merged tree at land (D22 reuse), and says which it skipped and why. (4) The ledger: D18 rewritten to this rule (EM5: one rule per topic), its check updated. Each proved by a named test that can fail, plus one real step taken from done to landed this way. Code: kit/kitcore/landing.py, the done command, run_all_tests.py selection.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
GC1: GC1 took suites out of done and measured gates from land records; DL1 puts the merged-tree suites back in done and makes land start by itself, rerunning only what changed since done
