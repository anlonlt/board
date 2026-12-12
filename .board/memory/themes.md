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

### T1 (start): A session works alone, pushes everything without asking, and never hides an error or says something is absent without searching for it.
owner: "Why the fuck does everyone keep asking me if they should push, when it's fucking obvious everything should always be pushed"
owner: "never hide an error"

### T2 (topic): Every breach, redo and waste is logged with its own fault, read from the transcript, and nothing stops or refuses the session to log it.
owner: "Anything that can be prebaked into a command without costing a tool use refusal or forgetting a -- command specifier should be done"
owner: "Anything that goes against the rule ledger is a breach, unless it follows the know problem rule"
owner: "Isn't that literally a fucking failure if a sessions needs to redo stuff and waste tokens because of some stupid shit"

## Orchestration and parts
words: background, backgrounds, done, dones, launch, launched, launches, orchestrator, orchestrators, parallel, parallels, part, parts, plan, prompt, prompts, queue, redirect, relay, review, reviews, session, sessions, step, steps, train, trains, turn, turns, verdict

### T3 (start:orchestrator): The orchestrator never works in the foreground: every fix, run or land goes to a background session that runs in parallel, and a Done, verdict or redirect is relayed at once.
owner: "Isn't kit supposed to allow parallel work ? The limits you just named are bugs or failures"
owner: "You're still not backgrounding stuff. If you're got a message queue like you do right now, is a failure"
owner: "So why are you skipping over the broken loop guard instead of fixing it ? Isn't it supposed to be a rule ? Why are you not listening to rules ?"

### T4 (start:part): A part runs its step to done in one turn, says each message once, and takes only its own branch and post.
owner: "Why did you stop ? You're supposed to be running automatically !"
owner: "No, who cares is something changed ???? It force pushes its part, always, like wtf ?????? When you do a merge on GitHub, a part of code is added, that's it, so why the fuck are the constant merge … (R14)"

### T5 (topic): A step is proved on the owner's intent: read what already exists, cases before code, each proved by a test that can fail, and by a review where a test cannot.
owner: "And would you have known to edit the matrix without me telling you ? Isn't carte supposed to help you know that ?"
owner: "Why did you skip the intent found part ? / Why did you rush ? What would make you not rush ? And what about the code ? Is there a part of the prompt that asks to evaluate what already exists ? / So … (O86)"

## Tests and landing
words: approve, approves, assert, check, checks, fixture, flaky, green, land, lands, main, mains, merge, merges, pytest, red, run, runner, runs, suite, suites, testing, tests, trunk, trunks, unittest

### T6 (start:part): A part runs only its own step check and its break, through done, with its output written whole, and no session ever runs the full suite.
owner: "running a full test suite is punishable by death. The suite command doesn't work if keep going is not added to it. Ever."
owner: "There was literally discussion about done running relevant tests, part applying general fixing, and then automatically running land that tests only what changed between the two"
owner: "filters should never be used, and outputs should always be shown, no ?"

### T7 (topic): The trunk moves only through land, which runs the suites the change reaches once on the merged tree, approves it, and lands at once when others wait.
owner: "Aren't you supposed to land it immediately, then do anything else after, so that all the other sessions can actually do stuff So shouldn't the fix land first so that the others don't waste time ? … (D9)"
owner: "If we know there is a problem, we shouldn't be running the problem just because"
owner: "And shouldn't every command have a systematic flag ? Why is there a owner said flag on one, and a --said flag on another ?"

### T8 (topic): Tests are deterministic and measured: each checks the facts of its own case, is never rerun to pass, and a red is shown only where main really fails.
owner: "anything test that is based on a part that didn't fully fix anything (as per the implicit goal part) or takes too long should always be deleted immediately and wait until a full part that fixes … (D5)"
owner: "If a test has to run three times like the ledger break did, than it's the wrong design, the wrong test - code and tests should be deterministic, not need three repeats relying on uncertainty"
owner: "So my question is, why are there suits expecting a specific number of rows ? That goes against my no fixed text as a text rule, no ? Shouldn't have to update random tests just because we used the … (D21)"

## The board and its posts
words: artifact, artifacts, boards, card, cards, clerk, comment, comments, dashboard, dashboards, drop, drop box, git, gits, mirror, mirrors, posts, share, sync, syncs, token, tokens, write, writes

### T9 (topic): Git is the one source: the board, its mirror and the Artifact are copies that follow it, and each AI's link reaches its post's drop box.
owner: "post-scoped artifact drop-box"
owner: "No sprawl, no double copies: git is the one store"

### T10 (topic): A board write never loops: a part's post is a plain overwrite, each merge or sync finishes in one pass, and every cost is said once, on the board.
owner: "likes should be the equivalent token cost of me saying yes in chat"
owner: "All merge loops must be killed killledd killleeddddd"

## Interface
words: button, buttons, color, colors, colour, css, design, drawer, drawers, font, gesture, gestures, html, icon, icons, lanes, layers, layout, live, lives, markdown, mobile, page, pages, pane, panes, phone, phones, screen, scroll, svg, typography, ui, view, visual, window, windows

### T11 (topic): The page is built for the phone first: nothing leaves the screen, a gesture comes before a button, unused chrome fades, and scrolling stays inside its own box.
owner: "everything should fit in one row on mobile header instead of having to scroll"
owner: "there shoudn't be a button to pop out a post - we already have the shift click"
owner: "the header literally fades out, and the buttons become transparent"

### T12 (topic): Every control is a monochrome icon with a label, the text is editorial, and state has one five-color language.
owner: "and what is up with all the emojis"
owner: "why does our markdown viewer look so ugly"
owner: "the labels you stays stuck, runs blinks, default fades on and off"

### T13 (topic): Windows and drawers follow the pointer and learn the owner per device, each post keeps two layers, and the page is dependency-free and live.
owner: "no sidebar should automatically open until i to the usual mouse or phone gestures"
owner: "basically like any window on computer"
owner: "on a forced refresh during update, the screen actually stays exactly the same"

## Ledger, code and fixes
words: boundary, branch, branches, carte, check, checks, class, delete, deletes, fix, fixes, guard, hook, hooks, install, kitcore, ledger, ledgers, lint, lints, map, maps, module, modules, move, moves, platform, platforms, refactor, rule, rules, script, scripts

### T14 (topic): Every rule and repeated problem ends as a check that fails when it returns, and each fix repairs its whole class at the shared code path.
owner: "A problem doesn't add a new part, you get the part with the most info to fix it ? Why the fuck am I repeating myself???? why are you logging a kit bug without automatically fixing it ? Wasn't this … (D6)"
owner: "And so the narrow or global fix should be a rule too, no ? What is the amount of times we've applied a narrow fix, then another, then another, only to finally discover that a global fix would've been … (D27)"
owner: "You couldn't add any job to it ? Instead of having a whole job for a single bug fix ?"

### T15 (topic): Code has one home: a move changes no behaviour, each change deletes what it replaces, one change holds the shared code at a time, and each platform rule is a row of its table.
owner: "Rewrite or retire r26. Implement the file lease and the circuit loop guard."
