# P2B2b separate bounded plan review

2026-10-30. VERDICT: **APPROVE** for implementation of the exact plan below. STATUS: DONE. No required plan corrections. This is plan approval, not finished-code, database, SDK flow, native-client or public endpoint acceptance.

## Identity, binding and scope

- Parent explicitly selected `gpt-6-astra` through the supported delegation tool, per supplied dispatch evidence. Independent runtime identity is unavailable to this reviewer; no attestation invented and no additional identity gate imposed. Separate reviewer role; not the planner. No children spawned or concurrent agent work initiated.
- Reviewed `docs/collective/PLAN_P2B2b_oauth.md`, SHA-256 `c6d46ea2ac08d64ef7f892030e465c3613e8f816282a07a5e6fed76112818c08`.
- Planner log `agent-logs/planner-collective-p2b2b.md`, SHA-256 `ef19a64431b01c11d80e8698c347bf8b6a697ec09d329c853199dba1fe1e34f8`.
- Source HEAD verified `ccca0ca36e85c20964fa80c85d09dd74f2138e3e`. Approval expires on substantive plan changes; return revisions for independent review.
- Implementation remains two new source modules, one new test module, plus the explicitly named capability/status documents and coder log. No migration, mounted route, provider stub, app/settings/lifespan edit, public DCR or native compatibility claim.
- Read AGENTS and applied installed gstack `/plan-eng-review` framework: scope challenge, architecture, code quality, tests, performance and dependency reality checks. User's bounded assignment overrides global startup/telemetry/write helpers, external research and interactive scope expansion. No healthy/degraded installation status inferred from an unrun startup helper.

## Source evidence and orientation

Ran `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query OAuthClient --budget 1200` from `/private/tmp/p2b2-close-query-1dzbhx4v` before raw source grep. It returned no matching nodes; fell back to the plan's known paths and targeted source searches. Graph report is dated 2026-10-30, built from `833af335`, behind current HEAD. Graph is a stale navigation snapshot; source wins. No graph writes. Graph stale after this log addition as well.

Read current `auth/oauth_clients.py`, `models/oauth.py`, relevant `db.py` naming/engine configuration, API-key exception/duplicate classification precedent, existing client tests and isolated-auth fixtures. Read installed SDK `mcp/shared/auth.py`, `server/auth/handlers/register.py`, and provider signatures/errors. Local installed package version probe reports MCP 2.3.0. Memory keyword lookup returned no relevant entries; no memory-derived facts used.

## Architecture and scope challenge

No blocking issues found; scope accepted as written. Existing converters already detach JSON, reject secrets/private JWK material and require lossless SDK readback. They deliberately accept historical metadata broader than new registration policy. Keeping admission policy separate avoids breaking existing records/converter callers. The existing table supplies primary-key uniqueness, nonempty ID, JSON metadata and UTC creation time; no extra schema is needed.

Compared the proposed session-factory-owning registry with a caller-owned-session helper or full SDK provider. Caller-owned transactions would let callers report registration before commit and duplicate cleanup/error policy. A full provider introduces unbuilt consent/code/token contracts. The chosen two-method registry owns transaction completion and sanitization behind the smaller useful interface; `client_info.py` owns registration policy reused on write/read, while existing converters continue owning representation. No necessary architecture expansion, duplicate state owner or additional abstraction identified.

Actual SDK calls match `get_client(client_id)` and `register_client(client_info)`. The installed handler creates ID/issuance time, defaults omitted auth to `client_secret_post`, mints a secret and calls persistence; explicit `none` avoids secret issuance. The plan correctly rejects confidential output at the registry boundary and uses a test-only adapter, not a false full-provider implementation. Later provider delegation is explicitly future work, so no current production callers need migration.

Registration intent grants no user authority or consent. Descriptive URLs remain inert and untrusted. HTTPS callback syntax is not fetch safety or callback ownership; HTTP is narrowly limited to serialized literal loopback with fixed ports. Rejecting custom schemes and variable ports is compatible with the stated limited scope, not native-client acceptance. SDK normalization limits are explicitly acknowledged.

