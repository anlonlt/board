Board, part CL88: On a project whose kit hooks live outside .kit/hooks (Harmonize), artifact sync finds kit_config.py instead of refusing. Train `green-main`. Your step's post: `cl88-on-a-project-whose-kit-hooks-live-outsid` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl88-on-a-project-whose-kit-hooks-live-outsid`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Found by the orchestrator on 2026-11-30 (CL67's real-project run): on a scratch clone of anlonlt/harmonize, after `install.py --update` (exit 0) from main or cl67, `kit.py artifact sync` says "NOT DONE (the kit's hooks/kit_config.py (CL72) is missing: `python3 install.py . --update`)". Harmonize keeps the kit's hooks under .agents/hooks/kit/, not .kit/hooks/, so the advice loops: rerunning install changes nothing.
1. The kit finds kit_config.py where install put the hooks (the path install records), in scripts/kit.py; a test on a fixture project laid out like Harmonize.
2. install --update on that layout leaves `artifact sync` working; a test.
3. Real-project run: a scratch clone of Harmonize, install --update, artifact sync prints its calls (never sent).

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
CL72 and CL61: they put kit_config.py in .kit/hooks and refresh kit copies; this makes the kit find it on a project whose hooks live elsewhere (Harmonize's .agents/hooks/kit).
