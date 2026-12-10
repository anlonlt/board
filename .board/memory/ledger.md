# Memory Ledger

Three-layer memory: silent scoped observations -> mechanical invariants (hooks) -> distilled principles.
Managed by `python3 -I .kit/kit.py ledger ...`.

## F1 (fix, active): A rule made for one platform applies to that platform only: every platform check is a row of PLATFORM_RULES
scope: project
enforced_by: test:tests/test_platform_matrix.py::TableContract
theme: platform leak
source: CL26
design: em5-the-nine-repeated-themes-each-get-a-chec
created_at: 2026-11-27T02:42:03Z

## D1 (decision, active): Every AI link reaches its post's drop box: an outside AI attaches files, never pastes them
scope: files:kit/board/board_server.py
enforced_by: code:kit/board/board_server.py#The post's drop box (b52f5b6, the owner's design)
quote: post-scoped artifact drop-box
source: commit b52f5b6 2026-11-22; commit 75a4f41 2026-11-26
because: one place per result: files land on their post, not in a chat (b52f5b6, wired to 'Link for AI' by 75a4f41)
rejected: files pasted into the text; a share link that reaches no drop box
created_at: 2026-11-27T02:42:43Z

## D2 (decision, active): The web's cards agent is installed in every repo, computer installs too
scope: files:install.py
enforced_by: code:install.py#ins.put(".claude/agents/kit-cards.md"
source: commit 38b1803 2026-11-26
because: Claude Code on the web opens any repo on GitHub and has no board server to build the cards (38b1803)
rejected: the agent only on web-only installs (106bba6 retired it, the web orchestrator then found it missing)
created_at: 2026-11-27T02:42:43Z

## D3 (decision, active): One board token per machine, kept across projects and checkouts
scope: files:kit/board/board_token.py
enforced_by: test:tests/test_board_token.py::TestBoardToken.test_new_project_reuses_machine_token
source: commit 88b4f3a 2026-11-26; CL11
because: every checkout reaches the running board with the same token; a device that saved an older one is handed the current one (88b4f3a, d9250d4)
rejected: a token per project
created_at: 2026-11-27T02:42:43Z

## D4 (decision, active): Git is the one source: the board, its mirror and the Artifact are copies that follow it
scope: project
enforced_by: test:tests/test_cl16_board_in_git.py::Board; test:tests/test_kit_copies_current.py::KitCopiesCurrent
theme: git is the one source
quote: No sprawl, no double copies: git is the one store
source: docs/KIT-GOALS.md (f189539 2026-11-24)
because: the owner's goal 5: no sprawl, no double copies
rejected: a board or an Artifact as its own record
created_at: 2026-11-27T02:42:43Z

## O1 (observation, active): A part never takes another step's unlanded work into its branch: each step's branch holds only its own commits and main, so it merges the moment it is reviewed
scope: project
enforced_by: test:tests/test_landing.py::Carried
theme: branch carries another step
because: owner 2026-11-27: CL59 carried CL16, CL61 merged origin/m12; both held back by the other part
created_at: 2026-11-27T08:58:54Z

## F24 (fix, active): A step is proved on the owner's intent, not its literal task: cases before code, each proved by a named test that can fail, one on real data
scope: project
enforced_by: test:tests/test_stage_gate.py::Audit; test:tests/test_done_checks.py::F24AuditRequired; test:tests/test_p31d_check_can_fail.py::CheckCanFail
theme: literal task not intent
source: CL76
design: em5-the-nine-repeated-themes-each-get-a-chec
design_check: test:tests/test_p31d_check_can_fail.py::CheckCanFail
design_breaks: sed -i 's/= (\[\], \[\]) if sg else check_can_fail(/= ([], []) if True else check_can_fail(/' kit/kitcore/_done.py .kit/kitcore/_done.py
design_proved: P3.1d/P3.1e, 6 of 7 cases fail under it (2026-12-08)
created_at: 2026-11-27T09:15:14Z

