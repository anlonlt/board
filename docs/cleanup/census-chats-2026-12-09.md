# Census of the owner's asks in CHATS: what was skipped (owner, 2026-12-09)

**Question (owner, 2026-12-09):** which of his asks said in chats were never built, never recorded in the ledger,
never planned and never rejected with a reason? The board's own words are in `docs/cleanup/audit2-round2-records.md`
(O1-O84). This census does not repeat them. Read-only: no repo file was edited, nothing was written to the board, no
suite was run, nothing was pushed.

**Read at:** `~/board-v1a`, branch `cleanup/plan-V1a-stage-tasks` at `3732ec368`, fetched. It is 0 commits behind
`origin/main` (`353d4b4ef`) and 5 ahead. Those 5 commits are plan-only: V1a, N1-N5 and rule 6. Where a row depends on
them, the row says "unmerged branch".

**Classes:** the same as the board audit's, plus the ones the brief asked for.
- **PRESENT:** built. The row cites file:line or a test.
- **PLANNED:** a plan step. The row cites it.
- **PARTIAL:** part of it is built. The row says which part is missing.
- **LEDGER ONLY:** the rule is written down, but nothing enforces it.
- **REJECTED WITH A REASON:** this includes asks that his own later words replaced. The row cites where.
- **LOST:** none of the above. The row names the places searched.
- **Non-ask:** a pure question, a Like, or a "why didn't you" with no new ask.

`T` = `kit/board/board.template.html`, `S` = `kit/board/shim.js`, `B` = `kit/board/board_server.py`,
`PLAN` = `docs/CLEANUP-PLAN.md`, `L` = `.board/memory/ledger.md`, `AL` = `.board/memory/archive/ledger.md`.

## Sources, counts, scope

