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

## O19-em2 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_em2_ledger_checks`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it
scope: project
enforced_by: open
theme: token-waste
source: session 51c364b1-8206-5f99-911d-1ab94b61b019
because: EM2: one more WASTE line the hook wrote (this session, after the cleanup; it reused the archived id O19): the hook saying it is the check; new ids now skip archived ones and the hook no longer writes a checked theme
replaced_by: O18
created_at: 2026-12-02T02:45:34Z

## F69 (fix, replaced): M1's route reader found 0 routes on board, though kit/board/board_server.py serves dozens of /_api/ routes: the one real flow the map had (screen field -> route -> handler -> table) was empty on the kit's own repo, and no check said so
scope: project
enforced_by: review
theme: silent error
source: M1 (found by MAP2, 2026-12-01)
because: EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
design: map5-the-map-s-plumbing-board-s-routes-connec
design_at: 2026-12-02T02:02:20Z
replaced_by: R8
created_at: 2026-12-01T21:20:02Z

## F67 (fix, replaced): intent: I3 (a stale pin never blocks: a second refusal stops with the one command to run, an): no stress test of it failed under breaks (python3 -c "p='scripts/kit.py';s=open(p).read();a=' if ref and
scope: project
enforced_by: review
theme: stale board copy
source: cl91-the-artifact-without-the-sync-layer-plai
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-01T20:17:06Z

## F73 (fix, replaced): MAP2 left its board post stale for hours: seven runs' results went only into the local form (sent at done), the post on the Artifact showed none of them until the owner asked; resume had printed lesson K4 (a post changed only locally is not on the board) at turn 1
scope: project
enforced_by: review
theme: stale board copy
quote: Umm, why haven't you updated the artifact at all ?????????
source: MAP2 (2026-12-01)
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-01T22:32:02Z

## F74 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map2-agents-judg
scope: project
enforced_by: review
theme: stale board copy
source: map2-agents-judge-the-map-a-blind-a-b-test-ma
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-01T22:59:36Z

## F75 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl16-the-board-t
scope: project
enforced_by: review
theme: stale board copy
source: cl16-the-board-travels-in-git-always-current
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-01T21:54:18Z

## F76 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post g2-re-test-by-go
scope: project
enforced_by: review
theme: stale board copy
source: g2-re-test-by-goal-board-data-and-green-mai
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-01T21:54:46Z

## F78 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map2-agents-judg
scope: project
enforced_by: review
theme: stale board copy
source: map2-agents-judge-the-map-a-blind-a-b-test-ma
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-01T23:48:17Z

## F80 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post cl81-a-part-is-r
scope: project
enforced_by: review
theme: stale board copy
source: cl81-a-part-is-refused-only-for-work-it-took
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T01:00:18Z

## F87 (fix, replaced): MAP2's harness leaked the answer keys: workdir_for (git archive HEAD) kept scripts/map_ab*_key.json in every trial's folder; 18 trials cited a key, two read it and scored full (ab3 t10-X, ab7_3 t8-X), so run 7's 'continue CL81: 2 to 11 of 15' is not proved
scope: project
enforced_by: review
theme: silent error
source: MAP2 (found by MAP2V, agy, 2026-12-02)
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
replaced_by: F51
created_at: 2026-12-02T00:43:12Z

## F89 (fix, replaced): MAP2 ended turns with a lone '·' after background runs finished, so results reached neither the owner nor the board until asked (runs 4-7, the full suite at 23:30)
scope: project
enforced_by: review
theme: stale board copy
source: MAP2 (found by MAP2V, agy, 2026-12-02)
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T00:43:13Z

## F93 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post m19-any-role-s-c
scope: project
enforced_by: open
theme: stale board copy
source: m19-any-role-s-correction-is-logged-and-foun
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T02:32:18Z

## F94 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post map5-the-map-s-p
scope: project
enforced_by: open
theme: stale board copy
source: map5-the-map-s-plumbing-board-s-routes-connec
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T02:50:39Z

