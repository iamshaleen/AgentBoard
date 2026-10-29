# P2A review-fix implementation

2026-10-29. **IMPLEMENTED; FINAL OFFLINE ACCEPTANCE PASSED. Separate finished-work review and live callback pending.**
Explicit original dispatch/role: gpt-6.1-sol. Exact runtime model independently unverified;
no subagents or parallel agent tasks. User authorizes sequential tasks 2-13 of
`docs/collective/PLAN_P2A_review_fixes.md`; task 14 belongs to parent after clean independent review.
Fresh independent Astra approval: `agent-logs/plan-reviewer-collective-p2a-fixes-r2.md`,
APPROVE, reviewed SHA256 `08e4e0267739fdc3c4303547119b2a72e569810f40ec6f2d87c85ff8a6da4e59`.
Verified that hash before edits. r1 is not used as approval.

## Workflow and boundaries

Using gstack `/investigate` for reproduced defects (source trace, hypothesis, regression, repair),
Supabase security skill and gstack `/browse` for official REST contracts; `/qa-only` and
`/document-release` reserved for final verification/status synchronization. Known target files and
prior source orientation suffice; no Graphify query/refresh/write. Graph stale for changes.
Never access CLAUDE.md or PROJECTCLAUDE.md; no branch/commit/push/PR, hosted mutation, real env
file/key, app server startup, or unrelated P1/Figma edits. Broad startup/global registry helpers
are omitted to preserve these boundaries. Snapshotted existing files before implementation at
`/private/tmp/collective-p2a-fixes/before.json` with forbidden/local env files excluded.

## Incremental evidence

- Initial expected-contract regressions (product unchanged):
  `UV_CACHE_DIR=/private/tmp/collective-p2-uv uv run --frozen pytest tests_collective/test_logging.py tests_collective/test_sessions.py tests_collective/test_supabase_auth.py tests_collective/test_config.py -q -k 'retained_key or pending_ttl_rejects or rendered_header or real_httpcore or independently_malformed or malformed_confirmation'`
  **15 failed, 8 passed, 82 deselected, 0.31s**. Exact output:
  `/private/tmp/collective-p2a-fixes/red.txt`.
- Root causes confirmed by source and failures: rendered bytes/pair headers bypass colon redaction;
  status_code over-redacted; only encryption key 0 read; upper TTL 900; bool expiry/empty or malformed
  exchange user accepted; malformed confirmation accepted; unhashable provider crashes validation.
- After narrow repairs, same command: **23 passed, 82 deselected, 0.18s**. Exact output:
  `/private/tmp/collective-p2a-fixes/green-targets.txt`. This is focused evidence, NOT final acceptance.
- Product repairs currently limited to `src/agents_collective/logging.py`, `auth/sessions.py`,
  `auth/supabase.py`, `config.py`. First-key writes/all-key reads use MultiFernet; consumption/expiry
  order retained. Logging suppresses low-level HTTPcore traces at handler boundary and conservatively
  omits rendered complex sensitive headers; structured header pairs/maps and numeric safe status treated
  explicitly. Response validator keeps authenticated /user authoritative, optional fields tolerated.
- F5 tests added first so far: actual expiry boundaries, invalid binding/key rotation/replay,
  disabled-after-issuance/token-kind rejection, isolated SQLite/PG cap writers, conservative pending
  counts, cleanup >100 batch/live preservation and coordinated consume/cleanup both orders.
  These cases were awaiting execution at that checkpoint; they now pass in final acceptance below.

## F4 official contract check

Read public docs via Supabase search_docs and official source via gstack headless browser.
Browser sandbox localhost EPERM required authorized escalation; no product app started.
Official Auth repository master observed commit
`fcc491d6d7665718b62f50598d723fde1e9b6c4a`, committer date 2026-10-28T23:22:46Z.
Inspected `openapi.yaml` AccessTokenResponseSchema/UserSchema, `internal/api/token.go`
(PKCE JSON params and alias), `internal/models/user.go` and pinned `internal/tokens/service.go`.
Sources: https://github.com/supabase/auth/blob/fcc491d6d7665718b62f50598d723fde1e9b6c4a/openapi.yaml
and same commit's `internal/tokens/service.go`, `internal/models/user.go`.
Serializer emits access_token/token_type/expires_in/refresh_token/user; user id is UUID and
is_anonymous boolean has no omitempty; email_confirmed_at is time.Time pointer/omitempty (absent
for unconfirmed users rejected by P2A policy). Provider access/refresh tokens are omitempty.
No requirement added for expires_at, SDK-only expiry fields, provider tokens or exchange identities.
No unsigned JWT authorization. RFC3339 fractions and timezone offsets remain valid.
OpenAPI lacks exhaustive required declarations; actual serializers plus PKCE semantics establish
this success-path contract. No conflict requiring an amendment found.
Changelog read 2026-10-29; relevant October 12 CBC TLS notice read in full: removal earliest Nov 10,
modern verified TLS retained. No TLS bypass/cipher downgrade. A guessed `internal/tokens/types.go`
was 404; actual `service.go` located via official directory listing. Browser cross-origin fetch was
blocked; native navigation succeeded. No live Supabase user request was made.

