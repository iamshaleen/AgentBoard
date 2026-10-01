- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-fx-3 log — FX-3 Rotation, membership, queue governance & agent lifecycle (T6 Wave 2)

## Status checkpoints (updated incrementally)
- [x] Read FIX_PLAN FX-3, DESIGN_ADDENDUM §1/§2/§6.5/§7.4, coder-fx-1 log, reviews, reviewer sim scripts.
- [x] `src/agentboard/rotation/{state_machine,tick,__init__}.py` rewritten (rotation_key order, misses/quarantine via policy, Recovery/Verification turns, SQL pick, fast paths, `count_other_eligible`, tick capped/ordered/excludes archived+dormant, injectable `now`).
- [x] `services/queue_params.py`, `services/membership_service.py`, `services/queue_service.py`, `services/agent_service.py` written (ruff+mypy clean).
- [ ] tests: `test_rotation_simulation.py` written (S0-S8, 2 profiles), being debugged; `test_rotation`, `test_membership`, `test_queue_uniqueness`, `test_queue_concurrency`, `test_queue_params`, `test_agent_service`, `test_queue_service` still to rewrite/write.
- [ ] Pre-fix numbers (original src snapshot at `$SP/orig`, reviewer `simlib.py`/`sim_rotation.py`).
- [ ] Final verification + report.

## Decisions so far
- `advance_rotation(..., check_assignee=False)`: new optional kwarg. Fast paths (IDLE not due / dormant NULL-due, ASSIGNED within lease) issue no membership query; leave/disable/deactivate pass `check_assignee=True` to detect the vacate immediately.
- Member pick happens inside the SAVEPOINT after the miss writes; guarded UPDATE last; lost guard rolls everything back.
- Dormant queue (`next_check_due_at IS NULL`) is woken by join; join also wakes a queue waiting on quarantined members when the joiner is the only eligible one.
- `begin_nested()` as the first statement of a pysqlite transaction commits on RELEASE (verified empirically); db.py is FX-1's, noted for the report.
- Simulation inlines the publish-success transition (FX-4 owns `status_service.publish`).
- S3 (30 silent Sybils) measured 0.79-0.82 of baseline (design target 0.8): inherent (one wasted lease per check cycle).
- RESOLVED design finding (found by the sim variant 10 honest + 2 ping-pong): with the addendum's literal rules, Verification turns move the cursor to the next reliable member and the following Regular pick takes the next eligible after that; with >= 2 reliable members the two picks lock into a parity that never reaches unproven honest members (6 of 10 honest members were never assigned in 48 h). Fix (deviation D-cursor): a Verification turn is an *extra* turn and does NOT move `last_assigned_membership_id`; Recovery turns still move it. INV-2 is therefore asserted over non-verification assignments only.
- Sim harness: hooks run before `setup()`; S8 needed that for per-bot votes.

## Scope change (user, via orchestrator): MVP first, security tests deferred
Adversarial simulation scenarios are skipped (`@DEFERRED` = `pytest.mark.skip(reason="DEFERRED security phase: BL-1")`), kept unweakened in `tests/test_rotation_simulation.py`: S1 (3H+2 ping-pong; plus 10+2, 3+3, 1+1 variants), S2 (10 silent), S3 (30 silent), S4 (abandoners), S8 (tiny-lease attacker vote). Kept and running (functional): S0 baseline, S5 (lone member stops publishing: no reset, wait for earliest release, resume resets), S6 (slow honest never quarantined), S7 (operator disables an honest member mid-turn: vacate = miss, reassigned at once, never assigned again).

