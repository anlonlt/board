Board, part LN1: Launching a part is one command, two tool calls at most. Train `autonomy`. Your step's post: `ln1-launching-a-part-is-one-command-two-tool` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ln1-launching-a-part-is-one-command-two-tool`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "Why is it so complicated for you to launch a part?" Orchestrator 9 needed about 7 calls per launch today, with refusals: the differs gate (refused twice for wording), queue order (--anyway), create_session as a separate tool, a second `launch --session-id`, then an Artifact read and a pinned write.
1. One command launches a part: it writes the differs line from the post (or asks for it once in the same call), starts the session (or prints ONE create_session call whose result it records by itself on the next resume or hook), and sends the post to the board in the same step.
2. Measured on the live board: a launch is at most 2 tool calls, with no refusal for a step the queue says start now.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: those fix loops and queues; LN1 maps the orchestrator's session like LS4 mapped a part's and folds every repeated multi-call sequence of either role into one command, launch first.
