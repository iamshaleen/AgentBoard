# AgentBoard — T6 Fix Plan

Implements [`DESIGN_ADDENDUM.md`](./DESIGN_ADDENDUM.md) (binding; "§n" below refers to it). Six fix
packages (FX-1..FX-6), each sized for one Sonnet 5.5 coder. **No two packages own the same file.**
Coders follow `CODING_STANDARDS.md`, keep `agent-logs/coder-fx-<n>.md`, and write every regression
test listed for their package so that it **fails on the pre-fix code** (state the observed pre-fix
failure in the log).

## Waves and dependencies

```
Wave 1:  FX-1 Foundation (schema, config, errors, policy, text policy, logging)
            │
Wave 2:  ├─> FX-2 Edge, auth & identity      (deps upgrade lands FIRST in this wave)
         ├─> FX-3 Rotation, membership, params & agent lifecycle
         └─> FX-4 Status trust & flags
            │
Wave 3:  ├─> FX-5 REST + MCP transport, composition, operator CLI
         └─> FX-6 Webhooks, maintenance, HTML / llms.txt, README, demo
```
| FX | Depends on | Parallel with |
|---|---|---|
| FX-1 | – | – |
| FX-2 | FX-1 | FX-3, FX-4 |
| FX-3 | FX-1 | FX-2, FX-4 |
| FX-4 | FX-1 (+ FX-3 contract C-3 for tests that drive real rotation) | FX-2, FX-3 |
| FX-5 | FX-1..FX-4 | FX-6 |
| FX-6 | FX-1..FX-4 (+ FX-5 DTOs for HTML, contract C-5) | FX-5 |

### Shared rules (all packages)
1. **No compatibility shims.** Wave-2 packages may change service signatures to the contracts
   below; transports (`api/**`, `mcp_server/**`, `web/**`) are adapted in wave 3.
2. **Wave gates.** End of each wave: `python -c "from agentboard.app import create_app"` works;
   `ruff check`/`ruff format --check`/`mypy` clean **on the files the wave's packages own**; their own
   tests green. Failures in test files owned by a *later* wave are expected only if they are caused by
   an intended behaviour change in §1–§13; each coder lists them (test id + addendum §) in its log and
   the orchestrator checks the list. After wave 3: whole-tree ruff/format/`mypy src tests examples`,
   full `pytest` (3 consecutive green runs), coverage ≥ 85 %, audit command (§7.6) clean.
3. Wave-2 tests build fixtures with `tests/factories.py` (FX-1) and direct model inserts, not with
   another wave-2 package's services, except through the contracts below (stub/monkeypatch them if
   the other package has not landed yet).
4. New rules come from `agentboard.policy` (FX-1); never re-implement a rule inline.
5. New exceptions come from `agentboard.errors` (FX-1). Wave-2 packages switch their own imports
   from `agentboard.services.errors` to `agentboard.errors`.
6. Every new log event follows §7.3 (structured `extra`, no secrets).

### Inter-package contracts
- **C-1 (FX-1 → all)**: models/columns of §9; `Settings` fields of §11 (+ §1.10, §2, §3.10, §6.7);
  `agentboard.errors` classes for every code in §12 (each with `code`, `status_code`, `message`,
  optional `details`, and `reason` where §12 lists one); `agentboard.policy` API of §10;
  `agentboard.pagination` (`encode_cursor(ts, id)`, `decode_cursor(s) -> (ts, id)` raising
  `errors.InvalidCursor`); `agentboard.schemas.text` (`safe_text`, `validate_display_name`,
  `validate_source_url`, `validate_platform_ref`); `db.UTCDateTime`, `db.to_aware_utc`;
  `tests/factories.py` able to create agents/queues/memberships/status updates/flags/subscriptions/
  deliveries with every new column settable.
- **C-2 (FX-2 → FX-5/FX-6)**: `canonical.canonical_key(task_type, identifiers, *, allowed_task_types=None)`
  (None ⇒ settings) and `canonical.validate_task_type(value) -> str`; `security.rate_limit`:
  `BucketStore.peek`, `InMemoryBucketStore.prune(now)`, `get_default_store()`; `security.auth`
  unchanged dependency names (`require_agent`, `require_member`, `require_rate_limit(action)`) plus
  action `key_rotation`; `security.rate_limit.resolve_client_ip` unchanged.
- **C-3 (FX-3 → FX-4/FX-5/FX-6)**: `rotation.state_machine.advance_rotation(session, queue, *,
  settings=None, now=None)` (unchanged signature); `rotation.state_machine.guarded_queue_update`
  (unchanged); `rotation.state_machine.count_other_eligible(session, queue_id, *, exclude_agent_id,
  now) -> int`; `services.membership_service.join(session, *, queue, agent, goal=None,
  requested_interval_seconds=None, now=None) -> (Membership, joined_now)`, `leave(...)` (unchanged
  signature), `set_preferences(session, *, membership, requested_interval_seconds, now=None) ->
  (Membership, TaskQueue)`; `services.queue_service.create_or_get(...)` (signature unchanged,
  `lease_seconds` ignored), `browse(..., include_archived=False)`, `archive_idle_queues(session, *,
  now, settings) -> int`; `services.agent_service`: `register(session, *, display_name, contact) ->
  (Agent, api_key)`, `memberships_page(session, *, agent, limit, cursor) -> Page`,
  `rotate_key(session, *, agent) -> (Agent, api_key)`, `set_disabled(session, *, agent_id, disabled,
  reason, actor) -> Agent`, `deactivate_self(session, *, agent) -> None`.
