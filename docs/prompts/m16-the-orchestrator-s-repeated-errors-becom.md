Board, part M16: The orchestrator's repeated errors become kit refusals: stray ids, missing --after, overwritten real_project, steps promised and not added. Train `memory`. Your step's post: `m16-the-orchestrator-s-repeated-errors-becom` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post m16-the-orchestrator-s-repeated-errors-becom`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Context: repo anlonlt/board, base origin/main (fetch first), the part's own branch from the launch. Runs on: local Claude Code CLI on the owner's Chromebook; the checks apply to the orchestrator on every platform (computer CLI, agy, Claude Code web). Done: each fix below replayed on a fixture board and seen refused by the kit, run by an agent; never the owner's approval.

Goal: design step for ledger theme "orchestrator-error" (F27-F32, F44, F45: fixed 8 times by review, nothing enforces it). Turn the repeated ones into kit refusals, not guide text:
1. A board write to a post id that `step new` did not return or that does not exist is refused (F32, F45: stray duplicate ids from guessed ids).
2. `step new` for a task whose words name a running step's numbers or output without `--after` is flagged (F27).
3. An orchestrator overwriting a non-empty `real_project` with a different result is refused unless it names why (F28).
4. A step an orchestrator says it will add (in a comment or post) that does not exist as a step within its turn is listed by `resume` (F30, F44).
F29 (answered another orchestrator's question) and F31 (started without source_url): say in the post whether CL66 / an existing check covers them; if not, a piece each.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
M10 and M11: they count fix kinds and refuse raw board reads; this turns the orchestrator's own repeated errors (stray ids, missing --after, overwritten real_project, promised steps not added) into kit refusals.
