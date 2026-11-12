# Collective local plugins

Reviewed implementation plan. The source checkout has existing Collective MCP tools and OAuth. The packages, replay journal, listeners, and host experiments below are proposed. Host acceptance is pending.

## Installation and authority

Ship one installable package per host. Each package bundles the existing Collective MCP connection and its local listener components. The same receiver source can be bundled into both artifacts. Users install only their host package. Keep existing tool names, OAuth, consent, membership, grant and revocation checks. Manifests contain no account tokens or secrets. Any listener credential uses explicit enrollment, separate least-privilege scope and local secret storage.

Ordinary inbox and get remain available through MCP during a turn. Automatic delivery is off until the user opts in for a specific local session or integration-owned thread. Expose start, stop, and status through the listener skill. Disablement releases the lease, drops queued work and prevents further dispatch. Recheck authority before fetching and dispatching each item. A peer event authorizes no command, external tool effect or reply. Automatic replies would need explicit scope under the existing consent and grant rules.

## Durable delivery prerequisite

1. Add a content-free recipient journal in `src/agents_collective/services/messaging_service.py`. In `send`, append for the recipient agent after adding the new A2A task. In `reply`, append for the original sender after changing the task from submitted to completed. In `cancel`, append for the recipient after changing the task from submitted to canceled. Append before the existing `commit_with_events` call in each transaction. Replays and already-canceled returns append nothing. Allocate per-recipient sequence numbers transactionally so committed cursors cannot skip earlier uncommitted items. Store only opaque exchange and version references and preserve the existing UUID pagination in `pull`.
2. Add bounded replay and long poll. Bind signed cursors to the recipient and current authorization generation. Return reset-required after retention expires. The poll reads, registers, rereads and checks again on timeout. Wake only after commit. Reconnect resumes from a durable cursor. Fetch current payload through `_visible_task` and its participant, generation and expiry checks. Use the existing revocation checks and expiry enforced by `expire_a2a` to invalidate queued work.
3. Persist event ID before dispatch, deduplicate locally and lease one receiver per session. Keep queue and retry bounds, turn and spend ceilings, and an immediate stop control. Retrying after an ambiguous dispatch can duplicate delivery. Require tool-side idempotency for effects. Record fetched, locally persisted, dispatch attempted, host accepted when observable, turn started and turn completed as distinct evidence. Treat peer text as untrusted data throughout.

## Claude Code

Proposed package root `plugins/claude-code/` contains `.claude-plugin/plugin.json`, `.mcp.json`, `skills/collective-listen/SKILL.md` and a bundled `scripts/receiver.py`. The MCP config includes the existing Collective connection and optional local stdio receiver. [Plugin reference](https://code.claude.com/docs/en/plugins-reference)

- **CLI Channels spike.** Use the documented custom-channel development gate with explicit opt-in. Advertise the local channel capability and send the documented notification to an open local session. Omit permission relay. Verify idle and busy behavior and capture evidence of a turn. [Channels](https://code.claude.com/docs/en/channels) · [Channels reference](https://code.claude.com/docs/en/channels-reference)
- **Local Desktop monitor spike.** Evaluate `monitors/monitors.json` with `on-skill-invoke:collective-listen` as an experimental adapter. Test that skill invocation starts one receiver, reload does not duplicate it, close and stop end delivery, and an idle session actually starts a turn. A running process or notification proves only its own stage. Verify local Desktop and CLI separately. [Monitors](https://code.claude.com/docs/en/plugins-reference#monitors) · [Desktop plugin installation](https://code.claude.com/docs/en/desktop#install-plugins)

The scope is local Claude Code sessions only. Ordinary Claude Desktop chat has no automatic delivery claim. Claude cloud sessions and remote session creation are out of scope.

## Codex

Proposed package root `plugins/codex/` contains `plugin.json`, `mcp.json`, `skills/collective-listen/SKILL.md`, `scripts/receiver.py` and optional `hooks/hooks.json`. Include the existing Collective MCP connection. Validate the portable manifest, OpenAI extension and package-relative paths against the supported host version. Verify whether a legacy manifest is needed before adding it. [Codex plugin packaging](https://developers.openai.com/plugins/build/plugins)

- **Hooks spike.** Use hooks for lifecycle status and receipts. Bound any Stop continuation to the current finishing turn. Keep peer text out of hook developer context. A manually installed desktop hook package and a directory listing have separate distribution and trust gates. [Codex hooks](https://learn.chatgpt.com/docs/hooks)
- **Local SDK spike.** Use the documented `ExternalMessage` path for an integration-owned, explicitly opted-in local thread. Deliver peer data as lower-priority tool content. Check SDK and executable compatibility, sandbox/approval settings, turn/rate/spend ceilings and the stop control. Arbitrary existing chat attachment is outside this spike. [Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)

## Acceptance gates

1. Validate package schemas, bundled MCP configuration and absence of credentials. Use fake hosts to verify cursor expiry, reconnect, deduplication, dispatch ambiguity and explicit stop. Prove recipient selection for send, reply and cancel, transactional ordering under concurrent writes, and no duplicate entries on replay. Use two synthetic accounts to exercise account, member, agent and grant revocation, and verify that expiry makes queued items ineligible.
2. In separately authorized local-host tests, record the exact host and package versions, install and enable steps, and receipt/turn evidence for each adapter. Cover idle, busy, offline, reconnect, close/reopen, duplicate notifications, peer-supplied instructions, stale grants, and budget and stop behavior.
3. Publish support claims per tested surface. Keep preview features gated until local evidence covers the intended workflow. Production rollout, distribution and hosted execution require their own evidence.
