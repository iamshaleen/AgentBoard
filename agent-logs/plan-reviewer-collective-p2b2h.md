# P2B2h independent bounded plan review — REQUIRED CHANGES

2026-10-30. Reviewed exact full plan SHA256 `775f1a268c2f30dbfb6a594008d49d03e38b7de70413faf8b811bd3461e8e1c4`, `docs/collective/PLAN_P2B2h_consent_callback.md`. APPROVAL WITHHELD for three bounded completeness corrections below. No full G/F re-audit or new framework proposed.

Parent explicitly selected separate `gpt-6-astra`; independent runtime attestation unavailable and accepted nonblocking. Applied already-read installed gstack /plan-eng-review: scope, architecture/security, code quality, tests and performance. No children, global helpers/ledger/telemetry, paid calls or new attestation/public-origin gate.

## Evidence and boundaries

Read full H plan; current `auth/consent.py` headers, show/decision/approve/pending/redirect/bootstrap/continue paths; current redirect validation in `auth/client_info.py`; app security-header application; existing consent fixture/caller assertions; private OAuth helper main/run_probe as text; and pytest/CI invocation lines. Read the isolated mechanism probe source, independently matching SHA256 `9b0246b81f1a05a17e3e87be605c8f5124580bf63b21598d64248e5568356cff`. Did not execute it or inspect browser/live state.

Required read-only orientation query `_HEADERS` ran through the known graphify interpreter in `/private/tmp/collective-continue-query-p1bhzgud`, budget800. Results were mainly legacy headers and not sufficient for this consent path; current supplied source paths were used. No graph writes; graph stale.

Parent supplies the real Approve failure, closed pre-token probes, isolated mechanism RED/GREEN and healthy F runtime54497/schema0008/G handoff. These are attributed observations, not fresh runtime evidence from this review. The toy green console buffer is explicitly not clean-console evidence. Only this new reviewer log written; no product/helper/test/config/status edits, tests, browser/process/DB/env/live operations, signals or credentials inspected. No prohibited files/old-five-Figma accessed.

## H-R1 — P2: require origin representability validation before consent mutation/issuance

Plan points2/4 name new helper calls in show_consent and decide_consent, but omit the mutation owner `OAuthConsentFlow.approve` (or a shared validation call within `_pending`). Source shows approve commits consent/code creation, approval/denial audit and pending deletion before returning `_redirect(*result)`. decide_consent then constructs response headers. A new rejecting CSP-source conversion at that point is too late: it can return a local failure after the approval code was committed or the denial consumed the pending flow.

Current `_pending` validates existing redirect policy and reserved callback query fields; it does not validate the proposed CSP host/source grammar. The plan deliberately adds stricter representability checks and acknowledges potentially unsupported browser origins. It therefore cannot assume old redirect validation proves the new operation cannot fail. A prior GET check also does not establish transactional POST validation, particularly for already-rendered/pinned flows across rollout. This is a source-ordering/plan-coverage finding, not a reproduced production issuance exploit.

Required plan correction: name the existing mutation owner/caller and validate the stored immutable callback's CSP origin inside its existing transaction, before cleanup/issuance/audit/pending deletion, for both decisions. Reuse the same pure helper from the authenticated document path. Preserve the existing return type, locks, auth/CSRF/nonce checks and literal303 Location contract; no extra DB lookup, new DTO/framework or raw request authority. Post-return header construction must only serialize an already validated origin and cannot become the first rejecting check.

Add focused approve AND deny regressions that force the origin-validation failure at the POST boundary and prove no consent/code, audit or pending-state consumption commits; include an already-pinned flow/control so GET-only validation cannot satisfy the test. Validate authority-only serialization without copying code/state/path/query into CSP, and preserve legitimate callback path/query syntax. For supported default-port/IDNA/IPv4/same-origin cases prove success, not just parser rejection. If actual browser evidence shows a registered origin cannot be represented safely, retain the plan's bounded follow-up disposition before claiming that case supported; never issue first and discover the policy error afterward.

## H-R2 — P2: H probe must require a fresh H runtime receipt, not any same-origin OWNED_READY

