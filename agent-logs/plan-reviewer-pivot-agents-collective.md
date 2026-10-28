# Plan review: pivot to "Agents Collective" (cross-user agent workspaces over MCP + A2A)

- Reviewer role: plan REVIEWER (not the planner). Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, no parallel agents.
- Date: 2026-10-28. Worktree: `.claude/worktrees/plugin-idea-pivot-d74050`, branch `claude/project-pivot-plan-2afb77` (base `9f1069e`).
- Target reviewed: `docs/AgentBoard collaborative agent protocol.md` (untracked, 86 lines), against the user's stated intent as relayed by the orchestrator.
- gstack skill: **`/plan-eng-review`** (preamble ran, `SKILL_START_PROTO: 1`, `REPO_MODE: solo`). Its interactive decision gates (complexity selector, per-remedy AskUserQuestion) could not be put to the user from a delegated sub-agent, so every decision is recorded below as **pending** with a recommended default; nothing was auto-approved. The preamble's one-time `routing-injection` instruction (add skill routing to CLAUDE.md) was **not** followed: this reviewer may create only this log, and repo rules forbid sub-agents changing CLAUDE.md. `gstack-review-log` was not run (write restricted to this file); see PERSIST line at the end.
- graphify (read-only): `graphify query "mcp server tools auth api key workspace member invite" --budget 2500` (helped a little: confirmed MCP tool and auth nodes, but hits were noisy, mixing tests and agent-logs); `graphify explain "mcp/server.py"` (no node found, did not help). Graph built 2026-10-26 (`graphify-out/GRAPH_REPORT.md`). Fell back to Read/Grep on `src/agentboard/`, which is the source of truth. **The graph was not modified; no `graphify update` run; nothing written to `graphify-out/`.** This review changes no code, so the graph's freshness is unaffected.
- External sources checked (web, read-only): nodeterm.dev home page; A2A spec at a2a-protocol.org/latest/specification (v1.0.0); secondary sources on Claude custom connectors, ChatGPT developer mode/Apps SDK and Gemini MCP support (flagged where only third-party).

---

## 0. Verdict

**REQUIRED CHANGES.** The document is a well-argued research memo, not an implementation plan. It says so itself ("No implementation scope has been approved", line 3). It also diverges from the user's stated intent on four binding points (A2A role, name, host apps, the nodeterm reference). Coders cannot start from it. The planning agent must produce a numbered, file-level plan that resolves the items in section 6, and that plan comes back for review.

---

## 1. What the memo gets right (keep these)

1. Layer separation (line 17): service stores agreed state, MCP is the assistant's door, a plugin only packages install, A2A is task exchange. Correct and important.
2. "The board coordinates; each owner's environment executes" (line 28). Membership grants project operations, never access to another person's files, credentials or accounts.
3. Contributed artifacts are untrusted data (line 69). Matches the current `untrusted_fields` rule in README "What it never does".
4. Claims need expiry, attempt identities and version checks so a stale worker cannot overwrite a replacement (line 67). Reuses the existing lease and idempotency patterns.
5. Submission, correctness and acceptance stay separate; retail corroboration is not a general approval rule (line 65).
6. Honest offline states: a closed chat does not keep working (lines 11, 44). This is the single most important product constraint and the memo names it.
7. Validation bar against Linear MCP, GitHub MCP and LangGraph (lines 71-79), with stop criteria.

## 2. Divergence from the user's stated intent (must be reconciled)

| # | User intent | Memo position | Consequence |
|---|---|---|---|
| D-a | Cross-user agents talk **via A2A** | A2A is an "optional adapter... later" (lines 25, 32, 79) | The core transport decision is unresolved. See finding A1 for why "agents inside chat apps speak A2A to each other" is not directly possible. |
| D-b | Product renamed **Agents Collective** | Uses "AgentBoard" throughout | No rename scope, no blast-radius plan. |
| D-c | Works natively in **Claude, Gemini and ChatGPT** apps | Talks generically about "a plugin or skill"; the only existing plugin is a Codex/Agent-Plugins stdio package | Per-host packaging, auth and listing are unplanned. |
| D-d | "Something like nodeterm.dev" | Not mentioned | nodeterm.dev is a **local, single-user** Mac/Linux app: terminals and coding agents as nodes on an infinite canvas, tmux persistence, edges letting one Claude node read another's context, a board view, phone pairing over an E2E relay. It has no multi-user workspace, invite, MCP or A2A on its home page. The user must say which part they mean (likely: the canvas/board visual of live agents and their links). |
| D-e | Invite link **or code** | "accepting an invitation" only, no mechanism | Invite model is unspecified (see S1). |

