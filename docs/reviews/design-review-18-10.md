# Design review — DESIGN_ADDENDUM §18.10 (email verification, reset by email; T-155) + UI_SPEC §10.10

Reviewer: plan-reviewer-3 (claude-opus-5-5), 2026-10-05. Scope: `git diff -- docs/` (new §18.10, UI_SPEC
§10.10 and the pointer edits to the §18 status line, D-4, §18.8 Q4, §18.1.3, §18.1.4, the §18.1.9 sybil row, the
§7.0 banner, §18.6, UI_SPEC §10.1 and §10.4). Checked against §18.1 (threat model §18.1.9, buckets §18.1.6, B3, S10),
§18.9, and the working-tree code: `security/{auth,rate_limit,buckets,api_keys}.py`, `api/{deps,account,agents,
queues,status,webhooks}.py`, `mcp_server/server.py`, `services/account_service.py`, `config.py`, `wiring.py`,
`app.py`, `logging.py`, `tests/api_harness.py`, `tests/test_rest_api.py`, `tests/test_ui_stub_contract.py`. Other
agents are editing the code right now, so code references describe the tree as it stood during this review.

## Verdict: **REVISE**: 5 blocking items, all small text fixes

The design holds up well overall. Tokens: 256-bit, peppered hash, compared in constant time, sent in the fragment,
spent only by a POST behind a Confirm screen. Links come only from `PUBLIC_BASE_URL`. Reset requests do no DB work
on the request path and spend buckets identically for every email. The prod refusals are right.

**Gate coverage is complete.** Every key-authenticated board mutation goes through the write dependency of
`require_rate_limit`:
- REST: `CreateAgent`, `MembershipAgent` (via `MembershipQueue` for leave, goal, preferences and webhook PUT/DELETE,
  and directly for deactivate), `PublishAgent` and `FlagAgent`.
- MCP: all 9 write tools call `await require_rate_limit(action)(principal)` directly (`mcp_server/server.py:245-246`).

Two consequences:
- Leaving `mcp_server/**` out of the package is correct, provided the gate sits in the *body* of
  `_write_dependency` (S-1).
- Gate order is auth (so `session_not_allowed` comes first), then the email gate, then the bucket. This fits the
  session-scope rule.

The blocking items are about concurrency, the token lifecycle, the test harness, and two places where the text
contradicts itself.

## Blocking

**B-1. A login or key-create that races the reset can survive it, so E-7's eviction is not guaranteed.**
- *Location:* E-7; §18.10.3 step 4; §18.10.11 "Email squatting" row.
- *Code:* `account_service.login`, `create_or_rotate_key`, `reveal_key`, `change_password`.
- *Problem:* Each of these reads `password_hash`, ends the transaction, runs scrypt (B3), and then writes without
  checking that the hash is unchanged or the session still live. The squatter knows the old password. A request that
  passes scrypt just before reset step 4 commits, and writes just after it, survives the reset:
  - `login` gets a fresh session after `revoke_sessions`.
  - `POST /v1/account/key` mints a fresh key on the account that is now verified and owned by the real owner, so the
    key survives under E-7.
- *Required fix:* §18.10.3 must require compare-and-set in the write transaction of login, key create/reveal and
  password change:
  - proceed only if `users.password_hash` equals the hash that was verified;
  - for the session routes, also require that the caller's `console_sessions.revoked_at IS NULL`;
  - otherwise answer `401 invalid_credentials`.
- *Test:* add `test_reset_races_login_and_key_create`: inject a pause between verify and write, run the reset confirm
  in the gap, then assert there is no live session and no new key.

**B-2. The token lifecycle is incomplete.**
- *Location:* §18.10.1, §18.10.2, §18.10.3.
- *Problem:* `spent_reason='revoked'` is in the CHECK and the verify result table, but nothing ever writes it.
  Unspent reset tokens survive:
  - `POST /v1/account/password`;
  - `admin set-password`;
  - `admin disable-user` (and are then valid again after `enable-user`).

  Unspent verify tokens also survive a reset confirm, even though that confirm itself verifies the email.
