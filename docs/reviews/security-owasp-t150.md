# T-150 security review: OWASP / web (security-reviewer-owasp-2)

Scope: `git diff 3720805..HEAD -- src` (checkpoint 9d562ff), mainly the email system (T-155, DESIGN_ADDENDUM 18.10), console mail views, consensus rendering and T-166..T-170. Read-only review; one throwaway script (outside the repo) proved SO-1. Graph is stale (predates the changes); one graphify query was run for orientation, then source was read directly.

Result: 0 Critical, 0 High, 2 Medium, 4 Low, 3 Info.

## Findings

### SO-1 Medium, A03 Injection (recipient list injection)
Files: `src/agentboard/security/passwords.py:66` (`_EMAIL_RE`), `src/agentboard/mail/backends.py:87,116` (`mail["To"] = message.to`, `smtp.send_message(mail)`).
The local-part class `[^@\s<>"]{1,64}` accepts `,`, `;`, `(`, `)`, `:` and NUL. CRLF is rejected (regex `\s`, and `EmailMessage` raises `ValueError` on newlines, so no header injection). But `send_message` derives the SMTP envelope from the parsed header. Verified: `normalise_email("root,postmaster,victim@x.com")` passes and `getaddresses` yields three recipients (`root`, `postmaster`, `victim@x.com`); `a;b@x.com` yields only `a`; `a(b)@x.com` yields `a@x.com`.
Exploit: an attacker signs up as `ceo;x@evil.com` (or `root,postmaster,staff@corp.com`) and triggers verify/reset mail. The relay gets RCPT to bare local names (delivered in the relay's own domain) or to extra recipients. The stored address differs from the delivered one. Content is fixed copy plus a link, so impact is bounded to unsolicited mail and mail-bombing of local mailboxes through the operator's SMTP reputation, but it also breaks the "mail goes to the address the account holds" invariant.
Fix: restrict the local part to a strict atext + dot pattern (reject `,;:()[]\` and control chars) in `normalise_email`; and in `SmtpMailer._send_blocking` pass `to_addrs=[message.to]` and `from_addr` explicitly (`send_message(mail, from_addr=..., to_addrs=[message.to])`) after checking `len(getaddresses([message.to])) == 1`.

### SO-2 Medium, A07 Identification and authentication failures (pre-hijack survives verification)
File: `src/agentboard/services/email_service.py:276-322` (`verify_email`) vs `confirm_password_reset:375-389`.
Signup issues a console session (and optionally an API key) before the mailbox is proven. An attacker registers with the victim's address and their own password; the victim receives the "confirm" mail. If the victim presses Confirm (the mail warns against it, but many will), `verify_email` marks the account verified and leaves the attacker's password, sessions and API key intact, so the attacker now owns a verified account bound to the victim's address. The reset path already handles this (`reset_unverified` clears the key, sessions revoked); the verify path does not.
Fix: when `verify_email` flips `email_verified_at` from NULL, in the same transaction revoke all console sessions and clear the key (as in the reset path), or require the confirmer to set a password at verify time. At minimum revoke sessions and key created before the verification and tell the console to sign out.

### SO-3 Low, A04 Insecure design (reset-token fixation via link)
Files: `ui/static/lib/route.js` (`takeMailToken`), `ui/static/app.js` (`captureMailToken`, `held`), `ui/static/views/mail.js:174`.
Any `#/reset-password?token=abr_...` link is accepted. An attacker can request a reset on their own account and send the resulting link to a victim; the victim sets "their" new password on the attacker's account and the attacker later logs in with it. The form does not say which account is being reset and the API response does not return it. Requires social engineering; the typed password is exposed to the attacker only if the victim reuses a real password.
Fix: show the target account email (return it, masked, from a token-peek or from the confirm response) before submit; or tell users in the form to reuse no existing password.

### SO-4 Low, A04 (global mail cap can be exhausted to suppress legitimate mail)
Files: `src/agentboard/mail/dispatch.py:151-163`, `config.py` (`mail_max_per_hour=300`).
One shared bucket `mail_global:all` decides for every job; once spent, verify/reset/notice mails are silently dropped (`mail.suppressed`). A distributed attacker (per-IP signup 10/h, reset 10/h, per-email 3/h) can burn 300/h and block everyone's password resets. The responses stay 202, so legitimate users get no signal.
Fix: reserve a share for `reset` (separate bucket per kind), alert on `mail.suppressed reason=global`, and consider per-IP budgets on enqueue as well.

### SO-5 Low, A05 Security misconfiguration (outbox directory hardening)
File: `src/agentboard/mail/backends.py:53-68`.
Directory mode 0700 is applied only on creation (`mkdir(mode=...)`; an existing 0755 directory such as a pre-created `./mail-outbox` keeps its mode, and `parents=True` leaves intermediate dirs default). Files hold live verify/reset links in clear text and are never pruned, so disk use grows without bound (about 7200 files/day at the global cap). Operator-controlled path, no user input reaches the filename (`kind` is internal), so no traversal. Prod refuses `outbox`, but a staging host with `ENV` unset gets it by default.
Fix: `os.chmod(self.directory, 0o700)` and refuse a group/world-accessible existing directory; cap or rotate files; document that outbox is dev only.

### SO-6 Low, A04 (single worker head-of-line blocking)
File: `src/agentboard/mail/dispatch.py:116-126,201-231`.
One worker, SMTP timeout up to 60 s x `MAIL_MAX_ATTEMPTS` (no upper bound) plus backoff. A slow or tarpitting relay stalls the queue; reset links (1 h TTL) then go stale and are dropped (`stale`) without user feedback. Operator-side risk, not attacker-triggered.
Fix: bound `mail_max_attempts` (le=5), consider 2-4 workers, expose `pending()` in health.

### SO-7 Info, A04 (input length inconsistency)
File: `src/agentboard/api/schemas.py:136`.
`PasswordResetConfirmBody.new_password` allows 1024 characters while the policy (`MAX_PASSWORD_LENGTH` 128, other bodies cap at 128) rejects longer ones with `weak_password/too_long` after loading the token. Not exploitable: the check runs before scrypt and before the token is spent, and the body size is bounded. The intent (typed error for the UI) is documented for signup; align to 128 plus a small margin or keep and note it.

### SO-8 Info, A04 (reset leaves the API key by default)
File: `src/agentboard/services/email_service.py:381`.
A reset of a verified account revokes console sessions but keeps the API key unless `revoke_api_key` is set (design S-5). If the reset is prompted by compromise, a stolen key survives. The UI checkbox and the notice mail mention rotation; consider defaulting the checkbox on.

### SO-9 Info, A04 (rate-limit state is per process)
Buckets (`mail_global`, `password_reset_email`, `email_token`) live in process memory; with several workers each has its own budget. Pre-existing design; T-167 regions stop bulk per-IP buckets from evicting the per-email ones (checked).

## Checked and found sound

- Tokens: `abv_/abr_` + 8-char prefix + `secrets.token_urlsafe` secret (256-bit), only prefix and peppered sha256 stored, `hmac.compare_digest`, purpose check, single use via guarded UPDATE, superseded on re-mint, spent on reset/disable paths; unknown prefix, wrong scheme and hash mismatch all return the same `invalid`. Reset hashes the password after ending the read transaction and before the write (B3).
- Link building: only `effective_public_base_url` (PUBLIC_BASE_URL or HOST/PORT fallback); never request headers. `_is_origin` rejects paths, userinfo, query, fragment. Prod requires https and an ALLOWED_HOSTS match. Token sits in the URL fragment, never sent to the server or in Referer (also `Referrer-Policy: no-referrer`). No redirect parameters exist, so no open redirect.
- SMTP: `SMTP_SSL` and STARTTLS both use `ssl.create_default_context()` (certificate and hostname verified); STARTTLS failure raises (no silent downgrade); login only after TLS; prod refuses plaintext SMTP to non-loopback hosts. Header values go through `EmailMessage` (CRLF raises `ValueError`; verified). Subject and body are fixed copy; the only variable is the link.
- Logging: mail events carry kind, user_id or keyed `email_hash`, backend, error class; no address, token, link, body or SMTP password. Redaction rules added for `abv_/abr_`, `token=`, scrypt hashes and 64-hex digests; SQLAlchemy loggers pinned to WARNING. `smtp_password` is `SecretStr`.
- Enumeration: `POST /v1/auth/password-reset` does no database work, returns 202 for known and unknown emails and for a throttled email; `mail_unavailable` is identical for all inputs. The 429 on the per-IP bucket is not address-dependent.
- CSRF and sessions: all new POSTs use JSON with bearer sessions or a body token (no cookies); the three open calls send no Authorization header (`useAuth: false`). Token responses set `Cache-Control: no-store` (also the app-wide default). Reset revokes all console sessions; password change enqueues the notice mail.
- DoS: queue bounded (`mail_queue_max`, enqueue never blocks, drop is logged), global hourly cap, per-user resend bucket, per-IP and per-email reset buckets, per-IP token-attempt bucket, stale-job drop.
- UI: no `innerHTML`/`eval`/`document.write` in `ui/static`; DOM helper builds text nodes, allow-lists tags, attributes and `href` patterns; `api.js` POST allow-list contains exactly the four new paths; the token is captured at load, stripped with `replaceState`, held in a closure, dropped on leave and on use, and not persisted. Server-rendered consensus fields (`agent_name`, `platform`) go through `untrusted()` and Jinja autoescape; the rest are server-generated ids and counters.
- Dependencies: `pyproject.toml` and lock files unchanged; the mail stack is stdlib only.
- Admin CLI: `mail-test` prints only `sent` or the error class; no secrets echoed.

Graph: stale (predates these changes).

---

# Re-check 2026-10-06 (checkpoint d3727b7; T-184, T-186)

Method: read the diff 9d562ff..d3727b7 for `email_service.py`, `api/account.py`, `security/{auth,passwords,rate_limit,buckets}.py`, `mail/{backends,dispatch}.py`, `config.py` and the console (`api.js`, `app.js`, `views/mail.js`); one throwaway script (outside the repo) re-ran the SO-1 vectors against the new regex. Tests were not run.

| ID | Status | Evidence |
|---|---|---|
| SO-1 recipient-list injection | CLOSED | New atext+dots regex rejects `root,postmaster,victim@x.com`, `a;b@x.com`, `a(b)@x.com`, NUL, `a..b`, `.a` (script-verified). `SmtpMailer.build` also asserts one address and `send_message(..., to_addrs=[message.to])` with explicit `from_addr`. Domain part is still loose (`a@b..com`, `a@-x.com` accepted): cosmetic, delivery just fails. |
| SO-2 pre-hijack survives verification | CLOSED | `verify_email` now needs a credential (session or API key) of the token's own account, checked after classification and before the spend; no credential gives 403 `no_credential`, another account gives `other_account`, token not spent. A squatter's victim has no password for the account, so the victim cannot confirm and must use "Forgot password", which clears the key and sessions (reset path; also hardened SL-4: key cleared by unconditional UPDATE). The squatter cannot confirm without the mailed token. |
| SO-3 reset-token fixation | CLOSED | Views call `inspect` first and show the target email (reset form: "resetting password of <email>" plus warning); text goes through text nodes. See judgement of the full-email disclosure below. |
| SO-4 global mail cap exhaustion | PARTIAL, residual Low (see NEW-3) | Verify mail now has its own smaller bucket (75 percent) so signup spam cannot starve reset/notice mail; token is minted and cap consumed only after a message exists; suppressed verify refunds the user's quota. Reset mail still shares the remaining 25 percent. |
| SO-5 outbox hardening | CLOSED | `prepare()` mkdir 0700 + chmod 0700 + refuses non-owned/loose dir, called at `MailDispatcher.start`; `MAIL_OUTBOX_MAX_FILES` pruning (see NEW-5 for a nit). |
| SO-6 head-of-line blocking | CLOSED | `mail_max_attempts` le=5; retries are a not-before heap, the worker never sleeps on backoff. A failing send still occupies the worker for up to the SMTP timeout (max 60 s) per attempt, acceptable. |
| SO-7 password length mismatch | CLOSED | New-password fields use transport cap 512 with a typed 422 `weak_password too_long` on every route; current-password fields 128. |
| SO-8 reset keeps API key by default | OPEN (Info, accepted design S-5) | Unchanged. |
| SO-9 per-process buckets | OPEN (Info, pre-existing) | Unchanged. Pinned global counters now survive LRU eviction (checked). |

## Judgement: `POST /v1/auth/email-token/inspect` returns the full email (S-5)
Acceptable. The caller already holds a 256-bit unspent token that was only ever mailed to that address, so the address is not new information to them; unknown, wrong-scheme, disabled, expired and used tokens all return no address (`invalid`/`expired`/`used`), so there is no account-existence oracle; the only extra signal is `already_confirmed` on a used verify token, again token-gated. It is unauthenticated but sits behind `enforce_email_token_limit` (per-IP and per-/48), is no-store, writes nothing, and logs no address. The one residual exposure is a forwarded or leaked link revealing the address to its holder, which is inherent to bearer links. No finding.

## Verify credential path: no new issue
`optional_credential_user_id` reuses the standard bearer parsing, failed-auth meter and session/key resolution; a bad credential is the normal 401. The credential check runs on a rolled-back session (no write lock held), the second click on an already-used token needs none (idempotent), and the UI sends a fresh login session as `bearer` only to this call, keeping the token and the inspect result in a closure, with the password field cleared in `finally`. The UI POST allow-list holds exactly eleven paths (adds `/v1/auth/email-token/inspect`; login is already listed), as documented.

## New findings

### NEW-1 Medium, A04 Insecure design / availability (global caps are a cheap unauthenticated lockout)
Files: `src/agentboard/security/rate_limit.py` (`enforce_login_limit`, `enforce_signup_limit`, `enforce_password_reset_limit` global consume), `config.py:260-262`, `security/buckets.py` (`aggregate_net`).
The new global caps (`login_global` 10 000/h, `password_reset_global` 2 000/h, `signup_global` 2 000/h) answer 429 to everyone once spent. The per-/48 tier is the only thing between one attacker and those caps, and an IPv6 attacker can rotate /48s (a single /32 holds 65 536 of them): at 240 logins/h per /48 (30 x factor 8) about 42 /48s exhaust logins, about 25 /48s exhaust resets (80/h each), about 9 /48s exhaust sign-ups (about 240/h each). Exploit: loop requests with random source addresses from one routed /32 (or /29); all legitimate sign-in, sign-up and "forgot password" requests then get 429 for as long as the attacker keeps going. This trades the earlier key-minting memory DoS for a service-availability DoS. The coordinator's note says this trade-off was accepted; severity Medium because the cost to the attacker is trivial on IPv6.
Fix: add a coarser tier (per /32 or per ASN-sized net, e.g. 4x the /48 cap) so one allocation cannot reach the global cap; make the global cap shed only requests that would mint new keys (unknown emails / new IPs) while still admitting emails with a recent success; alert on `rate_limited bucket=*_global`; consider PoW/CAPTCHA fallback when the global cap is above 80 percent.

### NEW-2 Low, A04 (global cap refusal burns the caller's per-IP quota)
File: `rate_limit.py` (`enforce_*_limit`): `_reserve_all` spends the per-IP and per-/48 tokens, then the global `_consume_or_429` raises without refunding them. While a global cap is exhausted, legitimate callers also drain their own per-IP/net budget on refused requests, prolonging recovery after the flood ends. Fix: reserve the global token first, or refund the reservation when the global consume fails.

### NEW-3 Low, A04 (reset mail reserve still exhaustible; residual of SO-4)
File: `mail/dispatch.py` (`_cap_keys`, `_cap_consume`), `config.py:232` (`mail_recovery_reserve_percent=25`).
Reset mail and the "password changed" notice share the 25 percent reserve (75 of 300 per hour by default). An attacker owning about 25 accounts (each address may be asked for a reset 3 times an hour, and the global reset-request cap is 2 000/h, far above the mail cap) can exhaust it and silently suppress other users' reset mails (the request still returns 202). Fix: separate `reset` and `notice` sub-buckets, fund the reserve above the realistic reset volume, and alert on `mail.suppressed reason=global`.

### NEW-4 Info (/48 tier semantics)
Unrelated users in the same /48 (a site or small ISP allocation) share one bucket (8x the per-IP cap), and IPv4 clients behind carrier-grade NAT already share per-IP buckets. Operator-tunable via `RATE_LIMIT_IPV6_NET_FACTOR`; document it. `aggregate_net` correctly returns `None` for IPv4 and IPv4-mapped addresses (script-verified).

### NEW-5 Info (outbox prepare/prune act on an operator path)
File: `mail/backends.py` (`prepare`, `_prune`). `MAIL_OUTBOX_DIR` is chmod-ed to 0700 and any `*-*-*.json` file in it beyond `MAIL_OUTBOX_MAX_FILES` is deleted. Pointing it at a shared or pre-existing directory (e.g. a home or project directory) silently changes its mode and may delete matching JSON files. Operator-only input, so Info. Fix: refuse a non-empty directory with foreign files, or put messages in a dedicated subdirectory created by the app.

## Summary of re-check
Closed: SO-1, SO-2, SO-3, SO-5, SO-6, SO-7. Partial: SO-4. Open (Info, accepted or pre-existing): SO-8, SO-9. New: 1 Medium (NEW-1), 2 Low (NEW-2, NEW-3), 2 Info (NEW-4, NEW-5). Graph is stale; nothing was changed in `src` or `tests`.
