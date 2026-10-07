# Gate S, part 1 (verifier-s1): T-149 static/suite half and T-157

Checkpoint fa07caf, 2026-10-06. Model (actually ran): claude-sonnet-5-5. Read-only on source/tests/docs.
No servers started (verifier-s2 owns 8781-8783).

**Overall verdict: FAIL** (3 blockers: 2 stale tests, 48 mypy errors in tests; everything else PASS).

| # | Item | Command | Result | Verdict |
|---|---|---|---|---|
| 1a | Full suite, run 1 | `uv run pytest -q` | 3051 passed, 2 failed, 17 skipped, 156 s | FAIL |
| 1b | Full suite, run 2 | `uv run pytest -q -rs` | identical: 3051 / 2 / 17, 151 s | FAIL (no flakiness: same 2 failures, same counts) |
| 2 | Node UI suite | `node --test tests/test_ui_js/*.test.mjs` (Node v25.6.1) | 230 tests, 230 pass, 0 fail, 1.4 s | PASS |
| 3a | Lint | `uv run ruff check .` | All checks passed | PASS |
| 3b | Format | `uv run ruff format --check .` | 175 files already formatted | PASS |
| 3c | Types | `uv run mypy src tests examples` | **48 errors in 7 test files, 0 in src** (gate-r: clean, 153 files) | FAIL |
| 4 | T-157 bundle size | sum of `src/agentboard/ui/static/**` | 354,875 B vs budget 350*1024 = 358,400 B (3,525 B headroom); `test_size_budget` passes, per-file 40 KB cap holds | PASS |
| 5a | `/llms.txt` length | `len(LLMS_TXT)` | 13,443 <= 13,500 (`test_llms_txt.py` MAX_CHARS, green) | PASS |
| 5b | MCP tool count | `len(TOOL_NAMES)` | 17; `test_mcp_tools.py:208`, `test_accounts_auth.py:448` assert 17, green; `test_parity.py` green | PASS |
| 5c | EXPECTED_CODES | `tests/test_errors.py` | green (130 passed together with schema + ui-lint files) | PASS |
| 6 | Schema refusal + recovery | see below | pre-§18 DB refused, `db-reset-dev --force` recovers | PASS |
| 7 | Hygiene | `git status --short` after both runs | no `mail-outbox/` at repo root; see note on `qid`, `tok_alice` | PASS (with note) |
| 8 | Named tests exist | design §18.10.14 / §18.11 / tasks rows | all §18.10.14 names exist; §18.11 names exist under variant names, see below | PASS (info) |

## Failures (blockers)

### F1/F2: two stale tests in `tests/test_admin_users.py` (deterministic)
- `TestEmailCommands::test_mail_test_sends_one_message_through_the_configured_backend` fails at `tests/test_admin_users.py:493`
- `TestEmailCommands::test_cli_set_password_and_mail_test_drain_before_exit` fails at `tests/test_admin_users.py:546`
- Both: `ValueError: not enough values to unpack (expected 1, got 0)` from `(path,) = (tmp_path / "box").glob("*-test-*.json")` (and `*-password_changed-*.json`).
- Root cause: the product is right and the tests are stale. T-189 / §18.11.12 item 5 made `OutboxMailer` write only into `<MAIL_OUTBOX_DIR>/agentboard-outbox/` (`src/agentboard/mail/backends.py:41` `OUTBOX_SUBDIR`, `:65` `self.directory = self.root / OUTBOX_SUBDIR`). The mail is sent ("sent", exit 0) but lands in `box/agentboard-outbox/`. The tests glob `box/` directly. Fix: glob `(tmp_path / "box" / "agentboard-outbox")` (as `tests/test_mail.py:80`, `test_t189_accounts.py:363`, `test_password_reset.py:445` already do). Both are on the §18.10.14 named-test list, so the T-189 coder missed this file.

### F3: mypy regression, 48 errors in 7 test files (src is clean)
Counts: `tests/test_consensus.py` 28 (22 arg-type at ~1385/1401 `Settings(**dict[str, int])`, `:568` comparison-overlap Verification.DEBATED vs CORROBORATED, `:1050` `agentboard.policy` does not export `GoalStatus`, `:1197-1198` LogRecord.reason / unused ignore, `:1321-1333` `datetime | None` + timedelta), `tests/test_consensus_debate.py` 11 (`:854-860` same datetime/timedelta pattern, comparison-overlap), `tests/test_account_hardening.py` 2, `tests/test_password_reset.py` 3 (attr-defined), `tests/test_email_verification.py` 1 (attr-defined), `tests/test_t184_fixes.py` 2 (unused-ignore), `tests/test_ui_stub_email.py` 2 (`:303` `confirm_reset(**dict[str, object])`). Root cause: loosely typed test helpers and dict-splat kwargs added in T-146/T-155/T-184/T-186/T-188 were never mypy-checked (the task rows say "UNTESTED, final gate pending"). Repro: `uv run mypy src tests examples`.

