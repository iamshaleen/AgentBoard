# P2B2a: unexposed OAuthClient persistence foundation

2026-10-30. Revision 2 responding only to separate reviewer corrections R1–R3; NOT APPROVED. Separate GPT-6 Astra review must precede coding.
Requested planning role: GPT-6.1 Sol; runtime model identity is not independently exposed.
Framework: gstack /plan-eng-review (scope, architecture, quality, failure modes, tests,
performance). User overrides global stateful helpers, external research and agent spawning.
This document narrows PLAN_P2B_auth.md steps 9–13 to registration storage only.

## Scope and evidence

HEAD is cd72d3b. Read AGENTS.md; never read CLAUDE.md. Existing unrelated untracked
Figma plans/logs remain untouched. Installed mcp distribution is 2.3.0; source of truth is
`.venv/lib/python3.13/site-packages/mcp/shared/auth.py::OAuthClientInformationFull`,
not OAuthClientMetadata. Full accepts arbitrary string auth methods/grants/application types,
optional or empty redirects, issuer, issuance/expiry integers and inherited metadata including
contacts, URL fields, software fields and arbitrary JSON JWKS. Its before-validator drops
null/empty-string members. No SDK upgrade or wire-protocol policy is needed here.

Choose public-client registration records only: reject non-null client_secret before storage.
No confidential-client support is claimed. Preserving secrets losslessly would require a
separately specified encryption/readback boundary; hashing would not round-trip the SDK record.
Reject secret-shaped private JWKS key material rather than storing private credentials as metadata
(recursive JSON keys d, p, q, dp, dq, qi, oth, k). Public JWKS and other accepted SDK metadata
must round-trip. This conservative local storage restriction is not a registration endpoint rule.
No network fetches or interpretation of URLs/JWKS, no redirect matching or trust decision.

## Numbered implementation plan (sequential, only after Astra approval)

1. **Typed registration row:** new `src/agents_collective/models/oauth.py::OAuthClient`.
   Table `ac_oauth_clients`: `client_id` Text primary key, nonnull `client_metadata` JSON,
   nonnull `created_at` UTCDateTime with Python utcnow default. Name the payload
   client_metadata so it cannot collide with DeclarativeBase.metadata. SQL check
   `length(client_id) > 0`, named `client_id_nonempty` under existing naming convention.
   JSON uses `none_as_null=True`, so Python None violates NOT NULL on both dialects.
   No owner FK, client lifetime policy, tokens, family, consent, grants or registration quota.
   Client IDs need not be UUIDs; use Text to avoid inventing SDK length limits.
   Register/export OAuthClient in `src/agents_collective/models/__init__.py` only.
   No generic repr of payload; use default ORM repr and no debug logging.

2. **Pure SDK conversion, no persistence service:** new
   `src/agents_collective/auth/oauth_clients.py::{client_to_row,client_from_row,_validate_payload}`.
   `client_to_row(client: OAuthClientInformationFull) -> OAuthClient` produces a fresh JSON
   tree using SDK JSON-mode dumping, preserving all declared fields/defaults, not a hand-picked
   field allowlist. Store client_id only in the PK; remaining SDK fields in the JSON object.
   BEFORE any SDK JSON-mode dump or normalization, _validate_payload walks the original
   typed record's raw client.jwks tree and builds a detached copy. Permit only exact built-in
   NoneType, bool, int, finite float, str, list and dict with exact str keys. Reject set,
   tuple, bytes/bytearray, datetime, UUID, custom objects/subclasses, non-string keys and
   NaN/infinity without invoking custom coercion/serialization. Track active ancestor container
   identities to reject list/dict cycles; remove identities on exit so shared acyclic children
   remain valid and detach independently. Recursion-depth failures also become the same fixed
   sanitized ValueError; do not expose repr, payload, cause or context. Apply recursive private
   JWKS-key rejection during this walk. Do not apply primitive-only walking to legitimate SDK
   URL objects in declared URL fields. Reject empty IDs and non-null client_secret before dump.
   Only after raw JWKS validation may SDK JSON-mode dumping serialize declared SDK fields;
   validate/detach its resulting full JSON tree too. No coercive stringification, pickle, eval,
   YAML or dynamic imports. JSON encoding with allow_nan=False is an additional serialization
   check, never a substitute for the pre-dump raw-tree walk. Preserve SDK-emitted URL spelling.
   `client_from_row(row) -> OAuthClientInformationFull` requires object JSON, rejects an embedded
   client_id (PK is sole identity). BEFORE any SDK normalization, strictly walk/detach the
   entire raw row JSON using the same primitive/container/key/cycle rules; reject secrets and
   private JWKS keys, then combine the detached payload with PK and validate with the full SDK
   model. Apply identical no-secret/JSON restrictions on reads, not merely writes.
   Check dump equivalence after SDK validation; reject any input whose normalized SDK dump
   differs rather than silently losing empty-string/noncanonical values. Null/default fields
   emitted by SDK must pass when their reparsed dump is equal. Unknown raw payload fields are
   rejected because SDK would discard them. No promise to preserve fields the SDK already
   discarded before receiving the typed object, or model_fields_set/wire formatting.
   Raise fixed-message ValueError outside caught exception blocks (no raw payload/cause/context);
   never emit SDK ValidationError input values. Functions do not commit, open sessions, fetch
   URLs, log, authenticate or return principals. Caller owns transactions. No upsert/update API.
   No callers in app/provider/routes/CLI. Typed losslessness means full model_dump(mode='json')
   equality for every accepted SDK record, including after DB reload.

