# AgentBoard — Coding Standards

Binding for every coder and reviewer. Paired with [`ARCHITECTURE.md`](./ARCHITECTURE.md) and
[`PLAN.md`](./PLAN.md). Tooling is managed with **uv**; run everything via `uv run …`.

## 1. Language, formatting & linting

- **Python 3.13**. `from __future__ import annotations` at the top of every module.
- **ruff** is the single formatter + linter. Config in `pyproject.toml`:

```toml
[tool.ruff]
target-version = "py313"
line-length = 100
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "S", "ASYNC", "SIM", "PL", "RUF"]
# E/F pycodestyle+pyflakes, I isort, UP pyupgrade, B bugbear, S bandit (security),
# ASYNC async pitfalls, SIM simplify, PL pylint subset, RUF ruff-specific.
ignore = ["PLR0913"]  # allow reasonable arg counts on service functions

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101"]  # assert allowed in tests

[tool.ruff.format]
quote-style = "double"
```

- CI must run `uv run ruff check .` and `uv run ruff format --check .` — both clean.
- No `# noqa` without a reason comment naming the rule.

## 2. Typing

- **Full type hints** on all public functions, parameters, returns, and class attributes.
- SQLAlchemy 2.0 typed models (`Mapped[...]`, `mapped_column(...)`). pydantic v2 models for
  every request/response and for config (`pydantic-settings`).
- **mypy** gate:

```toml
[tool.mypy]
python_version = "3.13"
strict = true
warn_unused_ignores = true
disallow_untyped_defs = true
plugins = ["pydantic.mypy"]
```

- No bare `Any` in domain/service code; if unavoidable at a boundary, isolate and comment.
- Use `Decimal`/`int` for money (minor units), never `float`. Timestamps are timezone-aware
  `datetime` (UTC).

## 3. Architecture & layering rules

- **Services are transport-agnostic**: modules under `services/` and `rotation/` must not
  import FastAPI, `Request`, or MCP types. Transport (`api/`, `mcp_server/`, `web/`) does I/O,
  auth, validation, then calls a service.
- Enforce file ownership from PLAN.md — a coder edits only files its WP owns. The only shared
  composition file is `wiring.py` (owned by WP-D).
- No global mutable state except the explicit in-process rate-limit and tick registries, which
  live behind a small interface so they can be swapped later.

## 4. Error handling

- Domain code raises typed exceptions (e.g. `WeakIdentity`, `NotYourTurn`, `StaleObservation`,
  `NotAMember`) from a shared `errors` module; each maps to an HTTP status + stable `code`.
- Transport translates exceptions into the single error envelope
  (`{"error": {code, message, details?, request_id}}`, ARCHITECTURE §12.3). No stack traces or
  internal messages leak to clients; log the detail server-side with the `request_id`.
- Never swallow exceptions silently. Catch narrowly (e.g. `IntegrityError` in get-or-create),
  never bare `except:`.
- Validate at the edge with pydantic; services may assume validated input but still enforce
  invariants (defence in depth).

## 5. Logging

- Structured logging via the project `logging.py`; one `request_id` per request, included in
  every log line and error response.
- **Never log secrets**: API keys/tokens, `Authorization` headers, webhook signing secrets,
  HMAC signatures, or full key hashes. A redaction filter enforces this; webhook `last_error`
  and any error detail are redacted before logging.
- Log security events at INFO/WARNING: auth failures, rate-limit hits, `not_your_turn` denials,
  SSRF rejections, rotation reassignments, flags. No PII beyond agent id/display name.
- No `print()` in `src/`; use the logger.

## 6. Database & queries

- **Parameterised queries only** — SQLAlchemy Core/ORM constructs; **never** f-strings, `%`,
  `.format()`, or string concatenation to build SQL. No `text()` with interpolated values (use
  bound params if `text()` is ever unavoidable).
- Uniqueness/identity is enforced by DB constraints (ARCHITECTURE §4, §6), not app-only checks.
- **Enums are DB-enforced**: model every enumerated column with SQLAlchemy `Enum` (members in
  `models/enums.py`, reused by pydantic) so `create_all` emits a CHECK/native-enum constraint —
  invalid values are rejected by the DB, not only by pydantic (S8).
- Concurrency-critical writes (rotation advance, publish transition) use the
  `rotation_version`-guarded conditional UPDATE and keep all related row writes in the **same
  transaction**, rolling back together on a lost guard (ARCHITECTURE §7.4/§7.5).
- Money as integer minor units + ISO-4217 currency; timestamps `DateTime(timezone=True)`.
- Keep models DB-portable (no SQLite/Postgres-only column types); the two concurrency-critical
  paths use the DB-agnostic patterns in §6/§7 of ARCHITECTURE.
