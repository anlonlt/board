Board, part M19: Any role's correction is logged and found work is planned before done. Train `memory`. Your step's post: `m19-any-role-s-correction-is-logged-and-foun` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post m19-any-role-s-correction-is-logged-and-foun`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `map2`: `git clone -b map2 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin map2 && git checkout map2`).

## The task
F82 (MAP2, 2026-12-02): a part found work (a better survey, the game's measure, the map readers, valves), wrote it in chat and in its post, and planned none of it until the owner asked; and nothing logged it, because the kit's two catches are for the orchestrator only: `kit/hooks/kit_owner_signal.py` logs the owner's corrections only when `_is_orchestrator` is true, and `promised_steps` (scripts/kit.py, M16) reads only the orchestrator's comments and only explicit promises ("I'll add a step").

1. The owner's corrections are logged for every role (part, review, clerk), with the role in the entry, in kit/hooks/kit_owner_signal.py.
2. Found work is caught where a part writes it: `done` reads the post's handoff, not_checked and body for work to do ("next:", "to do", "should", a step id or a part name not on the board) and refuses until each is a planned step (`kit.py step new`) or marked `| not a step: <why>`, in scripts/kit.py.
3. `promised_steps` reads every role's comments and posts, not only the orchestrator's.
4. Tests: a part's correction is logged; done refuses a handoff that names unplanned work and passes once it is planned; a part's promise in a comment is listed.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
M10: M10 counts fixes and the owner's rules, but only the orchestrator's hook logs his corrections; M19 logs them for every role and done refuses work a post names that is not a planned step
