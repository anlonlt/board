Board, part CL79: The stop check counts only this session's own writes (actor), never another's or a reseed. Train `board-data`, after `CL73`. Your step's post: `cl79-the-stop-check-counts-only-this-session` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl79-the-stop-check-counts-only-this-session`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `orch-2026-11-29`: `git clone -b orch-2026-11-29 https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin orch-2026-11-29 && git checkout orch-2026-11-29`).

## The task
Context: repo anlonlt/board, base origin/main (0c13c93b or newer; fetch first), the part's own branch from the launch. Runs on: local Claude Code CLI on the owner's Chromebook (2.7 GB, no swap). The rule changes the stop check on every platform the kit runs (computer CLI, agy, Claude Code web). Done is measured by the tests below and one real stop, not by the owner's approval.

Goal: the stop check (CL30 -> CL73) counts as "not sent" only the documents THIS session wrote. Review CR-cl73-posthoc showed `_written_here()` (scripts/kit.py) counts any write to the board server after the mark: another session's write, the server's own card rebuilds (F41) and a reseed from git all count, so the 300-document block comes back.

1. Decide "written here" from the changes log's `actor` column (board_server.py `_record_change` records it): this session's own identity only. One rule for "mine", used by artifact status, artifact_unsent and artifact push (CL59, CL67, CL72, CL73 and F41/F42 each patched it separately).
2. Tests: the owner's case (300 seeded, pull one, edit it -> 0 then 1); another writer adds a post after the mark -> 0; the 300 seeded posts written again after the mark -> 0; the server's card rebuild -> 0. Each has a break (rule removed) that makes it fail; test_seeded_load_one_post_edit_it_counts_one must fail when `_counts_as_changed` goes back to `base != data`.
3. Real thing: one Stop in a real session on the live board (http://127.0.0.1:8765) after another session wrote, not blocked; its output in the post's real_project.
Do not touch kit/landing.py or check_intent (other steps run there).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL73: builds on its mark and _written_here; CL73 counts any write to the server after the mark, CL79 counts only this session's writes (the changes log's actor), so another writer, a reseed and card rebuilds count 0. CL59/CL72: their push and sync scope rules move onto the same one rule for mine, behaviour kept.
