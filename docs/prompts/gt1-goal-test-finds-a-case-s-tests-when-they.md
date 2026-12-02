Board, part GT1: goal-test finds a case's tests when they exist (EM1's I8 missed). Train `enforced-memory`. Your step's post: `gt1-goal-test-finds-a-case-s-tests-when-they` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post gt1-goal-test-finds-a-case-s-tests-when-they`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch3`: `git clone -b orch3 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch3 && git checkout orch3`).

## The task
Goal: `kit.py goal-test` finds a [goal] case's tests when they exist.
1. EM1's I8 has test_I8_real_ledger_refuses_stale_board_copy_on_cl90_and_accepts_cl90_s_test in tests/test_em1_enforced_memory.py, but goal-test em1-a-memory-entry-is-closed-only-by-a-check says "no test named test_I8_" (goal_tests() in scripts/kit.py). Find why, fix, test with EM1's post as the real case.
2. Then run `kit.py done em1-a-memory-entry-is-closed-only-by-a-check` and say the result in your post (EM1 itself is not to be messaged).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
