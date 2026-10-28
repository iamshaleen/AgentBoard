# Code review: Agents Collective P1 (P1-T01..T12)

- Role: CODE REVIEWER, review only. Model: Opus 5.5 (`claude-opus-5-5`). Ran alone (no parallel agents).
- gstack: `/review` (preamble ran, SESSION_KIND interactive; used in report-only mode: checklist-style core pass, no Review Army specialists dispatched, no Step 5 fixes because this run may not edit code; no review-log record written). `/test-audit` not invoked; its questions were answered inline under "Test quality".
- graphify: `graphify query "agents_collective app edge middleware" --budget 1500`. Not useful: the graph was built at 42620f2 and has no `agents_collective` nodes (all hits were AgentBoard/wireframes). Fell back to Read, `diff` and `sed` against the ledger ranges. Graph is stale for the new package (no code changed by me).
- Files written: this log only. No code, test, config or doc edited. AGENTS.md not read or touched. No Docker, no branch, no commit.

## Commands run (evidence: live runs on the working tree)

| Command | Result |
|---|---|
| `uv run pytest tests_collective -q` | 187 passed, 2 skipped (the two `postgres` tests) |
| `uv run pytest tests_collective -q --cov=agents_collective` | TOTAL 95.22% (env.py 0%, by design `pragma` branch) |
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 261 files already formatted |
| `uv run mypy src/agents_collective tests_collective` | Success, 38 files |
| `U2_CHECK` (plan §0, base 9f1069e) | exit 0 |
| Ledger diffs (`diff` of source range vs copy, blank lines ignored) | `db.py` D1 identical; `buckets.py` B1-B3 identical except the planned prefix tuples; `guard.py` S1-S2 identical; `schema_slim.py` M1 identical; `tokens.py` K1-K2 identical except the planned renames; `app.py` A1-A9 identical except planned removals (`_MCP_PATH`, `bind_route`/`reset_route`, `McpMethodGuardMiddleware`, `ai_model_error`) and substitutions |
| Redaction probe: 25,000 generated tokens (5,000 per scheme) through `redact` in 4 contexts | 0 missed; `extract_prefix` round-trips all |

## Verdict: REQUIRED CHANGES (small; no CRITICAL)

1. **[Medium] `src/agents_collective/logging.py:137`** `_MANAGED_LOGGERS = ("agents_collective", "uvicorn.access")`. `uvicorn.error` is not managed and `main.py:31` sets `log_config=None`, so uvicorn's "Exception in ASGI application" traceback (Starlette's `ServerErrorMiddleware` re-raises after our 500 handler) goes to the root logger's lastResort handler: plain text, no JSON, no redaction. AgentBoard configures the root logger, so this is a regression from the copied posture. Fix: add `uvicorn.error` (or configure the root handler as AgentBoard does) and add a test that a record on `uvicorn.error` carrying an `ac_` token comes out redacted.
2. **[Medium] `src/agents_collective/config.py:51` and `:44`** `secret_enc_key` (Fernet keys) is a plain `list[str]` and `database_url` may carry a password; both appear verbatim in `repr(CollectiveSettings(...))` (verified). Fix: `Field(default=[], repr=False)` / `Field(..., repr=False)` on both (keep the CsvList type the plan names); test that `repr` of a settings object with a key and a password URL contains neither.
3. **[Low] `src/agents_collective/app.py:500`** `FastAPI(redirect_slashes=False, lifespan=_lifespan)` keeps FastAPI's defaults, so `/docs`, `/redoc` and `/openapi.json` are served in prod. AgentBoard turns them off in prod. Fix: `docs_url`, `redoc_url`, `openapi_url` = `None` when `env == "prod"`; test that `/openapi.json` is 404 in prod.
4. **[Low] `src/agents_collective/migrations/versions/0001_baseline.py:36`** `sa.PrimaryKeyConstraint("id")` has no name, while `Base` names it `pk_ac_audit`. `op.create_table` does not apply the target metadata's convention, so Postgres gets `ac_audit_pkey`; `compare_metadata` does not compare constraint names, so the drift test cannot see it. Fix before any database exists: `name=op.f("pk_ac_audit")`.
5. **[Low] `src/agents_collective/logging.py:40`** `_SECRET_KEY` covers token/secret/password/code_verifier only. A structured field `{"authorization": "Bearer <non-ac token>"}` or `{"cookie": ...}` is logged as is (verified). Fix: add `authorization`, `cookie`, `api_key` to the field-name pattern; one test vector.

