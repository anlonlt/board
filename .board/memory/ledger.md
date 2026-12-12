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
trigger: cmd:kit.py done; cmd:kit.py audit
source: CL76
design: em5-the-nine-repeated-themes-each-get-a-chec
design_check: test:tests/test_p31d_check_can_fail.py::CheckCanFail
design_breaks: sed -i 's/= (\[\], \[\]) if sg else check_can_fail(/= ([], []) if True else check_can_fail(/' kit/kitcore/_done.py .kit/kitcore/_done.py
design_proved: P3.1d/P3.1e, 6 of 7 cases fail under it (2026-12-08); K1 (P0.6), 2026-12-10: proved again, its tests no longer skip themselves inside a breaks copy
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
enforced_by: test:tests/test_em2_ledger_checks.py::D5ShortTests; test:tests/test_cl85_red_on_main.py::Land.test_I6_a_redirected_step_lands_no_new_suite
theme: tests stay short
trigger: cmd:run_all_tests.py
quote: anything test that is based on a part that didn't fully fix anything (as per the implicit goal part) or takes too long should always be deleted immediately and wait until a full part that fixes everything creates a new test that doesn't extend the full test suite and keeps a scoped suite reasonable
because: 2026-11-29: parts waited 20 min to an hour on suites (CL79 2 h 38 min on tests), CL73's superseded 300-write suite among them; and a full fix is tested by tests of the whole fix, so a partial fix's tests become useless and may test behaviour the full fix changes anyway (owner, 2026-11-29)
design: k1-checks-that-check
design_check: test:tests/test_cl85_red_on_main.py::Land.test_I6_a_redirected_step_lands_no_new_suite
design_breaks: sed -i 's/ if added and str(s.get("review") or "").lower() == "redirect"/ if False and added and str(s.get("review") or "").lower() == "redirect"/' kit/kitcore/landing.py .kit/kitcore/landing.py
design_proved: K1 (P0.6), 2026-12-10: its first clause is `land`'s refusal of a redirected step that adds a suite (landing.suites_gate); audit 2 #13 had found only the 10-minute cap tested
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
trigger: cmd:git push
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
enforced_by: test:tests/test_k1_checks_that_check.py::SayItOnceLogged
theme: say it once
source: m13-every-hook-reads-the-orchestrator-role-o
design: k1-checks-that-check
design_check: test:tests/test_k1_checks_that_check.py::SayItOnceLogged
design_breaks: sed -i 's/ return out + _closing_breaches(events)/ return out/' scripts/usage.py .kit/usage.py
design_proved: K1 (P0.6), 2026-12-10: re-pointed from test_cl60_last_message::Resume, which passed whatever the closing message was; the summary is now a breach logged from the transcript (R21)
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
trigger: cmd:kit.py done
quote: All merge loops must be killed killledd killleeddddd
source: MAP2 (2026-12-02), the owner
created_at: 2026-12-02T02:47:48Z

## O86 (observation, active): The owner corrected the part (EM5, 3 times in 4 minutes): it wrote no `found:` lines, rushed into code without reading what already existed, and left the map module untouched; now enforced by Stage 1 audit (`stage_gate.py` / `kit.py audit`) and the generated module index (`kit.py carte` / `kitcore/blueprint.py`, P3.3); K2 (2026-12-10, part session 1aad2ba9): said nothing was planned without `kit.py find` (R20), sat idle 12 min, added fixes before `done` (D9), started `done` on the known 149-suite selection (D5/D10), O92-O95
scope: project
enforced_by: test:tests/test_intent_first.py::Templates; test:tests/test_k2_saves_loops_errors.py::CorrectionSeen; test:tests/test_stage_gate.py::Audit; test:tests/test_step0_scan_imports.py
theme: part-error
quote: Why did you skip the intent found part ? / Why did you rush ? What would make you not rush ? And what about the code ? Is there a part of the prompt that asks to evaluate what already exists ? / So why did you skip the map too ? What percentage of the resume prompt did you actually follow ? / So absolutely nothing has been done or is planned to address your hook that is still popping up ? why didn't your find command work properly ? / So you just decided to sit there and do nothing for how long ? So another failure / Also, did you follow the rule that says to push whatever makes others wait first, then everything else after So another failure / Um, so you're not respecting the know problem rule
source: session 2dd17e2c-294c-5950-b14c-ae85c5cd8c13 (part), merged by EM5
replaces: O88, O92, O93, O94, O95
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
trigger: tool:AskUserQuestion; cmd:kit.py ask
quote: Why the fuck are you asking be the question??? Are you not on fucking auto mode ????
source: chat 2026-12-04
design: cu1-one-pass-main-green-again-the-five-live
design_at: 2026-12-04T18:09:06Z
design_check: test:tests/test_red_em2_ledger_checks_3.py::I2ChatChoice
design_breaks: sed -i 's/ if full_auto(data) and asks_choice(t, data):/ if False:/' kit/hooks/guard_rules.py .kit/hooks/guard_rules.py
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
trigger: cmd:run_all_tests.py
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

