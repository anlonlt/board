Board, part GC1: Gates measured: a gate that costs more than it catches goes; any bug fix claimed atomically. Train `landing`. Your step's post: `gc1-gates-measured-a-gate-that-costs-more-th` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post gc1-gates-measured-a-gate-that-costs-more-th`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `worktree-par1-parallel-gates`: `git clone -b worktree-par1-parallel-gates https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin worktree-par1-parallel-gates && git checkout worktree-par1-parallel-gates`).

## The task
From post prop-board-first-and-gate-cost (owner, 2026-12-10), never queued. 1) Time from done to landed and refusals per land, from land records; a gate costing more than it catches is deleted. 2) Widen F1's flaky claim to any bug fix: push refs/kit/fix/<key> first, first push wins, a refused push names the holder and the session goes on. 3) Lands run side by side, done runs no suites (branch worktree-par1-parallel-gates). 4) find answers from an index (SQLite FTS), not a full scan. Bug fixes, before every feature.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
GC1 builds on MB and LQ1: it starts from branch worktree-par1-parallel-gates (done without suites, lands without the lock, find in one grep), finishes its tests, then adds land claims, the overlap-only re-merge, C1, the find index and branch deletion
