Board, part CU1: One pass: main green again, the five live-data reds and the intent gate. Train `one-pass`. Your step's post: `cu1-one-pass-main-green-again-the-five-live` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cu1-one-pass-main-green-again-the-five-live`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
The owner, 2026-12-04 (chat with orchestrator 6, comment orch6-one-pass-1342): one clean pass on every problem at once costs less than many small fix parts. This part replaces the five red-on-main steps below; work from main (origin/main), never from orch6.

Red on main now (checked by orchestrator 7 on origin/main afdc8578, 17:55 UTC); every failing test reads the live board, ledger or redo log:
1. tests/test_em2_ledger_checks.py: I1 (R16 names no check) and I8. The designs for R16, R17 (on this post's predecessor RED-EM2-LEDGER-CHECKS-3) and R18 (on DY1) are recorded with no check yet: write each check (a test that fails under a break) and record it with `kit.py ledger`.
2. tests/test_red_em2_behind_trunk.py: I1, I4 and its stress test (same cause as 1: the real ledger fails EM2).
3. tests/test_g2f_cl89_redo_board.py: I5 and its stress test: on the real redo log, 2 causes hit twice have no step (its own: loop: refused again x7; its own: loop: trunk chase x2), and refused board writes are filed as conflicts with the trunk. Fix the filing and give each cause its step (LG3 and LG2 cover them: link them).
4. tests/test_cl64_web_liveness.py: I8 and its stress test on the live board (StopIteration: no web part found when every part is archived). A board with no running web part must pass.
5. tests/test_cb1_claim_batch.py: I6 on the real board (the running list differs as steps open and close). The test must hold as the board's data grows (DY1's rule: no bar raised, no data trimmed).
6. The intent gate (IG1's piece): date a step's intent from its first intent call, a refused one included (SW3: save-hook checkpoint 12:56:45 between a refused call and the accepted 12:57:15). Then SW3 (branch sw3, already merged onto main by its end_session) passes done.

Finish: `python3 scripts/run_all_tests.py --all` shows 0 failed on main, then done.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
