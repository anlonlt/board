Board, part G2F-CL83: CL83 on its goal: a merge that conflicts in the kit's own files (.kit/kit.py) crashes the checkpoint with a . Train `green-main`. Your step's post: `g2f-cl83-cl83-on-its-goal-a-merge-that-conflicts` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post g2f-cl83-cl83-on-its-goal-a-merge-that-conflicts`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `g2`: `git clone -b g2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin g2 && git checkout g2`).

## The task
G2 goal test (scripts/review/g2_goal_tests.py): CL83 does not meet its goal on real data.

Goal: during a stopped merge nothing is committed and each file with markers is named (the owner sees which file blocks)
Test: every real branch merged with origin/main in a scratch clone, stopped on its conflict, then `kit.py checkpoint` there
Data: 11 real merges of origin/main stopped on a conflict; checkpoint committed in 0; named every conflicted file in 8 of 8 where it ran; crashed in 3 (the kit's own file holds the markers: cl79, cl80, wip/cl80)
Verdict: partly

Fix: a merge that conflicts in the kit's own files (.kit/kit.py) crashes the checkpoint with a SyntaxError instead of naming the files. Done when `python3 scripts/review/g2_goal_tests.py` says works for CL83.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
