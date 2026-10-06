# T-150 (business-logic abuse) — security-reviewer-logic-2

Scope: `git diff 3720805..HEAD -- src` (checkpoint 9d562ff): T-146 consensus (§18.3), T-166..T-170, T-155 email gate/reset (§18.10), T-183. Read-only review; findings verified against source, arithmetic in SL-1/SL-3 executed against `agentboard.policy`.

Counts: High 1, Medium 4, Low 3, Info 3.

## SL-1 (High) Quorum is "sybils >= honest", and one sybil defeats a lone victim
`policy.py:350` (`consensus_required`), `policy.py:359` (`consensus_outcome`), `status_service.py:528` (`_snapshot_validators`).
Executed: v=1 req 1; v=2 req 1 (reject needs 2); v=3 req 2; v=4 req 2 (reject needs 3).
Attack: attacker account A (verified) and sybil S (verified, permissive goal e.g. `in_stock`) join a queue where one honest member H has a goal that only a precise price meets. A publishes a made-up price just under H's target (H's other-queue peers have lower targets, so they are not goal-met and not seated). Validators = {H, S}, v=2, required=1. S's agree makes the claim `corroborated`; H's reject alone cannot reach the reject threshold (2), and decisions are monotonic (`_finalise` guarded by `verification='unverified'`). The claim is `met` for H, H's agent acts on a fabricated deal. Same shape at any v: ties agree, so sybils >= honest wins (not "out-number", as §18.3.10 says). The attacker steers who is seated by choosing the price (goal leak, accepted) and picks timing when H is quarantined (not seated at all, `eligible_filter`).
Impact: two mailboxes defeat the quorum for targeted lies. Cost is exactly the S-007 sign-up cost, but the threshold is 2 accounts rather than a majority.
Fix: strict majority (`required = v//2 + 1`) and a floor of 2 distinct agreeing users (a claim with v<2 is never `corroborated` by quorum, stays `unverified`); optionally treat any seated honest reject as blocking when v<=3. Correct the §18.3.10 sentence.

## SL-2 (Medium) A rejected lie costs the proposer nothing; the arc is re-rolled per claim
`status_service.py:324-350` (`_finalise` REJECTED path writes only `verification`/`consensus_decided_at`), `policy.validator_offset(update.id)`.
Attack: with a minority of sybils (say 20 % of goal-met members, K=10) each fresh claim has an independent random arc; P(>= half the seats are sybils) is a few percent per attempt. A rejected claim sets no miss, quarantine, reliability loss or cooldown, so the attacker re-publishes the same lie at every regular turn (and from every account) until a lucky arc corroborates it, then inheritance (SL-3) spreads it for up to W.
Impact: the "random arc" defence degrades to expected-retries; minority sybils eventually win.
Fix: seed the arc by `(queue, platform, canonical value)` so retries of the same value get the same seats, and/or charge a strike to the proposer per `rejected` claim (quarantine after N within W).

## SL-3 (Medium) Inheritance compares with `prev`, not the root: price ratchets 2 % per hop
`policy.py:466-488` (`can_inherit` ends with `corroborates(new, prev, ...)`), `status_service.py:477`.
Executed: 24 hops (W=7200 / interval 300) take 100.00 to 62.27; 31 hops to 54.24. Each hop needs a different user than `prev`, an undisputed root within W of the new update, and no validators at all.
Attack: two (or more) sybils alternate regular turns, each publishing `prev * 0.98`. Every update is `corroborated` with the honest root, the latest-per-platform row is the attacker's, so readers whose target is below the true price see `met`. Honest members break the chain only when they hold the turn and their truthful price disagrees (and then their own update goes to a quorum that the sybils vote on).
Fix: in `can_inherit` also require `corroborates(new, root)` (agree with the quorum-decided root, not just `prev`).

