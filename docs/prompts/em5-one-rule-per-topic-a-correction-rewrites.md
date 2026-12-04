Board, part EM5: One rule per topic: a correction rewrites the rule it refines; enforced lessons leave resume; bare swear words are not logged. Train `enforced-memory`. Your step's post: `em5-one-rule-per-topic-a-correction-rewrites` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post em5-one-rule-per-topic-a-correction-rewrites`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `reflect-all-platforms`: `git clone -b reflect-all-platforms https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin reflect-all-platforms && git checkout reflect-all-platforms`).

## The task
Goal (the owner, 2026-12-04, chat: "go ahead with the Gemini fixes"): memory keeps one rule per topic and resume prints only what nothing enforces.

Sources (an outside review by Gemini, checked by orchestrator 3 against origin/main the same day):
1. Rules accumulate instead of replacing. `.board/memory/ledger.md` has R5, D6, R11, R12 and R13 all `active` on one decision (who fixes a bug found in a step's work, and in which session); R12 reverses D6/R11, R13 patches R12, R5 says fix at once. Gemini: one topic = one canonical rule; a new correction rewrites the rule it refines and archives the old wording, instead of appending.
2. Lessons the kit already enforces are still printed in resume ("Lessons for the orchestrator": K1, K2, K4, K5, K6, K8, K9; K9 is enforced by `kit.py done`). Gemini: a rule enforced by a hook, test or command refusal prints 0 lines in resume; area traps live in the map modules (MAP6, `.board/map/modules/`), read when a part touches that area; resume keeps only the few unenforced rules and open themes.
3. Owner corrections logged as only a swear word: O83 "fuck", O84 "fucking", O85 "fuck" (status replaced). They carry no cause. Gemini: keep the mistake and its quote, skip a bare expletive.

Where to read: kit/ledger.py, scripts/kit.py (resume's memory sections, the lessons block, the correction logger), .board/memory/ledger.md, .board/memory/lessons/, the enforced-memory train (EM1, EM2, EM3 held), the memory train (M7, M8 replacing and forgetting, M19 corrections logged).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
EM5: builds on EM1 and EM2 (themes closed by checks, the backlog merged); differs: they merged duplicates once, EM5 makes each new correction rewrite the one rule of its topic, takes lessons already enforced out of resume, and stops logging bare swear words
