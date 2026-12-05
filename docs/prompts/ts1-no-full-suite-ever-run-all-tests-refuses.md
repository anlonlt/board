Board, part TS1: No full suite, ever: run_all_tests refuses --all and any run without --keep-going. Train `tests-cheap`. Your step's post: `ts1-no-full-suite-ever-run-all-tests-refuses` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ts1-no-full-suite-ever-run-all-tests-refuses`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "running a full test suite is punishable by death. The suite command doesn't work if keep going is not added to it. Ever."

1. scripts/run_all_tests.py refuses --all and --fresh (a full run), and refuses any run without --keep-going (--list stays a read); the refusal prints the command to use. land's own call (landing.py: --since --keep-going) keeps working.
2. Every test that encodes the old behaviour (stop at the first failure, --all, resume a full run: tests/test_run_all_tests.py, test_cl85_red_on_main, test_rm1_red_confirmed, test_cn1_canary, ...) is rewritten to the new rule; none skipped.
3. Every text that tells a session to run --all or a plain run (AGENTS.md step 1, kit/AGENTS*, guides, prompts, hooks, kit.py texts) says --keep-going and never --all; the WASTE hook counts a full run as a breach.
4. The owner's rule goes into the ledger with this step's test as its check.
Run only the suites you touch, with --keep-going. Never --all.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
