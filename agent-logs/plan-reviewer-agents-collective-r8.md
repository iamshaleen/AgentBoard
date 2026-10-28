# Plan re-check: Agents Collective, Revision 8

Target: `docs/PLAN_agents_collective.md` Revision 8. Scope:
- the three R7 items;
- the extra P1 gap fixes (T01, T02, T05, T06, T08, T09, T10, T11, §4.3);
- executability of P1-T01..T12 by a Haiku coder.

Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted.
- `graphify-out/`: not touched; graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify: none run. Every check was a cited line range in a known file. CLAUDE.md allows skipping the graph for known-location checks.

### Live probes

- **SDK 2.3.0, in-memory `mcp.client.Client(MCPServer(name="x", subscriptions=False))` with one tool:**
  - capabilities: `prompts(list_changed=False)`, `resources(subscribe=False, list_changed=False)`, `tools(list_changed=False)`;
  - `list_resources`, `list_resource_templates` and `list_prompts` each return `[]`;
  - `subscribe_resource` raises `MCPError(-32601, 'Method not found')`.

  This matches invariant items 1-4 in §4.22 exactly. The "any code" wording for item 4 is right.
- **Leftover wording.** Grep for `tools only|method-not-found|method not found|advertise tools` finds hits only in the Revision 8 change table. None remain in normative text.
- **`U2_CHECK`.** Ran verbatim at HEAD: exit 0. `git status` shows only the plan, the memo, agent logs and the graphify stamp.
- **Source checks:**
  - `tests/conftest.py:47-48` holds `_REPO_ROOT` and `_DB_SUFFIXES`; the guard ends at 110. **T02 range correct.**
  - `src/agentboard/config.py:34` defines `type CsvList = Annotated[list[str], NoDecode]`; `:105` defaults `allowed_hosts` to `["*"]`. **T03 pattern correct.**
  - `src/agentboard/app.py` line ranges for T09 match the function boundaries (see item 2 for imports).
  - `src/agentboard/webhooks/ssrf_guard.py` and `src/agentboard/db.py` ranges: see item 1.
  - §4.3 `COLLECTIVE_CLAIM_TTL_DEFAULT_SECONDS` matches the T03 field `claim_ttl_default_seconds`.

## R7 items

| R7 | Section | Result |
|---|---|---|
| 1 Stateless invariant | §4.22 (7 points), §4.16, §4.21, P2.9, P11.4, O15 | **Fixed**; matches the live SDK probe. Capabilities are not overridden by hand. |
| 2 T03 defaults | P1-T03 table | **Fixed.** Every field has a type, a dev default and a prod rule. Dev `allowed_hosts=["*"]` accepts `127.0.0.1`, `localhost` and `testserver`; prod refuses `*` and empty lists (`test_prod_rejects_wildcard_host`). The settings factory deletes `COLLECTIVE_*` and passes `_env_file=None`; an autouse fixture clears the cache. |
| 3 T06 async Alembic | P1-T06 | **Fixed.** `upgrade_to_head_async` runs `command.upgrade` inside `conn.run_sync` and passes the connection through `cfg.attributes["connection"]`; `env.py` uses it when present. This is Alembic's documented connection-sharing recipe and works on SQLite (with the `BEGIN IMMEDIATE` listeners) and on Postgres/asyncpg. The sync wrapper is used only by the CLI and the probe; async and sync tests are split (`test_migrations.py` and `test_admin.py`). `check_revision` moves to `migrations/__init__.py`, which avoids an import cycle. |

## Extra gap fixes

Correct, except for the two ranges in required item 1:
- T01: baseline test count recorded.
- T02: copy range.
- T05: naming-convention dict and `build_engine_from_url`.
- T06: `db-check` exit codes 0/1/2; `0001` imports `UTCDateTime`.
- T08: golden values captured once by shell commands, as literals in the tests.
- T09: lifespan entered by the tests; deterministic `/readyz` 503; `main()` covered via a stubbed `Server.run`.
- T10: probe `cwd`, env and parsing.
- T11: `D=$(mktemp -d)`.

Binding decisions U1-U4 are intact, and AGENTS.md is untouched.

## Verdict: **REQUIRED CHANGES** (two copy-instruction fixes; T01-T04 may start now)

1. **P1-T08 and P1-T05 cite wrong source line ranges.**
   - **T08 SSRF guard.** `ssrf_guard.py:94-222` misses the constants that `_v4_reason`, `_v6_reason` and `parse_ip` need: `_IPv4`/`_IPv6`/`IPAddress` at lines 73-75, `_CGNAT_V4` at 77, `_NAT64_NETWORKS` at 78-81, `_GLOBAL_UNICAST_V6` at 82. It also pulls in `UnsafeWebhookUrl` and `WebhookHostUnresolvable` (94-118), which subclass `agentboard.errors` classes. Correct instruction: copy **73-82 and 120-221**, and do not copy 94-118.
   - **T05 db.** `db.py:63-139` misses `utcnow` (line 42) and `to_aware_utc` (line 51), and includes part of AgentBoard's settings-bound `build_engine` (131-139). Correct instruction: copy **42-130**.
2. **P1-T09 needs a substitution list for AgentBoard-only names inside the copied ranges.** Without it, the coder has to guess. The AST guard would catch a wrong import, but only after the work is done. Spell it out:

   | AgentBoard name or usage | App.py lines | In Collective |
   |---|---|---|
   | `ErrorEnvelope`, `ErrorBody` | 128, 418 | use `agents_collective.errors.error_envelope(...)` |
   | `DomainError` | | `CollectiveError` |
   | `InvalidRequest` | 534 | `ValidationFailed` |
   | `ai_model_error` call in `_validation_exception_handler` | 521 | delete it (and leave out the function, 453-473) |
   | `bind_route`/`reset_route` in `RequestIdMiddleware` | 262-266 | delete them |
   | `set_request_id` | | import from `agents_collective.logging` (T07) |
   | `get_settings`, `Settings` | | `agents_collective.config` |
   | `build_health`, `HealthResponse` | | none: `/healthz` returns `{"status": "ok"}` and `/readyz` returns `{"status": "ready"}` or 503 `{"status": "not_ready", "reason": ...}` |

   Keep `render_validation_errors` (433-451).

### Recommended (non-blocking)

- P5.1: the Dockerfile sets `COLLECTIVE_ENV=prod`, so a deploy that forgets the variable does not run with dev defaults (`*` hosts, empty pepper).
- T07: note that `JsonFormatter` in the copied range calls `_redact_value`/`_is_secret_field` (`logging.py:81-131`). Collective writes its own equivalents per §4.13a; do not copy AgentBoard's patterns.

## After the fixes

Approve after a grep confirms `73-82`, `120-221`, `42-130` and the T09 substitution table are in the plan. No new user decision is needed for P1.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-check Revision 8 | Approval gate for Haiku coding | 8 | issues_open | R7 items 1-3 fixed and verified live; 2 required copy-instruction fixes (T08/T05 ranges, T09 substitutions); 2 recommended |
| Outside Voice (`/codex`) | Optional | Scheduled per phase | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6, P8.8 | n/a | 0 | pending | n/a |

VERDICT: REQUIRED CHANGES. T01-T04 may proceed now; fix items 1-2 before T05, T08 and T09.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- Planner: items 1-2.
- User: O1, O3, O6, O7, O9, O10, O11, O12, O13, O14, O15, O16, O17 (none block P1).
