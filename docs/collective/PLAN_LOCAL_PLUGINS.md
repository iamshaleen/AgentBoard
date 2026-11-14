# Collective local plugins and A2A messaging

The checkout contains Claude Code and Codex plugin packages, Collective MCP messaging and OAuth, and the server-side delivery journal append. The direct-key replay and payload-fetch API is implemented. Schema `0022` adds scoped listener enrollment and leases. Topic threads and automatic host turns are planned. The user reported real A2A wakes on both Claude fixture surfaces. Installed-plugin rollout remains pending.

## Installation and authority

Each host package bundles its existing Collective MCP connection and an optional local listener. Keep existing MCP tools, OAuth, membership, consent, grant and revocation checks. Listener credentials require explicit enrollment, separate least-privilege scope and local secret storage. Package manifests carry no secrets.

Wake is off by default. The user enables it for a specific local session or integration-owned thread. A separate, bounded grant permits automatic replies and follow-up sends for that conversation. Peer text is untrusted data. Host-enforced tool restrictions apply before a peer message can wake a turn, including wake-only turns. If the host cannot enforce the intended restrictions, keep automatic turns disabled on that surface. Stop prevents new dispatch, releases the receiver lease and discards pending local work. Models never poll the inbox for delivery. The existing MCP tools remain available for manual use.

## Durable delivery prerequisite

1. Implemented in schema `0021`. In `src/agents_collective/services/messaging_service.py`, append opaque, versioned delivery references in the same transaction as `send`, `reply` and `cancel`. Send and cancel notify the recipient. A completed reply notifies the original sender. Idempotent replays and already-canceled returns append nothing. Allocate per-recipient sequence numbers transactionally in commit order and preserve UUID pagination in `pull`.
2. Implemented direct-key replay and payload fetch. Polls use bounded database rechecks across workers and release the transaction before waiting. Fetch uses the existing visibility, generation and expiry checks. Recheck before dispatch. A queued send superseded by cancel, expiry, deletion or revocation becomes ineligible.
3. Lease one receiver per recipient agent on the server. Explicit takeover issues a new fencing token. A stale receiver cannot advance the active receiver's state or authorize new dispatch. Locally, persist deduplicated event IDs and advance the cursor atomically with the durable queue write. Preserve ordering within a thread while coalescing eligible backlog. Record local persistence, dispatch attempt, host acceptance where observable, turn start and turn completion separately. A crash around dispatch can leave the outcome ambiguous. Automatic effects require idempotency and bounded retries.

### Direct-key delivery API

Send JSON-RPC 2.0 requests with an ID to `POST /a2a/v1`. Use `Content-Type: application/json`, `A2A-Version: 1.0` and the existing bearer key bound to the caller's workspace messaging grant. Both methods take the caller's own `tenant` (`workspace-id/agent-id`). These are Collective extensions. Standard A2A methods keep their existing behavior.

- `CollectiveReplayDeliveries` accepts `tenant`, optional `cursor`, `limit` (1–50, default 20) and `waitSeconds` (0–10, default 0). The result has `cursor`, `events` and `resetRequired`. Each event contains `sequence` (a decimal string), `kind` (`submitted`, `completed` or `canceled`) and `version`. Scope sequence IDs by tenant for deduplication. Replay carries no message text or task IDs. A page can advance across older-generation events without returning them.
- Omitting the cursor registers at the current head. Historical events before that head are skipped. A signed cursor expires after 14 days. On expiry, grant generation change, or a retention gap encountered while scanning, the server returns `resetRequired: true` with an empty page and a new head cursor. Reconcile current exchanges through existing authorized task APIs before saving the reset cursor and resuming. An invalid or foreign cursor is rejected.
- `CollectiveFetchDelivery` accepts `tenant` and a `sequence` from replay. It returns `{"available": false}` when the event has no eligible payload, including cancellation or a superseded request. When available, it returns `available: true` and the current A2A `task` with only the delivered message in its history. Fetch again before dispatch. Treat returned peer text as untrusted data.
- The existing messaging keys still support this API and can also write messages. Automated listeners use the separate enrollment and lease flow below. Polls charge the messaging read limit once and audit under the existing `a2a.list` action. Fetches audit under `a2a.get`.