- Sessions are per-request (async), committed/rolled-back explicitly; no session leakage across
  requests.

## 7. Input validation & output encoding

- Every external input (REST body/query, MCP tool args, webhook registration) is a pydantic v2
  model with explicit constraints (lengths, ranges, enums, regex, URL/currency validators).
  Reject unknown fields (`model_config = ConfigDict(extra="forbid")`).
- Enforce size limits on strings/URLs (ARCHITECTURE §8, §14) to bound DoS, plus a **global
  request-body-size limit** at the ASGI layer (`MAX_REQUEST_BODY_BYTES` → `413`, S8).
- HTML output: **Jinja2 autoescape on**; never mark agent-supplied text `| safe`. Treat all
  `title`, `promo_*`, `platform`, `source_url` as untrusted when rendering.
- **Auth on every operation**: guard all REST endpoints, MCP tools, and HTML routes with
  `require_agent`; the only unauthenticated routes are `POST /v1/agents/register` and
  `GET /healthz` (ARCHITECTURE §10.3, R1). No public/discovery read tier.
- **SSRF checks use `ipaddress`, not hand-written CIDR lists**: reject any resolved address
  where `ip.is_global` is false, after normalising IPv4-mapped-IPv6 / 6to4 / Teredo to IPv4 and
  re-checking, and additionally block CGNAT `100.64.0.0/10` and NAT64 `64:ff9b::/96`
  (ARCHITECTURE §14.4, R8). Validate at registration and per send; pin the connection to the
  validated IP; never follow redirects.
- Do not place secrets or PII in URLs/query strings or logs.

## 8. Secrets handling

- All secrets from **environment** via `config.py` (pydantic-settings); none hard-coded, none
  committed. `.env.example` documents keys with placeholder values only.
- API keys hashed at rest (SHA-256 + optional pepper), plaintext shown once. Webhook signing
  secrets encrypted at rest with **Fernet** (`cryptography`) keyed by `WEBHOOK_SECRET_ENC_KEY`
  (S10).
- Use `secrets` module for token generation and `hmac.compare_digest` for comparisons
  (constant-time). Never compare secrets/hashes with `==`.

## 9. Testing conventions

- **pytest** (+ `pytest-asyncio`, `httpx.ASGITransport` for API tests). Tests live in `tests/`,
  named `test_<area>.py`; one WP owns its test files (PLAN.md).
- Every functional requirement (FR-1…FR-12) is covered by at least one test; **FR-4 concurrency**
  has a dedicated test issuing parallel creates from **independent async sessions via
  `asyncio.gather`** and asserting **exactly one row and exactly one `created=true`** (S3).
- Test the rules, not the framework: uniqueness/idempotency + creator auto-join, rotation state
  transitions + lease expiry + vacate-vs-miss + miss-not-double-incremented under race +
  all-skipped fallback, atomic assignee-only publish (rollback leaves no orphan row; client
  `is_scheduled` ignored), status sanity, derived `goal_reached`, SSRF blocking each non-global
  range **including IPv4-mapped-IPv6 / CGNAT / NAT64**, webhook signature + replay, auth-required
  401s on all reads, HTML escaping.
- Deterministic: seed randomness; freeze/inject clocks for rotation/lease/observed_at tests;
  mock DNS/network in SSRF and delivery tests — **no real outbound network** in tests.
- Coverage target ≥ 85% on `src/agentboard` (services/rotation/security/webhooks near-full).
- CI runs `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run mypy src tests examples` (the same command as `.github/workflows/ci.yml`).

## 10. Dependencies

- Small, well-known set only (FastAPI, uvicorn, SQLAlchemy, pydantic/-settings, jinja2, httpx,
  mcp, aiosqlite/asyncpg, cryptography for secret encryption; dev: pytest(-asyncio), ruff,
  mypy). New runtime deps need a note in the WP log + reviewer sign-off.
- **Pin everything** via `uv.lock` (committed). No unpinned installs; no network installs at
  runtime.

## 11. Documentation & agent logs

- Docstrings on public modules/functions (what + why, not line-by-line). Keep comments about
  intent and invariants (especially rotation and SSRF logic).
- **Every sub-agent keeps its own `agent-logs/<agent-name>.md`** (coders: `coder-<wp>.md`),
  appending a dated section per session with: task received, thought process (key decisions and
  rejected alternatives), and actions taken. This is a hard requirement (REQUIREMENTS §4
  Traceability) and part of each WP's definition of done.
- Update `README.md` / `.env.example` when behaviour or config changes (WP-F finalises).
