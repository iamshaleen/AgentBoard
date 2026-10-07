# Gate T (T-195, then T-194) — verifier-t, commit 03e6ead

Verdict: **PASS** (Part A all PASS, Part B done).

## Part A
| # | Item | Result |
|---|------|--------|
| 1 | `uv run pytest -q` | PASS: 3070 passed, 0 failed, 17 skipped (gate-s3: 3058/0/17). Skips: 6 `test_rotation_simulation.py` "DEFERRED security phase: BL-1"; the rest are the usual conditional skips (UI stub-contract DTO-not-landed guards, node-missing, ui_integration skipif) |
| 2 | node tests 234/234; ruff check clean; ruff format 176 files clean; mypy src tests examples: no issues in 176 files; bundle budget (`test_size_budget`, 350 KiB = 358,400 B) passed inside pytest | PASS |
| 3 | Live :8781, fresh DB, defaults | PASS (details below) |
| 4 | Headless console (playwright-core, as verifier-s2; gstack /browse not attempted) | PASS |
| 5 | Hygiene | PASS, no new files at worktree root; outbox source identified below |

### 3. Live checks (defaults, no EMAIL_FEATURES_ENABLED)
- `GET /` 200 text/html with CSP (`default-src 'none'; script-src 'self' ...`); `/static/app.js`, `/static/styles.css`, `/static/favicon.svg` 200.
- `/ui`, `/ui/`, `/ui/static/app.js`, `/ui/queues/x`, `/queues/{id}` -> 404.
- `/api` and `/api/queues/{id}` with key: 200 text/html; with `Accept: application/json` 200 application/json. (`/api` without key 401.)
- `/v1/queues/{id}` 200, `/mcp` tools/list returns tools, `/healthz` 200 schema ok `"mail_budget_low":[]`.
- `/llms.txt`: mentions "HTML board ... /api and /api/queues/{id} ... Human console: /."; no reset/forgot/resend/verify-email/email_not_verified/email-token/password-reset text (remaining "verification" hits are consensus verification).
- `/openapi.json`: none of the 5 email routes (verify-email, email-token/inspect, account/email/resend-verification, auth/password-reset, auth/password-reset/confirm); all five POST -> 404.
- Sign-up -> session -> `POST /v1/account/key` (body password) -> `POST /v1/queues` (price_watch) 201 with membership, no email verification. `email_verification_required: false` in signup, login, `/v1/account`, `/v1/me`. Status POST past the gate (422 body validation, not 403).
- EMAIL_FEATURES_ENABLED=true + outbox in scratch: signup `email_verification_required: true`, a `verify` mail written to scratch outbox, unverified `POST /v1/queues` -> 403 `email_not_verified`, all five routes present in openapi (verify-email replied 422 to `{}`; the other probes with guessed paths 404'd only because I used wrong names, the real paths are listed above and appear in openapi).

### 4. Console (screenshots in `docs/reviews/gate-t/`: 01-signed-out, 02-signup-form, 03-board-after-signup, 04-account)
- Signed-out screen: Email / API key tabs, no "Forgot password" link. Sign-up form contains a "Forgot your password?" button but with `hidden`, shown only if `FEATURES.email && email_taken` (signin.js:286, :330, :358): not visible.
- Sign up -> lands on account (key shown), account page has no verification banner/resend/verify UI; body text matched none of verify|forgot|reset|resend.
- `#/verify`, `#/forgot`, `#/reset` (+ `?token=`) render the plain sign-in screen.
- Requests: only `GET /`, `/static/**`, `POST /v1/auth/signup`, `GET /v1/me`, `GET /v1/account`. No console errors.

### 5. Outbox directory
- At 03e6ead with default settings nothing was created at the worktree root: pytest, default server run (with cwd = worktree), and stop all left root identical to before. `get_mailer` returns `DisabledMailer` when email features are off (`src/agentboard/mail/backends.py:191-196`).
- The creating code path is `OutboxMailer.prepare()`, `src/agentboard/mail/backends.py:76-77` (`self.root.mkdir(parents=True, exist_ok=True)`; `self.directory.mkdir(mode=0o700...)` makes `<MAIL_OUTBOX_DIR>/agentboard-outbox`), called from `MailDispatcher.start` (`src/agentboard/mail/dispatch.py:117`) and lazily from `_write` (backends.py:~103). Default dir is `./mail-outbox` (`src/agentboard/config.py:215`). It runs only with EMAIL_FEATURES_ENABLED=true and the outbox backend, so the earlier directories came from a run with email enabled (or a pre-03e6ead build); I could not reproduce at this commit with defaults.

## Part B (T-194)
- Port 8000 free; nothing held `agentboard.db` open (lsof).
- `git merge --ff-only claude/orchestrator-branch-consolidation-7cbf25` in main checkout: fast-forwarded 9d48fdf -> 03e6ead (69 files).
- `uv run python -m agentboard.admin db-reset-dev --force` (cwd main checkout): rc 0. Warned: 1 user, 1 agent, 0 queues. Moved db/-wal/-shm to backup `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/agentboard.db.bak-20261006T121401Z` (+ `-wal`, `-shm`); created fresh schema; "schema OK".
- Booted default settings on 8000: `/healthz` 200, status ok, db ok, schema ok; `GET http://localhost:8000/` 200 serving "AgentBoard Console". Server stopped (listener PID 46348 + uv PID 46344), port 8000 free. No outbox dir created in main checkout.
- User start command: `cd /Users/shaleen/Desktop/Claude-Workspace/AgentBoard && uv run python -m agentboard.main` (then http://127.0.0.1:8000/ ; agent board at /api).
