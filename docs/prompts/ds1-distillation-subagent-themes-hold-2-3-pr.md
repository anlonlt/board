Board, part DS1: Distillation subagent: themes hold 2-3 principles, principles hold rules; start and topic loading; repeated passes. Train `know`. Your step's post: `ds1-distillation-subagent-themes-hold-2-3-pr` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ds1-distillation-subagent-themes-hold-2-3-pr`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner's design (2026-12-10, orchestrator chat): themes hold principles, principles hold rules. "Every theme would have two or three principles ... only some of them would be invoked during session start, and others would come through certain topics ... after a few sessions and an x number of more rules added to the ledger, the subagent comes again, compares the wording of the principles with the new rules, and sees if they fit already, would create a new principle with other rules, or need redefining or adjusting certain principle wordings." The 68 themes for 71 entries came from the plan-to-rules import, not from the design.
Today distil.py files entries by word routing (no model call), so its clusters never form; the owner approves or vetoes a proposed principle.
1. A distillation subagent (Haiku or Sonnet; measure which is enough) reads the ledger and groups it: about 4-5 themes, 2-3 principles each (about 9), every rule and decision under one principle. First pass on today's ledger. Orchestrator 3's first cut of the groups: tests (D5, D7, D10, D11, D18, D20); landing and git (D4, D9, R29, R30, R6); autonomy and asking (R17, D12, D15, D17); guards (D8, R28); memory (R20, R21, R33, R34).
2. Each principle is marked start (loaded at every session start) or topic (loaded when the conversation's topic is its theme, through S1j's per-theme loading), with the owner's words preloaded under it.
3. The pass runs again after N sessions or X new ledger entries (measured, named in config): for each new rule, fits a principle / makes a new one / rewords one; the owner keeps or vetoes each change (ledger confirm / veto), and a vetoed change is never proposed again.
4. The same pass groups trains into PL's pillars (pillars.md) and marks which pillars load at meta moments: adding a feature, brainstorming, starting a job, checking a job's intent.
Done when: today's ledger is grouped (every active rule under one principle, every principle under one theme), a session start loads only the start principles, a topic loads its theme once, and a second pass after new rules proposes fit / new / reword with the owner's answer recorded.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
DS1: S1j decides what a session reads and SL1 the script library; DS1 changes how memory is stored and grown: one file per entry, rules placed in themes at write, principles by a learner subagent, unused deliveries found
