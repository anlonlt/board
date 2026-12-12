Board, part LD: Land only through `land`; not checked here. Train `landing`. Your step's post: `ld-land-only-through-land-not-checked-here` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ld-land-only-through-land-not-checked-here`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. L1: The trunk moves only through `kit.py land`: `land --branch` for work with no post (merged-tree gate, verdict for runtime-dependent changes, the record in the merge commit); the guard refuses an agent's push or PR merge to the trunk; PRs only a mirror
2. T2: Tests declare what they need: the runner says "not checked here" (never a pass or a red on main), `--as <platform> --list`, `land` writes it in the merge; the plan onto the board (`plan_to_board.py`), a landed job in Done (`docs/cleanup/T1-plan-2026-12-10.md`)
3. CA1: No refusal a project or runtime cannot clear: done's capability-matrix check only in the kit's repo; the guard's trunk-push and `rm -r` rules read the command's real target; no "ask the owner to run it" where he has no terminal; `plan_to_board.py --dry-run` without a board; `attach` clones on a computer (`docs/cleanup/command-audit-2026-12-10.md` § 1)
4. CA2: No land or verdict that checked nothing: `land`/`step complete` refuse when no suites are named (`kit.land_suites` from install), never "suites: off" by absence; `reviewed` refuses an unknown review id or a step not complete; `trains close` needs `--why` and no open step; a measure never records a refusal's size (`docs/cleanup/command-audit-2026-12-10.md` § 2)
5. CA5: A failed command leaves nothing: `launch` writes its prompt on the step's branch and undoes its worktree and branch when the start fails; a checkpoint stages the step's files, never every untracked file (`docs/cleanup/command-audit-2026-12-10.md` § 5)
6. F2: A suite this runtime cannot run is owed, not a reason to wait: `land` notes it on the merge (git note `kit-tests`, "owed: <suite> (needs board_copy)") and lands; the next `land` on a runtime that has the need runs the owed suites on its merged tree with the rest; green clears them; red is bisected only among the commits since the suite last passed, and the commit that broke it gets the fix job. Replaces T2's `--verified-by` demand for not-checked suites (owner, 2026-12-10)

> **L1** (author Claude Code (`web`), verifier Claude Code on `cli` (rule 6: hooks), built (PR #12's branch), to verify on `cli`)
> - **L1 The trunk moves only through `kit.py land`** (the owner, 2026-12-10: "isn't this just offloading stuff from board
>   to GitHub? ... we've now added a new place agents need to check"; "shouldn't it be done instead of planned").
>   - **What PRs gave, measured on #9-#15:** a gate on a branch, not on the merged tree. #14 passed its own gate and
>     failed once merged with the current main (PR #7's lessons in the ledger, a count). The merged-tree gate that
>     found it is `land`'s own (`suites_gate`). What they cost: findings in PR comments that `find` and `resume` never
>     read, and finished work waiting a day for a hand merge.
>   - **Built (PR #12's branch):**
>     - `kit.py land --branch <b> [--verified-by <link>] [--title T]` (`kitcore/landing.py` `land_branch`). It merges
>       on the trunk as it is now, runs `suites_gate` (the runner's own selection on the merged tree; a red on the trunk
>       stops it, as for a step), and pushes once, never forced.
>     - A branch touching `RUNTIME_PATHS` (hooks, `hook.py`, `handover.py`, `platform.py`, `probe.py`, `install.py`, the
>       board page, the Artifact page, `up`, `.claude/settings.json`) is refused without `--verified-by` (rule 6).
>     - The merge commit carries the gate's SUMMARY and the verdict.
>     - The guard (`guard_rules.trunk_push`, `pr_merge`) refuses an agent's push to the trunk (a refspec to it,
>       `--all`/`--mirror`, a bare push from it) and a PR merged by hand (`gh pr merge`, `gh api .../pulls/N/merge` or
>       `/ccr/auto_merge`, `gh_pr.py merge`). `land` pushes from its own process, so it passes.
>     - Tests: `tests/test_l1_land_only.py` (8).
>   - **Still to do:** a post for work with no post, so the board shows it as Done (today the merge commit is the
>     record); `gh_pr.py merge` retired or kept only for the owner's own use.
>
> **T2** (author Claude Code (`web`), verifier Claude Code on `cli` (rule 6: runner, probe, landing), built (PR #12's branch), to verify on `cli`)
> Tests declare what they need: the runner says "not checked here" (never a pass or a red on main), `--as <platform> --list`, `land` writes it in the merge; the plan onto the board (`plan_to_board.py`), a landed job in Done (`docs/cleanup/T1-plan-2026-12-10.md`)
>
> **CA1** (author Claude Code, verifier a `web` session, todo)
> No refusal a project or runtime cannot clear: done's capability-matrix check only in the kit's repo; the guard's trunk-push and `rm -r` rules read the command's real target; no "ask the owner to run it" where he has no terminal; `plan_to_board.py --dry-run` without a board; `attach` clones on a computer (`docs/cleanup/command-audit-2026-12-10.md` § 1)
>
> **CA2** (author Claude Code, verifier a `web` session, todo)
> No land or verdict that checked nothing: `land`/`step complete` refuse when no suites are named (`kit.land_suites` from install), never "suites: off" by absence; `reviewed` refuses an unknown review id or a step not complete; `trains close` needs `--why` and no open step; a measure never records a refusal's size (`docs/cleanup/command-audit-2026-12-10.md` § 2)
>
> **CA5** (author Claude Code, verifier a `web` session, todo)
> A failed command leaves nothing: `launch` writes its prompt on the step's branch and undoes its worktree and branch when the start fails; a checkpoint stages the step's files, never every untracked file (`docs/cleanup/command-audit-2026-12-10.md` § 5)
>
> **F2** (author Claude Code, verifier a `cli` session, todo)
> A suite this runtime cannot run is owed, not a reason to wait: `land` notes it on the merge (git note `kit-tests`, "owed: <suite> (needs board_copy)") and lands; the next `land` on a runtime that has the need runs the owed suites on its merged tree with the rest; green clears them; red is bisected only among the commits since the suite last passed, and the commit that broke it gets the fix job. Replaces T2's `--verified-by` demand for not-checked suites (owner, 2026-12-10)

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
LD: builds on MB (F2, CA2, CA5 landed), LQ1 (land queue, launch cleanup) and GC1 (land claims, re-merge, branch drop); LD does only what none holds: CA1 (guard trunk-push and rm -r read the real target, no owner-terminal asks, plan_to_board --dry-run, attach clones), SV1 (snapshot before checkout --/restore/reset --keep), L1's leftovers (a post for postless lands, gh_pr.py merge retired) and the cli verification of L1/T2