## Implementation checkpoints (historical sequence)

### Progress checkpoint: expanded regression implementation

- Session-focused file/PG run: **29 passed in 1.09s**, including controlled competing cap writers,
  >100 cleanup batches and consume/cleanup ordering. No additional session locking repair needed.
- Expanded auth/config/session/migration/app batch: **179 passed, 1 failed in 3.35s**. The one failure
  was a test-owned HTTPX cookie with an empty domain, which cannot be deleted by a real host-bound
  response. Corrected synthetic wrong-binding cookie to domain 127.0.0.1/path /; no product change
  or loosened assertion. Output `/private/tmp/collective-p2a-fixes/expanded-first.txt`.
- Added remaining approved expiry/disable/restart/tab/form/rotation/Origin cases, bound-PKCE fake
  provider failure and cross-browser/replay cases, actual route 429/bucket-before-DB assertions,
  real hostile .env discovery with a negative control and child pytest exercising autouse startup,
  actual settings-factory-before-PG query, SQLite/PG Audit-at-0001 preservation and real lifespan
  refusal at 0001, and cleanup cadence/issuance interleavings. These are included in the final passing batch.
- Ruff/formatter/mypy now pass after source/test typing and formatting corrections. Protocol-specific
  ASYNC109 exceptions are local to HTTPcore fake signatures; no weakened test gate. Added safe
  numeric-status positive and secret-string negative controls, %s/%r/mixed-case duplicate header
  representations, all required exchange fields missing/null/wrong-type, valid fractional/offset
  timestamps and optional extra/null fields. Final full-suite results follow below.
- First full suite after the expanded cases: **366 passed, zero skips, 94.71% coverage, 8.64s**.
  Output `/private/tmp/collective-p2a-fixes/full-first.txt`. Required re-upgrade cascade and actual
  startup-refusal resource-closure assertions were added afterward. That prior pass is retained
  but is not final-tree acceptance. A final full rerun passed below; no source behavior changed for these
  two test-strengthening additions.

## Final acceptance and stable handoff

**366 passed, zero skips, 94.71% Collective coverage, 8.21s** on Python 3.13.5, including the
last required re-upgrade FK cascade and real startup-refusal client/engine disposal assertions.
Exact final test command (executed by gstack QA evidence capture with 120-second timeout):

```sh
UV_CACHE_DIR=/private/tmp/collective-p2-uv COLLECTIVE_TEST_DATABASE_URL=postgresql+asyncpg://collective_test@127.0.0.1:55435/collective_test COVERAGE_FILE=/private/tmp/collective-p2a-fixes/.coverage uv run --frozen pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q -p no:cacheprovider
```

`/qa-only` functional scope: approved F1-F5 regression contracts, CLI migrations and static/U2
acceptance against owned synthetic state, no fixes during final verification. Captures 001-003
materialized verdict **pass**, no open captures. This is offline acceptance, not independent
finished-work review or live Auth verification. Captured command spans total 10,971 ms; session
elapsed unmeasured. Capture launch initially failed because its new output directory did not yet
exist; no tests ran in that attempt. Created the owned directory, then captured the actual run.

| Final check | Actual result |
|---|---|
| `uv run --frozen ruff check src/agents_collective tests_collective` | exit 0, all checks passed |
| `uv run --frozen ruff format --check src/agents_collective tests_collective` | exit 0, 53 files already formatted |
| `uv run --frozen mypy --cache-dir=/private/tmp/collective-p2a-fixes/mypy src/agents_collective tests_collective` | exit 0, 53 source files |
| Fresh SQLite `db-upgrade`, `db-check` | both exit 0, head 0002; command-scoped `COLLECTIVE_DATABASE_URL=sqlite+aiosqlite:////private/tmp/collective-p2a-fixes/fresh.sqlite` |
| Fresh PostgreSQL `db-upgrade`, `db-check` | both exit 0, head 0002; separate initially empty owned `collective_fixes_migrate` DB at the owned loopback endpoint |
| Migration command body | `uv run --frozen python -m agents_collective.admin db-upgrade` then same with `db-check` |
| Exact current production U2 | extracted ONLY the `U2 check` run body from `.github/workflows/ci.yml` to `/private/tmp/collective-p2a-fixes/u2-current-production.sh`; `sh` exited 0, empty stdout/stderr, U2_BASE unset |
| Protected source/lock invariant | `git diff --exit-code --stat -- pyproject.toml uv.lock src/agentboard tests examples README.md` exit 0, empty output |
| Post-documentation revalidation | exact same U2 body exits 0; accepted source/test bytes unchanged; all preexisting graph bytes unchanged; `.env.collective` absent |

