# Audit 2: records census (owner, 2026-12-08)

**Question (owner):** which rules, decisions or designs did he (or a session for him) record, whose substance no longer
holds in the code, with no recorded reason? This audit starts from the records, not the plan. The first audit
(`flattening-audit-2026-12-08.md`) started from the plan's appendices.

**Read at:** `ccr-50c30806-l4lxji` at `ac46de886`. The board copy is `.kit/board_data/board.db`.

**Not re-counted:** items that the first audit or the plan already carry, with a step that restores them:
- R1's probe tiers and `agy_web` (P3.4e, built);
- R2's `ext-gemini-tas-*` measurements (P3.4e, `gemini_tasks` built);
- R1's bridge `origin/part-r1-antigravity-web` (P3.4e read it and named 4 pieces still to port);
- MAP6's 14 modules and `carte add/confirm` (P3.3c);
- `m2` (P3.3b);
- the owner's-words `done` checks (P3.1c);
- fix kinds and `found_work` (P4.0);
- `map_ab`'s blind bar (P5.1c).

## Counts

| Source | Searched | Result |
|---|---|---|
| Ledger entries | all 33 in `.board/memory/ledger.md`. `KIT_ROLE=owner python3 -I .kit/kit.py ledger check`: ok, 0 errors, 0 warnings | 49 anchors: 41 test ids, 6 code anchors, 1 hook, 1 `review`. All 49 resolve by hand. All 41 test ids were run: 236 tests, 229 pass, 7 red (see below). Read by meaning: 4 entries are hollow or partly hollow (F24, F60, O86, D5) |
| Ledger history since the cleanup began | `git log -p 6d26187b8^..HEAD -- .board/memory/ledger.md` | 9 commits. 0 entries deleted. 13 `enforced_by` lines rewritten (all re-pointed; F24, F60 and O86 lost substance in the re-point). `archive/ledger.md` has not changed since `4c3be8f8e` (2026-12-05, before the cleanup) |
| Ledger entries that exist only on unmerged branches | every one of the 99 branches' `.board/memory/ledger.md`, ids diffed against HEAD's ledger and archive | 6: **R19** (`origin/bl1`), F100 (2 versions, `review-cn1…`), F52 (`wip/cl89`), O90 (`wip/ln1`), O92 (`ccr-f74540d7-i332xa`) |
| Board comments | `board.db` collection `comments`: 523. That is the 527 `board/comments/*.json` files in git history, less 4 `conflict-*` files. 88 are by the owner (all read, in short form) | 73 long non-owner comments (> 1,500 characters with headings or the words "decision", "design", "tiers" or "proposal") screened. 7 read in full: `r1-capability-taxonomy-20261202`, `map2v-agy-audit-20261202`, `ext-antigravit-1d978d3d`, `ext-antigravit-c34b07da`, `ext-gemini-tas-99b49bee`, `ccw-readme-proposal`, `cl44-takeover-items-8-11` |
| Owner decisions on question posts | `q-two-autonomy-settings…` ("Remove them"), `q-two-orchestrators…` (the local orchestrator leads), `o50-trunk-decision`, `q-ls4…`, `cl27-q-trains-view` | All hold. `install.py:80` has `REMOVED_AUTONOMY_KEYS`. `board_git.local_leader_active` and `launch.py:404` hold the local lead. ST1 measured the three LS4 options |
| `docs/` | every file outside `docs/cleanup/audit2-*`. Each path it names was checked to exist | The stale names are retired hooks, each with a recorded reason (Appendix A, P2.1–P2.4). WHAT-NOT-TO-BREAK § 3 still holds item by item: the `quiet N min` marks moved to `board_facts.py:744-751`; `tests/test_artifact_mode.py` went with CL91, with a reason |
| Unmerged branches | `git branch -r --no-merged HEAD`: 99 | 4 findings: `bl1`, `cl66`, `ls1`, `r9`. The other 95 are classified in the appendix |

**The 7 red tests, none a loss:**
- 6 cases of `tests/test_stage_gate.py::Audit` (the F24 and O86 anchor) fail only in the combined run. They pass alone (25/25) and paired with `test_done_checks` (33/33), so they depend on test order.
- `test_kit_copies_current` (D4) is red because another session has uncommitted edits in this working tree (`kit/kitcore/{_map_*,cli,map_scan,memory}.py`).

