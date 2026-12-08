# Audit 2: board census (owner, 2026-12-08)

**Question (owner):** which pieces of work he asked for on the board have lost their substance in the code, with no
recorded reason? Audit 1 (`flattening-audit-2026-12-08.md`) started from the plan's lists. It missed MAP6's modules and
R2's measurements. This audit starts from the board: every post, then the code at HEAD.

**Sources.**
- The local board copy `.kit/board_data/board.db`, read-only: 336 posts and 523 comments. Comments are linked by
  `post_id`; 0 are orphans.
- Git at `ccr-50c30806-l4lxji` (HEAD `e6e6d161a`, with origin fetched), including the unmerged `origin/<step>` branches.
- `docs/CLEANUP-PLAN.md`: Appendices A, B and F, and the P-step Delivered blocks.

## Method

1. **Every post sorted.**
   - **195 step or feature posts** (kind `feature`, `bug` without `red_on_main`, or a step id).
   - **141 skipped:**
     - 76 auto-filed "Red on main" bugs (`red_on_main` set). Plan P0.2 and P0.3 cover them.
     - 29 `_train-*` cards (a goal line, no acceptance list).
     - 21 info, demo or system cards: `_dashboard`, `_files`, `_orchestrator`, `_prefs`, `_trains`, `KIT-installed`,
       `CCW-…`, `failures-2026-12-05`, `o50-trunk-decision`, and 12 `demo-*`.
     - 12 questions (`q-*`, `cl27-q-trains-view`).
     - 3 sub-cards (`cl32-x`, and the two `r1-…-ed2a38`/`-96e7a3` cards).
2. **Ten step posts never built** (status `planned`) are listed, not graded: `cl68`, `cl69`, `cl84`, `ia2`,
   `m12-the-owner-s-design-decisions…`, `map3`, `r2`, `r3`, `r9-a-test-run-too-long…`, `rm2`.
3. **185 posts graded, 1,252 acceptance items.**
   - An item is each bar plus each subtask, leaving out the kit's auto "Redone…/Breached…" lines. A post with neither
     counts its body as one item.
   - Mechanical pass over every post:
     - every file named in bars, subtasks, body and `artifacts` was checked at HEAD;
     - every missing file got its deleting commit (`git log --diff-filter=D`);
     - every named `kit.py` command was compared with `kit.py --help` (and `usage` in `cli_main.py`);
     - every test file named was checked at HEAD;
     - every `landed` stamp was checked with `merge-base --is-ancestor` and by its commit subject;
     - every step branch was checked for commits not on HEAD (`rev-list`, `git cherry`).
   - Then a behaviour grep per post (about 150 patterns, listed in the evidence column below and in the scratch
     scripts), reading the function where the grep was ambiguous.
4. **Classes.**
   - **PRESENT:** the behaviour is at HEAD, possibly moved or renamed.
   - **GONE WITH REASON:** a plan, Appendix or owner-run step records why it went, or a restoration step is planned.
   - **GONE NO REASON.**
   - **UNSURE.**

## Counts

| | Posts | Items |
|---|---|---|
| Graded | 185 | 1,252 |
| PRESENT | — | 1,012 |
| GONE WITH REASON (incl. planned restorations) | — | 205 |
| **GONE NO REASON** | **10** (`cl9`, `cl9b`, `lg3`, `sw1`, `sw2`, `bg1`, `cl66`, `ls1`, `cl14`/`cl60`, `st1`) | **33** |
| UNSURE | 2 (`qu2`, `cl34`) | 2 |

### Where the 205 "with reason" items come from