Static/admin commands used `UV_CACHE_DIR=/private/tmp/collective-p2-uv`, `--frozen`, scrubbed ambient
COLLECTIVE_* values and finite subprocess timeouts. No dependency/runtime changes, so unrelated full
AgentBoard tests were not rerun. The production CI/U2 body was executed without changing its pins,
exceptions or historical P1 guard changes. No skips were introduced to pass PostgreSQL acceptance.

Evidence:

- [final full suite output](/private/tmp/collective-p2a-fixes/full-final.txt)
- [static/migration/U2 output](/private/tmp/collective-p2a-fixes/acceptance-final.txt)
- [freshness and post-doc U2](/private/tmp/collective-p2a-fixes/freshness-final.txt)
- [materialized QA evidence](/private/tmp/collective-p2a-fixes/final-qa/evidence.json)
- [checkpoint 002](/private/tmp/collective-p2a-fixes/final-qa/exploration-002.json)
- [checkpoint 003](/private/tmp/collective-p2a-fixes/final-qa/exploration-003.json)

Final source/test fingerprint (sorted Python path-to-SHA256 map):
`7262fb7f5e82b2aa0bd87883fbf75bd4d4cb8d59595be38e7635359f3bf521d5`.
Manifest: `/private/tmp/collective-p2a-fixes/accepted-source.json`. Source/tests have not changed
since the final suite. Only approved status documents/log changed afterward. No further tests or
opportunistic strengthening are planned by this agent.

## Exact paths changed by this implementation agent

Product repair paths:

- `src/agents_collective/logging.py`
- `src/agents_collective/auth/sessions.py`
- `src/agents_collective/auth/supabase.py`
- `src/agents_collective/config.py`

Required acceptance-test paths:

- `tests_collective/conftest.py` (owned per-test PG schema isolation; retains original guards)
- `tests_collective/test_app_edge.py`
- `tests_collective/test_config.py`
- `tests_collective/test_logging.py`
- `tests_collective/test_login.py`
- `tests_collective/test_migrations.py`
- `tests_collective/test_sessions.py`
- `tests_collective/test_supabase_auth.py`

Approved evidence/setup documentation paths:

- `docs/collective/PLAN_P2A_review_fixes.md` (status/actual approval receipt and execution handoff;
  approved numbered remedy contracts preserved)
- `docs/collective/PROGRESS.md`
- `docs/collective/WORKING_MEMORY.md`
- `docs/collective/PLAN_P2_supabase.md` (active status paragraph only)
- `docs/PLAN_agents_collective.md` (active header/Revision 12 P2A progress row only)
- `docs/collective/README.md` (pending TTL/key-ring/local handoff guidance)
- `agent-logs/coder-collective-p2a-review-fixes.md` (this log)

No other preexisting paths changed relative to the implementation-start snapshot. No model/migration,
app/login/rate/bucket/CSRF product redesign or dependency/configuration-file change was needed.
F5 tests prove existing guards where already correct; they do not pretend all missing tests were bugs.
The original P2A review log and both Astra receipts remain unchanged.

## Documentation synchronization and cleanup

Used `/document-release` proportionately for factual approved P2A documentation updates. Coverage:
TTL/key ring reference + how-to in Collective README; original architecture/approved plans preserve
the same auth boundary; status/evidence and pending-review/live gates updated in Progress/Memory
and plan headers. No routes/modules renamed, no architecture diagram drift requiring edits. Historical
269/270-pass and P1 counts remain dated history, not post-fix evidence. P1 CLOSED, P2 IN PROGRESS,
P2B gated. No broad docs rewrite, root README/AGENTS changes or global registry writes.

Owned Postgres 17 fixture `collective-p2a-fixes-pg17`, label `codex.owner=p2a-fixes`, exposed only at
127.0.0.1:55435. Checked ownership before graceful `docker stop`; --rm removed it. Exact-name inspect
confirmed `no such object`. Only test-generated schemas were dropped by fixtures; no other database
or container was touched. Temporary QA evidence/fresh SQLite files remain under the named /private/tmp
directory for the parent/reviewer. No real ignored local environment file or product app process exists
from this agent. Gstack browser tooling was used only for public official contract research.

## Actually pending

1. **Parent's independent separate finished-work review of this final snapshot.** This agent does not
   self-approve or call its own implementation review-clean. Any new required finding returns through
   the agreed Sol plan / separate Astra approval loop.
2. **Task 14, parent only after clean independent review:** private ignored local env wiring, owned
   app-server/browser smoke, and human Google credential/consent/callback handoff. No parent key was
   read or printed. **LIVE CALLBACK NOT VERIFIED.**

All assigned implementation/offline-verification/documentation tasks are complete; no API-schema
compatibility blocker or additional implementation work is pending with this agent. Requested model
provenance remains distinct from independently unexposed runtime identity. Graph stale; no graph writes.
