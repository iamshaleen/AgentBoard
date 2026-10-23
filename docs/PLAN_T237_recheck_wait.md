# PLAN T-237: shorten the verification recheck wait

Status: **Revision 2, APPROVED IN SUBSTANCE, for a delta check of the changed sections** (architect, Opus 5.5,
2026-10-20). **Follow-up T237-F1 (README numbers and doc nits) appended at the end, 2026-10-20: FOR PLAN REVIEW;
Q-F1 closed (user chose option A).** Log: `agent-logs/architect-t237.md`. Plan structured with gstack `/plan-eng-review`; review by
plan-reviewer-t237 (Opus 5.5) at the end of this file.

**Revision 2 (2026-10-20):** folds in the review's RC-1..RC-6 and the user's binding decisions (relayed by the
coordinator):
* Q3: U-1..U-5 **confirmed**, with the reviewer's edits to U-1 (the T-235 "E-1 still covers..." clause, RC-3), U-2
  (both slow-clock margins and the "before the claim's publish" sentence, RC-2/RC-4) and U-5 (legacy rows) folded in.
* Q2: production default `VERIFICATION_RECHECK_SECONDS` = **10 s**; `pilot30.env` = **5 s**.
* Q4: the paid 5v5 smoke run is approved, after the code review.
* Q5: the README smoke-test numbers are updated from that run.
* Q1: T-236 stays **uncommitted**; T-237 builds on top of the working tree (section 7.3).
* Also: the `/llms.txt` timing phrase and three other "about 2 minutes" texts change (RC-1); roles corrected (RC-5);
  realistic batch replay test and a recount of failing tests (RC-6); production gain recomputed for 10 s; the
  reviewer's advisories are taken (benefit sentence, historical mentions, gstack learning, `[estimated]` mark).

Roles (`CLAUDE.md:36-38`): coder **Haiku 5.5** (code implementation and builds, `CLAUDE.md:38`), fixer **Sonnet 5.5**
(only code/implementation fixes, `CLAUDE.md:37`), plan reviewer, code reviewer and verifier **Opus 5.5**.

Tree: HEAD 7e23667 (T-235) plus the **uncommitted, approved T-236** working tree. Every file and line below was read
in that tree on 2026-10-20. Files both tasks touch are listed in section 7.3, so nothing is redone or reverted.

User directive (verbatim): "lets work on shortening the recheck wait".

Goal: the verification turn after a claim starts 10 s (production) or 5 s (test profile) after the claim instead of
after `min(interval, VERIFICATION_RECHECK_SECONDS)` (120 s / 30 s today), with no new session (cost-neutral) and
without weakening the observation rules that stop freshness laundering and replay.

## 0. Decisions

