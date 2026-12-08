# Audit 2, round 2: the owner's words, the consultant's proposals, the design docs, the `wip/*` branches (owner, 2026-12-08)

**Question (owner):** what did he ask for, decide or accept on the board that is neither built in HEAD, nor in the
ledger, nor planned in `docs/CLEANUP-PLAN.md`, nor rejected with a reason? This round covers the four areas that
`audit2-summary.md` lists as "not yet checked". It does not repeat the 19 losses that `audit2-summary.md` already lists.
Read-only: no suite was run.

**Read at:** `ccr-50c30806-l4lxji` at `a66d531e7`, with origin fetched. The board copy is `.kit/board_data/board.db`
(`docs`, collection `comments`).

**Classes:**
- **LOST NO REASON**
- **LOST WITH REASON** (the reason is cited)
- **PRESENT** (cited at HEAD, or carried by a planned step)
- **UNSURE**

`T` is `kit/board/board.template.html` and `S` is `kit/board/shim.js`.

## Result

| Area | Searched | New LOST NO REASON |
|---|---|---|
| 1. The owner's 88 comments | All 88, read in full (`from = 'owner'`). Checked against git: the 527 `board/comments/*.json` files added in `git log --all` hold the same 88 owner ids (0 only in git, 0 only in the db) | **0.** Every instruction is PRESENT, already in `audit2-summary.md`, or a one-off order. See §1 |
| 2. The 62 consultant comments | Every `suggestion` field (61 non-empty), its `verdict` (44 continue, 18 redirect), and the post's status. The owner's Likes (9, all on posts or threads, none on a consultant comment) and his replies (0 to a consultant comment) | **0 accepted and lost.** He never accepted one directly. The orchestrator acted on the redirects, and those are built or already listed. One proposal was never taken up (C14, §2) |
| 3. `docs/DESIGN-PRINCIPLES.md`, `docs/design/*.md`, `docs/WHAT-NOT-TO-BREAK.md` | Each of the 13 principles, grepped in `T`, `S`, `kit/kitcore`, `tests/` | **0 lost.** One "Check:" line is false at HEAD (§9, the lead check, already in audit 1). The "Known breaks" section is stale |
| 4. The 48 `wip/*` branches | `git cherry HEAD <branch>` for each. For every `+` commit: its subject, its files (`--name-status`), every `def`/`function` it adds, whether that name is in HEAD's tracked files, and whether the `.py` body differs (whitespace-normalised). Absent names were then looked up under other names (`rg`) | **0.** Every absent function was removed by a step with a reason, renamed into `kitcore`, or is already listed (§4) |

## Ranked findings (none is a new unrecorded loss)

1. **UNSURE: DESIGN-PRINCIPLES §9 still promises a check that no longer exists.** It says "`kit.py done` refuses a
   post without its lead", and the form template still tells parts that done refuses a file name, hash, command or
   code in the lead (`kit/kitcore/form.py:54`). `plain_notes` was deleted in P3.1a (`6d5437cd0`), and its regexes
   `form._TECH`, `_PRODUCT` and `_MEDIA` (`form.py:133-135`) now have no caller. Audit 1 lists the loss and P3.1c's
   Source line names it, but P3.1c's "restore" bullets cover only his comments, not the lead.
2. **Not accepted, still open: C14.** Proposed step: "a retired board token expires or can be revoked". Every token a
   machine ever used still unlocks the board (`board_token.retire`, `board_server._is_retired:4349`). No step, plan
   line or ledger entry was found (`rg -i "revok|retired token"` over the posts and `CLEANUP-PLAN.md`).
3. **Dead code, not a loss: `kitcore.review.start_from_done` has no caller.** Searched `kit/`, `scripts/` and `tests/`.
   `done` starts the review in `board_facts.py:410` instead, so his O60 ("why haven't reviews been running") holds.
4. **Records only: 7 review probe scripts live only on `wip/review-*`.** They are `CR-train-reviews-4-intent-gate-probe`,
   `CR-cl16-…-bg-path`, `CR-cn1-…-ab-rerun`, `CR-cn1-…-guard-shapes`, `CR-lr1-…` ×2 and `CR-train-green-main-4-asks-push`.
   Their findings reached HEAD as tests: `test_asks_push_cases.py`, `test_cn1_canary.py` and `test_lr1_lean_resume.py`.
   This is the same pattern as census row #9: what a review branch writes does not reach the trunk.
