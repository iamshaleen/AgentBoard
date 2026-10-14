# Security review (business logic / trust boundary): T-219 agreeing run (§18.13, INV-12)

Reviewer: security-reviewer-logic, 2026-10-07. Static review plus pure-function probes (`/tmp/claude-sec-t219/probe.py`, not in repo).
Scope: `policy.py` (`_agreeing_run`, `needs_agreeing_run`, `_platform_outcome`, `evaluate_goal`), `status_service.py`
(`_agreeing_run_rows`, `evaluate_goal`), `model.js` / `queue.js` (`evidenceCardId`), `llms_txt.py`. `examples/live_test/**` ignored.
Coverage note: gstack `/cso` helper `start` refused the snapshot (`MISSING_INPUT: Source exceeds the 64 MiB snapshot admission
limit`), so the helper-owned run/finish/persistence was **not assessed**; the review below is a manual static pass using the
/cso evidence rubric (attacker, boundary, impact, challenge). Tests: `tests/test_policy.py test_consensus.py test_consensus_api.py
test_webhook_delivery.py` = 486 passed. Graphify: `explain evaluate_goal` (ambiguous, two nodes), `affected policy.py` (consumers
status_service, delivery_worker via service) - useful for blast radius; graph stale (changed nothing).

Verdict: **CHANGES REQUIRED** (one Medium).

