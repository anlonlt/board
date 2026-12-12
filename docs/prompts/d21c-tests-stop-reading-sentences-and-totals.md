Board, part D21C: Tests stop reading sentences and totals: the most-red suites first, then the 1,444 fixed-text asserts. Train `landing`. Your step's post: `d21c-tests-stop-reading-sentences-and-totals` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post d21c-tests-stop-reading-sentences-and-totals`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch15`: `git clone -b orch15 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch15 && git checkout orch15`).

## The task
The owner, chat 2026-12-12: "Didn't we establish that tests don't rely on text or row numbers?" D21 says so and its lint only stops NEW fixed-text asserts; LD measured the backlog (comment ld-d21c-size): 1,444 asserts of a sentence in 187 of 236 test files, plus fixed counts. The suites red most often (test_em2_ledger_checks 11 times, test_install_present_runtimes 5, test_cl16_board_in_git 5, test_lg3, test_ia1, test_cl54 4 each) read data files or sentences.
Build, worst first: convert the suites in that red list first, then by count of fixed-text asserts: each asserts the facts its own case makes (a --json field, a file present, its own row present), never a sentence of output, a doc, the ledger, or a total. Commands the tests read get --json where missing. The baseline of remaining fixed-text asserts (one file per suite) shrinks with each converted suite and the lint refuses any growth.
Check: the lint's baseline count drops; each converted suite passes after an unrelated edit to the ledger, a doc, and a message wording (a test edits each and reruns that suite).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
MB: MB unblocked merges at land; D21C removes the fixed-text asserts that make suites go red after unrelated edits.