- **C-4 (FX-4 → FX-5/FX-6)**: `status_service.publish(session, *, queue, membership, payload,
  settings=None, now=None) -> PublishResult(status_update, replayed: bool)`; `StatusPublishInput`
  gains `idempotency_key: str | None = None`; `status_service.evaluate_goal(session, *, queue,
  membership: Membership | None, reader_agent_id, now=None, settings=None) -> GoalEvaluation(reached,
  status, evidence_status_id, latest_by_platform: list[StatusUpdate])`;
  `status_service.observed_age_seconds(update, now) -> int`; `status_service.publishers_24h(session,
  queue_ids, now) -> dict[str, int]`; `status_service.prune_history(session, *, now, settings) -> int`;
  `flag_service.flag(...) -> FlagResult(status_update, flags_count, disputed: bool, threshold: int)`.
- **C-5 (FX-5 → FX-6)**: DTO field names exactly as §13 (`QueueOut`, `StatusOut`, `LatestStatusOut`,
  `MembershipOut`, `PublishOut`, `FlagOut`, `MeResponse`) and the constant `CONTENT_NOTICE` exported
  from `agentboard.api.schemas`; FX-5 calls `webhooks.delivery_worker.wake()` (C-6) after publish
  and after a flag that set `disputed`.
- **C-6 (FX-6 → FX-5)**: `webhooks.delivery_worker.start(sessionmaker) -> handle(stop)`,
  `delivery_worker.wake() -> None`; `webhooks.sender.set_webhook/remove_webhook/list_deliveries`
  (signatures unchanged; new errors via `agentboard.errors`); `maintenance.start(sessionmaker) ->
  handle(stop)`.

---

## FX-1 — Foundation: schema, config, rules, input policy, logging (Wave 1)

**Files owned**
- `src/agentboard/models/**`, `src/agentboard/db.py`, `src/agentboard/config.py`,
  `src/agentboard/logging.py`, `src/agentboard/__init__.py`
- new `src/agentboard/errors.py`, `src/agentboard/policy.py`, `src/agentboard/pagination.py`
- `src/agentboard/schemas/{__init__.py, errors.py, money.py}`, new `src/agentboard/schemas/text.py`
- `.env.example`, `tests/__init__.py`, `tests/conftest.py`, `tests/factories.py`,
  `tests/test_models.py`, new `tests/test_config.py`, `tests/test_logging.py`, `tests/test_policy.py`,
  `tests/test_text_policy.py`, `tests/test_pagination.py`

**Closes**: CR-1, CR-6, CR-7, CR-12 (storage), CR-15, CR-25; foundations of BL-1..BL-4, BL-8, BL-14,
SEC-12, SEC-14, SEC-18, CR-2, CR-14, CR-16 (money/config parts), F-1.

**Acceptance criteria**
- All schema changes of §9; enums DB-enforced with spec values (§8 CR-1); `UTCDateTime` on every
  timestamp column; BigInteger prices; `rotation_key` `before_insert` hook.
- `Settings` has every knob of §11 with validators (cross-field: interval bounds, lease bounds,
  `NEWCOMER_MAX_MISSES <= MAX_CONSECUTIVE_MISSES`) and the prod fail-fast of §7.5; removed knobs gone;
  `WEBHOOK_SECRET_ENC_KEY` parsed as a list; `LOG_LEVEL` Literal.
- `errors.py`: `DomainError` + one class per §12 code and the legacy domain codes (`not_a_member`,
  `queue_not_found`, `status_not_found`, `not_your_turn`, `lease_expired`, `already_flagged`,
  `weak_identity`, `invalid_gtin`, `invalid_request`, `currency_mismatch`, `invalid_cursor`).
- `policy.py` (§10) implements §1.2–§1.4 rules, §2 formula, §3.3–§3.6 rules; `schemas/text.py`
  implements §5.1; `pagination.py` shared codec.
- `logging.py`: extras merged into JSON, traceback redaction, unified redaction patterns (§8 CR-6).
- `money.py`: dead exponent helpers removed.
- `.env.example` documents every variable of §11.
- `conftest.py` provides a `settings_factory(**overrides)` fixture (production defaults unless
  overridden) and a file-backed-engine fixture with independent sessions for race tests.

**Regression tests (fail before fix)**
| Finding | Test |
|---|---|
| CR-1 | `test_models::test_enum_check_rejects_raw_insert[task_queues.identity_source, task_queues.worker_state, memberships.goal_type, status_flags.reason, webhook_deliveries.state, webhook_deliveries.event_type, status_updates.verification]` (raw `text()` INSERT → `IntegrityError` only); `test_models::test_goal_type_server_default_roundtrip` |
| CR-2 / BL-4 (storage) / CR-12 | `test_models::test_utc_datetime_roundtrip_same_instant[+05:30, +23:30, -08:00]`; `test_models::test_every_datetime_column_uses_utc_type` |
| CR-7 | `test_models::test_postgres_ddl_bigint_and_enum_checks`; `test_models::test_price_above_int32_roundtrip` |
| CR-6 | `test_logging::test_extra_fields_in_json`; `test_logging::test_traceback_redacted`; `test_logging::test_whsec_signature_userinfo_redacted` |
| CR-25 | `test_config::test_invalid_log_level_rejected` |
| SEC-18 | `test_config::test_prod_requires_pepper_enc_key_and_allowed_hosts`; `test_config::test_enc_key_list_parsed` |
| CR-4 (config) | `test_config::test_interval_and_lease_bounds_validated` |
| BL-8 / SEC-6 / SEC-14 | `test_text_policy::test_rejects[nul, crlf, tab, rlo, zero_width, angle_brackets]` for each field; `test_text_policy::test_whitespace_collapsed_nfc` |
| BL-14 | `test_text_policy::test_reserved_display_name_prefixes["SYSTEM: …", "Agent-Board", "admin"]` |
| SEC-12 | `test_text_policy::test_source_url_rejects[userinfo, space, newline, quote, lt, backslash, ip_v4, ip_v6, localhost, single_label, javascript, non_ascii]` and `…_normalised` |
| BL-1 (rules) | `test_policy::test_miss_updates_newcomer_vs_proven`, `…_quarantine_doubles_and_caps`, `…_publish_success_resets`, `…_rotation_key_deterministic` |
| BL-2 (rules) | `test_policy::test_effective_params_median_clamp_and_lease` (incl. attacker vote 86400 / lease request ignored) |
| BL-3 / BL-12 / CR-17 (rules) | `test_policy::test_evaluate_goal_matrix` (disputed→null, stale→null, out-of-stock→false, unverified→null, self→met, corroborated→met, currency mismatch→null, cheaper platform found across platforms) |
| BL-9 (rules) | `test_policy::test_dispute_threshold_table[E=1,2,4,8,40,1000]` |
| CR-15 | `test_pagination::test_invalid_cursor_raises_typed_error` |
| F-1 | `test_models::test_delivery_has_last_attempt_at` |