## What was lost or hollowed, ranked by impact

| # | Source | What it specified | Evidence searched | Class | What the owner loses |
|---|---|---|---|---|---|
| 1 | **R19** (owner rule, quoted: "What happened to the part about killing, gagging, chaining up any agent that makes a fucking mistake?…") on `origin/bl1` (`8b535b8be`). Post `bl1-every-breach-a-part-or-the-orchestrator` | The owner's rule: every breach an agent makes is logged at once, from its own transcript, as its own fault, at each turn's end, with no stop. BL1 built it as `kit/breach.py` (604 lines, 38 functions): `d_intent` (rushed intent), `d_tests` (suite rerun with nothing changed), `d_claims` (claims of work not done), `d_pieces` (a piece ticked that `done` said was open), `d_comments` (comments never read), `d_raw_after_refusal`, an owed real run, a dropped step launched. Plus `tests/test_bl1_breaches.py` (491 lines) | R19 is absent from HEAD's ledger and archive. `kit/breach.py` and `test_bl1_breaches.py` are absent, and 34 of BL1's 38 functions are in no file of `kit/` or `scripts/`. `observe_rules.py` keeps only the full-run breach (`:560`) and the refused-write retry notes (`retried`, `refused_next`). Appendix F maps `bl1` to "failures recorded, P2.4 + P4.1 flow step 1". P4.1's failure log (`:1840`) records only `done`/`land` refusals and `kit.py redo`. The first audit counted it KEPT ("observe part") | RULE LOST + BRANCH NEVER MERGED NO REASON | Breaches that no check refused (false claims, suite reruns, rushed intent, unread comments) are no longer written anywhere. That is the category R19 was made for, and nothing tells the owner the rule left |
| 2 | **F24** (fix, active): "A step is proved on the owner's intent… cases before code, each proved by a named test that can fail, one on real data" | Before P3.1a, `check_intent` + `intent_coverage` + `hollow_tests` refused a case whose test touches nothing of the project or cannot fail (`test_cl87_intent_gate::HollowRefused`) | P3.1a (`6d5437cd0`) deleted `hollow_tests`/`intent_coverage` and stopped calling `check_intent`: no caller in `kit/` or `scripts/`, and `form.py:95` still says "judged by `done` (check_intent)". The new anchor `test_done_checks::F24AuditRequired` checks only that `audit.at` is not blank. The audit requires 1 test name and 1 `[cross-entry]` tag. Nothing checks that the test can fail. Appendix B #19's replacement ("scoped suites + boundaries green") checks that tests pass, not that they can fail. Still in force: G1's real-run hold at `land` (`_done.py:252`). P2.2's as-built text says `check_intent` was kept "because `done` still reads `## intent`"; P3.1a then removed that read | HOLLOW CHECK | A step can reach `done` with tests that assert nothing about the project. The entry's words still promise the opposite |
| 3 | **`cl66`**, the owner's question `q-two-orchestrators…`, branch `origin/cl66` (`afce994d5` "CL66: done", 870 lines) | Each live orchestrator keeps its own address under `_orchestrator`, by runtime. A legacy id keeps an `addr_legacy_*` key, so a stale write never replaces a newer address. `tests/test_cl66_two_orchestrators.py` (358 lines) | The post reads "held: built into P3.4 (sessions.py)", but P3.4 was a byte-identical move. 11 of the branch's 12 functions are absent (`orchestrator_addresses`, `address_key`, `legacy_key`, `_addr_gate`…), and so is its test. `sessions.step_owner` still reads one `_orchestrator.session_id` (`sessions.py:123-127`). The first audit left it UNSURE | BRANCH NEVER MERGED NO REASON (the recorded reason is wrong) | With a local and a web orchestrator both live, one overwrites the other's address. Comments can be routed to the wrong one |
| 4 | **`ls1`**, post `ls1-resume-role-orchestrator-opens-with-the` ("complete", `landed` = `0117c6b40`) | A taking-over orchestrator's `resume` opens with "## First: you take over from <id>", the last hand-over in full, and the claim. `board_orchestrator`, `latest_handover`, `takeover_lines`, `tests/test_ls1_takeover_resume.py` (341 lines) | `0117c6b40` is "Merge origin/main into sw1", not LS1's work. LS1's commits (`e32d8b0c3`…`63853d2be`) are not ancestors of HEAD. 3 of its 4 functions and its test file never reached HEAD, and no `take over from` text is in `kit/kitcore`. No plan line names LS1 | BRANCH NEVER MERGED NO REASON (wrong landed stamp) | Little in practice: the `orchestrator-handoff` skill has the successor read post `_handover`. The board, though, says this step landed when it did not |
| 5 | **F60** (fix, active): the say-it-once hook let a 2,293-character closing message through | P2.1's plan (`CLEANUP-PLAN.md:713`) drops the Stop "·" length rule and says "F60 is re-pointed to the guard's length rule on `send_message`" | The drop has a reason. The re-point never happened: F60 names `test_cl60_last_message::Resume`, which only checks that `resume` prints the "·" sentence once. `guard_rules.closing_reason:1473` says "less the '·' length rule". `send_main`'s cap covers messages between sessions, not a closing chat message | HOLLOW CHECK | Nothing enforces F60 any more. The entry still reads as an enforced fix |
| 6 | **D5** (decision, owner quote): "a test from a step that did not fully fix its problem (review redirect) is deleted at once" | Two clauses: a redirected step's tests are deleted, and no suite runs past 10 minutes | `D5ShortTests` tests only the 10-minute cap (`run_all_tests.SUITE_LIMIT = 600`). Nothing deletes or flags a redirected step's tests, now or at `6d26187b8` (no `D5` code in `scripts/kit.py` then) | HOLLOW CHECK (before the cleanup, no reason recorded) | Tests from partial fixes stay in the suite, the growth D5 was written against |
| 7 | **O86** (observation): "…left the map module untouched; now enforced by… `kit.py carte`" | `done` refused a changed file that no map module names (`check_map`) | Its anchor `test_step0_scan_imports` tests the step-0 scanner, not a refusal. Appendix B #16 says "retire (P3.3)" with no reason. P3.3c restores an anchored-diff check | HOLLOW CHECK (P3.3c restores it) | Until P3.3c, a step can change mapped code with no record of it |
| 8 | **`r9`**, post `r9-a-new-step-is-compared-with-every-open-a` (held: "built into P5.4 + P3.1") and `origin/r9` (618 lines) | A new step is compared with every open one (`similar_gate`, `similar_refusal`, `independent_rows`), with `tests/test_r9_similar_steps.py` on a real-board fixture | 11 of 11 functions are absent. P3.1 built module overlap in the queue, not text similarity. P5.4 is `todo` and does not cite the branch | UNSURE (planned, but the built work is not linked) | P5.4 may rebuild what the branch already holds |
| 9 | Ledger rows only on review and wip branches: F100 (cn1's last redirect), F52 (map-added conflict), O90 (WASTE full run), O92 (the owner's correction "why don't we just use that as the glossary instead?") | Records of a redirect, a conflict and two owner signals | Absent from HEAD's ledger. Their substance holds: cn1's guard shapes are in `guard_rules` and `test_cn1_canary`; O90 was folded into D7 by TS1 (`4c3be8f8e`); the plain-words glossary is plan rev 10 and P3.7; F52's map is retired | UNSURE (records lost, substance kept) | Only the record. The pattern matters more: a review or wip branch's ledger writes never reach the trunk |

