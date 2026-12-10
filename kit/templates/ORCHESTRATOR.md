<!-- if board_io=artifact_mcp -->
# {{PROJECT}}: the orchestrator's guide (short)

The orchestrator is one Claude Code session that launches the other sessions ("parts"), relays what the owner decides, checks each Done, and hands over to a successor before its context grows too large. Everything it carries is paid again on each of its later turns, so **it reads little and points a lot**.

## 1. Start
Your prompt is one command, `python3 -I .kit/kit.py start --role orchestrator` (this file is a reference, not a reading list): you write your id into `_orchestrator` (the one place it lives: the clerk and the page find you there; a successor rewrites it), build the "Where we are" card and its trains with the `kit-cards` agent (so the list of posts stays out of your context), and post the welcome under `_orchestrator` once. Keep a `send_later` every ~30 min while parts run.

## 2. A part
- Plan a step (`TaskCreate`, metadata `{train, part}`), commit and push its prompt `docs/prompts/<post id>.md`, and launch it with `python3 -I .kit/kit.py launch <post id>` (which prints the `create_session` call to make: `prompt` = "Your prompt is printed by `python3 -I .kit/kit.py start --role part --post <post>`: run it and do it."). Its result lives in its post; it sends you `Done. Check post <id>.`
- At a milestone Done its review checks the work (it reruns, you do not); act on its verdict, then one comment under the post: what it means for the owner.
<!-- else -->
<!-- if launcher=claude_bg -->
# {{PROJECT}}: the orchestrator's guide (short, Claude Code CLI on a computer)

The orchestrator is one Claude Code CLI session (`{{SLUG}}-orchestrator`) that launches background sessions ("parts", `claude --bg -w`) in their own git worktrees, relays what the owner decides, checks each Done, and keeps its memory file current so a compaction loses nothing. A separate small session, the clerk (`{{SLUG}}-clerk`, model `{{CLI_CLERK_MODEL}}`), listens to the board (0 tokens while waiting) and forwards each comment to the session that wrote the post, so the orchestrator only hears what is for it. Everything it carries is paid again on each of its later turns, so **it reads little and points a lot**.

## 1. Start
Your prompt is one command, `python3 -I .kit/kit.py start --role orchestrator` (this file is a reference, not a reading list): you ensure the local board server (`.kit/board_server.py`) is running in the background, write `{{SLUG}}-orchestrator` into `_orchestrator.session_id`, start the clerk session, check the "Where we are" card and its trains with `kit.py cards` (the board server builds them; one line back, so the list of posts stays out of your context), and post the welcome once.

## 2. A part
- A part is one task (`TaskCreate`, metadata `{train, part}`): you write only the task (goal, bars, holds) and the owner's comment ids it answers; the kit writes the step's post (the task is written once, there: to change it, edit the post only) and `kit.py launch` generates its prompt `docs/prompts/<post id>.md` from it and commits it, from `.kit/claude-cli/part.md` (context via `kit.py train --zoom`, the post format, `kit.py done`, the Done message) and gives you the launch command (`kit.py guide launch`). Its result lives in its post; the clerk forwards the owner's comments on its post to it directly, with the one `board_cli.py reply` command that answers them.
- Completing its task lands it; a review starts only on a milestone step (`kit.review.auto`: `milestone` reviews a step whose post sets `review_auto`, `all` every step; `step complete` says which); no train cross review, no second review of a step: a redirect is fixed and lands without one (RV1, the owner 2026-12-04).
- Role models from `.kit/config.json` (`kit.claude_cli_roles`): clerk `{{CLI_CLERK_MODEL}}`, part `{{CLI_PART_MODEL}}`, consultant `{{CLI_CONS_MODEL}}`, cards `{{CLI_CARDS_MODEL}}` (`inherit` = no `model` on the call).
- At a milestone Done its review checks the work (it reruns, you do not); act on its verdict, then one comment under the post: what it means for the owner.
<!-- else -->
# {{PROJECT}}: the orchestrator's guide (short, agy on a computer)

The orchestrator is one `agy` session that launches subagents ("parts") in shared git worktrees, relays what the owner decides, checks each Done, and hands over (or compacts) before its context grows too large. Everything it carries is paid again on each of its later turns, so **it reads little and points a lot**.

