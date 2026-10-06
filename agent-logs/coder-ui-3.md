- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-ui-3 log (T-182 / WP-UI-3)

## Done
- T-169 copy (gate-q D5): "· last sign-in" only when `last_login_at` set; " · rotated {date}" appended to the key line only when `rotated_at` set; unset `revealed_at` -> "Last shown: not yet" (S.acct.created/lastSignIn/lastShownNone; `never` removed). Tests in account-views.test.mjs.
- T-155 UI (UI_SPEC 10.10): `api.js` 10 POST paths + verifyEmail/requestPasswordReset/confirmPasswordReset/resendVerification (three open ones `useAuth:false`); `lib/route.js` routes `verify-email`/`reset-password` + `takeMailToken(loc, hist)` (strips the fragment query via replaceState, called in app.js at module load and in every startRoute, token held in a closure in app.js only, dropped on leave/success); new `views/mail.js` (banner, resend control with 202/409/429 handling, Confirm-email view, Choose-a-new-password view, Account email-state line); sign-in "Forgot your password?" -> reset form (`renderForgotForm`/`forgotSubmit` in signin.js); `#mail-banner-slot` in index.html; app.js verification state (login/sign-up body for sessions; one GET /v1/account, non-blocking, after key sign-in and resume; refreshed by every Account load); `endSession()` for a reset (no logout call, no re-route, email prefilled on the gate); help line; account panel state; key-reveal "once you confirm" line.
- Stub scenario `stub-email` (`tests/test_ui_stub/mail.py`, accounts.py/server.py/scenarios.py hooks). DEVIATION: the verified user is `verified@example.test` (not `ok@example.test`), because `ok@` belongs to `stub-account`, which must keep rendering no banner/no fields.
- Tests: mail.test.mjs (new, 19), route/account-api/account-views updates; `tests/test_ui_stub_email.py` (new; includes the 5-DTO contract guard that skips until WP-EMAIL lands); static lint updated to the ten paths.

## Graphify
- Ran `graphify query "app.js router mount account signin views/shell banner" --budget 2000` for orientation: it surfaced the right files (banner.js, app.js, signin.js, shell.js) but only names; I read the source for detail. Graph is stale for everything above (new views/mail.js, stub mail.py).

## Not done / open
- BUNDLE BUDGET: bundle is 342,257 bytes (was 320,736; +21.5 KB) against `BUNDLE_BUDGET = 325 * 1024 = 332,800`. test_size_budget FAILS by 9,457 bytes. The mandated copy alone is ~3.2 KB; not reachable by golfing. Needs a deliberate budget raise (suggest 345 * 1024 = 353,280) or the orchestrator's call; not changed by me.
- Browser checks B-MAIL-1..5 not run (final gate). Smoke only on :8792 (killed): token stripped from the URL on load, nothing sent, sign-in as unverified shows the banner, Resend shows the sent copy, Account page shows "Email not confirmed yet".
- Contract guard (`test_ui_stub_contract.py::test_stub_status_matches_dto`) is red for `StatusOut.consensus` (backend consensus delta, part (a)). Once WP-EMAIL lands with required verification fields, the existing stub-account/stub-legacy account contract checks will want the two fields too (spec says those scenarios carry none): decide then.

## Update (orchestrator decision + revised UI_SPEC 10.2/10.10)
- BUNDLE_BUDGET raised to 350 * 1024 (orchestrator decision); noted in docs/UI.md. The "open" bundle item above is resolved.
- email_taken copy + `[Forgot your password?]` (sign-up form, hidden until 409) opening the reset form prefilled.
- Banner source: login/sign-up body, else the `/v1/me?limit=1` already made on sign-in/resume (`me.raw`); extra GET /v1/account for key sign-ins removed. Refreshed by every Account load / resend 409 / verify.
- Verify 200: signed-out / signed-in verified / signed-in-still-unverified (other account) variants.
- Reset: "Also remove my API key" checkbox -> `revoke_api_key`; three 200 copies; after 200 one GET /v1/account (401 -> onAuthLost, which on a mail-link route clears quietly via endSession() instead of re-routing, so the result view is not replaced).
- Stub: `revoke_api_key` -> `api_key_cleared: true`; `/v1/me` carries the two fields; contract guard now checks the 6 new models + MeResponse (skips until they exist).

## Part (a) consensus (after c8529bd)
- Real DTOs checked: the consensus panel/worker/untrusted-field wiring already matched (contract tests for rounds, worker fields and stub-consensus statuses were already green once the DTOs landed). Only gap: plain stub statuses lacked the now-required `StatusOut.consensus` -> `scenarios.consensus_for()` added to `status_obj`; `stub-legacy` strips it. `test_stub_status_matches_dto` passes.
- `test_every_static_file_served` passes in isolation and in `tests/test_ui*.py` (154 pass, 1 skip = the WP-EMAIL guard). The full-run failure was most likely the module-level file map being built before static files were edited during the run (it compares served bytes with disk); not a registration problem (views/mail.js is served).

## T-186 console part (UI_SPEC 10.12)
- 10.12.1: `debated` verification/state, `attempt`/`rechecking`/`earlier_attempts` readers (defaults), Debated badge (tip title; precedence after Rejected), card lines (debated x2, "Only N other account(s)", second check), second-check panel ("· Debated", First check lines), rewritten How confirmation works / goal follow-up (also for debated+rechecking, not when required > validators) / turns / Help titles; stub-consensus: q_sony required 3, q_debated queue (round attempt 2), cards debated/rechecking, pending 1-of-2, second-check pending.
- 10.12.2-4: `inspectEmailToken`, `verifyEmail(token, signal, bearer)` sends the tab credential (or an explicit fresh session); verify view inspects first, masked email, signed-out sign-in-and-confirm (login -> verify with that session -> `adoptSession` without re-route), signed-in Confirm, take-over path (forgot form with its own lead), 403 `email_verify_sign_in_required` rows (`[Sign out and continue]` -> signOut keeps the token), S-11 row removed; reset view shows masked email + warn note. Eleven POST paths. `.btn[hidden]` CSS fix (hidden buttons were still displayed).
- Stub: `/v1/auth/email-token/inspect`, verify credential rules.
- Skipped guards: `test_stub_inspect_matches_the_18_11_dtos` (EmailTokenInspectBody/EmailTokenInfoOut not built); debated cards / `q_debated` are excluded from the status/round DTO guards until `ConsensusOut.state` has `debated` / `ConsensusAttemptOut` exists.
- Graph stale (new/changed ui files).

## T-193 / T-192
- T-193: console at `/` (`GET/HEAD`), assets `/static/**`; `/ui*` removed (404); index.html, dom.js href allow-list, stub frame, docs/UI.md and the ui tests updated; no console link pointed at the agent HTML board.
- T-192: `lib/features.js` `FEATURES.email=false`; gates banner (`isUnverified`), forgot button/form + 409 link/plain copy, account verification line, help line, mail routes (board/sign-in instead, token still stripped), api email paths (runtime guard). Lint test now reads POST_PATHS (6) + EMAIL_POSTS (5). Tests flip the flag ON; new features-off.test.mjs covers OFF.