## F27 (fix, active): The orchestrator's repeated errors are refusals, not memory lines (M16): a guessed post id, a running step not named in after, a real run overwritten, a promised step never written, a session without source_url, another orchestrator's question, a review finding not acted on
scope: project
enforced_by: test:tests/test_m16_orchestrator_errors.py
theme: orchestrator error
source: R9
design: em5-the-nine-repeated-themes-each-get-a-chec
created_at: 2026-11-27T09:15:15Z

## F33 (fix, active): A review's redirect or a start-now step is acted on before the orchestrator ends its turn
scope: project
enforced_by: test:tests/test_cl62_start_now_stop.py::StartNowGate; test:tests/test_m16_orchestrator_errors.py::I11ReviewsActed
theme: redirect not acted
source: CL74
created_at: 2026-11-27T09:15:16Z

## F35 (fix, active): 35 of 43 reviews said continue after rerunning what done proves; 25 logged reviews cost $82.96, 12 found something new
scope: project
enforced_by: test:tests/test_m14_review_outcomes.py::ReviewOutcomes
theme: reviews-repeat-done
source: CL75
created_at: 2026-11-27T09:15:17Z

## F36 (fix, active): Every Done, review start, verdict and redirect relayed through the orchestrator; delays whenever it was busy or refused create_session
scope: project
enforced_by: review
theme: relay-overhead
source: CL74
created_at: 2026-11-27T09:15:17Z

## F38 (fix, active): Launch prompt points to docs/prompts/<post>.md and to resume, which prints the same task; plus false alarms about the part's own session and branch
scope: project
enforced_by: test:tests/test_cl77_task_once.py
theme: part-reads-twice
source: CL77
created_at: 2026-11-27T09:15:17Z

## F40 (fix, active): A refusal of land or done counts as one fix of its kind by itself, and a repeat is counted, never dropped
scope: project
enforced_by: test:tests/test_done_checks.py::F40RefusalsCounted
theme: repeat counter manual
source: CL78
created_at: 2026-11-27T09:15:18Z

## F47 (fix, active): Merging a trunk that moved never loops: a conflict only in an append file (ledger, map) is merged by the kit, a real conflict names its file
scope: project
enforced_by: test:tests/test_cl92_append_merge.py::Merge; test:tests/test_cl83_conflict_named.py::ConflictNamed; test:tests/test_cl71_no_merge_friction.py
theme: conflict with the trunk
source: cl79-the-stop-check-counts-only-this-session
design: em5-the-nine-repeated-themes-each-get-a-chec
created_at: 2026-11-29T22:52:48Z

## D5 (decision, active): A test from a step that did not fully fix its problem (review redirect) is deleted at once; no test run takes 20 minutes: a scoped run that would, alone on this computer, is a bug, and its slowest suites are deleted or replaced until it fits (any single suite over 10 min goes at once); the web is for when this computer is busy, never for a run that is too long; the full fix brings a short test that keeps the scoped suite reasonable
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::D5ShortTests
theme: tests stay short
quote: anything test that is based on a part that didn't fully fix anything (as per the implicit goal part) or takes too long should always be deleted immediately and wait until a full part that fixes everything creates a new test that doesn't extend the full test suite and keeps a scoped suite reasonable
because: 2026-11-29: parts waited 20 min to an hour on suites (CL79 2 h 38 min on tests), CL73's superseded 300-write suite among them; and a full fix is tested by tests of the whole fix, so a partial fix's tests become useless and may test behaviour the full fix changes anyway (owner, 2026-11-29)
created_at: 2026-11-30T00:09:35Z

## F49 (fix, active): seen_record read ArtifactData replies as text; the tool now returns objects, so no version was recorded and every sync batch went unpinned; a post id containing 'refused' marked a committed batch refused
scope: project
enforced_by: test:tests/test_cl90_structured_versions.py::Replies
theme: artifact reply parsing
source: orch-web-2026-11-30
created_at: 2026-11-30T00:53:43Z

## O12 (observation, active): kit.py done run from the orchestrator's checkout (detached main) says a part's committed test file does not exist: it reads the working tree, not the part's branch (CL77, 2026-11-30)
scope: project
enforced_by: test:tests/test_done_checks.py::O12SuitesOnTheStepsBranch
theme: done checks the wrong tree
created_at: 2026-11-30T01:17:30Z

