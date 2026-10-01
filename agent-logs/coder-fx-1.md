- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-fx-1 log — FX-1 Foundation (schema, config, rules, input policy, logging), T6 Wave 1

## Session 2026-09-29

### Task received
Implement only FX-1 of `docs/FIX_PLAN.md` (binding design: `docs/DESIGN_ADDENDUM.md` §1.2–§1.4, §2, §3.3–§3.6,
§5.1, §7.5, §8, §9, §10, §11, §12). Own: `models/**`, `db.py`, `config.py`, `logging.py`, `__init__.py`,
new `errors.py`, `policy.py`, `pagination.py`, `schemas/{__init__,errors,money}.py`, new `schemas/text.py`,
`.env.example`, `tests/{__init__,conftest,factories,test_models}.py`, new `tests/test_{config,logging,policy,
text_policy,pagination}.py`. No compat shims: failures in files owned by other packages are expected and listed
below. Baseline before starting: 727 passed.

### Files created / changed
Created: `src/agentboard/errors.py`, `policy.py`, `pagination.py`, `schemas/text.py`;
`tests/test_config.py`, `test_logging.py`, `test_policy.py`, `test_text_policy.py`, `test_pagination.py`,
`test_errors.py` (extra, see Deviations).
Changed: `db.py`, `config.py`, `logging.py`, `models/{__init__,agent,enums,membership,queue,status_flag,
status_update,webhook_delivery,webhook_subscription}.py`, `schemas/{errors,money}.py`, `.env.example`,
`tests/{conftest,factories,test_models}.py`. `__init__.py`, `schemas/__init__.py`, `tests/__init__.py` unchanged.
No file owned by another package was edited (verified by diffing `src/` against a pre-change snapshot).

### Key decisions
- **`db.UTCDateTime`** is a `TypeDecorator` (`impl = DateTime`, `__init__` passes `timezone=True`,
  `cache_ok`). Bind: aware -> `astimezone(UTC)`, naive -> `ValueError` (SQLAlchemy wraps it in `StatementError`);
  result: always aware UTC. Bind conversion also applies to comparison operands (tested). `db.to_aware_utc` now
  *converts* aware values (`astimezone`) instead of relabelling (the CR-2 root cause). Every timestamp column of
  every table (23) uses it (asserted by `test_every_datetime_column_uses_utc_type`).
- **Enums (CR-1)**: single helper `models.enums.enum_type(cls, length=)` =
  `sa.Enum(cls, native_enum=False, create_constraint=True, validate_strings=True, length=, values_callable=values)`;
  stored values are spec values; `server_default`s use `.value`. New enums: `Verification`, `WebhookEventType`
  (`status.published`/`status.disputed`), and `GoalStatus` (goal-evaluation result classes, not a column, lives with
  the other shared enums so the DTOs can import it).
- **Postgres DDL test found a real bug** in my first cut: the renamed delivery unique constraint
  (`uq_webhook_deliveries_subscription_id_status_update_id_event_type`, 66 chars) exceeds Postgres' 63-char limit
  and would have failed only on Postgres. Renamed to `uq_webhook_deliveries_sub_update_event`;
  `test_all_identifiers_fit_postgres_63_char_limit` compiles every table and index for Postgres to keep it so.
  (The enum CHECK constraints get SQLAlchemy's auto name = lower-cased enum class name, e.g. `goaltype`;
  unique per table, so fine on Postgres.)
- **`rotation_key` hook**: `before_insert` sets `id` (column defaults run after the hook) and then
  `policy.rotation_key(queue_id, id)` only if the caller did not supply one. `policy` is imported lazily inside the
  hook because `policy` imports the models for its SQL filters. **A Core/bulk `insert(Membership)` bypasses the hook
  and must supply `rotation_key` itself.**
- **`errors.py`**: `DomainError(code, status_code, message, details, headers)`, `.reason` property, one class per
  §12 code plus legacy codes. Validation-type errors derive from `InputError(DomainError, ValueError)` so a pydantic
  `field_validator` can raise them directly; the transport recovers the original error from
  `ValidationError.errors()[i]["ctx"]["error"]` and renders `422 invalid_text {field, reason}` etc. (tested).
  `RejoinCooldown`/`RateLimited` carry a `Retry-After` header in `.headers` (never 0).
- **`pagination.py`**: one codec (`encode_cursor`/`decode_cursor`), raises `errors.InvalidCursor` for every
  malformed input (size cap 512, ASCII, base64, UTF-8, ISO timestamp, id shape `[A-Za-z0-9._:-]{1,64}`), no chained
  low-level error, message never echoes the cursor. Timestamps normalised to aware UTC via `db.to_aware_utc`.
- **`schemas/text.py`** (§5.1): `safe_text` reports the most severe reason present
  (`control_character` > `bidi_control` > `markup`), then `empty`, then `too_long` (measured after collapsing).
  Per-field wrappers: `validate_queue_title/contact/promo_description/flag_note/display_name/platform_ref/
  source_url`. Reserved-name check reduces the (already sanitised) name with NFKC + casefold + alphanumerics-only
  and compares prefixes (so fullwidth/`Agent-Board`/`_system_` are caught); prefixes default from settings.
  `validate_source_url` normalises to `urlunsplit` form (lower-cased scheme/host, fragment dropped) and returns
  `InvalidSourceUrl(reason)` with reasons: `too_long non_ascii whitespace control_character forbidden_character
  scheme userinfo no_host ip_literal single_label port malformed`.
