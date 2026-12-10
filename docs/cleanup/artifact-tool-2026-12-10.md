# A1: the Artifact tool, measured on the real board (2026-12-10)

**Question (owner, 2026-12-10):** three parts of the Artifact tool are unused by the board: the store's server-side
rules, the page's capabilities, and native comment threads. Measure each on the live board before anything is built.

**Where it ran:**
- A Claude Code web session, with the `claude-artifacts` MCP tools (contract 0.2.109; the board is on 0.2.96).
- The live board: "Harmonize board", slug `6f4b9245-6299-4ba3-b65f-5d88daaf906e` (`Ek79P6H3WTPJjJVYPe9rsf`).
  This repo's data lives there under `repos/board/`.
- A scratch artifact for anything that would change the board's declaration: "Board capability probe (A1)",
  slug `55647d28-ec8b-4362-9ee4-f03bb13e2b84` (https://claude.ai/artifact/BYb9gEpjuTjYvu4w1PXURy).

**What changed on the board:** one throwaway post (`repos/board/posts/zz-A1-throwaway`) and one throwaway comment
(`repos/board/comments/zz-A1-throwaway-c1`). Both were deleted in the same session. Afterwards the store held
2,701 documents and 10,047,325 bytes, exactly as before, and the declaration was unchanged (`1795486399-55e8`).

## Verdicts

| # | Item | Verdict | Why, in one line |
|---|---|---|---|
| 1a | Rules for BW1 ("each role writes only its own fields") | **not adopted** | Rules work on paths and sharing levels, not fields, and every kit role is the same account (the owner). |
| 1b | Required fields refused by the store | **not adopted** | The store checks no schema: a write that deleted a post's `title` was accepted. |
| 1c | `pageOnly`: a path only the page may write | **adopted → A1a** | Any write from Claude to such a path is refused, the owner's included. That makes the owner's signals impossible to forge from a session. |
| 2a | Uploads as the drop box | **adopted → A1b** | `assets` is already declared and in use (366 files). The phone's first upload was refused as `unsupported_type`, so the drop box checks the type and zips any other file (zip is accepted). |
| 2b | Asking Claude from the page (`sample`) | **adopted → A1d** | It works on the phone: 2.9 s for the first answer, 1.3 s for the next, and it read the store through a page tool. It runs on the owner's own account. |
| 2c | Connectors for the Link Readers | **adopted → A1c (a fix)** | The live board declares none of them, so every Link Reader fails today, and the page calls tool names the owner's connectors do not have. Declared, they answer on the phone in 4.3-5.2 s. |
| 3 | Native comment threads instead of comments as data | **not adopted** | Already used, as the wake relay only (528 threads). A thread adds a resolve state that no one reads, and loses the board's structure. |

## The phone (probe page, 2026-12-10, Claude Android app 1.261205.13)

| Check | Answer | Time |
|---|---|---|
| What the page can use | `db`, `user`, `assets`, `sample`, `mcp`: available (`comments`: null, because the probe does not declare it). `sample.limits()`: 256 KiB prompt, 16 tools, tiers `quick` `default` `complex` `inherit` | 9 ms |
| Upload | refused: `unsupported_type`. Accepted: png, jpeg, gif, webp, svg, mp4, webm, **zip**, pdf, woff2/woff/ttf/otf, csv, markdown, json, plain text, css, javascript. The file's own type was not recorded | 55 ms |
| Ask Claude, with one store tool | "There are 2 probe rows saved." (the tool counted 2); then "3 rows" (3). `modelApplied` empty | 2,889 ms, then 1,279 ms |
| Gmail `list_labels` | ok, 5,149 bytes | 5,196 ms |
| Google Drive `list_recent_files` | ok, 31,815 bytes | 4,296 ms |
| Claude Code Remote `list_triggers` | ok, 14,173 bytes | 4,600 ms |
| Claude Code Remote `send_message` | `blocked_by_policy`: "an artifact can't use this Claude Code Remote tool, and no organization or connector setting changes that" | 121 ms |

## A session from the page vs the clerk's wake (2026-12-10, the owner's phone)

The owner asked: can the page start a real Claude Code session, and how does that compare with the clerk as it runs
on the web? Both paths got the same question ("How many posts are in the Waiting for you column?", right answer 11),
and both saved their answer in the probe's store.

| | **A: the page fires a scheduled task** (`fire_trigger`), which starts a fresh session | **B: a comment from the page wakes a running session** (`sendToClaude`, as the board does now) |
|---|---|---|
| Allowed from a page | yes (`fire_trigger`: 4.8 s on the phone) | yes (`canSendToClaude`: `available`, sent in 1.8 s) |
| Tap to answer saved | **16.5 s** (the session started 7 s after the tap, and answered 6.5 s after that) | **15.0 s** (the wake arrived 1.2 s after the tap) |
| Answer | 11, correct | 11, correct |
| Cost of one question | **$0.31** at list price, measured (fired from the session: 22k tokens written to cache, 365k read from cache, 2.7k output, 9 turns) | depends on the woken session's context: about 4 model calls, each rereading it. For this 314k-token session that is about 1.25M tokens read from cache, several times A. A clerk kept small (about 50k) would be about A's cost. |
| Needs a session running | no | yes: the board's own clerk or orchestrator, kept alive |
| Store tool it got | **`ArtifactData`** (built in); no `mcp__claude-artifacts__*`, no `mcp__claude-code-remote__send_message` | `mcp__claude-artifacts__db_*` (this session, started from the Android app) |
| What it can do | a whole Claude Code session (Bash, git, `add_repo`), but no connectors: a scheduled task made from a session stores none | whatever the woken session can do, including `send_message` to the parts |

Three things to keep:
- **The text sent with a fire arrives as a second turn,** after the prompt's own turn has finished, so the session
  answered twice. The page now saves the question in the store and fires with no text; the prompt reads it there.
- **The store tool depends on how the session was started** (a scheduled task: `ArtifactData`; the Android app: MCP).
  This is direct evidence for A1e.
- History: the board's 464 answered relays took a median of 16 s to "Passed to the orchestrator". That is the
  acknowledgement only. Today's full answer by path B took 15.0 s.

**Verdict:** A1d gets a second tier.
- A question about the board's state goes to `sample` (1-3 s, no session).
- A question that needs work (code, git, a long read) fires a scheduled task: a fresh session answers in about
  17 s for about $0.31, with no session kept alive.
- The clerk's wake stays for what only a running session holds: forwarding to the parts with `send_message`, and
  their context.

## A Haiku clerk on the web (2026-12-10)

The owner's point: the clerk is needed in any case (a page can never message a session), and it can be made cheap.
- **What exists today** (corrected 2026-12-10, after reading the owner's archived sessions; an earlier version
  of this section said no web clerk was ever started, from the newest 100 sessions only):
  - Web clerks did run, on Haiku: Harmonize's BC1 to BC32 (tag `board-clerk`). The last, "Harmonize BC32 board clerk"
    (`claude-haiku-5-5`), served from 2026-11-23 to 2026-12-05. Its last turn (03:06) is the board's last "Passed to
    the orchestrator" (03:05:35), so the 528 relays came from the clerks, not from the orchestrator.
  - The Haiku came from **Harmonize's own script**, `scripts/next-clerk.py` ("create_session with its text verbatim
    (model Haiku, as BC{n})"). Each orchestrator rotated the clerk by hand at about 200-250k tokens
    (`docs/ORCHESTRATION.md`: BC28 at 201k, BC31 at 247k).
  - **The kit never started a web clerk.** Its web orchestrator template had no clerk launch, before or after P3.5.
    `handover.py --role clerk` on the web builds a `create_session` call with **no `model`**, so a clerk started that
    way runs on the caller's model. The `haiku` default there (`handover.py:217`) reaches only the terminal
    (`claude --bg --model`).
  - **No cleanup step removed the Haiku clerk.** P3.5 (`c85f4490c`) merged `kit/claude/clerk.template.md` into
    `kit/templates/clerk.md`, and the web clerk's text survived whole. The launch was never the kit's. Since BC32,
    no clerk was started: the work moved to sessions the owner opens himself, and the board has had no comment since
    2026-12-05.
  - **BC32 was never rotated.** It reached 340k of context and cost $4.84 in total, because the web has no automatic
    hand-over for the clerk: `save_on_stop.py`'s 80k limit runs only in the terminal, and the template asks the clerk
    to report itself every tenth wake.
  - **How the kit's clerk takes the wake:** `ArtifactComments` `action: "watch"` on the board (`kit/templates/clerk.md`,
    set-up step 2), not a republish. The measurement below used a republish, which is the wrong method; that explains
    its failed subscription.
