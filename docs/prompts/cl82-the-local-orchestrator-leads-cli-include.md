Board, part CL82: The local orchestrator leads, CLI included: the lease is claimed and renewed by resume, and its parts stay protected after it lapses. Train `takeover`. Your step's post: `cl82-the-local-orchestrator-leads-cli-include` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl82-the-local-orchestrator-leads-cli-include`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Goal: the owner's two-orchestrator rule works for every local orchestrator, Claude Code CLI included: "one of them is local (ex. CLI orchestrator), it and its board takes precedence and the web orchestrator just assigns tasks not already taken by the cli orchestrator, and posts and updates are just pushed to the git (and the artifact is updated only when no more parts are running or the CLI orchestrator signs out)" (owner to agy, 2026-11-27). 42ea6682 built a lease (board/leader.json on board-mirror, `kit.py leader`), reviewed 2026-11-29: redirect. Only the agy template claims the lease, nothing renews its 60-minute TTL, the guards ignore PLATFORM_RULES['leader_role'], a web session can claim "local", and sign-out only sets a flag nothing clears.

1. `kit.py resume --role orchestrator` claims or renews the lease whenever `_rule("leader_role") == "local"` (CLI and agy alike, no template step); the orchestrator's stop or end-session releases it; `leader claim` refuses where the row is not "local".
2. The web launch guard refuses a step sharing files with any running step whose runner is local, even after the lease expired (a crashed local orchestrator's parts stay protected); the guards read the leader_role row, not `mode == "create_session"` / `is_web()`.
3. Sign-out and "no local part runs" (counted from the board's running steps) trigger the web session's Artifact reconcile once, and the flag is cleared after it; a refused lease push no longer settles posts with `git pull -X ours` (only leader.json is rewritten).
4. Tests in tests/test_local_leader.py: a CLI resume writes a fresh lease; a web claim is refused; an expired lease with a running claude-cli step still refuses an overlapping web launch; web_takeover reads a real leader.json (not KIT_LOCAL_LEADER); the sync-due flag clears; each seen fail under its break.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL49/CL66: they keep each orchestrator's address and who a part reports to; CL82 decides which orchestrator leads the board (the local one, CLI included) by the lease 42ea6682 added, renewed by resume and keeping running local parts protected after it lapses. CL53/CL17: unrelated (checkout freshness, crashed parts).
