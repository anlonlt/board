Board, part CL90: Web sync reads the versions ArtifactData really returns: a pinned update to an existing post goes through first time. Train `green-main`, after `cl79-the-stop-check-counts-only-this-session`. Your step's post: `cl90-web-sync-reads-the-versions-artifactdata` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl90-web-sync-reads-the-versions-artifactdata`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Review CR-train-board-data-12 (redirect, on board-mirror): web sync fails on the first real session that updates an existing document; this is why today's batches kept pinning stale versions (CL67, CL81, CL87).
1. seen_record (kit/hooks/kit_config.py) reads the structured ArtifactData tool_response (db_read.saved.files[].version, db_read.docs[].version, a write's new version, the batch outcome) as well as the text. Its test feeds the real structured reply (scripts/review/CR-train-board-data-12-seen-record.py) and fails on today's code.
2. resume's mark_landed writes under no session's id (the server's or the orchestrator's), so a read command never makes a session own a post.
Done = one real Claude Code web session whose `artifact sync` sends a pinned update to an existing post and whose Stop then passes, its output in real_project.

## What this step answers (the owner's words, or a review's)
- comment `CR-train-board-data-12`: read it with `python3 -I .kit/board_cli.py get comments CR-train-board-data-12 --out-dir /tmp/src`

## What this does differently
CL67 and CL79: CL67 re-reads after a refusal, CL79 counts only this session's writes; this fixes the root: the hook never read the versions from the structured reply.
