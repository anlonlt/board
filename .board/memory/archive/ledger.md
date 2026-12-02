# Memory archive (replaced entries, each with its successor)

Three-layer memory: silent scoped observations -> mechanical invariants (hooks) -> distilled principles.
Managed by `python3 -I .kit/kit.py ledger ...`.

## R3 (rule, replaced): Never hide an error: what failed is said, with why, never a quiet success
scope: project
enforced_by: review
theme: never hide an error
quote: never hide an error
source: the M10 task: said several times by 2026-11-26 (the orchestrator's count, chat)
design: m15-an-error-a-session-starts-from-is-said-a
replaced_by: R8
created_at: 2026-11-27T02:42:15Z

## R4 (rule, replaced): An error is said, never a task printed as if all were well
scope: project
enforced_by: review
theme: never hide an error
quote: an agy part's sandbox hid git and the board, resume printed the task and exited 0, and the part redid saved work
source: the owner, 2026-11-26 (scripts/kit.py PartStop)
design: m15-an-error-a-session-starts-from-is-said-a
replaced_by: R9
created_at: 2026-11-27T02:42:15Z

## R9 (rule, replaced): An error is said, never a task printed as if all were well
scope: project
enforced_by: test:tests/test_m15_startup_errors.py::StartupErrors::test_I1_r4_part_in_a_worktree_whose_git_is_hidden_with_no_board
theme: never hide an error
quote: an agy part's sandbox hid git and the board, resume printed the task and exited 0, and the part redid saved work
source: the owner, 2026-11-26 (scripts/kit.py PartStop); enforced by M15
because: R4 replayed for real: a worktree whose main .git is hidden, no board: resume stops non-zero, prints no task | EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
design: m15-an-error-a-session-starts-from-is-said-a
replaces: R4
replaced_by: R8
created_at: 2026-11-30T03:32:01Z

## F22 (fix, replaced): kit.py done refuses whenever main moved: CL60 merged main 3 times, CL61 twice, CL62, M3, CL72, CL71 each again after other landings
scope: project
enforced_by: review
theme: merge-loop-main-moved
source: CL78
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
replaced_by: F47
created_at: 2026-11-27T09:15:13Z

## F23 (fix, replaced): Every landing conflicted every open branch in .kit/manifest.json and .kit/artifact-files/files-board.json
scope: project
enforced_by: review
theme: conflict-generated-file
source: CL71
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
replaced_by: F47
created_at: 2026-11-27T09:15:13Z

## F50 (fix, replaced): **redirect**: make the next part the orchestrator launches CL77's live trial and the owner's own try: record its first resume --role part (bytes, no false alarm) in CL77's post, put Harmonize's hook shadowing in its task, and show the owner its Done before more launches on this train
scope: project
enforced_by: review
theme: review redirect
source: q-cl77-done-attach-anlonlt-harmonize-so-i
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
replaced_by: F24
created_at: 2026-11-30T01:30:57Z

## F21 (fix, replaced): CL59's branch carried CL16's unlanded commits; CL59 held ~5 h
scope: project
enforced_by: review
theme: branch-carries-other-step
source: CL78
because: EM2: one more branch refused for carrying another step's work: the refusal is the check (CL78)
replaced_by: O1
created_at: 2026-11-27T09:15:13Z

## F46 (fix, replaced): REFUSED: branch cl79 carries step CL80's unlanded work (`cl80-intent-cases-count-only-when-a-named-tes`, branch cl80: 3 of its commit(s)). A part's branch holds only its own work and main, so a review
scope: project
enforced_by: review
theme: branch carries another step
source: cl79-the-stop-check-counts-only-this-session
because: EM2: one more branch refused for carrying another step's work: the refusal is the check (CL78)
replaced_by: O1
created_at: 2026-11-29T20:57:17Z

## F48 (fix, replaced): REFUSED: branch orch-2026-11-29 carries step CL80's unlanded work (`cl80-intent-cases-count-only-when-a-named-tes`, branch cl80: 3 of its commit(s)). A part's branch holds only its own work and main,
scope: project
enforced_by: review
theme: branch carries another step
source: orch-2026-11-29
because: EM2: one more branch refused for carrying another step's work: the refusal is the check (CL78)
replaced_by: O1
created_at: 2026-11-29T20:44:48Z

## F39 (fix, replaced): Owner ordered no review/no tests; pre-push guard and kit_guard refuse pushing CL76+CL78 to main or even to a branch (--no-verify refused)
scope: project
enforced_by: review
theme: guard-blocks-owner-order
source: CL75
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-27T09:15:18Z

## O2 (observation, replaced): Did not run resume --role orchestrator before acting; ran web_takeover and synced first
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Did you run resume as orchestrator?
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:41Z

## O3 (observation, replaced): Did not read the CLI orchestrator's hand-over comment until asked
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Also, the CLI orchestrator left you a comment.
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:41Z

## O4 (observation, replaced): Sent a hand-guessed ArtifactData batch (placeholder file_path) instead of the kit's exact batch
scope: project
enforced_by: review
theme: orchestrator-errors
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:41Z

## O5 (observation, replaced): Held CL77 (launch prompt names only resume) as a feature, though it fixes the prompt the owner had complained about
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Why are you still using prompts ??? There was a part that fixed that.
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:42Z

## O6 (observation, replaced): Kept syncing instead of answering the owner's message
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Did you not get my fucking message
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:42Z

## O7 (observation, replaced): Told CL81 to stop syncing, which blocked its Done; then misread its report as waiting instead of launching CL67 at once
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Cl67 runs now bitch, then once the fix is up, it can mark cl81 as done
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:42Z

## O8 (observation, replaced): Set CL67 to wait after CL81 when CL81 needed CL67's fix first: inverted dependency
scope: project
enforced_by: review
theme: orchestrator-errors
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:42Z

## O9 (observation, replaced): Asked the owner yes/no questions where the queue and his standing order already decided (full_auto)
scope: project
enforced_by: review
theme: orchestrator-errors
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:53:43Z

## O10 (observation, replaced): Let several parts start while main had known red suites, so each paid for reruns; should have launched one main-green step first
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Then one part should be doing all the fixes at once ? Otherwise, every new part will be wasting tokens on known issues until they're fixed ??????
source: orch-web-2026-11-30
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-11-30T00:58:49Z

## O20 (observation, replaced): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: review
theme: orchestrator-error
quote: Fucking cunt. You already retried the fucking sync 3 times. Why did you need to confirm it bitch ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T19:09:17Z

## O21 (observation, replaced): The owner corrected the orchestrator: "why the fuck didn't you"
scope: project
enforced_by: review
theme: orchestrator-error
quote: And why the fuck didn't you upload the two documents to fix the sync loop cunt ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T19:10:29Z

## O23 (observation, replaced): The owner corrected the orchestrator: "Why is there"
scope: project
enforced_by: review
theme: orchestrator-error
quote: Fix the three. Why is there anything failing on main ???? Also, start the next map part
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T20:38:00Z

## O29 (observation, replaced): The owner corrected the orchestrator: "shit"
scope: project
enforced_by: review
theme: orchestrator-error
quote: Isn't every part already supposed to extrapolate and extend the goals already ? Didn't the whole map train also literally have my whole analogy? How is it possible it kept working to a shit direction with a shit map that doesn't reflect anything at all ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T21:23:57Z

## O31 (observation, replaced): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: review
theme: orchestrator-error
quote: What the fuck is wrong with this nigger ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T22:32:55Z

## O32 (observation, replaced): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: review
theme: orchestrator-error
quote: What the fuck did we say. A problem doesn't add a new part, you get the part with the most info to fix it ? Why the fuck am I repeating myself???? What isn't working in memory right now ???
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T22:38:08Z

## O33 (observation, replaced): The owner corrected the orchestrator: "Why is it"
scope: project
enforced_by: review
theme: orchestrator-error
quote: And did map2 send you a message, or anything at all ? Why is it just sitting there doing nothing ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T22:36:26Z

## O36 (observation, replaced): The owner corrected the orchestrator: "useless"
scope: project
enforced_by: review
theme: orchestrator-error
quote: Which parts would that have fixed ? If you apply the same principle to the past parts that were deemed incomplete, or completely useless ?
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-01T21:26:04Z

## O41 (observation, replaced): The owner corrected the orchestrator: "why hasn't that"
scope: project
enforced_by: review
theme: orchestrator-error
quote: And so why ? What about all the parts that implemented hooks, automatic distillation, etc. why hasn't that been done automatically in the background ?
source: session 4fb1fc6c-83f5-5dbd-b544-2d54e7220a15
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T01:11:30Z

## O11 (observation, replaced): Synced the board after nearly every turn (4+ ArtifactData calls each, plus 40-48 pin re-reads twice) without telling the owner the cost or proposing a cheaper rule; he had to ask
scope: project
enforced_by: review
theme: orchestrator-errors
quote: Shouldn't you be aware of when your wasting away tokens and surface it ???????
source: orch-web-2026-11-30
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-11-30T01:02:07Z

## O19 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them, or let `kit.py artifact sync` print one set of calls).
scope: project
enforced_by: review
theme: token-waste
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T19:06:02Z

## O22 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them, or let `kit.py artifact sync` print one set of calls).
scope: project
enforced_by: review
theme: token-waste
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T19:12:23Z

## O24 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py artifact post map2-agents-judge-the-m`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session 52740a62-0cd2-5515-96a9-87396d0f58d9
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T22:31:26Z

## O25 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py done map2-agents-judge-the-map-a-blin`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session 52740a62-0cd2-5515-96a9-87396d0f58d9
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T23:01:27Z

## O26 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py resume --role part --post g1-the-owne`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session e5fdee18-6ce8-5873-b124-21ac2aefce15
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T21:32:08Z

## O27 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py done g1-the-owner-s-goal-is-tested-on`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session e5fdee18-6ce8-5873-b124-21ac2aefce15
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T22:17:17Z

## O28 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py done g2-re-test-by-goal-board-data-an`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session a24dd623-94a3-53d9-ad39-781c315207ff
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T21:56:25Z

## O30 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 scripts/run_all_tests.py tests/test_g2_goal_review.p`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session e1656690-55ff-55a4-a142-f9f35e9ee1ec
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T22:19:20Z

## O34 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>`
scope: project
enforced_by: review
theme: token-waste
source: session 4fb1fc6c-83f5-5dbd-b544-2d54e7220a15
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T22:41:31Z

## O35 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 scripts/run_all_tests.py --list`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it passes,
scope: project
enforced_by: review
theme: token-waste
source: session 7595bda8-3eae-5924-ba06-6b37a60c126a
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T22:15:06Z

## O37 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_cl16_board_in_git`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it
scope: project
enforced_by: review
theme: token-waste
source: session e7d4a740-3fd6-5a14-b1f3-fb96066303be
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T21:04:19Z

## O38 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py artifact post map2-agents-judge-the-m`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session 4fb1fc6c-83f5-5dbd-b544-2d54e7220a15
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T23:49:33Z

## O39 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py resume --role part --post g2-re-test-`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: review
theme: token-waste
source: session a24dd623-94a3-53d9-ad39-781c315207ff
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T21:32:07Z

## O40 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>`
scope: project
enforced_by: review
theme: token-waste
source: session a24dd623-94a3-53d9-ad39-781c315207ff
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-01T21:54:56Z

## O13 (observation, replaced): CL67 reran done 3 times (01:47-02:34): main's suites red (cl51, fixed by CL83), then my done checked my main checkout, not cl67; owner: a part should never redo stuff
scope: project
enforced_by: review
theme: redo: a session redid work because of another
source: orch 2026-11-30
because: EM2: one session's redo, now written by the kit itself in the redo log (CL89) with its cause, minutes and tokens
replaced_by: R7
created_at: 2026-11-30T02:44:11Z

## O14 (observation, replaced): CL81 waited ~1h20 with its work pushed: its post could not reach the board (sync pinned stale versions, CL67's bug), and push --post bundled the ledger
scope: project
enforced_by: review
theme: redo: a session redid work because of another
source: orch 2026-11-30
because: EM2: one session's redo, now written by the kit itself in the redo log (CL89) with its cause, minutes and tokens
replaced_by: R7
created_at: 2026-11-30T02:44:11Z

## O15 (observation, replaced): CL83 was asked to fix failures it could not reproduce: test_cl51 leaked CLAUDE_CODE_REMOTE_SESSION_ID from the orchestrator's env
scope: project
enforced_by: review
theme: redo: a session redid work because of another
source: orch 2026-11-30
because: EM2: one session's redo, now written by the kit itself in the redo log (CL89) with its cause, minutes and tokens
replaced_by: R7
created_at: 2026-11-30T02:44:11Z

## O16 (observation, replaced): CL87 started blocked: its post never reached the board (same sync bug), relaunched by hand
scope: project
enforced_by: review
theme: redo: a session redid work because of another
source: orch 2026-11-30
because: EM2: one session's redo, now written by the kit itself in the redo log (CL89) with its cause, minutes and tokens
replaced_by: R7
created_at: 2026-11-30T02:44:11Z

## O17 (observation, replaced): M15 looped done -> board refused -> re-pin -> trunk moved -> merge -> done again (owner's screenshot, 2026-11-30): done required merging a trunk that moved with every landing
scope: project
enforced_by: review
theme: redo: a session redid work because of another
source: chat 2026-11-30
because: EM2: one session's redo, now written by the kit itself in the redo log (CL89) with its cause, minutes and tokens
replaced_by: R7
created_at: 2026-11-30T03:41:33Z

## F34 (fix, replaced): CL59's review redirect (hold for CL16) never split out; push fix unused all day
scope: project
enforced_by: review
theme: redirect-not-acted
source: CL73
because: EM2: one more redirect left unlaunched; the stop gate refuses a turn that leaves one
replaced_by: F33
created_at: 2026-11-27T09:15:17Z

## F43 (fix, replaced): ledger fix dedupes on theme+source and answers ok with the old entry: repeats silently dropped
scope: project
enforced_by: review
theme: repeat-counter-manual
source: orchestrator 4 ledger dedupe find
because: EM2: the same counter bug from its other side; M10's fix-kind tests fail when a repeat is dropped
replaced_by: F40
created_at: 2026-11-27T09:25:37Z

## F37 (fix, replaced): create_session refused by the classifier for reviews (CL71, M14) and for add_repo Harmonize, until the owner said so in chat
scope: project
enforced_by: review
theme: session-refused
source: CL74
because: EM2: the platform's classifier refused create_session: outside the kit, nothing here can check it; the redo log counts the time it cost
created_at: 2026-11-27T09:15:17Z

## F2 (fix, replaced): The orchestrator's brief rule written for one platform applied to the others
scope: project
enforced_by: review
theme: platform leak
source: CL28
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:03Z

## F3 (fix, replaced): The usage ledger read one platform's session files on every platform
scope: project
enforced_by: review
theme: platform leak
source: CL37
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:03Z

## F4 (fix, replaced): agy: the STALE gate made for the web stopped agy's runtime
scope: project
enforced_by: review
theme: platform leak
source: CL44 item 1
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:04Z

## F5 (fix, replaced): agy: the PreToolUse schema of Claude Code given to agy
scope: project
enforced_by: review
theme: platform leak
source: CL44 item 9
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:04Z

## F6 (fix, replaced): A session on a computer wrote to the Artifact, a rule for the web applied to computers
scope: project
enforced_by: review
theme: platform leak
source: CL51
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:04Z

## F7 (fix, replaced): On a computer a part ran the web's real-project rule
scope: project
enforced_by: review
theme: platform leak
source: R4
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:04Z

## F8 (fix, replaced): The cards agent retired on computer installs broke the web's orchestrator on the same repo (fixed again by 38b1803)
scope: project
enforced_by: review
theme: platform leak
source: commit 106bba6
because: EM2: one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F1
created_at: 2026-11-27T02:42:04Z

## F11 (fix, replaced): resume --role part printed the task and exited 0 when its sandbox hid git and the board
scope: project
enforced_by: review
theme: silent error
source: commit bd6791b
because: EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: R8
created_at: 2026-11-27T02:42:05Z

## F12 (fix, replaced): M1: the map's overview said nothing of the 568 files it could not read
scope: project
enforced_by: review
theme: silent error
source: commit 376fa17
because: EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: R8
created_at: 2026-11-27T02:42:05Z

## F13 (fix, replaced): Page tests went on when a seeded post was refused
scope: project
enforced_by: review
theme: silent error
source: commit 0703d5e
because: EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: R8
created_at: 2026-11-27T02:42:06Z

## F69 (fix, replaced): M1's route reader found 0 routes on board, though kit/board/board_server.py serves dozens of /_api/ routes: the one real flow the map had (screen field -> route -> handler -> table) was empty on the kit's own repo, and no check said so
scope: project
enforced_by: review
theme: silent error
source: M1 (found by MAP2, 2026-12-01)
because: EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: R8
created_at: 2026-12-01T21:20:02Z

## R1 (rule, replaced): Git is the one store of the board and the memory: no second copy that nothing keeps equal
scope: project
enforced_by: review
theme: git is the one source
quote: No sprawl, no double copies: git is the one store; every post and comment a file
source: docs/KIT-GOALS.md (the owner's goals, f189539 2026-11-24)
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:14Z

## R2 (rule, replaced): Git is the one source: a board, a mirror or an Artifact copy follows it
scope: project
enforced_by: review
theme: git is the one source
quote: git is the one source
source: the M10 task: said about ten times by 2026-11-26 (the orchestrator's count, chat)
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:14Z

## F15 (fix, replaced): artifact load wrote the Artifact's older copies over 11 newer local posts
scope: project
enforced_by: review
theme: two copies out of sync
source: CL51
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:06Z

## F16 (fix, replaced): The Artifact and the board's git copy drifted apart with nothing reconciling them
scope: project
enforced_by: review
theme: two copies out of sync
source: CL45
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:06Z

## F17 (fix, replaced): The installed .kit copies were older than kit/ after a merge (CL44)
scope: project
enforced_by: review
theme: two copies out of sync
source: commit cfe798c
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:06Z

## F18 (fix, replaced): The kit's own .kit copies were older than kit/ (CL33)
scope: project
enforced_by: review
theme: two copies out of sync
source: commit 7821ba3
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:07Z

## F19 (fix, replaced): A second copy of the orchestrator's guide beside resume
scope: project
enforced_by: review
theme: two copies out of sync
source: commit 22e889c
because: EM2: the same decision (git is the one source, every other copy follows it) said again or one case of a copy drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: D4
created_at: 2026-11-27T02:42:07Z

## F14 (fix, replaced): A post updated on the local copy only: the Artifact still showed it planned (K4)
scope: project
enforced_by: review
theme: two copies out of sync
source: CL28
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-27T02:42:06Z

## F20 (fix, replaced): The stop check (CL30) counts every post with no sync base as unsent: sessions told to resend ~360-490 posts they never touched (CL76's part, this orchestrator 9-14 times)
scope: project
enforced_by: review
theme: stale-board-copie
source: CL73
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-27T09:15:12Z

## F41 (fix, replaced): CL73 on main: a fresh session still lists _dashboard and _trains as unsent though it never touched them (cards rebuilt at start)
scope: project
enforced_by: review
theme: stale-board-copie
source: CL73 fresh-session check 09:20
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-27T09:23:30Z

## F42 (fix, replaced): CL73 on main: the sync batch sets 15 kit_docs with no if_version, blind writes over the live copies
scope: project
enforced_by: review
theme: stale-board-copie
source: CL73 fresh-session check kit_docs
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-27T09:23:30Z

## F54 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact sync` (CL72: make the
scope: project
enforced_by: review
theme: stale board copy
source: map1-run-water-through-the-map-kit-py-map-flo
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-30T03:09:24Z

## F55 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact sync` (CL72: make the
scope: project
enforced_by: review
theme: stale board copy
source: cl88-on-a-project-whose-kit-hooks-live-outsid
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-30T03:23:46Z

## F56 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact sync` (CL72: make the
scope: project
enforced_by: review
theme: stale board copy
source: cl92-a-conflict-only-in-the-ledger-or-the-map
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-30T03:44:22Z

## F58 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact sync` (CL72: make the
scope: project
enforced_by: review
theme: stale board copy
source: m13-every-hook-reads-the-orchestrator-role-o
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-30T03:19:38Z

## F62 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact sync` (CL72: make the
scope: project
enforced_by: review
theme: stale board copy
source: m15-an-error-a-session-starts-from-is-said-a
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-30T03:34:39Z

## F63 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact sync` (CL72: make the
scope: project
enforced_by: review
theme: stale board copy
source: m16-the-orchestrator-s-repeated-errors-becom
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-11-30T03:23:17Z

## F67 (fix, replaced): intent: I3 (a stale pin never blocks: a second refusal stops with the one command to run, an): no stress test of it failed under breaks (python3 -c "p='scripts/kit.py';s=open(p).read();a=' if ref and
scope: project
enforced_by: review
theme: stale board copy
source: cl91-the-artifact-without-the-sync-layer-plai
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T20:17:06Z

## F68 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g1-the-owner-s-g
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: Why is the map output so long ? Are we thinking about the right type of map ? If you reread my analogy
source: g1-the-owner-s-goal-is-tested-on-real-data
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T22:15:18Z

## F70 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g2f-cl72-cl72-on
scope: project
enforced_by: review
theme: stale board copy
source: g2f-cl72-cl72-on-its-goal-a-hand-written-write-th
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T23:30:07Z

## F71 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g2f-cl83-cl83-on
scope: project
enforced_by: review
theme: conflict with the trunk
source: g2f-cl83-cl83-on-its-goal-a-merge-that-conflicts
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T23:58:47Z

## F73 (fix, replaced): MAP2 left its board post stale for hours: seven runs' results went only into the local form (sent at done), the post on the Artifact showed none of them until the owner asked; resume had printed lesson K4 (a post changed only locally is not on the board) at turn 1
scope: project
enforced_by: review
theme: stale board copy
quote: Umm, why haven't you updated the artifact at all ?????????
source: MAP2 (2026-12-01)
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T22:32:02Z

## F74 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map2-agents-judg
scope: project
enforced_by: review
theme: stale board copy
source: map2-agents-judge-the-map-a-blind-a-b-test-ma
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T22:59:36Z

## F75 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl16-the-board-t
scope: project
enforced_by: review
theme: stale board copy
source: cl16-the-board-travels-in-git-always-current
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T21:54:18Z

## F76 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g2-re-test-by-go
scope: project
enforced_by: review
theme: stale board copy
source: g2-re-test-by-goal-board-data-and-green-mai
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T21:54:46Z

## F78 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map2-agents-judg
scope: project
enforced_by: review
theme: stale board copy
source: map2-agents-judge-the-map-a-blind-a-b-test-ma
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-01T23:48:17Z

## F80 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl81-a-part-is-r
scope: project
enforced_by: review
theme: stale board copy
source: cl81-a-part-is-refused-only-for-work-it-took
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-02T01:00:18Z

## F81 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl85-a-suite-red
scope: project
enforced_by: review
theme: stale board copy
source: cl85-a-suite-red-on-main-becomes-a-step-at-on
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-02T01:02:26Z

## F82 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl82-the-local-o
scope: project
enforced_by: review
theme: stale board copy
source: cl82-the-local-orchestrator-leads-cli-include
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-02T01:04:25Z

## F53 (fix, replaced): the trunk moved since you started and merging it conflicts in .board/map-added.json: merge it yourself (`git fetch origin main && git merge --no-edit origin/main`), resolve, rerun the tests, then done
scope: project
enforced_by: review
theme: conflict with the trunk
source: cl90-web-sync-reads-the-versions-artifactdata
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F47
created_at: 2026-11-30T02:59:24Z

## F57 (fix, replaced): the trunk moved since you started and merging it conflicts in .board/map-added.json: merge it yourself (`git fetch origin main && git merge --no-edit origin/main`), resolve, rerun the tests, then done
scope: project
enforced_by: review
theme: conflict with the trunk
source: m13-every-hook-reads-the-orchestrator-role-o
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F47
created_at: 2026-11-30T03:19:38Z

## F59 (fix, replaced): the trunk moved since you started and merging it conflicts in .board/memory/ledger.md: merge it yourself (`git fetch origin main && git merge --no-edit origin/main`), resolve, rerun the tests, then do
scope: project
enforced_by: review
theme: conflict with the trunk
source: map1-run-water-through-the-map-kit-py-map-flo
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F47
created_at: 2026-11-30T03:10:40Z

## F61 (fix, replaced): the trunk moved since you started and merging it conflicts in .board/map-added.json .board/memory/ledger.md: merge it yourself (`git fetch origin main && git merge --no-edit origin/main`), resolve, re
scope: project
enforced_by: review
theme: conflict with the trunk
source: m15-an-error-a-session-starts-from-is-said-a
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F47
created_at: 2026-11-30T03:34:39Z

## F64 (fix, replaced): the trunk moved since you started and merging it conflicts in .board/map-added.json: merge it yourself (`git fetch origin main && git merge --no-edit origin/main`), resolve, rerun the tests, then done
scope: project
enforced_by: review
theme: conflict with the trunk
source: m16-the-orchestrator-s-repeated-errors-becom
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F47
created_at: 2026-11-30T03:23:17Z

## F65 (fix, replaced): the trunk moved since you started and merging it conflicts in .board/map-added.json: merge it yourself (`git fetch origin main && git merge --no-edit origin/main`), resolve, rerun the tests, then done
scope: project
enforced_by: review
theme: conflict with the trunk
source: cl82-the-local-orchestrator-leads-cli-include
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F47
created_at: 2026-11-30T03:09:31Z

## F25 (fix, replaced): M5 cut the orchestrator's repeat resume; nobody extended it to parts, which still read their task twice
scope: project
enforced_by: review
theme: literal-task-not-intent
source: CL77
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F24
created_at: 2026-11-27T09:15:14Z

## F26 (fix, replaced): CL71 fixed generated files and land, not done's must-merge-main rule (same goal)
scope: project
enforced_by: review
theme: literal-task-not-intent
source: CL78
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F24
created_at: 2026-11-27T09:15:14Z

## F66 (fix, replaced): intent: no stress test failed under breaks (revert): a stress test that passes on the broken work tests nothing he meant; still passing: test_stress_I1_many_entries_both_sides_and_a_code_change_that_m
scope: project
enforced_by: review
theme: conflict with the trunk
source: cl92-a-conflict-only-in-the-ledger-or-the-map
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F24
created_at: 2026-11-30T04:08:59Z

## F77 (fix, replaced): The agents' test of the map (asked 2026-11-26 and 11-27: agents judge it, never the owner) was planned only on 11-30 and ran after MAP1: four days of map steps were checked by link checks, never by an agent using the map, the test that would have caught the neighbourhood map
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: So why wasn't the map built that way, when that was explicitly my goal ?
source: M1, M3, MAP1 (found by MAP2, 2026-12-01)
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F24
created_at: 2026-12-01T21:20:02Z

## F79 (fix, replaced): MAP2 ran the wrong test three times before the owner steered it: 6 easy questions any model answers without a map (Sonnet 21/23 with no map; 1.3M tokens), list questions passed at 7 of 8 (not one check per item), then his 12 questions asked after the fact, which point at the pipe themselves (Haiku 71/72 with no map; 12.5M tokens) instead of his original tasks before anything went wrong
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: The whole point is to avoid having to ask such questions, right ?
source: MAP2 (2026-12-01)
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F24
created_at: 2026-12-01T21:20:02Z

## F83 (fix, replaced): intent: no case marked [goal]: one case tests his goal itself on real data (the live board, this repo, Harmonize or the French repo; an agent doing one of his real tasks when the step is for agents),
scope: project
enforced_by: review
theme: conflict with the trunk
source: cl83-the-save-names-a-conflict-marked-file-ev
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F24
created_at: 2026-12-02T01:05:07Z

## F28 (fix, replaced): Orchestrator 4 overwrote CL60 and CL61 real_project (both BROKEN ON HARMONIZE) with a lighter no-regression run; restored after
scope: project
enforced_by: review
theme: orchestrator-error
source: CL76
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:15:15Z

## F29 (fix, replaced): Orchestrator 4 answered the owner's M-line question meant for the Antigravity orchestrator and marked it read; undone
scope: project
enforced_by: review
theme: orchestrator-error
source: CL66
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:15:15Z

## F30 (fix, replaced): Orchestrator 4 never wrote the review-scope step it proposed; owner assumed it existed
scope: project
enforced_by: review
theme: orchestrator-error
source: CL75
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:15:16Z

## F31 (fix, replaced): Orchestrator 4 started orchestrator 5 without source_url: no checkout, could not land anything
scope: project
enforced_by: review
theme: orchestrator-error
source: handover.py
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:15:16Z

## F32 (fix, replaced): Orchestrator 4 created a duplicate post id (cl78-...-a) by updating a wrong id; marked removed
scope: project
enforced_by: review
theme: orchestrator-error
source: board_cli
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:15:16Z

## F44 (fix, replaced): Orchestrator 4 found the ledger dropping repeats and only mentioned it; owner had to ask for the step (CL80). Same pattern as the 'good gap' remark of 03:24
scope: project
enforced_by: review
theme: orchestrator-error
source: orchestrator 4 mentioned-not-added CL80
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:27:47Z

## F45 (fix, replaced): Orchestrator 4 created stray duplicate posts twice (cl78-...-a, cl80-...-second) by updating a guessed id instead of the one step new returned
scope: project
enforced_by: review
theme: orchestrator-error
source: orchestrator 4 stray ids
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F27
created_at: 2026-11-27T09:27:47Z

## F85 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post em1-a-memory-ent
scope: project
enforced_by: open
theme: stale board copy
source: em1-a-memory-entry-is-closed-only-by-a-check
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-02T01:48:44Z

## F86 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl67-the-orchest
scope: project
enforced_by: review
theme: stale board copy
source: cl67-the-orchestrator-s-push-never-sends-the
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: em5-the-nine-repeated-themes-each-get-a-chec
replaced_by: F51
created_at: 2026-12-02T01:42:01Z

## F87 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post m19-any-role-s-c
scope: project
enforced_by: open
theme: stale board copy
source: m19-any-role-s-correction-is-logged-and-foun
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
replaced_by: F51
created_at: 2026-12-02T02:32:18Z

## F84 (fix, replaced): the trunk moved since you started and your check fails merged with it (exit 1): assertIn("still passes after breaks", r.get("error", "")) ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
scope: project
enforced_by: open
theme: branch behind the trunk
source: em1-a-memory-entry-is-closed-only-by-a-check
because: EM2: one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 ends the must-merge-main loop: their tests fail when one comes back
replaced_by: F47
created_at: 2026-12-02T01:48:44Z

## O42 (observation, replaced): The owner corrected the orchestrator: "why do I"
scope: project
enforced_by: review
theme: orchestrator-error
quote: Ok, so fix all of that. How many parts, what priority, what is the inferred, extrapolated, extended goal of each, etc. why do I even need to tell you this ?
source: session 4fb1fc6c-83f5-5dbd-b544-2d54e7220a15
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T01:13:27Z

## O43 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>`
scope: project
enforced_by: review
theme: token-waste
source: session 4fb1fc6c-83f5-5dbd-b544-2d54e7220a15
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T01:20:36Z

## O44 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_em1_enforced_memory tests.tes`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: open
theme: token-waste
source: session e6c1c908-859f-5a13-b29a-a3f56de3d833
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T01:49:23Z

## O45 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>`
scope: project
enforced_by: open
theme: token-waste
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:19:45Z

## O19-em2 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_em2_ledger_checks`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it
scope: project
enforced_by: open
theme: token-waste
source: session 51c364b1-8206-5f99-911d-1ab94b61b019
because: EM2: one more WASTE line the hook wrote (this session, after the cleanup; it reused the archived id O19): the hook saying it is the check; new ids now skip archived ones and the hook no longer writes a checked theme
replaced_by: O18
created_at: 2026-12-02T02:45:34Z
