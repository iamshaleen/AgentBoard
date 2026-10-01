# Wave 2 FUNCTIONAL gate (verifier-w2, 2026-09-29)

Scope: functional only (lint, format, types, functional tests, ownership, provenance, consistency). No security probes were run
(user directive); DEFERRED skips were only listed. Read-only on source/tests/docs. Log: `agent-logs/verifier-w2.md`.

## Verdicts
| Package | Verdict | One-line reason |
|---|---|---|
| FX-1 Foundation | **PASS** | ruff/format/mypy clean; 456 passed x3 (matches log); no failing FX-1-owned file in the whole tree. |
| FX-2 Edge/auth/identity | **FAIL** (test-only, small) | 234 passed x3 at 19:2x, but `tests/test_auth.py` has a statically flaky test (failed once) and, after FX-5 began editing `api/agents.py`, `test_register_rejects_empty_display_name` fails. |
| FX-3 Rotation/membership | **PASS** | ruff/format/mypy clean; 119 passed + 17 DEFERRED skips x3 (matches log); no failing FX-3 file. |
| FX-4 Status trust/flags | **PASS** | ruff/format/mypy clean; 102 passed x3 (matches log); contract with FX-3 verified. |
| **Overall Wave 2** | **FAIL** | Only because of the two FX-2-owned test defects below; both are test-file fixes, no source defect found. |

