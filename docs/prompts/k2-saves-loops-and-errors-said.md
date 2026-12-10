Board, part K2: Saves, loops and errors said. Train `checks`. Your step's post: `k2-saves-loops-and-errors-said` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post k2-saves-loops-and-errors-said`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. P2.3b: The work-in-progress bound back, with a save that cannot race (own index, `refs/wip/`)
2. P2.4b: LG1's loop kinds back, as notices
3. N5: Work done by hand again becomes a script: the rule (his words of 2026-11-26) and its detector at Stop
4. O3: No output discarded on a failure path, as one check, not a patch per place (the owner, 2026-12-10: "discarding output is a common theme"; CL46, R8, the funnel; on 12-10 `land`'s rerun on main threw away the failing suite's text and the profile it detected, and five hand runs found it): a lint fails any subprocess call whose result leads to a refusal, a FAIL or a red, and whose captured stdout/stderr is not in what is printed; `land`'s refusal shows the main rerun's last lines and the detected platform
5. O4: Installable by anyone: no Harmonize code in what the kit ships
6. CA4: Text that is true and exits right: the deletion footer only on deletions; `hold` says the rule its `--why` failed; `land` on a planned step says planned; rc=1 on every not-found; bad JSON said in one line; no cut URL, no `None`; the index names real paths (`docs/cleanup/command-audit-2026-12-10.md` § 4)

> **P2.3b** (author Claude Code, verifier Antigravity, todo)
> #### P2.3b The work-in-progress bound, without the race (audit 2 round 2, R4)
> - Source: `docs/cleanup/audit2-round2-code.md` / `audit2-round2-records.md` (owner, 2026-12-08). P2.3 moved the WIP save from every `wip_minutes` (5) to Stop only, to avoid racing the agent's own commits
>   (`index.lock`, measured). The bound went with it: a session cut mid-turn loses the whole turn. Restore the 5-minute
>   bound with a save that cannot race: its own index (`GIT_INDEX_FILE`) and a ref under `refs/wip/`, never the
>   working branch's index; measured on the race that P2.3 recorded.
>
> **P2.4b** (author Claude Code, verifier Antigravity, todo)
> #### P2.4b LG1's loop kinds back, as notices (audit 2, #9)
> - Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). LG1 caught 43 of 43 real loops with several kinds; P2.4 kept only the exact repeat. Restore the other kinds
>   (cycles, a refused call retried, a trunk chase) inside `observe.py` as one-line notices, measured again on the
>   recorded loops; the part lockout stays removed: the owner chose notices only (2026-12-08), recorded as P2.4's reason.
>   The trunk chase's two limits, `TRUNK_MERGES` and `TRUNK_MINUTES` (sourced by `scripts/measure_limits.py`), go back
>   into `tests/test_ms1_measured_limits.py`'s `HEADLINE`, taken out on 2026-12-08 while they are absent.
>
> **N5** (author Claude Code, verifier Antigravity, todo)
> - **N5 Work an agent does by hand again becomes a script** (owner, 2026-11-26 17:52, Claude Code chat: "another
>   thing that would help with context would be for AI to have the reflex to automatically script anything that it might
>   deem useful, anything that that AI thinks is probable it would be reused ... Seems like ai would've never had that
>   token efficiency planning unless I explicitly asked"; asked again 2026-12-09, "Yes").
>   - **What happened to it:** the session that heard it proposed a detector (`kit.py repeats`) and a part's rule. Only a
>     report was built (M6: `usage.py repeated_sequences`; P4.1b: one line in the orchestrator's brief, kit commands only,
>     3+ sessions); the rule never was, and no ledger held it (this project's ledger began 2026-11-27 02:44 UTC). On
>     2026-12-09 one session built and sent a pull request by hand 7 times, synced `.kit/` by hand about 6 times and
>     redid the runner's own "red on main too?" rerun by hand 4 times: nothing flagged it.
>   - **The rule** (a ledger `R` entry with his quote, landed with its check, never before: a quoted rule with no check
>     turns `test_em2_ledger_checks` red): a task an agent expects to do again becomes one script with one entry point
>     (a kit command when it is the kit's), before its third time; a kit command that exists is used, never redone by hand.
>   - **The detector**, in `usage.py`'s Stop read (the one R21's breaches use; no new hook): every command of the
>     session normalized (tool, program, sub-command, flags; ids, paths, hashes, numbers and quoted text removed; a
>     heredoc by its first statements); a shape run 3 times in one session, or in 2 sessions, that no script or kit
>     command replaced, is one breach row of N5's rule (R21: logged as the session's own fault, never printed into it,
>     never a stop), with the shape and its count. `distil.usage_lines` reads all commands, not only the kit's.
>   - **The reflex:** one line in the part and orchestrator briefs: "a thing done twice by hand is scripted before the
>     third (N5)". The detector makes it measured, not hoped for.
>   - **Tests:** a transcript fixture with the same `curl ... api.github.com/.../pulls` shape 3 times is one breach;
>     two different shapes are none; a script written after the second run closes it; a heredoc's shape is its first
>     statements; the kit-only filter is gone from `usage_lines`.
>
> **O3** (author Claude Code, verifier Antigravity on `cli`, todo)
> - **O3 The funnel's errors said** ("why does this keep breaking?", 2026-11-22, 11-26, 11-27): retaking a dead funnel
>     is built, but `_take_funnel` swallows every error (`board_server.py:4307`), against R8. It says each failure with
>     its cause, and each break is a redo row (the kit's own fault), so its repeats are counted.
>
> **O4** (author Claude Code, verifier Antigravity, todo)
> - **O4 Installable by anyone** ("it shouldn't keep what we're internally testing with harmonize", 2026-11-24):
>     the census read `kitcore/doctor.py:459-497` as "still runs Harmonize's story checker". Checked 2026-12-10: it runs the
>     project's OWN checker (`kit.memory_check` in its config, else a `story`/`memory` skill's `scripts/check.py` when one
>     exists), generic adaptation (goal 7: adapted to how they already work) shaped on Harmonize's layout, and nothing in
>     a project with no such file. Not a bug. Left: say it as a project's in its docstrings, document `kit.memory_check`
>     as the way, and keep project names to origin comments (29 files, harmless).
>
> **CA4** (author Claude Code, verifier a `web` session, todo)
> Text that is true and exits right: the deletion footer only on deletions; `hold` says the rule its `--why` failed; `land` on a planned step says planned; rc=1 on every not-found; bad JSON said in one line; no cut URL, no `None`; the index names real paths (`docs/cleanup/command-audit-2026-12-10.md` § 4)

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