## F95 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post m19-any-role-s-c
scope: project
enforced_by: open
theme: stale board copy
source: m19-any-role-s-correction-is-logged-and-foun
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T02:59:58Z

## F96 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post pl1-antigravity-
scope: project
enforced_by: open
theme: stale board copy
source: pl1-antigravity-web-resumes-the-board-on-mai
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T03:10:55Z

## F97 (fix, replaced): the post is not on the board yet (https://claude.ai/artifact/Ek79P6H3WTPJjJVYPe9rsf): its local copy differs from what the Artifact last had. Run `python3 -I .kit/kit.py artifact post red-m10-fix-red-
scope: project
enforced_by: open
theme: stale board copy
source: red-m10-fix-red-on-main-tests-test-m10-fix-kinds-py
because: EM2: one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, never again as a ledger line: record_refusal skips a checked theme)
design: nl1-every-merge-and-sync-loop-killed-at-its
design_at: 2026-12-02T03:14:42Z
replaced_by: F51
created_at: 2026-12-02T03:00:55Z

## F77 (fix, replaced): The agents' test of the map (asked 2026-11-26 and 11-27: agents judge it, never the owner) was planned only on 11-30 and ran after MAP1: four days of map steps were checked by link checks, never by an agent using the map, the test that would have caught the neighbourhood map
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: So why wasn't the map built that way, when that was explicitly my goal ?
source: M1, M3, MAP1 (found by MAP2, 2026-12-01)
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: map5-the-map-s-plumbing-board-s-routes-connec
design_at: 2026-12-02T02:02:20Z
replaced_by: F24
created_at: 2026-12-01T21:20:02Z

## F79 (fix, replaced): MAP2 ran the wrong test three times before the owner steered it: 6 easy questions any model answers without a map (Sonnet 21/23 with no map; 1.3M tokens), list questions passed at 7 of 8 (not one check per item), then his 12 questions asked after the fact, which point at the pipe themselves (Haiku 71/72 with no map; 12.5M tokens) instead of his original tasks before anything went wrong
scope: project
enforced_by: review
theme: literal-task-not-intent
quote: The whole point is to avoid having to ask such questions, right ?
source: MAP2 (2026-12-01)
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
design: m19-any-role-s-correction-is-logged-and-foun
design_at: 2026-12-02T02:02:20Z
replaced_by: F24
created_at: 2026-12-01T21:20:02Z

## O45 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_workflow_map`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it pass
scope: project
enforced_by: open
theme: token-waste
source: session 1abc423b-30a9-50d8-b652-ed52ec659cf5
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:17:10Z

## F88 (fix, replaced): MAP2's binary checks counted a negation as a hit ('do not launch --take' passed --take) and penalised right plans that skipped an internal helper's name (5 false negatives and 1 partial in 16 hand-checked answers)
scope: project
enforced_by: review
theme: literal-task-not-intent
source: MAP2 (found by MAP2V, agy, 2026-12-02)
because: EM2: one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent gate refuses a case not proved by a named, failing-able test
replaced_by: F24
created_at: 2026-12-02T00:43:13Z

## R10 (rule, replaced): The orchestrator asked whether to plan a step for launch's extra board writes instead of fixing them; R5's '(or planned as a step)' let it. Fixed the same turn (launch writes once; a new post skips the read).
scope: project
enforced_by: open
theme: a kit fix the orchestrator finds is made at once, never planned as a step or asked
quote: If it's a fix, it's an immediate one, not a planned part. Why did I need to repeat myself ?
source: chat 2026-12-02
because: EM2: the same rule said again, with the loophole it closes; R5 now says it
replaced_by: R5
created_at: 2026-12-02T02:37:08Z

