# Plan re-check: Agents Collective, Revision 9

Target: `docs/PLAN_agents_collective.md` Revision 9. Scope:
- the P1 copy ledger (rows G1, C1-C2, D1, L1-L3, K1-K2, B1-B3, S1-S2, M1, A1-A9);
- the 12-name substitution table in P1-T09;
- P1-T01..T12 executability.

Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted.
- `graphify-out/`: not touched; graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify: none run. The check was exact line ranges in known files, so a script read the source directly.

## Evidence (scripted, against the real files)

1. **First and last non-blank lines.** For every ledger row, a script printed the first and last non-blank line of the range, plus the line just before and just after it.
   - All 24 rows match the plan's printed lines, including the noted inner line numbers: G1 (110), D1 (128), L2 (105), B1 (333), B2 (412), S2 (219), A2 (136), A3 (160), A4 (213), A5 (234), A6 (267), A7 (302), A8 (402), A9 (566).
   - The neighbouring lines show clean boundaries. D1 stops before AgentBoard's settings-bound `build_engine` (131). S2 stops before `_ParsedUrl` (222). A9 stops before `configure_edge` (569). The excluded `ssrf_guard.py` 94-118 (the error subclasses) and `app.py` 305-328 (MCP guard) are outside every row.
2. **Self-containment and completeness.** I parsed each source module (AST) and listed every name used inside the copied ranges that is defined outside them or imported.
   - `db.py`, `buckets.py`, `ssrf_guard.py`, `schema_slim.py` and `tests/conftest.py`: no outside dependencies and no `agentboard` imports. Only stdlib, `sqlalchemy`, `fastapi`, `pytest`.
   - `logging.py` L3: needs `REDACTED`, `_is_secret_field`, `_redact_value` and `redact`, all outside the range. P1-T07 (Revision 9) has Collective write its own versions of exactly these four (§4.13a). Covered.
   - `api_keys.py` K2: `extract_key_prefix` defaults `scheme=KEY_SCHEME` (line 26, outside the range). P1-T08 defines `extract_prefix(candidate, *, scheme)` with scheme required and its own `SCHEMES`. Covered.
   - `app.py` A1-A9 (minus 80 and 453-473) uses these AgentBoard names: `DomainError`, `ErrorBody`, `ErrorEnvelope`, `InvalidRequest`, `bind_route`, `reset_route`, `set_request_id`, `ai_model_error`, `logger`. All are in the T09 substitution table, which also covers `AiModelRequired`/`InvalidAiModel`, `get_settings`/`Settings`, `build_health`/`HealthResponse`, `get_session`/`AsyncSession`/`Depends`, `configure_logging` and `_MCP_PATH` (line 80). The table names a replacement and its defining task for each.
   - T09's final `grep -n agentboard src/agents_collective/app.py` check, plus the T02 AST guard and the T10 subprocess probe, would catch any slip.
3. **`U2_CHECK`.** Ran verbatim at HEAD: exit 0.
4. **Executability.** P1-T01..T12 each name exact files, functions, tests and acceptance commands. The earlier gaps are closed:
   - T03 has the defaults table;
   - T06 has the async Alembic pattern and exit codes;
   - T08 has the golden-vector commands;
   - T09 has the copy ranges, substitutions, lifespan tests and the `main()` stub;
   - T10 sets the probe environment;
   - T11 uses `mktemp -d`.

   No task depends on O1-O17.
5. **Binding decisions:**
   - U1: hosted A2A inbox per member, with MCP and A2A adapters.
   - U2: AgentBoard frozen; check passes.
   - U3: OAuth 2.1 for chat apps, API keys for self-host, REST, A2A and the bridge.
   - U4: new package `src/agents_collective`, no rename, zero `agentboard` imports.
   - AGENTS.md is untouched.

## Verdict: **APPROVE**

**Plan approved for coding: start P1-T01.**

Notes for the P1 `/review` (non-blocking):
- Watch that T07's own `JsonFormatter` uses Collective's redaction helpers.
- Watch that T08's `extract_prefix` keeps `scheme` keyword-only with no default.

User decisions O1, O3, O6, O7, O9-O17 remain open; none blocks P1.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-check Revision 9 | Approval gate for Haiku coding | 9 | clean | 24 ledger rows verified by script (lines, boundaries, dependencies); substitution table complete; U2 passes; 0 required |
| Outside Voice (`/codex`) | Optional | Scheduled per phase | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6, P8.8 | n/a | 0 | pending | n/a |

VERDICT: APPROVE. Plan approved for coding: start P1-T01.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- User: O1, O3, O6, O7, O9, O10, O11, O12, O13, O14, O15, O16, O17 (none block P1).