5. **Stale doc: DESIGN-PRINCIPLES "Known breaks" lists two breaks that are fixed.** The header overflow is guarded by
   `T:39` and `kit/board/test_page_layout.js`, and the phone check is CL10's `test_page_phone_bars.js`.

## §1 The owner's 88 comments

- **No instruction (23):**
  - a test: O1;
  - Likes or 👍: O3, O4, O7, O11, O37, O39, O51, O59, O65;
  - a demo: O2;
  - pure questions: O9, O10, O21, O32, O46, O62, O81;
  - "why didn't you…" with no new ask: O13, O24, O47, O83, O84.
- **The other 65 hold the instructions below.**

| His words (comment no., date 2026-11-…) | Class | Evidence |
|---|---|---|
| Text never runs off screen, "make sure it never happens again" (O5, 22T22:03) | PRESENT | `T:39`; `test_page_layout.js` |
| Done tasks stay in the train task view (O5, O15) | PRESENT | `T:3931` |
| The new-badge clears once seen; seen state saved (O6, O14, O17, O26, O30, O38) | PRESENT | `T:2811`; cl21, cl22 graded PRESENT by the board census |
| The check marks mean read (O8, O24) | PRESENT | `T:2871` |
| Pictures show; inline viewer resizes downward; any document type (O18, O25, O28) | PRESENT | `S:5068`; `kit/board/vendor/pdf.min.js`; `test_page_pics_phone.js` |
| The phone header fills the top, edge to edge (O22) | PRESENT | `T:366`, `S:2334-2337` |
| A comment made from a picture viewer goes to the post's session (O23) | PRESENT | `T:3058` |
| Full UI/UX audit, every item in his list (O40) | PRESENT | `docs/CL27.md` (33 checks in `test_page_ux.js`); keyboard `T:913`; count bar removed `T:4550`; `-webkit-tap-highlight` in `T` |
| Markdown lists, "§" with commas, the linked section first visible (O41) | PRESENT | `S:1704`, `S:1712`, `S:5002`, `S:4723` |
| Trains as task lists; sorting; collapsible cards; no gaps (O42-O45) | PRESENT | `T:931-947`, `T:3954`, `T:4007`, `T:4050` |
| Everything in the post; inline SVG and diagrams, not linked docs (O48-O50, O53, O56) | PRESENT | cl36, cl57 graded PRESENT; `renderMermaidBlock` in `S` |
| Continue the crashed train tasks (O12) | PRESENT | `launch --continue` (`kitcore/cli.py`, CL17) |
| Scripts write the board by themselves (O16) | PRESENT | `kitcore/steps.py:289-297` (CL13: launch writes the post and the Trains row) |
| Breaks must be workflow-agnostic and cheap; does the work follow his comments (O19, O27, O29, O31) | already in summary #1 and #5 | cl9b built `revert`, `asked`, `pair` and the sample. `pair` (`posts.py:577`) and `review_sample` (`review.py:144`) are PRESENT. `revert` and `asked` are gone (P3.1c, P3.1d) |
| "I basically just don't [want] any destruction of work and fixes already done" (O20) | PRESENT as a rule, unenforced | `docs/WHAT-NOT-TO-BREAK.md`; `CLEANUP-PLAN.md:678`. No check runs it: audits 1 and 2 exist because of it |
| Things he must decide go in his decision lane (O33) | PRESENT | `kit.py ask --needs`; `guard_rules.ASK_CHOICE_REASON` |
| Merge each checked part, then republish; trunk push on; install keeps what he enabled (O34-O36, O58) | PRESENT | `install.py:536-567` (`keep_on`, KEPT lines); `o50-trunk-decision` holds (records census) |
| Usage tracked by scripts in every session, every role, no tokens, agy included (O52, O57, O76, O77) | PRESENT | `scripts/usage.py` (agy transcripts `:246-291`); `save_on_stop.py:41`; `install.py:1536` |
| No typing in chat; message length and format limits between sessions; said once (O54, O55, O61) | PRESENT | `guard_rules.send_main:1485` (600 / 240 chars, `message_shape`); CL38 graded PRESENT |
| Reviews run (O60) | PRESENT | `board_facts.py:410` starts it at done. Later narrowed by him to milestone steps (RV1, `goal_audit.py:741`) |
| Not done until the real sessions ran (O63) | PRESENT | G1's real-run hold at land (`_done.py`, records census) |
| Sessions start in full auto (O64, O35) | PRESENT | `launch.py:529 --permission-mode`; `install.py:152` "best" |
| Launch orders: R3/R4/R5, "kill claude", review R5, "fix it", launch R4 then a common review (O66, O67, O73, O77, O82) | one-off orders | No lasting rule. The rule part of O82, `bin/board` not on a worktree, is `install.py:1199-1228` (A1) |
| ntfy for orchestrator messages and every reply to him; a tap opens the discussion; one token (O68-O70, O75) | PRESENT | `kit/notify.py:4-5`, `:136-164`, links `:101-117` (`?disc=`, no token in the URL); D3 in the ledger |
| Two orchestrators at once (O71) | already in summary #11 (cl66) | |
| Parts tick off their tasks live, on agy too (O72, O74) | PRESENT | `kit/hooks/task_sync.py:360` (agy `update_steps`, CL44 item 8) |
| A 30-minute check on parts (O73) | PRESENT | `resume_cmd.py:408`; `kit/templates/ORCHESTRATOR.md:7` |
| Takeover moves the runner; a platform never holds another's step (O78, O80) | PRESENT | R7: `launch.py:128-131` (`runner`); CL63 was dropped as a duplicate of R7 (orchestrator, under O79) |
| "Tell me you've added a part", not that it is a good gap (O79) | PRESENT | Ledger D6 (fix at once) and R17 (`guard_rules.ASK_CHOICE_REASON`) |
| Order launches by dependency (M9 before R3) (O85) | PRESENT | `queue_order.py:276-319`, `:437` |
| An agent compares M3's options, never him (O86) | already in summary #4 | His rule as the orchestrator recorded it (08:42: "an agent A/B test… never a question") is map_ab's blind bar, P5.1c |
| Remove the two autonomy settings (O87) | PRESENT | `install.py:80` `REMOVED_AUTONOMY_KEYS` |
| Test the three LS4 options on a new session (O88) | already in summary #17 (st1) | |