## P1 (principle, active): Mobile first, nothing leaves the screen: design for the phone, then widen; every header, title, button row and table fits the width (wraps, ellipsis, or scrolls inside its own box); every hover has a touch equivalent; screenshots at 390 and 1280 px, light and dark
scope: project
enforced_by: test:kit/board/test_page_layout.js
theme: mobile first
quote: everything should fit in one row on mobile header instead of having to scroll
source: docs/DESIGN-PRINCIPLES.md § 1
created_at: 2026-12-10T09:30:35Z

## P2 (principle, active): Zero chrome, a gesture before a button: pinch to zoom the content, edge swipes for side panes, shift-click opens a window, long-press selects, swipe in Focus; such an action gets no button
scope: project
enforced_by: code:kit/board/board.template.html#touchstart; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P2_a_gesture_never_gets_a_button
theme: zero chrome
quote: there shoudn't be a button to pop out a post - we already have the shift click
source: docs/DESIGN-PRINCIPLES.md § 2
created_at: 2026-12-10T09:30:35Z

## P3 (principle, active): Icon first, zero emoji: a control is a monochrome inline SVG (currentColor, stroke 2) with aria-label and title; never the word beside it, never an emoji or dingbat in anything drawn (stored protocol text that is never drawn may keep its emoji)
scope: project
enforced_by: test:tests/test_no_emoji.py
theme: icon first
quote: and what is up with all the emojis
source: docs/DESIGN-PRINCIPLES.md § 3
created_at: 2026-12-10T09:30:35Z

## P4 (principle, active): Progressive disclosure with fade: show what matters now, the rest one gesture away; unused chrome fades to semi-transparent icon outlines; planned items are gray and semi-transparent; long text ends with '... see more', never a fade
scope: project
enforced_by: code:kit/board/board.template.html#see more; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P4_long_text_ends_with_see_more
theme: progressive disclosure
quote: the header literally fades out, and the buttons become transparent
source: docs/DESIGN-PRINCIPLES.md § 4
created_at: 2026-12-10T09:30:35Z

## P5 (principle, active): Pointer-aware drawers, each with its touch gesture: side panes open when the pointer reaches their edge (left: documents, right: outline), on the phone by an edge swipe with its handle; they never shrink the canvas and never open by themselves
scope: project
enforced_by: test:kit/board/test_page_phone_bars.js
theme: pointer-aware drawers
quote: no sidebar should automatically open until i to the usual mouse or phone gestures
source: docs/DESIGN-PRINCIPLES.md § 5
created_at: 2026-12-10T09:30:35Z

## P6 (principle, active): Scroll containment: scrolling inside a window, drawer, pane or modal never scrolls the board behind it
scope: project
enforced_by: code:kit/board/board.template.html#overscroll-behavior: contain; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P6_every_scrolling_window_drawer_pane_or_sheet_contains_its_scroll
theme: scroll containment
quote: scrolling when the mouse is on the document browser should never scroll the board open in the background
source: docs/DESIGN-PRINCIPLES.md § 6
created_at: 2026-12-10T09:30:35Z

## P7 (principle, active): OS-style windows: floating views move by their header, come to front on click, resize from 8 edges and corners with the usual cursors and no buttons; snap only when a header is dragged to a screen edge; windows stay open across views; on the phone a window is a full sheet
scope: project
enforced_by: code:kit/board/shim.js#nwse-resize; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P7_windows_resize_from_eight_edges_and_corners
theme: os windows
quote: basically like any window on computer
source: docs/DESIGN-PRINCIPLES.md § 7
created_at: 2026-12-10T09:30:35Z

## P8 (principle, active): The interface learns him, per device: window sizes and places, text size, viewer sizes, which ## sections he opens or folds (two same-way toggles of a heading apply everywhere); a reload shows exactly the same screen
scope: project
enforced_by: test:tests/test_sections.py
theme: interface learns
quote: on a forced refresh during update, the screen actually stays exactly the same
source: docs/DESIGN-PRINCIPLES.md § 8
created_at: 2026-12-10T09:30:35Z

