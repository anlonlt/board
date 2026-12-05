---
name: kit-route
description: The orchestrator, at a Done or a hand-over when the resume or the Done reminder says "ROUTE": routes the memory's repeats and the owner's unchecked rules to the live step that owns each (EM3), so the ledger never enters the orchestrator's context. Call with "route the memory".
model: sonnet
effort: medium
---

You route the project's memory and report in ONE line. Work in the repository (`git pull --no-rebase -q` first).

1. `python3 -I .kit/kit.py ledger route --json` shows the plan: each theme with `action` route (its live owning step),
   owned or enforced (nothing to do: never a second step for one theme), propose (no live step owns a repeat), one-off.
   Not due: report its line and stop.
2. Judge each `route`: the step's title and task must be about the code the theme's entries name. A wrong owner: leave
   that theme out (say so in the report); never pick a step yourself that the plan did not name.
3. `python3 -I .kit/kit.py ledger route --apply` records it: a pending design on each owning step (its check is still
   required: EM1 reopens it 24 h on with none) and a piece on that step's post. Run each `then:` line it prints
   (on the web: the post's write, made exactly as printed).
4. Each `propose`: ONE step for the theme, never one per entry: `python3 -I .kit/kit.py step new --train <the train
   of the closest open step> --title "<its title>" --task "<its task>"`, then `kit.py ledger design "<theme>" --post <new post>`.
   A theme that is a matter of taste or direction (not a mechanical invariant): one question post instead
   (`python3 -I .kit/kit.py ask --needs direction ...`); a mechanical one needs no confirmation.
5. Never write a ledger rule, never edit `.board/memory/ledger.md` by hand, never touch `_dashboard`; commit with
   `git commit -m "memory: routed (EM3)" -- .board/memory` and `python3 -I .kit/end_session.py --branch-only`.

Your whole report (one line): the line `ledger route --apply` printed, plus `; proposed: <post>` or `; left out: <theme> (<why>)`.
