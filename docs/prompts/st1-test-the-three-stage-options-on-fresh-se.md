Board, part ST1: Test the three stage options on fresh sessions: token cost and steps followed. Train `lean-start`. Your step's post: `st1-test-the-three-stage-options-on-fresh-se` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post st1-test-the-three-stage-options-on-fresh-se`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 03:05, under q-ls4-how-should-a-stage-be-enforced-so-no: "Have all three been tested on a new session, to compare token cost, and actual following of steps ?" No: LS4 mapped them from transcripts and a tested model only. This step tests them.

## Done means
The three options from LS4's question, each built on a branch of this step only (nothing lands): A refuse and guide by hook (PreToolUse refuses a later stage's command, PostToolUse serves the next stage once its proof exists, scripts/part_stages.py as the model), B guide only (the same injections, no refusal), C refusals inside the kit commands only (no hook injection; resume as today). Plus D: today's kit, as the baseline. Each arm runs fresh part sessions on the same small real task (a fixed fixture step on a scratch board, identical for all arms), through `kit.py batch` with its canary (CN1): first 2 sessions per arm; if they hold, 4 more per arm. Measured per session from its transcript and the usage ledger: tokens in and out, tool calls, minutes, every stage it skipped or ran out of order (LS4's 8 stages and its skip list), done runs until OK, and whether the result passes the fixture's check. A table on the post: arm | sessions | median tokens | median tool calls | skips per session | done runs | passed. The question post gets the numbers, so his choice is made on them.

## What this step answers (the owner's words, or a review's)
- comment `c18pvyvn030mtdhtb55o`: read it with `python3 -I .kit/board_cli.py get comments c18pvyvn030mtdhtb55o --out-dir /tmp/src`

## What this does differently
LS4 mapped the stages and modelled the three options from transcripts; ST1 builds each option on its own branch and measures it on fresh part sessions (tokens, skips, done runs), which nothing in the train did.