## P9 (principle, active): Two layers in every post and comment: first what he must know or do (a line or short paragraph, and what he decides on); then, under folding ## sections, the agents' full audit (checked, not checked, commits, files)
scope: project
enforced_by: refusal:kit/kitcore/form.py#he reads this first
theme: two layers
quote: the author can always surface the information it things the user should know, the important stuff, and the rest can be revealed
source: docs/DESIGN-PRINCIPLES.md § 9
created_at: 2026-12-10T09:30:35Z

## P10 (principle, active): What it costs him and the agents: a Like costs what 'yes' costs; say it once, on the board (chat and messages only point to it); do it, don't ask (the board shows him only what only he can decide)
scope: project
enforced_by: refusal:kit/hooks/guard_rules.py#Say it once
theme: cost to him
quote: likes should be the equivalent token cost of me saying yes in chat
source: docs/DESIGN-PRINCIPLES.md § 10
created_at: 2026-12-10T09:30:35Z

## P11 (principle, active): Editorial Markdown typography: real h1-h4 with anchors, a 72ch measure, 1.65 line-height, real lists and task checkboxes, fenced code, styled blockquotes, tables whose columns fit their content and scroll sideways on the phone
scope: project
enforced_by: code:kit/board/board.template.html#72ch; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P11_the_reading_measure_and_leading
theme: editorial markdown
quote: why does our markdown viewer look so ugly
source: docs/DESIGN-PRINCIPLES.md § 11
created_at: 2026-12-10T09:30:35Z

## P12 (principle, active): One 5-state color language in Lanes, Where we are, trains and the task list: you (orange, steady), running (blue, blinking), default (purple, fading), done (green), later/blocked (gray, semi-transparent)
scope: project
enforced_by: code:kit/board/board.template.html#--question; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P12_five_states_five_hues_in_both_themes
theme: five states
quote: the labels you stays stuck, runs blinks, default fades on and off
source: docs/DESIGN-PRINCIPLES.md § 12
created_at: 2026-12-10T09:30:35Z

## P13 (principle, active): Zero dependencies, live updates: stdlib Python and vanilla HTML/CSS/JS only (a test that needs Playwright says SKIP, never pass); server and page changes reach the open page by themselves, keeping its state
scope: project
enforced_by: code:kit/board/shim.js#window.location.reload; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_P13_stdlib_and_vanilla_only
theme: zero dependencies
quote: they should only have to use it once, and everything stays up
source: docs/DESIGN-PRINCIPLES.md § 13
created_at: 2026-12-10T09:30:35Z

## R23 (rule, active): Never overwrite a non-empty _dashboard with empty or placeholder rows (kit_cards refuses unless --force)
scope: project
enforced_by: refusal:kit/board/kit_cards.py#pass --force to override
theme: cards
trigger: cmd:kit_cards.py
source: AGENTS.md 2
created_at: 2026-12-10T09:30:35Z

## R24 (rule, active): Where code goes: scripts/kit.py is a thin shell; commands are parsed in kitcore/cli.py, dispatched in cli_main.py, live in kit/kitcore/; the five hooks are kit/hooks/*.py wired only through kit/hook.py's TABLE; one-off audits go to scripts/archive/; run `kit.py commands <word>` before writing one (reuse, never rebuild); after a change under kit/, `install.py . --update` keeps .kit/ equal to it
scope: project
enforced_by: test:tests/test_kit_copies_current.py
theme: code layout
source: AGENTS.md 3 (P4.4)
created_at: 2026-12-10T09:30:35Z

## R25 (rule, active): The boundary lints: B1 no git subprocess outside kitcore/common.py and the allowlist; B2 no platform sniffing or comparison with a platform's name outside kitcore/platform.py (ask for a capability); B3 no status read outside state.py and board_store.py; B4 no board I/O tokens outside board_store.py and the allowlist; B5 no literal collection in an ArtifactData example
scope: project
enforced_by: test:tests/test_boundaries.py; test:tests/test_p34d_followups.py
theme: boundaries
source: AGENTS.md 4
created_at: 2026-12-10T09:30:35Z

## R26 (rule, active): One baton: only one open change may touch scripts/kit.py, kit/kitcore/, kit/hook.py, kit/hooks/ or install.py at a time (the plan's status table says who holds it); a change marked parallel-safe may run beside it
scope: project
enforced_by: code:docs/CLEANUP-PLAN.md#| Baton? |; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_R26_one_baton_at_a_time
theme: one baton
source: docs/CLEANUP-PLAN.md § 0.1 rule 1
created_at: 2026-12-10T09:30:35Z

