# Audit 2: what the cleanup lost, merged (owner, 2026-12-08)

Three censuses that start from what existed before the cleanup, not from the plan's lists:
`audit2-code-census.md` (every function, class, constant and file gone since base `05e7ddea5`),
`audit2-board-census.md` (every step post's Done-when items, 1,252 graded), `audit2-records-census.md`
(ledger entries run, 523 comments, docs, 99 unmerged branches). The first audit
(`flattening-audit-2026-12-08.md`) missed MAP6's modules and R2's measurements because it started from the plan.

## Every loss with no recorded reason, merged across the three, and where it goes

| # | Loss | Found by | Goes to |
|---|---|---|---|
| 1 | `done` no longer checks a step against the owner's words (`check_asked`, `check_his_words`) | audit 1, code | P3.1c (todo) |
| 2 | MAP6's modules, external entries, `carte add`/`confirm`, done's map checks | code, records (O86) | P3.3c (done) |
| 3 | M10 fix kinds and found work no longer recorded | audit 1, code | P4.0 (todo) |
| 4 | map3's blind measurement | audit 1, code | P5.1c (todo) |
| 5 | `done` no longer proves a step's check can fail: the form asks for `breaks`, nothing runs it (cl9, cl9b, lg3); nothing detects tests that prove nothing (CL87); ledger F24 is hollow | board, code, records | **P3.1d** |
| 6 | SW1/SW2's reach checks at `done`: a removed command still named in README, AGENTS.md or docs; a new config key with no default in `install.py`; texts and matrix (P3.3c restored only the map part); `sw1::I6` red | board, code | **P3.1e** |
| 7 | "Complete" stamps that point at another step's commit (ls1 → a merge into sw1, st1 → EM3's commit); steps "built into PX" when PX built less (bg1) or none (cl66) | board, records | **P3.1f** |
| 8 | R19, the owner's rule that every breach is logged from the transcript: BL1's `kit/breach.py` (604 lines) never merged; audit 1 counted it kept | records | **P4.1c** |
| 9 | LG1's loop guard (43 of 43 real loops caught) cut to one kind: cycles, refused-again retries, trunk chases gone | code | **P2.4b** |
| 10 | LS1: the takeover opens with the hand-over comment in full, never merged | board, records | **P3.2d** |
| 11 | CL66: two live orchestrators each keep their address, never merged (11 of 12 functions absent) | board, records | **P3.2d** |
| 12 | The orchestrator answers the owner only from a fresh read of the board: survives only in agy's `board_reply` | code | **P4.1b** (with `kit.py find` and the JIT rule) |
| 13 | Ledger entries whose check exists but no longer tests the rule: F24, F60 (re-point promised, never done), D5's first clause (never enforced) | records | **P0.6** |
| 14 | `r9`'s branch (11 functions) not cited by P5.4, which builds the same | records | P5.4's entry cites it (done here) |
| 15 | BG1: the orchestrator's long foreground calls are no longer refused (P3.1b made `--bg` opt-in) | board | owner: refuse again → **P3.1g** |
| 16 | CL14/CL60: the single "·" closing is advice only, no longer refused at Stop | board | owner, 2026-12-08: advice only (the reason now recorded) |
| 17 | ST1's stage-trial harness (1,125 lines) only on its branch; its post says complete | board | P3.8 (owner, 2026-12-08: "Restored") |
| 18 | `map flow` and the memory joints on files, gone for consumer projects too (the reason given covers only the kit) | code | P3.3d (owner, 2026-12-08: "Why isn't it in kit then?": no reason was ever given; restored for every project) |
| 19 | LG1's part lockout (removed on purpose by P2.4: "it never denies tools") | code | owner, 2026-12-08: notices only |

## Round 2 (`audit2-round2-code.md`, `audit2-round2-records.md`)
| # | Loss | Goes to |
|---|---|---|
| 20 | The home's "Waiting for you" card, which the owner had asked back (BD8), removed as "hidden" when it was shown | **P4.1d** |
| 21 | `land` no longer reruns a step's own check on the merged tree | **P3.1h** |
| 22 | The WIP save every 5 minutes (moved to Stop for a measured race; the bound not replaced) | **P2.3b** |
| 23 | The "For you:" / "My suggestion:" highlight in posts and comments | **P4.1d** |
| 24 | The lead check (`plain_notes`, DESIGN-PRINCIPLES §9) | **P3.1c** extended |
| 25 | `land`'s retry when origin moves (reason recorded: one merge), the paragraph audit fold, Focus's one-key approve (his no-shortcut rule) | reasons recorded; kept retired |
| 26 | C14, a retired board token expires or can be revoked: proposed by a consultant, never taken up | P0.7, done (owner, 2026-12-08: the command, no expiry) |
| 27 | DESIGN-PRINCIPLES' stale "Known breaks", `review.start_from_done` dead | fixed directly |
| 28 | EM5's one-rule check reads only the ledger: a rule written in code comments, the command index, a goal line or a template (CL89's "a cause seen twice becomes a step") kept contradicting D6 after EM5 merged the topic | records | texts fixed (2026-12-09); the check extended: P0.6 |

