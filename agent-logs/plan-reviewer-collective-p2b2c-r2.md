# P2B2c R2 bounded engineering plan review

Decision: APPROVE.

Reviewed plan: `docs/collective/PLAN_P2B2c_oauth.md`
Binding SHA256: `48577a896bd8d31e50e8de57c8a5eac189b3aa60e03677ae1e7b54824722a9fb`
Date: 2026-10-30
Scope: only the five corrections requested by `agent-logs/plan-reviewer-collective-p2b2c.md` (R1).

## Provenance and method

The dispatch states that the parent explicitly selected `gpt-6-astra`. Independent runtime model identity is unavailable to this reviewer; I cannot independently attest that model selection. This disclosure is not an additional approval gate. No child agents or concurrent tasks were started.

Read repository AGENTS.md, the revised plan and R1 receipt. Applied installed gstack `/plan-eng-review` architecture, data-flow, code-quality, failure/test and bounded-performance framework. User scope overrides startup/global writers, telemetry, ancillary artifacts, outside review and whole-protocol research; none were run. No source/runtime inspection, tests, network, dependencies, live services or database operations were performed. R1's source/SDK observations are prior review evidence, not newly reproduced evidence. No CLAUDE.md access.

Used installed graphify instructions and ran `graphify query "oauth" --budget 1200` with the repository-recorded interpreter, from ONLY `/private/tmp/p2b2c-query-qtkjggit`, before content grep. It returned broad historical OAuth/planning nodes (24 of 33 shown), not evidence of the five revised details. Therefore this bounded review uses direct reads of the two named documents. The external snapshot lacks GRAPH_REPORT.md, so its build date was not verified; no recency claim or implementation conclusion rests on it. No graph writes. Graph stale, including this new receipt. No memory-derived evidence used.

## Five R1 corrections

1. **Cleanup liveness and rollback: resolved (plan lines 22, 26).** Target-client expired rows are deleted first, bounded by20; global cleanup receives only the remaining portion of the total50 deletion budget. This removes the original starvation condition:20 expired target rows cannot remain behind51 older foreign rows on every rolled-back retry. Retained caps20/1000, admission-then-client locking, missing-singleton failure, one transaction and handle-after-commit remain intact. The named two-dialect regression distributes foreign rows within their client caps, proves target admission and total deletion bound, and repeats the fixture with insert/commit failures to prove exact old-row preservation and no returned handle. Independent-session cap races remain required. This is a sound planned fix, not a claim that these tests passed.

2. **Normalized URLs and raw duplicates: resolved (lines 16, 18, 24, 38).** The plan now limits guarantees to SDK-normalized values and explicitly acknowledges erased backslashes/dot segments and raw multiplicity. Native explicit:80 is rejected when serialization removes the port, for both127.0.0.1 and[::1], alongside ordinary varying-port handler coverage. HTTPS normalization behavior is documented/tested honestly. Repeated-resource tests demonstrate accepted-good-last and rejected-bad-last; typed validation makes no raw-duplicate rejection claim. Direct malformed bypass inputs still fail closed. Raw duplicate/backslash handling and review remain prerequisites before public mounting, without adding a handler or provider in this slice.

3. **Historical migration drift and callers: resolved (line 26).** The exact0003 preservation test now expects both additive tables by sorted names while keeping0003 explicit. The0004 preservation test retains explicit0003->0004 and downgrade/reupgrade proofs, pending-table-only historical drift, and separate revision ancestry assertions. Current-head zero drift, full-model constraints and check_revision move to the new0005 test, which requires actual revision0005 and preservation/downgrade/reupgrade coverage. The dynamic app-edge caller is rerun without an unsupported edit. This addresses both named historical callers without blindly renaming revision literals.

4. **Exact scope default: resolved (lines 18, 24).** The immutable default is exactly `('collective',)`. Both direct-validator and actual-handler persisted roundtrips must assert exact tuple equality. Requested scope remains distinct from an existing grant.

5. **Logical expiry versus physical retention: resolved (lines 20, 26, 38).** TTL300s now means logical validity only. Expired state may persist indefinitely without successful cleanup/discard/cascade; retained caps bound row count, not time. The named test separates load rejection at expiry from physical row/state retention and later deletion. Public deployment requires a reviewed retention policy and cleanup owner. No unrequested worker or300-second physical deletion claim remains.

## Retained boundaries and decision

The revised data flow remains SDK request -> authoritative client transaction -> immutable validation -> bounded pending storage -> committed anonymous handle. It is internal and unmounted. Pending handles and state confer no human identity, consent, membership, grant, authorization code or token. Repeatable load/discard does not claim atomic code consumption. Browser/session/CSRF binding, single-use code conversion, token checks, replay protections, public admission and real deployment/native acceptance remain future requirements. Planned two-dialect acceptance and finished-work review remain required evidence, not completed work.

No residual correction identified within the five-finding R2 scope. APPROVE applies only to the exact hash above and the planned internal pending slice; it does not approve broader protocol completion or public mounting. Only this new review receipt was written. No plan/source/config edits, staging, commits, branches or graph refresh. STATUS: DONE.
