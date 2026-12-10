# Board Kit Cleanup: development plan

Status: **draft for the owner's approval** (2026-12-05). Written against `main` at `05e7ddea`. Every line number below
refers to that commit; re-check it with `rg` before you edit, because the numbers drift as soon as a PR lands.

**Revision 2 (same day):** patched with Antigravity's code review: 7 breakages fixed (P1.2 `cloud`, P1.5 install's
review default, P2.1 clerk forwards + MCP brief stamp + F31, P2.2 brief timing on web/agy, P2.3 leader lease + secret
checks + crash backup kept at Stop, P2.4 web couplings, P2.5 role detection/timeout/keys, P3.3 scanners kept for step 0
and Harmonize, P3.5 the 5 doc templates). D8's part-opening steps and Phase 5's P5.2–P5.4 are sequenced after P4.4.
**Revision 11:** screen labels rewritten for a first-time reader (a newcomer's walk through the v0.7 mockup):
Main AI and AI helper instead of Lead and Task AI, the five states in words (Needs you · Working · Picks itself ·
Done · Waiting), "finished" instead of "landed", and a table of the exact sentences the Board shows.
**Revision 10:** the glossary is plain words first: one list, with an agent word only where the plain word
already means something else to the agents (Task, Step, Plan, Test, Map, Memory …); screen words live in
`strings.en.json`; a three-card welcome and a legend.
**Revision 9:** Phase V rewritten with Antigravity's three audits: no `_job/<id>` cards (fields on posts), the
enhancer range corrected, `S 576` kept for the Artifact builder, an optimistic overlay for the owner's taps, V1b split
in three, steady You (§ 12), a one-row header, two-line Job rows, Playbook and Blueprint in the Library (document
viewer), Focus folded into "Your call", quiet Domains, and a positive owner-fields contract instead of the
"nothing invisible" lint.
**Revision 8:** what the redesign keeps from today's page, and V1b (clean the page before new screens).
**Revision 7:** Phase V merged with Antigravity's proposal (Track-first Home with a "Your call" strip, Desk icon
and active-Item line, Blueprint view); vocabulary: Land (not Ship), "Your call" column, Pass / Rework.
**Revision 6:** Phase V, a Board redesign so every state, Stage, Item and Playbook change is visible (V0–V6).
**Revision 5:** every role's Stages and the rest of the kit's vocabulary (states, statuses, columns, kinds, owner
signals, inspection, landing, safety, Playbook entries, contributions, boards across repos, situations).
**Revision 4 (2026-12-06):** the glossary (Board, Domain, Track, Job, Item, Stage, Lead, Specialist, Clerk, Inspector,
Outpost, Desk, Blueprint, Playbook, Handover) and its rollout rule; P3.7 added.
**Revision 3:** `agy_web` and generic `cloud` are separate platforms; P1.5 and P3.1 are split into move and change
PRs; `kit_brief_guard` is deleted in P2.2 with its MCP stamp.

This plan turns the earlier "Before vs After" document (the v1 blueprint) into work that two agents can carry out one PR at a time:
**Claude Code** (cloud/web sessions) and **Antigravity** (`agy`, local, on the owner's computer). It is meant to be
followed literally. When the code and this plan disagree, stop and write the difference into the PR, not around it.

---

## Glossary (the kit's permanent names)

**Plain words first (revision 10).** The Board is read by people who have never managed a project or worked with
AI, so every name the owner sees is an everyday word. Agents and code use the same word, except where the plain
word already means something else to them (a Claude Code tool, a kit command, a Python builtin). Only then does the
concept keep a separate **agent word**, and the reason is written next to it. One list, two names only where needed.

| Concept | On screen (plain) | Agent word (code, briefs, CLI) | Why the agent word differs | Today's word (until P3.7) |
|---|---|---|---|---|
| The shared wall / phone UI | **Board** | Board | | board |
| Lasting area, never closes (Phase 5's "pillar") | **Area** | Domain | "area" is too loose in briefs; Domain names the Phase 5 object | pillar |
| One goal under an Area, closes | **Goal** | Track | "goal" is already the G1/G2 goal tests | train |
| One isolated branch/deliverable | **Task** | Job | "Task" is Claude Code's task tool, and posts have a `task` field | part / step / post |
| Checklist box (`3 of 5`) | **Step** | Item | "step" is today's kit word for a part | piece / sub |
| A Job's lifecycle | **Plan · Explore · Build · Test · Deliver** | Stage: Brief → Survey → Build → Check → Land | "Plan" is plan mode, "Explore" is the Explore agent, "Test" is the test runner, `land` is the CLI | stage (LS4) |
| Coordinator | **Main AI** (its tab: **Chat**) | Lead | a newcomer does not know who "the Lead" is; "Main AI" says it is the AI they talk to | orchestrator |
| Executes one Job | **AI helper** | Specialist | "AI helper" is too vague in briefs, where several roles help | part |
| Relays the owner's phone replies | **Messenger** | Clerk | | clerk |
| Milestone reviewer | **Quality check** (verdict: **Passed** / **Redo**) | Inspector (Pass / Rework) | "check" is a `done` check and a Playbook Check | consultant / review |
| Agent pulling Jobs from machines the Lead can't reach | **Remote helper** | Outpost | | runner |
| Runtime = named capability set | **Where it runs**: Cloud · My computer · Browser | Desk (`web`, `cli`, `agy`, `agy_web`, `cloud`, `default`) | the capability names are code | platform |
| Project map | **Map** | Blueprint | `map` is a Python builtin (`kitcore/map.py` would shadow it) | map / carte |
| Memory | **Memory** | Playbook | "memory" is Claude's own memory and the `memory` skill | memory / ledger |
| Passing the Lead baton | **Handover** | Handover | | handover |
| Owner's yes on a post | **Approve** | Like (costs a yes) | the stored key stays `like` | like |
| Unstick a looping Job | **Try another way** | Nudge | | nudge |
| Merged onto the trunk | **Finished** | Land / landed | `land` is the CLI | landed / merged |
| Owner state of an item | **Needs you · Working · Picks itself · Done · Waiting** | You · Running · Default · Done · Later | "Default" is a setting to a newcomer; the agent words are the § 12 names | the 15 statuses |
| A distilled Playbook entry | **Learned rule** (and the owner's own: **Your rule**) | Principle / Rule | | lesson / invariant |
| One of each kind first | **Try one first** | Canary | | canary |
| Tracks with nothing running | **Up next** | (folded Tracks) | | |

**Screen words live in one place:** `kit/board/strings.en.json` (the strings file the page already loads). No
template, card or brief hard-codes a screen word; `test_strings.py` fails on a screen word written inline. A first
visit shows three welcome cards (what the Board is · where to type · what the colours mean), and one legend button
explains every dot and icon in words (no colour or icon is ever the only signal).

**The sentences the Board shows** (revision 11; each goes into `strings.en.json` as written; `{n}`, `{time}` are filled
in). The test for every line: a person who has never used AI and has never seen the Board understands it without
asking.

| Where | Before (v0.7 mockup) | On screen |
|---|---|---|
| Top of Home, first line | (none) | "Your AI is working on {n} things. {m} need your answer." |
| Home empty state (V-a) | "Nothing needs you · 2 running · 3 landed since you looked" | "Nothing needs you right now · {n} being worked on · {m} finished since you last looked" |
| Strip above the questions | "Waiting for you (3)" · "Swipe card right · left" | "Waiting for you ({n})" · "Swipe right to say yes, left for later" (and the same two choices as visible buttons on every card) |
| Question with a due time | "Auto-picks in 1h 40m · swipe right to approve" | "No rush. If you don't answer by {time}, it picks the recommended option. You can change it after." |
| Recommended option | "(recommended)" | "(recommended)" |
| Memory suggestion | "Playbook suggestion · Keep or Undo" · "New Playbook Principle: …" | "Your AI learned a new rule · Keep it or undo it" · "New learned rule: …" |
| A Job's question | "Needs your call" | "Needs your answer" |
| Where it runs | "Run on my computer Desk" | "Run it on my computer" |
| Canary option | "Run a 2-per-option Canary first" | "Try 2 of each first" |
| Goal block footer | "+4 waiting" · "+3 waiting · 1 done" | "{n} more, not started yet" · "{n} more, not started · {m} done" |
| Goal block footer | "2 landed since yesterday" | "{n} finished since yesterday" |
| Folded goals | "Quiet tracks (12) · 39 waiting" | "Up next ({n} goals, {m} tasks not started)" |
| Task row | "Stage: Build" · "Items: 3 of 5" | "Now: Build" · "Steps: 3 of 5" |
| Loop warning | "Stuck repeating the same scratchpad check 5 times — needs a nudge" | "Stuck: it tried the same thing 5 times" · button "Try another way" |
| Task card checklist | "Items (3 of 5) · Updated by Specialist" | "Steps (3 of 5) · updated by the AI helper" |
| Reply box | "Reply to this Specialist…" | "Write to this AI helper…" |
| Map link in a card | "Blueprint · board-store room (2 Jobs here)" | "On the map: board storage (2 tasks here)" |
| Bottom tabs (phone) | Home · Playbook · Lead | Home · Memory · Chat |
| Header (desktop) | "Tracks" · "3 running · 3 waiting for you" | "Goals" · "{n} being worked on · {m} need you" |

V0's demo controls (phone/desktop, motion, Playbook, Blueprint, Reset) sit in a strip labelled "Demo controls", so a
first-time reader never takes them for the Board.

**Every role has its own Stages** (one word, one list per role; today's `scripts/part_stages.py` `ROLE_STAGES`).
`stage_gate.py` enforces only the Job's; the others are the role's checklist in its template and brief.

| Role | Its Stages (today's wording in brackets) |
|---|---|
| Specialist (a Job) | Brief → Survey → Build → Check → Land |
| Lead | Takeover → Read the Board → Plan (task list + cards) → Launch → Watch → Answer the owner → Done check → Inspect → Act on the verdict → Land → Handover |
| Inspector | Read → Survey the intent → Does the Done hold → Real-project check → Verdict → Record → Report |
| Outpost | Read the Desk's rules → Arm the watcher → Pull Jobs → Do the Job → Answer and close |
| Clerk | Watch → Forward (with typing dots) → Rotate at its context limit |

**Other vocabulary that already exists, now with one word each** (found in code, posts and docs on 2026-12-06):

| Area | One word set | Today's variants it replaces |
|---|---|---|
| **State** (what the owner sees: colour, card, task list), DESIGN-PRINCIPLES § 12 | **You** (orange, waits on the owner) · **Running** (blue, blinks) · **Default** (purple, applies by itself at its due time) · **Done** (green) · **Later** (grey, waiting on another Job or Track) | the 15 `status` values on the board today: complete, dropped, planned, open, merged, held, closed, done, in progress, stalled, ready to merge, checked, answered, waiting…; `state.Status` (P1.3a) keeps a stored status but **every display reads one of these 5** through `state.view(post)` |
| **Status** (stored, `state.Status`) | planned · running · held · done · landed · dropped | the same 15 values, normalized in P1.3a (`complete`/`merged`/`closed` → done or landed by git; `in progress` → running; `stalled` is a flag, not a status) |
| **Board columns** | To do · Waiting for you · Updates · Done (agents: Action · Your call · Updates · Done) | keys `todo`/`question`/`info`/`done` (`post_gate.LANES`, `board.template.html:1145`); the keys stay. "Decisions" is renamed "Your call" in P3.7, so it cannot be confused with a Playbook Decision (`D*`) |
| **Post kinds** | Job · Track · Question · Bug · Feature · Update · Card | `kind` values bug/feature/train/question and none; cards are `_dashboard` ("Where we are") and `_trains` (shown as "Tracks") |
| **Owner signals** | Comment · Like (costs a yes) · Tap (one-tap answer) · Question (asked with `kit.py ask`, has a Default and a due time) · Drop box (files for a post, reached by the Link for AI) | "words", "tapped answer", "ask", "post's drop box" |
| **Inspection** | Inspection (milestone Jobs only) · Verdict: **Pass** or **Rework** | review, CR- post, consultant; the stored values stay `continue`/`redirect` |
| **Getting work to main** | Trunk (= `main`) · Land (merge onto the trunk, once) · Queue (Jobs ready to launch, ranked) · **Start now** (top of the queue) · Blocked by (a prerequisite Job) · Hold (with a reason) | "integrated", "landed stamp", "superseded", `after`, `not_after`, `blocked_by`, "held" |
| **Safety & continuity** | Checkpoint (a save on the Job's branch) · Backup (the Stop-only `refs/wip` save) · Lease (which Lead leads on a computer) · Slot (a free device seat, `device.py`) · Canary (one of each kind first, CN1) · Loop (an exact repeat, stopped) | wip, save, leader, capacity, burst |
| **Playbook entries** | Rule (`R`, the owner's words) · Decision (`D`, with because/rejected) · Fix (`F`) · Observation (`O`) · Principle (distilled) · Check (what `enforced_by` names) · Failure (a redo row) | lesson, invariant, field (retired), redo |
| **Domain contributions** | strengthens · repairs · extends | (new in P5.2) |
| **Boards across repos** | Home board (the repo that owns the Artifact) · Attached board (`repos/<id>/`) · Portfolio (the repos one owner runs) · Consumer (a repo the kit is installed into) | primary, attached, portfolio, consumers |
| **Lead's situations** (`kit.py guide <case>`) | Outposts · Like · Words · Done · Away · Archive · Attached · Handover | as today (they are already one word each) |

**Rollout rule (no churn during Phases 0–3):**
- **New files** take their permanent name on day 1. Examples: `kitcore/blueprint.py` (was `carte.py` in this plan),
  the templates `lead.md`, `specialist.md`, `clerk.md`, `inspector.md`, `outpost.md` (P3.5), `domains.md` (was
  `pillars.md`).
- **Code identifiers, wire/JSON keys** (`posts`, `train`, `status`, `part`) **and CLI commands** (`land`, `done`,
  `resume`) keep today's words until one rename PR, **P3.7**, right after P3.5. Each concept has exactly one word in
  code at any moment; two vocabularies side by side are the duplicate-concept problem this plan removes.
- P3.7 moves every screen word into `strings.en.json` (the "On screen" column), adds CLI aliases (`kit.py job`, `kit.py track` …), and keeps the old words working as
  aliases. Renaming wire keys is out of scope: the stored posts never change shape.
- "Phase" means only this plan's Phases 0–5. A Job's lifecycle is a **Stage**, to match `stage_gate.py`.
- The earlier "Before vs After" document is called "the v1 blueprint" below, so it is not confused with the
  **Blueprint** (the map).

## 0. How to work from this plan (both agents)

### 0.1 The rules

1. **One baton.** Only one open PR may touch `scripts/kit.py`, `kit/kitcore/`, `kit/hook.py`, `kit/hooks/` or
   `install.py` at a time. The status table (§ 0.3) says who holds it. A PR marked **parallel-safe** in § 4 may run
   alongside it, because its files do not overlap.
2. **Move PRs change no behaviour.** A PR whose title starts with `move:` only relocates code. Function bodies stay
   byte-identical except for import lines and the module prefix on calls. Behaviour changes go in a separate PR, titled
   `change:`. If a move needs a behaviour change to work, stop and split the PR.
3. **Delete before you add.** A PR that adds a hook, guard or check also deletes everything that one replaces, in the
   same PR. The total count of hooks, `done` checks and status functions must never go up between two PRs.
4. **Tests.** Run the scoped runner the way `AGENTS.md` says:
   `python3 scripts/run_all_tests.py --keep-going <words>`. Never use `--all`, and never start a run that would launch
   every suite. Each PR lists its exact words in § 4. A test can only be deleted in the same PR that deletes the
   mechanism it guards, and the PR description names that pairing.
5. **Branch.** Use `cleanup/<PR id>-<slug>` (for example `cleanup/P1.2-platform`), cut from the latest `origin/main`.
   Run `git merge origin/main` into the branch before you hand it to the verifier. Never force-push, never rebase a
   shared branch.
6. **Author and verifier (owner, 2026-12-09, replacing "the owner merges", which was never how a step landed: Phases
   0-3 went onto main by `kit.trunk_push` and were verified after).** A change that behaves differently by runtime
   (hooks, platform rows and capabilities, a runtime's paths, the page in real Chromium, an install on a real project)
   is verified on the *other* runtime before it lands (`web` for Claude Code; `cli`/`agy` for Antigravity). Every other
   change lands, by `kit.trunk_push`, once its scoped suites (rule 4) pass on the author's runtime; a fresh session's
   run of the suites a step touches is what catches one step breaking another. The verifier's table stays the record.
   **A step reaches the trunk only through `kit.py land`** (owner, 2026-12-09), which reruns the runner's own selection
   (the suites the change's files reach, by the runner's trace) on the merged tree: never a direct commit to the trunk,
   never a list of test words the author picked. Why: Phases 0-4 were committed straight to `main` with hand-picked
   lists; P4.1b ran its own words and broke P3.8 and P3.2c, whose suites it never ran (Antigravity, 2026-12-09), and
   the redo log saw nothing from 2026-12-05 on, since no step passed through `done` and `land`.
   **While Antigravity is not available** (owner, 2026-12-10): the verifier of a runtime-dependent change is an
   independent Claude Code **web** session (not the author's, started from the PR's branch, its prompt naming repo,
   branch, the commit to verify and the words to run): it verifies what `web` can, and the PR lists what only `agy` can
   test, marked "on agy when available"; the change lands on the web verdict, and the `agy` list stays open in the
   status table.
   **The verifier's verdict is a comment on the PR, or on a post, and its link lands with the change**
   (`kit.py land --branch <b> --verified-by <link>`, L1; `land` refuses a runtime-dependent branch without it)
   (`python3 -I scripts/gh_pr.py comment <N> --body-file <verdict>`;
   on `agy`, outside its sandbox: inside it, git's credential helper cannot answer), naming the commit it verified. A
   verdict left in the verifier's chat is not one: on 2026-12-09 Antigravity approved PR #7 and its post failed in its
   sandbox, unseen, until the owner asked.
   A change with no board post (a cleanup PR, rule 7) passes the same gate before it merges: `kit.py land --branch`
   runs `run_all_tests.py --keep-going --since origin/<trunk>` on the merged tree itself, once. Before each commit only
   the runner's own selection runs (`--keep-going`, no `--since`: what changed since it last passed here), never the
   whole branch again for a small change (the owner, 2026-12-10).
7. **The kit's own hooks during the cleanup.** Start cleanup sessions with `KIT_ROLE=owner`, which `kit_intent_gate`
   already exempts (`kit_intent_gate.py:205-216`). Set `"wip": "off"` under `kit` in `.kit/config.json` until P2.3
   deletes `kit_wip`. **Each open row of § 0.3 is an item of a job** (§ 0.4: about ten jobs, not one per row; the owner,
   2026-12-10), made by `python3 -I scripts/plan_to_board.py --apply` (`--dry-run` first): **the status lives on the
   job**, and the Status column is regenerated from the board (`plan_to_board.py --table`), never edited by hand. This file keeps the reasons
   and the measurements. **It reaches the trunk only through `kit.py land --branch <branch> --post <job>`** (L1, the
   owner, 2026-12-10: "isn't this just offloading stuff from board to GitHub?"), which moves the job to Done; the merge
   commit `land` writes carries the gate's SUMMARY, what was not checked on that runtime and, for a runtime-dependent
   change, the verdict's link. A pull request is optional: a mirror for GitHub's diff view, never merged by hand. The
   guard refuses an agent's push or PR merge to the trunk.
8. **Language and size.** Docstrings and PR text are plain English and short. No new prose rules in tests (§ 5.3).
9. **No rule is lost by a deletion.** Before deleting or rewriting a test, a hook or a code anchor, run
   `python3 -I .kit/kit.py ledger check`. Every active entry in `.board/memory/ledger.md` whose `enforced_by` names it
   must be re-pointed in the same PR to the test or code that now carries it. An entry can only be retired if the owner
   agrees in the PR. P0.3 makes this a test (`tests/test_rules_kept.py`) that fails the PR otherwise.

### 0.2 The PR description template (copy it into every PR)

```markdown
## <PR id> <title>
Author: <Claude Code | Antigravity>   Verifier: <the other>
Kind: move | change
### Scope (files touched)
### Symbols moved            (move PRs: from file:line → to module.symbol, one row each)
### Behaviour changes        (move PRs: "none")
### Tests run                (exact command + the last summary line, on each runtime)
### Tests deleted / rewritten (each paired with the mechanism removed)
### Acceptance checks        (copied from the plan, each ticked)
### Metrics                  (`python3 scripts/cleanup_metrics.py` before → after)
```

### 0.3 Status table (rule 7: an open row is an item of a job, § 0.4; the Status column is `plan_to_board.py --table`'s)

| PR | Title | Author | Verifier | Baton? | Status |
|---|---|---|---|---|---|
| P0.1 | Metrics baseline | Antigravity | Claude Code | no | done |
| P0.2 | Board hygiene (data, not code) | Antigravity | owner | no | done |
| P0.3 | Stop the bleeding (wrong-board writes, auto-RED, wip) | Antigravity | Claude Code | yes | done |
| P0.4 | Characterization tests for the status lies | Antigravity | Claude Code | no | done |
| P0.5 | The plan is checked for silent drops: every retire has a reason, every closed row names its source's Done-when | Claude Code | Antigravity | yes | todo |
| P0.6 | Every ledger check still tests its rule: each entry's `design_breaks` must make its check fail | Claude Code | Antigravity | yes | todo |
| P0.7 | Old board tokens can be forgotten (`board_token.py forget`; C14) | Claude Code | Antigravity | yes | done (to verify by Antigravity) |
| P1.1 | `kitcore` package + `common.py` + boundary lint scaffold | Antigravity | Claude Code | yes | done |
| P1.2 | `platform.py` (capabilities first) | Claude Code | Antigravity | yes | done |
| P1.3a | `state.py`: one status vocabulary | Claude Code | Antigravity | yes | done |
| P1.3b | `state.py`: one "landed" fact | Claude Code | Antigravity | yes | done |
| P1.4 | `board_store.py` + repo-scope guard | Claude Code | Antigravity | yes | done |
| P1.5a | `review.py` (move) | Antigravity | Claude Code | yes | done |
| P1.5b | Review rules: CL74, CL75, RV1, CL65 (change) | Antigravity | Claude Code | yes | done |
| P2.1 | `guard.py` | Claude Code | Antigravity | yes | done |
| P2.2 | `stage_gate.py` + `kit.py audit` | Claude Code | Antigravity | yes | done |
| P2.3 | `save_on_stop.py` | Antigravity | Claude Code | yes | done |
| P2.3b | The work-in-progress bound back, with a save that cannot race (own index, `refs/wip/`) | Claude Code | Antigravity | yes | todo |
| P2.4 | `observe.py` + board side effects into `board_store` | Antigravity | Claude Code | yes | done |
| P2.4b | LG1's loop kinds back, as notices | Claude Code | Antigravity | yes | todo |
| P2.5 | `task_sync.py` | Antigravity | Claude Code | yes | done |
| P2.6 | New hook table, install wiring, old hooks retired | Claude Code | Antigravity | yes | done |
| P3.1a | `landing.py`: merge + unified done/land (move, then the Appendix B check pruning) | Claude Code | Antigravity | yes | done (to verify by Antigravity) |
| P3.1b | Landing features: BG1 `--bg`, RG1, R8 `blocked_by`, CL63 `--take` (change) | Claude Code | Antigravity | yes | done (to verify by Antigravity) |
| P3.1c | The owner's words checked at `done` again (restores `check_asked`/`check_his_words`, within the 8 checks) | Claude Code | Antigravity | no (first of the restorations) | done (to verify by Antigravity) |
| P3.1d | `done` proves a step's check can fail again (`breaks` run; CL87; F24) | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.1e | SW1/SW2's reach checks at `done` (texts, config defaults, index, matrix) | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.1f | A landed stamp is the step's own work (`git cherry`); every post re-checked once | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.1g | BG1: the orchestrator's long calls refused in the foreground (owner: refuse again) | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.1h | `land` re-proves a step's own check after the merge | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.2 | `resume.py` (< 3 KB brief) | Claude Code | Antigravity | yes | done (to verify by Antigravity; 1 open point below: `ls3`) |
| P3.2b | `resume` only reads: its 3 writes move (branch + lease → first prompt / `kit.py start`; train close → `land`) | Claude Code | Antigravity | no (before P3.4b) | done (to verify by Antigravity) |
| P3.2c | `resume` writes nothing at all: its 5 other writes move (fetches, first-resume record, delta → `start`; facts → `facts`/`queue`/`launch`/`land`) | Claude Code | Antigravity | no (before P3.4b) | done (to verify by Antigravity) |
| P3.2d | LS1 and CL66 ported from their unmerged branches | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.3 | `carte.py`, map retired | Antigravity | Claude Code | yes | done, verified on web (2026-12-08; open points resolved) |
| P3.3b | Install draws the first carte and its health line (`m2`) | Antigravity | Claude Code | yes | done by Claude Code (owner: finish Phase 3; to verify by Antigravity) |
| P3.3c | Parts keep the carte true again: `carte add`/`confirm` on `workflow.md`, the anchored-diff check inside `done` check 6, the 14-day flag, MAP6's modules read | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.3d | `carte flow`: find the leak, with memory's joints, in every project (audit 2, #18) | Claude Code | Antigravity | yes | done (to verify by Antigravity) |
| P3.4 | The rest of `kit.py` → pieces run in its namespace (option A); `kit.py` ≤ 200 lines | Claude Code | Antigravity | yes | done (to verify by Antigravity; git aliases and `rule()` done in P3.4b) |
| P3.4b | The pieces become real modules (option B), one at a time as each piece's tests are rewritten | Claude Code | Antigravity | yes, piece by piece | done (to verify by Antigravity): all 23 pieces are modules, `kit.py` 187 lines; the platform-keyed `rule()` rows go to P3.4c |
| P3.4c | Every `PLATFORM_RULES` row derived from capabilities (`spawn`, `delegate`, `child_list`, `task_store`, `message`, `owner_terminal`); no behaviour keyed by platform name | Claude Code | Antigravity on `cli` and `agy` | no | done (to verify by Antigravity on `cli` and `agy`) |
| P3.4d | The three P3.4c follow-ups: `hook_format`; web liveness from its own mechanism; `guide.situation` from capabilities; lint: no comparison of a detected platform with a platform's name | Claude Code | Antigravity on `cli` and `agy` | no | done (to verify by Antigravity on `cli` and `agy`) |
| P3.4e | The matrix is measured: R1's three probe tiers (every session, cached per machine, the owner once per platform), report never replace; `agy_web` restored; `browser` axis; `gemini_tasks` profile (R2); R1's bridge decided | Claude Code | Antigravity on `agy_web`, `agy`, `cli`; a second Claude Code session on `web` | no | done (to verify on agy_web, agy, cli by Antigravity; web by a second Claude Code session) |
| P3.5 | 4 base role templates + 5 doc templates (24 → 9) | Antigravity | Claude Code | parallel-safe after P1.2 | done |
| P3.6 | `.kit/` self-copy check | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.7 | Glossary rename: UI labels + CLI aliases (no wire-key change) | Antigravity | Claude Code | yes | done, verified on web (2026-12-08) |
| P3.8 | ST1's trial harness restored as `scripts/trials.py` (audit 2, #17) | Claude Code | Antigravity | yes | done (to verify by Antigravity) |
| P3.9 | Simplicity review of everything added since audit 2 (keep, simplify or retire, measured) | a fresh session | the owner | no | done (read by the owner 2026-12-09; the duplicate check runs cut: P3.9e) |
| P3.9a | `stamps`: "built into PX" proved by the plan (PX done), never by the old branch's function names (`ow1`) | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.9b | `stamps`: "PX + PY" needs each done; a true stamp, or a branch with no own work, cached per tip (`follow_facts` 3.7 s → 0.7 s) | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.9c | BG1's line in every orchestrator resume: 366 → 171 B (the refusal unchanged) | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.9d | `carte flow`'s line in every part prompt: 191 → 117 B | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P3.9e | The step's check is not run again where the suites just ran its files green (`done` before `breaks`, `land` after the merge; owner: "If they test the same thing, they should be cut") | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P4.0 | Fix kinds and found work recorded again (M10, `found_work`), before P4.1 | Claude Code | Antigravity | no | done (to verify by Antigravity) |
| P4.1 | Ledger slimmed and kept; automatic flow failures → entries → checks (`memory.py`, `distil.py`) | Claude Code | owner + Antigravity | yes | done (to verify by Antigravity; 4 questions for the owner under the step) |
| P4.1b | Past chats searchable everywhere: chat log from `usage.py`, `kit.py find`, the search-before-absence rule, the end-of-turn reminder, usage read across sessions | Claude Code | Antigravity on `cli` and `agy`; a second Claude Code session on `web` | yes (after P4.1) | done (to verify by Antigravity) |
| P4.1c | R19: every breach logged from the transcript (BL1 ported onto `usage.py`) | Claude Code | Antigravity | yes | done (to verify by Antigravity) |
| P4.1d | The page shows what waits on the owner again: the Waiting card (BD8), the For-you highlight | Claude Code (the owner asked for the whole phase) | Antigravity | yes | done (to verify by Antigravity) |
| P4.2 | Scripts and meta-test pruning | Claude Code (the owner asked for the whole phase) | Antigravity | yes | done (to verify by Antigravity) |
| P4.3 | `install.py` migration + Harmonize dry run | Claude Code (the owner asked for the whole phase) | Antigravity | yes | done (to verify by Antigravity; Harmonize not republished, the owner's call) |
| P4.4 | Final measurement and docs | Claude Code | owner | no | done (to verify by Antigravity) |
| V0 | Board mockup at 390 / 1280 px (no code) | Antigravity | owner + Claude Code | no (parallel-safe now) | done |
| V1b-1 | Page cleanup: one CSS system, dead code, 4 live bugs | Antigravity | Claude Code | no (`kit/board/` only) | done |
| V1b-2 | Page cleanup: one icon registry, icons in markup | Antigravity | Claude Code | no | done |
| V1b-3 | Page cleanup: observers, the write shortcut, reduced motion | Antigravity | Claude Code | no | done |
| V1a | Stage tasks at launch; `form` is the part's ordered plan; an Item is a piece of that plan, proved by its cases | Claude Code | Antigravity (on `agy`: `update_steps`) | yes | todo |
| N1 | A runtime's question tool becomes a question post (AskUserQuestion; agy's ask) | Claude Code | Antigravity | no | todo |
| N2 | Antigravity's plan and walkthrough files become `form` and the done report | Antigravity | Claude Code | no | todo |
| N3 | A wakeup or a scheduled task becomes a Default post with its due time | Claude Code | Antigravity | no | todo |
| N4 | Claude Code's `/code-review` before a milestone or shared-module step lands; its findings on the post | Claude Code | Antigravity (agy steps: reviewed from a Claude Code session) | no | todo |
| N5 | Work done by hand again becomes a script: the rule (his words of 2026-11-26) and its detector at Stop | Claude Code | Antigravity | no | todo |
| N6 | The runner's `--since` selection is whole in a fresh clone (static imports when no trace is recorded) | Claude Code | Antigravity | no | todo |
| A1 | The Artifact tool, measured on the real board: the store's server-side rules, the page's capabilities, native comment threads | Claude Code (`web`) | Antigravity | no | done (`docs/cleanup/artifact-tool-2026-12-10.md`; to verify by Antigravity) |
| A1a | The owner's signals (Like, Tap, owner comments) under a `pageOnly` path: no session can write as the owner; the guard refuses a redeclare or republish that drops it | Claude Code (`web`) | Antigravity | yes | todo |
| A1b | The drop box: an upload on the post (`assets`), its ids on the post, listed by `kit.py artifact read` | Claude Code (`web`) | Antigravity | no | todo |
| A1c | The Link Readers work: declared connectors, tool names from `listTools()`, `send_message` dropped, contract current | Claude Code (`web`) | Antigravity | no | todo |
| A1d | Start the orchestrator from the page: a button fires its scheduled task when none runs (a fresh session, 16.5 s, $0.31); the `sample` quick answers dropped | Claude Code (`web`) | Antigravity | no | todo |
| A1f | The web clerk in the kit: started on Haiku at low effort by the kit (`handover.py`'s web call passes no model; only Harmonize's `next-clerk.py` sets it), wake by `ArtifactComments` `watch`, automatic hand-over at 80k | Claude Code (`web`) | Antigravity | yes | todo |
| A1e | The store's tools by capability, never by name: hooks and printed calls handle every form (`ArtifactData`, `mcp__claude-artifacts__db_*`); a dead form is detected, said once, never insisted on | Claude Code (`web`) | Antigravity | yes | todo |
| C1 | The carte at the moment of decision: situations per role, traps on their module, every file read, notes tested; measured by `carte_ab.py` | Claude Code | Antigravity | yes | todo |
| O1 | Limits measured, never guessed, checked again (MS1's check, deleted in P4.2 with no reason) | Claude Code | Antigravity | no | todo |
| LA1 | No count refuses work: `step new`'s 6-piece and 12-step caps and `plan_to_board`'s 6-item job cap gone (each was a p90 or agy's list, never an outcome); a step splits by separate groups of files, a train ends when its goal is met (`docs/cleanup/limit-audit-2026-12-10.md`) | Claude Code | Antigravity | no | done |
| LA2 | `distil.PARTS_A_DAY = 1`, the audit's one arbitrary limit left (off by default, never fired): one automatic part open at a time instead of one a day, when `kit.distil.open_parts` is first turned on (`docs/cleanup/limit-audit-2026-12-10.md`) | Claude Code | Antigravity | no | todo |
| O2 | The connector deny is part of install and surveyed by step 0, in every project | Claude Code | Antigravity on `cli`, `agy` | no | todo |
| O3 | No output discarded on a failure path, as one check, not a patch per place (the owner, 2026-12-10: "discarding output is a common theme"; CL46, R8, the funnel; on 12-10 `land`'s rerun on main threw away the failing suite's text and the profile it detected, and five hand runs found it): a lint fails any subprocess call whose result leads to a refusal, a FAIL or a red, and whose captured stdout/stderr is not in what is printed; `land`'s refusal shows the main rerun's last lines and the detected platform | Claude Code | Antigravity on `cli` | no | todo |
| O4 | Installable by anyone: no Harmonize code in what the kit ships | Claude Code | Antigravity | no | todo |
| O5 | Parity: a feature on one platform has its equivalent on the others, checked | Claude Code | Antigravity | no | todo |
| O6 | The page's asks left partial: the one-row phone header tested at his bar; the media demo post's title; split trains drawn as forks | Antigravity | Claude Code | no | todo |
| O7 | Appendix F's two features get rows: where a step runs, suggested; a long test run sent to `web` | Claude Code | Antigravity | no | todo |
| M1 | What a session must know, at the moment it needs it: principles and its role's rules at start; the rest just in time by theme, from the prompt and the task | Claude Code | Antigravity on `agy` | yes | todo |
| T1 | `test_cl37_usage` passes alone and under the runner (a detached child still writing when the temp folder is removed) | Claude Code | Antigravity | no | todo |
| H1 | `resume` shows the branches not yet landed (git) and the plan's open rows: no hand-over document is ever needed, no GitHub read | Claude Code | a `web` session | yes | todo |
| T2 | Tests declare what they need: the runner says "not checked here" (never a pass or a red on main), `--as <platform> --list`, `land` writes it in the merge; the plan onto the board (`plan_to_board.py`), a landed job in Done (`docs/cleanup/T1-plan-2026-12-10.md`) | Claude Code (`web`) | Claude Code on `cli` (rule 6: runner, probe, landing) | no | built (PR #12's branch), to verify on `cli` |
| L1 | The trunk moves only through `kit.py land`: `land --branch` for work with no post (merged-tree gate, verdict for runtime-dependent changes, the record in the merge commit); the guard refuses an agent's push or PR merge to the trunk; PRs only a mirror | Claude Code (`web`) | Claude Code on `cli` (rule 6: hooks) | yes | built (PR #12's branch), to verify on `cli` |
| H2 | A hand-over reads what its successor will read (`resume`), and stops on a gap | Claude Code | a `web` session | yes | todo |
| W1 | The owner's view without the page: one command, in plain words, what runs, what waits on him, what is next per goal | Claude Code | a `web` session | no | todo |
| W2 | Headless and mixed: the clerk follows where the owner talks; lead and runner by platform, tested; the board server runs without its page | Claude Code | a `web` session; `agy` when available | yes | todo |
| W3 | The least technical user: everything from the one-word launch, his ways remembered per platform, the page simple first, the task list as the front page everywhere, questions that never block | Claude Code | a `web` session | no | todo |
| F1 | A flaky test is known once, not fixed by every session: a suite that fails and then passes alone on main is recorded flaky by the runner itself, no model call: the record is a git ref (`refs/kit/flaky/<suite>`), the one store every runtime's runner reaches without a model (a web session has no local board, and only its model can read the Artifact board); the push is the claim, atomic (the first wins, the others are refused): it names its session, which may fix it if cheap; a refused or existing claim reports "flaky (known, taken by S)" and goes on (one push against each parallel part fixing it; the record reaches the orchestrator for the next bug-fix job); later runs still run it and show a failure as "flaky (known)", never blocking, never skipped (owner, 2026-12-10) | Claude Code | a `web` session | no | todo |
| F2 | A suite this runtime cannot run is owed, not a reason to wait: `land` notes it on the merge (git note `kit-tests`, "owed: <suite> (needs board_copy)") and lands; the next `land` on a runtime that has the need runs the owed suites on its merged tree with the rest; green clears them; red is bisected only among the commits since the suite last passed, and the commit that broke it gets the fix job. Replaces T2's `--verified-by` demand for not-checked suites (owner, 2026-12-10) | Claude Code | a `cli` session | no | todo |
| G1 | Any session's first write to a kit file prints the suites that guard it (part or not), from the runner's own selection | Claude Code | a `web` session | no | todo |
| CA1 | No refusal a project or runtime cannot clear: done's capability-matrix check only in the kit's repo; the guard's trunk-push and `rm -r` rules read the command's real target; no "ask the owner to run it" where he has no terminal; `plan_to_board.py --dry-run` without a board; `attach` clones on a computer (`docs/cleanup/command-audit-2026-12-10.md` § 1) | Claude Code | a `web` session | yes | todo |
| CA2 | No land or verdict that checked nothing: `land`/`step complete` refuse when no suites are named (`kit.land_suites` from install), never "suites: off" by absence; `reviewed` refuses an unknown review id or a step not complete; `trains close` needs `--why` and no open step; a measure never records a refusal's size (`docs/cleanup/command-audit-2026-12-10.md` § 2) | Claude Code | a `web` session | yes | todo |
| CA3 | One board, one reader: `resume`/`train` ask the board at `local_board_url()` (never a file's presence); `web_takeover` and `kit_cards` use it and write under `.kit/run/`; one post count; one platform answer for `welcome` and `artifact` (`docs/cleanup/command-audit-2026-12-10.md` § 3) | Claude Code | a `web` session | yes | todo |
| CA4 | Text that is true and exits right: the deletion footer only on deletions; `hold` says the rule its `--why` failed; `land` on a planned step says planned; rc=1 on every not-found; bad JSON said in one line; no cut URL, no `None`; the index names real paths (`docs/cleanup/command-audit-2026-12-10.md` § 4) | Claude Code | a `web` session | no | todo |
| CA5 | A failed command leaves nothing: `launch` writes its prompt on the step's branch and undoes its worktree and branch when the start fails; a checkpoint stages the step's files, never every untracked file (`docs/cleanup/command-audit-2026-12-10.md` § 5) | Claude Code | a `web` session | yes | todo |
| CA6 | Say it once in the commands: no task-list paragraph with 0 steps, no "run lessons check" from lessons check, no delete hint with none to delete, no `--keep-train` hint for a missing train, a device cap that holds still (`docs/cleanup/command-audit-2026-12-10.md` § 6) | Claude Code | a `web` session | no | todo |
| CA7 | No host or runtime assumed: the part's clone line from origin as it is (not only GitHub); done's next line names the runtime's message tool from `platform.py` (`docs/cleanup/command-audit-2026-12-10.md` § 7) | Claude Code | a `web` session | no | todo |
| CA8 | Rules in one place, the ledger: each rule copied in `AGENTS.md`, `DESIGN-PRINCIPLES.md`, § 0.1, `KIT-SCRIPTS.md` or a template becomes one ledger entry with its check, the copy a pointer to its id; the design principles, § 0.1 rule 3 and the B1-B5 lints get entries (`docs/cleanup/command-audit-2026-12-10.md` § 8) | Claude Code | a `web` session | no | todo |
| V1 | Owner-facing fields on posts + `_now`/`_playbook`/`_blueprint` cards | Claude Code | Antigravity | yes | todo |
| V2 | Home: Tracks + "Your call" strip + two-line Job rows + one-row header | Antigravity | Claude Code | no | todo |
| V3 | Job card in the sheet / OS window | Antigravity | Claude Code | no | todo |
| V6 | Owner-fields contract + phone checks | Claude Code | Antigravity | no | todo |
| V5 | The Library: Playbook + Blueprint in the document viewer | Antigravity | Claude Code | no | todo |
| V4 | Domains on Home (after P5.2) | Antigravity | Claude Code | no | todo |
| V7a | Account limits: how each platform reports them, probed (web, Claude Code CLI, Antigravity CLI, Antigravity web) | Antigravity (agy, cli, agy_web) + Claude Code (web) | the other one | no (parallel-safe) | todo |
| V7b | Account limits: `kit.py limits record`, one file per account on `kit-usage`; the writers | Claude Code | Antigravity | no | todo |
| V7c | Account limits: one chip per account in the header bar, with its platform mark | Antigravity | Claude Code | no | todo |
| P5.1 | Step 0 architecture survey | Antigravity | Claude Code | no | done |
| P5.1b | Step 0 reads the whole project, wherever it lives (sources, routes, snapshot) | Claude Code | Antigravity | no (parallel-safe) | todo |
| P5.1c | The carte and the step-0 survey measured blind (`map3`) | Antigravity | Claude Code | yes | todo |
| P5.2 | Pillars: `pillars.md`, contributions recorded at `land` | Claude Code | Antigravity | yes | todo |
| P5.3 | Automatic pillar distillation (same engine as P4.1) | Claude Code | Antigravity | yes | todo |
| P5.4 | Orchestrator priority by pillar; sprawl and fix-takeover signals | Claude Code | Antigravity | yes | todo |

### 0.4 Jobs: the open rows, grouped (what goes on the board)

A row of § 0.3 is the cleanup's unit of review, not a unit of work: one job per row would start a session for each
small change (the owner, 2026-12-10: "if a job per bug fix was already too much before, how is making the plan 111 jobs
not going to waste tokens"). So each open row is an **item** of one job below (no item count: the limit audit,
2026-12-10, found the old 6 was a p90, never an outcome), and a done row stays here as history, never a job. `scripts/plan_to_board.py`
reads these two tables; a row added to § 0.3 goes into a job here in the same change.

| Track | Goal |
|---|---|
| checks | The kit's checks test what they claim, and its saves never lose work |
| web | The board works on the web: the Artifact store, the clerk and hand-overs |
| platforms | Every runtime does what the others do, and its limits are measured |
| owner | The owner sees and steers the work without effort, with or without the page |
| know | Each session knows what it needs at the moment it needs it |
| pillars | The board helps with the project's architecture (Phase 5) |
| landing | The trunk moves only through `land`, and a test says where it was not checked |

| Job | Track | Title | Rows |
|---|---|---|---|
| K1 | checks | Checks that check | P0.5, P0.6, G1, N6, T1, F1 |
| K2 | checks | Saves, loops and errors said | P2.3b, P2.4b, N5, O3, O4, CA4 |
| W1j | web | The Artifact board | A1a, A1b, A1c, A1d, A1e |
| W2j | web | The web clerk and hand-overs | A1f, H1, H2, W2, CA7 |
| R1j | platforms | Runtime parity | N1, N2, N3, O2, O5, O7 |
| R2j | platforms | Account limits | O1, LA2, V7a, V7b, V7c |
| B1j | owner | The owner's view | W1, W3, O6, CA3 |
| B2j | owner | Board V2 page | V1, V2, V3, V4, V5, V6 |
| S1j | know | What sessions know | M1, C1, N4, V1a, CA6, CA8 |
| PL | pillars | Pillars | P5.1b, P5.1c, P5.2, P5.3, P5.4 |
| LD | landing | Land only through `land`; not checked here | L1, T2, CA1, CA2, CA5, F2 |

Why the split: Antigravity runs on the owner's computer, with the local board server, a real browser, the `agy`
runtime and the Harmonize checkout. It takes the PRs whose proof needs those, and verifies every PR on `cli`/`agy`.
Claude Code takes the long extraction PRs in isolated containers, and verifies every PR on `web` (Artifact board).
The owner may swap any author.

---

## 1. Decisions locked before work starts

| # | Decision | Consequence in code |
|---|---|---|
| D1 | **Capabilities first.** A platform is only a name for a set of capability values. | `kitcore/platform.py` holds `CAPABILITIES` (each one typed and documented) and `PLATFORMS = {name: {capability: value}}`. Code asks `has("board_io", "artifact_mcp")`, never `platform == "web"`. A lint enforces this (§ 5.2, B2). |
| D2 | **Option A: keep the shared Artifact board**, behind one module and a repo-scope guard. | Every board read and write goes through `kitcore/board_store.py`, which adds the prefix itself and refuses a write outside its own repo's scope (§ 3.4). `guard.py` refuses any raw `ArtifactData` write that `board_store` did not plan, and any write outside the scope. |
| D3 | **Stage 1 is a hard block**, enforced by something mechanical. | `stage_gate.py` refuses a part's first code edit until `kit.py audit <post>` has recorded machine-generated `rg` hits, each one classified, plus a non-empty test plan (§ 4, P2.2). No essay and no form syntax. |
| D4 | **Serial execution.** | § 0.1 rule 1. |
| D5 | **New modules live in a package, `kitcore`.** | `kit/kitcore/*.py` is installed to `.kit/kitcore/`. `scripts/kit.py` and the hooks put their own parent (`.kit/` or `kit/`) on `sys.path` explicitly, because `python3 -I` adds neither the script's directory nor `PYTHONPATH`. The name `kitcore` avoids a clash with the folder `kit/` and with the existing flat `kit/landing.py` and siblings. |
| D6 | **Shared run state is per session and redirectable.** | `common.run_dir()` = `$KIT_RUN_DIR` or `.kit/run`; per-session state goes under `run_dir()/s/<session_id>/`. `run_all_tests.py` sets `KIT_RUN_DIR` to a temp directory for every suite, so tests never touch the live `.kit/run/` (the `RA1`/`CL93` mislabelling). |
| D7 | **`.kit/` in this repo stays a real copy**, not a symlink (Windows, `agy` and web clones must work the same), and is checked by a test. | P3.6: one test compares every file `install.py` would put in `.kit/` with what is there. `install.py . --update` refreshes it, in the same commit as the source change. |
| D8 | **Memory distillation is automatic from end to end** (EM3 never got to run on its own: clustering only started at Stop on 2026-12-05 02:47, and nothing called the proposing step). The same engine makes principles and pillars. | `kitcore/distil.py` keeps EM3's clustering core. `kit.py land` runs it after every landing and applies the result with no one having to call it. The owner vetoes with one tap on the board instead of approving each change (§ 4, P4.1 and Phase 5). |

---

## 2. What the code research changed in the blueprint

These facts were checked in the code. The plan relies on them; the blueprint had them wrong or missing.

1. **Hooks:** there are 22 hook scripts plus `kit_config.py`, which is a library (imported by `scripts/kit.py` via
   `_kc()`, `kit.py:2160-2196`). `kit/hook.py` `TABLE` has 45 rows. Three scripts were missing from the blueprint's
   list: `kit_session_start` (the start brief), `kit_stop` (push + ledger sweep) and `kit_pre_compact` (hand-over +
   snapshot). All three carry features that must survive. The `Stop` row for `kit_board_guard` does nothing (its
   `main()` handles only Post events).
2. **LS4 is a model, not a gate.** `scripts/part_stages.py` is imported only by `tests/test_ls4_part_stages.py`. The
   live gate is **IG1** (`kit_intent_gate.py`). Its useful core, `bash_targets()` (`:68-127`, which finds the files a
   Bash command writes) and the role detection (`:205-216`), is reused by `stage_gate.py`. Its requirement (`intent.goal`
   plus `I<n>` cases written in form syntax, after `kit.py train` and `kit.py map` have been run) is replaced.
3. **`g2_goal_tests.py` is not called by `done`.** It is a standalone review script, used only by tests. The `done`
   bureaucracy is the 20 checks in `done()` (`kit.py:8678`), listed and sorted keep/retire in Appendix B.
4. **Auto-RED** comes from `scripts/run_all_tests.py` `on_red` → `record_red` (`:534-549`, `:1181`), which runs
   `kit.py red <suite> --main <sha>`. It also fires during `land` through `kit/landing.py` `suites_gate` (`:296-330`).
   `KIT_RED_NO_STEP` already turns it off.
5. **Secrets are not refused by `kit_guard`.** They are caught in `kit/landing.py` `secret_hits` (`:513`) during the
   WIP save. `guard.py` takes over the `SECRETS` list (`landing.py:40`).
6. **`landing.py` ↔ `kit.py` is a circle of subprocesses:** `landing.steps()` (`:94`) runs `kit.py landing`, and
   `kit.py` runs `.kit/landing.py`. P3.1 ends this.
7. **The capability axes already exist**: `CAPABILITY_AXES` (`kit.py:1449`: host, board_io, repo_access, hooks, leader)
   and `PLATFORM_PROFILES` (`:1450-1457`). But 12 of the 17 `PLATFORM_RULES` keys are literal per-platform rows, and
   about 30 places sniff the environment directly (Appendix C). D1 finishes a design that was already started.
8. **There are 9+ status vocabularies and about 15 "landed" functions** (Appendix D), including two different
   trunk-merge regexes (`landed_on_trunk` `:12470`, `trunk_fact` `:12691`), two stall rules (30 min in `_train_lines`,
   120 min `STALL_MIN` in `post_fact`), and a shadowed duplicate `_step_base` (`:7115` and `:7744`).
9. **This morning's overwrite of Harmonize's cards** came from the kit-cards agent prompt using bare `posts`
   (fixed in text only by `71c46cdd`). **The fix left a second bug:** ArtifactData `out_dir` saves to
   `D/repos/board/posts/`, but `kit_cards.py --board D` reads `D/posts/`. So with the prefix, it sees 0 posts, and the
   non-empty `_dashboard` safety check never runs. **Nothing anywhere refuses a write outside the session's own
   prefix.** Other prompts still use bare collections: `kit/claude/orchestrator.template.md:4`,
   `kit/claude/clerk.template.md:21,28`, `runner.template.md:6`, `kit_board_typing.py:32` (`typing/<post>`),
   `SKILL.board.md:11`.
10. **Tests patch `kit.py` globals:** `kit.ROOT =` (25 sites), `kit._board_write =` (13), `kit._all_posts =` (12),
    `kit._board_request =` (4), `kit._get_post =` (3), `kit.CONFIG =` (1). After a move, those patches would no longer
    reach the moved code. § 5.4 says how each move PR handles them.
11. **The runner never runs** `kit/hooks/test_hooks.py` directly, `kit/test_end_session.py`, `kit/test_git_watch.py`,
    `kit/clerk/test_clerk_pending.py`, `kit/import/test_kit_import.py`, `scripts/test_kit.py`, or 6 of the 10
    `kit/board/*.js` tests. P1.1 adds the kit ones to `SCRIPTS`, so moved code stays covered.

---

## 3. Target architecture

### 3.1 Layout

```text
kit/
  kitcore/                 # new package, installed to .kit/kitcore/
    __init__.py
    common.py              # paths, config, time, text, ONE git wrapper, run_dir(), ensure_full_history()
    platform.py            # capabilities + platforms + detect()                    (D1)
    state.py               # status vocabulary, landed fact, stall rule, step facts, queue rank
    board_store.py         # every board read/write; backends; repo scope; cards; notify; typing
    review.py              # needs_review(post), review records
    landing.py             # launch → done → land, checkpoint, pieces, take-branch   (absorbs kit/landing.py)
    resume.py              # the brief (< 3 KB) and `--full` sections
    carte.py               # generated module index
    map_scan.py            # scanners kept from kit_map.py (TS/Zod, workflows) for consumer projects
    sessions.py            # whoami, liveness, claims, launcher choice
    memory.py              # the slimmed ledger: rules, decisions, fixes, observations, failure log, enforced_by checks
    distil.py              # EM3 clustering core, automatic at land: principles and pillars (D8)
    doctor.py, welcome.py  # the two orphans of today's kit.py
    cli.py                 # argparse + dispatch
  hook.py                  # TABLE with 5 hooks
  hooks/
    guard.py  stage_gate.py  save_on_stop.py  observe.py  task_sync.py
  templates/
    orchestrator.md  part.md  clerk.md  consultant.md   # + BOARD, ORCHESTRATOR, runner, AGENTS, takeover docs
  board/ clerk/ import/ skills/          # kept
  test_guard.py            # the CL48 test-run write guard (kept; not a hook)
  handover.py web_takeover.py append_merge.py end_session.py git_watch.py notify.py   # kept, rewired
scripts/
  kit.py                   # ≤ 200 lines: sys.path + `from kitcore.cli import main`
  run_all_tests.py device.py usage.py step0_scan.py
.board/memory/
  principles.md  decisions.md  pillars.md  architecture.md
tests/
  test_boundaries.py ...
```

### 3.2 Module contracts (public API; everything else is private, with a leading `_`)

| Module | Owns | Public API (first version) | Built from (kit.py ranges unless noted) |
|---|---|---|---|
| `common` | ROOT/CONFIG/BRANCH, config reads, time/text helpers, git | `root()`, `config()`, `cfg(path, default)`, `trunk()`, `git(*args, cwd=None, check=False)`, `run_dir()`, `session_dir(sid)`, `iso()`, `slug()`, `ensure_full_history()` | 51-169; `_kit_config` 5371; the 7 git wrappers (3069, 5685, 7109, 8283, 10983, 12102, 12106); the 19 copies of `main_branch") or "main"` |
| `platform` | which runtime, what it can do | `CAPABILITIES`, `PLATFORMS`, `detect()`, `caps(p=None)`, `has(cap, value=True)`, `rule(name)` (temporary, for old call sites) | 1430-1754 |
| `state` | what a step's status is, and whether it is landed | `Status` (constants), `status(post)`, `is_closed(post)`, `landed(post) → Landed(on_trunk, commit, how)`, `stalled(post, now)`, `step_facts(posts)`, `queue_rank(...)` | 2251-2254, 4310-4313, 9533, 9796-10661, 12025-12245, 12246-12658, 12659-12850, 13420-13730; `kit/board/kit_cards.py:219`, `post_gate.py:56-77`, `mcp_stdio.py:157`, `kit_orchestrator_guard.py:320`, `access.py:258` |
| `board_store` | every board read and write, in every store | `scope()`, `get()`, `list()`, `put()`, `update()`, `batch()`, `comment()`, `ask()`, `plan_artifact()`, `rebuild_cards()`, `typing()`, `ensure_up()`, `sync()`, `reconcile()`, `leader_*()` | 170-1429, 1755-3067 (minus welcome), 5278, 9063-9103, 13843-14024 (attached boards), 15770, 16855 |
| `review` | when a review is due, and its record | `needs_review(post)`, `start(post)`, `record(post, verdict, commit)` | `review` 8915, `review_mode`, `review_due` 13454, `prove_check` 5893, `pair` 5976, `reviewed` 12572 |
| `landing` | launch, done, land | `launch(post)`, `done(post)`, `land(post)`, `checkpoint()`, `pieces(post)` | 5463-5656, 6773-6810, 6884-7083, 8522-8818, 10881-11999, 12851-12990, 15786-16278; `kit/landing.py` whole |
| `resume` | what a session reads first | `brief(role, post=None) → str` (< 3 KB), `full(section)` | 13257-13333, 14025-14452, 15615-15769, 16382-16700 |
| `carte` | where each concept lives | `index() → str`, `module(name)` | new (~150 lines) |

### 3.3 Capabilities (D1, the first version, settled in P1.2 review)

Platforms: `web`, `cli`, `agy`, `agy_web`, `cloud`, `default`. `agy_web` is Antigravity's cloud devbox (Appendix F, `r1`). `cloud` is a generic cloud VM (Jules, Codex Cloud) with no kit hooks or task tool. Both stay first-class because `default`'s values would misclassify them. The old names `arena` and `generic` become aliases of `default`
unless P1.2's grep shows a consumer config uses them; then they stay as names with their own values (one row each,
no code changes).

| Capability | Values | web | cli | agy | agy_web | cloud | default |
|---|---|---|---|---|---|---|---|
| `host` | computer / cloud | cloud | computer | computer | cloud | cloud | computer |
| `board_io` | local_http / artifact_mcp / git_mirror | artifact_mcp | local_http | local_http | git_mirror | git_mirror | git_mirror |
| `board_leader` | local / subordinate | subordinate | local | local | subordinate | subordinate | local |
| `hooks` | claude / agy / none | claude | claude | agy | none | none | none |
| `task_tool` | claude_tasks / agy_steps / none | claude_tasks | claude_tasks | agy_steps | none | none | none |
| `launcher` | create_session / claude_bg / agy_p / invoke_subagent / none | create_session | claude_bg | agy_p | invoke_subagent | none | none |
| `cards_builder` | server / agent | agent | server | server | server | server | server |
| `notify_from` | server / hook | hook | server | server | server | server | server |
| `shallow_clone` | true / false | true | false | false | true | true | false |
| `session_id_env` | env var name | CLAUDE_CODE_REMOTE_SESSION_ID | CLAUDE_CODE_SESSION_ID | (agy conversationId) | none | none | none |

Each of today's 17 `PLATFORM_RULES` keys becomes either a capability above or a small function of capabilities
(for example `artifact_steps = has("board_io", "artifact_mcp")`). P1.2 lists the mapping for all 17 in its PR.
Detection keeps today's order (`_runtime_label` `kit.py:1686`, `_probe_host` `:1666`) and lives only in `detect()`. The `agy_web` column's values are confirmed in P1.2 on Antigravity's cloud devbox, which detects as `cloud` today; `detect()` must tell the two apart (agy markers + cloud host).

### 3.4 Repo scope on the shared Artifact board (D2, what was asked: "add that")

1. **Identity.** `board_store.scope()` returns `Scope(repo_id, prefix, owns_artifact)`:
   - `repo_id` = slug of `kit.github`'s repo name, or else of `project` (the same slug as `kit_artifact_sync.repo_id`, `:93`).
   - `prefix` = `kit.artifact.prefix` if set, else `""` when this repo owns the Artifact, else `repos/<repo_id>/`.
   - `owns_artifact` = `kit.artifact.primary == repo_id` in config, confirmed against `kit_repos/_index.primary.name`
     whenever `board_store` has read the index. **If the config says this repo is primary but the index names another
     repo, every write is refused with that sentence.** If the prefix is missing *and* `owns_artifact` is not true,
     every write is refused: no more silent fallback to the root.
2. **Every write is checked**, in `board_store` itself (`_check_target(collection)`), before any backend runs. A write
   is allowed only if:
   - the collection starts with `prefix` (attached repo), or
   - `owns_artifact` is true and the collection is a root collection that is not under `repos/` (primary repo).
   Shared indexes (`kit_repos/_index`) may only be written by the primary repo. Cards (`_dashboard`, `_trains`) are only
   ever written under the session's own scope.
3. **`guard.py` checks it again** at `PreToolUse ArtifactData`, so a prompt-driven agent (kit-cards, clerk) cannot get
   around it:
   - (a) A write whose collection is outside `scope()` → refused.
   - (b) A write that does not match a call `board_store.plan_artifact()` recorded under `run_dir()/artifact/out/` →
     refused, with the `kit.py` command that would plan it.
   Reads are never refused for scope, because the cross-repo view needs them.
4. **The cards reader is fixed** (P0.3): `kit_cards.py --board D` reads `D/<prefix>posts/`, with the prefix taken from
   `scope()`. With 0 posts read while the Artifact has a `_dashboard`, it refuses instead of skipping the safety check.
5. **Prompts carry no collection names.** The kit-cards agent, clerk, orchestrator, runner and the board skill call
   `kit.py` commands that print the exact planned calls (as `kit.py artifact post` already does). A lint (B5) refuses
   `ArtifactData` call examples with literal collections in `kit/**/*.md`.
6. **Tests** (`tests/test_board_scope.py`, new in P0.3 and extended in P1.4):
   - (1) A repo with prefix `repos/board/` writing `posts/_dashboard` is refused by `board_store` and by `guard.py`.
   - (2) The same repo writing `repos/harmonize/posts/x` is refused.
   - (3) The primary repo writes root `posts/x` and is allowed.
   - (4) The primary repo writes `repos/board/posts/x` and is refused (it is not that board's owner).
   - (5) A missing prefix with `owns_artifact` false refuses every write.
   - (6) Config primary disagreeing with `_index` refuses.
   - (7) Cards built under a prefix read the prefixed `out_dir`, and the safety check fires.
   - (8) A read of another repo's posts is allowed.

---

## 4. The phases, PR by PR

Each PR lists: **Goal**, **Files**, **Steps**, **Tests** (runner words; add the new test files), **Delete**,
**Accept**. "Words" are the arguments to `run_all_tests.py --keep-going`.

### Phase 0: baseline, hygiene, stop the bleeding

#### P0.1 Metrics baseline (parallel-safe)
- **Goal:** numbers to judge every later PR by.
- **Files:** new `scripts/cleanup_metrics.py` (~150 lines), new `docs/cleanup/metrics.jsonl`.
- **Steps:** The script reads only and prints one JSON line:
  - `kit_py_lines`, `kitcore_lines`
  - `hook_scripts`, `hook_rows` (from `kit/hook.py` TABLE)
  - `done_checks` (count of `err` appends in `done()`)
  - `status_functions` (from a fixed list of names; P1.3 updates it)
  - `resume_bytes` per role (runs `kit.py resume --role X` into a temp file)
  - `refusals_per_step`: median and p90 of refused rows per step in `.board/memory/redo/*.jsonl`
  - `red_posts_open` (board git copy)
  - `templates` (count of `*.template.md`)
  - `tests` (count) and `test_seconds` for a fixed word set
  Append the first line to `metrics.jsonl`.
- **Tests:** `tests/test_cleanup_metrics.py`: runs on a fixture repo and checks that the keys exist. Words: `cleanup_metrics`.
- **Accept:** baseline line committed; both agents get the same numbers (± test seconds).

#### P0.2 Board hygiene (data only, no code; owner approves the list first)
- **Goal:** a `resume` that tells the truth today.
- **Steps:**
  1. Antigravity lists the 10 open RED posts with `kit.py red --list`. Rerun each suite on a clean, unshallowed
     `origin/main` worktree. Close the green ones with `kit.py red --green`.
  2. Clear the stale Nov 27–30 "unreached" rows (`CL80`, `CL82`, `CL85`, `M12`, `M13`, `MAP1`). Close the finished loop
     ghosts (`CU1`, `SW2`). Close the answered question `q-two-autonomy-settings-do-nothing-wire-th`. Archive `demo-info-1`.
  3. Freeze the meta trains: no new `EM`/`BL`/`LS`/`SW`/`RED`/`MS` steps. Hold open steps on them with `kit.py hold`.
  4. Apply Appendix F to the open steps. **Superseded** steps are closed with the note "superseded by CLEANUP-PLAN
     <section>". **Built in** steps are held with "built into <PR>", and that PR closes them when it lands. The
     **owner questions** that the plan answers are closed with the answer and a link to the section.
- **Accept:** the owner has seen the list before step 2; `resume` shows no RED or unreached row that git contradicts.

#### P0.3 Stop the bleeding (baton) — `change:`
- **Goal:** end the three live harms now, before the refactor.
- **Files:**
  - `kit/board/kit_cards.py`: prefixed `out_dir`; refuse on 0 posts when the Artifact has a `_dashboard`.
  - `kit/claude/kit-cards.md` and `.claude/agents/kit-cards.md`: use `kit.py cards --plan`, which prints the calls.
  - `kit/hooks/kit_orchestrator_guard.py`: interim scope check (§ 3.4 rule 3a), moved to `guard.py` in P2.1.
  - `scripts/kit.py`: `scope()` interim, inside `attached_board()` `:2083`. Refuse when the prefix is missing and
    `kit.artifact.primary` is not this repo.
  - `scripts/run_all_tests.py`: `record_red` is off unless `kit.red.auto_step` is true. The default is false, and the
    run still prints "RED ON MAIN".
  - `install.py` / `.kit/config.json`: `kit.wip` defaults to `off`.
  - Run `.kit/` refresh with `install.py . --update`.
- **Also:** new `tests/test_rules_kept.py`. It fails if any active ledger entry's `enforced_by` names a test id,
  file or `code:` anchor that no longer exists. It is built on `ledger.check_ledger` (`kit/ledger.py:1052`), which
  already resolves these.
- **Tests:** new `tests/test_board_scope.py` (cases 1, 2, 3, 5, 7 of § 3.4) and `rules_kept`. Words:
  `board_scope cards_command kit_cards orchestrator_guard cl85_red rm1_red run_all_tests cl55_wip`.
- **Delete:** nothing yet. Update `test_cl85_red_on_main`/`test_rm1_red_confirmed` to set `kit.red.auto_step=true`.
- **Accept:**
  - A dry run of the kit-cards agent in this repo writes only under `repos/board/`.
  - A raw `ArtifactData set posts/_dashboard` from this repo is refused by the hook.
  - No RED post is created by a failing scoped run.

#### P0.4 Characterization tests for the known lies (parallel-safe, tests only)
- **Goal:** pin the bugs `state.py` must fix, as `expectedFailure` tests that P1.3 turns green.
- **Files:** new `tests/test_state_truth.py`, with fixtures built from today's posts and a temp git repo:
  - `BL1`: resume says both "loop" and "landed" for one step.
  - `EM6`/`RF1`: a post with `status: "complete: landed at …"` is reported "not complete yet".
  - `land` says "already on the trunk" for a step whose own commits are not on the trunk (`RA1`, `IG1`, `CL93`, `TS1`).
  - The 30-min vs 120-min stall disagreement.
- **Accept:** all tests marked `expectedFailure` with the reason; runner green.

#### P0.5 The plan is checked for silent drops (owner, 2026-12-08)
- Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). The pattern behind every finding: appendix rows closed when their step was done, without checking the source
  post's own "Done when" list, and "retire" cells with no reason.
- A test on `docs/CLEANUP-PLAN.md`: every "retire" cell names a reason or an owner decision; every appendix row marked
  done names the source's "Done when" items it met (or "none, because …"). It runs with the plan's other checks.

#### P0.6 Every ledger check still tests its rule (audit 2, #13)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). A re-point was checked for existing, not for meaning: F24 and F60 are hollow, D5's first clause was never
  enforced. A test runs every entry's `design_breaks` and requires its check to fail, then pass again once restored;
  an entry without `design_breaks` is listed. F60 re-pointed to the guard's length rule; D5's clause enforced or
  narrowed by the owner.
- **Audit 2, #28 (2026-12-09):** EM5's one-topic check reads only the ledger, so a rule restated in code comments,
  `index.py`'s command texts, a goal line (`scripts/review/g2_goal_tests.py`) or a template outlived its merge (CL89's
  "a cause seen twice becomes a step" against D6). The check also reads those texts for each active rule's topic
  words and lists a sentence that says the opposite of the merged rule, for the part to correct or the owner to rule on.

#### P0.7 Old board tokens can be forgotten (C14; owner, 2026-12-08: "Yes for the command")
- **Why:** a board token that was replaced is kept in the machine's `retired_tokens` so a phone that saved it unlocks
  once and is handed the current one (`board_server.py`, the unlock route). Nothing ever removed one, so anyone who
  saw an old token in a log, a `?token=` link or a transcript kept owner access. Proposed by a consultant (C14), never
  taken up (audit 2, #26).
- **The owner's choice:** a command, no expiry. A token the owner names is kept with no expiry; it is read from a file
  when the command runs and is never written in the repo.
- **Delivered (2026-12-08):** `board_token.forget(keep, env)` and `.kit/board_token.py forget [--keep-file F]` (prints
  counts, never a token). The server reads the list at each unlock, so a forgotten token gets 401 at once. Tests:
  `tests/test_board_token.py` (2, both failed without the change) and `tests/test_c14_forget_tokens.py` (a running
  board: forgotten 401, kept 200, current 200). The command index names it. The `.kit/` copies of `board_token.py`
  and `kitcore/review.py` (left stale by `fc2ad2af2`) are current again.

### Phase 1: the single-source-of-truth core

#### P1.1 `kitcore` package, `common.py`, boundary lint scaffold (baton) — `move:`
- **Files:**
  - New `kit/kitcore/__init__.py` and `kit/kitcore/common.py`.
  - `scripts/kit.py`: imports from common and removes the moved code.
  - `install.py`: copy `kit/kitcore/` to `.kit/kitcore/`.
  - New `tests/test_boundaries.py`.
  - `scripts/run_all_tests.py`: `SCRIPTS` gets `kit/hooks/test_hooks.py`, `kit/test_end_session.py`,
    `kit/test_git_watch.py`, `kit/clerk/test_clerk_pending.py`, `kit/import/test_kit_import.py`.
- **Steps:**
  1. Add the path bootstrap at the top of `scripts/kit.py`:
     `_HERE = os.path.dirname(os.path.realpath(__file__)); sys.path.insert(0, _HERE if os.path.isdir(os.path.join(_HERE, "kitcore")) else os.path.join(os.path.dirname(_HERE), "kit"))`.
     Do the same in `kit/hook.py`.
  2. Move to `common`: `ROOT`, `CONFIG`, `BRANCH`, `configure()`, `_kit_config`, `_read_json*`, the time helpers, `_slug`,
     `_short`. Merge the 7 git wrappers into `common.git()` (keep each old name as a one-line alias in `kit.py`; P3.4
     removes them). Add `trunk()` and replace the 19 copies of `main_branch") or "main"`. Add `run_dir()`
     (`$KIT_RUN_DIR` or `.kit/run`) and `session_dir()`. Add `ensure_full_history()`, moved from
     `run_all_tests.unshallow()` (`:1050-1064`); the runner calls it.
  3. Globals: `kit.ROOT` stays as a name, but `configure()` writes `common.ROOT`. Moved code reads `common.root()`. The
     25 test sites that set `kit.ROOT =` are changed to `kit.configure(root)` (§ 5.4).
  4. `run_all_tests.py` sets `KIT_RUN_DIR` to the suite's temp directory (D6).
  5. Fix the shadowed `_step_base` (`:7115` vs `:7744`). This is the one allowed non-move: keep the 2-arg version,
     and the PR lists its 4 callers.
- **Lints added (B1):** no `subprocess` call running `git` outside `common.py`, `kit/landing.py` and the hooks (an
  allowlist that shrinks in later PRs).
- **Tests:** words: `boundaries kit landing install new_install kit_copies sw1 checkout_fresh cl37_usage board_token cl62`, plus `test_hooks`.
- **Accept:** `kit.py` shrinks by at least 300 lines; `python3 -I .kit/kit.py resume` works from `.kit/` on both
  runtimes; the runner sets `KIT_RUN_DIR`.

#### P1.2 `platform.py`, capabilities first (baton) — `move:` then `change:` in two commits
- **Steps:**
  1. Move `PLATFORMS`, aliases, `CAPABILITY_AXES`, `PLATFORM_PROFILES`, `PLATFORM_RULES`, `_ancestor`, `_probe_host`,
     `_runtime_label`, `_platform`, `_capabilities`, `_rule` and `_is_web` (it has no callers, so delete it) into
     `kitcore/platform.py` (`kit.py:1430-1754`).
  2. Rebuild them as § 3.3: `CAPABILITIES` + `PLATFORMS`. The 17 rules become capabilities or functions. `rule(name)`
     stays as a thin adapter, so the 55 `_rule(...)` call sites keep working; they are converted module by module in
     P3.x.
  3. Replace every bypass in Appendix C with `detect()`/`caps()`/`has()`. That includes the hooks, which now
     `from kitcore import platform`.
- **Lint B2:** the strings `CLAUDE_CODE_REMOTE`, `AGY_PID`, `ANTIGRAVITY_`, `KIT_CLI`, `CLAUDECODE`, `LMARENA` and
  `KIT_PLATFORM` may appear only in `kitcore/platform.py` (allowlist: `install.py`, tests). No `== "web"|"cli"|"agy"`
  comparisons outside `platform.py`.
- **Tests:** rewrite `tests/test_platform_matrix.py` (832 lines) as invariants:
  - every platform has every capability, with an allowed value;
  - every alias resolves;
  - `detect()` is checked on a table of environments.
  Delete its prose checks (`test_every_part_and_orchestrator_guide_names_platform_rules`,
  `test_part_guides_and_k2_document_real_project_by_platform`). Words:
  `platform pl1 cl44 launch_runtime sw1 sw2 boundaries welcome cl64 device_and_takeover`.
- **Accept:** Appendix C's list is empty outside `platform.py`; resume on web shows no `agy` text, and on agy no web text.

#### P1.3a `state.py`: one status vocabulary (baton) — `change:`
- **Steps:**
  1. Write `Status` with the full value set that is in use. Get it by scanning every post's `status` on the board git
     copy and listing the distinct values in the PR.
  2. `status(post)` normalizes, so `"complete: landed at …"` reads as `COMPLETE` + `landed_at`.
  3. `is_closed()`.
  3b. `view(post)` returns one of the 5 owner-facing states (You, Running, Default, Done, Later; DESIGN-PRINCIPLES
      § 12). The page, the cards and the task list all read it, so a colour can never disagree with a status.
  4. Replace the 9 vocabularies (Appendix D, part 1) with imports. That includes `kit/board/kit_cards.py:219`,
     `post_gate.py`, `mcp_stdio.py:157` and `access.py:258`. `kit_orchestrator_guard.py:320` is deleted in P2.6 anyway.
- **Lint B3:** no `["status"]` / `.get("status")` reads outside `state.py` and `board_store.py` (allowlist:
  `kit/board/board_server.py` storage code and `board.template.html`).
- **Tests:** `test_state_truth.py`'s EM6/RF1 case turns green. Words:
  `state_truth queue_rank kit_cards post_gate mcp bt1 bt2 lf1 resume ra1 lr1 boundaries`.

#### P1.3b `state.py`: one "landed" fact (baton) — `change:`
- **Steps:**
  1. Write `landed(post)`. The step's own commits are `step_own_commits` (`:12192`), and their presence on the trunk
     uses one merge regex (keep `trunk_fact`'s, `:12691`, and delete `landed_on_trunk`'s). It returns
     `Landed(on_trunk, commit, how ∈ {merge, cherry, stamp, superseded})`.
  2. `stalled(post, now)`: one rule (`STALL_MIN = 120` + session liveness); the 30-minute rule in `_train_lines` goes.
  3. Point `landing_steps`, `post_fact`, `follow_facts`, `integration_state`, `resume_check`, `_train_lines` and
     `kit/landing.py land()` at it.
  4. Delete the functions Appendix D marks "→ landed()".
- **Tests:** `test_state_truth.py` all green. Words: `state_truth landing land_message lf1 ia1 bt1 bt2 cu1 resume ra1 cl71 boundaries`.
- **Accept:** the 15 functions are reduced to 1 public function plus at most 3 private helpers; `metrics.status_functions` drops accordingly.

- **As built (P1.3a and P1.3b, recorded 2026-12-07): partly done, the accept not met.**
  - **The count rose instead of falling:** `metrics.status_functions` went from 27 at the baseline (05e7ddea) to 33
    after Phase 1 (0147e4d1), and is still 33 at bef34c436. This breaks the "counts never go up" rule (§ 2, rule 3).
  - **Why:** commit `1047d55af` added `kit/kitcore/state.py` with 6 functions on the metric's list (`status`,
    `is_complete`, `is_closed`, `post_state`, `view`, `stalled`), but step 4 of both P1.3a ("replace the 9
    vocabularies with imports") and P1.3b ("delete the functions Appendix D marks → landed()") was not done. No old
    definition was removed.
  - **Still defined (27):**
    - `scripts/kit.py` (22): `_is_card_done`, `_on_trunk`, `_open_step`, `_status_rank`, `_step_open`,
      `integrated_commit`, `integration_state`, `landed_on_trunk`, `landed_open`, `landed_stamp_true`,
      `merged_branches`, `own_landed`, `own_off_trunk`, `own_on_trunk`, `own_work`, `post_fact`, `stamp_fact`,
      `stamp_holds_own`, `step_box`, `step_facts`, `step_state`, `trunk_fact`. Some only delegate to `state.py` now
      (`step_state` returns `_state.post_state(p)`); others, such as `landed_on_trunk`, `trunk_fact`, `post_fact` and
      `integration_state`, still hold their own logic.
    - `kit/board/post_gate.py` (3): `is_complete`, `is_step`, `proved`.
    - `kit/board/kit_cards.py` (1): `post_state`.
    - `kit/landing.py` (1): `_landed`.
  - **Also missing:** the public `landed(post)` P1.3b step 1 names is not in `state.py`.
  - **To finish:** do step 4 of each (callers import from `state.py`, then the old definitions go), and add
    `landed()`. The accept stands: 1 public function plus at most 3 private helpers for "landed", and the count back
    below the baseline of 27.
  - **How it was missed:** P1.3a/b were marked done without comparing the metrics to the baseline. The rise was found
    when the Phase 1 snapshot was read at the start of Phase 2 and reported in chat, but it was not written here until now.
- **Finished (2026-12-07, Claude Code, `ccr-a253ab8e-rbv8hs`): `metrics.status_functions` 33 → 14 (baseline 27).**
  - **P1.3a step 4:** `_status_rank`, `_CLOSED`, `_is_card_done`, `_CLOSED_CARD_STATUSES`, `_step_open`, `_open_step`,
    `step_state`, `STEP_DONE/CLOSED/HELD`, `kit_cards.post_state` and its regexes, `post_gate.is_complete`,
    `mcp_stdio.CLOSED_STATUSES` and `access.py`'s list are gone; every caller reads `kitcore.state`. The standalone
    fallbacks went too (kitcore is installed beside them); tests that copied `kit_cards.py` or `post_gate.py` alone copy
    `kitcore` with them. `state._COMPLETE_RE` no longer reads "done step A; …" as done (cl28; none of board-mirror's 62
    statuses changes).
  - **P1.3b:** `state.landed(post, pid, root, seen)` returns one `Landed` per step, read from git on first use:
    `commit` / `how` / `why_not` / `newer` (the fact), `stamp` / `restamp` (the stamp's truth and its correction), `off`,
    `own`, `integrated`, `open`. Deleted from `kit.py`: the 14 functions of Appendix D § 2 and the git readers only they
    used (`step_own_commits`, `own_subject`, `_names_step`, `_trunk_merges`, `_trunk_commits`, `_trunk_line`, the stamp
    cache). `landing_steps`, `follow_facts`, `resume_check`, the trains, `integration_state` and the stale-step lines
    read `landed()`. `kit/landing.py _landed` is renamed `_record_land`: it records a landing, decides none.
  - **One fact, not two:** land (`landed_on_trunk`) and the facts pass (`trunk_fact`) were one rule each; now both read
    `Landed._fact`: on the trunk at the commit its review read, or at a trunk merge naming its branch, with its later
    own commits in `newer` (landed anyway after a `continue` review, CL71); else the stamp, the branch tip, the merge.
  - **Stall:** `post_fact` asks `state.stalled` (one 120-min rule; an `unknown` session with no time to tell by is
    stalled, as `post_fact` said).
  - **Kept, and why:** `post_fact` and `integration_state` are readers of `landed()` (what to write on a post; an
    integration's report against any ref), with no landed logic of their own. `step_box` is a display tick over
    `post_state`; `merged_branches` and `step_facts` read status through `state`; `post_gate.is_step` / `proved` are step
    shape and proof, not status. `guard_rules.DONE_STATUS` stays: the guard's exact list of completing writes; widening
    it could refuse the kit's own "complete: landed at" writes (P2/P3 decides).
  - **The accept, said plainly:** the landed fact is 1 public function (`landed`) on the metric's list, but `Landed`
    holds about 12 private methods (the git reads the 15 functions did), not "at most 3". They are no longer separate
    answers: each is a step of the one `_fact`, or a property on the same object.
  - **Tests:** the suites that called the deleted functions call `kit._state.landed(...)` (or `_names`, `forget()`).
    `ra1` I9 (`test_stress_I9_code_before_the_intent_on_its_branch_is_still_refused`) fails before and after this change;
    `cu1` I7, `ln1` I6 and `map6` need the live board copy (red on main). `cl30` (3), `cl64` I4, `m16` (5 here, 17 on
    `872e351d`) and `run_all_tests` (session marks) fail on `872e351d` too, no test more with this change.
    `platform_matrix` copied `post_gate.py` without `kitcore`: it copies both now.
- **Verified (2026-12-07, Antigravity, local/agy):** caught and fixed two local gaps in P1.3b: `tests/test_bt2_held_and_own_stamps.py:233` (`Goal.setUp`) still patched deleted `kit._stamps_save` (skipped in containers without a board mirror; re-pointed to `kit._state._stamps`) and `kitcore/state.py:_stamps()` now writes under `common.run_dir()` when `root is None` (D6/B6). `.kit/` copies match, `ledger check` ok (33 entries), `metrics.status_functions` 14 (baseline 27), and local/agy suites pass (`state_truth`, `boundaries`, `kit_cards`, `post_gate`, `mcp_artifact_read`, `queue_rank`, `bt1`, `bt2` 19/19 with live-board `Goal`, `lf1`, `ia1`, `land_message`, `landing` 58/58, `resume_*`, `red_lr1_lean_resume_3`, `platform_matrix`, `rules_kept`, `board_local`; `ra1` 17/18 with pre-existing P2.2 I9; `cu1` pre-existing red on main).

#### P1.4 `board_store.py` + repo scope (baton) — `move:` then `change:`
- **Steps:**
  1. Move the ranges in § 3.2. Welcome (`2847-3066`) goes to `welcome.py`.
  2. Backends behind one interface: `LocalHttp` (the server at `kit.board_url`, through `board_cli`'s protocol),
     `ArtifactPlan` (builds calls as `_post_plan`/`batch_calls` do today, records them under
     `run_dir()/artifact/out/`, and prints them), `GitMirror`. `platform.caps()["board_io"]` picks the backend.
  3. § 3.4 in full: `scope()`, `_check_target()`, the primary/index cross-check, config key `kit.artifact.primary`
     (filled in by `install.py --attach` and `kit_artifact_sync.py boards`).
  4. Card rebuild and notifications run inside `put`/`update`/`batch` (as the server's `_materialize_cards_locked`
     does today): `rebuild_cards()` keeps the non-empty guard; `notify` goes through `kit/notify.py announce`.
  5. Every `_board_write`, `_board_request` and `board_cli` subprocess call in `kit.py` (Appendix E) goes through
     `board_store`.
  6. `kit_artifact_sync.py`: the `assets` subparser gets `--repo` and goes through `scope()`; `boards` writes the root
     index only when `owns_artifact`.
- **Lints B4/B5:**
  - B4: `ArtifactData`, `kit.artifact.prefix`, `repos/` and `127.0.0.1:8765` may appear only in `board_store.py`
    (allowlist: `kit/board/*`, `kit/claude/*.js`, `kit_artifact_sync.py`, `web_takeover.py`, tests).
  - B5: no literal collection in an `ArtifactData` example in `kit/**/*.md`.
- **Tests:** `test_board_scope.py`, all 8 cases. Words:
  `board_scope artifact cl90 cl91 lw1 mcp_artifact cb1 resume_attached step_attached local_leader reconcile kit_cards cards_command update_board`,
  plus Chromium `test_artifact_repos.js` and `test_artifact_page.js` (run by `test_artifact_cross_repo`).
- **Accept:**
  - Everything in WHAT-NOT-TO-BREAK § 3 still works.
  - `kit.py artifact post <id>` output is byte-identical on fixtures.
  - Antigravity confirms that the local server path (`cli`) and the phone page are unchanged
    (`test_board_local`, `test_page_*`).

#### P1.5a `review.py` (baton) — `move:`
- `install.py` `_review_auto_default()` (`:87-90`) regex-reads `REVIEW_AUTO_DEFAULT` from `scripts/kit.py` and exits
  if it is missing. This PR moves the constant to `kitcore/review.py` and points `install.py` there in the same commit.
- Move the ranges in § 3.2. `needs_review(post)` is the only rule (milestone steps only, at most one review per
  milestone step: `RV1`). `done` and `land` call it.
- Words: `rv1 review cl71 m14 landing boundaries`.
- No behaviour change: today's rules move as they are.

#### P1.5b Review rules from the open steps (baton) — `change:`
- `needs_review` follows Appendix F's review steps:
  - `cl75`: no review when `done` passes, unless the step is a milestone, the audit marks a manual case, or it touches
    a module another pillar owns;
  - `rv1`: the inputs come from the audit, not the intent.
- `cl74`: `done` starts the part's own review; a redirect goes back to that part's session; only a continue reaches
  the orchestrator.
- `cl65`: `review.record(commit)`; `land` checks that exact commit.
- Words: `rv1 review cl71 m14 cl57 landing boundaries`, plus a new `tests/test_review_rules.py` with one case per step.

### Phase 2: from 22 hooks to 4 + `task_sync`

Each P2 PR adds the new hook *and* removes the old rows from `TABLE` in the same PR (rule 3). `install.py`'s `RETIRED`
list gets each deleted file, so consumers lose them on `--update`.

#### P2.1 `guard.py` (PreToolUse, stateless, < 50 ms)
- **Refuses:**
  - `kit_guard`'s rules 1–9 and 12 (destructive rm/find/inline rmtree outside `/tmp`, `git branch -D`, `git clean`,
    `git reset --hard`, force push, remote branch delete, `never_add` paths, the device capacity gate).
  - CN1 rules 10–11 (the canary and burst rules: the owner's standing rule).
  - New: `git add` of a `SECRETS` path (from `landing.py:40`).
  - New: § 3.4 rule 3a/3b on `ArtifactData`.
  - From `kit_orchestrator_guard`, only the deterministic launch checks: `create_session` must match a
    `run_dir()/launch/<pid>.json` record written by `kit.py launch`, including F31's hand-over `source_url` and the
    wrong-repo check (CL26 `known_repos`, `kit_orchestrator_guard.py:192`).
  - The single "·" closing line (CL14/CL60) is advice only, never refused at Stop: the owner's choice, 2026-12-08
    (audit 2, #16), recorded here as the reason.
  - From `kit_say_it_once`, only the length rule: `send_message` > 200 characters, or containing a table or code block.
    **The clerk's forwards are exempt**: a message starting with `FORWARD = "Board comment from the owner"`
    (`kit_say_it_once.py:31`, used at `:312`) passes at any length. The owner's comments run long (p90 263 characters),
    and the clerk passes them on verbatim.
- **Keeps R17** (the owner, 2026-12-05: "that's a good hook"): under `full_auto`, a closing message that asks the
  owner to choose what the session can decide is refused once at Stop, with "do it, then report". It moves into
  `save_on_stop.py`'s Stop pass with `asks_choice` (`kit_say_it_once.py:231-257`) unchanged. It refuses **at most once
  per turn**, and never a turn where the owner's own question was answered. `tests/test_r17_ask_choice.py` carries
  its cases.
- **Keeps R6** the same way (owner rule, quoted: "everything is pushed, always, without asking"): `asks_push`,
  refused once at Stop. `test_asks_push_cases` is kept.
- **Drops:** the closing-length "·" retry (F60 is re-pointed to the guard's length rule on `send_message`), the hand-completion and hand-loop checks (covered by 3b: only
  planned writes pass). `kit_brief_guard` is deleted in P2.2, not here, together with the MCP stamp it feeds.
- **In P2.2, not here (it needs `stage_gate`), coupled code:** `kit/board/mcp_stdio.py` `_brief_refusal` (`:198-233`) reads `.kit/run/brief/last`, which
  `kit_brief_guard` stamps. agy's MCP `board_reply` breaks unless this PR has `stage_gate`'s brief write the stamp at
  `run_dir()/brief/last`, and points `_brief_refusal` at `common.run_dir()`.
- **Delete:** `kit_guard.py`, `kit_orchestrator_guard.py`, the PreToolUse row of `kit_say_it_once`.
  Tests: fold `test_cn1_canary` and `test_orchestrator_guard`'s launch cases into `tests/test_guard_hook.py`. Delete
  `test_g2f_cl72_hand_completion`, and `test_orchestrator_guard::test_docstring_says_subagents_are_exempt`.
- **Accept:** median hook time < 50 ms on 200 recorded Bash calls (Antigravity measures with `observe` off).

- **As built (2026-12-06):**
  - `guard.py` is a 15-line entry; the rules are in `guard_rules.py`, a module, so Python caches its bytecode (one
    1,400-line script compiled at every call ran a 61 ms median; split, 46 ms against the old `kit_guard.py`'s 41 ms on
    the same container, 100 Bash calls). `cleanup_metrics` counts it as a library, like `kit_config.py`.
  - **3b is narrower than written.** Refusing every unplanned ArtifactData write would refuse what the clerk, the
    orchestrator and the parts write raw today (read marks, `waiting_note`, `_orchestrator`, replies, typing dots,
    `kit_artifacts`). 3b refuses what `hand_completion`/`hand_loop` refused (a completion, `proof`, `loop` on a step
    post) unless the write is a kit file or a call `plan_artifact()` recorded. So `test_g2f_cl72_hand_completion` is
    kept, not deleted. Widening 3b waits for P2.4/V1 to route those writes through `board_store`.
  - CL91's read rule (a board read goes to files and is bounded) is kept in the guard: the plan's list left it out,
    but the templates and `usage.py`'s audit rely on it.
  - The guard's subagent path (scope, then 3b, then `subagent_verdict`) is kept as it was.
  - `test_cn1_canary` is kept as it is (it tests `canary.py` too); `test_orchestrator_guard` became
    `tests/test_guard_hook.py`, plus the P2.1 cases (secrets, send rule, planned write, the owner and destructive rules).
- **Verified (2026-12-07, Antigravity, local/agy):** `tests/test_guard_hook.py` 13/13 pass; 200 Bash calls through `guard.py` (observe off) on this VM measured 179.3 ms median / 263.1 ms p90 (bare `python3 -I` startup is 40.3 ms here; Claude container median was 46 ms).

#### P2.2 `stage_gate.py` + `kit.py audit` (SessionStart / UserPromptSubmit / PreToolUse / PostToolUse)
- **SessionStart:** prints the project lines (today's `kit_session_start`) and the say-it-once line as guidance only.
  It keeps `kit_session_start`'s `landing.py setup` and `fresh` calls.
- **The part's brief arrives when the role is known, not at SessionStart.** On web, SessionStart runs before the
  opening prompt exists, and a web part has no `KIT_POST` (`create_session` cannot set env vars). So the part's
  `resume.brief(role, post)` is injected once at the first `UserPromptSubmit` (Claude) or `PreInvocation` (agy), after
  the role and post are found. Detection is kept from `kit_task_train.part_post()`: `KIT_POST`, then the first
  prompt in the transcript, then the branch name.
- **The audit** (`kit.py audit <post> --query '<rg pattern>' [--query …]`):
  - It runs `rg -n --no-heading` itself over the project (honouring `.gitignore`).
  - It writes `run_dir()/form/<post>.audit.md` with one line per hit: `path:line | ??? | <text>`.
  - The agent replaces each `???` with `change`, `helper` or `out`, and adds a `## tests` list. At least 1 test name is
    required, and 1 must be marked `[cross-entry]`.
  - `kit.py audit <post> --save` checks that every hit is classified and that the hit set still matches a fresh `rg`
    run (± lines the session itself edited), then writes `audit: {queries, hits, classes, tests, at}` onto the post
    through `board_store`.
- **PreToolUse gate:** for a part session (role detection from `kit_intent_gate.py:205-216`, the `CR-` exemption kept),
  a write to a project file (targets via `bash_targets()`, `kit_intent_gate.py:68-127`) is refused until the post has
  `audit.at`. Free paths: outside the project, `run_dir()`, `docs/prompts/`. If the board cannot be read, the edit is
  allowed and a line says so (as today).
- **After `kit.py audit --save`**: inject the 5-line Stage 2 guide once. On Claude this is `PostToolUse`. agy rejects
  `injectSteps` outside SessionStart/PreInvocation/PostInvocation (`kit/hook.py:383-389`), so there it is queued and
  injected at the next `PostInvocation`, as `kit_loop` and `kit_memory_jit` already do.
- **State:** `session_dir(sid)/stage.json`.
- **Delete:**
  - `kit_brief_guard.py` (with the `mcp_stdio.py` stamp change described under P2.1), `kit_intent_gate.py`,
    `kit_session_start.py`, the UserPromptSubmit/Stop/PostToolUse rows of `kit_say_it_once`
    (the file goes away).
  - the `intent` subcommand of kit.py, `parse_intent`, `INTENT_FILL`, `unread_steps`, `post_intent`.
  - Tests of the brief guard: `test_rg2_cut_resume`, `test_cl28_brief`, `test_resume_delta` (brief parts).
  - `scripts/part_stages.py` and `tests/test_ls4_part_stages.py`.
  - `tests/test_ig1_intent_gate.py` and `test_cl87_intent_gate.py` (rewritten into `tests/test_stage_gate.py`, which
    reuses their `bash_targets` cases); `test_intent_first`, `test_intent_run`, `test_cl60_last_message`.
- **Accept:** a scripted part session on each runtime is refused at the first edit and allowed after `audit --save`.
  The refusal text is ≤ 4 lines and names the exact command.

- **As built (2026-12-07):**
  - **The accept, met:** `tests/test_stage_gate.py::Hook` drives a scripted part through `kit/hook.py` on web, CLI and
    agy: the first edit is refused (4 lines, the exact `kit.py audit <post> --query …` and `--save` commands), and the
    same edit passes once `audit.at` is on the post. 25 tests in that file.
  - **Kept, against the delete list:** `parse_intent`, `INTENT_FILL` (reworded: `done` sends the intent with the form)
    and `check_intent`/`intent_coverage`, because `done` still reads `## intent` from the form. So
    `test_cl87_intent_gate` and `test_intent_run` stay (they test `intent_coverage`), and `test_intent_first` was
    retargeted to the templates' audit lines. `test_cl60_last_message` keeps `Resume` and `Replay`; `test_cl28_brief`
    loses its `Guard` class only. Gone with the `intent` subcommand: `intent_dated`, `post_intent`, `first_code_commit_at`,
    `_part_tip`, `unread_steps`/`mark_read`, and done's intent-after-code check.
  - **Moved, not dropped:** the R6/R17 Stop pass of `kit_say_it_once` is `save_on_stop.closing_verdict` (step 6b), its
    rules in `guard_rules.closing_reason`/`asks_choice`/`full_auto`; the ledger's R6, R17 and F60 point there. The
    brief stamp the MCP `board_reply` reads is written by `stage_gate`'s PostToolUse on `kit.py resume` (and by the
    MCP's own `board_resume`), under `KIT_RUN_DIR` when set. `forks.py`: the say-it-once job maps to `save_on_stop.py`.
  - **Dropped, as planned:** the orchestrator's reply refusal on Bash/ArtifactData (CL28/RG2; it stays only in the agy
    MCP `board_reply`), the cut-resume refusal, the per-prompt say-it-once reminders. The orchestrator templates no
    longer promise the refusal. The Stage 1 brief is the audit instruction, not a second print of the resume.
  - **Counts:** `hook_scripts` 6, rows per runtime web 16, CLI 16, agy 15 (were 20/20/18), settings lines 19 (were 23);
    4 hooks, `part_stages.py` and 3 test files deleted. The map's anchors moved to `stage_gate.py` and
    `test_stage_gate.py` (685 of 685 resolve).
- **Verified (2026-12-07, Antigravity, local/agy):** caught `kit.py audit` failing on machines without `rg` installed (`FileNotFoundError: 'rg'`); added `git ls-files` + Python regex fallback in `_rg_hits()`, and `tests/test_stage_gate.py` passes 25/25 locally.

#### P2.3 `save_on_stop.py` (Stop / PreCompact / SessionEnd): the only hook that writes git
- **One process, in this order on Stop:**
  1. The usage row (`usage.py hook`, no git).
  2. On web (`has("host", "cloud")`) and when the repo owns its board: `web_takeover.save()`.
  3. If tracked files are dirty on a **step branch**: `landing.secret_hits` and the conflict-marker check run first
     (`landing.py:513`, and the checks `save()` runs today); then `landing.checkpoint(push=True)`. **Anywhere else** (the
     trunk, an orchestrator checkout): the crash backup that `kit_wip` made, kept but only here. It is an isolated
     commit on `refs/wip/<branch>`, built through a temp `GIT_INDEX_FILE` (`landing.save()`, minus the CL55 real-index
     bypass), and pushed to `wip/<branch>`. A web container that is reclaimed loses nothing. It never runs in the
     background and never on PostToolUse, so it cannot race the agent's own commits.
  4. Push unpushed commits (`kit_stop`'s logic: two tries, never forced).
  5. Usage branch push (the `kit-usage` plumbing).
  5b. The orchestrator's local-leader lease (CL82): `kit.py leader turn` renews or releases it, as
      `kit_queue_stop.py:54-64` does today. It does nothing on web (`board_leader=subordinate`) and never blocks.
  6. The orchestrator's start-now gate (`kit_queue_stop`, ledger F33) keeps refusing the Stop **once per turn**
     while a start-now step is neither launched nor held. R6, R17 and F33 are the only Stop refusals left; each refuses
     at most once per turn.
  7. At the context limit (orchestrator 380k, clerk 80k) it blocks **once** with the hand-over steps (kept from
     `kit_pre_compact`).
- **PreCompact:** the snapshot into `<memory_dir>/before-compaction.md` (kept).
- **Delete:** `kit_wip.py`, `kit_stop.py`, `kit_web_save.py`, `kit_queue_stop.py`, `kit_usage.py`, `kit_pre_compact.py`.
  Move `session_role` and `inspect_claude_transcript` to `kitcore/sessions.py` first; they are imported elsewhere.
  `kit.wip` config handling goes (the Stop backup always runs). `kit.py save` stays as a manual command. Ledger `sweep`/`cluster` calls move out of Stop: from P4.1, distillation runs at `land`
  (D8). Until P4.1 lands, `save_on_stop` keeps calling `ledger.cluster` exactly as `kit_stop` does today.
  Tests: `test_cl55_wip_public` deleted; `test_sw3_memory_sweep`, `test_rf1_redo_log` (Stop parts), `test_nl1_no_loops`
  (Stop parts) and `test_cl62_start_now_stop` rewritten into `tests/test_save_on_stop.py`; `test_cl37_usage` kept
  (hook entry point renamed).
- **Accept:** 50 scripted Stop events while a `git commit` runs in parallel give 0 lock errors (Antigravity, locally).

- **As built (2026-12-07):**
  - **The accept, measured here (Linux container, not Antigravity):** 50 Stop events while the agent adds and commits
    in a loop. The first build gave `index.lock` errors on the agent's side in 5 of 7 runs: `git status` refreshes the
    index under its lock. `save_on_stop` now sets `GIT_OPTIONAL_LOCKS=0` for itself and every git it starts; 0 errors
    in 9 runs. `tests/test_save_on_stop.py` keeps the probe (it fails 3 of 3 without the line) and one Stop end to end.
  - `session_role` and the transcript readers moved to `kit/hooks/sessions.py`, not `kitcore/`: kitcore is installed
    only with the board, and the memory-only install runs this hook too. `cleanup_metrics` counts it as a library.
  - **`kit.wip` is still read** by `landing.save()` (`off` / `local` / `push` / `auto`). The race it guarded against
    is gone (the save runs only at Stop, waited for), so install no longer writes `"wip": "off"` (P0.3's stopgap); a
    project that set `off` keeps it until its owner removes it. Taking the setting out is left to P2.6's config pass.
  - On Claude Code the hook blocks with `{"decision": "block"}` on stdout (as `kit_pre_compact` did), where `kit_stop`
    and `kit_queue_stop` exited 2: one way for all its refusals. A payload with no session id is blocked every time,
    as `kit_stop` did (`stop_hook_active` ends it).
  - The orchestrator test (`guard_rules.is_orchestrator`) cached its answer under session id `x` for every payload
    without one, so one agy orchestrator's Stop made every later id-less call an orchestrator's. Fixed: no id, no cache.
  - `forks.py` folds a hand-over fork against `save_on_stop`'s hand-over section and `sessions.py` only (the whole
    file's words made a fork's own rules look said by the kit).
  - Tests were retargeted in place (sw3, rf1, nl1, cl62, cl89, em3, m12, m13, cl37, cl44, cl61, cl87, landing,
    post_gate, unified_hooks), not folded into `test_save_on_stop.py`; `test_cl55_wip_public` is kept: its save
    cases test `landing.py`, and its hook case now runs `save_on_stop`. The map's anchors to the P2.1 hooks were
    re-pointed to `guard_rules.py` here (P2.1 left them stale).
- **Verified (2026-12-07, Antigravity, local/agy):** `tests/test_save_on_stop.py` 3/3 pass locally, including 50 scripted Stop events in parallel with `git commit` with 0 `index.lock` errors.

#### P2.4 `observe.py` + board side effects into `board_store`
- **`observe.py`** (PostToolUse / PostToolUseFailure / SessionEnd; plain, fail-open):
  - One JSONL line per call to `session_dir(sid)/observe.jsonl`: tool, ms, exit, error hash.
  - The part's activity line: through `board_store.update(... activity)`, detached, at most every 15 s (from
    `kit_activity`).
  - **The loop breaker:** the same tool with the same args and the same non-zero error 5 times in a row → one context
    line telling the session to run `kit.py loop --kind repeat` and stop. It never denies tools; `kit_loop`'s
    tool-lockout is removed.
- **`owner_signal` keeps its two jobs**, inside `observe.py` (UserPromptSubmit + PostToolUse):
  - The owner's corrections still become ledger observations in git (M16): this is how the owner's rules enter memory.
  - Waste is still said in one line, once a turn (ledger O18: a board call past 6, a suite run 3 times, 3 rereads).
  The raw counters go to the JSONL.
- **Board side effects move out of hooks:**
  - `kit_notify` → `board_store` notifies on its own writes (web plans include the notify call).
  - `kit_cards_reminder` → `board_store` rebuilds cards on writes (`cards_builder=server`), or the plan includes the
    kit-cards step (`agent`).
  - `kit_board_up` → `board_store.ensure_up()`, run lazily on the first board call.
  - `kit_board_typing` → the clerk sets `typing/<post>` (in its own scope) when it forwards the owner's comment, using
    `board_store.typing()`.
  - `kit_board_guard`'s version records → done inside `ArtifactPlan` when its plan's result is fed back
    (`kit.py artifact ack`), plus a PostToolUseFailure branch in `observe.py` that records the refused version.
- **Kept web couplings:**
  - `observe.py` on `create_session` records the launched session's id onto the launch record (LN1, today in
    `kit_board_guard`).
  - Artifact notifications fire only after a write is confirmed (the plan's ack), never before: a write refused
    with 409 must not alert the phone.
  - agy has no `SessionEnd`, so `observe` flushes at agy's `Stop`.
- **Delete:** `kit_activity`, `kit_loop`, `kit_owner_signal`, `kit_notify`, `kit_cards_reminder`, `kit_board_up`,
  `kit_board_typing`, `kit_board_guard`.
  - Fold `test_lg1/2/3` into `tests/test_observe.py` (exact-repeat only).
  - Keep `test_em6_swear_phrases` (rewritten against `observe.py`). Delete `test_m19_found_work` (signal parts), `test_em5_one_rule_per_topic` (signal parts),
    `test_ln1_launch_two_calls` (rewritten against `ArtifactPlan`), `test_ls2_redo_jit`, `test_bw1_board_up`
    (→ `ensure_up` test), `test_ts1_no_full_suite` I6 and its stress variant (they read the live ledger).
- **Accept:** notifications, typing dots, cards and the board server restart verified live on web (Claude Code) and on
  cli/agy (Antigravity), using the WHAT-NOT-TO-BREAK steps.
- **As built (2026-12-07): merge first, the side effects move later.** The owner chose this order: one hook now,
  `board_store` once the write-ack (`kit.py artifact ack`) exists and can be checked live.
  - `kit/hooks/observe.py` (entry) + `observe_rules.py` (library) replace the 8 hooks; `kit/hook.py` has 7 rows for
    them where they had 18 (web 32 → 21 rows, cli 29 → 21, agy 20 → 18). Each old hook is a part (`activity_main`,
    `loop_main`, `signal_main`, `records_main`, `notify_main`, `cards_main`, `up_main`, `typing_main`) run on its old
    rows only (`ROUTES`, by runtime and tool); a part that fails is said in a `systemMessage` and never stops the
    others. Its code is the old hooks' own, names that collided renamed.
  - **The side effects stay parts of `observe.py`**: notify, the cards reminder, board-up and typing dots, and the
    board records (versions, launch ids, a refused write's retry). Moving them into `board_store` / the clerk is left
    for when the ack exists; the Accept line above waits for that move.
  - **The loop breaker is new**: the same call failing the same way (`err_hash`: numbers, hashes, times and temp
    paths taken out) 5 times in a row says one line, once; with a post it names `kit.py loop <post> --kind repeat`
    and keeps the evidence for it. No lockout, no other kinds: cycles, "refused again", relaunches and the trunk
    chase went with `kit_loop` (a done refused the same way stays caught by `kit.py redo_refused`). Every call writes
    one JSONL line to `.kit/run/observe/<sid>.jsonl` (t, event, tool, key, exit, err); no `ms` (a PostToolUse payload
    carries no start time).
  - The PreToolUse row is kept (`kit_activity`'s: what a long call starts shows while it runs); SessionEnd is not
    added (nothing needed flushing).
  - Latency, median of 8 on this container: PostToolUse Bash (cli) 48 ms against 102 ms for the 4 old hooks run in
    parallel; UserPromptSubmit (web) 61 against 89; PostToolUse ArtifactData (web) 46 against 117.
  - Tests: `tests/test_observe.py` (new) holds the repeat cases and LG1's `kit.py loop` / resume cases;
    `test_lg1_loop_guard` is deleted; `test_lg2` loses its trunk-chase history and `test_lg3` keeps done's own count
    and start commit. The signal, board and launch suites (m19, em5, em6, ln1, ls2, bw1) were retargeted in place
    rather than deleted: their cases still hold for the parts, and the move to `board_store` will rewrite them.
    `test_ts1` I6 lost only its ledger half; its live-text scan enforces the "never a full run" rule.
    `scripts/loop_replay.py` is archived (`scripts/archive/`, brought forward from P4.2); its data files stay.
- **Verified (2026-12-07, Antigravity, local/agy):** `tests/test_observe.py` 13/13 and `kit/board/test_board_local.py` pass locally; moving board side effects out of `observe.py` into `board_store` stays deferred until `kit.py artifact ack` lands.

#### P2.4b LG1's loop kinds back, as notices (audit 2, #9)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). LG1 caught 43 of 43 real loops with several kinds; P2.4 kept only the exact repeat. Restore the other kinds
  (cycles, a refused call retried, a trunk chase) inside `observe.py` as one-line notices, measured again on the
  recorded loops; the part lockout stays removed: the owner chose notices only (2026-12-08), recorded as P2.4's reason.
  The trunk chase's two limits, `TRUNK_MERGES` and `TRUNK_MINUTES` (sourced by `scripts/measure_limits.py`), go back
  into `tests/test_ms1_measured_limits.py`'s `HEADLINE`, taken out on 2026-12-08 while they are absent.

#### P2.3b The work-in-progress bound, without the race (audit 2 round 2, R4)
- Source: `docs/cleanup/audit2-round2-code.md` / `audit2-round2-records.md` (owner, 2026-12-08). P2.3 moved the WIP save from every `wip_minutes` (5) to Stop only, to avoid racing the agent's own commits
  (`index.lock`, measured). The bound went with it: a session cut mid-turn loses the whole turn. Restore the 5-minute
  bound with a save that cannot race: its own index (`GIT_INDEX_FILE`) and a ref under `refs/wip/`, never the
  working branch's index; measured on the race that P2.3 recorded.

#### P2.5 `task_sync.py` (a pure mirror; 20 s timeout, typically under 2 s)
- **Keep from `kit_task_train`:**
  - Part: TaskCreate/TaskUpdate → `kit.py sub …`; agy `update_steps` matching.
  - Orchestrator: TaskCreate `{train, part}` → `step new`; `in_progress` → `capacity --gate` + `step start`;
    `deleted` → `step drop`.
- **Remove:**
  - `completed` → `step complete --land-bg` (no hidden landing; the orchestrator runs `kit.py done`/`land`).
  - The `TaskCompleted` guard row.
  - `land_relay`.
- **Kept, despite looking like clutter:**
  - The role and post detection of `kit_task_train.part_post()`/`is_orchestrator()`: `KIT_POST`, then the
    transcript's first prompt, then the branch. Env vars alone break web parts (`create_session` sets none), agy
    sub-agents (they inherit `KIT_ROLE=orchestrator`) and CLI warm spares (CL50). This moves to `kitcore/sessions.py`,
    which `stage_gate` uses too.
- **State:** keyed by `CLAUDE_CODE_TASK_LIST_ID` when set (a shared task list spans sessions), else the session id: `run_dir()/tasks/<key>.json`, with the existing fcntl lock.
- **Delete:** `kit_task_train.py`; rewrite `test_train_and_task_train`, `test_bg_step`, `test_cl77_task_once` into
  `tests/test_task_sync.py`.
- **As built (2026-12-07):**
  - `kit/hooks/task_sync.py` is `kit_task_train.py` moved (`git mv`, its history kept) and cut: no `TaskCompleted` row
    (web and cli 21 -> 20 rows), no `land_relay`, and `completed` runs nothing: it answers with
    `kit.py step complete <post>`, which the orchestrator runs and which lands inline. `kit.py`'s `--land-bg`,
    `land_in_background` and its runner went with it. The orchestrator templates (web, CLI, `.kit` copies) say so.
  - Its timeout is 20 s (was 130), each `kit.py` call inside 15 s. State: `.kit/run/tasks/<key>.json`; a record
    `kit_task_train` left (`.kit/run/task-train/kit-task-train-<key>.json`) is moved there on first use.
  - The role and post detection stays in `task_sync.py`, not `kitcore/sessions.py`: the installed hook folders
    (`.claude/hooks/kit/`, `.agents/hooks/kit/`) carry `kit/hooks/` only, not `kitcore`. `kit_intent_gate` and
    `observe_rules` import it from there, as they did from `kit_task_train`. Moving it is left to P2.2 (`stage_gate`),
    which needs it too.
  - Tests: the hook's class (TaskTrainHook) moved from `test_train_and_task_train` to `tests/test_task_sync.py`, its
    completion cases rewritten (the orchestrator's `step complete` gates, reviews and lands; the lost-record case went
    with TaskCompleted) and two added (nothing landed, no event refuses; the old record carried over). The rest of
    `test_train_and_task_train` (trains, resume, post format) and `test_bg_step` / `test_cl77_task_once` (landing,
    resume) test `kit.py`, not the hook: they stay, pointed at `task_sync.py`. sw1's I1 now holds that the hook lands
    nothing; post_gate's HookDies runs on `guard.py`'s PreToolUse row (the TaskCompleted guard row is gone).
- **Verified (2026-12-07, Antigravity, local/agy):** `tests/test_task_sync.py` 11/11 pass locally with `KIT_PLATFORM=cli` isolation (`a995c1e46`).

#### P2.6 New hook table, install wiring
- **`kit/hook.py` TABLE:** 5 hooks (guard, stage_gate, save_on_stop, observe, task_sync) plus `kit_memory_jit` until
  P4.1, for web/cli/agy, including agy's `PreInvocation`/`PostInvocation` (stage_gate injects there).
- **`install.py`:** `HOOKS`/`MEMORY_HOOKS`/`GUARD_HOOKS`/`HOOKS_ADDED` updated; every deleted hook added to `RETIRED`;
  shims for 14 days, as today.
- **Delete** `kit_config.py` after moving `read_refusal`/`seen_record` into `board_store`.
- **Tests:** rewrite `tests/test_unified_hooks.py` for the new table; `test_install_present_runtimes`;
  `test_cl88_hooks_outside_kit`; `test_cl44_agy_runtime` (agy parts). Words:
  `unified_hooks install cl44 cl88 new_install guard_hook stage_gate save_on_stop observe task_sync`.
- **Accept:** `metrics.hook_scripts` ≤ 6, `hook_rows` ≤ 16; a fresh install into a temp repo on each runtime starts a
  session, gates, saves and stops cleanly.

- **As built (2026-12-07):**
  - **The table:** P2.1-P2.5 had already left the six hooks; what was left was 21 rows. A row may now name several
    events (`"UserPromptSubmit PreInvocation PostInvocation"`), and `EVENTS` says which events each runtime has; a
    runtime runs a row on those of its events it has. Three rows of one hook with the same tools and time limit became
    one: stage_gate's prompt/agy-invocation rows, observe's `PostToolUseFailure`+`UserPromptSubmit`, and observe's
    agy invocations + `Stop`. Every runtime gets exactly the rows per event, in the same order, as before (compared
    row by row); the settings lines do not change.
  - **`kit_config.py` deleted.** Its CL91 board rules (`read_refusal`, `board_call`, `seen_record`, `seen_read`,
    `save_mcp_docs`, ...) are at the end of `kitcore/board_store.py`; its config helpers (`project_dir`, `config`,
    `limit`, `in_setup`, `is_claude_payload`, `memory_dir`) are in `sessions.py`, which also gives the hooks
    `board_store(root)` (the loader `guard_rules` had). `kit.py` imports the rules with the rest of `board_store`, so
    CL88's search of the hook folders (`KIT_HOOK_DIRS`, `_kc_candidates`, `_kc`) is gone, and `test_cl88` keeps only
    its real-install case. Without a board (no `.kit/kitcore`) the CL91 read rule does not apply, as there is no
    board to read. `install.py`: `kit_config.py` is in `RETIRED_HOOKS` (an installed copy goes on `--update`, a
    changed one is kept and named; `test_install_present_runtimes::test_P2_6_...`).
  - **Not done:** the 14-day shims were already in place (`retire_old_hooks`); nothing to add.
  - **The accept, measured:** `hook_scripts` 6, `hook_rows` 16. A real `install.py --unified-hooks` into a temp repo
    for `local` (cli and agy) and `claude` (web), then each event through the installed `.kit/hook.py`: SessionStart
    passes, `git reset --hard` is refused, a write passes for a non-part session, Stop backs the dirty work up on
    `refs/wip/<branch>`, and after a commit Stop passes on all three. (The scripted part refused, then allowed after
    `audit --save`, is `test_stage_gate::Hook`.)
  - **Fixed on the way:** lesson K6's check named the cl28 `Guard` test P2.2 removed; it now names
    `test_artifact_cross_repo::CrossRepoSync.test_boards_back_sends_artifact_comments_to_the_repo`. `test_sw3`'s
    fixture needs `guard_rules.py` (save_on_stop imports it since P2.2). `test_em1`'s CL90 break hits whichever file
    holds the code, since the check runs on the trunk.
- **Verified (2026-12-07, Antigravity, local/agy):** `hook_scripts` 6, `hook_rows` 16; `test_unified_hooks` (19/19), `test_install_present_runtimes` (15/15), `test_cl88_hooks_outside_kit` (2/2), and `test_cl44_agy_runtime` (24/24 after setting git identity on temp mirror) pass locally.

### Phase 3: finish the split

#### P3.1a `landing.py` (baton) — `move:` commit, then one `change:` commit for the check pruning
- Merge `kit/landing.py` and the landing ranges of `kit.py` into `kitcore/landing.py`. End the subprocess circle: it
  imports `state`, `board_store`, `review`, `common` directly. Keep `kit/landing.py` as a 10-line forwarder for one
  release (the pre-push hook calls `.kit/landing.py`).
- **`done(post)` checks after the cleanup** (Appendix B gives each one's fate):
  1. The post exists.
  2. The audit is recorded.
  3. `ensure_full_history()`.
  4. The branch contains the trunk (`check_trunk_merged`).
  5. The scoped suites for the branch's changes, plus `boundaries`, are green.
  6. No secret in the diff.
  7. Every piece is done or dropped.
  8. The report field is filled.
  Each refusal names one command.
- **`land(post)`:**
  1. `ensure_full_history()`.
  2. `review.needs_review()`.
  3. Merge once.
  4. Verify with `state.landed()`.
  5. Write the post through `board_store`.
  6. Delete the merged branch.
  A red suite on main stops landing and prints the suite. No RED post.
- **The queue:** overlap is computed on real module paths (`kitcore/*.py`, not `scripts/kit.py`).
- **Delete:** the retired checks and their tests (Appendix B). Remove `record_red`/`close_red` from `run_all_tests.py`.
  `kit.py red` keeps only `--list` and `--green` for old posts, until P4.2.

- **Delivered, move only (2026-12-08, Claude Code, `81c49e3d`):**
  - `kit/landing.py` → `kit/kitcore/landing.py` (land side: `land`, `land_all`, `_record_land`, `suites_gate` and
    the suites helpers, the append-merge helpers, `carried`, `pre_push`, `redo_push`, `setup`, `main`; 794 lines) and
    `kit/kitcore/_save.py` (save side: `save`, `wip_*`, `secret_hits`, `push_base`, `checkpoint_save`, `own_step`,
    `recorded_step` …; 343 lines), split to stay under 900. `_save` reads landing's helpers as `L.x`; landing
    re-exports every `_save` name, so `landing.save`, `landing.secret_hits`, `landing.own_step` still resolve.
  - Bodies byte-identical except: `git()` → `common.git()` and `unshallow()` → `common.ensure_full_history()`
    (rule B1; same messages), `KIT` is kitcore's parent (`.kit/` or `kit/`), and the subprocess circle is gone:
    landing's 7 calls to `.kit/kit.py` (`landing`, `landing --mark`, `landing --all-anyway`, `facts`, `ledger fix`,
    `checkpoint`, `redo`) are `_kit()`, kit.py's `main()` in this process (kit.py registers it; a standalone landing
    loads `<root>/.kit/kit.py` once), and kit.py's `_landing()`/`_landing_mod()` call `kitcore.landing` instead of
    running or loading `.kit/landing.py`. The in-process calls have no timeout of their own (the subprocesses had
    60–2,400 s); nothing in them waits on the network but git, which keeps its own.
  - `kit/landing.py` is a 10-line forwarder (finds kitcore next to it, or beside `KIT_TEST_GUARD` as kit.py does).
  - Tests patched for the move (no test deleted): `bt2`, `cl85`, `g1`, `rv1`, `sw1`, `ts1` patch `kitcore.landing`
    (a forwarder loaded by path is a copy, its attributes do not reach the module); `save_on_stop` copies kitcore;
    `guard_rules.secrets()` reads `kitcore/landing.py` first; B1 drops `kit/landing.py`, B2 names `_save.py`; the
    ms1 timeout baseline row follows the file (11 → 2 + 3).
  - Tests run on `web` (`python3 scripts/run_all_tests.py --keep-going …`): landing, land_message, cl55, cl92,
    cl83, cl71, bg_step, qu1, bt2, cl85, g2f_cl83, g1, rv1, rf1, m15, save_on_stop, ts1, boundaries, guard_hook,
    task_sync, stage_gate, end_session, nl1, kit/hooks/test_hooks, cl44, cl48, em3, ia1, intent_run, state_truth,
    asks_push, m14, review_rules, platform_matrix, templates_render, rules_kept: all pass. Red before and after,
    unchanged: `sw1::I6` (2 cases, `named_missing_commands` gone) and `ra1::test_stress_I9`. `limits_audit`: 24
    refused, as before. `ledger check`: 33 entries, 0 errors.
  - Metrics: `kit_py_lines` 16,230 → 16,221, `kitcore_lines` 5,416 → 6,556; `done_checks` 16, `status_functions`
    14, `hook_rows` 16: unchanged.
- **Delivered, the change (2026-12-08, Claude Code; the owner kept F24, F40, O12, R7, re-pointed):**
  - `done()` has the 8 checks, in `kit/kitcore/_done.py` (284 lines) with `landing_steps` and `land_lines`;
    `kit.py done/landing_steps/land_lines` delegate. Each refusal names one command. Two more where the platform
    says so: `real_project_run: part`, and the git copy only for `board_io=git_mirror` (Appendix B #18). Check 5 runs
    the scoped suites + `boundaries` on the step's own branch (a throwaway tree of `origin/<branch>` when it is not
    checked out), last, only when nothing else refused.
  - Deleted from `kit.py` (Appendix B "retire"): `check_asked`, `check_his_words`, `plain_notes`, `found_work`(`_errors`),
    `record_step_fix`, `decision_breaks`, `intent_coverage`, `hollow_tests`, `test_results`, `red_step` and helpers.
    `prove_check`, `check_intent`, `check_done`, `scan_fix_commits`, `goal_test` stay: other commands call them.
  - `land`: one fetch and merge, the suites on the merged tree, push, verify `origin/<trunk>` holds it, record, drop
    the branch; no post-merge rerun of the post's `check`. A suite red on main stops it, named with its run command;
    no RED post. `record_red`/`close_red` are gone from `run_all_tests.py`; `kit.py red` keeps `--list`, `--green`.
  - The queue's overlap compares module paths (`kitcore/x.py`, `kit.py`; `.kit/landing.py` → `kitcore/landing.py`).
  - Ledger (rule 9): F24 → `test_stage_gate::Audit` + `test_done_checks::F24AuditRequired`; F40 →
    `test_done_checks::F40RefusalsCounted` (each check's refusal reaches the redo log under its own kind, the ledger's
    counted kinds reach `record_refusal`, a refused `land` too); O12 → `test_done_checks::O12SuitesOnTheStepsBranch`;
    R7 stays on `test_cl89_redo::I1`. `ledger check`: 33 entries, 0 errors. Each new test fails with its check broken.
  - Tests deleted with their mechanism: `test_cl87_intent_gate`, `test_intent_run`, the review probe
    `CR-train-reviews-4-intent-gate-probe.py`; classes `cl85::OneStep`, `m19::I2/I4/I6`, `m10::DoneRecordsTheFix`,
    `breaks::DemoStep`, `breaks_cheap::Revert/Asked`, and single cases in m10, post_gate, rm1, landing. Rewritten to the
    new rule: cl85, rm1 (red files nothing), cl51 (git copy on `cloud`), landing (merged failure via `land_suites`).
  - Metrics: `done_checks` 16 → 11 (err sites: 8 checks, 2 platform ones, the form), `status_functions` 14,
    `hook_rows` 16 (rule 3 holds); `kit_py_lines` 16,221 → 15,652, `kitcore_lines` 6,556 → 7,495.
  - Suites run (scoped, `--keep-going`, web): landing, done_checks, post_gate, cl51, platform_matrix, pl1, cl89, nl1,
    cl85, rm1, m10, m19, intent_first, breaks, breaks_cheap, rv1, m15, g2f_cl83, cl71, cl55, boundaries, rules_kept
    and 45 more that call done, land, red or the queue: pass. In-process done tests stub the repo's history,
    secrets and suites (`quiet_repo_checks`): check 5 must never run this repo's suites from a test.
  - Red on HEAD before this change too, not this step's: `sw1::I6` (2), `ra1::test_stress_I9`, ms1 I8 (same
    refusals), `cl28::test_every_kit_command_is_in_the_index`, `run_all_tests::SessionMarksAreNotLeftovers`,
    `fields::test_a_moment_opens_it`, `cl37::test_every_kit_command_offers_it_detached`, `lf1::test_stress_I5`,
    `m16` (I1, I11), `dy1::I6` and `ln1::I6` (red on main, read the live board).

#### P3.1b Landing features from the open steps (baton) — `change:`
- `bg1`: `kit.py land --bg` and `done --bg` run detached; the result is written to `run_dir()/land/<pid>.json`, and
  `resume.brief` shows it once. Nothing is triggered by a task checkbox.
- `rg1`: `end_session.py` for a part pushes its branch and never merges onto main; `land` is the only way onto main.
- `r8`: `state.queue_rank` reads `blocked_by`, and `launch` refuses a step whose prerequisite has not landed.
- `cl63`: `kit.py launch --take` records the runner on the post.
- Words: `landing land_message end_session queue_rank launch cl63 bg_step boundaries`, plus a new
  `tests/test_landing_features.py` with one case per step.
- **Delivered (2026-12-08, Claude Code, `web`):**
  - `bg1`: `kit.py land <post> --bg` and `done <post> --bg` start the same command detached (`kitcore._done.bg_start`,
    `start_new_session`) and return at once; the detached run writes `{cmd, post, rc, ok, text, at}` to
    `run_dir()/land/<post>.json` (`bg_record`, only when `KIT_BG_RESULT` is set). `kit.py resume` prints them under
    "Background results (shown once)" and removes each file it showed (`bg_lines`). No task checkbox triggers anything.
  - `rg1`: `end_session.py` on a step's branch (any step `kit.py landing --branch` names) or in a part's session
    (`KIT_ROLE=part`) pushes the branch and stops: "it reaches main only through `kit.py land <post>`; nothing merged".
    `kit.land: at_done` no longer lets end-session merge a step's branch; `test_landing::AtDone` now says so.
  - `r8`: `queue_rank` reads `blocked_by` (`_unlanded_before`): a prerequisite that is complete but carries no
    `landed` stamp holds the step ("A has not landed (its blocked_by)"), so `order_problem` refuses its launch (the
    `--anyway "<why>"` override stays and is recorded). A dropped prerequisite, or a name no post has, holds nothing.
  - `cl63`: `launch --take` already set the runner of the launching platform; it now also records
    `taken: {from, session, by, at}` on the post and `taken_from` in its answer.
  - Tests: new `tests/test_landing_features.py`, one case per step plus the `land --bg` dispatch (5/5; all 5 fail
    without the change). The scoped words pass (`landing`, `land_message`, `end_session`, `queue_rank`, `launch`,
    `bg_step`, `boundaries`); `ln1::I6` is red on main (it reads the live board's start-now steps), as before.
  - Counts (rule 3): done checks 11, status functions 14, hook rows 16, unchanged. `ledger check`: 33 entries, 0 errors
    (no entry pointed at a deleted test). `limits_audit`: 14 refusals before and after.

#### P3.1c The owner's words are checked at `done` again (owner, 2026-12-08; first of the audit's restorations)
- Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). P3.1a deleted `check_asked`, `check_his_words` and `plain_notes` (commit `6d5437cd0`) on Appendix B's
  "retire", which gave no reason and no replacement. With reviews at milestones only (RV1), nothing compares a step's
  work with what the owner asked.
- **Restore the substance, inside the 8 checks (rule 3: the count of `done` checks does not go up):** fold it into the
  check that already reads the post, not a new one. Every owner comment that started or redirected the step is answered
  by a bar or marked `not_checked` with a reason; each quote is checked against his comment's text.
- Read the deleted code at `6d5437cd0^` (`70c30c795`, CL9b) for the exact rules; keep what worked, drop only what the
  P3.1a refusal metrics show as noise, and record that reason.
- **The lead too** (audit 2 round 2): `plain_notes` (the post's lead in plain words, no file name, hash, command or
  code; DESIGN-PRINCIPLES §9, `form.py:54`) comes back with them; `form._TECH`, `_PRODUCT`, `_MEDIA` have no caller today.
- **Tests:** one per rule, each failing without it; the ledger entries that named the old checks re-pointed (rule 9).
- **Delivered (2026-12-08, Claude Code):**
  - Inside check 8, the report (`done` still has 8 checks): `_done.owner_words` (sources in `asked`; each `asked` item
    named by a bar or not_checked and its quote in his comment; each comment of his under the post answered) and
    `form.plain_notes` (the lead and the verdict name no file, hash or `code`, except his own words, links, product
    names and media). Every refusal reads `report: ...`, so F40 counts it under the report's kind. A comment not on
    this board is a note, not a refusal, as in CL9b.
  - Every rule of `6d5437cd0^` kept: the redo log holds 3 refusals of the old rules (hashes and a flag in a verdict),
    each fixed in 1 to 4 minutes: real catches, no noise. The form's "done refuses a file name, hash, command or
    `code` here" is true again.
  - Tests: `tests/test_p31c_owner_words.py` (11; the 7 refusing cases fail without the change, the 4 passing cases
    guard against over-refusal). No ledger entry named the old checks (none at `6d5437cd0^` either): nothing to
    re-point. DESIGN-PRINCIPLES §9's check line is true again.
  - Scoped, each file alone, pass: p31c_owner_words, done_checks, kit_copies_current, kit_pieces, boundaries,
    platform_matrix, templates_render; the 49 files that run `done`: red before and after, unchanged: cl28, cl44_agy_runtime,
    cl51, claims_notify, ln1, train_and_task_train. `ledger check`: 33 entries.

#### P3.1d `done` proves a step's check can fail again (audit 2, #5)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). The form asks for `breaks`; since P3.1a nothing runs it (cl9, cl9b, lg3), nothing detects a test that proves
  nothing (CL87), and ledger F24 points at a check that only reads the audit's time.
- Inside an existing `done` check (rule 3): run the step's `breaks` against its check and refuse when the check still
  passes; CL87's detector of tests that cannot fail, restored from `6d5437cd0^`; F24 re-pointed to it, its own
  `design_breaks` proving it. Tests fail without each part.
- **Delivered (2026-12-08, Claude Code):**
  - Inside check 5 (still 8 checks), once the scoped suites pass: `_done.check_can_fail` runs the post's `check` on the
    step's own branch in a throwaway copy (`posts.prove_check`, which nothing called since P3.1a), applies `breaks`,
    and refuses "check: still passes after breaks", "check: fails before breaks", "breaks: missing" (when a check is
    given) or a `breaks` that does not apply. A `manual:` check stays the review's (a note).
  - CL87 restored as `kitcore/hollow.py` (`test_results`, `hollow_tests`, 165 lines, from `6d5437cd0^`): a test the
    check printed that passes with a `pass` body, only constant assertions, or nothing of the project touched is
    refused, read in the step's copy (`prove_check(inspect=...)`). Its result key is `result`, not `status` (B3).
  - Ledger F24 re-pointed: `+ test:tests/test_p31d_check_can_fail.py::CheckCanFail`, with its `design_check`,
    `design_breaks` (disables the call in `_done.py`) and `design_proved` (6 of 7 cases fail under it).
    `ledger check`: 33 entries, 0 errors.
  - Tests: `tests/test_p31d_check_can_fail.py` (7; 6 fail without the change, the seventh guards the order: nothing
    runs while the suites are red). Scoped, each file alone, pass: p31d, p31c, done_checks, boundaries, kit_pieces,
    kit_copies_current, platform_matrix; the files that run `done` or `prove_check`: the same 6 red as before.
  - **Decided (owner, 2026-12-09: "Note it"):** a post with no `check` gets a note at `done`, never a refusal, as
    Appendix B #3 kept ("report filled" only). The note is the behaviour that ships; nothing changes in code.

#### P3.1e SW1/SW2's reach checks at `done` (audit 2, #6)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). Deleted in `681f55d00`; P3.3c brought back only the map part. A change must reach: the commands index, the
  texts (README, AGENTS.md, `docs/`, templates) naming no removed command, `install.py` `DEFAULT_KIT` defaults for
  every config key read, and the capability matrix. Restored from `681f55d00^` inside an existing check; `sw1::I6`
  green.
- **Delivered (2026-12-08, Claude Code):**
  - `kitcore/reach.py` (SW2's `check_reach` and its readers, from `681f55d00^`, 600 lines), called in check 6 (the
    branch's diff; still 8 checks, the metric's `done_checks` still 11). Three rules: (1) a command or action added is in
    the COMMANDS index, one removed is named by no text, a text the step changed names only real commands; (2) a
    platform table or hook table changed moves the capability matrix rows and the profiles test; (3) a config key read
    has its one default in `install.py` DEFAULT_KIT, no second literal default, and no guide names a changed default
    or a removed mode. SW2's fourth rule, the map anchor, stays with P3.3c's carte check.
  - Adapted to today's layout: the parser is `kitcore/cli.py` plus the argv commands of `cli_main.py` (`batch`,
    `usage`), the index `kitcore/index.py`, the tables `kitcore/platform.py` and `launch.py`'s CONFIG_MODES. The static
    parser reader now knows P3.7's aliases (`playbook`, `blueprint`, `tracks`...), and the expected matrix is read by
    running the matrix test's module-level statements against that side's own `kitcore.platform` (its `agy_web` and
    `gemini_tasks` columns are built by loops). Config reads through `landing.kit_cfg()` and `K("CONFIG")` count.
  - First run on this branch found 3 stale texts: `_map_code.py` named the retired `kit.py map` (reworded); two
    prose uses of ".kit/kit.py loaded" (`loaded` joins REACH_WORDS). The branch now reaches everything.
  - Tests: `tests/test_p31e_reach.py` (18: SW2's I1, I2, I4, I5 on a today-layout fixture, the static-parser-vs-live
    case, `done` carrying the refusals, and this branch clean); without `reach.py` the file does not import, and the
    `done` case fails with `_done.py` alone reverted. `sw1::I6` green (2 cases, red since P3.1a), its scan read from
    `kitcore.reach`. SW2's I7 on CL91's history is not ported: that history has no `kitcore/cli.py` to read.
  - Also fixed here: P3.1c and P3.1d had each added an `err +=` statement, so `cleanup_metrics.done_checks` read 13;
    both now fold into the existing statements (11 again, `test_p33c_carte_entries` green). F24's `design_breaks`
    re-proved on the new line (6 of 7 fail).
  - Scoped, each file alone, pass: p31e_reach, sw1_switches, p31c, p31d, p33c_carte_entries, done_checks, boundaries,
    kit_pieces, kit_copies_current, platform_matrix. The files that run `done`: the same 6 red as before.

#### P3.1f A landed stamp is the step's own work (audit 2, #7)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). `facts` refuses a landed stamp whose commit carries none of the step branch's own patches (`git cherry`), and a
  "built into PX" note whose PX did not build the post's Done-when items. Then every post re-checked once: ls1, st1,
  cl66, bg1 and r9 first; each wrong status corrected, with the reason, on the board.
- **Delivered (2026-12-08, Claude Code):**
  - `kitcore/stamps.py` (`check`), called by `follow_facts` (so `kit.py facts`, the queue, launch and land) for every
    closed post and every "held: built into PX" post. BT2 read only the `landed` field and commit subjects; this reads
    the branch:
    - a stamp (the `landed` field or "landed at <sha>" in the status) is false when none of the branch's own commits
      is in it (ancestry or `git cherry`), its subject does not name the step, under half of the branch's added lines
      are in its tree (a squash landing keeps them), and it was made before the step's launch or after own commits it
      does not hold;
    - a "built into PX" note is unproved when none of the branch's distinctive new functions is on the trunk (the
      audit's census; `run`, `setup` and test names prove nothing).
    - Own commits: since the branch left the trunk, after the launch, never another step's checkpoint, a prompt commit,
      a commit starting with another part or a review, and on a branch not named for the step only commits naming it.
  - "Done-when items" are measured by that census: a post's Done-when is prose, the functions are what git can count.
  - Dry run over the 336 posts, refined until no false positive: the first version flagged bt1 (another step's
    checkpoint on its branch), cl41 and m5 to m8 (other steps' commits on a shared feature branch), two red-* fixes and
    missed st1 (its stamp predates its launch); each became a test.
  - **Written on the board (local board, by `kit.py facts`), 7 posts, each with its reason in its status:** ls1 and
    st1 `stalled` (false stamps: 0 of 5 commits held; st1's stamp made before its launch); bg1, cl66, r9, bl1, ow1
    `held: not built into PX: 0 of N functions on the trunk` (bl1 was audit 2's too; ow1 is new, the same pattern).
  - Tests: `tests/test_p31f_stamps.py` (17; without `stamps.py` the file does not import, and both facts cases fail
    with `board_facts.py` reverted). `bt2::test_stress_I6_goal` (reads the live board) was red until the corrections
    were written, green after. Scoped, each file alone, pass: p31f, bt1, bt2, ia1, state_truth, landing,
    landing_features, done_checks, boundaries, kit_pieces, kit_copies_current. `ra1`: 2 red, the same before.
  - **Open point (orchestrator):** the owner's Artifact board page and the board's git copy (`origin/board-mirror`)
    do not have the 7 corrections yet. `kit.py facts` prints the 7 `ArtifactData` calls; this session has no
    ArtifactData tool and may push only its own branch. The next orchestrator `kit.py facts` run sends them.

#### P3.1g BG1: the orchestrator never blocks (owner, 2026-12-08: "Refuse again")
- The owner chose to restore BG1 over P3.1b's opt-in `--bg`: the orchestrator's long calls (`land`, `done`, test runs)
  are refused in the foreground and name the `--bg` form; parts are unaffected. Port the refusal from `origin/bg1`
  (7 commits) onto today's guard, tests first.
- **Delivered (2026-12-08, Claude Code, `web`):**
  - `kit/hooks/guard_rules.py`: `_long_call(argv)` and `long_call_refusal(tool_input)` ported from `origin/bg1`
    (`kit_orchestrator_guard`, now guard.py since P2.1), on the guard's own `segments()` (quotes and comments are
    read as the shell reads them). Long calls: `kit.py land`, `kit.py done`, `kit.py step complete` without
    `--land-bg`, `end_session.py`, `run_all_tests.py`, `device.py run --kind tests`, a test suite (unittest, pytest,
    a `test_*.py` or `test_*.js` script), read from the program run, never from words in an echo, grep or message.
    `bash_main` refuses one for a Claude Code Bash call that is not `run_in_background: true` (the boolean), and only
    when `is_orchestrator` says so (the parse first; the role, which reads the transcript, only on a long call); exit
    2, "REFUSED for the orchestrator: …". The refusal names `run_in_background: true`, and for land and done also
    P3.1b's `--bg`; `land/done --bg` themselves pass (they return at once). Parts are never refused.
  - `PLATFORM_RULES["long_calls"]` (kitcore/platform.py), derived from a capability as P3.4c asks:
    `background` where `hook_format` is `claude_settings` (web, cli: the guard's table reads Bash there), else
    `foreground`. Where it is `background`, `kit.py guide done` and resume's "How you launch" print the one sentence
    `guide.BACKGROUND_FORM`. `tests/test_platform_matrix.py` gains the row.
  - Tests: new `tests/test_p31g_long_calls.py` (11 cases: the refusal, the stress cases of origin/bg1, the guides,
    the row against hook.py's table, the real `kit/hook.py web|cli PreToolUse` entry for an orchestrator and a part);
    all 11 fail without the change.

#### P3.1h `land` re-proves a step's own check after the merge (audit 2 round 2, R2)
- Source: `docs/cleanup/audit2-round2-code.md` / `audit2-round2-records.md` (owner, 2026-12-08). Before P3.1a, `land` reran the post's own `check` on the merged tree when the trunk had moved, and refused "its
  check passes on <branch> and fails merged with <trunk>"; P3.1a dropped it with no reason. A step whose check is not
  a suite (real data, a script) can land broken by the merge. Restore the rerun inside `land`'s "test the merged
  result" step (no new check).
- **Delivered (2026-12-08, Claude Code, `web`):**
  - `kitcore/landing.py`: `merged_check(s, w, tip, head, pid, br, t)`, called in `land` right after `suites_gate`
    in the merged worktree, before the push (the "test the merged result" step; `done` keeps 8 checks). When the
    trunk moved (`head != tip`), the post's `check` runs on the merged tree (`_check`, `check_timeout_s`, 900 s); red
    there and green on the branch alone (a `_Tree` at its tip): "NOT LANDED: its check passes on <branch> and fails
    merged with <trunk> (exit N): <tail>", nothing pushed. Red alone too: "cannot run in a bare checkout", said, not a
    hold (as before P3.1a). A `manual:` check is not rerun.
  - Tests: new `tests/test_p31h_land_rerun.py` (4 cases on real repositories and a real board: refused merged, lands
    when green merged, bare-checkout note, `manual:` skipped); I1 and I3 fail without the change (I2 and I4 guard
    against over-refusal and pass either way). `test_landing`'s P3.1a docstring now names the rerun.

#### P3.2 `resume.py` (baton)
- `brief(role, post)`, at most 3,000 bytes, with no folding:
  - Part: task, train goal, owning modules (from `carte`), `principles.md` + `decisions.md` (until P4.1: the 10 lines
    `_principle_lines` gives), audit status.
  - Orchestrator: questions waiting on the owner, the owner's unanswered comments, steps ready to land, held or blocked
    steps. One fact per line, every status from `state`.
- `full(section)` for detail.
- Delete `resume_fit`, the folding, and `RESUME_BYTES` (`kit.py:14121-14452`).
- **Templates:** line 1 no longer says "run resume"; the brief arrives by itself.
- **Tests:** rewrite `test_lr1_lean_resume`/`test_red_lr1_lean_resume_3` as one test: brief ≤ 3,000 bytes on the
  fixture board, and every status in it equals `state.status`. Delete `test_ms1::test_I5_the_resume_bar`.
- **Delivered (2026-12-08, Claude Code, `web`):**
  - `kit/kitcore/resume.py` (new, 104 lines): `brief` as `orchestrator(posts, open_comments, ready)` and
    `part(pid, post, train_goal, modules, principles)`, ≤ `BRIEF_BYTES` = 3,000 by construction (5 items a section,
    the rest counted with the command that shows them; lines cut at 100 characters, the id first), every status
    `state.status`; `full(text, section)`. `kit.py resume --brief [--role part --post P]` prints it and reads only
    (no fetch, no stale gate); `kit.py resume --section <heading>` prints one section of the whole resume.
  - The part's brief arrives by itself: `stage_gate.py` injects it at the first `UserPromptSubmit`/`PreInvocation`,
    before the Stage 1 line (P2.2's design; `BRIEF_TIMEOUT_S` 12, measured 0.47 s).
  - Deleted: `resume_fit`, the folding (`_fold_item`, `_fold_rank`, `_FOLD_ORDER`, `RESUME_FOLD_NOTE`) and
    `RESUME_BYTES`; `resume()` returns its text whole. `RESUME_MAX_BYTES` stays (measured; lr1, cu1 R18 and ms1 I8
    read it).
  - Tests: new `tests/test_resume_brief.py` (8: the size and `state.status` test on a 240-post fixture and on 2,000
    posts, blocked_by, the part brief, `full`, the folding gone, the hook, a folder board; collection fails without
    the change). Deleted `test_red_lr1_lean_resume_3.py`, `test_ms1::test_I5_the_resume_bar…`, and DY1's
    `ResumeFits` (it tested the folding). `test_lr1_lean_resume` is kept whole (34 pass): its tests are on train
    autoclose and the trains view, which stay; only its size bars were the plan's target, and they still hold.
  - Ledger 33 entries, 0 errors; done checks, status functions, hook rows unchanged; limits audit 24 refusals
    before and after.
  - **Open, for the owner:**
    1. ~~Templates line 1 still says "run resume". A part's `resume --role part` also takes its step branch
       (`take_step_branch`) and the orchestrator's runs the leader claim and train autoclose: dropping the line needs
       those moved first, and an orchestrator with no hooks (`generic`, Arena) has nothing to deliver a brief.~~
       Resolved by P3.2b (the owner, 2026-12-08): the three writes moved, `kit.py start` is line 1.
    2. ~~`ls3` (the brief as a delta since `handover-from.json`) is not built; M5's delta of the whole resume stays.~~
       Dropped (owner, 2026-12-09: "go ahead"): P3.2c gave the delta to `start`, and the brief is 1,149 bytes under its 3,000.

#### P3.2b `resume` only reads; its three writes move to where they belong
The owner, 2026-12-08: the brief replaces "run resume" once `resume` writes nothing. Its three writes each belong to
the moment that calls for them, not to a session reading:
- **The step's branch** (`take_step_branch`, with `mark_part_branch`): taken where the part's role and post are found
  and its brief is given: `stage_gate.py`'s first `UserPromptSubmit` (Claude) / `PreInvocation` (agy). Once a session;
  idempotent.
- **The leader lease** (`leader_claim`): the same first-prompt path for the orchestrator, and renewed by every `land`
  and `done` the orchestrator runs (a lease expires: it is renewed by activity, not only at a start).
- **Train close** (`trains_autoclose`): `land`'s record step. A train closes when its last step lands; a read never
  changes the board.
- **`kit.py start [--role R] [--post P]`**: the setup for that role (the branch for a part, the lease for an
  orchestrator), then the brief. Platforms without hooks (`generic`, Arena) run it as their first line; the hook
  calls the same command, so there is one code path. A second run is harmless.
- **Templates and the launch line:** "run `kit.py resume --role …`" as a session's one command becomes `kit.py start
  --role …`; the hooks that read the launch line accept both forms (sessions launched before).
- **`resume` (whole, `--brief`, `--role part`) writes none of the three:** a part not on its step's branch is told
  to run `kit.py start`.
- Counts (rule 3): no new hook row (stage_gate's rows are reused), no done check, no status function.
- **Tests:** `tests/test_start_and_readonly_resume.py`, each case failing without the change.

- **Delivered (2026-12-08, Claude Code, `web`):**
  - `kit.py start [--role R] [--post P]` (`kitpy_cli.py`, `start_setup` and `lease_lines` in `kitpy_resume.py`): a part's
    step branch (`take_step_branch`, `mark_part_branch`, unchanged) or an orchestrator's lease (`leader_claim`, when
    `leader_role` is `local`), then the brief, then the line naming the whole `resume`. In `STARTUP_GUARDED`. A part
    that cannot see git or its post gets a STOP (exit 4).
  - `stage_gate.py`'s first `UserPromptSubmit`/`PreInvocation` runs `kit.py start --role part --post P` for a part
    (then its Stage 1 line) and `kit.py start --role orchestrator` when `KIT_ROLE=orchestrator`, once a session
    (`part_brief`; `BRIEF_TIMEOUT_S` 12 kept; a timeout names the command to run). Its `RESUME` stamp also counts `start`.
  - `land` (one post or `--all`) closes the trains its landing finished (`after_land_lines` → `land_closes_trains` →
    `trains_autoclose`, unchanged), and renews the lease when an orchestrator runs it; `done` renews it too. A refused
    land closes nothing. A train closed this way still says `closed_by: resume` (the field's value is data the reopen
    rule reads; renaming it would need a migration).
  - `resume` writes none of the three: `resume_role` reads the lease (`read_leader`) and says who claims it, no longer
    closes trains, and a part gets `branch_hint` (`kitpy_checkout.py`): the same "no such branch" and "new branch"
    lines as before, or "run `kit.py start …`" when the checkout lacks the step's work.
  - The launch line and templates say `start`: `_launch_text`, `ORCHESTRATOR.md` (3 platforms + the launch prompt),
    `clerk.md`'s orchestrator prompt, the guard's `LAUNCH_WAY`. Every reader accepts both forms: `PART_LAUNCH`,
    `guard_rules.PART_PROMPT` (the create_session check) and `LAUNCH_RE`, `observe_rules.PART_PROMPT`,
    `usage.PART_PROMPT`, `ORCH_CMD`, `ROLE_CMD`.
  - Tests: new `tests/test_start_and_readonly_resume.py` (10; all 10 fail without the change). Re-pointed to `start`:
    `test_cl77_task_once::test_I1…`, `test_launch` (2 asserts). Scoped, each file alone: start, resume_brief,
    part_starts_on_its_work, cl77, cl32, cl49, cl55, lr1, cl87_real_thing, stage_gate, landing, landing_features,
    done_checks, kit_pieces, kit_copies, boundaries, cl40, cl60, guard_hook, launch, launch_runtime, observe,
    platform_matrix, post_gate, task_sync, templates_render, unified_hooks pass.
  - Ledger 33 entries, 0 errors (no entry pointed at resume's writes). Counts unchanged: done checks 11, status
    functions 14, hook rows 16. Limits audit 27 refusals before and after.
  - Red before and after: `cl37_usage::test_every_kit_command_offers_it_detached`, `ln1::I6` (live board), ms1 I8.
    Order pollution, also before: run after `landing_features`, `cl49` or `cl55` in one process, `cl32::Lessons`,
    `cl32::Principles` and `done_checks::F24/F40` fail; alone they pass.
  - Not moved (still written by `resume`, outside the three): the CL53 `checkout_fresh_once` fetch and fast-forward,
    the board's git copy fetch, BT1 `follow_facts`, `record_first_resume`, the M5 delta snapshot.

#### P3.2c `resume` writes nothing at all
The owner, 2026-12-08: after P3.2b, `resume` still wrote five things (P3.2b's Delivered block lists them). Each moves
to the moment it is about; `resume` then only reads, whatever its form (`resume`, `--role`, `--brief`, `--section`).
- **The checkout's fetch and move** (CL53 `checkout_fresh_once`): `kit.py start` (once a session, before the setup)
  and SessionStart's `fresh`, which already makes it on hooked platforms. `resume` looks at the origin ref this clone
  has (`checkout_look`: no fetch, no move, no mark), and when this session has not fetched yet its first line says so
  and names `kit.py start`.
- **The board's git copy fetch** (CL16 `fetch_board_copy`): `start` and SessionStart's `fresh` (`start_fetch_board`,
  now when this clone has no local board, else at most every 5 minutes). `resume` reads the copy that is here; its
  source line already says how old it is, and with no board here it names `kit.py start`. `train` keeps its fetch.
- **The facts' board writes** (BT1 `follow_facts`): written where the facts are made and already written: `kit.py
  facts` (run at each trunk push), the queue, launch, land. `resume` applies them to what it shows (`write=False`) and
  says "the board is behind the facts" with the command; a shallow clone is said, not deepened (`deepen=False`: the
  unshallow fetch is `facts`'s).
- **The first-resume record** (CL87 `record_first_resume`): `start`, measuring what a part reads first now (the brief).
- **M5's delta snapshot**: `start`. `resume` cannot keep a "last one" without writing, so it is whole every time
  (`--full` accepted, no effect); `start` prints, after the brief, what changed since this role's last start in this
  clone (`start_delta`; keyed apart for a named `--db`). Whole-resume sections are left out of it: they take 12.7 s on
  this 336-post board, past the first-prompt hook's 12 s. The repeated short read is `resume --brief`.
- Counts (rule 3): no hook row, done check or status function added. Ledger (rule 9): no entry points at these writes.
- **Tests:** `tests/test_start_and_readonly_resume.py::ReadOnly` runs the real `.kit/kit.py` in a throwaway project
  whose origin moved and whose board has a step a dead session left: every resume form, both roles, leaves git's refs,
  HEAD, worktree and shallow file, the board database, the board server (every write recorded) and run_dir unchanged.

- **Delivered (2026-12-08, Claude Code, `web`):**
  - `checkout_look` (`kitpy_checkout.py`) replaces `checkout_fresh_once` in `resume`; `start` calls
    `checkout_fresh_once` (unchanged) then `start_fetch_board` (`kitpy_compact.py`), and `fresh` calls
    `start_fetch_board` after its checkout lines (flushed first). `resume` no longer calls `fetch_board_copy`; `train`
    does, as before.
  - `follow_facts(..., deepen=True)` and `facts_lines(..., written=True)` (`kitpy_board_facts.py`): `resume_role` passes
    `write=False, deepen=False, written=False`; `facts`, `queue`, `launch` unchanged.
  - `start` records `first_resume` from the brief and prints `start_delta` (`kitpy_resume_delta.py`) after it;
    `resume` calls neither, nor `resume_delta` (the function and its 10 unit tests stay; no command calls it now).
  - Texts that promised a resume delta now say `--brief` and `start`: `resume --full` help, the orchestrator's
    "Before you answer the owner" line, the command index row.
  - Tests: `ReadOnly` (2 cases) in `tests/test_start_and_readonly_resume.py`; every one of the five, put back in
    `resume`, fails `test_every_resume_form_writes_nothing` (checked one by one: the checkout fetch mark, the board fetch
    stamp, the delta snapshot, the facts' PATCH to the board server, the `first_resume` PATCH). Rewritten:
    `test_resume_delta::EndToEnd` (resume whole twice; the delta is `start_delta`'s), `test_cl39_web_multi` (its
    "what changed since" passed on the resume's own help text: now asserts the resume is whole), `test_cl16_board_in_git`
    I2 (both clones run `fresh`, SessionStart's fetch, before reading). Scoped, each file alone, pass: start (12),
    resume_delta, cl39, m15, cl87_real_thing, platform_matrix, resume_brief, kit_pieces, kit_copies, boundaries,
    stage_gate, cl77, launch, resume_one_prompt, lr1, part_starts_on_its_work, bt1, bt2, state_truth, landing,
    landing_features, done_checks, cl16, cl32_roles, cl49, cl55.
  - Ledger 33 entries, 0 errors. Counts unchanged: done checks 11, status functions 14, hook rows 16 (`kit.py` 190
    lines). Limits audit 27 refusals before and after.
  - Red before and after: `test_checkout_fresh` 7 of 10 (also on 036fa0d23), ms1 I8.
  - **Order pollution (noted, not fixed: in files this PR does not touch):** `test_landing_features` loads a second
    copy of `scripts/kit.py` (`load_kit`), and that copy's import calls `kitcore.landing.register_hooks(kit_main=...,
    kit_globals=...)`, overwriting the one process-wide `_HOOKS`. Later files whose `kit` is the first copy then reach
    the second copy's globals (its ROOT and board): `cl32_roles` (4) and `done_checks` (F24, F40) fail with "no post …
    on the board". Fix: `load_kit` restores the hooks (or `_HOOKS` is keyed by module) in the P3.4b piece that owns it.
  - Not moved (outside the five, still possible in `resume`): `artifact_ingest` of saved reads when an Artifact board
    is stale (CL91), and `board_up` when `artifact_steps` is on.

#### P3.3 `carte.py`; the map retired
- `kit.py carte` prints one line per module (docstring line 1 + public names) generated from `kitcore/`, `kit/board/`
  and `kit/hooks/`. It replaces `kit.py map` for the kit itself. It has no line cap.
- **The scanners are kept**, because they serve consumer projects: `scan_external` (TS/Next.js/Zod for Harmonize),
  `write_workflow_md`, `build` and the M9 workflow scanner move from `scripts/kit_map.py` to `kit/kitcore/map_scan.py`.
  `carte` uses them for non-Python projects. `scripts/step0_scan.py` (`_load_kit_map`, `:649-774`) imports `map_scan`
  in the same PR, so step 0 keeps working. The test `test_step0_scan_imports` runs step 0 on a fixture TS repo.
- **Delete:** the rest of `scripts/kit_map.py`, `scripts/map_modules.py` (its index logic goes into `carte`),
  `scripts/map_ab*.py/json`, `.board/map/modules/*.json`,
  `check_map`, `check_reach`, `reach_map`, and the tests `test_map*`, `test_map_ab`, `test_workflow_map`,
  `test_qu1_queue_map` (map parts), `test_sw2_reach`.
- **Delivered (2026-12-07, Antigravity):**
  - Added `kit/kitcore/blueprint.py` (permanent filename per Glossary Rollout rule; 160 lines) and `kit.py carte [--root DIR] [--external]` generating one line per module (docstring line 1 + public names, no line cap) over `kit/kitcore/`, `kit/board/`, `kit/hooks/` and delegating to `kitcore.map_scan` for non-Python consumer repos.
  - Moved consumer scanners (`scan_external`, `check_external`, `render_workflow_md`, `write_workflow_md`, `build`, TS/Next.js/Zod & M9 workflow readers) out of `scripts/kit_map.py` into `kit/kitcore/map_scan.py` (838 lines) + `_map_code.py` (704), `_map_workflow.py` (881), `_map_render.py` (367) — every `kitcore/*.py` module stays ≤ 900 lines and uses `common.git()` (Rule B1).
  - Wired `scripts/step0_scan.py` (`_load_map_scan`) to import `kitcore.map_scan`, added `tests/test_step0_scan_imports.py` (TS/Next.js/Zod fixture + `kit.py carte`), updated `kit/templates/part.md` and `install.py`, shrunk `test_boundaries.py` B1 allowlist, re-pointed ledger `O86`, and deleted `scripts/kit_map.py`, `scripts/map_modules.py`, `scripts/map_ab*`, `.board/map/modules/*.json`, `check_map`/`check_reach`/`reach_map` from `scripts/kit.py` (-620 lines, `done_checks` -2), and the retired map test suites.
  - Verified locally: `test_step0_scan_imports` (2/2), `test_step0_architecture` (2/2), `test_templates_render` (6/6), `test_rules_kept` (1/1), `test_boundaries` (8/8), `test_platform_matrix` (14/14), `test_qu1_queue_map` (14/14), `test_cl89_redo` (11/11), `test_nl1_no_loops` (16/16), and `kit.py ledger check` (33 entries, 0 errors) all pass.

- **Verified (2026-12-08, Claude Code, `web`):** `kit.py carte` prints 29 lines (kitcore 11, board 9, hooks 9);
  `kit.py map` is gone; `ledger check` 33 entries, 0 errors; `done_checks` 18 → 16, every count went down. 68 of the
  74 moved functions are byte-identical. Fixed in the verify commit:
  - `tests/test_cn1_canary.py` still imported the deleted `map_ab`: its two `map_ab` classes (`TestI3MapAB`,
    `TestI7RealKey`) are deleted with it; the canary itself (`scripts/canary.py`) stays. 19/19 pass.
  - `CONFIRM_DAYS` lost its `signal:` comment in the move, and `tests/ms1_timeouts_baseline.json` still named
    `kit_map.py` (6) and `map_modules.py` (1): the comment is back and the one moved git timeout is counted under
    `kit/kitcore/_map_code.py`. That removes P3.3's 2 new `limits_audit` refusals.
  - **Open, for the owner (behaviour the plan did not list):**
    1. ~~`run_other_readers` no longer runs the M4 readers (Power BI, documents, folder) and `_text_of` no longer reads
       `.docx`.~~ Restored (owner, 2026-12-08): the readers are back verbatim in `kitcore/_map_readers.py`,
       `run_other_readers` and `_text_of` are the originals again, and `tests/test_map_readers.py` is back on
       `map_scan.build` (13/13; 13 fail without the fix). Its 3 cases on the retired `kit_map.check` stay deleted.
    2. ~~`load_added` exists twice (`map_scan`, `_map_code`).~~ One copy now, in `_map_code` (2026-12-08,
       `tests/test_map_added_one_copy.py`). It still reads `.board/map-added.json`: this repo has no such file since
       MAP6, but a consumer project's hand-added external entries (M3/M9) still load from it, so the reader stays
       until the owner retires hand-added entries or names their new home.
    3. ~~The generated cards still named `kit.py map` and `kit.py map --check-external`.~~ Fixed (owner, 2026-12-08):
       they name step 0, which writes them (`.kit/step0_scan.py --write-workflow`) and reruns their checks
       (`--check-external`).
  - **Red before P3.3, not by it:** `test_ms1_measured_limits` I8 refuses 24 limits that Phase 1–2 moved without a
    `measured:`/`signal:` source or without moving their baseline row (`kitcore/common.py`, `state.py`, `hooks/*`).

#### P3.3b Install draws the first carte and its health line (`m2`; owner, 2026-12-08)
- Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). Post `m2-install-draws-the-first-map` was mapped to P3.3 and P5.1; neither built it: `install.py` never calls
  `carte`, and the post still reads "held".
- Install ends by drawing the first carte and printing one health line (what was read, what could not be). The post's
  own "Done when" list is the acceptance list. **Tests:** a fresh install in a temp project has a carte and a health
  line; each fails without the change.
- **Delivered (2026-12-08, Claude Code):** done by Claude Code, not Antigravity (its owner in the table): the owner
  asked to finish Phase 3 (2026-12-08); Antigravity still verifies it.
  - `kitcore/blueprint.py`: `health` (modules read by kind, files no reader covers by language, modules that do not
    parse, carte entries and those with a problem), `health_line`, `save` (writes `.kit/run/carte.json`, run state, not
    committed, and returns what changed since the last one) and `saved_line` (what resume and the welcome read: they
    draw nothing). A module that does not parse is now marked `unparsed` in the index rows.
  - `install.py`: after its files are written, and never on `--dry-run`, draws the carte and prints two lines: `carte:
    drawn (N modules, ...)` the first time, then `carte: since the last install: 1 added (...), 1 removed (...)` or
    `carte: no module changed since the last install`; and the health line. A failure is said, never fatal.
  - The welcome (section 4) and the orchestrator's `resume` (after the hook limits) print the saved health line.
  - On the kit itself: `carte: 60 modules read (py 60); not read: 1 shell (no reader)`.
  - Tests: `tests/test_p33b_carte_install.py` (5; 4 failed without the change, the dry-run guard passes either way):
    the health line; the line before any carte; a fresh install draws the carte and `--update` names what changed
    (then "no module changed"); a dry run draws nothing; the welcome and the orchestrator's resume say it. Scoped,
    each alone, pass: p33b, kit_copies_current, kit_pieces, boundaries, step0_scan_imports, welcome, cl32_roles,
    resume_brief, start_and_readonly_resume, install_permissions, install_present_runtimes, install_update,
    install_worktree_cmd. Red before and after: `test_new_install` 5 (`_write_step_prompt`, `_changed_files`: kit
    attributes gone since P3.4; none is about the carte).
  - Post `m2-install-draws-the-first-map` still reads "held"; its status follows P3.1f (line A).

#### P3.3c Parts keep the carte true again: external entries, their checks and confirmations (owner, 2026-12-08)
- **What was lost (found 2026-12-08, missed by the first flattening audit):** before P3.3, M3/M9 let a part add what the
  scanner cannot see (a service, a dashboard, data, a deploy) with `add_external_thing`: each entry needs a check
  (`contains`+file, `exists`, `run`, or a browser `probe`), no secret, and a link joining it to the rest (MAP5);
  `confirm_probe` recorded a browser part's confirmation date, and an entry unconfirmed for `CONFIRM_DAYS` (14) was
  flagged. MAP6 folded `map-added.json` into 14 domain modules (`.board/map/modules/*.json`) that parts updated and
  `done` checked (`check_map`, `check_reach`). P3.3 (`681f55d00`) deleted the modules, both commands and both checks;
  `carte` is generated from docstrings only. Left: a reader of the pre-MAP6 `.board/map-added.json` nothing writes,
  and a `CONFIRM_DAYS` comment naming checks that no longer run.
- **Home: `workflow.md`** (P5.1b's single page of sources; `write_workflow_md` already keeps custom sections whole).
  Its section `## Added sources (kit.py carte add)` holds one JSON block of things and links, each with its check and
  `confirmed` date.
- **`kit.py carte add`** (`--id --kind --name --check '<json>' [--link '<json>']`) and **`kit.py carte confirm <id>
  [--date] [--probe]`** restore the two commands on that home, with their rules: a check required, no secret, a thing
  joined by a link (the MAP5 rule, `unlinked`).
- **`done` (rule 3: no new check; inside check 6, which already reads the step's diff):** a step whose diff touches an
  entry's anchors (its check's file, its `file:` links) and not `workflow.md` is refused with the one command that
  confirms or updates it. Entries unconfirmed past `CONFIRM_DAYS` are listed as notes, never a refusal (as before).
- **What MAP6's modules held that `carte` cannot generate** is read and given a home, or recorded as not needed, with
  the reason (their traps and known-false claims, their ask → read entries, their pipes).
- **Migration:** a `.board/map-added.json`, where one exists, is folded once into `workflow.md`; then the old reader
  goes, in a commit of its own. This closes the owner's question about hand-added entries.
- **Tests:** add refuses an entry with no check, a secret, or no link; confirm records a date; an old date is listed;
  `done`'s diff check refuses an anchored file changed without `workflow.md`; the migration moves every entry; each
  fails without its change.
- **Delivered (2026-12-08, Claude Code, web; `0354a92f2`, `b17bbfb91`, `8c795a670`, `0f47bb759`):**
  - `kitcore/carte_entries.py`: the section `## Added sources (kit.py carte add)` in `<memory_dir>/workflow.md`, one
    JSON block; `add` (a check, no secret, MAP5's `unlinked`: no link, or a `file:` end that is not there, is
    refused and nothing is written), `confirm`, `unconfirmed`, `sources_in_diff`. `kit.py carte add|confirm` call it
    (refusals exit 1). The map's build, `check_external` and `scan_external` read the entries from there;
    `write_workflow_md` keeps the section, `--force` included.
  - `done`: `secrets_in_diff(p, root, warn)` also returns, for each added entry whose anchors the step's diff touched
    while `workflow.md` did not change, a refusal naming `carte confirm <id>`. Notes (`warn`): a discovered
    browser-only source whose anchor file changed, and an added probe unconfirmed past 14 days. Discovered sources
    with a script check refuse nothing: the scan re-runs their checks. Done checks still 11. The `CONFIRM_DAYS`
    comment now names this check.
  - MAP6's modules: their 17 traps and 5 false claims are in `.board/carte-notes.md`, which `kit.py carte` prints.
    `tests/test_p33c_carte_notes.py` checks that every guard exists or says "none now". Four say it:
    `test_map6_modules` ×2, `test_intent_run`, and `test_dy1_growing_data::ResumeFits`, which P3.2 removed.
    Not carried over: their ask → read entries and pipes. The generated carte, `kit.py find` and the tests answer
    those, and a hand-kept copy goes stale.
  - Migration: nothing to move. No `map-added.json` exists here or in harmonize. Its last copy (deleted in
    `a7c5deda1`, 46 things) held internal rule anchors, which MAP6 had already turned into modules; its one external
    page is found by the scan (`service:claude-artifact`). The modules held no external things.
    `load_added`/`load_added_from`/`ADDED_REL` were removed in a commit of their own. `test_map_added_one_copy` now
    checks that they are gone.
  - Checks: `tests/test_p33c_carte_entries.py` (12) and `test_p33c_carte_notes.py` (2) both fail without their change.
    The scoped words (map, carte, step0, done_checks, boundaries, kit_copies, kit_pieces, glossary,
    cleanup_metrics) are green except reds that are the same on the previous commit's clean worktree:
    `test_qu1_queue_map` I6 ×2 and `test_cl51_computer_artifact` launch/adopt.
    Two `test_done_checks` stubs now take `warn`. The ledger has 33 entries and 0 errors. The limits audit has
    27 refusals before and after. `.kit/` is mirrored. Install had kept three copies on a stale record; they were
    identical to their sources and are now copied.

#### P3.2d LS1 and CL66, never merged (audit 2, #10, #11)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). LS1 (the takeover opens with the hand-over comment in full) and CL66 (two live orchestrators each keep their
  address; a takeover never erases the other's) were marked done or "built into P3.4"; their branches never merged.
  Port each from its branch (`origin/ls1` or its wip, `origin/cl66`) onto today's modules, tests first; the posts'
  statuses follow P3.1f.
- **Delivered (2026-12-08, Claude Code, `web`):**
  - LS1 (`origin/ls1`) in `kitcore/sessions.py`: `board_orchestrator(o)` (a claim newer than the last start or
    hand-over holds the board over a stale `session_id`), `latest_handover(comments)` (the newest "Hand-over" under
    `_orchestrator` by an orchestrator, never the owner's or the clerk's), `takeover_lines` (the hand-over in full,
    then `kit.py claim _orchestrator` and `kit.py address`). `resume --role orchestrator` prints it first, before
    CL62's block, except for a subordinate under an active local lease. `step_owner` and `guide.situation` read the
    holder; `claim _orchestrator` also writes `device` and `started_at` and says "the board is yours". LS1's I3 (the
    first own resume whole after `web_takeover.py` ran one) holds since P3.2c: `resume` writes no snapshot, so
    `resume_delta`'s `KIT_RESUME_NO_SNAPSHOT` was not ported (that function has no caller).
  - CL66 (`origin/cl66`): `post_gate.address_key/legacy_key/orchestrator_addresses/address_fields/
    orchestrator_targets` (one `addr_<runtime>[_<device>]` field per orchestrator); `kit.py address [--release]`
    (`sessions.address`, parser, `COMMANDS`); `board_cli` routes words for "the orchestrator" to the post's owner,
    else every live address (`target_session_ids`); `usage.orchestrator_sessions` and the hooks'
    `_named_orchestrator` count every live address; `situation` says `same` for a session under any address. The
    templates (orchestrator: web, CLI, agy; clerk) use `kit.py address` and `target_session_ids`; `test_install.py`
    reads them. `.kit/` refreshed (`install.py . --update`).
  - Tests: new `tests/test_p32d_ls1_cl66.py` (18 cases from both branches' tests, on today's modules); all 18 fail
    without the change.
  - Open: the two posts' statuses follow P3.1f once this branch is on `main` (`kit.py facts` there): until then
    `ls1` stays "stalled" and `cl66` "held: not built into", since their functions are not on the trunk yet.

#### P3.3d `carte flow`: find the leak, with memory's joints, in every project (owner, 2026-12-08)
- **What was lost (audit 2, #18):** `kit.py map flow <point>` (MAP1, "pour water") started at a thing, followed its
  links (`_bfs`, `_path_to`, depth 2), ran each link's check live and named the first failing one as the leak; `--to`
  showed the path between two things. MAP2's `--memory` put what memory knows on the same walk: joints that leaked
  before and are held by a patch (ledger entries, the commits and functions of the step that patched them), decisions
  and rules on the way, themes that keep leaking, redo-log entries. All of it was in `scripts/kit_map.py`
  (`flow`, `build_memory`, `memory_for`, `render_flow`, `:3755-4324` at `681f55d00^`), which P3.3 deleted whole.
- **Why there is no reason to keep it retired:** P3.3 listed it under "Delete" without weighing it. "carte replaces
  `kit.py map` for the kit itself" is about the index, not the walk, and the kit is what every project installs, so a
  walk dropped from the kit is dropped everywhere. Since P3.3c, carte's entries and links carry checks again: the walk
  has its material.
- **Do:** `kit.py carte flow <point> [--to <thing>] [--depth N] [--memory] [--no-run]` in `kitcore/carte_flow.py`
  (≤ 900 lines), ported from the deleted functions onto carte: the things are carte's modules plus `carte_entries`'
  things, the links are `carte_entries`' links and the scanner's (`map_scan`) for non-Python projects. A point that
  names nothing prints the nearest names (`nearest`). Each check runs as `done` check 6 runs it; a browser `probe` is
  not run, it is shown with its last confirmation date. `--memory` reads the ledger through `kit/ledger.py`
  (`MEMORY_DIRS`: `.board/memory`, `.story`), not a second parser. The part template's "when something breaks" line
  names `carte flow`.
- **Tests first** (each fails without the change): a fixture project whose second link's check fails, named as the
  leak; `--to` gives the path; `--memory` shows a ledger joint on a passed file; a TS fixture walks the scanner's
  links; the kit's own carte walks from `done` without error.
- **Not restored:** the old `.board/map/` files and `map-added.json`; the walk reads carte only.
- **Delivered (2026-12-08, Claude Code):**
  - `kit/kitcore/carte_flow.py` (423 lines): `graph` (the scanner's things and links, built into a temporary folder,
    plus `carte_entries`' things as is-there links and their links), `resolve_start`, `nearest`, `_bfs`, `_path_to`,
    `flow`, and MAP2's memory (`build_memory`, `memory_for`, `render_memory`) reading the ledger through
    `kit/ledger.py`'s `parse_ledger`, with the board's steps as BUILT joints when a board is here. Checks run through
    `map_scan._run_single_check`, as `done` check 6 runs them; a `probe` shows its last confirmation, never runs.
  - `kit.py carte flow <point> [--to] [--depth] [--memory] [--no-run] [--json]` (`cli.py`, `memory._carte_flow_cmd`):
    exit 1 on a leak, 2 on a point the carte lacks. The part template's step 1a names it; the command index lists it.
  - The scanner (`map_scan.build`): `from pkg import mod` now links to `pkg/mod.py`, not only `pkg/__init__.py`, so
    the kit's own walk reaches its modules (from `review.py`, depth 1: 10 links, was 1).
  - Not ported: the old memory cache file (`.board/map/memory.json`): the walk takes about 4 s on the kit.
  - Tests: `tests/test_p33d_carte_flow.py` (11; all failed before `carte_flow.py` existed; the package-import case
    failed with the old scanner): the second link's failing check is the leak; no leak when all hold; the scanner's
    links; `--to`; a probe not run; nearest names; a ledger joint with `--memory`; a TS project; the kit walks from
    `_done.py`; the command's exit code. Scoped, each alone, pass: p33d, kit_copies_current, kit_pieces, boundaries,
    step0_scan_imports, p33c_carte_entries, p33c_carte_notes, templates_render, ledger_kit_cmds.

#### P3.4 The rest of `kit.py` (baton)
- Move the orphan ranges:
  - `sessions.py`: whoami, claims, liveness, launcher.
  - `doctor.py`.
  - `welcome.py`.
  - `memory.py`: ledger glue until P4.1.
  - `board_store`: `ask`, `search_all`.
  - `cli.py`: argparse and dispatch (`main()`, lines 14540-15634 of `scripts/kit.py` at `bbd66e9c3`; the `16966-18034`
    this line first gave were stale).
- `scripts/kit.py` becomes the bootstrap plus `from kitcore.cli import main`, ≤ 200 lines.
- Remove the git-wrapper aliases from P1.1. Convert the remaining `rule()` calls to `has()`/`caps()`.
- **Accept:** `wc -l scripts/kit.py` ≤ 200; every `kitcore/*.py` ≤ 900 lines (aim for 600; a bigger one is split in
  this PR, with a note).
- **Owner decision (2026-12-08): option A now, option B later, piece by piece.** 66 test files patch 168 names of
  `kit` while they run; code moved to a real module stops seeing those patches. A: the code moves into pieces that
  `kit.py` runs in its own namespace, byte for byte; B (real modules, every patch re-pointed) is P3.4b.
- **Delivered, move (Claude Code, web):** `scripts/kit.py` 15,638 → 189 lines: the bootstrap (lines 1-136, unchanged),
  `PIECES`, `piece_paths()`, `source_text()` and the loader, then the `__main__` guard. The rest is in 22 pieces
  `kit/kitcore/kitpy_<topic>.py`, cut at top-level statements in file order (comments above a statement go with it),
  each run by `exec(compile(text, piece_path, "exec"), globals())` in `PIECES` order; a piece's docstring is put back
  to kit.py's after the loop. Tracebacks name the piece's file and line.
  - **Byte identity:** kit.py's head + every piece without its docstring + kit.py's tail rebuild the old file byte for
    byte; each of the 614 functions and classes has the same source text (2 new: `piece_paths`, `source_text`).
  - **Pieces are kit.py, not kitcore modules:** `test_boundaries._rel` names them `scripts/kit.py` (its allowances,
    none of the kitcore-only rules); the timeout baseline's `scripts/kit.py: 68` is now one entry per piece (62 in all,
    the count the audit finds); limits audit 27 refusals before and after.
  - **Tests that read kit.py's text** read `kit.source_text()` (or kit.py plus `kitpy_*.py`): access, claims_notify,
    em1, glossary_p37, templates_render, ls2, sw1 (2), new_install, train_review_recorded, cl51.
  - **Mapping (the owner may move any piece; the line ranges are `scripts/kit.py` at `bbd66e9c3`):**

    | Piece | Old lines | Lines | Holds |
    |---|---|---|---|
    | `kitpy_config_sync.py` | 137-923 | 789 | configuration, the sync (board -> git), diff, queries, the warm handoff (receive / publish) |
    | `kitpy_board_git.py` | 924-1737 | 816 | CL16: the board travels in git; platform rules; the Artifact mode |
    | `kitpy_artifact.py` | 1738-2603 | 868 | CL91: the Artifact without the sync layer; init / commit; CL38: attaching another repo |
    | `kitpy_sessions.py` | 2604-3254 | 653 | branches swept; whoami, owners, claims; promises, loops, the handover marks |
    | `kitpy_doctor.py` | 3255-3766 | 514 | doctor; the queue cards; awaits points and the memory checker |
    | `kitpy_compact.py` | 3767-4606 | 842 | CL33: open work goes to the board before it leaves memory (compact) |
    | `kitpy_posts.py` | 4607-5316 | 712 | the post format and reviews |
    | `kitpy_redo.py` | 5317-6062 | 748 | CL89: the redo log |
    | `kitpy_form.py` | 6063-6536 | 476 | the form a step's result fills; CL76 intent first; CL80 a case counts when its test runs |
    | `kitpy_goal_audit.py` | 6537-7359 | 825 | G1: his goal tested on real data; land holds a pending real run; the Stage 1 audit |
    | `kitpy_steps.py` | 7360-8095 | 738 | steps: the train is the task list |
    | `kitpy_queue.py` | 8096-8880 | 787 | R6: the queue, re-ranked at each new step; holds, reviews, handover waits |
    | `kitpy_step_new.py` | 8881-9183 | 305 | step new; CL85: a suite red on main |
    | `kitpy_checkout.py` | 9184-9655 | 474 | CL53: a session starts on the newest code; worktrees, attached repos, launch in a clone |
    | `kitpy_launch.py` | 9656-10349 | 696 | launch (CL13): runners, holders, continue, relaunch; review modes |
    | `kitpy_board_facts.py` | 10350-11237 | 890 | BT2: only the step's own work lands it; the board follows the facts; step states |
    | `kitpy_index.py` | 11238-11855 | 620 | the circle check; the command index; attached boards; DY1 |
    | `kitpy_resume_delta.py` | 11856-12441 | 588 | M5: a resume prints only what changed; CL32: resume per role, the lessons |
    | `kitpy_memory.py` | 12442-13172 | 733 | M8: replacing and forgetting in memory |
    | `kitpy_guide.py` | 13173-13686 | 516 | one prompt: the guide, sub-tasks, checkpoints |
    | `kitpy_resume.py` | 13687-14539 | 855 | sessions' branches and saves; first-resume alarms; resume and the train context; search_all |
    | `kitpy_cli.py` | 14540-15634 | 1097 | the command line: argparse and dispatch (main) |

  - **`main()` split (change commit):** its argparse (264 lines, every command and argument) is `_kit_parser()` in a
    23rd piece, `kitpy_cli_parser.py` (269 lines), loaded before `kitpy_cli.py`; `main()` keeps the argv hand-offs
    (`batch`, `usage`), `ap = _kit_parser()`, the parse and the dispatch (`kitpy_cli.py`, 834 lines). The parser's
    lines are unchanged; `--help` of kit.py and of all 70 commands is the same text before and after, and
    `parser_commands_src` reads the same commands. The dispatch stays one function: its branches share `a`, `m` and
    locals set on the way, so cutting it by command group is P3.4b's (with `cli.py`).
  - **`tests/test_kit_pieces.py`:** every file is in `PIECES` once; kit.py ≤ 200 and each piece ≤ 900 lines; no name
    defined twice; a patch of `kit._load_board_docs` reaches `board_docs` in another piece (fails when a piece gets a
    namespace of its own); the move commit rebuilds `bbd66e9c3`'s kit.py byte for byte (skipped in a shallow clone).
  - **Accept:** `wc -l scripts/kit.py` = 190; the largest piece is 890 lines (`kitpy_board_facts.py`); 16 of the 23
    are over the 600 aimed for (cut at section borders, not re-sorted: a piece's top level runs in file order).
  - **Left open (not done here, each a change PR of its own):**
    1. P1.1's git wrappers are not one-line aliases: `git(m, *args)` (`kitpy_artifact.py`), `_git_run(*args, cwd=,
       timeout=)` (`kitpy_checkout.py`) and `_git(root, *args, text=False)` (`kitpy_posts.py`) differ in argument
       order and defaults, with 243 call sites in the pieces and 4 test files patching them. Folding them into
       `common.git()` rewrites every call: P3.4b, piece by piece.
    2. `_rule()` (= `platform.rule`) has 45 calls on 17 rows of `PLATFORM_RULES`; 5 rows give a value, not a yes/no
       (`launcher`, `part_template`, `consultant_template`, `reply_format`, `welcome_runtime`), and a row is read for
       the detected platform where `has()` reads `caps(probe_local_board=False)`. Each call needs its row checked
       against `has()`/`caps()` with a test: also P3.4b, with the piece that holds it.
  - **Not done in the move:** `board_store`'s `ask`/`search_all` and the plan's `sessions.py`/`doctor.py`/`memory.py`
    as real modules are option B (P3.4b); `kitcore/welcome.py` already exists and keeps its own code.

#### P3.4b The pieces of `kit.py` become real modules (option B)
- One piece at a time (owner, 2026-12-08): rewrite the tests that patch its names to patch the module that owns them,
  then turn `kitcore/kitpy_<topic>.py` into a module that imports what it uses (`common`, `platform`, `state`,
  `board_store` downward, B7) and drop it from `kit.PIECES`; `kit.py` keeps a forwarder only while a caller needs it.
- Order: the pieces with the fewest patched names first; the plan's homes (`sessions.py`, `doctor.py`, `memory.py`,
  `board_store`'s `ask`/`search_all`, `cli.py`) are where those pieces land.
- **Accept, per piece:** its names are patched nowhere through `kit`; B1-B4 apply to it as to any kitcore module;
  the piece is gone from `PIECES`.
- **Delivered so far (2026-12-08, Claude Code, web):**
  - **`616d6993b` fix (the order leak P3.2c found):** `tests/conftest.py` snapshots kitcore's process-wide hooks
    (`landing`, `review`, `board_store` `_HOOKS`; `common`'s root/config getters; `review`'s config getter;
    `platform`'s ancestor getter) when a test file starts and restores them when it ends. A file that loads its own
    copy of `kit.py` (`landing_features`, `cl49`, `cl55`; 62 files load one) no longer hands later files its ROOT and
    board. Each order (that file, then `cl32_roles`, then `done_checks`, one pytest process): 7-8 failed, now green.
    unittest runs one file per process and was never affected.
  - **`9d77ad8bb` change, P1.1's git wrappers:** `git(m, …)`, `_git_run(…, cwd=, timeout=)` and `_git(root, …,
    text=False)` are gone; their 242 calls call `_common.git()` directly, rewritten by an AST script that keeps each
    meaning: `cwd=m`; `cwd=ROOT` or `cwd=<x> or ROOT` (the old `cwd or ROOT`, so a call never reads another copy's
    root); `cwd=root, text=False` unless `text=` was given. `_done.py`'s `K("_git_run")` folds the same way; tests
    that called or patched `kit._git_run` use `kit._common.git` (bt2, resume_one_prompt, sw1).
  - **`da600e25b` change, `rule()`:** the 29 calls on the 7 rows computed from the capability profile ask it directly:
    `artifact_steps`/`stale_gate` → `has("board_io", "artifact_mcp")`, `leader_role`/`cards` → `caps(...)["leader"]`
    / `["cards_builder"]`, `checkout_refetch` → `not has("host", "cloud_vm")`, `device_cap_gate` and
    `real_project_run` → `platform.device_cap_gate()` / `real_project_mode()` (new, from `caps`). New
    `tests/test_rule_caps.py`: each direct question equals its row on all 6 platforms, and no piece reads those rows
    through `_rule()`. **Kept:** 16 calls on 10 name-keyed value rows (`launcher`, `reply_format`, `alive_check`,
    `task_list`, `memory_routing`, `part_template`, `orchestrator_guide`, `consultant_template`, `welcome_runtime`,
    `owner_surface`; the plan counted 5): no capability gives them, so asking `has()`/`caps()` needs new capability
    axes first (a decision, not a fold).
  - **`a168ee86f` change, piece 1 of 23:** `kitpy_cli_parser.py` → `kitcore/cli.py`, `kit_parser(roles,
    integrated_states, welcome_runtimes)` (main() hands in the three lists; argparse only). `kit.FROM_PIECES =
    {"cli_parser": "cli"}` keeps it in `kit.source_text()`; `new_install` and `train_review_recorded` read that
    instead of globbing `kitpy_*.py`. `--help` of kit.py and its 80 commands is the same except `cards --plan`'s
    phrase ("Artifact board calls": B4 keeps the board-I/O token in `board_store`). `test_kit_pieces` checks each
    piece made a module (out of `PIECES`, file gone, imports alone, none of its names patched through `kit`).
  - Ledger 33 entries, 0 errors; counts 11 / 14 / 16 unchanged; limits audit 27 refusals before and after. Red before
    and after (clean worktree): `lf1` (1), `sw1` I6 (2), `cl28` (1), `cl62` (1), `cl37` (1), `checkout_fresh` (7),
    `cu1` (2), `gt2` (2), ms1 I8.
  - **What the next pieces need (not started):** every remaining piece uses 8-189 names of other pieces, most of them
    patched through `kit` in tests (`kit.ROOT = …`, `patch.object(kit, "_all_posts")`). A piece made a module must
    still see those patches: it reads such names at call time from kit.py's namespace (`landing.K(name)`, as
    `_done.py` does) until the piece that owns them is a module too, and kit.py imports the names it hands on to the
    remaining pieces. Next by the census (patched names / names used from other pieces): `doctor` (1 / 16), `queue`
    (5 / 16), `goal_audit` (2 / 33), `checkout` (9 / 23). `cli` (main's dispatch, 189 names) goes last.
  - ~~**Found, not fixed (P3.4's):** `kit/ledger.py`'s sweep reads the kit's commands from `scripts/kit.py` alone~~
    Fixed in `654e2b9b8`: `ref_index` reads the pieces and `cli.py` (74 commands found; `test_ledger_kit_cmds`), D6 and
    R18 point at the pieces, and `cu1` reads `kit.source_text()`.
- **Delivered, second run (2026-12-08, Claude Code, web): pieces 2-5, 5 of 23 now real modules.**
  - **`ded1f3d85` fix, readers of `scripts/kit.py` (P3.4's fallout):** two tests read its text (`ts1` I4 and `cl36`;
    each now reads `kit.source_text()` and fails when what it guards is removed); eight tests copied `kit.py` into a
    temp `.kit/` without `kitcore`, so it could not start (`ls2`, `fields`, `m16`, `cl37`, `breaks_cheap`, `rf1`: the
    6 `rf1` cases red since before P3.1a were this). `kit/claude/update_board.py` installed `kit.py` without
    `kitcore` (new `test_update_board_kitcore`). `kit_manifest.py` and `usage.py` read the kit's version from the
    last commit of `.kit/kit.py` alone; they log `.kit/kitcore` too.
  - **The method, per piece** (tools in `docs/cleanup/p34b/`: `census.py` the counts below, `convert.py` the module,
    `retest.py` the tests, `mirror.sh` `.kit/`):
    - the module imports the standard library and the kitcore modules it uses, and reads every name of kit.py and of
      the remaining pieces through `landing.K("name")`, so a test's patch of `kit.<name>` is still seen;
    - callers in the pieces read `_<module>.<name>` (kit.py imports the module under that alias), so a test patches
      `kit._<module>.<name>` and the callers see it; tests are rewritten on tokens (code, never strings), then by hand
      for `patch.multiple(kit, …)` and `kit().name` (`test_kit_pieces` fails on the first);
    - a kitcore module owns its boundaries: B1 (`common.git()`), B2 (env through `platform`), B3 (status through
      `state.parse_status`), B4 (the board's collection through `board_store.repo_collection()`); and a
      `K("name")` in kitcore that went with a piece fails `test_kit_pieces` (`_done.py` now imports `goal_audit`);
    - `tests/conftest.py` undoes each file's patches of a former piece's module at the file's end (a module is one
      for the whole process, where each file used to patch its own copy of `kit`).
  - **`ecd8b0610`, piece 2: `kitpy_doctor.py` → `kitcore/doctor.py`** (16 names through K; callers compact, cli,
    goal_audit, memory, board_facts, launch, resume_delta; B3 once).
  - **`021b48e44`, piece 3: `kitpy_checkout.py` → `kitcore/checkout.py`** (22 names through K; launch alone calls 12
    of its names; B1 twice, B4 once; the `conftest` restore; the `patch.multiple` guard).
  - **`5c6b20866`, piece 4: `kitpy_queue.py` → `kitcore/queue_order.py`** (named so it is never the standard library's
    `queue`; 16 names through K; B3 five times, the text alone, so a status still ignores the column where it did).
  - **`9ee8718f5`, piece 5: `kitpy_goal_audit.py` → `kitcore/goal_audit.py`** (28 names through K; B1, B2 through the
    new `platform.env_cli()`, B3 twice; `_done.py`'s `real_run_pending`/`owner_anyway`).
  - Each piece: ledger 33 entries, 0 errors, its command index non-empty; done checks 11, status functions 14, hook
    rows 16; limits audit unchanged (17 `NO` rows, ms1 I8 red as before); every failing suite also fails, the same
    count, on the parent commit (`checkout_fresh` 7, `claims_notify` 2, `local_leader` 2, `qu1` 2, `ra1` 2, `gt2` 2,
    `sw1` 2, `cl28` 1, `cl62` 1, `cl44` 1, `train_and_task_train` 1, `ln1`, `sw3`).
  - **What remains, 18 pieces** (census: test patches through `kit` / names used from other pieces / lines):
    `form` 10/28/476, `step_new` 11/37/305, `launch` 11/65/696, `resume_delta` 11/32/626, `memory` 12/40/733,
    `redo` 15/33/748, `sessions` 17/34/653, `config_sync` 22/27/789, `compact` 22/36/850, `board_facts`
    23/47/897, `artifact` 24/39/864, `index` 29/49/620, `guide` 29/33/516, `board_git` 42/52/816, `posts`
    53/26/707, `steps` 85/40/759, `resume` 9/106/870, `cli` 0/189/874 (last). Suggested next: `form`, `step_new`,
    `resume_delta`, `memory`. The 16 name-keyed `_rule()` calls still wait on the owner (new capability axes).
  - **Found, not fixed:** `scripts/kit_mutations.py` reads `scripts/kit.py` alone (broken before; P4.2 deletes it).
- **Delivered, third run (2026-12-08, Claude Code, web): pieces 6-10, 10 of 23 now real modules.**
  - **`62084fa0f`, piece 6: `kitpy_form.py` → `kitcore/form.py`.** A default `root=ROOT` runs at import, before kit
    registers K: `convert.py` makes it `None`, resolved at the call (piece 5's `goal_tests(root=K("ROOT"))` loaded a
    second whole `.kit/kit.py` at import; fixed). New `rek.py`: an existing kitcore module's `K("x")` of a moved name
    becomes `_<module>.x` (`_done.py`, which `landing` imports, gets a call-time `_<module>()`). `ledger.py` read only
    `kitpy_*.py` and `cli.py` for kit's commands (74 → 73 at this piece): it reads every module in `FROM_PIECES`, and
    `test_ledger_kit_cmds` checks every command in `kit.source_text()` is found. `conftest` reads the modules from
    `FROM_PIECES`.
  - **`0c8bb3e1c`, piece 7: `kitpy_step_new.py` → `kitcore/step_new.py`.** B1, B3, and B4 through the new
    `board_store.WRITE_TOOL` (the tool named in printed instructions) and `repo_collection()`. `conftest` gives the
    hook registries back after each test too: a test that loads its own kit copy (`test_launch`'s `kit_in`) left K
    reading that copy in the file's later tests (lw1 under pytest).
  - **`4e0769bdf`, piece 8: `kitpy_resume_delta.py` → `kitcore/resume_delta.py`.** New `tests/kithome.py`
    (`home(kit, name)`, the module a name lives in) for tests that patch names held in a list or dict, which no token
    rewrite sees. cu1's R18 bar follows a dotted name.
  - **`6640cc512`, piece 9: `kitpy_memory.py` → `kitcore/memory.py`; `__file__` is kit.py's again.** In a piece,
    `__file__` was kit.py's; in a module it is `kitcore/<m>.py`. memory's ledger lookup found none (memory_checks red),
    resume_delta's test guard "a test run never reads the real repo's ledger" compared with `<repo>/kit/` (since piece
    8), doctor's `forks.py` lookup (since piece 2): all read `K("__file__")`. `test_kit_pieces` checks no former piece
    reads `__file__`; `convert.py` rewrites it.
  - **`0e73f6fe9` fix: `real_project_areas` reads `kit/kitcore/`'s diff** (since P3.4 a function named for an area
    there owed no real-project run). New `tests/test_real_project_areas.py`.
  - **`415fea8a4`, piece 10: `kitpy_launch.py` → `kitcore/launch.py`.** kit.py's own hook registration read
    `_step_needs_review`, now launch's (NameError at review's call): `convert.py` rewrites kit.py's own reads, and
    `test_kit_pieces` checks every name kit.py reads is in its namespace. `convert.py` edits as bytes (ast's columns
    are UTF-8 bytes) and stops on a `K()` at import.
  - Each piece: every touched test file plus the suites around it, run one file at a time on the change and on a
    clean worktree of the parent: nothing new red. Ledger 33 entries, 0 errors, 74 commands; done checks 11, status
    functions 14, hook rows 16; limits audit 27 refusals (the baseline's key follows each piece).
  - **What remains, 13 pieces** (census: test patches through `kit`): `resume` 9, `redo` 15, `sessions` 17,
    `config_sync` 22, `compact` 22, `board_facts` 23, `artifact` 24, `index` 29, `guide` 29, `board_git` 42,
    `posts` 53, `steps` 85, `cli` last. The per-piece routine: `convert.py`, `rek.py`, `retest.py`, then by hand
    what a string, a list, a dict or `patch.multiple` holds (`kithome.home`), the boundaries (B1 `common.git`, B3
    `state.parse_status(...).raw`, B4 `board_store`), the baseline key, `mirror.sh`. The 16 name-keyed `_rule()` calls
    still wait on the owner.
- **Delivered, fourth run (2026-12-08, Claude Code, web): pieces 11-18, 18 of 23 now real modules.**
  - **`ee2287179`, 11: `resume` → `kitcore/resume_cmd.py`** (`resume.py` is P3.2's brief). New
    `platform.remote_session_id()` (B2). `resume_delta`'s `K()` at import made lazy; `test_kit_pieces` checks no former
    piece calls `K()` at import.
  - **`b83de5ead`, 12: `redo`.** `REDO_KIND_FAULT` read a kit name at import: built at the call. B1 five times.
  - **`4b3a4a788`, 13: `sessions`.** B1, B2, B3.
  - **`4684729d9`, 14: `config_sync`.** `configure()` sets kit's globals, so it stays in kit.py, as does
    `board_store.register_hooks(test_guard=...)`. Found: the `cli` piece's `global NAMED_DB` meant `--db` was ignored
    (cl16) and `board_cli.py`'s `k.mirror_dir` made the git-copy fallback refuse writes; both fixed. New guards: no
    former piece sets a kit global; no piece left sets a moved global; every global a former piece reads exists.
    New `docs/cleanup/p34b/outside.py`: code outside `tests/` that reads a moved name through a loaded kit
    (`board_cli.py`, `scripts/test_kit.py`, a review script).
  - **`3b3075618`, 15: `compact`** (B1 six times; the archive in bytes). **`ae7815067`, 16: `board_facts`** (B3, B4;
    `conftest` restores the contents of a former piece's dict caches, `_agents` leaked between files).
    **`28aeee189`, 17: `artifact`** (B1, B4). **`7a6381378` fix:** three more tests copied kit.py without `kitcore`
    (`mirror_init` 4, `bw1_board_up` 4, `cl62` 1 red since P3.4: green).
  - **`05633ce70`, 18: `index`.** Fixes `9d77ad8bb`'s fold of `_read_mirror_board`'s own `git(*args)` as kit's
    `git(m, ...)`: an attached clone without a board database read as empty (new `test_read_mirror_board`).
    `resume_attached_boards`' cleanups put moved names back on `kit` (7 red); the patch guard now catches
    `addCleanup(setattr, kit, "<moved name>", ...)`.
  - Each piece: nothing newly red against the parent's clean worktree; ledger 33 entries, 0 errors; counts 11 / 14 /
    16; limits audit 27; kit.py 200 lines.
  - **What remains, 5 pieces:** `guide`, `board_git`, `posts`, `steps`, then `cli`. Red on both sides, not this
    work's: `checkout_fresh` 7 (expects `resume` to move the checkout, which P3.2c stopped), `claims_notify` 2,
    `local_leader` 2, `ra1` 2, `cl28` 1, `ln1` 1, `train_and_task_train` 1. The 16 name-keyed `_rule()` calls still
    wait on the owner.
- **Delivered, fifth run (2026-12-08, Claude Code, web): pieces 19-23, all 23 are real modules; `kit.py` is the
  loader and `main()` (187 lines).**
  - **`01c5c9dd1`, 19: `guide`.** B3: a piece row's status (a line of `subtasks`, not a post) is read through the new
    `state.row_status(row)` (named `piece_status` in this commit, widened at 21). `test_cl17`'s `kw.checkpoint`, a kit
    loaded under a name `retest.py` does not know, by hand.
  - **`f43ea9112`, 20: `board_git`.** B1: its four raw `git` calls (the git copy's archive and log, the lease's
    hash-object and read-tree/update-index) through `common.git()`, no timeout added (`timeout=None`), bytes kept;
    `fcntl` optional as kit.py had it; B4 comments reworded. `_platform_mod` is an import `rek.py` does not see: six
    modules import `kitcore.platform` themselves. Found: `test_platform_matrix`'s lint of unrowed platform checks
    read `scripts/kit.py`'s text (scanned nothing since P3.4; reads `kit.source_text()` now, passes) and its
    `_ancestor` fixture looked up `kit._platform_mod` with a `getattr` default (silently stopped patching).
    `board_cli.py`'s git-copy fallback write called a loaded kit's `mirror_write`: now its `_board_git`'s (`cl16`
    runs that path). `scripts/review/CR-train-board-data-12-which-unsent.py` reads names that exist nowhere
    (`_art_state`, `_in_read_scope`): broken before, left; removed 2026-12-08 (`2f1e4e89c`): CL91 deleted the counting it inspected.
  - **`68a0f3aef`, 21: `posts`.** B1 four `git apply`/`cat-file` calls; B3 a ledger entry's status through
    `state.row_status()`; `test_memory_replace`'s loop patch through `kithome.home`.
  - **`444942226`, 22: `steps`.** B3 train records through `row_status`, the one post status through
    `parse_status(q).raw`; B4 the closed-train lines matched on `board_store.WRITE_TOOL`. Found: a test that sets a
    name on a former piece bare (`k._steps.x = ...`) used to set it on its own kit copy; now the module is one for the
    process and `conftest` gives names back per file only: `test_launch_runtime` (3 red in file order, green alone),
    `test_local_leader` and `test_cl54_prompt_from_post` now give every former piece's names back per test.
  - **`c300e27d5`, 23: `cli` → `kitcore/cli_main.py`** (`cli.py` is piece 1's parser). `kit.py` keeps `main(argv)`
    calling it; `PIECES`, `piece_paths()` and the exec loop are gone. `test_sizes` had checked only pieces: every
    former piece is now held to 900 lines; `board_facts` (921 since piece 16), `resume_cmd` and `cli_main` pack
    their kitcore imports, and `board_facts`' "step states (CL28)" section moves to `steps.py`. Found:
    `test_rule_caps` checked only `kitpy_*.py` (none left): it reads every kitcore module and caught `_done.py`'s
    `_rule("real_project_run")`, now `platform.real_project_mode()`. `test_kit_pieces`: no piece is left, no
    `exec` in kit.py, `kit.main` is the entry.
  - Each piece: every `kit.py --help` and subcommand `--help` byte-identical to the run's start (80 commands);
    `resume --brief` runs; ledger 33 entries, 0 errors; counts 11 / 14 / 16; limits audit 27 refusals; every test file
    that patches the moved names (38 to 97 per piece) run one at a time against the parent's clean worktree:
    nothing newly red. Red on both sides, not this work's: `checkout_fresh` 7, `cl30` 3, `claims_notify` 2,
    `local_leader` 2 (the lease tests: `resume` no longer claims it since P3.2b), `qu1` 2, `ra1` 2, `sw1` 2, `cl28`,
    `cl44`, `cl51`, `cl64`, `dy1`, `lf1`, `ln1`, `sw3`, `train_and_task_train` 1 each, `ms1` I8. `lg3` flaked once on a
    base, green here.
  - **Still open, for the owner:** the 16 `_rule()` calls on the 10 platform-keyed rows (no capability gives them;
    converting them needs new capability axes).

#### P3.4c Every platform rule derived from capabilities (owner, 2026-12-08)
- **The owner's principle:** a platform is only a name for a set of capability values. A capability value describes a
  mechanism any platform can share (Codex, Gemini, Antigravity web, ...), never a vendor or a platform. A new platform
  is one row of `PLATFORM_PROFILES`; every rule follows from its values with no code change.
- **Why:** after P3.4b, 10 rows of `PLATFORM_RULES` (`launcher`, `memory_routing`, `alive_check`, `task_list`,
  `reply_format`, the three template rows, `owner_surface`, `hook_runtime`) were still written per platform name. An
  `agent_runtime` axis was proposed and rejected: it is the platform's name under another label.
- **New capabilities** (`kitcore/platform.py`, `CAPABILITIES` and each profile):
  - `spawn`: how a session starts an independent session that outlives the turn: `remote_session`, `local_process`,
    `subagent`, `none` (`launcher`; the template rows choose their folder from it).
  - `delegate`: an in-turn helper with its own context that returns a result: `named_agent`, `subagent`, `none`
    (`memory_routing`). Independent of `spawn`: on the web a part is a new session, the errand a helper in this one.
  - `child_list`: how a session sees which sessions it started still run (`alive_check`).
  - `task_store`: where a session keeps its checklist: `runtime_todo`, `runtime_steps`, `kit_cli` (`task_list`).
  - `message`: how one session reaches another (`reply_format`).
  - `owner_terminal`: whether the owner can type into the session at the computer (part of `owner_surface`).
- **Rows:** every row is built by `_cap_row` from the profile. Labels are not capabilities: `welcome_runtime` (the
  welcome comment's id and the `--runtime` choices) and `hook_runtime` (which hook file set is installed) are the
  only rows that read the platform's name, declared in `LABEL_ROWS`, and no condition branches on them.
- **Proof:** every row x platform value is byte-identical before and after (dumped and compared;
  `test_platform_matrix`'s pinned table unchanged). New `tests/test_capability_rows.py`: every row but the label rows
  is capability-derived; a hypothetical new profile yields every row with no code change.
- **Verify on `cli` and `agy`:** `launch`, `resume --brief`, `start`, a `done` report line and the welcome on each.
- **Delivered (2026-12-08, Claude Code, web):**
  - `kitcore/platform.py`: the six axes in `CAPABILITIES` and in every profile; `ROW_FROM_CAPS` builds 16 rows from a
    profile, `LABEL_ROWS` the 2 label rows; `PLATFORM_RULES` is built from both. No `_rule()` call changed: each still
    reads its row, now derived.
  - **Every row x platform value is identical before and after**, types included (18 rows x 6 platforms compared;
    `test_platform_matrix`'s pinned literal table unchanged and green).
  - **`reply_format` is about messaging, not transcripts:** its three readers (`done`'s report line, `sessions`'
    "Where you report", `step new`'s pause line) choose how one session reaches another, so the axis is `message`
    (`session_api`, `local_agents`, `conversation`, `none`), not the `transcript` first proposed.
  - **`child_list` finding:** web and cli do not list live sessions the same way. `claude agents --json` lists the
    sessions of this machine; on the web a part (`session_...`) is never in it, and CL64 reads the web's recorded
    `list_sessions` and the posts' heartbeats instead. So web is `session_api` and cli `local_registry`; both still map
    to today's `alive_check` value `claude_agents`, so on the web that call returns this container's list only (as
    before). Making web's `alive_check` read its own mechanism is a behaviour change left open.
  - `tests/test_capability_rows.py` (5 tests, all fail before): the axes are declared and every profile uses a declared
    value; every row but the label rows is derived; a `codex-like` profile yields every row with no code change; equal
    profiles give equal rules; the label rows are read only by `guide.situation` for the welcome comment's id.
  - Scoped files pass; red here and on `0b17f9691` alike: `cl30` 3, `dy1` 1, `train_and_task_train` 1, `sw1` I6 2,
    `ms1` I8 (27 refusals). Ledger 33 entries, 0 errors; counts unchanged.
  - **Open:** `guide.situation`'s `was_here` still branches on `web`/`cli` (it reads the session id's shape); it should
    ask `spawn`/`message`.

#### P3.4d The P3.4c follow-ups (owner, 2026-12-08)
- **`hook_format`** (new capability): the hook mechanism a runtime reads, `claude_settings`, `agy_hooks` or `none`.
  `hook_runtime` (which of `hook.py`'s hook tables a session installs) is derived from it and from `message`; it
  leaves `LABEL_ROWS`, which keeps only `welcome_runtime`, a display label. `hooks` stays, equal to
  `hook_format != "none"` (a test holds them together).
- **Web liveness** (a behaviour change): on a profile whose `child_list` is `session_api`, the "is this part alive"
  check no longer runs `claude agents --json`, which lists only this container's sessions. It reads what already
  finds web parts (CL64): the recorded `list_sessions` and the posts' heartbeats. `alive_check` gets the value
  `session_record` there; `cli` keeps `claude_agents`.
- **`guide.situation`'s `was_here`** asks `message` (a `session_api` id, or a `local_agents` name), not `web`/`cli`.
- **Lint (B2, P1.2):** a test refuses any comparison of a detected platform (`_platform()`, `detect()`, or a name
  bound from one) with a platform's name outside `kitcore/platform.py`. The hits it finds are fixed or listed in a
  baseline that can only shrink.
- **Tests first**, each failing without its change. Words: `platform_matrix rule_caps capability_rows pl1 launch
  resume start guide index board_facts sessions hook install kit_pieces kit_copies boundaries`.
- **Verify on `cli` and `agy`:** the hooks installed are the same as before; `resume` shows a live part as live; the
  welcome is said once.
- **Delivered (2026-12-08, Claude Code, web):**
  - `kitcore/platform.py`: `hook_format` in `CAPABILITIES` and every profile (`web`/`cli` `claude_settings`, `agy`
    `agy_hooks`, the rest `none`); `hook_runtime` moved from `LABEL_ROWS` to `ROW_FROM_CAPS`, its values unchanged on
    all 6 platforms. `LABEL_ROWS` is `welcome_runtime` alone.
  - **What changes on the web:** `alive_check` is `session_record` there (was `claude_agents`). `resume`, `launch`
    and the claim checks no longer run `claude agents --json` in a web container (up to 5 s cold, and it saw only the
    container); a web part's life comes from CL64's `list_sessions` record and the post heartbeats, the path cloud
    profiles already took. `cli` keeps `claude_agents`; `launch` in `claude_bg` mode still asks it, as before.
  - `guide.situation`'s `was_here`, `sessions.my_device`, `resume_cmd.held_lines` and `goal_audit`'s `_active_cli`
    and `_launcher` now ask `message`, `hook_format` or `host`, not a platform's name (values unchanged).
  - **The B2 lint** (`tests/test_p34d_followups.py`): an AST check over `kit/`, `scripts/` and `install.py` refuses a
    comparison of `_platform()`/`detect()`/`platform_for()` (or a name bound from one) with a platform's name outside
    `kitcore/platform.py`. It found those 4 functions; all fixed, so its baseline
    (`tests/p34d_platform_compare_baseline.json`) is empty and can only stay so. Out of its reach, by design: comparisons
    of an executable's name (`exe == "agy"`), of install's `runtime` config (`local`/`agy`/`both`), and `hook.py`'s
    own table ids.
  - `tests/test_p34d_followups.py`: 9 tests; 7 fail before the change, the 2 others hold what must not change (cli's
    liveness, the lint's self-test). `test_platform_matrix`'s pinned table updated for web's `alive_check` only.
  - Red here and on `e72af02cc` alike: `cl64` I4 (1), `new_install` (5), `ln1` (red on main). Ledger 0 errors; counts
    unchanged; limits audit 27 refusals.

#### P3.4e The matrix is measured, not only declared: R1's three probe tiers, and `agy_web` restored
- **Source:** R1's comment "Self-recognition & probe cadence" (2026-12-02, an Antigravity web session,
  `board/comments/r1-capability-taxonomy-20261202.json`, commit `33bba337d`). The plan's appendix took R1 in as "a
  capability row `agy_web` (only values, no code)": the probes were dropped without a recorded reason, and the
  `agy_web` row never reached `PLATFORM_PROFILES` (Antigravity web still detects as `cloud`). Owner, 2026-12-08:
  bring both back.
- **Principle:** a platform is only a name for its capability values (P3.4c); the values are measured where they can
  be, and a difference between what a profile declares and what a session observes is a fact for the owner, never a
  silent change of behaviour.
- **`agy_web` restored:**
  - A seventh profile in `kitcore/platform.py`, values from § 3.3 and R1's matrix (`host: cloud_vm`,
    `board_io: git_mirror`, `repo_access: attached_git`, `hooks: False`, `leader: worker_only`; the P3.4c/P3.4d
    capabilities filled from what Antigravity web does).
  - `detect()` tells it apart from `cloud`: agy markers (`ANTIGRAVITY_*`, `AGY_*`) plus a cloud host or the
    `jetski_remote_agents*` path marks. Its values are confirmed by the Antigravity web run below, not guessed.
- **Tier 1, every session, inside the SessionStart hook (target ≤ 20 ms, no network, no tokens):**
  - Observes: the hook is running (`hooks`), the local board answers (`board_io` local_http, already live), `.git` and
    the configured sibling clones (`repo_access`), an interactive terminal (`owner_terminal`), agent binaries on PATH
    (`claude`, `agy`, `codex`, `gemini` → `spawn: local_process`), `chromium`/Playwright, `gh`, `node`, memory.
  - Writes `session_dir(sid)/observed.json`. Prints nothing when observed matches the profile; one line naming the
    capability, the declared and the observed value when it does not.
- **Tier 2, cached per machine (`.kit/run/probe.json`; first boot on a machine or VM, after a capability's call
  fails, or `kit.py probe --reprobe`; about 1 s):**
  - Git push access (`git push --dry-run`), `gh auth status`.
  - Tools only the AI can see (create_session, Agent/named agents, list_sessions, the task tool, the Artifact data
    tool, Claude in Chrome): recorded by step 0 (P5.1b) from the AI's own tool list, re-checked only on failure.
  - A probe that cannot run says "not checked", never "different".
- **Tier 3, the owner once per new platform:** `privacy` (`private` | `shared_public`) and `cost` (`free` | `included` |
  `metered`). A new platform runs at once on tiers 1 and 2 with `privacy: unconfirmed`; steps marked private wait
  until the owner confirms.
- **Report, never replace:** observed values do not override the profile, except facts that are local and certain
  (the local board answering, as today). Each mismatch becomes one board post for the owner: the profile was wrong,
  or the matrix lacks a value.
- **Tests (each fails without its change):** `detect()` on a table of environments including `agy_web`; tier 1 on a
  fake environment (match → silent; mismatch → one line; under the time budget); tier 2's cache and "not checked";
  a private step waits on `privacy: unconfirmed`; rule 3 (no new hook row: tier 1 runs in the existing SessionStart
  hook).
- **Also from the audit (owner, 2026-12-08):**
  - R1's `browser` axis (`none` | `headless` | `user_chrome`) becomes a capability, observed by tier 1 (chromium,
    Playwright) and recorded by step 0 (Claude in Chrome, Antigravity's Chrome); P5.1b's browser route reads it.
  - A `gemini_tasks` profile from R2's live measurement (comments `ext-gemini-tas-*`, 2026-11-27): network off by
    default; with it on, clone, `resume` and a board write over HTTP work, hooks do not, `git push` has no
    credentials; background subagents run in parallel on one VM, sharing `/tmp`. Its board write needs a `board_io`
    value R1 called `http_invite`. The R2 post's status moves from `planned` to done.
  - R1's unmerged bridge (`origin/part-r1-antigravity-web`, `f186217`, +1,562 lines): the `agy_web` verification run
    decides whether today's code covers it; if not, what it still needs is ported, else the branch is recorded as
    superseded, with the reason.
- **Verify (real runs, one per runtime):** Antigravity web (`agy_web`), Antigravity CLI (`agy`), Claude Code CLI
  (`cli`), Claude Code web (`web`, a session other than the author's). Each runs a session start and step 0, and
  reports `observed.json` against its profile, value by value, plus any capability the profile does not mention.
- **Delivered (2026-12-08, Claude Code, `web`):** `3bed61550`, `1b4e7b85a`, `df5b1e681`, `e6ce66cf3`, `9a8dd9fb4`,
  `1ca53a54c`, `82327a5cd`; tests in `tests/test_p34e_probes.py` (30 cases, each class failing before its commit).
  - **`agy_web`** (`3bed61550`): a profile again; agy's markers on a cloud host (`AGY_WEB`, `AGY_REMOTE`,
    `jetski_remote_agents*` path marks) detect as `agy_web` through `_HOST_VARIANTS`; other cloud VMs stay `cloud`.
    **Confirmed by R1's session:** host `cloud_vm`, board_io `git_mirror`, repo_access `attached_git`, hooks off,
    leader `worker_only`. **Unconfirmed, kept at `cloud`'s values (today's behaviour) until its run measures them:**
    spawn, delegate, child_list, task_store, message, owner_terminal, hook_format, and browser (`headless`, from R1's
    matrix); § 3.3 guessed `invoke_subagent`. Its column equals `cloud`'s (its welcome label apart). The `cloud`
    test fixture is now a Jules VM.
  - **Tier 1** (`1b4e7b85a`): `kitcore/probe.py` `observe()`/`tier1()`, run by `stage_gate.py`'s SessionStart (no
    new hook row; `sessions.kitcore()` finds the module). Writes `session_dir(sid)/observed.json`; compares only
    what an observation can contradict (hooks, owner_terminal, spawn `local_process` with no agent command,
    repo_access against a checkout, browser); silent on a match. **measured:** `observe()` 0.32 ms median, 0.50 ms
    max (20 warm runs), `tier1()` with its file 0.69 ms, on this web container (budget 20 ms). This session: no
    mismatch.
  - **Tier 2** (`df5b1e681`): `kit.py probe [--reprobe] [--tools a,b --complete] [--json]`, cached in
    `run_dir()/probe.json` with the machine's name; `git push --dry-run` (a push only behind its remote counts as
    access: "ok (behind its remote)"), `gh auth status`; "not checked" when a probe cannot run; `note_failure()`
    makes the next run probe again. `record_tools()` is step 0's entry point (P5.1b wires it): the AI's own tools as
    evidence of spawn, delegate, child_list, task_store, board_io; a whole list also proves what is absent. Here: git
    push ok (behind its remote), gh not signed in, the profile holds.
  - **Tier 3** (`e6ce66cf3`): `policy()`: config `kit.platform_policy.<platform>.{privacy, cost}`, else R1's privacy
    (arena `shared_public`, the rest `private`), else `unconfirmed`; cost never guessed. `kit.py start` stops a part
    whose post is `private` on a platform not confirmed private, naming the config key.
  - **Mismatch posts** (`9a8dd9fb4`): one question post `cap-<platform>-<capability>` (three options, default "keep
    the profile", deadline 7 days), never a second while open, never again once settled; written by `kit.py start`
    and `kit.py probe`, never by the hook.
  - **`browser`** (`1ca53a54c`): a capability with R1's values (web, cli, agy, agy_web `headless`; arena, generic,
    cloud `none`); tier 1 checks headless/none, step 0 records the owner's Chrome (`claude-in-chrome` tools →
    `user_chrome`). Antigravity's Chrome tool names are added by its run. No row reads it yet.
  - **`gemini_tasks`** (`82327a5cd`): R2's measurement as a profile; board_io `http_invite` and repo_access
    `read_only_git` added. **No reliable marker** (R2 saw host `ace`, user `spark`): `detect()` never guesses it;
    `KIT_PLATFORM=gemini_tasks` names it. child_list, message, task_store not measured (conservative values).
  - **R1's bridge** (`origin/part-r1-antigravity-web`, `f186217`), read against today's code:
    - **Covered:** `agy_web` detection (this step); a git-carried board may push from a cloud VM even with an
      Artifact configured (`mirror_push_allowed`, PL1/CL91); blobs exported to the mirror (`sync_db(with_blobs=)`);
      `web_takeover.py start` seeds a local board from `origin/board-mirror`; `kit.py start`/`resume` replace the
      adapter's start/resume/tasklist/train/sub/comment/done/save wrappers.
    - **Still needed (the `agy_web` run decides and ports):** `_db_origin`, the stamp that stops a delta sync between
      two machines' `board.db` with clashing sequence numbers; `_restore_mirror_blobs`, blobs brought back from git
      into `board_data/blobs` on reconcile (this container's `doctor` reports 24 missing blobs, the gap it fills); the
      `KIT_BOARD_TRANSPORT=mirror` proof path; `attach` (upload and wire files onto a post from a board-less VM).
  - **Checks:** ledger 0 errors; limits audit 27 refusals before and after (every new limit has `measured:` or
    `signal:`); hook, done-check and status-function counts unchanged; `.kit/` mirrored, `kit_copies_current` and
    `kit_pieces` pass. Compared with each previous commit's clean worktree, nothing new is red (`cl44` 1, `cl64` 1,
    `sw1` 2, `cl28` 1 (the P3.7 aliases; `probe` is indexed), `ms1` I8: all red before too).
  - **Left:** the R2 post's status (`planned` → done) is a board write for the orchestrator; wiring step 0 to
    `record_tools` is P5.1b; the four real runs above.

#### P3.5 Four base templates (parallel-safe after P1.2; touches only `kit/templates/`, `kit/*/**.template.md` and `install.py`'s template section)
- `kit/templates/{orchestrator,part,clerk,consultant}.md`, with capability blocks:
  `<!-- if board_io=artifact_mcp -->…<!-- end -->`, rendered by `install.py` through `platform.caps()`.
- Map the 24 files into the 4 role templates in the PR. Five doc templates stay as their own files, with one copy
  each and capability blocks inside: `BOARD.md`, `ORCHESTRATOR.md`, `runner.md` (read by `kit/up:160`), `AGENTS.md`,
  `takeover.md`. That makes 9 files. The `<!-- start: -->` markers install relies on are preserved.
- Delete the unused `kit/claude-cli/kit-cards.template.md` and `kit/skills/story/`.
- **Tests:** one test renders each template for each platform and checks it names only existing `kit.py` commands
  (the generic form of `test_sw1` I6). Delete the prose tests listed in § 5.3.
- **Delivered (`c85f4490`, 24 → 9 files in `kit/templates/`):**
  - **4 role templates (14 → 4):**
    - `kit/templates/orchestrator.md` ← `kit/{,claude/,claude-cli/,arena/,generic/}orchestrator.template.md` (5 → 1)
    - `kit/templates/part.md` ← `kit/{,claude/,claude-cli/}part.template.md` (3 → 1)
    - `kit/templates/clerk.md` ← `kit/{clerk/,claude/,claude-cli/}clerk.template.md` (3 → 1)
    - `kit/templates/consultant.md` ← `kit/{,claude/,claude-cli/}consultant.template.md` (3 → 1)
  - **5 shared doc templates (9 → 5, kept separate because they are standalone docs/guides installed alongside role prompts, not interchangeable role prompts):**
    - `kit/templates/BOARD.md` ← `kit/{board/,claude/}BOARD.template.md` (2 → 1)
    - `kit/templates/ORCHESTRATOR.md` ← `kit/{,claude/,claude-cli/}ORCHESTRATOR.template.md` (3 → 1)
    - `kit/templates/runner.md` ← `kit/{,claude/}runner.template.md` (2 → 1, read by `kit/up:160`)
    - `kit/templates/AGENTS.md` ← `kit/AGENTS.template.md` (1 → 1, written to repo root on `arena`/`generic`)
    - `kit/templates/takeover.md` ← `kit/claude-cli/takeover.template.md` (1 → 1, fallback orchestrator takeover doc)
  - **Deleted (1 + 1):** `kit/claude-cli/kit-cards.template.md` (unused) and `kit/skills/story/`.

#### P3.6 `.kit/` self-copy check
- `tests/test_kit_copies_current.py` compares *every* file `install.py . --update --dry-run` would write with `.kit/`.
- The failure message is the one command to run.
- **Delivered (2026-12-08, Claude Code, web):**
  - `tests/test_kit_copies_current.py::test_every_installed_file_is_current` runs `install.main([root, "--update",
    "--dry-run"])` in its own process with `Installer.put` recording a sha256 per path, and compares all 85 paths
    it would write (79 under `.kit/`, the rest the `.claude/` and `.agents/` hook copies) with the tree. The failure
    lists every stale path and ends with `Run: python3 -I install.py . --update`. 0.4 s.
  - `--dry-run` already existed. No drift today: nothing refreshed. It fails when one `.kit/` file is changed
    (checked by appending a line to `.kit/kit.py`), including a changed file `--update` would KEEP.
  - The two CL12 tests stay (they name the source file of a stale copy).
  - Open point: the dry run also *removes* six retired hooks that are still tracked and no longer wired:
    `.claude/hooks/kit/` and `.agents/hooks/kit/` `kit_guard.py`, `kit_orchestrator_guard.py` (P2.1) and
    `kit_memory_jit.py`. Out of D7's scope (not under `.kit/`); their removal is a `git rm` commit of its own.

#### P3.7 Glossary rename: UI labels + CLI aliases (no wire-key change)
- **Delivered (2026-12-07, Antigravity):**
  - Updated board UI screen words in `kit/board/board.template.html` and regenerated `kit/board/strings.en.json` (mirrored to `.kit/strings.en.json`): columns `To do` / `Waiting for you` / `Updates` / `Done` (keys `todo`/`question`/`info`/`done` kept), `Goals` / `All goals` / `Only the goals still moving` (view key `trains` kept), `Main AI` / `Ask the Main AI` / `Main AI changes` / `Main AI (quality check)` (`_orchestrator` / `orchestrator` / `review` keys kept), `Approve` / `Approved` (`like` key and protocol literals kept), `task` / `remote helper`.
  - Added Glossary CLI aliases in `scripts/kit.py` (mirrored to `.kit/kit.py`): `job` (`step`), `track` (`train`), `tracks` (`trains`), `item` (`sub`), `blueprint` (`carte`), `playbook` (`ledger`), `inspect` (`review`), `inspected` (`reviewed`), `backup` (`save`), keeping all existing commands working unchanged and zero wire-key changes.
  - Added `tests/test_glossary_p37.py` and updated `kit/board/test_strings.py`, `test_page_layout.js`, `test_page_ux.js` for the renamed labels.

- **Verified (2026-12-08, Claude Code, `web`):** no key of `strings.en.json` removed or added, `kit/board` and `.kit`
  copies identical; `glossary_p37`, `test_strings`, `board_local`, `kit_cards`, `page_layout`, `page_speed`,
  `templates_render` pass. `page_ux` and `page_body` failed on `ReferenceError: barRow is not defined` in `shim.js`:
  V1b-1 (`ce4cc0bb`) deleted the declaration and kept its use, so every post open threw. The two lines are back
  (verify commit); both suites pass.

#### P3.8 ST1's trial harness restored: fresh sessions compared on tokens and steps followed (owner, 2026-12-08: "Restored")
- **What was lost (audit 2, #17):** ST1 built a harness that answers the owner's question under `q-ls4…` (2026-12-05):
  "Have all three been tested on a new session, to compare token cost, and actual following of steps?". It is
  `scripts/stage_trials.py` (455 lines), `tests/data/st1_arms.patch` (397) and `tests/test_st1_stage_trials.py` (249),
  only on `origin/st1`. Its post says "complete: landed at 22f79cf6f", which is EM3's commit (P3.1f fixes the stamp).
  - One trial is a fresh part session on a fixed fixture step (`fx1`). It runs isolated, a rule in code
    (`isolation_problems`): its own clone with the arm applied, a local bare origin, its own board server and port,
    `KIT_PLATFORM=cli`, no remote-session variables, and no MCP, Artifact or send tool.
  - Each trial is measured from its transcript, never from what the session says: tokens in and out, cost, tool calls,
    turns, minutes, skipped and out-of-order steps, refusals, `done` runs, and whether the fixture's own check passes.
  - `round N` runs one session per arm in parallel through `kit.py batch` (CN1's canary first); `table` makes the
    post's table.
- **Why it cannot be cherry-picked:** it imports `scripts/part_stages.py`, deleted in P2.2. Its arms patch
  `part_stages.py`, and today's stage enforcement is `stage_gate.py` plus `done`.
- **Do:** restore it as `scripts/trials.py`, a general harness, with ST1 as its first use.
  - Keep: `isolation_problems`, `setup`, `run`, `events`, `calls`, `measure`, `table`, `round_`, the fixture step,
    and the transcript-only rule.
  - Replace `part_stages.stage_of_command` with the part's step order read from today's sources: the part template's
    steps and `stage_gate`'s rules (one list, not a copy).
  - An arm is a patch file plus a name, given on the command line (`--arm NAME=PATCH`). `D` (today's kit, no patch)
    is always run as the baseline.
  - ST1's three arms (A: refuse and guide by hook; B: guide only by hook; C: refusals inside the kit commands) are
    rewritten against `stage_gate.py` and `done` and kept in `tests/data/st1_arms/`.
  - The kit's index names `scripts/trials.py`. `q-st1` (where trials run: proposed on Antigravity locally, after P2.6)
    stays the owner's open question: this step builds and tests the harness; it does not spend on a round.
- **Tests first**, each failing without the change: a trial missing any part of its isolation is refused; `measure` on
  a recorded fixture transcript gives the expected row (skips, order, cost); each arm patch applies to the trunk;
  `round` with a stub runner goes through the CN1 canary.
- **Delivered (2026-12-08, Claude Code):**
  - `scripts/trials.py` (ported from `origin/st1`'s `stage_trials.py`): `setup`, `run`, `isolation_problems`,
    `trial_env`, `events`, `calls`, `measure`, `table`, the `fx1` fixture and its `fixture_check`, the transcript-only
    rule. Its git calls go through `kitcore.common.git` (B1); the session variables a trial must not inherit come from
    `kitcore.platform.session_marker` and `PLATFORM_VAR` (new, B2), not from names spelled in the script.
  - `part_stages.stage_of_command` is replaced by `steps_followed` over `PART_STEPS` (start, form, audit, build,
    commit, done, end, report): the start is the launch line's command, the rest the part template's, and the proofs
    and write detection are the stage gate's own (`RESUME`, `AUDIT_SAVE`, `AUDIT_SAVED`, `edit_targets`,
    `bash_targets`, `free_path`, loaded from `kit/hooks/stage_gate.py`, not copied).
  - Arms: `--arm NAME=PATCH`, D (today's kit) always. `tests/data/st1_arms/B.patch` (the gate guides, never refuses)
    and `C.patch` (the gate says nothing; `done` check 2 refuses a post with no audit). A (refuse and guide by hook)
    is today's kit since P2.2, so it runs with no patch. A patch's sources are copied to their installed paths.
  - `round` runs through CN1's canary (`canary.run_batch`): the first trial alone; a wrong one stops the round.
  - No round was run: where trials run is the owner's open `q-st1`.
  - Tests: `tests/test_p38_trials.py` (12; all failed before `scripts/trials.py` existed): a recorded transcript's row;
    a cut transcript; a code write before the audit is a skip, a refused one counted apart; shell writes; the step
    order tied to the template, the launch line and the gate; each arm patch applies to the trunk; D refuses, B
    guides, C is silent (the gate run with each patch); a trial missing any part of its isolation is refused and no
    session starts; a round stops at a bad canary; a sound round writes every row. One real `setup` of arm C was run
    by hand: isolated (`isolation_problems` empty), the installed gate patched. Scoped, each alone, pass: p38,
    kit_copies_current, boundaries, platform_matrix, kit_pieces, p34e_probes.

#### P3.9 Simplicity review of everything added since audit 2 (owner, 2026-12-09; before Phase 4)
- **Why:** the cleanup's goal is fewer moving parts, fewer hooks and `done` checks, fewer tokens per session and no fix
  at every turn. Audit 2 ("we need all the misses") was read as "restore every lost feature": from `7bfb0de33` to
  `0905317aa` the kit grew by about 2,700 lines (59 removed) plus about 2,000 lines of tests. Finding what was lost
  was right; restoring each one in full was not decided against the goal. One check even works against it: P3.1f's
  `stamps.py` counts a step's functions by name, so a simpler rewrite reads as "not built" (`ow1`).
- **Who:** a fresh session (the owner, 2026-12-09), on `main`. It reads this step, `docs/cleanup/audit2-summary.md`
  and each commit below; it needs nothing from the session that built them.
- **Review, one by one** (commit, what it added):
  - P3.1c `d1f0740a0` (`done` check 8: the owner's words, the plain lead); P3.1d `a3208e834` (`hollow.py` 165,
    `breaks` run in `done`); P3.1e `064ea2a72` (`reach.py` 625, inside `done` check 6); P3.1f `c75080177`
    (`stamps.py` 161, in `facts`); P3.1g `51354f163` (a guard rule, a platform row `long_calls`); P3.1h `d5b10a6a3`
    (`land` reruns the check); P3.2d `4de14a23f` (`sessions.py` +121, `kit.py address`); P3.3b `797b30645`
    (install draws the carte); P3.3d `c6d53e433` (`carte_flow.py` 424, a `map_scan` change); P3.8 `07727ef77`
    (`scripts/trials.py` 559, two arm patches); P0.7 `7bfb0de33` (`board_token forget`); `33eb9840c` (redo's
    kind-family fallback); the red-test commits (`1a33df39f` to `b73f6325c`: mostly tests, some code).
  - And before anyone builds them, the restorations still todo: P0.5, P0.6 (with #28), P2.3b, P2.4b, P4.0, P4.1c,
    P4.1d, P3.3b's follow-ups, P5.1b/c.
- **For each, measure, then decide:**
  - Cost: lines; whether it runs in a hook, in `done`, `land` or `facts` (on every call) or only on demand; the
    time it adds (time it); the tokens it prints into a session (count what `done`, `resume` and the hooks print).
  - What it protects: the owner's words or the loss it answers (audit 2's row), and whether anything else already
    protects it.
  - Then one of: **keep** (says why the cost is worth it); **simplify** (the smallest form that keeps the protection:
    on demand instead of every call, a note instead of a gate, one function instead of a module); **retire**, with
    the reason recorded in the plan and on the post.
- **Rules:**
  - The owner's own choices stay unless the owner says otherwise: P3.1g's refusal ("Refuse again"), P3.1d's note
    for a post with no check ("Note it"), P0.7's command, P3.8 ("Restored"), P3.3d ("Why isn't it in kit then?").
    Simplifying how they are built is allowed; removing one is a question to the owner, with the numbers.
  - The stamp check is to be rewritten on the plan, not on names: "built into PX" is proved when PX is done on the
    trunk (`integrated`, the plan's table), never by counting the old branch's function names.
  - No new hook, `done` check or gate comes out of the review. Every simplification keeps its tests green or rewrites
    them to the simpler behaviour; a test is never skipped or deleted to get green.
  - Recorded in `docs/cleanup/simplicity-review.md`: one row per item (cost measured, what it protects, decision,
    commit). The table below gets a row per change; Phase 4 starts after the owner has read the review.
- **Delivered (2026-12-09, Claude Code):** `docs/cleanup/simplicity-review.md`, measured on a full clone (336 posts).
  Nothing retired; four simplifications, one commit each:
  - **P3.9a** (`2e6dcab9d`): `stamps.check` proves "built into PX" with `built_done`: PX's post is complete or on the
    trunk, or its row in the trunk's plan table (`plan_status`, `PLAN_FILES`) reads done. The function-name census
    (`functions`, `_defined`) is retired; it also ran on every landed stamp. `follow_facts` passes the board.
  - **P3.9b** (`58b034bb0`): "built into P4.1 + P5.2" is proved when each is, and the message names the first one not
    done. A stamp found true, or a branch with no work of its own, is kept in BT2's cache (`stamps-ok-2.json`), keyed
    by post, stamp and branch tip, so the branch is not read again until it moves. `follow_facts` on the real board:
    3.7 s → 0.7 s warm. It now finds 3 unproved notes (`cl86`, `fb1`, `m18`: their PX is todo); `m2`'s note stands.
  - **P3.9c** (`94e091437`): `BACKGROUND_FORM`, printed in every orchestrator resume and `guide done`: 366 → 171 B.
  - **P3.9d** (`f70fb993b`): the `carte flow` line in every part prompt: 191 → 117 B.
  - Tests: `tests/test_p31f_stamps.py` 22 (6 rewritten or new for P3.9a and 4 for P3.9b, each failing on the old code;
    the 12 landed-stamp tests unchanged). Scoped, pass: p31f, bt1, bt2, kit_copies, boundaries, ra1, state_truth,
    kit_pieces, p31g, guide, resume_brief, cl28, lr1, templates, p33d, cl32, welcome.
  - Kept, with the cost measured: P3.1c, P3.1d, P3.1e, P3.1h, P3.2d, P3.3b, P3.3d's command, P3.8, P0.7, `33eb9840c`,
    the red-test fixes. The todo restorations are decided in the review's second table; P0.6's #28 scan, P2.3b,
    P4.1c and P5.1b are to be built in the simpler form it names.
  - Open for the owner: the step's check runs more than once at `done` and `land` when it is itself a suite (P3.1d,
    P3.1h); `facts` will correct `cl86`, `fb1` and `m18` on its next full-clone run.
- **P3.9e (owner, 2026-12-09: "Why are there duplicates? If they test the same thing, they should be cut"):** they
  came from restoring CL9's `prove_check` (P3.1d) and land's rerun (P3.1h) whole, beside the suite runs P3.1a had added,
  without comparing the two. `landing.check_files` reads a check that is only a test runner over test files (no `;`,
  `&&`, pipe; a script is never one); `landing.suites_ran` says whether the suites just run printed `[PASS]` for every
  one of them. Then `done` (its suites now run with `KIT_TESTS_VERBOSE`) skips the check's green run before `breaks`
  and reads the hollow tests from those suites' own lines; `land` skips the rerun after `suites_gate`. A check the
  suites did not cover runs as before. The breaks run stays: nothing else plants the fault. Tests: 3 in
  `test_p31d_check_can_fail.py`, 3 in `test_p31h_land_rerun.py` (4 fail on the old code; the others guard that an
  uncovered check still runs). Found on the way: `test_platform_matrix.py` left a temporary folder behind on the trunk
  too (`DoneMatrix._make_kit` assigned into the shared kitcore modules and never gave them back, so a later call
  recreated the removed folder): its patches are now given back after each test.

### Phase 4: memory, scripts, consumers

#### P4.0 Fix kinds and found work are recorded again (owner, 2026-12-08; before P4.1)
- Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). P3.1a deleted the M10 fix-kind records at `done` (`record_step_fix`, `scan_fix_commits`) and
  `found_work_errors` with no reason. P4.1's "repeated fixes become checks" needs exactly that record.
- Restore the record (what kind of fix, found work with a home), written where P4.1's flow reads it; no new `done`
  check (rule 3): the existing record step writes it. **Tests** fail without it.

- **Delivered (2026-12-09, Claude Code):** `landing.land_record`, called by `land` after its checks and before the push,
  writes the landing's one batch into the ledger in the merged tree and commits it there (`memory: <post>'s fixes and
  found work, recorded at its landing (P4.0)`): the post's `fixes` and each branch commit's `Fix-kind:` line, one fix
  of its kind each through the existing `ledger.record_fix` (once per source); a commit that says it fixes a bug with
  no kind is said; each line of found work no step on the board holds (`sessions.found_work`, M19's reader restored
  beside its regexes) is an observation with its post. It never refuses a land (no `done` check, rule 3); when the
  board cannot be read, no found work is recorded. Tests: `tests/test_p40_land_record.py` (7; all fail without the
  change). Scoped, pass: p40, p31h, p31d, done_checks, landing, landing_features, platform_matrix, kit_copies,
  boundaries, cl85, m10, m19, kit_pieces.

#### P4.1 The memory ledger, slimmed and kept, with its flow made automatic
The ledger's layers and its flow into enforceable code **stay**. What goes is the machinery nobody used, and the
reasons the ledger failed: everything written in git on every session, rules hidden once a test existed, and
distillation that never ran by itself.

- **What stays, in git:**
  - **`.board/memory/ledger.md`**, same format, same ids. The owner's rules (`R*`, with `quote`), decisions (`D*`, with
    `because` and `rejected`), fixes (`F*`) and observations (`O*`), each with `enforced_by`. It is written only by
    kit commands: at `land` (one batch per landing), by `ledger observe`, and by `observe.py` for the owner's
    corrections. Merges keep the append-merge driver (CL92). The SW3 sweep's archive is kept.
  - **The failure log**, `.board/memory/redo/<step>.jsonl`: one file per step, union-merged, written by `done`/`land`
    refusals and `kit.py redo` (owner rule R7: "a session redoing work because of another's fault is a failure and
    is logged"). Raw telemetry (latency, cost, every tool call) stays outside git, in `observe.jsonl`.
  - **`principles.md`** (distilled) and **`decisions.md`** (owner modules + boundary lints), as before.
- **The flow, automatic from end to end (D8), run by `distil.run()` after every landing:**
  1. **Failures → clusters.** Redo rows, refusals and the owner's corrections are clustered by theme (EM3 `cluster`,
     `distil_candidates`).
  2. **Cluster → entry.** A ripe cluster (3 members) becomes a ledger `F`/`O` entry, or a principle when it spans
     several, named by the `kit-distil` sub-agent, applied at once, with an owner veto tap.
  **Order of switching on (Antigravity's review, 2026-12-05):** steps 1, 2 and 5 are on from P4.1. Steps 3 and 4
  open parts on their own, and part-spawning machinery is what ran away this week. So they are switched on only after
  P4.4, with config `kit.distil.open_parts` (default off until then), and are capped:
  - at most 1 automatic part per day;
  - none while P5.4's fix-takeover signal is up;
  - every automatic part counted as `repairs`.
  Until then, steps 3–4 put one line in the orchestrator's brief instead of opening a part.
  3. **Entry → enforceable code.** An entry with no `enforced_by` check opens a fix part, under the pillar it belongs
     to (P5.4 counts it as `repairs`). Owner rule D6: "fixed at once, never only logged". That part's `done` requires an
     `enforced_by` pointing at a real test or code anchor (`check_ledger`). This step is what EM2/EM3 meant to do and
     never ran.
  4. **Repeat of an enforced entry → its check is too narrow.** A new failure clustered under an entry that already has
     a check opens a fix part named "widen the check for <id>", instead of a new entry.
  5. **Nothing is hidden because a test exists.** The brief always shows every active `R*` and `D*` title, one line
     each. `F*`/`O*` entries reach the session just in time, when it first edits a file in their `scope`
     (`kit_memory_jit`'s job, moved into `stage_gate` PreToolUse).
- **Code:** `kitcore/memory.py` (≤ 600 lines) keeps parse/render, `observe`, `record_fix`, `check_ledger`, `for_files`
  and the sweep. `kitcore/distil.py` (≤ 500 lines) keeps `cluster`, `distil_candidates`, `propose_principle` and the
  theme index, plus the steps above.
  - **Removed:** the unused `field` layer (0 entries), `moves`, the routing to steps through the `kit-route` agent
    (replaced by flow steps 3–4), fix-kind bookkeeping beyond `record_fix`, and `ledger` subcommands nobody runs. P4.1
    lists them from `kit.py commands ledger` with a usage count from the redo and usage logs.
- **Seeding:** the 33 active entries carry over unchanged. Claude Code seeds `principles.md` by running the engine once
  on `ledger.md` + `archive/ledger.md` + `kit/lessons.md`, then hand-checks it. The owner reads the seed once in the PR.
- **Tests:**
  - Kept and rewritten against the new modules: `test_em1` (enforcement), `test_em3_distillation`, `test_m10`
    (record_fix), `test_cl89_redo` (R7), `test_rf1_redo_log`, `test_cl92_append_merge`, `test_sw3_memory_sweep`.
  - Deleted: the tests that read the live ledger as fixtures (§ 5.3) and the routing-agent tests.
  - New: `tests/test_distil_auto.py`. A landing with a ripe cluster writes the entry and a commit. An entry with no
    check opens a fix part. A repeat of an enforced entry opens a "widen" part. A veto is never re-proposed. Nothing is
    written to git outside landings and the owner's corrections.
- **Delete:** the `kit.py` commands `lesson`/`lessons` (folded into `ledger`), `acted`, `found_work`, and the
  `kit_memory_jit` hook (its job is now in `stage_gate`).
- Update the memory skill.

- **Delivered (2026-12-09, Claude Code):**
  - **The JIT memory runs in `stage_gate`'s PreToolUse** (`kit/hooks/memory_jit.py`, a module it imports; agy gets the
    note at PostInvocation from stage_gate's queue). `kit_memory_jit.py` is no longer a hook; install retires it in every
    runtime's folder. Hook rows: web 16 → 15, cli 16 → 15, agy 15 → 13.
  - **`kitcore/distil.py`, run by `land` after every landing** (`landing.land_record`, in the merged tree, in the
    landing's one memory commit): step 1, new entries clustered (EM3's `cluster`, moved from every session's end to the
    landing: the Stop hook and `end_session.py` no longer write the memory); step 2, a ripe cluster (3 entries) becomes a
    **proposed** principle, named in the commit, and `kit.py ledger veto <id>` drops it to the archive for good (a vetoed
    cluster is never proposed again); steps 3–4, the entries with no check and the checks to widen (a new entry filed
    under a theme that already has a check) are one line each in the orchestrator's resume ("Memory: what the flow
    asks"); with config `kit.distil.open_parts` on, at most one part a day in the `repairs` train (`distil.open_parts`;
    off until P4.4, as planned); step 5, his rules and decisions show in the brief even when a test enforces them (an
    enforced fix or observation is still only counted, and reaches a session through the JIT memory).
  - **Deleted:** the field layer (0 entries ever: `opens_error`, `fields`, `open_fields`, `field_lines`,
    `propose_field`, `posts.field_text` and its 4 callers), `moves`, EM3's routing (`routing_counter`, `routing_due`,
    `route_plan`, `route_owner`, `mark_routed`, `memory.memory_route`, the `memory_routing` platform row, the ROUTE
    lines in resume and the Done reminder, the `kit-route` agent in `kit/agents/` and `kit/claude/`, retired by
    install), the `ledger` actions `field`, `moves`, `open`, `cluster`, `route` (usage: the kit-route agent was spawned
    0 times in 215 recorded sessions; `routing.jsonl` held 4 rows). `kit/ledger.py` 2975 → 2621 lines.
  - **Tests:** new `tests/test_distil_auto.py` (7: a landing with a ripe cluster writes the principle and a commit;
    a veto is never re-proposed; an unchecked entry is one brief line while parts are off; a repeat of an enforced
    entry asks to widen its check; on, one part a day in `repairs`; his rules show with a test; nothing clustered at a
    session's end; each fails without the change). Rewritten: `test_em3_distillation` (the clustering, 5 tests; its
    routing tests I2's threshold, I4, I5, I6, I8 deleted with the routing, rule 4), `test_streamline_doctor_memory`
    (the JIT through stage_gate; step 5's brief), `test_unified_hooks`, `test_install_present_runtimes`,
    `test_cl92_append_merge` (a landing may now add a principle), `test_platform_matrix`, `test_capability_rows`.
    Deleted: `tests/test_fields.py` (the field layer). `ledger check`: 33 entries, none named a deleted test.
    Scoped suites run, all pass: distil, em3, em1, em2, m10, cl89, rf1, cl92, sw3, memory, ledger, p40, capability,
    platform_matrix, unified, kit_copies, observe, save_on_stop, end_session, test_guard, cl28, cl44, streamline,
    stage_gate, install_present, boundaries, kit_pieces, resume, landing, done_checks, templates, m16, m19, p31, cl62,
    welcome, guide, index, cl85, commands, p31e_reach, start_and_readonly, skill, test_install.
  - The memory skill has a "Ledger" section (who writes it, the flow, confirm/veto).
  - **Not done, kept (conservative path; for the owner):**
    - `kit.py acted` stays: it is how the orchestrator records a dropped review finding, the way out of F33's Stop
      refusal (`I11ReviewsActed`); deleting it leaves only a raw board write. Used 8 times in 5 sessions.
    - `kit.py lesson`/`lessons` stay, not folded into `ledger`: 47 calls in 11 sessions, and `lessons check` runs the
      SW3 sweep that the Stop hook names. Folding is a rename across templates, messages and consumers; worth it?
    - A `kit.py found_work` command does not exist (searched `kitcore/cli.py`, `cli_main.py`, `index.py`; P3.1a
      deleted it, P4.0 restored only the reader `sessions.found_work`): nothing to delete.
    - `kitcore/memory.py` ≤ 600 + `distil.py` ≤ 500 as the ledger's home: `kit/ledger.py` (2621 lines) stays the
      ledger's module (consumers, hooks and tests load it by path); `distil.py` is 200 lines. Splitting it is a move PR
      of its own.
    - **The `principles.md` seed (the owner reads it once):** the engine (`distil_candidates`) on the live ledger finds
      0 ripe clusters; on ledger + archive (214 entries) it finds 5, all of archived rows: orchestrator-error (43),
      token-waste (25), orchestrator-errors (10), redo (5), part-error (3). A principle can only stand on active rows,
      so nothing was written. `kit/lessons.md` (9 lessons) has no themes. Question: write these 5 as principles?
      **No** (owner, 2026-12-09: "go ahead"): a principle stands only on active rows, and two of the five are one theme.
    - Session-end clustering was the owner's 2026-12-02 call (EM3: "clustering at every session end"); P4.1 moves it to
      the landing ("nothing is written to git outside landings and the owner's corrections").
    - What the flow names a "ripe cluster" is EM3's theme or keyword grouping; the plan's `kit-distil` sub-agent that
      would name the principle does not exist (searched `kit/`, `scripts/`, `docs/`), and `land` makes no model call:
      the proposal's summary is the theme, its count and its first entry. The owner's confirm can rewrite it.

#### P4.1b Past chats are searchable everywhere; claims of absence are searched first (owner, 2026-12-08; after P4.1)
- **Why:** on the web the container goes with the session, so a past chat is reachable only through the session tools:
  on 2026-12-08 one agent spent its whole context reading 8 past sessions for one discussion and did not finish. On
  the CLI, Claude Code (`~/.claude/projects/`) and Antigravity (its brain folder) keep transcripts on disk. Twice the
  same day a session stated an absence it had not searched (R1's probe tiers "never planned"; R2 "never measured"),
  and LR1's "look it up just in time" (`steps.jit_lines`) was only a printed hint, for the orchestrator, over today's
  posts and comments.
- **The chat log, a new output of `usage.py` (no new hook, rule 3; no model call, zero tokens):** at each Stop,
  `usage.py` already reads the session's transcript and commits to `kit-usage`. It also writes the conversation:
  the owner's messages verbatim and the assistant's text to the owner verbatim; tool calls and their results left out
  (git keeps what they changed). One file per session (`chats/<date>-<session>.md`, on `kit-usage` or under
  `.board/chats/`: the step decides by size), through the same secret scan that guards commits. No summary: a summary
  needs the model.
- **`kit.py find <words>`:** one search over the board's posts and comments (current and in git history, comments by
  their text, not only their post's id), every branch's commits and unmerged branches, the plan and `docs/`, the
  code, the chat logs, and on the CLI the runtime's own transcript folders. It prints the matching lines with where
  each came from, and the list of places it searched. `steps.jit_lines` points at it instead of `kit.py search`.
- **The owner's rule, recorded in the ledger with his words:** before stating that something is absent ("never",
  "nothing", "no step"), search everywhere and name the places searched; otherwise say "not found in …". It applies
  to every session and to every subagent's report passed on. Its check: the review flags a claim of absence in a post
  or report that names no search.
- **The orchestrator answers the owner only from a fresh read (audit 2, #12):** today it survives only in agy's
  `board_reply`; every runtime's reply path reads the board (and `kit.py find` for what he refers to) before it
  answers him, the same rule as LR1's, enforced where the reply is written.
- **The end-of-turn reminder (inside the existing Stop path):** when an owner message of the turn reads as a decision
  or a rule and no comment, ledger entry or post written in the turn quotes it, one line says so.
- **Usage read across sessions:** the memory routing that runs at each Done (`kit-route`) also reads
  `usage.py show --commands` and the waste and loop notices from `observe.jsonl`, and proposes a kit command or a
  ledger entry for any command or waste repeated in 3+ sessions. Today the data is recorded and nothing reads it.
- **Sessions without hooks get the hooks' jobs as steps (owner, 2026-12-08).** Every automatic job a hook does
  (the session record and chat log, the capability probe, the save at the end, the loop and waste notices) becomes a
  step in what a hookless session is given: the "Link for AI" page (`board_server._render_share_brief`) and the
  templates for `hooks: False` platforms. The form follows the capabilities, never the platform's name:
  - a shell and a clone: commands (`kit.py start` at the beginning, which runs the probe (P3.2b, P3.4e); an end
    command that saves and sends the session record);
  - HTTP only: one POST of the session record to the card's submit address (`mode: "session_record"`);
  - neither: the session record inside the Markdown block the owner pastes back.
  **Absent hooks are detected, never assumed (owner, 2026-12-08).** A hook that does not run cannot say so, and a
  profile's `hooks: True` does not prove this session's hooks loaded (two repos attached, a runtime that loads one
  project's settings, a session older than a hook). Each hook event writes a marker in `session_dir(sid)`
  (SessionStart, the first UserPromptSubmit, Stop); every kit command that runs anyway (`start`, `resume`, `done`,
  `board_cli`, `probe`) checks them once a session. A missing SessionStart marker, or events that fire without it
  (this session, 2026-12-08: Stop wrote its usage row, SessionStart predates P3.4e, no `observed.json`), means:
  run tier 1 there, record the mismatch (`hooks` declared True, observed none or partial, which events), and print
  the hookless steps above once.
  A hook reads a transcript for free; a hookless session must write its record, which costs output tokens, so the
  record holds only what is small and matters: the owner's messages verbatim, the decisions, the result, and the
  token count if the platform shows it; never its own long replies. The board files the record with the chat logs,
  so `kit.py find` reaches it.
- **Tests (each fails without its change):** the log holds the owner's words and the replies and no tool output; a
  planted secret is removed; `find` finds a comment filed under another id, a commit on an unmerged branch and a
  chat-log line, and lists where it looked; the reminder fires on an unquoted decision and not on a quoted one; the
  routing proposes from a repeated command.
- **Accept:** on the web, a later session finds a phrase from an earlier session's chat with one `kit.py find` call.

- **Delivered, part 1 (2026-12-09, Claude Code; commit `db9f84250`):**
  - **The chat log:** `usage.py` at Stop writes `.kit/run/chats/<date>-<session>.md` (the owner's messages and the
    assistant's text, verbatim; tool calls, results, reminders and other sessions' messages left out; secrets removed
    with `landing.VALUES`, the shapes that guard a commit); `usage.py push` carries the chats to the `kit-usage` branch
    under `chats/` (decided by size: never on the trunk). Config `kit.usage.chats: false` turns it off.
  - **`kit.py find <words>`** (`kitcore/find.py`): the board now (`board-mirror`) and its history (`git log -S`, so a
    comment rewritten or filed under another id still matches by its text), every branch's commit messages, the
    unmerged branches' files, `docs/`, the code, the chat logs (`kit-usage` and `.kit/run/chats/`), and
    `~/.claude/projects` / `~/.gemini/antigravity/brain` when present; it prints each line with its place and the list
    of places searched, and "not found in ..." when empty. 7 s on this repo (99 unmerged branches). `steps.jit_lines`
    points at it.
  - **The owner's rule, R20** (`ledger observe`, kind rule), enforced by the review: `review.absence_claims` flags a
    sentence of a post that claims an absence and names no search; `review_brief` lists them as findings. His exact
    words are not on the board (searched with `kit.py find` and `git grep` over `origin/board-mirror` comments): the
    entry has no `quote`. **For the owner:** his words, to add as R20's quote. (R19 is `origin/bl1`'s breach rule,
    ported in P4.1c: R20 avoids the clash.)
  - **The end-of-turn reminder:** `save_on_stop.unquoted_decision` (inside the existing Stop note, never a block):
    when his last message reads as a decision or a rule and no tool call of the turn quotes a sentence of it.
  - **Usage read across sessions:** `distil.usage_lines`, in the orchestrator's "Memory: what the flow asks": a run of
    kit commands repeated in 3+ sessions (`usage.repeated_sequences` on the `kit-usage` rows) wants a kit command or a
    ledger entry (replaces `kit-route`'s reading of it, which P4.1 deleted). Plain shell runs (`grep -> sed`, 162
    sessions) are left out.
  - **Tests:** `tests/test_p41b_find_chats.py` (7; each fails without its change). Rewritten: `test_lr1_lean_resume`
    (the just-in-time line names `find`). Scoped, pass: p41b, usage, save_on_stop, review, rv1, cl28, commands, index,
    steps, resume, distil, boundaries, kit_copies, kit_pieces, p31e_reach, memory_checks, lr1.
    `tests/test_g2_goal_review.py` is red on main (the runner reran it alone there twice); P4.2 deletes it.
  - **Left for part 2 (next session):** the orchestrator answers the owner only from a fresh read on every runtime's
    reply path (today only agy's `board_reply`); the hookless sessions' steps (the "Link for AI" page and the
    `hooks: False` templates) and the hook markers in `session_dir(sid)` checked by `start`/`resume`/`done`/`board_cli`/
    `probe`; the Accept check on the web (a later session finds a phrase of an earlier one's chat with one `find`).

- **Delivered, part 2 (2026-12-09, Claude Code session 2; commit `ec6303781`):**
  - **Hook marks:** each hook event (SessionStart and the first UserPromptSubmit in `stage_gate`, Stop in
    `save_on_stop`) marks `session_dir(sid)/hooks.json` (`probe.mark_hook`). `kit.py start`/`resume`/`done`/`probe` and
    `board_cli` check them once a session (`probe.hook_check`, sid from `CLAUDE_CODE_SESSION_ID`/`KIT_SESSION_ID`; no
    id, no check): no SessionStart mark runs tier 1 there, writes the events seen into `observed.json` (`hook_events`)
    with the `hooks` mismatch, and prints the hookless steps once, on stderr. Not a hook, a gate or a `done` check.
  - **The fresh read, on every reply path:** `kit.py resume`, `start`, `artifact read` and `board_cli.py inbox` (the
    Arena flow's read, added in P4.4 when `test_arena_out_of_box` caught it) stamp the read
    (`common.stamp_read`); `board_cli.py reply`, `comments reply` (agy's `board_reply` runs it) and `kit.py artifact
    post` refuse an orchestrator's on a read older than `kit.brief.max_age_min` (`common.stale_read`). Deleted: the
    MCP server's own copy (`_brief_refusal`, `_stamp_brief`) and `stage_gate`'s PostToolUse stamp.
  - **Hookless steps:** the "Link for AI" page has a "Your session record" section by capability (shell and clone /
    HTTP only / neither); a `"mode": "session_record"` submission is filed as a comment of that kind (`kit.py find`
    reaches it through the board). The `launcher=self` orchestrator template names the steps. `usage.py self`
    (`end_session.py` runs it) writes the chat log too, so a hookless shell session's chat is saved at its end.
  - **Accept, on the web:** this session found a line of session 1's chat (`kit-usage:chats/2026-12-09-d3e49c64...md`,
    "deciding which commands the plan lists for deletion") with one `kit.py find` call, in 0.9 s.
  - **Tests:** `tests/test_p41b_hooks_reply.py` (6, new), `test_access` Guests (new case: the brief's steps, the
    `session_record` filing). Rewritten with their moved mechanism: `test_cl30_kit_scripts` Gap5 (board_reply goes
    through board_cli), `test_stage_gate` (its stamp test deleted with the stamp; the new test proves `resume`
    stamps), `test_m16_orchestrator_errors` I6 (the orchestrator reads first). Scoped, pass: p41b_hooks, access, cl30,
    stage_gate, m16, probe, usage, save_on_stop, mcp, kit_copies, p41b, hooks, of1, p34e, p41c.

#### P4.1c R19: every breach logged from the transcript (audit 2, #8)
- Source: `docs/cleanup/audit2-summary.md` (owner, 2026-12-08: "We need all the misses"). The owner's rule R19 lives only on `origin/bl1`; `kit/breach.py` (604 lines) never merged, and "failures
  recorded" logs only refusals. Port it onto `usage.py`'s Stop read (no new hook): each breach of a rule the session
  was given, found in the transcript, logged with its rule; R19's ledger entry pointed at it, its `design_breaks`
  proving it.
- **Delivered (2026-12-09, Claude Code session 2; commit after `ec6303781`):** in the simpler form of the simplicity
  review: `usage.breaches()` matches three breaches in the transcript `usage.py` already reads at Stop, each with its
  rule: a suite rerun on the same suites with nothing changed, a test file run 3 times with nothing changed, a run
  killed at its timeout (BL1's measured thresholds). They go in the session's row (`breaches`), which the kit-usage
  branch keeps; nothing is printed into the session. Not ported, on purpose: BL1's detectors that need board facts
  (pieces, comments, claims, intent timing) and its redo rows; the owner's corrections and full runs are already
  logged by the observe hook. A Claude Code transcript only (agy's has no tool results to match). 0 breaches on this
  session's own transcript (one false match on two different suites was fixed before the commit).
  - **Ledger:** the owner's BL1 rule is **R21** (`origin/bl1` called it R19; that id was never merged, and the ledger
    gives the next free id). `enforced_by` names the test and `usage.py#def breaches(`. It carries **no `quote`** yet
    (commit `657691b30`): a quoted rule whose check is not on `origin/main` reads as "said once, no check" and turns
    `test_em2_ledger_checks` red. **Left, after the merge:** add his words as R21's `quote` ("What happened to the part
    about killing, gagging, chaining up any agent that makes a fucking mistake? / Delete your fucking useless hook and
    do a proper work ... I should never have to come into your fucking chat to write anything", `origin/bl1`'s R19),
    then prove its design (it needs the test on `origin/main`): `python3 -I .kit/kit.py ledger
    design "every breach is logged" --post bl1-every-breach-a-part-or-the-orchestrator --check
    "test:tests/test_p41c_breaches.py::Breaches" --breaks "sed -i 's/^    found = breaches(transcript)
    /    found = [] and breaches(transcript) /' scripts/usage.py .kit/usage.py"`.
  - **Tests:** `tests/test_p41c_breaches.py` (3). Scoped, pass: p41c, usage.

#### P4.1d The board page shows what waits on the owner again (audit 2 round 2, R1, R5)
- Source: `docs/cleanup/audit2-round2-code.md` / `audit2-round2-records.md` (owner, 2026-12-08). V1b-1 removed the home's "Waiting for you" card as "hidden"; it was shown whenever items existed, and the owner
  had asked to have it back (BD8: "Revert the waiting for you change"). An item no dashboard row claims is now shown
  nowhere. Restore the card (items no row claims at least). Restore the highlight of "For you:", "My suggestion:",
  "What I would choose", "Proposal", "What you do" paragraphs (`.kit-callout`; the CSS is still there). Page tests
  and a phone render, per the page rules.
- **Delivered (2026-12-09, Claude Code session 2, authored here because the owner asked for the whole phase; commit
  `c5d821352`):** the card is back as BD8 had it (above "Where we are", every item one sentence, a tap opens its post;
  so an item no row claims is shown); `renderBody` gives `.kit-callout` to a paragraph starting "For you", "My
  suggestion", "What I would choose", "Proposal" or "What you do", in posts and comments. `strings.en.json`
  regenerated (one string). **Tests:** `kit/board/test_page_ux.js`, at 390 px with touch and at 1300 px: the card shows
  an unclaimed item on screen and uncut, a tap opens its post, its "For you:" paragraph is highlighted (4 checks fail
  on the page before the commit, 0 after). Scoped, pass: page_ux, page_layout (phone and desktop: no text off screen
  or cut), page_speed, test_strings.

#### P4.2 Scripts and meta-test pruning
- **Archive to `scripts/archive/`** (not installed, not run):
  - `closing_audit.py`, `kit_mutations.py`, `loop_replay.py`, `mirror_holes.py`, `token_probe.py`, `what_fills.py`
  - `ledger_em2_consolidate.py`, `limits_audit.py`, `measure_limits.py`
  - `review/g2_goal_tests.py`
- **Delete** `test_ms1_measured_limits` and `test_g2_goal_review`. Delete the `kit.py red` command and `canary.py`'s
  test-runner coupling, if any is left. The CN1 batch helper (`kit.py batch`, `canary.run_batch`) stays.
- `usage.py` stays passive.
- **Delivered (2026-12-09, Claude Code session 2, authored here because the owner asked for the whole phase; commit
  `736205b32`):** the nine scripts are in `scripts/archive/` (their `ROOT` fixed for the deeper folder, and
  `loop_replay.py`'s, archived earlier with the same bug); `tests/test_ms1_measured_limits.py` and
  `tests/test_g2_goal_review.py` deleted with their scripts' runs (no ledger entry named them: `ledger check` before and
  after); `kit.py red` deleted (parser, dispatch, index line; resume still closes an old red step whose suite passed on
  main). `canary.py`: no test-runner coupling left (searched `scripts/canary.py`: only its docstring names a test run).
  Tests that read an archived script import it from `scripts/archive/` (cl60, em2, g2f, cu1, dy1, boundaries,
  `scripts/test_survey_scripts.py`). Scoped, pass: cl60, em2, g2f, dy1, boundaries, survey, index, commands, cl85, rm1,
  kit_copies, kit_pieces, p31e_reach. **Red on main, not this change's:** `tests/test_cu1_one_pass.py` (the runner
  reran it on main and it fails there too; it fails the same way here).

#### P4.3 `install.py` migration + a Harmonize dry run (Antigravity)
- `--update` on a consumer:
  - puts `kitcore/`, the 5 hooks and the 4 templates in place;
  - removes `RETIRED` files that are unchanged (and reports `KEPT` ones);
  - rewrites the settings and `.agents/hooks.json` blocks;
  - migrates config: `kit.artifact.primary` is set from `_index`; `kit.wip` and `kit.red.auto_step` are removed.
- Dry run on a scratch clone of Harmonize, then WHAT-NOT-TO-BREAK § 5 (rebuild the page, the offline JS checks).
  Republish only after the owner says so.

- **Delivered (2026-12-09, Claude Code session 2, authored here because the owner asked for the whole phase; commit
  `0ea12376a`):**
  - **The migration:** `install.migrate_config` (run by every `load_config`, so by `--update`): `kit.wip` and
    `kit.red.auto_step` removed (each said in one line; a second update says nothing); `kit.artifact.primary` set from
    the board's own `_index` (its copy in `.kit/run/artifact/index.json`) when an Artifact board's project had none,
    never guessed without it. `landing.save` no longer reads `kit.wip` (the Stop backup always runs, as P2.3 planned);
    `launch.CONFIG_MODES` drops it. **For the owner:** this repo's own `.kit/config.json` lost its `"wip": "off"` (rule
    7's stopgap from Phase 0) by the same migration, so its sessions' Stop now pushes `wip/<branch>` backups again;
    to stop that, the code would need the setting back.
  - **The rest of `--update`** was already there (checked on Harmonize, below): `kitcore/`, the 5 hooks, the 4 role
    templates, `RETIRED` files removed when unchanged and `KEPT` otherwise, the settings and `.agents/hooks.json` blocks.
  - **Harmonize** (`anlonlt/harmonize` at `0d020ef`, a shallow scratch clone in this session, never pushed): the dry
    run wrote nothing and listed the changes; the real run on the clone exited 0: `kitcore/` and the 5 hooks put in
    both runtimes' folders, the 4 role templates rendered, 25 retired files removed (24 hooks and the kit-cards agent),
    0 files KEPT, 4 of its own hooks named as shadowing a kit hook (CL61's refusal, as before). WHAT-NOT-TO-BREAK § 5:
    `docs/board/harmonize-board.html` rebuilt, `test_artifact_page.js` and `test_artifact_repos.js` pass on it (no
    errors). Its config had no `kit.wip`, `kit.red` or `kit.artifact`: the migration changed nothing there.
    **Not done, the owner's call:** republishing its page and pushing Harmonize. **Decided** (owner, 2026-12-09: "go ahead"): done in the order
    WHAT-NOT-TO-BREAK § 5 sets; see the decisions block under Phase 4's hand-overs.
  - **Tests:** `tests/test_p43_migrate.py` (3, new; fail without `migrate_config`). With the switch deleted:
    `test_sw1`'s wip probe; `test_landing`'s save test now proves an old `"off"` is ignored. Scoped, pass: p43,
    test_landing, sw1, save_on_stop, cl55, test_install (and bd11), kit_copies.

#### P4.4 Final measurement and docs
- Run `cleanup_metrics.py`, compare with the baseline, and append to `metrics.jsonl`.
- Rewrite `docs/KIT-SCRIPTS.md`, `docs/WHAT-NOT-TO-BREAK.md` (new module names) and `AGENTS.md` (the `kitcore` layout,
  the lints).

- **Delivered (2026-12-09, Claude Code session 2):**
  - **Measure** (`python3 scripts/cleanup_metrics.py` at `0ea12376a`, appended to `docs/cleanup/metrics.jsonl`),
    baseline `05e7ddea` (2026-12-06) → now: hook scripts 22 → 6, hook rows 45 → 14, `done` checks 18 → 11, status
    functions 27 → 14, templates 24 → 9, `kit.py` lines 18037 → 194 (kitcore 0 → 27177: the code moved into modules
    and grew; total 18037 → 27371), resume bytes orchestrator 43384 → 1369 (clerk 3545 → 1369, part 234 → 1369,
    review 181 → 1369: one brief size for every role), open red posts 10 → 5, tests 194 → 222, the fixed test run
    7.06 s → 1.7 s. Since Phase 4 began (`b8a5d685f`, 2026-12-08): hook rows 16 → 14, tests 195 → 222.
  - **Docs:** `docs/KIT-SCRIPTS.md` rewritten for today (where the code lives, the five hooks and their events,
    kitcore's modules by group, the rules held in code; CL30's record stays in git, named in its head);
    `docs/WHAT-NOT-TO-BREAK.md` (the kitcore names of the load-bearing functions, the clerk template's new path, the
    deleted `test_artifact_mode.py` dropped, the migration); `AGENTS.md` (items 3 and 4: the kitcore layout and the
    lints B1–B5).
  - **Fix found here:** `board_cli.py inbox` stamps the fresh read (`test_arena_out_of_box` replied as the
    orchestrator after `inbox` and was refused by P4.1b's check). Scoped, pass: p41b_hooks, m16, cl30, sw1,
    templates_render, intent_first, install_permissions, memory_replace, ts1, p31g.

- **Antigravity's recheck, 2026-12-09 (`agy`, at `08bccc6b6`): the 5 regressions verified fixed** (`p38_trials` 12/12,
  `stage_gate` 24/24, `start_and_readonly_resume` 12/12, `p31g_long_calls` 11/11 on native `agy`, `p41b_find_chats`
  7/7 with a live `find` reaching `~/.gemini/antigravity-cli/brain`, `kit_pieces` 14/14, `landing` 57/57, `ledger check`
  ok). Its open notes: P3.4e on `agy_web` and a second `web` session; `origin/main`'s V7 commit merged in (rule 5, done
  after it). After `08bccc6b6`: `6ac4675ff` (cu1), `279556ee6` (post_gate), `77404f4fd` (caps no longer fail), `bbbc3e5d0` (sparse
  refusal), `b41bdadd1` (em5 follows P4.1 step 5): none is runtime-dependent, so by rule 6 (as rewritten 2026-12-09)
  they land on their green suites. The lessons fold (PR #7) changes a hook and install: Antigravity verifies it first.
- **Hand-over, 2026-12-10 (Claude Code `cli`, session `6ca9b8e3`), by commands, never a list that goes stale** (owner:
  "any handovers and resumes could 100% rely on commands, not external documents"). A fresh session: a worktree of
  `origin/main`, `python3 -I .kit/kit.py resume --role orchestrator`; the cleanup's own state, until H1 puts it in
  `resume`: `python3 -I scripts/gh_pr.py list` (the open PRs, each naming its plan rows and what it waits on) and this
  plan's status table (§ 0.3, rows not `done`). Antigravity is away: rule 6's verifier is an independent `web` session
  (its prompt: rule 6). His two open decisions (revoke the GitHub token he pasted in an Antigravity chat; whether PR #11's earlier commits, holding Harmonize's keys, may stay in a public PR's history) are posted as question posts (`kit.py ask`) by the next orchestrator, which starts with the board up (`./.kit/up`): no board ran on this computer on 2026-12-10, so `resume` does not list them yet (H2 would have stopped this hand-over on it).
  Off GitHub: Harmonize's full carte runs (`/home/anon/carte-ab-2026-12-09-harmonize-full/`).
- **W1 The owner's view without the page** (owner, 2026-12-10: "how could a user know then what resume and everything
  tells its agent, and whats next as a job, train, etc."). Today every view meant for him is the page; the commands
  are the agent's (`resume --brief`, `trains list` prints JSON, `queue --for owner` only what waits on him). One
  command, `kit.py status` (none exists: `what` and `status` are not commands), prints in his words and the 5 states
  (DESIGN-PRINCIPLES § 12): what waits on him (with its default and when it applies), what runs (step, stage, items
  n of m), what is next per goal, the last landings and verdicts; `--agent` prints what a session of a role reads
  first (the brief), so he sees what his agents are told. The lead answers "where are we?" with it, in chat, on every
  runtime; the phone push (notify) carries its lines, not only a link. Same data as the page's Home (V1's fields), so
  page and command never disagree. Tests: a fixture board prints each state's line; a question shows its default
  and due time; under 40 lines on the live board.
- **W2 Headless and mixed setups** (owner, 2026-12-10: "use a cli as a runner, and claude code web as lead, or the
  opposite, or use the antigravity app as a lead, or as a runner, without always being able or wanting to open up the
  board's page ... never opening board, but everything syncing anyways"). What exists: the roles (lead, part, runner,
  consultant, clerk); the leader lease (a CLI or `agy` lead holds it, a web lead is subordinate while it does, `agy_web`
  is worker only); the board's data in git (`board-mirror`), reads and post/comment writes falling back to the git
  copy when no server answers (CL16), except `done`'s proof gate, which needs the board server. What is missing:
  (1) the clerk is one project-wide switch (`kit.parts.clerk`), but its need is not a platform's: it is where the
  owner talks: board comments need a clerk to carry them to the lead; talking to the lead in chat needs none. The
  setting becomes `kit.owner_talks: chat | board`, and `up`, `install` and the lead's template follow it (PR #12's A1f
  part 2, "the orchestrator refuses to run without a confirmed clerk", holds only under `board`); (2) the
  board server starts without its page or a CLI (`./.kit/up --headless`), so `done`'s gate is there for a lead that
  never opens the page; (3) a matrix test of the combinations he named (lead web + runner CLI, lead CLI + runner web,
  lead `agy` app, runner `agy`), each landing one fixture step through git with no page opened (P3.4e's matrix, made
  real); (4) the 10 real steps of Phase 5's gate run in his own way of working: chat with the lead, no clerk, no page.
- **W3 The least technical user** (owner, 2026-12-10, brainstorming: "the idea should always be for the least
  technically inclined to be able to use board ... integrated to stuff like the one word launch ... automatically saved
  preferences on how a user likes to work on each platform ... on cli, print in a separate terminal window a colored,
  simplified version of board, kind of using the same stuff as the install's visual interactive buttons ... viewing
  only the necessary information to work on stuff and keep track ... basically tokenless. On claude web, and in app, if
  the user decides not to use the board, then it would be almost tokenless printed information as agent replies").
  Principle (a check for every W step): nothing he must remember; every view and choice is reached from the one-word
  launch (`install_cmd`'s `~/.local/bin/<cmd>`) or said by the lead in chat.
  - **His ways, remembered per platform:** `~/.config/board-kit/prefs.json` (machine-level, beside the board token,
    D3), keyed by platform: where he talks (`chat` | `board`, W2), which view (`page` | `terminal` | `chat` | `none`),
    the clerk (derived: on only where he talks on the board). Asked once, by the installer's wizard
    (`scripts/twrp_wizard.py`) or the lead's first turn on a new platform; changed by saying so ("I'll use the page
    again"), the lead writing it; never asked twice.
  - **The view is the board's own page, simple first** (decided 2026-12-10 after his questions: "would a simplified,
    artifact in claude code web, and a local host page in app, be the better design (but then might as well show the
    whole board at that point"): the page reads the board itself, so it costs no model token and stays beside the chat
    with no scrolling; Phase V's Home is that simple view (what waits on him, what runs; the rest folded, DESIGN-PRINCIPLES
    § 4). On the web it is the Artifact; on a computer the board server's page. No second view is kept.
  - **Until Phase V, and whenever he works in chat:** the lead shows only what changed since he last looked (W1's
    `status --since-last`), and every decision waiting on him goes through the runtime's question tool
    (`AskUserQuestion`; `ask_question` on `agy`): each with its default as the recommended option, "launch the ready
    steps" as a multi-select; N1 files each on the board, so nothing lives only in the chat. Same cost as typing (a
    lead's turn either way), no clerk, no page. A part in the background never asks this way (N1 makes it a post).
  - **A question never blocks** (owner, 2026-12-10: "a way to exit the question tool after a timeout ... and turn it into
    a board post before proceeding with whatever doesn't depend on that question, so that work doesn't suddenly become
    stuck because everyone is waiting on the lead, who's waiting itself on the user"). The question tool has no timeout
    to set: the board's own Default is the timeout (§ 12: it applies by itself at its due time). (1) Every question is
    first a post with its default and due time (N1), so the decision exists without the dialog. (2) The dialog opens
    only when he is there: the hook that mirrors the tool (`task_sync`'s PreToolUse, no new hook) refuses it in a
    background session or when he has not written in the last minutes (`kit.ask.present_min`, measured), answering
    "filed as post <id>, default <x> at <time>: carry on with what does not depend on it". (3) Before asking, the lead
    launches everything that does not depend on the answer; parts run in their own sessions and never wait on its
    dialog. (4) At the due time the default applies on the board, and the lead reads it at its next turn.
  - **The task list is the front page everywhere** (owner, 2026-12-10: "the terminal view could also be the task list
    as front page in chat? then, there's no need for a cli specific thing. and everything works everywhere"). Claude
    Code keeps a session's task list in view beside its chat in the terminal, on the web and in the Claude app; `agy`
    shows `update_steps` in its panel. No CLI-only view is built. The lead's list already holds one task per job,
    synced to the board (`task_sync`): pending, in progress, completed say what runs and what is next. It adds one task
    per decision waiting on him, a pointer: subject "Your call: <the question, a few words> · default <x> at <time>";
    the whole question and its options in the task's `description` (the list shows a task's `subject`, and its
    `activeForm` while in progress, as far as known: measured), in the question tool's dialog when he is there (the
    only place its options are buttons), and on its board post (the record); ticked when he answers or the default
    applies; `metadata: {view: "owner"}` so `task_sync` makes no step of it (as V1a's stage tasks). Filled from W1's
    `kit.py status`, a few short tool calls. **Measured first** (as A1 measured the store): that the list stays in view
    on the phone in the Claude app, how many items show before it folds, and whether a task's description is shown.
    **Measured (2026-12-10, the owner's phone, Claude Android app 1.261205.13; PR #12's session, a test list of 14
    numbered tasks: 2 completed, 1 in progress with an `activeForm`, 2 "Your call" pointers, 9 pending):**
    - **Not in view.** The list sits three taps deep, inside the chat's tool summary: "used N tools", then "updated
      todos", then "all tasks". It opens as a slide-up drawer that closes again when he closes it. The front-page
      premise ("in view beside its chat ... in the Claude app") does not hold on the phone.
    - **12 items** show with the drawer fully open, about half of the list half-open: the same 12 as `agy`'s window.
    - **The description shows after a tap** on the task: a "Your call" pointer's whole question is one tap away.
    - **An in-progress task shows its `subject`, not its `activeForm`:** the title must say it all.
    - **The question tool's dialog worked on the phone:** 4 questions answered in one dialog, each typed as free text
      (its "Other" field), not by the buttons.
    - Consequence for W3: on the phone the task list is a drawer he opens, not a front page. **The Artifact is no
      page beside the chat either** (the owner, 2026-12-10: "the artifact is a separate full screen thing, so it
      doesn't stay in view either"). On the phone, only the chat stays in view. So what waits on him arrives in the
      chat: the question tool's dialog when he is there, and otherwise the lead's few lines of W1's
      `status --since-last` and the phone notification (notify). The board's posts are the record; the task list and
      the page are where he goes to look.
    - **The task list is kept everywhere** (the owner, 2026-12-10: "the tasklist is still good hygiene, and Claude code
      web in browser shows the tasklist, so it should be kept"). In the browser it shows beside the chat; on the
      phone it is the drawer. It is never the only place a decision waits.
    - **Where he is, per message** (measured 2026-12-10). Each of his messages carries `client_platform` in the
      session's own event log (`list_events` on itself, claude-code-remote): `android` from the Claude app,
      `web_claude_ai` from a browser. Seen: three messages, 05:23 and 05:25 `android`, 05:27 `web_claude_ai`. It is per
      message: the session's `origin` stays where it was started. Use: the lead reads his last message's client.
      - `android`: the decision and its default come in the chat (the question tool), since only the chat stays in
        view; the task list is a drawer.
      - `web_claude_ai`: the task list beside the chat shows it too.
      - Still to see: the iPhone app's and the desktop app's values.
      - He says the chat route holds only in the Android app (and maybe iPhone, not tested).
    - **The browser, measured (2026-12-10, Claude Code web in a browser, `client_platform: web_claude_ai`):**

      | | Browser | Android app |
      |---|---|---|
      | In view with no click | **yes**, below the chat | no: a drawer three taps deep |
      | Items shown | a **sliding window**: the 2 previous tasks, the current one, then the rest (of 14, it showed 3 to 14) | 12 with the drawer fully open |
      | Description | **not shown** | after a tap |
      | Title length | **whole, even at 200 characters**, wrapped over several lines | (not measured) |
      | Running task | its **`subject`**; the `activeForm` is not shown | its `subject` |

      Consequence: in the browser the list is a front page, but only its titles are read. A "Your call" task carries
      the whole question, its options and its default **in its subject**; the description is for the agent. The
      `activeForm` adds nothing he sees; the subject says it all. Still to measure: the web in a desktop browser, and
      the Claude Code CLI.
    - **Second probe, same phone (2026-12-10):** 5 tasks, one in progress.
      - With the turn held open by a wait, nothing showed in the chat, and leaving the conversation stopped the
        turn (the wait was killed, "stopped by the user or by the app").
      - With 3 minutes of real work (four suites run, tasks ticked between them) while he watched, the list still
        showed only in the tool-summary drawer.
      - He has seen it in the chat before; the cause is not found (another surface, or a session using the older
        to-do tool: to measure there).
      - A rendered page (`SendUserFile`, `display: render`) behaves like the drawer: a tap opens it full screen, and
        it is a snapshot that must be sent again at every change.
  - **On `agy`, a sliding window, not a cap** (owner, 2026-12-10): `update_steps` holds at most 12 items, so it shows
    the tasks in progress and the next ones up to 12; each completed task frees a place for the next. The whole list
    is a markdown file in its artifacts panel, rewritten as tasks are checked off, if that panel shows a file a script
    writes and refreshes with no model call (measured when Antigravity is back); else the window alone.
  - **The Antigravity app's artifact panel** (plans and walkthroughs shown beside its chat): whether a file a script
    writes shows there and refreshes with no model call is measured when Antigravity is back; if so, it is that
    platform's scroll-free view.
  - **Tests:** prefs per platform written once and read by `up` and the lead's template; the lead's question
    tool call lists each waiting decision with its default first; a "Your call" task makes no step; `status --since-last` on an
    unchanged board prints one line; a new platform's first turn asks the view once.
- **G1 Any session's first write to a kit file names the suites that guard it** (PR #12's A1 session, 2026-12-10: "a
  session that is not a part edits `kit/` with no guard"; `stage_gate.py` lets a non-part's edit through, and this
  `cli` session edited `kit/` all day the same way). At the first write a session makes to a file under `kit/`,
  `scripts/` or `install.py`, `stage_gate`'s PreToolUse (no new hook) prints once the suites that reach it
  (`run_all_tests.py`'s own selection, N6's static fallback in a fresh clone), and the run line to use; never a block
  (R21: logged, a breach when the session lands without having run them). M1's trigger table holds it.
- **H1 `resume` shows the cleanup's own state** (2026-12-10): cleanup PRs have no board post (rule 7), so `resume` never
  showed them, and a session wrote its hand-over as a document, stale the moment a PR moved. `resume` reads, in git
  only (L1: no second record to check, `kit.py find` stays whole), the branches on origin not yet on the trunk (each
  with its last commit's title and date) and the status table's rows not `done`, one line each, in its "Work not on
  the trunk yet" section; `--brief` counts them. Tests: a fixture with two unlanded branches and three open rows prints
  five lines; a landed branch is not listed.
- **L1 The trunk moves only through `kit.py land`** (the owner, 2026-12-10: "isn't this just offloading stuff from board
  to GitHub? ... we've now added a new place agents need to check"; "shouldn't it be done instead of planned").
  - **What PRs gave, measured on #9-#15:** a gate on a branch, not on the merged tree. #14 passed its own gate and
    failed once merged with the current main (PR #7's lessons in the ledger, a count). The merged-tree gate that
    found it is `land`'s own (`suites_gate`). What they cost: findings in PR comments that `find` and `resume` never
    read, and finished work waiting a day for a hand merge.
  - **Built (PR #12's branch):**
    - `kit.py land --branch <b> [--verified-by <link>] [--title T]` (`kitcore/landing.py` `land_branch`). It merges
      on the trunk as it is now, runs `suites_gate` (the runner's own selection on the merged tree; a red on the trunk
      stops it, as for a step), and pushes once, never forced.
    - A branch touching `RUNTIME_PATHS` (hooks, `hook.py`, `handover.py`, `platform.py`, `probe.py`, `install.py`, the
      board page, the Artifact page, `up`, `.claude/settings.json`) is refused without `--verified-by` (rule 6).
    - The merge commit carries the gate's SUMMARY and the verdict.
    - The guard (`guard_rules.trunk_push`, `pr_merge`) refuses an agent's push to the trunk (a refspec to it,
      `--all`/`--mirror`, a bare push from it) and a PR merged by hand (`gh pr merge`, `gh api .../pulls/N/merge` or
      `/ccr/auto_merge`, `gh_pr.py merge`). `land` pushes from its own process, so it passes.
    - Tests: `tests/test_l1_land_only.py` (8).
  - **Still to do:** a post for work with no post, so the board shows it as Done (today the merge commit is the
    record); `gh_pr.py merge` retired or kept only for the owner's own use.
- **H2 A hand-over reads what its successor will read** (owner, 2026-12-10: "should any handoff automatically run
  resume to check what the session that succeeds it gets the right information?"). `handover.py`, before it stops the
  session, runs `resume --brief` and `resume` for the role and checks: both exit 0; the brief is under BRIEF_BYTES and
  the full read under what a session gets inline (TOOL_OUTPUT_FITS_CHARS); the owner's rules a role needs are in the
  brief (M1); everything the session holds open appears in it: its tasks not completed, its branches not on the
  trunk, its open PRs, its unanswered questions to the owner. A gap is said and the hand-over stops until it is fixed
  (D6) or put on the board, where `resume` shows it. On 2026-12-10 this would have caught at once that the brief held
  none of his rules and the full read printed them past the cut. Also: `handover.py`'s docstring drops
  `state/orchestrator.md` (CL28: memory holds only what no post holds). Tests: a fixture session with an open task
  the board lacks is stopped and names it; one whose brief is over 3,000 bytes is stopped; a clean one hands over.
- **The owner's decisions on the plan's open points, 2026-12-09 ("go ahead" on Claude Code's recommendations, `cli`):**
  1. **Harmonize (P4.3): update it.** Done on branch `kit-update-2026-12-09` of `anlonlt/harmonize` (`340c1f9e`, kit at
     `77404f4fd`): 77 written, 35 updated, 25 retired removed; `.gitattributes` keeps the project's `merge=union` lines;
     `test_artifact_page.js` and `test_artifact_repos.js` pass on the page. **Left, in § 5's order:** after this branch
     merges into main, rerun `install.py <harmonize> --update` from main, then the page's republish by a Claude Code web
     session (agent `board-publish`; a local session never touches the Artifact), then merge Harmonize's branch.
     Found on the way: `~/harmonize` is a sparse checkout (1,044 of 2,827 files off disk), so an install there wrote a
     hidden `.gitattributes` anew; `install.py` now refuses a sparse checkout (`bbbc3e5d0`, `tests/test_install_sparse.py`).
  2. **`kit.wip` gone from this repo's config (P4.3): accepted.** Stop pushes `wip/<branch>` backups again (goal 3).
  3. **P4.1's questions:** `kit.py acted` stays; `lesson`/`lessons` fold into the ledger with aliases (goal 5: one memory
     store; branch `fold/lessons-into-ledger`); `ledger.py` is not split for its size (R18); no `principles.md` seed.
  4. **`ls3`: dropped.**
  5. **R20's quote:** not found in the board, its history, every branch, the plan and docs, the `kit-usage` chat logs
     (from 2026-12-09), this machine's Claude Code transcripts and Antigravity CLI's prompts (none on 2026-12-08): the
     words were said in a Claude Code web session before chat logs were kept. R20 stays without a quote unless he says
     them again.
  6. **V0's two choices:** § 12's motion; Cmd+K / Esc stay.
  7. **Limits (R18):** the 200-line `kit.py` and 900-line module caps had no measurement and no owner signal: they no
     longer fail a run (`77404f4fd`; B8 struck); `cleanup_metrics.py` reports both sizes. The brief's 3,000 bytes stays
     (`signal:` the owner's answer, `q-resume-s-size-bar`).
  - **Red on main, fixed:** `test_cu1_one_pass` read a stale `board.db` alone (38 posts; on the mirror's 336 CL89
    works, 18 of 18 causes with their step): it reads the board as the kit does now (`6ac4675ff`).
    `test_post_gate`'s inline-launch case patched a `kit` that `K()` no longer read (four other copies loaded first),
    so its mark went into the real checkout: it pins `K()` now (`279556ee6`). Both pass (10/10, 40/40).
  - **Already done:** the six retired hooks of P3.6's open point are no longer tracked. **R21's quote:** after the merge.
- **Antigravity's verification, 2026-12-09 (`agy` + `cli`, at `e918337fa`): 5 regressions, fixed (Claude Code,
  `cli`, branch `fix/agy-p4-regressions` off `claude/cleanup-plan-p3-9-h253t7`).** Every other "to verify by
  Antigravity" row passed there (its table: P0.7, P3.1a-h, P3.2/b/d, P3.3b-d, P3.4-e, P3.6, P3.9a-e, P4.0-P4.4, P4.1d
  in real Chromium, P4.3 on a scratch Harmonize).
  1. **P3.8 broken by P4.1b:** `scripts/trials.py` read `stage_gate.RESUME` at import, gone with P4.1b's PostToolUse
     stamp; `test_p38_trials` could not import, and ST1's arm patches B and C no longer applied to `stage_gate.py`
     (P4.1b's memory note changed their context). Fix: `stage_gate.RESUME` is back as trials' one source (the gate
     itself does not use it); B and C rebuilt on today's `stage_gate`, each still changing only the stage refusal.
  2. **P3.2c vs P4.1b:** `kit.py resume` stamps the fresh read (`common.stamp_read`, `.kit/run/brief/last`), which
     `ReadOnly.test_every_resume_form_writes_nothing` refused. Decided (P4.1b names `resume` among the reads an
     orchestrator's reply needs; without it `reply` refuses after a resume): the stamp stays, the one write allowed.
     The test now leaves only that file out of its comparison and asserts each resume form stamps it.
  3. **P3.1g's test, red on `agy`:** `Guides.test_I6` patched `board_git._platform`, but `guide("done")` reads
     `platform.rule`, which calls `platform.detect` itself: on `agy` (`long_calls` foreground) it failed. Fix: the test
     pins `detect` too.
  4. **P4.1b `kit.py find`:** `TRANSCRIPTS` named `~/.gemini/antigravity/brain` only; the CLI's is
     `~/.gemini/antigravity-cli/brain` (as `save_on_stop`, `usage.py`, `task_sync` read it). Both are searched now.
  5. **B8 cap:** `kitcore/landing.py` was 940 lines; `test_kit_pieces::test_sizes` only held the former pieces. Fix:
     CL81's `carried`, `carried_text`, `_step_tip`, `_first_parents` move to `kitcore/_carried.py` (88 lines; landing's
     helpers read as `L.x` at call time, landing re-exports the four, as `_save` does); landing 860. `test_sizes` now
     holds every `kitcore/*.py` to 900.
  Checked (`cli`, `run_all_tests.py --keep-going --fresh`, 278 s): p38_trials, stage_gate, start_and_readonly_resume,
  p31h_land_rerun, boundaries, kit_pieces, cl89_redo, landing_features, p31g_long_calls, done_checks, p41b_find_chats,
  kit_copies_current, landing: 13 passed. `Guides.test_I6` with `KIT_PLATFORM=agy`: fails at `e918337fa`, passes now.
- **Phase 4 closed, 2026-12-09, session 2 (Claude Code):** every Phase 4 row reads done (to verify by Antigravity);
  everything is pushed. The last checks ran after P4.4's commit: `test_arena_out_of_box` passes (`inbox` stamps the
  read); `test_post_gate`'s orchestrator reply now reads the inbox first and passes, its one other failure
  (`NoWayRound.test_the_kits_inline_launch_passes_its_own_guard`) is red on main too (`b25093a53`, rerun alone there);
  `test_pl1_capabilities` was broken by P4.1 (a shared helper now registers cleanups on its test, `pl1` passed `None`)
  and passes again. **For the owner:** R21's quote and design proof after the merge (P4.1c), Harmonize's republish
  (P4.3), this repo's `kit.wip` removal (P4.3), R20's quote (P4.1b), P4.1's four questions; red on main:
  `test_cu1_one_pass`, `test_post_gate` (one case).
- **Hand-over (Phase 4), 2026-12-09, session 1 (Claude Code):** stopped after P4.1b part 1 (commit `db9f84250`,
  pushed). Done: P4.1 (done, to verify) and P4.1b part 1 (see its Delivered note). Half done: P4.1b part 2, three
  pieces: (1) the orchestrator's reply path reads the board first on every runtime (find where each runtime writes a
  reply to the owner: agy's `board_reply` in `mcp_stdio.py` already refuses without a fresh resume stamp; the Claude
  reply goes through `board_cli.py reply` and `kit.py artifact post`: add the same freshness check there, no new hook);
  (2) the hook markers: each hook event (SessionStart in `stage_gate.session_start`, the first UserPromptSubmit in
  `stage_gate.prompt`, Stop in `save_on_stop`) writes a marker in `session_dir(sid)`; `kit.py start`/`resume`/`done`/
  `board_cli`/`probe` check them once a session and print the hookless steps once when SessionStart's is missing;
  (3) the hookless steps on the "Link for AI" page (`board_server._render_share_brief`) and the `hooks: False`
  templates, by capability (shell / HTTP only / neither). Then the Accept check on the web. **Next action:** read
  P4.1b's "Left for part 2", build (2) first (it is the base of (3)), with its tests; then P4.1c, P4.1d, P4.2, P4.3,
  P4.4 as the plan orders them. Notes for the next session: `kit/` and `.kit/` are kept equal with
  `python3 -I install.py . --update`; `tests/test_g2_goal_review.py` is red on main (P4.2 deletes it); `origin/bl1`
  holds BL1's `kit/breach.py` and the owner's R19 for P4.1c (port the matching only, print nothing, simplicity review).

### Phase V: a Board the owner actually looks at

**Why.** The page has hardly changed while the kit grew. Memory changes, the memory flow, each Job's status and Stage,
and Item progress either have no visual form or sit inside long post bodies. The owner has not opened the Board in two
weeks, except the Trains view. The Board exists for full transparency and easy project management, including for
ADHD and autistic brains (KIT-GOALS § 0, goals 1, 2 and 6). This phase was written with two audits of 2026-12-06:
Claude Code's inventory of the page, and Antigravity's three audits (live browser at 390 and 1280 px, code, UX
against DESIGN-PRINCIPLES).

**Design rules** (on top of DESIGN-PRINCIPLES, which every V PR reads first, per AGENTS.md):
- **V-a. Home answers "what needs me now".** Home is the Track view. It opens with one sentence ("Your AI is working
  on 3 things. 2 need your answer."). The "Your call" strip (on screen: "Waiting for you") holds only You and Default
  items. When it is empty, it becomes one calm line: "Nothing needs you right now · 2 being worked on · 3 finished
  since you last looked". Tapping "3 finished" unfolds just those.
- **V-b. Motion follows § 12, and nothing else moves.** You stays **steady** orange, Running blinks blue, Default fades
  purple. No other element animates. `prefers-reduced-motion` stops every animation. In V0 the owner may choose a
  calmer variant (a slow, synchronized pulse for Running/Default); § 12 is the default.
- **V-c. One progress grammar: the existing segment bar** (`.dash .segs/.seg`).
  - Job row: 5 segments = the 5 Stages.
  - Track header: 1 segment per Job, capped at 12 + "+N" (this fixes `Cli`'s 46 bars spilling over "you" at 390 px).
  - Playbook cluster: 3 segments, filling 1/3 → 2/3 → 3/3 before it becomes an entry.
- **V-d. Two-line Job rows, progressive.**
  - Line 1 (every Job): state dot · full-width title · monochrome Desk icon.
  - Line 2 (Running and You Jobs only): Stage bar · Item bar `3/5` · the activity line (`actText()`, including its
    "repeating the same action" loop warning), with the typing dots while a Specialist answers.
  - Later and Done Jobs have no line 2. A Later Job's line 1 ends with why it waits ("waits on board_store.py · held
    by P2.1").
  - At most 7 Jobs per group; the rest fold under "N more".
- **V-e. A one-row header on a phone** (today: 3 rows, 153 px). The bar holds only Home, Search, Filter (with the role
  filter folded in), the Library (Book icon) and Ask the Lead. Lanes and Feed are revealed from the active view pill
  (§ 4). There are no new top-level tabs.
  The bar also holds the account-limit chips (V7). At 390 px they fold into one chip, the account nearest its
  limit.
- **V-f. One source for state, plus an optimistic overlay for the owner's own taps.** The page does not re-derive
  state in JavaScript.
  - Owner-facing fields (`view_state`, `stage`, `items`, `waits_on`) are written onto each post by `board_store`.
  - Cross-post views are materialized as a few small cards.
  - The one exception: after the owner's own tap (Like, Done, answer, veto), the page shows that result until a
    card newer than the tap arrives. On the web Artifact no Python runs until an agent wakes, and without this the
    tap would look dead.
- **V-g. Playbook and Blueprint live in the Library, not in tabs.** The existing document viewer (edge drawers § 5,
  OS window § 7, scroll containment § 6, typography § 11, Mermaid, size memory § 8) becomes the **Library**.
  - **Left drawer:**
    - **Playbook:** the flow strip and recent changes with veto taps; Principles; Decisions with folding
      because/rejected/quote; Rules and log.
    - **Blueprint:** architecture with its Mermaid diagram and P5.1 flags; module cards (size, churn, chips for the
      Jobs touching each); Domains.
    - **Project docs:** folded; `archive/` behind a muted toggle.
  - **Right drawer:** the section outline.
  - A vetoable Playbook or Domain change **also** appears in "Your call" as a Default row, so nothing depends on
    remembering to open the Library. One quiet `.newdot` on the Book icon marks unread Playbook changes. No counters.
- **V-h. Reuse before adding.**
  - Focus's swipe gestures (right = default/approve/Like, left = defer) work on the "Your call" rows; an expand icon
    opens them full screen when there are 4 or more. Focus stops being a separate view.
  - § 8's learnt folds extend to Domains and Track history.
  - In a Job sheet, only the section of the Job's **current Stage** opens by itself; the rest stay folded with the
    one-line fade preview.
  - Long-press multi-select works on "Your call" and on Track rows, for batch approve, hold and drop.
  - Ask the Lead opens `_orchestrator` in the existing floating window, beside anything else on a desktop.
- **V-i. Quiet Domains.** A Domain header shows its name and one-line meaning only. Strengthens vs repairs appears
  when it is unfolded, in the 5-state palette (no amber). A calm signal shows on the header only while P5.4's
  fix-takeover signal is up.

#### What the redesign keeps from today's page (T = `kit/board/board.template.html`, S = `kit/board/shim.js`)

The redesign is new screens on the existing engine, not a rewrite. The visual feel stays: warm off-white canvas, white
cards, terracotta accent, the vertical Trains rail, dimmed Later rows, Focus's one-tap default pills.

**Kept as is (the engine):**
- **The host abstraction:** `window.claude.use(...)` (S 377-436/565-574 locally, `artifact_adapter.js` on the web).
- **Live data:** the EventSource (S 173-218), `liveQuery()` (T 3641-3714), and `state.special` for `_` documents
  (T 3777).
- **Redraw batching:** `later()`/`flushSoon()` (T 1741-1761).
- **Cross-repo boards:** `__KIT_WRAP_DB__`/`__KIT_REPOS__`/`prefixFor` (T 3494-3499) and the repo switcher.
- **The rest of the plumbing:**
  - token, `/_api/me`, offline outbox (S 15-43);
  - seen marks + "New below" (T 3308-3407), typing dots and `actText()` (T 1685-1736);
  - `sendToClaude` (T 3472-3515), drafts;
  - the hash router (T 4954-5018, S 898-1050);
  - all gestures, windows (S 735-1522), sheets, keyboard pinning (T 3828-3866);
  - `renderBody` and `renderRichDocMarkdown` (both: tests slice them out of T and S, so they are not merged);
  - Mermaid/SVG, image zoom, uploads, push setup, strings/i18n;
  - the 2.4 s due-date flip (T 5148) and the other `setInterval`s (they are paint ticks, not waste).

**Kept from the design system:**
- The 5-state tokens (T 6-24), plus a new `--later` token.
- `kit-blink`/`kit-fade`, the anti-overflow rule (T 26-37).
- Monochrome `currentColor` SVGs, `.btn`, `.kit-icon-btn`, `.kit-pick-sq`, `.badge`, `.newdot`, and the segment bar.

**Reused with changes:**
- "Where we are" rows (`renderDash`, T 1985-2057) and the Trains task lists (`renderHorizontalTrains`/`buildTl`,
  T 4070-4482) merge into Home's Track blocks and Job rows. The separate 17-row `#dash` wall above the Tracks goes,
  and finished or duplicate Tracks leave the active list.
- Subtasks (T 4348-4357) → live Item checklist + Item bar.
- Focus → "Your call" gestures.
- `renderOpts` gets the Default countdown.
- The post sheet / OS window is the Job card (V3).
- Comments, Like, multi-select and `waitRow` are reused.
- Lanes and Feed stay as secondary views.

#### V0 Mockup (no code; parallel-safe; can start now; Antigravity)
- A clickable mockup at 390 px and 1280 px, real data from the board git copy, published as a private artifact.
- **Screens:** Home (with the "Your call" strip and its empty state), the Job sheet/window, the Library with Playbook
  and Blueprint.
- It uses only the kept pieces above, so it is buildable as drawn.
- **Decided (owner, 2026-12-09: "go ahead"):** the motion is § 12's own (his words: "you stays stuck, runs blinks, default fades on and off"),
  not the calmer pulse; the read-only Cmd+K / Esc shortcuts stay (no button, § 2).
- **Two choices are put to the owner on the mockup:** the motion variant (V-b), and whether the read-only Cmd+K / Esc
  shortcuts stay (S 577-594).
- Owner comments are kept with their quotes in `docs/design/board-v2.md`.
- **Accept:** the owner approves it. Nothing is coded before.

#### V1a Stage tasks, and the part's plan in its task list (owner, 2026-12-09: "Yes, you can add it")
- **Why:** a task in the runtime's task list stays in front of the agent (it survives compaction, the runtime nudges
  a stale one, and the owner sees it); a stage written only in a template does not. The intent step is plan mode moved
  to the board (read-only until `kit.py audit --save`, the plan on the post, no approval wait: parts run unattended,
  R17), but it lacks a plan's shape. And the pieces (`kit.py sub`) and the intent's cases (`form`, checked by `done`)
  are two lists of one work (goal 5).
- **1. The stages, as tasks, at launch.** The part's launch line and brief (`kit.py start`) say, as its first action:
  create the role's stage tasks (a Specialist's Brief, Survey, Build, Check, Land; the Lead's eleven around its Jobs).
  An instruction, not a hook: no hook can call `TaskCreate`, and none is added (rule 3).
- **2. `form` becomes the part's plan.** Beside goal, cases, real data, found and rules, `form` holds the plan: its
  Items in order, each naming the cases it proves and the test that proves them, and what is out of scope. After the
  intent the part adds those Items as tasks, between Survey and Check.
- **3. `task_sync` tells a stage from an Item.** A stage task (Claude Code: `metadata: {"stage": "<name>"}`; agy: an
  `update_steps` item whose title is a stage name) sets the post's `stage`, never an Item: no double of the Stage bar.
  Every other task stays a piece on the post (`kit.py sub`), as today, carrying its case ids and test from its metadata.
- **4. Every runtime, the floor first.** The base is an ordered list (agy's `update_steps` has no dependencies or
  metadata). On Claude Code, `addBlockedBy` adds the order (Build after Survey, Check after every Item, Land after
  Check) and `metadata` carries cases and tests; neither is required.
- **5. Enforcement does not move:** the stage gate (no code before the audit) and `done` (each case proved by its named
  test, F24) are the rules; the task list is the reminder and the view. `done` adds one check inside its existing 8:
  each Item of the plan is ticked and its cases proved.
- **V1's `items {done, total, now}`** counts the plan's Items, done when their cases are proved.
- **Tests:** a launched part's brief names its stage tasks; a `form` plan's Items become pieces with their cases; a
  stage task sets `stage` and is not a piece (Claude Code metadata and agy `update_steps` both); `done` refuses an
  Item ticked whose case is unproved; the stage gate is unchanged.

#### N1-N3 Native tools mirrored on the board (owner, 2026-12-09: "Yes, you can add them")
The pattern of `task_sync` (P2.5): an existing hook mirrors what a runtime's own tool did onto the board, so the work
outlives the session that did it and reads the same on every runtime. No hook is added (rule 3): each is a case of
`task_sync.py`'s PostToolUse (or agy's PostInvocation) and `save_on_stop.py`. Mirrors, never guards: what enforces
stays the stage gate, `done` and the owner's rules.
- **N1 A question asked with a runtime's question tool becomes a question post.** A background part cannot show
  a dialog: today its question is written by hand or dies with the session. On `AskUserQuestion` (Claude Code), the
  hook files a `question` post under the step: the question, its options as the post's choices, the first
  "(Recommended)" one as the Default with its due time (DESIGN-PRINCIPLES § 12), and the step `waits_on` it. The owner's
  tap answers it on any device; the answer reaches the session if it lives, else the step's next session through its
  brief. Tests: a question with 3 options is one post with 3 choices and a Default; an answer reaches a dead session's
  successor; no post for a question an interactive session answered in its own dialog (the answer is recorded once).
- **N2 Antigravity's plan and walkthrough become the step's `form` and done report.** Antigravity keeps its own
  `implementation_plan.md`, task list and `walkthrough.md` under `~/.gemini/antigravity-cli/brain/<conversation>/`,
  out of every other session's reach. When an `agy` part writes them, the plan's goal, steps and checks are written
  into the step's `form` (V1a's plan: Items in order with their cases), and the walkthrough into the done report;
  `done` reads them from the post, as for any part. Tests: a fixture brain folder's plan becomes `form` Items; its
  walkthrough fills the report; nothing is copied twice when both the file and `form` change.
  - **Claude Code's plan mode: never for a part** (seen 2026-12-10, PR #12's session; the owner: "the whole point is
    running things automatically"). Plan mode writes its plan to `~/.claude/plans/<name>.md`, and `ExitPlanMode`
    stops for the owner's approval, showing him the whole document; it proposes no task-list change. A part never
    waits on him: `create_session` itself warns that `permission_mode: "plan"` "BLOCKS waiting for human approval"
    and is not for unattended sessions. So a part never enters plan mode; it writes its ordered plan straight into its
    post's `form` (V1a). Only when the owner drives a session himself and puts it in plan mode may its approved plan
    fill that step's `form` (a case of `task_sync`'s PostToolUse on `ExitPlanMode`, no new hook). The guard refuses
    `permission_mode: "plan"` on a part's or clerk's `create_session`. Tests: that refusal; an approved plan file
    becomes `form` Items only in an owner-driven session.
- **N3 A wakeup or a scheduled task becomes a Default post with its due time.** `ScheduleWakeup` and `CronCreate`
  (and agy's scheduled work) live in the session that set them: a crash, a compaction or a hand-over loses them. The
  hook writes each as a `Default` post (it applies by itself at its due time, § 12) under the step or `_orchestrator`:
  what it will do, when, and the session that owns it. `resume` lists the ones due; a session that takes over re-arms
  the ones whose owner is gone. Tests: a wakeup is one Default post with its time; a takeover's brief names an orphaned
  one; a cancelled one closes its post.

- **N4 Claude Code's code review before a step lands, its findings on the post** (owner, 2026-12-09: "Yes").
  - **Why, measured** (`.board/memory/redo/`, 145 rows to 2026-12-05): 27 redos were breakage (a step's own breaks, a
    conflict with the trunk, main red), and 92 of 327 steps carry a repair word in their title. The kit's review
    (the consultant) asks whether a part did what it claims, rerunning 1 in 5 of its checks; nothing reads the diff for
    a bug no check covers. A bug found after landing becomes a new part (no live session holds it, D6); found before,
    it is fixed in the step.
  - **When:** at `kit.py step complete` of a step that is a milestone (`needs_review`) or touches a module another
    pillar owns (`_touches_other_pillar`), beside the kit's review, never instead: `/code-review medium` on the step's
    branch against the trunk. Not on every step (cost; F35's measure of reviews that found nothing new). Never `ultra`
    (the owner's own command, billed).
  - **Its findings on the post:** the `ReportFindings` list (file, line, severity, summary, failure scenario,
    verdict) is written onto the step's post by the existing PostToolUse hook (`task_sync`'s case, no new hook): the
    orchestrator acts on each (F33), a dropped one with `kit.py acted <finding>`. `land` refuses while an
    `important` finding is neither fixed (a later commit on the step) nor `acted`: inside its existing checks, a case
    of check 4, not a new check (rule 3).
  - **agy steps:** the review runs from a Claude Code session on the step's branch (rule 6: runtime-dependent).
  - **Tests:** a findings list becomes the post's findings; `land` refuses an open `important` one and passes once
    it is fixed or acted; a step that is neither a milestone nor cross-pillar starts no code review.
- **N5 Work an agent does by hand again becomes a script** (owner, 2026-11-26 17:52, Claude Code chat: "another
  thing that would help with context would be for AI to have the reflex to automatically script anything that it might
  deem useful, anything that that AI thinks is probable it would be reused ... Seems like ai would've never had that
  token efficiency planning unless I explicitly asked"; asked again 2026-12-09, "Yes").
  - **What happened to it:** the session that heard it proposed a detector (`kit.py repeats`) and a part's rule. Only a
    report was built (M6: `usage.py repeated_sequences`; P4.1b: one line in the orchestrator's brief, kit commands only,
    3+ sessions); the rule never was, and no ledger held it (this project's ledger began 2026-11-27 02:44 UTC). On
    2026-12-09 one session built and sent a pull request by hand 7 times, synced `.kit/` by hand about 6 times and
    redid the runner's own "red on main too?" rerun by hand 4 times: nothing flagged it.
  - **The rule** (a ledger `R` entry with his quote, landed with its check, never before: a quoted rule with no check
    turns `test_em2_ledger_checks` red): a task an agent expects to do again becomes one script with one entry point
    (a kit command when it is the kit's), before its third time; a kit command that exists is used, never redone by hand.
  - **The detector**, in `usage.py`'s Stop read (the one R21's breaches use; no new hook): every command of the
    session normalized (tool, program, sub-command, flags; ids, paths, hashes, numbers and quoted text removed; a
    heredoc by its first statements); a shape run 3 times in one session, or in 2 sessions, that no script or kit
    command replaced, is one breach row of N5's rule (R21: logged as the session's own fault, never printed into it,
    never a stop), with the shape and its count. `distil.usage_lines` reads all commands, not only the kit's.
  - **The reflex:** one line in the part and orchestrator briefs: "a thing done twice by hand is scripted before the
    third (N5)". The detector makes it measured, not hoped for.
  - **Tests:** a transcript fixture with the same `curl ... api.github.com/.../pulls` shape 3 times is one breach;
    two different shapes are none; a script written after the second run closes it; a heredoc's shape is its first
    statements; the kit-only filter is gone from `usage_lines`.
- **On `agy`, from Antigravity's check of N1-N5 (2026-12-10, its session `d645dfee`):**
  - `update_steps` takes at most **12 items**: V1a's floor is the Specialist's 5 stages and at most 7 Items at a time
    (a longer plan shows its next 7, the rest counted); the Lead's 11 stages stay in its brief, not its step list.
  - `agy`'s **PostToolUse gets no `tool_response`**: N1 (`ask_question`) and N3 (`schedule`, with `manage_task` to
    cancel) are mirrored from the call's arguments at PreToolUse, and the task id N3 needs to cancel is read back from
    the transcript at Stop.
  - N2: the hook table's agy matcher adds `write_file|edit_file` for the brain folder's plan and walkthrough (or reads
    them at Stop).
  - N4: no native code review on `agy`: its steps are reviewed from a Claude Code session (as written), or by a review
    skill / `agy -p --json-schema` later.
  - N5: `usage.py`'s transcript read is Claude-only (`_tool_calls`); it learns `agy`'s `transcript.jsonl`
    (`PLANNER_RESPONSE.tool_calls`: `run_command`, `write_file`).
- **N6 The runner's selection is whole in a fresh clone** (found 2026-12-09): `run_all_tests.py --since origin/main`
  selects a suite by the dependencies it recorded when that suite last ran in this clone; in a fresh worktree none
  is recorded, so it picked 4 of the 11 suites a change to `kitcore/redo.py` reaches, and rule 6's gate passed on a
  partial run. Fix: a suite with no trace here is selected by its static imports (the files it imports, and theirs,
  read from the code) when one of them changed; the run says how many were picked that way. Tests: a fresh clone's
  `--since` on a `kitcore/redo.py` change selects `cl89_redo`, `rf1_redo_log`, `cu1_one_pass`; a traced suite keeps
  its trace.
- **M1 What a session must know, at the moment it needs it** (owner, 2026-12-10: "resume would list the distilled
  principles, and rules that are necessary at a session start (depending on the role), and the rest could maybe appear
  by a hook or something else based on rule and principle themes according to the prompt or task at hand (basically,
  the just in time stage idea applied to principles vs rules showing)"; his words of 2026-11-24: principles grouped
  into themes "that the ai knows when it's relevant to visit").
  - **Found, measured 2026-12-10:** the orchestrator's brief (1,263 bytes, what `start` prints) showed none of his
    rules or decisions, against P4.1 step 5; the full resume (38,105 chars, past RESUME_MAX_BYTES 22,008) printed them
    last, from char 33,990, beyond the 30,000 a session gets inline (TOOL_OUTPUT_FITS_CHARS): a session read none of
    them. The first fix is on `fix/rules-in-brief` (D6): the brief holds the distilled principles and the rules and
    decisions its role needs at start, under BRIEF_BYTES; one line counts the rest; the full resume prints them near
    its top.
  - **The rest, just in time by theme** (what is not built): each ledger entry and principle has its `theme` (EM3's
    themes; P5.2's pillars when they land). At the first prompt and at each new prompt (`stage_gate`'s
    UserPromptSubmit / agy's PreInvocation: no new hook), at `step new` (the task's words) and at a part's intent
    (`form`'s goal and cases), the words are matched to themes (a keyword index built at landing, no model call) and
    the matching rules and principles are printed once a session each, one line, with their id. The file-scope JIT
    (F*/O* at the first edit of a file in their scope) stays.
  - **Better than themes alone: rules keyed to the action they govern** (Claude Code's proposal, 2026-12-10, from this
    session's own breaches, each at an action, not in a topic: R6 at a push, R17 when asking the owner, R20 when
    claiming an absence, R18 when writing a numeric limit, D6 at the end of a turn after a problem was found and only
    told). Each entry gets a `trigger` besides its `theme`: a tool or command (`git push`, `AskUserQuestion`/a question
    post, a write under `kit/` with a number), a stage (`step new`, intent, `done`, Stop), or a file scope. The hooks
    that already run there (the PreToolUse guard, `stage_gate`, `save_on_stop`'s Stop note) print the rule once a
    session at that moment, one line; where the action can be checked (the runner refusing `--all`, the review's
    absence flag, N4's findings), the rule is that check instead (M10's flow). Themes stay for what has no action:
    principles, and the start brief. **Measured:** R21's breach log already names each breach's rule: a rule shown at
    its trigger and still broken is promoted to a check; one never triggered in 30 days is proposed for the archive.
    Example: D6's trigger is Stop with "found"/"gap"/"bug" in the turn's last message and no commit or plan row after it.
  - **The full resume back under its measured bar** (22,008 bytes, R18): what M1 sends just in time leaves it.
  - **Tests:** a prompt naming a theme prints its rules once; a second prompt on it prints nothing; a role's start
    shows its rules and not another role's; the brief stays under 3,000 bytes on the live ledger; the full resume under
    22,008 on this repo.
  - **Measured** the way P5.1c measured the carte: `carte_ab.py`'s tasks t8-t10 and t12 are role situations; an arm
    with M1's just-in-time lines against one without.
- **T1 `test_cl37_usage` under the runner:** it fails under `run_all_tests.py` on `main` too
  (`TwoRepoSessions.test_every_kit_command_offers_it_detached`: "Directory not empty", a detached child still writing
  `__pycache__` when its temp folder is removed) and passes under plain `unittest`; the runner's rerun on main passes it
  some of the time, so a change can be refused for it. The test waits for its child (or the child writes no bytecode,
  `PYTHONDONTWRITEBYTECODE`) before cleaning up.
- **Order of these steps (2026-12-10, Claude Code's recommendation to the owner):** first what makes sessions see and
  keep the rules: M1 (its brief fix first), N6, O1 with P0.5 (a retire with no reason is what lost MS1's check), N5;
  then **Phase 5's 10 real steps begin at once, his way** (owner, 2026-12-10: chat with the lead, no clerk, no page,
  `kit.parts.clerk: false` until W2), once #9, #14, #13, #10 and #15 are in; then the bugs D6 fixes at once without a step: O3 (the funnel's swallowed errors, R8), O4's `doctor` running
  Harmonize's checker, O6's demo title; then V1a with N1-N4, C1, P2.4b, A1 (web); then O2, O5 (only the Link Reader's
  local equivalent and a feature table, not a broad parity test), O6's header test, O7; O6's drawn forks go into V2;
  P5.2-P5.4 after the 10 real steps.
- **PR #7 landed (2026-12-10, `74fb6bfc2`):** `kit.py lesson`/`lessons` folded into the ledger (one memory store),
  verified by Antigravity at `d9ddcd1fa` on `agy`; rule 6's gate on the merged tree: 73 passed, `cl39_web_multi`,
  `dy1_growing_data`, `run_all_tests` red on main, `cl37_usage` failing on main too under the runner (T1).
- **A1 The Artifact tool, measured on the real board** (owner, 2026-12-10: "Write the artifact step so that I can
  launch the web session"). Runs in a Claude Code **web** session (a local session never touches the Artifact).
  Repo `anlonlt/board`, branch `cleanup/plan-V1a-stage-tasks` until it merges, then `main`. The board uses the
  Artifact as a data store (`ArtifactData`, `db_*`: posts and comments) and the clerk's comment watch. Three things the
  tool offers are unused; each is measured on the live board before anything is built, and answered with numbers:
  1. **The store's server-side rules** (`db_rules_get`, and how rules are declared): can BW1 ("each role writes only
     its own fields") and the posts' required fields be refused by the store itself, so a session that skips the kit's
     code is still refused? Measure: write a post field as the wrong role through the store directly, with and without
     a rule; say what the store answers and what it costs (latency, a rule's size limit).
  2. **The page's declared capabilities** (`describe_capabilities`: connectors, uploads, asking Claude): (a) uploads
     as D1's drop box (a file attached on its post, from the phone); (b) asking Claude from the page, so the owner gets
     an answer with no session running (what it can read, what it costs, who pays); (c) connectors, for the MCP Link
     Readers the page carries by hand today (`kit/claude/artifact_ui.js`). For each: works or not, on the phone too.
  3. **Native comment threads** (read, reply, resolve) against the board's own comments-as-data: does a thread add
     anything (notifications, resolve state, the owner's replies from the Claude app) the board's comments lack?
  - **Done when:** `docs/cleanup/artifact-tool-<date>.md` holds the three measures (what was tried, the store's or
    page's answer, the numbers) and a verdict per item (adopt / not, with why); each adopted item becomes its own row
    here. Nothing is changed on the board's data except a throwaway test post and comment, removed after.
  - **Delivered (2026-12-10):** `docs/cleanup/artifact-tool-2026-12-10.md`. The store's rules are by path and sharing
    level, never by field, and every kit role is the owner's account: BW1 and required fields stay in the hooks (a
    session at `interact` deleted a post's `title` and signed a comment `owner`, both accepted). Adopted: `pageOnly` (a
    path no Claude session may write, the owner's included) for the owner's signals (**A1a**); the drop box on `assets`,
    already declared, 366 files (**A1b**); the Link Readers, broken on the live board (none declared, wrong tool names,
    `send_message` never granted to a page) (**A1c**). Not adopted: native threads (already the wake relay, 528 threads,
    reply median 16 s); `sample` waits for the phone numbers of the probe page `BYb9gEpjuTjYvu4w1PXURy`.
  - **A1a** The owner's signals by the page only. Likes, taps and the owner's comments move to a `pageOnly` collection
    the page writes (`repos/<b>/owner`); the kit reads the owner's word only there, never from a `from: "owner"` field
    a session could write. The guard refuses `declare_capabilities` or a publish on the board that drops `pageOnly`.
    Tests: a session's write there is refused (`store_read_only`); the Like reader ignores an `owner` comment elsewhere.
  - **A1b** The drop box: an upload control on the post (`assets.upload`, 20 MiB), `{drops: [{id, name, type, size,
    at}]}` on the post, listed with its `/_blob/` url by `kit.py artifact read`. Checked on the phone.
  - **A1c** The Link Readers work: `build_artifact_page.py` declares the readers the owner's connectors carry, each
    reader takes its tool from `listTools()`/`describeTool()` (Gmail `get_thread`, Drive `read_file_content` today),
    `send_message` leaves the declaration, the page moves to the current contract. Checked on the phone (probe button 4).
  - **Phone numbers (probe, 2026-12-10):**
    - `sample` answered in 2.9 s, then 1.3 s, and read the store through a page tool;
    - Gmail, Drive and `list_triggers` answered in 4.3-5.2 s;
    - `send_message` was refused as `blocked_by_policy`;
    - the first upload was refused as `unsupported_type`, so A1b checks the type. The limit is the platform's (the
      page's upload refuses `text/html`; Claude's `upload_asset` takes it), so a refused text file goes up as `text/plain`
      and any other refused type in a zip.
  - **A1d** Ask the board: a question box on the page. `sample` (`quick` tier) answers from read-only page tools over
    the store (posts, comments, Trains), with no session running. The page says the answer runs on the owner's
    account. Checked on the phone.
    Second tier (measured 2026-12-10, phone):
    - the page fires a scheduled task (`fire_trigger`, allowed to a page) whose fresh session reads the question from
      the store and answers into it: 16.5 s from the tap, $0.31;
    - the clerk's wake of a running session took 15.0 s, but its cost grows with that session's context and it needs
      the session kept alive;
    - the fire's own text arrives as a second turn, so the question goes in the store;
    - the fresh session has `ArtifactData`, no MCP store tools and no connectors (see A1e).
    The quick-answer tier is dropped (the owner, 2026-12-10: the orchestrator runs `resume` anyway); A1d is the page's
    button that starts the orchestrator.
  - **A1f** The web clerk, in the kit (corrected 2026-12-10, from the owner's archived sessions). Web clerks did
    run, on Haiku: Harmonize's BC1 to BC32. The last, BC32, served 2026-11-23 to 12-05 and answered the board's 528
    relays. But the Haiku came from Harmonize's `scripts/next-clerk.py`, rotated by hand at about 200-250k; the kit
    never started a web clerk. `handover.py --role clerk` on the web passes no `model`, so the successor runs on the
    caller's model. The 80k hand-over runs only in the terminal: BC32 reached 340k ($4.84). No cleanup step removed
    the Haiku clerk: P3.5 kept the web clerk's text in `kit/templates/clerk.md`. Build:
    - the kit starts and replaces the web clerk itself, with `model: haiku` and `effort: low` on the call;
    - its wake by `ArtifactComments` `watch`, confirmed by a bare `watch`;
    - the hand-over at 80k on the web too, through `get_session`'s `context_usage`;
    - it never reads the page: republishing to take the wake costs a whole page read (+64k measured);
    - the orchestrator refuses to run without a confirmed clerk.
    Measured on the probe: a Haiku turn at 107k of context costs $0.007, against $0.31 for a fresh Opus answer.
    **Built (2026-12-10, this PR):** `handover.py`'s web call (`web_call`) carries the clerk's `model` and `effort`
    from `kit.claude_cli_roles.clerk` (default `haiku`, `low`); `install.py` writes `effort: low`; who starts whom
    is the behaviour row `clerk_start` (`ROW_FROM_CAPS`), computed from the capabilities, never declared per platform
    (D1, P3.4c): the Artifact's comment wake (`board_io: artifact_mcp`, `spawn: remote_session`) gives
    `clerk_starts_orchestrator`; an orchestrator in the owner's terminal that starts local sessions or subagents gives
    `orchestrator_starts_clerk`; anything else, `none` (`tests/test_a1f_web_clerk.py`, and the literal row in
    `tests/test_platform_matrix.py`). Still to build: the
    hand-over on the web, and the orchestrator's refusal without a confirmed clerk.
    **The hand-over limit is a price limit** (the kit's own table, `scripts/usage.py`, checked against the probe's
    measured turn to the cent). Haiku 5.5 bills a request over 100k tokens at the higher tier:

    | | under 100k | over 100k |
    |---|---|---|
    | cache read ($ per M tokens) | 0.01 | 0.05 |
    | cache write, 1 h ($ per M tokens) | 0.20 | 1.00 |
    | output ($ per M tokens) | 0.50 | 2.50 |

    - **A warm model call**, at a context of 65k (the middle of a 50-80k cycle), costs $0.0007; at 225k (the middle
      of the old 200-250k rotation), $0.011, 17 times more.
    - **A cold wake**, more than an hour after the last, rewrites the whole context to the cache: $0.013 at 65k,
      $0.225 at 225k, $0.34 at BC32's 340k.
    - **A hand-over** (a new clerk's 50k first write plus its set-up) is about $0.01-0.02: the price of one warm wake
      at 225k, and a tenth of one cold wake there.
    - So the clerk hands over just under the tier, at **90k**, leaving one wake's growth of margin. It starts at 50k
      (Claude Code's floor, measured), which leaves about 40k of room, 8 to 13 forwards at 3-5k each.
    Measure: whether one comment wakes several subscribed sessions (if it does, the parts subscribe themselves and the
    clerk only starts the orchestrator).
  - **A1e** The store's tools by capability, never by name (the owner, 2026-12-10: "a feature that automatically
    updates artifact commands and adapts the kit to them ... a hook kept trying to force agents to reuse the old
    commands"). Found:
    - the `PreToolUse` matcher names `ArtifactData` only, so A1's `mcp__claude-artifacts__db_write` calls to the live
      board never reached the guard;
    - `WRITE_TOOL` prints `ArtifactData` in 108 places, to sessions that may not have it.
    Build (an extension of D1's matrix, the owner's word):
    - a `tools` axis in `kitcore/platform.py`: per platform, the tool behind each kit verb (board read and write,
      send, create a session, ask, tasks, scheduled tasks) and the harness events each hook rides on; `hook.py`'s
      TABLE takes its matchers from it;
    - one table of the store-tool forms in `board_store` (name pattern, input to `{collection, doc_id, op, data,
      version}`, reply back);
    - hooks normalise every call and match every form;
    - printed calls use the form the session has used;
    - a "No such tool" or an input that fails validation switches the form, said once, never insisted on;
    - `doctor` reads the contract version, and a change becomes a redo row.
    Tests: an MCP write outside scope is refused; after one dead-form failure, the dead form is never printed again.
- **C1 The carte at the moment of decision** (from P5.1c's measure, 2026-12-09: on this repo no carte 62%, carte 52%,
  oracle 89%: the carte made answers worse; on Harmonize no carte is already 93%). What it lacks: it is a module index,
  not situations; its traps are one global list that misleads (t5 10->5, t12 7->2, t9 6->3); it skips `scripts/`,
  `install.py`, `kit/*.py` and has no Kotlin reader (568 of Harmonize's files unread); its notes are stale (`kit.py map`,
  retired in P3.3); it doubles the tokens (x1.9, x2.1). The build:
  - a **situations** block per role (the commands, where each refuses and how to pass, the trap and its guarding test),
    generated from the CLI help, the guides and the refusal texts, kept true by a test;
  - each trap **on its module or command**, never one global list; `kit.py carte <words>` prints only matching lines;
  - every file read: `scripts/`, `install.py`, `kit/*.py`; Kotlin and shell readers for consumer projects;
  - the notes tested: every command and file they name exists;
  - **pushed at decision points, not read whole:** at `step new` (the modules and traps of the task's files, for the
    step's prompt), at the part's intent (`audit` hits with their carte line, traps and guarding test), at a role's
    `start` (its situations block): a lookup, no model call;
  - measured by `scripts/carte_ab.py` with a fourth arm, `brief` (only that lookup): first beat no carte (62%), then
    half the gap to the oracle (76%), at no more tokens than no carte. Harmonize needs tasks whose traps are not
    written in its repo (no carte is at 93% there).
- **The owner's chat asks left partial** (census of his chats, 2026-12-09, `docs/cleanup/census-chats-2026-12-09.md` and its page rows: 137 built, 8 planned, 11 partial, 0 lost; the board-comment census is `audit2-round2-records.md`):
  - **O1 Limits measured, never guessed** ("is anything based on arbitrary limits ... ?", 2026-12-09; "something I've
    been asking to be done quite often", 2026-12-04): MS1 built it (`43a92e884`); P4.2 deleted `test_ms1_measured_limits`
    and archived `limits_audit.py` with no reason (rule 4 lets a test go only with its mechanism). Restore the check: a
    new numeric limit in `kit/` needs a `measured:` or `signal:` comment; the ~120 that carry one stay; only R18's narrow
    test is left today.
  - **O2 The connector deny in install and step 0** ("shouldn't the connector deny be part of the install process,
    surveyed in step 0?", 2026-11-26): only this repo's `.claude/settings.json` has `deniedMcpServers` (`302a97da7`).
    Step 0 surveys the connectors a project must not use (P5.1b's routes list them); install writes the deny into the
    project's settings for every runtime that reads one; Harmonize gets it at its next `--update`.
  - **O3 The funnel's errors said** ("why does this keep breaking?", 2026-11-22, 11-26, 11-27): retaking a dead funnel
    is built, but `_take_funnel` swallows every error (`board_server.py:4307`), against R8. It says each failure with
    its cause, and each break is a redo row (the kit's own fault), so its repeats are counted.
  - **O4 Installable by anyone** ("it shouldn't keep what we're internally testing with harmonize", 2026-11-24):
    the census read `kitcore/doctor.py:459-497` as "still runs Harmonize's story checker". Checked 2026-12-10: it runs the
    project's OWN checker (`kit.memory_check` in its config, else a `story`/`memory` skill's `scripts/check.py` when one
    exists), generic adaptation (goal 7: adapted to how they already work) shaped on Harmonize's layout, and nothing in
    a project with no such file. Not a bug. Left: say it as a project's in its docstrings, document `kit.memory_check`
    as the way, and keep project names to origin comments (29 files, harmless).
  - **O5 Parity across platforms** ("i can't have something that works somewhere with no equivalent somewhere else",
    2026-11-21/22): the MCP Link Reader exists only on the web Artifact (`kit/claude/artifact_ui.js:188`). A table of
    the kit's user-facing features by platform, built from the code, and a test that refuses a feature on one platform
    with neither an equivalent nor a recorded reason elsewhere.
  - **O6 The page's asks left partial** (2026-11-21/22): he asked twice for a one-row phone header ("should never be two
    rows"); `test_page_ux.js:112` passes at two rows (the build is V-e, Phase V; the test takes his bar now). The demo's
    media post is still titled "Planned: PDF & audio inline preview" though the viewers are built, with an emoji
    against DESIGN-PRINCIPLES § 3. "Related trains should show by their arrow ... a split from a same origin": the
    Trains view counts children and says a split in text; no fork is drawn.
  - **O7 Appendix F's two features get rows:** "suggest where a step runs" (C200) and "send long tests to web" (C291)
    wait "for P4.4" in Appendix F; P4.4 is done and neither has a row or a test.
  - Already planned from the same census: N5 (the scripting reflex), P2.3b (the work-in-progress save: "impossible to do
    25 minutes and not save anything"), P2.4b (LG1's loop kinds), P5.2-P5.3 (principles by theme).
- **The redo log, back on (R7, 2026-12-09):** today's 5 regressions and 3 red-on-main tests are logged
  (`.board/memory/redo/cleanup-*.jsonl`; `fault`/`kind` as written, the detail in `detail`): "another step: breaks"
  4 times. The kit's own churn (loops, stale copies, relaunches: 67 of 145 rows to 2026-12-05) is measured again on
  the 10 real steps of Phase 5's gate, before P5.2.

#### V1 Owner-facing fields + view cards (baton; after P1.3a and P1.4)
- **`board_store` writes onto each post** `view_state` (from `state.view`), `stage`, `items` (`{done, total, now}`) and
  `waits_on`, on the writes that change them. **No per-Job card documents:** a `_job/<id>` id would be encoded on the
  Artifact, rejected by the server's routes and dropped by `kit_artifact_sync.py:147`, and it would double the posts.
- **Cross-post cards:** `_now`, `_playbook` and `_blueprint` (and `_domains` after P5.2). They are small (lead lines,
  ≤ 7 per group + "N more") and rebuilt when their inputs change.
- **All boards:** in "all" mode, `board_server.py` and `artifact_repos.js` merge each repo's special documents per
  repo, so attached boards never overwrite each other in `state.special`.
- **Tests:** `tests/test_view_fields.py`: every shown state equals `state.view`; sizes are capped; a rebuild is
  idempotent; all-boards mode keeps each repo's cards.

#### V1b Clean the page, in three PRs (parallel-safe; `kit/board/` only; Antigravity)
Each one must leave every page test green (listed under V6).
- **V1b-1 CSS and dead code:**
  - One tokens block and one rule per selector. Today the base, "Padlet × Reddit × Facebook" and CL27 layers are
    stacked; `.composer` is defined 29 times and `.card` 18.
  - Remove the off-palette priority colours.
  - Remove dead code: the hidden `#waiting`, the unreachable `#wsheet`/`openWaiting`/`renderWaitPage`, the unattached
    "All trains" map, the `tnet-matrix` view, the duplicate column switcher (S 677-697).
  - One section-folding mechanism (`renderBody`'s), not also `enhanceRenderedBody`'s.
  - Fix the four live bugs Antigravity saw at 390 px: the dead "Ask the orchestrator" button (wired in V-h), `Cli`'s
    overflowing bars (V-c), the post sheet's horizontal scroll on long inline code, and duplicate or completed trains
    in the active Trains.
- **V1b-2 Icons and static markup:**
  - One `ICON` registry instead of 97 pasted SVGs.
  - Write the buttons with their icons in the markup, removing only the button-rewriting parts of the enhancer
    (T 3796-3827, 3902-3950, 5046-5122, about 160 lines). **The rest of T 3795-5214 is the app** (Trains, Feed, Focus,
    Lanes swipe, keyboard pinning, router) **and stays.**
- **V1b-3 Observers and shortcuts:**
  - Replace the body-wide MutationObservers (T 5190, 5197-5199) with `flushSoon` redraws.
  - Remove the Focus ArrowRight **write** shortcut (T 5187-5200), which breaks "no keyboard shortcuts" (T 3431). The
    read-only Cmd+K / Esc follow the owner's V0 choice.
  - **`S 576`'s `/* UX enhancements` comment stays:** `build_artifact_page.py:23,62` slices the page at it. Any edit
    there updates the builder in the same PR.
  - Extend `prefers-reduced-motion` to every animation.

#### V2 Home (after V1 and V1b; Antigravity)
- V-a, V-c, V-d, V-e, V-h on today's Trains view:
  - the "Your call" strip with Focus gestures and the empty-state line;
  - Track blocks with capped segment headers;
  - two-line Job rows with the reason a Later Job waits;
  - the one-row header.
- The Stage bar fills in from P2.2; until then it shows Brief and Land only.

#### V3 Job card (Antigravity)
- In the existing post sheet (phone) or OS window (desktop), never a separate screen.
- **Layer 1** stays open: state, Stage bar, Item checklist (live), Track and Domain chips, the lead paragraph, the
  verdict chip (Pass / Rework).
- **Layer 2** is the folded audit sections. Only the current Stage's section opens by itself (V-h).

#### V5 The Library: Playbook and Blueprint in the document viewer (after P4.1 for Playbook, P3.3 for Blueprint; Antigravity)
- V-g: the drawers, the sections, the flow strip with 3-segment clusters, veto taps, Decisions that fold to
  because/rejected/quote, Blueprint module cards with Job chips and P5.1 flags.
- **The one new capability the viewer needs:** interactive structured sections (strip, pills, veto buttons, Job
  chips) rendered beside Markdown.
- Vetoable changes are mirrored into "Your call"; there is a `.newdot` on the Book icon.

#### V4 Domains on Home (after P5.2; Antigravity)
- V-i: Tracks grouped under quiet Domain headers, strengthens vs repairs when unfolded, with learnt folds.

#### V6 The owner-fields contract + phone checks (with V2; Claude Code)
- **`tests/test_owner_fields.py`:** a positive contract over an explicit `OWNER_FIELDS` list (about 12–15 fields:
  `view_state`, `stage`, `items`, `waits_on`, `title`, `lead`, `train`, `domain`, `default_option`, `due`, `verdict`,
  `activity`…). Each must be written by `board_store` **and** rendered in the DOM. Internal bookkeeping keys (117
  distinct keys live today) are not listed and not policed, so this does not become another busywork test.
- **Phone checks, added to the existing page tests:**
  - `test_page_ux.js`/`test_page_layout.js`: the header is 1 row at 390 px (V-e); only the § 12 animations run (V-b);
    ≤ 7 Jobs per group, and line 2 only on Running/You (V-d); the empty "Your call" line (V-a); the own-tap overlay
    (V-f).
  - `test_page_speed.js` on Home.
- **Kept safety net:** `test_page.js`, `test_page_layout.js`, `test_page_speed.js`, `test_page_body.js`,
  `test_page_ux.js`, the server-driven phone checks, `test_strings.py`, `test_no_emoji.py`, `test_sections.py`,
  `test_checklist_features.py` (which slices `renderBody` out of T, as `tests/sections_render.js` does).

#### V7 Account limits in the header, every platform at once (owner, 2026-12-09)
- **Why.** The owner works across several platforms and accounts, and today learns that an account is spent only when
  a session stops. Owner, 2026-12-09: "there should be multiple account limits, with maybe a logo of the platform (so
  Agy, Claude, etc.), shown at the same time in the bar", and the information saved to git "so the other platforms
  usage is known from anywhere". The idea came from a private operations console posted on r/aigamedev, which
  shows each vendor's usage and reset countdown in one card.
- **What is measured (2026-12-09, a Claude Code web session):**
  - **The source:** the session's event log holds a `rate_limit_event` after each model reply. Read with the
    claude-code-remote tool `list_events` (`kinds: ["rate_limit_event"]`).
  - **Its fields:** `rate_limit_info.unifiedWindows.five_hour` and `.seven_day`, each `{utilization: 0..1, resetsAt:
    epoch s, status}`, plus `rateLimitType`, `isUsingOverage`, `overageStatus`.
  - **The 5-hour window moves:** it went from 0.02 to 0.06 during one conversation. The weekly window read 0.21.
  - **Not in the transcript file:** the event is absent from the container's transcript
    (`~/.claude/projects/<dir>/<session>.jsonl`), so the Stop hook (`save_on_stop.py` → `usage.py hook`) cannot read
    it. Only the model can, through the tool, which is the same wall as `usage.py import-ccr`.
  - **`list_events`' `limit` counts events before the filter:** ask for 100 to be sure of catching one, and keep the
    newest.
- **What is not known yet: V7a measures it first.**
  - **Each platform gets one probe, run there:** Claude Code CLI, Antigravity CLI (`agy`), Antigravity web
    (`agy_web`), and Codex if the owner uses it.
  - **Candidates to check:**
    - Claude Code CLI: the status-line command's input, the `rate_limit_event` of `--output-format stream-json`,
      `/usage`.
    - Antigravity: its transcript under `~/.gemini/antigravity-cli/brain/<id>/`, and whatever its own quota screen reads.
    - Codex: its session logs.
  - **Each probe reports:** the source, the fields, whether a script reads it with no model call, and a captured
    sample, which becomes V7b's test fixture.
  - **A platform with no readable source** shows "not available" on its chip, never a guessed number (MS1).
  - **Reuse:** the probes go beside P3.4e's tiers, as a measured value with its date.
- **V7b, the record (Claude Code).**
  - **The command:** `kit.py limits record --platform <p> --account <label> --file <F>` turns each platform's shape
    into one form: `{platform, account, windows: [{name, used: 0..1, resets_at}], seen_at, source}`.
  - **Account labels:** each account is a label set in `kit.limits.accounts` (e.g. `claude-main`, `claude-2`,
    `agy`), never an email address, since the record is committed.
  - **It is saved to git, not to `.kit/run`.** That folder is git-ignored and stays local to one machine. Each
    account's newest reading goes to `limits/<platform>-<account>.json` on the `kit-usage` branch, written with git
    plumbing as `usage.py` writes its rows, so the working tree never changes. Every platform then reads every
    account with one `git fetch`; the newest `seen_at` wins.
  - **The writers:**
    - **Web:** the orchestrator's save-point step at every wake (`kit/templates/orchestrator.md`, "Save points while
      the owner is away") already calls `list_sessions`. It adds one `list_events` call on its own session, then
      `limits record`. One reading covers the whole account, because the windows are account-wide.
    - **Platforms whose source a script can read (per V7a):** the Stop hook, at no token cost.
    - **Every other platform:** the session that has the tool, once per wake.
- **V7c, the bar (Antigravity).**
  - **The card:** a `_limits` card built by `kit-cards` from the branch (V-f: one source, small cards; the page derives
    nothing).
  - **The chips:** one per account, side by side in the header (V-e). Each has the platform's mark (a monochrome drawn
    icon in the ICON registry, V1b-2; no emoji, no bitmap), the highest window's use as a 3-segment fill (V-c), and
    its percentage. Tapping a chip opens every window with its reset time ("Weekly 21% · resets Sun 17:00").
  - **Stale readings:** a reading older than its window's reset is greyed and shows its age, never shown as current.
  - **Which number warns:** chosen by the owner and sourced (MS1), not guessed here.
- **Tests:**
  - `limits record` on each V7a fixture.
  - The write leaves the working tree clean.
  - Two accounts from two machines both appear after a fetch.
  - Page tests:
    - the chips stay in the one header row at 390 px, folded into one;
    - a stale chip is greyed;
    - no emoji (`test_no_emoji.py`).
- **Accept:** on web, the Claude chip shows the same percentage as that session's last `rate_limit_event`. An
  account read on another platform appears on this board after its next wake, with its mark.

**When:** V0 now. V1b any time (parallel-safe). V1 after P1.4. V2, V3, V6 after V1 and V1b, alongside Phases 2–3, so
the owner can watch the cleanup on the Board. V5 after P4.1 (Playbook) and P3.3 (Blueprint). V4 after P5.2. V7a any time; V7b after
V7a; V7c after V7b and V2. Each
screen ships when its data exists, never with placeholder data. Labels use the glossary's "On screen" words and the sentences table from the start.

### Phase 5: pillars (the board helps with the project's architecture)

A **pillar** is a lasting part of what the project is: what it must be good at. It never closes. A **train** is one
goal under a pillar, and it closes. A **part** is one step of a train. A train with no pillar, or one that never
closes, is a signal, not a normal state. Pillars give the orchestrator its priority order, limit feature sprawl, define
the project's identity, and stop fixes from turning into a pillar of their own (this week, fixes to the kit's own
guards took over the project).

#### P5.1 Step 0 architecture survey (parallel-safe: `scripts/step0_scan.py`, `step0/`)
- **A mechanical survey** for coding projects, added to `step0_scan.py`, with no model call. It reports:
  - **size outliers:** files over 2,000 lines, or over 5× the project's median;
  - **hotspots:** the files touched by the largest share of commits in the last 30 days (`git log --name-only`);
  - **duplicate concepts:** the same regex or literal found in more than 3 files, such as status words, trunk names and
    env sniffing (the same scans as the boundary lints);
  - **churn without growth:** files edited often with little net change;
  - **twin copies:** byte-identical files (`scripts/kit.py` vs `.kit/kit.py`).
- **Output:** `.board/memory/architecture.md` (≤ 40 lines), plus a seed set of module owners for `decisions.md` and
  `carte`.
- **Tests:** `tests/test_step0_architecture.py` on a fixture repo with a planted monolith, hotspot and twin.
- **Accept:** run on `board` at its pre-cleanup commit `05e7ddea`, it names `scripts/kit.py` as the top problem.

#### P5.1b Step 0 reads the whole project, wherever it lives (owner, 2026-12-08; parallel-safe: `step0_scan.py`, `kit/kitcore/_map_*.py`, `step0/`)
Built on what step 0 already has, never beside it: `detect_mcp_readers` (`MCP_READER_RULES`: Microsoft 365, Outlook,
Gmail, Drive, Notion, Linear, found from links and configs), the M9 inventory in `.board/map` + `workflow.md` (runners,
remotes, services, data sources, browser profiles, secret locations, each with a check or a browser probe), and the M4
readers (code, Power BI, Markdown/LaTeX/Word, any folder).
- **What it lacks today:** the connectors are a fixed list guessed from text, not the ones this session has; a found
  link is named, never read (no Google Doc, Sheet, Drive folder, Claude Project, Notion page reaches a reader);
  `.xlsx`, PDF and slides are listed by name only; a source nothing can read is silent.
- **1. Where it lives.** Step 0 asks once ("where does this project live?") and adds what it finds in the repo. Each
  answer becomes a `source` thing in the M9 inventory (kind, URL or ID, owner, who can read it): `workflow.md` stays
  the one page with the links to everyone and everything.
- **2. How each is read, in this order:** (a) a connector this session actually has (the AI lists its own tools; the
  six rules become a table of URL patterns to connectors, open-ended); (b) an export or API the project already uses
  (`gh`, `gcloud`, a CLI on the runner list); (c) a browser, as the last resort: Playwright on web, Claude in Chrome
  on the owner's machine, Antigravity's Chrome on `agy`, with the browser profiles M9 already finds; (d) the owner, in
  one question naming what to export or share. The steps per kind of source live in one guide (`step0/sources.md`),
  not in code: the AI fetches, because no script can call a connector.
- **3. A snapshot the readers run on.** Whatever is fetched lands in `.board/sources/<source>/` in a readable form
  (Docs → Markdown or `.docx`, Sheets → `.csv`/`.xlsx`, PDF → text, a chat → Markdown), with a `manifest.json`: origin
  URL or ID, version or modified time, when, by which route, and **what could not be read and why** (a Claude Project
  is read only in part: from one chat the AI sees its instructions and the files in that chat, never a list of all of
  them). The M4 readers run on it unchanged; three small readers are added: spreadsheet contents (sheets, headers,
  row counts, cross-file formulas), PDF text, slides.
- **4. Back to the source.** Every thing and card keeps its origin link, so the board points at the live file, not
  the copy; `--check-external` asks "changed since the snapshot?" from the version in the manifest.
- **Output:** the same as today plus the sources: `workflow.md`, `.board/map`, `architecture.md`, `carte`, the first
  memory, and the confirmation question listing every gap.
- **Tests:** a fixture per route (a fake connector export, a fake browser capture, an owner-dropped folder): each
  reaches the readers, and a source nothing could read shows as a gap in `workflow.md` and the question, never as an
  empty section.
- **Accept:** on Harmonize, step 0 lists its Hugging Face store and GitHub as sources with a route each, and every
  gap is named.

**When Phase 5 starts:** P5.1 is parallel-safe and may run any time after P1.1. P5.2–P5.4 start after P4.4, once the
rebuilt kit has landed at least 10 real steps with no new self-policing train opened. They change how the
orchestrator chooses work, so they must not ride on an unproven base.

#### P5.1c The carte and the step-0 survey are measured blind (`map3`; owner, 2026-12-08)
- Source: the flattening audit (`docs/cleanup/flattening-audit-2026-12-08.md`, owner 2026-12-08). `map3`'s blind A/B quality bar was deleted with `map_ab` in P3.3; nothing measures whether the carte or the
  survey helps a model answer questions about a project.
- Rebuild the measurement on `carte`: the same questions answered with and without the carte, graded blind, on two
  real projects (this repo and Harmonize); the bar is the one `map3` set. It runs on demand and its numbers are kept.

#### P5.2 Pillars and contributions
- **`.board/memory/pillars.md`**: 3–8 pillars. Each has an id, a name, one line of what it means, the modules it owns
  (from `carte`), its rank, and its last contributions.
- **Every train** gets a `pillar` field (`kit.py trains new <id> --goal … --pillar <P>`). A train opened with no pillar
  gets the one P5.3 assigns, shown in the brief.
- **Contributions:** at `land`, the part's post gets
  `contribution: {pillar, kind: strengthens|repairs|extends, what: "<one line>"}`, which `kit.py done` asks for in the
  report.
  - **A fix is `repairs` on the pillar it repairs, never a pillar of its own.**
  - "Bugs", "fixes" and "kit guards" are not allowed as pillar names (a fixed list in `distil.py`).
- **Pillar strength is what was added, not how many parts there were.** `state.pillar_view()` lists each pillar's
  contributions over the last 30 days by kind. The card shows the `what` lines, not counts.

#### P5.3 Automatic pillar distillation (the D8 engine)
- **When:** `distil.run()` (P4.1) gets a second job, run at every landing.
- **What it clusters:** the contributions' `what` lines, train goals, and the modules each part touched.
- **When it proposes:**
  - a new pillar, when a cluster of at least 3 contributions over at least 2 trains fits no existing pillar;
  - a merge, when two pillars share most modules;
  - retiring a pillar, when it has had no contribution in 60 days.
- **How it applies:** at once, to `pillars.md`, as one commit on the landing, with a veto tap on the card (as for
  principles).
- **Ranking:**
  - It adapts: the owner's explicit order first (a drag on the card, recorded as `owner_rank`), then how recently the
    owner talked about the pillar (comments, Likes, questions).
  - Part counts never raise a pillar's rank.
- **First run:** seeds the pillars from `architecture.md` (P5.1), the README and the last 90 days of trains.
- **Tests:** `tests/test_pillars_distil.py`:
  - a new pillar is proposed after 3 contributions across 2 trains;
  - a "bugs" cluster is folded into the pillars it repairs;
  - a veto is never re-proposed;
  - rank ignores counts.

#### P5.4 Priority by pillar; sprawl and fix-takeover signals
- **The queue ranks parts by pillar** (`state.queue_rank`, P1.3). For each part it uses:
  - the rank of the pillar it strengthens;
  - how weak that pillar is (few `strengthens` lately);
  - the owner's explicit priority, which always wins.
- **Three signals**, each one line in the orchestrator's brief, never a refusal:
  1. **Sprawl:** a new train or part whose pillar is unknown, or a pillar outside the top 5 starting its third train
     this month.
  2. **Fix takeover:** `repairs` > 40% of all contributions over 7 days, or one pillar's repairs larger than its
     strengthens for 2 weeks. The line names the module most repaired, and the step 0 survey checks it again
     (the monolith case).
  3. **Identity drift:** most contributions in 30 days go to a pillar the owner ranks below 3.
- **Tests:** `tests/test_pillar_queue.py`:
  - ranking follows the pillar order and owner overrides;
  - each signal fires on a fixture of this week's real posts, where meta trains dominate.

---

## 5. Tests and lints

### 5.1 Words per area (for the runner)
`platform`, `state_truth`, `board_scope`, `boundaries`, `guard_hook`, `stage_gate`, `save_on_stop`, `observe`,
`task_sync`, `landing`, `resume`, `carte`, `install`, plus the existing UI suites (`board_local`, `page_layout`,
`page_speed`, `page_ux`, `kit_cards`) whenever a PR touches `kit/board/`.

### 5.2 `tests/test_boundaries.py` (each rule names its decision in `decisions.md`)
| Id | Rule | Added in |
|---|---|---|
| B1 | `git` subprocesses only in `common.py` (shrinking allowlist) | P1.1 |
| B2 | runtime env vars and platform-name comparisons only in `platform.py` | P1.2 |
| B3 | `status` field reads only in `state.py` / `board_store.py`; trunk-merge regex only in `state.py` | P1.3 |
| B4 | `ArtifactData`, prefixes, `repos/`, board URL only in `board_store.py` | P1.4 |
| B5 | no literal collection in `ArtifactData` examples in `kit/**/*.md` | P1.4 |
| B6 | no file writes under `.kit/run` except through `common.run_dir()` | P2.6 |
| B7 | `kitcore` modules import only `common`, `platform`, `state`, `board_store` downward (no cycles) | P3.4 |
| ~~B8~~ | ~~`kitcore/*.py` ≤ 900 lines~~: removed 2026-12-09 (R18: no measurement, no owner signal; the size is reported by `cleanup_metrics.py`) | P3.4 |

The lints are AST/regex scans over the source tree and run in under 2 s.

### 5.3 Meta-tests to remove (when their mechanism goes, never before)
- **Prose in guides:**
  - `test_platform_matrix` prose checks, and `test_intent_first::test_reflect_*` and `:120-141` (P1.2/P2.2).
  - `test_intent_run:329-335`, `test_cl28_brief:383`, `test_cl32_roles:380`, `test_cl49_orchestrator_owner::test_the_guides_never_send_a_report_to_the_fixed_name`,
    `test_cl62_start_now_stop:192`, `test_landing:816`, `test_map6_modules:313` (P3.5).
  - `test_launch_runtime::test_I3_*`, `::test_stress_I3_*`, `test_sw1::test_I9_*`, `::test_I6_*` (replaced by the
    render test), `test_sw2_reach` (P3.3), `test_ts1::test_I6_*`, `test_new_install::test_no_session_is_sent_to_read_a_guide_resume_prints`,
    `test_resume_one_prompt::test_the_guide_is_the_platforms` (P3.2/P3.5).
- **Caps:** `test_map6_modules::test_I8_*` (the 200 lines, P3.3), `test_red_lr1_lean_resume_3`, `test_ms1::test_I5_*`,
  `test_train_and_task_train::test_brief_is_two_lines_a_step` (P3.2/P2.5).
- **Live ledger:** `test_em2::test_I8_*`, `test_red_em2_ledger_checks_3::test_I3_*`/`I6`, `test_cu1::test_stress_I7_*`,
  `test_m10::test_I3_*`, `test_em1 I8`, `test_memory_checks::test_the_kits_lessons_name_their_checks` (P4.1); their job, "no active entry without a live check", moves to `tests/test_rules_kept.py`, which checks the ledger's links, not its wording.
- **Retired mechanisms:** `test_ts1::test_stress_I3_*_failfast_is_gone`, `test_cl36_post_body::test_no_copy_of_the_old_wording`,
  `test_sw1::test_stress_I6_*`, `test_cl30_kit_scripts::test_a_tag_no_longer_lets_an_inline_prompt_through`,
  `test_cl77::test_I5_old_launch_form_still_read` (with their phases).

### 5.4 Moved code and test patches
When a function moves to module `M`, a test that patched `kit.<name>` changes to patch `M.<name>`. The moved code must
call its collaborators through the module (`board_store.get(...)`, not a name it imported), so that one patch point
works. For globals: tests call `kit.configure(root)` (it sets `common`), instead of assigning `kit.ROOT`. Each move PR
lists the test files it had to edit for this, and nothing else.

---

## 6. Risks and what to do about them

| Risk | Sign | Response |
|---|---|---|
| A move changes behaviour by accident | a fixture's output differs | Diff `resume`, `artifact post` and `queue` outputs on fixtures before and after (each move PR attaches them). |
| Consumers (Harmonize) break mid-cleanup | the owner sees a broken page | Harmonize is updated only at P4.3. Until then, `--update` from `main` is not run on consumers (Antigravity checks before any republish). |
| Tests that load `.kit/kit.py` by path miss `kitcore` | ImportError in a temp `.kit/` | The P1.1 bootstrap; temp-install helpers in tests copy `kit/kitcore/` too (P1.1 updates `test_board_token:164`, `test_checkout_fresh:167`, `test_cl62:206`, `test_cl37_usage:320`). |
| The hard Stage 1 gate becomes the new refusal loop | `metrics.refusals_per_step` rises after P2.2 | The audit is machine-generated; the refusal says exactly one command. If the p90 exceeds 2, open a `change:` PR on the gate, not a new guard. |
| The shared Artifact board is still hit by a prompt-driven agent | a write outside scope in `observe.jsonl` | `guard.py` 3a refuses it in all cases; P0.3 lands that before anything else. |
| The cleanup sessions are blocked by the kit's own hooks | a refusal from an old hook | § 0.1 rule 7 (`KIT_ROLE=owner`, `wip` off). Report it in the PR; never work around it with `--no-verify` or by editing settings. |

---

## Appendix A: what happens to each hook

| Today | Goes to | PR |
|---|---|---|
| kit_guard | guard.py | P2.1 |
| kit_orchestrator_guard | guard.py (launch check, scope); the rest is dropped | P2.1 |
| kit_brief_guard | dropped (brief injected) | P2.1 |
| kit_say_it_once | guard.py (length only) + stage_gate (guidance line); the rest is dropped | P2.1/P2.2 |
| kit_intent_gate | stage_gate.py | P2.2 |
| kit_session_start | stage_gate.py (SessionStart) | P2.2 |
| kit_wip | deleted | P2.3 |
| kit_stop, kit_web_save, kit_usage, kit_pre_compact, kit_queue_stop | save_on_stop.py | P2.3 |
| kit_activity, kit_loop, kit_owner_signal | observe.py | P2.4 |
| kit_notify, kit_cards_reminder, kit_board_up, kit_board_typing, kit_board_guard | board_store / clerk | P2.4 |
| kit_task_train | task_sync.py | P2.5 |
| kit_memory_jit | stage_gate PreToolUse (just-in-time entries) | P4.1 |
| kit_config (library) | board_store | P2.6 |

## Appendix B: what happens to each `done` check (`kit.py done()` `:8678`)

| # | Check | Fate |
|---|---|---|
| 1 | `_get_post` | keep |
| 2 | `send_form` (form syntax) | replace with `audit` recorded |
| 3 | `check_done` | keep the "report filled" part only |
| 4 | `check_asked` | retire |
| 5 | `check_his_words`, `plain_notes` | retire |
| 6 | `check_intent` | retire (replaced by the audit) |
| 7 | `pieces_unchecked` / 12 `pieces_open` | keep, as one check |
| 8 | `found_work_errors` | retire |
| 9 | `record_step_fix` | retire |
| 10 | `scan_fix_commits` (warn) | retire |
| 11 | `decision_breaks` | retire (the boundary lints replace it) |
| 13 | `check_real_project` | keep only where `platform` says a real-project run is the part's job |
| 14 | `check_carried` | keep |
| 15 | `check_trunk_merged` | keep |
| 16 | `check_map` | retire (P3.3) |
| 17 | `check_reach` | retire (P3.3) |
| 18 | `git_copy_has` | keep only for `board_io=git_mirror` |
| 19 | `prove_check`, `intent_coverage` | replace with "scoped suites + boundaries green" |
| 20 | `goal_test` (G1) | retire; the `[cross-entry]` test from the audit takes its place |

## Appendix C: the runtime sniffing to remove (P1.2)

- **`scripts/kit.py`:** `ACTOR_ENV` 740, `whoami` 3339, `my_device` 3354, welcome 2928-2976 and `post_welcome` 3036,
  `_active_cli` 8816, `_launcher` 8825-8835, `review` 8969-9050, `launch` 11635 and 11805, 10961, 16147, 16930,
  `_launch_workflow` 15201, `guide` 15662, 16313, `main` 17839/17841.
- **`kit/`:** `handover.py` 59/80/89/92/94/102/131/136/257, `web_takeover.py:94`, `landing.py:725`.
- **`kit/hooks/`:** `kit_board_guard.py:45-49`, `kit_session_start.py:74`, `kit_task_train.py:73`,
  `kit_web_save.py:15`, `kit_pre_compact.py:277`, `kit_cards_reminder.py:39`, `kit_intent_gate.py:180`,
  `kit_memory_jit.py:55`.

## Appendix D: status and "landed" functions (P1.3)

1. **Vocabularies → `state.Status` / `state.is_closed`:**
   - `_CLOSED` / `_status_rank` 2251/2254, `_CLOSED_CARD_STATUSES` / `_is_card_done` 4310/4313, `_step_open` 9533,
     `_open_step` 10673, `STEP_DONE` / `CLOSED` / `HELD` + `step_state` 13423/13428, `step_box` 13445, `review_due`
     13454 (→ review)
   - `kit_cards.post_state` (`kit/board/kit_cards.py:219`), `post_gate.is_complete` / `is_step` / `proved`
     (`kit/board/post_gate.py:56-77`), `mcp_stdio.py:157`, `access.py:258`, `kit_orchestrator_guard.py:320`
   - `merged_branches` 3291, `step_facts` 10025
2. **Landed → `state.landed`:**
   - `landed_stamp_true` 12222, `own_on_trunk` 12311, `own_off_trunk` 12342, `stamp_holds_own` 12353, `stamp_fact`
     12397, `integrated_commit` 12425, `landed_open` 12440, `own_landed` 12456, `landed_on_trunk` 12470,
     `integration_state` 12584, `_on_trunk` 12673, `own_work` 12678, `trunk_fact` 12691, `post_fact` 12737
   - `kit/landing.py` `land()` 363-384 and `_landed` 486
   - `step_own_commits` 12192 stays as the private source.
3. **Stall → `state.stalled`:** `_train_lines` 13310-13333 (30 min) and `post_fact` `STALL_MIN` (120).

## Appendix E: board writers to route through `board_store` (P1.4)

- **`_board_write` callers:** 3214, 4548, 4551, 6906, 6992, 8495, 8579, 8584, 8634, 8668, 8770, 8956, 9036, 9513,
  9527, 9615, 10397, 10564, 10631, 10711, 10748, 10839, 10872, 10878, 12063, 12572, 12573, 12636, 12646, 12656, 12817,
  12908, 12967, 12982, 13567, 15037, 15047, 15894, 15938, 16352, 17658, 17797.
- **HTTP (`_board_request`):** `receive` 951, `reconcile` 1400/1412, `artifact_ingest` 2439, `post_welcome` 3054,
  `cards` 9137, `_local_update` 11026, `_launch_in_clone` 11338, `outside_link` 11430.
- **SQLite:** `_db_identity` 262-270, `sync_db` 313-447, `reconcile` 1355, `_copy_board_db` 5727.
- **Git mirror:** `sync` 171, `publish` 959, `_ms_save` 1007, `mirror_write` 1191, `_write_leader_doc` 1918; `keep`
  15770 and `launch_git_copy` 11910 (through `web_takeover.py save`).
- **ArtifactData plans:** `read_calls` 2475, `_post_plan` 2569, `_comment_calls` 2630, `batch_calls` 2674,
  `artifact_posts` 2703, `artifact_fields` 2780, `mark_new_post` 2551, `launch_mark` 2833; printed at 9690, 10625-10657,
  11639, 11652, 12832, 17637.
- **Outside `kit.py`:** `kit_artifact_sync.py` (`assets` `:622`, `boards` `:221-223`), `kit_board_typing.py:32`, and
  the agent prompts in § 2 item 9.

## Appendix F: open board steps (board-mirror, 2026-12-05) and what the cleanup does with each

**Built in:** the step's goal becomes part of a cleanup PR's design and acceptance checks, and that PR closes the post.

| Post | Its goal | Built into |
|---|---|---|
| `bt2` BT1's gaps (held steps follow facts, only own commits land a step) | one landed fact | P1.3b (`state.landed`, `post_fact`) |
| `cl70` a merged step shows landed (the reviewed commit on main counts) | same | P1.3b |
| `bt3` many changed posts go to the page as one batch | batched board writes | P1.4 (`board_store.batch`, used by `follow_facts`) |
| `dw1` every printed Artifact write has its db_write fallback | one write path | P1.4 (`ArtifactPlan` emits both forms) |
| `ow1` a part writes only its own post (CL59) | write scope | P1.4 + P2.1: a part session's `scope()` is narrowed to its own post and its comments |
| `q-of1` OF1's orchestrator writes | same | P1.4 (orchestrator writes go through `board_store`) |
| `r1` Antigravity on the web: profile | a platform | P1.2: a capability row `agy_web` (only values, no code) |
| `r2` Gemini tasks: profile | a platform | P1.2: a capability row, once measured |
| `cl74` a part starts its own review at Done; a redirect goes back to it | review flow | P1.5 (`review.start` from `done`, the redirect goes to the part's session) |
| `cl75` review only what a test cannot judge | review rule | P1.5 `needs_review`: milestone, or the audit marks a manual case, or the step touches a module another pillar owns |
| `rv1` a step's intent decides its review | same | P1.5 (read from the audit instead of the intent) |
| `cl65` a re-review's commit is the one `land` checks | review record | P1.5 `review.record(commit)` + P3.1 `land` |
| `cl46` end_session says why a push failed | never hide an error (R8) | P2.3 (`save_on_stop` prints git's reason) |
| `bl1` every breach logged from the transcript | failures recorded | P2.4 (`observe`) + P4.1 flow step 1 |
| `bg1` the orchestrator never blocks (land/done/tests in the background) | non-blocking orchestrator | P3.1: `kit.py land --bg` / `done --bg` are explicit flags; the result arrives in the next brief (`resume`), never through a task checkbox |
| `rg1` a part's end_session never merges onto main | review gate | P3.1: `end_session.py` for a part pushes its branch only; `land` is the one way onto main |
| `cl63` a takeover sets the step's runner (`launch --take`) | runner record | P3.1 |
| `r8` queue and launch enforce cross-step prerequisites | queue truth | P3.1 (`blocked_by` read by `state.queue_rank`) |
| `ls3` a takeover reads only what changed since the last hand-over | short start | P3.2 (`resume.brief` delta since `handover-from.json`) |
| `cl66` two orchestrators keep their own address | sessions | P3.4 (`sessions.py`) |
| `qu2` shared registries can never conflict | no hand-kept registries | P3.3 (carte generated) + B-lints + the append-merge driver |
| `cl86` tests from partial fixes and suites over 10 min are deleted | lean tests | P4.2 + § 5.3 |
| `m12` the owner's design decisions are never silently undone | decisions kept | P0.3 `test_rules_kept` + P4.1 (`D*` always shown) + `decisions.md` lints |
| `m18` the ledger's repeated fixes become valves in the code | memory → checks | P4.1 flow steps 3–4 |
| `fb1` a bug goes to the step that caused it, or the open bug step on its module | fixes attach | P4.1 flow step 3 + P5.2 (`repairs` on the owning pillar/module) |
| `m2` install draws the first map | first architecture view | P5.1 (step 0 survey) + P3.3 (`carte` at install) |
| `r9` a new step is compared with open steps by what it is about | overlap by meaning | P5.4 (pillar + modules) + P3.1 (module overlap); port from `origin/r9` (11 functions, audit 2) |
| `failures-2026-12-05` every failure of the day | evidence | an input to P0.1's baseline and P4.1's seed run |
| `ia2` close the posts IA1 put on main | hygiene | P0.2 |

**Superseded:** the plan removes the mechanism the step was fixing, so the step is closed.

| Post | Why it is closed |
|---|---|
| `rm2` a red is filed only when main really fails | P0.3/P3.1 stop filing RED posts at all |
| `cl84` resume's agy lines match the tests | P3.2 rewrites resume; P1.2 removes mixed platform text |
| `gt1` goal-test finds a case's tests | `goal_test` is retired (Appendix B) |
| `m17` a session ignoring say-it-once is logged | the "·" retry is dropped (P2.1) |
| `bl2` a breaching agent is stopped, freed only by the orchestrator | lockouts are removed (P2.4); the loop breaker stops the session cleanly |
| `map2v`, `map3`, `map4`, `q-map4` | the map is retired for the generated carte (P3.3); map3's "traps" idea goes to P5.1's survey |
| `rd-relaunch-redo-twice…` | its cause (a part's session ended before `done`) is handled by P2.3 checkpointing |
| all 22 `Red on main: …` posts | P0.2 step 1 rechecks each; false reds closed, a true red becomes one ordinary fix part |

**Owner questions:** the ones the plan answers are closed with that answer; the others stay open.

| Question | Status |
|---|---|
| `q-ls4` how should a stage be enforced | answered: D3 |
| `q-resume-s-size-bar` 20,000 or 30,000 | answered: P3.2 (≤ 3,000 bytes, no folding) |
| `q-bl1` BL1 stopped itself on a false alarm | answered: lockouts removed (P2.4); free it now in P0.2 |
| `q-two-autonomy-settings…` | answered by the owner already; closed in P0.2 |
| `q-fb1-and-st1…` | FB1 is built in (above); ST1 is still open |
| `q-st1` where should fresh-session trials run | **still open**: proposed to run on Antigravity locally, after P2.6 |
| `q-cl77` attach Harmonize for its real-project check | **still open**: done by Antigravity locally in P4.3 |
| `q-nl1` may the kit open and merge a PR on GitHub for each land | **still open**: if yes, it is a `land` option in P3.1 |

**Kept as features after the cleanup** (not structural; they wait for P4.4):

| Post | Note |
|---|---|
| `em4` a question's default is the owner's predicted choice | needs the ledger flow (P4.1) first |
| `r3` the kit suggests where a step runs | needs capabilities (P1.2) + `device.py` |
| `r9-a-test-run-too-long…` run a long test on Claude Code web | needs capabilities + `board_store` |
| `cl68` Harmonize in every web session from the start | an environment setting, not kit code |
| `cl69` a real-project run is done where Harmonize already is | `check_real_project` is kept by capability (Appendix B #13) |
| `r1-…-mac` macOS install guide for Antigravity Desktop | documentation |

