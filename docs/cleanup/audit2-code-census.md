# Audit 2: code census of the cleanup (owner, 2026-12-08)

Read-only audit, from the code side. Question: which behaviours did the cleanup remove without a replacement or a recorded reason? It complements `docs/cleanup/flattening-audit-2026-12-08.md`, which worked from the plan's own lists.

## Base and head

- **Base: `05e7ddea5`** (2026-12-05 07:26, "Merge red-install-present-runt (orchestrator 9, after its suites pass)"). It is `git merge-base origin/main HEAD`, the tip of `origin/main`, and the parent of the cleanup's first commit `6d26187b8` (docs: cleanup development plan). Every commit in `05e7ddea5..HEAD` is cleanup work (first: `b834252e7` P0.1); no later `main` commit is an ancestor of HEAD, so no non-cleanup change is mixed into the diff.
- **Head: `1d2f116a5`** on `ccr-50c30806-l4lxji` (2026-12-08), the tree the census read. **Landed during the audit, not re-censused:** P3.3c (1)-(3) (`0354a92f2` `kit.py carte add/confirm` on `workflow.md`, `b17bbfb91` done's check 6 refuses a touched source left unconfirmed, `8c795a670` MAP6's traps and false claims in `.board/carte-notes.md`). They restore much of clusters MAPEXT and MAP6 below; those rows describe the loss as of `1d2f116a5`.
- **Scope:** every `.py` file under `scripts/`, `kit/` and `install.py`, tests excluded (paths with `tests/`, `test_*.py`). No vendored Python was found. Installed copies (`.kit/`, `.claude/hooks/kit/`, `.agents/hooks/kit/`) follow their `kit/` source and are listed in the deleted-files table only.

## Method