## R6 (rule, active): Everything is pushed, always, without asking; a session never asks the owner whether to push
scope: project
enforced_by: test:tests/test_asks_push_cases.py; test:tests/test_em2_ledger_checks.py::I3AsksPush
theme: always push, never ask
quote: Why the fuck does everyone keep asking me if they should push, when it's fucking obvious everything should always be pushed
source: chat 2026-11-30
created_at: 2026-11-30T02:44:12Z

## R7 (rule, active): A session redoing work because of another's fault is a failure and is logged
scope: project
enforced_by: test:tests/test_cl89_redo.py::I1
theme: redo is logged as a failure
quote: Isn't that literally a fucking failure if a sessions needs to redo stuff and waste tokens because of some stupid shit
source: chat 2026-11-30
created_at: 2026-11-30T02:44:12Z

## F51 (fix, active): A part's post is never a stale board copy: done writes it as a plain overwrite and prints the write (NL1), no 'not on the board yet' refusal, no resend loop
scope: project
enforced_by: test:tests/test_nl1_no_loops.py::Posts; test:tests/test_cl91_no_sync_layer.py::NoSyncLayer
theme: stale board copy
source: cl87-cl77-on-the-real-thing-harmonize-s-hooks
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-11-30T03:01:09Z

## F60 (fix, active): A part ignored the say-it-once hook (its next and last message a single ·) and sent a 2,293-character closing summary on a turn the owner did not type; the Stop hook only caught it after it was sent
scope: project
enforced_by: test:tests/test_cl60_last_message.py::Resume
theme: say it once
source: m13-every-hook-reads-the-orchestrator-role-o
created_at: 2026-11-30T03:43:49Z