## R27 (rule, active): Move changes change no behaviour: a `move:` change only relocates code (bodies byte-identical but imports and module prefixes); behaviour goes in a separate `change:`; a move that needs a behaviour change is split
scope: project
enforced_by: code:docs/CLEANUP-PLAN.md#### 0.2 The PR description template; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_R27_a_move_adds_what_it_deletes
theme: move only
source: docs/CLEANUP-PLAN.md § 0.1 rule 2
created_at: 2026-12-10T09:30:35Z

## R28 (rule, active): Delete before you add: a change that adds a hook, guard or check deletes what it replaces in the same change; the count of hooks, done checks and status functions never goes up between two changes; a test is deleted only in the change that deletes the mechanism it guards, and the change names that pairing
scope: project
enforced_by: code:scripts/cleanup_metrics.py#status_functions
theme: delete before add
trigger: cmd:git rm
source: docs/CLEANUP-PLAN.md § 0.1 rule 3
created_at: 2026-12-10T09:30:35Z

## R29 (rule, active): Branches: cleanup/<id>-<slug> cut from the latest origin/main; merge origin/main into it before verification; never force-push, never rebase a shared branch
scope: project
enforced_by: refusal:kit/hooks/guard_rules.py#a force push
theme: branches
trigger: cmd:git merge; cmd:git checkout
source: docs/CLEANUP-PLAN.md § 0.1 rule 5
created_at: 2026-12-10T09:30:35Z

## R30 (rule, active): The trunk moves only through `kit.py land` (a post's step, or `land --branch` for work with no post): it reruns the runner's selection on the merged tree; a runtime-dependent change lands and owes a check on the other runtimes, named in the merge commit, never a block (the owner, 2026-12-10: rule 6 measures cross-platform behaviour; a verdict's link, when there is one, goes in with `--verified-by`); a pull request is only a mirror; the guard refuses an agent's push or PR merge to the trunk; while Antigravity is not available, the verifier is an independent Claude Code web session started from the branch, and what only agy can test stays open, marked 'on agy when available'
scope: project
enforced_by: test:tests/test_l1_land_only.py
theme: land only
trigger: cmd:kit.py land; cmd:git merge
source: docs/CLEANUP-PLAN.md § 0.1 rule 6 (the owner, 2026-12-09, 2026-12-10)
created_at: 2026-12-10T09:30:35Z

## R31 (rule, active): A new bug fix becomes an item of an open job (same train, or the live session that owns the area), never a job of its own
scope: project
enforced_by: test:tests/test_plan_to_board.py
theme: plan on the board
quote: You couldn't add any job to it ? Instead of having a whole job for a single bug fix ?
source: owner in orchestrator chat 2026-12-10
created_at: 2026-12-10T09:30:35Z
rewritten_at: 2026-12-10T23:26:14Z
said: 2

## R32 (rule, active): Docstrings, commit and PR text are plain English and short; no new prose rules in tests
scope: project
enforced_by: code:docs/CLEANUP-PLAN.md#### 5.3 Meta-tests to remove; test:tests/test_s1j_what_sessions_know.py::CA8Rules.test_I6_R32_docstrings_stay_short
theme: plain short
source: docs/CLEANUP-PLAN.md § 0.1 rule 8
created_at: 2026-12-10T09:30:35Z

## R33 (rule, active): No rule is lost by a deletion: before deleting or rewriting a test, hook or code anchor, run `kit.py ledger check`; every live entry whose enforced_by names it is re-pointed in the same change; an entry is retired only with the owner's agreement
scope: project
enforced_by: test:tests/test_rules_kept.py
theme: rules kept
trigger: cmd:git rm
source: docs/CLEANUP-PLAN.md § 0.1 rule 9
created_at: 2026-12-10T09:30:35Z

## D8 (decision, active): Prebake, never refuse for a retry: what a hook or command can do by default it does (a long run is backgrounded, a required flag is the default, every test run writes its live log and prints its path first); a refusal that only costs a new turn is a bug
scope: project
enforced_by: test:tests/test_lq1_lands_queue.py
theme: prebake
quote: Anything that can be prebaked into a command without costing a tool use refusal or forgetting a -- command specifier should be done
source: docs/CLEANUP-PLAN.md BG2 (the owner, 2026-12-10); folded by LQ1
because: CA8 folded only § 0.1 into the ledger; BG2's rule stayed a plan row and LQ1 proposed a refusal against it
created_at: 2026-12-10T12:15:26Z

