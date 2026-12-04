Board, part LW1: One board write per launch and per new step. Train `enforced-memory`. Your step's post: `lw1-one-board-write-per-launch-and-per-new-s` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lw1-one-board-write-per-launch-and-per-new-s`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch3`: `git clone -b orch3 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch3 && git checkout orch3`).

## The task
Goal (the owner's, 2026-12-02): a launch and a new step each cost one board write.
1. Review and land the draft on branch orch3, commit fcad45ac: `launch` on the web sends the post only with `--session-id`; a post `step new` made here goes as a create with no read first. Keep it or redo it; tests in tests/test_launch.py and tests/test_cl91_no_sync_layer.py.
2. Check whether it turns tests/test_g2f_cl83_kit_copy_merge.py I3 red (it failed on orch3); fix if so.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