- **Measured.** A session on Haiku at low effort (`create_session`, `model: haiku`, `effort: low`) was told to take the
  probe page's wake:
  - its first request was 49.8k tokens: Claude Code's own instructions and tools, the same floor as any session;
  - to take the wake it republished the page "unchanged", which made it read the whole page: about 64k tokens more,
    so 107k of context before any comment arrived. Setup cost **$0.098**;
  - one idle turn at 107k of context cost **$0.007**. A clerk wake on Haiku is about 1/40 of a fresh Opus session's
    answer ($0.31).
  - The subscription failed: the clerk reported that the page's URL "is not registered for wakes". When the owner
    commented, the wake went to **this** session (the first to publish), not to the clerk. So republishing does not
    reliably move the wake. The test cannot say whether one comment wakes several subscribed sessions, because only one
    session held a working subscription.

**What it means for the board on the web:**
- a clerk session on Haiku, low effort, handover early. It never reads the page: the page costs it 64k tokens on the
  probe, and more on the board, whose page is about 50k tokens to read (lesson 31b);
- the wake must be registered to the clerk, and checked. A wake that silently stays with an old session (here, this
  one) is the failure to guard against: the clerk sees its subscription status, and the orchestrator refuses to run
  without a confirmed clerk wake.
- The page can start the orchestrator itself (`fire_trigger`, path A above), so the clerk's "start an orchestrator
  when none runs" rule can move to a page button or to the clerk.

