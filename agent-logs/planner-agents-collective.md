# Planner log: Agents Collective plan

- Role: PLANNING agent. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone (no parallel agents).
- Date: 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, branch `claude/project-pivot-plan-2afb77`, base `9f1069e`.
- Output: `docs/PLAN_agents_collective.md` (Revision 1, draft for plan review). No source, test, config, AGENTS.md or `graphify-out/` file was changed; graph freshness is unaffected.

## gstack
- Skill run: **`/plan-eng-review`** (preamble `gstack-skill-start` ran: `SKILL_START_PROTO: 1`, `SESSION_KIND: interactive`, `REPO_MODE: solo`). Used as the planning framework: Scope Challenge (what exists, minimum change, complexity), Architecture, Code Quality (shared-code rubric), Tests, Performance, plus its output checklist (NOT in scope, what exists, diagrams, failure modes, parallelization).
- Not done, and why: interactive decision gates could not reach the user from a delegated agent, so decisions are recorded in the plan as assumptions (§11) and open questions with defaults (§12). The preamble's one-time `routing-injection` instruction (edit CLAUDE.md) was not followed (repo rule: sub-agents do not change CLAUDE.md). No `gstack-review-log` entry: this is a plan, not a review; the separate reviewer records the review.

## graphify (read-only)
- `graphify query "mcp_server server auth rate_limit" --budget 2500`: did not help much; truncated at 82 of 463 nodes and dominated by test nodes.
- `graphify explain "api_keys.py"`: helped. It listed the module's pure functions and its callers (`security/auth.py:79`, `account_service.py:40`), which supported the import-allow-list decision.
- `graphify query "wiring create_app lifespan" --budget 1200` (filtered to `src=src/...`): helped a little, confirming the composition-root files (`wiring.py`, `app.py`, `config.py`, `db.py`).
- Graph build date 2026-10-26 (`graphify-out/GRAPH_REPORT.md`). Fell back to Read/Grep on `src/agentboard/` (source of truth) for import coupling (`get_settings` use per module), `db.py`, `config.py` env handling, `ssrf_guard.py`, `signer.py`, `sender.py`, `mcp_server/server.py`, `tests/conftest.py`, `.github/workflows/ci.yml`, `pyproject.toml`.

## Other evidence
- Installed MCP SDK 2.3.0 (main repo `.venv`): `mcp.server.auth` provides AS routes (DCR, PKCE S256, revocation), protected-resource routes, `TokenVerifier`, `get_access_token`; `OAuthMetadata.client_id_metadata_document_supported` exists but the server side has no CIMD fetch; `mcp.server.apps` (MCP Apps) and `elicit_url` exist.
- Web (read-only): a2a-protocol.org/latest/specification (A2A 1.0.0, method names, TaskState values, `A2A-Version` header, `tenant`); PyPI a2a-sdk (1.1.1, 1.0 support); OpenAI community forum on developer-mode OAuth/CIMD (no official tool timeout found; recorded as unverified).

## Revision 2 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-agents-collective-r1.md` (REQUIRED CHANGES, 17 items) plus the coordinator's working defaults for O6-O9.
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist from the Revision 1 run was reused; the preamble was not re-run in this continuation. Files changed: `docs/PLAN_agents_collective.md` (rewritten as Revision 2, with a "Revision 2 changes" table mapping each review item to the section that fixes it) and this log. No code, config, AGENTS.md, AgentBoard docs (including `docs/INDEX.md`) or `graphify-out/` edits.
- graphify (read-only): `graphify explain "security/__init__.py"` helped. It confirmed that the package re-exports `auth.py` and `rate_limit.py` (L20, L38), so importing `agentboard.security.api_keys` loads the auth graph. That supports the switch to a zero-import, copy-only boundary.
- Verified against source and the SDK before changing the plan:
  - `mcp/server/mcpserver/server.py:1195-1240`: the auth middleware sits only in the app that `streamable_http_app()` returns.
  - `mcp/shared/auth.py:187-198`: `validate_redirect_uri` is an exact match.
  - Git pathspecs match whole path components. Probe: `git ls-files -- src/agent` returns 0 files, `-- src/agentboard` returns 156; `':(glob)tests/*.py'` matches 90 files and plain `'tests/*.py'` matches 97.