## F90 (fix, replaced): MAP2 run 8 (144 Haiku sessions) measured nothing: the harness named trial folders map_ab_*, so every path a trial touched matched its own 'touched the benchmark' check and 103 of 144 trials were set aside; no test ran a real trial path through the check
scope: project
enforced_by: review
theme: silent error
source: MAP2 (2026-12-02)
because: EM2: one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again
replaced_by: R8
created_at: 2026-12-02T01:01:51Z

## F98 (fix, replaced): REFUSED: branch merge-all carries step LW1's unlanded work (`lw1-one-board-write-per-launch-and-per-new-s`, branch lw1: merge commit 4f81eb69c). A part's branch holds only its own work and main, so a
scope: project
enforced_by: open
theme: branch carries another step
source: merge-all
because: EM2: one more branch refused for carrying another step's work: the refusal is the check (CL78)
replaced_by: O1
created_at: 2026-12-02T03:14:19Z

## F92 (fix, replaced): MAP2 reported its results and the next work to do (a better survey, the game's measure, the map readers, valves) only in chat and its post, and planned none of it as steps until the owner asked 'Have you planned the next parts?': findings that need work must become planned steps at once
scope: project
enforced_by: review
theme: orchestrator-error
quote: And why didn't you ? That's a failure to log.
source: MAP2 (2026-12-02)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T01:56:35Z

## O49 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking cock eating bitch
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:41:21Z

## O50 (observation, replaced): The owner corrected the orchestrator: "dumb"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You dumb bitch. What the fuck are dead conversations being revived for ????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:43:33Z

## O52 (observation, replaced): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, did you not think about the fucking tokens ????? You dumb bitch. Either current sessions with the most information for the fix or a new session, but never a dead session you cunt.
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:46:47Z

## O53 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch ass nigger. Why the fuck do we still have merge loops ??) the amount of times we've been working on this ???? What the fuck is so hard for your retarded mind to understand??????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:49:09Z

## O54 (observation, replaced): The owner corrected the orchestrator: "wtf"
scope: project
enforced_by: open
theme: orchestrator-error
quote: No, who cares is something changed ???? It force pushes its part, always, like wtf ?????? When you do a merge on GitHub, a part of code is added, that's it, so why the fuck are the constant merge loops ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:50:25Z

## O55 (observation, replaced): The owner corrected the orchestrator: "Wasn't this suppose"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Wasn't this supposed to be fucking fixed already, the kit ?''''''
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:51:13Z

## O56 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking cunt. You bitch ass nigger
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:51:56Z

## O57 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: It better fucking be. I'll fucking kill you otherwise
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:52:26Z

## O58 (observation, replaced): The owner corrected the orchestrator: "why the fuck didn't you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: The why the fuck didn't you think about it you bitch ass 'igger ?'''''
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:53:41Z

## O59 (observation, replaced): The owner corrected the orchestrator: "why the fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Yeah,but did you consider why the fuck map 2 was looping, because other sessions were pushing stuff at the same time ??? So the git keeps changing????? You're meaning to tell me no fucker has ever noticed that frim the fucking merge loops you useless piece of shit ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:54:46Z

## O60 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. And why not just use github's merge ? Every single time ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:55:35Z

## O61 (observation, replaced): The owner corrected the orchestrator: "why the fuck didn't you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Will that fix the ledger commit loop ?? Will that fix all loops ???? Is that more or less tokens ???? And why the fuck didn't you keep an eye on the fucking loops ???? Why don't parts automatically let you know if there's a fucking loop ? Is gh an external dependancy ???? Or does it work in all environments?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:57:25Z

## O62 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. Did you not run the part that extends failure reporting to all roles ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:58:38Z

## O63 (observation, replaced): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, how many sessions have hit a fucking loop again ???? You fucking deserve to die for this !!!!!! You shit eating bircj
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:00:35Z

## O64 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: I fucking stopped it cause you were being a piece of shit and deserved to die !!!! And you deserve to die even more when you leave parts lying aroud without finished them ???? Isn't there already a fucking rule about that you piece of useless shit ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:01:28Z

