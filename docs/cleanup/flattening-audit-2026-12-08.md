# Flattening audit of the cleanup plan (2026-12-08)

**Question (owner):** the plan took R1 in as "a capability row `agy_web` (only values, no code)" (Appendix F). R1's probe
tiers were dropped without a recorded reason, and the `agy_web` row never landed. Did the same thing happen to anything
else the plan took in?

**Scope read:**
- Appendix F (every board step the plan absorbs, closes or keeps).
- Appendix B (the fate of each `done` check).
- § 3.3 (capabilities) and § 3.4 (repo scope).
- The P1.2, P1.5, P3.2 and P3.3 entries and their Delivered blocks.
- The source posts, from the local board copy `.kit/board_data/board.db` (336 posts).
- The source commits.
- The code on `ccr-50c30806-l4lxji` at `c664a7123`.

**Not audited:** the template consolidation (P3.5, 24 → 9) and the P2 hook-by-hook mapping (Appendix A); spot checks
only. "Unsure" marks thin evidence.

## Summary

| Class | Count | Items |
|---|---|---|
| KEPT | 16 | `bt2`, `cl70`, `bt3`, `dw1`, `ow1`, `cl74`, `cl65`, `cl46`, `bl1` (observe part), `bg1`, `rg1`, `cl63`, `r8`, M4 readers (after `12cb092fe`), `map3` traps (in `step0/survey-map.md` § 5), § 3.4 scope (`board_store.scope`) |
| FLATTENED | 1 | `r1`: probe tiers, the `browser` and `policy` axes, and its git-mirror bridge (now P3.4e, except the bridge) |
| PLANNED-BUT-LOST | 5 | `agy_web` profile (§ 3.3, P1.2; now P3.4e) · `m2` install builds the first carte and a health line · `ls3` (recorded as an open point of P3.2) · P1.2's "no `== "web"`" lint (built late, in P3.4d: resolved) · M4 readers in P3.3 (restored in `12cb092fe`: resolved) |
| DROPPED SILENTLY | 4 | the owner's-words `done` checks (`check_asked`, `check_his_words`, `plain_notes`) · the M10 fix-kind checks at `done` (`record_step_fix`, `scan_fix_commits`) and `found_work_errors` · `map3`'s blind A/B quality bar (`map_ab` deleted) · R1's adaptation branch `part-r1-antigravity-web` (unsure whether today's code covers it) |
| DROPPED WITH REASON | 3 | `cl75`/`rv1` wider review triggers (owner's RV1 "only milestone reviews", `de7552191`, 2026-12-04) · the M5 whole-resume delta (P3.2c: 12.7 s, over the 12 s hook limit) · `check_intent` (replaced by the audit, D3) |
| PLANNED NOT YET BUILT | 7 | `r2` (measured 2026-11-27; its profile is now in P3.4e) · `m18`, `fb1` (P4.1) · `cl86` (P4.2) · `r9` (P5.4) · the cross-pillar review trigger (dead until P5.2) · P3.4e |
| UNSURE | 1 | `cl66` (one orchestrator address per runtime) |

## Findings that are not KEPT

### 1. `r1`: FLATTENED (being restored as P3.4e)

**What R1 specified.** R1's comment `board/comments/r1-capability-taxonomy-20261202.json` (commits `0d10bf7c2` and
`33bba337d`) specified:
- six orthogonal axes, including `browser` (`none`/`headless`/`user_chrome`), `policy` (`privacy`, `cost`), the
  `read_only_git` and `http_invite` values, and `spawn`;
- three probe tiers;
- a note that its bridge (`origin/part-r1-antigravity-web`) must land before R3 routes steps to Antigravity web.

**What the plan and code kept.** Appendix F, line "`r1` … P1.2: a capability row `agy_web` (only values, no code)",
kept a row of values and none of the probing. The code has neither the probes nor the `browser` and `policy` axes
(`kit/kitcore/platform.py` `CAPABILITIES`).

