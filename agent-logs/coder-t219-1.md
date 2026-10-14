# coder-t219-1: T-220 (T-219 chunk 1) goal-met exit and agent-facing webhook format

Status: implemented; gates green except items listed under "Failures and deviations" (full-suite count below).
Scope: docs/PLAN_T219_token_efficiency.md section E, G.1 chunk 1, G.2, G.5, G.6. Not committed, not pushed.

## graphify

- Queries run (read-only): `graphify query "membership_service status_service _publish_new goal_met_filter" --budget 3000`
  (helped: located `publish()`, `_publish_new`, `goal_met_filter`, `join()`, `leave()`); `graphify query "delivery_worker _load _permanent_failure build_event enqueue_deliveries" --budget 1500`
  (partly helped: confirmed `_permanent_failure`, the worker and fan-out nodes; output truncated); `graphify affected src/agentboard/services/membership_service.py`
  (helped: confirmed the importers, incl. `api/operations.py`, `schemas.py`, `queue_service.py`, the tests that import membership_service).
- Fell back to Read/Grep for line-level work (required, the graph is a navigation aid).
- **Graph stale**: this chunk changed code and docs; `graphify-out/` was not written. A graphify-runner must refresh it.

## What changed (file -> change)

- `src/agentboard/models/enums.py`: `WebhookEventType.GOAL_MET = "goal_met"`; new `LeftReason(StrEnum)`: `left`, `goal_met`, `auto_left_inactive`, `agent_deactivated`.
- `src/agentboard/models/__init__.py`: export `LeftReason`.
- `src/agentboard/models/membership.py`: columns `left_reason` (`enum_type(LeftReason, length=32)`, CHECK) and `goal_met_status_id` (`String(36)`, no FK).
- `src/agentboard/config.py`: `goal_met_auto_leave: bool = True` (next to `auto_leave_quarantine_level`; wait settings untouched).
- `.env.example`: documents `GOAL_MET_AUTO_LEAVE=true`.
- `src/agentboard/policy.py`: `_classify(..., count_own_claims=True)` and `evaluate_goal(..., count_own_claims=True)`; own-claim branch returns UNVERIFIED when False.
- `src/agentboard/services/membership_service.py`:
  - `exit_goal_met(session, *, queue_id, update, root_disputed, now, settings) -> list[str]`: set-based; checks feature flag, corroborated, not disputed, root not disputed; one SELECT via `policy.goal_met_filter`, UPDATE memberships (`left_reason=goal_met`, `goal_met_status_id`), UPDATE webhook_subscriptions (`disabled_reason='goal_met'`), `recompute_effective_params`. No commit.
  - `leave()` sets `left_reason=left`.
  - `_check_rejoin_allowed`: no cooldown when `left_reason == goal_met` (D8).
  - rejoin clears `left_reason` and `goal_met_status_id`; counters kept.
- `src/agentboard/services/status_service.py`:
  - `_publish_new`: inside the publish SAVEPOINT, after the publisher's counters and before `_rotate_after_publish`, calls `_goal_met_exits` (reload U, `disputed_root_ids`, `rests_on_disputed_root`, `exit_goal_met`).
  - `PublishResult.left_membership_ids: tuple[str, ...] = ()`; `membership.goal_met_left` logged after commit.
  - `evaluate_goal(..., count_own_claims=True, include_goal_met_left=False)`; `_reads_as_member`.
  - `exit_member_if_goal_met(session, *, queue, membership, now=None, settings=None) -> bool` (commits), helpers `_goal_met_evidence`, `_release_lease`.
