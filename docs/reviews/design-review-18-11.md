# Design review: DESIGN_ADDENDUM §18.11 (T-150 resolutions) + UI_SPEC §10.12

Reviewer: plan-reviewer-4 (claude-opus-5-5), 2026-10-06. Scope: `git diff HEAD -- docs/` (§18.11, in-place edits
§18.3.2–§18.3.11, §18.8 Q3, §18.10.2/§18.10.5), UI_SPEC §10.12, against `security-logic-t150.md`,
`security-owasp-t150.md`, `code-review-t150.md`. Spot checks against source: `policy.corroborates`,
`policy.validator_offset`, `StatusIn.platform` normalisation, eligibility callers, `email_service` SL-4 fix.

**Verdict: REVISE.** Five blocking items. All are text changes. B-1 and B-2 affect fixer-consensus-3's work in
progress; B-5 affects coder-ui-3. Once applied as written, no re-review is needed.

## What checks out
- **SL-1 quorum math** (defaults PCT 50, MIN_AGREE 2), for v = 1..10, given as required / reject threshold / debated
  split: 1: 2 (unreachable) / 1 / never · 2: 2 / 2 / 1 · 3: 2 / 2 / never · 4: 3 / 3 / 2 · 5: 3 / 3 / never ·
  6: 4 / 4 / 3 · 7: 4 / 4 / never · 8: 5 / 5 / 4 · 9: 5 / 5 / never · 10: 6 / 6 / 5. The §18.3.3 table, including
  the 67 % column, and every worked example (2, 3 and 5 users, the SL-1 shape, 10 users, inheritance) are correct.
  The SL-1 attack ({H, S}, v = 2) can no longer corroborate the lie, whether H votes or stays silent.
- **Termination:** the number of attempts is capped by `CONSENSUS_MAX_REVERIFICATIONS` (the `attempt ≤ MAX` check
  is right for 0, 1 and 2). Every attempt is anchored at `T.observed_at` within `min(F, W)`, so INV-11 holds and
  the new INV-9 bound `(1+MAX)·K` is right. A closed claim takes no votes. A disputed or stale claim closes and is
  never re-verified. Debate cannot loop forever.
- **Inheritance and roots:** a debated claim is never `prev` or root. A corroboration in attempt 2 flips only that
  attempt's attestations. Goals treat debated as `unverified`.
- **Schema:** PK `(status_update_id, attempt, membership_id)` and the two per-attempt UNIQUEs are consistent with
  INV-10 per `(claim, attempt, user)`. The counter columns are defined per attempt, and earlier attempts are derived.
- **Parity:** REST, MCP and webhook all get `debated`; the `consensus` and `consensus_round` additions have
  defaults that keep the stub and legacy payloads valid.