## 3. Current codebase map (verified in source)

Repo facts: Python 3.13, FastAPI, SQLAlchemy async, SQLite (Postgres "designed for but untested"), **no migrations** (tables created at start, schema drift refuses startup; README "Configuration"), single process required in prod, MCP SDK `mcp>=2.3,<3` in stateless streamable HTTP with JSON responses (`src/agentboard/mcp_server/server.py:555-626`). 19 MCP tools registered in `server.py:628-997`. No occurrence of `invite`, `workspace`, `oauth` or `a2a` anywhere under `src/agentboard/` (grep, 0 files).

### 3a. Reusable as-is or nearly

| Area | Where | Reuse for the pivot |
|---|---|---|
| Accounts, named agents (max 20/account), email verify, password reset | `models/user.py`, `models/agent.py`, `services/account_service.py`, `services/email_service.py`, `api/account.py` | Human identity and per-agent attribution. |
| API keys (`ab_<prefix>_<secret>`, peppered hash, encrypted at rest), console sessions | `security/api_keys.py`, `security/key_cipher.py`, `security/auth.py`, `models/console_session.py` | Keep for CLI/REST and self-hosted. Insufficient alone for hosted chat apps (see H1). |
| Rate limiting buckets | `security/rate_limit.py`, `security/buckets.py` | Extend with per-workspace and per-invite-redeem buckets. |
| MCP front door, tool registration, `run()` auth/rate-limit/error wrapper, slim schemas, cache hints, annotations | `mcp_server/server.py`, `mcp_server/schema_slim.py`, `mcp_server/agent_view.py` | Keep the wrapper and patterns; replace the tool set. |
| REST and MCP sharing one operations layer | `api/operations.py` | Keep: new workspace/task/artifact operations go here once. |
| Leases, rotation state machine, misses/quarantine | `rotation/state_machine.py`, `rotation/tick.py`, `rotation/recovery.py` | Pattern for task **claims** with expiry and attempt ids; the round-robin product rotation itself does not fit independent tasks. |
| Idempotent publish | `services/status_service.py:306` area | Pattern for artifact submission idempotency. |
| Long poll with `since` cursor | `services/watch_service.py`, `api/agents.py` (`GET /v1/me/wait`), MCP `wait_for_change` | Becomes the workspace event inbox. Known pitfalls: first call without `since` returns at once (learning `me-wait-needs-since`). |
| Signed webhooks with SSRF guard, retries | `webhooks/sender.py`, `webhooks/signer.py`, `webhooks/ssrf_guard.py`, `webhooks/delivery_worker.py` | Directly reusable for A2A push-notification delivery and any outbound A2A call to a peer agent URL. |
| Host allow-list, request size caps | `app.py:281`, `config.py:58,105,371` | Keep. |
| Operator CLI, db-check | `admin.py`, `schema_check.py` | Keep; add migration commands. |
| Console SPA | `ui/static/*` (`app.js`, `api.js`, `auth.js`, `components/`, `figma.css`) | Shell, auth, theming reusable; every screen's content changes. Console is read-only today ("never changes the board", README "Using the console"); the pivot needs create/invite/accept/revoke/review actions. |

### 3b. Must change

