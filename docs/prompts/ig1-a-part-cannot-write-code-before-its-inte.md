Board, part IG1: A part cannot write code before its intent: a hook refuses the first edit, not done at the end. Train `enforced-memory`. Your step's post: `ig1-a-part-cannot-write-code-before-its-inte` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ig1-a-part-cannot-write-code-before-its-inte`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch6`: `git clone -b orch6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch6 && git checkout orch6`).

## The task
A part cannot write code before its intent is on its post. A PreToolUse hook (part role only) refuses Edit/Write/NotebookEdit and file-writing Bash on any file outside .kit/run, docs/prompts and the post form until the part's post carries an `intent` with a goal and cases (`kit.py intent <post>` ran), and says the one command to run. CL76 made the intent step but only checked it at `done` (check_intent compares the intent time with the first code commit), so a part could write all its code first and be refused at the end: SW3, 2026-12-04, wrote 1,270 lines at 12:56 and its intent at 12:57, then had to be redone. Tests: a part's Edit of scripts/kit.py with no intent is refused; after `kit.py intent` it passes; the orchestrator and a review are never refused; the form file is always writable.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: they check rules at done or in the ledger; IG1 blocks a part's first code edit until its intent exists