3. **Additive migration:** new
   `src/agents_collective/migrations/versions/0004_oauth_clients.py::{upgrade,downgrade}`.
   revision `0004`, down_revision `0003`, no branches/dependencies. Explicit create_table mirrors
   step 1 using sa.JSON(none_as_null=True), UTCDateTime, pk_ac_oauth_clients and
   ck_ac_oauth_clients_client_id_nonempty. Downgrade drops only ac_oauth_clients.
   Never rewrite 0001–0003 or touch data in existing tables; no seeded registrations.
   PK supplies the only lookup index; no speculative indexes or mutable JSON tracking.
   Raw SQL is not an SDK metadata validator; NOT NULL/PK/nonempty are DB guarantees, while
   shape/secret checks belong to conversion. This is dormant storage, not safe public DCR.

4. **Focused tests:** new `tests_collective/test_oauth_clients.py` using existing
   isolated_auth_engine (SQLite temporary file / PostgreSQL private disposable schema) and
   actual Alembic migrations. Name cases:
   `test_full_sdk_metadata_round_trip` (all inherited fields, issuer, issued/expiry ints,
   public JWKS nested data, Unicode, arbitrary auth/grant/application strings, URL empty path,
   multiple/empty/None redirects and defaults); `test_conversion_detaches_nested_json`;
   `test_rejects_secret_and_private_jwks`; `test_invalid_serialization_is_sanitized`
   (raw JWKS set, bytes/bytearray, datetime, UUID, tuple, custom object/subclass, non-string
   keys, NaN/infinity and list/dict cycles rejected BEFORE dumping; shared acyclic children
   accepted and detached; excessive recursion sanitized; legitimate declared SDK URLs accepted).
   Apply analogous malformed raw-row tree cases before SDK normalization, plus embedded identity,
   discarded unknown members and noncanonical values. Every conversion failure has a fixed
   message with synthetic payload absent from str/repr and no exception cause/context;
   `test_duplicate_and_nonempty_constraints`; `test_metadata_not_null`;
   `test_failed_transaction_and_rollback_preserve_original` (duplicate client ID fails without
   replacement, rollback then reload unchanged row; explicit rollback leaves no new row).
   Exercise raw constraints separately from conversion so tests prove both boundaries.
   For errors captured by pytest, test messages/returned exceptions, not pytest's own locals.
   Default ORM repr must not expose synthetic metadata. Sanitized-error acceptance is limited
   to conversion failures. Production build_engine_from_url and the SQLite fixture hide SQL
   parameters, but isolated_auth_engine's directly constructed PostgreSQL test engine does not;
   its owner engine does. No both-dialect fixture parameter-hiding claim. DB tests use synthetic
   metadata only; raw driver exceptions remain non-public. No fixture or engine edit is planned.

5. **Migration and dormant-boundary regression:** extend
   `tests_collective/test_migrations.py::test_0004_preserves_p2b1_state` patterned on
   test_0003_preserves_all_p2a_state_and_admission_singleton. Seed synthetic User, Identity,
   ConsoleSession, LoginPending, Audit, AuthAdmission AND ApiKey at 0003; snapshot all columns;
   upgrade0004, insert/reload client, downgrade0003, re-upgrade0004. Existing rows identical
   at each boundary; only client table/data disappear on downgrade. Verify head0004, single
   head, repeat upgrade idempotence, schema drift empty and constraint name parity in both
   dialects. Reuse _drift/alembic_config, transaction connection and fixture cleanup patterns.
   In `tests_collective/test_app_edge.py::test_oauth_storage_adds_no_public_surface` use existing
   synthetic app/lifespan fixtures after migration; compare against a fixed pre-change route/method
   inventory (never two post-change apps) and assert OAuth,
   discovery and MCP paths remain absent (including /authorize, /token, /register, /oauth/consent,
   /mcp and both well-known metadata paths). Exercise HTTP responses as appropriate to existing
   error/security middleware, not fabricated successful OAuth. No changes to app.py.
   Run existing import-boundary and subprocess tests. If a hardcoded old-head assertion in these
   named test files fails, update only the assertion representing current head; keep historical
   revision tests at their original revisions. Any other required caller/file change returns
   to Astra as an amendment; do not sweep unrelated files.

