Board, part FT1: Fixed-text tests become fact checks, suite by suite (D21). Train `landing`. Your step's post: `ft1-fixed-text-tests-become-fact-checks-suit` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ft1-fixed-text-tests-become-fact-checks-suit`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner asked (2026-12-12, via RED-SCOPE's session) why fixed-text tests remain. D21 says no test rests on fixed text or a fixed count; D21C only ratchets them (tests/fixed_text/*.txt baselines, about 1433 asserts left, no new ones allowed). No step removes the rest.

Convert them, suite by suite, to checks of the facts their own case makes (a file present, a commit, a suite named, its own rows), never a sentence of output or a total (D21). Order: the suites red on main most often first (`kit.py usage` / the redo log), then by count of fixed-text asserts. Each converted suite shrinks its baseline in tests/fixed_text/ in the same commit; a suite whose baseline reaches zero has its file deleted. A converted test must still fail when the behaviour it guards breaks (break it once, see it fail, D21/T14).
Done when the baselines total 0, or, if that does not fit one part, at a checkpoint where each converted suite is landed and the post says how many remain, with the next batch as its next item.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
D21C: D21C only stopped new fixed-text asserts (a ratchet); FT1 converts the remaining ones to fact checks and deletes the baselines
