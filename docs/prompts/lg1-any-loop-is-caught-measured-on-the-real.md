Board, part LG1: Any loop is caught, measured on the real loops first: the part stops, pushes and hands the decision to the orchestrator. Train `autonomy`. Your step's post: `lg1-any-loop-is-caught-measured-on-the-real` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lg1-any-loop-is-caught-measured-on-the-real`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Today there are two loop guards and neither was measured on real loops: the repeated-call breaker (kit/hooks/kit_activity.py, LOOP = 8 identical calls in a row, commit 309ba6ca, 11-25: one line to the session, nothing else) and NL1's done loop (done refused the same way twice: the part asks the orchestrator). First measure: collect the loops that actually happened (the redo log .board/memory/redo/, NL1/merge-loop comments and posts on the board, orchestrator stop comments such as orch3-map6-loop-stop-0352, git history of repeated merge-trunk/land commits, and past sessions' transcripts through list_events) and replay them against the old guards and the new one: say for each whether it would have fired and when. Then build one guard for any loop: the same call repeated, a cycle of calls whose inputs vary (pull, merge, push, retry; test reruns; a refused write retried; relaunches), the same refusal from any kit command. On detection the part stops, checkpoints and pushes its branch, and sends the orchestrator one line ("Loop: check post <id>") with the loop's kind and evidence in its post; the orchestrator decides from the kind, the other running sessions and what they touch (wait, rebase after another lands, hand to the owner, fix the kit). Bars: the new guard catches at least 90% of the measured real loops, at or before the point a person noticed; on 20 normal finished sessions it fires at most once; no model tokens in the detection.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
