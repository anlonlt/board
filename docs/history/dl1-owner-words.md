# The owner on suites in `done`, land rerunning only what changed, land starting by itself, parts landing, and D18

Read-only search, 2026-12-12. Sources: the kit-usage chat logs (`origin/kit-usage:chats/*.md`, written below as `chats/<file>:<line>`), board-mirror (`origin/board-mirror:board/posts|comments`), the ledger, git log, and orchestrator 16's transcript (`~/.claude/projects/-home-user-board/203348dd-...jsonl`, cited as `o16.jsonl:<line>`).
Times: a chat log stamps only its start (given in brackets), so a turn's time is that day plus the line. Exact times come from transcripts and post/comment `created_at`.
"Owner" means a human turn. Turns that are an orchestrator's prompt to a part, a review prompt or a `Repo ...` brief were left out.

## Chronological list

| # | Date / time (UTC) | Who | Quote (short) | Where |
|---|---|---|---|---|
| 1 | 2026-11-30 | owner | "a part should never have to redo stuff, just because some cunt forgot to update main" (done runs a part's check on the part's branch) | tests/test_done_runs_part_branch.py:1-2 (docstring; the chat itself is not in kit-usage) |
| 2 | 2026-12-10 (web A1 session, start 06:45) | owner | "definitely change the rule about full suites before commit so that a literal application never wastes test reruns for small changes" | chats/2026-12-10-a4600a60-...md:449 |
| 3 | 2026-12-10 (same) | owner | "didn't you just say suites are run once, on a merged tree during land ?" | chats/2026-12-10-a4600a60-...md:600 |
| 3a | same | web session (answer) | "Running the suites twice: that was my mistake ... `land` runs the same gate again on the merged tree" | chats/2026-12-10-a4600a60-...md:622 |
| 4 | 2026-12-10 (same) | owner | "why are you rerunning tests on merge twice ?" | chats/2026-12-10-a4600a60-...md:780 |
| 5 | 2026-12-10 (same) | owner | "Why were tests rerun so many times ?" | chats/2026-12-10-a4600a60-...md:972 |
| 6 | 2026-12-10 (same) | owner | "Isn't this exactly the merge loop the cleanup plan was supposed to fix ?" (a land retry reruns the full 7-min gate) | chats/2026-12-10-a4600a60-...md:1316 |
| 7 | 2026-12-10 (same) | owner | "Did you not implement a board queue ?" | chats/2026-12-10-a4600a60-...md:1964 |
| 7a | same | web session (answer) | "No. I only described it. Lands taking turns ... with a retry rerunning only what changed, never went into code, the plan, or a job." Then built as LQ1. | chats/2026-12-10-a4600a60-...md:1968 |
| 8 | 2026-12-10 (cli orchestrator, start 09:47) | owner | "Why does a line change make all the suites run ? Didn't we literally just fix this ? And didn't you fix that lands with a queue ?" | chats/2026-12-10-b3be2d5e-...md:552 |
| 9 | 2026-12-10 (LQ1 part, start 11:35) | owner | "So the job that implemented only new and affected tests are run failed ?" | chats/2026-12-10-62a1a5be-...md:137 (duplicate log 80a8df72) |
| 10 | 2026-12-10 (LQ1 part) | owner | "Did you not literally just say you could land without the tests because the relevant ones were already done ?" | chats/2026-12-10-62a1a5be-...md:559 |
| 11 | 2026-12-10 ~12:30 | owner (in K2's chat, relayed by K2) | "Why are things being rerun?" (one job runs the same suites up to 4 times: before commit, done, done reverted, land) | board comment k2-rerun-overlap (board history, 8ca3d20b9); mb-dg1-1530; chats/2026-12-10-62a1a5be-...md:456 |
| 12 | 2026-12-10 (orchestrator 2, start 15:25) | owner | "No, because land still fucking clashes, done still fucking clashes." | chats/2026-12-10-0a88b197-...md:580 |
| 12a | same | orchestrator 2 | "1. `done` runs no tests. It checks only the post and the report, and `land` stays the one gate." This became D13/GC1: done runs no suites. | chats/2026-12-10-0a88b197-...md:591; kit/kitcore/_done.py:303 |
| 13 | 2026-12-10 (orchestrator 2) | owner | "I wouldn't want for example for a job, to end retrying 3 times and end up doing the full suite of tests because every time it tries to land, another job lands" | chats/2026-12-10-0a88b197-...md:852 |
| 14 | 2026-12-10 | owner (D18's source) | "what makes you, and every other job, still run the 141 suite run, when it's been retired to just single run relevant suits on land (and that's it) ?" | .board/memory/ledger.md:606-611 (D18); scripts/usage.py:1524. The chat with this turn is not in kit-usage. |
| 15 | 2026-12-10 (orchestrator 3, start 20:40) | owner | "Done was changed to not run suits anymore, in K1, no ? ... You can refine the rules, sync, and send them to the current sessions." | chats/2026-12-10-3b5e5c57-...md:409; board comment orch3-k1-rules-0257 (D18 refined) |
| 16 | 2026-12-10 (orchestrator 3) | owner | "And how come land knows exactly what tests are relevant?" | chats/2026-12-10-3b5e5c57-...md:441 |
| 17 | 2026-12-10 (orchestrator 3) | owner | "how come sl1 had to run runners twice ?" | chats/2026-12-10-3b5e5c57-...md:937 |
| 18 | 2026-12-11 (orchestrator 12, start 06:37) | owner | "It had noted remaining problems with suites still being done and being wrongly picked, something about -since-when" | chats/2026-12-11-18d4a6bb-...md:70 |
| 19 | 2026-12-11 (orchestrator 12) | owner | "So does each land remove the tests already done by the previous land ?" | chats/2026-12-11-18d4a6bb-...md:551 |
| 20 | 2026-12-11 ~21:19 (orchestrator 12) | owner | "Wasn't there already a fix so lands reuse suites that already passed ? ... based on if a file actually internally changed" (became D22) | chats/2026-12-11-18d4a6bb-...md:561; ledger D22 |
| 21 | 2026-12-11 ~21:55 (orchestrator 12) | owner | "would it be better for done to do all the relevant tests [while] it's still in the agents hands, fix what's needed, then land only does redoes what was fixed before merging ?" | chats/2026-12-11-18d4a6bb-...md:719 |
| 21a | 2026-12-11 21:56 | orchestrator 12 | "Your version is better ... `done`: merges main into the branch, runs the suites the change reaches, and the part fixes failures ... Land: reruns only what changed since then. This reverses your D18, so I filed it as one question post ... It defaults to adopting the change in 24 hours." | chats/2026-12-11-18d4a6bb-...md:722-730; post q-suites-back-in-done-on-the-branch-merged (created 2026-12-11T21:56:40Z) |
| 21b | 2026-12-11 22:15 | orchestrator 12 (hand-over) | "Your question: moving the suites back into `done` is on the board, and adopts by default after 24 hours." / "Owed - Owner question q-suites-back-in-done-on-the-branch-merged (default: adopt, 24 h)" | chats/2026-12-11-18d4a6bb-...md:741; comment orch12-state-2215 |
| 22 | 2026-12-11 (orchestrator 14, start 23:12) | owner | "And what should be next after ? The open question about done to land flow ?" | chats/2026-12-11-b63d5c6f-...md:286 |
| 22a | same | orchestrator 14 | "Next after that is the open question: done runs the suites on the branch merged with main, and land reruns only what changed. I recommend adopting it." | chats/2026-12-11-b63d5c6f-...md:296. The dashboard shows "Next: Suites back in done..." from board-mirror e16301e7c (2026-12-11 23:20 UTC). |
| 22b | same | orchestrator 14 | (on what it depends on) "it depends on LD ... It belongs on the landing train, as the next item after LD rather than a new job." | chats/2026-12-11-b63d5c6f-...md:~302 |
| 23 | 2026-12-11 (orchestrator 14) | owner | "Wasn't there a done per item, that allows parts to land one thing first that holds up every one else, before continuing ?" | chats/2026-12-11-b63d5c6f-...md:315 |
| 24 | 2026-12-11 (orchestrator 14) | owner | "So you should make land relaunch parts on their planned pieces ?" | chats/2026-12-11-b63d5c6f-...md:327 |
| 24a | same | orchestrator 14 | "The better fix is for the part not to stop at all. Its session waits for the land, then carries on ... I added this as item LC1 on LD" | chats/2026-12-11-b63d5c6f-...md:331 |
| 25 | 2026-12-12 early (orchestrator 14) | owner | "Does restarting a land continue from the already passed tests ?" | chats/2026-12-11-b63d5c6f-...md:410 |
| 26 | 2026-12-12 early (orchestrator 14) | owner | "Isn't done literally already a post status ? ... would that essentially make parts not need to send done to orchestrator anymore ?" | chats/2026-12-11-b63d5c6f-...md:692 |
| 26a | same | orchestrator 14 | "Better still, land could start straight from `done`, which the 'suites back in done' question already moves toward" | chats/2026-12-11-b63d5c6f-...md:700 |
| 27 | same | owner | "Does it depend on any planned job ?" | chats/2026-12-11-b63d5c6f-...md:704 |
| 27a | same | orchestrator 14 | "Landing straight from `done` is the open question ... That question waits on LD ... Once LD is on main, the question can be adopted and built as the next item on the landing train." | chats/2026-12-11-b63d5c6f-...md:708 |
| 28 | same | owner | "So that fix should only run 1 test to land, right ? ... It had to redo done because main kept advancing" | chats/2026-12-11-b63d5c6f-...md:746 |
| 28a | same | orchestrator 14 | "On top of it, `done` should run on the branch merged with main, which is the open question." | chats/2026-12-11-b63d5c6f-...md:757 |
| 28b | 2026-12-12 04:30 | orchestrator 14 (hand-over) | "q-suites-back-in-done-on-the-branch-merged: unblocked by LD; recommended adopt." | comment orch14-state-0430 |
| 29 | 2026-12-12 (orchestrator 15, start 04:31; item at 06:45) | owner | "it isn't normal that main is red at every single land. At this point, either the red itself is a failure or done is a failure" | chats/2026-12-12-30977d05-...md:568; comment orch15-red-every-land-0645 (given to LD as an item). Orchestrator 15 never brought up the open question, and its hand-over orch15-state-0705 leaves it out. |
| 30 | 2026-12-12 07:08:42 | owner (to orchestrator 16) | "Is it ordered so that things that stop main from being constantly red are first ? And when is land going to be given back to parts ?" | o16.jsonl:334 |
| 30a | 07:10:15 | orchestrator 16 | "Land back to parts: I didn't find a decision or a date on the board, git or the chat logs." | o16.jsonl:389 |
| 31 | 2026-12-12 07:11:44 | owner | "There was literally discussion about done running relevant tests, part applying general fixing, and then automatically running land that tests only what changed between the two ?" | o16.jsonl:462 |
| 31a | 07:12:00-07:12:32 | orchestrator 16 | Recorded "Adopt" on the question (comment orch16-q-suites-adopt-0712, written to the Artifact board and not yet in board-mirror) and filed DL1. "It was in a question post that's been open since 21:56 yesterday, defaulting to Adopt. Nothing was ever built for it." | o16.jsonl:489, 501, 528 |
| 32 | 2026-12-12 07:14:00 | owner | "Didn't an orchestrator literally tell me that it would be implemented? ... or all the other times I already talked about this and the orchestrator just ignored me ?" | o16.jsonl:581 |

Owner turns on these topics: 32 (rows 1-32; the lettered rows are sessions' replies). The core design ask (suites in `done` on the merged tree, the part fixes, land starts by itself and reruns only what changed) has 6 owner turns: rows 21, 22, 26, 28, 31, 32. The first was 2026-12-11 (~21:55 UTC), with orchestrator 12. Its earliest roots: 2026-11-30 (row 1) and 2026-12-10 (rows 3, 11, 12: tests run twice, and done plus land both running suites).

## Promises

1. **Orchestrator 12, 2026-12-11 ~21:56** (chats/2026-12-11-18d4a6bb-...md:722-741): "Your version is better ... done merges main into the branch, runs the suites ..., and the part fixes failures ... Land reruns only what changed since then ... I filed it as one question post ... It defaults to adopting the change in 24 hours."
   - What was made: question post `q-suites-back-in-done-on-the-branch-merged` (created 2026-12-11T21:56:40Z, deadline 24h, default "Adopt"). It is still `status: open` in board-mirror. Before 07:12 on 2026-12-12 no step existed for it.
2. **Orchestrator 14, 2026-12-11 23:12 onward** (chats/2026-12-11-b63d5c6f-...md:296, ~302, 700, 708, 757):
   - "I recommend adopting it."
   - "It belongs on the landing train, as the next item after LD."
   - "Once LD is on main, the question can be adopted and built as the next item on the landing train."
   - "land could start straight from `done`."

   What happened:
   - The dashboard showed it as "Next" from 23:20 UTC.
   - The hand-over orch14-state-0430 says "unblocked by LD; recommended adopt".
   - LD landed (orch14-ld-landed: 2fee6dae1; later 46e3a20aa). No item or step was filed after LD landed.
   - The only related item was LC1 on LD: a part goes on after its land. It does not move suites into done.
3. **Orchestrator 15** (2026-12-12 04:31-07:05) made no promise and filed no step. It routed the owner's "either the red itself is a failure or done is a failure" to LD as a red-attribution item (orch15-red-every-land-0645), not to the question.
4. **Orchestrator 16, 2026-12-12 07:12**: filed step **DL1**, post `dl1-done-runs-the-merged-tree-suites-the-par`.
   - Created 2026-12-12T07:12:09Z. Status `planned`, view_state `later`, train `landing`, work_branch `orch16`.
   - Prompt: commit ad49de735, docs/prompts/dl1-done-runs-the-merged-tree-suites-the-par.md.
   - Its cases: (1) done merges origin/main and runs the reached suites; red is NOT READY. (2) Land starts by itself after done says OK. (3) Land reruns only suites changed since done. (4) D18 is rewritten.
   - Not launched yet. Orchestrator 16 said it waits for LD, which changes the same landing file. The post's `waits_on` is `[]`.
5. **Related earlier promises, kept:**
   - The web A1 session, 2026-12-10, said "a retry reruns only what changed" (chats/2026-12-10-a4600a60-...md:1324). It admitted at :1968 that it was "only described". It was then built as LQ1, landed e57990dde on 2026-12-10 12:54 UTC.
   - The cli orchestrator, 2026-12-10, asked TR for "a land on a moved main merges again and reruns only what changed" (chats/2026-12-10-b3be2d5e-...md:324). It became MB item LM, done.
   - DG1 ("done checks only the step's own commits ... land does not rerun", comment mb-dg1-1530) was MB item 9, done.
   - D22 (reuse passes on the same contents) landed 2026-12-11.
6. **The opposite direction, 2026-12-10:** orchestrator 2 (chats/2026-12-10-0a88b197-...md:591) proposed "`done` runs no tests ... `land` stays the one gate". Its words: "I'm waiting for your go before touching anything else". This became D13/GC1 (commit 244ad12ea "done runs no suites; lands run side by side (D13)"; `done_runs_suites` false). D18 then wrote it into the ledger on the owner's "141 suite" words (row 14). DL1 reverses it.

## Not found in

- The board-mirror owner comments (88, `from: owner`): none is on these topics. All are from November, about UI and earlier steps.
- The chat behind D18's "141 suite run" quote (2026-12-10) is not in kit-usage. Only the ledger, `_playbook` and scripts/usage.py:1524 quote it.
- K2's own chat, where the owner asked "Why are things being rerun?" (2026-12-10), is not in kit-usage. Only comment k2-rerun-overlap relays it.
- The 2026-11-30 chat behind test_done_runs_part_branch.py's quote is not in kit-usage.
- Orchestrator 13's chat (2026-12-11-5764669c) and its comments (orch13-*): no mention of the question or of suites in done.
- Orchestrator 15's hand-over comments (orch15-state-0705, orch15-handover-0705, orch15-late-0715): no mention of the question.
- No explicit "land back to parts" decision or promise anywhere: not on the board, in git or in the chats. Orchestrator 16 found the same.
- Searched:
  - `kit.py find` for "rerun", "run twice", "land runs", "done runs", "suites in done", "merged with main", "only what changed", "why are things being rerun", "141 suite", "parts land", "automatically land", "D18", "land by itself", "done to land", "land itself", "done runs no suites", "done_runs_suites", "retired to just single".
  - Regex scans of all 131 kit-usage chat logs (936 Owner turns) and all board-mirror posts and comments.
  - ~/.claude/projects (one transcript, orchestrator 16), `git log --all` messages, and the ledger.
