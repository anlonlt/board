Board, part MB: Merge blockers and loops: nothing stops a land that should pass. Train `landing`. Your step's post: `mb-merge-blockers-and-loops-nothing-stops-a` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post mb-merge-blockers-and-loops-nothing-stops-a`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `tr`: `git clone -b tr https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin tr && git checkout tr`).

## The task
Merge blockers and loops first (the owner, 2026-12-10, in the orchestrator's chat: "So shouldn't priority be on what stops anything from merging or causes loops first ?"; comment tr-prio-1110). Each item stops a land today or makes a session redo one by hand.

Items (rows of docs/CLEANUP-PLAN.md § 0.3, moved here by TR: N6, F1, T1 from K1; F2, CA2, CA5 from LD; LM is new):

1. N6: The runner's `--since` selection is whole in a fresh clone (static imports when no trace is recorded)
2. F1: A flaky test is known once, not fixed by every session
3. T1: `test_cl37_usage` passes alone and under the runner (a detached child still writing when the temp folder is removed)
4. F2: A suite this runtime cannot run is owed, not a reason to wait
5. CA2: No land or verdict that checked nothing
6. CA5: A failed command leaves nothing: launch writes its prompt on the step's branch
7. LM: `land` on a moved main merges again and reruns only what changed

**N6**
> - **N6 The runner's selection is whole in a fresh clone** (found 2026-12-09): `run_all_tests.py --since origin/main`
>   selects a suite by the dependencies it recorded when that suite last ran in this clone; in a fresh worktree none
>   is recorded, so it picked 4 of the 11 suites a change to `kitcore/redo.py` reaches, and rule 6's gate passed on a
>   partial run. Fix: a suite with no trace here is selected by its static imports (the files it imports, and theirs,
>   read from the code) when one of them changed; the run says how many were picked that way. Tests: a fresh clone's
>   `--since` on a `kitcore/redo.py` change selects `cl89_redo`, `rf1_redo_log`, `cu1_one_pass`; a traced suite keeps
>   its trace.

**F1**
> | F1 | A flaky test is known once, not fixed by every session: a suite that fails and then passes alone on main is recorded flaky by the runner itself, no model call: the record is a git ref (`refs/kit/flaky/<suite>`), the one store every runtime's runner reaches without a model (a web session has no local board, and only its model can read the Artifact board); the push is the claim, atomic (the first wins, the others are refused): it names its session, which may fix it if cheap; a refused or existing claim reports "flaky (known, taken by S)" and goes on (one push against each parallel part fixing it; the record reaches the orchestrator for the next bug-fix job); later runs still run it and show a failure as "flaky (known)", never blocking, never skipped (owner, 2026-12-10) | Claude Code | a `web` session | no | todo |

**T1**
> - **T1 `test_cl37_usage` under the runner:** it fails under `run_all_tests.py` on `main` too
>   (`TwoRepoSessions.test_every_kit_command_offers_it_detached`: "Directory not empty", a detached child still writing
>   `__pycache__` when its temp folder is removed) and passes under plain `unittest`; the runner's rerun on main passes it
>   some of the time, so a change can be refused for it. The test waits for its child (or the child writes no bytecode,
>   `PYTHONDONTWRITEBYTECODE`) before cleaning up.

**F2**
> | F2 | A suite this runtime cannot run is owed, not a reason to wait: `land` notes it on the merge (git note `kit-tests`, "owed: <suite> (needs board_copy)") and lands; the next `land` on a runtime that has the need runs the owed suites on its merged tree with the rest; green clears them; red is bisected only among the commits since the suite last passed, and the commit that broke it gets the fix job. Replaces T2's `--verified-by` demand for not-checked suites (owner, 2026-12-10) | Claude Code | a `cli` session | no | todo |

**CA2**
> | CA2 | No land or verdict that checked nothing: `land`/`step complete` refuse when no suites are named (`kit.land_suites` from install), never "suites: off" by absence; `reviewed` refuses an unknown review id or a step not complete; `trains close` needs `--why` and no open step; a measure never records a refusal's size (`docs/cleanup/command-audit-2026-12-10.md` § 2) | Claude Code | a `web` session | yes | todo |

**CA5**
> | CA5 | A failed command leaves nothing: `launch` writes its prompt on the step's branch and undoes its worktree and branch when the start fails; a checkpoint stages the step's files, never every untracked file (`docs/cleanup/command-audit-2026-12-10.md` § 5) | Claude Code | a `web` session | yes | todo |

**LM** (new, the owner's priority of 2026-12-10, comment tr-prio-1110; no row in § 0.3 yet: the orchestrator adds it)
> `land` refuses when origin's trunk moved during its gate (`kit/kitcore/landing.py` `land`: "NOT LANDED: origin/<t> moved while it merged (nothing pushed)"; `land_branch` the same) and the session reruns the whole gate by hand: BG2 was refused 3 times on 2026-12-10. Build: on a refused push, fetch, merge the new trunk into the landed tree again, rerun only the suites the new trunk commits reach (the runner's own selection on that delta, plus the step's own check when they touch its files), and push again; a bounded number of tries, each said, never forced (CL85). Tests: a trunk that moves once during the gate lands on the second try running only the delta's suites; a conflict on the new trunk stops and says it.

CA5's evidence on this board: `launch` commits `prompt(<id>): generated from post ...` and a launch on main refuses a land running then (tr-prio-1110). CA2, CA5: `docs/cleanup/command-audit-2026-12-10.md` § 2 and § 5.
Touches (TR's triage): scripts/run_all_tests.py (N6, F1, F2), kit/kitcore/landing.py (F2, CA2, LM), kit/kitcore/launch.py + kit/kitcore/guide.py checkpoint (CA5), kit/kitcore/board_facts.py `reviewed` + kit/kitcore/steps.py `trains_close` (CA2), install.py `kit.land_suites` (CA2), tests/test_cl37_usage.py (T1). R26 paths: yes (baton).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
