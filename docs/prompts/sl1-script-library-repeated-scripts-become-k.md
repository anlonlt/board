Board, part SL1: Script library: repeated scripts become kit commands, seeded at install, refined by every part. Train `know`. Your step's post: `sl1-script-library-repeated-scripts-become-k` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post sl1-script-library-repeated-scripts-become-k`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner's idea (2026-12-10, K1 chat, comment k1-idea-scripts-1): "What if scripts were prewritten during step 0 and install, based on the project board is used to manage, and then iterated upon over and over again by every part that uses it, much like carte?"
Design (orchestrator 3): the library is kit commands (R34), never loose scripts, so it never sprawls and `kit.py commands <word>` finds them.
1. Seed: at install and step 0, from the usage rows' repeated sequences across sessions (today: grep->sed in 172 sessions, sed->grep 146, ArtifactData get->kit.py artifact 125) and the project's own sources.
2. Grow: a throwaway script a session writes that matches one already seen twice (the audit-fill scripts K1, PL and S1j each wrote on 2026-12-10) becomes a fix item to add or extend a command, read from transcripts (FL1's pipeline), never by a session's own call.
3. Refine: each part that uses a command and needs a change edits the command, like the carte.
Done when: the audit fill and the top 3 repeated sequences are commands, and the next 3 part sessions write none of those scripts (an OW1 watch).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
S1j: S1j gives sessions the rules they need; SL1 gives them the scripts they keep rewriting, as kit commands seeded from usage rows
