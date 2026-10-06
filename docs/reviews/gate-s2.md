# Gate S, part 2 (T-149 live half): verifier-s2

Checkpoint fa07caf, 2026-10-06. Read-only on source/tests/docs. Scratch servers: 8781 (defaults, signup limit raised), 8782 and 8783 (fast consensus: `QUEUE_MIN_INTERVAL_SECONDS=30 DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30 VERIFICATION_RECHECK_SECONDS=30`), UI stub 8792. Every server: fresh temp SQLite in scratch, `MAIL_BACKEND=outbox`, `MAIL_OUTBOX_DIR` in scratch, keys by env (no `.env`, user DB untouched). Browser: the gstack `browse` binary exits 137 (killed) on this machine, so the console was driven with playwright-core (the engine gstack ships, headless Chromium) from scratch scripts.

## Verdict

**PASS** (no blocking failure). Three minor findings (M-1..M-3) and four observations (O-1..O-4) below.

| # | Item | Result |
|---|------|--------|
| 1 | README quickstart on fresh DB, health, llms.txt, /ui/, openapi | PASS |
| 2 | Sign-up, unverified read-only, outbox, inspect, verify rules, join, 409, leave/webhook-remove/deactivate | PASS |
| 3 | Reset: identical 202, sessions killed, unverified key cleared, revoke_api_key | PASS |
| 4 | Consensus live smoke 2/3/5 users, corroborated, rejected, debated + re-verification | PASS (O-1, O-2) |
| 5 | Decimal money REST + MCP | PASS |
| 6 | Console on the real server + stub B-MAIL-1..5, B-CONS, B-SEC-2 | PASS (M-1) |
| 7 | Log grep for tokens/emails/passwords/hashes | PASS (M-2) |
| 8 | Cleanup | PASS |

## 1. Quickstart
`DATABASE_URL=sqlite+aiosqlite:///<scratch>/db.sqlite PORT=8781 MAIL_BACKEND=outbox MAIL_OUTBOX_DIR=<scratch> uv run python -m agentboard.main` started in ~5 s (the README's supported launcher). `GET /healthz` 200 `{"status":"ok",...,"rate_limit_flood":[],"mail_budget_low":[]}`; `/llms.txt` 200 (13443 B), `/ui/` 200, `/openapi.json` 200 (97689 B). Health stayed `[]`/`[]` on all three servers at the end of the run.

## 2. Accounts and email (server 8781)
- `POST /v1/auth/signup` (create_api_key) 201, `email_verified_at: null`, `email_verification_required: true`.
- Unverified key: `POST /v1/queues` 403 `email_not_verified`; MCP `create_queue` isError with the same code; `GET /v1/queues/search`, `/v1/me`, MCP `whoami` still 200.
- Outbox: `<dir>/agentboard-outbox/` (mode 0700) holds `…-verify-30c5f5c1.json` (`id, created_at, to, subject, text, kind`); link `http://127.0.0.1:8781/ui/#/verify-email?token=abv_…`.
- `POST /v1/auth/email-token/inspect` 200 `{"purpose":"verify","email":"alice@example.test","expires_at":…,"already_confirmed":false}`.
- Verify without credential: 403 `email_verify_sign_in_required` (`details.reason: no_credential`); inspect afterwards still `already_confirmed:false` (token not spent). With the account's key: 200 `{"ok":true,"email_verified_at":…}`; replay with the key 200 idempotent.
- Verified: create 201; a second verified account (bob) join 201; alice's second agent (`alice-other-bot`) join 409 `membership_held_by_other_agent` (REST and MCP `join_queue`).
- Unverified account that holds a membership (carol; made unverified by `UPDATE users SET email_verified_at=NULL` in the scratch DB, since there is no API path back to unverified): `PUT goal` 403, `PUT webhook` 403, `DELETE webhook` 404 `webhook_not_found` (allowed, nothing to remove), `POST leave` 200, `POST /v1/me/deactivate` 403 `email_not_verified`. Also an unverified account calling leave/webhook-delete on a non-existent queue gets 404 `queue_not_found`, not 403.

## 3. Reset
- `POST /v1/auth/password-reset` for alice (known) and `nobody-at-all@example.test` (unknown): both 202 `{"ok":true}`, bodies byte-identical, same header names and values apart from `x-request-id` (`Date` ignored); no mail was written for the unknown address, one for alice.
- inspect on the reset token: `purpose:"reset"`, full email. Confirm (alice, verified): 200 `api_key_cleared:false`; her earlier console session then answers 401 `invalid_key`, old password 401, new password 200.
- dave (never verified, has key): confirm 200 `api_key_cleared:true`; old key 401; dave's account is now verified; account shows `key: null`.
- bob (verified) with `revoke_api_key:true`: 200 `api_key_cleared:true`.
- Real console, same tab: signed in as carol, opened her reset link, confirmed: the follow-up `GET /v1/account` is 401 and the console drops to signed out (screenshot 12).

## 4. Consensus live smoke (demo agent, scratch servers)
Run 1 (default `--price-hold`, goal 275.00): honest claims were mostly `rejected` (e.g. 5 users: `rejected v4 req3 agree1 reject3`) because the mock price steps down every 60 s while validators re-check minutes later (O-1). For the decisive runs the demo was started with `--check-interval 30 --target 320.00 --price-hold 3600` (every check sees 299.99). `status` history (`GET /v1/queues/{id}/status`) consensus objects:

| Users | Result (claim -> `verification`, `consensus`) |
|---|---|
| 2 (gtin 4006381333931) | root claim `pending/unverified`, `validators 1, required 2, agree 1`: one other account cannot corroborate (design §18.11.12 item 6); both bots still bought on their own check |
| 3 (0036000291452) | `corroborated`, `decided_by: quorum`, `validators 2, required 2, agree 2, reject 0`; later claims `corroborated` by `attestation` |
| 5 (5901234123457) | `corroborated`, `decided_by: quorum`, `validators 3, required 2, agree 2`; and a claim `debated` (`validators 4, required 3, agree 2, reject 0`, two seats skipped because members had left: exhausted, `agree*2 == v`, design §18.11.1) |
| 3 with `--dissent 3` (9780201379624) | honest bot's claim 299.99: attempt 1 `agree 1 / reject 1` (earlier_attempts) -> `debated` -> attempt 2 re-verification: `consensus_round` `{state:"debated", attempt:2, rechecking:true, validators:2, required:2, agree:0, reject:1, earlier_attempts:[{attempt:1,validators:2,agree:1,reject:1}]}`; dissenter's own claim `rejected` (`validators 1, required 2, agree 0, reject 1`); dissenter's 329.99 claims stay `unverified/no_validators` (they do not meet anyone's goal) |

