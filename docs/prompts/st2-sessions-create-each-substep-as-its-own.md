Board, part ST2: Sessions create each substep as its own task at turn 1, not one task per stage. Train `know`. Your step's post: `st2-sessions-create-each-substep-as-its-own` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post st2-sessions-create-each-substep-as-its-own`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-12: "how come sessions are still loading stages as tasks instead of their substeps as individual tasks?" RS1 (landed by his order, 059c0be32) was to make each role's fixed substeps tasks at the session's start. The brief still says what V1a said (kit/kitcore/resume.py:169): "first: one TaskCreate per stage ... after each stage, its substeps, one TaskCreate each". So sessions make the stage tasks and the substeps never appear (orchestrator 17 made neither today). Seen live in today's orchestrator resume, "## Your stages".

Fix the class at its shared code path (resume.py's stage line, for every role: part, orchestrator, review, clerk): the brief lists the substeps themselves as the tasks to create at turn 1, one TaskCreate each, in order, with metadata {"stage", "substep"}; a stage is a group label in that metadata, not a task of its own. The task hook (kit/hooks/task_sync.py) accepts a substep task as setting the post's stage. Test that fails without the fix: the part and orchestrator briefs name every substep of ROLE_STAGES as a task to create first and ask for no stage-only task; a session's first TaskCreate of a substep sets its stage.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
RS1: RS1 added the substeps but its brief still asks for one task per stage first; ST2 makes the substeps themselves the tasks at turn 1
