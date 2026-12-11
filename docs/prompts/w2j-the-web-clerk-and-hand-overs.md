Board, part W2j: The web clerk and hand-overs. Train `web`. Your step's post: `w2j-the-web-clerk-and-hand-overs` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post w2j-the-web-clerk-and-hand-overs`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. A1f: The web clerk in the kit: started on Haiku at low effort by the kit (`handover.py`'s web call passes no model; only Harmonize's `next-clerk.py` sets it), wake by `ArtifactComments` `watch`, automatic hand-over at 80k
2. H1: `resume` shows the branches not yet landed (git) and the plan's open rows: no hand-over document is ever needed, no GitHub read
3. H2: A hand-over reads what its successor will read (`resume`), and stops on a gap
4. W2: Headless and mixed: the clerk follows where the owner talks; lead and runner by platform, tested; the board server runs without its page
5. CA7: No host or runtime assumed: the part's clone line from origin as it is (not only GitHub); done's next line names the runtime's message tool from `platform.py` (`docs/cleanup/command-audit-2026-12-10.md` § 7)

> **A1f** (author Claude Code (`web`), verifier Antigravity, todo)
> The web clerk in the kit: started on Haiku at low effort by the kit (`handover.py`'s web call passes no model; only Harmonize's `next-clerk.py` sets it), wake by `ArtifactComments` `watch`, automatic hand-over at 80k
>
> **H1** (author Claude Code, verifier a `web` session, todo)
> - **H1 `resume` shows the cleanup's own state** (2026-12-10): cleanup PRs have no board post (rule 7), so `resume` never
>   showed them, and a session wrote its hand-over as a document, stale the moment a PR moved. `resume` reads, in git
>   only (L1: no second record to check, `kit.py find` stays whole), the branches on origin not yet on the trunk (each
>   with its last commit's title and date) and the status table's rows not `done`, one line each, in its "Work not on
>   the trunk yet" section; `--brief` counts them. Tests: a fixture with two unlanded branches and three open rows prints
>   five lines; a landed branch is not listed.
>
> **H2** (author Claude Code, verifier a `web` session, todo)
> - **H2 A hand-over reads what its successor will read** (owner, 2026-12-10: "should any handoff automatically run
>   resume to check what the session that succeeds it gets the right information?"). `handover.py`, before it stops the
>   session, runs `resume --brief` and `resume` for the role and checks: both exit 0; the brief is under BRIEF_BYTES and
>   the full read under what a session gets inline (TOOL_OUTPUT_FITS_CHARS); the owner's rules a role needs are in the
>   brief (M1); everything the session holds open appears in it: its tasks not completed, its branches not on the
>   trunk, its open PRs, its unanswered questions to the owner. A gap is said and the hand-over stops until it is fixed
>   (D6) or put on the board, where `resume` shows it. On 2026-12-10 this would have caught at once that the brief held
>   none of his rules and the full read printed them past the cut. Also: `handover.py`'s docstring drops
>   `state/orchestrator.md` (CL28: memory holds only what no post holds). Tests: a fixture session with an open task
>   the board lacks is stopped and names it; one whose brief is over 3,000 bytes is stopped; a clean one hands over.
>
> **W2** (author Claude Code, verifier a `web` session; `agy` when available, todo)
> - **W2 Headless and mixed setups** (owner, 2026-12-10: "use a cli as a runner, and claude code web as lead, or the
>   opposite, or use the antigravity app as a lead, or as a runner, without always being able or wanting to open up the
>   board's page ... never opening board, but everything syncing anyways"). What exists: the roles (lead, part, runner,
>   consultant, clerk); the leader lease (a CLI or `agy` lead holds it, a web lead is subordinate while it does, `agy_web`
>   is worker only); the board's data in git (`board-mirror`), reads and post/comment writes falling back to the git
>   copy when no server answers (CL16), except `done`'s proof gate, which needs the board server. What is missing:
>   (1) the clerk is one project-wide switch (`kit.parts.clerk`), but its need is not a platform's: it is where the
>   owner talks: board comments need a clerk to carry them to the lead; talking to the lead in chat needs none. The
>   setting becomes `kit.owner_talks: chat | board`, and `up`, `install` and the lead's template follow it (PR #12's A1f
>   part 2, "the orchestrator refuses to run without a confirmed clerk", holds only under `board`); (2) the
>   board server starts without its page or a CLI (`./.kit/up --headless`), so `done`'s gate is there for a lead that
>   never opens the page; (3) a matrix test of the combinations he named (lead web + runner CLI, lead CLI + runner web,
>   lead `agy` app, runner `agy`), each landing one fixture step through git with no page opened (P3.4e's matrix, made
>   real); (4) the 10 real steps of Phase 5's gate run in his own way of working: chat with the lead, no clerk, no page.
>
> **CA7** (author Claude Code, verifier a `web` session, todo)
> No host or runtime assumed: the part's clone line from origin as it is (not only GitHub); done's next line names the runtime's message tool from `platform.py` (`docs/cleanup/command-audit-2026-12-10.md` § 7)

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