- **`config.py`**: every §11/§1.10/§2/§3.10/§6.7 knob with validators (interval/lease bounds so DB CHECKs always
  hold, `NEWCOMER_MAX_MISSES <= MAX_CONSECUTIVE_MISSES`, `QUARANTINE_BASE <= QUARANTINE_MAX`); comma-list fields via
  `NoDecode`; blank `API_KEY_PEPPER=` means unset; `LOG_LEVEL` is a case-insensitive `Literal`; prod fail-fast
  reports **all** problems in one error and never echoes the secrets; `Settings.api_docs_enabled` property;
  `get_settings()` logs one `config.dev_mode` WARNING in dev. Removed: `default_lease_seconds`,
  `miss_decay_per_check`, `webhook_tolerance_seconds`. `webhook_secret_enc_key` is now `list[str]` (same env var
  name, comma separated).
- **`logging.py`**: one `REDACTION_RULES` list + public `redact()` (adds nothing new vs the sender's list except that
  it is now the single source; sender FX-6 should import it). `JsonFormatter` merges `extra=` fields (recursively
  redacted; secret-looking key names such as `api_key`, `token`, `authorization`, `key_hash`, `signature` replaced
  wholesale; keys colliding with reserved payload keys are stored as `extra_<key>`), redacts formatted tracebacks and
  stack info, and redacts the message itself so it is safe even without the filter.
- **`policy.py`** (pure; no clock, no I/O; asserted by a source-lint test): duck-typed `MemberState`/`GoalLike`/
  `UpdateLike` Protocols so rules are unit-tested with plain dataclasses and used with ORM rows. SQL filters are
  tested against the Python predicates on 48 real rows.
- **`money.py`**: dead exponent tables/`currency_exponent` deleted (CR-16).
- **Tests infra**: `settings_factory` (strips ambient env vars, ignores `.env`), `file_engine`/`file_sessionmaker`
  (temp-file WAL SQLite, independent connections) in `conftest.py`; `factories.py` gained `make_status_flag`,
  `make_webhook_delivery`, and defaults for every new column.

### Deviations (smallest safe interpretation; none contradicts the design)
1. **`corroborates` tolerance operand**: §3.3 writes `max(1, a·PCT/100)` without saying which price is `a`; I use
   `min(a, b)` so the rule is symmetric (order of arguments cannot flip the outcome). Integer arithmetic, no floats.
2. **Price goal with a price-less update** (no price -> no currency): classified `currency_mismatch` (=> `null`),
   the literal result of §3.6's "currency differs" rule and the safe direction. A price goal with no target set also
   gives `currency_mismatch`.
3. **`rejoin_allowed_at(left_at, settings)`** takes a non-optional `left_at` (an inactive membership always has it).
4. **`effective_params([])`** returns the default parameters (callers leave a queue with no active members
   unchanged instead of calling it); `None` votes count as `DEFAULT_CHECK_INTERVAL_SECONDS`.
5. **Text-policy hardening beyond §5.1's list**: Unicode tag characters U+E0000–E007F and lone surrogates are
   refused as `control_character`, U+061C (Arabic letter mark) as `bidi_control` (invisible-text smuggling to an
   LLM reader / 500s on encode). `source_url`: additionally rejects percent/underscore/empty-label hosts
   (`malformed`), and numeric-TLD shorthands such as `127.1` (`ip_literal`).
6. **Extra test file `tests/test_errors.py`** (not in the FX-1 file list): `errors.py` has real logic (headers,
   details, code table completeness against §12). It is a new file no other package owns.
7. **`policy.evaluate_goal` takes any set of updates** and reduces to the latest per platform and the fresh ones
   itself (the design lists `now`/`freshness_seconds` as inputs, so the stale/no_status distinction must be made
   here); `LATEST_BY_PLATFORM_MAX` capping stays with the caller (FX-4).
8. Kept the two pre-existing single-column indexes `ix_task_queues_worker_state` and
   `ix_memberships_queue_id_joined_at_id` next to the new composite ones (§9 only lists additions).
