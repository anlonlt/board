# Pillars

What this project must be good at, ranked. Each train serves one; a fix is `repairs` on the pillar it repairs. `owner_rank` is the owner's order and always wins; the kit keeps the rest (`kit.py pillars`).

## landing: The trunk moves only through `land`, and a test says where it was not checked
- means: The trunk moves only through `land`, and a test says where it was not checked
- modules: install.py, kit/hooks/guard_rules.py, kit/hooks/task_sync.py, kit/kitcore/_done.py
- rank: 4
- since: 2026-12-11
- state: active
- proposal: seed:landing
- trains: integrate, landing, no-loops, no-sleeping-work, one-pass, release
- moments: feature, job-start

## know: Each session knows what it needs at the moment it needs it
- means: Each session knows what it needs at the moment it needs it
- modules: kit/hooks/stage_gate.py, kit/kitcore/cli_main.py, kit/kitcore/index.py, docs/KIT-SCRIPTS.md
- rank: 2
- since: 2026-12-11
- state: active
- proposal: seed:know
- trains: cli, enforced-memory, know, lean-resume, lean-start, map, memory, pillars
- moments: brainstorm, job-start

## owner: The owner sees and steers the work without effort, with or without the page
- means: The owner sees and steers the work without effort, with or without the page
- modules: 
- rank: 5
- since: 2026-12-11
- state: active
- proposal: seed:owner
- trains: autonomy, demo, owner
- moments: brainstorm, intent-check

## web: The board works on the web: the Artifact store, the clerk and hand-overs
- means: The board works on the web: the Artifact store, the clerk and hand-overs
- modules: kit/claude/build_artifact_page.py, kit/claude/artifact_ui.js, kit/claude/artifact_repos.js, kit/kitcore/board_store.py
- rank: 1
- since: 2026-12-11
- state: active
- proposal: seed:web
- trains: board-writes, web
- moments: brainstorm

## board-truth: The board says what git says: every post's status follows the step's own commits
- means: The board says what git says: every post's status follows the step's own commits on the trunk, held or not
- modules: kit/end_session.py, kit/landing.py, scripts/kit.py
- rank: 3
- since: 2026-12-11
- state: active
- proposal: seed:board-truth
- trains: board-data, board-truth
- moments: feature

## true-reds: A red on main is filed only when main really fails, and every false red is trace
- means: A red on main is filed only when main really fails, and every false red is traced to its cause
- modules: 
- rank: 8
- since: 2026-12-11
- state: active
- proposal: seed:true-reds
- trains: checks, green-main, measured, real-data, tests-cheap, true-reds
- moments: feature

## review-gate: A part's work reaches main only after its review says continue
- means: A part's work reaches main only after its review says continue
- modules: 
- rank: 7
- since: 2026-12-11
- state: active
- proposal: seed:review-gate
- trains: canary, redo-log, review-gate, reviews
- moments: feature, intent-check

## platforms: A session on any platform (local, cloud VM, hosted chat) resumes the board on ma
- means: A session on any platform (local, cloud VM, hosted chat) resumes the board on main and writes back, its behavior chosen by probed capabilities, not product names
- modules: kit/web_takeover.py, scripts/kit.py, kit/kitcore/limits.py, scripts/limits_audit.py
- rank: 6
- since: 2026-12-11
- state: active
- proposal: seed:platforms
- trains: agy, platforms, runners, takeover
- moments: job-start
