Board, part RZ1: resume is short again: the trunk gap is counts, a shallow clone gives no false stamps. Train `know`. Your step's post: `rz1-resume-is-short-again-the-trunk-gap-is-c` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post rz1-resume-is-short-again-the-trunk-gap-is-c`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-12: "Why is resume so long now?" / "with the memory flow and principles and themes, resume should have gotten even shorter". A regression since LR1 (lean resume):

1. W2J piece H1 (kit/kitcore/trunk_gap.py, 2026-12-10) added "Work not on the trunk yet" with up to 15 unmerged branches and 15 open plan rows, and board_facts lists every complete-but-unlanded step at full length. Measured on the live board today: that one section was 111 of 318 lines. LR1's size test (tests/test_lr1_lean_resume.py, RESUME_MAX_BYTES 22008) covers only the trains and queue, not the whole orchestrator resume.
2. In a shallow clone (every fresh web container), the landed-stamp check (RA1) cannot see the merge commits and reports 85 steps' stamps as false and lists each of them; after a full fetch it is 26. Resume went 46 KB -> 30.5 KB from the fetch alone.

Fix (class fix, D27):
- resume deepens a shallow clone before the stamp check, or skips that check with one line saying so, never a false list;
- "Work not on the trunk yet" becomes counts plus the steps ready to land now (one line each); branches and plan rows are behind a command (`kit.py trunk-gap` or similar), named in one line;
- the whole `resume --role orchestrator` on the live board falls under RESUME_MAX_BYTES in LR1's test.
Tests that fail without the fix: a shallow clone fixture prints no false-stamp list; the full orchestrator resume on the real board stays under the cap.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: RZ1 shrinks resume's trunk-gap section to counts and stops the shallow-clone false-stamp list; LR1's cap then covers the whole orchestrator resume
