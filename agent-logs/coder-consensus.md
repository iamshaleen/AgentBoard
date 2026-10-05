- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-consensus log (T-146 WP-CONSENSUS)

## 2026-10-01 - session 1

### Task received
Implement DESIGN_ADDENDUM §18.3 (consensus verification), §18.4 (display fields), §18.5 (config/errors/contract rows),
§18.7 WP-CONSENSUS brief, §18.9 (B1,B2,B5,B7,S1,S2,S3,S6,S15,S16 + R1-R4). Never touch ui/**, tests/test_ui*, design docs,
tasks.md, graphify-out/. No git stash/checkout/reset/restore/commit. Server port 8794 only.

### Plan
1. Read spec + current code (policy, state_machine, status_service, operations, schemas, mcp, sender, llms_txt, web).
2. enums/models/config -> policy (pure rules) -> status_service (vote/inherit/snapshot) -> state_machine (rounds, predict_next, S6)
   -> API (schemas, operations, MCP, sender, llms.txt, web page) -> demo `--dissent` -> tests -> README/.env.example
3. Gates (pytest x2, node, ruff, mypy), simulation S0/S5/S6/S7/S9, live smoke 8794 (2/3/5 users, --dissent).

### Progress notes
(appended below)

## 2026-10-05 - session 2 (coder-consensus-2)

- **Model (actually ran):** claude-sonnet-5-5
- **Graphify:** ran `graphify explain "status_service.py"` and `graphify query "StatusOut verification
  corroborated operations statuses_out"` for orientation (helpful for the importer list of
  `status_service` / `StatusOut`); everything else was read from source (the graph is a snapshot).
  **Graph stale** (code and docs changed; nothing written to graphify-out/).

### What was built
- Models: `Verification.REJECTED`, `GoalStatus.REJECTED`, `ConsensusVote`, `ConsensusDecidedBy`,
  `ConsensusState` (enums); `status_updates.consensus_*` columns; `task_queues.last_round_status_id`;
  new table `status_validators` (`models/status_validator.py`).
- `config.py`: `CONSENSUS_QUORUM_PCT` (1..100), `CONSENSUS_MAX_VALIDATORS` (1..50); `.env.example`.
- `policy.py`: `consensus_required`, `consensus_outcome`, `validator_offset`, `consensus_state`,
  `consensus_view`, `round_continues`, `can_inherit`, `goal_met_filter`, `rests_on_disputed_root`;
  `evaluate_goal` gains `disputed_root_ids`, `rejected` classification and precedence (S1, S2).
- `status_service.py`: vote scan with the conditional seat write and rowcount-gated counters (S3),
  `_finalise` (monotonic, flips agreeing attestations), inheritance (B5), validator snapshot (arc from
  `validator_offset`, <= 2 queries), `_rotate_after_publish` per B1/S16, `disputed_root_ids`,
  `publish.price_integer` (S15), log `status.consensus_decided` (replaces `status.corroborated`).
- `rotation/state_machine.py`: `_reassign` verification branch (seats by position, reliable first,
  `round_continues` before any pick, `verification_skipped {reason}`), miss/vacate writes
  `skipped_at` in the same SAVEPOINT, lease expiry after the round ended is not a miss (vacate always
  is), S6 auto-leave exemption when a round pointer is set, `predict_next`.
- API: `ConsensusOut`, `StatusOut.consensus`, `WorkerOut.turn_kind/current_assignee_name/next_assignee`,
  `QueueDetailOut.consensus_round`, untrusted_fields; REST = MCP; webhook `status_update.consensus`.
- `/llms.txt` rewritten (13495 chars <= 13500), MCP descriptions, queue.html, README, demo agent
  `--dissent N`, `agent.setup()` re-reads `/v1/me` after the first write (reads no longer create agents).
- Tests: `tests/test_consensus.py` (62), `tests/test_consensus_api.py`, policy tables, S9/S10 in
  `test_rotation_simulation.py` (real `status_service.publish`, B7), schema drift counts (71 / 32),
  and the migrations of the existing tests (goal-met validators now needed for any recheck).

### Findings
- S9 recorded 40 verification turns / 38 regular turns = 1.05 (5 users, 12 h); S10 (2 users) 1.00.
- A finalisation order effect: when one publish votes on several open claims, the newest claim is
  decided first and flips the publisher's own update with `root` = that newest claim (first outcome
  wins); tests use the real root.

### Handoffs / drift
- `src/agentboard/logging.py` (coder-accounts-3): `configure_logging` sets the `sqlalchemy*` loggers to
  `max(INFO, root)`, which makes SQLAlchemy log every statement at INFO. Breaks
  `test_admin_cli::...unreachable_database...`, `test_main` readiness (30 s timeout), and
  `test_webhook_delivery::TestNoSecretsInLogsOrLog` (when run after logging was configured). Should be
  WARNING for those loggers.
- `Settings.config_warnings()` is no longer empty at the defaults (`API_KEY_ENC_KEY is not set`,
  WP-ACCOUNTS); §18.3.8 / §18.5 wording "stays empty" is stale. My test only asserts no consensus warning.
- `webhooks/delivery_worker.py` (not in the §18.7 list) got a 4-line edit to pass `root_disputed` into
  `build_event` (webhook `consensus.root_disputed`).
- `tests/test_membership_accounts.py::...excludes_the_publishers_user...` changed (spec-driven: Q1 means
  the other member needs a goal the claim meets to be a validator); the user-based exclusion still holds.
