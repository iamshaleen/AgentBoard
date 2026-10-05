Model (actually ran): claude-sonnet-5-5

# fixer-accounts-5 — T-184 (T-150 review fixes: accounts / mail / security)

Graphify: ran `graphify query "mail_global dispatch _process rate_limit"` once for orientation (it surfaced
dispatch/rate_limit/auth/account files but mixed in unrelated nodes; graph predates the work, so I read source
directly). Graph is stale after these changes (note for the graphify-runner). `last_query_stamp` restored with git checkout.

New tests: `tests/test_t184_fixes.py` (42 cases). "Fails without fix" was checked by running the file against the
pre-change `src` (`git archive HEAD src` in the scratchpad, PYTHONPATH override): 35 of 42 failed; the 7 that
passed are regression pins (hostile characters the old regex already rejected, ordinary addresses, domain-error
refund, change-password dead-session guard, wrong-password refund of the key caps).

Changed existing tests: `tests/test_mail.py` (FakeSMTP accepts send_message kwargs; the retry test drives
`deliver()`/`_retries` instead of the removed blocking `send_with_retries`), `tests/test_password_reset.py`
(`test_new_token_supersedes_previous`: reset tokens no longer supersede, SL-7).

| Finding | Fix | Test |
|---|---|---|
| CR-1 | `auth.py` `_resolve_agent` deterministic uuid5 id; `Principal.agent_transient`; `rate_limit._check_read` one shared `general_read:{user}:transient` bucket | `test_cr1_*` |
| CR-2/SL-5/SO-4 | `dispatch.py` `_process`: cheap peek, build, consume only when a message exists; verify also spends `mail_global_verify` (cap minus `MAIL_RECOVERY_RESERVE_PERCENT`); suppression logged WARNING | `test_cr2_*`, `test_sl5_*` |
| CR-3 | `account.py` `_password_attempt` refunds only `DomainError`/`HTTPException` (not CancelledError/unknown); login refunds on `LoginFailed("changed")` | `test_cr3_*` |
| CR-4/SO-7 | `schemas.py`: caps from `passwords.MAX_*`; new-password fields transport 512 so every route answers `422 weak_password too_long`; current-password fields 128 (422 validation_error); reset `min_length=1` dropped | `test_cr4_*` |
| CR-5/SL-6 p1 | `buckets.py` `PINNED_KEY_PREFIXES` (never LRU-evicted), global `login_global`/`password_reset_global`/`signup_global` buckets consumed in the three `enforce_*_limit` deps | `test_cr5_*` |
| CR-6/SO-6 | `config.py` `mail_max_attempts` le=5; `dispatch.py` retries in a heap with not-before, worker never sleeps (`deliver`, `pending_retries`) | `test_cr6_*`, `test_so6_*` |
| CR-8 | `_guard_unchanged(new_hash=)` used by `change_password`; `email_service.VERIFY/RESET` used in account/agent services | `test_cr8_*` (first is structural) |
| CR-9 | `rate_limit.reserve_/refund_key_rotation/reveal`; routes reserve inside `_password_attempt`, refund on any non-cancel failure | `test_cr9_*` |
| CR-11 | resend refunds on dropped enqueue; dispatcher refunds `verify_email:{uid}` when a verify mail is suppressed | `test_cr11_*` |
| SO-1 | `passwords.py` atext+dots regex; `SmtpMailer` asserts one address, `send_message(from_addr, to_addrs=[to])` | `test_so1_*` |
| SO-5 | `OutboxMailer.prepare()` chmod 0700 + refuse loose/foreign dir (`OutboxDirectoryError`, called from `MailDispatcher.start`), `MAIL_OUTBOX_MAX_FILES` pruning | `test_so5_*` |
| SL-4 | `email_service.confirm_password_reset`: no read-then-decide; `was_unverified` from the UPDATE rowcount, key cleared by unconditional UPDATE | `test_sl4_*` (simulates the post-snapshot key commit with a cursor event on SQLite) |
| SL-7 | `_mint`: reset tokens do not supersede; at most 3 live reset tokens (oldest die) | `test_sl7_*` |

Config added: `MAIL_RECOVERY_RESERVE_PERCENT`, `MAIL_OUTBOX_MAX_FILES`, `RATE_LIMIT_LOGIN_GLOBAL_PER_HOUR`,
`RATE_LIMIT_PASSWORD_RESET_GLOBAL_PER_HOUR`, `RATE_LIMIT_SIGNUP_GLOBAL_PER_HOUR` (.env.example and README rows added);
`MAIL_MAX_ATTEMPTS` now 1..5. No DTO/response change beyond the 422 shape unification in CR-4.

Checks: ruff check + format clean on src and touched tests, mypy src clean, targeted suites (mail, reset, email
verification, accounts*, rate limit, passwords, config, logging, mcp tools, admin, auth, parity, main) 731 passed.
Full suite not run (final gate).

Handoffs: DESIGN_ADDENDUM §18.10.3b/§18.10.6/§18.10.7/§18.10.11 should be updated (reset tokens no longer supersede;
retry = re-queue with not-before; verify/recovery split of the global cap; new global buckets; strict email local
part; outbox 0700 + pruning). Behavioural notes: unicode local parts are now rejected (ASCII atext only); a
sustained global flood of logins/resets/sign-ups (above the new global caps) now gets 429 for everyone until the
hour refills, the accepted trade-off of a global cap (SL-6 /48 vs /64 stays with T-185).

# T-186 accounts/mail part (DESIGN_ADDENDUM §18.11.5-§18.11.8)

No graphify query this round (source already known). Graph stays stale.
- SO-2/SL-9: `auth.optional_credential_user_id`; `email_service.verify_email(credential_user_id=...)` checks it after token
  classification and before the spend (403 `email_verify_sign_in_required`, `details.reason` no_credential|other_account,
  token not spent; idempotent second click needs none). New `errors.EmailVerifySignInRequired`. Verify mail copy updated.
  Demo agent verifies with its API key; `tests/mail_helpers.verify_latest` logs in first.
- SO-3/S-5/S-6: `POST /v1/auth/email-token/inspect` (`email_service.inspect_email_token`, `EmailTokenInspectBody`,
  `EmailTokenInfoOut`), behind `enforce_email_token_limit`, no-store, no write, no address in logs.
- SL-6/S-8: `buckets.aggregate_net`, `*_net` actions, `RATE_LIMIT_IPV6_NET_FACTOR`; `rate_limit._ip_pairs` + `_reserve_all` pair
  per-IP and /48 buckets all-or-nothing for signup/login/password_reset/email_token; 429 keeps the per-IP name.
- CR-7: `config_warnings()` line; sign-up enqueues no verify job and spends no verify_email token when MAIL_BACKEND=disabled.
Tests: `tests/test_t186_accounts.py` (21). Existing tests adapted: verify calls now carry a credential (test_email_verification,
test_password_reset, test_account_logging), open-path lists (test_rest_api, test_accounts_auth, test_llms_txt), test_errors,
test_config (warning tests set EMAIL_VERIFICATION_REQUIRED=false next to MAIL_BACKEND=disabled).
