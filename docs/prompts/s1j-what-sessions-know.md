Board, part S1j: What sessions know. Train `know`. Your step's post: `s1j-what-sessions-know` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post s1j-what-sessions-know`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. M1: What a session must know, at the moment it needs it: principles and its role's rules at start; the rest just in time by theme, from the prompt and the task
2. C1: The carte at the moment of decision: situations per role, traps on their module, every file read, notes tested; measured by `carte_ab.py`
3. N4: Claude Code's `/code-review` before a milestone or shared-module step lands; its findings on the post
4. V1a: Stage tasks at launch; `form` is the part's ordered plan; an Item is a piece of that plan, proved by its cases
5. CA6: Say it once in the commands: no task-list paragraph with 0 steps, no "run lessons check" from lessons check, no delete hint with none to delete, no `--keep-train` hint for a missing train, a device cap that holds still (`docs/cleanup/command-audit-2026-12-10.md` § 6)
6. CA8: Rules in one place, the ledger. Folded 2026-12-10: `AGENTS.md`, `DESIGN-PRINCIPLES.md` and § 0.1 are pointers to P1-P13, R22-R33, D7. Left: the copies in `KIT-SCRIPTS.md` ("Rules held in code") and `kit/templates/*.md` become pointers; P2, P4, P6, P7, P11-P13 and R26, R27, R32 have only a `code:` anchor, each gets a test that can fail (`docs/cleanup/command-audit-2026-12-10.md` § 8)

