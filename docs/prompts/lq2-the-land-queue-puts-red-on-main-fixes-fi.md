Board, part LQ2: The land queue puts red-on-main fixes first and drops stale entries. Train `landing`. Your step's post: `lq2-the-land-queue-puts-red-on-main-fixes-fi` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lq2-the-land-queue-puts-red-on-main-fixes-fi`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch16`: `git clone -b orch16 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch16 && git checkout orch16`).

## The task
The owner asked (chat 2026-12-12): "What is the current land queue? Is it ordered so that things that stop main from being constantly red are first?" Found: `kit.py landing` ranks "changes the landing path" (B2j, CL44, CL80, R1j) above "fixes a suite red on main" (LR3, RED-*); B2j counts as landing-path only because it touches scripts/run_all_tests.py; RED-CL16-2, RED-EM2-2, RED-RESUME-ATTACHED(-2) show ready though resume lists only RED-CB1-3 open on main. Cases: (1) a step that fixes a suite red on main ranks above every other ready step, landing-path changes included, unless that landing-path change is itself what keeps main red; (2) a step counts as landing-path only when it changes how land selects or runs suites, not any edit to a file there; (3) a red-on-main post already landed, dropped or green on main is not listed as ready. Each proved by a named test that can fail, plus one run of `kit.py landing` on this board. Code: landing_steps in kit/kitcore/landing.py (D9).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
LQ1: LQ1 made concurrent lands and the red-on-main cause line work; LQ2 changes landing_steps' ranking (red fixes above landing-path changes, a narrower landing-path test) and drops stale red posts from ready