## D9 (decision, active): Land first: work others wait on lands at once, before any other fix, so every session waiting on it can go on; among waiting lands, the one that unblocks or speeds up the rest goes first (a fix for a suite red on main, or a change to the landing and test-selection path: landing_steps ranks them, ties keep the post order; a land already running finishes); what is found after is fixed in its own land
scope: project
enforced_by: code:kit/kitcore/landing.py#def land_branch; test:tests/test_landing_order.py
theme: land first
trigger: cmd:kit.py land
quote: Aren't you supposed to land it immediately, then do anything else after, so that all the other sessions can actually do stuff
  | So shouldn't the fix land first so that the others don't waste time ?
  | could the queue reorder automatically or does it take an AI intelligence to know what unblocks or speeds up the rest? And isn't this just an extension of the land first rule when other sessions wait on you.
source: the owner in LQ1's chat, 2026-12-10; in chat, 2026-12-11 (D23, then the merge into D9)
because: LQ1 kept every session waiting while it fixed the guard, the live log and the ledger before landing; on 2026-12-11 the owner called D23 (a fix that makes lands cheaper lands first) a case of this rule, and asked that the order be the kit's, not a session's judgement
replaces: D23
created_at: 2026-12-10T12:56:57Z
rewritten_at: 2026-12-11T21:48:58Z
said: 2

## D10 (decision, active): A known problem is not run just because a rule says run: when a step's selection is known broken (the 98-suite fresh-tree gate), run what the change touches, name it in the commit, and fix the broken step
scope: project
enforced_by: code:scripts/run_all_tests.py#def why_since
theme: no known-broken run
trigger: cmd:run_all_tests.py; cmd:kit.py land
quote: If we know there is a problem, we shouldn't be running the problem just because
source: the owner in LQ1's chat, 2026-12-10
because: LQ1's done and land each started 98 suites picked by name only in a tree with no record
created_at: 2026-12-10T12:57:04Z

## D12 (decision, active): A part runs its step to done without stopping: a turn ends only at done, a question post (kit.py ask), or the owner typing; never between pieces to report
scope: project
enforced_by: code:scripts/usage.py#def _turn_breaches; test:tests/test_lq1_lands_queue.py::FailuresLogged
theme: autonomy, parts never stop mid-step
quote: Why did you stop ? You're supposed to be running automatically !
source: the owner in chat, 2026-12-10
created_at: 2026-12-10T15:10:13Z

## R34 (rule, active): A task an agent expects to do again becomes one script with one entry point (a kit command when it is the kit's) before its third time; a kit command that exists is used, never redone by hand
scope: project
enforced_by: test:tests/test_k2_saves_loops_errors.py::HandRepeats; code:scripts/usage.py#def repeats(
theme: work done by hand again
quote: another thing that would help with context would be for AI to have the reflex to automatically script anything that it might deem useful, anything that that AI thinks is probable it would be reused ... Seems like ai would've never had that token efficiency planning unless I explicitly asked
source: Claude Code chat 2026-11-26 17:52, asked again 2026-12-09 ("Yes"); docs/CLEANUP-PLAN.md N5
design: k2-saves-loops-and-errors-said
design_at: 2026-12-10T11:45:19Z
created_at: 2026-12-10T12:00:00Z

## D13 (decision, active): The kit runs work in parallel: a step waits only on what it truly needs (an explicit after/blocked_by, or a file a running step changes); a mention of another part, a full device or a missing launch path is a kit bug, fixed at once, never a reason to wait
scope: project
enforced_by: code:kit/kitcore/queue_order.py#def step_pair
theme: parallel work, queue
trigger: cmd:kit.py launch
quote: Isn't kit supposed to allow parallel work ? The limits you just named are bugs or failures
source: the owner in chat, 2026-12-10
created_at: 2026-12-10T15:46:56Z

## D14 (decision, active): The carte says where a change goes before any code is read: each module's line names the platform-matrix rows it reads, so a behaviour that differs by runtime is found as a matrix row (kitcore/platform.py), never by grepping after the fact
scope: project
enforced_by: code:kit/kitcore/blueprint.py#def format_line
theme: carte, platform matrix, where code goes
quote: And would you have known to edit the matrix without me telling you ? Isn't carte supposed to help you know that ?
source: the owner in chat, 2026-12-10
created_at: 2026-12-10T16:00:04Z

