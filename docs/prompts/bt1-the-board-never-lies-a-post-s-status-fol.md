Board, part BT1: The board never lies: a post's status follows the facts (on the trunk, session dead, running), written by the kit. Train `integrate`. Your step's post: `bt1-the-board-never-lies-a-post-s-status-fol` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bt1-the-board-never-lies-a-post-s-status-fol`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "the in-progress thing is completely unacceptable. The board needs to reflect the current state of work, otherwise what does the board serve? The goal isn't to lock the orchestrator up. The goal is to make sure the orchestrator makes sure that the board reflects what is actually happening. The board should not be slowing down the work, the board should not be limiting the work, the board should not be lying either."

## What was wrong (2026-12-05)
17 steps whose work IA1 put on main still read "in progress"; the queue counted them as running and refused EM3 and IA2; closing them needed each part's `done` fields, so the board blocked the work it should only show.

## Done means
A post's status follows the facts, written by the kit as they happen, never waiting on a ceremony: work on the trunk (any way: land, squash into another step, hand merge) -> complete and landed with that commit; a session ended or dead with its work not on the trunk -> stalled, with its branch; a running session -> in progress. Resume, the queue and the cards read that state; the queue never counts a step as running unless its session is alive. Check: on the real board, after this lands, `kit.py integrated` of every in-progress post shows none already on the trunk, and the queue lists no dead session as running. Tests per case, each proved to fail under a break. No new gate on the orchestrator.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
