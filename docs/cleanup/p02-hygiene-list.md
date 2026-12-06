# P0.2 Board Hygiene List (Applied 2026-12-06)

Generated from `origin/board-mirror` (336 posts) and `kit.py red --list`, approved by owner, and **applied on 2026-12-06**:
- Closed 4 RED-on-main posts confirmed green on clean unshallowed `origin/main` (`05e7ddea5`): `test_ia1_integrated`, `test_ls4_part_stages`, `test_ra1_resume_accuracy`, `test_red_em2_behind_trunk`.
- Closed retired-mechanism RED posts (`test_g2_goal_review`, `test_map6_modules`).
- Cleared all 6 stale Nov 27–30 `orchestrator_unreached` rows, cleared both finished loop ghosts (`CU1`, `SW2`), archived `demo-info-1`, closed all 7 answered/superseded questions (keeping `q-st1`, `q-cl77`, `q-nl1` open), closed 4 superseded steps (`bl2`, `gt1`, `m17`, `map2v`), and held 19 Appendix F built-in steps + frozen meta-train `em4`.

## 1. Open RED-on-main posts (10 total — rerun on clean unshallowed `origin/main` worktree, close green ones via `kit.py red --green`)

| Post ID | Suite | Current Status |
|---|---|---|
| `red-bd1-newe-red-on-main-tests-test-bd1-newer-by-upda` | `tests/test_bd1_newer_by_updated_at.py` | held (shallow-clone false red) |
| `red-cb1-clai-red-on-main-tests-test-cb1-claim-batch-p-3` | `tests/test_cb1_claim_batch.py` | held (stale pre-merge run) |
| `red-cl54-pro-red-on-main-tests-test-cl54-prompt-from-4` | `tests/test_cl54_prompt_from_post.py` | held (shallow-clone false red) |
| `red-dy1-grow-red-on-main-tests-test-dy1-growing-data-3` | `tests/test_dy1_growing_data.py` | held (post-TS1 false red) |
| `red-g2-goal-red-on-main-tests-test-g2-goal-review-py` | `tests/test_g2_goal_review.py` | held (post-TS1 false red) |
| `red-ia1-inte-red-on-main-tests-test-ia1-integrated-py-4` | `tests/test_ia1_integrated.py` | held (shallow-clone false red) |
| `red-lg3-done-red-on-main-tests-test-lg3-done-iteratio-4` | `tests/test_lg3_done_iterations.py` | held (shallow-clone false red) |
| `red-map6-mod-red-on-main-tests-test-map6-modules-py-2` | `tests/test_map6_modules.py` | planned |
| `red-ra1-resu-red-on-main-tests-test-ra1-resume-accura-2` | `tests/test_ra1_resume_accuracy.py` | held (stale pre-merge run) |
| `red-red-em2-red-on-main-tests-test-red-em2-behind-tr-3` | `tests/test_red_em2_behind_trunk.py` | held (post-TS1 false red) |

## 2. Stale `orchestrator_unreached` rows to clear (6 finished Nov 27–30 steps)

- `cl80-intent-cases-count-only-when-a-named-tes` (`CL80`, `complete`)
- `cl82-the-local-orchestrator-leads-cli-include` (`CL82`, `merged`)
- `cl85-a-suite-red-on-main-becomes-a-step-at-on` (`CL85`, `merged`)
- `m12-the-orchestrator-hands-over-at-its-conte` (`M12`, `complete`)
- `m13-every-hook-reads-the-orchestrator-role-o` (`M13`, `merged`)
- `map1-run-water-through-the-map-kit-py-map-flo` (`MAP1`, `merged`)

## 3. Finished loop ghosts to clear (2) & Demo post to archive (1)

- Clear loop on `cu1-one-pass-main-green-again-the-five-live` (`CU1`, already `complete`)
- Clear loop on `sw2-a-part-s-change-reaches-the-commands-ind` (`SW2`, already `complete: landed at afdc85785`)
- Archive `demo-info-1` (currently `column: done`, `status: in progress`)

*(Keep `ow1-a-part-writes-only-its-own-post-cl59-bro` — held as built into P1.4 + P2.1 per Appendix F.)*

## 4. Answered / superseded questions to close (6) vs Keep open (3)

**Close (answered by CLEANUP-PLAN Rev 11 or already answered by owner):**
- `q-ls4-how-should-a-stage-be-enforced-so-no` → answered: D3 (mechanical `kit.py audit` gate, P2.2)
- `q-resume-s-size-bar-keep-20-000-or-use-the` → answered: P3.2 (`≤ 3,000` bytes, no folding)
- `q-bl1-stopped-itself-on-a-false-alarm-only` → answered: lockouts removed in P2.4; unblock now
- `q-two-autonomy-settings-do-nothing-wire-th` → already answered by owner (`SW1` landed)
- `q-two-orchestrators-which-one-runs-the-boa` → already `status: answered`
- `q-map4-needs-the-french-repo-which-this-we` → superseded: manual map retired for `carte.py` (P3.3)
- `q-of1-is-built-and-tested-may-it-move-to-a` → superseded / built into P1.4 (`board_store`)

**Keep open for your decision:**
- `q-st1-the-fresh-session-trials-can-t-start` (proposed: run locally on Antigravity after P2.6)
- `q-cl77-done-attach-anlonlt-harmonize-so-i` (planned locally in P4.3)
- `q-nl1-may-the-kit-open-and-merge-a-pull-re` (optional `land` PR mode in P3.1)

## 5. Meta-trains & Appendix F open steps

- **Freeze meta trains** (`EM`, `BL`, `LS`, `SW`, `RED`, `MS`): hold open steps with `kit.py hold`.
- **Close superseded steps** with `"superseded by CLEANUP-PLAN <section>"`: `rm2`, `cl84`, `gt1`, `m17`, `bl2`, `map2v`, `map3`, `map4`, `rd-relaunch-redo-twice...`.
- **Hold built-in steps** with `"built into <PR>"` (closed automatically when each PR lands): `bt2`, `cl70`, `bt3`, `dw1`, `ow1`, `r1`, `r2`, `cl74`, `cl75`, `rv1`, `cl65`, `cl46`, `bl1`, `bg1`, `rg1`, `cl63`, `r8`, `ls3`, `cl66`, `qu2`, `cl86`, `m12`, `m18`, `fb1`, `m2`, `r9`.
