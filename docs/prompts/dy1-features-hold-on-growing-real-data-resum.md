Board, part DY1: Features hold on growing real data: resume fits its budget by itself, a rule cannot enter the ledger without its check. Train `real-data`. Your step's post: `dy1-features-hold-on-growing-real-data-resum` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post dy1-features-hold-on-growing-real-data-resum`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch6`: `git clone -b orch6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch6 && git checkout orch6`).

## The task
The owner, 2026-12-04: "they use real data, but they don't actually work with real data, otherwise it would dynamically adjust always without turning red". Each feature whose goal test reads live data must hold as the data grows, by design, not by trimming data or raising a bar:
1. Resume fits its size budget by itself: when the live board grows, it folds the oldest and least useful lines (history, done steps, old questions) so the trains part stays under the bar, whatever the number of posts. Test: a board with 3x today's posts still prints under the bar, and every open step and question is still named.
2. A rule of his cannot enter the ledger without its check: the ledger write refuses an owner rule with `enforced_by: open` unless the same write names a check or a planned step (`kit.py ledger design ... --post`). Test: adding R16 with no check is refused; with a check it passes.
3. CL89's goal and every other goal test on real data: each red-on-main of this kind (test_lr1_lean_resume I3, test_em2_ledger_checks I1, test_red_em2_behind_trunk I1, test_g2f_cl89_redo_board I5) is fixed in the feature, and the step's check proves it by growing the real data (copy of the live board/ledger/log, doubled) and staying green.
Never: raise a bar, edit the live data to pass, or skip a test.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: the red-on-main steps fixed each symptom in place; DY1 changes the features so growing data cannot turn them red
