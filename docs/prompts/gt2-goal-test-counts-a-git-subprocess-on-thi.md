Board, part GT2: goal-test counts a git subprocess on this repo as reading real data. Train `enforced-memory`. Your step's post: `gt2-goal-test-counts-a-git-subprocess-on-thi` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post gt2-goal-test-counts-a-git-subprocess-on-thi`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. goal-test refuses a case whose test reads this repo's real git through git subprocesses (clone --shared, cat-file): it does not count those as reading real data. Count a git subprocess run on ROOT (or a clone --shared of it) as reading this repo. 2. A test: a case that reads real git only through a subprocess passes; a fixture-only case still fails. The loop-guard step on branch lg2 waits on this to finish its done.

## What this step answers (the owner's words, or a review's)
- comment `a part's done refusal, 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments a part's done refusal, 2026-12-04 --out-dir /tmp/src`

## What this does differently
GT2: builds on EM1, which closes a theme only on a check proved against real code; differs: it makes goal-test count a git subprocess on this repo (or a clone --shared of it) as reading real data, with a test that a fixture-only case still fails.