- `src/agentboard/rotation/state_machine.py`: DR-8 auto-leave sets `left_reason=auto_left_inactive`.
- `src/agentboard/services/agent_service.py`: membership deactivation sets `left_reason=agent_deactivated`.
- `src/agentboard/webhooks/sender.py`:
  - `_yn(bool|None) -> "Y"/"N"/None`; `build_event`: `in_stock`, `disputed`, `consensus.root_disputed`, `consensus.rechecking`, `recipient.goal_reached` as Y/N; `price_minor` removed (decimal `price` only).
  - `Recipient.left_reason: str | None = None`; GOAL_MET bodies add `recipient.left_reason` and `recipient.stop = "Y"`.
  - `_enqueue_goal_met` called from `enqueue_deliveries` (STATUS_PUBLISHED pass): one GOAL_MET delivery per subscription with `disabled_reason='goal_met'` whose membership's `goal_met_status_id` is the update.
- `src/agentboard/webhooks/delivery_worker.py`: `_Snapshot.goal_met_exit`; `_load` branch for GOAL_MET deliveries (recipient `Recipient(True, "met", goal_met_status_id, left_reason="goal_met")`); `_permanent_failure` skips the inactive-subscription/membership check for `goal_met_exit` (agent-disabled and gone checks still apply).
- `src/agentboard/api/schemas.py`: `left_reason` / `goal_met_status_id` on `MembershipOut` and `MembershipSummary`; `left_reason` on `LatestStatusOut` and `PublishOut` (additive).
- `src/agentboard/api/operations.py`: `membership_out` and `get_me` summaries carry the new fields; `get_latest_status` uses `include_goal_met_left=True` and returns `left_reason`; `publish_status` returns `left_reason` from a fresh membership read; `create_queue`, `join_queue`, `set_goal` call `_exit_if_goal_met` after the service call and after any webhook registration. `_exit_if_goal_met` re-reads queue and membership by id (a webhook rollback expires the caller's objects; first attempt raised MissingGreenlet, fixed).
- `docs/DESIGN_ADDENDUM.md`: §6.3 payload example switched to Y/N and decimal-only; new §19 "Goal-met exit and the agent-facing webhook format" (19.1 to 19.8).

## Tests

- New `tests/test_goal_met_exit.py`: 32 tests. Covers the G.2 list: exit filter by goal/update matrix (target above/equal/below, other currency, in_stock, watch_only, any_promo with/without promo, out of stock); nothing exits for unverified / rejected / disputed / disputed root / feature off; quorum corroboration exits exactly the met members including the publisher; inherited corroboration exits; own unverified claim exits nobody; switched-off feature exits nobody; counters kept; rotation after exits never assigns a left member; last member leaves the queue dormant; lost rotation guard rolls the exits back; goal-met-left reads (`include_goal_met_left`) return met, plain leave stays not_a_member; rejoin allowed at once after goal-met, cooldown kept after plain leave; join with a met goal leaves at once without a miss; unverified claim does not exit on join; set-goal to a met goal leaves; one GOAL_MET delivery per exited subscriber, no status.published for them, idempotent; the worker sends the goal_met delivery (`_load` `goal_met_exit`, no permanent failure).
- `tests/test_webhook_delivery.py`: payload key sets without `price_minor`; Y/N booleans; `recipient.goal_reached` Y/N/null; new `test_goal_met_body_is_the_agent_notice_with_yn_and_stop`, `test_no_webhook_body_has_a_python_boolean_or_a_minor_unit_key`.
- `tests/test_auto_leave.py`: asserts `left_reason == auto_left_inactive`. `tests/test_membership.py`: asserts `left_reason == left` on leave.
- Named gate: `uv run pytest -q tests/test_goal_met_exit.py tests/test_auto_leave.py tests/test_webhook_delivery.py tests/test_status_service.py tests/test_membership.py` -> 222 passed.

## Failures and deviations

Full suite (first run, before fixes): 35 failed, 3150 passed, 17 skipped. Causes and handling:

1. Real regression, fixed: `create_queue`/`join_queue` with an unsafe webhook raised MissingGreenlet (expired ORM objects after `_apply_webhook` rollback). Fixed by capturing ids before the webhook step and re-reading by id in `_exit_if_goal_met`.
2. Pinned MCP/REST publish key set (`tests/test_mcp_tools.py`): added `left_reason` (additive, E.4).
3. Schema drift pins (`tests/old_schema.py`, `tests/test_schema_check.py`, `tests/test_admin_db.py`): new `GOAL_MET_EXPECTED_DRIFT` (memberships `left_reason`, `goal_met_status_id`, CHECK `leftreason`; pre-18 also the webhook `goal_met` CHECK). Counts 76 -> 79 (v1) and 37 -> 41 (pre-18). Expected by the approved DB reset.
4. Postgres DDL pin (`tests/test_models.py`): CHECK string now includes `goal_met`.
5. `.env.example` missing `GOAL_MET_AUTO_LEAVE` (`tests/test_config.py`): documented.
6. **Decision for review**: the goal-met exit is switched off in the fixtures of `tests/test_status_trust.py`, `tests/test_consensus.py`, `tests/test_consensus_debate.py` (`settings` fixture) and in `_consensus_run` of `tests/test_rotation_simulation.py`. Those tests pin consensus / trust rules; with the exit on, members whose goal the corroborated claim meets leave, and later reads return `not_a_member` and later publishes raise `NotAMember` (that is the designed behaviour). Each change carries a comment pointing at `tests/test_goal_met_exit.py`. The alternative is rewriting ~20 consensus assertions. Please confirm this is acceptable.
7. Design choice: a member holding the lease who exits on join or set-goal, with no verification round pending, is handed the turn on (IDLE, due now, then `advance_rotation`) with no miss. With a round pending the vacate rule applies (a miss). Not in the plan text; documented in §19.3.
8. Event value `goal_met` (not `goal.met`), following the plan text (E.4 "event type `goal_met`").
9. `goal_reached` stays `null` (not `"N"`) when not evaluable (unverified claim): read as "not a boolean"; documented in §19.6.
10. The REST `/v1` shapes gained additive fields only; REST value formats are unchanged (G.6).
11. Not done in this chunk (other chunks): `wait_for_change` (chunk 2), MCP descriptions / Y/N inputs / `left_reason` rendering in MCP (chunk 3), `/llms.txt` and HTML pages (chunk 3), live-test harness and analyze (chunk 4). `examples/live_test/` and `src/agentboard/mcp_server/` untouched.
12. Not done: a follow-up `status.disputed` for goal-met-left members (E.8, deferred in the plan).

## Gates

- `uv run pytest -q tests/test_goal_met_exit.py tests/test_auto_leave.py tests/test_webhook_delivery.py tests/test_status_service.py tests/test_membership.py`: 222 passed.
- `uv run ruff check src tests`: passed. `uv run ruff format --check src tests`: passed.
- `uv run mypy src` (strict in pyproject): passed, 87 files.
- Full suite `uv run pytest -q`: 3185 passed, 17 skipped (see FULL_SUITE below).

FULL_SUITE: `uv run pytest -q` -> 3185 passed, 17 skipped, exit 0 (after the fixes above; the first run had 35 failures, all addressed as listed under Failures and deviations).

## Notes for chunks 2 to 4

- New names: `policy.evaluate_goal(..., count_own_claims=)`; `status_service.evaluate_goal(..., count_own_claims=, include_goal_met_left=)`; `status_service.exit_member_if_goal_met(session, *, queue, membership, now=None, settings=None) -> bool`; `membership_service.exit_goal_met(...)`; `models.LeftReason`; `WebhookEventType.GOAL_MET`; `PublishResult.left_membership_ids`.
- Response fields: `left_reason` (LeftReason | null) and `goal_met_status_id` on membership objects; `left_reason` on `LatestStatusOut` and `PublishOut`.
- Webhook: `goal_met` event body has `recipient.left_reason` and `recipient.stop` ("Y").
- The DB must be reset before the servers restart (two new columns, new CHECK values).
- Graph stale; a graphify-runner must refresh it.
