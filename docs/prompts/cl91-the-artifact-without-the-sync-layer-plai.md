Board, part CL91: The Artifact without the sync layer: plain ArtifactData calls, a light guard, each session writes its own post pinned to its reply's version. Train `green-main`. Your step's post: `cl91-the-artifact-without-the-sync-layer-plai` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl91-the-artifact-without-the-sync-layer-plai`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner's design (raised 2026-11-29/30, never planned until now): replace the kit's Artifact sync layer (pull/load/reconcile/sync/pins/printed-call guard) with the plain ArtifactData calls plus a light guard. Today it cost hours: every web session synced a board the owner was not even opening, and stale pins blocked CL67, CL81, CL87.
1. The guard, in kit/hooks (one file): a board read without `out_dir` and a filter or limit is refused; nothing else about reads is policed.
2. A session writes its own post directly with ArtifactData `set`/`update` pinned to the version its last read or write reply gave (CL90's seen_record reads that version); a refused write re-reads that one document and retries once. No batches of other sessions' documents, no kit_docs mirroring by parts.
3. Remove what this replaces: `artifact sync|pull|load|reconcile|pin|sent`, printed.json/pending.json/state.json, the CL72 printed-call guard and the CL30 "NOT ON THE LIVE BOARD" stop check; resume reads the board with one filtered query. Keep git as the record (board-mirror).
4. Measured before and after on one real web session (start, form, a Done): tokens and tool calls spent on the board, n of each.
5. Tests: a read without out_dir is refused; a pinned write after another session's write re-reads and lands; break: drop the re-read and the test fails.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL90: it made the sync layer read real versions; this removes that layer for plain ArtifactData calls plus a light guard (owner's design), keeping CL90's version read.
