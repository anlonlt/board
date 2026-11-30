Board, part CL81: A part is refused only for work it took from another step, never for its own. Train `reviews`, after `CL78`. Your step's post: `cl81-a-part-is-refused-only-for-work-it-took` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl81-a-part-is-refused-only-for-work-it-took`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Context: repo anlonlt/board, base origin/main (0c13c93b or newer; fetch first), the part's own branch from the launch. Runs on: local Claude Code CLI on the owner's Chromebook (2.7 GB, no swap). The rule changes pre-push and `kit.py done` on every platform (computer CLI, agy, Claude Code web). Done is measured by the fixture cases below, each seen fail under its break.

Goal: a part is refused only for work it TOOK from another open step, never for its own. Review CR-cl78-posthoc: `carried()` (kit/landing.py:589) intersects commits both ways, so when B merged A or branched off A, A is refused naming its own commit; a cherry-picked copy passes; nothing tests it.

1. `carried()` counts only commits the branch took in: a merge's second parent, or commits above its fork point from the trunk that belong to another step's branch. Same function serves pre-push and done.
2. Tests in tests/test_landing.py: the task's three cases (A merges open B: refused; A merges only main: passes; A built on B after B landed: passes), plus B merged A then A pushes (passes), B branched off A (A passes), and B's commit cherry-picked into A (decide and say: refused or allowed, with why). Each with a break that makes it fail.
3. Remove the duplicate `## F20` CL78 added at .board/memory/ledger.md (F20 already exists earlier).
4. Do not change `check_trunk_merged()` (it merges the trunk and runs the whole check in every done, up to 900 s); write its cost on this machine (measured) in the post for the owner to weigh.
Do not touch check_intent or `_written_here` (other steps run there).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL78: builds on its carried() guard; CL78 intersected commits both ways and refused the part whose work was taken, CL81 counts only commits the branch took in, with tests. CL76: unrelated (intent gate), not touched.
