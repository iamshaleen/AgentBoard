# Plan review: Agents Collective, Revision 10 (P1 fixes P1-F01..F12)

Target: `docs/PLAN_agents_collective.md` Revision 10, section "P1 fixes for a Sonnet 5.5 coder", items F01-F12, decisions D-F1 to D-F3, and the open Postgres exit criterion (O18). Inputs:
- code review `agent-logs/reviewer-agents-collective-p1-code.md`;
- source under `src/agents_collective/` and `tests_collective/`.

Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only.
- AGENTS.md: not read, written or deleted.
- `graphify-out/`: not touched.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify: none run. The code reviewer recorded that the graph predates `agents_collective` (no nodes), and every check here was a cited line in a known file.

## Verification against source

| Finding | Source checked | Fix in plan | Verdict |
|---|---|---|---|
| R1 `uvicorn.error` unredacted | `logging.py:137` `_MANAGED_LOGGERS = ("agents_collective", "uvicorn.access")`; `main.py:47` calls `configure_logging` | F01: add `uvicorn.error` and a root handler (JSON + request id + redaction), keeping `propagate=False` on managed loggers. Tests: uvicorn.error traceback, third-party logger, `exc_info` (`:131`), `stack_info` (`:133`). | Correct. Root replacement mirrors AgentBoard. No double print, because managed loggers do not propagate. |
| R2 secret field names | `logging.py:40` `_SECRET_KEY` | F02: adds `authorization`, `cookie`, `api_?key`; `author` stays visible. | Correct. Covers `set-cookie` and `apikey`. |
| R3 settings repr | `config.py` `database_url`, `secret_enc_key` | F03: `Field(..., repr=False)`, type and validator kept; `repr` and `str` tested. | Correct. |
| R4 prod docs | `app.py:500` | F04: `docs_url`, `redoc_url` and `openapi_url` are `None` in prod. Test builds valid prod settings without entering the lifespan, so no DB is touched (the asyncpg engine is lazy). | Correct. |
| R5 PK name | `0001_baseline.py:36` `sa.PrimaryKeyConstraint("id")` | F11: `name=op.f("pk_ac_audit")`; schema-name tests on SQLite (`sqlite_master` SQL, `PRAGMA index_list`) and Postgres (`get_pk_constraint`), walking `Base.metadata`. | Correct. Editing 0001 is safe because no shared DB exists. |
| D-F2 one 401 code | `app.py:63` (`unauthenticated`), `:87` exclusion; grep finds `unauthenticated` only at `app.py:63` (tests and `docs/collective` have none; plan prose at §6 P2.9/P8 uses the word in English, not as a code) | F06: change to `unauthorized`, extend the exclusion set, grep check. | Complete. All callers covered; the disjointness test still holds. |
| D-F1 headers | `errors.py:19-30` (no headers); `app.py:357-370` `_error_response(headers=...)` exists; `:393-394` drops them | F05: `headers` on the base class, `RateLimited(retry_after_seconds=)` with `ceil`, passed through in `_domain_error_response`. Tests: 429 + `Retry-After: 3`. | Correct. Matches AgentBoard's `DomainError.headers`. |
| Weak tests | `test_guard.py:85`, `test_tokens.py:31`; `GeneratedToken.key_hash` and `key_prefix` exist | F07: rename, plus real uniqueness over 1,000 tokens; the rebinding test is moved to P2.1 by name. | Correct. |
| Logging state | `main()` → `configure_logging` sets `propagate=False` | F08: autouse `_restore_logging` snapshots and restores root and managed loggers. I checked pytest's `_runtest_for`: its capture handlers are the same objects in every phase, so restoring the snapshot neither leaks nor duplicates them. | Sound. |
| Negative control | `_boundary_probe.py:40` final `print(` | F09: copy the probe, insert `import agentboard.logging` before the final print, assert it is reported. | Sound. `agentboard` is importable in the `-I` child (editable install). |
| Docs | `ARCHITECTURE.md:259` (`ENV=prod`), `:261` (`db.check_revision`); `tokens.py:82` `ab_<prefix>_<secret>` | F10: textual replacements, file-top "Copied from" headers. Plan §4.5 is already corrected (line 458). | Correct (cited line 261-262 vs actual 259/261 is harmless, since the replacements are textual). |
| Postgres | `pg_engine` fixture (`conftest.py:138-147`) | F12: lifespan, `/healthz` and `/readyz`, plus `db-upgrade`/`db-check` on Postgres. The live run needs Docker or a push the user authorises (O18). | Sound. |

Other checks:
- **Order.** Logging and settings first, errors and headers next, then tests, docs and migrations. F01 brings the F08 fixture forward, which the plan states explicitly. No rework between items.
- **Commands.** Each item names exact tests, and the common acceptance (ruff, format, mypy, the 90% gate, `U2_CHECK`) runs after every item.
- **`U2_CHECK`.** Ran live: exit 0.
- **Binding decisions.** U1-U4 unchanged; no AgentBoard file touched; AGENTS.md untouched.

## Verdict: **APPROVE**

**Plan approved for coding: start P1-F01.**

Non-blocking notes for the Sonnet coder and the narrow re-check:
1. **F01:** reach the handler that `configure_logging` creates via `logging.getLogger("uvicorn.error").handlers[0].setStream(io.StringIO())`, or add an optional `stream` parameter to `configure_logging`. Either is fine; say which in the log.
2. **F09:** the final `print(` sits inside a function at `_boundary_probe.py:40`, so the inserted import must use the same indentation.
3. **F10:** `tokens.py:33-34` (`GeneratedToken` docstring) also says "persisted on `User`"; fix it with line 82.
4. **F12:** `pg_engine` does not isolate state between runs. Tests stay idempotent (upgrade to head), but a run on a database created before F11 would keep `ac_audit_pkey`. Use a fresh database or schema for the O18 run.

**User decision:** O18 (permission for local Docker Postgres or a CI push) to close P1. Other open items (O1, O3, O6, O7, O9-O17) do not block the fixes.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: review Revision 10 P1 fixes | Approval before Sonnet fixes | 10 | clean | 5 required findings each mapped to a correct fix; D-F1/D-F2/D-F3 sound and complete; 4 non-blocking notes |
| Outside Voice (`/codex`) | Optional | n/a | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6 | n/a | 0 | pending | n/a |

VERDICT: APPROVE. Plan approved for coding: start P1-F01.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- User: O18 (Postgres verification route) to close P1; O1, O3, O6, O7, O9-O17 open, not blocking.
