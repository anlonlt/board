Board, part CB1: claim takes several posts and prints one batch: one read, one write. Train `board-writes`. Your step's post: `cb1-claim-takes-several-posts-and-prints-one` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cb1-claim-takes-several-posts-and-prints-one`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
1. kit.py claim accepts several posts (and --all-running) and prints ONE ArtifactData query/read for their versions and ONE batch write, never one call per post. 2. The same batching wherever the kit prints several Artifact writes in a row (artifact post <id>...). Owner, 2026-12-04 chat: 'is batch command not supposed to be done automatically?' (orchestrator 5 claiming 5 parts cost 5 reads + a hand-made batch). Done when: a test claims 5 posts and gets exactly 1 read and 1 batch call printed.

## What this step answers (the owner's words, or a review's)
- comment `chat 2026-12-04`: read it with `python3 -I .kit/board_cli.py get comments chat 2026-12-04 --out-dir /tmp/src`
