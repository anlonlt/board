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

## R5 (rule, active): A kit bug the orchestrator finds is fixed at once (or planned as a step), never only logged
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

## F51 (fix, active): A post changed only in the local copy is not on the board: done and the stop check refuse until `kit.py artifact post` has sent it
scope: project
enforced_by: refusal:scripts/kit.py#the post is not on the board yet; test:tests/test_cl91_no_sync_layer.py::NoSyncLayer
theme: stale board copy
source: cl87-cl77-on-the-real-thing-harmonize-s-hooks
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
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

## F67 (fix, active): intent: I3 (a stale pin never blocks: a second refusal stops with the one command to run, an): no stress test of it failed under breaks (python3 -c "p='scripts/kit.py';s=open(p).read();a=' if ref and
scope: project
enforced_by: review
theme: stale board copy
source: cl91-the-artifact-without-the-sync-layer-plai
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-01T20:17:06Z

## F69 (fix, active): M1's route reader found 0 routes on board, though kit/board/board_server.py serves dozens of /_api/ routes: the one real flow the map had (screen field -> route -> handler -> table) was empty on the kit's own repo, and no check said so
scope: project
enforced_by: review
theme: silent error
source: M1 (found by MAP2, 2026-12-01)
design: map5-the-map-s-plumbing-board-s-routes-connec
design_at: 2026-12-02T02:02:20Z
created_at: 2026-12-01T21:20:02Z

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

## F73 (fix, active): MAP2 left its board post stale for hours: seven runs' results went only into the local form (sent at done), the post on the Artifact showed none of them until the owner asked; resume had printed lesson K4 (a post changed only locally is not on the board) at turn 1
scope: project
enforced_by: review
theme: stale board copy
quote: Umm, why haven't you updated the artifact at all ?????????
source: MAP2 (2026-12-01)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-01T22:32:02Z

## F74 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map2-agents-judg
scope: project
enforced_by: review
theme: stale board copy
source: map2-agents-judge-the-map-a-blind-a-b-test-ma
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-01T22:59:36Z

## F75 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl16-the-board-t
scope: project
enforced_by: review
theme: stale board copy
source: cl16-the-board-travels-in-git-always-current
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-01T21:54:18Z

## F76 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g2-re-test-by-go
scope: project
enforced_by: review
theme: stale board copy
source: g2-re-test-by-goal-board-data-and-green-mai
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-01T21:54:46Z

## F77 (fix, active): The agents' test of the map (asked 2026-11-26 and 11-27: agents judge it, never the owner) was planned only on 11-30 and ran after MAP1: four days of map steps were checked by link checks, never by an agent using the map, the test that would have caught the neighbourhood map
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: So why wasn't the map built that way, when that was explicitly my goal ?
source: M1, M3, MAP1 (found by MAP2, 2026-12-01)
design: map5-the-map-s-plumbing-board-s-routes-connec
design_at: 2026-12-02T02:02:20Z
created_at: 2026-12-01T21:20:02Z

## F78 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map2-agents-judg
scope: project
enforced_by: review
theme: stale board copy
source: map2-agents-judge-the-map-a-blind-a-b-test-ma
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-01T23:48:17Z

## F79 (fix, active): MAP2 ran the wrong test three times before the owner steered it: 6 easy questions any model answers without a map (Sonnet 21/23 with no map; 1.3M tokens), list questions passed at 7 of 8 (not one check per item), then his 12 questions asked after the fact, which point at the pipe themselves (Haiku 71/72 with no map; 12.5M tokens) instead of his original tasks before anything went wrong
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: The whole point is to avoid having to ask such questions, right ?
source: MAP2 (2026-12-01)
design: m19-any-role-s-correction-is-logged-and-foun
design_at: 2026-12-02T02:02:20Z
created_at: 2026-12-01T21:20:02Z

## F80 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl81-a-part-is-r
scope: project
enforced_by: review
theme: stale board copy
source: cl81-a-part-is-refused-only-for-work-it-took
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T01:00:18Z

## F87 (fix, active): MAP2's harness leaked the answer keys: workdir_for (git archive HEAD) kept scripts/map_ab*_key.json in every trial's folder; 18 trials cited a key, two read it and scored full (ab3 t10-X, ab7_3 t8-X), so run 7's 'continue CL81: 2 to 11 of 15' is not proved
scope: project
enforced_by: review
theme: silent error
source: MAP2 (found by MAP2V, agy, 2026-12-02)
created_at: 2026-12-02T00:43:12Z