- *Required fix:* say where tokens are revoked:
  - **Reset tokens:** password change, `admin set-password` and `admin disable-user` mark them `revoked`.
  - **Verify tokens:** a reset confirm marks them `superseded`.
- *Tests:* one per revocation point.

**B-3. The dispatcher lifecycle does not work in the ASGI test harness or the CLI.**
- *Location:* §18.10.6 (`start` in `wiring.lifespan`; `app.state.mail`); §18.10.10.
- *Problem:* ASGI test transports do not run lifespans (`tests/api_harness.running_mcp` docstring). If
  `app.state.mail` is created in the lifespan, as the webhook-worker pattern suggests, then:
  - every REST sign-up test (`test_rest_api`, `test_platform`, `test_rate_limit`, `test_accounts*`) fails;
  - `mail_helpers.verify_latest` has nothing to drain.

  The admin CLI (`set-password` → `password_changed`, `mail-test`) has no app at all.
- *Required fix:*
  - Construct the dispatcher and mailer in `wiring.configure_app` (it runs inside `create_app` and is already
    owned). The lifespan only starts and stops the worker task, and `enqueue` with no worker running just queues.
  - The CLI builds its own dispatcher and calls `drain()` before it exits.

**B-4. §18.1.9 still contradicts §18.10 on email enumeration.**
- *Location:* §18.1.9 "Credential stuffing" row; §18.10 header; E-6; §18.10.11.
- *Problem:* The §18.1.9 row still accepts the `409 email_taken` oracle on the grounds that "no verification flow
  exists to hide it". That is no longer true. The §18.10 header says it supersedes this row, but the row was not
  edited, and §18.10.11 cites §18.1.9 as its reason for accepting the oracle.
- *Required fix:* Edit the row to give the real reason. E-1 signs the person in and returns a key at once; a sign-up
  that hides whether the email exists would need a pending-account flow, which is deferred. Then say plainly in E-6
  and §18.10.11 that:
  - the account-existence oracle remains through sign-up, limited only by the per-IP `signup` bucket (10/h);
  - E-6 removes only the reset oracle.

  Also update UI_SPEC §10.2's `409 email_taken` copy to point to "Forgot your password?". That is the squatting
  victim's only path to the account.

**B-5. The DTO delta in §18.10.5 is wrong, so the acceptance condition cannot be met.**
- *Location:* §18.10.5 "the five models above are the exact delta"; §18.10.14 acceptance; UI_SPEC §10.10.6.
- *Problem:* The real delta is 9 models:
  - six new: `VerifyEmailBody`, `VerifyEmailOut`, the resend body, `PasswordResetRequestBody`,
    `PasswordResetConfirmBody`, `PasswordResetOut`;
  - three changed: `SignupOut`, `LoginOut`, `AccountOut`.

  `tests/test_ui_stub_contract.py` runs `model_validate` on the stub payloads. UI_SPEC says `stub-account` and
  `stub-legacy` carry no verification fields. If the two new response fields are required, the guard goes red for
  DTOs outside "the five", and "red only for the five" cannot be met.
- *Required fix:* List the exact delta, and either:
  - give the two new response fields defaults in the DTOs (the server always sets them), or
  - require the stub to add them.

## Non-blocking suggestions

**S-1. Where the gate lives, and the `Principal` field.**
- Put the E-3 gate in the body of `_write_dependency`. Its signature stays `principal` only; it reads `get_settings()`
  and `principal.email_verified`. Add no new `Depends` parameter, because MCP calls the function directly.
- Make `Principal.email_verified` a required keyword field, so it cannot default to allowing writes, and update
  `tests/api_harness.principal_for_agent`.
- Pin the precedence in tests:
  - a session on a write gets `session_not_allowed`;
  - an unverified key gets `email_not_verified`, before `require_member`, so an unknown queue answers 403, not 404.

