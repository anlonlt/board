Board, part LG4: Loop guard: hop cap, cooldown and circuit breaker on Done, land and messages. Train `landing`. Your step's post: `lg4-loop-guard-hop-cap-cooldown-and-circuit` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lg4-loop-guard-hop-cap-cooldown-and-circuit`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch15`: `git clone -b orch15 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch15 && git checkout orch15`).

## The task
The owner, chat 2026-12-12: "Implement the file lease and the circuit loop guard." Model: agent-hub src/auto-wake.mjs (header and :1742): max_hops 6 reset by a human message, a 5 s cold-wake cooldown per agent, a circuit breaker after 3 consecutive failed or empty wakes, debounce of bursts. Builds on LG1-LG3 (loops caught and measured) and NL1 (merge loops killed): read their posts first (`kit.py train landing --zoom LG1`, `kit.py find loop`); do not rebuild what exists.

Our loops: a Done to the orchestrator, then done or step complete refused, then the part is told, then Done again (tonight: DS1 3 rounds, RS1 3 rounds, each a full land); sessions messaging each other; a part rewriting its post. Build: one counter per post and per (sender, receiver) pair, kept where every session sees it: (1) hop cap: after N automated exchanges with no owner message and no new commit on the step's branch, the next send or launch is refused, naming the loop; (2) breaker: 3 consecutive refusals of done/land/step complete on the same branch head open the breaker for that post, so step complete refuses at once without running suites, until the branch moves; (3) cooldown on relaunch of the same post. Numbers name their source (MS1). The breaker opening is said once on the post, never a stop needing the owner (R21).
Check: three refused step completes on one head: the fourth refuses in under a second; a new commit closes the breaker; an owner comment resets the hop count.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
GC1: GC1 counts what each land gate catches; LG4 opens a breaker after repeated refusals so a loop stops costing full lands.