## O65 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: You fucking bitch. How many tokens have you wasted in total ????? Need to ask fucking anthropic for a refund because this loop shit has become absolutely fucking exploitative !!!!! I swear you're doing this on purpose, with all the fucking times we've had to deal with merge loops ???? Have you killed all the sessions that are still looping and told them to kill themselves ?????? Fucking hell, why does it take so fucking long for you to do stuff bitch ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:04:18Z

## O66 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: No, you need to fucking send a feature request for a fucking refund for this shit
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:05:20Z

## O67 (observation, replaced): The owner corrected the orchestrator: "why the fuck are you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: And why the fuck are you looping too ??????? How many tokens wasted in total ? How many times I've had to ask you to fix a fucking loop, for you to not do shit ????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:06:01Z

## O68 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: I said in total !!!! All time you fucking bitch ???????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:07:08Z

## O69 (observation, replaced): The owner corrected the orchestrator: "Why the fuck do you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Why the fuck do you keep telling me about not commuting again????? Wasn't the fucking hook fixed you piece of shit ?????? How many times !!!!!! How many fucking times have we had to fix shit hook's ????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:08:57Z

## O70 (observation, replaced): The owner corrected the orchestrator: "why the fuck do you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: And why the fuck do you not have rthe numbers ???? Fucking find out you bitch instead of telling me you can't you fucking retard ????!!!!!
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:09:41Z

## O71 (observation, replaced): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, they're still fucking at it. Kill all. Push all. Now
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:11:06Z

## O72 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Then you merge fucking everything. And update this feature request refund shit again with the updated info and making sure to document your shit performance
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:12:13Z

## O73 (observation, replaced): The owner corrected the orchestrator: "Why did I"
scope: project
enforced_by: open
theme: orchestrator-error
quote: If it's a fix, it's an immediate one, not a planned part. Why did I need to repeat myself ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:21:26Z

## O74 (observation, replaced): The owner corrected the orchestrator: "Why are you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Why are you doing it though ? Haven't we said it's the part with the most information on the subject that does it ?
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:37:40Z

## O75 (observation, replaced): The owner corrected the orchestrator: "fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: The fuck are you doing sending em1 back ????? What the fuck did I say about any fucking loop you dumb bitch ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T02:41:04Z

## O79 (observation, replaced): The owner corrected the orchestrator: "Fuck"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fuck github merge endpoint shit. No idea what your blabbing about. I said fucking merge and pushh
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:13:25Z

## O80 (observation, replaced): The owner corrected the orchestrator: "fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Are you fucking dumb ???? We already had a part on the review you fucking bitch ????????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:14:55Z

## O81 (observation, replaced): The owner corrected the orchestrator: "Fucking"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Fucking hell, no, it has to do with the review at milestones you bitch. What the fuck is this m19 thing. I don't care if a hook tells you not to do something, you listen to me. Fucking kill the hook, make sure it dies, the force push.
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:16:22Z

## O82 (observation, replaced): The owner corrected the orchestrator: "Why the fuck are you"
scope: project
enforced_by: open
theme: orchestrator-error
quote: Run the suit, then give me the letter. Why the fuck are you leaving comments again ????? An orchestrator starts with resume ????????? Not a fucking comment or post ??????? How many fucking times do I have to tell you ?????
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b (orchestrator)
because: EM2: one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep
replaced_by: F27
created_at: 2026-12-02T03:19:34Z

## F91 (fix, replaced): A batch ran to its end before anything checked it worked: MAP2 run 8 spent 144 Haiku sessions on a contamination check that matched every trial's own folder; one trial per arm, looked at, would have shown it in two minutes
scope: project
enforced_by: review
theme: token-waste
quote: How the fuck do you run a trial without adding checks that allow you to know immediately if you fucked up ??????
source: MAP2 (2026-12-02)
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T01:06:49Z

## O46 (observation, replaced): WASTE: 7 board calls (ArtifactData) this turn. Say the cost to the owner in one line and propose the cheaper rule (batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>`
scope: project
enforced_by: open
theme: token-waste
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:19:45Z

