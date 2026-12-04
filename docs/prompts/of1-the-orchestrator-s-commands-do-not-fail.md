Board, part OF1: The orchestrator's commands do not fail: its writes never lose to a part's, a bare loop call records nothing. Train `board-writes`. Your step's post: `of1-the-orchestrator-s-commands-do-not-fail` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post of1-the-orchestrator-s-commands-do-not-fail`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch6`: `git clone -b orch6 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch6 && git checkout orch6`).

## The task
Orchestrator 6, 2026-12-04, hit about 15 failed commands in 25 minutes; the owner: "you're hitting way too many command failures. That is a huge problem". Causes, each to become a check:
1. Board writes refused for a stale version (6 times): `kit.py artifact post` pins to the version of the local copy, while 18 parts write their posts every minute. Fix: the orchestrator's own changes to a part's post (loop decision, claim, hold) go as a narrow `update` of only its own fields (`loop`, `orchestrator*`, `status` when held), pinned to the version it just read in the same printed pair of calls, so a part's write in between never refuses it; or a field-level write that needs no pin. Test: a part writes between the read and the write, and the orchestrator's write still lands without overwriting the part's fields.
2. `kit.py loop <post>` with no `--decide` recorded a new loop (4 false loops): a bare call is a read, recording needs `--kind`. Test: a bare call writes nothing.
3. Hook refusals the orchestrator met by trial (a resume piped, a message over 200 characters, a get with no out_dir): resume's orchestrator start lists these limits in one line before the first command. Test: the line is there.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
BW1: each role writes only its own fields, but the printed write still pins the whole doc to a stale local version; OF1 makes that write survive a part's write in between, and a bare loop call record nothing
