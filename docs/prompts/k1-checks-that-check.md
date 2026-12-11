Board, part K1: Checks that check. Train `checks`. Your step's post: `k1-checks-that-check` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post k1-checks-that-check`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. P0.5: The plan is checked for silent drops: every retire has a reason, every closed row names its source's Done-when
2. P0.6: Every ledger check still tests its rule: each entry's `design_breaks` must make its check fail
3. G1: Any session's first write to a kit file prints the suites that guard it (part or not), from the runner's own selection
4. N6: The runner's `--since` selection is whole in a fresh clone (static imports when no trace is recorded)
5. T1: `test_cl37_usage` passes alone and under the runner (a detached child still writing when the temp folder is removed)
6. F1: A flaky test is known once, not fixed by every session: a suite that fails and then passes alone on main is recorded flaky by the runner itself, no model call: the record is a git ref (`refs/kit/flaky/<suite>`), the one store every runtime's runner reaches without a model (a web session has no local board, and only its model can read the Artifact board); the push is the claim, atomic (the first wins, the others are refused): it names its session, which may fix it if cheap; a refused or existing claim reports "flaky (known, taken by S)" and goes on (one push against each parallel part fixing it; the record reaches the orchestrator for the next bug-fix job); later runs still run it and show a failure as "flaky (known)", never blocking, never skipped (owner, 2026-12-10)

> **P0.5** (author Claude Code, verifier Antigravity, todo)
> #### P0.5 The plan is checked for silent drops (owner, 2026-12-08)
> - Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). The pattern behind every finding: appendix rows closed when their step was done, without checking the source
>   post's own "Done when" list, and "retire" cells with no reason.
> - A test on `docs/CLEANUP-PLAN.md`: every "retire" cell names a reason or an owner decision; every appendix row marked
>   done names the source's "Done when" items it met (or "none, because …"). It runs with the plan's other checks.
>
> **P0.6** (author Claude Code, verifier Antigravity, todo)
> #### P0.6 Every ledger check still tests its rule (audit 2, #13)
> - Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). A re-point was checked for existing, not for meaning: F24 and F60 are hollow, D5's first clause was never
>   enforced. A test runs every entry's `design_breaks` and requires its check to fail, then pass again once restored;
>   an entry without `design_breaks` is listed. F60 re-pointed to the guard's length rule; D5's clause enforced or
>   narrowed by the owner.
> - **Audit 2, #28 (2026-12-09):** EM5's one-topic check reads only the ledger, so a rule restated in code comments,
>   `index.py`'s command texts, a goal line (`scripts/review/g2_goal_tests.py`) or a template outlived its merge (CL89's
>   "a cause seen twice becomes a step" against D6). The check also reads those texts for each active rule's topic
>   words and lists a sentence that says the opposite of the merged rule, for the part to correct or the owner to rule on.
>
> **G1** (author Claude Code, verifier a `web` session, todo)
> - **G1 Any session's first write to a kit file names the suites that guard it** (PR #12's A1 session, 2026-12-10: "a
>   session that is not a part edits `kit/` with no guard"; `stage_gate.py` lets a non-part's edit through, and this
>   `cli` session edited `kit/` all day the same way). At the first write a session makes to a file under `kit/`,
>   `scripts/` or `install.py`, `stage_gate`'s PreToolUse (no new hook) prints once the suites that reach it
>   (`run_all_tests.py`'s own selection, N6's static fallback in a fresh clone), and the run line to use; never a block
>   (R21: logged, a breach when the session lands without having run them). M1's trigger table holds it.
>
> **N6** (author Claude Code, verifier Antigravity, todo)
> - **N6 The runner's selection is whole in a fresh clone** (found 2026-12-09): `run_all_tests.py --since origin/main`
>   selects a suite by the dependencies it recorded when that suite last ran in this clone; in a fresh worktree none
>   is recorded, so it picked 4 of the 11 suites a change to `kitcore/redo.py` reaches, and rule 6's gate passed on a
>   partial run. Fix: a suite with no trace here is selected by its static imports (the files it imports, and theirs,
>   read from the code) when one of them changed; the run says how many were picked that way. Tests: a fresh clone's
>   `--since` on a `kitcore/redo.py` change selects `cl89_redo`, `rf1_redo_log`, `cu1_one_pass`; a traced suite keeps
>   its trace.
>
> **T1** (author Claude Code, verifier Antigravity, todo)
> - **T1 `test_cl37_usage` under the runner:** it fails under `run_all_tests.py` on `main` too
>   (`TwoRepoSessions.test_every_kit_command_offers_it_detached`: "Directory not empty", a detached child still writing
>   `__pycache__` when its temp folder is removed) and passes under plain `unittest`; the runner's rerun on main passes it
>   some of the time, so a change can be refused for it. The test waits for its child (or the child writes no bytecode,
>   `PYTHONDONTWRITEBYTECODE`) before cleaning up.
>
> **F1** (author Claude Code, verifier a `web` session, todo)
> A flaky test is known once, not fixed by every session: a suite that fails and then passes alone on main is recorded flaky by the runner itself, no model call: the record is a git ref (`refs/kit/flaky/<suite>`), the one store every runtime's runner reaches without a model (a web session has no local board, and only its model can read the Artifact board); the push is the claim, atomic (the first wins, the others are refused): it names its session, which may fix it if cheap; a refused or existing claim reports "flaky (known, taken by S)" and goes on (one push against each parallel part fixing it; the record reaches the orchestrator for the next bug-fix job); later runs still run it and show a failure as "flaky (known)", never blocking, never skipped (owner, 2026-12-10)

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
K2: K2 built the save and loop items; K1 makes the kit's checks prove they can fail (a check that cannot fail is removed or fixed)
