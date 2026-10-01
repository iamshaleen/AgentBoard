- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-fx-2 log — FX-2 Platform edge, auth & identity (T6 Wave 2)

## Progress checkpoints (updated incrementally)
- [x] M1 dependency upgrade (pyproject + uv.lock atomically, `uv sync` once, pip-audit clean)
- [x] M2 canonical.py (§4) + tests/test_canonical.py
- [x] M3 app.py edge (5 pure-ASGI middlewares, handlers, configure_edge) + main.py + tests/test_platform.py, tests/test_main.py
- [x] M4 security/** (buckets.py, events.py, auth.py, rate_limit.py) + tests/test_auth.py, tests/test_rate_limit.py
- [x] M5 .gitignore, .github/workflows/ci.yml, delete alembic.ini + migrations/
- [x] M6 final verification, full-suite expected-failure list, final report

## Task
Implement only FX-2 of docs/FIX_PLAN.md (+ AM-2 and the orchestrator's extension: set-if-absent for ALL
route-settable security headers incl. Cache-Control; uvicorn `Date` header stays on).

## M1 — dependencies
pyproject: fastapi>=0.141,<1; explicit starlette>=1.3.1,<2; cryptography>=49.0.0,<51; mcp>=1.30,<2;
pytest>=9.0.3,<10; pytest-asyncio>=1.0,<2; +pytest-cov; python-multipart removed; ruff isort
required-imports; coverage config (fail_under 85). Locked: fastapi 0.141.1, starlette 1.7.0, cryptography 50.0.1,
pytest 9.1.1, pytest-asyncio 1.4.0, pytest-cov 7.1.0. httpx/uvicorn/ruff pins unchanged (no advisories).
pip-audit (before): 26 vulnerabilities in cryptography 43.0.3, pytest 8.4.2, starlette 0.46.2.
pip-audit (after): "No known vulnerabilities found".

## M2 — canonical (§4)
`canonical_key(task_type, identifiers, *, allowed_task_types=None)`, `validate_task_type(value, *, allowed=None)`;
errors are the shared `agentboard.errors` classes (re-exported names kept for importers). Barcodes: NFKC, `Nd`->ASCII,
drop whitespace/`-`/`.`, anything else `invalid_gtin`, post-condition `^gtin:[0-9]{14}$`. Text: NFKC+casefold, drop `Cf`,
Latin-only diacritic fold, mixed Latin/Cyrillic/Greek -> `invalid_identifier{field,mixed_script}`, non-alnum -> space,
cap 64 (`too_long`). `norm/code_norm` gained an optional `field_name` argument.

## M3/M4 — edge, entry point, security
- `app.py`: SecurityHeaders (outermost, ALL headers set-if-absent: CSP (non-HTML only), nosniff, Referrer-Policy,
  X-Frame-Options, Cache-Control, COOP, CORP, Permissions-Policy, HSTS in prod) -> RequestId (`^[A-Za-z0-9._-]{8,64}$`,
  binds scope state + logging contextvar + route contextvar) -> HostCheck -> `/mcp` method guard (non-POST -> 405 Allow: POST)
  -> BodyLimit (streaming; 413 with `Connection: close`; any downstream response after an abort is replaced by 413).
  Handlers: HTTPException (forwards headers), DomainError, validation (no input/ctx echo, typed `InputError` recovered
  from `ctx.error`), RecursionError -> 422, unhandled 500 (sets X-Request-Id + security headers, logs with request id).
  `configure_edge(app, settings)` is public; `create_app` uses a function-level static `from agentboard import wiring`
  (no try/except guard; avoids a cycle if transports import `agentboard.app`). `redirect_slashes=False`, docs gated.
- `main.py`: `build_uvicorn_config(settings)` (proxy_headers=False, factory, host from settings, workers 1,
  limit_concurrency, keep-alive, `date_header=True`, `server_header=False`); lazy `main.app` via module `__getattr__`.
- `security/buckets.py` (new): store/peek/prune/LRU/action limits/`resolve_client_ip` (re-exported by `rate_limit`, breaks
  the auth<->rate_limit cycle); `security/events.py` (new): `log_event`, route contextvar; `auth.py`: failed-auth per-IP
  meter (peek before lookup, consume on failure), `auth.failed`/`auth.rate_limited`/`authz.denied` events,
  `HTTPBearer(auto_error=False)` for OpenAPI, `to_http_exception`, `require_agent(request, session)` still directly callable.
  Actions added: `key_rotation` (5/h), `auth_failure` (30/min).

## Deviations
1. **Deeply nested JSON at the body cap** (~32k levels, 64 KiB): FastAPI itself converts the parser RecursionError into
   `400 invalid_request` ("There was an error parsing the body") before any handler of mine runs; the review's 5000-level
   repro is `422`. Both are clean client errors (never 500). A `RecursionError` handler (-> 422) covers escapes.
2. `norm()` keeps Unicode combining marks (category M*) in addition to `isalnum()` characters, otherwise Indic signs
   (which are not `isalnum`) would become spaces, contradicting "Indic signs are kept".
3. Failed-auth `peek` runs before the key lookup as specified, so an IP that exhausted its failure allowance also gets
   429 for a *valid* key until the bucket refills.
4. New modules `security/buckets.py`, `security/events.py` (inside owned `security/**`) instead of one big rate_limit.py.
5. `/mcp`: any method except POST is 405 (superset of GET/DELETE).
6. `tests/test_main.py` spawns `python -m agentboard.main` on a free port and terminates that child by handle (no pattern kills).

## Pre-fix evidence (scratch replica of the old logic, `$S/prefix.py`)
- SEC-1: old middleware: chunked 300 MiB body -> 413 only after **300 receive calls** (new test requires <= 3). Live check on
  port 8791 (PID-terminated): baseline RSS 100 MB, after a 300-chunk POST **101 MB**, 413 after 2 chunks (review: +290 MB).
- SEC-14: old handler `jsonable_encoder(exc.errors())` on a 5000-deep list -> **500**.
- BL-5: Arabic-Indic digits -> `gtin:0٠٠٢...` (non-ASCII); letters silently stripped. BL-6: `'bang  olufsen'` vs `'bang olufsen'`,
  `Café`->`caf`, Cyrillic-o `Sony`->`sy`, katakana -> `''`.
- SEC-3: `test_control_default_uvicorn_proxy_headers_would_be_spoofable` boots the pre-fix launch shape
  (proxy_headers=True) and gets 8x 201 for 8 spoofed-XFF registrations; the fixed config gives 201x3 then 429.
- SEC-10/16/17/21, CR-21, SEC-13, CR-10: features did not exist (no middleware, no `peek`/`prune`, no failure meter,
  trailing-slash 307, no securitySchemes) so the new tests cannot pass on the old code.

## Verification (final)
See the final report; ruff/format/mypy clean on owned files, 234 owned tests x3 green, pip-audit "No known
vulnerabilities found", `create_app()` OK.

## Scope change (user, mid-task): MVP first, security testing deferred
After the change no security tests, pip-audit runs, attack scripts or pre/post-fix evidence runs were performed or written.
The dependency upgrade (fastapi 0.141.1 / starlette 1.7.0 / cryptography 50 / pytest 9) was already complete, locked and synced
(`uv lock --check` and `uv sync --check` clean) and is kept. Everything already written stays and passes; **no test was skipped,
weakened or deleted**, so no `skip` markers were needed.

## DEFERRED (security phase) — nothing skipped; already-implemented security items stay in place and are covered by existing tests
SEC-1 (streaming body cap), SEC-3 (proxy_headers off), SEC-9 (deps), SEC-10 (headers), SEC-11 (docs gating), SEC-13 b/c + CR-10 (failed-auth
meter, pruning/LRU/peek), SEC-16 (request id), SEC-17 (Host allow-list, no slash redirect), SEC-21 (Bearer scheme), SEC-14 renderer,
SEC-7/CR-5 (events). Remaining for the security phase: reviewer re-verification of the above and of the residual note below.
Residual/observation for that phase: FastAPI 0.141 nests included routers (`_IncludedRouter`), see expected failures.

## Final verification results
- ruff check / ruff format --check on owned src+tests: clean (14 files formatted). mypy owned src (9 files) and owned tests (5 files): clean.
- `pytest tests/test_canonical.py tests/test_auth.py tests/test_rate_limit.py tests/test_platform.py tests/test_main.py`: 234 passed, 3 consecutive runs.
- pip-audit (run before the scope change): "No known vulnerabilities found". `create_app()` imports and builds.
- Whole-tree `ruff check .`: only errors are in `tests/test_rotation_simulation.py` (FX-3).

## Expected failures in files I do not own (full run: 278 failed, 1088 passed, 39 errors; also 1 collection error in tests/test_rotation.py, FX-3 in flux)
- `PublishResult` has no `agent_id` (FX-4 contract C-4; transports adapt in Wave 3, FX-5): 500s in tests/test_rest_api.py (publish/latest/history/flags), test_mcp_tools.py, test_html_ui.py, test_demo_agent.py, test_error_format.py; also `status_service._validate_payload` missing.
- `invalid_task_type` (§4, mine): tests that create queues with a non-allowed task_type (test_queue_uniqueness::test_different_task_type_same_identifiers_is_a_different_queue, some test_rest_api create/search cases) — owners must use `TASK_TYPES_ALLOWED` in the fixture or the default `price_watch`.
- `invalid_cursor` vs `invalid_request` (§12; FX-5): test_error_format::test_400_bad_cursor, test_rest_api browse bad cursor.
- **FastAPI 0.141 dependency consequence (FX-5)**: `app.include_router` now yields lazy `_IncludedRouter` entries in `app.routes`, so `tests/test_rest_api.py::TestAuthRequiredEverywhere::test_no_v1_route_is_public_except_register` sweeps 0 routes; sweep `app.openapi()["paths"]` (or recurse into included routers) instead.
- FX-1 carry-overs unchanged: tests/test_ssrf_guard.py (179), test_webhook_delivery.py (47), test_webhook_signing.py (5) (prod-Settings / `webhook_secret_enc_key` list; FX-6); test_membership.py (8), test_rotation.py, test_rotation_simulation.py (FX-3).
