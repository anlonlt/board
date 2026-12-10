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
| 2a | Uploads as the drop box | **adopted → A1b** | `assets` is already declared and in use (366 files). The drop box only needs the page's upload button and a pointer on the post. |
| 2b | Asking Claude from the page (`sample`) | **not yet** | The contract allows it. Cost, consent and the phone can only be measured in a viewer: the probe page measures them. |
| 2c | Connectors for the Link Readers | **adopted → A1c (a fix)** | The live board declares none of them, so every Link Reader fails today. The page also calls tool names the owner's connectors do not have. |
| 3 | Native comment threads instead of comments as data | **not adopted** | Already used, as the wake relay only (528 threads). A thread adds a resolve state that no one reads, and loses the board's structure. |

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
- **Not measured here:** the upload from the phone itself. Button 2 of the probe page does it and saves the size and
  time.
- **Verdict:** adopted. Nothing is to declare: the drop box is an upload control on the post that writes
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
- **Verdict:** not yet; no row until the probe's numbers are in. If the phone answers within a few seconds, it becomes
  "the owner gets an answer with no session running", limited to what the page passes in.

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
- **Not measured:** the phone. Button 4 calls Gmail `list_labels`, Drive `list_recent_files`, and Claude Code Remote
  `list_triggers` and `send_message`, and saves each code and time.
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
