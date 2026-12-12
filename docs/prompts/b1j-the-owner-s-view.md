Board, part B1j: The owner's view. Train `owner`. Your step's post: `b1j-the-owner-s-view` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post b1j-the-owner-s-view`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Items, one per row of docs/CLEANUP-PLAN.md § 0.3:

1. W1: The owner's view without the page: one command, in plain words, what runs, what waits on him, what is next per goal
2. W3: The least technical user: everything from the one-word launch, his ways remembered per platform, the page simple first, the task list as the front page everywhere, questions that never block
3. O6: The page's asks left partial: the one-row phone header tested at his bar; the media demo post's title; split trains drawn as forks
4. CA3: One board, one reader: `resume`/`train` ask the board at `local_board_url()` (never a file's presence); `web_takeover` and `kit_cards` use it and write under `.kit/run/`; one post count; one platform answer for `welcome` and `artifact` (`docs/cleanup/command-audit-2026-12-10.md` § 3)

> **W1** (author Claude Code, verifier a `web` session, todo)
> - **W1 The owner's view without the page** (owner, 2026-12-10: "how could a user know then what resume and everything
>   tells its agent, and whats next as a job, train, etc."). Today every view meant for him is the page; the commands
>   are the agent's (`resume --brief`, `trains list` prints JSON, `queue --for owner` only what waits on him). One
>   command, `kit.py status` (none exists: `what` and `status` are not commands), prints in his words and the 5 states
>   (DESIGN-PRINCIPLES § 12): what waits on him (with its default and when it applies), what runs (step, stage, items
>   n of m), what is next per goal, the last landings and verdicts; `--agent` prints what a session of a role reads
>   first (the brief), so he sees what his agents are told. The lead answers "where are we?" with it, in chat, on every
>   runtime; the phone push (notify) carries its lines, not only a link. Same data as the page's Home (V1's fields), so
>   page and command never disagree. Tests: a fixture board prints each state's line; a question shows its default
>   and due time; under 40 lines on the live board.
>
> **W3** (author Claude Code, verifier a `web` session, todo)
> - **W3 The least technical user** (owner, 2026-12-10, brainstorming: "the idea should always be for the least
>   technically inclined to be able to use board ... integrated to stuff like the one word launch ... automatically saved
>   preferences on how a user likes to work on each platform ... on cli, print in a separate terminal window a colored,
>   simplified version of board, kind of using the same stuff as the install's visual interactive buttons ... viewing
>   only the necessary information to work on stuff and keep track ... basically tokenless. On claude web, and in app, if
>   the user decides not to use the board, then it would be almost tokenless printed information as agent replies").
>   Principle (a check for every W step): nothing he must remember; every view and choice is reached from the one-word
>   launch (`install_cmd`'s `~/.local/bin/<cmd>`) or said by the lead in chat.
>   - **His ways, remembered per platform:** `~/.config/board-kit/prefs.json` (machine-level, beside the board token,
>     D3), keyed by platform: where he talks (`chat` | `board`, W2), which view (`page` | `terminal` | `chat` | `none`),
>     the clerk (derived: on only where he talks on the board). Asked once, by the installer's wizard
>     (`scripts/twrp_wizard.py`) or the lead's first turn on a new platform; changed by saying so ("I'll use the page
>     again"), the lead writing it; never asked twice.
>   - **The view is the board's own page, simple first** (decided 2026-12-10 after his questions: "would a simplified,
>     artifact in claude code web, and a local host page in app, be the better design (but then might as well show the
>     whole board at that point"): the page reads the board itself, so it costs no model token and stays beside the chat
>     with no scrolling; Phase V's Home is that simple view (what waits on him, what runs; the rest folded, DESIGN-PRINCIPLES
>     § 4). On the web it is the Artifact; on a computer the board server's page. No second view is kept.
>   - **Until Phase V, and whenever he works in chat:** the lead shows only what changed since he last looked (W1's
>     `status --since-last`), and every decision waiting on him goes through the runtime's question tool
>     (`AskUserQuestion`; `ask_question` on `agy`): each with its default as the recommended option, "launch the ready
>     steps" as a multi-select; N1 files each on the board, so nothing lives only in the chat. Same cost as typing (a
>     lead's turn either way), no clerk, no page. A part in the background never asks this way (N1 makes it a post).
>   - **A question never blocks** (owner, 2026-12-10: "a way to exit the question tool after a timeout ... and turn it into
>     a board post before proceeding with whatever doesn't depend on that question, so that work doesn't suddenly become
>     stuck because everyone is waiting on the lead, who's waiting itself on the user"). The question tool has no timeout
>     to set: the board's own Default is the timeout (§ 12: it applies by itself at its due time). (1) Every question is
>     first a post with its default and due time (N1), so the decision exists without the dialog. (2) The dialog opens
>     only when he is there: the hook that mirrors the tool (`task_sync`'s PreToolUse, no new hook) refuses it in a
>     background session or when he has not written in the last minutes (`kit.ask.present_min`, measured), answering
>     "filed as post <id>, default <x> at <time>: carry on with what does not depend on it". (3) Before asking, the lead
>     launches everything that does not depend on the answer; parts run in their own sessions and never wait on its
>     dialog. (4) At the due time the default applies on the board, and the lead reads it at its next turn.
>   - **The task list is the front page everywhere** (owner, 2026-12-10: "the terminal view could also be the task list
>     as front page in chat? then, there's no need for a cli specific thing. and everything works everywhere"). Claude
>     Code keeps a session's task list in view beside its chat in the terminal, on the web and in the Claude app; `agy`
>     shows `update_steps` in its panel. No CLI-only view is built. The lead's list already holds one task per job,
>     synced to the board (`task_sync`): pending, in progress, completed say what runs and what is next. It adds one task
>     per decision waiting on him, a pointer: subject "Your call: <the question, a few words> · default <x> at <time>";
>     the whole question and its options in the task's `description` (the list shows a task's `subject`, and its
>     `activeForm` while in progress, as far as known: measured), in the question tool's dialog when he is there (the
>     only place its options are buttons), and on its board post (the record); ticked when he answers or the default
>     applies; `metadata: {view: "owner"}` so `task_sync` makes no step of it (as V1a's stage tasks). Filled from W1's
>     `kit.py status`, a few short tool calls. **Measured first** (as A1 measured the store): that the list stays in view
>     on the phone in the Claude app, how many items show before it folds, and whether a task's description is shown.
>     **Measured (2026-12-10, the owner's phone, Claude Android app 1.261205.13; PR #12's session, a test list of 14
>     numbered tasks: 2 completed, 1 in progress with an `activeForm`, 2 "Your call" pointers, 9 pending):**
>     - **Not in view.** The list sits three taps deep, inside the chat's tool summary: "used N tools", then "updated
>       todos", then "all tasks". It opens as a slide-up drawer that closes again when he closes it. The front-page
>       premise ("in view beside its chat ... in the Claude app") does not hold on the phone.
>     - **12 items** show with the drawer fully open, about half of the list half-open: the same 12 as `agy`'s window.
>     - **The description shows after a tap** on the task: a "Your call" pointer's whole question is one tap away.
>     - **An in-progress task shows its `subject`, not its `activeForm`:** the title must say it all.
>     - **The question tool's dialog worked on the phone:** 4 questions answered in one dialog, each typed as free text
>       (its "Other" field), not by the buttons.
>     - Consequence for W3: on the phone the task list is a drawer he opens, not a front page. **The Artifact is no
>       page beside the chat either** (the owner, 2026-12-10: "the artifact is a separate full screen thing, so it
>       doesn't stay in view either"). On the phone, only the chat stays in view. So what waits on him arrives in the
>       chat: the question tool's dialog when he is there, and otherwise the lead's few lines of W1's
>       `status --since-last` and the phone notification (notify). The board's posts are the record; the task list and
>       the page are where he goes to look.
>     - **The task list is kept everywhere** (the owner, 2026-12-10: "the tasklist is still good hygiene, and Claude code
>       web in browser shows the tasklist, so it should be kept"). In the browser it shows beside the chat; on the
>       phone it is the drawer. It is never the only place a decision waits.
>     - **Where he is, per message** (measured 2026-12-10). Each of his messages carries `client_platform` in the
>       session's own event log (`list_events` on itself, claude-code-remote): `android` from the Claude app,
>       `web_claude_ai` from a browser. Seen: three messages, 05:23 and 05:25 `android`, 05:27 `web_claude_ai`. It is per
>       message: the session's `origin` stays where it was started. Use: the lead reads his last message's client.
>       - `android`: the decision and its default come in the chat (the question tool), since only the chat stays in
>         view; the task list is a drawer.
>       - `web_claude_ai`: the task list beside the chat shows it too.
>       - Still to see: the iPhone app's and the desktop app's values.
>       - He says the chat route holds only in the Android app (and maybe iPhone, not tested).
>     - **The browser, measured (2026-12-10, Claude Code web in a browser, `client_platform: web_claude_ai`):**
>
> **O6** (author Antigravity, verifier Claude Code, todo)
> - **O6 The page's asks left partial** (2026-11-21/22): he asked twice for a one-row phone header ("should never be two
>     rows"); `test_page_ux.js:112` passes at two rows (the build is V-e, Phase V; the test takes his bar now). The demo's
>     media post is still titled "Planned: PDF & audio inline preview" though the viewers are built, with an emoji
>     against DESIGN-PRINCIPLES § 3. "Related trains should show by their arrow ... a split from a same origin": the
>     Trains view counts children and says a split in text; no fork is drawn.
>
> **CA3** (author Claude Code, verifier a `web` session, todo)
> One board, one reader: `resume`/`train` ask the board at `local_board_url()` (never a file's presence); `web_takeover` and `kit_cards` use it and write under `.kit/run/`; one post count; one platform answer for `welcome` and `artifact` (`docs/cleanup/command-audit-2026-12-10.md` § 3)

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
