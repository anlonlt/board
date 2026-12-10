# UI / board-page / viewer asks in the chats (fork slice)

Source: Gemini (Antigravity CLI) history, `ag2.txt` G79-G239 plus a few others, and the Claude Code chats' UI asks (C91,
C109). Checked in `~/board-v1a` (HEAD `3732ec368`, which contains origin/main `353d4b4ef`; 0 commits behind).
T = `kit/board/board.template.html`, S = `kit/board/shim.js`, B = `kit/board/board_server.py`, DP = `docs/DESIGN-PRINCIPLES.md`,
PLAN = `docs/CLEANUP-PLAN.md`. Searched with grep over T, S, B, `kit/board/*.js` tests, `kit/claude/`, `kit/templates/`,
`install.py`, DP, PLAN, both ledgers, and `git log --all -S/--grep`. kit.py find was not used. No suite was run.

Not in this slice (parent's): launch keywords (`board` vs repo name, G138b/G143), install/funnel setup (G75, G136),
runner attribution of cards (G127), tests at every change (G99), README content (G166b, G209-G210), step 0 (G106-G107, G220).

## Counts (distinct asks after merging)

| Class | Count |
|---|---|
| PRESENT | 70 |
| PLANNED | 2 |
| PARTIAL | 4 |
| REJECTED WITH A REASON | 1 |
| LEDGER ONLY | 0 (no UI entry in either ledger; the UI rules live in DP) |
| LOST | 0 |
| One-off fix (a bug he reported, a fix asked) | 20 |
| Non-ask (question, praise, withdrawn) | ~45 messages (G72-G78, G94-G95, G112, G129-G133, G141, G147, G156, G173b, G186, G190-G191, G196, G198-G199, G202, G216-G219, G223a, G238 and the like) |

## PARTIAL

| His words (short quote) | Ids, dates (2026-11-…) | Class | Evidence |
|---|---|---|---|
| "is it possible for it to be mcp website agnostic? ... gmail ... sharepoint" + "i can't have something that works somewhere with no equivalent somewhere else" | G207-G208 (22 09:24-09:27), G237 (22 12:51) | PARTIAL | The MCP Link Reader exists on the claude.ai Artifact only (`kit/claude/artifact_ui.js:188`, test `kit/claude/test_artifact_page.js`; commit e9adab1f9). The local/agy board (T, S) has no equivalent and no note saying why. Step 0 detection kept (`scripts/step0_scan.py`) |
| "the header ... should never be two rows" / "everything should fit in one row on mobile header" | G120 (21 04:24), G180 (22 05:42) | PARTIAL (rest PLANNED) | The page test still accepts two rows: `kit/board/test_page_ux.js:112` ("at most two clean rows"); T:870 "never a third". One row on a phone is PLAN V-e (Phase V), not built |
| "is there a pdf and audio/video post in demo to test?" | G226 (22 12:03); demo asks G139, G144-G145, G166a, G173 | PARTIAL | `install.py --demo` seeds viewer demo posts (`install.py:1887+`), but the media one is still titled "Planned: PDF & audio inline preview" though PDF/audio/video viewers are built (S:2556, S:4624). Demo post title also carries an emoji ("Try replying or tapping 👍"), against DP §3 |
| "related trains should show by their arrow and their position a split from a same origin" | G114 (21 03:01) | PARTIAL | Trains view groups by parent and counts children (T:3935-3972, `parentCounts`); a split is said in text ("also after X", T:2046). No arrow or drawn fork found (grep arrow/connector/svg in T) |

## PLANNED

| His words | Ids, dates | Class | Evidence |
|---|---|---|---|
| "the where we are card should actually be replaced by the all trains card" / later "replace the all trains card ... with the where we are card" | G123 (21 06:48), G152 (22 01:27), G192 (22 06:50) | PLANNED | PLAN Phase V "Reused with changes": `renderDash` and the Trains task lists merge into Home's Track blocks; the 17-row `#dash` wall goes (PLAN ~2775) |
| "labels ... would go directly under the title of every post, replacing all the date, train acronyms" | G123 (21 06:48) | PLANNED | PLAN V-d two-line Job rows (state dot · title; Stage bar · Item bar) |

## REJECTED WITH A REASON

| His words | Ids, dates | Class | Evidence |
|---|---|---|---|
| "relable the for you to do, waiting on you, news, done" (into action / question / idea) | G111 (21 02:15), G114, G120 | REJECTED WITH A REASON | Built as "Action…" in 38c6ee74a, then P3.7 (a6cb36fcc) set the screen words to "To do · Waiting for you · Updates · Done" (agent words Action · Your call · Updates · Done): PLAN glossary line 121 gives the reason ("Decisions" renamed so it cannot be confused with a Playbook Decision). T:1050-1053 |

## PRESENT

| His words (short quote) | Ids, dates | Evidence |
|---|---|---|
| "regularly take screenshots ... on mobile and computer view (you can use playwright)" | G79 (20 09:58), G80 | Playwright page tests `kit/board/test_page_*.js` at 390/411/1280 px; BOARD.md:62 `shot` field for visual work |
| lmarena "local welcome message in the ask the orchestrator ... AI specific" | G96 (20 19:35) | `kit/kitcore/welcome.py:12` WELCOME_RUNTIMES incl. arena; `tests/test_welcome.py` |
| where-we-are card generated through a links table, every post tied to a train | G110 (21 01:59) | `resolveClientLinks()` T:3943; `_dashboard`/`_trains` cards (`kit/board/kit_cards.py`) |
| priority as colour (red/yellow/green), hide the Ps | G111, G114, G120 (21) | T:398-411 priority edge bar, T:438 badges hidden (38c6ee74a "Hide P badges") |
| whole card in section colour, P as edge colour, never clashing with any palette | G114 (21 03:01) | T:398 "Whole-card section tint + palette-safe priority left edge bar" |
| "why is there a wall view kept?" (remove it) | G111, G114 | Removed in 137f462a2; no `wall` in T |
| trains view: most recent post of each train aligned, horizontal scroll, no train priority, no orange glow, train titles copied from where-we-are | G111, G114, G120 | `renderHorizontalTrains` T:3935; `trainTitleMap()` T:3859; no `glow` in T; `test_page_ux.js:143` |
| feed: a real feed, long posts "...see more", tap anywhere, stays open; tap body again to re-hide | G114, G120, G121 | T:463, T:4320 `ffeed-seemore` |
| feed: anything with a new dot first, then the sort (default priority) | G123 (21 06:48) | T:4570-4573 (`isNew` first, then `urgencyScore`) |
| ask the orchestrator as a message icon opening a popup, not a page | G114 | T:434 `#ask.icon-msg`; T:605 `.sheet.orch-popup`; test_page_ux.js:195 |
| no regression in the orchestrator window: threads not like posts, time kept, no "open in post"; "what is up with all the emojis" | G117 (21 03:37) | DP §3 zero emoji (T:425, T:1319); orch popup T:2585-2612 |
| big comment box, semi-transparent paperclip left, send right; search icon opens a bar | G118 (21 03:48) | T:892; test_page_ux.js:153 "send and attach beside the text, never over it" |
| "inspect git diff ... always shows diff unavailable" | G119 (21 03:54) | S:674 diff shown only when the body names a real commit; test_page_ux.js:212 |
| like = icon only, share = md download icon, done = check icon, remove = delete icon | G114, G120 | T:988-991 icon buttons; DP §3 |
| tables: columns adapt, scroll horizontally on a phone, words never cut | G120 | T:104 `.tbl { overflow-x: auto }` (38c6ee74a "adaptive tables") |
| lanes on a phone: one section at a time, swipe left/right switches | G120 | T:3816 |
| focus: swipe right = done/Like/default, left = end of deck; every question has a default | G120 | T:4524 swipe hints; `post_gate.py:149` refuses a question without `default_option` |
| focus hides search/sort/etc., X to the previous view, 1/x counter, arrow keys | G121 (21 05:14) | T:521/T:630 `.kit-focus-exit`; T:4878-4883 ArrowLeft (read-only keys per DP) |
| feed comment button with a count, comments as an overlay over the blurred feed, floating box | G121 | T:2288 count badge; test_page_ux.js:215-217 |
| opened post not too wide; text not stopping at three quarters | G121 | DP §1/§11; S:2323 `max-width:72ch` |
| board title renamed in place like a Google Doc, Enter saves | G122 (21 05:41) | T:4634 `boardTitleStorageKey`, contenteditable |
| feed: hold to select, square picker on hover; md download beside comment; train export | G122, G123 | T:613 "icon-only Selection Bar", `.kit-pick-sq` (11 uses in T); `exportMd` T:2427 |
| orchestrator: edit icon for multi-select export/delete; new discussion as an empty "+" thread; rename threads | G122, G123 | T:2986 export of selected threads; T:3003, T:3014; T:2587-2590 thread rename |
| like / reply / eye icons in comments, side by side | G122, G123 | T:1351-1352 eye icons, T:3162 |
| replying on a phone: the comment stays above the keyboard | G123 | T:3247, T:3709 `visualViewport`; test_page_ux.js:159-204 |
| where-we-are colours: you steady, runs blinks, default fades and alternates with its due date, later "waiting on X" | G123, G152 | T:193-215; T:1961 due alternation, T:4837; PLAN V0 "Decided (owner, 2026-12-09)" |
| live dot | G123 | T:614 `#status.kit-live-dot` |
| repo selector as a chevron beside the board title; an "all" option; last choice remembered | G137, G140 (22 00:30-00:38) | S:246-265 `kit-repo-wrap`, "All boards"; S:229-231 `localStorage kit_active_repo` |
| page refreshes itself after an update (no manual reload), never while typing or playing | G150 (22 01:21) | S:151-162 `triggerUiReload`; B:766 `notify_ui_reload` |
| "doesn't a draft ... autosave? if it doesn't, it should" | G151 (22 01:22) | T drafts (28 uses, e.g. `state.sizeDraft`, comment drafts) |
| a document viewer for every repo md file, not only posts | G153 (22 01:41) | S:1502 Repo Docs & Memory Reader; B:1507-1534 index |
| comment on the part of a document on screen, opens a discussion | G154 (22 01:55) | S:4782 "Comment on …" |
| reader: newest first, last-modified date, new dot, Google-Docs typography, working outline | G157 (22 02:13) | S:2378-2386 doc seen/mtime; S:3775; DP §11 |
| pick what to pin; "no emojis ... for anything we build here" | G158 (22 02:16) | S:2081, S:2167-2170 pin toggle; B:1510 `pinned_docs`; DP §3 |
| "where are the design principles, and why do i keep having to remention them?" | G159 (22 02:32) | `docs/DESIGN-PRINCIPLES.md` (13 principles); AGENTS.md has V PRs read it first (PLAN Phase V) |
| pointer-aware drawers (no sidebar button), scroll containment, movable/resizable windows, posts in windows, snap | G159 (22 02:32), G167 | DP §5-§7; S:713 window manager, S:1151-1220 |
| post windows resize their content; same comment box in windows | G160 (22 02:48) | S:907-1039 `.kit-post-win`; DP §1 |
| window size remembered per screen ratio (not phones); the URL keeps every open window | G161 (22 02:57) | S:734-764 aspect-ratio geometry; S:915 `wins=` in the hash |
| GitHub links to the board's repos open in the viewer; README rendered; zoom scales content | G162 (22 03:05) | S:4044 link intercept; S:2640 `--docs-scale` |
| phone viewer: no overflow, Android back gesture off, edge swipes open panes, thumb slide moves the selection, mirrored right pane, next category on overscroll | G163-G164 (22 03:14-03:22) | S:2098 `overscroll-behavior-x:none`; S:2640-2687 `switchToNextCategory`; DP §5 |
| pinch zooms content, not chrome (zero chrome) | G164, G239 | S:2598, S:2640-2722 |
| viewer runs HTML, shows images; phone / computer / `</>` modes | G166, G167 | S:2421, S:4822 |
| several viewer windows; snap only when dragged to an edge; shift-click opens a new window | G167 (22 04:05) | S:3089, S:3606, S:3703 `shiftKey` |
| picture gallery, multi-select, compare grid, draw-then-comment | G167 | S:2207 gallery bar, S:2193-2194 draw canvas, S:5216 "Annotate and comment" |
| comment over HTML says where in the page; the HTML pauses | G168 (22 04:37) | S:3204 hash in comment context; S:2469 `pausedIframe` |
| phone "computer view" of HTML: pinch and two-finger pan | G168, G171 | S:3359 `simZoom` |
| image viewer header fades to icon outlines | G168, G170 | S:2469 `photoIdleTimer`; S:5216 outline icons (`SVG_DRAW_O`) |
| image size remembered per dimensions; tap a post image to open it in the viewer | G168 | S:3997-4002 |
| agents told to link repo images instead of uploading a blob | G168 | `kit/templates/BOARD.md:27` |
| compare images inline in the post, pinch synced across them; the viewer works inline for every file type | G169, G172, G179 | S:1434-1440 `kit-inline-cmp`; S:5049-5050 "synchronize pinch-to-zoom across side-by-side compare groups"; S:709 inline md links |
| inline image/HTML viewers wider than the text on a computer; picture-size slider removed | G176 (22 05:16) | S:2326 `width:min(1080px,…)`; S:2258 `.pics-head .size{display:none}` |
| Link for AI as a link icon, snooze as an icon | G177 (22 05:24) | T:989 `#ai-share`, T:990 `#snooze` icon buttons |
| no pop-out button (shift-click instead); headers fit the phone's width | G178 (22 05:32) | S:3089; DP §1; `test_page_layout.js` |
| inline viewers resizable, size saved per type | G179 | S:713 window manager on inline embeds; DP §8 |
| tasklist view: coloured bullet per task, two lines shown, tap/hover unfolds the sections; tap again or another closes it | G183, G188-G189 (22 06:00-06:37) | S:2280-2298 `.kit-tl-item.open`; test_page_ux.js:123-141 |
| open a post from the task view in a window; windows survive changing views | G185 (22 06:10) | S:973 `openPostWindow`; S:830-846 |
| a card with a successor shows done in the trains view | G186-G187 (22 06:20) | T:3973-3980 `hasSuccessor` |
| every hover-only control has a phone equivalent | G188 (22 06:29) | DP §5 "each with its touch gesture" |
| multi-user: share link minting a token with a role; collaborator's own orchestrator channel; revoke shares; assign / "working on" hidden with 0 collaborators | G193-G201 (22 07:00-07:46) | S:5640 role select; S:5652-5678 shares list + revoke; B:2352 private channels; S:703, S:5490 claim |
| collaborator's AI identified (model, effort); their scripts and docs reach the owner's AI | G200 (22 07:44) | B:544-545; B:2630-2631 `/_api/posts/<id>/artifacts` |
| phone push notifications surfaced | G215 (22 10:32) | `kit/notify.py`; B:1398, B:3733 |
| PDF, audio, video in the viewer and inline | G223 (22 11:48) | `kit/board/vendor/pdf.min.js`; S:2556; S:4624 custom audio player |
| comments on PDF / audio / video say exactly where; a video comment carries frames before and after with times | G226-G227 (22 12:03-12:08) | S:4652-4686 `captureVideoContactSheet`; S:4419 page + region |
| PDF section headers feed the outline | G227 | B:1608 PDF outline extraction |
| our PDF renderer instead of the browser's; our own audio/video player | G230 (22 12:24) | pdf.js vendor; S:4624 `buildCustomAudioPlayer`, S:3831 `buildCustomVideoPlayer` |
| audio window not resizable; video bar above the edge; Like/Comment/Open in the media bar | G231-G232 (22 12:32-12:38) | S:1151 `kitNoResize`; S:3806-3851 `extraBtns: [like, comment]` |
| PDF: drag a region to highlight and comment, the same everywhere (no fallback), no dependency | G233-G237 (22 12:42-12:51) | S:4303 "Drag to highlight & crop any region"; S:3811 `onRegionCrop`; DP §13 |
| on a phone, inline PDF/audio/video edge to edge and centred | G239 (22 13:01) | S:2326; DP §1 |
| collapsible headers in long posts, the board learns which he opens | C91 (22 21:19) | T:1481-1493 `secLearned` (his toggles learned, `kit.py sections`); DP §8, §9 |
| the board has no character limit, only "say it once" | C109 (22 22:46) | `kit/templates/BOARD.md:66` "Say it once, on the board" |

## One-off fixes (a bug he reported; fix asked, not re-checked line by line)

G97/G113/G116 where-we-are card broken (3 times, 20-21: "why does it keep breaking?"; now covered by `test_page_layout.js` and `test_page_ux.js`), G124 funnel page reloading forever, G138 repo selector switching back, G142/G146/G148 + G291-G292 funnel stops ("why is it so unstable?"; B:4304-4340 retakes a dead funnel, tested in `tests/test_claims_notify.py`; note `_take_funnel` swallows every error, `except Exception: pass`, B:4307, against ledger R8), G149 badge on first load, G160 crash with three windows + orchestrator, G165 outline highlights the section above, G171 mirrored overlay in HTML computer mode, G174 "Link for AI" error, G175-G176 compare post full width / HTML white screen, G177 "open in viewer" blank and length extension broke posts, G180 header two rows, G181 size memory lost and "all the viewers seem to die after a while", G184 task button dead, G186 done posts shown running, G203 Artifact drop box blinking, G228 video reloads the page, G229 stray pills in the post header.

## Rows most relevant to his recurring problems

1. **Things that work in one place with no equivalent elsewhere** (G237, his rule): the MCP Link Reader is Artifact-only (PARTIAL above). Same pattern as his platform-leak complaints, in reverse.
2. **The where-we-are card broke three times in two days (G97, G113, G116)** and the funnel at least five times (G142, G146, G148, G291-G292; also C230-C235 in Claude Code). Both now have tests, but the funnel retake hides its own failure (B:4307), so the next break will again be silent.
3. **Header on a phone**: asked one row twice (G120, G180: "that should never happen"); the guard test allows two rows (`test_page_ux.js:112`), and one row waits on PLAN V-e. A test written to the weaker bar.
4. **Viewers that "die after a while" and size memory that does not stick (G181)**: fixed then, but no test names viewer lifetime or size persistence across a reload (grep of `kit/board/test_page_*.js` for size/geometry found only the train-fold reload check at `test_page_ux.js:141`).
5. **Demo still says "Planned: PDF & audio"** after the viewers were built (G226): a demo that does not follow the code, and an emoji in a seeded title against DP §3.
6. **Lane names went Action → back to To do** (REJECTED WITH A REASON): fine, but the reason lives in the plan glossary only; the original ask (G111: sections felt the same, too many posts in "news") is addressed only by PLAN V-a "Your call", still unbuilt.