Plan8 creates an H epoch and records a new H PID/readiness. Plan9 changes the CLI binding import to verify_h_epoch, but does not explicitly replace the existing OAuth main readiness predicate. Actual helper main accepts `any(event == OWNED_READY and public_origin == args.origin)` anywhere in receipt history. The valid historical F OWNED_READY at this same origin would satisfy that condition even when disk HEAD/manifests are H but the running process remains F. Disk H validation alone is not proof H was loaded.

Required plan correction: give the fixed H verifier two explicit phases/uses within the same small wrapper: pre-restart source/helper authorization, and post-restart ready-runtime validation required by the H probe. The latter must bind the exact reviewed H epoch/source manifest/helper bundle to the successful fresh H startup/smoke event and its new PID/start/UID/SID/cwd/calibrated executable/module/origin. Validate that the current single listener still matches that H process immediately before a human retry. Old F54497/readiness history, an H restart attempt without completed smoke, wrong epoch/bundle, missing event, PID reuse or a later failed/replaced runtime must not qualify. Preserve historical receipts; select the exact H-ready event, not merely the first/any same-origin success.

Add focused mocked CLI/epoch tests: H disk state plus only old F same-origin OWNED_READY rejects before callback/DCR/browser launch; correct fresh H runtime binding accepts; stale/mismatched/reused identity or failed smoke rejects. No production runtime-version endpoint, generic guard override, new framework or redundant permission question is needed. This completes the source/runtime binding already intended by points8–9.

## H-R3 — P2: separate local browser acceptance invocation from standard pytest/CI

Plan5 proposes `tests_collective/test_oauth_consent_browser.py` with a cached local gstack/Chromium runner, while point6 requires unchanged full SQLite/PG suites and no skip/pin/exclusion changes. Current CI explicitly invokes `pytest tests_collective` for both Collective jobs (`.github/workflows/ci.yml`, lines42/89). A normally collected test in the proposed test_ file would make those suites depend on a user-local browser installation, or tempt a missing-browser skip that the plan forbids. No such CI dependency is established by the available local cache.

Required plan correction: specify an explicit separate browser acceptance runner/invocation outside ordinary pytest auto-collection, for example a narrowly named non-test_ runner, while retaining portable HTTP/helper regressions in the existing collected tests. State its command/interface and receipt requirements without hard-coding the user's `/Users/...` executable as a CI dependency. Missing/unavailable cached browser produces NOT RUN/incomplete H browser acceptance and blocks the claim of browser acceptance; it does not silently pass via ASGI or introduce a standard-suite skip. Keep ordinary SQLite/PG CI commands, dependencies, exclusions and thresholds unchanged; no CI/toolchain install authorized.

The explicit local browser runner must still execute the real rendered app flow with upstream-only fake authentication, isolated fresh contexts/console buffers, exact callback observation and code-exchange/whoami proof for Approve, plus denial/no-grant proof. The standalone invocation is a portability clarification, not reduced browser coverage or a new browser framework.

## Accepted portions and bounded assessment

Architecture: the consent-only fresh header copy and single validated callback origin are appropriate. Keep global CSP, unrelated directives/pages,303, referrer/no-store, CSRF/bootstrap and explicit ownership boundaries. Current app header application uses setdefault and does not require global weakening. Source-based `_HEADERS` plus supplied mechanism probe support the bug hypothesis; actual app browser RED/GREEN remains mandatory.

Quality/security: derive from immutable validated stored intent, never request Host/Origin/query or label; serialize only canonical authority with effective port. Strict IDNA/IPv6 handling, injection rejection and no wildcard fallback are appropriate, with real browser support evidenced rather than assumed. Unsupported syntax must fail safely before authority mutation as H-R1 requires.

Tests: fresh contexts/buffers address inherited red-console events. Two decisions, unrelated-origin denial, unchanged nonconsent headers and genuine mounted flow are needed; toy HTML/ASGI-only success cannot replace them. Full changed-source Collective SQLite/PG/static/U2 gates and separate source/browser/security/status reviews remain. Historical unrelated AgentBoard results may be reused only with the stated protected comparison.

