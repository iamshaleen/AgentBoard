# coder-wp-b log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** `claude-sonnet-5` (built before the Sonnet 5.5 directive)

## Session 2026-09-29

### Task received
Implement WP-B (Auth, agents & rate limiting) only, per `docs/PLAN.md` §WP-B, on top
of WP-A (complete, verified green). Read REQUIREMENTS.md, ARCHITECTURE.md (esp. §10
auth, §11 rate limiting, §12 agent register + `/v1/me`), CODING_STANDARDS.md, and
PLAN.md's WP-B section first, per instructions. Orchestrator revisions applied: ship
only `require_agent` + `require_member` (no optional-auth variant — auth required on
all ops); no `mcp_server/**` file (WP-D's); typed exceptions live inside WP-B's own
`security/**` files, not a shared `errors` module.

### Key decisions
- **API key format**: `ab_<prefix>_<secret>` via `secrets.token_urlsafe(6)` (prefix,
  always exactly 8 url-safe chars — 48 bits is a multiple of 6 so no `=` padding is
  ever produced/stripped) and `secrets.token_urlsafe(32)` (secret, 256-bit entropy).
  `key_hash = sha256(pepper + full_key)`, pepper from `Settings.api_key_pepper`.
- **Prefix extraction bug found and fixed during self-testing**: my first
  implementation of `extract_key_prefix()` split the presented key on `_` with
  `maxsplit=2`, assuming only the *secret* segment could contain `_`. It can't: the
  url-safe-base64 alphabet used for the **prefix** also includes `_`, so
  `secrets.token_urlsafe(6)` regularly returns prefixes like `"RK_TnO_R"`. A
  split-based parse then sliced the prefix at the wrong point, producing a value that
  never matched the one stored on `Agent.key_prefix`, so every otherwise-valid key
  failed lookup (401). Caught by `test_valid_key_resolves_agent_200` failing
  (`401 != 200`) on first run — traced to the parser, not the DB/session plumbing, by
  reproducing `token_urlsafe(6)` outputs directly (`RK_TnO_R`, `3nn_4IS6`, etc. all
  contain `_`). Fixed by locating the prefix **by its fixed length** (`candidate[3:11]`
  after checking the `ab_` header and the separating `_` at position 11) instead of
  splitting on content. Regression-tested by `test_valid_key_resolves_agent_200` (now
  green) plus the constant-time-compare test, which both exercise real generated keys
  end-to-end through the HTTP layer.
- **`Depends()` and ruff B008**: this project's `pyproject.toml` (owned outright by
  WP-A) selects ruff's `B` (bugbear) rules but has no
  `lint.flake8-bugbear.extend-immutable-calls` entry allowlisting `fastapi.Depends`,
  which WP-A never needed since `app.py` defines no routes. Rather than edit
  `pyproject.toml` (out of WP-B's file ownership) or scatter `# noqa: B008` over every
  dependency parameter, I used FastAPI's `Annotated[T, Depends(...)]` style
  throughout (`auth.py`, `rate_limit.py`, `api/agents.py`) — the call moves out of the
  default-argument position entirely, so B008 never fires, and it's FastAPI's own
  currently-recommended idiom. Flagged as a deviation below since later WPs (D, E, F)
  will hit the same B008 unless they either use the same `Annotated` style or the
  orchestrator adds the ruff allowlist entry.
- **Typed exceptions stay in `security/**`, but the FastAPI dependencies convert them
  to `HTTPException` immediately**: `auth.py` defines `AuthError` and subclasses
  (`MissingCredentials`, `MalformedCredentials`, `InvalidApiKey`, `AgentDisabledError`,
  `NotAMember`); `rate_limit.py` defines `RateLimitExceeded`. Per the orchestrator's
  "WP-D will map them to the error envelope" note, I still made `require_agent`,
  `require_member`, `enforce_register_rate_limit`, and `require_rate_limit(...)`
  catch their own typed exception and raise `HTTPException(status_code=...,
  detail={"code", "message"[, "details"]})` before returning from the dependency —
  this is what makes them usable standalone in WP-B's own local test app (no shared
  exception handler available there) *and* in WP-D's fully composed app (which reuses
  `app.py`'s existing `StarletteHTTPException` handler, WP-A, for free — no extra
  mapping code needed in `wiring.py`/`queues.py`/`status.py`). The typed exception
  classes are exported (`security/__init__.py`) for any caller that wants to invoke
  the lower-level helpers (`resolve_agent`, `check_rate_limit`) directly and branch on
  the specific failure reason instead of an HTTP status.
