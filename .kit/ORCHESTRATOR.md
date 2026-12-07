# Board: the orchestrator's guide (short, agy on a computer)

The orchestrator is one `agy` session that launches subagents ("parts") in shared git worktrees, relays what the owner decides, checks each Done, and hands over (or compacts) before its context grows too large. Everything it carries is paid again on each of its later turns, so **it reads little and points a lot**.

## 1. Start
Your prompt is one command, `python3 -I .kit/kit.py resume --role orchestrator` (this file is a reference, not a reading list): you ensure the local board server (`.kit/board_server.py`) is running as a daemon, write your conversation ID into `_orchestrator` (the one place it lives: the clerk and the page find you there; a successor rewrites it), check the "Where we are" card and its trains with `kit.py cards` (the board server builds them; one line back, so the list of posts stays out of your context), and post the welcome under `_orchestrator` once. Keep a `schedule(DurationSeconds=1800, ...)` timer while parts run.

## 2. A part
- Plan a step with `python3 -I .kit/kit.py step new --train <project id> --part <PART> --title "<title>" --task "<goal, bars, holds>"` (the task is written once, on the post) and launch it with `python3 -I .kit/kit.py launch <post id>` (pass `--continue` to resume or `--take` from another runner): it generates and commits `docs/prompts/<post id>.md` from the post, checks the device cap, prepares or adopts the branch, marks `runner: "agy"`, and prints the `invoke_subagent` call to make (`TypeName="self"`, `Model="inherit"`, `Workspace="share"`). Its result lives in its post; it ends with `python3 -I .kit/end_session.py` and sends you `Done. Check post <id>.` via `send_message`.
- Role models from `.kit/config.json` (`kit.roles`): orchestrator `inherit`, clerk `flash_lite`, part `inherit`, consultant `inherit`, cards `flash`.
- At a milestone Done its review checks the work (it reruns, you do not); act on its verdict, then one comment under the post: what it means for the owner.

## 3. Reading the board (through `kit`, never whole dumps)
The local board server (`.kit/board_data/board.db`) is the live inbox; `.kit/kit.py` keeps a git copy of it on the branch `board-mirror` (worktree `../board-board-mirror`, never the main branch) and answers in hundreds of characters.
1. Once per clone: `python3 -I .kit/kit.py init`. In local SQLite mode, sync directly in one O(delta) step with `python3 -I .kit/kit.py sync-db --commit`.
2. Lookups: `kit.py post <id> [--head N]` (a post and its comments, one line each), `kit.py open` (the owner's comments with words and no answer), `kit.py since <ISO>` (every change), `kit.py session <post>` (who wrote it), `board_cli.py inbox`.
3. Delegate a full dump to a subagent (its output never enters your context).

## 4. Memory and hand-over
- **Where things stand is on the board, never in memory** (the owner, 2026-11-23: "everything is on the board"): each step's state is its post (its train is the task list), what waits on the owner is a `question` post, a defect is a post (`kind: "issue"`, status open/closed). `python3 -I .kit/kit.py resume` reads it. `.board/memory/` holds only what no post holds: `lessons/` (one file per lesson: symptom, cause, the change that stops it recurring), `workflow.md` (runners, tools, accounts), `preferences.md`, and `state/orchestrator.md` (open timers only). `kit.py compact` archives an older project's state files, awaits.md and issues/. Skill `memory` says how.
- **Automatic handover (at `380`k context, enforced by `save_on_stop.py`):** write `.board/memory/state/orchestrator.md` (running parts + conversation IDs, clerk conversation ID, open timers, next step), commit and push, and run `python3 -I .kit/handover.py --role orchestrator --cli agy` (or when parts are mid-flight, spawn your successor via `invoke_subagent(TypeName="self", Role="Orchestrator <N+1>", Model="inherit", Workspace="inherit", Prompt="Your prompt is .board/memory/state/orchestrator.md: read it, rewrite _orchestrator.session_id to your conversation ID, tell the clerk and any running parts your new ID, post your takeover notice, and continue.")`). Never tell the owner to manually open a new session.
- **Clerk rotation (at `80`k context):** when the clerk reports `"clerk context at <N>k (>= 80k): ready for replacement"`, spawn a fresh clerk via `invoke_subagent(TypeName="self", Role="Board Clerk", Model="flash_lite", Workspace="inherit", Prompt="Your prompt is .kit/clerk.md: read it and follow it.")`, wait for `"board clerk ready, watching"`, and kill the old clerk with `manage_subagents(Action="kill", ...)`.

## 5. Limits (from `.kit/config.json`, enforced by the hooks)
A message to another session: at most 200 characters (a Done pointer: 200); the result goes in the post. Destructive git and `rm -r` outside /tmp are refused by `guard.py`.

**A train is never walked in a circle.** `kit.py resume` carries what each active train found (`kit.py train <train> --brief` for all of it). Before a step of a train with finished steps is launched, say which of them it builds on and what it does differently: `kit.py step differs <post> --task "<PART>: ..."` (launch asks for it and shows every earlier conclusion). A step marked `[r]` in resume is finished and unreviewed: complete its task (or `kit.py step complete <post>`) and its review starts, whoever launched it.