## §2 The 62 consultant comments

The owner never Liked or answered one (0 of 9 Likes; 0 owner replies with `reply_to` on a consultant id). "Accepted"
is read here as "acted on by a step". Proposals that set up a lasting mechanism:

| Proposal | Class | Evidence |
|---|---|---|
| C1: the usage hook in every repo, every role | PRESENT | `save_on_stop.py:41`; `install.py:213`, `:251` |
| C6: an opposite-verb pair counts only on a shared object | PRESENT | `kitcore/memory.py`; `tests/test_memory_replace.py` |
| C14: a retired board token expires or can be revoked | **never taken up** | Ranked finding 2 |
| C15: a Done part saves to `wip/<branch>` | PRESENT | `save_on_stop.py`, `landing.py` (`wip/`) |
| C20: Mermaid draws each node once | PRESENT | `renderMermaidBlock` in `S`; `tests/fixtures/cl36_post_body.md` |
| C22, C24, C53, C55: resume delta, `seen_record`, the changes actor | LOST WITH REASON | P3.2 (resume always whole); CL91 retired the sync layer (`2f1e4e89c`) |
| C25: hooks use `session_role` | PRESENT | `guard_rules.py:718-724` |
| C26: settle D1 (the drop box) | PRESENT | Ledger D1; drop box in `board_server.py`, `board_cli.py` |
| C27: `KIT_BOARD_GIT_READ` | PRESENT | `compact.py`, `cli_main.py` |
| C33: CL66's router | already in summary #11 | |
| C38: an `EXPECTED_PLATFORM_RULES` pin | PRESENT | records census |
| C39: the `_orchestrator` hand-over gate | PRESENT | `post_gate.py:253-268` (CL62) |
| C40, C8: map glob checks; never-read flags | already in summary #2 | P3.3c |
| C50: secrets kept off the map; `.env` names | PRESENT | `_map_workflow.py:33-74`, `all_secret_names` |
| C51: `carried()` counts only taken-in commits | PRESENT | `landing.py` `def carried`; `tests/test_landing.py` |
| C52: CL76b intent cases proven by failing stress tests | already in summary #5 | P3.1d |
| C56: `asks_push` cases; ledger merge renumbers a same-id entry | PRESENT | `tests/test_asks_push_cases.py`; `append_merge.py:10-11` |
| C58: `train_close_reason` counts a started review as open | PRESENT | `steps.py`; `test_lr1_lean_resume.py` |
| C59: landing before review as its own step | PRESENT | `lands_after_review` (`launch.py:700`, rg1 into P3.1b) |
| C60-C62: cn1 guard shapes; map_ab rerun | PRESENT / summary #4 | `guard_rules` xargs/parallel, `test_cn1_canary.py`; map_ab → P5.1c |
| C43: rerun `closing_audit` after the "·" rule | already in summary #16 | |