> **M1** (author Claude Code, verifier Antigravity on `agy`, todo)
> - **M1 What a session must know, at the moment it needs it** (owner, 2026-12-10: "resume would list the distilled
>   principles, and rules that are necessary at a session start (depending on the role), and the rest could maybe appear
>   by a hook or something else based on rule and principle themes according to the prompt or task at hand (basically,
>   the just in time stage idea applied to principles vs rules showing)"; his words of 2026-11-24: principles grouped
>   into themes "that the ai knows when it's relevant to visit").
>   - **Found, measured 2026-12-10:** the orchestrator's brief (1,263 bytes, what `start` prints) showed none of his
>     rules or decisions, against P4.1 step 5; the full resume (38,105 chars, past RESUME_MAX_BYTES 22,008) printed them
>     last, from char 33,990, beyond the 30,000 a session gets inline (TOOL_OUTPUT_FITS_CHARS): a session read none of
>     them. The first fix is on `fix/rules-in-brief` (D6): the brief holds the distilled principles and the rules and
>     decisions its role needs at start, under BRIEF_BYTES; one line counts the rest; the full resume prints them near
>     its top.
>   - **The rest, just in time by theme** (what is not built): each ledger entry and principle has its `theme` (EM3's
>     themes; P5.2's pillars when they land). At the first prompt and at each new prompt (`stage_gate`'s
>     UserPromptSubmit / agy's PreInvocation: no new hook), at `step new` (the task's words) and at a part's intent
>     (`form`'s goal and cases), the words are matched to themes (a keyword index built at landing, no model call) and
>     the matching rules and principles are printed once a session each, one line, with their id. The file-scope JIT
>     (F*/O* at the first edit of a file in their scope) stays.
>   - **Better than themes alone: rules keyed to the action they govern** (Claude Code's proposal, 2026-12-10, from this
>     session's own breaches, each at an action, not in a topic: R6 at a push, R17 when asking the owner, R20 when
>     claiming an absence, R18 when writing a numeric limit, D6 at the end of a turn after a problem was found and only
>     told). Each entry gets a `trigger` besides its `theme`: a tool or command (`git push`, `AskUserQuestion`/a question
>     post, a write under `kit/` with a number), a stage (`step new`, intent, `done`, Stop), or a file scope. The hooks
>     that already run there (the PreToolUse guard, `stage_gate`, `save_on_stop`'s Stop note) print the rule once a
>     session at that moment, one line; where the action can be checked (the runner refusing `--all`, the review's
>     absence flag, N4's findings), the rule is that check instead (M10's flow). Themes stay for what has no action:
>     principles, and the start brief. **Measured:** R21's breach log already names each breach's rule: a rule shown at
>     its trigger and still broken is promoted to a check; one never triggered in 30 days is proposed for the archive.
>     Example: D6's trigger is Stop with "found"/"gap"/"bug" in the turn's last message and no commit or plan row after it.
>   - **The full resume back under its measured bar** (22,008 bytes, R18): what M1 sends just in time leaves it.
>   - **Tests:** a prompt naming a theme prints its rules once; a second prompt on it prints nothing; a role's start
>     shows its rules and not another role's; the brief stays under 3,000 bytes on the live ledger; the full resume under
>     22,008 on this repo.
>   - **Measured** the way P5.1c measured the carte: `carte_ab.py`'s tasks t8-t10 and t12 are role situations; an arm
>     with M1's just-in-time lines against one without.
>
> **C1** (author Claude Code, verifier Antigravity, todo)
> - **C1 The carte at the moment of decision** (from P5.1c's measure, 2026-12-09: on this repo no carte 62%, carte 52%,
>   oracle 89%: the carte made answers worse; on Harmonize no carte is already 93%). What it lacks: it is a module index,
>   not situations; its traps are one global list that misleads (t5 10->5, t12 7->2, t9 6->3); it skips `scripts/`,
>   `install.py`, `kit/*.py` and has no Kotlin reader (568 of Harmonize's files unread); its notes are stale (`kit.py map`,
>   retired in P3.3); it doubles the tokens (x1.9, x2.1). The build:
>   - a **situations** block per role (the commands, where each refuses and how to pass, the trap and its guarding test),
>     generated from the CLI help, the guides and the refusal texts, kept true by a test;
>   - each trap **on its module or command**, never one global list; `kit.py carte <words>` prints only matching lines;
>   - every file read: `scripts/`, `install.py`, `kit/*.py`; Kotlin and shell readers for consumer projects;
>   - the notes tested: every command and file they name exists;
>   - **pushed at decision points, not read whole:** at `step new` (the modules and traps of the task's files, for the
>     step's prompt), at the part's intent (`audit` hits with their carte line, traps and guarding test), at a role's
>     `start` (its situations block): a lookup, no model call;
>   - measured by `scripts/carte_ab.py` with a fourth arm, `brief` (only that lookup): first beat no carte (62%), then
>     half the gap to the oracle (76%), at no more tokens than no carte. Harmonize needs tasks whose traps are not
>     written in its repo (no carte is at 93% there).
>
> **N4** (author Claude Code, verifier Antigravity (agy steps: reviewed from a Claude Code session), todo)
> - **N4 Claude Code's code review before a step lands, its findings on the post** (owner, 2026-12-09: "Yes").
>
> **V1a** (author Claude Code, verifier Antigravity (on `agy`: `update_steps`), todo)
> #### V1a Stage tasks, and the part's plan in its task list (owner, 2026-12-09: "Yes, you can add it")
> - **Why:** a task in the runtime's task list stays in front of the agent (it survives compaction, the runtime nudges
>   a stale one, and the owner sees it); a stage written only in a template does not. The intent step is plan mode moved
>   to the board (read-only until `kit.py audit --save`, the plan on the post, no approval wait: parts run unattended,
>   R17), but it lacks a plan's shape. And the pieces (`kit.py sub`) and the intent's cases (`form`, checked by `done`)
>   are two lists of one work (goal 5).
> - **1. The stages, as tasks, at launch.** The part's launch line and brief (`kit.py start`) say, as its first action:
>   create the role's stage tasks (a Specialist's Brief, Survey, Build, Check, Land; the Lead's eleven around its Jobs).
>   An instruction, not a hook: no hook can call `TaskCreate`, and none is added (rule 3).
> - **2. `form` becomes the part's plan.** Beside goal, cases, real data, found and rules, `form` holds the plan: its
>   Items in order, each naming the cases it proves and the test that proves them, and what is out of scope. After the
>   intent the part adds those Items as tasks, between Survey and Check.
> - **3. `task_sync` tells a stage from an Item.** A stage task (Claude Code: `metadata: {"stage": "<name>"}`; agy: an
>   `update_steps` item whose title is a stage name) sets the post's `stage`, never an Item: no double of the Stage bar.
>   Every other task stays a piece on the post (`kit.py sub`), as today, carrying its case ids and test from its metadata.
> - **4. Every runtime, the floor first.** The base is an ordered list (agy's `update_steps` has no dependencies or
>   metadata). On Claude Code, `addBlockedBy` adds the order (Build after Survey, Check after every Item, Land after
>   Check) and `metadata` carries cases and tests; neither is required.
> - **5. Enforcement does not move:** the stage gate (no code before the audit) and `done` (each case proved by its named
>   test, F24) are the rules; the task list is the reminder and the view. `done` adds one check inside its existing 8:
>   each Item of the plan is ticked and its cases proved.
> - **V1's `items {done, total, now}`** counts the plan's Items, done when their cases are proved.
> - **Tests:** a launched part's brief names its stage tasks; a `form` plan's Items become pieces with their cases; a
>   stage task sets `stage` and is not a piece (Claude Code metadata and agy `update_steps` both); `done` refuses an
>   Item ticked whose case is unproved; the stage gate is unchanged.
>
> **CA6** (author Claude Code, verifier a `web` session, todo)
> Say it once in the commands: no task-list paragraph with 0 steps, no "run lessons check" from lessons check, no delete hint with none to delete, no `--keep-train` hint for a missing train, a device cap that holds still (`docs/cleanup/command-audit-2026-12-10.md` § 6)
>
> **CA8** (author Claude Code, verifier a `web` session, todo)
> Rules in one place, the ledger. Folded 2026-12-10: `AGENTS.md`, `DESIGN-PRINCIPLES.md` and § 0.1 are pointers to P1-P13, R22-R33, D7. Left: the copies in `KIT-SCRIPTS.md` ("Rules held in code") and `kit/templates/*.md` become pointers; P2, P4, P6, P7, P11-P13 and R26, R27, R32 have only a `code:` anchor, each gets a test that can fail (`docs/cleanup/command-audit-2026-12-10.md` § 8)

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