- Main changes:
  - Zero imports from AgentBoard: copy only, plus a subprocess loaded-modules test.
  - Collective's own log redaction.
  - A `U2_CHECK` command that can pass, with new trees in `tests_collective/` and `examples_collective/`.
  - No edit to `docs/INDEX.md`.
  - An explicit `/mcp` auth chain.
  - Extended-card tenants per the A2A spec.
  - Event appends serialised with an advisory lock, and a SQLite-compatible autoincrement key.
  - Loopback redirects, a refresh grace window, one agent per (user, host), no email auto-linking.
  - Message and version idempotency, invite-token hygiene, CIMD fetch limits.
  - Phase order: staging, `/cso`, validation, then A2A.
  - P3 split into P3a and P3b, and O6-O9 added.

## Key decisions in the plan (Revision 1; superseded where Revision 2 differs)
- Separate process, database and env prefix (`COLLECTIVE_`); AgentBoard `Settings` must never be read (with `ENV=prod`, AgentBoard's validator would refuse to start a Collective deployment). Import allow-list of pure helpers, enforced by AST and runtime tests; DB column types and edge code are copied, not imported (Alembic would bind migrations to AgentBoard's module paths).
- A2A inbox is the data model for all cross-user messages; MCP and A2A JSON-RPC are adapters over one `inbox_service`.
- Invite acceptance only by the human on `/join` (URL elicitation where supported).
- Phase order: P0 decisions, P1 foundations, P2 identity/OAuth, P3 core loop, P4 console, P5 hosting + host packaging + live smoke, P6 A2A, P7 `/cso` gate, P8 validation experiment, P9 canvas.

## Revision 3 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-agents-collective-r2.md` (REQUIRED CHANGES, 5 items, plus 3 recommended).
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation.
- Files changed: `docs/PLAN_agents_collective.md` (Revision 3: targeted edits plus a "Revision 3 changes" table) and this log. No code, config, AGENTS.md, AgentBoard docs or `graphify-out/` edits.
- graphify (read-only): `graphify query "bearer_auth BearerAuthBackend RequireAuthMiddleware" --budget 800` did not help. The graph indexes this repo, not the installed MCP SDK, so the hits were AgentBoard test helpers. I fell back to reading the SDK file directly: `mcp/server/auth/middleware/bearer_auth.py:60-90` confirms the token-resource check that rejected `ac_` keys.
- Decisions:
  1. Refresh grace: store the successor pair Fernet-encrypted for 30 s. This was chosen over handing out a fresh pair, which would fork the token family and defeat reuse detection. The replay, reuse and unreadable-key rules are stated.
  2. `ac_` keys verify as `AccessToken(resource={base}/mcp, scopes=["collective"])`. `aco_` tokens are accepted on `/mcp` only. `/v1` and `/a2a/v1` take `ac_` keys only. The public Agent Card drops `oauth2`.
  3. The extended card lists the caller's own inbox tenants as well as co-members' tenants, with semantics defined per tenant. A declared extension field, `collective/state`, carries recipient replies. Display names live in `skills`.
  4. `invite_accept` elicits exactly `{base}/join`.
  5. `examples_collective` joins mypy only in P8.7. `tests_collective/__init__.py` is added. The boundary probe is self-contained, and its scope per phase is stated.
  - Recommended items adopted: no foreign keys on `ac_events`; P8.4 checks a2a-sdk tenant targeting; the untracked half of `U2_CHECK` covers `docs`.

## Revision 4 (2026-10-28)