1. **AST census** (Python `ast`): every top-level and nested `def`/`class` (qualified, e.g. `resume_fit.stage_cut`) and every module-level UPPER_CASE constant, at base (3111) and head (3125).
2. **Gone** = defined at base, and at head (a) no definition of the same name anywhere in scope, and (b) no definition with the same normalized body (AST dump with names and docstrings stripped) under another name. Result: 342 gone by name, 9 found renamed with an identical body.
3. **Deleted files whose names survive elsewhere** (134 definitions, e.g. `main`, `check`, `gate` in a deleted hook): a name match there proves nothing, so each was compared by body lines (stripped lines >= 20 chars found anywhere in head's Python). >= 50% of lines carried = MOVED with edits; below, classified like the gone names.
4. For each candidate: the share of its body lines present at head (and where), its live code references at base (word grep over `kit/`, `scripts/`, `install.py`, `.md/.js/.html/.json/.sh` included, tests counted apart), then the plan (`docs/CLEANUP-PLAN.md`: Delete lists, Appendix A/B, As built/Delivered blocks, status table), `.board/memory/ledger.md`, and `git log 05e7ddea5..HEAD` messages.
5. Templates: each deleted template's lines (>= 30 normalized chars) searched in head's `kit/templates/`, `kit/agents/`, `kit/claude/`.

Searches named in evidence were run on HEAD with `git grep`. Scripts: the census, overlap and classification scripts were kept outside the repo (scratchpad); rerun by the same steps.

## Counts

| Class | Count |
|---|---|
| MOVED | 114 |
| REPLACED | 91 |
| RETIRED WITH REASON | 128 |
| RETIRED NO REASON | 145 |
| TEST/DEAD | 7 |
| **Total candidates** | **485** |

MOVED = 9 renamed with an identical body + 88 from deleted files with >= 50% of their lines at head + 7 whose file moved whole (`kit/landing.py` -> `kitcore/landing.py`/`_save.py`, `scripts/loop_replay.py` -> `scripts/archive/`) + 10 board helpers renamed (cluster BOARD).

## Losses: RETIRED NO REASON, grouped by feature, ranked by impact

1. **CL9b owner's words at `done`** (3 items). A step can be closed without anyone checking that each owner comment that started or redirected it was answered; since RV1 only milestones get a review, nothing else compares the work with what he asked. *Evidence:* Appendix B #4/#5 "retire", no reason; deleted in `6d5437cd0`; restoration planned P3.1c (todo, `docs/CLEANUP-PLAN.md:1101`)
2. **MAP6 domain modules (anchors, touched, check)** (36 items). Parts no longer keep a hand-maintained, checked map: the 14 domain modules (anchors that must resolve, pipes, traps, claims not to cite) and `done`'s refusal of a diff that moves an anchor are gone; `carte` lists docstrings only. *Evidence:* P3.3 "its index logic goes into carte" (`docs/CLEANUP-PLAN.md:1262`) but `carte` (`kitcore/blueprint.py`) holds no anchors, traps, pipes or diff check; restoration P3.3c (todo)
3. **M3/M9/MAP5 hand-added external entries, checks, confirmations** (10 items). A part can no longer record what the scanner cannot see (a service, dashboard, data source, deploy) with a required check, no secret and a link, nor confirm a browser probe; nothing flags an entry unconfirmed for 14 days, and `done` no longer reruns those checks. *Evidence:* deleted in P3.3 (`681f55d00`) without a reason; owner reclassified as lost; restoration P3.3c (todo, `docs/CLEANUP-PLAN.md:1302`)
4. **LG1 loop guard: lockout, cycles, refused-again, trunk chase, relaunch** (26 items). LG1's measured loop guard (43 of 43 real loops caught, 1 false fire in 24 sessions) is cut to one kind: cycles (pull/merge/push, done/post/write, relaunch), blind refused-again retries, same-refusal with nothing fixed, trunk chases and the part lockout until `kit.py loop` are no longer detected or enforced. *Evidence:* P2.4 states "tool-lockout is removed" (`docs/CLEANUP-PLAN.md:856-857`) and As built "cycles, refused again, relaunches and the trunk chase went with kit_loop" (`:897-898`): recorded, no because. Only a `done` refused the same way is still caught (`kitcore/redo.py:198`)
5. **M10 fix kinds recorded at `done`** (1 items). Fix steps no longer record their fix kind at `done`, so P4.1's "repeated fixes become checks" has no input. *Evidence:* Appendix B #9 "retire", no reason; deleted `6d5437cd0`; `scan_fix_commits` survives as a command (`kitcore/memory.py`) that nothing runs at done; restoration P4.0 (todo)
6. **M19 found work has a home** (3 items). Work a step finds ("next:", "todo" in its hand-off) can be left with no home; `done` used to refuse until it had one. *Evidence:* Appendix B #8 "retire", no reason; deleted `6d5437cd0`; restoration P4.0 (todo, `docs/CLEANUP-PLAN.md:1824`)
7. **SW2 reach rule 1 (commands named by guides)** (8 items). A step that removes or renames a `kit.py` command is not stopped when README, AGENTS.md or docs/ guides still name it (templates and the parser index are still checked). *Evidence:* Appendix B #17 says only "retire (P3.3)"; P3.3 is about the map. Partly covered: `tests/test_cl28_brief.py:258` (parser commands are in `COMMANDS`) and `tests/test_templates_render.py:120` (templates name only real commands). Not covered: README/AGENTS.md/docs guides naming a removed command
8. **SW2 reach rule 4 (config key defaults in DEFAULT_KIT)** (9 items). A new `kit.*` config key read in code no longer needs its default in `install.py` DEFAULT_KIT, so a fresh install can read a key it never wrote. *Evidence:* Appendix B #17 "retire (P3.3)" only; searched HEAD for `config_reads`, `DEFAULT_KIT` in tests: only fixed-key asserts (`tests/test_sw1_switches.py:186,330`), nothing scans code reads against `install.py DEFAULT_KIT`
9. **SW2 reach rules, the `done` driver** (4 items). The `done` driver of the SW2 reach rules; its rules 2 and 3 have a successor or a reason, rules 1 and 4 (above) do not. *Evidence:* `check_reach` deleted in P3.3 (`681f55d00`); Appendix B #17 gives a step, no reason; rules 1 and 4 have no successor
10. **map3 blind A/B quality bar** (45 items). Nothing measures blind whether the carte or the step-0 survey helps a model answer (map3's bar: no map 56-60%, carte 68%, oracle 89%). *Evidence:* deleted in P3.3 Delete list with no reason; restoration P5.1c (todo, `docs/CLEANUP-PLAN.md:2203`)

**Thin reasons worth the owner's look** (classed RETIRED WITH REASON, but the reason does not cover the whole behaviour):
- **COVER** (CL87): no successor detects a passing test that proves nothing (`pass` body, constant asserts); "scoped suites green" does not catch it.
- **BRIEF** (CL28/RG2): on Claude Code an orchestrator can answer the owner from a stale board; the fresh-resume gate survives only in agy's MCP `board_reply`.
- **MAPCMD**: `kit.py map flow` (walk from a point, run each link's check live, name the first failing one) and the memory joints placed on files; the reason ("carte replaces map for the kit") does not say why consumer projects lose them.
- **TEMPLATES**: P3.5 merged 24 templates; the lost lines are the part steps tied to retired features (intent read steps 1/1a, map steps 3b/3c) and stale hook names; the review questions moved to `kit/templates/consultant.md`.

**Restorations already planned for some losses:** P3.1c (OWNER), P3.3c (MAP6, MAPEXT), P4.0 (M10, FOUND), P5.1c (MAPAB), all `todo`. **Not in the plan at all:** LOOP, REACH_CMD, REACH_CFG (new findings of this audit), and the thin reasons above.

## Clusters (the evidence for each row below)

| Cluster | Feature | Class | Evidence |
|---|---|---|---|
| PLAT | PL1 platform detection | REPLACED | `kit/kitcore/platform.py` `probe_host`/`runtime_label`/`platform_for`/`detect`/`caps`/`rule` (P1.2, `97bd4c4c8`); `_is_web` comparisons banned by the P3.4d lint |
| STATUS | P1.3a status vocabularies | REPLACED | `kit/kitcore/state.py` `status_rank`, `is_closed`, `post_state`, `parse_status` (`b898b472a`; plan Appendix D 1) |
| LANDED | P1.3b landed fact (BT1, BT2, RA1, CL71) | REPLACED | `kit/kitcore/state.py` `landed()` and its nested helpers (`state.py:295-606`, e.g. `:558` "own commits the trunk lacks"); `kitcore/landing.py` `is_generated`/`only_generated` (`a0dd53119`; Appendix D 2) |
| REACH_MAP | SW2 reach rule 3 (map modules) | RETIRED WITH REASON | plan P3.3 Delete list (`docs/CLEANUP-PLAN.md:1262-1265`): the map is retired; Appendix B #17 |
| REACH_PLAT | SW2 reach rule 2 (platform matrix) | REPLACED | P3.4c-e: every rule derived from capabilities (`docs/CLEANUP-PLAN.md:1590`), `tests/test_platform_matrix.py`, `tests/p34d_platform_compare_baseline.json` |
| REACH_CMD | SW2 reach rule 1 (commands named by guides) | RETIRED NO REASON | Appendix B #17 says only "retire (P3.3)"; P3.3 is about the map. Partly covered: `tests/test_cl28_brief.py:258` (parser commands are in `COMMANDS`) and `tests/test_templates_render.py:120` (templates name only real commands). Not covered: README/AGENTS.md/docs guides naming a removed command |
| REACH_CFG | SW2 reach rule 4 (config key defaults in DEFAULT_KIT) | RETIRED NO REASON | Appendix B #17 "retire (P3.3)" only; searched HEAD for `config_reads`, `DEFAULT_KIT` in tests: only fixed-key asserts (`tests/test_sw1_switches.py:186,330`), nothing scans code reads against `install.py DEFAULT_KIT` |
| REACH_DRV | SW2 reach rules, the `done` driver | RETIRED NO REASON | `check_reach` deleted in P3.3 (`681f55d00`); Appendix B #17 gives a step, no reason; rules 1 and 4 have no successor |
| OWNER | CL9b owner's words at `done` | RETIRED NO REASON | Appendix B #4/#5 "retire", no reason; deleted in `6d5437cd0`; restoration planned P3.1c (todo, `docs/CLEANUP-PLAN.md:1101`) |
| FOUND | M19 found work has a home | RETIRED NO REASON | Appendix B #8 "retire", no reason; deleted `6d5437cd0`; restoration P4.0 (todo, `docs/CLEANUP-PLAN.md:1824`) |
| M10 | M10 fix kinds recorded at `done` | RETIRED NO REASON | Appendix B #9 "retire", no reason; deleted `6d5437cd0`; `scan_fix_commits` survives as a command (`kitcore/memory.py`) that nothing runs at done; restoration P4.0 (todo) |
| BREAKS | decision breaks at `done` | RETIRED WITH REASON | Appendix B #11 "retire (the boundary lints replace it)" (`docs/CLEANUP-PLAN.md:2350`) |
| INTENT | IG1/CU1 intent command and read steps | RETIRED WITH REASON | P2.2 Delete list (`docs/CLEANUP-PLAN.md:767`) and As built (`:784-785`); § 2 item 2 (`:288-289`): the audit (D3) replaces the intent gate |
| COVER | CL80/CL87 intent coverage and hollow-test detection | RETIRED WITH REASON | Appendix B #19 "replace with scoped suites + boundaries green" (`docs/CLEANUP-PLAN.md:2357`); deleted `6d5437cd0`. Gap: nothing at HEAD flags a passing test that proves nothing (searched `hollow`, `const_assert`, `proves nothing`) |
| GATEHOOK | IG1 intent gate hook | REPLACED | `kit/hooks/stage_gate.py` (audit gate, `decide`/`free_path`/`part_of` 14/23 lines carried) (P2.2) |
| RED | CL85/RM1 red on main becomes a step | REPLACED | `land` stops on a red main suite, named, no RED post (`6d5437cd0`; P3.1a "A red suite on main stops landing … No RED post" and Delete `record_red`/`close_red` (`docs/CLEANUP-PLAN.md:1011-1013`); P0.3 `:478`); `kit.py red --list/--green` kept (`kitcore/step_new.py:153`) |
| BG | SW1 land in background + relay | REPLACED | BG1 `land --bg`/`done --bg` (`kit/kitcore/_done.py:290-345` `bg_start`/`bg_results`, P3.1b `b8a5d685f`); P2.5 removed the hidden landing (`docs/CLEANUP-PLAN.md:919-921`) |
| TASKDONE | TaskCompleted gate | RETIRED WITH REASON | P2.5 Remove list: "no hidden landing; the orchestrator runs done/land" (`docs/CLEANUP-PLAN.md:919-920`) |
| FOLD | DY1 resume folded to 20,000 bytes | RETIRED WITH REASON | P3.2: brief <= 3,000 bytes by construction, "with no folding" (`docs/CLEANUP-PLAN.md:1113`, test "the folding gone" `:1135`) |
| MAPCMD | `kit.py map` / `map flow` (pour water) / memory joints | RETIRED WITH REASON | P3.3 "`carte` replaces `kit.py map` for the kit itself" (`docs/CLEANUP-PLAN.md:1256-1257`); Appendix F `:2448`. Thin: the reason covers the kit only; the live link-check walk and memory-joints-per-file have no successor for consumer projects |
| MAPEXT | M3/M9/MAP5 hand-added external entries, checks, confirmations | RETIRED NO REASON | deleted in P3.3 (`681f55d00`) without a reason; owner reclassified as lost; restoration P3.3c (todo, `docs/CLEANUP-PLAN.md:1302`) |
| MAP6 | MAP6 domain modules (anchors, touched, check) | RETIRED NO REASON | P3.3 "its index logic goes into carte" (`docs/CLEANUP-PLAN.md:1262`) but `carte` (`kitcore/blueprint.py`) holds no anchors, traps, pipes or diff check; restoration P3.3c (todo) |
| MAPAB | map3 blind A/B quality bar | RETIRED NO REASON | deleted in P3.3 Delete list with no reason; restoration P5.1c (todo, `docs/CLEANUP-PLAN.md:2203`) |
| LS4 | LS4 part stages | RETIRED WITH REASON | P2.2 Delete list (`docs/CLEANUP-PLAN.md:770`): `stage_gate.py` carries the stages |
| LG3 | LG3 no progress between refusals | REPLACED | `kit/kitcore/redo.py:198` `_no_progress` (3/6 lines carried) |
| LOOPMOVED | LG1 loop guard, repeat breaker | REPLACED | `kit/hooks/observe_rules.py` repeat breaker: same call failing the same way 5 times, one line (P2.4, `7aa4a26fb`, `docs/CLEANUP-PLAN.md:895-898`); helpers rewritten there |
| LOOP | LG1 loop guard: lockout, cycles, refused-again, trunk chase, relaunch | RETIRED NO REASON | P2.4 states "tool-lockout is removed" (`docs/CLEANUP-PLAN.md:856-857`) and As built "cycles, refused again, relaunches and the trunk chase went with kit_loop" (`:897-898`): recorded, no because. Only a `done` refused the same way is still caught (`kitcore/redo.py:198`) |
| BRIEF | CL28/RG2 orchestrator reply needs a fresh resume; cut-resume refusal | RETIRED WITH REASON | Appendix A "dropped (brief injected)" (`docs/CLEANUP-PLAN.md:2324`); P2.2 As built "Dropped, as planned" (`:790-792`). Thin: the reply gate survives only in agy MCP `board_reply` |
| SAYONCE | CL38/CL60 say it once: "·" retry, per-prompt reminders | RETIRED WITH REASON | P2.1 Drops (`docs/CLEANUP-PLAN.md:714`, F60 re-pointed); P2.2 As built (`:790-791`); Appendix A `:2325`; length rule -> `guard_rules.py`, R6/R17 -> `save_on_stop.closing_verdict` |
| SAVE | Stop-side hooks (wip, queue stop, web save, usage) | REPLACED | `kit/hooks/save_on_stop.py` (P2.3: crash backup, start-now gate, lease `docs/CLEANUP-PLAN.md:803-813`); `platform.is_remote_session` |
| HOOKINST | install wiring of retired hooks | REPLACED | `install.py:194,256` maps each retired hook to its successor (P2.6) |
| STEP0 | step 0 loads the scanners | REPLACED | `scripts/step0_scan.py` `_load_map_scan` -> `kitcore.map_scan` (P3.3) |
| DEAD | no live caller at base | TEST/DEAD | no code reference at base outside its own file (word grep, tests counted apart) |
| PROBE | one-off review probes | TEST/DEAD | review probe scripts run by hand once; intent probe deleted with its gate (`6d5437cd0`) |

## Every non-MOVED item

`lines` = body lines found at head / distinctive body lines (with the head file holding most). `refs` = code references at base outside its own definition (t = test files naming it).

### RETIRED NO REASON (145)

| Name | File at base | Cluster | lines | refs |
|---|---|---|---|---|
| `_ledger_ids` (def) | `scripts/kit.py:3663` | FOUND | 0/4  | 1, t1 |
| `found_work` (def) | `scripts/kit.py:3676` | FOUND | 1/23 `kit/ledger.py` | 2, t1 |
| `found_work_errors` (def) | `scripts/kit.py:3713` | FOUND | 0/5  | 2, t1 |
| `SAME_FAIL` (const) | `kit/hooks/kit_loop.py:37` | LOOP | 0/1  | 3, t0 |
| `KIT_SAME_REFUSAL` (const) | `kit/hooks/kit_loop.py:41` | LOOP | 0/1  | 2, t0 |
| `KIT_REFUSALS` (const) | `kit/hooks/kit_loop.py:45` | LOOP | 0/1  | 4, t0 |
| `BOARD_SAME_REFUSAL` (const) | `kit/hooks/kit_loop.py:49` | LOOP | 0/1  | 3, t0 |
| `CYCLE_REPS` (const) | `kit/hooks/kit_loop.py:52` | LOOP | 0/1  | 4, t0 |
| `CYCLE_MAX` (const) | `kit/hooks/kit_loop.py:55` | LOOP | 0/0  | 2, t0 |
| `TRUNK_MERGES` (const) | `kit/hooks/kit_loop.py:59` | LOOP | 0/0  | 5, t1 |
| `TRUNK_MINUTES` (const) | `kit/hooks/kit_loop.py:63` | LOOP | 0/0  | 6, t1 |
| `FAIL_WINDOW` (const) | `kit/hooks/kit_loop.py:71` | LOOP | 0/1  | 1, t0 |
| `READ_PROGS` (const) | `kit/hooks/kit_loop.py:73` | LOOP | 0/2  | 1, t0 |
| `READ_TOOLS` (const) | `kit/hooks/kit_loop.py:75` | LOOP | 0/4  | 2, t0 |
| `EDIT_TOOLS` (const) | `kit/hooks/kit_loop.py:79` | LOOP | 0/2  | 2, t0 |
| `REFUSAL_RX` (const) | `kit/hooks/kit_loop.py:82` | LOOP | 0/2  | 1, t0 |
| `KIT_RX` (const) | `kit/hooks/kit_loop.py:85` | LOOP | 0/1  | 3, t0 |
| `TEST_RX` (const) | `kit/hooks/kit_loop.py:86` | LOOP | 0/2  | 2, t0 |
| `TRUNK_RX` (const) | `kit/hooks/kit_loop.py:88` | LOOP | 0/1  | 2, t0 |
| `classify` (def) | `kit/hooks/kit_loop.py:143` | LOOP | 1/32 `kit/hooks/observe_rules.py` | 7, t4 |
| `KIT_REFUSED_RX` (const) | `kit/hooks/kit_loop.py:205` | LOOP | 0/2  | 1, t0 |
| `FIX_RX` (const) | `kit/hooks/kit_loop.py:230` | LOOP | 0/1  | 1, t0 |
| `detect` (def) | `kit/hooks/kit_loop.py:281` | LOOP | 0/57  | 6, t2 |
| `trunk_merges` (def) | `kit/hooks/kit_loop.py:372` | LOOP | 6/19 `kit/hooks/guard_rules.py` | 3, t2 |
| `ALLOWED_WHILE_STOPPED` (const) | `kit/hooks/kit_loop.py:415` | LOOP | 0/2  | 1, t0 |
| `stop_line` (def) | `kit/hooks/kit_loop.py:483` | LOOP | 0/3  | 1, t1 |
| `say_line` (def) | `kit/hooks/kit_loop.py:489` | LOOP | 0/1  | 1, t0 |
| `on_post` (def) | `kit/hooks/kit_loop.py:493` | LOOP | 5/22 `kit/hooks/observe_rules.py` | 3, t1 |
| `on_pre` (def) | `kit/hooks/kit_loop.py:533` | LOOP | 3/11 `kit/hooks/observe_rules.py` | 1, t1 |
| `record_step_fix` (def) | `scripts/kit.py:15330` | M10 | 0/8  | 1, t2 |
| `MODULES_REL` (const) | `scripts/map_modules.py:38` | MAP6 | 0/1  | 5, t1 |
| `SECTIONS` (const) | `scripts/map_modules.py:39` | MAP6 | 0/1  | 1, t1 |
| `DOMAIN_RE` (const) | `scripts/map_modules.py:40` | MAP6 | 0/1  | 1, t0 |
| `SKIP_SEARCH` (const) | `scripts/map_modules.py:41` | MAP6 | 0/1  | 2, t0 |
| `CMD_HOMES` (const) | `scripts/map_modules.py:42` | MAP6 | 0/1  | 1, t0 |
| `modules_dir` (def) | `scripts/map_modules.py:48` | MAP6 | 0/1  | 3, t0 |
| `domains` (def) | `scripts/map_modules.py:52` | MAP6 | 1/3 `kit/kitcore/compact.py` | 21, t2 |
| `load_all` (def) | `scripts/map_modules.py:75` | MAP6 | 0/2  | 3, t1 |
| `anchors_of` (def) | `scripts/map_modules.py:94` | MAP6 | 1/10 `kit/kitcore/checkout.py` | 3, t2 |
| `_short` (def) | `scripts/map_modules.py:111` | MAP6 | 1/2 `kit/kitcore/common.py` | 41, t1 |
| `Resolver` (class) | `scripts/map_modules.py:118` | MAP6 | 5/124 `scripts/step0_scan.py` | 9, t2 |
| `Resolver.__init__` (def) | `scripts/map_modules.py:121` | MAP6 | 0/2  | 23, t20 |
| `Resolver.files` (def) | `scripts/map_modules.py:126` | MAP6 | 1/9 `install.py` | 898, t84 |
| `Resolver.text` (def) | `scripts/map_modules.py:142` | MAP6 | 0/5  | 1652, t176 |
| `Resolver.tree` (def) | `scripts/map_modules.py:151` | MAP6 | 0/5  | 225, t27 |
| `Resolver._exists` (def) | `scripts/map_modules.py:160` | MAP6 | 0/1  | 3, t0 |
| `Resolver._py_name` (def) | `scripts/map_modules.py:164` | MAP6 | 1/10 `kit/kitcore/doctor.py` | 1, t0 |
| `Resolver._py_nested` (def) | `scripts/map_modules.py:191` | MAP6 | 1/2 `scripts/limits_audit.py` | 1, t0 |
| `Resolver._js_name` (def) | `scripts/map_modules.py:197` | MAP6 | 0/5  | 2, t0 |
| `Resolver._text_name` (def) | `scripts/map_modules.py:207` | MAP6 | 0/3  | 2, t0 |
| `Resolver.name_in` (def) | `scripts/map_modules.py:214` | MAP6 | 1/7 `scripts/step0_scan.py` | 1, t0 |
| `Resolver.literal_in` (def) | `scripts/map_modules.py:225` | MAP6 | 0/3  | 2, t0 |
| `Resolver.script` (def) | `scripts/map_modules.py:233` | MAP6 | 0/6  | 212, t40 |
| `Resolver.sub_in` (def) | `scripts/map_modules.py:243` | MAP6 | 0/4  | 1, t0 |
| `Resolver.route` (def) | `scripts/map_modules.py:254` | MAP6 | 0/12  | 150, t14 |
| `Resolver.resolve` (def) | `scripts/map_modules.py:276` | MAP6 | 1/36 `kit/kitcore/queue_order.py` | 159, t93 |
| `resolve` (def) | `scripts/map_modules.py:360` | MAP6 | 0/1  | 159, t93 |
| `shape_errors` (def) | `scripts/map_modules.py:366` | MAP6 | 1/19 `kit/hooks/task_sync.py` | 1, t1 |
| `check` (def) | `scripts/map_modules.py:394` | MAP6 | 0/13  | 881, t144 |
| `anchor_file` (def) | `scripts/map_modules.py:420` | MAP6 | 0/5  | 2, t1 |
| `touched` (def) | `scripts/map_modules.py:430` | MAP6 | 0/9  | 65, t13 |
| `covered` (def) | `scripts/map_modules.py:449` | MAP6 | 0/5  | 20, t5 |
| `_at` (def) | `scripts/map_modules.py:464` | MAP6 | 0/3  | 3, t0 |
| `render` (def) | `scripts/map_modules.py:472` | MAP6 | 0/30  | 82, t7 |
| `render.a` (def) | `scripts/map_modules.py:480` | MAP6 | 0/9  | 15619, t204 |
| `main` (def) | `scripts/map_modules.py:516` | MAP6 | 1/9 `install.py` | 437, t179 |
| `DEFAULT_KEY` (const) | `scripts/map_ab.py:41` | MAPAB | 0/1  | 2, t2 |
| `LABELS` (const) | `scripts/map_ab.py:42` | MAPAB | 0/0  | 4, t0 |
| `ARM_LEAK_FIELDS` (const) | `scripts/map_ab.py:44` | MAPAB | 0/1  | 1, t1 |
| `MAP_TOUCH` (const) | `scripts/map_ab.py:46` | MAPAB | 0/1  | 0, t0 |
| `Refused` (class) | `scripts/map_ab.py:49` | MAPAB | 0/0  | 24, t11 |
| `load_key` (def) | `scripts/map_ab.py:54` | MAPAB | 0/15  | 3, t1 |
| `checks` (def) | `scripts/map_ab.py:76` | MAPAB | 0/3  | 122, t34 |
| `NEGATION` (const) | `scripts/map_ab.py:84` | MAPAB | 0/1  | 1, t0 |
| `_affirmed` (def) | `scripts/map_ab.py:87` | MAPAB | 0/3  | 1, t0 |
| `is_right` (def) | `scripts/map_ab.py:96` | MAPAB | 0/1  | 0, t1 |
| `parse_arms` (def) | `scripts/map_ab.py:102` | MAPAB | 0/9  | 1, t1 |
| `make_seal` (def) | `scripts/map_ab.py:117` | MAPAB | 0/5  | 1, t1 |
| `check_seal` (def) | `scripts/map_ab.py:128` | MAPAB | 0/15  | 2, t1 |
| `plan` (def) | `scripts/map_ab.py:151` | MAPAB | 0/17  | 166, t26 |
| `PROMPT_HEAD` (const) | `scripts/map_ab.py:176` | MAPAB | 0/4  | 1, t0 |
| `PLAN_HEAD` (const) | `scripts/map_ab.py:180` | MAPAB | 0/6  | 1, t0 |
| `ARM_HINT` (const) | `scripts/map_ab.py:186` | MAPAB | 0/20  | 4, t0 |
| `prompt_for` (def) | `scripts/map_ab.py:212` | MAPAB | 0/7  | 1, t0 |
| `NEVER_IN_TRIAL` (const) | `scripts/map_ab.py:226` | MAPAB | 0/3  | 1, t1 |
| `NEVER_GLOBS` (const) | `scripts/map_ab.py:229` | MAPAB | 0/1  | 1, t0 |
| `CARTE_FILE` (const) | `scripts/map_ab.py:230` | MAPAB | 0/1  | 3, t1 |
| `FLOW_CACHES` (const) | `scripts/map_ab.py:231` | MAPAB | 0/1  | 1, t1 |
| `_strip_ledger` (def) | `scripts/map_ab.py:234` | MAPAB | 1/8 `scripts/cleanup_metrics.py` | 1, t0 |
| `workdir_for` (def) | `scripts/map_ab.py:253` | MAPAB | 3/46 `kit/kitcore/doctor.py` | 1, t2 |
| `parse_stream` (def) | `scripts/map_ab.py:315` | MAPAB | 3/18 `scripts/token_probe.py` | 1, t1 |
| `FORBID` (const) | `scripts/map_ab.py:341` | MAPAB | 0/6  | 4, t1 |
| `KEY_TOUCH` (const) | `scripts/map_ab.py:349` | MAPAB | 0/1  | 3, t0 |
| `touched_map` (def) | `scripts/map_ab.py:352` | MAPAB | 0/2  | 2, t1 |
| `run_one` (def) | `scripts/map_ab.py:358` | MAPAB | 1/11 `scripts/canary.py` | 1, t0 |
| `Aborted` (class) | `scripts/map_ab.py:376` | MAPAB | 0/0  | 1, t2 |
| `reflag` (def) | `scripts/map_ab.py:380` | MAPAB | 0/5  | 3, t1 |
| `trial_done` (def) | `scripts/map_ab.py:394` | MAPAB | 1/5 `scripts/measure_limits.py` | 1, t0 |
| `run` (def) | `scripts/map_ab.py:407` | MAPAB | 0/34  | 1234, t175 |
| `run.arm_of` (def) | `scripts/map_ab.py:421` | MAPAB | 0/1  | 2, t0 |
| `run.one` (def) | `scripts/map_ab.py:424` | MAPAB | 0/17  | 1496, t154 |
| `grade_answers` (def) | `scripts/map_ab.py:460` | MAPAB | 0/9  | 1, t1 |
| `grade` (def) | `scripts/map_ab.py:477` | MAPAB | 0/9  | 4, t3 |
| `tabulate` (def) | `scripts/map_ab.py:491` | MAPAB | 0/20  | 1, t1 |
| `pick_winner` (def) | `scripts/map_ab.py:523` | MAPAB | 0/15  | 1, t1 |
| `pick_winner.rate` (def) | `scripts/map_ab.py:529` | MAPAB | 0/1  | 10, t2 |
| `bar` (def) | `scripts/map_ab.py:545` | MAPAB | 0/3  | 195, t18 |
| `unblind` (def) | `scripts/map_ab.py:552` | MAPAB | 0/11  | 4, t2 |
| `table_md` (def) | `scripts/map_ab.py:567` | MAPAB | 1/14 `kit/kitcore/_map_render.py` | 1, t1 |
| `_write` (def) | `scripts/map_ab.py:593` | MAPAB | 1/3 `kit/board/board_token.py` | 14, t2 |
| `main` (def) | `scripts/map_ab.py:606` | MAPAB | 4/25 `scripts/device.py` | 437, t179 |
| `check_map` (def) | `scripts/kit.py:7066` | MAPEXT | 3/12 `kit/board/board_server.py` | 1, t5 |
| `EXTERNAL_DOMAIN` (const) | `scripts/kit_map.py:1359` | MAPEXT | 0/1  | 1, t0 |
| `unlinked` (def) | `scripts/kit_map.py:2304` | MAPEXT | 0/17  | 3, t0 |
| `add_external_thing` (def) | `scripts/kit_map.py:2359` | MAPEXT | 4/36 `kit/kitcore/map_scan.py` | 2, t2 |
| `_save_thing` (def) | `scripts/kit_map.py:2403` | MAPEXT | 0/19  | 1, t0 |
| `confirm_probe` (def) | `scripts/kit_map.py:2433` | MAPEXT | 3/20 `kit/kitcore/map_scan.py` | 1, t1 |
| `_outside_map` (def) | `scripts/kit_map.py:3054` | MAPEXT | 1/2 `kit/kitcore/board_git.py` | 1, t0 |
| `covers` (def) | `scripts/kit_map.py:3060` | MAPEXT | 0/9  | 31, t12 |
| `stretch` (def) | `scripts/kit_map.py:3077` | MAPEXT | 3/28 `kit/kitcore/map_scan.py` | 14, t4 |
| `step_files` (def) | `scripts/kit_map.py:3116` | MAPEXT | 1/12 `kit/kitcore/board_git.py` | 1, t0 |
| `check_his_words` (def) | `scripts/kit.py:5463` | OWNER | 0/11  | 2, t3 |
| `check_asked` (def) | `scripts/kit.py:5481` | OWNER | 0/16  | 1, t4 |
| `plain_notes` (def) | `scripts/kit.py:7004` | OWNER | 0/9  | 1, t4 |
| `REACH_DEFAULTS` (const) | `scripts/kit.py:7105` | REACH_CFG | 0/1  | 6, t0 |
| `_default_kit` (def) | `scripts/kit.py:7480` | REACH_CFG | 2/6 `kit/kitcore/form.py` | 2, t0 |
| `_default_kit.conv` (def) | `scripts/kit.py:7489` | REACH_CFG | 1/3 `scripts/limits_audit.py` | 2, t4 |
| `_NO_DEFAULT` (const) | `scripts/kit.py:7500` | REACH_CFG | 0/1  | 10, t0 |
| `config_reads` (def) | `scripts/kit.py:7503` | REACH_CFG | 3/33 `kit/kitcore/form.py` | 3, t0 |
| `config_reads.scope.lit` (def) | `scripts/kit.py:7535` | REACH_CFG | 0/1  | 36, t0 |
| `_reach_code_files` (def) | `scripts/kit.py:7570` | REACH_CFG | 0/2  | 1, t0 |
| `_val_token` (def) | `scripts/kit.py:7575` | REACH_CFG | 0/1  | 6, t0 |
| `reach_config` (def) | `scripts/kit.py:7579` | REACH_CFG | 0/51  | 1, t0 |
| `REACH_TEXT_GLOBS` (const) | `scripts/kit.py:7093` | REACH_CMD | 0/2  | 1, t0 |
| `REACH_GUIDE_GLOBS` (const) | `scripts/kit.py:7095` | REACH_CMD | 0/1  | 1, t0 |
| `REACH_SKIP` (const) | `scripts/kit.py:7096` | REACH_CMD | 0/1  | 1, t0 |
| `REACH_WORDS` (const) | `scripts/kit.py:7097` | REACH_CMD | 0/4  | 2, t1 |
| `_literal_of` (def) | `scripts/kit.py:7213` | REACH_CMD | 1/3 `kit/kitcore/form.py` | 1, t0 |
| `named_missing_commands` (def) | `scripts/kit.py:7229` | REACH_CMD | 0/9  | 1, t2 |
| `_indexed` (def) | `scripts/kit.py:7247` | REACH_CMD | 0/4  | 2, t0 |
| `reach_commands` (def) | `scripts/kit.py:7258` | REACH_CMD | 0/22  | 1, t0 |
| `_Tree.files` (def) | `scripts/kit.py:7144` | REACH_DRV | 0/4  | 898, t84 |
| `_reach_match` (def) | `scripts/kit.py:7151` | REACH_DRV | 0/2  | 2, t0 |
| `_reach_changed` (def) | `scripts/kit.py:7156` | REACH_DRV | 0/3  | 1, t0 |
| `check_reach` (def) | `scripts/kit.py:7648` | REACH_DRV | 0/14  | 1, t1 |

### RETIRED WITH REASON (128)

| Name | File at base | Cluster | lines | refs |
|---|---|---|---|---|
| `decision_breaks` (def) | `scripts/kit.py:15343` | BREAKS | 2/7 `kit/kitcore/memory.py` | 1, t3 |
| `COMMENTS` (const) | `kit/hooks/kit_brief_guard.py:40` | BRIEF | 0/1  | 1, t3 |
| `REPLY_CMD` (const) | `kit/hooks/kit_brief_guard.py:41` | BRIEF | 0/1  | 1, t0 |
| `REPLY_WRITE` (const) | `kit/hooks/kit_brief_guard.py:43` | BRIEF | 0/1  | 1, t0 |
| `BRIEF_CMD` (const) | `kit/hooks/kit_brief_guard.py:44` | BRIEF | 0/1  | 1, t0 |
| `CUT_RESUME` (const) | `kit/hooks/kit_brief_guard.py:48` | BRIEF | 0/1  | 2, t0 |
| `ORCH_RESUME` (const) | `kit/hooks/kit_brief_guard.py:49` | BRIEF | 0/1  | 2, t0 |
| `ORCH_SUFFIX` (const) | `kit/hooks/kit_brief_guard.py:50` | BRIEF | 0/1  | 2, t0 |
| `DEFAULT_MAX_AGE_MIN` (const) | `kit/hooks/kit_brief_guard.py:53` | BRIEF | 0/1  | 3, t1 |
| `DELTA_TIMEOUT_S` (const) | `kit/hooks/kit_brief_guard.py:55` | BRIEF | 0/1  | 1, t0 |
| `NOTHING_NEW` (const) | `kit/hooks/kit_brief_guard.py:56` | BRIEF | 0/1  | 1, t0 |
| `CHANGED` (const) | `kit/hooks/kit_brief_guard.py:57` | BRIEF | 0/1  | 1, t1 |
| `WAY` (const) | `kit/hooks/kit_brief_guard.py:58` | BRIEF | 0/1  | 2, t0 |
| `sid_of` (def) | `kit/hooks/kit_brief_guard.py:61` | BRIEF | 0/2  | 7, t0 |
| `stamp_dir` (def) | `kit/hooks/kit_brief_guard.py:66` | BRIEF | 0/1  | 7, t0 |
| `max_age_min` (def) | `kit/hooks/kit_brief_guard.py:70` | BRIEF | 1/3 `kit/web_takeover.py` | 9, t0 |
| `brief_age_min` (def) | `kit/hooks/kit_brief_guard.py:77` | BRIEF | 0/2  | 2, t0 |
| `_stamped` (def) | `kit/hooks/kit_brief_guard.py:87` | BRIEF | 0/1  | 2, t0 |
| `cut_resume_refused` (def) | `kit/hooks/kit_brief_guard.py:92` | BRIEF | 0/4  | 2, t0 |
| `kit_py` (def) | `kit/hooks/kit_brief_guard.py:102` | BRIEF | 2/4 `kit/hooks/sessions.py` | 45, t1 |
| `board_delta` (def) | `kit/hooks/kit_brief_guard.py:111` | BRIEF | 2/16 `kit/kitcore/compact.py` | 2, t0 |
| `stamp` (def) | `kit/hooks/kit_brief_guard.py:135` | BRIEF | 1/3 `kit/board/mcp_stdio.py` | 134, t16 |
| `is_orchestrator` (def) | `kit/hooks/kit_brief_guard.py:144` | BRIEF | 1/3 `kit/hooks/observe_rules.py` | 21, t5 |
| `_file_json` (def) | `kit/hooks/kit_brief_guard.py:153` | BRIEF | 3/4 `kit/ledger.py` | 1, t0 |
| `_write_has_reply` (def) | `kit/hooks/kit_brief_guard.py:163` | BRIEF | 0/4  | 2, t0 |
| `is_reply` (def) | `kit/hooks/kit_brief_guard.py:172` | BRIEF | 4/10 `kit/hooks/guard_rules.py` | 6, t0 |
| `refuse` (def) | `kit/hooks/kit_brief_guard.py:187` | BRIEF | 2/2 `kit/hooks/guard_rules.py` | 34, t13 |
| `main` (def) | `kit/hooks/kit_brief_guard.py:201` | BRIEF | 6/42 `kit/hooks/observe_rules.py` | 437, t179 |
| `prompt_context` (def) | `kit/hooks/kit_brief_guard.py:262` | BRIEF | 0/7  | 1, t0 |
| `test_results` (def) | `scripts/kit.py:7916` | COVER | 0/24  | 2, t1 |
| `_hollow_why` (def) | `scripts/kit.py:7966` | COVER | 0/18  | 1, t0 |
| `_hollow_why.const_assert` (def) | `scripts/kit.py:7977` | COVER | 0/5  | 1, t0 |
| `_touches_project` (def) | `scripts/kit.py:7999` | COVER | 0/18  | 1, t0 |
| `hollow_tests` (def) | `scripts/kit.py:8028` | COVER | 2/18 `kit/kitcore/goal_audit.py` | 1, t1 |
| `intent_coverage` (def) | `scripts/kit.py:8069` | COVER | 1/50 `kit/kitcore/form.py` | 5, t3 |
| `RESUME_BYTES` (const) | `scripts/kit.py:14129` | FOLD | 0/1  | 2, t2 |
| `RESUME_FOLD_NOTE` (const) | `scripts/kit.py:14130` | FOLD | 0/2  | 1, t0 |
| `_FOLD_ORDER` (const) | `scripts/kit.py:14133` | FOLD | 0/2  | 2, t0 |
| `_ITEM` (const) | `scripts/kit.py:14135` | FOLD | 0/1  | 3, t0 |
| `_fold_rank` (def) | `scripts/kit.py:14138` | FOLD | 0/3  | 1, t0 |
| `_fold_item` (def) | `scripts/kit.py:14145` | FOLD | 0/10  | 2, t0 |
| `resume_fit` (def) | `scripts/kit.py:14174` | FOLD | 0/36  | 2, t1 |
| `resume_fit.stage_repeats` (def) | `scripts/kit.py:14194` | FOLD | 0/4  | 1, t0 |
| `resume_fit.stage_history` (def) | `scripts/kit.py:14208` | FOLD | 0/1  | 1, t0 |
| `resume_fit.stage_detail` (def) | `scripts/kit.py:14211` | FOLD | 0/1  | 1, t0 |
| `resume_fit.stage_goals` (def) | `scripts/kit.py:14214` | FOLD | 0/1  | 1, t0 |
| `resume_fit.stage_cut` (def) | `scripts/kit.py:14217` | FOLD | 0/2  | 2, t0 |
| `resume_fit.stage_ids` (def) | `scripts/kit.py:14221` | FOLD | 0/1  | 1, t0 |
| `resume_fit.whole` (def) | `scripts/kit.py:14224` | FOLD | 0/4  | 182, t38 |
| `_part_tip` (def) | `scripts/kit.py:5696` | INTENT | 1/5 `kit/kitcore/posts.py` | 1, t0 |
| `first_code_commit_at` (def) | `scripts/kit.py:7793` | INTENT | 1/7 `kit/kitcore/form.py` | 1, t1 |
| `READ_STEPS` (const) | `scripts/kit.py:8591` | INTENT | 0/2  | 2, t0 |
| `_read_dir` (def) | `scripts/kit.py:8595` | INTENT | 0/1  | 2, t0 |
| `mark_read` (def) | `scripts/kit.py:8599` | INTENT | 1/4 `kit/clerk/clerk_pending.py` | 2, t1 |
| `unread_steps` (def) | `scripts/kit.py:8610` | INTENT | 1/7 `scripts/measure_limits.py` | 1, t2 |
| `_intent_first_call` (def) | `scripts/kit.py:8625` | INTENT | 0/6  | 1, t0 |
| `intent_dated` (def) | `scripts/kit.py:8641` | INTENT | 1/3 `kit/kitcore/review.py` | 1, t0 |
| `post_intent` (def) | `scripts/kit.py:8648` | INTENT | 5/23 `kit/kitcore/form.py` | 2, t1 |
| `STAGES` (const) | `scripts/part_stages.py:26` | LS4 | 0/32  | 4, t1 |
| `STAGE_IDS` (const) | `scripts/part_stages.py:70` | LS4 | 0/1  | 5, t1 |
| `HOOK_ROLES` (const) | `scripts/part_stages.py:74` | LS4 | 0/22  | 2, t0 |
| `ROLE_STAGES` (const) | `scripts/part_stages.py:103` | LS4 | 0/32  | 3, t1 |
| `role_gaps` (def) | `scripts/part_stages.py:147` | LS4 | 0/4  | 0, t1 |
| `SKIPS` (const) | `scripts/part_stages.py:157` | LS4 | 0/38  | 1, t1 |
| `skip_problems` (def) | `scripts/part_stages.py:199` | LS4 | 0/4  | 0, t1 |
| `agy_carriers` (def) | `scripts/part_stages.py:207` | LS4 | 0/2  | 0, t1 |
| `unmapped` (def) | `scripts/part_stages.py:213` | LS4 | 0/1  | 0, t1 |
| `hooks` (def) | `scripts/part_stages.py:220` | LS4 | 0/6  | 372, t91 |
| `sections` (def) | `scripts/part_stages.py:233` | LS4 | 0/9  | 75, t20 |
| `_owner` (def) | `scripts/part_stages.py:252` | LS4 | 0/3  | 1, t0 |
| `slice_resume` (def) | `scripts/part_stages.py:262` | LS4 | 0/6  | 2, t1 |
| `stage_of` (def) | `scripts/part_stages.py:281` | LS4 | 1/16 `kit/kitcore/steps.py` | 2, t1 |
| `stage_of.read_by_me` (def) | `scripts/part_stages.py:289` | LS4 | 1/3 `kit/kitcore/steps.py` | 2, t0 |
| `PROOF` (const) | `scripts/part_stages.py:315` | LS4 | 0/7  | 3, t1 |
| `ROLE_STAGES` (const) | `scripts/part_stages.py:325` | LS4 | 0/2  | 3, t1 |
| `COMMAND_STAGE` (const) | `scripts/part_stages.py:330` | LS4 | 0/7  | 2, t0 |
| `intent_gaps` (def) | `scripts/part_stages.py:341` | LS4 | 0/11  | 0, t1 |
| `stage_of_command` (def) | `scripts/part_stages.py:361` | LS4 | 0/2  | 1, t1 |
| `gate` (def) | `scripts/part_stages.py:369` | LS4 | 0/6  | 97, t45 |
| `_commits_ahead` (def) | `scripts/part_stages.py:382` | LS4 | 1/4 `kit/hooks/stage_gate.py` | 1, t0 |
| `real_resume` (def) | `scripts/part_stages.py:393` | LS4 | 0/9  | 1, t1 |
| `main` (def) | `scripts/part_stages.py:416` | LS4 | 0/17  | 437, t179 |
| `_map_flow` (def) | `scripts/kit.py:15259` | MAPCMD | 3/8 `kit/board/board_server.py` | 1, t0 |
| `_map_cmd` (def) | `scripts/kit.py:15274` | MAPCMD | 3/15 `kit/board/board_server.py` | 1, t0 |
| `_modules` (def) | `scripts/kit_map.py:2263` | MAPCMD | 3/4 `kit/board/board_server.py` | 5, t0 |
| `load_added` (def) | `scripts/kit_map.py:2271` | MAPCMD | 0/7  | 11, t2 |
| `run_check` (def) | `scripts/kit_map.py:3010` | MAPCMD | 6/14 `kit/kitcore/map_scan.py` | 6, t2 |
| `check` (def) | `scripts/kit_map.py:3688` | MAPCMD | 6/40 `kit/kitcore/map_scan.py` | 881, t144 |
| `_fold` (def) | `scripts/kit_map.py:3755` | MAPCMD | 0/1  | 7, t0 |
| `load_map` (def) | `scripts/kit_map.py:3760` | MAPCMD | 3/6 `kit/kitcore/map_scan.py` | 1, t0 |
| `_flow_links` (def) | `scripts/kit_map.py:3772` | MAPCMD | 1/5 `kit/kitcore/_map_workflow.py` | 1, t0 |
| `resolve_start` (def) | `scripts/kit_map.py:3782` | MAPCMD | 0/15  | 2, t0 |
| `nearest` (def) | `scripts/kit_map.py:3812` | MAPCMD | 0/5  | 17, t3 |
| `_bfs` (def) | `scripts/kit_map.py:3825` | MAPCMD | 0/12  | 1, t0 |
| `_path_to` (def) | `scripts/kit_map.py:3850` | MAPCMD | 0/11  | 1, t0 |
| `flow` (def) | `scripts/kit_map.py:3880` | MAPCMD | 1/52 `kit/board/board_token.py` | 26, t10 |
| `MEMORY_DIRS` (const) | `scripts/kit_map.py:3967` | MAPCMD | 0/1  | 1, t0 |
| `MEM_SKIP` (const) | `scripts/kit_map.py:3968` | MAPCMD | 0/1  | 3, t0 |
| `_memory_dir` (def) | `scripts/kit_map.py:3972` | MAPCMD | 0/3  | 4, t0 |
| `read_ledger` (def) | `scripts/kit_map.py:3979` | MAPCMD | 0/6  | 1, t0 |
| `_part_ids` (def) | `scripts/kit_map.py:3994` | MAPCMD | 0/2  | 5, t0 |
| `_commits_by_part` (def) | `scripts/kit_map.py:4004` | MAPCMD | 0/9  | 1, t0 |
| `_board_posts` (def) | `scripts/kit_map.py:4026` | MAPCMD | 6/19 `kit/hooks/task_sync.py` | 1, t0 |
| `_funcs_by_part` (def) | `scripts/kit_map.py:4058` | MAPCMD | 0/21  | 1, t0 |
| `build_memory` (def) | `scripts/kit_map.py:4090` | MAPCMD | 1/58 `kit/ledger.py` | 1, t0 |
| `load_memory` (def) | `scripts/kit_map.py:4176` | MAPCMD | 1/12 `scripts/measure_limits.py` | 1, t0 |
| `memory_for` (def) | `scripts/kit_map.py:4204` | MAPCMD | 0/12  | 1, t0 |
| `render_memory` (def) | `scripts/kit_map.py:4222` | MAPCMD | 0/11  | 1, t0 |
| `_short_check` (def) | `scripts/kit_map.py:4242` | MAPCMD | 0/4  | 1, t0 |
| `render_flow` (def) | `scripts/kit_map.py:4258` | MAPCMD | 0/27  | 1, t1 |
| `flow_main` (def) | `scripts/kit_map.py:4297` | MAPCMD | 2/18 `scripts/device.py` | 4, t0 |
| `main` (def) | `scripts/kit_map.py:4324` | MAPCMD | 5/69 `scripts/run_all_tests.py` | 437, t179 |
| `REACH_MODULES` (const) | `scripts/kit.py:7106` | REACH_MAP | 0/1  | 1, t0 |
| `_public_defs` (def) | `scripts/kit.py:7421` | REACH_MAP | 1/3 `kit/kitcore/form.py` | 2, t0 |
| `_module_index` (def) | `scripts/kit.py:7431` | REACH_MAP | 0/6  | 1, t0 |
| `reach_map` (def) | `scripts/kit.py:7447` | REACH_MAP | 0/12  | 2, t0 |
| `BOARD_WRITE_RE` (const) | `kit/hooks/kit_say_it_once.py:52` | SAYONCE | 0/1  | 2, t0 |
| `LAST_STEP_RE` (const) | `kit/hooks/kit_say_it_once.py:56` | SAYONCE | 0/2  | 4, t0 |
| `LAST_LINE` (const) | `kit/hooks/kit_say_it_once.py:59` | SAYONCE | 0/1  | 2, t0 |
| `talk` (def) | `kit/hooks/kit_say_it_once.py:62` | SAYONCE | 0/1  | 55, t6 |
| `not_typed` (def) | `kit/hooks/kit_say_it_once.py:158` | SAYONCE | 0/6  | 3, t0 |
| `owner_typed` (def) | `kit/hooks/kit_say_it_once.py:170` | SAYONCE | 0/1  | 2, t0 |
| `chat_verbose` (def) | `kit/hooks/kit_say_it_once.py:177` | SAYONCE | 0/2  | 2, t2 |
| `stop_verdict` (def) | `kit/hooks/kit_say_it_once.py:250` | SAYONCE | 2/7 `kit/hooks/guard_rules.py` | 3, t4 |
| `inject` (def) | `kit/hooks/kit_say_it_once.py:266` | SAYONCE | 1/1 `kit/hooks/stage_gate.py` | 3, t0 |
| `claude_context` (def) | `kit/hooks/kit_say_it_once.py:270` | SAYONCE | 1/1 `kit/hooks/stage_gate.py` | 4, t0 |
| `main` (def) | `kit/hooks/kit_say_it_once.py:274` | SAYONCE | 35/100 `kit/hooks/guard_rules.py` | 437, t179 |
| `on_completed_event` (def) | `kit/hooks/kit_task_train.py:126` | TASKDONE | 1/7 `kit/hooks/task_sync.py` | 1, t0 |

### REPLACED (91)

| Name | File at base | Cluster | lines | refs |
|---|---|---|---|---|
| `land_relay` (def) | `kit/hooks/kit_task_train.py:140` | BG | 4/17 `kit/handover.py` | 1, t1 |
| `LAND_RUNNER` (const) | `scripts/kit.py:12911` | BG | 3/9 `kit/kitcore/resume_delta.py` | 1, t0 |
| `land_dir` (def) | `scripts/kit.py:12927` | BG | 0/1  | 1, t0 |
| `land_in_background` (def) | `scripts/kit.py:12931` | BG | 4/14 `kit/clerk/clerk_pending.py` | 1, t1 |
| `_real` (def) | `kit/hooks/kit_intent_gate.py:132` | GATEHOOK | 0/1  | 7, t3 |
| `has_intent` (def) | `kit/hooks/kit_intent_gate.py:152` | GATEHOOK | 0/4  | 1, t0 |
| `_sid` (def) | `kit/hooks/kit_intent_gate.py:178` | GATEHOOK | 0/2  | 6, t0 |
| `_state_path` (def) | `kit/hooks/kit_intent_gate.py:183` | GATEHOOK | 0/1  | 4, t1 |
| `part_of` (def) | `kit/hooks/kit_intent_gate.py:205` | GATEHOOK | 3/7 `kit/hooks/stage_gate.py` | 3, t1 |
| `refusal` (def) | `kit/hooks/kit_intent_gate.py:219` | GATEHOOK | 0/5  | 167, t43 |
| `MESSAGE_GUARD` (const) | `install.py:56` | HOOKINST | 0/1  | 7, t0 |
| `_landed` (def) | `kit/landing.py:486` | LANDED | 6/11 `kit/kitcore/landing.py` | 3, t1 |
| `_is_generated` (def) | `scripts/kit.py:12093` | LANDED | 1/1 `kit/kitcore/landing.py` | 1, t0 |
| `_only_generated` (def) | `scripts/kit.py:12097` | LANDED | 0/1  | 1, t0 |
| `_MERGES` (const) | `scripts/kit.py:12111` | LANDED | 0/0  | 3, t3 |
| `_trunk_merges` (def) | `scripts/kit.py:12114` | LANDED | 0/6  | 2, t0 |
| `_names_step` (def) | `scripts/kit.py:12157` | LANDED | 3/3 `kit/kitcore/state.py` | 4, t1 |
| `_shared_branch` (def) | `scripts/kit.py:12165` | LANDED | 1/5 `kit/kitcore/state.py` | 1, t0 |
| `_branch_tip` (def) | `scripts/kit.py:12174` | LANDED | 0/2  | 2, t0 |
| `_TRUNK_LINE` (const) | `scripts/kit.py:12179` | LANDED | 0/0  | 4, t1 |
| `_trunk_line` (def) | `scripts/kit.py:12182` | LANDED | 0/4  | 1, t0 |
| `step_own_commits` (def) | `scripts/kit.py:12192` | LANDED | 6/19 `kit/kitcore/state.py` | 5, t1 |
| `_LANDED_TRUE` (const) | `scripts/kit.py:12219` | LANDED | 0/0  | 10, t2 |
| `landed_stamp_true` (def) | `scripts/kit.py:12222` | LANDED | 1/16 `kit/kitcore/state.py` | 6, t2 |
| `_TRUNK_NAMED` (const) | `scripts/kit.py:12282` | LANDED | 0/0  | 4, t1 |
| `_trunk_commits` (def) | `scripts/kit.py:12285` | LANDED | 2/8 `kit/kitcore/state.py` | 1, t0 |
| `own_subject` (def) | `scripts/kit.py:12301` | LANDED | 3/5 `kit/kitcore/state.py` | 2, t1 |
| `own_on_trunk` (def) | `scripts/kit.py:12311` | LANDED | 5/23 `kit/kitcore/state.py` | 2, t0 |
| `own_off_trunk` (def) | `scripts/kit.py:12342` | LANDED | 0/4  | 1, t0 |
| `stamp_holds_own` (def) | `scripts/kit.py:12353` | LANDED | 3/10 `kit/kitcore/state.py` | 4, t1 |
| `_STAMPS` (const) | `scripts/kit.py:12369` | LANDED | 0/0  | 4, t1 |
| `_stamps_ok` (def) | `scripts/kit.py:12372` | LANDED | 1/5 `kit/kitcore/steps.py` | 2, t1 |
| `_stamps_save` (def) | `scripts/kit.py:12383` | LANDED | 2/6 `kit/kitcore/state.py` | 1, t1 |
| `stamp_fact` (def) | `scripts/kit.py:12397` | LANDED | 8/19 `kit/kitcore/state.py` | 2, t1 |
| `integrated_commit` (def) | `scripts/kit.py:12425` | LANDED | 3/8 `kit/kitcore/state.py` | 3, t0 |
| `landed_open` (def) | `scripts/kit.py:12440` | LANDED | 1/9 `kit/kitcore/state.py` | 2, t1 |
| `own_landed` (def) | `scripts/kit.py:12456` | LANDED | 0/9  | 2, t0 |
| `landed_on_trunk` (def) | `scripts/kit.py:12470` | LANDED | 0/17  | 3, t1 |
| `_on_trunk` (def) | `scripts/kit.py:12673` | LANDED | 0/2  | 10, t0 |
| `own_work` (def) | `scripts/kit.py:12678` | LANDED | 1/6 `kit/kitcore/state.py` | 6, t0 |
| `trunk_fact` (def) | `scripts/kit.py:12691` | LANDED | 3/29 `kit/kitcore/state.py` | 1, t2 |
| `no_progress` (def) | `kit/hooks/kit_loop.py:242` | LG3 | 3/6 `kit/kitcore/redo.py` | 1, t0 |
| `SAME_CALL` (const) | `kit/hooks/kit_loop.py:34` | LOOPMOVED | 0/1  | 2, t1 |
| `WINDOW` (const) | `kit/hooks/kit_loop.py:67` | LOOPMOVED | 0/1  | 3, t2 |
| `_first_line` (def) | `kit/hooks/kit_loop.py:93` | LOOPMOVED | 0/8  | 2, t0 |
| `norm` (def) | `kit/hooks/kit_loop.py:106` | LOOPMOVED | 3/4 `kit/kitcore/redo.py` | 46, t1 |
| `command_of` (def) | `kit/hooks/kit_loop.py:116` | LOOPMOVED | 0/2  | 3, t0 |
| `path_of` (def) | `kit/hooks/kit_loop.py:122` | LOOPMOVED | 1/3 `kit/hooks/observe_rules.py` | 2, t0 |
| `_segments` (def) | `kit/hooks/kit_loop.py:132` | LOOPMOVED | 0/1  | 1, t0 |
| `_prog` (def) | `kit/hooks/kit_loop.py:136` | LOOPMOVED | 0/4  | 1, t0 |
| `main_cls` (def) | `kit/hooks/kit_loop.py:195` | LOOPMOVED | 0/2  | 4, t0 |
| `is_kit` (def) | `kit/hooks/kit_loop.py:201` | LOOPMOVED | 0/1  | 6, t0 |
| `failed_of` (def) | `kit/hooks/kit_loop.py:209` | LOOPMOVED | 0/4  | 1, t0 |
| `item_norm` (def) | `kit/hooks/kit_loop.py:220` | LOOPMOVED | 3/6 `kit/hooks/observe_rules.py` | 1, t0 |
| `items_of` (def) | `kit/hooks/kit_loop.py:233` | LOOPMOVED | 0/5  | 1, t1 |
| `record` (def) | `kit/hooks/kit_loop.py:257` | LOOPMOVED | 0/12  | 151, t35 |
| `_evidence` (def) | `kit/hooks/kit_loop.py:276` | LOOPMOVED | 0/2  | 6, t0 |
| `state_path` (def) | `kit/hooks/kit_loop.py:423` | LOOPMOVED | 0/1  | 11, t1 |
| `_probe_host` (def) | `scripts/kit.py:1666` | PLAT | 7/11 `kit/kitcore/platform.py` | 1, t1 |
| `_runtime_label` (def) | `scripts/kit.py:1686` | PLAT | 6/9 `kit/kitcore/platform.py` | 1, t2 |
| `_platform_for` (def) | `scripts/kit.py:1709` | PLAT | 2/3 `kit/kitcore/platform.py` | 1, t0 |
| `_platform` (def) | `scripts/kit.py:1717` | PLAT | 0/6  | 19, t4 |
| `_rule` (def) | `scripts/kit.py:1745` | PLAT | 1/2 `kit/kitcore/board_git.py` | 48, t4 |
| `REACH_KIT_PY` (const) | `scripts/kit.py:7101` | REACH_PLAT | 0/1  | 2, t0 |
| `REACH_HOOK_PY` (const) | `scripts/kit.py:7102` | REACH_PLAT | 0/1  | 1, t0 |
| `REACH_MATRIX` (const) | `scripts/kit.py:7103` | REACH_PLAT | 0/1  | 4, t0 |
| `REACH_PROFILES_TEST` (const) | `scripts/kit.py:7104` | REACH_PLAT | 0/1  | 3, t0 |
| `_REACH_PROBE` (const) | `scripts/kit.py:7292` | REACH_PLAT | 0/14  | 1, t0 |
| `_reach_probe` (def) | `scripts/kit.py:7316` | REACH_PLAT | 1/12 `install.py` | 4, t0 |
| `_expected_rows` (def) | `scripts/kit.py:7345` | REACH_PLAT | 1/5 `kit/kitcore/form.py` | 1, t0 |
| `_json_norm` (def) | `scripts/kit.py:7362` | REACH_PLAT | 0/1  | 5, t0 |
| `reach_platforms` (def) | `scripts/kit.py:7366` | REACH_PLAT | 0/43  | 1, t0 |
| `red_step` (def) | `scripts/kit.py:10684` | RED | 0/22  | 3, t1 |
| `record_red` (def) | `scripts/run_all_tests.py:534` | RED | 2/10 `kit/hook.py` | 3, t1 |
| `close_red` (def) | `scripts/run_all_tests.py:571` | RED | 3/10 `kit/kitcore/board_facts.py` | 1, t0 |
| `gate` (def) | `kit/hooks/kit_queue_stop.py:38` | SAVE | 3/9 `kit/hooks/observe_rules.py` | 97, t45 |
| `_is_remote` (def) | `kit/hooks/kit_web_save.py:14` | SAVE | 0/2  | 1, t0 |
| `main` (def) | `kit/hooks/kit_wip.py:32` | SAVE | 9/25 `kit/hooks/kit_memory_jit.py` | 437, t179 |
| `CLOSED_STATUS` (const) | `kit/board/kit_cards.py:214` | STATUS | 0/1  | 1, t0 |
| `HELD_STATUS` (const) | `kit/board/kit_cards.py:215` | STATUS | 0/1  | 1, t0 |
| `_CLOSED` (const) | `scripts/kit.py:2251` | STATUS | 0/1  | 7, t0 |
| `_status_rank` (def) | `scripts/kit.py:2254` | STATUS | 0/3  | 2, t0 |
| `_CLOSED_CARD_STATUSES` (const) | `scripts/kit.py:4310` | STATUS | 0/1  | 1, t0 |
| `_is_card_done` (def) | `scripts/kit.py:4313` | STATUS | 1/3 `kit/kitcore/config_sync.py` | 2, t0 |
| `_step_open` (def) | `scripts/kit.py:9533` | STATUS | 0/3  | 7, t1 |
| `_open_step` (def) | `scripts/kit.py:10673` | STATUS | 0/1  | 1, t0 |
| `STEP_DONE` (const) | `scripts/kit.py:13423` | STATUS | 0/1  | 1, t0 |
| `STEP_CLOSED` (const) | `scripts/kit.py:13424` | STATUS | 0/1  | 1, t0 |
| `STEP_HELD` (const) | `scripts/kit.py:13425` | STATUS | 0/1  | 3, t0 |
| `step_state` (def) | `scripts/kit.py:13428` | STATUS | 1/6 `kit/kitcore/state.py` | 36, t7 |
| `_load_kit_map` (def) | `scripts/step0_scan.py:649` | STEP0 | 4/6 `kit/hooks/task_sync.py` | 2, t0 |

### TEST/DEAD (7)

| Name | File at base | Cluster | lines | refs |
|---|---|---|---|---|
| `_Tree.__enter__` (def) | `kit/landing.py:130` | DEAD | 0/0  | 0, t3 |
| `_pre_push_old` (def) | `kit/landing.py:940` | DEAD | 0/22  | 0, t0 |
| `_capabilities` (def) | `scripts/kit.py:1731` | DEAD | 3/7 `kit/kitcore/platform.py` | 0, t1 |
| `_is_web` (def) | `scripts/kit.py:1751` | DEAD | 0/1  | 0, t1 |
| `_art_key` (def) | `scripts/kit.py:2114` | DEAD | 1/1 `kit/kitcore/board_store.py` | 0, t0 |
| `OTHER_READERS` (const) | `scripts/kit_map.py:2772` | DEAD | 0/1  | 0, t0 |
| `FAKE` (const) | `scripts/review/CR-train-reviews-4-intent-gate-probe.py:15` | PROBE | 0/13  | 1, t1 |

## Command-line census

`add_parser("…")` and `add_argument("--…")` in `scripts/kit.py` at base, against `scripts/kit.py` + `kit/kitcore/*.py` at head:
- Commands gone: `intent` (cluster INTENT, with reason), `map` (clusters MAPCMD, MAPEXT).
- Flags gone: `--land-bg` (BG, replaced by `land --bg`); the `map` flags `--build --out --home --check-external
  --no-network --write-workflow --no-generators` (moved to `scripts/step0_scan.py:1267-1274` or to `kit.py carte`);
  `--add-external`, `--confirm`, `--steps` (MAPEXT: no successor; P3.3c plans `carte add`/`carte confirm`).

## Deleted and renamed files (all paths, `git diff --name-status -M 05e7ddea5 HEAD`)

| Path at base | Class | Where / why |
|---|---|---|
| `.agents/hooks/kit/kit_board_guard.py` | MOVED | installed copy; observe_rules.py records part (P2.4) |
| `.agents/hooks/kit/kit_board_typing.py` | MOVED | installed copy; observe_rules.py typing part (P2.4) |
| `.agents/hooks/kit/kit_brief_guard.py` | RETIRED WITH REASON | installed copy; cluster BRIEF |
| `.agents/hooks/kit/kit_cards_reminder.py` | MOVED | installed copy; observe_rules.py cards part (P2.4) |
| `.agents/hooks/kit/kit_guard.py` | REPLACED | installed copy; guard.py / guard_rules.py (P2.1) |
| `.agents/hooks/kit/kit_memory_jit.py` | MOVED | installed copy; installed copy only; source kit/hooks/kit_memory_jit.py stays |
| `.agents/hooks/kit/kit_notify.py` | MOVED | installed copy; observe_rules.py notify part (P2.4) |
| `.agents/hooks/kit/kit_orchestrator_guard.py` | REPLACED | installed copy; guard_rules.py launch + scope + hand_completion/hand_loop (P2.1) |
| `.agents/hooks/kit/kit_pre_compact.py` | MOVED | installed copy; renamed to kit/hooks/sessions.py + save_on_stop.py (P2.3) |
| `.agents/hooks/kit/kit_say_it_once.py` | RETIRED WITH REASON | installed copy; cluster SAYONCE; length rule in guard_rules, R6/R17 in save_on_stop |
| `.agents/hooks/kit/kit_session_start.py` | REPLACED | installed copy; stage_gate.py SessionStart (99/100 lines) |
| `.agents/hooks/kit/kit_stop.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.agents/hooks/kit/kit_task_train.py` | MOVED | installed copy; renamed kit/hooks/task_sync.py, cut (P2.5) |
| `.agents/hooks/kit/kit_usage.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.agents/hooks/kit/kit_web_save.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.board/map/modules/artifact-board.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/board-store.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/board-ui.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/comments-clerk.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/git-merge.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/guides.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/hooks-guards.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/install-config.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/landing.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/map.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/memory.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/orchestrator.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/part-lifecycle.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.board/map/modules/test-runner.json` | RETIRED NO REASON | MAP6 module data (anchors, pipes, traps, claims); P3.3 delete, restoration P3.3c todo |
| `.claude/hooks/kit/kit_board_guard.py` | MOVED | installed copy; observe_rules.py records part (P2.4) |
| `.claude/hooks/kit/kit_board_typing.py` | MOVED | installed copy; observe_rules.py typing part (P2.4) |
| `.claude/hooks/kit/kit_brief_guard.py` | RETIRED WITH REASON | installed copy; cluster BRIEF |
| `.claude/hooks/kit/kit_cards_reminder.py` | MOVED | installed copy; observe_rules.py cards part (P2.4) |
| `.claude/hooks/kit/kit_guard.py` | REPLACED | installed copy; guard.py / guard_rules.py (P2.1) |
| `.claude/hooks/kit/kit_memory_jit.py` | MOVED | installed copy; installed copy only; source kit/hooks/kit_memory_jit.py stays |
| `.claude/hooks/kit/kit_notify.py` | MOVED | installed copy; observe_rules.py notify part (P2.4) |
| `.claude/hooks/kit/kit_orchestrator_guard.py` | REPLACED | installed copy; guard_rules.py launch + scope + hand_completion/hand_loop (P2.1) |
| `.claude/hooks/kit/kit_pre_compact.py` | MOVED | installed copy; renamed to kit/hooks/sessions.py + save_on_stop.py (P2.3) |
| `.claude/hooks/kit/kit_say_it_once.py` | RETIRED WITH REASON | installed copy; cluster SAYONCE; length rule in guard_rules, R6/R17 in save_on_stop |
| `.claude/hooks/kit/kit_session_start.py` | REPLACED | installed copy; stage_gate.py SessionStart (99/100 lines) |
| `.claude/hooks/kit/kit_stop.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.claude/hooks/kit/kit_task_train.py` | MOVED | installed copy; renamed kit/hooks/task_sync.py, cut (P2.5) |
| `.claude/hooks/kit/kit_usage.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.claude/hooks/kit/kit_web_save.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.kit/hooks/kit_activity.py` | REPLACED | installed copy; observe.py / observe_rules.py (P2.4) |
| `.kit/hooks/kit_board_guard.py` | MOVED | installed copy; observe_rules.py records part (P2.4) |
| `.kit/hooks/kit_board_typing.py` | MOVED | installed copy; observe_rules.py typing part (P2.4) |
| `.kit/hooks/kit_board_up.py` | MOVED | installed copy; observe_rules.py up part (P2.4) |
| `.kit/hooks/kit_brief_guard.py` | RETIRED WITH REASON | installed copy; cluster BRIEF |
| `.kit/hooks/kit_cards_reminder.py` | MOVED | installed copy; observe_rules.py cards part (P2.4) |
| `.kit/hooks/kit_config.py` | REPLACED | installed copy; library folded into kitcore/board_store + hooks/sessions.py (P2.6) |
| `.kit/hooks/kit_guard.py` | REPLACED | installed copy; guard.py / guard_rules.py (P2.1) |
| `.kit/hooks/kit_intent_gate.py` | REPLACED | installed copy; stage_gate.py (P2.2) |
| `.kit/hooks/kit_loop.py` | RETIRED NO REASON | installed copy; cluster LOOP; repeat breaker only in observe_rules.py |
| `.kit/hooks/kit_notify.py` | MOVED | installed copy; observe_rules.py notify part (P2.4) |
| `.kit/hooks/kit_orchestrator_guard.py` | REPLACED | installed copy; guard_rules.py launch + scope + hand_completion/hand_loop (P2.1) |
| `.kit/hooks/kit_owner_signal.py` | MOVED | installed copy; observe_rules.py (P2.4) |
| `.kit/hooks/kit_queue_stop.py` | REPLACED | installed copy; save_on_stop.py start-now gate + lease (P2.3) |
| `.kit/hooks/kit_say_it_once.py` | RETIRED WITH REASON | installed copy; cluster SAYONCE; length rule in guard_rules, R6/R17 in save_on_stop |
| `.kit/hooks/kit_session_start.py` | REPLACED | installed copy; stage_gate.py SessionStart (99/100 lines) |
| `.kit/hooks/kit_stop.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.kit/hooks/kit_usage.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.kit/hooks/kit_web_save.py` | REPLACED | installed copy; save_on_stop.py (P2.3) |
| `.kit/hooks/kit_wip.py` | REPLACED | installed copy; save_on_stop.py Stop backup (P2.3) |
| `kit/hooks/kit_pre_compact.py` | MOVED | -> `.kit/hooks/sessions.py` (R050) |
| `.kit/hooks/kit_task_train.py` | MOVED | -> `.kit/hooks/task_sync.py` (R077) |
| `.kit/kit_map.py` | (copy) | installed copy of the scripts/ file below |
| `.kit/map_modules.py` | (copy) | installed copy of the scripts/ file below |
| `kit/ORCHESTRATOR.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/arena/orchestrator.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude-cli/ORCHESTRATOR.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude-cli/clerk.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude-cli/consultant.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude-cli/kit-cards.template.md` | TEST/DEAD | unused (P3.5 Delete) |
| `kit/claude-cli/orchestrator.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude-cli/part.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/BOARD.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/ORCHESTRATOR.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/clerk.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/consultant.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/orchestrator.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/part.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/claude/runner.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/clerk/clerk.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/generic/orchestrator.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/hooks/kit_activity.py` | REPLACED | observe.py / observe_rules.py (P2.4) |
| `kit/hooks/kit_board_guard.py` | MOVED | observe_rules.py records part (P2.4) |
| `kit/hooks/kit_board_typing.py` | MOVED | observe_rules.py typing part (P2.4) |
| `kit/hooks/kit_board_up.py` | MOVED | observe_rules.py up part (P2.4) |
| `kit/hooks/kit_brief_guard.py` | RETIRED WITH REASON | cluster BRIEF |
| `kit/hooks/kit_cards_reminder.py` | MOVED | observe_rules.py cards part (P2.4) |
| `kit/hooks/kit_config.py` | REPLACED | library folded into kitcore/board_store + hooks/sessions.py (P2.6) |
| `kit/hooks/kit_guard.py` | REPLACED | guard.py / guard_rules.py (P2.1) |
| `kit/hooks/kit_intent_gate.py` | REPLACED | stage_gate.py (P2.2) |
| `kit/hooks/kit_loop.py` | RETIRED NO REASON | cluster LOOP; repeat breaker only in observe_rules.py |
| `kit/hooks/kit_notify.py` | MOVED | observe_rules.py notify part (P2.4) |
| `kit/hooks/kit_orchestrator_guard.py` | REPLACED | guard_rules.py launch + scope + hand_completion/hand_loop (P2.1) |
| `kit/hooks/kit_owner_signal.py` | MOVED | observe_rules.py (P2.4) |
| `kit/hooks/kit_queue_stop.py` | REPLACED | save_on_stop.py start-now gate + lease (P2.3) |
| `kit/hooks/kit_say_it_once.py` | RETIRED WITH REASON | cluster SAYONCE; length rule in guard_rules, R6/R17 in save_on_stop |
| `kit/hooks/kit_session_start.py` | REPLACED | stage_gate.py SessionStart (99/100 lines) |
| `kit/hooks/kit_stop.py` | REPLACED | save_on_stop.py (P2.3) |
| `kit/hooks/kit_usage.py` | REPLACED | save_on_stop.py (P2.3) |
| `kit/hooks/kit_web_save.py` | REPLACED | save_on_stop.py (P2.3) |
| `kit/hooks/kit_wip.py` | REPLACED | save_on_stop.py Stop backup (P2.3) |
| `.kit/hooks/kit_pre_compact.py` | MOVED | -> `kit/hooks/sessions.py` (R050) |
| `kit/hooks/kit_task_train.py` | MOVED | -> `kit/hooks/task_sync.py` (R077) |
| `kit/orchestrator.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/part.template.md` | REPLACED | merged into kit/templates/ (P3.5, `c85f4490`); lines lost are steps of retired features (see Thin reasons) |
| `kit/skills/story/SKILL.md` | TEST/DEAD | not installed at base (`install.py:1480-1482` installs skills/memory); P3.5 Delete |
| `kit/AGENTS.template.md` | MOVED | -> `kit/templates/AGENTS.md` (R100) |
| `kit/board/BOARD.template.md` | MOVED | -> `kit/templates/BOARD.md` (R073) |
| `kit/consultant.template.md` | MOVED | -> `kit/templates/consultant.md` (R052) |
| `kit/runner.template.md` | MOVED | -> `kit/templates/runner.md` (R058) |
| `kit/claude-cli/takeover.template.md` | MOVED | -> `kit/templates/takeover.md` (R100) |
| `scripts/loop_replay.py` | MOVED | -> `scripts/archive/loop_replay.py` (R098) |
| `scripts/kit_map.py` | MOVED in part | scanners -> kitcore/map_scan.py, _map_code/_map_workflow/_map_render/_map_readers (P3.3); clusters MAPCMD (reason) and MAPEXT (no reason) for the rest |
| `scripts/map_ab.py` | RETIRED NO REASON | cluster MAPAB (keys of the blind A/B) |
| `scripts/map_ab_board_before_key.json` | RETIRED NO REASON | cluster MAPAB (keys of the blind A/B) |
| `scripts/map_ab_board_key.json` | RETIRED NO REASON | cluster MAPAB (keys of the blind A/B) |
| `scripts/map_ab_key.json` | RETIRED NO REASON | cluster MAPAB (keys of the blind A/B) |
| `scripts/map_modules.py` | RETIRED NO REASON | cluster MAP6 |
| `scripts/part_stages.py` | RETIRED WITH REASON | cluster LS4 (P2.2 Delete list) |
| `scripts/review/CR-train-board-data-12-which-unsent.py` | RETIRED WITH REASON | `2f1e4e89c`: CL91 removed the sync layer it inspected |
| `scripts/review/CR-train-reviews-4-intent-gate-probe.py` | TEST/DEAD | one-off review probe; deleted with intent_coverage (`6d5437cd0`) |
| `tests/data/ls4_resume_part.txt` | RETIRED WITH REASON | cluster LS4 (P2.2 Delete list) |
| `tests/map_ab_breaks.py` | (test) | tests the cluster MAPAB |
| `tests/test_cl87_intent_gate.py` | (test) | tests the cluster COVER |
| `tests/test_orchestrator_guard.py` | MOVED | -> `tests/test_guard_hook.py` (R078) |
| `tests/test_ig1_intent_gate.py` | (test) | tests the cluster GATEHOOK (-> test_stage_gate) |
| `tests/test_intent_run.py` | (test) | tests the cluster COVER |
| `tests/test_lg1_loop_guard.py` | (test) | tests the cluster LOOP |
| `tests/test_ls4_part_stages.py` | (test) | tests the cluster LS4 |
| `tests/test_map.py` | (test) | tests the cluster MAPCMD/MAPEXT |
| `tests/test_map5_goal.py` | (test) | tests the cluster MAPEXT |
| `tests/test_map6_modules.py` | (test) | tests the cluster MAP6 |
| `tests/test_map_ab.py` | (test) | tests the cluster MAPAB |
| `tests/test_map_done.py` | (test) | tests the cluster MAPEXT |
| `tests/test_map_flow.py` | (test) | tests the cluster MAPCMD |
| `tests/test_red_lr1_lean_resume_3.py` | (test) | tests the cluster FOLD (rewritten as test_resume_brief) |
| `tests/test_rg2_cut_resume.py` | (test) | tests the cluster BRIEF |
| `tests/test_sw2_reach.py` | (test) | tests the cluster REACH_* |
| `tests/test_workflow_map.py` | (test) | tests the cluster MAPCMD |

## Not yet checked (limits of this census)

- **Behaviour removed inside a function that kept its name** (e.g. a branch cut out of `done()`, `resume`, `land`): the
  census sees names and bodies, not branches. `done`'s checks were covered because each was its own function
  (Appendix B); other long functions were not diffed branch by branch.
- **JavaScript and HTML of the page** (`kit/board/*.js`, `board.template.html`): V1b-1..3 pruned "dead UI code" and
  dropped the Focus ArrowRight write shortcut; not censused here.
- **Settings and hook tables** (`kit/hook.py` TABLE rows, `.claude/settings.json`): rows were counted by the plan
  (P2.2/P2.4 As built), not re-derived here.
- **Ledger entries re-pointed** (`.board/memory/ledger.md` `enforced_by`): `tests/test_rules_kept.py` checks they
  resolve; whether the new target enforces the same rule was not judged.
- Installed copies under `.kit/` were assumed identical to `kit/` (P3.6's self-copy check), not compared.
