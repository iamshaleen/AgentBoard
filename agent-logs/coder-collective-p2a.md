# P2A implementation and offline verification

Date: 2026-10-29  
Scope: Astra-approved `docs/collective/PLAN_P2_supabase.md` Revision 2, P2A only.  
Implementation model requested by parent: GPT-6 Luna (`gpt-6-luna`). The runtime does not expose an independently verifiable model identity. No subagents were used.

## Result

P2A implementation is at a handoff point; the final full acceptance rerun is pending because a plan-mandated production cookie-flags test was added after the last full suite. The previous full run passed 269 tests with zero skips and 93.43% coverage before that test addition. Latest focused route tests pass (5 passed), and Ruff, format check, and mypy pass on the current tree. No live Supabase key was installed, no app server was started, and no real Google login was attempted. The live callback remains unverified and requires the parent’s later ignored local environment wiring and human sign-in. P2B was not started.

## Changes

- Settings validate a fixed public origin and hosted Supabase project origin; require paired Supabase URL/publishable key, valid Fernet and pepper for configured login, strict production requirements, and bounded session/pending/rate values.
- Added `User`, `Identity`, `ConsoleSession`, `LoginPending`, and locked singleton `AuthAdmission` models plus migration `0002_hosted_login` with constraints, indexes, seed row, and child-first downgrade.
- Added a fixed-origin HTTPX Supabase Auth adapter with Google-only PKCE, lowercase `s256`, strict exchange and verified-user response validation, TLS, timeout, `trust_env=False`, redirect refusal, and 64 KiB response cap.
- Added one-use browser-bound pending flows, encrypted PKCE verifier, atomic consume, race-safe identity upsert, hashed opaque local sessions, expiry/revocation, caps and bounded cleanup, allowed-principal enforcement, reconstructed session-bound CSRF, exact Origin checks, and per-IP login/callback limiting.
- Added `/` → `/login`, login/callback, `/auth/me`, and CSRF-protected POST logout routes with fixed local redirect, strict cookies, no-store/no-referrer/CSP, and no provider-token disclosure. Wired app lifecycle and close of owned HTTP client.
- Extended callback/query and sensitive-header/structured-log redaction, including actual HTTPX error paths.
- Added adversarial/unit/integration coverage across auth adapter, route flows, models, migrations, configuration, sessions/races, CSRF, rate limits, and logging. Test fixtures disable env-file/ambient auth bleed, preserve `COLLECTIVE_TEST_DATABASE_URL`, seed the admission row for metadata fixtures, and deny unconfigured outbound Auth requests.
- Updated Collective setup/architecture/progress/memory and Revision 12 plan status. Updated `.env.collective.example` to Supabase placeholders and current P2A setting names; `.env.collective` remains absent and ignored.

## Verification evidence

Commands run in the repaired Python 3.13.5 frozen environment (`UV_CACHE_DIR=/private/tmp/collective-p2-uv`; no lockfile update):

- `uv run ruff check src/agents_collective tests_collective` — pass.
- `uv run ruff format --check src/agents_collective tests_collective` — pass, 53 files already formatted.
- `uv run mypy src/agents_collective tests_collective` — pass, 53 source files.
- `COLLECTIVE_TEST_DATABASE_URL=postgresql+asyncpg://collective_test@127.0.0.1:55433/collective_test uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q` — **269 passed in 5.24s, zero skips, 93.43% coverage**. The endpoint was an owned disposable PostgreSQL 17 container `collective-p2a-pg17-codex` on loopback port 55433. An initial sandboxed attempt got OS `PermissionError` for loopback; rerun with authorized local-test escalation passed in full.
- Fresh SQLite: command-scoped `COLLECTIVE_DATABASE_URL=sqlite+aiosqlite:////private/tmp/collective-p2a-fresh.sqlite` `db-upgrade`, then `db-check` — upgraded to `0002`; check at head `0002`.
- Fresh PostgreSQL 17 database `collective_migrate_test` inside the same owned container: command-scoped `COLLECTIVE_DATABASE_URL=postgresql+asyncpg://collective_test@127.0.0.1:55433/collective_migrate_test` `db-upgrade`, then `db-check` — upgraded to `0002`; check at head `0002`.
- Parent independently reports `sh /private/tmp/p1-u2-production.sh` exit 0 and `git diff --stat -- pyproject.toml uv.lock src/agentboard tests examples README.md` empty. This is parent-supplied evidence; not rerun by this coder. No source/dependency changes to AgentBoard or dependency lock were made in P2A.
- `git check-ignore .env.collective` — reports `.env.collective`; no such local file was created or read.

Latest post-suite change: added explicit production cookie-name and flag assertions for `__Host-`, Secure, HttpOnly, Path, SameSite, no Domain, and clearing. Latest command `uv run pytest tests_collective/test_login.py -q` — **5 passed in 0.29s**. Latest static command sequence (`ruff check`, `ruff format --check`, `mypy`) — all pass. The full suite has not been rerun after this test addition; the prior 269-pass result is evidence for the immediately preceding tree only, not final-tree acceptance.

During verification, the first sandboxed PG run established the SQLite subset and 93.43% coverage but failed the nine PG-marked tests at the loopback permission boundary. The authorized rerun passed all 269 tests with zero skips. Ruff caught one long test declaration and mypy caught one logging handler annotation/variable issue; both were fixed before the passing final checks.

## Process and boundaries

- Read the approved P2 plan, separate Astra approval log, repository `AGENTS.md` and Supabase skill. The explicit repository prohibition on `CLAUDE.md` was observed; it was not read or modified.
- Used gstack `/investigate` for the real test-discovered falsey-injected-store issue (`store or default` discarded an intentionally empty store); corrected to an explicit `is not None` selection and verified with focused and full suite runs. Used `/document-release` proportionately for factual progress/setup docs. No stale/degraded gstack startup was reported.
- No graphify query was used because the implementation targets and callers were explicitly enumerated in the approved plan. No graph write/update was run. Graphify artifacts already present as user/runner changes were left untouched; source changes mean the graph snapshot is stale pending its authorized graphify runner.
- No `pyproject.toml` or `uv.lock` edits, dependency additions, hosted settings changes, secret/token output, branch/commit/push, app startup, or human interaction.

## Review and remaining gates

The implementation is ready for inspection, but the parent requested the stable snapshot before final suite rerun. Remaining gates: rerun full SQLite/PostgreSQL acceptance after the last test change; separate finished-work review and findings (if any); parent-provided ignored local environment wiring; owned app startup and local health/login route verification; and human Google sign-in/callback confirmation. Until that happens, **FULL ACCEPTANCE RERUN PENDING; LIVE CALLBACK NOT VERIFIED**. P2B remains gated.
