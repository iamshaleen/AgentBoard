# P2B2a separate bounded R2 plan review

2026-10-30. Verdict: **APPROVE**.

Target: `docs/collective/PLAN_P2B2_oauth.md`.
Exact SHA-256: `ce16ef5f03c0e5c2403bd0ebaf2f65cebf80d25762f80c59aca10b6677fbbe98`.
Hash verified from file contents. Approval binds only this revision and its bounded
dormant OAuthClient persistence scope. No implementation or test execution approval
is asserted beyond the plan's own operational limits.

## Role and review method

Separate R2 reviewer; requested model `gpt-6-astra`, explicitly selected by the parent
through the delegation API as supplied in the review brief. Independent runtime-model
attestation is unavailable in this session; actual execution identity cannot be
independently verified. This limitation is disclosed, not turned into an additional
runtime-attestation gate. The parent's explicit selection satisfies the requested
selection requirement. No children spawned or concurrent work initiated.

Read repository AGENTS.md and installed Codex gstack `/plan-eng-review` framework.
Applied architecture, code quality, tests, performance and failure-mode checks only
to R1 corrections 1–3 and retention of scope. Read the named R1 receipt and revised
plan, without whole-plan source re-research. Source evidence in R1 is used as the
bounded baseline, not claimed independently reproduced here.

No codebase orientation or repository raw grep was needed: both target documents
were explicitly named. Graphify queries: none; no graph access/writes or scratch
changes. Skill-heading search concerned the installed framework only. No memory
lookup was needed for this self-contained re-review. Stateful skill startup,
global review/telemetry writers, outside agents and network research were omitted
under the explicit user restrictions. Only this new receipt is written; graph stale.

## Architecture and retained scope

No new issues found. The revision retains one dormant ORM table, two pure conversion
functions with shared validation, additive migration 0004 and the previously named
tests/status receipts. Caller-owned transactions, public-client-only storage and
absence of runtime callers remain explicit. No provider, OAuth route, token family,
consent, MCP, live migration, server restart or fixture/engine change was added.
The U2 legacy instruction-pin failure remains separately reported; canonical U2 is
not declared green, and a future pin amendment is not authorized by this plan.

## Code quality: correction 1 resolved

Step 2 now explicitly validates the original typed `client.jwks` BEFORE any SDK
JSON-mode dump or normalization. Exact built-in JSON types, finite floats and exact
string dictionary keys exclude the previously demonstrated coercions. Active-ancestor
identity tracking rejects cycles while permitting shared acyclic children to detach
independently. Excessive recursion is a sanitized failure. Recursive private-key
rejection, non-null-secret rejection, legitimate SDK URL handling, detached full dump
validation and post-SDK dump equivalence remain specified.

Reads strictly validate/detach the entire raw row tree before SDK normalization.
Fixed-message ValueError is raised outside caught exception blocks, with no raw
payload, cause or context. This addresses the R1 exception-context concern rather
than relying solely on suppressed traceback display. These are implementation
requirements to verify later, not claims that conversion code already exists.

## Tests and execution: corrections 2 and 3 resolved

Step 4 adds the required set, bytes, datetime, non-string-key and cyclic JWKS cases,
plus tuple/UUID/custom-type, non-finite, recursion, shared-child and raw-row cases.
It requires pre-dump rejection and fixed sanitized errors without cause/context.

The fixture statement now accurately distinguishes the protected production/SQLite
builders and PostgreSQL owner engine from the directly constructed PostgreSQL test
engine without parameter hiding. Sanitization acceptance is restricted to conversion
failures; DB metadata is synthetic and driver exceptions remain non-public. No fixture
edit or unsupported both-dialect hiding claim remains.

Every listed check uses existing `.venv/bin/python -B -m` with pytest, ruff or mypy;
missing executables/modules mean NOT RUN. No uv synchronization, installation,
interpreter download or network bootstrap is prescribed. Existing focused targets,
full Collective coverage threshold of 90, formatting/type checks and dialect-specific
acceptance remain. PostgreSQL execution is conditional on the already authorized,
owned disposable URL; this does not authorize discovering credentials or provisioning
a server. Missing PostgreSQL evidence remains an acceptance gap. No commands/tests,
DB probes or availability checks were executed by this reviewer.

## Performance and failure modes

No new issues found within this revision. Strict tree walking adds validation work
proportional to traversed metadata; cycle/depth rejection prevents the stated unsafe
serialization paths. Shared children are intentionally copied independently. No
request path, service, cache, extra index or benchmark was introduced. Duplicate/rollback,
migration preservation and SDK normalization failures retain their existing tests.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Bounded engineering R2 | Revised exact-hash plan | Verify R1 corrections 1–3 and retained scope | 1 | APPROVE | All three resolved; no additional required corrections |

VERDICT: APPROVE for the exact SHA-256 above. Implementation validation remains pending.
OUTSIDE COVERAGE: No additional agent or external research; user prohibited both.
Global gstack persistence was intentionally not run; this local receipt is the sole
review artifact and does not claim a global readiness-dashboard update.

NO UNRESOLVED DECISIONS