- **`require_member(queue_id)` is a plain dependency, not a factory**: implemented as
  `async def require_member(queue_id: str, agent: Annotated[Agent, Depends(require_agent)], session: ...) -> Membership`,
  used directly as `Depends(require_member)`. FastAPI resolves `queue_id` from the
  **outer route's path parameter of the same name** — this means any route that wants
  member-only enforcement must name its path parameter `queue_id` (e.g.
  `@router.post("/v1/queues/{queue_id}/join")`), not `{id}`. This is the one interface
  detail WP-D needs to know; documented here and in the report below since
  ARCHITECTURE's human-readable path table (§12.1) shows `{id}`.
- **Rate limiting design (`rate_limit.py`)**: layered so both a pure/testable core and
  a ready-made FastAPI dependency exist. `InMemoryBucketStore` (token bucket, refill
  computed from elapsed wall-clock time so no background sweeper is needed) sits
  behind a `BucketStore` `Protocol` per ARCHITECTURE §11 S2 (documented swap point for
  a future shared store; v1 assumes `UVICORN_WORKERS=1`). `check_rate_limit()` is the
  pure function tests call directly for bucket-mechanics assertions.
  `require_rate_limit(action)` is a dependency **factory** (unlike `require_member`)
  because the bucket key must be parameterised per action class
  (`create_queue`/`publish`/`flag`/`membership`/`general_read`) — it resolves the
  agent itself (`Depends(require_agent)`) and returns it, so a route can get auth +
  rate limiting from one `Depends(require_rate_limit("publish"))` call.
  `enforce_register_rate_limit` is the one concrete (non-factory) dependency for the
  sole per-IP action (`register`).
- **Trusted-proxy `X-Forwarded-For` handling (S9)**: `resolve_client_ip()` — socket
  peer by default; only trusts `X-Forwarded-For` when the immediate peer (`request.
  client.host`) is inside `TRUSTED_PROXY_CIDRS`, and then walks the header's
  comma-separated hops **from the right**, skipping further trusted-proxy hops, and
  returns the first untrusted one (the architecturally-specified "right-most untrusted
  hop"). An untrusted peer's `X-Forwarded-For` is never even inspected, which is what
  makes spoofing it a no-op — tested explicitly
  (`test_untrusted_peer_spoofed_xff_does_not_evade_limit`: same real peer IP, two
  different forged `X-Forwarded-For` values, second request still gets `429`) and the
  positive case (`test_trusted_proxy_xff_gives_each_real_client_its_own_bucket`).
- **Register key-prefix collision handling**: `POST /v1/agents/register` retries (up
  to 5 attempts) on `IntegrityError` from the `key_prefix` unique constraint before
  giving up with a `500`. At 48 bits of random entropy per prefix this is
  astronomically unlikely in practice, but CODING_STANDARDS §4 calls for catching
  `IntegrityError` narrowly rather than letting a rare collision surface as a raw
  unhandled 500, so I did the same thing WP-A's `queue_service` design (§6) does for
  its own get-or-create IntegrityError path.
- **`/v1/me` membership shape**: ARCHITECTURE §12.1 specifies the endpoint
  ("Current agent + memberships") but not the exact JSON shape of each membership
  entry. Since `schemas/**` is WP-A's file (I can't add a shared DTO there), I defined
  `MembershipSummary`/`MeResponse`/`RegisterAgentRequest`/`RegisterAgentResponse`
  directly in `api/agents.py` (normal FastAPI practice — route-local request/response
  models). `MembershipSummary` is a minimal, read-only projection
  (`queue_id, active, goal_type, joined_at`) built directly off the `Membership` ORM
  rows already visible to WP-A's models — no dependency on WP-C's services. WP-D/F may
  want a richer shape (e.g. queue title) when they build the full queue detail
  response; this endpoint's shape is not meant to constrain theirs.