## The causes
- A post closed against a plan step without comparing its branch, or its Done-when list, with HEAD.
- A "retire" with no reason; a ledger re-point checked for existing, not for meaning.
- An audit that starts from the plan finds only what the plan admits to.

## Not yet checked (round 2)
Branches cut inside functions that kept their names; the board page's JS/HTML; the hook tables; whether each
re-pointed ledger entry enforces the same rule; the owner's 88 comments one by one; the 62 consultant comments'
proposals; `docs/DESIGN-PRINCIPLES.md`; the 48 `wip/*` branches line by line.

Found while checking #27 (2026-12-08): `tests/test_cl32_roles.py::Principles::test_scope_filter_hook` passes alone
and fails after other files in `pytest -x tests/ -k "design or principles or review or ledger"`, with or without these
edits: a test-order leak (an earlier file leaves `kit` patched). Its own step comes with P3.1c's test work.

## Red tests fixed (2026-12-08)

Class: (a) a stale test, the behaviour changed by a recorded step; (b) a real regression, the code fixed; (c) left for
the owner. No test was deleted or skipped.

| Test | Class | Fix |
|---|---|---|
| `cl28` every command in the index | b | P3.7's nine glossary aliases had no index row: one row names them |
| `qu1` I6 ×2 | b | since P3.4b kit.py's parsers live in `kitcore/cli.py`; the queue's command check reads them there |
| `ra1` I7 | a | the test's copy of `scripts/kit.py` lacked its modules (P3.4b): `kit/kitcore` copied beside it |
| `ra1` I9 | a | P2.2 retired the intent's date check (the audit and `stage_gate` hold "before the code"): asserts no late-code error |
| `ln1` I6 | a | the live board has every open step held (the cleanup's freeze): the throwaway copy releases holds as it ends runs |
| `cl51` | a | the guard is intact; since P3.4b it reads `_board_git.artifact_here()`: markers updated |
| `ms1` I8 | b, a | 29 refusals: STALL_MIN's, `land_suites_timeout_s`'s and `git()`'s sources were lost in moves (restored); P2's hook merge moved 17 timeouts without the baseline (carried over, 18 → 17); 12 new timeouts and 13 limits given `signal:` sources; `DEFAULT_MAX_AGE_MIN` (P2.2) and `TRUNK_*` (P2.4) out of the headline list, P2.4b puts `TRUNK_*` back |
| `cl64` I4 | b | the train line waited 120 min to call a step whose session ended stalled; it follows P1.3b's one rule (`state.stalled`) |
| `checkout_fresh` ×7 | a | 6: the test cleared `CLAUDE_CODE_REMOTE` but not `CLAUDE_CODE_REMOTE_SESSION_ID`, so a cloud container read as cloud_vm; 1: P3.2c, `resume` names `start` and moves nothing |
| `cl32` Principles (order) | b | collection imports every file first, so the last kit copy held kitcore's hooks; `kit.py` has `_register()` and conftest calls it per file |
| `new_install` ×5, `local_leader` ×2 | a | earlier today (`5e38c1015`): moved functions called on their modules; the lease is `start`'s (P3.2b/c) |
| `post_gate` NoWayRound (order) | b | passes in the full ordered run after `aa29faa36` (the same per-file hooks fix) |
| `lf1` stress I5 | a | `kit.py map --check` was retired by P3.3: the carte builds and every added entry keeps its check |
| `gt2` I6 ×2 | a | P3.4 moved `goal_test` into `kit/kitcore/goal_audit.py`: read there, or in `scripts/kit.py` on an older trunk |
| `cl30` ×3 | a, b | the fixtures predated P1.4's repo scope (Case 6): scoped; and a scope refusal came out as a Python traceback: now said with exit 2 (`board_git.artifact_scope_refusal`, new test) |
| `cl44` Bug1, `claims_notify` ×2 | a | the tests left this cloud container's `CLAUDE_CODE_REMOTE*` markers on: cleared |
| `bd2` I2 ×2 | a | the "newer" git card was dated 2026-12-05, older than the server's rebuild at the real now: dated after now |
| `bd1` I7 | a | the live `qu1` is complete now: the replay takes its in-progress version from the git copy's history |
| `nl1` I5 ×2, `lg3` I6 (order) | b | `test_bd2_receive_cards.py` set `KIT_NO_LEDGER=1` at import; collection imports every file, so the redo log was off for the whole run and `redo_refused` returned None: the switch is set and given back in bd2's own `setUpModule`/`tearDownModule` (the three together: 3 failed before, all pass after) |
| `cl61` fold_at_update (order) | not reproduced | failed once in a full ordered run (a different case than the coordinator saw), passed in the next two ordered runs and 5 runs alone: flaky, not fixed |
| `dy1` I6 | **b** (was c) | not an owner call: EM5 had already merged the topic into D6 (one rule). `redo_raise` follows D6; when every step that hit a cause is closed (`gt1`, P0.2), the cause now goes to the live step holding the most causes of its kind family, never a new step (`_redo_kind_holder`, 2 tests in `test_g2f_cl89_redo_board.py`). The texts that still said "a cause seen twice becomes a step" follow D6: `redo.py`, the command index, CL89's goal line, `orchestrator.md` (owner, 2026-12-09: "Go ahead") |