## F88 (fix, active): MAP2's binary checks counted a negation as a hit ('do not launch --take' passed --take) and penalised right plans that skipped an internal helper's name (5 false negatives and 1 partial in 16 hand-checked answers)
scope: project
enforced_by: review
theme: literal-task-not-intent
source: MAP2 (found by MAP2V, agy, 2026-12-02)
created_at: 2026-12-02T00:43:13Z

## F89 (fix, active): MAP2 ended turns with a lone '·' after background runs finished, so results reached neither the owner nor the board until asked (runs 4-7, the full suite at 23:30)
scope: project
enforced_by: review
theme: stale board copy
source: MAP2 (found by MAP2V, agy, 2026-12-02)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T00:43:13Z

## F90 (fix, active): MAP2 run 8 (144 Haiku sessions) measured nothing: the harness named trial folders map_ab_*, so every path a trial touched matched its own 'touched the benchmark' check and 103 of 144 trials were set aside; no test ran a real trial path through the check
scope: project
enforced_by: review
theme: silent error
source: MAP2 (2026-12-02)
created_at: 2026-12-02T01:01:51Z

## F91 (fix, active): A batch ran to its end before anything checked it worked: MAP2 run 8 spent 144 Haiku sessions on a contamination check that matched every trial's own folder; one trial per arm, looked at, would have shown it in two minutes
scope: project
enforced_by: review
theme: token-waste
quote: How the fuck do you run a trial without adding checks that allow you to know immediately if you fucked up ??????
source: MAP2 (2026-12-02)
created_at: 2026-12-02T01:06:49Z

## F92 (fix, active): MAP2 reported its results and the next work to do (a better survey, the game's measure, the map readers, valves) only in chat and its post, and planned none of it as steps until the owner asked 'Have you planned the next parts?': findings that need work must become planned steps at once
scope: project
enforced_by: review
theme: orchestrator-error
quote: And why didn't you ? That's a failure to log.
source: MAP2 (2026-12-02)
created_at: 2026-12-02T01:56:35Z

## O45 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_workflow_map`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it pass
scope: project
enforced_by: open
theme: token-waste
source: session 1abc423b-30a9-50d8-b652-ed52ec659cf5
created_at: 2026-12-02T02:17:10Z

## F93 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post m19-any-role-s-c
scope: project
enforced_by: open
theme: stale board copy
source: m19-any-role-s-correction-is-logged-and-foun
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T02:32:18Z

## O46 (observation, active): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>`
scope: project
enforced_by: open
theme: token-waste
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:19:45Z

## F94 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map5-the-map-s-p
scope: project
enforced_by: open
theme: stale board copy
source: map5-the-map-s-plumbing-board-s-routes-connec
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T02:50:39Z

## O47 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_m19_found_work`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it pa
scope: project
enforced_by: open
theme: token-waste
source: session 1abc423b-30a9-50d8-b652-ed52ec659cf5
created_at: 2026-12-02T02:54:00Z

## O48 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_cl92_append_merge.Merge.test_`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: open
theme: token-waste
source: session 8ea36ae0-2449-50bc-bd28-070cac33c60d
created_at: 2026-12-02T02:42:42Z

## R10 (rule, active): The orchestrator asked whether to plan a step for launch's extra board writes instead of fixing them; R5's '(or planned as a step)' let it. Fixed the same turn (launch writes once; a new post skips the read).
scope: project
enforced_by: open
theme: a kit fix the orchestrator finds is made at once, never planned as a step or asked
quote: If it's a fix, it's an immediate one, not a planned part. Why did I need to repeat myself ?
source: chat 2026-12-02
created_at: 2026-12-02T02:37:08Z

## R11 (rule, active): The orchestrator fixed launch's double write itself after the owner said fix at once; D6 sends it to CL91's session (author of the code). Handed to CL91 with the draft commit fcad45ac on orch3. The two rules combine: at once, by the part that knows most.
scope: project
enforced_by: open
theme: a problem goes back to the session with the most information, never a new step
quote: Why are you doing it though ? Haven't we said it's the part with the most information on the subject that does it ?
source: chat 2026-12-02
created_at: 2026-12-02T02:37:55Z

## O49 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking cock eating bitch
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-02T02:41:21Z

## O50 (observation, active): The owner corrected the orchestrator: "dumb"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You dumb bitch. What the fuck are dead conversations being revived for ????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:43:33Z

## R12 (rule, active): The orchestrator read D6 (back to the part that knows most) as messaging that part's finished session (CL91, CL92, G1, EM1). The owner: start a fresh session for the fix; a finished conversation is never messaged.
scope: project
enforced_by: open
theme: never revive a dead conversation: a fix goes to a fresh session on the step that owns it
quote: You dumb bitch. What the fuck are dead conversations being revived for ????
source: chat 2026-12-02
created_at: 2026-12-02T02:43:43Z

