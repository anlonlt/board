Board, part BW1: Each role writes only its own fields: a queue merged by a zero-token script, or field merges with an automatic retry. Train `board-writes`. Your step's post: `bw1-each-role-writes-only-its-own-fields-a-q` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bw1-each-role-writes-only-its-own-fields-a-q`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Goal (the owner, 2026-12-04, chat): no board write is ever refused or repeated because two roles wrote the same post. Decide, with measures, which of two designs does it, then build that one:
- A. A queue: each role (part, review, orchestrator) sends only its own fields of the form; the orchestrator merges them into the post with a script that costs zero tokens (the final step: the review comment, the done, the final post edit).
- B. No queue: (1) each session sends only the fields it changed, as an `update` merge; (2) a refused write is retried at once with the version the refusal names, with no re-read; (3) a session never sends a comment it did not write.
Say which is better and possible, and why, before building.

What happened (sources):
- 2026-12-04 08:26, LR1's reviewer (session_01AE1HGmD4B7JKER2hHCqxqQ): its post write pinned to version 12 was refused (the post was at 14: LR1's own fix and the orchestrator's `acted` note had written it), and it tried to `set` the orchestrator's comment acted-cr-lr1-resume-is-a-bird-s-eye-view-the-r-082516, which already existed, with no version.
- The ArtifactData tool refuses any write to an existing document without `if_version` (the tool's rule, not the kit's); `update` merges fields; a refusal names the current version.
- `kit.py artifact post <id>` sends the whole post file (`.kit/run/artifact/out/posts/<id>.json`) and every changed comment of that post in this copy.
- Earlier loops: NL1 and R14 (.board/memory/ledger.md: "the loops came from the kit's own pins and re-checks"), F51.
- Git's own version: two pushes at once, the second is refused, merges, pushes again.

Where to read: scripts/kit.py (artifact_post, the seen.json versions, _owner_write), kit/claude/kit_artifact_sync.py and the PostToolUse hook that keeps versions, the no-loops train (NL1), the board-data train (CL72, CL91).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