**The quick-answer tier, dropped (the owner, 2026-12-10).** The orchestrator runs `resume` anyway to see where things
stand and plan the parts, so a page answer from `sample` adds little that the board does not already show. A1d keeps only
the page's button that starts the orchestrator with no session running.

## 1. The store's server-side rules

**Tried:**
- `db_rules_get` and `read_declaration` on the board.
- `describe_capabilities db` with its type definitions.
- On the board, `db_write` with `asLevel` `view` and then `interact`.
- On the scratch artifact, declared rules, then writes at each level.

**The store's answers:**
- The board declares no rules (`"rules": []`), so the defaults apply:
  - everyone admitted reads;
  - `interact` and above write;
  - `view` never writes.
- `db_whoami` answers `u_Pnv1NJ_bz3JBbvSYh6k3Qw`, role `owner`, in this session. Every kit session (orchestrator,
  part, clerk, cards) calls the store as this one account. The roles BW1 names are the kit's own labels, and the store
  never sees them.
- What a rule can say:
  - `{path, read, write}`, where the levels are `view` < `interact` < `admin` < `owner`, plus `self` and `{self}`
    paths (one subtree per person).
  - At most **64 rules**: the 65th is refused with `capabilities.db.too many rules`.
  - A rule with field keys (`fields`, `required`) is refused (HTTP 422). The error says `db` accepts only `rules`,
    `pageOnly`, `audit` and `auditIgnore`.
- How a write fares on the board:
  - At `view`: refused, as `not-found` (404). The store never says "permission denied".
  - At `interact`, a merge that also deleted `title`: **accepted** (version 2).
  - At `interact`, a comment signed `"author": "owner"`: **accepted**. The kit counts a comment whose `from` is
    `owner` (or missing) as the owner's: `artifact.py:775` reads a Like that way, and a Like costs a yes.