- Trigger: new user input relayed by the coordinator. Inputs:
  - the architecture note `Multi-Agent_Shared_Workspace_Architecture.md` (uploads);
  - the reference bridge sketch `A2A-to-MCP_Workspace_Bridge_Plugin.ts`;
  - the user's three-phase roadmap: Python + Redis + uvx bridge, then a Rust bridge, then a PyO3/sidecar hub.
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation. No web research this round; A2A facts come from the R1/R2 evidence.
- graphify (read-only): `graphify query "watch_service wait_for_change cursor since" --budget 600` was a little useful. It confirmed that the long-poll pattern the bridge's `inbox_wait` mirrors lives in `src/agentboard/services/watch_service.py`. I read both uploaded files in full; they are outside the repo, so the graph has nothing on them.
- Files changed: `docs/PLAN_agents_collective.md` (Revision 4) and this log. No code, config, AGENTS.md, AgentBoard docs or `graphify-out/` edits. No branch or push.
- Decisions:
  - Two edges, one 12-tool contract. The hosted connector comes first; the uvx Python bridge is built before staging and validation.
  - Redis is deferred (O10).
  - The architecture note's concepts are mapped onto the plan (§4.18). The task DAG, leases, `base_version_no`, the turn cap and the hot-state cap are adopted. Topics, breakout crews, semantic search and the mediator are deferred or dropped (O12).
  - The sketch's custom RPC methods are replaced with REST plus real A2A operations. A `/v1/stream` SSE with `Last-Event-ID` is added, and the bridge keeps a non-destructive buffer.
  - Scrubber and wrapper: one rule file shared by the bridge and the hub gatekeeper, with honest limits.
  - Rust is trigger-gated (P12, P13), with `contract/` and a conformance suite.
  - Phase labels stay stable; a new execution-order table is authoritative.
- Departures from Revision 3:
  1. A2A core moves before validation.
  2. The `/cso` scope widens.
  3. Hosted results are also wrapped.
  4. Data model and tool parameter additions.
  5. New endpoints: `/v1/stream`, `/v1/meta`, and refusal of credentials in query strings.
  6. The hub refuses high-confidence secrets.
  7. Roadmap differences: no Redis, "FastMCP" read as the official SDK, no mediator.

## Revision 5 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-agents-collective-r4.md` (REQUIRED CHANGES, 6 items, plus 4 recommended).
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation.
- graphify (read-only): `graphify query "agentboard mcp_server server structuredContent _ok_result" --budget 500` did not help: it returned unrelated model nodes. The file was already known, so I read `src/agentboard/mcp_server/server.py:30-40` directly, which confirms the reviewer's claim (results carry `structuredContent` plus a JSON text block).
- Files changed: `docs/PLAN_agents_collective.md` (Revision 5 plus a "Revision 5 changes" table) and this log only.
- Fixes:
  1. A minimal `/keys/new` key page is added in P3b.2, before the bridge. `bridge login` opens it; `admin create-api-key` is the fallback.
  2. Bridge-only resource `collective://inbox`. The bridge declares `resources.subscribe` and sends updates only after a subscribe. Specified in `contract/bridge-resources.v1.md`, with conformance cases.
  3. `structuredContent` stays unwrapped; only the text block is wrapped. Escaping changes to JSON-level `\u003c`, and the limit is stated. (The `<` originally written here was the same tool artifact fixed in Revision 6.)
  4. Failed dependencies emit `task.dependency_failed`. `task_set_deps` and `PUT .../deps` let the creator, an admin or the owner edit dependencies.
  5. pip-audit runs on the bridge lock. Git installs must be pinned to a tag or SHA, enforced by a test.
  6. P0.1 now refers to O1-O14.
  - Recommended items adopted: JWTs `warn` at the hub and `block` at the edge; `aci_` invite links blocked by design; hub on Linux only for conformance; Windows ACL tests; bridge env prefix `COLLECTIVE_BRIDGE_`.

