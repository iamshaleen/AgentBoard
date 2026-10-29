# Coder log: Agents Collective P1 fixes (P1-F01..P1-F12)

- Role: CODER. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone (one task at a time, no parallel agents).
- Plan: `docs/PLAN_agents_collective.md` Revision 10, "P1 fixes"; approved by the Opus reviewer (`agent-logs/plan-reviewer-agents-collective-r10.md`).
- gstack: no skill fits implementation fixes; `/careful` not needed (no destructive commands run).
- graphify: no queries run. The code reviewer recorded that the graph has no `agents_collective` nodes; every change was to a known file and line. **Graph stale: yes.**
- Not touched: `AGENTS.md`, `graphify-out/`, `src/agentboard/`, `tests/`, AgentBoard docs. No Docker, no branch, no commit, no push.
- Log file name follows the caller's instruction (`coder-agents-collective-p1-fixes.md`); the plan text says `coder-collective-p1-fixes.md`.
- Common acceptance after every task (script in the scratchpad): `ruff check`, `ruff format --check`, `mypy src/agents_collective tests_collective`, `pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`, `U2_CHECK`. All passed after every task (final counts below).

## P1-F01 Redact unhandled-error tracebacks
- Files: `src/agents_collective/logging.py` (`_MANAGED_LOGGERS` gains `uvicorn.error`; `configure_logging` also installs the same handler on the root logger, replacing existing root handlers, and sets the root level; managed loggers keep `propagate=False`), `tests_collective/conftest.py` (autouse `_restore_logging`, snapshots handlers, level and propagate of root and managed loggers), `tests_collective/test_logging.py` (`test_uvicorn_error_traceback_is_redacted`, `test_root_logger_records_are_redacted`, `test_exc_info_is_redacted`, `test_stack_info_is_redacted`).
- Reviewer note 1: handler reached with `logging.getLogger("uvicorn.error").handlers[0].setStream(io.StringIO())` (no new `configure_logging` parameter).
- Result: 191 passed, 2 skipped, cov 95.38%; U2_CHECK 0.

## P1-F02 Secret field names
- Files: `logging.py` (`_SECRET_KEY` adds `authorization|cookie|api_?key`), `test_logging.py` (`test_redacts_authorization_field`, `test_redacts_cookie_field` (also `set-cookie`), `test_redacts_api_key_field` (also `apikey`), `test_keeps_unrelated_field_names`).
- Result: 195 passed, 2 skipped; U2_CHECK 0.

## P1-F03 Settings repr
- Files: `config.py` (`database_url` and `secret_enc_key` use `Field(..., repr=False)`; types and validators unchanged), `test_config.py::test_repr_hides_secrets` (repr and str).
- Result: 196 passed, 2 skipped; U2_CHECK 0.

