# P2B2a separate plan review

2026-10-30. Verdict: **REQUIRED CORRECTIONS**. No coding approval.

Reviewed only `docs/collective/PLAN_P2B2_oauth.md`, SHA-256
`485ba31f15fa4eb121f26e2b23b20f94e67804d189ec54b49345298ef5fe721d`,
and its planner receipt `agent-logs/planner-collective-p2b2.md` against bounded local source.
HEAD: `cd72d3b`. This verdict binds that exact plan, not the parent roadmap or future revisions.

## Role, framework and constraints

Requested role: separate GPT-6 Astra (`gpt-6-astra`) plan reviewer. This session has no
independently verifiable runtime model identifier or model-selection control; it cannot
attest that Astra executed this review. No subagents spawned. This receipt must not be
represented as verified Astra approval or as satisfying that model-specific gate.

Used installed Codex gstack `/plan-eng-review` framework: architecture, code quality,
tests, performance and failure modes. Read AGENTS.md. User's explicit bounded review
overrides stateful startup/telemetry/brain helpers, external research, outside-agent
challenge, plan edits and auxiliary artifacts. None were run/written. No CLAUDE.md
reads, private configuration/DB access, provider changes, server restart, dependency
installation, network requests, global stateful helper execution, branch or commit.
Only this reviewer log is written.

Graphify orientation preceded raw repository searches:
`<repo graphify-out/.graphify_python> -m graphify query 'oauth' --budget 1800`,
cwd `/private/tmp/agents-rules-query-408mfmbb`. It found 33 primarily historical/doc
nodes in a 13,861-node graph; useful for the OAuth/bearer boundary, insufficient for
current implementation. Fell back to named plan/source/SDK/test files. Repository
report header is dated 2026-10-30, built from `833af335`; manifest is per-file metadata,
not proof of current HEAD coverage. No repository graph writes. Graph stale after
this log; no refresh authorized. Memory registry search returned no relevant hits;
no historical memory claims used.

## Architecture review

The selected boundary is appropriate: dormant public-client registration metadata,
one ORM table plus pure conversions, no runtime caller. Data flow:

`SDK record -> validation/detachment -> ORM row -> caller transaction -> DB`
`DB row -> validation/detachment -> full SDK record`

Existing model registration, UTCDateTime, naming convention, Alembic connection
helpers and isolated dialect fixtures provide the needed foundations. Alternative
shape considered: a repository service owning sessions plus registration policy.
Reject it for this slice: it adds transaction ownership and premature policy/API
surface. The chosen two conversion functions keep serialization policy together;
ORM/migration duplication is necessary and covered by drift/constraint checks.
No new shared-service extraction or package dependency is justified.

Public-only here means no persisted client secret/private JWKS, not proof that an
arbitrary token_endpoint_auth_method is a usable public-client authentication method.
The plan correctly defers interpretation until a future provider boundary. Rejecting
non-null client_secret and recursive private-key members, while preserving declared
SDK fields, is suitable for this dormant scope. It must not be advertised as DCR,
OAuth authorization, token validation, or completed parent steps 9–13.

Migration 0004 -> 0003 is correctly additive; explicit names must use existing
`op.f` conventions to avoid double-prefixing check names. Dropping only the new
table on downgrade and preserving all seven existing model categories is sound.
Model import registration alone adds no route/provider. Startup refusal against an
old revision is an acknowledged deployment consequence, not authorization to migrate
the running DB. No architecture blocker beyond the conversion clarification below.

## Code quality and required corrections

### R1 — Specify validation before SDK serialization can coerce JWKS (high confidence)

Plan step 2, lines 42–53, says both JSON-mode dumping and “validate a detached copy
first,” but does not explicitly identify the pre-dump value being validated. Its
JSON encoding and dump-equivalence checks cannot detect coercion already performed
by Pydantic. Installed/locked mcp is 2.3.0; `OAuthClientInformationFull.jwks` is Any.
A bounded `.venv/bin/python -B` probe on synthetic records confirmed:

- `{'keys': {1, 2}}` becomes `{'keys': [1, 2]}`.
- `{'note': b'hello'}` becomes `{'note': 'hello'}`.
- A datetime value becomes an ISO string.
- `{1: 'value'}` becomes `{'1': 'value'}`.

Every resulting dump reparses to an identical JSON-mode dump. These inputs therefore
evade an implementation that validates only after dumping, despite the promised
non-JSON rejection/no coercive stringification contract.

Required plan correction, within existing step 2 and test file: explicitly walk
the original typed record's `jwks` value before any JSON-mode serialization, allowing
only JSON primitives, finite numbers, lists and string-keyed objects; reject other
types/non-string keys and cycles with the fixed sanitized ValueError. Validate raw
row JSON before SDK normalization too. Do not apply this primitive restriction to
legitimate SDK URL objects in declared URL fields. Preserve the existing detached
copy, secret checks and post-validation dump-equivalence requirements. Add set,
bytes, datetime, non-string-key and cyclic JWKS cases to the proposed invalid-input
test, with exception cause/context sanitization. This clarifies the already intended
contract; no new endpoint policy or source file is needed.

