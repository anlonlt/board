# Board Kit Repository — Agent Instructions

The rules live in one place: the ledger, `.board/memory/ledger.md` (the owner, 2026-12-10: "rules belong in one place,
the ledger"). This file only points to them; `python3 -I .kit/kit.py ledger show` prints them, each with its check.

When making any change to `kit/`, `scripts/`, `install.py`, or `tests/` in this repository:

0. Before any UI change: the design principles, ledger **P1-P13** (their sources and the owner's words:
   `docs/DESIGN-PRINCIPLES.md`).
1. Tests: ledger **D7** (never a full run) and **R22** (before a commit only the runner's own selection; `--since` only
   by `land`). The commands:
   ```bash
   python3 scripts/run_all_tests.py --keep-going                 # --list: what would run and why
   python3 scripts/run_all_tests.py --keep-going <words>         # the suites whose names have these words
   ```
2. The cards: ledger **R23**.
3. Where code goes: ledger **R24** (`docs/KIT-SCRIPTS.md` groups the modules).
4. The boundary lints B1-B5: ledger **R25**.
5. The cleanup's working rules (`docs/CLEANUP-PLAN.md` § 0.1): ledger **R26-R33**.