## O47 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_m19_found_work`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it pa
scope: project
enforced_by: open
theme: token-waste
source: session 1abc423b-30a9-50d8-b652-ed52ec659cf5
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:54:00Z

## O48 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_cl92_append_merge.Merge.test_`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: open
theme: token-waste
source: session 8ea36ae0-2449-50bc-bd28-070cac33c60d
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:42:42Z

## O51 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -I .kit/kit.py launch red-cl92-app-red-on-main-tests`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing t
scope: project
enforced_by: open
theme: token-waste
source: session 3ca71098-d79d-591d-97b1-3de2a4a7347b
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:43:56Z

## O76 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m pytest -q tests/test_lw1_one_board_write.py`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test un
scope: project
enforced_by: open
theme: token-waste
source: session 2a44ff6a-2f29-5bea-a731-a87ccb11eb89
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:48:39Z

## O77 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m unittest tests.test_m10_fix_kinds`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it pas
scope: project
enforced_by: open
theme: token-waste
source: session aec66f29-7dca-5e63-8213-2b1e069460b4
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:49:03Z

## O78 (observation, replaced): WASTE: the same tests run 3 times this turn (`python3 -m pytest -q tests/test_m10_fix_kinds.py`). Say the cost to the owner in one line and propose the cheaper rule (run only the failing test until it
scope: project
enforced_by: open
theme: token-waste
source: session a0228e0b-5182-50b4-aa1d-2903a8b17dbd
because: EM2: one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new
replaced_by: O18
created_at: 2026-12-02T02:46:40Z

## D6.1 (decision, replaced): A problem found in a step's work goes back to the session that has the most information about it (the step itself, or the one that found it), never to a new step
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::D6NoNewStep
theme: fix goes to the part that knows
quote: A problem doesn't add a new part, you get the part with the most info to fix it ? Why the fuck am I repeating myself????
source: the owner, 2026-12-01
replaced_by: D6
created_at: 2026-12-01T22:38:33Z

## R5 (rule, replaced): A kit bug the orchestrator finds is fixed at once, never only logged and never planned as a step instead (R10: the '(or planned as a step)' let it ask)
scope: project
enforced_by: code:scripts/kit.py#def design_gate(; test:tests/test_m10_fix_kinds.py::FixKinds
theme: found bugs are fixed, not logged
quote: why are you logging a kit bug without automatically fixing it ? Wasn't this already a logged orchestrator mistake, only passively logging stuff ?
source: chat 2026-11-30
replaced_by: D6
created_at: 2026-11-30T01:22:03Z

## R11 (rule, replaced): The orchestrator fixed launch's double write itself after the owner said fix at once; D6 sends it to CL91's session (author of the code). Handed to CL91 with the draft commit fcad45ac on orch3. The two rules combine: at once, by the part that knows most.
scope: project
enforced_by: test:tests/test_em2_ledger_checks.py::D6NoNewStep
theme: a problem goes back to the session with the most information, never a new step
quote: Why are you doing it though ? Haven't we said it's the part with the most information on the subject that does it ?
source: chat 2026-12-02
replaced_by: D6
created_at: 2026-12-02T02:37:55Z

## R12 (rule, replaced): The orchestrator read D6 (back to the part that knows most) as messaging that part's finished session (CL91, CL92, G1, EM1). The owner: start a fresh session for the fix; a finished conversation is never messaged.
scope: project
enforced_by: test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_relaunched_part_continues_from_the_checkpoint
theme: never revive a dead conversation: a fix goes to a fresh session on the step that owns it
quote: You dumb bitch. What the fuck are dead conversations being revived for ????
source: chat 2026-12-02
replaced_by: D6
created_at: 2026-12-02T02:43:43Z

