Board, part EM6: The swear filter keeps the sentence whole, and the lessons count line points where they are. Train `enforced-memory`. Your step's post: `em6-the-swear-filter-keeps-the-sentence-whol` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post em6-the-swear-filter-keeps-the-sentence-whol`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
1. kit_owner_signal's expletive strip turns "for fuck's sake" into "for 's sake" and "damn it" into "..., it.": strip whole expletive phrases, keep the rest readable. 2. The enforced-lessons count line says "kit.py lessons lists them" but is printed by kit.py lessons itself: name the flag or command that shows them.

## What this step answers (the owner's words, or a review's)
- comment `real-project run of EM5 on harmonize, 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments real-project run of EM5 on harmonize, 2026-12-04 --out-dir /tmp/src`

## What this does differently
EM6: builds on EM5, which stopped bare swear words from being lessons; differs: it fixes how the expletive strip mangles sentences (whole phrases go, the rest stays readable) and makes the lessons count line name the flag that shows them.
