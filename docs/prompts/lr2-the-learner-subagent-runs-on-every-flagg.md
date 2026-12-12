Board, part LR2: The learner subagent runs on every flagged miss and turns it into a fix. Train `know`. Your step's post: `lr2-the-learner-subagent-runs-on-every-flagg` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lr2-the-learner-subagent-runs-on-every-flagg`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The learner subagent, designed 2026-12-12 and never built (owner, chat 2026-12-12: "when will the learner subagent run?"). Design: comment orch14-rs1-fu-audit point (2) and orch14-rs1-learner-split; DS1's post lists it under "Not done" (LR2's real case, orch14-ds1-lr2-case). DS1 shipped only breach counts per principle.

Build: (1) kit code flags a miss: a step whose landed work does not meet its post's intent (e.g. RS1: substeps exist in ROLE_STAGES but the brief still asks for stage tasks), a repeated failure (same refusal or redo cause 2+ times), an owner correction. (2) Only on a flag, a learner subagent (`.claude/agents/kit-learner.md`, model haiku or flash like kit-distiller) reads that session's transcript against its stages, writes why it was missed, rewrites the principle or the part's stage substeps (RS1's ROLE_STAGES), and opens the fix as an item of the open job that owns the area (R31), or a step if none. (3) It runs by itself: the orchestrator's resume prints the one Agent call when a flag is open (like DS1's "Grouping: a pass is due"), and IT1 reads its output.
First real case: RS1 (orchestrator 17's audit of its transcript goes on this post). Done when a flagged miss on the real board produces a learner report and a fix item without anyone asking, and a test shows no flag means no run.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
DS1: DS1 counts breaches per principle and groups rules; LR2 adds the learner that reads a flagged session's transcript and opens the fix