**Remedy.** P3.4e restores the tiers and `agy_web`. Also add `browser` (P5.1b's browser route needs it) and `policy`
(R3 and tier 3 need it) as capabilities in P3.4e.

### 2. `agy_web`: PLANNED-BUT-LOST (being restored as P3.4e)

**What was planned.** § 3.3 lists `agy_web` as its own platform. P1.2's step 2 said "rebuild them as § 3.3", and its
values were to be "confirmed in P1.2 on Antigravity's cloud devbox".

**What landed.** `PLATFORMS` has `web`, `cli`, `agy`, `cloud`, `arena` and `generic`; there is no `agy_web`.
Antigravity web still detects as `cloud`. P1.2's row says "done" with no note of the omission.

**Also not built from § 3.3.** These § 3.3 items didn't land either (unsure whether each was dropped on purpose):
- `session_id_env`;
- `launcher: agy_p` for `agy`;
- the `arena`/`generic` → `default` aliases.

**Remedy.** P3.4e. Its Delivered block should say which of the items above it settles.

### 3. `m2` (install draws the first map): PLANNED-BUT-LOST

**What the source asked.** Post `m2-install-draws-the-first-map` asks for three things:
- install builds the first map once, and `--update` says what changed;
- the welcome and resume name the map's health in one line;
- `tests/test_map_install.py`.

**What the plan did.** Appendix F maps it to "P5.1 (step 0 survey) + P3.3 (`carte` at install)". Neither did it:
- P3.3's entry ("`carte.py`; the map retired") says nothing about install.
- `install.py` has no call to `carte`/`blueprint`.
- No health line appears in the welcome or `resume`. The only use is `resume --brief` listing the modules a part
  touches, at `kit/kitcore/resume_cmd.py:311-315`.

The post still reads "held: built into P5.1 + P3.3".

**Remedy.** A small plan step: install runs `kit.py carte` once, `--update` diffs it, plus one health line.

### 4. `ls3`: PLANNED-BUT-LOST, recorded

**What the source asked.** A takeover reads the Artifact board only from the hand-over time. Measure the bytes before
and after.

**What the code does.** `kit/kitcore/artifact.py:290-294` starts from the local copy's newest stamp, else
`2000-01-01`, not from the hand-over. The P3.2 row records it as open.

**Remedy.** Keep it as P3.2's open point, or give it its own step.

### 5. The owner's-words `done` checks: DROPPED SILENTLY

**What they did** (`scripts/kit.py` at `05e7ddea`):
- `check_asked` (`:5481`) and `check_his_words` (`:5463`) refused `done` unless each owner comment that started a step
  was answered by a bar. Its docstring: "A step that proves its own test and misses what he asked is what this
  refuses."
- `plain_notes` (`:7004`) kept agent text out of a post's first words.

**What the plan says.** Appendix B #4 and #5 say "retire", with no reason and no replacement.

**What the code has now.**
- The audit (P2.2) checks the code a step touches, not his words.
- The `asked` field is still collected (`form.py:99`) and shown to a review (`review.py:219`).
- Since RV1, only milestone steps get a review, so for every other step nothing compares the work with what he asked.

**Remedy.** The owner decides: re-add "each `asked` item is answered by a bar" as a `done` check, or record why it is
retired.

### 6. The M10 fix-kind checks and `found_work`: DROPPED SILENTLY

**What they did** (at `05e7ddea`):
- `record_step_fix` (`:15330`) made a fix step record its kind in the ledger.
- `scan_fix_commits` (`:15299`) collected `Fix-kind:` commits.
- `found_work_errors` (`:3713`) refused `done` while found work had no home.

**What the plan says.** Appendix B #8, #9 and #10 say "retire", with no reason. `scan_fix_commits` survives as a
command (`memory.py:476`), but nothing runs it at `done`.

**Why it matters.** The ledger's "repeated fixes become valves" flow (`m18`, P4.1) depends on fix kinds being recorded.

**Remedy.** P4.1 should say where fix kinds are recorded from now on, or re-add the record at `land`.

### 7. `map3`'s quality bar: DROPPED SILENTLY

**What the source asked.** The bar was "the gap to the oracle halves", measured blind with `scripts/map_ab.py`: no map
56-60%, carte 68%, oracle 89%.

**What happened.** P3.3 deleted `map_ab*` with the map. Appendix F says only that the "traps" idea goes to P5.1. The
traps survive in `step0/survey-map.md` § 5, but nothing measures whether the carte or the step-0 survey helps a model
answer.

**Remedy.** Record the reason, or add a measurement step for the carte.

### 8. R1's adaptation branch: DROPPED SILENTLY (unsure)

**What it holds.** `origin/part-r1-antigravity-web` (`f186217`) is 1,562 lines: `kit/antigravity_web.py` (start,
resume, tasklist, sub, comment, attach, done and save over the board's git copy on a cloud VM) and
`tests/test_antigravity_web.py`. Neither the plan nor its appendix mentions it.

**What exists today.** Today's code has some `git_mirror` handling (`_done.py:135`, `board_git.py:66`). Without a run on
Antigravity web it can't be confirmed that this covers the branch.

**Remedy.** P3.4e's Antigravity-web verification should run the branch's checks, then record "superseded" or port
what is missing.

### 9. The wider review triggers: DROPPED WITH REASON (stale text left behind)

**What changed.** `cl75`'s triggers (board data, the page, another step's commits) and `rv1`'s (last step of a train,
shared ground, `real: none`) were superseded by the owner's RV1, "only milestone reviews" (`de7552191`, 2026-12-04).

