# Themes

The subjects the ledger revolves around (DS1; the owner, 2026-12-10: "Every theme would have two or three
principles ... only some of them would be invoked during session start, and others would come through certain
topics"). A theme holds 2-3 principles (`### T<n> (start|topic): <wording>`); a principle holds the ledger's
entries. A `start` principle comes at every session start; a `topic` one when a theme's `words` are in the
owner's prompt or the step's task, once a session. `owner:` lines are his words, from the entries' quotes.
Written by the distiller (`kit.py ledger group apply`), read by `kit/ledger.py` (`load_themes`); later
changes come as proposals he keeps or vetoes (`kit.py ledger confirm|veto G<n>`).

## Session conduct
words: absent, absents, bar, breach, breaches, decision, decisions, error, errors, fault, faults, ledger, lesson, lessons, limit, log, logs, measured, memory, missing, principle, principles, push, pushes, redo, redos, refuse, refuses, rule, rules, theme, themes, waste, wastes
entries: O98, O101

### T1 (start): A session works alone, pushes everything without asking, and never hides an error or says something is absent without searching for it.
owner: "Why the fuck does everyone keep asking me if they should push, when it's fucking obvious everything should always be pushed"
owner: "never hide an error"
entries: R6, R8, R20

### T2 (topic): Every breach, redo and waste is logged with its own fault, read from the transcript, and nothing stops or refuses the session to log it.
owner: "Isn't that literally a fucking failure if a sessions needs to redo stuff and waste tokens because of some stupid shit"
owner: "Anything that goes against the rule ledger is a breach, unless it follows the know problem rule"
owner: "Anything that can be prebaked into a command without costing a tool use refusal or forgetting a -- command specifier should be done"
entries: R7, R21, D16, O18, F40, D8

## Orchestration and parts
words: background, backgrounds, done, dones, launch, launched, launches, orchestrator, orchestrators, parallel, parallels, part, parts, plan, prompt, prompts, queue, redirect, relay, review, reviews, session, sessions, step, steps, train, trains, turn, turns, verdict
entries: O96, O99, O100

### T3 (start:orchestrator): The orchestrator never works in the foreground: every fix, run or land goes to a background session that runs in parallel, and a Done, verdict or redirect is relayed at once.
owner: "You're still not backgrounding stuff. If you're got a message queue like you do right now, is a failure"
owner: "So why are you skipping over the broken loop guard instead of fixing it ? Isn't it supposed to be a rule ? Why are you not listening to rules ?"
owner: "Why the fuck are you asking be the question??? Are you not on fucking auto mode ????"
entries: D15, F33, F36, R16, R17, F27, D13

### T4 (start:part): A part runs its step to done in one turn, says each message once, and takes only its own branch and post.
owner: "Why did you stop ? You're supposed to be running automatically !"
owner: "No, who cares is something changed ???? It force pushes its part, always, like wtf ?????? When you do a merge on GitHub, a part of code is added, that's it, so why the fuck are the constant merge … (R14)"
entries: D12, F60, O1, F38, R14

### T5 (topic): A step is proved on the owner's intent: read what already exists, cases before code, each proved by a test that can fail, and by a review where a test cannot.
owner: "Why did you skip the intent found part ? / Why did you rush ? What would make you not rush ? And what about the code ? Is there a part of the prompt that asks to evaluate what already exists ? / So … (O86)"
owner: "And would you have known to edit the matrix without me telling you ? Isn't carte supposed to help you know that ?"
entries: F24, O86, D14, F35

## Tests and landing
words: approve, approves, assert, check, checks, fixture, flaky, green, land, lands, main, mains, merge, merges, pytest, red, run, runner, runs, suite, suites, testing, tests, trunk, trunks, unittest
entries: D30, D31, D32, O97, D34, O102

### T6 (start:part): A part runs only its own step check and its break, through done, with its output written whole, and no session ever runs the full suite.
owner: "There was literally discussion about done running relevant tests, part applying general fixing, and then automatically running land that tests only what changed between the two ?"
owner: "running a full test suite is punishable by death. The suite command doesn't work if keep going is not added to it. Ever."
owner: "filters should never be used, and outputs should always be shown, no ?"
entries: D18, D7, D19

### T7 (topic): The trunk moves only through land, which runs the suites the change reaches once on the merged tree, approves it, and lands at once when others wait.
owner: "Wasn't there already a fix so lands reuse suites that already passed ? And not based on a new main or not, but based on if a file actually internally changed ? (And by change, not any type of ledger … (D22)"
owner: "Aren't you supposed to land it immediately, then do anything else after, so that all the other sessions can actually do stuff So shouldn't the fix land first so that the others don't waste time ? … (D9)"
owner: "If we know there is a problem, we shouldn't be running the problem just because"
entries: R30, D22, D9, D10, D29, D17, F47, D25

### T8 (topic): Tests are deterministic and measured: each checks the facts of its own case, is never rerun to pass, and a red is shown only where main really fails.
owner: "If a test has to run three times like the ledger break did, than it's the wrong design, the wrong test - code and tests should be deterministic, not need three repeats relying on uncertainty"
owner: "So my question is, why are there suits expecting a specific number of rows ? That goes against my no fixed text as a text rule, no ? Shouldn't have to update random tests just because we used the … (D21)"
owner: "anything test that is based on a part that didn't fully fix anything (as per the implicit goal part) or takes too long should always be deleted immediately and wait until a full part that fixes … (D5)"
entries: D20, D21, D5, O12, F99, R18

## The board and its posts
words: artifact, artifacts, boards, card, cards, clerk, comment, comments, dashboard, dashboards, drop, drop box, git, gits, mirror, mirrors, posts, share, sync, syncs, token, tokens, write, writes

### T9 (topic): Git is the one source: the board, its mirror and the Artifact are copies that follow it, and each AI's link reaches its post's drop box.
owner: "No sprawl, no double copies: git is the one store"
owner: "post-scoped artifact drop-box"
entries: D4, D1, D2, D3, R23

### T10 (topic): A board write never loops: a part's post is a plain overwrite, each merge or sync finishes in one pass, and every cost is said once, on the board.
owner: "All merge loops must be killed killledd killleeddddd"
owner: "likes should be the equivalent token cost of me saying yes in chat"
entries: R15, F49, F51, P10

## Interface
words: button, buttons, color, colors, colour, css, design, drawer, drawers, font, gesture, gestures, html, icon, icons, lanes, layers, layout, live, lives, markdown, mobile, page, pages, pane, panes, phone, phones, screen, scroll, svg, typography, ui, view, visual, window, windows

### T11 (topic): The page is built for the phone first: nothing leaves the screen, a gesture comes before a button, unused chrome fades, and scrolling stays inside its own box.
owner: "everything should fit in one row on mobile header instead of having to scroll"
owner: "there shoudn't be a button to pop out a post - we already have the shift click"
owner: "the header literally fades out, and the buttons become transparent"
entries: P1, P2, P4, P6

### T12 (topic): Every control is a monochrome icon with a label, the text is editorial, and state has one five-color language.
owner: "and what is up with all the emojis"
owner: "why does our markdown viewer look so ugly"
owner: "the labels you stays stuck, runs blinks, default fades on and off"
entries: P3, P11, P12

### T13 (topic): Windows and drawers follow the pointer and learn the owner per device, each post keeps two layers, and the page is dependency-free and live.
owner: "no sidebar should automatically open until i to the usual mouse or phone gestures"
owner: "basically like any window on computer"
owner: "on a forced refresh during update, the screen actually stays exactly the same"
entries: P5, P7, P8, P9, P13

## Ledger, code and fixes
words: boundary, branch, branches, carte, check, checks, class, delete, deletes, fix, fixes, guard, hook, hooks, install, kitcore, ledger, ledgers, lint, lints, map, maps, module, modules, move, moves, platform, platforms, refactor, rule, rules, script, scripts

### T14 (topic): Every rule and repeated problem ends as a check that fails when it returns, and each fix repairs its whole class at the shared code path.
owner: "And so the narrow or global fix should be a rule too, no ? What is the amount of times we've applied a narrow fix, then another, then another, only to finally discover that a global fix would've been … (D27)"
owner: "You couldn't add any job to it ? Instead of having a whole job for a single bug fix ?"
owner: "A problem doesn't add a new part, you get the part with the most info to fix it ? Why the fuck am I repeating myself???? why are you logging a kit bug without automatically fixing it ? Wasn't this … (D6)"
entries: F72, R33, D27, R31, D6, R34

### T15 (topic): Code has one home: a move changes no behaviour, each change deletes what it replaces, one change holds the shared code at a time, and each platform rule is a row of its table.
entries: R24, R25, R26, R27, R28, R29, R32, F1
