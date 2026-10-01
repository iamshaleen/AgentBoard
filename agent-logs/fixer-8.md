# fixer-8 log — T-116 (DR-3), T-117 (DR-8), T-119 (test hermeticity)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## T-119 — code+docs DONE (gate pending)
- `tests/test_ui_integration.py::test_integration_headers_not_overwritten` now sets `DATABASE_URL` to a tmp_path file (monkeypatch env,
  `get_settings.cache_clear()` + `reset_engine_state()` before/after) and asserts the temp DB was created. Proven: with the repo-root
  `agentboard.db` renamed away the test passes (1 passed) and NO root `agentboard.db` is re-created; renamed back afterwards (159744 bytes, untouched).
- `.gitignore` lists `*.db`, `*.db-*` -> `agentboard.db` IS ignored (the repo is not a git repo here, so this is by the ignore file only).
- ADDENDUM §16.5: "is being corrected by T-115" -> "was corrected by T-115, T-119".

## T-116 — code+tests written (gate pending)
- New neutral module `src/agentboard/queue_params.py` (initial_params, recompute_effective_params, `recompute_all_queue_params` (startup, batched, keyset),
  `enqueue_param_refresh` (idempotent upsert), `process_param_refresh` (drain; per-queue txn; delete only if not re-requested)); `services/queue_params.py` is now a
  re-export shim (existing imports/tests keep working). Reason: rotation must not import `services` (auto-leave/ tick need the recompute) — verified by fresh-interpreter imports at the gate.
- New table `models/queue_param_refresh.py` (`queue_param_refresh(queue_id PK, requested_at)`), exported from `models`; created by `create_all` (old-schema DB test).
- `wiring.lifespan`: recovery -> `recompute_all_queue_params` (best effort, logged) -> tick.start. `tick.run_tick_once`: drains the refresh table first (failure logged, never breaks tick).
- `agent_service.set_disabled(..., recompute_params=True)`; CLI passes False -> `enqueue_param_refresh` + `advance_rotation(recompute_params=False)`.
- `admin.py`: notice, `queue_params_notice`, `QUEUE_PARAM_SETTINGS`, `_RECOMPUTING_COMMANDS` removed; docstring updated.
- Tests: `tests/test_queue_param_refresh.py` (17). REPLACED tests (assert removed behaviour -> assert new behaviour) in `tests/test_admin_cli.py`:
  TestQueueParamsNotice (3 tests: defaults/non-default notice text, disable prints notice) -> TestNoQueueParamsFromTheCliEnvironment (helpers gone; no notice on any command incl. disable);
  `test_notice_reflects_the_process_environment` -> `test_the_process_environment_is_not_reported_as_queue_settings`;
  assertions `"notice: this command recomputes and PERSISTS" in stderr` in `test_stdout_is_clean_and_logs_are_structured_on_stderr` and `test_disable_through_main_prints_only_the_result_and_audits_on_stderr` -> `"notice" not in stderr`;
  `test_enable_agent_prints_no_recompute_notice_but_disable_still_does` folded into `test_no_command_prints_a_notice` (enable/disable/rotate/list/show).

## T-117 — B done (flag_service + tests in tests/test_flags.py, 4 new); A (auto-leave) code done in state_machine (tests pending)
- `AUTO_LEAVE_QUARANTINE_LEVEL` (config, default 4, ge=0, 0 = off) + `.env.example`. Deviation (B): the flagging member always counts in E even if quarantined itself
  (otherwise E could be 0 with a real flagger; threshold floor is 1 either way — documented in the docstring/test).
- Fail-before evidence (temporary reverts, restored, files diffed): CLI back to recompute_params=True + no startup recompute + auto-leave default 0 + old `_eligible_flaggers` -> 16 of the new tests FAIL
  (TestLifespan x3, TestCliDoesNotComputeQueueParams x4, test_auto_leave x4, test_flags x3, test_s5b x2); all pass with the implementation.
- tests/test_auto_leave.py (10), tests/test_flags.py (+4), tests/test_config.py (+1 test, +1 default assert), tests/test_llms_txt.py (+1), tests/test_rotation_simulation.py (+s5b x2 profiles).
- REPLACED/ADAPTED: `test_s5_all_quarantined_no_reset` (both profiles) now runs with `auto_leave_quarantine_level=0` (the scenario tests INV-7 "no reset while silent"; the default now removes the lone
  silent member at its 4th quarantine, which made the resume-and-publish part unreachable: it failed 2/2 before the adaptation). The default behaviour is asserted by the new `test_s5b_...`.
  The DEFERRED (skipped) adversarial simulations S1-S4/S8 were not run; note for the security phase: they involve silent/ping-pong members and will now also see auto-leave at level 4.
- llms.txt: added the auto-leave sentence; trimmed ~30 chars elsewhere (removed "there is no private tier", shortened identifier-tier sentence, workflow item 6, dropped `webhook_url_not_allowed` from the error-code list, webhook "you left or were removed"); 9988 chars (< 10000).
- Docs: README (CLI section, config table rows, Known limitations: CLI bullet replaced by the S-007/auto-leave bullet), `.env.example`, ADDENDUM §1.3 (auto-leave), §1.6, §1.7, §1.10, §2, §3.5, §7.4, §17 rows M-21..M-23.

## Gate (final)
ruff check: All checks passed! | ruff format --check: 127 files already formatted | mypy src: no issues (68) | mypy tests examples: no issues (59) | node 99/99 |
fresh-interpreter import of every agentboard module: 68 modules, 0 failed, all ok (rotation imports nothing from services; `agentboard.queue_params` is the neutral home) |
coverage (project config): TOTAL 97 %, no module < 85 % (lowest: schemas/money 86, rotation/tick 88, services/agent_service 90); queue_params 98, flag_service 100, state_machine 97 |
suite: coverage run 1896 passed / 17 skipped / 0 failed with the repo-root agentboard.db renamed away (no root DB re-created); plain run after renaming it back: 1896 passed / 17 skipped / 0 failed,
root `agentboard.db` unchanged (159744 bytes, mtime 17:56) -> no test touches it. Baseline was 1862 -> +34 new tests.
Live check (port 8797, temp DB, real server): queue 900/300 -> restart with DEFAULT_CHECK_INTERVAL_SECONDS=1200 QUEUE_LEASE_DIVISOR=2 -> detail 1200/600 (`queue.params_recomputed_at_startup queues=1 changed=1`);
CLI disable-agent run with another env (DEFAULT=300, QUEUE_MAX_INTERVAL=600): stored stayed 1200/600, 1 refresh row, no QUEUE_ text on stderr; after <=1 tick 3600/600 (server's rule, CLI env would have given 600/200), 0 refresh rows.
Processes started and still alive: none (server PIDs 50379 and the restart, both stopped by literal PID; healthz now refuses). Root agentboard.db: renamed and restored, never deleted; gitignored via `*.db`.
