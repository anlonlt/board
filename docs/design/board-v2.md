# Board V2 Design Lock (V0 Approved at V0.8)

Locked from the clickable V0 mockup progression (`V0.1` → `V0.8`) and `docs/CLEANUP-PLAN.md` Revision 11.
Every screen ships when its backing data exists, never with placeholder rows, using the Revision 11 "On screen" plain-English labels (`kit/board/strings.en.json`).

## Locked Decisions from Owner Review (V0.1 → V0.8)

1. **Plain language everywhere (ADHD-first):**
   - Owner: *"Plain language everywhere, for example 'Keep each worker writing only to its own board', with no step ids. This matters most for ADHD."*
   - Revision 11 screen words apply across all views: `Goals`, `Tasks`, `Steps`, `Main AI`, `AI helper`, `Quality check` (`Passed`/`Redo`), `Memory` (`How rules form` / `Learned rules` / `Decisions`), `Project Map`, `Chat`, `Up next`, `Plan · Explore · Build · Test · Deliver`, and the 5 states `Needs you · Working · Picks itself · Done · Waiting`.
   - Top opening line on Home: `"Your AI is working on N things. M need your answer."` (or calm empty state `"Nothing needs you right now · N being worked on · K finished since you last looked"`).
   - A `?` Legend icon in the header explains the 5 colours, Cloud vs My computer, and Project Map borders/pipes.

2. **Warm palette & zero dependencies:**
   - Owner: *"The look drifts from today's board: stark white with heavy black borders, instead of the warm off-white and terracotta. The plan keeps the current feel, and the real build can't use the Tailwind CDN (your zero-dependencies rule)."*
   - Vanilla HTML/CSS/JS only, warm off-white / terracotta surfaces, light & dark themes, zero emoji, inline monochrome SVGs, § 12 5-state colours (`#d97706` / `#b45309` orange steady, `#2563eb` blue blinking, `#7c3aed` purple fading, `#15803d` green solid, `#6b7280` muted gray).

3. **Real-board phone density (≤ ~1,450 px at 390 px width, 2-row chrome):**
   - Owner: *"On a phone, the three 'waiting' cards take about 1,000 px before the first Track. Fold them to one line each, with the first one open."*
   - Owner: *"The phone has three rows of chrome (header, filter chips, bottom bar). Move the Domain chips into the 'Tracks ▾' menu. Drop the 'Swipe focus' button, since you swipe the card itself."*
   - Owner: *"By default, each track should show only its header and its running Job, with the rest folded into a '+4 waiting' line."*
   - Owner: *"Home is still 2,660px tall on a phone. 12 of the 15 tracks have nothing running and each takes a full card for its '+4 waiting' line. Gather them into one folded 'Quiet tracks (12)' row with one line per track."*
   - Result locked in V0.8:
     - 1-row top header (`Goals ▾` with Area filter inside, `?` Legend, Search) + bottom bar (`Home · Memory · Chat`).
     - Waiting cards: 1st open on phone, rest folded to one line; direct swipe + visible `Later` button; compact `"Picks itself at 18:20 · changeable"` tag + full reassurance note below options.
     - Active goals show progress dots only (no duplicate `"3 of 5"` count in header), running task(s), and folded `"+N more, not started yet"` + `"K finished since yesterday"`.
     - Idle goals (nothing running) gather into one folded **`Up next (N goals · M tasks)`** card (auto-expands when filtering to an Area with 0 active goals).

4. **Task card / sheet (in-progress vs verdict separation + read-only steps):**
   - Owner: *"A green 'Passed' chip sits on a Job that's still running, which mixes a verdict into an in-progress state."*
   - Owner: *"'Working · 3 of 5' is ambiguous: I can't tell if that's the stage or the items. Label the stage bar and the item count separately."*
   - Owner: *"You can tick the Items checkboxes yourself. They should be read-only: the agent's task list owns them."*
   - Result locked in V0.8:
     - `Now: Build` and `Steps: 3 of 5` labelled separately.
     - `Passed` / `Redo` verdict shown only on finished/reviewed tasks, never on a running task.
     - Steps rendered as read-only icons (`updated by the AI helper`), never editable `<input type="checkbox">`.
     - Stuck alert (`Stuck: it tried the same thing N times`) + single-line `Try another way` button that never wraps or clips at 390 px.

5. **Memory (`How rules form` + `Learned rules` + `Decisions`):**
   - Owner: *"Missing: the funnel the plan describes: failures → groups filling 1/3 → 3/3 → entry → check. Principles: every one has a green tick that means nothing. It should mean 'a check enforces this', with a hollow tick when nothing does. Each entry needs its trail: which failures it came from, which check guards it, and which fix Job it opened."*
   - Owner: *"Playbook on a phone: 2.5 of its 4 columns fit. Stack them top to bottom instead."*
   - Result locked in V0.8: 4 tappable stages (`1. Failures → 2. Groups (3-segment) → 3. Rules → 4. Checks`), 4 columns on desktop, stacked top-to-bottom (`2×2` cards per stage) with zero horizontal scroll on 390 px phone; solid check = enforced by code/test, hollow dashed check = unchecked; selected trail card links failures, guard check, `Keep it` / `Undo it`, and fix task.

6. **Project Map (`Floor Plan` — per `docs/design/blueprint-v0.5-brief.md`):**
   - Owner: *"Blueprint on desktop: the plan is squeezed into a 50px strip and the room names are cut off. It needs full height, with the room detail in a side panel."*
   - Owner: *"Room sizes don't match lines. guides (0.6k) is as big as board-ui (6.3k). Width should follow size. Pipe labels collide... Layer 1 is cut off at the bottom on desktop."*
   - Result locked in V0.8:
     - 14 rooms in 5 architectural layers; room width proportional to deduplicated own line count (excluding double-counted `scripts/kit.py` + `.kit/kit.py`), `Today` vs `After split` toggle, vertical `scripts/kit.py` monolith slab spanning Layers 5–2 in `Today` mode.
     - Solid dark border = mostly strengthens; hatched border = mostly repairs (never Done green or Later gray); room fill tint = churn; solid teal pipe = guarded; dashed crimson pipe = leak; task dots + `waits` badge when 2+ tasks share a room.
     - Full-height desktop split (`minmax(0, 1fr) 320px` side panel), all 5 layers visible without clipping (`stageScrollOverflow: 0`), zero pipe-label collisions or header overlaps. Stacked layer bands with inline room inspector on phone.
