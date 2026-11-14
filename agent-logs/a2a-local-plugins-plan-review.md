# A2A local plugins plan review

GPT-6 Astra reviewed the revised `docs/collective/PLAN_LOCAL_PLUGINS.md` at high reasoning effort and approved the isolated Claude Code CLI Channels probe only. The reviewed plan SHA-256 was `704b5df1fb38249bbf87bcf55ebb9eb825fdc56a0bf147195de802bde5d7fbfd`.

The later backend plan requires a separate file-level review covering authorization and lifecycle lock ordering, bidirectional reads, retention and audit survival. The probe implementation passed five subprocess tests, Ruff and the diff check per the builder. The gstack browser attempt to check the official Channels reference failed. Live host wake and permission enforcement remain unverified.

GPT-6.1 Sol recorded this outcome. Planning used gstack engineering review guidance and graphify query `delivery_journal context_id receiver`, which returned broad navigation results. The graph is stale after the documentation changes.

## Desktop probe documentation — 2026-11-13

GPT-6 Astra approved the numbered documentation plan before GPT-6.1 Sol updated the local plugin plan and progress record. Graphify query `A2A local plugins Desktop monitor probe` surfaced both documents. No gstack documentation workflow fit this update to existing, unshipped notes. The graph is stale after the documentation changes.

GPT-6.1 Sol used gstack investigate for the monitor startup diagnosis. Graphify query `PLAN_LOCAL_PLUGINS monitor` surfaced the plan and its probe section. Inspection of the installed Desktop bundle and the embedded executable identified the SDK stream-JSON launch path and the interactive terminal monitor hook. The sandbox denied live process inspection, so the diagnosis remains build-specific and the native child arguments remain unverified.

GPT-6 Astra approved the follow-up documentation plan before GPT-6.1 Sol recorded the user's live process snapshot. All eight matching embedded `2.1.321` processes showed `stream-json=yes` and `attach-serve=no`. The snapshot confirms the launch-mode difference. The exact condition that prevented monitor startup remains unverified. The graph is stale after the documentation changes.

## Desktop asyncRewake fixture

GPT-6 Astra approved the numbered synthetic asyncRewake fixture plan at high
reasoning effort before GPT-6.1 Sol implemented the isolated plugin, marketplace,
setup instructions and subprocess tests. The builder used gstack QA-only to
check the fixture contract. Graphify query `collective_host_probe desktop-monitor`
returned broad results, so the builder checked the existing fixture files directly.
The graph is stale after the fixture changes. Native Desktop behavior requires a
live run.

## Server journal append

GPT-6 Astra approved the numbered server journal plan at high reasoning effort
before GPT-6.1 Sol implemented the append-only slice. Schema 0021 adds the
per-recipient sequence head and task-linked events. Send, reply and cancel use
their existing transaction, with expiry cascading through the task foreign key.
The head remains after expiry. Existing tasks receive no backfill.

Graphify query `messaging_service _append_delivery A2ATask` located the
messaging model and service. The graph is stale after these changes. The
migration skill guided the populated upgrade and parity check. Gstack QA-only
guided the focused verification. The gstack update check returned unknown.

Focused SQLite suites passed 102 and 28 cases, with the populated migration case
included in both selections. The disposable PostgreSQL 17 run passed 54 cases,
including managed runtime DML and migration parity. A separate PostgreSQL run
passed both direct blocker checks for commit visibility and rollback sequence
reuse. Ruff, focused mypy and git diff --check passed.

## Server replay and payload fetch

GPT-6 Astra approved the file-level plan at high reasoning effort using
gstack plan-eng-review. GPT-6.1 Sol implemented the direct-key API. The review
required strict extension dispatch, standard SDK version checks, fresh
authorization per poll transaction, cancellation cleanup, once-per-request rate
and audit handling, reset without partial events, and current-state fetch.

Graphify query `A2ADeliveryEvent _Boundary _visible_task` located the direct
boundary but had few journal results. Source inspection supplied the current
model, handler and audit details. The graph is stale. The gstack QA-only
preamble ran, but the update check returned unknown. The frozen audit
projection uses existing list and get actions for these reads, avoiding a
vocabulary migration.