The other 37 are one-off orders: land X, run K2 on Harmonize, ask the owner Y.

## §3 Design documents

**`DESIGN-PRINCIPLES.md`, principle by principle:**

| Principle | Class | Evidence at HEAD |
|---|---|---|
| 1. Mobile first, nothing leaves the screen | PRESENT | `T:39` anti-overflow; `test_page_layout.js`; `test_page_phone_bars.js` |
| 2. Gestures before buttons | PRESENT | pinch: 13 hits and two-finger touch: 9 in `S`; `shiftKey` (`T` 3, `S` 12); long-press in `T`; back-swipe off (`S:2098` `overscroll-behavior-x:none`) |
| 3. Icons, no emoji | PRESENT | `tests/test_no_emoji.py` exists |
| 4. Progressive disclosure, fading chrome | PRESENT | `S:2226-2269` (`photo-idle`, `.kit-pic-hdr.idle`); "see more" (4 hits in `T`) |
| 5. Pointer-aware drawers | PRESENT | `.kit-docs-drawer` (`S:2148`); edge handlers (68 "edge" hits in `S`) |
| 6. Scroll containment | PRESENT | `overscroll-behavior: contain` (`T` 4, `S` 12) |
| 7. OS-style windows | PRESENT | resize (`T` 10, `S` 22), snap (`T` 37, `S` 25) |
| 8. The interface learns him | PRESENT | `T:1478-1503` writes `_prefs.sections`; `kit.py sections` (`posts.py:266`) |
| 9. Two layers; the "Check:" line (done refuses a post without its lead) | **check line false** | Ranked finding 1 (`plain_notes` deleted; audit 1, P3.1c) |
| 10. A Like = yes; say it once; do it, don't ask | PRESENT, except the Stop "·" | `send_main` cap; R17. The Stop "·" is summary #16 |
| 11. Editorial typography | PRESENT | `72ch`, `1.65` in `T` and `S` |
| 12. One 5-state colour language | PRESENT | `T:193-244` (`kit-blink`, `kit-fade`, `--todo`, `--question`) |
| 13. Zero dependencies, live updates | PRESENT | no CDN in `T`; page tests SKIP without a browser (`test_page_layout.js:3`); `notify_ui_reload` in `board_server.py:766` |

**The other design documents:**
- `docs/design/board-v2.md` and `blueprint-v0.5-brief.md` lock Phase V's mockup decisions (`CLEANUP-PLAN.md:2120-2175`,
  V0-V1b). That work is planned, not built, so they were not graded against the code.
- `WHAT-NOT-TO-BREAK.md` § 3: the records census found it holds.

## §4 The 48 `wip/*` branches