## Checks 1-10
| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Owned lint/format/type | **PASS** | ruff check "All checks passed!" x4; format "30/14/16/5 files already formatted"; mypy src Success (20/9/8/2 files), mypy tests Success (10/5/8/3 files). |
| 2 | Owned tests x3 | **PASS** for FX-1/3/4, **FAIL** FX-2 (see F-1/F-2) | FX-1 456 x3 (7 files incl. 12 in test_errors; matches coder's "456 incl. test_errors"); FX-2 234 x3; FX-3 119p/17s x3 (per-file 32+29+15+14+10+11+8 = 119, matches); FX-4 102 x3. Later re-run of test_auth.py: 34 passed, 2 failed (F-1, F-2). One warning: Starlette `HTTP_413_REQUEST_ENTITY_TOO_LARGE` deprecation (tests/test_models.py:919, FX-1, cosmetic). |
| 3 | Skips | **PASS** | Only skip in Wave-2 files: `tests/test_rotation_simulation.py:788` `DEFERRED = pytest.mark.skip(reason="DEFERRED security phase: BL-1")`, applied at lines 833/853/869/879/900/982 = 4+3+2+4+2+2 = 17 skipped; listed in coder-fx-3 "DEFERRED" section (S1 variants, S2, S3, S4, S8). No xfail/importorskip anywhere. FX-1/FX-2/FX-4 skip nothing (FX-2 log states so explicitly). Non-Wave-2 conditional skips (UI, not DEFERRED-tagged, reasons stated): `tests/test_ui_integration.py:21` (wiring lacks UI router, FX-5), `test_ui_js_runner.py:14` (no node), `test_ui_stub_contract.py:14,16` (DTOs not landed) -> the 18th skip in snapshot 3; UI/FX-5 gate should re-check. No test deletion/weakening seen: per-file counts agree with the logs. |
| 4 | Ownership | **PASS** | No Wave-2 coder touched a file outside its list. FX-1-owned files (models/**, db, config, errors, policy, pagination, schemas/**, factories, conftest) last modified 06:38-06:51, before Wave 2 began (pyproject/uv.lock 06:59 = FX-2). FX-5/FX-6-owned files (`api/**`, `mcp_server/**`, `wiring.py`, `services/errors.py`, `web/**`, README, examples, test_rest_api/test_mcp_tools/test_error_format/api_harness/test_html_ui/test_llms_txt/test_demo_agent) all have mtimes 00:44-05:27 (pre-T6), i.e. untouched by Wave 2 (they are being edited now by FX-5/FX-6 after 19:20). `services/__init__.py` (FX-3) unchanged since 01:24. `status_service.py`/`flag_service.py` (FX-4) 07:14 only; `rotation/**` FX-3 only. Note: `tests/test_errors.py` was created by FX-1 outside its list (disclosed in its log, deviation 6). `alembic.ini`/`migrations/` deleted, `.gitignore`/`ci.yml` present (FX-2). |
| 5 | Whole-tree attribution | **FAIL** (FX-2 files only) | See "Failures attributable to Wave-2 files" and the expected-failure table. |
| 6 | Import/boot smoke | **PASS** | 39 modules imported, 0 failures; `create_app()` OK. |
| 7 | Interface consistency | **PASS** (minor notes) | mypy strict on all owned files resolves every cross-package import. `status_service._rotate_after_publish` calls `state_machine.count_other_eligible(session, queue.id, *, exclude_agent_id, now)` and `state_machine.guarded_queue_update(session, queue, updates)`, both present with those exact signatures; publish writes `current_assignee_id/lease_expires_at/assigned_at=None`, `worker_state=IDLE`, `next_check_due_at`, `pending_verification_status_id`; `state_machine` reads `pending_verification_status_id` (lines 195-270) and clears `assigned_at` on idle (211) / sets on assign (249); publish does no inline fan-out (`fanned_out_at` left NULL). membership/agent/queue services import only existing FX-1 names (`errors.RejoinCooldown`, `InvalidGoal`, `MembershipLimitReached`, `NotAMember`, `QueueQuotaExceeded`, `policy.*`, `pagination.*`, `schemas.text.*`). Leftover-reference grep (`miss_decay_per_check`, `default_lease_seconds`, `webhook_tolerance_seconds`, `pick_next`, `goal_reached(`, `is_disputed`, `FLAG_DISPUTE_THRESHOLD`, `is_address_allowed`) in Wave-2 files: only `tests/test_config.py:90-92` which asserts the removed settings are gone (correct). Notes: (a) `services/__init__.py:5` docstring still mentions `services.errors` (stale text, FX-3-owned, harmless; the module will be deleted by FX-5); (b) `agent_service.AgentNotFound` (code `agent_not_found`) is local, not in ADDENDUM section 12 - orchestrator accepted (deviation 4); FX-5 must map it. |
| 8 | Design conformance | **PASS** | (a) `rotation_key` order: `state_machine._next_after` orders by `(rotation_key, id)`; tests `test_idle_and_due_assigns_first_by_rotation_key_not_joined_at`, `test_round_robin_wraps_in_key_order`, `test_order_independent_of_joined_at`; rejoin: `membership_service._check_rejoin_allowed` + reactivate same row (misses/publish_count/quarantine kept), tests `test_rejoin_cooldown_409_with_retry_after`, `test_rejoin_reactivates_the_same_row_and_moves_joined_at_only`. (b) `queue_params` lower-median vote clamped + lease derived (`policy.effective_params`), tests `test_squatter_params_are_one_vote`, `test_lease_derived_and_floored`, `test_sql_median_matches_the_policy_rule`, `test_every_vote_yields_valid_db_params`; duplicate create = vote (`test_duplicate_create_by_new_member_stores_that_callers_vote`, `..._by_member_ignores_params`). (c) `policy.evaluate_goal` returns every `GoalStatus` (MET, UNVERIFIED, NOT_MET, OUT_OF_STOCK, DISPUTED, CURRENCY_MISMATCH, STALE, NO_STATUS, WATCH_ONLY, NOT_A_MEMBER) with precedence `_PRECEDENCE`; all 10 values asserted in tests/test_policy.py and test_status_trust.py (lines 407-422, 465). (d) publish: `before_turn`/`not_newer`/`in_future`/`too_old` (tests `test_plus_2330_laundering_rejected_before_turn`, `test_not_newer_per_platform_rejected`, in_future/too_old x5 in test_status_service), idempotency replay before authz + reused-key 409 (`test_idempotent_replay_returns_same_update_replayed_true`, `test_identical_request_finishing_mid_flight_is_a_replay`). (e) enum CHECKs, UTC, BigInteger: tests/test_models.py `test_enum_check_rejects_raw_insert`, `test_valid_enum_values_round_trip`, `test_every_datetime_column_uses_utc_type`, `test_naive_datetime_rejected_on_write`, `test_price_above_int32_roundtrip`, `test_postgres_ddl_bigint_and_enum_checks`. |
| 9 | Provenance | **PASS with known exceptions** | See table below. |
| 10 | Docs/log hygiene | **PASS with notes** | All four coder logs begin with `Model (assigned): Sonnet 5.5` / `Model (actually ran): claude-sonnet-5-5`. Secret-pattern grep (ab_ keys, Bearer tokens, PEM, sk-/AKIA, quoted secret assignments) on the four logs: no hits. DEFERRED lists: FX-3 has one (17 skips + open design issues); FX-2 has one ("nothing skipped", SEC items listed); FX-1 and FX-4 have no DEFERRED section (nothing skipped; FX-4 log lacks a scope-change note but has no skips) - cosmetic. Orchestrator's F-2 note (pysqlite SAVEPOINT quirk in `db.py`) is a tracked post-MVP hardening item, not re-tested here. |

## Failures attributable to Wave-2-owned files (route to fixers)
Snapshot 1 (19:20, before FX-5 edits): **no** failing file owned by FX-1..FX-4. Snapshot 3 (~19:25) and isolated re-runs:

| # | Test | Owner | Root cause | Suggested fix scope |
|---|---|---|---|---|
| F-1 | `tests/test_auth.py::TestSecurityEvents::test_auth_failed_event_logged_without_secret` (intermittent; failed once in an isolated file run: `assert 'bo' not in '{"timestamp...'`; 0/30 in isolated single-test loop) | **FX-2** (test file) | Test bug: `secret = generated.full_key.rsplit("_", 1)[-1]` but `secret` is `secrets.token_urlsafe(...)`, whose alphabet contains `_`; when an underscore occurs near the end the "secret" becomes a 1-3 char fragment that coincidentally appears in the JSON log line (e.g. in "ENV=dev: secrets and host checks..."). Non-deterministic. | In the test, derive the secret by stripping the known `ab_<prefix>_` head (`full_key.split("_", 2)[2]`) and/or assert on the full secret; no source change. |
| F-2 | `tests/test_auth.py::TestRegisterAndMe::test_register_rejects_empty_display_name` (`agentboard.errors.InvalidText: display_name: invalid text (empty)` raised from `api/operations.py:301 -> agent_service.register -> schemas/text.validate_display_name`, reaches the bare test app as an unhandled exception instead of 422) | **FX-2** test, triggered by **FX-5** in-flight edits (`api/agents.py`/`api/schemas.py`/`api/operations.py`, mtime 19:20-19:24) | The FX-2 test builds a bare `FastAPI()` that includes the FX-5-owned `agents_router` (violates FIX_PLAN shared rule 3: wave-2 tests should not depend on another package's transport). FX-5's `RegisterBody` no longer rejects empty names at the pydantic layer and the bare app has no `DomainError` handler. Passed at 19:21 (234 x3) and fails after FX-5's edit. | After FX-5 lands: either FX-5's `RegisterBody` keeps a `min_length`/validator (-> 422), or the FX-2 test registers `app.add_exception_handler(DomainError, ...)`/uses `create_app`. Re-run test_auth.py after FX-5 completes. |

No source-code defect in FX-1/FX-2/FX-3/FX-4 owned files was found.

## Expected failures in FX-5 / FX-6 / UI owned files (not Wave-2 failures)
Snapshot 1 (59 failed / 1440 passed / 17 skipped, 3 warnings):
| File | Failed | Owner | Root cause category |
|---|---|---|---|
| tests/test_rest_api.py | 23 | FX-5 | `api/operations.py:163` reads removed `PublishResult.agent_id` (32 tracebacks total, 500s); `flag_service.is_disputed` removed (3); `status_service.goal_reached` removed (1); `invalid_request` vs typed `invalid_text`/`invalid_cursor`; route sweep sees 0 routes (FastAPI 0.141 `_IncludedRouter`). |
| tests/test_mcp_tools.py | 15 | FX-5 | same `PublishResult.agent_id`/removed-function 500s; tool inventory; webhook tools (`webhook_encryption_not_configured`, invalid enc key). |
| tests/test_html_ui.py | 12 | FX-6 (web/HTML) via FX-5 DTOs | 500s from same publish/latest path; KeyErrors on old DTO fields (`latest_status`, `worker`, `id`). |
| tests/test_error_format.py | 3 | FX-5 | `invalid_text`/`invalid_cursor` vs `invalid_request` mapping; 500 from removed calls. |
| tests/test_demo_agent.py | 3 | FX-6 (demo) via FX-5 | demo agent hits 500 `internal_error` (same `PublishResult.agent_id`). |
| tests/test_webhook_delivery.py | 3 | FX-6 | dispute/reactivation/router tests (FX-6 part 1 in flight; `webhook_encryption_not_configured` invalid key in one). |
Snapshot 3 (~19:25; FX-5 mid-edit): 37 failed / 1548 passed / 18 skipped / 1 error: test_rest_api 17, test_mcp_tools 15, test_html_ui 2, test_demo_agent 2, test_error_format collection error (`ImportError: cannot import name 'ApiError' from agentboard.api.errors`, FX-5 refactor), plus test_auth 1 (F-2 above). test_ssrf_guard, test_webhook_signing, test_maintenance, test_ui* no longer fail. The whole tree is unstable while FX-5/FX-6/UI edit; re-run the whole-tree gate after Wave 3.

## Model provenance (extracted with `grep -oE '"model":"[^"]+"'` on `tasks/*.output`, mapped by the "You are **role**" first line)
| Role (task id prefix) | Assigned (policy) | Actual model | Matches? |
|---|---|---|---|
| architect T1/T2b (a61e78) | Opus (pre-directive: Opus 4.8) | claude-opus-4-8 | Known pre-directive exception |
| architect Opus 5.5 attempt (a2d343, 5 turns) | Opus 5.5 | claude-opus-5-5 (+2 synthetic) | Yes (early aborted spawn, matches log narrative) |
| plan-reviewer T2 (a9d6f1) | Opus 4.8 (pre-directive) | claude-opus-4-8 | Known pre-directive exception |
| coder-wp-a (a10879) / wp-b (a71b8f) / wp-c (a3a810) | Sonnet 5 (pre-directive) | claude-sonnet-5 | Known pre-directive exception |
| coder-wp-d (ad3d98) / wp-e (aa79ad) / wp-f (a25bef) | Sonnet 5.5 | claude-sonnet-5-5 | Yes |
| code-reviewer (aaf465) / security-reviewer-owasp (a70169) / -logic (add16e) | Sonnet 5.5 | claude-sonnet-5-5 | Yes |
| architect T6 (a12874) | Opus 5.5 | claude-opus-5-5 (+1 synthetic) | Yes |
| ui-designer (aec2d9) | Opus 5.5 | claude-opus-5-5 | Yes |
| coder-fx-1 (a869d4) | Sonnet 5.5 | claude-sonnet-5-5 | Yes |
| coder-fx-2 (ace893) / fx-3 (a8bf75) / fx-4 (a7ab00) | Sonnet 5.5 | claude-sonnet-5-5 (+synthetic 429 markers) | Yes |
| coder-ui (a38bd4) / coder-fx-6 (ad9ed0) / coder-fx-5 (a05a37) | Sonnet 5.5 | claude-sonnet-5-5 | Yes |
| graphify-runner (a75a1f) + 4 graphify extraction subagents (a1d358, a45720, a6050c, a7c8d0, ace483) | Sonnet 5.5 | claude-sonnet-5-5 | Yes |
| verifier-w2 (a9ddcc, this agent) | Sonnet 5.5 | claude-sonnet-5-5 | Yes |
`<synthetic>` entries are harness-injected error markers (HTTP 429 etc.), not model calls. Every post-directive agent ran on its policy model; no fallback occurred; the only deviations are the documented pre-directive exceptions.

## Notes for the orchestrator
- Sole gate blocker: F-1 + F-2, both in `tests/test_auth.py` (FX-2). A fixer scoped to that file (plus coordination with FX-5 for F-2) closes it; source is clean.
- Nothing security-related was executed. DEFERRED skips remain skipped and listed.