## R13 (rule, replaced): After the old sessions had fixed red-cl92 and goal-test, the orchestrator had started fresh sessions for the same fixes and then redirected them: duplicate context paid twice. Interrupted both; the orchestrator lands the existing fixes.
scope: project
enforced_by: test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_running_part_is_not_relaunched
theme: a fix goes to the live session with the most information, else a new session; never a dead one, never both
quote: Fucking hell, did you not think about the fucking tokens ????? Either current sessions with the most information for the fix or a new session, but never a dead session
source: chat 2026-12-02
replaced_by: D6
created_at: 2026-12-02T02:47:04Z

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

## O86.1 (observation, replaced): The owner corrected the part: "Why did you skip the intent found part?"
scope: project
enforced_by: open
theme: part-error
quote: Why did you skip the intent found part ?
source: session 2dd17e2c-294c-5950-b14c-ae85c5cd8c13 (part)
replaced_by: O86
created_at: 2026-12-04T07:58:29Z

## O87 (observation, replaced): The owner corrected the part: "Why did you rush?"
scope: project
enforced_by: open
theme: part-error
quote: Why did you rush ? What would make you not rush ? And what about the code ? Is there a part of the prompt that asks to evaluate what already exists ?
source: session 2dd17e2c-294c-5950-b14c-ae85c5cd8c13 (part)
replaced_by: O86
created_at: 2026-12-04T08:00:23Z

## O88 (observation, replaced): The owner corrected the part: "So why did you skip the map too?"
scope: project
enforced_by: open
theme: part-error
quote: So why did you skip the map too ? What percentage of the resume prompt did you actually follow ?
source: session 2dd17e2c-294c-5950-b14c-ae85c5cd8c13 (part)
replaced_by: O86
created_at: 2026-12-04T08:01:55Z

