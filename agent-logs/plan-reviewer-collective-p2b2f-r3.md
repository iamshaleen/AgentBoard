# Independent P2B2f R3 plan review

2026-10-30. **APPROVE — local implementation plan only.**

Approval binds the complete 213-line `docs/collective/PLAN_P2B2f_integration.md` at SHA256 **`8869d142702cdd719f06d622f08b675ec54b97c394b07900ce651d0c412b594f`**. HEAD verified `962dff5c75d36d8a603f36f56d858b051aa11f1f`. Read R3 items25–28 and updated planner log against the prior findings and current source. Independently verified first144-line hash `8e0e0bb4125bb1d9cf2aaa0f7fbe1d41adb628cbd41543cbd56ddde657b9c661` and first182-line hash `15f6a66fae60bbd57274d5ea47c13616cec570fb1a99b73e7ff3e9338eb118b6`; previously reviewed R1/R2 content is byte-preserved. Approval covers the cumulative plan with authoritative amendments, not just its appended section.

Role: directly assigned independent reviewer; parent explicitly selected gpt-6-astra. Runtime independently unattestable, accepted/nonblocking; no model attestation claimed. Applied already-loaded installed gstack /plan-eng-review and ponytail full. No children, parallel agents, global helpers/telemetry/review-ledger or paid calls. This local approval does not claim global gstack ledger persistence.

Graphify-first repeated using supplied interpreter and external directory: query `mcp auth --budget 1000`, 405 hits/34 shown, legacy-heavy snapshot. Used targeted actual source; no graph writes. Graph remains stale after documentation. No memory-derived review facts.

## Remaining finding disposition

**R2-P1 resolved at plan level; no further required amendment.**

- **Semantic response failures:** Item25 explicitly covers JSON-RPC error envelopes at any status and tools/call isError results, including HTTP200. This matches actual legacy dispatcher `ErrorData(code=0,message=str(e))`, transport JSON forwarding, and MCPServer tool-error result behavior. Arbitrary error data and failed-tool content/structuredContent/extras are removed; successful protocol/tool data is not blanket-redacted. The SDK-only send adapter is inside the trusted auth/method boundary, while outer exception containment remains responsible for verifier failures.
- **Protocol fidelity:** Valid SDK-validated string/integer IDs retain exact type/value, including intentional canary IDs. Null is reserved for invalid/unparseable IDs. Item25 preserves status/code/version and bypasses trusted OAuth-style401/403 bodies/challenges, method405, rate429 and AS endpoints. Successful whoami, initialize/discover/list and202 acknowledgement remain unchanged. Item28 correctly exempts only intentional validated correlation-ID echo from privacy assertions.
- **Exact log emitters:** Fresh source read confirms `MCPServer._handle_call_tool` has the three named tool events; `Tool.run` keeps unexpected causes and can wrap argument validation text; legacy `JSONRPCDispatcher` logs unmapped failures before error emission; `runner.modern_error_data` uses generic wire text but logs original faults. Item27 adds those exact event families to both existing Filter and independent Formatter protection, before formatting or exception traversal. No broad logger suppression or dependency edits are proposed. Existing item24 controls remain in force.
- **Bounded ownership:** Item26 specifies a64KiB SDK JSON response buffer including headers/chunks, classification before forwarding start, fixed overflow/unexpected-SSE failure, framing recalculation, cancellation propagation and owned cleanup. This is proportionate for one tiny identity tool; actual response sizes and overflow/cancellation behavior remain test gates. It does not add batching or a generic streaming framework. The prior POST-only gate remains ahead of SDK dispatch, and dual Accept is preserved.
- **Revocation serialization:** Item28 explicitly retains AuthAdmission-first locking and ownership/family/pair re-resolution while allowing removal despite idle-client/disabled-owner eligibility. Fresh `OAuthTokenStore.revoke` source confirms this lock order; no issuance eligibility or caller-purpose widening is authorized.

## Review sections

**Architecture:** Cumulative plan has clear request authority, exact canonical /mcp route, configured issuer/resource, verified human subject and parent-owned lifespan. Compared with blanket HTTP error rewriting/global SDK log suppression, the scoped SDK send adapter plus narrow local fixed-record events preserves protocol boundaries. R1 GET/SSE, raw revocation purpose and pending cleanup findings remain resolved; no new evidence justifies reopening them.

**Code quality:** Reuse existing D/E stores, client registry, cleanup, validators and fresh-record logging pattern. Keep the response adapter confined to this SDK route and actual failure envelopes. No new tool/domain authority or alternate protocol implementation is introduced. No remaining source-supported plan gap identified within this review scope.

**Tests:** Item28 requires real mounted2025/2026 SDK flows and genuine emitted records for unknown tools, actual invalid shapes and chained handler/tool faults, with helper probes only supplemental. It pairs semantic-error privacy checks with unchanged valid IDs, auth challenges and success data, plus framing, exact buffer bound, partial output and cancellation/no-orphan tests. Existing whole-app Google service flow with fake upstream only, SQLite/ownedPG concurrency/retention/migrations and full acceptance remain mandatory. These are planned tests, not executed evidence.

**Performance/risk:** Fixed response buffering and bounded cleanup avoid unbounded per-request work introduced by these amendments. No throughput/latency claim. Final implementation must prove buffer-size sufficiency, response classification correctness, fixed emitter matching before rendering and task cleanup; those are explicit acceptance checks rather than unresolved architecture decisions. No additional subsystem is warranted.

## Approval boundary

Proceed to implementation under the approved cumulative plan and role rules. This approval does not mark F built, P2 complete or MVP delivered. Full SQLite and owned PostgreSQL zero-skip acceptance, >=90% combined statement/branch coverage, static checks, canonical U2, independent finished Sol/security/status review and the authorized local-commit gates remain unchanged. Material implementation deviations require plan amendment/review.

Public HTTPS staging/native ChatGPT validation remains unchecked DEFERRED and does not block local code. Live handoff, user database migration/server restart and logout redirect remain separate future work. No human/public-origin question is required now.

Only this new review log written. No code/source/plan/config changes, tests, environment/settings/CLAUDE reads, graph writes, app/DB operations, commits or paid operations. Source review and hash checks only; no runtime or human/native compatibility validation claimed.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Independent R3 /plan-eng-review + ponytail full | Exact full R3 hash | Architecture, quality, tests, performance | 1 | APPROVE | Remaining R2-P1 resolved; no required corrections |
| Finished Sol/security/QA/status | After implementation | Actual mounted acceptance | 0 | NOT RUN | Existing execution gates retained |

VERDICT: APPROVE for `8869d142702cdd719f06d622f08b675ec54b97c394b07900ce651d0c412b594f`. OUTSIDE COVERAGE: no additional agents; runtime model unattestable/nonblocking. Approval is for local implementation planning only.

NO UNRESOLVED DECISIONS