6. **Status and agent receipts:** coder updates `docs/collective/PROGRESS.md` top status /
   immediate next step and `docs/collective/WORKING_MEMORY.md` current-step/evidence section
   with exact commands/results and explicit partial capability. Do not overwrite historical
   receipts. Status: P2B2a client persistence only; P2 in progress; AS/provider/routes/consent,
   refresh/token families and MCP remain unimplemented; graph stale. No live migration or
   server restart: running process/database stays at its existing revision until separately
   authorized handoff; a fresh startup against0003 will correctly reject new head0004.
   Receipts: existing `agent-logs/planner-collective-p2b2.md`, separate Astra
   `agent-logs/plan-reviewer-collective-p2b2.md`, coder `agent-logs/coder-collective-p2b2.md`,
   finished-work Sol reviewer `agent-logs/reviewer-collective-p2b2.md`. Each records actual model
   attribution/limitations, skill, graph query/fallback, hashes and graph stale. Coding brief
   names gstack /qa and finished review /review; Luna coders additionally load ponytail.
   No concurrent correlated agents. This planning turn writes only the plan and planner log.

## Test commands and availability

Planner inspected source only; no test execution or PostgreSQL availability claim. Docker binary
exists, server availability/ownership unverified. Coder may use an already authorized disposable
PostgreSQL URL only, with ownership established without printing credentials. Existing fixture
reads COLLECTIVE_TEST_DATABASE_URL; never derive it from private app configuration. If unavailable,
report PG NOT RUN and retain the acceptance gap, without claiming both-dialect validation.
Use only the existing .venv interpreter/modules below. Missing executable/module means NOT RUN,
not permission to install or repair the environment. No uv environment synchronization, network,
interpreter download, dependency/lockfile changes, image pull, spend, live DB probe or global
helper startup authorized.

```sh
.venv/bin/python -B -m pytest tests_collective/test_oauth_clients.py tests_collective/test_migrations.py tests_collective/test_app_edge.py tests_collective/test_import_boundary.py tests_collective/test_boundary_subprocess.py -q
.venv/bin/python -B -m ruff check .
.venv/bin/python -B -m ruff format --check .
.venv/bin/python -B -m mypy src tests examples tests_collective
.venv/bin/python -B -m pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q
```

Run focused command first with COLLECTIVE_TEST_DATABASE_URL unset (SQLite + explicit PG skips),
then repeat focused and full Collective commands with the owned disposable PostgreSQL URL set
through the existing approved environment. Record dialect-specific counts/skips, all zero skips
required for PG acceptance. Do not treat SQLite PG skips as a pass for PostgreSQL. No need to
rerun frozen AgentBoard suite merely for these additive files; U2 and import regressions protect
its unchanged boundary. Broaden only for a demonstrated regression or reviewer requirement.

## U2 policy disposition for Astra

Canonical U2 remains main plan §0 / CI, default frozen base9f1069e, graph-plan pin66aa0fe and
unchanged untracked guard. Actual read-only `git diff --exit-code --stat d18b628 -- AGENTS.md`
returned1 (20 changed lines) because authorized cd72d3b changed model-role instructions.
Report that expected legacy-pin failure separately from product-boundary results; never call
canonical U2 green or change U2_BASE to HEAD. Execute canonical full U2 and record output at
verification. Recommended bounded disposition now: retain old command and explicitly report its
known failure; no CI/main-plan edits in this slice. Optional later Astra-approved amendment may
replace ONLY d18b628 -> cd72d3b in CI's AGENTS comparison and main plan's matching command /
explanatory pin; preserve product base, graph pin, every protected path/exclude and untracked
check, verify plan/CI parity and existing negative controls. That amendment is not coding authority
from this plan. No product freeze exceptions are proposed.

## Failure modes and readiness

- Duplicate registration: PK failure, caller rollback, original metadata unchanged.
- Malformed/secret-bearing/unstable metadata: fixed generic conversion error, no silent loss.
- Upgrade/downgrade: synthetic preservation proof; rollback deliberately removes only new table.
- Installed SDK drift: frozen dependencies and dump-equivalence tests fail explicitly.
- Performance: one PK lookup/insert and detached JSON conversion; no HTTP request path or benchmark.

Astra must review public-only restriction, JSON conversion safety and exact migration/test scope.
Planner has not self-approved or implemented anything. Acceptance is tested dormant client storage,
not completed parent steps9–13. Remaining token/security design is intentionally deferred.