## O51 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py launch red-cl92-app-red-on-main-tests`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: open
theme: token-waste
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:43:56Z

## O52 (observation, active): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, did you not think about the fucking tokens ????? You dumb bitch. Either current sessions with the most information for the fix or a new session, but never a dead session you cunt.
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:46:47Z

## R13 (rule, active): After the old sessions had fixed red-cl92 and goal-test, the orchestrator had started fresh sessions for the same fixes and then redirected them: duplicate context paid twice. Interrupted both; the orchestrator lands the existing fixes.
scope: project
enforced_by: open
theme: a fix goes to the live session with the most information, else a new session; never a dead one, never both
quote: Fucking hell, did you not think about the fucking tokens ????? Either current sessions with the most information for the fix or a new session, but never a dead session
source: chat 2026-12-02
created_at: 2026-12-02T02:47:04Z

## O53 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch ass nigger. Why the fuck do we still have merge loops ??) the amount of times we've been working on this ???? What the fuck is so hard for your retarded mind to understand??????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:49:09Z

## O54 (observation, active): The owner corrected the orchestrator: "wtf"
scope: project
enforced_by: open
theme: orchestrator-error
quote: No, who cares is something changed ???? It force pushes its part, always, like wtf ?????? When you do a merge on GitHub, a part of code is added, that's it, so why the fuck are the constant merge loops ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:50:25Z

## R14 (rule, active): Design for NL1: a part's write of its own post is a plain overwrite (no if_version, no 'differs from the Artifact' refusal); its branch is pushed as is; landing adds its commits onto main once. The loops came from the kit's own pins and re-checks, not from git.
scope: project
enforced_by: open
theme: a part overwrites its own post and branch; landing only adds its commits: no version pins, no re-check, no merge loop
quote: No, who cares is something changed ???? It force pushes its part, always, like wtf ?????? When you do a merge on GitHub, a part of code is added, that's it, so why the fuck are the constant merge loops ?????
source: chat 2026-12-02
created_at: 2026-12-02T02:50:37Z

## O55 (observation, active): The owner corrected the orchestrator: "Wasn't this suppose"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Wasn't this supposed to be fucking fixed already, the kit ?''''''
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:51:13Z

## O56 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking cunt. You bitch ass nigger
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:51:56Z

## O57 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: It better fucking be. I'll fucking kill you otherwise
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:52:26Z

## O58 (observation, active): The owner corrected the orchestrator: "why the fuck didn't you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: The why the fuck didn't you think about it you bitch ass 'igger ?'''''
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:53:41Z

## O59 (observation, active): The owner corrected the orchestrator: "why the fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Yeah,but did you consider why the fuck map 2 was looping, because other sessions were pushing stuff at the same time ??? So the git keeps changing????? You're meaning to tell me no fucker has ever noticed that frim the fucking merge loops you useless piece of shit ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:54:46Z

## O60 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. And why not just use github's merge ? Every single time ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:55:35Z

## O61 (observation, active): The owner corrected the orchestrator: "why the fuck didn't you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Will that fix the ledger commit loop ?? Will that fix all loops ???? Is that more or less tokens ???? And why the fuck didn't you keep an eye on the fucking loops ???? Why don't parts automatically let you know if there's a fucking loop ? Is gh an external dependancy ???? Or does it work in all environments?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:57:25Z

## O62 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. Did you not run the part that extends failure reporting to all roles ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:58:38Z

## O63 (observation, active): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, how many sessions have hit a fucking loop again ???? You fucking deserve to die for this !!!!!! You shit eating bircj
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:00:35Z

## O64 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: I fucking stopped it cause you were being a piece of shit and deserved to die !!!! And you deserve to die even more when you leave parts lying aroud without finished them ???? Isn't there already a fucking rule about that you piece of useless shit ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:01:28Z

## O65 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. How many tokens have you wasted in total ????? Need to ask fucking anthropic for a refund because this loop shit has become absolutely fucking exploitative !!!!! I swear you're doing this on purpose, with all the fucking times we've had to deal with merge loops ???? Have you killed all the sessions that are still looping and told them to kill themselves ?????? Fucking hell, why does it take so fucking long for you to do stuff bitch ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:04:18Z

## O66 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: No, you need to fucking send a feature request for a fucking refund for this shit
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:05:20Z

## O67 (observation, active): The owner corrected the orchestrator: "why the fuck are you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: And why the fuck are you looping too ??????? How many tokens wasted in total ? How many times I've had to ask you to fix a fucking loop, for you to not do shit ????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:06:01Z

## O68 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: I said in total !!!! All time you fucking bitch ???????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:07:08Z

