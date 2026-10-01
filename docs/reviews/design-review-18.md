# Design review 18: DESIGN_ADDENDUM §18 + UI_SPEC §10 (T-153)

- **Reviewer:** plan-reviewer
- **Model (assigned):** Opus 5.5 (fallback Sonnet 5.5)
- **Model (actually ran):** `claude-opus-5-5`
- **Date:** 2026-10-01
- **Scope:** `docs/DESIGN_ADDENDUM.md` §18 (and the §0/§1.4/§1.6/§3.3/§3.4/§3.6/§7.0/§7.4/§7.5/§13
  pointers it adds), `docs/UI_SPEC.md` §10, checked against the working tree under `src/agentboard/`
  (incl. WP-MONEY's uncommitted changes) and the tests the packages must keep green. Read-only; nothing
  outside this file and `agent-logs/plan-reviewer.md` was written. The graph was not used (Read/Grep only).
- **User decisions treated as final:** Q1 (validators = goal-met members; goal leak accepted), Q2 (cap 10,
  tie = verified), Q4 (no email verification), Q6 (API key viewable again). Items below only add risks or
  mitigations to them.

## Verdict: **REVISE**

The design is sound in its core: rounds are bounded (≤ v ≤ K verification turns per regular turn, only
regular-turn claims open rounds, every verification turn ends in a vote, a `skipped_at` or a miss, so a
round always terminates and cannot ping-pong); one membership per `(queue, user)` gives one turn / vote /
flag per person by DB constraint; all consensus writes sit inside the publish SAVEPOINT behind the
`rotation_version` guard; the quorum arithmetic and every row of the §18.3.3 table check out
(`required = (v·PCT+99)//100`, reject threshold `v − required + 1`); session tokens are a strict
improvement over typing the key into the page; the schema-drift story works with the existing
metadata-driven check (`schema_check.py` reports missing/extra columns, so a pre-§18 DB is refused).
WP-MONEY as built matches §18.2 and raises no design-level blocker.

Seven items must be fixed before WP-ACCOUNTS / WP-CONSENSUS / WP-UI are briefed: one liveness hole in
the round rule, one under-specified contract the UI is building against in parallel, one spec value
that fails at runtime, one targeted-lockout hole, one trust-laundering path after a dispute, and two
package/acceptance gaps that make "full suite green" and the simulation criteria unachievable or
vacuous as written.

## BLOCKING

### B1. A round is only re-evaluated after a publish, so on misses it overruns `min(F, W)`, continues on disputed claims, and charges misses for turns that can no longer count
- **Where:** §18.3.5 "After a publish" / "Assignment" / "Miss or vacate"; §18.3.8 Freshness, Flags; §1.8
  INV-4; §18.4 `predict_next`. Code it lands in: `rotation/state_machine.py::_reassign` (verification
  branch, lines 247-290), which today picks a verifier whenever the pointer is set and the update exists.
- **Problem:** the "round continues iff unverified, not disputed, v > 0, some eligible un-voted
  un-skipped validator, `now − T.observed_at <= min(F, W)`" test is specified only in
  `_rotate_after_publish`. A round advances by two other paths that never run it: (a) the IDLE-due
  assignment `recheck` seconds after a publish, (b) the Recovery turn after a miss/vacate ("the pointer is
  kept, so the Recovery turn is again a verification turn"). With silent or slow validators each miss costs
  a full lease, so a 10-validator round runs 10 × 300 s = 50 min > F (35 min) and past W at small
  intervals; a claim disputed mid-round keeps getting verification turns; each of those turns can
  quarantine/auto-leave the assignee for a vote that cannot matter. §18.3.8 and §18.3.10 ("rounds stop at
  `min(F, W)`", "disputed claim takes no further votes and its round ends") are therefore not true of the
  rule as written. Separately, INV-4 (honest gap ≤ `interval + lease + work + tick`) no longer holds once a
  round sits between two regular turns, yet §18.3.5 says INV-1..INV-8 are unchanged.
- **Fix:** add a pure `policy.round_continues(T, *, now, freshness_seconds, window_seconds) -> bool`
  (unverified, `disputed_at IS NULL`, `consensus_validators > 0`, age ≤ `min(F, W)`) and require it in
  three places: `_rotate_after_publish` (with the eligible-validator check, as now), `_reassign`'s
  verification branch **before** picking a validator (both the IDLE-due and the Recovery path), and
  `predict_next`. When it fails at assignment: clear the pointer and take the existing
  `rotation.verification_skipped` timing (`now + max(0, interval − recheck)`), logged with a new
  `reason` (`decided|disputed|stale|exhausted`). Restate INV-4 as "≤ `min(F, W)` + lease + interval +
  work + tick when a round precedes the regular turn" (or bound rounds by a wall-clock budget) and list
  the change in §18.3.5. Tests: round ends at assignment for a claim disputed during the recheck wait; a
  chain of misses stops at `min(F, W)`; no miss is charged after the round's end.

### B2. `consensus_round` is under-specified, and UI_SPEC §10.6 is built (in parallel, against the stub) on states the API can never produce
- **Where:** §18.3.7 `consensus_round` (`state`, `active`, `expires_at`); UI_SPEC §10.6 Consensus panel
  state copy and §10.9 `stub-consensus`.
- **Problem:** `consensus_round` is "built from the round target (pointer) only; `null` when no round is
  running". The pointer is cleared by the same publish that decides the claim, so `state` can only ever
  be `pending`; the panel's `corroborated` / `rejected` / `expired` copy is dead, and the panel vanishes
  at the moment a user would want to see the outcome. `active` is never defined: if it means "assigned
  right now", the panel shows "Nobody chosen is available right now" during every normal 120 s gap between
  verification turns; if it means "the round continues", it is always `true` while the object exists.
  `expires_at = observed_at + min(F, W)` is used by the UI as "later checks can still confirm it until
  {expires_at}", but passive votes count until `observed_at + W` (§18.3.4), which differs whenever
  `F < W` (the default: 35 min vs 2 h). A Sonnet coder on each side will guess differently.
- **Fix:** pick one semantics and write it into both docs. Recommended: keep a new soft reference
  `task_queues.last_round_status_id` (set when a round starts, never cleared by its end) and build
  `consensus_round` from the pointer, else from `last_round_status_id` while
  `now <= T.observed_at + W`; define `active = (pointer == T)`, `state` = `policy.consensus_state(T)`,
  `round_ends_at = T.observed_at + min(F, W)` and `votes_until = T.observed_at + W` (two fields), and
  `current_evaluator` non-null only while ASSIGNED on a verification turn for T. Then UI §10.6: "pending +
  active + IDLE" → "Next check in a few minutes…", "pending + not active" → "…can still confirm it until
  {votes_until}", decided states keep their copy. Add the shape to `stub-consensus` and the contract guard.

### B3. The specified scrypt parameters raise at runtime; hashing also needs a concurrency bound and an explicit transaction break on session routes
- **Where:** §18.1.4 "Password".
- **Problem:** `hashlib.scrypt(n=2**15, r=8, p=1)` needs 128·n·r = 32 MiB, which is exactly OpenSSL's
  default `maxmem`; on this tree's Python (3.13.14) it fails with `ValueError: [digital envelope
  routines] memory limit exceeded` (reproduced; with `maxmem=64 MiB` it succeeds in ~0.11 s). A coder
  who hits this may "fix" it by lowering `n`. Each hash also pins 32 MiB in a default-executor thread; a
  distributed login/sign-up burst (per-IP buckets do not bound the total) can take 32 threads × 32 MiB and
  starve other `to_thread` users. On the session-authenticated password routes (`/v1/account/key`,
  `/key/reveal`, `/password`) the auth dependency has already opened the request transaction, and
  under `BEGIN IMMEDIATE` (§16) that holds the global SQLite write lock across a 110 ms hash unless the
  handler ends it first.
- **Fix:** specify `maxmem=64 * 1024 * 1024` (and test the exact parameters in `test_passwords.py`);
  wrap hashing in a module-level `asyncio.Semaphore(PASSWORD_HASH_CONCURRENCY=4)`; state in §18.1.4 that
  every password-verifying handler commits (or rolls back) the dependency's transaction before
  `to_thread(verify)` and writes in a new short transaction, with a test that asserts no transaction is
  open while hashing.

### B4. The per-account login-failure bucket lets anyone lock a user out of login and out of key rotation (incident response), and (if keyed by user id) leaks which emails exist
- **Where:** §18.1.6 `login_failure` per account (10/h, "peeked before verifying"); §18.1.4 key/reveal
  "401 counts as a login failure"; §18.1.9 "Credential stuffing".
- **Problem:** emails are guessable (and enumeration via `409 email_taken` is accepted), so an attacker
  who sends 10 wrong passwords per hour for a victim's email keeps the victim's account in 429: the
  victim cannot sign in, and — if the same bucket is peeked on `POST /v1/account/key` — cannot rotate a
  leaked key from an existing session either. That turns a key leak into a key leak with no self-service
  fix. If the bucket is keyed by `user_id`, unknown emails never reach 429 while real ones do: a second
  enumeration oracle on the endpoint that §18.1.9 calls uniform. `POST /v1/account/password` is silent on
  whether its failures count.
- **Fix:** key the failure bucket by `(sha256(normalised email), client_ip)` (10/h) plus a looser
  per-email bucket (e.g. 100/h) consumed for unknown emails too (no oracle); never peek it on the
  session-authenticated routes — those use their own per-user bucket
  (`RATE_LIMIT_PASSWORD_REENTRY_PER_HOUR`) that only the session holder can drain; say that
  `/v1/account/password` failures consume the re-entry bucket; document `admin rotate-user-key` as the
  operator fallback. Tests: a third-party IP's failures do not block the victim's login from another IP or
  a key rotation from a live session; unknown vs known email give identical 401/429 sequences.

### B5. Inheritance launders a claim whose quorum root was later disputed
- **Where:** §18.3.2 step 2 and `policy.can_inherit` (§18.3.9); §18.3.8 Flags; §18.3.10 "Inheritance
  laundering".
- **Problem:** step 2 checks `prev.disputed_at IS NULL` and that root `R` exists and is within `W`, but
  not that `R` is undisputed. When a sybil-majority arc corroborates a lie `T` and honest members then
  dispute `T` (the §3.5 remedy), the agreeing attestations keep `verification = corroborated` with root
  `T`, and any later agreeing update by another (colluding) user inherits from them for the rest of `W` —
  the dispute does not stop the lie from being re-asserted as "corroborated" and `met` for honest readers.
- **Fix:** add `R.disputed_at IS NULL` to step 2 / `can_inherit` (one PK lookup, already loaded to check
  `R.observed_at`) and the test "inheritance blocked when the root is disputed". Recommended with it
  (S-list S2): in goal evaluation treat an update whose `consensus_root_status_id` names a disputed row as
  `unverified` (≤ `LATEST_BY_PLATFORM_MAX` extra lookups).

### B6. Package ownership and acceptance: three gaps make "full suite green" and the live smokes unachievable as written
- **Where:** §18.7 WP-CONSENSUS owned list and acceptance; WP-ACCOUNTS owned list; P-1; UI_SPEC §10.9.
- **Problems:**
  1. WP-CONSENSUS's test list is exclusive but incomplete. It must change at least
     `tests/test_schema_check.py` (asserts `len(drift) == len(OLD_V1_EXPECTED_DRIFT) == 43`, which moves
     with every new column) and `tests/old_schema.py`, `tests/test_llms_txt.py` (asserts the current
     "VERIFICATION TURNS" / `verification_skipped` / "no separate event is sent" text that WP-CONSENSUS
     must rewrite), and likely `tests/test_flags.py`, `tests/test_auto_leave.py` (verification-turn misses
     now write `skipped_at`) and `tests/test_demo_agent.py`.
  2. WP-CONSENSUS acceptance requires a live demo smoke with 2/3/5 users "showing a claim decided by
     quorum and one rejected", but it does not own `examples/demo_agent/**`, and the demo's bots all read
     one shared `MockRetailerAdapter` (`examples/demo_agent/agent.py:420-424`), so a rejection only happens
     if a price drop happens to fall between a claim and its check — not reproducible.
  3. WP-UI is declared file-disjoint and "can run at any time", but backend DTO changes break WP-UI-owned
     tests: WP-MONEY already turned `tests/test_ui_stub_contract.py::test_stub_status_matches_dto` red
     (required `price`; `agent-logs/coder-money.md`), and WP-ACCOUNTS (new `/v1/me`) and WP-CONSENSUS
     (`consensus`, `consensus_round`, worker fields) will do it again, while both backend acceptances
     demand a green suite and forbid touching `tests/test_ui*`. Also WP-ACCOUNTS owns "every backend file
     it needs" without excluding `src/agentboard/ui/**`.
- **Fix:** (1) give WP-CONSENSUS the same rule as WP-ACCOUNTS — `tests/**` except `tests/test_ui*` (the
  packages are serial, so this costs nothing); (2) add `examples/demo_agent/**` to WP-CONSENSUS with a
  `--dissent N` option (bot N reports the price ×1.1, deterministic) and use it in the smoke, or drop "one
  rejected" from the live smoke and keep it in `test_consensus.py`; (3) state the rule: a backend package
  may leave `tests/test_ui_stub_contract.py` red only for fields listed in its handoff, the orchestrator
  opens a WP-UI task per handoff (as T-148 already carries for WP-MONEY), and the gate T-149 requires it
  green; add "never `src/agentboard/ui/**`, `tests/test_ui*`" to WP-ACCOUNTS's list explicitly.

### B7. The rotation simulation does not run the publish path that §18.3 changes, so "S0/S5/S6/S7 still pass", "INV-9 asserted" and S9 are vacuous as specified
- **Where:** §18.3.11 Rotation tests; §18.7 WP-CONSENSUS acceptance ("INV-9/INV-10 asserted; simulation
  S0/S5/S6/S7 + S9 green"); §1.9.
- **Problem:** `tests/test_rotation_simulation.py::_sim_publish` (lines 116-187) re-implements the
  pre-§18 rule (one recheck per unverified publish; any verification-turn publish corroborates the
  pending update). The existing scenarios will keep passing against the *old* rule after WP-CONSENSUS,
  and S9 cannot exercise rounds, snapshots, `skipped_at` or INV-9 unless the simulation drives the real
  `status_service.publish` (or calls the same round helper). S9 also does not say which goals the five
  users hold — with the simulation's fixed `$19.99` and default `watch_only` goals every claim is
  `no_validators` and no round ever starts.
- **Fix:** require WP-CONSENSUS to replace `_sim_publish` with a call to `status_service.publish`
  (payload built from the bot's observation; real idempotency off) or to the extracted
  `_rotate_after_publish` + consensus helpers, and specify S9 concretely: 5 Honest users, all
  `price_at_or_below` USD with targets above every simulated price, a price that changes every
  `3 × interval`; assert INV-9 per regular turn, every claim decided or `expired` within `min(F, W)` of
  its publish, no miss charged after a round's end (B1), and record verification turns per regular turn.

## SUGGESTED

1. **`GoalStatus.rejected` is unreachable through the services, and its position contradicts the UI
   copy.** The deciding reject vote is always a newer update on the same platform (`not_newer`), and
   retention keeps the newest, so a rejected claim is never latest-by-platform. Say so in §18.3.6
   (testable only in `test_policy.py`; drop the service-level test from §18.3.11). Also move the
   `rejected` check after the shortfall rules so it can only replace candidate-met — today's order would
   label an out-of-stock or over-target rejected claim `rejected`, while UI §10.6 says "{price}, which
   would meet your goal".
2. **Disputed roots in goal evaluation** (follow-up to B5): treat `decided_by ∈ {attestation,
   inheritance}` with a disputed root as `unverified` for goals; otherwise a disputed lie stays `met`
   through its newest agreeing attestation.
3. **Make the vote write explicit for Postgres:** `UPDATE status_validators … WHERE vote IS NULL AND
   skipped_at IS NULL`, bump `consensus_agree/reject` only when `rowcount == 1` (or recount from rows),
   and finalise with `WHERE verification = 'unverified'`. INV-10 should read "a vote is written at most
   once", not only "UNIQUE row". SQLite serialises this today (§16.2); Postgres would not.
4. **Goal leak is larger than "never their exact target".** A publisher sees `consensus.validators` /
   `no_validators` on its own claims; by publishing made-up prices on its turns it can bracket another
   member's `price_at_or_below` target in a few probes (each probe costs it a turn and a likely
   `rejected`). Q1 stands; correct the copy in §18.5 §0 amendment 1, §18.3.10 "Goal leak", UI §10.6 "How
   confirmation works" and §10.7 Help ("…your exact target is not shown, but someone who publishes false
   prices can narrow it down over several turns").
5. **Inheritance rarely fires in small queues.** `prev.user_id != p` excludes the next publisher's own
   verification vote, and in a 2-user queue `prev` is always the other user's own last update or your own
   — every regular turn opens a round (2× load, same as today). The "Load amplification … unchanged
   values inherit" row overstates it; have S9 record verification turns per regular turn and state the
   expected ratio.
6. **Verification-turn load on honest validators.** Every claim that meets your goal can assign you a
   lease; intermittent honest bots will collect more misses/quarantines/auto-leaves than today's ≤ 1
   verification turn per regular turn. Consider not counting verification-turn misses towards
   `AUTO_LEAVE_QUARANTINE_LEVEL`, and make `/llms.txt` insist on polling at `poll_after_seconds`.
7. **Per-user rate-limit buckets shrink each bot's budget by N** (and a polling console tab eats the
   bots' `general_read`). Either raise the per-user read/publish defaults or key reads by
   `(user, agent)` with a per-user ceiling; the demo runs one user per bot, so it will not show this.
8. **One bot can irreversibly disable the user's `default` agent** (`POST /v1/me/deactivate` without the
   header), breaking every header-less bot — the same argument as Q7. Refuse deactivate for `default`
   unless the header names it explicitly, or allow re-enabling self-deactivated agents from the Account
   page with the password. Also say whether deactivated agents count towards `MAX_AGENTS_PER_USER`.
9. **Password change does not rotate the key.** After an unexpected "Last shown", a password change alone
   leaves the revealed key valid; the Account page should offer "Rotate key too" after a password change
   when `key_revealed_at` is newer than the previous sign-in.
10. **Logging:** add a Fernet-token pattern (`gAAAAA…`) to the redaction list (the `key_enc` ciphertext
    must never be logged) and make `email_hash` an HMAC under `API_KEY_PEPPER` — plain
    `sha256(email)[:12]` is reversible by dictionary for guessable addresses.
11. **Prod config:** refuse a Fernet key present in both `API_KEY_ENC_KEY` and `WEBHOOK_SECRET_ENC_KEY`
    (the separation §18.1.11 argues for is otherwise unenforced).
12. **Sign-up limit vs. the gates.** 2 + 3 + 5 smoke users + README quickstart + UI checks from
    127.0.0.1 exceed `RATE_LIMIT_SIGNUP_PER_HOUR=10` on one server run; let the demo cache created
    credentials (a `0600` file under the scratch dir) or document the env override for smokes.
13. **§3.8 / §18.3.9 wording:** "bounded by settings, independent of the member count" contradicts
    §18.3.2 "the goal predicate may make the arc query read past non-matching members … bounded by the
    queue's member count"; say "O(members) indexed scan in the worst case, ≤ K rows written".
14. **UI_SPEC §10 nits:** §10.8's `api.js` list lacks `revealKey`; §10.9 B-ACC numbering (5 before 4);
    §10.6 Your-goal `unverified` copy "Other agents are re-checking it" is false when no round runs
    (validators capped out or quarantined) — use "…isn't confirmed yet" without the second sentence when
    `consensus.state` is `no_validators` or not `pending`.
15. **WP-MONEY (built) — one documentation risk:** an integer `price: 27999` means 27 999.00 while
    `price_minor: 27999` means 279.99. `/llms.txt` and the MCP argument docs should say "send `price` as a
    string" next to every `price` example; consider logging `publish.price_integer` to spot the mistake.
    Otherwise §18.2 is met (string/int/float forms, `too_many_decimals`, cap, hash after conversion).
16. **Sybil free skip:** a validator that publishes another platform on its verification turn gets
    `skipped_at` with no miss and resets its counters; acceptable (same bound as a reject) but add it to
    §18.3.10.

## Checked and fine
- Quorum arithmetic and table (PCT 50 and 67), reject threshold, tie rule, cap at K = 10.
- Round termination and absence of ping-pong: only regular-turn claims open rounds; each verification
  turn ends with a vote, `skipped_at` (other platform, miss, vacate) or the round's end; the D-cursor rule
  is unchanged.
- Snapshot vs join/leave/goal change: any interleaving is consistent with "snapshot at publish"; a left or
  quarantined validator keeps a seat but is never assigned.
- Atomicity: votes, flips, validator rows and the queue transition are in one SAVEPOINT behind the
  `rotation_version` guard; on SQLite (`BEGIN IMMEDIATE`) publishes cannot interleave.
- Idempotent replay casts nothing; the `IntegrityError` path rolls back validator rows.
- Retention: `status_validators` cascade works (`PRAGMA foreign_keys=ON`, Core `DELETE`); dangling soft
  refs block inheritance.
- Token formats: `abs_…` never parses as a key (`extract_key_prefix` requires `ab_`), so dispatch by
  prefix is unambiguous; MCP tools see the HTTP request, so `X-AgentBoard-Agent` works on `/mcp`.
- Schema drift: `schema_check.py` reports missing/extra columns and missing tables, so a pre-§18 DB is
  refused; `db-reset-dev --force` is the documented path.
- REST/MCP parity is behavioural (`tests/test_parity.py`), so removing two MCP tools does not need a
  route-table exclusion.

---

## Re-check 2026-10-01 (T-160 revision; reviewer `claude-opus-5-5`)

Read: DESIGN_ADDENDUM §18.0-§18.9 in full (revised text), UI_SPEC §10.4/§10.6/§10.8/§10.9; source re-read where
the fixes land (`rotation/state_machine.py::_plan_assigned/_reassign`, `services/status_service.py` publish path).

### Verdict: **APPROVE** — conditional on two one-line text corrections (R1, R2 below) that need no re-review

| # | Status | Evidence |
|---|---|---|
| B1 | **CLOSED** | §18.3.5: `policy.round_continues` defined (unverified, undisputed, `v > 0`, age ≤ `min(F, W)`) and required at all three call sites incl. the IDLE-due and Recovery paths of `_reassign`; failure clears the pointer with `verification_skipped {reason}` and assigns nobody; expiry after the round ended is not a miss; INV-4 restated, INV-11 added; §18.3.8/§18.4/§18.3.11 aligned. |
| B2 | **CLOSED** | §18.3.5/§18.3.7/§18.3.9: `last_round_status_id`; `consensus_round` from pointer else last round while `now ≤ observed_at + W`; `active`, `state`, `current_evaluator` (ASSIGNED verification only), `next_evaluator`, `round_ends_at`, `votes_until` defined; UI_SPEC §10.6 state table and `stub-consensus` (active, inactive-pending, finished round) match. Nit R3. |
| B3 | **CLOSED** | §18.1.4: `maxmem=64 MiB` mandatory with the reason, `PASSWORD_HASH_CONCURRENCY` semaphore (4) before `to_thread`, commit/rollback of the dependency's transaction before hashing on the three session routes, `tests/test_passwords.py`. |
| B4 | **CLOSED** | §18.1.6: failures keyed `(email_hash, IP)` 10/h + per-`email_hash` 100/h for known and unknown emails; session routes use only `password_reentry:{user_id}`; `/v1/account/password` included; operator fallback; tests in §18.1.10. Text contradiction R1; residual risks S-a/S-b. |
| B5 | **CLOSED** | §18.3.2 step 2 requires `R.disputed_at IS NULL`; with S2 updates resting on a disputed root are `unverified` for goals and expose `root_disputed`; tests listed. |
| B6 | **CLOSED** | §18.7: both backend packages own `tests/**` except `tests/test_ui*` and never `ui/**`; WP-CONSENSUS owns `examples/demo_agent/**` with a deterministic `--dissent N`; DTO handoff rule with exact field delta, T-149 requires the contract guard green; `/llms.txt` cap raised once (13500). |
| B7 | **CLOSED** | §18.3.11: `_sim_publish` replaced by the real `status_service.publish`; S9 fully specified (goals, price cadence, INV-9/11, restated INV-4, no miss after round end, ratio recorded). |

No new blocking design issue. Spot-checks of the adopted suggestions (S1-S16) found the following.

### Required text corrections (a Sonnet coder would otherwise have to guess; one line each)
- **R1. §18.1.10 contradicts B4.** "reveal: … wrong password → 401 **counted as a login failure**" — §18.1.4/§18.1.6
  now say wrong passwords on session routes consume only `password_reentry:{user_id}` and never the login buckets.
  Fix: "wrong password → 401, consumes the password re-entry bucket (not the login buckets)". (Same family: §18.5
  error table lists `invalid_credentials` for "login, key creation, password change" — add "key reveal".)
- **R2. The new "not a miss" rule silently breaks INV-6.** §18.3.5 "Miss or vacate on a verification turn: … If the
  round ended during the lease … the expiry is not a miss: no counters change" applies to *vacate* too, so a validator
  that leaves (or self-deactivates) after its claim was disputed exits its turn for free, while §18.3.5 says INV-6
  ("every vacate of the current assignee increments its misses") is unchanged. Fix (recommended): exempt only **lease
  expiry**; a vacate during a verification turn always charges the miss (INV-6 holds as written). Alternative: amend
  INV-6 with the exception.

### Non-blocking notes
- **R3.** §18.3.7 "while `active` it is always `pending`" is false in one window: a claim disputed during the recheck
  gap keeps the pointer until the next assignment check, so `active: true` with `state: "expired"` can be served. The
  UI table already renders `expired` for any `active`; reword to "pending, or `expired` if the claim was disputed
  since the last check".
- **R4. S6 wording.** "Auto-leave evaluated only on regular/Recovery-turn lease expiries" — a Recovery turn after a
  verification miss is itself a verification turn. State the test the code uses: auto-leave only when
  `pending_verification_status_id IS NULL` at expiry. (Levels accumulated on verification misses still count towards
  the threshold on the next regular miss — fine, but say so.)
- **S-a. B4 residual wording.** With ≥ 10 IPs the per-email ceiling (peeked before verifying) **blocks** new logins
  for that email for up to an hour; "slow the victim's logins" understates it. Accepted risk (live sessions and the
  operator fallback are unaffected) — just say "block".
- **S-b. Re-entry bucket and a stolen session.** A stolen session token (without the password) can drain
  `password_reentry:{user_id}` with 10 wrong passwords and so delay the victim's own key rotation for an hour. Low
  impact (the thief cannot reveal or rotate; logout-all still works); optional fix: key it per session with a per-user
  ceiling (e.g. 10/h per session, 30/h per user).
- **S-c. UI 429 copy.** `/v1/account/key` and `/key/reveal` can now answer 429 from two buckets (re-entry vs
  rotation/reveal limit); UI_SPEC §10.4 copy ("You've changed/shown the key too often") is wrong for the re-entry case.
  Either add `details.bucket` to those 429s or use a neutral "Too many attempts. Try again in {countdown}.".
- **S-d. UI §10.4 "rotate the key too" emphasis** needs this session's sign-in time, which `GET /v1/account` does not
  return; the console must record it at login (and loses it on a `sessionStorage` resume) — say so, or expose the
  current session's `created_at` in `GET /v1/account`.