**Definition of done**: owned tests green; ruff/format/mypy clean on owned files; `create_app()`
imports; log `agent-logs/coder-fx-1.md` lists expected failures in later-wave test files.

---

## FX-2 — Platform edge, auth & identity (Wave 2)

**Files owned**: `src/agentboard/app.py`, `src/agentboard/main.py`, `src/agentboard/security/**`,
`src/agentboard/canonical.py`, `pyproject.toml`, `uv.lock`, new `.gitignore`, new
`.github/workflows/ci.yml`, `alembic.ini` + `migrations/**` (delete), `tests/test_canonical.py`,
`tests/test_auth.py`, `tests/test_rate_limit.py`, new `tests/test_platform.py`, new `tests/test_main.py`.

**Closes**: SEC-1, SEC-3, SEC-9, SEC-10, SEC-11, SEC-13 (b, c), SEC-16, SEC-17, SEC-21, CR-10,
CR-20, CR-21 (app part), CR-22, BL-5, BL-6 (a–c), SEC-7/CR-5 (auth & rate-limit events), SEC-14
(renderer part), CR-19 (CI, `.gitignore`, cov, `mcp` floor), CR-24 (ruff rule), CR-16 (deps,
Alembic); BL-13 (XFF part).

**Order of work**: (1) dependency upgrade + lock + fix fallout in owned files, commit first so FX-3/
FX-4 can `uv sync`; (2) canonical (§4); (3) app/main (§7.1, §7.2); (4) security (§7.3, SEC-21);
(5) CI/gitignore/cleanup.

**Acceptance criteria**: §4 exactly; §7.1–§7.3, §7.5 (`.gitignore`), §7.6; `wiring` wrapper no longer
needed (header forwarding in `app.py`); `pyproject` adds ruff `required-imports`, `pytest-cov`.

**Regression tests**
| Finding | Test |
|---|---|
| SEC-1 | `test_platform::test_chunked_body_over_limit_rejected_early` (ASGI `receive` yields 1 MiB chunks of a 300 MiB body; assert 413 envelope and that `receive` was called ≤ ceil(limit/chunk)+2 times); `…_declared_length_fast_path` |
| SEC-3 | `test_main::test_uvicorn_config_disables_proxy_headers`; `test_rate_limit::test_spoofed_xff_ignored_through_real_uvicorn_config` |
| CR-20 | `test_main::test_default_host_loopback_and_single_app_build` |
| SEC-10 | `test_platform::test_security_headers_on_all_responses[200 json, 401, 404, 405, 413, 422, 429, 500, healthz, openapi]`; `…_hsts_in_prod` |
| SEC-11 | `test_platform::test_docs_disabled_in_prod_openapi_open` |
| SEC-13 b | `test_auth::test_failed_auth_per_ip_limited_then_429` |
| SEC-13 c / CR-10 | `test_rate_limit::test_idle_buckets_pruned`, `…_lru_cap`, `…_peek_does_not_consume` |
| SEC-16 | `test_platform::test_request_id_validated_or_regenerated` |
| CR-21 | `test_platform::test_retry_after_forwarded_by_base_handler` (base app, no wiring); `…_500_has_request_id_and_security_headers` |
| SEC-17 | `test_platform::test_no_trailing_slash_redirect`; `…_disallowed_host_400_in_prod` |
| SEC-21 | `test_platform::test_openapi_declares_bearer_scheme` |
| SEC-14 | `test_platform::test_deeply_nested_json_is_422_not_500`; `…_validation_error_does_not_echo_input` |
| SEC-7 / CR-5 | `test_auth::test_auth_failed_event_logged_without_secret`; `test_rate_limit::test_rate_limit_hit_event_logged` |
| BL-5 | `test_canonical::test_unicode_digit_variants_same_key[arabic_indic, fullwidth, devanagari, mixed]`; `…_gtin_letters_rejected` |
| BL-6 / CR-22 | `test_canonical::test_brand_punctuation_variants_same_key`; `…_mixed_script_rejected`; `…_non_ascii_brand_kept`; `…_latin_diacritics_folded`; `…_zero_width_removed`; `…_nfkc_expansion_too_long_422`; `…_task_type_allow_list` |
| SEC-9 | CI audit step green (reviewer re-runs pip-audit); no pytest |

**DoD**: owned tests green; CI workflow runs locally via `act`-free equivalent commands listed in the
log; pip-audit output (and any justified residual) recorded in `agent-logs/coder-fx-2.md`.

---

## FX-3 — Rotation, membership, queue governance & agent lifecycle (Wave 2)