## Code quality and error handling

No blocking issues found. Reuse immutable insertion/lookup of existing public metadata; no upsert or repair on read. Exact public method, grant, response, scope, issuer and key policy is specified, with fixed errors and no secret storage. Input and returned metadata are detached before asynchronous storage use. Corrupt or incompatible rows are unknown clients; database faults remain distinct unavailable errors.

The named PostgreSQL constraint follows the actual `pk_%(table_name)s` naming convention. Existing API-key code demonstrates that asyncpg constraint diagnostics can be on `orig.__cause__`; implement the planned exact SQLSTATE/constraint classification across that wrapper, without exposing its contents. SQLite classification must remain exact and unrelated integrity failures must not be treated as duplicates. Raising outside exception handlers is necessary to clear context as specified, not merely `from None`.

Implementation-review watch points, already within the plan's contracts: preserve sanitization for encoding/parser/conversion failures and for cleanup failures; cover transaction entry as well as execute/commit/rollback/close; do not swallow cancellation. Successful commit followed by close failure or lost commit acknowledgement can leave a durable row while reporting unavailable. The plan's no-success-before-commit rule does not promise that every unavailable error proves no row exists. Do not add blind retries or compensation deletion; verify the stored outcome where a test simulates post-commit failure. No plan amendment or new feature is required for these checks.

## Tests and dependency reality

No blocking coverage gap in the proposed matrix. `isolated_auth_engine` is already parametrized for file-backed SQLite and private-schema PostgreSQL; existing OAuth tests migrate it before use. This supports real independent-session uniqueness races without changing fixtures or migration head. Planned sequential/racing duplicates, winner preservation and recovery after rejection test the actual contract on both dialects.

Policy tests cover auth/grants/response/scope/application/issuer/secret/key rejection, redirect syntax and SDK normalization, count/UTF-8 limits, no mutation, incompatible/corrupt reads and bound IDs. Fault injection covers failures and cancellation; canary checks must inspect repr, cause/context and logs. Actual SDK handler fixture covers public 201, confidential default rejection, invalid scope/redirect and no persisted secret. SDK handler validation errors occurring before registry entry may include request details; approval only covers registry sanitization and does not authorize mounting that handler or claim whole-handler error sanitization.

Both-dialect focused/full runs, zero PostgreSQL skips, coverage threshold, static checks, unchanged converter/migration/boundary tests and canonical U2 are acceptance work for the coder, not evidence produced here. Existing PostgreSQL fixture constructs its private-schema engine directly without `hide_parameters=True`; registry sanitization tests must therefore stand on their own rather than relying on that flag. No fixture edit is required by this review.

Historical 619 passes/95.53% and U2 receipts remain attributed planner/parent history, not independently rerun or upgraded by this approval. The described cached PG17 harness respects owned exact CID/label, loopback port, no pull, isolated credentials and bounded cleanup. Reviewer did not launch it or access any real database.

## Performance and deferred contracts

No blocking issue for an unmounted internal service. Fixed ID/metadata/redirect bounds, PK reads and one insertion avoid scans, network work and process-global locks. Aggregate quotas, request-body limits, rate/admission controls and total storage growth are explicit prerequisites before public mounting. Post-conversion size checking is not an ingress memory/CPU bound for arbitrary public requests; this approval makes no such claim. No quota infrastructure or whole-OAuth expansion belongs in this slice.

## Completion

Wrote only this reviewer log. No source/plan edits, staging, commits, branches, servers, provider configuration, network/install operations, database runs, graph updates or prohibited file access. Initial checkout had the five Figma inputs plus the plan/planner log untracked; preserved them. No implementation tests executed because this is a finite source-based plan review. No independent outside review or runtime model attestation claimed. Next action is implementation from the hash-bound approved plan, followed by required verification and separate finished-work review.