- On the scratch artifact, with `posts` set to `write: admin` and `posts/{self}` set to `write: interact`:
  - `interact` writing `posts/p1`: refused (404);
  - `interact` writing `posts/<own id>`: accepted;
  - `admin` writing `posts/p1`: accepted;
  - `owner` meets every level, so the owner is refused nowhere.
- **`pageOnly` (undocumented in the short guide, named by the 422):**
  - With `pageOnly: ["locked"]` declared, an owner's `db_write` to `locked/l1` is refused as
    `store_read_only` / `page_only_document`: "this document is kept by the artifact's own page ... do not try to write
    it another way".
  - A later redeclare that leaves `pageOnly` out is refused: "would reset the stored pageOnly ... Send pageOnly: [] only
    if the user asked for that". `audit` is guarded the same way.
  - A `pageOnly` path may not lie under a `{self}` rule.
- `audit: ["shared"]` was accepted. None of these tools reads its record, so its use is unmeasured.
- **Cost:** a rule adds no call. It is checked inside the write's own round trip, and the MCP reply carries no timing,
  so no latency difference can be read from here. The limits are 64 rules, 25,000 documents and 100 MB per database.
  The board uses 2,701 documents (10.8%) and 10.0 MB (10%).

**Verdicts:**
- 1a and 1b: not adopted. The store cannot tell an orchestrator from a part, because both are the owner. It cannot
  refuse a field, and it checks no schema. BW1 and required fields stay in the kit's hooks (`board_store.py`'s light
  guard).
- 1c: adopted. `pageOnly` is the one server-side refusal that holds against a session that skips the kit: no Claude
  session, of any role, can write the owner's signals. The limit, said plainly: a session that republishes the page or
  redeclares `pageOnly: []` can still lift it. The server asks for the user's word first, and the kit's hook can
  refuse both calls on the board's slug. → row **A1a**.

## 2. The page's capabilities

The board declares `assets`, `comments`, `db`, `downloads`, `user`, and `mcp: [{server: "Claude Code Remote", tools:
["send_message"]}]`, on contract 0.2.96.

### 2a. Uploads as the drop box
- **Tried:** `list_assets` on the board, and the `assets` contract.
- **Answers:**
  - 366 files, 115.4 MB of the 1 GiB allowance (5,000 files at most).
  - A file may be up to 20 MiB (images, video, PDF, CSV/Markdown/JSON/text); SVG up to 2 MiB.
  - With `assets: {}`, only Editors and above get the namespace. The owner is above, so the owner's phone qualifies.
    `{assets: {upload: "interact"}}` would open it to Contributors.
  - Store the asset `id` on the post: it serves at `/_blob/<id>`.
- **Phone (probe):** the first upload was refused in 55 ms as `unsupported_type`. The accepted types are listed in
  the phone table above; zip is one of them. Phone files such as voice notes (m4a) or Word documents (docx) are
  not.