## Revision 6 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-agents-collective-r5.md` (1 required change): the JSON escape for `<` had been converted by the Write/Edit tool into a literal `<`, so the plan said "`<` is written as `<`".
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`** (checklist reused; preamble not re-run).
- graphify: none. This is a text fix at known lines, found with grep.
- Fix: the four places now carry `\u003c` written byte-exactly via a script that builds the backslash with `chr(92)`, plus the spelled-out form (backslash, lowercase u, zero, zero, three, lowercase c). A Revision 6 changes note was added, and this log's Revision 5 line was corrected the same way. No other plan changes. No greater-than or ampersand escapes exist in the plan.
- Check: `grep -c 'u003c' docs/PLAN_agents_collective.md` gives 5 (four fixed lines plus the Revision 6 note); I re-read the lines and each shows the backslash.

## Revision 7 (2026-10-28)

- Trigger: user instruction relayed by the coordinator. Coding starts with Haiku 5.5 coders. The user requires MCP v2.3 in stateless mode and the latest A2A protocol version. (A first attempt stopped on a rate limit before writing anything; I checked that neither the plan nor this log had any Revision 7 text before continuing.)
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation.
- graphify: none run this round. Every check targeted a known file: `uv.lock`, `docs/PLAN_T230_mcp_sdk_v2.md`, `src/agentboard/mcp_server/server.py` (read-only), and the installed SDK under the main repo `.venv` (`mcp/server/streamable_http_manager.py`, `mcp/server/mcpserver/server.py:1288-1301`, `mcp_types/methods.py`). Grep and Read were enough. AGENTS.md was not read, written or deleted.
- Web (read-only):
  - a2a-protocol.org/latest/specification: 1.0.0 labelled latest; header Major.Minor.
  - github.com/a2aproject/A2A/releases: **v1.0.1, 28 May 2026, Latest**. Release notes: #1753 `application/a2a+json`, #1627, and #1801. #1801 (TaskState examples) is a documentation correction only, per the PR page.
  - PyPI a2a-sdk: **1.3.0, 27 Oct 2026**, spec 1.0 plus 0.3 compatibility, Python ≥3.10.
- Files changed: `docs/PLAN_agents_collective.md` (Revision 7) and this log.
- Changes:
  - New §4.22 states stateless MCP for the hub and the bridge, with a capability matrix.
  - The Rev 5 bridge resource subscription and the `invite_accept` URL elicitation are withdrawn.
  - A2A target is 1.0.1, header `1.0`, `a2a-sdk==1.3.0`.
  - P1 is broken into P1-T01 to P1-T12 for Haiku, starting with P1-T01.
  - New open questions O15-O17.
  - Departures from Rev 6 are listed in the Revision 7 table.

## Revision 8 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-agents-collective-r7.md` (REQUIRED CHANGES, 3 items, plus 3 recommended).
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation.
- graphify: none run. Every check was at a known file and line (`tests/conftest.py` fixture span, `src/agentboard/app.py` function line ranges, `src/agentboard/config.py:105` `allowed_hosts`), so grep was enough. AGENTS.md was not read, written or deleted.
- Files changed: `docs/PLAN_agents_collective.md` (Revision 8 plus a "Revision 8 changes" table) and this log.
- Fixes:
  1. A stateless invariant replaces "tools only / method-not-found" in §4.16, §4.21, §4.22, P2.9, P11.4, O15 and the Rev 7 table.
  2. P1-T03 has a full settings table; dev `allowed_hosts` is `["*"]`, which prod refuses.
  3. P1-T06 uses Alembic's async `run_sync` pattern via `cfg.attributes["connection"]`. A sync wrapper exists for the CLI and the probe only.
- Re-read of P1-T01 to P1-T12, with ambiguities fixed:
  - T01: baseline pass count.
  - T02: copy range 47-111.
  - T05: naming convention.
  - T06: function homes, exit codes, sync admin tests, `UTCDateTime` import.
  - T08: golden-vector commands.
  - T09: copy ranges, `app.state`, lifespan in tests, deterministic `/readyz` test, `main()` coverage.
  - T10: probe `cwd` and environment.
  - T11: no `$TMPDIR`.
  - §4.3: env var name.