**What is left behind.**
- Appendix F and the P1.5b text still describe the old triggers.
- `review.needs_review_reason`'s cross-pillar trigger (`review.py:71-107`) can never fire: nothing writes
  `pillars`/`touched_pillars`/`cross_pillar` until P5.2.
- The posts read "held: built into P1.5b" although P1.5b is done.

**Remedy.** Update the text, and close the posts.

### 10. The M5 whole-resume delta: DROPPED WITH REASON (orphaned code)

**The reason.** P3.2c records it: the whole-resume sections take 12.7 s, past the first-prompt hook's 12 s limit.

**What is left behind.** `resume_delta`'s delta functions and their 10 tests are kept with no caller.

**Remedy.** Delete them in P4.2, or call them from `start --full`.

### 11. `r2` (Gemini profile): MEASURED, profile not built (corrected 2026-12-08)

First version of this audit said the measurement never ran: wrong. Gemini Tasks measured it live on 2026-11-27, in
comments saved as `ext-gemini-tas-*` (not under `r2`): reach (network off by default; with it on, clone, `resume`
and an HTTP board write work, hooks do not, `git push` has no credentials; first write in ~2.5 min) and concurrency
(parallel background subagents on one VM, sharing `/tmp`). What is missing is the profile: P3.4e now builds
`gemini_tasks` from these numbers, with the `board_io` value R1 called `http_invite`.

### 12. `cl66`: UNSURE

**What the source asked.** `_orchestrator` holds one address per live orchestrator, by runtime.

**What the code shows.** `sessions.step_owner` (`kit/kitcore/sessions.py:123-127`) reads a single
`_orchestrator.session_id`. Two things point the other way:
- per-step owners (CL49) and `test_cl93_handover_moves_parts` I4 keep each orchestrator's own parts;
- the post's own subtasks were marked done before the plan.

The post reads "held: built into P3.4", but P3.4 was a byte-identical move.

**Remedy.** One test, "a web takeover leaves the agy entry", confirms it or reopens it.

## A pattern across the findings

1. **A row reaches "done" with its source thinned out.** Appendix F rows that say "built into PX" were closed or held
   when step X was done, without checking the source post's own "Done when" list. That is how `r1`, `agy_web`, `m2`
   and `ls3` slipped.
2. **A "retire" carries no reason.** Appendix B's "retire" cells carry no `because`, so a guarantee such as "his words
   are answered" can vanish without anyone deciding it.

**Cheap guard.** Make each Appendix F row name the source post's "Done when" items it covers, and make each "retire"
cell carry a reason. A plan lint can check both.

**Outside this audit's scope:** `kit/kitcore/sessions.py:137` compares a device value with `"web"`. P3.4d's lint skips
device values on purpose.