## R8 (rule, active): Never hide an error: what failed is said, with why, never a quiet success
scope: project
enforced_by: test:tests/test_m15_startup_errors.py::StartupErrors
theme: never hide an error
quote: never hide an error
source: the M10 task: said several times by 2026-11-26 (the orchestrator's count, chat); enforced by M15
because: the commands a session starts from (resume, launch, done, land, artifact sync, end_session) stop and name what failed: no git, no board, a refused read
design: m15-an-error-a-session-starts-from-is-said-a
replaces: R3
created_at: 2026-11-30T03:31:55Z

## O18 (observation, active): Waste is said by the hook, in one line, once a turn: a board call past 6, a suite or a document read the third time, with the cheaper rule
scope: project
enforced_by: hook:observe.py; test:tests/test_m16_orchestrator_errors.py::I10Waste
theme: token waste
source: session 555ffb9f-cf85-5c5a-befc-744d647f644d
created_at: 2026-11-30T03:54:01Z

## D6 (decision, active): A problem found in a step's work, a kit bug included, is fixed at once, never only logged and never planned as a new step: by the live session with the most information on it (the step's own, or the one that found it); if none is live, a fresh session on the step that owns it; never a dead conversation messaged, never two sessions paid for one fix
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::D6NoNewStep; code:kit/kitcore/resume_delta.py#def design_gate(; test:tests/test_m10_fix_kinds.py::FixKinds; test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_relaunched_part_continues_from_the_checkpoint; test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_running_part_is_not_relaunched
theme: fix goes to the part that knows
topic: who fixes a problem found in a step's work
quote: A problem doesn't add a new part, you get the part with the most info to fix it ? Why the fuck am I repeating myself????
  | why are you logging a kit bug without automatically fixing it ? Wasn't this already a logged orchestrator mistake, only passively logging stuff ?
  | Why are you doing it though ? Haven't we said it's the part with the most information on the subject that does it ?
  | You dumb bitch. What the fuck are dead conversations being revived for ????
  | Fucking hell, did you not think about the fucking tokens ????? Either current sessions with the most information for the fix or a new session, but never a dead session
source: the owner: chat 2026-11-30 (R5), 2026-12-01 (D6), 2026-12-02 (R11, R12, R13); merged by EM5
because: EM5: five live rules on one topic (R5, D6, R11, R12, R13: R12 reversed D6/R11, R13 patched R12) made one; one topic, one rule
replaces: R13
created_at: 2026-12-01T22:38:33Z
rewritten_at: 2026-12-04T07:56:35Z

## F72 (fix, active): 94 of 99 ledger entries say enforced_by: review: almost no fix names the code it patched or the test that guards it, so neither the map nor a session can see where a past leak was (MAP2 placed them from the steps' commits)
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::I8Goal
theme: silent error
source: the ledger (found by MAP2, 2026-12-01)
design: map5-the-map-s-plumbing-board-s-routes-connec
created_at: 2026-12-01T21:20:03Z

## R14 (rule, active): Design for NL1: a part's write of its own post is a plain overwrite (no if_version, no 'differs from the Artifact' refusal); its branch is pushed as is; landing adds its commits onto main once. The loops came from the kit's own pins and re-checks, not from git.
scope: project
enforced_by: test:tests/test_nl1_no_loops.py::Posts; test:tests/test_nl1_no_loops.py::Trunk
theme: a part overwrites its own post and branch; landing only adds its commits: no version pins, no re-check, no merge loop
quote: No, who cares is something changed ???? It force pushes its part, always, like wtf ?????? When you do a merge on GitHub, a part of code is added, that's it, so why the fuck are the constant merge loops ?????
source: chat 2026-12-02
created_at: 2026-12-02T02:50:37Z

## R15 (rule, active): All merge loops must be killed: done, post and sync must never go round (done -> artifact post -> done)
scope: project
enforced_by: test:tests/test_nl1_no_loops.py::Trunk; test:tests/test_nl1_no_loops.py::LedgerLoop
theme: no merge loops
quote: All merge loops must be killed killledd killleeddddd
source: MAP2 (2026-12-02), the owner
created_at: 2026-12-02T02:47:48Z

## O86 (observation, active): The owner corrected the part (EM5, 3 times in 4 minutes): it wrote no `found:` lines, rushed into code without reading what already existed, and left the map module untouched; now enforced by Stage 1 audit (`stage_gate.py` / `kit.py audit`) and the generated module index (`kit.py carte` / `kitcore/blueprint.py`, P3.3)
scope: project
enforced_by: test:tests/test_intent_first.py::Templates; test:tests/test_stage_gate.py::Audit; test:tests/test_step0_scan_imports.py
theme: part-error
quote: Why did you skip the intent found part ? / Why did you rush ? What would make you not rush ? And what about the code ? Is there a part of the prompt that asks to evaluate what already exists ? / So why did you skip the map too ? What percentage of the resume prompt did you actually follow ?
source: session 2dd17e2c-294c-5950-b14c-ae85c5cd8c13 (part), merged by EM5
replaces: O88
created_at: 2026-12-04T07:58:29Z
rewritten_at: 2026-12-04T12:09:51Z

## F99 (fix, active): the trunk moved since you started and your check fails merged with it (exit 1): /how-to/capture-warnings.html =========================== short test summary info ============================ FAILED te
scope: project
enforced_by: test:tests/test_cl38_add_repo.py::Branches.test_done_refuses_until_the_trunk_is_merged
theme: branch behind the trunk
source: red-lr1-lean-red-on-main-tests-test-lr1-lean-resume-p
created_at: 2026-12-04T11:26:42Z

## R16 (rule, active): Orchestrator 5 wrote LG1's loop decision with a raw ArtifactData update instead of kit.py loop --decide (which needed one read first), and messaged the part to let the path through instead of making it a step
scope: project
enforced_by: code:kit/hooks/guard_rules.py#def hand_loop(; test:tests/test_red_em2_ledger_checks_3.py::I1HandLoop
theme: a broken guard is fixed, never worked around
quote: So why are you skipping over the broken loop guard instead of fixing it ? Isn't it supposed to be a rule ? Why are you not listening to rules ?
source: chat 2026-12-04
design: cu1-one-pass-main-green-again-the-five-live
design_at: 2026-12-04T18:08:30Z
design_check: test:tests/test_red_em2_ledger_checks_3.py::I1HandLoop
design_breaks: sed -i 's/return hand_completion(ti, root) or hand_loop(ti, root)/return hand_completion(ti, root)/' kit/hooks/guard_rules.py .kit/hooks/guard_rules.py
design_proved: 4ea30526e31c origin/cu1
created_at: 2026-12-04T12:06:55Z

## R17 (rule, active): Orchestrator 5 asked the owner to choose (relaunch CL89, narrow a guard) while in auto mode
scope: project
enforced_by: code:kit/hooks/guard_rules.py#def asks_choice(; test:tests/test_red_em2_ledger_checks_3.py::I2ChatChoice
theme: the orchestrator never asks the owner what it can decide: it acts and reports
quote: Why the fuck are you asking be the question??? Are you not on fucking auto mode ????
source: chat 2026-12-04
design: cu1-one-pass-main-green-again-the-five-live
design_at: 2026-12-04T18:09:06Z
design_check: test:tests/test_red_em2_ledger_checks_3.py::I2ChatChoice
design_breaks: sed -i 's/ if full_auto(data) and asks_choice(t):/ if False:/' kit/hooks/guard_rules.py .kit/hooks/guard_rules.py
design_proved: 5a9393406868 origin/cu1
created_at: 2026-12-04T12:15:30Z

## R18 (rule, active): resume's 20 KB bar was picked by LR1, not measured; resume needed trimming twice in one day
scope: project
enforced_by: code:kit/kitcore/form.py#TOOL_OUTPUT_FITS_CHARS = 30000; test:tests/test_cu1_one_pass.py::R18Measured
theme: a limit is measured, never guessed; what keeps needing repair is a bug
quote: Then measure what size actually fits, don't guess. And sometimes that constantly needs a repair is a bug
source: chat 2026-12-04
design: cu1-one-pass-main-green-again-the-five-live
design_at: 2026-12-04T18:09:08Z
design_check: test:tests/test_cu1_one_pass.py::R18Measured
design_breaks: sed -i 's/^TOOL_OUTPUT_FITS_CHARS = 30000/TOOL_OUTPUT_FITS_CHARS = 50000/' kit/kitcore/form.py .kit/kitcore/form.py
design_proved: 5a9393406868 origin/cu1
created_at: 2026-12-04T12:35:39Z

## D7 (decision, active): No full test suite, ever: scripts/run_all_tests.py refuses --all, a bare --fresh, any run without --keep-going and an unnamed run that would start every suite, and prints the command to use; every suite runs past any failure; a session that types a full run anyway is in breach (the WASTE hook says it at once)
scope: project
enforced_by: test:tests/test_ts1_no_full_suite.py
theme: full-suite
quote: running a full test suite is punishable by death. The suite command doesn't work if keep going is not added to it. Ever.
source: ts1-no-full-suite-ever-run-all-tests-refuses
because: 2026-12-05, the owner in chat; a fresh container then picked all 168 of 168 suites for any unnamed run (measured by TS1), so the rule is a refusal in the runner, not a text
replaces: O91
created_at: 2026-12-05T06:04:49Z

## R20 (rule, active): Before saying something is absent (never, nothing, no step), search everywhere with kit.py find and name the places searched; otherwise say not found in those places. For every session and every subagent report passed on.
scope: project
enforced_by: test:tests/test_p41b_find_chats.py::AbsenceFlagged; code:kit/kitcore/review.py#def absence_claims(
theme: absence unsearched
source: docs/CLEANUP-PLAN.md P4.1b (owner, 2026-12-08)
created_at: 2026-12-09T07:18:22Z

## R21 (rule, active): Every breach an agent makes is logged from its own transcript, as its own fault, with the rule it breaks; nothing stops the session or prints into it (a stop must never need the owner)
scope: project
enforced_by: test:tests/test_p41c_breaches.py::Breaches; code:scripts/usage.py#def breaches(
theme: every breach is logged
source: chat 2026-12-05 (orchestrator 8's chat, then BL1's); origin/bl1 R19 (his words there); ported by docs/CLEANUP-PLAN.md P4.1c
created_at: 2026-12-09T07:42:03Z

## R22 (rule, active): Before a commit, only the runner's own selection; the full --since gate runs once, at land, never per commit
scope: project
enforced_by: code:AGENTS.md#Never the `--since` gate per commit
theme: tests
quote: definitely change the rule about full suites before commit so that a literal application never wastes test reruns for small changes
source: owner, 2026-12-10, chat (T2 session)
created_at: 2026-12-10T07:57:50Z
