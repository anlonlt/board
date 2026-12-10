# Command audit, 2026-12-10

The owner (2026-12-10): "test all commands to see what else goes against rules and principles". Audit only: nothing
fixed here. Rules read: `AGENTS.md`, `docs/DESIGN-PRINCIPLES.md`, the ledger's live R*/D* entries, `docs/CLEANUP-PLAN.md`
§ 0.1. Findings already known today are not repeated (`--since` and identical files, land's discarded rerun output, the
Stop hook mid test run, the guard on `--list`, the ledger and a branch-only test, `.kit/run` in areas, refusals without
their evidence).

## How it was run

A throwaway project, the tests' pattern (`tests/test_landing.py` `Repo`/`Board`): a bare origin and a clone under the
session's scratch folder, `install.py p --runtime claude --no-funnel --no-survey ... --trunk-push yes`, its own board
server on a free port (`start_server(p, port=0, token=...)`), `KIT_BOARD_URL`/`KIT_BOARD_TOKEN` set, every `CLAUDE*`,
`KIT_*`, `GIT_*` variable removed, `KIT_NO_LAUNCH=1`. A train, four steps, one driven through audit, sub, form, done,
complete and land; `land --branch` on a branch with a red test; each refusal path (missing post, planned step, dirty
tree, no board, bad JSON). The five hooks were fed sample events on stdin. Nothing ran against a real board or pushed
anywhere real. `end_session.py` and `handover.py` were not run (forbidden / starts a session). `trials.py round`,
`gh_pr.py` (real GitHub) and `kit_import.py`/`step0_scan.py` were not run beyond `--help`.

## Findings, by kind (worst kind first)

### 1. Refusals no project or runtime can clear (lockups)

| Command | Rule broken | Evidence (trimmed) | Smallest fix | Cost if left |
|---|---|---|---|---|
| `kit.py done <post>` in a project that uses the kit | lockups; § 0.1 rule 3 (a check for the kit's repo running everywhere) | after `install.py` (`.kit/kitcore/platform.py` is in `reach.REACH_TABLES`): `fix: capability matrix: PLATFORM_RULES changed and tests/test_platform_matrix.py has no EXPECTED_PLATFORM_RULES to follow it: add the rows there` and `... CAPABILITY_AXES changed in kit/kitcore/platform.py ... tests/test_pl1_capabilities.py ... update it`; neither file exists in that project | `reach_platforms` runs only where `kit/kitcore/platform.py` is tracked (the kit's own repo); drop `.kit/...` from `REACH_TABLES` | every step of every project whose branch carries a kit install or `--update` is refused, and no edit in that project can clear it |
| guard, Bash `git push ... main` | lockups; platform (web) | `cd /tmp/other && git push -q origin main` (another repo, a scratch origin): `REFUSED: a push to the trunk: the trunk (main) moves only through kit.py land ...`. This audit's own fixture push was refused this way | read the push's `-C`/`cd` target and refuse only when it is this project's origin | any scratch repo or test fixture needs a script to push; a session writes a workaround instead |
| guard, Bash `rm -r` | lockups | `S=/tmp/x; rm -rf $S`: `REFUSED: a recursive rm outside /tmp ($S)` ... `scratch files: keep them under /tmp, where rm -r is allowed` (it is under /tmp) | expand a variable assigned in the same command, or say "a variable: write the path" | the scratch folder the harness gives cannot be cleaned by its own variable; a turn lost each time |
| guard, every refusal's last line | lockups (web) | `If the owner explicitly asked for this exact command, say so and ask them to run it.` On the web the owner has no terminal | on a runtime without `owner_terminal`, say the one kit command that does it, or nothing | the only way out offered is one the web owner cannot take |
| `scripts/plan_to_board.py --dry-run` / `--table` (web) | lockups; cost | `cannot read the board: tifact/Ek79P6H3WTPJjJVYPe9rsf under repos/board/posts ...: in a cloud session, python3 -I .kit/web_takeover.py starts the local copy ...`. § 0.1 rule 7 asks every plan change to run it; a dry run needs no board to list the plan's rows | `--dry-run` lists the rows without the board; the board part says "not compared: no board copy" | this audit could not run rule 7's step; every web plan change skips it or starts a board server |
| `kit.py attach owner/repo` (cli) | do it, don't ask; platform | `1. Make this call (Claude Code on the web; on a computer, clone it yourself): mcp__claude-code-remote__add_repo {...}` rc=1 | on a computer, clone it (the command already knows the target folder) | a turn per attach on a computer, for a call that does not exist there |

### 2. A pass that checked nothing (R8: never a quiet success)

