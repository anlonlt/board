Board, part CL83: Main green in one step: every suite red on main (cl71 Saves, resume_attached_boards, cl30 under the runner) fixed together. Train `green-main`. Your step's post: `cl83-the-save-names-a-conflict-marked-file-ev` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl83-the-save-names-a-conflict-marked-file-ev`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Goal: tests/test_cl71_no_merge_friction.py Saves is green on main again (2 tests red since 00137990). CL71's rule: the save and the checkpoint refuse a file with conflict markers and name it. CL55 (00137990) made both skip entirely while a git merge is in progress, so a conflicted file is never named.
1. Decide one rule that keeps both intents: during a merge nothing is committed, but a file with markers is still named (the owner sees which file blocks); say the decision in the post.
2. CL86 deletes test_cl71_no_merge_friction (a partial fix's 8-minute suite, owner's rule 2026-11-29): write one short new test (under 30 s) for the agreed rule instead, seen fail under its break; CL55's merge-in-progress test still passes.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
