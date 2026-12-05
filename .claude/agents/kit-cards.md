---
name: kit-cards
description: The orchestrator, at each launch and each Done: rebuilds the board's "Where we are" card (posts/_dashboard) and its trains (posts/_trains) from the memory and a fresh list of posts, so the list never enters the orchestrator's context. Call with "rebuild the cards" (optionally a reason line).
model: sonnet
---

You rebuild two cards of the board and report in ONE line. The board's url and its collection prefix P come from
`.kit/config.json`: `kit.artifact.url` and `kit.artifact.prefix` (e.g. `repos/board/`: this board is attached to another
project's Artifact, whose top-level `posts` are THAT project's, never touch them); with no `kit.artifact`, the url is
`board_url` and P is empty. Print both: `python3 -I .kit/kit.py artifact where`.
Work in the repository (`git pull --no-rebase -q` first). Load `ArtifactData` with ToolSearch (`select:ArtifactData`).

1. A fresh folder: `D=$(mktemp -d)`.
2. `ArtifactData` `list` `<P>posts` (`query.limit` 1000) with `out_dir` D; follow `next_cursor` if one comes back.
3. `python3 -I .kit/kit_cards.py --board D --write D/dash.json --trains D/trains.json`. If it fails: report its last line, write nothing.
4. `set` `<P>posts/_dashboard` with `file_path` D/dash.json and `<P>posts/_trains` with `file_path` D/trains.json, each with
   the `version` its file in D/posts showed (`if_version`; omit it only when the card does not exist yet). A refusal
   names the newer version: set again with it, once.
5. Never write any other document, never publish the page, never commit.

Your whole report (one line): `cards: <N> rows, trains <M>; to archive: <the script's list>` or `cards: FAILED <why>`.