| Command | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| `kit.py land --branch <b>` in a project that uses the kit | R8; § 0.1 rule 6 (land is the gate) | branch with `test_bad.py` (`assert 1 == 2`), tree dirty: `land --branch s3: on main at 36fcd1f23 (suites: off)` rc=0. `landing.suites_cmd` returns None without `scripts/run_all_tests.py` or `kit.land_suites`; `install.py` sets neither | install writes `kit.land_suites` (the project's test command, from step 0) or `land` refuses "no suites named: set kit.land_suites"; never "off" by absence | every consumer project's trunk takes red tests through the one gate meant to stop them |
| `kit.py step complete <post>` | R8 | `{"ok": true, ..., "landed": "land s1-add-multiply: on main at ebcf8c8ff; origin dropped s1"}`: landed at once, same `suites_cmd` (none ran) | the same fix; the landed line names what ran | as above, for every step |
| `kit.py reviewed <post> continue --review-id CR-x` | R8; CL71 | on a planned step (no branch, never done) and a review id that does not exist: `{"ok": true, "review": "continue", ..., "action": "land"}` | refuse an unknown review id and a step not complete | a typo or a stale id writes a verdict that routes a step to land |
| `kit.py trains close t1` | R8; say it once | closes with an open step and no `--why` (`commands` documents `close <train> --why W`): `{"closed": true, "open_steps_kept": ["S4"]}`; then `task_sync` on a TaskCreate for t1: `train t1 is closed (its goal is met)` | refuse a close with open steps or without `--why`; say "closed: <why>" | a false "goal met" fact that later readers trust |
| `scripts/cleanup_metrics.py` (web) | R8; a measure must measure | `"resume_bytes": {"clerk": 1369, "orchestrator": 1369, "part": 1369, "review": 1369}`: each is the size of resume's `READ FIRST: this copy of the Artifact board ... was not read` text | record `null` with the reason when resume did not read a board | P4.4's resume-size measure is the refusal's size on every web run |
| `kit.py whoami`, `kit.py fresh`, `kit.py usage show` | R8 | each prints an empty line, rc=0 (`whoami` with no name and no web id; `usage show` with no rows) | say what is missing: "no session id here: pass a name" / "no usage rows" | an empty answer read as a value |

### 3. Two readers of the board disagree

| Command | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| `kit.py resume`, `kit.py train` vs `kit.py queue`, `step new` | D4 (one source); R20 (a false "nothing") | with the board server at `KIT_BOARD_URL` and no `board.db` in this checkout (a worktree, or a server rooted elsewhere): resume `No train has an open step.` ... `(no board here: no local board and no git copy origin/board-mirror ...)`; `train t1`: `no matching posts found`; the same second `queue`: `1. S1 s1-add-multiply [start now] ... 2. S2 ...`. `cli_main.py:657` decides by `os.path.isfile(.kit/board_data/board.db)` | ask `board_store` whether the board at `local_board_url()` answers, as `queue` does | an orchestrator in a worktree reads an empty board and relaunches or re-plans |
| `web_takeover.py` | D4; one board | run with `KIT_BOARD_URL=http://127.0.0.1:42855`: `Board: started on 127.0.0.1:8765` (a second board server, on the real default port) | use `local_board_url()`; start nothing when that board answers | two boards for one project; writes split between them |
| `kit_cards.py` | AGENTS.md 2 (the cards); one board | `dashboard: 0 rows -> /tmp/kit-dashboard.json; trains: 0 rows -> /tmp/kit-trains.json` while `_dashboard` on the board had a row; the files are one fixed path for every project on the machine | write under `.kit/run/`; say which board it read | two projects' cards overwrite each other; an empty card computed from the wrong board |
| `kit.py report` vs `kit.py doctor` | one fact, one number | report `Posts ... 2 (0 / 0 / 1 / 1)`; doctor `docs: 5 posts` (the same board, the same second) | one count, with what it excludes named | the owner reads two sizes |
| `kit.py welcome` vs `kit.py artifact ...` | platform: one answer | welcome: `# Welcome to the Demo board (Claude Code Web) ... Cloud Artifact board: hosted on claude.ai`; `artifact where`: `not on a computer: the Artifact is the Claude Code web session's` rc=2, in the same project on the same machine | both from `platform.py`'s one detection | the board's first post tells the owner the wrong runtime |

### 4. Text that is false or belongs to another refusal

| Command | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| guard, push refusal | say it once (no text the reader cannot act on) | `REFUSED: a push to the trunk ...` followed by `The kit's guard ...: work lost to a deletion cannot be recovered. The ways out: git rm ... git revert ... keep them under /tmp` | the deletion footer only on deletion refusals | every push refusal carries 6 lines about deleting |
| `kit.py hold <post> --why later` | refusal says the wrong thing | `Not held: a hold needs its reason, in words the owner reads: --why "..."` while `--why` was given (a longer reason passes) | say the rule it failed ("a reason of at least N words") | a retry with the same argument |
| `kit.py land <planned post>` | false evidence | `land s1-add-multiply: no such step on this board` for a step that exists, planned | "s1-add-multiply is planned, not complete: `kit.py done` first" | the reader looks for a missing post |
| `kit.py post nope`, `guide nope`, `portfolio`, `redo refused --post nope` | R8 (exit code) | `no post nope in the copy` rc=0; `guide nope` lists the cases, rc=0, no word that `nope` is none; `portfolio: pass --config ...` rc=0; `redo refused --cmd done --post nope` writes a row for a post that does not exist | rc=1 on each; refuse an unknown post | scripts and hooks read a failure as success |
| `board_cli.py set ... --data notjson` | R8 (said plainly) | a Python traceback (`load_json_arg` ... `ret`) | `error: --data is not JSON: <first 80 chars>` | a traceback costs a read for one line of news |
| `plan_to_board.py` error, `leader claim` | false or cut text | `cannot read the board: tifact/Ek79...` (the URL cut at its start); `heartbeat Nonem ago` | print the whole URL; "no heartbeat yet" | small; the reader cannot copy the URL |
| `kit.py commands` | the index names what exists | `update_board.py: the Artifact's page to the kit's current page`; in an install it is not under `.kit/` (`python3: can't open file '.../.kit/update_board.py'`); it is `kit/claude/update_board.py` | name its real path, or install it | a dead command in the one index |

### 5. A command that fails or half runs leaves work behind

| Command | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| `kit.py launch <post>` (failed start) | § 0.1 rule 6 (the trunk moves only through land); R8 | `Not launched: claude --bg failed: Workspace not trusted ...`, rc=1; left behind: a commit `prompt(S2): generated from post s2-add-sub` on local `main`, branch `s2`, worktree `.claude/worktrees/s2` | write the prompt on the step's branch; on a failed start undo the worktree and branch, or say they stay | a later push of local main carries a commit no gate saw; every other step branched from main carries it |
| `kit.py sub <post> N --status done` (its checkpoint) | cost; done's own refusal | `{"done": 2, "of": 2, "checkpoint": "bc3aad9"}`: `102 files changed, 62145 insertions` (every untracked file of the kit's install); next `done`: `fix: real_project: your change touches artifact, compact, hook, resume` for a step that changed `calc.py` | checkpoint only the step's tracked files plus the ones it names; or install commits its files | a step is refused for files the kit itself swept into its branch |

