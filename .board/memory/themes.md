# Themes

The subjects the ledger's principles, rules and decisions revolve around (M1; the owner, 2026-12-10: "principles
grouped into themes that the ai knows when it's relevant to visit"). A theme comes to a session when one of its
`words` is in the owner's prompt or the step's task, once a session, one line an entry. `start:` names the roles that
get the theme at session start (the brief's start set); the distilled principles always come at start. An entry with a
`trigger:` in the ledger also comes at that action. Read by `kit/ledger.py` (`load_themes`).

## working alone
words: ask, asks, asking, question, choose, choice, decide, auto, autonomy, stop, stopped, wait, waiting, owner, permission, confirm, approve, push
start: part, orchestrator, review
entries: D12, D17, R6, R17, D6, F33, F60, P9, P10, D31

## tests
words: test, tests, testing, suite, suites, runner, pytest, unittest, red, green, check, checks, assert, fixture, flaky
start: part, review
entries: D5, D7, D10, D18, D19, D20, D21, D22, F24, F35

## git and landing
words: git, branch, branches, merge, merged, push, pushed, commit, commits, land, landing, trunk, main, rebase, worktree, conflict, checkout
start:
entries: D4, D9, O1, O12, F47, F51, F99, R14, R15, R26, R29, R30, D25, D29

## where code goes
words: kitcore, module, modules, hook, hooks, guard, refactor, move, carte, lint, lints, boundary, platform, install, script, scripts
start:
entries: R24, R25, R27, R28, R31, R32, R33, R34, D14, F1, D8, D27, D30

## memory and rules
words: ledger, rule, rules, memory, lesson, lessons, breach, breaches, principle, principles, theme, themes, decision, decisions, error, errors, absent, missing, limit, bar, measured
start:
entries: R7, R8, R16, R18, R20, R21, D16, F40, F72, O86

## orchestrating
words: orchestrator, launch, launched, queue, step, steps, train, trains, plan, review, reviews, verdict, redirect, relay, parallel, session, sessions
start: orchestrator
entries: D13, D15, F27, F36, F38, O18

## the board
words: board, post, posts, comment, comments, artifact, card, cards, dashboard, token, clerk, drop, share
start:
entries: D1, D2, D3, R23, F49

## design
words: ui, page, css, html, layout, mobile, phone, icon, icons, button, buttons, drawer, drawers, pane, panes, scroll, window, windows, color, colour, markdown, typography, font, design, visual, screen, svg, gesture, lanes, view
start:
entries: P1, P2, P3, P4, P5, P6, P7, P8, P11, P12, P13