Operations: narrow H guard/wrapper and exact-owned no-schema restart are appropriate after source commit and helper review. Old F/G frozen checks must remain intact for their historical scope; an explicit H binding replaces their applicability without monkeypatching them. Preserve existing backups/maintenance history; no migration, restore, new port or broad kill. Natural human retry only after actual H readiness, with existing private credential/own-family cleanup behavior preserved. H-R2 supplies the missing executable runtime predicate.

Performance: one pure origin serialization and fresh header copy adds bounded work, no new DB query or request-path network call. No benchmark claimed. Existing owned restart/cleanup bounds remain; no eight-revision rehearsal or full G operational framework needed.

## Disposition and next step

REQUIRED CHANGES H-R1, H-R2 and H-R3. Amend only the named source-validation/caller, H runtime-binding and browser-runner contracts, then obtain separate review against the new full plan hash before implementation. No permission question is pending; this is a concrete technical plan revision under existing local authority. P2/public-native/logout deferrals and the subsequent MVP priority order remain unchanged.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Separate Astra bounded H /plan-eng-review | Real consent callback blocked by CSP | Transactional origin validation, runtime-source readiness and portable browser evidence | 1 | REQUIRED CHANGES | H-R1, H-R2, H-R3 |
| Browser/source/helper/live verification | Future implementation stages | Must prove corrected source and fresh H runtime | 0 | NOT RUN | No operational or implementation approval |
| Global ledger/outside voices | Caller restrictions | No global mutation/children | 0 | NOT RUN | No helper-backed completion claim |

VERDICT: REQUIRED CHANGES for `775f1a268c2f30dbfb6a594008d49d03e38b7de70413faf8b811bd3461e8e1c4`.

**UNRESOLVED DECISIONS:**
- H-R1: name and test pre-mutation CSP-origin validation in the existing consent transaction.
- H-R2: require exact fresh H runtime/startup receipt and current listener identity before the H human probe.
- H-R3: make browser acceptance an explicit separate invocation without changing ordinary pytest/CI dependencies or skips.


## H R2 bounded disposition re-review — APPROVE

2026-10-30. APPROVE NEW FULL plan SHA256 `4e29c5c9ade9ba2292c49897942352818228dddff8015e4cd2f8764123e9aa23`, `docs/collective/PLAN_P2B2h_consent_callback.md`. Scope ONLY the H-R1/H-R2/H-R3 dispositions in appended items11–13. Original full prefix `775f1a268c2f30dbfb6a594008d49d03e38b7de70413faf8b811bd3461e8e1c4` verified byte-for-byte, followed by one separator newline. Original required-change review above remains unchanged historical evidence.

Separate parent-selected `gpt-6-astra`, runtime attestation unavailable and accepted nonblocking. Applied already-read gstack /plan-eng-review bounded architecture/quality/test/performance assessment, reusing the prior source/caller inspection. Read the full R2 appendix and exact original findings. No new orientation needed for these supplied known-file dispositions; no graph access/write, graph stale. No old G/F re-audit, child agents, global helpers/ledger/telemetry, new framework or permission gate.

### H-R1 CLOSED at plan level

Item11 names the existing transaction owners and all relevant document/binding callers. `_pending` validates the stored immutable callback before callers can pin or approve it. Approve retains its own canonical source before cleanup, code/consent issuance, audit or pending deletion for BOTH decisions. Already-pinned POST flows revalidate independently of GET. Bootstrap validates before cookie issuance; continue validates before nonce binding. This closes the missing pre-mutation validation contract without a new lookup or result type.

The canonical source is transferred only through a fixed private per-request state field after transaction/session completion. `_consent_headers` receives that already-safe source, not a raw URI requiring first-time authority validation after commit. No form/query/header/app-global source can populate it. Existing str redirect result and literal303 semantics remain intact. Positive supported-origin controls and actual pinned approve/deny failure tests require original pending/binding state unchanged and no cleanup/consent/code/audit commit. Anonymous/binding failures are covered too. These are the required protections; their implementation is not prevalidated here.

### H-R2 CLOSED at plan level

Item12 replaces the ambiguous guard with fixed source-stage and ready-runtime-stage entry points, selected by the trusted caller. H OAuth main explicitly replaces the historical any-same-origin predicate and invokes ready-stage validation before callback bind, DCR, browser launch or run_probe.

