# The kit's scripts, and the hooks that hold them

> Today: an Artifact board is read with `kit.py artifact read` and a post written with `kit.py artifact post <id>`; `kit.py commands <word>` lists what exists, `kit.py find <words>` searches everywhere before anyone says something is absent.

Rewritten at the end of the cleanup's Phase 4 (P4.4, 2026-12-09). CL30's record of 2026-11 (the gaps it closed and the
old hook table, with names that no longer exist) is in git: `git show 736205b32:docs/KIT-SCRIPTS.md`.

## Where the code lives

| Where | What | Installed as |
|---|---|---|
| `scripts/kit.py` | the command line: a thin shell over `kitcore` (`kitcore/cli.py` parses, `kitcore/cli_main.py` dispatches) | `.kit/kit.py` |
| `kit/kitcore/` | the library every command and hook reads (below) | `.kit/kitcore/` |
| `kit/hooks/` | the five hooks and their rule modules (below) | `.kit/hooks/`, `.claude/hooks/kit/`, `.agents/hooks/kit/` |
| `kit/hook.py` | `TABLE`: the only list of which hook runs on which event, per runtime; `install.py` builds every runtime's settings from it | `.kit/hook.py` |
| `kit/board/` | the board server, its page (`board.template.html`), `board_cli.py`, `post_gate.py`, the agy MCP server (`mcp_stdio.py`) | `.kit/` |
| `kit/templates/` | the 4 role templates (orchestrator, part, clerk, consultant) and the doc templates | rendered into `.kit/` |
| `scripts/usage.py` | the usage ledger: a row per session, its chat log and its breaches (R21), on the `kit-usage` branch | `.kit/usage.py` |
| `scripts/run_all_tests.py` | the scoped test runner (`--keep-going` always; never every suite) | not installed |
| `scripts/plan_to_board.py` | the cleanup plan's rows as jobs on tracks, Appendix F's closed posts hidden; `--dry-run` (default), `--apply` (idempotent), `--table` (the status table from the board) | not installed |
| `scripts/gh_pr.py` | pull requests without `gh`: open, edit, find, show, merge (pinned to the head it read); the token from `$GITHUB_TOKEN` or git's credential helper, never printed (N5) | not installed |
| `scripts/cleanup_metrics.py` | the cleanup's measure (lines, hooks, checks, status functions) | not installed |
| `scripts/archive/` | one-off audits and measures, kept for their numbers, never run by the kit (P4.2) | not installed |
| `install.py` | install and `--update`: files, hooks, settings, config migration (P4.3) | not installed |

## The five hooks (`kit/hook.py` TABLE)

| Hook | Events | What it holds |
|---|---|---|
| `guard.py` (+ `guard_rules.py`) | PreToolUse | destructive Bash, the canary before a batch (CN1), the pointer rule for messages (CL38), Artifact writes and their scope (§ 3.4, CL91), the launch record |
| `stage_gate.py` (+ `memory_jit.py`) | SessionStart, UserPromptSubmit / PreInvocation, PreToolUse, PostToolUse, PostInvocation | the project's lines, a part's Stages (no code before `kit.py audit <post> --save`), the memory entry a file write needs; marks each event in `session_dir(sid)/hooks.json` |
| `save_on_stop.py` | Stop, SessionEnd, PreCompact | the usage row and chat log, the save (`wip/<branch>` or a part's checkpoint), the commit and queue verdicts, the hand-over, the end-of-turn reminder; marks Stop |
| `observe.py` (+ `observe_rules.py`, `loop_kinds.py`) | PreToolUse, PostToolUse, PostToolUseFailure, UserPromptSubmit, agy's events | the owner's corrections into the ledger, loops (LG1's kinds) and waste notices, the work in progress every 5 minutes mid-turn, a full suite run named as a breach, the cards reminder (web), board records |
| `task_sync.py` | PostToolUse, UserPromptSubmit | a `TaskCreate {train, part}` becomes the step's post; open steps with no task are named |

`sessions.py` is the hooks' shared library (config, roles, transcripts), not a hook.

**Hooks that did not load are detected (P4.1b).** `kit.py start`, `resume`, `done`, `probe` and `board_cli.py` read the
marks once a session; with no SessionStart mark they run the capability check there, record the events seen, and print
the hookless steps once (`kitcore/probe.py`, `hook_check`).

## `kitcore` (the library)

| Group | Modules |
|---|---|
| Paths, config, platform | `common` (paths, config, `run_dir`, `session_dir`, the fresh-read stamp), `platform` (capabilities per runtime), `probe` (the capability matrix measured; the hook marks) |
| The board | `board_store` (I/O and repo scope), `board_git` (the board in git), `board_facts`, `artifact` (an Artifact board's read and pinned writes), `compact`, `posts`, `welcome`, `config_sync` |
| Steps and trains | `steps`, `step_new`, `state` (the one status vocabulary), `launch`, `checkout`, `queue_order`, `sessions` |
| Landing | `landing`, `_save`, `_done` (done's 8 checks), `stamps`, `reach`, `hollow`, `form`, `goal_audit`, `redo` |
| Reading it back | `resume`, `resume_cmd`, `resume_delta`, `index`, `guide`, `find` (P4.1b) |
| Memory | `memory`, `distil` (the memory's flow at every landing, P4.1); the ledger itself is `kit/ledger.py` |
| Review, doctor | `review`, `doctor` |
| Project maps | `blueprint` (`kit.py carte`), `carte_entries`, `carte_flow`, `map_scan`, `_map_*` |
| Command line | `cli`, `cli_main` |

## Rules held in code, and where

| Rule | Where |
|---|---|
| The orchestrator answers the owner only from a fresh read (CL28, P4.1b): every reply path refuses a stale one | `common.stale_read`, called by `board_cli.py reply` / `comments reply` (agy's `board_reply` runs it) and `kit.py artifact post`; `resume`, `start`, `artifact read` and `board_cli.py inbox` stamp it |
| Before saying something is absent, search (R20) | `kit.py find`; `review.absence_claims` flags a post that claims an absence and names no search |
| Every breach is logged, nothing stops the session (R21, BL1's R19) | `usage.breaches()`, in the session's row |
| No full test suite, ever (D7) | `scripts/run_all_tests.py` refuses it; `observe_rules.full_run` names a session that types one |
| An `ArtifactData` write outside this repo's scope, or a hand write of the fields only the kit writes on a step post (a completion, `proof`, `loop`), is refused; a board read goes to files and is bounded (§ 3.4, CL91) | `guard_rules` |
