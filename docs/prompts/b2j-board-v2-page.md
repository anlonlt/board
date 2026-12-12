Board, part B2j: Board V2 page. Train `owner`. Your step's post: `b2j-board-v2-page` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post b2j-board-v2-page`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `claude/determined-fermi-iovqgn`: `git clone -b claude/determined-fermi-iovqgn https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin claude/determined-fermi-iovqgn && git checkout claude/determined-fermi-iovqgn`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. V1: Owner-facing fields on posts + `_now`/`_playbook`/`_blueprint` cards
2. V2: Home: Tracks + "Your call" strip + two-line Job rows + one-row header
3. V3: Job card in the sheet / OS window
4. V4: Domains on Home (after P5.2)
5. V5: The Library: Playbook + Blueprint in the document viewer
6. V6: Owner-fields contract + phone checks

> **V1** (author Claude Code, verifier Antigravity, todo)
> #### V1 Owner-facing fields + view cards (baton; after P1.3a and P1.4)
> - **`board_store` writes onto each post** `view_state` (from `state.view`), `stage`, `items` (`{done, total, now}`) and
>   `waits_on`, on the writes that change them. **No per-Job card documents:** a `_job/<id>` id would be encoded on the
>   Artifact, rejected by the server's routes and dropped by `kit_artifact_sync.py:147`, and it would double the posts.
> - **Cross-post cards:** `_now`, `_playbook` and `_blueprint` (and `_domains` after P5.2). They are small (lead lines,
>   ≤ 7 per group + "N more") and rebuilt when their inputs change.
> - **All boards:** in "all" mode, `board_server.py` and `artifact_repos.js` merge each repo's special documents per
>   repo, so attached boards never overwrite each other in `state.special`.
> - **Tests:** `tests/test_view_fields.py`: every shown state equals `state.view`; sizes are capped; a rebuild is
>   idempotent; all-boards mode keeps each repo's cards.
>
> **V2** (author Antigravity, verifier Claude Code, todo)
> #### V2 Home (after V1 and V1b; Antigravity)
> - V-a, V-c, V-d, V-e, V-h on today's Trains view:
>   - the "Your call" strip with Focus gestures and the empty-state line;
>   - Track blocks with capped segment headers;
>   - two-line Job rows with the reason a Later Job waits;
>   - the one-row header.
> - The Stage bar fills in from P2.2; until then it shows Brief and Land only.
>
> **V3** (author Antigravity, verifier Claude Code, todo)
> #### V3 Job card (Antigravity)
> - In the existing post sheet (phone) or OS window (desktop), never a separate screen.
> - **Layer 1** stays open: state, Stage bar, Item checklist (live), Track and Domain chips, the lead paragraph, the
>   verdict chip (Pass / Rework).
> - **Layer 2** is the folded audit sections. Only the current Stage's section opens by itself (V-h).
>
> **V4** (author Antigravity, verifier Claude Code, todo)
> #### V4 Domains on Home (after P5.2; Antigravity)
> - V-i: Tracks grouped under quiet Domain headers, strengthens vs repairs when unfolded, with learnt folds.
>
> **V5** (author Antigravity, verifier Claude Code, todo)
> #### V5 The Library: Playbook and Blueprint in the document viewer (after P4.1 for Playbook, P3.3 for Blueprint; Antigravity)
> - V-g: the drawers, the sections, the flow strip with 3-segment clusters, veto taps, Decisions that fold to
>   because/rejected/quote, Blueprint module cards with Job chips and P5.1 flags.
> - **The one new capability the viewer needs:** interactive structured sections (strip, pills, veto buttons, Job
>   chips) rendered beside Markdown.
> - Vetoable changes are mirrored into "Your call"; there is a `.newdot` on the Book icon.
>
> **V6** (author Claude Code, verifier Antigravity, todo)
> #### V6 The owner-fields contract + phone checks (with V2; Claude Code)
> - **`tests/test_owner_fields.py`:** a positive contract over an explicit `OWNER_FIELDS` list (about 12–15 fields:
>   `view_state`, `stage`, `items`, `waits_on`, `title`, `lead`, `train`, `domain`, `default_option`, `due`, `verdict`,
>   `activity`…). Each must be written by `board_store` **and** rendered in the DOM. Internal bookkeeping keys (117
>   distinct keys live today) are not listed and not policed, so this does not become another busywork test.
> - **Phone checks, added to the existing page tests:**
>   - `test_page_ux.js`/`test_page_layout.js`: the header is 1 row at 390 px (V-e); only the § 12 animations run (V-b);
>     ≤ 7 Jobs per group, and line 2 only on Running/You (V-d); the empty "Your call" line (V-a); the own-tap overlay
>     (V-f).
>   - `test_page_speed.js` on Home.
> - **Kept safety net:** `test_page.js`, `test_page_layout.js`, `test_page_speed.js`, `test_page_body.js`,
>   `test_page_ux.js`, the server-driven phone checks, `test_strings.py`, `test_no_emoji.py`, `test_sections.py`,
>   `test_checklist_features.py` (which slices `renderBody` out of T, as `tests/sections_render.js` does).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