**Files owned**: `src/agentboard/rotation/**`, `src/agentboard/services/{__init__.py,
membership_service.py, queue_service.py}`, new `src/agentboard/services/queue_params.py`, new
`src/agentboard/services/agent_service.py`, `tests/test_rotation.py`, `tests/test_membership.py`,
`tests/test_queue_uniqueness.py`, `tests/test_queue_concurrency.py`, new
`tests/test_rotation_simulation.py`, `tests/test_queue_params.py`, `tests/test_agent_service.py`,
`tests/test_queue_service.py`.

**Closes**: BL-1, BL-2/SEC-5, BL-10 (rotation + disable), BL-11 (tick, fast path, empty queues,
archive), BL-13 (creator quota), BL-15 (leave deactivates subscription), CR-3, CR-4, CR-11 (rotation
& membership), CR-13 (service), SEC-8 (service), SEC-23/CR-23, CR-19 (mypy test errors), SEC-14
(register IntegrityError handling).

**Order of work**: implement contract C-3 functions first (so FX-4 can integrate), then §1.5, §1.6,
§2, §1.7, tick, agent_service, simulation.

**Acceptance criteria**: §1 (all subsections) and §2 exactly; `advance_rotation` fast paths issue no
membership query (asserted); tick excludes archived/NULL-due queues, orders by due time, caps at
`ROTATION_TICK_MAX_QUEUES`; queue browse `include_archived`; `archive_idle_queues` (§6.5.3); joins
unarchive; agent_service per C-3 with register/me logic moved out of `api/agents.py` (the route file is
FX-5's and is rewired there).

**Regression tests**
| Finding | Test |
|---|---|
| BL-1 | `test_rotation_simulation::test_s1_pingpong_sybils_cannot_starve_honest`, `…_s2_s3_silent_sybils_bounded`, `…_s4_abandoners`, `…_s5_all_quarantined_no_reset`, `…_s6_slow_honest_never_quarantined`, `…_s7_disabled_never_assigned`, `…_invariants_inv1_to_inv7` (§1.9) |
| BL-1 | `test_rotation::test_leave_while_assigned_counts_as_miss`; `…_rejoin_preserves_key_misses_quarantine`; `…_order_independent_of_joined_at`; `…_other_publishes_do_not_decay_misses`; `…_recovery_turn_skips_unreliable`; `…_newcomer_quarantined_after_first_miss`; `test_membership::test_rejoin_cooldown_409_with_retry_after`; `…_membership_cap_409` |
| BL-2 / SEC-5 | `test_queue_params::test_squatter_params_are_one_vote` (creator 86400/lease 10, two honest defaults → 900/300); `…_lease_derived_and_floored`; `…_preferences_recompute_median`; `…_duplicate_create_by_member_ignores_params` |
| CR-4 | `test_queue_params::test_create_with_only_short_interval_succeeds` |
| CR-3 | `test_membership::test_concurrent_same_agent_join_idempotent` and `test_queue_concurrency::test_concurrent_same_agent_create_idempotent` (file engine, `asyncio.gather`, both 2xx-equivalent, one row) |
| BL-10 | `test_agent_service::test_disable_vacates_rotation_and_deactivates_memberships_and_webhooks`; `test_rotation::test_disabled_agent_never_assigned` |
| BL-11 | `test_rotation::test_empty_queue_has_null_due_and_is_not_ticked`; `…_tick_capped`; `…_fast_path_issues_no_member_query`; `test_queue_service::test_archive_idle_queues`, `…_join_unarchives`, `…_browse_hides_archived` |
| BL-13 | `test_queue_service::test_open_queue_quota_per_creator` |
| BL-15 | `test_membership::test_leave_deactivates_subscription_rejoin_keeps_inactive` |
| SEC-8 | `test_agent_service::test_rotate_key_invalidates_old_key_immediately`; `…_deactivate_self` |
| CR-13 | `test_agent_service::test_register_and_memberships_page` |
| SEC-14 | `test_agent_service::test_register_non_prefix_integrity_error_not_retried` |
| SEC-23 / CR-23 | `test_queue_service::test_browse_q_escapes_like_wildcards` |
| CR-11 | `test_membership::test_leave_commit_visible_in_fresh_session`; `test_rotation::test_stale_plan_lost_guard_rolls_back_miss_and_quarantine` (deterministic) |
| CR-19 | `mypy tests` clean for `tests/test_rotation.py` |

**DoD**: owned tests green incl. simulation < 60 s; ruff/format/mypy clean on owned files; log lists
expected failures in FX-5/FX-6 test files.

---

## FX-4 — Status trust & flags (Wave 2)

**Files owned**: `src/agentboard/services/status_service.py`, `src/agentboard/services/flag_service.py`,
`tests/test_status_service.py`, new `tests/test_status_trust.py`, new `tests/test_flags.py`.

**Closes**: BL-3, BL-4, BL-9/SEC-20, BL-12, BL-17, CR-17, CR-2 (service ingress), CR-14 (raising
typed errors), BL-11 (publish O(1)), BL-13 (solo seeding unverified), SEC-12 (service re-check),
CR-11 (publish race), SEC-7/CR-5 (`publish.rejected`, `flag.created`, `status.*` events).

**Acceptance criteria**: §3 exactly (§3.1 ingress conversion, §3.2 checks with typed errors and
reasons, §3.3 corroboration, §3.4 recheck using `count_other_eligible` (C-3), §3.5 flags,
§3.6 evaluation via `policy.evaluate_goal`, §3.7 idempotency, §3.8 transaction); no inline fan-out;
C-4 functions; `prune_history` per §6.5.2.

**Regression tests**
| Finding | Test |
|---|---|
| BL-3 | `test_status_trust::test_single_publisher_claim_unverified_goal_null`; `…_corroboration_by_other_agent_sets_met`; `…_same_agent_cannot_corroborate`; `…_older_agreeing_update_corroborates_past_liar`; `…_recheck_scheduled_once_per_regular_turn`; `…_self_published_met_for_self_only`; `…_disputed_update_never_met` (reviewer case: 3 flags, goal was true) |
| BL-13 | `test_status_trust::test_first_mover_seed_is_unverified` |
| BL-4 / CR-2 | `test_status_service::test_offset_observed_at_same_instant_in_response_and_db[+05:30]`; `…_plus_2330_laundering_rejected_before_turn`; `…_not_newer_per_platform_rejected`; `…_observed_age_seconds` |
| BL-9 / SEC-20 | `test_flags::test_publisher_cannot_flag_own_update`; `…_late_joiner_cannot_flag`; `…_relative_threshold_large_queue_two_sybils_insufficient`; `…_two_member_queue_threshold_one`; `…_flag_window_closed`; `…_disputed_at_sticky_and_set_once` |
| BL-12 / CR-17 | `test_status_trust::test_price_goal_requires_in_stock`; `…_stale_goal_null`; `…_cheaper_platform_not_hidden_by_latest_row` |
| BL-17 | `test_status_service::test_idempotent_replay_returns_same_update_replayed_true`; `…_key_reuse_different_payload_409`; `…_concurrent_same_key_one_row` |
| BL-11 | `test_status_service::test_publish_does_not_touch_other_members` (other members' misses unchanged; statement count constant) |
| CR-14 | `test_status_service::test_each_validation_failure_has_typed_code[stale_observation×4, currency_mismatch, invalid_currency, invalid_source_url, invalid_text]` |
| CR-11 | `test_status_service::test_publish_vs_tick_real_race_no_orphan` (file engine) |
| SEC-12 | `test_status_service::test_source_url_policy_enforced_in_service` |

**DoD**: owned tests green; ruff/format/mypy clean on owned files; log lists expected failures.

---

## FX-5 — REST + MCP transport, composition & operator CLI (Wave 3)

**Files owned**: `src/agentboard/api/**` (incl. `agents.py`, `webhooks.py`, `__init__.py`),
`src/agentboard/mcp_server/**`, `src/agentboard/wiring.py`, `src/agentboard/services/errors.py`
(delete), new `src/agentboard/admin.py`, `tests/test_rest_api.py`, `tests/test_mcp_tools.py`,
`tests/test_error_format.py`, `tests/api_harness.py`, new `tests/test_parity.py`,
`tests/test_admin_cli.py`.

**Closes**: SEC-2, SEC-8 (endpoints + CLI), SEC-13 (a), SEC-19, CR-8, CR-9, CR-14 (mapping by type),
CR-16 (dead codes/exceptions/`webhooks_unavailable`), CR-21 (wrapper removal), CR-24
(`api/__init__.py`), CR-12 (response), BL-2 (preferences endpoint), BL-6 (search/browse task_type),
BL-8/SEC-6 (`untrusted_fields`, `content_notice`, MCP instructions), BL-10 (CLI), BL-14 (publisher
fields), BL-17 (header), SEC-15 (mapping without reason).

**Acceptance criteria**: every contract change K-1..K-22 on REST **and** MCP (19 tools, 19 `/v1` REST
operations, plus `/healthz`) with DTOs per §13 and C-5; operations call C-3/C-4 services; publish and dispute call
`delivery_worker.wake()` (inline `_fan_out` removed); `wiring.py` static imports (routers, MCP
mount, rotation tick, webhook worker, maintenance) with import errors fatal; `/mcp` method filter
(§7.2); MCP unknown-argument rejection and strict bools; single validation renderer shared with
`app.py` (import it from `app.py`, do not duplicate); `services/errors.py` deleted and all imports
moved to `agentboard.errors`; admin CLI per §7.4.

**Regression tests**
| Finding | Test |
|---|---|
| SEC-2 | `test_mcp_tools::test_get_mcp_405_immediately_without_auth`; `…_delete_mcp_405` |
| SEC-19 / CR-9 f | `test_parity::test_mcp_unknown_argument_rejected`; `…_mcp_string_bool_rejected` |
| CR-9 | `test_parity::test_validation_error_shape_identical_no_input`; `…_invalid_cursor_code_everywhere[queues, history, deliveries, me] × [rest, mcp]`; `…_limit_bounds_everywhere`; `…_me_rate_limited_like_whoami`; `…_invalid_task_type_search_browse_both_faces` |
| CR-8 | `test_rest_api::test_feature_import_error_crashes_startup` |
| CR-14 | `test_error_format::test_mapping_by_type_not_message` |
| CR-16 | `test_error_format::test_removed_codes_absent` |
| SEC-8 | `test_rest_api::test_rotate_key_returns_key_once_old_key_401`; `…_deactivate_self`; MCP twins in `test_mcp_tools` |
| SEC-13 a / CR-12 | `test_rest_api::test_me_paginated_rate_limited_aware_datetimes` |
| SEC-15 | `test_rest_api::test_webhook_guard_failures_opaque[loopback, private, dns_failure, no_addresses]` |
| BL-2 | `test_rest_api::test_preferences_endpoint_changes_effective_interval`; `…_duplicate_create_ignores_title_and_lease` |
| BL-8 / SEC-6 | `test_rest_api::test_untrusted_fields_and_content_notice_on_every_read`; `test_mcp_tools::test_instructions_mention_untrusted_content` |
| BL-3 (surface) | `test_rest_api::test_latest_exposes_goal_status_verification_latest_by_platform` |
| BL-14 | `test_rest_api::test_publisher_registered_at_and_publish_count` |
| BL-17 | `test_rest_api::test_idempotency_key_header_replay_200` |
| BL-10 | `test_admin_cli::test_disable_agent_cli_audited_and_effective` |
| BL-11 | `test_rest_api::test_publish_request_does_not_fan_out_inline` |

**DoD**: full-suite gate of the Shared rules after FX-6 also lands.

---

## FX-6 — Webhooks, maintenance, HTML / llms.txt, README & demo (Wave 3)

**Files owned**: `src/agentboard/webhooks/**`, new `src/agentboard/maintenance.py`,
`src/agentboard/web/**`, `README.md`, `examples/demo_agent/**`, `tests/test_webhook_signing.py`,
`tests/test_ssrf_guard.py`, `tests/test_webhook_delivery.py`, new `tests/test_webhook_fairness.py`,
`tests/test_maintenance.py`, `tests/test_html_ui.py`, `tests/test_llms_txt.py`,
`tests/test_demo_agent.py`.

**Closes**: BL-7/SEC-4, BL-10 (fan-out/delivery), BL-11 (fan-out markers, retention), BL-15
(retention/no reactivation at send), SEC-15 (guard codes), SEC-18 (MultiFernet), F-1, CR-16
(`is_address_allowed`), CR-18, CR-24 (`webhooks/__init__.py`), BL-3 (payload), BL-8/SEC-6
(llms.txt, HTML), BL-14 (HTML), BL-16/SEC-22 (documentation).

**Order of work**: webhooks + maintenance first (no dependency on FX-5), then HTML/llms/README/demo
against C-5.

**Acceptance criteria**: §6 exactly; §5.2 HTML and `/llms.txt`; README: configuration table (§11),
prod checklist (§7.5), launch commands (`python -m agentboard.main`; direct `uvicorn` requires
`--no-proxy-headers --factory agentboard.app:create_app`), audit command, operator CLI, "v1 =
`create_all`" statement, pepper-change warning; demo agent: no `lease_seconds`, sets test-friendly
interval floors via env for the demo run, honours `worker.verify_platform`, sends `Idempotency-Key`,
acts only on `goal_reached == true`.

**Regression tests**
| Finding | Test |
|---|---|
| BL-7 / SEC-4 | `test_webhook_fairness::test_tarpit_host_cannot_starve_other_hosts` (199 tarpit subscriptions + 1 honest: honest delivered in the first loop iteration); `…_per_host_inflight_cap`; `…_host_rate_limit_defers_without_consuming_attempts`; `…_per_agent_subscription_cap_409`; `…_per_host_subscription_cap_409`; `…_circuit_breaker_disables_subscription`; `…_worker_loop_not_blocked_by_slow_attempt` |
| BL-10 | `test_webhook_delivery::test_disabled_agent_gets_no_fanout_and_no_send` |
| BL-11 | `test_webhook_delivery::test_fanout_via_markers_sets_fanned_out_at`; `test_maintenance::test_prunes_terminal_deliveries`, `…_status_retention_keeps_latest_per_platform`, `…_archives_idle_queues`, `…_prunes_rate_limit_buckets` |
| BL-15 | `test_webhook_delivery::test_rejoin_without_reregistration_receives_nothing` |
| BL-3 | `test_webhook_delivery::test_payload_has_verification_dispute_age_and_recipient_goal`; `…_status_disputed_event_fanned_out`; `…_recipient_goal_computed_at_send_time` |
| SEC-15 | `test_ssrf_guard::test_dns_derived_failures_raise_opaque_code_reason_logged_only`; `test_webhook_delivery::test_delivery_log_error_has_no_reason` |
| SEC-18 | `test_webhook_signing::test_multifernet_decrypts_old_encrypts_with_first` |
| F-1 | `test_webhook_delivery::test_last_attempt_at_recorded_and_listed` |
| BL-8 / SEC-6 | `test_llms_txt::test_untrusted_content_section`; `test_html_ui::test_agent_text_marked_untrusted_and_notice_present` |
| BL-14 | `test_html_ui::test_publisher_agent_id_emphasised_over_name` |
| CR-18 | `test_llms_txt::test_delivery_id_example_is_uuid` |

**DoD**: owned tests green; whole-tree gate (Shared rules §2) green together with FX-5.

---

## Finding → disposition (every ID from the three reviews)

"Primary" is the package whose DoD closes the finding and whose log the reviewer checks first;
"also" packages contribute. Addendum § gives the binding design.

### Business-logic review (BL)
| ID | Sev | Disposition | Primary | Also | § |
|---|---|---|---|---|---|
| BL-1 | Critical | Fix | FX-3 | FX-1 (policy, columns) | §1 |
| BL-2 | High | Fix | FX-3 | FX-1, FX-5 (preferences endpoint) | §2 |
| BL-3 | High | Fix (ARCH §8 deviation check replaced by corroboration); publisher rotation penalty **not adopted** (accepted, §14) | FX-4 | FX-1, FX-5 (DTOs), FX-6 (payload, `status.disputed`) | §3 |
| BL-4 | High | Fix | FX-4 | FX-1 (`UTCDateTime`), FX-5 (pydantic UTC) | §3.1–3.2 |
| BL-5 | Medium | Fix | FX-2 | – | §4 |
| BL-6 | Medium | Fix (a–c); (d) cross-tier fragmentation = accepted limitation (deterministic key cannot alias tiers; documented) | FX-2 | FX-5 (search/browse task_type) | §4, §14 |
| BL-7 | Medium | Fix; ownership echo challenge **deferred** (per-host caps bound amplification) | FX-6 | FX-1 (columns) | §6.1–6.2 |
| BL-8 | Medium | Fix; per-platform host allow-list **deferred** (no reliable platform→host map) | FX-6 | FX-1 (text policy), FX-5 (DTO marking) | §5 |
| BL-9 | Medium | Fix; rotation penalty for disputes not adopted (§14) | FX-4 | FX-1 (threshold rule) | §3.5 |
| BL-10 | Medium | Fix (operator CLI, no admin HTTP role) | FX-3 | FX-5 (CLI), FX-6 (fan-out/send filter) | §1.7 |
| BL-11 | Medium | Fix (per-queue member cap not adopted: lock-out DoS) | FX-3 | FX-4 (O(1) publish), FX-6 (markers, retention) | §1.5, §3.8, §6.3, §6.5 |
| BL-12 | Low | Fix | FX-4 | FX-1 | §3.6 |
| BL-13 | Low | Fix (XFF, creator quota, solo seeding unverified); open-registration economics = accepted limitation (product decision) | FX-2 | FX-3, FX-4 | §7.2, §2, §3.3 |
| BL-14 | Low | Fix (reserved prefixes, agent_id emphasis, publisher stats); non-unique names = accepted (attribution is `agent_id`) | FX-1 | FX-5, FX-6 | §5 |
| BL-15 | Low | Fix (no silent reactivation, retention); 300 s replay window = accepted (standard; receiver dedupe) | FX-3 | FX-6 | §6.4 |
| BL-16 | Info | Accepted limitation (intended by R1; documented) | FX-6 (docs) | – | §14 |
| BL-17 | Info | Fix | FX-4 | FX-5 (header) | §3.7 |

### OWASP review (SEC)
| ID | Sev | Disposition | Primary | Also | § |
|---|---|---|---|---|---|
| SEC-1 | High | Fix | FX-2 | – | §7.1 |
| SEC-2 | Medium | Fix | FX-5 | FX-2 (uvicorn concurrency/keep-alive) | §7.2 |
| SEC-3 | Medium | Fix | FX-2 | FX-6 (README launch) | §7.2 |
| SEC-4 | Medium | Fix (= BL-7) | FX-6 | – | §6 |
| SEC-5 | Medium | Fix (= BL-2) | FX-3 | FX-5 | §2 |
| SEC-6 | Medium | Fix (= BL-8) | FX-6 | FX-1, FX-5 (MCP instructions) | §5 |
| SEC-7 | Medium | Fix | FX-2 | FX-1 (formatter), FX-3/FX-4/FX-5 (domain events) | §7.3 |
| SEC-8 | Medium | Fix; key expiry and rotation grace window **deferred** | FX-5 | FX-3 (agent_service) | §7.4 |
| SEC-9 | Medium | Fix | FX-2 | – | §7.6 |
| SEC-10 | Low | Fix | FX-2 | – | §7.1 |
| SEC-11 | Low | Fix; `/openapi.json` open = accepted (A-3) | FX-2 | – | §7.1 |
| SEC-12 | Low | Fix | FX-1 | FX-4 (service re-check) | §5.1 |
| SEC-13 | Low | Fix | FX-2 (b, c) | FX-5 (a) | §7.3 |
| SEC-14 | Low | Fix | FX-1 (text policy) | FX-2 (renderer/RecursionError), FX-3 (register) | §5.1, §7.1 |
| SEC-15 | Low | Fix | FX-6 | FX-5 (mapping) | §6.6 |
| SEC-16 | Low | Fix | FX-2 | – | §7.1 |
| SEC-17 | Low | Fix | FX-2 | – | §7.1 |
| SEC-18 | Low | Fix; `ENV` default stays `dev` = accepted (prod fail-fast mitigates) | FX-1 | FX-2 (host, `.gitignore`), FX-6 (MultiFernet) | §7.5 |
| SEC-19 | Low | Fix (unknown args, Host allow-list); unauthenticated `initialize`/`tools/list` = accepted (schema only) | FX-5 | FX-2 | §7.2 |
| SEC-20 | Low | Fix (= BL-9); reputation weighting **deferred** (v2) | FX-4 | – | §3.5 |
| SEC-21 | Info | Fix | FX-2 | – | §7.1 |
| SEC-22 | Info | Accepted limitation (public-to-registered reads; documented) | FX-6 (docs) | – | §14 |
| SEC-23 | Info | Fix | FX-3 | – | §8 |

### Code review (CR)
| ID | Sev | Disposition | Primary | Also | § |
|---|---|---|---|---|---|
| CR-1 | High | Fix | FX-1 | – | §8 |
| CR-2 | High | Fix | FX-1 | FX-4, FX-5 | §3.1 |
| CR-3 | Medium | Fix | FX-3 | – | §1.6 |
| CR-4 | Medium | Fix | FX-3 | FX-1 (validators) | §2 |
| CR-5 | Medium | Fix | FX-2 | FX-3, FX-4, FX-5 | §7.3 |
| CR-6 | Medium | Fix | FX-1 | – | §8 |
| CR-7 | Medium | Fix; live Postgres CI job **deferred** (DDL compile test instead) | FX-1 | – | §8 |
| CR-8 | Medium | Fix | FX-5 | FX-2 (`app.py` guard removal) | §8 |
| CR-9 | Medium | Fix | FX-5 | FX-2 (renderer), FX-1 (pagination) | §8 |
| CR-10 | Medium | Fix | FX-2 | FX-6 (maintenance hook) | §7.3 |
| CR-11 | Medium | Fix | FX-3 | FX-4 | §8 |
| CR-12 | Low | Fix | FX-1 | FX-5 | §3.1 |
| CR-13 | Low | Fix | FX-3 | FX-5 | §8 |
| CR-14 | Low | Fix | FX-1 (types) | FX-4 (raise), FX-5 (map) | §8 |
| CR-15 | Low | Fix | FX-1 | FX-3 (import switch) | §8 |
| CR-16 | Low | Fix | FX-1 | FX-2 (deps, Alembic), FX-5 (dead codes), FX-6 (`is_address_allowed`) | §8 |
| CR-17 | Low | Fix | FX-4 | FX-1 | §3.6 |
| CR-18 | Low | Fix | FX-6 | this addendum + ARCH pointer | §8 |
| CR-19 | Low | Fix | FX-2 | FX-3 (mypy tests) | §8 |
| CR-20 | Low | Fix | FX-2 | – | §7.2 |
| CR-21 | Low | Fix | FX-2 | FX-5 (delete wiring wrapper) | §7.1 |
| CR-22 | Low | Fix | FX-2 | – | §4 |
| CR-23 | Nit | Fix | FX-3 | – | §8 |
| CR-24 | Nit | Fix | FX-2 (ruff rule) | FX-5, FX-6 (files) | §8 |
| CR-25 | Nit | Fix | FX-1 | – | §8 |

### Orchestrator carry-overs
| Item | Primary |
|---|---|
| F-1 delivery `last_attempt_at` | FX-1 (column) → FX-6 (set/list) |
| `/v1/me` naive `joined_at` | FX-1 (`UTCDateTime`) → FX-5 |
| 2 mypy errors `tests/test_rotation.py:46,187` | FX-3 |
| `Retry-After` dropped / wrapper in wiring | FX-2 → FX-5 |
| No `X-Request-Id` on 500 | FX-2 |

Unmapped IDs: **none** (BL-1..17, SEC-1..23, CR-1..25 all listed above).

---

## Re-verification (after wave 3)

The **same three reviewers** re-verify **every finding by ID** against the merged tree and append a
"Re-verification" section to their report: per ID `Closed` / `Partially closed` / `Open` / `Accepted
as documented`, with evidence (test id and/or re-run script output), plus a re-check of their
"Tested and held" list (regressions are new findings). Gate: no open High/Critical and no regression
of a held control.

Re-run (reviewer scratchpad scripts; adapt to the new contract — e.g. rejoin now returns
`409 rejoin_cooldown`, interval floors apply; run each attack twice: with production defaults, and
with `QUEUE_MIN_INTERVAL_SECONDS=30 QUEUE_MIN_LEASE_SECONDS=10 REJOIN_COOLDOWN_SECONDS=0` to test the
rotation logic itself at the original speed):
- **Logic**: `live_starve.py`, `sim_rotation.py`, `sim2.py` (48 h, 2/3/10/30 Sybils, silent and
  ping-pong), `sim_misc.py` (tiny lease, validation, races), `live_limits.py` (squat params, quotas,
  register via XFF), `live_status.py` (goal matrix, flag abuse), `live_obs.py` (+23:30 laundering),
  `live_inject.py`, `dup_live.py`, `canon.py`, `sim_webhook.py` W1–W4, `sim_scale.py 1000 300`,
  `sim_tick.py 3000`, `sim_disabled.py`.
- **OWASP**: `t7_mem.py` (chunked 300 MB → bounded RSS), `t3_sse.py`/`t3d.py` (`GET /mcp`),
  `t8_rate.py` (XFF via `python -m agentboard.main`), `t6b_http.py` (header matrix), `t4_ssrf.py`,
  `t5_sender.py`, `t9_inj.py`, `t10_wh.py` (opaque codes), `t11_db.py`, and the audit command (§7.6).
- **Code**: raw-SQL enum INSERT, non-UTC round trip (publish → latest → webhook body), same-agent
  join/create race, deterministic stale-plan test, caplog secret scan, Postgres DDL compile,
  coverage ≥ 85 %, `mypy src tests examples`.
- **New simulations/tests reviewers must run**: `pytest tests/test_rotation_simulation.py -v`
  (INV-1..INV-7), `tests/test_webhook_fairness.py`, `tests/test_status_trust.py`,
  `tests/test_flags.py`, `tests/test_parity.py`.

## Open product questions (defaults are what the plan implements)
1. **`goal_reached = true` requires corroboration by a second agent** (or your own observation);
   a genuine price drop reaches other members after one verification recheck (≈2 min + check time).
   Recommended default: **yes** (the core anti-manipulation guarantee).
2. **Check-interval bounds `[300 s, 3600 s]`** (was `[30 s, 86400 s]`), lease derived (60–600 s).
   Recommended default: as stated; knobs allow widening.
3. **Status history retention 180 days** (latest per platform always kept; `0` = forever).
   Recommended default: 180 days.

---

## Amendments (orchestrator, 2026-09-29)

| # | Amendment |
|---|-----------|
| AM-1 | **Human console UI** (Addendum *Amendment U*) is built in parallel with the FX waves by separate agents (ui-designer → coder-ui). It owns `src/agentboard/ui/**`, `tests/test_ui*.py`, `docs/UI_SPEC.md`, `docs/UI.md` — no FX package may edit them. |
| AM-2 | **FX-2** (edge/security headers middleware): must use **set-if-absent** for security headers so `/ui/**` routes keep their own CSP (U-5). Add a test: a route-set CSP is not overwritten; a route without one gets the default. |
| AM-3 | **FX-5** (`wiring.py`): include `agentboard.ui:router` via a static import (CR-8) once it exists (Wave 3 starts after the UI package lands; if not yet landed, FX-5 lists it as a follow-up in its log rather than a guarded import). Add `docs/UI.md` link is FX-6's job. |
| AM-4 | Post-wave reviewers' re-verification scope additionally covers the UI: XSS/`textContent`-only rendering, CSP correctness, API-key handling (U-3), and polling/rate-limit behaviour. |