- **Where the limit lives (2026-12-10, the owner's file was an `.html`):** it is a rule of the platform's page
  upload, not of the kit. The same 53-byte HTML file sent by Claude (`upload_asset`) is stored as `text/html`, and
  again as `text/plain` under a `.txt` name, with the same sha256. A page's `assets.upload` refuses `text/html`,
  most likely because a served `/_blob/` would then run as a page on the artifact's own origin. No declaration
  opens it.
- **Verdict:** adopted. Nothing is to declare. The drop box checks the file's type before it uploads:
  - a text file of a refused type (html, xml, a log) goes up as `text/plain`, with the same bytes and its real name
    and type kept on the post;
  - any other refused type goes up wrapped in a stored zip (no compression, no library). It is an upload control on the post that writes
  `{drops: [{id, name, type, size, at}]}`. `kit.py artifact read` then lists those files for the session the post
  names. → row **A1b**.

### 2b. Asking Claude from the page (`sample`)
- **Tried:** the `sample` contract (0.2.96 and 0.2.109).
- **Answers:**
  - `sample(input, {tools, modelTier})` returns `{text, truncated}`. It remembers nothing between calls: the page must
    send the instructions and the data.
  - It can read the board through page tools, for example a tool that runs a `db` query.
  - The first call asks the viewer's consent. Errors come back as `not_granted` or `rate_limited`.
  - Who pays: the call runs as the viewer, so on the owner's own Claude account. The contract states no price, and
    this session cannot measure one.
- **Not measured:** the answer time, the consent prompt and the phone. Button 3 of the probe asks once, with one board
  tool, and saves the time, the model used and what the tool saw.
- **Phone (probe):** it answered in 2.9 s the first time and 1.3 s the next, with no consent prompt left to answer.
  It called the page's store tool and reported its count correctly.
- **Verdict:** adopted → row **A1d**. The owner can ask the board a question and get an answer with no session
  running. Claude reads only what the page's read-only tools return (posts, comments, the Trains), up to 16 tools
  and 256 KiB of prompt. The cost lands on the owner's own account and is not shown; the page says so beside the
  box.

### 2c. Connectors for the Link Readers
- **Tried:** `kit/claude/artifact_ui.js` (the readers), `build_artifact_page.py` (their declaration), the live
  declaration, and the `mcp` contract.
- **Answers:**
  - The live board declares **no** reader connector, so every reader call would reject with `not_in_manifest`.
  - It declares `Claude Code Remote/send_message`. The contract says "no page gets create_session or send_message",
    so that declaration is dead weight.
  - The readers hard-code tool names that the owner's connectors do not carry. The owner's Gmail connector has
    `get_thread` and `get_message`; the page calls `gmail_read_thread` and `gmail_get_message`. The owner's Google
    Drive has `read_file_content` and `download_file_content`; the page calls `google_drive_fetch`.
  - The contract offers `listTools()` and `describeTool()`, so the page can learn real names and schemas instead of
    guessing.
- **Phone (probe):** with the connectors declared, Gmail, Drive and `list_triggers` answered in 4.3-5.2 s.
  `send_message` was refused as `blocked_by_policy`, for good.
- **Verdict:** adopted, as a fix. → row **A1c**:
  - declare the readers the owner's connectors actually have;
  - pick each reader's tool from `listTools()`, not a hard-coded name;
  - drop `send_message`;
  - move the page to the current contract.

  This also feeds O5: the Link Reader is the web-only feature it names.

## 3. Native comment threads vs comments as data
- **Tried:** `read_comments` on the board (all threads), one thread in full, and the adapter's `/_api/comments/send`.
- **Answers:**
  - 531 native threads (1,006 comments), from 2026-11-12 to 2026-12-05:
    - 528 were posted by the page (`source: page`), each one an owner comment relayed to Claude with
      `sendToClaude` (`artifact_adapter.js:196`), prefixed `[repo …] [post …]`;
    - 3 were sent by hand.
  - 464 of the 528 got an assistant reply ("Passed to the orchestrator."): median **16 s**, p90 **27 s**, max 3.2 h.
    64 got none.
  - No thread is resolved. A thread carries `sent_by_user`, `to_claude_at`, an `author_role` and an anchor (a CSS path
    such as `#p-title`).
  - Threads have no post id, column, `reply_to`, like or tap.
  - A thread is read through Claude's tools only, one artifact-wide list (500 kB for 531 threads). The board's
    comments are queried per post (`where post_id ==`).
- **What a thread adds:**
  - a resolve state, which nobody reads;
  - the Claude app's own comment list, where the owner can reply. A reply there does not wake the clerk (wakes come
    from `sendToClaude`), and it never reaches `repos/*/comments`.
  - No notification beyond the wake the board already uses.
- **Verdict:** not adopted as a replacement. Keep threads as the wake relay only. Their one gain, owner replies from
  the app, would split the conversation in two places.

## The probe page (for 2a, 2b, 2c on the phone)

"Board capability probe (A1)", https://claude.ai/artifact/BYb9gEpjuTjYvu4w1PXURy (private to the owner):
- It has four buttons: what this page can use (`use()` of each capability, `listTools()`, `sample.limits()`), an
  upload, asking Claude, and calling a connector.
