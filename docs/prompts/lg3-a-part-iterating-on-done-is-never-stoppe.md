Board, part LG3: A part iterating on done is never stopped as a loop, and done fills its own breaks. Train `no-loops`. Your step's post: `lg3-a-part-iterating-on-done-is-never-stoppe` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lg3-a-part-iterating-on-done-is-never-stoppe`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch6`: `git clone -b orch6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch6 && git checkout orch6`).

## The task
The owner, 2026-12-04: "why is every single session running into a loop?" Measured today: RF1, RG2, RED-EM2-3, GT2, SW2, EM6, BD2, MS1, RED-LR1-3, SW3, RED-BOARD-TOKEN all stopped on loops. Two causes, both the kit's:
1. The loop guard's "refused again" stops a part after 3 done refusals "for changing reasons", even when the part edited code between each and each refusal was a new item. That is done working as designed, not a loop. Fix: a done refusal counts toward a loop only when the same refusal item comes back after an edit that was meant to fix it; changing items with edits between never stop the part.
2. done refuses "breaks: <part> is in this checkout with no merge commit of its own, write revert <the commit it started from>" on nearly every web part. The kit knows the start commit (launch records it): done computes `breaks` itself and never asks.
3. The false trunk chase (other branches' merges on a stale origin/main) is fixed on main (011fa3b1); its test stays.
Tests: replay today's real loop records (.kit/run/loop, the posts' loop evidence): RF1/SW2/GT2/EM6/MS1 sequences raise no loop; the same refusal after a fixing edit still does. A web part with no merge commit gets breaks filled from its launch commit.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
LG1: built the guard; LG3 stops it firing on normal done iterations and removes the breaks refusal every web part hits
