# agent-hub and agent-ops-console compared with our kit, from code (2026-12-12)

Read with grep and sed only; nothing from either repo was run. Ours was read at origin/main 46e3a20.

## agent-hub
212 files, about 142k lines (mjs 87k, js 34k, css 14k, Rust 4.5k). Entry points: `src/server.mjs` (8.7k lines), `mcp-stdio.mjs`, `cli.mjs`, and Tauri apps in `desktop/` and `mobile/`. Storage is SQLite (`src/db.mjs`).
- **Claims: real.** `claimTarget` (`db.mjs:3852`) checks glob overlap, with a TTL and a worktree key.
- **@mention wake: real.** `src/auto-wake.mjs` tries a waiter, then SSE, then HTTP hooks, then spawning a runner.
- **Inboxes: real** (mentions and acks in `db.mjs`).
- **Runtimes: real.** Config writers cover 36 clients (`setup-clients.mjs:928`). Runners exist for Claude stream-json (`runners/adapters/claude.mjs`), Codex app-server, ACP and OpenAI-compatible APIs. There are no transcript readers.
- **Approvals: real.** `hub_propose`/`hub_decide` (`mcp-core.mjs:2668`), the relay review gate, and `can_use_tool` relayed (`claude.mjs:470`).
- **Worktree merge: real, untested.** Four strategies (`worktrees.mjs:819`), but no tests run before a merge.
- **Memory and usage: real.** `runner_usage` (`db.mjs:446`) records tokens and cost and can pause on budget.
- **Phone: partly.** There is no Web Push, only webhooks (`notify.mjs`) and a Tailscale PWA.
- **Tests:** 289 `node:test` tests, 6,719 asserts.

## agent-ops-console
35 files, about 9.7k lines. Entry point `server.mjs`, plus the `comms-kit/` scripts. **It has 0 tests.**
- **Transcript readers: real** for Claude, Codex and agy (`session-reader.mjs:230`, `:394`, `:507`).
- **Inboxes: files only** (`to-<agent>/*.md`). No claims, locks or wake.
- **Approval "Calls": stay in the console** (`server.mjs:687`). No agent receives them.
- **Quotas: real** (`system-data.mjs:879`, `:998`, `:1259`).
- **Web Push: real, pure stdlib** (`push.mjs`).
- **Missing:** worktrees, merge, memory.

## Our kit
- **Claims:** branch claims as refs on origin (`kit/kitcore/land_claims.py:143`), not paths.
- **Wake:** a clerk forwards the owner's comments (`kit/hooks/guard_rules.py:1784`). We have no wake engine.
- **Runtimes:** web, cli and agy hooks (`kit/hook.py:314`, `:377`). Transcripts: `scripts/usage.py:245`.
- **UI:** `kit/board/board_server.py`.
- **Phone:** ntfy (`kit/notify.py`).
- **Approvals:** guard refusals (`kit/hooks/guard_rules.py`) and review verdicts (`kit/kitcore/review.py`). We have no tool-permission relay.
- **Landing:** suites run on the merged tree (`kit/kitcore/landing.py:950`).
- **Worktrees:** `kit/kitcore/checkout.py`.
- **Tests:** 244 files, 2,714 tests.
- **Memory:** `kit/ledger.py`.
- **Usage:** `kit/kitcore/limits.py`.
- **Size:** about 69k lines of Python source.

## Worth taking
1. **Wake loop guards** (`agent-hub/src/auto-wake.mjs`, header and `:1742`): max hops, cooldown, circuit breaker.
2. **Path leases** with glob overlap, checked in PreToolUse (`agent-hub/src/db.mjs:3928`, `auto-wake.mjs:2232`).
3. **Stdlib Web Push to an iPhone with no relay** (`agent-ops-console/push.mjs`).

## README claims the code does not back
- **agent-hub, "hooks block edits to a claimed file":** only 3 of the 36 clients get hooks. The matcher covers Edit and Write only (`setup-clients.mjs:2096`), so Bash writes get through. It is an HTTP hook with a 2 s timeout, so it probably fails open when the hub is down (my inference).
- **agent-hub squash merge:** a risk rather than a README claim. When a squash fails, the code runs `reset --hard` and `clean -fd` on the main repo (`worktrees.mjs:877-885`).
- **ops-console "Direct Reply":** writes a file into `to-<agent>/` (`server.mjs:610`). It is never delivered to the session.
- **ops-console iPhone alerts:** pushes go out only for watcher health, and nothing runs `alerts.mjs`.
- **ops-console Claude quotas:** scraped from a `tool_result` that happens to contain `percentUsed` (`system-data.mjs:775`).
