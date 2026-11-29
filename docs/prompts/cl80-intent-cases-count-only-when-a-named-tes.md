Board, part CL80: Intent cases count only when a named test runs in the post's check and a stress test fails under breaks. Train `reviews`, after `CL76`. Your step's post: `cl80-intent-cases-count-only-when-a-named-tes` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl80-intent-cases-count-only-when-a-named-tes`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Context: repo anlonlt/board, base origin/main (0c13c93b or newer; fetch first), the part's own branch from the launch. Runs on: local Claude Code CLI on the owner's Chromebook. The rule changes `kit.py done` and the review prompt on every platform (computer CLI, agy, Claude Code web). Done is measured by the cases below run by an agent, never by the owner's approval.

Goal: the owner's words (CL76's post, 2026-11-27, quoted there: "Every part needs to extrapolate, needs to stress test the shit out of things, needs to get the idea of what I'm saying.") are enforced by tests that run, not by text. Review CR-cl76-posthoc: `check_intent()` (scripts/kit.py) is a regex over the lines a step added to test files, so a comment `# I1 stress I1` passes; `done` never reads the post's `check`; TOPIC_TEST (tests/test_intent_first.py) has `pass` bodies and an undefined overlap(), yet is the good case.

1. An intent case counts as tested only when a test whose name carries I<n> (and stress_I<n>) is RUN by the post's own `check` (read from its verbose output) and passes; at least one stress test fails under the post's `breaks`.
2. A `manual: ...` check may cover a case (a browser or Microsoft 365 step), so a hand-only step is not forced into a dummy test file.
3. Rewrite the R6 replay with real asserting tests. [outside] cases that must be refused: a comment-only file; a test with a `pass` body; ids inside a data literal; an intent that only restates the task with `assert True`. Plus one case of your own.
Do not touch kit/landing.py or `_written_here` (other steps run there).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL76: builds on its check_intent and kit.py intent; CL76 matched case ids in added test text, CL80 counts a case only when its named test runs in the post's check and a stress test fails under breaks. CL78: unrelated (landing guard), not touched.