Focused SQLite A2A protocol and service suites passed 51 cases. The disposable
PostgreSQL 17 run passed all 16 replay and fetch cases. Checks include scoped
and expired cursors, revocation, retention gaps, terminal-state fetch,
transaction release during wait, and disconnect cancellation. Focused Ruff,
mypy and git diff --check passed. Live endpoints and host integrations were
outside this slice.

## Codex app-server synthetic wake probe

GPT-6 Astra approved the plan at high reasoning effort with gstack
plan-eng-review. Review required a private app-server and isolated configuration
instead of relying on disabled plugin IDs, verification of the returned policy,
and matching turn lifecycle events. GPT-6.1 Sol implemented the standalone
probe and ran gstack QA-only with a fake app-server. The gstack update check
crashed and reported unknown update status.

Graphify query `collective_host_probe` returned unrelated results. The existing
probe runbook and the installed `0.167.0-alpha.4.1` generated protocol schema
supplied the relevant contract. The graph is stale after these edits.

Focused tests cover mismatched turn notifications, a second trigger while
busy, effective policy rejection, malformed and oversized frames, early
server exit, and stopping before dispatch. Live model acceptance and
permissions were outside this slice.

## Scoped listener credentials and leases

GPT-6.1 Sol implemented the numbered schema `0022` plan after GPT-6 Astra
approved its revision. The review used gstack `plan-eng-review`. Graphify query
`MessagingGrant listener A2A replay` located existing messaging and authorization
paths. Current source established the lock order and transport boundary. The
graph snapshot is stale after implementation. gstack QA-only started but its
update check failed, leaving update status unknown.

Schema `0022` adds listener-only credentials and fenced leases. Standard
messaging and the direct-key delivery contract are preserved. The audit guard
and checkpoint verifier accept the new metadata-only listener actions.

Focused regression suites passed 128 SQLite cases. The final combined
SQLite and disposable PostgreSQL 17 selection passed 19 cases with two
fixture skips. Checks included audited mutation rollback, concurrent lease
acquisition, rotation and takeover during held replay, managed-role
privileges, migration parity and downgrade refusal with retained audit.
Ruff, mypy and whitespace checks passed. No live host calls or deployment.

## Codex delivery observation runner

GPT-6 Astra approved the GPT-6.1 Sol plan through gstack `plan-eng-review`.
The shipped scope uses the existing scoped delivery RPCs and records
observations without starting Codex turns. The process lock and atomic state
snapshot protect cursor and pending-event updates. Revocation, uncertain
renewal, and reset stop processing without clearing pending state.

GPT-6.1 Sol used Graphify query `CollectiveAcquireListener delivery_service`
and confirmed the contract in source because graph results were stale.
The graph remains stale. Gstack QA-only started, but its update check failed.
The combined listener and fake host probe suite passed 15 cases. Scoped
Ruff and whitespace checks passed. Live Collective and model calls were
outside this slice.

### Claude packaged delivery observer

GPT-6.1 Sol planned and implemented the bounded first integration slice. GPT-6
Astra approved the plan at high effort using gstack engineering review. The
Claude package includes a parity-tested copy of the canonical Codex listener.
The observer uses the existing scoped lease, replay and fetch API and prints
metadata only. Its cursor tracks observation progress. No manifest or hook
changes were made.

The user reported successful stop, disable and fresh-listen recovery on
native Desktop Code and Claude CLI with the isolated synthetic fixture.
Focused tests exercised both packaged observers. Live API and Claude chat
dispatch remain unverified. The Graphify snapshot is stale.

GPT-6 Astra approved the separately installed live adapter with explicit
opt-in, fenced pre-dispatch validation, bounded requests, separate cursor
state, and marker-only wake output. GPT-6.1 Sol implemented it in the
isolated fixture. The graph snapshot is stale.

### Authorized wake reference

GPT-6 Astra approved the revised plan under gstack plan-eng-review. Required amendments adopted: OAuth-only actor-bound redemption and existing get audit classification, dictionary MCP adaptation with untrusted message fields and response bound, reference propagation on both isolated hosts, and focused security and host-path checks. Graphify query returned stale paths. Source verified directly. Graph stale after code changes.
