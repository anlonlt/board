Board, part LS1: resume --role orchestrator opens with the hand-over and the claim. Train `lean-start`. Your step's post: `ls1-resume-role-orchestrator-opens-with-the` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ls1-resume-role-orchestrator-opens-with-the`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
A new orchestrator's first resume must carry what it needs to take over, so its launch prompt is only the one command. Today: (1) resume --role orchestrator never prints the hand-over comment nor 'kit.py claim _orchestrator' and its write; orchestrator 4 got both only from its launch prompt. (2) web_takeover.py runs the orchestrator resume itself, so the session's own next 'resume --role orchestrator' printed 'nothing new since 09:03' (a delta against that run) and the agent had to use --full. Done when: on a session whose _orchestrator post names another session, resume --role orchestrator prints first the latest hand-over comment in full and the claim line (with the Artifact write it needs); and the first resume a session runs itself is whole, even after web_takeover ran one. Test both on a fixture board.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