The exact complete H startup/smoke event must bind epoch/HEAD/source manifest/helper bundle and new process identity/session. Current single-listener PID/start/UID/SID/cwd/calibrated image/module/origin must match before retry. Only old F readiness, missing/ambiguous event, failed smoke, wrong binding, PID reuse and a subsequently failed/replaced runtime reject. Mocked positive/negative CLI cases exercise those outcomes before any human-flow side effect. Historical F/G receipts remain history; on-disk H HEAD alone cannot qualify. No production version endpoint or broader operations framework is added.

### H-R3 CLOSED at plan level

Item13 replaces the auto-collected test filename with `tests_collective/browser_consent_acceptance.py` and supplies an explicit standalone command with existing-browser and exclusive-artifact-root arguments. Portable HTTP/pure-helper/transaction/security tests remain normally collected. Ordinary SQLite/PG pytest commands, dependencies, pins, exclusions, thresholds and existing skip conventions remain unchanged; no user-local binary is required by collection or CI.

The separate runner still must prove the real rendered application flow, upstream-only fake auth, fresh contexts/console, both decision callbacks, Approve exchange/whoami, Deny no-grant and negative/privacy/header controls. Missing browser is NOT_RUN/incomplete H acceptance, never ASGI-only success or a new suite skip. The portability clarification does not lower browser acceptance.

### Disposition and execution boundaries

No residual required changes found in the three dispositions. Architecture remains the consent-only origin exception and bounded private H wrapper; quality contracts preserve transaction order and immutable intent; tests now distinguish browser acceptance and actual H runtime from portable/source-only evidence. The amendment adds no new request-path query or service and needs no unrelated benchmark/framework. Prior accepted plan sections and full changed-source/browser/static/U2, separate source/security/status, helper/restart and human/result gates remain unchanged.

Approval readiness: PASS for the amended plan. This closes H-R1–H-R3 at PLAN level only. No source fix, browser navigation, helper correctness, H restart or human retry was executed or accepted by this re-review. Existing approved workflow may proceed to implementation under the new full hash; no redundant user confirmation is needed.

Only appended this reviewer log. No source/helper/test/config/status change, private env/DB/process/browser/live operation, test execution, signal, child agent, global mutation or prohibited file access. No new memory facts used.

### H R2 review report

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Separate Astra bounded H R2 /plan-eng-review | Planner dispositions11–13 | Resolve prior transactional validation, fresh-runtime and browser-portability gaps | 1 | APPROVE | H-R1/H-R2/H-R3 closed at plan level;0 residual required changes |
| Implementation/browser/helper/runtime verification | Subsequent approved stages | Concrete corrected-source and live outcomes |0| PENDING | Not executed or substituted by this approval |
| Global ledger/outside voices | Caller restrictions | No global mutations/children |0| NOT RUN | No helper-backed completion claim |

VERDICT: APPROVE `4e29c5c9ade9ba2292c49897942352818228dddff8015e4cd2f8764123e9aa23`. Original review history preserved; only this append persisted.

NO UNRESOLVED DECISIONS


## H R3 full cumulative plan review — APPROVE

2026-10-30. APPROVE full H plan SHA256 `aedaf591ccd4387d6aa22976c2b3142c3d7f029544b0248edd348800370563a9`, `docs/collective/PLAN_P2B2h_consent_callback.md`, including authoritative R3 items14–18. Approved R2 prefix `4e29c5c9ade9ba2292c49897942352818228dddff8015e4cd2f8764123e9aa23` independently verified byte-for-byte, with one append separator newline. Earlier reviews remain historical and unchanged.

Explicit original parent routing `gpt-6-astra`; runtime attestation unavailable, accepted nonblocking. Applied already-read gstack /plan-eng-review and newly read installed Ponytail full (`/Users/shaleen/.codex/plugins/cache/ponytail/ponytail/5.3.3/skills/ponytail/SKILL.md`). Review covered the complete cumulative H contract with R3 overriding conflicting303/dynamic-CSP language, not an old G/F implementation re-audit. No children, global helpers/ledger/telemetry, paid operations or new model/public-origin gates.

