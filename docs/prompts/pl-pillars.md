Board, part PL: Pillars. Train `pillars`. Your step's post: `pl-pillars` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post pl-pillars`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. P5.1b: Step 0 reads the whole project, wherever it lives (sources, routes, snapshot)
2. P5.1c: The carte and the step-0 survey measured blind (`map3`)
3. P5.2: Pillars: `pillars.md`, contributions recorded at `land`
4. P5.3: Automatic pillar distillation (same engine as P4.1)
5. P5.4: Orchestrator priority by pillar; sprawl and fix-takeover signals

> **P5.1b** (author Claude Code, verifier Antigravity, todo)
> #### P5.1b Step 0 reads the whole project, wherever it lives (owner, 2026-12-08; parallel-safe: `step0_scan.py`, `kit/kitcore/_map_*.py`, `step0/`)
> Built on what step 0 already has, never beside it: `detect_mcp_readers` (`MCP_READER_RULES`: Microsoft 365, Outlook,
> Gmail, Drive, Notion, Linear, found from links and configs), the M9 inventory in `.board/map` + `workflow.md` (runners,
> remotes, services, data sources, browser profiles, secret locations, each with a check or a browser probe), and the M4
> readers (code, Power BI, Markdown/LaTeX/Word, any folder).
> - **What it lacks today:** the connectors are a fixed list guessed from text, not the ones this session has; a found
>   link is named, never read (no Google Doc, Sheet, Drive folder, Claude Project, Notion page reaches a reader);
>   `.xlsx`, PDF and slides are listed by name only; a source nothing can read is silent.
> - **1. Where it lives.** Step 0 asks once ("where does this project live?") and adds what it finds in the repo. Each
>   answer becomes a `source` thing in the M9 inventory (kind, URL or ID, owner, who can read it): `workflow.md` stays
>   the one page with the links to everyone and everything.
> - **2. How each is read, in this order:** (a) a connector this session actually has (the AI lists its own tools; the
>   six rules become a table of URL patterns to connectors, open-ended); (b) an export or API the project already uses
>   (`gh`, `gcloud`, a CLI on the runner list); (c) a browser, as the last resort: Playwright on web, Claude in Chrome
>   on the owner's machine, Antigravity's Chrome on `agy`, with the browser profiles M9 already finds; (d) the owner, in
>   one question naming what to export or share. The steps per kind of source live in one guide (`step0/sources.md`),
>   not in code: the AI fetches, because no script can call a connector.
> - **3. A snapshot the readers run on.** Whatever is fetched lands in `.board/sources/<source>/` in a readable form
>   (Docs → Markdown or `.docx`, Sheets → `.csv`/`.xlsx`, PDF → text, a chat → Markdown), with a `manifest.json`: origin
>   URL or ID, version or modified time, when, by which route, and **what could not be read and why** (a Claude Project
>   is read only in part: from one chat the AI sees its instructions and the files in that chat, never a list of all of
>   them). The M4 readers run on it unchanged; three small readers are added: spreadsheet contents (sheets, headers,
>   row counts, cross-file formulas), PDF text, slides.
> - **4. Back to the source.** Every thing and card keeps its origin link, so the board points at the live file, not
>   the copy; `--check-external` asks "changed since the snapshot?" from the version in the manifest.
> - **Output:** the same as today plus the sources: `workflow.md`, `.board/map`, `architecture.md`, `carte`, the first
>   memory, and the confirmation question listing every gap.
> - **Tests:** a fixture per route (a fake connector export, a fake browser capture, an owner-dropped folder): each
>   reaches the readers, and a source nothing could read shows as a gap in `workflow.md` and the question, never as an
>   empty section.
> - **Accept:** on Harmonize, step 0 lists its Hugging Face store and GitHub as sources with a route each, and every
>   gap is named.
> 
> **When Phase 5 starts:** P5.1 is parallel-safe and may run any time after P1.1. P5.2–P5.4 start after P4.4, once the
> rebuilt kit has landed at least 10 real steps with no new self-policing train opened. They change how the
> orchestrator chooses work, so they must not ride on an unproven base.
>
> **P5.1c** (author Antigravity, verifier Claude Code, todo)
> #### P5.1c The carte and the step-0 survey are measured blind (`map3`; owner, 2026-12-08)
> - Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). `map3`'s blind A/B quality bar was deleted with `map_ab` in P3.3; nothing measures whether the carte or the
>   survey helps a model answer questions about a project.
> - Rebuild the measurement on `carte`: the same questions answered with and without the carte, graded blind, on two
>   real projects (this repo and Harmonize); the bar is the one `map3` set. It runs on demand and its numbers are kept.
>
> **P5.2** (author Claude Code, verifier Antigravity, todo)
> #### P5.2 Pillars and contributions
> - **`.board/memory/pillars.md`**: 3–8 pillars. Each has an id, a name, one line of what it means, the modules it owns
>   (from `carte`), its rank, and its last contributions.
> - **Every train** gets a `pillar` field (`kit.py trains new <id> --goal … --pillar <P>`). A train opened with no pillar
>   gets the one P5.3 assigns, shown in the brief.
> - **Contributions:** at `land`, the part's post gets
>   `contribution: {pillar, kind: strengthens|repairs|extends, what: "<one line>"}`, which `kit.py done` asks for in the
>   report.
>   - **A fix is `repairs` on the pillar it repairs, never a pillar of its own.**
>   - "Bugs", "fixes" and "kit guards" are not allowed as pillar names (a fixed list in `distil.py`).
> - **Pillar strength is what was added, not how many parts there were.** `state.pillar_view()` lists each pillar's
>   contributions over the last 30 days by kind. The card shows the `what` lines, not counts.
>
> **P5.3** (author Claude Code, verifier Antigravity, todo)
> #### P5.3 Automatic pillar distillation (the D8 engine)
> - **When:** `distil.run()` (P4.1) gets a second job, run at every landing.
> - **What it clusters:** the contributions' `what` lines, train goals, and the modules each part touched.
> - **When it proposes:**
>   - a new pillar, when a cluster of at least 3 contributions over at least 2 trains fits no existing pillar;
>   - a merge, when two pillars share most modules;
>   - retiring a pillar, when it has had no contribution in 60 days.
> - **How it applies:** at once, to `pillars.md`, as one commit on the landing, with a veto tap on the card (as for
>   principles).
> - **Ranking:**
>   - It adapts: the owner's explicit order first (a drag on the card, recorded as `owner_rank`), then how recently the
>     owner talked about the pillar (comments, Likes, questions).
>   - Part counts never raise a pillar's rank.
> - **First run:** seeds the pillars from `architecture.md` (P5.1), the README and the last 90 days of trains.
> - **Tests:** `tests/test_pillars_distil.py`:
>   - a new pillar is proposed after 3 contributions across 2 trains;
>   - a "bugs" cluster is folded into the pillars it repairs;
>   - a veto is never re-proposed;
>   - rank ignores counts.
>
> **P5.4** (author Claude Code, verifier Antigravity, todo)
> #### P5.4 Priority by pillar; sprawl and fix-takeover signals
> - **The queue ranks parts by pillar** (`state.queue_rank`, P1.3). For each part it uses:
>   - the rank of the pillar it strengthens;
>   - how weak that pillar is (few `strengthens` lately);
>   - the owner's explicit priority, which always wins.
> - **Three signals**, each one line in the orchestrator's brief, never a refusal:
>   1. **Sprawl:** a new train or part whose pillar is unknown, or a pillar outside the top 5 starting its third train
>      this month.
>   2. **Fix takeover:** `repairs` > 40% of all contributions over 7 days, or one pillar's repairs larger than its
>      strengthens for 2 weeks. The line names the module most repaired, and the step 0 survey checks it again
>      (the monolith case).
>   3. **Identity drift:** most contributions in 30 days go to a pillar the owner ranks below 3.
> - **Tests:** `tests/test_pillar_queue.py`:
>   - ranking follows the pillar order and owner overrides;
>   - each signal fires on a fixture of this week's real posts, where meta trains dominate.
> 
> ---

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