- **CL91 retired the sync layer** (its own bars): `cl31`, `cl59`, `cl67`, `cl73`, `cl79`.
- **D3 and Appendix B #6** (the audit gate replaces the intent check): `cl76`, `cl80`.
- **Appendix A** ("brief injected"): `rg2`, the brief-guard line of `cl28`.
- **P3.2c** (12.7 s over the hook's limit): `m5`, `cl58`.
- **The owner's 3,000-byte answer** (no folding): `dy1`'s folding.
- **P0.3/P3.1** (no RED posts): `cl85`'s red step.
- **P2.3** (the mid-turn save raced the agent's commits): `cl55`'s timer save.
- **Superseded by MAP6, then P3.3:** `map1`, `map5`.
- **Restorations planned:**
  - P3.3c: `map6`, `m3`, and `m9`'s add-at-done;
  - P5.1c: `map2`, `cn1`'s map_ab arm;
  - P3.3b: `m2`;
  - P4.0: `m10`, `m19` found work;
  - P3.1c: `cl9b`'s asked part.
- **Appendix F superseded or planned:** `bl1`, `bl2`, `m17`, `gt1`, `map2v`, `map4`, `rd-…`, `ls3`, `m18`, `fb1`,
  `em4`, `cl86`, `r9-a-new-step…`, `st1`'s unrun trials.
- **Appendix B #20:** `g1`'s goal test, which the `[cross-entry]` test replaces. `land` still holds a step whose
  real-project run is owed.

### Audit 1 points this census settles

- **`cl66`:** was UNSURE. Now GONE NO REASON: the code never reached main.
- **`r1` branch:** `pl1` (merged) records "0 of 515 lines of R1's adapter kept: main already seeds a single-branch
  clone". That is a recorded reason.
- **`m4`:** restored.
- **`ls3`, `m2`, `map3`:** now plan steps.

## Every GONE NO REASON and UNSURE item

| Post | Item (the post's words, shortened) | Class | Evidence searched |
|---|---|---|---|
| `cl9` | "a check that cannot fail is refused, one that can is accepted" | GONE NO REASON | `_done.done()` runs 8 checks (`DONE_CHECKS`, `kit/kitcore/_done.py:26`). None runs the post's `check` and then its `breaks`. `prove_check` (`posts.py:492`) has one caller left, the ledger's design proof (`memory.py:581`). The form still demands `breaks` (`posts.py:257`), but nothing runs it. Appendix B #19 says "replace with scoped suites + boundaries green", with no reason given for dropping "the check can fail". P3.1a deleted `breaks::DemoStep`. |
| `cl9b` | "4 of 4 plan steps built (revert, asked, pair, sample)" | GONE NO REASON (asked → P3.1c) | `breaks_cheap::Revert/Asked` deleted in P3.1a (`6d5437cd0`). Nothing at HEAD reads `breaks: revert` (`rg "breaks" kit/kitcore`: form, redo labels, help text only). |
| `lg3` | "done now fills `write revert <start commit>`"; "done refuses breaks" | GONE NO REASON | `start_commit` is still stamped (`form.py:39`), but done never uses it (the same search as `cl9`). |
| `sw1` | "shipped texts naming a `kit.py` command the parser lacks: 0" | GONE NO REASON | `named_missing_commands` deleted in P3.3 (`681f55d00`, `-def named_missing_commands`). `tests/test_sw1_switches.py::test_I6` has been red since. P3.1a lists it as "red before and after", not as a decision. |
| `sw2` | Reach rules at done: (1) commands added, renamed or removed reach the index and the texts; (2) capability rows follow platform changes; (3) config keys keep one default and the guides are updated. The bars: 16/16 fixture diffs refused, the CL91 replay with 30 refusals, parser vs argparse 66/66. | GONE NO REASON (map part → P3.3c) | `reach_commands`, `reach_platforms`, `reach_config` and `check_reach` deleted in `681f55d00`, along with `tests/test_sw2_reach.py`. Appendix B #17 says "`check_reach` retire (P3.3)" and gives no reason. P3.3c restores only the anchored-map part. `rg "reach_\|named_missing"` at HEAD finds 0. |
| `bg1` | The orchestrator's foreground long calls refused: 20 of 20 forms (land, done, step complete, end_session, tests…). Background calls and parts pass. The hook works on web and cli. | GONE NO REASON | Never on main: `origin/bg1` has 7 commits not on HEAD, and `tests/test_bg1_background.py` exists only there. P3.1b built opt-in `land --bg` and `done --bg` instead. `guard_rules.py` has no foreground refusal (`rg "run_in_background"` finds 0; `background()` is only about roles). Appendix F rewrote the goal as "explicit flags" without saying why the refusal goes. |
| `cl66` | `_orchestrator` keeps one address per live orchestrator. A web takeover keeps the agy entry. The clerk and Likes route to the owner of the post. "19 of 19 tests". | GONE NO REASON | Never on main: `origin/cl66` has 11 commits, and `test_cl66_two_orchestrators.py` exists only there. Appendix F says "built into P3.4 (`sessions.py`)", but P3.4's Delivered never names `cl66`. `sessions.step_owner` reads one `_orchestrator.session_id` (`sessions.py:123`). Audit 1's UNSURE is settled. |
| `ls1` | "Takeover block: hand-over comment in full + claim line first"; "a fresh session gets orchestrator 3's hand-over in full"; "12 of 12 LS1 tests"; "tests on a fixture board" | GONE NO REASON (post says **complete**) | `latest_handover` and `board_orchestrator` are only on `origin/ls1` (5 commits not on HEAD), and `tests/test_ls1_takeover_resume.py` was never on main. The post's `landed` stamp `0117c6b40` is "Merge origin/main into sw1", which is not LS1's work. Kept from LS1: the claim writes `session_id` (`sessions.py:228`, from another commit), and a resume is now always whole (P3.2c). |
| `cl14` | "hook tests: the closing message is a single '·'" (enforced at Stop) | GONE NO REASON (drop recorded, no why) | `save_on_stop.closing_verdict` (`:313`): "the closing-length '·' retry is gone (P2.1): the rule is said at SessionStart instead". `guard_rules.py:1475` says the same. Appendix A's `kit_say_it_once` row says "the rest is dropped", and Appendix F's `m17` row says "the '·' retry is dropped". Neither says why. |
| `cl60` | "the line is said after 3 of 3 last steps, and the '·' closing counts 0 of 1 long first closings" | GONE NO REASON (same as `cl14`) | Same as above. The guidance survives at `stage_gate.py:344-356`, but nothing checks a turn's closing length. |
| `st1` | The fixture step and isolated trial, arms A/B/C as patches, the measurer (pieces 1–3, done) | GONE NO REASON (post says **complete: landed at 22f79cf6f**) | `scripts/stage_trials.py`, `tests/data/st1_arms.patch` and `tests/test_st1_stage_trials.py` (1,125 lines) exist only on `origin/st1`. The stamp `22f79cf6f` is EM3's commit ("memory: session-end clustering"). Appendix F keeps `q-st1` open, but says nothing about where the harness is. |
| `qu2` | "every registry conflict-free; done and the queue detect a new shared registry; two open steps on one region serialised; a two-branch merge simulation" | UNSURE | Appendix F says "built into P3.3 (carte generated) + B-lints + append-merge", but P3.3's Delivered does not name `qu2`. `append_merge.py` covers the ledger only. P3.6 checks the `.kit/` copies. There is no test that merges two branches each adding a command, a capability row and a config key (`rg -l "registry" tests` finds none). P3.1a's queue overlap compares module paths, not regions. A merge simulation would settle it. |
| `cl34` | "traces through the flow: 3 of 3 hold on Harmonize (`scripts/memory-inventory.py`)" | UNSURE | Neither the script, `docs/CL34.md` nor `docs/cl34/memory-flow.svg` was ever in git (`git log --all` finds none). They may live only as Artifact files. CL34 was a design and inventory step, so this may not be code. |

## The losses, ranked by impact

1. **`cl9`/`cl9b`/`lg3`: `done` no longer proves a step's check can fail.**
   - What the owner loses: the check he asked for ("checks that must be able to fail"), while parts still write a
     `breaks` line that nothing runs.
   - A step can pass `done` with a check that proves nothing. Only the suites being green remains.
2. **`sw2`/`sw1`: a change's reach is no longer checked at `done`.**
   - A renamed command, a new capability row or a config key can leave guides, the index and texts stale.
   - `test_sw1_switches::I6` and `test_cl28::test_every_kit_command_is_in_the_index` are red on HEAD.
3. **`cl66`: two live orchestrators (agy and web) share one address.**
   - His comments, Likes and parts' reports can go to the wrong orchestrator after a takeover.
4. **`bg1`: the orchestrator can block for minutes on a foreground `land`, `done` or suite.**
   - `--bg` exists, but nothing makes the orchestrator use it, so "the orchestrator never blocks" depends on its
     discipline again.
5. **`ls1` (and the board's truth): a takeover's first read no longer opens with the outgoing orchestrator's hand-over
   in full.**
   - The post says "complete" with a landed stamp on another step's merge. BT2/RA1's one-landed-fact rule did not catch
     it.
   - The orchestrator-handoff skill's manual "read post `_handover`" partly covers the hand-over.
6. **`cl14`/`cl60`: the one-"·" closing in sessions the board opened is advice again, not enforced.**
   - Long closings in his chats can come back unnoticed.
7. **`st1`: the stage-trial harness exists only on `origin/st1`, while the post says complete.**
   - Whoever runs `q-st1` (Antigravity, after P2.6) would rebuild 1,125 lines or not know they exist.

## Two patterns

- **A "complete" stamp on another step's commit.**
  - `ls1` (SW1's merge) and `st1` (EM3's commit) are complete on the board, with code that never reached main.
  - The other landed stamps all exist and are on HEAD. Twelve point at merge or regenerate commits, and those were
    not re-proved here.
  - A cheap guard: `facts` refuses a landed stamp whose commit carries none of the step branch's own patches
    (`git cherry`).
- **"Built into PX" on a branch-only step.**
  - `bg1` and `cl66` were finished on their own branches, then held as "built into P3.1b/P3.4". Those PRs built less
    (`bg1`) or nothing (`cl66`).
  - Same remedy as audit 1: P0.5's lint should make each Appendix F row list the source post's Done-when items it
    covers.

## Not checked

- **The owner's 88 comments, checked one by one against the work they started** (32 sit on step posts). That is
  P3.1c's job: "his words checked at done". Only CL9's 5 and CL37's and CL34's 6 each were read.
- **Page features** (`cl6`, `cl10`, `cl12`, `cl21`, `cl23`, `cl27`, `cl35`, `cl36`, `cl57`) are graded PRESENT because
  their `kit/board/test_page*.js` tests exist. V1b's three page-cleanup PRs were not re-run against those tests here.
- **Behaviour greps are not runs.** No suite was run (read-only audit). PRESENT means the code and its named test exist
  at HEAD. It does not mean the test passes.