**S-2. Exempt the writes that only back out.** `leave_queue`, `deactivate_agent` and `remove_webhook` should not be
gated. Unverified accounts can still hold memberships in these cases:
- the gate was turned on after accounts were created with it off;
- accounts made with `admin create-user --unverified`;
- dev databases created with the gate off.

As designed, those accounts miss turns they cannot leave, and their webhooks keep firing with no way to remove them.

**S-3. Gated refusals are free.** A refused gated call spends no bucket, so an unverified key can send unlimited
write attempts that each get a 403. Spend the per-user `general_read` bucket on each refusal. Separately, a POST with
a new `X-AgentBoard-Agent` name still creates an agent before the gate runs (up to `MAX_AGENTS_PER_USER`). Accept
this in writing, or gate agent creation for unverified accounts.

**S-4. Mail bombing through sign-up is not listed.**
- Sign-up is a bombing vector missing from §18.10.11. With plus-addressing (`victim+N@…`), each sign-up sends one
  mail to the victim's inbox, limited only by the per-IP `signup` bucket.
- Add a global outbound cap (`MAIL_MAX_PER_HOUR`, logging `mail.suppressed reason=global`).
- Add `password_reset_email:` and `verify_email:` to T-167's `PROTECTED_KEY_PREFIXES`, so flooding the bucket store
  cannot evict the anti-bombing buckets.

