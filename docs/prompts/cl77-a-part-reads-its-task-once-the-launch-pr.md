Board, part CL77: A part reads its task once: the launch prompt names only resume, no repeated task text, no false alarms about its own session and branch. Train `reviews`. Your step's post: `cl77-a-part-reads-its-task-once-the-launch-pr` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl77-a-part-reads-its-task-once-the-launch-pr`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Measured on CL76 (2026-11-27): the launch prompt says "Your prompt is docs/prompts/<post>.md: run `kit.py resume --role part --post <post>`, which prints it". The .md file (2,585 bytes) is a subset of what resume prints (11 of its 12 long lines are in the 13,765-byte resume), so a part that opens the file it is pointed to and then runs resume reads the task twice; the pieces list then repeats the task's headings a third time, and `train --sections` (step 1 of "How you work") a fourth. Resume also tells a freshly launched part "This step names another session (<its own id>): if that is not you, continue its work", and "FIRST: your post names branch cl76 and this checkout has no such branch" before the part has created it: two false alarms it must read and dismiss.

Change: the launch prompt names only the resume command (no file to open); resume prints the task once, the pieces as numbers pointing into it (no repeated text), `train --sections` skips the part's own step; the two false alarms are silenced when the session id on the post is the reader's own and when the branch is the one launch is about to create. Measure with `kit.py usage` on two parts before and after (tokens read before the first edit).

Check: a fixture launch: the prompt has no .md path; the resume text holds each task line once; a launched part's own session id and new branch print neither warning; another session's id still warns. Fails on main.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL76: CL76 gave each part the owner's goal and intent cases; CL77 changes the launch line itself so a part's first message names only resume --role part, never the prompt file, and the task is read once.