| Source | Read | His messages | Out of scope (project content) | Not his words | In scope |
|---|---|---|---|---|---|
| Claude Code CLI transcripts `~/.claude/projects/*/*.jsonl` (`type == "user"`, not `isMeta`, text only, 25+ chars, not starting `<` or `/`, from 2026-11-13) | 363 entries; 321 after removing exact duplicates (a resumed session repeats its history). 2026-11-13 to 2026-12-10 | 277 | 61: Harmonize data and audio work (C1-C63), the Epic musical question (C300). Counted, not classified | 44: prompts the orchestrator wrote for parts, reviews, clerks and probes ("Your prompt is …", "Hook test …", "Run this Bash command …"), plus 2 "[Request interrupted]" | 216 messages |
| Antigravity CLI `~/.gemini/antigravity-cli/history.jsonl` (`display`, no `/` commands, 25+ chars) | 308. 2026-10-20 to 2026-12-10 | 308 | 66: the Kindle exporter and the CAS file (G1-G33), the French app's card workflow (G34-G62, G259-G260), streamrip (G63), the Opus question (G245) | 0 | 242 messages |
| `origin/kit-usage:chats/*.md` (fetched; 2 files, 2026-12-09) | 2 chats, one "Owner" turn each | 0 of his own. Both "Owner" turns are a prompt an agent wrote, and each quotes his one ask: "start a new conversation that does the full phase 4 …" | 0 | 2 | 1 ask: PRESENT (Phase 4 done, merged in PR #6, `353d4b4ef`) |

**What could not be read:**
- **Claude Code on the web, before 2026-12-09.** Those chats are not on this machine, and `kit-usage` only holds them
  from 2026-12-09. Several ledger entries quote such chats ("2026-12-05, the owner in chat", D7; "2026-12-04", MS1).
  Those quotes were seen only through what the agents wrote down. No guess is made about the rest.
- **The Claude desktop app and claude.ai chats.** Not on this machine.

**Secrets:** C4, G3, G35, G38 and G307 hold credentials (two GitHub tokens, an Amazon password, a database URL). They
are not quoted here. `scripts/usage.py:1617-1635` redacts token shapes before a chat log is pushed.

**Merging:** the same ask said several times is one row, with every id and date. The 458 in-scope messages give
**86 distinct asks** about how the kit and agents work. The board-page and viewer asks give **77 more**: those
were checked in a separate pass, with the same method, over T, S, B, the page tests, PLAN, both ledgers and
`git log --all -S`. About 190 in-scope messages are non-asks (questions, "go ahead", "push", status checks, insults
with no ask). 25 are one-off orders or bug reports, such as "fix it", "merge both" or "the funnel is down". Those
were fixed in place and are not rows (see the end).

## Counts per class (distinct asks)

| Class | Kit, workflow and agents | Board page and viewers | Total |
|---|---|---|---|
| PRESENT | 67 | 70 | 137 |
| PARTIAL | 7 | 4 | 11 |
| PLANNED | 6 | 2 | 8 |
| LEDGER ONLY | 1 | 0 | 1 |
| REJECTED WITH A REASON (including replaced by his own later words) | 5 | 1 | 6 |
| LOST | 0 | 0 | 0 |

**The headline:** no chat ask is LOST in the strict sense. Every one is built, planned, ledgered or answered by a later
decision. What his chats did lose is **reach**:
- **The rule stops short of a whole feature.** The script reflex got a report, but neither its rule nor its detector
  was built.
- **The fix stays in one place.** The connector deny went into this repo only, not into install, step 0 or Harmonize.
- **A check was built, then archived with no stated reason.** "Every limit is measured" (MS1) is the case.
- **A feature was parked on a list.** Appendix F "kept as features" never became a step: `r3` and `r9`.

These are the PARTIAL and parked-PLANNED rows below. They match the problems he names: parts that never do the full
extent of the job, and fixes that do not reach the other places.

---

## PARTIAL (most important first)

| His words (short quote) | Date(s), source | Class | Evidence (what is built / what is missing) |
|---|---|---|---|
| "for AI to have the reflex to automatically script anything that it might deem useful, anything that that AI thinks is probable it would be reused" / "if an agent … does a manual task they have a moderate certainty that it would be repeated, that they write a script for it" / "Why wasn't my ask logged?" | 2026-11-26 17:52 (C190, CC `59faa99a`, also in `eb226317`); 2026-12-10 01:52 and 01:59 (C320, C321, CC `6ca9b8e3`) | PARTIAL | **Built:** the report only. M6 `scripts/usage.py repeated_sequences` and P4.1b `distil.usage_lines`. **Missing:** the rule and a detector that would catch manual work. Planned only as **N5** ("Work done by hand again becomes a script: the rule (his words of 2026-11-26) and its detector at Stop", PLAN §0.3), which exists only on the unmerged branch `cleanup/plan-V1a-stage-tasks` (`31734fa3a`, 2026-12-09), not on `origin/main`. **Not in L or AL** (grepped "script", "reflex", "by hand", "manual") |
| "is anything based on arbitrary limits or is everything based on actual established limits ?" | 2026-12-09 22:02 (C302, CC); the earlier ask quoted in MS1: 2026-12-04, "Is the principle applied generally to everything? It's been something I've been asking to be done quite often" (a web chat, not on this machine) | PARTIAL | **Built and then unchecked.** MS1, "every number in the kit names its measurement; a guessed one is refused" (`43a92e884`), with `tests/test_ms1_measured_limits.py`. **P4.2 (`736205b32`, 2026-12-09) deleted that test and moved `limits_audit.py` to `scripts/archive/`** under "Scripts and meta-test pruning". PLAN §5.3 lists only `test_ms1::test_I5_*` (one cap) for removal, so no reason is given for the rest. Today the ~120 `# signal:` / `# measured:` comments in `kit/` and `scripts/` stay, but nothing refuses a new guessed number. The only check left is narrow: L R18 (the resume bar, `tests/test_cu1_one_pass.py::R18Measured`) |
| "add the Vercel deny" … "shouldn't the connector deny be part of the install process, surveyed in step 0 ?" | 2026-11-26 01:53 and 02:47 (C166, C168, CC) | PARTIAL | **Built for this repo only.** It reached the board repo's own `.claude/settings.json` `deniedMcpServers` on 2026-12-04 (`302a97da7`, "Measured in CL42 … but never applied"), 8 days after the ask. **Missing:** `install.py`, `kit/` and `step0/` neither write nor survey it (grep `deniedMcp\|connector.*deny` there: none). The CL42 review's next step, "add the Vercel deny to harmonize's `.claude/settings.json`" (`board-mirror:board/comments/CR-cl42-…json:9`), was never done. On the same post the kit's reply says: "It passed because `kit.py done` checks the post's form …, not whether the task's scope is covered" (`cl42-reply-0112.json:6`). Searched with `kit.py find "connector deny install"` and `"deniedMcpServers"`, plus grep of L, AL, PLAN, `install.py`, `kit/`, `step0/` |
| "Fucking hell, who broke this again. And why does this keep breaking ?????" (the funnel); "why did my funnel stop working agian"; "is there a reason why its so unstable ?" | 2026-11-22 00:45-01:13 (G142, G146, G148, Gemini); 2026-11-26 22:14-22:23 (C230-C235, CC); 2026-11-27 04:04-04:06 (G291-G293, Gemini) | PARTIAL | **Built:** the funnel auto-setup (`kit/up:124-139`, `install.py:1352`) and re-taking a dead funnel (B:4304-4340, `tests/test_claims_notify.py`). **Missing:** `_take_funnel` swallows every error (`except Exception: pass`, B:4307). That breaks L **R8** ("Never hide an error"), so the next break is silent again. No ledger entry names the funnel's repeated breaks (grep "funnel" in L, AL: none) |
| "the loop breaker, if it doesn't add any dead weight" | 2026-11-25 23:44 (C162, CC) | PARTIAL | **Built:** a loop breaker (`309ba6ca1`), kept when lockouts went (PLAN App. F `bl2`). **Missing:** LG1's loop kinds were dropped. They come back only as **P2.4b** "LG1's loop kinds back, as notices", status `todo` (PLAN §0.3) |
| "the context of a rule … sets up a kind of mini enclosure … a series of rules get distillated into a principle … multiple principles revolving around a specific theme … get put into that theme … that the ai knows when it's relevant to visit" | 2026-11-24 08:55 (C135 §1, CC); 2026-11-24 03:04 (G248, Gemini: "approval only came when a lot of rules were distilled into principles") | PARTIAL | **Built:** rules to clusters to proposed principles, which he confirms or vetoes once (`kit/kitcore/distil.py:1-10`, P4.1). **Missing:** the theme fields above principles that an agent visits only when relevant. These are **P5.2 Pillars** and **P5.3 Automatic pillar distillation**, both `todo` |
| "board should be installable by anyone, so it shouldn't keep what we're internally testing how it works with harmonize" | 2026-11-24 06:37 (C129, CC) | PARTIAL | 29 shipped `kit/` files name Harmonize. Most are origin comments (`kit/end_session.py:2`, `kit/clerk/clerk_pending.py:2`), but `kit/kitcore/doctor.py:459-497` still reads Harmonize's story checker and its `## Next step` section as behaviour. No ledger entry and no plan step was found for removing project-specific code (grep "harmonize" in L, PLAN §3-4) |
| Board page (4 rows) | G114, G120, G180, G207-G208, G226, G237 (Gemini, 2026-11-21/22) | PARTIAL | See "Board page and viewer asks" below. The Link Reader exists on the Artifact only, though his rule is "i can't have something that works somewhere with no equivalent somewhere else" (G237). The phone header test still accepts 2 rows after he asked twice for one. The demo still says "Planned: PDF & audio" after both were built. Related trains have no drawn split |

## PLANNED

| His words (short quote) | Date(s), source | Class | Evidence |
|---|---|---|---|
| "The kit should also be able to proactively suggest such a thing based on the remembered devices and platform available … (or usage with assigning non sensitive research parts to lmarena for example)" | 2026-11-26 20:06 (C200, CC) | PLANNED, **parked with no step** | Board post `r3` "the kit suggests where a step runs". Its prompt was written (`docs/prompts/r3-the-kit-suggests-where-a-step-runs-from.md`, `180dc9de1`) but never built: there is no `tests/test_runner_suggest.py` and no code (grep `suggest.*runner\|runs_from` in `kit/`). PLAN App. F "Kept as features after the cleanup (… they wait for P4.4)". **P4.4 is done, and r3 has no row in §0.3** |
| "when tests are taking too long, then they should be reassigned to web" | 2026-11-29 23:46 (C291, CC) | PLANNED, **parked with no step** | PLAN App. F: `r9-a-test-run-too-long…` "run a long test on Claude Code web", in the same "kept as features, wait for P4.4" list, with no §0.3 row. Meanwhile D5 and D7 cap the run time (`scripts/run_all_tests.py:748` SUITE_LIMIT) |
| "its impossible for you to do 25 minutes of something and not save anything ?" | 2026-12-09 22:16 (C303, CC); also 2026-11-26 20:37 (C209, "save in your commit where the suite was at … resumable by any session") | PLANNED | The suite part is PRESENT: run progress is noted and pushed (`scripts/run_all_tests.py:663-669`). The work part is **P2.3b**, "The work-in-progress bound, without the race" (a 5-minute save under `refs/wip/`), status `todo`. Today a session cut mid-turn loses the turn (PLAN P2.3b) |
| "starting a new part would automatically load the stages as tasks … is the intent step similar to what would've been done with the plan tool" / "Any other native agent tools that could be integrated to board" | 2026-12-10 00:54-01:20 (C314-C317, CC) | PLANNED | **V1a** (stage tasks, `form` as the part's plan), **N1-N4** (questions, agy plan and walkthrough, wakeups and crons, `/code-review`). All are `todo`, **on the unmerged branch** (`22442012b`, `14abd0924`, `f9f69f181`) |
| "Aren't sessions supposed to look at trains before adding to them ?" / "Every new task should always be measured to all the other open ones" (the overlap half) | 2026-11-27 00:15 (C266, CC); 2026-11-26 22:47 (C244) | PLANNED (overlap by meaning) | Ranking by files and areas is PRESENT (`kit/kitcore/queue_order.py:24-30`, `queue_rank` :396). Overlap by what a step is about is **P5.4** (`r9`, PLAN App. F), `todo` |
| "I feel like it was easier to read board and review posts before the install" | 2026-11-25 08:01 (C154, CC) | PLANNED | Phase V (V1-V6, `todo`): "a Board the owner actually looks at" |
| Board page (2 rows) | G123, G152, G192 | PLANNED | Where-we-are and trains cards merged into Home; labels under titles (PLAN Phase V, V-d) |

## LEDGER ONLY

| His words (short quote) | Date(s), source | Class | Evidence |
|---|---|---|---|
| "agents … were randomly just putting a bunch of headers as posts, and for every header, they were just linking md sections" / "virtually all posts made kept going in the update lane" | 2026-11-24 08:55 (C135 §2, CC) | LEDGER ONLY (template text) | The lane half is PRESENT: the script picks the lane from the post's shape (`kit/templates/BOARD.md:24`). The body half is only a line in a template: "`body`: the whole result … `##` sections, tables" (`BOARD.md:65`). No check refuses a post whose body is only a link to a `.md` section (grep `post_gate.py`, `kitcore/form.py`, `_done.py`) |

## REJECTED WITH A REASON (including replaced by his own later words)

| His words (short quote) | Date(s), source | Class | Evidence |
|---|---|---|---|
| "if the suite fails, it should stop immediately where it failed instead of continuing on" | 2026-11-24 21:50 (C143, CC) | Replaced by his later rule | L **D7** (2026-12-05, "the owner in chat": "The suite command doesn't work if keep going is not added to it. Ever."). `scripts/run_all_tests.py:5,12` requires `--keep-going`. **Note:** the user memory `~/.claude/projects/-home-anon/memory/scoped-tests.md` (MEMORY.md line 3: "stops at first fail") still says the old rule and contradicts D7 |
| "In chat, . should be systematic" | 2026-11-22 22:48 (C109-C110, CC) | Replaced by his later choice | PLAN P2.1: "The single '·' closing line (CL14/CL60) is advice only, never refused at Stop: the owner's choice, 2026-12-08 (audit 2, #16)". F60 was re-pointed to the `send_message` length rule |
| "why is there constantly a kit card agent that runs ? … wasn't it only supposed to happen on claude code web ?" | 2026-11-26 08:16-08:19 (C180-C181, CC) | REJECTED WITH A REASON | L **D2**: "installed in every repo, computer installs too … because: Claude Code on the web opens any repo … (38b1803)"; "rejected: the agent only on web-only installs" |
| "do all of it, and remove the sub step mirroring" | 2026-11-22 20:25 (C81, CC) | Replaced by his later words | C157 (2026-11-25): parts follow their own task list on the board. A part's tasks are mirrored as pieces (`kit/hooks/task_sync.py:22-24`), and V1a extends this |
| "instead of pull requests, we can activately use the board … assign it to the web session runners" | 2026-11-25 23:44 (C162, CC) | Replaced by his later words | Runner posts with drop boxes are PRESENT (D1; `kit/templates/runner.md`). PRs remain the cleanup's record: PLAN §0.1 rule 7, §0.2, and his "open the pr, and save that you always have permission" (C306, 2026-12-09) |
| Board page: rename the lanes to action / question / idea | G111, G114, G120 (2026-11-21) | REJECTED WITH A REASON | Built in `38c6ee74a`, then reset in P3.7 (`a6cb36fcc`). PLAN glossary line 121 gives the reason |

## LOST

**None.** For every ask without a citation above, the searches were grep of L, AL, PLAN (including App. F), `kit/`,
`scripts/`, `install.py`, `step0/`, `tests/`, `AGENTS.md`, `README.md` and `docs/*.md`, plus `git log --all
-S/--grep`. `kit.py find` was also run for the closest calls ("connector deny install", "deniedMcpServers", "same
problem elsewhere", "measured not guessed"). Each such ask turned out to be built, planned or answered.

## PRESENT (kit, workflow and agents)

| His words (short quote) | Date(s), source | Evidence |
|---|---|---|
| "make is CLI agnostic"; "picking agy or claude first … should be part of the installer (the gui installer …)" | 2026-11-22 (C65, C67, CC); 2026-11-20 (G64, Gemini) | `scripts/twrp_wizard.py:10,50,300` (`--cli agy\|claude`); D3 |
| A cheap Haiku clerk relays messages "so that the orchestrator doesn't get bothered"; "the clerk is literally only for routing" | C67 (11-22), C124 (11-24); G224-G225 (11-22) | `install.py:149` (clerk: haiku); `kit/clerk/clerk_pending.py`; `kit/templates/clerk.md` |
| "how do you remove the playwrite dependancy ?" | C67 (11-22) | `kit/board/test_page.js:2`: any Chrome, Edge, Brave or Chromium via `kit/claude/page_driver.js` |
| "automatic context reset with just a saved, offloaded prompt"; "the Same session after a compaction shouldn't exist" | C71 (11-22), C136 (11-24) | `kit/handover.py:2` ("a context RESET, not a compaction"); `kit/hooks/save_on_stop.py:363-369` |
| "isn't the orchestrator limit supposed to be between 380 k and 400 k ?" | C80 (11-22) | `save_on_stop.py:369` (orchestrator 380k, clerk 80k) |
| The train is the offloaded task list: it doesn't die with the orchestrator, it is imported into the tasklist tool, and agy gets it too | C80 (11-22), C114 (11-22), C130 (11-24), C175 (11-26); G240 (11-23), G268 (11-26) | `kit/hooks/task_sync.py:1-27`; `kit/templates/orchestrator.md:155` ("a fresh orchestrator rebuilds the list from the board") |
| Post and prompt creation scripted; parts start from resume, not from written prompts | C85 (11-22), C155 (11-25), C157 (11-25), C206 (11-26), C279 (11-29) | `task_sync.py:7-10` (`step new` writes the post and `docs/prompts/<id>.md`); L F38, `tests/test_cl77_task_once.py` |
| Parts use the tasklist tool too, the orchestrator waits on them | C157 (11-25) | `task_sync.py:22-24` (a part's tasks become pieces on its post; agy `update_steps` too) |
| A log of every prompt, "so the kit can be accountable … self-aware of any deviation" | C210, C214 (11-26) | `docs/prompts/*.md` committed per step; `kit/kitcore/resume_cmd.py` "Kit commands skipped (last 24 h)"; L R21, `tests/test_p41c_breaches.py` |
| "Isn't the whole point full transparency, preferably on the board" (reviews) | C89 (11-22) | `kit/kitcore/review.py:261` `route_verdict`, :337 `record` |
| Collapsible headers, and the board learns which ones he opens | C91 (11-22) | `kit/templates/BOARD.md:87` ("Sections fold … The board learns which section names …"); page fold in T |
| A "break everything on purpose and make a test" step at every part, so he does not have to check; "tests scripts automatically being created at every change" | C92 (11-22), C135 §3 (11-24); G99 (11-20) | L F24; P3.1d, `tests/test_p31d_check_can_fail.py::CheckCanFail` |
| Every role knows what he can do on its platform | C133 (11-24) | `kit/kitcore/guide.py:123` `owner_lines` |
| One token, never re-entered, on any platform, branch or repo | C98 (11-22), C191 (11-26), C228-C229 (11-26) | L D3; `tests/test_board_token.py::…test_new_project_reuses_machine_token`; P0.7 `board_token.py forget` |
| The orchestrator knows from the board which parts started, died or finished | C106 (11-22), C278-C279 (11-29) | `kit/kitcore/board_facts.py:558` `session_life`; stalled lines `resume_cmd.py:409-411` |
| "Aren't hooks role dependant ?" | C113 (11-22) | `KIT_ROLE` in every `kit/hooks/*.py`; per-role limits `save_on_stop.py:369` |
| Every crash can be continued; web takeover; "any platform to be able to take over the work" | C114-C118 (11-22), C190 (11-26), C252 (11-26) | `kit/web_takeover.py`; `save_on_stop.py` (P2.3); `resume_cmd.py:186-196` (starts from the step's newest save) |
| Step 0 measures RAM per device and caps parallel sessions; web has no cap; the load per device is learnt; it watches live processes, not ghosts | C114, C117, C119 (11-22), C212 (11-26), C273 (11-29) | `scripts/device.py:1-22`, `--save`, `run --kind` learns; cloud: no cap (:335) |
| Per-role scoped resume ("the clerk needs only …, the parts only … the orchestrator only …"); one or two versions of resume | C123 (11-24), C134 (11-24) | `resume_cmd.py:332` `resume_role`; `--brief` and `kit.py start` delta (P3.2c) |
| "the git stays the source of truth"; the artifact is the web's interface, local is the CLI's; "the web session should compare artifact with GitHub" | C133 (11-24), C145 (11-25), C217 (11-26), C239-C240 (11-26) | L D4; `tests/test_cl16_board_in_git.py`, `tests/test_kit_copies_current.py` |
| "isn't there a setting during install of the kit of the level of autonomy ?"; "yes for full auto"; "Why are you even asking me ????" | C135 §2, C136 (11-24), C239, C247 (11-26); G106 (11-20) | `twrp_wizard.py:40,103` (autonomy); `guide.autonomy_lines`; L R17 `guard_rules.asks_choice`; L R6 |
| "if certain parts … aren't strong enough, then we'd need to just strengthen them instead of adding new parts" | C138 (11-24) | PLAN §0.1 rule 3 "Delete before you add"; L D6, `tests/test_em2_ledger_checks.py::D6NoNewStep` |
| Scoped suite only | C143 (11-24), C161 (11-25), C281 (11-29) | `scripts/run_all_tests.py:8-12`; L D7, `tests/test_ts1_no_full_suite.py` |
| "nothing should be taking 20 minutes"; partial-fix suites deleted | C208 (11-26), C292-C295 (11-30) | L D5, `test_em2_ledger_checks.py::D5ShortTests`; `run_all_tests.py:748` (a suite past the limit is rerun alone and failed) |
| "the suite would need to be session specific and not randomly depend on anything else happening on the computer" | C169 (11-26) | `run_all_tests.py:504,785` (each suite's own TMPDIR); :903 (the hooks' marks of the session) |
| ntfy shared by the funnel and the Artifact | C140, C142 (11-24) | `kit/notify.py`; `install.py` ntfy setup |
| Sessions named (lmarena, chrome); posts assigned to agents and owners | C140-C141 (11-24); G127 (11-21), G197 (11-22) | `kit/templates/runner.md`; `kit/board/access.py`; `tests/test_claims_notify.py` |
| The funnel listens to the newest port and is set up during install | C141 (11-24); G75 (11-20), G136, G146 (11-22) | `kit/up:124-139`; `install.py:1352`; `kit/kitcore/launch.py:84-122` |
| "The all checks are off by default should be adopted" | C162 (11-25) | `install.py:605` |
| "add the not-checked check to done" | C166-C167 (11-26) | `kit/kitcore/_done.py:8,29` (`not_checked`) |
| install and update carry every fix to Harmonize; "any process that makes sure everything is always up to date" | C167 (11-26), C182 (11-26) | `install.py --update`; `tests/test_kit_copies_current.py`; P4.3 (done, awaiting verification) |
| Start on the most recent work, never an old branch | C173, C178-C179, C238 (11-26), C279 (11-29) | `resume_cmd.py:186-196`; L D4; `kit/kitcore/checkout.py` |
| "which dumb fuck decided to make errors not show" (resume must stop hard; agy retries with BypassSandbox) | C183 (11-26); G280-G283 (11-26) | L R8, `tests/test_m15_startup_errors.py`; `kit/templates/part.md:11` (BypassSandbox). Exception: the funnel, see PARTIAL |
| "why does a part have 12 subtasks ?" … "you can add the split check"; "Isn't the train kind of long ?" | C184-C186 (11-26) | `kit/kitcore/guide.py:91` `split_lines`; `steps.split_check` |
| A map of any project, kept true by every part; "run water through the plumbing" | C190, C196-C198, C202 (11-26) | carte: P3.3, P3.3b, P3.3c, P3.3d done; `kit/kitcore/carte_flow.py` |
| A workflow memory, maybe a workflow map | C199 (11-26) | `workflow.md` in memory; `kit/kitcore/_map_workflow.py`; P3.3c `carte add/confirm` on `workflow.md` |
| "Stop touching the artifacts"; "Isn't there a check that makes sure kit adapted to a platform doesn't adapt all the other parts" | C204-C205, C216, C225 (11-26), C280 (11-29); G270 (11-26) | L F1, `tests/test_platform_matrix.py::TableContract`; P3.4c and P3.4d (capabilities, not platform names) |
| "Shouldn't a part report to the orchestrator that started it … unless it's been taken over"; "a difference between a takeover and randomly stealing" | C220-C221, C233 (11-26), C249-C250 (11-26) | `task_sync.py:422`; `kit/kitcore/launch.py:126` `step_holder`; P3.1b `launch --take` (`cl63`) |
| "Can parts run their own dones and tests before review on CLI ?" | C223 (11-26) | P1.5b `cl74` (a part starts its own review at done) |
| "would the git is one source repeated three times have prompted memory to provide a fix"; "So is three times optimal, or two times ?" | C240-C241 (11-26), C259, C265-C266 (11-27) | `kit/kitcore/memory.py:257` ("SAID TWICE"), :646 `plan_design` (a kind fixed three times, or a rule he said twice) |
| "Every new task should always be measured to all the other open ones … priority"; "order them in priority" | C243-C244 (11-26), C298 (11-30) | `queue_order.py:24-30` (the owner, 2026-11-26), `queue_rank` :396 |
| "Obviously restore what was broken"; "If there's an error, why wouldn't the orchestrator automatically get a part … on first notice ?" | C247 (11-26), C289 (11-29) | L D6; user memory `repair-damage-without-asking.md` |
| "which stupid fucker wrote the post without mentioning the fucking branch to test" | C257 (11-26) | `kit/kitcore/steps.py:289` (launch writes the branch into the post), `launch.py:626` |
| A drop box per post, and his ideas never reversed | C263, C265 (11-27) | L D1; P0.3 `tests/test_rules_kept.py` (`m12`) |
| "Why are things still getting reviews systematically?" | C277 (11-29) | P1.5b `review.needs_review` (`kit/kitcore/review.py:88`) |
| Double reads and rereading | C150 (11-25), C299 (11-30) | L O18 (`observe.py`, `tests/test_m16_orchestrator_errors.py::I10Waste`); L F38 |
| "Would a new install on an existing project hit any of the bugs …" | C150 (11-25) | P4.3 install migration and Harmonize dry run (done, awaiting verification) |
| "Can board MD not be transformed to just in time hooks and scripts ?"; "the kit's commands … on a need to know basis" | C153, C155 (11-25) | `kit/hooks/stage_gate.py` (JIT memory moved in, P4.1); `kitcore/guide.py` |
| "save that you always have permission" (to open PRs) | C306 (12-09) | user memory `github-token-and-prs-allowed.md` |
| "why is the consultant a lesser intelligent model ?" | G297 (11-27) | `install.py:149` (consultant: opus) |
| Two orchestrators: the local CLI one leads, the web one only assigns what is free | G299 (11-28) | `kit/kitcore/board_git.py:515` (leader lease), :147 (subordinate); P3.2d `cl66` |
| Step 0 reads past chats and infers palettes, autonomy and sprawl; a TWRP-style terminal installer | G106-G107 (11-20) | `step0/survey-chat.md`; `scripts/twrp_wizard.py:8,98-105` |
| Step 0 is workflow-agnostic and covers MCPs and connectors; "there should always be a github fork" | G220-G221 (11-22) | `step0/survey-universal.md:16-37`; `step0/survey-chat.md:103` |
| "a automatic skill setup … that automaticallly tells agy how the project works" | G70 (11-20) | `AGENTS.md`; `kit/skills/board`, `kit/skills/memory` |
| "the one line prompt should be the direct github link, with no instructions, on all ai platforms"; a write-up for LMArena | G101-G102 (11-20) | `README.md:125,134` |
| Per-AI welcome messages | G96 (11-20) | `kit/kitcore/welcome.py` |
| Two keywords: the repo name starts the workflow; `board` opens the board with the AI, but with no workflow | G138, G143 (11-22) | `kit/up:30,147-148` (`--board-only`); `install.py:1763` |
| "board keyword so that it opens up Claude instead of agy as the default" | C95 (11-22) | `twrp_wizard.py:300` (`--cli`) |
| Multi-user: share links with permissions, collaborators' AIs identified (model, effort), their work queryable | G193-G201 (11-22) | `kit/board/access.py`; B:544-545 (`model`, `effort`); `tests/test_access.py`; L D1 |
| "how can i delete shares … or do those expire automatically ?" | G195 (11-22) | P0.7 `board_token.py forget` (done) |
| A script that tests memory against beads and ProjectArchitect | G249-G250 (11-24); C122 (11-24) | `scripts/trials.py` (P3.8) |
| "wastn't there already a doctor implemented in the kit ?" | G248 (11-24) | `kit/kitcore/doctor.py` |
| "check if cl43 used all the necessary commands instead of doing anything by hand" | G271 (11-26); C253 (11-26) | "Kit commands skipped" (`resume_cmd.py`); `scripts/usage.py` audit; L R21 |
| "start a new conversation that does the full phase 4" (quoted in an agent-written prompt) | kit-usage chats (12-09) | PR #6 merged (`353d4b4ef`) |
| "why didn't the like wake anyone" | G74 (11-20) | `kit/templates/BOARD.md:91` (a Like goes to the orchestrator) |
| "why do you have to edit files on startup ?" | G90 (11-20) | P3.2c: `resume` writes nothing |
| "why are things like CL76 showns as done ? when they haven't even been started" | G301 (11-28) | P1.3b, one "landed" fact (`state.landed`) |

## Board page and viewer asks (separate pass)

70 PRESENT, 4 PARTIAL, 2 PLANNED, 1 REJECTED WITH A REASON, 0 LOST, 20 one-off fixes, about 45 non-ask messages. The 4
PARTIAL, 2 PLANNED and 1 REJECTED rows are in the tables above. The 70 PRESENT rows and the one-off list are in
`docs/cleanup/census-chats-2026-12-09-page-rows.md`. Each cites T, S, B or a page test.

## Not rows: one-off orders and bug reports fixed in place

"push", "merge both", "go ahead for the fixes", "fix it" (C127, C131-C132, C146, C151, C153, C185, C187-C189, C192,
C298, C308-C312). Bug reports: post 44 not seen (C170-C172), the wrong branch on restart (C176-C178), m1 never
messaged (C222, C233), the test-queue deadlock (C283), "Wasn't this supposed to be fixed" (C287-C288), the funnel down
(C230-C235: see PARTIAL), the agy runtime (G261-G295). Questions: comparisons with beads, Gastown, Storybloq, pad and
munder-difflin (C137, C147-C152, C158, C160; G104, G210, G252-G258), the cost of the 15-minute resume (C195), whether
reviews fit in the train (C91), the orchestrator's comment against the consultant's (C92), and "Will all the planned
implementations help …" (C319).

---

## Top 10 LOST or PARTIAL asks that would most help with his recurring problems

His problems are: bugs created all the time, parts created only to fix them, parts that never do the full extent of
their job, and the kit's own churn.

1. **The script reflex (C190, 2026-11-26; C320-C321, 2026-12-10). PARTIAL.** Only the report was built
   (`usage.py repeated_sequences`, `distil.usage_lines`). The rule and its Stop detector are **N5**, which exists only
   on the unmerged `cleanup/plan-V1a-stage-tasks` (`31734fa3a`), and there is no ledger entry. Hand-done steps are
   where bugs come from (the manual ArtifactData write in L R16 is an example), and every repeated manual step is a
   later fix part. **Next:** merge the plan branch and give N5 its ledger entry with `enforced_by` once it is built.
2. **"Every limit is measured, never guessed" lost its check (C302, 2026-12-09; asked "quite often" by 2026-12-04).
   PARTIAL.** MS1 was built, then its test and `limits_audit.py` were archived in P4.2 (`736205b32`). PLAN §5.3 gives
   no reason, and it lists only one MS1 case. Guessed bars are a known source of repeat repairs: L R18 says "resume
   needed trimming twice in one day". **Next:** restore the audit as a test, or record his decision to drop it.
3. **A fix reaches one place, not all of them: the connector deny (C166, C168, 2026-11-26). PARTIAL.** It was applied
   only in this repo, 8 days late. It is not in install, not in step 0, and not in Harmonize, even though the review
   named Harmonize as the next step. The kit's own reply on CL42 says `done` "checks the post's form … not whether
   the task's scope is covered". This is the "parts never do the full extent" pattern, recorded on the board.
4. **Funnel failures stay silent (C230-C235; G142-G148; G291-G293: "why does this keep breaking"). PARTIAL.** The
   retake exists and is tested, but `_take_funnel` hides every error (B:4307), which breaks L R8. No ledger entry
   names the funnel's repeated breaks, so memory cannot propose the fix after the third time.
5. **"Suggest where a step runs" (C200) and "long tests go to web" (C291). Parked with no step.** Both sit in PLAN
   App. F "kept as features … wait for P4.4". P4.4 is done, and neither has a §0.3 row or a test. Both would cut the
   20-minute local runs and the RAM-capped waits that he complained about most on 11-26 and 11-29.
6. **Work saved every few minutes (C303, 2026-12-09; C209). PLANNED, `todo`.** P2.3b brings back the 5-minute WIP
   save. Until then a session cut mid-turn loses the turn, and the next part redoes it. L R7 says redone work is a
   failure.
7. **Things that work in one place with no equivalent elsewhere (G237's rule; the MCP Link Reader is Artifact-only,
   G207-G208). PARTIAL.** This is the reverse of the platform leak that L F1 guards. No rule or test checks that a
   feature has an equivalent on every platform, or a written reason why not.
8. **Tests written to a weaker bar than his ask (G120, G180: phone header in one row). PARTIAL.**
   `test_page_ux.js:112` passes at two rows. A green test then says "done" for a job half done. The same holds for
   viewer lifetime and size memory (G181), which have no test.
9. **Principles grouped into themes that an agent visits only when relevant (C135 §1; G248). PARTIAL.** Rules
   become principles today (`distil.py`), but the themes (P5.2 and P5.3) are `todo`. Without them every rule stays
   flat, and the ledger keeps growing: 181 archived and 35 active entries.
10. **Project-specific code in the installable kit (C129). PARTIAL.** `kitcore/doctor.py:459-497` still runs
    Harmonize's story checker. Every project-specific branch is a place where a fix for one project breaks another.
    Neither the plan nor the ledger has a step or entry for it.

**Also worth fixing:** the user memory `scoped-tests.md` says run_all_tests "stops at first fail". His own later rule,
L D7 (2026-12-05), requires `--keep-going` "Ever". Any agent that follows that memory gets the runner's refusal.