## D15 (decision, active): The orchestrator never works in the foreground: every fix, run or land goes to a background session or agent, so the owner's message is answered at once; a message waiting in its queue is a failure
scope: project
enforced_by: code:kit/hooks/guard_rules.py#def long_call_refusal
theme: orchestrator, background, responsiveness
quote: You're still not backgrounding stuff. If you're got a message queue like you do right now, is a failure
source: the owner in chat, 2026-12-10
created_at: 2026-12-10T16:02:27Z

## D16 (decision, active): Anything that goes against the ledger is a breach, unless it follows D10 (a known problem is not run just because a rule says run); each is read from the transcript into the usage rows, never left to a session
scope: project
enforced_by: code:scripts/usage.py#def _turn_breaches
theme: every ledger breach logged
quote: Anything that goes against the rule ledger is a breach, unless it follows the know problem rule
source: the owner in LQ1's chat, 2026-12-10
because: the usage row knew 3 breach kinds; LQ1 broke a dozen entries none matched
created_at: 2026-12-10T15:03:24Z

## D17 (decision, active): The kit never blocks what the owner explicitly asks: a guarded command he asked for in his own words passes (recorded with his quote), instead of being handed back for him to run
scope: project
enforced_by: code:kit/hooks/guard_rules.py#def bash_main
theme: guard, owner's word
quote: Well a kit shouldn't block something I ask explicitly
source: the owner in chat, 2026-12-10
created_at: 2026-12-10T19:32:25Z

## D18 (decision, active): Done runs the suites the change reaches on the branch merged with main, and the part fixes what fails while it has the context; land then starts by itself and reruns only the suites whose files changed since done (D22 reuse); land stays the only way onto main (R30)
scope: project
enforced_by: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d18_a_session_that_runs_the_runner_is_logged; code:kit/kitcore/resume_cmd.py#none to run (D18); code:kit/kitcore/_done.py#D18
theme: tests run only at land
quote: There was literally discussion about done running relevant tests, part applying general fixing, and then automatically running land that tests only what changed between the two ?
source: the owner in chat, 2026-12-12 (answers q-suites-back-in-done-on-the-branch-merged: Adopt; asked 2026-12-11: would it be better for done to do all the relevant tests while it's still in the agents hands, fix what's needed, then land only redoes what was fixed)
design: k1-checks-that-check
design_check: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d18_a_session_that_runs_the_runner_is_logged
design_breaks: sed -i 's/ if _suite_run(cmd):$/ if False and _suite_run(cmd):/' scripts/usage.py .kit/usage.py
replaces: R22
created_at: 2026-12-11T02:37:02Z
rewritten_at: 2026-12-12T08:29:53Z
said: 2

## D19 (decision, active): Live output is never piped through a filter (grep, tail, head, cut). A long output is written whole to a log whose path is printed first; reading or searching that saved log afterwards is fine
scope: project
enforced_by: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d19_output_piped_into_a_filter_is_one_row_with_its_count
theme: output shown whole
quote: filters should never be used, and outputs should always be shown, no ?
source: the owner in chat, 2026-12-10
design: k1-checks-that-check
design_check: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d19_output_piped_into_a_filter_is_one_row_with_its_count
design_breaks: sed -i 's/ if filtered:$/ if False:/' scripts/usage.py .kit/usage.py
created_at: 2026-12-11T02:37:04Z

## D20 (decision, active): Code and tests are deterministic: a test that needs a repeat to pass is rewritten, never rerun. The runner kinds that rest on reruns go with it: rerun alone to call a suite red on main, and the flaky register (F1). A failure on main is checked once on main
scope: project
enforced_by: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d20_a_test_run_again_and_again_is_logged_as_d20
theme: deterministic tests
quote: If a test has to run three times like the ledger break did, than it's the wrong design, the wrong test - code and tests should be deterministic, not need three repeats relying on uncertainty
source: the owner in chat, 2026-12-10
design: k1-checks-that-check
design_check: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d20_a_test_run_again_and_again_is_logged_as_d20
design_breaks: sed -i 's/"same test rerun": "D20"/"same test rerun": "R22"/' kit/kitcore/distil.py .kit/kitcore/distil.py
created_at: 2026-12-11T02:37:05Z

## D21 (decision, active): No test rests on fixed text or a fixed count: a test checks the facts its own case makes (a suite named, a commit, a file there, its own rows present), never a sentence of output, the ledger or a doc, nor the total or exact set of rows in a shared log, which any new rule or rewording changes
scope: project
enforced_by: test:tests/test_d21_no_fixed_counts.py
theme: no fixed text in tests
quote: So my question is, why are there suits expecting a specific number of rows ? That goes against my no fixed text as a text rule, no ? Shouldn't have to update random tests just because we used the breach rule log like we were supposed to.
source: the owner in chat, 2026-12-11
because: K1's new breach kinds turned p41c and lq1 red: they asserted every breach row of a fixture, not their own
replaces: D11
created_at: 2026-12-11T07:46:58Z