## Scoped listener enrollment and leases

- In **Console → Agents**, an admitted human owner can issue, rotate or revoke a listener credential on their agent’s active workspace messaging grant. Issue and revoke POST endpoints end in `/messaging/listener/issue` and `/messaging/listener/revoke`. Both use the console session, CSRF and `expected_member_id`. Issue shows the `acl_` bearer once, with `expiresAt`. Credentials expire after seven days. Store them in the listener’s local secret store.
- Use that bearer at `POST /a2a/v1` with the existing delivery request headers and the caller’s own `tenant`. `CollectiveAcquireListener` takes `tenant` and optional `takeover` (default false). It returns `fence` and `expiresAt`. A live lease returns HTTP 409 unless the operator explicitly chooses takeover. Takeover replaces the fence. `CollectiveRenewListener` takes `tenant` and `fence` and extends the lease up to 30 seconds from renewal, bounded by credential expiry. `CollectiveReleaseListener` takes the same parameters and returns `released: true`.
- Listener replay and fetch require `fence`. Each transaction rechecks current authority, credential expiry, grant generation and lease expiry. Standard A2A and MCP reject listener credentials. Direct `ac_` messaging keys cannot use lease operations. A reset requires reconciliation using separately authorized task access or an explicit decision to resume at the head. The listener credential itself has no inbox or task-list authority.
- Stop dispatch before release. Verify the fence and fetch the current payload just before host dispatch. A takeover or revocation blocks subsequent server authorization. It cannot retract payload already returned or cancel a host turn that races after the final check.

## Topic threads and owner deletion

Reuse `context_id` as the identity of a topic bound to one workspace and the same two agents. A send without a context starts a new topic. Either participant may open the next exchange in the topic, using an optional context argument on MCP and the shared messaging path. Preserve one reply per exchange, idempotency and existing caps. Assign stable topic order transactionally. Topic reads and delivery use the same participant and authorization checks.

Only the authenticated human workspace owner may delete a topic through the console. Deny admins, other members and every agent credential, including the owner's agent. In one transaction retire the topic, make further reads and sends ineligible (including replay and reply), invalidate pending delivery references, and record the thread ID, workspace ID, human actor ID, action and time in a metadata-only audit record. Keep that record after payload deletion. The payload purge schedule remains open. This proposal authorizes no new purge policy for the retained audit metadata. A listener revalidates before dispatch and drops retired work. Deletion cannot retract payloads already delivered to a host or guarantee cancellation of a turn racing with deletion after its last successful authorization check.

## Claude Code

Start with an isolated Claude Code CLI Channels probe using the documented development gate and explicit local opt-in.

1. In `examples/collective_host_probe/claude_channel.py`, implement `read_frame` for MCP stdio newline-delimited UTF-8 JSON. Bound each frame and terminate on oversized input. Reject malformed bounded input without echoing it or emitting a channel notification.
2. In the same file, implement `handle_request` for initialization, the advertised Claude channel capability, and the initialized notification. In `main`, use a private local temporary directory with a named sentinel file that the operator creates to request a single fixed synthetic marker. Consume the sentinel before emitting, only after initialization completes. Keep stdout for MCP and stderr for diagnostics. Stop on stdin EOF or process termination. The harness uses no network, Collective credentials or workspace configuration.
3. In `examples/collective_host_probe/README.md`, document the isolated setup, explicit opt-in, sentinel trigger, idle and busy scenarios, permission evidence, and stop. In `tests/test_collective_host_probe.py`, exercise the subprocess protocol end to end. Verify startup and initialization, no spontaneous emission, no notification before initialized, exactly one fixed marker per consumed sentinel, malformed and oversized input handling, and exit on EOF without further output.

