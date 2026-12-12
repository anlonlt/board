Board, part LF2: One file per entry for the ledger, themes, map, usage and redo records. Train `know`. Your step's post: `lf2-one-file-per-entry-for-the-ledger-themes` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lf2-one-file-per-entry-for-the-ledger-themes`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch15`: `git clone -b orch15 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch15 && git checkout orch15`).

## The task
The owner, chat 2026-12-12 (orch14-ds1-ledger-files, item LF2 of DS1, which landed without it): every file many sessions write at once (ledger, themes, map, usage, redo records) becomes one file per entry, like posts and comments in git, and a script prints the ledger as today for any session. Why: two sessions took the same id (D28 on ledger-d24 and orch14's), lines of one file clash on merge (CL92 only merges append-only conflicts), and tests that read these files went red at land after unrelated edits (the owner, 2026-12-12: "why are data files being problematic? ... files meant to be modified ... are transformed into a format that allows for this").
Build: entry id unique by itself (date and session, like comment ids); the short D/R number is given at land, never by the writer; theme membership is a field on the entry, not a line in themes.md; `kit.py ledger show` and every reader read the directory. Migrate the existing files in the same change (R27: a move first, then the change). Re-point every ledger entry's enforced_by that names the old files (R33). Then write D28 (one file per entry) back into the ledger with this step's test as its check.
Check: two branches each add a rule and a theme member, both land with no conflict and both show in `ledger show`; a test that reads the ledger checks only its own entry (D21).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
DS1: DS1 grouped the ledger into themes and principles; LF2 changes how each entry is stored so many sessions write it without clashes.