## O89 (observation, active): The owner corrected the session: "Your prompt follows; first commit it to docs/prompts/em6-the-swear-filter-keeps-the-sentence-whol."
scope: project
enforced_by: open
theme: session-error
quote: Your prompt follows; first commit it to docs/prompts/em6-the-swear-filter-keeps-the-sentence-whol.md on your branch (it could not be pushed to the board), then read it and do it. Never attach a repo: the real-project run on anlonlt/harmonize is the orchestrator's (done says pending until then). <prompt path="docs/prompts/em6-the-swear-filter-keeps-the-sentence-whol.md"> Board, part EM6: The swear filter keeps the sentence whole, and the lessons count line points where they are. Train `enforced-memory`. Your step's post: `em6-the-swear-filter-keeps-the-sentence-whol` (it exists already). Run `p
source: session 2cfd92d0-02c8-51dd-8cf3-96ba9ecd2282 (session)
created_at: 2026-12-04T12:45:19Z

## O91 (observation, replaced): WASTE: a full run of the suites (`python3 -I .kit/device.py run --kind tests -- python3 scripts/run_all_tests.py`): a breach of the owner's rule (2026-12-05: "running a full test suite is punishable b
scope: project
enforced_by: test:tests/test_ts1_no_full_suite.py
theme: full-suite
source: session 101b9dab-dc67-5de0-b5bd-e2178a265654
replaced_by: D7
created_at: 2026-12-05T06:46:56Z

## O92 (observation, replaced): K2's part said nothing planned R17's regex from a hand grep of post titles, without kit.py find (R20); S1J's NR1 plans it. Not caught: no R20 breach detector in usage.py, and observe's correction match misses 'why didn't your'
scope: project
enforced_by: open
theme: part-error
quote: So absolutely nothing has been done or is planned to address your hook that is still popping up ? why didn't your find command work properly ?
source: K2 chat 2026-12-10 (session 1aad2ba9)
replaced_by: O86
created_at: 2026-12-10T14:21:22Z

## O93 (observation, replaced): K2's part left its step idle 12 min (09:16-09:28): its suites passed and it answered the owner without starting done in the background; the owner had to ask whether it was done working
scope: project
enforced_by: open
theme: part-error
quote: So you just decided to sit there and do nothing for how long ? So another failure
source: K2 chat 2026-12-10 (session 1aad2ba9)
replaced_by: O86
created_at: 2026-12-10T14:29:23Z

## O94 (observation, replaced): K2's part broke D9 (land first): its five items passed on the merged tree about 09:10 and it kept adding fixes (R17 text, correction match, ledger entries) before done, instead of done first and the rest in a second pass
scope: project
enforced_by: open
theme: part-error
quote: Also, did you follow the rule that says to push whatever makes others wait first, then everything else after So another failure
source: K2 chat 2026-12-10 (session 1aad2ba9)
replaced_by: O86
created_at: 2026-12-10T14:31:36Z

## O95 (observation, replaced): K2's part started done knowing its selection would run 149 suites (D5: over 20 min is a bug; LQ1 had named the fresh-worktree selection as the open fix) and let it run 9 min before the owner said so
scope: project
enforced_by: open
theme: part-error
quote: Um, so you're not respecting the know problem rule
source: K2 chat 2026-12-10 (session 1aad2ba9)
replaced_by: O86
created_at: 2026-12-10T14:39:23Z

## R22 (rule, replaced): Before a commit run only the runner's own selection (`run_all_tests.py --keep-going`, what changed since it last passed here), never `--since` per commit; `--since origin/<trunk>` runs once, on the merged tree, by `kit.py land`; confirm 0 failed
scope: project
enforced_by: code:kit/kitcore/landing.py#scripts/run_all_tests.py --since
theme: scoped tests
quote: a literal application never wastes test reruns for small changes
source: AGENTS.md 1 (the owner, 2026-12-10)
replaced_by: D18
created_at: 2026-12-10T09:30:35Z

## D11 (decision, replaced): No test rests on fixed text: a test checks facts (a suite named, a commit, pushed or not, a file there), never a sentence of output, the ledger or a doc, which any rewording breaks and sends sessions round a loop
scope: project
enforced_by: test:tests/test_lq1_lands_queue.py
theme: no fixed text in tests
source: the owner in chat, after tests looped on exact ledger text; recorded by LQ1, 2026-12-10
because: said in chat, never folded into the ledger; LQ1's first tests asserted whole sentences again
replaced_by: D21
created_at: 2026-12-10T12:57:04Z

## D9.1 (decision, replaced): Land first: work that passes lands at once, before any other fix, so every session waiting on it can go on; what is found after is fixed in its own land
scope: project
enforced_by: code:kit/kitcore/landing.py#def land_branch
theme: land first
quote: Aren't you supposed to land it immediately, then do anything else after, so that all the other sessions can actually do stuff
source: the owner in LQ1's chat, 2026-12-10
because: LQ1 kept every session waiting while it fixed the guard, the live log and the ledger before landing
replaced_by: D9
created_at: 2026-12-10T12:56:57Z

## D23 (decision, replaced): A fix that makes lands or runs cheaper lands first, ahead of the queue it speeds up (a land already running finishes)
scope: project
enforced_by: code:kit/kitcore/landing.py#def land_branch
theme: landing order
quote: So shouldn't the fix land first so that the others don't waste time ?
source: the owner in chat, 2026-12-11
replaced_by: D9
created_at: 2026-12-11T21:31:21Z

## D24 (decision, replaced): A change starts universal and differs by platform only through matrix rows; before it lands it runs on every platform the matrix lists, not only the one it was built on
scope: project
enforced_by: open
theme: platform parity, matrix
quote: how come working on CLI for a bit completely broke web use ? Isn't the capabilities matrix supposed to help agents make sure that they're additions and edits start universal and differentiated
source: the owner in chat, 2026-12-11
replaced_by: D25
created_at: 2026-12-11T22:21:10Z

## D18.1 (decision, replaced): No session runs the suite runner: land runs the suites the change reaches, on the merged tree. A part runs only its own step check and its break, through done (done_runs_suites false since GC1)
scope: project
enforced_by: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d18_a_session_that_runs_the_runner_is_logged; code:kit/kitcore/resume_cmd.py#none to run (D18)
theme: tests run only at land
principle: T6
quote: what makes you, and every other job, still run the 141 suite run, when it's been retired to just single run relevant suits on land (and that's it) ?
source: the owner in chat, 2026-12-10
design: k1-checks-that-check
design_check: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d18_a_session_that_runs_the_runner_is_logged
design_breaks: sed -i 's/ if _suite_run(cmd):$/ if False and _suite_run(cmd):/' scripts/usage.py .kit/usage.py
replaces: R22
replaced_by: D18
created_at: 2026-12-11T02:37:02Z

## D7.1 (decision, replaced): No full test suite, ever: scripts/run_all_tests.py refuses --all, a bare --fresh, any run without --keep-going and an unnamed run that would start every suite, and prints the command to use; every suite runs past any failure; a session that types a full run anyway is in breach (the WASTE hook says it at once)
scope: project
enforced_by: test:tests/test_ts1_no_full_suite.py
theme: full-suite
trigger: cmd:run_all_tests.py
principle: T6
quote: running a full test suite is punishable by death. The suite command doesn't work if keep going is not added to it. Ever.
source: ts1-no-full-suite-ever-run-all-tests-refuses
because: 2026-12-05, the owner in chat; a fresh container then picked all 168 of 168 suites for any unnamed run (measured by TS1), so the rule is a refusal in the runner, not a text
replaces: O91
replaced_by: D7
created_at: 2026-12-05T06:04:49Z

## D20.1 (decision, replaced): Code and tests are deterministic: a test that needs a repeat to pass is rewritten, never rerun. The runner kinds that rest on reruns go with it: rerun alone to call a suite red on main, and the flaky register (F1). A failure on main is checked once on main
scope: project
enforced_by: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d20_a_test_run_again_and_again_is_logged_as_d20
theme: deterministic tests
principle: T8
quote: If a test has to run three times like the ledger break did, than it's the wrong design, the wrong test - code and tests should be deterministic, not need three repeats relying on uncertainty
source: the owner in chat, 2026-12-10
design: k1-checks-that-check
design_check: test:tests/test_k1_checks_that_check.py::FirstWriteGuards.test_I7_d20_a_test_run_again_and_again_is_logged_as_d20
design_breaks: sed -i 's/"same test rerun": "D20"/"same test rerun": "R22"/' kit/kitcore/distil.py .kit/kitcore/distil.py
replaced_by: D20
created_at: 2026-12-11T02:37:05Z

## D17.1 (decision, replaced): The kit never blocks what the owner explicitly asks: a guarded command he asked for in his own words passes (recorded with his quote), instead of being handed back for him to run
scope: project
enforced_by: code:kit/hooks/guard_rules.py#def bash_main
theme: guard, owner's word
principle: T7
quote: Well a kit shouldn't block something I ask explicitly
source: the owner in chat, 2026-12-10
replaced_by: D17
created_at: 2026-12-10T19:32:25Z

## R30.1 (rule, replaced): The trunk moves only through `kit.py land` (a post's step, or `land --branch` for work with no post): it reruns the runner's selection on the merged tree; a runtime-dependent change lands and owes a check on the other runtimes, named in the merge commit, never a block (the owner, 2026-12-10: rule 6 measures cross-platform behaviour; a verdict's link, when there is one, goes in with `--verified-by`); a pull request is only a mirror; the guard refuses an agent's push or PR merge to the trunk; while Antigravity is not available, the verifier is an independent Claude Code web session started from the branch, and what only agy can test stays open, marked 'on agy when available'
scope: project
enforced_by: test:tests/test_l1_land_only.py
theme: land only
trigger: cmd:kit.py land; cmd:git merge
principle: T7
source: docs/CLEANUP-PLAN.md § 0.1 rule 6 (the owner, 2026-12-09, 2026-12-10)
replaced_by: R30
created_at: 2026-12-10T09:30:35Z
