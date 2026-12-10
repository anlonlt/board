---
name: memory
description: What this project keeps between sessions and where: where things stand is on the board (each step's post, question posts, issue posts; `kit.py resume`), what sessions run is in git, and the committed memory directory (default .board/memory/ or .story/) holds only what no post holds: lessons, the workflow, preferences, the orchestrator's open timers. Use at the start of a session, at save points, and when the user says "where were we", "catch me up", "save", "hand off", "log an issue", "log a lesson".
---

# memory: what is kept between sessions, and where (from anlonlt/board)

**Commit and push at the end of every turn that changed something.** The `Stop` hook blocks a stop once while work is uncommitted or unpushed.

## What lives where (the owner, 2026-11-23: "everything is on the board")
| what | where | never |
|---|---|---|
| where a step stands, its result, what is next | its **board post** (status: planned, in progress, held, closed, done); the train is the task list | a memory file |
| what waits on the owner | a `question` post (with its default) | an awaits list |
| a defect found and not fixed now | a **board post**, `kind: "issue"`, `status: "open"`, then `"closed (<commit>)"` | an issues folder |
| a decision the owner gives in chat | a comment from you on the post it concerns (or `_orchestrator`), the owner's words and the date | only the chat |
| what sessions run or build from | **git**: code, the kit, prompts (`docs/prompts/`), reports (`docs/`) | the board |
| what no post holds | **memory** (`<memory dir>/`): lessons, the workflow, preferences, the orchestrator's open timers | |

`python3 -I .kit/kit.py resume` reads where things stand from the board: the task list, questions included.

## Layout (inside `<memory dir>/`)
```
ledger.md                 the owner's rules (R), decisions (D), fixes (F), observations (O), principles (P), lessons, each with enforced_by
redo/<step>.jsonl         the failure log: refusals and redo, one file per step
workflow.md               runners, tools, accounts, limits (which runner runs which project: § Runners)
preferences.md            "- <how the owner wants things>" lines, printed at session start
state/orchestrator.md     the hand-over note: only what resume does not show (H3: handed on once, then emptied)
before-compaction.md      written by save_on_stop.py on Stop; gitignored
```
An older project's `state/<workstream>.md`, `awaits.md` and `issues/` are read by nobody: `python3 -I .kit/kit.py compact` archives them once into `archive/` (post any open issue on the board first).

## Lesson
A mistake that cost time: `python3 -I .kit/kit.py lesson add <id> --roles <roles> --title <the symptom, words someone would grep> --text <the cause, the remedy> [--files <globs>] --check <check>`: a row of kind `lesson` in the memory's `ledger.md` (the kit's own are in `.kit/ledger.md`; an older project's `lessons/*.md` is still read). A lesson whose remedy is "be careful" is not done: change the tool, the hook or the prompt so the mistake cannot recur, and name that change: `--check test:<file>[::Class.test] | hook:<name> | code:<file>[#text] | refusal:<file>#<text>` (its row's `enforced_by:`); `kit.py lessons check` runs every check and flags one whose test is gone or fails or whose code no longer exists; a lesson with none reaches sessions as "unchecked since <date>", never as certain (`kit.py lesson add` refuses a "be careful" remedy and proposes a check). `grep -i '<symptom>' <memory dir>/ledger.md` before diagnosing anything twice.

## Ledger
Written only by kit commands: `land` (one batch per landing: fixes, found work, then the flow), `kit.py ledger observe|decide`,
and the owner's corrections. The flow runs by itself at every landing (P4.1, `kitcore/distil.py`): new entries are
filed under a theme; 3 entries of one theme become a proposed principle (the owner keeps it, `kit.py ledger confirm <id>
--by <his yes>`, or vetoes it for good, `kit.py ledger veto <id>`); an entry with no check, or a check that a new entry
of its theme came back past, is one line in the orchestrator's resume (a fix part each once `kit.distil.open_parts` is
on). His rules and decisions always show in the brief; a fix or observation with a test reaches a session when it edits
a file in its scope.

## Save and hand-over
Your post carries where your step stands (`.kit/BOARD.md`). Memory changes only for a lesson, the workflow, a preference or an open timer; commit it, then `python3 -I .kit/end_session.py`.