- **SL-3:** the root is always a quorum root (an inheritance copies `prev`'s root), so `corroborates(new, root)`
  limits drift to the tolerance. The arithmetic (96.04 vs 100) is correct.
- **SL-8:** every eligibility caller in source is covered: `status_service` snapshots, `rotation/state_machine`
  assignment and prediction, `flag_service`, `membership_service.is_eligible` and `count_other_eligible` (FC3 is
  already passing `verified_only` there).
- **SO-2 / SL-9:** the 403 is returned only after a valid token is classified, so it does not reveal whether an
  account exists. Login is allowed for unverified accounts, so a link opened on another device costs one sign-in.
  The demo and bots verify with their key. Taking an account over works: reset by email clears the squatter's key
  and sessions (E-7), and the SL-4 race is fixed in T-184 (`email_service.py:401`, a guarded UPDATE).
- **SO-3:** the inspect route is no oracle. Tokens are 256-bit, it is limited by the per-IP and /48 buckets, it
  writes nothing, and the token travels in the body (not the URL).
- **SL-6** (/48 tier at 8×), **CR-7** (warn, no token, no job), **CR-10** (values computed at send time,
  consistent with `recipient`): sound.

## Blocking
**B-1 (SL-2 pinning is bypassed for free).** Location: §18.11.2 and §18.3.2 step 3. Pinning matches only rejected
claims on the same `(queue, platform)` that `corroborates(P, R)`. But `corroborates` also compares `promo_code`, and
`platform` is a free string (only `strip().lower()`). So an attacker can retry the same lying price with a junk
promo code, or under a new platform name. Neither changes whether H's `price_at_or_below` goal is met, and either
one gets a fresh random arc on every turn, which is the state SL-2 reported. Varying the price by 1 minor unit stays
inside the tolerance (`max(1 unit, 2 %)`) and is already pinned. Varying it by at least 2 % per retry is a residual
risk: accept and document it, since each retry costs a turn and the strict majority lowers the odds per try.
**Required change:**
- Pin to the oldest claim `R` in the **same queue (any platform)** with `R.observed_at >= P.observed_at − W` and
  `verification = rejected`, **or** `verification = debated` with `consensus_closed_at` set.
- Match with a new pure `policy.same_value(P, R)`: same currency, same `in_stock`, price within the tolerance,
  `promo_code` ignored.
- Tests: `test_arc_pin_ignores_promo_code`, `test_arc_pin_spans_platform_names`, `test_arc_pin_covers_final_debated`.
- Update the "Retrying a rejected lie" row in §18.3.10 (state the residual price-step bypass).

**B-2 (Postgres races on attempt changes).** Location: §18.11.1 "Writes" and "Votes", §18.3.2 step 1. When a
re-verification resets the counters and starts attempt 2, a concurrent vote on an attempt-1 row would bump the
attempt-2 counters. Two concurrent debates of the same claim would both insert attempt-2 rows: a UNIQUE violation,
then an IntegrityError that rolls back an honest publish.
**Required change:** every write carries the attempt number that was read:
- **Vote row:** `… WHERE attempt = :a AND vote IS NULL AND skipped_at IS NULL`.
- **Counter bump:** `UPDATE status_updates SET consensus_agree = consensus_agree + 1 WHERE id = :t AND
  consensus_attempt = :a AND consensus_closed_at IS NULL`. If its rowcount is 0, revert the vote row in the same
  savepoint, or do the bump first and write the row only on rowcount 1.
- **Finalise and close:** add `AND consensus_attempt = :a`.
- **Re-verification start:** first `UPDATE status_updates SET consensus_attempt = :a + 1, … WHERE id = :t AND
  consensus_attempt = :a AND consensus_closed_at IS NULL`. On rowcount 0 do nothing; another transaction started
  it. Only on rowcount 1, skip the old rows and insert the new ones.
- Tests (S3 style): `test_concurrent_debates_start_one_attempt`, `test_late_attempt1_vote_does_not_count_in_attempt2`.

**B-3 (re-verification snapshot and sequencing are ambiguous).** Location: §18.11.1 "Re-verification" items 1–2.
**Required change:**
- (a) The candidates exclude **`T.user_id`**, the claim's proposer, not the current publisher `p`. Earlier voters,
  including `p`, may be seated again.
- (b) The offset is `validator_offset(f"{T.id}#{T.consensus_attempt + 1}")`, i.e. "#2" for the first
  re-verification.
- (c) Debates found in step 1 are collected and decided **after** `_rotate_after_publish`, in the same SAVEPOINT.
  `busy` = after rotation, the pointer is set to any claim other than `T`. This includes a verification-turn publish
  whose round for another claim continues, not only the publish's own new round.

**B-4 (in-place text still states the old rules).** Builders read these sections next to §18.11. Fix the bodies,
not only the banners:
- §18.3.2 step 1: "finalise … `WHERE verification = 'unverified'`" becomes `IN ('unverified','debated') AND
  consensus_closed_at IS NULL AND consensus_attempt = :a`.
- §18.3.4: "monotonic (`unverified → corroborated | rejected` only)".
- §18.3.5: the body of `round_continues` (`= unverified`).
- §18.3.7: the `consensus` and `consensus_round` JSON enums, and "while `active` it is `pending`, or `expired`". In
  attempt 2 an active round's state is `debated`.
- §18.3.9: the `status_validators` PK and UNIQUE row.
- §18.3.10: the "Vote replay" row ("One row per `(claim, user)`") gains "per attempt".
- §18.3.5: the miss, vacate and other-platform `skipped_at` writes name the current attempt.

**B-5 (UI §10.12.1: one dead row and missing copy).**
- (a) The card row "`state: pending`, `attempt > 1`" can never show. Attempt ≥ 2 implies `verification = debated`,
  so the state is `debated` (or the decided state). Re-key it to "`state: debated`, `rechecking: true`, `attempt >
  1`" (it then takes precedence over the generic debated-rechecking line).
- (b) The §10.6 panel state-copy table says "exactly these cases" but has no `debated` row, so an active
  attempt-2 round would render the raw value. Add these rows:
  - `debated`, active, evaluator set: "Split evenly, so it's being checked once more. Being checked now."
  - `debated`, active, evaluator `null`: "Split evenly, so it's being checked once more. Next check in a few
    minutes."
  - `debated`, inactive, `rechecking: true`: "No more checks are scheduled. Later checks by the chosen agents can
    still confirm it until {votes_until}."
  - `debated`, `rechecking: false`: "Split evenly. Not confirmed." (warn)

## Suggestions (non-blocking)
1. **Behaviour off the defaults.** With PCT > 50 (or a high MIN_AGREE), an attempt that ends with
   `agree·2 > v`, not corroborated, expires, while `agree·2 == v` is debated and re-checked. More agreement gets the
   weaker treatment. Consider `agree·2 >= v` for both the immediate rule and the end-of-attempt rule (no change at
   the defaults).
2. **Claims that never have a round** (verification-turn publishes, `busy`-closed claims): with silent seats, half
   agreeing ends `expired`, because only rotation applies `consensus_outcome_at_end`. That is safe; document it.
3. **Interpretation:** "exactly half" means half of the seats `v`, not half of the votes cast. So v = 4 with
   1 agree, 1 reject and 2 silent expires. This is consistent with the old seat-based threshold; the orchestrator
   may confirm it against the user's wording.
4. **`rechecking`** is true until `W`, but no turns are scheduled after `min(F, W)`. Define it as `active` or
   (debated, open, not disputed, `now ≤ votes_until`) and keep the copy "can still confirm" for the
   inactive part (see B-5).
5. **SO-3 masking is weak against a lookalike.** An attacker picks the same first letter and domain, e.g.
   `j•••@gmail.com`. Inspect is token-gated, and the token holder could reset the account anyway (§18.11.6's own
   argument), so show the **full** address. That costs no privacy and makes the check meaningful.
6. **Inspect and the idempotent second click.** A used verify token whose user is verified returns `400 used`, so
   the UI shows "used" where the API would have returned the idempotent 200. Either return 200 with
   `already_confirmed: true`, or have the UI show "Already confirmed or replaced". Call inspect once per view and
   reuse the result on re-renders and on "Sign out and continue": each call spends an `email_token` token
   (30/h per IP).
7. **UI:** a 401 from [Confirm email] with a stale held credential should clear the credential, keep the token
   and re-render the signed-out variant, without navigating away (the token is dropped on leave).
8. **SL-6:** the `login_net` reservation must follow the per-IP login refund rules (refund both, or neither).
9. **§18.11.4:** name `rotation.count_other_eligible` (the join wake-up and §3.4) in the caller list.