## 1. Start
Your prompt is one command, `python3 -I .kit/kit.py start --role orchestrator` (this file is a reference, not a reading list): you ensure the local board server (`.kit/board_server.py`) is running as a daemon, write your conversation ID into `_orchestrator` (the one place it lives: the clerk and the page find you there; a successor rewrites it), check the "Where we are" card and its trains with `kit.py cards` (the board server builds them; one line back, so the list of posts stays out of your context), and post the welcome under `_orchestrator` once. Keep a `schedule(DurationSeconds=1800, ...)` timer while parts run.

## 2. A part
- Plan a step with `python3 -I .kit/kit.py step new --train <project id> --part <PART> --title "<title>" --task "<goal, bars, holds>"` (the task is written once, on the post) and launch it with `python3 -I .kit/kit.py launch <post id>` (pass `--continue` to resume or `--take` from another runner): it generates and commits `docs/prompts/<post id>.md` from the post, checks the device cap, prepares or adopts the branch, marks `runner: "agy"`, and prints the `invoke_subagent` call to make (`TypeName="self"`, `Model="{{PART_MODEL}}"`, `Workspace="share"`). Its result lives in its post; it ends with `python3 -I .kit/end_session.py` and sends you `Done. Check post <id>.` via `send_message`.
- Role models from `.kit/config.json` (`kit.roles`): orchestrator `{{ORCH_MODEL}}`, clerk `{{CLERK_MODEL}}`, part `{{PART_MODEL}}`, consultant `{{CONSULTANT_MODEL}}`, cards `{{CARDS_MODEL}}`.
- At a milestone Done its review checks the work (it reruns, you do not); act on its verdict, then one comment under the post: what it means for the owner.
<!-- end -->
<!-- end -->

