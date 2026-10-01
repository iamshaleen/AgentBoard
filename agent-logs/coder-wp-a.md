# coder-wp-a log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** `claude-sonnet-5` (built before the Sonnet 5.5 directive)

## Session 2026-09-29

### Task received
Implement WP-A (Foundation & data layer) only, per `docs/PLAN.md` §WP-A: project
bootstrap (`pyproject.toml`/`uv.lock`), `src/agentboard/{__init__,app,main,config,
logging,db,canonical}.py`, all SQLAlchemy models (`models/**`), shared pydantic DTOs
(`schemas/**`), optional Alembic scaffold, and the WP-A test suite (`tests/conftest.py`,
`tests/factories.py`, `tests/test_canonical.py`, `tests/test_models.py`). Read
REQUIREMENTS.md, ARCHITECTURE.md (esp. §1,2,4,5,6,7.1,17,19), CODING_STANDARDS.md, and
PLAN.md's WP-A section first, per instructions.

### Key decisions
- **Project setup**: used `uv` with a `src/` layout, hatchling build backend. Dropped
  the `readme = "README.md"` key from `pyproject.toml` (README.md is owned by WP-F and
  didn't exist yet) rather than creating that file myself — hatchling's metadata
  validation requires the file to exist if referenced, and I must not touch WP-F's
  file. Pinned Python 3.13 via `uv python pin 3.13` (created `.python-version`).
- **Circular FK (`task_queues.current_assignee_id`/`last_assigned_membership_id` <->
  `memberships.queue_id`)**: verified empirically (throwaway script, then in the real
  models) that `sa.ForeignKey(..., use_alter=True, name=...)` on the two queue-side
  columns lets `Base.metadata.create_all` succeed against SQLite/aiosqlite by emitting
  those two FKs as a deferred `ALTER TABLE ... ADD CONSTRAINT` after both tables exist.
  Covered by `TestCreateAll.test_circular_fk_between_queues_and_memberships_resolves`,
  which also writes and reads back an assignment, not just create_all.
- **Enums**: every `enum:` column from ARCHITECTURE §4 uses
  `sa.Enum(PyEnum, native_enum=False, validate_strings=True, length=N)` — portable
  CHECK constraint on both SQLite and Postgres (S8), members defined once in
  `models/enums.py`. Verified each one rejects an out-of-range value at flush time via
  `StatementError`/`IntegrityError` (`TestEnumChecks` in `tests/test_models.py`).
- **`canonical.py`**: `norm()`/`code_norm()` implemented literally per §5.1's stated
  step order (NFKC -> casefold -> strip -> collapse whitespace -> keep `[a-z0-9 ]` for
  brand; NFKC -> casefold -> strip *all* non-alphanumerics for MPN/model, R6). GTIN
  check-digit algorithm is length-agnostic (weights counted from the digit adjacent to
  the check digit, alternating 3/1) so one function validates GTIN-8/UPC-A(12)/
  EAN-13/ISBN-13/GTIN-14 alike; verified against real published barcodes (UPC-A
  `036000291452`, ISBN-13 `9780135957059` for *The Pragmatic Programmer* 20th
  Anniversary Ed., EAN-8 `40063812`), not just internally-consistent fixtures.
  `WeakIdentity`/`InvalidGtin` are defined directly in `canonical.py` (see "Deviations"
  below on why there's no separate shared `errors.py`).
- **`app.py` composition contract for WP-D**: `create_app()` does a guarded/lazy import
  of `agentboard.wiring` via `importlib.import_module` (not a static
  `from agentboard import wiring`) specifically so mypy stays clean both before and
  after WP-D creates that module — a static import would make mypy expect the
  attribute permanently, and once wiring.py exists a `# type: ignore` added now would
  become a *stale* ignore (mypy's `warn_unused_ignores=true` would then fail a file
  only WP-A is allowed to edit). WP-D must expose exactly:
  `def configure_app(app: FastAPI) -> None` (registers routers via
  `app.include_router(...)`) and
  `async def lifespan(app: FastAPI) -> AsyncIterator[None]` (an
  `@asynccontextmanager`, for the rotation tick / webhook delivery worker background
  tasks). Both are optional/duck-typed (`getattr(..., None)`), so a partially-built
  `wiring.py` (e.g. only `configure_app`, no `lifespan` yet) still boots.
- **Body-size-limit middleware (S8)**: implemented as `@app.middleware("http")`
  functions rather than raw ASGI middleware classes, using `await request.body()` for
  the actual-size check (which Starlette caches on the request, so downstream JSON
  parsing doesn't re-read the stream) plus a `Content-Length` fast-path. This buffers
  the body before rejecting when `Content-Length` is absent/understated — a documented
  v1 tradeoff (see "Deviations") in exchange for much simpler, well-understood code
  than hand-rolled ASGI `receive` wrapping.
- **Config (`config.py`)**: added `RATE_LIMIT_*` fields per action class (`register`,
  `create_queue`, `publish`, `flag`, `membership`, `general_read`) since ARCHITECTURE
  §17.1 only gives examples, not an authoritative field list — WP-B should treat these
  names as the contract. Had to annotate `trusted_proxy_cidrs` with pydantic-settings'
  `NoDecode` marker: without it, pydantic-settings tries to JSON-decode a `list[str]`
  env var *before* my comma-split validator runs, and hard-fails on the plain
  `"10.0.0.0/8,192.168.1.0/24"` form ARCHITECTURE's config table implies. Verified all
  three cases (comma list / empty string / unset) manually.
- **`schemas/`**: kept intentionally minimal — only `Money` (ISO-4217 exponent table +
  known-currency set + the `{amount_minor, currency}` DTO, explicitly required by
  WP-A's acceptance criteria) and `ErrorEnvelope`/`ErrorBody` (needed by `app.py`'s own
  acceptance criterion: global handlers producing the §12.3 envelope). Did **not**
  pre-define `Identifiers`/`Goal`/status request schemas — `canonical_key()` takes a
  plain `Mapping[str, str | None]` so it doesn't need one, and guessing at WP-C/D's
  future request shapes risked scope creep / going unused.
- **`db.py` singletons**: used `functools.lru_cache` instead of manual
  `global _engine` mutation (ruff `PLW0603` flagged the latter) — also matches
  `config.get_settings()`'s existing idiom. `reset_engine_state()` clears both caches
  for tests/tools that need a fresh engine bound to a different `DATABASE_URL`.
- **`py.typed` marker** (`src/agentboard/py.typed`, empty file) and **`tests/__init__.py`**
  (empty file): both added beyond WP-A's literally-enumerated file list, but both are
  inert/necessary scaffolding, not feature logic, and don't touch any other WP's files:
  - Without `py.typed`, mypy treats the installed `agentboard` distribution as an
    untyped third-party import from *any* consumer outside `src/` (e.g. `tests/`),
    which silently downgrades checks to `Any` and produced several **false-negative**
    "unused ignore" reports I had to track down by re-running `mypy tests` (not just
    the required `mypy src`) — see verification section.
  - Without `tests/__init__.py`, `from tests.factories import ...` (needed so every
    later WP's test files can reuse the WP-A factories) fails under `uv run pytest`
    with `ModuleNotFoundError: No module named 'tests'` unless the project root
    happens to already be on `sys.path`.
- **Alembic scaffold**: added `alembic.ini` + `migrations/{env.py,script.py.mako,
  versions/.gitkeep}` per PLAN's file list, but did **not** add `alembic` itself to
  `pyproject.toml` dependencies — CODING_STANDARDS §10's explicit dependency list
  (FastAPI, uvicorn, SQLAlchemy, pydantic/-settings, jinja2, httpx, mcp,
  aiosqlite/asyncpg, cryptography, + pytest/ruff/mypy for dev) does not include it, and
  ARCHITECTURE/PLAN both call the whole scaffold "optional in v1". Flagged as a
  deviation below for orchestrator/reviewer sign-off if Postgres migrations become
  needed before v2.

### Deviations from the plan (flagged for orchestrator/other WPs)
1. **No shared `errors.py`**: CODING_STANDARDS §4 references "a shared `errors`
   module" for typed domain exceptions, but no WP in PLAN.md's file-ownership lists
   actually owns a file by that name. I defined `WeakIdentity`/`InvalidGtin` directly
   in `canonical.py` (the only typed exceptions WP-A itself needs) rather than
   inventing an unowned top-level module. WP-B/C will need their own typed exceptions
   (`NotYourTurn`, `StaleObservation`, `NotAMember`, etc.) — they should either define
   them locally in their own owned files (e.g. `services/errors.py` under WP-C's
   `services/**` wildcard ownership) or the orchestrator should explicitly assign a
   shared `errors.py` to one WP.
2. **Alembic not pinned as a dependency** — see above.
3. Added `.python-version`, `src/agentboard/py.typed`, `tests/__init__.py` beyond the
   literal WP-A file list; all are inert scaffolding required for the owned files to
   actually work/type-check correctly under `uv`/pytest/mypy, not feature logic, and
   none touch another WP's files.

### Commands run (final clean state)
```
uv sync                                            # ok, 56 packages resolved
uv run ruff check .                                # All checks passed!
uv run ruff format --check .                       # 25 files already formatted
uv run mypy src                                     # Success: no issues found in 19 source files
uv run mypy tests                                   # Success: no issues found in 5 source files (extra check beyond the required `mypy src`)
uv run pytest tests/test_canonical.py tests/test_models.py -q   # 57 passed
uv run pytest -q                                    # 57 passed (full suite == the two required files; no other tests exist yet)
```
Manual boot check (not a pytest file, ad hoc verification): `create_app()` ->
`GET /healthz` -> `200 {"status": "ok"}` via `httpx.ASGITransport`, both standalone and
inside `test_models.py::TestAppBoots`.

### Interfaces for WP-B / WP-C / WP-D (read this before wiring against WP-A)
- **DB session dependency**: `agentboard.db.get_session` — async generator FastAPI
  dependency yielding `AsyncSession`. Override via
  `app.dependency_overrides[get_session] = ...` in tests.
- **Declarative base**: `agentboard.db.Base` (import `agentboard.models`, not just
  `agentboard.db`, before `create_all` — that's what registers every table).
- **`utcnow()`**: `agentboard.db.utcnow()` — tz-aware UTC `datetime`, use this
  everywhere instead of `datetime.utcnow()`.
- **Config**: `agentboard.config.get_settings()` (cached `Settings`); see
  `.env.example` for the full key list including the `RATE_LIMIT_*` names WP-B should
  use.
- **Canonical identity**: `agentboard.canonical.canonical_key(task_type: str,
  identifiers: Mapping[str, str | None]) -> CanonicalIdentity` (fields:
  `product_key`, `identity_source`, `identity_raw`). Raises `WeakIdentity` /
  `InvalidGtin` (both `ValueError` subclasses, both in `agentboard.canonical`).
- **Models**: `agentboard.models` exports `Agent`, `TaskQueue`, `Membership`,
  `WebhookSubscription`, `WebhookDelivery`, `StatusUpdate`, `StatusFlag`, plus the
  enums (`IdentitySource`, `WorkerState`, `GoalType`, `FlagReason`,
  `WebhookDeliveryState`). `TaskQueue.current_assignee_id` /
  `last_assigned_membership_id` are plain FK columns (no ORM `relationship()` — see
  circular-FK note above); resolve the `Membership` row manually
  (`session.get(Membership, queue.current_assignee_id)`).
- **`wiring.py` contract** (WP-D): see "Key decisions" above —
  `configure_app(app: FastAPI) -> None` + `async def lifespan(app) ->
  AsyncIterator[None]` (asynccontextmanager), both duck-typed/optional from
  `create_app()`'s perspective.
- **Error envelope**: `agentboard.schemas.errors.ErrorEnvelope`/`ErrorBody` — raise
  `fastapi.HTTPException(status_code=..., detail={"code": ..., "message": ...,
  "details": {...}})` from route handlers and `app.py`'s existing
  `StarletteHTTPException` handler will render it in the §12.3 shape automatically; a
  plain `HTTPException(404, "not found")` also works (falls back to a generic `code`
  derived from the status).
- **Money**: `agentboard.schemas.money.Money`, `currency_exponent()`,
  `is_known_currency()`, `KNOWN_CURRENCIES`.
- **Test fixtures**: `tests/conftest.py` provides `db_engine` / `db_sessionmaker` /
  `db_session` (isolated in-memory SQLite per test, `StaticPool`-backed).
  `tests/factories.py` provides `make_agent`/`make_queue`/`make_membership`/
  `make_status_update`/`make_webhook_subscription` — all `async def (session,
  **overrides)`, please reuse rather than hand-rolling ORM objects in later WPs' tests.

### Status
All WP-A required tests green; ruff + mypy clean (both `src` and, as an extra check
beyond the stated requirement, `tests`); app boots and `GET /healthz` -> 200. No files
outside WP-A's ownership were modified.