- The escape check `grep -c 'u003c'` is still 5.

## Revision 9 (2026-10-28)

- Trigger: `agent-logs/plan-reviewer-agents-collective-r8.md` (REQUIRED CHANGES, 2 items, plus 2 recommended).
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation.
- graphify: none run. Every check was a line range in a known file. I verified each range with a small script that prints the first and last non-blank line, and with `grep -n` for definitions and AgentBoard-only names. `git diff --stat 9f1069e -- src/agentboard tests/conftest.py` is empty, so the line numbers hold. AGENTS.md was not read, written or deleted.
- Note: the coordinator's message said `src/agentboard/ssrf_guard.py`; the real path is `src/agentboard/webhooks/ssrf_guard.py`, and the plan uses that.
- Files changed: `docs/PLAN_agents_collective.md` (Revision 9 plus a table) and this log.
- Fixes:
  - New P1 copy ledger: 25 rows, each with its first and last non-blank line, covering every copy range in T02-T09.
  - Corrected ranges:
    - `db.py`: 42-130.
    - `webhooks/ssrf_guard.py`: 73-82 and 120-221.
    - `config.py`: line 36 (CsvList) plus the validator at 371-377.
    - `logging.py`: 37-39, 89-106, 142-170.
    - `api_keys.py`: 40-64 and 90-132.
    - `buckets.py`: 86-334, 351-413, 512-602, with Collective bucket-name tuples.
    - `app.py`: constants 78-117 added.
  - The §2 reuse map is updated to the same ranges.
  - T09 gets a substitution table for 12 AgentBoard-only names, plus a final `grep agentboard` check.
  - Recommended items adopted: the Dockerfile sets `COLLECTIVE_ENV=prod`; T07 writes its own redaction helpers.
- The escape check `grep -c 'u003c'` is still 5.

## Revision 10 (2026-10-28)

- Trigger: P1 coded by Haiku and reviewed by Opus.
  - `agent-logs/reviewer-agents-collective-p1-code.md`: REQUIRED CHANGES, 5 items, no CRITICAL.
  - `agent-logs/coder-agents-collective-p1.md`: deviation table.
  - The coordinator asked for a P1 fixes list for a Sonnet 5.5 coder.
- Model: **Opus 5.5 (`claude-opus-5-5`)**, alone. gstack skill: **`/plan-eng-review`**. Its checklist was reused; the preamble was not re-run in this continuation.
- graphify: none run. Every finding cites a file and line in the new `src/agents_collective/`, which the graph (built 2026-10-26) does not contain, so I verified with grep and sed directly. AGENTS.md was not read, written or deleted. No code edited.
- Verified against the files (all confirmed):
  - `logging.py:137` `_MANAGED_LOGGERS` lacks `uvicorn.error`, and `main.py:31` sets `log_config=None`.
  - `config.py:44` and `:51` have no `repr=False`.
  - `app.py:500` keeps the docs routes.
  - `0001_baseline.py:36` has an unnamed primary key.
  - `logging.py:40` `_SECRET_KEY`.
  - `errors.py:38` uses `unauthorized`, while `app.py:63` uses `unauthenticated`.
  - `CollectiveError` has no `headers`, though `_error_response` already accepts them (`app.py:363`).
  - `ARCHITECTURE.md:261-262` wording; `tokens.py:82` docstring.
  - `test_guard.py:85`, `test_tokens.py:31` and `test_main.py` (logging state) are as described.
- Output:
  - P1-F01 to P1-F12, each with file, line, change, test names and the shared acceptance command.
  - Decisions: D-F1 (add `headers` now), D-F2 (one 401 code, `unauthorized`), D-F3 (fix the living docs and plan §4.5).
  - The Postgres run becomes an open P1 exit criterion (O18, needs the user's permission for Docker or a push).
  - P2.1 gains the real rebinding test.
  - A "Revision 10 changes" table is added.
