Board, part G2F-CL72: CL72 on its goal: a hand-written write that completes another session's step passes the guard (a subagent is. Train `board-data`. Your step's post: `g2f-cl72-cl72-on-its-goal-a-hand-written-write-th` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post g2f-cl72-cl72-on-its-goal-a-hand-written-write-th`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `g2`: `git clone -b g2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin g2 && git checkout g2`).

## The task
G2 goal test (scripts/review/g2_goal_tests.py): CL72 does not meet its goal on real data.

Goal: "No session may do anything by hand" (narrowed by CL91, the owner's design, to one read rule and each session writing its own post)
Test: the guard, fed this session's real calls, a raw board list, and a hand-made 'complete' on another session's post
Data: 3 of 3 kit-printed calls of this session pass; a raw whole-board list refused; a hand-written 'complete' on another session's post (cl11) PASSES
Verdict: partly

Fix: a hand-written write that completes another session's step passes the guard (a subagent is refused the same write). Done when `python3 scripts/review/g2_goal_tests.py` says works for CL72.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
Repairs CL72/CL91: G2 found on the live board that a hand-written 'complete' on another session's post passes the guard. CL72 built the guard and CL91 narrowed it to reads; this step closes writes to another session's post.
