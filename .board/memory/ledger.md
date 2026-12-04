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
enforced_by: test:tests/test_intent_first.py::Cases; test:tests/test_cl87_intent_gate.py::HollowRefused
theme: literal task not intent
source: CL76
design: em5-the-nine-repeated-themes-each-get-a-chec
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
enforced_by: test:tests/test_m10_fix_kinds.py::FixKinds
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
enforced_by: test:tests/test_done_runs_part_branch.py
theme: done checks the wrong tree
created_at: 2026-11-30T01:17:30Z

## R5 (rule, active): A kit bug the orchestrator finds is fixed at once, never only logged and never planned as a step instead (R10: the '(or planned as a step)' let it ask)
scope: project
enforced_by: code:scripts/kit.py#def design_gate(; test:tests/test_m10_fix_kinds.py::FixKinds
theme: found bugs are fixed, not logged
quote: why are you logging a kit bug without automatically fixing it ? Wasn't this already a logged orchestrator mistake, only passively logging stuff ?
source: chat 2026-11-30
created_at: 2026-11-30T01:22:03Z

## R6 (rule, active): Everything is pushed, always, without asking; a session never asks the owner whether to push
scope: project
enforced_by: hook:kit_say_it_once.py; test:tests/test_asks_push_cases.py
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
created_at: 2026-11-30T03:01:09Z

## F60 (fix, active): A part ignored the say-it-once hook (its next and last message a single ·) and sent a 2,293-character closing summary on a turn the owner did not type; the Stop hook only caught it after it was sent
scope: project
enforced_by: hook:kit_say_it_once.py; test:tests/test_cl60_last_message.py::LastSteps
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
enforced_by: hook:kit_owner_signal.py; test:tests/test_m16_orchestrator_errors.py::I10Waste
theme: token waste
source: session 555ffb9f-cf85-5c5a-befc-744d647f644d
created_at: 2026-11-30T03:54:01Z

## O24 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_cl16_board_in_git`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it
scope: project
enforced_by: review
theme: token-waste
source: session e7d4a740-3fd6-5a14-b1f3-fb96066303be
created_at: 2026-12-01T21:04:19Z

## F68 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl16-the-board-t
scope: project
enforced_by: review
theme: stale board copy
source: cl16-the-board-travels-in-git-always-current
created_at: 2026-12-01T21:54:18Z

## O29 (observation, active): The owner corrected the orchestrator: "shit"
scope: project
enforced_by: review
theme: orchestrator-error
quote: Isn't every part already supposed to extrapolate and extend the goals already ? Didn't the whole map train also literally have my whole analogy? How is it possible it kept working to a shit direction with a shit map that doesn't reflect anything at all ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
created_at: 2026-12-01T21:23:57Z

## F69 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g2-re-test-by-go
scope: project
enforced_by: review
theme: stale board copy
source: g2-re-test-by-goal-board-data-and-green-mai
created_at: 2026-12-01T21:54:46Z

## O30 (observation, active): WASTE: the same tests run 3 times this turn (`python3 scripts/run_all_tests.py tests/test_g2_goal_review.p`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
created_at: 2026-12-01T22:19:20Z

## O31 (observation, active): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: review
theme: orchestrator-error
quote: What the fuck is wrong with this nigger ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
created_at: 2026-12-01T22:32:55Z

## D6 (decision, active): A problem found in a step's work goes back to the session that has the most information about it (the step itself, or the one that found it), never to a new step
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::D6NoNewStep
theme: fix goes to the part that knows
quote: A problem doesn't add a new part, you get the part with the most info to fix it ? Why the fuck am I repeating myself????
source: the owner, 2026-12-01
created_at: 2026-12-01T22:38:33Z

## F72 (fix, active): 94 of 99 ledger entries say enforced_by: review: almost no fix names the code it patched or the test that guards it, so neither the map nor a session can see where a past leak was (MAP2 placed them from the steps' commits)
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::I8Goal
theme: silent error
source: the ledger (found by MAP2, 2026-12-01)
design: map5-the-map-s-plumbing-board-s-routes-connec
created_at: 2026-12-01T21:20:03Z

## R11 (rule, active): The orchestrator fixed launch's double write itself after the owner said fix at once; D6 sends it to CL91's session (author of the code). Handed to CL91 with the draft commit fcad45ac on orch3. The two rules combine: at once, by the part that knows most.
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::D6NoNewStep
theme: a problem goes back to the session with the most information, never a new step
quote: Why are you doing it though ? Haven't we said it's the part with the most information on the subject that does it ?
source: chat 2026-12-02
created_at: 2026-12-02T02:37:55Z

## R12 (rule, active): The orchestrator read D6 (back to the part that knows most) as messaging that part's finished session (CL91, CL92, G1, EM1). The owner: start a fresh session for the fix; a finished conversation is never messaged.
scope: project
enforced_by: test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_relaunched_part_continues_from_the_checkpoint
theme: never revive a dead conversation: a fix goes to a fresh session on the step that owns it
quote: You dumb bitch. What the fuck are dead conversations being revived for ????
source: chat 2026-12-02
created_at: 2026-12-02T02:43:43Z

## R13 (rule, active): After the old sessions had fixed red-cl92 and goal-test, the orchestrator had started fresh sessions for the same fixes and then redirected them: duplicate context paid twice. Interrupted both; the orchestrator lands the existing fixes.
scope: project
enforced_by: test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_running_part_is_not_relaunched
theme: a fix goes to the live session with the most information, else a new session; never a dead one, never both
quote: Fucking hell, did you not think about the fucking tokens ????? Either current sessions with the most information for the fix or a new session, but never a dead session
source: chat 2026-12-02
created_at: 2026-12-02T02:47:04Z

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

## O83 (observation, replaced): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: How the fuck are you looping when you're the only session running ??????
source: session 0d55ac92-b3c8-59a6-a866-f1e372782424 (orchestrator)
because: EM2: the orchestrator looped on done (MAP5, run three times while changing done itself); the loop guard now stops it, and done/goal-test were fixed (b8401815..)
replaced_by: F27
created_at: 2026-12-03T22:21:27Z

## O84 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. Fix it once. That is it. Stop fucking around like a pussy and fox the fucking thing once. Once. Are you a fucking faggot or what
source: session 0d55ac92-b3c8-59a6-a866-f1e372782424 (orchestrator)
because: EM2: the orchestrator looped on done (MAP5, run three times while changing done itself); the loop guard now stops it, and done/goal-test were fixed (b8401815..)
replaced_by: F27
created_at: 2026-12-03T22:22:27Z

## O85 (observation, replaced): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: So then, cunt, how the fuck do you prevent yourself from being a retarded cunt again ???? How the fuck do you make you're you h'never fucking loop again???? You better give me a good answer or you're going to get killed. What is this one live entry per theme thing exactly?
source: session 0d55ac92-b3c8-59a6-a866-f1e372782424 (orchestrator)
because: EM2: one live entry per theme; kit_owner_signal no longer adds one on a checked theme
replaced_by: F27
created_at: 2026-12-03T22:52:45Z