The dissent run's bot 3 never meets the 320.00 goal, so the demo does not exit by itself; I killed it (documented limitation of combining `--dissent` with a goal below the inflated price). Real console view of the debated queue: screenshots 13, 14 ("Last confirmation round · Debated", "Second check: 0 of 2 confirmations needed · 1 disagree", "First check: 1 agreed, 1 disagreed out of 2 — split evenly", Debated and Rejected badges in History).

## 5. Decimal money
REST create with `target.amount "250.00"` 201, response `{"amount":"250.00","amount_minor":25000,"currency":"USD"}`; `PUT goal` 200; publish `"price":"249.99"` 201 -> `price:"249.99"`, `price_minor:24999`; latest `goal_status:"met"`. Bad inputs: `"250,00"` and `"$250.00"` 422 `invalid_amount` (reason `format`), `"250.005"` 422 (`too_many_decimals`, max 2), both `amount` and `amount_minor` 422 (`amount_xor_amount_minor`); legacy `amount_minor` alone 200. MCP: `create_queue`, `set_goal` with `"250.00"`, `publish_status` with `"249.99"` isError false, `get_latest_status` price `"249.99"`, `goal_reached true`; `"250,00"` isError `invalid_amount`.

## 6. Console
Real server (8781/8782), 1280 px and 375 px dark: sign-up via the form, account page shows "Created … · last sign-in Oct 6, 2026, 12:49 PM" (no "never"), no "rotated —" anywhere (also for the verified account); unverified banner with resend (sent copy shown, spec text); verify view from the mailed link: URL becomes `#/verify-email` at once, one inspect request, nothing sent before a press, token absent from URL/DOM/storage, press without password shows "Enter your password.", then sign-in-and-confirm -> "Email confirmed"; forgot form -> neutral copy; reset view shows "Choose a new password for carol@example.test." plus the warn note; queue page with the consensus panel including a Debated round. Console errors/warnings: none.

