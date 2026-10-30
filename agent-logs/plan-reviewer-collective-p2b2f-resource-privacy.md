# P2B2f R5 resource privacy: independent plan review

2026-10-30. APPROVE full cumulative plan SHA256 `53c2915a21c4cf20e0973ae7a091a693f49ae43ca4ca53b2966f8c5e4a8c742c`.

Target: `docs/collective/PLAN_P2B2f_integration.md`, ONLY the R5 amendment, items38–41. The cumulative plan was read for context; R1–R4 are not reopened. Their original byte prefix hashes to `37471275260b5da1b31d4fda3acf6ebb3411f8f4a065be4b331ff4ac35d3dc30`; one new separator newline precedes the R5 heading. Full file hash matches the requested review candidate.

## Role, workflow and boundaries

Explicit reviewer routing: `gpt-6-astra`, separate plan-review role, as supplied by the caller. Independent runtime model attestation is unavailable and accepted as nonblocking; no runtime identity inferred or new attestation gate imposed. No children spawned.

Applied installed `/Users/shaleen/.codex/skills/gstack-plan-eng-review/SKILL.md` as a bounded plan review: named target/scope challenge, architecture, code quality, tests, performance, approval readiness and written verdict. Scope accepted as-is. No new module/public boundary, so a second architectural design is unnecessary. No unanswered product or implementation-policy choice.

Caller restrictions override global startup, telemetry, ledger, outside-voice and auxiliary-artifact steps. Those helpers were not run; no global gstack saved-review/dashboard assurance is claimed. This file is the sole persisted reviewer receipt. No source/test/plan/config changes, DB/server/test execution, paid operations or prohibited private-file access. Only this reviewer log written.

Required graph orientation ran read-only in `/private/tmp/collective-continue-query-p1bhzgud`: `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query 'logging' --budget 1800`. It surfaced the local logging module and tests; the snapshot is stale and truncated, so current source determined the conclusions. Original graph untouched; graph stale.

## Evidence checked

- Finished reviewer `agent-logs/reviewer-collective-p2b2f.md` and verifier `agent-logs/verifier-collective-p2b2f.md`, including F-R1, its repeated legacy failure, modern control and the distinction between historical full-suite receipts and missing resource coverage.
- Original external probe `/private/tmp/p2b2f-independent-review-zwf2wt5g/test_resource_privacy.py`, read only. No replay in this review because DB/test operations are outside this pass.
- Actual `src/agents_collective/logging.py`: `_SDK_EVENTS`, `_sdk_event`, fresh-record `RedactingFilter.filter`, independent `JsonFormatter.format`, request-ID provenance and configured handler order.
- Actual mounted builder and response boundary in `src/agents_collective/mcp_server/__init__.py`; existing privacy matrix in `tests_collective/test_mcp_auth.py` and direct event test in `tests_collective/test_logging.py`.
- Installed `.venv/lib/python3.13/site-packages/mcp/server/mcpserver/server.py`: handler registration, `_handle_read_resource` at463, `read_resource` at584, `_handle_get_prompt` at510 and `get_prompt` at1342; actual resource manager and prompt manager; lowlevel request registration, legacy dispatcher exception mapping and modern runner exception mapping.

## Architecture

No issues found. Disposition: approve items38–39 as written.

The actual resource handler logs before returning its MCPError, so outer wire sanitization cannot repair the log disclosure. The proposed exact static map is the smallest complete fix within the existing logging boundary. Both the original INFO event and unexpected-resource exception event are present in the installed source. A test-owned failure at `ResourceManager.get_resource` genuinely passes through `read_resource`'s UnexpectedResourceError wrapper and the handler's logger.exception branch. No replacement logger, handler or production resource is needed.

The manager's exact DEBUG `Getting resource` record carries URI in extras before lookup. Its inclusion is justified even though the original repro used INFO. Supplementally enabling that one producer, restoring its state and retaining ordinary safe neighboring logs proves this boundary without broad logging changes.

```text
authenticated legacy resources/read
  -> SDK resource manager [DEBUG URI extra]
  -> missing resource / wrapped unexpected lookup failure
  -> SDK handler [INFO failure / ERROR exception]
  -> existing static event map
     -> Filter: fresh record, no args/exceptions/opaque extras
     -> Formatter: independently fixed JSON, trusted context ID only
  -> existing wire sanitizer: unchanged status/code/validated RPC ID
```

Prompt lookup has no prompt-specific request logger: the server raises ValueError and the existing dispatcher/runner mappings own unmapped faults. Empty resource/template maps prevent template execution, while list logs expose only counts. Registration warnings/add-resource extras are not introduced as peer-reachable handlers by this immutable whoami-only composition. The plan correctly avoids fabricated additional mappings or production callbacks.

## Code quality

No issues found. Disposition: approve reuse of the existing map and both consumers.

All three new raw messages lack the colon suffix that enables existing prefix matching, so they take exact matching. Existing fixed-label recognition preserves Filter-to-Formatter behavior. Filter normalizes before getMessage/exception traversal; Formatter independently selects fixed output before touching arguments, extras or exception graphs. Context-derived request IDs, validated by exact type and bounded ASCII shape, remain distinct from attacker-supplied record extras and validated JSON-RPC correlation IDs.