Disposition: required before approval; planner must revise, then separate review.

### R2 — Correct the PostgreSQL parameter-hiding evidence (high confidence)

Plan step 4 lines 87–88 claims SQL parameters remain hidden by existing engine
configuration. Production `build_engine_from_url` sets `hide_parameters=True`, but
`tests_collective/conftest.py:236` constructs the isolated PostgreSQL test engine
directly with `create_async_engine` and no hide_parameters option. The owner engine
is protected; the yielded test engine is not. SQLite follows the protected builder.

Required bounded correction: state this fixture limitation accurately and restrict
the error sanitization acceptance claim to conversion errors; DB tests use synthetic
metadata, and raw driver exceptions remain non-public. Do not claim parameter hiding
was established on both test dialects. If hiding parameters in the PG fixture is
instead made an acceptance requirement, add that exact test-only fixture edit to
the numbered scope and return it for review; it is not implicitly authorized by
the current file list. No production DB/provider change is needed.

Disposition: required evidence correction, not a finding of exposed production SQL.

### R3 — Make execution commands honor the no-install/no-network boundary (high confidence)

Plan lines 129–136 prohibit dependency installs/network but prescribe `uv run
--frozen`. Local `uv run --help` confirms --frozen only prevents lockfile updates;
--no-sync separately disables environment synchronization and --offline separately
disables network. Frozen alone is not the stated operational boundary.

Required correction: use existing `.venv/bin/python -B -m pytest`,
`.venv/bin/python -B -m ruff`, and `.venv/bin/python -B -m mypy` for the same listed
checks, recording missing modules as NOT RUN rather than installing. Preserve all
test targets/coverage thresholds and dialect-specific acceptance requirements.
Alternatively specify an explicitly offline/no-sync runner with no automatic
interpreter download. Do not edit dependencies, lockfiles or environment setup.

Disposition: required command correction before implementation dispatch.

## Test review

Existing pytest/pytest-asyncio, Alembic and SQLAlchemy fixtures support the proposed
checks. `isolated_auth_engine` parameterizes SQLite and PostgreSQL, creates a unique
PG schema and cleans it up. Its presence is not evidence of an available/owned test
server. No database tests or full suite were run in this review; PostgreSQL availability
and both-dialect implementation acceptance remain unverified.

The planned all-fields SDK round trip, detachment, secret rejection, raw constraints,
duplicate/rollback preservation and 0003 -> 0004 -> 0003 -> 0004 preservation tests
cover the new behavior, subject to R1's missing coercion cases. Existing drift/name
tests inspect Base.metadata, so registering the model extends their reach. Retain
historical revision tests and update only genuinely current-head expectations.
No-public-surface testing must compare a fixed existing route/method inventory,
not two identically constructed post-change apps, and exercise the named absent
paths through the existing middleware. No app.py change is necessary. Existing
AST/subprocess boundary tests remain relevant. Full Collective regression and
coverage plus explicitly recorded PG gaps are proportionate; no live service claim.

## Performance review

No request-path change, N+1 query, new cache or service startup. The primary key is
the appropriate lookup index. JSON detachment/validation scales with payload size;
no measurements claimed. This dormant layer does not impose a public registration
quota/size policy; such policy remains required before future exposure. Text IDs
avoid invented SDK limits but do not imply unlimited PostgreSQL index-entry sizes;
ordinary DB failures still require caller rollback. No benchmark or speculative
index is warranted for this slice.

## U2 disposition and preservation of product boundary

Read `.github/workflows/ci.yml` U2 definition. The canonical product base remains
9f1069e, AGENTS pin d18b628, graph-plan pin 66aa0fe and existing untracked guard.
Read-only `git diff --exit-code --stat d18b628 -- AGENTS.md` returned 1 with 10
insertions/10 deletions. HEAD/log identify cd72d3b, “docs: align agent instructions
with Codex”; user explicitly identifies this instruction commit as approved.
This is the known legacy instruction-pin mismatch, not newly detected product drift.
Canonical full U2 was not executed here and is NOT GREEN. Other U2 legs are not
claimed passed. Retain the plan's separate reporting and prohibition on U2_BASE=HEAD.
No CI/main-plan amendment, changed exclude, weakened guard or product exception is
approved by this review. Later pin-only reconciliation remains separately scoped.

## Completion and next gate

Required corrections: R1 conversion ordering/type cases; R2 fixture evidence;
R3 non-mutating/offline command boundary. They require only a bounded plan revision
unless the planner chooses the optional fixture edit described in R2. No roadmap
re-review requested. Plan/source unchanged. Existing unrelated untracked Figma work
untouched. No implementation, migration execution or tests claimed complete.

Approval readiness: FAIL (corrections outstanding; Astra runtime unattested).
After revision, bind a new review to the new hash before coding. A host-attested
Astra review is still needed to satisfy the repository's model-specific gate.
