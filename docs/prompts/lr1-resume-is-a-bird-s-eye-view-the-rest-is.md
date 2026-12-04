Board, part LR1: Resume is a bird's-eye view; the rest is looked up just in time; trains close by themselves. Train `lean-resume`. Your step's post: `lr1-resume-is-a-bird-s-eye-view-the-rest-is` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lr1-resume-is-a-bird-s-eye-view-the-rest-is`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch3-session-01AE1HGm6`: `git clone -b orch3-session-01AE1HGm6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch3-session-01AE1HGm6 && git checkout orch3-session-01AE1HGm6`).

## The task
Goal (the owner, 2026-12-04, in chat): resume is a bird's-eye view, and the orchestrator looks up what it needs just in time, like a board search, before it answers or acts. Trains close when their goal is met, so their history leaves resume.

What happened (sources):
- Resume printed 54 KB for orchestrator 3. 24 KB of that was the "Found so far" lists of finished steps on 9 trains. Measured on this container's `kit.py resume --role orchestrator --full`.
- Resume flagged 7 trains as "several goals / close it" (board-data open 11 days, memory 19 steps against a limit of 12, runners, takeover, reviews, map, green-main). No orchestrator closed them: closing is manual (`kit.py trains close`), and resume only prints a hint.
- The zoom design (overview of a train, then the current step and its neighbours) exists in `kit.py train --zoom` (scripts/kit.py train_context) and dates from commit 5607f6a7 (24 Nov, "three depths"). Resume never calls it.
- The same day, orchestrator 3 acted on post fields it never looked up against git (CN1, GT1 relaunched; review CR-train-board-data-12 started a second time) instead of searching the board and git just in time.

The owner's design this must fit:
- The orchestrator looks up the information it needs before answering anything (just in time, a board search), and starts parts with a goal.
- The part reads the goal and the sources, files and information that gave birth to it, then writes the intent and the substeps before it starts.

Sources to read: scripts/kit.py (resume, train_context, trains_close, the "Trains that are several goals" block), .claude/skills/memory/SKILL.md, the memory and enforced-memory trains (M5 delta resume, EM3), this post's comments.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