## P1-F04 No API docs in prod
- Files: `app.py::create_app` (`prod = resolved.env == "prod"`; `docs_url`, `redoc_url`, `openapi_url` are `None` in prod; `hsts = prod`), `test_app_edge.py` (`test_openapi_and_docs_404_in_prod` with the plan's valid prod settings and no lifespan, `test_openapi_served_in_dev`).
- Result: 198 passed, 2 skipped; U2_CHECK 0.

## P1-F05 Error headers
- Files: `errors.py` (`import math`; `CollectiveError.__init__(..., headers=None)` storing `self.headers`; `RateLimited(..., *, retry_after_seconds=None)` sets `Retry-After: ceil(...)`), `app.py::_domain_error_response` passes `exc.headers`, `test_errors.py::test_rate_limited_carries_retry_after`, `test_app_edge.py::test_domain_error_headers_are_sent` (429, `Retry-After: 3` for 2.1).
- Result: 200 passed, 2 skipped; U2_CHECK 0.

## P1-F06 One 401 code
- Files: `app.py` (`401: "unauthorized"`; exclusion set `{"not_found", "rate_limited", "unauthorized"}` with the comment naming all three), `test_app_edge.py::test_bare_401_uses_the_registry_code`.
- `grep -rn unauthenticated src/agents_collective` prints nothing. Existing disjointness test still passes.
- Result: 201 passed, 2 skipped; U2_CHECK 0.

## P1-F07 Honest and isolated tests
- Files: `test_guard.py` (renamed to `test_mixed_answer_set_contains_a_blocked_record`, docstring points to `test_rebinding_answer_rejects_whole_target` in P2.1; the plan's P2.1 already lists that name), `test_tokens.py` (tautology replaced by `key_hash` inequality plus 1,000 distinct `key_prefix` values).
- Result: 201 passed, 2 skipped; U2_CHECK 0.

## P1-F08 Logging state isolation
- Fixture `_restore_logging` already added in F01 (one copy kept). Files: `test_logging.py` (`test_configure_logging_state_is_restored_between_tests_a` and `_b`: `_b` asserts `agents_collective` propagate is True and no `JsonFormatter` handler on root, `agents_collective` or `uvicorn.error`).
- Result: 203 passed, 2 skipped; U2_CHECK 0.

## P1-F09 Boundary probe negative control
- Files: `test_boundary_subprocess.py` (shared `_run_probe(script, tmp_path)` helper; `test_probe_reports_a_deliberate_leak`). The probe itself is unchanged.
- **Deviation (needs the planner's attention):** the plan says insert the import "immediately before the final `print(`". In `_boundary_probe.py` the module list is computed on the line before it (`loaded = sorted(...)`, line 39), so an import placed just before `print(` (line 40) is not reported (the test failed with `[]`). The test inserts the import (same indentation, reviewer note 2) immediately before the `loaded = ...` line instead, and the assertion is as planned (`"agentboard.logging"` in the printed list). Intent and acceptance unchanged; only the anchor line differs.
- Result: 204 passed, 2 skipped; U2_CHECK 0.

## P1-F10 Docs and headers
- Files: `docs/collective/ARCHITECTURE.md` (`ENV=prod` -> `COLLECTIVE_ENV=prod`; `db.check_revision` -> `agents_collective.migrations.check_revision`; plan section 4.5 was already corrected), `security/tokens.py` (`ab_<prefix>_<secret>` -> `<scheme>_<prefix>_<secret>`; "User" dropped at the `GeneratedToken` docstring (reviewer note 3) and at `extract_prefix` ("stored as `key_prefix`")), `app.py` and `logging.py` file-top "Copied from" lines.
- Minor: the `logging.py` header is wrapped over two comment lines (the one-line form is 105 characters, over the 100 limit).
- `grep -n "ab_<prefix>" src/agents_collective/security/tokens.py` prints nothing.
- Result: 204 passed, 2 skipped; U2_CHECK 0.

## P1-F11 Migration constraint names
- Files: `migrations/versions/0001_baseline.py` (`sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_audit"))`), `test_migrations.py` (`test_constraint_names_match_model_sqlite`; `test_constraint_names_match_model_postgres`, marker `postgres`). Both walk `Base.metadata`.
- **Finding:** with the name removed, the SQLite test still passes. `migrations/env.py` passes `target_metadata=Base.metadata`, and Alembic applies the target metadata's naming convention in `op.create_table`, so the unnamed key already became `pk_ac_audit` on SQLite. Review finding 4's premise ("Postgres gets `ac_audit_pkey`") is therefore probably wrong; the explicit name is harmless and the tests are valid regression guards, but they could not be shown to fail without the fix. Not verified on Postgres (BLOCKED, see below).
- Result: 205 passed, 3 skipped; U2_CHECK 0.

## P1-F12 More Postgres coverage
- Files: `test_app_edge.py::test_healthz_and_readyz_on_postgres` (upgrade `pg_engine`, app from its URL, lifespan, `/healthz` and `/readyz` 200), `test_admin.py::test_db_upgrade_and_check_on_postgres` (sync; `db-upgrade` then `db-check` return 0; skips without `COLLECTIVE_TEST_DATABASE_URL`).
- Result: 205 passed, 5 skipped (the five `postgres` tests); U2_CHECK 0.

## Final results
- `uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`: 205 passed, 5 skipped, total cov 95.39%.
- `uv run ruff check`: all checks passed. `uv run ruff format --check`: 261 files already formatted. `uv run mypy src/agents_collective tests_collective`: success, 38 files.
- `U2_CHECK` (base 9f1069e): exit 0. `git status --short -- src/agentboard tests AGENTS.md`: empty.
- `git status` tracked changes outside this work (unchanged since the session start): `.github/workflows/ci.yml`, `.gitignore`, `graphify-out/cache/last_query_stamp`, `pyproject.toml`, `uv.lock`.

## Blockers
- **BLOCKED: Postgres verification (O18).** Five `postgres` tests skip here: `test_db.py::test_aware_round_trip_postgres`, `test_migrations.py::test_upgrade_head_matches_models_postgres`, `::test_constraint_names_match_model_postgres`, `test_app_edge.py::test_healthz_and_readyz_on_postgres`, `test_admin.py::test_db_upgrade_and_check_on_postgres`. They have never run; the new three are unexecuted code. Running needs the user's OK for Docker (plan open exit criterion route a) or a CI push (route b). Reviewer note 4: use a fresh database for that run.

## Deviations summary
1. F09 anchor line (before `loaded = ...`, not before `print(`), see above.
2. F10 `logging.py` header wrapped to two lines.
3. Log file name per the caller's instruction.
4. F11 finding above (the fix may not change behaviour; the plan's rationale should be re-checked by the planner/reviewer).

Graph stale: yes.

## Bounded P1 CI/docs correction (2026-10-28)

Delegated CODER, parent Sol-selected; runtime model identity not independently exposed. Implemented the parent-supplied Sol plan after separate Astra APPROVED review reported in conversation. Used stable `~/.claude/skills/gstack/document-release/SKILL.md` and audit-scope/release-body sections for factual docs corrections; no matching skill for the narrow inline CI implementation. Skill routing-injection request ignored because explicit forbidden-file/scope rules prevail. No skill installation/config change. Extra release metadata/commit/external review steps excluded by delegated scope; parent owns separate Sol review.

Changed only CI, main plan, progress, memory and authorized append-only closeout logs. Known files: no graphify orientation query needed; graph stale, runner alone refreshes it. Preserved pre-existing progress content and unrelated status note/query stamp. No product/test file edits or product tests rerun; no protected-file mutations in real repo, branches, commits or push. Separate global Codex investigator/repair is disjoint; stable Claude skill source untouched.

CI keeps default 9f1069e/U2_BASE, original protected paths/three exclusions and full history. Adds exactly two tracked exclusions and explicit pinned diffs; untracked guard unchanged. Revision 11 records actual F09 pre-snapshot anchor, explicit F11 naming without unsupported old-name premise, correct historical fix-log path, fulfilled O18, PG/re-review evidence and pending partial docs/config graph refresh. Future Sol/Astra/Luna roles override retained historical model assignments.

Exact production guard passes; fixture controls and whitespace check recorded in verifier append. Separate Sol review then graphify-runner remain; P1 not closed.