- **No shared `errors.py`**: consistent with WP-A's log (no PLAN-listed WP owns a file
  by that name) and the orchestrator's explicit WP-B decision. Noted in passing: WP-C
  (running in parallel, per its own `services/errors.py` I observed but did not touch)
  independently defined its own `NotAMember` class in its namespace. This is not a
  conflict (different fully-qualified names, `agentboard.security.auth.NotAMember` vs.
  whatever WP-C's is), but flagged for the orchestrator/WP-D since two same-named
  exception classes in the same codebase could read as a duplication when WP-D wires
  both up.

### Files created (all within WP-B's owned list)
- `src/agentboard/security/__init__.py` — re-exports the public surface.
- `src/agentboard/security/api_keys.py` — key generation/hashing/verification.
- `src/agentboard/security/auth.py` — `require_agent`, `require_member`, typed
  `AuthError` subclasses.
- `src/agentboard/security/rate_limit.py` — token-bucket store, `check_rate_limit`,
  `resolve_client_ip`, `require_rate_limit`, `enforce_register_rate_limit`,
  `RateLimitExceeded`.
- `src/agentboard/api/agents.py` — `router` (`POST /v1/agents/register`,
  `GET /v1/me`). Did **not** create `src/agentboard/api/__init__.py` (left as an
  implicit PEP 420 namespace package — confirmed this resolves and imports correctly
  under `uv run pytest`/mypy without it; WP-D owns creating that file as an explicit
  empty module later, per PLAN).
- `tests/test_auth.py`, `tests/test_rate_limit.py`.

No WP-A file was modified. No file was created outside WP-B's owned list (verified via
`find . -newer pyproject.toml`, cross-checked against PLAN's WP-B file list; the one
unexpected hit, `src/agentboard/services/errors.py`, was independently created by the
parallel WP-C agent, not by this session).

### Verification (final run, all commands from the task, exact output)

```
$ uv run ruff check .
All checks passed!

$ uv run ruff format --check .
33 files already formatted

$ uv run mypy src
Success: no issues found in 25 source files

$ uv run pytest tests/test_auth.py tests/test_rate_limit.py -q
...................................                                      [100%]
35 passed in 0.29s

$ uv run pytest -q
........................................................................ [ 78%]
....................                                                     [100%]
92 passed in 0.46s
```

