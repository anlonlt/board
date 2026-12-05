Board, part R9: A new step is compared with every open and running step by what it is about, not only by names: a close match needs --after or a stated reason. Train `runners`. Your step's post: `r9-a-new-step-is-compared-with-every-open-a` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post r9-a-new-step-is-compared-with-every-open-a`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
R6 ranks a new step against open ones only by explicit links (one names the other, `after`, a shared file). On 2026-11-27 the orchestrator planned CL75 (review only what a test cannot judge) and CL74 (a part starts its own review) while M14 (the ledger says what each review found) was running; CL75 needs M14's numbers, nothing linked them, the queue put CL75 at "start now", and the owner caught it. `kit.py launch` already refuses until a step says how it differs from the train's DONE steps; nothing does that against OPEN and RUNNING steps of every train.

Change: `kit.py step new` (and the TaskCreate hook) compares the new task with every open and running step on every train (title, task, goal: the content words they share, weighted by rarity across posts) and, for each close match, refuses until the planner records one of: `--after <PART>` (it builds on it), or `--independent <PART> "<why, 30+ chars>"` (recorded on the post). `kit.py launch` re-runs the comparison for steps planned before this check. Resume shows each recorded independence once, so the owner can see the call.

Check: replay today's case: with M14 open, planning CL75's task is refused naming M14; with `--after M14` it goes in and the queue puts it after M14; an unrelated task (a board-page colour) passes with no match. Fails on main.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
R6: R6 re-ranks the queue and keeps same-file steps apart by the files they name; R9 compares a NEW step with every open and running step by what it is about (its task text), so a near-duplicate is caught before it is planned, not only when files overlap.