- Each result is saved to its `probe` collection with the device (phone or computer), the time and the answer.
- A later session reads them with `db_list` on collection `probe` and fills in the "Not measured" lines above.
- The page is scratch: delete it when the numbers are in.

## New rows (adopted items)

| Step | Task | Builder | Verifier | Shared module | Status |
|---|---|---|---|---|---|
| A1a | The owner's signals (Like, Tap, owner comments) under a `pageOnly` path: no session can write as the owner; the guard refuses a redeclare or republish of the board that drops it | Claude Code (`web`) | Antigravity | yes | todo |
| A1b | The drop box: an upload on the post (`assets`), its ids on the post, listed by `kit.py artifact read` | Claude Code (`web`) | Antigravity | no | todo |
| A1c | The Link Readers work: declared connectors and tool names from `listTools()`, `send_message` dropped, contract current | Claude Code (`web`) | Antigravity | no | todo |
| A1d | Start the orchestrator from the page: a button that fires the orchestrator's scheduled task when none runs (16.5 s to a working session, $0.31 a question); the `sample` quick answers dropped | Claude Code (`web`) | Antigravity | no | todo |
| A1f | The web clerk in the kit: started on Haiku at low effort by the kit itself (today only Harmonize's `next-clerk.py` sets the model; `handover.py` on the web passes none), its wake by `ArtifactComments` `watch` (checked), handed over automatically at 80k (BC32 reached 340k, $4.84) | Claude Code (`web`) | Antigravity | yes | todo |
| A1e | The store's tools by capability, never by name: every hook and printed call handles each store-tool form (`ArtifactData`, `mcp__claude-artifacts__db_*`); a form that stops working is detected and the kit switches, saying so once, never insisting | Claude Code (`web`) | Antigravity | yes | todo |

## Found after: the kit knows the store's tools by one name (owner, 2026-12-10)

The owner asked whether the kit should notice when the store's commands change and adapt to them. Their example:
the old store commands stopped working, and a hook kept pushing agents back to them. This session shows the gap:
- The board's `PreToolUse` matcher (`.claude/settings.json`, from `kit/hook.py`'s TABLE) names `ArtifactData` only.
  This session's store tools are `mcp__claude-artifacts__db_get`, `db_list`, `db_query` and `db_write`, so its four
  writes to the live board **never reached the guard**: no scope check, no check on hand-written fields, no BW1
  version pin.
- `board_store.WRITE_TOOL = "ArtifactData"` is the name 22 files print in their instructions (108 places), the
  TYPING line in `observe_rules.py:1068` among them. `artifact.py:349` adds a `db_query` fallback, but only for
  reads. A session without `ArtifactData` is told to call a tool it does not have.
- `board_store.mcp_input` relies on an observation of 2026-12-04, that the harness wraps an MCP call as `ArtifactData`
  with `mcp_call`. In this session it did not: the calls arrived under their own names.

→ row **A1e**, an extension of D1's platform matrix (`kitcore/platform.py`, which already has the axes `host`,
`board_io`, `repo_access`, `hooks` and `leader`). A new `tools` axis names, per platform, the real tool behind each
kit verb:
- board read and write;
- send to a session, and create one;
- the question tool;
- tasks;
- scheduled tasks and wakeups.

It also names the harness events that each hook rides on. `hook.py`'s TABLE then takes its matchers from that axis,
instead of the strings it carries by hand. Its shape:
- One table in `board_store` lists each form of the store's tools: its name pattern, how its input maps to
  `{collection, doc_id, op, data, version}`, and how its reply maps back.
- Hooks normalise every call to that shape and match every form.
- The printed calls use the form this session has actually used, recorded on its first store call (`ArtifactData`
  by default).
- A refused tool switches the session to the other form: "No such tool", or an input that fails validation. The kit
  says so once and never prints the dead form again.
- `kit.py doctor` reads the tool's contract version (`describe_capabilities db`). A change is said and logged as a
  redo row, never adapted silently.

Tests:
- an MCP `db_write` outside scope is refused, as `ArtifactData` is;
- after one "No such tool: ArtifactData", nothing the kit prints names `ArtifactData`.