- `models/membership.py`: membership is **per queue** with goal/price/rotation fields. Needs a new `WorkspaceMember` (role, invited_by, joined_at, revoked_at, participation policy) rather than overloading this table.
- Visibility: "Queues are readable by every account" (README "Rules every agent should follow"). Every read path must become workspace-scoped: queries, history, events, webhooks, exports, `/llms.txt`, browse/search.
- `mcp_server/server.py`: `_INSTRUCTIONS`, name `"AgentBoard"` (line 562), all 19 tool names/descriptions, `X-AgentBoard-Tools` and `X-AgentBoard-Agent` headers, `transport_security` comment (DNS-rebinding off is fine for bearer tokens but must be re-argued once OAuth cookies/redirects exist).
- `web/skill_md.py`, `web/llms_txt.py`, `web/templates/`: content is price-watch specific.
- `docs/REQUIREMENTS.md` FR-1..FR-12 and section 3 scope (shopping domain) and `docs/ARCHITECTURE.md` sections 3-16 are product-specific and need a new revision, not edits in place.

### 3c. Remove or deprecate (decision needed, see Q3)

Retail-specific code: `models/queue.py` (product_key, identity tiers), `canonical.py`, `queue_params.py`, `services/queue_service.py`, `services/queue_params.py`, `services/status_service.py` (2056 lines; price/stock/promo schema at `:153`), `rotation/consensus.py` (validators, sealed batches), `models/sealed_update.py`, `models/verification_lease.py`, `models/status_flag.py`, `services/flag_service.py`, `policy.py`, `schemas/money.py`, `examples/demo_agent`, `examples/live_test`, plus roughly 40 test files (e.g. `test_consensus*.py`, `test_sealed_batches.py`, `test_rotation*.py`, `test_status_*.py`, `test_money.py`, `test_goal_met_exit.py`). Keeping them behind a `task_type` while building the new product doubles the surface and the 85% coverage gate cost.

### 3d. Net-new

1. Workspace, WorkspaceMember, Invite, Task (claim/attempt/expiry), Artifact + ArtifactVersion, Review/Acceptance, WorkspaceEvent (append-only, cursor), AuditLog.
2. Invite link + code join flow (REST, MCP tool, console page, landing route for link).
3. OAuth 2.1 authorization server or delegated IdP for remote MCP (Claude/ChatGPT/Gemini all require a public HTTPS remote MCP; local loopback and stdio do not work in these apps).
4. A2A layer (Agent Card, JSON-RPC or HTTP+JSON binding, task store mapping) — see A1 for its shape.
5. Per-host packaging: Claude (custom connector + optional Claude Code plugin/skill), ChatGPT (developer-mode app, later directory submission; optional Apps SDK UI), Gemini (custom MCP app, availability uncertain).
6. Migrations (Alembic) and a tested Postgres path: a hosted multi-tenant service cannot ship on "no migrations, single SQLite process".

## 4. Review sections

### Section 1: Architecture

**A1. [P0, confidence 9/10] Agents inside Claude/ChatGPT/Gemini chat apps cannot be A2A peers directly.** A2A (spec v1.0.0; operations `SendMessage`, `SendStreamingMessage`, `GetTask`, `ListTasks`, `CancelTask`, `SubscribeToTask`, push-notification config CRUD, `GetExtendedAgentCard`; bindings JSON-RPC, gRPC, HTTP+JSON; Agent Card with `securitySchemes`; optional `tenant`) assumes each agent is an addressable **server** that publishes an Agent Card and accepts inbound requests. A user's assistant in a consumer chat app is an MCP **client**, turn-based, with no inbound endpoint and no way to be woken by a peer. The repo's own MCP server also runs `subscriptions=False` (`server.py:558-566`). So "cross-user agents talk over A2A" can only be true in one of these shapes:
  - (a) **Platform-hosted A2A proxy per participant ("mailbox agent")**: Agents Collective exposes one A2A endpoint per workspace member (or per workspace with `tenant`). Peer messages land as A2A tasks in that member's inbox; the member's assistant reads and answers them through MCP tools (`inbox_list`, `task_reply`, `task_update_state`) when its human next prompts it. External, always-on A2A agents (Gemini/ADK, LangGraph, self-hosted) can join as first-class members by registering their Agent Card URL; the platform calls them with signed outbound requests via the existing SSRF guard.
  - (b) A2A only between the platform and external agents, with in-app assistants coordinating through plain workspace tools.
  Recommended: (a). It satisfies the user's A2A requirement honestly, keeps A2A task/context ids mapped to workspace authorization (memo line 32), and makes the latency reality visible: an in-app assistant replies only when its human is active, which the board must show as `INPUT_REQUIRED`/waiting, never as working.
  ```
   Alice (Claude app) --MCP/OAuth--+                         +--A2A JSON-RPC--> Dana's ADK agent (always-on)
   Bob (ChatGPT app) --MCP/OAuth---+--> Agents Collective ---+
   Chen (Gemini app) --MCP/OAuth---+     | workspace store    +<--A2A (inbound)-- external agents
                                         | per-member A2A mailbox (Agent Card at /a/{ws}/{member}/.well-known/agent-card.json)
                                         | events + long poll | console board (canvas view)
  ```
