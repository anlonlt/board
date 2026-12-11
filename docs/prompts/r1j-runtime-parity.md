Board, part R1j: Runtime parity. Train `platforms`. Your step's post: `r1j-runtime-parity` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post r1j-runtime-parity`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. N1: A runtime's question tool becomes a question post (AskUserQuestion; agy's ask)
2. N2: Antigravity's plan and walkthrough files become `form` and the done report
3. N3: A wakeup or a scheduled task becomes a Default post with its due time
4. O2: The connector deny is part of install and surveyed by step 0, in every project
5. O5: Parity: a feature on one platform has its equivalent on the others, checked
6. O7: Appendix F's two features get rows: where a step runs, suggested; a long test run sent to `web`

> **N1** (author Claude Code, verifier Antigravity, todo)
> - **N1 A question asked with a runtime's question tool becomes a question post.** A background part cannot show
>   a dialog: today its question is written by hand or dies with the session. On `AskUserQuestion` (Claude Code), the
>   hook files a `question` post under the step: the question, its options as the post's choices, the first
>   "(Recommended)" one as the Default with its due time (DESIGN-PRINCIPLES § 12), and the step `waits_on` it. The owner's
>   tap answers it on any device; the answer reaches the session if it lives, else the step's next session through its
>   brief. Tests: a question with 3 options is one post with 3 choices and a Default; an answer reaches a dead session's
>   successor; no post for a question an interactive session answered in its own dialog (the answer is recorded once).
>
> **N2** (author Antigravity, verifier Claude Code, todo)
> - **N2 Antigravity's plan and walkthrough become the step's `form` and done report.** Antigravity keeps its own
>   `implementation_plan.md`, task list and `walkthrough.md` under `~/.gemini/antigravity-cli/brain/<conversation>/`,
>   out of every other session's reach. When an `agy` part writes them, the plan's goal, steps and checks are written
>   into the step's `form` (V1a's plan: Items in order with their cases), and the walkthrough into the done report;
>   `done` reads them from the post, as for any part. Tests: a fixture brain folder's plan becomes `form` Items; its
>   walkthrough fills the report; nothing is copied twice when both the file and `form` change.
>   - **Claude Code's plan mode: never for a part** (seen 2026-12-10, PR #12's session; the owner: "the whole point is
>     running things automatically"). Plan mode writes its plan to `~/.claude/plans/<name>.md`, and `ExitPlanMode`
>     stops for the owner's approval, showing him the whole document; it proposes no task-list change. A part never
>     waits on him: `create_session` itself warns that `permission_mode: "plan"` "BLOCKS waiting for human approval"
>     and is not for unattended sessions. So a part never enters plan mode; it writes its ordered plan straight into its
>     post's `form` (V1a). Only when the owner drives a session himself and puts it in plan mode may its approved plan
>     fill that step's `form` (a case of `task_sync`'s PostToolUse on `ExitPlanMode`, no new hook). The guard refuses
>     `permission_mode: "plan"` on a part's or clerk's `create_session`. Tests: that refusal; an approved plan file
>     becomes `form` Items only in an owner-driven session.
>
> **N3** (author Claude Code, verifier Antigravity, todo)
> - **N3 A wakeup or a scheduled task becomes a Default post with its due time.** `ScheduleWakeup` and `CronCreate`
>   (and agy's scheduled work) live in the session that set them: a crash, a compaction or a hand-over loses them. The
>   hook writes each as a `Default` post (it applies by itself at its due time, § 12) under the step or `_orchestrator`:
>   what it will do, when, and the session that owns it. `resume` lists the ones due; a session that takes over re-arms
>   the ones whose owner is gone. Tests: a wakeup is one Default post with its time; a takeover's brief names an orphaned
>   one; a cancelled one closes its post.
>
> **O2** (author Claude Code, verifier Antigravity on `cli`, `agy`, todo)
> - **O2 The connector deny in install and step 0** ("shouldn't the connector deny be part of the install process,
>     surveyed in step 0?", 2026-11-26): only this repo's `.claude/settings.json` has `deniedMcpServers` (`302a97da7`).
>     Step 0 surveys the connectors a project must not use (P5.1b's routes list them); install writes the deny into the
>     project's settings for every runtime that reads one; Harmonize gets it at its next `--update`.
>
> **O5** (author Claude Code, verifier Antigravity, todo)
> - **O5 Parity across platforms** ("i can't have something that works somewhere with no equivalent somewhere else",
>     2026-11-21/22): the MCP Link Reader exists only on the web Artifact (`kit/claude/artifact_ui.js:188`). A table of
>     the kit's user-facing features by platform, built from the code, and a test that refuses a feature on one platform
>     with neither an equivalent nor a recorded reason elsewhere.
>
> **O7** (author Claude Code, verifier Antigravity, todo)
> - **O7 Appendix F's two features get rows:** "suggest where a step runs" (C200) and "send long tests to web" (C291)
>     wait "for P4.4" in Appendix F; P4.4 is done and neither has a row or a test.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