## SEC-T219-1 (Medium): an intermediate not-met row is skipped, so one uncorroborated row can turn an honest `not_met` into `met`
- Attacker: one ordinary member account that holds an assignee turn (publishes a row). No quorum needed.
- Precondition: a `price_at_or_below` goal (target T); a fresh corroborated (or the reader's own) row `R` with price <= T; an
  honest newer row `D` with price in (T, T*(1+tol)] (default tol 2 %: `corroboration_tolerance_pct`, configurable up to 100).
- Steps: (1) `R` = 5000 corroborated; (2) honest agent publishes `D` = 5100 (reader reads `not_met`, correct); (3) attacker
  publishes `N0` = 5000 (`observed_at` is strictly increasing per platform, so `N0` is newest); `N0` cannot inherit from
  `D`/`R` (`can_inherit` only looks at the immediately previous row).
- Result (probe): before the change `unverified` (attacker can only delay); now `reached=True, status=met, evidence=R`.
  `_agreeing_run` only checks "undisputed" and pairwise `corroborates`; 5100 vs 5000 agrees within 2 %, so `D` stays in the run
  and its goal shortfall is never consulted. Only `r0` is classified. INV-12 §18.13.2 says "a newer update whose value fails the
  reader's goal still wins", but that holds only for the newest row.
- Impact: `goal_reached == true` (the buy signal) when the newest honest observation says the price is above target (bounded by
  the tolerance; grows if an operator raises it). Violates "an unverified claim can delay a purchase, never trigger one".
  Same effect (no attacker) when honest prices flap above/below T within tolerance, but the attacker makes it deterministic.
  Disputed `D` ends the run (probe: `unverified`), so a flag quorum on `D` is the only current guard.
- File: `src/agentboard/policy.py:755-764` (`_agreeing_run`), `:786-811` (`_platform_outcome`).
- Fix: in `_agreeing_run` (pass `goal`) stop at any row after `r0` for which `_candidate_shortfall(goal, row) is not None`
  (not met, out of stock, currency mismatch) so every row between `r0` and `S` meets the goal; add a test
  (`R`=5000 corroborated, `D`=5100 foreign, `N0`=5000 -> `unverified`, evidence `N0`) and a brute-force INV-12 clause.
  Also state the intermediate-row rule in §18.13.2.

## SEC-T219-2 (Low): rows that are rejected or rest on a disputed root do not end the run
- A `rejected` row and a row whose quorum root is disputed (S2) are treated like any undisputed agreeing row (probe: a `REJECTED`
  middle row with the same value leaves `met`). In normal flows a rejection comes with a newer disagreeing vote row that ends the
  run, so this is defence in depth; the disputed-root case lets a second, independently corroborated row `S` stand under a newest
  row whose root was flagged for the same value. A Sybil quorum can already corroborate any value (S-007), so impact is low.
- File: `src/agentboard/policy.py:755-764`.
- Fix: also break the run at `verification == REJECTED` or `rests_on_disputed_root(row, disputed_root_ids)` (needs the ids
  passed in; they are already loaded for `extra`). Cheap and conservative.

## SEC-T219-3 (Info): per-read cost grows with platforms whose newest row is unverified
- `_agreeing_run_rows` loads up to 11 rows per such platform (x `LATEST_BY_PLATFORM_MAX`) on each `GET /status/latest` and each
  webhook send, plus a second `disputed_root_ids` lookup. Bounded, indexed, one query; no new write path. Accept; keep an eye on
  it if platform counts per queue are large.

## Confirmed safe (attack paths checked)
- Agreeing-but-wrong value after a corroborated row: `met` always comes from `_classify` on a row that is itself corroborated
  (not on a disputed root) or the reader's own, so a non-publisher never reads `met` from an uncorroborated claim; pairwise
  agreement prevents drift; any value change beyond tolerance, stock or promo change ends the run.
- Freshness extension: the standing row must itself be inside `F` (SQL `observed_at >= now-F` and the policy filter); newer
  agreeing rows add nothing. The look-back never uses a row beyond `CORROBORATION_SCAN_LIMIT + 1`; a flood of agreeing rows pushes
  the trusted row out of the window, giving the safe `unverified`. A disagreeing row is always newer than the standing row, so
  it cannot be hidden by the limit.
- Later disagreement hidden: a disagreeing or disputed row between `r0` and `S` ends the run (probe: disputed `D` -> `unverified`).
  `observed_at` must exceed the platform's latest, so an attacker cannot slot a row under an honest one.
- Disputed roots: `disputed_root_ids(session, extra)` is merged before evaluation, so a standing attestation/inheritance row on a
  disputed root classifies `unverified` for other readers (S2). Flags on any older row are possible (`flag_service` flags by id,
  24 h window >= freshness).
- Same-account re-publish: the other readers keep `met` on the corroborated row until it is stale; no trust is created (the
  republished row adds nothing) and `S` is never extended. Safe.
- `debated` / `unverified` foreign rows never stand (`_classify` gives `unverified`).
- Webhooks: the recipient block is computed at send time by the same service call. The met->unverified->met churn is suppressed,
  and a real loss (disagreeing value, dispute, stale) still changes the status; the only hidden loss is SEC-T219-1.
- `goal_evidence_status_id` on an older row: `GET /status/latest` returns `latest_by_platform` (newest rows, still `fresh`), the
  evidence row may be absent; console `findEvidence` falls back to history (page of 50) and `evidenceCardId` returns `null` when
  absent (no tag, no crash); text is escaped via `untrusted` parts. MCP, REST and webhook only pass the id through.
  Consumers that assume evidence == newest row will read the newer row's price; it also meets the goal (r0 is candidate-met), but
  see SEC-T219-1 for the rows between.
- Multiple platforms: precedence (`met` first) unchanged; look-back is per platform only for platforms whose newest row is
  `unverified`.
- `llms_txt.py` text change is accurate and within the size cap (existing test passes).

## Re-check (T-221 fixes), security-reviewer-logic, 2026-10-07
Verdict: **CLOSED** (no new findings).
- Code read: `policy.py` `_ends_run` / `_agreeing_run(goal, ...)` / `_platform_outcome`. Tests: `test_policy.py test_consensus.py
  test_consensus_api.py test_webhook_delivery.py` = 497 passed. Probes (`/tmp/claude-sec-t219/probe.py`, `probe2.py`) re-run.
- **SEC-T219-1 closed.** R=5000 corroborated, D=5100 honest, N0=5000 attacker now reads `unverified` (evidence N0); D corroborated,
  D disputed and a rejected middle row all read `unverified`. The ending row is kept in the run but can never stand
  (`_classify` gives it a shortfall / `rejected` / `disputed`), so nothing older is reached across it. Own S under a shortfall row
  also reads `unverified`.
- **SEC-T219-2 closed** for rejected rows (run ends). Disputed-root rows: a foreign corroborated row never stands across a newest
  or middle row that rests on a disputed root (probe: `unverified`).
- **Deviation (own claims cross a disputed-root row): safe.** (1) Reading `met` from the reader's own older row hides nothing
  new: a disagreeing, disputed, rejected or goal-missing row still ends the run, and the disputed-root row itself agrees with the
  own row. (2) It matches pre-T219 own-trust: an own row on a disputed root, when newest, reads `met` (§18.13.6; probe 3 equals
  probe 2). Own trust is the reader's own observation, not quorum trust, so a quorum-root dispute does not bear on it. (3) The
  brute-force exclusion of an appended N resting on a disputed root is justified: that state arises from a later dispute of a
  root (S2 trust-lowering event), not from the publish, so it is outside INV-12's "undisputed agreeing publish" and the result is
  the conservative direction, identical to pre-T219. Suggest the §18.13.2 wording say so explicitly (Info).