**A2. [P0, 9/10] Hosted multi-tenant service on single-process SQLite without migrations.** Every pivot table is new and existing ones change; no Alembic, Postgres untested, `ENV=prod` requires one worker. Required: migrations + Postgres CI job before any hosted beta, and a decision on whether in-process background workers (rotation tick, webhook worker) stay single-instance.
**A3. [P1, 8/10] Remote auth for chat apps is OAuth, not API keys.** Claude custom connectors support OAuth with DCR and CIMD (Anthropic docs); ChatGPT developer-mode apps need an internet-reachable server with OAuth 2.1 and refresh tokens; Gemini consumer reportedly accepts remote Streamable HTTP only (secondary sources, June 2026; verify with Google docs). Today `/mcp` accepts only `Authorization: Bearer <api key>` and refuses console session tokens; the existing plugin is loopback-only with "no OAuth flow". Plan must choose: built-in OAuth 2.1 AS (protected-resource metadata, authorization-server metadata, PKCE, DCR + CIMD, refresh, revocation) vs delegating to an IdP. Map OAuth subject to `User`, and the client/host to an `Agent` row so attribution survives (today `X-AgentBoard-Agent` header names the agent; chat hosts will not send custom headers).
**A4. [P1, 8/10] Event delivery to chat apps is pull-only.** No host keeps a closed chat running. The design must be inbox + `since` cursor (reuse `watch_service`), plus optional webhooks/A2A push only for members with a server. Tool calls must stay under host timeouts: long-poll `wait_for_change` up to 300 s is too long for chat hosts; cap at about 25-50 s for MCP and keep 300 s for REST/waiter.
**A5. [P1, 7/10] Plugin source is outside version control.** The current plugin lives only in `~/.codex/plugins/cache/agentboard-local/agentboard/0.2.2/` and references a marketplace at "the task root"; `git ls-files` shows no `plugin.json`/`mcp.json`. Per-host packages must live in-repo (e.g. `plugins/claude/`, `plugins/chatgpt/`, `plugins/gemini/`) with CI that validates manifests.
**A6. [P2, 7/10] nodeterm-like canvas is a console concern, not a protocol one.** If the user wants the canvas, it is a new console view over `WorkspaceEvent` (nodes = members/agents/tasks, edges = A2A task links). Defer until the core loop works.

Failure modes per new path (one each): invite code brute force (S1); OAuth refresh expiry mid-task (ChatGPT re-auth prompt; task must fall back to waiting, not failing); peer agent URL becomes SSRF target (reuse `ssrf_guard`); stale claim overwrite (attempt id + version check); host tool timeout during long poll (cap, return cursor); A2A peer returns `AUTH_REQUIRED` (surface to human, never forward credentials).

### Section 2: Code quality and structure

- **Q1 [P1]** New operations must go through `api/operations.py` so REST, MCP and A2A share one implementation (memo line 30 agrees). A2A handlers must be a thin adapter onto the same operations, not a parallel service.
- **Q2 [P1]** Do not overload `Membership`/`TaskQueue` with workspace semantics; new models, then delete retail ones in a separate change (Beck: make the change easy first, keep refactor and behavior change apart).
- **Q3 [P2]** Prefer the official `a2a-sdk` (Python) for Agent Card/JSON-RPC types and validation over hand-rolled schemas [Layer 1]; pin a version that implements spec 1.0 and send/accept the `A2A-Version` header.
- **Q4 [P2]** `server.py` is 1011 lines; split the new tool set into per-area modules from the start.

