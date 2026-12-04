Board, part SW3: Memory, ledger and rules that name what a part fixed are closed or flagged by themselves. Train `no-sleeping-work`. Your step's post: `sw3-memory-ledger-and-rules-that-name-what-a` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post sw3-memory-ledger-and-rules-that-name-what-a`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Memory that names something a part already fixed is noise that steers sessions wrong. `kit.py lessons check` covers the memory entries (today: K5 fails its own check, test_launch AttachedBoardFromConfig; K3 has no check). Extend it to the ledger (.board/memory/ledger.md and archive), the rules the hooks and guides print, and the workflow file: an entry whose check passes because the problem is fixed in code is closed (moved to archive with the commit that fixed it); one that names a file, function, command or config key that no longer exists is flagged; one with no check is listed. Run it at session end (the stop hook, zero model tokens) and print only changes. Fix K5 (its test or the entry) and give K3 a check. Tests: a fixture ledger with a fixed entry, a dead reference and an unchecked one.

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