Smaller things noticed, none a loss:
- `form.TOOL_OUTPUT_FITS_CHARS` (R18) has no caller in the code. R18 holds only through `test_cu1_one_pass` reading `test_lr1_lean_resume`'s bars.
- `docs/KIT-SCRIPTS.md`, `docs/CL14.md` and `docs/CL28.md` still describe retired hooks. Each retirement has its reason in Appendix A.
- `docs/KIT-GOALS.md` links `docs/ORCHESTRATION.md` and `docs/WORKFLOW-KIT.md`, which do not exist.

## How this happened

1. **A post is closed against a plan step, not against its own branch.** `bl1`, `cl66` and `r9` read "held: built into PX". `ls1` reads "landed" at a commit that is not its own. No check compares the branch's functions or tests with HEAD. A one-line census like the one in the appendix would have caught all four:
   - for `bl1`, 34 of 38 functions missing;
   - for `cl66`, 11 of 12;
   - for `r9`, 11 of 11;
   - for `ls1`, 3 of 4.
2. **A ledger re-point is checked for resolving, not for meaning.** `ledger check` passes when the named test exists. F24, F60 and O86 now name tests that pass whatever happens to the rule.
3. **A ledger entry written on a branch dies with the branch.** R19 is the owner's own rule.

## Not yet checked