## Skips (17, same in both runs): all legitimate
All in `tests/test_rotation_simulation.py` (lines 827, 847, 863, 873, 894, 1004), reason "DEFERRED security phase: BL-1" (4+3+2+4+2+2). They are the documented deferred-security items (`docs/reviews/deferred-security-register.md`). The contract-guard skips (`test_ui_stub_contract.py`, email guard) are gone: no skip outside that file.

## Item 6: schema check (temp DB only, env vars `DATABASE_URL=sqlite+aiosqlite:///<scratchpad>/pre18.db ENV=dev`)
1. Built a genuine pre-§18 DB from `git archive 3720805 src` (`init_models` with `agentboard.models` imported): tables agents, console_sessions, memberships, queue_param_refresh, server_heartbeats, status_flags, status_updates, task_queues, users, webhook_*.
2. Current `admin list-users`: exit 1, "cannot use the database ... no such column: users.email_verified_at", hint to run `db-check` / `db-reset-dev`.
3. `admin db-check`: exit 1, 15 differences (status_validators table missing; status_updates.consensus_* columns; task_queues.deferred_round_status_id / last_round_status_id; users.email_verified_at; ...).
4. App lifespan (`main._build_app()`): CRITICAL `schema.drift_detected` (differences 15, mode strict) and `SchemaDriftError: AgentBoard refuses to start`.
5. `uv run python -m agentboard.admin db-reset-dev --force`: backed up db/-wal/-shm to `.bak-<ts>`, created fresh schema, exit 0, `schema OK`; `db-check` afterwards exit 0 "schema OK"; `list-users` works.
6. `tests/test_schema_check.py` green (drift counts consistent).

## Item 7: hygiene
- `mail-outbox/` never appeared at the repo root after two full suite runs (checked after each). Default `MAIL_OUTBOX_DIR` is `./mail-outbox` (`src/agentboard/config.py:211`), so the earlier directory most plausibly came from a live/dev server or demo run with default settings, not from the suite. `.gitignore` does not list `mail-outbox/` at the moment of checking (git check-ignore returned nothing for it) although §18.10.14 says WP-EMAIL adds it: ADVISORY, add `mail-outbox/` to `.gitignore`.
- Untracked `qid` and `tok_alice` at the repo root (mtime 12:41, written after my first run finished and unchanged by the second run; no reference in tests/src). Not created by the suite; presumed to come from verifier-s2's live smoke (a queue id and a token). Should be deleted by their owner before commit; `tok_alice` holds a token.
- Other modified/untracked files: `agent-logs/{fixer-accounts-5,graphify-runner-7,orchestrator,tasks}.md` (other agents' logs) and `graphify-out/**`. `agentboard.db*` at the root is git-ignored (`*.db*`).

## Item 8: named tests
- §18.10.14: every `test_*` function name in the list exists (92 names; the 20 not found are test file names mentioned in prose, not functions).
- Task rows T-182..T-189: `test_read_only_is_not_a_query_parameter`, `tests/test_t184_fixes.py`, `tests/test_t189_accounts.py`, `test_consensus_debate.py` exist and pass (the two admin tests above excepted).
- §18.11 names that exist only under a different name (all semantically covered, not defects): `test_arc_pin_spans_platform_names` + `..._ignores_promo_code` -> `test_arc_pin_spans_platform_names_and_ignores_promo_code`; `..._covers_final_debated` -> `..._claims_only`; `..._oldest_matching_claim` -> `..._oldest_corroborating_rejection`; `test_concurrent_debates_start_one_attempt` -> `..._only_one_attempt`; `test_late_attempt1_vote...` -> `test_a_late_attempt_1_vote_does_not_count_in_attempt_2`; `test_rechecking_false_after_votes_until` -> `test_rechecking_lasts_until_votes_until`; reverification offset/proposer/busy -> `test_recheck_excludes_the_proposer_and_uses_the_attempt_offset`, `test_recheck_is_skipped_busy_when_another_claim_holds_the_pointer`; `test_debated_claim_is_never_met_never_prev_never_root` -> `test_debated_claim_is_never_an_inheritance_prev` + `test_policy.py::test_debated_claim_is_never_met_for_another_reader`; half-agree -> `test_tie_is_debated_not_corroborated`, `test_five_users_d_rejects_exhausts_with_half_agreeing_and_is_debated`.
- No same-or-similar counterpart found (low, advisory; may be covered inside larger tests): `test_debates_from_step1_are_decided_after_rotation`, `test_no_miss_for_the_closed_attempt`, `test_half_of_seats_not_half_of_votes`, `test_pct_67_at_least_half_is_debated_not_expired`, `test_net_bucket_refusal_reports_the_per_ip_bucket_name` (nearest: `test_net_bucket_refusal_does_not_spend_the_per_ip_bucket`).

## Required before the gate can PASS
1. Fix `tests/test_admin_users.py:493` and `:546` to look in `box/agentboard-outbox`.
2. Make `uv run mypy src tests examples` clean again (48 test-only errors).
3. Re-run the full suite once more after those test-only edits.