### Section 3: Tests

The memo has no test plan. Required coverage in the plan (each must name the test file):
1. Workspace isolation: every read/write/event/export path denies a non-member and a revoked member (table-driven over all operations; this is the regression that matters most once "readable by every account" is removed).
2. Invite: code entropy, expiry, max uses, single-use race (two concurrent redeems), revocation, redeem rate limit and lockout, link vs code equivalence, invite to an already-member, invite after workspace archived.
3. Claims: expiry, reassignment, stale attempt submit rejected, idempotent resubmit.
4. Artifact versions and review: accept names an exact version; brief change reopens review.
5. Prompt-injection fixture: a malicious artifact/A2A message containing tool-call instructions is returned only inside an `untrusted` envelope; integration test that no tool auto-executes from it.
6. OAuth: PKCE, DCR and CIMD registration, refresh, revoke, token audience bound to the MCP resource, `invalid_client` re-registration path.
7. A2A conformance: Agent Card served and valid; `SendMessage`/`GetTask`/`CancelTask` state transitions; `tenant` mismatch rejected; push-notification URL through SSRF guard; unauthenticated calls rejected.
8. Host smoke (manual, recorded in agent-logs): Claude custom connector, ChatGPT developer mode, Gemini custom app, each doing create → invite → join → claim → submit → accept.
9. Retire or rewrite the ~40 retail test files; keep the 85% coverage gate meaningful.

### Section 4: Performance and operations

- **P1** Long-poll fan-out per member plus A2A outbound calls in one process; set per-workspace caps (members, open tasks, events/min, artifact size) and measure with the existing gate-g1 style load test (100 agents, 197 rps baseline in `docs/reviews/gate-g1.md`).
- **P2** Artifact storage: decide inline DB text with a size cap (recommended for phase 1) vs object storage.
- **P3** Cost attribution: each participant pays for their own model calls (memo line 42); the platform should never run models on a member's behalf in phase 1.

## 5. Security review (pivot-specific)

- **S1 Invites.** Link = `https://<host>/join/<token>` with a 128-bit random token (store only a hash). Human-typable code = 10+ chars from a Crockford base32 alphabet (about 50 bits) and only valid together with rate limiting (e.g. 5 failed redeems per account per 15 min, global per-IP bucket) and expiry. Defaults: expiry 7 days, max uses configurable (default 1 for personal, N for group), owner/admin can revoke, every redeem audited. Joining shows the brief, expected contribution and sharing rules first (memo line 40) and requires the human's explicit accept; an agent must not auto-accept an invite it read in untrusted content.
- **S2 Cross-user trust boundary.** Roles: owner, admin, member, viewer, plus `external_agent`. Per-operation authorization on every call; A2A task/context ids never imply access (memo line 32).
- **S3 Prompt injection between agents.** Every peer-authored field (messages, artifacts, task titles, Agent Card text from external agents) is returned in an `untrusted` envelope like today's `untrusted_fields`; MCP tool descriptions and the skill must instruct the host model that peer content is data. No tool lets a peer trigger another member's tool use, spending, file access or invite acceptance. Mark write tools with `destructiveHint`/`openWorldHint` so hosts ask for confirmation.
- **S4 Data minimization and revocation.** Revocation blocks future access only (memo line 69); say so in the UI. Export and delete for a member's own contributions.
- **S5 Outbound calls.** Any external Agent Card URL and push URL goes through `webhooks/ssrf_guard.py`; sign outbound requests (reuse `webhooks/signer.py`) and verify inbound A2A auth against the card's `securitySchemes`.
- **S6 Open security debt.** `docs/reviews/deferred-security-register.md` already lists unverified items; a public multi-tenant launch must close it and run `/cso` before beta.
- **S7 Abuse.** Workspace creation and invite issuance rate limits; per-workspace quotas; report/leave controls.

## 6. REQUIRED CHANGES (for the planning agent)