## DEFERRED (security phase)
Numbers observed before skipping (production defaults 900/300, 48 h, injected clock, real services + real tick; FAST = interval 30/lease 10/no cooldown/quarantine base 120, 4 h):
| scenario | result (before the verification-cursor fix) |
|---|---|
| S0 3 honest | 304 honest publishes (baseline B), max gap 960 s |
| S1 3H + 2 ping-pong, prod | 298 (0.98 B), max gap 1259 s, each Sybil assigned 6 times (INV-5 bound 9); FAST 407 vs 412 |
| S2 3H + 10 silent | 274-277 (0.90-0.91 B); FAST 391/412 |
| S3 3H + 30 silent | 240 (0.789 B, seed 1), 249 (0.819 B, seed 2); FAST 366-368/412 (0.89) |
| S4 3H + 2 abandoners | 304 (1.0 B) |
Open issues to hand to the security phase / architect:
1. **S3 target 0.8 is not reachable by construction.** With 30 silent newcomers each entitled to ~6 probation turns in 48 h, nearly every regular check wastes one lease (300 s of a ~1140 s cycle): ratio ~ 1140/1440 = 0.79. Design sets >= 0.8.
2. **Newcomer starvation by cursor parity (found, partially fixed).** Literal addendum rules: Verification (and Recovery) turns move the cursor to the next *reliable* member; the following Regular pick takes the next *eligible*. With >= 2 reliable members the two picks lock into a parity that never reaches unproven members. Minimal trace (10 honest + 2 ping-pong, prod, seed 1; keys shown as first 4 hex): circle `2475(N) 67f7(N) 924a(R) 96ad(R) a222(PP) a449 b66f d527(N) d9d9(N) eaf7(PP) f33d(N) f472(N)`; assignments 924a(reg) -> 96ad(verify) -> a222(PP miss) -> 924a(recovery, wrap: skips a449..f472) -> 96ad ... later 96ad(reg) -> a449(verify) ; b66f(reg) -> 924a(verify wrap) ... only 924a/96ad/a449/b66f were ever assigned (77/77/76/74 turns); 6 honest newcomers got 0 turns in 48 h. Applied fix (deviation D-cursor): a Verification turn does not move `last_assigned_membership_id`. After it, the same scenario still shows honest starvation windows (post-fix assertion failures: 10H+2PP prod: honest-1 unassigned 4:59:15 vs window 3:40; S3/S2 FAST: honest-0 unassigned 2:54:55; S3 prod: honest-2 unassigned 1 day 22 h). Remaining cause not analysed (Recovery jumps over unproven honest members that sit behind a delinquent one; INV-3 only protects *reliable* members). Needs an architect decision: e.g. Recovery must not skip unproven *non-delinquent* members, or give newcomers a guaranteed turn per lap.
3. Design gap: Regular-turn wake of a queue whose only eligible member is a joiner (implemented: `_wake_and_advance`).

## Milestone: tests/test_rotation.py rewritten (32 tests green, mypy clean) — includes deterministic stale-plan lost-guard test, tick-vs-request race, leave-during-assignment, fast-path no-membership-query, capped/ordered tick, dormant queues, verification turns, count_other_eligible.
- Milestone: tests/test_membership.py (29), test_queue_uniqueness.py + test_queue_concurrency.py (15 incl. CR-3 same-agent create races, 3 consecutive green runs) done. `create_or_get`/`search` now pass `allowed_task_types=settings.task_types_allowed` to FX-2's `canonical_key`.
- Milestone: test_queue_params (14), test_queue_service (10), test_agent_service (11) written and green.

## Final verification (2026-09-29)
```
$ uv run ruff check <owned src + tests>            -> All checks passed!
$ uv run ruff format --check <owned src + tests>   -> 16 files already formatted
$ uv run mypy <owned src: rotation/ services/{__init__,membership_service,queue_service,queue_params,agent_service}.py>
Success: no issues found in 8 source files
$ uv run mypy <owned tests (8 files)>              -> Success: no issues found
$ uv run pytest <8 owned test files> -q   (3 consecutive runs, incl. concurrency + functional simulation)
119 passed, 17 skipped in 17.23s / 17.46s / 17.70s     (17 skipped = DEFERRED security-phase scenarios)
$ uv run pytest -q --ignore=tests/test_ssrf_guard.py      (whole suite, only to enumerate others' failures)
87 failed, 1104 passed, 17 skipped, 38 errors   (test_ssrf_guard.py fails at collection: FX-6)
```
Tests written/rewritten: test_rotation (32), test_membership (29), test_queue_uniqueness+test_queue_concurrency (15), test_queue_params (14), test_queue_service (10), test_agent_service (11), test_rotation_simulation (8 run + 17 deferred).

