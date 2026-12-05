Board, part BL1: Every breach a part or the orchestrator makes is logged from its transcript, and every owner correction reaches the ledger. Train `enforced-memory`. Your step's post: `bl1-every-breach-a-part-or-the-orchestrator` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post bl1-every-breach-a-part-or-the-orchestrator`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "was all that logged? Are all part problems and ignorance of rules or outright disobeying being logged?" No (orchestrator 8, comment orch8-logging-gap-0540 under _orchestrator): today the kit logs only what a command refuses; a rule broken without a refusal, a false claim, a skipped stage leaves no trace, and the ledger has no row dated 2026-12-05.

1. At each Done (and when a session ends), the part's transcript is read against LS4's skip list and the rules it was given: each breach (intent late, a full suite rerun where one test would do, a claim with nothing written, a piece marked done that done said was open, the orchestrator's comments unread before Done, a raw board write after a refusal) is one ledger row with the part's own fault, the post, and the transcript line.
2. The orchestrator's own breaches the same way (BT1 marked complete on a false "already on the trunk"; MAP4 relaunched though dropped).
3. Every correction the owner types in any chat, whichever session he types in, reaches the ledger.
4. Measured on BT1's real transcript of 2026-12-05 03:08-05:17: every breach orchestrator 8 listed is found. M17 (say-it-once blocks) is one kind of row: build on it.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
EM2: EM2 turned the ledger's backlog into checks; BL1 fills the ledger in the first place, from each part's and the orchestrator's transcript at Done (breaches no command refused), and stops a breaching agent at once (extends CL89 and RF1's redo log).