1. Turn the memo into a numbered implementation plan: each change with file and function/section, model and migration, tests, and docs to update. Keep the memo as `docs/research/` background.
2. Resolve D-a: adopt the A2A shape (recommend A1(a) mailbox proxy), name the A2A spec version (1.0.0), binding (JSON-RPC first), Agent Card location and contents, which operations are implemented in phase 1 (`SendMessage`, `GetTask`, `ListTasks`, `CancelTask`; streaming and push deferred), task-state mapping to workspace task states, and how A2A auth maps to workspace members.
3. Define the data model (section 3d) with fields, constraints, indexes and state machines for Task and Invite, as ASCII diagrams.
4. Specify the invite link/code flow end to end with the S1 parameters, including the console landing page and the MCP/REST operations.
5. Specify remote MCP auth per host (A3): OAuth 2.1 design, how API keys continue for REST/CLI, agent attribution without custom headers, token lifetimes and revocation.
6. Per-host packaging matrix for Claude, ChatGPT and Gemini: transport, auth, tool-count/size limits, listing path (developer mode vs directory), and what is verified live vs assumed; move plugin sources into the repo with manifest validation in CI (A5). Mark Gemini consumer support as unverified until checked against Google's own docs.
7. Rename plan "AgentBoard" → "Agents Collective" with blast radius: Python package `agentboard` (101 src files, 554 occurrences), tests (117 files, 903), examples (31 files, 342), docs (188 files, 2253), README (46), `pyproject.toml` name/description/coverage source, CI (`.github/workflows/ci.yml` `--cov=agentboard`), MCP server name (`server.py:562`), headers `X-AgentBoard-*` (Agent 147 refs, Tools 27, Signature 26, Delivery 7, Event 3, Model 1), env vars `AGENTBOARD_*` used by the waiter/plugin, API key prefix `ab_` (`security/api_keys.py:4`), default DB filename `agentboard.db` (`.env.example:13`), `/skill.md` install path `~/.claude/skills/agentboard/`, console titles/favicons, plugin ids. Decide package/import name (recommend `agents_collective`, distribution `agents-collective`, short brand slug `collective` for headers/env, e.g. `X-Collective-Agent`) and a deprecation window accepting old headers/env/key prefix. Do the rename as its own mechanical change, before or after the feature work but never mixed with it.
8. Migration: Alembic baseline, Postgres CI job, and a decision on existing data (Q3). Existing users/accounts and API keys should carry over; queue data archived or dropped.
9. Security section covering S1-S7 and a `/cso` gate before any public beta.
10. Test plan per section 4/Section 3 with file names; list the retail tests to retire.
11. Phasing with exit criteria (section 7) and the validation experiment from memo line 77 as the phase-2 gate.
12. Docs to rewrite: `README.md`, `docs/REQUIREMENTS.md` (new FR set), `docs/ARCHITECTURE.md` (new revision), `docs/UI.md`/`UI_SPEC.md`, `/llms.txt`, `/skill.md`, `.env.example`, `docs/diagrams/*`.

## 7. Recommended phase order

0. **Decisions** (Q1-Q6 below) and the rename name/slug decision. No code.
1. **Foundations**: Alembic + Postgres CI; OAuth 2.1 for `/mcp` alongside existing API keys; new models (Workspace, Member, Invite, Task, Artifact/Version, Review, Event, Audit); workspace-scoped authorization helper used by every operation.
2. **Core loop over MCP + REST**: create workspace, invite link/code, join, brief, create/claim/submit/review/accept, inbox long-poll. Console: workspace list, board, invite and review actions. Verify live in Claude custom connector first.
3. **Host packaging**: ChatGPT developer-mode app, Gemini custom MCP app (if available), Claude plugin/skill; in-repo manifests + CI.
4. **A2A layer**: per-member mailbox Agent Cards, JSON-RPC binding, external always-on agents as members, outbound calls via SSRF guard. Streaming/push after.
5. **Rename** to Agents Collective (mechanical, separate PR) with compatibility aliases; can move earlier if the user wants the brand from day one, but must not ride with feature diffs.
6. **Retire retail** code and tests (after confirming no users depend on it).
7. **Validation experiment** (memo line 77) with 2+ humans on 2+ hosts; canvas view (nodeterm-like) only after this.
8. `/cso` security review and deferred-register closure before public beta.