## Informational (no change required for P1)

- `errors.py:38` registry 401 code is `unauthorized`; `app.py:63` edge fallback for a bare 401 is `unauthenticated`. Two codes for one status: planner decision (fits the EDGE_ONLY_CODES deviation).
- `CollectiveError` dropped AgentBoard's `headers` (Retry-After). `RateLimited` will need it in P2.3.
- `logging.py:26` `\bac...` misses a token glued to a word character (`foo_ac_...` stays, verified). Rare; note for P2.
- `docs/collective/ARCHITECTURE.md:261-262` says `db.check_revision` and `ENV=prod`; the code has `migrations.check_revision` (per P1-T06) and `COLLECTIVE_ENV`. Otherwise §1-§5 are a verbatim copy (diff empty). Update the living doc.
- `app.py` and `logging.py` carry per-block "Copied from" comments, not the file-top header the P1 rules ask for. `tokens.py:82` docstring still says `ab_<prefix>_<secret>` and `User`.
- `admin.py:37` `db-check` on a SQLite path creates the file if the directory exists (side effect of connect).
- `main.py:41` `model_copy(update=...)` skips validation, so `--port 70000` is not range-checked (uvicorn fails anyway).

## Boundary

- AST: zero `agentboard` imports under `src/agents_collective` or `tests_collective`; reverse direction clean (test passes, read the walker).
- Subprocess probe: `-I`, `cwd=tmp_path`, env stripped of `COLLECTIVE_*`, checks `sys.modules` after upgrade + `/healthz`, last line `[]`. Correct for its P1 scope. There is no negative control (a run that imports `agentboard` and must report it); worth adding when the probe grows in P2.9.
- `U2_CHECK` exit 0; `git status` shows no change under `src/agentboard`, `tests`, `examples`, AgentBoard docs or AGENTS.md. `graphify-out/cache/last_query_stamp` is modified (query stamp, present before P1 per the coder log; not a graph rebuild).

## Test quality

- Assertions are real: envelopes compared whole, statuses and codes exact, golden vectors are literals from AgentBoard runs, bucket math checked with numbers, prod refusals matched on message text. The coverage-gate tests (buckets, guard, app edge, db, main, admin) exercise real behaviour; none assert only "no exception".
- Weak spots: `test_guard.py:85` "dns_rebinding" test only calls `address_block_reason` on a list (no resolver exists yet; name overclaims). `test_tokens.py:31` is a tautology (`a != b or c != d` after `c != d` already asserted). `test_main.py` calls `configure_logging`, which sets `propagate=False` on `agents_collective` for the rest of the session (would break any later `caplog` test on that logger). `logging.py:131,133` (traceback and stack redaction) untested.
- SQLite vs Postgres: only 2 tests run on Postgres (round trip, drift); they were skipped here (no Docker), so the `collective-postgres` CI job is unverified until CI runs. No test drives `admin db-upgrade`, `create_app` lifespan or `/readyz` on Postgres; the P1 exit criterion "serves /healthz on Postgres" is still manual.

## CI diff (`.github/workflows/ci.yml`)

Matches P1.2: `fetch-depth: 0`, `--all-extras` on sync and export, mypy adds `tests_collective`, AgentBoard step unchanged, new 90% Collective step, U2 step is the §0 command verbatim, new `collective-postgres` job with a `postgres:17` service and health check. Only throwaway service credentials; no secrets. Sane.

## Coder deviations

All acceptable: `.gitignore` `!.env.collective.example` (needed, `.env.*` hid it); `EDGE_ONLY_CODES` (documented, tested disjoint from the registry); plan-silent codes derived as snake_case of class names; `SCHEMES` frozenset with an unknown-scheme check; `main(sys.argv[1:])` (required for the plan's own `--port` acceptance); added tests for coverage (real behaviour, see above).

No durable learnings logged this session beyond the above.
