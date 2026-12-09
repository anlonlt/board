# P3.9 Simplicity review of everything added since audit 2 (2026-12-09)

The question for each item: is what it costs worth what it protects? Each one is kept, simplified or retired.
Nothing was retired. Four items were simplified (P3.9a–d below, one commit each). Every other item is kept, with
the reason.

**How it was measured.** A full clone at `5105067b6` (189 branches), with the board read from `origin/board-mirror`
(336 posts); the web clone is shallow, and `resume` there stops early. Lines count `kit/` once (not the `.kit/`
mirror) and leave out docs. Bytes are what the item prints into a session; ~tokens = bytes / 4. Timing scripts:
`t_done.py`, `t_facts.py`, `t_hollow.py`, `t_guard.py`, `t_carte.py`, `t_prof.py` (session scratch, not kept).

Baselines: `kit.py resume` 0.8 s, 13,039 B. `resume --role orchestrator` 27 s and 33,446 B (~8.4k tokens). Of those
27 s, 14 s are `landing_steps` (RA1, before audit 2) and 4.2 s are `follow_facts`; `stamps.check` (P3.1f) was 3.8 s
of the `follow_facts` time.

## The items built since audit 2

| Item (commit) | Code / tests | Where it runs | Cost measured | What it protects; what else protects it | Decision |
|---|---|---|---|---|---|
| P3.1c `d1f0740a0` check 8: his words, plain lead | +59 / 110 (11) | every `done` | 0.75 ms a post; ~183 B (~46 tok) per failing post | #1 and #24, the owner's words and DESIGN-PRINCIPLES §9. The unanswered-comment half overlaps land-readiness (`board_facts.unanswered_under`), but nothing else checks the lead. 149 of 302 existing posts would fail, mostly "lead names a commit/file": all of them predate the rule, and 0 of the 2 posts created since 2026-12-06 fail | **keep**: cheap, only at `done`, the owner's rule |
| P3.1d `a3208e834` `hollow.py`, `breaks` run | +195 / 90 (7) | `done` check 5, only once everything else is green | the step's check runs twice (green, then with `breaks`): 9.5 s for a 1-file pytest check; hollow scan 8 ms. 157–236 B when it speaks | #5: a check that cannot fail proves nothing; F24. `suites_green` runs the suites, but never with the fault planted. The owner's "Note it" (no check: a note) | **keep**. Open point for the owner below: the green run repeats `suites_green` when the check is one of the suites |
| P3.1e `064ea2a72` `reach.py` | +641 / 288 (18) | every `done` (check 6) | 0.29–1.28 s over 4 commits; 0 B on 3 of 4, 165 B on the 4th (a true miss: `blueprint flow` not in the index) | #6: a removed command still named in the docs, a config key with no default, a matrix row left behind. `test_cl28` and `test_platform_matrix` cover the index and matrix only when those suites run; texts and defaults have no other check | **keep**. Its 625 lines are the largest single addition: a candidate for P4.2's pruning, which can only shrink it with its 18 tests green |
| P3.1f `c75080177` `stamps.py` | +172 / 217 (20) | `follow_facts`: `facts`, `queue`, `launch`, `land` and `resume --role orchestrator` on a full history | **3.7 s on every one of those calls** (292 checks, 523 git calls) | #7: a "complete" stamp pointing at another step's commit. "Built into PX" was proved by counting the old branch's function names, against the plan (`ow1`) | **simplified, P3.9a–b**: proved on the plan and the board (PX done); the name census is gone; a true stamp, or a branch with no work of its own, is cached per branch tip (BT2's cache). **3.7 s → 0.7 s** warm. It now finds 3 unproved notes: `cl86` (built into P4.2), `fb1` (P4.1 + P5.2) and `m18` (P4.1), all still todo. `m2`'s note stands (P5.1 and P3.3 are done) |
| P3.1g `51354f163` guard rule `long_calls` | +87 / 175 (11) | PreToolUse, every Bash call | 17–33 µs a call (the hook takes 70–110 ms either way); refusal ~400 B when it fires; `BACKGROUND_FORM` 366 B in every orchestrator resume and `guide done` | #15, the owner's "Refuse again". Nothing else enforces it (the template only says it) | **kept, simplified (P3.9c)**: the line every resume prints is now 171 B (−195 B, ~49 tok, per orchestrator resume); the refusal is unchanged |
| P3.1h `d5b10a6a3` `land` reruns the check | +23 / 64 (4) | `land`, only when the trunk moved and the check is not `manual:` | one more run of the check (~4.5 s for a 1-file pytest; estimated, `land` writes) | #21: a check that is not a suite (a script, real data) can pass on the branch and fail merged. `suites_gate` runs the changed suites on the same tree just before, so when the check is a suite the run repeats it | **keep**. Skipping it would mean predicting which files the runner counts as suites; that guess costs more than the run it saves. Same open point as P3.1d |
| P3.2d `4de14a23f` LS1, CL66 (`sessions.py`, `kit.py address`, `post_gate.py`) | +293 / 344 (18) | resume on a takeover; each comment's routing; `address` once per orchestrator start | resume part ~1 ms; 755 B (~190 tok) only on a takeover | #10, #11: a takeover opens with the hand-over in full; two orchestrators each keep their address. It replaced the template's `board_cli update _orchestrator`; nothing overlaps | **keep** |
| P3.3b `797b30645` install draws the carte | +101 / 106 (5) | install, `--update`; resume and welcome read one saved line | 0.40–0.47 s at install; 61–66 B (~16 tok) per orchestrator resume | `m2`. `kit.py carte` prints the same on demand | **keep**: 16 tokens |
| P3.3d `c6d53e433` `carte flow` | +462 / 155 (11) | on demand; the `map_scan` change on every carte draw | 5.3 s, 13 KB of output per use; 191 B in every part prompt | #18, the owner's "Why isn't it in kit then?" | **kept, simplified (P3.9d)**: the part-prompt line is now 117 B (−74 B in every part's prompt) |
| P3.8 `07727ef77` `scripts/trials.py` | +569 / 257 (12) | on demand only | 0 B (one index row) | #17, the owner's "Restored" | **keep**: no cost until someone runs a trial |
| P0.7 `7bfb0de33` `board_token.py forget` | +23 / 95 (3) | on demand only | trivial | #26, the owner's choice: a command, no expiry | **keep** |
| `33eb9840c` redo's kind-family fallback | +31 / 28 (2) | inside `redo_raise`, only when every step that hit the cause is closed | a few post reads (ms, estimated) | #28: D6, kept by EM5. Without it the fallback opened a new step, against D6 | **keep** |
| red-test commits `1a33df39f`…`b73f6325c` | +74 / −16 code (27 of the lines are `# signal:` comments) | scattered (`kit.py` `_register`, queue parser, a scope refusal) | negligible | regressions, each named in `audit2-summary.md` | **keep**: fixes, not features |

