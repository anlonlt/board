# Audit 2, round 2: code internals (owner, 2026-12-08)

Read-only. Base `05e7ddea5`, head `a66d531e7` (`ccr-50c30806-l4lxji`). Covers the three areas the code census left
"not yet checked": behaviour cut inside functions that kept their names, the hook tables, and the board page. What
`audit2-summary.md` and `audit2-code-census.md` already list (clusters LOOP, BRIEF, SAYONCE, TASKDONE, BG, RED, MAP*,
INTENT, OWNER, FOUND, M10, REACH_*, Appendix B's `done` checks) is not repeated; a row that touches one names it.

## Method (what was searched)

1. **Same-name functions.** Python `ast` over `scripts/`, `kit/`, `install.py` at both revisions (tests, `archive/`,
   `review/`, `import/` excluded): 1,978 base names, 2,009 head names; 1,946 base functions matched a head function of
   the same qualified name (any file; for `main`/`run`/`check`/... only the same file). For each pair: line, `if`,
   `return`, `raise` counts, string literals, `.get("key")`/`["key"]` config keys; then a normalized line diff (module
   prefixes `x.`/`_x().` and `K("ROOT")` stripped), keeping removed `if/elif/return/raise/append` lines and long strings
   with no >= 0.75-similar line in the head body. 17 functions passed the first threshold, 44 more at the lower one for
   the priority names (done, land, launch, resume, start, step, queue, guard, observe, stage, save, install, board,
   lease, leader, review, gate). Each was read by hand; a body that now delegates was followed into the callee
   (`reviewed` -> `review.record`, `_board_request` -> `board_store.request`, `_step_needs_review` ->
   `review.needs_review`, `attached_board` -> `board_store`/`board_cli`).
2. **Deleted hook files' messages.** Every string >= 30 chars (docstrings excluded) of the 21 deleted `kit/hooks/*.py`
   searched in head's Python/JSON/MD; each miss checked by a `git grep` for its distinctive words.
3. **Hook table.** `kit/hook.py` `rows(runtime)` executed at both revisions for web, cli, agy; each base row mapped to
   its successor script (P2.1-P2.6) and compared on (event, runtime, tools, guard?); `observe_rules.ROUTES` (the parts
   table inside `observe.py`) compared with the base rows of the 8 hooks it replaced.
4. **Board page.** `board.template.html`, `shim.js`, `strings.en.json` at both revisions: JS function names, element
   ids, string-table values; each removal located in the V1b-1/2/3, P1.3a/b, P3.7 commits and the plan's V1b section
   (`docs/CLEANUP-PLAN.md:2157-2180`). `board_server.py`: `git diff --stat 05e7ddea5 HEAD` is empty: no route changed.

## Findings

| # | Where | What went | Class | Evidence |
|---|---|---|---|---|
| R1 | page: `#waiting` card, `renderWaiting` (`board.template.html` base :1045, :2074) | The home's "Waiting for you" card listing every `_waiting` item. Items now show only inside an orange dashboard row they match (`itemsFor`); an item no row claims is shown nowhere | **CUT NO REASON** (reason given is wrong) | V1b-1 `ce4cc0bb6`; plan `:2163` calls it "the hidden `#waiting`", but base set `box.hidden = !items.length` (shown whenever items exist), and its comment records the owner asking for it back: "BD8 (his 02:26: 'Revert the waiting for you change'): the card as before BD7" |
| R2 | `land` (`kit/landing.py:363` -> `kitcore/landing.py:412`) | The post's own `check` rerun on the merged tree when the trunk moved, refusing "its check passes on <branch> and fails merged with <trunk>" (a bare-checkout failure was told apart) | CUT NO REASON (recorded, no because) | plan P3.1a Delivered `:1070` "no post-merge rerun of the post's `check`"; only the touched suites run merged (`suites_gate`, CL85). A step whose check is not a suite (real data, a script) is no longer re-proved after merging |
| R3 | `land` | The 5-try fetch/merge/push loop when origin moved under it; now one try, "NOT LANDED: origin/<trunk> moved while it merged" | CUT WITH REASON (cite) | plan P3.1a `:1025` "3. Merge once"; code comment `kitcore/landing.py` "(3) one merge, no retry loop". Cost: the orchestrator reruns `land` by hand on a busy trunk |
| R4 | hook table: `PostToolUse` x web/cli/agy, `kit_wip.py` | The work-in-progress save every `wip_minutes` (5) during a turn (CL55); now only at Stop | CUT WITH REASON (cite) | P2.3 `:817-820` "never on PostToolUse, so it cannot race the agent's own commits" (measured `index.lock` race). Cost: a container reclaimed or a usage limit hit mid-turn loses the whole turn's uncommitted edits, not <= 5 min |
| R5 | page: `enhanceRenderedBody` (base :4485, called on feed bodies and comments :4587, :4769) | Highlight of "For you:", "My suggestion:", "What I would choose", "Proposal", "What you do" paragraphs (`.kit-callout`; the CSS is still there, nothing sets the class) | CUT NO REASON | V1b-1; plan `:2165` gives a reason for its folding only ("one section-folding mechanism") |
| R6 | page: same function | Paragraph-level audit fold ("Not checked:", "Turn 1", "What I checked", "Commits", "Read:", "Where:" as plain paragraphs, folded into "Checks (n)") | CUT WITH REASON (cite) | plan `:2165`; `renderBody` folds only `##` headings, so audit blocks written as paragraphs now show open |
| R7 | page: Focus view ArrowRight | The keyboard write shortcut (approve / done / default answer) | CUT WITH REASON (cite) | V1b-3 `aff6b74a5`; plan `:2176` "breaks 'no keyboard shortcuts'" |
| R8 | page: `#wsheet`, `openWaiting`, `renderWaitPage`, `waitCard`, `closeWaiting`, `dayOf` | The BD7 Waiting page | CUT WITH REASON (cite) | plan `:2163` "unreachable"; verified: `openWaiting` has 0 callers at base |
| R9 | page: trains map mode (`trainsAsLists`, `kit-trains-view=map`, `tnet-matrix`/`tnet-chain`, the All-Trains acronym map, per-train select-all `tsq`, the "View train as tasklist" window `buildTl(null)`) | The old flow-map Trains view and the buttons drawn only in it | CUT WITH REASON (cite) | plan `:2163-2164`; the label holding `tsq`/`ttl` was appended only in map mode (base :4418-4475), so list mode never showed them. The inline task list stays (`kit-tl-inline`) |
| R10 | page: `renderDash` | A done train with a planned next step no longer stays in "Where we are" | CUT WITH REASON (cite) | V1b-1, plan `:2167` bug "duplicate or completed trains in the active Trains" |
| R11 | hook table: `PreToolUse` x web/cli/agy, `kit_loop.py` on every tool | Now `observe.py` on Bash/Edit/Write only | known (LOOP lockout, summary #19) | `observe_rules.ROUTES` `PreToolUse` |
| R12 | hook table: `kit_brief_guard` (PreToolUse guard, PostToolUse, UserPromptSubmit) and `_doctor_hook_parity`'s ArtifactData-matcher check for it | Gone with the guard | known (BRIEF, summary #12) | `kitcore/doctor.py:83`; base `scripts/kit.py:4120-4125` |
| R13 | hook table: `kit_say_it_once` PostToolUse / UserPromptSubmit / Stop / Pre- and PostInvocation | The "·" lines and retries | known (SAYONCE, summary #16) | P2.2 Delivered `:799-805` |
| R14 | hook table: `TaskCompleted` x web/cli, `kit_task_train.py` (guard); `on_update`'s `completed` branch | Completing a task no longer completes the step or starts its land | known (TASKDONE/BG) | P2.5; `task_sync.on_update` now says "complete the step yourself" |
| R15 | `resume_role` (`scripts/kit.py:16382` -> `kitcore/resume_cmd.py:332`) | Lease claim, branch take, train close, facts write, M5 delta | MOVED (cite) | P3.2b `:1184-1232` (`kit.py start`, `land`), P3.2c `:1236-1262` |
| R16 | `done` (`scripts/kit.py:8678` -> `kitcore/_done.py:115`) | Everything cut is an Appendix B row; the body-length nudge (`post_body_max`, part of `check_done`) went with #3 | known (Appendix B) | no branch outside Appendix B found |
| R17 | `install.py` | Wiring the kit's message guard on PreToolUse for a project that keeps its own say-it-once hook (Harmonize's), and its PostToolUse "·" line | UNSURE | base `install.py` (`MESSAGE_GUARD` branches) deleted with kit_say_it_once; with unified hooks `guard.py` covers send tools, but a consumer on separate lines with its own hook was not traced |
| R18 | `kit_board_guard` Stop row (web/cli) | nothing: the base hook did nothing at Stop (its docstring: the CL30 Stop check was already removed) | not a loss | base `kit/hooks/kit_board_guard.py:14`, `main()` |
| R19 | `reviewed`, `_board_request` (CL48 test guard), `_board_write`, `_step_needs_review`, `attached_board`, `post_fact`, `leader_claim`, `leader_turn`, `launch`'s subordinate branch, `lease_turn`, `step_gate`, `suites_gate`, `review_brief`, `guard_rules.verdict` | Same branches at the callee or reworded (`caps()` for `_rule`, `WRITE_TOOL` for "ArtifactData") | MOVED | method step 1; e.g. `kitcore/board_store.py:291` `check_board` |
| R20 | `board_server.py` | no route removed | none | empty diff |

Every other deleted-hook message was found at head under its successor (`guard_rules.py` CN1 canary and session cap,
`observe_rules.py` owner corrections with `SWEAR`/`SWEAR_PHRASE`, cards reminder, `save_on_stop.py` PreCompact snapshot).
String-table values gone (39) are P3.7 renames (Orchestrator -> Main AI, Train -> Goal, Like -> Approve, part -> task,
runner -> remote helper) or the R8/R9 views.

## Ranked losses (what the owner loses)

1. **R1** The "Waiting for you" card he asked to have back (BD8) is gone, removed as "hidden" when it was not; anything
   waiting on him that no dashboard row claims is now invisible on the board.
2. **R2** A step whose own check is not a test suite can land with that check broken by the merge; `land` no longer
   reruns it on the merged tree.
3. **R4** A session cut mid-turn (usage limit, reclaimed container) loses the whole turn's unsaved work instead of at
   most 5 minutes (reasoned: the race; the bound itself was not replaced).
4. **R5** The "For you:" / "My suggestion:" paragraphs in posts and comments are no longer highlighted, so what needs
   his answer no longer stands out.
5. **R3** On a busy trunk `land` fails at the first moved push and must be rerun by hand.
6. **R6** Audit blocks written as paragraphs ("Not checked:", "Turn 1") now show open in every post.
7. **R7** No one-key approve in Focus view (by his own no-shortcut rule).

## Not yet checked

- Functions renamed AND edited (neither the same name nor the same body): invisible to both censuses.
- `kit/board/kit_cards.py`, `post_gate.py`, `access.py`, `mcp_stdio.py`: only the priority filter of step 1 (status
  vocabulary changes read as P1.3 replacements, not diffed line by line).
- The page's CSS-only removals (V1b-1 removed ~400 CSS lines: tokens, palettes, priority colours) and the V1b-2 icon
  swap: not compared visually (no render here).
- `.claude/settings.json` / `.agents/hooks.json` as installed in consumer projects (only `kit/hook.py` was compared).
- R17 traced no further than the install code.

Scripts (census, branch diff, hook rows) kept in the scratchpad, outside the repo; rerun by the steps above.