## D22 (decision, active): A land reuses every suite that already passed on the same file contents, in any worktree, whatever main did; a ledger, log or record meant to change (redo rows, usage rows, the board copy, the ledger) never counts as a change that reruns a suite
scope: project
enforced_by: test:tests/test_runner_register.py::LandReuse.test_I1_second_land_after_a_redo_row_and_a_ledger_line_reruns_nothing; code:scripts/run_all_tests.py#BY_DESIGN
theme: tests: run only what changed
quote: Wasn't there already a fix so lands reuse suites that already passed ? And not based on a new main or not, but based on if a file actually internally changed ? (And by change, not any type of ledger or log that is supposed to change)
source: the owner in chat, 2026-12-11
created_at: 2026-12-11T21:19:47Z

## D25 (decision, active): A change lands on the platform it was built on and owes its equivalent on the others, never a block (R30): each platform's next session adapts what it owes for its role and lands it with its own job; an owed change that touches the orchestrator starts as a fix agent's step
scope: project
enforced_by: test:tests/test_l1_land_only.py
theme: platform parity, owed
quote: is your rule really the best one ? That would prevent a fix or any feature written on one platform to be able to be used until all the other platforms adapt it too. The owed principle would be better, with a new platform adapting new stuff based on their role and landing it at the same time as whatever job they did (unless it was during that affects the orchestrator , then it starts off with a fix agent
source: the owner in chat, 2026-12-11
replaces: D24
created_at: 2026-12-11T22:28:44Z

## D27 (decision, active): A fix names the class its failure belongs to and fixes the class at its shared code path, not the one case; a second failure in a class already fixed means the first fix was narrow: the class fix replaces it, never a third narrow one
scope: project
enforced_by: test:tests/test_d27_class_fix.py
theme: fix scope, root cause
quote: And so the narrow or global fix should be a rule too, no ? What is the amount of times we've applied a narrow fix, then another, then another, only to finally discover that a global fix would've been better all along ?
source: the owner in chat, 2026-12-11
created_at: 2026-12-11T22:39:08Z

## D29 (decision, active): Every land is approved, always: no permission check may block kit land, step complete or end_session; the installer puts their allow rules in .claude/settings.json
scope: project
enforced_by: code:install.py#ALLOW_RULES
theme: permissions
quote: All lands are approved. Always. No permission check should block this. Never
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T02:09:13Z

## O96 (observation, active): Orchestrators 12 and 14 told the owner the done-runs-suites / land-reruns-what-changed design would be built next after LD; only a question post was filed, its default never applied, no step written until orchestrator 16 (2026-12-12), and orchestrator 16 first told him no decision existed
scope: project
enforced_by: open
theme: promised step never written
quote: Didn't an orchestrator literally tell me that it would be implemented? ... or all the other times I already talked about this and the orchestrator just ignored me ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T07:22:08Z

## D30 (decision, active): A suite red on main is said at once, at the top of every resume and every land, before anything runs: a land never starts on a red trunk without first naming that red, and the orchestrator fixes it before launching any other land (D9)
scope: project
enforced_by: code:kit/kitcore/resume_delta.py#red_main
theme: red on main said first
quote: But why didn't you see it then and kept running the red I told you ? It should be a huge red warning flashing screaming red light when a suite like that is broken ? Why did I have to get you to check on it, wasting 30 minutes if my time ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T07:44:06Z

## D31 (decision, active): A suite run stops at its first failure; --keep-going means a resumed run continues from where it stopped (the suites already passed are not rerun), never that a run goes on past a failure (TS1 misread his 2026-12-05 words)
scope: project
enforced_by: code:scripts/run_all_tests.py#--keep-going
theme: tests stop at the first failure
quote: The --keep going was so that suites continue from where they stopped when they resume ? That's what the context of that was ? Because the whole suite run was restarting from 0 every time ?
source: the owner in chat, 2026-12-12; and 2026-11-24: if the suite fails, it should stop immediately where it failed instead of continuing on
created_at: 2026-12-12T07:48:30Z

## D32 (decision, active): A suite's result never depends on the container it runs in: the same commit is green or red in a fresh container and a warm one (no local trace, cache or pass record changes it); a difference that is real between runtimes is a PLATFORM_RULES row, never a container's state
scope: project
enforced_by: test:tests/test_mb_merge_blockers.py::SinceCount.test_I1_fresh_clone_picks_the_redo_suites_and_says_how_many_by_reading
theme: red never depends on the container
quote: So red should never depend on a container ? Isn't that the whole point of platform matrix ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T07:52:28Z

## O97 (observation, active): LD's part pushed 13 commits straight onto main (9d5f6fd82..f8ddc0fb7, no Land merge, no land run) while main was red, the same way DS1's commits reached main by fast-forward; the guard that refuses an agent's push to the trunk (R30) did not stop it on the web
scope: project
enforced_by: open
theme: trunk moved without land
quote: Done. Check post ld-land-only-through-land-not-checked-here (LD is on main (f8ddc0fb7))
source: orchestrator 16, git log origin/main, 2026-12-12
created_at: 2026-12-12T07:57:49Z

## O98 (observation, active): Orchestrator 16, first hour (2026-12-12): 11 breaches: 5 lands started at once on 4 CPUs without checking main was green (D9, D30); answered the owner without kit.py find and said no decision existed though resume listed the open question (R20, CL28); filed LQ2 and DL1 as new jobs instead of items (R31); never checked LD's context after orch15's note (D12); ran done twice on a stale board copy (redo); wrote FL1's whole post over a newer version instead of kit.py artifact post (OF1); wrote board comments raw with hand-typed created_at; read B2j's red-on-main land output only when the owner asked, after 25 min of four doomed lands; asked the owner two questions in full_auto (R17); saw LD's push to main without land only after it happened (R30)
scope: project
enforced_by: open
theme: orchestrator breaches
quote: How many failures have you commited ? You should be going to prison with all your infractions, ignoring this, not paying attention to that.
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T07:58:02Z

## O99 (observation, active): Orchestrator 16's subagents sent their reports to orchestrator 15: the runtime tells every session to message @parent when done, and @parent is the session that created orchestrator 16 (orchestrator 15), which then had to relay them
scope: project
enforced_by: open
theme: parent after a hand-over
quote: How did your subagents manage to message an old orchestrator? Isn't that a bug ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T08:11:51Z

## O100 (observation, active): Orchestrator 16 told the owner L1 had no way to accept his words, without reading guard_rules.py (D17's '# owner said:' line is there); it passed a subagent's refusal on as fact and stated it as a finding (R20, T1)
scope: project
enforced_by: open
theme: stated without checking
quote: So why are you giving me false information
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T08:21:58Z

## D33 (decision, active): The owner's order has one form everywhere: every guarded command and every kit command takes his words the same way (one flag, one minimum, one record in owner-asked), never '# owner said:' on one and --said on another
scope: project
enforced_by: code:kit/hooks/guard_rules.py#def owner_asked
theme: one form for his order
quote: And shouldn't every command have a systematic flag ? Why is there a owner said flag on one, and a --said flag on another ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T08:25:57Z

## O101 (observation, active): The owner's Adopt (2026-12-11, q-suites-back-in-done) was never written into the ledger by orchestrators 12, 14, 15 or 16, so D18 still said the opposite and the distiller proposed G10 and G11 from it; a decision he gives goes into the ledger the moment he gives it
scope: project
enforced_by: open
theme: decision not written into the ledger
quote: And for the memory agent, isn't it an orchestrator problem and not a memory agent, for the rule it missed, because no orchestrator put it in the ledger ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T08:30:01Z

## D34 (decision, active): Land runs the merged tree's own kit: the land command's code (landing, its imports) comes from the branch merged with main, not from the checkout it was started in, and a land that cannot import its code says NOT LANDED with the error, never ok
scope: project
enforced_by: code:kit/kitcore/landing.py#def land
theme: land runs the merged kit
quote: I don't get it. Isn't land supposed to run on a merged branch ? So how come something from the branch is missing on the run ?
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T08:57:16Z

## O102 (observation, active): The done/land loop of 2026-12-12: RED-SCOPE said Done 5 times, each land found one more red on main (ds1, d21c, cl85, boundaries), because done runs no merged-tree suites (DL1 not landed) and each land stops at its first failure; the orchestrator relayed each red one at a time instead of having the part run land's whole selection once; LG4's loop guard did not catch it (landed without its real run)
scope: project
enforced_by: open
theme: done not ready loop
quote: This is the done not ready loop
source: the owner in chat, 2026-12-12
created_at: 2026-12-12T12:12:03Z