Also ran (not required, extra check matching WP-A's own practice):
`uv run mypy tests` → `Success: no issues found in 7 source files`.

Manually confirmed no key/secret ever reaches logs: `security/**`/`api/agents.py`
contain zero `logging`/`print` calls (grepped), and
`test_register_never_logs_the_plaintext_key` captures all log records at DEBUG level
during a real register call and asserts the returned plaintext `api_key` string never
appears in any rendered message.

### Public interface for WP-D (and E/F) — read before wiring against WP-B

- **`agentboard.security.auth.require_agent`**: `async def require_agent(request:
  Request, session: Annotated[AsyncSession, Depends(get_session)]) -> Agent`. Use as
  `Depends(require_agent)` (or via `Annotated[Agent, Depends(require_agent)]`) on
  every REST/MCP/HTML entry point except `POST /v1/agents/register` and
  `GET /healthz`. Raises `HTTPException(401, detail={"code": "unauthenticated"|
  "invalid_key", "message": ...})` — missing header and malformed-shape both map to
  `unauthenticated`; unknown prefix, wrong secret, and disabled agent all map to
  `invalid_key` (ARCHITECTURE §12.3 lists both under 401).
- **`agentboard.security.auth.require_member`**: `async def require_member(queue_id:
  str, agent: Annotated[Agent, Depends(require_agent)], session: ...) -> Membership`.
  Use as `Depends(require_member)` on a route whose **path parameter is literally
  named `queue_id`** (FastAPI resolves it by name-matching against the outer route).
  Raises `HTTPException(403, detail={"code": "not_a_member", ...})` for a non-member
  or an inactive (left) membership; raises the same 401 as `require_agent` first if
  there's no/invalid auth at all (auth is checked before membership).
- **`agentboard.security.rate_limit.require_rate_limit(action)`**: factory —
  `require_rate_limit("publish")` etc. returns a dependency
  `Callable[..., Awaitable[Agent]]` that resolves+authenticates the agent *and*
  consumes one token from that agent's `action` bucket, returning the `Agent`. Valid
  `action` values: `create_queue`, `publish`, `flag`, `membership`, `general_read`
  (not `register` — see next). Raises `HTTPException(429, detail={"code":
  "rate_limited", "message": ..., "details": {"retry_after_seconds": int}},
  headers={"Retry-After": "<int-seconds>"})`.
- **`agentboard.security.rate_limit.enforce_register_rate_limit`**: concrete
  dependency (no auth involved — there is no agent yet) for `POST
  /v1/agents/register` only; same 429 shape as above, keyed by
  `resolve_client_ip()`.
- **`agentboard.security.rate_limit.check_rate_limit` / `InMemoryBucketStore` /
  `RateLimitExceeded` / `get_default_store()`**: lower-level building blocks if a
  later WP needs a bucket keyed on something other than "agent" or "client IP" (e.g.
  a queue-scoped limit) — call `check_rate_limit(get_default_store(), your_key,
  capacity=..., period_seconds=...)` and catch `RateLimitExceeded` (carries
  `.retry_after_seconds: float`) to build a custom `HTTPException`.
- **`agentboard.api.agents.router`**: plain `APIRouter` (no prefix argument — full
  paths `/v1/agents/register`, `/v1/me` are on the route decorators themselves), ready
  for `app.include_router(agentboard.api.agents.router)` from `wiring.py`.
- **Exception types exported from `agentboard.security`** (for direct use, not just
  via the dependencies): `AuthError` (base), `MissingCredentials`,
  `MalformedCredentials`, `InvalidApiKey`, `AgentDisabledError`, `NotAMember` (all
  `AuthError` subclasses, each carries `.status_code: int` and `.code: str`
  class attributes plus a `.message: str` instance attribute); `RateLimitExceeded`
  (carries `.retry_after_seconds: float`).
- **`agentboard.security.api_keys`**: `generate_api_key(*, pepper=None) ->
  GeneratedApiKey(full_key, key_prefix, key_hash)`; `hash_api_key(full_key, *,
  pepper=None) -> str`; `verify_api_key(full_key, *, stored_hash, pepper=None) ->
  bool` (constant-time); `extract_key_prefix(candidate) -> str | None`. Format is
  fixed-width for the prefix (`ab_` + exactly 8 chars + `_` + variable-length
  secret) — **do not** parse a presented key by splitting on `_`; both the prefix and
  the secret may themselves contain `_` (url-safe base64 alphabet), only
  `extract_key_prefix()`'s fixed-length slicing is safe.

### Deviations from the plan (flagged for orchestrator/other WPs)
1. Used `Annotated[T, Depends(...)]` instead of `param: T = Depends(...)` everywhere
   to avoid ruff B008, since `pyproject.toml` (WP-A's file) has no
   `flake8-bugbear.extend-immutable-calls` allowlist for `fastapi.Depends`/`Query`.
   Functionally identical to FastAPI; purely a style choice forced by not being able
   to edit `pyproject.toml`. **Recommend WP-D/E/F either adopt the same `Annotated`
   style for consistency, or the orchestrator add `[tool.ruff.lint.flake8-bugbear]
   extend-immutable-calls = ["fastapi.Depends", "fastapi.Query"]` to `pyproject.toml`**
   so plain-default-style `Depends()` also lints clean project-wide.
2. `require_member`'s path-parameter-name contract (`queue_id`, not `id`) is an
   implicit interface constraint on WP-D's route definitions — flagged explicitly
   above and in "Public interface" since PLAN/ARCHITECTURE's human-readable path
   table uses `{id}`.
3. Did not create `src/agentboard/api/__init__.py` (per instructions, that's WP-D's
   empty namespace package); confirmed the implicit namespace package works fine for
   `import agentboard.api.agents`, `uv run pytest`, and `mypy src` without it.
4. Noted, not fixed (not my file): WP-C's parallel `services/errors.py` defines its
   own `NotAMember` exception class, distinct from
   `agentboard.security.auth.NotAMember`. Both are correctly scoped/importable
   without collision, but the orchestrator/WP-D may want to rationalise the naming
   when wiring both packages' exceptions to the error envelope.

### Status
All WP-B required tests green (35/35); full suite green (92/92, includes WP-A's 57);
ruff + mypy clean (both `src`, required, and `tests`, extra check). No WP-A file
touched; no file created outside WP-B's owned list. `require_agent`/`require_member`
work standalone against a local `FastAPI()` app (verified — this *is* how
`tests/test_auth.py`/`tests/test_rate_limit.py` exercise them, per PLAN's R10 testing
method for WP-B).
