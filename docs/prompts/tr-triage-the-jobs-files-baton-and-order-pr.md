Board, part TR: Triage: the jobs' files, baton and order; pre-cleanup steps closed. Train `checks`. Your step's post: `tr-triage-the-jobs-files-baton-and-order-pr` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post tr-triage-the-jobs-files-baton-and-order-pr`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Triage the cleanup jobs (the owner, 2026-12-10, in the orchestrator's chat): "Add a job, first in the queue: triage. For each open job, compute the files and modules its rows name, plus what the module map links to them. Count file names inside quoted plan text as mentions, not as files touched. Add the baton and the plan's after/When lines. Set --after and which jobs can run together from those facts. Also close or hide every pre-cleanup step not in a job (CL69, RG1…), listing them first."

1. The open jobs: K1, K2 (running), W1j, W2j, R1j, R2j, B1j, B2j, S1j, PL, LD (docs/CLEANUP-PLAN.md § 0.4; each job's post holds its rows' full text). For each job: the files and modules its rows would touch, and what the module map (`kit.py carte`) links to them; a file name inside quoted plan text (a source, an audit doc, a past finding) is a mention, not a file touched; the Baton? column of its rows (§ 0.3) against R26's paths (scripts/kit.py, kit/kitcore/, kit/hook.py, kit/hooks/, install.py); and every after/before/When line of its rows in § 4.
2. From those facts: set each job's `after` (its post's `after` field: only what it builds on or shares a touched file with) and say which jobs can run together. The orchestrator's first guess and its reasons are comment `orch10-order-1040` under `_orchestrator`: check it, never copy it. Known gaps there: the queue holds R1j and R2j behind K2 because every job names CLEANUP-PLAN.md (a mention), and N1, N3, O2, V7b touch R26 paths though their rows say no baton.
3. The pre-cleanup steps: list every open step on the board that is in no job of § 0.4 (CL69, RG1, the RED-* reds, R3, R8, R9, CL74, CL75, RV1, EM4, the r1-antigravity posts, the open questions...), in your post first, each with where the plan puts it (Appendix F) or why it is left. Then close or hide each (`removed: true` with `superseded_by`, kept in git, as plan_to_board did; a red on main is rechecked with `kit.py step drop <post>` first).
4. Your result in your post: the facts table per job, the `after` you set and why, the jobs that can run together, the steps hidden. Board data only: no kit code changes (K2 holds the baton).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
