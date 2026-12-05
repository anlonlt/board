Board, part EM3: Distillation runs by itself: clustering at every session end, routing by a subagent when repeats appear. Train `enforced-memory`. Your step's post: `em3-distillation-runs-by-itself-at-every-ses` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post em3-distillation-runs-by-itself-at-every-ses`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Priority P2, after EM1 (shares kit/ledger.py). Today distil/propose wait for the owner, `ledger design` waits for the orchestrator, and nothing runs in the background.

Goal (extended): the owner never has to ask "why isn't this enforced". Three layers, each where it is cheapest and best informed (owner, 2026-12-02):
1. Clustering, every session end (end_session / Stop hook, every role and platform, PLATFORM_RULES row): a script, no model call. It files each new entry under a theme and counts what is new since the last routing: new entries, new repeats (an entry matching an existing theme), owner rules without a check.
2. Routing, an orchestrator subagent (like kit-cards; Sonnet, medium effort): runs at each Done and at hand-over, only when the counter says so: any repeat or new owner rule at once; else 5 or more new unrouted entries; else 24 h since the last run with at least one new entry. One or two plain one-offs never trigger it. It reads the ledger and the open steps and routes each theme, per D6, to the open step that owns that code (else proposes one step), with EM1's check required. It never enters the orchestrator's context: its report is one line.
3. Writing the check: the owning part, which knows that code best.
Mechanical invariants need no owner confirmation; only taste or direction questions go to him (one question post). Never two steps for one theme.

[goal] case: replay tonight's real ledger and transcripts: the stale-board-copy and leaked-port-8765 repeats each end on one owning step with a required check, with no orchestrator command; a session adding one non-repeat entry triggers no subagent run.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
EM1, EM2 and EM5 built the ledger's checks and one-rule-per-topic, but every distil, propose and design still waits for the owner or the orchestrator to run it; EM3 makes it run by itself at each session end and routes repeats to a subagent, writing through EM5's rewrite path.