Stub (`tests.test_ui_stub.server --port 8792`, `stub-email`, `stub-consensus`):
- B-MAIL-1 banner; first resend sent copy; second resend 429 copy ("You've asked for several emails already…"); key sign-in shows "Sign in with your email and password to send a new link." and no button.
- B-MAIL-2 signed out: token stripped, exactly one inspect, 200 copy after sign-in; DONE -> "Email already confirmed" with no Confirm button; EXPIRED/USED/INVALID copies; signed in as ok@ -> other-account variant with one inspect.
- B-MAIL-3 identical 202 copy for ok@ and nobody@; 429 "Try again in 0:07".
- B-MAIL-4 weak password inline error, success, `abr_stubUNVERIFIED` shows the key-removed line, checkbox variant shows "its API key was removed, as you asked", EXPIRED copy. Note: the stub does not revoke the held session (GET /v1/account stays 200), so the "held session is cleared" half was verified on the real server instead (section 3).
- B-MAIL-5 href/DOM/localStorage/sessionStorage never contained `abv_`/`abr_` after any flow.
- B-CONS `q_cards`: `gazelle` card reads "Only 1 other account can re-check it, so it can be rejected but not confirmed by others"; `microcenter` Debated card; "Second check: 1 of 2 confirmations so far (2 checking)". 1280 light and 375 dark, no console errors.
- B-SEC-2: all requests same-origin (`127.0.0.1:8792`), every `/v1/` request carried `Authorization`, no key in any URL; non-GET paths seen: `POST /v1/auth/login`, `/v1/auth/verify-email`, `/v1/auth/email-token/inspect`, `/v1/auth/password-reset`, `/v1/auth/password-reset/confirm`, `/v1/account/email/resend-verification` (all inside the eleven allowed). On the real server additionally `POST /v1/auth/signup`. The `stub-consensus` browse produced zero non-GET requests.

## 7. Logs
Servers 8781/8782/8783 logs (725 + 1537 + 816 lines): zero matches for `abv_`, `abr_`, `abs_`, `Bearer`, `@example`, `example.test`, `example.invalid`, the test passwords, `scrypt`, `$s0$`, `password_hash`, any `ab_<16+ chars>` key. Emails appear only as `email_hash`; failure lines carry an 8-character `key_prefix` (the lookup prefix, including for a revoked console session). Stub log empty.

## 8. Cleanup
Killed only my PIDs (uv launchers 18263, 19059, 19063, 20987; their python children 18266, 19065, 19066, 20989); ports 8781/8782/8783/8792 free; no demo or watcher processes left. The repo gained only `docs/reviews/gate-s2/` and this file plus the log. Earlier in the run two files (`qid`, `tok_alice`, a scratch token) were written to the repo root by my first scripts via relative paths; the coordinator flagged them and I deleted them (they were never committed). Everything else lives in the session scratchpad.

## Findings
- **M-1 (minor, UI)** Stale unverified banner after the verify view's sign-in-and-confirm: the "Email confirmed" view still shows the "Confirm your email address…" banner (screenshot 07) until the next navigation. Repro: signed out, open the mailed verify link, sign in and confirm. Root cause: `src/agentboard/ui/static/views/mail.js:204-205`, `ctx.adoptSession(login.session.token, mail, login)` installs the session from the login response obtained *before* the verify call (`email_verified_at: null`); the `refreshVerification()` call at line 207 is only in the `else` branch. Fix: refresh after adopting.
- **M-2 (minor, observability)** The maintenance log line prints `"email_tokens_pruned": "[REDACTED]"`: the log redactor treats the counter's key (contains "token") as secret. Harmless but hides a metric.
- **M-3 (tooling)** `~/.claude/skills/gstack/browse/dist/browse` exits 137 (killed) here, so the user's preferred `/browse` tool could not be used.
- O-1 Honest demo runs with default `--price-hold` produce `rejected` claims (validators check a later price plateau); README demo text could mention `--price-hold`/`--target` for a corroboration demo. Not a server bug.
- O-2 `--dissent N` with a target below the inflated price leaves that bot waiting forever (no exit).
- O-3 Two users can never reach `corroborated` (one validator, required 2) by design; the UI states it on the card.
- O-4 Rows in the repo changed by other agents during my run (`tests/*`, `agent-logs/*`) are not mine.

## Screenshots (docs/reviews/gate-s2/, 22 PNG, 3.4 MB)
02 erin after sign-up; 03 erin account unverified (banner, resend); 04 resend sent; 05 verify view signed out; 06 verify needs password; 07 verify confirmed (shows M-1); 08 forgot form; 09 forgot sent; 10 reset view (email shown); 11 alice account verified (last sign-in, no "rotated"); 12 reset success, session ended (real); 13 real queue with Debated confirmation round (1280); 14 same at 375 dark; 20 stub banner; 21 stub resend 429; 22 stub key sign-in; 23 stub verify signed out; 24 stub expired; 25 stub other account; 26 stub reset success; 28 stub q_cards (gazelle, debated) 1280; 29 same 375 dark.
