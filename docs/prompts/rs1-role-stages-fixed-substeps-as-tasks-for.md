Board, part RS1: Role stages: fixed substeps as tasks for parts, the orchestrator and reviews. Train `know`. Your step's post: `rs1-role-stages-fixed-substeps-as-tasks-for` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post rs1-role-stages-fixed-substeps-as-tasks-for`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Every role's stages (resume.py ROLE_STAGES) get their fixed substeps as tasks, made at the session's start (the owner, 2026-12-10/11: "how come in a tasklist, the survey substeps (intent, etc.) isn't shown?" and "what about for an orchestrator, a clerk, and the reviewer?").
1. Part: Brief (start, resume, form at turn 1), Survey (the project's rules, the audit read by the part, never filled by a script, the restatement scan, the intent), Check (done, the outcome watch, /code-review on a shared module), Land (commit, push, end_session, the Done message). Build holds the post's items. Each substep done before the next stage; done names one skipped or out of order.
2. Orchestrator: its stages become tasks at takeover (orchestrator 3 made none on 2026-12-10); Takeover's substeps: claim, address, the shared checkout current with origin (it was 72 commits behind and cost an hour), the clerk only if kit.parts.clerk is on, its stage and step tasks; Handover: H2's gap check (W2j).
3. Review: Read, Survey the intent, Does the Done hold, Real-project check, Verdict, Record, Report, with their substeps. Clerk: none beyond its three stages.
4. A scripted audit fill marks no manual case, so it switched off every automatic review on 2026-12-10 (GC1, K1, PL, RED-CL28: no review): the audit read is a substep a script cannot tick.
Seen: CT1 and SL1, the first parts launched with stage tasks, opened the form at call 30 and filled the audit with a Python script (CT1 call 46, SL1 call 49).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
RS1: builds on S1j's stage tasks and start-by-role; adds what S1j left out: stage gates that refuse (intent before build), late items reaching the task list, the follow-up stage, hand-over by role and part sizing by land cost
