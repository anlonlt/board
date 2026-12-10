# Board Kit Repository — Agent Instructions

When making any change to `kit/`, `scripts/`, `install.py`, or `tests/` in this repository:

0. **Read `docs/DESIGN-PRINCIPLES.md` first** before any UI change (mobile first, gestures before buttons, icon first with zero emoji, progressive disclosure with fade, pointer-aware drawers with touch gestures, scroll containment, OS-style windows, an interface that learns per device, two layers in every post, cost rules: a Like costs a yes / say it once / do it don't ask, editorial Markdown, 5-state colors, zero dependencies).
1. Run the tests before committing: only the suites your change affects, in parallel, every one past any failure, with
   `--keep-going` (the runner refuses a run without it). Never a full run: `--all` is refused, and so is a run that
   would start every suite (the owner, 2026-12-05: "running a full test suite is punishable by death").
   ```bash
   python3 scripts/run_all_tests.py --keep-going                 # --list: what would run and why
   python3 scripts/run_all_tests.py --keep-going <words>         # the suites whose names have these words
   ```
   Never the `--since` gate per commit (the owner, 2026-12-10: "a literal application never wastes test reruns for
   small changes"): before a commit, the runner's own selection above (only what changed since it last passed here);
   `--since origin/<trunk>` (every suite the branch reaches) runs once, on the merged tree, by `kit.py land`. A brief
   that says "the gate before every commit" means this.
   Confirm `0 failed` across the suites that ran (they include, when touched: `tests/`, `kit/board/test_board_local.py`, `kit/board/test_strings.py`, `kit/board/test_kit_cards.py`, `test_install.py`, `test_install_bd11.py`, `kit/board/test_page_layout.js`: no text runs off screen or is cut, at a phone and a desktop width; `kit/board/test_page_speed.js`: a deep thread opens without freezing; `kit/board/test_page_ux.js`: the CL27 phone checks: tap highlight, header rows, composer and keyboard, full sheets, Trains as task lists).
2. Never overwrite a non-empty `_dashboard` with empty or placeholder rows (`kit/board/kit_cards.py` enforces this safety guard unless `--force` is passed).
3. **Where code goes (the `kitcore` layout, P4.4).** `scripts/kit.py` is a thin shell: its commands are parsed in
   `kit/kitcore/cli.py`, dispatched in `kit/kitcore/cli_main.py`, and live in the `kit/kitcore/` modules (installed as
   `.kit/kitcore/`; `docs/KIT-SCRIPTS.md` groups them). The five hooks are `kit/hooks/{guard,stage_gate,save_on_stop,
   observe,task_sync}.py`, wired only through `kit/hook.py`'s TABLE. One-off audits go to `scripts/archive/`. Before
   writing a command, `python3 -I .kit/kit.py commands <word>`: reuse, never rebuild. After a change under `kit/`,
   `python3 -I install.py . --update` keeps `.kit/` equal to it (`tests/test_kit_copies_current.py`).
4. **The lints (`tests/test_boundaries.py`, `tests/test_p34d_followups.py`)** refuse: B1, a `git` subprocess outside
   `kitcore/common.py` and the allowlist; B2, platform sniffing (`CLAUDE_CODE_REMOTE`, `AGY_PID`, ...) or a comparison
   with a platform's name outside `kitcore/platform.py` (ask for a capability instead); B3, a status read outside
   `kitcore/state.py` and `board_store.py`; B4, board I/O tokens (`ArtifactData`, `repos/`, `127.0.0.1:8765`) outside
   `kitcore/board_store.py` and the allowlist; B5, a literal collection in an `ArtifactData` example.
