Board, part BD1: Reconcile and save never put back an older copy of a post: newer by updated_at, and only what this board changed. Train `board-data`. Your step's post: `bd1-reconcile-and-save-never-put-back-an-old` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bd1-reconcile-and-save-never-put-back-an-old`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Found 2026-12-04 (orchestrator 4, from the board database's change log): QU1's launch (in progress, its session) was wiped back to its planned copy. Cause: the parts launched at 11:04-11:06 each seeded their own board from board-mirror while QU1 was still planned; their sync-db and reconcile then committed their whole board, so the stale planned QU1 got a fresh commit time (11:07, commits 1abc994b, 8294266b) though they never changed it; at 11:11:15 this board's server, its push refused, ran `kit.py reconcile`, which takes git's copy when the commit that last touched the file is newer than this board's write (kit.py reconcile, ~line 1305), not by the post's own updated_at, and took planned (board.db changes: QU1 v4). Fix: (1) reconcile, mirror-sync and every board merge decide per document by the document's own updated_at (then version), never by commit time; a copy with an older or missing updated_at never replaces a newer one; (2) sync-db and a save write to git only the documents this board changed since it seeded or last synced (a stale untouched copy is never committed); (3) a test replaying today's case: board A launches a step, board B seeded before it saves its whole board, A's server reconciles after a refused push, and the step stays in progress with its session; plus a stress case with 7 boards saving at once.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`

## What this does differently
CL51: it made a load keep the newer copy of every post; BD1 does the same for reconcile, mirror-sync and sync-db, which still judge by commit time and commit untouched stale posts (QU1 wiped 2026-12-04).