## SL-4 (Medium, Postgres only) Reset decides "clear the squatter's key" from an unlocked read
`email_service.py:370-390` (`confirm_password_reset`: `select(User)` then `if ... user.key_prefix is not None`).
B-1 guards (`_guard_unchanged`) take the user-row lock in the squatter's key-create/reveal/login, but the reset reads `User` before taking that lock. Interleaving: squatter's `create_or_rotate_key` holds the row lock after its no-op UPDATE; reset runs `select(User)` (snapshot without a key), `key_cleared=False`; squatter commits the new key; reset's flush UPDATE (password_hash, email_verified_at only) proceeds after the lock. Result: password reset, sessions revoked (that statement runs later, so it is safe), but the squatter's fresh API key survives on an account that is now `verified`, and the owner is told `api_key_cleared=false`. The squatter keeps a verified sybil account. Window is milliseconds; the key route allows 5/h per user, so it needs a loop, but it is exactly the case §18.10.3a claims to close. SQLite serialises whole transactions, so tests will not see it.
Fix: clear the key with an unconditional `UPDATE users SET key_*=NULL ... WHERE id=:u` when `was_unverified or revoke_api_key` (decide `was_unverified` from the UPDATE's own `WHERE email_verified_at IS NULL` rowcount), or `SELECT ... FOR UPDATE` the user first.

## SL-5 (Medium) The global mail cap is burned by jobs that send nothing, and by cheap sign-ups
`mail/dispatch.py:144-160` (`_process` consumes `mail_global:all` before `_build`), `api/account.py:389` (reset enqueues for every address).
Attack: `POST /v1/auth/password-reset` with random addresses: per-email bucket is fresh each time, per-IP is 10/h; each job spends one of `MAIL_MAX_PER_HOUR` (300) even though `prepare_reset` returns `None` (unknown email, no mail). 30 IPs (or one IPv6 /48, SL-6) exhaust it; sign-ups add `verify` jobs the same way. While exhausted nobody gets a verify or reset mail (`mail.suppressed reason=global`), so new users stay gated and the owner of a squatted/compromised account cannot recover. §18.10.11 accepts the global-cap flood, but the no-mail amplification (unknown emails cost budget) and the recovery-blocking impact are larger than described.
Fix: consume the global token only when a `MailMessage` was actually built (after `_build`), keep a reserved share for `reset`/`password_changed`, and rate-limit sign-ups globally.

## SL-6 (Low/Medium) Protected region is filled with attacker-chosen keys; /64 is a weak identity
`security/buckets.py:150,174,385`, `rate_limit.py:264-280`.
`login_failure:{email_hash}:{ip}` and `login_failure_email:{email_hash}` are created by every login attempt for any email string (reserve happens first), and `password_reset_email:{hash}` by every reset request. The region cap (100k) is per region, but the key space is attacker-controlled, so "buckets an attacker can create in bulk can never evict them" is false for this region. `aggregate_ip` collapses IPv6 to /64, but one free tunnel hands out a /48 (65 536 /64s), so the per-IP buckets (`login` 30/h, `signup` 10/h, `password_reset` 10/h, `email_token`) multiply accordingly. Flooding ~100k protected keys evicts a victim's exhausted `login_failure_email` (100/h ceiling) and `mail_global`, giving a fresh 100 guesses / a reset cap. Gain per flood is small for password guessing (50k requests for 100 guesses) but total for `mail_global`/`verify_email:{uid}` (squatter mail-bombing a victim address).
Fix: cap and bucket the unauthenticated creators globally (one shared bucket for "new protected keys per minute", or aggregate to /48 for these routes); never LRU-evict `mail_global` (keep it as a dedicated counter).

## SL-7 (Low) Anonymous reset-request griefing
`security/rate_limit.py:338`, `email_service.py:96` (`_mint` supersedes), `config.py` (`password_reset_token_ttl_seconds` 3600).
Anyone can spend a victim's 3/h `password_reset_email` bucket and each processed request supersedes the previous reset token. A victim mid-recovery who clicks an older mail gets `used`; asking again may be silently suppressed until the bucket refills (one token per 20 min), after the 1 h TTL of the mails already sent. Fix: do not supersede an unexpired token on repeat requests (resend the same link or keep two live), and require the mailbox/token rather than the address for the bucket key where possible.

## SL-8 (Low) Seats for members who cannot act
`status_service.py:528-560`, `rate_limit.py` gate.
If `EMAIL_VERIFICATION_REQUIRED` is switched on later, existing unverified members stay active and seated; they can neither publish nor vote, still count in `v` and `required`, and burn leases as verification assignees. Same for any seated membership whose account the gate refuses. Fix: exclude `User.email_verified_at IS NULL` members from `eligible_filter`/snapshots while the gate is on (or run a one-time vacate on enabling it).

## Info
- SL-9 Verify-link on a squatter's account (accepted, §18.10.11): `verify_email` verifies without clearing the squatter's password, sessions or key (reset does clear). If the owner is socially engineered into Confirm, the squatter gets a verified account intact. Consider clearing key+sessions on verify when the account existed unverified with a key.
- SL-10 Per-email login ceiling (100/h, `reserve_login_failure`) lets anyone lock a known email out of console login for the hour with 100 wrong guesses (reservation is taken before the success refund). Pre-existing design (B4); API keys unaffected.
- SL-11 Lease expiry after the round ended is uncharged (`_plan_assigned`), so a validator who idles until `min(F,W)` runs out avoids the miss; negligible.

## Checked, no finding
- Email gate: every REST mutation (join, leave*, goal, preferences, webhook put/delete*, publish, flag, deactivate) and every MCP write tool goes through `require_rate_limit(...)._write_dependency` or `run(..., unverified_ok)`; only leave and webhook remove are `unverified_ok`, in both transports. `Member` is never used without a gated queue dependency. Session tokens still get `session_not_allowed` first.
- T-183: MCP read tools pass `read_only=True` only for `general_read`; HTTP method derivation has no override path; transient agent never persisted.
- Votes: one seat row per (claim, user), conditional UPDATE `vote IS NULL`, counter bumped on rowcount 1; replays return before consensus; the claimant's user is never seated; one membership per user per queue so no multi-agent extra seats; disputed claims take no votes; inheritance chain cannot extend beyond W of the real root; S2 root-disputed handling matches the design.
- Tokens: purpose+scheme+prefix+constant-time hash, one use via conditional UPDATE, revocation on disable/change/set password/reset/verify, no GET side effects, links from `PUBLIC_BASE_URL`; B-1 guard covers login, key create/reveal, password change (race with login and revoke-sessions verified safe; only SL-4 gap).
- Reserve/refund: all-or-nothing reserve, refund only on correct password or `PasswordChanged`/non-credential errors raised after or without a scrypt oracle; no free-guess path found (cancellation refund gives the attacker no oracle).
- Enumeration: reset is identical 202/503 for every address and does no DB work on the request path; login treats unknown and known emails identically; sign-up 409 remains (accepted, B-4).

---

# Re-check 2026-10-06 (checkpoint d3727b7)

Read-only review of `git diff 9d562ff..d3727b7 -- src`. Policy arithmetic re-run: required(v=1..6) = 2,2,2,3,3,4; (agree 1, reject 1, v 2) = `debated`; (1,0,v2) undecided until the attempt ends, then `debated`; one reject at v=1 = `rejected`.

## Closure table

| SL | Verdict | Notes |
|---|---|---|
| SL-1 | CLOSED (threshold moved, residual below) | Strict majority + `CONSENSUS_MIN_AGREE` 2. Two accounts (claimant + 1 sybil) can no longer corroborate against a lone victim: v=2 needs both seats, a split is `debated`, gets one re-verification, then closes. A lone validator never corroborates. Residual by design: sybils still win with a strict majority of seats, so a lone victim costs the attacker 3 accounts (claimant + 2 sybils). |
| SL-2 | PARTIAL / OPEN (Low-Medium) | Same-value retries now reuse the arc, but see NEW-1 (value re-roll, truncated lookup) and NEW-2 (stickiness). |
| SL-3 | CLOSED | `can_inherit` also requires `corroborates(new, root)`; drift is bounded by one tolerance from the confirmed root. |
| SL-4 | CLOSED | Reset decides via the UPDATE's own `WHERE email_verified_at IS NULL` rowcount and clears the key with an unconditional UPDATE; a key committed under the row lock is cleared. |
| SL-5 | CLOSED (residual Low, NEW-5) | Global token is spent only after a message is built; verify mail has its own sub-cap, 25 % reserved for reset/notice. |
| SL-6 | CLOSED for eviction; NEW availability lever (NEW-4) | Pinned global counters, global caps on the unauthenticated key creators, /48 net bucket. |
| SL-7 | CLOSED | Reset no longer supersedes (up to 3 live tokens). |
| SL-8 | CLOSED | `eligible_filter(verified_only=...)` is required and used by seating, turns, `_has_open_validator`, `count_other_eligible`. |
| SL-9 | CLOSED | Verify needs a session/API key of the token's own account (`no_credential` / `other_account` do not spend the token); reset-confirm is unchanged and still takes over a squatted account. |
| SL-10 | OPEN (Info, accepted) | Per-email login ceiling lockout unchanged. |
| SL-11 | OPEN (Info, accepted) | Unchanged. |

## NEW findings

### NEW-1 (Medium) The arc pin can be dodged (price re-roll) and fails open (truncated lookup)
`status_service.py` `_arc_offset`, `policy.same_value`.
- Dodge: `same_value` treats prices within the 2 % tolerance as one value; any price class >2 % away is a fresh arc. A lie below a victim's target has ~200 distinct classes (1 to 100 USD), so a sybil ring that loses on one price simply moves one tolerance step and rolls a new arc. Rotating accounts does not help the attacker, but varying price does; each try still costs a regular turn and no strike.
- Fails open: the lookup takes the 10 oldest refused claims of the whole queue (any platform) within W and filters by value in Python (`limit(corroboration_scan_limit)` ordered ascending). With 10 older refusals (planted or natural) the lie's own refusal is never seen and the retry gets a fresh arc.
- Fix: filter currency/in_stock/price band in SQL; add a per-proposer-user strike (quarantine after N refused claims in W) instead of relying on the arc alone.

### NEW-2 (Medium) The pin makes rejection griefing sticky and attacker-fishable
Same code. An attacker who holds a sybil minority can publish a TRUE claim at value V repeatedly; each gets a random arc; the first arc that is sybil-dominated is refused and becomes the pinned arc for V (oldest refused claim, any user, any platform, promo ignored) for W. Every honest claim at V then meets the same sybil-dominated seats and is rejected or closed `debated`; honest users cannot re-roll except by moving the price. Before the pin an honest retry got a fresh arc. Fix: pin only for the same proposer or only after N refusals; never let an unrelated user's refusal fix the arc of someone else's value; expire the pin faster than W.

### NEW-3 (Low) A regular-turn publish can force-close a debated claim ("busy")
`_rotate_after_publish`: `busy = rank > 0 or pointer_after not in {None, claim.id}`. A validator who casts the splitting vote on an older claim C through its own regular-turn publish also starts its own round (pointer = its new claim), so C is closed `debated` with reason `busy` and never gets its re-verification. Any seated sybil can use this to deny the second attempt at will (timing its publish). Fix: let the re-verification take the pointer first (or queue it) when the new claim's round has not started; or do not count `busy` as final for the older claim.

### NEW-4 (Low/Medium, availability) The global caps are a shared denial lever
`rate_limit.py` `LOGIN_GLOBAL` (10 000/h), `PASSWORD_RESET_GLOBAL` (2 000/h), `SIGNUP_GLOBAL` (2 000/h), pinned. Per-IP (30/10/10 per hour) and per-/48 (x8) caps bound a source, so ~42 /48 networks (or ~330 IPv4 addresses) exhaust the login cap, ~25 /48 networks the reset and sign-up caps; from then on every user, including the owner trying to recover an account, gets 429. The design accepts this as the price of bounding key minting (SL-6), but recovery (reset) and login sharing one flat global bucket with attackers means anonymous traffic can lock all accounts out. Mitigation: give returning clients (valid session, recently successful login IP) a separate allowance, or make the global caps shed per-/48 fairly instead of first-come.

### NEW-5 (Low) The reset share of the mail cap is cheap to exhaust with real addresses
`dispatch._cap_keys`: 25 % (75/h) is reserved for reset/notice mail. An attacker who signs up ~25 accounts with addresses he controls (unverified is enough) and requests resets 3/h each (reset per-IP 10/h, /48 x8) consumes the reserve; other users' reset mails are then suppressed. Verify spam can no longer reach it, so this is a strictly higher bar than SL-5, not a closure of the class. Mitigation: only count reset mails to unverified accounts against a separate small cap, or require the account to have been verified to receive reset mail beyond N per day.

### NEW-6 (Info) Re-verification mechanics: bounded, no endless debate
`CONSENSUS_MAX_REVERIFICATIONS` default 1 (max 2) is enforced (`consensus_attempt > max` closes); every transition is guarded by `attempt` and `closed IS NULL` (first writer wins); old-attempt rows are skipped; finalise flips only the deciding attempt's agreeing attestations; votes whose attempt moved on count nowhere. A sybil can force `debated` at even v (cheap) but that ends in at most max+1 attempts and never corroborates, equal to the old rejection griefing. Attempt-2 seats re-roll from `sha256(id#2)` against the current ring, so a lie that split exactly half gets a second random draw (free for minority sybils); the offset is known when the claim is published, but ring position is fixed by server-generated membership ids, so pre-placing sybils gains nothing beyond joining many accounts. Timers: the re-verification attempt is limited by `min(F,W)` from the original `observed_at`, so a slow attempt 1 leaves attempt 2 little time and it closes `stale`: safe, only liveness.

### NEW-7 (Info) `inspect`
`POST /v1/auth/email-token/inspect` is unauthenticated, writes nothing, shares the per-IP/net `email_token` bucket and answers only to a valid unspent (or used-verify) token, returning that token's normalised address; reasons (`invalid/used/expired`) are only revealed to the holder. No oracle beyond verify itself. Mail-scanner prefetch cannot spend a token (POST only).

Graph stale: yes (no code changed by me).