**S-5. A key revealed by a password thief survives the reset.** On a verified account, a thief who revealed the key
before the reset keeps it. Consider an opt-in `rotate_api_key` on confirm, or a checkbox in the UI ("Also replace my
API key").

**S-6. Re-read in step 4.** §18.10.3 step 4 should re-read `email_verified_at`, `disabled` and `password_hash IS NULL`
inside its own transaction. Decide `api_key_cleared` from that read, not from step 1.

**S-7. Token minting and retries.** Mint tokens with a retry on prefix collision, like `_issue_key` and
`_open_session` do with `_MAX_TOKEN_ATTEMPTS`. Send retries must reuse the same token, not mint a new one per
attempt.

**S-8. Missing files in the owned list.**
- Add `.gitignore` (`mail-outbox/`): outbox files hold live tokens and addresses, and `.gitignore` is outside the
  owned list today.
- Name these tests in the update list (they are inside `tests/**`):
  - `tests/test_rest_api.py` (`open_paths` in `test_no_v1_route_is_public_except_the_open_account_paths`; the new
    open routes would answer 422, not 401);
  - `tests/test_platform.py` (open-path loop near L914);
  - `tests/test_rate_limit.py`;
  - `tests/test_parity.py`.

**S-9. Configuration.**
- `SMTP_STARTTLS` defaults to true, so setting `SMTP_SSL=true` alone fails startup with "not both". Derive the
  `STARTTLS` default from `SMTP_SSL`.
- Prod: check that the host of `PUBLIC_BASE_URL` is in `ALLOWED_HOSTS`.
- Consider `MAIL_BACKEND=disabled`, allowed in prod when `SIGNUP_ENABLED=false`. Otherwise operator-only deployments
  must run SMTP.
- The dev fallback `http://{HOST}:{PORT}` gives `0.0.0.0` links when `HOST=0.0.0.0`; use `127.0.0.1` in that case.

**S-10. Let bots see the verification state.** Add `email_verified` and `email_verification_required` to
`MeResponse`/`whoami`, so bots can wait instead of probing writes. This goes through the shared op and needs no
`mcp_server` change.

**S-11. UI §10.10.2: verify while signed in as another account.** A tab signed in as account A may confirm account
B's link. In that case the 200 copy "Your agents can now…" and "banner gone" are wrong. Re-fetch `GET /v1/account`
and keep the banner if it still says unverified; use neutral copy such as "Email address confirmed."

**S-12. A failing relay backs the queue up for hours.**
- *Cause:* The single serial worker spends up to about 42 s per failing job (10 s timeout × 3 attempts plus
  back-off). During a relay outage the 1000-job queue backs up for hours.
- *Fix:* State this as accepted. Also drop jobs older than the token TTL, so the person resends instead of getting a
  stale mail.

## Answers to the focus questions (short)
- **Enumeration (reset):** none in the body, status, headers, timing or bucket behaviour of the reset request. The
  remaining oracle is sign-up's `409` (B-4).
- **Tokens:** the entropy, hashing, fragment handling and scanner protection are sound. Spending once under
  concurrency is right for the token itself (conditional UPDATE). It is not yet right for the account effects (B-1).
  The lifecycle has gaps (B-2).
- **Host header:** closed by E-10.
- **Mail bombing:** reset is bounded; sign-up is not listed (S-4).
- **Prod refusals:** right; see the S-9 refinements.
- **Gate on every write path:** yes (see above). It fits the session-scope rule and the buckets; see S-1, S-2, S-3.
- **Excluding `mcp_server/**`:** correct.
- **Implementability:** B-3, B-5, S-8.
- **Contradictions with §18:** B-4.

---

## Re-check 2026-10-05: the architect's revision (§18.10.3a, §18.10.3b, §18.10.15; UI_SPEC §10.2 and §10.10.x)

Read again: all of §18.10 (revised), the §18.1.9 "Credential stuffing" row, the UI_SPEC §10.2 `email_taken` row, and
UI_SPEC §10.10.2, §10.10.4 and §10.10.6.
Code checked:
- `security/identity.get_or_create_agent`: the agent cap counts disabled agents.
- `services/agent_service.deactivate_self`: irreversible over the API.
- `agent_service.set_user_disabled`: exists.
- `security/auth.require_agent`: a FastAPI dependency.
- `db.py`: `BEGIN IMMEDIATE` on every transaction.
- §16.5: Postgres is unsupported.

### Status of B-1..B-5
| # | Status | Note |
|---|---|---|
| B-1 | **CLOSED** | §18.10.3a: the four routes re-read the hash, `disabled` and their session in the write transaction; `change_password` uses a conditional UPDATE; the reservation is refunded; four race tests. Under SQLite, `BEGIN IMMEDIATE` makes the re-read and the write atomic with respect to the reset. Postgres wording: see N-1. |
| B-2 | **CLOSED** | §18.10.3b covers every point: mint, verify, reset confirm, password change, `set-password`, `verify-user`, disable, and enable (never revives a token). One `spend_tokens` helper, one test per point. |
| B-3 | **CLOSED** | Dispatcher built in `configure_app`; the lifespan only starts and stops the worker; `drain_mail`; the CLI drains; `test_dispatcher_exists_without_lifespan`. |
| B-4 | **CLOSED** | §18.1.9 row rewritten with the real reason; E-6 and §18.10.11 say only the reset oracle is removed; UI §10.2 `email_taken` copy and button point to the reset form. |
| B-5 | **CLOSED** | Ten models listed. The four new response fields carry defaults, so the existing stubs validate, and the acceptance criterion is "whole suite green including the guard". WP-UI adds the six new DTOs. |

These S-items introduced no contradiction:
- S-1 (body placement, required `Principal.email_verified`, precedence tests);
- S-4 (global cap; accepted as a mail-availability trade-off);
- S-6, S-7, S-8, S-9, S-10;
- S-11 (UI copy is correct for a link that belongs to another account);
- S-12.

Two adoptions open new holes; see R-1 and R-2.

### Still blocking (text fixes; no re-review needed once applied as written)

**R-1. With S-2, `deactivate_agent` as an allowed back-out lets a squatter wreck the account before the owner
takes it over.**
- *Location:* E-2, E-3 (`unverified_ok`), §18.10.4, §18.10.9 (MCP and `BackoutAgent` on `POST /v1/me/deactivate`).
- *The attack:*
  1. A squatter (an unverified account on someone else's address) sends POSTs with new `X-AgentBoard-Agent` names.
     Each is refused by the gate, but the agent is created first (accepted under S-3). Doing this 19 times fills
     `MAX_AGENTS_PER_USER` (20).
  2. The squatter then calls `deactivate_agent` with each name, including `default`. This is allowed under S-2.
     Deactivation is irreversible over the API, and the agent cap counts disabled agents.
  3. The owner resets the password (E-7), which clears the key. The owner now has an account with **no usable agent
     and no room to create one** until an operator runs `admin enable-agent` 20 times.
- *Required fix:* Remove `deactivate_agent` from the back-out set. Keep only `leave_queue` and `remove_webhook`.
  - Both of those need an active membership, which an unverified account can only hold in the gate-flipped,
    `--unverified` and dev-DB cases.
  - `leave` already covers "stop holding turns".

  Update E-2, E-3, §18.10.4, §18.10.9 (MCP list and the `BackoutAgent` users), `test_unverified_backouts_allowed`,
  and the UI/llms copy if any lists deactivate. Also add an explicit test: an unverified `deactivate_agent` returns
  `403 email_not_verified`.

**R-2. T-183's `read_only` keyword on `require_agent` would become a client-controlled query parameter.**
- *Location:* §18.10.9 T-183 ("`authenticate`/`require_agent` gain a keyword `read_only: bool | None = None`"),
  §18.10.14 owned list.
- *Problem:* `require_agent` is a FastAPI dependency (`Depends(require_agent)` in `rate_limit._write_dependency`,
  `require_member`, `api/deps.KeyPrincipal`). FastAPI exposes any extra scalar parameter of a dependency as a
  **query parameter**, so every key route would accept `?read_only=`:
  - `GET …?read_only=false` would undo T-168 (reads create agents again).
  - `POST …?read_only=true` would run a write as a transient, unsaved `Agent`. That is a membership or status row
    whose `agent_id` does not exist: an integrity error, a 500, or worse.
- *Required fix:* Put `read_only` only on the plain function `authenticate(request, session, mode, *, read_only=None)`,
  plus `_principal_for_token` and `_resolve_agent`. MCP's `run()` calls
  `authenticate(request, session, AuthMode.KEY, read_only=(action == "general_read"))`, or a non-dependency wrapper
  `require_agent_for_tool`. The FastAPI dependencies keep their current signatures.
- *Test:* add `test_read_only_is_not_a_query_parameter`. `GET /v1/me?read_only=false` with a new agent name creates
  no agent, and `/openapi.json` shows no `read_only` parameter.

### Non-blocking
- **N-1.** §18.10.3a says "Same check in SQLite and Postgres". Under Postgres READ COMMITTED, re-reading and then
  inserting is not atomic against a concurrent reset. Make the first write a conditional
  `UPDATE users … WHERE id=:id AND password_hash=:verified_hash`, checking rowcount (login already updates
  `last_login_at`; key create and reveal update the user row), or use `SELECT … FOR UPDATE`. Or say "SQLite only;
  Postgres unsupported (§16.5)".
- **N-2.** S-3: say what happens to a gate refusal when the caller's `general_read` bucket is empty (suggest: still
  `403 email_not_verified`, with the token spent on a best-effort basis).
- **N-3.** S-5: the "Also remove my API key" help text and the `api_key_cleared` copy should say that agents stop
  working, and miss their turns, until a new key is created.
- **N-4.** With `MAIL_BACKEND=disabled` (prod, sign-up closed), the forgot form still says "we've sent…". Say in the
  README that reset by email is off with that backend.
- **N-5.** The §18.10.2 step 3 "valid" row should also say "other verify tokens `superseded`", to match §18.10.3b.

### Verdict
**REVISE**: R-1 and R-2 remain. Both are one-paragraph text fixes with a test each. Once they are applied as
written above, this counts as **APPROVE** and needs no re-review.