## The restorations still todo (decided before anyone builds them)

All of them are bound by P3.9's rules: no new hook, `done` check or gate. Each runs in a place that already exists,
or on demand.

| Step | What it would cost | Decision |
|---|---|---|
| P0.5 plan test (silent drops) | a test on `docs/CLEANUP-PLAN.md`; nothing at runtime | **keep as planned**: it runs only when the plan changes (the scoped runner) |
| P0.6 every ledger check can fail (+ #28) | a test running each entry's `design_breaks`; nothing at runtime | **keep, simplified**: #28's scan of code comments, the index, goal lines and templates for sentences that contradict a merged rule is a list printed on demand (`ledger check`), never a refusal |
| P2.3b WIP bound | a timed save | **simplify**: inside an existing hook, time-gated (only when 5 minutes have passed and the tree is dirty), its own index and `refs/wip/`; no new hook. Measured on P2.3's recorded race before it lands |
| P2.4b LG1's loop kinds | per tool call, in `observe.py` | **keep as planned** (notices only, the owner's choice); its time per call is measured and recorded in the step, the way P3.1g's was |
| P4.0 fix kinds, found work | a record at the existing record step | **keep**: P4.1's "repeated fixes become checks" reads it |
| P4.1c R19 breach log | a transcript read at Stop, on `usage.py`'s existing read | **simplify**: port only the matching of breaches to rules, not `bl1`'s 604 lines whole; it writes a log and prints nothing into the session |
| P4.1d Waiting card, For-you highlight | page only (the CSS is still there) | **keep**: the owner asked for it back (BD8) |
| P3.3b's follow-ups | not named anywhere in the plan. Read here as `m2`'s remaining "Done when" items: its post still reads "held: built into P5.1 + P3.3", and with P3.9a that note stands | **nothing left to build**, unless the owner names one |
| P5.1b step 0 reads every source | large (routes, snapshot, three readers) | **simplify**: the routes live in `step0/sources.md`, the guide the AI follows; code only for the three readers and the manifest |
| P5.1c `map3` blind measurement | on demand | **keep**: no cost until it is run |

## For the owner (before Phase 4)

- **Answered (owner, 2026-12-09: "If they test the same thing, they should be cut"): cut in P3.9e.** Where the
  suites just ran every file of the check green, the check is not run again (`done` before `breaks`, `land` after
  the merge). The question was:
- **The step's check runs more than once (P3.1d, P3.1h).** At `done` it runs once green, after `suites_green` may
  already have run it as a suite, and once with `breaks` planted. At `land` it runs again after `suites_gate`. When
  the check is itself one of the suites, the green runs repeat work. Both are kept. Cutting the repeats needs a rule
  for when a check "is" a suite: run the check only when it names a file the suites did not run. Worth building, or
  is the repeat cheap enough?
- **`facts` will correct 3 posts** the next time it runs on a full clone: `cl86`, `fb1` and `m18` move from "held:
  built into PX" to "held: not built into PX: not done on the trunk (the plan: todo)". That is the plan rule applied;
  they read as "built into" again once their step is done.
