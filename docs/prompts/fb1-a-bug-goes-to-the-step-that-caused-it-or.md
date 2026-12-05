Board, part FB1: A bug goes to the step that caused it or the open bug step on its module, never a new part. Train `green-main`. Your step's post: `fb1-a-bug-goes-to-the-step-that-caused-it-or` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post fb1-a-bug-goes-to-the-step-that-caused-it-or`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "what process would there be to make sure that's the whole 17 parts that ended up being able to be integrated into one thing instead of wasting a bunch of credits with different parts that are actually just a bunch of bug fixes which should have been already fixed beforehand anyway doesn't end up sprawling into a bunch of parts chasing bugs."

## The rule this step builds
A bug never gets a part of its own when work already open or just landed can take it. At `step new --kind bug` (and `kit.py red`, which today opens a RED-* step per red suite):
1. The bug goes to the step whose change caused it: the step that last touched the failing file or test (git blame of the failing lines against the landed steps' commits) is reopened with the bug as a piece, and its part fixes it, never a new part.
2. If no single step caused it, it joins the open bug step on the same module (the map's modules), one bug step per module at a time; a second bug there becomes a piece of the first, refused as a new step.
3. Only a bug with no cause and no open step on its module gets a step, and it is a batch: it names every red and open bug in its module.
4. Before a step lands, every suite its files touch runs (CL85 already does on land); a bug found there is the landing step's, not a new step.

## Prove it on the real history
Replay the last 7 days of steps from the board and git: count how many bug steps (RED-*, fix, the 17 IA1 integrated) the rule would have folded, into which steps, and the sessions and tokens that would have saved (the usage ledger). A test per rule, each proved to fail under a break.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL83, CL85 and RM1 turned a red suite into a step and confirmed it; FB1 sends a bug back to the step that caused it or folds it into the open bug step on its module, and closes the leaks of the rules already set, so bugs stop becoming new parts.
