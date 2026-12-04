Board, part SW2: A part's change reaches the commands index, guides, capability matrix and map module, checked by done. Train `no-sleeping-work`. Your step's post: `sw2-a-part-s-change-reaches-the-commands-ind` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post sw2-a-part-s-change-reaches-the-commands-ind`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
A part's change must reach everything that states or routes it, checked by done, not by memory. Today done only checks that the map's anchors in the modules a step touched still resolve. Add to done, on the step's diff against the trunk: (1) a command added, renamed or removed in kit.py's argparse is in the COMMANDS index (kit.py commands) and no guide, template, skill or hook message names a command that no longer exists; (2) a change to a platform's abilities (PLATFORM_RULES, CAPABILITY_AXES, a runtime's hooks or tools) updates the capability matrix rows it feeds; (3) a file whose functions a map module anchors, or a new public function in a module's domain, has the module updated (new anchor, or a recorded `map: none: <why>`); (4) a config key the diff adds or whose values it changes has its default in one place and the guides that name it updated. Each a refusal with the exact file to update. Tests: one fixture diff per rule that done refuses, and a clean diff it accepts. Build after SW1 (it fixes today's stale texts; this stops new ones).

## What this step answers (the owner's words, or a review's)
- comment `owner, 2026-12-04 chat with orchestrator 4`: read it with `python3 -I .kit/board_cli.py get comments owner, 2026-12-04 chat with orchestrator 4 --out-dir /tmp/src`