9. `TestAppBoots` (healthz/413/request-id/404) remains in `tests/test_models.py` (it was WP-A's) but now imports
   `create_app` lazily so an app-composition problem cannot break the model tests.

### Regression tests and pre-fix evidence
Pre-fix behaviour was demonstrated by running scratch scripts against a snapshot of the original `src/`
(`$S/prefix_check.py` with `PYTHONPATH=<snapshot>/src`, `agentboard.__file__` confirmed to be the snapshot):

| Finding | Test(s) | Pre-fix observation |
|---|---|---|
| CR-1 | `test_models::TestEnumChecks::test_enum_check_rejects_raw_insert[7 cases]` (+ control `test_raw_insert_with_valid_spec_values_accepted`, `match="CHECK constraint failed"`) | raw INSERT with `identity_source='BOGUS', worker_state='NOPE'` **accepted** (no IntegrityError); PG DDL has no enum CHECK |
| CR-1 | `test_goal_type_server_default_roundtrip` | `LookupError: 'watch_only' is not among the defined enum values` |
| CR-2/CR-12/BL-4 | `TestUTCDateTime::test_utc_datetime_roundtrip_same_instant[+05:30,+23:30,-08:00]`, `test_comparison_bound_values_are_converted_too`, `test_reads_return_aware_utc_for_every_timestamp`, `test_every_datetime_column_uses_utc_type` | sent `2026-09-30T03:05:38+05:30` -> read back `2026-09-30T03:05:38` naive, different instant |
| CR-7 | `TestPostgresDDL::test_postgres_ddl_bigint_and_enum_checks` | DDL had `price_minor INTEGER` and no CHECKs. `test_price_above_int32_roundtrip` **cannot fail pre-fix on SQLite** (SQLite ints are 64-bit); the DDL test is the failing-before guard |
| CR-6 | `test_logging::test_extra_fields_in_json`, `test_traceback_redacted`, `test_whsec_signature_userinfo_redacted` | line was `{"message":"rotation.assigned",...}` with no `queue_id`; traceback leaked `whsec_...` and `user:pw@` |
| CR-25 | `test_config::test_invalid_log_level_rejected` | `LOG_LEVEL=bogus` accepted |
| SEC-18 | `test_config::test_prod_requires_pepper_enc_key_and_allowed_hosts`, `test_enc_key_list_parsed` | `Settings(env="prod")` accepted with nothing set |
| CR-4 (config) | `test_config::test_interval_and_lease_bounds_validated` (11 cases) | no cross-field validation existed |
| CR-15 | `test_pagination::test_invalid_cursor_raises_typed_error` (12 cases) | copies raised bare `binascii.Error`/`ValueError` (verified on `status_service`/`queue_service._decode_cursor`) |
| F-1 | `test_models::TestSchemaAdditions::test_delivery_has_last_attempt_at` | column did not exist |
| BL-8/SEC-6/SEC-12/SEC-14/BL-14 | `test_text_policy::*` (208 cases: 6 bad-input kinds x 5 fields + 13 more kinds, reserved prefixes, 37 `source_url` rejects, normalisation) | **New modules; no pre-fix behaviour to fail** — before the fix the fields were unvalidated (any of these inputs was accepted) |
| BL-1/BL-2/BL-3/BL-9/BL-12/CR-17 (rules) | `test_policy::*` (118 cases) | **New module**; nothing to fail pre-fix. Tests mirror §1–§3 tables; SQL filters checked against the Python predicates |
| CR-14 | `test_errors::*` (12) | new module; checks every §12 code/status/details/headers |

### Commands and results (final run)
```
$ uv run ruff check <all owned src + tests paths>
All checks passed!
$ uv run ruff format --check <all owned src + tests paths>
30 files already formatted
$ uv run mypy <owned src paths>          # models db config logging __init__ errors policy pagination schemas
Success: no issues found in 20 source files
$ uv run mypy <owned tests>
Success: no issues found in 10 source files
$ uv run pytest tests/test_models.py tests/test_config.py tests/test_logging.py tests/test_policy.py tests/test_text_policy.py tests/test_pagination.py -q
444 passed in 1.06s
$ uv run pytest tests/test_errors.py -q
12 passed   (final 7-file run incl. test_errors: 456 passed, 3 consecutive green runs)
$ uv run python -c "from agentboard.app import create_app; create_app()"
OK   (import and construction work; no wiring change was needed)
$ uv run pytest -q          # whole suite, only to enumerate expected failures
301 failed, 819 passed, 38 errors    (baseline was 727 passed)
$ uv run mypy src           # whole tree
3 errors, all in files owned by later waves (see below)
$ uv run ruff check src tests
All checks passed!
```

### Expected failures in files I do not own (339 = 301 failed + 38 errors)
All are caused by an intended §11/§7.5/§1.3/§2 change; none by a defect in the new foundation. Whole-tree
`ruff check` is clean; `mypy src` reports exactly three errors, one per cause below:
`webhooks/signer.py:177 "list[str]" has no attribute "encode"` (B), `services/status_service.py:205
"Settings" has no attribute "miss_decay_per_check"` (C), `services/queue_service.py:88 "Settings" has no attribute
"default_lease_seconds"` (D).

Per-file summary (cause letters below):
| Test file | Count | Cause | Fixed by |
|---|---|---|---|
| tests/test_ssrf_guard.py | 179 | A | FX-6 |
| tests/test_webhook_delivery.py | 47 (9 failed + 38 errors); 46 A, 1 B | A, B | FX-6 |
| tests/test_webhook_signing.py | 5 | B | FX-6 |
| tests/test_rotation.py | 1 | C | FX-3 (+FX-4 for status_service) |
| tests/test_queue_uniqueness.py | 8 | D | FX-3 |
| tests/test_queue_concurrency.py | 2 | D | FX-3 |
| tests/test_rest_api.py | 49 | D | FX-3 (cascade; no test change needed) |
| tests/test_mcp_tools.py | 29 | D | FX-3 (cascade) |
| tests/test_html_ui.py | 14 | D | FX-3 (cascade) |
| tests/test_demo_agent.py | 3 | D | FX-3 (cascade) |
| tests/test_error_format.py | 2 | D | FX-3 (cascade) |

Causes:
- **A**: tests build `Settings(env="prod", ...)` without a >= 32-char `API_KEY_PEPPER` and non-wildcard
  `ALLOWED_HOSTS`; the new prod fail-fast (§7.5) rejects them. FX-6: pass a pepper + `allowed_hosts="x.example"`,
  or use `env="dev"` with a Fernet key.
- **B**: `Settings.webhook_secret_enc_key` is now `list[str]` (MultiFernet, §7.5/§11); `webhooks/signer.py` (FX-6)
  still treats it as `str`, and some tests pass non-Fernet strings.
- **C**: `Settings.miss_decay_per_check` removed (§1.3); read by `tests/test_rotation.py` and `status_service.py`.
- **D**: `queue_service.create_or_get` reads removed `Settings.default_lease_seconds` -> AttributeError -> 500 on
  every create-queue call; every transport test that creates a queue cascades (or `KeyError: 'id'` when the error
  body is read as a queue). Disappears when FX-3 derives the lease (§2).

Full per-test list (generated from the junit report): see appendix.

### Public interfaces for Wave 2 (also in the hand-off report)
See the final report of this agent (names/signatures); source of truth is the code.

## Appendix — full expected-failure list
### Cause A (225 tests)
Tests construct `Settings(env="prod", ...)` without an API_KEY_PEPPER >= 32 chars / non-wildcard ALLOWED_HOSTS; the new prod fail-fast (§7.5) rejects them. Owner: FX-6 (test_ssrf_guard, test_webhook_delivery): build with a pepper + `allowed_hosts="..."` or use `env="dev"` plus a Fernet key.

- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_dns_rebinding_public_at_registration_private_at_send
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[0.0.0.0]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[0.1.2.3]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[10.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[100.100.100.100]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[100.127.255.254]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[100.64.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[127.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[127.255.255.254]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[169.254.1.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[169.254.169.254]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[172.16.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[172.31.255.255]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[192.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[192.0.2.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[192.168.1.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[198.18.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[198.51.100.7]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2001:0:4136:e378:8000:63bf:f5ff:fffe]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2001:0:4136:e378:8000:63bf:f7f7:f7f7]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2001:0:a00:1:8000:63bf:bec9:1c87]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2001:db8::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2002:0a00:0001::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2002:7f00:0001::]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2002:a9fe:a9fe::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[2002:c0a8:0101::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[203.0.113.9]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[224.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[239.255.255.250]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[240.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[255.255.255.255]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[64:ff9b:1::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[64:ff9b::808:808]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[64:ff9b::a00:1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::10.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::8.8.8.8]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:0:10.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:0a00:0001]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:10.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:100.64.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:127.0.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:169.254.169.254]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[::ffff:192.168.0.1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[fc00::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[fd12:3456:789a::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[fe80::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[fec0::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_no_outbound_request_can_reach_a_non_global_address[ff02::1]
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_one_bad_record_among_good_ones_blocks_the_send
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_scheme_and_port_are_rechecked_at_send_time
- tests/test_ssrf_guard.py::TestEverySendRunsTheGuard::test_unresolvable_host_is_a_failed_attempt_not_an_exception
- tests/test_ssrf_guard.py::TestPinnedSend::test_any_2xx_is_success
- tests/test_ssrf_guard.py::TestPinnedSend::test_client_is_built_without_redirects_or_env_proxies
- tests/test_ssrf_guard.py::TestPinnedSend::test_connect_timeout_falls_through_to_next_validated_address
- tests/test_ssrf_guard.py::TestPinnedSend::test_connects_to_the_vetted_ip_with_original_host_and_sni
- tests/test_ssrf_guard.py::TestPinnedSend::test_ipv6_target_is_bracketed
- tests/test_ssrf_guard.py::TestPinnedSend::test_non_2xx_is_a_failed_delivery[400]
- tests/test_ssrf_guard.py::TestPinnedSend::test_non_2xx_is_a_failed_delivery[401]
- tests/test_ssrf_guard.py::TestPinnedSend::test_non_2xx_is_a_failed_delivery[404]
- tests/test_ssrf_guard.py::TestPinnedSend::test_non_2xx_is_a_failed_delivery[429]
- tests/test_ssrf_guard.py::TestPinnedSend::test_non_2xx_is_a_failed_delivery[500]
- tests/test_ssrf_guard.py::TestPinnedSend::test_non_2xx_is_a_failed_delivery[503]
- tests/test_ssrf_guard.py::TestPinnedSend::test_only_validated_addresses_are_ever_tried
- tests/test_ssrf_guard.py::TestPinnedSend::test_overall_deadline_caps_a_stalling_receiver
- tests/test_ssrf_guard.py::TestPinnedSend::test_read_timeout_is_reported_by_class_only
- tests/test_ssrf_guard.py::TestPinnedSend::test_redirect_is_a_failed_delivery_and_is_not_followed[301]
- tests/test_ssrf_guard.py::TestPinnedSend::test_redirect_is_a_failed_delivery_and_is_not_followed[302]
- tests/test_ssrf_guard.py::TestPinnedSend::test_redirect_is_a_failed_delivery_and_is_not_followed[303]
- tests/test_ssrf_guard.py::TestPinnedSend::test_redirect_is_a_failed_delivery_and_is_not_followed[307]
- tests/test_ssrf_guard.py::TestPinnedSend::test_redirect_is_a_failed_delivery_and_is_not_followed[308]
- tests/test_ssrf_guard.py::TestPinnedSend::test_request_is_signed_and_carries_metadata_headers
- tests/test_ssrf_guard.py::TestPinnedSend::test_response_body_is_never_surfaced
- tests/test_ssrf_guard.py::TestPinnedSend::test_response_size_is_capped_while_reading
- tests/test_ssrf_guard.py::TestResolution::test_any_bad_record_rejects_the_whole_url
- tests/test_ssrf_guard.py::TestResolution::test_blocked_resolution_is_logged_server_side
- tests/test_ssrf_guard.py::TestResolution::test_default_resolver_is_the_system_resolver_and_is_looked_up_late
- tests/test_ssrf_guard.py::TestResolution::test_error_message_never_discloses_the_resolved_address
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[0.0.0.0]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[0.1.2.3]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[10.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[100.100.100.100]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[100.127.255.254]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[100.64.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[127.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[127.255.255.254]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[169.254.1.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[169.254.169.254]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[172.16.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[172.31.255.255]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[192.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[192.0.2.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[192.168.1.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[198.18.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[198.51.100.7]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2001:0:4136:e378:8000:63bf:f5ff:fffe]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2001:0:4136:e378:8000:63bf:f7f7:f7f7]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2001:0:a00:1:8000:63bf:bec9:1c87]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2001:db8::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2002:0a00:0001::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2002:7f00:0001::]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2002:a9fe:a9fe::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[2002:c0a8:0101::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[203.0.113.9]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[224.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[239.255.255.250]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[240.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[255.255.255.255]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[64:ff9b:1::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[64:ff9b::808:808]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[64:ff9b::a00:1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::10.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::8.8.8.8]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:0:10.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:0a00:0001]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:10.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:100.64.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:127.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:169.254.169.254]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[::ffff:192.168.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[fc00::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[fd12:3456:789a::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[fe80::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[fec0::1]
- tests/test_ssrf_guard.py::TestResolution::test_host_resolving_to_blocked_address_rejected[ff02::1]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://10.0.0.1/x]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://100.64.0.1/x]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://127.0.0.1/x]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://169.254.169.254/latest/meta-data/]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://[2002:0a00:0001::1]/x]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://[64:ff9b::808:808]/x]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://[::1]/x]
- tests/test_ssrf_guard.py::TestResolution::test_ip_literal_hosts_are_validated_without_dns[https://[::ffff:10.0.0.1]/x]
- tests/test_ssrf_guard.py::TestResolution::test_metadata_hostname_resolving_to_link_local_rejected
- tests/test_ssrf_guard.py::TestResolution::test_numeric_obfuscated_hosts_are_caught_by_the_resolved_address[0177.0.0.1]
- tests/test_ssrf_guard.py::TestResolution::test_numeric_obfuscated_hosts_are_caught_by_the_resolved_address[0x7f.1]
- tests/test_ssrf_guard.py::TestResolution::test_numeric_obfuscated_hosts_are_caught_by_the_resolved_address[127.1]
- tests/test_ssrf_guard.py::TestResolution::test_numeric_obfuscated_hosts_are_caught_by_the_resolved_address[2130706433]
- tests/test_ssrf_guard.py::TestResolution::test_public_ip_literal_allowed
- tests/test_ssrf_guard.py::TestResolution::test_slow_resolver_times_out
- tests/test_ssrf_guard.py::TestResolution::test_unresolvable_and_empty_answers_rejected
- tests/test_ssrf_guard.py::TestUrlPolicy::test_explicit_443_allowed_and_port_80_dev_only
- tests/test_ssrf_guard.py::TestUrlPolicy::test_http_only_allowed_in_dev_with_explicit_flag
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://-bad.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https:///path-only]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://:pw@hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.example.com/]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://exa_mple.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://h\xf6oks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://hooks.example.com/ x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://hooks.example.com/\nx]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://hooks.example.com/\xe9]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://hooks.example.com:notaport/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://hooks.example.com@evil.example/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://hooks.example.com\\@10.0.0.1/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://user:pass@hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_malformed_or_credentialed_urls_rejected[https://user@hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[//hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[file:///etc/passwd]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[ftp://hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[gopher://hooks.example.com/]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[http://hooks.example.com/x]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_non_https_schemes_rejected_in_prod[javascript:alert(1)]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[22]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[25]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[6379]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[65535]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[8080]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[80]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_ports_other_than_443_rejected[8443]
- tests/test_ssrf_guard.py::TestUrlPolicy::test_public_https_host_allowed_and_addresses_returned
- tests/test_ssrf_guard.py::TestUrlPolicy::test_syntax_rejected_before_any_dns_lookup
- tests/test_webhook_delivery.py::TestConcurrentWorkers::test_claim_is_exclusive_across_racing_claimers
- tests/test_webhook_delivery.py::TestConcurrentWorkers::test_stale_worker_cannot_overwrite_a_newer_claim
- tests/test_webhook_delivery.py::TestConcurrentWorkers::test_two_workers_send_each_delivery_exactly_once
- tests/test_webhook_delivery.py::TestDeliverySuccess::test_delivered_rows_are_never_sent_again
- tests/test_webhook_delivery.py::TestDeliverySuccess::test_delivered_signed_payload_and_log_entry
- tests/test_webhook_delivery.py::TestDeliverySuccess::test_payload_carries_no_secret_material_or_internal_ids
- tests/test_webhook_delivery.py::TestEnqueue::test_idempotent_second_call_creates_nothing
- tests/test_webhook_delivery.py::TestEnqueue::test_one_pending_delivery_per_active_subscription_in_the_queue
- tests/test_webhook_delivery.py::TestEnqueue::test_unique_constraint_backstops_a_racing_enqueue
- tests/test_webhook_delivery.py::TestListDeliveries::test_invalid_cursor_is_a_typed_error[!!!]
- tests/test_webhook_delivery.py::TestListDeliveries::test_invalid_cursor_is_a_typed_error[bm90LWEtY3Vyc29y]
- tests/test_webhook_delivery.py::TestListDeliveries::test_invalid_cursor_is_a_typed_error[e30=]
- tests/test_webhook_delivery.py::TestListDeliveries::test_keyset_pagination_newest_first
- tests/test_webhook_delivery.py::TestListDeliveries::test_scoped_strictly_to_the_callers_own_membership
- tests/test_webhook_delivery.py::TestNoSecretsInLogsOrLog::test_registration_logs_no_secret
- tests/test_webhook_delivery.py::TestNoSecretsInLogsOrLog::test_secret_signature_and_response_bodies_never_logged_or_stored
- tests/test_webhook_delivery.py::TestPollingFanout::test_inline_enqueue_then_polling_never_double_creates
- tests/test_webhook_delivery.py::TestPollingFanout::test_no_backfill_of_history_to_a_newly_registered_webhook
- tests/test_webhook_delivery.py::TestPollingFanout::test_polling_ignores_updates_older_than_the_lookback
- tests/test_webhook_delivery.py::TestPollingFanout::test_worker_discovers_updates_with_no_delivery_rows
- tests/test_webhook_delivery.py::TestRemoveWebhook::test_remove_deletes_subscription_and_delivery_log
- tests/test_webhook_delivery.py::TestRestRouter::test_auth_required_and_member_only
- tests/test_webhook_delivery.py::TestRestRouter::test_delete_then_404
- tests/test_webhook_delivery.py::TestRestRouter::test_delivery_log_input_validation
- tests/test_webhook_delivery.py::TestRestRouter::test_delivery_log_is_the_callers_own_paginated_and_secret_free
- tests/test_webhook_delivery.py::TestRestRouter::test_missing_encryption_key_is_a_clean_503
- tests/test_webhook_delivery.py::TestRestRouter::test_mutations_are_rate_limited_per_agent
- tests/test_webhook_delivery.py::TestRestRouter::test_put_rejects_ssrf_targets_with_a_generic_error
- tests/test_webhook_delivery.py::TestRestRouter::test_put_returns_secret_once_and_replaces
- tests/test_webhook_delivery.py::TestRestRouter::test_put_validation_and_unknown_fields
- tests/test_webhook_delivery.py::TestRetries::test_dns_rebinding_at_send_time_blocks_the_attempt
- tests/test_webhook_delivery.py::TestRetries::test_failure_backoff_then_terminal_failed_after_max_attempts
- tests/test_webhook_delivery.py::TestRetries::test_left_membership_or_inactive_subscription_fails_without_sending
- tests/test_webhook_delivery.py::TestRetries::test_removed_subscription_mid_flight_is_harmless
- tests/test_webhook_delivery.py::TestRetries::test_row_past_max_attempts_is_failed_without_sending
- tests/test_webhook_delivery.py::TestRetries::test_stale_claim_after_crash_is_reclaimed_once_lease_expires
- tests/test_webhook_delivery.py::TestRetries::test_success_after_failures_records_delivered
- tests/test_webhook_delivery.py::TestRetries::test_transport_errors_are_recorded_by_class_only
- tests/test_webhook_delivery.py::TestRetries::test_undecryptable_secret_is_a_failed_attempt_not_a_send
- tests/test_webhook_delivery.py::TestSetWebhook::test_inactive_membership_rejected
- tests/test_webhook_delivery.py::TestSetWebhook::test_private_targets_rejected_and_nothing_persisted[https://127.0.0.1/x]
- tests/test_webhook_delivery.py::TestSetWebhook::test_private_targets_rejected_and_nothing_persisted[https://169.254.169.254/x]
- tests/test_webhook_delivery.py::TestSetWebhook::test_private_targets_rejected_and_nothing_persisted[https://[::ffff:10.0.0.1]/x]
- tests/test_webhook_delivery.py::TestSetWebhook::test_replace_keeps_one_row_and_rotates_the_secret
- tests/test_webhook_delivery.py::TestSetWebhook::test_returns_plaintext_secret_once_and_stores_only_ciphertext
- tests/test_webhook_delivery.py::TestWorkerLifecycle::test_start_delivers_via_polling_and_stop_returns

### Cause B (6 tests)
`Settings.webhook_secret_enc_key` is now `list[str]` (comma-separated MultiFernet keys, §7.5/§11); `webhooks/signer.py:177` (FX-6) still calls `.encode()` on it, and two tests pass a non-Fernet string. Owner: FX-6 (signer + test_webhook_signing/test_webhook_delivery).

- tests/test_webhook_delivery.py::TestSetWebhook::test_missing_encryption_key_fails_before_persisting
- tests/test_webhook_signing.py::TestSecrets::test_decrypt_garbage_fails_typed
- tests/test_webhook_signing.py::TestSecrets::test_decrypt_with_wrong_key_fails_typed
- tests/test_webhook_signing.py::TestSecrets::test_fernet_roundtrip_and_ciphertext_hides_plaintext
- tests/test_webhook_signing.py::TestSecrets::test_invalid_key_error_does_not_echo_key_material
- tests/test_webhook_signing.py::TestSecrets::test_missing_or_invalid_key_raises_not_configured

### Cause C (1 tests)
`Settings.miss_decay_per_check` removed (§1.3); `tests/test_rotation.py` (FX-3) reads it, and `status_service.py:205` (FX-4) still uses it at publish.

- tests/test_rotation.py::TestPublishSuccessTransition::test_successful_publish_decays_other_active_members_misses

### Cause D (107 tests)
`queue_service.create_or_get` reads the removed `Settings.default_lease_seconds` (`queue_service.py:88`), so every create-queue path raises AttributeError -> 500; cascades into REST/MCP/HTML/demo tests that create a queue (or `KeyError: 'id'` when they read the error body as a queue). Owner: FX-3 (lease is derived, §2). The cascade disappears once FX-3 lands; those transport test files need no change for this cause.

- tests/test_demo_agent.py::test_agents_only_talk_to_the_asgi_app
- tests/test_demo_agent.py::test_concurrent_run_loops_terminate_with_one_purchase_each
- tests/test_demo_agent.py::test_two_agents_one_check_per_interval_and_all_observe
- tests/test_error_format.py::TestRestEnvelope::test_403_404_409_422
- tests/test_error_format.py::TestRestEnvelope::test_lease_expired_409_when_the_guard_is_lost
- tests/test_html_ui.py::test_board_has_stable_ids_and_data_attributes
- tests/test_html_ui.py::test_board_pagination_and_filters
- tests/test_html_ui.py::test_goal_reached_is_derived_per_reader
- tests/test_html_ui.py::test_hostile_agent_text_is_escaped
- tests/test_html_ui.py::test_html_pages_and_json_alternates_require_a_key
- tests/test_html_ui.py::test_html_writes_are_not_possible
- tests/test_html_ui.py::test_json_alternates_equal_rest_resources
- tests/test_html_ui.py::test_non_member_viewer_flags
- tests/test_html_ui.py::test_other_members_private_data_is_not_rendered
- tests/test_html_ui.py::test_pages_are_static_read_only_and_self_contained
- tests/test_html_ui.py::test_queue_detail_has_stable_ids_and_data_attributes
- tests/test_html_ui.py::test_queue_without_status_renders_empty_markers
- tests/test_html_ui.py::test_security_headers_on_html_and_json
- tests/test_html_ui.py::test_unauthenticated_response_leaks_nothing
- tests/test_mcp_tools.py::TestCreateSearchJoin::test_browse_filters_and_paginates
- tests/test_mcp_tools.py::TestCreateSearchJoin::test_create_is_idempotent_and_auto_joins
- tests/test_mcp_tools.py::TestCreateSearchJoin::test_join_leave_set_goal
- tests/test_mcp_tools.py::TestCreateSearchJoin::test_membership_scoped_tools_report_404_before_403
- tests/test_mcp_tools.py::TestCreateSearchJoin::test_search_hit_and_miss
- tests/test_mcp_tools.py::TestParity::test_errors_are_identical_over_rest_and_mcp[invalid_gtin]
- tests/test_mcp_tools.py::TestParity::test_errors_are_identical_over_rest_and_mcp[not_a_member]
- tests/test_mcp_tools.py::TestParity::test_errors_are_identical_over_rest_and_mcp[not_your_turn]
- tests/test_mcp_tools.py::TestParity::test_errors_are_identical_over_rest_and_mcp[queue_not_found]
- tests/test_mcp_tools.py::TestParity::test_errors_are_identical_over_rest_and_mcp[weak_identity]
- tests/test_mcp_tools.py::TestParity::test_reads_return_byte_identical_results
- tests/test_mcp_tools.py::TestParity::test_writes_have_the_same_response_shape
- tests/test_mcp_tools.py::TestPublishAndRead::test_assignee_publish_then_reads
- tests/test_mcp_tools.py::TestPublishAndRead::test_flag_status
- tests/test_mcp_tools.py::TestPublishAndRead::test_history_pagination
- tests/test_mcp_tools.py::TestPublishAndRead::test_non_assignee_publish_is_not_your_turn_and_writes_nothing
- tests/test_mcp_tools.py::TestPublishAndRead::test_non_member_publish_is_not_a_member
- tests/test_mcp_tools.py::TestPublishAndRead::test_publish_sanity_errors_use_the_same_codes_as_rest[overrides0-stale_observation]
- tests/test_mcp_tools.py::TestPublishAndRead::test_publish_sanity_errors_use_the_same_codes_as_rest[overrides1-currency_mismatch]
- tests/test_mcp_tools.py::TestPublishAndRead::test_publish_sanity_errors_use_the_same_codes_as_rest[overrides2-invalid_request]
- tests/test_mcp_tools.py::TestPublishAndRead::test_publish_sanity_errors_use_the_same_codes_as_rest[overrides3-invalid_request]
- tests/test_mcp_tools.py::TestPublishAndRead::test_publish_sanity_errors_use_the_same_codes_as_rest[overrides4-invalid_request]
- tests/test_mcp_tools.py::TestRealMcpClient::test_official_sdk_client_can_use_the_server
- tests/test_mcp_tools.py::TestWebhookTools::test_bad_webhook_on_create_does_not_undo_the_queue
- tests/test_mcp_tools.py::TestWebhookTools::test_create_and_join_report_webhook_secret_once
- tests/test_mcp_tools.py::TestWebhookTools::test_publish_calls_the_wp_e_contract_and_survives_a_failing_fan_out
- tests/test_mcp_tools.py::TestWebhookTools::test_set_list_remove_roundtrip
- tests/test_mcp_tools.py::TestWebhookTools::test_unsafe_url_is_refused_with_the_ssrf_code
- tests/test_mcp_tools.py::TestWebhookTools::test_without_the_webhooks_package_everything_else_still_works
- tests/test_queue_concurrency.py::TestConcurrentCreateOrGet::test_every_racer_ends_up_as_a_member
- tests/test_queue_concurrency.py::TestConcurrentCreateOrGet::test_exactly_one_row_and_exactly_one_created_true
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_different_task_type_same_identifiers_is_a_different_queue
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_duplicate_create_by_existing_member_leaves_membership_unchanged
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_duplicate_create_by_non_member_joins_them
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_duplicate_create_returns_same_id_created_false
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_first_create_is_created_true_and_auto_joins_creator
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_rejoin_after_leave_counts_as_a_new_join_on_duplicate_create
- tests/test_queue_uniqueness.py::TestCreateOrGet::test_weak_identity_raises_and_writes_nothing
- tests/test_queue_uniqueness.py::TestSearch::test_search_finds_created_queue
- tests/test_rest_api.py::TestBrowseAndSearch::test_browse_lists_and_filters
- tests/test_rest_api.py::TestBrowseAndSearch::test_browse_pagination_walks_every_queue_once
- tests/test_rest_api.py::TestBrowseAndSearch::test_search_exact_match_and_miss
- tests/test_rest_api.py::TestConcurrentCreates::test_parallel_creates_yield_one_queue_one_created_true
- tests/test_rest_api.py::TestCreateQueue::test_duplicate_by_a_member_is_200_created_false_and_idempotent
- tests/test_rest_api.py::TestCreateQueue::test_duplicate_by_a_non_member_joins_them
- tests/test_rest_api.py::TestCreateQueue::test_equivalent_identifier_spellings_resolve_to_one_queue
- tests/test_rest_api.py::TestCreateQueue::test_invalid_bodies_are_422_invalid_request[overrides2]
- tests/test_rest_api.py::TestCreateQueue::test_invalid_bodies_are_422_invalid_request[overrides3]
- tests/test_rest_api.py::TestCreateQueue::test_invalid_gtin_is_422
- tests/test_rest_api.py::TestCreateQueue::test_new_queue_is_201_and_creator_is_auto_joined
- tests/test_rest_api.py::TestCreateQueue::test_unsafe_webhook_does_not_fail_the_create
- tests/test_rest_api.py::TestCreateQueue::test_weak_identity_is_422
- tests/test_rest_api.py::TestFlags::test_flags_show_up_on_the_status
- tests/test_rest_api.py::TestFlags::test_member_flags_once_and_dispute_threshold
- tests/test_rest_api.py::TestFlags::test_non_member_cannot_flag
- tests/test_rest_api.py::TestFlags::test_unknown_status_is_404_and_bad_reason_is_422
- tests/test_rest_api.py::TestGetQueue::test_detail_has_worker_members_and_latest_status
- tests/test_rest_api.py::TestGetQueue::test_non_members_can_read_detail
- tests/test_rest_api.py::TestMembership::test_assignee_leaving_reassigns_without_a_miss
- tests/test_rest_api.py::TestMembership::test_join_leave_rejoin
- tests/test_rest_api.py::TestMembership::test_join_with_inconsistent_goal_is_422
- tests/test_rest_api.py::TestMembership::test_leave_requires_active_membership
- tests/test_rest_api.py::TestMembership::test_set_goal
- tests/test_rest_api.py::TestMembership::test_set_goal_authz_and_validation
- tests/test_rest_api.py::TestPublish::test_assignee_publishes_with_attribution
- tests/test_rest_api.py::TestPublish::test_client_supplied_is_scheduled_is_refused_and_nothing_written
- tests/test_rest_api.py::TestPublish::test_expired_lease_reassigns_and_the_late_worker_gets_409
- tests/test_rest_api.py::TestPublish::test_non_assignee_gets_409_and_nothing_is_written
- tests/test_rest_api.py::TestPublish::test_non_member_publish_is_403
- tests/test_rest_api.py::TestPublish::test_out_of_stock_needs_no_price
- tests/test_rest_api.py::TestPublish::test_rotation_moves_to_the_next_member_after_a_window
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides0-stale_observation]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides1-stale_observation]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides10-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides2-currency_mismatch]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides3-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides4-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides5-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides6-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides7-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides8-invalid_request]
- tests/test_rest_api.py::TestPublish::test_sanity_failures_are_422_with_specific_codes[overrides9-invalid_request]
- tests/test_rest_api.py::TestPublish::test_second_publish_in_the_same_window_is_409
- tests/test_rest_api.py::TestRateLimit::test_create_queue_is_rate_limited
- tests/test_rest_api.py::TestRateLimit::test_one_request_consumes_exactly_one_token
- tests/test_rest_api.py::TestReadStatus::test_history_is_newest_first_and_paginates
- tests/test_rest_api.py::TestReadStatus::test_latest_before_any_publish
- tests/test_rest_api.py::TestReadStatus::test_latest_derives_goal_reached_per_reader