| Branches | `+` commits | What they hold | Class |
|---|---|---|---|
| `cl88`, `lg2`, `map1`, `suite`, `sw2`, `review-CR-train-board-data-12` | 0 | Fully in HEAD | PRESENT |
| `ccr-25b6e37b-i8aeo8`, `land-m19`, `ln1`, `main-aHZCYS62`, `main-now`, `orch3`, `ccr-bae54c50-lg28uf`, `cl83` | 1 each | Ledger, archive or `map-added.json` lines only | Already in records census #9 (O90 on `ln1`). `map-added.json` is retired (P3.3) |
| `main-h1Di5UmY`, `main-tfVmCydq`, `merge-all`, `orch7`, `red-board-token`, `red-em2-ledger-checks-3`, `rf1`, `rg2` | 1 each | One redo-log file each | PRESENT: each file is in HEAD's `.board/memory/redo/` |
| `orch6-clean` | 1 | Empty | — |
| `orch6`, `cl79` | 7, 3 | Generated prompts, redo log, ledger | PRESENT (`docs/prompts/`, redo file in HEAD) |
| `ccr-f74540d7-i332xa`, `ccr-57c7f601-u9z630` | 18, 1 | Plan revisions 1-9, the v0.5 brief, routing row, O92; `kit_config.py` (3 defs, bodies equal) | PRESENT (records census, appendix) |
| `ccr-f2605c3a-g6czv5` | 1 | MAP5: a merged branch is checked on the trunk | PRESENT, moved: `posts.py:318`; the test is in `tests/test_done_runs_part_branch.py:56` |
| `cl16` | 2 | Auto-sync failures logged once; a test's git copy under temp may be written | PRESENT: `board_server.py:394` `_auto_sync_log`; `board_cli.py:260`, `:586-590` |
| `cl81`, `cl89`, `cl91`, `m16` | 1-2 | Their defs (2, 23, 2, 7) all in HEAD, bodies equal | PRESENT |
| `cl82` | 15 | Local-leader lease: 11 names absent | PRESENT, renamed: `board_git.local_leader_active:605`, `leader_claim:688`, `leader_release(mine=):717`, `artifact_sync_state:758`, `web_takeover._subordinate:125` |
| `main-JnJ9Dst5`, `main-h9WMB1fz` | 1, 3 | `train_every: 0`, milestone-only reviews; Vercel `deniedMcpServers` | PRESENT: `install.py:115`, `goal_audit.py:726-745`; `.claude/settings.json:102` |
| `cl67` | 1 | `_pin_step`, `_seen_forget_batch`… (the sync layer) | LOST WITH REASON: the post is `dropped`; CL91 retired the sync layer |
| `cl90` | 1 | `artifact_sent` (sync versions) | LOST WITH REASON: CL91 (`tests/test_cl90_structured_versions.py` kept) |
| `cl80`, `cl82` (its first 3 commits) | 8 | `hollow_tests`, `intent_coverage`, `tests/test_intent_run.py` | Already in summary #5 (P3.1d; P3.1a deleted them) |
| `dy1` | 17 (squashed into `b485667e8`, so `cherry` counts them) | `resume_fit`, the `stage_*` folding, `test_dy1_growing_data::ResumeFits` | LOST WITH REASON: P3.2, resume always whole (`CLEANUP-PLAN.md:1172`, `:1376`). DY1's loop-row kind is summary #9 |
| `red-cb1-claim-batch`, `red-cl54-prompt-from-pos`, `red-cl64-web-liveness` | 3, 2, 2 | `all_running`, prompt-drift tests, `heartbeat_fresh` | LOST WITH REASON: each post is `dropped` or `held`, with a reason (records census appendix); HEAD has `heartbeat_mins` (`board_facts.py:539`) |
| `review-CR-train-green-main-4`, `review-CR-train-reviews-4`, `review-cl16-…`, `review-cn1-…`, `review-lr1-…` | 1-3 | Review prompts and probe scripts | Records only (ranked finding 4) |

**Does each step's post claim this work?**
- Every step whose code is absent says why: `dropped` (cl67, the three `red-*` steps) or a plan step (cl80, dy1, cl90).
- No `wip/*` branch holds a "complete" step whose code is missing. The only ones of that kind are `ls1` and `st1`, which
  are not `wip/*` branches and are already listed.

## Not checked

- The 37 one-off consultant orders, each one: whether it was carried out. They are orders, not mechanisms.
- Behaviour was found by grep, not by running anything. PRESENT means the code exists at HEAD. It does not mean it
  passes.
- O9 ("posts made by the script are ugly"): which script he meant was not traced.
