Board, part IM1: Every past cloud session's chat is in the synced chat logs, back to July. Train `know`. Your step's post: `im1-every-past-cloud-session-s-chat-is-in-th` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post im1-every-past-cloud-session-s-chat-is-in-th`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `im1`: `git clone -b im1 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin im1 && git checkout im1`).

## The task
The owner, chat 2026-12-12: "How far can you go back for transcript import?" and "Yes". Measured 2026-12-12: list_sessions returns 928 sessions back to 2026-07-05, transcripts readable (archived too); about 850 have no chat file on origin/kit-usage chats/ (all of Jul/Aug/Oct, ~630 of Nov, Dec 1-8). Chat saving began 2026-12-09 07:34Z (scripts/usage.py save_chat, P4.1b).
Build: one kit command (reuse save_chat's format and file naming; `kit.py commands chat` first) that pages list_sessions and list_events (limit 100, paging back: a kinds filter runs after the page read) and writes each missing session's chat to chats/ on kit-usage, owner-started sessions (android, web_claude_ai, claude_code_cli) first, then parts. Idempotent: a session already filed is skipped; it never rewrites an existing file.
Check: a test feeding a recorded event page writes the same file save_chat writes, and a second run writes nothing.
Real run: the owner's Dec 9 "Board comparison" session (session_01AE1HGgvHWW2bF86Yk3oR3K, the Reddit link 1yg8uwc) becomes findable with `kit.py find 1yg8uwc`.
Computer-only transcripts (local Claude Code, Antigravity before Dec 9) are out of scope here: they need a session on that computer.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

Under your post (each is part of your task; read every one whole before your intent):
- `im1-owner-per-repo-0540` (orchestrator): The owner, chat 2026-12-12, answered yes to: file each session under the repository it worked on (board sessions in the board chat log, Harmonize sessions in …

## What this does differently
GC1: GC1 took suites out of done; this builds on today's owner decisions (Adopt, D31-D33) on the main that now holds LD, FL1, LF2