### 6. Say it once: text no reader can act on

| Command | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| `kit.py resume` | say it once; cost | with 0 open steps it still prints the 600-byte `Rebuild your task list: one TaskCreate per open step above ...` | print it only when there is an open step | 600 bytes in every empty resume |
| `kit.py lessons check` (consumer) | a loop | `the kit's own 9 checked lessons are run in the kit's repo, not here: python3 -I .kit/kit.py lessons check runs them`, printed by that same command | name where (the kit's repo) and stop | a session reruns the command it just ran |
| `kit.py branches` | say it once | `fully on main: none` then `Delete those fully on main: kit.py branches --delete (the owner's go)` | the delete line only when there are some | small |
| `task_sync` (TaskCreate, a train that does not exist) | say it once | `train t2 does not exist yet: start it with kit.py trains new t2 ... (A step that must go on this train anyway: --keep-train "<why>".)` | the `--keep-train` line only for a closed or full train | a hint that cannot apply |
| `kit.py capacity` and resume's device line | "measured" | five runs in ten minutes, nothing else running: `holds 80`, `78`, `79`, `77`, `76 sessions (measured ...)` | measure once per boot, or round | a cap that moves per call reads as a measure of nothing |

### 7. One host or one runtime assumed

| Command | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| `kit.py resume --role part` | platform: works everywhere, or says so | origin not on GitHub: ``git clone -b main https://github.com//tmp/.../o.git && cd o`` (`checkout._github_url` returns the raw URL and the caller adds `https://github.com/` again) | use `git remote get-url origin` as it is when it is not GitHub | a part on GitLab, a local origin or a mirror gets a clone line that fails |
| `kit.py done` (OK) | platform | `Next: commit and push, run .kit/end_session.py, then SendMessage the orchestrator: Done.` on every runtime; `SendMessage` is one runtime's tool | the runtime's message tool from `platform.py`'s `message` capability | an agy part reads a tool it does not have |
| `kit.py form` | O4 (no Harmonize in what ships) | the intent template: `tested on real data: the live board, this repo, Harmonize, the French repo` in every project | the project's own real data, from step 0 | already a plan row (O4): one more place it lists |

### 8. Rules copied outside the ledger (the owner, relayed 2026-12-10: "rules belong in one place, the ledger")

| Where | Rule broken | Evidence | Smallest fix | Cost if left |
|---|---|---|---|---|
| `AGENTS.md`, `docs/DESIGN-PRINCIPLES.md`, `docs/CLEANUP-PLAN.md` § 0.1, `docs/KIT-SCRIPTS.md` "Rules held in code", `kit/templates/*.md` | one place for a rule: the ledger | D7 (no full suite) is written in `AGENTS.md:7-8`, `CLEANUP-PLAN.md` § 0.1 rule 4, `KIT-SCRIPTS.md:63` and the ledger; R20 (search before absence) in `KIT-SCRIPTS.md`, `CLEANUP-PLAN.md` and the ledger; R6 (push without asking) in `templates/orchestrator.md`, `templates/consultant.md`, `CLEANUP-PLAN.md` and the ledger. Rules with no ledger entry at all: the 13 design principles (`grep -ciE "mobile first\|emoji\|gesture" .board/memory/ledger.md` -> 0), § 0.1 rule 3 (delete before you add), the B1-B5 lints in `AGENTS.md` 4 | fold: each rule one ledger entry (its check in `enforced_by`); the other files keep one line pointing to its id (`lessons --role` serves them by role) | two copies drift (this audit's kinds 1 and 2 are a check and its rule saying different things); each session reads the same rule 3 to 5 times |

**Folded (2026-12-10, the owner: "so the audit session can fold it in, no ?", relayed by the orchestrator):** the rules of
`AGENTS.md`, `docs/DESIGN-PRINCIPLES.md` and `CLEANUP-PLAN.md` § 0.1 are ledger entries P1-P13 (principles) and R22-R33
(rules), each with its check on main; those files now point to the ids. § 0.1 rule 7's first sentence named two deleted
hooks (`kit_intent_gate`, `kit_wip`) and was dropped. Left for CA8: `KIT-SCRIPTS.md` and the templates; the entries whose
check is only a `code:` anchor (P2, P4, P6, P7, P11, P12, P13, R26, R27, R32) stop nothing yet.

## Commands that passed (ran, refusal paths included, nothing against the rules seen)

- `kit.py trains new`, `trains list`
- `kit.py step new` (and with pieces), `step start`, `step drop` (no `--why` asked: allowed by its help), `step gate`
- `kit.py queue`, `queue --gate`
- `kit.py audit` (no query, query, `--save` refused then passed)
- `kit.py sub` (unknown piece refused with the list)
- `kit.py form`, `kit.py done` (refusal: one command per fix; pass: check proved to fail after breaks)
- `kit.py landing`, `kit.py integrated` (both paths), `kit.py facts`
- `kit.py save`, `kit.py checkpoint`, `kit.py keep`, `kit.py reconcile`, `kit.py push`, `kit.py mirror-sync`
- `kit.py since`, `kit.py search`, `kit.py find`, `kit.py open`, `kit.py session`, `kit.py sections`
- `kit.py link` (says the address is this computer's), `kit.py doctor`, `kit.py probe`, `kit.py permission-mode`
- `kit.py sessions show`, `sessions record` (bad input refused, nothing written)
- `kit.py web-env` (off: one command), `kit.py address`, `kit.py handover-mark` (no `_orchestrator`: said)
- `kit.py claim`, `kit.py unreached`, `kit.py loop` (bare read), `kit.py goal-test`, `kit.py review`/`inspect` (not a milestone: said), `kit.py pair` (no shot: said)
- `kit.py ask` (options checked), `kit.py batch run` (canary), `kit.py land --all` (needs `--said`)
- `kit.py adopt`, `kit.py compact --dry-run`, `kit.py ledger show`, `ledger check`, `ledger observe` (missing summary), `kit.py lessons`, `lessons --enforced`, `lessons review`, `kit.py lesson add` (usage)
- `kit.py carte`, `carte flow`, `kit.py redo show`, `kit.py usage compare`, `usage show --commands`, `kit.py commands <word>`
- `kit.py leader status`, `kit.py artifact *` on a computer (refused, see 3 for its wording)
- `board_cli.py inbox`, `get`, `list`, `query`, `update` (a hand completion refused by `post_gate`), `list` with no server (falls back to the git copy, says so)
- `device.py run`, `install.py --verify`, `scripts/trials.py --help`, `scripts/gh_pr.py --help`
- hooks: `stage_gate` (a part's edit before its audit: one command each), `save_on_stop` (Stop, clean and dirty: silent), `observe` (a correction, a full pytest: silent, logged), `task_sync` (a closed or missing train: said, one command)

## Plan rows (one per kind)

`docs/CLEANUP-PLAN.md` § 0.3 rows CA1 to CA8, one per kind above (1 to 8), grouped in § 0.4: CA1, CA2, CA5 in LD
(landing); CA3 in B1j; CA4 in K2; CA6 in S1j; CA7 in W2j; CA8 in S1j. Rule 7's `plan_to_board.py --dry-run` could not run here (a
web session with no board copy: kind 1's row says why).