### Expected failures in files I do not own
| file (count) | cause | owner |
|---|---|---|
| test_rest_api (24), test_mcp_tools (15), test_html_ui (12), test_demo_agent (5) | `api/operations.py:163 _statuses_out` reads `agent_id` off FX-4's new `PublishResult` (publish returns a wrapper now) -> 500 on publish; a few also assert old codes | FX-5 |
| test_error_format (3), test_rest_api (2) | old expectations `invalid_request` where the new typed codes `invalid_text` / `invalid_cursor` are returned | FX-5 |
| test_webhook_delivery (10 failed + 38 errors), test_webhook_signing (18), test_ssrf_guard (collection error: `is_address_allowed` removed) | FX-1 config changes (prod fail-fast, MultiFernet list) + CR-16 | FX-6 |
None is caused by a defect in FX-3; `api/operations.py` still imports `advance_rotation, to_aware_utc` from `rotation.state_machine` (both still exported) and uses `queue_service`/`membership_service` calls whose signatures are backward-compatible (new keywords are optional).

## Deviations
1. `advance_rotation(..., check_assignee=False)` extra optional kwarg (C-3 says "unchanged signature"; compatible). Reason: the "fast paths issue no membership query" acceptance criterion vs the vacate rule.
2. Dormant queues: `advance_rotation` treats IDLE + `next_check_due_at IS NULL` as "nothing to do" (fast path); the JOIN sets the queue due (`_wake_and_advance`) instead of `advance_rotation` treating NULL as due. Join also wakes a queue that is only waiting on quarantined members when the joiner is the sole eligible member (avoids an honest newcomer waiting up to 7 days).
3. **D-cursor**: Verification turns do not move `last_assigned_membership_id` (see DEFERRED item 2); INV-2 is therefore about non-verification turns.
4. `AgentNotFound` (`agent_not_found`, 404) defined locally in `agent_service.py` (no such code in `agentboard.errors`).
5. Extra optional keywords: `join(..., settings=)`, `set_preferences(..., settings=)`, `agent_service.register/rotate_key/deactivate_self(..., settings=)`, `set_disabled(..., settings=)`, `search(..., settings=)`, `tick.run_tick_once(..., now=)`, `tick.due_queue_ids(..., settings=)`.
6. `queue_service.archive_idle_queues` and all agent_service mutators COMMIT (each is a whole unit of work).
7. `create_or_get` of a brand-new queue does not advance rotation (queue stays IDLE + due, S4); duplicate-create joins do.
8. `pick_next` and `rotation.to_aware_utc` re-export removed from `rotation/__init__` (pick is SQL now); `state_machine.to_aware_utc` still importable (it is `db.to_aware_utc`).
9. Simulation inlines the publish-success transition (FX-4 owns publish); pre-fix numbers were not re-run (adversarial runs deferred); reviewer's pre-fix figures: 48 h baseline 192 honest publishes; 2 ping-pong Sybils -> 3; 3 -> 3; 10 honest + 2 Sybils -> 10; silent Sybils: max honest gap 15 -> 30/65/165 min for 3/10/30 Sybils.
10. Observation for FX-1 (db.py): `session.begin_nested()` issued as the first statement of a pysqlite transaction is committed by its RELEASE (verified). Atomicity of composed units in this codebase relies on a DML statement preceding the SAVEPOINT (true in leave/publish/disable); an engine-level fix (`isolation_level=None` + explicit BEGIN) is recommended.

## Interfaces for FX-4 / FX-5 / FX-6
See the final report (source of truth is the code).
