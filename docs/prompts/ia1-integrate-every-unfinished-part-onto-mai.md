Board, part IA1: Integrate every unfinished part onto main, each finished against its post. Train `integrate`. Your step's post: `ia1-integrate-every-unfinished-part-onto-mai` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ia1-integrate-every-unfinished-part-onto-mai`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
The owner, 2026-12-04 21:00: "All the parts that were being done, I literally asked Orchestrator 7 or 6 to integrate all of them. Why are you leaving parts out?" This step is that integration, in one pass, by one part. Nothing else runs alongside it except LF1 (which lands BD1 and CN1: leave those two branches to it, but take main after LF1 lands them).

## What done means
Every step below is finished against its own post (its intent cases pass, its checklist is done) and its work is on origin/main; `python3 scripts/run_all_tests.py --all` reports 0 failed on main afterwards; each step's post is complete. No step is left out: one that turns out to be already on main, superseded or impossible is marked so on its post with the reason (the commit that holds it, or why), never skipped silently.

## The steps, with their branch and commits ahead of origin/main (2026-12-04 21:05)
- RED-LG3-DONE-ITERATIONS-2 (red on main: tests/test_lg3_done_iterations.py): fix first, every other suite meets it.
- LG3 `lg3-a-part-iterating-on-done-is-never-stoppe` (branch lg3, 0 ahead)
- QU1 `qu1-the-queue-orders-and-runs-steps-by-map-m` (qu1, 4)
- OF1 `of1-the-orchestrator-s-commands-do-not-fail` (of1, 7; its question q-of1-... is answered by this step: it lands on main)
- EM6 `em6-the-swear-filter-keeps-the-sentence-whol` (em6, 12; its real_project run is written on its post)
- RG2 `rg2-the-cut-resume-guard-applies-only-to-a-s` (rg2, 9)
- MS1 `ms1-every-number-in-the-kit-names-its-measur` (ms1, 12)
- DY1 `dy1-features-hold-on-growing-real-data-resum` (dy1, 17): every live-data test holds whatever board data there is
- RF1 `rf1-the-redo-log-blames-the-right-side-and-n` (rf1, 12; its real_project run written on its post)
- LG2 `lg2-kit-py-loop-honours-board-url-and-the-tr` (lg2, 0)
- BD2 `bd2-receive-seeds-a-fresh-server-from-the-re` (bd2, 0)
- LW1 `lw1-one-board-write-per-launch-and-per-new-s` (lw1, 331: an old branch; take only the draft its post names, never merge the branch whole)
- GT1 `gt1-goal-test-finds-a-case-s-tests-when-they` (gt1, 0)
- GT2 `gt2-goal-test-counts-a-git-subprocess-on-thi` (gt2, 0; its last checkpoint is on orch6)
- LS2 `ls2-redo-counts-come-just-in-time-not-at-the` (ls2, 0)
- SW2 `sw2-a-part-s-change-reaches-the-commands-ind` (sw2, 0; its loop decision is yours: fix the kit gap)
- SW3 `sw3-memory-ledger-and-rules-that-name-what-a` (sw3, 0), with the owner's answer of 12-04 11:40 on q-two-autonomy-settings-do-nothing-wire-th: "Remove them"
- CL93 `cl93-a-hand-over-moves-the-outgoing-orchestra` and CL59 `cl59-a-part-pushes-only-its-own-post-a-pull-n`: branches not on origin; find their work (git log --all --grep) or mark why not.

## How
One branch `ia1` from origin/main. Take each step in the order above: merge or cherry-pick its branch, finish what its post still asks, run the affected suites, commit with the PART in the message, push ia1, tick its line in your post's checklist. Land onto main through the kit (`kit.py land`) after each few steps so main is never far behind. Report progress in your post only.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