| ID | Question | Decision | Why |
|---|---|---|---|
| D1 | Which option? | **(b) server clamp**: store `min(observed_at, server receipt time)`, retire E-1 and W-1, lower `VERIFICATION_RECHECK_SECONDS`. Acceptance rules (`in_future`, `too_old`, `before_turn`, `not_newer`) and the T-235 batch floor are unchanged. | Removes the cause of the wait (a fast publisher's future timestamp becoming the `not_newer` floor) on the server, with no agent cooperation and no schema change. Section 2. |
| D2 | Lift slow observations too (store at least floor + 1 ms)? | **No.** | It would accept a vote whose own timestamp is before the claim's observation, which reopens "replay of an old genuine observation" across the claim (2.4). |
| D3 | Lower `CLOCK_SKEW_SECONDS`? | **No** (120 prod, 30 pilot stay). | After the clamp it is only the acceptance tolerance; it costs no wait. Lowering it rejects more honest agents with wrong clocks. |
| D4 | Agent-facing text | **`/llms.txt`: one phrase** (`llms_txt.py:122` "about 2 minutes later" -> "a few seconds later", RC-1). **`/skill.md`: unchanged** (no timing text, `skill_md.py:66-74`). | The old phrase becomes false; the new one is 2 characters shorter, so the 13,623 cap holds. |
| D5 | New error code? | **No.** | `stale_observation` keeps its four reasons. |
| D6 | Remove the dead `consensus.recheck_timedelta`? | **Yes.** | Zero callers (grep over `src` and `tests`); not in `__all__`. |
| D7 | Recheck values | **USER (Q2): 10 s production default, 5 s in `pilot30.env`.** | 10 s keeps 110 of the 120 s gain and gives unsynced hosts about 13 s of adversarial slow-clock margin; the pilot runs on one host clock. |

## 1. Why the wait exists today

### 1.1 The rule chain

1. A publish is accepted only if its `observed_at` is (`status_service.py:340-363`, `_check_observation`):
   not later than `now + CLOCK_SKEW_SECONDS` (`in_future`, :350), not older than `now - MAX_OBSERVATION_AGE_SECONDS`
   (`too_old`, :352), not earlier than `turn_start - CLOCK_SKEW_SECONDS` (`before_turn`, :355-361), and **strictly
   newer** than the newest stored `observed_at` of the same `(queue, platform)` (`not_newer`, :362-363). The value is
   stored **as sent** (`observed_at=normalised.observed_at`, :1296).
2. The `not_newer` floor is `_max_observed_at` (:322-337): every prior row, or, for a parallel batch lease, only rows
   created before the batch began (`created_before=batch_start`, :1276-1277; ADDENDUM §20.13).
3. So a publisher whose clock runs fast by `e_A <= CLOCK_SKEW_SECONDS` (or a liar) stores a timestamp up to S in the
   future, and that becomes the floor. The next turn's honest observation must be later than it.
4. The next turn after an unverified claim is due `min(interval, VERIFICATION_RECHECK_SECONDS)` after the publish
   (`policy.recheck_due_at`, `policy.py:680-682`). E-1 (`config.py:512-517`) forces
   `VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS` so that the verification turn starts after any accepted
   future timestamp (ADDENDUM §3.2 "Clock-skew coupling", `DESIGN_ADDENDUM.md:411-422`, DR-9; `SPECS_T115.md:328`).

The wait is a clock-skew guard, not a product delay. ADDENDUM §20.18 lists "Lowering
`VERIFICATION_RECHECK_SECONDS`" as out of scope for T-235.

### 1.2 Every place the recheck delay and the clock skew are used

| Where | Code | Role today | T-237 |
|---|---|---|---|
| Setting `clock_skew_seconds` = 120 | `config.py:160` | acceptance tolerance (`in_future`, `before_turn`) | unchanged |
| Setting `verification_recheck_seconds` = 120 | `config.py:165` (`gt=0`) | delay before a verification turn | default **10** |
| Recheck scheduling | `policy.recheck_due_at`, `policy.py:680-682`: `now + min(interval, R)` | after a claim (`status_service.py:835`), after a debated re-verification starts (:873), after a deferred round is taken (:887, `state_machine.py:829`) | unchanged code; shorter R |
| Verification skipped / round over | `state_machine.py:809`: `remaining = max(0, interval - R)` | keeps the normal cadence (P + interval) | unchanged |
| Dead helper | `rotation/consensus.py:647-649` `recheck_timedelta` | none | delete (D6) |
| `in_future` | `status_service.py:350` | reject `> now + S` | unchanged |
| `before_turn` | `status_service.py:355-361` | reject `< turn_start - S`; `turn_start` = `assigned_at` (= batch start) | unchanged |
| `not_newer` | `status_service.py:362-363` | reject `<= floor` | unchanged rule, compared on the **stored** value |
| Batch floor (T-235) | `_max_observed_at(created_before=batch_start)`, :322-337, :1276-1277 | excludes siblings | unchanged |
| Stored value | `status_service.py:1296` | as sent | **`min(sent, now)`** |
| E-1 | `config.py:512-517` | R >= S | **retired** |
| E-2 | `config.py:518-530`; `.env.example:145-147` | W >= R + tick + 2*lease + 2*skew | unchanged rule (conservative after the clamp); message number 1565 -> **1455** at the defaults |
| E-4 | `config.py:536-548` | MAX_AGE >= max lease + S | unchanged |
| W-1 | `config.py:551-557` | warn when QUEUE_MIN_INTERVAL < S | **retired** |
| `.env.example` | :122-125, :145-147, :151-153 | documents E-1/W-1, R=120 | updated |
| `pilot30.env` | :5-6, :35-36 (S=30, R=30) | test profile | R=5, header updated |
| Agent contract | `llms_txt.py:122` ("asked together, about 2 minutes later"), `llms_txt.py:139-141`, `skill_md.py:68-70` | timing sentence; observation rules | `:122` phrase changes (RC-1); rest unchanged |
| Other "about 2 minutes" texts | `README.md:29` ("about 120 seconds after the publish"), `examples/demo_agent/agent.py:33` ("~2 minutes after an unconfirmed publish"), `examples/demo_agent/README.md:12` ("(120 s)") | describe the old default | updated (RC-1) |
| Waiter / agents | `examples/waiter/waiter.py` (lease from `server_time`), `skills/ab_turn/SKILL.md:23` (`date -u`, whole seconds), `policy.poll_after_seconds` (`policy.py:327-349`, lease-based) | none depend on R | unchanged |
| Docs | ADDENDUM §1.5 (:169, :182), §3.2 (:398-422, incl. the T-235 block :405-409), §3.4 (:450-458), §3.10 (:523-526), §17, §18.3.8 (:1832-1833), §20.13 (:3850-3857), §20.18 (:3898-3901); `SPECS_T115.md:328, 347, 361, 390, 394`; `ARCHITECTURE.md:512`; demo README :11, :36; `claude_code/README.md:86`; root `README.md:71` | describe the coupling | updated (3.6) |

### 1.3 Two findings while reading

* **E-1 is weaker than the text says.** With publisher offset `e_A` and validator offset `e_B`, an honest validator
  passes `not_newer` iff `R + λ + d_B + g_A > e_A - e_B` (`d_B` = turn start to the validator's look, `g_A` = the
  publisher's look-to-publish time, `λ` = assignment latency). `R >= S` covers a fast publisher against a correct
  validator, or a correct publisher against a slow validator, **not both**: a claim sent at `now + S` (a liar, or a
  fast clock) leaves a slow validator only `λ + d_B`. T-237's clamp removes the `e_A` term.
* **The wait in the runs is exactly R.** Claim publish to `rotation.assigned mode=verify_batch`: 30.0 / 30.3 / 30.0 /
  30.1 s at 5/8/10/12 agents (`agent-logs/smoke-t235-scaling.md`; `docs/live-test/runs/20261019-t235-*/run-*/server.log`,
  e.g. 5v5 11:03:40.90 -> 11:04:10.92). λ is 0.0-0.3 s (waiter reads advance the rotation lazily; the tick bounds it).

### 1.4 Run data used below (`status-history.json` and `server.log` of the four T-235 runs)

| Run | claim look -> publish (`g_A`) | batch assigned -> validators' look (`d_B`, min) | λ |
|---|---|---|---|
| 5v5 | 11:03:37Z -> 11:03:40.89 (3.9 s) | 11:04:10.92 -> 11:04:14Z (3.1 s) | 0.0 |
| 8v8 | 12:37:05Z -> 12:37:09.42 (4.4 s) | 12:37:39.74 -> 12:37:43Z (3.3 s) | 0.3 |
| 10v10 | 12:45:28Z -> 12:45:32.82 (4.8 s) | 12:46:02.86 -> 12:46:05Z (2.1 s) | 0.0 |
| 12v12 | 12:54:08Z -> 12:54:14.47 (6.5 s) | 12:54:44.63 -> 12:54:47Z (2.4 s) | 0.1 |

Agents stamp `date -u +%Y-%m-%dT%H:%M:%SZ` (whole seconds, `skills/ab_turn/SKILL.md:23`), all on one host, so skew in
the pilot is 0 to -1 s. Over all 56 rows, publish minus `observed_at` is 3.1-21.6 s.

## 2. Options

Notation: claim published at server time `P`; validator turn starts at `V = P + R + λ`; offsets `e` (agent clock
minus server clock), `|e| <= S` accepted.

### 2.1 (a) Require NTP-synced clocks, lower `CLOCK_SKEW_SECONDS` and the recheck (S = R = 5)

* Mechanism: config only; E-1 stays and holds at 5 >= 5.
* Safety: laundering / replay / `before_turn`: unchanged rules with a tighter window. Honest agents with wrong
  clocks: **worse**. An agent more than 5 s fast is rejected `in_future` on every turn, more than 5 s slow is
  rejected `before_turn` on every turn, and a claim at `now + S` still leaves a slow validator only `λ + d_B`.
* Gain: same as (b) at the same R.
* Verdict: moves the risk onto every agent's clock. Not recommended.

### 2.2 (b) Server clamp: store `min(observed_at, receipt time)` (RECOMMENDED, chosen)

* Mechanism: in `_check_observation`, after the three window checks pass on the **sent** value, compute
  `stored = min(observed_at, now)` (`now` is the publish's `moment`, also `created_at`), apply `not_newer` to
  `stored`, return `stored`; `_publish_new` writes `stored`. E-1 and W-1 retired; R = 10 (prod) / 5 (pilot).
* Why it removes the wait: every stored `observed_at` is <= its own `created_at` (new **INV-15**). Every row that
  forms a floor was created before the next turn began (`created_at <= P < V`; for a batch, `< batch_start` by
  construction, §20.13). An honest validator with a correct or fast clock looks at `b >= V`, so its stored value
  `min(b + e_B, now) >= b > P >= floor`. That holds for **any** integer `R >= 1`, also with whole-second stamps, with
  no condition on `e_A`.
* Freshness laundering: the clamp only ever **lowers** a timestamp. `before_turn` still rejects anything older than
  `turn_start - S` on the sent value, so the +23:30 laundering (`test_plus_2330_laundering_rejected_before_turn`) is
  still rejected. Extra benefit: today a row dated up to S into the future counts as fresh for goals S seconds longer
  (`policy.py:956`) and its claim round lives S longer (`consensus.py:174`); the clamp closes both.
* Replay of old genuine observations: `before_turn` and `too_old` unchanged; `not_newer` unchanged, so a vote whose
  timestamp is not after the claim's stored observation is still rejected (no lift, D2).
* **What the rules guarantee for a vote (RC-4).** A vote is guaranteed newer than the claim's **stored
  observation**, not newer than the claim's **publish**. With E-1, `turn_start - S >= P` held as a side effect, so an
  accepted vote could never carry a time before the claim's publish. With R < S an accepted vote's `observed_at` can
  lie anywhere in `(claim's stored observed_at, V + S]`, i.e. before `P` and before the validator's own turn, but
  always after the claim's own (clamped) look. This is not a new attack: timestamps are self-reported within ±S, and
  §18.3.2's `T.observed_at < P.observed_at` still holds on stored values. `before_turn` keeps its ±S tolerance.
* The T-235 batch floor: unchanged; the claim's stored value is <= its publish < batch start, so siblings with a
  correct or fast clock always pass; siblings stay out of each other's floor.
* **Honest agents with wrong clocks (RC-2).**
  - **Fast by up to S**: always accepted, stored as the receipt time, and they **no longer block anyone**.
  - **Slow** on a verification turn: `not_newer` needs `stored_B > stored_A`. Two margins:
    - honest publisher (floor = its look): `R + λ + d_B + g_A`;
    - lying or fast publisher (sends `now + S`, stored as `P`, so the floor is `P`): `R + λ + d_B`.
    Agents stamp whole seconds, so up to 1 s less in both rows. Regular turns keep about one interval of margin.

  | Margin (s), from 1.4 (5v5 / 8v8 / 10v10 / 12v12) | today, pilot (R = S = 30) | today, prod (R = S = 120) | T-237 pilot (R = 5) | T-237 prod (R = 10) |
  |---|---|---|---|---|
  | honest publisher `R + λ + d_B + g_A` | 37.0 / 38.0 / 36.9 / 39.0 | 127.0 / 128.0 / 126.9 / 129.0 | 12.0 / 13.0 / 11.9 / 14.0 | 17.0 / 18.0 / 16.9 / 19.0 |
  | lying / fast publisher | `λ + d_B` = 3.1 / 3.6 / 2.1 / 2.5 | same 3.1 / 3.6 / 2.1 / 2.5 | `R + λ + d_B` = 8.1 / 8.6 / 7.1 / 7.5 | 13.1 / 13.6 / 12.1 / 12.5 |

  So the clamp **improves the adversarial worst case by R** (about 2-4 s today -> about 7-9 s pilot, 12-14 s prod)
  and **lowers only the honest-publisher margin** (about 37 -> 12 s pilot, 127 -> 17 s prod). Production λ can add up
  to the 5 s tick on top of these run figures. This is risk R1.
* Idempotency: the request hash is computed from the sent payload (`_request_hash`, `status_service.py:274-292`), so a
  replay of the same body still matches; the clamp runs after hashing.
* **Gain.** Test profile (pilot30, R 30 -> 5): wait = R + λ: measured 30.0/30.3/30.0/30.1 s -> 5.0/5.3/5.0/5.1 s,
  **25.0 s saved** per run (22 s worst case if λ reaches the 3 s tick). Predicted median detection `[estimated]`:
  52 -> **27 s** (5v5: phase 6.9 + publish 6.5 + wait 5.0 + batch 7.5 = 25.9 s, +1 s waiter print), 60 -> 35 (8v8),
  58 -> 33 (10v10), 78 -> 53 (12v12); without the turn-grid phase 45/50/48/50 -> 20/25/23/25 s. Production defaults
  (interval 900, tick 5, R 120 -> 10): wait `min(900, R) + λ` = 120-125 s -> 10-15 s, **110 s saved** per batch; a
  debated claim's re-verification saves another 110 s; with `CONSENSUS_PARALLEL_VERIFICATION=false` (serial) 110 s
  per verification turn (`[estimated]` k = 6 at K = 10 seats: 660 s).
* Cost: same sessions per claim. After a round the next regular turn is due `interval` after the last validator's
  publish (`_rotate_after_publish`, :834-837), so each round stretches the regular grid by R + batch; a shorter R
  stretches it 110 s less: at most 110/900 = 0.12 extra regular turns per round in production; none in the pilot
  (goal-met exit after the only round).

### 2.3 (c) Recheck 0 for parallel batches, with DR-9 relaxed

* Mechanism: R = 0 when the next turn is a batch, and the batch floor excludes the claim (or compares against its
  receipt time) so a fast claim cannot block the siblings.
* Safety: excluding the claim lets a vote predate the claim's own observation (a stale pre-change look), breaking
  §18.3.2's ordering, the latest-by-platform order and the replay protection. Comparing against the receipt time
  instead (`o_B > P`) leaves a slow validator only `λ + d_B` (about 2-4 s).
* Gain: 5 s / 10 s more than (b). Needs `ge=0` and a batch-only path in four scheduling sites.
* Verdict: with (b), R = 0 adds no safety and only removes margin; R = 1 is available by config. Not recommended.

### 2.4 (d) Others considered

* **(d1) Clamp both ways (store `max(min(o, now), floor + 1 ms)`).** Slow validators always pass, but a vote dated
  before the claim's observation is accepted and re-dated after it. Example: the price rose from $64.99 to $89.99; a
  liar claims $64.99; a validator re-uses its $64.99 look from before the change; today that vote is `not_newer`,
  with the lift it agrees and corroborates. Rejected (D2).
* **(d2) Server-stamped `observed_at`.** No skew at all, but the look time is lost (overstates freshness by up to a
  lease) and the field becomes ignored: a larger contract change. Rejected.
* **(d3) Adaptive recheck: due = max(P + R_min, claim's observed_at + margin).** Same safety as E-1 for fast
  publishers but keeps future timestamps in storage and adds logic in four sites. Rejected.
* **(a + b)**: possible later; with the clamp, lowering S buys no latency (D3).

### 2.5 Recommendation (chosen)

**(b) server clamp, `VERIFICATION_RECHECK_SECONDS` = 10 s production / 5 s pilot, E-1 and W-1 retired, S unchanged.**
Gain: about **25 s** per detection in the test profile (52 -> about 27 s at 5v5) and **110 s** per verification wait
with the production defaults.

```
today (pilot30)   P ──── 30 s recheck (E-1: R >= S) ────▶ V  batch 7-11 s ▶ decided
T-237 (pilot30)   P ─ 5 s ─▶ V  batch 7-11 s ▶ decided      (production: 120 s -> 10 s)
                  stored observed_at <= created_at (INV-15), so floor <= P < V for every correct or fast clock
```

## 3. Exactly what changes

### 3.1 Code (WP-1)

* **C-1 `src/agentboard/services/status_service.py`**
  * `_check_observation` (:340-363): keep the three window checks on the sent value in the same order; then
    `stored = min(observed_at, now)`; `not_newer` compares `stored`; return `stored` (`-> datetime`). Docstring: "The
    four `stale_observation` rules of §3.2; returns the value to store, `min(observed_at, now)` (§21, INV-15)."
  * `_publish_new` (:1273-1280, :1296): `stored_observed_at = _check_observation(...)`; `observed_at=stored_observed_at`.
    Do **not** clamp in `_normalise` or `_request_hash` (the hash stays on the sent value).
  * `status.published` log (:1395-1406): add `"observed_at_clamped_s": round((sent - stored).total_seconds(), 3)`
    (0.0 when not clamped).
  * Module docstring (:10-12): add "The stored `observed_at` is never later than the publish (`min(sent, now)`)."
  * `observed_age_seconds` (:295-298): keep `max(0, ...)` (legacy rows may be future-dated).
* **C-2 `src/agentboard/config.py`**
  * :165 `verification_recheck_seconds: int = Field(default=10, gt=0)` with a comment: "Pause before a verification
    turn; also part of a validator's slow-clock margin (§21). Not tied to CLOCK_SKEW_SECONDS since T-237."
  * `_trust_model_problems` (:509-548): delete the E-1 block (:512-517); keep E-2, the tick check, E-4. Docstring:
    "(DR-9, DR-10; E-1 retired by T-237)".
  * `config_warnings` (:549-557): delete the W-1 block; keep W-2..W-4 with their ids.
* **C-3 `src/agentboard/rotation/consensus.py:647-649`**: delete `recheck_timedelta` (not in `__all__`, :36).
* **C-4 `src/agentboard/web/llms_txt.py:122` (RC-1)**: "it are asked together, about 2 minutes later." -> "it are
  asked together, a few seconds later." (19 characters for 21; the guide stays <= 13,623). T-236 has hunks in this
  file: change only this phrase.
* **C-5 `examples/demo_agent/agent.py:33` (RC-1)**: "schedules a verification turn ~2 minutes after an unconfirmed
  publish" -> "schedules a verification turn ~10 s after an unconfirmed publish". T-236 has hunks in this file: docstring
  line only.
* No change to `policy.py`, `state_machine.py`, `skill_md.py`, schemas, models, MCP server, REST, UI, webhooks.

### 3.2 Settings, env files

* `.env.example:122-125`: "Startup checks: VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS; warning when
  QUEUE_MIN_INTERVAL_SECONDS < CLOCK_SKEW_SECONDS." -> "How far an agent's clock may be off: an observed_at more than
  this in the future, or more than this before the turn began, is rejected; an accepted future value is stored as
  the server's receipt time (T-237)."
* `.env.example:151-153`: "Delay before an independent verification turn after an unverified publish (must be >=
  CLOCK_SKEW_SECONDS)." / `=120` -> "Pause before an independent verification turn after an unverified publish; part
  of how slow a validator's clock may be (ADDENDUM §21)." / `=10`. (TestEnvExample pins values = defaults.)
* `.env.example:145-147` E-2 comment unchanged.
* `examples/live_test/claude_code/pilot30.env`: :5-6 constraint list becomes `lease <= interval, 4 * ROTATION_TICK <=
  lease, CORROBORATION_WINDOW >= recheck + tick + 2*lease + 2*skew.`; :36 `VERIFICATION_RECHECK_SECONDS=5`; :35
  `CLOCK_SKEW_SECONDS=30` unchanged. (E-2 in the pilot: 7200 >= 5 + 3 + 60 + 60 = 128.)

### 3.3 Startup validators

E-1 and W-1 retired; E-2..E-4 and W-2..W-4 unchanged (ids kept). E-2 at the new defaults: 10 + 5 + 2*600 + 2*120 =
**1455** (was 1565). No other validator derives from E-1 or W-1 (`config.py:509-557`).

### 3.4 Error codes

None added or changed. `stale_observation` reasons stay `in_future | too_old | before_turn | not_newer`.

### 3.5 Agent-facing contract

* `/llms.txt`: the timing phrase at `llms_txt.py:122` changes (C-4); the observation text at :139-141 stays ("not in
  the future" is still the right instruction; "strictly newer than ... before your turn" is still the rule, on the
  stored value; "keep your clock NTP-synced" matters more now, R1). Cap 13,623 holds (-2 characters).
* `/skill.md`: unchanged (no timing text, `skill_md.py:66-74`); cap 4,000 untouched.
* MCP tool descriptions and `tests/fixtures/mcp_golden_calls.json`: unchanged (the probe in 4.4 passed them).
* Responses and webhooks: `observed_at` is the **stored** value, so a value sent up to S in the future comes back as
  the receipt time. Contract row K-43, "yes (minor)".

### 3.6 Docs (WP-2, after the code review). U-1..U-5 are **CONFIRMED by the user** (Q3) in the text below.

* **[U-1] ADDENDUM §3.2** (:398-409): rows unchanged.
  (i) In the T-235 amendment block (:405-409), replace "E-1 still covers the claim against the batch start." with
  "The T-237 clamp (§21) keeps the claim's stored `observed_at` at or before its publish, which is before the batch
  began." (RC-3)
  (ii) Add under the table: "**Stored value (T-237, §21).** An accepted `observed_at` is stored (and returned) as
  `min(observed_at, now)`, `now` being the server's receipt time (= `created_at`). `not_newer` compares that stored
  value."
* **[U-2] ADDENDUM §3.2 "Clock-skew coupling"** (:411-422). Old (abridged): "a publisher whose clock runs fast by up
  to `CLOCK_SKEW_SECONDS` can store an `observed_at` up to that far in the future, and the next member's honest
  observation is then rejected (`422 not_newer`) unless its turn starts later than that ... Honest publishing is
  therefore only guaranteed when `min(QUEUE_MIN_INTERVAL_SECONDS, VERIFICATION_RECHECK_SECONDS) >=
  CLOCK_SKEW_SECONDS` ... E-1 ... and a warning ...". New (banner + body):
  "**Amended 2026-10-20 (T-237, §21).** No stored observation is later than its own publish (INV-15), so a fast clock
  can no longer push the `not_newer` floor past the start of the next turn and no turn waits for it; E-1 and W-1 are
  retired. `CLOCK_SKEW_SECONDS` is only the acceptance tolerance (`in_future`, `before_turn`). A validator whose
  clock is slow must still stamp a time after the floor. Its margin on a verification turn is `R + λ + d` (R =
  `min(interval, VERIFICATION_RECHECK_SECONDS)`, λ = the assignment latency, d = the validator's time from its turn
  start to its look) when the claim was sent at `now + CLOCK_SKEW_SECONDS` (a liar or a fast clock), plus the
  publisher's look-to-publish time when the publisher was honest; agents that stamp whole seconds lose up to 1 s.
  A vote is guaranteed newer than the claim's stored observation, not newer than the claim's publish; `before_turn`
  keeps its ±`CLOCK_SKEW_SECONDS` tolerance. Agents keep NTP-synced clocks."
* **[U-3] ADDENDUM §3.4** (:454): "(120)" -> "(10; T-237: no longer tied to `CLOCK_SKEW_SECONDS`)". §3.10 (:525)
  `VERIFICATION_RECHECK_SECONDS`=120 -> 10.
* **[U-4] ADDENDUM §20.13** (:3855-3856): "E-1 still protects the batch against the claim publisher's fast clock." ->
  "The T-237 clamp (§21) keeps the claim's stored `observed_at` at or before its publish, which is before the batch
  began, so a sibling with a correct or fast clock is always newer than the floor."
* **[U-5] New invariant INV-15** (ADDENDUM §1.8 list after INV-13, and §21; INV-14 lives in §20.19): "Every status row
  published by T-237 or later code has `observed_at <= created_at`. Rows of a `(queue, platform)` therefore have
  stored `observed_at` strictly increasing in turn order, batch siblings excepted (§20.13). Rows written before
  T-237 may violate it (R3)."
* ADDENDUM **new §21 "Verification recheck without the clock-skew wait (T-237; 2026-10-20)"**, after §20.19 and
  before "Amendment U": 21.1 why (section 1), 21.2 the clamp and INV-15, 21.3 safety (2.2, incl. the margin table,
  the RC-4 sentence and the freshness benefit), 21.4 config (E-1/W-1 retired, R = 10, pilot 5), 21.5 contract
  (K-43, the `/llms.txt` phrase), 21.6 tests, 21.7 rollback, 21.8 not in scope + "historical mentions of the 2-minute
  wait stay as history: `SPECS_T115.md:68, 170, 188`, `DESIGN_ADDENDUM.md:1633`".
* ADDENDUM §18.3.8 (:1832-1833) "E-1..E-4 and W-1..W-4 are unchanged" -> "E-2..E-4 and W-2..W-4 (E-1 and W-1
  retired by T-237, §21)". §20.18 (:3900) "Lowering `VERIFICATION_RECHECK_SECONDS`" -> "(done by T-237, §21)". §1.5
  (:169, :182) unchanged.
* ADDENDUM §13 row **K-43** (`StatusOut.observed_at`, `publish_status` result, webhook `status_update.observed_at`:
  "stored and returned as `min(sent, receipt time)`"; `/llms.txt` timing phrase | yes (minor)). §17 row **M-24**
  (2026-10-20 | §3.2/§3.4/§20.13/§21 | clamp, E-1/W-1 retired, R 120 -> 10 | T-237 |
  `status_service._check_observation`, `config._trust_model_problems`). Re-grep the last K-/M- ids first.
* `docs/SPECS_T115.md:328` (E-1) and :347 (W-1): append "Retired by T-237 (ADDENDUM §21)." :361, :390, :394: one
  clause each that W-1/E-1 no longer apply.
* `docs/ARCHITECTURE.md:512`: add "; an accepted value is stored as `min(observed_at, receipt time)` (ADDENDUM §21)".
* `docs/CHANGES_vs_main.md`: new "## 15. Changed: verification recheck without the clock-skew wait (T-237)".
* `examples/demo_agent/README.md:11-12` "(120 s)" -> "(10 s)"; :36 drop "the server warns" for interval < skew; :27
  command unchanged.
* `examples/live_test/claude_code/README.md:86`: "30 s clock skew and recheck" -> "30 s clock skew, 5 s recheck".
* Root `README.md:29` (RC-1, author's voice): "about 120 seconds after the publish" -> "a few seconds after the
  publish, 10 by default". `README.md:71`: "a 30 second verification recheck" -> "a 5 second verification recheck".
  The README smoke-test numbers (detection, cost, charts) are updated from the T-237 smoke run (Q5), after it.
* After landing: the gstack learning `wait-cursor-held-turn` ("test waits need >=200 s") assumes the 120 s recheck;
  the docs agent logs a superseding learning (`gstack-learnings-log`).

## 4. Tests (red-first: the coder writes 4.1 first and records the failures before C-1/C-2)

### 4.1 New

* **T-1 `tests/test_status_service.py::TestObservationClamp`**
  * `test_a_future_observed_at_is_stored_as_the_receipt_time` (S 120; sent now + 60; stored = response = `created_at`
    = now). RED today.
  * `test_the_skew_boundary_is_unchanged` (now + 120 accepted and stored as now; now + 120 s + 1 µs `in_future`).
  * `test_a_past_observed_at_is_stored_as_sent` (now - 3 s stays; no lift). Guard.
  * `test_a_replayed_clamped_publish_returns_the_stored_row` (same key, same future body: `replayed`, same id, no
    `idempotency_key_reused`). Guard for "hash before clamp".
  * `test_the_published_log_reports_the_clamp` (`observed_at_clamped_s == 60.0`; 0.0 when not clamped).
* **T-2 `tests/test_status_trust.py::TestFastClockPublisher`** (settings R = 5, S = 120). Each test marked for its flow;
  the guards run under **both** `@pytest.mark.parallel_rounds` and `@pytest.mark.serial_rounds` (RC-6b).
  * `test_a_fast_publisher_does_not_block_a_correct_validator` (claim sent P + 100; validator at V = P + 5 looks at
    V + 2 with a correct clock: accepted, vote counted). RED today. Variants: parallel (both siblings of a batch of 2
    accepted, claim corroborated) and serial.
  * `test_a_fast_publisher_does_not_block_the_next_regular_member` (interval 30 < S 120, the old W-1 case). RED.
  * `test_slow_validator_margin_honest_publisher` (boundary): claim looks at P - 4; validator turn at P + 5 looks at
    P + 7 with offset `-s`: `s = 10.999` accepted, `s = 11` -> `not_newer` (equal).
  * **`test_a_maximally_future_claim_leaves_the_validator_r_plus_look_time`** (RC-2 boundary): claim sent `now + S`,
    stored as `P`; validator turn at `P + 5` looks at `P + 7` with offset `-s`: `s = 6.999` accepted, `s = 7` ->
    `not_newer`.
  * `test_a_vote_older_than_the_claim_is_still_rejected` (D2 guard; validator sends a time before the claim's stored
    `observed_at` but `>= turn_start - S`: `not_newer`). Both flows.
  * **`test_a_vote_dated_before_the_claims_publish_but_after_its_look_is_accepted`** (RC-4 guard): claim looks at
    `P - 4`; a vote sent as `P - 1` (after the claim's look, before the claim's publish and before the validator's
    turn) is accepted and counted. Both flows.
  * **`test_a_realistic_batch_replay_is_rejected`** (RC-6a, `parallel_rounds`): the claim is published through
    `publish` with a past look (`P - 4`, stored as sent); a batch validator sends `P - 6` (`>= V - S`): `not_newer`,
    no vote, the lease stays open.
* **T-3 `tests/test_status_trust.py::TestInv15`** (pure, seeded, about 5,000 cases; `_check_observation` takes no
  session): random `P`, `e_A` in `[-S, +S]` **including the `+S` boundary**, `g_A`, `R in {1, 5, 10, 30, 120}`,
  `λ in [0, tick]`, `d_B`, `e_B`, batch on/off, and sent values **truncated to whole seconds** in about half the
  cases. Assert: stored <= now always; every accepted value is newer than the floor; **every validator with
  `e_B >= 0` is accepted for every integer R >= 1, with or without truncation**; for any `e_B`, acceptance equals
  the closed form `stored_B > stored_A` with `stored = min(sent, now)` (the margins of 2.2 and nothing else).
* **T-4 `tests/test_config.py`**
  * `TestTrustModelValidators::test_recheck_below_clock_skew_is_accepted` (`verification_recheck_seconds=1`). RED.
  * `TestConfigWarnings::test_interval_below_clock_skew_no_longer_warns` (replaces `test_w1_interval_below_clock_skew`,
    :334-344). RED.
  * `TestPilotProfile::test_pilot30_env_builds_valid_settings_without_warnings` (parse `pilot30.env`,
    `Settings(_env_file=None, **values)`, R == 5, no W-1 text). RED until the env file changes.
* **T-5 `tests/test_llms_txt.py::test_parallel_verification_and_sealing_are_stated_within_the_t236_cap`** (:553-565,
  RC-1): `"are asked together, about 2 minutes later"` -> `"are asked together, a few seconds later"`; add
  `assert "about 2 minutes later" not in text`; the cap assertion stays. RED before C-4. (T-236 has hunks here.)

### 4.2 Changed

The coder **re-measures the failing set before the red-first step** (RC-6): run the full suite after C-2 alone and
list every failing test id (parametrised cases counted separately) in the coder log. Expected from the probe (4.4,
at R = 5; the ids are the same at R = 10): 12 failing test ids in 8 test functions (`test_recheck_due_at` alone is
4 ids; the E-1 and E-2 cases of `test_each_rule_rejects_with_the_exact_message` are 2), plus the W-1 test.

* `test_config.py::TestDefaults::test_defaults_match_the_design_tables` (:60, 120 -> 10).
* `TestTrustModelValidators::test_each_rule_rejects_with_the_exact_message`: drop the E-1 case (:197-200); E-2
  message "(= 1565)" -> "(= 1455)" and its override.
* `test_boundary_values_pass` (:233): `{"verification_recheck_seconds": 120}  # == skew` -> `{... : 1}`;
  `{"corroboration_window_seconds": 1565}` -> 1455 (twice).
* `test_several_violations_are_listed_in_one_error` (:247-265): replace `verification_recheck_seconds=10` with
  `corroboration_window_seconds=1` and the E-1 fragment with "CORROBORATION_WINDOW_SECONDS >=" (still four problems).
* `TestEnvExample::test_example_values_equal_the_defaults` (follows `.env.example`).
* `test_policy.py::TestRecheck::test_recheck_due_at` (:546): params `(900, 10), (3600, 10), (120, 10), (4, 4)`.
* `test_status_trust.py::TestRecheck::test_recheck_scheduled_once_per_regular_turn` (:231, :235): use
  `settings.verification_recheck_seconds` instead of 120 / 121.
* `test_consensus.py::TestRounds::test_a_claim_disputed_during_the_recheck_wait_ends_the_round_at_assignment` (:1467)
  and `::test_the_regular_turn_starts_a_round_only_for_its_own_claim` (:1573): use the setting instead of 120.
* `test_status_trust.py::TestBatchObservationFloor::test_a_replay_from_before_the_batch_is_still_rejected` (:525-539):
  keep; docstring becomes "legacy pre-T-237 row (R3): the claim row is written future-dated by `set_observed`, which
  INV-15 forbids for new rows". The realistic case is T-2 `test_a_realistic_batch_replay_is_rejected`.
* `test_config.py::TestConfigWarnings::test_w1_interval_below_clock_skew` -> replaced (T-4).

### 4.3 Unchanged but load-bearing

`test_plus_2330_laundering_rejected_before_turn`, `test_window_edges` (stored `T0 - 120` stays: no lift),
`test_not_newer_per_platform_rejected`, `TestBatchObservationFloor`, the INV-12 brute force,
`test_rotation_simulation.py` (S9/S9c cost neutrality), `test_me_worker.py` (:137, :494 read the setting).

### 4.4 Evidence for the blast radius (scratch probes, no repo file changed)

Two pytest plugins in the scratchpad (`probe/t237probe.py`: default R = 5 and E-1 off; `probe/t237clamp.py`: plus the
clamp via a SQLAlchemy `init` hook on rows built in `_publish_new`). Full suite on the T-236 tree: **12 failed,
3,716 passed, 17 skipped** in both probes; the failures are the 4.2 list. The clamp fired in 4 existing publishes
and changed no assertion (golden MCP calls and parity included). The probe could not see literal text (RC-1), hence
T-5.

## 5. Verification

1. **Root gate** (verifier Opus 5.5, gstack `/qa-only`; code review `/review` + `/codex` second opinion):
   `uv run pytest --cov=agentboard --cov-fail-under=85 -q` (3,745 collected before T-237, plus the new tests; 0
   failed, 17 skipped), `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests examples`.
2. **Live-test suite**: `uv run --project examples/live_test pytest -q examples/live_test/tests` (253 passed before)
   and `tests/test_ui_js_runner.py`.
3. **Paid 5v5 Haiku smoke run (about $0.36 token-priced; APPROVED by the user, Q4)**, after 1-2 and the code review.
   Exactly the settings of `docs/live-test/runs/20261019-t235-5v5` (`AB_MODE=waiter-llm AB=5 SOLO=5 MINUTES=10
   SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json`, `AB_TOOL_PRELOAD=1`, `EVERY=30`,
   `claude-haiku-5-5`, store `--page-profile realistic`, both T-235 flags true) with the new `pilot30.env` (R = 5, the
   only difference; confirm through `agentboard.config.Settings()` before the run). Run folder
   `docs/live-test/runs/<date>-t237-5v5/`, then `compare.py` against `20261019-t235-5v5`. Pass bars: claim publish ->
   `rotation.assigned mode=verify_batch` <= 8 s (R + pilot tick); step table shows the 30 s step gone; **0
   `publish.rejected` with `not_newer`**; goal_met 5/5, 0 wrong readings; AgentBoard cost within $0.074-0.092
   (±15%); 2 verification wakes. Detection is reported, not the bar (the phase varies 7-28 s); expected about 27 s.
   Stop rule: 2x the estimate.
4. **README numbers (Q5)**: after the smoke run, the docs agent updates the README smoke-test numbers from the run's
   `metrics.md`.
5. graphify-runner refreshes the graph after code and docs land (every other agent notes "graph stale").

## 6. Risks and rollback

| # | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| R1 | A slow-clocked validator gets `422 not_newer` on a verification turn (a miss). Margins from 2.2: honest publisher about 12 s pilot / 17 s prod (today 37 / 127 s); lying or fast publisher about 7-9 s pilot / 12-14 s prod (today 2-4 s in both); up to 1 s less with whole-second stamps; production λ adds up to 5 s. | low with NTP (sub-second); medium for unsynced hosts against an honest publisher; better than today against a liar | NTP is already in the contract; T-2 pins both boundaries; the smoke run checks for 0 `not_newer`. Follow-up (not in scope): the floor time in the `not_newer` error details. |
| R2 | Server clock steps backwards more than R between the claim and the verification turn (NTP step, or several app hosts on Postgres) | low | R = 10 (prod) tolerates 10 s; NTP slews by default; §21 notes that app hosts must agree within R. |
| R3 | Rows written before the upgrade can hold a future `observed_at` (up to the old S), so a verification turn within S of such a publish may reject an honest validator once | only on a non-reset database | T-236 already resets dev databases once (`admin db-reset-dev --force`, ADDENDUM §20.19); otherwise wait `CLOCK_SKEW_SECONDS` after the upgrade. INV-15 states the exception. |
| R4 | A client compares the echoed `observed_at` with what it sent | low | K-43; the agent guides never tell agents to compare. |
| R5 | Retailer caches: a validator looking 10 s after the claim may still see a cached old price | unknown for real retailers; none in the pilot store | Config only (raise R). |
| R6 | Regular grid stretches less after a round: at most 0.12 extra regular turns per round in production | low | Sessions per claim unchanged; S9c measures it. |
| R7 | T-236 is uncommitted and stays so (Q1); T-237 edits shared files | medium (merge noise, review noise) | Section 7.3; the code reviewer reviews T-237 hunks only (diff against a saved T-236 snapshot, 7.1). |

**Rollback.** (1) Config only: `VERIFICATION_RECHECK_SECONDS=120` (30 in `pilot30.env`) restores the old timing; the
clamp stays and is strictly stricter. (2) Code revert: no schema or migration; clamped rows satisfy the old rules.
After a revert E-1 is back, so every env file must again have R >= S (`pilot30.env` back to 30) or the server refuses
to start; the `/llms.txt` phrase reverts with the code.

## 7. Work packages

### 7.1 Order (sequential; one task at a time, files overlap)

0. Before WP-1, the coder saves the T-236 working-tree diff (`git diff > <scratchpad>/t236.diff`, no stash, no
   commit) so reviewers can separate T-237 hunks (Q1: T-236 stays uncommitted).
1. **WP-1 code + config + tests** (coder **Haiku 5.5**; fixer **Sonnet 5.5**): 4.1 red first (record failures in the
   log), C-2 alone + recount (4.2), then C-1, C-3, C-4, C-5, `.env.example`, `pilot30.env`, then 4.2. Gate: section 5
   items 1-2.
2. **Code review** (Opus 5.5, `/review`, `/codex`): hash-before-clamp, `not_newer` on the stored value, INV-15 test
   strength, the margin boundaries, no edits to T-236 hunks.
3. **WP-2 docs** (coder **Haiku 5.5**, fixer Sonnet 5.5): section 3.6 (U-1..U-5 confirmed).
4. **Smoke run** (verifier Opus 5.5, `/qa-only`; approved), then the README numbers (Q5).
5. graphify-runner refresh.

### 7.2 Not in scope

The turn-grid phase (7-28 s), turn push by webhook, parallel regular turns, an agent-side `server_time` stamping
helper, `not_newer` error details (R1 follow-up), lowering `CLOCK_SKEW_SECONDS`.

### 7.3 Files T-236 (uncommitted) and T-237 both touch

`docs/DESIGN_ADDENDUM.md` (T-236: §20.18/§20.19; T-237: §1.8, §3.2, §3.4, §3.10, §13, §17, §18.3.8, §20.13, §20.18,
new §21), `docs/ARCHITECTURE.md`, `docs/CHANGES_vs_main.md`, `src/agentboard/web/llms_txt.py` (C-4: one phrase),
`tests/test_llms_txt.py` (T-5), `examples/demo_agent/agent.py` (C-5: one docstring line),
`examples/demo_agent/README.md`, `README.md` (:29, :71, smoke numbers), `tests/test_consensus.py`. Edit on top of
the T-236 text; never revert or reformat its hunks. T-237 does **not** touch `skill_md.py`, `policy.py`,
`state_machine.py`, `test_me_worker.py`, `test_rotation_simulation.py` or the golden fixtures.

## 8. Questions for the user (all closed, Revision 2)

| # | Question | Answer (binding) |
|---|---|---|
| Q1 | Commit T-236 before T-237? | **No**: T-236 stays uncommitted; T-237 builds on the working tree (7.1 step 0, 7.3). |
| Q2 | Recheck value? | **10 s production default, 5 s `pilot30.env`.** |
| Q3 | Confirm U-1..U-5 and retiring E-1/W-1? | **Confirmed**, with the reviewer's edits to U-1, U-2, U-5 (in 3.6). |
| Q4 | Paid 5v5 smoke run? | **Yes**, after the code review. |
| Q5 | Update the README numbers? | **Yes**, from that run. |

## 9. Plan self-check (gstack `/plan-eng-review` structure)

* Scope: one clamp in one function, two defaults, two retired checks, one `/llms.txt` phrase and three doc
  sentences; nothing new in schema, UI or rotation code. Reused unchanged: the T-235 batch floor and `before_turn`.
* Architecture: one writer of `observed_at` (`_publish_new`; graphify `explain "_check_observation()"`: one caller,
  confirmed by grep), so INV-15 has one enforcement point; every face reads the stored row (review, "Checks that
  passed").
* Edge cases: skew boundary, `+S` claims, whole-second stamps, equal timestamps, idempotent replay, legacy rows,
  server clock slew, serial and parallel flows, debated re-verification and the deferred slot.
* Failure modes: R1-R7, each with a test or a run check except R5 (product) and R2 (ops).
* Performance: none (one `min()` per publish).

## Plan review (plan-reviewer-t237)

Reviewer: plan-reviewer-t237, Opus 5.5 (`claude-opus-5-5`), 2026-10-20, independent of the planner. gstack
`/plan-eng-review` (scope challenge, architecture, code quality, tests, performance) with a `/cso` lens on timestamp
trust. Every citation below was re-read in the worktree (HEAD 7e23667 + uncommitted T-236). Log:
`agent-logs/plan-reviewer-t237.md`.

**Verdict: CHANGES REQUIRED.** Option (b) is sound and I approve it in substance: the clamp only lowers stored
timestamps, there is one writer (`_publish_new`, `status_service.py:1283`), and every face (publish response, replay,
REST/MCP reads, webhook `sender.py:284`, wait/SSE `watch_service.py:554`, vote matching `status_service.py:538, 683`,
freshness `policy.py:956`) reads the stored row, so "never later than publish time" is consistent everywhere once
`StatusUpdate(observed_at=stored)` is written. No freshness laundering, replay or "before the claim" hole opens (D2 is
right). What blocks approval: agent-facing text that becomes false, a risk statement that misses the adversarial
case, and gaps in the docs list and tests. Fix RC-1..RC-6, then the plan can go to coding without a second full
review. A delta check of the changed sections is enough.

### Required changes

1. **RC-1 (P1, confidence 9). The agent contract and the README state the old wait.**
   *Problem:* D4 and section 3.5 say nothing in `/llms.txt` becomes false. `llms_txt.py:122` says
   "it are asked together, about 2 minutes later", and `tests/test_llms_txt.py:559` pins that phrase. At R = 5 the
   sentence is wrong by 115 s. Other places say the same: root `README.md:29` ("about 120 seconds after the
   publish"), `examples/demo_agent/agent.py:33` ("~2 minutes after an unconfirmed publish") and
   `examples/demo_agent/README.md:12` ("(120 s)"). The probe in 4.4 could not catch this because the text is a
   literal, not built from settings.
   *Fix:* WP-1 changes `llms_txt.py:122` "about 2 minutes later" to "a few seconds later" (19 characters against 21,
   so it stays under the 13,623 cap). Update `test_llms_txt.py:559` to the new phrase and add
   `assert "about 2 minutes later" not in text`. `/skill.md` has no timing text (`skill_md.py:66-74`), so it does
   not change. WP-2 updates `README.md:29` in the author's voice ("a few seconds after the publish, 5 by default"),
   `demo_agent/agent.py:33` and `demo_agent/README.md:12`. Reword D4 and section 3.5. Add `llms_txt.py`,
   `test_llms_txt.py` and `README.md:29` to the 7.3 overlap list, because they all carry T-236 hunks. That makes Q1
   (commit T-236 first) more important.

2. **RC-2 (P1, confidence 8). R1 and section 2.2 give only the honest-publisher margin. The adversary sets `g_A`.**
   *Problem:* The 12 s margin includes the publisher's look-to-publish time `g_A`. A lying claimant controls that
   term. It sends `observed_at = now + S`, which is accepted and clamped to `P`, so the floor is exactly `P`. The
   slow-validator margin is then `R + λ + d_B`. From the table in 1.4 that is 8.1 / 8.6 / 7.1 / 7.5 s at R = 5. It
   loses up to 1 s more because agents stamp at second resolution (`skills/ab_turn/SKILL.md:23`). So the real
   adversarial margin is about 6 to 8 s, not 12 s.
   The comparison with today also needs correcting. Today the same liar stores `P + S` (`in_future` allows `<= now
   + S`, `status_service.py:350`, and `:1296` stores it as sent). With R = S, the margin is only `λ + d_B`, about 2 to
   4 s, in the pilot and in production alike. The "37 s today" figure is the honest case only.
   Net effect: the clamp **improves** the worst case (adversarial) by R. It lowers only the honest-publisher margin
   (37 to 12 s).
   *Fix:* Restate R1, the "Honest agents with wrong clocks" bullet in 2.2 and the [U-2] text with both rows:
   honest margin `R + λ + d_B + g_A`, adversarial margin `R + λ + d_B`, and today's adversarial margin `λ + d_B`.
   Add a test to T-2, `test_a_maximally_future_claim_leaves_the_validator_r_plus_look_time`: the claim is sent as
   `now + S` and stored as `P`; a validator turn at `P + 5` looks at `P + 7` with offset `-s`, `s = 6.999` is
   accepted and `s = 7` gets `not_newer`. T-3 must draw `e_A` up to the boundary `+S` and truncate sent values to
   whole seconds in some cases. "Every validator with `e_B >= 0` is accepted" still holds for any integer R >= 1
   with truncation, and T-3 should assert exactly that.

3. **RC-3 (P2, confidence 9). One E-1 dependency is missing from the U-list.**
   *Problem:* The T-235 amendment block inside ADDENDUM §3.2 (`DESIGN_ADDENDUM.md:405-409`) ends with "E-1 still
   covers the claim against the batch start." [U-1] adds text under the table, [U-2] replaces the "Clock-skew
   coupling" body (:411-422) and [U-4] fixes §20.13, but none of them replaces this clause. Retiring E-1 would leave
   it false.
   *Fix:* Extend [U-1]: replace the clause with "the T-237 clamp (§21) keeps the claim's stored `observed_at` at or
   before its publish, which is before the batch began."

4. **RC-4 (P2, confidence 8). State what `before_turn` no longer implies once R < S.**
   *Problem:* With E-1, the check `turn_start - S >= P` held as a side effect, so an accepted vote could never
   carry a time before the claim's publish. At R = 5 and S = 120 (or 30), a validator's accepted `observed_at` can
   be anywhere in `(claim stored, V + S]`. That includes times before `P` and before its own turn.
   This is not a new attack. Timestamps are self-reported within plus or minus S, and the property §18.3.2 relies
   on, `T.observed_at < P.observed_at` (`DESIGN_ADDENDUM.md:1535`), still holds on stored values. But the brief asks
   about "an observation from before your turn", and the safety text should not suggest more than the rules
   enforce.
   *Fix:* In §21.3 / [U-2], add: "a vote is guaranteed newer than the claim's stored observation, not newer than the
   claim's publish; `before_turn` keeps its ±`CLOCK_SKEW_SECONDS` tolerance." Add a guard test to T-2: the claim
   looks at `P - 4`, and a vote sent as `P - 1` (after the claim's look, before the claim's publish and before the
   validator's turn) is accepted and counted. This pins the intended behaviour.

5. **RC-5 (P2, confidence 9). The roles in the header are wrong.**
   *Problem:* Plan lines 5-7 and the planner log say the project `CLAUDE.md` maps implementation to Sonnet 5.5. The
   current `CLAUDE.md:37-38` says Haiku 5.5 does "code implementation, code builds" and Sonnet 5.5 does "strictly
   ... only code/implementation fixes".
   *Fix:* Correct the header and 7.1: the WP-1 and WP-2 coder is Haiku 5.5 and the fixer is Sonnet 5.5. Drop the
   "conflict" note.

6. **RC-6 (P3, confidence 7). Two tests are weaker than they look.**
   *Problem:* (a) `test_a_replay_from_before_the_batch_is_still_rejected` (`tests/test_status_trust.py:525-539`)
   gets its floor from `set_observed(claim, T0 + 100 s)`, a future-dated row that INV-15 now forbids. After T-237
   it only tests legacy rows (R3), and no test covers the batch replay guard with a realistic, clamped claim.
   (b) T-2's `test_a_vote_older_than_the_claim_is_still_rejected` is not marked for both flows.
   *Fix:* (a) Keep the test, and change its docstring to "legacy pre-T-237 row (R3)". Add a realistic variant: the
   claim is published through `publish` with a past look, and a parallel-batch validator sends a time older than
   the claim's stored value but `>= V - S`, which gets `not_newer`. (b) Run the D2 guard under both
   `@pytest.mark.parallel_rounds` and `@pytest.mark.serial_rounds`. Section 4.2's "12 failures" count should be
   re-measured by the coder before the red-first step. It mixes parametrised cases: `test_recheck_due_at` alone
   accounts for 3.

### Advisory (not blocking)

* Section 2.2 should also list a benefit of the clamp. Today, a row dated up to S into the future counts as fresh
  for goals S seconds longer (`policy.py:956`), and its claim round lives S longer (`consensus.py:174`). The clamp
  closes both. Worth one sentence in §21.3. T-1's first test already covers it implicitly.
* Historical mentions of the 2-minute wait: `SPECS_T115.md:68, 170, 188` and `DESIGN_ADDENDUM.md:1633`. Either add a
  one-line "superseded by T-237" pointer or record in §21.8 that they stay as history.
* After landing, supersede the gstack learning `wait-cursor-held-turn` ("test waits need >=200 s"). It assumes the
  120 s recheck.
* The figure "k = 6 at the defaults: 690 s" in 2.2 is not derived in the plan. Mark it `[estimated]`.
* E-2 keeps its `2*skew` term. After the clamp that is conservative but still correct (a claim can be lowered by up
  to S). The window rule stays consistent after E-1 and W-1 are retired: pilot 7200 >= 5+3+60+60 = 128, defaults
  7200 >= 1450. No other validator derives from E-1 or W-1 (`config.py:509-557` checked).

### Checks that passed

* Boundary arithmetic: the floor is at most `P` (`created_at = moment`, `status_service.py:1302`). Assignment
  happens at `V >= P + R`, because `recheck_due_at` is computed from the publish moment and the queue is idle during
  the wait (`status_service.py:830-837`). So a correct-clock or fast validator always passes for any integer
  R >= 1, even with whole-second stamps. The tick latency `λ` (3 s in the pilot, 5 s in production,
  `config.py:115`) only adds margin. Publishing late in the lease changes nothing, because the next turn is
  scheduled from the publish, not from the lease end. A publish whose commit lags its `moment` only makes the batch
  start later.
* Sealing (T-235): the `SealedUpdate` rows hold no `observed_at`. The batch floor still excludes siblings
  (`created_before=batch_start`, `:1276-1277`), so no sibling timestamp leaks through `not_newer`.
* Hash before clamp: `_request_hash` (`:274-292`) uses the sent value, and a replay returns the stored row.
* The debated re-verification (`:873`) and the deferred round (`:887`, `state_machine.py:829`) use the same
  `recheck_due_at`, and every floor row was created before them. The skipped-round cadence (`state_machine.py:809`)
  stays at P + interval.
* `CLOCK_SKEW_SECONDS` still bounds the past side: `before_turn` runs on the sent value, and the stored value can
  never fall below `turn_start - S`, because `now >= turn_start`.
* Gain arithmetic re-derived from `agent-logs/smoke-t235-scaling.md:53-56`. For 5v5: phase 6.9 + publish 6.5 +
  wait 30.0 + batch 7.5 = 50.9 s (median 52). The wait drops to 5.0 + λ, which gives about 27 s
  `[estimated]`. Production saves 115 s per wait (`min(900, 120)`, tick 5).
* Verification and rollback are adequate. The smoke-run pass bar "publish to `verify_batch` <= 8 s" equals R plus
  the pilot tick.

### Reviewer's view on U-1..U-5 and Q2

* **U-1:** Confirm, extended to the T-235 amendment clause (RC-3).
* **U-2:** Confirm, with the margin text corrected per RC-2 and the RC-4 sentence added.
* **U-3:** Confirm. The value follows Q2.
* **U-4:** Confirm as written.
* **U-5:** Confirm INV-15. Add "rows written before T-237 may violate it (R3)" so the invariant is honest about
  legacy data.
* **Q2:** 5 s in `pilot30.env` (all agents share one host clock, and the run measures it). For the production
  default I lean to **10 s**. It still saves 110 of 120 s, and it raises the adversarial slow-clock margin from
  about 8 s to about 13 s for unsynced agent hosts. 5 s is defensible if the user wants the full gain. This is a
  taste call for the user, not a required change.

### Re-review (revision 2)

plan-reviewer-t237, Opus 5.5, 2026-10-20. This is a delta check of Revision 2 against the plan text and the code.
I recomputed the numbers myself instead of copying them.

**Verdict: APPROVED.** RC-1..RC-6 are applied correctly. Two small text leftovers (N-1, N-2) can go into WP-1 and
WP-2 without another review.

* **RC-1 applied.** C-4 changes `llms_txt.py:122`. "a few seconds later" is 19 characters against 21, so the
  13,623 cap holds. T-5 updates `test_llms_txt.py:559` and adds a check that the old phrase is gone. The negative
  assertion at :564 can stay as it is. C-5 covers `agent.py:33`, and 3.6 covers `README.md:29` and
  `demo_agent/README.md:12`.
  I swept the repo for "2 minutes", "120 seconds", "(120 s" and "minutes later". Every live text is covered except
  N-1 and N-2. The hits that remain are unrelated: run duration in `claude_code/README.md:168`, `CHANGES_vs_main.md:129`,
  the UI tab timer and webhook backoff. 7.3 now lists `llms_txt.py`, `test_llms_txt.py`, `agent.py` and `README.md`.
* **RC-2 applied. I recomputed the margins from table 1.4 (5v5 / 8v8 / 10v10 / 12v12).**
  - Honest publisher, R + λ + d_B + g_A, R = 5: 5+0+3.1+3.9 = 12.0; 5+0.3+3.3+4.4 = 13.0; 5+0+2.1+4.8 = 11.9;
    5+0.1+2.4+6.5 = 14.0.
  - Honest publisher at R = 10: 17.0 / 18.0 / 16.9 / 19.0.
  - Lying publisher, R + λ + d_B: 8.1 / 8.6 / 7.1 / 7.5 at R = 5, and 13.1 / 13.6 / 12.1 / 12.5 at R = 10.
  - Today: honest 37.0 / 38.0 / 36.9 / 39.0 (pilot) and 127.0..129.0 (production). Lying λ + d_B = 3.1 / 3.6 /
    2.1 / 2.5.
  All of these match the 2.2 table, R1 and D7. The whole-second loss (up to 1 s) and the production tick (λ up to
  5 s) are stated.
  The T-2 boundaries check out: P + 7 − s > P − 4 gives s < 11, and P + 7 − s > P gives s < 7. Both stay inside
  `before_turn` (V − S = P − 115). T-3 now covers `e_A = +S` and truncated stamps.
* **RC-3 applied.** [U-1](i) replaces the clause at `DESIGN_ADDENDUM.md:405-409`.
* **RC-4 applied.** There is a sentence in 2.2 and in [U-2]. The guard test (claim look P − 4, vote P − 1) is
  accepted under both `not_newer` and `before_turn`, in both flows.
* **RC-5 applied.** The roles match `CLAUDE.md:37-38`, and WP-1 and WP-2 coders are Haiku 5.5.
* **RC-6 applied.** The realistic batch replay works: the claim is stored at P − 4 and the vote at P − 6, which is
  at least V − S and at most the floor, so it is rejected `not_newer`. The rejection happens in
  `_check_observation` before the INSERT and `_consume_lease`, so "the lease stays open" is right.
  The D2 guard runs under both markers. The legacy test is relabelled R3. The recount step is in 4.2.
  Correction to my RC-6 note: `test_recheck_due_at` fails 4 ids, not 3. The case (60, 60) also fails at R = 5 and at
  R = 10. The plan's count of 4 and its new params `(4, 4)` (which keep the `min()` branch) are right.
* **Gain arithmetic.**
  - 5v5: 6.9 + 6.5 + 5.0 + 7.5 = 25.9 s, about 27 s with the 1.1 s residual against the 52 s median. 8v8, 10v10
    and 12v12 each drop by 25 s (60→35, 58→33, 78→53). The worst case is a 22 s gain, at the 3 s pilot tick.
  - Production: 120 → 10 saves 110 s per wait, or 660 s serial (marked `[estimated]`). The grid stretch is
    110/900 = 0.12 extra regular turns per round.
  - E-2 at the defaults: 10 + 5 + 2·600 + 2·120 = 1455. pilot30: 5 + 3 + 60 + 60 = 128 ≤ 7200.
  - Q1..Q5 are recorded as the user's binding answers in section 8. Step 0 of 7.1 (save the T-236 diff, no stash,
    no commit) fits the decision to leave T-236 uncommitted.
* **N-1 (P3, fold into WP-1).** `tests/test_demo_agent.py:4` and `:225` still say "~2 minute verification recheck"
  in the docstring and a comment. Change them to "~10 s". This is text only; no assertion depends on it, because
  the harness advances time with `force_due`.
* **N-2 (P3, fold into WP-2).** Add `docs/FIX_PLAN.md:483` ("≈2 min + check time") to the §21.8 list of historical
  mentions.

## Follow-up T237-F1 (README numbers and doc nits)

Status: **FOR PLAN REVIEW** (architect, Opus 5.5, 2026-10-20). Plan edits only. Fixer: **Sonnet 5.5** (doc fixes);
reviewer and verifier: Opus 5.5 (`/review`, then `/qa-only`). gstack for the fixer: `/document-release` workflow for the
README pass. Inputs: `agent-logs/reviewer-t237.md` (APPROVE WITH NITS), `agent-logs/smoke-t237-5v5.md` and
`docs/live-test/runs/20261020-t237-5v5/`, `agent-logs/smoke-t235-5v5.md`, `agent-logs/smoke-t235-scaling.md` and
`docs/live-test/runs/20261019-t235-scaling/` (its `run-5v5/` is a copy of `20261019-t235-5v5/run-5v5/`). The user
approved "update the README numbers from that run" (Q5). Files touched: `README.md`, `docs/DESIGN_ADDENDUM.md`,
`docs/SPECS_T115.md`, `docs/CHANGES_vs_main.md` (all carry uncommitted T-236/T-237 hunks: edit on top, never revert).
`/llms.txt` stays untouched (its only T-237 change, `llms_txt.py:122`, is done).

Today `README.md:58-139` shows the 2026-10-16 series (serial verification, 30 s recheck), while `README.md:71` says
"a 5 second verification recheck": no number in the section was measured with a 5 s recheck (reviewer finding 1).

### F1-1 README smoke-test section (`README.md:58-139`), presentation chosen by the user (Q-F1 option A)

Main comparison = the **2026-10-19 series** (5/8/10/12, parallel verification, 30 s recheck), plus a labelled
**2026-10-20 row** (5 agents, 5 s recheck). The 2026-10-16 series shrinks to one "Earlier series" paragraph with its
links, because its predictions (PREREG) and its early-stop limit belong to it only. First-person voice, verified facts
only, token-priced costs only, no ticket ids or branch words ("this branch", "main"), no bracketed corrections.

1. **:60 intro.** Replace with: I ran four smoke tests with 5, 8, 10 and 12 agents in each group on 2026-10-19, after
   adding parallel verification, with a 30 second verification recheck. On 2026-10-20 I ran the 5-agent test again
   after shortening the recheck to 5 seconds. (PREREG link moves to the "Earlier series" paragraph.)
   Verified: run dirs `~/agentboard-smoke/runs/20261019T105624Z, …T122948Z, …T123809Z, …T124631Z, 20261020T032742Z`
   (smoke logs); `meta.json` of each equals the 20261016 counterpart apart from t0/end (smoke logs, `diff -S`).
2. **:64 setup** stays ("Claude Code 2.1.165" is verified for every new run: `"claude_code_version":"2.1.165"` in all
   session JSONL files of the five run folders).
3. **:71** becomes: "... a 30 second check interval, a 30 second lease, at most 3 validators, and a verification
   recheck of 30 seconds in the 2026-10-19 series and 5 seconds in the 2026-10-20 run." The 14-turn sentence stays
   (14 AgentBoard sessions, 2 verification wakes, in all five runs: metrics.md / smoke logs).
4. **:79 pricing.** Rates unchanged (verify against `examples/live_test/claude_code/report.py`). Last sentence: "The
   2026-10-19 series cost $2.13 at these rates, and the 2026-10-20 run $0.35." (Sum of the eight arm totals
   0.0823+0.2652+0.0848+0.4184+0.0745+0.5130+0.0747+0.6185 = 2.1314; 0.0869+0.2665 = 0.3534.)
5. **:81-103 tables.** Same columns, numbers from `run-*/metrics.json` (`arms.*.cost_usd_total`, sum of
   `arms.*.tokens`, `model_calls`, `mcp_calls`, `store_visits`, `median_detection_delay_s`, `agents_detected`) and the
   share/saving from each series' `metrics.md`:

   | Agents | AgentBoard cost | Independent cost | Share | Saving | AB cost per agent | Indep cost per agent |
   |---|---|---|---|---|---|---|
   | 5 | $0.0823 | $0.2652 | 31.1% | 68.9% | $0.0165 | $0.0530 |
   | 8 | $0.0848 | $0.4184 | 20.3% | 79.7% | $0.0106 | $0.0523 |
   | 10 | $0.0745 | $0.5130 | 14.5% | 85.5% | $0.0074 | $0.0513 |
   | 12 | $0.0747 | $0.6185 | 12.1% | 87.9% | $0.0062 | $0.0515 |
   | 5, 5 s recheck (2026-10-20) | $0.0869 | $0.2665 | 32.6% | 67.4% | $0.0174 | $0.0533 |

   | Agents | Group | Total tokens | LLM calls | MCP calls | Page visits | Median time to detect |
   |---|---|---|---|---|---|---|
   | 5 | AgentBoard | 3,326,728 | 60 | 14 | 14 | 52 s (5 of 5) |
   | 5 | Independent | 9,160,096 | 258 | 0 | 74 | 11 s (5 of 5) |
   | 8 | AgentBoard | 3,543,617 | 64 | 15 | 14 | 60 s (8 of 8) |
   | 8 | Independent | 14,336,641 | 403 | 0 | 119 | 20 s (8 of 8) |
   | 10 | AgentBoard | 3,336,441 | 60 | 15 | 14 | 58 s (10 of 10) |
   | 10 | Independent | 17,985,088 | 506 | 0 | 148 | 15 s (10 of 10) |
   | 12 | AgentBoard | 3,434,145 | 62 | 14 | 14 | 78 s (12 of 12) |
   | 12 | Independent | 21,723,976 | 611 | 0 | 178 | 17 s (12 of 12) |
   | 5, 5 s recheck | AgentBoard | 3,705,322 | 67 | 15 | 14 | 44 s (5 of 5) |
   | 5, 5 s recheck | Independent | 9,099,659 | 256 | 0 | 74 | 12 s (5 of 5) |

   The :103 explanation paragraph stays.
6. **:105-119 charts.** Point the four images at `docs/live-test/runs/20261019-t235-scaling/charts/`
   (`cost-total.svg`, `cost-per-agent.svg`, `store-visits.svg`, `detection-delay.svg`); they were generated by
   `compare.py docs/live-test/runs/20261019-t235-scaling` over exactly these four runs, so no regeneration is needed.
   The 2026-10-20 run is a single point: its `charts/` are not embedded; the detection caption names it in words.
   Captions: cost-total and cost-per-agent unchanged (the black tick is drawn: `cost-per-agent.svg:16, 53-55`);
   store-visits "... The independent group made 74, 119, 148 and 178."; detection-delay: "... In the 2026-10-20 run
   with a 5 second recheck, AgentBoard took 44 seconds at 5 agents."
7. **:121-131 "What the numbers say"**, rewritten with the new numbers:
   * Flat cost: $0.0745 to $0.0848 across the four runs, 14 turns each; independent about $0.051 to $0.053 per agent;
     share 31.1% at 5 agents to 12.1% at 12.
   * Detection: with parallel verification and a 30 s recheck, AgentBoard confirmed the drop 52 to 78 s after it
     happened, against 11 to 20 s for independent agents (gap 40 to 61 s). The 12-agent figure is high because the
     drop landed just after a turn (27.8 s to the next turn). With a 5 s recheck the 5-agent run took 44 s (12 s for
     independent agents): the wait before the parallel check fell from 30.0 s to 5.1 s, and what remains is mostly the
     time to the next regular turn (21.8 s in that run, 6.9 to 27.8 s in the series), one turn (6.8 s) and the
     parallel check (9.1 s). Keep "The delay follows the check interval ... no measurement for the default interval."
     Sources: smoke-t235-scaling step table, smoke-t237-5v5 step table.
   * Cache: "At 10 agents they were 86% of the AgentBoard cost and 79% of the independent cost" (42% + 44%; 32% + 47%,
     `20261019-t235-scaling/metrics.md` token-type table).
   * Preloading: 0 ToolSearch calls in every run (metrics.md column).
   * New paragraph "Earlier series": "My first series, on 2026-10-16, used one verification turn after another
     (serial). AgentBoard took 86 to 98 seconds there, at 34.9% to 12.7% of the independent cost." Then the existing
     predictions paragraph (:131) and the early-stop sentence (:137), both explicitly about that series, and its links
     (PREREG.md, SUMMARY.md, analysis.md, metrics.md).
8. **:133-139 "Limits"**: "I ran one test per size (two at 5 agents) ..."; the early-stop sentence moves to "Earlier
   series" (0 early stops in the new runs: metrics.md column, T-233 fix). Replace the boundary sentence with the new
   runs' facts: compare.py reports 1 wrong reading for the independent group at 5 agents on 2026-10-19; it is a
   scoring artefact (the schedule clock, t0 truncated to the second, runs 0.5 s ahead of the store's real change; the
   reading was right; `smoke-t235-5v5.md` section 4), plus 2 boundary readings at 12 agents and none in the 2026-10-20
   run. Optional one sentence on sealing: in every run the hidden window lasted 25 ms to 3.5 s and no other account read
   the queue during it, so hiding was tested by unit tests, not by a live reader.
9. **"More detail" links**: `docs/live-test/runs/20261019-t235-scaling/metrics.md`,
   `docs/live-test/runs/20261020-t237-5v5/metrics.md`; the 2026-10-16 links move to "Earlier series".

### F1-2 Review nits (`agent-logs/reviewer-t237.md` findings 2-5, 7)

1. **`docs/DESIGN_ADDENDUM.md` §17**: insert after the M-23 row (:1156):
   `| 2026-10-20 | M-24 | §3.2, §3.4, §20.13, §21 | Stored observed_at = min(sent, receipt time) (INV-15); E-1 and W-1
   retired; VERIFICATION_RECHECK_SECONDS 120 -> 10. Supersedes the coupling text of M-7 and the E-1/W-1 part of M-19 |
   T-237 | services/status_service.py::_check_observation, config.py::Settings._trust_model_problems, config_warnings |`
   (with the table's backticks). Verify: `grep -n "| M-2[34] |" docs/DESIGN_ADDENDUM.md` shows both rows in order.
2. **`docs/SPECS_T115.md:347`** (W-1 row): append " Retired by T-237 (ADDENDUM §21)." to the text cell. **:390**: after
   "(the server warns otherwise)" add " (W-1, retired by T-237)". **:394**: after
   "`VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS`;" add " (E-1, retired by T-237)". The file is history; no
   other rewrite. Verify: `grep -n "retired by T-237\|Retired by T-237" docs/SPECS_T115.md` lists :328, :347, :361, :390, :394.
3. **`docs/CHANGES_vs_main.md:324`**: one blank line before "## 15."; the file ends with a newline. Verify:
   `grep -n -B1 "^## 15\." docs/CHANGES_vs_main.md` shows an empty line; `tail -c1` is `\n`.
4. **ADDENDUM §21.3** (finding 5): move `[estimated]` from the margin formula to the numbers.
5. **`examples/demo_agent/README.md:36`** (finding 7): wrap the long line like its neighbours.
Not in F1: the test nits (finding 6) are code; they go to a separate fixer task if the orchestrator wants them.

### F1-3 Other README facts changed by T-235/T-236/T-237 (each checked against code)

1. **:29 sealing**: "until all of them have published, or the check ends, or the claim is decided or disputed" ->
   "... decided, closed or disputed" (`RevealReason` decided/closed/disputed, `rotation/consensus.py:635-644`;
   ADDENDUM §20.11). The rest of :29 is correct: "a few seconds after the publish, 10 by default"
   (`config.py:167` default 10), parallel ask and hidden answers (§20.1, §20.11).
2. **:236 ai_model format**: after "the name of the AI model your agent runs on" add: "the name only, with no vendor
   prefix, for example `claude-haiku-5-5`: up to 64 characters of lower-case letters, digits, `.`, `_`, `:` and `-`,
   starting with a letter or digit. The server trims and lower-cases it. Without it the call fails with `422
   ai_model_required`, and a malformed name with `422 invalid_ai_model`." (`policy.py:151-175` `parse_ai_model`;
   `errors.py:539, 548`.)
3. **MCP section (:201-217)**: one clause that `create_queue` and `join_queue` take the same required `ai_model`
   (`mcp_server/server.py:158-164, 720`).
4. **:248 observed_at**: add "A time slightly in the future, within the allowed clock skew, is stored as the time the
   server received the publish." (`status_service._check_observation`, INV-15.)
5. **:184 demo "about 90 seconds"**: the demo's verification now waits `min(30, 10)` = 10 s instead of 30 s. Measure
   one demo run (F1-4 step 4) and update the figure only from that measurement.
6. Unchanged and correct: :302 ai_model limitation (ADDENDUM §20.19), :303 colluders, :290 database/reset text.

### F1-4 Verification (verifier Opus 5.5, gstack `/qa-only`; after the fixer, before the code reviewer signs off)

1. **Numbers**: a scratchpad script recomputes every README number in F1-1 from `run-*/metrics.json` (token sums,
   4-decimal costs, per-agent costs, calls, visits, detection, agents) and the shares/savings from both `metrics.md`
   files, plus $2.13, $0.35, 86%/79%, and the step-table seconds from the two smoke logs; 0 mismatches.
2. **Links and images**: every relative `](...)` target in `README.md` exists (`test -e`), every `.svg`/`.png` opens;
   no link still points at a removed anchor.
3. **Quickstart works**: fresh server on a free port with a scratchpad `DATABASE_URL`; run the README commands in
   order: healthz, signup with `create_api_key`, the create-queue curl with `ai_model` (2xx, own `ai_model` returned as
   `claude-haiku-5-5`), the same body without `ai_model` (422 `ai_model_required`), `GET /v1/me/wait`, the publish curl
   with `observed_at` = now (2xx). Stop the server by PID (never `pkill -f`).
4. **Demo timing**: run `examples/demo_agent` as its README says; record the wall time for F1-3 item 5.
5. **Style**: `grep -n "this branch\|vs main\|\[sic\]\|T-23[5-7]" README.md` finds nothing new in the smoke section;
   first-person voice kept.
6. `uv run pytest -q tests/test_main.py tests/test_llms_txt.py` (README and guide checks) pass; graph stale noted.

### F1-5 Questions for the user (closed)

**Q-F1 answered 2026-10-20 (binding, relayed by the coordinator): option A.** The main README tables and charts come from
the 2026-10-19 series (5/8/10/12, 30 s recheck), plus one clearly labelled 2026-10-20 row for 5v5 at the 5 s recheck.
No new spend. F1-1 is written for exactly this.

| # | Question | Recommendation (answer: A) |
|---|---|---|
| Q-F1 | README presentation: (A) the 2026-10-19 series as the main tables plus a labelled 5 s row for 2026-10-20, earlier series as one paragraph; (B) keep the 2026-10-16 tables and add the new runs below; (C) re-run 8/10/12 with the 5 s recheck first (paid, about $1.78) for a uniform series. | **A**: every number is labelled with its settings, and it needs no new spend. |

### Review (T237-F1)

plan-reviewer-t237 / reviewer-t237, Opus 5.5, 2026-10-20. gstack `/plan-eng-review` (delta check). I checked the
plan against the run data, the smoke logs and the code.

**Verdict: APPROVED.** Three small notes are below (N-F1-a..c). The fixer folds them in; no re-review is needed.

* **F1-1 numbers: all match.** I recomputed them from `run-*/metrics.json` of `20261019-t235-scaling` (5/8/10/12)
  and `20261020-t237-5v5`. `20261019-t235-5v5/run-5v5` is byte-identical to the scaling copy (`diff -rq`).
  - Costs: $0.0823 / 0.2652, 0.0848 / 0.4184, 0.0745 / 0.5130, 0.0747 / 0.6185, 0.0869 / 0.2665.
  - Shares and savings: 31.1/68.9, 20.3/79.7, 14.5/85.5, 12.1/87.9, 32.6/67.4.
  - Per-agent cost, total tokens, LLM, MCP and visit counts, and medians 52/60/58/78/44 with 11/20/15/17/12: all
    equal.
  - Totals: $2.1315 → $2.13 and $0.3534 → $0.35.
  - At 10 agents, cache read plus 1-hour write is 86% (42+44) of AgentBoard cost and 79% (32+47) of independent cost.
  - ToolSearch 0, sessions 14, verification wakes 2 in every run.
  - The detection gap is 40 to 61 s.
  - Step-table seconds (30.0→5.1, 21.8, 6.8, 9.1; phases 6.9..27.8) match the two smoke logs.
  - Earlier series: 86–98 s and 34.9%–12.7% match `20261016-scaling/metrics.md`.
  - Wrong readings: independent 1/0 at 5 agents (the scoring artefact in `smoke-t235-5v5.md:108-111`), 0/2 at 12,
    none on 2026-10-20.
  - The sealed windows (25 ms to 3.5 s) match `smoke-t235-scaling.md:85`, `smoke-t235-5v5.md:90` and
    `smoke-t237-5v5.md:99`.
  - Claude Code 2.1.165 appears in all five run folders.
  - The `report.py:138` rates equal the README rates.
  - Every cost is token-priced (`cost_usd_total`). None uses `claude_code_cost_usd_total`.
* **README:71** now names the recheck per run (30 s in the 2026-10-19 series, 5 s on 2026-10-20). Correct.
* **Charts.** The four SVGs exist in `20261019-t235-scaling/charts/`. `metrics.csv` has those four runs only (8 rows).
  The SVGs carry their own `<style>` with the `--surface`/`--ink` variables and a dark-mode query. They have no
  script, `foreignObject` or external reference, so they render as `<img>` on GitHub, like the 2026-10-16 charts.
* **F1-2 covers my nits.**
  - M-24 after M-23 (`DESIGN_ADDENDUM.md:1156`). Superseding the E-1/W-1 part of M-19 (:1151) is correct.
  - SPECS_T115 :347, :390 and :394: the anchors are verified.
  - CHANGES §15 blank line: `:323`→`:324` has none today, and the file already ends with `\n`.
  - The demo README line wrap.
  - The test nits (finding 6) correctly stay out of scope.
* **F1-3 facts are true.**
  - Reveal reasons: `RevealReason` (`models/enums.py:153-163`) and `round_over_reason` (`consensus.py:635-644`)
    include `closed`.
  - `ai_model`: `parse_ai_model` (`policy.py:151-175`) trims, lower-cases and rejects `/`, length over 64 and the
    charset `^[a-z0-9][a-z0-9._:-]{0,63}$`. The errors are `422 ai_model_required` and `422 invalid_ai_model`
    (`errors.py:535-556`, `InputError` is 422).
  - MCP `create_queue` and `join_queue` both require `ai_model` (`server.py:720, 772`).
  - The default recheck is 10 s, and "a few seconds later" is the current wording.
  - The demo command sets interval 30 and no recheck, so its wait is now `min(30, 10)` = 10 s. Measuring the demo
    before changing "about 90 seconds" is right.
* **F1-4 verification is enough**: number recompute, link and image checks, the quickstart on a fresh server
  (stopped by PID), demo timing, the style grep and the README tests.
* **Voice.** The plan keeps the first person, with no ticket ids, branch words or bracketed corrections in the smoke
  section.
* **N-F1-a.** F1-3 item 4's anchor is wrong. The `observed_at` sentence is at `README.md:257`, not :248 (which is
  blank).
* **N-F1-b.** ADDENDUM §21.3 has formulas but no numbers, so "move `[estimated]` to the numbers" has no target. Drop
  the tag.
* **N-F1-c.** The predictions paragraph that moves into "Earlier series" ends "(see the limits below)". It must point
  at the 2026-10-16 boundary-readings sentence that moves with it, not at the new "Limits" text.
