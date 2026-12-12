Board, part FL1: File lease: a step claims the files it changes; another step's edit to them is refused (R26 rewritten). Train `landing`. Your step's post: `fl1-file-lease-a-step-claims-the-files-it-ch` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post fl1-file-lease-a-step-claims-the-files-it-ch`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch15`: `git clone -b orch15 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch15 && git checkout orch15`).

## The task
The owner, chat 2026-12-12: "Rewrite or retire r26. Implement the file lease and the circuit loop guard." Model: agent-hub src/db.mjs claimTarget (glob overlap, exclusive or shared, TTL, owner) and its PreToolUse check (auto-wake.mjs:2232); read it at docs/research/2026-12-12-agent-hub-and-ops-console.md (on branch orch15 until landed) or clone the repo read-only.

Build: a part claims the paths its step changes (globs) when it starts a piece; the claim lives where every session sees it (git ref or the board, the kit's existing claim code first: kit/kitcore/land_claims.py; `kit.py commands claim`), with an owner (post id) and an expiry renewed by the part's heartbeat. A second exclusive claim overlapping a live one is refused, naming the holder. The guard hook (kit/hooks, wired only through kit/hook.py TABLE) refuses an Edit, Write, NotebookEdit, and a Bash command that writes (redirect, sed -i, mv/cp/rm, git checkout --) to a path another live step holds. Expired or done steps' claims are dropped. queue_order's file wait (D13) reads the same claims instead of guessing from the task text.

R26 (one baton) is rewritten in this same change, the owner having agreed: a step waits only on a file another running step holds a lease on (D13); the lease hook enforces it. Re-point R26's enforced_by (R33, `kit.py ledger check`) to the lease test; delete the baton column logic it replaces (R28).
Check: two steps claiming overlapping globs: the second is refused; a Bash `sed -i` on a held file is refused; a claim on a disjoint file in the same folder is allowed; an expired claim does not block.
Platforms: the hook row per runtime in PLATFORM_RULES; on agy, owed (R30).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
MB: MB fixed merge blockers at land time; FL1 stops two steps editing the same file before either writes it.
