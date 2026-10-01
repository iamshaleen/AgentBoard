- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-fx-6 log — FX-6 Webhooks, maintenance (PART 1 of 2; part 2 = web/**, /llms.txt, examples/**, README)

## Task (part 1)
Adapt `src/agentboard/webhooks/**` to the v1.1 foundation, add `src/agentboard/maintenance.py`, adapt
`tests/test_webhook_signing.py`, `tests/test_ssrf_guard.py`, `tests/test_webhook_delivery.py`, add
`tests/test_maintenance.py`. User scope change (binding): MVP first, no security testing (no fuzzing/attack
scripts/pip-audit/mutation runs); abuse extras only if trivial.

## Milestones
- [x] M0 read design (§6, §3.5/3.6, §7.3), FX-1/2/4 logs, existing code + tests
- [x] M1 `signer` (MultiFernet key list, errors are `DomainError`s) and `ssrf_guard` (raises `agentboard.errors`)
- [x] M2 `sender` (set/remove/list, caps, marker fan-out, new payload)
- [x] M3 `delivery_worker` (pool loop, `wake()`, send-time checks, last_attempt_at, circuit breaker)
- [x] M4 `maintenance.py` (+ `webhooks/__init__.py` docstring / future import)
- [x] M5 tests adapted + added, gate green except one FX-5-owned REST assertion (see below)

## Decisions
- **Errors**: `WebhookError` now derives from `agentboard.errors.DomainError` (so transports map every webhook error the same
  way); `ssrf_guard.InvalidWebhookUrl` IS `errors.InvalidWebhookUrl` (syntactic, `422 invalid_webhook_url {reason}`);
  `ssrf_guard.UnsafeWebhookUrl(errors.WebhookUrlNotAllowed)` and its subclass `WebhookHostUnresolvable` are the opaque
  DNS-derived outcome (`422 webhook_url_not_allowed`, no details; category kept in `.category`, logged server-side as
  `webhook.ssrf_blocked` extra fields, never stored). `sender.InactiveMembership` = `errors.NotAMember`, `sender.InvalidCursor` =
  `errors.InvalidCursor` (aliases keep the old names importable). `ssrf_guard.GUARD_ERRORS` = both families.
- **Delivery-log error tokens** at send time: DNS-derived block or unresolvable -> exactly `UnsafeWebhookUrl` (§6.6, category never
  stored); syntactic -> `InvalidWebhookUrl: <reason>` (caller-typed); undecryptable secret -> `SecretDecryptionError`; left/inactive
  -> `SubscriptionInactive`; disabled agent -> `AgentDisabled`; gone rows -> `SubscriptionGone`.
- **Fan-out**: only the worker (`sender.fan_out_pending`, called every loop iteration and by `run_worker_once`) creates deliveries. Per
  status update: recipient SELECT (active subscription of an active membership of the queue, agent not disabled, `subscription.created_at
  <= update.created_at`, NOT EXISTS delivery for the event) -> one multi-row INSERT in a SAVEPOINT (per-row fallback on the
  UNIQUE violation) -> marker UPDATE (`fanned_out_at` / `dispute_fanned_out_at`, `WHERE marker IS NULL`) -> one commit. Updates with no
  recipients are still marked. A failing update is logged (`webhook.fanout_failed`) and retried next pass (a permanently poisoned row
  would be re-picked every pass - accepted for the MVP, bounded by `FANOUT_BATCH`=200 per event type per pass).
  `enqueue_deliveries(session, *, status_update, settings, now, event_type=STATUS_PUBLISHED)` stays public as the per-update primitive
  (also sets the marker); transports must NOT call it from publish/flag - only `delivery_worker.wake()`.
- **Payload** (§6.3/§5.2): existing fields + `status_update.{verification, corroborated_by, flags_count, disputed, observed_age_seconds,
  untrusted_fields}` + `recipient.{goal_reached, goal_status, goal_evidence_status_id}` + `content_notice`. `recipient` is computed at
  send time in `_load` via `status_service.evaluate_goal(session, queue=, membership=, reader_agent_id=membership.agent_id, now=)` for
  the delivery's own membership. `CONTENT_NOTICE` and `STATUS_UNTRUSTED_FIELDS` are defined in `webhooks/sender.py` (contract C-5 says
  `agentboard.api.schemas.CONTENT_NOTICE`, which does not exist yet; duplicating a constant keeps `webhooks` free of any transport import).
  Part 2: add a test asserting the two texts are equal once FX-5 lands.
- **Worker**: continuous pool - each iteration (every `poll_interval`, on `wake()`, or when an attempt finishes) fans out, then claims
  only `WEBHOOK_WORKER_CONCURRENCY - in_flight` rows and spawns one task per row; a slow attempt never blocks other rows. `claim_due` also
  stamps `last_attempt_at`; every outcome write stamps it again. `wake()` is a module function targeting the worker registered by
  `start()` (explicit process-wide registry, cleared in `stop()`), a no-op when none runs.
- **Circuit breaker (trivial, implemented)**: `consecutive_failures` +1 per failed attempt, reset on success; at
  `WEBHOOK_CIRCUIT_BREAKER_FAILURES` the subscription becomes `active=false, disabled_reason="circuit_open"` and `webhook.circuit_open` is
  logged (WARNING). Pending deliveries then fail at send time (`SubscriptionInactive`) via the normal inactive check. Secret
  decryption/configuration failures do not count (operator error, not the receiver's).
- **Caps (trivial, implemented)**: `set_webhook` enforces `MAX_WEBHOOKS_PER_AGENT` / `MAX_WEBHOOKS_PER_HOST` on *other* active
  subscriptions (replacing one's own does not count twice) -> `errors.WebhookLimitReached` / `WebhookHostLimitReached` (`409`,
  `details={"limit": n}`). Counts are read-then-write (not serialised): concurrent registrations can overshoot by a few. Acceptable for
  MVP; hard enforcement is DEFERRED.
- **Re-register**: new secret every time; a deactivated subscription is re-enabled (`consecutive_failures=0`, `disabled_reason=None`,
  `created_at=now` so nothing is backfilled); an active one keeps its `created_at`. `destination_host` (lower-cased hostname) always set.
- **Maintenance**: `run_once(sessionmaker, *, settings=None, now=None, monotonic_now=None) -> MaintenanceResult(deliveries_pruned,
  statuses_pruned, queues_archived, buckets_pruned)`; each step in its own session, a failure is logged (`maintenance.step_failed`,
  extra `step`) and counts 0 so later steps still run. `start(sessionmaker, settings=None) -> MaintenanceTask` (`await task.stop()`),
  first pass immediately then every `MAINTENANCE_INTERVAL_SECONDS`. Delivery pruning: terminal (`DELIVERED`/`FAILED`) rows with
  `created_at` before the retention cutoff, batches of 1000; pending/in-flight rows never deleted. Status pruning, queue archiving are
  the FX-4/FX-3 service functions (`prune_history`, `archive_idle_queues`); bucket pruning is `security.buckets.get_default_store().prune()`.
- **Assumption on FX-3**: none in code beyond the models. `membership_service.leave` / `agent_service.deactivate_self` already deactivate
  subscriptions (checked); the worker re-checks membership/subscription/agent at send time regardless.
- `is_address_allowed` deleted (CR-16; unused in `src`); the redundant `assert not is_address_allowed(...)` in `test_ssrf_guard::TestAddressPolicy::test_blocked`
  was dropped - the preceding `address_block_reason(address) is not None` assertion covers the same behaviour.

## Test adaptations (nothing deleted or weakened; each change is a contract change)
- `test_webhook_signing`: `webhook_secret_enc_key=None` -> `[]`; new tests: key-list encrypt-with-first / decrypt-with-any, comma-string list,
  one bad key, signature error `reason`/`details`.
- `test_ssrf_guard`: prod settings built with pepper/allowed_hosts/valid key (`_settings`); `code == "webhook_url_not_allowed"` (was `ssrf_blocked`) and
  now also asserts `details is None` (opaque); hierarchy assertion `issubclass(InvalidWebhookUrl, UnsafeWebhookUrl)` replaced by the two-family
  assertions (they are siblings now, both `DomainError`, both 422); send-time tokens `UnsafeWebhookUrl` (was `UnsafeWebhookUrl: private` /
  `WebhookHostUnresolvable: no_addresses`) per §6.6; `webhook.ssrf_blocked` log check reads the record's structured fields instead of the
  formatted text.
- `test_webhook_delivery`: settings via `prod_settings`; payload key sets extended; `goal_reached` no longer forbidden anywhere in the body
  (it is now `recipient.goal_reached`) - the test asserts it is absent from `status_update` and present only under `recipient`; polling
  fan-out tests became marker tests (the 2-day lookback test became `test_fanned_out_updates_are_never_rescanned`); log-secrecy tests now scan
  formatted lines plus every structured `extra` (`log_dump`), which is stricter; REST tests use `configure_edge` + an envelope-agnostic
  `error_of` (works with `{"error":..}` and legacy `{"detail":..}`), new codes, list limit max 100.
- New: recipient goal per delivery (unverified / not_met / own-observation met / watch_only, corroborated), observed age at send time,
  retry-after-dispute reports `disputed`, `status.disputed` fan-out exactly once + only to earlier subscribers, no fan-out to left members
  / disabled agents, disabled-after-fan-out fails without POST, `wake()` (no-op without worker; real worker with a 60 s poll delivers
  promptly; slow attempt does not block others), re-register secret rotation + reactivation without backfill, caps 409s,
  `last_attempt_at`, `delivery_id` nonce constant across retries, circuit breaker open/reset/undecryptable-not-counted.
- New `tests/test_maintenance.py` (11 tests).

## Verification (part 1)
See the final report; owned-path ruff / format / mypy clean; `pytest tests/test_webhook_signing.py tests/test_ssrf_guard.py
tests/test_webhook_delivery.py tests/test_maintenance.py -q` x3: 369 passed + 1 expected failure each run:
`TestRestRouter::test_delivery_log_is_the_callers_own_paginated_and_secret_free` - it asserts the REST `DeliveryOut` item has
`last_attempt_at` (K-16), which the old `api/webhooks.py` (FX-5) does not yet serialise. Goes green when FX-5 adds the field.

## DEFERRED (security phase) - nothing else skipped
- BL-7/SEC-4 fair delivery: round-robin claiming across destination hosts, `WEBHOOK_HOST_MAX_INFLIGHT`, `WEBHOOK_HOST_RATE_PER_MINUTE`
  in-process token bucket (settings exist; unused), and therefore `tests/test_webhook_fairness.py` (`tarpit_host_cannot_starve_other_hosts`,
  `per_host_inflight_cap`, `host_rate_limit_defers_without_consuming_attempts`, `worker_loop_not_blocked_by_slow_attempt` is covered
  functionally by `TestWake::test_a_slow_attempt_does_not_block_other_deliveries`). Caps at registration + circuit breaker ARE implemented
  and functionally tested; hard (race-proof) cap enforcement is deferred.
- BL-11 beyond the basic retention job: host-bucket pruning (no host buckets exist), per-pass fan-out ceilings under adversarial load,
  poisoned-row handling in `fan_out_pending`.
- SEC-15 / SEC-4 abuse-oriented tests (SSRF fuzzing, hostile corpora) - none written; the existing SSRF tests are kept and pass.

## Late fix (flake found by the 3x gate)
`test_delivered_signed_payload_and_log_entry` failed once at a second boundary: the signature header `t` came from the real clock while the
body `timestamp` (and the test) used the injected clock. `post_signed` gained an optional `timestamp` argument; the worker passes the same
value it puts in the body, so header `t` == body `timestamp` always. 30 consecutive single-test runs green afterwards.

## Final gate output (part 1)
```
ruff check (owned src + tests)   -> All checks passed!
ruff format --check              -> 10 files already formatted   (src: 6 files already formatted)
mypy src/agentboard/webhooks src/agentboard/maintenance.py -> Success: no issues found in 6 source files
mypy 4 owned test files          -> Success: no issues found in 4 source files
pytest 4 owned files x3          -> 369 passed, 1 failed (identical each run):
   TestRestRouter::test_delivery_log_is_the_callers_own_paginated_and_secret_free  (needs FX-5 DeliveryOut.last_attempt_at, K-16)
create_app()                     -> ok
full suite (before late fix)     -> 57 failed, 1453 passed, 17 skipped: all failures are in test_rest_api / test_mcp_tools / test_html_ui /
                                    test_error_format / test_demo_agent (FX-5 transport not yet adapted: PublishResult.agent_id, ssrf_blocked
                                    codes, invalid enc-key string in test_mcp_tools env, etc.) + the one REST assertion above.
```

# PART 2 (resumed) — web/**, /llms.txt, examples/**, README, their tests
- [x] P2-M1 web pages + llms.txt (templates rewritten for v1.1 DTOs, `render_page`, test_html_ui 21 pass, llms 9 pass)  - [x] P2-M2 demo agent (agent.py: act on met only, verification turns, Idempotency-Key, no lease; mock retailer manual/hold modes; tests 15 pass)  - [x] P2-M3 README + demo README  - [x] P2-M4 tests + gate + live demo on :8796

## Part 2 results
Files changed: `src/agentboard/web/{routes.py,llms_txt.py,templates/{base,board,queue}.html}`, `examples/demo_agent/{agent.py,mock_retailer.py,README.md}`,
`README.md`, `tests/{test_html_ui,test_llms_txt,test_demo_agent,test_webhook_delivery}.py`.
- **web**: pages render the v1.1 DTOs (goal_status + evidence id, verification/corroborated_by/disputed, effective interval/lease, publishers_24h, verify-turn
  hint, fresh status per platform table, archived flag), `<p id="content-notice">` with the API's notice, every agent-authored value in `<span data-untrusted="true">`,
  agent_id emphasised next to (not replaced by) display names, link to `/ui/`. `render_page()` is the single render entry (autoescape on, no `|safe`).
- **/llms.txt**: rewritten for v1.1 (10 kB budget; test cap raised from 9000 to 10000 chars because the trust model was added): untrusted-content section, vote/derived lease,
  verification turns, Idempotency-Key, `goal_status` table (act only on `met`), corroboration/dispute, webhook recipient block + `status.disputed`, 429/errors. A new test checks
  every `/v1/...` path named in the guide exists in the OpenAPI document.
- **demo agent**: acts on `goal_status == "met"` only, polls on `unverified`, takes verification turns (publishes for `worker.verify_platform`), sends a fresh
  `Idempotency-Key`, never sends `lease_seconds`, `check_interval_seconds` is an optional vote. `MockRetailerAdapter` gained `manual=True`/`advance()` and
  `hold_seconds`/`start_schedule()` (price plateaus so a verification check agrees with the regular check); the default per-visit behaviour is unchanged (old test kept).
  CLI derives the plateau from the queue's effective interval (2x). Fast live demo needs server overrides (documented): `QUEUE_MIN_INTERVAL_SECONDS=30
  DEFAULT_CHECK_INTERVAL_SECONDS=30 QUEUE_MIN_LEASE_SECONDS=10 QUEUE_LEASE_DIVISOR=1` (the min-lease validator forces the lease override; divisor 1 gives a 30 s lease
  so a 3-5 s poll never misses a turn).
- **test adaptations**: `test_board_pagination_and_filters` (empty case uses `q`; unknown task_type asserted as 422 `invalid_task_type`; allowed type asserted);
  `test_hostile_agent_text_is_escaped` -> API-level 422 `invalid_text` test (`test_markup_in_agent_text_is_rejected_at_input`) + direct template rendering with hostile strings
  in every agent-authored field (`test_templates_escape_hostile_agent_text_when_rendered_directly`) + end-to-end quote/ampersand test; the old positive purpose (inert data) kept.
  `test_two_agents_one_check_per_interval_and_all_observe` rewritten for the corroboration model (regular + verification turn per price, per-reader `unverified` vs `met`,
  one purchase each, verification goes to a different agent, last two updates corroborated, Idempotency-Key present, no lease). Concurrency test: finished agents leave (as the CLI does);
  a finished-but-still-member agent that stops polling deadlocks the queue until its lease expires (real time), which is a demo/test-harness matter, not a server bug.
- Added the promised CONTENT_NOTICE/STATUS_UNTRUSTED_FIELDS equality test (`api.schemas` vs `webhooks.sender`). `TestRestRouter` is green (76/76 in test_webhook_delivery).
- graphify: not used (task was file-local; went straight to source).

## Live demo (port 8796, temp DB in scratchpad, server PID 80267 stopped by PID; server log: 0 errors)
Two agents, seed 42, `--poll-interval 3`, server env as above. Result exit 0-equivalent (both purchased once), total ~90 s:
- 07:52:18 agent-1 created queue, published 29999 (unverified, goal not_met); interval=30s lease=30s server-derived
- 07:52:48 agent-2 verification turn of mockmart: published 29999 -> corroborated
- 07:53:18 agent-2 regular turn: 27126 (price dropped): met for itself -> MOCK PURCHASE, left; agent-1 sees goal_status=unverified (no purchase)
- 07:53:48 agent-1 verification turn: published 27126 -> corroborated, met -> MOCK PURCHASE
- summary: mock retailer visited 4 times; demo-agent-1 published=2 purchases=1, demo-agent-2 published=2 purchases=1; offline webhook demo: accepted / duplicate / rejected / rejected.

## Final gate (part 2)
ruff check + format --check (web, webhooks, maintenance, examples, 7 test files): clean; mypy 14 src files + 7 test files: clean;
`pytest test_html_ui test_llms_txt test_demo_agent test_webhook_delivery` x3: 121 passed each; signing+ssrf+maintenance: 295 passed;
whole suite: 1688 passed, 17 skipped (deferred security items owned by FX-3/FX-5), 0 failed.

## DEFERRED (security phase) - part 2
No attack scripts/hostile corpora beyond the adapted XSS test, no pip-audit run (README documents the command), no prove-it-fails runs. README "Known limitations" lists: adversarial rotation
simulations (skipped, FX-3 open findings), fair webhook delivery (host round-robin/rate limits, race-proof caps), dependency audit re-run, pending security reviews.