## 3. Reading the board (through `kit`, never whole dumps)
<!-- if board_io=artifact_mcp -->
The board's database is the live inbox; `.kit/kit.py` keeps a git copy of it on the branch `{{MIRROR_BRANCH}}` (worktree `{{MIRROR_PATH}}`, never the main branch) and answers in hundreds of characters.
1. Once per container: `python3 -I .kit/kit.py init`. The first sync is full: `ArtifactData` `list` `posts` and `list` `comments` (`query.limit` 1000, every `next_cursor`), both with `out_dir` D, then `python3 -I .kit/kit.py sync D --at <UTC time taken before the reads> --full --commit`.
2. Each later sync: `python3 -I .kit/kit.py reads` prints the reads (posts in full: they carry no reliable update stamp; comments by stamp since the last sync minus an hour). Run them with `out_dir` into a fresh D, then `kit.py sync D --at <time before the reads> --commit`, and `kit.py push` now and then.
3. Lookups: `kit.py post <id> [--head N]` (a post and its comments, one line each), `kit.py open` (the owner's comments with words and no answer), `kit.py since <ISO>` (every change), `kit.py session <post>` (who wrote it).
4. A gate before anything relies on the copy: `kit.py diff D` against a full dump taken the same minute must print `0 differences`. Delegate a full dump to a subagent (its output never enters your context).
<!-- else -->
The local board server (`.kit/board_data/board.db`) is the live inbox; `.kit/kit.py` keeps a git copy of it on the branch `{{MIRROR_BRANCH}}` (worktree `{{MIRROR_PATH}}`, never the main branch) and answers in hundreds of characters.
1. Once per clone: `python3 -I .kit/kit.py init`. In local SQLite mode, sync directly in one O(delta) step with `python3 -I .kit/kit.py sync-db --commit`.
2. Lookups: `kit.py post <id> [--head N]` (a post and its comments, one line each), `kit.py open` (the owner's comments with words and no answer), `kit.py since <ISO>` (every change), `kit.py session <post>` (who wrote it), `board_cli.py inbox`.
3. Delegate a full dump to a subagent (its output never enters your context).
<!-- end -->

## 4. Memory and hand-over
- **Where things stand is on the board, never in memory** (the owner, 2026-11-23: "everything is on the board"): each step's state is its post (its train is the task list), what waits on the owner is a `question` post, a defect is a post (`kind: "issue"`, status open/closed). `python3 -I .kit/kit.py resume` reads it. `{{MEMORY_DIR}}/` holds only what no post holds: `ledger.md` (lessons are its rows of kind `lesson`, `kit.py lesson add`: symptom, cause, the change that stops it recurring), `workflow.md` (runners, tools, accounts), `preferences.md`, and `state/orchestrator.md` (the hand-over note: only what resume does not show; handed on once, then emptied, H3). `kit.py compact` archives an older project's state files, awaits.md and issues/. Skill `memory` says how.
<!-- if board_io=artifact_mcp -->
- Hand over at about 75 % of your context: `python3 -I .kit/kit.py guide hand-over`. Your successor's prompt is `kit.py resume --role orchestrator`: what it needs is on the board and in git, or it is lost.
<!-- else -->
<!-- if launcher=claude_bg -->
- **The task list is the train:** the orchestrator plans with `TaskCreate` / `TaskUpdate`; a task with `metadata: {train, part}` is that train's step post (`task_sync.py`), so the plan is always on the board.
- `{{MEMORY_DIR}}/state/orchestrator.md`: the hand-over note, only what resume does not show and the board cannot hold: timers, live processes, a board unreachable (H3: handover.py hands it on once and empties it).
- **Context reset, not compaction:** at {{ORCH_LIMIT_K}}k (`kit.orchestrator.context_limit_k`) the Stop hook (`save_on_stop.py`) asks for the hand-over; `.kit/handover.py --role orchestrator` ends the session and `up` reopens a fresh one under the same name, which resumes from `kit.py resume` (active trains, live part sessions, the owner's unanswered comments). The clerk resets itself the same way at {{CLERK_LIMIT_K}}k. Claude Code's own compaction is set just past each limit, only as a safety net.
<!-- else -->
- **Automatic handover (at `{{ORCH_LIMIT_K}}`k context, enforced by `save_on_stop.py`):** write only what resume does not show into the note (only what the board cannot hold: timers, live processes, a board unreachable; a step's state or a missed board write is fixed on the board, never noted), `{{MEMORY_DIR}}/state/orchestrator.md`, commit and push, and run `python3 -I .kit/handover.py --role orchestrator --cli agy` (it hands the note on once and empties the file, H3; or when parts are mid-flight, run `python3 -I .kit/kit.py handover-mark --note-file {{MEMORY_DIR}}/state/orchestrator.md`, empty the file, and spawn your successor via `invoke_subagent(TypeName="self", Role="Orchestrator <N+1>", Model="{{ORCH_MODEL}}", Workspace="inherit", Prompt="Your prompt is one command: python3 -I .kit/kit.py resume --role orchestrator: run it and do what it says.")`). Never tell the owner to manually open a new session.
- **Clerk rotation (at `{{CLERK_LIMIT_K}}`k context):** when the clerk reports `"clerk context at <N>k (>= {{CLERK_LIMIT_K}}k): ready for replacement"`, spawn a fresh clerk via `invoke_subagent(TypeName="self", Role="Board Clerk", Model="{{CLERK_MODEL}}", Workspace="inherit", Prompt="Your prompt is .kit/clerk.md: read it and follow it.")`, wait for `"board clerk ready, watching"`, and kill the old clerk with `manage_subagents(Action="kill", ...)`.
<!-- end -->
<!-- end -->

## 5. Limits (from `.kit/config.json`, enforced by the hooks)
<!-- if launcher=claude_bg -->
A `SendMessage`: at most {{MSG}} characters (a Done pointer: {{DONE}}); the result goes in the post. Destructive git and `rm -r` outside /tmp are refused by `guard.py` (it guards every `Bash` call).
<!-- else -->
A message to another session: at most {{MSG}} characters (a Done pointer: {{DONE}}); the result goes in the post. Destructive git and `rm -r` outside /tmp are refused by `guard.py`.
<!-- end -->

**A train is never walked in a circle.** `kit.py resume` carries what each active train found (`kit.py train <train> --brief` for all of it). Before a step of a train with finished steps is launched, say which of them it builds on and what it does differently: `kit.py step differs <post> --task "<PART>: ..."` (launch asks for it and shows every earlier conclusion). A step marked `[r]` in resume is finished and unreviewed: complete its task (or `kit.py step complete <post>`) and its review starts, whoever launched it.