## Evidence for this review

Read the cumulative H plan, current partial consent implementation and relevant callers, existing query construction and stored redirect validation, token redirect comparison, consent/flow/code/SDK fixtures and their decision response assertions. Read mechanism v2 source and `run/evidence.json`; independently matched probe SHA256 `8ac979b105e255da9f4bcc51b5a95fba2725dc80eb0961fbed28ff1ed19d2672`.

The recorded evidence contains8 PASS cases: IPv4/IPv6, Approve/Deny, meta/manual. It records exact callback count1, path/query/host checks, callback Referer absent, other0 and no fresh form-action violation. Favicon observations remain separate and explicitly include callback-origin Referer. This is saved mechanism evidence, not a fresh execution or proof of the proposed adversarial-path encoding. The probe uses single-quoted refresh URL grammar and a synthetic delay for its manual case; it does not prove R3's new double-quoted grammar or an unmodified actual-app manual flow. R3 expressly requires additional source-bound actual-app evidence and labels altered-meta manual testing.

Actual-app IPv4 success/IPv6 CSP failure and current runtime state are parent-supplied history, not freshly inspected state. Required read-only graph query `OAuthConsentFlow`, budget700, in the external query cache found no node; current exact source/caller reads supplied orientation. No graph writes; graph stale.

Only this reviewer-log append written. No code/helper/test/config/status edits, test execution, browser/process/private-env/DB/user-row/live operations, signals or deployment. No CLAUDE/settings/old-five-Figma access. No new memory facts used.

## Architecture and authority boundaries

No required changes. Scope accepted as written.

The universal internal POST200 completion is explicitly authorized by R3 and supersedes successful decision303 only. It avoids keeping two browser-dependent decision transports and removes the failed dynamic-origin CSP branch rather than broadening CSP. `_HEADERS` remains self-only with default-src/frame-ancestors/base-uri unchanged. The completion is no-store/no-referrer, contains no script, Location or HTTP Refresh header, and offers both automatic navigation and a visible link to the same validated target. Bootstrap/login/authorize redirects and OAuth token/PKCE/state contracts remain unchanged.

This is navigation to an already-authorized immutable callback, not a new request-controlled redirect facility. Existing `_pending`/`_restore` client-intent and reserved query validation must remain; removal is limited to CSP source representability and its draft constants/imports/calls/request state. No scheme-wide/port-wide wildcard, new callback endpoint, JavaScript navigation or global CSP change is needed.

Pre-mutation preparation preserves the earlier H-R1 protection. After auth/CSRF/nonce checks, prepare candidate code, complete target and HTML within the transaction BEFORE cleanup/consent/code/audit/pending mutations. Later lock/expiry revalidation remains, and only the same prepared code is issued. Candidate values and prepared HTML cannot escape until transaction exit AND session close succeed. Fixed private request-local completion state transfers prepared markup to decide_consent; no post-commit first-time parsing or rejecting transformation. Failure/rollback tests must demonstrate both decisions leave original authority/bindings untouched, including already-pinned and anonymous flows.

```text
stored validated intent + verified browser/CSRF/nonce
  -> prepare target + meta/href markup inside transaction
  -> existing checks/issuance or denial + durable commit/session close
  -> POST200 completion, self-only CSP, no-store/no-referrer
  -> browser meta navigation OR visible anchor to identical callback
  -> original code/redirect/PKCE exchange contract
```

## Encoding and confidentiality

No required changes. The plan distinguishes URL grammar from HTML attribute encoding correctly.

Use a double-quoted refresh URL, then HTML-escape the entire content attribute; independently HTML-escape the identical anchor href. Literal path double quotes become `%22` before composition so they cannot terminate refresh URL grammar. Existing percent escapes are not decoded or re-encoded; apostrophes, authority and path segments are not broadly normalized. Existing `_redirect` query construction preserves ordered query-pair meaning, including duplicates/blank values, while encoding state/code/denial values. HTML escaping alone is not treated as URL-grammar proof.