- The 62 consultant comments, each read only for its verdict line. Their "next" suggestions were not each traced. Sampled and present: `EXPECTED_PLATFORM_RULES` (CR-r5), `checkpoint` + `task_sync` `update_steps` (CL44 items 8 and 10), gzip responses (`feat/streamline-doctor-memory`), the CCW README proposal (README `:24`, `:92`, `:141`).
- `docs/DESIGN-PRINCIPLES.md` (13 UI principles): not verified against the page.
- The 48 `wip/*` branches: each was matched by name to its step below and read by commit subject only, not diffed line by line.

## Appendix: the 99 unmerged branches

| Fate | Branches |
|---|---|
| Findings above (4) | `bl1`, `cl66`, `ls1`, `r9` |
| Already recorded by P3.4e (1) | `part-r1-antigravity-web` (P3.4e lists the 4 pieces still to port) |
| Data, not code (3) | `board-mirror` (the board's git copy), `kit-usage` (usage rows), `test-install` (an install of the kit into itself) |
| Landed: the stamp is in HEAD, and the branch's functions are in HEAD or were removed later by a planned step (16) | `bt1`, `cl44`, `cl79`, `cl80` (`hollow_tests`/`intent_coverage` deleted by P3.1a, see F24), `dy1` (`resume_fit` deleted by P3.2), `em3`, `em6`, `ls4`, `ms1`, `of1`, `qu1`, `rf1`, `rg2` (the cut-resume guard dropped in P2.2, as planned), `st1` (trial harness gone with `part_stages.py`, P2.2), `red-em2-ledger-checks-2`, `red-cl16-board-in-git-2` |
| Taken into the plan and built (2) | `bg1` (P3.1b, `test_landing_features`), `ow1` (P1.4/P2.1 write scope) |
| Dropped with a recorded reason (7) | `m17` (Appendix F: the "·" retry dropped in P2.1), `red-cb1-claim-batch`, `red-cl54-prompt-from-pos`, `red-cl64-web-liveness` (held: CU1 fixes the suite), `red-g2f-cl89-redo-board`, `red-resume-attached-boar`, `red-em2-ledger-checks-3` (its 14 tests are in HEAD) |
| Landed another way (4) | `fix/board-permissions` (`kit/board/access.py`, `tests/test_access.py` in HEAD), `feat/streamline-doctor-memory` (the gzip is in `board_server.py:2236`; the rest is prompts and a review script), `harmonize-hooks-0d020ef` (a fixture for the deleted CL87 test), `step0/survey-2026-11-20` (a survey report of another project) |
| Orchestrator state and plan revisions (5) | `orch-2026-11-29` (`design:` links on R1–R4, entries EM5 later merged), `orch6`, `ccr-57c7f601-u9z630`, `ccr-f74540d7-i332xa` (plan revs 6–11, whose content is in HEAD's plan: Phase V, the glossary; plus O92), `reflect-all-platforms` |
| Review sessions: prompts, probes, ledger rows (9) | `review-CR-train-board-data-12`, `review-CR-train-green-main-4`, `review-CR-train-green-main-8`, `review-CR-train-t-0`, `review-CR-train-t-0-2`, `review-cl16-…`, `review-cn1-…` (F100), `review-lr1-…`, `review-x1-step` |
| Save points (`wip/*`, 48) | Each mirrors a branch above, or a step that landed or was retired (`wip/cl80`, `wip/map1`, `wip/cl91` and `wip/dy1` are the largest). `wip/cl89` (F52) and `wip/ln1` (O90) hold ledger rows, see #9 |