No new helper or generalized parser is justified. No blanket MCP suppression, SDK patch, auth change, response rewrite or activity/migration change is needed. Remaining logger/level/time fields and distinct event labels retain useful diagnostics while dropping peer-controlled details.

## Tests and failure modes

No issues found in the proposed regression contract. Disposition: approve item40; execution remains required after implementation.

The existing pytest async matrix is a suitable extension point, but its current tool-only cases are not sufficient evidence for R5. The amendment explicitly requires actual mounted app/lifespan and real local DCR/login/consent/token issuance with only upstream authentication faked, rather than patched identity or hand-minted grants.

| Path/failure | Required meaningful proof already in R5 |
|---|---|
| Unknown resource URI escapes INFO | Original regression RED before fix, GREEN after; genuine legacy fixed failure label and sanitized wire output |
| Unexpected lookup exception carries causes/context | Test-owned manager failure reaches actual SDK wrapper and handler; fixed crash label, no retained exception graph |
| DEBUG lookup URI extra | Actual manager producer enabled and restored; fixed lookup label and no arbitrary extra |
| Prompt name/argument control | Actual supported dispatch; existing failure owner, no invented prompt event |
| Modern method availability differs | Assert source-selected rejection/failure and preserved RPC ID; do not demand legacy resource emissions in2026 |
| Direct formatter bypasses filter | Separate Filter-only, Formatter-only and combined cases, hostile args/extras/request_id, cached stack/traceback and chained/grouped errors |
| Useful logs/success or auth regress | Safe same-logger neighbor; initialize/discover/list/whoami,202,401/403/challenge and empty registration controls |

Capture both configured JSON handler output and genuine records. Only the validated JSON-RPC ID field is exempt from intentional canary matching; URI, prompt data, exception details and formatted logs are not exempt. Preserve exact string/integer ID type/value and existing actual status/code/envelope. Do not copy the supplemental probe's permissive status assertion as the entire permanent contract: item40 already requires the actual status and unchanged code/envelope.

The no-network/no-resource-authority/no-SSE/session/task claims remain bounded to this existing empty registration surface and mounted fixture. No callback is added merely to manufacture coverage. Failure modes are covered by proposed meaningful assertions and existing error handling; zero uncovered critical plan gaps.

## Performance

No issues found. Disposition: approve the bounded static additions.

Three literal entries add bounded comparisons only and reuse existing fixed-record formatting. No DB access, cache, request loop, background work, exception traversal or input-size-dependent rendering is added by the proposed protected branches. Performance is source-assessed, not benchmarked; no latency or throughput claim.

## Decision and execution sequence

Approval readiness: PASS for R5 items38–41 as written, under the caller's explicit review scope. No required changes or new decisions. No implementation approval beyond the proposed amendment and existing parent execution authority is inferred.

1. Coder changes only the local static map and affected tests under this full-hash approval; no source implementation in this review.
2. Capture meaningful original pre-fix RED and post-fix GREEN, real legacy crash/DEBUG and modern/prompt controls, plus independent Filter/Formatter cases. Replay the external probe as supplemental evidence.
3. Run NEW frozen corrected-source full SQLite and owned-PG acceptance, required zero PG skips/deselections, >=90% combined statement+branch coverage, scoped Ruff/strict mypy/canonical U2. Preserve prior receipts as historical only, with exact comparison for any unchanged evidence reuse.
4. Independent finished review must resolve F-R1 before final-status review/local commit. This plan approval does not resolve the still-unfixed defect or credit any test execution.

Not in scope: R1–R4 redesign, migrations/model/FK/authscope changes, public/native/HTTPS/human acceptance, live handoff, logout redirect, graph refresh, global helpers and additional reviewer agents. Their existing dispositions remain unchanged.

Suppressed findings: no runtime attestation blocker; unavailable attestation is explicitly accepted. No prefix-preservation finding: original bytes match, with an append separator outside that prefix. No generalized resource-fetch/SSRF claim: the missing-resource path does not fetch the URI. No requirement to exercise a nonexistent modern legacy-resource producer.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Separate explicitly routed Astra R5 plan review | F-R1 and exact full amended SHA | Architecture, quality, tests, performance; current local and installed SDK source | 1 | APPROVE | 0 required changes; items38–41 only |
| Outside voice/global ledger | Caller prohibits children/global mutations | Bounded review scope | 0 | NOT RUN | No helper-backed completion claim |
| Corrected implementation/finished acceptance | After coder | Resolve F-R1 against corrected source and fresh receipts | 0 | PENDING | Plan approval is not finished-work approval |

VERDICT: APPROVE `53c2915a21c4cf20e0973ae7a091a693f49ae43ca4ca53b2966f8c5e4a8c742c` for R5, preserving the approved R1–R4 prefix. Global review-log fields not persisted: skill=plan-eng-review, status=clean, issues_found=0, unresolved=0, critical_gaps=0, mode=FULL_REVIEW. Only this caller-authorized review receipt is persisted.

NO UNRESOLVED DECISIONS