Keep the original stored redirect URI for exact token-exchange binding: the browser-safe navigation target must not replace durable client intent. Source confirms authorization-code consumption compares supplied redirect_uri with that stored value. R3 requires received raw/decoded path and exact query/state assertions plus successful exchange, so callback arrival alone cannot conceal an encoding mismatch.

The protected completion DOM necessarily contains the target/code or denial, but response headers/logs/unsafe markup must not. No-referrer applies to the outgoing callback request; subsequent client-page/favicon behavior is not falsely attributed to the AS. The plan preserves privacy/injection tests with quotes, apostrophes, ampersands, pre-escaped `%22/%27/%2F`, duplicate/blank query values and adversarial state. Current mechanism PASS8 does not waive these cases.

## Caller and test review

No required changes. Named changes match the current response consumers.

- `test_oauth_consent.py` has decision303/Location assertions, concurrency and failure cases plus draft dynamic-CSP helper tests. Replace only decision success with exact200 and a strict HTMLParser-based one-meta/one-anchor equal-target extractor; preserve existing unrelated login/bootstrap302/303 and failed decisions.
- `test_oauth_flow.py::consent_redirect/token_pair` and `test_oauth_authorization_codes.py::issued` plus its later direct h.decide extractions read Location today. R3 names these explicitly.
- SDK acceptance consumes consent_redirect; token/MCP tests consume token_pair/issued. Scoped caller search found these dependent suites, consistent with item16. Their code exchange/refresh/revoke and identity/privacy assertions remain required, not bypassed by fixture rewriting.
- The explicit non-collected browser runner must assert exact POST200/no Location and one self-only CSP on actual create_app documents, then IPv4/IPv6 × Approve/Deny GREEN4 with callback1, correct path/query/host/state, no callback Referer and no fresh CSP/script violation. Approve must exchange and call whoami; Deny must issue no grants.
- Additional real-browser adversarial encoding cases and unrelated direct-form target blocking preserve the narrow security contract. Monotonic observations and exact `/favicon.ico` classification prevent the prior bookkeeping error. Actual manual-anchor evidence with suppressed meta must be labeled; unmodified actual meta GREEN4 remains independent and mandatory.

Portable suites stay separate from the explicit browser runner. Missing cached browser is NOT_RUN/incomplete acceptance, not ASGI-only success or an extra pytest skip. Original RED, partial IPv4 GREEN, IPv6 failure and incomplete-v1 records remain historical. No full-app browser success is credited by this plan review.

## Performance and delivery gates

No issues found. One small static HTML response and pure target preparation add no new DB query, endpoint, service or navigation framework. Preparing a short candidate code before later checks does not publish authority. No performance benchmark claimed; no unrelated migration rehearsal needed.

R3 leaves NEW corrected-source full Collective SQLite/ownedPG, existing coverage/static/U2 gates and separate finished source/browser/security/status review intact. Later private restart/helper review still uses the explicit H source epoch and a distinct fresh-H-runtime ready epoch. Old same-origin F readiness cannot authorize a human retry; the new PID/source/helper/listener binding remains required. Exact-owned no-schema restart, private credential handling, one fresh natural human retry and final result/status review remain unchanged. No production source restart or actual human acceptance is implied here.

Approval readiness: PASS for the full amended plan. No residual required changes. H-R1/H-R2/H-R3 protections remain represented under the new completion strategy; the old303 requirement is intentionally superseded rather than treated as a blocker.

## H R3 review report

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Separate Astra full H R3 /plan-eng-review + Ponytail full | IPv6 dynamic-CSP failure and recorded completion mechanism | Universal POST200, pre-mutation preparation, encoding/callers/browser/privacy and delivery gates |1| APPROVE |0 required changes |
| Corrected-source/browser/helper/runtime verification | Approved future stages | Establish actual source and H runtime behavior |0| PENDING | Not replaced by saved mechanism evidence |
| Global ledger/outside voices | Caller restrictions | No global mutation/children |0| NOT RUN | No helper-backed completion claim |

VERDICT: APPROVE `aedaf591ccd4387d6aa22976c2b3142c3d7f029544b0248edd348800370563a9`. Only this append persisted; prior history preserved.

NO UNRESOLVED DECISIONS