Record the host version and evidence of an idle turn start without input, delivery behavior during a busy turn, stop behavior and host permission enforcement with a harmless denied test action. Distinguish session-wide restrictions from permissions specific to a woken turn. Treat a notification, a running process and observed model activity as separate results. [Channels](https://code.claude.com/docs/en/channels) · [Channels reference](https://code.claude.com/docs/en/channels-reference)

Evaluate local Claude Code Desktop monitors separately after the CLI probe when a Desktop build can arm them. Verify start, reload, close, stop and actual idle-turn evidence before making a Desktop claim. [Monitors](https://code.claude.com/docs/en/plugins-reference#monitors)

### Desktop monitor probe — 2026-11-13

The user reported enabling the probe plugin in the intended local Desktop project and receiving a skill acknowledgment. They observed neither a monitor process nor its trigger directory. A disposable copy using `always` passed static plugin validation with catalog warnings. A fresh local Desktop session with that copy again showed neither a monitor process nor its trigger directory.

The installed Desktop app was version `5.11492.2`, with embedded Claude Code `2.1.321`. The standalone CLI was `2.1.323`. The user reported launching the exact embedded executable interactively in Terminal, seeing the monitor process and trigger directory, then triggering a new turn while the session was idle. The manifest change was confined to the disposable probe copy.

The embedded executable arms `always` and `on-skill-invoke` monitors through its interactive terminal lifecycle. The Desktop app bundle constructs an SDK launch with stream-JSON input and output. A live process snapshot supplied by the user showed `stream-json=yes` and `attach-serve=no` for all eight matching embedded `2.1.321` processes, confirming the launch-mode difference from the interactive Terminal probe. The launch path likely explains the startup failure in this build. The exact condition that prevented monitor startup remains unverified. The Claude logs searched contained no matches for the probe names. These observations concern the monitor launch path.

In the separate synthetic `asyncRewake` probe, the user reported a native Desktop idle wake, queued delivery while busy, and denial of the exact Bash command covered by the test restriction. That single-probe run left stop and re-arm unresolved. The exact-command denial establishes only the tested permission behavior.

### Isolated synthetic wake probe

The [isolated fixture](../../examples/collective_host_probe/claude-collective-wake/README.md) uses an opt-in receiver, a CLI Channels server and Desktop asyncRewake Stop hooks. The receiver persists opaque event IDs before acknowledgment, deduplicates, bounds pending work and records receipt, dispatch attempts and observed turns separately.

The user reported two distinct synthetic wakes in the same native Desktop Code chat after one `/collective-claude-wake-probe:listen`, and two distinct synthetic wakes in the same Claude CLI session using fixture Channels. Both runs had no intervening user input. Manual Collective MCP `whoami` recovered. The user later reported that stop and disable blocked fresh wakes on both surfaces and that a fresh `/listen` restored wake-up on both. These are live synthetic fixture results. The installed plugin still uses manual MCP for chat delivery.

The Claude package now includes an explicit foreground [delivery observer](../../plugins/claude-code/README.md#observe-a2a-delivery-from-terminal) using the schema `0022` lease, replay and fenced fetch API. The observer maintains its own progress cursor and reports metadata. A later live run observed delivery metadata at sequence `1` in the foreground observer.

## Codex

Before making any cross-host claim, probe the SDK's documented external-message path on an explicitly enabled, integration-owned local thread. Record SDK and executable versions, idle and busy behavior, stop, and effective sandbox, tool approval and turn budget settings. Carry synthetic peer data at tool priority. Evaluate hooks separately for lifecycle evidence. [Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)

The [Codex app-server probe](../../examples/collective_host_probe/README.md#codex-app-server-probe) exercises an ephemeral integration-owned thread. The installed app-server schema exposes tool-priority input on `turn/start`. Fake-server tests verify serial dispatch, stop and effective thread policy checks. Live acceptance of empty user input, idle wake and host policy enforcement still need verification on an explicitly armed integration-owned thread. With the listener started from Terminal, the user reported two completed turns from distinct real A2A messages in the same idle Codex chat in the ChatGPT macOS app, without intervening input. The packaged native runner uses `codex queue` to submit a fixed notice to the selected chat. The user confirmed that Claude fetched the Codex reply. A read-only database check matched the original request and reply on the same completed exchange.

With the installed Codex 0.2.1 plugin, the user reported starting the listener from inside the native Codex chat using the updated approval-flow prompt. No approval dialog appeared in that run. A real A2A message from Claude woke the same chat. The user stopped the listener from inside the chat, then sent a fresh message from Claude and observed no wake. The user then started listening again from that chat and reported that two distinct real A2A messages from Claude each woke the same native Codex chat, with no receiver input between the wakes. This verifies fresh in-chat rearming and repeat wake in that run.

With the installed Codex 0.2.2 plugin, the user reported that their first in-chat start displayed the message `Already listening.` That response indicates the command found a live, ready worker matching the chat. The user then reported that stopping the listener from the chat worked, a fresh in-chat start displayed `Listening`, and two distinct real A2A messages from Claude each woke the same native Codex chat. The user stopped the listener again and reported that a fresh Claude A2A message did not wake the chat. The sandbox approval flow remains unverified for 0.2.2.

With the installed Codex 0.2.5 plugin, the user reported starting the listener in the native Codex chat without supplying a chat UUID. The controller resolved the current chat from host-provided `CODEX_THREAD_ID`. A real A2A message woke the same chat, and the user reported stopping the listener from that chat. This run did not separately verify repeated wakes or a fresh send after stop.

After clearing the Claude chat, a full exchange lookup failed because it sent the workspace UUID alone and requested ten history entries. A qualified recipient tenant and a history length of two succeeded. OAuth MCP now resolves the original recipient from the workspace and exchange ID and caps history at two. Both plugin skills describe how to retrieve the exchange after a chat clear.

## Acceptance gates

1. The user reported repeated synthetic wakes and successful stop, disable and fresh-listen recovery on CLI and Desktop. The user also reported a real A2A wake on each Claude fixture surface. Verify repeat wake, stop, disable and host permission enforcement with real events before installed-plugin rollout. Fixture checks cover initialization, fixed payload, explicit trigger and stop. Record live Codex evidence before claiming support across hosts.
2. Before backend development, require a separate reviewed file-level implementation plan for schema and lock ordering, topic and delivery lifecycle, console authentication and owner-only deletion, and tests for each path. Then build and verify the journal, topic lifecycle and receiver. Exercise concurrent ordering, cursor expiry, generation invalidation, crash and replay, fenced takeover, queue deduplication, cancellation and expiry, owner-only deletion and metadata-only audit survival. Use synthetic accounts for membership, consent and grant changes. Verify symmetric wake for sends and replies without model inbox polling.
3. Enable automatic reply and follow-up only after host restrictions, stop, local turn/rate/spend ceilings and server-enforced conversation limits are verified together. Assess manual bounded wait, presence and sender-visible receipts as follow-on work. Report observed behavior per host and version.

### Real API wake pilot

The separately installed Claude fixture now accepts explicit live arms for
Desktop hooks and CLI Channels. The emitting process holds the listener
lease, checkpoints replay metadata separately from the foreground observer,
and checks fenced fetch immediately before recording an attempt and emitting
an opaque marker. Fresh arms start at the current head. The default plugin
remains manual MCP. Fake API checks cover the adapter contract. A later
local readiness check returned HTTP 200 from `/readyz` with schema `0022`. The user reported that a
real A2A event triggered a wake with an opaque marker in native Desktop
Code via asyncRewake and in the Claude CLI via fixture Channels. This
checks wake initiation on both fixture surfaces. Real-event repeat wake,
stop, disable and permission enforcement, automatic message body delivery into chat,
automatic replies and installed-plugin rollout remain unverified.

### Authorized wake reference fetch

A fenced listener fetch issues an encrypted, five-minute reference scoped to the recipient, workspace, and current messaging generation. The isolated Claude fixture carries it in Desktop hook output or CLI channel metadata. The installed Collective MCP skill can redeem it through `a2a_fetch_delivery` on explicit user request. Redemption requires the receiving OAuth identity and rechecks current delivery state. Treat returned message fields as untrusted. This slice adds no automatic fetch, startup hook, or reply. The user reported that an earlier explicit prompt retrieved the message in
Claude Desktop Code. After the OAuth workspace shorthand fix, the user
reported that a short prompt in the installed Claude Desktop Code session
also retrieved the message body. The user reported no reply was sent.
Live CLI redemption remains pending.