## O69 (observation, active): The owner corrected the orchestrator: "Why the fuck do you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Why the fuck do you keep telling me about not commuting again????? Wasn't the fucking hook fixed you piece of shit ?????? How many times !!!!!! How many fucking times have we had to fix shit hook's ????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:08:57Z

## O70 (observation, active): The owner corrected the orchestrator: "why the fuck do you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: And why the fuck do you not have rthe numbers ???? Fucking find out you bitch instead of telling me you can't you fucking retard ????!!!!!
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:09:41Z

## O71 (observation, active): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, they're still fucking at it. Kill all. Push all. Now
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:11:06Z

## O72 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Then you merge fucking everything. And update this feature request refund shit again with the updated info and making sure to document your shit performance
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T03:12:13Z

## F95 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post m19-any-role-s-c
scope: project
enforced_by: open
theme: stale board copy
source: m19-any-role-s-correction-is-logged-and-foun
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T02:59:58Z

## O73 (observation, active): The owner corrected the orchestrator: "Why did I"
scope: project
enforced_by: open
theme: orchestrator-error
quote: If it's a fix, it's an immediate one, not a planned part. Why did I need to repeat myself ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:21:26Z

## O74 (observation, active): The owner corrected the orchestrator: "Why are you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Why are you doing it though ? Haven't we said it's the part with the most information on the subject that does it ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
created_at: 2026-12-02T02:37:40Z

## O75 (observation, active): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: The fuck are you doing sending em1 back ????? What the fuck did I say about any fucking loop you dumb bitch ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-02T02:41:04Z

## O76 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m pytest -q tests/test_lw1_one_board_write.py`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test un
scope: project
enforced_by: open
theme: token-waste
source: session 2a44ff6a-2f29-5bea-a731-a87ccb11eb89
created_at: 2026-12-02T02:48:39Z

## R15 (rule, active): All merge loops must be killed: done, post and sync must never go round (done -> artifact post -> done)
scope: project
enforced_by: review
theme: no merge loops
quote: All merge loops must be killed killledd killleeddddd
source: MAP2 (2026-12-02), the owner
created_at: 2026-12-02T02:47:48Z

## F96 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post pl1-antigravity-
scope: project
enforced_by: open
theme: stale board copy
source: pl1-antigravity-web-resumes-the-board-on-mai
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T03:10:55Z

## O77 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_m10_fix_kinds`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it pas
scope: project
enforced_by: open
theme: token-waste
source: session aec66f29-7dca-5e63-8213-2b1e069460b4
created_at: 2026-12-02T02:49:03Z

## F97 (fix, active): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post red-m10-fix-red-
scope: project
enforced_by: open
theme: stale board copy
source: red-m10-fix-red-on-main-tests-test-m10-fix-kinds-py
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
created_at: 2026-12-02T03:00:55Z

## O78 (observation, active): WASTE: the same tests run 3 times this turn (`python3 -m pytest -q tests/test_m10_fix_kinds.py`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it
scope: project
enforced_by: open
theme: token-waste
source: session a0228e0b-5182-50b4-aa1d-2903a8b17dbd
created_at: 2026-12-02T02:46:40Z

## O79 (observation, active): The owner corrected the orchestrator: "Fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fuck github merge endpoint shit. No idea what your blabbing about. I said fucking merge and pushh
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-02T03:13:25Z

## F98 (fix, active): REFUSED: branch merge-all carries step LW1's unlanded work (`lw1-one-board-write-per-launch-and-per-new-s`, branch lw1: merge commit 4f81eb69c). A part's branch holds only its own work and main, so a
scope: project
enforced_by: open
theme: branch carries another step
source: merge-all
created_at: 2026-12-02T03:14:19Z

## O80 (observation, active): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Are you fucking dumb ???? We already had a part on the review you fucking bitch ????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-02T03:14:55Z

## O81 (observation, active): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, no, it has to do with the review at milestones you bitch. What the fuck is this m19 thing. I don't care if a hook tells you not to do something, you listen to me. Fucking kill the hook, make sure it dies, the force push.
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-02T03:16:22Z

## O82 (observation, active): The owner corrected the orchestrator: "Why the fuck are you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Run the suit, then give me the letter. Why the fuck are you leaving comments again ????? An orchestrator starts with resume ????????? Not a fucking comment or post ??????? How many fucking times do I have to tell you ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-02T03:19:34Z

## O83 (observation, active): The owner corrected the orchestrator: "why the fuck didn't it"
scope: project
enforced_by: open
theme: orchestrator-error
quote: And so why the fuck didn't it to its part ??? What the fuck is it's problem ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
created_at: 2026-12-03T00:29:51Z