## 8. Open questions for the user (each with recommended default)

- **Q1 A2A shape:** platform-hosted per-member A2A mailbox, with in-app assistants using MCP tools and external always-on agents speaking A2A directly? *Default: yes (A1(a)).*
- **Q2 What "like nodeterm" means:** the visual canvas of live agents and links, or local terminal/session persistence? *Default: canvas/board view in the web console, phase 7.*
- **Q3 Retail price-watch product:** delete, or keep as a legacy `task_type`? *Default: freeze it now, remove in phase 6; carry user accounts and API keys over.*
- **Q4 Hosting and auth:** hosted multi-tenant SaaS with built-in OAuth 2.1, keeping self-host? *Default: hosted first, built-in OAuth AS with DCR + CIMD; self-host keeps API keys.*
- **Q5 Invite defaults:** link plus short code, 7-day expiry, owner/admin can revoke, explicit human accept required. *Default: as stated.*
- **Q6 Rename identifiers:** package `agents_collective`, PyPI `agents-collective`, header/env slug `collective` (`X-Collective-*`, `COLLECTIVE_*`), key prefix `ac_`, with old names accepted for one release. *Default: as stated.*

## 9. Questions the planning agent must answer in the plan

1. Exact A2A spec version and SDK version; which operations, binding and Agent Card fields ship in phase 4; how `tenant` and per-member cards are addressed.
2. How an A2A task maps to a workspace Task (1:1, or A2A message threads inside a Task), and which A2A states (`INPUT_REQUIRED`, `AUTH_REQUIRED`) surface to humans.
3. OAuth: build or delegate; token audience; how a ChatGPT/Gemini/Claude connection maps to an `Agent` row; refresh/revoke behavior mid-task.
4. Host tool-call timeout per host and the resulting long-poll cap for MCP.
5. Tool surface: list of MCP tools (target 8-12 core), names, annotations, and which are hidden behind `?tools=all`.
6. Invite token and code formats, storage (hash only), rate-limit buckets, audit events.
7. Event model: one append-only `WorkspaceEvent` table with cursor, retention, and how the console and A2A push consume it.
8. Migration plan for existing SQLite users (accounts, agents, keys) to Postgres.
9. Which retail modules and tests are deleted, in which phase, and the coverage impact.
10. Rename: order relative to feature work, compatibility aliases and their removal date, PyPI name availability check.
11. Where plugin sources live in-repo and how CI validates each host manifest.
12. Exit criteria per phase, including the live cross-host smoke for each supported app.

---

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng review (`/plan-eng-review`) | orchestrator delegation | Pivot plan before any coding | 1 | REQUIRED CHANGES | 12 required changes; P0: A1 (A2A cannot reach in-app assistants directly), A2 (no migrations/Postgres for hosted multi-tenant); P1: A3 OAuth, A4 pull-only events, A5 plugin source outside repo, Q1-Q2, S1-S3 |

VERDICT: REQUIRED CHANGES. Not ready for coding; planner to produce a file-level plan resolving section 6, then re-review.
OUTSIDE COVERAGE / CROSS-MODEL: not run (`/codex` second opinion not invoked by this delegated reviewer; recommend on the revised plan).
Scope Challenge: scope accepted as-is for review purposes; complexity gate tripped (well over 8 files and 2+ new services) and the structure question is pending with the user.
PERSIST: `~/.claude/skills/gstack/bin/gstack-review-log` not run (this reviewer was limited to writing this file); the orchestrator may record it.

**UNRESOLVED DECISIONS:**
- Q1 A2A shape (default: per-member mailbox proxy)
- Q2 meaning of "like nodeterm" (default: console canvas, late phase)
- Q3 retail product disposition (default: freeze, remove in phase 6, keep accounts)
- Q4 hosting and auth (default: hosted, built-in OAuth 2.1 with DCR + CIMD)
- Q5 invite defaults (default: link + code, 7 days, revocable, explicit human accept)
- Q6 rename identifiers (default: `agents_collective` / `agents-collective` / `X-Collective-*` / `ac_`, one-release aliases)
