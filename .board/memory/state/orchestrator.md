# Orchestrator state (web session T2 -> the next orchestrator, 2026-12-10)

Open timers: none. Running parts: none (the 12-05 parts are long gone).

First, once, before planning anything (the owner, 2026-12-10):
1. The cleanup plan goes onto the board: `python3 -I scripts/plan_to_board.py --dry-run`; read its `hide` and
   `listed, not touched` lines; then `--apply`. It makes 7 tracks and 11 jobs from docs/CLEANUP-PLAN.md § 0.4 (an open
   row is an item of a job, never a job of its own); a second `--apply` prints `0 change(s)`.
2. Record the owner's rule (its check reached main with T2):
   `python3 -I .kit/kit.py ledger observe "Before a commit, only the runner's own selection; the full --since gate runs once, at land, never per commit" --kind rule --quote "definitely change the rule about full suites before commit so that a literal application never wastes test reruns for small changes" --source "owner, 2026-12-10, chat" --theme tests --enforced-by "test:tests/test_t2_no_waste.py::TheRule"`
3. Then plan and launch from the queue (full_auto). Branches not yet landed: `cleanup/BG2-prebake` (its land was
   refused by the T2 rule since removed: `kit.py land --branch cleanup/BG2-prebake`).

Known flaky under load (plan row F1 will record them): tests/test_ra1_resume_accuracy.py (failed once in land's gate,
passed alone), tests/test_pl1_capabilities.py CloudVM stress_I1 (fixed in f24bb0cc6).
Delete this file's steps once done (they are one-off).
